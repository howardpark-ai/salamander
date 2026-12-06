"use strict";
/* The /v3 page's sidebar. The server puts this script in the page at /v3 only (index.html, <!--v3-->); the old page never loads it.

   The page's sidebar element (#sidebar) is the one sidebar of the page, drawn always (Advanced does not gate it; it gates entries inside it). Top to bottom:

     the head        one row, 44 px high, the same in every state: the toggle at x 8 to 52, and after it, only while the sidebar is open, the sala logo and the signed-in
                     account's display name (a link to the chat, the chat session's chat view, #chat). The closed rail has no logo (Chat is the same link). On a phone the
                     drawer has the same row, so the button of the bar that opens it and the toggle that closes it are one spot
     Screens         Chat, Overview, Pages (Pages is Advanced's: v3-advanced.js); the open one is marked (aria-current). Folded: three icons
     Search          the box of the old sidebar, moved by v3-menu.js. Folded: an icon that opens the sidebar and puts the cursor in the box
     Sessions        (Advanced only) the rail below, drawn by paint():
                       the front agent        first, by its display name, with the count of replies not yet read (the page's own `unread_count`)
                       Other sessions         one collapsed group below it, a button with the number of rows; every other session is a row with its tmux name and,
                                              while it works, a small dot (no text); the open one is marked
     the foot        Account, Theme, Language, the Advanced switch, with Advanced on the Fleet tools, the version line (v3-menu.js, v3-advanced.js, v3.js).
                     What the ⋯ menu held and the page itself does not need to keep in a menu moved here; the menu keeps the open session's facts and the Chat / Terminal switch.

   It draws the sessions from state.byName, the list the old sidebar draws from; a row is a link to the session, so the page's own link handler opens it
   (selectSession, the stream, the composer, the unread marker are app.js's). renderSidebar (app.js) hands the drawing to paint() here on /v3 and
   the old list is not drawn: no project grouping, no drag, no fold, no fork, no Unread-only or Show-all, no New session row, no colour foot.

   On a wide screen the sidebar is docked beside the thread: 260 px, or a 60 px rail of icons when it is folded. The fold button toggles it and the choice
   is kept in this browser (localStorage `sala-v3-side`, "folded" or "open", like the theme); with no choice made it is open from 1100 px and folded below
   that. A press on the Search or Sessions icon of the folded rail opens it for this page only (the saved choice is not changed). On a phone it is the
   page's own drawer, opened by a button at the left of the bar (openDrawer: its Back entry and its scrim are the page's) and closed by the toggle in its own
   top row (the same spot), a row, the scrim, Escape or Back. The icons of the rail keep their x and y open or closed (the Chat icon at x 20 to 40, y 48 to 92).

   Attributes on <html> carry the state: `data-v3-side` ("open" or "folded": the width of the docked sidebar), `data-v3-advanced` (the switch is on) and
   `data-advanced` (the switch is on and a session other than the front agent is open: v3-names.js names the sender by its tmux name, and the label in the
   bar names the session). With the front agent open the page is the daily one.

   The tooltip of the group is a button that opens one box; a second press on it, a press anywhere else or Escape closes it. Nothing opens on hover. */
