// The two quieter screens: ask about refunds, and change the trip or coach.
import { api, h } from "./api.js";
import { app, day, isRail, place, replay, say, setBusy, store, tr, trip } from "./core.js";
import { changedTrip, nav, show } from "./nav.js";
import { mountRule } from "./rule-card.js";

export function rights(screen, view) {
  const box = h("textarea", { class: "field", id: "rq", rows: "3", maxlength: "500", placeholder: tr("placeholder"),
    oninput: (e) => { app.draft.rights = e.target.value; } });
  box.value = app.draft.rights;
  const out = h("div", { class: "results", "aria-live": "polite" });
  const choices = app.C.rules.filter((r) => r.id.startsWith(isRail() ? "R-" : "A-"));
  const browse = h("section", { class: "topics" }, h("h2", { text: tr("rights_explore") }),
    choices.map(rule => h("button", { class: "topic", type: "button", text: say(rule.title), onclick: () => {
      view.results = { found: true, matches: [{ rule_id: rule.id }] };
      out.replaceChildren();
      results(out, view.results);
      out.firstElementChild?.scrollIntoView({ block: "start" });
    }})));
  const go = h("button", { class: "btn", type: "button", text: tr("rights_search"), onclick: (e) => search(e.currentTarget, box, out, view) });
  const mode = isRail() ? "rail" : "air";
  const examples = h("div", { class: "asks" }, h("p", { class: "label", text: tr("ask_examples") }),
    [1, 2, 3, 4].filter((n) => app.C.strings[`ask_${mode}_${n}`]).map((n) => h("button", { class: "ask", type: "button", text: tr(`ask_${mode}_${n}`), onclick: (e) => {
      app.draft.rights = box.value = e.currentTarget.textContent;
      search(go, box, out, view);
    } })));
  screen.append(h("h1", {}, h("label", { for: "rq", text: tr("ask_rights") })),
    h("p", { class: "hint", "data-source-hint": "1",
      "data-replay": tr("replay_note"), "data-live": tr("private_hint"),
      text: tr(replay && !window.TSPages?.live?.active ? "replay_note" : "private_hint") }), box,
    h("div", { id: "actions" }, go), examples, out, browse);
  if (view.results) results(out, view.results);
  const toggle = h("button", { class: "btn quiet browse-more", type: "button", text: tr("back_topics"),
    onclick: () => { browse.hidden = false; toggle.hidden = true; browse.scrollIntoView({ block: "start" }); } });
  browse.before(toggle);
  function syncBrowse() {
    const matched = !!out.querySelector(".rule, .official, .topics");
    examples.hidden = matched;
    browse.hidden = matched;
    toggle.hidden = !matched;
  }
  syncBrowse();
  new MutationObserver(syncBrowse).observe(out, { childList: true });
}

function results(out, r) {
  if (!r.found) { out.append(h("p", { class: "note", text: tr(replay ? "manual_note" : "no_match") })); return; }
  // Similar language can describe different events (e.g. cancelling versus a late train).
  // Ask before opening a calculator. The second path only displays the cited summary.
  const alternative = r.passages?.find(p => p.alternative);
  if (alternative && r.matches.length) {
    const rule = app.C.rules.find(x => x.id === r.matches[0].rule_id);
    const note = app.C.passages.find(x => x.id === alternative.id);
    // When the clause clearly wins, show it immediately. Keep the secondary
    // calculator reachable without presenting it as part of the same rule.
    if (alternative.score - r.matches[0].score > 0.02) {
      official(out, r.passages);
      const other = h("div", { class: "results" });
      const details = h("details", { class: "alt-rule" }, h("summary", { text: tr("other_rules") }), other);
      details.addEventListener("toggle", () => {
        if (details.open && !other.childElementCount) results(other, { ...r, passages: [] });
      });
      out.append(details);
      return;
    }
    const answer = h("div", { class: "results", "aria-live": "polite" });
    const choices = h("div", { class: "topics" }, h("h2", { text: tr("which_event") }));
    const candidates = alternative.score > r.matches[0].score ? [note, rule] : [rule, note];
    for (const option of candidates) {
      choices.append(h("button", { class: "topic", type: "button", "aria-pressed": "false",
        text: say(option.title), onclick: e => {
          for (const b of choices.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b === e.currentTarget));
          answer.replaceChildren();
          if (option === rule) results(answer, { ...r, passages: [] });
          else official(answer, r.passages);
          answer.scrollIntoView({ block: "nearest" });
        } }));
    }
    out.append(choices, answer);
    return;
  }
  for (const [index, m] of r.matches.entries()) {
    const rule = app.C.rules.find((x) => x.id === m.rule_id);
    if (!rule) continue;
    const host = h("section");
    if (index === 0) out.append(host);
    else {
      if (index === 1) out.append(h("h2", { class: "label", text: tr("other_rules") }));
      out.append(h("details", { class: "alt-rule" }, h("summary", { text: say(rule.title) }), host));
    }
    mountRule(host, { rule, content: app.C, lang: app.lang });
  }
  if (r.matches.length && r.passages?.length) {
    const sources = h("details", { class: "alt-rule" }, h("summary", { text: tr("official_text") }));
    official(sources, r.passages, false);
    out.append(sources);
  } else official(out, r.passages || []);
}

