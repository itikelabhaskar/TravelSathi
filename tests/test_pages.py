"""Browser tests for the static GitHub Pages copy: built into a temp dir and served under a subpath."""

import functools
import http.server
import json
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest

pytestmark = [pytest.mark.timeout(300), pytest.mark.xdist_group("pages")]

ROOT = Path(__file__).parent.parent
SUB = "/embeddathon/"
AC = "rail-no-cooling"
TRIP, UNIT = "12622-2026-12-17", "B3"


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class Subpath(Quiet):
    """Serves the site directory under /embeddathon/, as GitHub Pages does; other paths are 404."""

    def translate_path(self, path):
        if not path.startswith(SUB):
            return "/nonexistent"
        return super().translate_path("/" + path[len(SUB):])


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    subprocess.run([sys.executable, str(ROOT / "tools" / "pages" / "build.py"), str(out)], check=True, capture_output=True)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Subpath, directory=str(out)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield {"url": f"http://127.0.0.1:{port}{SUB}", "dir": out}
    server.shutdown()


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception:  # the pinned build may be missing; use the newest one in the cache
            found = sorted(Path.home().glob("Library/Caches/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell"))
            found += sorted(Path.home().glob(".cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell"))
            if not found:
                raise
            b = p.chromium.launch(executable_path=str(found[-1]))
        yield b
        b.close()


class Watch:
    """Console errors, failed requests and any request that is not a static file of the site."""

    def __init__(self, page, site):
        self.errors, self.bad = [], []
        page.on("console", lambda m: m.type == "error" and self.errors.append(m.text))
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("request", lambda r: self.bad.append(r.url) if not r.url.startswith(site["url"]) or "/api/" in r.url else None)
        page.on("response", lambda r: self.errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)


@pytest.fixture
def ctx(browser, site):
    """One browser context (one origin, one localStorage) with a fresh demo state."""
    c = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    c.watches = []
    c.open = lambda path: _open(c, site, path)
    yield c
    c.close()


def _open(c, site, path):
    page = c.new_page()
    page.watch = Watch(page, site)
    c.watches.append(page.watch)
    page.goto(site["url"] + path)
    return page


def call(page, path, body=None):
    """A request through the page's own fetch, as the app makes it."""
    return page.evaluate(
        """async ([p, b]) => { const r = await fetch(p, b === null ? {} : {method: 'POST', body: JSON.stringify(b)});
                              return {status: r.status, body: await r.json()}; }""", [path, body])


def text_of(site, key, lang):
    return json.loads((site["dir"] / "pages-content.json").read_text(encoding="utf-8"))["strings"][key][lang]


def test_build_has_no_absolute_paths_or_extras(site):
    sys.path.insert(0, str(ROOT / "tools" / "pages"))
    import build

    assert build.leftovers(site["dir"]) == []
    top = {p.name for p in site["dir"].iterdir()}
    assert {"index.html", "staff.html", "demo.html", "data.json", "static"} <= top
    assert not top & {"docs", "TravelSathi", "evaluation", ".env", "app"}
    assert not (site["dir"] / "static" / "sw.js").exists()
    assert "Demo copy: Param 2 results were computed in advance" in (site["dir"] / "index.html").read_text(encoding="utf-8")


def test_passenger_sample_flow_reaches_staff_board(ctx, site):
    p = ctx.open("?lang=en")
    p.wait_for_selector("textarea")
    sample = p.locator(".sample").first
    sample.click()
    assert p.input_value("textarea") == text_of(site, "sample_" + AC, "en")
    p.click("#actions .btn")
    p.wait_for_selector(".quote")   # the choose screen: suggestions came back from the replay
    assert call(p, "/api/suggest", {"trip_id": TRIP, "unit": UNIT, "text": text_of(site, "sample_" + AC, "en")})["body"]["suggestions"]
    p.wait_for_selector("#actions .btn.left")
    p.locator("#actions .btn.left").first.click()
    p.wait_for_selector(".rule .opts")
    staff = ctx.open("staff.html")
    staff.locator(".job").first.wait_for()
    assert staff.locator(".job").count() == 1
    assert not any(w.bad or w.errors for w in ctx.watches), [(w.bad, w.errors) for w in ctx.watches]


