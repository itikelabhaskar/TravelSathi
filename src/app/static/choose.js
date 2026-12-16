// After writing: is someone in danger, and which problem is it? Param 2's two best cards come back as picture cards.
import { h } from "./api.js";
import { app, cardOf, intent, isRail, say, tr } from "./core.js";
import { cardIcon, disc, icon } from "./icons.js";
import { show } from "./nav.js";
import { send } from "./sending.js";
import { goUrgent } from "./urgent.js";

const quote = (text) => h("blockquote", { class: "quote", tabindex: "0", text });

export function urgentQuestion(screen, view) {
  const urgentCard = view.s.suggestions.map((x) => cardOf(x.card_id)).find((c) => c && c.urgent);
  screen.append(h("h1", { text: tr("urgent_question") }), quote(view.s.text),
    h("div", { id: "actions", class: "two" },
      h("button", { class: "btn danger", type: "button", text: tr("yes"),
        onclick: () => goUrgent(intent(app.draft.text, urgentCard ? urgentCard.id : null, true)) }),
      h("button", { class: "btn ghost", type: "button", text: tr("no"), onclick: () => show({ name: "choose", s: view.s }, true) })));
}

export function choose(screen, view) {
  const { s } = view;
  const pick = (id) => (e) => send(intent(app.draft.text, id, false), e.currentTarget);
  const row = (id, kind) => h("button", { class: `btn ghost left ${kind}`, type: "button", onclick: pick(id) },
    disc(cardIcon(id), kind ? "disc" : "disc sm"), h("span", { text: say(cardOf(id).label) }));
  screen.append(h("h1", { text: tr(view.all ? "which_one" : "is_it_this") }), quote(s.text));
  if (view.offline) screen.append(h("p", { class: "note", text: tr("offline_pick") }));
  if (!s.sure) screen.append(h("p", { class: "note", text: tr("not_sure") }));
  if (!view.all) {
    screen.append(h("div", { id: "actions" }, s.suggestions.map((x) => row(x.card_id, "pick")),
      h("button", { class: "btn quiet", type: "button", onclick: () => show({ ...view, all: true }, true) },
        h("span", { text: tr("something_else") }), icon("chev"))));
    return;
  }
  const mode = isRail() ? "rail" : "air";
  screen.append(h("div", { class: "more" }, app.C.cards.filter((c) => c.mode === mode).map((c) => row(c.id, "")),
    h("button", { class: "btn", type: "button", text: tr("send_to_staff"), onclick: pick(null) })));
}
