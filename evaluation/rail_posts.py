"""External rail routing check. Only aggregate counts may leave this process.

Use --download or --file to inspect the frozen source. Add --score for local inference.
Model access never uses the event API. Never log examples, names, handles or vectors.
"""
import argparse
import csv
import hashlib
import io
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.request import urlopen

import ftfy

from app.config import MAX_TEXT, load_settings
from app.embedder import REVISION, LocalEmbedder
from app.matching import ASK_URGENT_SHARE, CARD_INSTRUCTION, SURE_SHARE, Matcher
from app.privacy import mask
from evaluation import ROOT
from evaluation.challenge import inputs
from evaluation.keyword import LetterPatterns
from evaluation.overlap import norm, tuning_texts

DATASET = "faizmubeen/indian_railways_complaint_tweets"
VERSION = "f2a3e5f9491324a9acaf4210558ad413583860c5"
FILE = "inidian_railway_complaint_tweets.csv"
URL = f"https://huggingface.co/datasets/{DATASET}/resolve/{VERSION}/{FILE}"
DIGEST = "cf8fb6b9743e7cfdb51d26358149799cc1719770e89979992de2dfe5c9ad891c"
# Exact, prespecified source categories. No keywords from the message determine the target.
DESKS = {
    "punctuality": "rail-control",
    "cleanliness": "rail-cleaning",
    "security": "rail-police",
    "bed roll": "rail-linen",
    "electrical equipment": "rail-electrical",
    "catering & vending service": "rail-catering",
    "water availability": "rail-water",
    "medical assistance": "rail-medical",
}
BATCH = 16
PAIRED_LIMIT = 25
NEAR = 0.85
URL_OR_HANDLE = re.compile(r"(?:https?://|www\.)\S+|@[\w.]+", re.I)
BOILERPLATE = re.compile(r"(?<!\w)#?(?:indianrailways?|railminindia|railwayseva|railmadad|irctcofficial)\b", re.I)
IDENTIFIERS = re.compile(r"\[(?:email|phone|ID|PNR)\]|\b\w*\d\w*\b|\b(?:pnr|booking\s+ref(?:erence)?)\b", re.I)
INDIC = re.compile(r"[\u0900-\u0dff]")


def redact(text):
    text = URL_OR_HANDLE.sub(" ", mask(text))
    text = IDENTIFIERS.sub(" ", text)
    text = "".join(" " if unicodedata.category(c) in {"Cc", "Cf"} or c.isnumeric() else c for c in text)
    return " ".join(text.split())


def clean(text):
    # Retain the words of topic hashtags, but drop generic addressing and link debris.
    text = BOILERPLATE.sub(" ", redact(ftfy.fix_text(text))).replace("#", "")
    return " ".join(text.split()).strip(" ,.-:|")


def fingerprint(s):
    return hashlib.sha256(s.encode("utf-8")).digest()


def repeated(words, seen):
    return any(min(len(words), len(p)) >= NEAR * max(len(words), len(p)) and
               len(words & p) >= NEAR * len(words | p) for p in seen)


def prepare(rows, reference):
    """One exclusion per row. Drop conflicting copies before near-duplicate filtering."""
    counts = Counter()
    observations = Counter()
    groups = defaultdict(list)
    for row in rows:
        counts["source"] += 1
        if row["Label"] != "complaint":
            counts["not_complaint"] += 1
            continue
        desk = DESKS.get(row["Type"])
        if not desk:
            counts["unmapped"] += 1
            continue
        raw = row["Tweet"]
        safe, cleaned = redact(raw), clean(raw)
        observations["encoding_or_unicode_changed"] += ftfy.fix_text(raw) != raw
        observations["link_or_handle"] += bool(URL_OR_HANDLE.search(raw))
        observations["identifier_pattern"] += mask(raw) != raw.strip()
        observations["generic_tag"] += bool(BOILERPLATE.search(raw))
        key = norm(cleaned)
        if sum(c.isalpha() for c in key) < 12 or len(key.split()) < 3:
            counts["too_short"] += 1
        elif max(len(safe), len(cleaned)) > MAX_TEXT:
            counts["too_long"] += 1
        elif any("@" in t or "\ufffd" in t or mask(t) != t or not t for t in (safe, cleaned)):
            counts["residual_risk"] += 1
        else:
            groups[key].append((desk, cleaned, safe))
    accepted = []
    seen = []
    for key in sorted(groups, key=fingerprint):
        copies = groups[key]
        if len({d for d, _, _ in copies}) > 1:
            counts["conflicting_copies"] += len(copies)
            continue
        counts["exact_copies"] += len(copies) - 1
        words = set(key.split())
        if repeated(words, reference):
            counts["reference_overlap"] += 1
        elif repeated(words, seen):
            counts["near_copies"] += 1
        else:
            seen.append(words)
            accepted.append(min(copies))
    counts["retained"] = len(accepted)
    assert counts["source"] == sum(counts.values()) - counts["source"]
    observations["retained_with_5_indic_letters"] = sum(
        sum(c.isalpha() and bool(INDIC.match(c)) for c in text) >= 5 for _, text, _ in accepted)
    return accepted, dict(sorted(counts.items())), dict(sorted(observations.items()))


