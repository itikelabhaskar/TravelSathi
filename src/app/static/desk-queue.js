// Job queue: every job on every trip, filters (train, desk, status, overdue), search by meaning, one row per job.
// Filters live in the address so a reload keeps them.
import { api, h } from "./api.js";
import { cleanText } from "./privacy.js";
import { active, desk, deskName, icon, plural, tripShort, urgentNews, worstFirst } from "./desk-common.js";
import { syncList } from "./desk-row.js";
import { written, writtenName } from "./written.js";

export const meta = { name: "Job queue", path: "/queue" };

const replay = document.documentElement.hasAttribute("data-replay");
window.addEventListener("ts-matching", () => {
  if (!el.q?.isConnected) return;
  const live = window.TSPages.live.active;
  el.q.placeholder = live ? "Search by meaning" : "Search report words";
  el.q.setAttribute("aria-label", el.q.placeholder);
  el.q.closest("form").querySelector(".tip").dataset.tip = live ? "Param 2 matches related reports across languages." : "In this online sample, only some searches use Param 2. Others match your exact words.";
  el.sub.textContent = live ? "Live matching with Param 2." : "In this online sample, only some searches use Param 2. Others match your exact words.";
});
const STATUS = [
  ["live", "Not closed"], ["open", "Open"], ["accepted", "Accepted"], ["fixed", "Fixed, waiting"], ["closed", "Closed"], ["any", "Any status"],
];

let el = {};
let rows = new Map();
let jobs = [];
let again = () => {};
let f = {};
let found = null;   // { q, order: [job ids], hit: Map id -> match } while a search is shown

function readFilters() {
  const q = new URLSearchParams(location.search);
  return { train: q.get("train") || "", desk: q.get("desk") || "", status: q.get("status") || "live", overdue: q.get("overdue") === "1", words: q.get("words") || "" };
}

function writeFilters() {
  const q = new URLSearchParams(location.search);
  for (const key of ["train", "desk", "status", "overdue", "words"]) q.delete(key);
  if (f.train) q.set("train", f.train);
  if (f.desk) q.set("desk", f.desk);
  if (f.status !== "live") q.set("status", f.status);
  if (f.overdue) q.set("overdue", "1");
  if (f.words) q.set("words", f.words);
  const s = q.toString();
  history.replaceState(history.state, "", location.pathname + (s ? "?" + s : ""));
}

function select(name, labelText, options, value) {
  const id = `f-${name}`;
  const sel = h("select", { id, class: "f", "data-filter": name },
    options.map(([v, t]) => h("option", { value: v, text: t, selected: v === value })));
  sel.addEventListener("change", () => { f[name] = sel.value; writeFilters(); paint(); });
  return h("label", { class: "fl", for: id }, h("span", { class: "sr", text: labelText }), sel);
}

