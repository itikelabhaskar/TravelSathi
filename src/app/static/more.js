// The two quieter screens: ask about refunds, and change the trip or coach.
import { api, h } from "./api.js";
import { app, day, isRail, replay, say, setBusy, store, tr, trip } from "./core.js";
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
      out.scrollIntoView({ block: "start" });
    }})));
  screen.append(h("h1", {}, h("label", { for: "rq", text: tr("ask_rights") })),
    h("p", { class: "hint", text: tr(replay ? "replay_note" : "private_hint") }), box,
    h("div", { id: "actions" }, h("button", { class: "btn", type: "button", text: tr("rights_search"), onclick: (e) => search(e.currentTarget, box, out, view) })), out, browse);
  if (view.results) results(out, view.results);
}

function results(out, r) {
  if (!r.found || !r.matches.length) { out.append(h("p", { class: "note", text: tr(replay ? "manual_note" : "no_match") })); return; }
  for (const m of r.matches) {
    const rule = app.C.rules.find((x) => x.id === m.rule_id);
    if (!rule) continue;
    const host = h("section");
    out.append(host);
    mountRule(host, { rule, content: app.C, lang: app.lang });
  }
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
    out.firstElementChild?.scrollIntoView({ block: "start" });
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
      h("span", { text: x.name }), h("small", { text: `${x.route}, ${day(x.date)}` })))),
    h("h2", { text: tr(t.mode === "rail" ? "coach" : "place") }),
    h("div", { class: t.mode === "rail" ? "units" : "units places" }, t.units.map((u) => h("button", { class: "btn ghost", type: "button", text: u,
      "aria-pressed": String(pick === app.tripId && u === app.unit), onclick: () => {
        if (pick === app.tripId && u === app.unit) return show({ name: "home" }, true);
        setTrip(pick, u);
        changedTrip();
      } }))));
}
