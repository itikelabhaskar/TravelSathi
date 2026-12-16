// Urgent: the helpline shows first and stays; the report goes out behind it and its job follows below.
import { h } from "./api.js";
import { isRail, tr } from "./core.js";
import { icon } from "./icons.js";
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
  if (view.started) view.paint(); else send(view);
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
