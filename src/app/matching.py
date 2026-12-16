"""Scores report text against issue cards, rules and decoys. All embedding goes through the Embedder."""

from dataclasses import dataclass

import numpy as np

from app.config import MAX_TEXT
from app.content import Content
from app.embedder import Embedder

CARD_INSTRUCTION = "Cluster identical physical maintenance, delay, or safety issues in transit"
QUERY_INSTRUCTION = "Retrieve text based on user query."
MAX_RULES = 3


@dataclass(frozen=True)
class Scored:
    id: str
    score: float


@dataclass(frozen=True)
class Suggestion:
    top: list[Scored]
    sure: bool
    ask_urgent: bool
    vector: np.ndarray


def _best_first(scores: dict[str, float]) -> list[Scored]:
    return [Scored(k, v) for k, v in sorted(scores.items(), key=lambda kv: -kv[1])]


class Matcher:
    def __init__(self, embedder: Embedder, content: Content):
        self._embedder = embedder
        self._content = content
        examples = [(cid, ex) for cid, c in content.cards.items() for ex in c["examples"]]
        decoys = content.card_decoys
        vecs = embedder.embed([e for _, e in examples] + decoys, CARD_INSTRUCTION, "cards")
        grouped: dict[str, list[np.ndarray]] = {}
        for (cid, _), v in zip(examples, vecs):
            grouped.setdefault(cid, []).append(v)
        self._card_vecs = {k: np.stack(v) for k, v in grouped.items()}
        self._card_decoys = vecs[len(examples):]
        rule_ids = list(content.rules)
        rvecs = embedder.embed(
            [content.rules[r]["search"] for r in rule_ids] + content.rule_decoys, None, "rules"
        )
        self._rule_ids = rule_ids
        self._rule_vecs = rvecs[: len(rule_ids)]
        self._rule_decoys = rvecs[len(rule_ids):]

    @staticmethod
    def _check(text: str) -> None:
        if len(text) > MAX_TEXT:
            raise ValueError(f"text is longer than {MAX_TEXT} characters")

    def score_cards(self, vector: np.ndarray, mode: str) -> list[Scored]:
        scores = {
            cid: float((self._card_vecs[cid] @ vector).max())
            for cid, c in self._content.cards.items()
            if c["mode"] == mode
        }
        return _best_first(scores)

    def suggest(self, text: str, mode: str) -> Suggestion:
        self._check(text)
        vector = self._embedder.embed([text], CARD_INSTRUCTION, "suggest")[0]
        top = self.score_cards(vector, mode)
        decoy = float((self._card_decoys @ vector).max())
        urgent = [self._content.cards[s.id]["urgent"] for s in top[:2]]
        return Suggestion(top=top, sure=bool(top) and top[0].score > decoy, ask_urgent=any(urgent), vector=vector)

    def search_rules(self, text: str, mode: str) -> list[Scored]:
        self._check(text)
        query = self._embedder.embed([text], QUERY_INSTRUCTION, "rule query")[0]
        sims = self._rule_vecs @ query
        scores = {
            rid: float(s)
            for rid, s in zip(self._rule_ids, sims)
            if self._content.rules[rid]["mode"] == mode
        }
        ranked = _best_first(scores)
        if not ranked or ranked[0].score < self._content.cutoff:
            return []
        if float((self._rule_decoys @ query).max()) >= ranked[0].score:
            return []
        return [s for s in ranked if s.score >= self._content.cutoff][:MAX_RULES]
