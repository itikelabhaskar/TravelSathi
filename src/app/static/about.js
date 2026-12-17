import { showModelStatus } from "./model-status.js";

showModelStatus(document.querySelector(".byline"), "Made-up journeys");

const section = document.querySelector(".how");
if ("IntersectionObserver" in window) {
  const watcher = new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting) return;
    section.classList.add("in-view");
    watcher.disconnect();
  }, { threshold: 0.18 });
  watcher.observe(section);
}

// Hello in English and the 22 languages of the Eighth Schedule, one at a time.
// Santali and Manipuri fall back to another script they are written in when the device has no font for theirs.
const HELLO = [
  ["en", "Hello", "English"], ["hi", "नमस्ते", "Hindi"], ["ta", "வணக்கம்", "Tamil"],
  ["bn", "নমস্কার", "Bengali"], ["te", "నమస్కారం", "Telugu"], ["mr", "नमस्कार", "Marathi"],
  ["gu", "નમસ્તે", "Gujarati"], ["ur", "آداب", "Urdu"], ["kn", "ನಮಸ್ಕಾರ", "Kannada"],
  ["or", "ନମସ୍କାର", "Odia"], ["ml", "നമസ്കാരം", "Malayalam"], ["pa", "ਸਤ ਸ੍ਰੀ ਅਕਾਲ", "Punjabi"],
  ["as", "নমস্কাৰ", "Assamese"], ["sat", "ᱡᱚᱦᱟᱨ", "Santali", "जोहार"], ["mai", "प्रणाम", "Maithili"],
  ["mni", "ꯈꯨꯔꯨꯝꯖꯔꯤ", "Manipuri", "খুরুমজরি"], ["ks", "سلام", "Kashmiri"], ["kok", "नमस्कार", "Konkani"],
  ["brx", "खुलुमबाय", "Bodo"], ["sd", "ڀلي ڪري آيا", "Sindhi"], ["doi", "नमस्कार", "Dogri"],
  ["ne", "नमस्ते", "Nepali"], ["sa", "नमो नमः", "Sanskrit"],
];
const RTL = new Set(["ur", "ks", "sd"]);

function hasFont(text) {
  // A missing glyph draws the same box as an unassigned code point of the same length.
  const c = document.createElement("canvas").getContext("2d");
  if (!c) return true;
  c.font = "40px system-ui, sans-serif";
  return c.measureText(text).width !== c.measureText("͸".repeat([...text].length)).width;
}

const word = document.querySelector(".hello-word");
const name = document.querySelector(".hello-name span");
const pause = document.querySelector(".hello-pause");
if (word && name && pause) {
  for (const h of HELLO) if (h[3] && !hasFont(h[1])) h[1] = h[3];
  let at = 0, timer = 0, paused = false;
  const show = () => {
    at = (at + 1) % HELLO.length;
    const [code, text, label] = HELLO[at];
    const next = document.createElement("span");
    next.lang = code;
    if (RTL.has(code)) next.dir = "rtl";
    next.textContent = text;
    next.className = "in";
    for (const old of word.children) {
      old.className = "out";
      setTimeout(() => old.remove(), 700);
    }
    word.append(next);
    requestAnimationFrame(() => requestAnimationFrame(() => next.removeAttribute("class")));
    name.textContent = label;
  };
  const run = () => {
    clearInterval(timer);
    if (!paused && !document.hidden) timer = setInterval(show, 1800);
  };
  pause.addEventListener("click", () => {
    paused = !paused;
    pause.setAttribute("aria-pressed", String(paused));
    pause.textContent = paused ? "Play" : "Pause";
    run();
  });
  document.addEventListener("visibilitychange", run);
  run();
}
