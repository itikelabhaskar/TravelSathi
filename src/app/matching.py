"""Scores report text against issue cards, rules and decoys. All embedding goes through the Embedder.

Card scores are a share between 0 and 1. The vector is centred (the mean of the card example vectors is
subtracted and the result rescaled to length 1), compared with every example, and each card keeps its best
example. A softmax with one temperature turns the scores of the cards of one travel mode and of the best
off-topic example into shares that add up to 1. The cards get their shares and the off-topic part is left over.
See evaluation/README.md for how the three numbers below were chosen.
"""

from dataclasses import dataclass

import numpy as np

from app.config import MAX_TEXT
from app.content import Content
from app.privacy import mask
from app.embedder import Embedder

CARD_INSTRUCTION = "Cluster identical physical maintenance, delay, or safety issues in transit"
QUERY_INSTRUCTION = "Retrieve text based on user query."
MAX_RULES = 3
MAX_PASSAGES = 2
PASSAGE_MARGIN = 0.02  # keep both paths when the evidence is close
TEMPERATURE = 0.03  # softmax temperature on centred cosine scores
SURE_SHARE = 0.5  # the best card must hold at least this share (and more than the off-topic part)
ASK_URGENT_SHARE = 0.2  # ask the urgent question when the urgent cards together hold this share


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


@dataclass(frozen=True)
class Rights:
    rules: list[Scored]
    passages: list[Scored]
    clarify: bool = False

    def response(self) -> dict:
        """Keep live and saved search results identical, including close calls."""
        items = [{"id": p.id, "score": round(p.score, 4)} for p in self.passages]
        if self.clarify:
            items[0]["alternative"] = True
        return {"found": bool(self.rules or items),
                "matches": [{"rule_id": r.id, "score": round(r.score, 4)} for r in self.rules],
                "passages": items}


def _best_first(scores: dict[str, float]) -> list[Scored]:
    return [Scored(k, v) for k, v in sorted(scores.items(), key=lambda kv: -kv[1])]


def passage_texts(p: dict) -> list[str]:
    """Use both the policy terminology and one passenger phrasing per topic."""
    texts = [f"{p['title']['en']}. {p['text']}"]
    if p.get("example"):
        texts.append(p["example"])
    return texts


