"use strict";
/* The /v3 page's everyday menu. The server puts this script in the page at /v3 only (index.html, <!--v3-->); the old page never loads it.

   The ⋯ menu (#top-tools, which v3-bar.js put under the bar's buttons) holds, top to bottom, short sections and the version line (v3.js). A section is a small
   dim title over ONE box that holds its rows, and the gap between two sections is wider than the gap between two rows, so what belongs to what shows at a
   glance. A title is never said again by its first row:

     Account     the signed-in email, Sign out, Switch account   only where the server has an account source (api/account, account.py); see below
     Screens     Chat, Overview, Pages            links to the page's own views (app.js goes to them in place); the open one has a tick; then "Open the old page" (/old/, a full-page navigation)
     (search)    the sidebar's box, #side-q       no title: the box is the row. The same form and input, moved: Ctrl+K and "/" and Enter work as they did
     View        Theme                            one icon button that steps Auto, Light, Dark (the page's own #menu-view keeps its Chat / Terminal switch for Advanced)
     Settings    Language                         the sidebar foot's switch, moved, drawn small
     (advanced)  one switch, no title             the saved setting v3Advanced (api/prefs, saved by the page's savePrefs)

   The Shell button is not in the menu: it is an icon button on the bar, next to Reload (v3-bar.js). The page's thinking and tool-call toggle is not in the menu
   either: /v3 always hides them (body.hide-tools is kept on below), and the toggle stays in the page, out of sight, because app.js reads and writes it.

   The session's facts (role, lane, tmux name) are hidden by v3-bar.css, and the Chat / Terminal switch by v3-menu.css. Every element the page wired is
   moved with `append`, never cloned, so its handlers stay on it.

   Explanatory text is a tooltip: a small button after the label opens one box, a second press on it, a press anywhere else or Escape closes it. Nothing
   opens on a mouse hover or on focus alone, and no explanation is drawn inline. A native `title` is dropped from what moves in here, for the same reason.

   Loaded before app.js; what it uses of app.js (savePrefs, state, setTopMenu, search) it reads when it is used, never at load. */
