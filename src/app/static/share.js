// The record a passenger can keep: plain text to the phone's share sheet, or to the clipboard.
import { day, isRail, issue, people, place as placeLabel, recordNote, stateWords, tr, trip } from "./core.js";
import { times } from "./job.js";

export function recordText(j) {
  const t = trip(j.trip_id);
  const place = isRail(j.trip_id) ? `${tr("coach")} ${j.unit}` : placeLabel(j.unit);
  const names = [...new Set([issue(j), issue(j, "en")])];
  return [`${place}, ${t.name}, ${day(t.date)}`, ...names, "", ...times(j), people(j.people), stateWords(j), "", recordNote(j)].join("\n");
}

// "shared", "copied", or "" when the passenger closed the share sheet or nothing worked.
export async function shareRecord(j) {
  const text = recordText(j);
  if (navigator.share) {
    try { await navigator.share({ text }); return "shared"; } catch (e) { if (e.name === "AbortError") return ""; }
  }
  try { await navigator.clipboard.writeText(text); return "copied"; } catch { return copyByHand(text) ? "copied" : ""; }
}

// The clipboard API is missing on plain http, such as a laptop serving phones on the same Wi-Fi.
function copyByHand(text) {
  const back = document.activeElement;
  const box = document.createElement("textarea");
  box.className = "sr";
  box.value = text;
  document.body.append(box);
  box.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch { /* not allowed */ }
  box.remove();
  back?.focus({ preventScroll: true });
  return ok;
}
