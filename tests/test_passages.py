"""Official passages: the content file, the search rules and the model's answers to real questions."""

import json
import re
from pathlib import Path

import pytest

from app.content import load_content, passage
from app.matching import Matcher

LANGS = {"en", "hi", "ta", "te", "mr"}


def with_passages(content, *rows):
    docs = {"d": {"mode": "rail", "name": "Doc", "url": "https://example.org/d.pdf"}, "e": {"mode": "air", "name": "Air doc", "url": "https://example.org/e.pdf"}}
    content.passages = {r["id"]: passage({"page": 2, "clause": "1", "title": {"en": r.pop("word")}, "text": "text", **r}, docs) for r in rows}
    content.passage_cutoff = 0.6
    return content


def test_every_passage_is_complete():
    content = load_content()
    assert len(content.passages) >= 30 and {p["mode"] for p in content.passages.values()} == {"rail", "air"}
    for p in content.passages.values():
        assert set(p["title"]) == LANGS and all(p["title"].values())
        assert p["text"] and p["clause"] and re.fullmatch(r"https://\S+#page=\d+", p["source"])
        assert p.get("rule") is None or content.rules[p["rule"]]["mode"] == p["mode"]


def test_passage_on_an_uncovered_topic_leads(fake, tiny_content):
    m = Matcher(fake, with_passages(tiny_content, {"id": "P", "doc": "d", "word": "beta"}))
    found = m.search_rights("beta", "rail")
    assert [p.id for p in found.passages] == ["P"] and found.rules == []


def test_rule_leads_when_it_is_closer_or_covers_the_passage(fake, tiny_content):
    m = Matcher(fake, with_passages(tiny_content, {"id": "P", "doc": "d", "word": "beta"}, {"id": "L", "doc": "d", "word": "rule-one", "rule": "R-1"}))
    found = m.search_rights("rule-one", "rail")
    assert [r.id for r in found.rules][:1] == ["R-1"] and found.passages[0].id == "L"


def test_off_topic_and_other_mode_get_no_passage(fake, tiny_content):
    m = Matcher(fake, with_passages(tiny_content, {"id": "P", "doc": "d", "word": "beta"}, {"id": "Q", "doc": "e", "word": "alpha"}))
    assert m.search_rights("decoy-rule", "rail").passages == []
    assert m.search_rights("alpha", "rail").passages == []
    assert [p.id for p in m.search_rights("alpha", "air").passages] == ["Q"]


def test_one_question_is_one_model_call(fake, tiny_content):
    m = Matcher(fake, with_passages(tiny_content, {"id": "P", "doc": "d", "word": "beta"}))
    before = fake.calls
    m.search_rights("beta", "rail")
    assert fake.calls == before + 1


# Same xdist group as the other model tests, so workers do not load the weights together.
@pytest.mark.model
@pytest.mark.xdist_group("model")
@pytest.mark.timeout(600)
def test_questions_find_their_passage():
    from app.config import load_settings
    from app.embedder import make_embedder
    from evaluation.passages import evaluate

    content = load_content()
    questions = json.loads((Path(__file__).parents[1] / "evaluation" / "passage-questions.json").read_text(encoding="utf-8"))
    r = evaluate(Matcher(make_embedder(load_settings()), content), content, questions)
    assert r["right_rule_or_passage_shown"] >= 35 and r["off_topic_answered_with_nothing"] == r["off_topic"]
