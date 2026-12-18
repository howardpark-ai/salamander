"use strict";
/* The page's everyday entries. The server puts this script in the page (index.html, <!--v3-->).

   The entries the ⋯ menu used to hold now sit in the sidebar (the rail, v3-rail.js, owns its top: the wordmark and the Screens): this script makes the
   rest of it. Short sections, each a small dim title over the one group that holds its rows. In the sidebar a line starts a titled section and every menu row has an
   icon. A title is never said again by its first row. In the sidebar, top to bottom after the Screens:

     (search)    the sidebar's box, #side-q       no title: the box is the row, one bordered field. The same form and input, moved: Ctrl+K and "/" and Enter work as they did
   and in the foot of the sidebar (#v3-side-foot, the last block, pinned to the bottom of a tall window and scrolling with the list in a short one):
     the account row (#v3-acc-row)   ONE row at the bottom: a letter in a circle and the display name (or "Settings" where there is no account source). A press opens
                 ONE popup (#v3-acc-pop) upward, which an outside press or Escape closes. It is drawn in the body, fixed over the window, so the sidebar's clip does not cut it:
       Account     the signed-in email, the display name (a small inline edit), Switch account   only where the server has an account source (api/account, account.py); see below
       Settings    a group in the same popup:
                   Theme            one icon button that steps Auto, Light, Dark
                   Colors           the colour picker's round button (colortool.js; its #side-colors, moved): dark theme only, no line where it draws nothing
                   Language         the sidebar foot's switch, moved, drawn small
                   Notifications    one switch, only in a browser that can take a push, or in the Android app (v3-push.js)
       (advanced)  one switch, no title, joined to Settings   the saved setting v3Advanced (api/prefs, saved by the page's savePrefs)
       Sign out
     Fleet tools Schedules, Machines, Usage analysis   Advanced only (v3-advanced.js), a section of the foot above the account row
     the version lines and the app's update row (v3.js) stay in the foot, outside the popup, above the row
     (the folded icon rail draws the foot's account row alone, as its avatar: the same row opens the same popup, to the right of the rail; no version there)

   The ⋯ menu (#top-tools, which v3-bar.js put under the bar's buttons) keeps what cannot move into the sidebar because it belongs to the open session and
   not to the page: the Session facts and the Chat / Terminal switch (the page's own #menu-session and #menu-view), both Advanced only. With Advanced off the
   menu is empty and v3-rail.css does not draw its button.

   The Shell button is an icon button on the bar, next to Reload (v3-bar.js); on a phone the bar has no room for it and the menu has a Shell entry that presses it. The page's thinking and tool-call toggle is not in the menu
   either: the page always hides them (body.hide-tools is kept on below), and the toggle stays in the page, out of sight, because app.js reads and writes it.

   Every element the page wired is moved with `append`, never cloned, so its handlers stay on it.

   Explanatory text is a tooltip: a small button after the label opens one box, a second press on it, a press anywhere else or Escape closes it. Nothing
   opens on a mouse hover or on focus alone, and no explanation is drawn inline. A native `title` is dropped from what moves in here, for the same reason.

   Loaded before app.js; what it uses of app.js (savePrefs, state, setTopMenu, search) it reads when it is used, never at load. */
