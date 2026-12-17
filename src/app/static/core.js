// What every passenger screen shares: content, language, trip, the draft, storage and small text helpers.
import { newId } from "./api.js";

export const params = new URLSearchParams(location.search);
export const replay = document.documentElement.hasAttribute("data-replay");
const scope = params.get("reporter");           // the demo gives each phone its own scope
const PREFIX = scope ? `ts:${scope}:` : "ts:";

export const store = {
  get(k) { try { return localStorage.getItem(PREFIX + k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(PREFIX + k, v); } catch { /* private mode or full */ } },
  json(k, fallback) { try { return JSON.parse(this.get(k)) ?? fallback; } catch { return fallback; } },
};
export const reporterId = scope || store.get("reporter") || (() => { const id = newId(); store.set("reporter", id); return id; })();

export const app = { C: null, lang: "en", tripId: "", unit: "", draft: { text: "", rights: "" } };
export const $ = (id) => document.getElementById(id);

export const say = (dict, lang = app.lang) => (dict && (dict[lang] || dict.en)) || "";
export function tr(key, vars) {
  let s = say(app.C.strings[key]);
  for (const [k, v] of Object.entries(vars || {})) s = s.replace(`{${k}}`, v);
  return s;
}
export const trip = (id = app.tripId) => app.C.trips[id];
export const isRail = (id) => trip(id).mode === "rail";
// Keep the server's canonical unit in API calls and translate only its label.
const places = { "Departure gate": "gate", "On board": "board", "Arrival belt": "belt" };
export const place = unit => places[unit] ? tr(places[unit]) : unit;
export const recordNote = job => tr(job.card_id === "rail-no-cooling" ? "record_note" : "report_log");
export const cardOf = (id) => app.C.cards.find((c) => c.id === id);
export const setBusy = (btn, on) => (on ? btn.setAttribute("aria-busy", "true") : btn.removeAttribute("aria-busy"));

export const people = (n) => (n === 1 ? tr("one_person") : tr("n_people", { n }));
export const clock = (iso) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
export const day = (date) => new Date(`${date}T12:00`).toLocaleDateString(`${app.lang}-IN-u-nu-latn`, { day: "numeric", month: "short" });

// The name of a job's problem: its card, or a general name when it has none.
export function issue(job, lang = app.lang) {
  const card = job.card_id && cardOf(job.card_id);
  return say(card ? card.label : app.C.strings[job.urgent ? "urgent_button" : "something_else"], lang);
}
export const boardNames = (job) => [app.lang, "en"].map((lang) => ({ lang, text: issue(job, lang) }));

export function stateWords(job) {
  return tr(job.status === "open" && job.reopened ? "st_reopened" : `st_${job.status}`);
}

// On a flight the problem says where it is: bags are at the belt and a hot cabin is on board, whatever place was set.
const PLACE = { "air-belt": "Arrival belt", "air-bag-missing": "Arrival belt", "air-cabin-hot": "On board" };
export const intent = (text, card_id, urgent) => ({
  client_id: newId(), trip_id: app.tripId, unit: trip().units.includes(PLACE[card_id]) ? PLACE[card_id] : app.unit, text, lang: app.lang, reporter_id: reporterId, card_id, urgent, at: Date.now() });
