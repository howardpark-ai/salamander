"use strict";
/* A page's one stream (GET /api/stream, routes_stream.py), in place of the page's timers. While serving() says it is up the timers that
   stand for its topics do nothing; with it down they run as they always did. A `changed {topic}` event calls what on(topic, fn) registered, and
   that reads the topic's own route, or takes the `doc` the event carries (fn's argument). A hidden page holds no stream; a shown one opens a new one, which says every watched topic again.

   source(url) is an EventSource to the rest of the page: addEventListener, close and readyState. It differs in that it connects again by itself,
   after a silence as well as after an error. */
(() => {
  const PAGE = Math.random().toString(36).slice(2) + Date.now().toString(36);   // the presence id: v3-push.js posts under it
  const EVENTS = ["version", "reset", "append", "live", "status", "outbox", "gone", "changed", "ping", "bye"];
  const SILENT_MS = 45000, FIRST_MS = 1000, MOST_MS = 60000;
  const RETRY_MS = [1000, 2000, 4000, 8000, 16000, 30000];   // a handler whose read failed; the last one repeats
  const streams = new Set(), topics = new Map();

  function on(topic, fn) {
    if (!topics.has(topic)) topics.set(topic, { fns: [], busy: false, again: false, tries: 0, timer: 0 });
    topics.get(topic).fns.push(fn);
  }
  // one read of a topic at a time; a word that comes during it asks for one more. A hidden page reads nothing, whether or not its stream has
  // closed yet: the stream it opens when shown says every watched topic again
  async function run(t) {
    clearTimeout(t.timer);
    if (document.hidden) return;
    if (t.busy) { t.again = true; return; }
    t.busy = true;
    let ok = true;
    for (const fn of t.fns) {
      try { if ((await fn(t.doc)) === false) ok = false; } catch { ok = false; }
    }
    t.busy = false;
    if (t.again) { t.again = false; run(t); return; }
    if (ok) return;
    const wait = RETRY_MS[Math.min(t.tries++, RETRY_MS.length - 1)];
    t.timer = setTimeout(() => run(t), wait);
  }
  function changed(e) {
    let d, t;
    try { d = JSON.parse(e.data); t = topics.get(d.topic); } catch { return; }
    if (t) { t.tries = 0; t.doc = d.doc; run(t); }
  }

  // `reopen`: an answer that is no stream (the browser gives up) is asked again here; without it the source reads CLOSED and its owner decides
  function source(url, { reopen = false } = {}) {
    const at = url + (url.includes("?") ? "&" : "?") + "page=" + PAGE;
    const heard = new Map();
    let es = null, closed = false, ending = false, between = false, delay = FIRST_MS, quiet = 0, retry = 0;
    const emit = (name, e) => { for (const fn of heard.get(name) || []) fn(e); };
    const drop = () => {
      clearTimeout(quiet); clearTimeout(retry);
      if (es) es.close();
      es = null; ending = between = false;
    };
    // the server pings, so a stream that says nothing this long is dead: a proxy or a sleeping radio can lose one without an error
    const hear = () => { clearTimeout(quiet); quiet = setTimeout(connect, SILENT_MS); };
    function connect() {
      drop();
      if (closed || document.hidden) return;
      const s = es = new EventSource(at);
      hear();
      s.addEventListener("open", (e) => { if (s !== es) return; between = false; delay = FIRST_MS; hear(); emit("open", e); });
      for (const name of EVENTS) {
        s.addEventListener(name, (e) => {
          if (s !== es) return;
          hear();
          if (name === "bye") ending = true;
          if (name === "changed") changed(e);
          emit(name, e);
        });
      }
      s.addEventListener("error", (e) => { if (s === es) failed(e); });
    }
    function failed(e) {
      // the end the server announced with "bye": the browser connects again by itself and sends the last id, so only what changed comes
      if (ending && es.readyState === EventSource.CONNECTING) { ending = false; between = true; return; }
      const gaveUp = es.readyState === EventSource.CLOSED;   // the answer was no stream: the sign-in ended, the session is gone, the server is down
      drop();
      if (gaveUp && !reopen) { closed = true; streams.delete(api); emit("error", e); return; }
      if (gaveUp) window.SalaSignin?.check();
      retry = setTimeout(connect, delay * (1 + Math.random() / 4));
      delay = Math.min(delay * 2, MOST_MS);
      emit("error", e);
    }
    const api = {
      addEventListener(name, fn) { if (!heard.has(name)) heard.set(name, []); heard.get(name).push(fn); },
      dispatchEvent(e) { emit(e.type, e); return true; },
      close() { closed = true; drop(); streams.delete(api); },
      get readyState() { return closed ? EventSource.CLOSED : es ? es.readyState : EventSource.CONNECTING; },
      up: () => !!es && (ending || between || es.readyState === EventSource.OPEN),
      park: drop,
      wake: () => { if (!es) { delay = FIRST_MS; connect(); } },
      renew: () => { delay = FIRST_MS; connect(); },
    };
    streams.add(api);
    connect();
    return api;
  }

  const each = (what) => { for (const s of [...streams]) s[what](); };
  document.addEventListener("visibilitychange", () => each(document.hidden ? "park" : "wake"));
  window.addEventListener("pagehide", () => each("park"));
  window.addEventListener("pageshow", (e) => { if (e.persisted) each("wake"); });
  window.addEventListener("online", () => each("renew"));   // the network is back, maybe another one: what was open may be dead

  window.SalaLive = { page: PAGE, on, source, serving: () => [...streams].some((s) => s.up()) };
})();
