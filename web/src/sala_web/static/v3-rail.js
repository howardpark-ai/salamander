"use strict";
/* The page's sidebar. The server puts this script in the page (index.html, <!--v3-->).

   The page's sidebar element (#sidebar) is the one sidebar of the page, drawn always (Advanced does not gate it; it gates entries inside it). Top to bottom:

     the head        one row, 44 px high, the same in every state: the toggle at x 8 to 52, and after it, only while the sidebar is open, the sala logo and the signed-in
                     account's display name (a link to the chat, the chat session's chat view, #chat). The closed rail has no logo (Chat is the same link). On a phone the
                     drawer has the same row, so the button of the bar that opens it and the toggle that closes it are one spot
     Screens         Chat, Overview, Pages (Pages is Advanced's: v3-advanced.js); the open one is marked (aria-current). Folded: three icons. With Advanced on,
                     Chat carries the count of the front agent's replies not yet read (the page's own `unread_count`)
     Search          the box of the old sidebar, moved by v3-menu.js, as wide as the entries, with 12 px above and below. Folded: an icon that opens the
                     sidebar and puts the cursor in the box
     the foot        Account, Theme, Language, the Advanced switch, with Advanced on the Fleet tools, the version line (v3-menu.js, v3-advanced.js, v3.js).
                     What the ⋯ menu held and the page itself does not need to keep in a menu moved here; the menu keeps the open session's facts and the Chat / Terminal switch.

   On a phone (under 760 px) Chat, Overview and the Board are a tab bar at the bottom of the main column (#v3-tabs), and Search is the drawer's own box (the bar has no icon for it). The chat strip has no tabs on a phone: the drawer's top has an "On it" row (and a "Your move" row where
   the bar has no Board tab), and the account popup has Shell and Reload (v3-menu.js); the drawer keeps what the bar does not hold (Pages with Advanced on, the search box, the foot). The bar is hidden while the
   composer's editor has the focus, so the keyboard never leaves it floating over the composer.

   The sidebar lists no session: the sessions are on the Overview's Agents tab. renderSidebar (app.js) hands the drawing to paint() here, and
   the old sidebar's grouped list is not drawn: no project grouping, no drag, no fold, no fork, no Unread-only or Show-all, no New session row, no colour foot.

   On a wide screen the sidebar is docked beside the thread: 260 px, or a 60 px rail of icons when it is folded. The fold button toggles it and the choice
   is kept in this browser (localStorage `sala-v3-side`, "folded" or "open", like the theme); with no choice made it is open from 1100 px and folded below
   that. A press on the Search icon of the folded rail opens it for this page only (the saved choice is not changed). On a phone it is the
   page's own drawer, opened by a button at the left of the bar (openDrawer: its Back entry and its scrim are the page's) and closed by the toggle in its own
   top row (the same spot), a row, the scrim, Escape or Back. The icons of the rail keep their x and y open or closed (the Chat icon at x 20 to 40, y 48 to 92).

   Attributes on <html> carry the state: `data-v3-side` ("open" or "folded": the width of the docked sidebar), `data-v3-advanced` (the switch is on) and
   `data-advanced` (the switch is on and a session other than the front agent is open: v3-names.js names the sender by its tmux name, and the label in the
   bar names the session). With the front agent open the page is the daily one. */
