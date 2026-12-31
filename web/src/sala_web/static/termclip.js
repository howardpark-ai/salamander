"use strict";
/* What the pages that show a ttyd terminal share (the main page's Terminal tab and Shell drawer, and terminal.html, the full-size
   page): the clipboard code for the terminal inside the frame, and the Shell's phone key row. Loaded before app.js; app.js uses copyText for its copy buttons too.

   ttyd 1.7.7's own page copies nothing from tmux and pastes nothing on Ctrl+V, so a ttyd page that is not framed by one of these
   pages has none of it. ttyd's page is same-origin with ours and exposes its xterm.js as window.term; hookTerminalClipboard puts
   three things on it: the OSC 52 copy, the Copy button for a copy the browser refused, and Ctrl+V as a paste.

   hookTerminalFont (every frame: the Terminal tab, the Shell drawer, terminal.html for any session) draws the terminal in D2Coding 14px
   (ttyd's own default face has no Korean glyphs). hookShellTerminal (the Shell drawer's frame, and terminal.html when it shows the Shell
   session; no other frame) adds a key log, what the keyboard sends to the terminal, for the Hangul/English key. */

async function copyText(text) {
  try {
    if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return true; }
  } catch { /* framed or not focused: fall back */ }
  try {
    const ta = document.createElement("textarea");
    ta.readOnly = true;
    ta.style.cssText = "position:fixed;top:0;left:0;width:1px;height:1px;opacity:0";
    ta.value = text;
    document.body.append(ta);
    ta.select();
    const ok = document.execCommand("copy");
    ta.remove();
    return ok;
  } catch { return false; }
}

// Copy from a terminal: a one-time code selected with the mouse never reached the Windows clipboard.
// tmux (set-clipboard on) hands a selection to the terminal as OSC 52 ("ESC ] 52 ; <where> ; <base64> BEL"), but ttyd 1.7.7's
// page registers no handler for 52 and loads no clipboard addon, so the sequence was dropped. Register the missing handler on
// the frame's window.term and put the text on the clipboard with copyText. The page builds `term` a moment after the frame
// loads, so the hook polls (10 s at most); a reloaded frame has a new term and is hooked again, a term already hooked is left alone.
const osc52Hooked = new WeakSet();
// OSC 52's data is "<where>;<base64>" (where: c, p, s, 0-7 or empty); null for a query ("?"), empty or invalid base64
function osc52Text(data) {
  const i = String(data).indexOf(";");
  if (i < 0) return null;
  const b64 = String(data).slice(i + 1).trim();
  if (!b64 || b64 === "?") return null;
  try {
    const bin = atob(b64);
    const text = new TextDecoder("utf-8", { fatal: true }).decode(Uint8Array.from(bin, (c) => c.charCodeAt(0)));
    return text || null;
  } catch { return null; }
}

