// Round pictograms for the job cards and small status icons, drawn as inline SVG (stroke style of the mockups).
const NS = "http://www.w3.org/2000/svg";

const PATHS = {
  train: "M7 3h10a3 3 0 0 1 3 3v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a3 3 0 0 1 3-3ZM4 11h16M12 3v8M8 15h.1M16 15h.1M8 18l-3 3m11-3 3 3",
  right: "m9 6 6 6-6 6",
  arrow: "M3 12h18m-6-6 6 6-6 6",
  play: "M6 4l14 8-14 8Z",
  external: "M6 18 18 6M7 6h11v11",
  switch: "M4 8h16l-4-4M20 16H4l4 4",
  inbox: "M3 14l3-9h12l3 9v5H3zM3 13h5l2 3h4l2-3h5",
  group: "M9 4a4 4 0 1 0 0 8 4 4 0 1 0 0-8M2 20a7 6 0 0 1 14 0M16 5a3.5 3.5 0 0 1 0 7M18 15q3 1 4 5",
  snow: "M12 3v18M4.5 7.5l15 9M19.5 7.5l-15 9M9.5 4.5L12 7l2.5-2.5M9.5 19.5L12 17l2.5 2.5",
  bolt: "M13 3L5 13h6l-1 8 8-10h-6z",
  drop: "M12 3C8 8.5 6 11.5 6 15a6 6 0 0 0 12 0c0-3.5-2-6.5-6-12z",
  broom: "M14 3l-4 8M7 11h8l2 3-3 7H8l-3-7zM9 15l-1 5M13 15l1 5",
  bed: "M3 18V7M3 14h18v4M21 14v-2a3 3 0 0 0-3-3h-7v5M6.5 11.5h.01",
  cup: "M5 8h11v6a5 5 0 0 1-5 5h-1a5 5 0 0 1-5-5zM16 10h2a2 2 0 0 1 0 4h-2M8 3v2M12 3v2",
  ticket: "M3 8a2 2 0 0 0 0 4v0a2 2 0 0 1 0 0v4h18v-4a2 2 0 0 1 0-4V8zM14 8v8",
  shield: "M12 3l8 3v6c0 4.5-3.2 7.8-8 9-4.8-1.2-8-4.5-8-9V6zM12 8v5M12 16v.01",
  cross: "M9 4h6v5h5v6h-5v5H9v-5H4V9h5z",
  clock: "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 8v4l3 2",
  seat: "M7 4v9a3 3 0 0 0 3 3h8M7 13H5M10 16v4M18 16v4",
  plane: "M3 13l18-8-5 15-4-6zM12 14l-2 5",
  alert: "M12 3l10 18H2zM12 10v5M12 18v.01",
  // status
  dot: "M12 6a6 6 0 1 0 0 12 6 6 0 0 0 0-12z",
  hand: "M6 12l4 4 8-9",
  walk: "M13 4a1.5 1.5 0 1 0 0 .01M10 21l2-6-3-3 2-4 4 3 3 1M9 12l-3 2",
  check: "M5 12.5l4.5 4.5L19 7.5",
  checks: "M2.5 12.5l4.5 4.5L15 8M10 14.5l2 2.5L21.5 7",
  person: "M12 4a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7zM5 20a7 7 0 0 1 14 0",
  timer: "M12 7v5l3 2M12 4a8 8 0 1 0 .01 0M9 2h6",
  bell: "M6 17V11a6 6 0 0 1 12 0v6l2 2H4zM10 21a2 2 0 0 0 4 0",
  again: "M4 12a8 8 0 0 1 14-5.3L20 9M20 4v5h-5M20 12a8 8 0 0 1-14 5.3L4 15M4 20v-5h5",
};

export function icon(name) {
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("class", "ic");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const p = document.createElementNS(NS, "path");
  p.setAttribute("d", PATHS[name] || PATHS.alert);
  svg.append(p);
  return svg;
}

const BY_CARD = { "rail-no-cooling": "snow", "rail-too-cold": "snow", "rail-power": "bolt", "rail-seat": "seat", "rail-security": "shield", "rail-medical": "cross" };
const BY_DESK = { "air-cabin": "seat", "air-operations": "plane", "rail-electrical": "bolt", "rail-water": "drop", "rail-cleaning": "broom", "rail-linen": "bed", "rail-catering": "cup",
  "rail-ticketing": "ticket", "rail-police": "shield", "rail-medical": "cross", "rail-control": "clock" };

export const dutyIcon = (desk) => icon(BY_DESK[desk] || "person");
export const jobIcon = (job) => icon(BY_CARD[job.card_id] || BY_DESK[job.desk] || (job.urgent ? "alert" : "clock"));
export const STATUS_ICON = { open: "dot", accepted: "walk", fixed: "check", closed: "checks" };
