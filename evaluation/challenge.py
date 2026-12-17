"""Verify and score the public TravelSathi issue challenge without a key, network or model."""
import argparse
import hashlib
import json
from collections import Counter
from itertools import combinations
from pathlib import Path

import numpy as np

from app.content import load_content
from app.embedder import DIM, REVISION
from app.matching import ASK_URGENT_SHARE, CARD_INSTRUCTION, SURE_SHARE, TEMPERATURE
from evaluation.audit import clean_reference, script
from evaluation.capture import CAPTURED, FROZEN, INDEX, QUESTIONS, verify_inputs
from evaluation.keyword import LetterPatterns
from evaluation.run import keyword_rank, load_rows, pair_scores

SAVED = QUESTIONS.parent / "open"
LANGUAGES = ("en", "hi", "mr", "ta", "te", "hi-Latn", "ta-Latn")


def inputs():
    verify_inputs()
    rows, cards = load_rows(QUESTIONS), load_content().cards
    if len({r["id"] for r in rows}) != len(rows) or len({r["text"] for r in rows}) != len(rows):
        raise ValueError("Duplicate case ID or question")
    expected = Counter((lang, card["mode"], uid) for lang in LANGUAGES for uid, card in cards.items())
    expected.update({(lang, mode, None): 2 for lang in LANGUAGES for mode in ("rail", "air")})
    if Counter((r["language"], r["mode"], r["issue"]) for r in rows) != expected:
        raise ValueError("Incomplete or mislabeled challenge")
    scripts = {"hi": "DEVANAGARI", "mr": "DEVANAGARI", "ta": "TAMIL", "te": "TELUGU",
               "hi-Latn": "LATIN", "ta-Latn": "LATIN", "en": "LATIN"}
    for row in rows:
        if not clean_reference(row["text"]) or script(row["text"]) != scripts[row["language"]]:
            raise ValueError(f"Review encoding, privacy or script for {row['id']}")
    return rows, cards


def read_capture(folder, rows):
    report = json.loads((folder / "observed.json").read_text(encoding="utf-8"))
    archive = folder / "queries.npz"
    if report["sha256"] != {**CAPTURED, "vectors": hashlib.sha256(archive.read_bytes()).hexdigest()}:
        raise ValueError("Input or vector fingerprint mismatch")
    if (report["checkpoint"], report["instruction"], report["dimensions"]) != (REVISION, CARD_INSTRUCTION, DIM):
        raise ValueError("Checkpoint or query configuration changed")
    if [p["id"] for p in report["predictions"]] != [r["id"] for r in rows]:
        raise ValueError("Unexpected case order")
    with np.load(archive, allow_pickle=False) as data:
        vectors, lengths = data["queries"], data["lengths"]
    if vectors.shape != (len(rows), DIM) or not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-5):
        raise ValueError("Expected one finite unit vector per case")
    return report["predictions"], vectors, lengths


