// What the staff board files share: language, content and small text helpers.
import { TEXT, DESKS } from "./staff-text.js";

export const board = { content: null, lang: "en" };

// The language is the staff board's own choice; the passenger page keeps its own key.
export const store = {
  get(k) { try { return localStorage.getItem("ts-staff:" + k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem("ts-staff:" + k, v); } catch { /* storage blocked */ } },
};

export const supported = (l) => !!l && !!board.content.languages[l] && !!TEXT.board[l];
export const say = (dict, lang = board.lang) => (dict && (dict[lang] || dict.en)) || "";
export function T(key, vars) {
  let s = say(TEXT[key]);
  for (const [k, v] of Object.entries(vars || {})) s = s.replaceAll(`{${k}}`, String(v));
  return s;
}
export const cardOf = (id) => id && board.content.cards.find((c) => c.id === id);
export const cardLabel = (id) => (cardOf(id) ? say(cardOf(id).label) : T("no_card"));
export const deskName = (id) => (DESKS[id] && DESKS[id][board.lang]) || board.content.desks[id] || id;
export const langName = (l) => board.content.languages[l] || l;
export const day = (date) => new Date(`${date}T12:00`).toLocaleDateString(`${board.lang}-IN-u-nu-latn`, { day: "numeric", month: "short" });
export const setText = (el, s) => { if (el.textContent !== s) el.textContent = s; };

// The names on a job's nameboard: the staff language first, then the other languages passengers wrote in.
export function boardNames(job) {
  const card = cardOf(job.card_id);
  if (!card && !job.urgent) return [{ lang: board.lang, text: T("no_card") }];
  const label = card ? card.label : board.content.strings.urgent_button;
  const others = job.status === "closed" ? [] : job.languages.filter((l) => l !== board.lang);
  return [board.lang, ...others].map((lang) => ({ lang, text: say(label, lang) }));
}
