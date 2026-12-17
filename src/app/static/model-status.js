// The sample journey is always simulated. Which matcher handled the text is a separate question.
import { api } from "./api.js";

export async function showModelStatus(label, context) {
  if (document.documentElement.hasAttribute("data-replay")) {
    label.textContent = context + (window.TSPages?.live?.active ? " · " + window.TSPages.live.name : " · Sample answers");
    return;
  }
  try {
    const health = await api("/api/health", undefined, undefined, 3000);
    if (health.status === "ok") {
      label.textContent = context + (health.backend === "api" ? " · Param 2 online" : " · Param 2 on this server");
      return;
    }
  } catch { /* the passenger can still use the issue picker */ }
  label.textContent = context + " · Matching is off";
}
