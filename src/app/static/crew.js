// Crew phone at /rail/crew: pick yourself, see only your trip's jobs, Accept and Fixed, alerts when something new arrives.
import { api, h } from "./api.js";
import { shiftView } from "./crew-shift.js";
import { DESKS, TEXT } from "./staff-text.js";
import { CREW } from "./crew-text.js";
import { written, writtenName } from "./written.js";
import { STATUS_ICON, icon, jobIcon } from "./crew-icons.js";
import { askPermission, beep, buzz, canNotify, notify, permission, registerWorker, setupUnlock } from "./crew-alert.js";

const LANGS = [["en", "English"], ["hi", "हिन्दी"], ["ta", "தமிழ்"], ["te", "తెలుగు"], ["mr", "मराठी"]];
const story = new URLSearchParams(location.search).has("story");
const replay = document.documentElement.hasAttribute("data-replay");
const systemAlerts = !story && !replay;
const POLL_MS = story ? 2000 : 10000;
const KEY = story ? "ts-crew-story:" : "ts-crew:";
const store = {
  get(k) { try { return localStorage.getItem(KEY + k); } catch { return null; } },
  set(k, v) { try { v == null ? localStorage.removeItem(KEY + k) : localStorage.setItem(KEY + k, v); } catch { /* storage blocked */ } },
};

const S = { content: null, staff: [], me: null, tripId: null, synced: null, lang: "en", allDesks: false, jobs: [], rows: new Map(), seen: null, offline: false, bannerTimer: 0 };
const app = document.getElementById("app");
const bannerEl = document.getElementById("banner");

const say = (dict, lang = S.lang) => (dict && (dict[lang] || dict.en)) || "";
const T = (key, vars) => {
  let s = say(CREW[key] || TEXT[key]);
  for (const [k, v] of Object.entries(vars || {})) s = s.replaceAll(`{${k}}`, String(v));
  return s;
};
const card = (id) => id && S.content.cards.find((c) => c.id === id);
const what = (job) => (card(job.card_id) ? say(card(job.card_id).label) : job.urgent ? say(S.content.strings.urgent_button) : T("no_card"));
const whatEn = (job) => (card(job.card_id) ? card(job.card_id).label.en : "");
const deskName = (id) => (DESKS[id] && DESKS[id][S.lang]) || S.content.desks[id] || id;
const again = (j) => j.reopened > 0 && (j.status === "open" || j.status === "accepted");
const live = (j) => j.status !== "closed";
const onShift = j => j.trip_id === S.me.trip_id;
const forMe = j => j.urgent || (j.assigned_to ? j.assigned_to === S.me.id : j.desk === S.me.desk);
const inQueue = j => onShift(j) && live(j) && (S.allDesks || forMe(j));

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
  return S.jobs.filter(inQueue).sort(cmp);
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
  if (S.lang === code) return;
  S.lang = code;
  store.set("lang", code);
  const url = new URL(location.href);
  if (url.searchParams.has("lang")) {
    url.searchParams.set("lang", code);
    history.replaceState(history.state, "", url);
  }
  document.documentElement.lang = code;
  render();
}

// The story loads a technician through its own URL. Switching shifts must
// also clear an explicit staff parameter or reload would undo the change.
function choose(p) {
  S.me = p;
  if (p) S.tripId = p.trip_id;
  store.set("staff", p?.id);
  const url = new URL(location.href);
  store.set("trip", S.tripId);
  url.searchParams.delete("staff");
  if (url.searchParams.has("trip") && S.tripId) url.searchParams.set("trip", S.tripId);
  history.replaceState(history.state, "", url);
  S.seen = null;
  S.jobs = [];
  S.synced = null;
  S.offline = false;
  render();
  window.scrollTo(0, 0);
  poll();
}

