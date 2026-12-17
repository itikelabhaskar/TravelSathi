// Explain the grouping decision separately from Param 2's category scores.
import { h } from "./api.js";
import { T, board, cardLabel } from "./staff-core.js";
import { written, writtenName } from "./written.js";

const said = rep => h("blockquote", { text: rep.text, lang: rep.lang });
const tag = rep => h("span", { class: "lang-tag", text: writtenName(written(rep), board.lang) });

function scoreRow(score) {
  const value = Math.max(0, Math.min(1, score.score));
  const label = cardLabel(score.card_id);
  return h("div", { class: "scores" },
    h("span", { text: label }),
    h("progress", { max: "1", value: String(value), "aria-label": label }),
    h("span", { class: "n", text: Math.round(value * 100) + "%" }));
}

function report(rep, chosen) {
  if (!rep.text) {
    return h("div", { class: "rep tapped" }, tag(rep), h("span", { text: T("me_too") }));
  }
  return h("div", { class: "rep" },
    h("div", { class: "message" }, tag(rep), said(rep)),
    rep.scores.length && chosen && rep.scores[0].card_id !== chosen
      ? h("p", { class: "by", text: `Passenger chose “${cardLabel(chosen)}”. Param 2’s first suggestion was different.` }) : null,
    rep.scores.length ? scoreRow(rep.scores[0]) : h("span", { class: "by", text: T("no_scores") }));
}

function comparison(reports) {
  const scored = reports.filter(rep => rep.text && rep.scores.length);
  if (!scored.length) return null;
  return h("details", { class: "comparison" },
    h("summary", { text: "Compare all matches" }),
    h("p", { class: "by", text: "Param 2 puts the issues in order of fit. The percentages are only for comparing them. Passengers choose the issue." }),
    scored.map(rep => h("div", { class: "comparison-row" },
      h("div", { class: "message" }, tag(rep), said(rep)), rep.scores.map(scoreRow))));
}

export function paintWhy(r, chosen = r.job?.card_id) {
  if (r.failed) { r.panel.replaceChildren(h("p", { text: T("why_failed") })); return; }
  if (!r.data) return;
  const { reports, nearest_other: other } = r.data;
  const multiple = reports.length > 1;
  const header = h("div", { class: "why-summary" },
    h("h3", { text: multiple ? reports.length + " reports → 1 job" : "Report match" }),
    multiple && h("p", { text: "Same issue and location on this trip within 90 min." }));
  const group = h("div", { class: "evidence-list" }, reports.map(rep => report(rep, chosen)));
  const separate = other && h("div", { class: "other" },
    h("p", {}, T("nearest") + " ", h("b", { text: cardLabel(other.card_id) })), said(other),
    h("p", { class: "sim-line", text: T("separate", { n: other.similarity.toFixed(2) }) }));
  r.panel.replaceChildren(...[header, group, comparison(reports), separate].filter(Boolean));
}