// Ctrl+V in a terminal pastes (Windows and Linux). xterm.js turns every Ctrl+<letter> keydown into the control character
// (Ctrl+V is 0x16) and cancels the event, so the browser never fires `paste`; Shift+Insert is left alone, which is why only that
// one pasted. ttyd 1.7.7 attaches no key handler of its own, so the app attaches one on the frame's term: for Ctrl+V (Shift may be
// held, so Ctrl+Shift+V pastes too; no Alt, which AltGr sets on some layouts, and no Meta) it returns false, xterm then does
// nothing with the key and does not cancel it, and the browser's own paste reaches xterm's textarea. Every other key, Ctrl+C
// included, still goes to the pane. Not preventDefault: the browser's default is the paste. On a Mac Cmd+V already pastes and
// Ctrl+V is left to xterm. The trade-off: a literal ^V (vim's block-visual mode, the shell's quoted-insert) can no longer be
// typed into the pane from the browser on Windows or Linux.
const macLike = () => /Mac|iPhone|iPad|iPod/.test(navigator.platform || navigator.userAgent || "");
function ctrlVPastes(ev) {
  return ev.type === "keydown" && ev.ctrlKey && !ev.altKey && !ev.metaKey
    && typeof ev.key === "string" && ev.key.toLowerCase() === "v" && !macLike();
}
// A selection that could not be put on the clipboard. Chrome lets a page write to the clipboard only within about 5 s of a
// click or key press, and a drag counts from its mouse-down, not its mouse-up: a drag that took longer (a long selection in the
// Shell drawer, where holding the mouse at the edge scrolls the pane) reaches the clipboard code after the window has closed, and
// both navigator.clipboard and execCommand refuse. The text is kept and a Copy button is offered over the terminal: its click
// is a fresh gesture, which is what the write needs, so nothing expires the offer. It goes away on its click, when a newer
// selection replaces it, when a key is typed in that terminal (keydown inside the frame), or when the frame loads another page.
function offerTerminalCopy(frame, text) {
  const host = frame.parentElement;
  if (!host || !frame.isConnected) return;
  host.querySelector(".term-copy-offer")?.remove();
  const note = document.createElement("span");
  note.textContent = tl("term.copyOffer");
  const btn = document.createElement("button");
  btn.type = "button";
  btn.textContent = tl("common.copy");
  const box = document.createElement("div");
  box.className = "term-copy-offer";
  box.setAttribute("role", "status");
  box.append(note, btn);
  let doc = null;
  try { doc = frame.contentDocument; } catch { /* cross-origin */ }
  const gone = () => {
    box.remove();
    frame.removeEventListener("load", gone);
    if (doc) doc.removeEventListener("keydown", gone, true);
    obs.disconnect();
  };
  const obs = new MutationObserver(() => { if (!box.isConnected) gone(); });   // replaced by a newer offer
  frame.addEventListener("load", gone);
  if (doc) doc.addEventListener("keydown", gone, true);
  btn.addEventListener("click", async () => {
    const ok = await copyText(text);
    note.textContent = tl(ok ? "term.copied" : "term.copyFailed");
    btn.remove();
    setTimeout(gone, 1600);
  });
  host.append(box);
  obs.observe(host, { childList: true });
}
// A frame of a linked machine's terminal (data-vm, its name) sets the clipboard only while it is the one in front of the reader: the page
// is seen and focused, the focus is in this frame, and the frame is drawn (a closed drawer and a tab not shown are not).
function terminalInFront(frame) {
  return document.visibilityState === "visible" && document.hasFocus() && document.activeElement === frame && frame.getClientRects().length > 0;
}
function hookTerminalClipboard(frame) {
  let timer = null;
  const tryHook = (t0) => {
    timer = null;
    if (!frame.isConnected) return;
    let term = null;
    try { term = frame.contentWindow && frame.contentWindow.term; } catch { /* cross-origin (a ttyd elsewhere): nothing to hook */ return; }
    if (term && term.parser && typeof term.parser.registerOscHandler === "function") {
      if (osc52Hooked.has(term)) return;
      osc52Hooked.add(term);
      try {
        term.parser.registerOscHandler(52, (data) => {
          const text = osc52Text(data);
          if (text && (!frame.dataset.vm || terminalInFront(frame))) copyText(text).then((ok) => { if (!ok) offerTerminalCopy(frame, text); }, () => {});
          return true;
        });
      } catch { /* the terminal works without it */ }
      try {
        if (typeof term.attachCustomKeyEventHandler === "function") term.attachCustomKeyEventHandler((ev) => !ctrlVPastes(ev));
      } catch { /* the terminal works without it */ }
      return;
    }
    if (Date.now() - t0 < 10000) timer = setTimeout(() => tryHook(t0), 250);
  };
  const start = () => { if (timer) clearTimeout(timer); tryHook(Date.now()); };
  frame.addEventListener("load", start);
  start();
}


// ---- The terminal's face (hookTerminalFont) and the Shell's key log (hookShellTerminal) ----

