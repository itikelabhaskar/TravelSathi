// Staff search: a word in any language gives the closest reports in all languages. A result opens its job.
import { api, h } from "./api.js";
import { T, cardLabel, langName, setText } from "./staff-core.js";

const form = document.getElementById("find");
const input = document.getElementById("q");
const hits = document.getElementById("hits");
let found = null;          // {matches} or {error}
let seq = 0;

// jobOf(id) gives a job from the board; onOpen(id) shows it.
export function setupSearch({ jobOf, onStart, onOpen }) {
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) { input.focus(); return; }
    const btn = form.querySelector("button");
    const mine = ++seq;
    btn.setAttribute("aria-busy", "true");
    let reply;
    try { reply = await api("/api/jobs/search", { text }); } catch (err) { reply = { error: err.status === 503 ? "no_model" : "no_server" }; }
    if (mine !== seq) return;
    btn.removeAttribute("aria-busy");
    found = reply;
    paintSearch(jobOf, onOpen);
    onStart();
  });
}

export function closeSearch() {
  seq += 1;
  found = null;
  form.querySelector("button").removeAttribute("aria-busy");
  hits.hidden = true;
  hits.replaceChildren();
}

export function paintSearch(jobOf, onOpen) {
  setText(document.getElementById("q-label"), T("search"));
  setText(form.querySelector("button"), T("search_btn"));
  if (!found) return;
  hits.hidden = false;
  if (found.error || !found.matches.length) { hits.replaceChildren(h("p", { text: T(found.error || "no_reports") })); return; }
  hits.replaceChildren(h("h2", { text: T("closest") }), ...found.matches.map((m) => {
    const job = jobOf(m.job_id);
    return h("button", { class: "hit", type: "button", onclick: () => onOpen(m.job_id) },
      h("span", { class: "words", lang: m.lang, text: m.text }),
      h("span", { class: "lang-tag", lang: m.lang, text: langName(m.lang) }),
      job && h("span", { class: "which" }, h("b", { text: job.unit }), ` ${cardLabel(job.card_id)}`));
  }));
}
