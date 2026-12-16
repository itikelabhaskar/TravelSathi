// One job as its reporter sees it: nameboard, signal, times, the question, refund steps and the record to share.
// It is built once and patched in place, so an update never moves focus or restarts a refund question.
import { h } from "./api.js";
import { app, boardNames, clock, people, say, stateWords, tr } from "./core.js";
import { nameboard } from "./board.js";
import { signal } from "./signal.js";
import { home, keepPlace, nav } from "./nav.js";
import { rulesOf, saved } from "./sending.js";
import { mountRule } from "./rule-card.js";
import { shareRecord } from "./share.js";
import * as updates from "./updates.js";

export const job = (screen, view) => {
  const box = h("div");
  screen.append(box);
  jobPanel(box, view);
};

const setText = (el, s) => { if (el.textContent !== s) el.textContent = s; };
export const times = (j) => [["first_reported", j.first_at], ["accepted_at", j.accepted_at], ["fixed_at", j.fixed_at]]
  .filter(([, at]) => at).map(([key, at]) => tr(key, { time: clock(at) }));

// view: {id, item, people, fresh}. item is the report just sent, used until the first update arrives.
export function jobPanel(host, view) {
  const known = updates.get(view.id);
  if (!known && !view.item) { host.replaceChildren(h("p", { class: "soft", text: "…" })); nav.live = () => updates.get(view.id) && jobPanel(host, view); return; }
  const about = known || view.item;
  const light = signal(true);
  const words = h("p", { class: "state-words", tabindex: "-1" });
  const count = h("p", { class: "count" });
  const when = h("ul", { class: "times" });
  const ask = h("section", { class: "ask", hidden: true });
  const note = view.fresh && h("h1", { class: "saved", text: saved(view.people) });
  const done = h("p", { class: "copied", role: "status" });
  const share = h("button", { class: "btn ghost", type: "button", text: tr("share_record"), disabled: !known, onclick: async () => {
    done.textContent = "";
    if (await shareRecord(updates.get(view.id)) === "copied") done.textContent = tr("copied");
  } });
  const refunds = h("div", { class: "refunds" });
  host.className = "jobview";
  host.replaceChildren(...[note, nameboard({ unit: about.unit, names: boardNames(about), big: true, heading: note ? "h2" : "h1" }),
    h("div", { class: "facts" }, light.el, h("div", {}, words, count, when)), ask, refunds,
    h("section", { class: "record" }, share, done, h("p", { class: "soft", text: tr("record_note") })),
    h("button", { class: "btn quiet", type: "button", text: tr("back"), onclick: home })].filter(Boolean));
  mountRefunds(refunds, view.id, about.urgent);

  const paint = () => {
    const j = updates.get(view.id);
    if (!j) { light.set(null); setText(words, "…"); setText(count, people(view.people)); return; }
    if (note) { if (j.status === "open" && !j.reopened) setText(note, saved(Math.max(j.people, view.people))); else note.hidden = true; }
    light.set(j.status);
    setText(words, stateWords(j));
    setText(count, people(j.people));
    if (when.textContent !== times(j).join("")) when.replaceChildren(...times(j).map((text) => h("li", { text })));
    share.disabled = false;
    paintAsk(ask, j, words);
  };
  nav.live = () => keepPlace(paint);
  paint();
}

// The question while staff say it is fixed. The answer stays changeable; a confirmed job keeps only "Still broken".
function paintAsk(box, j, words) {
  const mine = updates.myAnswer(j);
  const sig = `${j.status} ${mine}`;
  if (box.dataset.sig === sig) return;
  const had = box.contains(document.activeElement) && document.activeElement.dataset.fixed;
  box.dataset.sig = sig;
  box.hidden = j.status !== "fixed" && j.status !== "closed";
  if (box.hidden) { box.replaceChildren(); if (had) words.focus({ preventScroll: true }); return; }
  const choice = (key, fixed, kind = "ghost") => h("button", { class: `btn ${kind}`, type: "button", "data-fixed": String(fixed), text: tr(key),
    "aria-pressed": String(mine === fixed), onclick: () => updates.answer(j.job_id, fixed) });
  const fixedNow = j.status === "fixed";
  box.classList.toggle("settled", !fixedNow);
  box.replaceChildren(...(fixedNow ? [h("h2", { text: tr("is_it_fixed") }),
    h("div", { class: "two" }, choice("yes_fixed", true), choice("still_broken", false)),
    mine != null && h("p", { class: "soft", role: "status", text: tr("thanks_answer") })] : [choice("still_broken", false, "quiet")]).filter(Boolean));
  if (had) (box.querySelector(`[data-fixed="${had}"]`) || words).focus({ preventScroll: true });
}

function mountRefunds(box, id, urgent) {
  const ids = rulesOf(id);
  if (!ids.length && !urgent) box.append(h("p", { class: "soft", text: tr("no_rule") }));
  for (const ruleId of ids) {
    const rule = app.C.rules.find((r) => r.id === ruleId);
    if (!rule) continue;
    const host = h("section", { "aria-label": say(rule.title) });
    box.append(host);
    // For the AC rule the passenger has already told us the first two facts.
    mountRule(host, { rule, content: app.C, lang: app.lang, prefill: ruleId === "R-AC" ? { ac_failed_on_my_trip: true, still_on_train: true } : {} });
  }
}