// The font file is the one the pages themselves load (static/fonts, @font-face in index.html), by the versioned address the page's
// <meta name="sala-term-font"> names, so the browser keeps one copy. ttyd's frame is served from /tty/, so a relative URL would
// resolve there: the address is made absolute from the page's base, which also keeps whatever path prefix the app is served under.
const TERM_FONT_URL = (() => {
  const named = document.querySelector?.('meta[name="sala-term-font"]')?.content || "static/fonts/D2Coding-Regular.woff2";
  try { return new URL(named, document.baseURI).href; } catch { return named; }
})();
const TERM_FONT_FAMILY = '"D2Coding", Consolas, monospace';
const TERM_FONT_SIZE = 14;

// D2Coding draws a Korean letter exactly two cells wide. xterm.js measures a cell from the font in use when an option changes, so the
// face is loaded in the frame's own document FIRST (font-display: block, no flash of another face), then set on the term, which re-measures,
// and the terminal is fitted again: the columns and rows then follow the new cell size, and ttyd's resize handler tells the pane.
// size-adjust: 100.2% is not a look: D2Coding's advance at 14px is 7px, which Chrome measures as 6.99997, and xterm floors the cell to whole device
// pixels (6, not 7: every letter drawn on a 6px grid, squeezed and overlapping). Two tenths of a percent of advance (a few hundredths of a pixel)
// put the measure safely over the whole pixel, at 100%, 200% and 300% display scaling alike; the letters do not change.
// The face is set once per term, and that holds across a reconnect of the same term: ttyd 1.7.7 re-applies its preferences on every connect, but
// the page's own defaults (13px, Consolas) live in the Terminal's constructor options, not in those preferences, so they carry no font unless
// the server is started with `-t fontSize=...` / `-t fontFamily=...` or the page URL has `?fontSize=`. Nothing here sets either (checked against
// the real ttyd: after a restart and a reconnect the term keeps D2Coding 14px). If one is ever set, the face must be re-applied after each
// preferences message.
async function applyTerminalFont(win, term) {
  const doc = win.document;
  if (!doc.getElementById("sala-term-font")) {
    const st = doc.createElement("style");
    st.id = "sala-term-font";
    st.textContent = '@font-face{font-family:"D2Coding";src:url("' + TERM_FONT_URL + '") format("woff2");font-weight:400;font-style:normal;font-display:block;size-adjust:100.2%}';
    (doc.head || doc.documentElement).append(st);
  }
  try {
    const faces = await doc.fonts.load(TERM_FONT_SIZE + "px D2Coding");
    if (!faces.length) return;
  } catch { return; }   // the file did not load: ttyd's own face stays
  if (win.term !== term) return;   // the frame went to another page while the file loaded
  term.options.fontFamily = TERM_FONT_FAMILY;
  term.options.fontSize = TERM_FONT_SIZE;
  try {
    if (typeof term.fit === "function") term.fit();
    else win.dispatchEvent(new win.Event("resize"));   // ttyd's own handler fits and sends the new size
  } catch { /* the terminal works without it */ }
}

// The key log records which NON-CHARACTER keys were pressed and when, and that IME activity happened and when, never which letter keys.
// A keydown or keyup is recorded only when its `key` is one of KEYLOG_KEYS (Alt, HangulMode, Process, Enter, F5 ...), by exact match, and its
// `code` one of KEYLOG_CODES (AltRight, Lang1 ...) or empty: a typed character, a name no key sends, a code that names a letter, digit,
// punctuation or numpad key drops the event, since text and passwords must not be in it. An IME event (key Process, Unidentified, Dead or
// Compose, or isComposing, or keyCode 229) is recorded with keyCode 0, shift false, and its code only when it is in KEYLOG_CODES (Lang1 for
// the Hangul/English key arriving as Process), else "": in a Korean IME the browser keeps the physical code, the real keyCode and the Shift
// state of the key behind it, which on a 2-set layout spell the Hangul being typed. A composition event
// is {t, type} only: its `data` is the text being composed. The server checks the same rules again (keylog.py, which holds the same lists).
// The events wait here and go to POST api/shell/keylog in batches of at most 50, every 2 s while there are any and when the page is
// hidden; a post that fails loses its batch (it is a diagnostic, not a record).
const KEYLOG_KEYS = new Set([
  "Alt", "AltGraph", "Control", "Shift", "Meta", "CapsLock", "NumLock", "ScrollLock", "HangulMode", "HanjaMode", "JunjaMode", "KanjiMode",
  "KanaMode", "Convert", "NonConvert", "Process", "Unidentified", "Dead", "Compose", "Enter", "Backspace", "Delete", "Tab", "Escape",
  "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown", "Insert", "ContextMenu", "Clear",
  ...Array.from({ length: 24 }, (_, i) => "F" + (i + 1))]);
