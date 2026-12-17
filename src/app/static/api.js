import { cleanText } from "./privacy.js";

// Shared helpers: fetch wrapper, DOM builder, ids.
// Keep each guided frame in the same queue even when desk filters update the URL.
const story = document.body.hasAttribute("data-story") || new URLSearchParams(location.search).has("story");

// Every request times out so the UI can offer recovery on an unreliable connection.
export async function api(path, body, signal, ms = 10000) {
  if (window.TSPages?.live?.active && ["/api/suggest", "/api/jobs/search", "/api/rules/search"].includes(path)) ms = 45000;
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), ms);
  if (signal) {
    if (signal.aborted) ctl.abort();
    else signal.addEventListener("abort", () => ctl.abort(), { once: true });
  }
  if (typeof body?.text === "string") body = { ...body, text: cleanText(body.text) };
  const init = body === undefined ? { signal: ctl.signal } : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: ctl.signal,
  };
  if (story) {
    init.headers = { ...init.headers, "X-TravelSathi-Demo": "1" };
  }
  try {
    const res = await fetch(path, init);
    let data = null;
    try { data = await res.json(); } catch { /* empty body */ }
    if (!res.ok) {
      const err = new Error((data && data.detail) || "HTTP " + res.status);
      err.status = res.status;
      throw err;
    }
    return data;
  } finally {
    clearTimeout(timer);
  }
}

// A random id. randomUUID is missing on plain http, so fall back to getRandomValues.
export function newId() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 15) | 64;
  b[8] = (b[8] & 63) | 128;
  const x = Array.from(b, (n) => n.toString(16).padStart(2, "0")).join("");
  return `${x.slice(0, 8)}-${x.slice(8, 12)}-${x.slice(12, 16)}-${x.slice(16, 20)}-${x.slice(20)}`;
}

// h("div", {class: "a", onclick: fn, text: "x"}, child, "text"): text always goes in as a text node.
export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue;
    if (k === "text") el.textContent = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid);
  return el;
}

export function clear(el) { el.replaceChildren(); return el; }
