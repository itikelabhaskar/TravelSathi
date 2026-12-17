// Control room: how many jobs need the officer, the route line with the train and its coaches, a worst-first list
// and today's numbers.
import { api, h } from "./api.js";
import { active, day, desk, icon, plural, store, svg, tip, tripCode, urgentNews, worstFirst } from "./desk-common.js";
import { syncList } from "./desk-row.js";

export const meta = { name: "Control room", path: "" };

let el = {};
let rows = new Map();
let routeSig = "";
let tripId = null;
let linked = new URLSearchParams(location.search).get("trip");   // a link to one trip wins once, then the choice is saved
let again = () => {};

const pickTrip = (id) => (desk.trips.has(id) ? id : desk.tripList[0].id);

export function mount(root, refresh) {
  again = refresh;
  rows = new Map();
  routeSig = "";
  tripId = pickTrip(linked || store.get("trip"));
  if (linked) store.set("trip", tripId);
  linked = null;
  el = {};
  el.h1 = h("h1", { class: "big rise", tabindex: "-1" }, "Loading the control room");
  el.h1.style.setProperty("--d", "1");
  el.sub = h("p", { class: "sub rise" });
  el.sub.style.setProperty("--d", "2");
  el.trips = h("div", { class: "trips rise", role: "group", "aria-label": "Choose a train or flight" },
    desk.tripList.map((t) => {
      const b = h("button", { type: "button", class: "trip", "data-trip": t.id, "aria-pressed": String(t.id === tripId) },
        h("b", { text: tripCode(t) }), h("span", { class: "grey", text: day(t.date) }), h("span", { class: "count num", "aria-hidden": "true" }),
        h("span", { class: "sr count-sr" }));
      b.addEventListener("click", () => choose(t.id));
      return b;
    }));
  el.trips.style.setProperty("--d", "2");
  el.route = h("figure", { class: "route rise" });
  el.route.style.setProperty("--d", "3");
  el.coaches = h("ul", { class: "coaches rise", "aria-label": "Coaches and their open problems" });
  el.coaches.style.setProperty("--d", "3");
  el.list = h("ul", { class: "rows", "aria-label": "Open jobs on this trip, worst first" });
  el.empty = h("p", { class: "empty grey", hidden: true }, icon("check"), "Nothing open on this trip.");
  el.stats = h("div", { class: "stats" });
  el.bars = h("div", { class: "bars" });
  el.notes = h("div", { class: "notes" });
  const listCol = h("section", { class: "list-col rise", "aria-labelledby": "worst-h" },
    h("h3", { class: "cap", id: "worst-h", text: "Worst first" }), el.list, el.empty);
  listCol.style.setProperty("--d", "4");
  const today = h("section", { class: "today rise", "aria-labelledby": "today-h" },
    h("h3", { class: "cap", id: "today-h", text: "Today, all trips" }), el.stats,
    h("h3", { class: "cap", text: "Top problems" }), el.bars, el.notes);
  today.style.setProperty("--d", "5");
  root.append(el.h1, el.sub, el.trips, el.route, el.coaches, h("div", { class: "cols" }, listCol, today));
}

function choose(id) {
  if (id === tripId) return;
  tripId = id;
  store.set("trip", id);
  for (const b of el.trips.querySelectorAll(".trip")) b.setAttribute("aria-pressed", String(b.dataset.trip === id));
  for (const r of rows.values()) r.el.remove();
  rows = new Map();
  routeSig = "";
  again();
}

export async function refresh() {
  const id = tripId;
  const [ctl, all, an] = await Promise.all([api(`/api/control?trip_id=${encodeURIComponent(id)}`), api("/api/jobs"), api("/api/analytics")]);
  if (id !== tripId) return;
  const now = Date.now();
  const news = urgentNews(all.jobs);
  const byId = new Map(all.jobs.filter((j) => j.trip_id === id && active(j)).map((j) => [j.id, j]));
  for (const j of ctl.overdue_jobs) byId.set(j.id, j);
  const list = [...byId.values()].sort(worstFirst);
  const need = list.filter((j) => j.overdue || j.urgent || (j.status === "open" && !j.assigned_to)).length;
  headline(need, list, ctl);
  tripCounts(all.jobs);
  drawRoute(ctl, list);
  drawCoaches(ctl.units);
  syncList(el.list, rows, list, true, again, { now, fresh: news.fresh, newest: news.newest });
  el.empty.hidden = list.length > 0;
  drawToday(an);
}

