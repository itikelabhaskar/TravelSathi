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
LANGS = ("en", "hi", "ta", "te", "mr")
INIT = """
window.__cls = 0;
new PerformanceObserver((l) => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__cls += e.value; })
  .observe({type: 'layout-shift', buffered: true});
"""


@pytest.fixture(scope="module")
def live_app():
    from app.content import load_content
    from app.main import create_app
    from app.store import Store

    return create_app(store=Store(":memory:", load_content()))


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
def fresh(base, live_app):
    live_app.state.store.reset()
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
    staff.goto(base + "/rail/queue?officer=S-TTE-1")
    staff.get_by_text("3 passengers").wait_for()
    assert staff.locator(".rows.queue > .rw").count() == 1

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
        p.wait_for_selector(".jobview")
    staff = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
    staff.goto(base + "/rail/queue?officer=S-TTE-1")
    staff.wait_for_selector(".rows.queue > .rw >> nth=1")
    assert staff.locator(".rows.queue > .rw").count() == 2
    row = staff.locator(".rows.queue > .rw", has_text="Toilet or coach is dirty")
    row.locator("[data-act=why]").click()
    staff.get_by_text("Plain similarity").wait_for()
    text = row.inner_text()
    assert "Kept separate" in text and "Plain similarity 0." in text


def test_urgent_job_on_top(browser, base, content):
    p = phone(browser, base, "en")
    sample(p, content, "rail-dirty-toilet", "en")
    p.click("#actions .btn")
    choose(p, content, "rail-dirty-toilet", "en")
    p.wait_for_selector(".jobview")
    p.click("#urgent")
    p.click("[data-danger=other]")
    p.wait_for_selector(".urgent-block")
    staff = browser.new_context(viewport={"width": 390, "height": 844}).new_page()
    staff.set_default_timeout(90000)
    staff.goto(base + "/rail/queue?officer=S-TTE-1")
    staff.wait_for_selector(".rows.queue > .rw >> nth=1")
    assert "Urgent" in staff.locator(".rows.queue > .rw").first.inner_text()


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
        for sel in ("#urgent", ".pic"):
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
    import re

    listed = re.search(r"const SHELL = \[(.*?)\]", (STATIC / "sw.js").read_text(), re.S).group(1)
    files = ["index.html" if x == "/" else x.removeprefix("/static/").removeprefix("/")
             for x in re.findall(r'"([^"]+)"', listed) if x != "/api/content"]
    shell = [f for f in files if not f.startswith("fonts/")]
    used = set(re.findall(r'(?:href|src)="/static/([^"]+)"', (STATIC / "index.html").read_text()))
    for f in [f for f in shell if f.endswith(".js")]:
        used |= set(re.findall(r'from "\./([^"]+)"', (STATIC / f).read_text()))
    assert used <= set(files), used - set(files)                          # nothing the page needs is missing offline
    assert len([f for f in files if f.startswith("fonts/")]) == 4
    total = sum(len(gzip.compress((STATIC / name).read_bytes())) for name in shell)
    assert total <= 60 * 1024, total
    staff = [f.name for f in STATIC.glob("staff*")] + ["train.js", "search.js"]
    assert sum(len(gzip.compress((STATIC / name).read_bytes())) for name in staff) < 40 * 1024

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
    assert len(page.locator("iframe").all()) == 5
    for i, lang in enumerate(("ta", "te", "hi")):
        page.locator(f'.roles [lang="{lang}"]').click()
        f = page.frame_locator("iframe").nth(i)
        f.locator(".sample").first.click()
        f.locator("#actions .btn").click()
        f.locator("#actions .btn.left").first.click()
        f.locator(".rule .opts").first.wait_for()
    page.get_by_role("button", name="Desk", exact=True).click()
    page.frame_locator("iframe").nth(4).get_by_text("3 passengers").wait_for()
    page.get_by_role("button", name="Crew", exact=True).click()
    page.frame_locator("iframe").nth(3).locator(".job").wait_for()



