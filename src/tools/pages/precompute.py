"""Compute Param 2 results in advance for the static Pages copy. Run locally with the real weights.

    .venv/bin/python tools/pages/precompute.py

Texts: the sample strings in app/content, evaluation/fresh.csv, evaluation/tune.csv, the rule texts and the
refund-search texts used in tests. The sealed blind set is never read. Every text is masked first, as the
server does. Output: tools/pages/data.json.
"""

import base64
import csv
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.config import load_settings  # noqa: E402
from app.content import load_content  # noqa: E402
from app.embedder import make_embedder  # noqa: E402
from app.main import _clean  # noqa: E402
from app.matching import Matcher  # noqa: E402

PREFIX = 256
OUT = Path(__file__).with_name("data.json")
# Refund-search texts used in tests/test_api.py and the browser tests.
TEST_QUESTIONS = [("rail", "cooling"), ("rail", "ac"), ("rail", "PNR 245-8916302")]


def prefix_b64(vector: np.ndarray) -> str:
    """First 256 numbers, renormalised, as float16 (little endian) in base64."""
    v = np.asarray(vector, dtype=np.float32)[:PREFIX]
    v = v / np.linalg.norm(v)
    return base64.b64encode(v.astype("<f2").tobytes()).decode()


def collect(content) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """(report texts, question texts), each by travel mode."""
    reports: dict[str, set[str]] = {"rail": set(), "air": set()}
    questions: dict[str, set[str]] = {"rail": set(), "air": set()}
    for key, by_lang in content.strings.items():
        if key.startswith("sample_") and key[7:] in content.cards:
            mode = content.cards[key[7:]]["mode"]
            for text in by_lang.values():
                reports[mode].add(text)
                questions[mode].add(text)
        if key.startswith(("ask_rail_", "ask_air_")):   # the example questions on the rights screen
            questions[key.split("_")[1]].update(by_lang.values())
    for name in ("fresh.csv", "tune.csv"):   # never evaluation/blind*, never .local/sealed
        with open(ROOT / "evaluation" / name, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                reports[row["mode"]].add(row["text"])
    for rule in content.rules.values():
        questions[rule["mode"]].add(rule["search"])
    for mode, text in TEST_QUESTIONS:
        questions[mode].add(text)
    return reports, questions


def main() -> None:
    content = load_content()
    embedder = make_embedder(load_settings())
    matcher = Matcher(embedder, content)
    reports, questions = collect(content)
    suggest: dict[str, dict] = {}
    for mode, texts in reports.items():
        out = suggest[mode] = {}
        for raw in sorted(texts):
            text = _clean(raw)
            if text in out:
                continue
            found = matcher.suggest(text, mode)
            shares = matcher.score_cards(found.vector, mode)[:3]
            out[text] = {
                "sure": found.sure, "ask_urgent": found.ask_urgent,
                "suggestions": [{"card_id": s.id, "score": round(s.score, 4)} for s in found.top[:2]],
                "scores": [{"card_id": s.id, "score": round(s.score, 4)} for s in shares],
                "vec": prefix_b64(found.vector),
            }
    rules: dict[str, dict] = {}
    for mode, texts in questions.items():
        out = rules[mode] = {}
        for raw in sorted(texts):
            text = _clean(raw)
            found = matcher.search_rights(text, mode)
            out[text] = {"found": bool(found.rules or found.passages),
                         "matches": [{"rule_id": s.id, "score": round(s.score, 4)} for s in found.rules],
                         "passages": [{"id": s.id, "score": round(s.score, 4)} for s in found.passages]}
    data = {"prefix": PREFIX, "suggest": suggest, "rules": rules}
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    n = sum(len(v) for v in suggest.values())
    print(f"{n} report texts, {sum(len(v) for v in rules.values())} questions, {OUT.stat().st_size} bytes, "
          f"{embedder.calls} model calls, {embedder.texts} texts", file=sys.stderr)


if __name__ == "__main__":
    main()
