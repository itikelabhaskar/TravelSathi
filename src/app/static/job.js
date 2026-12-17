// One job as its reporter sees it: picture and name, the four-step strip, times, the question, refund help and the record to share.
// It is built once and patched in place, so an update never moves focus or restarts a refund question.
import { h } from "./api.js";
import { app, clock, isRail, issue, people, place, recordNote, say, stateWords, tr } from "./core.js";
import { cardIcon, disc, icon } from "./icons.js";
import { steps } from "./steps.js";
import { home, keepPlace, nav } from "./nav.js";
import { rulesOf, saved } from "./sending.js";
import { mountRule } from "./rule-card.js";
import { shareRecord } from "./share.js";
import { tteButton } from "./tte.js";
import { official } from "./more.js";
import * as updates from "./updates.js";

export const job = (screen, view) => {
  const box = h("div");
  screen.append(box);
  jobPanel(box, view);
};

const setText = (el, s) => { if (el.textContent !== s) el.textContent = s; };
export const times = (j) => [["first_reported", j.first_at], ["accepted_at", j.accepted_at], ["fixed_at", j.fixed_at]]
  .filter(([, at]) => at).map(([key, at]) => tr(key, { time: clock(at) }));

// The passenger sees a single label. The share sheet retains the English copy.
function head(about, heading) {
  const name = issue(about);
  const where = `${isRail(about.trip_id) ? tr("coach") + " " : ""}${place(about.unit)}`;
  return h("div", { class: "head" }, disc(cardIcon(about.card_id, about.urgent), "disc big"),
    h("div", {}, h(heading, { class: "issue", text: name }),
      h("p", { class: "where", text: where })),
    h("button", { class: "btn quiet back-home", type: "button", text: tr("back"), onclick: home }));
}

// view: {id, item, people, fresh}. item is the report just sent, used until the first update arrives.
export function jobPanel(host, view) {
  const known = updates.get(view.id);
  if (!known && !view.item) { host.replaceChildren(h("p", { class: "soft", text: "…" })); nav.live = () => updates.get(view.id) && jobPanel(host, view); return; }
  const about = known || view.item;
  host.dataset.job = view.id;
  const strip = steps();
  const words = h("p", { class: "state-words", tabindex: "-1" });
  const count = h("p", { class: "count", tabindex: "0", "data-tip": tr("tip_people") });
  const when = h("ul", { class: "times" });
  const ask = h("section", { class: "ask", hidden: true });
  const noteText = h("span");
  const note = view.fresh && h("h1", { class: "saved" }, h("span", { class: "ok-disc", "aria-hidden": "true" }, icon("check")), noteText);
  const done = h("p", { class: "copied", role: "status" });
  const share = h("button", { class: "btn ghost", type: "button", disabled: !known, onclick: async () => {
    done.textContent = "";
    if (await shareRecord(updates.get(view.id)) === "copied") done.textContent = tr("copied");
  } }, icon("share"), h("span", { text: tr("share_record") }));
  const refunds = h("div", { class: "refunds" });
  host.className = "jobview";
  const history = h("details", { class: "history" }, h("summary", { text: tr("history") }), when);
  history.append(h("p", { class: "soft", text: recordNote(about) }));
  const own = !about.card_id && !about.urgent && view.item?.text;   // sent without an issue: show what was written
  host.replaceChildren(...[note, head(about, note ? "h2" : "h1"), own && h("blockquote", { class: "quote", text: own }),
    h("section", { class: "progress" }, strip.el, h("div", { class: "now" }, words, count)), ask,
    about.card_id === "rail-no-cooling" && h("aside", { class: "evidence" }, icon("doc"), h("span", { text: tr("now_evidence") }),
      tteButton({ tripId: about.trip_id, unit: about.unit, firstAt: () => updates.get(view.id)?.first_at })),
    h("section", { class: "record" }, history, share, done),
    refunds].filter(Boolean));
  if (note) setText(noteText, saved(view.people));
  mountRefunds(refunds, view.id, about.urgent, about.card_id);

  const paint = () => {
    const j = updates.get(view.id);
    if (!j) { strip.set(null); setText(words, "…"); setText(count, people(view.people)); return; }
    if (note) { if (j.status === "open" && !j.reopened) setText(noteText, saved(Math.max(j.people, view.people))); else note.hidden = true; }
    strip.set(j);
    words.dataset.s = j.status === "open" && j.reopened ? "reopened" : j.status;
    setText(words, stateWords(j));
    if (count.textContent !== people(j.people)) count.replaceChildren(icon("people"), people(j.people));
    if (when.textContent !== times(j).join("")) when.replaceChildren(...times(j).map((text) => h("li", { text })));
    share.disabled = false;
    paintAsk(ask, j, words);
  };
  nav.live = () => keepPlace(paint);
  paint();
}

