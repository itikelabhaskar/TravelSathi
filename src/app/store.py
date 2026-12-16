"""SQLite reports and jobs. A job is keyed by trip, unit and card; similarity never merges reports."""

import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import numpy as np

from app.config import MAX_TEXT, WINDOW_MINUTES
from app.content import Content

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  trip_id TEXT NOT NULL, unit TEXT NOT NULL, card_id TEXT,
  urgent INTEGER NOT NULL, status TEXT NOT NULL, repeat INTEGER NOT NULL,
  desk TEXT NOT NULL, first_at TEXT NOT NULL, last_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id INTEGER NOT NULL REFERENCES jobs(id),
  trip_id TEXT NOT NULL, unit TEXT NOT NULL, text TEXT NOT NULL, lang TEXT NOT NULL,
  reporter_id TEXT NOT NULL, card_id TEXT, vector BLOB, at TEXT NOT NULL,
  client_id TEXT UNIQUE);
CREATE INDEX IF NOT EXISTS reports_job ON reports(job_id);
CREATE INDEX IF NOT EXISTS jobs_key ON jobs(trip_id, unit, card_id);
"""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


class Store:
    def __init__(self, path: str, content: Content, clock: Callable[[], datetime] = _utc_now):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._content = content
        self._clock = clock
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.executescript(SCHEMA)

    def add_report(
        self, *, trip_id: str, unit: str, text: str, lang: str, reporter_id: str,
        card_id: str | None, urgent: bool, vector: np.ndarray | None, client_id: str | None = None,
    ) -> dict:
        trip = self._content.trips.get(trip_id)
        if trip is None or unit not in trip["units"]:
            raise ValueError("unknown trip or unit")
        if len(text) > MAX_TEXT:
            raise ValueError(f"text is longer than {MAX_TEXT} characters")
        card = self._content.cards.get(card_id) if card_id else None
        if card_id and card is None:
            raise ValueError("unknown card")
        urgent = urgent or bool(card and card["urgent"])
        now = self._clock()
        with self._lock, self._db:
            if client_id is not None:
                seen = self._db.execute("SELECT id, job_id FROM reports WHERE client_id = ?", (client_id,)).fetchone()
                if seen:
                    return self._result(seen["id"], seen["job_id"])
            groups = card is not None and not urgent
            job = self._open_job(trip_id, unit, card_id, now) if groups else None
            if job is None:
                job_id = self._new_job(trip, unit, card, urgent, now, repeat=groups and self._seen_before(trip_id, unit, card_id))
            else:
                job_id = job
            blob = None if vector is None else np.asarray(vector, dtype=np.float32).tobytes()
            cur = self._db.execute(
                "INSERT INTO reports (job_id, trip_id, unit, text, lang, reporter_id, card_id, vector, at, client_id)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (job_id, trip_id, unit, text, lang, reporter_id, card_id, blob, _iso(now), client_id),
            )
            self._db.execute("UPDATE jobs SET last_at = ? WHERE id = ?", (_iso(now), job_id))
            return self._result(cur.lastrowid, job_id)

    def by_client_id(self, client_id: str) -> dict | None:
        """The result of the report first saved under this client_id, or None."""
        with self._lock:
            seen = self._db.execute("SELECT id, job_id FROM reports WHERE client_id = ?", (client_id,)).fetchone()
            return self._result(seen["id"], seen["job_id"]) if seen else None

    def _result(self, report_id: int, job_id: int) -> dict:
        job = self._db.execute("SELECT repeat FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return {"report_id": report_id, "job_id": job_id, "people": self._people(job_id), "repeat": bool(job["repeat"])}

    def _people(self, job_id: int) -> int:
        return self._db.execute("SELECT COUNT(DISTINCT reporter_id) FROM reports WHERE job_id = ?", (job_id,)).fetchone()[0]

    def _open_job(self, trip_id: str, unit: str, card_id: str, now: datetime) -> int | None:
        cutoff = _iso(now - timedelta(minutes=WINDOW_MINUTES))
        row = self._db.execute(
            "SELECT id FROM jobs WHERE trip_id=? AND unit=? AND card_id=? AND urgent=0 AND status!='fixed' AND last_at >= ?"
            " ORDER BY last_at DESC, id DESC LIMIT 1",
            (trip_id, unit, card_id, cutoff),
        ).fetchone()
        return row["id"] if row else None

    def _seen_before(self, trip_id: str, unit: str, card_id: str) -> bool:
        return self._db.execute(
            "SELECT 1 FROM jobs WHERE trip_id=? AND unit=? AND card_id=? AND urgent=0", (trip_id, unit, card_id)
        ).fetchone() is not None

    def _new_job(self, trip: dict, unit: str, card: dict | None, urgent: bool, now: datetime, repeat: bool) -> int:
        desk = card["desk"] if card else f"{trip['mode']}-other"
        cur = self._db.execute(
            "INSERT INTO jobs (trip_id, unit, card_id, urgent, status, repeat, desk, first_at, last_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (trip["id"], unit, card["id"] if card else None, int(urgent), "open", int(repeat), desk, _iso(now), _iso(now)),
        )
        return cur.lastrowid

    def _job_dict(self, row: sqlite3.Row) -> dict:
        reports = self._db.execute(
            "SELECT id, text, lang, at, reporter_id FROM reports WHERE job_id = ? ORDER BY id", (row["id"],)
        ).fetchall()
        trip = self._content.trips[row["trip_id"]]
        stops = trip.get("stops") or []
        nxt = trip.get("position", 0) + 1
        return {
            "id": row["id"], "trip_id": row["trip_id"], "unit": row["unit"], "card_id": row["card_id"],
            "urgent": bool(row["urgent"]), "status": row["status"],
            "people": len({r["reporter_id"] for r in reports}),
            "languages": sorted({r["lang"] for r in reports}),
            "repeat": bool(row["repeat"]), "desk": row["desk"],
            "first_at": row["first_at"], "last_at": row["last_at"],
            "next_stop": stops[nxt] if trip["mode"] == "rail" and nxt < len(stops) else None,
            "reports": [{"id": r["id"], "text": r["text"], "lang": r["lang"], "at": r["at"]} for r in reports],
        }

    def jobs(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM jobs").fetchall()
            jobs = [self._job_dict(r) for r in rows]
        jobs.sort(key=lambda j: (j["status"] == "fixed", not j["urgent"], -j["people"], j["first_at"], j["id"]))
        return jobs

    def job(self, job_id: int) -> dict:
        with self._lock:
            row = self._db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                raise KeyError(job_id)
            return self._job_dict(row)

    def set_status(self, job_id: int, status: str) -> dict:
        if status not in ("accepted", "fixed"):
            raise ValueError("status must be accepted or fixed")
        with self._lock, self._db:
            row = self._db.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                raise KeyError(job_id)
            if row["status"] == "fixed" and status != "fixed":
                raise ValueError("a fixed job cannot change")
            self._db.execute("UPDATE jobs SET status = ? WHERE id = ?", (status, job_id))
        return self.job(job_id)

    def vectors(self, trip_id: str, unit: str) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, job_id, card_id, text, lang, vector FROM reports"
                " WHERE trip_id=? AND unit=? AND vector IS NOT NULL ORDER BY id",
                (trip_id, unit),
            ).fetchall()
        return [
            {"report_id": r["id"], "job_id": r["job_id"], "card_id": r["card_id"], "text": r["text"],
             "lang": r["lang"], "vector": np.frombuffer(r["vector"], dtype=np.float32).copy()}
            for r in rows
        ]

    def reset(self) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM reports")
            self._db.execute("DELETE FROM jobs")
            self._db.execute("DELETE FROM sqlite_sequence WHERE name IN ('jobs','reports')")