const KEYLOG_CODES = new Set([
  "", "AltLeft", "AltRight", "ControlLeft", "ControlRight", "ShiftLeft", "ShiftRight", "MetaLeft", "MetaRight", "CapsLock", "NumLock",
  "ScrollLock", "Lang1", "Lang2", "Lang3", "Lang4", "Lang5", "Convert", "NonConvert", "KanaMode", "Enter", "NumpadEnter", "Backspace",
  "Delete", "Tab", "Escape", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown", "Insert", "ContextMenu",
  ...Array.from({ length: 24 }, (_, i) => "F" + (i + 1))]);
// the legacy keyCodes of those keys; any other is recorded as 0 (229, an IME's "processing", is handled as an IME event)
const KEYLOG_KEYCODES = new Set([8, 9, 12, 13, 16, 17, 18, 20, 21, 23, 25, 27, 28, 29, 33, 34, 35, 36, 37, 38, 39, 40, 45, 46, 91, 92, 93,
  ...Array.from({ length: 24 }, (_, i) => 112 + i), 144, 145]);
const KEYLOG_IME_KEYS = new Set(["Process", "Unidentified", "Dead", "Compose"]);
const KEYLOG_COMPOSITION = ["compositionstart", "compositionupdate", "compositionend"];
const keyLogQueue = [];
let keyLogTimer = null;
function keyLogEntry(ev) {
  const t = Date.now();
  if (ev.type === "keydown" || ev.type === "keyup") {
    const key = typeof ev.key === "string" ? ev.key : "", code = typeof ev.code === "string" ? ev.code : "";
    if (!KEYLOG_KEYS.has(key)) return null;
    const keyCode = Number.isInteger(ev.keyCode) ? ev.keyCode : 0;
    const ime = KEYLOG_IME_KEYS.has(key) || !!ev.isComposing || keyCode === 229;
    if (!ime && !KEYLOG_CODES.has(code)) return null;
    return { t, type: ev.type, key, code: ime && !KEYLOG_CODES.has(code) ? "" : code, keyCode: !ime && KEYLOG_KEYCODES.has(keyCode) ? keyCode : 0,
             isComposing: !!ev.isComposing, shift: !ime && !!ev.shiftKey, ctrl: !!ev.ctrlKey, alt: !!ev.altKey, meta: !!ev.metaKey };
  }
  if (KEYLOG_COMPOSITION.includes(ev.type)) return { t, type: ev.type };
  return null;
}
function flushKeyLog() {
  if (keyLogTimer) { clearTimeout(keyLogTimer); keyLogTimer = null; }
  while (keyLogQueue.length) {
    const batch = keyLogQueue.splice(0, 50);
    try {
      fetch("api/shell/keylog", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(batch), keepalive: true })
        .catch(() => {});
    } catch { /* nothing to do */ }
  }
}
function recordKey(ev) {
  let e = null;
  try { e = keyLogEntry(ev); } catch { /* an odd event: not logged */ }
  if (!e) return;
  keyLogQueue.push(e);
  if (keyLogQueue.length > 200) keyLogQueue.splice(0, keyLogQueue.length - 200);   // a server that does not answer cannot grow it
  if (!keyLogTimer) keyLogTimer = setTimeout(flushKeyLog, 2000);
}
let keyLogPagehide = false;
function attachKeyLog(win) {
  for (const type of ["keydown", "keyup", ...KEYLOG_COMPOSITION]) win.document.addEventListener(type, recordKey, true);
  win.addEventListener("pagehide", flushKeyLog);   // the frame going to another page
  if (!keyLogPagehide) { keyLogPagehide = true; window.addEventListener("pagehide", flushKeyLog); }
}

