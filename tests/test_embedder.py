import json

import httpx
import numpy as np
import pytest

from app.config import Settings, load_settings
from app.embedder import ApiEmbedder, EmbedderError, LocalEmbedder, make_embedder

KEY = "sk-secret-key-123"


def unit_rows(n: int) -> list[list[float]]:
    rows = []
    for i in range(n):
        v = np.zeros(2048)
        v[i % 2048] = 1.0
        rows.append(v.tolist())
    return rows


def api(handler, cache_dir=None, sleeps=None) -> ApiEmbedder:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    pause = (lambda s: None) if sleeps is None else sleeps.append
    return ApiEmbedder("https://example.test/v1/embeddings", KEY, client, cache_dir=cache_dir, sleep=pause)


def test_api_orders_by_index():
    def handler(request):
        body = json.loads(request.content)
        assert request.headers["authorization"] == "Bearer " + KEY
        assert body["instruction"] == "inst"
        rows = unit_rows(len(body["input"]))
        data = [{"index": i, "embedding": rows[i]} for i in range(len(rows))]
        return httpx.Response(200, json={"model": "param2-embedding", "data": data[::-1]})

    out = api(handler).embed(["a", "b", "c"], "inst", "test")
    assert out.shape == (3, 2048) and out.dtype == np.float32
    assert [int(r.argmax()) for r in out] == [0, 1, 2]


def test_api_omits_instruction_when_none():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": unit_rows(1)[0]}]})

    api(handler).embed(["a"], None, "test")
    assert "instruction" not in seen


def test_api_error_hides_key():
    def handler(request):
        return httpx.Response(401, json={"detail": "bad key " + KEY})

    with pytest.raises(EmbedderError) as err:
        api(handler).embed(["a"], None, "test")
    assert KEY not in str(err.value) and "401" in str(err.value)


def test_api_network_error_hides_key():
    def handler(request):
        raise httpx.ConnectError("boom " + KEY, request=request)

    with pytest.raises(EmbedderError) as err:
        api(handler).embed(["a"], None, "test")
    assert KEY not in str(err.value)


def test_api_batches_of_at_most_8():
    sizes = []

    def handler(request):
        n = len(json.loads(request.content)["input"])
        sizes.append(n)
        return httpx.Response(
            200, json={"data": [{"index": i, "embedding": r} for i, r in enumerate(unit_rows(n))]}
        )

    emb = api(handler)
    out = emb.embed([f"t{i}" for i in range(40)], None, "test")
    assert sizes == [8] * 5 and out.shape == (40, 2048)
    assert emb.calls == 5 and emb.texts == 40


def test_api_rejects_wrong_row_count():
    def handler(request):
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": unit_rows(1)[0]}]})

    with pytest.raises(EmbedderError):
        api(handler).embed(["a", "b"], None, "test")


