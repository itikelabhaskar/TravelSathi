"""Shared test helpers: a keyword-driven fake embedder and the --model switch."""

import numpy as np
import pytest

from app.embedder import EmbedderError

DIM = 32


def pytest_addoption(parser):
    parser.addoption("--model", action="store_true", help="run tests that load the real model")


def pytest_configure(config):
    config.addinivalue_line("markers", "model: needs the real Param 2 weights (use --model)")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--model"):
        return
    skip = pytest.mark.skip(reason="needs --model")
    for item in items:
        if "model" in item.keywords:
            item.add_marker(skip)


class FakeEmbedder:
    """Maps text to a unit vector: the sum of one axis per keyword found; no keyword -> last axis."""

    name = "fake"

    def __init__(self, keywords: list[str]):
        self.axes = {k: i for i, k in enumerate(keywords)}
        self.calls = 0
        self.texts = 0
        self.fail = False
        self.seen: list[tuple[int, str | None, str]] = []

    def vector(self, text: str) -> np.ndarray:
        v = np.zeros(DIM, dtype=np.float32)
        for word, axis in self.axes.items():
            if word in text.lower():
                v[axis] += 1
        if not v.any():
            v[DIM - 1] = 1
        return v / np.linalg.norm(v)

    def embed(self, texts: list[str], instruction: str | None, purpose: str) -> np.ndarray:
        if self.fail:
            raise EmbedderError("fake failure")
        self.calls += 1
        self.texts += len(texts)
        self.seen.append((len(texts), instruction, purpose))
        return np.stack([self.vector(t) for t in texts])


@pytest.fixture
def tiny_content():
    """Small hand-made content so tests choose which card wins."""
    from app.content import Content

    def card(cid, mode, urgent, word):
        return {"id": cid, "mode": mode, "urgent": urgent, "desk": f"{mode}-x", "examples": [f"{word} one", f"zzz {word} two"]}

    cards = {
        "a": card("a", "rail", False, "alpha"),
        "b": card("b", "rail", False, "beta"),
        "u": card("u", "rail", True, "urgent"),
        "f": card("f", "air", False, "flight"),
    }
    rules = {
        "R-1": {"id": "R-1", "mode": "rail", "search": "rule-one text"},
        "R-2": {"id": "R-2", "mode": "rail", "search": "rule-two text"},
        "A-1": {"id": "A-1", "mode": "air", "search": "air-rule text"},
    }
    return Content(
        cards=cards, card_decoys=["decoy-card text"], rules=rules, rule_decoys=["decoy-rule text"],
        cutoff=0.8, facts={}, steps={}, trips={}, desks={}, languages={}, strings={},
    )


@pytest.fixture
def fake():
    return FakeEmbedder(["alpha", "beta", "urgent", "flight", "rule-one", "rule-two", "air-rule", "decoy-card", "decoy-rule"])