def reference_sets(cards, decoys, challenge):
    texts = [x for c in cards.values() for x in c["examples"]] + decoys + tuning_texts()
    texts.extend(row["text"] for row in challenge)
    with (ROOT / "evaluation/added-issue.csv").open(encoding="utf8") as f:
        texts.extend(row["text"] for row in csv.DictReader(f))
    return [set(norm(clean(t)).split()) for t in texts]


def score(records, content):
    # No user input, text, or per-record identifier is written to the result.
    model_path = Path(load_settings().model_path)
    if not (model_path / "model.safetensors").is_file():
        raise SystemExit("Download the pinned local checkpoint first.")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    model = LocalEmbedder(str(model_path.resolve()))
    matcher = Matcher(model, content)
    baseline = LetterPatterns(content.cards)
    desk = {k: c["desk"] for k, c in content.cards.items()}
    # Records are already in hash order. Select comparison rows before looking at predictions.
    per_class = Counter()
    paired = set()
    for i, (target, _, _) in enumerate(records):
        if per_class[target] < PAIRED_LIMIT:
            per_class[target] += 1
            paired.add(i)
    sequence = [(i, text, True) for i, (_, text, _) in enumerate(records)]
    sequence += [(i, records[i][2], False) for i in sorted(paired)]
    sequence.sort(key=lambda x: len(x[1]))
    results = defaultdict(Counter)
    confusion = defaultdict(Counter)
    compared = defaultdict(dict)
    for start in range(0, len(sequence), BATCH):
        batch = sequence[start:start+BATCH]
        vectors = model.embed([s for _, s, _ in batch], CARD_INSTRUCTION, "rail evaluation")
        for (i, text, full), v in zip(batch, vectors, strict=True):
            target = records[i][0]
            ranked, off = matcher._shares(v, "rail")
            first = desk[ranked[0].id]
            if i in paired:
                compared[i][full] = first == target
            if not full:
                continue
            hits = results[target]
            hits["n"] += 1
            hits["first"] += first == target
            hits["first_two"] += target in [desk[r.id] for r in ranked[:2]]
            hits["tfidf"] += desk[baseline.rank(text, "rail")[0]] == target
            hits["uncertain"] += ranked[0].score < SURE_SHARE or ranked[0].score <= off
            mass = sum(r.score for r in ranked if content.cards[r.id]["urgent"])
            hits["urgent_prompt"] += mass >= ASK_URGENT_SHARE
            confusion[target][first] += 1
        print(f"Scored {min(start+BATCH, len(sequence))}/{len(sequence)}", file=sys.stderr, flush=True)
    paired_result = {
        "n": len(paired),
        "minimal_first": sum(pair[False] for pair in compared.values()),
        "cleaned_first": sum(pair[True] for pair in compared.values()),
        "gained": sum(pair[True] and not pair[False] for pair in compared.values()),
        "lost": sum(pair[False] and not pair[True] for pair in compared.values()),
    }
    return {"checkpoint": REVISION, "model_calls": model.calls, "model_texts": model.texts,
            "desks": dict(results), "confusion": dict(confusion), "paired": paired_result}


def run(data, inference=False):
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("Source bytes differ from the pinned railway dataset")
    from app.content import load_content

    challenge, cards = inputs()
    content = load_content()
    reference = reference_sets(cards, content.card_decoys, challenge)
    rows = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    records, counts, observations = prepare(rows, reference)
    result = {"dataset": DATASET, "revision": VERSION, "sha256": DIGEST, "mapping": DESKS,
              "funnel": counts, "diagnostics": observations,
              "by_desk": dict(Counter(d for d, _, _ in records))}
    if inference:
        result.update(score(records, content))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--download", action="store_true", help="Read the pinned public CSV into memory")
    source.add_argument("--file", type=Path, help="Use the original unmodified CSV on disk")
    parser.add_argument("--score", action="store_true", help="Run the local checkpoint and lexical baseline")
    options = parser.parse_args()
    if options.download:
        with urlopen(URL, timeout=45) as response:
            payload = response.read(3_000_000)
    else:
        payload = options.file.read_bytes()
    print(json.dumps(run(payload, options.score), ensure_ascii=False, sort_keys=True, indent=2))
