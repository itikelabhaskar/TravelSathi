"""Browser tests for the passenger app, staff board and demo page. Need the real model: run with --model."""

import gzip
import json
import socket
import threading
import time
import urllib.request
from pathlib import Path

import pytest

# One xdist group: each worker would otherwise load the model weights at once and pass the 120 s timeout.
pytestmark = [pytest.mark.model, pytest.mark.timeout(600), pytest.mark.xdist_group("model")]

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
    page.wait_for_selector(".quote")  # only the choose and urgent-question screens have it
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
    p.get_by_text(content["strings"]["unsent"]["en"]).wait_for()   # a network failure keeps the report queued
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
    for name in ("index.html", "base.css", "passenger.css", "api.js", "outbox.js", "passenger.js", "rule-card.js", "manifest.webmanifest", "icon.svg"):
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


LATE = """
window.__late = {};
const f = window.fetch;
window.fetch = (u, o) => {
  const hit = new RegExp("%s").exec(String(u));
  if (!hit) return f(u, o);
  const reply = f(u, o).then((r) => new Promise((ok) => setTimeout(() => { window.__late[hit[0]] = true; ok(r); }, 2500)));
  window.__lp = window.__lp || {};
  window.__lp[hit[0]] = reply.then(() => true, () => true);
  return reply;
};
"""


def late(p, key):
    """Wait until the delayed reply for `key` has reached the page (the request itself went out at once)."""
    p.evaluate("(k) => window.__lp[k]", key)


def settle(p):
    p.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")


def stored_reports(base):
    return [r for j in json.load(urllib.request.urlopen(base + "/api/jobs"))["jobs"] for r in j["reports"]]


def test_late_suggest_reply_after_navigation_is_dropped(browser, base, content):
    p = phone(browser, base, "en", init=INIT + LATE % "suggest")
    p.locator(".tab").nth(1).click()
    p.wait_for_selector("#rq")
    p.go_back()
    p.wait_for_selector("#text")
    sample(p, content, "rail-no-cooling", "en")
    p.click("#actions .btn")
    p.go_forward()
    p.wait_for_selector("#rq")
    late(p, "suggest")
    settle(p)
    assert p.locator("#rq").count() == 1 and p.locator(".quote").count() == 0


def test_late_report_reply_after_tab_switch_keeps_screen_but_stores_report(browser, base, content):
    p = phone(browser, base, "en", init=INIT + LATE % "api/reports")
    sample(p, content, "rail-no-cooling", "en")
    p.click("#actions .btn")
    p.wait_for_selector(".quote")
    p.locator("#actions .btn.left").first.click()
    p.locator(".tab").nth(1).click()
    p.wait_for_selector("#rq")
    late(p, "api/reports")
    settle(p)
    assert p.locator("#rq").count() == 1 and p.locator(".rule").count() == 0
    assert len(stored_reports(base)) == 1


def test_urgent_helpline_shows_before_the_reply(browser, base, content):
    p = phone(browser, base, "en", init=INIT + LATE % "api/reports")
    p.click("#urgent")
    p.wait_for_selector(".urgent-block")
    assert not p.evaluate("window.__late['api/reports']")
    assert p.locator(".urgent-block").inner_text() == content["strings"]["urgent_rail"]["en"]
    assert content["strings"]["sent_first"]["en"] not in p.locator("#screen").inner_text()
    late(p, "api/reports")
    p.get_by_text(content["strings"]["sent_first"]["en"]).wait_for()
    assert p.locator(".urgent-block").count() == 1


def test_urgent_failure_keeps_helpline_one_retry_then_one_report(browser, base, content):
    p = phone(browser, base, "en")
    ids, fails = [], [0]

    def handler(route):
        ids.append(json.loads(route.request.post_data)["client_id"])
        if fails[0] < 2:
            fails[0] += 1
            route.abort()
        else:
            route.continue_()

    p.route("**/api/reports", handler)
    retry = p.get_by_role("button", name=content["strings"]["retry"]["en"])
    p.click("#urgent")
    retry.wait_for()
    assert p.locator(".urgent-block").is_visible() and retry.count() == 1
    retry.click()
    retry.wait_for()
    assert p.locator(".urgent-block").is_visible() and retry.count() == 1
    assert not stored_reports(base)
    retry.click()
    p.get_by_text(content["strings"]["sent_first"]["en"]).wait_for()
    assert p.locator(".urgent-block").is_visible()
    assert len(set(ids)) == 1 and len(ids) == 3
    assert len(stored_reports(base)) == 1


def test_no_placeholder_text_on_any_screen(browser, base, content):
    bad = ("null", "undefined", "[object", "NaN")
    p = phone(browser, base, "en")

    def clean(where):
        text = p.locator("body").inner_text()
        assert not [b for b in bad if b in text], f"{where}: {text[:200]!r}"

    clean("report")
    sample(p, content, "rail-no-cooling", "en")
    p.click("#actions .btn")
    p.wait_for_selector("#actions .btn.left")
    clean("choose")
    p.locator("#actions .btn.left").first.click()
    p.wait_for_selector(".rule .opts")
    clean("done with the first rule question")
    p.locator(".rule .opts .btn").nth(1).click()
    p.wait_for_selector(".next")
    clean("next step")
    p.locator(".tab").nth(1).click()
    p.fill("#rq", "refund when AC fails")
    p.locator("#actions .btn").click()
    p.wait_for_selector(".results .rule .opts")
    clean("refund question")
    p.locator(".results .rule .opts .btn").first.click()
    p.wait_for_selector(".results .rule .answers")
    clean("refund after one answer")