// Same pattern as hookTerminalClipboard: the page builds `term` a moment after the frame loads, so a hook polls (10 s at most); a reloaded
// frame has a new term and is hooked again, a term already hooked is left alone, a cross-origin frame is left as it is. `hook(win, term)` runs
// once per term; each hook keeps its own set of the terms it has done, so the font and the key log are hooked independently on one frame.
function hookWhenTerm(frame, hooked, hook) {
  let timer = null;
  const tryHook = (t0) => {
    timer = null;
    if (!frame.isConnected) return;
    let win = null, term = null;
    try { win = frame.contentWindow; term = win && win.term; if (win) void win.document; } catch { return; }   // cross-origin: nothing to hook
    if (term && term.options && typeof term.options === "object" && win.document && win.document.fonts) {
      if (hooked.has(term)) return;
      hooked.add(term);
      hook(win, term);
      return;
    }
    if (Date.now() - t0 < 10000) timer = setTimeout(() => tryHook(t0), 250);
  };
  const start = () => { if (timer) clearTimeout(timer); tryHook(Date.now()); };
  frame.addEventListener("load", start);
  start();
}
const fontHooked = new WeakSet();
function hookTerminalFont(frame) {   // every terminal frame
  hookWhenTerm(frame, fontHooked, (win, term) => { applyTerminalFont(win, term).catch(() => {}); });
}
const keyLogHooked = new WeakSet();
function hookShellTerminal(frame) {   // the Shell session's frame only: the key log
  if (frame.dataset.vm) return;   // nothing typed into another machine's terminal is kept anywhere
  hookWhenTerm(frame, keyLogHooked, (win) => {
    try { attachKeyLog(win); } catch { /* the terminal works without it */ }
  });
}

// ---- A linked machine's terminal (SALA_SHELL_HOST, vmtty.py) ----

// This server's own copy of ttyd's page, in place of /tty/: the connection behind it goes to that machine.
const vmShellBase = () => new URL("vm-shell/?arg=", document.baseURI).href;

// The key row's keys, typed into the terminal itself: api/shell/keys types on this machine only.
const SHELL_KEY_BYTES = { Escape: "\x1b", Tab: "\t", Enter: "\r", BSpace: "\x7f", Up: "\x1b[A", Down: "\x1b[B", Right: "\x1b[C", Left: "\x1b[D" };
function typeShellKey(frame, note, key) {
  const data = /^C-[a-z]$/.test(key) ? String.fromCharCode(key.charCodeAt(2) - 96) : SHELL_KEY_BYTES[key];
  if (data) useTerminal(frame, note, (term) => term.input(data));
}

// ---- The phone's key row (the Shell drawer and the Shell's full-size page) ----

