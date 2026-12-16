// Open problems in this coach, from /api/coach. The last list is kept for a page that opens without a network.
import { api } from "./api.js";
import { app, store } from "./core.js";

const KEEP_MS = 90 * 60 * 1000;                  // the server's own window for an open problem
let known = null;                                // {trip, unit, jobs, at}
let seq = 0;

const fits = (k) => k && k.trip === app.tripId && k.unit === app.unit;

// null: not known (no network and nothing kept); []: nothing open here
export const jobs = () => (fits(known) ? known.jobs : null);

export async function load() {
  const mine = ++seq;
  const [trip, unit] = [app.tripId, app.unit];
  try {
    const data = await api(`/api/coach?trip_id=${encodeURIComponent(trip)}&unit=${encodeURIComponent(unit)}`);
    if (mine !== seq) return;
    known = { trip, unit, jobs: data.jobs, at: Date.now() };
    store.set("coach", JSON.stringify(known));
  } catch {
    const kept = store.json("coach", null);
    if (mine === seq && !fits(known) && fits(kept) && Date.now() - kept.at < KEEP_MS) known = kept;
  }
}
