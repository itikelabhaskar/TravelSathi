// Staff board in English, Hindi, Tamil and Telugu. Polls every 2 s and patches only the rows that changed.
import { api, h } from "./api.js";
import { TEXT, DESKS } from "./staff-text.js";

const board = document.getElementById("board");
const empty = document.getElementById("empty");
const rows = new Map();
let content = null;
let timer = null;
let lang = "en";
let healthState = { key: "checking" };

// The language is the staff board's own choice; the passenger page keeps its own key.
const store = {
  get(k) { try { return localStorage.getItem("ts-staff:" + k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem("ts-staff:" + k, v); } catch { /* storage blocked */ } },
};
const T = (key, vars) => {
  let s = (TEXT[key] && (TEXT[key][lang] || TEXT[key].en)) || "";
  for (const [k, v] of Object.entries(vars || {})) s = s.replaceAll(`{${k}}`, String(v));
  return s;
};
const supported = (l) => !!l && !!content.languages[l] && !!TEXT.board[l];
const cardLabel = (id) => {
  const card = id && content.cards.find((c) => c.id === id);
  return card ? (card.label[lang] || card.label.en) : T("no_card");
};
const deskName = (id) => (DESKS[id] && DESKS[id][lang]) || content.desks[id] || id;
const langName = (l) => (content.languages[l] || l);
const setText = (el, s) => { if (el.textContent !== s) el.textContent = s; };

function makeRow(id) {
  const r = { id, open: false, sig: "", dataSig: "", whySig: "", seq: 0, data: null, failed: false, job: null };
  r.unit = h("div", { class: "unit" });
  r.issue = h("div", { class: "issue" });
  r.people = h("div", { class: "people" });
  r.langs = h("div", { class: "langs" });
  r.desk = h("div", { class: "desk" });
  r.stop = h("div", { class: "stop" });
  r.accept = h("button", { class: "btn", type: "button", onclick: (e) => setStatus(r, "accepted", e.currentTarget) });
  r.fixed = h("button", { class: "btn ghost", type: "button", onclick: (e) => setStatus(r, "fixed", e.currentTarget) });
  r.whyBtn = h("button", { class: "btn ghost", type: "button", "aria-expanded": "false", onclick: () => toggleWhy(r) });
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
  const data = [job.status, job.people, job.languages, job.urgent, job.repeat, job.next_stop, job.card_id, job.reports.length];
  const dataSig = JSON.stringify(data);
  const sig = JSON.stringify([...data, lang]);
  r.job = job;
  r.dataSig = dataSig;
  if (sig === r.sig) return;
  r.sig = sig;
  const trip = content.trips[job.trip_id];
  r.el.dataset.status = job.status;
  r.el.dataset.urgent = job.urgent ? "1" : "0";
  r.unit.replaceChildren(job.unit, h("small", { text: trip ? `${trip.name}, ${trip.date.slice(5)}` : job.trip_id }));
  const tags = [];
  if (job.urgent) tags.push(h("span", { class: "tag urgent", text: T("urgent") }));
  if (job.repeat) tags.push(h("span", { class: "tag", text: T("repeat") }));
  if (job.status !== "open") tags.push(h("span", { class: "tag", text: T(job.status === "fixed" ? "fixed" : "accepted") }));
  r.issue.replaceChildren(...tags, cardLabel(job.card_id));
  setText(r.people, job.people === 1 ? T("people_one") : T("people_many", { n: job.people }));
  r.langs.replaceChildren(...job.languages.map((l) => h("span", { class: "lang-tag", text: langName(l) })));
  setText(r.desk, deskName(job.desk));
  setText(r.stop, job.next_stop ? T("next_stop", { stop: job.next_stop }) : "");
  r.stop.hidden = !job.next_stop;
  setText(r.accept, T("accept"));
  setText(r.fixed, T("fixed"));
  setText(r.whyBtn, T("why"));
  r.accept.disabled = job.status !== "open";
  r.fixed.disabled = job.status === "fixed";
  if (r.open && r.whySig !== dataSig) loadWhy(r, dataSig);
  else if (r.open) paintWhy(r);
}

async function toggleWhy(r) {
  r.open = !r.open;
  r.whyBtn.setAttribute("aria-expanded", String(r.open));
  r.panel.hidden = !r.open;
  if (r.open) { r.whyBtn.setAttribute("aria-busy", "true"); await loadWhy(r, r.dataSig); r.whyBtn.removeAttribute("aria-busy"); }
}

async function loadWhy(r, sig) {
  r.whySig = sig;
  const mine = ++r.seq;
  let data;
  try { data = await api(`/api/jobs/${r.id}/why`); } catch { if (mine === r.seq) { r.whySig = ""; r.failed = true; r.data = null; paintWhy(r); } return; }
  if (mine !== r.seq) return;      // a newer request owns the panel
  r.data = data;
  r.failed = false;
  paintWhy(r);
}

// Paints from the stored reply in the language chosen now, so a late reply never shows an old language.
function paintWhy(r) {
  if (r.failed) { r.panel.replaceChildren(T("why_failed")); return; }
  const data = r.data;
  if (!data) return;
  const kids = data.reports.map((rep) => h("div", { class: "rep" },
    h("div", {}, h("span", { class: "lang-tag", text: langName(rep.lang) }), T("original")),
    h("blockquote", { text: rep.text, lang: rep.lang }),
    rep.scores.length ? h("div", { class: "scores" }, rep.scores.flatMap((s) => [
      h("span", { text: cardLabel(s.card_id) }),
      h("progress", { max: "1", value: String(Math.max(0, Math.min(1, s.score))), "aria-label": cardLabel(s.card_id) }),
      h("span", { class: "n", text: s.score.toFixed(2) })])) : h("div", { text: T("no_scores") })));
  const o = data.nearest_other;
  if (o) {
    kids.push(h("div", { class: "other" },
      h("div", {}, T("nearest") + " ", h("b", { text: cardLabel(o.card_id) })),
      h("blockquote", { text: o.text, lang: o.lang }),
      h("div", { class: "sim-line", text: T("separate", { n: o.similarity.toFixed(2) }) })));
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

function renderHealth() {
  const el = document.getElementById("health");
  const k = healthState.key;
  el.classList.toggle("bad", k === "no_model" || k === "no_server");
  const d = healthState.d;
  setText(el, k === "ready" ? T("ready", { model: d.model, backend: d.backend, calls: d.calls }) : T(k));
}

async function health() {
  try {
    const d = await api("/api/health");
    healthState = d.status === "ok" ? { key: "ready", d } : { key: "no_model" };
  } catch { healthState = { key: "no_server" }; }
  renderHealth();
}

function renderStatic() {
  document.documentElement.lang = lang;
  document.title = `TravelSathi: ${T("board")}`;
  setText(document.getElementById("board-title"), T("board"));
  setText(document.getElementById("sim"), T("simulated"));
  setText(document.getElementById("lang-label"), T("language"));
  setText(document.getElementById("reset"), T("reset"));
  setText(empty, T("empty"));
  renderHealth();
}

function setLang(l) {
  lang = l;
  renderStatic();
  for (const r of rows.values()) if (r.job) patch(r, r.job);
}

function schedule() {
  clearInterval(timer);
  if (document.hidden) return;
  poll(); health();
  timer = setInterval(() => { poll(); }, 2000);
}

async function start() {
  content = await api("/api/content");
  const pick = document.getElementById("lang");
  for (const [code, name] of Object.entries(content.languages)) if (TEXT.board[code]) pick.append(h("option", { value: code, text: name }));
  const wanted = new URLSearchParams(location.search).get("lang");
  lang = [wanted, store.get("lang"), "en"].find(supported);
  pick.value = lang;
  pick.addEventListener("change", () => { if (!supported(pick.value)) return; store.set("lang", pick.value); setLang(pick.value); });
  renderStatic();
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
