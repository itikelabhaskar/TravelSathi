// Tooltips. The words live in data-tip and CSS shows them on hover and keyboard focus; on touch a long press opens one.
// The tip sits above its element, or below it near the top, and keeps inside the screen at the sides.
const HOLD_MS = 450;
let timer = 0;
let held = null;          // the element a long press just opened: the click that follows the press must not act

const tipOf = (t) => (t instanceof Element ? t.closest("[data-tip]") : null);

function place(el) {
  const r = el.getBoundingClientRect();
  const room = el.closest("main")?.getBoundingClientRect().top ?? 0;
  const half = Math.min(140, innerWidth / 2 - 12);
  const mid = r.left + r.width / 2;
  el.classList.toggle("tip-l", mid < half + 12);
  el.classList.toggle("tip-r", mid >= half + 12 && mid > innerWidth - half - 12);
  el.classList.toggle("tip-b", r.top - room < 90);
}

const closeAll = (keep) => { for (const e of document.querySelectorAll("[data-tip].open")) if (e !== keep) e.classList.remove("open"); };

export function startTips() {
  addEventListener("pointerdown", (e) => {
    const el = tipOf(e.target);
    held = null;
    closeAll(el);
    clearTimeout(timer);
    if (!el || e.pointerType === "mouse") return;
    timer = setTimeout(() => { place(el); el.classList.toggle("open"); held = el; }, HOLD_MS);
  }, true);
  const stop = () => clearTimeout(timer);
  for (const type of ["pointerup", "pointercancel", "scroll"]) addEventListener(type, stop, true);
  addEventListener("scroll", () => closeAll(null), { capture: true, passive: true });
  addEventListener("click", (e) => {
    if (held && held.contains(e.target)) { e.preventDefault(); e.stopPropagation(); }
    held = null;
  }, true);
  addEventListener("contextmenu", (e) => { if (tipOf(e.target)) e.preventDefault(); });
  addEventListener("keydown", (e) => { if (e.key === "Escape") closeAll(null); });
  for (const type of ["pointerover", "focusin"]) addEventListener(type, (e) => { const el = tipOf(e.target); if (el) place(el); }, true);
}
