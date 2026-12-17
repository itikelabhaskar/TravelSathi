"""Scoring functions of the evaluation, checked on tiny made-up inputs. No model."""

import json

import numpy as np
import pytest

from evaluation import run as ev
from evaluation.run import Result, WidthEmbedder


def r(lang, expected, ranked, sure=True, urgent=False, mode="rail"):
    return Result("t", lang, mode, expected, ranked, sure, urgent, "x")


SAMPLE = [
    r("hi", "a", ["a", "b"]),
    r("hi", "a", ["b", "a"]),
    r("hi-Latn", "a", ["b", "c"]),
    r("ta", "u", ["u", "a"], urgent=True),
    r("ta", "u", ["a", "b"], urgent=False),
    r("en", "a", ["a", "u"], urgent=True),
    r("en", None, ["a", "b"], sure=False),
    r("en", None, ["a", "b"], sure=True),
]
URGENT = {"u"}


def test_count_text():
    assert str(ev.Count(97, 105)) == "97/105 (92.4%)"
    assert ev.Count(0, 0).pct == 0.0
    assert ev.Count(1, 2).as_dict() == {"hit": 1, "total": 2, "pct": 50.0}


def test_top_k_ignores_off_topic():
    assert ev.top_k(SAMPLE, 1) == ev.Count(3, 6)
    assert ev.top_k(SAMPLE, 2) == ev.Count(4, 6)


def test_top_k_by_language_and_group():
    by_lang = ev.top_k_by(SAMPLE, 1, lambda x: x.language)
    assert by_lang["hi"] == ev.Count(1, 2)
    assert by_lang["hi-Latn"] == ev.Count(0, 1)
    assert "en" in by_lang and list(by_lang) == sorted(by_lang)
    by_group = ev.top_k_by(SAMPLE, 1, lambda x: ev.script_group(x.language))
    assert by_group["Latin script (en, hi-Latn)"] == ev.Count(1, 2)
    assert ev.script_group("zz") == "Other"


def test_off_topic_flagged():
    assert ev.off_topic_flagged(SAMPLE) == ev.Count(1, 2)


def test_urgent_counts():
    assert ev.urgent_caught(SAMPLE, URGENT) == ev.Count(1, 2)
    assert ev.false_urgent(SAMPLE, URGENT) == ev.Count(1, 4)


def test_real_not_sure():
    assert ev.real_not_sure([*SAMPLE, r("en", "a", ["a"], sure=False)]) == ev.Count(1, 7)


def test_keyword_rank_by_word_overlap():
    cards = {"a": ["the AC is not cooling"], "b": ["no water in the tap"]}
    ranked, best = ev.keyword_rank("tap has no water", cards)
    assert ranked[0] == "b" and best > 0
    ranked, best = ev.keyword_rank("zzz qqq", cards)
    assert best == 0.0 and ranked == ["a", "b"]


def test_pair_scores():
    s = ev.pair_scores([True, True, False, False], [True, False, True, False])
    assert (s["tp"], s["wrong_merges"], s["missed"]) == (1, 1, 1)
    assert s["precision"] == ev.Count(1, 2) and s["recall"] == ev.Count(1, 2)
    assert s["f1"] == 0.5
    assert ev.pair_scores([False], [False])["f1"] == 0.0


def test_same_mode_pairs_skip_off_topic_and_other_modes():
    items = [r("a", "x", ["x"]), r("b", "x", ["x"]), r("c", "y", ["y"]),
             r("d", None, ["x"]), r("e", "z", ["z"], mode="air")]
    assert ev.same_mode_pairs(items) == [(0, 1, True), (0, 2, False), (1, 2, False)]


def test_width_embedder_truncates_and_renormalises(fake):
    wide = ev.CachedEmbedder(fake)
    narrow = WidthEmbedder(wide, 8)
    out = narrow.embed(["alpha one", "beta"], None, "t")
    assert out.shape == (2, 8)
    assert np.allclose(np.linalg.norm(out, axis=1), 1.0)
    narrow.embed(["alpha one"], None, "t")
    assert fake.texts == 2  # the second request came from the cache


def test_matcher_path_runs_on_fake(fake, tiny_content):
    results = ev.score_rows(
        [{"language": "en", "mode": "rail", "issue": "a", "text": "alpha thing"}],
        ev.build_matcher(ev.CachedEmbedder(fake), tiny_content, None),
        tiny_content,
    )
    assert results[0].ranked[0] == "a" and results[0].sure


def test_best_cutoff_picks_highest_f1():
    sims = [0.95, 0.90, 0.60, 0.55]
    truth = [True, True, False, False]
    cutoff, s = ev.best_cutoff(truth, sims)
    assert cutoff == 0.9 and s["f1"] == 1.0  # 0.60 to 0.90 tie; the higher wins


def test_best_cutoff_tie_goes_to_higher_cutoff():
    cutoff, _ = ev.best_cutoff([True, False], [0.8, 0.1])
    assert cutoff == 0.8
    cutoff, s = ev.best_cutoff([False], [0.7])
    assert s["f1"] == 0.0 and cutoff == 0.99


# ---- blind run -----------------------------------------------------------

