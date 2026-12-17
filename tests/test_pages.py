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

from evaluation import SOURCE

pytestmark = [pytest.mark.timeout(300), pytest.mark.xdist_group("pages")]

SUB = "/TravelSathi/"
AC = "rail-no-cooling"
TRIP, UNIT = "12622-2026-12-17", "B3"


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 128   # the default backlog of 5 resets connections when a page loads many scripts at once


class Subpath(Quiet):
    """Serves the site directory under /TravelSathi/, as GitHub Pages does; other paths are 404."""

    def translate_path(self, path):
        if not path.startswith(SUB):
            return "/nonexistent"
        return super().translate_path("/" + path[len(SUB):])


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    subprocess.run([sys.executable, str(SOURCE / "tools" / "pages" / "build.py"), str(out)], check=True, capture_output=True)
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
    sys.path.insert(0, str(SOURCE / "tools" / "pages"))
    import build

    assert build.leftovers(site["dir"]) == []
    top = {p.name for p in site["dir"].iterdir()}
    assert {"index.html", "passenger.html", "about.html", "desk.html", "crew.html", "staff.html", "demo.html", "data.json", "static"} <= top
    assert not top & {"docs", "TravelSathi", "evaluation", ".env", "app"}
    assert not (site["dir"] / "static" / "sw.js").exists()
    assert "<html data-replay " in (site["dir"] / "index.html").read_text(encoding="utf-8")


def test_welcome_links_reach_all_modes(ctx):
    w = ctx.open("")
    w.wait_for_selector("#service:visible")
    assert "stay in this browser" in w.inner_text("#service")
    for mode, trip in (("Flight", "DA214"), ("Train", "12622")):
        w.get_by_role("button", name=mode).click()
        for page in ("passenger", "crew", "desk"):
            assert w.locator(f"main a[href^='{page}.html?trip={trip}']").count() == 1
    assert w.locator("main a[href='demo.html']").count() == 1
    w.locator(".about-link").click()
    w.wait_for_selector(".row-score")
    assert "Sample answers" in w.inner_text(".byline")


def test_live_entry_keeps_flight_and_language_without_contacting_a_provider(ctx):
    page = ctx.open("")
    page.evaluate("localStorage.setItem('ts:lang', 'ta')")
    page.reload()
    page.click('[data-mode="flight"]')
    page.click(".try-matching")
    page.wait_for_selector(".ts-provider[open]")
    assert "trip=DA214" in page.url and "unit=Departure+gate" in page.url
    assert "lang=ta" in page.url and "connect=" not in page.url
    assert page.locator('.ts-provider input[type="password"]').is_visible()
    page.click(".ts-provider .ts-more")
    assert page.evaluate("window.TSPages.live.mode") == "replay"
    assert not page.watch.bad and not page.watch.errors


def test_narrow_space_frame_offers_the_full_app_without_changing_story_frames(ctx, site):
    page = ctx.new_page()
    page.set_content(f'<base href="{site["url"]}"><iframe width="226" src="passenger.html?live=space"></iframe>')
    frame = page.frame_locator("iframe")
    link = frame.get_by_role("link", name="Open full screen")
    assert link.get_attribute("href") == "passenger.html?live=space"
    assert link.is_visible() and not frame.locator("#app").is_visible()
    page.locator("iframe").evaluate("frame => frame.width = '360'")
    assert frame.locator("#app").is_visible() and not link.is_visible()
    page.locator("iframe").evaluate("frame => { frame.width = '226'; frame.src = 'passenger.html?story=1'; }")
    frame.locator("#app").wait_for()
    assert frame.locator(".ts-open-app").count() == 0


def test_rotating_brand_fits_a_small_phone_and_pauses(ctx, site):
    page = ctx.new_page()
    page.set_viewport_size({"width": 320, "height": 680})
    page.clock.install()
    page.goto(site["url"] + "about.html")
    page.evaluate("document.fonts.ready")
    current = page.locator(".wordmark span").last
    languages = set()
    for _ in range(23):
        languages.add(current.get_attribute("lang"))
        assert current.evaluate("el => el.offsetWidth <= el.parentElement.clientWidth")
        assert "?" not in current.inner_text()
        page.clock.fast_forward(2400)
    assert len(languages) == 23
    assert current.inner_text() == "TravelSathi"
    page.get_by_role("button", name="Pause name rotation").click()
    page.clock.fast_forward(3000)
    assert current.inner_text() == "TravelSathi"


