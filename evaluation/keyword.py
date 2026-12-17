"""Two keyword methods on the same sealed messages Param 2 was scored on. No model is called.

    python -m evaluation.keyword PATH/TO/blind.csv

1. Shared words: the overlap used in evaluation/run.py. 2. Shared letter patterns: TF-IDF over runs of 2 to 4
characters, which copes better with word endings and spelling. Both compare a message with the same example phrases
the product uses. Nothing was tuned on the sealed file. Only counts are written, never the messages.
"""

import json
import math
import sys
from collections import Counter
from pathlib import Path

from app.content import load_content
from evaluation.run import BLIND_OUT, file_sha256, keyword_rank, load_rows, read_expected_hash

OUT = Path(__file__).with_name("keyword_results.json")


def grams(text: str) -> Counter:
    padded = f" {' '.join(text.lower().split())} "
    return Counter(padded[i:i + n] for n in (2, 3, 4) for i in range(len(padded) - n + 1))


class LetterPatterns:
    def __init__(self, cards: dict[str, dict]):
        rows = [(cid, card["mode"], grams(e)) for cid, card in cards.items() for e in card["examples"]]
        self.df = Counter(g for *_, found in rows for g in found)
        self.total = len(rows)
        self.rows = [(cid, mode, self._weigh(found)) for cid, mode, found in rows]

    def _weigh(self, found: Counter) -> dict[str, float]:
        w = {g: (1 + math.log(n)) * math.log((1 + self.total) / (1 + self.df[g])) for g, n in found.items() if g in self.df}
        norm = math.sqrt(sum(v * v for v in w.values())) or 1.0
        return {g: v / norm for g, v in w.items()}

    def rank(self, text: str, mode: str) -> list[str]:
        query, best = self._weigh(grams(text)), {}
        for cid, card_mode, row in self.rows:
            if card_mode == mode:
                best[cid] = max(best.get(cid, 0.0), sum(v * row.get(g, 0.0) for g, v in query.items()))
        return sorted(best, key=lambda c: -best[c])


def compare(rows: list[dict], cards: dict[str, dict]) -> dict:
    patterns = LetterPatterns(cards)
    real = [r for r in rows if r["issue"] in cards]
    out = {}
    for name, rank in {
        "shared_words": lambda r: keyword_rank(r["text"], {c: v["examples"] for c, v in cards.items() if v["mode"] == r["mode"]})[0],
        "letter_patterns": lambda r: patterns.rank(r["text"], r["mode"]),
    }.items():
        ranked = [(r, rank(r)) for r in real]
        out[name] = {"top1": sum(x[0] == r["issue"] for r, x in ranked), "top2": sum(r["issue"] in x[:2] for r, x in ranked),
                     "top1_by_language": dict(sorted(Counter(r["language"] for r, x in ranked if x[0] == r["issue"]).items()))}
    return {"messages": len(real), **out}


def main() -> None:
    path = Path(sys.argv[1])
    if file_sha256(path) != read_expected_hash().lower():
        raise SystemExit("refusing to run: this is not the sealed file")
    result = compare(load_rows(path), load_content().cards)
    blind = json.loads(BLIND_OUT.read_text(encoding="utf-8"))["versions"]["v2"]
    result["param2"] = {"top1": blind["top1"]["hit"], "top2": blind["top2"]["hit"],
                        "top1_by_language": {k: v["hit"] for k, v in blind["top1_by_language"].items()}}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
