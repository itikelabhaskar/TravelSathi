"""Score the shipped matcher on unseen reports and write evaluation/results.json.

Run from the repository root:  .venv/bin/python -m evaluation.run
Uses the local Param 2 weights by default. No remote call is made unless PARAM_BACKEND=api.
"""

import argparse
import csv
import json
import subprocess
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from itertools import combinations
from pathlib import Path
from typing import Callable, NamedTuple

import numpy as np

from app.config import load_settings
from app.content import Content, load_content
from app.embedder import REVISION, Embedder, make_embedder
from app.matching import Matcher

ROOT = Path(__file__).resolve().parent.parent
FRESH = ROOT / "evaluation" / "fresh.csv"
HELDOUT = ROOT / "TravelSathi" / "cards_test" / "heldout.csv"
REPLAY = ROOT / "TravelSathi" / "replay.csv"
OUT = ROOT / "evaluation" / "results.json"
WIDTHS = (2048, 512, 256)
MAIN_WIDTH = 2048
COSINE_THRESHOLD = 0.78
FRESH_WRITTEN_AFTER = "77b93dd"
REPLAY_CARD = {
    "no-cooling": "rail-no-cooling", "later-cooling": "rail-no-cooling",
    "dry-tap": "rail-no-water", "dirty-floor": "rail-dirty-toilet",
    "late": "air-delay", "gate-change": "air-gate", "cabin": "air-cabin-hot", "belt": "air-belt",
}
GROUPS = {
    "en": "Latin script (en, hi-Latn)", "hi-Latn": "Latin script (en, hi-Latn)",
    "hi": "Devanagari (hi, mr)", "mr": "Devanagari (hi, mr)",
    "ta": "Dravidian scripts (ta, te, kn, ml)", "te": "Dravidian scripts (ta, te, kn, ml)",
    "kn": "Dravidian scripts (ta, te, kn, ml)", "ml": "Dravidian scripts (ta, te, kn, ml)",
    "bn": "Other Indic scripts (bn, gu, pa)", "gu": "Other Indic scripts (bn, gu, pa)",
    "pa": "Other Indic scripts (bn, gu, pa)",
}


class Count(NamedTuple):
    hit: int
    total: int

    @property
    def pct(self) -> float:
        return round(100 * self.hit / self.total, 1) if self.total else 0.0

    def as_dict(self) -> dict:
        return {"hit": self.hit, "total": self.total, "pct": self.pct}

    def __str__(self) -> str:
        return f"{self.hit}/{self.total} ({self.pct}%)"


@dataclass(frozen=True)
class Result:
    set: str
    language: str
    mode: str
    expected: str | None
    ranked: list[str]
    sure: bool
    ask_urgent: bool
    text: str
    scores: tuple[float, ...] = ()
    vector: np.ndarray | None = field(default=None, compare=False)


# ---- pure scoring -------------------------------------------------------

def _real(results: list[Result]) -> list[Result]:
    return [x for x in results if x.expected is not None]


def script_group(language: str) -> str:
    return GROUPS.get(language, "Other")


def top_k(results: list[Result], k: int) -> Count:
    real = _real(results)
    return Count(sum(x.expected in x.ranked[:k] for x in real), len(real))


def top_k_by(results: list[Result], k: int, key: Callable[[Result], str]) -> dict[str, Count]:
    keys = sorted({key(x) for x in _real(results)})
    return {name: top_k([x for x in results if key(x) == name], k) for name in keys}


def off_topic_flagged(results: list[Result]) -> Count:
    off = [x for x in results if x.expected is None]
    return Count(sum(not x.sure for x in off), len(off))


def urgent_caught(results: list[Result], urgent_ids: set[str]) -> Count:
    urgent = [x for x in _real(results) if x.expected in urgent_ids]
    return Count(sum(x.ask_urgent for x in urgent), len(urgent))


def false_urgent(results: list[Result], urgent_ids: set[str]) -> Count:
    calm = [x for x in _real(results) if x.expected not in urgent_ids]
    return Count(sum(x.ask_urgent for x in calm), len(calm))


def real_not_sure(results: list[Result]) -> Count:
    real = _real(results)
    return Count(sum(not x.sure for x in real), len(real))


def _words(text: str) -> set[str]:
    kept = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text.lower())
    return set(kept.split())


