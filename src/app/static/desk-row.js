// One job row on the desk, used by the control room (compact) and the job queue (with the passengers' words and Why).
// Rows are keyed by job id and rebuilt only when something they show has changed, so focus and the Why panel survive refreshes.
import { api, h } from "./api.js";
import { cardLabel } from "./staff-core.js";
import { paintWhy } from "./staff-why.js";
import { written, writtenName } from "./written.js";
import { active, deskName, escalate, icon, openAssign, people, setStatus, staffOf, tags, timing, title, tripShort } from "./desk-common.js";

// /api/jobs/{id}/why per job, kept until the job gets another report. Gives the English gist and the Why panel.
const whyCache = new Map();
export function loadWhy(job) {
  const n = job.reports.length;
  const c = whyCache.get(job.id);
  if (c && c.n === n) return c.pending;
  const entry = { n, data: null, failed: false, pending: null };
  entry.pending = api(`/api/jobs/${job.id}/why`).then((d) => { entry.data = d; return d; }, () => { entry.failed = true; return null; });
  whyCache.set(job.id, entry);
  return entry.pending;
}
const whyOf = (id) => whyCache.get(id) || null;

// The English gist of one report: the card Param 2 found closest to it (a gist, not a translation).
function gist(job, rep) {
  const c = whyOf(job.id);
  const scored = c && c.data && c.data.reports.find((r) => r.id === rep.id);
  if (scored && scored.scores.length) return cardLabel(scored.scores[0].card_id);
  return null;
}

export function makeRow(id, compact, onAction) {
  const r = { id, compact, onAction, sig: "", job: null, open: false, why: { panel: null, data: null, failed: false } };
  r.grid = h("div", { class: "rw-grid" });
  r.el = h("li", { class: compact ? "rw compact" : "rw", "data-job": String(id) }, r.grid);
  if (!compact) {
    r.why.panel = h("div", { class: "why", id: `why-${id}`, hidden: true });
    r.el.append(r.why.panel);
  }
  return r;
}

function whyButton(r, job) {
  const btn = h("button", { type: "button", class: "why-btn", "data-act": "why", "aria-label": "Why grouped?",
    "aria-expanded": String(r.open), "aria-controls": `why-${job.id}` }, icon("info"), "Why?");
  btn.addEventListener("click", () => toggleWhy(r));
  return btn;
}

async function toggleWhy(r) {
  r.open = !r.open;
  r.el.classList.toggle("explaining", r.open);
  r.why.panel.hidden = !r.open;
  const btn = r.grid.querySelector("[data-act=why]");
  if (btn) btn.setAttribute("aria-expanded", String(r.open));
  if (!r.open) {
    r.why.panel.querySelector("details[open]")?.removeAttribute("open");
    return;
  }
  if (!whyOf(r.id)?.data) r.why.panel.replaceChildren(h("p", { class: "grey", text: "Loading reports…" }));
  await loadWhy(r.job);
  paintPanel(r);
}

function paintPanel(r) {
  const c = whyOf(r.id);
  if (!r.open || !c || (!c.data && !c.failed)) return;
  if (r.why.data === c.data && !c.failed && r.why.panel.querySelector(".rep")) return;
  r.why.data = c.data;
  r.why.failed = c.failed;
  paintWhy(r.why);
}

function texts(job) {
  const said = job.reports.filter((rep) => rep.text);
  const taps = job.reports.length - said.length;
  if (!said.length && !taps) return null;
  const shown = said.slice(0, 3).map((rep) => {
    const g = rep.lang === "en" ? null : gist(job, rep);
    return h("div", { class: "said" }, h("span", { class: "lang-tag", text: writtenName(written(rep)) }), h("span", { class: "orig", lang: rep.lang, text: rep.text }),
      g ? h("span", { class: "gist", lang: "en", text: g }) : null);
  });
  const more = [];
  if (said.length > 3) more.push(`${said.length - 3} more written`);
  if (taps) more.push(`${taps} reported without typing`);
  return h("div", { class: "txt" },
    h("p", { class: "cap" }, "In their words",
      h("span", { class: "tip", tabindex: "0", role: "note", "data-tip": "Each report as the passenger wrote it. The grey line is the English name of the card Param 2 found closest: a gist, not a translation." }, icon("info"))),
    h("div", { class: "saids" }, shown, more.length ? h("p", { class: "more grey", text: more.join(", ") }) : null));
}

function primary(r, job) {
  if (!active(job)) return null;
  const after = r.onAction;
  if (!job.assigned_to) {
    return h("button", { type: "button", class: "pill-btn", "data-act": "assign", onclick: () => openAssign(job, after) }, "Assign");
  }
  if (r.compact) {
    return h("button", { type: "button", class: "pill-btn ghost", "data-act": "assign", onclick: () => openAssign(job, after) }, "Reassign");
  }
  if (job.status === "open") {
    return h("button", { type: "button", class: "pill-btn", "data-act": "accept", onclick: (e) => setStatus(job, "accepted", e.currentTarget, after) }, "Accept");
  }
  return h("button", { type: "button", class: "pill-btn", "data-act": "fixed", onclick: (e) => setStatus(job, "fixed", e.currentTarget, after) }, "Mark fixed");
}

