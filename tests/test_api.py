import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.content import load_content
from app.embedder import REVISION
from app.main import create_app
from app.store import Store
from tests.conftest import FakeEmbedder

TRIP, UNIT = "12622-2026-12-17", "B3"
CSP = "default-src 'self'; frame-ancestors 'self'"


class Recording(FakeEmbedder):
    def __init__(self, keywords):
        super().__init__(keywords)
        self.log: list[str] = []

    def embed(self, texts, instruction, purpose):
        self.log.extend(texts)
        return super().embed(texts, instruction, purpose)


@pytest.fixture
def emb():
    return Recording(["air conditioning", "cooling", "water", "toilet"])


@pytest.fixture
def client(emb):
    app = create_app(load_settings(), emb, Store(":memory:", load_content()))
    with TestClient(app) as c:
        yield c


def report(client, **over):
    body = {"trip_id": TRIP, "unit": UNIT, "text": "ac is dead", "lang": "en", "reporter_id": "p1",
            "card_id": "rail-no-cooling", "urgent": False}
    return client.post("/api/reports", json={**body, **over})


def test_full_rail_story(client):
    for who, lang, text in [("p1", "ta", "ஏசி வேலை செய்யவில்லை"), ("p2", "te", "ఏసీ పనిచేయడం లేదు"), ("p3", "hi", "एसी बंद है")]:
        r = report(client, reporter_id=who, lang=lang, text=text)
        assert r.status_code == 200
    body = r.json()
    assert body["people"] == 3 and body["repeat"] is False and body["rule_ids"] == ["R-AC"]
    jobs = client.get("/api/jobs").json()["jobs"]
    assert len(jobs) == 1 and jobs[0]["people"] == 3 and jobs[0]["languages"] == ["hi", "ta", "te"]


def test_dirty_floor_separate_and_why(client):
    a = report(client, text="cooling is dead and water too", reporter_id="p1").json()
    b = report(client, text="water tap dry", card_id="rail-no-water", reporter_id="p2").json()
    assert a["job_id"] != b["job_id"]
    why = client.get(f"/api/jobs/{a['job_id']}/why").json()
    assert len(why["reports"]) == 1 and len(why["reports"][0]["scores"]) == 3
    near = why["nearest_other"]
    assert near["text"] == "water tap dry" and near["job_id"] == b["job_id"]
    assert near["card_id"] == "rail-no-water" and near["lang"] == "en"
    assert near["similarity"] == pytest.approx(0.7071, abs=1e-3)


def test_why_without_vector_and_unknown_job(client, emb):
    r = report(client, urgent=True, card_id=None).json()
    why = client.get(f"/api/jobs/{r['job_id']}/why").json()
    assert why["nearest_other"] is None and why["reports"][0]["scores"] == []
    assert client.get("/api/jobs/999/why").status_code == 404


def test_blank_text_422_no_model_call(client, emb):
    before = emb.calls
    for path, body in [("/api/suggest", {"trip_id": TRIP, "unit": UNIT, "text": "   "}),
                       ("/api/rules/search", {"text": "", "mode": "rail"})]:
        r = client.post(path, json=body)
        assert r.status_code == 422 and isinstance(r.json()["detail"], str)
    assert report(client, text="  \n ", urgent=True).status_code == 422
    assert report(client, text="  \n ", card_id=None).status_code == 422
    assert emb.calls == before


def test_501_characters_422(client):
    assert report(client, text="a" * 501).status_code == 422
    assert report(client, text="a" * 500).status_code == 200
    r = client.post("/api/suggest", json={"trip_id": TRIP, "unit": UNIT, "text": "b" * 501})
    assert r.status_code == 422 and "bbbb" not in r.text


def test_suggest_shape(client):
    r = client.post("/api/suggest", json={"trip_id": TRIP, "unit": UNIT, "text": "air conditioning stopped"})
    body = r.json()
    assert r.status_code == 200 and set(body) == {"text", "sure", "ask_urgent", "suggestions"}
    assert len(body["suggestions"]) == 2 and set(body["suggestions"][0]) == {"card_id", "score"}