def test_about_name_rotation_diagram_and_mobile_demo_links(ctx, site):
    page = ctx.new_page()
    page.set_viewport_size({"width": 320, "height": 680})
    page.emulate_media(reduced_motion="reduce")
    page.goto(site["url"] + "about.html")
    page.wait_for_selector(".row-score")
    assert page.inner_text(".wordmark") == "TravelSathi"
    assert page.get_by_role("button", name="Play name rotation").is_visible()
    assert page.locator(".uses svg").count() == 3
    assert page.locator(".pipeline li").count() == 5
    assert page.locator(".live-link").get_attribute("href") == "passenger.html?connect=1"
    page.locator(".picks button", has_text="Tamil").click()
    page.locator(".result a").first.wait_for()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click(".about-actions a[href='demo.html']")
    page.wait_for_selector(".try[href='passenger.html?connect=1']")
    assert page.locator(".try").is_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click(".try")
    page.wait_for_selector(".ts-provider[open]")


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
    assert welcome.locator(".role").count() == 3
    assert not any(w.bad or w.errors for w in ctx.watches), [(w.bad, w.errors) for w in ctx.watches]


def test_three_demo_phones_make_one_job(ctx, site):
    demo = ctx.open("demo.html")
    demo.wait_for_load_state("load")
    frames = {}
    for lang in ("ta", "te", "hi"):
        frames[lang] = next(f for f in demo.frames if f"lang={lang}" in f.url)
    for lang, f in frames.items():
        demo.locator(f'.roles [lang="{lang}"]').click()
        f.wait_for_selector("textarea")
        f.locator(".sample").first.click()
        f.click("#actions .btn")
        f.wait_for_selector("#actions .btn.left")
        f.locator("#actions .btn.left").first.click()
        f.wait_for_selector(".rule .opts")
    board = next(f for f in demo.frames if "desk.html" in f.url)
    demo.get_by_role("button", name="Desk", exact=True).click()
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
    before = call(p, "/api/jobs")["body"]["jobs"]
    assert call(p, "/api/demo/reset", {})["body"] == {"ok": True}
    assert [j["id"] for j in call(p, "/api/jobs")["body"]["jobs"]] == [j["id"] for j in before]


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
                        "by_unit", "repeat_problems", "reopened", "confirmation"}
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


def test_mobile_handoff_replay_and_manual_rights(ctx, site):
    page = ctx.open("")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.get_by_role("link", name="Passenger").click()
    page.wait_for_selector("textarea")
    page.locator(".lg", has_text="हिन्दी").click()
    page.wait_for_selector("#text")
    assert page.locator("html").get_attribute("lang") == "hi"
    assert "B3" in page.locator("#tripbar").inner_text()
    assert page.locator("#actions button").bounding_box()["y"] < page.locator("#screen").bounding_box()["y"] + page.locator("#screen").bounding_box()["height"]
    page.fill("#text", "This is an original message without a saved match")
    page.click("#actions .btn")
    page.wait_for_selector(".more .btn.left")
    assert text_of(site, "manual_note", "hi") in page.inner_text("#screen")
    assert call(page, "/api/jobs")["body"]["jobs"] == []
    page.locator(".more .btn.left").first.click()
    page.wait_for_selector(".jobview .evidence")
    assert len(call(page, "/api/jobs")["body"]["jobs"]) == 1
    page.locator("#tabs button").last.click()
    page.fill("#rq", "Not a precomputed question")
    page.click("#actions button")
    assert page.locator(".results .note").inner_text() == text_of(site, "manual_note", "hi")
    page.locator(".topics .topic").first.click()
    page.wait_for_selector(".results .rule .opts")
    assert not page.watch.errors


def test_picture_review_and_private_demo_reset(ctx):
    page = ctx.open("passenger.html")
    page.locator(".pic[data-card='rail-no-water']").click()
    assert call(page, "/api/jobs")["body"]["jobs"] == []
    page.locator("#actions .btn.left").click()
    page.wait_for_selector(".jobview")
    demo = ctx.open("demo.html")
    assert call(demo, "/api/jobs")["body"]["jobs"] == []
    call(demo, "/api/demo/reset", {})
    assert len(call(page, "/api/jobs")["body"]["jobs"]) == 1


def test_story_uses_its_own_job_when_new_report_arrives(ctx):
    demo = ctx.open("demo.html")
    demo.click("#play")
    demo.wait_for_function("document.querySelector('#step').textContent === '5 of 9'", timeout=60000)
    call(demo, "/api/reports", {"trip_id": TRIP, "unit": "A1", "lang": "en",
         "reporter_id": "elsewhere", "card_id": AC, "urgent": False, "text": ""})
    demo.wait_for_function("""() => !document.querySelector('#play').disabled &&
        (document.querySelector('#line').innerText.startsWith('Step failed') ||
         document.querySelector('#step').innerText === '9 of 9')""", timeout=130000)
    assert "Step failed" not in demo.inner_text("#line")
    jobs = call(demo, "/api/jobs")["body"]["jobs"]
    assert {j["unit"]: j["status"] for j in jobs} == {"B3": "closed", "A1": "open"}
    assert demo.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not any(w.errors for w in ctx.watches)


