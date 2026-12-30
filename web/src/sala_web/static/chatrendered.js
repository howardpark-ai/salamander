/* The chat view's report of what it put on a visible screen (server side: chatrendered.py, the delivered log `sala chat log` reads).
   A message counts as rendered only when it sits in the chat view's DOM, is laid out and in view (at least half of it, or, when it is taller, half the screen or half the
   chat's pane where that is smaller, inside every scrolling box it sits in, sideways as well), not faded out (opacity under 0.1, its own or an ancestor's), not covered (the topmost element at a point of it
   is it), and the document is visible. Each such message is reported once for this page load, in a batch, a moment after it
   came into view (the wait also lets a reply that is still streaming settle). A hidden tab reports nothing and what is drawn while it is hidden is looked at
   when the tab shows; what was seen is sent when the tab hides or closes. The same code runs at 390 px and at 1280 px: it reads the DOM and the boxes the
   browser laid out, never a width. It takes nothing from app.js: the chat view is the one the body marks (body.chat-session), the thread is #chat, the
   strip's "On it" rows are #chat-strip .back-row (the line they were drawn from is row.line).
   The look is by geometry, on the page's own events and a short self-re-arming timeout (only while the chat view is open and visible), not by IntersectionObserver: that one is driven by painted frames, which a page the
   browser throttles (a web view, a window behind another) does not always get, and "in view" has to be answered then too. */
