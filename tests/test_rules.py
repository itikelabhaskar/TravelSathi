import pytest

from app.rules import check

AC = "R-AC"


def run(rule, facts=None, **kw):
    return check(rule, facts if facts is not None else kw)


def expect(res, state, steps=None, missing=None, amount=None, limit=None):
    assert res["state"] == state
    if steps is not None:
        assert res["steps"] == steps
    if missing is not None:
        assert res["missing"] == missing
    assert res["amount"] == amount and res["limit"] == limit


CASES = [
    # (rule, facts, state, steps, amount, limit)
    (AC, dict(ac_failed_on_my_trip=False), "no_match", [], None, None),
    (AC, dict(ac_failed_on_my_trip=True, still_on_train=True, travel_class="3A"), "supported", ["get_certificate", "claim_20h"], None, None),
    (AC, dict(ac_failed_on_my_trip=True, still_on_train=False, has_certificate=True, travel_class="3A"), "supported", ["claim_20h"], None, None),
    (AC, dict(ac_failed_on_my_trip=True, still_on_train=False, has_certificate=False, travel_class="3A"), "check_operator", ["read_rule"], None, None),
    (AC, dict(ac_failed_on_my_trip=True, still_on_train=True, travel_class="other"), "check_operator", ["get_certificate", "read_rule"], None, None),
    (AC, dict(ac_failed_on_my_trip=True, still_on_train=True, travel_class="3A", ac_fare=1450, base_fare=520), "supported", None, 930, None),
    (AC, dict(ac_failed_on_my_trip=True, still_on_train=True, travel_class="3A", ac_fare=1450), "supported", None, None, None),
    (AC, dict(ac_failed_on_my_trip=True, still_on_train=True, travel_class="3A", ac_fare=500, base_fare=520), "supported", None, None, None),
    ("R-LATE", dict(delay_minutes=180), "no_match", [], None, None),
    ("R-LATE", dict(delay_minutes=181, travelled=False, train_departed=False), "supported", ["file_before_departure"], None, None),
    ("R-LATE", dict(delay_minutes=181, travelled=True), "no_match", [], None, None),
    ("R-LATE", dict(delay_minutes=181, travelled=False, train_departed=True), "no_match", [], None, None),
    ("A-MEAL", dict(checked_in_on_time=True, delay_minutes=120, flight_minutes=150), "supported", ["ask_meal"], None, None),
    ("A-MEAL", dict(checked_in_on_time=True, delay_minutes=120, flight_minutes=151), "no_match", [], None, None),
    ("A-MEAL", dict(checked_in_on_time=True, delay_minutes=180, flight_minutes=300), "supported", ["ask_meal"], None, None),
    ("A-MEAL", dict(checked_in_on_time=True, delay_minutes=180, flight_minutes=301), "no_match", [], None, None),
    ("A-MEAL", dict(checked_in_on_time=True, delay_minutes=240, flight_minutes=301), "supported", ["ask_meal"], None, None),
    ("A-MEAL", dict(checked_in_on_time=False, delay_minutes=240, flight_minutes=301), "no_match", [], None, None),
    ("A-LONG", dict(domestic=True, delay_minutes=360), "no_match", [], None, None),
    ("A-LONG", dict(domestic=True, delay_minutes=361), "supported", ["choose_flight_or_refund"], None, None),
    ("A-LONG", dict(domestic=False, delay_minutes=400), "check_operator", ["read_rule"], None, None),
]
for notice in ("14_days_or_more", "1_to_14_days"):
    CASES.append(("A-CANCEL", dict(cancel_notice=notice), "supported", ["choose_flight_or_refund"], None, None))
U = dict(cancel_notice="under_24_hours")
CASES += [
    ("A-CANCEL", {**U, "accepted_alternative": True}, "supported", ["choose_flight_or_refund"], None, None),
    ("A-CANCEL", {**U, "accepted_alternative": False, "contact_given": False}, "supported", ["choose_flight_or_refund"], None, None),
    ("A-CANCEL", {**U, "accepted_alternative": False, "contact_given": True, "beyond_airline_control": "yes"}, "supported", ["choose_flight_or_refund"], None, None),
    ("A-CANCEL", {**U, "accepted_alternative": False, "contact_given": True, "beyond_airline_control": "unknown", "flight_minutes": 135}, "check_operator", ["choose_flight_or_refund", "ask_compensation"], None, 10000),
]
for flight, limit in [(60, 5000), (61, 7500), (120, 7500), (121, 10000)]:
    CASES.append(("A-CANCEL", {**U, "accepted_alternative": False, "contact_given": True, "beyond_airline_control": "no", "flight_minutes": flight}, "supported", ["choose_flight_or_refund", "ask_compensation"], None, limit))