def test_demo_story_plays_itself(browser, base, content):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.watch = Watch(page, base)
    page.goto(base + "/demo")
    page.click("#play")
    end = time.time() + 180
    while time.time() < end:  # the story ends on "9 of 9" with Play enabled again, or stops on a failed step
        if page.inner_text("#line").startswith("Step failed") or (page.inner_text("#step") == "9 of 9" and page.locator("#play").is_enabled()):
            break
        time.sleep(1)
    assert not page.inner_text("#line").startswith("Step failed"), page.inner_text("#line")
    req = urllib.request.Request(base + "/api/jobs", headers={"X-TravelSathi-Demo": "1"})
    jobs = json.load(urllib.request.urlopen(req))["jobs"]
    assert len(jobs) == 1 and jobs[0]["status"] == "closed" and jobs[0]["people"] == 3
    hindi = page.frame_locator("iframe").nth(2)
    assert "GC/EFT" in hindi.locator(".rule .next").inner_text()
    assert not page.watch.errors and not page.watch.foreign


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
    p.click("[data-danger=other]")
    p.wait_for_selector(".urgent-block")
    assert not p.evaluate("window.__late['api/reports']")
    assert p.locator(".urgent-block").inner_text() == content["strings"]["urgent_rail"]["en"]
    assert content["strings"]["sent_first"]["en"] not in p.locator("#screen").inner_text()
    late(p, "api/reports")
    p.get_by_text(content["strings"]["sent_first"]["en"]).wait_for()
    assert p.locator(".urgent-block").count() == 1


def test_urgent_button_alone_files_nothing_and_a_tile_picks_the_desk(browser, base, content):
    p = phone(browser, base, "mr")
    p.click("#urgent")
    p.get_by_text(content["strings"]["urgent_tell"]["mr"]).wait_for()
    assert p.locator(".btn.call[href='tel:139']").is_visible()
    assert not stored_reports(base)
    p.click("[data-danger=rail-medical]")
    p.get_by_text(content["strings"]["sent_first"]["mr"]).wait_for()
    job = call(base, "/api/jobs")["jobs"][0]
    assert job["card_id"] == "rail-medical" and job["urgent"]


def test_writing_in_another_language_offers_that_language(browser, base, content):
    p = phone(browser, base, "en")
    p.fill("textarea", content["strings"]["sample_rail-no-cooling"]["ta"])
    p.click("#actions .btn")
    p.wait_for_selector(".switch")
    assert p.locator(".switch .btn").all_inner_texts() == ["தமிழில் காட்டு"]
    p.click(".switch .btn")
    p.get_by_text(content["strings"]["report_review"]["ta"]).wait_for()
    assert p.evaluate("document.documentElement.lang") == "ta"
    assert p.locator(".switch").count() == 0 and p.locator(".pick").count() == 2


def test_certificate_card_for_the_ticket_examiner(browser, base, content):
    p = phone(browser, base, "mr")
    p.click(".pic[data-card=rail-no-cooling]") if p.locator(".pic[data-card=rail-no-cooling]").count() else p.locator(".pic").first.click()
    p.click("#actions .btn")
    p.wait_for_selector(".jobview .tte")
    p.click(".jobview .tte")
    card = p.locator("dialog.tte-card[open]")
    card.wait_for()
    assert [x.get_attribute("lang") for x in card.locator("p[lang]").all()] == ["en", "hi", "mr"]
    assert "B3" in card.inner_text() and "{" not in card.inner_text()
    assert card.evaluate("el => el.scrollWidth <= el.clientWidth")
    card.get_by_role("button").click()
    assert p.locator("dialog.tte-card").count() == 0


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
    p.click("[data-danger=other]")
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


# ---- railway queue redirect and real-model search/why ----

def visible(page):
    return page.locator("body").inner_text()


def test_staff_redirects_to_rail_queue(browser, base):
    page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
    page.goto(base + "/staff")
    page.wait_for_url("**/rail/queue")
    page.locator("#who-dlg").wait_for()


# ---- the loop: "Me too", staff answers, passengers decide ----

TRIP = "12622-2026-12-17"
FIVE_S = {"timeout": 8000}


def call(base, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req))


def report(base, card="rail-no-cooling", rid="other", lang="ta", unit="B3", text="", urgent=False, trip=TRIP):
    """One report straight to the server, as if from another phone. Blank text is a "Me too"."""
    return call(base, "/api/reports", {"text": text, "lang": lang, "reporter_id": rid, "card_id": card,
                                       "urgent": urgent, "trip_id": trip, "unit": unit})


def staff_says(base, job_id, status):
    return call(base, f"/api/jobs/{job_id}/status", {"status": status})


def at_b3(rid):
    return f"&reporter={rid}&trip={TRIP}&unit=B3"


