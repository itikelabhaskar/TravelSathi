"""Browser tests for the railway desk (/rail, /rail/queue, /rail/analytics) and the landing page (/welcome).

They run against a live server with the keyword fake embedder and a clock the tests can move forward, so no model is needed.
"""

import json
import socket
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from tests.conftest import FakeEmbedder

pytestmark = [pytest.mark.timeout(180), pytest.mark.xdist_group("desk")]

TRIP, TRIP2 = "12622-2026-12-17", "12622-2026-12-18"
COOL, WATER = "rail-no-cooling", "rail-no-water"
OFFICER = "S-TTE-1"
SIGNED_IN = f"try {{ localStorage.setItem('ts-desk:officer', '{OFFICER}'); }} catch (e) {{}}"


class Clock:
    """Real time plus an offset the tests can push forward to make jobs overdue."""

    def __init__(self):
        self.offset = timedelta()

    def __call__(self):
        return datetime.now(timezone.utc) + self.offset


@pytest.fixture(scope="module")
def clock():
    return Clock()


@pytest.fixture(scope="module")
def live_app(clock):

    from app.config import load_settings
    from app.content import load_content
    from app.main import create_app
    from app.store import Store

    return create_app(load_settings(), FakeEmbedder(["cooling", "water", "toilet"]), Store(":memory:", load_content(), clock))


