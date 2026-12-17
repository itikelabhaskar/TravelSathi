"""Score the matcher and write evaluation/results.json (tuning sets) or blind_results.json (sealed set).

Run from the repository root:
  .venv/bin/python -m evaluation.run                   score all tuning sets, old version (v1) and new (v2)
  .venv/bin/python -m evaluation.run --blind PATH      score the sealed blind file once, v1 next to v2
Uses the local Param 2 weights by default. No remote call is made unless PARAM_BACKEND=api.
"""

import argparse
import csv
import hashlib
import json
import subprocess
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import date
from itertools import combinations
from pathlib import Path
from typing import Callable, NamedTuple

import numpy as np

from app.config import load_settings
from app.content import Content, load_content
from app.embedder import REVISION, Embedder, make_embedder
from app.matching import (ASK_URGENT_SHARE, CARD_INSTRUCTION, SURE_SHARE, TEMPERATURE, Matcher, Scored,
                          Suggestion)
from evaluation import ROOT, SOURCE

FRESH = ROOT / "evaluation" / "fresh.csv"
TUNE = ROOT / "evaluation" / "tune.csv"
CARDS_V1 = ROOT / "evaluation" / "cards_v1.json"
BLIND_HASH = ROOT / "evaluation" / "blind.sha256"
BLIND_OUT = ROOT / "evaluation" / "blind_results.json"
BOOTSTRAPS = 2000
HELDOUT = ROOT / "evaluation" / "fixtures" / "heldout.csv"
REPLAY = ROOT / "evaluation" / "fixtures" / "replay.csv"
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


class LegacyMatcher:
    """Version 1 of the matcher: raw cosine, best example per card, "sure" when above the best decoy.

    The urgent question is asked when either of the two best cards is urgent. Kept only to compare with v2.
    """

    def __init__(self, embedder: Embedder, content: Content):
        self._embedder = embedder
        self._content = content
        examples = [(cid, ex) for cid, c in content.cards.items() for ex in c["examples"]]
        vecs = embedder.embed([e for _, e in examples] + content.card_decoys, CARD_INSTRUCTION, "cards v1")
        grouped: dict[str, list[np.ndarray]] = {}
        for (cid, _), v in zip(examples, vecs):
            grouped.setdefault(cid, []).append(v)
        self._card_vecs = {k: np.stack(v) for k, v in grouped.items()}
        self._decoys = vecs[len(examples):]

    def suggest(self, text: str, mode: str) -> Suggestion:
        vector = self._embedder.embed([text], CARD_INSTRUCTION, "suggest v1")[0]
        scores = {cid: float((self._card_vecs[cid] @ vector).max())
                  for cid, c in self._content.cards.items() if c["mode"] == mode}
        top = [Scored(k, v) for k, v in sorted(scores.items(), key=lambda kv: -kv[1])]
        urgent = any(self._content.cards[s.id]["urgent"] for s in top[:2])
        sure = bool(top) and top[0].score > float((self._decoys @ vector).max())
        return Suggestion(top=top, sure=sure, ask_urgent=urgent, vector=vector)