BLIND_ROWS = (
    "language,mode,issue,text\n"
    "en,rail,a,alpha thing\n"
    "en,rail,b,beta thing\n"
    "hi,rail,u,urgent thing\n"
    "hi,air,f,flight thing\n"
    "en,rail,none,decoy-card words\n"
    "hi,rail,a,beta words\n"
)


def _blind_file(tmp_path, text=BLIND_ROWS):
    path = tmp_path / "made-up.csv"
    path.write_text(text, encoding="utf-8")
    return path


def test_blind_refuses_a_file_with_the_wrong_hash(tmp_path, fake, tiny_content):
    path = _blind_file(tmp_path)
    with pytest.raises(SystemExit, match="SHA-256"):
        ev.run_blind(path, fake, tiny_content, tiny_content, expected_hash="0" * 64, out=tmp_path / "o.json")
    assert fake.calls == 0 and not (tmp_path / "o.json").exists()


def test_blind_refuses_a_changed_file(tmp_path, fake, tiny_content):
    path = _blind_file(tmp_path)
    good = ev.file_sha256(path)
    path.write_text(BLIND_ROWS + "en,rail,a,alpha extra\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        ev.run_blind(path, fake, tiny_content, tiny_content, expected_hash=good, out=tmp_path / "o.json")


def test_blind_scores_both_versions_and_lists_errors(tmp_path, fake, tiny_content):
    path = _blind_file(tmp_path)
    out = tmp_path / "o.json"
    res = ev.run_blind(path, fake, tiny_content, tiny_content, expected_hash=ev.file_sha256(path), out=out)
    assert res["samples"] == {"total": 6, "real": 5, "off_topic": 1}
    assert set(res["versions"]) == {"v1", "v2"}
    v2 = res["versions"]["v2"]
    assert v2["top1"]["total"] == 5 and v2["top1"]["hit"] == 4
    assert v2["off_topic_flagged"] == {"hit": 1, "total": 1, "pct": 100.0}
    lo, hi = v2["top1_ci95"]
    assert 0 <= lo <= 80.0 <= hi <= 100
    wrong = [e for e in res["errors"]["v2"] if e["kind"] == "top1_wrong_but_in_top2" or e["kind"] == "top2_miss"]
    assert [e["text"] for e in wrong] == ["beta words"]
    assert json.loads(out.read_text(encoding="utf-8"))["samples"]["real"] == 5
    assert "top-1" in ev.blind_table(res) and "v1" in ev.blind_table(res)


def test_bootstrap_interval_is_reproducible_and_brackets_the_value():
    flags = [True] * 80 + [False] * 20
    a = ev.bootstrap_ci(flags)
    assert a == ev.bootstrap_ci(flags)
    assert a[0] < 80.0 < a[1]
    assert ev.bootstrap_ci([True] * 10) == (100.0, 100.0)


def test_hash_file_format(tmp_path):
    p = tmp_path / "x.sha256"
    p.write_text("ab12  blind.csv\n")
    assert ev.read_expected_hash(p) == "ab12"


# ---- overlap check ---------------------------------------------------------

def test_overlap_flags_copies_and_light_rewordings():
    from evaluation import overlap

    texts = ["The coach air conditioning is not cooling today"]
    assert overlap.find_overlaps(["The coach air conditioning is not cooling"], texts)
    assert overlap.find_overlaps(["The coach air conditioning is not cooling today!"], texts)
    assert not overlap.find_overlaps(["Water is missing from the washbasin"], texts)


def test_shipped_cards_do_not_copy_a_tuning_text():
    from evaluation import overlap

    assert overlap.find_overlaps(overlap.card_phrases(overlap.SOURCE / "app" / "content" / "cards.json"),
                                 overlap.tuning_texts()) == []


def test_shipped_index_ledger_and_evidence():
    from evaluation.audit import audit
    from evaluation.live import coverage_cases

    check = audit()
    assert not check["errors"]
    assert check["issue_categories_by_script"]["TAMIL"] == 2
    assert check["issue_categories_by_script"]["LATIN"] == 22
    assert check["attributed_rules"] == 11
    assert check["attributed_passages"] == 31
    assert check["rows"] == {"issues": 447, "rights": 32, "passages": 62}
    sample = list(coverage_cases())
    assert len(sample) == len({row[2] for row in sample}) == 60
    assert sum(row[3] == "none" for row in sample) == 12
    assert json.loads(ev.BLIND_OUT.read_text(encoding="utf-8"))["sha256"] == ev.BLIND_HASH.read_text().split()[0]


def test_unclean_reference_cannot_reach_embedding_batches(tiny_content, fake):
    from app.matching import Matcher

    tiny_content.cards["a"]["examples"].append("PNR AB12CD")
    tiny_content.rules["R-1"]["examples"] = ["ID 2345 6789 1234"]
    from unittest.mock import patch

    with patch.object(fake, "embed", wraps=fake.embed) as calls:
        Matcher(fake, tiny_content)
    submitted = [text for call in calls.call_args_list for text in call.args[0]]
    assert "PNR [PNR]" in submitted and "ID [ID]" in submitted
    assert not any("AB12CD" in text or "2345" in text for text in submitted)
