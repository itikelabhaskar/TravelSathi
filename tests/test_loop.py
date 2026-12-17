"""Close the loop: answers, majority rule, coach and updates views, search, schema change."""

import sqlite3
import threading
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.content import load_content
from app.loop import NotReporter, WrongState
from app.main import create_app
from app.store import Store
from tests.conftest import FakeEmbedder

T0 = datetime(2026, 12, 17, 6, 0, tzinfo=timezone.utc)
TRIP, UNIT = "12622-2026-12-17", "B3"
CARD = "rail-no-cooling"


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now

    def advance(self, minutes):
        self.now += timedelta(minutes=minutes)


@pytest.fixture(scope="module")
def content():
    return load_content()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(content, clock):
    return Store(":memory:", content, clock)


def add(store, who, *, card=CARD, urgent=False, text="t", unit=UNIT, **extra):
    return store.add_report(trip_id=TRIP, unit=unit, text=text, lang="en", reporter_id=who, card_id=card,
                            urgent=urgent, vector=None, **extra)


def fixed_job(store, *whos):
    """A job reported by each of whos, then fixed by staff."""
    for who in whos:
        job = add(store, who)["job_id"]
    store.set_status(job, "fixed")
    return job


# ---- majority rule -------------------------------------------------------------------------

def test_one_reporter_decides(store):
    job = fixed_job(store, "p1")
    done = store.confirm(job, "p1", True)
    assert done["status"] == "closed" and done["closed_at"] and (done["yes"], done["no"], done["my_answer"]) == (1, 0, True)


def test_one_reporter_says_still_broken_reopens(store):
    job = fixed_job(store, "p1")
    out = store.confirm(job, "p1", False)
    assert out["status"] == "open" and out["reopened"] == 1 and out["my_answer"] is None
    assert (out["yes"], out["no"]) == (0, 0)
    assert out["accepted_at"] is None and out["fixed_at"] is None and out["closed_at"] is None


def test_two_reporters_need_both_to_close(store):
    job = fixed_job(store, "p1", "p2")
    one = store.confirm(job, "p1", True)
    assert one["status"] == "fixed" and (one["yes"], one["no"]) == (1, 0)   # one "fixed" is not two
    both = store.confirm(job, "p2", True)
    assert both["status"] == "closed" and both["closed_at"] and (both["yes"], both["no"]) == (2, 0)
    tie = store.confirm(job, "p2", False)   # a changed answer breaks it: back to fixed
    assert tie["status"] == "fixed" and tie["closed_at"] is None and (tie["yes"], tie["no"]) == (1, 1)
    assert store.confirm(job, "p2", True)["status"] == "closed"


def test_three_reporters_majority_and_changed_answer(store):
    job = fixed_job(store, "p1", "p2", "p3")
    assert store.confirm(job, "p1", True)["status"] == "fixed"
    assert store.confirm(job, "p2", True)["status"] == "closed"
    assert store.confirm(job, "p3", False)["status"] == "closed"    # 2 to 1 still closes
    out = store.confirm(job, "p1", False)                           # 1 to 2 reopens
    assert out["status"] == "open" and out["reopened"] == 1


def test_three_reporters_two_yes_one_no_closes(store):
    job = fixed_job(store, "p1", "p2", "p3")
    store.confirm(job, "p1", True)
    store.confirm(job, "p2", False)   # tie, back to fixed
    last = store.confirm(job, "p3", True)
    assert last["status"] == "closed" and (last["yes"], last["no"]) == (2, 1)


def test_fifty_reporters_close_with_two_fixed_answers(store):
    job = fixed_job(store, *[f"p{i}" for i in range(50)])
    assert store.confirm(job, "p0", True)["status"] == "fixed"
    out = store.confirm(job, "p1", True)
    assert out["status"] == "closed" and out["people"] == 50
    assert store.confirm(job, "p2", False)["status"] == "closed"    # 2 to 1
    assert store.confirm(job, "p3", False)["status"] == "fixed"     # 2 to 2: not confirmed
    reopened = store.confirm(job, "p4", False)                      # 2 to 3
    assert reopened["status"] == "open" and reopened["reopened"] == 1


def test_one_still_broken_is_enough_to_reopen_among_many(store):
    job = fixed_job(store, *[f"p{i}" for i in range(50)])
    assert store.confirm(job, "p7", False)["status"] == "open"


