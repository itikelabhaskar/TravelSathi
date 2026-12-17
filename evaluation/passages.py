"""Score the refund search: does a question find the right passage of the official documents?

    python -m evaluation.passages            (local weights or the API, as PARAM_BACKEND says)

The questions in passage-questions.json are synthetic. They were written before the first run, but the cutoff and
the passage margin were then chosen on them, so the result is tuning evidence and not a blind score.
"""

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from app.config import load_settings
from app.content import load_content
from app.embedder import make_embedder
from app.matching import Matcher, passage_texts
from evaluation.run import keyword_rank

HERE = Path(__file__).parent


def evaluate(matcher: Matcher, content, questions: list[dict]) -> dict:
    first = top2 = quiet = shown = keyword = 0
    misses = []
    cases = []
    alternative_paths = 0
    for q in questions:
        found = matcher.search_rights(q["text"], q["mode"])
        alternative_paths += found.clarify
        cases.append({"expected": q["expected"], "text": q["text"], "mode": q["mode"], **found.response()})
        ids = [p.id for p in found.passages]
        if not q["expected"]:
            quiet += not ids and not found.rules
            if ids or found.rules:
                misses.append({**q, "got": ids or [r.id for r in found.rules]})
            continue
        want = set(q["expected"])
        first += bool(ids[:1]) and ids[0] in want
        top2 += bool(want & set(ids))
        # Counts availability, including cases that first require a choice between events.
        rules = {content.passages[w].get("rule") for w in want} - {None}
        ok = bool(want & set(ids)) or bool(found.rules and found.rules[0].id in rules)
        shown += ok
        if not ok:
            misses.append({**q, "got": ids, "rule": found.rules[0].id if found.rules else None})
        texts = {p["id"]: passage_texts(p) for p in content.passages.values() if p["mode"] == q["mode"]}
        ranked, best = keyword_rank(q["text"], texts)
        keyword += best > 0 and ranked[0] in want
    asked = sum(bool(q["expected"]) for q in questions)
    return {
        "label": "synthetic development questions, examples and cutoffs tuned on this set",
        "alternative_paths": alternative_paths, "questions": asked, "off_topic": len(questions) - asked,
        "languages": dict(Counter(q["lang"] for q in questions)),
        "right_passage_first": first, "right_passage_in_two": top2, "right_rule_or_passage_shown": shown,
        "off_topic_answered_with_nothing": quiet, "shared_word_baseline_first": keyword, "misses": misses, "cases": cases,
    }


def main() -> None:
    content = load_content()
    questions = json.loads((HERE / "passage-questions.json").read_text(encoding="utf-8"))
    embedder = make_embedder(load_settings())
    result = {"backend": embedder.name, "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              **evaluate(Matcher(embedder, content), content, questions)}
    (HERE / f"passage-results-{embedder.name}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in ("misses", "cases")}, indent=1))
    for m in result["misses"]:
        print("miss:", m["lang"], m["text"], m["expected"], m["got"], m.get("rule"))


if __name__ == "__main__":
    main()
