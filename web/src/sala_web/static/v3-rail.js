"use strict";
/* The /v3 page's rail. The server puts this script in the page at /v3 only (index.html, <!--v3-->); the old page never loads it.

   With Advanced on (the saved setting v3Advanced, switched in the menu: v3-menu.js) the page's sidebar element is a one-list rail:

     the front agent        first, by its display name, with the count of replies not yet read (the page's own `unread_count`)
     Other sessions         one collapsed group below it, a button with the number of rows; every other session is a row with its tmux name and,
                            while it works, a small dot (no text); the open one is marked

   It draws from state.byName, the list the old sidebar draws from; a row is a link to the session, so the page's own link handler opens it
   (selectSession, the stream, the composer, the unread marker are app.js's). renderSidebar (app.js) hands the drawing to paint() here on /v3 and
   the old list is not drawn: no project grouping, no drag, no fold, no fork, no Unread-only or Show-all, no New session row, no colour foot.
   With Advanced off there is no rail and no drawer: the sheet hides the sidebar, its edge strip and its scrim (display: none, so no tab stops).

   On a wide screen the rail is docked beside the thread; on a phone it is the page's own drawer, opened by a button at the left of the bar row
   (openDrawer: its Back entry, its scrim and its close button are the page's) and closed by a row, the scrim or Back.

   Two attributes on <html> carry the state: `data-v3-advanced` (the switch is on: the rail) and `data-advanced` (the switch is on and a session other
   than the front agent is open: v3-names.js names the sender by its tmux name, and the label in the bar names the session). With the front agent open
   the page is the daily one.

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
  if (head) head.after(rail); else side.prepend(rail);

  // the bar: the button that opens the drawer (a phone), and the label that names the open session when it is not the front agent
  const openBtn = el("button", { type: "button", id: "v3-rail-open", class: "v3-rail-open", "aria-controls": "sidebar", "aria-expanded": "false", label: "v3.rail.open" });
  const icon = toggle && $("svg", toggle);
  if (icon) openBtn.append(icon.cloneNode(true));
  bar.prepend(openBtn);
  openBtn.addEventListener("click", () => { if (typeof openDrawer === "function") openDrawer(); });
  const who = el("div", { id: "v3-rail-who", class: "v3-rail-who", hidden: "" });
  const slot = $("#v3-bar-strip");
  if (slot) slot.after(who); else bar.append(who);
  new MutationObserver(() => openBtn.setAttribute("aria-expanded", String(document.body.classList.contains("side-open"))))
    .observe(document.body, { attributes: true, attributeFilter: ["class"] });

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
  const addr = window.SalaAddress;
  // the front agent's row opens its chat view (#chat); every other row, a plain session view
  const href = (name, front) => (addr ? addr.path(front ? "#chat" : "#s=" + encodeURIComponent(name)) : null) || (front ? "v3/chat" : "v3/s/" + encodeURIComponent(name));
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
  window.SalaV3Rail = { paint, railModel };
})();
