// The published index contains only our synthetic examples and policy summaries.
// Keep the arithmetic in sync with app/matching.py. No text is sent by this module.
function unit(values, length) {
  if (values.length !== length || !values.every(Number.isFinite)) throw Error("Invalid embedding");
  const norm = Math.sqrt(values.reduce((sum, v) => sum + v * v, 0));
  if (!norm || !Number.isFinite(norm)) throw Error("Empty embedding");
  return Float32Array.from(values, x => x / norm);
}

function prefix(vector) {
  const v = unit(vector.slice(0, 256), 256);
  // Saved examples use 16-bit floats. Read both formats during cross-report search.
  return "f32:" + btoa(String.fromCharCode(...new Uint8Array(v.buffer)));
}

const ordered = scores => [...scores].sort((a, b) => b[1] - a[1]);
const rounded = n => Math.round(10000 * n) / 10000;

export function createRanker(index, values) {
  const { dimension: d, rows } = index;
  if (d !== 2048 || values.length !== rows.length * d || rows[0][0] !== "mean") throw Error("Incomplete index");
  const mean = values.subarray(0, d);

  function score(query, mode, task) {
    const scores = { issue: new Map(), unrelated: new Map(), rule: new Map(), example: new Map(),
      excluded: new Map(), summary: new Map() };
    for (let i = 1; i < rows.length; i++) {
      const [group, id, transport] = rows[i];
      if (transport && mode && transport !== mode) continue;
      if ((group === "issue" || group === "unrelated") !== (task === "report")) continue;
      let dot = 0;
      const offset = i * d;
      for (let j = 0; j < d; j++) dot += values[offset + j] * query[j];
      scores[group].set(id, Math.max(scores[group].get(id) ?? -1, dot));
    }
    return scores;
  }

  function report(raw, mode, cards) {
    const v = unit(raw, d);
    const q = unit(v.map((x, i) => x - mean[i]), d);
    const { issue, unrelated } = score(q, mode, "report");
    const ranked = ordered(issue);
    const off = unrelated.get("");
    const best = Math.max(ranked[0][1], off);
    const weight = n => Math.exp((n - best) / index.temperature);
    const total = ranked.reduce((sum, [, n]) => sum + weight(n), weight(off));
    const shares = ranked.map(([card_id, n]) => ({ card_id, score: weight(n) / total }));
    const urgent = new Set(cards.filter(c => c.urgent).map(c => c.id));
    const danger = shares.reduce((sum, s) => sum + (urgent.has(s.card_id) ? s.score : 0), 0);
    const scores = shares.slice(0, 3).map(s => ({ ...s, score: rounded(s.score) }));
    return { scores, suggestions: scores.slice(0, 2), vec: prefix(v),
      sure: shares[0].score >= index.sure && ranked[0][1] > off, ask_urgent: danger >= index.urgent };
  }

  function rights(raw, mode) {
    const { rule, example, summary, excluded } = score(unit(raw, d), mode, "rights");
    const off = excluded.get("");
    const candidates = new Map();
    if (Math.max(...rule.values()) > off) {
      for (const [id, s] of rule) {
        if (s >= index.ruleFloor) candidates.set(id, (s + Math.max(s, example.get(id) ?? -1)) / 2);
      }
    }
    const matches = ordered(candidates).slice(0, index.maxRules).map(([rule_id, s]) => ({rule_id, score: rounded(s)}));
    const ranked = ordered(summary).filter(([, s]) => s >= Math.max(index.summaryFloor, off));
    const passages = ranked.slice(0, index.maxSummaries).map(([id, s]) => ({id, score: rounded(s)}));
    if (matches.length && passages.length && !index.linked.includes(passages[0].id) &&
        ranked[0][1] >= candidates.get(matches[0].rule_id) - index.margin) passages[0].alternative = true;
    return { found: Boolean(matches.length || passages.length), matches, passages };
  }
  return { report, rights };
}
