// The demo page only needs the reset button; the phones and board are separate pages.
document.getElementById("reset").addEventListener("click", async (e) => {
  const b = e.currentTarget;
  b.setAttribute("aria-busy", "true");
  try { await fetch("/api/demo/reset", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }); } catch { /* ignore */ }
  b.removeAttribute("aria-busy");
});
