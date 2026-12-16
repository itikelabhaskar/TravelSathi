// Passenger app: report, choose, done, refund questions. All passenger text comes from /api/content.
import { api, h, newId } from "./api.js";
import { mountRule } from "./rule-card.js";
import { createOutbox } from "./outbox.js";

const params = new URLSearchParams(location.search);
const scope = params.get("reporter");           // the demo gives each phone its own scope
const PREFIX = scope ? `ts:${scope}:` : "ts:";
const store = {
  get(k) { try { return localStorage.getItem(PREFIX + k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(PREFIX + k, v); } catch { /* private mode */ } },
};
const reporterId = scope || store.get("reporter") || (() => { const id = newId(); store.set("reporter", id); return id; })();

const $ = (id) => document.getElementById(id);
const screen = $("screen");
const actions = $("actions");
let C = null;
let lang = "en";
let tripId = "";
let unit = "";
const draft = { text: "", rights: "" };
let sending = false;
let nav = 0;                       // bumped on every screen change; late replies compare against it
let ctl = new AbortController();   // aborts an in-flight suggest or rules search on navigation
const watch = new Map();           // client_id -> what to do on this screen when the outbox settles that report
const outbox = createOutbox(store, (type, item, extra) => outboxEvent(type, item, extra));
const views = [];

const tr = (key, vars) => {
  let s = (C.strings[key] && (C.strings[key][lang] || C.strings[key].en)) || "";
  for (const [k, v] of Object.entries(vars || {})) s = s.replace(`{${k}}`, v);
  return s;
};
const say = (dict) => (dict && (dict[lang] || dict.en)) || "";
const trip = () => C.trips[tripId];
const mode = () => trip().mode;
const cardOf = (id) => C.cards.find((c) => c.id === id);
const setBusy = (btn, on) => (on ? btn.setAttribute("aria-busy", "true") : btn.removeAttribute("aria-busy"));

// ---- navigation: each screen is a history entry, so Back moves between screens ----
function show(view, replace = false) {
  if (replace && history.state) { views[history.state.i] = view; } else {
    views.length = (history.state ? history.state.i : -1) + 1;
    views.push(view);
    history.pushState({ i: views.length - 1 }, "", location.href);
  }
  render(view, true);
}
addEventListener("popstate", (e) => render(views[e.state ? e.state.i : 0] || { name: "report" }, true));

function render(view, moveFocus) {
  sending = false;
  nav += 1;
  ctl.abort();
  ctl = new AbortController();
  screen.replaceChildren();
  actions.replaceChildren();
  chrome(view);
  ({ report: rReport, urgent: rUrgent, urgentq: rUrgentQ, choose: rChoose, done: rDone, rights: rRights, trip: rTrip })[view.name](view);
  screen.scrollTop = 0;
  if (moveFocus) screen.focus({ preventScroll: true });
}

function chrome(view) {
  const t = trip();
  $("urgent").textContent = tr("urgent_button");
  const bar = $("tripbar");
  bar.replaceChildren(h("span", { class: "name", text: t.name }),
    h("span", { class: "unit", text: unit }), h("span", { class: "chev", "aria-hidden": "true" }));
  bar.setAttribute("aria-label", `${tr("trip")}: ${t.name}, ${tr(t.mode === "rail" ? "coach" : "place")}: ${unit}`);
  $("tabs").replaceChildren(
    h("button", { class: "tab", type: "button", text: tr("tab_report"), "aria-current": view.name !== "rights" ? "page" : false, onclick: () => view.name === "report" || show({ name: "report" }) }),
    h("button", { class: "tab", type: "button", text: tr("ask_rights"), "aria-current": view.name === "rights" ? "page" : false, onclick: () => view.name === "rights" || show({ name: "rights" }) }));
}

// ---- sending: the outbox owns every report; a screen only watches its own ----
function outboxEvent(type, item, extra) {
  if (type === "change") return updateLine();
  const w = watch.get(item.client_id);
  if (type !== "queued") watch.delete(item.client_id);
  const seen = w ? w[type](extra) : false;
  if (!seen && type === "sent") flash(extra.people > 1 ? tr("sent_joined", { n: extra.people }) : tr("sent_first"));
  if (!seen && type === "dropped") {
    flash(tr("failed"));
    // The message says the text is still here, so put it back unless the box holds something else.
    if (!item.urgent && !draft.text.trim()) {
      draft.text = item.text;
      const box = $("text");
      if (box && !box.value.trim()) box.value = item.text;
    }
  }
  updateLine();
}

// The line above the buttons: unsent while anything waits, then a short confirmation.
let flashText = "";
let flashTimer = 0;
function flash(text) {
  flashText = text;
  clearTimeout(flashTimer);
  flashTimer = setTimeout(() => { flashText = ""; updateLine(); }, 6000);
}
function updateLine() {
  if (!C) return;
  const waiting = outbox.pending() > 0;
  const line = $("outline");
  line.textContent = waiting ? tr("unsent") : flashText;
  line.hidden = !line.textContent;
  line.classList.toggle("ok", !waiting);
}

function run(d, btn) {
  if (sending) return;
  sending = true;
  const t = nav;
  setBusy(btn, true);
  screen.querySelector(".err")?.remove();
  const item = outbox.submit(d);
  const here = () => t === nav;
  watch.set(item.client_id, {
    sent: (res) => here() && (show({ name: "done", res, urgent: false }), true),
    queued: () => {
      if (!here()) return;
      sending = false;
      setBusy(btn, false);
      actions.querySelector(".retry")?.remove();
      actions.prepend(h("button", { class: "btn retry", type: "button", text: tr("retry"), onclick: (e) => run(item, e.currentTarget) }));
    },
    dropped: () => {
      if (!here()) return false;
      sending = false;
      setBusy(btn, false);
      actions.querySelector(".retry")?.remove();
      screen.append(h("div", { class: "note err", role: "alert", text: tr("failed") }));
      return true;
    },
  });
}

// Urgent: the helpline shows first and stays; the report goes out behind it.
function goUrgent(d) {
  const cur = views[history.state ? history.state.i : 0];
  if (cur && cur.name === "urgent") return;
  show({ name: "urgent", d });
}

function rUrgent(view) {
  view.status = h("div", { class: "status", "aria-live": "polite" });
  screen.append(h("h1", { class: "sub", text: tr("urgent_button") }),
    h("p", { class: "urgent-block", role: "alert", text: tr(mode() === "rail" ? "urgent_rail" : "urgent_air") }),
    view.status);
  if (view.res || view.dropped) paintUrgent(view); else if (view.pending) view.status.append(h("p", { class: "loading", text: "…" })); else sendUrgent(view);
}

const current = (view) => views[history.state ? history.state.i : 0] === view;

function paintUrgent(view) {
  if (!current(view)) return;
  const st = view.status;
  if (view.res) {
    const r = view.res;
    const hosts = r.rule_ids.map((id) => h("section", { "aria-label": say(C.rules.find((x) => x.id === id)?.title) }));
    st.replaceChildren(h("p", { class: "note", text: r.people > 1 ? tr("sent_joined", { n: r.people }) : tr("sent_first") }), ...hosts);
    r.rule_ids.forEach((id, i) => mountRules(hosts[i], id));
  } else if (view.dropped) {
    st.replaceChildren(h("div", { class: "note err", role: "alert", text: tr("failed") }));
  } else if (view.failed) {
    st.replaceChildren(h("button", { class: "btn retry", type: "button", text: tr("retry"), onclick: () => sendUrgent(view) }));
  } else {
    st.replaceChildren(h("p", { class: "loading", text: "…" }));
  }
}

function sendUrgent(view) {
  if (view.pending) return;
  view.pending = true; view.failed = false;
  paintUrgent(view);
  const item = outbox.submit(view.d);
  watch.set(item.client_id, {
    sent: (res) => { view.pending = false; view.res = res; paintUrgent(view); return current(view); },
    queued: () => { view.pending = false; view.failed = true; paintUrgent(view); },
    dropped: () => { view.pending = false; view.dropped = true; paintUrgent(view); return current(view); },
  });
}

const intent = (text, card_id, urgent) => ({
  client_id: newId(), trip_id: tripId, unit, text, lang, reporter_id: reporterId, card_id, urgent, at: Date.now() });

// ---- screens ----
function rReport() {
  const box = h("textarea", { class: "field", id: "text", rows: "5", maxlength: "500", placeholder: tr("placeholder"),
    oninput: (e) => { draft.text = e.target.value; } });
  box.value = draft.text;
  const samples = C.cards.filter((c) => c.mode === mode() && C.strings["sample_" + c.id]);
  screen.append(
    h("label", { for: "text" }, h("h1", { text: tr("tell_us") })),
    box,
    h("div", { class: "samples" }, samples.map((c) => h("button", { class: "sample", type: "button",
      onclick: () => { box.value = draft.text = say(C.strings["sample_" + c.id]); box.focus(); } },
      h("span", { class: "tag", text: tr("sample") }), h("span", { class: "lbl", text: say(c.label) })))));
  actions.append(h("button", { class: "btn", type: "button", text: tr("send"), onclick: (e) => suggest(e.currentTarget, box) }));
}

async function suggest(btn, box) {
  if (sending) return;
  if (!draft.text.trim()) { box.focus(); return; }
  sending = true;
  const t = nav;
  setBusy(btn, true);
  screen.querySelector(".err")?.remove();
  try {
    const s = await api("/api/suggest", { trip_id: tripId, unit, text: draft.text }, ctl.signal);
    if (t !== nav) return;
    sending = false;
    show({ name: s.ask_urgent ? "urgentq" : "choose", s });
  } catch (e) {
    if (t !== nav) return;
    sending = false;
    setBusy(btn, false);
    // No answer (offline, slow, down): the passenger picks from the full list; the report still goes out later.
    show({ name: "choose", s: { text: draft.text, sure: true, ask_urgent: false, suggestions: [] }, all: true, offline: e.status !== 503 });
  }
}

function rUrgentQ(view) {
  const urgentCard = view.s.suggestions.map((x) => cardOf(x.card_id)).find((c) => c && c.urgent);
  screen.append(h("h1", { text: tr("urgent_question") }), h("div", { class: "quote", text: view.s.text }));
  actions.append(h("div", { class: "yn" },
    h("button", { class: "btn danger", type: "button", text: tr("yes"),
      onclick: () => goUrgent(intent(draft.text, urgentCard ? urgentCard.id : null, true)) }),
    h("button", { class: "btn ghost", type: "button", text: tr("no"), onclick: () => show({ name: "choose", s: view.s }, true) })));
}

function rChoose(view) {
  const { s } = view;
  screen.append(h("h1", { text: tr("which_one") }));
  if (view.offline) screen.append(h("p", { class: "note", text: tr("offline_pick") }));
  if (!s.sure) screen.append(h("p", { class: "note", text: tr("not_sure") }));
  screen.append(h("div", { class: "quote", text: s.text }));
  const pick = (id) => (e) => run(intent(draft.text, id, false), e.currentTarget);
  if (!view.all) {
    actions.append(
      ...s.suggestions.map((x) => h("button", { class: "btn left", type: "button", text: say(cardOf(x.card_id).label), onclick: pick(x.card_id) })),
      h("button", { class: "btn ghost left", type: "button", text: tr("something_else"), onclick: () => show({ ...view, all: true }, true) }));
    return;
  }
  screen.append(h("div", { class: "more" },
    C.cards.filter((c) => c.mode === mode()).map((c) => h("button", { class: "btn ghost", type: "button", text: say(c.label), onclick: pick(c.id) })),
    h("button", { class: "btn", type: "button", text: tr("send_to_staff"), onclick: pick(null) })));
}

function rDone(view) {
  const { res } = view;
  const people = res.people > 1 ? tr("sent_joined", { n: res.people }) : tr("sent_first");
  screen.append(h("h1", { class: "sub", text: people }));
  if (view.urgent) {
    screen.append(h("p", { class: "urgent-block", role: "alert", text: tr(mode() === "rail" ? "urgent_rail" : "urgent_air") }));
  } else if (!res.rule_ids.length) {
    screen.append(h("p", { class: "note", text: tr("no_rule") }));
  }
  for (const id of res.rule_ids) {
    const host = h("section", { "aria-label": say(C.rules.find((r) => r.id === id)?.title) });
    screen.append(host);
    mountRules(host, id);
  }
  actions.append(h("button", { class: "btn ghost", type: "button", text: tr("back"), onclick: () => { draft.text = ""; show({ name: "report" }); } }));
}

function mountRules(host, id) {
  const rule = C.rules.find((r) => r.id === id);
  if (!rule) return;
  // For the AC rule the passenger has already told us the first two facts.
  const prefill = id === "R-AC" ? { ac_failed_on_my_trip: true, still_on_train: true } : {};
  mountRule(host, { rule, content: C, lang, prefill });
}

function rRights(view) {
  const box = h("textarea", { class: "field", id: "rq", rows: "3", maxlength: "500", placeholder: tr("placeholder"),
    oninput: (e) => { draft.rights = e.target.value; } });
  box.value = draft.rights;
  screen.append(h("label", { for: "rq" }, h("h1", { text: tr("ask_rights") })), box);
  const out = h("div", { class: "results", "aria-live": "polite" });
  screen.append(out);
  const showResults = (r) => {
    if (!r.found || !r.matches.length) { out.append(h("p", { class: "note", text: tr("no_match") })); return; }
    for (const m of r.matches) {
      const rule = C.rules.find((x) => x.id === m.rule_id);
      if (!rule) continue;
      const host = h("section", { "aria-label": say(rule.title) });
      out.append(host);
      mountRule(host, { rule, content: C, lang });
    }
  };
  if (view.results) showResults(view.results);
  actions.append(h("button", { class: "btn", type: "button", text: tr("send"), onclick: async (e) => {
    const btn = e.currentTarget;
    if (sending) return;
    if (!draft.rights.trim()) { box.focus(); return; }
    sending = true; setBusy(btn, true); out.replaceChildren();
    const t = nav;
    try {
      const found = await api("/api/rules/search", { text: draft.rights, mode: mode() }, ctl.signal);
      if (t !== nav) return;
      view.results = found;
      sending = false; setBusy(btn, false);
      out.replaceChildren(); showResults(view.results);
      out.firstElementChild?.scrollIntoView({ block: "start" });
    } catch {
      if (t !== nav) return;
      sending = false; setBusy(btn, false);
      out.append(h("div", { class: "note err", role: "alert", text: tr("failed") }));
    }
  } }));
}

function rTrip(view) {
  const pick = view.pick || tripId;
  screen.append(h("h1", { text: tr("trip") }),
    h("div", { class: "trips" }, Object.values(C.trips).map((t) => h("button", { class: "btn ghost", type: "button", "aria-pressed": String(t.id === pick),
      onclick: () => show({ name: "trip", pick: t.id }, true) },
      h("span", { text: t.name }), h("small", { text: `${t.route}, ${t.date}` })))));
  const t = C.trips[pick];
  screen.append(h("h2", { text: tr(t.mode === "rail" ? "coach" : "place") }),
    h("div", { class: "units" }, t.units.map((u) => h("button", { class: "btn", type: "button", text: u,
      "aria-pressed": String(pick === tripId && u === unit), onclick: () => { setTrip(pick, u); show({ name: "report" }); } }))));
}

function setTrip(id, u) {
  tripId = id; unit = u;
  store.set("trip", id); store.set("unit", u);
}

// ---- start ----
function pickLang() {
  const ok = (l) => l && C.languages[l];
  if (ok(params.get("lang"))) return params.get("lang");
  if (ok(store.get("lang"))) return store.get("lang");
  for (const l of navigator.languages || [navigator.language]) if (ok((l || "").slice(0, 2))) return l.slice(0, 2);
  return "en";
}

function setLang(l) {
  lang = l;
  document.documentElement.lang = l;
  $("lang").value = l;
  store.set("lang", l);
}

async function start() {
  try { C = await api("/api/content"); } catch { screen.textContent = "…"; return; }
  setLang(pickLang());
  const fromUrl = C.trips[params.get("trip")] ? params.get("trip") : null;
  const id = fromUrl || (C.trips[store.get("trip")] ? store.get("trip") : Object.keys(C.trips)[0]);
  const units = C.trips[id].units;
  const wanted = params.get("unit") || (id === store.get("trip") ? store.get("unit") : null);
  setTrip(id, units.includes(wanted) ? wanted : units[0]);

  $("lang").addEventListener("change", (e) => { setLang(e.target.value); render(views[history.state.i], false); updateLine(); });
  $("urgent").addEventListener("click", () => goUrgent(intent(draft.text.trim() || tr("urgent_button"), null, true)));
  $("tripbar").addEventListener("click", () => show({ name: "trip" }));

  const first = { name: "report" };
  views.push(first);
  history.replaceState({ i: 0 }, "", location.href);
  render(first, false);
  if (navigator.serviceWorker) navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {});
  outbox.start();
  updateLine();
}
start();
