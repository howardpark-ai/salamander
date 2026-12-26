"use strict";
/* The first rows of /overview and /jobs, before the other scripts are in. The server writes this file into the page after the scripts that draw a row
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
  const root = document.documentElement;
  // what the v3 scripts set or make later, and the rows' place depends on: there from the first frame
  root.setAttribute("data-v3-side", savedSide());           // v3-rail.js: the sidebar's width
  if (advanced) root.setAttribute("data-v3-advanced", "");  // v3-rail.js: the panes' top room
  if (view === "overview") fleetLine();                     // v3-advanced.js: a line above the table
  const urls = ["api/config", "api/prefs", "api/lane-names", view === "overview" ? "api/overview?cached=1" : "api/jobs"];
  const asked = urls.map((u) => window.SalaEarly && SalaEarly(u));
  if (!asked.every(Boolean)) return;   // a link of before (after "#"), or a browser with no fetch: app.js draws as ever
  SalaI18n.apply(document);   // the page's own words in its language: i18n.js words them at DOMContentLoaded, which waits for every script below
  document.body.classList.add(open);   // the view's own pane, from the first paint on
  held = true;
  Promise.all(asked).then(([config, prefs, lanes, data]) => {
    // nothing is drawn that app.js would draw another way: a page in another language than the saved one is worded again by app.js first
    if (handed || !config || !prefs || !lanes || !data || (prefs.lang && prefs.lang !== SalaI18n.lang)) return;
    applyZone(config);
    applyLaneNames(lanes);
    if (!(view === "overview" ? overview.early(data, prefs) : jobsPage.early(data))) return;
    requestAnimationFrame(() => requestAnimationFrame(() => { if (!performance.getEntriesByName(view + ":rows").length) performance.mark(view + ":rows"); }));
  }).catch(() => { /* app.js draws them */ });
})();