def test_three_demo_phones_make_one_job(ctx, site):
    demo = ctx.open("demo.html")
    demo.wait_for_load_state("load")
    frames = {}
    for lang in ("ta", "te", "hi"):
        frames[lang] = next(f for f in demo.frames if f"lang={lang}" in f.url)
    for lang, f in frames.items():
        f.wait_for_selector("textarea")
        f.locator(".sample").first.click()
        f.click("#actions .btn")
        f.wait_for_selector("#actions .btn.left")
        f.locator("#actions .btn.left").first.click()
        f.wait_for_selector(".rule .opts")
    board = next(f for f in demo.frames if f.url.endswith("staff.html"))
    board.get_by_text("3 passengers").wait_for()
    assert board.locator(".job").count() == 1
    jobs = call(demo, "/api/jobs")["body"]["jobs"]
    assert len(jobs) == 1 and jobs[0]["people"] == 3 and jobs[0]["languages"] == ["hi", "ta", "te"]
    assert not any(w.bad or w.errors for w in ctx.watches), [(w.bad, w.errors) for w in ctx.watches]


def test_confirm_loop_closes_after_two_fixed_answers(ctx):
    p = ctx.open("?lang=en")
    p.wait_for_selector("textarea")
    ids = []
    for who in ("a", "b", "c"):
        r = call(p, "/api/reports", {"trip_id": TRIP, "unit": UNIT, "text": "", "lang": "en", "reporter_id": who,
                                     "card_id": AC, "urgent": False})
        assert r["status"] == 200, r
        ids.append(r["body"]["job_id"])
    job = ids[0]
    assert set(ids) == {job}
    assert call(p, f"/api/jobs/{job}/confirm", {"reporter_id": "a", "fixed": True})["status"] == 409   # staff have not said fixed
    assert call(p, f"/api/jobs/{job}/status", {"status": "fixed"})["body"]["status"] == "fixed"
    assert call(p, f"/api/jobs/{job}/confirm", {"reporter_id": "zzz", "fixed": True})["status"] == 403
    one = call(p, f"/api/jobs/{job}/confirm", {"reporter_id": "a", "fixed": True})["body"]
    assert one["status"] == "fixed" and one["yes"] == 1
    two = call(p, f"/api/jobs/{job}/confirm", {"reporter_id": "b", "fixed": True})["body"]
    assert two["status"] == "closed" and two["yes"] == 2 and two["my_answer"] is True
    # a closed job takes no new report: a later report is a repeat
    again = call(p, "/api/reports", {"trip_id": TRIP, "unit": UNIT, "text": "", "lang": "en", "reporter_id": "d", "card_id": AC, "urgent": False})
    assert again["body"]["job_id"] != job and again["body"]["repeat"] is True
    # a second job: one "still broken" reopens it
    call(p, f"/api/jobs/{again['body']['job_id']}/status", {"status": "fixed"})
    back = call(p, f"/api/jobs/{again['body']['job_id']}/confirm", {"reporter_id": "d", "fixed": False})["body"]
    assert back["status"] == "open" and back["reopened"] == 1
    assert not any(w.bad or w.errors for w in ctx.watches)


def test_routes_search_rules_and_unknown_text(ctx, site):
    p = ctx.open("?lang=en")
    p.wait_for_selector("textarea")
    assert call(p, "/api/health")["body"]["backend"] == "pages-replay"
    unknown = call(p, "/api/suggest", {"trip_id": TRIP, "unit": UNIT, "text": "something nobody precomputed 12345"})["body"]
    assert unknown["sure"] is False and unknown["suggestions"] == []
    text = text_of(site, "sample_" + AC, "ta")
    call(p, "/api/reports", {"trip_id": TRIP, "unit": UNIT, "text": text, "lang": "ta", "reporter_id": "t", "card_id": AC, "urgent": False})
    found = call(p, "/api/jobs/search", {"text": text_of(site, "sample_" + AC, "hi")})["body"]["matches"]
    assert found and found[0]["score"] is not None
    assert call(p, "/api/jobs/search", {"text": text[:6]})["body"]["matches"][0]["score"] is None   # substring fallback
    job = call(p, "/api/jobs")["body"]["jobs"][0]["id"]
    why = call(p, f"/api/jobs/{job}/why")["body"]
    assert len(why["reports"][0]["scores"]) == 3
    check = call(p, "/api/rules/check", {"rule_id": "R-AC", "facts": {"ac_failed_on_my_trip": True, "still_on_train": True, "travel_class": "3A"}})["body"]
    assert check["state"] == "supported" and check["steps"] == ["get_certificate", "claim_20h"] and check["steps_text"]["claim_20h"]
    assert call(p, "/api/rules/check", {"rule_id": "R-AC", "facts": {}})["body"]["state"] == "ask"
    assert call(p, "/api/rules/search", {"text": "cooling", "mode": "rail"})["status"] == 200
    assert call(p, "/api/reports", {"trip_id": "nope", "unit": "x", "text": "a", "lang": "en", "reporter_id": "t", "card_id": None, "urgent": False})["status"] == 422
    assert call(p, "/api/demo/reset", {})["body"] == {"ok": True}
    assert call(p, "/api/jobs")["body"]["jobs"] == []
