"""Browser tests for the crew phone at /rail/crew. Use the fake embedder, so they need no model."""

import json
import socket
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from app.config import load_settings
from app.content import load_content
from app.main import create_app
from app.store import Store
from tests.conftest import FakeEmbedder

pytestmark = [pytest.mark.timeout(240), pytest.mark.xdist_group("crew")]

TRIP, OTHER_TRIP = "12622-2026-12-17", "12622-2026-12-18"
ME = "S-ELE-1"  # electrical technician on the 17 Dec trip
INIT = """
window.__notes = []; window.__vib = 0;
const orig = ServiceWorkerRegistration.prototype.showNotification;
ServiceWorkerRegistration.prototype.showNotification = function (t, o) {
  window.__notes.push({title: t, body: o && o.body, tag: o && o.tag});
  try { return orig.call(this, t, o); } catch (e) { return Promise.resolve(); }
};
// Headless Chromium reports 'denied' even after the grant, so report it as granted.
Object.defineProperty(Notification, 'permission', {get: () => 'granted'});
navigator.vibrate = () => { window.__vib++; return true; };
"""


@pytest.fixture(scope="module")
def live_app():

    return create_app(load_settings(), FakeEmbedder(["cooling", "water"]), Store(":memory:", load_content()))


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
    for _ in range(100):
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
        except Exception:
            found = sorted(Path.home().glob("Library/Caches/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell"))
            found += sorted(Path.home().glob(".cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell"))
            if not found:
                raise
            b = p.chromium.launch(executable_path=str(found[-1]))
        yield b
        b.close()


def post(base, path, body):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST", headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req))


@pytest.fixture(autouse=True)
def fresh(live_app):
    live_app.state.store.reset()


def report(base, card, unit="B3", trip=TRIP, text="", rid="p1", lang="en", urgent=False):
    return post(base, "/api/reports", {"trip_id": trip, "unit": unit, "text": text, "lang": lang, "reporter_id": rid, "card_id": card, "urgent": urgent})


def open_crew(browser, base, pick=True):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    ctx.grant_permissions(["notifications"], origin=base)
    ctx.add_init_script(INIT)
    page = ctx.new_page()
    page.errors = []
    page.on("console", lambda m: m.type == "error" and page.errors.append(m.text))
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.goto(base + "/rail/crew")
    if pick:
        page.locator(f'[data-staff="{ME}"]').click()
    return page


def test_picker_then_only_my_trip_and_desk(browser, base):
    report(base, "rail-no-cooling", "B3", text="AC nahin chal raha", lang="hi")
    report(base, "rail-no-water", "B2")               # same trip, other desk
    report(base, "rail-no-cooling", "B1", trip=OTHER_TRIP)  # other trip
    page = open_crew(browser, base, pick=False)
    assert page.locator(".who-btn").count() == 8      # the 8 roster people who have a trip
    page.locator(f'[data-staff="{ME}"]').click()
    page.wait_for_selector(".job")
    assert page.locator(".job").count() == 1
    assert "B3" in page.locator(".job .coach").inner_text()
    assert "AC nahin chal raha" in page.locator(".job blockquote").inner_text()
    assert page.locator(".job .gist").inner_text() == "Issue in English: AC is not cooling"
    page.click("#seg-all")
    page.wait_for_selector(".job >> nth=1")
    assert page.locator(".job").count() == 2          # other desk shows, other trip never does
    page.reload()                                       # remembered: no picker
    page.wait_for_selector(".job")
    assert page.locator(".who-btn").count() == 0
    page.click("#change")
    assert page.locator(".who-btn").count() == 8
    assert page.errors == []


