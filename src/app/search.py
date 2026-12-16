"""Staff search: rank stored report vectors by dot product, one report per job."""

import numpy as np

SEARCH_MAX = 8


def rank(query: np.ndarray, typed: str, reports: list[dict]) -> list[dict]:
    """Best report per job, best first. Reports with no vector match only when the typed text occurs in them."""
    best: dict[int, dict] = {}
    plain: dict[int, dict] = {}
    needle = typed.lower()
    for r in reports:
        if r["vector"] is not None:
            score = float(query @ np.frombuffer(r["vector"], dtype=np.float32))
            if r["job_id"] not in best or score > best[r["job_id"]]["score"]:
                best[r["job_id"]] = {**_out(r), "score": round(score, 4)}
        elif needle in r["text"].lower() and r["job_id"] not in plain:
            plain[r["job_id"]] = {**_out(r), "score": None}
    scored = sorted(best.values(), key=lambda m: (-m["score"], m["report_id"]))
    unscored = [m for j, m in plain.items() if j not in best]
    return (scored + unscored)[:SEARCH_MAX]


def _out(r: dict) -> dict:
    return {"job_id": r["job_id"], "report_id": r["report_id"], "text": r["text"], "lang": r["lang"]}