(function () {
  const root = document.documentElement;
  const $ = (s, r = document) => r.querySelector(s);
  const side = $("#sidebar"), bar = $("#v3-bar"), toggle = $("#side-open");
  if (root.dataset.ui !== "v3" || !side || !bar || typeof SalaI18n === "undefined") return;
  const I = SalaI18n;

  // <rail-words> (the tests run what is between these two markers in node)
  // What the rail shows, from the sessions, the chat session's answer (or null), the open session's name and the switch: the front agent (the chat
  // session's row, when one is named and live), the others in the order the list has them, whether the rail is on, and whether a session other than
  // the front agent is open (the advanced look). `shown`, when given, is the list the others come from (app.js railSessions: what the old sidebar shows);
  // the front agent is still looked up in all of `sessions`.
  function railModel(sessions, chat, selected, on, shown, plain) {
    const front = chat && chat.configured === true && typeof chat.session === "string" ? chat.session : "";
    const row = sessions.find((s) => s.name === front) || null;
    return {
      on: on === true,
      front: row,
      frontName: row && typeof chat.name === "string" && chat.name ? chat.name : row ? row.name : "",
      others: (shown || sessions).filter((s) => s !== row),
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
  const rail = el("nav", { id: "v3-rail", class: "v3-rail", label: "v3.rail.sessions" });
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
    search: '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
    sessions: '<path d="M8 6.5h12M8 12h12M8 17.5h12M4 6.5h.01M4 12h.01M4 17.5h.01"/>',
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
  // the icon rail's two entries that need room: they open the sidebar for this page (the saved choice stays)
  const searchIc = el("button", { type: "button", id: "v3-nav-search", class: "v3-nav v3-nav-folded", label: "common.search" }, icon(IC.search));
  const sessionsIc = el("button", { type: "button", id: "v3-nav-sessions", class: "v3-nav v3-nav-folded v3-nav-adv", label: "v3.rail.sessions" }, icon(IC.sessions));
  screens.append(searchIc, sessionsIc);
  const searchSec = $("#v3-sec-search");
  if (head) head.after(screens); else side.prepend(screens);
  if (searchSec) screens.after(searchSec);
  (searchSec || screens).after(rail);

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
    closeTip();
  });
  // the sidebar shows its search box: a phone opens the drawer, a folded rail opens for this page
  function showSearch() {
    if (narrowNow()) { if (typeof openDrawer === "function" && !document.body.classList.contains("side-open")) openDrawer(); return; }
    if (sideState() === "folded") { forced = true; applySide(); }
  }
  searchIc.addEventListener("click", () => { showSearch(); const q = $("#side-q"); if (q) q.focus({ preventScroll: true }); });
  sessionsIc.addEventListener("click", () => { forced = true; applySide(); const first = rail.querySelector("a,button"); if (first) first.focus({ preventScroll: true }); });
  if (wideMq.addEventListener) wideMq.addEventListener("change", applySide);
  applySide();

  // the open Screen, and where Chat goes: the chat session's own view (#chat); with none named, the root, which the address opens as the chat
  function paintScreens() {
    let chat = false;
    try { chat = !!(chatView.data && chatView.data.session); } catch { /* not read yet */ }
    const chatHref = addr ? addr.path(chat ? "#chat" : "") || "./" : "./";
    links[0].setAttribute("href", chatHref);
    mark.setAttribute("href", chatHref);
    const here = addr ? addr.here() : "";
    const on = here === "" || here === "#chat" || here.startsWith("#s=") ? "chat" : here === "#sessions" ? "overview" : here === "#schedules" ? "pages" : "";
    for (const a of links) { if (a.id === "v3-go-" + on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); }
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

  /* ---- the tooltip: one box, opened by the small button beside the group's name ---- */
  const tip = el("div", { id: "v3-rail-tip", class: "v3-rail-tip", role: "note", hidden: "" });
  document.body.append(tip);
  let tipBtn = null;
  function placeTip() {
    if (!tipBtn) return;
    const b = tipBtn.getBoundingClientRect(), vw = document.documentElement.clientWidth, vh = window.innerHeight;
    const w = Math.min(260, vw - 16);
    tip.style.width = w + "px";
    const h = tip.getBoundingClientRect().height;
    tip.style.left = Math.max(8, Math.min(b.left, vw - w - 8)) + "px";
    tip.style.top = (b.bottom + 4 + h > vh - 8 ? Math.max(8, b.top - h - 4) : b.bottom + 4) + "px";
  }
  function openTip(b) {
    if (tipBtn) tipBtn.setAttribute("aria-expanded", "false");
    tipBtn = b;
    tip.textContent = I.t("v3.rail.tip");
    tip.setAttribute("data-i18n", "v3.rail.tip");
    tip.hidden = false;
    b.setAttribute("aria-expanded", "true");
    placeTip();
  }
  function closeTip(focus) {
    if (!tipBtn) return;
    const b = tipBtn;
    tipBtn = null;
    tip.hidden = true;
    if (b.isConnected) { b.setAttribute("aria-expanded", "false"); if (focus) b.focus({ preventScroll: true }); }
  }
  document.addEventListener("click", (e) => { if (tipBtn && !tip.contains(e.target) && !tipBtn.contains(e.target)) closeTip(); }, true);
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || e.isComposing || !tipBtn) return;
    e.stopImmediatePropagation();
    e.preventDefault();
    closeTip(true);
  }, true);
  rail.addEventListener("scroll", () => closeTip(), { passive: true });
  window.addEventListener("resize", () => closeTip());

  /* ---- the rows ---- */
  // the front agent's row opens its chat view (#chat); every other row, a plain session view
  const href = (name, front) => (addr ? addr.path(front ? "#chat" : "#s=" + encodeURIComponent(name)) : null) || (front ? "chat" : "s/" + encodeURIComponent(name));
  let othersOpen = false, lastSelected = null;

  function row(s, label, selected, front) {
    const a = el("a", { class: "v3-rail-row" + (front ? " v3-rail-front" : ""), href: href(s.name, front), "data-key": s.name });
    if (selected) a.setAttribute("aria-current", "page");
    if (s.sleeping !== undefined) a.classList.add("v3-rail-asleep");
    if (!front && s.status === "busy") a.append(el("span", { class: "v3-rail-dot", role: "img", label: "v3.work.label" }));
    a.append(el("span", { class: "v3-rail-name", raw: label }));
    if (front) {
      let n = 0;
      try { n = unreadOf(s); } catch { n = 0; }
      if (n > 0) {
        const c = el("span", { class: "v3-rail-count", role: "img", "aria-label": I.t("app.unread.count", { n }), "data-i18n-aria-label": "app.unread.count", "data-i18n-vars": JSON.stringify({ n }) });
        c.textContent = n > 9 ? "9+" : String(n);
        a.append(c);
      }
    }
    // a plain tap on a row hides the drawer (the page's own link handler then opens the session; its history step closes the drawer's entry)
    a.addEventListener("click", (e) => { if (!(e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) && typeof setDrawer === "function") setDrawer(false); });
    return a;
  }

  function paint() {
    let sessions = [], shown = null, chat = null, selected = null, on = false, plain = false;
    try {
      sessions = [...state.byName.values()];
      shown = railSessions();   // app.js: the list the old sidebar shows by default (no back-role, Slack or sleeping session unless it is open)
      selected = state.selected || null;
      on = !!state.prefs && state.prefs.v3Advanced === true;
      chat = chatView.data && chatView.data.configured ? chatView.data : null;
      const front = chat && sessions.find((s) => s.name === chat.session);
      plain = !!front && front.name === selected && !inChatView(front);   // the chat session is open as a plain session view (#s=<name>)
    } catch { /* the page's state is not there yet: nothing to draw */ }
    const m = railModel(sessions, chat, selected, on, shown, plain);
    root.toggleAttribute("data-v3-advanced", m.on);
    root.toggleAttribute("data-advanced", m.other);
    who.hidden = !m.other;
    who.textContent = m.other ? selected : "";
    paintScreens();
    if (window.SalaV3Menu) SalaV3Menu.refresh();
    if (!m.on) { closeTip(); rail.replaceChildren(); return; }

    const keep = rail.contains(document.activeElement) ? document.activeElement.getAttribute("data-key") || document.activeElement.id : null;
    const top = rail.scrollTop;
    if (selected !== lastSelected) {   // the open session is never hidden in the closed group
      lastSelected = selected;
      if (m.others.some((s) => s.name === selected)) othersOpen = true;
    }
    const kids = [el("h2", { class: "v3-rail-title", text: "v3.rail.sessions" })];
    if (m.front) kids.push(row(m.front, m.frontName, !plain && m.front.name === selected, true));
    if (m.others.length) {
      const busy = m.others.some((s) => s.status === "busy");
      const list = el("div", { class: "v3-rail-list", id: "v3-rail-list" });
      if (!othersOpen) list.hidden = true;
      for (const s of m.others) list.append(row(s, s.name, s.name === selected, false));
      const toggleBtn = el("button", { type: "button", class: "v3-rail-others", id: "v3-rail-others", "aria-controls": "v3-rail-list", "aria-expanded": String(othersOpen) },
        el("span", { class: "v3-rail-chev", "aria-hidden": "true" }), el("span", { class: "v3-rail-others-l", text: "v3.rail.others" }),
        el("span", { class: "v3-rail-n", raw: String(m.others.length) }));
      if (busy && !othersOpen) toggleBtn.append(el("span", { class: "v3-rail-any", "aria-hidden": "true" }));
      toggleBtn.addEventListener("click", () => {
        othersOpen = !othersOpen;
        list.hidden = !othersOpen;
        toggleBtn.setAttribute("aria-expanded", String(othersOpen));
        const any = $(".v3-rail-any", toggleBtn);
        if (any) any.hidden = othersOpen;
        else if (!othersOpen && busy) toggleBtn.append(el("span", { class: "v3-rail-any", "aria-hidden": "true" }));
      });
      const tb = el("button", { type: "button", class: "v3-rail-tip-btn", id: "v3-rail-tip-btn", "aria-expanded": String(!!tipBtn), "aria-controls": "v3-rail-tip", label: "ui.explain" },
        el("span", { class: "v3-rail-q", "aria-hidden": "true", raw: "?" }));
      tb.addEventListener("click", () => (tipBtn && tipBtn.id === tb.id ? closeTip() : openTip(tb)));
      if (tipBtn) tipBtn = tb;   // the box is open: its button is the new one
      kids.push(el("div", { class: "v3-rail-group" }, el("div", { class: "v3-rail-head" }, toggleBtn, tb), list));
    } else closeTip();
    rail.replaceChildren(...kids);
    rail.scrollTop = top;
    if (tipBtn) placeTip();
    if (keep) {
      const back = [...rail.querySelectorAll("[data-key],[id]")].find((n) => (n.getAttribute("data-key") || n.id) === keep);
      if (back) back.focus({ preventScroll: true });
    }
  }

  // the switch in the menu changed (v3-menu.js saves it with savePrefs, which sets the page's copy at once): the rail comes or goes now
  document.addEventListener("change", (e) => { if (e.target && e.target.id === "v3-advanced") paint(); });
  window.SalaV3Rail = { paint, railModel, showSearch };
})();
