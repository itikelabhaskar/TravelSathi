"""Weak-network behaviour of the passenger app. Need the real model: run with --model."""

import json

import pytest

from tests.test_page import (  # noqa: F401  (fixtures)
    INIT, at_b3, base, browser, call, content, fresh, live_app, phone, report, sample, staff_says, stored_reports)

pytestmark = [pytest.mark.model, pytest.mark.timeout(600), pytest.mark.xdist_group("model")]

QUERY = "&reporter=r1"
KEY = "ts:r1:outbox"
ONLINE = "window.dispatchEvent(new Event('online'))"
# Reports fail after 1.2 s while window.__fail is set, without reaching the server.
SLOW_FAIL = """
window.__fail = true;
const realFetch = window.fetch;
window.fetch = (u, o) => String(u).includes('/api/reports') && window.__fail
  ? new Promise((_, rej) => setTimeout(() => rej(new TypeError('network')), 1200)) : realFetch(u, o);
"""
NO_SW = "delete Navigator.prototype.serviceWorker;"


@pytest.fixture(autouse=True)
def close_phones(browser):
    """A page left open keeps its 15 s retry timer and could send a queued report into the next test."""
    yield
    for ctx in browser.contexts:
        for page in ctx.pages:      # a closing page can see the network again for a moment: empty its queue first
            try:
                page.evaluate("localStorage.clear()")
            except Exception:  # noqa: BLE001  (already gone)
                pass
            page.close()
        ctx.close()


def s(content, key, lang="en"):
    return content["strings"][key][lang]


def queued(p):
    return p.evaluate("(k) => JSON.parse(localStorage.getItem(k) || '[]')", KEY)


def wait_empty(p):
    p.wait_for_function("(k) => JSON.parse(localStorage.getItem(k) || '[]').length === 0", arg=KEY)


def go_online(p):
    p.context.set_offline(False)
    p.evaluate(ONLINE)


def label(content, card_id, lang="en"):
    return next(c["label"][lang] for c in content["cards"] if c["id"] == card_id)


def write_and_send(p, content, card_id="rail-no-cooling", lang="en"):
    sample(p, content, card_id, lang)
    p.click("#actions .btn")


def pick(p, content, card_id="rail-no-cooling", lang="en"):
    p.get_by_role("button", name=label(content, card_id, lang), exact=True).click()


def ready(p):
    """Wait until the worker controls the page, so the next load can come from the cache."""
    p.evaluate("navigator.serviceWorker.ready.then(() => true)")
    p.reload()
    p.wait_for_selector("textarea")
    assert p.evaluate("!!navigator.serviceWorker.controller")


def test_shell_and_content_open_offline(browser, base, content):
    p = phone(browser, base, "ta", query=QUERY)
    ready(p)
    p.context.set_offline(True)
    p.reload()
    p.wait_for_selector("textarea")
    assert s(content, "danger", "ta") in p.locator("#urgent").inner_text()
    assert p.locator(".pic").count() == 6
    assert p.locator(".sample").count() > 0 and not p.watch.foreign


def test_service_worker_caches_only_the_shell(browser, base, content):
    p = phone(browser, base, "en", query=QUERY)
    ready(p)
    write_and_send(p, content)
    p.wait_for_selector(".quote")
    pick(p, content)
    p.wait_for_selector(".rule .opts")
    urls = p.evaluate("caches.keys().then(async (ks) => (await Promise.all(ks.map(async (k) => (await (await caches.open(k)).keys()).map((r) => new URL(r.url).pathname)))).flat())")
    assert "/api/content" in urls and "/" in urls and "/static/passenger.js" in urls
    assert not [u for u in urls if u.startswith(("/api/suggest", "/api/reports", "/api/jobs", "/staff", "/demo"))]