# ---- staff board language switch ----

WIDTHS = (360, 390, 768, 1440)
STAFF_TEXT = "import('/static/staff-text.js').then((m) => ({T: m.TEXT, D: m.DESKS}))"
SQUEEZE = """
() => {
  const bad = [], d = document.documentElement;
  if (d.scrollWidth > d.clientWidth) bad.push("page scrolls sideways " + d.scrollWidth + ">" + d.clientWidth);
  const box = (e) => e.getBoundingClientRect();
  for (const job of document.querySelectorAll(".job")) {
    const jb = box(job);
    const kids = [...job.children].filter((k) => !k.hidden && box(k).width > 0);
    for (const k of kids) {
      const b = box(k);
      if (b.left < jb.left - 1 || b.right > jb.right + 1) bad.push("outside the row: " + k.className);
      if (k.scrollWidth > k.clientWidth + 1) bad.push("clipped: " + k.className);
    }
    for (let i = 0; i < kids.length; i++) for (let j = i + 1; j < kids.length; j++) {
      const a = box(kids[i]), b = box(kids[j]);
      if (a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1)
        bad.push("overlap: " + kids[i].className + " / " + kids[j].className);
    }
  }
  for (const e of document.querySelectorAll("header *, .btns .btn, .scores > *")) {
    if (e.scrollWidth > e.clientWidth + 1 && e.clientWidth > 0) bad.push("clipped: " + e.className + " " + e.textContent.slice(0, 20));
  }
  return bad;
}
"""


def seed(base, content, urgent=False):
    """Three passengers in three languages report one problem, so the board shows one job with three people."""
    def post(text, lang, rid, card, urg=False, unit="B3"):
        body = {"text": text, "lang": lang, "reporter_id": rid, "card_id": card, "urgent": urg,
                "trip_id": "12622-2026-12-17", "unit": unit}
        urllib.request.urlopen(urllib.request.Request(base + "/api/reports", data=json.dumps(body).encode(), method="POST",
                                                      headers={"Content-Type": "application/json"}))
    for lang in ("ta", "te", "hi"):
        post(content["strings"]["sample_rail-no-cooling"][lang], lang, "seed-" + lang, "rail-no-cooling")
    if urgent:
        post(content["strings"]["sample_rail-dirty-toilet"]["en"], "en", "seed-en", "rail-dirty-toilet", True, "S4")


def staff_page(browser, base, width=1440, height=900, query="", init=None):
    ctx = browser.new_context(viewport={"width": width, "height": height})
    if init:
        ctx.add_init_script(init)
    page = ctx.new_page()
    page.watch = Watch(page, base)
    page.goto(f"{base}/staff{query}")
    page.wait_for_selector(".job")
    return page


def visible(page):
    return page.locator("body").inner_text()


@pytest.mark.parametrize("lang", ("hi", "ta", "te"))
def test_staff_switch_repaints_everything_at_once(browser, base, content, lang):
    seed(base, content)
    page = staff_page(browser, base)
    src = page.evaluate(STAFF_TEXT)
    T, D = src["T"], src["D"]
    card = next(c["label"] for c in content["cards"] if c["id"] == "rail-no-cooling")
    assert page.locator("html").get_attribute("lang") == "en"
    page.get_by_role("button", name="Why").click()
    page.wait_for_selector(".why blockquote")
    before = page.locator(".why blockquote").all_inner_texts()
    assert len(before) == 3
    page.locator("#lang").focus()
    page.select_option("#lang", lang)
    # no waiting for the next poll: the repaint is immediate
    assert page.locator("html").get_attribute("lang") == lang
    assert page.locator("h1").inner_text() == T["board"][lang]
    assert page.get_by_label(T["language"][lang]).count() == 1
    box = page.locator("#lang").bounding_box()
    assert box["height"] >= 47.5
    assert page.locator("#lang").evaluate("e => parseFloat(getComputedStyle(e).fontSize)") >= 16
    job = page.locator(".job")
    assert page.locator("#reset").inner_text() == T["reset"][lang]
    assert job.get_by_role("button", name=T["accept"][lang], exact=True).count() == 1
    assert job.get_by_role("button", name=T["fixed"][lang], exact=True).count() == 1
    assert job.get_by_role("button", name=T["why"][lang], exact=True).get_attribute("aria-expanded") == "true"
    assert job.locator(".issue").inner_text() == card[lang]
    assert job.locator(".desk").inner_text() == D["rail-electrical"][lang]
    assert job.locator(".people").inner_text() == T["people_many"][lang].replace("{n}", "3")
    assert T["next_stop"][lang].split("{stop}")[0] in job.locator(".stop").inner_text()
    panel = job.locator(".why").inner_text()
    assert T["original"][lang] in panel and T["original"]["en"] not in panel
    assert page.locator(".why blockquote").all_inner_texts() == before     # the passenger's words stay as written
    assert page.evaluate("document.activeElement.id") == "lang"
    assert page.locator(".why blockquote").nth(0).get_attribute("lang") in ("ta", "te", "hi")
    assert page.locator(".health").inner_text() != "Checking the model"
    for _ in range(2):                                                      # a poll must not undo it
        page.wait_for_timeout(2300)
    assert job.locator(".issue").inner_text() == card[lang]
    assert job.locator(".why blockquote").count() == 3
    page.select_option("#lang", "en")
    assert job.get_by_role("button", name="Accept", exact=True).count() == 1
    assert job.locator(".desk").inner_text() == content["desks"]["rail-electrical"]
    assert not page.watch.errors and not page.watch.foreign


