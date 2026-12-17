// Same policy as app/privacy.py. The browser also needs it before an offline write.
const identifiers = new RegExp([
  String.raw`(?<email>[\p{L}\p{N}\p{M}_.+-]+@[\p{L}\p{N}\p{M}_-]+(?:\.[\p{L}\p{N}\p{M}_-]+)+)`,
  String.raw`(?<![A-Za-z])(?:PNR|booking\s+ref(?:erence)?)(?![A-Za-z])(?:[\s:#.-]|no\b|number\b)*(?<pnr>\d(?:[\s.-]?\d){9}|[A-Za-z0-9]{6})(?![A-Za-z0-9])`,
  String.raw`(?<phone>(?<!\d)(?:\+?91[\s.-]?|0[\s.-]?)?[6-9](?:[\s.-]?\d){9}(?!\d))`,
  String.raw`(?<identity>(?<!\d)\d(?:[\s.-]?\d){11,18}(?!\d)|(?<![A-Za-z0-9])(?:[A-Za-z]{5}\d{4}[A-Za-z]|[A-Za-z]\d{7})(?![A-Za-z0-9]))`,
  String.raw`(?<bare>(?<!\d)[0-5](?:[\s.-]?\d){9}(?!\d))`,
].join("|"), "giu");

const tags = { email: "[email]", phone: "[phone]", identity: "[ID]", pnr: "[PNR]", bare: "[PNR]" };
const decimal = /^\p{Nd}$/u;

function digit(c) {
  // Unicode decimal digits come in consecutive runs of ten, including adjacent sets.
  const cp = c.codePointAt(0);
  if (cp < 128) return c;
  let zero = cp;
  while (decimal.test(String.fromCodePoint(zero - 1))) zero--;
  return String((cp - zero) % 10);
}

export function cleanText(raw) {
  const text = raw.trim().normalize("NFC").replace(/\p{Nd}/gu, digit);
  const safe = text.replace(identifiers, (match, ...args) => {
    const groups = args.at(-1);
    const key = Object.keys(groups).find(k => groups[k] !== undefined);
    // "PNR status" is a word, "PNR QWERTY" is a code: letters alone count only in capitals.
    if (key === "pnr" && /^[A-Za-z]+$/.test(groups[key]) && /[a-z]/.test(groups[key])) return match;
    return match.slice(0, match.length - groups[key].length) + tags[key];
  });
  return [...safe].slice(0, 500).join("");
}
