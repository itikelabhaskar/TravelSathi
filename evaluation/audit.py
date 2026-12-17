"""Inspect every reference text before building the index. No network or inference."""

import argparse
import csv
import json
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path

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
    for row in ledger:
        if not all(row[k] for k in ("source_id", "source_url", "accessed_on", "licence",
                                     "attribution_text", "personal_data_risk", "changes_and_redactions")):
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
    counts = Counter()
    for task, mode, key, text in references(content):
        if not text.strip() or text != normalize(text) or mask(text) != text or "\ufffd" in text:
            errors.append(f"Unclean reference in {task}/{key}")
        scopes = by_text[text.casefold()]
        if any(task == prior and (mode == other or "both" in (mode, other)) for prior, other in scopes):
            errors.append(f"Duplicate in the same retrieval pool for {key}")
        scopes.append((task, mode))
        counts[task] += 1
        scripts[script(text)] += 1
    close = 0
    for a, b in combinations(by_text, 2):
        matcher = SequenceMatcher(None, a, b, autojunk=False)
        if matcher.real_quick_ratio() >= .90 and matcher.quick_ratio() >= .90 and matcher.ratio() >= .90:
            close += 1
    return {"rows": dict(counts), "unique_normalized": len(by_text),
            "repeated_across_pools": sum(len(scopes) - 1 for scopes in by_text.values()),
            "similar_pairs_at_90_percent": close, "dominant_letter_script": dict(scripts),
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