export function mount(root, refresh) {
  again = refresh;
  rows = new Map();
  found = null;
  f = readFilters();
  el = {};
  el.h1 = h("h1", { class: "big rise", tabindex: "-1" }, "Loading jobs");
  el.h1.style.setProperty("--d", "1");
  el.sub = h("p", { class: "sub rise" });
  el.sub.style.setProperty("--d", "2");
  el.q = h("input", { type: "search", id: "q", class: "q", name: "q", autocomplete: "off", maxlength: "500",
    placeholder: replay && !window.TSPages?.live?.active ? "Search report words" : "Search by meaning" });
  el.go = h("button", { type: "submit", class: "pill-btn ghost go" }, "Search");
  el.clear = h("button", { type: "button", class: "pill-btn quiet", hidden: true, onclick: clearSearch }, icon("close"), "Clear search");
  const form = h("form", { class: "search", role: "search" },
    h("label", { for: "q", class: "sr", text: replay && !window.TSPages?.live?.active ? "Search report words" : "Search jobs by meaning" }), icon("search"), el.q, el.go,
    h("span", { class: "tip", tabindex: "0", role: "note",
      "data-tip": replay && !window.TSPages?.live?.active ? "In this online sample, only some searches use Param 2. Others match your exact words." : "Param 2 matches related reports across languages. Exact words also count." },
    icon("info")));
  form.addEventListener("submit", (e) => { e.preventDefault(); search(); });
  const trips = [["", "All trains and flights"], ...desk.tripList.map((t) => [t.id, `${t.name}, ${tripShort(t.id).split(", ")[1]}`])];
  const desks = [["", "All desks"], ...Object.keys(desk.content.desks).map((k) => [k, (k.startsWith("air-") ? "Air · " : "Rail · ") + deskName(k)])];
  el.overdue = h("button", { type: "button", class: "f toggle", "aria-pressed": String(f.overdue), "data-filter": "overdue" }, icon("warn"), "Overdue only");
  el.overdue.addEventListener("click", () => {
    f.overdue = !f.overdue;
    el.overdue.setAttribute("aria-pressed", String(f.overdue));
    writeFilters();
    paint();
  });
  const filters = h("div", { class: "filters rise", role: "group", "aria-label": "Filters" },
    select("train", "Train or flight", trips, f.train), select("desk", "Desk", desks, f.desk),
    select("status", "Status", STATUS, f.status), el.overdue);
  el.note = h("p", { class: "note grey", "aria-live": "polite" });
  const bar = h("div", { class: "tools rise" }, form, el.clear);
  bar.style.setProperty("--d", "2");
  filters.style.setProperty("--d", "3");
  el.list = h("ul", { class: "rows queue", "aria-label": "Jobs" });
  el.empty = h("p", { class: "empty grey", hidden: true }, icon("check"), "No jobs match these filters.");
  const tools = h("div", { id: "queue-tools" }, bar, filters);
  el.toggle = h("button", { type: "button", class: "filter-toggle", "aria-expanded": "false",
    "aria-controls": "queue-tools", onclick: () => {
      const expanded = el.toggle.getAttribute("aria-expanded") !== "true";
      el.toggle.setAttribute("aria-expanded", String(expanded));
      tools.classList.toggle("expanded", expanded);
    } }, icon("search"), h("span", { text: "Search & filter" }));
  const heading = h("div", { class: "queue-heading" }, el.h1, el.toggle);
  el.bins = h("div", { class: "bins", role: "group", "aria-label": "Language of the messages", hidden: true });
  root.append(heading, el.sub, tools, el.bins, el.note, el.list, el.empty);
}

async function search() {
  const q = cleanText(el.q.value);
  el.q.value = q;
  if (!q) { clearSearch(); return; }
  el.go.setAttribute("aria-busy", "true");
  try {
    const res = await api("/api/jobs/search", { text: q });
    found = { q, order: res.matches.map((m) => m.job_id), hit: new Map(res.matches.map((m) => [m.job_id, m])) };
    el.clear.hidden = false;
  } catch (e) {
    found = null;
    el.note.textContent = e.status === 503 ? "Search by meaning is not available right now. The filters still work." : `Search failed: ${e.message}`;
    el.go.removeAttribute("aria-busy");
    return;
  }
  el.go.removeAttribute("aria-busy");
  paint();
}

function clearSearch() {
  found = null;
  el.q.value = "";
  el.clear.hidden = true;
  paint();
}

export async function refresh() {
  const res = await api("/api/jobs");
  jobs = res.jobs;
  paint();
}

const keep = (j) => (!f.train || j.trip_id === f.train) && (!f.desk || j.desk === f.desk) && (!f.overdue || j.overdue) &&
  (f.status === "any" || (f.status === "live" ? j.status !== "closed" : j.status === f.status));