def words(content, key, lang="en", **fill):
    s = content["strings"][key][lang]
    for k, v in fill.items():
        s = s.replace("{%s}" % k, str(v))
    return s


def card_name(content, card_id, lang):
    return next(c["label"][lang] for c in content["cards"] if c["id"] == card_id)


def me_too(p, content, lang):
    p.locator(".near").get_by_role("button", name=words(content, "me_too", lang), exact=True).click()
    p.wait_for_selector(".jobview")


def test_me_too_from_a_second_phone_is_one_job_with_two_people(browser, base, content):
    report(base, text="ஏசி குளிரல", lang="ta")
    p = phone(browser, base, "hi", query=at_b3("p2"))
    near = p.locator(".near")
    assert near.locator("h2").inner_text() == words(content, "coach_now", "hi", unit="B3")
    row = near.locator(".problem")
    assert row.locator(".issue").inner_text() == card_name(content, "rail-no-cooling", "hi")
    assert words(content, "one_person", "hi") in near.inner_text()
    assert words(content, "st_open", "hi") in near.inner_text()         # the lamp never stands without words
    assert "ஏசி குளிரல" not in visible(p)                                # another passenger's words are never shown
    me_too(p, content, "hi")
    p.locator(".jobview").get_by_text(words(content, "n_people", "hi", n=2), exact=True).wait_for(**FIVE_S)
    jobs = call(base, "/api/jobs")["jobs"]
    assert len(jobs) == 1 and jobs[0]["people"] == 2 and jobs[0]["reports"][1]["text"] == ""
    p.locator(".tab").first.click()                                      # back home: its state, no second "Me too"
    p.locator(".near .problem").wait_for()
    assert p.locator(".me-too:visible").count() == 0
    p.locator(".near .open-job").click()
    p.wait_for_selector(".jobview")
    p.wait_for_selector(".rule .opts")                                   # refund steps are there again
    assert not p.watch.errors and not p.watch.foreign


def test_staff_accept_fix_reopen_and_close_show_on_both_sides(browser, base, content):
    job = report(base, text="ac", lang="en")["job_id"]
    p = phone(browser, base, "ta", query=at_b3("p2"))
    me_too(p, content, "ta")
    crew = browser.new_context(viewport={"width": 390, "height": 844}).new_page()
    crew.watch = Watch(crew, base)
    crew.goto(base + "/rail/crew?staff=S-ELE-1")
    row = crew.locator(".job")
    row.wait_for()
    T = crew.evaluate("import('/static/staff-text.js').then((m) => m.TEXT)")
    view = p.locator(".jobview")
    poll_wait = {"timeout": 15000}

    def lit():
        return view.locator(".signal").get_attribute("data-lit")

    view.get_by_text(words(content, "st_open", "ta"), exact=True).wait_for(**FIVE_S)
    assert lit() == "red"

    row.get_by_role("button", name="Accept", exact=True).click()
    view.get_by_text(words(content, "st_accepted", "ta"), exact=True).wait_for(**FIVE_S)
    assert lit() == "yellow"
    view.locator(".history summary").click()
    assert words(content, "accepted_at", "ta", time="").strip() in view.inner_text()
    assert words(content, "st_accepted", "ta") in p.locator("#live").inner_text()
    assert view.get_by_text(words(content, "is_it_fixed", "ta")).count() == 0

    row.get_by_role("button", name="Mark fixed", exact=True).click()
    view.get_by_text(words(content, "is_it_fixed", "ta")).wait_for(**FIVE_S)
    assert words(content, "st_fixed", "ta") in view.inner_text()
    row.get_by_text(T["waiting"]["en"].replace("{yes}", "0").replace("{no}", "0")).wait_for(**FIVE_S)

    view.get_by_role("button", name=words(content, "still_broken", "ta")).click()
    view.get_by_text(words(content, "st_reopened", "ta")).wait_for(**FIVE_S)
    assert lit() == "red" and view.get_by_text(words(content, "is_it_fixed", "ta")).count() == 0
    row.get_by_text("Still broken").wait_for(**poll_wait)
    assert row.get_by_role("button", name="Accept", exact=True).is_enabled()

    staff_says(base, job, "fixed")
    yes = view.get_by_role("button", name=words(content, "yes_fixed", "ta"))
    yes.click(**FIVE_S)
    view.get_by_text(words(content, "thanks_answer", "ta")).wait_for(**FIVE_S)
    row.get_by_text(T["waiting"]["en"].replace("{yes}", "1").replace("{no}", "0")).wait_for(**poll_wait)
    assert lit() == "yellow" and yes.get_attribute("aria-pressed") == "true"   # two people reported it: one yes is not enough
    assert view.get_by_role("button", name=words(content, "still_broken", "ta")).is_enabled()
    call(base, f"/api/jobs/{job}/confirm", {"reporter_id": "other", "fixed": True})
    view.get_by_text(words(content, "st_closed", "ta")).wait_for(**FIVE_S)     # still polling after the answer
    assert lit() == "green"
    row.wait_for(state="detached", **poll_wait)
    assert call(base, "/api/jobs")["jobs"][0]["status"] == "closed"
    assert not p.watch.errors and not crew.watch.errors