def verify_scores(rows, cards, predictions, vectors, lengths):
    """Independently check the saved Python outputs against the exact deployed browser index."""
    config = json.loads(INDEX.with_suffix(".json").read_text(encoding="utf-8"))
    settings = (config["revision"], config["dimension"], config["reportInstruction"],
                config["temperature"], config["sure"], config["urgent"])
    if settings != (REVISION, DIM, CARD_INSTRUCTION, TEMPERATURE, SURE_SHARE, ASK_URGENT_SHARE):
        raise ValueError("Python and browser settings differ")
    matrix = np.fromfile(INDEX, dtype="<f4").reshape(len(config["rows"]), DIM)
    expected = [["issue", uid, c["mode"]] for uid, c in cards.items() for _ in c["examples"]]
    n = len(expected)
    if config["rows"][1:n + 1] != expected or lengths.shape != (n,) or not np.all(lengths > 0):
        raise ValueError("Example IDs or vector lengths do not match the deployed index")
    mean, centred = matrix[0], matrix[1:n + 1]
    raw = mean + lengths[:, None] * centred
    if not np.allclose(np.linalg.norm(raw, axis=1), 1, atol=1e-5):
        raise ValueError("Raw cosine reconstruction failed")
    decoys = matrix[[i for i, row in enumerate(config["rows"]) if row[0] == "unrelated"]]
    q = vectors - mean
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    off = (q @ decoys.T).max(axis=1)
    starts = np.cumsum([0] + [len(c["examples"]) for c in cards.values()][:-1])
    scores = np.maximum.reduceat(q @ centred.T, starts, axis=1)
    control = np.maximum.reduceat(vectors @ raw.T, starts, axis=1)
    card_ids = list(cards)
    for i, (row, pred) in enumerate(zip(rows, predictions, strict=True)):
        ids = [j for j, card in enumerate(cards.values()) if card["mode"] == row["mode"]]
        ranked = sorted(ids, key=lambda j: -scores[i, j])
        names = [card_ids[j] for j in ranked]
        logits = np.r_[scores[i, ranked], off[i]].astype(float)
        weights = np.exp((logits - logits.max()) / TEMPERATURE)
        shares = weights / weights.sum()
        urgent = sum(s for uid, s in zip(names, shares) if cards[uid]["urgent"])
        uncentred = card_ids[max(ids, key=lambda j: control[i, j])]
        if (pred["top"] != names[:2] or pred["raw_cosine"] != uncentred or
                pred["sure"] != (shares[0] >= SURE_SHARE and shares[0] > shares[-1]) or
                pred["ask_urgent"] != (urgent >= ASK_URGENT_SHARE) or
                not np.allclose(pred["scores"], shares[:2], rtol=0, atol=1e-5)):
            raise ValueError(f"Ranking, share or decision mismatch on {row['id']}")
    return raw


def evaluate(folder=SAVED):
    rows, cards = inputs()
    predictions, queries, lengths = read_capture(folder, rows)
    verify_scores(rows, cards, predictions, queries, lengths)
    patterns = LetterPatterns(cards)
    examples = {mode: {uid: c["examples"] for uid, c in cards.items() if c["mode"] == mode}
                for mode in ("rail", "air")}
    cases = []
    for row, p in zip(rows, predictions, strict=True):
        text, mode, expected = row["text"], row["mode"], row["issue"]
        words, best = keyword_rank(text, examples[mode])
        cases.append({**row, **p, "urgent": bool(expected and cards[expected]["urgent"]),
                      "words": words[0] if best > 0 else None, "letters": patterns.rank(text, mode)[0]})
    return cases


def summary(cases):
    inside = [c for c in cases if c["issue"]]
    outside = [c for c in cases if not c["issue"]]
    urgent = [c for c in inside if c["urgent"]]
    ordinary = [c for c in inside if not c["urgent"]]
    result = {"in_scope": len(inside), "top1": sum(c["top"][0] == c["issue"] for c in inside),
              "top2": sum(c["issue"] in c["top"] for c in inside),
              "uncertain_in_scope": sum(not c["sure"] for c in inside),
              "unrelated": len(outside), "flagged": sum(not c["sure"] for c in outside),
              "urgent": len(urgent), "prompted": sum(c["ask_urgent"] for c in urgent),
              "ordinary": len(ordinary), "false_prompts": sum(c["ask_urgent"] for c in ordinary)}
    for method in ("words", "letters", "raw_cosine"):
        result[method] = sum(c[method] == c["issue"] for c in inside)
    truth, guessed, lexical = [], [], []
    for a, b in combinations(ordinary, 2):
        if a["mode"] != b["mode"] or a["language"] == b["language"]:
            continue
        truth.append(a["issue"] == b["issue"])
        guessed.append(a["top"][0] == b["top"][0])
        lexical.append(a["letters"] == b["letters"])
    if truth:
        for method, matches in (("cross_language_pairs", guessed), ("tfidf_pairs", lexical)):
            scores = pair_scores(truth, matches)
            scores["precision"] = scores["precision"].as_dict()
            scores["recall"] = scores["recall"].as_dict()
            result[method] = {"pairs": len(truth), **scores}
    return result


