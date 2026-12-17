// The start page: train or flight, then one of three links. Without this script the links open the train.
const replay = document.documentElement.hasAttribute("data-replay");
// Links shared before the details moved to their own page.
if (["#param", "#how"].includes(location.hash)) location.replace("about" + (replay ? ".html" : "") + location.hash);
if (replay) {
  document.getElementById("service").textContent = "Demo with made-up trips. Reports stay in this browser.";
}

const modes = document.querySelectorAll("[data-mode]");
function choose(mode) {
  document.body.classList.toggle("flying", mode === "flight");
  for (const b of modes) b.setAttribute("aria-pressed", String(b.dataset.mode === mode));
  for (const a of document.querySelectorAll(".role")) a.setAttribute("href", a.getAttribute("href").split("?")[0] + "?" + a.dataset[mode]);
}
for (const b of modes) b.addEventListener("click", () => choose(b.dataset.mode));
