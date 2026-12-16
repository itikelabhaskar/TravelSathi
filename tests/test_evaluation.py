"""Scoring functions of the evaluation, checked on tiny made-up inputs. No model."""

import numpy as np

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