// Authored summaries with a direct link to the relevant source page.
export function official(out, found, searched = true) {
  const passages = found.map((f) => app.C.passages.find((p) => p.id === f.id)).filter(Boolean);
  if (!passages.length) return;
  out.append(h("section", { class: "official" }, out.tagName !== "DETAILS" && h("h2", { text: tr("official_text") }), searched && h("p", { class: "hint", text: tr("official_note") }),
    passages.map((p, index) => h(index ? "details" : "article", {},
      h(index ? "summary" : "h3", { text: say(p.title) }), h("p", { class: "summary-text", lang: "en", text: p.text }),
      p.update_url && h("a", { href: p.update_url, target: "_blank", rel: "noopener", text: tr("rail_update") }),
      h("p", {}, h("cite", { lang: "en", text: `${p.document}, ${p.clause}` }), " ",
        h("a", { href: p.source, target: "_blank", rel: "noopener", text: tr("read_page", { n: p.page }) }))))));
}

async function search(btn, box, out, view) {
  if (nav.sending) return;
  if (!app.draft.rights.trim()) { box.focus(); return; }
  nav.sending = true;
  setBusy(btn, true);
  out.replaceChildren();
  const t = nav.count;
  try {
    const found = await api("/api/rules/search", { text: app.draft.rights, mode: trip().mode }, nav.signal);
    if (t !== nav.count) return;
    view.results = found;
    results(out, found);
    out.closest("main").scrollTop = 0;
  } catch {
    if (t !== nav.count) return;
    out.append(h("p", { class: "err", role: "alert", text: tr("failed") }));
  }
  nav.sending = false;
  setBusy(btn, false);
}

export function setTrip(id, unit) {
  if (id !== app.tripId || unit !== app.unit) {
    app.draft.text = "";
    app.draft.rights = "";
  }
  app.tripId = id;
  app.unit = unit;
  store.set("trip", id);
  store.set("unit", unit);
}

export function pickTrip(screen, view) {
  const pick = view.pick || app.tripId;
  const t = trip(pick);
  screen.append(h("h1", { text: tr("trip") }),
    h("div", { class: "trips" }, Object.values(app.C.trips).map((x) => h("button", { class: "btn ghost left", type: "button", "aria-pressed": String(x.id === pick),
      onclick: () => show({ name: "trip", pick: x.id }, true) },
      h("span", { text: x.name }), h("small", { text: `${x.route.replace(" to ", " → ")}, ${day(x.date)}` })))),
    h("h2", { text: tr(t.mode === "rail" ? "coach" : "place") }),
    h("div", { class: t.mode === "rail" ? "units" : "units places" }, t.units.map((u) => h("button", { class: "btn ghost", type: "button", text: place(u),
      "aria-pressed": String(pick === app.tripId && u === app.unit), onclick: () => {
        if (pick === app.tripId && u === app.unit) return show({ name: "home" }, true);
        setTrip(pick, u);
        changedTrip();
      } }))));
}
