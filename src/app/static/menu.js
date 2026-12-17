// One menu on every page: move between the views, change the saved settings, see how Param 2 is running.
// Not shown inside the demo's frames. Settings use the same storage keys as each page's own controls.
import { officersFor } from "./roster.js";
import { api, h } from "./api.js";
import { showModelStatus } from "./model-status.js";

const TEXT = {
  menu: ["Menu", "मेन्यू", "மெனு", "మెనూ", "मेनू"],
  close: ["Close", "बंद करें", "மூடவும்", "మూసివేయండి", "बंद करा"],
  go: ["Go to", "यहाँ जाएँ", "எங்கே போக வேண்டும்?", "వెళ్ళండి", "येथे जा"],
  home: ["Home", "होम", "முகப்பு", "హోమ్", "मुख्यपान"],
  about: ["What is this?", "यह क्या है?", "இது என்ன?", "ఇది ఏమిటి?", "हे काय आहे?"],
  passenger: ["Passenger app", "यात्री ऐप", "பயணி ஆப்", "ప్రయాణికుల యాప్", "प्रवासी ॲप"],
  passenger_sub: ["Report a problem, check refunds", "समस्या बताएँ, रिफ़ंड देखें", "பிரச்சினையைச் சொல்லலாம், பணம் திரும்பக் கிடைக்குமா என்று பார்க்கலாம்", "సమస్య చెప్పండి, రీఫండ్ చూడండి", "समस्या कळवा, परतावा पाहा"],
  crew: ["Crew phone", "कर्मचारी फ़ोन", "ஊழியர் போன்", "సిబ్బంది ఫోన్", "कर्मचारी फोन"],
  crew_sub: ["Accept and resolve reports", "शिकायतें लें और समस्या सुलझाएँ", "புகார்களை ஏற்று சரி செய்யுங்கள்", "ఫిర్యాదులు స్వీకరించి సమస్యలు పరిష్కరించండి", "तक्रारी स्वीकारा आणि समस्या सोडवा"],
  desk: ["Operations desk", "ऑपरेशन्स डेस्क", "ஆபரேஷன்ஸ் டெஸ்க்", "ఆపరేషన్స్ డెస్క్", "ऑपरेशन्स डेस्क"],
  desk_sub: ["Review reports and assign staff", "शिकायतें देखें और काम सौंपें", "புகார்களைப் பார்த்து பணி ஒதுக்குங்கள்", "ఫిర్యాదులు చూసి పనులు అప్పగించండి", "तक्रारी पाहा आणि काम वाटून द्या"],
  demo: ["Guided demo", "गाइडेड डेमो देखें", "டெமோ", "గైడెడ్ డెమో", "मार्गदर्शित डेमो"],
  demo_sub: ["Watch the whole story", "पूरी कहानी देखें", "முழுக் கதையையும் பார்க்கவும்", "మొత్తం కథ చూడండి", "संपूर्ण गोष्ट पाहा"],
  settings: ["Settings", "सेटिंग", "அமைப்புகள்", "సెట్టింగ్‌లు", "सेटिंग्ज"],
  language: ["Language", "भाषा", "மொழி", "భాష", "भाषा"],
  journey: ["Journey", "यात्रा", "பயணம்", "ప్రయాణం", "प्रवास"],
  unit: ["Coach or place", "कोच या जगह", "பெட்டி அல்லது இடம்", "కోచ్ లేదా స్థలం", "डबा किंवा ठिकाण"],
  crew_user: ["Crew phone user", "कर्मचारी फ़ोन पर कौन", "ஊழியர் போனில் யார்", "సిబ్బంది ఫోన్‌లో ఎవరు", "कर्मचारी फोनवर कोण"],
  officer: ["Desk officer", "डेस्क अधिकारी", "கட்டுப்பாட்டு அறை அதிகாரி", "డెస్క్ అధికారి", "डेस्क अधिकारी"],
  ask: ["Choose on that screen", "उसी स्क्रीन पर चुनें", "அந்தத் திரையில் தேர்ந்தெடுங்கள்", "ఆ స్క్రీన్‌లో ఎంచుకోండి", "त्या स्क्रीनवर निवडा"],
  save: ["Save settings", "सेटिंग सहेजें", "சேமிக்கவும்", "సెట్టింగ్‌లు సేవ్ చేయండి", "सेटिंग्ज जतन करा"],
  help_language: ["Changes Home, menus, passenger and crew screens. The desk and demo controls stay in English.", "होम, मेन्यू, यात्री और स्टाफ़ की भाषा बदलें। डेस्क और डेमो के बटन अंग्रेज़ी में रहेंगे।", "முகப்பு, மெனு, பயணி, ஊழியர் பக்கங்களின் மொழி மாறும். டெஸ்க், டெமோ பட்டன்கள் ஆங்கிலத்தில் இருக்கும்.", "హోమ్, మెనూ, ప్రయాణికులు, సిబ్బంది స్క్రీన్‌ల భాష మారుతుంది. డెస్క్, డెమో బటన్లు ఇంగ్లిష్‌లోనే ఉంటాయి.", "मुख्यपान, मेनू, प्रवासी आणि कर्मचारी स्क्रीनची भाषा बदलेल. डेस्क आणि डेमोची बटणे इंग्रजीत राहतील."],
  help_journey: ["Choose your train or flight and travel date. Each trip has its own reports.", "ट्रेन या फ़्लाइट और तारीख चुनें। हर यात्रा की शिकायतें अलग हैं।", "ரயில் அல்லது விமானத்தையும் பயணத் தேதியையும் தேர்வு செய்யுங்கள். ஒவ்வொரு பயணத்துக்கும் தனிப் புகார்கள்.", "రైలు లేదా విమానం, ప్రయాణ తేదీ ఎంచుకోండి. ప్రతి ప్రయాణానికీ వేర్వేరు ఫిర్యాదులు ఉంటాయి.", "रेल्वे किंवा विमान आणि तारीख निवडा. प्रत्येक प्रवासाच्या तक्रारी वेगळ्या असतात."],
  help_unit: ["Pick your coach or where the issue happened, such as the gate or baggage belt.", "कोच या समस्या की जगह चुनें, जैसे गेट या बैगेज बेल्ट।", "கோச் அல்லது பிரச்சினை நடந்த இடத்தைத் தேர்வு செய்யுங்கள். உதாரணமாக கேட் அல்லது லக்கேஜ் பெல்ட்.", "మీ కోచ్ లేదా సమస్య ఉన్న చోటును ఎంచుకోండి. ఉదాహరణకు గేట్ లేదా లగేజ్ బెల్ట్.", "डबा किंवा समस्या आलेले ठिकाण निवडा. उदा. गेट किंवा बॅगेज बेल्ट."],
  help_crew_user: ["Choose whose jobs to show on the crew phone, or pick a crew member later.", "स्टाफ़ के फ़ोन पर किसके काम दिखेंगे, अभी या बाद में चुनें।", "யாருடைய வேலைகள் தெரிய வேண்டும் என்பதை இப்போது அல்லது ஊழியர் பக்கத்தில் தேர்வு செய்யலாம்.", "ఎవరి పనులు చూపాలో ఇప్పుడు లేదా సిబ్బంది స్క్రీన్‌లో ఎంచుకోండి.", "कुणाची कामे पाहायची ते आता किंवा कर्मचारी स्क्रीनवर निवडा."],
  help_officer: ["Choose who manages assignments on the operations desk, or pick an officer there.", "डेस्क से काम सौंपने वाले अधिकारी को अभी या बाद में चुनें।", "வேலை ஒதுக்கும் அதிகாரியை இப்போது அல்லது டெஸ்க் பக்கத்தில் தேர்வு செய்யலாம்.", "పనులు అప్పగించే అధికారిని ఇక్కడ లేదా డెస్క్‌లో ఎంచుకోండి.", "कामे वाटून देणारा अधिकारी इथे किंवा डेस्कवर निवडा."],
  matching: ["Matching", "मैचिंग", "பொருத்தம்", "మ్యాచింగ్", "जुळणी"],
  explain: ["Where we use Param 2", "Param 2 कहाँ इस्तेमाल होता है", "Param 2-ஐ எங்கே பயன்படுத்துகிறோம்", "Param 2 ఎక్కడ వాడుతున్నాం", "Param 2 कुठे वापरतो"],
};
const LANGS = ["en", "hi", "ta", "te", "mr"];
const replay = document.documentElement.hasAttribute("data-replay");
const to = (path, file) => (replay ? file : "/" + path);
const VIEWS = [["home", to("welcome", "index.html")], ["about", to("about", "about.html")], ["passenger", to("", "passenger.html")], ["crew", to("rail/crew", "crew.html")],
  ["desk", to("rail", "desk.html")], ["demo", to("demo", "demo.html")]];

