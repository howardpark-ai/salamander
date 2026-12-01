"use strict";
/* The /v3 page's working indicator. The server puts this script in the page at /v3 only (index.html, <!--v3-->); the old page never loads it.

   The open session's busy state is one small spinner pinned between the thread and the composer: the thread (#chat-pane) is its own scroll box
   above it, so the spinner stays where it is when the thread scrolls. It reads the status the header already writes, and does not ask for it:
   updateHeader (app.js) puts a "working" pill in #top-status while the session is busy, and nothing while it is idle or waiting for the reader
   (a waiting session is not working), and clears the badge where no session is open. A MutationObserver on #top-status draws or removes the
   spinner on that change, so it follows the same status event and costs no request and no timer. The page's own spinner in the thread
   (#chat > .inflight), the chat layer's working mark (#chat > .cl-mark) and the header's busy dot are hidden by v3-work.css.

   Loaded before app.js, after i18n.js (the label's words come from the table). */
(function () {
  const ID = "v3-work";
  const KEY = "v3.work.label";
  const status = document.getElementById("top-status");
  const composer = document.getElementById("composer");
  if (!status || !composer) return;

  const working = () => !!status.querySelector(".pill.busy");

  function draw() {
    const row = document.getElementById(ID);
    if (!working()) { if (row) row.remove(); return; }
    if (row) return;
    const pane = document.getElementById("chat-pane");
    // a thread at its end stays at its end when the row takes room from it
    const atEnd = !!pane && pane.scrollHeight - pane.scrollTop - pane.clientHeight < 4;
    const n = document.createElement("div");
    n.id = ID;
    n.setAttribute("role", "status");
    n.setAttribute("aria-live", "polite");
    n.setAttribute("aria-label", SalaI18n.t(KEY));
    n.setAttribute("data-i18n-aria-label", KEY);   // a language change words it again in place
    const spin = document.createElement("span");
    spin.className = "v3-work-spin";
    n.append(spin);
    composer.before(n);
    if (atEnd) pane.scrollTop = pane.scrollHeight;
  }

  new MutationObserver(draw).observe(status, { childList: true, subtree: true, characterData: true });
  draw();
})();