def content_with_cards(content: Content, path: Path) -> Content:
    """The same content with the cards and decoys of another cards file (used for v1)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return replace(content, cards={c["id"]: c for c in data["cards"]}, card_decoys=data["decoys"])


# ---- loading and scoring --------------------------------------------------

def _mode_of(card: str) -> str:
    return card.split("-")[0]


def load_rows(path: Path) -> list[dict]:
    """Rows with columns language, mode, issue, text. An issue of "none" means off-topic."""
    with path.open(encoding="utf-8", newline="") as f:
        return [{**r, "issue": None if r["issue"] == "none" else r["issue"]} for r in csv.DictReader(f)]


def load_fresh() -> list[dict]:
    return load_rows(FRESH)


def load_tune() -> list[dict]:
    return load_rows(TUNE)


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


def full_metrics(results: list[Result], urgent_ids: set[str]) -> dict:
    return {**fresh_metrics(results, urgent_ids), "grouping": grouping(results)}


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


SET_FILES = {"fresh": load_fresh, "tune": load_tune, "replay": load_replay, "heldout": load_heldout}


def evaluate(embedder: Embedder, content: Content, content_v1: Content) -> dict:
    """Score v1 and v2 on every tuning set. All of these sets were used to choose v2, so none is a fair test."""
    base = CachedEmbedder(embedder)
    urgent_v2 = {c for c, v in content.cards.items() if v["urgent"]}
    urgent_v1 = {c for c, v in content_v1.cards.items() if v["urgent"]}
    rows = {name: load() for name, load in SET_FILES.items()}
    v1 = LegacyMatcher(base, content_v1)
    versions: dict[str, dict] = {"v1": {}, "v2": {}}
    for name, r in rows.items():
        versions["v1"][name] = full_metrics(score_rows(r, v1, content_v1, name), urgent_v1)
    widths: dict[str, dict] = {}
    errs: list[dict] = []
    for width in WIDTHS:
        matcher = build_matcher(base, content, width)
        scored = {name: score_rows(r, matcher, content, name) for name, r in rows.items()}
        if width == MAIN_WIDTH:
            versions["v2"] = {name: full_metrics(res, urgent_v2) for name, res in scored.items()}
            errs = errors(scored["fresh"] + scored["tune"], urgent_v2)
        else:
            widths[str(width)] = {name: full_metrics(scored[name], urgent_v2) for name in ("fresh", "tune")}
    baseline = {name: fresh_metrics(keyword_results(rows[name], content, name), urgent_v2) for name in ("fresh", "tune")}
    return _jsonable({
        "label": "tuned on",
        "note": "Every set here was used to choose the v2 cards and settings. None of these numbers is a test result.",
        "date": date.today().isoformat(),
        "backend": embedder.name,
        "model": {"name": "Param2-Embedding-1.4B", "revision": REVISION},
        "cards": {"last_changed_in": _git("log", "-n1", "--format=%h", "--", (SOURCE / "app/content/cards.json").relative_to(ROOT).as_posix()),
                  "v1": "evaluation/cards_v1.json with the old max-cosine rule"},
        "settings_v2": {"centred": True, "example_score": "best example per card", "temperature": TEMPERATURE,
                        "sure_share": SURE_SHARE, "ask_urgent_share": ASK_URGENT_SHARE},
        "data": {"fresh": "synthetic, written by a text generator during dataset preparation from issue names only",
                 "tune": "written by the tuner for this work", "replay": "invented, older", "heldout": "invented, older"},
        "samples": {name: len(r) for name, r in rows.items()},
        "model_calls": {"calls": embedder.calls, "texts": embedder.texts},
        "tuned_on": versions,
        "keyword_baseline_v2_cards": baseline,
        "narrow_widths_v2": widths,
        "errors_at_2048_v2": errs,
    })


# ---- blind set ------------------------------------------------------------

def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_expected_hash(path: Path = BLIND_HASH) -> str:
    return path.read_text(encoding="utf-8").split()[0].lower()


def bootstrap_ci(hits: list[bool], runs: int = BOOTSTRAPS, seed: int = 0) -> tuple[float, float]:
    """95% percentile bootstrap interval, in percent, for the share of True values."""
    if not hits:
        return (0.0, 0.0)
    rng = np.random.default_rng(seed)
    data = np.array(hits, dtype=float)
    means = rng.choice(data, size=(runs, len(data)), replace=True).mean(axis=1)
    return (round(float(np.percentile(means, 2.5)) * 100, 1), round(float(np.percentile(means, 97.5)) * 100, 1))


def _version_metrics(results: list[Result], urgent_ids: set[str]) -> dict:
    out = full_metrics(results, urgent_ids)
    out["top1_ci95"] = bootstrap_ci([x.expected == x.ranked[0] for x in _real(results)])
    return out


def run_blind(path: Path, embedder: Embedder, content: Content, content_v1: Content,
              expected_hash: str | None = None, out: Path = BLIND_OUT) -> dict:
    """Score the blind file with v1 and v2. Refuses to start unless the file matches the sealed hash."""
    expected = (expected_hash or read_expected_hash()).lower()
    actual = file_sha256(path)
    if actual != expected:
        raise SystemExit(f"refusing to run: SHA-256 of {path} is {actual}, expected {expected}")
    rows = load_rows(path)
    base = CachedEmbedder(embedder)
    urgent_v2 = {c for c, v in content.cards.items() if v["urgent"]}
    urgent_v1 = {c for c, v in content_v1.cards.items() if v["urgent"]}
    r1 = score_rows(rows, LegacyMatcher(base, content_v1), content_v1, "blind")
    r2 = score_rows(rows, Matcher(base, content), content, "blind")
    real = len(_real(r2))
    res = _jsonable({
        "label": "blind, scored once after the cards were frozen",
        "date": date.today().isoformat(),
        "backend": embedder.name,
        "sha256": actual,
        "settings_v2": {"centred": True, "temperature": TEMPERATURE, "sure_share": SURE_SHARE,
                        "ask_urgent_share": ASK_URGENT_SHARE},
        "samples": {"total": len(rows), "real": real, "off_topic": len(rows) - real},
        "versions": {"v1": _version_metrics(r1, urgent_v1), "v2": _version_metrics(r2, urgent_v2)},
        "errors": {"v1": errors(r1, urgent_v1), "v2": errors(r2, urgent_v2)},
    })
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return res


def _c(d: dict) -> str:
    return f"{d['hit']}/{d['total']}"


def blind_table(res: dict) -> str:
    v1, v2 = res["versions"]["v1"], res["versions"]["v2"]
    s = res["samples"]
    lines = [f"Blind set: {s['total']} rows, {s['real']} real, {s['off_topic']} off-topic. v1 = old cards and max cosine, v2 = shipped.",
             f"{'':34}{'v1':>14}{'v2':>14}"]

    def row(label: str, a: str, b: str) -> None:
        lines.append(f"{label:34}{a:>14}{b:>14}")

    row("top-1", _c(v1["top1"]), _c(v2["top1"]))
    row("top-1 95% interval (%)", "{0}-{1}".format(*v1["top1_ci95"]), "{0}-{1}".format(*v2["top1_ci95"]))
    row("top-2", _c(v1["top2"]), _c(v2["top2"]))
    row("off-topic flagged", _c(v1["off_topic_flagged"]), _c(v2["off_topic_flagged"]))
    row("danger question on danger reports", _c(v1["urgent_prompt_caught"]), _c(v2["urgent_prompt_caught"]))
    row("false danger question", _c(v1["false_urgent_prompts"]), _c(v2["false_urgent_prompts"]))
    row("real marked not sure", _c(v1["real_flagged_not_sure"]), _c(v2["real_flagged_not_sure"]))
    g1, g2 = v1["grouping"]["same_top_card"], v2["grouping"]["same_top_card"]
    row("grouping precision", _c(g1["precision"]), _c(g2["precision"]))
    row("grouping recall", _c(g1["recall"]), _c(g2["recall"]))
    row("grouping F1", f"{g1['f1']:.3f}", f"{g2['f1']:.3f}")
    row("wrong merges", str(g1["wrong_merges"]), str(g2["wrong_merges"]))
    lines.append("top-1 / top-2 by language")
    for lang in v2["top1_by_language"]:
        row(f"  {lang}", f"{_c(v1['top1_by_language'][lang])} {_c(v1['top2_by_language'][lang])}",
            f"{_c(v2['top1_by_language'][lang])} {_c(v2['top2_by_language'][lang])}")
    return "\n".join(lines)


# ---- report ---------------------------------------------------------------

def table(res: dict) -> str:
    t = res["tuned_on"]
    lines = [f"TravelSathi tuning-set results, {res['date']}, backend {res['backend']}. TUNED ON: not test results.",
             f"{'set / version':16}{'top1':>9}{'top2':>9}{'offtopic':>10}{'danger':>8}{'false-d':>9}{'notsure':>9}{'wrong-m':>9}"]
    for name in SET_FILES:
        for ver in ("v1", "v2"):
            m = t[ver][name]
            lines.append(f"{name + ' ' + ver:16}{_c(m['top1']):>9}{_c(m['top2']):>9}{_c(m['off_topic_flagged']):>10}"
                         f"{_c(m['urgent_prompt_caught']):>8}{_c(m['false_urgent_prompts']):>9}"
                         f"{_c(m['real_flagged_not_sure']):>9}{m['grouping']['same_top_card']['wrong_merges']:>9}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--blind", type=Path, help="score this sealed file once; refuses a file with the wrong SHA-256")
    args = parser.parse_args()
    content = load_content()
    content_v1 = content_with_cards(content, CARDS_V1)
    if args.blind:
        expected = read_expected_hash()
        if file_sha256(args.blind) != expected:  # fail before loading the model
            raise SystemExit(f"refusing to run: SHA-256 of {args.blind} does not match {BLIND_HASH.name}")
        res = run_blind(args.blind, make_embedder(load_settings()), content, content_v1, expected)
        print(blind_table(res))
        print(f"wrote {BLIND_OUT}")
        return
    res = evaluate(make_embedder(load_settings()), content, content_v1)
    args.out.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(table(res))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
