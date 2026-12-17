// The story player: drives the real phones and the staff board through their DOM, one step at a time.
// Same origin. The server uses Param 2 and the Pages export replays recorded suggestions.
export const STORY = [
  "A passenger in coach B3 reports the AC in Tamil.",
  "A Telugu speaker sees the same issue in their own language and taps Me too.",
  "Param 2 suggests the same issue for a Hindi report. The passenger confirms.",
  "Three reports, one job. See the two Param 2 matches and the passenger who tapped “Me too”.",
  "The crew phone works in five languages.",
  "Staff accept the job. Every phone shows it, in its own language.",
  "Staff say fixed. One passenger says it is still broken, so the job reopens.",
  "Staff say fixed again. Two passengers confirm, then the job closes.",
  "The Hindi passenger sees the next step: a certificate from the TTE before leaving the train.",
];
const READ_MS = 2100;      // pause for reading after each step
const LEAD_MS = 700;       // the highlight shows this long before the tap
const WAIT_MS = 15000;     // longest wait for a real state (includes a 10 s poll)
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;

class Stopped extends Error {}

export function createPlayer({ phones, crew, board, ui, reset }) {
  let run = 0, paused = false, playing = false;
  const [ta, te, hi] = phones;

  const sleep = async (ms, my) => {
    for (let t = 0; t < ms || paused; t += paused ? 0 : 100) {
      if (my !== run) throw new Stopped();
      await new Promise((r) => setTimeout(r, 100));
    }
    if (my !== run) throw new Stopped();
  };
  const doc = (f) => f.contentDocument;
  const find = (f, sel) => doc(f)?.querySelector(sel);
  const shown = (el) => el && !el.hidden && !el.closest("[hidden]");

  // Wait until check() gives something true; after the timeout the step fails with what it was waiting for.
  async function until(what, check, my) {
    for (let t = 0; t < WAIT_MS; t += 100) {
      let v = null;
      try { v = check(); } catch { /* the page is still loading */ }
      if (v) return v;
      await sleep(100, my);
    }
    throw new Error(what);
  }
  const waitFor = (f, sel, what, my) => until(what, () => { const el = find(f, sel); return shown(el) && el; }, my);

  function mark(f, el) {
    el.scrollIntoView({ block: "center", behavior: reduced ? "auto" : "smooth" });
    el.style.outline = "3px solid #007563";
    el.style.outlineOffset = "3px";
    el.style.boxShadow = "0 0 0 8px rgba(0,117,99,.18)";
    f.classList.add("live");
    return () => { el.style.outline = el.style.outlineOffset = el.style.boxShadow = ""; f.classList.remove("live"); };
  }
  // Highlight, wait a moment so people see it, then act.
  async function tap(f, el, my, fn = () => el.click()) {
    ui.follow(f);
    const off = mark(f, el);
    await sleep(LEAD_MS, my);
    fn();
    await sleep(300, my);
    off();
  }
  const tapSel = async (f, sel, what, my) => tap(f, await waitFor(f, sel, what, my), my);
  async function glance(f, el, my, ms = 1200) { const off = mark(f, el); await sleep(ms, my); off(); }

  const report = async (f, lang, content, my) => {
    const label = content.cards.find((c) => c.id === "rail-no-cooling").label[lang];
    const chip = await until("sample complaint", () => [...(doc(f).querySelectorAll(".sample") || [])]
      .find((b) => b.querySelector(".lbl")?.textContent === label), my);
    await tap(f, chip, my);
    await sleep(900, my);
    await tapSel(f, "#actions .btn", "Send button", my);
    await tapSel(f, "#actions .btn.left", "first suggestion", my);
    await waitFor(f, ".jobview .signal", "the job screen", my);
  };
  const lit = (f, color) => () => find(f, `.jobview .signal[data-lit="${color}"]`);
  // New jobs can move to the front while a report is being confirmed.
  const jobId = () => find(ta, ".jobview")?.dataset.job;
  const deskJob = (status) => () => {
    const j = find(board, `.rows.queue > .rw[data-job="${jobId()}"]`);
    return j && (!status || j.dataset.status === status) && j;
  };
  const crewJob = () => () => find(crew, `.job[data-job="${jobId()}"]`);
  const crewBtn = (n) => () => {
    const b = crewJob()()?.querySelectorAll(".btns .pill")[n];
    return shown(b) && !b.disabled && b;
  };
  const asks = (f) => () => shown(find(f, ".jobview .ask")) && find(f, ".jobview .ask [data-fixed]");

  async function story(content, my) {
    const say = (i) => ui.caption(i, STORY[i]);
    const wait = (ms = READ_MS) => sleep(ms, my);
    const all = (what, fn) => Promise.all(phones.map((f, i) => until(`${what} on phone ${i + 1}`, () => fn(f), my)));
    ui.caption(-1, "Preparing the example journey…");
    await reset();
    await Promise.all([
      ...phones.map((f) => waitFor(f, "textarea", "a phone to load", my)),
      until("the crew phone", () => find(crew, ".langs .lang"), my),
      until("the railway desk", () => find(board, ".rows.queue"), my),
    ]);

    say(0); await report(ta, "ta", content, my); await wait();
    say(1);
    const join = await until("the shared AC issue", () => find(te, "#nb-" + jobId())?.closest(".problem")?.querySelector(".me-too"), my);
    await tap(te, join, my);
    await waitFor(te, ".jobview .signal", "the Telugu job screen", my); await wait();
    say(2); await report(hi, "hi", content, my); await wait();

    say(3);
    const job = await until("one job with three passengers", () => { const j = deskJob()(); return j && j.querySelector(".m")?.textContent.includes("3 passengers") && j; }, my);
    await glance(board, job, my, 900);
    // Someone may already have inspected the matches while the tour was paused.
    const why = () => job.querySelector("[data-act=why]");
    await tap(board, why(), my, () => {
      if (why()?.getAttribute("aria-expanded") === "false") why().click();
    });
    await until("the Why panel", () => job.querySelectorAll(".why .rep").length === 3 && job.querySelector(".why .scores"), my);
    const heading = job.querySelector(".job-heading");
    const panel = job.querySelector(".why");
    const top = heading.getBoundingClientRect().top;
    const bottom = panel.getBoundingClientRect().bottom;
    if (top < 0 || bottom > board.clientHeight) {
      const target = bottom - top <= board.clientHeight - 16 ? heading : panel;
      board.contentWindow.scrollBy({ top: target.getBoundingClientRect().top - 12, behavior: reduced ? "auto" : "smooth" });
    }
    await wait(READ_MS + 1500);
    // Close the panel, so the job's status and owner stay in view beside the phones for the rest of the story.
    if (why()?.getAttribute("aria-expanded") === "true") why().click();
    board.contentWindow.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" });

    say(4);
    await until("the job on the crew phone", () => crewJob()(), my);
    await tapSel(crew, ".langs .lang[lang='hi']", "Hindi language button on crew phone", my);
    await until("the crew phone in Hindi", () => doc(crew).documentElement.lang === "hi", my);
    await wait(3000);
    await tapSel(crew, ".langs .lang[lang='en']", "English language button on crew phone", my);
    await until("the crew phone in English", () => doc(crew).documentElement.lang === "en", my);
    await wait(1200);

    say(5);
    await tap(crew, await until("Accept", crewBtn(0), my), my);
    await all("yellow signal", (f) => lit(f, "yellow")());
    await wait();

    say(6);
    await tap(crew, await until("Fixed", crewBtn(1), my), my);
    await all("the question", (f) => asks(f)());
    await wait(1200);
    await tap(ta, find(ta, ".jobview .ask [data-fixed='false']"), my);
    await until("the job to reopen", () => deskJob("open")() && lit(ta, "red")(), my);
    await wait();

    say(7);
    await tap(crew, await until("Fixed", crewBtn(1), my), my);
    await all("the question again", (f) => asks(f)());
    await tap(ta, find(ta, ".jobview .ask [data-fixed='true']"), my);
    await tap(te, find(te, ".jobview .ask [data-fixed='true']"), my);
    await until("the job to close", () => deskJob("closed")() && lit(ta, "green")() && lit(te, "green")(), my);
    await wait();

    say(8);
    const opt = await until("the class question", () => [...doc(hi).querySelectorAll(".rule .opts .btn")].find((b) => b.textContent.trim() === "3A"), my);
    await tap(hi, opt, my);
    const next = await waitFor(hi, ".rule .next", "the refund next step", my);
    await glance(hi, next, my, 1500);
    await wait(READ_MS + 2000);
    ui.done();
  }

  return {
    get playing() { return playing; },
    async play() {
      if (playing) return;
      const my = ++run;
      playing = true; paused = false;
      ui.state(true, false);
      try {
        const content = await (await fetch("/api/content")).json();
        await story(content, my);
      } catch (e) {
        if (!(e instanceof Stopped)) ui.fail(e.message);
      } finally {
        if (my === run) { playing = false; paused = false; ui.state(false, false); }
      }
    },
    pause() { if (!playing) return; paused = !paused; ui.state(true, paused); },
    stop() { run += 1; playing = false; paused = false; ui.state(false, false); },
  };
}
