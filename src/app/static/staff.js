// Staff board (English). Polls every 2 s and patches only the rows that changed.
import { api, h } from "./api.js";

const board = document.getElementById("board");
const empty = document.getElementById("empty");
const rows = new Map();
let content = null;
let timer = null;

const cardLabel = (id) => (id && content.cards.find((c) => c.id === id)?.label.en) || "Not matched to a card";
const langName = (l) => (content.languages[l] || l);
const setText = (el, s) => { if (el.textContent !== s) el.textContent = s; };

function makeRow(id) {
  const r = { id, open: false, sig: "", whySig: "" };
  r.unit = h("div", { class: "unit" });
  r.issue = h("div", { class: "issue" });
  r.people = h("div", { class: "people" });
  r.langs = h("div", { class: "langs" });
  r.desk = h("div", { class: "desk" });
  r.stop = h("div", { class: "stop" });
  r.accept = h("button", { class: "btn", type: "button", text: "Accept", onclick: (e) => setStatus(r, "accepted", e.currentTarget) });
  r.fixed = h("button", { class: "btn ghost", type: "button", text: "Fixed", onclick: (e) => setStatus(r, "fixed", e.currentTarget) });
  r.whyBtn = h("button", { class: "btn ghost", type: "button", text: "Why", "aria-expanded": "false", onclick: () => toggleWhy(r) });
  r.panel = h("div", { class: "why", hidden: true });
  r.el = h("article", { class: "job" }, r.unit, r.issue, r.people, r.langs, r.desk, r.stop,
    h("div", { class: "btns" }, r.accept, r.fixed, r.whyBtn), r.panel);
  r.panel.id = `why-${id}`;
  r.whyBtn.setAttribute("aria-controls", r.panel.id);
  return r;
}

async function setStatus(r, status, btn) {
  btn.setAttribute("aria-busy", "true");
  try { await api(`/api/jobs/${r.id}/status`, { status }); } catch { /* the next poll shows the truth */ }
  btn.removeAttribute("aria-busy");
  poll();
}

function patch(r, job) {
  const sig = JSON.stringify([job.status, job.people, job.languages, job.urgent, job.repeat, job.next_stop, job.card_id, job.reports.length]);
  if (sig === r.sig) return;
  r.sig = sig;
  const trip = content.trips[job.trip_id];
  r.el.dataset.status = job.status;
  r.el.dataset.urgent = job.urgent ? "1" : "0";
  r.unit.replaceChildren(job.unit, h("small", { text: trip ? `${trip.name}, ${trip.date.slice(5)}` : job.trip_id }));
  const tags = [];
  if (job.urgent) tags.push(h("span", { class: "tag urgent", text: "Urgent" }));
  if (job.repeat) tags.push(h("span", { class: "tag", text: "Repeat" }));
  if (job.status !== "open") tags.push(h("span", { class: "tag", text: job.status === "fixed" ? "Fixed" : "Accepted" }));
  r.issue.replaceChildren(...tags, cardLabel(job.card_id));
  setText(r.people, `${job.people} passenger${job.people === 1 ? "" : "s"}`);
  r.langs.replaceChildren(...job.languages.map((l) => h("span", { class: "lang-tag", text: langName(l) })));
  setText(r.desk, content.desks[job.desk] || job.desk);
  setText(r.stop, job.next_stop ? `Next stop: ${job.next_stop} (simulated)` : "");
  r.stop.hidden = !job.next_stop;
  r.accept.disabled = job.status !== "open";
  r.fixed.disabled = job.status === "fixed";
  if (r.open && r.whySig !== sig) loadWhy(r, sig);
}

async function toggleWhy(r) {
  r.open = !r.open;
  r.whyBtn.setAttribute("aria-expanded", String(r.open));
  r.panel.hidden = !r.open;
  if (r.open) { r.whyBtn.setAttribute("aria-busy", "true"); await loadWhy(r, r.sig); r.whyBtn.removeAttribute("aria-busy"); }
}

async function loadWhy(r, sig) {
  r.whySig = sig;
  let data;
  try { data = await api(`/api/jobs/${r.id}/why`); } catch { r.whySig = ""; setText(r.panel, "Could not load the reasons."); return; }
  const kids = data.reports.map((rep) => h("div", { class: "rep" },
    h("div", {}, h("span", { class: "lang-tag", text: langName(rep.lang) }), "Original report"),
    h("blockquote", { text: rep.text }),
    rep.scores.length ? h("div", { class: "scores" }, rep.scores.flatMap((s) => [
      h("span", { text: cardLabel(s.card_id) }),
      h("progress", { max: "1", value: String(Math.max(0, Math.min(1, s.score))), "aria-label": cardLabel(s.card_id) }),
      h("span", { class: "n", text: s.score.toFixed(2) })])) : h("div", { text: "No scores stored for this report." })));
  const o = data.nearest_other;
  if (o) {
    kids.push(h("div", { class: "other" },
      h("div", {}, "Nearest report from another job: ", h("b", { text: cardLabel(o.card_id) })),
      h("blockquote", { text: o.text }),
      h("div", { class: "sim-line", text: `Plain similarity ${o.similarity.toFixed(2)}. Kept separate because the issue is different.` })));
  }
  r.panel.replaceChildren(...kids);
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
  let data;
  try { data = await api("/api/jobs"); } catch { return; }
  const seen = new Set();
  let prev = null;
  for (const job of data.jobs) {
    seen.add(job.id);
    let r = rows.get(job.id);
    if (!r) { r = makeRow(job.id); rows.set(job.id, r); }
    patch(r, job);
    // keep the server's order, moving a row only when it is out of place
    const want = prev ? prev.el.nextElementSibling : board.firstElementChild;
    if (want !== r.el) board.insertBefore(r.el, want);
    prev = r;
  }
  for (const [id, r] of rows) if (!seen.has(id)) { r.el.remove(); rows.delete(id); }
  empty.hidden = rows.size > 0;
}

async function health() {
  const el = document.getElementById("health");
  try {
    const d = await api("/api/health");
    el.classList.toggle("bad", d.status !== "ok");
    el.textContent = d.status === "ok" ? `Model ready: ${d.model}, ${d.backend}, ${d.calls} calls` : "Model not available";
  } catch { el.classList.add("bad"); el.textContent = "Server not reachable"; }
}

function schedule() {
  clearInterval(timer);
  if (document.hidden) return;
  poll(); health();
  timer = setInterval(() => { poll(); }, 2000);
}

async function start() {
  content = await api("/api/content");
  document.getElementById("reset").addEventListener("click", async (e) => {
    const b = e.currentTarget; b.setAttribute("aria-busy", "true");
    try { await api("/api/demo/reset", {}); } catch { /* shown by the next poll */ }
    b.removeAttribute("aria-busy"); poll();
  });
  document.addEventListener("visibilitychange", schedule);
  schedule();
  setInterval(() => { if (!document.hidden) health(); }, 10000);
}
start();
