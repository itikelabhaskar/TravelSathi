import { showModelStatus } from "./model-status.js";

showModelStatus(document.querySelector(".byline"), "Simulated journeys");

const language = document.getElementById("language");
const journeys = document.querySelectorAll(".primary, .open, .trip");

function selectLanguage() {
  for (const link of journeys) {
    const url = new URL(link.href);
    url.searchParams.set("lang", language.value);
    link.href = url;
  }
}

language.addEventListener("change", selectLanguage);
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
