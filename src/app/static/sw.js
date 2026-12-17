// Offline shell. Network first with a short timeout, then the cache, so a good connection never shows a stale page.
// Only the passenger shell and /api/content are cached; every other API call, /staff and /demo go straight to the network.
const VERSION = "ts-passenger-v20";
const WAIT_MS = 1500;
const SHELL = ["/", "/manifest.webmanifest", "/api/content", "/static/icon.svg",
  "/static/base.css", "/static/passenger.css", "/static/menu.css", "/static/menu.js", "/static/roster.js", "/static/model-status.js",
  "/static/passenger.js", "/static/api.js", "/static/privacy.js", "/static/core.js", "/static/icons.js", "/static/nav.js", "/static/sending.js", "/static/outbox.js",
  "/static/updates.js", "/static/steps.js", "/static/tips.js", "/static/home.js", "/static/tour.js", "/static/welcome-text.js", "/static/coach.js", "/static/choose.js",
  "/static/urgent.js", "/static/job.js", "/static/share.js", "/static/more.js", "/static/rule-card.js", "/static/tte.js", "/static/written.js",
  "/static/fonts/dm-sans.woff2", "/static/fonts/anek-deva.woff2", "/static/fonts/anek-telu.woff2"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(VERSION).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys()
    .then((names) => Promise.all(names.filter((n) => n.startsWith("ts-") && n !== VERSION).map((n) => caches.delete(n))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;
  const key = req.mode === "navigate" && url.pathname === "/" ? "/" : url.pathname;
  if (!SHELL.includes(key)) return;
  event.respondWith(networkFirst(req, key));
});

async function networkFirst(req, key) {
  const cache = await caches.open(VERSION);
  // no-cache: the browser's own HTTP cache must not answer in place of the server (a 304 still saves the body)
  const net = fetch(req.mode === "navigate" ? req.url : req, { cache: "no-cache" });
  const slow = new Promise((_, reject) => setTimeout(() => reject(new Error("slow")), WAIT_MS));
  try {
    const res = await Promise.race([net, slow]);
    if (res.ok) cache.put(key, res.clone());
    else { const old = await cache.match(key); if (old) return old; }
    return res;
  } catch {
    const old = await cache.match(key);
    if (old) {
      net.then((res) => res.ok && cache.put(key, res), () => {});   // refresh in the background when it does arrive
      return old;
    }
    return net;
  }
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
    const hit = list.find((c) => new URL(c.url).pathname.startsWith("/rail/crew"));
    if (hit) return hit.focus();
    return clients.openWindow("/rail/crew");
  }));
});