def test_old_cache_versions_are_deleted_on_activate(browser, base, content):
    p = phone(browser, base, "en", query=QUERY)
    ready(p)
    p.evaluate("caches.open('ts-old-version').then((c) => c.put('/x', new Response('x')))")
    p.evaluate("navigator.serviceWorker.getRegistration().then((r) => r.unregister())")
    p.reload()                                             # a fresh worker installs and activates
    p.wait_for_function("caches.keys().then((k) => !k.includes('ts-old-version'))")


def test_offline_text_shows_full_list_then_unsent_then_sent_once(browser, base, content):
    p = phone(browser, base, "en", query=QUERY)
    ready(p)
    sample(p, content, "rail-no-cooling", "en")
    p.context.set_offline(True)
    p.click("#actions .btn")
    p.get_by_text(s(content, "offline_pick")).wait_for()
    shown = p.locator(".more .btn.ghost").count()
    assert shown == len([c for c in content["cards"] if c["mode"] == "rail"])
    assert p.locator("#actions .btn.left").count() == 0      # no suggestions offline
    pick(p, content)
    p.get_by_text(s(content, "unsent")).wait_for()
    assert len(queued(p)) == 1
    body = p.locator("body").inner_text()
    assert s(content, "sent_first") not in body
    assert not stored_reports(base)
    go_online(p)
    p.get_by_text(s(content, "sent_first")).wait_for()
    assert len(stored_reports(base)) == 1 and queued(p) == []
    assert p.locator("#outline").is_hidden()


def test_offline_text_stays_in_the_box(browser, base, content):
    p = phone(browser, base, "en", query=QUERY)
    ready(p)
    sample(p, content, "rail-no-cooling", "en")
    p.context.set_offline(True)
    p.click("#actions .btn")
    p.get_by_text(s(content, "offline_pick")).wait_for()
    p.go_back()
    assert p.input_value("textarea") == s(content, "sample_rail-no-cooling")
    assert p.locator("#urgent").is_visible()                 # the urgent path stays


def test_urgent_offline_shows_numbers_and_queues(browser, base, content):
    p = phone(browser, base, "en", query=QUERY)
    ready(p)
    p.context.set_offline(True)
    p.click("#urgent")
    p.click("[data-danger=other]")
    p.wait_for_selector(".urgent-block")
    assert p.locator(".urgent-guidance").inner_text() == s(content, "urgent_rail")
    p.get_by_text(s(content, "unsent")).wait_for()
    assert queued(p)[0]["urgent"] is True and not stored_reports(base)
    go_online(p)
    p.get_by_text(s(content, "sent_first")).wait_for()
    assert p.locator(".urgent-block").is_visible()
    assert len(stored_reports(base)) == 1


def test_urgent_success_mounts_the_rule_cards(browser, base, content):
    p = phone(browser, base, "en", query=QUERY)
    body = {"report_id": 1, "job_id": 1, "people": 1, "repeat": False, "rule_ids": ["R-AC"]}
    p.route("**/api/reports", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(body)))
    p.click("#urgent")
    p.click("[data-danger=other]")
    p.wait_for_selector(".urgent-block")
    p.wait_for_selector(".rule .opts")
    assert p.locator(".urgent-block").count() == 1


def test_failure_after_leaving_the_screen_stays_queued_and_is_sent(browser, base, content):
    p = phone(browser, base, "en", query=QUERY, init=INIT + SLOW_FAIL)
    write_and_send(p, content)
    p.wait_for_selector(".quote")
    pick(p, content)
    p.locator(".tab").nth(1).click()                          # leave before the failure arrives
    p.wait_for_selector("#rq")
    p.get_by_text(s(content, "unsent")).wait_for()
    assert p.locator("#rq").count() == 1 and len(queued(p)) == 1
    p.evaluate("window.__fail = false")
    p.evaluate(ONLINE)
    wait_empty(p)
    assert len(stored_reports(base)) == 1
    p.get_by_text(s(content, "sent_first")).wait_for()


