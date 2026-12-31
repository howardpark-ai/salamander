/* The usage card (docs/stuck-question-recovery.md, *A usage card*): a session that stopped on its usage limit gets a card under its conversation that says, in plain words, what
   happened, when it works again (in KST, from the reset time the server read from the session's transcript) and the one safe step: wait, or look at the usage page. The page asks
   api/s/<pid>/usagecard every few seconds; the answer is a state and a few facts (the limit, the reset time as epoch seconds), never the text of the transcript. The only button is a link
   to the usage page that opens in a tab of its own (noopener). The card turns to done when the server sees the session working again. Words are set as text, never as HTML.
   Off unless SALA_USAGE_CARD is on: the server then answers no card. */
(function () {
  const POLL_MS = 5000, DONE_SHOW_MS = 8000, USAGE_URL = "https://claude.ai/settings/usage";
  const cur = { pid: null, timer: null, run: 0, sig: "", node: null, doneAt: 0 };
  const mk = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; return n; };

  // an epoch second in KST, in the page's language: "Wed, Jan 7, 14:00 KST"
  function kstWhen(sec) {
    const loc = typeof SalaI18n.locale === "function" ? SalaI18n.locale() : SalaI18n.locale;
    const t = new Intl.DateTimeFormat(loc, { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: "Asia/Seoul" }).format(new Date(sec * 1000));
    return t + " KST";
  }

  function when(card) {
    if (!card.resetsAt) return tl("app.usage.resetUnknown");
    return card.passed ? tl("app.usage.resetPassed", { when: kstWhen(card.resetsAt) }) : tl("app.usage.resets", { when: kstWhen(card.resetsAt) });
  }

  function draw(card) {
    const node = mk("div", "q-card lc-card uc-card");
    node.setAttribute("role", "group");
    node.setAttribute("aria-label", tl("app.usage.title"));
    node.append(mk("div", "q-title", tl("app.usage.title")));
    if (card.state === "limit") {
      const limit = card.limit === "five_hour" ? tl("app.usage.limit.five") : card.limit === "week" ? tl("app.usage.limit.week") : tl("app.usage.limit.other");
      node.append(mk("div", "q-hint", tl("app.usage.body", { limit })));
      node.append(mk("div", "q-hint", when(card)));
      node.append(mk("div", "q-hint", tl("app.usage.next")));
      const a = mk("a", "q-send lc-big", tl("app.usage.open"));
      a.href = USAGE_URL; a.target = "_blank"; a.rel = "noopener noreferrer";
      node.append(a);
    } else if (card.state === "done") {
      node.append(mk("div", "q-hint", tl("app.usage.done")));
    }
    return node;
  }

  function place(node) {
    const box = document.getElementById("v3-choice") || document.getElementById("chat");
    if (box && node.parentNode !== box) box.append(node);
  }

  function show(card) {
    if (card && card.state === "done") {
      if (!cur.doneAt) {
        cur.doneAt = Date.now();
        const run = cur.run, shown = card;   // it goes after DONE_SHOW_MS with no further read
        setTimeout(() => { if (run === cur.run && cur.doneAt) show(shown); }, DONE_SHOW_MS + 100);
      }
      if (Date.now() - cur.doneAt > DONE_SHOW_MS) card = null;
    } else cur.doneAt = 0;
    if (!card) { if (cur.node) { cur.node.remove(); cur.node = null; } cur.sig = ""; return; }
    const sig = JSON.stringify([card.state, card.limit, card.resetsAt, card.passed]);
    if (sig !== cur.sig || !cur.node) {
      cur.sig = sig;
      const node = draw(card);
      if (cur.node) cur.node.replaceWith(node);
      cur.node = node;
    }
    place(cur.node);
  }

  async function poll() {
    const run = cur.run, pid = cur.pid;
    if (pid == null) return true;
    let d = null;
    const done = window.SalaLive?.reading?.("usagecard");
    try { const r = await fetch(`api/s/${pid}/usagecard`, { cache: "no-store" }); if (r.ok) d = await r.json(); } catch { /* the next poll tries again */ }
    if (run !== cur.run) return true;
    if (!d) return false;
    show(d.card || null);
    done?.();
  }
  // the route's answer the page's stream brought
  function take(d) { if (cur.pid != null) show(d.card || null); }

  function stop() { clearInterval(cur.timer); cur.timer = null; cur.pid = null; cur.run++; cur.doneAt = 0; show(null); }

  // called with the selected session whenever its status may have changed (app.js updateInflight, beside SalaLoginCard.sync): a live session is asked every few seconds
  function sync(s) {
    if (!s || !(s.pid > 0) || s.host) { if (cur.pid != null) stop(); return; }
    if (cur.pid === s.pid) { if (cur.node) place(cur.node); return; }
    stop();
    cur.pid = s.pid;
    cur.timer = setInterval(() => { if (!document.hidden && !window.SalaLive?.serving()) poll(); }, POLL_MS);   // an open stream says when to read (app.js)
    poll();
  }

  window.SalaUsageCard = { sync, poll, take };
})();
