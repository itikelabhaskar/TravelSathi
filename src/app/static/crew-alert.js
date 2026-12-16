// The four ways the crew phone gets attention: system notification, vibration, a two-tone beep, and (in crew.js) the banner.
// The tone is plain Web Audio oscillators; there is no audio file and no speech.
let ctx = null;
let registration = null;

export const canNotify = () => typeof Notification !== "undefined";
export const permission = () => (canNotify() ? Notification.permission : "denied");

// The worker is the passenger builder's /sw.js; we only register it and use its registration.
export async function registerWorker() {
  if (!("serviceWorker" in navigator)) return null;
  try { registration = await navigator.serviceWorker.register("/sw.js"); } catch { registration = null; }
  return registration;
}

// Must run from a tap. Returns the new permission.
export async function askPermission() {
  unlockAudio();
  if (!canNotify()) return "denied";
  try { return await Notification.requestPermission(); } catch { return Notification.permission; }
}

export async function notify(title, body, tag) {
  if (permission() !== "granted") return false;
  try {
    if (!registration) return false;
    const reg = await navigator.serviceWorker.ready;
    await reg.showNotification(title, { body, tag, renotify: true, icon: "/static/icon.svg", vibrate: [200, 100, 200] });
    return true;
  } catch { return false; }
}

export function buzz() {
  try { if (navigator.vibrate) navigator.vibrate([200, 100, 200]); } catch { /* not allowed */ }
}

// Browsers only start audio after a tap, so the first tap anywhere unlocks it.
export function unlockAudio() {
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    if (!ctx) ctx = new AC();
    if (ctx.state === "suspended") ctx.resume();
  } catch { /* no audio */ }
}

export function beep() {
  if (!ctx || ctx.state !== "running") return;
  const t0 = ctx.currentTime;
  [[660, 0], [880, 0.2]].forEach(([freq, at]) => {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.value = freq;
    gain.gain.setValueAtTime(0.0001, t0 + at);
    gain.gain.exponentialRampToValueAtTime(0.25, t0 + at + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, t0 + at + 0.17);
    osc.connect(gain).connect(ctx.destination);
    osc.start(t0 + at);
    osc.stop(t0 + at + 0.2);
  });
}

export function setupUnlock() {
  for (const ev of ["pointerdown", "keydown", "touchend"]) document.addEventListener(ev, unlockAudio, { passive: true });
}
