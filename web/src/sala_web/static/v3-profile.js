"use strict";
/* The chat session's profile sheet: its picture and its name, set by the owner. The server puts this script in the page (index.html, <!--v3-->);
   the routes are routes_profile.py.

   It opens from the avatar of the chat session in the header's pill (v3-rail.js calls `mark` and `pressed`). A picture chosen on the device is
   cut to a round frame with Cropt (static/vendor/cropt, loaded when first needed) and sent as a 512 px square JPEG, so no size or quality is
   asked for. The sheet is a layer, as the item sheet is (app.js defineLayer("profile", ...)): Back, Escape and Forward are the page's. */
(function () {
  const I = SalaI18n;
  const SIDE = 512;
  const CROP_CSS = "static/vendor/cropt/cropt.css";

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
  function word(node, key, vars, kind) {
    for (const [k, v] of Object.entries(I.attrs(key, vars, kind))) { if (k === "text") node.textContent = v; else node.setAttribute(k, v); }
  }
  const button = (cls, key) => el("button", { type: "button", class: cls, text: key });

  /* ---- the sheet, drawn once ---- */
  const title = el("h2", { id: "v3-profile-title", text: "v3.profile.title" });
  const shut = el("button", { type: "button", class: "v3-profile-x", label: "v3.profile.close" }, "\u2715");
  const face = el("span", { class: "v3-profile-face", "aria-hidden": "true" });
  const file = el("input", { type: "file", accept: "image/*", class: "v3-profile-file", hidden: "" });
  const pick = button("v3-profile-main", "v3.profile.pick"), prev = button("v3-profile-other", "v3.profile.prev"), drop = button("v3-profile-other", "v3.profile.remove");
  const name = el("input", { id: "v3-profile-name", type: "text", autocomplete: "off", enterkeyhint: "done" });
  const saveName = button("v3-profile-main", "v3.profile.save");
  const reset = el("button", { type: "button", class: "v3-profile-reset", hidden: "" });
  const home = el("div", { class: "v3-profile-home" }, face, el("div", { class: "v3-profile-acts" }, pick, prev, drop), file,
    el("label", { for: "v3-profile-name", text: "v3.profile.name" }), el("div", { class: "v3-profile-row" }, name, saveName), reset);
  const stage = el("div", { class: "v3-profile-stage" });
  const cancel = button("v3-profile-other", "v3.profile.cancel"), savePicture = button("v3-profile-main", "v3.profile.save");
  const crop = el("div", { class: "v3-profile-crop", hidden: "" }, stage, el("div", { class: "v3-profile-acts v3-profile-end" }, cancel, savePicture));
  const status = el("p", { class: "v3-profile-status", role: "status", hidden: "" });
  const card = el("div", { class: "v3-profile-card", role: "dialog", "aria-modal": "true", "aria-labelledby": "v3-profile-title" },
    el("div", { class: "v3-profile-top" }, title, shut), home, crop, status);
  const sheet = el("div", { id: "v3-profile", class: "v3-profile", hidden: "" }, card);
  const toast = el("div", { id: "v3-profile-toast", class: "v3-profile-toast", role: "status", hidden: "" });
  document.body.append(sheet, toast);

  let cur = null, push = () => {}, pop = () => {}, toastTimer = 0, busy = false;

  const say = (key, vars) => {
    status.hidden = !key;
    if (key) word(status, key, vars); else status.textContent = "";
  };
  function setBusy(on) {
    busy = on;
    for (const b of card.querySelectorAll("button:not(.v3-profile-x), input")) b.disabled = on;
    if (!on) draw();
  }
  function draw() {
    const d = cur && cur.doc;
    pick.disabled = busy;
    prev.disabled = busy || !d || !d.canBack;
    drop.disabled = busy || !d || !d.picture;
    saveName.disabled = name.disabled = busy || !d;
    reset.hidden = !d || !d.custom;
    reset.disabled = busy;
    if (!d) return;
    name.setAttribute("maxlength", String(d.nameMax));
    word(reset, "v3.profile.reset", { name: d.defaultName });
    SalaAvatar(face, cur.session, (Array.from(d.name)[0] || "?").toUpperCase());
  }

  /* ---- the server ---- */
  async function ask(path, init) {
    let r, body = null;
    try { r = await fetch(path, { cache: "no-store", ...init }); body = await r.json(); } catch { /* said below */ }
    if (!r || !r.ok || !body) throw new Error((body && body.error) || I.t("v3.profile.offline"));
    return body;
  }
  // the name and picture everywhere the page draws them: the copy of the name the page was served with, api/config (v3-names.js reads it: the
  // pictures, the thread's author line) and api/chat (app.js: the header, the pill, the tab's title, the sidebar's entry)
  async function repaint(doc) {
    const tag = document.querySelector("script[data-chat-name]");
    if (tag) tag.setAttribute("data-chat-name", doc.name);
    try { await fetch("api/config", { cache: "no-store" }); } catch { /* the next version check reads it again */ }
    if (typeof loadChatMarks === "function") await loadChatMarks();
  }
  // one change: the request, then the page drawn again. The new profile, or null with the reason said
  async function change(path, init) {
    if (busy) return null;
    say("");
    setBusy(true);
    let doc = null;
    try { doc = await ask(path, init); } catch (e) { say("v3.profile.failed", { why: e.message }); }
    if (doc) { if (cur) cur.doc = doc; await repaint(doc); }
    setBusy(false);
    return doc;
  }
  const post = (path) => change(path, { method: "POST" });
  const postName = (value) => change("api/profile/name", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: value }) });
  const goBack = () => post("api/profile/picture/back");

  function hideToast() { clearTimeout(toastTimer); toast.hidden = true; toast.replaceChildren(); }
  function saved(undo) {
    hideToast();
    const again = button("v3-profile-undo", "v3.profile.undo");
    again.addEventListener("click", async () => { hideToast(); await undo(); });
    toast.append(el("span", { text: "v3.profile.saved" }), again);
    toast.hidden = false;
    toastTimer = setTimeout(hideToast, 8000);
  }

  /* ---- the name ---- */
  async function storeName(value) {
    const before = cur && cur.doc ? cur.doc.custom : "";
    const doc = await postName(value);
    if (!doc) return;
    if (cur) name.value = doc.name;
    shutSheet();
    saved(() => postName(before));
  }
  saveName.addEventListener("click", () => storeName(name.value));
  name.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); storeName(name.value); } });
  reset.addEventListener("click", () => storeName(""));

  /* ---- the picture ---- */
  function loadCrop() {
    if (!document.querySelector('link[href="' + CROP_CSS + '"]')) document.head.append(el("link", { rel: "stylesheet", href: CROP_CSS }));
    return import("./vendor/cropt/cropt.js");
  }
  function endCrop() {
    const c = cur && cur.crop;
    if (cur) cur.crop = null;
    if (c) { if (c.cropt) c.cropt.destroy(); URL.revokeObjectURL(c.url); }
    stage.replaceChildren();
    stage.classList.remove("cropt-container");
    crop.hidden = true;
    home.hidden = false;
    word(title, "v3.profile.title");
  }
  async function startCrop(picked) {
    if (!cur || cur.crop) return;
    say("");
    if (/svg/i.test(picked.type)) { say("v3.profile.badPicture"); return; }
    const mine = cur.crop = { url: URL.createObjectURL(picked), cropt: null };
    home.hidden = true;
    crop.hidden = false;
    savePicture.disabled = true;
    word(title, "v3.profile.fit");
    try {
      const { Cropt } = await loadCrop();
      if (!cur || cur.crop !== mine) return;
      const side = Math.min(320, card.clientWidth - 32);
      stage.style.setProperty("--crop", side + "px");
      mine.cropt = new Cropt(stage, { viewport: { width: side - 32, height: side - 32, borderRadius: "50%" }, mouseWheelZoom: "on" });
      await mine.cropt.bind(mine.url);
      if (cur && cur.crop === mine) savePicture.disabled = false;
    } catch {
      if (cur && cur.crop === mine) { endCrop(); say("v3.profile.badPicture"); }
    }
  }
  // the framed part as a 512 px JPEG; a see-through part is white (a JPEG has no other way to hold it)
  async function cut(cropt) {
    const part = await cropt.toCanvas(SIDE);
    const out = document.createElement("canvas");
    out.width = out.height = SIDE;
    const ctx = out.getContext("2d");
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, SIDE, SIDE);
    ctx.drawImage(part, 0, 0, SIDE, SIDE);
    return new Promise((done, fail) => out.toBlob((b) => (b ? done(b) : fail(new Error("no picture"))), "image/jpeg", 0.9));
  }
  pick.addEventListener("click", () => file.click());
  file.addEventListener("change", () => {
    const picked = file.files && file.files[0];
    file.value = "";   // the same file can be chosen again
    if (picked) startCrop(picked);
  });
  cancel.addEventListener("click", () => { endCrop(); draw(); });
  savePicture.addEventListener("click", async () => {
    const mine = cur && cur.crop;
    if (!mine || !mine.cropt || busy) return;
    let blob;
    try { blob = await cut(mine.cropt); } catch { say("v3.profile.badPicture"); return; }
    const doc = await change("api/profile/picture", { method: "POST", headers: { "Content-Type": "image/jpeg" }, body: blob });
    if (!doc) return;
    shutSheet();
    saved(goBack);
  });
  prev.addEventListener("click", goBack);
  drop.addEventListener("click", () => change("api/profile/picture", { method: "DELETE" }));

  /* ---- open and close ---- */
  async function openSheet(session) {
    if (cur) return;
    const mine = cur = { session, doc: null, crop: null, opener: document.activeElement };
    hideToast();
    endCrop();
    say("");
    name.value = "";
    face.textContent = "";
    draw();
    sheet.hidden = false;
    $("#app").inert = true;
    shut.focus({ preventScroll: true });
    try {
      const doc = await ask("api/profile");
      if (cur !== mine) return;
      mine.doc = doc;
      name.value = doc.name;
      draw();
    } catch (e) {
      if (cur === mine) say("v3.profile.failed", { why: e.message });
    }
  }
  function closeSheet() {
    const s = cur;
    if (!s) return;
    endCrop();
    cur = null;
    sheet.hidden = true;
    $("#app").inert = false;
    if (s.opener && s.opener.isConnected && typeof s.opener.focus === "function") s.opener.focus({ preventScroll: true });
  }
  function shutSheet() { if (cur) { closeSheet(); pop(); } }
  function open(session) {
    if (cur) return;
    openSheet(session);
    push();
  }
  shut.addEventListener("click", shutSheet);
  sheet.addEventListener("click", (e) => { if (e.target === sheet) shutSheet(); });
  sheet.addEventListener("keydown", (e) => {
    if (e.key !== "Tab") return;
    const list = [...card.querySelectorAll("button, input, [tabindex='0']")].filter((n) => !n.disabled && n.offsetParent !== null);
    if (!list.length) return;
    const first = list[0], last = list[list.length - 1], at = document.activeElement;
    if (e.shiftKey && (at === first || !card.contains(at))) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && (at === last || !card.contains(at))) { e.preventDefault(); first.focus(); }
  });

  /* ---- the way in: the chat session's avatar ---- */
  // the face in the header is a button when it is the chat session's and the page is the owner's (v3-rail.js calls this at each drawing)
  function mark(node, session) {
    let chat = null;
    try { chat = chatSessionName(); } catch { /* app.js is not there yet: the next drawing marks it */ }
    const can = !!session && session === chat && document.documentElement.getAttribute("data-owner") !== "0";
    node.dataset.chat = can ? session : "";
    if (can) {
      node.setAttribute("role", "button");
      node.setAttribute("tabindex", "0");
      word(node, "v3.profile.title", undefined, "aria-label");
      node.removeAttribute("aria-hidden");
    } else {
      for (const a of ["role", "tabindex", "aria-label", "data-i18n-aria-label"]) node.removeAttribute(a);
      node.setAttribute("aria-hidden", "true");
    }
    if (can && !node.dataset.keys) {
      node.dataset.keys = "1";
      node.addEventListener("keydown", (e) => {
        if (!node.dataset.chat || (e.key !== "Enter" && e.key !== " ")) return;
        e.preventDefault();
        e.stopPropagation();
        open(node.dataset.chat);
      });
    }
  }
  // a press on the pill: on the face (or the strip of the pill left of it) it opens the sheet, and the pill's own action does not run
  function pressed(e, node) {
    if (!node.dataset.chat) return false;
    if (!node.contains(e.target) && !(e.detail > 0 && e.clientX <= node.getBoundingClientRect().right + 4)) return false;
    open(node.dataset.chat);
    return true;
  }

  window.SalaV3Profile = {
    mark,
    pressed,
    layer(pushRec, popKind) {
      push = () => pushRec({ profile: 1 });
      pop = () => popKind("profile");
      return {
        isOpen: () => !!cur,
        show: () => { let s = null; try { s = chatSessionName(); } catch { /* not read yet */ } if (s) openSheet(s); },
        hide: () => closeSheet(),
        close: shutSheet,
      };
    },
  };
})();
