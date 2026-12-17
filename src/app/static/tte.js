// "Show this to the TTE": the certificate request in large type, so nobody has to explain it aloud in a shared language.
// English and Hindi for the examiner, then the passenger's own language so they know what it says.
import { h } from "./api.js";
import { app, clock, day, trip } from "./core.js";
import { icon } from "./icons.js";

const line = (key, lang, vars = {}) => Object.entries(vars).reduce((s, [k, v]) => s.replaceAll(`{${k}}`, v),
  app.C.strings[key][lang] || app.C.strings[key].en);

export function tteButton({ tripId = app.tripId, unit = app.unit, firstAt = () => null } = {}) {
  return h("button", { class: "btn ghost tte", type: "button", onclick: () => {
    const journey = trip(tripId);
    const vars = { train: journey.name, unit };
    const at = firstAt();
    const card = h("dialog", { class: "tte-card", "aria-label": line("tte_show", app.lang) },
      [...new Set(["en", "hi", app.lang])].map((lang, i) => h("p", { lang, class: i < 2 ? "big" : "own", text: line("tte_text", lang, vars) })),
      h("p", { class: "soft", text: [day(journey.date), at && line("first_reported", app.lang, { time: clock(at) })].filter(Boolean).join(" · ") }),
      h("button", { class: "btn", type: "button", text: line("tte_close", app.lang), onclick: () => card.close() }));
    card.addEventListener("close", () => card.remove());
    document.body.append(card);
    card.showModal();
  } }, icon("doc"), h("span", { text: line("tte_show", app.lang) }));
}
