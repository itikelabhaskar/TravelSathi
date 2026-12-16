// Navigation: each screen is a history entry, so Back moves between screens. Also the bars around the screen.
import { h } from "./api.js";
import { $, app, day, isRail, place, tr, trip } from "./core.js";
import { icon } from "./icons.js";

const views = [];
const screens = {};
// count goes up on every screen change; late replies compare against it. signal aborts a search in flight.
// live: what the open screen does when an update arrives.
export const nav = { count: 0, signal: null, live: null, sending: false };
let ctl = new AbortController();

export const register = (map) => Object.assign(screens, map);
export const current = () => views[history.state ? history.state.i : 0];

export function show(view, replace = false) {
  if (replace && history.state) { views[history.state.i] = view; } else {
    views.length = (history.state ? history.state.i : -1) + 1;
    views.push(view);
    history.pushState({ i: views.length - 1 }, "", location.href);
  }
  render(view, true);
}

export function render(view = current(), moveFocus = false) {
  const url = new URL(location.href);
  if (url.searchParams.has("trip") || url.searchParams.has("unit")) {
    url.searchParams.set("trip", app.tripId);
    url.searchParams.set("unit", app.unit);
  }
  if (url.searchParams.has("lang")) url.searchParams.set("lang", app.lang);
  if (url.href !== location.href) history.replaceState(history.state, "", url);
  nav.sending = false;
  nav.live = null;
  nav.count += 1;
  ctl.abort();
  ctl = new AbortController();
  nav.signal = ctl.signal;
  const screen = $("screen");
  $("app").dataset.screen = view.name;
  screen.replaceChildren();
  bars(view);
  screens[view.name](screen, view);
  screen.scrollTop = 0;
  if (moveFocus) screen.focus({ preventScroll: true });
}

// Run an update that may add or remove things above, and keep what the passenger is looking at where it was.
// Browsers do this only in part (Safari not at all), so the page turns theirs off and does it here.
export function keepPlace(change) {
  const screen = $("screen");
  const mark = focused(screen) || (screen.scrollTop > 0 && firstSeen(screen));
  const before = mark && mark.getBoundingClientRect().top;
  change();
  if (mark && mark.isConnected) screen.scrollTop += mark.getBoundingClientRect().top - before;
}

function focused(screen) {
  const el = document.activeElement;
  if (el === screen || !screen.contains(el)) return null;
  const [a, b] = [el.getBoundingClientRect(), screen.getBoundingClientRect()];
  return a.bottom > b.top && a.top < b.bottom ? el : null;
}

function firstSeen(screen) {
  const box = screen.getBoundingClientRect();
  for (let y = box.top + 4; y < box.bottom; y += 12) {
    const el = document.elementFromPoint(box.left + box.width / 2, y);
    if (el && screen.contains(el) && !el.childElementCount) return el;
  }
  return null;
}

export const home = () => show({ name: "home" });

// A report being reviewed belongs to its original trip. Back must never
// restore its send button under the ticket for a different coach or flight.
export function changedTrip() {
  views.fill({ name: "home" });
  show({ name: "home" }, true);
}

// The same ticket collapses to a compact trip switcher after a report.
function bars(view) {
  const t = trip();
  const rail = isRail();
  $("urgent").replaceChildren(icon("danger"), h("span", { class: "big", text: tr("danger") }),
    h("span", { class: "small", text: rail ? "139" : "112" }));
  if (view.name === "urgent") delete $("urgent").dataset.tip;
  else $("urgent").dataset.tip = tr("tip_danger");
  const bar = $("tripbar");
  bar.dataset.mode = t.mode;
  const unit = rail ? tr("coach") + " " + app.unit : place(app.unit);
  const [from, to] = t.route.split(" to ");
  const route = h("span", { class: "route" }, from, h("span", { "aria-hidden": "true" }, "→"), to);
  bar.replaceChildren(h("span", { class: "name" }, icon(rail ? "train" : "plane"), t.name),
    route, h("span", { class: "ticket-info" }, day(t.date), " · ", unit),
    h("span", { class: "change-trip" }, tr("change_trip"), icon("chev", "ic chev")));
  const stops = t.stops.length ? t.stops : [from, to];
  $("itinerary").replaceChildren(h("h2", { text: tr("sample_trip") }),
    h("ol", {}, stops.map((stop, i) => h("li", { class: i === t.position ? "here" : i < t.position ? "past" : "" },
      stop, i === t.position && rail ? h("strong", { text: tr("last_stop") }) : null))),
    h("p", { text: tr("demo_note") }));
  bar.setAttribute("aria-label", `${tr("trip")}: ${t.name}, ${tr(rail ? "coach" : "place")}: ${place(app.unit)}`);
  bar.title = tr("tip_trip");
  const rights = view.name === "rights";
  $("tabs").replaceChildren(
    h("button", { class: "tab", type: "button", "aria-current": !rights && "page", onclick: () => view.name === "home" || home() },
      icon("doc"), h("span", { text: tr("tab_report") })),
    h("button", { class: "tab", type: "button", "aria-current": rights && "page", onclick: () => rights || show({ name: "rights" }) },
      icon("rupee"), h("span", { text: tr("refund_help") })));
}

export function start() {
  addEventListener("popstate", () => render(current() || { name: "home" }, true));
  views.push({ name: "home" });
  history.replaceState({ i: 0 }, "", location.href);
  render();
}
