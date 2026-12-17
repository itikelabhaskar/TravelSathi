// Home: requests for confirmation, reports nearby, free text, shortcuts and past reports.
import { api, h } from "./api.js";
import { cleanText } from "./privacy.js";
import { $, app, cardOf, intent, isRail, issue, people, place, replay, say, setBusy, stateWords, tr } from "./core.js";
import { cardIcon, disc, icon, PICTURES } from "./icons.js";
import { steps, statusIcon } from "./steps.js";
import { keepPlace, nav, show } from "./nav.js";
import { offerRetry, outbox, send } from "./sending.js";
import { goUrgent } from "./urgent.js";
import * as coach from "./coach.js";
import * as updates from "./updates.js";

const WAIT_MS = 1200;        // how long the first paint waits for the lists, so the page does not jump
const openJob = (id) => show({ name: "job", id });

export function home(screen) {
  const asks = h("section", { class: "asks", hidden: true });
  const jump = h("button", { class: "jump", type: "button", hidden: true, text: tr("something_new"),
    onclick: () => {
      $("text").focus({ preventScroll: true });
      form.scrollIntoView({ block: "start" });
    } });
  const near = h("section", { class: "near", hidden: true }, h("div", { class: "near-title" },
    h("h2", { class: "label", text: tr(isRail() ? "coach_now" : "flight_now", { unit: app.unit }) }), jump));
  const wait = h("p", { class: "soft", text: "…" });
  const pics = pictures();
  const form = h("div", { class: "fresh" }, compose(), pics);
  const rest = h("section", { class: "others", hidden: true });
  screen.append(wait, asks, near, form, rest);
  const rows = new Map();
  const t = nav.count;
  let shown = false;
  let late = false;

  const paint = () => {
    if (t !== nav.count || !shown) return;
    const typing = document.activeElement === $("text");       // nothing may push the box away from a typing passenger
    paintNear(near, rows, typing);
    if (typing) return;
    jump.hidden = rows.size < 2;
    const mine = updates.list();
    const open = mine.filter(updates.needsAnswer);
    list(asks, open, true);
    list(rest, mine.filter((j) => !open.includes(j) && !rows.has(j.job_id)), false);
    if (!late) pics.querySelector("h2").textContent = tr(rows.size ? "something_new" : "tell_us");
  };
  const first = () => {
    if (shown || t !== nav.count) return;
    shown = true;
    wait.remove();
    form.hidden = false;
    if (!coach.jobs()) { late = true; form.after(asks, near); }  // the lists are late: they go below, so the box stays put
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
  near.hidden = !jobs?.length;                                         // not known: say nothing rather than "no problems"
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

// A status with its icon and words; the colour comes from data-s. Its tooltip says what the state means.
function status() {
  const ic = h("span", { class: "si" });
  const words = h("span", { class: "state-words" });
  const el = h("span", { class: "stat", tabindex: "0" }, ic, words);
  return { el, set(j) {
    const s = j.status === "open" && j.reopened ? "reopened" : j.status;
    if (el.dataset.s === s && words.textContent === stateWords(j)) return;
    el.dataset.s = s;
    ic.replaceChildren(icon(statusIcon(j)));
    words.textContent = stateWords(j);
    el.dataset.tip = s === "reopened" ? tr("st_reopened") : tr(`tip_${{ open: "sent", accepted: "coming", fixed: "fixed", closed: "done" }[s]}`);
  } };
}

const counter = () => h("span", { class: "count", tabindex: "0", "data-tip": tr("tip_people") });

// One open problem in this coach: its picture and name, state and count, and "Me too" unless this phone has reported it.
function problem(job) {
  const id = `nb-${job.job_id}`;
  const stat = status();
  const count = counter();
  const info = h("div", { class: "info" }, h("h3", { class: "issue", id, text: issue(job) }), h("div", { class: "facts" }, stat.el, count));
  const open = h("button", { class: "open-job", type: "button", "aria-describedby": id, onclick: () => openJob(job.job_id) });
  const btn = h("button", { class: "btn me-too", type: "button", "aria-describedby": id, "data-tip": tr("tip_me_too"),
    onclick: (e) => send(intent("", job.card_id, false), e.currentTarget) }, icon("check"), h("span", { text: tr("me_too") }));
  const el = h("article", { class: "problem" }, disc(cardIcon(job.card_id)), info, btn);
  const waiting = outbox.items().find((x) => x.text === "" && x.card_id === job.card_id && x.unit === app.unit && x.trip_id === app.tripId);
  if (waiting) offerRetry(btn, (b) => send(waiting, b));
  const saved = h("p", { class: "soft answered", role: "status", hidden: true, text: tr("answer_wait") });
  let strip = null;                                            // this phone's own report also shows its four steps
  return { el, paint(now) {
    const mine = updates.get(now.job_id);
    const j = mine || now;
    stat.set(j);
    if (mine && !strip) { strip = steps(true); el.append(strip.el, saved); }
    const answer = mine && mine.status === "fixed" ? updates.myAnswer(mine) : null;
    saved.hidden = answer == null;
    if (answer != null) saved.textContent = tr(answer ? "answer_wait" : "thanks_answer");
    if (strip) { strip.set(j); strip.el.hidden = updates.needsAnswer(j); }   // the question above already shows it
    const n = people(j.people);
    if (count.textContent !== n) count.replaceChildren(icon("people"), n);
    if (mine && !open.isConnected) {
      info.replaceWith(open);
      open.append(info, icon("chev", "ic chev"));
      btn.remove();
      el.querySelector(".retry")?.remove();
    }
  } };
}

// This phone's own reports: picture, question or state, the strip, and on a fixed job the two answers right here.
function list(box, jobs, asking) {
  box.hidden = !jobs.length;
  const sig = JSON.stringify([app.lang, jobs.map((j) => [j.job_id, j.status, j.reopened, updates.myAnswer(j)])]);
  if (box.dataset.sig === sig) return;
  box.dataset.sig = sig;
  box.replaceChildren(h("h2", { class: "label", text: tr("your_reports") }), ...jobs.map((j) => {
    const strip = steps(true);
    strip.set(j);
    const where = `${isRail(j.trip_id) ? tr("coach") + " " : ""}${place(j.unit)}, ${issue(j)}`;
    return h("article", { class: asking ? "report asking" : "report" },
      h("button", { class: "mine", type: "button", onclick: () => openJob(j.job_id) },
        disc(cardIcon(j.card_id, j.urgent)),
        h("span", { class: "txt" }, h("b", { text: asking ? tr("is_it_fixed") : stateWords(j) }), h("span", { class: "sub", text: where })),
        icon("chev", "ic chev")),
      strip.el,
      j.status === "fixed" && updates.myAnswer(j) != null && h("p", { class: "soft answered", role: "status", text: tr(updates.myAnswer(j) ? "answer_wait" : "thanks_answer") }),
      asking && h("div", { class: "two thumbs" },
        h("button", { class: "btn thumb yes", type: "button", "data-fixed": "true", onclick: () => updates.answer(j.job_id, true) },
          icon("up"), h("span", { text: tr("yes_fixed") })),
        h("button", { class: "btn thumb no", type: "button", "data-fixed": "false", onclick: () => updates.answer(j.job_id, false) },
          icon("down"), h("span", { text: tr("still_broken") }))));
  }));
}

// A shortcut opens a confirmation. Urgent help remains one tap away.
function pictures() {
  const mode = isRail() ? "rail" : "air";
  const shown = PICTURES.map((p) => [p, p[mode] && cardOf(p[mode])]).filter(([, card]) => card);
  const tap = (card) => () => {
    if (card.urgent) { goUrgent(intent(app.draft.text.trim() || say(card.label), card.id, true)); return; }
    if (nav.sending) return;
    show({ name: "choose", shortcut: true,
      s: { text: cleanText(app.draft.text), sure: true, suggestions: [{ card_id: card.id }] } });
  };
  const pic = ([p, card]) => h("button", { class: card.urgent ? "pic urgent" : "pic", type: "button", "data-card": card.id,
    "data-tip": say(card.label), "aria-label": `${tr(`pic_${p.key}`)}: ${say(card.label)}`, onclick: tap(card) },
    h("span", { class: "disc", "aria-hidden": "true" }, icon(p.icon)),
    h("b", { text: tr(`pic_${p.key}`) }));
  const other = h("button", { class: "btn ghost else", type: "button", "data-tip": tr("tip_more"), onclick: () => show({ name: "cards" }) },
    icon("more", "ic dots"), h("span", { text: tr("something_else") }), icon("chev", "ic chev"));
  return h("section", { class: "pictures" }, h("h2", { text: tr("tell_us") }), h("div", { class: "pics" }, shown.map(pic)), other);
}

// Every card of this trip's mode as a picture row, for "Something else".
export function cards(screen) {
  const mode = isRail() ? "rail" : "air";
  const spot = h("div", { class: "pics-msg", "aria-live": "polite" });
  const row = (c) => h("button", { class: c.urgent ? "btn ghost left card-row urgent" : "btn ghost left card-row", type: "button",
    onclick: (e) => (c.urgent ? goUrgent(intent(app.draft.text.trim() || say(c.label), c.id, true))
      : send(intent("", c.id, false), e.currentTarget, { spot })) },
    disc(cardIcon(c.id), "disc sm"), h("span", { text: say(c.label) }), c.urgent && icon("danger", "ic warn"));
  screen.append(h("h1", { text: tr("something_else") }),
    h("div", { class: "more cards" }, app.C.cards.filter((c) => c.mode === mode).map(row)), spot,
    h("button", { class: "btn quiet", type: "button", text: tr("or_write"), onclick: () => { history.back(); } }));
}

function compose() {
  const box = h("textarea", { class: "field", id: "text", rows: "3", maxlength: "500", placeholder: tr("placeholder"),
    oninput: (e) => { app.draft.text = e.target.value; } });
  box.value = app.draft.text;
  const mode = isRail() ? "rail" : "air";
  const samples = app.C.cards.filter((c) => c.mode === mode && app.C.strings["sample_" + c.id]);
  const go = h("button", { class: "btn", type: "button", onclick: (e) => suggest(e.currentTarget, box) }, h("span", { text: tr("find_issue") }), icon("send"));
  return h("section", { class: "compose" },
    h("h1", {}, h("label", { for: "text", text: tr("check_issue") })),
    h("p", { class: "hint", "data-source-hint": "1",
      "data-replay": tr("replay_note"), "data-live": tr("private_hint"),
      text: tr(replay && !window.TSPages?.live?.active ? "replay_note" : "private_hint") }),
    h("div", { class: "composer" }, box, h("div", { id: "actions" }, go)),
    h("div", { class: "samples" }, h("span", { text: tr("short_example") }), samples.map((c) => h("button", { class: "sample", type: "button",
      onclick: () => { box.value = app.draft.text = say(app.C.strings["sample_" + c.id]); box.focus(); } },
      h("span", { class: "lbl", text: say(c.label) })))));
}

async function suggest(btn, box) {
  if (nav.sending) return;
  const text = cleanText(app.draft.text);
  if (!text.trim()) {
    const bar = btn.closest(".composer");
    if (!bar.nextElementSibling.matches(".empty-note")) bar.after(h("p", { class: "hint empty-note", role: "status", text: tr("write_first") }));
    box.focus();
    return;
  }
  nav.sending = true;
  const t = nav.count;
  setBusy(btn, true);
  // Compact the ticket on tap. Slow model responses must not move the next screen.
  $("app").dataset.screen = "matching";
  try {
    const s = await api("/api/suggest", { trip_id: app.tripId, unit: app.unit, text }, nav.signal);
    if (t !== nav.count) return;
    const manual = replay && !s.suggestions.length;
    const weak = !manual && !s.ask_urgent && !s.sure && !s.suggestions.some(x => x.score > 0);
    show({ name: s.ask_urgent ? "urgentq" : "choose", s, all: manual, manual, weak });
  } catch (e) {
    if (t !== nav.count) return;
    // No answer (offline, slow, down): the passenger picks from the full list; the report still goes out later.
    show({ name: "choose", s: { text, sure: true, ask_urgent: false, suggestions: [] }, all: true, offline: e.status !== 503 });
  }
}
