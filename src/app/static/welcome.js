import { showModelStatus } from "./model-status.js";

showModelStatus(document.querySelector(".byline"), "Simulated journeys");

const language = document.getElementById("language");
const journeys = document.querySelectorAll(".open, .trip, .role[href='" + (document.documentElement.hasAttribute("data-replay") ? "passenger.html" : "/") + "']");

function selectLanguage() {
  for (const link of journeys) {
    const url = new URL(link.href);
    url.searchParams.set("lang", language.value);
    link.href = url;
  }
}

const saved = (value) => { try { return value ? localStorage.setItem("ts:lang", value) : localStorage.getItem("ts:lang"); } catch { return null; } };
if ([...language.options].some((o) => o.value === saved())) { language.value = saved(); selectLanguage(); }
language.addEventListener("change", () => { saved(language.value); selectLanguage(); });
if (document.documentElement.hasAttribute("data-replay")) {
  document.getElementById("service").textContent =
    "Guided replay · Sample phrases use saved Param 2 matches. New text needs the live server. Reports stay in this browser.";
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
