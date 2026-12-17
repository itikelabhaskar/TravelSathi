// Urgent: the helpline shows first and stays. A report that already says what is wrong goes out behind it at once.
// From the header button the passenger picks what is wrong first, so a stray tap alerts nobody and the right desk gets it.
import { h } from "./api.js";
import { app, intent, isRail, say, tr } from "./core.js";
import { cardIcon, disc, icon } from "./icons.js";
import { current, nav, show } from "./nav.js";
import { outbox, watchFor } from "./sending.js";
import { jobPanel } from "./job.js";

export function goUrgent(report) {
  if (current()?.name !== "urgent") show({ name: "urgent", report });
}

// The helpline numbers in the sentence can be tapped to call.
function callable(text) {
  return text.split(/\b(139|112)\b/).map((part) => (/^(139|112)$/.test(part) ? h("a", { href: `tel:${part}`, text: part }) : part));
}

// The helpline first, as one big call button, then the same words with every number callable.
export function urgent(screen, view) {
  const status = h("div", { class: "status" });
  const n = isRail() ? "139" : "112";
  screen.append(h("h1", { class: "urgent-head" }, icon("danger"), h("span", { text: tr("urgent_button") })),
    h("a", { class: "btn call", href: `tel:${n}` }, icon("phone"), h("span", { text: tr("call_n", { n }) })),
    h("p", { class: "urgent-block", role: "alert" }, callable(tr(isRail() ? "urgent_rail" : "urgent_air"))), status);
  view.paint = () => paint(view, status);
  if (view.started) view.paint(); else if (view.report) send(view); else choices(view, status);
}

function choices(view, box) {
  const tile = (card) => h("button", { class: "btn ghost left card-row urgent", type: "button", "data-danger": card?.id || "other", onclick: () => {
    view.report = intent(app.draft.text.trim() || (card ? say(card.label) : tr("urgent_button")), card?.id || null, true);
    send(view);
  } }, disc(cardIcon(card?.id, true), "disc sm"), h("span", { text: card ? say(card.label) : tr("urgent_other") }));
  const mode = isRail() ? "rail" : "air";
  const first = (c) => (c.id.endsWith("-medical") ? 0 : 1);
  box.replaceChildren(h("h2", { text: tr("urgent_tell") }),
    h("div", { class: "more cards" }, ...app.C.cards.filter((c) => c.mode === mode && c.urgent).sort((a, b) => first(a) - first(b)).map(tile), tile(null)));
}

function paint(view, box) {
  if (current() !== view || !box.isConnected) return;
  nav.live = null;
  if (view.res) jobPanel(box, { id: view.res.job_id, item: view.report, people: view.res.people, fresh: true });
  else if (view.dropped) box.replaceChildren(h("p", { class: "err", role: "alert", text: tr("failed") }));
  else if (view.failed) box.replaceChildren(h("button", { class: "btn ghost retry", type: "button", text: tr("retry"), onclick: () => send(view) }));
  else box.replaceChildren(h("p", { class: "soft", text: "…" }));
}

function send(view) {
  view.started = true;
  view.failed = false;
  const item = outbox.submit(view.report);
  const settle = (change) => { Object.assign(view, change); view.paint(); return current() === view; };
  watchFor(item.client_id, {
    sent: (res) => settle({ res }),
    queued: () => { settle({ failed: true }); },
    dropped: () => settle({ dropped: true }),
  });
  view.paint();
}