// ---- alerts button and note
function alertsBlock() {
  if (!systemAlerts || !canNotify()) return null;
  const p = permission();
  if (p === "granted") return h("p", { class: "alert-note" }, icon("bell"), T("alerts_on"));
  if (p === "denied") return h("p", { class: "alert-note", text: T("blocked"), title: T("alerts_blocked") });
  return h("button", { class: "alerts", id: "alerts", type: "button", onclick: async () => { await askPermission(); render(); } }, icon("bell"), T("alerts_btn"));
}

const view = shiftView({ state: S, T, deskName, choose, change: () => choose(null), setDesks, refresh: () => poll(), story });

function setDesks(all) {
  S.allDesks = all;
  if (S.synced) changes(S.jobs); // switching filters should not announce old jobs
  store.set("desks", all ? "all" : "mine");
  render();
}

// ---- a job card; built once, then patched
function makeRow(job) {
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
  r.owner = h("p", { class: "owner" });
  r.error = h("p", { class: "error", role: "alert", hidden: true });
  r.accept = h("button", { class: "pill", type: "button", onclick: (e) => act(r, "accepted", e.currentTarget) });
  r.fixed = h("button", { class: "pill ghost", type: "button", onclick: (e) => act(r, "fixed", e.currentTarget) });
  r.btns = h("div", { class: "btns" }, r.accept, r.fixed);
  r.el = h("article", { class: "job", "data-job": String(job.id) },
    r.mark, h("div", { class: "head" }, r.disc, h("div", { class: "hd" }, r.coach, r.what), r.timer),
    h("div", { class: "facts" }, r.people, r.state), r.owner, r.said, r.wait, r.error, r.btns);
  return r;
}

async function act(r, status, btn) {
  if (r.pending) return;
  r.pending = true;
  r.error.hidden = true;
  hideBanner();
  btn.setAttribute("aria-busy", "true");
  r.accept.disabled = r.fixed.disabled = true;
  try {
    await api(`/api/jobs/${r.id}/status`, { status, staff_id: S.me.id });
  } catch {
    r.error.textContent = T("failed");
    r.error.hidden = false;
  } finally {
    await poll();
    r.pending = false;
    r.accept.disabled = r.fixed.disabled = false;
    btn.removeAttribute("aria-busy");
  }
}

const setText = (el, s) => { if (el.textContent !== s) el.textContent = s; };
const tip = (el, text) => el.setAttribute("data-tip", text);

function patchRow(r, job) {
  const left = timeLeft(job);
  const sig = JSON.stringify([job.status, job.people, job.urgent, job.reopened, job.reports.length, job.yes, job.no, left && left.text, S.lang, job.desk, job.assigned_to, job.escalated]);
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
  if (job.escalated) marks.push(h("span", { class: "mark", text: T("escalated") }));
  const owner = S.staff.find(p => p.id === job.assigned_to);
  r.owner.hidden = !owner && !S.allDesks;
  setText(r.owner, [S.allDesks && deskName(job.desk), owner && T("assigned", { name: owner.name })].filter(Boolean).join(" · "));
  r.mark.replaceChildren(...marks);
  r.mark.hidden = !marks.length;
  r.disc.replaceChildren(jobIcon(job));
  setText(r.coach, S.content.trips[job.trip_id].mode === "rail" ? T("coach", { unit: job.unit }) : job.unit);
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
  setText(r.fixed, T("mark_fixed"));
  r.accept.hidden = job.status !== "open";
  // The first repair starts with acceptance. If it failed, the same crew may
  // confirm another attempt without sending the job back through dispatch.
  r.fixed.hidden = job.status === "open" && !isAgain;
  r.btns.hidden = job.status === "fixed" || Boolean(owner && owner.id !== S.me.id);
  r.fixed.classList.toggle("ghost", job.status === "open");
}