def test_same_report_again_while_queued_gives_one_report(browser, base, content):
    p = phone(browser, base, "en", query=QUERY, init=INIT + SLOW_FAIL)
    for _ in range(2):
        write_and_send(p, content)
        p.wait_for_selector(".quote")
        pick(p, content)
        p.locator(".tab").nth(1).click()
        p.get_by_text(s(content, "unsent")).wait_for()
        p.locator(".tab").nth(0).click()
        p.wait_for_selector("textarea")
    assert len(queued(p)) == 1
    p.evaluate("window.__fail = false")
    p.evaluate(ONLINE)
    wait_empty(p)
    assert len(stored_reports(base)) == 1


def test_urgent_again_while_queued_gives_one_report(browser, base, content):
    p = phone(browser, base, "en", query=QUERY)
    p.context.set_offline(True)
    for _ in range(2):
        p.click("#urgent")
        p.click("[data-danger=other]")
        p.wait_for_selector(".urgent-block")
        p.get_by_text(s(content, "unsent")).wait_for()
        p.go_back()
        p.wait_for_selector("textarea")
    assert len(queued(p)) == 1
    go_online(p)
    wait_empty(p)
    assert len(stored_reports(base)) == 1


def test_lost_first_response_gives_one_report(browser, base, content):
    p = phone(browser, base, "en", query=QUERY)
    calls = []

    def handler(route):
        calls.append(json.loads(route.request.post_data)["client_id"])
        if len(calls) == 1:
            route.fetch()                                    # the server saves it, the reply never arrives
            route.abort()
        else:
            route.continue_()

    p.route("**/api/reports", handler)
    write_and_send(p, content)
    p.wait_for_selector(".quote")
    pick(p, content)
    retry = p.get_by_role("button", name=s(content, "retry"))
    retry.wait_for()
    assert len(stored_reports(base)) == 1 and len(queued(p)) == 1
    retry.click()
    p.wait_for_selector(".rule .opts")
    assert len(set(calls)) == 1 and len(calls) == 2
    assert len(stored_reports(base)) == 1 and queued(p) == []


def test_server_error_keeps_the_item(browser, base, content):
    p = phone(browser, base, "en", query=QUERY)
    p.route("**/api/reports", lambda r: r.fulfill(status=503, content_type="application/json", body='{"detail":"down"}'))
    write_and_send(p, content)
    p.wait_for_selector(".quote")
    pick(p, content)
    p.get_by_text(s(content, "unsent")).wait_for()
    assert len(queued(p)) == 1
    p.unroute("**/api/reports")
    p.get_by_role("button", name=s(content, "retry")).click()
    p.wait_for_selector(".rule .opts")
    assert len(stored_reports(base)) == 1 and queued(p) == []


def test_client_error_is_dropped_with_a_message(browser, base, content):
    p = phone(browser, base, "en", query=QUERY)
    p.route("**/api/reports", lambda r: r.fulfill(status=422, content_type="application/json", body='{"detail":"no"}'))
    write_and_send(p, content)
    p.wait_for_selector(".quote")
    pick(p, content)
    p.get_by_text(s(content, "failed")).wait_for()
    assert queued(p) == [] and p.locator("#outline").is_hidden()
    body = p.locator("body").inner_text()
    assert s(content, "sent_first") not in body and s(content, "unsent") not in body
    assert not stored_reports(base)


def test_client_error_after_leaving_still_shows_a_message(browser, base, content):
    p = phone(browser, base, "en", query=QUERY, init=INIT + SLOW_FAIL)
    write_and_send(p, content)
    p.wait_for_selector(".quote")
    pick(p, content)
    p.locator(".tab").nth(1).click()
    p.get_by_text(s(content, "unsent")).wait_for()
    p.route("**/api/reports", lambda r: r.fulfill(status=422, content_type="application/json", body='{"detail":"no"}'))
    p.evaluate("window.__fail = false")
    p.evaluate(ONLINE)
    p.get_by_text(s(content, "failed")).wait_for()
    assert queued(p) == []


