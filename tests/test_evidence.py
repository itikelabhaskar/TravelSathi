"""Recompute published claims from individual records without contacting providers."""
import json
from collections import Counter

import pytest

from app.content import load_content
from app.matching import Rights, Scored
from evaluation import ROOT, SOURCE
from evaluation.live import coverage_cases
from evaluation.passages import evaluate


def saved(file):
    return json.loads((ROOT / "evaluation" / file).read_text(encoding="utf-8"))


def test_earlier_blind_counts_are_consistent_with_the_error_lists():
    record = saved("blind_results.json")
    baseline = saved("keyword_results.json")
    for name, version in record["versions"].items():
        failures = Counter(x["kind"] for x in record["errors"][name])
        assert version["top1"]["total"] - version["top1"]["hit"] == (
            failures["top1_wrong_but_in_top2"] + failures["top2_miss"])
        assert version["top2"]["total"] - version["top2"]["hit"] == failures["top2_miss"]
        assert version["off_topic_flagged"]["total"] - version["off_topic_flagged"]["hit"] == failures["off_topic_not_flagged"]
        assert version["urgent_prompt_caught"]["total"] - version["urgent_prompt_caught"]["hit"] == failures["urgent_missed"]
    v2 = record["versions"]["v2"]
    assert baseline["messages"] == v2["top1"]["total"]
    assert baseline["param2"]["top1_by_language"] == {k: v["hit"] for k, v in v2["top1_by_language"].items()}


def test_api_sample_and_live_call_counters():
    coverage = saved("live-coverage.json")
    rows = coverage["cases"]
    assert [(r["language"], r["mode"], r["text"], r["expected"]) for r in rows] == list(coverage_cases())
    inside = [r for r in rows if r["expected"] != "none"]
    outside = [r for r in rows if r["expected"] == "none"]
    assert coverage["summary"] == {
        "in_scope": len(inside), "unrelated": len(outside), "flagged": sum(not r["sure"] for r in outside),
        "first": sum(r["expected"] in r["returned"][:1] for r in inside),
        "first_two": sum(r["expected"] in r["returned"][:2] for r in inside),
    }
    for file in ("live-results.json", "live-rail-rights.json", "live-coverage.json"):
        d = saved(file)
        assert d["backend"] == "api" and d["calls_after"] - d["calls_before"] >= len(d["cases"])


@pytest.mark.parametrize("backend", ["api", "local"])
def test_policy_metrics_reproduce_from_saved_outputs(backend):
    report = saved(f"passage-results-{backend}.json")
    questions = saved("passage-questions.json")
    content = load_content()
    cases = {(row["text"], row["mode"]): row for row in report["cases"]}
    assert len(cases) == len(questions) == len(report["cases"])

    class Recorded:
        @staticmethod
        def search_rights(text, mode):
            row = cases[text, mode]
            rules = [Scored(x["rule_id"], x["score"]) for x in row["matches"]]
            passages = [Scored(x["id"], x["score"]) for x in row["passages"]]
            assert all(content.rules[x.id]["mode"] == mode for x in rules)
            assert all(content.passages[x.id]["mode"] == mode for x in passages)
            return Rights(rules, passages, any(p.get("alternative") for p in row["passages"]))

    for key, value in evaluate(Recorded(), content, questions).items():
        assert report[key] == value, key


def test_browser_reference_metadata_covers_the_current_policy_catalogue():
    content = load_content()
    meta = json.loads((SOURCE / "tools/pages/index.json").read_text(encoding="utf-8"))
    assert meta["linked"] == [uid for uid, p in content.passages.items() if p.get("rule")]
    assert meta["ruleFloor"] == content.cutoff
    assert meta["summaryFloor"] == content.passage_cutoff
    by_group = Counter(group for group, _, _ in meta["rows"])
    assert by_group == {"mean": 1, "issue": 366, "unrelated": 81, "rule": 11,
                        "example": 8, "excluded": 13, "summary": 62}


def test_width_profile_reproduces_from_vectors_and_timings():
    from evaluation.profile import profile

    assert profile() == saved("open/profile.json")


@pytest.mark.parametrize("artifact", [
    "https://example.org/path", "@synthetic", "<br>", "&nbsp;", "text\u202e", "text\x00", "cafÃ©",
])
def test_reference_audit_catches_scrape_artifacts_and_preserves_joiners(artifact):
    from evaluation.audit import clean_reference

    assert not clean_reference("The fan is broken " + artifact)
    assert clean_reference("చార్జింగ్ సాకెట్‌లో కరెంట్ లేదు.")
