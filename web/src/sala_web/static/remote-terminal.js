// The terminal of a session on another machine (remote-terminal.html?host=<name>&pid=<n>&sid=<session id>): its pane's text, and what is
// typed here sent to that pane. Text only: nothing the other machine says is read as HTML.
// With ?host=<name>&shell=1 it is that machine's shell (SALA_SHELL_HOST), in the Shell drawer or as its full-size page.
"use strict";

(() => {
  const q = new URLSearchParams(location.search);
  const host = q.get("host") || "", pid = q.get("pid") || "", sid = q.get("sid") || "", shell = q.get("shell") === "1";
  const framed = window.parent !== window;
  const screen = document.getElementById("screen"), state = document.getElementById("state");
  const box = /** @type {HTMLTextAreaElement} */ (document.getElementById("keys"));
  SalaI18n.setLang(q.get("lang"));
  state.textContent = tl("term.remote.connecting");
  if (!host || (!shell && (!/^\d+$/.test(pid) || !sid))) { state.textContent = tl("term.remote.none"); return; }
  const at = new URL(shell ? `../api/shell/tty?host=${encodeURIComponent(host)}`
    : `../api/s/${pid}/tty?host=${encodeURIComponent(host)}&sid=${encodeURIComponent(sid)}`, location.href);
  at.protocol = at.protocol === "https:" ? "wss:" : "ws:";
  // A socket a restart closes is opened again for KEEP_MS, as a tap is kept (address.js), before it says it is gone. What
  // was typed and not yet sent is dropped: the pane it was typed at may not be what comes back.
  const KEEP_MS = 20000, AGAIN_MS = 2000;
  let ws, downAt = 0, queued = "", gone = false;
  const open = () => {
    ws = new WebSocket(at);
    ws.onmessage = (e) => {
      const d = JSON.parse(e.data);
      const atEnd = screen.scrollHeight - screen.scrollTop - screen.clientHeight < 20;
      screen.textContent = shell ? d.screen.replace(/\n+$/, "") : d.screen;   // a new shell's prompt is at the top of an empty pane
      if (atEnd) screen.scrollTop = screen.scrollHeight;
      state.textContent = d.input ? host : tl("term.remote.readOnly", { host });
      box.disabled = !d.input;
      if (downAt && (!shell || document.hasFocus())) box.focus();   // disabling it took the focus
      downAt = 0;
    };
    ws.onclose = (e) => {
      box.disabled = true;
      queued = "";
      downAt = downAt || Date.now();
      if (Date.now() - downAt + AGAIN_MS >= KEEP_MS) { gone = true; state.textContent = e.reason || tl("term.remote.gone"); return; }
      state.textContent = tl("app.st.opening");
      setTimeout(open, AGAIN_MS);
    };
  };
  open();
  // Front and farterm.py close a socket that sends a frame over 4096 characters or types faster than their rates (40
  // frames a second, 120 at once; 2048 bytes a second, 16384 at once), and one frame's bytes must also fit in one tmux
  // command. So typing and pastes leave through one queue, under those limits with room for frames that arrive bunched.
  const FRAME = 2048, BYTES_S = 1536, BYTES_MAX = 8192, FRAMES_S = 20, FRAMES_MAX = 60;
  let bytes = BYTES_MAX, frames = FRAMES_MAX, filled = performance.now(), timer = 0;
  const pump = () => {
    timer = 0;
    const now = performance.now(), passed = (now - filled) / 1000;
    filled = now;
    bytes = Math.min(BYTES_MAX, bytes + passed * BYTES_S);
    frames = Math.min(FRAMES_MAX, frames + passed * FRAMES_S);
    while (queued && ws.readyState === WebSocket.OPEN) {
      let size = 0, end = 0;
      for (const c of queued) {      // by code point, so a surrogate pair stays in one frame
        const n = c.codePointAt(0), width = n < 0x80 ? 1 : n < 0x800 ? 2 : n < 0x10000 ? 3 : 4;
        if (size + width > FRAME) break;
        size += width;
        end += c.length;
      }
      if (size > bytes || frames < 1) {
        timer = setTimeout(pump, 1000 * Math.max((size - bytes) / BYTES_S, (1 - frames) / FRAMES_S));
        return;
      }
      ws.send(JSON.stringify({ keys: queued.slice(0, end) }));
      queued = queued.slice(end);
      bytes -= size;
      frames -= 1;
    }
  };
  const send = (keys) => { if (keys) { queued += keys; if (!timer) pump(); } };
  const NAMED = { Enter: "\r", Backspace: "\x7f", Tab: "\t", Escape: "\x1b", ArrowUp: "\x1b[A", ArrowDown: "\x1b[B",
                  ArrowRight: "\x1b[C", ArrowLeft: "\x1b[D", Home: "\x1b[H", End: "\x1b[F", Delete: "\x1b[3~",
                  PageUp: "\x1b[5~", PageDown: "\x1b[6~" };
  box.addEventListener("keydown", (e) => {
    if (e.isComposing) return;
    let keys = e.key === "Tab" && e.shiftKey ? "\x1b[Z" : NAMED[e.key];
    if (e.ctrlKey && /^[a-z]$/i.test(e.key) && e.key.toLowerCase() !== "v") keys = String.fromCharCode(e.key.toLowerCase().charCodeAt(0) - 96);
    if (keys) { e.preventDefault(); send(keys); }
  });
  const flush = () => { send(box.value.replace(/\n/g, "\r")); box.value = ""; };
  box.addEventListener("input", (e) => { if (!e.isComposing) flush(); });
  box.addEventListener("compositionend", flush);
  if (!shell || !framed) box.focus();   // in the drawer the page decides whether the frame takes the focus
  if (!shell) return;
  // What the Shell drawer (app.js) does to a ttyd frame, it does here too: its key row's keys come as messages of this origin, in tmux's
  // names, and its Paste reaches `term` (termclip.js useTerminal).
  const TMUX = { Up: "ArrowUp", Down: "ArrowDown", Left: "ArrowLeft", Right: "ArrowRight", BSpace: "Backspace" };
  const bytesOf = (key) => /^C-[a-z]$/.test(key) ? String.fromCharCode(key.charCodeAt(2) - 96) : NAMED[TMUX[key] || key] || "";
  const put = (keys) => { if (!box.disabled && ws.readyState === WebSocket.OPEN) send(keys); };
  window.addEventListener("message", (e) => {
    if (e.origin === location.origin && e.source === window.parent) put(bytesOf(String(e.data?.salaShellKey || "")));
  });
  window.addEventListener("focus", () => { if (document.activeElement === document.body) box.focus(); });
  const term = { paste: (text) => put(text.replace(/\r?\n/g, "\r")), input: put, focus: () => box.focus(), get gone() { return gone; } };
  Object.assign(window, { term });
})();
