/* The question a session waits on, drawn as a card with buttons at the end of the conversation (the session view and the chat session's view alike).
   While the selected session's status is "waiting" (every POLL_MS), or "idle", "busy" or unknown (every IDLE_POLL_MS; only a shown choice window is drawn), the page asks api/s/<pid>/dialog for what the pane shows (the server reads the
   screen: a question with choices, a permission dialog with its options, or nothing). A question that takes one answer is a button per option, one tap
   sends it. A question that takes several is a checkbox row per option and one Send (the button, and the hint that names it, read Next when the question is not the last one): the server sets the marks, moves to the row under the options (Submit, or Next) and presses it, and
   refuses when the screen does not read as asked. The free-text row of such a question has no button (a button cannot type). Cancel sends Escape.
   Every answer carries the words of the question it was made for, so a card that has gone stale answers nothing.
   While the card of a session on another machine (a VM) is shown, the composer answers it too (composed): the same
   post, the same words. The composer's words are tied to the question on screen when they were begun (typing):
   another one, or none, by the time of Send gets nothing.
   A page may draw the card in a box of its own instead of at the end of #chat: SalaQuestionCard.mount(() => box) (the page, v3-choice.js). The card, its
   polling and its answers are the same; only the place differs, and the thread is not scrolled to it.
   NO SIDEWAYS SCROLL: every box shrinks and every run of text breaks anywhere (dialogcard.css). Words are set as text, never as HTML. */
