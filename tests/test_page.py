"""Browser tests for the passenger app, staff board and demo page. Need the real model: run with --model."""

import gzip
import json
import socket
import threading
import time
import urllib.request
from pathlib import Path

import pytest

pytestmark = [pytest.mark.model, pytest.mark.timeout(600)]

STATIC = Path(__file__).parent.parent / "app" / "static"
LANGS = ("en", "hi", "ta", "te")
INIT = """
window.__cls = 0;
new PerformanceObserver((l) => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__cls += e.value; })
  .observe({type: 'layout-shift', buffered: true});
"""


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    import os
    import uvicorn

    os.environ["TRAVELSATHI_DB"] = ":memory:"
    from app.main import create_app

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning"))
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
def content(base):
    return json.load(urllib.request.urlopen(base + "/api/content"))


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
def fresh(base):
    urllib.request.urlopen(urllib.request.Request(base + "/api/demo/reset", data=b"{}", method="POST",
                                                  headers={"Content-Type": "application/json"}))


class Watch:
    """Collects console errors and requests to other origins for one page."""

    def __init__(self, page, base):
        self.errors, self.foreign = [], []
        page.on("console", lambda m: m.type == "error" and self.errors.append(m.text))
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("request", lambda r: not r.url.startswith(base) and not r.url.startswith("data:") and self.foreign.append(r.url))


def phone(browser, base, lang, width=390, height=844, query="", init=INIT):
    ctx = browser.new_context(viewport={"width": width, "height": height}, has_touch=True, is_mobile=True, device_scale_factor=2)
    ctx.add_init_script(init)
    page = ctx.new_page()
    page.watch = Watch(page, base)
    page.goto(f"{base}/?lang={lang}{query}")
    page.wait_for_selector("textarea")
    return page


def sample(page, content, card_id, lang):
    label = content["strings"]["sample_" + card_id][lang]
    page.locator(".sample", has=page.locator(".lbl")).filter(has_text=next(c["label"][lang] for c in content["cards"] if c["id"] == card_id)).click()
    assert page.input_value("textarea") == label


def choose(page, content, card_id, lang):
    """Tap the card's button, using Something else when it is not among the two suggestions."""
    label = next(c["label"][lang] for c in content["cards"] if c["id"] == card_id)
    page.wait_for_selector("#actions .btn, .more .btn")
    exact = page.get_by_role("button", name=label, exact=True)
    if exact.count() == 0:
        page.locator("#actions .btn").last.click()
        exact = page.get_by_role("button", name=label, exact=True)
    exact.click()


def test_three_phones_one_job(browser, base, content):
    pages = []
    for lang in ("ta", "te", "hi"):
        p = phone(browser, base, lang)
        sample(p, content, "rail-no-cooling", lang)
        p.click("#actions .btn")
        p.wait_for_selector("#actions .btn.left")
        p.locator("#actions .btn.left").first.click()
        p.wait_for_selector(".rule .opts")
        pages.append((p, lang))

    staff = browser.new_context(viewport={"width": 390, "height": 844}).new_page()
    staff.goto(base + "/staff")
    staff.get_by_text("3 passengers").wait_for()
    assert staff.locator(".job").count() == 1

    cert = None
    for p, lang in pages:
        if p is pages[-1][0]:  # the last passenger sees all three
            assert p.locator("#screen h1").inner_text() == content["strings"]["sent_joined"][lang].replace("{n}", "3")
        p.locator(".rule .opts .btn", has_text="3A").click()
        cert = p.wait_for_selector(".next")
        assert p.locator(".next").inner_text().count("GC/EFT") == 1
    for p, lang in pages:
        assert p.evaluate("window.__cls") < 0.05
        assert not p.watch.errors and not p.watch.foreign


def test_certificate_step_in_language(browser, base, content):
    import re

    for lang in ("ta", "hi"):
        p = phone(browser, base, lang)
        sample(p, content, "rail-no-cooling", lang)
        p.click("#actions .btn")
        p.locator("#actions .btn.left").first.click()
        p.locator(".rule .opts .btn", has_text="3A").click()
        p.wait_for_selector(".next")
        body = p.locator(".next").inner_text()
        assert re.search(r"GC/EFT", body)


def test_dirty_floor_separate_job_and_why(browser, base, content):
    p = phone(browser, base, "en")
    for card in ("rail-no-water", "rail-dirty-toilet"):
        p.goto(f"{base}/?lang=en")
        sample(p, content, card, "en")
        p.click("#actions .btn")
        choose(p, content, card, "en")
        p.wait_for_selector(".rule, .note")
    staff = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
    staff.goto(base + "/staff")
    staff.wait_for_selector(".job >> nth=1")
    assert staff.locator(".job").count() == 2
    row = staff.locator(".job", has_text="Toilet or coach is dirty")
    row.get_by_role("button", name="Why").click()
    staff.get_by_text("Plain similarity").wait_for()
    text = row.inner_text()
    assert "Kept separate" in text and "Plain similarity 0." in text


def test_urgent_job_on_top(browser, base, content):
    p = phone(browser, base, "en")
    sample(p, content, "rail-dirty-toilet", "en")
    p.click("#actions .btn")
    choose(p, content, "rail-dirty-toilet", "en")
    p.wait_for_selector(".note, .rule")
    p.click("#urgent")
    p.wait_for_selector(".urgent-block")
    staff = browser.new_context(viewport={"width": 390, "height": 844}).new_page()
    staff.set_default_timeout(90000)
    staff.goto(base + "/staff")
    staff.wait_for_selector(".job >> nth=1")
    assert "Urgent" in staff.locator(".job").first.inner_text()


