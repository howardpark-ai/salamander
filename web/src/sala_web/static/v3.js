"use strict";
/* The page's own script. The server puts it in the page (app.py _page; index.html, <!--v3-->).

   This file adds to the page only what the shared files (app.js, index.html) do not hold. Today that is one line at the foot of the sidebar (#v3-side-foot): the
   version of sala (`sala v0.1.0-39-g30121e9`), which the server tells in api/config (`salaVersion`; it has none, and the line is not drawn, when
   the command has no answer). The page already reads api/config at start and at every version check, so the line costs no request of its
   own: this script watches those answers (fetch is wrapped, as signin.js wraps it; the caller gets the same answer) and reads a copy.

   Inside the sala Android app the WebView's user agent ends in ` salaapp/<versionName>`; the page then also draws `app <versionName>` as a row under the
   version (#v3-app-version). In an ordinary browser there is no such token and no such row.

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
      menu.append(row);   // style: v3.css keeps it the last row whatever the header fold appends after it
      const appRow = document.getElementById(APP_ID);
      if (appRow) menu.append(appRow);   // the app's row stays under the version in the markup too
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
  paint();
  // the sidebar's foot may not exist yet when this script runs (v3-menu.js makes it); the app row waits for it
  if (app && !document.getElementById("v3-side-foot")) {
    const wait = new MutationObserver(() => { if (document.getElementById("v3-side-foot")) { wait.disconnect(); paint(); } });
    wait.observe(document.documentElement, { childList: true, subtree: true });
  }
})();
