"""Check that card examples and decoys do not copy or lightly reword any tuning text.

Run: .venv/bin/python -m evaluation.overlap
Flags a pair when the character similarity is 0.75 or more, or when the word overlap (Jaccard) is 0.6 or more.
"""

import csv
import json
import re
import sys
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "src" if (ROOT / "src/app").is_dir() else ROOT
TUNING = [ROOT / "evaluation" / "fresh.csv", ROOT / "evaluation" / "tune.csv",
          ROOT / "evaluation" / "fixtures" / "replay.csv", ROOT / "evaluation" / "fixtures" / "heldout.csv"]
CHAR_LIMIT = 0.75
WORD_LIMIT = 0.6


def norm(text: str) -> str:
    kept = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text.lower())
    return re.sub(r"\s+", " ", kept).strip()


def tuning_texts(paths: list[Path] = TUNING) -> list[str]:
    out = []
    for p in paths:
        with p.open(encoding="utf-8", newline="") as f:
            out.extend(r["text"] for r in csv.DictReader(f))
    return out


def similar(a: str, b: str) -> bool:
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    wa, wb = set(na.split()), set(nb.split())
    if len(wa & wb) / len(wa | wb) >= WORD_LIMIT:
        return True
    matcher = SequenceMatcher(None, na, nb)
    return matcher.quick_ratio() >= CHAR_LIMIT and matcher.ratio() >= CHAR_LIMIT


def find_overlaps(phrases: list[str], texts: list[str]) -> list[tuple[str, str]]:
    return [(p, t) for p in phrases for t in texts if similar(p, t)]


def card_phrases(cards_path: Path) -> list[str]:
    data = json.loads(cards_path.read_text(encoding="utf-8"))
    return [e for c in data["cards"] for e in c["examples"]] + data["decoys"]


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else SOURCE / "app" / "content" / "cards.json"
    hits = find_overlaps(card_phrases(path), tuning_texts())
    for p, t in hits:
        print(f"COPY? {p!r}  ~  {t!r}")
    print(f"{len(hits)} overlaps")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
