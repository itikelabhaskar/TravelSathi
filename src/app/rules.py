"""Refund conditions in plain code.

Each checkable rule is a function that reads facts through `Facts.get`. A missing fact raises
`Unknown`; `check` then explores both answers to find which facts could still change the result.
"""

import math
from typing import Callable

from app.content import load_content

# Sample values used to branch on a missing number; they straddle every threshold below.
SAMPLES = (0, 6, 7, 14, 15, 48, 49, 60, 61, 120, 121, 150, 151, 180, 181, 240, 300, 301, 360, 361, 1000)


class Unknown(Exception):
    def __init__(self, fact: str):
        self.fact = fact


class Facts:
    def __init__(self, values: dict):
        self._values = values

    def get(self, name: str):
        if name not in self._values:
            raise Unknown(name)
        return self._values[name]


def _result(state: str, steps: list[str] | None = None, limit: int | None = None) -> dict:
    return {"state": state, "steps": steps or [], "limit": limit}


def _operator(*steps: str, limit: int | None = None) -> dict:
    return _result("check_operator", list(steps) or ["read_rule"], limit)


def _supported(*steps: str, limit: int | None = None) -> dict:
    return _result("supported", list(steps), limit)


def r_ac(f: Facts) -> dict:
    if not f.get("ac_failed_on_my_trip"):
        return _result("no_match")
    on_train = f.get("still_on_train")
    if not on_train and not f.get("has_certificate"):
        return _operator("read_rule")
    covered = f.get("travel_class") != "other"  # every AC class is in clause 9
    if on_train:
        return _supported("get_certificate", "claim_20h") if covered else _operator("get_certificate", "read_rule")
    return _supported("claim_20h") if covered else _operator("read_rule")


def r_late(f: Facts) -> dict:
    if f.get("delay_minutes") <= 180 or f.get("travelled") or f.get("train_departed"):
        return _result("no_match")
    return _supported("file_before_departure")


def a_meal(f: Facts) -> dict:
    if not f.get("checked_in_on_time"):
        return _result("no_match")
    delay = f.get("delay_minutes")
    if delay < 120:
        return _result("no_match")
    flight = f.get("flight_minutes")
    needed = 120 if flight <= 150 else 180 if flight <= 300 else 240
    return _supported("ask_meal") if delay >= needed else _result("no_match")


def a_long(f: Facts) -> dict:
    if not f.get("domestic"):
        return _operator("read_rule")
    return _supported("choose_flight_or_refund") if f.get("delay_minutes") > 360 else _result("no_match")


def a_cancel(f: Facts) -> dict:
    choose = ("choose_flight_or_refund",)
    if f.get("cancel_notice") != "under_24_hours":
        return _supported(*choose)
    if f.get("accepted_alternative") or not f.get("contact_given"):
        return _supported(*choose)
    beyond = f.get("beyond_airline_control")
    if beyond == "yes":
        return _supported(*choose)
    flight = f.get("flight_minutes")
    limit = 5000 if flight <= 60 else 7500 if flight <= 120 else 10000
    steps = (*choose, "ask_compensation")
    return _operator(*steps, limit=limit) if beyond == "unknown" else _supported(*steps, limit=limit)


def a_look(f: Facts) -> dict:
    if not f.get("booked_direct"):
        return _operator("read_rule")
    if f.get("hours_since_booking") > 48:
        return _result("no_match")
    days = f.get("days_to_departure_at_booking")
    if days < 7:
        return _result("no_match")
    domestic = f.get("domestic")
    return _supported("cancel_free") if domestic or days > 14 else _result("no_match")


RULES: dict[str, Callable[[Facts], dict]] = {
    "R-AC": r_ac, "R-LATE": r_late, "A-MEAL": a_meal, "A-LONG": a_long, "A-CANCEL": a_cancel, "A-LOOK": a_look,
}


def _clean(spec: dict, name: str, value):
    kind = spec["type"]
    if kind == "bool" and isinstance(value, bool):
        return value
    if kind == "choice" and value in spec["options"]:
        return value
    if kind == "number" and isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            if math.isfinite(value) and value >= 0:
                return value
        except OverflowError:  # an int too large for a float
            pass
    raise ValueError(f"wrong value for {name}")


def _candidates(spec: dict) -> tuple:
    return {"bool": (True, False), "choice": tuple(spec.get("options", ())), "number": SAMPLES}[spec["type"]]


def _next_needed(fn: Callable[[Facts], dict], values: dict, specs: dict) -> set[str]:
    """Facts that must be asked next whatever the answer to the first missing fact turns out to be."""
    try:
        fn(Facts(values))
        return set()
    except Unknown as unknown:
        first = unknown.fact
    common = None
    for candidate in _candidates(specs[first]):
        needed = _next_needed(fn, {**values, first: candidate}, specs)
        common = needed if common is None else common & needed
    return {first} | (common or set())


def _amount(facts: dict) -> int | float | None:
    ac, base = facts.get("ac_fare"), facts.get("base_fare")
    if ac is None or base is None or base <= 0 or base >= ac:
        return None
    diff = round(ac - base, 2)
    return int(diff) if diff == int(diff) else diff


def check(rule_id: str, facts: dict) -> dict:
    content = load_content()
    rule = content.rules[rule_id]
    specs = content.facts
    values = {k: _clean(specs[k], k, v) for k, v in facts.items() if k in rule["facts"] and v is not None}
    fn = RULES.get(rule_id)
    if fn is None:
        return {"state": "check_operator", "missing": [], "steps": ["read_rule"], "amount": None, "limit": None}
    try:
        res = fn(Facts(values))
    except Unknown:
        needed = _next_needed(fn, values, specs)
        missing = [f for f in rule["facts"] if f in needed]
        return {"state": "ask", "missing": missing, "steps": [], "amount": None, "limit": None}
    amount = _amount(values) if rule_id == "R-AC" and res["state"] == "supported" else None
    return {"state": res["state"], "missing": [], "steps": res["steps"], "amount": amount, "limit": res["limit"]}
