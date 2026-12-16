// Crew phone at /rail/crew: pick yourself, see only your trip's jobs, Accept and Fixed, alerts when something new arrives.
import { api, h } from "./api.js";
import { DESKS, TEXT } from "./staff-text.js";
import { CREW } from "./crew-text.js";
import { STATUS_ICON, icon, jobIcon } from "./crew-icons.js";
import { askPermission, beep, buzz, canNotify, notify, permission, registerWorker, setupUnlock } from "./crew-alert.js";

const LANGS = [["en", "EN"], ["hi", "हिं"], ["ta", "தமி"], ["te", "తెలు"]];
const POLL_MS = 10000;
const KEY = "ts-crew:";
const store = {
  get(k) { try { return localStorage.getItem(KEY + k); } catch { return null; } },
  set(k, v) { try { v == null ? localStorage.removeItem(KEY + k) : localStorage.setItem(KEY + k, v); } catch { /* storage blocked */ } },
};

const S = { content: null, staff: [], me: null, lang: "en", allDesks: false, jobs: [], rows: new Map(), seen: null, offline: false, bannerTimer: 0 };
const app = document.getElementById("app");
const bannerEl = document.getElementById("banner");

const say = (dict, lang = S.lang) => (dict && (dict[lang] || dict.en)) || "";
const T = (key, vars) => {
  let s = say(CREW[key] || TEXT[key]);
  for (const [k, v] of Object.entries(vars || {})) s = s.replaceAll(`{${k}}`, String(v));
  return s;
};
const card = (id) => id && S.content.cards.find((c) => c.id === id);
const what = (job) => (card(job.card_id) ? say(card(job.card_id).label) : job.urgent ? S.content.strings.urgent_button && say(S.content.strings.urgent_button) : T("no_card"));
const whatEn = (job) => (card(job.card_id) ? card(job.card_id).label.en : "");
const deskName = (id) => (DESKS[id] && DESKS[id][S.lang]) || S.content.desks[id] || id;
const again = (j) => j.reopened > 0 && (j.status === "open" || j.status === "accepted");
const live = (j) => j.status !== "closed";

// ---- ordering: urgent, reopened, overdue, most people, longest wait; finished jobs last
export function rank(j) {
  return [j.status === "fixed" ? 1 : 0, j.urgent ? 0 : 1, again(j) ? 0 : 1, j.overdue ? 0 : 1, -j.people, j.first_at];
}
const cmp = (a, b) => {
  const x = rank(a), y = rank(b);
  for (let i = 0; i < x.length; i++) if (x[i] !== y[i]) return x[i] < y[i] ? -1 : 1;
  return a.id - b.id;
};

function mine() {
  return S.jobs.filter((j) => j.trip_id === S.me.trip_id && live(j) && (S.allDesks || j.desk === S.me.desk || j.urgent)).sort((a, b) => {
    if (S.allDesks && (a.desk === S.me.desk) !== (b.desk === S.me.desk) && a.status !== "fixed" && b.status !== "fixed") return a.desk === S.me.desk ? -1 : 1;
    return cmp(a, b);
  });
}

// ---- time left
function timeLeft(j) {
  if (j.status === "fixed" || !j.due_at) return null;
  const mins = Math.ceil((Date.parse(j.due_at) - Date.now()) / 60000);
  if (j.overdue || mins < 0) return { late: true, text: mins < 0 ? T("late_by", { n: -mins }) : T("late") };
  return { late: false, text: mins >= 60 ? T("left_h", { h: Math.floor(mins / 60), m: mins % 60 }) : T("left_min", { n: mins }) };
}

// ---- header
function langButtons() {
  return h("div", { class: "langs", role: "group", "aria-label": T("language") }, LANGS.map(([code, label]) =>
    h("button", { class: "lang", type: "button", lang: code, "aria-pressed": String(code === S.lang), text: label, onclick: () => setLang(code) })));
}

function setLang(code) {
  S.lang = code;
  store.set("lang", code);
  document.documentElement.lang = code;
  render();
}

