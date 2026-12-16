import pytest

from app.embedder import EmbedderError
from app.matching import Matcher

CARD_I = "Cluster identical physical maintenance, delay, or safety issues in transit"
RULE_I = "Retrieve text based on user query."


@pytest.fixture
def matcher(fake, tiny_content):
    return Matcher(fake, tiny_content)


def test_best_example_wins(matcher):
    # "alpha one" matches example one exactly; the second example is only partly similar
    top = matcher.suggest("alpha one", "rail").top
    assert top[0].id == "a" and top[0].score == pytest.approx(1.0, abs=1e-5)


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


def test_urgent_in_top_two_asks(matcher):
    assert matcher.suggest("urgent", "rail").ask_urgent is True
    assert matcher.suggest("alpha", "rail").ask_urgent is False


def test_suggest_returns_vector(matcher):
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
