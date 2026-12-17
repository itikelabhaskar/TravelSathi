"""Check and summarize aggregate railway results. No posts or inference needed."""
import json
from pathlib import Path
from statistics import mean

RESULTS = Path(__file__).with_name("rail-results.json")


def summary(data):
    desks, matrix = data["desks"], data["confusion"]
    n = data["funnel"]["retained"]
    if (set(desks) != set(matrix) or set(desks) != set(data["mapping"].values())
            or {k: d["n"] for k, d in desks.items()} != data["by_desk"]
            or sum(data["by_desk"].values()) != n
            or sum(data["funnel"].values()) != 2 * data["funnel"]["source"]):
        raise ValueError("Inconsistent source counts")
    for desk, d in desks.items():
        counts = matrix[desk]
        if (sum(counts.values()) != d["n"] or counts.get(desk, 0) != d["first"]
                or not 0 <= d["first"] <= d["first_two"] <= d["n"]
                or any(type(x) is not int or not 0 <= x <= d["n"] for x in [*d.values(), *counts.values()])):
            raise ValueError(f"Inconsistent results for {desk}")
    pair = data["paired"]
    if (pair["minimal_first"] + pair["gained"] - pair["lost"] != pair["cleaned_first"]
            or not 0 <= pair["lost"] <= pair["minimal_first"] <= pair["n"]
            or not 0 <= pair["gained"] <= pair["n"] - pair["minimal_first"]):
        raise ValueError("Inconsistent paired comparison")
    totals = {key: sum(row[key] for row in desks.values())
              for key in ("n", "first", "first_two", "tfidf", "uncertain", "urgent_prompt")}
    totals["majority"] = max(data["by_desk"].values())
    for metric in ("first", "tfidf"):
        totals["macro_" + metric] = mean(d[metric] / d["n"] for d in desks.values())
    return totals


if __name__ == "__main__":
    result = json.loads(RESULTS.read_text(encoding="utf-8"))
    print(json.dumps(summary(result), indent=2))
    print("Desk                 N  First  Top2  TF-IDF  Uncertain")
    for key, d in sorted(result["desks"].items(), key=lambda item: -item[1]["n"]):
        print(f"{key:16} {d['n']:5} {d['first']:6} {d['first_two']:5} {d['tfidf']:7} {d['uncertain']:10}")
    print("Paired cleanup", result["paired"])
