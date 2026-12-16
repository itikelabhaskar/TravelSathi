"""Loads the JSON content files once into a Content object."""

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

_DIR = Path(__file__).parent


@dataclass
class Content:
    cards: dict[str, dict]
    card_decoys: list[str]
    rules: dict[str, dict]
    rule_decoys: list[str]
    cutoff: float
    facts: dict[str, dict]
    steps: dict[str, dict]
    trips: dict[str, dict]
    desks: dict[str, str]
    languages: dict[str, str]
    strings: dict[str, dict]
    staff: dict[str, dict] = field(default_factory=dict)


def _read(name: str):
    return json.loads((_DIR / name).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load_content() -> Content:
    cards, rules, ui = _read("cards.json"), _read("rules.json"), _read("ui.json")
    return Content(
        cards={c["id"]: c for c in cards["cards"]},
        card_decoys=cards["decoys"],
        rules={r["id"]: r for r in rules["rules"]},
        rule_decoys=rules["decoys"],
        cutoff=rules["cutoff"],
        facts=rules["facts"],
        steps=rules["steps"],
        trips={t["id"]: t for t in _read("trips.json")},
        desks=_read("desks.json"),
        languages=ui["languages"],
        strings=ui["strings"],
        staff={p["id"]: p for p in _read("staff.json")},
    )
