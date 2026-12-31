// Other machines' sessions (peers.py): their rows in the Agents table and their conversations. Off unless the server names peers.
// Their words are drawn as plain text only: no markdown, no links, no pictures, so nothing another machine sends is read as HTML or fetched.
"use strict";

const SalaPeers = (() => {
  const EVERY = 10000, IDLE_EVERY = 60000;
  const KEY = /^peer:[a-z0-9][a-z0-9-]{0,31}:[0-9a-fA-F-]{8,64}$/;
  let listing = { on: false, send: false, peers: [], rows: [] };
  let listTimer = null, view = null;   // view: the open conversation {key, messages, before, start, older, timer, node}

  const isKey = (name) => KEY.test(name || "");
  const rows = () => listing.rows;
  // the machines with no chats here that cannot be read (the others come with the list's hostErrors)
  const errors = () => Object.fromEntries(
    (listing.peers || []).filter((p) => p.error && !p.chat).map((p) => [p.name, p.error]));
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
          const changed = JSON.stringify([got.rows, got.peers]) !== JSON.stringify([listing.rows, listing.peers]);
          listing = got;
          if (changed) overview.redraw();
          if (view) paintBand();
          if (!got.on) wait = IDLE_EVERY;
        }
      } catch { /* the next ask */ }
    }
    listTimer = setTimeout(list, wait);
  }

  function paintHead(key) {
    const r = rowOf(key);
    const name = r ? r.name : view && view.key === key && view.name ? view.name : key.split(":")[1];
    $("#title .name").textContent = name;
    setTitle(name);
    layoutHeader();
  }

  // the band in the composer's place: which machine, and, where typing is on, a box for plain text
  function paintBand() {
    const band = $("#peer-band");
    const machine = view.key.split(":")[1];
    const r = rowOf(view.key);
    const down = !!r && r.unreachable === true;
    const typing = listing.send && !!r && !down && r.sleeping === undefined;
    const how = down ? "down" : String(typing);
    if (band.dataset.key === view.key && band.dataset.typing === how) return;   // what is typed stays
    band.dataset.key = view.key;
    band.dataset.typing = how;
    const line = el("span", { text: down ? tl("app.unreachable.tag")
      : tl(typing ? "app.peer.onTyping" : "app.peer.on", { machine }) });
    if (!typing) return band.replaceChildren(line);
    const box = el("textarea", { id: "peer-text", rows: "2", maxlength: "4000", "aria-label": tl("app.peer.box") });
    const said = el("span", { class: "peer-said", role: "status" });
    const send = el("button", { type: "button", id: "peer-send", text: tl("app.peer.send"), onclick: async () => {
      const key = view.key, text = box.value;
      if (!text.trim()) return;
      send.disabled = true;
      said.textContent = "";
      let ok = false;
      try {
        ok = (await fetch(path(key) + "/send", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) })).ok;
      } catch { /* said below */ }
      send.disabled = false;
      if (ok) box.value = "";
      said.textContent = tl(ok ? "app.peer.sent" : "app.peer.notSent");
      if (ok && view && view.key === key) read();
    } });
    band.replaceChildren(line, box, send, said);
  }

  function blockNode(b) {
    const text = el("pre", { class: "peer-pre", text: b.text || b.input || "" });
    const cut = b.truncated ? el("div", { class: "peer-cut", text: tl("app.peer.cut") }) : null;
    if (b.kind === "text") return el("div", { class: "peer-text" }, el("div", { text: b.text }), cut);
    if (b.kind === "command") return el("span", { class: "cmd", text: b.text });
    const head = b.kind === "tool_use" ? b.name + (b.summary ? " " + b.summary : "")
      : b.kind === "tool_result" ? tl("app.toolResult") : b.kind === "thinking" ? tl("app.thinking") : b.label || "";
    return el("details", { class: "peer-fold" + (b.isError ? " err" : "") }, el("summary", { text: head }), text, cut);
  }

  const messageNode = (m) => el("div", { class: "msg " + (m.role === "user" ? "user" : "assistant") },
    ...(m.role === "user" ? [el("div", { class: "bubble" }, ...m.blocks.map(blockNode))] : m.blocks.map(blockNode)));

  function draw() {
    const chat = $("#chat");
    const bottom = chat.scrollHeight - chat.scrollTop - chat.clientHeight < 40;
    const nodes = view.messages.map(messageNode);
    if (!view.start) nodes.unshift(el("button", { type: "button", class: "peer-older", text: tl("app.peer.older"), onclick: older }));
    if (!view.messages.length) nodes.push(el("div", { class: "empty", text: tl("app.noMessages") }));
    chat.replaceChildren(...nodes);
    if (bottom) chat.scrollTop = chat.scrollHeight;
  }

  async function fetchPage(key, before) {
    try {
      const r = await fetch(path(key) + "/transcript" + (before == null ? "" : "?before=" + before), { cache: "no-store" });
      return r.ok ? await r.json() : null;
    } catch { return null; }
  }

  // the newest page, again every EVERY while the reader has asked for no older one
  async function read() {
    const v = view;
    if (!v) return;
    clearTimeout(v.timer);
    if (!document.hidden && !v.older) {
      const d = await fetchPage(v.key, null);
      if (view !== v || state.selected !== v.key) return;
      if (d && !v.older) {
        const same = JSON.stringify(d.messages) === v.drawn;
        Object.assign(v, { messages: d.messages, before: d.before, start: d.start, name: d.session.name, drawn: JSON.stringify(d.messages) });
        if (!same) draw();
        paintHead(v.key);
      } else if (!d && !v.messages) {
        const r = rowOf(v.key);
        $("#chat").replaceChildren(el("div", { class: "empty", text: r && r.unreachable
          ? tl("app.unreachable.note", { name: r.name, machine: r.tag || r.machine }) : tl("app.peer.failed") }));
      }
    }
    v.timer = setTimeout(read, EVERY);
  }

  async function older() {
    const v = view;
    v.older = true;
    const d = await fetchPage(v.key, v.before);
    if (view !== v || !d) return;
    const chat = $("#chat"), from = chat.scrollHeight - chat.scrollTop;
    v.messages = [...d.messages, ...v.messages];
    v.before = d.before;
    v.start = d.start;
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
    view = { key, messages: null, before: null, start: true, older: false, drawn: "" };
    state.current = null;
    $("#title .dot").className = "dot";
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

  // once app.js is in (a redraw calls into it), and only where the server says there is something to ask for
  addEventListener("DOMContentLoaded", () => { if (document.documentElement.dataset.peers) list(); });
  return { isKey, rows, errors, show, leave, paintHead, messageNode };
})();
window.SalaPeers = SalaPeers;
