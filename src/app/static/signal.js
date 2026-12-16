// Colour light signal: three lamps, one lit. The state words always stand beside it, so it is hidden from screen readers.
import { h } from "./api.js";

const LIT = { open: "red", accepted: "yellow", fixed: "yellow", closed: "green" };

export function signal(big = false) {
  const el = h("span", { class: big ? "signal big" : "signal", "aria-hidden": "true" },
    ["red", "yellow", "green"].map((c) => h("i", { class: c })));
  return { el, set(status) { const lit = LIT[status] || "none"; if (el.dataset.lit !== lit) el.dataset.lit = lit; } };
}

// One lamp on its own, for places too small for a signal head.
export const lamp = (status) => h("i", { class: "lamp", "data-lit": LIT[status], "aria-hidden": "true" });

// The state of several jobs together: the one that most needs staff.
export const worst = (states) => ["open", "accepted", "fixed", "closed"].find((s) => states.includes(s));