// ---- picker
function renderPicker() {
  const people = S.staff.filter((p) => p.trip_id);
  app.replaceChildren(h("section", { class: "pick" },
    langButtons(),
    h("h1", { text: T("pick_title") }), h("p", { class: "hint", text: T("pick_hint") }),
    h("div", { class: "who-list" }, people.map((p) => {
      const trip = S.content.trips[p.trip_id];
      return h("button", { class: "who-btn", type: "button", "data-staff": p.id, onclick: () => choose(p) },
        h("b", { text: p.name }), h("span", { text: p.role === deskName(p.desk) ? p.role : [p.role, deskName(p.desk)].join(" · ") }), h("span", { text: trip ? `${trip.name}, ${trip.date}` : p.trip_id }));
    }))));
}

function choose(p) {
  S.me = p;
  store.set("staff", p.id);
  S.seen = null;                  // a new person gets a fresh baseline, so old jobs do not all alert
  render();
  poll(true);
}

// ---- alerts button and note
function alertsBlock() {
  if (!canNotify()) return null;
  const p = permission();
  if (p === "granted") return h("p", { class: "alert-note" }, icon("bell"), T("alerts_on"));
  if (p === "denied") return h("p", { class: "alert-note", text: T("alerts_blocked") });
  return h("button", { class: "alerts", id: "alerts", type: "button", onclick: async () => { await askPermission(); render(); } }, icon("bell"), T("alerts_btn"));
}

// ---- main screen
function renderMain() {
  const trip = S.content.trips[S.me.trip_id];
  S.rows.clear();
  app.replaceChildren(
    h("header", { class: "top" },
      h("div", { class: "who" },
        h("div", {}, h("h1", { text: S.me.name }), h("p", { class: "sub", text: `${S.me.role}, ${deskName(S.me.desk)}` }), h("p", { class: "sub", text: trip ? `${trip.name}, ${trip.date}` : "" })),
        h("button", { class: "link", id: "change", type: "button", text: T("change"), onclick: () => { S.me = null; store.set("staff", null); render(); } })),
      langButtons(),
      h("div", { class: "bar" },
        h("div", { class: "seg", role: "group" },
          h("button", { type: "button", id: "seg-mine", "aria-pressed": String(!S.allDesks), text: T("my_desk"), onclick: () => setDesks(false) }),
          h("button", { type: "button", id: "seg-all", "aria-pressed": String(S.allDesks), text: T("all_desks"), onclick: () => setDesks(true) })),
        alertsBlock()),
      h("p", { class: "net", id: "net", hidden: !S.offline, text: T("offline") })),
    h("div", { class: "list", id: "list" }));
  paintList(false);
}

function setDesks(all) { S.allDesks = all; store.set("desks", all ? "all" : "mine"); render(); }

// ---- a job card; built once, then patched
function makeRow(job, fresh) {
  const r = { id: job.id, sig: "" };
  r.mark = h("div", { class: "marks" });
  r.disc = h("div", { class: "disc" });
  r.coach = h("p", { class: "coach" });
  r.what = h("h2", { class: "what" });
  r.timer = h("span", { class: "timer right", tabindex: "0" });
  r.people = h("span", { class: "fact", tabindex: "0" });
  r.state = h("span", { class: "fact st", tabindex: "0" });
  r.said = h("div", { class: "said" });
  r.wait = h("p", { class: "waiting" });
  r.accept = h("button", { class: "pill", type: "button", onclick: (e) => act(r, "accepted", e.currentTarget) });
  r.fixed = h("button", { class: "pill ghost", type: "button", onclick: (e) => act(r, "fixed", e.currentTarget) });
  r.btns = h("div", { class: "btns" }, r.accept, r.fixed);
  r.el = h("article", { class: "job" + (fresh ? " fresh" : ""), "data-job": String(job.id) },
    r.mark, h("div", { class: "head" }, r.disc, h("div", { class: "hd" }, r.coach, r.what), r.timer),
    h("div", { class: "facts" }, r.people, r.state), r.said, r.wait, r.btns);
  return r;
}

async function act(r, status, btn) {
  btn.setAttribute("aria-busy", "true");
  try { await api(`/api/jobs/${r.id}/status`, { status }); } catch { /* the next poll shows the truth */ }
  btn.removeAttribute("aria-busy");
  poll(true);
}

