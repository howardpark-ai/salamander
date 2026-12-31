"use strict";
/* Pull to refresh, for touch: ONE behavior of the page's frame, for every view the main column shows and the sidebar's list (the phone's drawer). The shell's document
   never scrolls, so neither the browser nor the app's web view has a pull of its own here.

   The platform's way (Android's, and the browser's): a downward drag that starts with the list at its top moves a round indicator at half the finger's distance;
   let go past 80 px of it and the data is read again, let go before and nothing happens. Only a drag that is downward from its first move is taken (and only then is
   the browser's own scroll cancelled), so scrolling, a sideways swipe and a tap are the browser's as before. The app itself is never loaded again.

   What a refresh reads is PANES below, one row for every pane of the main column (#main > .pane); a pane with no row does not pull, and web/tests/test_pull_refresh_ui.py
   fails on a pane or an address that it neither walks nor names as an exception. Besides the panes: the sidebar (the counts, the marks, the session list and the version
   rows; the drawer stays open), the two lists of the chat strip (the chat's marks), and a board page in the frame. A Board page that holds something typed or
   picked and not sent, or has an item's sheet open, is left as it is, and the indicator says so: the board's own live update keeps it current meanwhile. */
(function () {
  const THRESHOLD = 80, RESIST = 0.5, MAX = 120, MIN_SPIN_MS = 500, SAY_MS = 1200;
  const $ = (id) => document.getElementById(id);
  const t = (key) => (typeof tl === "function" ? tl(key) : key);
  const TYPED = 'input, textarea, select, [contenteditable]:not([contenteditable="false"]), [draggable="true"]';

  const dot = document.createElement("div");
  dot.id = "v3-pull";
  dot.hidden = true;
  dot.setAttribute("role", "status");
  dot.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true">' +
    '<path class="arrow" d="M20 12a8 8 0 1 1-2.34-5.66M20 3v5h-5"/>' +
    '<path class="kept" d="M6 11h12v9H6zM9 11V8a3 3 0 0 1 6 0v3"/>' +
    '<path class="failed" d="M12 6v8M12 18v.5"/></svg>';
  document.body.appendChild(dot);

  let g = null, running = false;   // g: the touch under way { x, y, at, pulling, d }

  function show(at, d, state) {
    const r = at.box.getBoundingClientRect();
    dot.hidden = false;
    dot.dataset.state = state;
    dot.style.left = (r.left + r.width / 2) + "px";
    dot.style.top = Math.max(r.top, 0) + "px";
    dot.style.setProperty("--pull", Math.min(d, MAX) + "px");
    dot.style.setProperty("--turn", Math.round((d / THRESHOLD) * 270) + "deg");
    dot.classList.toggle("ready", state === "pull" && d >= THRESHOLD);
  }
  function hide() {
    dot.hidden = true;
    dot.removeAttribute("aria-label");
    dot.classList.remove("ready");
  }

  // something typed or picked in `root` and not sent, or an item's sheet open over it: a page read again would lose it
  function unsent(root, win) {
    try { if (win.ssBrief && win.ssBrief.draft()) return true; } catch { return true; }
    if (root.querySelector("#brief:not([hidden]), .attach-chips .chip")) return true;
    for (const el of root.querySelectorAll("input, textarea")) {
      if (/^(hidden|submit|button|reset|image)$/.test(el.type)) continue;
      if (el.type === "checkbox" || el.type === "radio") { if (el.checked !== el.defaultChecked) return true; }
      else if (el.value !== el.defaultValue) return true;
    }
    for (const el of root.querySelectorAll("select")) {
      const def = Array.from(el.options).findIndex((o) => o.defaultSelected);
      if (!el.multiple && el.selectedIndex !== Math.max(def, 0)) return true;
      if (el.multiple && Array.from(el.options).some((o) => o.selected !== o.defaultSelected)) return true;
    }
    return Array.from(root.querySelectorAll('[contenteditable]:not([contenteditable="false"])')).some((el) => el.textContent.trim() !== "");
  }

  // the pane reads what its open page shows
  function readOverview() {
    const tab = $("overview-pane").dataset.tab;
    return tab === "machines" ? machines.reload() : tab === "usage" ? Promise.all([usage.reload(), overview.refresh()]) : overview.refresh();   // Usage analysis and the Overview: the lane cards above are read too
  }
  // the New session page: the lanes, models and projects it offers. What was typed and picked stays
  function readNew() {
    return Promise.all([nsLoadOptions(true), document.body.classList.contains("side-mode") ? sdFillLists() : nsLoadProjects(), loadSessions(), loadBoard()]);
  }
  // Not in PANES, on purpose: #chat-pane (a drag down there scrolls to older messages, which load by themselves), and #terminal-pane and #termpage-pane (a live
  // terminal in a frame of its own, where a drag is the terminal's scrollback).
  // pane id -> what a pull there reads; null: nothing to pull there now
  const PANES = {
    "overview-pane": () => readOverview,
    "jobs-pane": () => jobsPage.reload,
    "search-pane": () => search.reload,
    "harness-pane": () => harness.reload,
    "new-pane": () => readNew,
    "board-pane": () => (document.body.classList.contains("board-fragment") ? refreshFragment : null),   // a framed page: listenFrame
  };

  async function refreshPanel() {
    if (window.SalaBoardOpen) SalaBoardOpen.fresh();   // the open count is kept 30 s: asked for again
    await Promise.allSettled([loadSessions(), loadBoard(), loadChatMarks(), checkVersion()]);
    return "done";
  }
  async function refreshFragment() {
    const h = $("board-fragment");
    return SalaBoardFragment.reload(() => unsent(h, window));
  }
  async function refreshFrame() {
    const f = $("board-frame"), w = f.contentWindow;
    if (unsent(w.document.documentElement, w)) return "kept";
    await new Promise((done) => {
      const end = () => { clearTimeout(timer); f.removeEventListener("load", end); done(); };
      const timer = setTimeout(end, 15000);
      f.addEventListener("load", end);
      w.location.reload();
    });
    return "done";
  }

  async function refresh(at) {
    running = true;
    show(at, THRESHOLD, "run");
    dot.setAttribute("aria-label", t("v3.pull.refreshing"));
    const began = Date.now();
    let result = "failed";
    try {
      const said = navigator.onLine ? await at.read() : "failed";   // a pane's read says nothing: it is read
      result = said === "kept" || said === "failed" ? said : "done";
    } catch { /* said below */ }
    if (result === "done") {
      await new Promise((r) => setTimeout(r, Math.max(0, MIN_SPIN_MS - (Date.now() - began))));
    } else {
      show(at, THRESHOLD, result);
      dot.setAttribute("aria-label", t(result === "kept" ? "v3.pull.kept" : "v3.pull.failed"));
      await new Promise((r) => setTimeout(r, SAY_MS));
    }
    hide();
    running = false;
  }

  // every box from the touched element up to the list is at its top, and none of them is a sheet or takes the drag itself
  function fromTop(target, box) {
    const win = box.ownerDocument.defaultView;
    for (let el = target; el; el = el.parentElement) {
      if (el.scrollTop > 0) return false;
      if (el === box) return true;
      const s = win.getComputedStyle(el);
      if (s.position === "fixed" || s.touchAction === "none") return false;
    }
    return false;
  }

  // what a touch in the shell's own document would pull
  function surface(target) {
    const side = $("v3-side-scroll");
    if (side && side.contains(target)) return { box: side, read: refreshPanel };
    const list = target.closest("#chat-strip-wait .wait, #chat-wait-band .wait");
    if (list) return { box: list, read: loadChatMarks };
    const pane = target.closest("#main > .pane");
    const read = pane && PANES[pane.id] && PANES[pane.id]();
    return read ? { box: pane, read } : null;
  }

  function start(e, find) {
    g = null;
    if (running || e.touches.length !== 1) { if (!running) hide(); return; }
    const target = e.target.nodeType === 1 ? e.target : e.target.parentElement;
    if (!target || target.closest(TYPED)) return;
    const at = find(target);
    if (!at || !fromTop(target, at.scroller || at.box)) return;
    g = { x: e.touches[0].clientX, y: e.touches[0].clientY, at, pulling: false, d: 0 };
  }
  function move(e) {
    if (!g) return;
    if (e.touches.length !== 1) { cancel(); return; }
    const dx = e.touches[0].clientX - g.x, dy = e.touches[0].clientY - g.y;
    if (!g.pulling) {
      if (!dx && !dy) return;
      if (dy <= Math.abs(dx) || !e.cancelable) { g = null; return; }   // up, sideways, or already the browser's scroll
      g.pulling = true;
    }
    if (e.cancelable) e.preventDefault();
    g.d = Math.max(0, dy) * RESIST;
    show(g.at, g.d, "pull");
  }
  function end() {
    const was = g;
    g = null;
    if (!was || !was.pulling) return;
    if (was.d >= THRESHOLD) refresh(was.at); else hide();
  }
  function cancel() {
    const was = g;
    g = null;
    if (was && was.pulling) hide();
  }

  function listen(doc, find) {
    doc.addEventListener("touchstart", (e) => start(e, find), { passive: true });
    doc.addEventListener("touchmove", move, { passive: false });
    doc.addEventListener("touchend", end, { passive: true });
    doc.addEventListener("touchcancel", cancel, { passive: true });
  }
  // a non-passive touchmove only on the places that can pull: the chat's thread never waits on this script
  function listenShell() {
    for (const el of [$("sidebar"), $("chat-strip-wait"), $("chat-wait-band")]) if (el) listen(el, surface);
    for (const id of Object.keys(PANES)) { const el = $(id); if (el) { el.classList.add("v3-pulls"); listen(el, surface); } }
  }
  // the frame's document has its own touches; the indicator is drawn by the shell, over the frame
  function listenFrame() {
    const f = $("board-frame");
    if (!f) return;
    f.addEventListener("load", () => {
      let doc;
      try { doc = f.contentDocument; } catch { return; }
      if (!doc || !doc.body) return;
      doc.documentElement.style.overscrollBehaviorY = "contain";
      listen(doc, () => ({ box: f, scroller: doc.scrollingElement, read: refreshFrame }));
    });
  }
  listenShell();
  listenFrame();
})();
