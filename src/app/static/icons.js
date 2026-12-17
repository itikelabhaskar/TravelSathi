// Line pictograms (24 px grid, drawn with the text colour) and which picture each problem card wears.
const NS = "http://www.w3.org/2000/svg";
const P = {
  ac: "M12 3v18M4.5 7.5l15 9M19.5 7.5l-15 9M9.5 4.5L12 7l2.5-2.5M9.5 19.5L12 17l2.5 2.5",
  water: "M12 3c3.5 4.5 6 7.5 6 11a6 6 0 0 1-12 0c0-3.5 2.5-6.5 6-11z",
  toilet: "M4 4h5v8H4zM4 12h16a7 7 0 0 1-7 7H9a5 5 0 0 1-5-5zM8 18l-1 3h8l-1-2M12 9h8M16 2v4m-2-2h4",
  shield: "M12 3l8 3v6c0 4.5-3.5 8-8 9-4.5-1-8-4.5-8-9V6zM12 8v5M12 16v.01",
  food: "M7 3v8M5 3v5a2 2 0 0 0 4 0V3M7 11v10M17 21V3c-2.5 1.5-3.5 4-3.5 7 0 1.5 1 2.5 3.5 2.5",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0zM12 7v5l3.5 2",
  more: "M6 12h.01M12 12h.01M18 12h.01",
  danger: "M12 3l10 18H2zM12 10v5M12 18v.01",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0zM15 15l6 6",
  vector: "M3 10v4M7.5 6v12M12 3v18M16.5 8v8M21 10v4",
  check: "M5.5 12.5l4.5 4.5L19 7.5",
  send: "M21 3L10 14M21 3l-7 18-4-7-7-4z",
  person: "M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0zM4 21c1-4 4-6 8-6s7 2 8 6",
  up: "M7 11v9H4v-9zM7 11l4-8c1.5 0 2.5 1 2.5 2.5V9h5a2 2 0 0 1 2 2.3l-1.2 7a2 2 0 0 1-2 1.7H7",
  down: "M7 13V4H4v9zM7 13l4 8c1.5 0 2.5-1 2.5-2.5V15h5a2 2 0 0 0 2-2.3l-1.2-7a2 2 0 0 0-2-1.7H7",
  mic: "M9 6a3 3 0 0 1 6 0v5a3 3 0 0 1-6 0zM5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21",
  keys: "M4.5 5h15a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM6.5 9h.01M10 9h.01M14 9h.01M17.5 9h.01M7.5 15h9",
  train: "M7 3h10a3 3 0 0 1 3 3v9a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3zM4 11h16M8 21l2-3M16 21l-2-3M8 14.5h.01M16 14.5h.01",
  plane: "M12 2.5c1 0 1.5 1 1.5 2V10l7.5 4.5V17l-7.5-2.5V19l2 1.5V22L12 21l-3.5 1v-1.5l2-1.5v-4.5L3 17v-2.5L10.5 10V4.5c0-1 .5-2 1.5-2z",
  people: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20c.8-3.5 3.3-5.5 6.5-5.5s5.7 2 6.5 5.5M16 4.3a3.5 3.5 0 0 1 0 6.4M18 14.8c1.8.7 3 2.6 3.5 5.2",
  bolt: "M13 2L4 14h7l-1 8 9-12h-7z",
  bed: "M3 18V6M3 13h18v5M21 13a3 3 0 0 0-3-3h-7v3M7 11.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3z",
  seat: "M7 3v10h10M7 13l-1 8M17 13v8M7 9h7a2 2 0 0 1 2 2v2",
  medical: "M9 3h6v6h6v6h-6v6H9v-6H3V9h6z",
  thermo: "M14 14.8V5a2 2 0 0 0-4 0v9.8a4 4 0 1 0 4 0zM12 11v6",
  bag: "M5 8h14v12H5zM9 8V5h6v3",
  gate: "M4 21V5h16v16M9 21V10h6v11",
  wheel: "M10 6.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zM10 8v6h6l2 5M14 11h-4M7.5 12a5 5 0 1 0 7 5.5",
  ban: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0zM5.6 5.6l12.8 12.8",
  rupee: "M7 4h10M7 8.5h10M11 4c3 0 4.5 2 4.5 4.5S14 13 11 13H7l8 8",
  share: "M12 3v12M7 8l5-5 5 5M5 13v6a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6",
  phone: "M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2",
  chev: "M9 6l6 6-6 6",
  x: "M6 6l12 12M18 6L6 18",
  doc: "M6 3h9l4 4v14H6zM14 3v5h5M9 13h6M9 17h6",
};

export function icon(name, cls = "ic") {
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", cls);
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  const path = document.createElementNS(NS, "path");
  path.setAttribute("d", P[name] || P.more);
  svg.append(path);
  return svg;
}

const CARD = {
  "rail-no-cooling": "ac", "rail-too-cold": "thermo", "rail-no-water": "water", "rail-dirty-toilet": "toilet", "rail-power": "bolt",
  "rail-bedroll": "bed", "rail-food": "food", "rail-seat": "seat", "rail-security": "shield", "rail-medical": "medical", "rail-late": "clock",
  "air-delay": "clock", "air-cancel": "ban", "air-gate": "gate", "air-cabin-hot": "thermo", "air-dirty-cabin": "toilet", "air-belt": "bag", "air-bag-missing": "bag",
  "air-wheelchair": "wheel", "air-denied": "ban", "air-medical": "medical", "air-security": "shield",
};
// A job's picture: its card's, or the danger sign for an urgent report without a card.
export const cardIcon = (id, urgent = false) => CARD[id] || (urgent ? "danger" : "more");

// The picture buttons, six for each mode. Each previews its card for the trip's mode; a picture with no card for that mode is not shown.
export const PICTURES = [
  { key: "ac", icon: "ac", rail: "rail-no-cooling", air: "air-cabin-hot" },
  { key: "water", icon: "water", rail: "rail-no-water" },
  { key: "toilet", icon: "toilet", rail: "rail-dirty-toilet", air: "air-dirty-cabin" },
  { key: "safety", icon: "shield", rail: "rail-security", air: "air-security" },
  { key: "food", icon: "food", rail: "rail-food" },
  { key: "delay", icon: "clock", rail: "rail-late", air: "air-delay" },
  { key: "bag", icon: "bag", air: "air-belt" }, { key: "wheelchair", icon: "wheel", air: "air-wheelchair" },
];

// A round picture: the disc the passenger site uses for every problem.
export function disc(name, cls = "disc") {
  const el = document.createElement("span");
  el.className = cls;
  el.setAttribute("aria-hidden", "true");
  el.append(icon(name));
  return el;
}
