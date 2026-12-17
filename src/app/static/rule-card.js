// One refund rule: asks the missing facts one at a time, then shows the next step.
import { tteButton } from "./tte.js";
import { api, h } from "./api.js";

export function mountRule(host, { rule, content, lang, prefill = {} }) {
  const tr = (key, vars) => text(content.strings[key], lang, vars);
  let facts = { ...prefill };
  let answered = [];
  let running = false;

  function text(dict, code, vars) {
    let s = (dict && (dict[code] || dict.en)) || "";
    for (const [k, v] of Object.entries(vars || {})) s = s.replace(`{${k}}`, v);
    return s;
  }

  const optionText = (spec, opt) => {
    const label = spec.option_labels && spec.option_labels[opt];
    if (label) return text(label, lang);
    return opt === "other" ? tr("something_else") : opt;
  };

  const valueText = (spec, v) =>
    spec.type === "bool" ? tr(v ? "yes" : "no") : spec.type === "choice" ? optionText(spec, v) : String(v);

  async function run(busyBtn) {
    if (running) return;
    running = true;
    if (busyBtn) { busyBtn.setAttribute("aria-busy", "true"); busyBtn.disabled = true; }
    try {
      draw(await api("/api/rules/check", { rule_id: rule.id, facts }));
    } catch {
      placeholder.remove();
      host.removeAttribute("aria-busy");
      running = false;
      if (busyBtn) { busyBtn.removeAttribute("aria-busy"); busyBtn.disabled = false; }
      host.querySelectorAll(".err,.retry-rule").forEach(el => el.remove());
      host.append(h("p", { class: "err", role: "alert", text: tr("failed") }),
        h("button", { class: "btn ghost retry-rule", type: "button", text: tr("retry"), onclick: (e) => run(e.currentTarget) }));
      return;
    }
    running = false;
  }

  function answer(name, value, btn) {
    facts[name] = value;
    answered = answered.filter((n) => n !== name).concat(name);
    run(btn);
  }

  function control(name, spec) {
    if (spec.type === "bool") {
      return h("div", { class: "opts" },
        h("button", { class: "btn", type: "button", text: tr("yes"), onclick: (e) => answer(name, true, e.currentTarget) }),
        h("button", { class: "btn ghost", type: "button", text: tr("no"), onclick: (e) => answer(name, false, e.currentTarget) }));
    }
    if (spec.type === "choice") {
      const short = spec.options.filter((o) => optionText(spec, o).length <= 4).length > 2;   // class codes: three in a row
      return h("div", { class: short ? "opts codes" : "opts one" }, spec.options.map((o) =>
        h("button", { class: `btn ghost${short && optionText(spec, o).length <= 4 ? " code" : " left"}`, type: "button", text: optionText(spec, o),
          onclick: (e) => answer(name, o, e.currentTarget) })));
    }
    return numberForm([name], [spec], false);
  }

  function numberForm(names, specs, optional) {
    const inputs = names.map((n, i) => h("input", {
      class: "field", type: "number", inputmode: "decimal", min: "0", step: "any", id: `f-${rule.id}-${n}`,
      "aria-label": text(specs[i].q, lang), value: facts[n] != null ? String(facts[n]) : false,
    }));
    const form = h("form", { class: "opts one", novalidate: true },
      ...names.flatMap((n, i) => [optional ? h("label", { for: inputs[i].id, class: "src", text: text(specs[i].q, lang) }) : null, inputs[i]]),
      h("button", { class: "btn", type: "submit", text: tr("check") }));
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const btn = form.querySelector("button");
      names.forEach((n, i) => {
        const raw = inputs[i].value.trim();
        if (raw !== "" && Number.isFinite(Number(raw))) { facts[n] = Number(raw); if (!answered.includes(n)) answered.push(n); }
        else if (optional) delete facts[n];
      });
      if (!optional && !names.every((n) => n in facts)) { inputs[0].focus(); return; }
      run(btn);
    });
    return form;
  }

  function draw(res) {
    const kids = [h("h2", { text: text(rule.title, lang) })];
    const source = h("a", { class: "src", href: rule.source, target: "_blank", rel: "noopener noreferrer",
      text: `${tr("official_rule")}: ${rule.clause}` });
    const shown = answered.filter((n) => content.facts[n] && !content.facts[n].optional);
    const log = shown.length ? h("details", { class: "answers" },
      h("summary", { text: tr("answer_log") + " (" + shown.length + ")" }), h("ul", {}, shown.map((n) =>
      h("li", {}, text(content.facts[n].q, lang) + " ", h("b", { text: valueText(content.facts[n], facts[n]) }))))) : null;

    let focus = null;
    let next = null;
    if (res.state === "ask" && res.missing.length) {
      const name = res.missing[0];
      const spec = content.facts[name];
      focus = h("p", { class: "q", tabindex: "-1", text: text(spec.q, lang) });
      kids.push(focus, control(name, spec), log, source);
    } else {
      kids.push(h("p", { class: "state", text: tr("state_" + res.state) }));
      if (res.steps.length) {
        next = h("section", { class: "next" },
          h("h3", { text: tr("your_next_step") }),
          h("ul", {}, res.steps.map((s) => h("li", { text: text(res.steps_text[s], lang) }))));
        kids.push(next);
        if (res.steps.includes("get_certificate") && !host.closest(".jobview")) next.append(tteButton());
      }
      if (res.amount != null) kids.push(h("p", { class: "amount", text: `${tr("possible_amount")}: ₹${res.amount}` }));
      if (res.limit != null) kids.push(h("p", { class: "amount", text: `${tr("limit")}: ${res.limit}` }));

      const optional = rule.facts.filter((n) => content.facts[n]?.optional);
      if (res.state === "supported" && optional.length) {
        kids.push(h("details", { class: "fares" },
          h("summary", { text: tr(res.amount == null ? "fares" : "edit_fares") }),
          numberForm(optional, optional.map((n) => content.facts[n]), true)));
      }
      kids.push(log, source);
      if (answered.length) {
        kids.push(h("button", { class: "btn quiet", type: "button", text: tr("change_answers"), onclick: () => {
          facts = { ...prefill }; answered = []; run(); } }));
      }
    }
    host.removeAttribute("aria-busy");
    host.replaceChildren(...kids.filter((k) => k != null));   // a null child would print the word "null"
    if (focus && host.dataset.started) {
      focus.focus({ preventScroll: true });
      focus.scrollIntoView({ block: "nearest" });
    }
    if (next && host.dataset.started) next.scrollIntoView({ block: "center" });
    host.dataset.started = "1";
  }

  host.classList.add("rule");
  // Keep the record below the first question while the rules endpoint responds.
  const placeholder = h("div", { class: "question-loading", "aria-hidden": "true" });
  host.replaceChildren(h("h2", { text: text(rule.title, lang) }), placeholder);
  host.setAttribute("aria-busy", "true");
  run();
}