def test_each_reporter_has_one_answer(store):
    job = fixed_job(store, "p1", "p2", "p3")
    store.confirm(job, "p1", True)
    store.confirm(job, "p1", True)
    assert store.job(job)["yes"] == 1


def test_only_reporters_answer_and_only_after_fixed(store):
    job = add(store, "p1")["job_id"]
    with pytest.raises(NotReporter):
        store.confirm(job, "stranger", True)
    with pytest.raises(WrongState):
        store.confirm(job, "p1", True)
    store.set_status(job, "accepted")
    with pytest.raises(WrongState):
        store.confirm(job, "p1", True)
    with pytest.raises(KeyError):
        store.confirm(999, "p1", True)


# ---- reopen by a new report ----------------------------------------------------------------

def test_new_report_reopens_a_fixed_job_and_clears_answers(store, clock):
    job = fixed_job(store, "p1", "p2")
    store.confirm(job, "p1", True)
    store.confirm(job, "p2", False)   # tie: fixed again
    clock.advance(5)
    new = add(store, "p3")
    out = store.job(job)
    assert new["job_id"] == job and out["status"] == "open" and out["reopened"] == 1
    assert (out["yes"], out["no"]) == (0, 0) and out["fixed_at"] is None and out["people"] == 3


def test_late_report_written_before_the_fix_joins_without_reopening(store, clock):
    job = add(store, "p1")["job_id"]
    clock.advance(10)
    store.set_status(job, "fixed")
    clock.advance(2)
    late = add(store, "p2", age_s=5 * 60)    # written 5 minutes ago, fixed 2 minutes ago
    assert late["job_id"] == job and store.job(job)["status"] == "fixed" and store.job(job)["reopened"] == 0
    fresh = add(store, "p3", age_s=60)       # written after the fix
    assert fresh["job_id"] == job and store.job(job)["status"] == "open"


def test_age_s_counts_for_the_window_and_last_report_time(store, clock):
    first = add(store, "p1")["job_id"]
    clock.advance(200)   # outside the 90-minute window
    far = add(store, "p2", age_s=3 * 3600)   # written 3 hours ago: joins the first job
    assert far["job_id"] == first
    assert store.job(first)["last_at"] == "2026-12-17T06:20:00.000000+00:00" and store.job(first)["first_at"] == "2026-12-17T06:00:00.000000+00:00"
    old = add(store, "p3", card="rail-seat", age_s=5 * 3600)   # a new job from an old report is not fresh
    assert store.job(old["job_id"])["last_at"] == "2026-12-17T04:20:00.000000+00:00"
    assert [j["card_id"] for j in store.coach(TRIP, UNIT)] == []


def test_two_phones_offline_together_for_three_hours_make_one_job(store, clock):
    clock.advance(180)
    a = add(store, "p1", age_s=180 * 60)
    b = add(store, "p2", age_s=170 * 60)
    c = add(store, "p3", age_s=100 * 60)
    assert a["job_id"] == b["job_id"] == c["job_id"] and c["people"] == 3
    assert len(store.jobs()) == 1


def test_closed_job_takes_no_reports_new_job_is_a_repeat(store, clock):
    job = fixed_job(store, "p1")
    store.confirm(job, "p1", True)
    clock.advance(5)
    new = add(store, "p2")
    assert new["job_id"] != job and new["repeat"] is True and store.job(job)["status"] == "closed"


def test_late_still_broken_on_closed_job_with_newer_open_job(store, clock):
    job = fixed_job(store, "p1", "p2")
    store.confirm(job, "p1", True)
    store.confirm(job, "p2", True)
    clock.advance(5)
    newer = add(store, "p3")["job_id"]
    out = store.confirm(job, "p2", False)   # answer stored, job stays closed and out of the active lists
    assert out["status"] == "closed" and out["reopened"] == 0 and out["my_answer"] is False and (out["yes"], out["no"]) == (1, 1)
    assert [j["job_id"] for j in store.coach(TRIP, UNIT)] == [newer]
    assert [j["status"] for j in store.jobs()] == ["open", "closed"]


