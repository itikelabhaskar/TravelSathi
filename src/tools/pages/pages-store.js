// Pages copy, part 2: reports, jobs and the confirm loop, kept in localStorage.
// Ported from app/store.py and app/loop.py. One key, shared by every frame of the origin.
(function () {
  const T = (window.TSPages = window.TSPages || {});
  const isStory = location.pathname.endsWith("/demo.html") || new URLSearchParams(location.search).has("story");
  const STORY_KEY = "travelsathi-story-state";
  const KEY = isStory ? STORY_KEY : "travelsathi-pages-state";
  const WINDOW_MS = 90 * 60000;
  const RECENT_MS = 24 * 3600000;
  const MAX_TEXT = 500;
  const MIN = 60000;
  const DEFAULT_DUE_MIN = 60;   // a job without a card gets the slowest target (urgent without a card: 10)
  const iso = (ms) => (ms == null ? null : new Date(ms).toISOString());

  class HttpError extends Error { constructor(status, detail) { super(detail); this.status = status; } }
  T.HttpError = HttpError;

  const empty = () => ({ jobSeq: 0, reportSeq: 0, jobs: [], reports: [], answers: [] });
  function load() {
    try { return JSON.parse(localStorage.getItem(KEY)) || empty(); } catch { return empty(); }
  }
  // Run fn on the stored state, then save it. No awaits inside fn: the whole step is one tick.
  T.tx = function (fn) {
    const s = load();
    const out = fn(s);
    localStorage.setItem(KEY, JSON.stringify(s));
    return out;
  };
  T.reset = () => localStorage.setItem(STORY_KEY, JSON.stringify(empty()));

  const people = (s, jobId) => new Set(s.reports.filter((r) => r.job_id === jobId).map((r) => r.reporter_id)).size;
  const tally = (s, jobId) => {
    const a = s.answers.filter((x) => x.job_id === jobId);
    const yes = a.filter((x) => x.fixed).length;
    return [yes, a.length - yes];
  };
  const activity = (j) => Math.max(j.last_at, j.accepted_at || 0, j.fixed_at || 0, j.closed_at || 0);
  const byId = (s, id) => s.jobs.find((j) => j.id === id);

  function reopen(s, job) {
    s.answers = s.answers.filter((a) => a.job_id !== job.id);
    Object.assign(job, { status: "open", accepted_at: null, fixed_at: null, closed_at: null });
    job.reopened += 1;
  }

  function openJob(s, key, written) {
    return s.jobs.filter((j) => j.trip_id === key.trip_id && j.unit === key.unit && j.card_id === key.card_id && !j.urgent
      && j.status !== "closed" && j.last_at >= written - WINDOW_MS)
      .sort((a, b) => b.last_at - a.last_at || b.id - a.id)[0];
  }

  // body is a validated report; returns {report_id, job_id, people, repeat, rule_ids}
  T.addReport = function (content, body, extra) {
    const trip = content.trips[body.trip_id];
    if (!trip || !trip.units.includes(body.unit)) throw new HttpError(422, "unknown trip or unit");
    if (!content.languages[body.lang]) throw new HttpError(422, "unknown language");
    const card = body.card_id ? content.cards.find((c) => c.id === body.card_id) : null;
    if (body.card_id && (!card || card.mode !== trip.mode)) throw new HttpError(422, "unknown card for this trip");
    const urgent = body.urgent || !!(card && card.urgent);
    const text = T.clean(body.text || "");
    if ((body.text || "").length > MAX_TEXT) throw new HttpError(422, "invalid request: text");
    if (!text && (!card || urgent)) throw new HttpError(422, "the report was not accepted");
    const ruleIds = urgent || !card ? [] : (content._pages.card_rules[card.id] || []);
    return T.tx((s) => {
      const seen = body.client_id && s.reports.find((r) => r.client_id === body.client_id);
      if (seen) return result(s, seen, ruleIds);
      const now = Date.now();
      const written = now - (body.age_s || 0) * 1000;
      const groups = !!card && !urgent;
      let job = groups ? openJob(s, body, written) : null;
      if (!job) {
        const repeat = groups && s.jobs.some((j) => j.trip_id === body.trip_id && j.unit === body.unit && j.card_id === body.card_id && !j.urgent);
        job = { id: ++s.jobSeq, trip_id: body.trip_id, unit: body.unit, card_id: card ? card.id : null, urgent,
          status: "open", repeat, desk: card ? card.desk : `${trip.mode}-other`, first_at: now, last_at: written,
          reopened: 0, accepted_at: null, fixed_at: null, closed_at: null,
          assigned_to: null, assigned_at: null, escalated: 0, escalated_at: null };
        s.jobs.push(job);
      } else if (job.status === "fixed" && written >= job.fixed_at) {
        reopen(s, job);   // a report written after staff pressed Fixed
      }
      const report = { id: ++s.reportSeq, job_id: job.id, trip_id: body.trip_id, unit: body.unit, text, lang: body.lang,
        reporter_id: body.reporter_id, card_id: card ? card.id : null, at: now, client_id: body.client_id || null,
        scores: extra.scores || null, vec: extra.vec || null };
      s.reports.push(report);
      job.last_at = Math.max(job.last_at, written);
      return result(s, report, ruleIds);
    });
  };
  function result(s, report, ruleIds) {
    const job = byId(s, report.job_id);
    return { report_id: report.id, job_id: job.id, people: people(s, job.id), repeat: !!job.repeat, rule_ids: ruleIds };
  }

  function dueMin(content, j) {
    const card = j.card_id ? content.cards.find((c) => c.id === j.card_id) : null;
    if (card) return card.due_min === undefined ? DEFAULT_DUE_MIN : card.due_min;
    return j.urgent ? 10 : DEFAULT_DUE_MIN;
  }
  const dueMs = (content, j) => j.first_at + dueMin(content, j) * MIN;
  const overdue = (content, j) => ["open", "accepted"].includes(j.status) && Date.now() > dueMs(content, j);

  function jobDict(s, content, j) {
    const reports = s.reports.filter((r) => r.job_id === j.id);
    const trip = content.trips[j.trip_id];
    const stops = trip.stops || [];
    const nxt = (trip.position || 0) + 1;
    const [yes, no] = tally(s, j.id);
    return { id: j.id, trip_id: j.trip_id, unit: j.unit, card_id: j.card_id, urgent: j.urgent, status: j.status,
      people: people(s, j.id), languages: [...new Set(reports.map((r) => r.lang))].sort(), repeat: j.repeat, desk: j.desk,
      first_at: iso(j.first_at), last_at: iso(j.last_at), reopened: j.reopened, yes, no,
      accepted_at: iso(j.accepted_at), fixed_at: iso(j.fixed_at), closed_at: iso(j.closed_at),
      due_at: iso(dueMs(content, j)), overdue: overdue(content, j),
      assigned_to: j.assigned_to || null, assigned_at: iso(j.assigned_at || null),
      escalated: j.escalated ? 1 : 0, escalated_at: iso(j.escalated_at || null),
      next_stop: trip.mode === "rail" && nxt < stops.length ? stops[nxt] : null,
      reports: reports.map((r) => ({ id: r.id, text: r.text, lang: r.lang, at: iso(r.at) })) };
  }

  T.jobs = (content) => {
    const s = load();
    const done = { fixed: 1, closed: 2 };
    return s.jobs.map((j) => jobDict(s, content, j)).sort((a, b) =>
      (done[a.status] || 0) - (done[b.status] || 0) || (b.urgent - a.urgent) || (b.people - a.people)
      || (a.first_at < b.first_at ? -1 : a.first_at > b.first_at ? 1 : 0) || a.id - b.id);
  };

  T.setStatus = (content, id, status, staffId) => {
    if (status !== "accepted" && status !== "fixed") throw new HttpError(422, "invalid request: status");
    return T.tx((s) => {
      const job = byId(s, id);
      if (!job) throw new HttpError(404, "unknown job");
      if (staffId != null) {
        const person = content._pages.staff.find(p => p.id === staffId);
        if (!person || person.trip_id !== job.trip_id) throw new HttpError(409, "choose a crew member on this trip");
        if (job.assigned_to && job.assigned_to !== staffId) throw new HttpError(409, "this job is assigned to someone else");
      }
      if (job.status !== status) {
        if (!["open", "accepted"].includes(job.status) || (status === "accepted" && job.status !== "open")) throw new HttpError(409, "a fixed job cannot change");
        const now = Date.now();
        if (staffId && !job.assigned_to) Object.assign(job, { assigned_to: staffId, assigned_at: now });
        job.status = status;
        job[status === "accepted" ? "accepted_at" : "fixed_at"] = now;
      }
      return jobDict(s, content, job);
    });
  };

  function openForStaff(s, id) {
    const job = byId(s, id);
    if (!job) throw new HttpError(404, "unknown job");
    return job;
  }

  T.assign = (content, id, staffId) => T.tx((s) => {
    const job = openForStaff(s, id);
    if (!content._pages.staff.some((p) => p.id === staffId)) throw new HttpError(400, "unknown staff");
    if (job.status === "closed") throw new HttpError(409, "the job is closed");
    Object.assign(job, { assigned_to: staffId, assigned_at: Date.now() });
    return jobDict(s, content, job);
  });

  T.escalate = (content, id) => T.tx((s) => {
    const job = openForStaff(s, id);
    if (job.status === "closed") throw new HttpError(409, "the job is closed");
    if (!job.escalated) Object.assign(job, { escalated: 1, escalated_at: Date.now() });
    return jobDict(s, content, job);
  });

  // Control-room view of one trip: units with open/urgent/overdue counts, overdue jobs in full, most overdue first.
  T.control = (content, tripId) => {
    const trip = content.trips[tripId];
    if (!trip) throw new HttpError(404, "unknown trip");
    const s = load();
    const units = Object.fromEntries(trip.units.map((u) => [u, { unit: u, open: 0, urgent: false, overdue: 0 }]));
    const late = [];
    for (const j of s.jobs.filter((x) => x.trip_id === tripId && ["open", "accepted"].includes(x.status))) {
      const u = units[j.unit];
      u.open += 1;
      u.urgent = u.urgent || !!j.urgent;
      if (overdue(content, j)) { u.overdue += 1; late.push(j); }
    }
    late.sort((a, b) => dueMs(content, a) - dueMs(content, b) || a.id - b.id);
    const stops = trip.stops || [];
    const pos = trip.position || 0;
    return { trip_id: tripId, name: trip.name, route: trip.route, mode: trip.mode, stops, position: pos,
      current_stop: pos < stops.length ? stops[pos] : null, units: Object.values(units),
      overdue_jobs: late.map((j) => jobDict(s, content, j)) };
  };

  const median = (xs) => { const a = [...xs].sort((x, y) => x - y), n = a.length; return n % 2 ? a[(n - 1) / 2] : (a[n / 2 - 1] + a[n / 2]) / 2; };
  const round = (x, d) => Math.round(x * 10 ** d) / 10 ** d;
  const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

  T.analytics = () => {
    const s = load();
    const jobOf = new Map(s.jobs.map((j) => [j.id, j]));
    const mins = (key) => s.jobs.filter((j) => j[key]).map((j) => (j[key] - j.first_at) / MIN);
    const accept = mins("accepted_at"), fix = mins("fixed_at");
    const counts = new Map();
    for (const r of s.reports) if (r.card_id) counts.set(r.card_id, (counts.get(r.card_id) || 0) + 1);
    const carded = [...counts].sort((a, b) => b[1] - a[1] || cmp(a[0], b[0])).slice(0, 5);
    const totalCarded = [...counts.values()].reduce((t, n) => t + n, 0);
    const group = (keyOf, make) => {
      const g = new Map();
      for (const j of s.jobs) { const k = keyOf(j); if (!g.has(k)) g.set(k, { ...make(j), jobs: 0, reports: 0 }); g.get(k).jobs += 1; }
      for (const r of s.reports) { const j = jobOf.get(r.job_id); if (j) g.get(keyOf(j)).reports += 1; }
      return [...g.values()];
    };
    const yes = s.answers.filter((a) => a.fixed).length;
    return {
      reports: s.reports.length, jobs: s.jobs.length, merged_duplicates: s.reports.length - s.jobs.length,
      median_accept_min: accept.length ? round(median(accept), 1) : null,
      median_fix_min: fix.length ? round(median(fix), 1) : null,
      top_cards: carded.map(([card_id, n]) => ({ card_id, reports: n, share: round(n / totalCarded, 3) })),
      by_trip: group((j) => j.trip_id, (j) => ({ trip_id: j.trip_id })).sort((a, b) => cmp(a.trip_id, b.trip_id)),
      by_unit: group((j) => j.trip_id + "\u0000" + j.unit, (j) => ({ trip_id: j.trip_id, unit: j.unit }))
        .sort((a, b) => cmp(a.trip_id, b.trip_id) || cmp(a.unit, b.unit)),
      repeat_problems: s.jobs.filter((j) => j.repeat).length, reopened: s.jobs.reduce((t, j) => t + (j.reopened || 0), 0),
      confirmation: { answers: s.answers.length, fixed: yes, rate: s.answers.length ? round(yes / s.answers.length, 3) : null },
    };
  };

  function update(s, job, reporterId) {
    const [yes, no] = tally(s, job.id);
    const mine = s.answers.find((a) => a.job_id === job.id && a.reporter_id === reporterId);
    return { job_id: job.id, trip_id: job.trip_id, unit: job.unit, card_id: job.card_id, urgent: job.urgent, status: job.status,
      people: people(s, job.id), reopened: job.reopened, yes, no, my_answer: mine ? mine.fixed : null,
      first_at: iso(job.first_at), accepted_at: iso(job.accepted_at), fixed_at: iso(job.fixed_at), closed_at: iso(job.closed_at) };
  }

  const newerActive = (s, job) => s.jobs.some((j) => j.trip_id === job.trip_id && j.unit === job.unit && j.card_id === job.card_id
    && j.urgent === job.urgent && j.id > job.id && j.status !== "closed");

  // Reopen when "still broken" outnumber "fixed"; close when "fixed" win with at least min(2, people) answers.
  function applyMajority(s, job, now) {
    const newer = newerActive(s, job);
    if (job.status === "closed" && newer) return;
    const [yes, no] = tally(s, job.id);
    if (no > yes) { if (!newer) reopen(s, job); return; }
    const confirmed = yes > no && yes >= Math.min(2, people(s, job.id));
    if (confirmed && job.status === "fixed") { job.status = "closed"; job.closed_at = now; }
    else if (!confirmed && job.status === "closed") { job.status = "fixed"; job.closed_at = null; }
  }

  T.confirm = (id, reporterId, fixed) => T.tx((s) => {
    const job = byId(s, id);
    if (!job) throw new HttpError(404, "unknown job");
    if (!s.reports.some((r) => r.job_id === id && r.reporter_id === reporterId)) throw new HttpError(403, "only passengers who reported this job can answer");
    if (!["fixed", "closed"].includes(job.status)) throw new HttpError(409, "staff have not said it is fixed yet");
    const now = Date.now();
    const old = s.answers.find((a) => a.job_id === id && a.reporter_id === reporterId);
    if (old) old.fixed = fixed; else s.answers.push({ job_id: id, reporter_id: reporterId, fixed });
    applyMajority(s, job, now);
    return update(s, job, reporterId);
  });

  T.updates = (reporterId) => {
    const s = load();
    const cutoff = Date.now() - RECENT_MS;
    const mine = new Set(s.reports.filter((r) => r.reporter_id === reporterId).map((r) => r.job_id));
    return s.jobs.filter((j) => activity(j) >= cutoff && mine.has(j.id))
      .sort((a, b) => activity(b) - activity(a) || b.id - a.id).slice(0, 20).map((j) => update(s, j, reporterId));
  };

  T.coach = (tripId, unit) => {
    const s = load();
    const cutoff = Date.now() - WINDOW_MS;
    return s.jobs.filter((j) => j.trip_id === tripId && j.unit === unit && j.card_id && !j.urgent
      && ["open", "accepted", "fixed"].includes(j.status) && j.last_at >= cutoff)
      .map((j) => ({ job_id: j.id, card_id: j.card_id, people: people(s, j.id), status: j.status, first_at: iso(j.first_at), _t: j.first_at }))
      .sort((a, b) => b.people - a.people || a._t - b._t || a.job_id - b.job_id)
      .map(({ _t, ...rest }) => rest);
  };

  // Reports of jobs active in the last 24 hours that can be searched.
  T.recentReports = () => {
    const s = load();
    const cutoff = Date.now() - RECENT_MS;
    const live = new Set(s.jobs.filter((j) => activity(j) >= cutoff).map((j) => j.id));
    return s.reports.filter((r) => live.has(r.job_id) && (r.vec || r.text));
  };

  T.jobReports = (id) => { const s = load(); return byId(s, id) ? { job: byId(s, id), s } : null; };
})();
