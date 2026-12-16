// Outbox: a report is written to localStorage first and leaves it only when the server answers with success.
// The queue is always read from storage, so two tabs of one reporter share it; a repeated client_id makes a double send harmless.
import { api } from "./api.js";

const EVERY = 15000;
const same = (a, b) => a.text === b.text && a.card_id === b.card_id && a.trip_id === b.trip_id && a.unit === b.unit && a.urgent === b.urgent;
// A 4xx cannot succeed on retry, except "too many" and "timed out".
const final = (e) => e.status >= 400 && e.status < 500 && e.status !== 408 && e.status !== 429;

// store: {get, set} on string values. on(type, item, extra): "change", "sent" (extra = result), "queued", "dropped" (extra = error).
export function createOutbox(store, on) {
  const busy = new Set();
  let running = false;
  let mem = [];                                   // used only when storage is unavailable

  const load = () => {
    try { const q = JSON.parse(store.get("outbox")); if (Array.isArray(q)) return q; } catch { /* empty or damaged */ }
    return mem;
  };
  const save = (q) => { mem = q; store.set("outbox", JSON.stringify(q)); on("change"); };
  const remove = (id) => save(load().filter((x) => x.client_id !== id));

  // Queue the item, or reuse the identical one already waiting, then try it at once. Returns the item in the queue.
  function submit(item) {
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
      const res = await api("/api/reports", body);
      remove(item.client_id);
      on("sent", item, res);
      return "sent";
    } catch (e) {
      if (final(e)) { remove(item.client_id); on("dropped", item, e); return "dropped"; }
      on("queued", item, e);
      return "queued";
    } finally {
      busy.delete(item.client_id);
    }
  }

  // One item at a time, oldest first but urgent before normal; a network failure stops the pass.
  async function flush() {
    if (running) return;
    running = true;
    try {
      const q = load();
      for (const item of [...q.filter((x) => x.urgent), ...q.filter((x) => !x.urgent)]) {
        if ((await attempt(item)) === "queued") break;
      }
    } finally {
      running = false;
    }
  }

  function start() {
    addEventListener("online", flush);
    addEventListener("storage", () => on("change"));
    document.addEventListener("visibilitychange", () => { if (!document.hidden) flush(); });
    setInterval(() => { if (!document.hidden && load().length) flush(); }, EVERY);
    flush();
  }

  return { submit, flush, start, pending: () => load().length };
}