(function () {
  const $ = (s, r = document) => r.querySelector(s);
  const menu = $("#top-tools"), menuBtn = $("#top-menu-btn"), view = $("#menu-view");
  const form = $("#side-search"), input = $("#side-q"), lang = $(".side-lang");
  if (!menu || !menuBtn || !view || !form || !input || !lang || typeof SalaI18n === "undefined") return;   // a page without them is left as it is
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
  // a section: a small title over one box (`v3-grp`) that holds its rows. With no title key the section is named for a screen reader only (aria-label)
  const grp = (...rows) => el("div", { class: "v3-grp" }, ...rows);
  const section = (name, key, ...rows) => {
    if (!key) return el("section", { class: "menu-sec v3-sec", id: "v3-sec-" + name }, grp(...rows));
    const h = el("h3", { class: "menu-head", id: "v3-h-" + name, text: key });
    return el("section", { class: "menu-sec v3-sec", id: "v3-sec-" + name, "aria-labelledby": h.id }, h, grp(...rows));
  };
  const named = (sec, key) => { sec.setAttribute("aria-label", I.t(key)); sec.setAttribute("data-i18n-aria-label", key); return sec; };
  // small line icons (static markup of our own, on a 24 x 24 grid)
  const TICK = '<svg class="v3-ck" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';
  const ICON = {
    "": '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
    light: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    dark: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  };
  const svg = (inner) => '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + inner + "</svg>";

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

  /* ---- Account: who the sign-in proxy says this browser is (api/account), asked when the page opens and again when the menu opens after 30 s. No source set on the server (the default) = no section at all.
     A source with no one signed in = one grey row. The two rows go to the proxy's own paths, which the server hands over (settings, not written here). A letter in a
     circle, never a picture: a provider's picture would be a request to a third party ---- */
  const accId = el("div", { class: "v3-row v3-acc-id" });
  const accDot = el("span", { class: "v3-acc-dot", "aria-hidden": "true" });
  const accMail = el("span", { class: "v3-grow v3-acc-mail" });
  const accNone = el("div", { class: "v3-row v3-acc-none", text: "v3.menu.notSignedIn", hidden: "" });
  const accOut = el("a", { class: "v3-row v3-acc-link", id: "v3-acc-out", href: "/oauth2/sign_out", text: "v3.menu.signOut", hidden: "" });
  const accSwitch = el("a", { class: "v3-row v3-acc-link", id: "v3-acc-switch", href: "/oauth2/sign_out", text: "v3.menu.switchAccount", hidden: "" });
  accId.append(accDot, accMail);
  const accTip = tipButton("v3.menu.accountTip");   // in the row only while someone is signed in
  accId.hidden = true;
  const sAccount = section("account", "v3.menu.account", accId, accNone, accOut, accSwitch);
  sAccount.hidden = true;
  let accSeq = 0, accAt = 0;
  async function paintAccount() {
    const seq = ++accSeq;
    accAt = Date.now();
    let doc = null;
    try {
      const r = await fetch("api/account", { cache: "no-store" });
      if (r.ok) doc = await r.json();
    } catch { /* the section stays as it was */ }
    if (seq !== accSeq || !doc) return;
    const email = typeof doc.email === "string" && doc.email ? doc.email : "";
    sAccount.hidden = !doc.source;
    accId.hidden = !email;
    accNone.hidden = !!email;
    accOut.hidden = accSwitch.hidden = !email;
    if (!email) { if (tipBtn === accTip) closeTip(); accTip.remove(); return; }
    accId.append(accTip);
    accMail.textContent = email;
    accDot.textContent = (Array.from(email)[0] || "").toUpperCase();
    if (typeof doc.signOut === "string") accOut.setAttribute("href", doc.signOut);
    if (typeof doc.switch === "string") accSwitch.setAttribute("href", doc.switch);
  }

  /* ---- Screens ---- */
  const addr = window.SalaAddress;
  const screens = [["chat", "ui.hdr.chat", ""], ["overview", "common.overview", "#sessions"], ["pages", "v3.menu.pages", "#schedules"]];
  const links = screens.map(([name, key, hash]) => {
    const a = el("a", { class: "v3-row v3-link", id: "v3-go-" + name, href: addr ? addr.path(hash) || "v3" : "v3" }, el("span", { class: "v3-grow", text: key }));
    a.insertAdjacentHTML("beforeend", TICK);
    a.addEventListener("click", () => { if (typeof setTopMenu === "function") setTopMenu(false); });
    return a;
  });
  // the last row of the group: the old page, a full-page navigation (no view of this page, so the page's link handler leaves it to the browser)
  const oldRow = el("a", { class: "v3-row v3-link", id: "v3-go-old", href: "old/", text: "v3.menu.old" });
  const sScreens = section("screens", "v3.menu.screens", ...links, oldRow);

  /* ---- Search: the sidebar's own form, moved. No native title (the tooltip says it) ---- */
  input.removeAttribute("title");
  input.removeAttribute("data-i18n-title");
  const sSearch = named(section("search", null, el("div", { class: "v3-row v3-search" }, form, tipButton("ui.side.searchTip"))), "common.search");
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

  /* ---- View: the page's own section; its box holds one row, Theme, with one icon button (the Chat / Terminal switch stays above the box, for Advanced) ---- */
  const THEME = "sala-v3-theme", MODES = [["", "v3.menu.colorAuto"], ["light", "v3.menu.colorLight"], ["dark", "v3.menu.colorDark"]];
  const stored = () => { try { const v = localStorage.getItem(THEME); return v === "light" || v === "dark" ? v : ""; } catch { return ""; } };
  function paintMode() {
    const now = stored();
    themeBtn.dataset.pref = now || "system";   // the icon shown follows it (v3-menu.css); the three icons stay in the button, so a press on one is never on a node that left the page
    const at = MODES.findIndex(([m]) => m === now);   // the name says where it stands and what a press does
    themeBtn.setAttribute("aria-label", I.t("v3.menu.colorNext", { label: I.t("v3.menu.color"), now: I.t(MODES[at][1]), next: I.t(MODES[(at + 1) % MODES.length][1]) }));
  }
  function setMode(mode) {
    try { if (mode) localStorage.setItem(THEME, mode); else localStorage.removeItem(THEME); } catch { /* not kept; it still applies to this page */ }
    if (mode) document.documentElement.setAttribute("data-theme", mode); else document.documentElement.removeAttribute("data-theme");
    paintMode();
  }
  // one button: Auto, then Light, then Dark, then Auto again; its icon and its name say where it stands
  const themeBtn = el("button", { type: "button", class: "v3-theme-btn", id: "v3-theme" });
  themeBtn.innerHTML = Object.entries(ICON).map(([mode, inner]) => svg(inner).replace("<svg ", '<svg data-m="' + (mode || "system") + '" ')).join("");
  themeBtn.addEventListener("click", () => { const i = MODES.findIndex(([m]) => m === stored()); setMode(MODES[(i + 1) % MODES.length][0]); });
  view.append(grp(el("div", { class: "v3-row v3-color" }, el("span", { class: "v3-grow", id: "v3-color-l", text: "v3.menu.color" }), themeBtn)));
  setMode(stored());
  I.onChange(paintMode);

  /* ---- Thinking and tool calls are never shown on /v3: the page's class stays on whatever app.js does with the saved choice (the page's toggle is out of sight, v3-menu.css) ---- */
  const pinHidden = () => { if (!document.body.classList.contains("hide-tools")) document.body.classList.add("hide-tools"); };
  pinHidden();

  /* ---- Settings: the language switch, moved ---- */
  const sSettings = section("settings", "v3.menu.settings", el("div", { class: "v3-row v3-lang" }, el("span", { class: "v3-grow", id: "v3-lang-l", text: "side.lang" }), lang));

  /* ---- Advanced: one switch, no title, saved on the server (v3Advanced) ---- */
  const adv = el("input", { type: "checkbox", id: "v3-advanced", role: "switch", class: "v3-switch" });
  const sAdvanced = named(section("advanced", null,
    el("div", { class: "v3-row v3-adv" }, el("label", { class: "v3-grow v3-adv-l", for: "v3-advanced", text: "v3.menu.advanced" }), tipButton("v3.menu.advancedTip"), adv)), "v3.menu.advanced");
  const known = () => typeof state !== "undefined" && state.prefs && state.prefs.v3Advanced === true;
  adv.addEventListener("change", () => {
    if (typeof savePrefs === "function") savePrefs({ v3Advanced: adv.checked });
  });

  /* ---- the order: Screens, Search, View, Settings, Advanced; the version line is last (v3-menu.css) ---- */
  menu.insertBefore(sScreens, view);   // after the hidden Session section: the first group has no rule above it (v3-bar.css)
  menu.insertBefore(sSearch, view);
  menu.insertBefore(sAccount, sScreens);   // the first group
  view.after(sSettings, sAdvanced);
  menu.append(tip);   // inside the menu: a press on the box is not "outside" for the page's own click-outside handler

  // what the menu shows is read when it opens: the saved switch (the page's copy of the prefs), the open view, the pressed colour
  function onOpen() {
    adv.checked = known();
    if (Date.now() - accAt > 30000) paintAccount();   // asked once when the page opens; again on opening the menu only when that answer is 30 s old (the server keeps one for 60 s)
    // Chat is the chat session's own view (the page's api/chat names it); with none named, the root, which the address opens as the chat
    const chat = typeof chatView !== "undefined" && chatView.data && chatView.data.session;
    if (addr) links[0].setAttribute("href", addr.path(chat ? "#chat" : "") || "v3");   // the chat session's chat view (#chat), not its plain session view
    paintMode();
    const here = addr ? addr.here() : "";
    const on = here === "" || here === "#chat" || here.startsWith("#s=") ? "chat" : here === "#sessions" ? "overview" : here === "#schedules" ? "pages" : "";
    for (const a of links) { if (a.id === "v3-go-" + on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); }
  }
  function sync() {
    pinHidden();
    if (document.body.classList.contains("top-menu-open")) onOpen(); else closeTip();
  }
  paintAccount();
  if (window.MutationObserver) new window.MutationObserver(sync).observe(document.body, { attributes: true, attributeFilter: ["class"] });
})();