def test_late_majority_still_broken_does_not_reopen_when_newer_job_exists(store, clock):
    job = fixed_job(store, "p1", "p2", "p3")
    store.confirm(job, "p1", True)
    store.confirm(job, "p2", True)
    assert store.job(job)["status"] == "closed"
    clock.advance(5)
    newer = add(store, "p4")["job_id"]
    store.confirm(job, "p1", False)
    out = store.confirm(job, "p3", False)   # 1 yes, 2 no
    assert out["status"] == "closed" and out["reopened"] == 0 and (out["yes"], out["no"]) == (1, 2)
    assert store.job(newer)["status"] == "open"


def test_late_still_broken_reopens_closed_without_a_newer_job(store):
    job = fixed_job(store, "p1", "p2", "p3")
    store.confirm(job, "p1", True)
    store.confirm(job, "p2", True)
    store.confirm(job, "p1", False)
    out = store.confirm(job, "p3", False)
    assert out["status"] == "open" and out["reopened"] == 1


# ---- staff status, order, urgent -----------------------------------------------------------

def test_staff_status_rules_and_times(store, clock):
    job = add(store, "p1")["job_id"]
    clock.advance(1)
    out = store.set_status(job, "accepted")
    assert out["accepted_at"] and out["fixed_at"] is None
    with pytest.raises(ValueError):
        store.set_status(job, "closed")
    clock.advance(1)
    assert store.set_status(job, "fixed")["fixed_at"]
    with pytest.raises(ValueError):
        store.set_status(job, "accepted")
    other = add(store, "p2", card="rail-no-water")["job_id"]
    assert store.set_status(other, "fixed")["accepted_at"] is None   # straight from open


def test_closed_sorts_last_then_fixed(store):
    done = fixed_job(store, "c1")
    store.confirm(done, "c1", True)
    a = add(store, "x1", card="rail-no-water")["job_id"]
    b = add(store, "y1", card="rail-seat")["job_id"]
    store.set_status(b, "fixed")
    assert [j["id"] for j in store.jobs()] == [a, b, done]


def test_urgent_is_never_in_coach_but_is_in_its_reporters_updates(store):
    urgent = add(store, "me", card="rail-medical")["job_id"]
    add(store, "other")
    assert [j["card_id"] for j in store.coach(TRIP, UNIT)] == [CARD]
    ups = store.updates("me")
    assert [u["job_id"] for u in ups] == [urgent] and ups[0]["urgent"] is True
    assert store.updates("someone") == []


def test_coach_order_window_and_states(store, clock):
    one = add(store, "a1", card="rail-seat")["job_id"]
    add(store, "b1")
    add(store, "b2")
    got = store.coach(TRIP, UNIT)
    assert [g["card_id"] for g in got] == [CARD, "rail-seat"] and got[0]["people"] == 2 and got[1]["job_id"] == one
    assert set(got[0]) == {"job_id", "card_id", "people", "status", "first_at"}
    clock.advance(91)
    assert store.coach(TRIP, UNIT) == []


def test_updates_window_order_and_limit(store, clock):
    first = add(store, "me")["job_id"]
    clock.advance(10)
    second = add(store, "me", card="rail-no-water")["job_id"]
    assert [u["job_id"] for u in store.updates("me")] == [second, first]
    clock.advance(24 * 60 - 5)
    assert [u["job_id"] for u in store.updates("me")] == [second]
    clock.advance(10)
    assert store.updates("me") == []


def test_staff_action_after_the_last_report_keeps_the_update_visible(store, clock):
    job = add(store, "me")["job_id"]
    clock.advance(23 * 60)
    store.set_status(job, "accepted")
    clock.advance(23 * 60)   # 46 hours after the report, 23 after the staff action
    assert [u["job_id"] for u in store.updates("me")] == [job]
    other = add(store, "me", card="rail-no-water")["job_id"]
    clock.advance(60)
    store.set_status(job, "fixed")   # newest activity now: first in the list
    assert [u["job_id"] for u in store.updates("me")] == [job, other]
    clock.advance(24 * 60 + 1)
    assert store.updates("me") == []


def test_search_window_counts_staff_actions(client, clock):
    job = post(client).json()["job_id"]
    clock.advance(23 * 60)
    status(client, job, "fixed")
    clock.advance(23 * 60)
    assert len(client.post("/api/jobs/search", json={"text": "cooling"}).json()["matches"]) == 1


