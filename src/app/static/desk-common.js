// What the railway desk screens share: content, roster, officer, icons, job wording, SLA timing and the job actions.
// The desk is English only.
import { api, h } from "./api.js";

export const desk = { content: null, staff: [], officer: null, cards: new Map(), trips: new Map(), tripList: [] };

const deskKey = new URLSearchParams(location.search).has("story") ? "ts-desk-story:" : "ts-desk:";
export const store = {
  get(k) { try { return localStorage.getItem(deskKey + k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(deskKey + k, v); } catch { /* storage blocked */ } },
};

const SVG = "http://www.w3.org/2000/svg";
export function svg(tag, attrs, ...kids) {
  const el = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v != null && v !== false) el.setAttribute(k, v);
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid);
  return el;
}

const RING = "M3 12a9 9 0 1 0 18 0a9 9 0 1 0-18 0";
const PATHS = {
  control: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
  queue: "M8 6h13M8 12h13M8 18h13M3.5 6h.01M3.5 12h.01M3.5 18h.01",
  analytics: "M4 20V10M10 20V4M16 20v-7M22 20H2",
  warn: "M12 3l10 18H2zM12 10v5M12 18v.01",
  flame: "M12 3c1 4 5 5.5 5 10a5 5 0 0 1-10 0c0-2 1-3 2-4 0 2 1 3 2 3 0-3-1-6 1-9z",
  check: "M5.5 12.5l4.5 4.5L19 7.5",
  clock: RING + "M12 7v5l3 2",
  info: RING + "M12 11v5M12 8v.01",
  search: "M4 11a7 7 0 1 0 14 0a7 7 0 1 0-14 0M20 20l-4-4",
  up: "M12 19V5M5 12l7-7 7 7",
  person: "M8 8a4 4 0 1 0 8 0a4 4 0 1 0-8 0M4 21a8 8 0 0 1 16 0",
  repeat: "M17 2l4 4-4 4M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4M21 13v2a3 3 0 0 1-3 3H3",
  back: "M9 14l-5-5 5-5M4 9h11a5 5 0 0 1 0 10h-3",
  close: "M6 6l12 12M18 6L6 18",
  live: RING,
};
export function icon(name) {
  return svg("svg", { class: "ic", viewBox: "0 0 24 24", "aria-hidden": "true", focusable: "false" }, svg("path", { d: PATHS[name] }));
}

// A small info mark that explains something on hover, focus or long-press.
export function tip(text, cls = "") {
  return h("span", { class: `tip ${cls}`.trim(), tabindex: "0", role: "note", "data-tip": text, "aria-label": text }, icon("info"));
}

export function setContent(content, staff) {
  desk.content = content;
  desk.staff = staff;
  desk.cards = new Map(content.cards.map((c) => [c.id, c]));
  desk.tripList = Array.isArray(content.trips) ? content.trips : Object.values(content.trips);
  desk.trips = new Map(desk.tripList.map((t) => [t.id, t]));
}

export const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
export const people = (n) => plural(n, "passenger");
export const staffOf = (id) => desk.staff.find((s) => s.id === id) || null;
export const deskName = (id) => (desk.content.desks && desk.content.desks[id]) || id;

export function label(job) {
  const card = desk.cards.get(job.card_id);
  if (card) return card.label.en;
  if (job.urgent) return desk.content.strings.urgent_button.en;
  return "Not matched to a card";
}
export const title = (job) => `${label(job)}, ${job.unit}`;

