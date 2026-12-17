import { showModelStatus } from "./model-status.js";

showModelStatus(document.querySelector(".byline"), "Simulated journeys");

const language = document.getElementById("language");
const journeys = document.querySelectorAll(".open, [data-passenger]");

// The passenger card follows the chosen language. The rest of this page is for judges and stays in English.
const CARD = {
  en: ["Passenger", "Report a problem in your language, see what the crew does and check your refund.", "Train", "Flight"],
  hi: ["यात्री", "अपनी भाषा में समस्या बताएँ, स्टाफ़ क्या कर रहा है देखें और अपना रिफ़ंड जाँचें।", "ट्रेन", "फ़्लाइट"],
  ta: ["பயணி", "உங்கள் மொழியில் பிரச்சினையைச் சொல்லுங்கள், பணியாளர் என்ன செய்கிறார் என்று பாருங்கள், பணம் திரும்பக் கிடைக்குமா என்று அறியுங்கள்.", "ரயில்", "விமானம்"],
  te: ["ప్రయాణికుడు", "మీ భాషలో సమస్య చెప్పండి, సిబ్బంది ఏం చేస్తున్నారో చూడండి, మీ వాపసు తెలుసుకోండి.", "రైలు", "విమానం"],
  mr: ["प्रवासी", "तुमच्या भाषेत समस्या सांगा, कर्मचारी काय करत आहेत ते पाहा आणि तुमचा परतावा तपासा.", "ट्रेन", "विमान"],
};
const card = document.querySelector(".role.passenger");

function selectLanguage() {
  const [name, text, train, flight] = CARD[language.value];
  card.lang = language.value;
  card.querySelector("h3").textContent = name;
  card.querySelector("p").textContent = text;
  card.querySelectorAll(".go a").forEach((a, i) => {
    a.lastChild.textContent = [train, flight][i];
    a.setAttribute("aria-label", `${name}, ${[train, flight][i]}`);
  });
  for (const link of journeys) {
    const [path, query] = link.getAttribute("href").split("?");
    const params = new URLSearchParams(query);
    params.set("lang", language.value);
    link.setAttribute("href", `${path}?${params}`);
  }
}

const saved = (value) => { try { return value ? localStorage.setItem("ts:lang", value) : localStorage.getItem("ts:lang"); } catch { return null; } };
const device = (navigator.languages || [navigator.language]).map((l) => (l || "").slice(0, 2));   // first visit: the phone's language
const start = [saved(), ...device].find((l) => [...language.options].some((o) => o.value === l));
if (start) { language.value = start; selectLanguage(); }
language.addEventListener("change", () => { saved(language.value); selectLanguage(); });
if (document.documentElement.hasAttribute("data-replay")) {
  document.getElementById("service").textContent =
    "Guided replay · Sample phrases use saved Param 2 matches. Choose live matching for new text. Reports stay in this browser.";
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
