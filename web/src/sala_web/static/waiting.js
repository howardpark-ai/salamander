/* A message that waits to be read, and the server's outbox behind it (outbox.py).

   A message the composer sends goes to api/outbox/<ref>, the session's id when the page knows it, else its name (a "!" command, and a slash command with nothing waiting ahead of it, still go to
   api/s/<pid>/send: app.js). The server keeps it: HELD while the pane can not take it (a question is open, the session sleeps, ...), then
   typed into the pane, where it waits in Claude Code's queue until Claude reads it. The page draws every such message as one waiting state,
   a dashed bubble with "Waiting" under it, no time, and Edit and Cancel. What is under the bubble is read from the server's list, which the
   stream sends ("outbox") and api/outbox/<name> answers, so a reload draws the waiting messages again.

   A bubble goes when the transcript shows its message (app.js matchPending), when the list says it was delivered (after MERGE_MS, for the
   transcript's copy to come first), or when it was taken back. Cancel and Edit ask the server to take the message back; for one already in
   the pane that pulls the whole queue and types the others again, which the bubbles say while it is asked. Claude may have read it first:
   the status line says so then.

   Words from app.js and the tables are looked up when a function runs, never at load. */
(function () {
  const MERGE_MS = 3000;
  const done = new Set();    // ids and cids of messages this page is finished with: no list brings their bubble back
  const lines = new Set();   // uuids of the transcript messages already offered to the bubbles: a copy read again (a reconnect) takes no second one
  const ICON = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>';

  // The session's address for the server: its permanent id (the list's `agentId`, or the `id` an answer gave), so a rename never breaks an open chat;
  // its name while no id is known (the server takes either, and an old name too).
  const ids = new Map();   // session name -> the id the server's answers gave
  const at = (host, v) => `${host}|${v}`;   // two machines may give a message the same id
  const refOf = (name) => {
    const s = state.byName.get(name) || (state.current && state.current.name === name ? state.current : null);
    const id = s && s.agentId;
    if (id) { if (ids.has(name)) ids.set(name, id); return id; }   // the list's id wins; a cached one that differs is replaced
    return ids.get(name) || name;
  };
  const url = (name, rest = "") => `api/outbox/${encodeURIComponent(refOf(name))}${rest}`;
  // what another machine answers for its session `old` is a name or id of that machine, never of this one
  const sameHost = (old, neu) => { const h = SalaHost.hostOf(old); return h && typeof neu === "string" && neu ? `${SalaHost.bare(neu)}@${h}` : neu; };
  const learn = (name, d) => { if (d && typeof d.id === "string" && d.id) ids.set(sameHost(name, d.renamedTo) || name, sameHost(name, d.id)); };
  const mine = (name) => state.pending.filter((p) => p.ob && p.session === name);
  const isSlash = (text) => /^\s*\//.test(String(text || ""));
  // whether `text` sent to session `name` runs as a command there: the chat session takes it as words (the server types it so)
  // `s`: the session's row when the caller has one
  const isChat = (name, s) => (s ? s.chat === true : name === chatSessionName());
  const isCommand = (name, s, text) => isSlash(text) && !isChat(name, s);
  const STUCK_TRIES = 4;   // outbox.py STUCK_TRIES: a held message that failed this often says why it is not sent
  // the one line that says why, by the server's reason (outbox.py REASONS; "ahead" is no failed try)
  const STUCK_WHY = { asleep: "app.wait.why.asleep", gone: "app.wait.why.gone", pane: "app.wait.why.pane", tmux: "app.wait.why.tmux",
    noInput: "app.wait.why.noInput", dialog: "app.wait.why.dialog", window: "app.wait.why.window", draft: "app.wait.why.draft" };
  const inPane = (p) => p.state === "queued" || p.state === "typing";
  const newCid = () => Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);
  // an older page sent a tap on a ready row as a turn that starts with this tag; a transcript may still hold one, and it is drawn as a short bubble
  // any user turn that starts with the tag, whatever follows (a turn of an older shape too); a message that only mentions it further in is none
  // the turn a click on a "Reply ready" row types now starts with [open-reply <chatopen.tag>] (chatopen.py; the server's chatturns.is_click reads the same shape)
  // and is drawn as the same short bubble ("↩ ready": it names no line)
  const isReadyTapText = (t) => /^\[ready-tap\]/.test(String(t || "")) || /^\s*\[open-reply [A-Za-z0-9._:-]{1,128}\]/.test(String(t || ""));
  // What the owner sees of a tap's turn, the same text as outbox.py ready_tap_short: "↩ <ref> <line>" (no ref when the turn names none), "↩ ready" when the line is empty.
  // The server gives the transcript's copy of a tap this way already; a page asks here for its own pending turn, and for a turn it is given raw.
  const TAP_MARK = "↩";
  const TAP_HEAD = /^\[ready-tap\][^\n·]*· (?:((?:[A-Za-z][A-Za-z0-9_-]{0,39}#[a-z]?|[a-z])[1-9][0-9]{0,8}) · )?([^\n]*)/;
  // an [open-reply ...] turn matches no TAP_HEAD and so reads "↩ ready", the text the server gives it too (outbox.py ready_tap_short)
  const readyTapShort = (t) => {
    const m = TAP_HEAD.exec(String(t || ""));
    const line = m ? m[2].split(/\s+/).filter(Boolean).join(" ") : "";
    return line ? TAP_MARK + " " + (m[1] ? m[1] + " " : "") + line : TAP_MARK + " ready";
  };
  const isReadyTap = (p) => isReadyTapText(p.sent || p.text);

  // a message that waits to be read: any bubble of this page but a failed one and a "!" command's (which nothing reads as a message)
  const waits = (p) => p.status !== "failed" && !isBang(p);
  // whether something this page sent through the outbox still waits for `name`: a slash command then goes behind it, not past it
  const active = (name) => mine(name).some((p) => p.status === "waiting" && p.state !== "delivered");

  // Claude asks something (a question or a permission): the one thing a waiting bubble gives a reason for
  function asking(name) {
    const s = state.current && state.current.name === name ? state.current : state.byName.get(name);
    return !!s && s.status === "waiting";
  }
  // a dialog or a menu is open in the pane (Claude's, or one the owner opened): the server takes nothing out of the pane then
  const dialogOpen = (name) => asking(name) || mine(name).some((p) => p.status === "waiting" && p.state === "held" && (p.reason === "dialog" || p.reason === "window"));
  // the held message that says a window with no numbered options is open, whose title is its `detail`
  const inWindow = (name) => mine(name).find((p) => p.status === "waiting" && p.state === "held" && p.reason === "window");

  // what is under a waiting bubble: the words, the reason, and the buttons as [words, what it does]
  function view(p) {
    const out = { words: tl(p.back === "back" ? "app.wait.back" : p.back === "again" ? "app.wait.again" : "app.wait.state"), reason: "", buttons: [] };
    if (p.back || p.taken) return out;   // being asked about; or the server said Claude has read it, and its line is on the way
    const shut = inWindow(p.session);
    if (shut) out.reason = tl(shut.detail ? "app.wait.window" : "app.wait.windowPlain", { title: shut.detail });
    else if (asking(p.session)) out.reason = tl("app.wait.dialog");
    if (!p.ob || !p.mid || !p.state || p.state === "delivered") return out;   // the server has not answered yet, or Claude has read it
    if (p.state === "held" && p.tries >= STUCK_TRIES && Object.hasOwn(STUCK_WHY, p.reason)) {
      out.words = tl("app.wait.notSent");
      const why = p.reason === "window" && !p.detail ? "app.wait.why.windowPlain" : STUCK_WHY[p.reason];
      out.reason = tl(why, { title: p.detail }) + (p.passed ? " " + tl("app.wait.passed") : "");
      out.stuck = true;
    }
    // a message in the pane (the terminal's queue) is sent now, unless a dialog is open (the line above says why); the server refuses
    // what it can not send safely and says why, so an upload or a slash command in the way does not hide it
    if (inPane(p) && !dialogOpen(p.session) && !isReadyTap(p)) out.buttons.push([tl("app.sendnow.button"), (ev) => sendNow(p.session, ev.currentTarget), "send-now"]);
    // one in the pane is taken back by pulling the pane's whole queue: not under a dialog, nor with an upload or a slash command in the way.
    // One with an upload itself has Cancel alone (no Edit): the server withdraws it when the pane's queue does not hold it, and says so when it does
    const upload = p.images.length > 0;
    if (inPane(p) && (dialogOpen(p.session) || isCommand(p.session, state.byName.get(p.session), p.text) || (!upload && mine(p.session).some((x) => inPane(x) && x.images.length)))) return out;
    if (p.state === "held" && isSleeping(state.byName.get(p.session))) {
      const w = waking.get(p.session);
      if (!w || w.state === "failed") out.buttons.push([tl(w ? "app.sleeping.retry" : "app.sleeping.wake"), () => wakeSleeper(p.session)]);
    }
    if (!isReadyTap(p) && !(inPane(p) && upload)) out.buttons.push([tl("app.pend.edit"), () => takeBack(p, true)]);   // a tap's turn is Cancel only: its words are not the owner's to edit
    out.buttons.push([tl("app.wait.cancel"), () => takeBack(p, false)]);
    return out;
  }
  const signature = (p) => {
    if (p.status !== "waiting") return JSON.stringify([p.status, p.why || "", p.httpStatus || ""]);
    const v = view(p);
    return JSON.stringify([p.status, v.words, v.reason, !!v.stuck, v.buttons.map((b) => b[0])]);
  };

  // the line under a waiting bubble (app.js pendingNode)
  function line(p) {
    const v = view(p);
    p.sig = signature(p);
    const st = el("span", { class: "st" });
    st.append(svgNode(ICON), el("span", {}, el("b", { text: v.words }), v.reason ? " · " + v.reason : ""));
    if (v.stuck) st.append(...helpFor("stuck-help", "app.wait.notSentTip", "app.wait.notSentHelp"));
    const button = ([text, onclick, cls]) => {
      const now = cls === "send-now";
      const b = el("button", { type: "button", class: cls, text, onclick, ...(now ? tx("app.sendnow.tip", null, "title") : {}) });
      return now ? withHelp(b) : [b];
    };
    return el("div", { class: "waiting-line" }, st, v.buttons.length ? el("div", { class: "note-actions" }, ...v.buttons.flatMap(button)) : null);
  }
  // What Send now does, as a tooltip: on the button itself where a pointer hovers, and where nothing does (a phone: a tap on the
  // button sends) behind a (?) beside it, whose tap shows the same words over the line. A tap anywhere else, or Escape, shuts it.
  const withHelp = (b) => [b, ...helpFor("", "app.sendnow.tip", "app.sendnow.help")];
  // a (?) named `label` whose tap shows the words of `tip`
  function helpFor(cls, tip, label) {
    const pop = el("span", { class: "send-now-pop", role: "note", hidden: true, ...tx(tip) });
    const help = el("button", { type: "button", class: ("send-now-help " + cls).trim(), text: "?", "aria-expanded": "false", ...tx(label, null, "aria-label") });
    help.addEventListener("click", () => { const open = pop.hidden; shutHelp(); pop.hidden = !open; help.setAttribute("aria-expanded", String(open)); });
    return [help, pop];
  }
  function shutHelp() {
    for (const h of document.querySelectorAll('.send-now-help[aria-expanded="true"]')) { h.setAttribute("aria-expanded", "false"); h.nextElementSibling.hidden = true; }
  }
  document.addEventListener("click", (e) => { if (!e.target.closest(".send-now-help")) shutHelp(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !e.isComposing) shutHelp(); });

  // each bubble of `name` drawn again if what it says changed (a button under the owner's finger is not replaced for nothing)
  function repaint(name) {
    for (const p of mine(name)) if (p.sig !== signature(p)) redraw(p);
  }
  function redraw(p) {
    redrawPending(p);
    p.sig = signature(p);
  }
  // a bubble the page did not have is put into its chat on its side of the working mark
  function place(p) {
    if (state.selected !== p.session || ahead.active) return;
    const chat = $("#chat");
    const empty = chat.querySelector(":scope > .empty:not(.sleeping-note)");
    if (empty) empty.remove();
    placeBubble(p.node);
    if (chatScroll.pinned && state.tab === "chat") scrollToBottom();
  }

  const STORED_IMAGE = /^[0-9a-f]{32}\.(png|jpg|gif|webp)$/;
  function fromServer(name, m) {
    const p = { id: ++pendingSeq, session: name, ob: true, restored: true, mid: m.id, cid: m.cid, text: m.text, status: "waiting", state: m.state, sentAt: m.created,
                // an image the composer stored (a flat random name) is drawn as its picture, read back from the server, as the sender's own page draws it; any other file is a chip
                images: (m.uploads || []).map((n) => STORED_IMAGE.test(n) ? { name: n, url: SalaHost.on("api/upload-image/" + n, SalaHost.hostOf(name)), file: null }
                                                                         : { name: n, url: null, file: { name: String(n).split("/").pop(), size: 0 } }) };
    state.pending.push(p);
    apply(p, m);
    redraw(p);
    place(p);
    return p;
  }
  function apply(p, m) {
    Object.assign(p, { mid: m.id, state: m.state, reason: m.reason, detail: m.detail, tries: m.tries || 0, passed: !!m.passed, updated: m.updated, sentAt: m.created });
    if (m.state === "failed") { p.status = "failed"; p.why = m.why || null; delete p.back; }
    else p.status = "waiting";
  }
  // the list says Claude has the message: its bubble waits a moment for the transcript's copy, which takes its place
  function delivered(p, m) {
    Object.assign(p, { mid: m.id, state: "delivered", updated: m.updated, status: "waiting" });
    delete p.back;
    if (p.restored || p.session !== state.selected) dropPending(p);
    else if (!p.timer) p.timer = setTimeout(() => { if (!p.merged) dropPending(p); }, MERGE_MS);
  }

  // the server's list for `name`. `whole`: the answer to a GET asked for it, so a bubble whose message is not in it has left the list
  function sync(name, list, whole = false) {
    if (!Array.isArray(list)) return;
    const gone = new Set(mine(name).filter((p) => p.mid));
    for (const m of list) {
      const p = mine(name).find((x) => x.mid === m.id || (!x.mid && m.cid && x.cid === m.cid));
      if (p) gone.delete(p);
      const h = SalaHost.hostOf(name);
      if (done.has(at(h, m.id))) continue;
      if (m.cid && done.has(at(h, m.cid))) { done.add(at(h, m.id)); continue; }
      if (p && (p.acting || m.updated < p.updated)) continue;   // being asked about, or an older answer than the one held
      if (m.state === "withdrawn") { if (p) dropPending(p); }
      else if (m.state === "delivered") { if (p) delivered(p, m); }
      else if (p) apply(p, m);
      else fromServer(name, m);
    }
    const left = [...gone].filter((p) => !p.acting);
    if (whole) for (const p of left) dropPending(p);
    else if (left.length) refresh(name);   // a list from before the message was added, or one it has left: asked again
    repaint(name);
  }
  // an answer that says `renamedTo`: the session was renamed since this page took its name. Held bubbles and the open chat take the new name, and
  // the address is rewritten in place (no reload, no new history entry).
  function followRename(old, neu) {
    neu = sameHost(old, neu);
    if (typeof neu !== "string" || !neu || neu === old) return;
    if (ids.has(old)) { ids.set(neu, ids.get(old)); ids.delete(old); }
    for (const p of state.pending) if (p.session === old) p.session = neu;
    if (state.selected !== old) return;
    if (window.SalaComposerRename) window.SalaComposerRename(old, neu);   // app.js; it makes `neu` the selected one
    else state.selected = neu;
    if (SalaAddress.here() === "#s=" + encodeURIComponent(old)) {
      try { history.replaceState(history.state, "", SalaAddress.url("#s=" + encodeURIComponent(neu))); } catch { /* the page still follows */ }
    }
    if (state.byName.has(neu)) selectSession(neu, { force: true });
  }
  async function read(name) {
    try {
      const r = await fetch(url(name), { cache: "no-store", poll: true });
      const d = r.ok ? await r.json() : null;
      learn(name, d);
      if (d && d.renamedTo) followRename(name, d.renamedTo);
      return d && Array.isArray(d.messages) ? d.messages : null;
    } catch { return null; }
  }
  async function refresh(name) {
    const list = await read(name);
    if (list) sync(name, list, true);
  }
  // the answer of the sleeping session's list the page's stream brought (GET api/outbox/{name})
  function take(d) {
    const name = state.sleepView;
    if (!name) return;
    learn(name, d);
    if (d.renamedTo) followRename(name, d.renamedTo);
    if (Array.isArray(d.messages)) sync(name, d.messages, true);
  }
  // every poll of the sessions list: a sleeping session has no stream, so its list is asked for, unless the page's stream brings it
  function tick() {
    if (state.sleepView && !window.SalaLive?.carries?.("outbox")) refresh(state.sleepView);
    if (state.selected) repaint(state.selected);
  }
  // whether the server still has a message of `name` to type
  async function unsent(name) {
    const list = await read(name);
    return !!list && list.some((m) => m.state === "held" || m.state === "typing");
  }

  // dropPending: whatever took the bubble (the transcript, a cancel, an edit), no later list brings it back
  function forget(p) {
    if (p.mid) done.add(at(SalaHost.hostOf(p.session), p.mid));
    if (p.cid) done.add(at(SalaHost.hostOf(p.session), p.cid));
  }
  // whether the transcript message `uuid` is offered to the bubbles for the first time
  function firstSeen(uuid) {
    if (!uuid) return true;
    const line = at(SalaHost.now, uuid);
    if (lines.has(line)) return false;
    lines.add(line);
    return true;
  }

  // the web build this page was loaded with, sent with a message so the server can say where it came from (clientkind.py)
  const webBuild = () => (document.querySelector('meta[name="sala-web-version"]') || {}).content || "";

  async function post(p) {
    state.sending = true; refreshSendButton();
    try {
      const r = await fetch(url(p.session), { method: "POST", headers: { "Content-Type": "application/json", "X-Sala-Build": webBuild() },
        body: JSON.stringify({ text: p.text, uploads: p.images.map((im) => im.name), cid: p.cid }) });
      const d = await r.json().catch(() => ({}));
      learn(p.session, d);
      if (d.renamedTo) followRename(p.session, d.renamedTo);
      if (r.ok && d.ok && d.dialogAnswer) {   // a key that answered a dialog: it never shows in the transcript, so no bubble waits for it
        dropPending(p);
        setStatus(() => (d.otherWindow ? tl("app.st.windowOther")
          : d.dialogAnswer === "Escape" ? tl("app.st.dialogEsc") : tl("app.st.dialogKey", { key: d.dialogAnswer })), "ok");
        if (d.otherWindow) window.SalaQuestionCard?.poll();
        return;
      }
      if (!r.ok || !d.ok || !d.message) throw refusal(r, d);
      if (p.merged) { done.add(at(SalaHost.hostOf(p.session), d.message.id)); return; }
      if (d.message.state === "delivered") delivered(p, d.message); else apply(p, d.message);
      if (!p.merged) redraw(p);
      sync(p.session, d.messages);
      if (p.state === "held" && isSleeping(state.byName.get(p.session))) holdForWake(p);
    } catch (e) {
      if (p.merged) return;
      // a request that never got an answer (fetch throws a TypeError) is told in words; the server may have it, so Retry keeps its cid
      failPend(p, e); redraw(p);
    } finally {
      state.sending = false; refreshSendButton();
    }
  }

  const cancel = (p) => nsPost(url(p.session, `/${encodeURIComponent(p.mid)}/cancel`), {});
  // 409 busy for a message with an upload: the file can not be pulled out of the pane's queue, which the words say (the server's `error` says it in English)
  const tooLate = (out, edit, p) => (out.status === 409 && out.d.tooLate ? (edit ? "app.st.lateEdit" : "app.st.lateCancel")
    : p && p.images.length && out.status === 409 && out.d.busy ? "app.st.takeBusyUpload" : "app.st.takeBusy");

  // Cancel and Edit under a waiting bubble
  async function takeBack(p, edit) {
    if (p.acting || p.merged) return;
    p.acting = true; p.back = "back";
    const others = inPane(p) && !p.images.length ? mine(p.session).filter((x) => x !== p && x.status === "waiting" && inPane(x) && !x.back) : [];
    for (const x of others) x.back = "again";
    repaint(p.session);
    const out = await cancel(p);
    p.acting = false;
    delete p.back;
    for (const x of others) delete x.back;
    if (out.status === 200 && out.d.ok) {
      dropPending(p, { keepImages: edit });
      if (edit) toComposer(p);
      setStatus(() => tl(edit ? "app.st.tookBack" : "app.st.cancelled"), "ok");
    } else {
      if (out.status === 409 && out.d.tooLate) p.taken = true;
      setStatus(() => tl(tooLate(out, edit, p)), "error");
    }
    if (out.d.messages) sync(p.session, out.d.messages);
    else await refresh(p.session);
    repaint(p.session);
  }


  // a failed message the server holds is withdrawn before it is sent or edited again, so it can not go in twice
  async function withdraw(p, edit) {
    p.acting = true;
    const out = await cancel(p);
    p.acting = false;
    if ((out.status === 200 && out.d.ok) || out.status === 404) { done.add(at(SalaHost.hostOf(p.session), p.mid)); return true; }
    setStatus(() => tl(tooLate(out, edit)), "error");
    await refresh(p.session);
    return false;
  }
  // a failed bubble's Retry
  async function retry(p) {
    if (state.sending || p.acting) return;
    if (p.mid) {
      if (!(await withdraw(p, false))) return;
      delete p.mid; p.cid = newCid();
    }
    Object.assign(p, { status: "sending", sentAt: Date.now(), restored: false });
    delete p.state; delete p.updated; delete p.why; delete p.httpStatus;
    redraw(p);
    placeBubble(p.node);   // it joins at the end of the line
    pinToBottom();
    post(p);
  }
  // a failed bubble leaves the list: the server's entry is withdrawn first. True when it is gone.
  async function takeOff(p) {
    if (p.acting || p.merged) return false;
    let known = true;
    if (!p.mid) {   // the request got no answer: the server may hold it all the same
      p.acting = true;
      const list = await read(p.session);
      p.acting = false;
      known = !!list;
      const m = list && list.find((x) => x.cid === p.cid && x.state !== "withdrawn");
      if (m) p.mid = m.id;
    }
    if (p.mid && !(await withdraw(p, true))) return false;
    dropPending(p, { keepImages: true });
    if (!known) done.delete(at(SalaHost.hostOf(p.session), p.cid));   // not asked: should the server have it, its bubble comes back and can be cancelled
    return true;
  }
  // a failed bubble's Edit and Dismiss
  const edit = async (p) => { if (await takeOff(p)) toComposer(p); };
  const dismiss = async (p) => { await takeOff(p); };

  window.SalaWaiting = { newCid, readyTapShort, TAP_MARK, isReadyTapText, isReadyTap, isChat, isCommand, waits, active, line, repaint, sync, refresh, tick, unsent, forget, firstSeen, post, retry, edit, dismiss };
})();