class Matcher:
    def __init__(self, embedder: Embedder, content: Content):
        self._embedder = embedder
        self._content = content
        examples = [(cid, ex) for cid, c in content.cards.items() for ex in c["examples"]]
        decoys = content.card_decoys
        vecs = embedder.embed([mask(e) for _, e in examples] + [mask(d) for d in decoys], CARD_INSTRUCTION, "cards")
        grouped: dict[str, list[np.ndarray]] = {}
        for (cid, _), v in zip(examples, vecs):
            grouped.setdefault(cid, []).append(v)
        self._card_vecs = {k: np.stack(v) for k, v in grouped.items()}
        self._mean = np.stack([v for vs in grouped.values() for v in vs]).mean(axis=0)
        self._centred = {k: self._centre(v) for k, v in self._card_vecs.items()}
        self._card_decoys = self._centre(vecs[len(examples):])
        # Extra phrasings help distinguish near-neighbours such as a late
        # departure and a missed connection. They cannot bypass abstention.
        self._rule_ids = list(content.rules)
        variants = [(rid, example) for rid, rule in content.rules.items() for example in rule.get("examples", [])]
        docs = [content.rules[r]["search"] for r in self._rule_ids] + content.rule_decoys
        vectors = embedder.embed([mask(d) for d in docs] + [mask(text) for _, text in variants], None, "rules")
        self._rule_vecs = vectors[:len(self._rule_ids)]
        self._rule_decoys = vectors[len(self._rule_ids):len(docs)]
        self._variants = [(rid, vector) for (rid, _), vector in zip(variants, vectors[len(docs):])]
        # Source-linked summaries of official documents, for questions the interactive rules do not cover.
        entries = [(p["id"], mask(text)) for p in content.passages.values() for text in passage_texts(p)]
        self._passage_ids = [pid for pid, _ in entries]
        texts = [text for _, text in entries]
        self._passage_vecs = embedder.embed(texts, None, "rules") if texts else None

    def _centre(self, vectors: np.ndarray) -> np.ndarray:
        rows = np.atleast_2d(vectors) - self._mean
        norms = np.linalg.norm(rows, axis=1, keepdims=True)
        return rows / np.where(norms == 0, 1, norms)

    @staticmethod
    def _check(text: str) -> None:
        if len(text) > MAX_TEXT:
            raise ValueError(f"text is longer than {MAX_TEXT} characters")

    def _shares(self, vector: np.ndarray, mode: str) -> tuple[list[Scored], float]:
        """Shares of the cards of one mode, best first, and the share left for off-topic text."""
        query = self._centre(vector)[0]
        ids = [cid for cid, c in self._content.cards.items() if c["mode"] == mode]
        raw = np.array([float((self._centred[cid] @ query).max()) for cid in ids] + [float((self._card_decoys @ query).max())])
        weights = np.exp((raw - raw.max()) / TEMPERATURE)
        shares = weights / weights.sum()
        return _best_first({cid: float(s) for cid, s in zip(ids, shares)}), float(shares[-1])

    def score_cards(self, vector: np.ndarray, mode: str) -> list[Scored]:
        return self._shares(vector, mode)[0]

    def suggest(self, text: str, mode: str) -> Suggestion:
        self._check(text)
        vector = self._embedder.embed([text], CARD_INSTRUCTION, "suggest")[0]
        top, off = self._shares(vector, mode)
        urgent = sum(s.score for s in top if self._content.cards[s.id]["urgent"])
        sure = bool(top) and top[0].score >= SURE_SHARE and top[0].score > off
        return Suggestion(top=top, sure=sure, ask_urgent=urgent >= ASK_URGENT_SHARE, vector=vector)

    def search_rules(self, text: str, mode: str) -> list[Scored]:
        return self._rules(self._query(text), mode)

    def search_rights(self, text: str, mode: str) -> Rights:
        """Interactive rules and official passages for one question, from one model call.

        Compare the actual displayed scores. A nearby summary must never hide
        the calculator. Keep close alternatives available for the passenger.
        """
        query = self._query(text)
        rules, passages = self._rules(query, mode), self._search_passages(query, mode)
        if rules and passages and not self._content.passages[passages[0].id].get("rule"):
            gap = passages[0].score - rules[0].score
            # A passenger can disambiguate two plausible events. A summary that
            # scores higher must not erase an independently qualified rule.
            if gap >= -PASSAGE_MARGIN:
                return Rights(rules, passages, clarify=True)
        return Rights(rules, passages)

    def _query(self, text: str) -> np.ndarray:
        self._check(text)
        return self._embedder.embed([text], QUERY_INSTRUCTION, "rule query")[0]

    def _search_passages(self, query: np.ndarray, mode: str) -> list[Scored]:
        if self._passage_vecs is None:
            return []
        scores = {}
        for pid, score in zip(self._passage_ids, self._passage_vecs @ query):
            if self._content.passages[pid]["mode"] == mode:
                scores[pid] = max(scores.get(pid, -1.0), float(score))
        floor = max(self._content.passage_cutoff, float((self._rule_decoys @ query).max()))
        return [s for s in _best_first(scores)[:MAX_PASSAGES] if s.score >= floor]

    def _rules(self, query: np.ndarray, mode: str) -> list[Scored]:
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
        # Give the canonical rule as much weight as the strongest paraphrase.
        # A close example alone must not overturn clear evidence about another rule.
        best = dict(scores)
        for rid, vector in self._variants:
            if rid in scores:
                best[rid] = max(best[rid], float(vector @ query))
        candidates = {s.id: (s.score + best[s.id]) / 2 for s in ranked if s.score >= self._content.cutoff}
        return _best_first(candidates)[:MAX_RULES]
