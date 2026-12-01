"use strict";
/* The /v3 page's everyday menu. The server puts this script in the page at /v3 only (index.html, <!--v3-->); the old page never loads it.

   The ⋯ menu (#top-tools, which v3-bar.js put under the bar's buttons) holds, top to bottom, five short groups and the version line (v3.js):

     Screens     Chat, Overview, Pages            links to the page's own views (app.js goes to them in place), then "Open the old page" (/old/, a full-page navigation)
     Search      the sidebar's box, #side-q       the same form and input, moved: Ctrl+K and "/" and Enter work as they did
     View        Color mode, Thinking & tool calls   (the page's own #menu-view, less its Chat / Terminal switch)
     Settings    Language                         the sidebar foot's switch, moved
     Advanced    one switch, the saved setting v3Advanced (api/prefs, saved by the page's savePrefs, as showTools is)

   The session's facts (role, lane, tmux name) are hidden by v3-bar.css, and the Chat / Terminal switch by v3-menu.css. Every element the page wired is
   moved with `append`, never cloned, so its handlers stay on it.

   Explanatory text is a tooltip: a small button after the label opens one box, a second press on it, a press anywhere else or Escape closes it. Nothing
   opens on a mouse hover or on focus alone, and no explanation is drawn inline. A native `title` is dropped from what moves in here, for the same reason.

   Loaded before app.js; what it uses of app.js (savePrefs, state, setTopMenu, search) it reads when it is used, never at load. */