def test_urgent_jobs_do_not_block_each_other_or_regular_ones(store, clock):
    job = fixed_job(store, "p1")
    store.confirm(job, "p1", True)
    add(store, "p2", card="rail-medical")   # urgent, other kind: not a newer job of the same kind
    assert store.confirm(job, "p1", False)["status"] == "open"


def test_updates_limit_20(store, content):
    cards = [c for c in content.cards.values() if c["mode"] == "rail" and not c["urgent"]]
    for i in range(25):
        for unit in ("B3", "B4", "B5", "B6", "B1", "B2", "S1", "S2", "S3", "S4"):
            if unit in content.trips[TRIP]["units"] and len(store.jobs()) < 25:
                add(store, "me", card=cards[i % len(cards)]["id"], unit=unit)
    assert len(store.jobs()) >= 21 and len(store.updates("me")) == 20


# ---- "Me too" ------------------------------------------------------------------------------

def test_me_too_text_blank_and_rules(store):
    add(store, "p1")
    again = add(store, "p2", text="")
    assert again["people"] == 2
    job = store.jobs()[0]
    assert [r["text"] for r in job["reports"]] == ["t", ""]
    with pytest.raises(ValueError):
        add(store, "p3", text="", urgent=True)
    with pytest.raises(ValueError):
        add(store, "p3", text="  ", card=None)
    with pytest.raises(ValueError):
        add(store, "p3", text="", card="rail-medical")


# ---- threads, schema, reset ----------------------------------------------------------------

