"""Browser integration against deterministic endpoints. No key or external network required."""
import json
import struct

import pytest

from tests.test_pages import AC, TRIP, UNIT, browser, call, ctx, site  # noqa: F401

pytestmark = [pytest.mark.timeout(90), pytest.mark.xdist_group("pages")]
PROVIDER = "https://api-3cf4b59f.bharatgen.com/v1/embeddings"
SPACE = "https://itikelabhaskar-travelsathi.hf.space/gradio_api/call/"
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "authorization,content-type",
        "access-control-allow-methods": "POST,GET,OPTIONS"}


def vectors(site):
    """Use real reference rows to test both scoring paths without recomputing weights."""
    meta = json.loads((site["dir"] / "index.json").read_text())
    rows = meta["rows"]
    raw = (site["dir"] / "index.f32").read_bytes()
    assert len(raw) == 542 * 2048 * 4

    def row(kind, key):
        i = next(i for i, (group, name, _) in enumerate(rows) if group == kind and name == key)
        return struct.unpack_from("<2048f", raw, i * 2048 * 4)
    return row("issue", AC), row("rule", "R-LATE")


def test_key_is_ephemeral_and_masked_input_only_goes_to_bharatgen(ctx, site):
    report, rights = vectors(site)
    requests = []

    def provider(route):
        if route.request.method == "OPTIONS":
            return route.fulfill(status=200, headers=CORS)
        body = route.request.post_data_json
        assert route.request.headers["authorization"] == "Bearer synthetic-test-only"
        requests.append(body)
        v = rights if body["instruction"].startswith("Retrieve") else report
        route.fulfill(json={"model": "param2-embedding", "data": [{"index": 0, "embedding": v}]}, headers=CORS)

    ctx.route(PROVIDER, provider)
    p = ctx.open("passenger.html?connect=1&lang=en")
    p.fill(".ts-provider input", "synthetic-test-only")
    p.click(".ts-provider .ts-save:last-child")
    p.wait_for_selector(".ts-provider", state="detached")
    assert "Your key" in p.inner_text(".ts-source")
    p.fill("#text", "PNR abcdef, vents only blow hot air above my seat.")
    p.click("#actions .btn")
    p.wait_for_selector(".by-param")
    assert "AC is not cooling" in p.locator(".pick").first.inner_text()
    assert requests[-1]["input"] == ["PNR [PNR], vents only blow hot air above my seat."]
    p.locator("#actions .pick").first.click()
    p.wait_for_selector(".jobview")
    assert len(requests) == 2  # one connection check, one typed report, no repeat at confirmation
    assert "synthetic-test-only" not in p.evaluate("JSON.stringify([location.href,localStorage,sessionStorage,document.body.innerHTML])")
    found = call(p, "/api/rules/search", {"mode": "rail", "text": "I decided not to board my very late train."})
    assert found["body"]["matches"][0]["rule_id"] == "R-LATE"
    assert requests[-1]["instruction"].startswith("Retrieve")
    assert all(url == PROVIDER for url in p.watch.bad)
    p.reload()
    p.wait_for_selector(".ts-source")
    assert "Saved matches" in p.inner_text(".ts-source")
    assert not p.locator(".ts-provider").count()


def test_zero_quota_uses_cpu_once_then_manual_fallback(ctx, site):
    report, _ = vectors(site)
    calls = []

    def serve(route):
        req = route.request
        if req.method == "OPTIONS":
            return route.fulfill(status=200, headers=CORS)
        assert "authorization" not in req.headers
        method = req.url.removeprefix(SPACE).split("/")[0]
        if req.method == "POST":
            calls.append(method)
            return route.fulfill(json={"event_id": "test-job"}, headers=CORS)
        if method == "embed" or len(calls) > 2:
            event = 'event: error\ndata: {"title": "Queue unavailable"}\n\n'
        else:
            event = "event: complete\ndata: " + json.dumps([report]) + "\n\n"
        route.fulfill(body=event, content_type="text/event-stream", headers=CORS)

    ctx.route(SPACE + "**", serve)
    p = ctx.open("passenger.html?live=space")
    p.wait_for_selector("#text")
    body = {"trip_id": TRIP, "unit": UNIT, "text": "The vent over my bunk blows hot air."}
    result = call(p, "/api/suggest", body)
    assert result["body"]["suggestions"][0]["card_id"] == AC
    assert calls == ["embed", "embed_cpu"] and "HF CPU" in p.inner_text(".ts-source")
    result = call(p, "/api/suggest", {**body, "text": "A different report"})
    assert calls == ["embed", "embed_cpu", "embed_cpu"]
    assert result["status"] == 503 and "failed" in p.inner_text(".ts-source")
    p.click(".ts-source")
    p.click(".ts-provider .ts-more")
    assert "Saved matches" in p.inner_text(".ts-source")
    assert not call(p, "/api/suggest", body)["body"]["suggestions"]
    assert len(calls) == 3


def test_rejected_key_never_changes_mode(ctx):
    ctx.route(PROVIDER, lambda route: route.fulfill(status=200 if route.request.method == "OPTIONS" else 401,
                                                     headers=CORS, body=""))
    p = ctx.open("passenger.html?connect=1")
    p.fill(".ts-provider input", "fake-test-only")
    p.get_by_role("button", name="Connect my key").click()
    p.wait_for_selector(".ts-answer:has-text('Access denied')")
    assert p.input_value(".ts-provider input") == ""
    assert p.evaluate("window.TSPages.live.mode") == "replay"