def test_accept_then_fixed(browser, base):
    jid = report(base, "rail-no-cooling")["job_id"]
    page = open_crew(browser, base)
    page.wait_for_selector(".job")
    page.get_by_role("button", name="Accept").click()
    page.wait_for_selector('.job[data-status="accepted"]')
    assert post(base, "/api/reports", {"trip_id": TRIP, "unit": "B3", "text": "", "lang": "en", "reporter_id": "p9", "card_id": "rail-no-cooling", "urgent": False})["job_id"] == jid
    page.get_by_role("button", name="Mark fixed").click()
    page.wait_for_selector('.job[data-status="fixed"]')
    jobs = json.load(urllib.request.urlopen(base + "/api/jobs"))["jobs"]
    assert jobs[0]["status"] == "fixed"
    assert page.errors == []


def test_new_report_alerts_within_one_poll(browser, base):
    report(base, "rail-no-cooling", "B3")
    page = open_crew(browser, base)
    page.wait_for_selector(".job")
    page.evaluate("navigator.serviceWorker.ready")
    assert page.locator("#banner").is_hidden()
    report(base, None, "B4", rid="p2", text="someone is hurt", urgent=True)
    page.wait_for_selector("#banner:not([hidden])", timeout=20000)
    assert "B4" in page.locator("#banner").inner_text()
    assert page.evaluate("window.__vib") >= 1
    page.wait_for_function("() => window.__notes.length >= 1", timeout=5000)
    assert "B4" in page.evaluate("window.__notes[0].body")
    assert page.locator('.job[data-job] >> nth=0').get_attribute("class").count("urgent") == 1   # worst first
    assert page.errors == []


def test_language_switch_and_no_errors(browser, base):
    report(base, "rail-no-cooling")
    page = open_crew(browser, base)
    page.wait_for_selector(".job")
    assert page.locator(".job .pill").first.inner_text() == "Accept"
    for code, word in (("hi", "स्वीकार करें"), ("ta", "ஏற்கிறேன்"), ("te", "అంగీకరించు")):
        page.click(f'.lang[lang="{code}"]')
        assert page.locator(".job .pill").first.inner_text() == word
        assert page.locator("#seg-all").inner_text() != "All desks"
    assert page.locator("html").get_attribute("lang") == "te"
    assert page.errors == []
    page.goto(page.url.split("?")[0] + "?lang=ta")                 # a link's language wins over the saved one
    page.wait_for_selector(".job")
    assert page.locator("html").get_attribute("lang") == "ta"
    assert page.locator(".job .pill").first.inner_text() == "ஏற்கிறேன்"


def test_direct_assignment_moves_between_crew_inboxes(browser, base):
    job = report(base, "rail-no-water")["job_id"]
    page = open_crew(browser, base)
    page.wait_for_selector("#empty .see-all")
    assert page.locator(".job").count() == 0
    post(base, f"/api/jobs/{job}/assign", {"staff_id": ME})
    page.click("#refresh")
    page.wait_for_selector(".job .owner")
    assert "Suresh Babu" in page.inner_text(".job .owner")
    post(base, f"/api/jobs/{job}/assign", {"staff_id": "S-TTE-1"})
    page.click("#refresh")
    page.wait_for_selector("#empty .see-all")
    page.click("#empty .see-all")
    assert "Ramesh Kumar" in page.inner_text(".job .owner")
    report(base, None, "B1", rid="medical", text="Someone needs help", urgent=True)
    page.click("#refresh")
    page.wait_for_selector(".job.urgent")
    assert "B1" in page.locator(".job .coach").first.inner_text()
    assert not page.errors


def test_failed_action_is_visible_and_can_be_retried(browser, base):
    report(base, "rail-no-cooling")
    page = open_crew(browser, base)
    page.route("**/status", lambda r: r.fulfill(status=503, body="{}"))
    page.wait_for_selector(".job")
    assert not page.locator(".job .ghost").is_visible()
    page.get_by_role("button", name="Accept").click()
    page.wait_for_selector(".job .error")
    assert "try again" in page.inner_text(".job .error")
    page.unroute("**/status")
    page.get_by_role("button", name="Accept").click()
    page.wait_for_selector('.job[data-status="accepted"]')
    assert not page.locator(".job .error").is_visible()