def test_staff_language_choice_survives_reload_and_url_wins(browser, base, content):
    seed(base, content)
    page = staff_page(browser, base)
    page.select_option("#lang", "ta")
    page.reload()
    page.wait_for_selector(".job")
    assert page.locator("#lang").input_value() == "ta"
    assert page.locator("html").get_attribute("lang") == "ta"
    page.goto(base + "/staff?lang=te")
    page.wait_for_selector(".job")
    assert page.locator("#lang").input_value() == "te"
    page.goto(base + "/staff?lang=zz")                     # not a language: fall back to the saved choice
    page.wait_for_selector(".job")
    assert page.locator("#lang").input_value() == "ta"
    keys = page.evaluate("Object.keys(localStorage)")
    assert not [k for k in keys if k in ("ts:lang",)], keys   # the passenger page keeps its own choice


def test_staff_works_when_storage_is_blocked(browser, base, content):
    seed(base, content)
    block = "Object.defineProperty(window, 'localStorage', {get() { throw new Error('blocked'); }});"
    page = staff_page(browser, base, init=block)
    page.select_option("#lang", "hi")
    assert page.locator("h1").inner_text() == page.evaluate(STAFF_TEXT)["T"]["board"]["hi"]
    assert not page.watch.errors


def test_staff_original_text_stays_in_the_passenger_language(browser, base, content):
    seed(base, content)
    page = staff_page(browser, base, query="?lang=ta")
    page.get_by_role("button", name=page.evaluate(STAFF_TEXT)["T"]["why"]["ta"], exact=True).click()
    page.wait_for_selector(".why blockquote")
    texts = page.locator(".why blockquote").all_inner_texts()
    want = {content["strings"]["sample_rail-no-cooling"][l] for l in ("ta", "te", "hi")}
    assert set(texts) == want
    assert {e.get_attribute("lang") for e in page.locator(".why blockquote").all()} == {"ta", "te", "hi"}


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("width", WIDTHS)
def test_staff_layout_in_every_language_and_width(browser, base, content, lang, width):
    seed(base, content, urgent=True)
    page = staff_page(browser, base, width=width, query=f"?lang={lang}")
    page.wait_for_selector(".job >> nth=1")
    for b in page.locator(".job .btns .btn:nth-child(3)").all():
        b.click()
    page.wait_for_selector(".why blockquote")
    page.wait_for_selector(".why progress")
    assert page.evaluate(SQUEEZE) == []
    if width == 1440:
        w = page.locator(".scores progress").first.bounding_box()["width"]
        assert w >= 200, w
    text = visible(page)
    assert not [b for b in ("{", "}", "null", "undefined", "NaN") if b in text], text[:300]


def test_staff_in_demo_frame_keeps_english_and_fits_in_every_language(browser, base, content):
    seed(base, content)
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base + "/demo")
    frame = page.frame_locator("iframe").nth(3)
    frame.get_by_text("3 passengers").wait_for()
    assert frame.locator("html").get_attribute("lang") == "en"
    assert frame.locator("#lang").input_value() == "en"
    inner = page.frames[-1]
    for lang in ("hi", "ta", "te"):
        frame.locator("#lang").select_option(lang)
        frame.locator(".job .btns .btn:nth-child(3)").click()
        frame.locator(".why blockquote").first.wait_for()
        assert inner.evaluate(SQUEEZE) == [], lang
        frame.locator(".job .btns .btn:nth-child(3)").click()


def test_staff_late_why_reply_does_not_paint_the_old_language(browser, base, content):
    seed(base, content)
    slow = """
    const f = window.fetch;
    window.fetch = (u, o) => /\\/why/.test(String(u)) ? new Promise((r) => setTimeout(r, 1500)).then(() => f(u, o)) : f(u, o);
    """
    page = staff_page(browser, base, init=slow)
    T = page.evaluate(STAFF_TEXT)["T"]
    page.get_by_role("button", name="Why", exact=True).click()
    page.select_option("#lang", "ta")                    # the reply is still on its way
    page.wait_for_selector(".why blockquote", timeout=8000)
    panel = page.locator(".why").inner_text()
    assert T["original"]["ta"] in panel and "Original report" not in panel
