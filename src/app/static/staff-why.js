// The Why panel: each report in the passenger's own words, the shares of the closest cards, and the nearest other job.
import { h } from "./api.js";
import { T, cardLabel, langName } from "./staff-core.js";

const said = (rep) => h("blockquote", { text: rep.text, lang: rep.lang });
const tag = (lang) => h("span", { class: "lang-tag", lang, text: langName(lang) });

// Shares run from 0 to 1 and are shown as whole percentages; the first is the card that was chosen or came closest.
function shares(scores) {
  return h("div", { class: "scores" }, scores.flatMap((s) => {
    const share = Math.max(0, Math.min(1, s.score));
    return [h("span", { text: cardLabel(s.card_id) }),
      h("progress", { max: "1", value: String(share), "aria-label": cardLabel(s.card_id) }),
      h("span", { class: "n", text: `${Math.round(share * 100)}%` })];
  }));
}

// Paints from the stored reply in the language chosen now, so a late reply never shows an old language.
export function paintWhy(r) {
  if (r.failed) { r.panel.replaceChildren(h("p", { text: T("why_failed") })); return; }
  if (!r.data) return;
  const kids = r.data.reports.map((rep) => (rep.text
    ? h("div", { class: "rep" }, h("p", { class: "by" }, tag(rep.lang), T("original")), said(rep),
      rep.scores.length ? shares(rep.scores) : h("p", { class: "by", text: T("no_scores") }))
    : h("div", { class: "rep" }, h("p", { class: "by" }, tag(rep.lang), T("me_too")))));
  const o = r.data.nearest_other;
  if (o) {
    kids.push(h("div", { class: "other" }, h("p", {}, T("nearest") + " ", h("b", { text: cardLabel(o.card_id) })), said(o),
      h("p", { class: "sim-line", text: T("separate", { n: o.similarity.toFixed(2) }) })));
  }
  r.panel.replaceChildren(h("p", { class: "why-summary",
    text: "Same trip, location and issue within 90 minutes. Repeat reports count once per passenger. Scores show relative matches for typed reports." }), ...kids);
}