// Paste: the clipboard where the page may read it; an Android WebView may not, so a box takes the system's own Paste. A pasted or
// inserted chunk goes whole and closes the box. A keyboard also types into it: that goes to the terminal as each key or composed word
// is committed, the box staying open, and only Enter submits. The box is emptied at once and masked while a word is composed
// (termclip.css): what goes into a hidden passphrase prompt is never readable on the page.
function useTerminal(frame, note, use) {
  let term = null;
  try { term = frame && frame.contentWindow.term; } catch { /* cross-origin */ }
  if (!term || typeof term.paste !== "function") { note(tl("ui.shell.pasteFail")); return; }
  use(term);
}
function offerPasteBox(row, take, type) {
  const box = document.createElement("div");
  box.className = "shell-paste";
  const area = document.createElement("textarea");
  area.rows = 1;
  area.autocomplete = "off";
  area.spellcheck = false;
  area.setAttribute("autocapitalize", "off");
  area.placeholder = area.ariaLabel = tl("ui.shell.pasteHere");
  const close = document.createElement("button");
  close.type = "button";
  close.textContent = tl("common.close");
  close.addEventListener("click", () => box.remove());
  const drain = () => { const text = area.value; area.value = ""; return text; };
  const done = (text) => { area.value = ""; box.remove(); take(text); };
  const typed = () => { const text = drain(); if (text) type(text); };
  area.addEventListener("paste", (e) => {
    e.preventDefault();
    e.stopPropagation();   // not the page's own paste (attachments)
    const text = e.clipboardData && e.clipboardData.getData("text/plain");
    if (text) done(text);
  });
  area.addEventListener("compositionend", typed);
  // more than one character outside a composition is a chunk: a keyboard's clipboard chip inserts without a paste event
  area.addEventListener("input", (e) => {
    if (e.isComposing) return;
    if ([...area.value].length > 1) done(area.value); else typed();
  });
  area.addEventListener("beforeinput", (e) => {
    if (e.inputType !== "insertLineBreak") return;
    e.preventDefault();
    box.remove();
    type(drain() + "\r", true);
  });
  area.addEventListener("keydown", (e) => {   // the box is empty between words, so Backspace is the terminal's
    if (e.key !== "Backspace" || e.isComposing || area.value) return;
    e.preventDefault();
    type("\x7f");
  });
  box.append(area, close);
  row.before(box);
  area.focus();
}
// `send(key)` posts one fixed key name; Ctrl is sticky: the next letter typed into the terminal (hookCtrl) goes as Ctrl+letter
function wireShellKeys(row, { frame, send, note }) {
  let ctrl = false;
  const setCtrl = (on) => { ctrl = on; row.querySelector('[data-key="ctrl"]').setAttribute("aria-pressed", String(on)); };
  const take = (text) => useTerminal(frame(), note, (term) => { term.paste(text); term.focus(); });
  const type = (data, back) => useTerminal(frame(), note, (term) => { term.input(data); if (back) term.focus(); });
  // a tap on a key must not take the focus from the terminal (the soft keyboard would close): the press itself is cancelled, the click still fires
  for (const ev of ["pointerdown", "mousedown"]) {
    row.addEventListener(ev, (e) => { if (e.target.closest("button[data-key]")) e.preventDefault(); });
  }
  row.addEventListener("click", async (e) => {
    const b = e.target.closest("button[data-key]");
    if (!b) return;
    const key = b.dataset.key;
    if (key === "ctrl") { setCtrl(!ctrl); return; }
    setCtrl(false);   // Ctrl lasts for one key; Ctrl+C is its own button, and Esc, Tab and the arrows have no Ctrl form here
    if (key !== "paste") { send(key); return; }
    row.parentElement.querySelector(".shell-paste")?.remove();
    let text = "";
    try { text = await navigator.clipboard.readText(); } catch { /* not readable here: the box */ }
    if (text) take(text); else offerPasteBox(row, take, type);
  });
  return {
    reset: () => { setCtrl(false); row.parentElement.querySelector(".shell-paste")?.remove(); },
    // best effort: a soft keyboard that reports no key name, "Unidentified", is sent as typed and Ctrl stays armed for the row
    hookCtrl: (f) => {
      let doc = null;
      try { doc = f.contentDocument; } catch { return; }
      if (!doc || doc.__shellCtrl) return;
      doc.__shellCtrl = true;
      doc.addEventListener("keydown", (e) => {
        if (!ctrl || e.ctrlKey || e.metaKey || e.altKey || !/^[a-zA-Z]$/.test(e.key)) return;
        e.preventDefault();
        e.stopPropagation();
        setCtrl(false);
        send("C-" + e.key.toLowerCase());
      }, true);
    },
  };
}
