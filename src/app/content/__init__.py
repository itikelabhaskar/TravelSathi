"""Loads the JSON content files once into a Content object."""

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

_DIR = Path(__file__).parent
PASSAGE_KEYS = ("id", "mode", "title", "text", "document", "clause", "page", "source")   # what the browser gets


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
    passages: dict[str, dict] = field(default_factory=dict)   # source-linked summaries of official documents
    passage_cutoff: float = 1.0


def _read(name: str):
    return json.loads((_DIR / name).read_text(encoding="utf-8"))


def passage(p: dict, documents: dict[str, dict]) -> dict:
    """One summary with its document's travel mode, name and page link filled in."""
    doc = documents[p["doc"]]
    return {**p, "mode": doc["mode"], "document": doc["name"], "source": f"{doc['url']}#page={p['page']}"}


def public_passage(p: dict) -> dict:
    """Match the dated source, but never present superseded cutoffs as advice."""
    card = {k: p[k] for k in PASSAGE_KEYS}
    if revision := p.get("update"):
        card.update(title=revision["title"], text=revision["text"], update_url=revision["url"])
    return card


@lru_cache(maxsize=1)
def load_content() -> Content:
    cards, rules, ui = _read("cards.json"), _read("rules.json"), _read("ui.json")
    extracts = _read("passages.json")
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
        passages={p["id"]: passage(p, extracts["documents"]) for p in extracts["passages"]},
        passage_cutoff=extracts["cutoff"],
    )
