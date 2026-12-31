"use strict";
/* The full-size terminal page (terminal.html): one ttyd frame filling the window, hooked by termclip.js. The session is the
   page's ?arg=<tmux session>, as on ttyd's own URL; the ttyd address and the Shell session's name are the ones the main page uses
   (api/config terminalUrl, shellSession). When the session is the Shell's, the page first asks the app to make it (POST api/shell/open,
   the call the drawer makes): ttyd's attach command only attaches to a session that is there, and a bookmark, a restored tab or an
   old link comes here without the drawer ever opening. It waits for the answer at most SHELL_OPEN_WAIT_MS and loads the frame
   whatever the answer, so the page is never left blank. */
const SHELL_OPEN_WAIT_MS = 8000;
// the page's one stream (live.js), so it posts no presence while idle: the server asks "here" over it before a notification, and `gone` brings the
// withdrawn notices, which v3-push.js would otherwise read each minute
if (document.documentElement.dataset.owner !== "0") window.SalaLive?.source("api/stream?watch=gone", { reopen: true });
async function openShellSession() {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), SHELL_OPEN_WAIT_MS);
  try {
    await fetch("api/shell/open", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}", signal: ctl.signal });
  } catch { /* the frame loads anyway: ttyd's own "No tmux session named ..." says what is missing */ }
  finally { clearTimeout(timer); }
}
// the Shell drawer's key row on this page too (a phone: termclip.css); the frame ends above it
function shellKeyRow(frame, host) {
  const row = document.getElementById("term-keys"), bottom = document.getElementById("term-bottom"), note = document.getElementById("term-note");
  const say = (text) => { note.textContent = text; };
  const keys = wireShellKeys(row, { frame: () => frame, note: say, send: async (key) => {
    if (frame.dataset.vm) { typeShellKey(frame, say, key); return; }
    try {
      const r = await fetch("api/shell/keys", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key }) });
      say(r.ok ? "" : tl("app.shell.keyFail", { msg: (await r.json().catch(() => ({}))).error || r.statusText }));
    } catch (e) { say(tl("app.shell.keyFail", { msg: e.message })); }
  } });
  frame.addEventListener("load", () => keys.hookCtrl(frame));
  row.hidden = false;
  new ResizeObserver(() => { host.style.bottom = bottom.offsetHeight + "px"; }).observe(bottom);
}
(async function () {
  const arg = new URLSearchParams(location.search).get("arg") || "";
  let base = ((u) => u.pathname + u.search)(new URL("tty/?arg=", document.baseURI)), shellSession = "";   // the page's own base: a path prefix is in it
  let shellHost = "", c = null;
  try {
    const r = await fetch("api/config", { cache: "no-store" });
    c = r.ok ? await r.json() : null;
    if (c && typeof c.terminalUrl === "string" && c.terminalUrl) base = c.terminalUrl;
    if (c && typeof c.shellSession === "string") shellSession = c.shellSession;
    if (c && typeof c.shellHost === "string") shellHost = c.shellHost;
  } catch { /* c stays null: nothing is opened */ }
  const far = arg && arg === shellSession ? shellHost : "";   // the Shell is that linked machine's (SALA_SHELL_HOST): nothing is opened here
  const host = document.getElementById("term-full");
  if (!c || (c.noLocalShell && !far)) {   // the answer is unknown, or this server has no terminal of its own: one sentence, no frame
    const none = document.createElement("p");
    none.textContent = tl("app.shell.none");
    none.style.cssText = "margin:auto;padding:16px;color:#ececea";
    host.append(none);
    return;
  }
  if (far) base = vmShellBase();
  else if (arg && arg === shellSession) await openShellSession();   // any other session is attached as it is, never made here
  const frame = document.createElement("iframe");
  frame.src = base + encodeURIComponent(arg);
  frame.title = arg ? tl("term.frameTitleFor", { name: arg }) : tl("ui.hdr.terminal");
  frame.allow = far ? "clipboard-write" : "clipboard-read; clipboard-write";
  if (far) frame.dataset.vm = far;
  host.append(frame);
  hookTerminalClipboard(frame);
  hookTerminalFont(frame);   // D2Coding 14px for any session
  if (arg && arg === shellSession) hookShellTerminal(frame);   // the key log is the Shell session's alone
  if (arg && arg === shellSession && document.documentElement.dataset.owner !== "0") shellKeyRow(frame, host);
  frame.addEventListener("load", () => { try { frame.contentWindow.focus(); } catch { /* cross-origin */ } }, { once: true });
})();
