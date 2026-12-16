// What happened to this phone's reports: polls /api/updates and sends the passenger's answers to "Is it fixed?".
import { api } from "./api.js";
import { reporterId, store } from "./core.js";

const FAST = 3000;      // something is still going on
const SLOW = 15000;
const listeners = [];
const tell = (changed) => { for (const fn of listeners) fn(changed); };
let jobs = new Map();
let answers = store.json("answers", {});       // job id -> {fixed, fixed_at}: given, not yet confirmed by the server
let timer = 0;
let running = null;
let again = false;
let synced = false;     // the last poll worked, so the stored answers have been checked against the job
let epoch = 0;          // an answer's reply is newer than any poll that started before it

export const list = () => [...jobs.values()];
export const get = (id) => jobs.get(id);
export const myAnswer = (job) => (answers[job.job_id] ? answers[job.job_id].fixed : job.my_answer);
export const needsAnswer = (job) => job.status === "fixed" && myAnswer(job) == null;
export const unsentAnswers = () => Object.values(answers);
export const onUpdate = (fn) => listeners.push(fn);      // fn(changed): jobs whose state or answer count is new

function take(next) {
  const changed = next.filter((j) => { const was = jobs.get(j.job_id); return was && (was.status !== j.status || was.reopened !== j.reopened); });
  jobs = new Map(next.map((j) => [j.job_id, j]));
  for (const id of Object.keys(answers)) {     // staff have changed the job since: the stored answer no longer fits
    const j = jobs.get(Number(id));
    if (!j || j.fixed_at !== answers[id].fixed_at) delete answers[id];
  }
  store.set("answers", JSON.stringify(answers));
  store.set("updates", JSON.stringify(next));
  tell(changed);
}

async function sendAnswers() {
  for (const [id, a] of Object.entries(answers)) {
    try {
      const job = await api(`/api/jobs/${id}/confirm`, { reporter_id: reporterId, fixed: a.fixed });
      if (answers[id] !== a) continue;         // changed again while this was on its way
      delete answers[id];
      epoch += 1;
      take(list().map((j) => (j.job_id === job.job_id ? job : j)));
    } catch (e) {
      if (e.status >= 400 && e.status < 500 && e.status !== 429) { delete answers[id]; store.set("answers", JSON.stringify(answers)); }
    }
  }
}

async function once() {
  if (synced) await sendAnswers();
  const mine = epoch;
  try {
    const data = await api(`/api/updates?reporter_id=${encodeURIComponent(reporterId)}`);
    if (mine === epoch) take(data.jobs);
    if (!synced) { synced = true; await sendAnswers(); }
  } catch {
    synced = false;
    if (jobs.size) tell([]); else take(store.json("updates", []));   // offline: the last known state
  }
}

// Ask now. Calls that arrive while one is running share one more round.
export function poke() {
  if (running) { again = true; return running; }
  clearTimeout(timer);
  running = (async () => {
    do { again = false; await once(); } while (again);
  })().finally(() => {
    running = null;
    if (!document.hidden) timer = setTimeout(poke, list().some((j) => j.status !== "closed") ? FAST : SLOW);
  });
  return running;
}

export function answer(id, fixed) {
  answers[id] = { fixed, fixed_at: get(id).fixed_at, at: Date.now() };
  store.set("answers", JSON.stringify(answers));
  tell([]);             // the tap shows at once
  return poke();
}

export function start() {
  document.addEventListener("visibilitychange", () => (document.hidden ? clearTimeout(timer) : poke()));
  addEventListener("online", poke);
}
