"use strict";
/* The page's item sheet. The server puts this script in the page (index.html, <!--v3-->).

   The strip raises `v3:open-item` (v3-strip.js; detail { key, id, url, title }) on a press on a title on a phone, and on a click on an open row's
   "Open item page" link on a wide screen with a mouse. This script answers it: the item opens as a
   full-screen sheet over the chat, with its own Back button. The sheet shows, from the page's own api/v3/item/<key> (itempanel.py):

     Back, the item's id and title, who has the move and since when,
     Description, Ask          the board's text, its [text](url) links as links, the rest as written
     Canvas                    the item's first canvas inline, in a sandboxed frame (srcdoc of api/v3/canvas/<n>, previewpanel.py; allow-scripts only, never allow-same-origin),
                               collapsed to a set height with an Expand button on a phone, a set height on a desktop; under it one card per canvas link: a page of
                               this site (/mockup/<n>, or /mockup/<board>/<n> for an item of another board) is the page's own link card (linkCard, the way to open it full size), another link a plain link. A canvas the
                               board cannot return shows the link alone and one quiet line, never an error
     Ask                       the ask's words (links as in the texts above) and, under them, the board's answer frame (chatanswer.js attach: the same frame a strip row makes, a
                               frame of its own, so no frame is moved), while the item has something to pick
     Step                      the words
     Open on the board         the item's page, in a new tab

   A part with nothing to say is not drawn, its heading with it. The id and title show at once from the strip's row; the rest comes with the read (a
   copy read less than 15 s ago is shown with no new request, an older one is shown first and read again; nothing polls). A failed read shows a line and
   Try again, over the last good copy when there is one.

   The sheet is a layer, as the sidebar drawer is: app.js defineLayer("item", SalaV3Item.layer(...)) gives it the page's one history stack, so the
   browser's Back, the OS's and the Back button close it, one entry per open, and the chat stays mounted underneath (made inert, never hidden or
   taken out; the rail and the tab bar are not, and a press on one of their entries closes the sheet on its way, app.js go()), which keeps its scroll and the composer's draft. Escape is the page's (closeTopLayer). The focus stays in the sheet and goes back to
   the title when it closes. The mover line shows the chat session's display name (chatView.data.name, the api/config chatName value) for
   the chat session's own name on the board (chatView.data.session) and when the item names no mover; any other mover is the board's word as it is. */
