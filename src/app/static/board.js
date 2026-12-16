// Station nameboard: the coach code, then the problem in one or more languages. One board is one job.
import { h } from "./api.js";

// names: [{lang, text}], the reader's language first. A repeated text is shown once.
export function nameboard({ unit, names, big = false, heading = "h2" }) {
  const seen = new Set();
  const lines = names.filter((n) => n.text && !seen.has(n.text) && seen.add(n.text));
  const [first, ...others] = lines;
  return h("div", { class: `nb${big ? " big" : ""}${unit.length > 3 ? " long" : ""}${others.length ? "" : " one"}` },
    h("div", { class: "nb-in" },
      h("span", { class: "nb-code", text: unit }),
      h("div", { class: "nb-names" },
        h(heading, { class: "issue", lang: first.lang, text: first.text }),
        others.map((n) => h("span", { class: "nb-alt", lang: n.lang, text: n.text })))));
}