function escalateBtn(r, job) {
  if (!active(job) || job.escalated) return null;
  return h("button", { type: "button", class: "pill-btn red", "data-act": "escalate",
    "data-tip": "Send this job to the divisional duty officer. Use it when the job is stuck or unsafe.",
    onclick: (e) => escalate(job, e.currentTarget, r.onAction) }, icon("up"), "Escalate");
}

function who(r, job) {
  const person = staffOf(job.assigned_to);
  const name = person ? person.name : "Unassigned";
  if (r.compact) return null;
  if (!active(job)) return h("p", { class: "who grey", text: person ? person.name : "Nobody assigned" });
  const btn = h("button", { type: "button", class: person ? "who-btn" : "who-btn none", "data-act": "who",
    "aria-label": person ? `Assigned to ${person.name}. Change` : "Unassigned. Choose someone",
    "data-tip": person ? `${person.role}. Press to give the job to someone else.` : "Nobody has this job yet. Press to choose someone.",
    onclick: () => openAssign(job, r.onAction) }, icon("person"), h("span", { text: name }));
  return h("div", { class: "who" }, btn);
}

// ctx: { now, fresh: bool (flash), newest: bool (beating dot) }
export function patchRow(r, job, ctx) {
  const t = timing(job, ctx.now);
  const c = whyOf(job.id);
  const sig = JSON.stringify([job.status, job.people, job.reports.length, job.assigned_to, job.escalated, job.overdue, job.urgent,
    job.reopened, job.repeat, job.yes, job.no, t.big, t.word, ctx.newest, c && !!c.data]);
  r.job = job;
  r.el.dataset.status = job.status;
  r.el.classList.toggle("late", job.overdue);
  if (ctx.fresh) {
    r.el.classList.remove("flash");
    void r.el.offsetWidth;
    r.el.classList.add("flash");
  }
  if (sig === r.sig) return;
  r.sig = sig;
  const focused = r.grid.contains(document.activeElement) ? document.activeElement.dataset.act : null;
  const person = staffOf(job.assigned_to);
  const meta = [tripShort(job.trip_id), people(job.people), `${deskName(job.desk)} desk`];
  if (r.compact) meta.push(person ? `with ${person.name}` : "unassigned");
  const head = h(r.compact ? "h3" : "h2", { class: "ttl" },
    ctx.newest ? h("span", { class: "dot red beat", title: "Newest urgent job" }) : null,
    ctx.newest ? h("span", { class: "sr", text: "Newest urgent job: " }) : null,
    h("span", { text: title(job) }));
  const heading = r.compact ? head : h("div", { class: "job-heading" }, head, whyButton(r, job));
  const tagEls = tags(job);
  r.grid.replaceChildren(...[
    h("div", { class: "main" }, heading, h("p", { class: "m", text: meta.join(" · ") }),
      tagEls.length ? h("div", { class: "tags" }, tagEls) : null, r.compact ? null : texts(job), r.extra || null),
    h("div", { class: "time" },
      h("p", { class: `t num ${t.cls}`, tabindex: "0", "data-tip": t.tip, "data-act": "timer" }, t.big, t.unit ? h("small", { text: " " + t.unit }) : null),
      h("p", { class: `st ${t.cls}` }, icon(t.icon), t.word)),
    who(r, job),
    h("div", { class: "acts" }, primary(r, job), escalateBtn(r, job))].filter(Boolean));
  if (focused) { const el = r.grid.querySelector(`[data-act="${focused}"]`); if (el) el.focus(); }
  if (!r.compact) {
    if (job.reports.some((rep) => rep.text && rep.lang !== "en") && (!c || c.n !== job.reports.length)) {
      loadWhy(job).then(() => { if (r.job === job) patchRow(r, job, { ...ctx, fresh: false }); paintPanel(r); });
    } else if (r.open) {
      paintPanel(r);
    }
  }
}

// Keeps a <ul> in the given order with one row per job; returns the rows by id.
export function syncList(ul, rows, jobs, compact, onAction, ctx) {
  const keep = new Set(jobs.map((j) => j.id));
  for (const [id, r] of rows) if (!keep.has(id)) { r.el.remove(); rows.delete(id); }
  jobs.forEach((job, i) => {
    let r = rows.get(job.id);
    if (!r) {
      r = makeRow(job.id, compact, onAction);
      r.el.classList.add("rise");
      r.el.style.setProperty("--d", String(Math.min(i, 8)));
      rows.set(job.id, r);
    }
    patchRow(r, job, { now: ctx.now, fresh: ctx.fresh.has(job.id), newest: ctx.newest === job.id });
  });
  const order = jobs.map((j) => rows.get(j.id).el);
  const now = [...ul.children].filter((el) => el.dataset.job);
  if (order.length !== now.length || order.some((el, i) => el !== now[i])) {
    for (const el of now) if (!order.includes(el)) el.remove();
    order.forEach((el) => ul.append(el));
  }
  return rows;
}