(function () {
  const $ = (s, r = document) => r.querySelector(s);
  const menu = $("#top-tools"), menuBtn = $("#top-menu-btn"), side = $("#sidebar");
  const form = $("#side-search"), input = $("#side-q"), lang = $(".side-lang");
  if (!menu || !menuBtn || !side || !form || !input || !lang || typeof SalaI18n === "undefined") return;   // a page without them is left as it is
  const I = SalaI18n;

  // <name-cache> (the tests run what is between these two markers in node; v3-rail.js reads what it writes: `sala-v3-who`, then `sala-v3-name:<address>`)
  // The header's name is kept in this browser under the address it belongs to, so it is never one account's name under another's key. Only the signed-in
  // account's entry is held (the one before it, and the older single `sala-v3-name` key, are dropped); with no address or no name nothing is held.
  function keepName(store, email, name) {
    const prev = store.getItem("sala-v3-who");
    store.removeItem("sala-v3-name");
    if (prev) store.removeItem("sala-v3-name:" + prev);
    if (email && name) { store.setItem("sala-v3-who", email); store.setItem("sala-v3-name:" + email, name); }
    else store.removeItem("sala-v3-who");
  }
  // </name-cache>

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

  // the icon at the left of each menu row of the sidebar's foot; v3-advanced.js draws its Fleet tools rows from the same table (SalaV3Menu.rowIcon)
  const ROW_ICON = {
    name: '<path d="M4 20l1-4L16.5 4.5a2.1 2.1 0 0 1 3 3L8 19zM14.5 6.5l3 3"/>',
    signOut: '<path d="M10 4H4v16h6M15 8l4 4-4 4M19 12H9"/>',
    switchAccount: '<path d="M4 8h14M14 4l4 4-4 4M20 16H6M10 12l-4 4 4 4"/>',
    theme: '<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="currentColor"/>',
    colors: '<path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.4 0 2-.9 2-1.8 0-1.2-1-1.6-1-2.7 0-.9.7-1.5 1.7-1.5H17a3.5 3.5 0 0 0 3.5-3.5A8.5 8.5 0 0 0 12 3.5zM7.5 11h.01M10 7.5h.01M14.5 7.5h.01"/>',
    language: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c5 4.8 5 12.2 0 17-5-4.8-5-12.2 0-17z"/>',
    notifications: '<path d="M6.5 10a5.5 5.5 0 0 1 11 0v4.5l2 3h-15l2-3zM10 20.5h4"/>',
    advanced: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    schedules: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    machines: '<path d="M4 4.5h16v6H4zM4 13.5h16v6H4zM7.5 7.5h.01M7.5 16.5h.01"/>',
    usage: '<path d="M4 20h16M7 16v-5M12 16V6M17 16v-8"/>',
    shell: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 9l3 3-3 3M13 15h4"/>',
    reload: '<path d="M20 12a8 8 0 1 1-2.6-5.9M20 4.5V9h-4.5"/>',
  };
  function rowIcon(name) {
    const t = document.createElement("template");
    t.innerHTML = '<svg class="v3-row-ic" data-ic="' + name + '" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + ROW_ICON[name] + "</svg>";
    return t.content.firstChild;
  }
  // an account link: its words in a span of their own, so a language change rewrites the span and leaves the icon
  const accLink = (id, key, icon) => el("a", { class: "v3-row v3-acc-link", id, href: new URL("oauth2/sign_out", document.baseURI).pathname, hidden: "" }, rowIcon(icon), el("span", { class: "v3-grow", text: key }));

  /* ---- the tooltip: one box, opened by the small button that names it ---- */
  const tip = el("div", { id: "v3-tip", class: "v3-tip", role: "note", hidden: "" });
  const foot = el("div", { id: "v3-side-foot", class: "v3-side-foot" });   // the sidebar's lower part (below)
  let tipBtn = null;
  // `key` names the box's one sentence; with `body` (a function that returns an element) the box holds that element instead
  function tipButton(key, body) {
    const b = el("button", { type: "button", class: "v3-tip-btn", "aria-expanded": "false", "aria-controls": "v3-tip", label: "ui.explain", "data-tip": key },
      el("span", { class: "v3-tip-q", "aria-hidden": "true" }));
    b.firstChild.textContent = "?";
    b.tipBody = body;
    b.addEventListener("click", () => (tipBtn === b ? closeTip() : openTip(b)));
    return b;
  }
  function placeTip() {
    if (!tipBtn) return;
    const b = tipBtn.getBoundingClientRect(), m = (tipBtn.closest("#top-tools, #sidebar, #v3-acc-pop, #overview-pane") || menu).getBoundingClientRect(), vw = document.documentElement.clientWidth, vh = window.innerHeight;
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
  function fillTip(b) {
    tip.classList.toggle("v3-tip-rich", !!b.tipBody);
    if (b.tipBody) {
      tip.removeAttribute("data-i18n");
      tip.replaceChildren(b.tipBody());
    } else {
      tip.textContent = I.t(b.dataset.tip);
      tip.setAttribute("data-i18n", b.dataset.tip);
    }
  }
  function openTip(b) {
    if (tipBtn) tipBtn.setAttribute("aria-expanded", "false");
    tipBtn = b;
    fillTip(b);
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
  side.addEventListener("scroll", () => closeTip(), { passive: true });
  const overviewPane = $("#overview-pane");
  if (overviewPane) overviewPane.addEventListener("scroll", () => closeTip(), { passive: true });
  window.addEventListener("resize", () => closeTip());
  I.onChange(() => { if (tipBtn) { fillTip(tipBtn); placeTip(); } });

  /* ---- Account: who the sign-in proxy says this browser is (api/account), asked when the page opens and again when the menu opens after 30 s. No source set on the server (the default) = no section at all.
     A source with no one signed in = one grey row. The two rows go to the proxy's own paths, which the server hands over (settings, not written here). A letter in a
     circle, never a picture: a provider's picture would be a request to a third party ---- */
  const accId = el("div", { class: "v3-row v3-acc-id" });
  const accDot = el("span", { class: "v3-acc-dot", "aria-hidden": "true" });   // in the account row (below)
  const GEAR = svg('<circle cx="12" cy="12" r="3"/><path d="M12 2.5v2.4M12 19.1v2.4M2.5 12h2.4M19.1 12h2.4M5.3 5.3L7 7M17 17l1.7 1.7M5.3 18.7L7 17M17 7l1.7-1.7"/>');
  const setDot = (letter) => { if (letter) accDot.textContent = letter; else accDot.innerHTML = GEAR; };   // with no signed-in address the circle holds a small cog
  const accMail = el("span", { class: "v3-grow v3-acc-mail" });
  const accNone = el("div", { class: "v3-row v3-acc-none", text: "v3.menu.notSignedIn", hidden: "" });
  const accOut = accLink("v3-acc-out", "v3.menu.signOut", "signOut");
  const accSwitch = accLink("v3-acc-switch", "v3.menu.switchAccount", "switchAccount");
  accId.append(accMail);
  const accTip = tipButton("v3.menu.accountTip");   // in the row only while someone is signed in
  accId.hidden = true;
  /* the display name, the sidebar header's text: a row with the name on a button; a press turns it into a small inline edit (Enter or Save keeps it, Escape
     leaves it, an empty name takes the saved one away and the part of the address before the @ shows again). Saved by the server for this signed-in address only */
  const nameLabel = el("span", { class: "v3-grow", text: "v3.menu.name" });
  const nameShown = el("span", { class: "v3-acc-name-v" });
  const nameBtn = el("button", { type: "button", class: "v3-row v3-acc-name-btn", id: "v3-acc-name" }, rowIcon("name"), nameLabel, nameShown);
  const nameIn = el("input", { type: "text", class: "v3-acc-name-in", id: "v3-acc-name-in", maxlength: "40", autocomplete: "off", label: "v3.menu.name" });
  const nameSave = el("button", { type: "button", class: "v3-acc-name-save", id: "v3-acc-name-save", text: "v3.menu.nameSave" });
  const nameEdit = el("div", { class: "v3-row v3-acc-name-edit", hidden: "" }, nameIn, nameSave);
  const nameFail = el("div", { class: "v3-row v3-acc-name-fail", role: "alert", text: "v3.menu.nameFail", hidden: "" });
  const accName = el("div", { class: "v3-acc-name", hidden: "" }, nameBtn, nameEdit, nameFail);
  let accNameNow = "", accEmail = "";
  function nameMode(editing) {
    nameBtn.hidden = editing;
    nameEdit.hidden = !editing;
    if (editing) { nameFail.hidden = true; nameIn.value = accNameNow; nameIn.focus({ preventScroll: true }); nameIn.select(); }
    else if (nameEdit.contains(document.activeElement)) nameBtn.focus({ preventScroll: true });
  }
  function showName(name) {
    accNameNow = name;
    nameShown.textContent = name;
    paintRow();
    try { keepName(localStorage, accEmail, name); } catch { /* not kept; it still shows */ }   // the header's name (v3-rail.js) reads it at start
    document.dispatchEvent(new CustomEvent("sala-v3-name", { detail: name }));
  }
  async function saveName() {
    nameSave.disabled = true;
    try {
      const r = await fetch("api/account/name", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: nameIn.value }) });
      if (!r.ok) throw new Error(String(r.status));
      showName((await r.json()).name);
      nameMode(false);
    } catch { nameFail.hidden = false; } finally { nameSave.disabled = false; }
  }
  nameBtn.addEventListener("click", () => nameMode(true));
  nameSave.addEventListener("click", saveName);
  nameIn.addEventListener("keydown", (e) => {
    if (e.isComposing) return;
    if (e.key === "Enter") { e.preventDefault(); saveName(); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); nameMode(false); }
  });
  const sAccount = named(section("account", null, accId, accName, accNone, accSwitch), "v3.menu.account");
  const sOut = named(section("signout", null, accOut), "v3.menu.signOut");
  sAccount.hidden = sOut.hidden = true;
  // leaving the account (both links are full navigations) drops the kept name, so the next person to open this page does not see it before the answer comes
  for (const a of [accOut, accSwitch]) a.addEventListener("click", () => { try { keepName(localStorage, "", ""); } catch { /* not kept anyway */ } });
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
    accEmail = email;
    sAccount.hidden = !doc.source;
    sOut.hidden = !(doc.source && email);
    accId.hidden = !email;
    accName.hidden = !(email && typeof doc.name === "string" && doc.name);   // the server names every signed-in address (the saved name, else the part before the @)
    accNone.hidden = !!email;
    accOut.hidden = !(email && typeof doc.signOut === "string" && doc.signOut);   // a page reached through the board's relay has no sign-out of its own
    accSwitch.hidden = !(email && typeof doc.switch === "string" && doc.switch);
    if (!email) { if (tipBtn === accTip) closeTip(); accTip.remove(); nameMode(false); showName(""); accMail.replaceChildren(); accMail.removeAttribute("title"); setDot(""); paintRow(); return; }
    accId.append(accTip);
    if (typeof doc.name === "string" && doc.name && !nameEdit.contains(document.activeElement)) showName(doc.name);
    /* break points after @ and each dot (a <wbr> between the pieces, no zero-width character, so the text is still the address); overflow-wrap:anywhere in the css is the fallback for one piece too long */
    accMail.replaceChildren(...email.split(/(?<=[@.])/).flatMap((piece, i) => (i ? [document.createElement("wbr"), piece] : [piece])));
    accMail.title = email;
    setDot((Array.from(email)[0] || "").toUpperCase());
    paintRow();
    if (typeof doc.signOut === "string") accOut.setAttribute("href", doc.signOut);
    if (typeof doc.switch === "string") accSwitch.setAttribute("href", doc.switch);
  }

  /* ---- Search: the sidebar's own form, moved. No native title (the tooltip says it) ---- */
  input.removeAttribute("title");
  input.removeAttribute("data-i18n-title");
  const sSearch = named(section("search", null, el("div", { class: "v3-row v3-search" }, form, tipButton("ui.side.searchTip"))), "common.search");
  // Enter opens the results in place (the sidebar's own submit opens a new tab on a wide screen: that is the sidebar markup's own way, and a tab leaves the app)
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    e.stopImmediatePropagation();
    if (typeof setTopMenu === "function") setTopMenu(false);
    if (typeof setDrawer === "function") setDrawer(false);   // a phone: the drawer goes, the results are the page
    const q = input.value;
    input.blur();
    if (typeof search !== "undefined" && q.trim()) search.fromBox(q);
  });
  // Ctrl+K, and "/" outside a text field: the sidebar shows its box (a phone's drawer opens, an icon rail opens for this page) and the cursor is in it
  // (the page's own handler would open the sidebar's drawer)
  document.addEventListener("keydown", (e) => {
    if (e.isComposing || e.defaultPrevented) return;
    const k = e.key.toLowerCase();
    const hit = (k === "k" && (e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey)
      || (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !(typeof inTextField === "function" && inTextField()));
    if (!hit) return;
    e.preventDefault();
    if (window.SalaV3Rail) SalaV3Rail.showSearch();
    input.focus({ preventScroll: true });
    input.select();
  }, true);

  /* ---- Theme: a row of the Settings group, with one icon button (the Chat / Terminal switch stays in the ⋯ menu, for Advanced) ---- */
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
  const themeRow = el("div", { class: "v3-row v3-color" }, rowIcon("theme"), el("span", { class: "v3-grow", id: "v3-color-l", text: "v3.menu.color" }), themeBtn);
  setMode(stored());
  I.onChange(paintMode);

  /* ---- Colors: the colour picker (static/colortool.js, wired by colortool-sala.js), one line like the others. The tool draws its round button into #side-colors, so that
     element is moved into the line (the tool finds it by its id when the page starts it, at the end of the body) and no second copy of the tool is made. The tool is for the dark
     theme only: with nothing drawn the line is not shown (v3-menu.css). Its panel is in the body, over the popup ---- */
  const colorHost = $("#side-colors");
  const colorRow = colorHost ? el("div", { class: "v3-row v3-color-pick", id: "v3-color-pick" }, rowIcon("colors"), el("span", { class: "v3-grow", id: "v3-color-pick-l", text: "v3.menu.colors" }), colorHost) : null;

  /* ---- Thinking and tool calls are never shown on the page: the page's class stays on whatever app.js does with the saved choice (the page's toggle is out of sight, v3-menu.css) ---- */
  const pinHidden = () => { if (!document.body.classList.contains("hide-tools")) document.body.classList.add("hide-tools"); };
  pinHidden();

  /* ---- Settings: a group of the popup: Theme, the language switch (moved), then Notifications (v3-push.js) ---- */
  const sSettings = section("settings", "v3.menu.settings", ...[themeRow, colorRow].filter(Boolean), el("div", { class: "v3-row v3-lang" }, rowIcon("language"), el("span", { class: "v3-grow", id: "v3-lang-l", text: "side.lang" }), lang));

  /* ---- Advanced: one switch, no title, saved on the server (v3Advanced) ---- */
  const adv = el("input", { type: "checkbox", id: "v3-advanced", role: "switch", class: "v3-switch" });
  const sAdvanced = named(section("advanced", null,
    el("div", { class: "v3-row v3-adv" }, rowIcon("advanced"), el("label", { class: "v3-grow v3-adv-l", for: "v3-advanced", text: "v3.menu.advanced" }), tipButton("v3.menu.advancedTip"), adv)), "v3.menu.advanced");
  const known = () => typeof state !== "undefined" && state.prefs && state.prefs.v3Advanced === true;
  adv.addEventListener("change", () => {
    if (typeof savePrefs === "function") savePrefs({ v3Advanced: adv.checked });
  });

  /* ---- the account row and its one popup. The row is the last thing in the sidebar's foot; the popup is in the body (the sidebar clips what is
     inside it), fixed over the window and placed above the row from its box. An outside press or Escape closes it; a press on the row opens and closes it ---- */
  const rowLabel = el("span", { class: "v3-grow v3-acc-row-l" });
  const chev = el("span", { class: "v3-acc-chev", "aria-hidden": "true" });
  chev.innerHTML = svg('<path d="M6 15l6-6 6 6"/>');
  const row = el("button", { type: "button", id: "v3-acc-row", class: "v3-acc-row", "aria-haspopup": "dialog", "aria-expanded": "false", "aria-controls": "v3-acc-pop", label: "v3.menu.accountRow" }, accDot, rowLabel, chev);
  setDot("");
  // the row says the display name; with none (no account source, nobody signed in) it says "Settings"
  function paintRow() {
    const name = accNameNow || (accEmail ? accEmail.split("@")[0] : "");
    if (name) { rowLabel.textContent = name; rowLabel.removeAttribute("data-i18n"); }
    else { rowLabel.textContent = I.t("v3.menu.settings"); rowLabel.setAttribute("data-i18n", "v3.menu.settings"); }
  }
  paintRow();
  const pop = el("div", { id: "v3-acc-pop", class: "v3-acc-pop", role: "dialog", label: "v3.menu.accountRow", hidden: "" });
  function placePop() {
    const r = row.getBoundingClientRect(), vw = document.documentElement.clientWidth, vh = window.innerHeight;
    // the folded rail (wide screens): the row is the avatar alone, so the popup opens to its right, its bottom at the avatar's bottom
    const rail = !window.matchMedia("(max-width: 760px)").matches && document.documentElement.getAttribute("data-v3-side") === "folded";
    if (rail) {
      const w = Math.max(160, Math.min(272, vw - r.right - 16));
      pop.style.width = w + "px";
      pop.style.left = Math.min(r.right + 8, Math.max(8, vw - w - 8)) + "px";
      pop.style.bottom = Math.max(8, vh - r.bottom) + "px";
      pop.style.maxHeight = Math.min(vh - 16, Math.max(120, r.bottom - 8)) + "px";
      return;
    }
    const w = Math.min(272, vw - 16);
    pop.style.width = w + "px";
    pop.style.left = Math.max(8, Math.min(r.left, vw - w - 8)) + "px";
    // opens upward from the row, or from the version lines drawn just above it, so the popup does not cover them
    const top = Math.min(r.top, ...[...foot.querySelectorAll(".v3-version")].filter((n) => n.getClientRects().length).map((n) => n.getBoundingClientRect().top));
    pop.style.bottom = Math.max(8, vh - top + 4) + "px";
    pop.style.maxHeight = Math.min(vh - 16, Math.max(120, top - 12)) + "px";
  }
  function openPop() {
    closeTip();
    pop.hidden = false;
    row.setAttribute("aria-expanded", "true");
    placePop();
    const first = [...pop.querySelectorAll("a[href], button, input")].find((n) => n.getClientRects().length);
    if (first) first.focus({ preventScroll: true });
  }
  // the colour picker's panel is in the body, not in the popup, and is a part of it: a press or the focus in it leaves the popup open, and the popup's shutting shuts it
  const inColorPanel = (n) => !!(n && n.closest && n.closest("#ct-pop"));
  const colorBtn = () => pop.querySelector("#ct-btn");
  const colorOpen = () => { const b = colorBtn(); return !!b && b.getAttribute("aria-expanded") === "true"; };
  function closePop(focus) {
    if (pop.hidden) return;
    if (colorOpen()) colorBtn().click();
    if (tipBtn && pop.contains(tipBtn)) closeTip();
    if (!nameEdit.hidden) nameMode(false);
    pop.hidden = true;
    row.setAttribute("aria-expanded", "false");
    if (focus) row.focus({ preventScroll: true });
  }
  row.addEventListener("click", () => (pop.hidden ? openPop() : closePop()));
  // Tab out: focus that moves to something outside both the popup and the row (the popup is the body's last child, so Tab from its last control leaves the page's order) shuts it
  const leaves = (e) => { const to = e.relatedTarget; if (!pop.hidden && to && !pop.contains(to) && !row.contains(to) && !tip.contains(to) && !inColorPanel(to)) closePop(true); };
  pop.addEventListener("focusout", leaves);
  // Tab past the last control (or Shift+Tab before the first) leaves the page's order with no element to take the focus (the popup is the body's last child, so the
  // focus goes on to the browser and focusout has no relatedTarget): the popup shuts and the focus goes to the row
  pop.addEventListener("keydown", (e) => {
    if (e.key !== "Tab" || e.isComposing || e.altKey || e.ctrlKey || e.metaKey) return;
    const all = [...pop.querySelectorAll("a[href], button, input")].filter((n) => n.getClientRects().length && !n.disabled);
    if (!all.length || e.target !== all[e.shiftKey ? 0 : all.length - 1]) return;
    e.preventDefault();
    closePop(true);
  });
  row.addEventListener("focusout", leaves);
  document.addEventListener("click", (e) => { if (!pop.hidden && !pop.contains(e.target) && !row.contains(e.target) && !tip.contains(e.target) && !inColorPanel(e.target)) closePop(); }, true);
  // Escape: the tip's own handler (above, first in line) takes it while a tip is open; the name's edit takes its own; the colour panel takes its own (colortool.js shuts it);
  // else the popup closes and only the popup
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || e.isComposing || pop.hidden || tipBtn || nameEdit.contains(e.target) || colorOpen()) return;
    e.stopImmediatePropagation();
    e.preventDefault();
    closePop(true);
  }, true);
  window.addEventListener("resize", () => { if (!pop.hidden) placePop(); });
  // the page fits the shell to the window a little after a resize (app.js fitShell), which moves the row: the popup is placed from the row's new box then
  if (window.ResizeObserver) new window.ResizeObserver(() => { if (!pop.hidden) placePop(); }).observe(side);
  // fitShell writes the shell's height (--app-h) and the keyboard's class on <html> when it has fitted the shell, and the row has moved by then: place the popup again from the row's box
  // (a resize event or a size change of the drawer is not told of it in every browser, nor in the same frame)
  if (window.MutationObserver) new window.MutationObserver(() => { if (!pop.hidden) placePop(); }).observe(document.documentElement, { attributes: true, attributeFilter: ["style", "class", "data-v3-side"] });
  side.addEventListener("scroll", () => closePop(), { passive: true });

  /* ---- the sidebar: the search box under the Screens (v3-rail.js puts the wordmark and the Screens above it), the foot below
     everything. The tip box is in the body: the sidebar and the menu both open it, and the sidebar clips what is inside it ---- */
  side.append(sSearch, foot);
  // Advanced is the owner's (owner.py): the server marks the page data-owner="0" for any other account, and then the switch is not in the page at all
  // (v3-advanced.js builds the Fleet tools in the foot, so with no switch there is no group either)
  // Shell and Reload, a phone's two (v3-menu.css draws the section up to 760 px only: the bar has Shell and Reload buttons from 761 px): each presses the page's own button (hidden on a
  // phone, its one handler and its aria-expanded stay the page's), after the popup shuts; a key press (detail 0) leaves the focus on the account row
  const shellBtn = $("#shell-btn"), reloadBtn = $("#menu-reload");
  const toolRow = (id, icon, key, target) => {
    const b = el("button", { type: "button", class: "v3-row v3-acc-tool", id }, rowIcon(icon), el("span", { class: "v3-grow", text: key }));
    b.addEventListener("click", (e) => { closePop(e.detail === 0); if (icon === "shell" && typeof closeDrawer === "function") closeDrawer(); target.click(); });
    return b;
  };
  const toolRows = [];
  if (shellBtn) toolRows.push(toolRow("v3-acc-shell", "shell", "common.shell", shellBtn));
  if (shellBtn) { toolRows[0].setAttribute("aria-controls", "shell-drawer"); toolRows[0].setAttribute("aria-expanded", shellBtn.getAttribute("aria-expanded") || "false"); }
  if (reloadBtn) toolRows.push(toolRow("v3-acc-reload", "reload", "common.reload", reloadBtn));
  if (shellBtn && window.MutationObserver) {
    const shellRow = toolRows[0];
    new window.MutationObserver(() => shellRow.setAttribute("aria-expanded", shellBtn.getAttribute("aria-expanded") || "false")).observe(shellBtn, { attributes: true, attributeFilter: ["aria-expanded"] });
  }
  pop.append(sAccount);
  if (toolRows.length) pop.append(section("tools", null, ...toolRows));
  pop.append(sSettings);   // the Advanced switch joins Settings, Sign out is the last
  if (document.documentElement.dataset.owner !== "0") pop.append(sAdvanced);
  pop.append(sOut);
  foot.append(row);   // the Fleet tools (v3-advanced.js) and the version lines and the app's update row (v3.js) are drawn above it (v3.css, `order`)
  if (window.SalaPush) SalaPush.mount(sSettings.querySelector(".v3-grp"), tipButton, rowIcon);   // the Notifications switch, under Language (v3-push.js)
  document.body.append(pop, tip);

  // what the entries show is read when the sidebar is painted (v3-rail.js calls it): the saved switch (the page's copy of the prefs), the pressed colour, the account
  function refresh() {
    adv.checked = known();
    if (Date.now() - accAt > 30000) paintAccount();   // asked once when the page opens; again only when that answer is 30 s old (the server keeps one for 60 s)
    paintMode();
  }
  function sync() {
    pinHidden();
    if (tipBtn && tipBtn.closest("#overview-pane") && !tipBtn.getClientRects().length) closeTip();   /* another view took the pane */
    // the popup goes with its row: a folded rail or a phone's drawer shut takes the row away
    if (typeof pop !== "undefined" && !pop.hidden && (!row.getClientRects().length || (!document.body.classList.contains("side-open") && window.matchMedia("(max-width: 760px)").matches))) closePop();
    if (!tipBtn) return;
    if (!document.body.classList.contains("top-menu-open") && tipBtn.closest("#top-tools")) closeTip();
    if (!document.body.classList.contains("side-open") && window.matchMedia("(max-width: 760px)").matches && tipBtn.closest("#sidebar")) closeTip();   /* a phone's drawer shut */
  }
  paintAccount();
  if (window.MutationObserver) new window.MutationObserver(sync).observe(document.body, { attributes: true, attributeFilter: ["class"] });
  window.SalaV3Menu = { refresh, tipButton, rowIcon };
})();
