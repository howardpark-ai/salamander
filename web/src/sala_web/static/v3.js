"use strict";
/* The page's own script. The server puts it in the page (app.py _page; index.html, <!--v3-->).

   This file adds to the page only what the shared files (app.js, index.html) do not hold. Today that is one line at the foot of the sidebar (#v3-side-foot): the
   version of sala (`sala v0.1.0-39-g30121e9`), which the server tells in api/config (`salaVersion`; it has none, and the line is not drawn, when
   the command has no answer). The page already reads api/config at start and at every version check, so the line costs no request of its
   own: this script watches those answers (fetch is wrapped, as signin.js wraps it; the caller gets the same answer) and reads a copy.

   Inside the sala Android app the WebView's user agent ends in ` salaapp/<versionName>`; the page then also draws `app <versionName>` as a row under the
   version (#v3-app-version). In an ordinary browser there is no such token and no such row. The app's update row is below (window.SalaAppBridge).

   Loaded before app.js, so that its wrap is in place for the first read. */
(function () {
  const ID = "v3-version";
  const APP_ID = "v3-app-version";
  let text = "";

  // the app's version out of a user agent (`... salaapp/0.5.2`), or "" when the page is not in the app; the pattern keeps the text to
  // digits, letters and . - + so nothing else can come through, and it is still drawn as text, never as HTML
  function appVersion(ua) {
    const m = /\bsalaapp\/([0-9][0-9A-Za-z.\-+]*)/.exec(typeof ua === "string" ? ua : "");
    return m ? m[1].slice(0, 24) : "";
  }
  window.salaAppVersion = appVersion;
  const app = appVersion(typeof navigator === "object" && navigator ? navigator.userAgent : "");

  // the row at the foot of the sidebar; none while there is no text
  function paint() {
    const menu = document.getElementById("v3-side-foot");   // the sidebar's foot (v3-menu.js makes it before the first answer comes)
    if (!menu) return;
    if (app && !document.getElementById(APP_ID)) {
      const a = document.createElement("div");
      a.id = APP_ID;
      a.className = "v3-version v3-app-version";
      a.textContent = "app " + app;
      menu.append(a);
    }
    let row = document.getElementById(ID);
    if (!text) { if (row) row.remove(); return; }
    if (!row) {
      row = document.createElement("div");
      row.id = ID;
      row.className = "v3-version";
      menu.append(row);   // style: v3.css keeps it above the account row whatever the header fold appends after it
      const appRow = document.getElementById(APP_ID);
      if (appRow) menu.append(appRow);   // the app's row stays after the version in the markup too
    }
    if (row.textContent !== text) row.textContent = text;
  }

  // what api/config said: one line of at most 40 characters, or nothing
  function note(config) {
    const v = config && typeof config.salaVersion === "string" ? config.salaVersion.replace(/\s+/g, " ").trim().slice(0, 40) : "";
    text = v;
    paint();
  }

  const configUrl = (input) => {
    try { return /(?:^|\/)api\/config$/.test(new URL(typeof input === "string" ? input : input.url, document.baseURI).pathname); } catch { return false; }
  };
  const real = window.fetch.bind(window);
  window.fetch = function (input, init) {
    const asked = real(input, init);
    if (configUrl(input)) {
      asked.then((r) => (r.ok ? r.clone().json() : null)).then((c) => { if (c) note(c); }).catch(() => { /* the caller sees its own answer */ });
    }
    return asked;
  };
  /* The app's own update (Android app 0.5.3 and later). The app gives the page window.SalaAppBridge (state(), check(), install(); all synchronous, all
     strings). With no bridge (a browser, or an app that has none) nothing below runs and no row is drawn. The row (#v3-app-update) is drawn only
     while the sidebar is open and state().update is not "none"; the sidebar's open is read once per opening (state, and one check()), and
     while an update is under way the state is read again about every second until the sidebar closes or the update settles. The app takes
     check() and install() on its own thread, so for a few seconds after either call the state is read often even while it looks settled. */
  const UPDATE_ID = "v3-app-update";
  const BUSY = ["checking", "downloading", "verifying", "permission", "installing"];
  const KNOWN = BUSY.concat(["none", "available", "failed"]);
  // the Korean defaults are escapes (no other file than i18n-ko.js holds Hangul); this file loads before the page's i18n, and the app's own text is Korean whatever the page's language
  const DEFAULT_TEXT = {
    available: (s) => (s.latest ? "\uc0c8 \ubc84\uc804 " + s.latest + "\uac00 \uc788\uc2b5\ub2c8\ub2e4" : "\uc0c8 \ubc84\uc804\uc774 \uc788\uc2b5\ub2c8\ub2e4"),
    checking: () => "\uc5c5\ub370\uc774\ud2b8\ub97c \ud655\uc778\ud558\ub294 \uc911",
    downloading: (s) => (s.percent >= 0 ? "\ub0b4\ub824\ubc1b\ub294 \uc911 " + s.percent + "%" : "\ub0b4\ub824\ubc1b\ub294 \uc911"),
    verifying: () => "\ud655\uc778\ud558\ub294 \uc911",
    permission: () => "\uc124\uce58 \uad8c\ud55c\uc774 \ud544\uc694\ud569\ub2c8\ub2e4",
    installing: () => "\uc124\uce58\ud558\ub294 \uc911",
    failed: () => "\uc5c5\ub370\uc774\ud2b8\ud558\uc9c0 \ubabb\ud588\uc2b5\ub2c8\ub2e4",
  };
  const ASKED_MS = 3000, ASKED_EVERY = 250;
  let timer = 0, wasOpen = false, askedUntil = 0;

  const bridge = () => {
    const b = window.SalaAppBridge;
    return b && typeof b === "object" && typeof b.state === "function" ? b : null;
  };
  // the bridge's state as a plain object, or null when it is missing, not JSON, or names an update state this page does not know
  function readState() {
    const b = bridge();
    if (!b) return null;
    let s;
    try { s = JSON.parse(b.state()); } catch { return null; }
    if (!s || typeof s !== "object" || KNOWN.indexOf(s.update) < 0) return null;
    const str = (v, n) => (typeof v === "string" ? v.replace(/\s+/g, " ").trim().slice(0, n) : "");
    const pct = Number.isFinite(s.percent) ? Math.max(-1, Math.min(100, Math.round(s.percent))) : -1;
    return { update: s.update, latest: str(s.latest, 24), percent: pct, text: str(s.text, 120), action: str(s.action, 30) };
  }
  // is the sidebar showing (a phone's drawer open, or the wide sidebar not folded to its rail)?
  function sideOpen() {
    const foot = document.getElementById("v3-side-foot"), side = document.getElementById("sidebar");
    if (!foot || !side || !foot.getClientRects().length) return false;
    if (window.matchMedia("(max-width: 760px)").matches) return document.body.classList.contains("side-open");   // a phone's drawer: its class, not the slide's end
    if (document.documentElement.getAttribute("data-v3-side") === "folded") return false;   // the icon rail draws the foot's account avatar only
    return window.getComputedStyle(side).visibility !== "hidden";
  }
  function drawUpdate(s) {
    const foot = document.getElementById("v3-side-foot");
    let row = document.getElementById(UPDATE_ID);
    if (!s || s.update === "none" || !foot) { if (row) row.remove(); return; }
    if (!row) {
      row = document.createElement("div");
      row.id = UPDATE_ID;
      row.className = "v3-app-update";
      row.append(document.createElement("span"), document.createElement("button"));
      row.lastChild.type = "button";
      row.lastChild.addEventListener("click", onAction);
      foot.append(row);
    }
    row.dataset.update = s.update;
    const label = row.firstChild, btn = row.lastChild;
    const want = s.text || DEFAULT_TEXT[s.update](s);
    if (label.textContent !== want) label.textContent = want;
    btn.hidden = !s.action;
    if (btn.textContent !== s.action) btn.textContent = s.action;
  }
  function onAction() {
    const b = bridge();
    if (b && typeof b.install === "function") { try { b.install(); } catch { /* the next read shows what the app says */ } }
    askedUntil = Date.now() + ASKED_MS;
    refresh();
  }
  function refresh() {
    clearTimeout(timer);
    timer = 0;
    if (!sideOpen()) { drawUpdate(null); return; }
    const s = readState();
    drawUpdate(s);
    if (!s) return;
    if (Date.now() < askedUntil) timer = setTimeout(refresh, ASKED_EVERY);
    else if (BUSY.indexOf(s.update) >= 0) timer = setTimeout(refresh, 1000);
  }
  function openChanged() {
    const now = sideOpen();
    if (now === wasOpen) return;
    wasOpen = now;
    if (!now) { clearTimeout(timer); timer = 0; return; }
    const b = bridge();
    if (b && typeof b.check === "function") { try { b.check(); } catch { /* an app that cannot check still shows its state */ } }
    askedUntil = Date.now() + ASKED_MS;
    refresh();
  }
  if (bridge()) {
    const watch = () => {
      const o = new MutationObserver(openChanged);
      o.observe(document.body, { attributes: true, attributeFilter: ["class"] });
      o.observe(document.documentElement, { attributes: true, attributeFilter: ["data-v3-side"] });
      if (!document.getElementById("v3-side-foot")) {   // the foot appearing (v3-menu.js) counts as the sidebar opening
        const w = new MutationObserver(() => { if (document.getElementById("v3-side-foot")) { w.disconnect(); openChanged(); } });
        w.observe(document.documentElement, { childList: true, subtree: true });
      }
      openChanged();
    };
    if (document.body) watch(); else document.addEventListener("DOMContentLoaded", watch, { once: true });
  }

  paint();
  // the sidebar's foot may not exist yet when this script runs (v3-menu.js makes it); the app row waits for it
  if (app && !document.getElementById("v3-side-foot")) {
    const wait = new MutationObserver(() => { if (document.getElementById("v3-side-foot")) { wait.disconnect(); paint(); } });
    wait.observe(document.documentElement, { childList: true, subtree: true });
  }
})();
