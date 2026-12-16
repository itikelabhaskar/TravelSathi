// Pages copy, part 1: refund rule checks (app/rules.py).
(function () {
  const T = (window.TSPages = window.TSPages || {});

  // ---- rules: plain conditions; a missing fact raises Unknown ----
  const SAMPLES = [0, 6, 7, 14, 15, 48, 49, 60, 61, 120, 121, 150, 151, 180, 181, 240, 300, 301, 360, 361, 1000];
  class Unknown extends Error { constructor(fact) { super(fact); this.fact = fact; } }
  const res = (state, steps = [], limit = null) => ({ state, steps, limit });
  const operator = (...steps) => res("check_operator", steps.length ? steps : ["read_rule"]);

  const RULES = {
    "R-AC"(f) {
      if (!f("ac_failed_on_my_trip")) return res("no_match");
      const onTrain = f("still_on_train");
      if (!onTrain && !f("has_certificate")) return operator("read_rule");
      const covered = f("travel_class") !== "other";
      if (onTrain) return covered ? res("supported", ["get_certificate", "claim_20h"]) : operator("get_certificate", "read_rule");
      return covered ? res("supported", ["claim_20h"]) : operator("read_rule");
    },
    "R-LATE"(f) {
      if (f("delay_minutes") <= 180 || f("travelled") || f("train_departed")) return res("no_match");
      return res("supported", ["file_before_departure"]);
    },
    "A-MEAL"(f) {
      if (!f("checked_in_on_time")) return res("no_match");
      const delay = f("delay_minutes");
      if (delay < 120) return res("no_match");
      const flight = f("flight_minutes");
      const needed = flight <= 150 ? 120 : flight <= 300 ? 180 : 240;
      return delay >= needed ? res("supported", ["ask_meal"]) : res("no_match");
    },
    "A-LONG"(f) {
      if (!f("domestic")) return operator("read_rule");
      return f("delay_minutes") > 360 ? res("supported", ["choose_flight_or_refund"]) : res("no_match");
    },
    "A-CANCEL"(f) {
      const choose = ["choose_flight_or_refund"];
      if (f("cancel_notice") !== "under_24_hours") return res("supported", choose);
      if (f("accepted_alternative") || !f("contact_given")) return res("supported", choose);
      const beyond = f("beyond_airline_control");
      if (beyond === "yes") return res("supported", choose);
      const flight = f("flight_minutes");
      const limit = flight <= 60 ? 5000 : flight <= 120 ? 7500 : 10000;
      const steps = [...choose, "ask_compensation"];
      return beyond === "unknown" ? { state: "check_operator", steps, limit } : res("supported", steps, limit);
    },
    "A-LOOK"(f) {
      if (!f("booked_direct")) return operator("read_rule");
      if (f("hours_since_booking") > 48) return res("no_match");
      const days = f("days_to_departure_at_booking");
      if (days < 7) return res("no_match");
      return f("domestic") || days > 14 ? res("supported", ["cancel_free"]) : res("no_match");
    },
  };

  class BadFact extends Error {}
  function cleanFact(spec, value) {
    if (spec.type === "bool" && typeof value === "boolean") return value;
    if (spec.type === "choice" && (spec.options || []).includes(value)) return value;
    if (spec.type === "number" && typeof value === "number" && Number.isFinite(value) && value >= 0) return value;
    throw new BadFact();
  }
  const candidates = (spec) => (spec.type === "bool" ? [true, false] : spec.type === "choice" ? spec.options || [] : SAMPLES);

  function run(fn, values) {
    return fn((name) => { if (!(name in values)) throw new Unknown(name); return values[name]; });
  }

  function nextNeeded(fn, values, specs) {
    let first;
    try { run(fn, values); return new Set(); } catch (e) { if (!(e instanceof Unknown)) throw e; first = e.fact; }
    let common = null;
    for (const c of candidates(specs[first])) {
      const needed = nextNeeded(fn, { ...values, [first]: c }, specs);
      common = common === null ? needed : new Set([...common].filter((x) => needed.has(x)));
    }
    return new Set([first, ...(common || [])]);
  }

  function amount(v) {
    const ac = v.ac_fare, base = v.base_fare;
    if (ac == null || base == null || base <= 0 || base >= ac) return null;
    return Math.round((ac - base) * 100) / 100;
  }

  // Throws BadFact on a wrong value. content is the public content JSON.
  T.BadFact = BadFact;
  T.checkRule = function (content, ruleId, facts) {
    const rule = content.rules.find((r) => r.id === ruleId);
    const values = {};
    for (const [k, v] of Object.entries(facts)) if (rule.facts.includes(k) && v !== null) values[k] = cleanFact(content.facts[k], v);
    const fn = RULES[ruleId];
    if (!fn) return { state: "check_operator", missing: [], steps: ["read_rule"], amount: null, limit: null };
    try {
      const r = run(fn, values);
      return { state: r.state, missing: [], steps: r.steps, amount: ruleId === "R-AC" && r.state === "supported" ? amount(values) : null, limit: r.limit };
    } catch (e) {
      if (!(e instanceof Unknown)) throw e;
      const needed = nextNeeded(fn, values, content.facts);
      return { state: "ask", missing: rule.facts.filter((x) => needed.has(x)), steps: [], amount: null, limit: null };
    }
  };
})();