def test_closed_and_reopened_page_sends_the_queue(browser, base, content):
    p = phone(browser, base, "en", query=QUERY)
    ready(p)
    write_and_send(p, content)
    p.wait_for_selector(".quote")
    p.context.set_offline(True)
    pick(p, content)
    p.get_by_text(s(content, "unsent")).wait_for()
    ctx = p.context
    p.close()
    ctx.set_offline(False)
    q = ctx.new_page()
    q.goto(f"{base}/?lang=en{QUERY}")
    wait_empty(q)
    assert len(stored_reports(base)) == 1


def test_two_tabs_of_one_reporter_send_once(browser, base, content):
    a = phone(browser, base, "en", query=QUERY)
    ready(a)
    write_and_send(a, content)
    a.wait_for_selector(".quote")
    a.context.set_offline(True)
    pick(a, content)
    a.get_by_text(s(content, "unsent")).wait_for()
    b = a.context.new_page()
    b.goto(f"{base}/?lang=en{QUERY}")
    b.get_by_text(s(content, "unsent")).wait_for()
    a.context.set_offline(False)
    a.evaluate(ONLINE)
    b.evaluate(ONLINE)
    wait_empty(a)
    wait_empty(b)
    b.wait_for_timeout(1500)                 # let the second tab's repeat request finish before the next test resets the store
    assert len(stored_reports(base)) == 1


def test_queue_is_sent_by_the_timer_while_visible(browser, base, content):
    p = phone(browser, base, "en", query=QUERY, init=INIT + SLOW_FAIL)
    write_and_send(p, content)
    p.wait_for_selector(".quote")
    pick(p, content)
    p.get_by_text(s(content, "unsent")).wait_for()
    p.evaluate("window.__fail = false")
    p.wait_for_function("(k) => JSON.parse(localStorage.getItem(k) || '[]').length === 0", arg=KEY, timeout=25000)
    got = stored_reports(base)
    assert len(got) == 1, got


def test_outbox_works_without_a_service_worker(browser, base, content):
    p = phone(browser, base, "en", query=QUERY, init=INIT + NO_SW)
    assert p.evaluate("navigator.serviceWorker === undefined")
    p.context.set_offline(True)
    p.click("#urgent")
    p.click("[data-danger=other]")
    p.get_by_text(s(content, "unsent")).wait_for()
    go_online(p)
    wait_empty(p)
    assert len(stored_reports(base)) == 1


def test_tamil_offline_layout_at_360(browser, base, content):
    p = phone(browser, base, "ta", 360, 640, query=QUERY)
    ready(p)
    sample(p, content, "rail-no-cooling", "ta")
    p.context.set_offline(True)
    p.click("#actions .btn")
    p.get_by_text(s(content, "offline_pick", "ta")).wait_for()
    pick(p, content, lang="ta")
    p.get_by_text(s(content, "unsent", "ta")).wait_for()
    assert p.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
    small = p.evaluate("""() => [...document.querySelectorAll('button, select, textarea')]
      .filter(e => e.offsetParent !== null && e.getBoundingClientRect().height < 47.5).map(e => e.textContent.slice(0, 20))""")
    assert not small, small
    assert p.evaluate("window.__cls") < 0.05


FULL = """
window.__full = false;
const realSet = Storage.prototype.setItem;
Storage.prototype.setItem = function (k, v) { if (window.__full && String(k).endsWith('outbox')) throw new Error('quota'); return realSet.call(this, k, v); };
"""


def queue_offline(p, content, card_id, lang="en"):
    """Queue one normal report while offline and return to an empty Report screen."""
    write_and_send(p, content, card_id, lang)
    p.get_by_text(s(content, "offline_pick", lang)).wait_for()
    pick(p, content, card_id, lang)
    p.get_by_text(s(content, "unsent", lang)).wait_for()
    p.locator(".tab").nth(1).click()
    p.locator(".tab").nth(0).click()
    p.wait_for_selector("textarea")


