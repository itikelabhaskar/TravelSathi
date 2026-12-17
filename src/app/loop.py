"""Close the loop: passenger answers, the coach and updates views, and the search pool.

Mixed into Store. Every change to a job runs under the store's lock, so two phones
answering together give one consistent state.
"""

import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from typing import Callable

from app.config import WINDOW_MINUTES

RECENT_HOURS = 24
# The latest time anything happened to a job: a report or a staff action.
ACTIVITY = "MAX(last_at, COALESCE(accepted_at, ''), COALESCE(fixed_at, ''), COALESCE(closed_at, ''))"
UPDATES_MAX = 20


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)


class NotReporter(Exception):
    """The reporter_id never reported this job."""


class WrongState(Exception):
    """Passengers can only answer once staff have pressed Fixed."""


class LoopMixin:
    _db: sqlite3.Connection
    _lock: threading.RLock
    _clock: Callable[[], datetime]

    def confirm(self, job_id: int, reporter_id: str, fixed: bool) -> dict:
        """Record one reporter's answer, then apply the majority rule."""
        with self._lock, self._db:
            job = self._db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if job is None:
                raise KeyError(job_id)
            if not self._db.execute(
                "SELECT 1 FROM reports WHERE job_id = ? AND reporter_id = ?", (job_id, reporter_id)
            ).fetchone():
                raise NotReporter(job_id)
            if job["status"] not in ("fixed", "closed"):
                raise WrongState(job["status"])
            now = iso(self._clock())
            self._db.execute(
                "INSERT INTO answers (job_id, reporter_id, fixed, at) VALUES (?,?,?,?)"
                " ON CONFLICT(job_id, reporter_id) DO UPDATE SET fixed = excluded.fixed, at = excluded.at",
                (job_id, reporter_id, int(fixed), now),
            )
            self._apply_majority(job, now)
            return self._update(job_id, reporter_id)

    def _apply_majority(self, job: sqlite3.Row, now: str) -> None:
        """Reopen on one more "still broken" than "fixed"; close on a majority of at least min(2, people) "fixed"."""
        newer = self._newer_active(job)
        if job["status"] == "closed" and newer:
            return   # its place was taken: keep it closed, out of the active lists
        yes, no = self._tally(job["id"])
        if no > yes:
            if not newer:
                self._reopen(job["id"])
            return
        confirmed = yes > no and yes >= min(2, self._people(job["id"]))
        if confirmed and job["status"] == "fixed":
            self._db.execute("UPDATE jobs SET status='closed', closed_at=? WHERE id=?", (now, job["id"]))
        elif not confirmed and job["status"] == "closed":
            self._db.execute("UPDATE jobs SET status='fixed', closed_at=NULL WHERE id=?", (job["id"],))

    def _newer_active(self, job: sqlite3.Row) -> bool:
        """A late "still broken" must not reopen a job whose place was taken by a newer job of the same kind."""
        return self._db.execute(
            "SELECT 1 FROM jobs WHERE trip_id=? AND unit=? AND card_id IS ? AND urgent=? AND id>? AND status!='closed'",
            (job["trip_id"], job["unit"], job["card_id"], job["urgent"], job["id"]),
        ).fetchone() is not None

    def _reopen(self, job_id: int) -> None:
        self._db.execute("DELETE FROM answers WHERE job_id = ?", (job_id,))
        self._db.execute(
            "UPDATE jobs SET status='open', reopened=reopened+1, accepted_at=NULL, fixed_at=NULL, closed_at=NULL WHERE id=?",
            (job_id,),
        )

    def _update(self, job_id: int, reporter_id: str) -> dict:
        row = self._db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        yes, no = self._tally(job_id)
        mine = self._db.execute(
            "SELECT fixed FROM answers WHERE job_id = ? AND reporter_id = ?", (job_id, reporter_id)).fetchone()
        return {
            "job_id": job_id, "trip_id": row["trip_id"], "unit": row["unit"], "card_id": row["card_id"],
            "urgent": bool(row["urgent"]), "status": row["status"], "people": self._people(job_id),
            "reopened": row["reopened"], "yes": yes, "no": no,
            "my_answer": None if mine is None else bool(mine["fixed"]),
            "first_at": row["first_at"], "accepted_at": row["accepted_at"],
            "fixed_at": row["fixed_at"], "closed_at": row["closed_at"],
        }

    def updates(self, reporter_id: str) -> list[dict]:
        """Jobs this phone reported in the last 24 hours, newest first."""
        cutoff = iso(self._clock() - timedelta(hours=RECENT_HOURS))
        with self._lock:
            rows = self._db.execute(
                f"SELECT id FROM jobs WHERE {ACTIVITY} >= ? AND id IN (SELECT job_id FROM reports WHERE reporter_id = ?)"
                f" ORDER BY {ACTIVITY} DESC, id DESC LIMIT ?",
                (cutoff, reporter_id, UPDATES_MAX),
            ).fetchall()
            return [self._update(r["id"], reporter_id) for r in rows]

    def coach(self, trip_id: str, unit: str) -> list[dict]:
        """Open problems in a coach. No report text and no reporter ids."""
        cutoff = iso(self._clock() - timedelta(minutes=WINDOW_MINUTES))
        with self._lock:
            rows = self._db.execute(
                "SELECT j.id, j.card_id, j.status, j.first_at,"
                " (SELECT COUNT(DISTINCT reporter_id) FROM reports WHERE job_id = j.id) AS people FROM jobs j"
                " WHERE j.trip_id=? AND j.unit=? AND j.card_id IS NOT NULL AND j.urgent=0"
                " AND j.status IN ('open','accepted','fixed') AND j.last_at >= ?"
                " ORDER BY people DESC, j.first_at, j.id",
                (trip_id, unit, cutoff),
            ).fetchall()
        return [{"job_id": r["id"], "card_id": r["card_id"], "people": r["people"],
                 "status": r["status"], "first_at": r["first_at"]} for r in rows]

    def recent_reports(self) -> list[dict]:
        """Reports of jobs active in the last 24 hours that can be searched: stored vector, or typed text with none."""
        cutoff = iso(self._clock() - timedelta(hours=RECENT_HOURS))
        with self._lock:
            rows = self._db.execute(
                "SELECT r.id, r.job_id, r.text, r.lang, r.vector, j.card_id FROM reports r JOIN jobs j ON j.id = r.job_id"
                f" WHERE MAX(j.last_at, COALESCE(j.accepted_at, ''), COALESCE(j.fixed_at, ''), COALESCE(j.closed_at, '')) >= ? AND (r.vector IS NOT NULL OR r.text != '') ORDER BY r.id",
                (cutoff,),
            ).fetchall()
        return [{"report_id": r["id"], "job_id": r["job_id"], "text": r["text"], "lang": r["lang"],
                 "vector": r["vector"], "card_id": r["card_id"]} for r in rows]