@pytest.mark.parametrize("width,height", [(320, 640), (390, 844), (768, 1024), (1440, 900)])
def test_responsive_journey_and_air_rights(ctx, site, width, height):
    page = ctx.open("index.html")
    page.set_viewport_size({"width": width, "height": height})
    page.evaluate("document.fonts.ready")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.get_by_role("button", name="Flight").click()
    page.get_by_role("link", name="Passenger").click()
    page.wait_for_selector("#text")
    assert "DA 214" in page.inner_text("#tripbar")
    for language in ["en", "hi", "ta", "te", "mr"]:
        page.locator(f'#lang [data-lang="{language}"]').click()
        page.wait_for_selector("#text")
        assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
           document.querySelector('main').scrollWidth <= document.querySelector('main').clientWidth""")
        submit = page.locator("#actions button").bounding_box()
        assert submit["y"] + submit["height"] <= page.locator("#tabs").bounding_box()["y"]
    page.locator("#tabs .tab").last.click()
    assert page.locator(".topic").count() == 7
    page.locator(".topic").first.click()
    page.wait_for_selector(".results .rule .opts")
    assert not page.watch.errors


def test_changing_trip_discards_confirmation_and_updates_deep_link(ctx):
    p = ctx.open(f"passenger.html?lang=en&trip={TRIP}&unit=B3")
    p.locator(".pic[data-card='rail-no-water']").click()
    p.wait_for_selector("#actions .btn.left")
    p.click("#tripbar")
    p.locator(".trips button").last.click()
    p.locator(".places button").first.click()
    p.wait_for_selector("#text")
    p.go_back()
    p.wait_for_selector("#text")
    assert "DA 214" in p.inner_text("#tripbar")
    assert p.locator("#actions .btn.left").count() == 0
    p.reload()
    p.wait_for_selector("#text")
    assert "Departure gate" in p.inner_text("#tripbar")
    assert call(p, "/api/jobs")["body"]["jobs"] == []


def test_crew_job_fits_on_small_handsets(ctx):
    p = ctx.open("crew.html?staff=S-ELE-1")
    p.wait_for_selector(".langs")
    call(p, "/api/reports", {"trip_id": TRIP, "unit": UNIT, "lang": "en",
         "reporter_id": "test-crew", "card_id": AC, "urgent": False, "text": ""})
    p.wait_for_selector(".job .timer")
    for width in (320, 390):
        p.set_viewport_size({"width": width, "height": 780})
        for language in ("en", "hi", "ta", "te", "mr"):
            p.locator(f'.lang[lang="{language}"]').click()
            p.wait_for_selector(".job .what")
            p.evaluate("document.fonts.ready")
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth"), (language, width)
            assert p.locator(".job .what").bounding_box()["width"] >= 192
    assert not p.watch.errors


def test_busy_coach_has_direct_path_to_a_new_issue(ctx):
    p = ctx.open("passenger.html?lang=ta")
    p.set_viewport_size({"width": 360, "height": 640})
    for i, card in enumerate([AC, "rail-no-water", "rail-dirty-toilet"]):
        call(p, "/api/reports", {"trip_id": TRIP, "unit": UNIT, "lang": "en",
             "reporter_id": f"other-{i}", "card_id": card, "urgent": False, "text": ""})
    p.reload()
    p.wait_for_selector(".near .jump")
    assert p.locator(".near .problem").count() == 3
    assert p.locator(".jump").bounding_box()["y"] < 320
    p.locator(".jump").click()
    assert p.locator("#text").evaluate("t => t === document.activeElement")
    button = p.locator("#actions button").bounding_box()
    assert button["y"] + button["height"] <= p.locator("#tabs").bounding_box()["y"]
    assert not p.watch.errors


def test_crew_shifts_keep_the_right_journey_and_language(ctx):
    p = ctx.open("crew.html")
    p.wait_for_selector(".who-btn")
    assert p.locator(".who-btn:visible").count() == 4
    assert "demo.html" in p.locator(".tour").get_attribute("href")
    for size in [320, 390, 768, 1280]:
        p.set_viewport_size({"width": size, "height": 800})
        for lang in ["en", "hi", "ta", "te", "mr"]:
            p.locator(f'.lang[lang="{lang}"]').click()
            p.evaluate("document.fonts.ready")
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth"), (size, lang)
    p.locator(".journeys button").nth(1).click()
    assert p.locator(".who-btn:visible").count() == 2
    assert p.locator("[data-staff='S-ELE-2']").is_visible()
    p.locator(".journeys button").last.click()
    p.locator("[data-staff='S-CAB-1']").click()
    url = p.locator("#empty .passenger").get_attribute("href")
    assert "passenger.html?trip=DA214-2026-12-17&lang=mr" in url
    assert not p.locator("#alerts").count()
    p.locator('.lang[lang="en"]').click()
    call(p, "/api/reports", {"trip_id": "DA214-2026-12-17", "unit": "On board", "lang": "en",
         "reporter_id": "traveller", "card_id": "air-cabin-hot", "urgent": False, "text": ""})
    p.click("#refresh")
    p.wait_for_selector(".job")
    assert p.inner_text(".job .coach") == "On board"
    assert not p.watch.errors and not p.watch.bad


def test_demo_crew_cannot_change_an_independent_shift(ctx):
    staff = ctx.open("crew.html?staff=S-ELE-1")
    staff.click("#change")
    staff.locator(".journeys button").nth(1).click()
    staff.click('[data-staff="S-TTE-2"]')
    staff.click('.lang[lang="ta"]')
    staff.click("#seg-all")
    demo = ctx.open("demo.html")
    demo.get_by_role("button", name="Crew", exact=True).click()
    crew = demo.frame_locator("iframe.crew")
    assert "Suresh Babu" in crew.locator(".who").inner_text()
    assert crew.locator("#seg-mine").get_attribute("aria-pressed") == "true"
    assert crew.locator("html").get_attribute("lang") == "en"
    crew.locator('.lang[lang="hi"]').click()
    staff.reload()
    staff.wait_for_selector(".who")
    assert "Anitha Raj" in staff.inner_text(".who")
    assert staff.locator("html").get_attribute("lang") == "ta"
    assert staff.locator("#seg-all").get_attribute("aria-pressed") == "true"
    assert not any(w.errors or w.bad for w in ctx.watches)


def test_mobile_demo_frame_keeps_actions_visible(ctx):
    demo = ctx.open("demo.html")
    for width in [320, 375, 390]:
        demo.set_viewport_size({"width": width, "height": 667})
        demo.evaluate("document.fonts.ready")
        demo.locator(".roles [lang='ta']").click()
        phone = demo.frame_locator(".stage iframe").first
        phone.locator("#text").wait_for()
        assert "Sample answers" in demo.inner_text(".mode") and demo.locator(".mode").is_visible()
        assert demo.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert demo.locator("h1").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
        assert phone.locator("#actions .btn").evaluate("""el => el.getBoundingClientRect().bottom <=
            el.ownerDocument.querySelector("#tabs").getBoundingClientRect().top + 1""")
        demo.get_by_role("button", name="Desk", exact=True).click()
        desk = demo.frame_locator("iframe.board")
        toggle = desk.locator(".filter-toggle")
        toggle.wait_for()
        assert desk.locator("#q").is_hidden()
        toggle.click()
        desk.locator("#q").wait_for()
        assert desk.locator("html").evaluate("el => el.scrollWidth <= el.clientWidth + 1"), width
        toggle.click()


def test_report_history_and_fare_editing(ctx):
    p = ctx.open("passenger.html")
    p.locator(".pic[data-card='rail-no-cooling']").click()
    p.locator("#actions .btn.left").click()
    p.wait_for_selector(".history")
    assert not p.locator(".times").is_visible()
    p.locator(".history summary").click()
    assert p.locator(".times").is_visible()
    p.locator(".rule .opts button", has_text="3A").click()
    p.locator(".fares summary").click()
    p.fill("#f-R-AC-ac_fare", "1850")
    p.fill("#f-R-AC-base_fare", "520")
    p.locator(".fares button").click()
    p.wait_for_selector(".amount")
    assert "1330" in p.inner_text(".amount")
    assert not p.locator(".fares form").is_visible()
    p.locator(".fares summary").click()
    assert p.input_value("#f-R-AC-ac_fare") == "1850"
    assert "1850" not in p.locator(".answers").text_content()
    assert not p.watch.errors


def test_flight_report_and_share_have_no_rail_certificate(ctx, site):
    p = ctx.open("passenger.html?trip=DA214-2026-12-17&lang=hi")
    p.evaluate("Object.defineProperty(navigator, 'share', {value: async o => window.record=o.text})")
    p.locator(".pic[data-card='air-delay']").click()
    p.locator("#actions .btn.left").click()
    p.wait_for_selector(".record")
    assert "Departure gate" not in p.inner_text("#tripbar")
    assert "टीटीई" not in p.inner_text("#screen")
    assert p.locator(".refunds .rule:visible").count() == 1
    p.locator(".record button").click()
    assert text_of(site, "report_log", "hi") in p.evaluate("window.record")
    p.locator(".alt-rule summary").first.click()
    assert p.locator(".refunds .rule:visible").count() == 2


def test_uncertain_replay_preserves_input_on_edit(ctx):
    p = ctx.open("passenger.html")
    message = "Which bus goes to the city market?"
    p.fill("#text", message)
    p.click("#actions .btn")
    p.click(".edit")
    assert p.input_value("#text") == message
    assert call(p, "/api/jobs")["body"]["jobs"] == []


def test_desk_search_empty_and_filter_navigation(ctx):
    p = ctx.open("desk.html?screen=queue&officer=S-TTE-1")
    p.click(".filter-toggle")
    p.select_option("#f-desk", "rail-water")
    p.fill("#q", "no cold air")
    p.press("#q", "Enter")
    p.wait_for_selector(".tools button:not([hidden]).quiet")
    assert p.inner_text("h1") == "0 matching jobs"
    assert "only some searches use Param 2" in p.inner_text("#screen .sub")
    p.click(".nv[data-screen=control]")
    assert "desk=rail-water" not in p.url
    assert not p.watch.errors


def test_desktop_helpline_and_small_tamil_ticket(ctx):
    p = ctx.open("passenger.html?lang=te")
    p.wait_for_selector("#text")
    for width in (900, 1280):
        p.set_viewport_size({"width": width, "height": 800})
        p.evaluate("document.fonts.ready")
        assert p.locator("#urgent .small").evaluate("el => el.clientHeight <= parseFloat(getComputedStyle(el).lineHeight) + 1")
        assert p.evaluate("document.querySelector('#lang').getBoundingClientRect().right <= document.querySelector('#urgent').getBoundingClientRect().left")
    p.set_viewport_size({"width": 320, "height": 640})
    p.locator('[data-lang="ta"]').click()
    p.wait_for_selector("#text")
    assert p.locator("#screen h1").count() == 1
    change = p.locator(".change-trip").bounding_box()
    assert change["y"] + change["height"] <= p.locator(".route").bounding_box()["y"]
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_unrelated_live_question_does_not_offer_a_zero_score_emergency(ctx):
    p = ctx.open("passenger.html")
    p.wait_for_selector("#text")
    p.evaluate("""() => {
      const original = window.fetch;
      window.fetch = (url, opts) => url === '/api/suggest'
        ? Promise.resolve(new Response(JSON.stringify({
          text: "cricket score", sure: false, ask_urgent: false,
          suggestions: [{card_id: "rail-medical", score: 0}, {card_id: "rail-late", score: 0}]
        }))) : original(url, opts);
    }""")
    p.fill("#text", "cricket score")
    p.click("#actions .btn")
    p.wait_for_selector(".note")
    assert not p.locator("#actions .pick").count()
    assert "Edit my report" in p.inner_text("#actions")
    assert call(p, "/api/jobs")["body"]["jobs"] == []


def test_demo_keeps_one_frame_and_explains_the_job_once(ctx, site):
    demo = ctx.open("demo.html")
    demo.set_viewport_size({"width": 1350, "height": 965})
    for lang in ("ta", "te", "hi"):
        text = "" if lang == "te" else text_of(site, "sample_" + AC, lang)
        result = call(demo, "/api/reports", {"trip_id": TRIP, "unit": UNIT, "lang": lang,
                      "reporter_id": "demo-" + lang, "card_id": AC, "text": text, "urgent": False})
        assert result["status"] == 200

    demo.reload()
    desk = demo.frame_locator("iframe.board")
    for width in [1270, 768, 375, 320]:   # from 1280 px the three roles sit side by side (tests/test_desk.py)
        demo.set_viewport_size({"width": width, "height": 965 if width > 768 else 740})
        boxes = []
        for button in demo.locator(".roles button").all():
            button.click()
            boxes.append(demo.locator("iframe.selected").bounding_box())
        assert len(boxes) == 5 and all(box == boxes[0] for box in boxes), boxes
        assert boxes[0]["width"] <= 430
        why = desk.locator(".why-btn")
        why.wait_for()
        assert why.bounding_box()["y"] < boxes[0]["y"] + boxes[0]["height"]
        why.click()
        panel = desk.locator(".why")
        panel.locator(".comparison").wait_for()
        assert panel.locator(".rep").count() == 3
        assert panel.locator(".rep blockquote").count() == 2
        assert panel.locator(".scores:visible").count() == 2
        assert desk.locator(".rw .txt").is_hidden()
        assert desk.locator("html").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        panel.locator("summary").click()
        assert panel.locator(".comparison .scores:visible").count() == 6
        assert desk.locator("html").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        why.click()
        assert panel.is_hidden() and desk.locator(".rw .txt").is_visible()
    assert not any(w.errors or w.bad for w in ctx.watches)


def test_masking_precedes_offline_storage_and_replay(ctx):
    page = ctx.open("passenger.html?lang=en&reporter=offline-mask")
    page.wait_for_selector("#text")
    raw = "Cafe\u0301 B३ · PNR Z7Y8X9 · booking ref aBcDef · PNR abcdef / ID २३४५ ६७८९ १२३४ / foo@example.org / +91 98765 43210"
    safe = "Café B3 · PNR [PNR] · booking ref [PNR] · PNR [PNR] / ID [ID] / [email] / [phone]"
    suggestion = call(page, "/api/suggest", {"trip_id": TRIP, "unit": UNIT, "text": raw})
    assert suggestion["body"]["text"] == safe
    page.evaluate("""() => {
      const fetch = window.fetch;
      window.fetch = (url, opts) => url === "/api/reports"
        ? Promise.reject(new TypeError("offline")) : fetch(url, opts);
    }""")
    page.fill("#text", raw)
    page.locator(".pic[data-card='rail-no-cooling']").click()
    assert page.inner_text(".quote") == safe
    page.click("#actions .btn.left")
    page.wait_for_function("() => JSON.parse(localStorage.getItem('ts:offline-mask:outbox') || '[]').length === 1")
    assert page.evaluate("JSON.parse(localStorage.getItem('ts:offline-mask:outbox'))[0].text") == safe
    page.reload()
    page.wait_for_function("() => localStorage.getItem('ts:offline-mask:outbox') === '[]'")
    assert call(page, "/api/jobs")["body"]["jobs"][0]["reports"][0]["text"] == safe


def test_privacy_matches_the_server_and_cleans_pending_legacy_text(ctx):
    from app.privacy import mask

    p = ctx.open("passenger.html?reporter=previous")
    p.wait_for_selector("#text")
    for text in ["PNR: 123-456-7890", "passport A1234567", "x+1@mail.test", "ticket ౧౨౩౪౫౬౭౮౯౦",
                 "Café ൨൦, B3", "১২৬২২ on platform ৩", "PNR A2BC34", "ID 1234-1234-1234",
                 "PNR status unknown", "PNR status 2458916302", "booking ref QWERTY", "PNR abcdef", "booking ref aBcDef", "my booking reference number failed"]:
        assert p.evaluate("t => window.TSPages.clean(t)", text) == mask(text)
    p.evaluate("""() => localStorage.setItem("ts:previous:outbox", JSON.stringify([{
        text: "booking ref ABC234", reporter_id: "previous", client_id: "prior",
        lang: "en", trip_id: "12622-2026-12-17", unit: "B3", card_id: "rail-no-cooling",
        urgent: false, at: Date.now()
    }]))""")
    p.reload()
    p.wait_for_function("() => localStorage.getItem('ts:previous:outbox') === '[]'")
    assert call(p, "/api/jobs")["body"]["jobs"][0]["reports"][0]["text"] == "booking ref [PNR]"


def test_landing_page_opens_each_role_on_the_chosen_trip(ctx):
    page = ctx.open("index.html")
    page.get_by_role("button", name="Flight").click()
    page.get_by_role("link", name="On-board crew").click()
    page.locator("[data-staff='S-CAB-1']").wait_for()
    assert not page.locator("[data-staff='S-TTE-1']").is_visible()
    page = ctx.open("index.html")
    page.get_by_role("button", name="Flight").click()
    page.get_by_role("link", name="Operations desk").click()
    page.locator(".trips [data-trip^='DA214'][aria-pressed=true]").wait_for(state="attached")


def test_flight_officers_and_crew_switch_survive_reload(ctx):
    flight = "DA214-2026-12-17"
    tomorrow = "12622-2026-12-18"
    p = ctx.open("desk.html?trip=" + flight)
    p.wait_for_selector("#who-dlg[open] .who-opt")
    assert set(p.locator(".who-opt").evaluate_all("xs => xs.map(x => x.dataset.staff)")) == {"S-CAB-1", "S-OPS-1"}
    p.click("[data-staff=S-OPS-1]")
    p.click("[data-menu]")
    assert p.locator("select[name=trip]").input_value() == flight
    assert p.locator("select[name=officer]").input_value() == "S-OPS-1"
    p.select_option("select[name=trip]", tomorrow)
    assert not p.locator("select[name=officer] option[value=S-OPS-1]").count()
    p.select_option("select[name=officer]", "S-TTE-2")
    p.click(".ts-save")
    p.wait_for_url("**/desk.html")
    p.reload()
    p.wait_for_selector(f'.trips [data-trip="{tomorrow}"][aria-pressed=true]')
    assert p.locator("#me-name").inner_text() == "Anitha Raj"
    p.click(f'.trips [data-trip="{flight}"]')
    p.click("#who-dlg [data-staff=S-OPS-1]")
    p.reload()
    p.wait_for_selector(f'.trips [data-trip="{flight}"][aria-pressed=true]')
    assert p.locator("#me-name").inner_text() == "Arjun Deshmukh"

    crew = ctx.open("crew.html?trip=" + flight)
    crew.click("[data-staff=S-CAB-1]")
    crew.click("#change")
    crew.locator(".journeys button").first.click()
    crew.click("[data-staff=S-ELE-1]")
    crew.reload()
    crew.wait_for_selector(".who .person")
    assert "Suresh Babu" in crew.inner_text(".who")
    assert "trip=" + TRIP in crew.url


def test_queue_language_filter_is_scoped_and_crew_claims_its_job(ctx, site):
    p = ctx.open("passenger.html")
    for lang, card in [("ta", AC), ("en", "rail-no-water")]:
        call(p, "/api/reports", {"trip_id": TRIP, "unit": UNIT, "reporter_id": lang, "lang": lang,
                                 "card_id": card, "urgent": False, "text": text_of(site, "sample_" + card, lang)})
    desk = ctx.open("desk.html?screen=queue&officer=S-TTE-1")
    desk.click("[data-bin=ta]")
    assert "words=ta" in desk.url and desk.locator(".rw").count() == 1
    desk.click(".nv[data-screen=analytics]")
    assert "words=" not in desk.url
    desk.click(".nv[data-screen=queue]")
    desk.wait_for_function("document.querySelectorAll('.rw').length === 2")
    crew = ctx.open("crew.html?staff=S-ELE-1")
    crew.get_by_role("button", name="Accept", exact=True).click()
    crew.wait_for_selector(".job[data-status=accepted]")
    job = next(j for j in call(p, "/api/jobs")["body"]["jobs"] if j["card_id"] == AC)
    assert job["assigned_to"] == "S-ELE-1"
    path = f"/api/jobs/{job['id']}/status"
    assert call(p, path, {"status": "accepted", "staff_id": "S-TTE-1"})["status"] == 409
    assert not any(w.errors for w in ctx.watches)


def test_nearby_cancellation_and_delay_are_separate_choices(ctx):
    p = ctx.open("passenger.html?lang=en")
    p.locator(".tab").nth(1).click()
    p.fill("#rq", "My train is late. I might cancel.")
    p.evaluate("""() => {
      const fetch = window.fetch;
      window.fetch = (url, opts) => String(url).endsWith('/api/rules/search')
        ? Promise.resolve(Response.json({ found: true, matches: [{rule_id:'R-LATE',score:.743}],
            passages: [{id:'P-LATECANCEL',score:.7246,alternative:true}] }))
        : fetch(url, opts);
    }""")
    p.click("#actions button")
    choices = p.locator(".results .topics .topic")
    choices.last.click()
    assert "March 2026" in p.inner_text(".official")
    assert "pib.gov.in" in p.locator(".official a").first.get_attribute("href")
    assert not p.locator(".rule").count()
    choices.first.click()
    p.wait_for_selector(".rule input")
    assert not p.locator(".official").count()
    assert not p.watch.errors


@pytest.mark.parametrize("width", [320, 768, 1280])
def test_benchmarks_compare_on_a_fixed_scale_and_show_counts(ctx, width, site):
    page = ctx.open("about.html")
    page.set_viewport_size({"width": width, "height": 800})
    page.locator('a[href="benchmarks.html"]').click()
    page.wait_for_selector("#rail summary")
    saved = json.loads((site["dir"] / "benchmarks.json").read_text(encoding="utf-8"))
    assert set(saved) == {"rail_posts", "rail_summary", "synthetic", "profile"}
    assert saved["rail_summary"]["n"] == 1414
    assert saved["profile"]["cross_script"]["total"]["first"] == 78
    assert f'{saved["rail_summary"]["first"]:,} of 1,414' in page.inner_text("#rail")
    for group, count in (("rail", 8), ("languages", 7), ("widths", 4)):
        page.locator(f'nav a[href="#{group}"]').click()
        section = page.locator(f"section#{group}")
        section.wait_for(state="visible")
        assert page.locator("section:visible").count() == 1
        assert section.locator("details").count() == count
        section.locator("summary").first.click()
        assert section.locator("details[open] p").first.is_visible()
        tracks = section.locator(".track").evaluate_all("els => els.map(e => e.clientWidth)")
        assert min(tracks) > 40 and max(tracks) - min(tracks) <= 1
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert "142/154" in section.inner_text()
    page.go_back()
    page.wait_for_selector("#languages:visible")
    assert "17/22" in page.inner_text("#languages")
    assert not page.watch.errors and not page.watch.bad


@pytest.mark.parametrize("lang", ["en", "hi", "ta", "te", "mr"])
def test_helplines_and_crew_choices_fit_on_small_phones(ctx, lang):
    p = ctx.open(f"passenger.html?lang={lang}")
    p.wait_for_selector("#text")
    p.click("#urgent")
    p.wait_for_selector("[data-danger=other]")
    p.evaluate("document.fonts.ready")
    assert p.locator(".ts-source").is_hidden()
    assert p.locator(".helplines a").evaluate_all("links => links.map(a => a.getAttribute('href'))") == [
        "tel:139", "tel:112"]
    assert p.locator("[data-danger]").count() == 3
    for width, height in [(320, 568), (320, 640), (320, 667), (375, 667), (390, 844)]:
        p.set_viewport_size({"width": width, "height": height})
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert p.locator(".helplines .number").evaluate_all("""els => els.every(e => {
            const range = document.createRange();
            range.selectNodeContents(e.lastChild);
            return range.getClientRects().length === 1 && e.scrollWidth <= e.clientWidth + 1;
        })""")
        last = p.locator("[data-danger=other]").bounding_box()
        assert last["y"] + last["height"] <= p.locator("#tabs").bounding_box()["y"], (lang, width, height)
    assert not call(p, "/api/jobs")["body"]["jobs"]
    p = ctx.open(f"passenger.html?trip=DA214-2026-12-17&lang={lang}")
    p.wait_for_selector("#text")
    p.click("#urgent")
    p.wait_for_selector("[data-danger=air-medical]")
    assert p.locator(".helplines a").count() == 1
    assert p.locator(".call").get_attribute("href") == "tel:112"
    assert not p.watch.errors


def test_crew_language_link_and_manual_change_survive_reload(ctx):
    crew = ctx.open("crew.html?staff=S-ELE-1&lang=ta")
    crew.wait_for_selector("html[lang=ta] .lang[lang=ta][aria-pressed=true]")
    crew.click(".lang[lang=te]")
    crew.reload()
    crew.wait_for_selector("html[lang=te] .lang[lang=te][aria-pressed=true]")


@pytest.mark.parametrize("lang", ["hi", "ta", "te", "mr"])
def test_menu_language_survives_save_and_navigation(ctx, lang):
    p = ctx.open("")
    p.set_default_timeout(5000)
    p.set_viewport_size({"width": 320, "height": 690})
    p.click('[data-mode="flight"]')
    p.click(".ts-menu")
    panel = p.locator(".ts-panel[open]")
    panel.locator("select[name=lang]").select_option(lang)
    assert panel.locator("select[name=trip]").input_value() == "DA214-2026-12-17"
    panel.locator("select[name=unit]").select_option("Arrival belt")
    with p.expect_navigation():
        panel.locator(".ts-save").click()
    p.wait_for_selector(f"html[lang={lang}] .ts-menu")
    assert "Travel help" not in p.inner_text("main h1")
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    p.click(".ts-menu")
    assert panel.locator("select[name=lang]").input_value() == lang
    assert panel.locator("select[name=unit]").input_value() == "Arrival belt"
    assert panel.locator(".ts-info").count() == 5
    info = panel.locator(".ts-info").first
    info.tap()
    assert panel.locator("[role=tooltip]:visible").count() == 1
    info.tap()
    assert panel.locator("[role=tooltip]:visible").count() == 0
    p.keyboard.press("Escape")
    p.click(".role.passenger")
    p.wait_for_selector(f"html[lang={lang}] #text")
    assert "unit=Arrival+belt" in p.url or "unit=Arrival%20belt" in p.url
    crew = ctx.open("crew.html")
    crew.wait_for_selector(f"html[lang={lang}] .lang[aria-pressed=true]")
    assert not any(w.errors or w.bad for w in ctx.watches)


def test_menu_help_keyboard_and_saved_language_on_english_page(ctx):
    p = ctx.open("about.html")
    p.set_default_timeout(5000)
    p.evaluate("localStorage.setItem('ts:lang', 'ta')")
    p.reload()
    p.click(".ts-menu")
    panel = p.locator(".ts-panel[open]")
    assert panel.locator("select[name=lang]").input_value() == "ta"
    panel.locator("select[name=lang]").focus()
    p.keyboard.press("Tab")
    panel.locator("#ts-setting-trip-tip").wait_for()
    p.keyboard.press("Escape")
    assert panel.is_visible() and panel.locator("[role=tooltip]:visible").count() == 0
    p.keyboard.press("Escape")
    assert not panel.is_visible()