// One bin per language passengers wrote in, with its number of jobs. A job with messages in two languages is in both.
const binsOf = (j) => new Map(j.reports.map((rep) => written(rep)).map((codes) => [codes.join("-"), writtenName(codes)]));
function paintBins(list) {
  const bins = new Map();
  for (const j of list) for (const [key, name] of binsOf(j)) bins.set(key, { name, n: (bins.get(key)?.n || 0) + 1 });
  if (f.words && !bins.has(f.words)) bins.set(f.words, { name: writtenName(f.words.split("-")), n: 0 });
  const sig = JSON.stringify([f.words, list.length, ...bins]);
  if (el.bins.dataset.sig === sig) return;
  el.bins.dataset.sig = sig;
  el.bins.hidden = bins.size < 2 && !f.words;
  const had = document.activeElement?.dataset?.bin;
  const bin = (key, name, n) => h("button", { type: "button", class: "bin", "data-bin": key || "all", "aria-pressed": String(f.words === key),
    onclick: () => { f.words = key; writeFilters(); paint(); } }, name, h("b", { class: "num", text: String(n) }));
  el.bins.replaceChildren(bin("", "All languages", list.length),
    ...[...bins].sort((a, b) => b[1].n - a[1].n || a[1].name.localeCompare(b[1].name)).map(([key, b]) => bin(key, b.name, b.n)));
  if (had) el.bins.querySelector(`[data-bin="${had}"]`)?.focus();
}

function paint() {
  const news = urgentNews(jobs);
  let shown = jobs.filter(keep);
  if (found) {
    const rank = new Map(found.order.map((id, i) => [id, i]));
    shown = shown.filter((j) => rank.has(j.id)).sort((a, b) => rank.get(a.id) - rank.get(b.id));
  } else {
    shown.sort(worstFirst);
  }
  paintBins(shown);
  if (f.words) shown = shown.filter((j) => binsOf(j).has(f.words));
  const defaultStatus = document.body.classList.contains("embedded-desk") ? "any" : "live";
  const count = [f.train, f.desk, f.status !== defaultStatus, f.overdue, f.words, found].filter(Boolean).length;
  el.toggle.lastChild.textContent = count ? `Filters (${count})` : "Search & filter";
  el.toggle.classList.toggle("filtered", count > 0);
  const open = shown.filter(active).length;
  const waiting = shown.filter((j) => j.status === "fixed").length;
  const text = found ? plural(shown.length, "matching job")
    : f.status === "live" ? plural(open, "open job") : plural(shown.length, "job");
  if (el.h1.textContent !== text) el.h1.textContent = text;
  const late = shown.filter((j) => j.overdue).length;
  el.sub.textContent = replay && !window.TSPages?.live?.active ? "In this online sample, only some searches use Param 2. Others match your exact words."
    : found ? "" : `${late} overdue${waiting ? ` · ${waiting} waiting for passengers` : ""} · Highest priority first`;
  if (found) {
    const excluded = found.order.length - shown.length;
    el.note.textContent = `${plural(found.order.length, "job")} found for "${found.q}"` +
      (excluded ? ` · ${excluded} hidden by filters` : "");
  } else {
    el.note.textContent = "";
  }
  syncList(el.list, rows, shown, false, again, { now: Date.now(), fresh: news.fresh, newest: news.newest });
  for (const [id, r] of rows) {
    const m = found && found.hit.get(id);
    if (!m) { if (r.extra) { r.extra.remove(); r.extra = null; } continue; }
    if (!r.extra) { r.extra = h("p", { class: "hit" }); r.el.querySelector(".main").append(r.extra); }
    r.extra.replaceChildren(icon("search"),
      ...(m.same_issue == null ? [] : [h("span", { class: m.same_issue ? "same" : "grey", text: m.same_issue ? "Same issue" : "Different issue" })]),
      h("span", { text: "Matched" }), h("q", { lang: m.lang, text: m.text }),
      h("span", { class: "grey", text: m.score == null ? " (same words)" : ` similarity ${m.score.toFixed(2)}` }));
  }
  el.empty.hidden = shown.length > 0;
  if (!shown.length) {
    el.empty.textContent = found ? "No matching reports. Try different words or clear the search."
      : count ? "No jobs match these filters."
      : jobs.length ? "No open jobs." : "New reports will appear here.";
  }
}