@pytest.mark.parametrize("over", [{"trip_id": "nope"}, {"unit": "Z9"}, {"card_id": "nope"}, {"lang": "xx"},
                                  {"reporter_id": ""}, {"reporter_id": "x" * 65}, {"client_id": "x" * 65},
                                  {"extra": 1}, {"urgent": "maybe"}])
def test_bad_report_fields_422(client, over):
    r = report(client, **over)
    assert r.status_code == 422 and list(r.json()) == ["detail"] and isinstance(r.json()["detail"], str)
    assert "nope" not in r.text and "xx" not in r.json()["detail"].replace("max", "")


def test_unknown_trip_on_suggest_422(client):
    r = client.post("/api/suggest", json={"trip_id": "nope", "unit": UNIT, "text": "hi"})
    assert r.status_code == 422


def test_wrong_mode_card_422(client):
    assert report(client, card_id="air-delay").status_code == 422


def test_phone_is_masked_before_model_and_store(client, emb):
    emb.log.clear()
    r = report(client, text="call 9876543210 ac dead")
    assert r.status_code == 200
    client.post("/api/suggest", json={"trip_id": TRIP, "unit": UNIT, "text": "mail a@b.in 9876543210"})
    client.post("/api/rules/search", json={"text": "PNR 245-8916302", "mode": "rail"})
    assert emb.log and not any(ch.isdigit() for t in emb.log for ch in t)
    assert "@" not in "".join(emb.log)
    text = client.get("/api/jobs").json()["jobs"][0]["reports"][0]["text"]
    assert text == "call [phone] ac dead"


def test_urgent_works_when_model_fails(client, emb):
    emb.fail = True
    calls = emb.calls
    r = report(client, urgent=True, card_id=None)
    assert r.status_code == 200 and r.json()["rule_ids"] == []
    r2 = report(client, card_id="rail-medical", reporter_id="p2")
    assert r2.status_code == 200 and r2.json()["job_id"] != r.json()["job_id"]
    assert all(j["urgent"] for j in client.get("/api/jobs").json()["jobs"])
    emb.fail = False
    assert emb.calls == calls
    assert client.app.state.store.vectors(TRIP, UNIT) == []


def test_urgent_skips_embedding(client, emb):
    emb.log.clear()
    report(client, urgent=True, card_id=None)
    report(client, card_id="rail-security", reporter_id="p2")
    assert emb.log == []


def test_chosen_card_works_when_model_fails(client, emb):
    emb.fail = True
    r = report(client)
    assert r.status_code == 200 and r.json()["rule_ids"] == ["R-AC"]


def test_no_card_gives_no_rule_ids(client):
    r = report(client, card_id=None)
    assert r.status_code == 200 and r.json()["rule_ids"] == []


def test_suggest_when_model_fails_503(client, emb, monkeypatch):
    monkeypatch.setenv("PARAM_API_KEY", "sk-secret-key")
    emb.fail = True
    r = client.post("/api/suggest", json={"trip_id": TRIP, "unit": UNIT, "text": "ac"})
    assert r.status_code == 503 and isinstance(r.json()["detail"], str)
    assert "secret" not in r.text and "/" not in r.json()["detail"]
    assert client.post("/api/rules/search", json={"text": "ac", "mode": "rail"}).status_code == 503


def test_client_id_repeat_returns_same_report(client):
    a = report(client, client_id="c1").json()
    b = report(client, client_id="c1").json()
    assert a["report_id"] == b["report_id"]
    assert len(client.get("/api/jobs").json()["jobs"][0]["reports"]) == 1


