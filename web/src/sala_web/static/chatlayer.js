"use strict";
/* The chat session's own layer: what draws that session's thread (the page always holds this
   file and chatlayer.css). It copies nothing of the session view. The header, the composer with its pending bubbles and its send,
   the drawing of a message (renderMessage, so replyNodes and linkCard), the scroll behaviour, the pinned "your move" strip and the sidebar entry are
   app.js's, as for every session, and so is the live block of a running "!" command (applyLive). app.js hands over in four places: chatSync (sync here) and the open stream's reset, append and status events.
 * Ahead of those, at the start of the page: init (early), selectSession (holds) and leaveSession (drop), for the thread drawn before a session is selected.
   Answering a waiting item under a reply is chatanswer.js's: render() asks it what stands under each message.

   WHAT IS DRAWN is GET api/chat/thread?replies=1 (chatthread.py states the rule: the owner's messages and the replies to them, with a reply's sent files,
   asked questions and their answers, API error, interrupt and command output) and the page's own pending bubbles. No line of the stream is drawn as a
   message here. The session view has no drawing of a question, its answer or a sent file that is no image, so they are drawn here (OWN).

   A WAITING QUESTION is answered on the shared card under the thread (dialogcard.js). What the card carries of the open question is not drawn here a
   second time (fitAsks, onCard); the thread's own drawing stands where no card does or the card does not show the question whole, with a line that says how
   to answer only where no card answers it (cardAnswers).

   A LONG THREAD'S FIRST DRAWING is its newest messages; the older ones go in above once all are built (startFill).

   STAYING LIVE needs no stream of its own: the page's stream brings the newest page whenever it changes (`thread`, take()). On a stream that does
   not (an older server, a render), each reset, append and status
   event asks for the newest page again (one read at a time, MIN_GAP_MS apart) and merges it by uuid into what is shown. The newest page is read, and not
   `after` a cursor: `after` gives the turns that START at or after its cursor, so a reply of a turn that was open at the last read would never come.
   A newest page that does not reach what is held (a long time away) is followed back with `before` until it does.

   THE WORKING MARK shows while the thread says `busy`: the spinner alone. What the turn has written so far, its first line and its progress lines among
   them, is in the thread above it as replies (chatthread.py), not beside the spinner. While the thread says `compacting` (modbox.compacting) the mark
   stands too and says so in words.

   NO SIDEWAYS SCROLL: chatlayer.css wraps what can wrap, and a table that still does not fit its column is drawn row by row (fitTables).

   This file loads before app.js and needs nothing of app.js while it loads: every name of app.js is used inside a function app.js has called. */