@pytest.fixture(scope="module")
def base(live_app):
    import uvicorn

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(live_app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(300):
        try:
            urllib.request.urlopen(url + "/api/health", timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    yield url
    server.should_exit = True
    thread.join(10)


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


@pytest.fixture(autouse=True)
def fresh(live_app, clock):
    clock.offset = timedelta()
    live_app.state.store.reset()


def call(base, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method="GET" if body is None else "POST",
                                 headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req))


def report(base, unit="B3", card=COOL, text="", rid="p1", trip=TRIP, lang="en", urgent=False):
    body = {"trip_id": trip, "unit": unit, "text": text, "lang": lang, "reporter_id": rid, "card_id": card, "urgent": urgent}
    return call(base, "/api/reports", body)["job_id"]


def job(base, job_id):
    return next(j for j in call(base, "/api/jobs")["jobs"] if j["id"] == job_id)


class Watch:
    """Console errors and requests to other origins for one page."""

    def __init__(self, page, base):
        self.errors, self.foreign = [], []
        page.on("console", lambda m: m.type == "error" and self.errors.append(m.text))
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("request", lambda r: not r.url.startswith(base) and not r.url.startswith("data:") and self.foreign.append(r.url))


def open_desk(browser, base, path="/rail", signed_in=True, width=1440, height=900):
    ctx = browser.new_context(viewport={"width": width, "height": height})
    if signed_in:
        ctx.add_init_script(SIGNED_IN)
    page = ctx.new_page()
    page.watch = Watch(page, base)
    page.goto(base + path)
    page.wait_for_function("() => { const h = document.querySelector('#screen h1'); return h && !h.textContent.startsWith('Loading'); }")
    return page


def test_pages_load_without_errors_and_officer_is_chosen(browser, base):
    report(base)
    page = open_desk(browser, base, "/rail", signed_in=False)
    dlg = page.locator("#who-dlg")
    assert dlg.is_visible()
    page.keyboard.press("Escape")            # cannot be dismissed without a name
    assert dlg.is_visible()
    dlg.locator(f"[data-staff={OFFICER}]").click()
    assert not dlg.is_visible()
    assert page.locator("#me-name").inner_text() == "Ramesh Kumar"
    assert page.locator("#me-div").inner_text() == "Southern Railway, Chennai division"
    page.reload()
    page.wait_for_selector("#screen h1")
    assert not page.locator("#who-dlg").is_visible()   # remembered
    for path in ("/rail/queue", "/rail/analytics"):
        page.goto(base + path)
        page.wait_for_function("() => !document.querySelector('#screen h1').textContent.startsWith('Loading')")
    welcome = page.context.new_page()
    welcome.watch = Watch(welcome, base)
    welcome.goto(base + "/welcome")
    assert " ".join(welcome.locator("h1").inner_text().split()) == "Travel help in your language"
    hrefs = "els => els.map(e => e.getAttribute('href').split('&')[0])"
    for mode, trip in (("Flight", "DA214-2026-12-17"), ("Train", "12622-2026-12-17")):
        welcome.get_by_role("button", name=mode).click()
        assert welcome.locator(".role").evaluate_all(hrefs) == [f"{p}?trip={trip}" for p in ("/", "/rail/crew", "/rail")]
    assert welcome.locator("a[href='/demo']").count() == 1 and welcome.locator("a[href='/about']").count() == 1
    welcome.goto(base + "/about")
    welcome.goto(base + "/welcome#param")          # links shared before the details moved
    welcome.wait_for_url("**/about#param")
    welcome.wait_for_function("() => document.querySelector('.byline').textContent.match(/Param 2 on this server|Param 2 online/)")
    welcome.wait_for_selector(".row-score")
    for p in (page, welcome):
        assert p.watch.errors == [] and p.watch.foreign == []


def test_menu_reaches_every_view_and_saves_settings(browser, base):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
    page = ctx.new_page()
    page.watch = Watch(page, base)
    for path in ("/welcome", "/about", "/?lang=ta&trip=12622-2026-12-17&unit=B3", "/rail/crew", "/rail?officer=S-TTE-1", "/demo"):
        page.goto(base + path)
        page.click("[data-menu]")
        page.wait_for_selector(".ts-panel form")
        links = page.locator(".ts-panel nav a").evaluate_all("els => els.map(e => e.getAttribute('href'))")
        assert links == ["/welcome", "/about", "/", "/rail/crew", "/rail", "/demo"]
        assert page.locator(".ts-panel nav a[aria-current=page]").count() == 1
        page.keyboard.press("Escape")
        assert page.locator(".ts-panel[open]").count() == 0
    page.goto(base + "/?lang=ta&trip=12622-2026-12-17&unit=B3")
    page.click("[data-menu]")
    page.wait_for_selector(".ts-panel form")
    assert page.locator(".ts-panel select[name=lang]").input_value() == "ta"
    page.select_option(".ts-panel select[name=lang]", "te")
    page.select_option(".ts-panel select[name=unit]", "A1")
    page.select_option(".ts-panel select[name=crew]", "S-ELE-1")
    page.click(".ts-save")
    page.wait_for_function("() => document.documentElement.lang === 'te' && document.getElementById('tripbar').textContent.includes('A1')")
    page.goto(base + "/rail/crew")
    page.wait_for_function("() => document.documentElement.lang === 'te' && document.body.textContent.includes('Suresh Babu')")
    assert page.watch.errors == [] and page.watch.foreign == []
    ctx.close()


def test_control_shows_route_counts_and_overdue(browser, base, clock):
    jid = report(base, unit="B3")
    report(base, unit="B3", rid="p2")         # Me too: same job, two passengers
    page = open_desk(browser, base, "/rail")
    assert page.locator("#screen h1").inner_text().startswith("1 job needs you now")
    svg = page.locator(".route-svg")
    assert svg.locator("text", has_text="Bhopal").count() == 1 and svg.locator("text", has_text="12622 Tamil Nadu Express").count() == 1
    assert "B3 1 open" in svg.text_content()
    b3 = page.locator(".coach[data-unit=B3]")
    assert b3.locator(".n").inner_text() == "1" and "open" in b3.inner_text()
    assert page.locator(".coach[data-unit=A1] .n").inner_text() == "0"
    row = page.locator(f".rw[data-job='{jid}']")
    assert "2 passengers" in row.inner_text() and "On track" in row.inner_text()
    clock.offset = timedelta(minutes=31)      # AC is due in 30 minutes
    page.reload()
    page.wait_for_selector(".coach[data-unit=B3] .st.bad")
    assert "1 late" in page.locator(".coach[data-unit=B3]").inner_text()
    row = page.locator(f".rw[data-job='{jid}']")
    assert "late" in row.get_attribute("class") and "Overdue" in row.inner_text()
    assert page.watch.errors == []


def test_assign_and_escalate_from_the_control_room(browser, base):
    jid = report(base, unit="B3")
    page = open_desk(browser, base, "/rail")
    row = page.locator(f".rw[data-job='{jid}']")
    row.locator("[data-act=assign]").click()
    dlg = page.locator("#assign-dlg")
    assert dlg.is_visible()
    assert dlg.locator("[data-staff=ST-BZA]").count() == 1 and dlg.locator("[data-staff=ST-NGP]").count() == 1
    assert "Suggested" in dlg.locator("[data-staff=S-ELE-1]").inner_text()   # the AC technician on this train
    dlg.locator("[data-staff=S-ELE-1]").click()
    page.wait_for_function(f"() => document.querySelector(\".rw[data-job='{jid}']\").textContent.includes('with Suresh Babu')")
    assert job(base, jid)["assigned_to"] == "S-ELE-1"
    row.locator("[data-act=escalate]").click()
    page.wait_for_function(f"() => document.querySelector(\".rw[data-job='{jid}']\").textContent.includes('Escalated')")
    assert job(base, jid)["escalated"] == 1
    assert row.locator("[data-act=escalate]").count() == 0
    row.locator("[data-act=assign]").click()  # reassign to the next station's team
    page.locator("#assign-dlg [data-staff=ST-NGP]").click()
    page.wait_for_function(f"() => document.querySelector(\".rw[data-job='{jid}']\").textContent.includes('Nagpur station')")
    assert job(base, jid)["assigned_to"] == "ST-NGP"
    assert page.watch.errors == []


def test_queue_filters_search_actions_and_why(browser, base, clock):
    cool = report(base, unit="B3", text="cooling is dead", lang="en")
    water = report(base, unit="S1", card=WATER, text="पानी नहीं water", lang="hi", rid="p2")
    other = report(base, unit="A1", trip=TRIP2, rid="p3")
    page = open_desk(browser, base, "/rail/queue")
    rows = page.locator(".rows.queue > .rw")
    assert rows.count() == 3 and page.locator("#screen h1").inner_text() == "3 open jobs"
    page.select_option("[data-filter=train]", TRIP2)
    page.wait_for_function("() => document.querySelectorAll('.rows.queue > .rw').length === 1")
    assert rows.first.get_attribute("data-job") == str(other)
    assert "train=" in page.url
    page.select_option("[data-filter=train]", "")
    page.select_option("[data-filter=desk]", "rail-water")
    page.wait_for_function("() => document.querySelectorAll('.rows.queue > .rw').length === 1")
    assert rows.first.get_attribute("data-job") == str(water)
    page.select_option("[data-filter=desk]", "")
    page.click("[data-filter=overdue]")
    page.wait_for_selector(".empty:not([hidden])")
    assert rows.count() == 0
    page.click("[data-filter=overdue]")
    page.wait_for_function("() => document.querySelectorAll('.rows.queue > .rw').length === 3")

    page.fill("#q", "water")
    page.press("#q", "Enter")
    page.wait_for_selector(".rw .hit")
    assert rows.first.get_attribute("data-job") == str(water)
    assert "found for \"water\"" in page.locator(".note").inner_text()
    page.get_by_role("button", name="Clear search").click()
    page.wait_for_function("() => !document.querySelector('.rw .hit')")

    # The passenger's chosen label, in English, sits below the original Hindi.
    wrow = page.locator(f".rw[data-job='{water}']")
    assert wrow.locator(".orig[lang=hi]").inner_text() == "पानी नहीं water"
    wrow.locator(".gist").wait_for()
    assert wrow.locator(".gist").inner_text() == "Passenger chose: No water in tap or toilet"
    wrow.locator("[data-act=why]").click()
    wrow.locator(".why blockquote").first.wait_for()
    assert wrow.locator("[data-act=why]").get_attribute("aria-expanded") == "true"

    # One primary action per state: Assign, then Accept, then Mark fixed.
    crow = page.locator(f".rw[data-job='{cool}']")
    assert crow.locator(".acts .pill-btn:not(.red)").inner_text() == "Assign"
    call(base, f"/api/jobs/{cool}/assign", {"staff_id": "S-ELE-1"})
    page.reload()
    crow = page.locator(f".rw[data-job='{cool}']")
    crow.locator("[data-act=accept]").click()
    crow.locator("[data-act=fixed]").wait_for()
    assert job(base, cool)["status"] == "accepted"
    crow.locator("[data-act=fixed]").click()
    page.wait_for_function(f"() => document.querySelector(\".rw[data-job='{cool}']\").dataset.status === 'fixed'")
    assert job(base, cool)["status"] == "fixed"
    assert page.watch.errors == []


def test_analytics_numbers_match_the_api(browser, base, clock):
    a = report(base, unit="B3", rid="p1")
    report(base, unit="B3", rid="p2")
    report(base, unit="S1", card=WATER, rid="p3")
    report(base, unit="A1", trip=TRIP2, rid="p4")
    clock.offset = timedelta(minutes=5)
    call(base, f"/api/jobs/{a}/status", {"status": "accepted"})
    clock.offset = timedelta(minutes=12)
    call(base, f"/api/jobs/{a}/status", {"status": "fixed"})
    call(base, f"/api/jobs/{a}/confirm", {"reporter_id": "p1", "fixed": True})
    an = call(base, "/api/analytics")
    page = open_desk(browser, base, "/rail/analytics")

    def shown(key):
        return page.locator(f"[data-stat={key}]").inner_text()

    def mins(v):
        return "-" if v is None else (f"{round(v, 1):g}" if v < 10 else str(int(v + 0.5)))

    assert shown("reports") == str(an["reports"]) == "4"
    assert shown("jobs") == str(an["jobs"]) == "3"
    assert shown("merged") == str(an["merged_duplicates"]) == "1"
    assert shown("accept") == mins(an["median_accept_min"])
    assert shown("fix") == mins(an["median_fix_min"])
    assert shown("confirm") == str(round(an["confirmation"]["rate"] * 100))
    assert shown("repeat") == str(an["repeat_problems"])
    assert shown("answers") == str(an["confirmation"]["answers"])
    assert page.locator(".bar").count() == len(an["top_cards"])
    top = an["top_cards"][0]
    assert f"{round(top['share'] * 100)}%" in page.locator(f".bar[data-card={top['card_id']}]").inner_text()
    assert page.locator("table.units tr[data-unit]").count() == len(an["by_unit"])
    assert page.locator("#screen h1").inner_text() == "4 reports became 3 jobs"
    assert page.watch.errors == []


def test_nav_uses_push_state_and_reload_keeps_the_screen(browser, base):
    report(base)
    page = open_desk(browser, base, "/rail")
    page.evaluate("window.__same = 1")
    page.click(".nv[data-screen=queue]")
    page.wait_for_function("() => document.querySelector('#screen').dataset.screen === 'queue'")
    assert page.url.endswith("/rail/queue") and page.evaluate("window.__same") == 1
    assert page.locator(".nv.on").get_attribute("data-screen") == "queue"
    page.click(".nv[data-screen=analytics]")
    page.wait_for_function("() => document.querySelector('#screen').dataset.screen === 'analytics'")
    assert page.url.endswith("/rail/analytics")
    page.go_back()
    page.wait_for_function("() => document.querySelector('#screen').dataset.screen === 'queue'")
    assert page.evaluate("window.__same") == 1
    page.reload()
    page.wait_for_function("() => document.querySelector('#screen h1') && document.querySelector('#screen').dataset.screen === 'queue'")
    assert page.locator(".nv[aria-current=page]").get_attribute("data-screen") == "queue"
    assert page.locator("#screen h1").inner_text() == "1 open job"
    assert page.watch.errors == []


def test_new_urgent_job_flashes_on_the_next_refresh(browser, base):
    report(base)
    page = open_desk(browser, base, "/rail/queue")
    assert page.locator(".rw.flash").count() == 0
    urgent = report(base, unit="A1", card=None, text="a man fainted near the door", rid="p9", urgent=True)
    page.wait_for_selector(f".rw.flash[data-job='{urgent}']", timeout=15000)
    row = page.locator(f".rw[data-job='{urgent}']")
    assert row.locator(".dot.beat").count() == 1 and "Urgent" in row.inner_text()
    assert page.locator(".rows.queue > .rw").first.get_attribute("data-job") == str(urgent)
    assert page.watch.errors == []


def test_language_bins_follow_the_letters_not_the_app_language(browser, base):
    tamil = "\u0b8f\u0b9a\u0bbf \u0bb5\u0bc7\u0bb2\u0bc8 \u0b9a\u0bc6\u0baf\u0bcd\u0baf\u0bb5\u0bbf\u0bb2\u0bcd\u0bb2\u0bc8"
    report(base, text="AC not cooling", rid="p1")
    both = report(base, text=tamil, rid="p2")                     # the app was in English; same job
    report(base, unit="B4", text=tamil, rid="p3")
    page = open_desk(browser, base, "/rail/queue")
    page.wait_for_selector(".bin")
    assert [" ".join(t.split()) for t in page.locator(".bin").all_inner_texts()] == ["All languages 2", "Tamil 2", "English 1"]
    page.click("[data-bin=en]")
    page.wait_for_function("() => document.querySelectorAll('.queue > .rw').length === 1")
    assert "words=en" in page.url
    assert job(base, both)["people"] == 2
    tags = page.locator(".queue .said .lang-tag").all_inner_texts()
    assert tags == ["English", "Tamil"]
    page.click("[data-bin=all]")
    page.wait_for_function("() => document.querySelectorAll('.queue > .rw').length === 2")


def test_demo_shows_passenger_crew_and_desk_side_by_side(browser, base):
    page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
    page.goto(base + "/demo")
    page.wait_for_selector("iframe.rider")
    page.wait_for_timeout(400)
    seen = """() => [...document.querySelectorAll('.stage iframe')].filter(f => getComputedStyle(f).opacity === '1')
      .map(f => { const r = f.getBoundingClientRect(); return [f.title, r.left, r.right, r.bottom <= innerHeight]; })"""
    views = page.evaluate(seen)
    assert [v[0] for v in views] == ["Passenger phone in Tamil", "Crew phone", "Operations desk"]
    assert views[0][2] < views[1][1] and views[1][2] < views[2][1] and all(v[3] for v in views)
    page.get_by_role("button", name="\u0939\u093f\u0928\u094d\u0926\u0940").click()
    page.wait_for_timeout(400)
    assert [v[0] for v in page.evaluate(seen)] == ["Passenger phone in Hindi", "Crew phone", "Operations desk"]
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(400)
    assert [v[0] for v in page.evaluate(seen)] == ["Passenger phone in Hindi"]
