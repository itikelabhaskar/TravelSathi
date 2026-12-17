import { showModelStatus } from "./model-status.js";
import { disc } from "./icons.js";

showModelStatus(document.querySelector(".byline"), "Simulated trips");
for (const node of document.querySelectorAll("[data-icon]")) {
  node.prepend(disc(node.dataset.icon));
}

const section = document.querySelector(".how");
if ("IntersectionObserver" in window) {
  const watcher = new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting) return;
    section.classList.add("in-view");
    watcher.disconnect();
  }, { threshold: 0.18 });
  watcher.observe(section);
}

// Brand spellings only. The language label describes the name, not the interface.
const names = [
  ["en", "TravelSathi", "English"],
  ["hi", "ट्रैवल साथी", "Hindi"],
  ["ta", "டிராவல் சாத்தி", "Tamil"],
  ["bn", "ট্রাভেল সাথী", "Bengali"],
  ["te", "ట్రావెల్ సాథీ", "Telugu"],
  ["mr", "ट्रॅव्हल साथी", "Marathi"],
  ["gu", "ટ્રાવેલ સાથી", "Gujarati"],
  ["ur", "ٹریول ساتھی", "Urdu"],
  ["kn", "ಟ್ರಾವೆಲ್ ಸಾಥಿ", "Kannada"],
  ["or", "ଟ୍ରାଭେଲ ସାଥୀ", "Odia"],
  ["mai", "ट्रैवल साथी", "Maithili"],
  ["ml", "ട്രാവൽ സാഥി", "Malayalam"],
  ["pa", "ਟ੍ਰੈਵਲ ਸਾਥੀ", "Punjabi"],
  ["as", "ট্ৰেভেল সাথী", "Assamese"],
  ["kok", "ट्रॅव्हल साथी", "Konkani"],
  ["sat", "ᱴᱨᱟᱵᱷᱮᱞ ᱥᱟᱛᱷᱤ", "Santali", "ट्रैवल साथी"],
  ["ks", "ٹریول ساتھی", "Kashmiri"],
  ["brx", "ट्रेभेल साथी", "Bodo"],
  ["mni", "ꯇ꯭ꯔꯥꯚꯦꯜ ꯁꯥꯊꯤ", "Manipuri", "ট্রাভেল সাথী"],
  ["doi", "ट्रैवल साथी", "Dogri"],
  ["sd", "ٽريول ساٿي", "Sindhi"],
  ["ne", "ट्राभल साथी", "Nepali"],
  ["sa", "ट्रैवल साथी", "Sanskrit"],
];

// Use the alternate script if the device lacks the primary script's glyphs.
function hasFont(text) {
  const ctx = document.createElement("canvas").getContext("2d");
  if (!ctx) return true;
  ctx.font = "40px system-ui,sans-serif";
  return ctx.measureText(text[0]).width !== ctx.measureText("\u0378").width;
}
const word = document.querySelector(".wordmark");
const label = document.querySelector(".rotation span");
const control = document.querySelector(".rotation button");
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
let at = 0, timer, paused = reduced.matches;

function rotate() {
  at = (at + 1) % names.length;
  const [lang, text, language, fallback] = names[at];
  const next = document.createElement("span");
  next.lang = lang;
  next.dir = "auto";
  next.textContent = fallback && !hasFont(text) ? fallback : text;
  const old = word.lastElementChild;
  old.className = "out";
  word.append(next);
  setTimeout(() => old.remove(), 420);
  label.textContent = language;
}

function sync() {
  clearInterval(timer);
  control.textContent = paused ? "Play" : "Pause";
  control.setAttribute("aria-label", control.textContent + " name rotation");
  if (!paused && !document.hidden) timer = setInterval(rotate, 2400);
}

control.hidden = false;
control.addEventListener("click", () => { paused = !paused; sync(); });
document.addEventListener("visibilitychange", sync);
reduced.addEventListener("change", () => { paused = reduced.matches; sync(); });
sync();