def test_home_puts_the_question_first(browser, base, content):
    job = report(base, rid="p1", lang="en")["job_id"]
    p = phone(browser, base, "en", query=at_b3("p1"))
    assert p.locator(".asks").is_hidden()
    staff_says(base, job, "fixed")
    ask = p.locator(".asks .mine")
    ask.wait_for(**FIVE_S)
    assert words(content, "is_it_fixed") in ask.inner_text()
    assert words(content, "your_reports") in p.locator(".asks").inner_text()
    assert ask.bounding_box()["y"] < p.locator(".near").bounding_box()["y"]
    ask.click()
    p.locator(".jobview").get_by_role("button", name=words(content, "yes_fixed")).wait_for()


PLACE = "(e) => [Math.round(e.getBoundingClientRect().top), document.activeElement.id || document.activeElement.textContent]"


def test_a_poll_never_moves_focus_or_the_page_under_a_typing_passenger(browser, base, content):
    job = report(base, rid="p1", lang="en")["job_id"]
    p = phone(browser, base, "en", query=at_b3("p1"))
    box = p.locator("#text")
    box.click()
    p.keyboard.type("the fan is")
    before = box.evaluate(PLACE)
    report(base, card="rail-power", rid="p9")                             # a new problem in the coach
    staff_says(base, job, "accepted")
    p.locator(".near").get_by_text(words(content, "st_accepted")).wait_for(**FIVE_S)
    settle(p)
    assert box.evaluate(PLACE) == before and before[1] == "text"
    p.keyboard.type(" dead")
    assert p.input_value("#text") == "the fan is dead"


def test_a_poll_keeps_the_place_on_the_job_screen(browser, base, content):
    job = report(base, rid="p9")["job_id"]
    p = phone(browser, base, "en", width=360, height=640, query=at_b3("p1"))
    me_too(p, content, "en")
    option = p.locator(".rule .opts .btn").nth(2)
    option.wait_for()
    p.locator(".jobview .signal[data-lit=red]").wait_for()
    option.evaluate("(e) => { e.focus(); e.scrollIntoView({block: 'center'}); }")
    settle(p)
    before = option.evaluate(PLACE)
    staff_says(base, job, "fixed")                                        # the question appears above the refund steps
    p.locator(".jobview").get_by_text(words(content, "is_it_fixed")).wait_for(**FIVE_S)
    settle(p)
    after = option.evaluate(PLACE)
    assert abs(after[0] - before[0]) <= 1 and after[1] == before[1]


HIDE = """(hidden) => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => hidden});
  document.dispatchEvent(new Event('visibilitychange')); }"""


def test_polling_stops_while_the_page_is_hidden(browser, base, content):
    report(base, rid="p1")
    p = phone(browser, base, "en", query=at_b3("p1"))
    seen = []
    p.on("request", lambda r: "/api/updates" in r.url and seen.append(r.url))
    p.wait_for_timeout(3600)
    assert seen, "an open report is polled every 3 s"
    p.evaluate(HIDE, True)
    p.wait_for_timeout(200)
    seen.clear()
    p.wait_for_timeout(3600)
    assert not seen
    p.evaluate(HIDE, False)
    p.wait_for_timeout(500)
    assert seen


