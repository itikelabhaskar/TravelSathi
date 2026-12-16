// The story player: drives the real phones and the staff board through their DOM, one step at a time.
// Same origin, so it taps and types what a person would; the real API and Param 2 do the work.
export const STORY = [
  "A passenger in coach B3 reports the AC in Tamil.",
  "The next passenger sees it and taps Me too, no typing.",
  "A Hindi report joins the same job, matched by Param 2.",
  "Staff see one job, with the scores.",
  "The board works in four languages.",
  "Staff accept the job. Every phone shows it, in its own language.",
  "Staff say fixed. One passenger says it is still broken, so the job reopens.",
  "Staff say fixed again. Two passengers confirm, then the job closes.",
  "The Hindi passenger sees the next step: a certificate from the TTE before leaving the train.",
];
const READ_MS = 2500;      // pause for reading after each step
const LEAD_MS = 700;       // the highlight shows this long before the tap
const WAIT_MS = 10000;     // longest wait for a real state
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;

class Stopped extends Error {}

export function createPlayer({ phones, board, ui, reset }) {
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

  // Wait until check() gives something true; after 10 s the step fails with what it was waiting for.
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
    el.style.outline = "4px solid #123c7c";
    el.style.outlineOffset = "3px";
    el.style.boxShadow = "0 0 0 9px rgba(18,60,124,.25)";
    f.classList.add("live");
    return () => { el.style.outline = el.style.outlineOffset = el.style.boxShadow = ""; f.classList.remove("live"); };
  }
  // Highlight, wait a moment so people see it, then act.
  async function tap(f, el, my, fn = () => el.click()) {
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
  const staffJob = (status) => () => { const j = find(board, ".job"); return j && (!status || j.dataset.status === status) && j; };
  const staffBtn = (n) => () => { const b = doc(board)?.querySelectorAll(".job .btns .btn")[n]; return shown(b) && !b.disabled && b; };
  const asks = (f) => () => shown(find(f, ".jobview .ask")) && find(f, ".jobview .ask [data-fixed]");

  async function story(content, my) {
    const say = (i) => ui.caption(i, STORY[i]);
    const wait = (ms = READ_MS) => sleep(ms, my);
    const all = (what, fn) => Promise.all(phones.map((f, i) => until(`${what} on phone ${i + 1}`, () => fn(f), my)));
    ui.caption(-1, "Starting fresh: clearing the demo data.");
    await reset();
    await Promise.all([...phones.map((f) => waitFor(f, "textarea", "a phone to load", my)), until("the staff board", () => find(board, "#lang") && !doc(board).body.classList.contains("loading"), my)]);

    say(0); await report(ta, "ta", content, my); await wait();
    say(1);
    await tapSel(te, ".problem .me-too", "Me too on the Telugu phone", my);
    await waitFor(te, ".jobview .signal", "the Telugu job screen", my); await wait();
    say(2); await report(hi, "hi", content, my); await wait();

    say(3);
    const job = await until("one job with three scripts", () => { const j = staffJob()(); return j && j.querySelectorAll(".langs .lang-tag").length === 3 && j; }, my);
    await glance(board, job, my, 900);
    await tap(board, job.querySelector(".btns .quiet"), my);
    await until("the Why panel", () => job.querySelectorAll(".why .rep").length === 3 && job.querySelector(".why .scores"), my);
    job.querySelector(".facts").scrollIntoView({ block: "start", behavior: reduced ? "auto" : "smooth" });
    await wait(READ_MS + 1500);

    say(4);
    const pick = doc(board).getElementById("lang");
    const setLang = (v) => () => { pick.value = v; pick.dispatchEvent(new Event("change", { bubbles: true })); };
    await tap(board, pick, my, setLang("hi"));
    await until("the board in Hindi", () => doc(board).documentElement.lang === "hi", my);
    await wait(3000);
    await tap(board, pick, my, setLang("en"));
    await until("the board in English", () => doc(board).documentElement.lang === "en", my);
    await wait(1200);

    say(5);
    await tap(board, await until("Accept", staffBtn(0), my), my);
    await all("yellow signal", (f) => lit(f, "yellow")());
    await wait();

    say(6);
    await tap(board, await until("Fixed", staffBtn(1), my), my);
    await all("the question", (f) => asks(f)());
    await wait(1200);
    await tap(ta, find(ta, ".jobview .ask [data-fixed='false']"), my);
    await until("the job to reopen", () => staffJob("open")() && lit(ta, "red")(), my);
    await wait();

    say(7);
    await tap(board, await until("Fixed", staffBtn(1), my), my);
    await all("the question again", (f) => asks(f)());
    await tap(ta, find(ta, ".jobview .ask [data-fixed='true']"), my);
    await tap(te, find(te, ".jobview .ask [data-fixed='true']"), my);
    await until("the job to close", () => staffJob("closed")() && lit(ta, "green")() && lit(te, "green")(), my);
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
