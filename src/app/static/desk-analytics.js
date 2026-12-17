// Analytics: reports against jobs (reports linked to an existing issue), median minutes to accept and fix, top problems,
// problems per train and coach, repeat problems and how often passengers confirm a fix. All from /api/analytics.
import { api, h } from "./api.js";
import { desk, plural, tip, tripShort } from "./desk-common.js";

export const meta = { name: "Analytics", path: "/analytics" };

let el = {};
let first = true;

export function mount(root) {
  el = {};
  first = true;
  el.h1 = h("h1", { class: "big rise", tabindex: "-1" }, "Loading the numbers");
  el.h1.style.setProperty("--d", "1");
  el.sub = h("p", { class: "sub rise" });
  el.sub.style.setProperty("--d", "2");
  el.stats = h("div", { class: "stats wide rise" });
  el.stats.style.setProperty("--d", "3");
  el.bars = h("div", { class: "bars" });
  el.table = h("div", { class: "table-wrap" });
  el.more = h("div", { class: "facts" });
  const left = h("section", { class: "rise", "aria-labelledby": "top-h" }, h("h3", { class: "cap", id: "top-h", text: "Top problems, share of reports" }), el.bars, el.more);
  left.style.setProperty("--d", "4");
  const right = h("section", { class: "rise", "aria-labelledby": "unit-h" }, h("h3", { class: "cap", id: "unit-h", text: "Per train and coach" }), el.table);
  right.style.setProperty("--d", "5");
  root.append(el.h1, el.sub, el.stats, h("div", { class: "cols an" }, left, right));
}

const mins = (v) => (v == null ? null : v < 10 ? Number(v.toFixed(1)) : Math.round(v));

function stat(key, value, unit, word, tipText) {
  const shown = value == null ? "-" : String(value);
  const box = h("div", { class: "stat", tabindex: "0", "data-tip": tipText },
    h("span", { class: "v" }, h("b", { class: "num", "data-stat": key, text: shown }), unit && value != null ? h("small", { text: unit }) : null),
    h("span", { class: "grey", text: word }));
  return box;
}

export async function refresh() {
  const an = await api("/api/analytics");
  const sig = JSON.stringify(an);
  if (el.h1.dataset.sig === sig) return;
  el.h1.dataset.sig = sig;
  el.h1.textContent = an.reports ? `${plural(an.reports, "report")} became ${plural(an.jobs, "job")}` : "No reports yet";
  el.sub.textContent = an.reports
    ? `${plural(an.merged_duplicates, "report")} joined an existing job by issue, location and time. All trips since the last reset.`
    : "Numbers appear here as passengers report problems.";
  const rate = an.confirmation.rate;
  el.stats.replaceChildren(
    stat("reports", an.reports, "", "reports", "Every report saved: written, picture taps and \"Me too\" taps."),
    stat("jobs", an.jobs, "", "jobs", "One job per real problem in one coach. This is what staff work on."),
    stat("merged", an.merged_duplicates, "", "merged duplicates", `Reports that joined a job that already existed (reports minus jobs). Staff saw ${plural(an.jobs, "job")} instead of ${plural(an.reports, "message")}.`),
    stat("accept", mins(an.median_accept_min), "min", "median to accept", "Median minutes from a job's first report to a staff member accepting it."),
    stat("fix", mins(an.median_fix_min), "min", "median to fix", "Median minutes from a job's first report to staff marking it fixed."),
    stat("confirm", rate == null ? null : Math.round(rate * 100), "%", "confirmed fixed",
      `Of ${plural(an.confirmation.answers, "passenger answer")} after a fix, ${an.confirmation.fixed} said it was fixed.`));
  paintBars(an);
  paintTable(an);
  el.more.replaceChildren(
    h("p", {}, h("b", { class: "num", "data-stat": "repeat", text: String(an.repeat_problems) }), ` ${an.repeat_problems === 1 ? "repeat problem" : "repeat problems"}`,
      tip("Jobs where the same problem came back in the same coach after an earlier job on that trip.", "left")),
    h("p", {}, h("b", { class: "num", "data-stat": "reopened", text: String(an.reopened) }), ` ${an.reopened === 1 ? "repair" : "repairs"} reopened by passengers`,
      tip("Staff marked the job fixed, passengers said it was still broken, and the job went back to the crew.", "left")),
    h("p", {}, h("b", { class: "num", "data-stat": "answers", text: String(an.confirmation.answers) }),
      ` current ${an.confirmation.answers === 1 ? "answer" : "answers"}, ${an.confirmation.fixed} said fixed`,
      tip("Only the latest repair attempt counts. Reopening clears the previous answers.", "left")));
  first = false;
}

function paintBars(an) {
  if (!an.top_cards.length) { el.bars.replaceChildren(h("p", { class: "grey", text: "No problems reported yet." })); return; }
  el.bars.replaceChildren(...an.top_cards.map((c, i) => {
    const card = desk.cards.get(c.card_id);
    const pct = Math.round(c.share * 100);
    const fill = h("i", { class: first ? "fill grow" : "fill" });
    fill.style.width = `${pct}%`;
    fill.style.setProperty("--d", String(i));
    if (i === 0) fill.classList.add("acc");
    return h("div", { class: "bar", "data-card": c.card_id },
      h("span", {}, card ? card.label.en : c.card_id, h("small", { class: "grey", text: ` ${plural(c.reports, "report")}` })),
      h("i", { class: "track" }, fill), h("u", { class: "num", text: `${pct}%` }));
  }));
}

function paintTable(an) {
  if (!an.by_unit.length) { el.table.replaceChildren(h("p", { class: "grey", text: "No jobs yet." })); return; }
  const top = Math.max(...an.by_unit.map((u) => u.reports), 1);
  const body = [];
  for (const t of an.by_trip) {
    const trip = desk.trips.get(t.trip_id);
    body.push(h("tbody", {},
      h("tr", { class: "trip-row" }, h("th", { scope: "rowgroup", colspan: "2", text: trip ? `${trip.name}, ${tripShort(t.trip_id).split(", ")[1]}` : t.trip_id }),
        h("td", { class: "num", text: String(t.reports) }), h("td", { class: "num", text: String(t.jobs) }), h("td", {})),
      an.by_unit.filter((u) => u.trip_id === t.trip_id).map((u) => {
        const fill = h("i", { class: first ? "fill grow" : "fill" });
        fill.style.width = `${Math.round((u.reports / top) * 100)}%`;
        return h("tr", { "data-unit": `${u.trip_id}/${u.unit}` }, h("td", {}), h("th", { scope: "row", text: u.unit }),
          h("td", { class: "num", text: String(u.reports) }), h("td", { class: "num", text: String(u.jobs) }),
          h("td", { class: "spark" }, h("i", { class: "track" }, fill)));
      })));
  }
  el.table.replaceChildren(h("table", { class: "units" },
    h("caption", { class: "sr", text: "Reports and jobs per trip and coach" }),
    h("thead", {}, h("tr", {}, h("th", { scope: "col", text: "Trip" }), h("th", { scope: "col", text: "Coach" }),
      h("th", { scope: "col", class: "num", text: "Reports" }), h("th", { scope: "col", class: "num", text: "Jobs" }),
      h("th", { scope: "col" }, h("span", { class: "sr", text: "Share" })))),
    body));
}
