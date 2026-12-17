// One menu on every page: move between the views, change the saved settings, see how Param 2 is running.
// Not shown inside the demo's frames. Settings use the same storage keys as each page's own controls.
import { officersFor } from "./roster.js";
import { api, h } from "./api.js";
import { showModelStatus } from "./model-status.js";

const TEXT = {
  menu: ["Menu", "मेन्यू", "மெனு", "మెనూ", "मेनू"],
  close: ["Close", "बंद करें", "மூடு", "మూసివేయి", "बंद करा"],
  go: ["Go to", "यहाँ जाएँ", "எங்கே போக வேண்டும்?", "వెళ్ళండి", "इथे जा"],
  home: ["Home", "होम", "முகப்பு", "హోమ్", "मुख्यपान"],
  about: ["What is this?", "यह क्या है?", "இது என்ன?", "ఇది ఏమిటి?", "हे काय आहे?"],
  passenger: ["Passenger app", "यात्री ऐप", "பயணி ஆப்", "ప్రయాణికుల యాప్", "प्रवासी ॲप"],
  passenger_sub: ["Report a problem, check refunds", "समस्या बताएँ, रिफ़ंड देखें", "பிரச்சினையைச் சொல்லுங்கள், ரீஃபண்ட் பாருங்கள்", "సమస్య చెప్పండి, రీఫండ్ చూడండి", "समस्या कळवा, परतावा पाहा"],
  crew: ["Crew phone", "कर्मचारी फ़ोन", "ஸ்டாஃப் போன்", "సిబ్బంది ఫోన్", "कर्मचारी फोन"],
  crew_sub: ["Accept and resolve reports", "शिकायतें लें और समस्या सुलझाएँ", "புகார்களை ஏற்று பிரச்சினைகளைச் சரி செய்யுங்கள்", "ఫిర్యాదులు స్వీకరించి సమస్యలు పరిష్కరించండి", "तक्रारी स्वीकारा आणि समस्या सोडवा"],
  desk: ["Operations desk", "संचालन डेस्क", "கண்ட்ரோல் டெஸ்க்", "ఆపరేషన్స్ డెస్క్", "संचालन डेस्क"],
  desk_sub: ["Review reports and assign staff", "शिकायतें देखें और काम सौंपें", "புகார்களைப் பார்த்து வேலை ஒதுக்குங்கள்", "ఫిర్యాదులు చూసి పనులు అప్పగించండి", "तक्रारी पाहा आणि काम वाटून द्या"],
  demo: ["Guided demo", "डेमो देखें", "டெமோ பாருங்கள்", "గైడెడ్ డెమో", "मार्गदर्शित डेमो"],
  demo_sub: ["Watch the whole story", "पूरी कहानी देखें", "முழு டெமோவையும் பாருங்கள்", "మొత్తం కథ చూడండి", "संपूर्ण गोष्ट पाहा"],
  settings: ["Settings", "सेटिंग", "செட்டிங்ஸ்", "సెట్టింగ్‌లు", "सेटिंग्ज"],
  language: ["Language", "भाषा", "மொழி", "భాష", "भाषा"],
  journey: ["Journey", "यात्रा", "பயணம்", "ప్రయాణం", "प्रवास"],
  unit: ["Coach or place", "कोच या जगह", "கோச் அல்லது இடம்", "కోచ్ లేదా స్థలం", "डबा किंवा ठिकाण"],
  crew_user: ["Crew phone user", "कर्मचारी फ़ोन पर कौन", "ஸ்டாஃப் போனில் யார்", "సిబ్బంది ఫోన్‌లో ఎవరు", "कर्मचारी फोनवर कोण"],
  officer: ["Desk officer", "डेस्क अधिकारी", "டெஸ்க் அதிகாரி", "డెస్క్ అధికారి", "डेस्क अधिकारी"],
  ask: ["Choose on that screen", "उसी स्क्रीन पर चुनें", "அந்தப் பக்கத்தில் தேர்வு செய்யுங்கள்", "ఆ స్క్రీన్‌లో ఎంచుకోండి", "त्या स्क्रीनवर निवडा"],
  save: ["Save settings", "सेटिंग सहेजें", "செட்டிங்ஸ் சேமி", "సెట్టింగ్‌లు సేవ్ చేయండి", "सेटिंग्ज जतन करा"],
  matching: ["Matching", "मैचिंग", "மேட்சிங்", "మ్యాచింగ్", "जुळणी"],
  explain: ["Where we use Param 2", "Param 2 कहाँ इस्तेमाल होता है", "Param 2-ஐ எங்கே பயன்படுத்துகிறோம்", "Param 2 ఎక్కడ వాడుతున్నాం", "Param 2 कुठे वापरतो"],
};
const LANGS = ["en", "hi", "ta", "te", "mr"];
const replay = document.documentElement.hasAttribute("data-replay");
const to = (path, file) => (replay ? file : "/" + path);
const VIEWS = [["home", to("welcome", "index.html")], ["about", to("about", "about.html")], ["passenger", to("", "passenger.html")], ["crew", to("rail/crew", "crew.html")],
  ["desk", to("rail", "desk.html")], ["demo", to("demo", "demo.html")]];

