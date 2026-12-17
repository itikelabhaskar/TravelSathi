// The start page: train or flight, then one of three links. Without this script the links open the train.
import { menuLanguage, t } from "./menu.js";
import { LANGS, TEXT } from "./welcome-text.js";
import { startTour } from "./tour.js";

const replay = document.documentElement.hasAttribute("data-replay");
// Links shared before the details moved to their own page.
if (["#param", "#how"].includes(location.hash)) location.replace("about" + (replay ? ".html" : "") + location.hash);
const lang = menuLanguage();
const i = Math.max(0, LANGS.indexOf(lang));
const T = key => TEXT[key][i];
document.getElementById("service").textContent = T(replay ? "service_replay" : "service");
if (i > 0) {
  document.documentElement.lang = lang;
  document.title = T("title");
  document.querySelector("main h1").textContent = T("headline");
  document.querySelector(".modes").setAttribute("aria-label", T("modes"));
  document.querySelector(".roles").setAttribute("aria-label", t("go"));
  document.querySelector('[data-mode="train"]').lastChild.textContent = T("train");
  document.querySelector('[data-mode="flight"]').lastChild.textContent = T("flight");
  for (const role of ["passenger", "crew", "desk"]) {
    const link = document.querySelector(".role." + role);
    link.querySelector("b").textContent = T(role);
    link.querySelector("small").textContent = T(role + "_sub");
  }
  document.querySelector(".about-link .long").textContent = T("about");
  document.querySelector(".about-link .short").textContent = T("about_short");
}

const modes = document.querySelectorAll("[data-mode]");
document.querySelector(".more a").lastChild.textContent = T(replay ? "savedDemo" : "demo");
const passenger = document.querySelector(".role.passenger");
const live = document.createElement("a");
if (replay) {
  live.className = "try-matching";
  live.textContent = T("live");
  document.querySelector(".more").append(live);
}
const defaultTrip = mode => new URLSearchParams(passenger.dataset[mode]).get("trip");
const service = trip => trip?.split("-")[0];
let savedTrip, savedUnit;
try {
  savedTrip = localStorage.getItem("ts:trip");
  savedUnit = localStorage.getItem("ts:unit");
} catch { /* The default links still work when storage is unavailable. */ }
function choose(mode) {
  document.body.classList.toggle("flying", mode === "flight");
  for (const b of modes) b.setAttribute("aria-pressed", String(b.dataset.mode === mode));
  for (const a of document.querySelectorAll(".role")) {
    const params = new URLSearchParams(a.dataset[mode]);
    if (savedTrip && service(savedTrip) === service(params.get("trip"))) {
      params.set("trip", savedTrip);
      if (params.has("unit") && savedUnit) params.set("unit", savedUnit);
    }
    a.setAttribute("href", a.getAttribute("href").split("?")[0] + "?" + params);
  }
  if (replay) {
    const target = new URL(passenger.href);
    target.searchParams.set("connect", "1");
    target.searchParams.set("lang", lang);
    live.href = target.href;
  }
}
for (const b of modes) b.addEventListener("click", () => choose(b.dataset.mode));

choose(service(savedTrip) === service(defaultTrip("flight")) ? "flight" : "train");

const tour = () => startTour("start", [
  { sel: ".modes", text: TEXT.tip_mode },
  { sel: ".role.passenger", text: TEXT.tip_role },
  { sel: ".ts-menu:not([hidden])", text: TEXT.tip_menu },
], lang);
// menu.js reveals the Menu button after this module runs
if (document.readyState === "complete") tour(); else addEventListener("load", tour);