// The question while staff say it is fixed: thumbs up and thumbs down, with words. The answer stays changeable;
// a confirmed job keeps only "Still broken".
function paintAsk(box, j, words) {
  const mine = updates.myAnswer(j);
  const sig = `${j.status} ${mine}`;
  if (box.dataset.sig === sig) return;
  const had = box.contains(document.activeElement) && document.activeElement.dataset.fixed;
  box.dataset.sig = sig;
  box.hidden = j.status !== "fixed" && j.status !== "closed";
  if (box.hidden) { box.replaceChildren(); if (had) words.focus({ preventScroll: true }); return; }
  const choice = (key, fixed, kind) => h("button", { class: `btn ${kind}`, type: "button", "data-fixed": String(fixed),
    "aria-pressed": String(mine === fixed), onclick: () => updates.answer(j.job_id, fixed) },
  icon(fixed ? "up" : "down"), h("span", { text: tr(key) }));
  const fixedNow = j.status === "fixed";
  box.classList.toggle("settled", !fixedNow);
  box.replaceChildren(...(fixedNow ? [h("h2", { text: tr("is_it_fixed") }),
    h("div", { class: "two thumbs" }, choice("yes_fixed", true, "thumb yes"), choice("still_broken", false, "thumb no")),
    mine != null && h("p", { class: "soft", role: "status", text: tr(mine ? "answer_wait" : "thanks_answer") })] : [choice("still_broken", false, "quiet")]).filter(Boolean));
  if (had) (box.querySelector(`[data-fixed="${had}"]`) || words).focus({ preventScroll: true });
}

// Issues with no interactive rule but with an official text about what the passenger is owed.
const OFFICIAL = { "air-belt": "Q-BAG", "air-bag-missing": "Q-BAG" };

// Refund help: each linked rule asks its missing facts, then shows the next step and the form to use.
function mountRefunds(box, id, urgent, card) {
  const ids = rulesOf(id);
  const text = OFFICIAL[card];
  if (!ids.length && text) { official(box, [{ id: text }], false); return; }
  if (!ids.length && !urgent) { box.append(h("p", { class: "soft", text: tr("no_rule") })); return; }
  const rules = ids.map((ruleId) => app.C.rules.find((r) => r.id === ruleId)).filter(Boolean);
  if (rules.length > 1) box.append(h("h2", { class: "refund-head" }, icon("rupee"), h("span", { text: tr("refund_help") })));
  for (const [index, rule] of rules.entries()) {
    const host = h("section", { "aria-label": say(rule.title) });
    if (rule.id === "R-AC") {
      const other = h("button", { class: "btn quiet recheck", type: "button", text: tr("edit_facts"), onclick: () => {
        const fresh = h("section", { "aria-label": say(rule.title) });
        host.replaceWith(fresh);
        other.remove();
        mountRule(fresh, { rule, content: app.C, lang: app.lang });
      }});
      box.append(other);
    }
    if (index === 0) box.append(host);
    else box.append(h("details", { class: "alt-rule" }, h("summary", { text: say(rule.title) }), host));
    // Offer the onboard shortcut, with an explicit way to recheck both assumptions.
    mountRule(host, { rule, content: app.C, lang: app.lang, prefill: rule.id === "R-AC" ? { ac_failed_on_my_trip: true, still_on_train: true } : {} });
  }
}
