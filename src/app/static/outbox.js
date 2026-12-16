// Outbox: a report is written to localStorage first and leaves it only when the server answers with success.
// The queue is always read from storage, so two tabs of one reporter share it; a repeated client_id makes a double send harmless.
import { api } from "./api.js";
import { cleanText } from "./privacy.js";

const EVERY = 15000;
const same = (a, b) => a.text === b.text && a.card_id === b.card_id && a.trip_id === b.trip_id && a.unit === b.unit && a.urgent === b.urgent;
// A 4xx cannot succeed on retry, except "too many" and "timed out".
const final = (e) => e.status >= 400 && e.status < 500 && e.status !== 408 && e.status !== 429;

// store: {get, set} on string values. on(type, item, extra): "change", "sent" (extra = result), "queued", "dropped" (extra = error).
export function createOutbox(store, on) {
  const busy = new Set();
  let running = false;
  let mem = [];                                   // this page's own view of the queue: the truth when storage is full or missing
  let unsaved = new Set();                        // ids in mem that the last write could not store
  const gone = new Set();                         // ids this page has seen confirmed or dropped: they must not come back

  // What is stored (another tab may have added or removed items) plus what this page could not store.
  const load = () => {
    let stored = [];
    try { const q = JSON.parse(store.get("outbox")); if (Array.isArray(q)) stored = q; } catch { /* empty or damaged */ }
    const q = stored.filter((x) => !gone.has(x.client_id));
    for (const x of mem) if (unsaved.has(x.client_id) && !gone.has(x.client_id) && !q.some((y) => y.client_id === x.client_id)) q.push(x);
    return q;
  };
  const save = (q) => {
    const json = JSON.stringify(q);
    store.set("outbox", json);
    const ok = store.get("outbox") === json;
    mem = q;
    unsaved = ok ? new Set() : new Set(q.map((x) => x.client_id));
    on("change");
  };
  const remove = (id) => { gone.add(id); unsaved.delete(id); save(load().filter((x) => x.client_id !== id)); };

  // Queue the item, or reuse the identical one already waiting, then try it at once. Returns the item in the queue.
  function submit(item) {
    item = { ...item, text: cleanText(item.text) };
    const q = load();
    let hit = q.find((x) => same(x, item));
    if (!hit) { hit = item; save([...q, item]); }
    attempt(hit);
    return hit;
  }

  async function attempt(item) {
    if (busy.has(item.client_id)) return "busy";
    busy.add(item.client_id);
    try {
      const { at, ...body } = item;
      body.age_s = Math.min(86400, Math.max(0, Math.round((Date.now() - at) / 1000)));   // when it was written, not when it got through
      const res = await api("/api/reports", body);
      remove(item.client_id);
      on("sent", item, res);
      return "sent";
    } catch (e) {
      if (final(e)) { remove(item.client_id); on("dropped", item, e); return "dropped"; }
      on("queued", item, e);
      return e.status ? "queued" : "offline";      // no HTTP status: the network is down, so stop this pass
    } finally {
      busy.delete(item.client_id);
    }
  }

  // One item at a time, oldest first but urgent before normal; only a missing network stops the pass.
  async function flush() {
    if (running) return;
    running = true;
    try {
      const q = load();
      for (const item of [...q.filter((x) => x.urgent), ...q.filter((x) => !x.urgent)]) {
        if ((await attempt(item)) === "offline") break;   // a 5xx, 408 or 429 only skips that item
      }
    } finally {
      running = false;
    }
  }

  function start() {
    // Scrub any pending items written by a previous version before retrying.
    const pending = load();
    const scrubbed = pending.map(item => ({ ...item, text: cleanText(item.text) }));
    if (scrubbed.some((item, i) => item.text !== pending[i].text)) save(scrubbed);
    addEventListener("online", flush);
    addEventListener("storage", () => on("change"));
    document.addEventListener("visibilitychange", () => { if (!document.hidden) flush(); });
    setInterval(() => { if (!document.hidden && load().length) flush(); }, EVERY);
    flush();
  }

  return { submit, flush, start, pending: () => load().length, items: load };
}
