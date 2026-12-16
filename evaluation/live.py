"""Recheck novel synthetic texts against the running API-backed app. No tickets are filed."""

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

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


def check(rail_rights=False):
    saved = (Path(__file__).parents[1] / "tools/pages/data.json").read_text(encoding="utf-8")
    replay = json.dumps(json.loads(saved), ensure_ascii=False)
    checks = [("suggest", REPORTS), ("rules/search", RIGHTS)]
    if rail_rights:
        tuning = json.loads(Path(__file__).with_name("rail-rights.json").read_text(encoding="utf-8"))
        checks = [("rules/search", [(row["language"], "rail", row["text"], row["expected"]) for row in tuning])]
    if any(text in replay for _, cases in checks for _, _, text, _ in cases):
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
                rows.append(row)
        after = client.get("health").raise_for_status().json()
    if after["calls"] - before["calls"] < len(rows):
        raise RuntimeError("The API counter did not increase by at least one per query")
    return dict(checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                model=before["model"], backend=before["backend"], calls_before=before["calls"],
                calls_after=after["calls"], cases=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rail-rights", action="store_true", help="Run the 13 rail rights tuning cases")
    result = check(parser.parse_args().rail_rights)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if any(next(iter(row["returned"]), None) != row["expected"] for row in result["cases"]):
        raise SystemExit("At least one first result differed from the expected outcome")
