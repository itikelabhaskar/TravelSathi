"""The only module that calls Param 2 Embedding, locally or through the event API."""

import hashlib
import json
import os
import threading
import time
from collections import deque
from pathlib import Path
from typing import Protocol

import httpx
import numpy as np

from app.config import Settings

REVISION = "87559b19396cd2de69b45854e4b148fb06fa047c"
API_MODEL = "param2-embedding"
DIM = 2048
BATCH = 8
TIMEOUT = 90.0
RETRIES = 2
BACKOFF = (1.0, 3.0)  # seconds before retry 1 and retry 2
CACHE_DIR = ".local/cache"
CACHED_PURPOSES = ("cards", "rules")  # start-up batches only; request-time texts are never cached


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
        # Consumer CPUs may emulate bfloat16 linear layers, slowing down cold indexing.
        dtype = torch.float32 if device == "cpu" else torch.bfloat16
        self._tokenizer = AutoTokenizer.from_pretrained(self.model_path, trust_remote_code=True)
        model = AutoModel.from_pretrained(self.model_path, trust_remote_code=True, dtype=dtype)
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


class _DiskCache:
    """Unit vectors on disk: a float32 .npy matrix and a JSON index from key to row."""

    def __init__(self, folder: Path, tag: str):
        self._npy = folder / f"{tag}.npy"
        self._idx = folder / f"{tag}.json"
        self.rows: dict[str, np.ndarray] = {}
        try:
            index = json.loads(self._idx.read_text())
            matrix = np.load(self._npy)
            if matrix.dtype == np.float32 and matrix.shape == (len(index), DIM):
                self.rows = {k: matrix[i] for k, i in index.items()}
        except (OSError, ValueError, TypeError):
            self.rows = {}
        self.dirty = False

    def save(self) -> None:
        if not self.dirty:
            return
        keys = list(self.rows)
        self._npy.parent.mkdir(parents=True, exist_ok=True)
        tmp_npy, tmp_idx = self._npy.with_suffix(".npy.tmp"), self._idx.with_suffix(".json.tmp")
        with open(tmp_npy, "wb") as f:
            np.save(f, np.stack([self.rows[k] for k in keys]).astype(np.float32))
        tmp_idx.write_text(json.dumps({k: i for i, k in enumerate(keys)}))
        os.replace(tmp_npy, self._npy)
        os.replace(tmp_idx, self._idx)
        self.dirty = False


def _cache_key(backend: str, model: str, instruction: str | None, text: str) -> str:
    parts = [backend, model, "" if instruction is None else "i:" + instruction, text]
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


class ApiEmbedder(_Counted):
    name = "api"

    def __init__(self, url: str, key: str, client: httpx.Client | None = None,
                 cache_dir: str | Path | None = None, sleep=time.sleep):
        super().__init__()
        self._url = url
        self._key = key
        # A warm index alone says nothing about request-time credentials.
        self.available = bool(key.strip())
        self._client = client or httpx.Client(timeout=TIMEOUT)
        self._sleep = sleep
        self._cache = _DiskCache(Path(cache_dir), self.name + "-" + API_MODEL) if cache_dir else None
        self.cache_hits = 0

    def _post_once(self, batch: list[str], instruction: str | None) -> list[list[float]]:
        body: dict = {"model": API_MODEL, "input": batch}
        if instruction is not None:
            body["instruction"] = instruction
        try:
            resp = self._client.post(self._url, json=body, headers={"Authorization": "Bearer " + self._key})
        except httpx.TransportError as exc:
            raise _Retryable(f"embedding API unreachable ({type(exc).__name__})") from None
        except httpx.HTTPError as exc:
            raise EmbedderError(f"embedding API unreachable ({type(exc).__name__})") from None
        if resp.status_code == 429 or resp.status_code >= 500:
            raise _Retryable(f"embedding API returned HTTP {resp.status_code}")
        if resp.status_code != 200:
            raise EmbedderError(f"embedding API returned HTTP {resp.status_code}")
        try:
            payload = resp.json()
            if not isinstance(payload, dict) or payload.get("model", API_MODEL) != API_MODEL:
                raise EmbedderError("unexpected model in the embedding response")
            items = sorted(payload["data"], key=lambda o: o["index"])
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

    def _post(self, batch: list[str], instruction: str | None) -> list[list[float]]:
        for attempt in range(RETRIES + 1):
            try:
                return self._post_once(batch, instruction)
            except _Retryable as exc:
                if attempt == RETRIES:
                    raise EmbedderError(f"{exc} after {RETRIES + 1} tries") from None
                self._sleep(BACKOFF[min(attempt, len(BACKOFF) - 1)])
        raise AssertionError("unreachable")

    def _fetch(self, texts: list[str], instruction: str | None, purpose: str) -> np.ndarray:
        parts = []
        for i in range(0, len(texts), BATCH):
            started = time.monotonic()
            batch = texts[i : i + BATCH]
            try:
                parts.append(self._post(batch, instruction))
            except EmbedderError:
                self.available = False
                raise
            self.available = True
            self._record(purpose, len(batch), started)
        return _unit(np.array([r for p in parts for r in p]))

    def embed(self, texts: list[str], instruction: str | None, purpose: str) -> np.ndarray:
        _check_texts(texts)
        cache = self._cache if purpose in CACHED_PURPOSES else None
        if cache is None:
            if not self._key.strip():
                raise EmbedderError("PARAM_API_KEY is not set")
            return self._fetch(texts, instruction, purpose)
        keys = [_cache_key(self.name, API_MODEL, instruction, t) for t in texts]
        first: dict[str, int] = {}
        for i, k in enumerate(keys):
            if k not in cache.rows:
                first.setdefault(k, i)
        missing = list(first.values())
        self.cache_hits += len(texts) - len(missing)
        if missing:
            if not self._key.strip():
                raise EmbedderError("PARAM_API_KEY is not set")
            try:
                # one batch at a time, so a failure part-way keeps what was fetched
                for s in range(0, len(missing), BATCH):
                    chunk = missing[s : s + BATCH]
                    rows = self._fetch([texts[i] for i in chunk], instruction, purpose)
                    for i, row in zip(chunk, rows):
                        cache.rows[keys[i]] = row
                    cache.dirty = True
            finally:
                try:
                    cache.save()
                except OSError:
                    pass
        return np.stack([cache.rows[k] for k in keys])


class _Retryable(Exception):
    pass


def make_embedder(settings: Settings) -> Embedder:
    if settings.backend == "api":
        return ApiEmbedder(settings.api_url, settings.api_key, cache_dir=CACHE_DIR)
    return LocalEmbedder(settings.model_path)
