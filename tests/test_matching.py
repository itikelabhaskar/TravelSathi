import numpy as np
import pytest

from app.embedder import EmbedderError
from app.matching import ASK_URGENT_SHARE, SURE_SHARE, Matcher

CARD_I = "Cluster identical physical maintenance, delay, or safety issues in transit"
RULE_I = "Retrieve text based on user query."


@pytest.fixture
def matcher(fake, tiny_content):
    return Matcher(fake, tiny_content)


def test_best_example_wins(matcher):
    top = matcher.suggest("alpha one", "rail").top
    assert top[0].id == "a" and top[0].score > 0.99


def test_scores_are_shares_of_one(matcher):
    for text in ("alpha", "beta", "alpha beta", "decoy-card", "nothing matches this"):
        top = matcher.suggest(text, "rail").top
        assert all(0.0 <= s.score <= 1.0 for s in top)
        assert sum(s.score for s in top) <= 1.0 + 1e-6


def test_equal_evidence_gives_equal_shares(matcher):
    a, b = matcher.suggest("alpha beta", "rail").top[:2]
    assert a.score == pytest.approx(b.score, abs=1e-4)


def test_off_topic_text_takes_share_away_from_cards(matcher):
    cards = sum(s.score for s in matcher.suggest("decoy-card", "rail").top)
    assert cards < 0.1
    assert sum(s.score for s in matcher.suggest("alpha", "rail").top) > 0.9


def test_centring_uses_example_mean_only(fake, tiny_content):
    m = Matcher(fake, tiny_content)
    examples = np.stack([fake.vector(e) for c in tiny_content.cards.values() for e in c["examples"]])
    assert np.allclose(m._mean, examples.mean(axis=0), atol=1e-6)


def test_only_cards_of_the_mode(matcher):
    assert {s.id for s in matcher.suggest("alpha", "rail").top} == {"a", "b", "u"}
    assert [s.id for s in matcher.suggest("flight", "air").top] == ["f"]


def test_scores_best_first(matcher):
    scores = [s.score for s in matcher.suggest("beta", "rail").top]
    assert scores == sorted(scores, reverse=True)


def test_decoy_means_not_sure(matcher):
    s = matcher.suggest("decoy-card", "rail")
    assert s.sure is False and len(s.top) == 3
    assert matcher.suggest("alpha", "rail").sure is True


def test_sure_follows_the_top_share(matcher):
    for text in ("alpha", "alpha beta", "decoy-card", "nothing matches this"):
        s = matcher.suggest(text, "rail")
        assert s.sure == (s.top[0].score >= SURE_SHARE)


def test_urgent_in_top_two_asks(matcher):
    assert matcher.suggest("urgent", "rail").ask_urgent is True
    assert matcher.suggest("alpha", "rail").ask_urgent is False


def test_ask_urgent_follows_the_urgent_share(matcher, tiny_content):
    for text in ("urgent", "alpha", "alpha urgent", "decoy-card", "urgent beta alpha"):
        s = matcher.suggest(text, "rail")
        share = sum(x.score for x in s.top if tiny_content.cards[x.id]["urgent"])
        assert s.ask_urgent == (share >= ASK_URGENT_SHARE)


def test_suggest_returns_raw_vector(fake, matcher):
    s = matcher.suggest("alpha", "rail")
    assert np.allclose(s.vector, fake.vector("alpha"))
    s = matcher.suggest("alpha", "rail")
    assert s.vector.shape[0] == 32
    assert [x.id for x in matcher.score_cards(s.vector, "rail")] == [x.id for x in s.top]


def test_rule_found(matcher):
    assert [m.id for m in matcher.search_rules("rule-one", "rail")][:1] == ["R-1"]


def test_rule_below_cutoff_returns_empty(matcher):
    # half-way between two rules: cosine 0.707 < cutoff 0.8
    assert matcher.search_rules("rule-one rule-two", "rail") == []


def test_rule_decoy_returns_empty(matcher):
    assert matcher.search_rules("decoy-rule", "rail") == []


def test_rules_only_of_the_mode_and_at_most_three(matcher):
    assert matcher.search_rules("air-rule", "rail") == []
    assert [m.id for m in matcher.search_rules("air-rule", "air")] == ["A-1"]


def test_rule_results_capped_at_three(fake, tiny_content):
    for n in range(2, 6):
        tiny_content.rules[f"R-X{n}"] = {"id": f"R-X{n}", "mode": "rail", "search": "rule-one text"}
    found = Matcher(fake, tiny_content).search_rules("rule-one", "rail")
    assert len(found) == 3 and len({m.id for m in found}) == 3


def test_cards_embedded_once(fake, matcher):
    before = fake.calls
    matcher.suggest("alpha", "rail")
    matcher.suggest("beta", "rail")
    assert fake.calls == before + 2


def test_instructions(fake, tiny_content):
    m = Matcher(fake, tiny_content)
    m.suggest("alpha", "rail")
    m.search_rules("rule-one", "rail")
    by_purpose = {p: i for _, i, p in fake.seen}
    assert by_purpose["cards"] == CARD_I and by_purpose["suggest"] == CARD_I
    assert by_purpose["rules"] is None and by_purpose["rule query"] == RULE_I


def test_text_limit(matcher):
    with pytest.raises(ValueError):
        matcher.suggest("a" * 501, "rail")


def test_embedder_error_propagates(fake, matcher):
    fake.fail = True
    with pytest.raises(EmbedderError):
        matcher.suggest("alpha", "rail")


def test_rule_examples_break_ties_but_cannot_bypass_abstention(tiny_content, fake):
    query = "rule-one rule-two"
    tiny_content.rules["R-2"]["examples"] = [query, "decoy-rule"]
    strict = Matcher(fake, tiny_content)
    assert strict.search_rules(query, "rail") == []
    assert strict.search_rules("decoy-rule", "rail") == []
    tiny_content.cutoff = 0.7
    matches = Matcher(fake, tiny_content).search_rules(query, "rail")
    assert [m.id for m in matches] == ["R-2", "R-1"]
    assert matches[0].score == pytest.approx((1 + 2**-0.5) / 2)
