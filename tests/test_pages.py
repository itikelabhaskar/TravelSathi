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


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 128   # the default backlog of 5 resets connections when a page loads many scripts at once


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
    server = Server(("127.0.0.1", port), functools.partial(Subpath, directory=str(out)))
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
    assert {"index.html", "passenger.html", "desk.html", "crew.html", "staff.html", "demo.html", "data.json", "static"} <= top
    assert not top & {"docs", "TravelSathi", "evaluation", ".env", "app"}
    assert not (site["dir"] / "static" / "sw.js").exists()
    assert "Demo copy (precomputed Param 2):" in (site["dir"] / "index.html").read_text(encoding="utf-8")


def test_welcome_links_reach_all_modes(ctx):
    w = ctx.open("")
    assert w.locator("main a[href='passenger.html']").count() == 1
    assert w.locator("main a[href='desk.html']").count() == 1
    assert w.locator("main a[href='crew.html']").count() == 1
    assert w.locator("main a[href='demo.html']").count() == 1


def test_passenger_sample_flow_reaches_staff_board(ctx, site):
    p = ctx.open("passenger.html?lang=en")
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
    desk = ctx.open("desk.html?screen=queue&officer=S-TTE-1")
    desk.locator(".rows.queue > .rw").first.wait_for()
    assert desk.locator(".rows.queue > .rw").count() == 1
    crew = ctx.open("crew.html?staff=S-ELE-1")
    crew.locator(".job").first.wait_for()
    assert crew.locator(".job").count() == 1
    welcome = ctx.open("index.html")
    assert welcome.locator(".door").count() == 2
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
    board = next(f for f in demo.frames if "desk.html" in f.url)
    board.get_by_text("3 passengers").wait_for()
    assert board.locator(".rows.queue > .rw").count() == 1
    jobs = call(demo, "/api/jobs")["body"]["jobs"]
    assert len(jobs) == 1 and jobs[0]["people"] == 3 and jobs[0]["languages"] == ["hi", "ta", "te"]
    assert not any(w.bad or w.errors for w in ctx.watches), [(w.bad, w.errors) for w in ctx.watches]


def test_confirm_loop_closes_after_two_fixed_answers(ctx):
    p = ctx.open("passenger.html?lang=en")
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
    p = ctx.open("passenger.html?lang=en")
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


def get(page, path):
    return page.evaluate("async (p) => { const r = await fetch(p); return {status: r.status, body: await r.json()}; }", path)


