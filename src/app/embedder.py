"""The only module that calls Param 2 Embedding, locally or through the event API."""

import threading
import time
from collections import deque
from typing import Protocol

import httpx
import numpy as np

from app.config import Settings

REVISION = "87559b19396cd2de69b45854e4b148fb06fa047c"
API_MODEL = "param2-embedding"
DIM = 2048
BATCH = 16


class EmbedderError(RuntimeError):
    pass


class Embedder(Protocol):
    name: str
    calls: int
    texts: int

    def embed(self, texts: list[str], instruction: str | None, purpose: str) -> np.ndarray: ...


def _check_texts(texts: list[str]) -> None:
    if not texts or any(not t.strip() for t in texts):
        raise ValueError("texts must be non-empty")


def _unit(rows: np.ndarray) -> np.ndarray:
    rows = np.asarray(rows, dtype=np.float32)
    norms = np.linalg.norm(rows, axis=1, keepdims=True)
    return rows / np.where(norms == 0, 1, norms)


class _Counted:
    """Running totals and a short log of recent calls (purpose, size, milliseconds)."""

    name = ""

    def __init__(self) -> None:
        self.calls = 0
        self.texts = 0
        self.log: deque[dict] = deque(maxlen=200)
        self._count_lock = threading.Lock()

    def _record(self, purpose: str, n: int, started: float) -> None:
        ms = round((time.monotonic() - started) * 1000)
        with self._count_lock:
            self.calls += 1
            self.texts += n
            self.log.append({"purpose": purpose, "texts": n, "ms": ms})


class LocalEmbedder(_Counted):
    name = "local"

    def __init__(self, model_path: str):
        super().__init__()
        self.model_path = model_path
        self._lock = threading.Lock()
        self._model = None
        self._tokenizer = None

    def _load(self) -> None:
        import torch
        from transformers import AutoModel, AutoTokenizer

        device = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
        self._tokenizer = AutoTokenizer.from_pretrained(self.model_path, trust_remote_code=True)
        model = AutoModel.from_pretrained(self.model_path, trust_remote_code=True, dtype=torch.bfloat16)
        self._model = model.to(device).eval()

    def embed(self, texts: list[str], instruction: str | None, purpose: str) -> np.ndarray:
        _check_texts(texts)
        with self._lock:
            started = time.monotonic()
            if self._model is None:
                try:
                    self._load()
                except Exception as exc:
                    raise EmbedderError(f"could not load the local model ({type(exc).__name__})") from None
            try:
                out = self._model.encode(texts, self._tokenizer, instruction=instruction)
            except Exception as exc:
                raise EmbedderError(f"local model failed: {type(exc).__name__}") from exc
            rows = _unit(out.float().cpu().numpy() if hasattr(out, "cpu") else np.asarray(out))
            self._record(purpose, len(texts), started)
        return rows


class ApiEmbedder(_Counted):
    name = "api"

    def __init__(self, url: str, key: str, client: httpx.Client | None = None):
        super().__init__()
        self._url = url
        self._key = key
        self._client = client or httpx.Client(timeout=30)

    def _post(self, batch: list[str], instruction: str | None) -> list[list[float]]:
        body: dict = {"model": API_MODEL, "input": batch}
        if instruction is not None:
            body["instruction"] = instruction
        try:
            resp = self._client.post(self._url, json=body, headers={"Authorization": "Bearer " + self._key})
        except httpx.HTTPError as exc:
            raise EmbedderError(f"embedding API unreachable ({type(exc).__name__})") from None
        if resp.status_code != 200:
            raise EmbedderError(f"embedding API returned HTTP {resp.status_code}")
        try:
            items = sorted(resp.json()["data"], key=lambda o: o["index"])
            rows = [o["embedding"] for o in items]
        except (ValueError, KeyError, TypeError):
            raise EmbedderError("embedding API returned an unexpected body") from None
        if [o["index"] for o in items] != list(range(len(batch))):
            raise EmbedderError("embedding API returned inconsistent indexes")
        try:
            ok = all(len(r) == DIM and np.isfinite(np.asarray(r, dtype=np.float64)).all() for r in rows)
        except (ValueError, TypeError):
            ok = False
        if not ok:
            raise EmbedderError("embedding API returned vectors of the wrong size or with invalid values")
        return rows

    def embed(self, texts: list[str], instruction: str | None, purpose: str) -> np.ndarray:
        _check_texts(texts)
        if not self._key.strip():
            raise EmbedderError("PARAM_API_KEY is not set")
        parts = []
        for i in range(0, len(texts), BATCH):
            started = time.monotonic()
            batch = texts[i : i + BATCH]
            parts.append(self._post(batch, instruction))
            self._record(purpose, len(batch), started)
        return _unit(np.array([r for p in parts for r in p]))


def make_embedder(settings: Settings) -> Embedder:
    if settings.backend == "api":
        return ApiEmbedder(settings.api_url, settings.api_key)
    return LocalEmbedder(settings.model_path)
