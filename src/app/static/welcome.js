// The start page: train or flight, then one of three links. Without this script the links open the train.
import { TEXT, LANGS, pickLang } from "./welcome-text.js";
import { startTour } from "./tour.js";
const replay = document.documentElement.hasAttribute("data-replay");
// Links shared before the details moved to their own page.
if (["#param", "#how"].includes(location.hash)) location.replace("about" + (replay ? ".html" : "") + location.hash);

const lang = pickLang();
const L = LANGS.indexOf(lang);
const tr = (k) => TEXT[k][L];
document.documentElement.lang = lang;
document.title = tr("title");
const set = (sel, k) => { const el = document.querySelector(sel); if (el) el.textContent = tr(k); };
set("h1", "headline");
document.querySelector(".modes").setAttribute("aria-label", tr("modes"));
document.querySelector(".roles").setAttribute("aria-label", tr("who"));
for (const m of ["train", "flight"]) {      // the icon stays; only the text node changes
  const b = document.querySelector(`[data-mode=${m}]`);
  b.lastChild.textContent = tr(m);
}
for (const r of ["passenger", "crew", "desk"]) {
  set(`.role.${r} b`, r);
  set(`.role.${r} small`, r + "_sub");
}
set(".more a:first-child", "about");
const demo = document.querySelector(".more a:last-child");
demo.lastChild.textContent = tr("demo");
set("#service", replay ? "service_replay" : "service");
const modes = document.querySelectorAll("[data-mode]");
function choose(mode) {
  document.body.classList.toggle("flying", mode === "flight");
  for (const b of modes) b.setAttribute("aria-pressed", String(b.dataset.mode === mode));
  for (const a of document.querySelectorAll(".role")) {
    const [base, query = ""] = a.getAttribute("href").split("?");
    const keep = new URLSearchParams(query);
    const next = new URLSearchParams(a.dataset[mode]);
    if (keep.has("lang")) next.set("lang", keep.get("lang"));
    else if (new URLSearchParams(location.search).has("lang")) next.set("lang", lang);   // a shared link's language goes along
    a.setAttribute("href", base + "?" + next);
  }
}
for (const b of modes) b.addEventListener("click", () => choose(b.dataset.mode));
if (new URLSearchParams(location.search).has("lang")) choose(document.querySelector("[data-mode][aria-pressed=true]").dataset.mode);

const tour = () => startTour("start", [
  { sel: ".modes", text: TEXT.tip_mode },
  { sel: ".role.passenger", text: TEXT.tip_role },
  { sel: ".ts-menu:not([hidden])", text: TEXT.tip_menu },
], lang);
// menu.js reveals the Menu button after this module runs
if (document.readyState === "complete") tour(); else addEventListener("load", tour);