def test_fixed_then_new_report_reopens_and_closed_one_is_repeat(client):
    first = report(client).json()
    assert client.post(f"/api/jobs/{first['job_id']}/status", json={"status": "accepted"}).json()["status"] == "accepted"
    assert client.post(f"/api/jobs/{first['job_id']}/status", json={"status": "fixed"}).json()["status"] == "fixed"
    again = report(client, reporter_id="p2").json()
    assert again["job_id"] == first["job_id"] and again["repeat"] is False
    assert client.post(f"/api/jobs/{first['job_id']}/status", json={"status": "fixed"}).json()["status"] == "fixed"
    for who in ("p1", "p2"):
        done = client.post(f"/api/jobs/{first['job_id']}/confirm", json={"reporter_id": who, "fixed": True}).json()
    assert done["status"] == "closed"
    r = client.post(f"/api/jobs/{first['job_id']}/status", json={"status": "accepted"})
    assert r.status_code == 409 and isinstance(r.json()["detail"], str)
    late = report(client, reporter_id="p3").json()
    assert late["job_id"] != first["job_id"] and late["repeat"] is True


def test_bad_status_422_and_unknown_job_404(client):
    job = report(client).json()["job_id"]
    assert client.post(f"/api/jobs/{job}/status", json={"status": "done"}).status_code == 422
    assert client.post("/api/jobs/999/status", json={"status": "fixed"}).status_code == 404
    assert client.post("/api/jobs/abc/status", json={"status": "fixed"}).status_code == 422


def test_rules_search_and_check(client):
    s = client.post("/api/rules/search", json={"text": "cooling", "mode": "rail"})
    assert s.status_code == 200 and set(s.json()) == {"found", "matches", "passages"}
    assert client.post("/api/rules/search", json={"text": "cooling", "mode": "bus"}).status_code == 422
    c = client.post("/api/rules/check", json={"rule_id": "R-AC", "facts": {
        "ac_failed_on_my_trip": True, "still_on_train": True, "travel_class": "3A", "ac_fare": 1450, "base_fare": 520}})
    body = c.json()
    assert c.status_code == 200 and body["state"] == "supported"
    assert body["amount"] == 930 and set(body) == {"state", "missing", "steps", "steps_text", "amount", "limit"}
    assert set(body["steps_text"]["claim_20h"]) == {"en", "hi", "ta", "te", "mr"}
    ask = client.post("/api/rules/check", json={"rule_id": "R-AC", "facts": {}}).json()
    assert ask["state"] == "ask" and ask["missing"]
    assert client.post("/api/rules/check", json={"rule_id": "nope", "facts": {}}).status_code == 422
    assert client.post("/api/rules/check", json={"rule_id": "R-AC", "facts": {"still_on_train": "yes"}}).status_code == 422


def test_content_has_no_internal_fields(client):
    r = client.get("/api/content")
    body = r.json()
    assert set(body) == {"languages", "strings", "trips", "cards", "desks", "facts", "rules", "passages"}
    for bad in ('"examples"', '"search"', '"decoys"'):
        assert bad not in r.text
    assert set(body["cards"][0]) == {"id", "mode", "label", "urgent", "desk", "due_min"}
    assert set(body["rules"][0]) == {"id", "mode", "title", "source", "clause", "checkable", "facts"}


def test_health_and_degraded_start(emb):
    store = Store(":memory:", load_content())
    emb.fail = True
    with TestClient(create_app(load_settings(), emb, store)) as c:
        assert c.get("/api/health").json()["status"] == "degraded"
        assert c.post("/api/suggest", json={"trip_id": TRIP, "unit": UNIT, "text": "ac"}).status_code == 503
        assert report(c).status_code == 200
        emb.fail = False
        c.app.state.service._clock = lambda: 1e12   # past the retry cooldown
        assert c.post("/api/suggest", json={"trip_id": TRIP, "unit": UNIT, "text": "ac"}).status_code == 200
        h = c.get("/api/health").json()
    assert h["status"] == "ok" and h["model"] == "param2-embedding" and h["revision"] == REVISION
    assert h["calls"] == emb.calls and h["texts"] == emb.texts and h["backend"] in ("local", "api")


def test_demo_reset_without_header_leaves_passenger_queue_alone(client):
    report(client)
    assert client.post("/api/demo/reset").json() == {"ok": True}
    assert len(client.get("/api/jobs").json()["jobs"]) == 1