// The passengers' own words, then the English gist (the card's English name) when they did not write English.
function paintSaid(r, job) {
  const reps = job.reports;
  const typed = reps.filter(rep => rep.text);
  const shown = typed.slice(-3);
  const kids = [];
  for (const rep of shown) {
    kids.push(h("div", { class: "q" },
      h("span", { class: "lang-tag", text: writtenName(written(rep), S.lang) }),
      h("blockquote", { lang: rep.lang, text: `“${rep.text}”` })));
  }
  if (shown.some(rep => rep.lang !== "en") && whatEn(job)) {
    kids.push(h("p", { class: "gist" }, h("b", { text: T("in_english") + ": " }), whatEn(job)));
  }
  if (typed.length && typed.length < reps.length) {
    kids.push(h("p", { class: "joined-note", text: T("without_text", { n: reps.length - typed.length }) }));
  }
  if (!typed.length) kids.push(h("p", { class: "gist", text: T("picture_only") }));
  if (typed.length > shown.length) kids.push(h("p", { class: "gist", text: T("more_quotes", { n: typed.length - shown.length }) }));
  r.said.replaceChildren(...kids);
  r.said.hidden = !kids.length;
}

function paintList() {
  const list = document.getElementById("list");
  if (!list || !S.me) return;
  const sync = document.getElementById("sync");
  sync.textContent = S.synced ? S.synced.toLocaleTimeString(S.lang + "-IN-u-nu-latn", { hour: "2-digit", minute: "2-digit", hour12: false }) : "";
  const jobs = mine();
  const ids = new Set(jobs.map((j) => j.id));
  for (const [id, r] of S.rows) if (!ids.has(id)) { r.el.remove(); S.rows.delete(id); }
  let prev = null;
  for (const job of jobs) {
    let r = S.rows.get(job.id);
    if (!r) { r = makeRow(job); S.rows.set(job.id, r); }
    patchRow(r, job);
    const want = prev ? prev.el.nextElementSibling : list.firstElementChild;
    if (want !== r.el) list.insertBefore(r.el, want);
    prev = r;
  }
  const empty = document.getElementById("empty");
  if (jobs.length) { empty?.remove(); return; }
  const otherJobs = S.jobs.some(j => onShift(j) && live(j));
  const finished = story && S.jobs.some(j => onShift(j) && j.status === "closed" && forMe(j));
  const kind = S.synced ? (otherJobs ? "other" : finished ? "finished" : "empty") : (S.offline ? "offline" : "loading");
  if (empty?.dataset.kind === kind) return;
  const placeholder = S.synced ? view.empty(kind)
    : h("p", { id: "empty", class: "empty", text: S.offline ? T("unavailable") : T("loading") });
  placeholder.dataset.kind = kind;
  empty?.remove();
  list.append(placeholder);
}

function render() {
  document.documentElement.lang = S.lang;
  document.documentElement.classList.toggle("story", story);
  document.getElementById("languages").replaceChildren(langButtons());
  document.getElementById("mode").textContent = T("crew") + " · " + T("simulation");
  if (story) document.getElementById("brand").removeAttribute("href");
  hideBanner();
  S.rows.clear();
  app.replaceChildren(S.me ? view.queue(alertsBlock()) : view.picker());
  if (S.me) paintList();
}

// ---- banner
function showBanner(text, urgent) {
  bannerEl.className = "banner in" + (urgent ? " urgent" : "");
  bannerEl.replaceChildren(icon(urgent ? "alert" : "bell"), h("p", { text }), h("button", { type: "button", id: "banner-close", text: T("dismiss"), onclick: hideBanner }));
  bannerEl.hidden = false;
  clearTimeout(S.bannerTimer);
  S.bannerTimer = setTimeout(hideBanner, story ? 3200 : 15000);
}
function hideBanner() { bannerEl.hidden = true; clearTimeout(S.bannerTimer); }

// ---- what is new since the last poll
function changes(jobs) {
  const out = [];
  const trip = jobs.filter(inQueue).sort(cmp);
  if (S.seen) {
    for (const j of trip) {
      const old = S.seen.get(j.id);
      if (!old && j.status !== "fixed") out.push({ kind: j.urgent ? "urgent" : "new", job: j });
      else if (old && j.reopened > old.reopened) out.push({ kind: "again", job: j });
      else if (old && j.urgent && (!old.urgent || j.reports.length > old.reports)) out.push({ kind: "urgent", job: j });
    }
  }
  S.seen = new Map(trip.map((j) => [j.id, { reopened: j.reopened, urgent: j.urgent, reports: j.reports.length }]));
  return out;
}

