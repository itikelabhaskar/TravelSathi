// "Where we use Param 2": one message in, Param 2's closest issues or official rule out. Same endpoints as the passenger app.
import { api, h } from "./api.js";

const TRIP = { trip_id: "12622-2026-12-17", unit: "B3" };
const replay = document.documentElement.hasAttribute("data-replay");

// Synthetic messages from our samples and tuning set. The English line is for the reader. Param 2 never sees it.
const EXAMPLES = [
  { lang: "hi", name: "Hindi", text: "एसी चल रहा है पर डिब्बा ठंडा नहीं हो रहा।", gloss: "The AC is on but the coach isn't getting cool." },
  { lang: "mr", name: "Marathi", text: "एसी चालू आहे पण डबा थंड होत नाही.", gloss: "The AC is on but the coach isn't getting cool." },
  { lang: "kn", name: "Kannada", text: "ಎಸಿ ಹಾಕಿದ್ರೂ ಬೋಗಿ ತಂಪಾಗ್ತಿಲ್ಲ, ಬೆವರು ಸುರೀತಿದೆ", gloss: "Even with the AC on the coach isn't cooling, we're pouring sweat." },
  { lang: "en", name: "English", text: "Our compartment feels like an oven, the AC vents give only warm air" },
  { lang: "bn", name: "Bengali", text: "এসি এত ঠান্ডা যে কাঁপুনি ধরে যাচ্ছে, একটু কমান", gloss: "The AC is so cold we're shivering, please turn it down." },
  { lang: "gu", name: "Gujarati", text: "ટોયલેટમાં પાણી નથી, નળ સાવ સૂકો છે", gloss: "There's no water in the toilet, the tap is completely dry." },
  { lang: "en", name: "Not a train problem", text: "My hotel room AC is not cooling, someone please send a technician" },
];

const QUESTIONS = [
  { lang: "ta", name: "Tamil", text: "வெயிட்டிங் லிஸ்ட் டிக்கெட்டை ரத்து செய்தால் பணம் திரும்ப வருமா?", gloss: "If I cancel a waiting list ticket, do I get my money back?" },
  { lang: "te", name: "Telugu", text: "తత్కాల్ టికెట్ క్యాన్సిల్ చేస్తే డబ్బులు వస్తాయా?", gloss: "If I cancel a Tatkal ticket, do I get money back?" },
].map((q) => ({ ...q, rights: true }));

const box = document.getElementById("match");
const by = h("p", { class: "by" });
const pick = (list, label) => h("div", { class: "picks", role: "group", "aria-label": label }, h("span", { text: label }),
  list.map((e) => h("button", { type: "button", "data-text": e.text, text: e.name, onclick: () => match(e) })));
const said = h("blockquote", {});
const gloss = h("p", { class: "gloss" });
const result = h("div", { class: "result", "aria-live": "polite" });
let content;
let turn = 0;

async function load() {
  content ??= api("/api/content").catch((e) => { content = undefined; throw e; });
  return content;
}

function row(name, score) {
  const value = Math.max(0, Math.min(1, score));
  return h("div", { class: "row-score" }, h("span", { text: name }),
    h("progress", { max: "1", value: String(value), "aria-label": name }), h("b", { text: Math.round(value * 100) + "%" }));
}

function issues(c, r) {
  const name = (id) => c.cards.find((card) => card.id === id)?.label.en || id;
  return [...r.suggestions.map((s) => row(name(s.card_id), s.score)),
    h("p", { class: r.sure ? "verdict" : "verdict unsure", text: r.sure
      ? "Closest in meaning. The passenger confirms before anything is sent."
      : "No close match, so the app says it isn't sure and asks the passenger." })];
}

function passage(c, r) {
  const p = c.passages.find((x) => x.id === r.passages?.[0]?.id);
  if (!p) return [h("p", { class: "verdict unsure", text: "No official rule is close enough, so the app says so." })];
  return [h("p", { class: "extract" }, h("b", { text: p.title.en }), h("span", { text: p.text })),
    ...(p.update_url ? [h("a", { href: p.update_url, target: "_blank", rel: "noopener", text: "Railways update · March 2026" })] : []),
    h("p", { class: "verdict" }, `${p.document}, ${p.clause}. `, h("a", { href: p.source, target: "_blank", rel: "noopener", text: `Read page ${p.page}` }))];
}

async function match(example) {
  const mine = ++turn;
  said.textContent = example.text;
  said.lang = example.lang || "";
  gloss.textContent = example.gloss || "";
  by.textContent = example.rights ? "Param 2 finds a matching rule summary" : "Param 2 compares the meaning with 22 known issues";
  for (const b of box.querySelectorAll(".picks button")) b.setAttribute("aria-pressed", String(b.dataset.text === example.text));
  result.classList.add("busy");
  let found;
  try {
    const asked = example.rights ? api("/api/rules/search", { text: example.text, mode: "rail" }) : api("/api/suggest", { ...TRIP, text: example.text });
    const [c, r] = await Promise.all([load(), asked]);
    found = example.rights ? passage(c, r) : issues(c, r);
  } catch {
    found = [h("p", { class: "verdict unsure", text: "Matching isn't available right now. Try again in a moment." })];
  }
  if (mine !== turn) return;
  result.replaceChildren(...found);
  result.classList.remove("busy");
}

box.append(pick(EXAMPLES, "Report a problem"), pick(QUESTIONS, "Ask about a refund"), h("div", { class: "said" }, said, gloss), by, result);

if (!replay) {
  const input = h("input", { id: "own", type: "text", maxlength: "200", autocomplete: "off", placeholder: "Write in any language" });
  const form = h("form", { class: "own" }, h("label", { for: "own", text: "Try your own words" }),
    h("div", {}, input, h("button", { type: "submit", text: "Match" })));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (text) match({ text });
  });
  box.append(form);
}
match(EXAMPLES[0]);