(function () {
  const root = document.documentElement;
  if (root.dataset.ui !== "v3" || typeof SalaI18n === "undefined") return;
  const I = SalaI18n;
  const REF = /^(?:[A-Za-z][A-Za-z0-9_-]{0,39}#)?[a-z]?[1-9][0-9]{0,8}$/;   // the shape of a reference (itempanel.py reads it for real: itemref.parse); only a loose check here
  const FRESH = 15000;   // a copy read less than this long ago is shown with no new read (the server's own cache is the same length)

  // <item-words> (the tests run what is between these two markers in node)
  // The pieces of a board text: [{ text }] and [{ text, url }] for each [text](url) with an http(s) address, in order. Nothing else is read as markup.
  function textParts(text) {
    const out = [];
    const re = /\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g;
    let at = 0, m;
    const s = typeof text === "string" ? text : "";
    while ((m = re.exec(s))) {
      if (m.index > at) out.push({ text: s.slice(at, m.index) });
      out.push({ text: m[1], url: m[2] });
      at = m.index + m[0].length;
    }
    if (at < s.length) out.push({ text: s.slice(at) });
    return out;
  }
  // The canvas number of a link to a page of this site (`origin`'s own /mockup/<n>), else 0.
  function mockupOf(url, origin) {
    let u;
    try { u = new URL(String(url || ""), origin); } catch { return 0; }
    const m = u.origin === origin ? /(?:^|\/)mockup\/([1-9][0-9]{0,8})\/*$/.exec(u.pathname) : null;
    return m ? Number(m[1]) : 0;
  }
  // The time an item was updated, in ms: a number is seconds (or ms from 1e12 on), a string a date; 0 when it says none.
  function updatedMs(v) {
    if (typeof v === "number" && Number.isFinite(v) && v > 0) return v < 1e12 ? v * 1000 : v;
    const t = typeof v === "string" ? Date.parse(v) : NaN;
    return Number.isFinite(t) && t > 0 ? t : 0;
  }
  const has = (v) => typeof v === "string" && v.trim() !== "";
  // What the sheet draws of an item: which parts have words.
  function shape(item) {
    const it = item && typeof item === "object" ? item : {};
    return {
      description: has(it.description), ask: has(it.ask), step: has(it.step),
      canvases: (Array.isArray(it.canvases) ? it.canvases : []).filter((c) => c && typeof c === "object" && (has(c.url) || c.number)),
    };
  }
  // Who has the move, as the sheet words it: the chat session's display name for the chat session's own name (or for no mover at all), else the board's word as is.
  function moverWord(mover, session, display) {
    const word = has(mover) ? mover.trim() : "";
    const shown = has(display) ? display.trim() : "";
    if (!word) return shown;
    return shown && has(session) && word === session.trim() ? shown : word;
  }
  // </item-words>

  const $ = (s, r = document) => r.querySelector(s);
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
  const mark = (name, detail) => { if (typeof perfMark === "function") perfMark(name, detail); };

  /* ---- the sheet, drawn once ---- */
  const HEADS = { description: "v3.item.description", canvas: "v3.item.canvas", ask: "v3.item.ask", step: "v3.item.step" };
  const SECTIONS = Object.keys(HEADS);
  const parts = {};
  const back = el("button", { type: "button", class: "v3-item-back", "data-v3-back": "" },
    el("span", { class: "v3-item-chev", "aria-hidden": "true" }), el("span", { text: "v3.item.back" }));
  const idNode = el("p", { class: "v3-item-id" }), titleNode = el("h2", { id: "v3-item-title", class: "v3-item-title" });
  const whoNode = el("span", { class: "v3-item-who" }), sinceNode = el("span", { class: "v3-item-since" });
  const facts = el("p", { class: "v3-item-facts" }, whoNode, sinceNode);
  const retry = el("button", { type: "button", class: "v3-item-retry", text: "v3.item.retry", hidden: "" });
  const noteText = el("span", { class: "v3-item-note-text" });
  const note = el("p", { class: "v3-item-note", role: "status", hidden: "" }, noteText, retry);
  const column = el("div", { class: "v3-item-col" }, idNode, titleNode, facts, note);
  for (const k of SECTIONS) {
    const head = el("h3", { class: "v3-item-h", text: HEADS[k] });
    let sec, body;
    if (k === "ask") {
      parts.askText = el("p", { class: "v3-item-ask" });
      parts.opts = el("ul", { class: "v3-item-opts", hidden: "" });   // the choices the read lists (a page that offers a tap answer sends them), as words
      parts.slot = el("div", { class: "v3-item-slot" });
      sec = el("section", { class: "v3-item-sec", "data-sec": k, hidden: "" }, head, parts.askText, parts.opts, parts.slot);
    } else {
      body = el("div", { class: k === "canvas" ? "v3-item-cards" : "v3-item-text" });
      sec = el("section", { class: "v3-item-sec", "data-sec": k, hidden: "" }, head, body);
      parts[k] = body;
    }
    parts[k + "Sec"] = sec;
    column.append(sec);
  }
  const board = el("a", { class: "v3-item-board", target: "_blank", rel: "noopener noreferrer", text: "v3.item.board", hidden: "" });
  column.append(el("p", { class: "v3-item-more" }, board));
  const sheet = el("div", { id: "v3-item", class: "v3-item", role: "dialog", "aria-labelledby": "v3-item-title", hidden: "" },
    el("div", { class: "v3-item-top" }, back), el("div", { class: "v3-item-scroll" }, column));
  document.body.append(sheet);
  const scroller = $(".v3-item-scroll", sheet);

  /* ---- what is open ---- */
  const cache = new Map();   // key -> { item, at, url }: the last good copy of each item read
  let cur = null;            // the open item: { key, url, opener, token, ctl, frame }
  let push = () => {}, pop = () => {};

  const setHidden = (n, h) => { if (n.hidden !== h) n.hidden = h; };
  function fill(node, text) {
    node.replaceChildren(...textParts(text).map((p) => {
      if (!p.url) return document.createTextNode(p.text);
      return el("a", { class: "v3-item-link", href: p.url, target: "_blank", rel: "noopener noreferrer", raw: p.text });
    }));
  }
  // `board`: the name of the item's board when it is another listed board (the item's answer says), so the card opens that board's canvas, not the home board's of that number
  function card(c, board) {
    const n = mockupOf(c.url, location.origin) || (Number.isSafeInteger(c.number) && c.number > 0 && !has(c.url) ? c.number : 0);
    if (n && typeof linkCard === "function") {
      const k = linkCard({ kind: "mockup", n, board, title: has(c.title) ? c.title.trim() : "" });
      if (k) return k;
    }
    const a = el("a", { class: "v3-item-link", href: c.url, target: "_blank", rel: "noopener noreferrer", raw: has(c.title) ? c.title.trim() : c.url });
    return a;
  }
  /* ---- the inline canvas ---- */
  const canv = new Map();   // ck/number -> { box, view, frame, slot, note, toggle, n, at, busy, html, state }: the frame is made once and kept, so a repaint never reloads it
  const CANV_KEEP = 6;
  // the number of the board's canvas a link stands for: its own number, else the one in a link to a page of this site
  function canvasNumber(c) { return Number.isSafeInteger(c.number) && c.number > 0 ? c.number : mockupOf(c.url, location.origin); }
  function canvasState(e, state) {
    e.state = state;
    e.box.dataset.state = state;
    setHidden(e.view, state === "none");
    setHidden(e.note, state !== "none");
    setHidden(e.toggle, state !== "ready");
  }
  function toggleLabel(e) {
    const key = e.box.dataset.open === "1" ? "v3.item.canvas.collapse" : "v3.item.canvas.expand";
    e.toggle.textContent = I.t(key);
    e.toggle.setAttribute("data-i18n", key);
    e.toggle.setAttribute("aria-expanded", e.box.dataset.open === "1" ? "true" : "false");
    if (e.frame) e.frame.tabIndex = e.box.dataset.open === "1" ? 0 : -1;
  }
  function makeCanvas(n) {
    const view = el("div", { class: "v3-item-canvas-view" });   // the frame is put in once the board has answered, so a canvas that cannot be read leaves no frame in the sheet
    const toggle = el("button", { type: "button", class: "v3-item-canvas-toggle", "aria-expanded": "false", hidden: "" });
    const note = el("p", { class: "v3-item-canvas-note", text: "v3.item.canvas.none", hidden: "" });
    const slot = el("div", { class: "v3-item-canvas-link" });
    const box = el("div", { class: "v3-item-canvas", "data-state": "loading", "data-open": "0" }, view, el("div", { class: "v3-item-canvas-bar" }, toggle), note, slot);
    const e = { box, view, frame: null, slot, note, toggle, n, at: 0, busy: false, html: "", state: "loading" };
    toggle.addEventListener("click", () => { box.dataset.open = box.dataset.open === "1" ? "0" : "1"; toggleLabel(e); });
    toggleLabel(e);
    return e;
  }
  function makeFrame() {
    return el("iframe", { class: "v3-item-canvas-frame", title: I.t("v3.item.canvas.frame"), "data-i18n-title": "v3.item.canvas.frame", sandbox: "allow-scripts", referrerpolicy: "no-referrer", tabindex: "-1" });
  }
  async function loadCanvas(s, e) {
    e.busy = true; e.at = Date.now();
    try {
      const r = await apiFetch("api/v3/canvas/" + e.n + (s.ref ? "?ref=" + encodeURIComponent(s.ref) + (s.home ? "&home=1" : "") : ""), { cache: "no-store" }, { tries: 1 });
      if (!r.ok) throw new Error("HTTP " + r.status);
      const d = await r.json();
      if (!d || typeof d.html !== "string" || !d.html) throw new Error("no canvas");
      if (!e.frame) { e.frame = makeFrame(); e.view.append(e.frame); toggleLabel(e); }
      if (d.html !== e.html) {   // the same page again is left as it is: setting srcdoc would reload it
        if (typeof d.csp === "string" && d.csp) e.frame.setAttribute("csp", d.csp);
        e.frame.srcdoc = d.html;
        e.html = d.html;
      }
      canvasState(e, "ready");
    } catch {
      if (!e.html) canvasState(e, "none");   // a copy already shown stays when only the refresh failed
    } finally { e.busy = false; }
  }
  // the inline view of canvas `n` of the open item, its `link` (the full-size card) under it; reads the canvas when none was read in the last 15 s
  function inlineCanvas(s, n, link) {
    const id = s.ck + "/" + n;
    let e = canv.get(id);
    if (!e) {
      e = makeCanvas(n);
      canv.set(id, e);
      while (canv.size > CANV_KEEP) canv.delete(canv.keys().next().value);
    }
    e.slot.replaceChildren(link);
    if (!e.busy && Date.now() - e.at >= FRESH) loadCanvas(s, e);
    return e.box;
  }
  function paintFacts(item) {
    const d = typeof chatView !== "undefined" && chatView.data ? chatView.data : {};
    const who = moverWord(item.mover, d.session && window.SalaHost ? SalaHost.bare(d.session) : d.session, d.name);
    const at = updatedMs(item.updated);
    whoNode.textContent = who;
    sinceNode.textContent = at && typeof relTime === "function" ? relTime(at, Date.now()) : "";
    setHidden(whoNode, !who);
    setHidden(sinceNode, !sinceNode.textContent);
    setHidden(facts, !who && !sinceNode.textContent);
  }
  function paint(item) {
    const s = shape(item);
    if (has(item.title)) titleNode.textContent = item.title;
    paintFacts(item);
    for (const k of ["description", "step"]) {
      setHidden(parts[k + "Sec"], !s[k]);
      if (s[k]) fill(parts[k], item[k]);
    }
    setHidden(parts.canvasSec, !s.canvases.length);
    let inlined = false;
    parts.canvas.replaceChildren(...s.canvases.map((c) => {
      const link = card(c, item.board);
      if (!link) return null;
      const n = !inlined && cur ? canvasNumber(c) : 0;   // the first canvas with a number is drawn inline; the others are links
      if (!n) return link;
      inlined = true;
      return inlineCanvas(cur, n, link);
    }).filter(Boolean));
    fill(parts.askText, has(item.ask) ? item.ask.trim() : "");
    setHidden(parts.askText, !s.ask);
    const labels = Array.isArray(item.options) ? item.options.filter((x) => typeof x === "string" && x.trim()) : [];
    parts.opts.replaceChildren(...labels.map((x) => el("li", { raw: x.trim() })));
    setHidden(parts.opts, !labels.length);
    showAsk();
    if (cur) mark("v3-item:content", { key: cur.key });
  }
  // the ask part is drawn while it has words or a frame with something to pick
  function showAsk() {
    const words = !parts.askText.hidden || !parts.opts.hidden, frame = !!(cur && cur.frame && !cur.plain);
    setHidden(parts.askSec, !words && !frame);
    setHidden(parts.slot, !(cur && cur.frame) || cur.plain);
  }
  function say(key) {
    setHidden(note, !key);
    setHidden(retry, key !== "v3.item.failed");
    if (key) { noteText.textContent = I.t(key); noteText.setAttribute("data-i18n", key); } else { noteText.textContent = ""; noteText.removeAttribute("data-i18n"); }
  }

  async function load(force) {
    const s = cur;
    if (!s || !s.key) return;
    const hit = cache.get(s.ck);
    if (hit) paint(hit.item);
    if (hit && !force && Date.now() - hit.at < FRESH) { say(""); return; }
    say(hit ? "" : "v3.item.loading");
    s.ctl && s.ctl.abort();
    const ctl = (s.ctl = typeof AbortController === "function" ? new AbortController() : null);
    try {
      const r = await apiFetch("api/v3/item/" + s.key + (s.ref ? "?ref=" + encodeURIComponent(s.ref) + (s.home ? "&home=1" : "") : ""), { cache: "no-store", signal: ctl ? ctl.signal : undefined }, { tries: 1 });
      if (!r.ok) { if (r.status === 404 && s.ref && cur === s) { say("v3.item.missing"); return; } throw new Error("HTTP " + r.status); }
      const item = await r.json();
      if (!item || typeof item !== "object") throw new Error("no item");
      if (cur !== s) return;
      cache.set(s.ck, { item, at: Date.now(), url: s.url });
      say("");
      paint(item);
    } catch (e) {
      if (cur !== s || (e && e.name === "AbortError")) return;
      say("v3.item.failed");
    }
  }

  // what the sheet covers, made inert while it is open: all of the page but the rail (#sidebar) and the tab bar (#v3-tabs), which stay in reach
  let covered = [];
  const behind = () => [...$("#app").children].flatMap((n) => (n.id === "main" ? [...n.children].filter((c) => c.id !== "v3-tabs") : n.id === "sidebar" ? [] : [n]));

  function openSheet(d) {
    const key = String(d.key || "");
    const ref = typeof d.ref === "string" && REF.test(d.ref) ? d.ref : "";   // an item of another board is read, cached and answered by its reference, never by its number alone
    const home = !!ref && d.home === true;   // an id the page's own board lists (`s9`): read on this board by that exact id
    const ck = (home ? "~" : "") + (ref || key);
    const url = typeof d.url === "string" && /^https?:\/\//.test(d.url) ? d.url : (cache.get(ck) || {}).url || "";
    cur = { key, ref, home, ck, url, opener: document.activeElement, ctl: null, frame: null, plain: false };
    mark("v3-item:open", { key });
    idNode.textContent = d.id || ref || (key ? "#" + key : "");
    setHidden(idNode, !idNode.textContent);
    titleNode.textContent = d.title || "";
    for (const k of SECTIONS) setHidden(parts[k + "Sec"], true);
    parts.askText.textContent = "";
    setHidden(facts, true);
    say("");
    setHidden(board, !url);
    if (url) board.setAttribute("href", window.SalaV3Rail && SalaV3Rail.rel ? SalaV3Rail.rel(url) : url); else board.removeAttribute("href");
    sheet.hidden = false;
    covered = behind().filter((n) => !n.inert);
    for (const n of covered) n.inert = true;
    scroller.scrollTop = 0;
    // the board's frame for this item, when the page knows it as one on the first list
    const a = window.SalaAnswerFrame && typeof SalaAnswerFrame.attach === "function" ? SalaAnswerFrame.attach(ck, parts.slot, (plain) => { if (cur) { cur.plain = plain; showAsk(); } }) : null;
    if (a) { cur.frame = a; showAsk(); }
    back.focus({ preventScroll: true });
    load(false);
  }
  function closeSheet() {
    const s = cur;
    if (!s) return;
    cur = null;
    if (s.ctl) s.ctl.abort();
    if (s.frame) s.frame.detach();
    parts.slot.replaceChildren();
    sheet.hidden = true;
    for (const n of covered) n.inert = false;
    if (s.opener && s.opener.isConnected && typeof s.opener.focus === "function") s.opener.focus({ preventScroll: true });
  }

  document.addEventListener("v3:open-item", (e) => {
    const d = e.detail;
    if (cur || !d || !/^[1-9][0-9]{0,8}$/.test(String(d.key || ""))) return;
    openSheet(d);
    push(d.key, d.ref, d.home);
  });
  back.addEventListener("click", () => { closeSheet(); pop(); });
  retry.addEventListener("click", () => load(true));
  // the focus stays in the sheet: Tab from its last control goes to the first and Shift+Tab the other way
  sheet.addEventListener("keydown", (e) => {
    if (e.key !== "Tab" || e.isComposing) return;
    const list = [...sheet.querySelectorAll("button, a[href], iframe")].filter((n) => n.getClientRects().length && getComputedStyle(n).visibility !== "hidden");
    if (!list.length) return;
    const first = list[0], last = list[list.length - 1], at = document.activeElement;
    if (e.shiftKey && (at === first || !sheet.contains(at))) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && (at === last || !sheet.contains(at))) { e.preventDefault(); first.focus(); }
  });

  // app.js defineLayer("item", SalaV3Item.layer(pushLayer, popLayer)): the page's history stack opens, closes and re-opens the sheet. The record is { item: <key>, ref?: <reference of another board's item> }
  window.SalaV3Item = {
    layer(pushRec, popKind) {
      push = (key, ref, home) => pushRec({ item: key, ...(ref ? { ref } : {}), ...(ref && home ? { home: true } : {}) });
      pop = () => popKind("item");
      return {
        isOpen: () => !!cur,
        show: (rec) => { const key = rec && typeof rec === "object" ? String(rec.item || "") : ""; if (!cur && /^[1-9][0-9]{0,8}$/.test(key)) openSheet({ key, id: "", url: "", title: "", ref: rec.ref, home: rec.home === true }); },
        hide: () => closeSheet(),
        close: () => { closeSheet(); pop(); },
      };
    },
  };
})();
