// Home: what needs an answer, what is open in this coach, and the box for something new.
import { api, h } from "./api.js";
import { $, app, boardNames, cardOf, intent, isRail, issue, people, say, setBusy, stateWords, tr } from "./core.js";
import { nameboard } from "./board.js";
import { lamp, signal } from "./signal.js";
import { keepPlace, nav, show } from "./nav.js";
import { offerRetry, outbox, send } from "./sending.js";
import * as coach from "./coach.js";
import * as updates from "./updates.js";

const WAIT_MS = 1200;        // how long the first paint waits for the lists, so the page does not jump
const openJob = (id) => show({ name: "job", id });

export function home(screen) {
  const asks = h("section", { class: "asks", hidden: true });
  const near = h("section", { class: "near", hidden: true }, h("h1", { text: tr(isRail() ? "coach_now" : "flight_now", { unit: app.unit }) }));
  const wait = h("p", { class: "soft", text: "…" });
  const form = compose();
  const rest = h("section", { class: "others", hidden: true });
  screen.append(wait, asks, near, form, rest);
  const rows = new Map();
  const t = nav.count;
  let shown = false;

  const paint = () => {
    if (t !== nav.count || !shown) return;
    const typing = document.activeElement === $("text");       // nothing may push the box away from a typing passenger
    paintNear(near, rows, typing);
    if (typing) return;
    const mine = updates.list();
    const open = mine.filter(updates.needsAnswer);
    list(asks, open, true);
    list(rest, mine.filter((j) => !open.includes(j) && !rows.has(j.job_id)), false);
    form.querySelector("label").textContent = tr(rows.size ? "something_new" : "tell_us");
  };
  const first = () => {
    if (shown || t !== nav.count) return;
    shown = true;
    wait.remove();
    form.hidden = false;
    if (!coach.jobs()) form.after(asks, near);                 // the lists are late: they go below, so the box stays put
    paint();
  };
  const update = () => keepPlace(paint);
  nav.live = () => { if (shown) { update(); coach.load().then(update); } };
  form.hidden = true;
  const ready = Promise.all([coach.load(), updates.poke()]);
  if (coach.jobs()) first();
  setTimeout(first, WAIT_MS);
  ready.then(() => { first(); update(); });
}

function paintNear(near, rows, typing) {
  const jobs = coach.jobs();
  near.hidden = !jobs;                                         // not known: say nothing rather than "no problems"
  if (!jobs) return;
  const ids = new Set(jobs.map((j) => j.job_id));
  if (!typing) for (const [id, row] of rows) if (!ids.has(id)) { row.el.remove(); rows.delete(id); }
  for (const job of jobs) {
    let row = rows.get(job.job_id);
    if (!row && typing) continue;
    if (!row) { row = problem(job); rows.set(job.job_id, row); near.append(row.el); }
    row.paint(job);
  }
  let clear = near.querySelector(".clear");
  if (!rows.size && !clear) near.append(h("p", { class: "soft clear", text: tr("coach_clear") }));
  else if (rows.size && clear) clear.remove();
}

// One open problem: nameboard, signal with words, and "Me too" unless this phone has reported it.
function problem(job) {
  const id = `nb-${job.job_id}`;
  const board = nameboard({ unit: app.unit, names: boardNames(job) });
  board.id = id;
  const light = signal();
  const words = h("span", { class: "state-words" });
  const count = h("span", { class: "count" });
  const facts = h("div", { class: "facts" }, light.el, h("div", {}, words, count));
  const open = h("button", { class: "open-job", type: "button", "aria-describedby": id, onclick: () => openJob(job.job_id) });
  const btn = h("button", { class: "btn me-too", type: "button", text: tr("me_too"), "aria-describedby": id,
    onclick: (e) => send(intent("", job.card_id, false), e.currentTarget) });
  const el = h("article", { class: "problem" }, board, facts, btn);
  const waiting = outbox.items().find((x) => x.text === "" && x.card_id === job.card_id && x.unit === app.unit && x.trip_id === app.tripId);
  if (waiting) offerRetry(btn, (b) => send(waiting, b));
  return { el, paint(now) {
    const mine = updates.get(now.job_id);
    const j = mine || now;
    light.set(j.status);
    if (words.textContent !== stateWords(j)) words.textContent = stateWords(j);
    if (count.textContent !== people(j.people)) count.textContent = people(j.people);
    if (mine && !open.isConnected) { facts.replaceWith(open); open.append(facts); btn.remove(); el.querySelector(".retry")?.remove(); }
  } };
}

// Compact rows for this phone's own reports: lamp, state or question, and which problem it is.
function list(box, jobs, asking) {
  box.hidden = !jobs.length;
  const sig = JSON.stringify(jobs.map((j) => [j.job_id, j.status, j.reopened]));
  if (box.dataset.sig === sig) return;
  box.dataset.sig = sig;
  box.replaceChildren(h("h2", { text: tr("your_reports") }), ...jobs.map((j) =>
    h("button", { class: "mine", type: "button", onclick: () => openJob(j.job_id) },
      h("span", { class: "dot" }, lamp(j.status)),
      h("span", {}, h("b", { text: asking ? tr("is_it_fixed") : stateWords(j) }), h("span", { text: `${j.unit}, ${issue(j)}` })))));
}

function compose() {
  const box = h("textarea", { class: "field", id: "text", rows: "3", maxlength: "500", placeholder: tr("placeholder"),
    oninput: (e) => { app.draft.text = e.target.value; } });
  box.value = app.draft.text;
  const mode = isRail() ? "rail" : "air";
  const samples = app.C.cards.filter((c) => c.mode === mode && app.C.strings["sample_" + c.id]);
  const go = h("button", { class: "btn", type: "button", text: tr("send"), onclick: (e) => suggest(e.currentTarget, box) });
  return h("section", { class: "compose" },
    h("h2", {}, h("label", { for: "text", text: tr("tell_us") })), box, h("div", { id: "actions" }, go),
    h("div", { class: "samples" }, samples.map((c) => h("button", { class: "sample", type: "button",
      onclick: () => { box.value = app.draft.text = say(app.C.strings["sample_" + c.id]); box.focus(); } },
      h("span", { class: "tag", text: tr("sample") }), " ", h("span", { class: "lbl", text: say(c.label) })))));
}

async function suggest(btn, box) {
  if (nav.sending) return;
  const text = app.draft.text;
  if (!text.trim()) { box.focus(); return; }
  nav.sending = true;
  const t = nav.count;
  setBusy(btn, true);
  try {
    const s = await api("/api/suggest", { trip_id: app.tripId, unit: app.unit, text }, nav.signal);
    if (t === nav.count) show({ name: s.ask_urgent ? "urgentq" : "choose", s });
  } catch (e) {
    if (t !== nav.count) return;
    // No answer (offline, slow, down): the passenger picks from the full list; the report still goes out later.
    show({ name: "choose", s: { text, sure: true, ask_urgent: false, suggestions: [] }, all: true, offline: e.status !== 503 });
  }
}
