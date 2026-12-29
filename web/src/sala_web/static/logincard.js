/* The login card (docs/stuck-question-recovery.md, *A login card*): a session whose pane waits on Claude Code's sign-in screen gets a card under its conversation with ONE
   big button. The page asks api/s/<pid>/logincard (the server reads the card the watch made: its state and expiry, never the link). The button asks api/s/<pid>/logincard/open,
   which hands the link out ONCE; the page opens it in a tab of its own and holds it in no variable that outlives that click, no attribute and no text on the page. Then the card
   asks for the code the sign-in page shows: it goes to api/s/<pid>/logincard/code, is typed into the pane once on the server and is kept nowhere (the field is cleared at once).
   The card follows the state the server reads: open, opened, typed, done, expired (its button asks for a new link). Words are set as text, never as HTML.
   Off unless SALA_LOGIN_CARD is on: the server then answers no card. */
(function () {
  const POLL_MS = 3000, DONE_SHOW_MS = 8000;
  const cur = { pid: null, timer: null, run: 0, sig: "", node: null, busy: false, doneAt: 0 };
  const mk = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; return n; };
  const why = (w) => (w === "used" ? tl("app.login.why.used") : w === "expired" ? tl("app.login.why.expired") : w === "stale" ? tl("app.login.why.stale")
    : w === "gone" ? tl("app.login.why.gone") : w === "badcode" ? tl("app.login.why.badcode") : tl("app.login.why.other"));

  async function call(verb, body) {
    const r = await fetch(`api/s/${cur.pid}/logincard/${verb}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
    const d = await r.json().catch(() => ({}));
    return { ok: r.ok && d.ok, d };
  }

  function note(node, text) { const n = node.querySelector(".lc-note"); if (n) n.textContent = text || ""; }

  async function openLink(node, btn) {
    if (cur.busy) return;
    cur.busy = true; btn.disabled = true;
    const tab = window.open("about:blank", "_blank");   // opened inside the tap, so a phone's pop-up rule lets it; the link is put in after the answer
    let res;
    try { res = await call("open"); } catch { res = { ok: false, d: {} }; }
    cur.busy = false;
    if (res.ok && res.d.url && tab) { try { tab.opener = null; } catch { /* a browser that forbids it */ } tab.location.replace(res.d.url); }
    else { if (tab) tab.close(); btn.disabled = false; note(node, tl("app.login.fail", { why: why(res.d && res.d.reason) })); }
    res = null;
    poll();
  }

  async function sendCode(node, input, btn) {
    const code = input.value.trim();
    if (!code || cur.busy) return;
    cur.busy = true; btn.disabled = true; input.value = ""; input.disabled = true;   // the code leaves the field the moment it is sent
    let res;
    try { res = await call("code", { code }); } catch { res = { ok: false, d: {} }; }
    cur.busy = false;
    if (!res.ok) { btn.disabled = false; input.disabled = false; note(node, tl("app.login.fail", { why: why(res.d && res.d.reason) })); }
    poll();
  }

  async function renew(node, btn) {
    if (cur.busy) return;
    cur.busy = true; btn.disabled = true;
    let res;
    try { res = await call("rearm"); } catch { res = { ok: false, d: {} }; }
    cur.busy = false;
    if (!res.ok) { btn.disabled = false; note(node, tl("app.login.fail", { why: why(res.d && res.d.reason) })); }
    poll();
  }

  function draw(card) {
    const node = mk("div", "q-card lc-card");
    node.setAttribute("role", "group");
    node.setAttribute("aria-label", tl("app.login.title"));
    node.append(mk("div", "q-title", tl("app.login.title")));
    if (card.state === "open") {
      node.append(mk("div", "q-hint", tl("app.login.body")));
      const big = mk("button", "q-send lc-big", tl("app.login.open")); big.type = "button";
      big.addEventListener("click", () => openLink(node, big));
      node.append(big);
    } else if (card.state === "opened") {
      node.append(mk("div", "q-hint", tl("app.login.codeLabel")));
      const input = mk("input", "lc-code"); input.type = "password"; input.autocomplete = "off"; input.spellcheck = false; input.setAttribute("autocapitalize", "off");
      input.setAttribute("aria-label", tl("app.login.codeLabel"));
      const send = mk("button", "q-send", tl("app.login.send")); send.type = "button";
      send.addEventListener("click", () => sendCode(node, input, send));
      input.addEventListener("keydown", (e) => { if (e.key === "Enter") sendCode(node, input, send); });
      const again = mk("button", "q-send", tl("app.login.renew")); again.type = "button";   // a link whose answer never arrived is asked for again
      again.addEventListener("click", () => renew(node, again));
      node.append(input, send, mk("div", "q-hint", tl("app.login.hint")), again);
    } else if (card.state === "typed") {
      node.append(mk("div", "q-hint", tl("app.login.typed")));
    } else if (card.state === "done") {
      node.append(mk("div", "q-hint", tl("app.login.done")));
    } else if (card.state === "expired") {
      node.append(mk("div", "q-hint", tl("app.login.expired")));
      const again = mk("button", "q-send lc-big", tl("app.login.renew")); again.type = "button";
      again.addEventListener("click", () => renew(node, again));
      node.append(again);
    }
    node.append(mk("div", "q-hint lc-note"));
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
    if (card.state !== cur.sig || !cur.node) {
      cur.sig = card.state;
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
    const done = window.SalaLive?.reading?.("logincard");
    try { const r = await fetch(`api/s/${pid}/logincard`, { cache: "no-store" }); if (r.ok) d = await r.json(); } catch { /* the next poll tries again */ }
    if (run !== cur.run || cur.busy) return true;
    if (!d) return false;
    show(d.card || null);
    done?.();
  }
  // the route's answer the page's stream brought
  function take(d) { if (cur.pid != null && !cur.busy) show(d.card || null); }

  function stop() { clearInterval(cur.timer); cur.timer = null; cur.pid = null; cur.run++; show(null); }

  // called with the selected session whenever its status may have changed (app.js updateInflight, beside SalaQuestionCard.sync): a live session is asked every few seconds
  function sync(s) {
    if (!s || !(s.pid > 0) || s.host) { if (cur.pid != null) stop(); return; }
    if (cur.pid === s.pid) { if (cur.node) place(cur.node); return; }
    stop();
    cur.pid = s.pid;
    cur.timer = setInterval(() => { if (!document.hidden && !window.SalaLive?.serving()) poll(); }, POLL_MS);   // an open stream says when to read (app.js)
    poll();
  }

  window.SalaLoginCard = { sync, poll, take };
})();