def keyword_rank(text: str, cards: dict[str, list[str]]) -> tuple[list[str], float]:
    """Rank cards by the best word overlap (Jaccard) with any of their example phrases."""
    words = _words(text)
    scores = {}
    for cid, examples in cards.items():
        best = 0.0
        for example in examples:
            other = _words(example)
            union = words | other
            best = max(best, len(words & other) / len(union) if union else 0.0)
        scores[cid] = best
    ranked = sorted(scores, key=lambda c: -scores[c])
    return ranked, scores[ranked[0]] if ranked else 0.0


def pair_scores(truth: list[bool], predicted: list[bool]) -> dict:
    tp = sum(t and p for t, p in zip(truth, predicted))
    fp = sum(p and not t for t, p in zip(truth, predicted))
    fn = sum(t and not p for t, p in zip(truth, predicted))
    f1 = round(2 * tp / (2 * tp + fp + fn), 3) if tp else 0.0
    return {
        "tp": tp, "wrong_merges": fp, "missed": fn,
        "precision": Count(tp, tp + fp), "recall": Count(tp, tp + fn), "f1": f1,
    }


def same_mode_pairs(results: list[Result]) -> list[tuple[int, int, bool]]:
    """Index pairs of real reports in one travel mode; True when both have the same issue."""
    pairs = []
    for i, j in combinations(range(len(results)), 2):
        a, b = results[i], results[j]
        if a.expected is not None and b.expected is not None and a.mode == b.mode:
            pairs.append((i, j, a.expected == b.expected))
    return pairs


def best_cutoff(truth: list[bool], sims: list[float]) -> tuple[float, dict]:
    """Cutoff in 0.50..0.99 (step 0.01) with the highest F1; a tie goes to the higher cutoff."""
    best: tuple[float, dict] | None = None
    for step in range(50, 100):
        cutoff = step / 100
        scores = pair_scores(truth, [s >= cutoff for s in sims])
        if best is None or scores["f1"] >= best[1]["f1"]:
            best = (cutoff, scores)
    assert best is not None
    return best


def grouping(results: list[Result], threshold: float = COSINE_THRESHOLD) -> dict:
    pairs = same_mode_pairs(results)
    truth = [t for _, _, t in pairs]
    by_card = [results[i].ranked[0] == results[j].ranked[0] for i, j, _ in pairs]
    sims = [float(results[i].vector @ results[j].vector) for i, j, _ in pairs]
    cutoff, best = best_cutoff(truth, sims)
    return {
        "pairs": len(pairs), "true_pairs": sum(truth), "cosine_threshold": threshold,
        "same_top_card": pair_scores(truth, by_card),
        "plain_cosine": pair_scores(truth, [s >= threshold for s in sims]),
        "best_cosine": {
            "cutoff": cutoff, **best,
            "note": "cutoff chosen in hindsight on this same set, which favours cosine",
        },
    }


# ---- embedding wrappers ---------------------------------------------------

class CachedEmbedder:
    """Embeds each (instruction, text) once at full width and reuses it."""

    name = "cached"

    def __init__(self, base: Embedder):
        self._base = base
        self._cache: dict[tuple[str | None, str], np.ndarray] = {}

    @property
    def calls(self) -> int:
        return self._base.calls

    @property
    def texts(self) -> int:
        return self._base.texts

    def embed(self, texts: list[str], instruction: str | None, purpose: str) -> np.ndarray:
        missing = list(dict.fromkeys(t for t in texts if (instruction, t) not in self._cache))
        if missing:
            for t, v in zip(missing, self._base.embed(missing, instruction, purpose)):
                self._cache[(instruction, t)] = v
        return np.stack([self._cache[(instruction, t)] for t in texts])


class WidthEmbedder:
    """Keeps the first `width` numbers of each vector and rescales it to length 1."""

    name = "width"

    def __init__(self, base: CachedEmbedder, width: int):
        self._base = base
        self._width = width
        self.calls = 0
        self.texts = 0

    def embed(self, texts: list[str], instruction: str | None, purpose: str) -> np.ndarray:
        rows = self._base.embed(texts, instruction, purpose)[:, : self._width]
        norms = np.linalg.norm(rows, axis=1, keepdims=True)
        return rows / np.where(norms == 0, 1, norms)


