// One job on the staff board: nameboard, signal with facts, and the buttons. Patched only when something changed.
import { api, h } from "./api.js";
import { nameboard } from "./board.js";
import { signal } from "./signal.js";
import { T, board, boardNames, day, deskName, langName, setText } from "./staff-core.js";
import { paintWhy } from "./staff-why.js";

// onAction runs after Accept or Fixed, so the board can ask the server for the truth.
export function makeRow(id, onAction) {
  const r = { id, open: false, sig: "", dataSig: "", whySig: "", seq: 0, data: null, failed: false, job: null };
  const press = (status) => (e) => setStatus(r, status, e.currentTarget, onAction);
  r.light = signal(true);
  r.state = h("p", { class: "state-words" });
  r.more = h("p", { class: "more" });
  r.people = h("p", { class: "people" });
  r.desk = h("p", { class: "desk" });
  r.langs = h("p", { class: "langs" });
  r.stop = h("p", { class: "stop" });
  r.trip = h("p", { class: "trip" });
  r.board = h("div");
  r.accept = h("button", { class: "btn", type: "button", onclick: press("accepted") });
  r.fixed = h("button", { class: "btn ghost", type: "button", onclick: press("fixed") });
  r.whyBtn = h("button", { class: "btn quiet", type: "button", "aria-expanded": "false", "aria-controls": `why-${id}`, onclick: () => toggleWhy(r) });
  r.panel = h("div", { class: "why", id: `why-${id}`, hidden: true });
  r.el = h("article", { class: "job", tabindex: "-1" }, r.board,
    h("div", { class: "facts" }, r.light.el, h("div", { class: "now" }, r.state, r.more, r.people),
      h("div", { class: "where" }, r.desk, r.stop, r.langs, r.trip)),
    h("div", { class: "btns" }, r.accept, r.fixed, r.whyBtn), r.panel);
  return r;
}

async function setStatus(r, status, btn, onAction) {
  btn.setAttribute("aria-busy", "true");
  try { await api(`/api/jobs/${r.id}/status`, { status }); } catch { /* the next poll shows the truth */ }
  btn.removeAttribute("aria-busy");
  onAction();
}

export function patch(r, job) {
  const data = [job.status, job.people, job.languages, job.urgent, job.repeat, job.next_stop, job.card_id, job.reports.length, job.reopened, job.yes, job.no];
  const dataSig = JSON.stringify(data);
  const sig = JSON.stringify([...data, board.lang]);
  r.job = job;
  r.dataSig = dataSig;
  if (sig === r.sig) return;
  r.sig = sig;
  const closed = job.status === "closed";
  const trip = board.content.trips[job.trip_id];
  r.el.dataset.status = job.status;
  const sign = nameboard({ unit: job.unit, names: boardNames(job) });
  r.board.replaceWith(sign);
  r.board = sign;
  r.light.set(job.status);
  const again = job.reopened > 0 && job.status !== "fixed" && !closed;
  setText(r.state, T(job.status === "open" && again ? "reopened" : job.status));
  const lines = [];
  if (job.urgent) lines.push(h("span", { class: "tag", text: T("urgent") }));
  if (job.repeat) lines.push(h("span", { text: T("repeat") }));
  if (job.status === "fixed") lines.push(h("span", { text: T("waiting", { yes: job.yes, no: job.no }) }));
  if (job.status === "accepted" && again) lines.push(h("span", { text: T("reopened") }));
  r.more.replaceChildren(...lines);
  r.more.hidden = !lines.length;
  setText(r.people, job.people === 1 ? T("people_one") : T("people_many", { n: job.people }));
  setText(r.desk, deskName(job.desk));
  setText(r.stop, job.next_stop ? T("next_stop", { stop: job.next_stop }) : "");
  r.stop.hidden = !job.next_stop || closed;
  r.langs.replaceChildren(...job.languages.map((l) => h("span", { class: "lang-tag", lang: l, text: langName(l) })));
  setText(r.trip, trip ? `${trip.name}, ${day(trip.date)}` : job.trip_id);
  setText(r.accept, T("accept"));
  setText(r.fixed, T("fixed"));
  setText(r.whyBtn, T("why"));
  // Accept keeps its place when used, so a double tap cannot land on Fixed.
  r.accept.disabled = job.status !== "open";
  r.accept.hidden = r.fixed.hidden = job.status === "fixed" || closed;
  r.fixed.classList.toggle("ghost", job.status === "open");
  if (r.open && r.whySig !== dataSig) loadWhy(r, dataSig);
  else if (r.open) paintWhy(r);
}

export async function toggleWhy(r, open = !r.open) {
  if (r.open === open) return;
  r.open = open;
  r.whyBtn.setAttribute("aria-expanded", String(r.open));
  r.panel.hidden = !r.open;
  if (!r.open) return;
  r.whyBtn.setAttribute("aria-busy", "true");
  await loadWhy(r, r.dataSig);
  r.whyBtn.removeAttribute("aria-busy");
}

async function loadWhy(r, sig) {
  r.whySig = sig;
  const mine = ++r.seq;
  let data = null;
  try { data = await api(`/api/jobs/${r.id}/why`); } catch { /* shown in the panel */ }
  if (mine !== r.seq) return;      // a newer request owns the panel
  r.data = data;
  r.failed = !data;
  if (r.failed) r.whySig = "";
  paintWhy(r);
}
