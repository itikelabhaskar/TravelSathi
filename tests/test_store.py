import threading
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from app.content import load_content
from app.store import Store

T0 = datetime(2026, 12, 17, 6, 0, tzinfo=timezone.utc)
RAIL = "12622-2026-12-17"
AIR = "DA214-2026-12-17"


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


def report(store, n=1, *, trip=RAIL, unit="B3", card="rail-no-cooling", urgent=False, lang="hi", who=None, vector=None, client_id=None, text="text"):
    return store.add_report(
        trip_id=trip, unit=unit, text=text, lang=lang, reporter_id=who or f"p{n}",
        card_id=card, urgent=urgent, vector=vector, client_id=client_id,
    )


def test_three_languages_one_job(store):
    for i, lang in enumerate(["te", "hi", "ta"]):
        r = report(store, i, lang=lang)
    assert r["people"] == 3 and r["repeat"] is False
    jobs = store.jobs()
    assert len(jobs) == 1 and jobs[0]["languages"] == ["hi", "ta", "te"]
    assert [x["lang"] for x in jobs[0]["reports"]] == ["te", "hi", "ta"]


def test_same_phone_counts_once(store):
    report(store, who="phone-1")
    r = report(store, who="phone-1")
    assert r["people"] == 1 and len(store.jobs()[0]["reports"]) == 2


def test_other_coach_other_trip_other_card_stay_apart(store):
    report(store, 1)
    report(store, 2, unit="B4")
    report(store, 3, trip="12622-2026-12-18")
    report(store, 4, card="rail-no-water")
    assert len(store.jobs()) == 4


def test_window(store, clock):
    first = report(store, 1)
    clock.advance(90)
    joined = report(store, 2)
    assert joined["job_id"] == first["job_id"] and joined["people"] == 2
    clock.advance(91)
    late = report(store, 3)
    assert late["job_id"] != first["job_id"] and late["repeat"] is True and late["people"] == 1


def test_new_report_reopens_a_fixed_job(store):
    first = report(store, 1)
    store.set_status(first["job_id"], "fixed")
    again = report(store, 2)
    job = store.job(first["job_id"])
    assert again["job_id"] == first["job_id"] and again["repeat"] is False
    assert job["status"] == "open" and job["reopened"] == 1 and job["fixed_at"] is None


def test_accepted_job_still_joins(store):
    first = report(store, 1)
    store.set_status(first["job_id"], "accepted")
    assert report(store, 2)["job_id"] == first["job_id"]


def test_urgent_never_groups(store):
    a = report(store, 1, card="rail-medical")
    b = report(store, 2, card="rail-medical")
    assert a["job_id"] != b["job_id"]
    assert all(j["urgent"] for j in store.jobs())
    c = report(store, 3, card=None, urgent=True)
    job = store.job(c["job_id"])
    assert job["desk"] == "rail-other" and job["card_id"] is None and job["urgent"] is True
    d = report(store, 4, trip=AIR, unit="On board", card=None, urgent=True)
    assert store.job(d["job_id"])["desk"] == "air-other"


def test_unmatched_never_groups(store):
    a = report(store, 1, card=None)
    b = report(store, 2, card=None)
    assert a["job_id"] != b["job_id"]
    assert store.job(a["job_id"])["desk"] == "rail-other" and a["repeat"] is False


def test_desk_from_card(store):
    r = report(store, 1, card="rail-no-water")
    assert store.job(r["job_id"])["desk"] == "rail-water"


def test_priority(store, clock):
    old = report(store, 1, unit="A1")
    clock.advance(1)
    crowd = [report(store, i, unit="A2", card="rail-no-water", who=f"c{i}") for i in range(2)]
    clock.advance(1)
    urgent = report(store, 9, unit="A2", card="rail-medical")
    clock.advance(1)
    solo = report(store, 8, unit="B1")
    fixed = report(store, 7, unit="S1", card="rail-seat", who="f1")
    report(store, 6, unit="S1", card="rail-seat", who="f2")
    store.set_status(fixed["job_id"], "fixed")
    order = [j["id"] for j in store.jobs()]
    assert order == [urgent["job_id"], crowd[0]["job_id"], old["job_id"], solo["job_id"], fixed["job_id"]]


