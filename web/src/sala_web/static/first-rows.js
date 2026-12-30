"use strict";
/* The first rows of /agents (its pane is "overview") and /jobs, before the other scripts are in. The server writes this file into the page after the scripts that draw a row
   (first_rows.py): the same sessions.js or jobs.js, so there is one renderer. No data is in the page: this takes a copy of what the top of the page already
   asked the API for (index.html, SalaEarly), so rows go only to who the API answers. app.js calls SalaFirstRows.hand() as it takes the page over, and draws
   the same rows again from the same answers. */
(function () {
  const { firstRows: view, advanced } = document.currentScript.dataset, open = view + "-open";
  let handed = false, held = false;
  window.SalaFirstRows = {
    // app.js, right before it shows the view its own way: the body goes back as app.js knows it, in the same task, so nothing is painted in between
    hand() {
      if (handed) return;
      handed = true;
      if (held) document.body.classList.remove(open);
      if (view === "overview") overview.hand();
    },
  };
  // until app.js is in, nothing in the view answers a press, a pull, a key or a choice: the handlers the rows and controls carry, and the pane's pull to
  // refresh (v3-pull.js, in before app.js), call what app.js defines, and a switch would send its change. Stopped at the window, before any of them; a link is
  // followed as a link, though a pull that starts on one is none. The finger's scrolling is the browser's: only the scripts do not hear of the touch
  const still = (e) => {
    if (handed || !e.target.closest?.("#" + view + "-pane") || (e.type !== "touchstart" && e.target.closest("a[href]"))) return;
    e.stopImmediatePropagation();
    if (e.type === "click" || (e.type === "mousedown" && e.target.closest("select, input"))) e.preventDefault();   // a list that would open, a box that would take the caret
  };
  for (const type of ["click", "pointerdown", "mousedown", "touchstart", "keydown", "input", "change"]) window.addEventListener(type, still, true);
  const urls = ["api/config", "api/prefs", "api/lane-names", view === "overview" ? "api/overview?cached=1" : "api/jobs"];
  const asked = urls.map((u) => window.SalaEarly && SalaEarly(u));
  if (!asked.every(Boolean)) return;   // a link of before (after "#"), or a browser with no fetch: app.js draws as ever
  SalaI18n.apply(document);   // the page's own words in its language: i18n.js words them at DOMContentLoaded, which waits for every script below
  // a browser that has had the web font asks for it at once (index.html, SalaFont): the rows wait the moment it takes from the cache, FONT_MS at most, so
  // their text does not change under the eye. On a first visit the font is asked for after the load, and nothing waits
  const FONT_MS = 300;
  const fontFor = (text) => window.SalaFont && Promise.race([
    SalaFont.then(() => document.fonts.load('14px "Pretendard Variable"', text)), new Promise((done) => setTimeout(done, FONT_MS))]).catch(() => null);
  Promise.all(asked).then(async ([config, prefs, lanes, data]) => {
    // nothing is drawn that app.js would draw another way: a page in another language than the saved one is worded again by app.js first
    if (!config || !prefs || !lanes || !data || (prefs.lang && prefs.lang !== SalaI18n.lang)) return;
    await fontFor(JSON.stringify(data) + document.getElementById(view + "-pane").textContent);
    // app.js is the last script: here already (a repeat visit, the files from the cache), it draws in a moment, and drawing the rows twice would only hold it back
    if (handed || performance.getEntriesByType("resource").some((e) => e.name.includes("/static/app.js?"))) return;
    applyZone(config);
    applyLaneNames(lanes);
    // what the v3 scripts set or make later, and the rows' place depends on
    const root = document.documentElement;
    root.setAttribute("data-v3-side", savedSide());           // v3-rail.js: the sidebar's width
    if (advanced) root.setAttribute("data-v3-advanced", "");  // v3-rail.js: the panes' top room
    if (view === "overview") fleetLine();                     // v3-advanced.js: a line above the table
    // the view's pane is shown in the task that fills it: shown empty first, the rows and the lane cards' slots would push its parts down
    document.body.classList.add(open);
    held = true;
    if (view === "overview") document.getElementById("overview-pane").dataset.tab = "sessions";   // the Agents page (the rows' own view), as app.js setOverviewTab sets it
    if (!(view === "overview" ? overview.early(data, prefs) : jobsPage.early(data))) {
      held = false;
      document.body.classList.remove(open);
      return;
    }
    requestAnimationFrame(() => requestAnimationFrame(() => { if (!performance.getEntriesByName(view + ":rows").length) performance.mark(view + ":rows"); }));
  }).catch((e) => { console.warn("the first rows of /" + view + " were not drawn ahead of app.js, which draws them:", e); });
})();
