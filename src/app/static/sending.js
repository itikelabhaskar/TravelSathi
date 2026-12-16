// Sending: the outbox owns every report; a screen only watches its own. The line above the tabs tells what is waiting.
import { h } from "./api.js";
import { cleanText } from "./privacy.js";
import { createOutbox } from "./outbox.js";
import { $, app, setBusy, store, tr } from "./core.js";
import { nav, show } from "./nav.js";
import * as updates from "./updates.js";

const watch = new Map();           // client_id -> what to do on this screen when the outbox settles that report
export const outbox = createOutbox(store, onOutbox);

// The refund rules of a job, kept so its screen can show them again later.
const rules = store.json("rules", {});
export const rulesOf = (id) => rules[id] || [];

function onOutbox(type, item, extra) {
  if (type === "change") return line();
  if (type === "queued") failed = true;
  const w = watch.get(item.client_id);
  if (type !== "queued") watch.delete(item.client_id);
  if (type === "sent") {
    rules[extra.job_id] = extra.rule_ids;
    store.set("rules", JSON.stringify(rules));
    if (cleanText(app.draft.text) === item.text) app.draft.text = "";
    updates.poke();
  }
  const seen = w ? w[type](extra) : false;
  if (!seen && type === "sent") flash(saved(extra.people));
  if (!seen && type === "dropped") {
    flash(tr("failed"));
    // The message says the text is still here, so put it back unless the box holds something else.
    if (!item.urgent && !app.draft.text.trim()) {
      app.draft.text = item.text;
      const box = $("text");
      if (box && !box.value.trim()) box.value = item.text;
    }
  }
  line();
}

export const saved = (n) => (n > 1 ? tr("sent_joined", { n }) : tr("sent_first"));

let flashText = "";
let flashTimer = 0;
export function flash(text) {
  flashText = text;
  clearTimeout(flashTimer);
  flashTimer = setTimeout(() => { flashText = ""; line(); }, 6000);
  line();
}

// Unsent while anything waits, then a short confirmation. A send that is only 1.5 s old is not called unsent yet.
let failed = false;
let lineTimer = 0;
export function line() {
  if (!app.C) return;
  const el = $("outline");
  const queue = [...outbox.items(), ...updates.unsentAnswers()];
  failed = failed && queue.length > 0;
  const age = Date.now() - Math.min(...queue.map((x) => x.at));
  const waiting = queue.length > 0 && (failed || age > 1500);
  clearTimeout(lineTimer);
  if (queue.length && !waiting) lineTimer = setTimeout(line, 1600 - age);
  const text = waiting ? tr("unsent") : flashText;
  if (el.textContent !== text) el.textContent = text;
  el.hidden = !text;
  el.classList.toggle("ok", !waiting);
}

// A Try again button right after the one that was tapped, where the passenger is looking.
// spot: a place of its own for the message, for buttons in a grid (the picture buttons).
export function offerRetry(btn, again, spot) {
  const again2 = h("button", { class: "btn ghost retry", type: "button", text: tr("retry"), onclick: (e) => again(e.currentTarget) });
  if (spot) { spot.replaceChildren(again2); return; }
  btn.parentNode.querySelector(".retry")?.remove();
  btn.hidden = btn.classList.contains("me-too");      // one tap target for one problem
  btn.after(again2);
}

// Send one report from a button; its job screen opens when the server has it.
// opts.spot: where Try again and errors go. opts.hold: the shortest time (ms) the tapped button shows before the screen changes.
export function send(report, btn, opts = {}) {
  if (nav.sending) return;
  nav.sending = true;
  const t = nav.count;
  const here = () => t === nav.count;
  const { spot, hold = 0 } = opts;
  const box = spot || btn.parentNode;
  const tapped = Date.now();
  setBusy(btn, true);
  box.querySelector(".err")?.remove();
  const item = outbox.submit(report);
  const stop = () => { nav.sending = false; setBusy(btn, false); };
  const open = (res) => show({ name: "job", id: res.job_id, item, people: res.people, fresh: true });
  watch.set(item.client_id, {
    sent: (res) => {
      if (!here()) return false;
      const wait = hold - (Date.now() - tapped);
      if (wait <= 0) { open(res); return true; }
      setTimeout(() => (here() ? open(res) : flash(saved(res.people))), wait);
      return true;
    },
    queued: () => {
      if (!here()) return;
      stop();
      if (!btn.classList.contains("retry")) offerRetry(btn, (b) => send(item, b, spot ? { spot } : {}), spot);
    },
    dropped: () => {
      if (!here()) return false;
      stop();
      btn.classList.remove("picked");
      for (const el of spot?.parentNode?.querySelectorAll(".picked") || []) el.classList.remove("picked");
      box.querySelector(".retry")?.remove();
      box.querySelector(".me-too")?.removeAttribute("hidden");
      const err = h("p", { class: "err", role: "alert", text: tr("failed") });
      if (spot) spot.replaceChildren(err); else (btn.isConnected ? btn : box.lastElementChild).after(err);
      return true;
    },
  });
}

export const watchFor = (id, handlers) => watch.set(id, handlers);