// "12622" for a train, "DA 214" for a flight.
export function tripCode(trip) {
  if (!trip) return "";
  const m = trip.name.match(/\b([A-Z]{2} ?\d{2,4}|\d{5})\b/);
  return m ? m[1] : trip.name;
}
export const day = (date) => new Date(`${date}T12:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
export const tripShort = (id) => { const t = desk.trips.get(id); return t ? `${tripCode(t)}, ${day(t.date)}` : id; };
export const hhmm = (iso) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

export function dueMin(job) {
  const card = desk.cards.get(job.card_id);
  if (card && card.due_min) return card.due_min;
  return job.urgent ? 10 : 60;
}

// What the timer column says: the big number, the status word with its icon, and the SLA tooltip.
export function timing(job, now = Date.now()) {
  const due = Date.parse(job.due_at);
  const limit = `Service limit for "${label(job)}" is ${dueMin(job)} minutes from the first report at ${hhmm(job.first_at)}.`;
  if (job.status === "fixed") {
    const asked = job.yes + job.no;
    return { big: "Fixed", unit: "", cls: "mid", icon: job.no ? "warn" : "clock", word: job.no ? `${job.no} say${job.no === 1 ? "s" : ""} still broken` : "Waiting for passengers",
      tip: `Staff marked it fixed${job.fixed_at ? " at " + hhmm(job.fixed_at) : ""}. Passengers are asked to confirm: ${job.yes} yes, ${job.no} no${asked ? "" : " so far"}.` };
  }
  if (job.status === "closed") {
    return { big: "Done", unit: "", cls: "ok", icon: "check", word: "Closed",
      tip: `Closed${job.closed_at ? " at " + hhmm(job.closed_at) : ""} after passengers confirmed the fix.` };
  }
  if (job.overdue) {
    const late = Math.max(1, Math.round((now - due) / 60000));
    return { big: String(late), unit: "min late", cls: "bad", icon: "warn", word: "Overdue", late,
      tip: `${limit} It was due at ${hhmm(job.due_at)}. The timer turns red when the limit is passed.` };
  }
  const left = Math.max(0, Math.ceil((due - now) / 60000));
  const word = job.urgent ? "Urgent" : job.status === "accepted" ? "In hand" : "On track";
  return { big: String(left), unit: "min left", cls: job.urgent ? "bad" : "ok", icon: job.urgent ? "flame" : "check", word,
    tip: `${limit} Due at ${hhmm(job.due_at)}, ${left} min left.` };
}

export const active = (j) => j.status === "open" || j.status === "accepted";

// Worst first: past due (longest late first), urgent, escalated, most people, longest wait. Fixed and closed go last.
export function worstFirst(a, b) {
  const done = { fixed: 1, closed: 2 };
  return (done[a.status] || 0) - (done[b.status] || 0)
    || (b.overdue - a.overdue) || (a.overdue && b.overdue ? Date.parse(a.due_at) - Date.parse(b.due_at) : 0)
    || (b.urgent - a.urgent) || (b.escalated - a.escalated) || (b.people - a.people)
    || Date.parse(a.first_at) - Date.parse(b.first_at) || a.id - b.id;
}

// New urgent jobs since the page loaded flash once; the newest urgent one keeps a beating dot.
const seen = new Set();
let primed = false;
export function urgentNews(jobs) {
  const fresh = new Set();
  for (const j of jobs) {
    if (!j.urgent || !active(j)) continue;
    if (primed && !seen.has(j.id)) fresh.add(j.id);
    seen.add(j.id);
  }
  primed = true;
  const newest = jobs.filter((j) => j.urgent && active(j)).sort((a, b) => Date.parse(b.first_at) - Date.parse(a.first_at) || b.id - a.id)[0];
  return { fresh, newest: newest ? newest.id : null };
}

// Small tags under the title. Each has an icon and a word.
export function tags(job) {
  const out = [];
  // While the job runs on time the timer column already says Urgent.
  if (job.urgent && (job.overdue || !active(job))) out.push(h("span", { class: "st bad" }, icon("flame"), "Urgent"));
  if (job.escalated) out.push(h("span", { class: "st warn", tabindex: "0", "data-tip": `Escalated${job.escalated_at ? " at " + hhmm(job.escalated_at) : ""}: the divisional duty officer is following this job.` }, icon("up"), "Escalated"));
  if (job.reopened > 0 && active(job)) out.push(h("span", { class: "st bad", tabindex: "0", "data-tip": "Passengers said it was still broken after staff marked it fixed." }, icon("back"), "Reopened"));
  if (job.repeat) out.push(h("span", { class: "st mid", tabindex: "0", "data-tip": "The same problem came back in this coach after an earlier job." }, icon("repeat"), "Repeat"));
  return out;
}

// --- Actions ---------------------------------------------------------------------------------------------------

async function busy(btn, fn) {
  if (btn) { btn.setAttribute("aria-busy", "true"); btn.disabled = true; }
  try { return await fn(); } finally { if (btn) { btn.removeAttribute("aria-busy"); btn.disabled = false; } }
}

export async function escalate(job, btn, after) {
  try { await busy(btn, () => api(`/api/jobs/${job.id}/escalate`, {})); say(`${title(job)} escalated to the divisional duty officer.`); } catch (e) { say(`Could not escalate: ${e.message}`); }
  after();
}

export async function setStatus(job, status, btn, after) {
  try { await busy(btn, () => api(`/api/jobs/${job.id}/status`, { status })); } catch (e) { say(`Could not update the job: ${e.message}`); }
  after();
}

// One short message for action results, also read out by screen readers.
export function say(text) {
  const el = document.getElementById("say");
  if (!el) return;
  el.textContent = "";
  clearTimeout(say.timer);
  requestAnimationFrame(() => { el.textContent = text; });
  say.timer = setTimeout(() => { el.textContent = ""; }, 5000);
}

// Who can take a job: people on this train (same desk first), then the station teams on its route.
function candidates(job) {
  const trip = desk.trips.get(job.trip_id);
  const stops = (trip && trip.stops) || [];
  const pos = (trip && trip.position) || 0;
  const crew = desk.staff.filter((s) => s.trip_id === job.trip_id)
    .sort((a, b) => (b.desk === job.desk) - (a.desk === job.desk) || a.name.localeCompare(b.name))
    .map((s) => ({ s, note: s.desk === job.desk ? `${s.role}, on board. Matches the ${deskName(job.desk)} desk.` : `${s.role}, on board.`, best: s.desk === job.desk }));
  const teams = desk.staff.filter((s) => s.station && stops.includes(s.station)).map((s) => {
    const i = stops.indexOf(s.station);
    const ahead = i - pos;
    const where = ahead > 0 ? `${plural(ahead, "stop")} ahead` : ahead === 0 ? "the train is here now" : "already passed";
    return { s, note: `Team at ${s.station} station, ${where}. Good for water top-up and repairs at the halt.`, passed: ahead < 0, ahead };
  }).sort((a, b) => a.passed - b.passed || a.ahead - b.ahead);
  // Water is topped up at stations, so the nearest team ahead is the suggestion for the water desk.
  const next = teams.find((t) => t.ahead > 0);
  if (next && job.desk === "rail-water" && !crew.some((c) => c.best)) next.best = true;
  return next && next.best ? [next, ...crew, ...teams.filter((t) => t !== next)] : [...crew, ...teams];
}

export function openAssign(job, after) {
  const dlg = document.getElementById("assign-dlg");
  const list = dlg.querySelector(".pick");
  const err = dlg.querySelector(".err");
  dlg.querySelector("h2").textContent = `Assign: ${title(job)}`;
  dlg.querySelector(".sub").textContent = `${tripShort(job.trip_id)}. ${people(job.people)}. ${deskName(job.desk)} desk.`;
  err.hidden = true;
  const rows = candidates(job).map(({ s, note, best, passed }) => {
    const btn = h("button", { type: "button", class: "who-opt", "aria-pressed": String(job.assigned_to === s.id), "data-staff": s.id },
      h("span", { class: "nm" }, h("b", { text: s.name }), best ? h("span", { class: "st ok" }, icon("check"), "Suggested") : null,
        passed ? h("span", { class: "st mid", text: "Passed" }) : null),
      h("span", { class: "note", text: note }));
    btn.addEventListener("click", async () => {
      try {
        await busy(btn, () => api(`/api/jobs/${job.id}/assign`, { staff_id: s.id }));
        dlg.close();
        say(`${title(job)} assigned to ${s.name}.`);
        after();
      } catch (e) {
        err.textContent = `Could not assign: ${e.message}`;
        err.hidden = false;
      }
    });
    return h("li", {}, btn);
  });
  list.replaceChildren(...(rows.length ? rows : [h("li", { class: "grey", text: "Nobody on the roster works on this trip." })]));
  dlg.showModal();
  const first = list.querySelector("button[aria-pressed=true]") || list.querySelector("button");
  if (first) first.focus();
}