def test_staff_ops_routes_match_the_server(ctx, site):
    p = ctx.open("passenger.html?lang=en")
    p.wait_for_selector("textarea")
    # content: cards carry due_min, as the server's /api/content does
    cards = {c["id"]: c for c in get(p, "/api/content")["body"]["cards"]}
    assert cards[AC]["due_min"] == 30
    roster = get(p, "/api/staff")["body"]["staff"]
    assert len(roster) == 10 and {"id", "name", "role", "desk", "trip_id", "station", "division"} <= set(roster[0])
    # a fresh job: due time from the card, not overdue, nobody assigned
    new = call(p, "/api/reports", {"trip_id": TRIP, "unit": UNIT, "text": "", "lang": "en", "reporter_id": "o", "card_id": AC, "urgent": False})["body"]
    job = get(p, "/api/jobs")["body"]["jobs"][0]
    assert job["id"] == new["job_id"] and job["overdue"] is False
    assert (job["assigned_to"], job["assigned_at"], job["escalated"], job["escalated_at"]) == (None, None, 0, None)
    assert p.evaluate("([a, b]) => (Date.parse(a) - Date.parse(b)) / 60000", [job["due_at"], job["first_at"]]) == 30
    # assign: 404 job, 400 staff, 422 body, then ok; re-assigning replaces
    assert call(p, "/api/jobs/999/assign", {"staff_id": roster[0]["id"]})["status"] == 404
    assert call(p, f"/api/jobs/{job['id']}/assign", {"staff_id": "nobody"})["status"] == 400
    assert call(p, f"/api/jobs/{job['id']}/assign", {})["status"] == 422
    assert call(p, f"/api/jobs/{job['id']}/assign", {"staff_id": ""})["status"] == 422
    first = call(p, f"/api/jobs/{job['id']}/assign", {"staff_id": roster[0]["id"]})["body"]
    assert first["assigned_to"] == roster[0]["id"] and first["assigned_at"]
    assert call(p, f"/api/jobs/{job['id']}/assign", {"staff_id": roster[1]["id"]})["body"]["assigned_to"] == roster[1]["id"]
    # escalate: 404, then repeating keeps the first time
    assert call(p, "/api/jobs/999/escalate", {})["status"] == 404
    esc = call(p, f"/api/jobs/{job['id']}/escalate", {})["body"]
    assert esc["escalated"] == 1 and esc["escalated_at"]
    p.wait_for_timeout(20)
    assert call(p, f"/api/jobs/{job['id']}/escalate", {})["body"]["escalated_at"] == esc["escalated_at"]
    # control: unknown trip 404, missing trip 422; units in trip order
    assert get(p, "/api/control?trip_id=nope")["status"] == 404
    assert get(p, "/api/control")["status"] == 422
    ctl = get(p, f"/api/control?trip_id={TRIP}")["body"]
    assert {"trip_id", "name", "route", "mode", "stops", "position", "current_stop", "units", "overdue_jobs"} == set(ctl)
    unit = next(u for u in ctl["units"] if u["unit"] == UNIT)
    assert unit == {"unit": UNIT, "open": 1, "urgent": False, "overdue": 0} and ctl["overdue_jobs"] == []
    # push the job's start two hours back in the stored state: it is now overdue
    p.evaluate("""() => { const k = 'travelsathi-pages-state', s = JSON.parse(localStorage.getItem(k));
                          s.jobs.forEach((j) => { j.first_at -= 2 * 3600000; }); localStorage.setItem(k, JSON.stringify(s)); }""")
    late = get(p, f"/api/control?trip_id={TRIP}")["body"]
    assert [j["id"] for j in late["overdue_jobs"]] == [job["id"]] and late["overdue_jobs"][0]["overdue"] is True
    assert next(u for u in late["units"] if u["unit"] == UNIT)["overdue"] == 1
    # analytics shape and numbers
    call(p, f"/api/jobs/{job['id']}/status", {"status": "accepted"})
    call(p, f"/api/jobs/{job['id']}/status", {"status": "fixed"})
    ana = get(p, "/api/analytics")["body"]
    assert set(ana) == {"reports", "jobs", "merged_duplicates", "median_accept_min", "median_fix_min", "top_cards", "by_trip",
                        "by_unit", "repeat_problems", "confirmation"}
    assert (ana["reports"], ana["jobs"], ana["merged_duplicates"]) == (1, 1, 0)
    assert ana["median_accept_min"] == ana["median_fix_min"] == 120.0
    assert ana["top_cards"] == [{"card_id": AC, "reports": 1, "share": 1.0}]
    assert ana["by_trip"] == [{"trip_id": TRIP, "jobs": 1, "reports": 1}]
    assert ana["by_unit"] == [{"trip_id": TRIP, "unit": UNIT, "jobs": 1, "reports": 1}]
    assert ana["confirmation"] == {"answers": 0, "fixed": 0, "rate": None}
    # fixed jobs are no longer overdue and can still be assigned; closed ones cannot
    assert get(p, "/api/jobs")["body"]["jobs"][0]["overdue"] is False
    assert call(p, f"/api/jobs/{job['id']}/assign", {"staff_id": roster[0]["id"]})["status"] == 200
    call(p, f"/api/jobs/{job['id']}/confirm", {"reporter_id": "o", "fixed": True})
    closed = get(p, "/api/jobs")["body"]["jobs"][0]
    assert closed["status"] == "closed"
    assert call(p, f"/api/jobs/{job['id']}/assign", {"staff_id": roster[0]["id"]})["status"] == 409
    assert call(p, f"/api/jobs/{job['id']}/escalate", {})["status"] == 409
    assert get(p, "/api/analytics")["body"]["confirmation"] == {"answers": 1, "fixed": 1, "rate": 1.0}
    call(p, "/api/demo/reset", {})
