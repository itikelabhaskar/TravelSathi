"""Recompute vector-width sensitivity and end-to-end event latency from saved evidence."""
import json
import math
import unicodedata
from collections import Counter

import numpy as np

from evaluation.challenge import SAVED, compare_api, inputs, read_capture, verify_scores


def unit(x):
    lengths = np.linalg.norm(x, axis=1, keepdims=True)
    if not np.all(np.isfinite(lengths) & (lengths > 0)):
        raise ValueError("Invalid vector prefix")
    return x / lengths


def cross_script(rows, cards, queries, raw):
    """Rank non-Latin messages using only positive examples written entirely in Latin script."""
    def alphabets(text):
        return {unicodedata.name(c, "UNKNOWN").split()[0] for c in text if c.isalpha()}

    keep, ids = [], []
    for key, card in cards.items():
        for text in card["examples"]:
            keep.append(alphabets(text) == {"LATIN"})
            if keep[-1]:
                ids.append(key)
    if set(ids) != set(cards):
        raise ValueError("Every issue needs a Latin-script reference")
    examples = raw[keep]
    mean = examples.mean(axis=0)
    similarities = unit(queries - mean) @ unit(examples - mean).T
    results = {k: Counter() for k in ("hi", "mr", "ta", "te")}
    for row, scores in zip(rows, similarities, strict=True):
        if not row["issue"] or row["language"] not in results:
            continue
        if "LATIN" in alphabets(row["text"]):
            raise ValueError("Overlapping scripts in cross-script test")
        ranked = sorted((i for i, k in enumerate(ids) if cards[k]["mode"] == row["mode"]),
                        key=lambda i: -scores[i])
        choices = list(dict.fromkeys(ids[i] for i in ranked))
        result = results[row["language"]]
        result["n"] += 1
        result["first"] += row["issue"] == choices[0]
        result["first_two"] += row["issue"] in choices[:2]
    return {"examples": len(ids), "by_language": results, "total": sum(results.values(), Counter())}


def profile():
    rows, cards = inputs()
    predictions, queries, lengths = read_capture(SAVED, rows)
    raw = verify_scores(rows, cards, predictions, queries, lengths)
    starts = np.cumsum([0] + [len(c["examples"]) for c in cards.values()][:-1])
    keys = list(cards)
    by_mode = {m: [i for i, c in enumerate(cards.values()) if c["mode"] == m] for m in ("rail", "air")}
    widths = {}
    for width in (2048, 1024, 512, 256):
        # Shorten the original vectors, then refit the mean on reference examples only.
        examples = unit(raw[:, :width])
        mean = examples.mean(axis=0)
        scores = unit(unit(queries[:, :width]) - mean) @ unit(examples - mean).T
        per_issue = np.maximum.reduceat(scores, starts, axis=1)
        first = second = changed = 0
        for row, pred, similarities in zip(rows, predictions, per_issue, strict=True):
            ranked = sorted(by_mode[row["mode"]], key=lambda i: -similarities[i])
            top = [keys[i] for i in ranked[:2]]
            if width == 2048 and top != pred["top"]:
                raise ValueError(f"Full-width ranking mismatch for {row['id']}")
            if row["issue"]:
                first += top[0] == row["issue"]
                second += row["issue"] in top
                changed += top[0] != pred["top"][0]
        widths[str(width)] = {"first": first, "first_two": second, "changed_first": changed}

    # Validate the API capture by ID before computing nearest-rank percentiles.
    diffs = compare_api([{**row, **pred} for row, pred in zip(rows, predictions, strict=True)])
    captured = json.loads((SAVED / "event-api.json").read_text(encoding="utf-8"))
    times = sorted(row["elapsed_ms"] for row in captured["cases"])
    if not all(type(t) is int and t >= 0 for t in times):
        raise ValueError("Invalid timing")
    return {
        "cross_script": cross_script(rows, cards, queries, raw),
        "in_scope": sum(bool(row["issue"]) for row in rows), "widths": widths,
        "api": {"n": len(times), "p50_ms": times[math.ceil(.50 * len(times)) - 1],
                "p95_ms": times[math.ceil(.95 * len(times)) - 1],
                "both_in_order": len(times) - len(diffs["top"])},
    }


if __name__ == "__main__":
    print(json.dumps(profile(), indent=2))
