// Guide the visitor through the same passenger, crew and desk screens they can use themselves.
import { createPlayer, STORY } from "./demo-story.js";
import { api } from "./api.js";

const $ = (id) => document.getElementById(id);
const frames = [...document.querySelectorAll(".stage iframe")];
const [ta, te, hi, crew, board] = frames;
const phones = [ta, te, hi];
const tabs = [...document.querySelectorAll(".roles button")];
const scenes = [ta, te, hi, board, crew, crew, crew, crew, hi];
const meter = document.querySelector("progress");
const intro = $("line").textContent;
if (document.documentElement.hasAttribute("data-replay")) {
  document.querySelector(".mode").textContent = "Guided demo · Saved Param 2 results";
}

function follow(frame) {
  frames.forEach((f, i) => {
    f.classList.toggle("selected", f === frame);
    f.inert = f !== frame;
    tabs[i].setAttribute("aria-pressed", String(f === frame));
  });
  frame.parentElement.classList.toggle("desk-view", frame === board);
}

async function resetData() {
  await api("/api/demo/reset", {});
  for (const frame of phones) {
    const who = new URL(frame.src).searchParams.get("reporter");
    for (const key of ["outbox", "coach", "updates", "answers", "rules"]) {
      try { localStorage.removeItem(`ts:${who}:${key}`); } catch { /* unavailable */ }
    }
  }
  await Promise.all(frames.map(f => new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error("loading the journey")), 15000);
    f.addEventListener("load", () => { clearTimeout(timeout); resolve(); }, { once: true });
    f.src = f.getAttribute("src");
  })));
  follow(ta);
}

const ui = {
  follow,
  caption(i, text) {
    $("step").textContent = i < 0 ? "Ready" : `${i + 1} of ${STORY.length}`;
    meter.value = i + 1;
    $("line").textContent = text;
    $("caption").classList.remove("bad");
    if (i >= 0) follow(scenes[i]);
  },
  fail(why) {
    $("step").textContent = "Paused";
    $("line").textContent = `Step failed: ${why}. Restart or explore the tabs.`;
    $("caption").classList.add("bad");
  },
  done() {
    $("play").textContent = "Play again";
  },
  state(playing, paused) {
    $("play").disabled = playing;
    $("pause").hidden = !playing;
    $("pause").textContent = paused ? "Resume" : "Pause";
  },
};

const player = createPlayer({ phones, crew, board, ui, reset: resetData });
tabs.forEach((tab, i) => tab.addEventListener("click", () => {
  if (player.playing && $("pause").textContent === "Pause") player.pause();
  follow(frames[i]);
}));
$("play").addEventListener("click", () => player.play());
$("pause").addEventListener("click", () => player.pause());
$("reset").addEventListener("click", async (e) => {
  player.stop();
  const b = e.currentTarget;
  b.disabled = $("play").disabled = true;
  try {
    await resetData();
    ui.caption(-1, intro);
    $("play").textContent = "Play the story";
  } catch (error) {
    ui.fail(error.message);
  } finally {
    b.disabled = $("play").disabled = false;
  }
});
follow(ta);
