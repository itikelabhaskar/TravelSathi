// Pages copy, part 2: reports, jobs and the confirm loop, kept in localStorage.
// Ported from app/store.py and app/loop.py. One key, shared by every frame of the origin.
(function () {
  const T = (window.TSPages = window.TSPages || {});
  const KEY = "travelsathi-pages-state";
  const WINDOW_MS = 90 * 60000;
  const RECENT_MS = 24 * 3600000;
  const MAX_TEXT = 500;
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
  T.reset = () => localStorage.setItem(KEY, JSON.stringify(empty()));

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
          reopened: 0, accepted_at: null, fixed_at: null, closed_at: null };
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

  T.setStatus = (content, id, status) => {
    if (status !== "accepted" && status !== "fixed") throw new HttpError(422, "invalid request: status");
    return T.tx((s) => {
      const job = byId(s, id);
      if (!job) throw new HttpError(404, "unknown job");
      if (job.status !== status) {
        if (!["open", "accepted"].includes(job.status) || (status === "accepted" && job.status !== "open")) throw new HttpError(409, "a fixed job cannot change");
        job.status = status;
        job[status === "accepted" ? "accepted_at" : "fixed_at"] = Date.now();
      }
      return jobDict(s, content, job);
    });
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
