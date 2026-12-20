"use strict";
/* The page's floating controls. The server puts this script in the page (index.html, <!--v3-->).

   The page has no top row: no header (v3-bar.css hides #top) and no bar. #v3-bar is a box with no height at the top of #main; what it holds floats over the
   thread (v3-bar.css):

     top left     #v3-rail-open   the round menu button (v3-rail.js: a phone's drawer, a wide screen's docked sidebar)
     top centre   #v3-who         the open session's avatar and name (this file, `who`; app.js updateHeader says which)
     top right    #v3-bar-end     #call-btn (the Android app only), #top-menu-btn (the ⋯ button, with a dot while something waits for the owner) and
                                  #top-tools, the menu under it

   The menu holds what the old strip held: the section #menu-quick (made here) has the two lists (Your move, On it, each with its count), Shell (#shell-btn) and Reload (#menu-reload); under it the page's own sections (the session's facts, the Chat / Terminal switch). The lists
   themselves are still the strip's panels (#chat-strip-wait in #v3-bar-strip, which app.js draws into): a press on a row of the menu opens that list, and the
   strip, a card under the controls, is drawn only while a list is open (v3-bar.css). The phone's drawer rows open the same lists.

   Every element is the page's own, moved with `append` and never cloned, so each handler app.js wired stays on it: the draft saved before a reload, the menu's
   open and close, Escape, a click outside, the hover. The header itself stays in the page, hidden, and app.js goes on writing the title, the badge and the
   status into it (updateHeader).

   Loaded before app.js, so the move is done before the page's first paint of the bar. */
(function () {
  const $ = (s) => document.querySelector(s);
  const bar = $("#v3-bar"), slot = $("#v3-bar-strip"), end = $("#v3-bar-end");
  const strip = $("#chat-strip-wait"), reload = $("#menu-reload"), button = $("#top-menu-btn"), menu = $("#top-tools");
  if (!bar || !slot || !end || !strip || !reload || !button || !menu) return;   // a page without them is left as it is

  slot.append(strip);

  // the menu's first section: the two lists, the Board link, Shell and Reload. The rows of the lists are buttons that open the strip's panel (app.js chatOpenList),
  // after this click has reached the document: a press outside the strip shuts an open list (app.js shouldCloseStrip), and this one must not
  const quick = document.createElement("section");
  quick.id = "menu-quick"; quick.className = "menu-sec";
  const listRow = (id, key, list) => {
    const b = document.createElement("button");
    b.type = "button"; b.id = id; b.className = "menu-item menu-list-row"; b.hidden = true;
    b.innerHTML = '<span class="menu-dot" aria-hidden="true"></span><span class="menu-list-name" data-i18n="' + key + '"></span><span class="menu-list-count" aria-hidden="true">0</span>';
    b.addEventListener("click", () => {
      if (typeof setTopMenu === "function") setTopMenu(false);
      setTimeout(() => { if (typeof chatOpenList === "function") chatOpenList(list); }, 0);
    });
    return b;
  };
  const moveRow = listRow("menu-move", "chat.group", "move"), onitRow = listRow("menu-onit", "v3.side.onit", "onit");
  quick.append(moveRow, onitRow);
  const shellBtn = $("#shell-btn");
  if (shellBtn) {
    // no native hover title, for good: app.js paints one back (paintShellTip, when the config arrives and when the host changes); explanatory text opens on a click only
    const dropTitle = () => shellBtn.removeAttribute("title");   // removing a title that is not there records nothing, so this does not loop
    dropTitle();
    if (window.MutationObserver) new window.MutationObserver(dropTitle).observe(shellBtn, { attributes: true, attributeFilter: ["title"] });
    quick.append(shellBtn);
  }
  quick.append(reload);
  menu.prepend(quick);
  end.append(button, menu);

  // inside the Android app (window.salaApp is its bridge; a browser has none) the top right has a call button, left of the ⋯ button. It is independent of
  // Advanced and of the owner. A tap posts the one message the app understands
  if (window.salaApp) {
    const call = document.createElement("button");
    call.id = "call-btn"; call.className = "call-btn"; call.type = "button";
    call.setAttribute("data-i18n-aria-label", "v3.bar.call");
    call.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.8 19.8 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.8 19.8 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.13.96.36 1.9.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.91.34 1.85.57 2.81.7A2 2 0 0 1 22 16.92z"/></svg>';
    call.addEventListener("click", () => window.salaApp.postMessage('{"type":"call"}'));
    end.prepend(call);
    bar.classList.add("v3-has-call");
  }

  // the session's avatar and name, at the top centre. A session has no picture: the avatar is a circle with the first letter of the name, on a colour taken from a
  // stable hash of the key the page holds for the session (app.js sessKey: the registry id, which a rename does not change), so a session keeps its colour
  const who = document.createElement("div");
  who.id = "v3-who"; who.className = "v3-who"; who.hidden = true;
  const face = document.createElement("span"), word = document.createElement("span");
  face.className = "v3-who-face"; face.setAttribute("aria-hidden", "true");
  word.className = "v3-who-name";
  who.append(face, word);
  bar.append(who);
  // FNV-1a over the key's UTF-16 units: the same key is the same number in every browser
  const hashOf = (key) => { let h = 0x811c9dc5; for (let i = 0; i < key.length; i++) { h ^= key.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; } return h >>> 0; };
  const hueOf = (key) => hashOf(String(key)) % 360;
  const letterOf = (label) => (Array.from(String(label).trim())[0] || "?").toUpperCase();
  function setWho(key, label) {
    const text = String(label || "").trim();
    who.hidden = !text;
    if (!text) return;
    face.textContent = letterOf(text);
    face.style.setProperty("--v3-hue", String(hueOf(key || text)));
    if (word.textContent !== text) word.textContent = text;
  }

  // the two lists' rows in the menu say what the tabs said: the count, and the Your move row's name (the group's); a dot on the ⋯ button while a move waits for the owner.
  // v3-rail.js hands these over with each read of the strip (SalaV3Waits.paint)
  function setWaits({ on, n, onit, group }) {
    moveRow.hidden = onitRow.hidden = !on;
    moveRow.querySelector(".menu-list-count").textContent = String(n);
    onitRow.querySelector(".menu-list-count").textContent = String(onit);
    const name = moveRow.querySelector(".menu-list-name");
    if (group) { name.textContent = group; name.removeAttribute("data-i18n"); }
    moveRow.classList.toggle("has-move", on && n > 0);
    moveRow.setAttribute("aria-label", name.textContent + ", " + n);
    onitRow.setAttribute("aria-label", onitRow.querySelector(".menu-list-name").textContent + ", " + onit);
    button.toggleAttribute("data-dot", on && n > 0);
  }

  window.SalaV3Bar = { who: setWho, waits: setWaits, hueOf };
})();