def test_api_empty_key_sends_nothing():
    sent = []

    def handler(request):
        sent.append(request)
        return httpx.Response(200, json={})

    emb = ApiEmbedder("https://example.test", "", httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(EmbedderError):
        emb.embed(["a"], None, "test")
    assert sent == []


def _body(rows):
    return lambda request: httpx.Response(200, json={"data": rows})


def test_api_rejects_duplicate_index():
    rows = unit_rows(2)
    with pytest.raises(EmbedderError):
        api(_body([{"index": 0, "embedding": rows[0]}, {"index": 0, "embedding": rows[1]}])).embed(["a", "b"], None, "t")


def test_api_rejects_wrong_width():
    with pytest.raises(EmbedderError):
        api(_body([{"index": 0, "embedding": [1.0] * 10}])).embed(["a"], None, "t")


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_api_rejects_non_finite(bad):
    row = unit_rows(1)[0]
    row[5] = bad
    with pytest.raises(EmbedderError):
        api(lambda r: httpx.Response(200, content=json.dumps({"data": [{"index": 0, "embedding": row}]}))).embed(["a"], None, "t")


def test_api_counters_thread_safe():
    import threading

    def handler(request):
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": unit_rows(1)[0]}]})

    emb = api(handler)
    threads = [threading.Thread(target=lambda: [emb.embed(["a"], None, "t") for _ in range(25)]) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert emb.calls == 200 and emb.texts == 200


def test_local_load_failure_hides_path(tmp_path):
    secret = str(tmp_path / "private-dir-name")
    emb = LocalEmbedder(secret)
    with pytest.raises(EmbedderError) as err:
        emb.embed(["hello"], None, "t")
    assert "private-dir-name" not in str(err.value)


def test_local_rejects_blank():
    emb = LocalEmbedder("/nonexistent")  # must fail on the text, before any load
    with pytest.raises(ValueError):
        emb.embed(["  "], None, "test")
    assert emb.calls == 0


def test_settings_repr_hides_key():
    s = Settings("api", "m", "u", KEY, "db")
    assert KEY not in repr(s) and KEY not in str(s)


def test_load_settings_defaults_and_validation(monkeypatch):
    for name in ("PARAM_BACKEND", "PARAM_MODEL_PATH", "PARAM_API_URL", "PARAM_API_KEY", "TRAVELSATHI_DB"):
        monkeypatch.delenv(name, raising=False)
    s = load_settings()
    assert s.backend == "local" and s.api_key == ""
    assert s.db_path == ".local/travelsathi.db"
    monkeypatch.setenv("PARAM_BACKEND", "gpt")
    with pytest.raises(ValueError):
        load_settings()


def test_make_embedder_picks_backend():
    assert make_embedder(Settings("local", "p", "u", "", "d")).name == "local"
    assert make_embedder(Settings("api", "p", "https://x/v1/embeddings", KEY, "d")).name == "api"


def _ok(request):
    n = len(json.loads(request.content)["input"])
    return httpx.Response(200, json={"data": [{"index": i, "embedding": r} for i, r in enumerate(unit_rows(n))]})


def test_api_retries_then_succeeds():
    seen, sleeps = [], []

    def handler(request):
        seen.append(1)
        if len(seen) == 1:
            raise httpx.ReadTimeout("slow " + KEY, request=request)
        if len(seen) == 2:
            return httpx.Response(503)
        return _ok(request)

    out = api(handler, sleeps=sleeps).embed(["a"], None, "test")
    assert len(seen) == 3 and out.shape == (1, 2048) and len(sleeps) == 2


def test_api_gives_up_after_two_retries_without_key():
    seen = []

    def handler(request):
        seen.append(1)
        return httpx.Response(429, json={"detail": KEY})

    with pytest.raises(EmbedderError) as err:
        api(handler).embed(["a"], None, "test")
    assert len(seen) == 3 and KEY not in str(err.value) and "429" in str(err.value)


def test_api_401_fails_without_retry():
    seen = []

    def handler(request):
        seen.append(1)
        return httpx.Response(401, json={"detail": KEY})

    with pytest.raises(EmbedderError) as err:
        api(handler).embed(["a"], None, "test")
    assert len(seen) == 1 and KEY not in str(err.value) and "401" in str(err.value)


def test_cache_hit_avoids_request(tmp_path):
    seen = []

    def handler(request):
        seen.append(1)
        return _ok(request)

    first = api(handler, tmp_path).embed(["a", "b", "a"], "inst", "cards")
    assert len(seen) == 1 and (tmp_path / "api-param2-embedding.npy").exists()
    again = api(handler, tmp_path)  # new object: reads the files
    second = again.embed(["a", "b", "a"], "inst", "cards")
    assert len(seen) == 1 and again.calls == 0 and again.cache_hits == 3
    assert np.array_equal(first, second) and second.dtype == np.float32
    api(handler, tmp_path).embed(["a"], "other instruction", "cards")  # instruction is part of the key
    assert len(seen) == 2


def test_request_time_texts_are_not_cached(tmp_path):
    seen = []

    def handler(request):
        seen.append(1)
        return _ok(request)

    emb = api(handler, tmp_path)
    emb.embed(["a"], "inst", "suggest")
    emb.embed(["a"], "inst", "suggest")
    assert len(seen) == 2 and not list(tmp_path.iterdir())


def test_cache_keeps_batches_fetched_before_a_failure(tmp_path):
    seen = []

    def handler(request):
        seen.append(1)
        return _ok(request) if len(seen) == 1 else httpx.Response(401)

    with pytest.raises(EmbedderError):
        api(handler, tmp_path).embed([f"t{i}" for i in range(12)], None, "rules")
    ok = []
    api(lambda r: (ok.append(1), _ok(r))[1], tmp_path).embed([f"t{i}" for i in range(12)], None, "rules")
    assert len(ok) == 1  # only the second batch of 4 was missing


def test_corrupt_cache_is_ignored(tmp_path):
    (tmp_path / "api-param2-embedding.json").write_text("{not json")
    out = api(_ok, tmp_path).embed(["a"], None, "rules")
    assert out.shape == (1, 2048)


# Same xdist group as the page tests: workers loading the weights together can pass the 120 s timeout.
@pytest.mark.model
@pytest.mark.xdist_group("model")
@pytest.mark.timeout(600)
def test_real_model_suggests_no_cooling():
    from app.content import load_content
    from app.matching import Matcher

    s = load_settings()
    matcher = Matcher(make_embedder(s), load_content())
    top = matcher.suggest("ஏசி ஓடுது ஆனா குளிர்ந்த காற்று வரல.", "rail").top
    assert top[0].id == "rail-no-cooling"


def test_api_health_tracks_provider_recovery_and_rejects_other_models():
    models = iter(["unexpected", "param2-embedding"])

    def handler(request):
        return httpx.Response(200, json={"model": next(models), "data": [{"index": 0, "embedding": unit_rows(1)[0]}]})

    emb = api(handler)
    with pytest.raises(EmbedderError, match="unexpected model"):
        emb.embed(["a"], None, "test")
    assert not emb.available and emb.calls == 0
    assert emb.embed(["a"], None, "test").shape == (1, 2048)
    assert emb.available and emb.calls == 1