(function () {
  const $ = (s, r = document) => r.querySelector(s);
  const menu = $("#top-tools"), menuBtn = $("#top-menu-btn"), view = $("#menu-view");
  const form = $("#side-search"), input = $("#side-q"), lang = $(".side-lang"), tools = $("#show-tools");
  if (!menu || !menuBtn || !view || !form || !input || !lang || !tools || typeof SalaI18n === "undefined") return;   // a page without them is left as it is
  const I = SalaI18n;

  // an element whose words follow the language in place (data-i18n*, which SalaI18n.apply words again)
  function el(tag, props, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (k === "class") n.className = v;
      else if (k === "text") { n.textContent = I.t(v); n.setAttribute("data-i18n", v); }
      else if (k === "label") { n.setAttribute("aria-label", I.t(v)); n.setAttribute("data-i18n-aria-label", v); }
      else n.setAttribute(k, v);
    }
    n.append(...kids);
    return n;
  }
  const head = (key, id) => el("h3", { class: "menu-head", id, text: key });
  const section = (name, key, ...kids) => {
    const h = head(key, "v3-h-" + name);
    return el("section", { class: "menu-sec v3-sec", id: "v3-sec-" + name, "aria-labelledby": h.id }, h, ...kids);
  };

  /* ---- the tooltip: one box, opened by the small button that names it ---- */
  const tip = el("div", { id: "v3-tip", class: "v3-tip", role: "note", hidden: "" });
  let tipBtn = null;
  function tipButton(key) {
    const b = el("button", { type: "button", class: "v3-tip-btn", "aria-expanded": "false", "aria-controls": "v3-tip", label: "ui.explain", "data-tip": key },
      el("span", { class: "v3-tip-q", "aria-hidden": "true" }));
    b.firstChild.textContent = "?";
    b.addEventListener("click", () => (tipBtn === b ? closeTip() : openTip(b)));
    return b;
  }
  function placeTip() {
    if (!tipBtn) return;
    const b = tipBtn.getBoundingClientRect(), m = menu.getBoundingClientRect(), vw = document.documentElement.clientWidth, vh = window.innerHeight;
    const w = Math.min(280, Math.max(160, m.width - 16), vw - 16);
    tip.style.width = w + "px";
    const h = tip.getBoundingClientRect().height;
    let left = Math.min(b.right, m.right - 8) - w;
    left = Math.max(8, Math.min(left, vw - w - 8));
    let top = b.bottom + 4;
    if (top + h > vh - 8) top = Math.max(8, b.top - h - 4);
    tip.style.left = left + "px";
    tip.style.top = top + "px";
  }
  function openTip(b) {
    if (tipBtn) tipBtn.setAttribute("aria-expanded", "false");
    tipBtn = b;
    const key = b.dataset.tip;
    tip.textContent = I.t(key);
    tip.setAttribute("data-i18n", key);
    tip.hidden = false;
    b.setAttribute("aria-expanded", "true");
    placeTip();
  }
  function closeTip(focus) {
    if (!tipBtn) return;
    const b = tipBtn;
    tipBtn = null;
    b.setAttribute("aria-expanded", "false");
    tip.hidden = true;
    if (focus) b.focus({ preventScroll: true });
  }
  // a press anywhere but the box and its own button closes it (capture: the menu's own handlers do not hide it from here); Escape closes the box and
  // only the box (the page's Escape, which closes the menu, does not run)
  document.addEventListener("click", (e) => { if (tipBtn && !tip.contains(e.target) && !tipBtn.contains(e.target)) closeTip(); }, true);
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || e.isComposing || !tipBtn) return;
    e.stopImmediatePropagation();
    e.preventDefault();
    closeTip(true);
  }, true);
  menu.addEventListener("scroll", () => closeTip(), { passive: true });
  window.addEventListener("resize", () => closeTip());
  I.onChange(() => { if (tipBtn) { tip.textContent = I.t(tipBtn.dataset.tip); placeTip(); } });

  /* ---- Screens ---- */
  const addr = window.SalaAddress;
  const screens = [["chat", "ui.hdr.chat", ""], ["overview", "common.overview", "#sessions"], ["pages", "v3.menu.pages", "#schedules"]];
  const links = screens.map(([name, key, hash]) => {
    const a = el("a", { class: "v3-row v3-link", id: "v3-go-" + name, href: addr ? addr.path(hash) || "v3" : "v3", text: key });
    a.addEventListener("click", () => { if (typeof setTopMenu === "function") setTopMenu(false); });
    return a;
  });
  // the last row of the group: the old page, a full-page navigation (no view of this page, so the page's link handler leaves it to the browser)
  const oldRow = el("a", { class: "v3-row v3-link", id: "v3-go-old", href: "old/", text: "v3.menu.old" });
  const sScreens = section("screens", "v3.menu.screens", ...links, oldRow);

  /* ---- Search: the sidebar's own form, moved. No native title (the tooltip says it) ---- */
  input.removeAttribute("title");
  input.removeAttribute("data-i18n-title");
  const sSearch = section("search", "common.search", el("div", { class: "v3-row v3-search" }, form, tipButton("ui.side.searchTip")));
  // Enter opens the results in place (the sidebar's own submit opens a new tab on a wide screen: that is the old page's way, and a tab leaves the app)
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    e.stopImmediatePropagation();
    if (typeof setTopMenu === "function") setTopMenu(false);
    const q = input.value;
    input.blur();
    if (typeof search !== "undefined" && q.trim()) search.fromBox(q);
  });
  // Ctrl+K, and "/" outside a text field: the menu opens and the cursor is in its box (the page's own handler would open the sidebar's drawer)
  document.addEventListener("keydown", (e) => {
    if (e.isComposing || e.defaultPrevented) return;
    const k = e.key.toLowerCase();
    const hit = (k === "k" && (e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey)
      || (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !(typeof inTextField === "function" && inTextField()));
    if (!hit) return;
    e.preventDefault();
    if (!document.body.classList.contains("top-menu-open")) menuBtn.click();
    input.focus({ preventScroll: true });
    input.select();
  }, true);

  /* ---- View: the page's own section, less the Chat / Terminal switch (v3-menu.css); Color mode first, the thinking toggle with a tooltip ---- */
  const toggle = tools.closest("label");
  toggle.removeAttribute("title");
  toggle.removeAttribute("data-i18n-title");
  const THEME = "sala-v3-theme", MODES = [["", "v3.menu.colorAuto"], ["light", "v3.menu.colorLight"], ["dark", "v3.menu.colorDark"]];
  const stored = () => { try { const v = localStorage.getItem(THEME); return v === "light" || v === "dark" ? v : ""; } catch { return ""; } };
  function paintMode() {
    const now = stored();
    for (const b of colorRow.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b.dataset.mode === now));
  }
  function setMode(mode) {
    try { if (mode) localStorage.setItem(THEME, mode); else localStorage.removeItem(THEME); } catch { /* not kept; it still applies to this page */ }
    if (mode) document.documentElement.setAttribute("data-theme", mode); else document.documentElement.removeAttribute("data-theme");
    paintMode();
  }
  const seg = el("div", { class: "v3-seg", role: "group", label: "v3.menu.color" },
    ...MODES.map(([mode, key]) => {
      const b = el("button", { type: "button", class: "v3-seg-btn", text: key, "aria-pressed": "false" });
      b.dataset.mode = mode;
      b.addEventListener("click", () => setMode(mode));
      return b;
    }));
  const colorRow = el("div", { class: "v3-row v3-color" }, el("span", { class: "v3-label", id: "v3-color-l", text: "v3.menu.color" }), tipButton("v3.menu.colorTip"), seg);
  const toolsRow = el("div", { class: "v3-row v3-tools" });
  toggle.before(colorRow);
  toggle.before(toolsRow);
  toolsRow.append(toggle, tipButton("ui.hdr.toolsTip"));
  setMode(stored());

  /* ---- Settings: the language switch, moved ---- */
  const sSettings = section("settings", "v3.menu.settings", el("div", { class: "v3-row v3-lang" }, el("span", { class: "v3-label", id: "v3-lang-l", text: "side.lang" }), lang));

  /* ---- Advanced: one switch, saved on the server (v3Advanced) ---- */
  const adv = el("input", { type: "checkbox", id: "v3-advanced", role: "switch", class: "v3-switch" });
  const sAdvanced = section("advanced", "v3.menu.advanced",
    el("div", { class: "v3-row v3-adv" }, el("label", { class: "v3-label v3-adv-l", for: "v3-advanced", text: "v3.menu.advanced" }), tipButton("v3.menu.advancedTip"), adv));
  const known = () => typeof state !== "undefined" && state.prefs && state.prefs.v3Advanced === true;
  adv.addEventListener("change", () => {
    if (typeof savePrefs === "function") savePrefs({ v3Advanced: adv.checked });
  });

  /* ---- the order: Screens, Search, View, Settings, Advanced; the version line is last (v3.css) ---- */
  menu.insertBefore(sScreens, view);   // after the hidden Session section: the first group has no rule above it (v3-bar.css)
  menu.insertBefore(sSearch, view);
  view.after(sSettings, sAdvanced);
  menu.append(tip);   // inside the menu: a press on the box is not "outside" for the page's own click-outside handler

  // what the menu shows is read when it opens: the saved switch (the page's copy of the prefs), the open view, the pressed colour
  function onOpen() {
    adv.checked = known();
    // Chat is the chat session's own view (the page's api/chat names it); with none named, the root, which the address opens as the chat
    const chat = typeof chatView !== "undefined" && chatView.data && chatView.data.session;
    if (addr) links[0].setAttribute("href", addr.path(chat ? "#chat" : "") || "v3");   // the chat session's chat view (#chat), not its plain session view
    paintMode();
    const here = addr ? addr.here() : "";
    const on = here === "" || here === "#chat" || here.startsWith("#s=") ? "chat" : here === "#sessions" ? "overview" : here === "#schedules" ? "pages" : "";
    for (const a of links) { if (a.id === "v3-go-" + on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); }
  }
  function sync() {
    if (document.body.classList.contains("top-menu-open")) onOpen(); else closeTip();
  }
  if (window.MutationObserver) new window.MutationObserver(sync).observe(document.body, { attributes: true, attributeFilter: ["class"] });
})();
