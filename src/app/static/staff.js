// Staff board in English, Hindi, Tamil and Telugu. Polls every 2 s and patches only the rows that changed.
import { api, h } from "./api.js";
import { TEXT } from "./staff-text.js";
import { T, board, setText, store, supported } from "./staff-core.js";
import { makeRow, patch, toggleWhy } from "./staff-job.js";
import { drawTrain } from "./train.js";
import { closeSearch, paintSearch, setupSearch } from "./search.js";

const $ = (id) => document.getElementById(id);
const rows = new Map();
let jobs = [];
let filter = null;               // {trip, unit} from the train strip, or {job} from a search result
let searching = false;           // results stand in place of the list
let timer = null;
let healthState = { key: "checking" };

const jobOf = (id) => jobs.find((j) => j.id === id);
const passes = (j) => !searching && (!filter || (filter.job ? j.id === filter.job : j.trip_id === filter.trip && (filter.unit === null || j.unit === filter.unit)));

function applyFilter() {
  let shown = 0;
  for (const r of rows.values()) { const on = passes(r.job); r.el.hidden = !on; shown += on; }
  $("empty").hidden = shown > 0 || searching;
  $("show-all").hidden = !filter && !searching;
  $("board").classList.toggle("one-trip", new Set(jobs.map((j) => j.trip_id)).size < 2);
  drawTrain(jobs, filter && filter.trip ? filter : null, (f) => { filter = f; searching = false; closeSearch(); applyFilter(); });
}

function openJob(id) {
  const r = rows.get(id);
  if (!r) return;
  searching = false;
  filter = { job: id };
  closeSearch();
  applyFilter();
  toggleWhy(r, true);
  r.el.focus({ preventScroll: true });
  r.el.scrollIntoView({ block: "nearest" });
}

let polling = false;
let again = false;
async function poll() {
  if (polling) { again = true; return; }   // never let an older reply overwrite newer rows
  polling = true;
  try { await pollOnce(); } finally { polling = false; }
  if (again) { again = false; poll(); }
}

async function pollOnce() {
  try { jobs = (await api("/api/jobs")).jobs; } catch { return; }
  const list = $("board");
  const seen = new Set();
  let prev = null;
  for (const job of jobs) {
    seen.add(job.id);
    let r = rows.get(job.id);
    if (!r) { r = makeRow(job.id, poll); rows.set(job.id, r); }
    patch(r, job);
    // keep the server's order, moving a row only when it is out of place
    const want = prev ? prev.el.nextElementSibling : list.firstElementChild;
    if (want !== r.el) list.insertBefore(r.el, want);
    prev = r;
  }
  for (const [id, r] of rows) if (!seen.has(id)) { r.el.remove(); rows.delete(id); }
  if (filter && filter.job && !seen.has(filter.job)) filter = null;
  applyFilter();
}

function renderHealth() {
  const { key, d } = healthState;
  $("health").classList.toggle("bad", key === "no_model" || key === "no_server");
  setText($("health"), key === "ready" ? T("ready", { model: d.model, backend: d.backend, calls: d.calls }) : T(key));
}

async function health() {
  try {
    const d = await api("/api/health");
    healthState = d.status === "ok" ? { key: "ready", d } : { key: "no_model" };
  } catch { healthState = { key: "no_server" }; }
  renderHealth();
}

function setLang(l) {
  board.lang = l;
  document.documentElement.lang = l;
  document.title = `TravelSathi: ${T("board")}`;
  for (const [id, key] of [["board-title", "board"], ["sim", "simulated"], ["lang-label", "language"], ["reset", "reset"], ["empty", "empty"], ["show-all", "clear"]]) setText($(id), T(key));
  renderHealth();
  paintSearch(jobOf, openJob);
  for (const r of rows.values()) patch(r, r.job);
  applyFilter();
}

function schedule() {
  clearInterval(timer);
  if (document.hidden) return;
  timer = setInterval(poll, 2000);
  return Promise.all([poll(), health()]);
}

async function start() {
  board.content = await api("/api/content");
  const pick = $("lang");
  for (const [code, name] of Object.entries(board.content.languages)) if (TEXT.board[code]) pick.append(h("option", { value: code, text: name }));
  const wanted = new URLSearchParams(location.search).get("lang");
  pick.value = [wanted, store.get("lang"), "en"].find(supported);
  pick.addEventListener("change", () => { if (supported(pick.value)) { store.set("lang", pick.value); setLang(pick.value); } });
  setLang(pick.value);
  setupSearch({ jobOf, onOpen: openJob, onStart: () => { searching = true; filter = null; applyFilter(); } });
  $("show-all").addEventListener("click", () => { filter = null; searching = false; closeSearch(); $("q").value = ""; applyFilter(); });
  $("reset").addEventListener("click", async (e) => {
    const b = e.currentTarget;
    b.setAttribute("aria-busy", "true");
    try { await api("/api/demo/reset", {}); } catch { /* shown by the next poll */ }
    b.removeAttribute("aria-busy");
    poll();
  });
  document.addEventListener("visibilitychange", schedule);
  setInterval(() => { if (!document.hidden) health(); }, 10000);
  await schedule();
  document.body.classList.remove("loading");
}
start();
