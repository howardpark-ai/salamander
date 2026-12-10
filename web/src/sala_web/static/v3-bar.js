"use strict";
/* The page's bar. The server puts this script in the page (index.html, <!--v3-->).

   The page has no header row (v3-bar.css hides #top). What the header held that the day needs, Reload and the ⋯ menu, goes into one row, the bar
   (#v3-bar, in the markup after the header), at the right end of the thread's tabs (Your move, On it), which are in the row too:

     #v3-bar
       #v3-bar-strip   #chat-strip-wait: the tabs and the lists they open (app.js draws into it, as before)
       #v3-bar-end     #menu-reload, #top-menu-btn, #top-tools (the menu, which opens under the two buttons)

   Every element is the page's own, moved with `append` and never cloned, so each handler app.js wired stays on it: the draft saved before a reload,
   the menu's open and close, Escape, a click outside, the hover. The strip is rebuilt by app.js (buildChatStrip / paintChatStrip) inside
   #chat-strip-wait, which is moved whole, so a rebuild leaves the buttons where they are. The header itself stays in the page, hidden, and app.js
   goes on writing the title, the badge and the status into it (updateHeader), for whatever reads the same source later.

   Where the thread's pane is not drawn (the overview, a page, the terminal) the strip is not drawn either, and the bar holds the two buttons alone, unless a chat session is set: then the strip is the shell's and drawn on every page (app.js marks the bar v3-strip-global).
   Loaded before app.js, so the move is done before the page's first paint of the bar. */
(function () {
  const $ = (s) => document.querySelector(s);
  const bar = $("#v3-bar"), slot = $("#v3-bar-strip"), end = $("#v3-bar-end");
  const strip = $("#chat-strip-wait"), reload = $("#menu-reload"), button = $("#top-menu-btn"), menu = $("#top-tools");
  if (!bar || !slot || !end || !strip || !reload || !button || !menu) return;   // a page without them is left as it is

  slot.append(strip);
  // the Shell button (the page's own, moved) goes first, next to Reload: an icon button on the bar, shown whatever Advanced says. The page's `common.shell`
  // word stays with the page's own button; the bar's button has its own name (v3.bar.shell)
  const shellBtn = $("#shell-btn");
  if (shellBtn) {
    // no native hover title, for good: app.js paints one back (paintShellTip, when the config arrives and when the host changes); explanatory text opens on a click only
    const dropTitle = () => shellBtn.removeAttribute("title");   // removing a title that is not there records nothing, so this does not loop
    dropTitle();
    if (window.MutationObserver) new window.MutationObserver(dropTitle).observe(shellBtn, { attributes: true, attributeFilter: ["title"] });
    shellBtn.removeAttribute("data-i18n-title");
    shellBtn.setAttribute("data-i18n-aria-label", "v3.bar.shell");
    end.append(shellBtn);
  }
  end.append(reload, button, menu);

  // inside the Android app (window.salaApp is its bridge; a browser has none) the bar has a call button, the first of the right-hand buttons, in Reload's place:
  // Reload (the page's own button, moved) is the first row of the ⋯ menu there, so the bar holds as many buttons as in a browser. The call button is independent of
  // Advanced and of the owner. A tap posts the one message the app understands
  if (window.salaApp) {
    const call = document.createElement("button");
    call.id = "call-btn"; call.className = "call-btn"; call.type = "button";
    call.setAttribute("data-i18n-aria-label", "v3.bar.call");
    call.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.8 19.8 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.8 19.8 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.13.96.36 1.9.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.91.34 1.85.57 2.81.7A2 2 0 0 1 22 16.92z"/></svg>';
    call.addEventListener("click", () => window.salaApp.postMessage('{"type":"call"}'));
    end.prepend(call);
    const section = document.createElement("section"), group = document.createElement("div");
    section.id = "v3-sec-reload"; section.className = "menu-sec v3-sec";
    group.className = "v3-grp";
    group.append(reload); section.append(group); menu.prepend(section);
    bar.classList.add("v3-has-call");
  }

  // On a phone (v3-rail.css, up to 640 px) the bar has no room for the Shell button, so the menu has an entry for it (#v3-shell-row, in the page's markup). It is drawn by that
  // query alone: from 641 px it is display: none, so the menu has no second Shell. It is a plain button that presses the bar's Shell button (hidden then, but its one handler, and
  // its aria-expanded, stay the page's): the same drawer opens. The menu closes first, as for Reload, and a key press (detail 0) leaves the focus on the menu's button.
  const row = $("#v3-shell-row");
  if (shellBtn && row) {
    row.addEventListener("click", (e) => {
      if (typeof setTopMenu === "function") setTopMenu(false);
      if (e.detail === 0) button.focus();
      shellBtn.click();
    });
    if (window.MutationObserver) new window.MutationObserver(() => row.setAttribute("aria-expanded", shellBtn.getAttribute("aria-expanded") || "false")).observe(shellBtn, { attributes: true, attributeFilter: ["aria-expanded"] });
  }

  // the strip is the pane's: where the chat pane has no box (display: none under the overview, a page, the terminal) the bar shows the buttons alone
  // the pane's box changes with the body's class (overview-open, new-open, ...) and its own (the Chat / Terminal switch); the observer of its size is the
  // net for any other cause
  const pane = $("#chat-pane");
  if (pane) {
    const sync = () => bar.classList.toggle("v3-nostrip", pane.getClientRects().length === 0 && !bar.classList.contains("v3-strip-global"));   // app.js sets v3-strip-global while a chat session is set: the strip is then on every page
    if (window.MutationObserver) {
      const marks = new window.MutationObserver(sync);
      marks.observe(document.body, { attributes: true, attributeFilter: ["class"] });
      marks.observe(pane, { attributes: true, attributeFilter: ["class"] });
    }
    if (window.ResizeObserver) new window.ResizeObserver(sync).observe(pane);
    sync();
  }
})();
