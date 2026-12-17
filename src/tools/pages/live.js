// Opt-in browser matching. The key stays inside this page and is sent only to the fixed provider URL.
(() => {
  const T = window.TSPages;
  const base = new URL(".", document.currentScript.src);
  const version = new URL(document.currentScript.src).search;
  const asset = name => new URL(name + version, base);
  const send = window.fetch.bind(window);
  const endpoint = "https://api-3cf4b59f.bharatgen.com/v1/embeddings";
  const space = "https://itikelabhaskar-travelsathi.hf.space";
  const common = { credentials: "omit", redirect: "error", referrerPolicy: "no-referrer", cache: "no-store" };
  const params = new URLSearchParams(location.search);
  const story = params.has("story") || location.pathname.endsWith("demo.html");
  const passenger = location.pathname.endsWith("passenger.html");
  const desk = location.pathname.endsWith("desk.html");
  const enabled = (passenger || desk) && !story;
  let provider = "replay", secret = "", indexPromise, previous, epoch = 0;
  let cpuOnly = false;
  const marker = "travelsathi:space";
  try {
    if (enabled && space && sessionStorage.getItem(marker) === "on") provider = "space";
  } catch { /* browsing without storage */ }
  const data = async (url, options) => {
    const response = await send(url, options);
    if (!response.ok) throw Error([401,403].includes(response.status) ? "Access denied. Check the key and its expiry." :
      response.status === 429 ? "Usage limit reached. Try again later." : "Matching service unavailable.");
    return response;
  };
  function index() {
    if (!indexPromise) indexPromise = Promise.all([
      import(asset("rank.js")), data(asset("index.json")).then(r => r.json()),
      data(asset("index.f32")).then(r => r.arrayBuffer()),
    ]).then(([lib, meta, raw]) => ({ meta, ranker: lib.createRanker(meta, new Float32Array(raw)) }))
      .catch(e => { indexPromise = null; throw e; });
    return indexPromise;
  }

  async function vector(text, task, meta, source, key, signal) {
    const options = { ...common, method: "POST", signal, headers: { "Content-Type": "application/json" } };
    if (source === "api") {
      options.headers.Authorization = "Bearer " + key;
      options.body = JSON.stringify({ model: "param2-embedding", input: [text],
        instruction: task === "rights" ? meta.queryInstruction : meta.reportInstruction });
      const result = await (await data(endpoint, options)).json();
      if (result.data?.length !== 1 || result.data[0].index !== 0 ||
          (result.model && result.model !== "param2-embedding")) throw Error("Unexpected model response.");
      return result.data[0].embedding;
    }
    if (source !== "space" || !space) throw Error("Space unavailable.");
    options.body = JSON.stringify({ data: [text, task] });
    if (!cpuOnly) {
      try {
        return await callSpace("embed", options);
      } catch (err) {
        // A rejected queue request gets one CPU attempt on the same host. No GPU retry.
        if (!err.queueRejected || signal?.aborted) throw err;
        cpuOnly = true;
        labels.space = "Live · HF CPU";
        refresh();
      }
    }
    return callSpace("embed_cpu", options);
  }

  async function callSpace(method, options) {
    const call = space + "/gradio_api/call/" + method;
    const { signal } = options;
    const { event_id: id } = await (await data(call, options)).json();
    if (typeof id !== "string" || !/^[\w-]+$/.test(id)) throw Error("Invalid response from Space.");
    const stream = await (await data(call + "/" + id, { ...common, signal })).text();
    for (const part of stream.replaceAll("\r", "").split("\n\n")) {
      if (part.startsWith("event: error")) {
        throw Object.assign(Error("The inference queue rejected this request."), { queueRejected: true });
      }
      if (!part.startsWith("event: complete")) continue;
      const result = JSON.parse(part.split("\n").find(l => l.startsWith("data:")).slice(5));
      return result[0];
    }
    throw Error("Missing result from the Space.");
  }

  function select(mode, key = "") {
    epoch++;
    secret = key;
    provider = mode;
    previous = null;
    try {
      if (mode === "space") sessionStorage.setItem(marker, "on");
      else sessionStorage.removeItem(marker);
    } catch { /* Page-only mode */ }
    refresh();
  }

  if (enabled && params.get("live") === "space") {
    provider = "space";
    try { sessionStorage.setItem(marker, "on"); } catch { /* page only */ }
  }
  const labels = { replay: "Saved matches", space: "Live · ZeroGPU", api: "Live · Your key" };
  const sourceText = {
    en: ["Saved matches", "Live", "Your key", "Change", "Live matching failed · Choose another mode"],
    hi: ["सेव किए गए उदाहरण", "लाइव", "आपकी कुंजी", "बदलें", "लाइव मिलान नहीं हुआ · दूसरा तरीका चुनें"],
    ta: ["சேமித்த உதாரணங்கள்", "லைவ்", "உங்கள் API சாவி", "மாற்று", "லைவ் சேவை கிடைக்கவில்லை · வேறு முறையைத் தேர்வு செய்யுங்கள்"],
    te: ["సేవ్ చేసిన ఉదాహరణలు", "లైవ్", "మీ API కీ", "మార్చండి", "లైవ్ సేవ అందుబాటులో లేదు · మరో పద్ధతి ఎంచుకోండి"],
    mr: ["जतन केलेली उदाहरणे", "लाइव्ह", "तुमची API की", "बदला", "लाइव्ह सेवा उपलब्ध नाही · दुसरा पर्याय निवडा"],
  };
  function showSource(node) {
    const [saved, live, key, change, failed] = sourceText[document.documentElement.lang] || sourceText.en;
    const label = provider === "replay" ? saved : live + " · " + (provider === "api" ? key : cpuOnly ? "HF CPU" : "ZeroGPU");
    node.textContent = node.dataset.failed ? failed : label + " · " + change;
  }
  function refresh() {
    for (const node of document.querySelectorAll(".ts-source")) {
      delete node.dataset.failed;
      showSource(node);
    }
    for (const hint of document.querySelectorAll("[data-source-hint]")) {
      hint.textContent = provider === "replay" ? hint.dataset.replay : hint.dataset.live;
    }
    const search = document.getElementById("q");
    if (desk && search) search.placeholder = provider === "replay" ? "Search report words" : "Search by meaning";
    window.dispatchEvent(new Event("ts-matching"));
  }

  // Only the most recent suggestion is reused for its confirmation. Do not cache private text on disk.
  T.live = {
    get active() { return enabled && provider !== "replay"; },
    get name() { return labels[provider]; },
    get mode() { return provider; },
    fail() {
      if (!this.active) return;
      const control = document.querySelector(".ts-source");
      if (control) {
        control.dataset.failed = "true";
        showSource(control);
      }
    },
    async match(text, task, mode, content, signal) {
      if (!this.active || !text) return null;
      const id = JSON.stringify([task, mode, text]);
      if (previous?.id === id) return previous.result;
      const turn = epoch, source = provider;
      const { meta, ranker } = await index();
      if (turn !== epoch) throw Error("Matching settings changed.");
      const embedding = await vector(text, task, meta, source, secret, signal);
      if (document.querySelector(".ts-source[data-failed]")) refresh();
      if (!Array.isArray(embedding) || turn !== epoch || signal?.aborted) throw Error("Invalid model response.");
      const result = task === "rights" ? ranker.rights(embedding, mode) : ranker.report(embedding, mode, content.cards);
      previous = { id, result };
      return result;
    },
  };

  function node(tag, cls, text) {
    const el = document.createElement(tag);
    el.className = cls;
    el.textContent = text;
    return el;
  }
  function button(text, css, click) {
    const el = node("button", css, text);
    el.type = "button";
    el.addEventListener("click", click);
    return el;
  }
  function choose() {
    if (!enabled || document.querySelector(".ts-provider")) return;
    const box = node("dialog", "ts-panel ts-provider", "");
    box.setAttribute("aria-labelledby", "provider-title");
    const title = node("strong", "", "Param 2 matching");
    title.id = "provider-title";
    const head = node("div", "ts-head", "");
    head.append(title, button("Close", "ts-close", () => box.close()));
    const intro = node("p", "ts-status", "Try your own words on a simulated trip. We send masked text to the provider you choose. Use fictional details.");
    const controls = node("section", "", "");
    const state = node("p", "ts-answer", "");
    state.setAttribute("role", "status");
    const cancel = new AbortController();
    let field;
    async function connect(source) {
      if (source === "space") {
        select("space");
        box.close();
        // The first real search uses the quota. A connection probe would waste a run.
        index().catch(() => T.live.fail());
        return;
      }
      const key = source === "api" ? field.value.trim() : "";
      if (source === "api" && (!key || /\s/.test(key) || /^(hf_|gh[pousr]_)/.test(key))) {
        state.textContent = "Enter only your own BharatGen embedding API key.";
        return;
      }
      if (field) field.value = "";
      controls.inert = true;
      state.textContent = "Checking a sample with Param 2…";
      const timer = setTimeout(() => cancel.abort(), 45000);
      try {
        const { meta } = await index();
        const v = await vector("My coach is too warm.", "report", meta, source, key, cancel.signal);
        if (!Array.isArray(v) || v.length !== meta.dimension || !v.every(Number.isFinite) || !v.some(Boolean))
          throw Error("Invalid embedding.");
        if (!box.open || cancel.signal.aborted) return;
        select(source, key);
        box.close();
      } catch (err) {
        state.textContent = cancel.signal.aborted ? "Timed out. Close this panel and retry or use saved matches." :
          (err.message.startsWith("Access denied") ? err.message : "Could not connect. Check access or use saved matches.");
      } finally {
        clearTimeout(timer);
        controls.inert = false;
      }
    }
    if (space) {
      controls.append(button("Try Hugging Face ZeroGPU", "ts-save", () => connect("space")),
        node("p", "ts-help", "No key needed. If the GPU queue rejects a request, the same Space can run Param 2 on CPU."));
    }
    if (window.self === window.top && window.isSecureContext) {
      const label = node("label", "ts-field", "Your BharatGen API key");
      field = node("input", "", "");
      field.type = "password";
      field.autocomplete = "off";
      field.spellcheck = false;
      field.maxLength = 1024;
      field.placeholder = "Paste your own key";
      field.addEventListener("keydown", e => {
        if (e.key === "Enter") { e.preventDefault(); connect("api"); }
      });
      label.append(field);
      controls.append(label, node("p", "ts-help", "Optional. Sent only to BharatGen and cleared when you leave or reload. Never enter a Hugging Face token."),
        button("Connect my key", "ts-save", () => connect("api")));
    }
    box.append(head, intro, controls, state, button(provider === "replay" ? "Continue with saved matches" :
      "Disconnect and use saved matches", "ts-more", () => { select("replay"); box.close(); }));
    box.addEventListener("close", () => { cancel.abort(); if (field) field.value = ""; box.remove(); });
    document.body.append(box);
    box.showModal();
  }

  document.addEventListener("DOMContentLoaded", () => {
    // The guided walkthrough itself always stays on saved results.
    const link = document.querySelector(".about-actions .live-link, body[data-story] .top .try");
    if (link && window.self === window.top) {
      link.href = "passenger.html?connect=1";
      link.textContent = story ? "Try live" : "Try live matching →";
      link.setAttribute("aria-label", "Try live matching");
    }
    if (!enabled) return;
    // On narrow phones the Space's nested frame can be smaller than a passenger card.
    if (passenger && window.self !== window.top) {
      const prompt = node("section", "ts-open-app", "");
      const open = node("a", "ts-save", "Open full screen ↗");
      open.href = "passenger.html?live=space";
      open.target = "_blank";
      open.rel = "noopener";
      prompt.append(node("strong", "", "TravelSathi"), node("p", "", "Try Param 2 with your own words. No key needed."), open);
      document.body.prepend(prompt);
    }
    const host = document.querySelector(".ticket, .dtop");
    const control = button("", "ts-source", choose);
    control.setAttribute("aria-haspopup", "dialog");
    if (passenger && host) {
      host.append(control);
      new MutationObserver(() => showSource(control)).observe(document.documentElement, {
        attributes: true, attributeFilter: ["lang"],
      });
    }
    else if (host) host.after(control);
    refresh();
    if (provider === "space") index().catch(() => T.live.fail());
    if (params.has("live")) {
      const url = new URL(location.href);
      url.searchParams.delete("live");
      history.replaceState(history.state, "", url);
    }
    if (params.has("connect")) {
      const url = new URL(location.href);
      url.searchParams.delete("connect");
      history.replaceState(history.state, "", url);
      choose();
    }
  });
  window.addEventListener("pagehide", () => {
    if (provider === "api") select("replay");
    previous = null;
    document.querySelector(".ts-provider")?.close();
  });
})();
