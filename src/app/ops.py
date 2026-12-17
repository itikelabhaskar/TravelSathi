"""Staff operations: due times, assigning, escalating, the control view and analytics.

Mixed into Store. Every change runs under the store's lock and in one transaction.
"""

import sqlite3
import threading
from datetime import datetime, timedelta
from statistics import median
from typing import Callable

from app.content import Content
from app.loop import iso, parse_iso

DEFAULT_DUE_MIN = 60   # a job without a card (free text, urgent without a card) gets the slowest target


class UnknownStaff(Exception):
    """The staff id is not in the roster."""


class JobClosed(Exception):
    """A closed job cannot be assigned or escalated."""


def due_at(first_at: str, due_min: int) -> str:
    return iso(parse_iso(first_at) + timedelta(minutes=due_min))


class OpsMixin:
    _db: sqlite3.Connection
    _lock: threading.RLock
    _clock: Callable[[], datetime]
    _content: Content

    def _due_min(self, row: sqlite3.Row) -> int:
        card = self._content.cards.get(row["card_id"]) if row["card_id"] else None
        if card is not None:
            return card.get("due_min", DEFAULT_DUE_MIN)
        return 10 if row["urgent"] else DEFAULT_DUE_MIN

    def _due_at(self, row: sqlite3.Row) -> str:
        """first_at plus the card's due_min (urgent without a card: 10, no card: 60)."""
        return due_at(row["first_at"], self._due_min(row))

    def _overdue(self, row: sqlite3.Row) -> bool:
        """True while the job is open or accepted and the clock is past its due time."""
        return row["status"] in ("open", "accepted") and self._clock() > parse_iso(self._due_at(row))

    def staff(self) -> list[dict]:
        return list(self._content.staff.values())

    def assign(self, job_id: int, staff_id: str) -> dict:
        """Give a job to a staff member (re-assigning replaces). KeyError: no such job; UnknownStaff; JobClosed."""
        with self._lock, self._db:
            row = self._db.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                raise KeyError(job_id)
            if staff_id not in self._content.staff:
                raise UnknownStaff(staff_id)
            if row["status"] == "closed":
                raise JobClosed(job_id)
            self._db.execute("UPDATE jobs SET assigned_to=?, assigned_at=? WHERE id=?",
                             (staff_id, iso(self._clock()), job_id))
            return self.job(job_id)

    def escalate(self, job_id: int) -> dict:
        """Flag a job for the next level. Repeating keeps the first time. KeyError: no such job; JobClosed."""
        with self._lock, self._db:
            row = self._db.execute("SELECT status, escalated FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                raise KeyError(job_id)
            if row["status"] == "closed":
                raise JobClosed(job_id)
            if not row["escalated"]:
                self._db.execute("UPDATE jobs SET escalated=1, escalated_at=? WHERE id=?", (iso(self._clock()), job_id))
            return self.job(job_id)

    def control(self, trip_id: str) -> dict:
        """Control-room view of one trip. KeyError: unknown trip.

        units: every unit of the trip with `open` (jobs open or accepted), `urgent` (true if any of them is urgent)
        and `overdue` (how many of them are past due). overdue_jobs: those jobs in full, most overdue first.
        position/current_stop: where the trip is now (current_stop is None for flights).
        """
        trip = self._content.trips[trip_id]
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM jobs WHERE trip_id = ? AND status IN ('open','accepted') ORDER BY id", (trip_id,)).fetchall()
            units = {u: {"unit": u, "open": 0, "urgent": False, "overdue": 0} for u in trip["units"]}
            late = []
            for r in rows:
                u = units[r["unit"]]
                u["open"] += 1
                u["urgent"] = u["urgent"] or bool(r["urgent"])
                if self._overdue(r):
                    u["overdue"] += 1
                    late.append((self._due_at(r), r["id"], self._job_dict(r)))
        stops = trip.get("stops") or []
        pos = trip.get("position", 0)
        return {
            "trip_id": trip_id, "name": trip["name"], "route": trip["route"], "mode": trip["mode"],
            "stops": stops, "position": pos, "current_stop": stops[pos] if pos < len(stops) else None,
            "units": list(units.values()), "overdue_jobs": [j for _, _, j in sorted(late, key=lambda t: t[:2])],
        }

    def analytics(self) -> dict:
        """Numbers for the staff dashboard. Definitions:

        reports: all reports saved. jobs: all jobs. merged_duplicates: reports minus jobs, the reports that joined an
        existing job instead of making a new one. median_accept_min / median_fix_min: median minutes from first_at to
        accepted_at / fixed_at over jobs that have the stamp now (a reopened job loses its stamps), one decimal, null when
        none. top_cards: up to 5 cards by report count, `share` = card reports / reports that carry a card (0..1, 3 decimals).
        by_trip / by_unit: jobs and reports per trip and per trip unit. repeat_problems: jobs flagged repeat (the same
        card came back in the same unit). reopened: times passengers said a fix did not hold and the job reopened. confirmation: passenger answers after Fixed; `rate` = answers that say fixed /
        all answers, null when nobody answered.
        """
        with self._lock:
            q = lambda sql, *a: self._db.execute(sql, a).fetchall()   # noqa: E731
            reports = q("SELECT COUNT(*) FROM reports")[0][0]
            jobs = q("SELECT COUNT(*) FROM jobs")[0][0]
            accept = [self._minutes(r["first_at"], r["accepted_at"]) for r in q("SELECT first_at, accepted_at FROM jobs WHERE accepted_at IS NOT NULL")]
            fix = [self._minutes(r["first_at"], r["fixed_at"]) for r in q("SELECT first_at, fixed_at FROM jobs WHERE fixed_at IS NOT NULL")]
            carded = q("SELECT card_id, COUNT(*) AS n FROM reports WHERE card_id IS NOT NULL GROUP BY card_id ORDER BY n DESC, card_id LIMIT 5")
            total_carded = q("SELECT COUNT(*) FROM reports WHERE card_id IS NOT NULL")[0][0]
            by_trip = q("SELECT j.trip_id, COUNT(DISTINCT j.id) AS jobs, COUNT(r.id) AS reports FROM jobs j LEFT JOIN reports r ON r.job_id=j.id"
                        " GROUP BY j.trip_id ORDER BY j.trip_id")
            by_unit = q("SELECT j.trip_id, j.unit, COUNT(DISTINCT j.id) AS jobs, COUNT(r.id) AS reports FROM jobs j LEFT JOIN reports r ON r.job_id=j.id"
                        " GROUP BY j.trip_id, j.unit ORDER BY j.trip_id, j.unit")
            reopened = q("SELECT COALESCE(SUM(reopened), 0) FROM jobs")[0][0]
            repeat = q("SELECT COUNT(*) FROM jobs WHERE repeat = 1")[0][0]
            yes, answers = q("SELECT COALESCE(SUM(fixed), 0), COUNT(*) FROM answers")[0]
        return {
            "reports": reports, "jobs": jobs, "merged_duplicates": reports - jobs,
            "median_accept_min": round(median(accept), 1) if accept else None,
            "median_fix_min": round(median(fix), 1) if fix else None,
            "top_cards": [{"card_id": r["card_id"], "reports": r["n"], "share": round(r["n"] / total_carded, 3)} for r in carded],
            "by_trip": [dict(r) for r in by_trip], "by_unit": [dict(r) for r in by_unit],
            "repeat_problems": repeat, "reopened": int(reopened),
            "confirmation": {"answers": answers, "fixed": int(yes), "rate": round(yes / answers, 3) if answers else None},
        }

    @staticmethod
    def _minutes(start: str, end: str) -> float:
        return (parse_iso(end) - parse_iso(start)).total_seconds() / 60
