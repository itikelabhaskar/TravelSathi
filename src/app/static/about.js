import { showModelStatus } from "./model-status.js";

showModelStatus(document.querySelector(".byline"), "Simulated journeys");

const section = document.querySelector(".how");
if ("IntersectionObserver" in window) {
  const watcher = new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting) return;
    section.classList.add("in-view");
    watcher.disconnect();
  }, { threshold: 0.18 });
  watcher.observe(section);
}
