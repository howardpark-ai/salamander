"use strict";
/* The /v3 page's own script. The server puts it in the page at /v3 only (app.py _page; index.html, <!--v3-->); the old page never loads it.

   The page at /v3 is the page at /, so this file adds only what differs. Today that is one line at the foot of the sidebar (#v3-side-foot): the
   version of sala (`sala v0.1.0-39-g30121e9`), which the server tells in api/config (`salaVersion`; it has none, and the line is not drawn, when
   the command has no answer). The page already reads api/config at start and at every version check, so the line costs no request of its
   own: this script watches those answers (fetch is wrapped, as signin.js wraps it; the caller gets the same answer) and reads a copy.

   Loaded before app.js, so that its wrap is in place for the first read. */
(function () {
  const ID = "v3-version";
  let text = "";

  // the row at the foot of the sidebar; none while there is no text
  function paint() {
    const menu = document.getElementById("v3-side-foot");   // the sidebar's foot (v3-menu.js makes it before the first answer comes)
    if (!menu) return;
    let row = document.getElementById(ID);
    if (!text) { if (row) row.remove(); return; }
    if (!row) {
      row = document.createElement("div");
      row.id = ID;
      row.className = "v3-version";
      menu.append(row);   // style: v3.css keeps it the last row whatever the header fold appends after it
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
})();
