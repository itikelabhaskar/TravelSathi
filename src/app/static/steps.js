// The four-step strip of one job: Sent, Staff coming, Fixed?, Done. Each step has an icon, a colour and a word,
// and explains itself in a tooltip. The strip also carries the old signal's class and colour (data-lit), which the demo story reads.
import { h } from "./api.js";
import { tr } from "./core.js";
import { icon } from "./icons.js";

const STEPS = [["sent", "send"], ["coming", "person"], ["fixed", "up"], ["done", "check"]];
const AT = { open: 0, accepted: 1, fixed: 2, closed: 3 };
const LIT = { open: "red", accepted: "yellow", fixed: "yellow", closed: "green" };

const put = (el, s) => { if (el.textContent !== s) el.textContent = s; };

export function steps(small = false) {
  const items = STEPS.map(([key, ic]) => h("li", { class: "step", tabindex: "0", "data-key": key },
    h("span", { class: "sd" }, icon(ic)), h("b", {})));
  const el = h("ol", { class: small ? "steps signal small" : "steps signal" }, items);
  let was = null;
  return { el, set(job) {
    const at = job ? AT[job.status] ?? 0 : -1;
    const back = !!job && job.status === "open" && !!job.reopened;     // passengers said "still broken"
    el.dataset.lit = job ? (back ? "red" : LIT[job.status] || "none") : "none";
    el.dataset.state = job ? job.status : "";
    el.toggleAttribute("data-reopened", back);
    items.forEach((li, i) => {
      const [key] = STEPS[i];
      li.classList.toggle("done", i <= at);
      li.classList.toggle("now", i === at);
      if (i === at) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
      const word = back && i === 0 ? tr("still_broken") : tr(`step_${key}`);
      put(li.lastChild, word);
      li.dataset.tip = back && i === 0 ? tr("st_reopened") : tr(`tip_${key}`);
    });
    if (was !== null && was !== at && at >= 0) {               // the state moved on: the new step pops once
      const li = items[at];
      li.classList.remove("pop");
      void li.offsetWidth;
      li.classList.add("pop");
    }
    was = at;
  } };
}

// A short status for lists: icon and the state words, coloured by state. The words always stand beside the colour.
const STAT_ICON = { open: "send", accepted: "person", fixed: "up", closed: "check" };
export function statusIcon(job) {
  return job.status === "open" && job.reopened ? "x" : STAT_ICON[job.status] || "send";
}