def test_error_bodies_are_detail_only(client):
    for r in (client.get("/api/nothing"), client.delete("/api/jobs"), client.post("/api/reports", content=b"{bad")):
        assert list(r.json()) == ["detail"] and isinstance(r.json()["detail"], str)


def test_pages_served_and_security_headers(client):
    for path in ("/", "/welcome", "/about", "/rail", "/rail/queue", "/rail/analytics", "/rail/crew", "/demo", "/api/health"):
        r = client.get(path)
        assert r.status_code == 200
        assert r.headers["content-security-policy"] == CSP
        assert r.headers["x-content-type-options"] == "nosniff"
    red = client.get("/staff", follow_redirects=False)
    assert red.status_code == 302 and red.headers["location"] == "/rail/queue"


def test_text_responses_are_gzipped(client):
    raw = client.get("/api/content", headers={"accept-encoding": "gzip"})
    assert raw.headers["content-encoding"] == "gzip"


def test_content_etag_gives_304(client):
    first = client.get("/api/content")
    tag = first.headers["etag"]
    again = client.get("/api/content", headers={"if-none-match": tag})
    assert again.status_code == 304
    assert client.get("/api/jobs").headers["cache-control"] == "no-store"
    page = client.get("/rail")
    assert page.headers["cache-control"] == "no-cache" and page.headers.get("etag")
    assert client.get("/rail", headers={"if-none-match": page.headers["etag"]}).status_code == 304


def test_service_worker_and_manifest_at_root(client):
    sw = client.get("/sw.js")
    assert sw.status_code == 200 and sw.headers["cache-control"] == "no-cache"
    assert "javascript" in sw.headers["content-type"]
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200 and manifest.json()["start_url"] == "/"


def test_static_file_gives_304(client):
    first = client.get("/static/passenger.js")
    assert first.status_code == 200 and first.headers["etag"]
    assert client.get("/static/passenger.js", headers={"if-none-match": first.headers["etag"]}).status_code == 304


@pytest.mark.parametrize("path", ["/static/../main.py", "/static/%2e%2e/main.py", "/static/..%2fmain.py",
                                  "/static/%2e%2e%2fconfig.py", "/static/..%5cmain.py"])
def test_static_path_traversal_is_refused(client, path):
    r = client.get(path)
    assert r.status_code in (400, 404) and "create_app" not in r.text


def test_host_defaults_to_localhost(monkeypatch):
    import app.__main__ as entry

    seen = {}
    monkeypatch.delenv("HOST", raising=False)
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.setattr(entry, "create_app", lambda: "app")
    monkeypatch.setattr(entry.uvicorn, "run", lambda application, **kw: seen.update(kw))
    entry.main()
    assert seen["host"] == "127.0.0.1" and seen["port"] == 8000


@pytest.mark.parametrize("header", ['W/"{t}"', '"nope", W/"{t}"', '"nope" , "{t}"', "*"])
def test_content_weak_etag_and_lists_match(client, header):
    tag = client.get("/api/content").headers["etag"].strip('"')
    assert client.get("/api/content", headers={"if-none-match": header.replace("{t}", tag)}).status_code == 304
    assert client.get("/api/content", headers={"if-none-match": 'W/"other"'}).status_code == 200


def test_repeated_client_id_does_not_call_the_embedder(client, emb):
    first = report(client, client_id="c-once").json()
    seen = len(emb.log)
    again = report(client, client_id="c-once")
    assert again.status_code == 200 and again.json() == first
    assert len(emb.log) == seen


def test_why_does_not_rebuild_the_matcher(emb):
    emb.fail = True
    with TestClient(create_app(load_settings(), emb, Store(":memory:", load_content()))) as c:
        made = report(c).json()
        emb.fail = False
        calls = emb.calls
        assert c.get(f"/api/jobs/{made['job_id']}/why").status_code == 200
        assert emb.calls == calls