async function announce(list) {
  const lines = list.map(({ kind, job }) => {
    const rail = S.content.trips[job.trip_id].mode === "rail";
    const key = !rail ? "flight_alert" : kind === "new" ? "ban_new" : kind === "again" ? "ban_again" : "ban_urgent";
    return { kind, job, text: T(key, { unit: job.unit, what: what(job) }) };
  });
  const first = lines[0];
  const extra = lines.length > 1 ? ` (+${lines.length - 1})` : "";
  showBanner(first.text + extra, lines.some((l) => l.kind !== "new"));
  if (!systemAlerts) return;
  buzz();
  beep();
  for (const l of lines.slice(0, 3)) {
    await notify("TravelSathi", l.text, `job-${l.job.id}-${l.kind}-${l.kind === "urgent" ? l.job.reports.length : l.job.reopened}`);
  }
}

// ---- polling: one setTimeout chain, also while the tab is hidden
let request = 0;
let timer = 0;
async function poll() {
  const id = ++request;
  clearTimeout(timer);
  if (!S.me) return;
  const refresh = document.getElementById("refresh");
  refresh.setAttribute("aria-busy", "true");
  try {
    let jobs = null;
    try { jobs = (await api("/api/jobs")).jobs; } catch { /* retain the last successful snapshot */ }
    if (id !== request) return;
    S.offline = !jobs;
    document.getElementById("net").hidden = !S.offline || !S.synced;
    if (!jobs) { paintList(); return; }
    const closed = jobs.find(j => onShift(j) && !live(j) && S.rows.has(j.id));
    const previous = S.seen;
    const ch = changes(jobs);
    S.jobs = jobs;
    S.synced = new Date();
    paintList();
    for (const { job } of ch) if (!previous?.has(job.id)) S.rows.get(job.id)?.el.classList.add("fresh");
    if (ch.length) void announce(ch);
    else if (closed) showBanner(closed.unit + " · " + T("resolved"), false);
  } finally {
    refresh.removeAttribute("aria-busy");
    if (id === request) timer = setTimeout(poll, POLL_MS);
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
  if (systemAlerts) setupUnlock();
  setupTips();
  if (systemAlerts) registerWorker();
  [S.content, { staff: S.staff }] = await Promise.all([api("/api/content"), api("/api/staff")]);
  const known = LANGS.map((l) => l[0]);
  const device = (navigator.languages || [navigator.language]).map((l) => (l || "").slice(0, 2));
  const params = new URLSearchParams(location.search);
  const asked = params.get("lang");   // a link's language wins, as on the passenger page
  S.lang = [asked, ...(story ? [] : [store.get("lang"), ...device]), "en"].find((l) => known.includes(l));
  if (asked && !story && S.lang === asked) store.set("lang", asked);
  S.allDesks = !story && store.get("desks") === "all";
  const wanted = params.get("staff") || store.get("staff");
  const linked = params.get("trip");   // from the landing page: this trip's crew, not the last one used
  S.me = S.staff.find((p) => p.id === wanted && p.trip_id && (!S.content.trips[linked] || p.trip_id === linked)) || null;
  S.tripId = S.me?.trip_id || linked || store.get("trip");
  render();
  if (replay) window.addEventListener("storage", e => {
    if (e.key === (story ? "travelsathi-story-state" : "travelsathi-pages-state")) poll();
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
  await poll();
}
start().catch(() => {
  app.replaceChildren(h("section", { class: "empty" }, h("p", { role: "alert", text: T("unavailable") }),
    h("button", { class: "see-all", type: "button", onclick: () => location.reload(), text: T("refresh") })));
});
