// Reports and jobs live in this browser. New text leaves only via an explicitly selected provider.
(function () {
  const T = window.TSPages;
  const realFetch = window.fetch.bind(window);
  const root = new URL(".", document.currentScript.src).href;   // the site's base path
  const version = new URL(document.currentScript.src).search;
  const ready = Promise.all([
    realFetch(root + "pages-content.json").then(r => r.json()),
    realFetch(root + "data.json" + version).then(r => r.json()),
    import(root + "static/privacy.js"),
  ]).then(([content, data, privacy]) => {
    T.clean = privacy.cleanText;
    return { content, data };
  });
  const round4 = (x) => Math.round(x * 10000) / 10000;

  function decode(b64) {   // float16 little endian -> Float32Array
    const isFloat = b64.startsWith("f32:");
    if (isFloat) b64 = b64.slice(4);
    const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
    if (isFloat) return new Float32Array(bytes.buffer);
    const view = new DataView(bytes.buffer);
    const out = new Float32Array(bytes.length / 2);
    for (let i = 0; i < out.length; i++) {
      const h = view.getUint16(i * 2, true), e = (h >> 10) & 31, m = h & 1023, sign = h >> 15 ? -1 : 1;
      out[i] = e === 0 ? sign * m * 2 ** -24 : e === 31 ? NaN : sign * (1 + m / 1024) * 2 ** (e - 15);
    }
    return out;
  }
  const dot = (a, b) => { let t = 0; for (let i = 0; i < a.length; i++) t += a[i] * b[i]; return t; };
  const known = (data, text, mode) => (mode ? data.suggest[mode] : { ...data.suggest.air, ...data.suggest.rail })[text];

  function need(body, ...names) {
    for (const n of names) if (body[n] === undefined) throw new T.HttpError(422, "invalid request: " + n);
  }
  function modeOf(content, tripId, unit) {
    const trip = content.trips[tripId];
    if (!trip || !trip.units.includes(unit)) throw new T.HttpError(422, "unknown trip or unit");
    return trip.mode;
  }

  async function lookup(ctx, text, task, mode) {
    const { data, content, signal } = ctx;
    if (!T.live.active) {
      return task === "rights" ? data.rules[mode]?.[text] : known(data, text, mode);
    }
    try {
      return await T.live.match(text, task, mode, content, signal);
    } catch {
      if (signal?.aborted) throw new DOMException("Cancelled", "AbortError");
      T.live.fail();
      throw new T.HttpError(503, "Matching unavailable. Switch to saved matches or choose a topic.");
    }
  }

  const routes = {
    "GET /api/health": () => ({ status: "ok", backend: "pages-replay", model: "param2-embedding", revision: "precomputed", calls: 0, texts: 0 }),
    "GET /api/content": ({ content }) => { const { _pages, ...pub } = content; return pub; },
    "POST /api/suggest": async ctx => {
      const { content, body } = ctx;
      need(body, "trip_id", "unit", "text");
      const mode = modeOf(content, body.trip_id, body.unit);
      if (!String(body.text).trim() || body.text.length > 500) throw new T.HttpError(422, "invalid request: text");
      const text = T.clean(body.text);
      const hit = await lookup(ctx, text, "report", mode);
      if (!hit) return { text, sure: false, ask_urgent: false, suggestions: [] };   // the app falls back to the full list
      return { text, sure: hit.sure, ask_urgent: hit.ask_urgent, suggestions: hit.suggestions };
    },
    "POST /api/reports": async ctx => {
      const { content, body } = ctx;
      need(body, "trip_id", "unit", "text", "lang", "reporter_id");
      const mode = modeOf(content, body.trip_id, body.unit);
      let hit;
      if (!body.urgent && body.text && body.text.length <= 500) {
        try { hit = await lookup(ctx, T.clean(body.text), "report", mode); }
        catch (e) { if (e.status !== 503) throw e; } // a manually confirmed issue remains valid
      }
      return T.addReport(content, body, hit ? { scores: hit.scores, vec: hit.vec } : {});
    },
    "GET /api/coach": ({ content, query }) => { modeOf(content, query.get("trip_id"), query.get("unit")); return { jobs: T.coach(query.get("trip_id"), query.get("unit")) }; },
    "GET /api/updates": ({ query }) => {
      if (!query.get("reporter_id")) throw new T.HttpError(422, "invalid request: reporter_id");
      return { jobs: T.updates(query.get("reporter_id")) };
    },
    "POST /api/jobs/search": async ctx => {
      const { content, body } = ctx;
      need(body, "text");
      const text = T.clean(body.text);
      const hit = await lookup(ctx, text, "report");
      const q = hit && decode(hit.vec), needle = text.toLowerCase();
      const likely = new Set(hit ? hit.scores.filter((s) => s.score >= 0.1).map((s) => s.card_id) : []);   // LIKELY_SHARE in app/search.py
      const cards = new Map(T.jobs(content).map((j) => [j.id, j.card_id]));
      const best = new Map(), plain = new Map();
      for (const r of T.recentReports()) {
        const m = { job_id: r.job_id, report_id: r.id, text: r.text, lang: r.lang, same_issue: likely.size ? likely.has(cards.get(r.job_id)) : null };
        if (q && r.vec) {
          const score = round4(dot(q, decode(r.vec)));
          if (!best.has(r.job_id) || score > best.get(r.job_id).score) best.set(r.job_id, { ...m, score });
        } else if (r.text.toLowerCase().includes(needle) && !plain.has(r.job_id)) plain.set(r.job_id, { ...m, score: null });
      }
      const scored = [...best.values()].sort((a, b) => b.same_issue - a.same_issue || b.score - a.score || a.report_id - b.report_id);
      return { matches: [...scored, ...[...plain].filter(([j]) => !best.has(j)).map(([, m]) => m)].slice(0, 8) };
    },
    "GET /api/jobs": ({ content }) => ({ jobs: T.jobs(content) }),
    "GET /api/staff": ({ content }) => ({ staff: content._pages.staff }),
    "GET /api/control": ({ content, query }) => {
      if (!query.get("trip_id")) throw new T.HttpError(422, "invalid request: trip_id");
      return T.control(content, query.get("trip_id"));
    },
    "GET /api/analytics": () => T.analytics(),
    "POST /api/rules/search": async ctx => {
      const { body } = ctx;
      need(body, "text", "mode");
      if (!["rail", "air"].includes(body.mode)) throw new T.HttpError(422, "invalid request: mode");
      const hit = await lookup(ctx, T.clean(body.text), "rights", body.mode);
      return hit || { found: false, matches: [], passages: [] };
    },
    "POST /api/rules/check": ({ content, body }) => {
      need(body, "rule_id", "facts");
      if (!content.rules.some((r) => r.id === body.rule_id)) throw new T.HttpError(422, "unknown rule");
      let out;
      try { out = T.checkRule(content, body.rule_id, body.facts); } catch (e) {
        if (e instanceof T.BadFact) throw new T.HttpError(422, "a fact has the wrong value");
        throw e;
      }
      const steps_text = Object.fromEntries(out.steps.map((s) => [s, content._pages.steps[s]]));
      return { ...out, steps_text };
    },
    "POST /api/demo/reset": () => { T.reset(); return { ok: true }; },
  };

  function why(content, id) {
    const found = T.jobReports(id);
    if (!found) throw new T.HttpError(404, "unknown job");
    const { job, s } = found;
    const mine = s.reports.filter((r) => r.job_id === id);
    const reports = mine.map((r) => ({ id: r.id, text: r.text, lang: r.lang, scores: r.scores || [] }));
    const mineVecs = mine.filter((r) => r.vec).map((r) => decode(r.vec));
    const others = s.reports.filter((r) => r.job_id !== id && r.vec && r.trip_id === job.trip_id && r.unit === job.unit);
    let nearest = null;
    if (mineVecs.length && others.length) {
      let best = -Infinity, pick = null;
      for (const o of others) {
        const ov = decode(o.vec);
        const sim = Math.max(...mineVecs.map((v) => dot(ov, v)));
        if (sim > best) { best = sim; pick = o; }
      }
      nearest = { text: pick.text, lang: pick.lang, job_id: pick.job_id, card_id: pick.card_id, similarity: round4(best) };
    }
    return { reports, nearest_other: nearest };
  }

  async function answer(url, init) {
    const { content, data } = await ready;
    const method = (init.method || "GET").toUpperCase();
    let body = {};
    if (init.body) { try { body = JSON.parse(init.body); } catch { throw new T.HttpError(422, "invalid request"); } }
    const path = url.pathname.slice(url.pathname.indexOf("/api/"));
    const ctx = { content, data, body, signal: init.signal, query: url.searchParams };
    let m;
    if (routes[`${method} ${path}`]) return routes[`${method} ${path}`](ctx);
    if (method === "GET" && (m = path.match(/^\/api\/jobs\/(\d+)\/why$/))) return why(content, +m[1]);
    if (method === "POST" && (m = path.match(/^\/api\/jobs\/(\d+)\/status$/))) { need(body, "status"); return T.setStatus(content, +m[1], body.status, body.staff_id); }
    if (method === "POST" && (m = path.match(/^\/api\/jobs\/(\d+)\/assign$/))) {
      need(body, "staff_id");
      if (typeof body.staff_id !== "string" || !body.staff_id || body.staff_id.length > 64) throw new T.HttpError(422, "invalid request: staff_id");
      return T.assign(content, +m[1], body.staff_id);
    }
    if (method === "POST" && (m = path.match(/^\/api\/jobs\/(\d+)\/escalate$/))) return T.escalate(content, +m[1]);
    if (method === "POST" && (m = path.match(/^\/api\/jobs\/(\d+)\/confirm$/))) {
      need(body, "reporter_id", "fixed");
      if (typeof body.fixed !== "boolean") throw new T.HttpError(422, "invalid request: fixed");
      return T.confirm(+m[1], body.reporter_id, body.fixed);
    }
    throw new T.HttpError(404, "Not Found");
  }

  const json = (status, obj) => new Response(JSON.stringify(obj), { status, headers: { "Content-Type": "application/json" } });
  window.fetch = async function (input, init = {}) {
    const raw = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const url = new URL(raw, location.href);
    if (!url.pathname.includes("/api/")) return realFetch(input, init);
    if (typeof input === "object" && !(input instanceof URL) && !init.method) init = { method: input.method };
    try { return json(200, await answer(url, init)); } catch (e) {
      if (e.name === "AbortError") throw e;
      if (e instanceof T.HttpError) return json(e.status, { detail: e.message });
      console.warn("pages backend", e);
      return json(500, { detail: "something went wrong" });
    }
  };

  // The service worker caches /api/ and expects the server at the site root; it is not used on Pages.
  if (navigator.serviceWorker) navigator.serviceWorker.register = () => Promise.resolve(undefined);
})();
