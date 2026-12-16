// The demo page only needs the reset button; the phones and board are separate pages.
// A reset also empties what the phones have queued, then reloads them, so no old report comes back.
document.getElementById("reset").addEventListener("click", async (e) => {
  const b = e.currentTarget;
  b.setAttribute("aria-busy", "true");
  const phones = [...document.querySelectorAll("iframe.phone")];
  for (const f of phones) {
    const who = new URL(f.src).searchParams.get("reporter");
    try { if (who) localStorage.removeItem(`ts:${who}:outbox`); } catch { /* private mode */ }
  }
  try { await fetch("/api/demo/reset", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }); } catch { /* ignore */ }
  for (const f of phones) f.contentWindow.location.reload();
  b.removeAttribute("aria-busy");
});