function headline(need, list, ctl) {
  const text = need
    ? `${plural(need, "job")} need${need === 1 ? "s" : ""} you now`
    : list.length ? `${plural(list.length, "job")} in progress` : "No open jobs";
  if (el.h1.dataset.text !== text) {
    el.h1.dataset.text = text;
    el.h1.replaceChildren(text, tip("Urgent, overdue and unassigned new jobs need attention first.", "below left"));
  }
  const late = list.filter((j) => j.overdue).length;
  const trip = desk.trips.get(ctl.trip_id);
  el.sub.textContent = `${ctl.name}, ${ctl.route}, ${day(trip.date)}. ${list.length} open, ${late} overdue.`;
}

function tripCounts(jobs) {
  for (const b of el.trips.querySelectorAll(".trip")) {
    const open = jobs.filter((j) => j.trip_id === b.dataset.trip && active(j));
    const bad = open.some((j) => j.overdue || j.urgent);
    const c = b.querySelector(".count");
    c.textContent = open.length ? String(open.length) : "";
    c.classList.toggle("bad", bad);
    b.querySelector(".count-sr").textContent = `, ${plural(open.length, "open job")}${bad ? ", some urgent or overdue" : ""}`;
  }
}

// --- Route line -------------------------------------------------------------------------------------------------

const W = 1000;
const Y = 118;

function drawRoute(ctl, list) {
  const air = ctl.mode === "air";
  const stops = air || !ctl.stops.length ? ctl.route.split(" to ") : ctl.stops;
  const pos = air ? 0 : Math.min(ctl.position, stops.length - 1);
  const openUnits = ctl.units.filter((u) => u.open);
  const hot = list.some((j) => j.urgent || j.overdue);
  const sig = JSON.stringify([ctl.trip_id, stops, pos, ctl.units, hot]);
  if (sig === routeSig) return;
  routeSig = sig;
  const n = stops.length;
  const step = n > 1 ? (W - 60) / (n - 1) : 0;
  const x = (i) => 30 + i * step;
  const mx = air ? W / 2 : x(pos);
  const drift = air ? 60 : pos < n - 1 ? Math.round(step * 0.55) : 0;
  const summary = openUnits.length ? openUnits.map((u) => `${u.unit} ${u.open}`).join(", ") + " open" : "No open problems";
  const anchor = mx < 160 ? "start" : mx > W - 160 ? "end" : "middle";
  const where = air ? `in the air between ${stops[0]} and ${stops[n - 1]}` : `at ${stops[pos]}, stop ${pos + 1} of ${n}` + (pos < n - 1 ? `, heading to ${stops[pos + 1]}` : "");
  const desc = `${ctl.name} is ${where}. ${summary}.`;
  const marker = svg("g", { class: drift ? "drive train" : "train" },
    hot ? svg("circle", { class: "pulse", cx: mx, cy: Y, r: 12, fill: "#e5484d", opacity: ".5" }) : null,
    hot ? svg("circle", { class: "pulse late", cx: mx, cy: Y, r: 12, fill: "#e5484d", opacity: ".5" }) : null,
    svg("line", { x1: mx, y1: Y, x2: mx, y2: Y - 40, stroke: "#0d1117" }),
    svg("circle", { cx: mx, cy: Y, r: 9, fill: hot ? "#e5484d" : "#0d1117", stroke: "#fff", "stroke-width": 3 }),
    svg("text", { x: mx, y: Y - 80, class: "t-name", "text-anchor": anchor }, ctl.name),
    svg("text", { x: mx, y: Y - 55, class: "t-sub", "text-anchor": anchor }, summary));
  if (drift) marker.style.setProperty("--drift", `${drift}px`);
  const labels = stops.map((s, i) => {
    const low = n > 6 && i % 2 === 1;
    const a = i === 0 ? "start" : i === n - 1 ? "end" : "middle";
    return svg("text", { x: x(i), y: low ? Y + 46 : Y + 28, class: i === pos && !air ? "s-name here" : "s-name", "text-anchor": a }, s);
  });
  const pic = svg("svg", { viewBox: `0 0 ${W} 190`, class: "route-svg", role: "img", "aria-labelledby": "route-t" },
    svg("title", { id: "route-t" }, desc),
    svg("line", { x1: 30, y1: Y, x2: W - 30, y2: Y, stroke: "#0d1117", "stroke-width": 1.5 }),
    svg("line", { x1: 30, y1: Y, x2: mx, y2: Y, stroke: "#00a37a", "stroke-width": 4 }),
    stops.map((_, i) => svg("circle", { cx: x(i), cy: Y, r: 6, fill: i < pos || (i === pos && !air) ? "#00a37a" : "#fff", stroke: "#0d1117", "stroke-width": 1.5 })),
    labels, marker);
  el.route.replaceChildren(pic, h("figcaption", { class: "sr", text: desc }));
  // On a narrow screen the line scrolls sideways; start with the train in view.
  const wide = pic.getBoundingClientRect().width;
  if (wide > el.route.clientWidth) el.route.scrollLeft = (mx / W) * wide - el.route.clientWidth / 2;
}