const read = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
const write = (k, v) => { try { if (v) localStorage.setItem(k, v); else localStorage.removeItem(k); } catch { /* storage blocked */ } };
const t = (key) => TEXT[key][Math.max(0, LANGS.indexOf(document.documentElement.lang))];

const open = document.querySelector("[data-menu]");
const here = open?.dataset.menu;
let panel;

const field = (key, control) => h("label", { class: "ts-field" }, h("span", { text: t(key) }), control);
const options = (select, rows, value) => {
  select.replaceChildren(...rows.map(([v, text]) => h("option", { value: v, text })));
  if (rows.some(([v]) => v === value)) select.value = value;
};

async function settings(host) {
  let content, staff;
  try {
    [content, { staff }] = await Promise.all([api("/api/content"), api("/api/staff").catch(() => ({ staff: [] }))]);
  } catch { return; }            // the links above still work
  const lang = h("select", { name: "lang" }), trip = h("select", { name: "trip" }), unit = h("select", { name: "unit" });
  const crew = h("select", { name: "crew" }), officer = h("select", { name: "officer" });
  const url = new URLSearchParams(location.search);
  options(lang, Object.entries(content.languages), url.get("lang") || document.documentElement.lang || read("ts:lang"));
  const staffId = url.get("staff") || read("ts-crew:staff");
  const officerId = url.get("officer") || read("ts-desk:officer");
  const currentTrip = here === "desk" ? read("ts-desk:trip")
    : here === "crew" ? staff.find(s => s.id === staffId)?.trip_id || read("ts-crew:trip") : null;
  options(trip, Object.values(content.trips).map((x) => [x.id, `${x.name}, ${x.date.slice(8)}/${x.date.slice(5, 7)}`]), url.get("trip") || currentTrip || read("ts:trip"));
  const place = (u) => {
    const key = { "Departure gate": "gate", "On board": "board", "Arrival belt": "belt" }[u];
    return key ? content.strings[key][document.documentElement.lang] || u : u;
  };
  const byTrip = () => {
    const units = content.trips[trip.value].units;
    const saved = url.get("unit") || read("ts:unit");
    options(unit, units.map((u) => [u, place(u)]), units.includes(saved) ? saved : "B3");
    const people = rows => [["", t("ask")], ...rows.map(s => [s.id, `${s.name}, ${s.role}`])];
    options(crew, people(staff.filter(s => s.trip_id === trip.value)), staffId);
    options(officer, people(officersFor(content.trips[trip.value], staff)), officerId);
  };
  byTrip();
  trip.addEventListener("change", byTrip);
  const form = h("form", {}, h("h2", { text: t("settings") }), field("language", lang), field("journey", trip), field("unit", unit),
    staff.length ? field("crew_user", crew) : null, staff.length ? field("officer", officer) : null,
    h("button", { class: "ts-save", type: "submit", text: t("save") }));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    write("ts:lang", lang.value);
    write("ts-crew:lang", lang.value);
    write("ts:trip", trip.value);
    write("ts-desk:trip", trip.value);
    write("ts-crew:trip", trip.value);
    write("ts:unit", unit.value);
    if (staff.length) { write("ts-crew:staff", crew.value); write("ts-desk:officer", officer.value); }
    const next = new URL(location.href);
    for (const k of ["lang", "trip", "unit", "staff", "officer"]) next.searchParams.delete(k);   // a link's values would win over the saved ones
    next.hash = "";
    if (next.href === location.href) location.reload(); else location.replace(next);
  });
  host.replaceChildren(form);
}

function show() {
  panel?.remove();
  const status = h("p", { class: "ts-status" });
  const host = h("div", {});
  panel = h("dialog", { class: "ts-panel", "aria-label": t("menu") },
    h("div", { class: "ts-head" }, h("strong", { text: "TravelSathi" }), h("button", { class: "ts-close", type: "button", text: t("close"), onclick: () => panel.close() })),
    h("nav", { "aria-label": t("go") }, h("h2", { text: t("go") }), VIEWS.map(([key, href]) =>
      h("a", { href, "aria-current": key === here ? "page" : null }, h("b", { text: t(key) }), TEXT[key + "_sub"] ? h("small", { text: t(key + "_sub") }) : null))),
    host,
    h("section", {}, h("h2", { text: t("matching") }), status, h("a", { class: "ts-more", href: VIEWS[1][1] + "#param", text: t("explain"), onclick: () => panel.close() })));
  panel.addEventListener("click", (e) => { if (e.target === panel) panel.close(); });   // a click on the backdrop
  panel.addEventListener("close", () => open.setAttribute("aria-expanded", "false"));
  document.body.append(panel);
  panel.showModal();
  open.setAttribute("aria-expanded", "true");
  showModelStatus(status, "Param 2 Embedding");
  settings(host);
}

if (open && window.self === window.top) {
  const label = h("span", { text: t("menu") });
  open.append(h("i", { "aria-hidden": "true" }), label);
  const name = () => { label.textContent = t("menu"); open.setAttribute("aria-label", t("menu")); };
  name();
  new MutationObserver(name).observe(document.documentElement, { attributes: true, attributeFilter: ["lang"] });
  open.addEventListener("click", show);
  open.hidden = false;
}
