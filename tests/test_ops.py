"""Phase 3 staff routes: assign, escalate, roster, control view, analytics, SLA due times, picture buttons."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.content import load_content
from app.main import create_app
from app.store import Store
from tests.conftest import FakeEmbedder

T0 = datetime(2026, 12, 17, 6, 0, tzinfo=timezone.utc)
TRIP, UNIT = "12622-2026-12-17", "B3"
COOL, WATER = "rail-no-cooling", "rail-no-water"


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now

    def advance(self, minutes):
        self.now += timedelta(minutes=minutes)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def client(clock):
    app = create_app(load_settings(), FakeEmbedder(["cooling", "water"]), Store(":memory:", load_content(), clock))
    with TestClient(app) as c:
        yield c


def post(client, card=COOL, text="", rid="p1", unit=UNIT, **over):
    body = {"trip_id": TRIP, "unit": unit, "text": text, "lang": "en", "reporter_id": rid, "card_id": card, "urgent": False}
    r = client.post("/api/reports", json={**body, **over})
    assert r.status_code == 200, r.text
    return r.json()["job_id"]


def job(client, job_id):
    return next(j for j in client.get("/api/jobs").json()["jobs"] if j["id"] == job_id)


def test_picture_button_makes_a_new_job_without_text(client):
    jid = post(client)
    j = job(client, jid)
    assert j["status"] == "open" and j["card_id"] == COOL and j["people"] == 1 and j["reports"][0]["text"] == ""
    assert post(client, rid="p2") == jid   # Me too on the same job
    assert job(client, jid)["people"] == 2


def test_picture_button_still_refuses_urgent_and_no_card(client):
    body = {"trip_id": TRIP, "unit": UNIT, "text": "", "lang": "en", "reporter_id": "p1", "card_id": "rail-medical", "urgent": True}
    assert client.post("/api/reports", json=body).status_code == 422
    assert client.post("/api/reports", json={**body, "card_id": None, "urgent": False}).status_code == 422


def test_due_at_comes_from_the_card(client, clock):
    cards = load_content().cards
    assert [cards[c]["due_min"] for c in ("rail-medical", "rail-no-cooling", "rail-no-water", "rail-dirty-toilet", "rail-food")] == [10, 30, 45, 45, 60]
    j = job(client, post(client, WATER))
    assert j["due_at"] == (T0 + timedelta(minutes=45)).isoformat(timespec="microseconds")
    assert j["overdue"] is False and j["assigned_to"] is None and j["escalated"] == 0


def test_overdue_rules(client, clock):
    jid = post(client)   # due in 30
    clock.advance(30)
    assert job(client, jid)["overdue"] is False   # exactly at the due time is not late
    clock.advance(1)
    assert job(client, jid)["overdue"] is True
    client.post(f"/api/jobs/{jid}/status", json={"status": "accepted"})
    assert job(client, jid)["overdue"] is True   # accepted still counts
    client.post(f"/api/jobs/{jid}/status", json={"status": "fixed"})
    assert job(client, jid)["overdue"] is False   # fixed does not


def test_assign(client, clock):
    jid = post(client)
    clock.advance(5)
    r = client.post(f"/api/jobs/{jid}/assign", json={"staff_id": "S-ELE-1"})
    assert r.status_code == 200
    assert r.json()["assigned_to"] == "S-ELE-1" and r.json()["assigned_at"].startswith("2026-12-17T06:05")
    assert client.post(f"/api/jobs/{jid}/assign", json={"staff_id": "S-TTE-1"}).json()["assigned_to"] == "S-TTE-1"


def test_assign_errors(client):
    jid = post(client)
    assert client.post("/api/jobs/999/assign", json={"staff_id": "S-ELE-1"}).status_code == 404
    assert client.post("/api/jobs/999/assign", json={"staff_id": "nobody"}).status_code == 404   # job is checked first
    assert client.post(f"/api/jobs/{jid}/assign", json={"staff_id": "nobody"}).status_code == 400
    assert client.post(f"/api/jobs/{jid}/assign", json={}).status_code == 422
    client.post(f"/api/jobs/{jid}/status", json={"status": "fixed"})
    client.post(f"/api/jobs/{jid}/confirm", json={"reporter_id": "p1", "fixed": True})
    assert job(client, jid)["status"] == "closed"
    assert client.post(f"/api/jobs/{jid}/assign", json={"staff_id": "S-ELE-1"}).status_code == 409


def test_escalate(client, clock):
    jid = post(client)
    clock.advance(3)
    r = client.post(f"/api/jobs/{jid}/escalate")
    assert r.status_code == 200 and r.json()["escalated"] == 1
    first = r.json()["escalated_at"]
    clock.advance(3)
    assert client.post(f"/api/jobs/{jid}/escalate").json()["escalated_at"] == first   # repeat keeps the first time


def test_escalate_errors(client):
    assert client.post("/api/jobs/999/escalate").status_code == 404
    jid = post(client)
    client.post(f"/api/jobs/{jid}/status", json={"status": "fixed"})
    client.post(f"/api/jobs/{jid}/confirm", json={"reporter_id": "p1", "fixed": True})
    assert client.post(f"/api/jobs/{jid}/escalate").status_code == 409


def test_staff_roster(client):
    people = client.get("/api/staff").json()["staff"]
    assert 8 <= len(people) <= 14 and len({p["id"] for p in people}) == len(people)
    desks, trips = load_content().desks, load_content().trips
    for p in people:
        assert set(p) == {"id", "name", "role", "desk", "trip_id", "station", "division"}
        assert p["desk"] in desks and (p["trip_id"] in trips) != (p["station"] is not None)
    assert {p["station"] for p in people} >= {"Vijayawada", "Nagpur"}
    assert any(p["division"] == "Southern Railway, Chennai division" for p in people)


def test_control(client, clock):
    a = post(client)
    post(client, WATER, unit="A1")
    post(client, "rail-medical", text="man fainted", unit="A1", urgent=True)
    post(client, rid="p9", unit="S1")
    clock.advance(31)   # cooling jobs are late, water (45) is not, medical (10) is
    c = client.get("/api/control", params={"trip_id": TRIP}).json()
    assert c["current_stop"] == "Bhopal" and c["position"] == 4 and c["stops"][0] == "New Delhi"
    units = {u["unit"]: u for u in c["units"]}
    assert len(units) == 11
    assert units["B3"] == {"unit": "B3", "open": 1, "urgent": False, "overdue": 1}
    assert units["A1"] == {"unit": "A1", "open": 2, "urgent": True, "overdue": 1}
    assert units["B1"]["open"] == 0
    assert [j["id"] for j in c["overdue_jobs"]][0] == 3   # medical is due first
    assert a in {j["id"] for j in c["overdue_jobs"]} and len(c["overdue_jobs"]) == 3
    client.post(f"/api/jobs/{a}/status", json={"status": "fixed"})
    c = client.get("/api/control", params={"trip_id": TRIP}).json()
    assert {u["unit"]: u for u in c["units"]}["B3"]["open"] == 0


def test_control_errors_and_air(client):
    assert client.get("/api/control", params={"trip_id": "nope"}).status_code == 404
    assert client.get("/api/control").status_code == 422
    air = client.get("/api/control", params={"trip_id": "DA214-2026-12-17"}).json()
    assert air["current_stop"] is None and [u["unit"] for u in air["units"]] == ["Departure gate", "On board", "Arrival belt"]


def test_analytics_empty(client):
    a = client.get("/api/analytics").json()
    assert a["reports"] == 0 and a["jobs"] == 0 and a["merged_duplicates"] == 0
    assert a["median_accept_min"] is None and a["median_fix_min"] is None
    assert a["top_cards"] == [] and a["repeat_problems"] == 0 and a["confirmation"] == {"answers": 0, "fixed": 0, "rate": None}


def test_analytics_numbers(client, clock):
    j1 = post(client)
    post(client, rid="p2")
    post(client, rid="p3")
    j2 = post(client, WATER, unit="A1")
    clock.advance(10)
    client.post(f"/api/jobs/{j1}/status", json={"status": "accepted"})
    client.post(f"/api/jobs/{j2}/status", json={"status": "accepted"})   # 10 and 10
    clock.advance(20)
    client.post(f"/api/jobs/{j1}/status", json={"status": "fixed"})   # 30
    client.post(f"/api/jobs/{j1}/confirm", json={"reporter_id": "p1", "fixed": True})
    client.post(f"/api/jobs/{j1}/confirm", json={"reporter_id": "p2", "fixed": False})
    a = client.get("/api/analytics").json()
    assert (a["reports"], a["jobs"], a["merged_duplicates"]) == (4, 2, 2)
    assert a["median_accept_min"] == 10.0 and a["median_fix_min"] == 30.0
    assert a["top_cards"] == [{"card_id": COOL, "reports": 3, "share": 0.75}, {"card_id": WATER, "reports": 1, "share": 0.25}]
    assert a["by_trip"] == [{"trip_id": TRIP, "jobs": 2, "reports": 4}]
    assert {(u["unit"], u["jobs"], u["reports"]) for u in a["by_unit"]} == {("B3", 1, 3), ("A1", 1, 1)}
    assert a["confirmation"] == {"answers": 2, "fixed": 1, "rate": 0.5}


def test_analytics_repeat_problems(client, clock):
    j1 = post(client)
    client.post(f"/api/jobs/{j1}/status", json={"status": "fixed"})
    client.post(f"/api/jobs/{j1}/confirm", json={"reporter_id": "p1", "fixed": True})   # closed
    clock.advance(1)
    assert post(client, rid="p2") != j1   # closed job is not joined: a repeat
    assert client.get("/api/analytics").json()["repeat_problems"] == 1


def test_new_columns_survive_reset_and_old_schema_is_recreated(tmp_path, clock):
    import sqlite3
    path = str(tmp_path / "old.db")
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY, junk TEXT)")
    db.execute("PRAGMA user_version = 2")
    db.commit(); db.close()
    store = Store(path, load_content(), clock)
    assert store.jobs() == []
    assert sqlite3.connect(path).execute("PRAGMA user_version").fetchone()[0] == 3
    cols = {r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(jobs)")}
    assert {"assigned_to", "assigned_at", "escalated", "escalated_at"} <= cols
