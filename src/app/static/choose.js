// After writing: is someone in danger, and which problem is it? Param 2's two best cards come back as picture cards.
import { h } from "./api.js";
import { app, cardOf, intent, isRail, say, tr } from "./core.js";
import { cardIcon, disc, icon } from "./icons.js";
import { show } from "./nav.js";
import { send } from "./sending.js";
import { goUrgent } from "./urgent.js";
import { written } from "./written.js";

const quote = (text) => h("blockquote", { class: "quote", tabindex: "0", text });

// Wrote in Tamil with the app in English? One tap turns the app to Tamil and keeps this screen.
const SHOW_IN = { en: "Show in English", hi: "हिन्दी में दिखाएँ", ta: "தமிழில் பார்க்க", te: "తెలుగులో చూపించు", mr: "मराठीत दाखवा" };
const switchers = (text) => {
  const offer = written({ text, lang: app.lang }).filter((l) => SHOW_IN[l] && l !== app.lang);
  return offer.length ? [h("div", { class: "switch" }, offer.map((l) => h("button", { class: "btn ghost", type: "button", lang: l, text: SHOW_IN[l],
    onclick: () => document.querySelector(`#lang [data-lang=${l}]`).click() })))] : [];
};

export function urgentQuestion(screen, view) {
  const urgentCard = view.s.suggestions.map((x) => cardOf(x.card_id)).find((c) => c && c.urgent);
  screen.append(h("h1", { text: tr("urgent_question") }), quote(view.s.text), ...switchers(view.s.text),
    h("div", { id: "actions", class: "two" },
      h("button", { class: "btn danger", type: "button", text: tr("yes"),
        onclick: () => goUrgent(intent(view.s.text, urgentCard ? urgentCard.id : null, true)) }),
      h("button", { class: "btn ghost", type: "button", text: tr("no"), onclick: () => show({ name: "choose", s: view.s }, true) })));
}

export function choose(screen, view) {
  const { s } = view;
  const pick = (id) => (e) => {
    const card = cardOf(id);
    if (card?.urgent) return goUrgent(intent(s.text || say(card.label), id, true));
    send(intent(s.text || "", id, false), e.currentTarget);
  };
  const row = (id, kind, share) => h("button", { class: `btn ghost left ${kind}`, type: "button", onclick: pick(id) },
    disc(cardIcon(id), kind ? "disc" : "disc sm"), h("span", { text: say(cardOf(id).label) }),
    share >= 0.01 && h("small", { class: "share", "aria-hidden": "true", text: `${Math.round(share * 100)}%` }));
  screen.append(h("h1", { text: tr(view.shortcut ? "confirm_issue" : "report_review") }));
  if (s.text) screen.append(quote(s.text), ...switchers(s.text));
  const edit = () => h("button", { class: "btn quiet edit", type: "button", text: tr("back_review"), onclick: () => history.back() });
  if (view.weak && !view.all) {
    screen.append(h("p", { class: "note", text: tr("not_sure") }),
      h("div", { id: "actions" }, h("button", { class: "btn", type: "button", text: tr("back_review"), onclick: () => history.back() }),
        h("button", { class: "btn ghost", type: "button", text: tr("tell_us"), onclick: () => show({ ...view, all: true }, true) })));
    return;
  }
  if (view.manual) screen.append(h("p", { class: "note", text: tr("manual_note") }));
  else screen.append(h("p", { class: "soft", text: tr("send_hint") }));
  if (view.all) screen.append(edit());
  if (view.offline) screen.append(h("p", { class: "note", text: tr("offline_pick") }));
  if (!view.all && !s.sure) screen.append(h("p", { class: "note", text: tr("not_sure") }));
  if (!view.all) {
    if (s.text && !view.shortcut && !view.manual) screen.append(h("p", { class: "label by-param", text: tr("matched_by") }));
    screen.append(h("div", { id: "actions" }, s.suggestions.map((x) => row(x.card_id, "pick", s.text && !view.shortcut && !view.manual ? x.score : null)),
      h("button", { class: "btn quiet", type: "button", onclick: () => show({ ...view, all: true }, true) },
        h("span", { text: tr("something_else") }), icon("chev"))));
    screen.append(edit());
    return;
  }
  const mode = isRail() ? "rail" : "air";
  screen.append(h("div", { class: "more" }, app.C.cards.filter((c) => c.mode === mode).map((c) => row(c.id, "")),
    s.text ? h("button", { class: "btn", type: "button", text: tr("send_to_staff"), onclick: pick(null) }) : null));
}