def test_concurrent_reports(store):
    threads = [threading.Thread(target=report, args=(store, i), kwargs={"who": f"t{i}"}) for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    jobs = store.jobs()
    assert len(jobs) == 1 and jobs[0]["people"] == 8


def test_next_stop(store):
    assert store.job(report(store, 1)["job_id"])["next_stop"] == "Nagpur"
    r = report(store, 2, trip="12622-2026-12-18")
    assert store.job(r["job_id"])["next_stop"] == "Agra Cantt"
    a = report(store, 3, trip=AIR, unit="On board", card="air-delay")
    assert store.job(a["job_id"])["next_stop"] is None


def test_next_stop_at_last_stop(clock):
    import copy

    own = copy.deepcopy(load_content())
    own.trips[RAIL]["position"] = 8
    s = Store(":memory:", own, clock)
    assert s.job(report(s, 1)["job_id"])["next_stop"] is None
    assert load_content().trips[RAIL]["position"] == 4


def test_job_unknown(store):
    with pytest.raises(KeyError):
        store.job(99)
    with pytest.raises(KeyError):
        store.set_status(99, "fixed")


def test_set_status_validates(store):
    r = report(store, 1)
    with pytest.raises(ValueError):
        store.set_status(r["job_id"], "closed")
    assert store.set_status(r["job_id"], "accepted")["status"] == "accepted"


def test_fixed_job_cannot_change(store):
    r = report(store, 1)
    fixed = store.set_status(r["job_id"], "fixed")
    assert store.set_status(r["job_id"], "fixed") == fixed
    with pytest.raises(ValueError):
        store.set_status(r["job_id"], "accepted")
    with pytest.raises(ValueError):
        store.set_status(r["job_id"], "bogus")
    assert store.job(r["job_id"])["status"] == "fixed"


def test_bad_trip_unit_text(store):
    with pytest.raises(ValueError):
        report(store, trip="nope")
    with pytest.raises(ValueError):
        report(store, unit="Z9")
    with pytest.raises(ValueError):
        report(store, text="x" * 501)


def test_vectors(store):
    v = np.arange(4, dtype=np.float32)
    r = report(store, 1, vector=v, text="with")
    report(store, 2, vector=None, text="without")
    rows = store.vectors(RAIL, "B3")
    assert len(rows) == 1
    assert rows[0]["report_id"] == r["report_id"] and rows[0]["card_id"] == "rail-no-cooling"
    assert rows[0]["text"] == "with" and rows[0]["lang"] == "hi" and rows[0]["job_id"] == r["job_id"]
    assert np.array_equal(rows[0]["vector"], v)
    assert store.vectors(RAIL, "B4") == []


def test_survives_restart(tmp_path, content, clock):
    path = str(tmp_path / "t.db")
    s = Store(path, content, clock)
    report(s, 1)
    report(s, 2)
    before = s.jobs()
    s2 = Store(path, content, clock)
    assert s2.jobs() == before


def test_reset(store):
    report(store, 1)
    store.reset()
    assert store.jobs() == []
    assert report(store, 2)["job_id"] == 1


def test_repeated_client_id_saves_once(store):
    first = report(store, 1, client_id="c-1")
    second = report(store, 2, client_id="c-1", who="other")
    assert second["report_id"] == first["report_id"] and second["job_id"] == first["job_id"]
    assert second["people"] == 1
    assert len(store.jobs()[0]["reports"]) == 1
    report(store, 3, who="third")
    assert report(store, 1, client_id="c-1")["people"] == 2  # current people count
    store.set_status(first["job_id"], "fixed")
    again = report(store, 1, client_id="c-1")
    assert again["job_id"] == first["job_id"] and again["report_id"] == first["report_id"]
    assert len(store.jobs()) == 1


def test_missing_client_ids_do_not_collide(store):
    a = report(store, 1)
    b = report(store, 2)
    c = report(store, 3, client_id=None)
    assert len({a["report_id"], b["report_id"], c["report_id"]}) == 3
