"""Staff search: rank stored report vectors by dot product, one report per job.

Similarity alone has no cutoff that separates right from wrong jobs, so the query is also matched to the issue cards
and each result says whether its job is about one of those issues."""

import numpy as np

SEARCH_MAX = 8
LIKELY_SHARE = 0.10   # a query counts as being about a card from this share up


def rank(query: np.ndarray, typed: str, reports: list[dict], likely: set[str] = frozenset()) -> list[dict]:
    """Best report per job: jobs about a likely card first, then by similarity.

    Reports with no vector match only when the typed text occurs in them. `same_issue` is None when no card is likely."""
    best: dict[int, dict] = {}
    plain: dict[int, dict] = {}
    needle = typed.lower()
    for r in reports:
        if r["vector"] is not None:
            score = float(query @ np.frombuffer(r["vector"], dtype=np.float32))
            if r["job_id"] not in best or score > best[r["job_id"]]["score"]:
                best[r["job_id"]] = {**_out(r, likely), "score": round(score, 4)}
        elif needle in r["text"].lower() and r["job_id"] not in plain:
            plain[r["job_id"]] = {**_out(r, likely), "score": None}
    scored = sorted(best.values(), key=lambda m: (not m["same_issue"], -m["score"], m["report_id"]))
    unscored = [m for j, m in plain.items() if j not in best]
    return (scored + unscored)[:SEARCH_MAX]


def _out(r: dict, likely: set[str]) -> dict:
    return {"job_id": r["job_id"], "report_id": r["report_id"], "text": r["text"], "lang": r["lang"],
            "same_issue": r["card_id"] in likely if likely else None}