def build_matcher(base: CachedEmbedder, content: Content, width: int | None) -> Matcher:
    embedder = base if width is None or width >= MAIN_WIDTH else WidthEmbedder(base, width)
    return Matcher(embedder, content)


# ---- loading and scoring --------------------------------------------------

def _mode_of(card: str) -> str:
    return card.split("-")[0]


def load_fresh() -> list[dict]:
    with FRESH.open(encoding="utf-8", newline="") as f:
        return [{**r, "issue": None if r["issue"] == "none" else r["issue"]} for r in csv.DictReader(f)]


def load_heldout() -> list[dict]:
    with HELDOUT.open(encoding="utf-8", newline="") as f:
        return [{"language": r["language"], "mode": _mode_of(r["card"]), "issue": r["card"], "text": r["text"]}
                for r in csv.DictReader(f)]


def load_replay() -> list[dict]:
    with REPLAY.open(encoding="utf-8", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["expected_action"] == "report"]
    out = []
    for r in rows:
        card = next(v for k, v in REPLAY_CARD.items() if r["incident"].endswith(k))
        out.append({"language": r["language"], "mode": _mode_of(card), "issue": card, "text": r["text"]})
    return out


def score_rows(rows: list[dict], matcher: Matcher, content: Content, name: str = "") -> list[Result]:
    results = []
    for row in rows:
        s = matcher.suggest(row["text"], row["mode"])
        results.append(Result(
            name, row["language"], row["mode"], row["issue"], [t.id for t in s.top], s.sure,
            s.ask_urgent, row["text"], tuple(round(t.score, 3) for t in s.top[:2]), s.vector,
        ))
    return results


def keyword_results(rows: list[dict], content: Content, name: str = "") -> list[Result]:
    results = []
    for row in rows:
        cards = {c: v["examples"] for c, v in content.cards.items() if v["mode"] == row["mode"]}
        ranked, best = keyword_rank(row["text"], cards)
        urgent = any(content.cards[c]["urgent"] for c in ranked[:2])
        results.append(Result(name, row["language"], row["mode"], row["issue"], ranked, best > 0, urgent, row["text"]))
    return results


# ---- metrics and report ---------------------------------------------------

def core_metrics(results: list[Result]) -> dict:
    return {
        "samples": {"total": len(results), "real": len(_real(results)), "off_topic": len(results) - len(_real(results))},
        "top1": top_k(results, 1), "top2": top_k(results, 2),
        "top1_by_language": top_k_by(results, 1, lambda x: x.language),
        "top2_by_language": top_k_by(results, 2, lambda x: x.language),
        "top1_by_script_group": top_k_by(results, 1, lambda x: script_group(x.language)),
        "top2_by_script_group": top_k_by(results, 2, lambda x: script_group(x.language)),
        "real_flagged_not_sure": real_not_sure(results),
    }


def fresh_metrics(results: list[Result], urgent_ids: set[str]) -> dict:
    return {
        **core_metrics(results),
        "off_topic_flagged": off_topic_flagged(results),
        "urgent_prompt_caught": urgent_caught(results, urgent_ids),
        "false_urgent_prompts": false_urgent(results, urgent_ids),
    }


def errors(results: list[Result], urgent_ids: set[str]) -> list[dict]:
    out = []
    for x in results:
        kinds = []
        if x.expected is not None and x.ranked[0] != x.expected:
            kinds.append("top1_wrong_but_in_top2" if x.expected in x.ranked[:2] else "top2_miss")
        if x.expected is None and x.sure:
            kinds.append("off_topic_not_flagged")
        if x.expected is not None and not x.sure:
            kinds.append("real_flagged_not_sure")
        if x.expected in urgent_ids and not x.ask_urgent:
            kinds.append("urgent_missed")
        if x.expected is not None and x.expected not in urgent_ids and x.ask_urgent:
            kinds.append("false_urgent_prompt")
        out.extend({
            "kind": k, "language": x.language, "mode": x.mode, "text": x.text, "expected": x.expected,
            "top_two": [{"card": c, "score": s} for c, s in zip(x.ranked[:2], x.scores)],
        } for k in kinds)
    return out


