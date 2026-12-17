// Which language a message is written in, read from its letters. People write in a language their app is not set to,
// so the app's language alone would put a Tamil message in the English bin. Hindi and Marathi share one script: the
// app's language settles it when it is one of the two, else both are named.
const SCRIPTS = [["Devanagari", ["hi", "mr"]], ["Tamil", ["ta"]], ["Telugu", ["te"]], ["Kannada", ["kn"]], ["Malayalam", ["ml"]],
  ["Bengali", ["bn"]], ["Gujarati", ["gu"]], ["Gurmukhi", ["pa"]], ["Oriya", ["or"]], ["Arabic", ["ur"]]]
  .map(([script, langs]) => [new RegExp(`\\p{Script=${script}}`, "u"), langs]);
const LETTERS = { en: "English letters", hi: "अंग्रेज़ी अक्षर", ta: "ஆங்கில எழுத்துகள்", te: "ఇంగ్లిష్ అక్షరాలు", mr: "इंग्रजी अक्षरे" };

// Language codes of one report; "latin" is another language typed in English letters, such as Hinglish.
export function written({ text, lang }) {
  if (!text) return [lang];
  const langs = SCRIPTS.find(([re]) => re.test(text))?.[1];
  if (!langs) return [lang !== "en" && /[a-z]/i.test(text) ? "latin" : lang];
  return langs.includes(lang) ? [lang] : langs;
}

// "Tamil" for ["ta"], in the reader's language.
export function writtenName(codes, reader = "en") {
  const names = new Intl.DisplayNames([reader], { type: "language" });
  return codes.map((c) => (c === "latin" ? LETTERS[reader] || LETTERS.en : names.of(c))).join(" / ");
}