window.SalaThreadLayer = (() => {
  const MIN_GAP_MS = 700, RETRY_MS = 2000, RETRY_MAX_MS = 30000, READ_TIMEOUT_MS = 30000;
  const LIVE_N = 40;        // messages a live read asks for: what changed is at the end
  const GAP_PAGES = 10;     // older pages followed to reach what is held, before what is held is let go
  const FOCUS_PAGES = 40;   // older pages read to reach the entry a Search result names
  const IN = "data-cl-in";  // on #chat while the thread is in, or its read failed: chatlayer.css shows the strip's rows only then
  const LOADING = '.empty[data-i18n="app.loadingTranscript"]';

  /* ---------- pure parts (held by web/tests/test_chat_layer.py in node) ---------- */
  // `held` ({items, before, start}) joined with the newest messages (`page`, the same shape), by uuid. `before` and `start` are those of the oldest
  // message kept
  function mergePage(held, page) {
    const next = page.messages, whole = { items: next, before: page.before, start: page.start };
    const at = new Map(held.items.map((m, i) => [m.uuid, i]));
    const k = next.findIndex((m) => at.has(m.uuid));
    if (k < 0) {
      // a page with no message and more before it says nothing about what is held
      if (!next.length && !page.start && held.before !== null) return held;
      return keepPinned(held, whole);
    }
    const i = at.get(next[k].uuid);
    if (i < k || (i === k && page.start)) return keepPinned(held, whole);   // the page reaches as far back as what is held, or further
    // what is held before the page, but not a message the page names itself (a reply the thread now pins at the bottom was held in its own place before)
    const named = new Set(next.map((m) => m.uuid));
    return keepPinned(held, { items: held.items.slice(0, i - k).filter((m) => !named.has(m.uuid)).concat(next), before: held.before, start: held.start });
  }

  // A reply the thread pins (`pinned`: older than the page, or pressed, and not drawn yet; chatthread.py. Or released, chatview.py) stays where it was drawn for as
  // long as this thread is open: once the page has drawn and reported it the server stops sending it, and it must not vanish from the screen then. Put back after the message
  // that stood before it.
  function keepPinned(held, merged) {
    const have = new Set(merged.items.map((m) => m.uuid));
    const lost = held.items.filter((m) => m.pinned && !have.has(m.uuid));
    if (!lost.length) return merged;
    const items = merged.items.slice();
    for (const p of lost) {
      let pos = -1;
      for (let j = held.items.findIndex((m) => m.uuid === p.uuid) - 1; j >= 0 && pos < 0; j--) pos = items.findIndex((m) => m.uuid === held.items[j].uuid);
      items.splice(pos < 0 ? items.length : pos + 1, 0, p);
    }
    return { ...merged, items };
  }

  // `items` with the message a Search result named (`hit`, fetched on its own: the thread keeps it back, or it is of an earlier transcript) put where its
  // time puts it; unchanged when the thread holds it or there is none
  function withHit(items, hit) {
    if (!hit || items.some((m) => m.uuid === hit.uuid)) return items;
    const at = items.findIndex((m) => String(m.ts || "") > String(hit.ts || ""));
    return at < 0 ? items.concat([hit]) : items.slice(0, at).concat([hit], items.slice(at));
  }

  /* ---------- state ---------- */
  // one object per opened thread: a read that comes back for another one (`mine !== st`) is dropped
  const fresh = () => ({ name: null, early: false, adopted: false, gone: false, sid: null, items: [], before: null, start: false, loaded: false, busy: false, compacting: false, ending: null,
    reading: false, again: false, soon: 0, retry: 0, later: 0, laterAt: null, delay: RETRY_MS, readAt: 0, failed: false,
    olderBusy: false, olderFailed: false, olderAt: 0, focusing: false, hit: null, nodes: new Map(),
    changed: {}, unfolded: new Set(),   // the sends another replaced (the newest read's `changed`), and the folded ones he has opened
    drawn: false, tail: null });   // tail: while the older messages are still being built, the uuid of the first one on screen
  let st = fresh();
  let ui = null;     // the layer's own elements and observers, made once
  // the selected session and its chat flag at the last sync. A copy of this file asked for again after its first request failed (index.html's first
  // script) runs after app.js: a thread open by then is drawn without the layer, so it counts as unflagged and the first sync opens it again
  let seen = typeof state !== "undefined" && state.selected ? { name: state.selected, chat: false } : null;

  // the chat session in its chat view only (app.js inChatView: on the page at "#chat"); its plain view is the session view, every turn drawn as for any session. A sleeping one is shown as sala shows every sleeper
  const takes = (s) => !!s && inChatView(s) && !isSleeping(s);

  function clear() {
    clearTimeout(st.soon); clearTimeout(st.retry); clearTimeout(st.later);
    if (ui) { ui.olderObs.disconnect(); for (const n of [ui.older, ui.fail, ui.mark]) n.remove(); }
    st = fresh();
    markCompacting(false);
    document.body.classList.remove("chat-early");
    markIn(false);
  }
  // true when the mark changed: the strip's rows came or went
  function markIn(on) {
    const chat = $("#chat");
    if (chat.hasAttribute(IN) === on) return false;
    chat.toggleAttribute(IN, on);
    return true;
  }
  // the working mark's words while the conversation is compacted. #chat says so too (data-compacting): v3-work.js words its own spinner row from it
  function markCompacting(on) {
    $("#chat").toggleAttribute("data-compacting", on);
    if (!ui) return;
    const words = ui.mark.querySelector(".cl-compacting");
    if (on && !words) ui.mark.append(el("span", { class: "cl-compacting", ...tx("chat.compacting") }));
    else if (!on && words) words.remove();
  }
  // called from chatSync: the selection or the list of sessions may have changed
  function sync() {
    if (st.early && state.selected === null) return;   // drawn ahead of any selection: the first one decides
    document.body.classList.remove("chat-early");
    const s = state.selected ? state.byName.get(state.selected) : null;
    // (a thread drawn ahead counts once its stream is open: it was this session's then; before that the page may be saying it is not running)
    if (!s && st.name !== null && st.name === state.selected && (!st.early || (state.es && st.loaded))) {
      // the open session left the list: sala keeps its thread on screen then, so it stays here too, under the layer's rules, and nothing more is read for it
      const { name } = st, marked = $("#chat").hasAttribute(IN);
      clear();
      st.name = name; st.gone = true;
      markIn(marked);
      return;
    }
    const flipped = !!(s && seen && seen.name === s.name && seen.chat !== inChatView(s));
    seen = s ? { name: s.name, chat: inChatView(s) } : null;
    const on = takes(s);
    document.body.classList.toggle("chat-layer", on);
    if (st.name !== null && (!on || st.name !== s.name)) clear();
    // the setting named this session, or stopped naming it, while it was open: opened again, so one view draws its thread from the start
    if (flipped && state.es) queueMicrotask(() => selectSession(s.name, { force: true }));
  }

  /* ---------- the thread ahead of the page's own reads ---------- */
  // app.js's init calls this before anything has answered: the chat view's thread is drawn from the read chatboot.js began at the top of the page (`first`:
  // { session, answer }), with no session selected yet. selectSession keeps it when it opens that session, and the stream's reset takes it over
  function early(first) {
    if (!first || st.name !== null) return;
    wire();
    st.name = first.session; st.early = true;
    SalaHost.now = SalaHost.hostOf(first.session); SalaHost.nowName = SalaHost.bare(first.session);   // its pictures come from that machine
    $("#chat").dataset.thread = first.session;   // whose thread this is while no session is selected (v3-names.js names its lines by it)
    document.body.classList.add("chat-layer", "chat-early");
    chatSync();   // the chat view's layout and strip (body.chat-session)
    render();     // the loading line, until the read answers
    // the thread is drawn once the bars under it are: what comes under a drawn thread later takes room from it, and the newest message jumps up
    const bars = loadChatMarks(first.chat);
    bars.then((ok) => { if (!ok) loadChatMarks(); });
    refresh(first.answer, bars);
  }
  const holds = (name) => st.early && st.name === name;
  // the thread drawn ahead still has a drawing to come: no stream has taken it over, or the read asked after the takeover is not in
  const settling = () => st.early || st.adopted;
  // the thread drawn ahead is given up, and the page goes on as with none
  function drop() {
    if (!st.early) return;
    if (ui) for (const n of ui.empty.values()) n.remove();   // the loading line: clear() leaves those lines for the next render to sort out
    clear();
    document.body.classList.remove("chat-layer");
  }

  // every message's node is made again, from what is held
  function reword() { st.nodes.clear(); render(); }

  /* ---------- the stream's events, handed over by app.js ---------- */
  function reset(s, d, resumed) {
    const sid = d.session ? d.session.sessionId : null;
    if (holds(s.name)) {   // the thread drawn ahead is this session's: the stream takes it over, what is shown and the reader's place kept
      st.early = false; st.adopted = true; st.sid = sid;
    } else if (!resumed || st.gone || st.name !== s.name || st.sid !== sid) {   // a fresh open, or another transcript (/clear); a reconnect keeps what is shown and the place
      clear();
      st.name = s.name; st.sid = sid;
      chatScroll.pinned = true; chatScroll.unseen = false;
    }
    wire();
    applyLive(null);    // a reset takes the live block with it, as in the session view: the stream sends it again while the command runs
    olderReset(null);   // the session view's paging of the whole transcript stays off here
    noteModel(d.messages);
    render();
    refresh();
  }
  function append(s, d) {
    if (st.name !== s.name) return;
    noteModel(d.messages);
    // the output of a "!" command: its live block, named here by its title, goes when the output box is drawn (refresh)
    const block = $("#live-bang");
    if (block && d.messages.some(hasOutputBox)) st.ending = block.title;
    if (!carried()) soon();
  }
  const hasOutputBox = (m) => m.blocks.some((b) => b.kind === "bang_output");
  function status(s) {
    if (st.name === s.name && !carried()) soon();
  }
  // the page's stream brings the thread itself
  const carried = () => !!window.SalaLive?.carries?.("thread");
  // the newest page as the stream brought it (none: it could not be read there). While a read is on its way it waits: live.js hands it over again
  function take(doc) {
    if (st.name === null || st.gone || st.early || st.reading) return;
    if (!doc || doc.session !== st.name) { soon(); return; }
    refresh({ ok: true, json: async () => doc });
  }
  /* ---------- reading the thread ---------- */
  // `sent`: a request already on its way (chatboot.js's), read in place of a new one
  async function read(name, query, sent) {
    const url = "api/chat/thread" + query + (query ? "&" : "?") + "replies=1";
    const r = (sent && await sent) || await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(READ_TIMEOUT_MS) });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const d = await r.json();
    if (!d || d.session !== name || !Array.isArray(d.messages)) throw new Error("not this session's thread");
    return { ...d, messages: d.messages.map((m) => (d.cards && d.cards[m.uuid] ? { ...m, cards: d.cards[m.uuid] } : m)) };
  }
  function soon() {
    if (st.reading) { st.again = true; return; }
    if (st.soon) return;
    const mine = st;
    mine.soon = setTimeout(() => { mine.soon = 0; if (mine === st) refresh(); }, Math.max(100, mine.readAt + MIN_GAP_MS - Date.now()));
  }
  async function refresh(sent, beside) {
    const mine = st;
    if (mine.name === null || mine.gone) return;
    if (mine.reading) { mine.again = true; return; }
    clearTimeout(mine.soon); mine.soon = 0; clearTimeout(mine.retry);
    mine.reading = true; mine.again = false; mine.readAt = Date.now();
    const taken = mine.adopted;   // true: this read is asked after the stream took over the thread drawn ahead
    const done = window.SalaLive?.reading?.("thread");
    try {
      const [page] = await Promise.all([read(mine.name, mine.items.length ? "?n=" + LIVE_N : "", sent), beside]);
      if (mine !== st) return;
      if (page.model) noteModel([{ role: "assistant", ...page.model }]);   // the model line, in the same frame as the thread
      let messages = page.messages, back = page;
      const held = new Set(mine.items.map((m) => m.uuid));
      for (let i = 0; held.size && messages.length && !messages.some((m) => held.has(m.uuid)) && !back.start && i < GAP_PAGES; i++) {
        back = await read(mine.name, "?before=" + back.before);
        if (mine !== st) return;
        messages = back.messages.concat(messages);
      }
      const had = new Set(mine.items.map((m) => m.uuid)), first = !mine.loaded, last = mine.items.length ? mine.items[mine.items.length - 1].uuid : null;
      // an answer with no transcript behind it (the session just left sala's list) says nothing about what is held
      if (messages.length || page.offset || !mine.items.length) Object.assign(mine, mergePage(mine, { messages, before: back.before, start: !!back.start }));
      // a final reply waits for its Stop hooks (chatthread.py): no stream event comes when they pass or the wait is over, so the page asks again when the answer says
      clearTimeout(mine.later); mine.later = 0; mine.laterAt = typeof page.later === "number" ? page.later : null;
      if (mine.laterAt !== null && !carried() && !document.hidden) mine.later = setTimeout(() => { mine.later = 0; if (mine === st) soon(); }, Math.max(mine.laterAt, 0.5) * 1000);
      mine.changed = page.changed || {};
      mine.busy = !!page.busy; mine.compacting = !!page.compacting; mine.loaded = true; mine.failed = false; mine.delay = RETRY_MS;
      // the transcript's copy of a message takes its pending bubble's place
      // a thread drawn ahead merges nothing until the stream has taken it over: then the first read asked after that offers every message of the owner's to
      // the bubbles, those the stream's outbox brought (it follows the reset) with them. A read asked before and answered after offers none: a message is
      // offered once (waiting.js firstSeen), and the outbox may not be in yet
      if (!mine.early && (taken || !mine.adopted)) {
        if (taken) mine.adopted = false;
        for (const m of mine.items) if (ownWords(m) && (taken || !had.has(m.uuid))) mergePending(m, !first && !taken);
      }
      const end = mine.items.length ? mine.items[mine.items.length - 1].uuid : null;
      if (!first && end !== last) { chatScroll.takeHeldEnd(); if (!chatScroll.pinned) chatScroll.unseen = true; }
      render();
      // the output box takes the live block's place, as in the session view; a block the next command has since taken stays
      const block = $("#live-bang");
      if (mine.ending !== null && mine.items.some((m) => !had.has(m.uuid) && hasOutputBox(m))) {
        if (block && block.title === mine.ending) applyLive(null);
        mine.ending = null;
      }
    } catch {
      if (mine !== st) return;
      // the read ahead failed or was refused: nothing is said for it, the page's own open asks again
      if (mine.early && !mine.loaded) { drop(); chatSync(); return; }
      mine.failed = true;
      render();
      mine.retry = setTimeout(() => { if (mine === st) refresh(); }, mine.delay);
      mine.delay = Math.min(mine.delay * 2, RETRY_MAX_MS);
    } finally {
      mine.reading = false;
    }
    if (mine !== st || mine.failed) return;
    done?.();
    if (mine.again) soon();
    if (!mine.early) settleFocus();
  }
  // app.js openAt, for an entry not drawn here (a reply released into a place already read, a push's link): the thread is read afresh, as after a reset, and
  // settleFocus looks for the entry in it. A newest page alone would not fill a place in the middle of what is held
  function seek() {
    const { name, sid } = st;
    clear();
    st.name = name; st.sid = sid;
    chatScroll.pinned = true; chatScroll.unseen = false;
    wire();
    render();
    refresh();
  }
  // the page before the oldest message held; false when none was added
  async function loadOlderThread() {
    const mine = st, asked = mine.before;
    if (mine.name === null || mine.tail !== null || mine.gone || mine.olderBusy || mine.start || asked === null || state.tab !== "chat" || !pane().clientHeight) return false;
    mine.olderBusy = true; mine.olderFailed = false; mine.olderAt = Date.now();
    paintOlder();
    let page = null;
    try { page = await read(mine.name, "?before=" + asked); } catch { /* shown below */ }
    if (mine !== st) return false;
    mine.olderBusy = false;
    if (!page || !Number.isInteger(page.before)) { mine.olderFailed = true; paintOlder(); return false; }
    if (mine.before !== asked) { paintOlder(); return false; }   // a read of the newest page replaced what is held meanwhile
    const have = new Set(mine.items.map((m) => m.uuid));
    mine.items = page.messages.filter((m) => !have.has(m.uuid)).concat(mine.items);
    mine.before = page.before; mine.start = !!page.start || page.before === 0;
    render();
    return true;
  }
  const olderInReach = () => !!ui && ui.older.isConnected && state.tab === "chat" && !!pane().clientHeight
    && ui.older.getBoundingClientRect().bottom > pane().getBoundingClientRect().top - OLDER_MARGIN;
  // a Search result opened this chat at an entry (app.js openAt): older pages until it is here, then the view's own scroll and light
  async function settleFocus() {
    const mine = st, f = state.focusAt;
    if (!f || f.name !== mine.name || !mine.loaded || mine.focusing) return;
    mine.focusing = true;
    drawOlderNow();   // the entry may be among the messages still being built (inSlices)
    const here = (uuid = f.uuid) => mine.items.some((m) => m.uuid === uuid);
    // an arrived row's answer (`f.answer`) has no line to aim at: paged to until it is here, or until its prompt (`f.prompt`) is: an answer stands after its prompt
    for (let i = 0; i < FOCUS_PAGES && !here() && !(f.prompt && here(f.prompt)) && !mine.start && (f.answer || (f.session === mine.sid && Number.isInteger(f.pos) && mine.before > f.pos)); i++) {
      const added = await loadOlderThread();
      if (mine !== st) return;
      if (!added) break;
    }
    // not in the thread however far it was read (a reply to a turn something else started, a line of an earlier transcript): its own text, shown in place
    if (!here() && Number.isInteger(f.pos)) await borrowEntry(mine, f);
    if (mine !== st) return;
    mine.focusing = false;
    // the thread was read back past where the answer would be and does not have it: the row's prompt instead (a page that failed to read leaves the note)
    if (f.prompt && !here() && (here(f.prompt) || mine.start)) { f.uuid = f.prompt; f.answer = false; }
    state.focusAt = f;
    focusEntry($("#chat"));
  }
  // GET api/chat/thread?entry=: the one message at the Search result's line, drawn with the thread (render puts it where its time does) and marked
  async function borrowEntry(mine, f) {
    let page = null;
    try { page = await read(mine.name, "?entry=" + f.pos + (f.session && f.session !== mine.sid ? "&session=" + encodeURIComponent(f.session) : "")); } catch { /* the note says so */ }
    if (mine !== st || !page || !page.messages.length) return;
    mine.hit = { ...page.messages[0], borrowed: true };
    render();
  }

  /* ---------- drawing ---------- */
  // a question of an AskUserQuestion call, its options numbered as the session's dialog numbers them; words as written, links tappable
  function askedNode(q) {
    const part = (tag, cls, text) => (text ? el(tag, { class: cls }, ...linkNodes(text)) : null);
    return el("div", { class: "cl-ask" }, part("div", "cl-ask-head", q.header), part("div", "cl-ask-q", q.question),
      q.multiSelect ? el("div", { class: "cl-ask-multi", ...tx("chat.ask.multi") }) : null,
      el("ol", { class: "cl-ask-opts" }, ...q.options.map((o) => el("li", {}, part("div", "cl-ask-label", o.label),
        part("div", "cl-ask-desc", o.description), part("pre", "cl-ask-preview", o.preview)))));
  }
  // what a question was answered with, each after its question, as a message on the owner's side
  function answeredNode(b) {
    return el("div", { class: "bubble cl-answer" }, ...b.answers.map((a) => el("div", { class: "cl-answer-one" },
      el("div", { class: "cl-answer-q" }, ...linkNodes(a.question)), el("div", {}, ...linkNodes(a.answer)))));
  }
  // a file a reply sent that is no image: its name and the caption written with it (no route serves the file itself)
  function fileNode(b) {
    return el("div", { class: "cl-file" }, el("div", { class: "sent-file" }, SalaAttach.fileIcon(), el("span", { class: "sf-name", text: b.name })),
      b.caption ? el("div", { class: "cl-file-cap" }, ...linkNodes(b.caption)) : null);
  }
  const OWN = { question: askedNode, answer: answeredNode, file_sent: fileNode };   // the blocks renderMessage draws nothing for
  // the line of a send another one replaced (`changed`, chatview.py): "Changed", and a press on the new answer's time goes to it (one that waits on its ready row
  // is opened from there, pressHeld). Replaced before he read it, "Changed" opens and folds the old words; read already, they stay as they were
  function changedNode(uuid, change) {
    const at = Date.parse(change.at), today = CHAT_YMD.format(at) === CHAT_YMD.format(Date.now());
    const time = today ? CHAT_HM.format(at) : sleptAt(change.at);
    const word = !change.folded ? el("span", { class: "cl-changed-word", ...tx("chat.changed") })
      : el("button", { type: "button", class: "cl-changed-word", "aria-expanded": String(st.unfolded.has(uuid)), ...tx("chat.changed"), onclick: (e) => {
        const open = !st.unfolded.has(uuid);
        if (open) st.unfolded.add(uuid); else st.unfolded.delete(uuid);
        e.currentTarget.setAttribute("aria-expanded", String(open));
        e.currentTarget.closest(".msg").classList.toggle("cl-open", open);
      } });
    const go = () => (change.waiting ? pressHeld({ answer: change.by }) : openAt(st.name, change.by, { chat: true, answer: true }));
    return el("div", { class: "cl-changed" }, word, el("span", { "aria-hidden": "true", text: "\u00b7" }),
      el("button", { type: "button", class: "cl-changed-new", ...tx("chat.changed.new", { time }), onclick: go }));
  }
  const folded = (uuid) => !!st.changed[uuid]?.folded;
  // a message's node, drawn by the session view's own renderMessage and kept while the message is unchanged
  function nodeOf(m) {
    const change = st.changed[m.uuid], sig = JSON.stringify(change ? [m, change] : m), have = st.nodes.get(m.uuid);
    if (have && have.sig === sig) return have.node;
    const frag = document.createDocumentFragment();
    renderMessage(m, { into: frag, older: true });
    let node = frag.firstElementChild;
    const own = m.blocks.filter((b) => OWN[b.kind]);
    if (own.length) {
      if (!node) node = el("div", { class: "msg " + m.role, "data-uuid": m.uuid });   // renderMessage draws nothing for these alone
      node.append(...own.map((b) => OWN[b.kind](b)));
      const questions = own.filter((b) => b.kind === "question");
      if (questions.length) {
        // how to answer: chatlayer.css shows it while no message of the thread follows the question; fitAsks words it
        const how = el("div", { class: "cl-ask-how", ...tx(howKey(questions)) });
        node.clAsks = { questions, nodes: [...node.querySelectorAll(":scope > .cl-ask")], how };
        node.append(how);
      }
    }
    if (m.borrowed && node) {   // not a message of the thread: the note says why it stands here
      node.classList.add("cl-borrowed");
      node.prepend(el("div", { class: "cl-borrowed-note", ...tx("chat.hit.borrowed") }));
    }
    if (m.recovered && node) node.append(el("div", { class: "cl-recovered-note", ...tx("chat.recovered") }));   // the reconcile job wrote it from the transcript (chatview.py)
    if (change && node) {
      if (!change.folded) node.append(changedNode(m.uuid, change));
      else {
        node.classList.add("cl-folded");
        node.classList.toggle("cl-open", st.unfolded.has(m.uuid));
        node.prepend(changedNode(m.uuid, change));
      }
    }
    st.nodes.set(m.uuid, { sig, node });
    return node;
  }
  /* ---------- the open question and the card that answers it ---------- */
  // words alone: the pane breaks its lines anywhere and shows markdown's marks as styles
  const bare = (t) => String(t || "").replace(/[\s*`]+/g, "");
  // the review that ends a call of several questions: it lists each answered question, and its two buttons send or cancel them
  const isReview = (card) => card.kind === "choice" && card.options.length === 2 && card.options[0].label === "Submit answers";
  const previews = (q) => q.options.some((o) => o.preview);
  // true when the shared card (dialogcard.js) is this question's and its buttons can answer it, whether or not it shows the question whole
  function cardAnswers(q, card) {
    if (!card || !bare(q.question) || !bare(card.title).includes(bare(q.question))) return false;
    if (isReview(card)) return true;
    // a question of several answers needs the card of several, whose Send sets the marks and goes on through the pane's row under the options (the card's
    // `button`: "Next" before the call's last question, "Submit" on it); a card of one answer cannot
    if (card.kind !== (q.multiSelect ? "multi" : "choice")) return false;
    // one answer with previews: a number alone only moves that dialog's focus, so only the card the server read as that layout (`preview`, whose number is
    // followed by Enter) answers it; its options are labels, without their descriptions
    const column = !q.multiSelect && previews(q);
    if (column && card.preview !== true) return false;
    return q.options.every((o, i) => {
      const opt = card.options[i];
      if (!opt) return false;
      const shown = bare(opt.label + opt.description);
      return shown.startsWith(bare(o.label)) && (column || shown.includes(bare(o.description)));
    });
  }
  // true when the card answers the question and shows it whole, so the thread draws no second copy. The card draws no preview: the thread's drawing is where
  // the owner reads them
  const onCard = (q, card) => cardAnswers(q, card) && (isReview(card) || !previews(q));
  // the how-to line while the card has said nothing: a number sent from the composer picks an option, except where one number is no answer
  const howKey = (questions) => (questions.some((q) => q.multiSelect || q.options.some((o) => o.preview)) ? "chat.ask.howMulti" : "chat.ask.how");
  // The open question (no message of the thread follows it): what the card carries of it is not drawn a second time, and a message with nothing else to
  // show is hidden whole. Its how-to line shows only while the card can answer none of its questions; once the server has said what the pane shows and
  // no card answers them, the line names the Terminal tab alone. True when anything changed
  function fitAsks() {
    const card = window.SalaQuestionCard ? SalaQuestionCard.standing() : undefined;
    const all = [...$("#chat").querySelectorAll(":scope > .msg:not(.local)")], open = all[all.length - 1];
    let changed = false;
    const hide = (n, on) => { if (n.hidden !== on) { n.hidden = on; changed = true; } };
    for (const n of all) {
      if (!n.clAsks) continue;
      const { questions, nodes, how } = n.clAsks;
      const carried = questions.map((q) => n === open && onCard(q, card));
      nodes.forEach((node, i) => hide(node, carried[i]));
      const key = n === open && card !== undefined ? "chat.ask.howTerm" : howKey(questions);
      if (how.dataset.i18n !== key) { how.dataset.i18n = key; how.textContent = tl(key); changed = true; }
      hide(how, n === open && questions.some((q) => cardAnswers(q, card)));
      hide(n, carried.every(Boolean) && [...n.children].every((c) => c === how || nodes.includes(c)));
    }
    return changed;
  }
  // the card came, went or changed: the open question is fitted to it, the view's place kept
  function cardChanged() {
    if (st.name === null || !ui) return;
    const keep = !chatScroll.pinned && state.tab === "chat" ? scrollAnchor() : null;
    if (!fitAsks()) return;
    if (chatScroll.pinned) { if (state.tab === "chat") scrollToBottom(); }
    else if (keep) restoreAnchor(keep);
    updateJump();
  }

  // #chat holds `want`, in order; only what differs is touched. The session view's own spinner (hidden by chatlayer.css) and its live block of a running
  // "!" command stay, under what is drawn. True when anything moved
  function place(chat, want) {
    const keep = new Set(want);
    let changed = false;
    for (const n of [...chat.children]) if (!keep.has(n) && !n.matches(".inflight, .live-bang, .q-card")) { n.remove(); changed = true; }
    let at = chat.firstElementChild;
    for (const n of want) {
      while (at && at !== n && at.matches(".inflight")) at = at.nextElementSibling;   // hidden here, and left where app.js keeps it
      if (n === at) { at = at.nextElementSibling; continue; }
      chat.insertBefore(n, at);
      changed = true;
    }
    return changed;
  }
  /* The first drawing of a long thread shows its newest messages and builds the older ones after that screen is on view, as the session view does (app.js
     tailStart, inSlices). Not for a reader who has scrolled away, a hidden page (it paints nothing to wait for) or a Search result's entry. */
  // where the first screen starts: the session view's count, and back to the start of a run of replies, so no name line (v3-names.js) comes off a message on screen
  function cutAt(all) {
    let from = tailStart(all);
    while (from > 0 && all[from].role === "assistant") from--;
    return from;
  }
  function startFill(all) {
    st.drawn = true;
    const from = chatScroll.pinned && !document.hidden && !(state.focusAt && state.focusAt.name === st.name) ? cutAt(all) : 0;
    if (!from) return;
    const mine = st;
    mine.tail = all[from].uuid;
    // the nodes are kept (nodeOf), so what is left is whatever has none yet, however the thread changed meanwhile
    const build = (n) => {
      for (const m of mine.items) {
        if (mine.nodes.has(m.uuid)) continue;
        if (!n--) return true;
        nodeOf(m);
      }
      return false;
    };
    // a time zone that arrived meanwhile rewrote the stamps on screen only (app.js retimeStamps), so they are written again over the whole thread
    inSlices(() => mine === st && mine.tail !== null, build, () => { mine.tail = null; render(); retimeStamps(); });
  }
  function emptyLine(key) {
    if (!ui.empty.has(key)) ui.empty.set(key, el("div", { class: "empty", ...tx(key) }));
    return ui.empty.get(key);
  }
  function render() {
    if (st.name === null || !ui) return;
    const chat = $("#chat"), pinned = chatScroll.pinned;
    const keep = !pinned && state.tab === "chat" ? scrollAnchor() : null;
    const pending = state.pending.filter((p) => p.session === st.name && p.node).map((p) => p.node);
    const all = withHit(st.items, st.hit);
    if (!st.drawn && all.length) startFill(all);
    const from = st.tail === null ? 0 : Math.max(all.findIndex((m) => m.uuid === st.tail), 0);
    const drawn = all.slice(from).map((m) => [m, nodeOf(m)]).filter(([, node]) => node);
    // what the answer frames' part (chatanswer.js) puts under a reply that asks for a card of a waiting item (a card marker line): elements of their own, after the message's
    const under = window.SalaAnswerFrame ? SalaAnswerFrame.thread(drawn.map(([m]) => m).filter((m) => !folded(m.uuid)), redraw) : null;      // a folded send asks for no card
    const messages = drawn.flatMap(([m, node]) => [node, ...((under && under.get(m.uuid)) || [])]);
    const paged = st.tail === null && st.loaded && st.before !== null && (messages.length > 0 || !st.start);
    const want = [...(paged ? [ui.older] : []), ...messages];
    if (!messages.length && !pending.length && !st.failed) {
      if (!st.loaded) want.push(emptyLine("app.loadingTranscript"));
      else if (st.start) want.push(emptyLine("app.noMessages"));
    }
    if (st.failed) want.push(ui.fail);
    // the working mark stands between what has reached Claude and what still waits: above the first waiting bubble
    const first = pending.findIndex((n) => n.classList.contains("waiting")), at = first < 0 ? pending.length : first;
    want.push(...pending.slice(0, at), ...(st.busy || st.compacting ? [ui.mark] : []), ...pending.slice(at));
    markCompacting(st.compacting);
    const marked = markIn(st.loaded || st.failed);   // before the scroll below, which then counts the strip's height
    paintOlder();
    const moved = place(chat, want), fitted = fitAsks();
    litAgain(chat);   // a message lit a moment ago and drawn again as a new node stays lit (app.js focusEntry)
    fitTables();   // before the place is put back: a table drawn row by row is taller
    if (moved || fitted || marked) {
      if (pinned) { if (state.tab === "chat") scrollToBottom(); }
      else if (keep) restoreAnchor(keep);
    }
    updateJump();
    ui.olderObs.disconnect();
    if (paged && !st.start && !st.olderFailed) {
      ui.olderObs.observe(ui.older);
      const mine = st;
      requestAnimationFrame(() => { if (mine === st && !mine.olderFailed && olderInReach()) loadOlderThread(); });   // a short page: the next one too
    }
  }
  // the answer frames' part is handed this, and calls it when the items it knows change: the thread drawn again, once it is in and while app.js has no loading line there
  function redraw() {
    const chat = $("#chat");
    if (st.loaded && !st.gone && chat.hasAttribute(IN) && !chat.querySelector(":scope > " + LOADING)) render();
  }
  function paintOlder() {
    if (!ui) return;
    ui.older.textContent = st.olderBusy ? tl("app.older.loading") : st.start ? tl("app.older.start") : st.olderFailed ? tl("app.older.failed") : "";
    ui.older.classList.toggle("at-start", st.start && !st.olderBusy);
  }
  // a message the owner wrote: the interrupt line, a command's output and a question's answer stand on their side of the thread and are none
  const ownWords = (m) => m.role === "user" && !m.interrupt && !m.output && !m.answer;
  // a table that does not fit its column is drawn row by row, each cell after its column's heading
  function fitTables() {
    const tables = [...$("#chat").querySelectorAll(".md table")];
    for (const t of tables) {
      const room = t.parentElement.clientWidth;
      if (!room || t.clRoom === room) continue;   // hidden (measured when it shows), or measured at this width
      t.clRoom = room;
      t.classList.remove("cl-stacked", "cl-labelled");
      if (t.getBoundingClientRect().width <= room + 0.5) continue;
      const head = t.tHead && t.tHead.rows[0] ? [...t.tHead.rows[0].cells].map((c) => c.textContent.trim()) : [];
      const rows = [...t.tBodies].flatMap((b) => [...b.rows]);
      for (const r of rows) [...r.cells].forEach((c, i) => { if (head[i]) c.dataset.label = head[i]; });
      t.classList.add("cl-stacked");
      t.classList.toggle("cl-labelled", head.length > 0 && rows.length > 0);
    }
  }
  function fitSoon() {
    if (ui.fitting || st.name === null) return;
    ui.fitting = true;
    requestAnimationFrame(() => { ui.fitting = false; if (st.name !== null) fitTables(); });
  }
  function remeasure(tables) {
    for (const t of tables) t.clRoom = 0;
    fitSoon();
  }

  function wire() {
    if (ui) return;
    const chat = $("#chat");
    ui = {
      older: el("div", { class: "cl-older", role: "status", "aria-live": "polite" }),
      fail: el("div", { class: "cl-fail", role: "status" }, el("span", tx("app.newer.failed")),
        el("button", { type: "button", ...tx("app.pend.retry"), onclick: () => refresh() })),
      empty: new Map(),
      fitting: false,
      olderObs: new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting) && !st.olderFailed) loadOlderThread(); },
        { root: pane(), rootMargin: `${OLDER_MARGIN}px 0px 0px 0px` }),
    };
    ui.mark = el("div", { class: "cl-mark", role: "status", ...tx("app.working", null, "title"), ...tx("app.working", null, "aria-label") },
      el("span", { class: "spinner" }));
    // a bubble the composer's send adds takes its side of the working mark
    new MutationObserver((records) => {
      if (st.name === null) return;
      // app.js putting its loading line here (the open session opened once more): not in again, also when a message sent right then takes the line away
      if (records.some((r) => [...r.addedNodes].some((n) => n.nodeType === 1 && n.matches(LOADING)))) markIn(false);
      if (ui.mark.parentNode !== chat) return;
      const first = chat.querySelector(":scope > .msg.waiting");
      let over = !!first && ui.mark.nextElementSibling !== first;
      for (let n = ui.mark.nextElementSibling; !first && n && !over; n = n.nextElementSibling) over = n.classList.contains("msg");
      if (over) chat.insertBefore(ui.mark, first);   // no waiting message: at the end
    }).observe(chat, { childList: true });
    new ResizeObserver(fitSoon).observe(chat);
    document.addEventListener("sala:question-card", cardChanged);
    chat.addEventListener("load", (e) => { const t = e.target.closest && e.target.closest(".md table"); if (t) remeasure([t]); }, true);   // an image in a cell
    if (document.fonts) document.fonts.addEventListener("loadingdone", () => remeasure(chat.querySelectorAll(".md table")));
    // the words of a failed read ask for a scroll: up for older messages, down for newer ones
    pane().addEventListener("scroll", () => {
      if (st.name === null) return;
      if (st.olderFailed && olderInReach() && Date.now() - st.olderAt > RETRY_MS) loadOlderThread();
      else if (st.failed && distFromBottom() < NEAR_BOTTOM && Date.now() - st.readAt > RETRY_MS) refresh();
    }, { passive: true });
    // the re-ask for a reply that waits for its Stop hooks (chatthread.py) stops while the page is hidden. A page that shows again reads the newest page: a reply it
    // drew may have been refused and written again since, which no stream event says
    document.addEventListener("visibilitychange", () => {
      if (st.name === null) return;
      if (document.hidden) { clearTimeout(st.later); st.later = 0; }
      else soon();
    });
    SalaI18n.onChange(paintOlder);   // every other word of the layer is rewritten by its data-i18n attribute
  }

  return { takes, sync, early, holds, settling, drop, reword, reset, append, status, take, refresh, seek, mergePage, withHit, onCard, cardAnswers };
})();
