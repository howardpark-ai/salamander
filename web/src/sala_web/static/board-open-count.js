"use strict";
/* The Board group's open-items count: ONE small reader, and every board address the group uses, in one place (ADDR below).

   count() resolves to { mine, board } (what waits on the owner, and the board server's own name, "" where the feed names none; the feed's other numbers are not used) read from the board's signed-in count feed, or null when there is none to show: the board is not on this page's own origin (a
   fetch there would carry no sign-in), the feed does not answer, or its answer has no whole `mine`, or is no JSON. A caller never turns null into a zero. The answer (or the
   failure) is kept for 30 s, so the rail and the drawer, which ask together, make one request. count(true) keeps it 1 s only: the chat
   screen's stream said something changed (live.js).

   The feed's address is built by SalaAddress (address.js board.at): never by hand here. setFeed(url) swaps in a full address (a test's stub); setFeed(null) goes back. */
(function () {
  // THE addresses: the board's open-items page, its signed-in count feed, its closed list, its projects and its audits. When the canvas list ships, its path is added here and the
  // greyed row of the Board group (v3-rail.js BOARD) is given it in the same change.
  const ADDR = { feed: "/open-counts.json", open: "/open", closed: "/closed", projects: "/projects", audits: "/audits" };
  const KEEP_MS = 30000;
  let stub = null, kept = null;   // kept: { at, value, key }

  const whole = (n) => Number.isInteger(n) && n >= 0;
  function feedUrl() {
    if (stub) return stub;
    const a = window.SalaAddress;
    return a && a.board && a.board.at ? a.board.at(ADDR.feed) : null;
  }
  async function read(url) {
    try {
      const r = await fetch(url, { credentials: "same-origin", headers: { accept: "application/json" } });
      if (!r.ok) return null;
      const d = await r.json();
      return d && whole(d.mine) ? { mine: d.mine, board: typeof d.board === "string" ? d.board : "" } : null;
    } catch { return null; }
  }
  function count(changed) {
    const url = feedUrl();
    if (!url) return Promise.resolve(null);
    if (kept && kept.key === url && Date.now() - kept.at < (changed ? 1000 : KEEP_MS)) return kept.value;
    const value = read(url);
    kept = { at: Date.now(), value, key: url };
    return value;
  }
  function setFeed(url) { stub = url || null; kept = null; document.dispatchEvent(new Event("sala-board-open")); }   // the rail repaints on it

  function fresh() { kept = null; document.dispatchEvent(new Event("sala-board-open")); }   // asked for again now (a pull to refresh)

  window.SalaBoardOpen = { ADDR, count, fresh, setFeed, KEEP_MS };
})();
