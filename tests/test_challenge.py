"""The published challenge can be verified offline and in the shipped browser ranker."""
import base64
import csv
import json

import pytest

from app.content import load_content
from evaluation import ROOT
from evaluation.challenge import SAVED, breakdown, compare_api, evaluate, inputs, read_capture, summary
from evaluation.overlap import find_overlaps, tuning_texts
from tests.test_pages import browser, call, ctx, site  # noqa: F401

pytestmark = pytest.mark.xdist_group("pages")


@pytest.fixture(scope="module")
def evidence():
    rows, _ = inputs()
    predictions, vectors, _ = read_capture(SAVED, rows)
    return rows, predictions, vectors


def test_reproduce_scores_and_breakdowns():
    cases = evaluate()
    scores = breakdown(cases)
    assert compare_api(cases) == {"top": [], "sure": ["C123"], "ask_urgent": []}
    expected = json.loads((SAVED / "scores.json").read_text(encoding="utf-8"))
    assert scores == expected
    assert summary(cases[::-1]) == scores["overall"]
    assert [(d["in_scope"], d["unrelated"]) for d in scores["language"].values()] == [(22, 4)] * 7
    assert sum(d["top1"] for d in scores["mode"].values()) == scores["overall"]["top1"]
    # 21 pairs of language labels for each of nine non-urgent issues per mode.
    pairs = scores["overall"]["cross_language_pairs"]
    assert pairs["recall"]["total"] == 2 * 9 * 21
    assert pairs["pairs"] == 2 * 9 * 9 * 21


def test_challenge_is_separate_from_examples_and_replay(evidence, site):
    rows, _, _ = evidence
    content = load_content()
    phrases = [s for card in content.cards.values() for s in card["examples"]] + content.card_decoys
    replay = json.loads((site["dir"] / "data.json").read_text(encoding="utf-8"))
    phrases.extend(s for mode in replay["suggest"].values() for s in mode)
    with (ROOT / "evaluation/added-issue.csv").open(encoding="utf-8", newline="") as f:
        phrases.extend(r["text"] for r in csv.DictReader(f))
    for filename in ("live-results.json", "live-coverage.json"):
        records = json.loads((ROOT / "evaluation" / filename).read_text(encoding="utf-8"))
        phrases.extend(r["text"] for r in records["cases"])
    assert not find_overlaps([r["text"] for r in rows], list(dict.fromkeys(phrases + tuning_texts())))


def test_browser_and_python_agree_on_every_frozen_report(ctx, evidence):
    rows, predictions, vectors = evidence
    p = ctx.open("passenger.html")
    p.wait_for_selector("#text")
    actual = p.evaluate("""async ({modes, data}) => {
        const {createRanker} = await import('./rank.js');
        const meta = await (await fetch('./index.json')).json();
        const raw = await (await fetch('./index.f32')).arrayBuffer();
        const cards = (await (await fetch('./pages-content.json')).json()).cards;
        const ranker = createRanker(meta, new Float32Array(raw));
        const q = new Float32Array(Uint8Array.from(atob(data), c => c.charCodeAt(0)).buffer);
        return modes.map((mode, i) => {
            const v = q.subarray(i * meta.dimension, (i + 1) * meta.dimension);
            const r = ranker.report(v, mode, cards);
            return [r.suggestions.map(s => s.card_id), r.sure, r.ask_urgent, r.suggestions.map(s => s.score)];
        });
    }""", {"modes": [r["mode"] for r in rows], "data": base64.b64encode(vectors.tobytes()).decode()})
    for row, (ids, sure, urgent, scores) in zip(predictions, actual, strict=True):
        assert (ids, sure, urgent) == (row["top"], row["sure"], row["ask_urgent"]), row["id"]
        assert scores == pytest.approx(row["scores"], abs=0.00006), row["id"]
    assert not p.watch.bad and not p.watch.errors


@pytest.mark.parametrize("case,lang", [("C002", "hi"), ("C060", "te")])
def test_passenger_can_correct_a_real_first_choice_miss(ctx, evidence, case, lang):
    rows, predictions, vectors = evidence
    i = next(i for i, r in enumerate(rows) if r["id"] == case)
    row, pred = rows[i], predictions[i]
    assert pred["top"][1] == row["issue"] and not pred["ask_urgent"]

    # Exercise the real UI, matching code and queue. Substitute only the GPU network response.
    def respond(route):
        request = route.request
        headers = {"access-control-allow-origin": "*", "access-control-allow-headers": "content-type",
                   "access-control-allow-methods": "POST,GET,OPTIONS"}
        if request.method == "OPTIONS":
            return route.fulfill(status=200, headers=headers)
        if request.method == "POST":
            assert request.post_data_json["data"] == [row["text"], "report"]
            return route.fulfill(json={"event_id": case}, headers=headers)
        return route.fulfill(body="event: complete\ndata: " + json.dumps([vectors[i].tolist()]) + "\n\n",
                             content_type="text/event-stream", headers=headers)

    ctx.route("https://itikelabhaskar-travelsathi.hf.space/gradio_api/call/embed**", respond)
    p = ctx.open(f"passenger.html?live=space&lang={lang}")
    p.fill("#text", row["text"])
    p.click("#actions button")
    p.wait_for_selector("#actions .pick")
    assert not call(p, "/api/jobs")["body"]["jobs"]
    assert p.locator("#urgent").is_visible()
    p.locator("#actions .pick").nth(1).click()
    if case == "C060":
        assert p.locator(".call").get_attribute("href") == "tel:139"
    p.wait_for_selector(".jobview")
    jobs = call(p, "/api/jobs")["body"]["jobs"]
    assert len(jobs) == 1
    job = jobs[0]
    card = load_content().cards[row["issue"]]
    assert (job["card_id"], job["desk"], job["urgent"]) == (row["issue"], card["desk"], card["urgent"])
    desk = ctx.open("desk.html?screen=queue&officer=S-TTE-1")
    desk.wait_for_selector(".rw .gist")
    assert card["label"]["en"] in desk.inner_text(".rw .gist")
    if case == "C002":
        assert "too cold" not in desk.inner_text(".rw .txt")
        desk.click(".why-btn")
        desk.wait_for_selector(".why .scores")
        assert "Passenger chose" in desk.inner_text(".why")
        assert "too cold" in desk.inner_text(".why .scores")
    assert not p.watch.errors and not desk.watch.errors