(function () {
  const POLL_MS = 2000;
  const IDLE_POLL_MS = 5000;   // a session that does not wait: a choice window (a picker, a trust window) may still be open in its pane
  let boxOf = null;   // (v3-choice.js): the box the card is drawn in, under the bar; null when no box is mounted (the end of #chat)
  const cur = { pid: null, name: "", host: "", mode: "", timer: null, card: null, sig: "",
    node: null, picks: new Set(), busy: false, run: 0, read: false, told: "", pushed: null };

  const kids = (n, ...c) => { for (const x of c) if (x != null) n.append(x); return n; };
  const mk = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; return n; };

  async function post(body) {
    const r = await fetch(`api/s/${cur.pid}/dialog`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const d = await r.json().catch(() => ({}));
    return { ok: r.ok && d.ok, status: r.status, d };
  }

  // why an answer did not go, by the server's code (its English is not shown); an answer with no code, such as a proxy's, by the status
  const CARD_WHY = {
    notLive: "app.st.card.why.notLive", noPane: "app.st.card.why.noPane", paneMoved: "app.st.card.why.paneMoved",
    noQuestion: "app.st.card.why.noQuestion", severalAnswers: "app.st.card.why.severalAnswers", notAnOption: "app.st.card.why.notAnOption",
    focusStuck: "app.st.card.why.focusStuck", oneAnswer: "app.st.card.why.oneAnswer", picksNotOptions: "app.st.card.why.picksNotOptions",
    windowOnlyClose: "app.st.card.why.windowOnlyClose",
    questionGone: "app.st.card.why.questionGone", choicesNotSet: "app.st.card.why.choicesNotSet", rowUnreachable: "app.st.card.why.rowUnreachable",
    tmux: "app.st.card.why.tmux", badText: "app.st.card.why.badText", noTextRow: "app.st.card.why.noTextRow",
    notSubmitted: "app.st.card.why.notSubmitted",
  };
  const whyNot = (status, d) => (d && Object.hasOwn(CARD_WHY, d.code) ? tl(CARD_WHY[d.code], { n: d.option })
    : !status ? tl("app.pend.noNet") : status === 404 ? tl("app.pend.notLive")
    : status === 409 ? tl("app.st.cardNotTaken") : tl("app.why.http", { status }));

  async function answer(body) {
    if (cur.busy || !cur.card) return false;
    const shut = cur.card.kind === "window";
    cur.busy = true;
    cur.node.classList.add("q-busy");
    for (const b of cur.node.querySelectorAll("button, input")) b.disabled = true;
    let res;
    try { res = await post({ expect: cur.card.text, ...body }); } catch { res = { ok: false, status: 0 }; }
    cur.busy = false;
    const said = !shut ? "app.st.cardSent" : res.d && res.d.other ? "app.st.windowOther" : "app.st.windowClosed";
    if (res.ok) setStatus(() => tl(said), "ok");
    else if (res.d && res.d.code === "windowStays") setStatus(() => tl("app.st.windowStays"), "error");
    else if (res.d && res.d.changed) setStatus(() => tl("app.st.cardChanged"), "error");
    else setStatus(() => tl("app.st.cardFail", { why: whyNot(res.status, res.d) }), "error");
    cur.sig = "";   // drawn again from what the pane shows now
    poll();
    setTimeout(poll, 700);
    return res.ok;
  }

  // the card that was on screen when the composer's words for a session were begun (null: none), by its pid; kept until
  // the box empties or they go
  const begun = new Map();
  // the owner changed the composer's text of session `s` (app.js): by hand, never a draft put back
  function typing(s, text) {
    if (!s?.host) return;
    if (!text.trim()) begun.delete(s.pid);
    else if (!begun.has(s.pid)) begun.set(s.pid, cur.pid === s.pid ? cur.card : null);
  }

  // The composer's words for the shown card of session `s`, when it is on another machine: a lone option number or
  // "esc" is that key, other words go into the question's "Type something" row where it has one. null: no card, neither
  // the shown one nor the one they were begun under, takes them, and they go the composer's usual way; else a promise
  // of whether the answer went. It goes only when the shown question is the one they were begun under: otherwise
  // nothing is sent, the words stay, and the shown one is read again
  function composed(s, text) {
    if (!s.host) return null;
    const card = cur.pid === s.pid ? cur.card : null, then = begun.get(s.pid), word = text.trim();
    const key = /^([1-9]|esc)$/i.test(word);
    // a window with no numbered options takes "esc" alone: other words go the usual way and wait for it to close
    const takes = (c) => !!c && (c.kind === "window" ? word.toLowerCase() === "esc" : key || !!c.free);
    if (!takes(card) && !takes(then)) return null;
    if (!card || !then || card.text !== then.text) {
      setStatus(() => tl("app.st.cardMoved"), "error");
      poll();
      return Promise.resolve(false);
    }
    // `marks`, never `picks`, beside `text`: a machine that does not know `text` then finds no key and no picks,
    // and types nothing
    const marks = () => [...cur.picks].sort((a, b) => a - b);
    const body = key ? { key: word.toLowerCase() }
      : card.kind === "multi" ? { text: word, marks: marks() } : { text: word };
    return answer(body).then((ok) => { if (ok) begun.delete(s.pid); return ok; });
  }

  // a window with no numbered options: its words and one button, Escape. Nothing else it offers gets a button (it could start a scan or change settings)
  function drawWindow(card) {
    const node = mk("div", "q-card q-window");
    node.setAttribute("role", "group");
    const title = card.title || tl("app.st.windowTitle");   // the server names none when it can not tell the window's own
    node.setAttribute("aria-label", title);
    node.append(mk("div", "q-title", title));
    if (card.body) node.append(mk("div", "q-body", card.body));
    node.append(mk("div", "q-hint", tl("app.st.windowHint")));
    const close = mk("button", "q-send q-close", tl("app.st.windowClose")); close.type = "button";
    close.addEventListener("click", () => answer({ key: "esc" }));
    node.append(kids(mk("div", "q-foot"), close));
    return node;
  }

  function draw(card) {
    if (card.kind === "window") return drawWindow(card);
    const multi = card.kind === "multi";
    const node = mk("div", "q-card" + (multi ? " q-multi" : ""));
    node.setAttribute("role", "group");
    if (card.title) {
      node.setAttribute("aria-label", card.title.split("\n")[0]);
      node.append(mk("div", "q-title", card.title));
    }
    const opts = mk("div", "q-opts");
    for (const o of card.options) {
      const words = [mk("span", "q-label", o.label), o.description ? mk("span", "q-desc", o.description) : null];
      if (multi) {
        const box = mk("input"); box.type = "checkbox"; box.checked = cur.picks.has(o.n);
        box.addEventListener("change", () => { if (box.checked) cur.picks.add(o.n); else cur.picks.delete(o.n); });
        opts.append(kids(mk("label", "q-opt"), box, kids(mk("span", "q-words"), ...words)));
      } else {
        const b = mk("button", "q-opt"); b.type = "button";
        b.addEventListener("click", () => answer({ key: String(o.n) }));
        opts.append(kids(b, kids(mk("span", "q-words"), ...words)));
      }
    }
    node.append(opts);
    if (card.free && cur.host) node.append(mk("div", "q-hint", tl("app.st.cardType")));
    const foot = mk("div", "q-foot");
    if (multi) {
      // "Next" when the pane's button is Next (a question that is not the last one): the picks go on to the next question. The hint names the same button
      const next = card.button === "Next";
      node.append(mk("div", "q-hint", tl(next ? "app.st.cardMultiNext" : "app.st.cardMulti")));
      const send = mk("button", "q-send", tl(next ? "app.st.cardNext" : "app.st.cardSend")); send.type = "button";
      send.addEventListener("click", () => answer({ picks: [...cur.picks].sort((a, b) => a - b) }));
      foot.append(send);
    }
    const esc = mk("button", "q-esc", tl("app.st.cardDismiss")); esc.type = "button";
    esc.addEventListener("click", () => answer({ key: "esc" }));
    foot.append(esc);
    node.append(foot);
    return node;
  }

  // What stands under the conversation, for the chat session's own layer (chatlayer.js), which draws no second copy of a question the card shows:
  // the card drawn; null when the server read no card on the pane; undefined while it has not said (no wait, no answer yet, a server with no such
  // route). The event "sala:question-card" on the document says that this changed
  const standing = () => (cur.read ? cur.card : undefined);
  function tell() {
    const c = standing(), sig = c === undefined ? "" : c === null ? "none" : c.kind + "\n" + c.text;
    if (sig === cur.told) return;
    cur.told = sig;
    document.dispatchEvent(new Event("sala:question-card"));
  }

  // where the card stands: in the box a page gave (mount), else at the end of #chat, under the newest message, however it got there
  function place(chat, box) {
    if (box) { if (cur.node.parentNode !== box) box.append(cur.node); return; }
    if (chat.lastElementChild !== cur.node) chat.append(cur.node);
  }

  function show(card) {
    const chat = document.getElementById("chat"), box = boxOf ? boxOf() : null;
    if (!card || !chat) { if (cur.node) { cur.node.remove(); cur.node = null; } cur.card = null; cur.sig = ""; return; }
    const sig = card.kind + "\n" + card.text;
    if (sig !== cur.sig || !cur.node) {
      cur.sig = sig; cur.card = card;
      cur.picks = new Set(card.options.filter((o) => o.checked).map((o) => o.n));
      const node = draw(card);
      if (cur.node) cur.node.replaceWith(node);
      cur.node = node;
    }
    place(chat, box);
    if (!box && chatScroll.pinned && state.tab === "chat") scrollToBottom();
  }

  async function poll() {
    const run = cur.run, pid = cur.pid;
    if (pid == null) return true;
    let d = null;
    const done = window.SalaLive?.reading?.("dialog");
    try {
      let r = await fetch(`api/s/${pid}/dialog`, { cache: "no-store", poll: true });
      // no registry row (yet): the server finds the pane by the session's tmux name
      if (r.status === 404 && cur.name) r = await fetch(`api/s/${pid}/dialog?name=${encodeURIComponent(cur.name)}`,
        { cache: "no-store", poll: true });
      if (r.ok) d = await r.json();
    } catch { /* the next poll tries again */ }
    if (run !== cur.run || cur.busy) return true;   // another session was selected, or an answer is on its way
    if (!d) return false;
    cur.pushed = d;
    apply(d);
    done?.();
  }
  // the route's answer the page's stream brought. It is kept also while an answer is on its way, when it is not drawn: the server sends it once
  function take(d) {
    if (cur.pid == null) return;
    cur.pushed = d;
    if (!cur.busy) apply(d);
  }
  function apply(d) {
    if (cur.mode === "idle" && !d.card) {   // not waiting and nothing shown: no card, and nothing said to the thread
      show(null); cur.read = false; tell();
      return;
    }
    cur.read = true;
    show(d.card);
    tell();
  }

  function stop() {
    clearInterval(cur.timer); cur.timer = null; cur.pid = null; cur.mode = ""; cur.run++; cur.read = false; cur.pushed = null;
    show(null);
    tell();
  }

  // called with the selected session whenever its status or its chat may have changed: the card exists while it waits, and while a choice window
  // shows in the pane of a session that is idle or whose status is not known (polled slower; the server answers no card for any other screen)
  // A busy session is asked too (slowly): a permission dialog of a subagent, or a hard-coded check such as "This shell -c script runs rm and could
  // not be checked", can open while the registry still says busy. The server draws a card only for a screen that shows a numbered dialog with no
  // prompt box under it, so a busy session mid-turn answers no card.
  // `ended` (app.js): its stream said "gone", or the list lost its row; a list read that has it again brings a new row
  const modeOf = (s) => (!s || s.ended ? "" : s.status === "waiting" ? "waiting"
    : (s.status === "idle" || s.status === "busy" || s.status === "unknown" || !s.status) && s.pid > 0 ? "idle" : "");
  // an open stream says when the pane's card differs of a session of this machine (app.js; with no answer in the word,
  // the route is read then): the timer reads only without one. Another machine's session (`host`) has a stream of its
  // own that says no such thing, so it is read while the page's topic stream is up. A session the page has left without
  // a sync (the overview) is not asked about
  const unsaid = () => !document.hidden && state.current?.pid === cur.pid
    && (!!state.current.host || !window.SalaLive?.serving());
  const every = (mode) => setInterval(() => { if (unsaid()) poll(); }, mode === "waiting" ? POLL_MS : IDLE_POLL_MS);
  function sync(s) {
    const mode = modeOf(s);
    if (!mode) { if (cur.pid != null) stop(); return; }
    if (cur.pid === s.pid && cur.mode !== mode) {   // the status changed on the same session: another pace
      clearInterval(cur.timer); cur.mode = mode; cur.timer = every(mode);
      // the stream brings the card when the pane's screen changes: the one it brought last is read again for the new status, and with none the route is
      if (cur.busy) return;   // an answer is on its way: answer() reads the route when it ends
      if (window.SalaLive?.carries?.("dialog") && cur.pushed) apply(cur.pushed); else poll();
      return;
    }
    if (cur.pid === s.pid) {   // the chat was drawn again (a reconnect, a reset): the card goes back under it
      const chat = document.getElementById("chat");
      if (cur.node && chat) place(chat, boxOf ? boxOf() : null);
      return;
    }
    stop();
    cur.pid = s.pid; cur.name = s.name || ""; cur.host = s.host || ""; cur.mode = mode;
    cur.timer = every(mode);
    poll();
  }

  window.SalaQuestionCard = { sync, poll, take, standing, typing, composed, mount: (fn) => { boxOf = fn; } };
})();