const read = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
const write = (k, v) => { try { if (v) localStorage.setItem(k, v); else localStorage.removeItem(k); } catch { /* storage blocked */ } };
// The desk, About and guided story keep English page text. Their menus still use the saved language.
export function menuLanguage() {
  if (here === "passenger" || here === "crew") return document.documentElement.lang;
  const saved = read("ts:lang");
  return LANGS.includes(saved) ? saved : "en";
}
export const t = key => TEXT[key][Math.max(0, LANGS.indexOf(menuLanguage()))];

const open = document.querySelector("[data-menu]");
const here = open?.dataset.menu;
let panel;

function field(key, control) {
  const id = "ts-setting-" + control.name;
  control.id = id;
  control.setAttribute("aria-describedby", id + "-tip");
  const tip = h("div", { id: id + "-tip", class: "ts-tip", role: "tooltip", hidden: true, text: t("help_" + key) });
  const button = h("button", { type: "button", class: "ts-info", "aria-label": t(key),
    "aria-describedby": tip.id, "aria-controls": tip.id, "aria-expanded": "false" },
    h("span", { "aria-hidden": "true", text: "i" }));
  const visible = on => {
    tip.hidden = !on;
    button.setAttribute("aria-expanded", String(on));
  };
  let pinned = false;
  const hide = () => { pinned = false; visible(false); };
  button.addEventListener("pointerenter", e => { if (e.pointerType === "mouse") visible(true); });
  button.addEventListener("pointerleave", () => { if (!pinned && !button.matches(":focus-visible")) hide(); });
  button.addEventListener("focus", () => { if (button.matches(":focus-visible")) visible(true); });
  button.addEventListener("blur", hide);
  button.addEventListener("click", () => {
    if (pinned) return hide();
    button.focus({ preventScroll: true });
    pinned = true;
    visible(true);
  });
  button.addEventListener("keydown", e => {
    if (e.key === "Escape" && !tip.hidden) { e.preventDefault(); hide(); }
  });
  return h("div", { class: "ts-field" },
    h("div", { class: "ts-field-head" }, h("label", { for: id, text: t(key) }), button), tip, control);
}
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
  options(lang, Object.entries(content.languages), menuLanguage());
  lang.addEventListener("change", () => {
    for (const option of unit.options) option.textContent = place(option.value);
  });
  const staffId = url.get("staff") || read("ts-crew:staff");
  const officerId = url.get("officer") || read("ts-desk:officer");
  const homeTrip = here === "home" ? document.querySelector(".role.passenger")?.href : null;
  const currentTrip = homeTrip ? new URL(homeTrip).searchParams.get("trip")
    : here === "desk" ? read("ts-desk:trip")
    : here === "crew" ? staff.find(s => s.id === staffId)?.trip_id || read("ts-crew:trip") : null;
  options(trip, Object.values(content.trips).map((x) => [x.id, `${x.name}, ${x.date.slice(8)}/${x.date.slice(5, 7)}`]), url.get("trip") || currentTrip || read("ts:trip"));
  const place = (u) => {
    const key = { "Departure gate": "gate", "On board": "board", "Arrival belt": "belt" }[u];
    return key ? content.strings[key][lang.value] || u : u;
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
    const reporter = url.get("reporter");
    if (here === "passenger" && reporter) {
      write("ts:" + reporter + ":lang", lang.value);
      write("ts:" + reporter + ":trip", trip.value);
      write("ts:" + reporter + ":unit", unit.value);
    }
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
  panel = h("dialog", { class: "ts-panel", lang: menuLanguage(), "aria-label": t("menu") },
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
  const name = () => { open.lang = menuLanguage(); label.textContent = t("menu"); open.setAttribute("aria-label", t("menu")); };
  name();
  new MutationObserver(name).observe(document.documentElement, { attributes: true, attributeFilter: ["lang"] });
  open.addEventListener("click", show);
  open.hidden = false;
}
