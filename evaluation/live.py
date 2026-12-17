"""Recheck novel synthetic texts against the running API-backed app. No tickets are filed."""

import argparse
import csv
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from evaluation import SOURCE

# These deliberately avoid the sample chips and the sealed evaluation data.
REPORTS = [
    ("ta", "rail", "பி மூன்று பெட்டியில் ஏசி காற்று வருது ஆனா கொஞ்சமும் குளிர்ச்சி இல்லை", "rail-no-cooling"),
    ("hi", "rail", "बर्थ के ऊपर वाली एसी की जाली से बस गरम हवा आ रही है", "rail-no-cooling"),
    ("te", "rail", "మా బోగీలో ఏసీ నడుస్తోంది కానీ అసలు చల్లబడటం లేదు", "rail-no-cooling"),
    ("hi-Latn", "rail", "B3 ke dono washbasin ke nal bilkul sookhe pade hain", "rail-no-water"),
    ("en", "air", "All the other bags have come off the carousel except my checked suitcase.", "air-bag-missing"),
    ("hi", "air", "मेरी माँ के लिए गेट तक जाने को व्हीलचेयर नहीं आई है।", "air-wheelchair"),
]
RIGHTS = [
    ("hi", "rail", "सफर के आधे रास्ते तक एसी नहीं चला। किराए का अंतर कैसे वापस पाऊँ?", "R-AC"),
    ("en", "air", "My surname on the ticket has one extra letter. Can I correct the spelling?", "A-NAME"),
    ("en", "rail", "Where do I return the room key after checking out of my hotel?", None),
]


def coverage_cases():
    """Sample four in-scope and one unrelated message per language label, deterministically."""
    pool = []
    for name in ("fresh.csv", "tune.csv"):
        with Path(__file__).with_name(name).open(encoding="utf-8", newline="") as f:
            pool.extend(csv.DictReader(f))
    pool.sort(key=lambda case: hashlib.sha256(case["text"].encode()).digest())
    for lang in sorted({r["language"] for r in pool}):
        for unrelated, count in [(False, 4), (True, 1)]:
            choices = [r for r in pool if r["language"] == lang and (r["issue"] == "none") == unrelated]
            if len(choices) < count:
                raise ValueError(f"Insufficient examples for {lang}")
            for case in choices[:count]:
                yield lang, case["mode"], case["text"], case["issue"]


def check(rail_rights=False, coverage=False, challenge=False):
    saved = (SOURCE / "tools/pages/data.json").read_text(encoding="utf-8")
    replay = json.dumps(json.loads(saved), ensure_ascii=False)
    checks = [("suggest", REPORTS), ("rules/search", RIGHTS)]
    if rail_rights:
        tuning = json.loads(Path(__file__).with_name("rail-rights.json").read_text(encoding="utf-8"))
        checks = [("rules/search", [(row["language"], "rail", row["text"], row["expected"]) for row in tuning])]
    if challenge:
        from evaluation.challenge import inputs

        frozen, _ = inputs()
        checks = [("suggest", [(r["language"], r["mode"], r["text"], r["issue"] or "none") for r in frozen])]
    if coverage:
        checks = [("suggest", list(coverage_cases()))]
    elif any(text in replay for _, cases in checks for _, _, text, _ in cases):
        raise ValueError("A test sentence is already present in the static replay")
    rows = []
    with httpx.Client(base_url="http://127.0.0.1:8000/api/", timeout=45, trust_env=False) as client:
        before = client.get("health").raise_for_status().json()
        if (before["backend"], before["model"], before["status"]) != ("api", "param2-embedding", "ok"):
            raise RuntimeError("Start TravelSathi with the event API before running this check")
        for route, cases in checks:
            for lang, mode, text, expected in cases:
                if route == "suggest":
                    trip, unit = ("12622-2026-12-17", "B3") if mode == "rail" else ("DA214-2026-12-17", "Departure gate")
                    body = dict(text=text, trip_id=trip, unit=unit)
                else:
                    body = dict(text=text, mode=mode)
                start = time.monotonic()
                response = client.post(route, json=body).raise_for_status().json()
                ms = round((time.monotonic() - start) * 1000)
                if route == "suggest":
                    ids = [s["card_id"] for s in response["suggestions"]]
                else:
                    ids = [s["rule_id"] for s in response["matches"]]
                row = dict(route=route, language=lang, mode=mode, text=text, expected=expected,
                           returned=ids, elapsed_ms=ms)
                if route == "suggest":
                    row.update(sure=response["sure"], ask_urgent=response["ask_urgent"])
                else:
                    row.update(passages=[p["id"] for p in response["passages"]],
                               clarification=any(p.get("alternative") for p in response["passages"]))
                rows.append(row)
        after = client.get("health").raise_for_status().json()
    if after["calls"] - before["calls"] < len(rows):
        raise RuntimeError("The API counter did not increase by at least one per query")
    return dict(checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                model=before["model"], backend=before["backend"], calls_before=before["calls"],
                calls_after=after["calls"], cases=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--rail-rights", action="store_true", help="Run the 13 rail rights tuning cases")
    options.add_argument("--coverage", action="store_true", help="Check 60 previously seen tuning examples")
    options.add_argument("--challenge", action="store_true", help="Run all 182 public prompts against the event API")
    args = parser.parse_args()
    result = check(args.rail_rights, args.coverage, args.challenge)
    if args.challenge:
        from evaluation.challenge import FROZEN, inputs

        prompts, _ = inputs()
        result["questions_sha256"] = FROZEN["questions"]
        for prompt, row in zip(prompts, result["cases"], strict=True):
            row["id"] = prompt["id"]
            del row["text"]  # join by ID to the frozen CSV

    if args.coverage:
        result["dataset"] = "Synthetic tuning sample, 12 language labels. Not a blind evaluation."
        issues = [row for row in result["cases"] if row["expected"] != "none"]
        other = [row for row in result["cases"] if row["expected"] == "none"]
        result["summary"] = dict(in_scope=len(issues), first=sum(r["expected"] in r["returned"][:1] for r in issues),
                                 first_two=sum(r["expected"] in r["returned"] for r in issues),
                                 unrelated=len(other), flagged=sum(not r["sure"] for r in other))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not (args.coverage or args.challenge) and any(next(iter(row["returned"] or row.get("passages", [])), None) != row["expected"] for row in result["cases"]):
        raise SystemExit("At least one first result differed from the expected outcome")