def test_no_match_in_rights_tab(browser, base, content):
    p = phone(browser, base, "en")
    p.locator(".tab").nth(1).click()
    p.fill("#rq", "I lost my hotel key")
    p.locator("#actions .btn").click()
    p.get_by_text(content["strings"]["no_match"]["en"]).wait_for()


def test_rights_search_finds_rule(browser, base, content):
    p = phone(browser, base, "hi")
    p.locator(".tab").nth(1).click()
    p.fill("#rq", "refund when AC fails")
    p.locator("#actions .btn").click()
    p.wait_for_selector(".rule .src")


def test_back_button_and_double_tap(browser, base, content):
    p = phone(browser, base, "en")
    sample(p, content, "rail-no-cooling", "en")
    p.click("#actions .btn")
    p.wait_for_selector("#actions .btn.left")
    p.go_back()
    p.wait_for_selector("textarea")
    assert p.input_value("textarea")
    p.click("#actions .btn")
    p.wait_for_selector("#actions .btn.left")
    btn = p.locator("#actions .btn.left").first
    btn.dblclick()
    p.wait_for_selector(".rule .opts")
    got = json.load(urllib.request.urlopen(base + "/api/jobs"))["jobs"]
    assert len(got) == 1 and got[0]["people"] == 1 and len(got[0]["reports"]) == 1


def test_failed_send_keeps_text_and_retries(browser, base, content):
    p = phone(browser, base, "en")
    sample(p, content, "rail-no-cooling", "en")
    p.click("#actions .btn")
    p.wait_for_selector("#actions .btn.left")
    p.route("**/api/reports", lambda r: r.abort())
    p.locator("#actions .btn.left").first.click()
    p.get_by_text(content["strings"]["failed"]["en"]).wait_for()
    p.unroute("**/api/reports")
    p.get_by_role("button", name=content["strings"]["retry"]["en"]).click()
    p.wait_for_selector(".rule .opts")


@pytest.mark.parametrize("size", [(360, 640), (390, 844), (768, 1024), (1440, 900)])
@pytest.mark.parametrize("lang", LANGS)
def test_layout(browser, base, content, size, lang):
    width, height = size
    p = phone(browser, base, lang, width, height)

    def check(where):
        over = p.evaluate("document.documentElement.scrollWidth - innerWidth")
        assert over <= 0, f"{where}: horizontal scroll {over}"
        small = p.evaluate("""() => [...document.querySelectorAll('button, input, select, textarea')]
          .filter(e => e.offsetParent !== null).map(e => [e.tagName + ':' + (e.id || e.textContent.slice(0, 20)), e.getBoundingClientRect().height])
          .filter(([, h]) => h < 47.5)""")
        assert not small, f"{where}: {small}"
        fs = p.evaluate("""() => [...document.querySelectorAll('input, select, textarea')]
          .filter(e => e.offsetParent !== null).map(e => parseFloat(getComputedStyle(e).fontSize)).filter(f => f < 16)""")
        assert not fs

    check("report")
    if (width, height) == (360, 640):
        for sel in ("#urgent", "#actions .btn"):
            box = p.locator(sel).first.bounding_box()
            assert box and box["y"] >= 0 and box["y"] + box["height"] <= height
    sample(p, content, "rail-no-cooling", lang)
    p.click("#actions .btn")
    p.wait_for_selector("#actions .btn.left")
    check("choose")
    p.locator("#actions .btn.left").first.click()
    p.wait_for_selector(".rule .opts")
    check("question")
    p.locator(".rule .opts .btn").nth(1).click()
    p.wait_for_selector(".next")
    check("done")
    assert not p.watch.errors


def test_sizes_and_speed(browser, base, content):
    total = 0
    for name in ("index.html", "base.css", "passenger.css", "api.js", "passenger.js", "rule-card.js", "manifest.webmanifest", "icon.svg"):
        total += len(gzip.compress((STATIC / name).read_bytes()))
    assert total <= 60 * 1024, total
    for name in ("staff.html", "staff.css", "staff.js"):
        assert len(gzip.compress((STATIC / name).read_bytes())) < 20 * 1024

    delay = """
    const f = window.fetch;
    window.fetch = (u, o) => /suggest/.test(String(u)) ? new Promise(r => setTimeout(r, 2000)).then(() => f(u, o)) : f(u, o);
    window.__t = {};
    addEventListener('pointerdown', () => { window.__t.down = performance.now(); }, true);
    new MutationObserver(() => {
      if (window.__t.busy == null && document.querySelector('[aria-busy="true"]')) window.__t.busy = performance.now();
    }).observe(document, {subtree: true, attributes: true, attributeFilter: ['aria-busy']});
    """
    p = phone(browser, base, "en", init=INIT + delay)
    sample(p, content, "rail-no-cooling", "en")
    p.click("#actions .btn")
    p.wait_for_selector("[aria-busy='true']")
    t = p.evaluate("window.__t")
    assert t["busy"] - t["down"] < 100, t
    p.wait_for_selector("#actions .btn.left", timeout=10000)


def test_demo_page(browser, base, content):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base + "/demo")
    assert len(page.locator("iframe").all()) == 4
    for i, lang in enumerate(("ta", "te", "hi")):
        f = page.frame_locator("iframe").nth(i)
        f.locator(".sample").first.click()
        f.locator("#actions .btn").click()
        f.locator("#actions .btn.left").first.click()
        f.locator(".rule .opts").first.wait_for()
    page.frame_locator("iframe").nth(3).get_by_text("3 passengers").wait_for()