def breakdown(cases):
    return {"overall": summary(cases), **{
        key: {v: summary([c for c in cases if c[key] == v]) for v in sorted({c[key] for c in cases})}
        for key in ("language", "mode")
    }}


def compare_api(cases, path=SAVED / "event-api.json"):
    """Compare decisions by ID, independent of response order or provider score precision."""
    report = json.loads(path.read_text(encoding="utf-8"))
    if (report["questions_sha256"] != FROZEN["questions"] or report["backend"] != "api"
            or report["model"] != "param2-embedding"):
        raise ValueError("Wrong dataset or API configuration")
    by_id = {r["id"]: r for r in report["cases"]}
    if len(by_id) != len(report["cases"]) or report["calls_after"] - report["calls_before"] < len(by_id):
        raise ValueError("Duplicate rows or insufficient API calls")
    if set(by_id) != {row["id"] for row in load_rows(QUESTIONS)}:
        raise ValueError("Missing or unexpected API rows")
    fields = {"top": "returned", "sure": "sure", "ask_urgent": "ask_urgent"}
    differences = {name: [] for name in fields}
    for c in cases:
        row = by_id[c["id"]]
        if (row["mode"], row["language"], row["expected"]) != (c["mode"], c["language"], c["issue"] or "none"):
            raise ValueError(f"Label mismatch for {c['id']}")
        for local, remote in fields.items():
            if c[local] != row[remote]:
                differences[local].append(c["id"])
    return differences


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-dir", type=Path, default=SAVED, help="Alternative local capture to validate")
    parser.add_argument("--language", choices=LANGUAGES)
    parser.add_argument("--mode", choices=["rail", "air"])
    parser.add_argument("--compare-api", action="store_true", help="Compare the saved API decisions by case ID")
    parser.add_argument("--case", help="Show one prompt and all its decisions, such as C060")
    parser.add_argument("--errors", action="store_true", help="Show wrong labels, missed flags and prompt errors")
    parser.add_argument("--json", action="store_true", help="Emit computed scores for the selected rows")
    args = parser.parse_args()
    rows = [c for c in evaluate(args.from_dir) if (not args.language or c["language"] == args.language)
            and (not args.mode or c["mode"] == args.mode)]
    if args.case:
        case = next((c for c in rows if c["id"] == args.case), None)
        if case is None:
            parser.error("No case with that ID in the selected language and mode")
        print(json.dumps(case, indent=2, ensure_ascii=False))
        return
    scores = breakdown(rows)
    if args.compare_api:
        scores["api_differences"] = compare_api(rows)
    if args.json:
        print(json.dumps(scores, indent=2))
        return
    print("Scope          N  First  Top2  Words  TF-IDF  Raw cosine  Flagged  Urgent")
    for name, d in [("all", scores["overall"]), *scores["mode"].items(), *scores["language"].items()]:
        print(f"{name:12} {d['in_scope']:3} {d['top1']:6} {d['top2']:5} {d['words']:6} {d['letters']:7}"
              f" {d['raw_cosine']:11}  {d['flagged']:3}/{d['unrelated']:<3} {d['prompted']:3}/{d['urgent']}")
    if pairs := scores["overall"].get("cross_language_pairs"):
        print(f"Cross-language issue agreement: {pairs['pairs']} pairs, F1 {pairs['f1']:.3f}, "
              f"{pairs['wrong_merges']} false matches, {pairs['missed']} missed")
        print(f"Same pairs with TF-IDF: F1 {scores['overall']['tfidf_pairs']['f1']:.3f}")
    if args.compare_api:
        for name, different in scores["api_differences"].items():
            print(f"API agreement on {name}: {len(rows) - len(different)}/{len(rows)}",
                  ", ".join(different) if different else "")
    if args.errors:
        for c in rows:
            if (c["issue"] and (c["top"][0] != c["issue"] or c["urgent"] != c["ask_urgent"])) or (
                    not c["issue"] and (c["sure"] or c["ask_urgent"])):
                print(c["id"], c["language"], c["issue"], "->", c["top"], "urgent?", c["ask_urgent"], c["text"])


if __name__ == "__main__":
    main()
