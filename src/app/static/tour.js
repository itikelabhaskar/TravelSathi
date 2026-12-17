// A short first-visit tour: a few tip bubbles with Next and Skip. Shown once per page (ts:tips:<page>); Skip turns off every tour (ts:tips:off).
// Never in the demo's frames, with ?demo, or under automation (navigator.webdriver).
const LANGS = ["en", "hi", "ta", "te", "mr"];
const WORDS = { next: ["Next", "आगे", "அடுத்து", "తదుపరి", "पुढे"], done: ["Got it", "समझ गया", "சரி", "అర్థమైంది", "समजले"],
  skip: ["Skip", "छोड़ें", "தவிர்க்கவும்", "వదిలేయండి", "वगळा"] };
const key = (page) => "ts:tips:" + page;
const OFF = "ts:tips:off";   // Skip on any page turns every tour off

export function startTour(page, steps, lang) {
  if (document.querySelector("dialog[open]")) return;
  const i = Math.max(0, LANGS.indexOf(lang));
  const q = new URLSearchParams(location.search);
  try {
    if (window.self !== window.top || q.has("demo") || navigator.webdriver || localStorage.getItem(key(page)) || localStorage.getItem(OFF)) return;
  } catch { return; }
  const still = steps.filter((s) => document.querySelector(s.sel));
  if (!still.length) return;
  const w = (k) => WORDS[k][i];
  const motion = !matchMedia("(prefers-reduced-motion: reduce)").matches;
  const box = document.createElement("div");
  box.className = "ts-tour";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-label", "TravelSathi");
  box.lang = lang;
  const text = document.createElement("p");
  text.setAttribute("aria-live", "polite");
  const next = document.createElement("button");
  const skip = document.createElement("button");
  next.type = skip.type = "button";
  next.className = "ts-tour-next";
  skip.className = "ts-tour-skip";
  skip.textContent = w("skip");
  const row = document.createElement("div");
  row.append(skip, next);
  box.append(text, row);
  let n = 0, target = null;
  const close = (all) => {
    try { localStorage.setItem(all === true ? OFF : key(page), "1"); } catch { /* storage blocked */ }
    removeEventListener("keydown", onKey, true);
    removeEventListener("resize", place);
    target?.classList.remove("ts-tour-on");
    document.body.style.paddingBottom = pad;
    box.remove();
  };
  // Beside the target when there is room; otherwise docked at the bottom of the screen with the
  // page padded so the bubble never sits on top of content.
  const pad = document.body.style.paddingBottom;
  function place() {
    if (!target) return;
    const r = target.getBoundingClientRect();
    const bw = Math.min(300, innerWidth - 16);
    const right = innerWidth - r.right - 24 >= bw, left = r.left - 24 >= bw;
    box.classList.toggle("docked", !right && !left);
    if (right || left) {
      document.body.style.paddingBottom = pad;
      box.style.width = bw + "px";
      box.style.left = (right ? r.right + 16 : r.left - bw - 16) + "px";
      const top = Math.max(8, Math.min(innerHeight - box.offsetHeight - 8, r.top + r.height / 2 - box.offsetHeight / 2));
      box.style.top = top + scrollY + "px";
      box.style.bottom = "";
      return;
    }
    box.style.width = box.style.left = box.style.top = "";
    document.body.style.paddingBottom = box.offsetHeight + 24 + "px";
    const room = innerHeight - box.offsetHeight - 24;
    const fits = r.height < room - 16;
    if (r.top < 8 || !fits) scrollBy({ top: r.top - 8, behavior: "instant" });
    else if (r.bottom > room) scrollBy({ top: r.bottom - room + 8, behavior: "instant" });
  }
  function show() {
    target?.classList.remove("ts-tour-on");
    const s = still[n];
    target = document.querySelector(s.sel);
    target.classList.add("ts-tour-on");
    text.textContent = s.text[i];
    next.textContent = w(n === still.length - 1 ? "done" : "next");
    box.classList.toggle("still", !motion);
    target.scrollIntoView({ block: "center", behavior: "instant" });
    place();
    next.focus({ preventScroll: true });
  }
  const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
  next.addEventListener("click", () => { if (++n >= still.length) close(); else show(); });
  skip.addEventListener("click", () => close(true));
  addEventListener("keydown", onKey, true);
  addEventListener("resize", place);
  addEventListener("scroll", () => { if (!box.classList.contains("docked")) place(); }, { passive: true });
  document.body.append(box);
  show();
}
