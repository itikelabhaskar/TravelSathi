// The start page: train or flight, then one of three links. Without this script the links open the train.
import { menuLanguage, t } from "./menu.js";
import { TEXT } from "./welcome-text.js";
import { startTour } from "./tour.js";

const replay = document.documentElement.hasAttribute("data-replay");
// Links shared before the details moved to their own page.
if (["#param", "#how"].includes(location.hash)) location.replace("about" + (replay ? ".html" : "") + location.hash);
if (replay) {
  document.getElementById("service").textContent = "Demo with made-up trips. Reports stay in this browser.";
}

const lang = menuLanguage();
const home = {
  hi: ["सफ़र में मदद, आपकी भाषा में", "ट्रेन", "फ़्लाइट", "यात्री", "स्टाफ़", "डेमो यात्रा। कोई आधिकारिक शिकायत दर्ज नहीं होती।"],
  ta: ["உங்கள் மொழியில் பயண உதவி", "ரயில்", "விமானம்", "பயணி", "ஊழியர்", "இது ஒரு டெமோ. அதிகாரப்பூர்வப் புகார் பதிவு செய்யப்படாது."],
  te: ["ప్రయాణంలో మీ భాషలో సాయం", "రైలు", "విమానం", "ప్రయాణికులు", "సిబ్బంది", "ఇది డెమో మాత్రమే. అధికారికంగా ఫిర్యాదు నమోదు కాదు."],
  mr: ["प्रवासात मदत, तुमच्या भाषेत", "रेल्वे", "विमान", "प्रवासी", "कर्मचारी", "हा डेमो आहे. अधिकृत तक्रार नोंदवली जात नाही."],
};
if (home[lang]) {
  const [title, train, flight, passenger, crew, notice] = home[lang];
  document.documentElement.lang = lang;
  document.title = "TravelSathi · " + title;
  document.querySelector("main h1").textContent = title;
  document.querySelector(".modes").setAttribute("aria-label", train + " / " + flight);
  document.querySelector(".roles").setAttribute("aria-label", t("go"));
  document.querySelector('[data-mode="train"]').lastChild.textContent = train;
  document.querySelector('[data-mode="flight"]').lastChild.textContent = flight;
  for (const [role, name] of Object.entries({ passenger, crew, desk: t("desk") })) {
    const link = document.querySelector(".role." + role);
    link.querySelector("b").textContent = name;
    link.querySelector("small").textContent = t(role + "_sub");
  }
  document.querySelector(".more a").textContent = t("about");
  document.querySelector(".more a:last-child").lastChild.textContent = t("demo");
  document.getElementById("service").textContent = notice;
}

const modes = document.querySelectorAll("[data-mode]");
const defaultTrip = mode => new URLSearchParams(document.querySelector(".role.passenger").dataset[mode]).get("trip");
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
}
for (const b of modes) b.addEventListener("click", () => choose(b.dataset.mode));

if (savedTrip) choose(service(savedTrip) === service(defaultTrip("flight")) ? "flight" : "train");

const tour = () => startTour("start", [
  { sel: ".modes", text: TEXT.tip_mode },
  { sel: ".role.passenger", text: TEXT.tip_role },
  { sel: ".ts-menu:not([hidden])", text: TEXT.tip_menu },
], lang);
// menu.js reveals the Menu button after this module runs
if (document.readyState === "complete") tour(); else addEventListener("load", tour);