def test_share_text_has_the_facts(browser, base, content):
    import re

    job = report(base, rid="p9")["job_id"]
    init = INIT + "window.__shared = []; navigator.share = (d) => { window.__shared.push(d.text); return Promise.resolve(); };"
    p = phone(browser, base, "ta", query=at_b3("p1"), init=init)
    me_too(p, content, "ta")
    staff_says(base, job, "accepted")
    staff_says(base, job, "fixed")
    p.locator(".jobview").get_by_text(words(content, "is_it_fixed", "ta")).wait_for(**FIVE_S)
    p.get_by_role("button", name=words(content, "share_record", "ta")).click()
    text = p.evaluate("window.__shared[0]")
    for want in ("B3", "12622 Tamil Nadu Express", card_name(content, "rail-no-cooling", "ta"), card_name(content, "rail-no-cooling", "en"),
                 words(content, "n_people", "ta", n=2), words(content, "st_fixed", "ta"), words(content, "record_note", "ta")):
        assert want in text, want
    for key in ("first_reported", "accepted_at", "fixed_at"):
        assert re.search(re.escape(words(content, key, "ta", time="")) + r"\d\d:\d\d", text), key
    assert "{" not in text and "null" not in text


def test_share_copies_when_the_phone_cannot_share(browser, base, content):
    init = INIT + """
    Object.defineProperty(navigator, 'share', {value: undefined});
    Object.defineProperty(navigator, 'clipboard', {value: {writeText: (t) => { window.__copied = t; return Promise.resolve(); }}});
    """
    report(base, rid="p9")
    p = phone(browser, base, "en", query=at_b3("p1"), init=init)
    me_too(p, content, "en")
    p.locator(".jobview .signal[data-lit=red]").wait_for()
    p.get_by_role("button", name=words(content, "share_record")).click()
    p.get_by_text(words(content, "copied"), exact=True).wait_for()
    assert "AC is not cooling" in p.evaluate("window.__copied")


def test_an_urgent_job_follows_the_same_states(browser, base, content):
    p = phone(browser, base, "en", query=at_b3("p1"))
    p.click("#urgent")
    p.click("[data-danger=other]")
    p.wait_for_selector(".jobview .signal[data-lit=red]")
    job = call(base, "/api/jobs")["jobs"][0]
    assert job["urgent"]
    staff_says(base, job["id"], "accepted")
    p.locator(".jobview").get_by_text(words(content, "st_accepted")).wait_for(**FIVE_S)
    assert p.locator(".urgent-block").is_visible()
    assert p.locator(".urgent-block a[href='tel:139']").count() == 1
    other = phone(browser, base, "en", query=at_b3("p2"))
    assert other.locator(".near .problem").count() == 0                   # never listed for the coach


@pytest.mark.parametrize("lang", LANGS)
def test_pictures_are_in_view_below_one_open_problem(browser, base, content, lang):
    report(base, card="rail-dirty-toilet", rid="p9")                      # the longest common label
    p = phone(browser, base, lang, 360, 740, query=at_b3("p1"))
    p.locator(".near .problem").wait_for()
    assert p.evaluate("document.getElementById('screen').scrollTop") == 0
    bottom = p.evaluate("document.getElementById('screen').getBoundingClientRect().bottom")
    first = p.locator(".pic").first.bounding_box()
    assert first["y"] + first["height"] / 2 <= bottom                    # the first row of pictures can be seen and tapped
    assert p.locator(".pictures h2").inner_text() == words(content, "something_new", lang)
    assert p.evaluate("window.__cls") < 0.05


YELLOW = """() => [...document.querySelectorAll('*')]
  .filter((e) => /255, 198, 26/.test(getComputedStyle(e).backgroundColor + getComputedStyle(e).color + getComputedStyle(e).borderTopColor))
  .filter((e) => !e.closest('.nb')).map((e) => e.className || e.tagName)"""


