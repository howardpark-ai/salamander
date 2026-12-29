// Other machines' sessions (peers.py): their rows in the Agents table and their conversations. Off unless the server names peers.
// Their words become text nodes only: markdown is drawn from the parser's tokens, never through HTML, and a link, a picture and raw HTML stay the
// characters they are, so nothing another machine sends is read as HTML or fetched.
"use strict";

const SalaPeers = (() => {
  const EVERY = 10000, BUSY_EVERY = 2000, IDLE_EVERY = 60000;
  const KEY = /^peer:[a-z0-9][a-z0-9-]{0,31}:[0-9a-fA-F-]{8,64}$/;
  let listing = { on: false, send: false, peers: [], rows: [] };
  let listTimer = null, view = null;   // view: the open conversation {key, messages, before, start, older, lost, drawn, nodes, timer}
  const waiting = new Map();   // key -> what was sent from here and is not yet in that conversation: {text, at, seen, status, why}
  const queues = new Map();    // key -> the last send's promise: one at a time, in the order they were typed

  const isKey = (name) => KEY.test(name || "");
  const rows = () => listing.rows;
  const rowOf = (key) => listing.rows.find((r) => r.key === key);
  const path = (key) => "api/peers/" + encodeURIComponent(key.slice("peer:".length));

  async function list() {
    clearTimeout(listTimer);
    let wait = EVERY;
    if (!document.hidden) {
      try {
        const r = await fetch("api/peers", { cache: "no-store" });
        if (r.status === 403 || r.status === 404) return;   // not an account that may see them: asked once
        if (r.ok) {
          const got = await r.json();
          const changed = JSON.stringify(got.rows) !== JSON.stringify(listing.rows);
          listing = got;
          if (changed) overview.redraw();
          if (view) { paintBand(); paintState(); }
          if (!got.on) wait = IDLE_EVERY;
        }
      } catch { /* the next ask */ }
    }
    listTimer = setTimeout(list, wait);
  }

  const DOT = { working: "busy", "needs input": "waiting", idle: "idle", shell: "shell", sleeping: "sleeping" };
  function paintState() {
    const r = rowOf(view.key), status = r ? (r.sleeping === undefined ? r.status : "sleeping") : "";
    $("#title .dot").className = "dot " + (DOT[status] || "");
    if (view.messages) draw();
  }

  function paintHead(key) {
    const r = rowOf(key);
    const name = r ? r.name : view && view.key === key && view.name ? view.name : key.split(":")[1];
    $("#title .name").textContent = name;
    setTitle(name);
    layoutHeader();
  }

  // the band in the composer's place: which machine, and, where typing is on, a box for text and the composer's own attach part for pictures and files
  function paintBand() {
    const band = $("#peer-band");
    const machine = view.key.split(":")[1];
    const r = rowOf(view.key);
    const typing = listing.send && !!r && r.sleeping === undefined;
    if (band.dataset.key === view.key && band.dataset.typing === String(typing)) return;   // what is typed stays
    band.dataset.key = view.key;
    band.dataset.typing = String(typing);
    const line = el("span", { text: tl(typing ? "app.peer.onTyping" : "app.peer.on", { machine }) });
    if (!typing) return band.replaceChildren(line);
    const key = view.key;
    const box = el("textarea", { id: "peer-text", rows: "2", maxlength: "4000", "aria-label": tl("app.peer.box") });
    box.value = draft(key);
    box.addEventListener("input", () => draft(key, box.value));
    const said = el("span", { class: "peer-said", role: "status" });
    let att = null;
    const ready = () => { send.disabled = !!att?.isUploading(); };
    const go = () => {
      const uploads = att.getUploads().filter((u) => u.name).map((u) => u.name);
      // not before the conversation is read: what is in it now tells the sent one apart
      if (att.isUploading() || (!box.value.trim() && !uploads.length) || !view?.messages) return;
      post(key, { text: box.value, uploads });
      box.value = "";
      draft(key, "");
      att.clear();
      said.textContent = "";
    };
    // as in the composer: Enter sends on a desktop; on a touch screen it is a new line. Never during an input method's composition
    box.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" || e.shiftKey || e.isComposing || e.keyCode === 229 || (touchMode.matches && !e.ctrlKey && !e.metaKey)) return;
      e.preventDefault();
      go();
    });
    const send = el("button", { type: "button", id: "peer-send", text: tl("app.peer.send"), onclick: go });
    const row = el("div", { class: "peer-row" }, box);
    band.replaceChildren(line, row, said);
    att = SalaAttach.create(row, {
      endpoint: path(key) + "/upload",
      fetch: apiFetch,
      // appconst.PEER_FILE_MAX and peer_guard.ATTACHED_MAX; no pieces: the other machine takes a file in one request
      limits: { perFile: 64 * 1024 * 1024, chunkOver: 64 * 1024 * 1024, maxFiles: 8 },
      t: tl,
      onChange: ready,
      onStatus: (msg) => { said.textContent = typeof msg === "function" ? msg() : msg; },
      onUnauthorized: () => window.SalaSignin?.check(),
      dropTarget: row,
      renderSend: (slot) => slot.append(send),
    });
    att.bindPaste(box);
  }

  const draftAt = (key) => "salaweb.peerdraft." + key;   // not the composer's key: it clears that one for a view whose editor is empty
  function draft(key, text) {
    try {
      if (text === undefined) return localStorage.getItem(draftAt(key)) || "";
      if (text) localStorage.setItem(draftAt(key), text); else localStorage.removeItem(draftAt(key));
    } catch { /* a browser that keeps nothing */ }
    return "";
  }

  const idOf = (m) => m.uuid || m.ts + JSON.stringify(m.blocks);
  const typedIn = (m) => (m.role === "user" ? m.blocks.filter((b) => b.kind === "text").map((b) => b.text).join("\n") : "");
  // a picture stands in a prompt as "[Image #N]" (or "[Image]", peers.py); the words around it are what was typed
  const words_of = (t) => t.replace(/\[Image(?: #\d+)?\]/g, " ").replace(/\s+/g, " ").trim();

  // what was sent from here and is now in the conversation gives its place to the conversation's own copy. The same words first; else, as in a
  // local chat, a new message of the owner's takes the oldest one the machine accepted
  function settle(v) {
    let left = waiting.get(v.key) || [];
    const taken = new Set();
    for (const exact of [true, false]) {
      left = left.filter((p) => {
        if (!exact && p.status !== "sent") return true;
        const m = v.messages.find((x) => {
          const t = typedIn(x), id = idOf(x);
          return t && !taken.has(id) && !p.seen.has(id) && !(Date.parse(x.ts) < p.at - 120000) && (!exact || words_of(t) === words_of(p.text));
        });
        if (m) taken.add(idOf(m));
        return !m;
      });
    }
    waiting.set(v.key, left);
    for (const p of waiting.get(v.key)) for (const id of taken) p.seen.add(id);
  }

  function post(key, said, again) {
    const p = again || { ...said, at: Date.now(), seen: new Set(view.messages.map(idOf)) };
    if (!again) waiting.set(key, [...(waiting.get(key) || []), p]);
    Object.assign(p, { status: "sending", why: "" });
    redraw(key, true);
    const run = async () => {
      try {
        const r = await fetch("api/peers/" + encodeURIComponent(key.slice(5)) + "/send", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(p.uploads.length ? { text: p.text, uploads: p.uploads } : { text: p.text }) });
        const d = await r.json().catch(() => ({}));
        // "duplicate": the machine typed these words a moment ago, so they are in
        if (r.ok || d.why === "duplicate") p.status = "sent";
        else Object.assign(p, { status: "failed", why: refusal(d, r) });
      } catch { Object.assign(p, { status: "failed", why: tl("app.pend.why.noNet") }); }
      redraw(key);
      if (view?.key === key) read();
    };
    queues.set(key, (queues.get(key) || Promise.resolve()).then(run));
  }

  const WHY = ["dialog", "inputBox", "noInput", "noPane", "notLive", "tmux"];
  function refusal(d, r) {
    if (WHY.includes(d.why)) return tl("app.pend.why." + d.why);
    if (d.why === "notTaken") return tl("app.pend.notTaken");
    return tl("app.peer.refused", { reason: d.error || d.why || r.status });
  }

  function redraw(key, down) {
    if (view?.key !== key || !view.messages) return;
    draw();
    if (down) $("#chat").scrollTop = $("#chat").scrollHeight;
  }

  function pendingNode(p, v) {
    const shown = [...p.uploads.map((u) => u.includes("/") ? "[" + u.split("/")[1] + "]" : "[Image]"), p.text].filter((x) => x.trim()).join("\n");
    const box = el("div", { class: "msg user local pending " + p.status }, el("div", { class: "bubble", text: shown }));
    if (p.status === "failed") {
      box.append(el("div", { class: "note err", text: p.why }), el("div", { class: "note-actions" },
        el("button", { type: "button", class: "peer-retry", text: tl("app.pend.retry"), onclick: () => post(v.key, p, p) }),
        el("button", { type: "button", text: tl("app.pend.dismiss"), onclick: () => { waiting.set(v.key, waiting.get(v.key).filter((x) => x !== p)); redraw(v.key); } })));
    } else box.append(el("div", { class: "note", text: tl(p.status === "sending" ? "app.pend.sending" : "app.peer.sent") }));
    return box;
  }

  /* ---------- an answer's markdown, from the parser's tokens to text nodes ---------- */
  // every kind not named here (a link, a picture, raw HTML) is shown as the characters that were written
  const inline = (tokens) => (tokens || []).map((t) => {
    if (t.type === "strong" || t.type === "em" || t.type === "del") return el(t.type, {}, ...inline(t.tokens));
    if (t.type === "codespan") return el("code", { text: t.raw.replace(/^(`+) ?([\s\S]*?) ?\1$/, "$2") });
    if (t.type === "br") return el("br");
    if (t.type === "escape") return t.raw.slice(1);
    if (t.type === "text" && t.tokens) return el("span", {}, ...inline(t.tokens));
    return t.raw;
  });
  const block = (t) => {
    switch (t.type) {
      case "space": return null;
      case "paragraph": return el("p", {}, ...inline(t.tokens));
      case "text": return el("span", {}, ...inline(t.tokens || [t]));
      case "heading": return el("h" + t.depth, {}, ...inline(t.tokens));
      case "hr": return el("hr");
      case "blockquote": return el("blockquote", {}, ...blocks(t.tokens));
      case "code": return el("div", { class: "codebox" }, el("pre", {}, el("code", { text: t.text })), copyButton(t.text, "code-copy"));
      case "list": return el(t.ordered ? "ol" : "ul", t.ordered && t.start !== 1 ? { start: String(t.start) } : {},
        ...t.items.map((i) => el("li", {}, ...(i.task ? [i.checked ? "\u2611 " : "\u2610 "] : []), ...blocks(i.tokens))));
      case "table": return el("table", {},
        el("thead", {}, el("tr", {}, ...t.header.map((c) => el("th", {}, ...inline(c.tokens))))),
        el("tbody", {}, ...t.rows.map((row) => el("tr", {}, ...row.map((c) => el("td", {}, ...inline(c.tokens)))))));
      default: return el("p", { text: t.raw });
    }
  };
  const blocks = (tokens) => tokens.map(block).filter(Boolean);
  function words(text) {
    try {
      if (window.marked) return el("div", { class: "md" }, ...blocks(marked.lexer(text, { gfm: true, breaks: true })));
    } catch { /* too deeply nested, or the parser gave up: the characters as they came */ }
    return el("div", { class: "peer-plain", text });
  }

  function blockNode(b, role) {
    const text = el("pre", { class: "peer-pre", text: b.text || b.input || "" });
    const cut = b.truncated ? el("div", { class: "peer-cut", text: tl("app.peer.cut") }) : null;
    if (b.kind === "text") return el("div", { class: "peer-text" }, role === "assistant" ? words(b.text) : el("div", { class: "peer-plain", text: b.text }), cut);
    if (b.kind === "command") return el("span", { class: "cmd", text: b.text });
    const head = b.kind === "tool_use" ? b.name + (b.summary ? " " + b.summary : "")
      : b.kind === "tool_result" ? tl("app.toolResult") : b.kind === "thinking" ? tl("app.thinking") : b.label || "";
    return el("details", { class: "peer-fold" + (b.isError ? " err" : "") }, el("summary", { text: head }), text, cut);
  }

  function messageNode(m) {
    const parts = m.blocks.map((b) => blockNode(b, m.role));
    const said = m.blocks.filter((b) => b.kind === "text").map((b) => b.text).join("\n\n");
    return el("div", { class: "msg " + (m.role === "user" ? "user" : "assistant") },
      ...(m.role === "user" ? [el("div", { class: "bubble" }, ...parts)] : parts), ...(said ? [copyBar(said, m.ts)] : []));
  }

  // a message drawn before keeps its node, so a fold the reader opened and the text he selected stay through the next read
  function draw() {
    const chat = $("#chat"), v = view;
    const bottom = chat.scrollHeight - chat.scrollTop - chat.clientHeight < 40;
    settle(v);
    const kept = new Map();
    const nodes = v.messages.map((m) => {
      const as = JSON.stringify(m), node = v.nodes.get(as) || messageNode(m);
      kept.set(as, node);
      return node;
    });
    v.nodes = kept;
    if (!v.start) nodes.unshift(el("button", { type: "button", class: "peer-older", text: tl("app.peer.older"), onclick: older }));
    const sent = waiting.get(v.key) || [];
    if (!v.messages.length && !sent.length) nodes.push(el("div", { class: "empty", text: tl("app.noMessages") }));
    nodes.push(...sent.map((p) => pendingNode(p, v)));
    const status = rowOf(v.key)?.status;
    const note = v.lost ? "app.peer.lost" : status === "needs input" ? "app.peer.dialog" : status === "working" ? "app.peer.working" : "";
    if (note) nodes.push(el("div", { class: "peer-note", role: "status", text: tl(note) }));
    chat.replaceChildren(...nodes);
    if (bottom) chat.scrollTop = chat.scrollHeight;
  }

  async function fetchPage(key, before) {
    try {
      const r = await fetch(path(key) + "/transcript" + (before == null ? "" : "?before=" + before), { cache: "no-store" });
      return r.ok ? await r.json() : null;
    } catch { return null; }
  }

  // the newest page, read again and again: sooner while an answer is on its way. Older pages read before stay above it
  async function read() {
    const v = view;
    if (!v) return;
    clearTimeout(v.timer);
    if (!document.hidden) {
      const d = await fetchPage(v.key, null);
      if (view !== v || state.selected !== v.key) return;
      clearTimeout(v.timer);   // a read started meanwhile has set its own
      if (d) {
        const at = v.messages && d.messages.length ? v.messages.findIndex((m) => idOf(m) === idOf(d.messages[0])) : -1;
        const messages = at > 0 ? [...v.messages.slice(0, at), ...d.messages] : d.messages;
        if (at <= 0) Object.assign(v, { before: d.before, start: d.start });
        const drawn = JSON.stringify(messages), same = drawn === v.drawn && !v.lost;
        Object.assign(v, { messages, name: d.session.name, drawn, lost: false });
        if (!same) draw();
        paintHead(v.key);
      } else if (!v.messages) {
        $("#chat").replaceChildren(el("div", { class: "empty", text: tl("app.peer.failed") }));
      } else if (!v.lost) {
        v.lost = true;
        draw();
      }
    }
    const last = v.messages?.at(-1);
    const awaited = !v.lost && (rowOf(v.key)?.status === "working" || last?.role === "user" || (waiting.get(v.key) || []).some((p) => p.status !== "failed"));
    v.timer = setTimeout(read, awaited ? BUSY_EVERY : EVERY);
  }

  async function older() {
    const v = view;
    if (!v?.messages || v.start || v.reading) return;
    v.reading = true;
    const d = await fetchPage(v.key, v.before);
    v.reading = false;
    if (view !== v || !d) return;
    const chat = $("#chat"), from = chat.scrollHeight - chat.scrollTop;
    Object.assign(v, { messages: [...d.messages, ...v.messages], before: d.before, start: d.start });
    v.drawn = JSON.stringify(v.messages);
    draw();
    chat.scrollTop = chat.scrollHeight - from;
  }

  function leave() {
    if (view) clearTimeout(view.timer);
    view = null;
    delete $("#peer-band").dataset.key;
  }

  function show(key) {
    leave();
    view = { key, messages: null, before: null, start: true, lost: false, drawn: "", nodes: new Map() };
    state.current = null;
    $("#title .dot").className = "dot " + (DOT[rowOf(key)?.status] || "");
    $("#title .dot").title = "";
    clearHeaderBadges();
    titleBar.status.replaceChildren(el("span", { class: "pill", text: key.split(":")[1] }));
    paintHead(key);
    paintBand();
    $("#chat").replaceChildren(el("div", { class: "empty", text: tl("app.peer.loading") }));
    olderReset(null);
    updateJump();
    read();
  }

  // back on screen, or the network is back: read at once, not at the next turn of the clock
  const wake = () => { if (view && !document.hidden) read(); };
  addEventListener("online", wake);
  document.addEventListener("visibilitychange", wake);
  // scrolled near the top: the older page, as a local chat loads it
  addEventListener("DOMContentLoaded", () => $("#chat").addEventListener("scroll", () => { if (view && $("#chat").scrollTop < 100) older(); }, { passive: true }));

  // once app.js is in (a redraw calls into it), and only where the server says there is something to ask for
  addEventListener("DOMContentLoaded", () => { if (document.documentElement.dataset.peers) list(); });
  return { isKey, rows, show, leave, paintHead };
})();
window.SalaPeers = SalaPeers;