def test_a_500_on_one_item_does_not_block_the_next(browser, base, content):
    p = phone(browser, base, "en", query=QUERY)
    ready(p)
    p.context.set_offline(True)
    queue_offline(p, content, "rail-no-cooling")
    queue_offline(p, content, "rail-no-water")
    assert len(queued(p)) == 2
    first = queued(p)[0]["client_id"]

    def handler(route):
        if json.loads(route.request.post_data)["client_id"] == first:
            route.fulfill(status=500, content_type="application/json", body='{"detail":"x"}')
        else:
            route.continue_()

    p.route("**/api/reports", handler)
    go_online(p)
    p.wait_for_function("(k) => JSON.parse(localStorage.getItem(k) || '[]').length === 1", arg=KEY)
    assert [x["client_id"] for x in queued(p)] == [first]
    assert len(stored_reports(base)) == 1


def test_an_urgent_500_does_not_block_a_normal_item(browser, base, content):
    p = phone(browser, base, "en", query=QUERY)
    ready(p)
    p.context.set_offline(True)
    queue_offline(p, content, "rail-no-cooling")
    p.click("#urgent")
    p.click("[data-danger=other]")
    p.get_by_text(s(content, "unsent")).wait_for()
    assert len(queued(p)) == 2

    def handler(route):
        if json.loads(route.request.post_data)["urgent"]:
            route.fulfill(status=500, content_type="application/json", body='{"detail":"x"}')
        else:
            route.continue_()

    p.route("**/api/reports", handler)
    go_online(p)
    p.wait_for_function("(k) => JSON.parse(localStorage.getItem(k) || '[]').length === 1", arg=KEY)
    assert queued(p)[0]["urgent"] is True
    assert len(stored_reports(base)) == 1


def test_full_storage_keeps_the_new_item_for_this_page(browser, base, content):
    p = phone(browser, base, "en", query=QUERY, init=INIT + FULL)
    ready(p)
    p.context.set_offline(True)
    queue_offline(p, content, "rail-no-cooling")          # stored
    p.evaluate("window.__full = true")
    queue_offline(p, content, "rail-no-water")            # cannot be stored
    assert len(queued(p)) == 1
    p.evaluate("window.__full = false")
    go_online(p)
    p.wait_for_function("(k) => JSON.parse(localStorage.getItem(k) || '[]').length === 0", arg=KEY)
    p.wait_for_function("document.getElementById('outline').hidden || document.getElementById('outline').classList.contains('ok')")
    assert len(stored_reports(base)) == 2


def test_reset_on_demo_clears_queued_reports_in_the_phones(browser, base, content):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    ctx.route("**/api/reports", lambda r: r.abort())
    page.goto(base + "/demo")
    frame = page.frame_locator("iframe").nth(0)
    frame.locator("#urgent").click()
    frame.locator("[data-danger=other]").click()
    frame.get_by_text(s(content, "unsent", "ta")).wait_for()
    assert page.evaluate("JSON.parse(localStorage.getItem('ts:demo-ta:outbox')).length") == 1
    ctx.unroute("**/api/reports")
    page.click("#reset")
    page.wait_for_function("() => localStorage.getItem('ts:demo-ta:outbox') === null || JSON.parse(localStorage.getItem('ts:demo-ta:outbox')).length === 0")
    page.wait_for_timeout(1500)
    assert not stored_reports(base)
    assert page.frame_locator("iframe").nth(0).locator("#outline").is_hidden()


