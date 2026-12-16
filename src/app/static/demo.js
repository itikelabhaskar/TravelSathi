// The demo page: Play the story, Pause and Reset. The phones and the board are separate pages in iframes.
import { createPlayer } from "./demo-story.js";

const $ = (id) => document.getElementById(id);
const phones = [...document.querySelectorAll("iframe.phone:not(.crew)")];
const crew = document.querySelector("iframe.crew");
const board = document.querySelector("iframe.board");

// A reset also empties what the phones have queued, then reloads them, so no old report comes back.
async function resetData() {
  for (const f of phones) {
    const who = new URL(f.src).searchParams.get("reporter");
    try { if (who) localStorage.removeItem(`ts:${who}:outbox`); } catch { /* private mode */ }
  }
  try { await fetch("/api/demo/reset", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }); } catch { /* ignore */ }
  // Resolve once every frame has loaded again; until then a frame still holds the old page.
  await Promise.all([...phones, crew, board].filter(Boolean).map((f) => new Promise((done) => {
    f.addEventListener("load", done, { once: true });
    f.contentWindow.location.reload();
  })));
}

const ui = {
  caption(i, text) {
    $("step").hidden = i < 0;
    $("step").textContent = i < 0 ? "" : `${i + 1} of 9`;
    $("line").textContent = text;
    $("caption").classList.remove("bad");
  },
  fail(why) {
    $("step").hidden = true;
    $("line").textContent = `Step failed: ${why}`;
    $("caption").classList.add("bad");
  },
  done() { $("step").textContent = "9 of 9"; },
  state(playing, paused) {
    $("play").disabled = playing;
    $("pause").hidden = !playing;
    $("pause").textContent = paused ? "Resume" : "Pause";
    $("play").setAttribute("aria-busy", String(playing));
  },
};

const player = createPlayer({ phones, crew, board, ui, reset: resetData });
$("play").addEventListener("click", () => player.play());
$("pause").addEventListener("click", () => player.pause());
$("reset").addEventListener("click", async (e) => {
  const b = e.currentTarget;
  player.stop();
  b.setAttribute("aria-busy", "true");
  await resetData();
  ui.caption(-1, "Press Play the story to watch one problem go from report to fix.");
  b.removeAttribute("aria-busy");
});