@pytest.mark.parametrize("width", (360, 390, 768, 1440))
@pytest.mark.parametrize("lang", LANGS)
def test_loop_screens_fit_in_every_language(browser, base, content, lang, width):
    job = report(base, card="rail-power", rid="p1")["job_id"]
    report(base, card="rail-dirty-toilet", rid="p9")
    staff_says(base, job, "fixed")
    p = phone(browser, base, lang, width, 800, query=at_b3("p1"))

    def check(where):
        assert p.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0, where
        assert p.evaluate("(() => { const m = document.getElementById('screen'); return m.scrollWidth - m.clientWidth; })()") <= 0, where
        small = p.evaluate("""() => [...document.querySelectorAll('button, select, textarea')].filter((e) => e.offsetParent !== null
          && e.getBoundingClientRect().height < 47.5).map((e) => e.className + e.textContent.slice(0, 20))""")
        assert not small, (where, small)
        text = visible(p)
        assert not [b for b in ("{", "}", "null", "undefined", "NaN") if b in text], (where, text[:300])
        assert p.evaluate(YELLOW) == [], where

    p.locator(".asks .mine").wait_for()
    check("home")
    p.locator(".asks .mine").click()
    p.locator(".jobview .ask").wait_for()
    check("job, fixed")
    p.locator(".jobview .ask .btn").first.click()
    p.locator(".jobview .signal[data-lit=green]").wait_for()
    check("job, closed")
    p.locator("#tripbar").click()
    p.wait_for_selector(".units")
    check("trip")
    assert not p.watch.errors


def test_queue_search_finds_a_report_in_another_language(browser, base, content):
    words_ta = content["strings"]["sample_rail-no-cooling"]["ta"]
    report(base, text=words_ta, lang="ta")
    report(base, card="rail-no-water", text="no water in the tap", lang="en", unit="A1", rid="x")
    page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
    page.watch = Watch(page, base)
    page.goto(base + "/rail/queue?officer=S-TTE-1")
    page.wait_for_selector(".rows.queue > .rw >> nth=1")
    page.fill("#q", "AC not cooling")
    page.press("#q", "Enter")
    hit = page.locator(".rw .hit").first
    hit.wait_for()
    assert words_ta in hit.inner_text()
    assert page.locator(".rows.queue > .rw").first.locator(".m").inner_text().startswith("12622")
    assert not page.watch.errors


def test_why_shows_whole_percentages_and_me_too(browser, base, content):
    import re

    report(base, text=content["strings"]["sample_rail-no-cooling"]["en"], lang="en")
    report(base, rid="x", lang="te")
    page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
    page.watch = Watch(page, base)
    page.goto(base + "/rail/queue?officer=S-TTE-1")
    page.locator(".rows.queue > .rw [data-act=why]").click()
    page.wait_for_selector(".why progress")
    page.locator(".why .comparison summary").first.click()
    nums = page.locator(".why .n").all_inner_texts()
    assert nums and all(re.fullmatch(r"\d{1,3}%", n) for n in nums), nums
    bar = page.locator(".why progress").first
    assert bar.get_attribute("max") == "1" and 0 <= float(bar.get_attribute("value")) <= 1
    assert "without typing" in page.locator(".why").inner_text()
    assert page.locator(".why .evidence-list blockquote").count() == 1
    assert "No scores" not in page.locator(".why").inner_text()


def test_status_does_not_animate_under_reduced_motion(browser, base, content):
    report(base)
    longest = "(e) => Math.max(...getComputedStyle(e).%s.split(',').map(parseFloat))"
    for mode, still in (("reduce", True), ("no-preference", False)):
        page = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion=mode).new_page()
        page.goto(base + "/?lang=en" + at_b3("p1"))
        stat = page.locator(".near .stat").first
        stat.wait_for()
        assert (stat.evaluate(longest % "transitionDuration") == 0) is still, mode
        assert (page.locator(".pic").first.evaluate(longest % "animationDuration") == 0) is still, mode


SLOW_COACH = """
const f = window.fetch;
window.fetch = (u, o) => /api.(coach|updates)/.test(String(u)) ? new Promise((r) => setTimeout(r, 1800)).then(() => f(u, o)) : f(u, o);
"""


def test_late_lists_do_not_push_the_report_box(browser, base, content):
    job = report(base, rid="p1")["job_id"]
    staff_says(base, job, "fixed")
    p = phone(browser, base, "ta", 360, 740, query=at_b3("p1"), init=INIT + SLOW_COACH)
    top = p.locator("#text").bounding_box()["y"]
    p.locator(".near .problem").wait_for()
    settle(p)
    assert p.locator("#text").bounding_box()["y"] == top
    assert p.evaluate("window.__cls") < 0.05


# ---- passenger pictures, Me too first, and the four-step strip ----