def test_dropped_text_returns_to_an_empty_report_box(browser, base, content):
    for existing, expected in (("", s(content, "sample_rail-no-cooling")), ("my other words", "my other words")):
        p = phone(browser, base, "en", query=QUERY, init=INIT + SLOW_FAIL)
        write_and_send(p, content)
        p.wait_for_selector(".quote")
        pick(p, content)
        p.locator(".tab").nth(1).click()
        p.get_by_text(s(content, "unsent")).wait_for()
        p.locator(".tab").nth(0).click()
        p.fill("textarea", existing)
        p.route("**/api/reports", lambda r: r.fulfill(status=422, content_type="application/json", body='{"detail":"no"}'))
        p.evaluate("window.__fail = false")
        p.evaluate(ONLINE)
        p.get_by_text(s(content, "failed")).wait_for()
        assert p.input_value("textarea") == expected


def test_me_too_made_offline_is_sent_once_later_with_its_age(browser, base, content):
    report(base, rid="p9")
    p = phone(browser, base, "en", query=at_b3("r1"))
    ready(p)
    p.locator(".me-too").wait_for()
    sent = []
    p.on("request", lambda r: r.url.endswith("/api/reports") and sent.append(json.loads(r.post_data)))
    p.context.set_offline(True)
    p.locator(".me-too").click()
    p.get_by_text(s(content, "unsent")).wait_for()
    assert len(queued(p)) == 1 and queued(p)[0]["text"] == "" and queued(p)[0]["card_id"] == "rail-no-cooling"
    p.get_by_role("button", name=s(content, "retry")).click()             # tapping again must not add a second one
    assert len(queued(p)) == 1
    assert len(stored_reports(base)) == 1
    p.wait_for_timeout(1200)
    sent.clear()
    go_online(p)
    wait_empty(p)
    p.wait_for_selector(".jobview")
    assert len({b["client_id"] for b in sent}) == 1
    assert 1 <= sent[-1]["age_s"] < 60 and "at" not in sent[-1]
    jobs = call(base, "/api/jobs")["jobs"]
    assert len(jobs) == 1 and jobs[0]["people"] == 2 and len(jobs[0]["reports"]) == 2


def test_an_answer_given_offline_is_sent_later(browser, base, content):
    job = report(base, rid="r1")["job_id"]
    staff_says(base, job, "fixed")
    p = phone(browser, base, "en", query=at_b3("r1"))
    p.locator(".asks .mine").click()
    yes = p.get_by_role("button", name=s(content, "yes_fixed"))
    yes.wait_for()
    p.context.set_offline(True)
    yes.click()
    p.get_by_text(s(content, "unsent")).wait_for()
    assert yes.get_attribute("aria-pressed") == "true"
    assert call(base, "/api/jobs")["jobs"][0]["status"] == "fixed"
    go_online(p)
    p.locator(".jobview").get_by_text(s(content, "st_closed")).wait_for()
    assert call(base, "/api/jobs")["jobs"][0]["status"] == "closed"
    assert p.locator("#outline").is_hidden()


def test_home_opened_offline_still_lists_the_last_known_problem(browser, base, content):
    report(base, rid="p9")
    p = phone(browser, base, "hi", query=at_b3("r1"))
    ready(p)
    p.locator(".me-too").wait_for()
    p.context.set_offline(True)
    p.reload()
    p.locator(".near .problem").wait_for()
    assert p.locator("#text").is_visible() and p.locator(".me-too").is_visible()


def test_offline_picture_requires_confirmation_and_retries_once(browser, base, content):
    p = phone(browser, base, "en", query=QUERY)
    ready(p)
    p.context.set_offline(True)
    pic = p.locator(".pic[data-card='rail-dirty-toilet']")
    pic.click()
    assert queued(p) == []
    p.click("#actions .btn.left")
    p.get_by_text(s(content, "unsent")).wait_for()
    assert p.locator("#actions .retry").count() == 1
    assert [(x["card_id"], x["text"], x["urgent"]) for x in queued(p)] == [("rail-dirty-toilet", "", False)]
    p.click("#actions .retry")
    p.wait_for_function("() => !document.querySelector('#actions [aria-busy=true]')")
    assert len(queued(p)) == 1
    go_online(p)
    wait_empty(p)
    assert [r["text"] for r in stored_reports(base)] == [""]