function drawCoaches(units) {
  el.coaches.replaceChildren(...units.map((u) => {
    const bad = u.urgent || u.overdue > 0;
    const words = [u.open ? plural(u.open, "open job") : "no open jobs"];
    if (u.overdue) words.push(`${u.overdue} past due`);
    if (u.urgent) words.push("one is urgent");
    return h("li", { class: `coach${u.open ? " busy" : ""}${bad ? " bad" : ""}`, tabindex: "0", "data-tip": `${u.unit}: ${words.join(", ")}.`, "data-unit": u.unit },
      h("b", { class: "unit", text: u.unit }),
      h("span", { class: "n num", text: u.open ? String(u.open) : "0" }),
      h("span", { class: "w", text: u.open ? "open" : "clear" }),
      u.overdue ? h("span", { class: "st bad" }, icon("warn"), `${u.overdue} late`) : null,
      u.urgent ? h("span", { class: "st bad" }, icon("flame"), "Urgent") : null);
  }));
}

// --- Today --------------------------------------------------------------------------------------------------------

function stat(key, value, unit, word, tipText) {
  const b = h("b", { class: "num", "data-stat": key }, value == null ? "-" : String(value));
  const box = h("div", { class: "stat" }, h("span", { class: "v" }, b, unit && value != null ? h("small", { text: unit }) : null), h("span", { class: "grey", text: word }));
  if (tipText) { box.setAttribute("data-tip", tipText); box.setAttribute("tabindex", "0"); }
  return box;
}

function drawToday(an) {
  const sig = JSON.stringify(an);
  if (el.stats.dataset.sig === sig) return;
  const first = !el.stats.dataset.sig;
  el.stats.dataset.sig = sig;
  el.stats.replaceChildren(
    stat("reports", an.reports, "", "reports"),
    stat("jobs", an.jobs, "", "jobs"),
    stat("merged", an.merged_duplicates, "", "merged",
      `${plural(an.merged_duplicates, "report")} joined an existing job for the same trip, location and issue within 90 minutes.`),
    stat("fix", an.median_fix_min == null ? null : Math.round(an.median_fix_min), "min", "median fix",
      "Median minutes from a job's first report to staff marking it fixed."));
  const cards = an.top_cards.slice(0, 4);
  el.bars.replaceChildren(...(cards.length ? cards.map((c, i) => {
    const card = desk.cards.get(c.card_id);
    const pct = Math.round(c.share * 100);
    const fill = h("i", { class: first ? "fill grow" : "fill" });
    fill.style.width = `${pct}%`;
    fill.style.setProperty("--d", String(i));
    if (i === 0) fill.classList.add("acc");
    return h("div", { class: "bar" }, h("span", { text: card ? card.label.en : c.card_id }), h("i", { class: "track" }, fill),
      h("u", { class: "num", text: `${pct}%` }));
  }) : [h("p", { class: "grey", text: "No reports yet today." })]));
  const rate = an.confirmation.rate;
  el.notes.replaceChildren(
    h("p", { class: "grey" }, `${plural(an.repeat_problems, "repeat problem")}`,
      tip("Jobs where the same problem came back in the same coach after an earlier job.", "left")),
    h("p", { class: "grey" }, rate == null ? "No passenger answers yet" : `${Math.round(rate * 100)}% of passenger answers say fixed`,
      tip("After staff mark a job fixed, the passengers who reported it are asked: is it fixed?", "left")));
}