def test_a_picture_previews_then_sends_its_card_with_no_text(browser, base, content):
    p = phone(browser, base, "ta", query=at_b3("p1"))
    pic = p.locator(".pic[data-card='rail-no-water']")
    assert pic.locator("b").inner_text() == words(content, "pic_water", "ta")
    pic.click()
    p.wait_for_selector("#actions .btn.left")
    assert call(base, "/api/jobs")["jobs"] == []
    p.locator("#actions .btn.left").first.click()
    p.wait_for_selector(".jobview")
    assert words(content, "sent_first", "ta") in p.locator(".saved").inner_text()
    jobs = call(base, "/api/jobs")["jobs"]
    assert len(jobs) == 1 and jobs[0]["card_id"] == "rail-no-water" and not jobs[0]["urgent"]
    assert [r["text"] for r in jobs[0]["reports"]] == [""]
    assert not p.watch.errors and not p.watch.foreign


def test_the_safety_picture_takes_the_urgent_path(browser, base, content):
    p = phone(browser, base, "en", query=at_b3("p1"))
    p.locator(".pic[data-card='rail-security']").click()
    p.wait_for_selector(".urgent-block")
    assert p.locator("a.call[href='tel:139']").is_visible()
    p.get_by_text(words(content, "sent_first")).wait_for()
    job = call(base, "/api/jobs")["jobs"][0]
    assert job["urgent"] and job["card_id"] == "rail-security"
    assert job["reports"][0]["text"] == card_name(content, "rail-security", "en")


def test_a_flight_shows_only_pictures_it_has_cards_for(browser, base, content):
    p = phone(browser, base, "en", query="&trip=DA214-2026-12-17&unit=On%20board")
    cards = [e.get_attribute("data-card") for e in p.locator(".pic").all()]
    assert cards == ["air-cabin-hot", "air-dirty-cabin", "air-security", "air-delay", "air-belt", "air-wheelchair"]
    assert "112" in p.locator("#urgent").inner_text()


def test_something_else_lists_every_card(browser, base, content):
    p = phone(browser, base, "en", query=at_b3("p1"))
    p.locator(".btn.else").click()
    rows = p.locator(".cards .card-row")
    rows.first.wait_for()
    assert rows.count() == len([c for c in content["cards"] if c["mode"] == "rail"])
    rows.filter(has_text=card_name(content, "rail-power", "en")).click()
    p.wait_for_selector(".jobview")
    assert call(base, "/api/jobs")["jobs"][0]["card_id"] == "rail-power"


def test_already_reported_comes_first_with_me_too(browser, base, content):
    report(base, rid="p9")
    p = phone(browser, base, "en", query=at_b3("p1"))
    me = p.locator(".near .me-too")
    me.wait_for()
    order = p.evaluate("""() => ['.near', '.compose', '.pictures'].map((s) => document.querySelector(s).getBoundingClientRect().top)""")
    assert order == sorted(order), order
    box = me.bounding_box()
    assert box["y"] + box["height"] <= p.evaluate("document.getElementById('screen').getBoundingClientRect().bottom")


def test_the_step_strip_follows_my_report(browser, base, content):
    job = report(base, rid="p1", lang="en")["job_id"]
    p = phone(browser, base, "hi", query=at_b3("p1"))
    strip = p.locator(".near .steps")                                    # my report is also the coach's open problem
    strip.wait_for()

    def at(state):
        p.locator(f".steps[data-state='{state}']").first.wait_for(**FIVE_S)

    at("open")
    assert strip.locator(".step").all_inner_texts() == [words(content, k, "hi") for k in ("step_sent", "step_coming", "step_fixed", "step_done")]
    assert strip.locator(".step.done").count() == 1 and strip.locator(".step[aria-current=step]").get_attribute("data-key") == "sent"
    assert strip.locator(".step").first.get_attribute("data-tip") == words(content, "tip_sent", "hi")
    staff_says(base, job, "accepted")
    at("accepted")
    assert strip.locator(".step.done").count() == 2
    staff_says(base, job, "fixed")
    yes = p.locator(".asks .thumb.yes")
    yes.wait_for(**FIVE_S)                                                # the question and both answers sit on the home screen
    assert p.locator(".asks .steps .step[aria-current=step]").get_attribute("data-key") == "fixed"
    yes.click()
    p.locator(".others .steps[data-state='closed']").wait_for(**FIVE_S)
    assert p.locator(".others .steps .step.done").count() == 4
    assert call(base, "/api/jobs")["jobs"][0]["status"] == "closed"
    p.locator(".others .mine").click()
    p.locator(".jobview .steps[data-state='closed'][data-lit='green']").wait_for()
    assert not p.watch.errors
