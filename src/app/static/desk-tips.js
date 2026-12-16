// Tooltips on touch: a long press on anything with data-tip shows it (class "open"); a tap elsewhere hides it.
// Hover and keyboard focus are pure CSS (c-tokens.css).
const HOLD_MS = 450;

export function longPressTips(root = document) {
  let timer = 0;
  let pressed = null;
  const closeAll = (except) => {
    for (const el of root.querySelectorAll("[data-tip].open")) if (el !== except) el.classList.remove("open");
  };
  root.addEventListener("touchstart", (e) => {
    const el = e.target.closest && e.target.closest("[data-tip]");
    clearTimeout(timer);
    if (!el) { closeAll(null); return; }
    pressed = el;
    timer = setTimeout(() => { closeAll(el); el.classList.toggle("open"); pressed = null; }, HOLD_MS);
  }, { passive: true });
  const cancel = () => { clearTimeout(timer); pressed = null; };
  root.addEventListener("touchend", cancel, { passive: true });
  root.addEventListener("touchmove", cancel, { passive: true });
  root.addEventListener("keydown", (e) => { if (e.key === "Escape") closeAll(null); });
  return () => pressed;
}
