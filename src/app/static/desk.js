// Operations desk entry: officer sign-in (a name from the roster, no password), the three screens by address
// (/rail, /rail/queue, /rail/analytics, switched with pushState) and a refresh every 10 s while the tab is visible.
import { officersFor } from "./roster.js";
import { api, h } from "./api.js";
import { board } from "./staff-core.js";
import { desk, setContent, store } from "./desk-common.js";
import { longPressTips } from "./desk-tips.js";
import * as control from "./desk-control.js";
import * as queue from "./desk-queue.js";
import * as analytics from "./desk-analytics.js";

const embedded = window.self !== window.top && new URLSearchParams(location.search).has("story");
if (embedded) {
  document.body.classList.add("embedded-desk");
  document.querySelector(".logo").removeAttribute("href");
  const status = document.getElementById("live");
  status.dataset.tip = "Updates during the guided demo.";
  document.querySelector(".side").append(status);
}

const EVERY_MS = embedded ? 2000 : 10000;
const SCREENS = { control, queue, analytics };
const screenEl = document.getElementById("screen");
const crumb = document.getElementById("crumb");
const live = document.getElementById("live");
const clock = document.getElementById("clock");

let current = null;
let timer = 0;
let gen = 0;

// The query ?screen= or the last path segment picks the screen, so the desk also works on static Pages.
function screenFor(pathname, search = location.search) {
  const q = new URLSearchParams(search).get("screen");
  if (q === "queue" || q === "analytics" || q === "control") return q;
  const last = pathname.replace(/\/+$/, "").split("/").pop().replace(/\.html$/, "");
  return last === "queue" ? "queue" : last === "analytics" ? "analytics" : "control";
}
const railBase = () => location.pathname.replace(/\/+$/, "").replace(/\/(queue|analytics)(\.html)?$/, "");

