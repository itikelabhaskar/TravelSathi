// A short first-visit tour: a few tip bubbles with Next and Skip. Shown once per page (ts:tips:<page>).
// Never in the demo's frames, with ?demo, or under automation (navigator.webdriver).
const LANGS = ["en", "hi", "ta", "te", "mr"];
const WORDS = { next: ["Next", "आगे", "அடுத்து", "తదుపరి", "पुढे"], done: ["Got it", "समझ गया", "சரி", "అర్థమైంది", "समजले"],
  skip: ["Skip", "छोड़ें", "தவிர்", "వదిలేయండి", "वगळा"] };
const key = (page) => "ts:tips:" + page;

export function startTour(page, steps, lang) {
  const i = Math.max(0, LANGS.indexOf(lang));
  const q = new URLSearchParams(location.search);
  try {
    if (window.self !== window.top || q.has("demo") || navigator.webdriver || localStorage.getItem(key(page))) return;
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
  const close = () => {
    try { localStorage.setItem(key(page), "1"); } catch { /* storage blocked */ }
    removeEventListener("keydown", onKey, true);
    removeEventListener("resize", place);
    target?.classList.remove("ts-tour-on");
    box.remove();
  };
  function place() {
    if (!target) return;
    const r = target.getBoundingClientRect();
    const bw = Math.min(300, innerWidth - 16);
    box.style.width = bw + "px";
    box.style.left = Math.max(8, Math.min(innerWidth - bw - 8, r.left + r.width / 2 - bw / 2)) + "px";
    const below = !still[n].above && r.bottom + 12 + box.offsetHeight < innerHeight || r.top < box.offsetHeight + 16;
    box.style.top = (below ? r.bottom + 12 : r.top - box.offsetHeight - 12) + scrollY + "px";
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
  skip.addEventListener("click", close);
  addEventListener("keydown", onKey, true);
  addEventListener("resize", place);
  document.body.append(box);
  show();
}