(() => {
  "use strict";
  const ENDPOINT = "api/chat/rendered", WAIT = 1500, EVERY = 600, IDLE = 2000, BATCH = 50, MAX_TRIES = 3, MIN_OPACITY = 0.1;
  const reported = new Set();   // keys of what this page load has already sent (or queued): one report per message per load
  const queue = new Map();      // key -> { key, id, kind, text, at, node, tries }: seen in view, not sent yet
  const last = { status: 0, items: 0 };   // the answer to the last report: for the tests
  let timer = 0, sending = false, looking = 0;

  const visible = () => document.visibilityState === "visible";
  const inChatView = () => document.body.classList.contains("chat-session");
  // cut at 400 code points (as the server counts), never inside a surrogate pair; a lone surrogate the page's own text holds becomes U+FFFD
  const clean = (t) => Array.from(String(t || "").replace(/\s+/g, " ").trim()).slice(0, 400).join("")
    .replace(/[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/g, "�");

  /* what the node is: its kind, its key (the same for the same message on any load) and its text; null for what is not a message of the chat (a kept-back
     line, a message that is only tool calls, a row with no time). The text is read only when asked for: it is the costly part. */
  function describe(n, withText) {
    if (n.matches(".back-row")) {
      const m = n.line;
      if (!m || !Number.isInteger(m.at) || m.at <= 0 || typeof m.text !== "string") return null;
      const text = clean(m.text);
      return { kind: "row", at: m.at, text, key: "row:" + m.at + ":" + text };
    }
    if (!n.matches(".msg[data-uuid]") || n.classList.contains("kept") || n.classList.contains("tools-only")) return null;
    const kind = n.classList.contains("assistant") ? "assistant" : n.classList.contains("user") ? "user" : "";
    if (!kind) return null;
    const part = withText ? n.querySelector(".md, .bubble") : null;
    return { kind, id: n.dataset.uuid, text: withText ? clean((part || n).textContent) : "", key: kind + ":" + n.dataset.uuid };
  }

  /* whether enough of the node is on the screen: its box cut by the window and by every ancestor that clips (a scrolling or hidden overflow), on both
     axes (a pane shifted sideways out of the window is not shown); not faded out (its own opacity times its ancestors', under MIN_OPACITY is not shown);
     and not covered: at one of three points inside the part in view (near its top, its middle, near its bottom) the topmost element is the node, one of
     its descendants, or an ancestor within the chat view (a full-screen layer over it is none of these) */
  function shown(n) {
    if (!n.isConnected || n.getClientRects().length === 0) return false;
    const r = n.getBoundingClientRect();
    let left = Math.max(r.left, 0), right = Math.min(r.right, innerWidth);
    let top = Math.max(r.top, 0), bottom = Math.min(r.bottom, innerHeight);
    let opacity = 1;
    for (let p = n; p; p = p.parentElement) {
      const o = getComputedStyle(p);
      opacity *= parseFloat(o.opacity);
      if (p === n || p === document.documentElement) continue;
      if (o.visibility === "hidden" || o.display === "none") return false;
      if (/(auto|scroll|hidden|clip)/.test(o.overflowY) || /(auto|scroll|hidden|clip)/.test(o.overflowX)) {
        const b = p.getBoundingClientRect();
        if (/(auto|scroll|hidden|clip)/.test(o.overflowY)) { top = Math.max(top, b.top); bottom = Math.min(bottom, b.bottom); }
        if (/(auto|scroll|hidden|clip)/.test(o.overflowX)) { left = Math.max(left, b.left); right = Math.min(right, b.right); }
      }
    }
    if (!(opacity >= MIN_OPACITY)) return false;
    const high = bottom - top, wide = right - left, pane = n.closest("#chat-pane"), room = pane ? Math.min(innerHeight, pane.clientHeight) : innerHeight;   // a tall reply in a low pane is seen too
    if (!(high > 0 && wide > 0)) return false;
    if (!((high / Math.max(r.height, 1) >= 0.5 || high >= room * 0.5) && (wide / Math.max(r.width, 1) >= 0.5 || wide >= innerWidth * 0.5))) return false;
    const x = Math.min(Math.max(left + wide / 2, 0), innerWidth - 1), edge = Math.min(2, high / 2);
    return [top + edge, top + high / 2, bottom - edge].some((y) => {
      const e = document.elementFromPoint(x, Math.min(Math.max(y, 0), innerHeight - 1));
      return !!e && (n.contains(e) || (e.contains(n) && !!e.closest("#chat, #chat-strip")));
    });
  }

  function look() {
    looking = 0;
    if (!visible() || !inChatView()) return;
    for (const n of document.querySelectorAll("#chat > .msg[data-uuid], #chat-strip .back-row")) {
      const d = describe(n, false);
      if (!d || reported.has(d.key) || !shown(n)) continue;
      const full = describe(n, true);
      reported.add(full.key);
      queue.set(full.key, { ...full, node: n, tries: 0 });
    }
    if (queue.size && !timer) timer = setTimeout(flush, WAIT);
  }

  function later() {
    if (!looking) looking = setTimeout(look, 80);   // a scroll, a draw or a resize is looked at once it has settled
  }

  /* the short safety net: a timeout that re-arms itself (never a repeating interval: no standing short one on any page). It looks every EVERY ms only while the
     chat view is open and the tab is visible; otherwise it re-arms slowly, and the visibilitychange handler looks at once when the tab shows. */
  function tick() {
    const on = inChatView() && visible();
    if (on) later();
    setTimeout(tick, on ? EVERY : IDLE);
  }

  function body(items) {
    return JSON.stringify({ items: items.map((q) => {
      const live = q.node && q.node.isConnected ? describe(q.node, true) : null;   // the text as it stands now (a streaming reply has settled), else as it was seen
      const text = live && live.key === q.key ? live.text : q.text;
      return q.kind === "row" ? { kind: "row", at: q.at, text } : { kind: q.kind, id: q.id, text };
    }) });
  }

  async function flush(leaving) {
    clearTimeout(timer);
    timer = 0;
    if (sending && leaving !== true) { timer = setTimeout(flush, WAIT); return; }
    const items = [...queue.values()].slice(0, BATCH);
    if (!items.length) return;
    for (const q of items) queue.delete(q.key);
    sending = true;
    let ok = false;
    try {
      const r = await fetch(ENDPOINT, /** @type {RequestInit} */ ({
        method: "POST", headers: { "Content-Type": "application/json" },
        body: body(items), keepalive: true, poll: true }));
      last.status = r.status; last.items = items.length;
      ok = r.ok || (r.status >= 400 && r.status < 500 && r.status !== 429);   // a refusal that repeating cannot change is not repeated
    } catch (e) { ok = false; }
    sending = false;
    if (ok && items.some((q) => q.kind === "assistant")) document.dispatchEvent(new Event("sala:rendered"));   // a promise may have closed on it: the rows are read again (app.js)
    if (!ok) {
      for (const q of items) {
        if (++q.tries < MAX_TRIES) queue.set(q.key, q); else reported.delete(q.key);   // given up: it may be reported again when it next comes into view
      }
    }
    if (queue.size && leaving !== true && !timer) timer = setTimeout(flush, WAIT);
  }

  function start() {
    if (!window.fetch) return;
    new MutationObserver(later).observe(document.body, { childList: true, subtree: true });
    addEventListener("scroll", later, { capture: true, passive: true });
    addEventListener("resize", later, { passive: true });
    document.addEventListener("visibilitychange", () => {
      if (!visible()) { if (queue.size) flush(true); }   // what was seen goes out now (the tab may be closed next); nothing is looked at while hidden
      else later();
    });
    addEventListener("pagehide", () => { if (queue.size) flush(true); });
    tick();
    later();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
  window.SalaChatRendered = { flush: () => flush(false), look, pending: () => queue.size, last };   // for the tests
})();