def test_failed_matcher_build_waits_five_seconds(emb):
    emb.fail = True
    clock = [100.0]
    app = create_app(load_settings(), emb, Store(":memory:", load_content()))
    service = app.state.service
    service._clock = lambda: clock[0]
    service._failed_at = 100.0   # the failed build at start-up
    with TestClient(app) as c:
        body = {"trip_id": TRIP, "unit": UNIT, "text": "ac"}
        clock[0] = 200.0
        assert c.post("/api/suggest", json=body).status_code == 503   # a build attempt that fails
        emb.fail = False
        clock[0] = 203.0
        assert c.post("/api/suggest", json=body).status_code == 503   # still cooling down
        assert emb.calls == 0
        clock[0] = 205.5
        assert c.post("/api/suggest", json=body).status_code == 200


def test_static_files_say_no_cache_and_still_give_304(client):
    first = client.get("/static/outbox.js")
    assert first.headers["cache-control"] == "no-cache" and first.headers["etag"]
    again = client.get("/static/outbox.js", headers={"if-none-match": first.headers["etag"]})
    assert again.status_code == 304


def test_guided_story_has_separate_jobs_and_reset(client):
    assert report(client).status_code == 200
    demo = {"X-TravelSathi-Demo": "1"}
    assert client.get("/api/jobs", headers=demo).json()["jobs"] == []
    body = {"trip_id": TRIP, "unit": UNIT, "text": "AC not working", "lang": "en",
            "reporter_id": "demo-en", "card_id": "rail-no-cooling", "urgent": False}
    result = client.post("/api/reports", headers=demo, json=body)
    assert result.status_code == 200 and result.json()["people"] == 1
    assert client.post("/api/demo/reset", headers=demo).status_code == 200
    assert not client.get("/api/jobs", headers=demo).json()["jobs"]
    assert client.get("/api/jobs").json()["jobs"][0]["people"] == 1


def test_api_health_distinguishes_a_warm_index_from_a_working_api(emb):
    from dataclasses import replace

    settings = replace(load_settings(), backend="api", api_key="")
    with TestClient(create_app(settings, emb, Store(":memory:", load_content()))) as c:
        assert c.get("/api/health").json()["revision"] is None
        emb.available = False
        assert c.get("/api/health").json()["status"] == "degraded"
        emb.available = True
        assert c.get("/api/health").json()["status"] == "ok"


def test_identifiers_are_cleaned_for_every_live_query_and_storage(client, emb):
    raw = "AC B३, PNR Z7Y8X9 · booking ref aBcDef · PNR abcdef, ID २३४५ ६७८९ १२३४, foo@example.org"
    safe = "AC B3, PNR [PNR] · booking ref [PNR] · PNR [PNR], ID [ID], [email]"
    emb.log.clear()
    assert report(client, text=raw).status_code == 200
    for endpoint, fields in [
        ("suggest", {"trip_id": TRIP, "unit": UNIT}),
        ("jobs/search", {}),
        ("rules/search", {"mode": "rail"}),
    ]:
        assert client.post("/api/" + endpoint, json={"text": raw, **fields}).status_code == 200
    assert emb.log == [safe] * 4
    assert client.get("/api/jobs").json()["jobs"][0]["reports"][0]["text"] == safe


def test_crew_acceptance_claims_only_an_available_job_on_the_same_trip(client):
    job = report(client).json()["job_id"]
    path = f"/api/jobs/{job}/status"
    assert client.post(path, json={"status": "accepted", "staff_id": "S-CAB-1"}).status_code == 409
    result = client.post(path, json={"status": "accepted", "staff_id": "S-ELE-1"}).json()
    assert result["assigned_to"] == "S-ELE-1" and result["accepted_at"] == result["assigned_at"]
    assert client.post(path, json={"status": "accepted", "staff_id": "S-TTE-1"}).status_code == 409
    assert client.post(path, json={"status": "fixed", "staff_id": "S-TTE-1"}).status_code == 409
    assert client.post(path, json={"status": "fixed", "staff_id": "S-ELE-1"}).json()["assigned_to"] == "S-ELE-1"
