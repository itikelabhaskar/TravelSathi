// The train strip: the chosen trip as an engine and its coaches in order. A coach with jobs shows how many and its worst state.
import { h } from "./api.js";
import { lamp, worst } from "./signal.js";
import { T, board, day, say } from "./staff-core.js";

const trips = document.getElementById("trips");
const train = document.getElementById("train");
let chosen = null;
let sig = "";

const unitWord = () => say(board.content.strings.coach);

// Draw for the current jobs. filter: {trip, unit} or null. onPick(filter) when a coach is tapped.
export function drawTrain(jobs, filter, onPick) {
  const all = Object.values(board.content.trips);
  const demo = all[0];
  const shown = all.filter((t) => t === demo || jobs.some((j) => j.trip_id === t.id));
  const trip = shown.find((t) => t.id === chosen) || demo;
  const next = JSON.stringify([board.lang, trip.id, shown.map((t) => t.id), filter, jobs.map((j) => [j.trip_id, j.unit, j.status])]);
  if (next === sig) return;
  sig = next;
  const focus = document.activeElement?.dataset?.key;
  const left = train.scrollLeft;

  const name = (t) => `${t.name}, ${day(t.date)}`;
  trips.replaceChildren(...(shown.length > 1
    ? shown.map((t) => h("button", { class: "trip-tab", type: "button", "data-key": t.id, "aria-pressed": String(t === trip), text: name(t),
      onclick: () => { chosen = t.id; drawTrain(jobs, filter, onPick); } }))
    : [h("p", { text: `${name(trip)}, ${trip.route}` })]));
  train.setAttribute("aria-label", name(trip));

  const car = (unit, label, here, extra) => {
    const on = !!filter && filter.trip === trip.id && (filter.unit ?? null) === unit;
    const state = worst(here.map((j) => j.status));
    const words = state ? `, ${here.length}, ${T(state)}` : "";
    return h("button", { class: `car${extra}${state ? " busy" : ""}`, type: "button", "data-unit": unit, "data-key": `${trip.id} ${unit}`,
      "aria-pressed": String(on), "aria-label": `${unit ? unitWord() + " " : ""}${label}${words}`,
      onclick: () => onPick(on ? null : { trip: trip.id, unit }) },
      h("span", { class: "code", text: label }),
      state && h("span", { class: "load" }, h("span", { class: "dot" }, lamp(state)), h("b", { text: String(here.length) })));
  };
  const mine = jobs.filter((j) => j.trip_id === trip.id);
  train.replaceChildren(...(trip.mode === "rail"
    ? [h("img", { src: "/static/engine.svg", alt: "", width: "116", height: "65" }), ...trip.units.map((u) => car(u, u, mine.filter((j) => j.unit === u), ""))]
    : [car(null, trip.name, mine, " plane")]));
  train.scrollLeft = left;
  if (focus) document.querySelector(`[data-key="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
}