(function () {
  const root = document.documentElement;
  const $ = (s, r = document) => r.querySelector(s);
  const side = $("#sidebar"), bar = $("#v3-bar"), toggle = $("#side-open");
  if (root.dataset.ui !== "v3" || !side || !bar || typeof SalaI18n === "undefined") return;
  const I = SalaI18n;

  // <rail-words> (the tests run what is between these two markers in node)
  // What the sidebar takes from the sessions, the chat session's answer (or null), the open session's name and the switch: the front agent (the chat
  // session's row, when one is named and live), whether Advanced is on, and whether a session other than the front agent is open (the advanced look).
  function railModel(sessions, chat, selected, on, plain) {
    const front = chat && chat.configured === true && typeof chat.session === "string" ? chat.session : "";
    return {
      on: on === true,
      front: sessions.find((s) => s.name === front) || null,
      // plain: the front agent's session is open as a plain session view (#s=<name>), which is no more the daily page than another session is
      other: on === true && !!selected && (selected !== front || plain === true),
    };
  }
  // </rail-words>

  function el(tag, props, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (k === "class") n.className = v;
      else if (k === "text") { n.textContent = I.t(v); n.setAttribute("data-i18n", v); }
      else if (k === "label") { n.setAttribute("aria-label", I.t(v)); n.setAttribute("data-i18n-aria-label", v); }
      else if (k === "raw") n.textContent = v;
      else n.setAttribute(k, v);
    }
    n.append(...kids);
    return n;
  }

  /* ---- the pieces drawn once ---- */
  const head = $(".side-head", side);
  const addr = window.SalaAddress;

  // line icons of our own on a 24 x 24 grid (static markup)
  const icon = (inner) => {
    const s = el("span", { class: "v3-ic", "aria-hidden": "true" });
    s.innerHTML = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + inner + "</svg>";
    return s;
  };
  const IC = {
    chat: '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/>',
    overview: '<rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/>',
    pages: '<path d="M7 3.5h7l4 4V20a.5.5 0 0 1-.5.5h-10A.5.5 0 0 1 7 20z"/><path d="M14 3.5V8h4M9.5 12.5h5M9.5 16h5"/>',
    onit: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    move: '<circle cx="12" cy="12" r="4"/><circle cx="12" cy="12" r="8.5"/>',
    board: '<rect x="3.5" y="4.5" width="4.5" height="15" rx="1.5"/><rect x="9.75" y="4.5" width="4.5" height="10" rx="1.5"/><rect x="16" y="4.5" width="4.5" height="12.5" rx="1.5"/>',
    search: '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
    fold: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M9.5 4.5v15"/>',
  };

  /* ---- the head: the wordmark (a link to the chat) and, on a wide screen, the fold button ---- */
  // the name beside the logo is the signed-in account's display name (api/account, v3-menu.js hands it over through setName); the last one is kept in this browser
  // so a reload draws it at once; with none (no account source, nobody signed in) it is the bare "salamander"
  // <kept-name> (the tests run what is between these two markers in node; v3-menu.js keepName writes it: the address in `sala-v3-who`, the name under `sala-v3-name:<address>`)
  const keptNameOf = (store) => { const who = store.getItem("sala-v3-who"); return who ? store.getItem("sala-v3-name:" + who) || "" : ""; };
  // </kept-name>
  const keptName = () => { try { return keptNameOf(localStorage); } catch { return ""; } };
  const brandImg = $(".brand-icon", side);
  const mark = el("a", { id: "v3-wordmark", class: "v3-wordmark", href: "./", label: "v3.side.home" });
  const markImg = document.createElement("img");
  markImg.className = "v3-wordmark-img";
  markImg.src = brandImg ? brandImg.getAttribute("src") : "static/icons/icon-192.png";
  markImg.width = 24; markImg.height = 24; markImg.alt = "";
  const markName = el("span", { class: "v3-lbl v3-wordmark-t", raw: keptName() || "salamander" });
  mark.append(markImg, markName);
  // v3-menu.js (loaded before this script) keeps the name and says so with this event when the answer comes; one that came before this script ran is in the kept name
  document.addEventListener("sala-v3-name", (e) => { markName.textContent = (e.detail || "").trim() || "salamander"; });
  // the toggle is the first thing in the head, the logo and the name after it; the head is one row, 44 px high, in every state (v3-rail.css)
  const fold = el("button", { type: "button", id: "v3-side-fold", class: "v3-side-fold", "aria-controls": "sidebar", "aria-expanded": "true", label: "v3.side.toggle" });
  fold.append(icon(IC.fold));
  if (head) head.prepend(fold, mark); else side.prepend(fold, mark);

  /* ---- the Screens: Chat, Overview, Pages (Pages is Advanced's: v3-advanced.js takes #v3-go-pages out of the page, and puts it back, with Advanced off and on).
     Folded, only the icons show; each link keeps its name as aria-label ---- */
  const screens = el("nav", { id: "v3-screens", class: "v3-screens", label: "v3.menu.screens" });
  const SCREENS = [["chat", "ui.hdr.chat", ""], ["overview", "common.overview", "#sessions"], ["pages", "v3.menu.pages", "#schedules"]];
  const links = SCREENS.map(([name, key, hash]) => {
    const a = el("a", { class: "v3-nav", id: "v3-go-" + name, href: addr ? addr.path(hash) || "./" : "./", label: key }, icon(IC[name]), el("span", { class: "v3-lbl", text: key }));
    a.addEventListener("click", () => { if (typeof setDrawer === "function") setDrawer(false); });
    return a;
  });
  screens.append(...links);
  // the front agent's replies not yet read, on the Chat entry (Advanced); the link says it too (aria-describedby: its own name stays "Chat")
  const chatCount = el("span", { id: "v3-chat-unread", class: "v3-nav-count", role: "img", hidden: "" });
  links[0].append(chatCount);
  function paintUnread(front) {
    let n = 0;
    try { n = front ? unreadOf(front) : 0; } catch { n = 0; }
    chatCount.hidden = !(n > 0);
    tabCount.hidden = !(n > 0);
    tabCount.textContent = n > 9 ? "9+" : String(n);
    // the tab's own name carries the count (the chip is aria-hidden): "Chat, 4 unread replies"
    if (n > 0) tabChat.setAttribute("aria-label", I.t("ui.hdr.chat") + ", " + I.t("app.unread.count", { n })); else tabChat.removeAttribute("aria-label");
    if (!(n > 0)) { links[0].removeAttribute("aria-describedby"); return; }
    chatCount.textContent = n > 9 ? "9+" : String(n);
    chatCount.setAttribute("aria-label", I.t("app.unread.count", { n }));
    chatCount.setAttribute("data-i18n-aria-label", "app.unread.count");
    chatCount.setAttribute("data-i18n-vars", JSON.stringify({ n }));
    links[0].setAttribute("aria-describedby", chatCount.id);
  }
  /* ---- the phone's tab bar: Chat, Overview and, when the page has a Board link (#v3-board, SALA_BOARD_URL), the Board, at the bottom of the main column (v3-rail.css
     draws it under 760 px only; the drawer then holds what the bar does not). The first two are the Screens' own links, kept in step by paintScreens; the Board tab
     has the bar link's address and is never the open one (the Board is another page) ---- */
  const tabs = el("nav", { id: "v3-tabs", class: "v3-tabs", label: "v3.rail.tabs" });
  const tabOf = (key, name, href) => el("a", { class: "v3-tab", id: "v3-tab-" + name, href }, icon(IC[name]), el("span", { class: "v3-tab-t", text: key }));
  const tabChat = tabOf("ui.hdr.chat", "chat", links[0].getAttribute("href"));
  const tabOvw = tabOf("common.overview", "overview", links[1].getAttribute("href"));
  const boardLink = $("#v3-board");
  tabs.append(tabChat, tabOvw);
  if (boardLink && boardLink.getAttribute("href")) tabs.append(tabOf("v3.bar.board", "board", boardLink.getAttribute("href")));
  const tabCount = el("span", { id: "v3-tab-unread", class: "v3-nav-count", hidden: "", "aria-hidden": "true" });
  tabChat.append(tabCount);
  const mainCol = $("#main");
  if (mainCol) mainCol.append(tabs);
  // Search on a phone is the drawer's own search box (the bar has no icon for it)

  // the icon rail's entry that needs room: it opens the sidebar for this page (the saved choice stays)
  const searchIc = el("button", { type: "button", id: "v3-nav-search", class: "v3-nav v3-nav-folded", label: "common.search" }, icon(IC.search));
  screens.append(searchIc);
  const searchSec = $("#v3-sec-search");
  if (head) head.after(screens); else side.prepend(screens);
  if (searchSec) screens.after(searchSec);

  /* ---- the phone's drawer rows for the chat strip's two lists (the strip has no tabs on a phone): "On it" at the top of the drawer with the count the tab showed, and "Your move"
     only where the bar has no Board tab (the Board is the Your move list's home; with no Board address a phone would have no way to it). A press closes the drawer and opens
     that list in the strip (app.js chatOpenList). app.js paints them with each read of the strip (SalaV3Waits.paint); drawn on a phone only (v3-rail.css), and while a chat session is set ---- */
  const waitRow = (id, ic, label) => {
    const count = el("span", { class: "v3-nav-count", "aria-hidden": "true", raw: "0" });
    const b = el("button", { type: "button", id, class: "v3-nav" }, icon(IC[ic]), label, count);
    return { b, count };
  };
  const hasBoardTab = !!(boardLink && boardLink.getAttribute("href"));
  const moveName = el("span", { class: "v3-lbl", text: "chat.group" });
  const onitRow = waitRow("v3-nav-onit", "onit", el("span", { class: "v3-lbl", text: "v3.side.onit" }));
  const moveRow = waitRow("v3-nav-move", "move", moveName);
  const waits = el("nav", { id: "v3-waits", class: "v3-screens", label: "chat.onit.tabs", hidden: "" }, onitRow.b);
  if (!hasBoardTab) waits.append(moveRow.b);
  screens.after(waits);
  for (const [row, key] of [[onitRow, "onit"], [moveRow, "move"]]) {
    row.b.addEventListener("click", () => {
      if (typeof closeDrawer === "function") closeDrawer();
      // after this click has reached the document: a press outside the strip shuts an open list (app.js shouldCloseStrip), and this one must not
      setTimeout(() => { if (typeof chatOpenList === "function") chatOpenList(key); }, 0);
    });
  }
  window.SalaV3Waits = {
    // on: a chat session is set (the strip is drawn); n: the Your move count; onit: the On it count; group: the Your move list's name (the group's, as the tab said it)
    paint({ on, n, onit, group }) {
      waits.hidden = !on;
      onitRow.count.textContent = String(onit);
      moveRow.count.textContent = String(n);
      if (group) { moveName.textContent = group; moveName.removeAttribute("data-i18n"); }
      moveRow.b.setAttribute("aria-label", moveName.textContent + ", " + n);
      onitRow.b.setAttribute("aria-label", I.t("v3.side.onit") + ", " + onit);
      onitRow.b.removeAttribute("data-i18n-aria-label");
    },
  };

  /* ---- the fold: "open" (260 px) or "folded" (56 px, icons) on a wide screen; a phone has the drawer. The saved choice is this browser's (localStorage, like the
     theme); with none, open from 1100 px and folded below. `forced`: the icon rail opened for this page only ---- */
  const SIDE_KEY = "sala-v3-side";
  const wideMq = window.matchMedia("(min-width: 1100px)");
  let forced = false;
  const saved = () => { try { const v = localStorage.getItem(SIDE_KEY); return v === "folded" || v === "open" ? v : null; } catch { return null; } };
  const sideState = () => (forced ? "open" : saved() || (wideMq.matches ? "open" : "folded"));
  const narrowNow = () => window.matchMedia("(max-width: 760px)").matches;
  // the toggle says whether the sidebar is open: on a wide screen the docked one, on a phone the drawer
  function syncFold() {
    fold.setAttribute("aria-expanded", String(narrowNow() ? document.body.classList.contains("side-open") : sideState() === "open"));
  }
  function applySide() {
    root.setAttribute("data-v3-side", sideState());
    syncFold();
  }
  fold.addEventListener("click", () => {
    if (narrowNow()) { if (typeof closeDrawer === "function") closeDrawer(); return; }   // a phone: the toggle is at the drawer's top left, where the bar's button is, so it closes the drawer
    const next = sideState() === "open" ? "folded" : "open";
    forced = false;
    try { localStorage.setItem(SIDE_KEY, next); } catch { /* not kept; it still applies to this page */ }
    applySide();
  });
  // the sidebar shows its search box: a phone opens the drawer, a folded rail opens for this page
  function showSearch() {
    if (narrowNow()) { if (typeof openDrawer === "function" && !document.body.classList.contains("side-open")) openDrawer(); return; }
    if (sideState() === "folded") { forced = true; applySide(); }
  }
  searchIc.addEventListener("click", () => { showSearch(); const q = $("#side-q"); if (q) q.focus({ preventScroll: true }); });
  if (wideMq.addEventListener) wideMq.addEventListener("change", applySide);
  applySide();

  // the open Screen, and where Chat goes: the chat session's own view (#chat); with none named, the root, which the address opens as the chat
  function paintScreens() {
    let chat = false;
    try { chat = !!(chatView.data && chatView.data.session); } catch { /* not read yet */ }
    const chatHref = addr ? addr.path(chat ? "#chat" : "") || "./" : "./";
    links[0].setAttribute("href", chatHref);
    tabChat.setAttribute("href", chatHref);
    mark.setAttribute("href", chatHref);
    const here = addr ? addr.here() : "";
    const on = here === "" || here === "#chat" || here.startsWith("#s=") ? "chat" : here === "#sessions" ? "overview" : here === "#schedules" ? "pages" : "";
    for (const a of links) { if (a.id === "v3-go-" + on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); }
    for (const a of [tabChat, tabOvw]) { if (a.id === "v3-tab-" + on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); }
  }
  mark.addEventListener("click", () => { if (typeof setDrawer === "function") setDrawer(false); });
  window.addEventListener("popstate", paintScreens);
  window.addEventListener("hashchange", paintScreens);

  // the bar: the button that opens the drawer (a phone), and the label that names the open session when it is not the front agent
  const openBtn = el("button", { type: "button", id: "v3-rail-open", class: "v3-rail-open", "aria-controls": "sidebar", "aria-expanded": "false", label: "v3.rail.open" });
  const burger = toggle && $("svg", toggle);
  if (burger) openBtn.append(burger.cloneNode(true));
  bar.prepend(openBtn);
  openBtn.addEventListener("click", () => { if (typeof openDrawer === "function") openDrawer(); });
  const who = el("div", { id: "v3-rail-who", class: "v3-rail-who", hidden: "" });
  const slot = $("#v3-bar-strip");
  if (slot) slot.after(who); else bar.append(who);
  new MutationObserver(() => { openBtn.setAttribute("aria-expanded", String(document.body.classList.contains("side-open"))); syncFold(); })
    .observe(document.body, { attributes: true, attributeFilter: ["class"] });
  window.matchMedia("(max-width: 760px)").addEventListener("change", syncFold);

  function paint() {
    let sessions = [], chat = null, selected = null, on = false, plain = false;
    try {
      sessions = [...state.byName.values()];
      selected = state.selected || null;
      on = !!state.prefs && state.prefs.v3Advanced === true;
      chat = chatView.data && chatView.data.configured ? chatView.data : null;
      const front = chat && sessions.find((s) => s.name === chat.session);
      plain = !!front && front.name === selected && !inChatView(front);   // the chat session is open as a plain session view (#s=<name>)
    } catch { /* the page's state is not there yet: nothing to draw */ }
    const m = railModel(sessions, chat, selected, on, plain);
    root.toggleAttribute("data-v3-advanced", m.on);
    root.toggleAttribute("data-advanced", m.other);
    who.hidden = !m.other;
    who.textContent = m.other ? selected : "";
    paintUnread(m.on ? m.front : null);
    paintScreens();
    if (window.SalaV3Menu) SalaV3Menu.refresh();
  }

  // the switch in the menu changed (v3-menu.js saves it with savePrefs, which sets the page's copy at once): what it gates comes or goes now
  document.addEventListener("change", (e) => { if (e.target && e.target.id === "v3-advanced") paint(); });
  window.SalaV3Rail = { paint, railModel, showSearch };
})();