const setText = (el, s) => { if (el.textContent !== s) el.textContent = s; };
const tip = (el, text) => el.setAttribute("data-tip", text);

function patchRow(r, job) {
  const left = timeLeft(job);
  const sig = JSON.stringify([job.status, job.people, job.urgent, job.reopened, job.reports.length, job.yes, job.no, left && left.text, S.lang, job.desk]);
  if (sig === r.sig) return;
  r.sig = sig;
  const el = r.el;
  const isAgain = again(job);
  el.dataset.status = job.status;
  el.classList.toggle("urgent", job.urgent && job.status !== "fixed");
  el.classList.toggle("again", isAgain);
  el.classList.toggle("done", job.status === "fixed");
  const marks = [];
  if (isAgain) marks.push(h("span", { class: "mark" }, icon("again"), T("still_broken")));
  if (job.urgent && job.status !== "fixed") marks.push(h("span", { class: "mark ur", "data-tip": T("tip_urgent"), tabindex: "0" }, icon("alert"), T("urgent")));
  r.mark.replaceChildren(...marks);
  r.mark.hidden = !marks.length;
  r.disc.replaceChildren(jobIcon(job));
  setText(r.coach, T("coach", { unit: job.unit }).toUpperCase());
  setText(r.what, what(job));
  r.timer.replaceChildren();
  r.timer.hidden = !left;
  if (left) {
    r.timer.className = "timer right" + (left.late ? " late" : "");
    r.timer.append(icon("timer"), left.text);
    tip(r.timer, left.late ? T("tip_late") : T("tip_time"));
  }
  r.people.replaceChildren(icon("person"), job.people === 1 ? T("people_one") : T("people_many", { n: job.people }));
  tip(r.people, T("tip_people"));
  r.state.replaceChildren(icon(STATUS_ICON[job.status] || "dot"), T(job.status === "open" ? "open" : job.status));
  tip(r.state, T("tip_" + job.status));
  paintSaid(r, job);
  r.wait.hidden = job.status !== "fixed";
  setText(r.wait, job.status === "fixed" ? T("waiting", { yes: job.yes, no: job.no }) : "");
  setText(r.accept, T("accept"));
  setText(r.fixed, T("fixed"));
  r.accept.hidden = job.status !== "open";
  r.btns.hidden = job.status === "fixed";
  r.fixed.classList.toggle("ghost", job.status === "open");
}

// The passengers' own words, then the English gist (the card's English name) when they did not write English.
function paintSaid(r, job) {
  const reps = job.reports;
  const shown = reps.slice(-3);
  const kids = [];
  for (const rep of shown) {
    if (rep.text) {
      kids.push(h("div", { class: "q" }, h("blockquote", { lang: rep.lang, text: `“${rep.text}”` }),
        rep.lang !== "en" && whatEn(job) ? h("p", { class: "gist" }, h("b", { text: T("in_english") + ": " }), whatEn(job)) : null));
    } else {
      kids.push(h("div", { class: "q pic" }, h("blockquote", { text: T("picture_only") })));
    }
  }
  if (reps.length > shown.length) kids.push(h("p", { class: "gist", text: T("more_quotes", { n: reps.length - shown.length }) }));
  r.said.replaceChildren(...kids);
  r.said.hidden = !kids.length;
}

function paintList(animateNew) {
  const list = document.getElementById("list");
  if (!list) return;
  const jobs = mine();
  const ids = new Set(jobs.map((j) => j.id));
  for (const [id, r] of S.rows) if (!ids.has(id)) { r.el.remove(); S.rows.delete(id); }
  let prev = null;
  for (const job of jobs) {
    let r = S.rows.get(job.id);
    if (!r) { r = makeRow(job, animateNew && S.seen && !S.seen.has(job.id)); S.rows.set(job.id, r); }
    patchRow(r, job);
    const want = prev ? prev.el.nextElementSibling : list.firstElementChild;
    if (want !== r.el) list.insertBefore(r.el, want);
    prev = r;
  }
  let empty = document.getElementById("empty");
  if (!jobs.length && !empty) list.append(h("p", { class: "empty", id: "empty", text: T("no_jobs") }));
  else if (jobs.length && empty) empty.remove();
  else if (empty) setText(empty, T("no_jobs"));
}