CASES += [
    ("A-LOOK", dict(booked_direct=True, hours_since_booking=48, days_to_departure_at_booking=7, domestic=True), "supported", ["cancel_free"], None, None),
    ("A-LOOK", dict(booked_direct=True, hours_since_booking=49, days_to_departure_at_booking=7, domestic=True), "no_match", [], None, None),
    ("A-LOOK", dict(booked_direct=True, hours_since_booking=48, days_to_departure_at_booking=6, domestic=True), "no_match", [], None, None),
    ("A-LOOK", dict(booked_direct=True, hours_since_booking=10, days_to_departure_at_booking=14, domestic=False), "no_match", [], None, None),
    ("A-LOOK", dict(booked_direct=True, hours_since_booking=10, days_to_departure_at_booking=15, domestic=False), "supported", ["cancel_free"], None, None),
    ("A-LOOK", dict(booked_direct=False), "check_operator", ["read_rule"], None, None),
]


@pytest.mark.parametrize("rule, facts, state, steps, amount, limit", CASES)
def test_rule_table(rule, facts, state, steps, amount, limit):
    res = check(rule, facts)
    assert res["state"] == state
    if steps is not None:
        assert res["steps"] == steps
    assert res["amount"] == amount and res["limit"] == limit
    assert res["missing"] == []


@pytest.mark.parametrize("cls", ["1A", "2A", "3A", "CC", "EC"])
def test_ac_every_ac_class_supported(cls):
    on = check(AC, dict(ac_failed_on_my_trip=True, still_on_train=True, travel_class=cls))
    assert on["state"] == "supported" and on["steps"] == ["get_certificate", "claim_20h"]
    off = check(AC, dict(ac_failed_on_my_trip=True, still_on_train=False, has_certificate=True, travel_class=cls))
    assert off["state"] == "supported" and off["steps"] == ["claim_20h"]


def test_ac_zero_base_fare_gives_no_amount():
    res = check(AC, dict(ac_failed_on_my_trip=True, still_on_train=True, travel_class="3A", ac_fare=1450, base_fare=0))
    assert res["amount"] is None


def test_huge_number_is_rejected():
    with pytest.raises(ValueError):
        check("R-LATE", {"delay_minutes": 10**400})


def test_ac_missing_class():
    res = check(AC, dict(ac_failed_on_my_trip=True, still_on_train=True))
    assert res["state"] == "ask" and res["missing"] == ["travel_class"] and res["steps"] == []


def test_ac_failed_false_asks_nothing():
    assert check(AC, dict(ac_failed_on_my_trip=False))["missing"] == []


@pytest.mark.parametrize("rule", ["R-AC", "R-LATE", "A-MEAL", "A-LONG", "A-CANCEL", "A-LOOK"])
def test_empty_facts_ask_first_fact(rule):
    from app.content import load_content

    res = check(rule, {})
    first = load_content().rules[rule]["facts"][0]
    assert res["state"] == "ask" and res["missing"][0] == first
    assert "ac_fare" not in res["missing"] and "base_fare" not in res["missing"]


def test_missing_skips_facts_that_cannot_matter():
    assert check("R-LATE", {"delay_minutes": 100})["state"] == "no_match"
    assert check("R-LATE", {"delay_minutes": 200})["missing"] == ["travelled"]
    assert check("A-LOOK", {"booked_direct": True, "hours_since_booking": 49})["state"] == "no_match"


@pytest.mark.parametrize("rule", ["R-CANCEL", "R-CONNECT", "A-STAY", "A-NAME", "A-REFUND"])
def test_uncheckable_rules(rule):
    res = check(rule, {})
    assert res["state"] == "check_operator" and res["steps"] == ["read_rule"] and res["missing"] == []


def test_unknown_rule():
    with pytest.raises(KeyError):
        check("X-1", {})


@pytest.mark.parametrize("bad", ["abc", -5, True, float("nan")])
def test_wrong_number_type(bad):
    with pytest.raises(ValueError):
        check("R-LATE", {"delay_minutes": bad})


def test_wrong_other_types():
    with pytest.raises(ValueError):
        check(AC, {"ac_failed_on_my_trip": "yes"})
    with pytest.raises(ValueError):
        check(AC, {"ac_failed_on_my_trip": True, "still_on_train": True, "travel_class": "9Z"})
