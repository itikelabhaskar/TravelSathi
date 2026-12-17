"""Inspect every reference text before building the index. No network or inference."""

import argparse
import csv
import json
import re
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path

from ftfy.badness import is_bad

from app.content import load_content
from app.matching import passage_texts
from app.privacy import mask, normalize
from evaluation import ROOT, SOURCE


def references(content):
    for key, card in content.cards.items():
        for text in card["examples"]:
            yield "issues", card["mode"], key, text
    for text in content.card_decoys:
        yield "issues", "both", "off-topic", text
    for key, rule in content.rules.items():
        for text in [rule["search"], *rule.get("examples", [])]:
            yield "rights", rule["mode"], key, text
    for text in content.rule_decoys:
        yield "rights", "both", "off-topic", text
    for key, passage in content.passages.items():
        for text in passage_texts(passage):
            yield "passages", passage["mode"], key, text


def script(text):
    """Count letters by Unicode name. Hindi and Marathi share a script."""
    letters = Counter(unicodedata.name(ch, "UNKNOWN").split()[0] for ch in text if ch.isalpha())
    return letters.most_common(1)[0][0] if letters else "NONE"


ARTIFACT = re.compile(r"https?://|www\.|@|</?[a-z][^>]*>|&(?:amp|nbsp|#\d+);", re.I)


def clean_reference(text):
    """Reject suspect inputs for review. Preserve meaningful joiners in Indian scripts."""
    return (bool(text.strip()) and text == normalize(text) == mask(text)
            and not ARTIFACT.search(text) and not is_bad(text) and "\ufffd" not in text
            and all(c in "\u200c\u200d" or unicodedata.category(c) not in {"Cc", "Cf"} for c in text))


def token_ranges(path):
    """Count the same prefix and BOS that the pinned local encoder adds."""
    from tokenizers import Tokenizer
    from app.matching import CARD_INSTRUCTION

    tokenizer = Tokenizer.from_file(str(path))
    sizes = defaultdict(list)
    for task, _, _, text in references(load_content()):
        prefix = CARD_INSTRUCTION.rstrip(".:") + ": " if task == "issues" else ""
        encoded = tokenizer.encode(prefix + text, add_special_tokens=False)
        sizes[task].append(1 + len(encoded.ids))
    return {task: [min(counts), max(counts)] for task, counts in sizes.items()}


def audit():
    content = load_content()
    with (ROOT / "docs/source-ledger.csv").open(encoding="utf-8", newline="") as f:
        ledger = list(csv.DictReader(f))
    sources = {row["source_url"].split("#")[0] for row in ledger}
    errors = []
    if len({row["source_id"] for row in ledger}) != len(ledger):
        errors.append("Duplicate source ID in ledger")
    for row in ledger:
        if not all((row.get(k) or "").strip() for k in (
            "source_id", "source_url", "version_or_subset", "accessed_on", "language", "licence",
            "attribution_text", "share_alike", "personal_data_risk", "changes_and_redactions", "redistribution_notes"
        )):
            errors.append(f"Incomplete ledger entry {row['source_id']}")
        if row["source_url"].startswith("../") and not (ROOT / "docs" / row["source_url"]).is_file():
            errors.append(f"Missing source for {row['source_id']}")
    for key, rule in content.rules.items():
        if rule["source"].split("#")[0] not in sources or not rule["clause"]:
            errors.append(f"Missing source or clause for {key}")
    for key, passage in content.passages.items():
        url, _, page = passage["source"].partition("#page=")
        if revision := passage.get("update"):
            if revision["url"] not in sources or not revision["text"] or set(revision["title"]) != set(content.languages):
                errors.append(f"Incomplete revision for {key}")
        if (url not in sources or not passage["clause"] or int(passage["page"]) < 1
                or page != str(passage["page"]) or not passage.get("example")
                or set(passage["title"]) != set(content.languages)):
            errors.append(f"Missing source, page, label or example for {key}")
    for name in ("cards", "rules", "passages"):
        rows = json.loads((SOURCE / "app/content" / (name + ".json")).read_text(encoding="utf-8"))[name]
        if len({row["id"] for row in rows}) != len(rows):
            errors.append(f"Duplicate id in {name}")
    by_text = defaultdict(list)
    scripts = Counter()
    card_coverage = defaultdict(set)
    counts = Counter()
    for task, mode, key, text in references(content):
        if not clean_reference(text):
            errors.append(f"Unclean reference in {task}/{key}")
        scopes = by_text[text.casefold()]
        if any(task == prior and (mode == other or "both" in (mode, other)) for prior, other in scopes):
            errors.append(f"Duplicate in the same retrieval pool for {key}")
        scopes.append((task, mode))
        counts[task] += 1
        alphabet = script(text)
        scripts[alphabet] += 1
        if task == "issues" and key != "off-topic":
            card_coverage[alphabet].add(key)
    close = 0
    for a, b in combinations(by_text, 2):
        matcher = SequenceMatcher(None, a, b, autojunk=False)
        if matcher.real_quick_ratio() >= .90 and matcher.quick_ratio() >= .90 and matcher.ratio() >= .90:
            close += 1
    return {"rows": dict(counts), "unique_normalized": len(by_text),
            "repeated_across_pools": sum(len(scopes) - 1 for scopes in by_text.values()),
            "similar_pairs_at_90_percent": close, "dominant_letter_script": dict(scripts),
            "issue_categories_by_script": {s: len(keys) for s, keys in card_coverage.items()},
            "attributed_rules": len(content.rules), "attributed_passages": len(content.passages), "errors": errors}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokenizer", type=Path, help="Path to the local Param 2 tokenizer.json")
    args = parser.parse_args()
    result = audit()
    if args.tokenizer:
        result["tokens_min_max"] = token_ranges(args.tokenizer)
    print(json.dumps(result, indent=2))
    if result["errors"]:
        raise SystemExit(1)