function show(name, focus) {
  clearTimeout(timer);
  gen++;
  current = SCREENS[name];
  for (const a of document.querySelectorAll(".nv")) {
    const on = a.dataset.screen === name;
    a.classList.toggle("on", on);
    if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
  crumb.textContent = current.meta.name;
  document.title = `${current.meta.name} · TravelSathi`;
  screenEl.replaceChildren();
  screenEl.dataset.screen = name;
  current.mount(screenEl, tick);
  if (focus) screenEl.querySelector("h1").focus({ preventScroll: true });
  tick();
}

async function tick() {
  clearTimeout(timer);
  const mine = ++gen;
  const screen = current;
  try {
    await screen.refresh();
    live.dataset.state = "ok";
    live.lastChild.textContent = document.documentElement.hasAttribute("data-replay") ? (window.TSPages?.live?.active ? window.TSPages.live.name : "Sample data") : "Connected";
  } catch {
    live.dataset.state = "down";
    live.lastChild.textContent = "Offline, retrying";
  }
  clock.textContent = "Today, " + new Date().toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  if (mine !== gen || screen !== current) return;
  if (!document.hidden) timer = setTimeout(tick, EVERY_MS);
}

document.addEventListener("visibilitychange", () => {
  if (document.hidden) clearTimeout(timer);
  else if (current) tick();
});

for (const a of document.querySelectorAll(".nv")) {
  a.addEventListener("click", (e) => {
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    const name = a.dataset.screen;
    let next = railBase() + (SCREENS[name].meta.path || "");
    if (location.pathname.endsWith(".html")) {
      const q = new URLSearchParams(location.search);
      for (const filter of ["train", "desk", "status", "overdue", "words"]) q.delete(filter);
      if (name === "control") q.delete("screen"); else q.set("screen", name);
      next = location.pathname + (q.toString() ? "?" + q.toString() : "");
    }
    if (!location.pathname.endsWith(".html") && new URLSearchParams(location.search).has("story")) {
      next += "?story=1";
    }
    if (next !== location.pathname + location.search) history.pushState({ screen: name }, "", next || "/");
    show(name, true);
  });
}
window.addEventListener("popstate", () => show(screenFor(location.pathname), true));

// --- Officer ------------------------------------------------------------------------------------------------------

const whoDlg = document.getElementById("who-dlg");

function paintOfficer() {
  const o = desk.officer;
  document.getElementById("me-name").textContent = o ? o.name : "Nobody signed in";
  if (embedded && o) {
    const change = document.getElementById("me-change");
    change.textContent = o.name;
    change.setAttribute("aria-label", `Change officer, currently ${o.name}`);
  }
  document.getElementById("me-role").textContent = o ? o.role : "";
  document.getElementById("me-div").textContent = o ? o.division : "";
}

function roster() {
  return officersFor(desk.trips.get(desk.tripId), desk.staff);
}

function selectTrip(id) {
  desk.tripId = id;
  store.set("trip", id);
  const url = new URL(location.href);
  if (url.searchParams.has("trip")) url.searchParams.set("trip", id);
  url.searchParams.delete("officer");
  history.replaceState(history.state, "", url);
  if (!roster().includes(desk.officer)) {
    desk.officer = null;
    paintOfficer();
    pickOfficer();
  }
}

function pickOfficer() {
  const people = roster();
  const trip = desk.trips.get(desk.tripId);
  whoDlg.querySelector(".sub").textContent = `${trip.name} · ${trip.date} · Made-up trips`;
  const list = whoDlg.querySelector(".pick");
  list.replaceChildren(...people.map((s) => {
    const b = h("button", { type: "button", class: "who-opt", "data-staff": s.id, "aria-pressed": String(desk.officer && desk.officer.id === s.id) },
      h("span", { class: "nm" }, h("b", { text: s.name })), h("span", { class: "note", text: `${s.role}, ${s.division}` }));
    b.addEventListener("click", () => {
      desk.officer = s;
      store.set("officer", s.id);
      const url = new URL(location.href);
      url.searchParams.delete("officer");
      history.replaceState(history.state, "", url);
      paintOfficer();
      whoDlg.close();
    });
    return h("li", {}, b);
  }));
  whoDlg.querySelector("[data-close]").hidden = !desk.officer;
  whoDlg.showModal();
  const first = list.querySelector("button[aria-pressed=true]") || list.querySelector("button");
  if (first) first.focus();
}
// Without an officer the dialog cannot be dismissed.
whoDlg.addEventListener("cancel", (e) => { if (!desk.officer) e.preventDefault(); });
document.getElementById("me-change").addEventListener("click", pickOfficer);
for (const dlg of document.querySelectorAll("dialog")) {
  for (const b of dlg.querySelectorAll("[data-close]")) b.addEventListener("click", () => { if (dlg !== whoDlg || desk.officer) dlg.close(); });
}

async function start() {
  longPressTips();
  try {
    const [content, roster] = await Promise.all([api("/api/content"), api("/api/staff")]);
    setContent(content, roster.staff);
    board.content = content;   // the reused Why panel reads language names and labels from here
    board.lang = "en";
  } catch (e) {
    screenEl.replaceChildren(h("h1", { class: "big", text: "The desk cannot reach the server" }),
      h("p", { class: "sub", text: `${e.message}. Reload the page to try again.` }));
    return;
  }
  const params = new URLSearchParams(location.search);
  const wanted = params.get("officer") || store.get("officer");
  const linked = desk.staff.find(s => s.id === params.get("officer"))?.trip_id;
  const trip = params.get("trip") || linked || store.get("trip");
  desk.tripId = desk.trips.has(trip) ? trip : desk.tripList[0].id;
  desk.selectTrip = selectTrip;
  store.set("trip", desk.tripId);
  desk.officer = roster().find(s => s.id === wanted) || null;
  if (desk.officer) store.set("officer", desk.officer.id);
  paintOfficer();
  show(screenFor(location.pathname), false);
  if (!desk.officer) pickOfficer();
}

start();