def _together(fn_a, fn_b):
    gate = threading.Barrier(2)
    out = []

    def run(fn):
        gate.wait()
        try:
            out.append(fn())
        except WrongState as exc:
            out.append(exc)

    threads = [threading.Thread(target=run, args=(f,)) for f in (fn_a, fn_b)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return out


def test_two_phones_saying_fixed_together_give_one_state(store):
    for _ in range(20):
        store.reset()
        job = fixed_job(store, "p1", "p2")
        _together(lambda: store.confirm(job, "p1", True), lambda: store.confirm(job, "p2", True))
        out = store.job(job)
        assert out["status"] == "closed" and (out["yes"], out["no"]) == (2, 0) and out["reopened"] == 0


def test_two_phones_saying_broken_together_reopen_once(store):
    for _ in range(20):
        store.reset()
        job = fixed_job(store, "p1", "p2")
        _together(lambda: store.confirm(job, "p1", False), lambda: store.confirm(job, "p2", False))
        out = store.job(job)
        assert out["status"] == "open" and out["reopened"] == 1 and (out["yes"], out["no"]) == (0, 0)


def test_old_database_file_is_recreated(content, tmp_path):
    path = str(tmp_path / "old.db")
    old = sqlite3.connect(path)
    old.executescript("CREATE TABLE jobs (id INTEGER PRIMARY KEY, trip_id TEXT); INSERT INTO jobs VALUES (1, 'x');"
                      "CREATE TABLE reports (id INTEGER PRIMARY KEY, text TEXT);")
    old.commit()
    old.close()
    store = Store(path, content)
    assert store.jobs() == []
    job = add(store, "p1")["job_id"]
    store.set_status(job, "fixed")
    assert store.confirm(job, "p1", True)["status"] == "closed"
    again = Store(path, content)   # a current file is kept
    assert len(again.jobs()) == 1


def test_reset_clears_answers(store):
    job = fixed_job(store, "p1")
    store.confirm(job, "p1", True)
    store.reset()
    assert store._db.execute("SELECT COUNT(*) FROM answers").fetchone()[0] == 0
    assert add(store, "p1")["job_id"] == 1


# ---- HTTP ----------------------------------------------------------------------------------

class Tamil(FakeEmbedder):
    """Fake embedder that also knows a Tamil word for cooling."""

    def __init__(self):
        super().__init__(["cooling", "water", "toilet"])
        self.log = []

    def vector(self, text):
        return super().vector(text.replace("குளிர்", "cooling"))

    def embed(self, texts, instruction, purpose):
        self.log.append((list(texts), instruction, purpose))
        return super().embed(texts, instruction, purpose)


@pytest.fixture
def emb():
    return Tamil()


@pytest.fixture
def client(emb, clock, content):
    app = create_app(load_settings(), emb, Store(":memory:", content, clock))
    with TestClient(app) as c:
        yield c


def post(client, who="p1", **over):
    body = {"trip_id": TRIP, "unit": UNIT, "text": "ac is dead", "lang": "en", "reporter_id": who,
            "card_id": CARD, "urgent": False, **over}
    return client.post("/api/reports", json=body)


def status(client, job, value):
    return client.post(f"/api/jobs/{job}/status", json={"status": value})


def confirm(client, job, who, fixed):
    return client.post(f"/api/jobs/{job}/confirm", json={"reporter_id": who, "fixed": fixed})


def test_confirm_codes_and_update_shape(client):
    job = post(client).json()["job_id"]
    assert confirm(client, job, "p1", True).status_code == 409   # open
    status(client, job, "accepted")
    assert confirm(client, job, "p1", True).status_code == 409   # accepted
    status(client, job, "fixed")
    assert confirm(client, job, "stranger", True).status_code == 403
    assert confirm(client, 999, "p1", True).status_code == 404
    assert client.post(f"/api/jobs/{job}/confirm", json={"reporter_id": "p1", "fixed": "yes"}).status_code == 422
    assert client.post(f"/api/jobs/{job}/confirm", json={"reporter_id": "", "fixed": True}).status_code == 422
    out = confirm(client, job, "p1", True)
    assert out.status_code == 200
    assert set(out.json()) == {"job_id", "trip_id", "unit", "card_id", "urgent", "status", "people", "reopened", "yes", "no",
                               "my_answer", "first_at", "accepted_at", "fixed_at", "closed_at"}
    assert out.json()["status"] == "closed" and out.json()["my_answer"] is True


def test_staff_cannot_set_closed(client):
    job = post(client).json()["job_id"]
    assert status(client, job, "closed").status_code == 422


def test_me_too_is_a_report_without_a_model_call_and_counts_once(client, emb):
    first = post(client, "p1").json()
    calls = len(emb.log)
    a = post(client, "p2", text="", client_id="tap-1").json()
    b = post(client, "p2", text="", client_id="tap-1").json()
    assert a == b and a["people"] == 2 and a["job_id"] == first["job_id"]
    assert len(emb.log) == calls
    job = client.get("/api/jobs").json()["jobs"][0]
    assert [r["text"] for r in job["reports"]] == ["ac is dead", ""]
    why = client.get(f"/api/jobs/{first['job_id']}/why").json()
    assert why["reports"][1]["text"] == "" and why["reports"][1]["scores"] == []


def test_blank_text_rules_over_http(client):
    assert post(client, text="").status_code == 200
    assert post(client, text="", urgent=True).status_code == 422
    assert post(client, text="", card_id=None).status_code == 422
    assert post(client, text="", card_id="rail-medical").status_code == 422
    assert post(client, text="x" * 501).status_code == 422


def test_age_s_limits(client):
    assert post(client, age_s=0).status_code == 200
    assert post(client, age_s=86400).status_code == 200
    assert post(client, age_s=-1).status_code == 422
    assert post(client, age_s=86401).status_code == 422
    assert post(client, age_s="soon").status_code == 422


def test_coach_route(client):
    post(client, "p1")
    post(client, "p2")
    post(client, "p3", card_id="rail-medical", urgent=True)
    got = client.get("/api/coach", params={"trip_id": TRIP, "unit": UNIT}).json()
    assert [j["card_id"] for j in got["jobs"]] == [CARD] and got["jobs"][0]["people"] == 2
    assert client.get("/api/coach", params={"trip_id": "nope", "unit": UNIT}).status_code == 422
    assert client.get("/api/coach", params={"trip_id": TRIP, "unit": "ZZ"}).status_code == 422
    assert client.get("/api/coach", params={"trip_id": TRIP}).status_code == 422


def test_updates_route(client):
    job = post(client, "me").json()["job_id"]
    urgent = post(client, "me", card_id="rail-medical", urgent=True).json()["job_id"]
    ups = client.get("/api/updates", params={"reporter_id": "me"}).json()["jobs"]
    assert [u["job_id"] for u in ups] == [urgent, job]
    assert client.get("/api/updates", params={"reporter_id": "nobody"}).json() == {"jobs": []}
    assert client.get("/api/updates").status_code == 422


def test_reporter_id_never_in_replies(client):
    who = "secret-phone-7f3a"
    job = post(client, who).json()["job_id"]
    post(client, who, card_id="rail-medical", urgent=True)
    status(client, job, "fixed")
    texts = [client.get("/api/jobs").text, client.get(f"/api/jobs/{job}/why").text,
             client.get("/api/coach", params={"trip_id": TRIP, "unit": UNIT}).text,
             client.post("/api/jobs/search", json={"text": "ac"}).text]
    assert not [t for t in texts if who in t]


def test_search_finds_tamil_from_english_and_urgent_by_text(client, emb):
    ta = post(client, "p1", lang="ta", text="குளிர் காற்று வரவில்லை").json()["job_id"]
    post(client, "p2", card_id="rail-no-water", text="water tap dry")
    urgent = post(client, "p3", card_id="rail-medical", urgent=True, text="Passenger FAINTED near seat").json()["job_id"]
    got = client.post("/api/jobs/search", json={"text": "cooling"}).json()["matches"]
    assert got[0]["job_id"] == ta and got[0]["lang"] == "ta" and got[0]["score"] > 0.9
    assert all(m["job_id"] != urgent for m in got)
    assert emb.log[-1][1:] == ("Cluster identical physical maintenance, delay, or safety issues in transit", "staff search")
    got = client.post("/api/jobs/search", json={"text": "fainted"}).json()["matches"]
    assert got[-1]["job_id"] == urgent and got[-1]["score"] is None
    assert [m["score"] is None for m in got] == sorted(m["score"] is None for m in got)
    assert set(got[0]) == {"job_id", "report_id", "text", "lang", "score", "same_issue"}


def test_search_best_report_per_job_blank_limit_and_age(client, emb, clock):
    post(client, "p1", text="cooling is off")
    post(client, "p2", text="no cooling at all cooling")
    assert len(client.post("/api/jobs/search", json={"text": "cooling"}).json()["matches"]) == 1
    for bad in ("  ", "x" * 501):
        assert client.post("/api/jobs/search", json={"text": bad}).status_code == 422
    clock.advance(25 * 60)
    assert client.post("/api/jobs/search", json={"text": "cooling"}).json()["matches"] == []


def test_search_with_the_model_down_is_503(client, emb):
    emb.fail = True
    r = client.post("/api/jobs/search", json={"text": "cooling"})
    assert r.status_code == 503 and isinstance(r.json()["detail"], str)


def test_demo_reset_clears_answers(client):
    client.headers["X-TravelSathi-Demo"] = "1"
    job = post(client).json()["job_id"]
    status(client, job, "fixed")
    confirm(client, job, "p1", True)
    assert client.post("/api/demo/reset").json() == {"ok": True}
    assert client.get("/api/jobs").json() == {"jobs": []}


@pytest.mark.model
@pytest.mark.xdist_group("model")
@pytest.mark.timeout(600)
def test_real_model_search_finds_tamil_from_english(content):
    from app.embedder import make_embedder

    app = create_app(load_settings(), make_embedder(load_settings()), Store(":memory:", content))
    with TestClient(app) as c:
        ta = post(c, "p1", lang="ta", text="ஏசி ஓடுது ஆனா குளிர்ந்த காற்று வரல.").json()["job_id"]
        post(c, "p2", card_id="rail-no-water", text="water tap is dry")
        got = c.post("/api/jobs/search", json={"text": "air conditioning is not cooling"}).json()["matches"]
        assert got[0]["job_id"] == ta


def test_search_puts_jobs_about_the_same_issue_first():
    import numpy as np
    from app.search import rank
    vec = lambda *v: np.array(v, dtype=np.float32).tobytes()   # noqa: E731
    row = lambda i, card, v: {"report_id": i, "job_id": i, "text": f"t{i}", "lang": "en", "vector": v, "card_id": card}   # noqa: E731
    rows = [row(1, "rail-crowding", vec(0.9, 0)), row(2, "rail-no-cooling", vec(0.8, 0))]
    query = np.array([1, 0], dtype=np.float32)
    got = rank(query, "ac", rows, {"rail-no-cooling"})
    assert [(m["job_id"], m["same_issue"]) for m in got] == [(2, True), (1, False)]
    assert [(m["job_id"], m["same_issue"]) for m in rank(query, "ac", rows)] == [(1, None), (2, None)]
