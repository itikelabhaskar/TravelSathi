// Passenger app: start, language, and what an update from staff does to the open screen. All text comes from /api/content.
import { api } from "./api.js";
import { $, app, intent, issue, params, stateWords, store, tr } from "./core.js";
import * as nav from "./nav.js";
import { flash, line, outbox } from "./sending.js";
import * as updates from "./updates.js";
import { cards, home } from "./home.js";
import { choose, urgentQuestion } from "./choose.js";
import { goUrgent, urgent } from "./urgent.js";
import { job } from "./job.js";
import { pickTrip, rights, setTrip } from "./more.js";
import { startTips } from "./tips.js";

nav.register({ home, cards, choose, urgentq: urgentQuestion, urgent, job, rights, trip: pickTrip });

function pickLang() {
  const ok = (l) => l && app.C.languages[l];
  const own = [params.get("lang"), store.get("lang"), ...(navigator.languages || [navigator.language]).map((l) => (l || "").slice(0, 2))];
  return own.find(ok) || "en";
}

function setLang(l) {
  app.lang = l;
  document.documentElement.lang = l;
  for (const b of $("lang").querySelectorAll("[data-lang]")) b.setAttribute("aria-pressed", String(b.dataset.lang === l));
  store.set("lang", l);
}

function firstTrip() {
  const { trips } = app.C;
  const id = [params.get("trip"), store.get("trip")].find((x) => trips[x]) || Object.keys(trips)[0];
  const wanted = params.get("unit") || (id === store.get("trip") ? store.get("unit") : null);
  setTrip(id, trips[id].units.includes(wanted) ? wanted : (trips[id].units.includes("B3") ? "B3" : trips[id].units[0]));
}

// The open screen patches itself; a screen that does not show the job gets the news in the line above the tabs.
updates.onUpdate((changed) => {
  nav.nav.live?.(changed);
  line();
  if (!changed.length) return;
  const news = changed.map((j) => `${issue(j)}: ${stateWords(j)}`).join(" ");
  $("live").textContent = news;
  if (!nav.nav.live) flash(news);
});

async function start() {
  try { app.C = await api("/api/content"); } catch {
    const retry = document.createElement("button");
    retry.className = "btn";
    retry.textContent = "Journey unavailable. Try again";
    retry.onclick = () => location.reload();
    $("screen").replaceChildren(retry);
    return;
  }
  if (window.self !== window.top) document.documentElement.classList.add("embedded");
  setLang(pickLang());
  firstTrip();
  $("lang").addEventListener("click", (e) => {
    const l = e.target.closest("[data-lang]")?.dataset.lang;
    if (l && l !== app.lang) { setLang(l); nav.render(); line(); }
  });
  startTips();
  $("urgent").addEventListener("click", () => goUrgent(intent(app.draft.text.trim() || tr("urgent_button"), null, true)));
  $("tripbar").addEventListener("click", () => nav.current()?.name === "trip" || nav.show({ name: "trip" }));
  updates.start();
  nav.start();
  if (navigator.serviceWorker) navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {});
  outbox.start();
  line();
}
start();