function render() {
  document.documentElement.lang = S.lang;
  document.title = "TravelSathi Crew";
  hideBanner();
  if (!S.me) renderPicker(); else renderMain();
}

// ---- banner
function showBanner(text, urgent) {
  bannerEl.className = "banner in" + (urgent ? " urgent" : "");
  bannerEl.replaceChildren(icon(urgent ? "alert" : "bell"), h("p", { text }), h("button", { type: "button", id: "banner-close", text: T("dismiss"), onclick: hideBanner }));
  bannerEl.hidden = false;
  clearTimeout(S.bannerTimer);
  S.bannerTimer = setTimeout(hideBanner, 15000);
}
function hideBanner() { bannerEl.hidden = true; clearTimeout(S.bannerTimer); }

// ---- what is new since the last poll
function changes(jobs) {
  const out = [];
  const trip = jobs.filter((j) => j.trip_id === S.me.trip_id && live(j));
  if (S.seen) {
    for (const j of trip) {
      const old = S.seen.get(j.id);
      if (!old) out.push({ kind: j.urgent ? "urgent" : "new", job: j });
      else if (j.reopened > old.reopened) out.push({ kind: "again", job: j });
      else if (j.urgent && (!old.urgent || j.reports.length > old.reports)) out.push({ kind: "urgent", job: j });
    }
  }
  S.seen = new Map(trip.map((j) => [j.id, { reopened: j.reopened, urgent: j.urgent, reports: j.reports.length }]));
  return out;
}

async function announce(list) {
  if (!list.length) return;
  const lines = list.map(({ kind, job }) => ({ kind, job, text: T(kind === "new" ? "ban_new" : kind === "again" ? "ban_again" : "ban_urgent", { unit: job.unit, what: what(job) }) }));
  const first = lines[0];
  const extra = lines.length > 1 ? ` (+${lines.length - 1})` : "";
  showBanner(first.text + extra, lines.some((l) => l.kind !== "new"));
  buzz();
  beep();
  for (const l of lines.slice(0, 3)) {
    await notify("TravelSathi", l.text, `job-${l.job.id}-${l.kind}-${l.kind === "urgent" ? l.job.reports.length : l.job.reopened}`);
  }
}

// ---- polling: one setTimeout chain, also while the tab is hidden
let busy = false;
let timer = 0;
async function poll(now) {
  if (busy) return;
  busy = true;
  clearTimeout(timer);
  try {
    if (S.me) {
      let jobs = null;
      try { jobs = (await api("/api/jobs")).jobs; } catch { /* keep the last list */ }
      const was = S.offline;
      S.offline = !jobs;
      if (jobs) {
        const ch = S.me ? changes(jobs) : [];
        S.jobs = jobs;
        paintList(true);
        await announce(ch);
      }
      const net = document.getElementById("net");
      if (net && was !== S.offline) net.hidden = !S.offline;
    }
  } finally {
    busy = false;
    timer = setTimeout(poll, POLL_MS);
  }
}

// ---- long-press tooltips on touch
function setupTips() {
  let hold = 0;
  document.addEventListener("touchstart", (e) => {
    document.querySelectorAll("[data-tip].open").forEach((n) => n.classList.remove("open"));
    const t = e.target.closest && e.target.closest("[data-tip]");
    if (!t) return;
    hold = setTimeout(() => t.classList.add("open"), 450);
  }, { passive: true });
  for (const ev of ["touchend", "touchmove", "touchcancel"]) document.addEventListener(ev, () => clearTimeout(hold), { passive: true });
}

async function start() {
  setupUnlock();
  setupTips();
  registerWorker();
  [S.content, { staff: S.staff }] = await Promise.all([api("/api/content"), api("/api/staff")]);
  const saved = store.get("lang");
  S.lang = ["en", "hi", "ta", "te"].includes(saved) ? saved : "en";
  S.allDesks = store.get("desks") === "all";
  const wanted = new URLSearchParams(location.search).get("staff") || store.get("staff");
  S.me = S.staff.find((p) => p.id === wanted && p.trip_id) || null;
  render();
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(true); });
  await poll(true);
}
start();