def _git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _jsonable(value):
    if isinstance(value, Count):
        return value.as_dict()
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def evaluate(embedder: Embedder, content: Content) -> dict:
    base = CachedEmbedder(embedder)
    urgent_ids = {c for c, v in content.cards.items() if v["urgent"]}
    fresh_rows = load_fresh()
    tuned_rows = {"replay": load_replay(), "heldout": load_heldout()}
    widths: dict[str, dict] = {}
    errs: list[dict] = []
    for width in WIDTHS:
        matcher = build_matcher(base, content, width)
        fresh = score_rows(fresh_rows, matcher, content, "fresh")
        entry = {
            "fresh": {**fresh_metrics(fresh, urgent_ids), "grouping": grouping(fresh)},
            "tuned_on": {n: core_metrics(score_rows(r, matcher, content, n)) for n, r in tuned_rows.items()},
        }
        widths[str(width)] = entry
        if width == MAIN_WIDTH:
            errs = errors(fresh, urgent_ids)
    baseline = {
        "fresh": fresh_metrics(keyword_results(fresh_rows, content, "fresh"), urgent_ids),
        "tuned_on": {n: core_metrics(keyword_results(r, content, n)) for n, r in tuned_rows.items()},
    }
    return _jsonable({
        "date": date.today().isoformat(),
        "backend": embedder.name,
        "model": {"name": "Param2-Embedding-1.4B", "revision": REVISION},
        "cards": {"last_changed_in": _git("log", "-n1", "--format=%h", "--", "app/content/cards.json"),
                  "fresh_reports_written_after": FRESH_WRITTEN_AFTER},
        "fresh_data": "synthetic, written by an offline text generator from issue names only",
        "samples": {"fresh": len(fresh_rows), **{f"tuned_on_{n}": len(r) for n, r in tuned_rows.items()}},
        "cosine_threshold": COSINE_THRESHOLD,
        "model_calls": {"calls": embedder.calls, "texts": embedder.texts},
        "keyword_baseline": baseline,
        "widths": widths,
        "errors_at_2048": errs,
    })


def table(res: dict) -> str:
    w = res["widths"]
    fr = w[str(MAIN_WIDTH)]["fresh"]
    kb = res["keyword_baseline"]["fresh"]

    def c(d: dict) -> str:
        return f"{d['hit']}/{d['total']}"

    lines = [f"TravelSathi evaluation, {res['date']}, backend {res['backend']}, fresh set is synthetic",
             f"{'':14}{'top1':>9}{'top2':>9}{'offtopic':>9}{'urgent':>8}{'false-u':>8}{'notsure':>8}"]
    rows = [(f"model {n}", w[n]["fresh"]) for n in w] + [("keyword", kb)]
    for name, m in rows:
        lines.append(f"{name:14}{c(m['top1']):>9}{c(m['top2']):>9}{c(m['off_topic_flagged']):>9}"
                     f"{c(m['urgent_prompt_caught']):>8}{c(m['false_urgent_prompts']):>8}{c(m['real_flagged_not_sure']):>8}")
    lines.append("top1/top2 by language at 2048 (model | keyword)")
    for lang, v in fr["top1_by_language"].items():
        lines.append(f"  {lang:8}{c(v):>6}{c(fr['top2_by_language'][lang]):>6}  |"
                     f"{c(kb['top1_by_language'][lang]):>6}{c(kb['top2_by_language'][lang]):>6}")
    lines.append("same-job pairs, same mode (* cutoff picked on this same set)")
    for width in w:
        g = w[width]["fresh"]["grouping"]
        best = g["best_cosine"]
        for key, label in (("same_top_card", "same top card"), ("plain_cosine", f"cosine>={g['cosine_threshold']}"),
                           ("best_cosine", f"best cos>={best['cutoff']:.2f}*")):
            s = g[key]
            lines.append(f"  {width:>4} {label:15}P {c(s['precision']):>9} R {c(s['recall']):>9} "
                         f"F1 {s['f1']:.3f} wrong {s['wrong_merges']}")
    for n, m in w[str(MAIN_WIDTH)]["tuned_on"].items():
        lines.append(f"tuned on, {n}: top1 {c(m['top1'])}, top2 {c(m['top2'])} (cards were improved on these)")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    embedder = make_embedder(load_settings())
    res = evaluate(embedder, load_content())
    args.out.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(table(res))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
