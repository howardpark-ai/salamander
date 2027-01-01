"use strict";
/* sala-web frontend: session sidebar, chat transcript over SSE, terminal iframe, composer, and the sessions overview
   (the Agents, Machines and Usage pages) in the same main area. No build step. laneLabel and modelLabel come from shared.js, overview from
   sessions.js. */

/* ---------- timing (temporary, Wed Oct 14th 2026; web/docs/spec/composer.md "Timing"; remove with static/timing-debug.js) ----------
   perfMark puts a performance.mark() at each step of a page load (this file starting, the session list requested,
   rendered and painted, a session restored, the stream opened, its reset received, the history rendered and painted,
   a reload and its cause, the service worker's lifecycle). Always on: a mark costs microseconds, stays in the page
   and nothing reads it unless the flag is on. With ?debug=timing opened once in the browser (kept in localStorage, so
   the installed app keeps it; ?debug=off clears it) static/timing-debug.js is loaded, which posts the marks, the
   browser's own navigation and resource timings and its long tasks to api/debug/timing, where the maintainer reads
   them over the unix socket. First in this file, so the recorder still loads when something further down throws;
   errors thrown before it is up are kept for it. Why: a phone showed an empty session list for minutes after
   the update banner's Reload, then a history that took a minute or two, while the server answered in milliseconds. */
const perfMark = (name, detail) => { try { performance.mark(name, detail ? { detail } : undefined); } catch { /* no User Timing */ } };
perfMark("app.js start");
// a view's own "shown" step, after the frame that drew it; the first of each name only (a poll draws the view again)
const perfShown = (name) => requestAnimationFrame(() => requestAnimationFrame(() => { if (!performance.getEntriesByName(name).length) perfMark(name); }));
(function timingLoader() {
  const KEY = "sala.debug.timing";
  const want = new URLSearchParams(location.search).get("debug");
  let on = false;
  try {
    if (want === "timing") localStorage.setItem(KEY, "1");
    else if (want === "off") localStorage.removeItem(KEY);
    on = localStorage.getItem(KEY) === "1";
  } catch { /* storage unavailable: stays off */ }
  if (!on) return;
  window.__salaTimingErrors = [];
  const keep = (msg, extra) => { if (window.__salaTimingErrors.length < 50) window.__salaTimingErrors.push({ t: Math.round(performance.now()), msg: String(msg).slice(0, 200), ...extra }); };
  window.addEventListener("error", (e) => keep(e.message || e, { src: String(e.filename || "").slice(-60), line: e.lineno }));
  window.addEventListener("unhandledrejection", (e) => keep((e.reason && e.reason.message) || e.reason, {}));
  const s = document.createElement("script");
  s.src = "static/timing-debug.js?v=" + encodeURIComponent((document.querySelector('meta[name="sala-web-version"]') || {}).content || "");
  s.onload = () => { if (window.salaTiming) window.salaTiming.start({ api: "api/debug/timing" }); };
  document.head.append(s);
})();
/* ---------- end timing loader ---------- */

/* ---------- the open record (web/docs/spec/composer.md "Timing") ----------
   Always on, for the owner: one record a page load in the timing log, so a slow open can be read after the fact. Numbers, fixed step
   names, the build, the page's route name, phone or desktop and whether the browser is a headless one: no address, query, session or item name, or page text. Sent once: when the
   history has painted (the Overview's list, the Jobs table on their own pages), when the page is hidden or left, or after 60 s. */
// the view the launch opened (init's `opening`), for the record below: only its route's name leaves the page
let openedView = "";
(function openRecord() {
  if (document.documentElement.dataset.owner === "0") return;
  try { if (localStorage.getItem("sala.debug.timing") === "1") return; } catch { /* no storage: recorded */ }   // the recorder above has it all
  const STEPS = ["app.js start", "init", "sessions:request", "sessions:response", "sessions:rendered", "sessions:painted", "stream:open",
    "stream:opened", "stream:reset", "history:rendered", "history:painted", "overview:rows", "overview:painted", "usage:painted", "jobs:rows", "jobs:painted"];
  const load = Math.random().toString(36).slice(2, 8);
  const controlled = !!(navigator.serviceWorker && navigator.serviceWorker.controller);
  const ms = (x) => Math.round(x || 0);
  const landed = window.SalaAddress ? SalaAddress.here() : "";
  const device = window.matchMedia("(max-width: 760px)").matches ? "phone" : "desktop";
  const headless = !!navigator.webdriver || /HeadlessChrome/.test(navigator.userAgent);   // a check's or a lab's browser, not a person's
  // a view's route by a fixed list of names: nothing of its query, id or title can come through
  const ROUTES = { s: "session", sessions: "agents", chat: "chat", board: "board", side: "side", search: "search", lane: "lane", jobs: "jobs", job: "job", machines: "machines", usage: "usage", new: "new", harness: "harness" };
  const route = (view) => (view === "" ? "home" : ROUTES[(/^#([a-z]+)/.exec(view) || [])[1]] || "other");
  let long = 0, longMs = 0, sent = false;
  try {
    new PerformanceObserver((l) => { for (const e of l.getEntries()) { long++; longMs += e.duration; } }).observe({ type: "longtask", buffered: true });
  } catch { /* no long task timing */ }
  function send(why) {
    if (sent) return;
    sent = true;
    clearTimeout(late);
    try {
      const at = {}, counts = {};
      for (const m of performance.getEntriesByType("mark")) {
        if (!STEPS.includes(m.name) || m.name in at) continue;
        at[m.name] = ms(m.startTime);
        for (const k of ["count", "bytes", "ms"]) if (m.detail && Number.isFinite(m.detail[k])) counts[m.name + " " + k] = m.detail[k];
      }
      const n = performance.getEntriesByType("navigation")[0];
      const res = { count: 0, fetched: 0, bytes: 0, slowest: 0 };
      for (const e of performance.getEntriesByType("resource")) {
        res.count++;
        if (e.transferSize) { res.fetched++; res.bytes += e.transferSize; }
        res.slowest = Math.max(res.slowest, ms(e.duration));
      }
      const body = JSON.stringify([{ name: "open", load, why, page: route(openedView || landed), device, headless, t: ms(performance.now()), version: (document.querySelector('meta[name="sala-web-version"]') || {}).content || "",
        type: n ? n.type : "", controlled, nav: n ? { responseStart: ms(n.responseStart), responseEnd: ms(n.responseEnd), dcl: ms(n.domContentLoadedEventStart), load: ms(n.loadEventEnd) } : null,
        at, counts, res, longtasks: { count: long, ms: ms(longMs) } }]);
      fetch("api/debug/timing", { method: "POST", headers: { "Content-Type": "application/json" }, body, keepalive: true, cache: "no-store" }).catch(() => {});
    } catch { /* best effort */ }
  }
  const late = setTimeout(() => send("late"), 60000);
  try {   // told of the mark, not polling for it
    new PerformanceObserver((l) => {
      const page = route(openedView || landed), own = (page === "agents" ? "overview" : page) + ":painted";   // a session's or the chat's is its history; the sessions table's marks keep the name "overview"
      if (l.getEntries().some((e) => e.name === "history:painted" || e.name === own)) send("painted");
    }).observe({ type: "mark", buffered: true });
  } catch { /* no mark observer: sent when hidden, left or late */ }
  document.addEventListener("visibilitychange", () => { if (document.hidden) send("hidden"); });
  window.addEventListener("pagehide", () => send("left"));
})();

const $ = (sel, root = document) => root.querySelector(sel);
const state = {
  byName: new Map(),
  listRead: false,      // a read of the sessions, the list's or the chat view's rows, has answered once (failed included)
  listAt: 0,            // when the whole list last answered (failed included); 0: never
  listHeld: false,      // the whole list was read and no read of rows alone since: a live stream keeps it current
  selected: null,       // session name (kept in the address, /s/<name>)
  chatOpen: false,      // the open session was opened as the chat view (at #chat: chatViewShown); false for a plain session view
  current: null,        // the selected session object (pid etc.)
  es: null,             // EventSource
  defaultScope: "",     // the scope a new project starts in (api/config)
  scopes: [],           // this box's scopes (api/config) and other, each with its project groups; Unregistered last
  prefs: { scopeOrder: [], groupOrder: [], sessionOrder: [], collapsed: [], laneOrder: [], machineOrder: [], agentsGroup: "", agentsFolded: [], showAll: false, showSleeping: false, unreadOnly: false, showTools: false, shellHeight: 300, lang: SalaI18n.lang },  // server-side (api/prefs): follows the owner
  prefsNote: "",
  tab: "chat",
  terminalUrl: ((u) => u.pathname + u.search)(new URL("tty/?arg=", document.baseURI)),   // "/tty/?arg=" at the root, under a path prefix the prefix first (the page's <base>); api/config's terminalUrl replaces it
  shellSession: "sala-shell",   // the Shell drawer's tmux session, from api/config (sala's SALA_SHELL_SESSION)
  host: "",             // this machine's short name, from api/config
  shellHost: "",        // the linked machine whose shell the drawer opens (api/config, SALA_SHELL_HOST); "" = this machine's
  noLocalShell: false,  // this server has no shell of its own (api/config): the drawer says so unless a linked machine's is set
  vmTerminalHosts: [],  // the linked machines whose sessions get the full terminal (api/config, SALA_VM_TERMINAL_HOSTS)
  termLoadedFor: null,
  sending: false,
  pending: [],          // sent from this page, not yet seen in the transcript: {id, session, text, images, status, ...}
};

/* ---------- fetch with brief retries (a restart of the server, a Cloudflare origin error) ---------- */
// Only for requests that are safe to repeat (GETs, the prefs PUT, an upload under a new random name); a send to this
// machine is never repeated on its own: its pending bubble offers Retry. A request for another machine is kept and
// repeated by address.js alone, so it gets one try here.
const RETRY_STATUS = new Set([502, 503, 504, 520, 521, 522, 523, 524, 530]);
const sleep = (ms) => new Promise((res) => setTimeout(res, ms));
async function apiFetch(url, opts = {}, { tries = 5 } = {}) {
  let delay = 400;
  if (!opts.poll && window.SalaHost?.far?.(url)) tries = 1;
  for (let i = 1; ; i++) {
    try {
      const r = await fetch(url, opts);
      if (!RETRY_STATUS.has(r.status) || i >= tries) return r;
      perfMark("fetch:retry", { url: String(url).slice(0, 40), status: r.status, try: i });
    } catch (e) {
      perfMark("fetch:error", { url: String(url).slice(0, 40), msg: String(e && e.message || e).slice(0, 80), try: i });
      if (i >= tries) throw e;
    }
    await sleep(delay);
    delay = Math.min(delay * 2, 3000);
  }
}

/* ---------- the scripts that come after the first drawing ---------- */
// The Overview and Jobs pages are drawn without the composer's editor, the markdown libraries and (on an English page) the Korean words: their <script>
// tags are served as type="text/late" (app.py _page) and run here, in the page's order, once the view is drawn. Every other page has run them above by
// now, and nothing here waits. then(fn) runs fn when they are in.
const SalaLate = (() => {
  const tags = [...document.querySelectorAll('script[type="text/late"]')], waiting = [];
  const out = new Set(tags.map((tag) => tag.dataset.src));   // the files not in yet
  let asked = false;
  function load() {
    if (asked) return;
    asked = true;
    for (const tag of tags) {
      const script = document.createElement("script");
      script.src = tag.dataset.src;
      script.async = false;   // in the order they are added
      document.head.append(script);
    }
  }
  if (out.size) {
    // heard at the document, not on the element: a file that failed is asked again by index.html's recovery, as a copy of its element
    document.addEventListener("load", (e) => {
      if (out.delete(e.target.getAttribute?.("src")?.replace(/&r=\d+$/, "")) && !out.size) for (const fn of waiting.splice(0)) fn();
    }, true);
    setTimeout(load, 6000);   // a view whose data never comes
    for (const ev of ["pointerdown", "keydown"]) addEventListener(ev, load, { capture: true, once: true });
  }
  return {
    waiting: () => out.size > 0,
    drawn: () => { if (out.size && !asked) requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(load))); },   // the view's drawing is painted, and its painted mark set (perfShown), first
    then: (fn) => { if (out.size) waiting.push(fn); else fn(); },
    // gone on to a view that needs them: they are asked for now; if they don't come, the address is loaded as its own page
    need: (fn) => {
      load();
      const stuck = setTimeout(() => reloadPage("late"), 8000);
      waiting.push(() => { clearTimeout(stuck); fn(); });
    },
  };
})();
window.SalaLate = SalaLate;

/* ---------- markdown ---------- */
SalaLate.then(() => {
  if (window.marked) noSingleTildeStrike(marked);  // only ~~x~~ strikes; a lone ~ is text (shared.js)
  // ** closes and opens next to Korean, Chinese and Japanese letters even against punctuation (**"x"** with a letter right after), which plain CommonMark
  // leaves as asterisks: the CJK-friendly emphasis amendment (vendor/marked-cjk-friendly.js). Its emStrong alone: its del would replace the rule above.
  if (window.marked && window.markedCjkFriendly) marked.use({ tokenizer: { emStrong: markedCjkFriendly().tokenizer.emStrong } });
});
// every link in a message opens in a new tab, whatever its address (a page of this site included): the page itself is never left, so the browser's
// "Leave site?" prompt cannot fire and the session is not lost. One exception: in the installed app a new tab is a new app window whose Back closes
// the whole app, so a link to a page of this site opens in the same window there. Read at render time; {} means no target and no rel.
function linkTarget(href) {
  let own = false;   // no address at all (null) is not this site's own
  try { if (href == null) throw new Error("no address"); own = new URL(href, location.href).origin === location.origin; } catch { /* malformed: a new tab */ }
  if (own && window.matchMedia("(display-mode: standalone)").matches) return {};
  return { target: "_blank", rel: "noopener noreferrer" };
}
SalaLate.then(() => {
  if (!window.DOMPurify) return;
  DOMPurify.addHook("uponSanitizeElement", (node, data) => {
    if (node.nodeType !== 1) return;
    // what is not on screen stays off it: a popover is only hidden, a dialog that is not open goes with its words
    if (node.hasAttribute("popover")) node.setAttribute("hidden", "");
    if (data.tagName === "dialog" && !node.hasAttribute("open")) node.replaceChildren();
  });
  DOMPurify.addHook("afterSanitizeAttributes", (node) => {
    // every link opens in a new tab, a drawing's and an image map's too; a formula's element is no link
    if (node.namespaceURI === "http://www.w3.org/1998/Math/MathML") { node.removeAttribute("href"); node.removeAttribute("xlink:href"); }
    else if (node.localName === "a" || node.localName === "area") {
      const t = linkTarget(node.getAttribute("href") ?? node.getAttribute("xlink:href"));
      for (const k of ["target", "rel"]) { if (t[k]) node.setAttribute(k, t[k]); else node.removeAttribute(k); }
    }
  });
});
// marked's HTML as the nodes a reply may show (the rules are MD_PURIFY, mdAttr and mdStyle in shared.js); the sanitized
// nodes themselves, not their HTML to parse a second time (the same tree; measured as a slice of a long history's render,
// Wed Oct 14th 2026)
let mdReplies = 0;   // each one's names get a prefix of their own
// Another machine's words load nothing by themselves: only the attributes listed here stay (`style`, `src`, `srcset` and the
// rest go, however they are spelled). A picture's path is kept aside for localImages, which draws it from this app's image
// route at the address that machine's server offered.
const FAR_ATTRS = new Set(("class id alt title align valign start reversed value type checked disabled colspan rowspan open dir lang " +
  "width height role name").split(" "));
const farElement = (e, tag) => {
  const src = tag === "img" ? e.getAttribute("src") || "" : "";
  for (const a of e.getAttributeNames()) if (!(FAR_ATTRS.has(a) || a.startsWith("aria-") || (a === "href" && tag === "a"))) e.removeAttribute(a);
  if (src) e.setAttribute("data-far-src", src);
};
function mdSanitize(html) {
  const nodes = DOMPurify.sanitize(html, MD_PURIFY);
  const prefix = `md${++mdReplies}-`;
  for (const e of nodes.querySelectorAll("*")) {
    const tag = e.localName.toLowerCase();
    if (tag === "input" && !mdTaskBox(e.getAttribute("type"), e.hasAttribute("disabled"))) { e.remove(); continue; }
    for (const name of e.getAttributeNames()) {
      const was = e.getAttribute(name), kept = mdAttr(tag, name.toLowerCase(), was, prefix);
      if (kept === null) e.removeAttribute(name);
      else if (kept !== was) e.setAttribute(name, kept);
    }
    if (e.hasAttribute("style")) { if (e.style) mdStyle(e.style); else e.removeAttribute("style"); }   // none to edit: none to keep
    if (window.SalaHost?.now) farElement(e, tag);
  }
  return nodes;
}
// A reply's box is a formatting context of its own (style.css .md), so a margin inside it no longer merges with the space
// around the box. Each element down the box's top and bottom edge that has such a margin gives it up (.md-start, .md-end)
// and the box takes the largest of them (--md-start, --md-end), so the space around a reply is what it was. The box's own
// children have none there already (.md > :first-child, :last-child). [top, bottom] by class or tag, as style.css and the
// browser set them.
const MD_EDGE_MARGINS = Object.freeze({
  codebox: ["0px", ".7em"], "md-local": ["8px", "8px"], p: ["0px", ".7em"], table: [".5em", ".5em"], blockquote: [".5em", ".5em"],
  hr: [".5em", ".5em"], ul: ["1em", "1em"], ol: ["1em", "1em"], menu: ["1em", "1em"], dl: ["1em", "1em"], figure: ["1em", "1em"],
  h1: ["1.34em", "1.34em"], h2: ["1.245em", "1.245em"], h3: ["1.17em", "1.17em"], h4: ["1.33em", "1.33em"], h5: ["1.386em", "1.386em"],
  h6: ["1.561em", "1.561em"],
});
const MD_LISTS = "ul, ol, menu";   // a list inside a list has no margin of its own
const MD_CLOSED = "table, pre, details, fieldset, svg, math, video";   // what is inside these stays inside
function mdEdges(box) {
  for (const [side, first, next, at] of [["start", "firstChild", "nextSibling", 0], ["end", "lastChild", "previousSibling", 1]]) {
    for (const e of box.querySelectorAll(`.md-${side}`)) e.classList.remove(`md-${side}`);
    const margins = new Set();
    for (let parent = box, deeper = false, listed = false; parent; deeper = true) {
      let n = parent[first];
      while (n && (n.nodeType === 8 || (n.nodeType === 3 && !n.data.trim()))) n = n[next];
      if (!n || n.nodeType !== 1) break;
      const list = n.matches(MD_LISTS);
      const key = ["codebox", "md-local"].find((c) => n.classList.contains(c)) || n.localName;
      // a code block keeps its margin as the box's own child too (.md .codebox is above .md > :last-child)
      if ((deeper || key === "codebox") && Object.hasOwn(MD_EDGE_MARGINS, key) && !(list && listed)) {
        n.classList.add(`md-${side}`);
        margins.add(MD_EDGE_MARGINS[key][at]);
      }
      listed = listed || list;
      parent = n.matches(MD_CLOSED) ? null : n;
    }
    if (margins.size) box.style.setProperty(`--md-${side}`, `max(${[...margins].join(", ")})`);
    else box.style.removeProperty(`--md-${side}`);
  }
}
// A list number of four digits or more ("2026. " opens a list in markdown) hangs further left than a list's indent, past the
// box's edge, where the box would cut it: such a list is indented further (style.css ol.md-hang), .7em for each digit past three.
function mdHang(box) {
  for (const list of box.querySelectorAll("ol")) {
    if (list.parentElement.closest(MD_LISTS)) continue;   // a list inside a list has the outer one's indent too
    const most = Math.max(list.start + list.childElementCount - 1, ...[...list.children].map((li) => li.value || 0));
    const over = String(most).length - 3;
    list.classList.toggle("md-hang", most > 0 && over > 0);
    if (most > 0 && over > 0) list.style.setProperty("--md-hang", `${over * 7 / 10}em`);
  }
}
// What a reply draws wider than its box comes down to it or wraps, since a reply's box never scrolls sideways (style.css
// .md, which stops at the box's width what the reply gives a width in its style): inline style that would hold it wide is
// edited (shared.js mdFitStyle), and a drawing or a video with a width attribute stops at the box's width too, keeping its
// shape when both sizes are in pixels. One of 200 or less, narrower than any reply's box, is left as it is (an icon in a
// flex row would otherwise shrink or stretch with the row). Tables and code blocks keep their own ways.
function mdFit(box) {
  for (const e of box.querySelectorAll("[style], svg[width], video[width]")) {
    if (e.closest("table, pre") || e.parentElement.closest("svg, math")) continue;
    if (e.hasAttribute("style")) mdFitStyle(e.style);
    if (!e.matches("svg[width], video[width]")) continue;
    const [w, h] = ["width", "height"].map((a) => (e.getAttribute(a) || "").trim().replace(/px$/i, ""));
    if (w.endsWith("%") || Number(w) <= 200 || /absolute|fixed/i.test(e.style.position)) continue;
    e.style.maxWidth ||= "100%";
    if (!(Number(w) > 0 && Number(h) > 0) || e.style.width || e.style.height) continue;
    if (e.localName === "svg" && !e.hasAttribute("viewBox")) e.setAttribute("viewBox", `0 0 ${w} ${h}`);   // so it shrinks whole
    e.style.aspectRatio = `${w} / ${h}`;
    e.style.height = "auto";
  }
}
// A formula cannot wrap: one wider than the room left in its box is drawn smaller. One that would show whole up to the
// window's edge is drawn as small as that takes; a wider one at half size at the least, and the box cuts the rest.
function mdFitFormulas(box) {
  const edge = box.getBoundingClientRect().right;
  for (const m of box.querySelectorAll("math")) {
    if (!m.style || m.parentElement.closest("table, math, svg")) continue;
    m.style.removeProperty("zoom");   // its own size first
    const at = m.getBoundingClientRect();
    if (!at.width) continue;   // not on screen: a closed fold
    const parts = [at, ...[...m.children].map((c) => c.getBoundingClientRect()).filter((r) => r.width)];
    const wide = Math.max(...parts.map((r) => r.right)) - Math.min(...parts.map((r) => r.left)), room = edge - at.left;
    if (wide <= room + 1 || room <= 1) continue;
    m.style.zoom = Math.max(at.left + wide <= innerWidth ? 0 : 0.5, Math.floor((room - 1) / wide * 1000) / 1000);
  }
}
// Boxes with a formula are fitted once laid out, and again whenever their size changes (the window, a fold opening). A frame
// later: fitting changes the box's height, which the observer may not do inside its own call.
let mdFormulaBoxes = null;
function mdWatchFormulas(box) {
  if (!box.querySelector("math")) return;
  mdFormulaBoxes ||= new ResizeObserver((seen) => requestAnimationFrame(() => { for (const s of seen) mdFitFormulas(s.target); }));
  mdFormulaBoxes.observe(box);
}
// A markdown image in a reply that names a file on this machine (![caption](/home/…/mock.png) or ![caption](~/…)): the
// server hands each such image of a text block a URL (b.localImages: {src as written, url}); the image is drawn inline
// there, lazy, tap to open it full size, the caption under it. When the server refuses it or cannot find the file, a
// muted "image not shown: <reason>" takes its place (never a broken-image icon) and the caption stays. A local path the
// server offered no URL for (a reply's text that was cut, a narration line) gets the same line without a request.
// a browser reads "\\" as "/" and drops tabs and newlines, so a path holding one can name another host
const isLocalSrc = (s) => !/[\\\t\r\n]/.test(s) && ((s.startsWith("/") && !s.startsWith("//")) || s.startsWith("~/"));
// Why the server did not serve an image a reply names, by the "code" of its answer (sentimages.py WHY_CODES)
const IMG_WHY = {
  imgNotNamed: "app.img.noName", imgNotPath: "app.img.why.notPath", imgNotImage: "app.img.why.notImage",
  imgNotAbsolute: "app.img.why.notAbsolute", imgNotFound: "app.img.why.notFound", imgTooBig: "app.img.why.tooBig",
  imgNotRegular: "app.img.why.notRegular", imgUnreadable: "app.img.why.unreadable", imgHidden: "app.img.why.hidden",
  imgOutside: "app.img.why.outside",
};
function localImage(img, url) {
  const caption = (img.getAttribute("alt") || "").trim();
  const box = el("span", { class: "md-local" });
  const note = (why) => {
    box.replaceChildren(el("span", { class: "md-local-missing", text: tl("app.img.notShown", { why }) }));
    if (caption) box.append(el("span", { class: "md-local-cap", text: caption }));
  };
  if (!url) { note(tl("app.img.noName")); return box; }
  url = SalaHost.here(url);
  const pic = el("img", { class: "md-local-img", src: url, alt: caption || tl("app.img.alt"), loading: "lazy", decoding: "async" });
  box.append(el("a", { href: url, target: "_blank", rel: "noopener", title: tl("app.img.open") }, pic));
  if (caption) box.append(el("span", { class: "md-local-cap", text: caption }));
  pic.addEventListener("error", async () => {
    let code = "";
    try {
      const r = await fetch(url);
      if (!r.ok) code = (await r.json()).code;
    } catch { /* keep the generic reason */ }
    note(tl(Object.hasOwn(IMG_WHY, code) ? IMG_WHY[code] : "app.img.loadFail"));
  }, { once: true });
  return box;
}
const FAR_IMAGE = /^api\/md-image\/[0-9A-Fa-f-]+\/[0-9A-Fa-f-]+\/\d+\/\d+$/;   // the one form a reply's picture has
function localImages(d, offered) {
  const byPath = new Map((offered || []).map((o) => [o.src, o.url]));
  for (const img of d.querySelectorAll("img")) {
    const raw = img.getAttribute("src") || img.getAttribute("data-far-src") || "";
    let src = raw;
    try { src = decodeURI(raw); } catch { /* keep it as marked wrote it */ }  // marked writes the href percent-encoded
    if (!isLocalSrc(src)) continue;
    let url = byPath.get(src) || byPath.get(raw);
    if (SalaHost.now && !FAR_IMAGE.test(url || "")) url = undefined;
    const box = localImage(img, url);
    const host = img.closest("a");
    (host && host.parentNode ? host : img).replaceWith(box);
  }
}
// Inline code holding nothing but an http(s) address is a link to it; no other scheme matches. Inline code alone on its line
// (an address or any other value) becomes a <pre>, so md() boxes it with the copy button of a fenced block. Code in a
// sentence, a table cell, a heading, a link of its own or a board fragment keeps its place.
const MD_ADDRESS = /^https?:\/\/[^\s]+$/i;
const MD_LINE_BREAKS = "br, p, ul, ol, pre, div, table, blockquote";
const mdCodeValues = (box) => {
  const ends = (n, next) => {
    while (n && n.nodeType === 3 && !n.data.trim()) n = n[next];
    return !n || (n.nodeType === 1 && n.matches(MD_LINE_BREAKS));
  };
  // which codes are alone is read before any of them is moved
  const codes = [...box.querySelectorAll("code")].filter((c) => !c.closest("pre, a, [data-ss-fragment]") && !c.childElementCount && c.textContent.trim())
    .map((c) => ({ c, alone: c.parentElement.matches("p, li") && ends(c.previousSibling, "previousSibling") && ends(c.nextSibling, "nextSibling") }));
  for (const { c, alone } of codes) {
    const text = c.textContent;
    if (MD_ADDRESS.test(text)) c.replaceChildren(el("a", { href: text, ...linkTarget(text), text }));
    if (!alone) continue;
    const block = el("pre");
    c.replaceWith(block);
    block.append(c);
  }
};
function md(text, offered = null) {
  try {
    const html = marked.parse(mdPrep(text), { gfm: true, breaks: true });  // a single newline is a line break, as claude.ai renders it
    const d = el("div", { class: "md" });
    d.append(mdSanitize(html));
    localImages(d, offered);
    mdCodeValues(d);
    // a copy button in the top-right corner of each fenced code block (outside the <pre>, so it does not scroll away)
    for (const p of d.querySelectorAll("pre")) {
      const raw = (p.querySelector("code") || p).textContent.replace(/\n$/, "");  // marked adds one trailing newline
      const box = el("div", { class: "codebox" });
      p.replaceWith(box);
      box.append(p, copyButton(raw, "code-copy"));
    }
    mdEdges(d);
    mdHang(d);
    mdFit(d);
    mdWatchFormulas(d);
    return d;
  } catch {
    return el("div", { class: "md", style: "white-space:pre-wrap", text });
  }
}
// A reply's text: its markdown, and, when the text ends in a footer (splitFooter in shared.js: the "Write-up:", "Board …"
// and "Page …" notes a session leaves last), that footer as a block of its own after the body (.md.footer:
// smaller, dimmed, under a thin rule unless it starts the reply), each note rendered on its own so the notes keep
// their lines, and the closing paragraph a session puts after the footer (its ask), when there is one, as body text
// under it (.md.tail: full size, the text colour, a small gap and no rule). Without a footer the one md()
// node as before; `last` is false for a text block another text block follows, since a footer ends the reply. The
// copy button gets the text itself, so copying is unchanged.
function replyNodes(text, last, offered = null) {
  if (window.SalaAnswerFrame) text = SalaAnswerFrame.hideMarks(text);   // the card marker lines (chatanswer.js) are not shown; the stored text keeps them
  const { body, notes, tail } = last ? splitFooter(text) : { body: text, notes: [], tail: "" };
  if (!notes.length) return [md(text, offered)];
  const footer = el("div", { class: "md footer" + (body ? " ruled" : "") });
  for (const n of notes) footer.append(...md(n, offered).childNodes);
  mdEdges(footer);
  mdHang(footer);
  mdWatchFormulas(footer);
  footer.setAttribute("data-shut", "");
  markAdvanced();
  const out = body ? [md(body, offered), footer] : [footer];
  if (tail) { const t = md(tail, offered); t.classList.add("tail"); out.push(t); }
  return out;
}
// The footer is hidden in the default mode (data-shut: not drawn, no space, no toggle). With Advanced on (state.prefs.v3Advanced, switched in the menu) it shows
// as it always did; style.css keys that on the root's .adv-on, which markAdvanced keeps in step on each reply drawn and on the switch itself, so replies already
// in the chat follow it at once. Rendering only: the text, the copy button and the transcript keep every line.
function markAdvanced() { document.documentElement.classList.toggle("adv-on", !!state.prefs && state.prefs.v3Advanced === true); }
document.addEventListener("change", (e) => { if (e.target && e.target.id === "v3-advanced") markAdvanced(); });
// A footer link broken over two or more lines gets .wrapped, which turns its ::after tap area off (style.css: that box is
// one rectangle from the first line's left edge to the last line's right edge, partial or empty for a wrapped link, so a
// wrapped link keeps its own text box, already a line or more tall, as the target). Reads every link first, then writes,
// so the page lays out once. It runs on each message added to the chat and, since the lines depend on the column's width,
// again whenever the chat's width changes or a web font arrives (see the observers by #chat below).
function markWrappedLinks(...roots) {
  const links = roots.flatMap((root) => [...root.querySelectorAll(".md.footer a[href]")]);
  const wrapped = links.map((a) => a.getClientRects().length > 1);
  links.forEach((a, i) => a.classList.toggle("wrapped", wrapped[i]));
}
// Text shown as written (a prompt bubble, a message from another session, a tool result) with its links tappable:
// text nodes and <a> elements from linkTokens (shared.js), never innerHTML. A phone showed
// "[board#N](https://board.example.test/items/N)" as plain text in these.
const linkNodes = (text) => linkTokens(text).map((t) =>
  t.href ? el("a", { href: t.href, ...linkTarget(t.href), text: t.text }) : document.createTextNode(t.text));
const linkedPre = (text) => el("pre", {}, ...linkNodes(text));
// The owner's own message: its lists drawn as lists, the rest as typed (userlists.js); the sent bubble and the one from the transcript both come here
const userNodes = (text) => SalaUserLists.nodes(text, linkNodes);

/* ---------- prefs ---------- */
async function loadPrefs() {
  try {
    const r = await apiFetch("api/prefs", { cache: "no-store" });
    if (r.ok) Object.assign(state.prefs, await r.json());
  } catch { /* defaults */ }
  // the server holds the choice: another device may have changed it since this page was served. The chat's thread may be on screen already, drawn on the
  // defaults (SalaThreadLayer.early): in another language its messages are drawn again for the words no attribute rewrites
  SalaI18n.setLang(state.prefs.lang, () => window.SalaThreadLayer && SalaThreadLayer.reword());
  // that thread's footers follow the saved switch now
  markAdvanced();
  markWrappedLinks($("#chat"));
}
async function savePrefs(patch) {
  Object.assign(state.prefs, patch);
  try {
    const r = await apiFetch("api/prefs", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(patch) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok || !d.ok) throw new Error(d.error || r.statusText);
    state.prefsNote = "";
  } catch (e) {
    state.prefsNote = () => tl("app.prefs.saveFailed", { msg: e.message });
  }
  showSideNote();
}
/* A list in the prefs (an order, the folded headers) is saved from what the server holds when it is saved, never from this
   page's copy. The copy is what the page read at load: defaults when the file was missing or the read failed (a service
   restarted onto a new state folder), old when another device has saved since. Writing a list computed from it put the defaults
   (or the old order) over the stored one; a drag of one project's agents rewrote every project's. So: `compute(list)` gives the
   new list from a list (the page's copy first, so the page redraws at once), the server's current list is read, `compute` is
   applied to THAT, and only that key is sent. When the server's list cannot be read nothing is sent (and the setting says so). */
const listSaves = {}, listWrites = {};
function saveList(key, compute) {
  state.prefs[key] = compute(state.prefs[key] || []);
  const n = (listSaves[key] = (listSaves[key] || 0) + 1);
  // one read-and-write of a list at a time: two in flight can reach the server in either order, and the older one would stay
  const write = () => writeList(key, compute, n);
  return (listWrites[key] = Promise.resolve(listWrites[key]).then(write, write));
}
async function writeList(key, compute, n) {
  let cur;
  try {
    const r = await apiFetch("api/prefs", { cache: "no-store" });
    const d = await r.json();
    if (!r.ok || !Array.isArray(d[key])) throw new Error(r.statusText || "no such list");
    cur = d[key];
  } catch (e) {
    state.prefsNote = () => tl("app.prefs.readFailed", { msg: e && e.message || e });
    showSideNote();
    return false;
  }
  const next = compute(cur);
  const same = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
  if (n === listSaves[key] && !same(next, state.prefs[key])) {
    state.prefs[key] = next;
    if (key === "agentsFolded") overview.redraw();   // the Agents list's folded groups
    else if (key !== "laneOrder" && key !== "machineOrder") renderSidebar();
  }
  if (same(next, cur)) return true;   // the server has it already
  await savePrefs({ [key]: next });
  return true;
}

/* ---------- the chat session ----------
   One session is the owner's chat: the one sala's setting SALA_CHAT_SESSION names. Its page is sala's own view of a session, nothing else: the same
   header, thread, composer (CodeMirror box, attach button, image paste, Send), spacing and buttons. Three things are added to it, and a difference
   outside this list is a defect:
   - its entry, the first line of the sidebar's views (#side-chat, above New session): the session's display name from GET api/chat, a small "chat", a
     working dot while it works and a red count of the owner's moves that wait. A link to /s/<the session>, so a click is an ordinary go(). The session's
     own row in the list is hidden while the entry exists (visibleSessions), and its unread count stays out of the Unread total (the entry carries the
     count that matters). The Overview still lists it. The marks are read every CHAT_MARKS_MS while the page is visible, whether or not the session is open;
     while it is open they are also read when the stream says something changed (chatStripSoon) and on open;
   - its strip (#chat-strip-wait and #chat-strip, in #chat-pane before #chat and outside it: showTail replaces #chat's children): what waits on the owner,
     what the session has promised to report back, and the kept-back switch with its count. It is on screen while the open session has the `chat` flag (the
     server marks the session in api/sessions, sessions.py). The two lists are PINNED: #chat-strip-wait is sticky at the top of the pane, a bar of two tabs,
     the owner's moves ("<group> · 3"; the group's name is the one stackshot serves) and "On it" (api/chat `motion`: the rows the strip computes from the chat session's transcript), each tab with its own chevron inside it: one list open at a time, height-capped, and the bar drawn while either
     list has a row. The switch scrolls with the thread; it shows and hides the kept-back lines in the thread (below);
   - the assistant's messages sit to the left at a 68ch measure (style.css, body.chat-session).
   - the turns the owner did not start are kept back by the SERVER (chatkeep.py: the transcript reads and the stream of this one session carry one "kept" message
     in place of each such turn, and the turns he started whole, as for any session). A kept message is one quiet line in the thread (renderKept); the strip's
     switch shows or hides them all (body.chat-kept-on), with their count of today (api/chat keptLines). Nothing here decides who started a turn.
   Everything the strip shows is read from api/chat. /chat is the chat view's address: the server serves the page there (routes_pages.py), and the page reads "#chat" from it (address.js).
   On the page all of this (the entry's link, the strip, the label, the kept-back turns, the chat layer) is the CHAT VIEW, the address "#chat" (chat); the session's own address
   "#s=<name>" there is a PLAIN session view: no strip, no label, every turn (the page asks the transcript and the stream for `all=1`). (chatViewShown keeps a `v3` false branch, where the session's own address is the chat view; no page takes it, the node tests do.) */
const CHAT_MARKS_MS = 25000, CHAT_STRIP_MS = 350;
const chatView = { data: null, reading: false, again: false, soon: 0, seen: null, fresh: new Set(), ui: null, drawn: "", kept: false, waitOpen: false, confirming: new Set(), opening: new Map(), reqOpen: new Set(), matterOpen: new Set(), matterGroups: new Set() };   // data: the last answer of api/chat; drawn: the key of what the strip shows; kept: the switch (show the kept-back lines); waitOpen: the bar's list is opened (closed at every page load); matterOpen: the matters unfolded, and matterGroups the folded groups opened (chatDrawMatters); confirming: the ready rows whose tap is on its way; opening: the replies whose open the server took (uuid -> the time it did), shown as "Writing..." until the strip no longer lists them; reqOpen: the merged rows opened into their entries (chatReqKey)
const V3 = document.documentElement.getAttribute("data-ui") === "v3";
// a tap on another machine's session that meets a restart is kept and asked again (address.js): the status line says so meanwhile
const openingWords = () => tl("app.st.opening");
let keptTaps = 0;
SalaHost.chatFar = () => !!(chatView.data && SalaHost.hostOf(chatView.data.session));
SalaHost.opening = (on) => {
  keptTaps += on ? 1 : -1;
  if (on) setStatus(openingWords, "");
  else if (!keptTaps && statusFn === openingWords) clearStatus();
};
// the open session is shown as the chat view: its strip and panel, the label, the chat layer, the kept-back turns. On the page only at "#chat"; "#s=<the chat session>" there is a plain session (chatViewShown, shared.js)
const inChatView = (s) => chatViewShown(s, V3, !!s && s.name === state.selected && state.chatOpen);
// the query a transcript read or stream of a chat session in its plain view carries: every turn is asked for (the server keeps turns back for the chat view only); "" for every other read
const plainFlag = (s = state.byName.get(state.selected)) => (s && s.chat === true && !inChatView(s) ? "all=1" : "");
const withPlain = (url, s) => { const f = plainFlag(s); return f ? url + (url.includes("?") ? "&" : "?") + f : url; };
// the chat session's name for the address "#chat": the page's own copy (chatboot.js's script tag) is there before any list is read
function chatSessionName() {
  const tag = document.querySelector("script[data-chat-session]"), flagged = [...state.byName.values()].find((x) => x.chat === true);
  return (chatView.data && chatView.data.session) || (tag && tag.getAttribute("data-chat-session")) || (flagged && flagged.name) || null;
}
// What the chat view ("#chat") opens for the session a server calls `told`: the name this page's rows have it under.
// The server that drew the page, or the one that answers api/chat, may not know the chat runs on another machine and
// say "ada" where the row is "ada@vm-a": the row the server flags says so, else api/resolve's answer (askRef).
let chatElsewhere = null;   // {told, name}
const chatRowName = (told) => {
  const row = [...state.byName.values()].find((x) => x.chat === true && SalaHost.bare(x.name) === told);
  if (row) return row.name;
  return chatElsewhere && chatElsewhere.told === told ? chatElsewhere.name : told;
};
/* The address of a session's view (address.js `path`): outside Advanced a session's name is never an address. The chat session is the chat view, another
   session its permanent id (a name that is not in the list but looks like an id is one), and a session with no id has no address of its own (the root).
   With Advanced on the name stays, as it was. The server's side is routes_pages.py: /s/<name> there is a redirect to the same two.
   The chat view reads no list, so there a name may be unknown only because nothing asked: it stays as the name until route() has the list. */
const LIST_STALE_MS = 15000;   // a poll and a half: with no stream, a view that draws sessions keeps the list younger than this by its polls
// with a stream the list is read only when it changes, so its age says nothing: it is current while each change said since was read with the whole of it
const listFresh = () => Date.now() - state.listAt <= LIST_STALE_MS || (state.listHeld && !!window.SalaLive && SalaLive.serving());
const advancedOn = () => !!window.SalaV3Advanced && !SalaV3Advanced.daily();
SalaAddress.named((name) => {
  if (advancedOn()) return null;
  const s = state.byName.get(name) || [...state.byName.values()].find((x) => (x.aliases || []).includes(name));   // an old name of a listed session is that session
  if (V3 && (s ? s.chat === true : name === chatSessionName())) return "chat";
  if (s) return s.host ? null : s.agentId ? "s/" + encodeURIComponent(s.agentId) : "";   // another machine's: name@host, its id resolves nowhere here
  if (/^[0-9a-f-]{8,}$/.test(name)) return "s/" + name;
  return listFresh() ? "" : null;
});
const chatEntryOn = () => !!(chatView.data && chatView.data.configured);
// the chat session's entry as known: api/chat's answer, and until it has answered the display name the served page carries
const chatKnown = () => chatView.data || { configured: true, name: document.querySelector("script[data-chat-name]")?.getAttribute("data-chat-name") || "" };
const chatLabel = () => { const d = chatKnown(); return d.configured === true && typeof d.name === "string" ? d.name : ""; };
// the owner's count in the first list: his moves (stackshot's list)
const chatMoveCount = (d) => (d.waiting || []).length;
// the session row the entry stands for: hidden from the list while the entry exists
const isChatRow = (s) => !!s && s.chat === true && !!chatLabel();
const chatSelected = () => { const s = state.selected && state.byName.get(state.selected); return inChatView(s); };
// the chat's thread is on screen ahead of any selection (chatlayer.js early)
const chatAhead = () => state.selected === null && document.body.classList.contains("chat-early");
// the open session wears the chat's label (the header, the tab's title): the chat session, in its chat view
const isChatHere = (s) => isChatRow(s) && inChatView(s);
// what the header, the tab's title, the pill and the notices call session `name`: the chat session's label in its chat view, else its own name. The list may
// not be read yet, so the chat session is also known by the name the page was served with
const shownName = (name, s) => {
  const isChat = s ? s.chat === true : name === chatSessionName();
  const here = !V3 || (state.chatOpen && name === state.selected);
  name = SalaHost.bare(name);
  return sessionLabelFrom(chatKnown(), isChat && here, name);
};
const unreadSessions = () => liveSessions().filter((s) => !isChatRow(s));
// `sent`: a request already on its way (chatboot.js's), read in place of a new one
async function loadChatMarks(sent) {
  if (chatView.reading) { chatView.again = true; return; }
  chatView.reading = true;
  let ok = false;
  const done = window.SalaLive?.reading?.("chat");
  try {
    const r = sent ? await sent : await fetch("api/chat", { cache: "no-store", poll: true });
    if (r.ok) { chatMarks(await r.json()); ok = true; }
  } catch { /* the marks stay as they were; the next read asks again */ }
  chatView.reading = false;
  done?.();
  if (chatView.again) { chatView.again = false; loadChatMarks(); }
  return ok;
}
function pollChatMarks() { if (!document.hidden) loadChatMarks(); }
document.addEventListener("sala:rendered", () => chatStripSoon());   // a reply was reported as seen (chatrendered.js): its row may be gone
// the stream said something changed in the open session: its strip is read again, at most once in CHAT_STRIP_MS; not when the stream brings the
// chat's answer itself
function chatStripSoon() {
  if (chatView.soon || document.hidden || !chatSelected() || window.SalaLive?.carries?.("chat")) return;
  chatView.soon = setTimeout(() => { chatView.soon = 0; loadChatMarks(); }, CHAT_STRIP_MS);
}
// what api/chat said last: the entry and, while the chat session is open, the strip
function chatMarks(d) {
  if (!d || typeof d !== "object") return;
  const was = chatEntryOn(), had = !!chatLabel(), label = chatLabelKey(), wasHere = isChatHere(state.current);   // wasHere: the open session wore the label before this answer
  chatView.data = d;
  if (d.configured) {
    const ids = new Set((d.waiting || []).map((w) => w.id));
    if (chatView.seen === null) chatView.seen = ids;
    else for (const id of ids) if (!chatView.seen.has(id)) { chatView.seen.add(id); chatView.fresh.add(id); }   // a move that came since the last answer is "new"
  }
  if (was !== chatEntryOn() || had !== !!chatLabel()) renderSidebar(); else paintChatEntry();   // the session's own row comes or goes with the entry
  chatSync();
  // the label came, changed or went while the chat session is open (it wore it before this answer, or does now): its header and the tab title are drawn again
  // (updateHeader; no other session has a label). "Went" needs wasHere: once the entry is off, isChatRow is false and the old label would stay
  if (chatLabelKey() !== label && (wasHere || isChatHere(state.current))) updateHeader(state.current);
  // the open chat view holds the chat session's name from when it was opened; a rename (api/chat now names another session) rebinds it: its thread, stream, title and read marks are the new name's
  const said = chatFollowTo(d, state.selected, V3 && state.chatOpen && here() === "#chat");
  const to = said && chatRowName(said);   // said as "ada", it may be the open "ada@vm-a"
  // checkSoon: api/config again, a rename often comes with the display name (chatName) the thread's author label wears
  if (to && to !== state.selected) { const from = state.selected; selectSession(to, { force: true }); carryDraft(from, to); checkSoon(); }
}
// the chat session's label as api/chat last gave it ("" when none): it changes when the label comes, is renamed or goes
const chatLabelKey = () => (chatLabel() ? chatSessionName() + "\n" + chatLabel() : "");

// The group's name in the strip's words (the pinned line, its titles, the panel's label) and on the sidebar's entry (its tooltip, its chip) is the one stackshot serves with the list (api/chat `group`:
// {en, ko}), so a rename there reaches these words with no change here. sala's own copy ("chat.group") is the fallback only: no served group, a malformed one, or a Korean
// page whose served ko equals its en (stackshot has no Korean catalog, and an English word under a Korean page is worse). It is drawn with textContent, never as markup.
function chatGroupWord(v) {
  if (typeof v !== "string" || /[<>]/.test(v) || /\p{C}/u.test(v)) return null;
  const s = v.trim(), n = [...s].length;
  return n >= 1 && n <= 40 ? s : null;
}
function chatGroupName(group) {
  const en = group && typeof group === "object" ? chatGroupWord(group.en) : null, ko = group && typeof group === "object" ? chatGroupWord(group.ko) : null;
  if (en === null || ko === null) return tl("chat.group");
  if (SalaI18n.lang === "ko") return ko !== en ? ko : tl("chat.group");
  return en;
}
function paintChatEntry() {
  const a = $("#side-chat"), d = chatView.data, on = chatEntryOn();
  a.hidden = !on;
  if (!on) { a.classList.remove("selected"); a.removeAttribute("aria-current"); return; }
  a.setAttribute("href", V3 && window.SalaAddress ? SalaAddress.path("#chat") : viewHref("#s=" + encodeURIComponent(d.session), "s/" + encodeURIComponent(d.session)));   // the chat view's own address
  a.querySelector(".label").textContent = d.name;
  const group = chatGroupName(d.group);
  // the tooltip is painted here only: its text takes {group}, and the markup's applier has no served name to fill it with
  a.title = tl("ui.side.chatTip", { group });
  const waiting = chatMoveCount(d), busy = d.present === "live" && !!d.busy;
  const dot = a.querySelector(".dot"), chip = a.querySelector(".wchip");
  dot.hidden = !busy;
  dot.title = tl("chat.state.busy");
  chip.hidden = !waiting;
  chip.textContent = waiting > 99 ? "99+" : String(waiting);
  chip.title = tl("ui.side.chatWait", { n: waiting, group });
  chip.setAttribute("aria-label", chip.title);
  // the same unread count every other row wears (unreadOf: the open session shows none), right of the waiting chip
  const uchip = a.querySelector(".ucount"), me = state.byName.get(d.session), unread = me ? unreadOf(me) : 0;
  uchip.hidden = !unread;
  uchip.textContent = unread > UNREAD_SHOWN_MAX ? UNREAD_SHOWN_MAX + "+" : String(unread);
  uchip.title = unreadLabel(unread);
  uchip.setAttribute("aria-label", uchip.title);
  const here = state.selected === d.session && inChatView(me);
  a.classList.toggle("selected", here);
  if (here) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
}
// A phone has no hover, so a tap on one of the entry's two counts shows its tooltip as a bubble under it (and does not open the session; the rest of
// the row does). A mouse click on a count is the row's own. The bubble goes on the next tap anywhere, a scroll, or after CHIP_TIP_MS.
const CHIP_TIP_MS = 4000;
let chipTip = null, chipTipTimer = 0;
function chipTipHide() {
  clearTimeout(chipTipTimer);
  if (chipTip) { chipTip.remove(); chipTip = null; }
}
function chipTipShow(chip) {
  chipTipHide();
  const r = chip.getBoundingClientRect();
  chipTip = el("div", { class: "chip-tip", role: "status", text: chip.title });
  document.body.append(chipTip);
  const w = chipTip.offsetWidth;
  chipTip.style.top = r.bottom + 6 + "px";
  chipTip.style.left = Math.max(8, Math.min(r.right - w, window.innerWidth - w - 8)) + "px";
  chipTipTimer = setTimeout(chipTipHide, CHIP_TIP_MS);
}
for (const sel of ["#side-chat .wchip", "#side-chat .ucount"]) $(sel).addEventListener("click", (e) => {
  if (e.pointerType !== "touch" && !matchMedia("(hover: none)").matches) return;
  e.preventDefault(); e.stopPropagation();
  const chip = e.currentTarget;
  if (chipTip && chipTip.dataset.for === chip.className) chipTipHide(); else { chipTipShow(chip); chipTip.dataset.for = chip.className; }
});
document.addEventListener("click", (e) => { if (chipTip && !e.target.closest("#side-chat .wchip, #side-chat .ucount")) chipTipHide(); }, true);
$("#sidebar").addEventListener("scroll", chipTipHide, true);
// the strip and the body's class follow the open session: on for a session with the flag. The class (left cap, the pane's column) needs only the
// flag; the strip also needs what api/chat said. It is read at once when the strip comes on.
function chatSync() {
  const flagged = chatSelected() || chatAhead();
  document.body.classList.toggle("chat-session", flagged);
  document.body.classList.toggle("chat-kept-on", flagged && chatView.kept);
  const strip = $("#chat-strip"), was = !strip.hidden, on = flagged && chatEntryOn();
  strip.hidden = !on;   // the kept-back switch is the chat view's own
  // the two lists in the bar (#chat-strip-wait) are the shell's: drawn on every page while the chat session is configured, from the one api/chat read
  if (chatEntryOn()) paintChatStrip(); else if (chatView.ui) paintChatWait();
  if (on && !was) loadChatMarks();
  const bar = $("#v3-bar");
  if (bar && chatView.data !== null) {   // with a chat session set the strip is on every page; with none, the bar holds the buttons alone where the chat pane has no box (v3-bar.js)
    bar.classList.toggle("v3-strip-global", chatEntryOn());
    const pane = $("#chat-pane");
    bar.classList.toggle("v3-nostrip", !chatEntryOn() && !!pane && pane.getClientRects().length === 0);
  }
  if (window.SalaThreadLayer) SalaThreadLayer.sync();   // chatlayer.js (absent only while its file is being asked for again after a failed load)
}
// the strip's pieces are made once; a read changes their text
function buildChatStrip() {
  const waitList = el("ul", { class: "wait-list" }), waitNote = el("p", { class: "wait-err" });
  // no heading of its own: the tab above already says "<group> · N", and paintChatWait gives the panel that text as its aria-label
  // the note on what these lines are is not drawn under the list either: it sits behind the (?) in the bar, with the second list's (see chatHelpText)
  const moveNone = el("p", { class: "wait-empty", hidden: true }), wait = el("section", { class: "wait", id: "chat-strip-wait-panel", hidden: true, role: "tabpanel", "aria-labelledby": "chat-strip-tab-move" }, waitList, moveNone, waitNote);   // moveNone: the one line of an empty list (paintChatWait gives it its words with the group name)
  // the second list is the BAND above the composer (#chat-wait-band), not a tab of the bar: the messages still waiting for an answer, drawn only while one waits
  const onitList = el("ul", { class: "wait-list" });
  // the help line of this list is not drawn under it: it sits behind a (?) in the band's head and shows only while that is pressed
  const onitNote = el("p", { class: "wait-err", role: "status" });   // a press that could not be taken says so here (pressHeld)
  const openOrig = el("section", { class: "open-orig", hidden: true, "aria-live": "polite" });   // the original messages of a reply when no session is running (pressHeld, drawOriginals): text only
  const matterBox = el("div", { class: "matter-box", hidden: true });   // the matters, in place of onitList when the server sends them (chatDrawMatters)
  const onit = el("section", { class: "wait", id: "chat-strip-onit-panel", role: "region", "aria-labelledby": "chat-wait-band-line" }, matterBox, onitList, onitNote, openOrig);
  const tab = (key, panel, ...kids) => {
    // each tab carries its own chevron, drawn inside it after its words (down while its list is shut, up while it is the open one) and said by the tab's aria-expanded
    const b = el("button", { type: "button", class: "wait-tab", role: "tab", id: "chat-strip-tab-" + key, "data-list": key, "aria-selected": "false", "aria-expanded": "false", "aria-controls": panel },
      ...kids, el("span", { class: "chev", "aria-hidden": "true" }));
    b.addEventListener("click", () => chatPickList(key));
    return b;
  };
  const moveLine = el("span", { class: "wait-tab-line" });
  const moveTab = tab("move", "chat-strip-wait-panel", moveLine);
  const tabs = el("div", { class: "wait-tabs", role: "tablist", ...tx("chat.onit.tabs", null, "aria-label") }, moveTab);
  // the (?) of the bar: its box says what the open list is (chatHelpText)
  const help = el("button", { type: "button", class: "wait-help", hidden: true, "aria-expanded": "false", "aria-controls": "chat-strip-onit-help" },
    el("span", { class: "q", "aria-hidden": "true", text: "?" }));
  const pop = el("div", { class: "wait-pop", id: "chat-strip-onit-help", role: "note", hidden: true });
  help.addEventListener("click", () => chatHelp(pop.hidden || help.dataset.tip === "peek"));   // a press keeps a box the focus opened
  // a press anywhere else (on the line itself too) closes it, and so does Escape; a press on the button is the button's own toggle
  document.addEventListener("click", (e) => { if (!pop.hidden && !help.contains(e.target)) chatHelp(false); });
  // a tap (a click: a scroll by touch or wheel makes none) outside the pinned bar and its lists closes the open list
  document.addEventListener("click", (e) => { if (shouldCloseStrip(e.target, $("#chat-strip-wait"), chatView.waitOpen, e.detail ? e : null)) { chatView.waitOpen = false; paintChatWait(); } });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !e.isComposing && !pop.hidden) { chatHelp(false); if (pop.contains(document.activeElement)) help.focus(); } });
  const bar = el("div", { class: "wait-bar" }, tabs, help, pop);
  $("#chat-strip-wait").replaceChildren(bar, wait);
  // the band: a head of one line (the words, the count and a (?) whose box says what the list is) over the list, which scrolls inside the band
  const bandLine = el("span", { class: "wait-band-line", id: "chat-wait-band-line" });
  const bandHelp = el("button", { type: "button", class: "wait-help", "aria-expanded": "false", "aria-controls": "chat-wait-band-help", ...tx("chat.onit.help", null, "aria-label") }, el("span", { class: "q", "aria-hidden": "true", text: "?" }));
  const bandPop = el("div", { class: "wait-pop", id: "chat-wait-band-help", role: "note", hidden: true });
  const bandOpen = (on) => { bandPop.hidden = !on; bandHelp.setAttribute("aria-expanded", String(on)); };
  bandHelp.addEventListener("click", () => bandOpen(bandPop.hidden));
  document.addEventListener("click", (e) => { if (!bandPop.hidden && !bandHelp.contains(e.target)) bandOpen(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !e.isComposing && !bandPop.hidden) { bandOpen(false); if (bandPop.contains(document.activeElement)) bandHelp.focus(); } });
  const band = $("#chat-wait-band");
  // the fold: a disclosure button over the whole head text (chevron, the words and the count); it hides the list, never the head. The state is the device's own (CHAT_FOLD_KEY)
  const bandFold = el("button", { type: "button", class: "wait-band-fold", "aria-expanded": "true", "aria-controls": "chat-strip-onit-panel" }, el("span", { class: "chev", "aria-hidden": "true" }), bandLine);
  // the matters are closed until opened, the list of promised answers open until folded: each choice has its own key
  bandFold.addEventListener("click", () => {
    if (chatMatters()) { chatView.mattersOpen = !chatView.mattersOpen; chatSaveFold(chatView.mattersOpen, CHAT_MATTERS_KEY); }
    else { chatView.waitFolded = !chatView.waitFolded; chatSaveFold(chatView.waitFolded); }
    paintChatWait();
  });
  band.replaceChildren(el("div", { class: "wait-band-head" }, bandFold, bandHelp, bandPop), onit);
  // the switch: shows or hides the kept-back lines of the thread (a class on the body; the server already holds back the turns the owner did not start)
  const sw = el("input", { type: "checkbox", id: "chat-strip-kept" });
  sw.checked = chatView.kept;
  sw.addEventListener("change", () => { chatView.kept = sw.checked; chatSync(); });
  const swText = el("span"), countEl = el("span", { class: "count" });
  const kept = el("div", { class: "kept-row" },
    el("label", { class: "kept-toggle", for: "chat-strip-kept" }, sw, swText, countEl));
  $("#chat-strip").replaceChildren(kept);
  chatView.ui = { waitList, waitNote, moveNone, onitNote, openOrig, wait, onit, onitList, matterBox, band, bandLine, bandFold, bandPop, bandHelp, bandOpen, help, pop, moveTab, moveLine, swText, countEl };
}
// the lines of the bar's (?), each [key] or [key, vars]: the note on the owner's moves (the band's own (?) has its note, chat.onit.note)
function chatHelpParts(group) {
  return [["chat.wait.note"]];
}
// the box says each line on its own, built anew only when the lines change, so a read leaves an open box alone (SalaI18n.apply re-words the lines on a
// language change); the (?) has one name for every list
function chatHelpText(parts) {
  const u = chatView.ui, says = JSON.stringify(parts), label = tx("chat.onit.help", null, "aria-label");
  if (u.pop.getAttribute("data-says") !== says) u.pop.replaceChildren(...parts.map(([key, vars]) => el("span", tx(key, vars))));
  u.pop.setAttribute("data-says", says);
  for (const [k, v] of Object.entries(label)) u.help.setAttribute(k, v);
}
// the (?) of the bar, there only while the list is open: shows that list's note in a small box under the bar, or hides it again
function chatHelp(on, how = "pin") {
  const u = chatView.ui;
  u.pop.hidden = !on;
  u.help.setAttribute("aria-expanded", String(on));
  u.help.dataset.tip = on ? how : "";
}
// a click closes the open list when it lands on a node still in the page and outside the pinned part (a click on a row that a redraw has just taken out of the page is not outside)
// a tap in the item sheet (a layer over the chat) is not a tap in the chat area
// The open panel is the pinned box's rendered rectangle, as wide as its row: on the page the strip sits beside Reload and the menu button, and the panel reads as the bar's whole width.
// So a press inside that rectangle is inside, even on empty space no child of the pin covers; only the chat area below it (and the page past it) closes. `at` is a real press (a
// script's click() has no position, so it is judged by its target alone).
function shouldCloseStrip(target, pin, open, at) {
  if (!(open && pin && target && target.isConnected) || pin.contains(target) || target.closest("#v3-item")) return false;
  if (!at) return true;
  const box = pin.getBoundingClientRect(), row = (pin.closest("#v3-bar") || pin).getBoundingClientRect();
  return !(at.clientY >= box.top && at.clientY <= box.bottom && at.clientX >= row.left && at.clientX <= row.right);
}
// a tab opens its list; a press on the open one's tab closes it
function chatPickList(key) {
  chatView.waitOpen = !chatView.waitOpen;
  paintChatWait();
}
// the drawer's rows (v3-rail.js): the owner's-moves row opens its list outright (a press on the one already open leaves it open); the waiting count takes the owner to the chat, to the band above its input
function chatOpenList(key) {
  if (!chatView.ui) return;
  if (key === "onit") { if (chatMatters()) chatView.mattersOpen = true; chatGoChat(); paintChatWait(); setTimeout(() => { const b = chatView.ui.band; if (b && !b.hidden) b.scrollIntoView({ block: "nearest" }); }, 0); return; }
  chatView.waitOpen = true;
  paintChatWait();
}
// the pinned bar and its list of the owner's moves (shown only while it is opened), and the band above the input with the messages still waiting for an answer (drawn only while one waits, in the chat view)
function paintChatWait() {
  const u = chatView.ui, d = chatView.data || {}, n = chatMoveCount(d), onIt = d.motion || [], onCount = onIt.length;   // the header number: the rows of the band, what he sees without a tap
  const open = chatView.waitOpen;
  $("#chat-strip-wait").hidden = !chatEntryOn();   // never by the counts: the bar and its tab are there at 0 too, on every page; only no chat session hides it
  u.wait.hidden = !open;
  const group = chatGroupName(d.group);
  u.moveLine.textContent = tl("chat.strip.line", { n, group });
  u.moveNone.hidden = n > 0;
  u.moveNone.textContent = tl("chat.wait.none", { group });
  u.wait.setAttribute("aria-label", u.moveLine.textContent);
  paintChatBar(n, group, open);
  paintChatBand(onIt, onCount, group);
  // The sidebar's other count says what the bar does. Its Chat number is the band's rows plus the unread replies no row stands for (d.unreadLoose), so off the chat it
  // can be higher than the band's header; on the chat nothing is unread and the two are equal.
  if (window.SalaV3Waits) SalaV3Waits.paint({ on: chatEntryOn(), n, rows: onIt, loose: d.unreadLoose, group });
}
// whether the owner folded the band, kept on this device only (one key); a browser that refuses its storage keeps the fold for the page's life
const CHAT_FOLD_KEY = "sala.chat.wait-folded", CHAT_MATTERS_KEY = "sala.chat.matters-open";
function chatLoadFold(key = CHAT_FOLD_KEY) { try { return localStorage.getItem(key) === "1"; } catch { return false; } }   // a private window has no storage
function chatSaveFold(on, key = CHAT_FOLD_KEY) { try { if (on) localStorage.setItem(key, "1"); else localStorage.removeItem(key); } catch { /* private window */ } }
// the band above the input: there while the chat view is open and a message waits, so it holds the room of its rows only then
function paintChatBand(onIt, onCount, group) {
  const u = chatView.ui, m = chatMatters(), show = (chatSelected() || chatAhead()) && (!!m || onIt.length > 0);
  if (chatView.waitFolded === undefined) chatView.waitFolded = chatLoadFold();
  if (chatView.mattersOpen === undefined) chatView.mattersOpen = chatLoadFold(CHAT_MATTERS_KEY);
  const folded = m ? !chatView.mattersOpen : chatView.waitFolded;
  u.band.hidden = !show;
  u.band.classList.toggle("has-matters", !!m);
  u.bandLine.textContent = m ? chatMattersLine(m) : tl("chat.onit.line", { n: onCount });      // so a folded band still says how many wait
  u.onit.hidden = folded;
  u.bandFold.setAttribute("aria-expanded", String(!folded));
  u.bandFold.setAttribute("aria-label", tl(folded ? "chat.onit.unfold" : "chat.onit.fold") + " · " + u.bandLine.textContent);
  u.band.classList.toggle("folded", folded);
  u.onit.setAttribute("aria-label", u.bandLine.textContent);
  // the band's own (?) note, with the first list's name: what the matters list and leave out, or what the lines of promised answers are and what "Arrived" means
  const parts = m ? [["chat.matters.help", { group }], ["chat.matters.helpReady"]] : [["chat.onit.note", { group }], ["chat.onit.arrivedNote"]], says = JSON.stringify(parts);
  if (u.bandPop.getAttribute("data-says") !== says) { u.bandPop.replaceChildren(...parts.map(([key, vars]) => el("span", tx(key, vars)))); u.bandPop.setAttribute("data-says", says); }
  if (!show) u.bandOpen(false);
}
// the tab, its count and its chevron
function paintChatBar(n, group, open) {
  const u = chatView.ui, parts = chatHelpParts(group);
  u.help.hidden = !open;
  // the box follows its text: another list's (?) text, other lines in the open list's, or a list shut, closes it
  if (u.help.hidden || u.pop.getAttribute("data-says") !== JSON.stringify(parts)) chatHelp(false);
  if (!u.help.hidden) chatHelpText(parts);
  const tab = u.moveTab;
  tab.setAttribute("aria-selected", String(open));
  tab.setAttribute("aria-expanded", String(open));
  tab.setAttribute("tabindex", "0");
  tab.classList.toggle("zero", !n);
}
// Every row of the second list shows its time since (relTime, the page's own "5 min ago"), at the end of its one line.
// the exact time of a line in the page's zone: the clock and the zone's label on the day of `now`, else the date too (sleptAt, shared.js: "Thu, Oct 22, 09:05 KST")
const CHAT_YMD = zoneFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit" });
const CHAT_HM = zoneFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
function chatExactText(seconds, now) {
  const d = new Date(seconds * 1000);
  return CHAT_YMD.format(d) === CHAT_YMD.format(new Date(now)) ? CHAT_HM.format(d) + " " + zoneLabel(d) : sleptAt(d.toISOString());
}
// a row of the second list: one promised answer not yet shown in the chat (api/chat `motion`): its words as plain text and, at the end of the same line, since when the
// owner asked (relTime of `sent`). The row is never two lines (style.css: the title shrinks with an ellipsis). All of it is set as text.
const BACK_STATE_WORD = { held: "chat.onit.ready", working: "chat.onit.working", arrived: "chat.onit.arrived" };
// the mark before a row (v3-strip.css draws it): one 16 px glyph per state, in the state's colour (currentColor); the cut-out of the filled one is the row's own fill
const MARK_NS = "http://www.w3.org/2000/svg";
const BACK_MARKS = {
  working: [["circle", { cx: 8, cy: 8, r: 6, fill: "none", "stroke-width": 1.5 }], ["circle", { cx: 8, cy: 8, r: 2, fill: "currentColor", stroke: "none" }]],
  ready: [["circle", { cx: 8, cy: 8, r: 7, fill: "currentColor", stroke: "none" }], ["path", { class: "cut", d: "M5 8.2l2.2 2.2L11 6", fill: "none", "stroke-width": 1.6 }]],
  arrived: [["path", { d: "M8 2.5v7M5 6.8l3 3 3-3M3.5 13h9", fill: "none", "stroke-width": 1.5 }]],
};
function chatBackMark(kind) {
  const svg = document.createElementNS(MARK_NS, "svg");
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("width", "16");
  svg.setAttribute("height", "16");
  for (const [tag, attrs] of BACK_MARKS[kind]) {
    const n = document.createElementNS(MARK_NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
    if (!attrs.stroke) { n.setAttribute("stroke", "currentColor"); n.setAttribute("stroke-linecap", "round"); n.setAttribute("stroke-linejoin", "round"); }
    svg.append(n);
  }
  return el("span", { class: "back-mark " + kind, "aria-hidden": "true" }, svg);
}
// the marks Claude Code's input box draws in place of what was attached or pasted ("[Image #3]", "[Image]", "[Pasted text #1 +5 lines]", "[Pasted text]",
// "[Pasted image]", "[...Truncated text #2 +9 lines]"): never part of a row's words
const INPUT_MARKS = /\[(?:\.\.\.)?(?:Image|Pasted (?:text|image)|Truncated text)(?: #\d+)?(?: \+\d+ lines?)?\]/gi;
function cleanRowText(t) { return String(t || "").replace(INPUT_MARKS, " ").replace(/\s+/g, " ").trim(); }
// the title of an "On it" row: the row's words with the marks taken out; nothing left says "Request" (chat.onit.untitled).
function chatBackTitle(m) { return cleanRowText(m.text) || tl("chat.onit.untitled"); }
function chatBackRow(m, now) {
  const row = chatWaitRow({ subject: chatBackTitle(m) }, false);
  row.classList.add("back-row");
  if (m.n > 1) {      // one row for several records of one message: the count is a small button before the title that opens the row into them
    const t = row.querySelector(".wait-title, .wait-link");
    row.classList.add("merged");
    if (t) t.prepend(el("button", { type: "button", class: "back-n", "aria-expanded": "false", title: tl("chat.onit.many", { n: m.n }), "aria-label": tl("chat.onit.many", { n: m.n }), text: String(m.n), onclick: () => chatToggleReqs(row) }));
  }
  row.line = m;
  row.meta = el("span", { class: "wait-meta" });
  row.wline.append(row.meta);
  // a row of one topic (`topic`: the server joined the sends that replaced one another or stand on one topic) opens into its answers on a press, held or not
  const state = chatBackState(m);
  if (state === "held") {
    // a promised answer that is written and held back: the reply's first words (set as text: a reply may hold markup) and, when the server says so, a press that asks the
    // session to write the reply fresh (pressHeld)
    row.classList.add("held");
    if (typeof m.reply_head === "string" && m.reply_head) row.append(el("div", { class: "back-head", text: m.reply_head }));
  }
  // a reply whose open the server took shows "Writing..." (quiet text, no press) for as long as the strip still lists it (pruneOpening)
  const writing = state === "held" && !!m.answer && (m.writing === true || chatView.opening.has(m.answer));
  const pressable = !m.topic && state === "held" && !!m.answer && m.pressable === true && !writing;     // the server says which held reply a press may open
  if (pressable) { row.classList.add("pressable"); row.title = tl("chat.onit.pressHint"); }
  row.prepend(chatBackMark(writing ? "working" : state === "held" ? "ready" : state));
  row.wline.append(el("span", { class: "back-state " + (writing ? "working" : state === "held" ? "ready" : state), ...tx(writing ? "chat.onit.writing" : BACK_STATE_WORD[state]) }));
  paintBackRow(row, now);
  chatExactPress(row);
  if (pressable) {
    row.setAttribute("role", "button");
    row.setAttribute("tabindex", "0");
    const show = () => pressHeld(m);
    row.addEventListener("click", (e) => { if (!(e.target.closest && e.target.closest("a, button"))) show(); });
    row.addEventListener("keydown", (e) => { if (e.target === row && !e.isComposing && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); show(); } });
  } else {
    // the strip is on every page: a press on a line that has no press of its own, off its links and buttons, opens the chat (where the session's thread is) from any other page
    // a row of a request carries the prompt's uuid (`mid`), an arrived one its answer's too (`answer_mid`): the press opens the chat there and lights it (openAt, focusEntry)
    // a row of several records opens into them on a press (the badge or the row); each entry then goes to its own prompt, its answer once that arrived, or opens its held reply
    row.addEventListener("click", (e) => { if (!(e.target.closest && e.target.closest("a, button"))) { if (m.n > 1) chatToggleReqs(row); else chatToPrompt(m); } });
  }
  if (m.n > 1) chatPaintReqs(row, now);
  return row;
}
// the entries a merged row stands for (`reqs`, newest first), under the row while it is open: each is a button with its own words and time that goes to its prompt, or, when
// the server says a press may open its held reply, opens that. Which rows are open is kept by the message's id (chatView.reqOpen), so a redraw of the list keeps them open.
const chatReqKey = (m) => String((m.topic ? m.id : m.mid || m.id) || "");      // a topic's own id: which message it answers may change as sends join it
function chatToggleReqs(row) {
  const key = chatReqKey(row.line);
  if (chatView.reqOpen.has(key)) chatView.reqOpen.delete(key); else chatView.reqOpen.add(key);
  chatPaintReqs(row, Date.now());
}
function chatReqButton(q) {
  const writing = !!q.answer && (q.writing === true || chatView.opening.has(q.answer)), pressable = !!q.answer && q.pressable === true && !writing;
  const word = writing ? el("span", { class: "back-state working", ...tx("chat.onit.writing") }) : pressable ? el("span", { class: "back-state ready", ...tx("chat.onit.ready") })
    : q.state === "arrived" ? el("span", { class: "back-state arrived", ...tx("chat.onit.arrived") }) : null;
  return el("button", { type: "button", class: "back-req", ...(pressable ? { title: tl("chat.onit.pressHint") } : {}), onclick: () => (pressable ? pressHeld(q) : chatToPrompt(q)) },
    el("span", { class: "back-req-text", text: cleanRowText(q.text) || tl("chat.onit.untitled") }), ...(word ? [word] : []), el("span", { class: "back-req-ago" }));
}
function chatPaintReqs(row, now) {
  const m = row.line, open = chatView.reqOpen.has(chatReqKey(m)), badge = row.querySelector(".back-n");
  if (badge) badge.setAttribute("aria-expanded", String(open));
  row.classList.toggle("reqs-open", open);
  let ul = row.querySelector(":scope > .back-reqs");
  if (!open) { if (ul) ul.remove(); return; }
  if (!ul) {
    ul = el("ul", { class: "back-reqs" }, ...m.reqs.map((q) => el("li", {}, chatReqButton(q))));
    row.append(ul);
  }
  m.reqs.forEach((q, i) => { const ago = ul.children[i] && ul.children[i].querySelector(".back-req-ago"); if (ago) ago.textContent = q.sent ? relTime(q.sent * 1000, now) : ""; });
}
// from a page that is not the chat view: close the open list and open the chat view, where the chat session's thread and its held reply are. A row or entry whose answer
// arrived goes to that answer (`answer_mid`): seeing it is what takes the row away; any other goes to its own prompt (`mid`), and so does an arrived one whose answer
// the thread turns out not to have (replaced or held back since: chatlayer.js settleFocus)
function chatToPrompt(m) {
  const name = chatView.data && chatView.data.session;
  const answer = m && m.state === "arrived" ? m.answer_mid : "", uuid = answer || (m && m.mid);
  if (!uuid || !name || !chatEntryOn()) { chatGoChat(); return; }
  chatView.waitOpen = false;
  paintChatWait();
  openAt(name, uuid, { chat: true, answer: !!answer, prompt: answer ? m.mid : "" });
}
function chatGoChat() {
  if (chatSelected() || !chatEntryOn()) return;
  chatView.waitOpen = false;
  paintChatWait();
  go(V3 ? "#chat" : "#s=" + encodeURIComponent(chatView.data.session));
}
// A row carries its own `state`: working (no answer written yet), arrived (written, not drawn yet) and answer-ready, which is "held": the words "Reply ready", the
// reply's first words, and a press asks the session to write it fresh (pressHeld).
const BACK_COMPUTED = { working: "working", arrived: "arrived", "answer-ready": "held" };
function chatBackState(m) {
  return BACK_COMPUTED[m.state] || "working";
}
// a press on the oldest answer-ready line asks the chat session to write that reply fresh from the chat record as it stands now: POST api/chat/open names the reply.
// With a live session the server types one short prompt and supersedes the held reply: the row shows "Writing..." (chatView.opening) until the strip no longer lists it, and
// the new answer draws in the thread by the rule of any reply of the owner's turn. With no live session (sleeping, dead or missing) nothing is sent: the server gives the original
// messages the reply answered and they are drawn as text under the second list (drawOriginals), so the press is not lost: the page does not follow that press to the chat
// view (chatGoChat), because the thread has nothing to show for it and the originals stand in the strip, which is on every page. After a taken open it does follow, as the press
// did before: the new answer draws in the thread.
// An older reply held first (409), a reply no longer held (404), too many presses (429) and every other refusal say so in the list's note and read the list again.
function pressHeld(m) {
  const d = chatView.data || {}, u = chatView.ui, key = JSON.stringify(["press", m.answer]);
  if (!d.session || !m.answer || chatView.confirming.has(key)) return;
  chatView.confirming.add(key);
  u.onitNote.textContent = "";
  const waiting = (on) => { u.onitNote.textContent = on ? openingWords() : ""; };   // the other machine restarts: said by the row
  fetch("api/chat/open", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ uuid: m.answer }), waiting })
    .then((r) => r.json().catch(() => null).then((doc) => {
      if (r.status === 409) { u.onitNote.textContent = tl("chat.onit.openOlder"); return; }
      if (r.status === 429) { u.onitNote.textContent = tl("chat.onit.openMany"); return; }
      if (r.status === 404) { u.onitNote.textContent = tl("chat.onit.openGone"); return; }
      if (!r.ok || !doc || typeof doc !== "object") throw new Error("HTTP " + r.status);
      if (doc.draft === true && doc.session === false) { u.onitNote.textContent = tl("chat.open.noWriter"); return; }      // nobody to write a stored draft afresh: the row stays
      if (doc.session === false || (doc.no_addresses === true && doc.ok !== true && Array.isArray(doc.items))) { drawOriginals(doc); return; }      // nothing was sent: no live session, or a live one and no original on record
      if (doc.ok !== true) throw new Error("unexpected answer");
      if (u.openOrig) { u.openOrig.hidden = true; u.openOrig.replaceChildren(); }      // an open that was taken ends an earlier originals block
      chatView.opening.set(m.answer, Date.now());      // again:true too: it was sent before, and the row still waits for its end
      chatView.drawn = "";
      chatGoChat();      // the fresh answer draws in the chat view, last: from another page the press takes him there (no-op where he is already)
    }))
    .catch(() => { u.onitNote.textContent = tl("chat.onit.pressFail"); })
    .finally(() => {
      chatView.confirming.delete(key);
      if (chatView.data) paintChatStrip();
      if (window.SalaThreadLayer) SalaThreadLayer.refresh();
      loadChatMarks();
    });
}
// the original messages of a reply when no session is running, under the second list, all as text (a message may hold markup): a short note, then each message with the time it
// was received. `doc` is the body of api/chat/open (items: [{text, ts (ms), frm}], no_addresses). A second press on the same reply draws it again in place.
function drawOriginals(doc) {
  const box = chatView.ui && chatView.ui.openOrig;
  if (!box) return;
  const items = Array.isArray(doc.items) ? doc.items : [], kids = [];
  kids.push(el("p", { class: "open-orig-note", text: tl(doc.session !== false ? "chat.open.noRecord" : items.length ? "chat.open.noSession" : "chat.open.noAddresses") }));
  const now = Date.now();
  for (const it of items) {
    if (!it || typeof it.text !== "string") continue;
    const when = typeof it.ts === "number" && it.ts > 0 ? tl("chat.open.received", { time: chatExactText(it.ts / 1000, now) }) : "";
    kids.push(el("div", { class: "open-orig-item" }, el("div", { class: "bubble open-orig-text", text: it.text }), el("div", { class: "open-orig-when", text: when })));
  }
  kids.push(el("button", { type: "button", class: "open-orig-close", text: tl("chat.open.close"), onclick: () => {
    box.hidden = true; box.replaceChildren();
    const next = document.querySelector('#chat-strip-onit-panel [role="button"]') || chatView.ui.bandHelp;      // focus stays in the band, not on the body
    if (next && next.focus) next.focus();
  } }));
  box.replaceChildren(...kids);
  box.hidden = false;
}
// The press's own "Writing..." only bridges until the server's rows answer for it: a stored draft's row then says `writing` itself (and is ready again when the turn
// ends with nothing sent), a record's row is no longer listed. OPENING_MS ends a bridge neither did.
const OPENING_MS = 30000;
function pruneOpening(d) {
  if (!chatView.opening.size) return;
  const listed = new Set((d.motion || []).flatMap((m) => [m, ...(m.reqs || [])]).filter((m) => chatBackState(m) === "held" && m.answer && m.writing !== true).map((m) => m.answer)), now = Date.now();
  for (const [uuid, at] of chatView.opening) if (!listed.has(uuid) || now - at > OPENING_MS) chatView.opening.delete(uuid);
}
// a row's since text, painted again in place (the minute refresh, refreshChatOnit): the same row is kept, so the list keeps its scroll and its open state.
// The time is when the promise was made or the held reply's message was sent (`sent`).
const chatRowAt = (m) => m.sent || 0;
// the short time a row shows at the end of its title line (v3-strip.js); chatRowWords, the same in words, stays in the row's long-press line
function chatRowAgo(m, now) {
  if (!m.sent) return "";
  const ago = relTime(m.sent * 1000, now);
  return m.n > 1 ? tl("chat.onit.oldest", { time: ago }) : ago;      // the time of a row of several records is the oldest one's, and says so
}
const chatRowWords = chatRowAgo;
// the exact time of a row, said what it is the time of (the hover text, the long-press line)
function chatRowTimeLabel(m, now) {
  if (!m.sent) return "";
  return tl(m.n > 1 ? "chat.onit.oldest" : "chat.onit.asked", { time: chatExactText(m.sent, now) });
}
function paintBackRow(row, now) {
  const m = row.line, kids = [], at = m.sent;
  const label = chatRowTimeLabel(m, now);
  if (at) row.title = label;
  if (at) kids.push(el("span", { text: chatRowWords(m, now), title: label }));
  if (at && row.classList.contains("show-exact")) kids.push(el("span", { class: "wait-exact", text: label }));
  row.meta.replaceChildren(...kids);
}
// a long press on a row on touch shows its exact time under the since text (a second long press hides it); the press does not follow the row's link,
// and a finger's long-press menu is not opened. A mouse has the time as the since text's title instead.
function chatExactPress(row) {
  let timer = 0, fired = false;
  row.addEventListener("pointerdown", (e) => {
    if (e.pointerType !== "touch") return;
    fired = false;
    clearTimeout(timer);
    timer = setTimeout(() => { fired = true; row.classList.toggle("show-exact"); paintBackRow(row, Date.now()); }, 500);
  });
  row.addEventListener("pointerup", () => { clearTimeout(timer); if (fired) setTimeout(() => { fired = false; }, 300); });
  row.addEventListener("pointercancel", () => clearTimeout(timer));
  row.addEventListener("pointerleave", () => clearTimeout(timer));
  row.addEventListener("contextmenu", (e) => { if (fired) e.preventDefault(); });
  row.addEventListener("click", (e) => { if (fired) { e.preventDefault(); e.stopPropagation(); fired = false; } }, true);
}
// the minute: each row's since text again, in place; the list itself is not repainted
function refreshChatOnit() {
  const u = chatView.ui;
  if (!u || !chatEntryOn()) return;
  const now = Date.now();
  for (const row of u.onitList.children) { paintBackRow(row, now); if (row.line.n > 1) chatPaintReqs(row, now); }      // each entry's time moves with the minute too
  paintChatWait();
}
setInterval(refreshChatOnit, 60000);
// the board ids a tap's bubble links (tapBubble): a row of a list gives its item's address
const tapRefUrls = new Map();
function chatWaitRow(w, tagNew = true) {
  // the board id (as stackshot wrote it) is a plain label before the title; the whole title is the one link to the item (no url: plain text). A row with no subject
  // shows the id as its title, once. `named`: the row's text already holds its item's id (the server checks), so the label is left off.
  const subj = el("span", { class: "wait-subj" }), title = w.subject || w.id;
  // a row of another board names its board in that label: stackshot writes `pier#7` already; an id with no board in it takes the row's `board` in front
  if (w.id && w.subject && !w.named) {
    const label = w.board && !w.id.includes("#") ? w.board + "#" + w.id : w.id;
    subj.append(el("span", { class: "wait-id", text: label }));
  }
  subj.append(w.url ? el("a", { class: "wait-link", href: w.url, target: "_blank", rel: "noopener noreferrer", text: title }) : el("span", { class: "wait-title", text: title }));
  if (tagNew && chatView.fresh.has(w.id)) subj.append(el("span", { class: "new", ...tx("chat.wait.new") }));
  // ONE row for every list: a line (the label and title, then what the row has to say or do, all on one line, `wline`) and, for a row that can be answered, its
  // body under the line (chatanswer.js). The second list's rows put their own words at the end of the line.
  const wline = el("div", { class: "wait-line" }, subj), row = el("li", { class: "wait-row" }, wline);
  row.wline = wline;
  // the first list is this board's own: a letter id there (`s9`) is read on this board by that exact id, as the server marks it for a line of the lists
  if (!w.ref && /^[a-z][1-9][0-9]{0,8}$/.test(w.id || "")) { w.ref = w.id; w.home = true; }
  if (w.url && (w.ref || w.id)) tapRefUrls.set(w.ref || w.id, w.url);   // a tap's bubble links its board id to this address
  if (w.id && w.named) row.dataset.itemId = w.id;   // no label draws the id, so the strip's button reads it here
  if (w.ref) { row.dataset.ref = w.ref; if (w.home) row.dataset.home = "1"; }   // an item of another board: the strip opens it by this reference, never by its number alone
  return row;
}
/* THE MATTERS, in the band above the input (api/chat `matters`, chatmatters.py): one row for one message of his with what is still open on it, its state at the
   right; a press on a row unfolds it in place, and below the open rows the waiting ones and today's finished ones are folded. It is drawn in place of the list of
   promised answers; an answer with no `matters` (nothing to list, or the server could not read them) draws that list as before. All words are set as text. */
const chatMatters = () => (chatView.data && chatView.data.matters) || null;
const MATTER_WORD = { ready: "chat.onit.ready", undelivered: "chat.matters.state.undelivered", preparing: "chat.matters.state.preparing", working: "chat.onit.working",
  waiting: "chat.matters.state.waiting", done: "chat.matters.state.done" };
// the closed band's one line: what is being answered and what is being worked on, and, only when there is one, what is ready or did not get through
const chatMattersLine = (m) => {
  const n = (state) => (m.open || []).filter((r) => r.state === state).length;
  const parts = [tl("chat.matters.count.preparing", { n: n("preparing") }), tl("chat.matters.count.working", { n: n("working") })];
  if (n("ready")) parts.push(tl("chat.matters.count.ready", { n: n("ready") }));
  if (n("undelivered")) parts.push(tl("chat.matters.count.undelivered", { n: n("undelivered") }));
  return parts.join(" \u00b7 ");
};
const chatItemLink = (it) => (it.url ? el("a", { href: it.url, target: "_blank", rel: "noopener noreferrer", title: it.subject, "data-k": "item " + it.id, text: it.label || it.id })
  : el("span", { title: it.subject, text: it.label || it.id }));
// a ready answer opens with one press: the held reply when the server says a press may open it, else the place in the thread
const chatOpenMatter = (r) => {
  const o = r.open || {};
  if (o.answer && o.pressable) pressHeld(o);
  else chatToPrompt({ state: o.answer_mid ? "arrived" : "", answer_mid: o.answer_mid, mid: o.mid });
};
// the state at a row's right end: beside the row's button, not in it, as it may hold a press of its own (the ready pill, the item's link)
const chatMatterState = (r) => {
  const o = r.open || {};
  if (r.state === "ready") {
    if (o.answer && (o.writing === true || chatView.opening.has(o.answer))) return el("span", { class: "matter-st", text: tl("chat.onit.writing") });
    return el("button", { type: "button", class: "matter-st ready", "data-k": "ready " + r.id, text: tl("chat.onit.ready"), onclick: () => chatOpenMatter(r) });
  }
  const word = tl(MATTER_WORD[r.state] || MATTER_WORD.preparing);
  if (r.state === "working" && r.item) return el("span", { class: "matter-st" }, chatItemLink(r.item), " " + word);
  return el("span", { class: "matter-st", text: word });
};
// an unfolded row: his whole message, when it was sent and answered, each item with who works on it and its next step, and what he wrote later on the same matter
const chatMatterMore = (r, now) => {
  const dl = el("dl");
  const pair = (term, ...def) => dl.append(el("dt", { text: term }), el("dd", {}, ...def));
  if (r.sent) pair(tl("chat.matters.sent"), chatExactText(r.sent, now));
  if (r.answer) pair(tl("chat.matters.answer", { time: chatExactText(r.answer.at, now) }), r.answer.head);
  for (const it of r.items || []) {
    pair(tl("chat.matters.item"), chatItemLink(it), it.who ? " \u00b7 " + it.who : "");
    if (it.next) pair(tl("chat.matters.next"), it.next);
  }
  const more = el("div", { class: "matter-more" }, el("p", { class: "matter-msg", text: r.message || r.text }), dl);
  if (r.later && r.later.length) {
    more.append(el("div", { class: "matter-later" }, el("p", { text: tl("chat.matters.later") }),
      ...r.later.map((l) => el("div", { class: "matter-l" }, el("time", { text: chatExactText(l.at, now) }), el("span", { text: l.text })))));
  }
  return more;
};
const chatToggle = (set, key) => {
  if (set.has(key)) set.delete(key); else set.add(key);
  chatDrawMatters();
};
const chatMatterCard = (r, now) => {
  const open = chatView.matterOpen.has(r.id);
  const head = el("button", { type: "button", class: "matter-row", "data-k": "row " + r.id, "aria-expanded": String(open), onclick: () => chatToggle(chatView.matterOpen, r.id) },
    el("span", { class: "chev", "aria-hidden": "true" }), el("b", { text: cleanRowText(r.text) || tl("chat.onit.untitled") }));
  const card = el("li", { class: "matter-card " + r.state }, el("div", { class: "matter-line" }, head, chatMatterState(r)));
  if (open) card.append(chatMatterMore(r, now));
  return card;
};
const chatMatterList = (rows, now) => el("ul", { class: "matter-list" }, ...rows.map((r) => chatMatterCard(r, now)));
// the folded groups under the open rows (both closed at every page load)
const chatMatterGroup = (key, rows, label, now) => {
  if (!rows.length) return [];
  const open = chatView.matterGroups.has(key);
  const head = el("button", { type: "button", class: "matter-fold", "data-k": "group " + key, "aria-expanded": String(open), onclick: () => chatToggle(chatView.matterGroups, key) },
    el("span", { class: "chev", "aria-hidden": "true" }), el("span", { text: label }));
  return open ? [head, chatMatterList(rows, now)] : [head];
};
// the list again, in place: the box keeps its scroll, and the control that had the focus gets it back
const chatDrawMatters = () => {
  const u = chatView.ui, m = chatMatters(), box = u.matterBox, now = Date.now();
  const had = box.contains(document.activeElement) ? document.activeElement.getAttribute("data-k") : null;
  u.onitList.hidden = !!m;
  box.hidden = !m;
  const kids = [];
  if (m) {
    const waiting = m.waiting || [], done = m.done || [];
    kids.push(chatMatterList(m.open || [], now), ...chatMatterGroup("waiting", waiting, tl("chat.matters.waiting", { n: waiting.length }), now),
      ...chatMatterGroup("done", done, tl("chat.matters.done", { n: done.length }), now));
    if (m.partial) kids.push(el("p", { class: "matter-partial", text: tl("chat.matters.partial") }));
  }
  box.replaceChildren(...kids);
  if (had !== null) [...box.querySelectorAll("[data-k]")].find((n) => n.getAttribute("data-k") === had)?.focus();
};
function paintChatStrip() {
  const d = chatView.data;
  if (!chatEntryOn()) return;
  if (!chatView.ui) buildChatStrip();
  // the lists are rebuilt only when what they draw from changed (the language and the "new" marks are part of it; chatView.drawn = "" forces a draw): a rebuild
  // puts their scroll back to the top. Everything else below is set at every call, as chatSync hides parts of the strip that only this puts back.
  pruneOpening(d);
  const u = chatView.ui, key = JSON.stringify([SalaI18n.lang, d.session, d.name, d.group, d.waiting, d.motion, d.matters, d.notReached, (d.waiting || []).map((w) => chatView.fresh.has(w.id)), [...chatView.opening.keys()]]);
  let scrolls = [];
  if (key !== chatView.drawn) {
    chatView.drawn = key;
    // strip() takes the rows out of the first list for a moment and reads the layout in between (keepPlace), which clamps that list's scroll to the shorter list;
    // the scroll of both lists is put back after the draw
    scrolls = [u.wait, u.onit].map((box) => [box, box.scrollTop]);
    const waiting = d.waiting || [];
    // chatanswer.js draws these rows itself, so one of them can hold the item's answer frame
    if (window.SalaAnswerFrame) SalaAnswerFrame.strip(u.waitList, waiting, chatWaitRow);
    else u.waitList.replaceChildren(...waiting.map((w) => chatWaitRow(w)));
    // a board the feeds could not read is said, with the class of why: never left out unsaid (the items it had are the last ones read)
    const reasonKey = { "no answer": "chat.board.reason.noanswer", "refused sign-in": "chat.board.reason.refused", "no token file": "chat.board.reason.notoken" };
    for (const nr of d.notReached || []) {
      const note = el("div", { class: "wait-board-note", text: tl("chat.board.notReached", { board: nr.board, reason: tl(reasonKey[nr.reason] || "chat.board.reason.noanswer") }) });
      note.style.order = String(waiting.length + 1);
      u.waitList.append(note);
    }
    const now = Date.now();
    u.onitList.replaceChildren(...(d.matters ? [] : d.motion || []).map((m) => chatBackRow(m, now)));
    chatDrawMatters();
  }
  paintChatWait();
  for (const [box, top] of scrolls) if (top && !box.hidden && box.scrollTop !== top) box.scrollTop = top;
  u.swText.textContent = tl("chat.kept.toggle", { name: d.name });
  u.countEl.textContent = tl(d.keptTodayFloor ? "chat.kept.floor" : "chat.kept.count", { n: (d.keptLines ?? d.keptToday) | 0 });
}
SalaI18n.onChange(() => { if (chatEntryOn()) { paintChatEntry(); chatView.drawn = ""; paintChatStrip(); } });

/* ---------- sidebar ---------- */
let rolesNote = "";
function showSideNote() { $("#side-note").textContent = [rolesNote, state.prefsNote].map((x) => (typeof x === "function" ? x() : x)).filter(Boolean).join(" "); }

async function loadSessions() {
  let data;
  const done = window.SalaLive?.reading?.("rows");
  perfMark("sessions:request");
  try {
    const r = await apiFetch("api/sessions", { cache: "no-store" });
    data = await r.json();
    perfMark("sessions:response", { status: r.status });
  } catch (e) {
    perfMark("sessions:error", { msg: String(e && e.message || e).slice(0, 120) });
    rolesNote = () => tl("app.roles.loadFail"); showSideNote();
    state.listRead = true; state.listAt = Date.now(); state.listHeld = false;
    setConn("api", true);
    return false;
  }
  takeSessions(data);
  done?.();
}
// GET api/sessions' answer, read or brought by the stream
const rowsOf = (scopes) => scopes.flatMap((sc) => sc.groups.flatMap((g) => g.sessions.map(SalaHost.row)));
function takeSessions(data) {
  setConn("api", false);
  state.scopes = data.scopes || [];
  rowsOf(state.scopes);   // a remote row takes its ids before anything reads them
  migrateSessionOrder();
  rolesNote = data.rolesError ? () => tl("app.roles.unavailable") : ""; showSideNote();
  state.listAt = Date.now(); state.listHeld = true;
  sessionsRead(rowsOf(state.scopes), null);
}
/* Which of the two a view reads. A view that draws sessions reads the whole list (api/sessions). The chat view, and the
   pages that draw none, read only the rows of the chat session and of the sessions a held message or a wake waits on
   (api/chat/session): the chat does not ask for the list, except where no row of that read is the chat session (the
   server was not told which machine it runs on, and api/resolve found it: askRef). */
const listWanted = (h = here()) => (h === "#chat"
  ? !!chatElsewhere && ![...state.byName.values()].some((x) => x.chat === true)
  // the Machines and Usage tabs count the listed agents (sessions.js paintCounts)
  : !(jobsHash(h) || harnessHash(h) || boardShown(h) || termHash(h)));
const refreshSessions = () => (listWanted() ? loadSessions() : loadSessionRows());
// the whole list the stream brought: a view that draws sessions takes it all, one that reads only rows takes the rows it would have asked for
function takeList(data) {
  if (listWanted()) return takeSessions(data);
  const asked = waitedFor(), wanted = (s) => s.chat === true || asked.has(s.name) || (s.aliases || []).some((a) => asked.has(a));
  state.listHeld = false;
  setConn("api", false);
  sessionsRead(rowsOf(data.scopes || []).filter(wanted), asked);
}
const ROWS_MAX = 20;   // the names api/chat/session takes beside the chat's (routes_chat.py ALSO_MAX)
function waitedFor() {
  let kept = [];
  try { kept = Object.keys(JSON.parse(localStorage.getItem(HELD_KEY) || "{}") || {}); } catch { /* storage unavailable */ }
  return new Set([...kept, ...waking.keys(), ...state.pending.filter((p) => p.status === "held").map((p) => p.session)].slice(0, ROWS_MAX));
}
// `first`: the request chatboot.js sent at the top of the page, for init. Answers the names asked about beside the chat's, none when the read failed
async function loadSessionRows(first) {
  const asked = waitedFor();
  state.listHeld = false;   // asked because something may have changed, and only these rows are read
  let rows;
  perfMark("rows:request");
  const done = window.SalaLive?.reading?.("rows");
  try {
    let r = await first;
    if (!r || !r.ok) r = await apiFetch("api/chat/session?" + new URLSearchParams([...asked].map((n) => ["also", SalaHost.bare(n)])), { cache: "no-store", poll: true });
    if (!r.ok) throw new Error("HTTP " + r.status);
    rows = (await r.json()).sessions;
    if (!Array.isArray(rows)) throw new Error("not the rows");
    rows.forEach(SalaHost.row);
    perfMark("rows:response", { status: r.status });
  } catch (e) {
    perfMark("rows:error", { msg: String(e && e.message || e).slice(0, 120) });
    state.listRead = true;
    setConn("api", true);
    return Object.assign(new Set(), { failed: true });   // asked about nothing; the stream reads again (live.js)
  }
  setConn("api", false);
  sessionsRead(rows, asked);
  done?.();
  return asked;
}
// a read of the sessions is taken in. `asked`: the names a rows read asked about, the only ones besides the chat's it says anything of; null: `rows` is the whole list
function sessionsRead(rows, asked) {
  // the whole list replaces the map. A rows answer replaces what it speaks of, the chat session's row and the asked ones: another session's row, kept from an
  // earlier list, waits for the next list
  if (!asked) state.byName = new Map();
  else for (const [name, s] of state.byName) if (s.chat === true || asked.has(name)) state.byName.delete(name);
  for (const s of rows) state.byName.set(s.name, s);
  state.listRead = true;
  renderSidebar();
  chatSync();   // the open session may have gained or lost the chat flag
  nsOwnSeen(); sdOwnSeen();   // a session one of the two forms just queued may be in the list now
  perfMark("sessions:rendered", { count: state.byName.size });
  // a reply that arrived while the owner has this session open (and is looking at the page) is read as it lands
  if (state.selected && !document.hidden) markRead(state.selected);
  for (const [k, w] of waking) { if (asked && !asked.has(k)) continue; const t = state.byName.get(k); if (!isSleeping(t)) { waking.delete(k); w.state = "woke"; persistHeld(); } }   // it is awake (or gone): nothing left to follow
  settleHeld(asked);   // what was held for a session that is live now goes in
  movedAway.listed();
  SalaWaiting.tick();   // waiting messages: a sleeper's list from the server, and the shown session's buttons by its status now
  // keep the selection in step with the registry (a relaunched session gets a new pid)
  if (state.selected && (!asked || state.chatOpen || asked.has(state.selected))) {
    const s = state.byName.get(state.selected);
    if (isAway(s)) {   // no pid either: shown once, and opened again when it is here or its machine answers
      if (state.awayView !== s.name) selectSession(state.selected, { force: true });
    }
    else if (isSleeping(s)) {   // a sleeper has no pid: it is shown once, not reopened on every poll
      if (state.sleepView !== s.name) selectSession(state.selected, { force: true });
      else paintSleeping(s);
    }
    else if (s && (!state.current || s.pid !== state.current.pid)) selectSession(state.selected, { force: true });
    else if (s) { renameAsked.delete(s.name); updateHeader(s); }
    else if (state.current && state.current.name === state.selected) {   // open, and the list lost it: renamed, or gone
      state.current.ended = true; window.SalaQuestionCard?.sync(state.current);
      followRename(state.selected);
    }
  }
}
// The open session vanished from the list. In the chat view api/chat names the chat session's new name (chatMarks rebinds); a plain session is asked once, as a stale address is (askRef),
// and the page moves to the name it answers. renameAsked: the names asked while the list lacks them (a name is asked once per absence)
const renameAsked = new Set();
async function followRename(name) {
  if (state.chatOpen) { loadChatMarks(); return; }
  if (renameAsked.has(name)) return;
  renameAsked.add(name);
  let d = null;
  try { const r = await apiFetch("api/resolve/" + encodeURIComponent(name), { cache: "no-store" }); if (r.ok) d = await r.json(); } catch { /* the page stays as it is; the list shows the way */ }
  const to = renamedTo(d, name);
  const there = SalaHost.hostOf(name), moved = to && there ? `${to}@${there}` : to;
  if (state.selected !== name || !moved || !state.byName.get(moved)) return;   // the owner moved on, or the list does not hold the new name yet
  navWrite(nav.cur, "#s=" + encodeURIComponent(moved), false);
  selectSession(moved, { force: true });
  carryDraft(name, moved);
}

// background agents and Slack agents (the owner talks to a Slack agent in Slack: its payload carries surface "slack") work out of the
// owner's sight: hidden unless the toggle is on (or one is selected). A sleeping session is hidden the same way, by its own toggle
// ("Show sleeping sessions", the `showSleeping` pref): the open one stays, so it never vanishes under the owner, and a project whose
// sessions all sleep leaves the list with them (renderSidebar drops a group with nothing to show). The Overview lists every session.
const HIDDEN_ROLES = new Set(["back"]);
const hiddenFromList = (s) => HIDDEN_ROLES.has(s.role) || s.surface === "slack";
const visibleSessions = (g, p = state.prefs) => {
  // the chat session's own row is never here while its entry exists (the open one included): the entry stands for it
  const shown = sleepersKept(orderedSessions(g).filter((s) => !isChatRow(s) && (p.showAll || !hiddenFromList(s) || s.name === state.selected)), state.selected, p.showSleeping);
  return p.unreadOnly ? unreadKept(shown, state.selected) : shown;   // "Unread only": the Unread entry, below
};

/* ---------- the unread reply count (which replaced the "New" chip) ----------
   A front agent's row carries a filled orange count at its right end: the replies it has written since the owner last opened it.
   Each turn that ended in a reply adds one; a turn still running does not count yet. A folded project or scope header carries
   the total of the sessions inside. Above 9 it reads 9+. The server counts (unread.py: front agents only, from the transcript,
   after the read marker kept in state_dir/read-state.json, so the phone and the desktop agree, at most 10 a session) and
   sends `unread_count` with every session. The open session never shows one: opening it, and any reply that lands while it
   is open and the page is in view, moves its marker up to its latest reply (POST api/read; the server takes the time from the
   transcript). Background agents and Slack agents never get a count (the server sends them 0).

   The Unread entry under Overview shows the total of those counts and, tapped, turns the "Unread only" filter on (tap again: off): the
   list then holds only the agents with an unread reply, under their project and scope headings, plus the open one until the owner
   leaves it. Headings read as open while it is on (the saved fold list is not touched, so the folds come back when it is off), and a
   list with nothing unread says "Nothing unread". Background agents have no count, so they are not in it. The choice is the
   `unreadOnly` pref, kept like "Show all sessions" (one setting for the phone and the desktop). */
const UNREAD_SHOWN_MAX = 9;
const unreadOf = (s) => unreadOfSession(s, state.selected);   // shared.js, which the tests also run in node
const unreadChip = (n, label) => el("span", { class: "ucount", role: "img", "aria-label": label, title: label, text: n > UNREAD_SHOWN_MAX ? UNREAD_SHOWN_MAX + "+" : String(n) });
const unreadLabel = (n, where) => {
  const what = n > UNREAD_SHOWN_MAX ? tl("app.unread.more", { max: UNREAD_SHOWN_MAX }) : tl("app.unread.count", { n });
  return where ? tl("app.unread.in", { what, where }) : what;
};
const marking = new Set();
// `force` is for opening and leaving a session: the local count only reflects the last 10 s poll, so a reply that
// landed since is not in it, and skipping the post would leave that reply counted after the owner read it. The server never
// moves a marker down, so the extra call is harmless. The poll-driven call stays guarded by the count (no post every 10 s).
function markRead(name, { force = false } = {}) {
  const s = name && state.byName.get(name);
  if (!s || isSleeping(s) || (!force && !s.unread) || marking.has(name)) return;   // a sleeper has no live conversation to read
  const was = { unread: !!s.unread, count: s.unread_count };
  s.unread = false; s.unread_count = 0;  // at once, so the count does not wait for the next poll; the server moves the marker
  marking.add(name);
  apiFetch(SalaHost.on("api/read", s.host), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: SalaHost.bare(name) }) })
    .catch(() => { s.unread = was.unread; s.unread_count = was.count; })   // not saved: the next poll tells the truth
    .finally(() => { marking.delete(name); renderSidebar(); });
}

// the Unread entry (index.html #side-unread): the total of the counts, and whether the filter is on; renderSidebar draws it, and every change of a count passes through that
function paintUnreadEntry() {
  const b = $("#side-unread"), on = !!state.prefs.unreadOnly;
  b.classList.toggle("selected", on);
  b.setAttribute("aria-pressed", String(on));
  b.querySelector(".label").textContent = tl(on ? "app.unread.only" : "ui.side.unread");
  b.title = tl(on ? "app.unread.tipOn" : "ui.side.unreadTip");
  const n = unreadTotal(unreadSessions(), state.selected), old = b.querySelector(".ucount");   // the chat session's count is the entry's, not this total's
  if (old) old.remove();
  if (n) b.append(unreadChip(n, unreadLabel(n, tl("app.unread.allAgents"))));
}
$("#side-unread").addEventListener("click", () => { savePrefs({ unreadOnly: !state.prefs.unreadOnly }); renderSidebar(); });

// the sessions of one project in the owner's saved order (api/prefs sessionOrder, a flat list): a session not in it (new, or never
// moved) follows the saved ones in the order the server gave; keys not live now are ignored. A session is keyed by sala's
// permanent id for the agent (agentId: it outlives a rename, a recycle and a /clear), and by its name when it has none (a run
// sala keeps no record of). Lists saved before the ids hold names: migrateSessionOrder turns them into ids on the first load.
const sessKey = (s) => s.agentId || s.name;
const orderedSessions = (g) => inOrder(g.sessions, state.prefs.sessionOrder, sessKey);
const liveSessions = () => state.scopes.flatMap((sc) => sc.groups.flatMap((g) => g.sessions));
// a list saved by names read as ids: an old entry is the agent that has the name now, else had it (a rename); a name nothing live
// matches stays as it was
function sessionOrderAsIds(saved) {
  const all = liveSessions();
  const live = new Set(all.map(sessKey));
  const byName = new Map();
  for (const s of all) if (s.agentId) byName.set(s.name, s.agentId);
  const names = new Set(all.map((s) => s.name));
  for (const s of all) for (const a of s.aliases || []) if (s.agentId && !names.has(a) && !byName.has(a)) byName.set(a, s.agentId);
  return [...new Set(saved.map((k) => (live.has(k) ? k : byName.get(k) || k)))];
}
let migratingOrder = false;
async function migrateSessionOrder() {   // once: from here the list holds ids
  const saved = state.prefs.sessionOrder || [];
  const out = sessionOrderAsIds(saved);
  if (migratingOrder || (out.length === saved.length && out.every((k, i) => k === saved[i]))) return;
  migratingOrder = true;
  try { await saveList("sessionOrder", sessionOrderAsIds); } finally { migratingOrder = false; }
}
// the list after a drag inside one project: only that project's agents are written (the visible ones, in their new order, take the
// visible slots, hidden ones keep theirs); every other entry stays as the list had it. Entries of agents that ended are kept (a
// returning one finds its place) but at most 100, and never at the cost of a live one or past the 500 the server takes
function sessionOrderWith(cur, g, visibleNew) {
  const base = inOrder(g.sessions, cur, sessKey).map(sessKey);
  const inGroup = new Set(base);
  const vis = visibleNew.filter((k) => inGroup.has(k));
  const visSet = new Set(vis);
  let i = 0;
  const grp = base.map((k) => (visSet.has(k) ? vis[i++] : k));
  const rest = cur.filter((k) => !inGroup.has(k));
  const live = new Set(liveSessions().map(sessKey));
  let extra = Math.max(rest.length + grp.length - 500, rest.filter((k) => !live.has(k)).length - 100, 0);
  for (let j = rest.length - 1; j >= 0 && extra > 0; j--) if (!live.has(rest[j])) { rest.splice(j, 1); extra--; }
  return [...rest, ...grp];
}
const orderedScopes = () => inOrder(state.scopes, state.prefs.scopeOrder);
const orderedGroups = (sc) => inOrder(sc.groups, state.prefs.groupOrder);
const isCollapsed = (k) => (state.prefs.collapsed || []).includes(k);
const isFolded = (k) => !state.prefs.unreadOnly && isCollapsed(k);   // while the filter is on every heading reads as open
function toggleCollapsed(k) {
  if (state.prefs.unreadOnly) return;   // a fold now would change the saved list with nothing to show for it
  saveList("collapsed", (cur) => (cur.includes(k) ? cur.filter((x) => x !== k) : [...cur, k]));
  renderSidebar();
}

// a drawn chevron (a text glyph like ⌄ sits on the baseline and never centres): points right when folded, down when open
function chevron(collapsed) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 16 16"); svg.setAttribute("class", "chev" + (collapsed ? " folded" : "")); svg.setAttribute("aria-hidden", "true");
  const p = document.createElementNS(ns, "path");
  p.setAttribute("d", "M4 6l4 4 4-4"); p.setAttribute("fill", "none"); p.setAttribute("stroke", "currentColor");
  p.setAttribute("stroke-width", "1.6"); p.setAttribute("stroke-linecap", "round"); p.setAttribute("stroke-linejoin", "round");
  svg.append(p);
  return svg;
}

// a scope or project header: click (no movement) collapses, drag reorders; a collapsed one shows a busy dot
function header(cls, ckey, title, tip, collapsed, sessions) {
  const busy = collapsed && sessions.some((s) => s.status === "busy");
  const sel = collapsed && sessions.some((s) => s.name === state.selected);
  const h = el("div", { class: cls + (sel ? " has-selected" : ""), title: tl(state.prefs.unreadOnly ? "app.grp.tipOpen" : "app.grp.tipFold", { tip }),
                        role: "button", tabindex: "0", "aria-expanded": String(!collapsed), "data-ckey": ckey },
    el("span", { class: "t", text: title }),
    chevron(collapsed),  // right after the label, like claude.ai
    busy ? el("span", { class: "dot busy", title: tl("app.grp.busy") }) : null,
    collapsed ? (() => { const n = sessions.reduce((t, x) => t + unreadOf(x), 0); return n ? unreadChip(n, unreadLabel(n, title)) : null; })() : null,
    el("span", { class: "handle", "aria-hidden": "true", text: "⋮⋮" }));
  h.addEventListener("pointerdown", (e) => dragStart(e, h));
  // on touch there is no drag (a swipe scrolls the list), so a tap folds through click, which a scroll never fires
  h.addEventListener("click", () => { if (h.dataset.tap) { delete h.dataset.tap; toggleCollapsed(ckey); } });
  h.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleCollapsed(ckey); } });
  return h;
}
function sessRow(s) {
  // a real link, so Ctrl/Cmd/middle-click and "open in new tab" work; a plain click is sala's own (go)
  return el("a", {
    class: "sess" + (s.name === state.selected ? " selected" : ""),
    href: viewHref("#s=" + encodeURIComponent(s.name), "s/" + encodeURIComponent(s.name)),
    title: `${SalaHost.bare(s.name)}${s.host ? " · " + SalaHost.tag(s.host) : ""} · `
      + `${s.movedTo ? tl("ov.row.inOwnVm") : s.unreachable ? tl("app.unreachable.tag") : s.status}`
      + `${isSleeping(s) && !s.movedTo && sleptAt(s.sleeping)
        ? " · " + tl("app.sleeping.since", { when: sleptAt(s.sleeping) }) : ""}`
      + `${s.role ? " · " + s.role : ""}`
      + `${s.parkedJob ? " · " + tl("app.sess.bgJob", { job: s.parkedJob }) : ""}`,
    "data-key": s.name, "data-okey": sessKey(s), draggable: "false",
    onclick: (e) => { if (!(e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0)) setDrawer(false); },  // hidden now; its history entry goes with the navigation (go)
    // a press that moves reorders it within its project; one that does not is the link's click
    onpointerdown: (e) => dragStart(e, e.currentTarget),
  }, el("span", { class: "dot " + dotClass(s.status) }), el("span", { class: "label", text: SalaHost.bare(s.name) }),
     s.host ? el("span", { class: "hosttag", text: SalaHost.tag(s.host) }) : null,
     s.unreachable ? el("span", { class: "slp", text: tl("app.unreachable.tag") })
       : isSleeping(s)
         ? el("span", { class: "slp", text: s.movedTo ? tl("ov.row.inOwnVm") : tl("app.sleeping.tag") }) : null,
     s.role && s.role !== "front" ? el("span", { class: "role", text: s.role }) : null,
     rowMenuBtn(s), (() => { const n = unreadOf(s); return n ? unreadChip(n, unreadLabel(n, s.name)) : null; })());  // the ⋯ sits left of the count: the count stays at the row's far right, hovered or not
}

/* ---------- a session row's ⋯ menu (Fork lives here, not in the header, whose fold is measured to the pixel) ----------
   The ⋯ at the end of a row, left of the item count (on hover or focus, and always on the open session's row; on a touch screen only there, since
   nothing hovers) opens a small menu under it. Its one entry now is Fork: a link to /side?from:<name>, which opens the Quick
   session form with the fork of that session filled in (the same form and queue as the deep link; nothing is started until
   Start quick session is pressed there). A row gets the ⋯ only when something can be done with it: a fork continues the
   conversation of a live claude (lib/spawn.sh side_origin: a tmux session with one in it), so a session with no tmux pane (the
   sdk lane's, which has no transcript to continue) has none. A quick session itself can be forked, as lib/spawn.sh allows
   (the new name is cut at the earlier -side-). */
const canFork = (s) => !!(s && !s.host && s.tmuxSession && s.lane !== "sdk");
const rowMenuItems = (s) => [canFork(s) ? { label: tl("app.sess.fork"), hint: tl("app.sess.forkHint"), href: viewHref("#side=from:" + encodeURIComponent(s.name), "side?from:" + encodeURIComponent(s.name)) } : null].filter(Boolean);
let rowMenu = null;  // {name, node}
function rowMenuBtn(s) {
  if (!rowMenuItems(s).length) return null;
  const b = el("span", { class: "sess-more", role: "button", tabindex: "0", "aria-haspopup": "menu", "aria-expanded": String(!!rowMenu && rowMenu.name === s.name),
                         "aria-label": tl("app.sess.actions", { name: s.name }), title: tl("app.sess.forkTip"), text: "⋯" });
  const open_ = (e) => { e.preventDefault(); e.stopPropagation(); if (rowMenu && rowMenu.name === s.name) closeRowMenu(true); else openRowMenu(s, b, e.type === "keydown"); };
  b.addEventListener("pointerdown", (e) => e.stopPropagation());  // not the start of a drag-reorder
  b.addEventListener("click", open_);
  b.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " " || e.key === "ArrowDown") open_(e); });
  return b;
}
function closeRowMenu(refocus) {
  if (!rowMenu) return;
  const { name, node } = rowMenu;
  rowMenu = null;
  node.remove();
  document.removeEventListener("pointerdown", rowMenuOutside, true);
  document.removeEventListener("keydown", rowMenuKey, true);
  window.removeEventListener("resize", closeRowMenu);
  $("#session-list").removeEventListener("scroll", closeRowMenu);
  const b = rowButton(name);
  // the focus goes back first: while its menu is open the button is shown, and a hidden button cannot take focus
  if (b) { if (refocus === true) b.focus({ preventScroll: true }); b.setAttribute("aria-expanded", "false"); }
  queueMicrotask(syncPopups);   // the menu is out of the page: its history entry goes too, whether or not its row is still there
}
const rowButton = (name) => [...document.querySelectorAll("#session-list .sess")].find((r) => r.dataset.key === name)?.querySelector(".sess-more") || null;
const rowMenuOutside = (e) => { if (rowMenu && !rowMenu.node.contains(e.target) && !e.target.closest?.(".sess-more")) closeRowMenu(); };
function rowMenuKey(e) {
  if (!rowMenu) return;
  const items = [...rowMenu.node.querySelectorAll("[role=menuitem]")], i = items.indexOf(document.activeElement);
  if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeRowMenu(true); }
  else if (e.key === "ArrowDown") { e.preventDefault(); items[(i + 1) % items.length].focus(); }
  else if (e.key === "ArrowUp") { e.preventDefault(); items[(i - 1 + items.length) % items.length].focus(); }
  else if (e.key === "Tab") closeRowMenu();
}
function openRowMenu(s, btn, byKey) {
  closeRowMenu();
  const node = el("div", { class: "row-menu", role: "menu", "aria-label": tl("app.sess.actions", { name: s.name }) },
    ...rowMenuItems(s).map((it) => el("a", { class: "row-menu-item", role: "menuitem", href: it.href, title: it.hint,
      onclick: () => { closeRowMenu(); setDrawer(false); } }, el("span", { text: it.label }), el("span", { class: "hint", text: it.hint }))));
  document.body.append(node);
  rowMenu = { name: s.name, node };
  btn.setAttribute("aria-expanded", "true");
  const r = btn.getBoundingClientRect(), w = node.getBoundingClientRect();
  node.style.top = Math.min(r.bottom + 4, innerHeight - w.height - 8) + "px";
  node.style.left = Math.max(8, Math.min(r.right - w.width, innerWidth - w.width - 8)) + "px";
  document.addEventListener("pointerdown", rowMenuOutside, true);
  document.addEventListener("keydown", rowMenuKey, true);
  window.addEventListener("resize", closeRowMenu);
  $("#session-list").addEventListener("scroll", closeRowMenu);
  if (byKey) node.querySelector("[role=menuitem]").focus();
}

let sidebarDirty = false;
function renderSidebar() {
  if (drag) { sidebarDirty = true; return; }  // never redraw under a drag; the drop redraws
  sidebarDirty = false;
  // the v3 sidebar (v3-rail.js) lists no session: its paint() keeps the unread count, the screens' marks and the bar's label in step with state.byName
  if (window.SalaV3Rail) { SalaV3Rail.paint(); overview.regroup(); markSessionsPainted(); return; }   // v3-rail.js is loaded with the page, and it answers for the drawing
  const nav = $("#session-list");
  const keepTop = nav.scrollTop;
  nav.replaceChildren();
  for (const sc of orderedScopes()) {
    const groups = orderedGroups(sc).map((g) => ({ g, shown: visibleSessions(g) })).filter((x) => x.shown.length);
    if (!groups.length) continue;
    const sKey = "scope:" + sc.key;
    const folded = isFolded(sKey);
    const all = groups.flatMap((x) => x.shown);
    const body = el("div", { class: "scope-body" });
    if (folded) {
      const sel = all.find((s) => s.name === state.selected);  // a folded scope still shows the open session
      if (sel) body.append(sessRow(sel));
    } else if (sc.flat) {
      for (const s of groups[0].shown) body.append(sessRow(s));
    } else {
      for (const { g, shown } of groups) {
        const c = isFolded(g.key);
        const box = el("div", { class: "group", "data-key": g.key }, header("group-title", g.key, g.title, g.key, c, shown));
        for (const s of c ? shown.filter((x) => x.name === state.selected) : shown) box.append(sessRow(s));
        body.append(box);
      }
    }
    nav.append(el("div", { class: "scope" + (sc.flat ? " flat" : ""), "data-key": sc.key },
      header("scope-title", sKey, sc.title, sc.flat ? tl("app.scope.noProject") : tl("app.scope.tip", { key: sc.key }), folded, all), body));
  }
  // the filter on and nothing unread (the open agent, if any, is the one row above): the line says so
  if (state.prefs.unreadOnly && !unreadTotal(unreadSessions(), state.selected)) nav.append(el("div", { class: "empty", role: "status", text: tl("app.unread.none") }));
  else if (!nav.children.length) nav.append(el("div", { class: "empty", text: tl("app.sess.none") }));
  nav.scrollTop = keepTop;
  paintUnreadEntry();
  paintChatEntry();
  if (rowMenu && !rowButton(rowMenu.name)) closeRowMenu();  // its session is gone (or folded away): the menu goes with it
  markSessionsPainted();
}
let listPainted = false;
function markSessionsPainted() {
  if (!listPainted) {  // the first paint of the list: after the next frame has been drawn (timing, above)
    listPainted = true;
    requestAnimationFrame(() => requestAnimationFrame(() => perfMark("sessions:painted", { count: state.byName.size })));
  }
}
const dotClass = (st) => (["busy", "idle", "shell", "waiting", "sleeping"].includes(st) ? st : "");
// a sleeping session (sala ended its claude on purpose, its pane stays): the server lists it with `sleeping` (the time it went to sleep) and pid 0
const isSleeping = (s) => !!s && s.sleeping !== undefined;
const waking = new Map();   // the sleepers the page is waking: name -> { state: asking | queued | failed | late, op, why, since }

/* ---------- drag-reorder of scopes and of projects within their scope (pointer events: mouse and touch) ---------- */
// The dragged item follows the pointer by a transform and a line marks where it will land; the DOM changes only on
// drop, because moving the captured element mid-drag would drop the pointer capture. A press without movement is a
// click, which folds or unfolds the header instead.
let drag = null;  // {head, box, list, sel, level, nav, id, y0, y, scroll0, line, before, started}
const DRAG_THRESHOLD = 5;

function dragStart(e, head) {
  const isSess = head.classList.contains("sess");
  if (e.pointerType === "touch") { if (!isSess) head.dataset.tap = "1"; return; }  // reorder with a mouse or pen only (a touch on a session is just its link)
  if (drag || (e.pointerType === "mouse" && e.button !== 0)) return;
  const nav = $("#session-list");
  const level = isSess ? "session" : head.classList.contains("scope-title") ? "scope" : "group";
  // a session row is its own box, inside its project's group, and only that group's rows are its siblings: no drop elsewhere
  const box = isSess ? head : head.parentElement;
  drag = { head, box, list: box.parentElement, sel: level === "scope" ? ".scope" : level === "group" ? ".group" : ".sess", level, nav,
           id: e.pointerId, y0: e.clientY, y: e.clientY, scroll0: nav.scrollTop, line: null, before: undefined, started: false };
  try { head.setPointerCapture(e.pointerId); } catch { /* pointer already gone */ }
  head.addEventListener("pointermove", dragMove);
  head.addEventListener("pointerup", dragEnd);
  head.addEventListener("pointercancel", dragCancel);
  head.addEventListener("lostpointercapture", dragCancel);
}
function dragMove(e) {
  if (!drag || e.pointerId !== drag.id) return;
  drag.y = e.clientY;
  if (!drag.started) {
    if (Math.abs(drag.y - drag.y0) < DRAG_THRESHOLD) return;  // a tap or click stays a tap
    drag.started = true;
    drag.box.classList.add("dragging");
    document.body.classList.add("reordering");
    drag.line = el("div", { class: "drop-line", "aria-hidden": "true" });
    const nr = drag.nav.getBoundingClientRect();
    drag.line.style.left = Math.max(8, drag.list.getBoundingClientRect().left - nr.left) + "px";
    drag.nav.append(drag.line);
    requestAnimationFrame(dragTick);
  }
  e.preventDefault();
  dragPlace();
}
const siblingsOf = (d) => [...d.list.querySelectorAll(`:scope > ${d.sel}`)];
const nextItem = (d) => { const xs = siblingsOf(d); return xs[xs.indexOf(d.box) + 1] || null; };
function dragPlace() {
  const d = drag;
  d.box.style.transform = `translateY(${d.y - d.y0 + d.nav.scrollTop - d.scroll0}px)`;
  const others = siblingsOf(d).filter((g) => g !== d.box);
  const before = others.find((g) => { const r = g.getBoundingClientRect(); return d.y < r.top + r.height / 2; }) || null;
  d.before = before;
  const moved = before !== nextItem(d);
  d.line.hidden = !moved;
  if (moved) {
    const nr = d.nav.getBoundingClientRect();
    const last = others[others.length - 1];
    const at = before ? before.getBoundingClientRect().top - 4 : (last ? last.getBoundingClientRect().bottom + 2 : nr.top);
    d.line.style.top = (at - nr.top + d.nav.scrollTop) + "px";
  }
}
function dragTick() {  // scroll the list while the pointer is near its top or bottom edge
  if (!drag || !drag.started) return;
  const r = drag.nav.getBoundingClientRect();
  const edge = 36;
  const v = drag.y < r.top + edge ? -Math.ceil((r.top + edge - drag.y) / 4) : drag.y > r.bottom - edge ? Math.ceil((drag.y - r.bottom + edge) / 4) : 0;
  if (v) { drag.nav.scrollTop += v; dragPlace(); }
  requestAnimationFrame(dragTick);
}
function dragFinish() {
  const d = drag;
  drag = null;
  d.head.removeEventListener("pointermove", dragMove);
  d.head.removeEventListener("pointerup", dragEnd);
  d.head.removeEventListener("pointercancel", dragCancel);
  d.head.removeEventListener("lostpointercapture", dragCancel);
  try { d.head.releasePointerCapture(d.id); } catch { /* released */ }
  d.box.classList.remove("dragging");
  d.box.style.transform = "";
  if (d.line) d.line.remove();
  document.body.classList.remove("reordering");
  return d;
}
function dragEnd(e) {
  if (!drag || e.pointerId !== drag.id) return;
  const d = dragFinish();
  if (!d.started) { if (d.level !== "session") toggleCollapsed(d.head.dataset.ckey); return; }  // a press on a session that never moved is its link's click
  if (d.level === "session") {  // the row was dragged: the click that follows the release must not open it
    const swallow = (ev) => { ev.preventDefault(); ev.stopPropagation(); };
    window.addEventListener("click", swallow, { capture: true, once: true });
    setTimeout(() => window.removeEventListener("click", swallow, { capture: true }), 100);
  }
  if (d.before !== undefined && d.before !== nextItem(d)) {
    d.list.insertBefore(d.box, d.before);
    const keys = siblingsOf(d).map((x) => (d.level === "session" ? x.dataset.okey : x.dataset.key));
    if (d.level === "scope") {
      saveList("scopeOrder", (cur) => mergeOrder(keys, inOrder(state.scopes, cur).map((x) => x.key), cur));
    } else if (d.level === "session") {
      const name = d.box.dataset.key;
      const g = state.scopes.flatMap((sc) => sc.groups).find((x) => x.sessions.some((s) => s.name === name));
      if (g) saveList("sessionOrder", (cur) => sessionOrderWith(cur, g, keys));
    } else {
      saveList("groupOrder", (cur) => mergeOrder(keys, orderedScopes().flatMap((sc) => inOrder(sc.groups, cur).map((g) => g.key)), cur));
    }
  }
  renderSidebar();
}
function dragCancel(e) {
  if (!drag || (e.pointerId != null && e.pointerId !== drag.id)) return;
  dragFinish();
  renderSidebar();  // put everything back where the saved order says
}
// The new full order: the moved visible entries take the visible entries' slots, everything else (hidden groups,
// other scopes' projects) keeps its slot, and saved entries that are gone now stay after the entry they followed
// (they may come back).
function mergeOrder(visibleNew, full, saved, maxStale = Infinity) {
  const vis = visibleNew.filter((k) => full.includes(k));
  const visSet = new Set(vis);
  let i = 0;
  const order = full.map((k) => (visSet.has(k) ? vis[i++] : k));
  const present = new Set(order);
  const after = new Map();
  let prev = null;
  for (const k of saved || []) {
    if (present.has(k)) prev = k;
    else { if (!after.has(prev)) after.set(prev, []); after.get(prev).push(k); }
  }
  const out = [...(after.get(null) || [])];
  for (const k of order) out.push(k, ...(after.get(k) || []));
  // names that are no longer live are kept so a returning one finds its place, but they never push a live one out: more than
  // maxStale of them, or more entries than the server takes (500), and the stale ones go first, from the end
  const live = new Set(full);
  let extra = Math.max(out.length - 500, out.filter((k) => !live.has(k)).length - maxStale, 0);
  for (let i = out.length - 1; i >= 0 && extra > 0; i--) if (!live.has(out[i])) { out.splice(i, 1); extra--; }
  return out.slice(0, 500);
}

// the tab title is the app's: re-assert it if anything (e.g. the framed
// terminal) changes it
// every view's title is made here: its own name, then the app's (app.tab.title), or on stackshot's address (the <html>'s data-title-end) its name, its board's
// for a board page, then that ending; the served page carries its own already (pagetitle.py says the same words), so until a view names itself the tab
// keeps it
const TITLE_END = document.documentElement.dataset.titleEnd || "", HOME_BOARD = document.documentElement.dataset.homeBoard || "";
let wantTitle = document.title, titled = false;
function setTitle(page, board = "") {   // page "": a name not known yet
  titled = true;
  if (!TITLE_END) wantTitle = page ? tl("app.tab.title", { page }) : "sala";
  else if (!page) wantTitle = "stackshot";
  else wantTitle = page.endsWith(TITLE_END) ? page : [page, board].filter(Boolean).join(" - ") + TITLE_END;   // a framed page of stackshot's has said it all
  document.title = wantTitle;
}
new MutationObserver(() => { if (document.title !== wantTitle) document.title = wantTitle; })
  .observe(document.querySelector("title"), { childList: true, characterData: true, subtree: true });

/* ---------- header: the name first, the rest folds into the ⋯ menu ----------
   The title bar holds the session name, centred in the bar, and, in one cluster at its right end (#top-end,
   "lighter view"), the status badge (#top-status: working / needs input), Reload as an icon and the ⋯
   button. Role, lane and the tmux name (the session's static facts) and Chat / Terminal are in the ⋯ menu (#top-tools),
   always: the "Session" section (#top-session) and the "View" section (the switch, then the thinking toggle). The bar is a
   grid with two equal side tracks, each at least the cluster's width (and the toggle's room at the left), so the name is
   centred on the bar's full width (on a phone as well) and has what is left between the tracks; it is
   cut with an ellipsis, never moved, when it does not fit. nameFits() below measures that layout as it is.
   The name is the one thing that never gives way while anything else is still in the bar (on a desktop window of ~1000 px
   the name matters more than the icons, which fold into the menu as on a phone). So nothing is
   decided by a breakpoint: on every resize of the header, and whenever the name, the badge or the fonts change, everything
   goes back into the bar, and items leave it for the ⋯ menu in FOLD order, one at a time, until the name has its full
   width. FOLD: the Shell button first, then Reload
   (on a desktop the browser has its own; the item is there for the installed app), then the status badge, last because it is
   the dynamic fact worth seeing (it is also the dot beside the name and the row in the sidebar). The elements move (one Shell button, one Reload, one status badge), so their listeners go with them, and a folded
   Shell is the same button: the same click handler and the same aria-expanded, which setShell keeps. A folded Shell and
   Reload become rows with their word, the badge a row of the Session section. Where the menu is not there (the Overview and the
   New session page hide the ⋯ button and its menu) the Shell button stays in the bar: a button folded into a hidden menu would be
   out of reach. */
const titleBar = { name: $("#title .name"), status: $("#top-status"), session: $("#top-session"), reload: $("#menu-reload"), shell: $("#shell-btn") };
const FOLD = [titleBar.shell, titleBar.reload, titleBar.status];  // the tabs and the thinking toggle are not in it: always in the menu
let headerFolded = 0;  // how many of FOLD are in the menu (tests read it)
// the name's full width against the width the bar leaves it: a flex: none probe for the former (one layout), so the
// answer is exact where scrollWidth and clientWidth, both rounded, would miss an overflow under a pixel
function nameFits() {
  // the side tracks of the title grid are equal (style.css #title): each is at least the cluster's width, so the name is
  // centred on the bar and has what is left between them. The cluster is measured at its own width (--cl cleared first)
  const title = $("#title");
  title.style.setProperty("--cl", "0px");
  title.style.setProperty("--cl", $("#top-end").getBoundingClientRect().width + "px");
  const n = titleBar.name;
  let want;
  n.style.flex = "none";
  try { want = n.getBoundingClientRect().width; } finally { n.style.flex = ""; }
  // under 400 px the name is left-aligned and has more room than the centred one (style.css), but the fold keeps
  // its decisions: it is measured on the centred grid (`fold-centred`, set and cleared inside this call, so nothing is painted
  // with it), and the same items stay in the bar as before; the name's extra room is not given back to Shell, Reload or the badge.
  // The class comes off in a finally: a measure that threw with it on would leave the bar on the centred grid, the name centred
  // and cut, until the next layout
  title.classList.add("fold-centred");
  try { return n.getBoundingClientRect().width >= want - 0.01; } finally { title.classList.remove("fold-centred"); }
}
function layoutHeader() {
  if (document.documentElement.dataset.ui === "v3") return;   // the page has no header: v3-bar.js moved Reload and the menu into its bar, and nothing folds there
  const end = $("#top-end"), menu = $("#top-tools"), btn = $("#top-menu-btn");
  // everything back into the bar first (no paint happens in between), then fold until the name fits; the ⋯ button is
  // always in the bar and takes its room before the fold is measured
  // a node is moved only when it is not already where it belongs: re-parenting a node blurs it, so a focused Shell button
  // (or Reload) in the bar would lose its focus on every layout; one that did get moved (folded and put back) gets it back
  const focused = document.activeElement;
  const place = (node, before) => { if (node.parentNode !== end || node.nextSibling !== before) end.insertBefore(node, before); };
  place(titleBar.shell, btn);   // its place in the markup: after Reload, before the ⋯ button (style.css draws it after the button)
  place(titleBar.reload, titleBar.shell);
  place(titleBar.status, titleBar.reload);
  headerFolded = 0;
  const menuGone = getComputedStyle(btn).display === "none";   // the Overview and the New session page have no ⋯ menu
  if (!nameFits()) {
    for (const el of FOLD) {
      if (el === titleBar.shell && menuGone) continue;
      (el === titleBar.status ? titleBar.session : menu).append(el);
      headerFolded++;
      if (nameFits()) break;
    }
  }
  if (focused && focused !== document.body && document.activeElement !== focused && FOLD.includes(focused)) {
    try { focused.focus({ preventScroll: true }); } catch { /* not focusable where it is now (a closed menu) */ }
  }
}
new ResizeObserver(layoutHeader).observe($("#shell-top"));  // also fires once on observe: the first layout
new ResizeObserver(layoutHeader).observe($("#top-end"));  // the cluster grew or shrank (the badge changed): the side tracks follow
if (document.fonts) { document.fonts.ready.then(layoutHeader); document.fonts.addEventListener("loadingdone", layoutHeader); }  // a web font changes the widths

// the header's badges are empty where no session is open (the overview, the new-session page, nothing chosen)
function clearHeaderBadges() { titleBar.status.textContent = ""; titleBar.session.querySelectorAll(".srow").forEach((r) => r.remove()); }
// one row of the menu's Session section: the word, then the badge in its colours
function sessionRow(label, pill) { return el("div", { class: "srow" }, el("span", { class: "k", text: label }), pill); }

function updateHeader(s) {
  state.current = s;
  $("#title .dot").className = "dot " + dotClass(s.status);
  $("#title .dot").title = s.status || "";
  // the open session IS the chat session (isChatRow): the header's name and the tab's title say the label the sidebar's entry shows, and the real name is
  // the name's tooltip (a span inside it, which the next write of the name's text removes). Any other session: its name, no tooltip. Written once: the real name
  // is never on the page ahead of the label
  const shown = shownName(s.name, s);
  if (s.host) $("#title .name").replaceChildren(shown, el("span", { class: "hosttag", text: SalaHost.tag(s.host) }));
  else if (shown === s.name) $("#title .name").textContent = s.name;
  else $("#title .name").replaceChildren(el("span", { title: s.name, text: shown }));
  // the bar keeps the dynamic badge only (working / needs input); the menu's Session section has the static facts: its
  // role, its lane, and the tmux name only when it differs (the session name already says scope and project). The status
  // badge may sit in that section's row list (folded), so the rows are replaced, not the whole list
  titleBar.status.replaceChildren(...[
    s.status === "busy" ? el("span", { class: "pill busy", text: tl("app.hdr.working") }) : null,
    s.status === "waiting" ? el("span", { class: "pill waiting", text: tl("app.hdr.needsInput") }) : null].filter(Boolean));  // replaceChildren(null) would print "null"
  titleBar.session.querySelectorAll(".srow").forEach((r) => r.remove());
  titleBar.session.prepend(...[
    s.role ? sessionRow(tl("common.role"), el("span", { class: "pill role-" + s.role, text: s.role })) : null,
    s.lane ? sessionRow(tl("common.lane"), el("span", { class: "pill lane-" + laneNorm(s.lane), title: tl("app.hdr.laneTip"), text: laneLabel(s.lane) })) : null,
    s.tmuxSession && s.tmuxSession !== SalaHost.bare(s.name) ? sessionRow("tmux", el("span", { class: "pill mono", title: tl("app.hdr.tmuxTip"), text: s.tmuxSession })) : null].filter(Boolean));
  setTitle(shown);
  if (window.SalaV3Rail && SalaV3Rail.pill) SalaV3Rail.pill(sessKey(s), shown, s.name);   // the floating pill on a phone: an avatar (the session's picture, else a colour from its id) and the name
  layoutHeader();
  updateInflight();
}
// in flight: a small spinner while the session works, as claude.ai shows: under what has reached Claude, above what still waits
function placeInflight() {
  const chat = $("#chat"), n = chat.querySelector(":scope > .inflight");
  const first = n && chat.querySelector(":scope > .cl-mark, :scope > .msg.waiting");   // .cl-mark: the dedicated chat's own mark, which this hidden one stays above
  if (n && n.nextElementSibling !== first) chat.insertBefore(n, first);   // neither: at the end
}
// a bubble goes to its side of the spinner: a waiting one to the bottom, any other above the spinner. Both stay above a running command's
// block and the question card
function placeBubble(node) {
  const chat = $("#chat");
  const under = node.classList.contains("waiting") ? ":scope > .live-bang, :scope > .q-card" : ":scope > .inflight, :scope > .live-bang, :scope > .q-card";
  chat.insertBefore(node, chat.querySelector(under));
  placeInflight();
}
function updateInflight() {
  const chat = $("#chat");
  if (window.SalaQuestionCard) SalaQuestionCard.sync(ahead.active ? null : state.current);   // the card of a question the session waits on (dialogcard.js)
  if (window.SalaLoginCard) SalaLoginCard.sync(ahead.active || state.loginCard === false ? null : state.current);   // the login card of a session on the sign-in screen (logincard.js; the server answers none while SALA_LOGIN_CARD is off)
  if (window.SalaUsageCard) SalaUsageCard.sync(ahead.active || state.usageCard === false ? null : state.current);   // the usage card of a session stopped on its usage limit (usagecard.js; the server answers none while SALA_USAGE_CARD is off)
  let n = chat.querySelector(":scope > .inflight");
  if (!(state.current && state.current.status === "busy") || ahead.active) { if (n) n.remove(); return; }   // far back: it shows at the live end
  if (!n) chat.append(el("div", { class: "inflight", role: "status", title: tl("app.working"), "aria-label": tl("app.working") }, el("span", { class: "spinner" })));
  placeInflight();
}

/* ---------- board items ----------
   Each live session's open stackshot items, from api/board-items: the server reads stackshot's client API at most one
   round a period (5 minutes unless set) for the live sessions and answers at once from its cache, so a poll here costs it nothing. The page
   draws nothing of them in a session or on the Overview (the title bar's item count button, the items sheet and the
   Agents table's red count were removed Thu Nov 5th 2026); they are kept for one reader, the New session page's board
   item picker (sdItemRows, "new session" below), which lists the open items of the live sessions from `board.sessions`.
   Read while the New session page is open: when it opens, every 60 s while the page is visible and when it comes back into
   view; a failed poll changes nothing, so a board that is away leaves the last list in place. */
const BOARD_MS = 60000;
const BOARD_FOLLOW_MS = 1500;  // the server's first answer after a start is a placeholder while it reads: ask again soon,
const BOARD_FOLLOW_MAX = 10;   // a few times
const board = { sessions: {}, fetchedAt: null, error: null, pending: true, loaded: false, lastAt: 0, follow: 0 };
async function loadBoard() {
  board.lastAt = Date.now();
  let d;
  const done = window.SalaLive?.reading?.("board");
  try {
    const r = await fetch("api/board-items", { cache: "no-store" });
    if (!r.ok) throw new Error("HTTP " + r.status);
    d = await r.json();
  } catch { return false; }  // what is kept stays; the next poll asks again
  takeBoard(d);
  if (d.refreshing && d.pending && !window.SalaLive?.carries?.("board") && board.follow++ < BOARD_FOLLOW_MAX) setTimeout(loadBoard, BOARD_FOLLOW_MS);
  else if (!d.refreshing) board.follow = 0;
  done?.();
}
// GET api/board-items' answer, read or brought by the stream
function takeBoard(d) {
  if (d.sessions && typeof d.sessions === "object") board.sessions = d.sessions;
  board.fetchedAt = d.fetchedAt || null;
  board.error = d.error || null;
  board.pending = !!d.pending;
  board.loaded = true;
}

// A popover a mouse opens by hovering its trigger (after IN ms) and closes OUT ms after the pointer has left both the trigger
// and the popover; a click on the trigger while it is open that way pins it (it stays after the pointer leaves), and a second
// click, Escape or a click outside closes it. Touch and pen get none of it: a tap toggles as before. `els` are the selectors
// of the trigger and the popover, `open`/`close` the page's own; every open and close calls reset(), so what opens it any other
// way is a pin. `cls` is a body class while it is open by hover alone (a stylesheet may let the pointer through a scrim then).
// A close with the pointer left on the trigger (the second click, which lands on the scrim over it) must not open it again when
// the browser re-checks what is under the pointer: `still` holds hover off until the pointer has left the trigger
const HOVER_IN_MS = 150, HOVER_OUT_MS = 300;   // out: long enough to cross the gap between the trigger and the popover
const mouseAt = { x: -1, y: -1 };
for (const t of ["pointermove", "pointerdown"]) document.addEventListener(t, (e) => { if (e.pointerType === "mouse") { mouseAt.x = e.clientX; mouseAt.y = e.clientY; } }, true);
function hoverPin(els, isOpen, open, close, cls) {
  const h = { on: false, timer: 0, still: false };
  h.set = (on) => { h.on = on; document.body.classList.toggle(cls, on); };
  h.reset = () => {
    clearTimeout(h.timer);
    h.set(false);
    const r = $(els[0]).getBoundingClientRect();
    h.still = mouseAt.x >= r.left && mouseAt.x <= r.right && mouseAt.y >= r.top && mouseAt.y <= r.bottom;
  };
  h.pin = () => { if (!h.on) return false; h.reset(); return true; };
  const enter = (e) => {
    clearTimeout(h.timer);   // a pending close is off
    if (e.pointerType !== "mouse" || isOpen() || h.still) return;
    h.timer = setTimeout(() => { open(); h.set(true); }, HOVER_IN_MS);
  };
  const leave = (e) => {
    if (e.pointerType !== "mouse") return;
    h.still = false;
    clearTimeout(h.timer);   // a pending open is off
    if (h.on) h.timer = setTimeout(close, HOVER_OUT_MS);
  };
  for (const sel of els) { $(sel).addEventListener("pointerenter", enter); $(sel).addEventListener("pointerleave", leave); }
  return h;
}
/* ---------- new session (the project step rebuilt Sat Oct 24th 2026) ----------
   The one way this page makes a session, and it makes none itself: the form queues `sala op spawn` through POST
   api/spawn (the server runs it as an argv list, the mandate as a file, with the owner's words on the marker), then shows
   what the queue answered. Queued: the op id, then the link to the session once it is in the list (sala's marker through
   api/spawn/status and the sessions list, asked every few seconds for up to four minutes; nothing here blocks the page,
   and the sheet can be closed and reopened meanwhile). Anything else: the queue's own words, as text (textContent; never
   innerHTML).
   The project step is a scope (api/config names them: sala's SALA_SCOPES, else stackshot's list) and ONE box: the scope's listed projects, which
   typing filters here (key, name or title holds the text); with text typed, the scope's hidden pages that match come from
   stackshot (api/spawn/projects?q=) under a divider, "existing pages, not listed" (only `type: project` pages are here: the
   server drops every other row); and last "+ New project <typed>". Nothing is asked of the owner beyond the scope, the project, the
   agent's name, role and mandate, and Create. Create does the rest in order, one step shown at a time and each skipped when
   it is not needed or was done already (a retry after a failure goes on from the failed step): a new project is made first
   (api/spawn/project; its gbrain page can take minutes, so the server runs it as a job this page asks about every two
   seconds for up to five and a half; the button stays disabled meanwhile, so it is never sent twice), a hidden one is
   listed again (api/spawn/project-list), the agent is added to the project (api/spawn/project-agent) unless the project
   lists the name already, and then the session is queued (api/spawn). The lines the project's page still owes for the
   agent stay with stackshot's record (page_owed); nothing of them is the owner's to copy. The mandate is a plain textarea and
   no key of it is intercepted, so a Korean IME's Enter and Tab are the browser's; it is required for a back agent (nobody
   briefs a background agent) and optional for a session. Lane, model and effort fold away; empty = the session follows
   the settings, and an empty one is not sent. One create in flight at a time: the button is disabled until it ends. */
const NS_NAME_RE = /^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$/;   // sala's agent_name_ok; the length cap comes with the options
const NS_MODEL_RE = /^[A-Za-z0-9._-]*$/;                  // spawn's --model check
// (the poll interval, the 30-minute cap and the verdict of one look are shared.js: NS_POLL_MS, NS_POLL_MAX_MS, nsVerdict)
const NS_OPTIONS_MS = 60000;                              // the options and the project lists are read again after this long
const NS_JOB_POLL_MS = 2000, NS_JOB_MAX_MS = 330000;      // a new project's page: stackshot waits 300 s for gbrain
const NS_RECORD_WAITS = [4000, 4000, 6000];               // waits before the spawn is asked again when stackshot's record has not caught up
const NS_QUERY_MS = 250;                                  // typing settles this long before the hidden matches are asked for
const NS_ALL = "all";                                     // the last chip: every scope's projects together (a view; a project is made in a real scope)
const ns = { dups: new Set(), options: null, optionsAt: 0, scopes: [], scope: null, listed: {}, listedAt: {}, hiddenRows: [], hiddenScope: "",
             listError: null, loading: false, listSeq: 0, qTimer: null, picked: null, pickedNew: false, nameEdited: false, suggestSeq: 0,
             pending: false, result: null, track: null, tick: null, open: false, from: null, done: new Set(), refs: new Map(), folded: false,
             afterCreate: false, hostOptions: {} };   // hostOptions: the choices each machine a start goes to sent (nsLoadHost). afterCreate: the name was emptied once the created session showed in the list; reading the project list again does not suggest another
const nsEl = {
  pane: $("#new-pane"), btn: $("#side-new"), form: $("#ns-form"),
  scopes: $("#ns-scopes"), filter: $("#ns-filter"), list: $("#ns-projects"), picked: $("#ns-picked"), name: $("#ns-name"),
  summary: $("#ns-summary"), panel: $("#ns-projpanel"),
  nameErr: $("#ns-name-err"), mandate: $("#ns-mandate"), mandateHint: $("#ns-mandate-hint"), mandateErr: $("#ns-mandate-err"),
  lane: $("#ns-lane"), model: $("#ns-model"), modelOther: $("#ns-model-other"), effort: $("#ns-effort"), submit: $("#ns-submit"), pending: $("#ns-pending"),
  status: $("#ns-status") };
const NS_OTHER = "__other";   // the model choice that opens the id box
// the machines a start goes to instead of this one (options.startHosts, only where the server names them); null: here
const nsHosts = () => (ns.options && ns.options.startHosts) || null;
const nsHost = () => { const h = nsHosts(); return !h ? "" : h.length === 1 ? h[0].name : $("#ns-host").value; };
// there a start takes name, project, lane, model and effort: what else the form offers is hidden, and the role is no
// agent role
const nsFillHosts = () => {
  const hosts = nsHosts(), sel = $("#ns-host"), keep = sel.value;
  for (const x of [$(".ns-role"), nsEl.mandate.closest(".ns-field")]) x.hidden = !!hosts;
  $("#ns-host-field").hidden = !hosts || hosts.length === 1;
  sel.replaceChildren(el("option", { value: "", text: tl(hosts && !hosts.length ? "app.ns.noHost" : "ui.ns.hostPick") }),
    ...(hosts || []).map((h) => el("option", { value: h.name, text: h.tag })));
  sel.value = (hosts || []).some((h) => h.name === keep) ? keep : "";
};
$("#ns-host").addEventListener("change", () => { nsFillFixed(); nsValidate(); nsLoadHost(); });
// the picked machine's own lanes, models, efforts and defaults; what was last heard stays until it answers again
const nsLoadHost = async () => {
  const host = nsHost();
  if (!host) return;
  try {
    const r = await apiFetch(SalaHost.on("api/start", host), { cache: "no-store" });
    if (!r.ok) throw new Error("HTTP " + r.status);
    ns.hostOptions[host] = await r.json();
  } catch { return; }
  nsFillFixed();
  nsValidate();
};
// the model the form sends: the choice, or the id typed under "other…"; "" = use the default
const nsModelValue = () => (nsEl.model.value === NS_OTHER ? nsEl.modelOther.value.trim() : nsEl.model.value);
/* The project list's height: six rows by default, dragged taller from its lower right corner (CSS resize: vertical). The
   height the user ends a drag on is kept in the browser ("sala.ns.list-h", whole pixels) and put back on load; a stored
   value that is not a number, or is under three rows, is ignored, and one over the screen is cut to it. Every read and write
   is guarded: a browser that refuses its storage still has the page, at the default height. */
const NS_LIST_KEY = "sala.ns.list-h", NS_LIST_MIN = 130;
const nsListMax = () => Math.max(NS_LIST_MIN, (window.innerHeight || 800) - 120);
function nsRestoreListHeight() {
  let v = null;
  try { v = localStorage.getItem(NS_LIST_KEY); } catch { /* private window */ }
  const h = v !== null && /^\d{1,5}$/.test(v) ? Number(v) : NaN;
  if (!(h >= NS_LIST_MIN)) return;   // nothing stored, not a number, or under three rows
  nsEl.list.style.height = `${Math.min(h, nsListMax())}px`;
}
function nsSaveListHeight() {
  const h = Math.round(nsEl.list.getBoundingClientRect().height);
  if (!(h >= NS_LIST_MIN)) return;
  try { localStorage.setItem(NS_LIST_KEY, String(Math.min(h, nsListMax()))); } catch { /* private window */ }
}
// a drag that starts on the list's own corner (not on a row) is a resize; it is saved when the button comes up
let nsSizing = false;
nsEl.list.addEventListener("pointerdown", (e) => {
  const r = nsEl.list.getBoundingClientRect();
  nsSizing = e.target === nsEl.list && e.clientX >= r.right - 24 && e.clientY >= r.bottom - 24;
});
for (const t of ["pointerup", "mouseup", "pointercancel", "touchend"]) {
  document.addEventListener(t, () => { if (nsSizing) { nsSizing = false; nsSaveListHeight(); } }, true);
}
nsRestoreListHeight();
const nsRole = () => (!nsHosts() && (document.querySelector('input[name="ns-role"]:checked') || {}).value) || "none";
const utf8Len = (t) => new TextEncoder().encode(t).length;
class NsStop extends Error {}   // a step failed and said so; the chain ends

// the scope the form opens on: the last one used (all included), else the open session's, else the default scope (api/config), else the first
function nsFirstScope() {
  let saved = null;
  try { saved = localStorage.getItem("sala.ns.scope"); } catch { /* private window */ }
  if (saved && (saved === NS_ALL || ns.scopes.includes(saved))) return saved;
  const from = state.selected || ns.from;   // the page at /new has no session selected: the one it was opened from
  const sc = state.scopes.find((x) => x.groups.some((g) => g.sessions.some((s) => s.name === from)));
  return sc && ns.scopes.includes(sc.key) ? sc.key : ns.scopes.includes(state.defaultScope) ? state.defaultScope : ns.scopes[0] || NS_ALL;
}
async function nsLoadOptions(force = false) {
  if (ns.options && !force && Date.now() - ns.optionsAt < NS_OPTIONS_MS) return ns.options;
  try {
    const r = await apiFetch("api/spawn/options", { cache: "no-store" });
    if (!r.ok) throw new Error("HTTP " + r.status);
    ns.options = await r.json();
    ns.optionsAt = Date.now();
  } catch (e) {
    if (!ns.options) ns.options = { dirs: ["projects", "infra"], lanes: [], efforts: ["low", "medium", "high", "xhigh", "max"], models: ["opus", "sonnet", "haiku", "fable"], defaults: {}, nameMax: 48, mandateMax: 20480 };
  }
  nsFillFixed();
  nsValidate();
  nsLoadHost();
  return ns.options;
}
// the lanes, models and efforts, from the options; what was picked stays picked when it is still offered. The first choice of
// each is "use default (<what it is now>)": the value a session with nothing chosen follows (the options' `defaults`: sala's
// default lane, settings.json's model and effort), and "use default" alone when the server could not read it. A start in
// another machine takes all of these from that machine (nsLoadHost), never from this one.
function nsDefaultLabel(value, label) {
  return value ? tl("app.ns.useDefaultOf", { value: label ? label(value) : value }) : tl("ui.ns.useDefault");
}
function nsFillFixed() {
  nsFillHosts();   // first: it says which machine's choices these are
  const o = nsHosts() ? ns.hostOptions[nsHost()] || {} : ns.options, d = o.defaults || {};
  const fill = (sel, values, dflt, label, extra) => {
    const keep = sel.value;
    sel.replaceChildren(el("option", { value: "", text: nsDefaultLabel(dflt, label) }), ...values.map((v) => el("option", { value: v, text: label ? label(v) : v })), ...(extra || []));
    sel.value = values.includes(keep) || (extra && keep === NS_OTHER) ? keep : "";
  };
  fill(nsEl.lane, o.lanes || [], d.lane, (v) => laneLabel(v));
  fill(nsEl.model, o.models || [], d.model, null, nsHosts() ? null : [el("option", { value: NS_OTHER, text: tl("app.ns.otherModel") })]);
  fill(nsEl.effort, o.efforts || [], d.effort);
  nsEl.modelOther.hidden = nsEl.model.value !== NS_OTHER;
  nsEl.name.maxLength = ns.options.nameMax || 48;
}

// ── the scope and the project box ───────────────────────────────────────────
function nsRenderScopes() {
  nsEl.scopes.replaceChildren(...[...ns.scopes, NS_ALL].map((s) => {
    const on = s === ns.scope;
    const b = el("button", { class: "ns-chip", type: "button", role: "radio", "aria-checked": String(on), "data-scope": s, text: s === NS_ALL ? tl("app.ns.all") : s });
    b.addEventListener("click", () => nsSetScope(s));
    return b;
  }));
}
function nsSetScope(s) {
  if (s === ns.scope) return;
  ns.scope = s;
  try { localStorage.setItem("sala.ns.scope", s); } catch { /* private window */ }
  ns.picked = null; ns.pickedNew = false; ns.hiddenRows = []; ns.hiddenScope = ""; ns.folded = false;
  if (!ns.nameEdited) nsEl.name.value = "";
  nsRenderScopes();
  nsLoadProjects();
  nsRenderProjects();
  nsValidate();
}
// the scope's projects from stackshot; with text typed, its hidden matches come with them. A newer ask wins.
async function nsLoadProjects() {
  const scope = ns.scope, q = nsEl.filter.value.trim(), seq = ++ns.listSeq;
  ns.loading = true;
  nsRenderProjects();
  try {
    const r = await apiFetch(`api/spawn/projects?scope=${encodeURIComponent(scope)}${q ? "&q=" + encodeURIComponent(q) : ""}`, { cache: "no-store" }, { tries: 2 });
    const d = await r.json().catch(() => ({}));
    if (seq !== ns.listSeq) return;
    if (!r.ok || !d.ok) throw new Error(d.error || "HTTP " + r.status);
    ns.listed[scope] = (d.projects || []).filter((p) => !p.hidden);
    ns.listedAt[scope] = Date.now();
    ns.hiddenRows = (d.projects || []).filter((p) => p.hidden);
    ns.hiddenScope = scope;
    ns.listError = null;
    if (Array.isArray(d.scopes) && d.scopes.length && d.scopes.join() !== ns.scopes.join()) { ns.scopes = d.scopes; nsRenderScopes(); }
  } catch (e) {
    if (seq !== ns.listSeq) return;
    ns.listError = () => tl("app.ns.listError", { msg: e.message || e });
  }
  ns.loading = false;
  nsRenderProjects();
  if (!nsEl.name.value && !ns.afterCreate) nsSuggest();
  nsValidate();
}
// what the box shows: the listed rows that hold the typed text, then the hidden matches stackshot sent for it
function nsVisible() {
  const q = nsEl.filter.value.trim().toLowerCase();
  const hit = (p) => !q || [p.key, p.name, p.title].some((x) => (x || "").toLowerCase().includes(q));
  const all = ns.listed[ns.scope] || [];
  const keys = new Set(all.map((p) => p.key));
  const hidden = q && ns.hiddenScope === ns.scope ? ns.hiddenRows.filter((p) => hit(p) && !keys.has(p.key)) : [];
  return { q, listed: all.filter(hit), hidden, keys: new Set([...keys, ...hidden.map((p) => p.key)]) };
}
// a slug is lowercase letters, digits and dashes (stackshot's); the typed name is its title
const nsSlugOf = (t) => t.normalize("NFKD").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60).replace(/-+$/, "");
const nsProjectPrefixOf = (key, scope) => { const slug = key.slice(key.lastIndexOf("/") + 1); return !scope || slug.startsWith(scope + "-") ? slug : scope + "-" + slug; };
function nsNewDraft() {
  const text = nsEl.filter.value.trim().replace(/\s+/g, " ");
  const slug = nsSlugOf(text), dirs = (ns.options && ns.options.dirs) || ["projects", "infra"];
  const dir = dirs.includes(ns.scope) ? ns.scope : dirs.includes("projects") ? "projects" : dirs[0];
  const title = text.length <= 120 && !/["\\]/.test(text) ? text : "";
  return { text, slug, key: slug ? dir + "/" + slug : "", title };
}
// the picked project: an existing row (listed or hidden), or what "+ New project" would make from the typed text
function nsSelection() {
  if (ns.pickedNew) {
    const d = nsNewDraft();
    return d.key ? { kind: "new", key: d.key, id: "", title: d.title, scope: ns.scope, agents: {}, main: "" } : null;
  }
  if (!ns.picked) return null;
  const row = [...(ns.listed[ns.scope] || []), ...ns.hiddenRows].find((p) => p.key === ns.picked);
  return row ? { kind: row.hidden ? "hidden" : "listed", key: row.key, id: row.id, title: row.title, scope: row.scope || (ns.scope === NS_ALL ? "" : ns.scope), agents: row.agents || {}, main: row.main || "" } : null;
}
// a project's name in the box is what the sidebar calls it (sessions.project_title): the key without its folder (projects/, or another page dir)
// and without its scope's prefix; the key stays what is sent
const nsNameOf = (key, scope) => {
  const t = key.includes("/") ? key.slice(key.indexOf("/") + 1) : key;
  return scope && t.startsWith(scope + "-") && t.length > scope.length + 1 ? t.slice(scope.length + 1) : t;
};
const nsRowName = (p) => nsNameOf(p.key, p.scope || (ns.scope === NS_ALL ? "" : ns.scope));
// under "all", the names that two known projects share: only those rows carry their scope beside the name
function nsDuplicateNames() {
  const count = new Map();
  for (const p of [...(ns.listed[NS_ALL] || []), ...(ns.hiddenScope === NS_ALL ? ns.hiddenRows : [])]) count.set(nsRowName(p), (count.get(nsRowName(p)) || 0) + 1);
  return new Set([...count].filter(([, n]) => n > 1).map(([name]) => name));
}
function nsRenderProjects() {
  const { q, listed, hidden, keys } = nsVisible();
  ns.dups = ns.scope === NS_ALL ? nsDuplicateNames() : new Set();
  nsEl.list.setAttribute("aria-busy", String(ns.loading));
  if (ns.pickedNew && nsNewDraft().key && keys.has(nsNewDraft().key)) ns.pickedNew = false;   // the typed name is a project that exists: it is that one
  const rows = listed.map((p) => nsOption(p));
  if (!rows.length && !hidden.length) {
    const text = ns.listError ? ns.listError() : ns.loading && !ns.listed[ns.scope] ? tl("app.ns.reading")
      : q ? tl("app.ns.noMatch") : tl("app.ns.noneInScope");
    rows.push(el("div", { class: "ns-empty", text }));
  }
  if (hidden.length) rows.push(el("div", { class: "ns-divider", role: "separator", text: tl("app.ns.hidden") }), ...hidden.map((p) => nsOption(p)));
  const d = nsNewDraft();
  if (ns.scope === NS_ALL) {   // a project is made in one scope: under "all" there is no new-project row, only a word when the text matches nothing
    if (d.text && !listed.length && !hidden.length) rows.push(el("div", { class: "ns-hintrow", "data-key": "__hint__", text: tl("app.ns.pickScope") }));
  } else if (!d.slug) rows.push(nsNewOption(tl("app.ns.newProject"), tl("app.ns.newProjectSub"), true));
  else if (!keys.has(d.key)) rows.push(nsNewOption(tl("app.ns.newNamed", { text: d.text }), nsNameOf(d.key, ns.scope), false));
  nsEl.list.replaceChildren(...rows);
  nsRenderFold();
  nsPickedNote();
}
// Once a project is picked the box (the filter, the header and the list) folds to one line: the project's name and description
// and an arrow that opens it again. Picking another project from the opened box folds it again.
function nsRenderFold() {
  const sel = nsSelection();
  nsEl.summary.hidden = !sel;
  const folded = !!sel && ns.folded;
  nsEl.panel.hidden = folded;
  nsEl.summary.setAttribute("aria-expanded", String(!folded));
  nsEl.summary.title = tl(folded ? "ui.ns.showProjects" : "app.ns.foldProjects");
  if (!sel) { nsEl.summary.replaceChildren(); return; }
  const name = sel.kind === "new" ? `+ ${nsNameOf(sel.key, sel.scope)}` : nsNameOf(sel.key, sel.scope);
  const desc = sel.kind === "new" ? tl("app.ns.newTag") : sel.title && sel.title.trim().toLowerCase() !== name.toLowerCase() ? sel.title : "";
  nsEl.summary.setAttribute("aria-label", tl(folded ? "app.ns.sumShow" : "app.ns.sumFold", { what: name + (desc ? ": " + desc : "") }));
  nsEl.summary.replaceChildren(...[el("span", { class: "ns-key", text: name }), desc ? el("span", { class: "ns-title", text: desc }) : null].filter(Boolean));  // replaceChildren(null) would print "null"
}
function nsFold(on, focus) {
  ns.folded = on;
  nsRenderFold();
  if (on) { if (focus) nsEl.summary.focus({ preventScroll: true }); }
  else if (!narrow()) nsEl.filter.focus({ preventScroll: true });   // no keyboard pops up on a phone until a field is tapped
}
function nsOption(p) {
  const selected = !ns.pickedNew && ns.picked === p.key;
  const name = nsRowName(p);
  const b = el("button", { class: "ns-opt" + (p.hidden ? " ns-hid" : ""), type: "button", role: "option", "aria-selected": String(selected), "data-key": p.key,
                           title: name },
    el("span", { class: "ns-key", text: name }),
    p.title && p.title.trim().toLowerCase() !== name.toLowerCase() ? el("span", { class: "ns-title", text: p.title }) : null,
    ns.scope === NS_ALL && p.scope && ns.dups.has(name) ? el("span", { class: "ns-scope-tag", text: p.scope }) : null);   // under "all", the scope only where two projects share a name
  b.addEventListener("click", () => nsPick(p.key));
  return b;
}
function nsNewOption(label, sub, inert) {
  const b = el("button", { class: "ns-opt ns-new", type: "button", role: "option", "aria-selected": String(ns.pickedNew && !inert), "data-key": "__new__", disabled: inert,
                           title: inert ? tl("app.ns.newInertTip") : tl("app.ns.newTip") },
    el("span", { class: "ns-key", text: label }), el("span", { class: "ns-title", text: sub }));
  if (!inert) b.addEventListener("click", () => nsPickNew());
  return b;
}
function nsPick(key) {
  const fromEnter = document.activeElement === nsEl.filter;
  ns.pickedNew = false; ns.picked = key; ns.nameEdited = false; ns.folded = true;
  nsRenderProjects(); nsSuggest(); nsValidate();
  if (fromEnter) nsEl.summary.focus({ preventScroll: true });   // the box folded under the keyboard: the arrow is where it goes on
}
function nsPickNew() {
  if (ns.scope === NS_ALL) return;   // a project is made in one scope; the all view has no new-project row
  const fromEnter = document.activeElement === nsEl.filter;
  ns.pickedNew = true; ns.picked = null; ns.nameEdited = false; ns.folded = true;
  nsRenderProjects(); nsSuggest(); nsValidate();
  if (fromEnter) nsEl.summary.focus({ preventScroll: true });
}
/* The agent's name (a random name such as -pink, never -main; before that, a project's name in a scope proposed a name made of the scope and the project, which could already exist):
   the prefix is the project's REAL one: its main agent's name without -main, else what all its agents' names share (projects/lamp,
   listed under example, is example-lamp), else stackshot's page-name rule for a project with no agent (<scope>-<slug>: a new project,
   or one listed with none). The name is `<prefix>-<word>`, a word picked at random; the form makes no -main. sala picks it (`sala spawn --suggest-name … --prefix`, which skips a tmux session, a
   running claude and any agent on a project's map in stackshot's record), and this page asks again when the answer is a name it
   knows to be taken (a running session, an agent of any project in the lists it has loaded) or a -main for a project that has
   agents; if sala cannot be asked, the page picks the word itself from the same rule. */
const NS_WORDS = ["fox", "lark", "wren", "moss", "ember", "flint", "slate", "quill", "cairn", "drift", "glade", "tide", "vane", "reed", "birch",
  "heron", "otter", "sable", "thorn", "vale", "amber", "crest", "fern", "gorse", "haven", "ivy", "juniper", "kelp", "larch",
  "mica", "nettle", "onyx", "pike", "quartz", "rowan", "sedge", "topaz", "umber", "willow", "yarrow"];   // lib/spawn.sh's WORDS
function nsPrefixOf(sel) {
  const agents = sel.agents || {}, names = Object.keys(agents).sort();
  const main = sel.main && sel.main.endsWith("-main") ? sel.main : names.find((n) => agents[n].front && n.endsWith("-main"));
  if (main) return main.slice(0, -5);
  if (names.length) {   // no -main agent: the leading dash-parts every agent's name has (one agent: its name without its last part, the role)
    const parts = names.map((n) => n.split("-")), common = [];
    for (let i = 0; i < parts[0].length && parts.every((p) => p[i] === parts[0][i]); i++) common.push(parts[0][i]);
    if (names.length === 1) common.pop();
    if (common.length) return common.join("-");
  }
  return nsProjectPrefixOf(sel.key, sel.scope);
}
// every name the page knows to be in use: the running sessions, and the agents of every project in the lists it has loaded
function nsKnownNames(sel) {
  const known = new Set(state.byName.keys());
  for (const rows of Object.values(ns.listed)) for (const p of rows) for (const n of Object.keys(p.agents || {})) known.add(n);
  for (const n of Object.keys((sel && sel.agents) || {})) known.add(n);
  return known;
}
function nsLocalName(prefix, role, hasAgents, known) {
  const cap = (ns.options && ns.options.nameMax) || 48;
  const free = (n) => n.length <= cap && !known.has(n);
  for (let i = 0; i < 60; i++) {
    const n = prefix + "-" + NS_WORDS[Math.floor(Math.random() * NS_WORDS.length)];
    if (free(n)) return n;
  }
  return "";
}
async function nsSuggest() {
  ns.afterCreate = false;   // a pick, a role change or typing in the box asks for a name on purpose
  const sel = nsSelection();
  if (!sel || ns.nameEdited) return;
  const seq = ++ns.suggestSeq, role = nsRole(), prefix = nsPrefixOf(sel), known = nsKnownNames(sel), hasAgents = Object.keys(sel.agents || {}).length > 0;
  let name = "", last = null;
  for (let i = 0; i < 4 && !name; i++) {
    try {
      // new=1: the project has no page yet, so sala's record cannot know it and would answer a word
      const r = await apiFetch(`api/spawn/suggest?project=${encodeURIComponent(sel.key)}&role=${encodeURIComponent(role)}&prefix=${encodeURIComponent(prefix)}${sel.kind === "new" ? "&new=1" : ""}`, { cache: "no-store" });
      const d = await r.json().catch(() => ({}));
      if (seq !== ns.suggestSeq) return;   // a later change asked again
      if (!r.ok || !d.name) break;         // sala could not say: the page picks
      if (!known.has(d.name) && !(hasAgents && d.name === prefix + "-main")) name = d.name;
      else if (d.name === last) break;     // the same refused answer again: asking more would only repeat it, the page picks
      last = d.name;
    } catch { break; }
  }
  if (seq !== ns.suggestSeq || ns.nameEdited) return;
  if (!name) name = nsLocalName(prefix, role, hasAgents, known);
  if (name && nsEl.name.value !== name) { nsEl.name.value = name; nsValidate(); }
}

// ── what Create does for the picked project ─────────────────────────────────
// the part of an agent's name after the project's name: "demo-builder" → "builder" (stackshot's role)
function nsAgentRole(name, sel) {
  const prefixes = [nsProjectPrefixOf(sel.key, sel.scope), sel.main.endsWith("-main") ? sel.main.slice(0, -5) : ""].filter(Boolean);
  for (const p of prefixes) if (name.startsWith(p + "-") && name.length > p.length + 1) { const r = name.slice(p.length + 1); if (r.length <= 32) return r; }
  return name.split("-").pop().slice(0, 32);
}
// the agent's one line on the project's page: the mandate's first line (70 characters, a heading's # dropped), else a plain one
function nsAgentLine(mandate, sel, kind) {   // kind: back
  const first = (mandate.split("\n").find((l) => l.trim()) || "").replace(/^\s*#+\s*/, "").replace(/\s+/g, " ").trim();
  return Array.from(first).slice(0, 70).join("") || `${kind} agent of ${sel.key.slice(sel.key.lastIndexOf("/") + 1)}`;
}
// the steps for the pick: make the page (new), list it again (hidden, or listed with no agent yet: stackshot lets the label
// that listed a project add its first agents), add the agent (unless the project lists the name), start the session
function nsPlan(sel, name, role) {
  const steps = [];
  const has = Object.prototype.hasOwnProperty.call(sel.agents, name);
  const none = role === "none";   // a session with no agent role: nothing is listed on the project and no agent is added (only a new project is made)
  if (sel.kind === "new" || ns.done.has("make:" + sel.key)) steps.push({ id: "make", label: () => tl("app.ns.step.make") });   // made by an earlier try of this form: shown done
  else if (!none && !has && (sel.kind === "hidden" || !Object.keys(sel.agents).length)) steps.push({ id: "list", label: () => tl(sel.kind === "hidden" ? "app.ns.step.relist" : "app.ns.step.confirm") });
  if (!has && !none) steps.push({ id: "agent", label: () => tl("app.ns.step.agent", { name }) });
  steps.push({ id: "spawn", label: () => tl("app.ns.step.spawn") });
  return steps.map((s) => ({ ...s, state: "todo" }));
}
function nsPickedNote() {
  const sel = nsSelection(), name = nsEl.name.value.trim() || tl("app.ns.theAgent");
  let t = "";
  if (ns.pickedNew && !sel) t = tl("app.ns.needLetters");
  else if (sel) {
    const plan = nsPlan(sel, nsEl.name.value.trim(), nsRole()).map((s) => s.id);
    const parts = [];
    const pname = nsNameOf(sel.key, sel.scope);
    if (plan.includes("make")) parts.push(tl("app.ns.do.make", { pname, scope: sel.scope }));
    if (plan.includes("list")) parts.push(sel.kind === "hidden" ? tl("app.ns.do.list", { pname }) : "");
    if (plan.includes("agent")) parts.push(tl("app.ns.do.agent", { name }));
    const todo = parts.filter(Boolean);
    t = todo.length ? tl("app.ns.willDo", { todo: todo.join(", ") }) : "";
  }
  nsEl.picked.textContent = t;
}
// the same checks the server and sala make, so a refusal shows here first; the button is enabled only when all pass
function nsValidate() {
  const o = ns.options || {};
  const nameMax = o.nameMax || 48, mandateMax = o.mandateMax || 20480;
  const name = nsEl.name.value.trim(), role = nsRole(), mandate = nsEl.mandate.value;
  const nameErr = name && (!NS_NAME_RE.test(name) || name.length > nameMax)
    ? tl("app.ns.nameRule", { max: nameMax })
    : name && state.byName.has(nsHosts() ? `${name}@${nsHost()}` : name) ? tl("app.ns.nameTaken", { name }) : "";
  nsEl.nameErr.textContent = nameErr;
  const bytes = utf8Len(mandate);
  const mandateErr = nsHosts() ? "" : bytes > mandateMax ? tl("app.ns.mandateOver", { max: Math.round(mandateMax / 1024), have: Math.round(bytes / 1024) })
    : role === "back" && !mandate.trim() ? tl("app.ns.mandateNeeded") : "";
  nsEl.mandateErr.textContent = mandateErr;
  nsEl.mandateHint.textContent = tl(role === "back" ? "app.ns.mandateReq" : role === "none" ? "ui.ns.mandateHintNone" : "ui.ns.mandateHint");
  nsPickedNote();
  nsEl.modelOther.hidden = nsEl.model.value !== NS_OTHER;
  const modelOk = nsEl.model.value !== NS_OTHER || (nsEl.modelOther.value.trim() !== "" && NS_MODEL_RE.test(nsEl.modelOther.value.trim()));
  const busy = nsBusyOf(ns.result);
  const ok = !!nsSelection() && !!name && !nameErr && !mandateErr && modelOk && (!nsHosts() || !!nsHost()) && !ns.pending && !busy;
  nsBusyButton(nsEl.submit, busy || ns.pending);
  nsEl.submit.disabled = !ok;
  return ok;
}
const nsPost = async (url, body) => {   // fetch, not apiFetch: none of these is ever repeated on its own
  try {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return { status: r.status, d: await r.json().catch(() => ({})) };
  } catch (err) {
    return { status: 0, d: { ok: false, code: "unreachable", error: tl("app.ns.unreachable", { msg: err && err.message || err }) } };
  }
};
// the page asks about the job that makes the project until it is done; a poll that fails is asked again (a phone that slept)
async function nsWaitJob(job, step) {
  const t0 = Date.now();
  step.since = t0;
  while (Date.now() - t0 < NS_JOB_MAX_MS) {
    await sleep(NS_JOB_POLL_MS);
    try {
      const r = await fetch(`api/spawn/project/job?id=${encodeURIComponent(job)}`, { cache: "no-store" });
      const d = await r.json().catch(() => null);
      if (r.status === 404) return { status: 404, d: { ok: false, code: "lost", error: (d && d.error) || tl("app.ns.jobGone") } };
      if (r.ok && d && d.state === "done") return { status: d.status, d: d.result || {} };
    } catch { /* asked again */ }
  }
  return { status: 0, d: { ok: false, code: "timeout", error: tl("app.ns.jobTimeout") } };
}
// a refusal in plain words, by the step it came from
function nsWords(id, d, status, sel, name) {
  const code = d.code || "";
  if (id === "make" && code === "exists") return tl("app.ns.w.exists", { key: sel.key });
  if (id === "make" && code === "in-progress") return tl("app.ns.w.inProgress", { key: sel.key });
  if (id === "make" && code === "gbrain") return tl("app.ns.w.gbrain");
  if (id === "make" && (code === "lost" || code === "timeout")) return tl("app.ns.w.lost", { error: d.error });
  if (id === "agent" && code === "not-allowed") return tl("app.ns.w.notAllowed", { key: sel.key });
  if (id === "agent" && code === "exists") return tl("app.ns.w.agentExists", { name, key: sel.key });
  if (id === "spawn" && code === "not-listed") return tl("app.ns.w.notListed", { name });
  if (id === "spawn" && (code === "no-page" || d.why === "noPage")) return tl("app.ns.w.noPage", { page: d.page || sel.key });
  if (id === "spawn" && code === "busy") return tl("app.ns.w.busy");
  if (code === "config" || code === "unreachable" || code === "refused") return d.error || tl("app.ns.w.config");
  return d.error || `HTTP ${status}`;
}
async function nsSubmit(e) {
  e.preventDefault();
  if (ns.pending || !nsValidate()) return;
  const sel = nsSelection(), role = nsRole(), name = nsEl.name.value.trim(), mandate = nsEl.mandate.value;
  const host = nsHost();
  const body = host ? { name } : { role, name };
  if (!host && mandate.trim()) body.mandate = mandate;
  for (const [k, v] of [["lane", nsEl.lane.value.trim()], ["model", nsModelValue()], ["effort", nsEl.effort.value.trim()]]) if (v) body[k] = v;
  ns.pending = true;
  nsEl.pending.hidden = false;
  nsValidate();
  nsStopTrack();
  const res = { kind: "working", name, project: sel.key, role, steps: nsPlan(sel, name, role), wait: "", error: null, pageOwed: false };
  ns.result = res;
  clearInterval(ns.tick);
  ns.tick = setInterval(nsRenderStatus, 1000);   // the seconds of a long step
  nsRenderStatus();
  try {
    await nsRun(sel, body, res, host);
  } catch (err) {
    if (!(err instanceof NsStop)) ns.result = { kind: "failed", name, steps: res.steps, error: String(err && err.message || err), words: () => tl("app.ns.wentWrong") };
  }
  clearInterval(ns.tick); ns.tick = null;
  ns.pending = false;
  nsEl.pending.hidden = true;
  nsRenderStatus();
  nsValidate();
}
async function nsRun(sel, body, res, host) {
  const step = (id) => res.steps.find((s) => s.id === id);
  const stop = (id, d, status) => {
    step(id).state = "failed";
    ns.result = { kind: "failed", name: body.name, steps: res.steps, failedStep: id, words: () => nsWords(id, d, status, sel, body.name), error: String(d.error || `HTTP ${status}`) };
    throw new NsStop();
  };
  const begin = (id) => { step(id).state = "active"; step(id).since = Date.now(); nsRenderStatus(); };
  let ref = ns.refs.get(sel.key) || sel.id || sel.key;
  const record = () => res.steps.some((s) => ["make", "list", "agent"].includes(s.id));
  if (step("make")) {
    if (ns.done.has("make:" + sel.key)) step("make").state = "done";
    else {
      begin("make");
      const sent = await nsPost("api/spawn/project", { key: sel.key, scope: sel.scope, ...(sel.title ? { title: sel.title } : {}) });
      const out = sent.status === 202 && sent.d.job ? await nsWaitJob(sent.d.job, step("make")) : sent;
      if (out.status !== 200 || !out.d.ok) {
        if (out.d.code === "exists") nsLoadProjects();   // the page is there: the box shows it
        stop("make", out.d, out.status);
      }
      ref = out.d.id || sel.key;
      ns.refs.set(sel.key, ref);
      ns.done.add("make:" + sel.key);
      step("make").state = "done";
      ns.pickedNew = false; ns.picked = sel.key;   // it is a project of the scope now: the box lists it, selected
      nsLoadProjects();   // not awaited
    }
  }
  if (step("list")) {
    if (ns.done.has("list:" + sel.key)) step("list").state = "done";
    else {
      begin("list");
      const out = await nsPost("api/spawn/project-list", { key: sel.id || sel.key, ...(sel.scope ? { scope: sel.scope } : {}) });
      if (out.status !== 200 || !out.d.ok) stop("list", out.d, out.status);
      ns.done.add("list:" + sel.key);
      step("list").state = "done";
    }
  }
  if (step("agent")) {
    if (ns.done.has(`agent:${sel.key}:${body.name}`)) step("agent").state = "done";
    else {
      begin("agent");
      const role = nsAgentRole(body.name, sel);
      const out = await nsPost("api/spawn/project-agent", { project: ref, name: body.name, role, front: false, mandate: nsAgentLine(body.mandate || "", sel, body.role) });
      if (out.status !== 200 || !out.d.ok) stop("agent", out.d, out.status);
      if (out.d.pageOwed) res.pageOwed = true;
      ns.done.add(`agent:${sel.key}:${body.name}`);
      step("agent").state = "done";
    }
  }
  // stackshot's record is read by sala within moments of a change: a spawn that does not see the project or the agent yet is asked again
  for (let tries = 0; ; tries++) {
    begin("spawn");
    const out = await nsPost(host ? SalaHost.on("api/start", host) : "api/spawn", { ...body, project: sel.key });
    if (out.status === (host ? 200 : 202) && out.d.ok) {   // another machine's start answers 200
      step("spawn").state = "done";
      ns.result = { kind: "queued", op: out.d.op, host, name: host ? `${out.d.name}@${host}` : out.d.name, project: out.d.project, role: out.d.role, since: Date.now(), state: "queued", opState: "", opResult: "",
                    steps: res.steps, pageOwed: res.pageOwed };
      nsTrack();
      return;
    }
    if (["not-listed", "no-page", "noPage"].includes(out.d.code || out.d.why) && record() && tries < NS_RECORD_WAITS.length) {
      step("spawn").state = "waiting";
      res.wait = () => tl("app.ns.waitAgain");
      nsRenderStatus();
      await sleep(NS_RECORD_WAITS[tries]);
      continue;
    }
    stop("spawn", out.d, out.status);
  }
}
// The session this form queued is in the sessions list (or its start reads Ready): it owns its name now, so the field is emptied and
// "running already" is never said of it. Only while the field still holds that name (the person may have typed another), once per
// result, and never earlier: a queued start that fails leaves the name for a retry. No suggestion refills the field afterwards.
function nsOwnSeen() {
  const res = ns.result;
  if (!res || res.kind !== "queued" || res.ownSeen || !(state.byName.has(res.name) || res.state === "ready")) return;
  res.ownSeen = true;
  if (nsEl.name.value.trim() !== SalaHost.bare(res.name)) return;
  ns.suggestSeq++; ns.nameEdited = false; ns.afterCreate = true;
  nsEl.name.value = "";
  nsValidate();
}
function nsStopTrack() { if (ns.track) { clearTimeout(ns.track); ns.track = null; } }
// The form follows the operation to its end: queued → starting (the marker running or waiting) → ready (done, with
// the name in the sessions list, or 30 s after done); stuck, cancelled or absorbed → failed with the queue's result line. While
// it is queued the server says what it waits behind (`behind_line`). The 30-minute cap is the last resort and says the start is
// still going (shared.js nsVerdict). Shared by the New session form and the quick session form: res is the form's queued result,
// render its own status drawer. True when it ended.
async function nsPollStep(res, render) {
  const end = (st) => { res.state = st; res.doneAt = Date.now(); render(); return true; };
  const verdict = () => nsVerdict(res.opState, state.byName.has(res.name), Date.now() - res.since, res.opDoneAt ? Date.now() - res.opDoneAt : 0);
  if (verdict() === "ready") return end("ready");
  try {
    const op = encodeURIComponent(res.op);
    const r = await fetch(res.host ? SalaHost.on(`api/start?op=${op}`, res.host) : `api/spawn/status?op=${op}`, { cache: "no-store" });
    if (r.ok) {
      const d = await r.json();
      res.opState = d.state || ""; res.opResult = d.result || ""; res.behindLine = d.behind_line || "";
      if (res.opState === "done" && !res.opDoneAt) res.opDoneAt = Date.now();
    }
  } catch { /* the next tick asks again */ }
  let v = verdict();
  if (v === "failed" || v === "ready" || v === "late") return end(v);
  res.state = v;
  res.reached = res.state;
  render();
  await refreshSessions();   // the new session is in the list as soon as its registry row lands
  v = verdict();
  if (v === "ready" || v === "late") return end(v);
  return false;
}
async function nsTrack() {
  nsStopTrack();
  const res = ns.result;
  if (!res || res.kind !== "queued") return;
  if (await nsPollStep(res, nsRenderStatus) || ns.result !== res) return;
  ns.track = setTimeout(nsTrack, nsPollDelay(Date.now() - res.since));
}
// ── what a queued session shows (a start used to give no sign of what was going on or what to expect) ─────────────
// Start's button says it is working until the session is ready or has failed; a line of steps names the one the session is
// at (a word and aria-current, never a colour alone); the seconds so far and what a start usually takes; the operation id
// small and last; at Ready the Open button is the main thing, focused. There is no step for loading the conversation: the
// sessions list carries no sign of it (a row exists as soon as claude runs), so none is shown rather than a made-up one.
const NS_STEPS = [["queued", "app.ns.st.queued"], ["starting", "app.ns.st.starting"], ["ready", "app.ns.st.ready"]];
const nsUsually = () => tl("app.ns.usually");
const nsBusyOf = (res) => !!res && res.kind === "queued" && (res.state === "queued" || res.state === "starting");
function nsSeconds(ms) {
  const t = Math.max(0, Math.round(ms / 1000));
  return t < 60 ? tl("app.ns.sec", { n: t }) : tl("app.ns.minSec", { m: Math.floor(t / 60), s: t % 60 });
}
// Start's button while its work is on: disabled, a spinner and "Starting…" (the idle label comes back on its own)
function nsBusyButton(btn, busy) {
  if (btn.getAttribute("aria-busy") === String(busy)) return;
  btn.setAttribute("aria-busy", String(busy));
  if (busy) {
    btn.dataset.idle = btn.textContent;
    btn.replaceChildren(el("span", { class: "ns-spin", "aria-hidden": "true" }), document.createTextNode(tl("app.ns.starting")));
  } else btn.replaceChildren(document.createTextNode(btn.dataset.idle || btn.textContent));
}
// who a twice-failed start is reported to: the session SALA_HELP_SESSION names (the Get Help chip's, which the server puts
// in the page only when it is set); none set, the words name no session
function tellHelp() {
  const a = document.getElementById("sp-help"), h = a ? a.dataset.i18nArg || "" : "";   // the chip's address is the session's id; its name is the title's argument
  return h ? tl("app.ns.tell", { who: h }) : tl("app.ns.tellDefault");
}
function nsProgressList(res) {
  const at = Math.max(0, NS_STEPS.findIndex(([id]) => id === (res.state === "failed" || res.state === "late" ? res.reached || "queued" : res.state)));
  const stopped = res.state === "failed" || res.state === "late";
  return el("ol", { class: "ns-progress", "aria-label": tl("app.ns.progress") }, ...NS_STEPS.map(([, label], i) => {
    const word = tl(i < at || (i === at && res.state === "ready") ? "app.ns.pr.done" : i === at ? (res.state === "failed" ? "app.ns.pr.stopped" : res.state === "late" ? "app.ns.pr.waiting" : "app.ns.pr.now")
      : stopped && res.state === "failed" ? "app.ns.pr.notReached" : "app.ns.pr.next");
    const attrs = { class: "ns-prog" + (i === at ? " current" : "") + (i < at || (i === at && res.state === "ready") ? " done" : "") };
    if (i === at) attrs["aria-current"] = "step";
    return el("li", attrs, el("span", { class: "ns-prog-label", text: tl(label) }), el("span", { class: "ns-prog-state", text: word }));
  }));
}
function nsElapsedText(res) {
  return res.doneAt && res.state === "ready" ? tl("app.ns.took", { t: nsSeconds(res.doneAt - res.since) }) : tl("app.ns.soFar", { t: nsSeconds(Date.now() - res.since), usually: nsUsually() });
}
// the seconds change in place once a second, so a screen reader is not read the whole status again each time
function nsElapsedTick(res, host, current) {
  const live = nsBusyOf(res);
  if (live && !res.etick) {
    res.etick = setInterval(() => {
      const p = host.querySelector(".ns-elapsed");
      if (current() !== res || !nsBusyOf(res)) { clearInterval(res.etick); res.etick = null; }
      else if (p) p.textContent = nsElapsedText(res);
    }, 1000);
  } else if (!live && res.etick) { clearInterval(res.etick); res.etick = null; }
}
// what both forms show for a session that is queued: the same words; opts: steps (the create's own steps), about (what it is), note
function nsQueuedKids(res, opts) {
  const kids = [], failed = res.state === "failed";
  const headline = { queued: "app.ns.st.queued", starting: "app.ns.st.starting", ready: "app.ns.st.ready", failed: "app.ns.st.failed", late: "app.ns.st.late" }[res.state];
  const state = el("div", { class: "ns-state " + (failed ? "failed" : res.state), text: `${res.name}: ${headline ? tl(headline) : res.state}` });
  if (res.state === "ready") {
    // a plain in-page link: the click goes through go() ("selection, address, history"), which closes the
    // drawer by its history entry before it opens the session. Beside the headline: the main thing on the screen
    kids.push(el("div", { class: "ns-top" }, state,
      el("a", { class: "ns-link ns-open", href: viewHref("#s=" + encodeURIComponent(res.name), "s/" + encodeURIComponent(res.name)) }, document.createTextNode(tl("app.ns.open") + " "), el("span", { class: "ns-key", text: res.name }))));
  } else kids.push(state);
  kids.push(nsProgressList(res));
  if (opts.steps) kids.push(opts.steps);
  if (res.state === "queued" || res.state === "starting") kids.push(el("p", { text: nsWaitText(res.state === "starting" ? "running" : res.opState, res.behindLine) }));
  else if (failed) kids.push(el("p", { text: tl("app.ns.notStarted", { tell: tellHelp() }) }),
    el("p", { class: "ns-hint ns-result", text: tl("app.ns.result", { state: res.opState, result: res.opResult || tl("app.ns.noResult") }) }));
  else if (res.state === "late") kids.push(el("p", { text: nsLateText(res.opState) }));
  if (opts.note) kids.push(opts.note);
  const meta = [];
  if (opts.about) meta.push(el("p", { class: "ns-hint ns-about", text: opts.about }));
  if (nsBusyOf(res) || res.state === "ready") meta.push(el("p", { class: "ns-hint ns-elapsed", "aria-live": "off", text: nsElapsedText(res) }));
  meta.push(el("p", { class: "ns-hint ns-op", text: tl("app.ns.op", { op: res.op }) }));
  kids.push(el("div", { class: "ns-meta" }, ...meta));
  return kids;
}
// Open takes the focus once, so Enter opens the session (not while the person is typing in a field of the form)
function nsFocusOpen(host, res) {
  if (res.state !== "ready" || res.focused) return;
  const a = host.querySelector("a.ns-open");
  const at = document.activeElement;
  if (!a || !a.getClientRects().length || (at && /^(INPUT|TEXTAREA|SELECT)$/.test(at.tagName))) return;
  res.focused = true;
  a.focus();
}
// the steps of a create with more than the spawn in it, each with its state in words (never a colour alone)
function nsStepsList(steps) {
  if (!steps || steps.length < 2) return null;
  const words = { todo: "app.ns.sw.todo", active: "app.ns.sw.active", done: "app.ns.pr.done", failed: "app.ns.sw.failed", waiting: "app.ns.sw.waiting" };
  return el("ol", { class: "ns-steps" }, ...steps.map((s) => {
    let label = typeof s.label === "function" ? s.label() : s.label;
    if (s.id === "make" && s.state === "active") label = tl("app.ns.step.making", { n: Math.max(0, Math.round((Date.now() - (s.since || Date.now())) / 1000)) });
    return el("li", { class: "ns-step " + s.state }, el("span", { class: "ns-step-label", text: label }), el("span", { class: "ns-step-state", text: words[s.state] ? tl(words[s.state]) : s.state }));
  }));
}
function nsRenderStatus() {
  const res = ns.result, kids = [];
  const line = (cls, text) => el("div", { class: "ns-state " + cls, text });
  if (!res) { nsEl.status.replaceChildren(); return; }
  if (res.kind === "working") {
    kids.push(line("pending", tl("app.ns.nameWorking", { name: res.name })), nsStepsList(res.steps) || el("p", { class: "ns-hint", text: tl("app.ns.asking") }));
    if (res.wait) kids.push(el("p", { class: "ns-hint", text: typeof res.wait === "function" ? res.wait() : res.wait }));
  } else if (res.kind === "queued") {
    kids.push(...nsQueuedKids(res, {
      steps: nsStepsList(res.steps),
      about: res.role === "none" ? tl("app.ns.aboutNone", { project: res.project }) : tl("app.ns.about", { role: res.role, project: res.project }),
      note: res.pageOwed ? el("p", { class: "ns-hint", text: tl("app.ns.pageOwed") }) : null,
    }));
    nsElapsedTick(res, nsEl.status, () => ns.result);
  } else if (res.kind === "failed") {
    // the refusal first and whole, in the server's own words (a failed create must show why), then what to do about it
    const who = res.failedStep && res.failedStep !== "spawn" ? "stackshot" : "sala";
    const words = typeof res.words === "function" ? res.words() : res.words;
    kids.push(line("failed", `${res.name ? res.name + ": " : ""}${tl(res.failedStep === "spawn" || !res.failedStep ? "app.ns.notQueued" : "app.ns.stopped")}`), nsStepsList(res.steps),
              el("p", { class: "ns-reason", text: tl("app.ns.why", { who }) }), el("div", { class: "ns-pre" }, el("pre", { class: "ns-why", text: res.error })),
              words && words !== res.error ? el("p", { text: words }) : null);
    if (res.steps && res.steps.some((s) => s.state === "done") && res.steps.length > 1) kids.push(el("p", { class: "ns-hint", text: tl("app.ns.again") }));
  }
  nsEl.status.replaceChildren(...kids.filter(Boolean));
  nsOwnSeen();
  if (res.kind === "queued") nsFocusOpen(nsEl.status, res);
  if (nsEl.submit.getAttribute("aria-busy") !== String(nsBusyOf(res) || ns.pending)) nsValidate();   // Start's button follows the session's progress
}
// The page at /new is shown and hidden by the route (setNewPage, "selection, address, history"): nsShow when it is drawn,
// nsHide when another view takes the main area. What was typed and the last result stay in the page across the two.
function nsShow() {
  if (ns.open) return;
  ns.open = true;
  if (!ns.scope) { ns.scope = nsFirstScope(); nsRenderScopes(); }
  nsValidate();
  nsRenderStatus();
  const stale = !ns.listedAt[ns.scope] || Date.now() - ns.listedAt[ns.scope] > NS_OPTIONS_MS;
  Promise.all([nsLoadOptions(), stale ? nsLoadProjects() : (nsRenderProjects(), null)]);
  (narrow() ? nsEl.pane : nsEl.filter).focus({ preventScroll: true });   // no keyboard pops up on a phone until a field is tapped
}
SalaI18n.onChange(() => {
  sdSetNote(sdNote);
  if (sdEl.submit.getAttribute("aria-busy") === "true") sdEl.submit.removeAttribute("aria-busy");
  sdValidate();
  sdRenderStatus();
  if (ns.options) nsFillFixed();
  if (ns.scope) { nsRenderScopes(); nsRenderProjects(); }
  if (nsEl.submit.getAttribute("aria-busy") === "true") nsEl.submit.removeAttribute("aria-busy");
  nsValidate();
  nsRenderStatus();
});
function nsHide() { ns.open = false; }

/* QUICK SESSIONS (called side conversations inside sala and in the API: `side`, `fork_of`, `item`; docs/side-sessions.md;
   renamed on the page). The New session page's other form (#sd-form, shown while the address is /side…): a short
   talk with the owner started in one step, through the same queue as the New session form (POST api/spawn with side: true). Two fields,
   BOTH OPTIONAL and independent, each a picker built like the project box (a one-line summary with an arrow, a search box, a header
   row and a list; a typed id is accepted too):
   · BOARD ITEM: a fresh session scoped to the item's project page. The list is the open items of the live sessions that the page
     already has (api/board-items); any other id can be typed. The item's project and owner are looked up (api/spawn/item) and fill
     the project and agents fields, which show only for an item without a fork.
   · SESSION TO FORK: the live sessions the page lists. The new session continues that one's conversation.
   Either alone, or both (a fork about an item): sala's backend needs one of the two to know what the talk is about (a start with
   neither has no page to scope it to and no conversation to continue; lib/spawn.sh), so the form says so and keeps Start off until
   one is chosen. The Discuss link of stackshot, <sala's address>/side?<id> (e.g. https://sala.example.com/side?item%2338), opens the form with the item chosen. The id is
   everything after "side?" up to the first "&", whatever it looks like: <board name>#N (ops#9023), the older board#N, an older sN, a temporary board-tmp-box#N (it may itself hold a
   "#", written %23; a bare one is read too, and so is the older link /#side=<id>). The link side?from:<name> opens it with that session chosen (no button in the session header: its fold is measured to the
   pixel). A blank name is the suggested one (<prefix>-side-<word><nn>, api/spawn/suggest?side=1). */
const SD_ITEM_RE = /^(?:[A-Za-z][A-Za-z0-9_-]*#[a-z]?\d+|[a-z]\d+)$/;   // <board name>#N (ops#9023, the older board#N, a temporary board-tmp-box#N) or an older sN
const SD_NAME_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const SD_PROJECT_RE = /^[a-z]+\/[a-z0-9]/;
const sdEl = { form: $("#sd-form"), item: $("#sd-item"), project: $("#sd-project"), agents: $("#sd-agents"), fork: $("#sd-fork"),
  name: $("#sd-name"), nameErr: $("#sd-name-err"), mandate: $("#sd-mandate"), submit: $("#sd-submit"), pending: $("#sd-pending"),
  status: $("#sd-status"), note: $("#sd-note"), need: $("#sd-need"), extra: $("#sd-item-extra"),
  projects: $("#sd-projects"), itemPick: $("#sd-item-pick"), forkPick: $("#sd-fork-pick") };
let sdNote = null;
function sdSetNote(fn) { sdNote = fn; sdEl.note.textContent = fn ? fn() : ""; }
const sd = { applied: null, pending: false, result: null, track: null, tick: null, nameEdited: false, suggestSeq: 0, lookupSeq: 0 };
const sdItemId = () => sdEl.item.value.trim();
const sdForkName = () => sdEl.fork.value.trim();
function sdDecode(t) { try { return decodeURIComponent(t); } catch { return t; } }
// the view "#side=<id>[&project=<key>&agents=<a,b>]" or "#side=from:<name>" (the address side?…, address.js) -> { kind, item | from, project, agents }; an empty value is the blank form.
// The id is everything up to the first "&" (an id has none), and it may hold "#".
function sdParse(h) {
  const rest = h.slice("#side=".length), amp = rest.indexOf("&");
  const main = sdDecode(amp < 0 ? rest : rest.slice(0, amp)).trim();
  const extra = new URLSearchParams(amp < 0 ? "" : rest.slice(amp + 1));
  const out = { project: (extra.get("project") || "").trim(), agents: (extra.get("agents") || "").trim() };
  if (main.startsWith("from:")) return { ...out, kind: "fork", from: main.slice(5).trim() };
  return { ...out, kind: "item", item: main };
}

/* A picker for the quick session's two fields: the project box's look (nsPick's one-line summary with an arrow, a search box, a
   header row, the list), for any list. cfg: noun, none (the summary of an empty field), placeholder, head [name column, description
   column], empty / noMatch (the list's words), rows() -> [{key, name, desc}], typed(text) -> a row for text that is not in the
   list but is a valid value, or null, onChange(key). `set` and `clear` do not call onChange (the caller is the one changing). */
function nsPicker(host, cfg) {
  const st = { key: "", row: null, open: false };
  const sum = el("button", { class: "ns-sum", type: "button", "aria-expanded": "false", "aria-haspopup": "listbox" });
  const clear = el("button", { class: "ns-clear", type: "button", hidden: true, text: "×" });
  const search = el("input", { type: "search", autocapitalize: "off", spellcheck: "false" });
  const list = el("div", { class: "ns-list", role: "listbox", tabindex: "-1" });
  const hk = el("span", { class: "ns-hk" }), ht = el("span", { class: "ns-ht" });
  const panel = el("div", { class: "ns-panel", hidden: true }, search, el("div", { class: "ns-head" }, hk, ht), list);
  host.replaceChildren(el("div", { class: "ns-pickrow" }, sum, clear), panel);
  const opt = (r, typed) => el("button", { class: "ns-opt" + (typed ? " ns-new" : ""), type: "button", role: "option", "aria-selected": String(r.key === st.key), "data-key": r.key,
                                           onclick: () => choose(r) },
    el("span", { class: "ns-key", text: r.name }), r.desc ? el("span", { class: "ns-title", text: r.desc }) : null);
  function render() {
    const noun = tl(cfg.noun), nouns = tl(cfg.nouns);
    clear.title = tl("app.pick.clear", { noun }); clear.setAttribute("aria-label", clear.title);
    search.placeholder = tl(cfg.placeholder); search.setAttribute("aria-label", tl("app.pick.search", { nouns }));
    list.setAttribute("aria-label", nouns);
    hk.textContent = tl(cfg.head[0]); ht.textContent = tl(cfg.head[1]);
    const q = search.value.trim(), all = cfg.rows();
    const hit = all.filter((r) => !q || [r.key, r.name, r.desc].some((x) => (x || "").toLowerCase().includes(q.toLowerCase())));
    const typed = q && !all.some((r) => r.key === q) ? cfg.typed(q) : null;
    const rows = hit.map((r) => opt(r, false));
    if (typed) rows.push(opt(typed, true));
    if (!rows.length) rows.push(el("div", { class: "ns-empty", text: tl(q ? cfg.noMatch : cfg.empty) }));
    list.replaceChildren(...rows);
    panel.hidden = !st.open;
    sum.setAttribute("aria-expanded", String(st.open));
    sum.title = tl(st.open ? "app.pick.fold" : "app.pick.show", { noun });
    const r = st.key ? st.row || { key: st.key, name: st.key, desc: "" } : null;
    sum.setAttribute("aria-label", r ? tl(st.open ? "app.pick.sumFold" : "app.pick.sumShow", { noun, what: r.name + (r.desc ? ", " + r.desc : "") }) : tl("app.pick.sumNone", { noun, none: tl(cfg.none) }));
    sum.replaceChildren(...(r ? [el("span", { class: "ns-key", text: r.name }), r.desc ? el("span", { class: "ns-title", text: r.desc }) : null].filter(Boolean) : [el("span", { class: "ns-none", text: tl(cfg.none) })]));
    clear.hidden = !r;
  }
  function choose(r) {
    st.key = r.key; st.row = r; st.open = false; search.value = "";
    render();
    sum.focus({ preventScroll: true });
    cfg.onChange(st.key);
  }
  sum.addEventListener("click", () => { st.open = !st.open; render(); if (st.open && !narrow()) search.focus({ preventScroll: true }); });
  clear.addEventListener("click", () => { st.key = ""; st.row = null; render(); cfg.onChange(""); });
  search.addEventListener("input", render);
  search.addEventListener("keydown", (e) => {   // Enter picks the first row shown, and never submits the form
    if (e.key !== "Enter" || e.isComposing) return;
    e.preventDefault();
    const first = list.querySelector(".ns-opt");
    if (first) first.click();
  });
  SalaI18n.onChange(render);
  render();
  return {
    get value() { return st.key; },
    set(key) { st.key = key || ""; st.row = key ? cfg.rows().find((r) => r.key === key) || null : null; st.open = false; search.value = ""; render(); },
    render,
  };
}
// the open board items the page knows: those of the live sessions (api/board-items), one row per item, newest number first
function sdItemRows() {
  const seen = new Map();
  for (const [session, b] of Object.entries(board.sessions || {})) {
    for (const i of (b && b.items) || []) {
      if (!i.id || !SD_ITEM_RE.test(i.id)) continue;
      const r = seen.get(i.id) || { key: i.id, name: i.id, subject: i.subject || "", owners: [] };
      r.owners.push(session);
      seen.set(i.id, r);
    }
  }
  const num = (id) => Number((/#(\d+)$/.exec(id) || [0, 0])[1]);
  return [...seen.values()].sort((a, b) => num(b.key) - num(a.key) || a.key.localeCompare(b.key))
    .map((r) => ({ key: r.key, name: r.name, desc: [r.subject, r.owners.length ? `(${r.owners[0]})` : ""].filter(Boolean).join(" ") }));
}
// the running sessions the page lists, by name; a row says its project and role
function sdSessionRows() {
  return [...state.byName.values()].sort((a, b) => a.name.localeCompare(b.name))
    .map((s) => ({ key: s.name, name: s.name, desc: [s.project, s.role, s.status].filter(Boolean).join(" · ") }));
}
const sdItemPick = nsPicker(sdEl.itemPick, {
  noun: "app.pick.item.noun", nouns: "app.pick.item.nouns", none: "app.pick.none", placeholder: "app.pick.item.ph", head: ["app.pick.item.hk", "app.pick.item.ht"],
  empty: "app.pick.item.empty", noMatch: "app.pick.item.noMatch",
  rows: sdItemRows, typed: (t) => (SD_ITEM_RE.test(t) ? { key: t, name: t, desc: tl("app.pick.item.typed") } : null),
  onChange: (key) => sdChanged("item", key) });
const sdForkPick = nsPicker(sdEl.forkPick, {
  noun: "app.pick.session.noun", nouns: "app.pick.session.nouns", none: "app.pick.none", placeholder: "app.pick.session.ph", head: ["common.session", "app.pick.session.ht"],
  empty: "app.pick.session.empty", noMatch: "app.pick.session.noMatch",
  rows: sdSessionRows, typed: (t) => (SD_NAME_RE.test(t) && t.length <= 48 ? { key: t, name: t, desc: tl("app.pick.session.typed") } : null),
  onChange: (key) => sdChanged("fork", key) });
// the user chose (or cleared) one of the two: the name is suggested again, an item is looked up
function sdChanged(which, key) {
  if (which === "item") { sdEl.item.value = key; sdEl.project.value = ""; sdEl.agents.value = ""; sdSetNote(null); }
  else sdEl.fork.value = key;
  sdEl.name.value = ""; sd.nameEdited = false;
  sdValidate();
  if (which === "item" && key) sdLookup().then(sdSuggest); else sdSuggest();
}
// the address decides which form the page shows; its values are put into the form once per address (route() calls again for the same one)
function sdMode() {
  const on = sideHash();
  document.body.classList.toggle("side-mode", on);
  const t = tl(on ? "ui.ns.quick" : "ui.newSession");
  setTitle(t);
  $("#title .name").textContent = t;
  for (const [id, current] of [["#np-new", !on], ["#np-quick", on]]) {   // the switch at the top of the page, the same on both forms
    const a = $(id);
    if (current) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
  if (!on) { sd.applied = null; return; }
  if (sd.applied === here()) return;
  sd.applied = here();
  sdApply(sdParse(here()));
}
async function sdApply(p) {
  sdEl.name.value = ""; sd.nameEdited = false;
  sdSetNote(null);
  sdEl.item.value = p.kind === "item" ? p.item || "" : "";
  sdEl.fork.value = p.kind === "fork" ? p.from || "" : "";
  sdEl.project.value = p.kind === "item" ? p.project || "" : "";
  sdEl.agents.value = p.kind === "item" ? p.agents || "" : "";
  sdItemPick.set(sdEl.item.value);
  sdForkPick.set(sdEl.fork.value);
  sdFillLists();
  sdValidate();
  if (sdItemId()) await sdLookup();
  sdSuggest();
}
// the project pages the project field offers
async function sdFillLists() {
  const o = await nsLoadOptions();
  sdEl.projects.replaceChildren(...((o && o.projects) || []).map((x) => el("option", { value: x.key, label: x.title || "" })));
}
// the item's project and owner from stackshot, into the fields still empty
async function sdLookup() {
  const seq = ++sd.lookupSeq, id = sdItemId();
  if (!SD_ITEM_RE.test(id)) return;
  sdSetNote(() => tl("app.sd.looking", { id }));
  try {
    const r = await apiFetch(`api/spawn/item?id=${encodeURIComponent(id)}`, { cache: "no-store" });
    const d = await r.json().catch(() => ({}));
    if (seq !== sd.lookupSeq) return;
    if (!r.ok || !d.ok) { sdSetNote(() => tl("app.sd.lookFail", { id, why: d.error || "HTTP " + r.status })); sdValidate(); return; }
    if (!sdEl.project.value.trim() && d.project) sdEl.project.value = d.project;
    if (!sdEl.agents.value.trim() && d.owner) sdEl.agents.value = d.owner;
    sdSetNote(() => tl("app.sd.found", { item: (d.item || id) + (d.status && d.status !== "open" ? " (" + d.status + ")" : ""), project: d.project || tl("app.sd.unknown"), owner: d.owner ? tl("app.sd.owner", { owner: d.owner }) : "" }));
  } catch (e) {
    if (seq === sd.lookupSeq) sdSetNote(() => tl("app.sd.lookErr", { id }));
  }
  sdValidate();
}
async function sdSuggest() {
  const seq = ++sd.suggestSeq, fork = sdForkName(), project = sdEl.project.value.trim();
  if (sd.nameEdited || (!fork && !project)) return;
  const q = fork ? `fork_of=${encodeURIComponent(fork)}` : `project=${encodeURIComponent(project)}`;
  for (let i = 0; i < 3; i++) {   // sala never suggests a name it knows to be taken; the page also skips a running session's name
    try {
      const r = await apiFetch(`api/spawn/suggest?side=1&${q}`, { cache: "no-store" });
      const d = await r.json().catch(() => ({}));
      if (seq !== sd.suggestSeq || sd.nameEdited || !r.ok || !d.name) return;
      if (state.byName.has(d.name)) continue;
      sdEl.name.value = d.name;
      sdValidate();
      return;
    } catch { return; /* the name stays blank: sala suggests one at submit */ }
  }
}
// what the form still needs, in words: one of the two fields is needed (the backend's rule), a board item alone needs its project
function sdNeed() {
  const item = sdItemId(), fork = sdForkName();
  if (!item && !fork) return tl("app.sd.needOne");
  if (item && !SD_ITEM_RE.test(item)) return tl("app.sd.badItem");
  if (fork && !SD_NAME_RE.test(fork)) return tl("app.sd.badName");
  if (!fork && !SD_PROJECT_RE.test(sdEl.project.value.trim())) return tl("app.sd.needProject");
  return "";
}
function sdValidate() {
  const name = sdEl.name.value.trim();
  let err = "";
  if (name && (!SD_NAME_RE.test(name) || !name.includes("-side-") || name.length > 48)) err = tl("app.sd.nameRule");
  else if (name && state.byName.has(name)) err = tl("app.sd.nameTaken", { name });
  sdEl.nameErr.textContent = err;
  sdEl.extra.hidden = !(sdItemId() && !sdForkName());   // the project and the agents belong to an item without a fork
  const need = sdNeed();
  sdEl.need.textContent = need;
  const busy = nsBusyOf(sd.result);
  const ok = !err && !need && !sd.pending && !busy;
  nsBusyButton(sdEl.submit, busy || sd.pending);
  sdEl.submit.disabled = !ok;
  return ok;
}
async function sdSubmit(e) {
  e.preventDefault();
  if (sd.pending || !sdValidate()) return;
  const fork = sdForkName(), item = sdItemId(), body = { side: true };
  if (fork) { body.fork_of = fork; if (item) body.item = item; }
  else {
    body.project = sdEl.project.value.trim(); body.item = item;
    if (sdEl.agents.value.trim()) body.agents = sdEl.agents.value.trim();
  }
  if (sdEl.name.value.trim()) body.name = sdEl.name.value.trim();
  if (sdEl.mandate.value.trim()) body.mandate = sdEl.mandate.value;
  sd.pending = true; sdEl.pending.hidden = false; sdValidate();
  sdStopTrack();
  sd.result = { kind: "working" };
  sdRenderStatus();
  const out = await nsPost("api/spawn", body);
  if (out.status === 202 && out.d.ok) {
    sd.result = { kind: "queued", op: out.d.op, name: out.d.name, since: Date.now(), state: "queued", opState: "", opResult: "" };
    sdTrack();
  } else {
    sd.result = { kind: "failed", error: String(out.d.error || `HTTP ${out.status}`) };
  }
  sd.pending = false; sdEl.pending.hidden = true;
  sdRenderStatus(); sdValidate();
}
function sdOwnSeen() {   // as nsOwnSeen, for the quick session form
  const res = sd.result;
  if (!res || res.kind !== "queued" || res.ownSeen || !(state.byName.has(res.name) || res.state === "ready")) return;
  res.ownSeen = true;
  if (sdEl.name.value.trim() !== res.name) return;
  sd.suggestSeq++; sd.nameEdited = false;
  sdEl.name.value = "";
  sdValidate();
}
function sdStopTrack() { if (sd.track) { clearTimeout(sd.track); sd.track = null; } }
async function sdTrack() {
  sdStopTrack();
  const res = sd.result;
  if (!res || res.kind !== "queued") return;
  if (await nsPollStep(res, sdRenderStatus) || sd.result !== res) return;
  sd.track = setTimeout(sdTrack, nsPollDelay(Date.now() - res.since));
}
function sdRenderStatus() {
  const res = sd.result, kids = [], line = (cls, text) => el("div", { class: "ns-state " + cls, text });
  if (!res) { sdEl.status.replaceChildren(); return; }
  if (res.kind === "working") kids.push(line("pending", tl("app.sd.asking")));
  else if (res.kind === "failed") kids.push(line("failed", tl("app.sd.notStarted")), el("p", { text: tl("app.sd.failedHelp", { tell: tellHelp() }) }),
    el("p", { class: "ns-hint ns-reason", text: tl("app.ns.why", { who: "sala" }) }), el("div", { class: "ns-pre" }, el("pre", { class: "ns-why", text: res.error })));
  else {
    kids.push(...nsQueuedKids(res, {}));
    nsElapsedTick(res, sdEl.status, () => sd.result);
  }
  sdEl.status.replaceChildren(...kids);
  sdOwnSeen();
  if (res.kind === "queued") nsFocusOpen(sdEl.status, res);
  if (sdEl.submit.getAttribute("aria-busy") !== String(nsBusyOf(res) || sd.pending)) sdValidate();   // Start's button follows the session's progress
}
sdEl.form.addEventListener("submit", sdSubmit);
for (const f of [sdEl.agents, sdEl.mandate]) f.addEventListener("input", sdValidate);
sdEl.project.addEventListener("input", () => { sdValidate(); clearTimeout(sd.sugTimer); sd.sugTimer = setTimeout(sdSuggest, 400); });
sdEl.name.addEventListener("input", () => { sd.nameEdited = sdEl.name.value.trim() !== ""; sdValidate(); });
// typing filters the listed rows at once; once it settles, stackshot is asked for the hidden matches of the text
nsEl.filter.addEventListener("input", () => {
  if (ns.pickedNew && !ns.nameEdited) nsEl.name.value = "";
  nsRenderProjects();
  if (ns.pickedNew) { nsSuggest(); nsValidate(); }
  clearTimeout(ns.qTimer);
  ns.qTimer = setTimeout(() => { if (nsEl.filter.value.trim() || ns.hiddenRows.length) nsLoadProjects(); }, NS_QUERY_MS);
});
// Enter in the box picks the first project shown (else the new-project row when a name is typed), never submits the form
nsEl.filter.addEventListener("keydown", (e) => {
  if (e.key !== "Enter" || e.isComposing) return;
  e.preventDefault();
  const first = nsEl.list.querySelector(".ns-opt:not(.ns-new):not([disabled])");
  if (first) nsPick(first.dataset.key);
  else if (ns.scope !== NS_ALL && nsNewDraft().slug) nsPickNew();
});
for (const r of document.querySelectorAll('input[name="ns-role"]')) r.addEventListener("change", () => { nsSuggest(); nsValidate(); });
nsEl.name.addEventListener("input", () => { ns.nameEdited = true; nsValidate(); });
nsEl.mandate.addEventListener("input", nsValidate);   // no keydown handler: Enter and Tab stay the browser's (a Korean IME needs them)
nsEl.model.addEventListener("change", nsValidate);
nsEl.modelOther.addEventListener("input", nsValidate);
nsEl.summary.addEventListener("click", () => nsFold(!ns.folded));   // the arrow: fold or open the project box
nsEl.form.addEventListener("submit", nsSubmit);

/* ---------- selection, address, history ----------
   /s/<name> opens a session, /usage the Usage page; the bare root opens the default view in a wide browser (the address
   is rewritten to it in place), a phone or the installed app opens on the view it was last on (below). Every view's address
   is a path (static/address.js, which also reads the addresses of before, /#s=<name>); the code below names a view by its short
   "#..." form (#s=<name>, #sessions), reads the shown one with here() and writes the address in one place, navWrite.

   What Back does. One rule, on every screen and width: Back closes the open panel, menu or dialog first; else it goes to
   the page shown before; it leaves sala only from the first screen (the one the app or the tab opened on).
   - A page: every view go() opens is an entry (a tab, a session, a list page, a board page, a link, a search
     result), so Back and Forward walk the pages seen. A redirect, a filter and the launch rewrite the entry in place.
   - A layer is something laid over the view. Each open layer is one pushed entry, with the same URL and the layers named
     in history.state, so one Back closes one layer. A layer closed another way (its button, the scrim, Escape) has its
     entry popped at once, so the next Back is not spent on an entry that changes nothing. The drawer (a phone only; on a
     wide screen the sidebar is part of the page) and the Waiting item sheet push their own.
   - The menus and popovers (POPUPS, below) are layers too, on a phone or a touch screen. Their code knows nothing of
     history: syncPopups() sees them open and close on the page and the entries follow. So are the board's item panel,
     on any screen, and a panel the address itself named (/board?item=…): closed by its own button, the address goes
     back to the page under it (syncViewPanel).
   Entries are pushed after taps only: a browser skips entries pushed without a user gesture (Chromium's history
   manipulation intervention). A navigation while a layer is open first goes back under the layers (nav.pending), then
   pushes; the entries popped stay ahead as Forward entries, as after any Back (no API truncates them without a push), and
   Forward re-opens a drawer or a sheet (a popup is not re-opened: its entry is popped again).
   Layers are a registry (defineLayer): the history primitives and the handlers know no kind by name, so another is one
   more defineLayer.
   A phone or the installed app opens on the view it was last on (localStorage salaweb.lastView3, written on every view),
   with the sidebar closed: a session still live, else the default view (address.js fallback). The result is written to the
   launch entry, so a reload keeps it. A wide browser has no last view to keep: on the bare root it opens on the default,
   written over the launch entry with replaceState (no entry added, so the nav base is that view and Back from it leaves
   sala, as for a /usage deep link). A deep link (/s/<name>, /usage) wins over it. A reload with layers recorded leaves them (the
   entries under the page are walked back over at once): Back then leaves, with no dead entry under it.
   An address change sala did not make (an old "#..." address typed into the open page, a script; every link in the page goes through go) arrives as the
   browser's own pushed entry with no state. It is taken as it is and recorded. history.state is {sala: {layers, idx, under}},
   idx growing with every push so a popstate knows whether it travelled back or forward; layers the open layers, bottom
   first ("drawer"); under the view of the entry below, where go() pushed this one. An entry of an earlier build may also list an items sheet ({sheet: name}), a layer that is gone: navRecord drops what is not defined. An entry of the first build (depth, base, overlays) reads as no layers. The
   Chat/Terminal toggle touches no history.
   In the Android app (IN_APP) Back follows Android's navigation instead of the pages seen ("the app's Back stack", below).
   Tests: tests/test_back_button.py, tests/test_back_rule_ui.py, tests/test_app_back_ui.py. */
// the shown view, as its "#..." form ("" for none)
function here() { return SalaAddress.here(); }
function hashName(h = here()) {
  // the chat view's address names the chat session (a view of the page, not of the terminal)
  if (h === "#chat") return V3 ? chatRowName(chatSessionName()) : null;
  const m = /(?:^|&)s=([^&]*)/.exec(h.slice(1));
  if (!m) return null;
  try { return decodeURIComponent(m[1]); } catch { return m[1]; }
}
// /search?q=…: the Search results page, a page of its own (search.js); the query and the filters are in the address
const searchHash = (h = here()) => h === "#search" || h.startsWith("#search?");
const harnessHash = (h = here()) => h === "#harness";                // the Harness page, a page of its own (harness.js)
const termHash = (h = here()) => h.startsWith("#shell=");           // the terminal page at /shell?arg= (showTermPage)
// the Jobs page, a page of its own (jobs.js), and a job's own page /jobs/<name> (#job=<name>: its run history, the same pane)
function jobHashName(h = here()) {
  const m = /^#job=([^&]+)(?:&on=[^&]+)?$/.exec(h);
  if (!m) return null;
  try { return decodeURIComponent(m[1]); } catch { return m[1]; }
}
function jobHashMachine(h = here()) {   // the machine a job's address names (#job=<name>&on=<machine>), "" for an address without one (the older form)
  const m = /^#job=[^&]+&on=([^&]+)$/.exec(h);
  if (!m) return "";
  try { return decodeURIComponent(m[1]); } catch { return m[1]; }
}
const jobsHash = (h = here()) => h === "#jobs" || jobHashName(h) !== null;
const boardShown = (h = here()) => h.startsWith("#board=") && !!SalaAddress.board.src(h);   // a page of the board, shown in the shell's frame (showBoardPage); with no board on this page's origin the address is no view, and opens the default
const machinesHash = (h = here()) => h === "#machines";            // the Machines page
const usageHash = (h = here()) => h === "#usage";                    // the Usage analysis page
const agentsHash = (h = here()) => h === "#sessions";                // the Agents page
const PAGE_HASHES = ["#sessions", "#machines", "#usage"];   // the three pages of the one pane (#overview-pane)
const overviewHash = () => PAGE_HASHES.includes(here());
// /lane/<id>: a lane's details page, a view of the Overview's pane; null for any other view
function laneHashId(h = here()) {
  const m = /^#lane=([^&]*)$/.exec(h);
  if (!m) return null;
  try { return laneNorm(decodeURIComponent(m[1])) || null; } catch { return laneNorm(m[1]) || null; }
}
const overviewFamily = () => overviewHash() || laneHashId() !== null;
// /new: the New session page, a view of its own in the main area (not a layer: it has a link, so a reload and a
// shared link open it); every in-page navigation to it is an entry (go), so Back returns to the view it was opened from
const sideHash = (h = here()) => h.startsWith("#side=");   // a side conversation: the New session page's other form
const newHash = (h = here()) => h === "#new";
const newPageHash = (h = here()) => newHash(h) || sideHash(h);   // either form of the New session page
// the view last shown, kept across launches (the installed app reopens on it)
const LAST_VIEW = "salaweb.lastView3";
function rememberView(h) { try { localStorage.setItem(LAST_VIEW, h); } catch { /* storage unavailable */ } }
function rememberedView() { try { return localStorage.getItem(LAST_VIEW) || ""; } catch { return ""; } }
let listAsked = null;            // the list read route() started and has no answer of yet
const readList = () => listAsked || (listAsked = loadSessions().finally(() => { listAsked = null; }));
// the page for the address: the overview once, or a session (selectSession is a no-op for the open one)
function route() {
  // a view only Advanced shows, asked for with Advanced off, is replaced in place by the chat's address (v3-advanced.js); the gated pieces of the page are put in or out first
  const away = window.SalaV3Advanced ? SalaV3Advanced.route(here()) : null;
  if (away !== null) navWrite(nav.cur, away, false);
  // the Overview or Jobs page, gone on from before its late scripts are in: the next view is drawn, in place, when they are
  if (SalaLate.waiting() && !jobsHash() && !overviewFamily()) { SalaLate.need(route); return; }
  // a view that draws sessions, reached from one that reads no list (the chat): the list is asked for. A session's page and the New session forms wait for the
  // first one, without which they would say "not running"; the Overview is drawn now and groups when it comes (renderSidebar)
  if (listWanted() && !listFresh()) {
    const wait = !overviewFamily() && (!state.listAt || (hashName() !== null && !state.byName.has(hashName())));
    const read = readList();
    // the list is here: a session named in the address gets its own address (its id), then the view is drawn
    if (wait) { read.then(() => { if (hashName() !== null && SalaAddress.path(here())) navWrite(nav.cur, here(), false); route(); }); return; }
  }
  window.SalaFirstRows?.hand();   // the first rows were drawn before this script (first-rows.js): the view is shown the usual way from here
  if (newPageHash()) { showNewPage(); sdMode(); }
  else if (searchHash()) showSearchPage();
  else if (harnessHash()) showHarnessPage();
  else if (termHash()) showTermPage();
  else if (jobsHash()) showJobsPage();
  else if (boardShown()) showBoardPage();
  else if (overviewFamily()) {
    if (!document.body.classList.contains("overview-open")) showOverview();
    overview.showLane(laneHashId());  // a lane's details page, or (null) the Overview itself
    // a lane's page is drawn over the Agents list
    if (laneHashId() === null) overviewView = here();
    setOverviewTab(laneHashId() !== null || agentsHash() ? "sessions" : machinesHash() ? "machines" : "usage");
    setOverviewTitle();
    window.SalaV3Rail?.paint();   // a page of the same pane: the menu's current row moves
  } else selectSession(hashName());
  if (overviewHash() || hashName()) rememberView(here());
}
// phone portrait in any browser, or the installed app at any width: it launches on the view it was last on, and its
// search results open in place
const phoneOrApp = () => narrow() || window.matchMedia("(display-mode: standalone)").matches;

const NAV_STUCK_MS = 1000;
const nav = { cur: null, restack: null, owed: false, pending: null, busy: null, idx: 0, reload: 0, laneIdx: -1, leaving: false, left: 0 };  // cur: this entry's record; busy: the timer while a history.go is in flight; reload: layers the entry had when the page loaded; laneIdx: the idx of the entry a lane's page was pushed on from the Overview
const layers = {};  // kind -> { isOpen(rec?), show(rec), hide(), close() } ; close is the user's (hides and pops the entry)
const layerKind = (r) => (typeof r === "string" ? r : r && typeof r === "object" ? Object.keys(r)[0] : "");
function defineLayer(kind, impl) { layers[kind] = impl; }
const layerOpen = (r) => { const l = layers[layerKind(r)]; return !!l && l.isOpen(r); };
const navRecord = (s) => {
  const r = s && s.sala;
  if (!r || typeof r !== "object" || typeof r.idx !== "number") return null;
  return { layers: Array.isArray(r.layers) ? r.layers.filter((x) => layers[layerKind(x)]) : [], idx: r.idx, ...(typeof r.under === "string" ? { under: r.under } : {}),
    ...(Array.isArray(r.stack) ? { stack: r.stack } : {}) };
};
function navWrite(st, hash, push) {
  if (hash === nav.entry) { nav.entry = null; if (!push) { st = { ...st, idx: ++nav.idx }; push = true; } }   // a board page opened from a link is an entry in either mode, so Back returns to where the link was
  nav.cur = st;
  try { history[push ? "pushState" : "replaceState"]({ sala: st }, "", SalaAddress.url(hash || "")); }
  catch { /* a browser refusing (too many writes in a row): the page still changes */ }
  SalaAddress.watch();
}
function navBack(n) {
  clearTimeout(nav.busy);
  nav.busy = setTimeout(navStuck, NAV_STUCK_MS);
  // In the app the step is to the page's own entry, by its key: history.go counts a frame's entries too, and would move only the frame
  const entries = IN_APP && window.navigation, to = entries && entries.entries()[entries.currentEntry.index - n];
  if (to) entries.traverseTo(to.key).finished.catch(() => {});   // one that fails brings no popstate: navStuck
  else history.go(-n);
}
function hideLayers() { for (const l of Object.values(layers)) if (l.isOpen()) l.hide(); }
// no popstate came: the entries under this one are not there (a history the browser cut, a record out of step with
// it); carry on from the entry we are on, its layers taken as closed
function navStuck() {
  nav.busy = null;
  hideLayers();
  navWrite({ layers: [], idx: (navRecord(history.state) || nav.cur).idx }, here(), false);
  const h = nav.pending;
  nav.pending = nav.restack = null;
  if (h !== null) go(h); else route();
}
// an in-page navigation to a view (#s=<name>, #sessions): an entry, by the rules above
function go(hash) {
  const st = nav.cur, down = st.layers.length;  // the layer entries on top of this one
  if (nav.busy || down) {
    nav.pending = hash;
    if (!nav.busy) navBack(down);
    return;
  }
  if (IN_APP && hash !== here()) { appGo(hash); return; }
  if (hash === here()) { route(); return; }  // where we are already
  const fromOverview = PAGE_HASHES.includes(shownHash());
  navWrite({ layers: [], idx: ++nav.idx, under: shownHash() }, hash, true);
  // a lane's page opened from the Overview: the entry under it is the Overview, so its Back button is the browser's Back
  nav.laneIdx = fromOverview && laneHashId(hash) !== null ? nav.idx : -1;
  route();
}
/* ---------- the app's Back stack ----------
   In the Android app the entries under a view are its parents, not the pages seen: the chat at the bottom; over it one tab (or another list page), which
   the next tab replaces; over that a detail (a session, a lane, a job, a board item, canvas or project), opened on the list it was picked from, else on the
   list it belongs to. So Back goes up, then to the chat, then leaves the app. The New session, Search and Harness pages lie over whatever opened them.
   Each entry's record holds the views under it (`stack`). A browser keeps its own history: none of this runs there. */
const IN_APP = /\bsalaapp\//.test(navigator.userAgent);
const samePlace = (a, b) => SalaAddress.path(a) === SalaAddress.path(b);
const PANE_VIEWS = ["#sessions", "#machines", "#usage"];   // the views that list sessions and lanes
const passingView = (v) => newPageHash(v) || searchHash(v) || harnessHash(v);
// the list a detail belongs to; null for a view that is no detail
const parentOf = (v) => {
  if (v.startsWith("#s=")) return hashName(v) === chatSessionName() ? null : "#sessions";
  if (laneHashId(v) !== null) return "#sessions";
  if (jobHashName(v) !== null) return "#jobs";
  if (!v.startsWith("#board=")) return null;
  const u = new URL(v.slice("#board=".length).replace(/%(23|25)/g, (m, x) => (x === "23" ? "#" : "%")).replace(/^(?!\/)/, "/"), "http://board");
  const page = /^((?:\/(?!(?:items|canvas|projects|infra)\/)[A-Za-z][\w-]*)?)\/(items|canvas|projects|infra)\/./.exec(u.pathname);
  if (page) return "#board=" + page[1] + (page[2] === "items" ? (page[1] ? "/" : "") : page[2] === "canvas" ? "/canvas" : "/projects");
  return u.searchParams.has("item") ? "#board=" + (u.pathname === "/" ? "" : u.pathname) : null;   // an item named on the board's home
};
// may the detail with this parent lie on `list`, the list it was picked from
const listFor = (list, parent) => searchHash(list) || (parent === "#sessions" ? PANE_VIEWS.includes(list)
  : parent === "#jobs" ? list === "#jobs" : list.startsWith("#board=") && parentOf(list) === null);
// the views from the bottom to `v`, gone to from the top of `from` (empty: the app opened the page on `v`)
const appStack = (from, v) => {
  const home = SalaAddress.fallback(!!chatSessionName());
  const isHome = (x) => x === "" || samePlace(x, home) || (x.startsWith("#s=") && hashName(x) === chatSessionName());
  if (isHome(v)) return [v];
  const parent = parentOf(v);
  let to;
  if (passingView(v)) to = [...(from.length && searchHash(v) && searchHash(from[from.length - 1]) ? from.slice(0, -1) : from), v];
  else if (parent) {
    const i = from.findLastIndex((x) => listFor(x, parent));
    to = i >= 0 ? [...from.slice(0, i + 1), v] : [home, parent, v];
  } else to = [home, v];
  if (!isHome(to[0])) to.unshift(home);
  return to.filter((x, i) => !i || !samePlace(x, to[i - 1]));
};
const appGo = (v) => {
  const from = [...(nav.cur.stack || []), shownHash() || here()], to = appStack(from, v);
  let keep = 0;   // the entry to rewrite: the first that differs, else the last both have
  while (keep < Math.min(from.length, to.length) - 1 && samePlace(from[keep], to[keep])) keep++;
  if (from.length - 1 > keep) { nav.restack = to; navBack(from.length - 1 - keep); return; }   // down to it first; popstate writes the rest
  appWrite(to);
};
// make the entry we are on, and those over it, hold the views of `to` from this depth up
const appWrite = (to) => {
  const at = (nav.cur.stack || []).length;
  nav.entry = null;   // every entry here is written as told
  for (let i = at; i < to.length; i++) {
    if (i === at && samePlace(here(), to[i])) continue;
    navWrite({ layers: [], idx: ++nav.idx, stack: to.slice(0, i), ...(i ? { under: to[i - 1] } : {}) }, to[i], i > at);
  }
  nav.laneIdx = laneHashId(to[to.length - 1]) !== null && PANE_VIEWS.includes(to[to.length - 2]) ? nav.idx : -1;
  route();
};
// the app opened the page on a view (a launch, a tapped notification or link): its parents are put under it. Owed from a while after the load, when the app
// has noted the entry its page arrived on (it then takes Back from the entries over that one for the page's own), and paid on the first entry with no layer
// over it. An entry that has its stack owes nothing, so a reload that came first still gets them
const appArrive = () => {
  if (!nav.owed || nav.busy || nav.cur.layers.length) return;
  nav.owed = false;
  if (!nav.cur.stack) appWrite(appStack([], here()));
};
// Android's Back walks a frame's entries as well as the page's, so in the app a page in the board's frame adds none: its link, GET form, anchor or
// location change is made the shell's own move (which pushes by the rules above), or replaces the frame's page. A state the page pushes itself stays its own step
// What no one can hold (a POST, a link pressed before the frame's page was watched) still leaves an entry: a page the frame comes Back onto is Back from this view
const appHoldFrame = (w) => {
  if (!IN_APP || !w.navigation) return;
  const returned = w.performance.getEntriesByType("navigation")[0]?.type === "back_forward";
  if (returned && !nav.busy && !nav.cur.layers.length && nav.cur.stack?.length && document.body.classList.contains("board-open")) navBack(1);
  w.navigation.addEventListener("navigate", (e) => {
    if (e.navigationType !== "push" || !e.cancelable || e.downloadRequest !== null || e.formData) return;
    const to = new URL(e.destination.url);
    if ((e.destination.sameDocument && !e.hashChange) || !/^https?:$/.test(to.protocol)) return;
    e.preventDefault();
    const view = e.hashChange ? null : SalaAddress.own(to) ?? SalaAddress.board.page(to);
    if (view === null || view === here()) w.location.replace(to.href); else go(view);
  });
};
function pushLayer(r) {
  if (nav.busy) return;  // a pop in flight: this entry is about to go; nothing to put on it
  navWrite({ ...nav.cur, layers: [...nav.cur.layers, r], idx: ++nav.idx }, here(), true);
}
function retagLayer(kind, r) {
  navWrite({ ...nav.cur, layers: nav.cur.layers.map((x) => (layerKind(x) === kind ? r : x)) }, here(), false);
}
function popLayer(kind) {
  const st = nav.cur, top = st.layers[st.layers.length - 1];
  if (top !== undefined && layerKind(top) === kind && !nav.busy) { navBack(1); return; }
  // closed under another layer, or while a pop is in flight: out of this entry's record; its own entry below is
  // then stale, and a Back onto it skips it
  const left = st.layers.filter((x) => layerKind(x) !== kind);
  if (left.length !== st.layers.length) navWrite({ ...st, layers: left }, here(), false);
}
// Escape: the top layer, one per press (the record's order, else whatever is open, the last defined first)
function closeTopLayer() {
  const kinds = [...(nav.cur ? nav.cur.layers : []).map(layerKind).reverse(), ...Object.keys(layers).reverse()];
  const k = kinds.find((x) => layers[x] && layers[x].close && layers[x].isOpen());   // a popup has no close here: it answers Escape itself
  if (k) layers[k].close();
}
// the page's layers as the entry lists them: travelling back, what it does not list closes and an entry listing one
// that is not open is stale and skipped (true); forward, what it lists opens again. late: the answer to sala's own step
// back for a popup already closed, so a popup open now was opened after it and stays (syncPopups() gives it its entry)
function syncLayers(st, back, late) {
  const wanted = (kind) => st.layers.find((x) => layerKind(x) === kind);
  for (const [kind, l] of Object.entries(layers)) if (!wanted(kind) && l.isOpen() && !(late && Object.hasOwn(POPUPS, kind))) l.hide();
  const missing = st.layers.some((x) => !layerOpen(x));
  if (missing && back) { navBack(1); return true; }
  for (const x of st.layers) if (!layerOpen(x)) layers[layerKind(x)].show(x);
  return false;
}
// the view of the page shown now (what route() last drew)
const shownHash = () => (document.body.classList.contains("new-open") ? (sideHash() ? here() : "#new") : document.body.classList.contains("search-open") ? searchAt
  : document.body.classList.contains("harness-open") ? "#harness"
  : document.body.classList.contains("termpage-open") ? "#shell=" + termAt
  : document.body.classList.contains("jobs-open") ? (jobHashName() !== null ? here() : "#jobs")
  : document.body.classList.contains("board-open") ? boardAt
  : document.body.classList.contains("overview-open")
  ? (overview.laneId() !== null ? "#lane=" + encodeURIComponent(overview.laneId()) : overviewView)
  : (state.selected ? (V3 && state.chatOpen ? "#chat" : "#s=" + encodeURIComponent(state.selected)) : ""));
window.addEventListener("popstate", (e) => {
  const was = nav.cur;
  if (!was) return;  // before init: init routes from the address and the state it finds
  const own = !!nav.busy;  // the answer to sala's own history.go
  clearTimeout(nav.busy); nav.busy = null;
  let st = navRecord(e.state);
  if (!st) {
    // an entry without a record (above): the same place again is a same-view navigation that wiped the record, put
    // back; else the entry is taken as it is and recorded
    if (here() === shownHash()) {
      if (SalaAddress.messageOf(location.hash) === null) navWrite(was, here(), false);   // a push's link only gained its fragment (#m=<id>): the hashchange below takes it, and writes the address
      return;
    }
    nav.pending = null;
    st = { layers: [], idx: ++nav.idx, ...(IN_APP ? { stack: [...(was.stack || []), shownHash()] } : {}) };
    navWrite(st, here(), false);
  } else nav.cur = st;
  // a Back that took only a popup's entry, the popup gone already (its part of the page was redrawn under it), showed
  // nothing: it goes one further
  const top = layerKind(was.layers[was.layers.length - 1]);
  const spent = !own && st.idx === was.idx - 1 && Object.hasOwn(POPUPS, top) && !layers[top].isOpen();
  if (syncLayers(st, st.idx < was.idx, own && nav.pending === null)) return;
  if (nav.restack) {
    const to = nav.restack;
    nav.restack = null;
    appWrite(to);
    if (nav.pending === null) return;
  }
  if (nav.pending !== null) { const h = nav.pending; nav.pending = null; go(h); appArrive(); return; }
  if (spent) { navBack(1); return; }
  if (here() !== shownHash()) route();  // a layer's entry has the page's own address: nothing to redraw
  syncPopups();
  appArrive();
});
window.addEventListener("popstate", () => SalaAddress.watch());
// a plain click on a link to one of the page's views is sala's (go); a modified click, another target or
// another address is the browser's. A link with target=_blank still counts when it points at one of sala's own views
// (a link in a reply: every link there is made target=_blank, for the off-origin ones): on a phone the
// installed app would open it in Chrome's in-app view, on a desktop in a new tab, and it should stay in sala. The
// same-origin, own-view test below (SalaAddress.read) is what keeps a stackshot or GitHub link (another origin), a mockup page or the terminal outside.
document.addEventListener("click", (e) => {
  if (e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  const a = e.target.closest("a[href]");
  if (!a || (a.target && a.target !== "_self" && a.target !== "_blank") || a.origin !== location.origin) return;
  // a board's item, canvas or project page opens in the shell's frame, so the rail and the tab bar stay; a new tab or a document load would draw the board's page alone
  // except a row title the board's home, drawn in this page, opens in its item sheet: its script listens after this one and leaves a defaultPrevented click alone
  const view = SalaAddress.read(a) || (a.hasAttribute("download") || window.ssBrief?.takes?.(a) ? null : SalaAddress.board.page(new URL(a.href)));
  if (!view) return;
  if (!SalaAddress.read(a) && view !== here()) nav.entry = view;
  e.preventDefault();
  // the lane page's Back button, when the Overview is the entry under it: the browser's Back, so the history keeps no
  // second Overview entry; else it is the link it looks like
  if (a.id === "ld-back" && nav.laneIdx === nav.cur.idx && !nav.cur.layers.length && !nav.busy) { navBack(1); return; }
  go(view);
});
// the sidebar drawer: a phone's sidebar slides over the page. Open or not is the body's class, whatever the width (the
// widening handler runs after the media query flipped)
const drawerIsOpen = () => document.body.classList.contains("side-open");
function setDrawer(on) {
  const was = drawerIsOpen();
  document.body.classList.toggle("side-open", on);
  if (!on && was && $("#sidebar").contains(document.activeElement)) { const back = [$("#side-open"), $("#v3-rail-open")].find((b) => b && b.offsetParent); if (back) back.focus({ preventScroll: true }); }   // the page hides #side-open: its button in the bar takes the focus
}
function showDrawer() { setDrawer(true); const first = [$("#v3-side-fold"), $("#side-close")].find((b) => b && b.offsetParent); if (first) first.focus({ preventScroll: true }); }   // the page hides #side-close: the toggle at the drawer's top left takes the focus
function openDrawer() { showDrawer(); pushLayer("drawer"); }
function closeDrawer() { setDrawer(false); popLayer("drawer"); }
defineLayer("drawer", { isOpen: drawerIsOpen, show: () => { if (narrow()) showDrawer(); }, hide: () => setDrawer(false), close: closeDrawer });
if (window.SalaV3Item) defineLayer("item", SalaV3Item.layer(pushLayer, popLayer));   // the item sheet (v3-item.js) is a layer, so Back, Escape and Forward are the page's
if (window.SalaV3Profile) defineLayer("profile", SalaV3Profile.layer(pushLayer, popLayer));   // the chat session's profile sheet (v3-profile.js), likewise

/* the menus, popovers and the board's item panel: layers with no code of their own for history. Each says whether it is
   open and how to close it; syncPopups() runs when the page changes and keeps the entries in step. One drawn inside
   another is listed after it. */
const expanded = (sel) => [...document.querySelectorAll(sel)].find((b) => b.getAttribute("aria-expanded") === "true" && b.getClientRects().length) || null;
const pressed = (sel) => ({ isOpen: () => !!expanded(sel), hide: () => { const b = expanded(sel); if (b) b.click(); } });
const boardPanel = () => (window.SalaBoardFragment ? SalaBoardFragment.panel() : null);
const POPUPS = {
  // the panel a tap opened on the board's page; one the address names is the view itself (syncViewPanel)
  boardItem: {
    isOpen: () => !!boardPanel() && !SalaBoardFragment.namesItem(),
    hide: () => { const p = boardPanel(), x = p && p.querySelector('[data-bact="close"]'); if (x) x.click(); },
  },
  shell: { isOpen: () => (narrow() || !!window.salaApp) && !!shell.open, hide: () => setShell(false) },
  topMenu: { isOpen: () => document.body.classList.contains("top-menu-open"), hide: () => setTopMenu(false) },
  account: pressed("#v3-acc-row"),
  colors: pressed("#ct-btn"),
  attach: pressed(".attach-btn"),
  rowMenu: { isOpen: () => !!rowMenu, hide: () => closeRowMenu() },
  picker: pressed(".ns-sum[aria-haspopup]"),
  help: pressed(".exp-help, .wait-help, .send-now-help, .hx-tip, .jb-th, .jb-flagb, .v3-tip-btn"),
  waiting: pressed(".wait-tab"),
};
for (const [kind, p] of Object.entries(POPUPS)) defineLayer(kind, { isOpen: p.isOpen, show: () => {}, hide: p.hide });
const touchUI = () => narrow() || window.matchMedia("(pointer: coarse)").matches;

// a board panel that the address named, closed by its own button: the address is the page under it
let viewPanel = null;
function syncViewPanel() {
  const p = boardPanel();
  if (p && SalaBoardFragment.namesItem()) { viewPanel = p; return; }
  const closed = !p && !!viewPanel && viewPanel.isConnected && viewPanel.hidden && !nav.cur.layers.length;
  viewPanel = null;
  if (!closed) return;
  const view = SalaBoardFragment.closeItem();
  boardAt = view;
  if (nav.cur.under === view) navBack(1); else navWrite(nav.cur, view, false);
}
function syncPopups() {
  if (!nav.cur || nav.busy || nav.leaving) return;
  if (window.SalaBoardFragment && SalaBoardFragment.loading()) return;   // the board's page is on its way: its panel is not there yet
  syncViewPanel();
  if (nav.busy) return;
  const listed = nav.cur.layers.map(layerKind).filter((k) => Object.hasOwn(POPUPS, k));
  const open = Object.keys(POPUPS).filter((k) => layers[k].isOpen());
  const gone = listed.find((k) => !open.includes(k));
  const tapped = !navigator.userActivation || navigator.userActivation.hasBeenActive;   // one a launch put back was not opened by a tap
  const fresh = tapped ? open.filter((k) => !listed.includes(k) && (k === "boardItem" || touchUI())) : [];
  if (gone && fresh.length) retagLayer(gone, fresh[0]);
  else if (gone) popLayer(gone);
  else fresh.forEach(pushLayer);
}
const popupWatch = new MutationObserver(() => syncPopups());
popupWatch.observe(document.body, { subtree: true, attributes: true, attributeFilter: ["aria-expanded"] });
const fragmentHost = document.getElementById("board-fragment");
if (fragmentHost) popupWatch.observe(fragmentHost, { subtree: true, childList: true, attributes: true, attributeFilter: ["hidden"] });
// a link that leaves this document: the popup it was in closes, and a history.go for its entry would cancel the navigation
function leaving(on) { clearTimeout(nav.left); nav.leaving = on; if (on) nav.left = setTimeout(() => { leaving(false); syncPopups(); }, 5000); }
document.addEventListener("click", (e) => {
  const a = e.target.closest && e.target.closest("a[href]");
  if (!a || a.hasAttribute("download") || (a.target && a.target !== "_self") || a.getAttribute("href").startsWith("#")) return;
  // nor does one opened elsewhere by a modifier key, or one for another app (mailto:, tel:, an app's own scheme, javascript:)
  if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || (a.protocol !== "http:" && a.protocol !== "https:")) return;
  leaving(true);
  setTimeout(() => { if (e.defaultPrevented) { leaving(false); syncPopups(); } }, 0);   // the page took the click (a view of its own)
}, true);

// this entry's record, read before anything else runs: layers an earlier page left on it are not opened again (init
// walks back over them), the entry is made for a first load
(function navInit() {
  const st = navRecord(history.state);
  nav.reload = st ? st.layers.length : 0;
  nav.cur = { layers: [], idx: st ? st.idx : 0, ...(st && st.stack ? { stack: st.stack } : {}) };
  nav.idx = nav.cur.idx;
  // the address of a session (/s/<ref>, or a link of before, /#s=<name>) is left as written here: what it is written as depends on Advanced and on the session's id,
  // which are not read yet (written now, a name would become the root); init rewrites a hash once they are (below, after the first read). Only the entry's record is made.
  if (st) {   // a board page's reload comes back at board?<path> with its record (address.js): its own path again, the record kept
    if (here().startsWith("#board=")) try { history.replaceState(history.state, "", SalaAddress.url(here())); } catch { /* as navWrite */ }
    SalaAddress.watch();
    return;
  }
  if (/(?:^|&)s=/.test(here().slice(1))) { try { history.replaceState({ sala: nav.cur }, ""); } catch { /* as navWrite */ } }
  else navWrite(nav.cur, here(), false);
})();

// a page (the overview, the New session page) replaces the session in the main area: its stream and terminal close, and
// no session is selected
function leaveSession() {
  leaveComposer();
  if (state.es) { state.es.close(); state.es = null; }
  clearTimeout(reopen.timer); reopen.timer = null;
  setConn("sse", false);
  clearStatus();
  state.selected = null;
  state.chatOpen = false;
  state.current = null;
  state.modelInfo = null; updateModelLine();
  state.termLoadedFor = null;
  $("#terminal-pane").replaceChildren();
  if (window.SalaThreadLayer) SalaThreadLayer.drop();
  $("#chat").replaceChildren(el("div", { class: "empty", text: tl("app.pickSession"), "data-i18n": "app.pickSession" }));
  chatSync();
  liveSoon();
}
function showOverview() {
  perfMark("overview");
  leaveSession();
  setNewPage(false);
  setSearchPage(false);
  setHarnessPage(false);
  setTermPage(false);
  setJobsPage(false);
  markBoardView(false);
  setOverview(true);
  renderSidebar();
  clearHeaderBadges();
  layoutHeader();
  updateJump();
}
// the New session page (/new): shown once; route() calls it again for a same-view navigation and it changes nothing
function showNewPage() {
  if (document.body.classList.contains("new-open")) return;
  perfMark("new");
  if (state.selected) ns.from = state.selected;
  leaveSession();
  setOverview(false);
  setSearchPage(false);
  setHarnessPage(false);
  setTermPage(false);
  setJobsPage(false);
  markBoardView(false);
  setNewPage(true);
  renderSidebar();
  setTitle(tl("ui.newSession"));
  $("#title .name").textContent = tl("ui.newSession");
  clearHeaderBadges();
  layoutHeader();
  updateJump();
}
// the Search results page (/search?…): shown for every address of it; search.js draws the search the address describes (a filter
// change on the page rewrites the address in place, replaceHash, and searchAt follows it)
let searchAt = "";
function showSearchPage() {
  searchAt = here();
  if (!document.body.classList.contains("search-open")) {
    perfMark("search");
    leaveSession();
    setOverview(false);
    setNewPage(false);
    setHarnessPage(false);
    setTermPage(false);
    setJobsPage(false);
    markBoardView(false);
    setSearchPage(true);
    renderSidebar();
    setTitle(tl("common.search"));
    $("#title .name").textContent = tl("common.search");
    clearHeaderBadges();
      layoutHeader();
    updateJump();
  }
  search.show(here());
}
// the Harness page (/harness): the rules and the harness that enforces each (harness.js); a view of the main area like Search, with a
// link of its own and a sidebar entry (#side-harness) beside Overview
function showHarnessPage() {
  if (document.body.classList.contains("harness-open")) { harness.show(); return; }
  perfMark("harness");
  leaveSession();
  setOverview(false);
  setNewPage(false);
  setSearchPage(false);
  setJobsPage(false);
  markBoardView(false);
  setHarnessPage(true);
  renderSidebar();
  setTitle(tl("ui.hx.title"));
  $("#title .name").textContent = tl("ui.hx.title");
  clearHeaderBadges();
  layoutHeader();
  updateJump();
}
// a job's own page is named by the job, for the owner's account alone (the jobs are the owner's: the served title says the same)
const jobsTitle = () => (document.documentElement.dataset.owner !== "0" && jobHashName()) || tl("jobs.title");
// the Jobs page (/jobs): every recurring job of both machines in one table, each with its on/off switch (jobs.js); a view of the main area like Harness,
// with a link of its own, a row in the rail (v3-rail.js) and a tab of the phone's bar
function showJobsPage() {
  if (document.body.classList.contains("jobs-open")) { jobsPage.show(jobHashName(), jobHashMachine()); setTitle(jobsTitle()); return; }
  perfMark("jobs");
  leaveSession();
  setOverview(false);
  setNewPage(false);
  setSearchPage(false);
  setHarnessPage(false);
  setTermPage(false);
  markBoardView(false);
  setJobsPage(true);
  renderSidebar();
  setTitle(jobsTitle());
  $("#title .name").textContent = tl("jobs.title");
  clearHeaderBadges();
  layoutHeader();
  updateJump();
}
function setJobsPage(on) {
  if (document.body.classList.contains("jobs-open") === on) return;
  document.body.classList.toggle("jobs-open", on);
  if (on) { setTopMenu(false); jobsPage.show(jobHashName(), jobHashMachine()); } else jobsPage.hide();
}
// what a board page is called by its address alone, until the page itself is in: the words the server puts in the served title (pagetitle.py `_board`)
const BOARD_WORDS = { closed: "v3.board.done", open: "v3.board.open", projects: "app.tab.projects", canvas: "v3.board.canvas", runners: "app.tab.runners", audits: "app.tab.audits", search: "app.tab.search" };
const boardPath = (view) => {   // [the board's name in the view's path, or ""; what follows it]
  const path = view.slice("#board=".length).replace(/%(23|25)/g, (m, x) => (x === "23" ? "#" : "%")).split(/[?#]/)[0];
  const segs = path.split("/").filter(Boolean);
  const page = (s) => Object.hasOwn(BOARD_WORDS, s) || ["items", "canvas", "infra", "index.html"].includes(s);
  return [segs.length && !page(segs[0]) && /^[A-Za-z][\w-]*$/.test(segs[0]) ? segs.shift() : "", segs];
};
function boardPageName(view) {
  const [board, segs] = boardPath(view), text = (t) => { try { return decodeURIComponent(t); } catch { return t; } };
  const home = tl("v3.menu.board");
  if (!segs.length || segs[0] === "index.html") return TITLE_END ? home : board || home;
  const [head, key = ""] = segs;
  if (head === "items") {
    if (/^[1-9][0-9]*$/.test(key)) return (board || (TITLE_END ? HOME_BOARD : "")) + "#" + key;
    const temporary = /^(board-tmp-[a-z0-9-]*[a-z0-9])-([1-9][0-9]*)$/.exec(key);
    return temporary ? temporary[1] + "#" + temporary[2] : /^[a-z][0-9]+$/.test(key) ? key : home;
  }
  if (head === "canvas" && key) return /^[0-9]+$/.test(key) ? tl("app.tab.canvas", { n: key }) : home;
  if ((head === "projects" || head === "infra") && key) return text(segs[segs.length - 1]);
  return Object.hasOwn(BOARD_WORDS, head) ? tl(BOARD_WORDS[head]) : home;
}
/* The Board page (/board, or the board page's own path: address.js): the board's own page (the path is under the board's address, address.js) in ONE same-origin frame filling the main area, so the rail, the
   drawer and the tab bar stay the shell's. Mounted only when the board is on this page's origin (SalaAddress.board.base; else the board's links are plain links). boardAt is the
   view the frame shows: set at once when the address asks for another page, and again from the frame's own location when it has loaded (a link clicked inside the frame
   navigates the frame alone, and the shell's address follows it, rewritten in place, so a reload or a shared link lands on the same page). */
let boardAt = "";
function showBoardPage() {
  if (!document.body.classList.contains("board-open")) {
    perfMark("board");
    leaveSession();
    setOverview(false);
    setNewPage(false);
    setSearchPage(false);
    setHarnessPage(false);
    setTermPage(false);
    setJobsPage(false);
    markBoardView(true);
    $("#title .name").textContent = boardName(here());
    clearHeaderBadges();
    layoutHeader();
    updateJump();
  }
  const want = here();
  if (want !== boardAt) { boardAt = want; if (!(window.SalaBoardFragment && SalaBoardFragment.show(want, false, nav.cur.idx))) boardFrame(SalaAddress.board.src(want)); }   // a page the board lists as a fragment is drawn here (board-fragment.js), the rest in the frame
  boardTitle();
  renderSidebar();
}
// the menu's word for a board view: the runners page has a sidebar entry of its own, every other page is the Board's
const boardName = (view) => tl(SalaAddress.board.runners(view) ? "v3.menu.runners" : "v3.menu.board");
// the tab is named by the shown board page's own title (an item's number and title); the board's home, and a page still on its way, by the menu's word
function boardTitle() {
  if (!document.body.classList.contains("board-open")) return;
  const name = boardName(boardAt);
  $("#title .name").textContent = name;
  let t = "";
  if (!/^#board=\/?(\?|%23|$)/.test(boardAt)) {
    if (document.body.classList.contains("board-fragment")) t = SalaBoardFragment.title();
    else try { const f = $("#board-frame"); if (SalaAddress.board.view(f.contentWindow.location) === boardAt) t = f.contentDocument.title; } catch { /* a page of another origin in the frame */ }
    t = t || boardPageName(boardAt);   // any page but the home, while still on its way, is called by its address
  }
  const board = boardPath(boardAt)[0] || HOME_BOARD;
  if (TITLE_END && board) {   // the ending names the board: not twice
    if (t === board) t = name;
    else if (t.endsWith(" \u00b7 " + board)) t = t.slice(0, -board.length - 3);
  }
  setTitle(t || name, board);
}
// the fragment's own moves are the shell's (go), and one it cannot have falls back to the frame
if (window.SalaBoardFragment) SalaBoardFragment.init({
  go: (view, replace) => { if (replace) { navWrite(nav.cur, view, false); route(); } else go(view); },
  frame: (view) => boardFrame(SalaAddress.board.src(view)),
  drawn: boardTitle,
});
// the shell's own move of the frame adds no entry to the tab's history (go() pushed the view's): once the frame has a page, the next one replaces it
function boardFrame(url) {
  const f = $("#board-frame");
  if (f.getAttribute("src")) f.contentWindow.location.replace(url); else f.src = url;
}
function boardSync() {
  const f = $("#board-frame");
  if (!document.body.classList.contains("board-open")) return;
  let at = null, own = null;
  try { own = SalaAddress.own(f.contentWindow.location); at = SalaAddress.board.view(f.contentWindow.location); } catch { /* a page of another origin in the frame: the address stays */ }
  // one of this app's own pages in the frame (a board page's link to the chat) would be the app inside itself: the frame is emptied and the shell goes there
  if (own !== null) { boardAt = ""; f.contentWindow.location.replace("about:blank"); go(own); return; }
  if (!at) return;
  if (at !== boardAt) {
    boardAt = at;
    if (at !== here()) navWrite(nav.cur, at, false);
    renderSidebar();
  }
  boardTitle();
}
$("#board-frame").addEventListener("load", (e) => {
  boardSync();
  try { e.target.contentDocument.addEventListener("click", shellLinkClick); } catch { /* not ours to watch */ }
  try { const w = e.target.contentWindow; w.addEventListener("hashchange", boardSync); w.addEventListener("popstate", boardSync); appHoldFrame(w); } catch { /* not ours to watch */ }
});
function markBoardView(on) {
  if (document.body.classList.contains("board-open") === on) return;
  document.body.classList.toggle("board-open", on);
  if (!on && window.SalaBoardFragment && SalaBoardFragment.hide()) boardAt = "";   // the fragment was shown and is gone: the next visit draws it again
  if (on) setTopMenu(false);
}
/* The terminal page (/shell?arg=<session>): the full-size terminal (terminal.html) in a frame filling the main area, so the menu and the top are the shell's own.
   Only where the front server routes /shell here (data-shell); everywhere else terminal.html is a page of its own. */
let termAt = "";   // the query the frame shows, as the address writes it
const showTermPage = () => {
  const query = here().slice("#shell=".length).split("#")[0];
  if (!document.body.classList.contains("termpage-open")) {
    perfMark("shell");
    leaveSession();
    setOverview(false);
    setNewPage(false);
    setSearchPage(false);
    setHarnessPage(false);
    setJobsPage(false);
    markBoardView(false);
    setTermPage(true);
    renderSidebar();
    clearHeaderBadges();
    layoutHeader();
    updateJump();
  }
  const name = termName(query);
  setTitle(name);
  $("#title .name").textContent = name;
  if (query === termAt) return;
  termAt = query;
  $("#termpage-pane").replaceChildren(el("iframe", { src: "terminal?" + query + (query ? "&" : "") + "framed=1", title: name, allow: "clipboard-read; clipboard-write" }));
};
const termName = (query) => new URLSearchParams(query).get("arg") || tl("ui.hdr.terminal");
const setTermPage = (on) => {
  if (document.body.classList.contains("termpage-open") === on) return;
  if (on) { setTopMenu(false); setShell(false, false); }   // the drawer would be a second terminal under this one
  document.body.classList.toggle("termpage-open", on);
  const row = $("#v3-go-shell");
  if (on) row?.setAttribute("aria-current", "page"); else { row?.removeAttribute("aria-current"); termAt = ""; $("#termpage-pane").replaceChildren(); }
};
function setHarnessPage(on) {
  if (document.body.classList.contains("harness-open") === on) return;
  document.body.classList.toggle("harness-open", on);
  $("#side-harness").classList.toggle("selected", on);
  if (on) { $("#side-harness").setAttribute("aria-current", "page"); setTopMenu(false); harness.show(); }
  else { $("#side-harness").removeAttribute("aria-current"); harness.hide(); }
}
function setSearchPage(on) {
  if (document.body.classList.contains("search-open") === on) return;
  document.body.classList.toggle("search-open", on);
  if (on) setTopMenu(false); else search.hide();
}
// the page's own address changed in place (a filter on the Search page): the entry is rewritten, no entry is added
function replaceHash(h) {
  if (h === here()) return;
  searchAt = h;
  navWrite(nav.cur, h, false);
}
function setNewPage(on) {
  if (document.body.classList.contains("new-open") === on) return;
  document.body.classList.toggle("new-open", on);
  $("#side-new").classList.toggle("selected", on);
  if (on) { $("#side-new").setAttribute("aria-current", "page"); setTopMenu(false); nsShow(); if (Date.now() - board.lastAt > 5000) loadBoard(); }
  else { $("#side-new").removeAttribute("aria-current"); nsHide(); document.body.classList.remove("side-mode"); }
}
// the header's name and the tab's title: "Overview", or "Lane <label>" on a lane's details page
// a language change: the title and name of the view that is open, in the new language
function retitle() {
  const on = (c) => document.body.classList.contains(c);
  if (on("overview-open")) setOverviewTitle();
  else if (on("new-open")) sdMode();
  else if (on("jobs-open")) { setTitle(jobsTitle()); $("#title .name").textContent = tl("jobs.title"); }
  else if (on("harness-open")) { setTitle(tl("ui.hx.title")); $("#title .name").textContent = tl("ui.hx.title"); }
  else if (on("termpage-open")) { setTitle(termName(termAt)); $("#title .name").textContent = termName(termAt); }
  else if (on("board-open")) boardTitle();
  else if (on("search-open")) { setTitle(tl("common.search")); $("#title .name").textContent = tl("common.search"); }
  else if (state.current && state.selected) updateHeader(state.current);
  else if (SalaPeers.isKey(state.selected)) SalaPeers.paintHead(state.selected);
  else if (state.awayView && state.awayView === state.selected) showAway(state.awayRow);
  else {
    const shown = state.selected && shownName(state.selected);
    if (state.selected) setTitle(notLiveTitle(state.selected, refAsked.get(state.selected)));   // with none open the tab keeps its title: this runs at a load too
    $("#title .name").textContent = !state.selected ? tl("ui.hdr.selectSession") : shown ? tl("app.notRunning", { name: shown }) : "";
    layoutHeader();
  }
}
SalaI18n.onChange(retitle);
SalaI18n.onChange(() => {
  if (statusFn) $("#send-status").textContent = statusFn();
  const live = $("#live-bang .live-note");
  if (live && live._fn) live.textContent = live._fn();
  olderLine(); newerLine(); updateJump();
  const asleep = sleeperHere();
  if (asleep) paintSleeping(asleep);
  for (const p of state.pending) redrawPending(p);
});
const PAGE_TITLES = { "#sessions": "ui.ov.agents", "#machines": "common.machines", "#usage": "v3.menu.usage" };
function setOverviewTitle() {
  const id = overview.laneId(), t = id === null ? tl(PAGE_TITLES[overviewView]) : tl("app.laneTitle", { name: laneLabel(id) });
  setTitle(t);
  $("#title .name").textContent = t;
  const pane = $("#overview-pane"), name = PAGE_TITLES[overviewView];   // the pane is named by the page it draws
  pane.setAttribute("data-i18n-aria-label", name);
  pane.setAttribute("aria-label", tl(name));
}
/* one pane, three pages: its data-tab names the one panel drawn (sessions.css), "sessions" (Agents, /agents), "machines" (/machines) or "usage" (Usage,
   /usage). The Machines and Usage panels read their api when their page opens, and again on their Reload, never by
   themselves, so machines.start() / usage.start() run on the change to it only and .stop() on any change away (the pane closing included).
   The lane cards are the Usage page's (data-cards).
   Search is not one of them: it is the sidebar's box and a page of its own (search.js) */
let overviewTab = "sessions", overviewView = "#usage";
function setOverviewTab(tab) {
  const was = overviewTab;
  overviewTab = tab;
  liveSoon();   // the view's topics changed: the stream follows (also after a lane's page opened or closed, which names a tab next)
  const pane = $("#overview-pane");
  pane.dataset.tab = tab;
  pane.toggleAttribute("data-cards", tab === "usage");
  if (tab === was) return;
  if (tab === "sessions" && document.body.classList.contains("overview-open")) overview.back();   // not polled while another page showed
  if (tab === "machines") machines.start(); else if (was === "machines") machines.stop();
  if (tab === "usage") usage.start(); else if (was === "usage") usage.stop();
}
function setOverview(on) {
  document.body.classList.toggle("overview-open", on);
  if (!on) setOverviewTab("sessions");
  $("#side-ovw").classList.toggle("selected", on);
  if (on) { $("#side-ovw").setAttribute("aria-current", "page"); setTopMenu(false); overview.start(); }
  else { $("#side-ovw").removeAttribute("aria-current"); overview.stop(); }
  liveSoon();
}

/* ---------- a session's address after a rename or a retire ----------
   /s/<value> may hold the session's permanent id or a name it had. When the list has no session of that name the page asks api/resolve/<value> once:
   a live session is opened under its current name (the address is rewritten to it); a retired one, and a value that names nothing, draw a short page. */
const refAsked = new Map();   // value -> the server's answer, null while asked, {} when it could not answer
const refDay = zoneFormat(() => SalaI18n.locale(), { year: "numeric", month: "short", day: "numeric" });
async function askRef(value) {
  let d = { failed: true };
  try { const r = await apiFetch("api/resolve/" + encodeURIComponent(value), { cache: "no-store" }); if (r.ok) d = await r.json(); } catch { /* refPage offers the ask again */ }
  refAsked.set(value, d);
  if (state.selected !== value || state.byName.get(value)) return;   // the owner moved on, or the list gained it
  if (d.found && d.state === "live" && d.name && d.name !== value) {
    // the chat session: what "#chat" opens from here on
    if (state.chatOpen || value === chatSessionName()) chatElsewhere = { told: value, name: d.name };
    if (!state.chatOpen) navWrite(nav.cur, "#s=" + encodeURIComponent(d.name), false);
    else if (!state.byName.has(d.name)) {   // /chat stays the address; its own rows lack the session: read the list
      await readList();
      if (state.selected !== value) return;
    }
    selectSession(d.name, { force: true });   // not route(): outside Advanced the address reads back as the id asked
    carryDraft(value, d.name);
    return;
  }
  selectSession(value, { force: true });
}
// the tab's name for a session address the list has no session of: the chat's label, else the name the server knows the value by, else (an id that names
// nothing) the word Session, as the served title says (pagetitle.py `_session`)
function notLiveTitle(name, answer) {
  const shown = shownName(name);
  if (shown !== name) return shown;
  const listed = [...state.byName.values()].find((x) => x.agentId === name), called = (answer && answer.name) || (listed && listed.name);
  return called || (/^[0-9a-f-]{8,}$/.test(name) ? tl("app.tab.session") : name);
}
/* a retired session's conversation under its lines, read only: no composer, no action but to read. This machine's copy first; with no row or no
   file here, the VMs are asked (peers.py, admins only), and what comes from one is drawn as peers.js draws it: plain text. Each way of having no
   chat has its own line: a machine did not answer (with a retry), it does not serve this yet, it has the session and not the chat, this account
   may not ask, or nobody has it */
let retiredDraw = 0;
let retiredWant = null;   // {ref, conv, machine} of a Search result: the conversation it was found in (openRetired)
const openRetired = (ref, conv, machine) => {
  retiredWant = { ref, conv, machine: machine || null };
  go("#s=" + encodeURIComponent(ref));
};
const RETIRED_WAIT_MS = 45000;   // past the server's own wait for a machine: a request that never answers gets the retry line too
const showRetired = async (ref, d) => {
  const gen = ++retiredDraw, here = () => gen === retiredDraw && state.selected === ref;
  const gone = d.state === "retired";
  if (!gone && d.found !== false) return;
  // nothing to act with on any page of a retired session, one that only another machine may know included: the composer and the tabs go (style.css)
  const data = document.documentElement.dataset;
  if (gone || data.peers || data.peersDenied) document.body.classList.add("peer-view");
  const key = gone && d.agentId ? d.agentId : ref;
  const want = retiredWant && retiredWant.ref === ref ? retiredWant : null;
  const get = async (url) => {
    try {
      const r = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(RETIRED_WAIT_MS) });
      return r.ok ? await r.json() : { status: r.status };
    } catch { return { status: 0 }; }
  };
  const head = () => $("#chat > .ref-page");
  const clear = () => { for (const n of document.querySelectorAll("#chat .ref-trouble, #chat .ref-note")) n.remove(); };
  const line = (cls, k, vars) => head()?.append(el("div", { class: "ref-line " + cls, ...tx(k, vars) }));
  const note = (cls, k, vars) => line("ref-note " + cls, k, vars);
  // what failed, once, with a way to try it again
  const trouble = (cls, k, vars, again) => {
    const retry = el("button", { type: "button", class: "ref-retry", ...tx("app.ref.retry") });
    retry.addEventListener("click", () => { retry.disabled = true; again(); });
    head()?.append(el("div", { class: "ref-line ref-trouble " + cls }, el("span", tx(k, vars)), " ", retry));
  };
  const links = (chats, now, open) => {
    for (let i = 0; chats > 1 && i < chats; i++) {
      if (i === now) continue;
      const a = el("a", { class: "ref-conv", href: location.href, ...tx(i ? "app.ref.chatEarlier" : "app.ref.chatLatest", { n: i }) });
      a.addEventListener("click", (e) => { e.preventDefault(); open(i); });
      head()?.append(el("div", { class: "ref-line" }, a));
    }
  };
  const start = (header) => {
    $("#chat").replaceChildren(refPage(header));
    olderReset(null);
    chatScroll.pinned = true; chatScroll.unseen = false;
    if (want) retiredWant = null;
  };
  const local = async (conv) => {
    const url = `api/retired/${encodeURIComponent(key)}/transcript?conv=${conv}`;
    const got = await get(url);
    if (!here()) return;
    clear();
    if (got.status !== undefined && got.status !== 404) { trouble("ref-failed", "app.ref.chatFailed", {}, () => local(conv)); return; }
    if (!got.path) { await far(null, conv); return; }
    start(d);
    links(got.chats, got.conv, local);
    const frag = document.createDocumentFragment(), tools = new Map();
    for (const m of got.messages) renderMessage(m, { into: frag, tools, older: true });
    if (!got.messages.length) frag.append(el("div", { class: "empty", ...tx("app.noMessages") }));
    $("#chat").append(frag);
    olderReset(got.messages.length ? { url } : null, got);
    scrollToBottom();
  };
  const far = async (machine, conv) => {
    const denied = () => note("ref-denied", "app.ref.chatDenied");
    if (!data.peers) {
      if (data.peersDenied) { head()?.querySelector('[data-i18n="app.ref.none"]')?.remove(); denied(); }
      else if (gone) note("ref-nochat", "app.ref.chatNone");
      return;
    }
    const url = `api/peers/retired/${encodeURIComponent(key)}/transcript?conv=${conv}` + (machine ? "&machine=" + encodeURIComponent(machine) : "");
    const again = () => far(machine, conv);
    // until the machines answered nothing says whether there is such a session
    const none = head()?.querySelector('[data-i18n="app.ref.none"]');
    if (none) none.replaceWith(el("div", { class: "ref-line ref-wait", ...tx("app.peer.loading") }));
    const got = await get(url);
    if (!here()) return;
    const asking = head()?.querySelector(".ref-wait");
    asking?.remove();
    clear();
    if (got.status === 403) { denied(); return; }
    if (got.status !== undefined) { trouble("ref-failed", "app.ref.chatFailed", {}, again); return; }
    if (!got.found || !got.chats) {
      if (got.found && !gone && !head()?.querySelector(".ref-retired")) start({ found: true, state: "retired", name: got.name, project: got.project, retired_at: got.retired_at });
      if (got.unreached.length) trouble("ref-unreached", "app.ref.chatUnreached", { machines: got.unreached.join(", ") }, again);
      if (got.unsupported.length) note("ref-unsupported", "app.ref.chatNotOffered", { machines: got.unsupported.join(", ") });
      if (got.found) note("ref-nochat", "app.ref.chatNotKept", { machine: got.tag || got.machine });
      else if (!got.unreached.length && !got.unsupported.length) {
        if (gone) note("ref-nochat", "app.ref.chatNone");
        else if (!head()?.querySelector('[data-i18n="app.ref.none"]')) head()?.prepend(el("div", { class: "ref-line", ...tx("app.ref.none") }));
      }
      return;
    }
    start(gone ? d : { found: true, state: "retired", name: got.name, project: got.project, retired_at: got.retired_at });
    if (got.unreached.length) note("ref-quiet", "app.ref.chatQuiet", { machines: got.unreached.join(", ") });
    links(got.chats, got.conv, (i) => far(got.machine, i));
    let before = got.before;
    const more = el("button", { type: "button", class: "peer-older", ...tx("app.peer.older") });
    more.addEventListener("click", async () => {
      more.disabled = true;
      const next = await get(`${url}${machine ? "" : "&machine=" + encodeURIComponent(got.machine)}&before=${before}`);
      if (!here() || !more.isConnected) return;
      more.disabled = false;
      for (const n of document.querySelectorAll("#chat .ref-trouble")) n.remove();
      if (next.status === 403) { clear(); denied(); return; }
      if (!next.found || !next.messages) {
        const silent = (next.unreached || []).join(", "), old = (next.unsupported || []).join(", ");
        if (silent) trouble("ref-unreached", "app.ref.chatUnreached", { machines: silent }, () => more.click());
        else if (old) trouble("ref-unsupported", "app.ref.chatNotOffered", { machines: old }, () => more.click());
        else trouble("ref-failed", "app.ref.chatFailed", {}, () => more.click());
        return;
      }
      const p = pane(), from = p.scrollHeight - p.scrollTop;
      more.after(...next.messages.map(SalaPeers.messageNode));
      before = next.before;
      if (next.start) more.remove();
      p.scrollTop = p.scrollHeight - from;
    });
    $("#chat").append(...(got.start ? [] : [more]), ...got.messages.map(SalaPeers.messageNode));
    if (!got.messages.length) $("#chat").append(el("div", { class: "empty", ...tx("app.noMessages") }));
    scrollToBottom();
  };
  if (state.tab !== "chat") setTab("chat");
  if (want?.machine) await far(want.machine, want.conv);
  else if (gone) await local(want ? want.conv : 0);
  else await far(null, want ? want.conv : 0);
};
function refPage(d) {
  // the Usage page is an admin's (data-admin="0": access.py); any other account is offered the Agents page
  const admin = document.documentElement.dataset.admin !== "0", word = admin ? "app.openUsage" : "app.openAgents";
  const overview = el("a", { href: viewHref(admin ? "#usage" : "#sessions", admin ? "usage" : "agents"), text: tl(word), "data-i18n": word });
  if (d.found === false) return el("div", { class: "empty ref-page" }, el("div", { class: "ref-line", text: tl("app.ref.none"), "data-i18n": "app.ref.none" }), el("div", { class: "ref-line" }, overview));
  const notLive = [el("span", { text: tl("app.notLive"), "data-i18n": "app.notLive" }), " ", overview];
  if (d.failed) {   // the server was not heard: asked again on a press, not held until a reload
    const retry = el("button", { type: "button", class: "ref-retry", ...tx("app.ref.retry") });
    retry.addEventListener("click", () => { refAsked.delete(state.selected); selectSession(state.selected, { force: true }); });
    return el("div", { class: "empty ref-page" }, el("div", { class: "ref-line" }, ...notLive),
      el("div", { class: "ref-line ref-trouble ref-failed" }, el("span", tx("app.ref.chatFailed")), " ", retry));
  }
  if (!d.found || d.state !== "retired") return el("div", { class: "empty" }, ...notLive);
  const when = d.retired_at ? new Date(d.retired_at) : null, day = when && !Number.isNaN(when.getTime()) ? refDay.format(when) : "";
  const lines = [el("div", { class: "ref-line ref-retired", text: day ? tl("app.ref.retired", { name: d.name, when: day }) : tl("app.ref.retiredNoDate", { name: d.name }) })];
  if (d.project) lines.push(el("div", { class: "ref-line ref-project", text: tl("app.ref.project", { project: d.project }) }));
  if (d.lead) lines.push(el("div", { class: "ref-line" }, el("a", { class: "ref-lead", href: viewHref("#s=" + encodeURIComponent(d.lead), "s/" + encodeURIComponent(d.lead)), text: tl("app.ref.lead", { name: d.lead }) })));
  lines.push(el("div", { class: "ref-line" }, overview));
  return el("div", { class: "empty ref-page" }, ...lines);
}

function selectSession(name, { force = false } = {}) {
  // the chat's thread drawn ahead of the session list (chatlayer.js) is this one's: until the list has answered, opening it changes nothing
  const early = !!window.SalaThreadLayer && SalaThreadLayer.holds(name);
  if (early && !state.listRead) return;
  setOverview(false);
  setNewPage(false);
  setSearchPage(false);
  setHarnessPage(false);
  setTermPage(false);
  setJobsPage(false);
  markBoardView(false);
  const wasChat = state.chatOpen, now = state.byName.get(name);
  const chatOpen = V3 ? here() === "#chat" : !!(now && now.chat === true);   // the chat view is the address "#chat", whatever the flag says
  if (!force && name === state.selected && state.es && (!V3 || chatOpen === wasChat)) return;   // the same session in the other view is opened again: the server's turns differ
  aheadStop();   // a chat opened far back (a Search result) ends with its stream
  retiredDraw++;   // and a retired session's draw still waiting for an answer draws nothing into this one (showRetired)
  const switching = name !== state.selected;
  if (switching) {
    if (!early) chatScroll.pinned = true;   // opening a session lands at the bottom; a thread already on screen keeps the reader's place
    leaveComposer();  // the old one's draft is kept
    if (state.selected && !document.hidden && !SalaPeers.isKey(state.selected)) markRead(state.selected, { force: true });  // a reply that came in while it was open is read too
  }
  state.selected = name;
  SalaHost.now = SalaHost.hostOf(name); SalaHost.nowName = SalaHost.bare(name);   // what is drawn from here on comes from that machine
  state.chatOpen = chatOpen;
  state.sleepView = null;   // showSleeping sets it again for a sleeper
  state.awayView = null;    // and showAway this one
  liveSoon();   // once the stream below is open, or is not
  $("#sleep-band").hidden = true;
  const far = SalaPeers.isKey(name);   // another machine's session (peers.js): its own view, nothing here acts on it
  if (!far) SalaPeers.leave();
  document.body.classList.toggle("peer-view", far);
  $("#peer-band").hidden = !far;
  if (!document.hidden && !far) markRead(name, { force: true });  // opening a session reads its latest reply
  if (switching) restoreDraft(name);
  if (!early) { state.modelInfo = null; updateModelLine(); }   // a thread drawn ahead keeps the model line it came with
  const s = state.byName.get(name);
  perfMark("select", { session: name || "", live: !!s, force });
  // a view with no live session of its own: the card of the one before goes, and nothing keeps it as the open one
  if (far || !s || isAway(s) || isSleeping(s)) { state.current = null; window.SalaQuestionCard?.sync(null); }
  if (state.es) { state.es.close(); state.es = null; }
  clearTimeout(reopen.timer); reopen.timer = null;
  setConn("sse", false);
  clearStatus();
  renderSidebar();
  chatSync();   // the strip, for the chat session
  const chat = $("#chat");
  if (far) { if (state.tab !== "chat") setTab("chat"); SalaPeers.show(name); return; }
  if (!s) {
    state.current = null;
    const shown = name && shownName(name);
    // until the server says what the value is, a page just loaded keeps the title it was served with
    const answer = name ? refAsked.get(name) : undefined;
    if (answer || titled || !name) setTitle(name ? notLiveTitle(name, answer) : "");
    $("#title .name").textContent = !name ? tl("ui.hdr.selectSession") : shown ? tl("app.notRunning", { name: shown }) : "";
    clearHeaderBadges();
      $("#title .dot").className = "dot";
    layoutHeader();
    // a session link that outlived its session (an old bookmark, a stale launch view): the way out is a link, not Back
    const asked = name ? refAsked.get(name) : undefined;   // the page asks the server once what the value is (an id, an old name, a retired session)
    if (name && asked === undefined) { refAsked.set(name, null); askRef(name); }
    if (name) movedAway.read();   // where nothing of another machine is shown, a moved session's own address has them
    chat.replaceChildren(name ? refPage(asked || {})   /* until the server answers, the plain not-live page stands: it never waits */
                              : el("div", { class: "empty", text: tl("app.pickSession"), "data-i18n": "app.pickSession" }));
    updateJump();
    if (asked) showRetired(name, asked);
    return;
  }
  if (isAway(s)) { showAway(s); return; }
  if (isSleeping(s)) { showSleeping(s); return; }
  updateHeader(s);
  if (!(early && chat.hasAttribute("data-cl-in"))) chat.replaceChildren(el("div", { class: "empty", text: tl("app.loadingTranscript"), "data-i18n": "app.loadingTranscript" }));
  updateJump();
  if (state.tab === "terminal") loadTerminal(); // otherwise the iframe loads on first open of the tab
  openStream(s);
}

/* ---------- a sleeping session ----------
   sala can end the claude of an idle session on purpose and keep its pane and its place in every list (`sala sleep`); the server lists it with
   `sleeping` (the time it went to sleep) and pid 0, and it shows as "sleeping" in the sidebar and the Overview, never as a dead or crashed
   session. Opening one shows its conversation, read from its file on disk (api/sleeping/<name>/transcript), and does NOT wake it: reading is
   free. A band above the composer says it sleeps and that a message wakes it; the composer works as in a live session. The first message the
   owner sends is held (a bubble that says it waits) and asks api/wake, which queues `sala op wake --only NAME` as the owner's own act, then the
   page follows that operation (api/spawn/status) and the sessions list until the session is live again; the poll above then opens it as any live
   session (a woken session keeps its conversation and its name) and releaseHeld sends the held messages, once each, in order. The band's Wake it
   button wakes it without a message. A held message is kept in localStorage (salaweb.held) until it is sent, so a reload does not lose it. */
// why a wake did not go, by the server's code; its English is not shown
const WAKE_WHY = {
  notResumed: "app.sleeping.why.notResumed", noConversation: "app.sleeping.why.noConversation", liveElsewhere: "app.sleeping.why.liveElsewhere",
  listed: "app.sleeping.why.listed", movingIn: "app.sleeping.why.movingIn", otherMachine: "app.sleeping.why.otherMachine",
  owner: "app.sleeping.why.owner", noTmux: "app.sleeping.why.noTmux", notInMap: "app.sleeping.why.notInMap", busy: "app.sleeping.why.busy",
  reboot: "app.sleeping.why.reboot", launch: "app.sleeping.why.launch", noResult: "app.sleeping.why.noResult", cancelled: "app.sleeping.why.cancelled",
  noOp: "app.sleeping.why.noOp", runError: "app.sleeping.why.runError", movedAway: "app.sleeping.why.movedAway",
};
const wakeWhy = (d) => (Object.hasOwn(WAKE_WHY, d.why) ? tl(WAKE_WHY[d.why], { machine: d.machine }) : "");
const WAKE_POLL_MS = 2000, WAKE_GIVE_UP_MS = 240000;
const HELD_READY_MS = 60000, HELD_READY_POLL_MS = 2000;   // a woken session is listed before its input box is drawn: a held send asks again for this long
const sleeperHere = () => {   // the sleeping session the chat on screen is, else null
  const s = state.selected && state.sleepView === state.selected ? state.byName.get(state.selected) : null;
  return isSleeping(s) ? s : null;
};
// the band and the held bubbles follow the wake's state; the conversation above is left alone
function paintSleeping(s) {
  if (state.selected !== s.name || state.sleepView !== s.name) return;
  const w = waking.get(s.name);
  const when = sleptAt(s.sleeping);
  const shown = shownName(s.name, s);
  const line = !w ? tl(when ? "app.sleeping.band" : "app.sleeping.bandNoTime", { name: shown, when })
    : w.state === "failed" ? tl("app.sleeping.failed", { name: shown, why: w.why() })
    : w.state === "late" ? tl("app.sleeping.late", { name: shown }) : w.state === "queued" ? tl("app.sleeping.queued", { name: shown }) : tl("app.sleeping.waking", { name: shown });
  const again = !w || w.state === "failed" || w.state === "late";
  const band = $("#sleep-band");
  band.hidden = false;
  band.classList.toggle("failed", !!w && w.state === "failed");
  band.replaceChildren(...[el("span", { class: "dot sleeping" }),
    el("span", { class: "wake-line", text: line }),
    again ? el("button", { type: "button", class: "wake-btn", text: tl(w ? "app.sleeping.retry" : "app.sleeping.wake"), onclick: () => wakeSleeper(s.name) }) : null].filter(Boolean));
}
// the chat of a sleeper whose conversation file is not there (or not readable now): the note the page always had, and the held bubbles
function paintSleepNote(s) {
  const when = sleptAt(s.sleeping);
  const chat = $("#chat");
  chat.replaceChildren(el("div", { class: "empty sleeping-note" }, el("p", { text: when ? tl("app.sleeping.body", { name: shownName(s.name, s), when }) : tl("app.sleeping.bodyNoTime", { name: shownName(s.name, s) }) })));
  for (const p of state.pending) if (p.session === s.name) chat.append(p.node);
  olderReset(null);
  updateJump();
}
// a session that cannot be typed to from here: its VM does not answer, or it runs in one this page cannot ask (`movedTo`)
const isAway = (s) => !!s && !!(s.unreachable || s.movedTo);
// a note, and no box to type in (the band takes the composer's place, as for peers.js)
const showAway = (s) => {
  state.current = null;
  state.awayView = s.name;
  state.awayRow = s;
  const name = shownName(s.name, s), machine = s.unreachable ? SalaHost.tag(s.host) : s.movedTo;
  const tag = tl(s.unreachable ? "app.unreachable.tag" : "ov.row.inOwnVm");
  const note = tl(s.unreachable ? "app.unreachable.note" : "app.moved.note", { name: SalaHost.bare(s.name), machine });
  $("#title .dot").className = "dot";
  $("#title .dot").title = tag;
  $("#title .name").replaceChildren(name, el("span", { class: "hosttag", text: machine }));
  clearHeaderBadges();
  titleBar.status.replaceChildren(el("span", { class: "pill", text: tag }));
  setTitle(name);
  layoutHeader();
  document.body.classList.add("peer-view");
  const band = $("#peer-band");
  band.hidden = false;
  band.replaceChildren(el("span", { text: note }));
  $("#chat").replaceChildren(el("div", { class: "empty", text: note }));
  olderReset(null);
  updateJump();
  // the note above wiped what waits here
  for (const p of state.pending) if (p.session === s.name) { redrawPending(p); $("#chat").append(p.node); }
  if (s.movedTo) SalaWaiting.refresh(s.name);   // what this machine still holds for it, never sent
};
async function showSleeping(s) {
  state.current = null;
  state.sleepView = s.name;
  $("#title .dot").className = "dot sleeping";
  $("#title .dot").title = tl("app.sleeping.tag");
  $("#title .name").textContent = shownName(s.name, s);
  clearHeaderBadges();
  titleBar.status.replaceChildren(el("span", { class: "pill sleeping", text: tl("app.sleeping.tag") }));
  setTitle(shownName(s.name, s));
  layoutHeader();
  $("#chat").replaceChildren(el("div", { class: "empty", text: tl("app.loadingTranscript"), "data-i18n": "app.loadingTranscript" }));
  olderReset(null);
  paintSleeping(s);   // opening it wakes nothing: the band says so
  updateJump();
  const name = s.name;
  let d = null;
  try {
    const r = await fetch(withPlain(`api/sleeping/${encodeURIComponent(s.sessionId || name)}/transcript`, s), { cache: "no-store" });
    if (r.ok) d = await r.json();
  } catch { /* the note below */ }
  if (state.selected !== name || state.sleepView !== name) return;   // another session was opened, or it woke, meanwhile
  const now = state.byName.get(name);
  if (!isSleeping(now)) return;
  if (!d || !d.path || !Array.isArray(d.messages)) paintSleepNote(now);
  else showTail(now, d, false);
  SalaWaiting.refresh(name);   // what waits on the server for it
}
// the owner asks for the wake: `how` is "send" for a message that waits for it, else the Wake button. op: the operation a page that was
// reloaded had already queued, which is followed and not asked again
async function wakeSleeper(name, { how = "button", op = "" } = {}) {
  const w = { state: "asking", op: "", why: null, since: Date.now() };
  waking.set(name, w);
  const repaint = () => { redrawHeld(name); const s = state.byName.get(name); if (isSleeping(s)) paintSleeping(s); };
  repaint();
  if (op) { w.state = "queued"; w.op = op; w.kept = true; }
  else {
    const out = await nsPost("api/wake" + SalaHost.on(SalaHost.hostOf(name) ? `?session=${encodeURIComponent(SalaHost.bare(name))}` : "", SalaHost.hostOf(name)), { name: SalaHost.bare(name), how });
    if (waking.get(name) !== w) return;
    if (out.status === 200 && out.d.ok) { waking.delete(name); await refreshSessions(); return; }   // not asleep any more: the list says what it is now
    if (out.status !== 202 || !out.d.ok) {
      w.state = "failed";
      w.why = () => (!out.status ? tl("app.pend.noNet") : wakeWhy(out.d) || (out.d.code === "refused" ? tl("app.sleeping.why.refused") : tl("app.why.http", { status: out.status })));
      repaint(); return;
    }
    w.state = "queued"; w.op = out.d.op;
  }
  persistHeld();   // the operation's id goes with the held messages
  repaint();
  while (waking.get(name) === w) {
    await sleep(WAKE_POLL_MS);
    if (waking.get(name) !== w) return;
    let told = {};
    try {   // another machine's operations are not read from here: the list alone says when it is awake
      const r = SalaHost.hostOf(name) ? null : await fetch(SalaHost.on(`api/spawn/status?op=${encodeURIComponent(w.op)}`, SalaHost.hostOf(name)), { cache: "no-store" });
      if (r?.ok) told = await r.json();
    } catch { /* the next tick asks again */ }
    await refreshSessions();   // drops this entry and opens the session when it is live again
    if (waking.get(name) !== w) return;
    if (nsOpPhase(told.state || "") === "failed") { w.state = "failed"; w.why = () => wakeWhy(told) || tl("app.sleeping.why.opFailed"); repaint(); return; }
    if (Date.now() - w.since > WAKE_GIVE_UP_MS) {
      if (SalaHost.hostOf(name)) { w.state = "failed"; w.why = () => tl("app.sleeping.why.opFailed"); } else w.state = "late";
      repaint(); return;
    }
  }
}

/* ---------- a message the page holds for a sleeper ----------
   A message for a sleeping session is held by the server's outbox (waiting.js), which types it when the session is back. A "!" command, which the
   server never holds, and whatever is sent to that session behind one, is a pending bubble in the state "held": nothing is sent to a pane that has
   no Claude. It waits on the wake (wakeSleeper, "send") and goes through deliver() once the session is listed live and the server has typed what it
   held, then once the pane draws its input box (the server's noInputBox answer is asked again every HELD_READY_POLL_MS for HELD_READY_MS, nothing
   typed meanwhile). Sent once: a message leaves "held" for "sending" before its first request, a retry after a refusal is the bubble's own button,
   and the server's duplicate window refuses a copy. That window is short and does not outlive the server, so a "!" command whose request was out at
   a reload (`tried`) is never sent again. */
const HELD_KEY = "salaweb.held";
const releasing = new Set();
function persistHeld() {
  const out = {};
  for (const p of state.pending) {
    if (!p.hold || p.merged || (p.status !== "held" && p.status !== "sending")) continue;
    const e = out[p.session] || (out[p.session] = { op: (waking.get(p.session) || {}).op || "", msgs: [] });
    e.msgs.push({ text: p.text, at: p.sentAt, images: p.images.map((im) => ({ name: im.name, fileName: im.file ? im.file.name : "", size: im.file ? im.file.size : 0 })),
      ...((p.status === "sending" && !p.noRequest) || p.tried ? { tried: true } : {}), ...(p.sendId ? { sendId: p.sendId } : {}) });   // its request may have reached the server
  }
  for (const [name, w] of waking) {   // the wake a server-held message waits on
    if (w.op && !out[name] && (w.kept || SalaWaiting.active(name))) { w.kept = true; out[name] = { op: w.op, msgs: [] }; }
  }
  try { if (Object.keys(out).length) localStorage.setItem(HELD_KEY, JSON.stringify(out)); else localStorage.removeItem(HELD_KEY); } catch { /* storage unavailable */ }
}
// the bubbles of what a reload left held come back, and the wake they waited on is followed (its operation id) and not asked twice
function restoreHeld(asked) {
  let rec = {};
  try { rec = JSON.parse(localStorage.getItem(HELD_KEY) || "{}") || {}; } catch { rec = {}; }
  for (const [name, e] of Object.entries(rec)) {
    if (!e || !Array.isArray(e.msgs)) continue;
    for (const m of e.msgs) {
      if (!m || typeof m.text !== "string") continue;
      const p = { id: ++pendingSeq, session: name, text: m.text, status: "held", hold: true, sentAt: Number.isFinite(m.at) ? m.at : Date.now(), tried: m.tried === true, ...(typeof m.sendId === "string" ? { sendId: m.sendId } : {}),
                  images: (Array.isArray(m.images) ? m.images : []).filter((im) => im && typeof im.name === "string")
                    .map((im) => ({ name: im.name, url: null, file: { name: im.fileName || im.name, size: im.size || 0 } })) };
      state.pending.push(p);
      redrawPending(p);
    }
    if (typeof e.op === "string" && e.op && isSleeping(state.byName.get(name)) && !waking.has(name)) wakeSleeper(name, { op: e.op });
  }
  persistHeld();   // an operation no one waits on any more is not followed after the next reload
  settleHeld(asked);
}
function redrawHeld(name) {
  for (const p of state.pending) if (p.session === name && p.status === "held") redrawPending(p);
  SalaWaiting.repaint(name);
}
// every poll of the list: held messages of a session that is live now go in; of one the list no longer has, they are told as not sent. `asked` (a rows read):
// only the names it asked about are spoken of
function settleHeld(asked) {
  const names = new Set(state.pending.filter((p) => p.status === "held").map((p) => p.session));
  for (const name of names) {
    if (asked && !asked.has(name)) continue;
    const s = state.byName.get(name);
    if (!s) { movedAway.unlisted(name); continue; }
    if (s.movedTo) { failHeld(name, "movedAway"); continue; }
    if (s.unreachable) continue;   // held until its machine answers
    if (!isSleeping(s) || outBang(name)) releaseHeld(name);   // a command that was out waits for no wake: releaseHeld says so
  }
}
/* ---------- what never reached a session that moved to a VM ----------
   The copy kept here is not listed and not opened, so its messages are drawn at the end of the VM session's view: those
   this machine's outbox holds (GET api/moved-unsent) and those this page held itself, which it keeps in localStorage.
   The box counts as a pending bubble, so what the transcript gets meanwhile goes in above it (appendToChat). The
   outbox's are read when such a view is opened, and with the session list while some are shown: never on a timer. */
const movedAway = (() => {
  const KEY = "salaweb.moved";
  const box = el("div", { class: "msg pending moved-unsent" });
  let server = [], sig = "", shown = null, off = false;
  function page() {
    try {
      const got = JSON.parse(localStorage.getItem(KEY) || "[]");
      return got.filter((m) => m && typeof m.text === "string" && Array.isArray(m.uploads));
    } catch { return []; }
  }
  function keep(list) {
    try {
      if (list.length) localStorage.setItem(KEY, JSON.stringify(list)); else localStorage.removeItem(KEY);
      return true;
    } catch { return false; }
  }
  // another machine's session: a view a moved one's messages can be in (a view with no row asks too: selectSession)
  const there = (name) => !!name && (!!SalaHost.hostOf(name) || SalaPeers.isKey(name));
  function paint() {
    if (shown !== state.selected) {
      shown = state.selected;
      if (there(shown)) read();
    }
    const mine = [...server, ...page()].filter((m) => m.to === state.selected);
    if (!mine.length) { box.remove(); return; }
    const now = JSON.stringify(mine);
    if (sig !== now) {
      sig = now;
      box.replaceChildren(...mine.map(node));
    }
    if (box.parentNode !== $("#chat")) $("#chat").append(box);
  }
  function node(m) {
    const failed = m.state === "failed";
    const why = failed ? (m.why === "movedAway" ? tl("app.moved.unsent") : failedLine(m)) : tl("app.moved.held");
    return el("div", { class: "msg user local failed" },
      el("div", { class: "bubble", text: m.text }),
      ...(m.uploads.length ? [el("div", { class: "note", text: m.uploads.join(", ") })] : []),
      el("div", { class: "note err", text: why }),
      el("div", { class: "note-actions" }, el("button", { type: "button", class: "moved-drop",
        text: tl(failed ? "app.pend.dismiss" : "app.wait.cancel"), onclick: () => drop(m) })),
      copyBar(m.text, null));
  }
  async function read() {
    if (off) return;
    try {
      const r = await fetch("api/moved-unsent", { cache: "no-store" });
      if (r.status === 403 || r.status === 404) off = true;   // not an account that may see them: asked once
      if (r.ok) server = (await r.json()).messages;
    } catch { /* the next ask */ }
    paint();
  }
  async function drop(m) {
    if (!m.id) { keep(page().filter((x) => x.n !== m.n)); paint(); return; }
    const out = await nsPost(`api/outbox/${encodeURIComponent(m.key)}/${encodeURIComponent(m.id)}/cancel`, {});
    if (!(out.status === 200 && out.d.ok) && out.status !== 404) setStatus(() => tl("app.st.takeBusy"), "error");
    await read();
  }
  // The list has no row of `name`, for which this page holds messages. A session that moved to a VM is shown from there
  // alone, so they go to that session's view, as not sent. Else they are told as not sent where they are.
  async function unlisted(name) {
    if (releasing.has(name)) return;
    releasing.add(name);
    let to = "";
    try {
      const r = await apiFetch("api/resolve/" + encodeURIComponent(name), { cache: "no-store" });
      if (r.ok) to = String((await r.json()).name || "");
    } catch { /* told where they are */ }
    releasing.delete(name);
    if (!SalaHost.hostOf(to) && !SalaPeers.isKey(to)) { failHeld(name, "notLive"); return; }
    const held = state.pending.filter((x) => x.session === name && x.status === "held");
    // a "!" command whose request was out at a reload may have run: it is not said to be unsent for the move
    const moved = held.map((p) => ({ n: SalaWaiting.newCid(), to, text: p.text, uploads: p.images.map((im) => im.name),
      state: "failed", why: p.tried && isBang(p) ? null : "movedAway" }));
    if (!keep([...page(), ...moved])) { failHeld(name, "movedAway"); return; }   // no storage: they stay as bubbles
    held.forEach((p) => dropPending(p));
    paint();
  }
  function watch() {
    new MutationObserver(paint).observe($("#chat"), { childList: true });   // each view draws #chat anew
    SalaI18n.onChange(() => { sig = ""; paint(); });
    paint();
  }
  // the session list was read: what is shown here may have been sent or failed since
  const listed = () => { if (server.some((m) => m.to === state.selected)) read(); };
  return { watch, read, listed, unlisted };
})();
// the oldest held one is a "!" command whose request was out at a reload: it may have run
const outBang = (name) => { const p = state.pending.find((x) => x.session === name && x.status === "held"); return !!p && p.tried && isBang(p); };
// `behind`: they waited on a refused message. Each shows its reason; a "!" command says it was not run for that
function failHeld(name, why, httpStatus, behind = false) {
  for (const p of state.pending.filter((x) => x.session === name && x.status === "held")) {
    Object.assign(p, { status: "failed", why: behind && isBang(p) ? "behind" : why, httpStatus, hold: false });
    redrawPending(p);
  }
  persistHeld();
}
async function releaseHeld(name) {
  if (releasing.has(name)) return;
  releasing.add(name);
  try {
    for (;;) {
      if (!state.pending.some((x) => x.session === name && x.status === "held")) return;
      if (outBang(name)) { failHeld(name, null, undefined, true); return; }   // never sent again; the rest wait on it
      // what the server holds was sent before these: it goes first
      while (state.pending.some((x) => x.session === name && x.status === "held") && await SalaWaiting.unsent(name)) await sleep(HELD_READY_POLL_MS);
      const p = state.pending.find((x) => x.session === name && x.status === "held");   // the oldest first
      if (!p) return;
      p.status = "sending"; p.sentAt = Date.now(); p.ready = Date.now() + HELD_READY_MS; redrawPending(p);
      p.noRequest = true;   // until deliver() sends it, a reload leaves it unsent
      persistHeld();
      let out;
      do {
        while (state.sending) await sleep(200);   // one request at a time, as the composer's own
        out = await deliver(p);
        if (out === "notReady") await sleep(HELD_READY_POLL_MS);
      } while (out === "notReady" && !p.merged && p.status === "sending");
      if (p.status === "failed") { failHeld(name, p.why, p.httpStatus, true); return; }   // the rest wait on the first: Retry or Edit on each
    }
  } finally { releasing.delete(name); }
}
function holdForWake(p) {
  const w = waking.get(p.session);
  persistHeld();
  if (!w || w.state === "failed") wakeSleeper(p.session, { how: "send" });
}

// The stream drops when the server restarts (a deploy). EventSource reconnects by itself (the server asks for a
// 1 s retry); if the browser gives up (an error status during the restart) we reopen it, backing off to 15 s.
// The first "reset" on a reconnected stream replaces the chat with the same tail, so it keeps the scroll state:
// pinned stays at the bottom, a reader scrolled up keeps the message they were reading in place.
const reopen = { timer: null, delay: 1000 };
// another machine's stream that is down: "Opening" for as long as a tap is kept (address.js), asked again often meanwhile
const farStream = { down: false, timer: null };
const farStreamQuiet = () => {
  if (!farStream.timer) return;
  clearTimeout(farStream.timer); farStream.timer = null; SalaHost.opening(false);
};
const farStreamDown = () => {
  if (farStream.down) return;
  farStream.down = true;
  SalaHost.opening(true);
  farStream.timer = setTimeout(farStreamQuiet, SalaHost.KEEP_MS);
};
const farStreamUp = () => { farStreamQuiet(); farStream.down = false; };
/* A page reads the sessions, the chat's marks, the board and the config on its stream's word, not on a timer (live.js, /api/stream): an open
   session's stream carries the topics too, and with none to stream (a list page, a session that sleeps or is gone) they come on a stream of
   their own. */
const LIVE_WATCH = "rows,chat,board,config,gone";
const resting = () => !!window.SalaLive && SalaLive.serving();   // the stream says what changed: a timer asks nothing
const topicStream = { es: null, url: "" };
function liveSync() {
  const ov = overview.watch();
  const url = window.SalaLive && (!state.es || state.es.remote) ? `api/stream?watch=${[LIVE_WATCH, ...ov.topics, ...(state.sleepView ? ["outbox"] : [])].join(",")}`
    + (state.sleepView && !SalaHost.hostOf(state.sleepView) ? `&name=${encodeURIComponent(state.sleepView)}` : "") + (ov.lane ? `&lane=${encodeURIComponent(ov.lane)}` : "") : "";
  if (url === topicStream.url) return;
  topicStream.es?.close();
  topicStream.url = url;
  topicStream.es = url ? SalaLive.source(url, { reopen: true }) : null;
  topicStream.es?.addEventListener("version", () => checkPage());   // a stream opened: the server may have been deployed
}
const liveSoon = () => queueMicrotask(liveSync);
// each takes the answer the stream brought (`doc`), and reads the route when it brought none
const took = (doc, take, read) => (doc === undefined ? read() : take(doc));
for (const [topic, fn] of Object.entries({
  rows: (doc) => took(doc, takeList, async () => { const r = await refreshSessions(); return r !== false && !r?.failed; }),
  chat: (doc) => took(doc, chatMarks, loadChatMarks),
  config: (doc) => took(doc, heardConfig, checkVersion),
  board: (doc) => took(doc, takeBoard, () => (document.body.classList.contains("new-open") ? loadBoard() : true)),
  outbox: (doc) => took(doc, (d) => SalaWaiting.take(d), () => SalaWaiting.tick()),
  dialog: (doc) => took(doc, (d) => window.SalaQuestionCard?.take(d), () => window.SalaQuestionCard?.poll()),
  logincard: (doc) => took(doc, (d) => window.SalaLoginCard?.take(d), () => window.SalaLoginCard?.poll()),
  usagecard: (doc) => took(doc, (d) => window.SalaUsageCard?.take(d), () => window.SalaUsageCard?.poll()),
  thread: (doc) => window.SalaThreadLayer?.take(doc),
})) window.SalaLive?.on(topic, fn);
function openStream(s, { resume = false } = {}) {
  perfMark("stream:open", { pid: s.pid, resume });
  const layer = window.SalaThreadLayer && SalaThreadLayer.takes(s) ? SalaThreadLayer : null;   // the chat session's own layer draws this thread
  // that layer draws no message of the stream, so it asks for no backlog of old ones
  const es = window.SalaLive && !s.host
    ? SalaLive.source(withPlain(`api/stream?watch=${LIVE_WATCH},dialog,logincard,usagecard${layer ? ",thread" : ""}&pid=${s.pid}${layer ? "&backlog=0" : ""}`, s))
    : new EventSource(SalaHost.path(withPlain(`api/s/${s.pid}/stream${layer ? "?backlog=0" : ""}`, s)));
  state.es = es;
  let opens = 0;
  let resumeReset = false;
  let events = 0;
  es.addEventListener("open", () => {
    opens++;
    perfMark("stream:opened", { opens });
    resumeReset = resume || opens > 1;
    reopen.delay = 1000;
    setConn("sse", false);
  });
  es.addEventListener("error", () => {
    if (state.es !== es) return;
    perfMark("stream:error", { state: es.readyState });
    setConn("sse", true, es.remote ? SalaHost.KEEP_MS : undefined);
    if (es.remote) farStreamDown();   // a restart there first: "Opening", and the pill only if it lasts
    if (es.readyState === EventSource.CLOSED) { window.SalaSignin?.check(); scheduleReopen(s.name); }   // no status here: an ended sign-in?
  });
  es.remote = !!s.host;
  es.addEventListener("version", () => {
    if (s.host) return;   // another machine's build says nothing about this page's
    if (!events++) perfMark("stream:first-event");  // the server's first event on every stream
    checkPage();
  });
  es.addEventListener("reset", (e) => {
    const t0 = performance.now();
    const d = JSON.parse(e.data);
    perfMark("stream:reset", { count: d.messages.length, bytes: e.data.length, resumed: resumeReset });
    const resumed = resumeReset;
    resumeReset = false;
    if (layer) { layer.reset(s, d, resumed); chatStripSoon(); return; }
    const sid = d.session ? d.session.sessionId : null;
    if (ahead.active && ahead.pid === s.pid) {
      // the chat is open far back (a Search result): it stays where it is read, and this tail waits for the newer pages to meet it
      if (sid === ahead.sid) { ahead.buffer = d.messages.slice(); return; }
      aheadStop();   // another transcript (a /clear): the view's cursors mean nothing in it
    }
    if (resumed && !state.focusAt && joinTail(s, d)) { chatStripSoon(); return; }
    const f = state.focusAt && state.focusAt.name === s.name ? state.focusAt : null;
    if (f && Number.isInteger(f.pos) && f.session === sid && !d.messages.some((m) => m.uuid === f.uuid)) {
      openAround(s, f, d);   // the entry is older than the tail: load the page around it instead
      return;
    }
    showTail(s, d, resumed, t0, e.data.length);
    chatStripSoon();
  });
  es.addEventListener("append", (e) => {
    const d = JSON.parse(e.data);
    if (layer) { layer.append(s, d); chatStripSoon(); return; }
    if (ahead.active && ahead.pid === s.pid) { ahead.buffer.push(...d.messages); return; }   // shown when the newer pages reach the live end
    const added = appendMessages(d.messages);
    perfMark("stream:append", { count: d.messages.length, added, bytes: e.data.length });
    chatStripSoon();
  });
  es.addEventListener("live", (e) => {
    if (state.es !== es) return;
    let d; try { d = JSON.parse(e.data); } catch { return; }
    if (ahead.active && ahead.pid === s.pid) { ahead.live = d; return; }   // the live block belongs under the live end, not this page
    applyLive(d);
  });
  es.addEventListener("status", (e) => {
    const d = JSON.parse(e.data);
    if (state.current && state.current.pid === s.pid) { state.current.status = d.status; updateHeader(state.current); }
    const row = state.byName.get(s.name); if (row) { row.status = d.status; renderSidebar(); }
    if (layer) layer.status(s);
    SalaWaiting.repaint(s.name);   // a dialog opened or closed: the waiting bubbles' reason and buttons
    chatStripSoon();
  });
  es.addEventListener("outbox", (e) => {   // the messages the server holds for this session (waiting.js)
    if (state.es === es) SalaWaiting.sync(s.name, JSON.parse(e.data).messages);
  });
  es.addEventListener("gone", () => {
    perfMark("stream:gone");
    es.close();
    if (state.es === es) { state.es = null; setConn("sse", false); liveSoon(); }
    setStatus(() => tl("app.st.ended"), "error");
    if (state.current && state.current.pid === s.pid) {
      state.current.ended = true; window.SalaQuestionCard?.sync(state.current);
    }
    refreshSessions();
  });
}
// messages that came after the ones drawn, at the live end; how many of them draw something
function appendMessages(messages) {
  drawOlderNow();   // what arrives goes under the whole tail: a result finds its call, a kept line its earlier copy
  const empty = $("#chat > .empty");
  if (empty && messages.length) empty.remove();
  let added = 0;
  for (const m of messages) added += renderMessage(m, { live: true }) ? 1 : 0;
  if (added) chatScroll.takeHeldEnd();
  if (chatScroll.pinned) { if (state.tab === "chat") scrollToBottom(); }
  else if (added) chatScroll.unseen = true;
  updateJump();
  return added;
}
/* A reconnect (a tab shown again, a restarted server) whose tail still holds the newest message drawn: only what came after it is added,
   so the older pages the reader loaded, the folds they opened and their place stay. false: the chat is drawn again (showTail). */
function joinTail(s, d) {
  drawOlderNow();
  const last = older.pid === s.pid ? lastUuid() : null;
  const at = last ? d.messages.findIndex((m) => m.uuid === last) : -1;
  if (at < 0) return false;
  $("#live-bang")?.remove();   // the stream says it again right after the reset while a command still runs
  appendMessages(d.messages.slice(at + 1));
  updateInflight();
  return true;
}
/* the stream's tail shown as the chat (a "reset"): resumed = a reconnect of the same chat, which keeps the reader's place */
function showTail(s, d, resumed, t0 = performance.now(), bytes = 0) {
  const chat = $("#chat");
  const keep = resumed && state.tab === "chat" && !chatScroll.pinned ? scrollAnchor() : null;
  const lastBefore = lastUuid();
  drawingOlder = null;
  // a fresh open draws the newest messages first and the older ones after that screen is on view; a reader's kept place or a Search result's entry needs them all now
  const from = !resumed && !document.hidden && !(state.focusAt && state.focusAt.name === s.name) ? tailStart(d.messages) : 0;
  const olderMark = from ? document.createComment("older") : "";   // where they go; gone from the chat when something else takes the pane
  // the older ones answer pending bubbles and name the model first, in order, as drawing them all at once did
  noteModel(d.messages.slice(0, from));
  for (const m of d.messages.slice(0, from)) if (m.role === "user") mergePending(m, false);
  // built detached and swapped in at once: 200 inserts into the live chat each rescanned it for the pending
  // bubbles and the tool call a result belongs to, and each invalidated style (measured Wed Oct 14th 2026)
  const frag = document.createDocumentFragment();
  const tools = new Map();
  for (const m of d.messages.slice(from)) renderMessage(m, { into: frag, tools });
  chat.replaceChildren(olderMark, frag);
  for (const p of state.pending) if (p.session === s.name) chat.append(p.node);  // not in the transcript yet
  if (!from && !chat.children.length) chat.append(el("div", { class: "empty", ...(d.note ? { text: d.note } : tx("app.noMessages")) }));
  // the line at the top that loads older messages as it comes into view (a sleeper is read by its conversation id, a live session numbered)
  const olderPages = () => olderReset(d.messages.length ? (isSleeping(s) ? s.sessionId || s.name : s.pid) : null, d);
  if (from) { olderReset(null); drawOlder(chat, olderMark, d.messages.slice(0, from), olderPages); }   // no older page until the tail's own are in
  else olderPages();
  updateInflight();
  if (!resumed) { chatScroll.pinned = true; chatScroll.unseen = false; }
  if (chatScroll.pinned) { if (state.tab === "chat") scrollToBottom(); }
  else {
    if (keep) restoreAnchor(keep);
    if (lastUuid() !== lastBefore) chatScroll.unseen = true;  // messages came in while the stream was down
  }
  if (state.focusAt && state.focusAt.name === s.name) focusEntry(chat);   // a Search result opened this chat at an entry
  updateJump();
  perfMark("history:rendered", { count: d.messages.length, bytes, ms: Math.round(performance.now() - t0) });
  requestAnimationFrame(() => requestAnimationFrame(() => perfMark("history:painted", { count: d.messages.length })));
}
const TAIL_FIRST = 30, OLDER_SLICE = 20;
// where the first screen's messages start: the last TAIL_FIRST, and further back while one of them is the result of an earlier call (a result is drawn inside its call)
function tailStart(messages) {
  let from = Math.max(0, messages.length - TAIL_FIRST);
  const callAt = new Map();
  messages.forEach((m, i) => { for (const b of m.blocks || []) if (b.kind === "tool_use" && b.id && !callAt.has(b.id)) callAt.set(b.id, i); });
  for (let i = messages.length - 1; i >= from; i--) for (const b of messages[i].blocks || []) if (b.kind === "tool_result") from = Math.min(from, callAt.get(b.toolUseId) ?? from);
  return from;
}
// the older rows of a tail shown newest first, while they are still being built: calling it puts them all in at once
let drawingOlder = null;
const drawOlderNow = () => drawingOlder?.();
// rows built detached a slice at a time, so the page answers meanwhile: `build(n)` builds up to n more and says whether any are left, and `done` then puts
// them in above the first screen in one step. `live` false: the thread is not this one any more. The chat session's thread is drawn this way too (chatlayer.js)
function inSlices(live, build, done) {
  const finish = () => {
    if (!live()) return;
    drawingOlder = null;
    build(Infinity);
    done();
  };
  const step = () => {
    if (!live()) return;
    if (build(OLDER_SLICE)) setTimeout(step, 0);
    else finish();
  };
  Object.defineProperty(step, "name", { value: "step" });   // the served script is minified (minify.py) and the browser tests hold these steps by name
  drawingOlder = finish;
  requestAnimationFrame(() => setTimeout(step, 0));   // after the first screen has been painted
}
function drawOlder(chat, mark, messages, then) {
  const frag = document.createDocumentFragment(), tools = new Map();
  let at = 0;
  const build = (n) => { for (const end = Math.min(at + n, messages.length); at < end; at++) renderMessage(messages[at], { into: frag, tools, older: true }); return at < messages.length; };
  inSlices(() => mark.parentNode === chat, build, () => {   // false: another session, or this one drawn again, and none of these rows goes in
    const keep = !chatScroll.pinned && state.tab === "chat" ? scrollAnchor() : null;
    mark.replaceWith(frag);
    then();
    if (keep) restoreAnchor(keep);
    else if (chatScroll.pinned && state.tab === "chat") scrollToBottom();
    updateJump();
  });
}
function scheduleReopen(name) {
  clearTimeout(reopen.timer);
  const stillDown = () => state.selected === name && (!state.es || state.es.readyState === EventSource.CLOSED);
  reopen.timer = setTimeout(async () => {
    reopen.timer = null;
    if (!stillDown()) return;
    reopen.delay = Math.min(reopen.delay * 2, farStream.timer ? 4000 : 15000);
    await refreshSessions();  // a relaunched session has a new pid: the read reselects it
    if (!stillDown()) return;
    const s = state.byName.get(name);
    if (!s) { selectSession(name, { force: true }); return; }
    openStream(s, { resume: true });
  }, reopen.delay);
}
/* Open a session's chat at an entry, for a Search result (search.js calls openAt). uuid: the entry to light (for a subagent's result, the
   Agent/Task call that started it); place: {pos, session}, the entry's line in the session's transcript (a byte offset, the cursor
   GET transcript?around= takes) and the Claude session id that transcript is of. The stream's "reset" brings the last 200 messages:
   an entry among them is scrolled to there; an older one opens the chat AROUND it (openAround: older pages above as the chat is
   scrolled up, newer ones below as it is scrolled down, until they meet the live end and live updates show again). An entry in an
   earlier conversation of the session (before a /clear: another transcript) is not in its chat: the chat opens at its latest message
   and a line in the status strip says so; an entry the chat never shows (the page around it loaded, but it is not among the
   messages) says "not shown in this chat; it opens where it was". The chat session's own layer (chatlayer.js) does neither: an entry its thread does
   not hold (kept back, or of an earlier transcript) is read on its own (GET api/chat/thread?entry=) and drawn in place, marked, then lit. A tool call the chat hides (Show tools off) leaves the view at the message before it. The
   entry is scrolled to the middle, unpinned, and lit for a few seconds (.search-hit).
   place.chat: the chat view's own press: on the page the chat session opens at "#chat",
   not at its plain view, which Search keeps. */
function openAt(name, uuid, place = null) {
  const toChat = V3 && !!place && place.chat === true && chatRowName(name) === hashName("#chat");
  if (toChat) name = hashName("#chat");   // the chat session by the name its thread is open under
  const at = toChat ? "#chat" : "#s=" + encodeURIComponent(name);
  if (!uuid) { state.focusAt = null; go(at); return; }   // no entry to find: just the chat
  const pos = place && Number.isInteger(place.pos) ? place.pos : null;
  const f = state.focusAt = { name, uuid, pos, session: place ? place.session || null : null, answer: !!(place && place.answer), prompt: (place && place.prompt) || "" };
  const open = state.selected === name && !!state.es, es = state.es;   // its chat is loaded already: no "reset" is coming
  go(at);
  if (open && state.focusAt === f) {
    drawOlderNow();
    const s = state.current;
    const here = $("#chat").querySelector(`:scope > .msg[data-uuid="${CSS.escape(uuid)}"]`);
    // a fresh reset, then openAround; the chat session's own layer reads any entry itself (what its thread keeps back, an earlier transcript's too)
    // (no line, a push's link: only the chat session's layer can find it, and it reads the thread afresh)
    if (!here && s && (pos !== null ? SalaHost.bare(s.sessionId) === f.session || inChatView(state.byName.get(name)) : inChatView(state.byName.get(name)))) {
      // the chat session's own layer reads the thread again itself: a stream opened again sends a "reset" that can land after the entry was lit and put the thread back at its end
      if (!window.SalaThreadLayer || !SalaThreadLayer.takes(state.byName.get(name))) selectSession(name, { force: true });
      else if (state.es === es) SalaThreadLayer.seek();   // go() opened a new stream: its "reset" reads, and looks then
    } else focusEntry($("#chat"));
    return;
  }
  setTimeout(() => { if (state.focusAt === f) state.focusAt = null; }, 15000);   // the chat never loaded: forget it
}
// The chat of `name` is about to open (route) at the message `uuid` of its thread, as openAt would have it, with no go(): the address is the view's own already.
function pendingFocus(name, uuid) {
  const f = { name, uuid, pos: null, session: null };
  setTimeout(() => { if (state.focusAt === f) state.focusAt = null; }, 15000);   // the chat never loaded: forget it
  return f;
}
// A tap on a reply's notification in a page that is open already (sw.js posts it the link, or the shell loads the link and only its fragment changes): the same as Search's press.
function openMessage(view, uuid) {
  const name = hashName(view);
  if (name && uuid) openAt(name, uuid, { chat: view === "#chat" });
}
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.addEventListener("message", (e) => {
    const d = e.data;
    if (!d || d.source !== "sala" || d.kind !== "open-message" || typeof d.id !== "string" || !d.id) return;
    let view = null;
    try { view = SalaAddress.read(new URL(String(d.url || ""), document.baseURI)); } catch { /* an address that is none */ }
    if (view) openMessage(view, d.id);
  });
}
window.addEventListener("hashchange", () => {
  const id = SalaAddress.messageOf(location.hash), view = id && SalaAddress.read(location);
  if (!id || !view) return;
  if (nav.cur) navWrite(nav.cur, view, false);   // the address is the view's own path again (its history record put back: the fragment's entry has none)
  openMessage(view, id);
});
function focusEntry(chat) {
  const f = state.focusAt;
  state.focusAt = null;
  let m = f.uuid ? chat.querySelector(`:scope > .msg[data-uuid="${CSS.escape(f.uuid)}"]`) : null;
  while (m && m.offsetParent === null) m = m.previousElementSibling;   // a hidden tool row: the nearest one shown before it
  if (m && !m.classList.contains("msg")) m = null;
  if (!m) {
    const s = state.current;
    setStatus(() => tl(f.session && s && s.sessionId && s.sessionId !== f.session ? "app.st.earlier"
      : ahead.active   // opened around the entry (openAround): the chat is where the entry was, it just does not show it
        ? "app.st.notShown" : "app.st.notIn"), "");
    return;
  }
  chatScroll.pinned = false;
  // an arrived row's answer too tall to stand in the middle is shown from its start, under the pinned lists where they stand in the pane. A message not yet on screen
  // stands at a guessed height (style.css content-visibility), so it is drawn before it is measured
  if (f.answer) m.style.contentVisibility = "visible";
  const bar = $("#chat-strip-wait"), under = f.answer && bar && pane().contains(bar) ? bar.offsetHeight : 0;
  if (f.answer && m.offsetHeight > pane().clientHeight - (parseFloat(getComputedStyle(pane()).scrollPaddingTop) || 0) - 2 * under) { m.style.scrollMarginTop = under + "px"; m.scrollIntoView({ block: "start" }); }
  else m.scrollIntoView({ block: "center" });
  chatScroll.lastTop = pane().scrollTop;
  // the chat session's layer draws a message again as another node when its text changes (the one read on its own, then the thread's own copy): it lights the new node (litAgain)
  const lit = state.lit = { uuid: f.uuid, until: Date.now() + 4000 };
  m.classList.add("search-hit");
  setTimeout(() => {
    if (state.lit === lit) state.lit = null;
    m.classList.remove("search-hit");
    for (const x of chat.querySelectorAll(":scope > .msg.search-hit")) x.classList.remove("search-hit");
  }, 4000);
}
// the entry lit by focusEntry, lit again on the node the chat holds for it now (a new one when the message was drawn again)
function litAgain(chat) {
  const lit = state.lit;
  if (!lit || Date.now() >= lit.until) return;
  const m = chat.querySelector(`:scope > .msg[data-uuid="${CSS.escape(lit.uuid)}"]`);
  if (m) m.classList.add("search-hit");
}

const lastUuid = () => { const xs = $("#chat").querySelectorAll(":scope > .msg[data-uuid]"); return xs.length ? xs[xs.length - 1].dataset.uuid : null; };
function scrollAnchor() {
  const p = pane();
  const top = p.getBoundingClientRect().top;
  for (const m of $("#chat").querySelectorAll(":scope > .msg[data-uuid]")) {
    const r = m.getBoundingClientRect();
    if (r.bottom > top) return { uuid: m.dataset.uuid, off: r.top - top, scrollTop: p.scrollTop };
  }
  return { uuid: null, off: 0, scrollTop: p.scrollTop };
}
function restoreAnchor(a) {
  const p = pane();
  const m = a.uuid && $("#chat").querySelector(`:scope > .msg[data-uuid="${CSS.escape(a.uuid)}"]`);
  if (m) p.scrollTop += m.getBoundingClientRect().top - p.getBoundingClientRect().top - a.off;
  else p.scrollTop = a.scrollTop;
  chatScroll.lastTop = p.scrollTop;
}

/* ---------- chat scroll: pinned to the bottom like a chat app ---------- */
// Pinned: the view follows the bottom (on open, as late content such as images changes height, on new messages).
// Only the user scrolling up unpins; reaching the bottom again re-pins. Programmatic scrolls only ever go down,
// so they cannot unpin.
const chatScroll = { pinned: true, unseen: false, lastTop: 0, saved: null, toggledAt: -Infinity, heldAt: null,
  // a card that grew under a finger left the thread's end without the reader moving (chatanswer.js, holdStill): a new message still takes it there.
  // Called as one arrives, here and in chatlayer.js
  takeHeldEnd() {
    if (state.tab === "chat" && this.heldAt === pane().scrollTop) this.pinned = true;
    this.heldAt = null;
  },
};
const NEAR_BOTTOM = 80;
const pane = () => $("#chat-pane");
const distFromBottom = () => { const p = pane(); return p.scrollHeight - p.scrollTop - p.clientHeight; };
function scrollToBottom() { const p = pane(); p.scrollTop = p.scrollHeight; chatScroll.lastTop = p.scrollTop; }
function pinToBottom() { if (ahead.active) { goLive(); return; } chatScroll.pinned = true; chatScroll.unseen = false; if (state.tab === "chat") scrollToBottom(); updateJump(); }
function updateJump() {
  const b = $("#jump");
  const show = state.tab === "chat" && !!(state.current || sleeperHere()) && !chatScroll.pinned && (ahead.active || distFromBottom() > NEAR_BOTTOM);
  b.hidden = !show;
  b.textContent = chatScroll.unseen ? tl("app.jump.new") : "↓";
  b.classList.toggle("wide", chatScroll.unseen);
  if (show && window.SalaAnswerFrame?.covers?.(b)) b.hidden = true;   // never over a card's frame: it is back once the frame is scrolled from under it
}
pane().addEventListener("scroll", () => {
  const p = pane();
  if (state.tab !== "chat" || !p.clientHeight) return;
  if (ahead.active) chatScroll.pinned = false;   // far back: the bottom is a page's end, not the live end
  else if (distFromBottom() < NEAR_BOTTOM) { chatScroll.pinned = true; chatScroll.unseen = false; }
  else if (p.scrollTop < chatScroll.lastTop) chatScroll.pinned = false;
  chatScroll.lastTop = p.scrollTop;
  updateJump();
}, { passive: true });
// Re-scroll while pinned whenever the content or the viewport changes size (images, fonts, the composer growing,
// the phone keyboard). It runs after layout and before paint, so nothing visibly jumps.
new ResizeObserver(() => {
  if (state.tab !== "chat" || !pane().clientHeight) return;
  if (performance.now() - chatScroll.toggledAt < 400) {
    // the user opened or closed a fold: leave the view where it is
    chatScroll.pinned = !ahead.active && distFromBottom() < NEAR_BOTTOM;
  } else if (chatScroll.pinned) scrollToBottom();
  updateJump();
}).observe($("#chat"));
new ResizeObserver(() => { if (chatScroll.pinned && state.tab === "chat" && pane().clientHeight) scrollToBottom(); updateJump(); }).observe(pane());
// footer links that wrap lose their ::after tap area (markWrappedLinks): when a message is added, when the chat's width
// changes (a resize, a browser zoom, the sidebar; not its height), and when a web font arrives (below): each moves a line break
new MutationObserver((recs) => markWrappedLinks(...recs.flatMap((r) => [...r.addedNodes].filter((n) => n.nodeType === 1))))
  .observe($("#chat"), { childList: true });
let chatWidth = -1;
new ResizeObserver(() => { const w = $("#chat").clientWidth; if (w !== chatWidth) { chatWidth = w; markWrappedLinks($("#chat")); } }).observe($("#chat"));
// A web font (Pretendard's subsets, D2Coding; font-display: swap) arrives after the first layout and changes the text's widths,
// and so where a link breaks, with no change of the chat's width. One call per frame, however many loadingdone events come.
if (document.fonts) {
  let remarkQueued = false;
  const remarkAfterFonts = () => {
    if (remarkQueued) return;
    remarkQueued = true;
    requestAnimationFrame(() => { remarkQueued = false; markWrappedLinks($("#chat")); });
  };
  document.fonts.addEventListener("loadingdone", remarkAfterFonts);
  document.fonts.ready.then(remarkAfterFonts);
}
$("#chat").addEventListener("click", (e) => { if (e.target.closest("summary")) chatScroll.toggledAt = performance.now(); });
$("#jump").addEventListener("click", pinToBottom);

/* ---------- older messages: a page at a time as the chat is scrolled to its top ---------- */
// The stream's reset carries the last 200 messages and `before`, a cursor (a byte offset into the session's transcript)
// for the page that ends where they begin; `start` says the file's start is already in. A line at the top of the chat
// (.older) is watched: when it comes within OLDER_MARGIN px of the view, GET transcript?before=<cursor> fetches the 200
// messages before it, one fetch at a time, and they go in above the oldest shown with the reading position kept (the
// first message in view stays where it was on the screen, whatever the browser's own scroll anchoring did). At the
// file's start the line reads "Start of this conversation" and nothing more is fetched. Earlier conversations (before a
// /clear: another transcript file) are not loaded. A reset (a reconnect, another session) starts it over, and a fetch
// still running for the old one is dropped (gen).
const OLDER_MARGIN = 300;
const older = { pid: null, before: null, start: true, loading: false, gen: 0, failed: false };
const olderObs = new IntersectionObserver((es) => {
  if (es.some((e) => e.isIntersecting)) loadOlder();
}, { root: pane(), rootMargin: `${OLDER_MARGIN}px 0px 0px 0px` });
function olderLine() {
  const n = $("#chat > .older");
  if (!n) return;
  n.textContent = older.loading ? tl("app.older.loading") : older.start ? tl("app.older.start")
    : older.failed ? tl("app.older.failed") : "";
  n.classList.toggle("at-start", older.start && !older.loading);
}
// pid null: no history to page (no messages, no session); d: the reset's {before, start}
function olderReset(pid, d) {
  older.gen++;
  older.loading = false; older.failed = false;
  olderObs.disconnect();
  if (pid == null || !d) { older.pid = null; older.before = null; older.start = true; return; }
  older.pid = pid;
  // an older server sends no cursor: nothing to page, and no marker either
  older.before = Number.isInteger(d.before) ? d.before : null;
  older.start = older.before === null || !!d.start;
  if (older.before === null) return;
  const line = el("div", { class: "older", role: "status", "aria-live": "polite" });
  const head = $("#chat > .ref-page");   // a retired session's lines stay above it
  if (head) head.after(line); else $("#chat").prepend(line);
  olderLine();
  if (!older.start) olderObs.observe(line);
}
// the sentinel is within reach of the view (the observer fires only when that changes: a short page is checked again here)
function olderInReach() {
  const n = $("#chat > .older"), p = pane();
  if (!n || state.tab !== "chat" || !p.clientHeight) return false;
  return n.getBoundingClientRect().bottom > p.getBoundingClientRect().top - OLDER_MARGIN;
}
async function loadOlder() {
  if (older.loading || older.start || older.before === null || older.pid === null) return;
  if (state.tab !== "chat" || !pane().clientHeight) return;  // a hidden chat (the Terminal tab) fetches nothing
  const gen = older.gen, pid = older.pid;
  older.loading = true; older.failed = false;
  olderLine();
  let d = null;
  try {
    const r = await fetch(typeof pid === "object" ? `${pid.url}&before=${older.before}`   // a retired session's (showRetired)
      : `${typeof pid === "string" ? `api/sleeping/${encodeURIComponent(pid)}` : `api/s/${pid}`}/transcript?before=${older.before}${plainFlag() ? "&" + plainFlag() : ""}`);
    if (r.ok) d = await r.json();
  } catch { /* shown below */ }
  if (gen !== older.gen) return;  // a reset (or another session) replaced the chat meanwhile
  older.loading = false;
  if (!d || !Array.isArray(d.messages) || !Number.isInteger(d.before)) { older.failed = true; olderLine(); return; }
  prependOlder(d.messages);
  older.before = d.before;
  older.start = !!d.start || d.before === 0;
  olderLine();
  if (older.start) { olderObs.disconnect(); return; }
  // still at the top (a short page, a tall screen): the next page, after this one has been laid out
  requestAnimationFrame(() => { if (gen === older.gen && olderInReach()) loadOlder(); });
}
function prependOlder(msgs) {
  const chat = $("#chat"), p = pane(), line = $("#chat > .older");
  if (!msgs.length || !line) return;
  // the first element below the line that is in view (or the first one): it stays put on the screen
  const top = p.getBoundingClientRect().top;
  let anchor = line.nextElementSibling;
  for (let n = anchor; n; n = n.nextElementSibling) { if (n.getBoundingClientRect().bottom > top) { anchor = n; break; } }
  const was = anchor ? anchor.getBoundingClientRect().top : 0;
  const frag = document.createDocumentFragment();
  const tools = new Map();
  for (const m of msgs) renderMessage(m, { into: frag, tools, older: true });
  line.after(frag);
  if (anchor) p.scrollTop += anchor.getBoundingClientRect().top - was;
  chatScroll.lastTop = p.scrollTop;
  updateJump();
}

/* ---------- a chat opened far back: the page around an entry, newer pages below it ---------- */
// openAround: GET transcript?around=<pos> gives about 100 messages before the entry and 100 from it on, with `before` (older pages, the
// .older line at the top as usual) and `after`, the cursor for the next newer page. A line at the bottom (.newer) is watched like .older:
// within OLDER_MARGIN px of the view, GET transcript?after=<cursor> brings the next 200 below. While the chat is "ahead" of nothing (not
// at the live end) the stream keeps running but its tail and appends wait in ahead.buffer (and its live `!` block in ahead.live); the
// view is never pinned, and ↓ (the jump button) goes to the live end at once (a fresh open of the chat). When a newer page reaches the
// end of the file (`end`), the waiting messages not already shown (by uuid) go in below it, then any pending bubbles and the live block,
// and the chat is live again as after a normal open. Leaving the chat, another session, or a /clear ends it (aheadStop).
const ahead = { active: false, pid: null, sid: null, after: null, loading: false, failed: false, gen: 0, buffer: [], live: null };
const newerObs = new IntersectionObserver((es) => {
  if (es.some((e) => e.isIntersecting)) loadNewer();
}, { root: pane(), rootMargin: `0px 0px ${OLDER_MARGIN}px 0px` });
function aheadStop() {
  ahead.gen++;
  if (!ahead.active) return;
  Object.assign(ahead, { active: false, loading: false, failed: false, buffer: [], live: null });
  newerObs.disconnect();
  const n = $("#chat > .newer");
  if (n) n.remove();
}
function newerLine() {
  const n = $("#chat > .newer");
  if (n) n.textContent = ahead.loading ? tl("app.newer.loading") : ahead.failed ? tl("app.newer.failed") : "";
}
function noteModel(msgs) {
  for (const m of msgs) if (m.role === "assistant" && m.model) state.modelInfo = { model: m.model, effort: m.effort || "" };
  updateModelLine();
}
async function openAround(s, f, d) {
  state.focusAt = null;
  aheadStop();
  const gen = ahead.gen;
  Object.assign(ahead, { active: true, pid: s.pid, sid: d.session.sessionId, after: null, loading: true, failed: false, buffer: d.messages.slice(), live: null });
  const chat = $("#chat");
  olderReset(null);
  chat.replaceChildren(el("div", { class: "empty", ...tx("app.loadingAround") }));
  chatScroll.pinned = false; chatScroll.unseen = false;
  noteModel(d.messages);   // the composer's model is the live end's, not the page's
  updateInflight(); updateJump();
  let r = null;
  try {
    const res = await fetch(withPlain(`api/s/${s.pid}/transcript?around=${f.pos}`, s));
    if (res.ok) r = await res.json();
  } catch { /* shown below */ }
  if (gen !== ahead.gen) return;   // another open, another session, or a /clear meanwhile
  ahead.loading = false;
  if (!r || !Array.isArray(r.messages) || !Number.isInteger(r.after) || !Number.isInteger(r.before) || (r.session && r.session.sessionId !== ahead.sid)) {
    const tail = ahead.buffer;
    aheadStop();
    showTail(s, { ...d, messages: tail }, false);
    setStatus(() => tl("app.st.aroundFail"), "error");
    return;
  }
  const frag = document.createDocumentFragment();
  const tools = new Map();
  for (const m of r.messages) renderMessage(m, { into: frag, tools, older: true });
  chat.replaceChildren(frag);
  olderReset(s.pid, { before: r.before, start: r.start });
  ahead.after = r.after;
  const line = el("div", { class: "newer", role: "status", "aria-live": "polite" });
  chat.append(line);
  if (r.end) joinLive(); else newerObs.observe(line);
  state.focusAt = f;
  focusEntry(chat);
  updateJump();
}
function newerInReach() {
  const n = $("#chat > .newer"), p = pane();
  if (!n || state.tab !== "chat" || !p.clientHeight) return false;
  return n.getBoundingClientRect().top < p.getBoundingClientRect().bottom + OLDER_MARGIN;
}
async function loadNewer() {
  if (!ahead.active || ahead.loading || ahead.after === null) return;
  if (state.tab !== "chat" || !pane().clientHeight) return;   // a hidden chat (the Terminal tab) fetches nothing
  const gen = ahead.gen, pid = ahead.pid;
  ahead.loading = true; ahead.failed = false;
  newerLine();
  let d = null;
  try {
    const r = await fetch(`api/s/${pid}/transcript?after=${ahead.after}${plainFlag() ? "&" + plainFlag() : ""}`);
    if (r.ok) d = await r.json();
  } catch { /* shown below */ }
  if (gen !== ahead.gen) return;
  ahead.loading = false;
  if (!d || !Array.isArray(d.messages) || !Number.isInteger(d.after) || (d.session && d.session.sessionId !== ahead.sid)) {
    ahead.failed = true; newerLine(); return;
  }
  const line = $("#chat > .newer");
  const frag = document.createDocumentFragment();
  const tools = new Map();
  for (const m of d.messages) renderMessage(m, { into: frag, tools, older: true });
  if (line) line.before(frag);
  ahead.after = d.after;
  newerLine();
  if (d.end) { joinLive(); return; }
  updateJump();
  requestAnimationFrame(() => { if (gen === ahead.gen && newerInReach()) loadNewer(); });
}
// the newer pages met the live end: what the stream brought meanwhile goes in below (each message once), and the chat is live again
function joinLive() {
  const chat = $("#chat");
  const have = new Set([...chat.querySelectorAll(":scope > .msg[data-uuid]")].map((n) => n.dataset.uuid));
  const buf = ahead.buffer, live = ahead.live;
  aheadStop();
  for (const m of buf) if (!(m.uuid && have.has(m.uuid))) renderMessage(m, { live: true });
  for (const p of state.pending) if (p.session === state.selected && !p.node.isConnected) chat.append(p.node);
  if (live) applyLive(live);
  updateInflight();
  if (distFromBottom() < NEAR_BOTTOM) { chatScroll.pinned = true; chatScroll.unseen = false; }
  updateJump();
}
// ↓ while the chat is open far back: the live end, as a normal open shows it
function goLive() {
  const name = state.selected;
  aheadStop();
  selectSession(name, { force: true });
}

/* ---------- the shell's height: what is on the screen ---------- */
// #app is as tall as the visual viewport (visualViewport.height: the part of the page the browser draws), through
// --app-h on <html>; the stylesheet's own value, without this script, is 100dvh. Why not 100dvh alone: that is the
// layout viewport, which Chrome on Android brings up to date only once its own bars (the address bar, the strip over
// the gesture bar) have finished showing or hiding, and after the keyboard closes it can stay at the taller,
// bars-hidden height while the bars are back on the screen; the page is then laid out taller than what is visible and
// its bottom, the composer's lower half, sits under the screen's edge until a scroll or a tap makes Chrome lay it out
// again, which a page that cannot scroll never gives it (on Android Chrome: the
// composer cut off right after a keyboard image paste and the keyboard's close; whole two minutes later, nothing
// changed). The visual viewport is kept current through those transitions, so the shell follows it: on its resize and
// scroll, the window's resize, and when the page is shown again. The keyboard shrinks it the same way
// (interactive-widget=resizes-content in index.html resizes both viewports), so the composer stays above the keyboard
// as before. A pinch-zoom shrinks the visual viewport in CSS pixels without hiding anything: at a scale above 1 both
// variables are dropped and 100dvh holds.
// iOS WebKit ignores interactive-widget=resizes-content: on a focus it leaves the layout viewport at full height and
// scrolls the page up by about the keyboard, so the visual viewport sits vtop = visualViewport.offsetTop below the
// layout viewport's top (0 on Android Chrome and on desktop). A shell of the right height at the page top then has its
// first vtop pixels (the title bar) above the screen and an empty band of the page under it, between the composer and
// the keyboard. --app-top is that offset, and #app, the narrow sidebar, the shell drawer and the wide layout's fixed pieces (the
// toggle and header block, the edge strip, the closed sidebar; style.css, --fixed-top) follow it.
// The soft keyboard up (html.kbd-up): iOS keeps the safe-area's bottom inset (the home bar's room) while the keyboard
// covers the home bar, so the composer, the New session form and the shell drawer drop it, and sit on the keyboard with
// their usual padding only (style.css). It is on while an editable element has the focus, the visual viewport is more
// than 100 px shorter than the layout viewport (about the keyboard's height on iOS, whose layout viewport stays at full
// height; on Android Chrome the keyboard resizes both together and a bar's lag is about 50 px, so it stays off) and
// there is no pinch-zoom; it then stays on until the viewport is back (the blur comes before the keyboard has finished
// closing). A hardware keyboard (an editable has the focus, nothing is covered) leaves it off.
const KBD_MIN = 100;
function editableFocused() {
  const a = document.activeElement;
  if (!a || a === document.body) return false;
  if (a.tagName === "IFRAME") return true;   // the terminal (Terminal tab, shell drawer) is a frame: its keys come from the soft keyboard, and the viewport check below decides
  return a.matches("input, textarea, select, [contenteditable]:not([contenteditable=false])") && !a.matches("input[type=button], input[type=submit], input[type=reset], input[type=checkbox], input[type=radio], input[type=range], input[type=file], input[type=color], input[type=image]");
}
const shellFit = { h: null, top: null, raf: 0, late: 0 };
function fitShell() {
  shellFit.raf = 0;
  const vv = window.visualViewport, root = document.documentElement;
  if (!vv) return;
  if (vv.scale > 1.01 || !(vv.height > 0)) {
    root.classList.remove("kbd-up");
    root.classList.remove("kbd-shown");
    if (shellFit.h !== null) { shellFit.h = null; root.style.removeProperty("--app-h"); }
    if (shellFit.top !== null) { shellFit.top = null; root.style.removeProperty("--app-top"); }
    return;
  }
  const h = Math.round(vv.height * 10) / 10;
  if (h !== shellFit.h) { shellFit.h = h; root.style.setProperty("--app-h", h + "px"); }
  const top = Math.max(0, Math.round((vv.offsetTop || 0) * 10) / 10);
  if (top !== shellFit.top) {
    shellFit.top = top;
    if (top > 0) root.style.setProperty("--app-top", top + "px"); else root.style.removeProperty("--app-top");
  }
  // on: an editable (or the terminal's frame) has the focus and the viewport is short; once on it stays while the viewport is
  // short, even after the blur: iOS keeps the visual viewport shrunken until the keyboard's closing animation ends, and giving
  // the inset back at the blur would push the composer up by it for those frames
  const short = window.innerHeight - vv.height > KBD_MIN;
  root.classList.toggle("kbd-up", short && (editableFocused() || root.classList.contains("kbd-up")));
  fitKeyboardShown(vv, root);
}
// html.kbd-shown: the composer's editor has the focus AND the soft keyboard is up (it covers the screen's bottom), which is what hides the phone's tab
// bar (v3-rail.css). The focus alone is not the keyboard: Android's Back closes the keyboard and leaves the focus on the editor. The keyboard is up
// when html.kbd-up says so (iOS), or, on a touch screen, when the visual viewport is over KBD_MIN under the tallest seen at this width (Android Chrome
// resizes both viewports together; chatanswer.js tests it the same way). A window resized short on a desktop, and a hardware keyboard, hide nothing.
const kbdTall = new Map();
const kbdCoarse = window.matchMedia("(pointer: coarse)");
function fitKeyboardShown(vv, root) {
  const w = Math.round(vv.width), tall = Math.max(kbdTall.get(w) || 0, vv.height);
  kbdTall.set(w, tall);
  const a = document.activeElement;
  const typing = !!(a && a.closest("#composer-editor"));
  root.classList.toggle("kbd-shown", typing && (root.classList.contains("kbd-up") || (kbdCoarse.matches && tall - vv.height > KBD_MIN)));
}
// one layout a frame while something animates (the keyboard, a bar), and a late pass once it has settled, in case the
// last event came before the bar's final position
function fitShellSoon() {
  if (!shellFit.raf) shellFit.raf = requestAnimationFrame(fitShell);
  clearTimeout(shellFit.late);
  shellFit.late = setTimeout(fitShell, 350);
}
if (window.visualViewport) {
  window.visualViewport.addEventListener("resize", fitShellSoon);
  window.visualViewport.addEventListener("scroll", fitShellSoon);
  window.addEventListener("resize", fitShellSoon);
  window.addEventListener("pageshow", fitShellSoon);
  document.addEventListener("focusin", fitShellSoon);   // a focus change decides kbd-up
  document.addEventListener("focusout", fitShellSoon);
  window.addEventListener("blur", fitShellSoon);   // focus moving into the terminal's frame: the page sees the window blur, not always a focusin
  document.addEventListener("visibilitychange", () => { if (!document.hidden) fitShellSoon(); });
  fitShell();
}

/* ---------- copy ---------- */
const ICON_COPY = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/></svg>';
const ICON_CHECK = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';
// "5 min ago" on hover (relTime is in shared.js: the Overview cards' last line uses it too); the exact time (SALA_TZ zone, with its label) in the tooltip; refreshed every 30 s
const ZONE_FMT = zoneFormat(() => SalaI18n.locale(), { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
const zoneWhen = (t) => ZONE_FMT.format(t) + " " + zoneLabel(new Date(t));   // "Thu, Oct 22, 09:05 UTC": the SALA_TZ zone and its own label
function stamp(ts) {
  const t = typeof ts === "number" ? ts : Date.parse(ts || "");
  if (Number.isNaN(t)) return null;
  return el("span", { class: "stamp", "data-t": String(t), title: zoneWhen(t), text: relTime(t) });
}
function tickStamps() {
  document.querySelectorAll(".stamp[data-t]").forEach((e) => { e.textContent = relTime(+e.dataset.t); });
  // the Overview cards' last line (sessions.js updatedFoot) ages on this same tick
  document.querySelectorAll(".c-updated[data-t]").forEach((e) => { e.textContent = agoLine(+e.dataset.t, +e.dataset.stale); });
}
setInterval(tickStamps, 30000);
function retimeStamps() {
  document.querySelectorAll(".stamp[data-t]").forEach((e) => { e.title = zoneWhen(+e.dataset.t); });
  tickStamps();
}
SalaI18n.onChange(retimeStamps);
function copyBar(text, ts) { return el("div", { class: "actions" }, stamp(ts), copyButton(text, "copy-btn", "app.copyMsg")); }
// the icon parsed once and cloned: an innerHTML parse per button was a visible slice of a long history's render
const svgNode = (svg) => { const t = document.createElement("template"); t.innerHTML = svg; return t.content.firstElementChild; };
const COPY_ICON = svgNode(ICON_COPY);
function copyButton(text, cls, label = "common.copy") {
  const b = el("button", { class: cls, type: "button", ...tx("common.copy", null, "title"), ...tx(label, null, "aria-label") });
  b.append(COPY_ICON.cloneNode(true));
  b.addEventListener("click", async () => {
    const ok = await copyText(text);
    b.innerHTML = ok ? ICON_CHECK + "<span>" + tl("app.copied") + "</span>" : "<span>" + tl("app.copyFailed") + "</span>";
    b.classList.add("done");
    clearTimeout(b._t);
    b._t = setTimeout(() => { b.innerHTML = ICON_COPY; b.classList.remove("done"); }, 1600);
  });
  return b;
}

/* ---------- chat rendering ---------- */
function fold(cls, summaryKids, bodyKids) {
  return el("details", { class: "fold " + cls }, el("summary", {}, ...summaryKids), el("div", { class: "body" }, ...bodyKids));
}
const pre = (text) => el("pre", { text });
// The output of a finished `!` command: open under its "! <cmd>" line, in a box headed "Output · N lines" with a
// Fold button (aria-expanded) that closes and opens it. Over BANG_LINES lines only the first BANG_LINES show, and a
// "Show all N lines" button opens the rest in place. Everything else a notice carries (a slash command's output, a message
// from another session, a task notification) stays a closed fold.
const BANG_LINES = 12;
let bangSeq = 0;
function bangOutput(b) {
  const text = String(b.text || "");
  const all = text ? text.split("\n") : [];
  const n = all.length;
  const id = "bang-out-" + (++bangSeq);
  // the text is a keyboard-scrollable region (tabindex 0, named); an empty output has nothing to scroll
  const out = el("pre", n ? { tabindex: "0", ...tx("app.bang.text", null, "aria-label") } : {}, ...(n ? linkNodes(n > BANG_LINES ? all.slice(0, BANG_LINES).join("\n") : text) : [el("span", { class: "bang-none", ...tx("app.noOutput") })]));
  const body = el("div", { class: "bang-body", id }, out);
  if (n > BANG_LINES) {
    const more = el("button", { type: "button", class: "bang-more", ...tx("app.bang.more", { n }), onclick: () => {
      out.replaceChildren(...linkNodes(text));
      foldBtn.focus();  // this button is about to go: focus moves to the Fold button, not to the page body
      more.remove();
    } });
    body.append(more);
  }
  const note = truncNote(b);
  if (note) body.append(note);
  // the label stays "Fold output"; aria-expanded carries the state (the arrow in the CSS shows it to the eye)
  const foldBtn = el("button", { type: "button", class: "bang-fold", ...tx("app.bang.fold"), "aria-expanded": "true", "aria-controls": id });
  foldBtn.addEventListener("click", () => {
    const open = foldBtn.getAttribute("aria-expanded") !== "true";
    foldBtn.setAttribute("aria-expanded", open ? "true" : "false");
    body.hidden = !open;
  });
  return el("div", { class: "bang-out", role: "group", ...tx("app.bang.out", null, "aria-label") },
    el("div", { class: "bang-head" }, el("span", { class: "bang-title", ...tx("app.bang.title", { n }) }), foldBtn),
    body);
}
const truncNote = (b) => (b.truncated ? el("div", { class: "trunc", ...tx("app.truncated") }) : null);
function thumbs(urls) {
  if (!urls || !urls.length) return null;
  // not lazy: images settle while the view is still pinned to the bottom, instead of shifting it later
  return el("div", { class: "thumbs" }, ...urls.map((u) =>
    el("a", { href: u, target: "_blank", rel: "noopener" }, el("img", { class: "thumb", src: u, alt: tl("app.img.alt") }))));
}
// An image the session sent with SendUserFile, inline in its reply: lazy (a long history does not fetch every image at
// once; a placeholder keeps the height until it loads, and the pinned view follows the resize), tap to open the full
// image in a new tab, the caption under it. A file that is gone, too large or not served shows its name instead.
function sentImage(b) {
  const url = SalaHost.here(b.url);
  const img = el("img", { class: "sent-img", src: url, alt: b.caption || b.name || tl("app.img.sentAlt"), loading: "lazy", decoding: "async" });
  const fig = el("figure", { class: "sent" }, el("a", { href: url, target: "_blank", rel: "noopener", title: tl("app.img.open") }, img));
  img.addEventListener("error", () => fig.replaceChildren(el("div", { class: "sent-missing", text: tl("app.img.missing", { name: b.name || tl("app.img.file") }) })), { once: true });
  if (b.caption) fig.append(el("figcaption", { text: b.caption }));
  return fig;
}
// pending bubbles stay at the bottom until the transcript has them, so real messages go in above them
// (a detached host, a reset's fragment, holds no pending bubbles: the node goes at its end)
const appendToChat = (node, host = null) => {
  if (host) { host.append(node); return; }
  const chat = $("#chat");
  chat.insertBefore(node, chat.querySelector(":scope > .msg.pending, :scope > .inflight, :scope > .live-bang, :scope > .q-card"));
};

// The live block of a running `!` command. Claude Code writes a `!` command's output to the transcript only when
// the command ends, so while it runs the server sends "live" events with the pane's text ({running: true, command, text})
// and, when the output record lands or the input box is back, {running: false}. The block sits at the bottom of the chat,
// under the command's own line, with a Stop button; the command's output box (the bang_output block, bangOutput) replaces it when the command ends.
// There is no answer box here (an answer to a running command is not sent from the page).
function applyLive(d) {
  const chat = $("#chat");
  let box = $("#live-bang");
  if (!d || !d.running) { if (box) box.remove(); return; }
  if (!box) {
    box = el("div", { id: "live-bang", class: "live-bang" },
      el("div", { class: "live-head" },
        el("span", { class: "live-label", ...tx("app.live.label") }),
        el("button", { type: "button", class: "live-stop", ...tx("app.live.stop"), onclick: stopLive })),
      el("pre", { class: "live-out" }),
      el("div", { class: "live-note", hidden: true }));
  }
  const out = $(".live-out", box);
  const text = d.text || tl("app.live.none");
  if (out.textContent !== text) { out.textContent = text; out.scrollTop = out.scrollHeight; }
  box.title = d.command ? "! " + d.command : "";
  if (box.parentNode !== chat || box.nextElementSibling) chat.append(box);  // always the last thing in the chat
  if (chatScroll.pinned) { if (state.tab === "chat") scrollToBottom(); }
  updateJump();
}
function liveNote(text, isErr) {
  const n = $("#live-bang .live-note");
  if (!n) return;
  n.hidden = !text;
  n._fn = typeof text === "function" ? text : null;
  n.textContent = (n._fn ? n._fn() : text) || "";
  n.className = "live-note" + (isErr ? " err" : "");
}
const LIVE_WHY = {
  notLive: "app.live.why.notLive", noPane: "app.live.why.noPane", paneMoved: "app.live.why.paneMoved", notRunning: "app.live.why.notRunning",
  tmux: "app.live.why.tmux",
};
async function stopLive(ev) {
  const btn = ev.currentTarget;
  const s = state.byName.get(state.selected);
  if (!s) return;
  btn.disabled = true;
  liveNote(() => tl("app.live.stopping"));
  try {
    const r = await fetch(`api/s/${s.pid}/stop`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    const j = await r.json().catch(() => ({}));
    if (r.ok) liveNote(() => tl("app.live.sent", { keys: (j.sent || []).map((k) => (k === "C-c" ? "Ctrl-C" : k)).join(", ") }));
    else liveNote(() => tl(Object.hasOwn(LIVE_WHY, j.code) ? LIVE_WHY[j.code] : "app.live.failed", { status: r.status }), true);
  } catch {
    liveNote(() => tl("app.live.unreachable"), true);
  }
  setTimeout(() => { btn.disabled = false; }, 2000);
}

// "Opus 5.5 @ high", from the session's latest reply (a /model or /effort change shows after the next reply)
function updateModelLine() {
  const n = $("#model-line"), mi = state.modelInfo;
  n.hidden = !mi;
  if (mi) { n.textContent = modelLabel(mi.model) + (mi.effort ? " @ " + mi.effort : ""); n.title = mi.model; }
}
// into: a detached host the message goes into instead of the chat (a reset builds its fragment there); tools: that
// host's tool calls by id, so a result finds its call without a scan of everything rendered before it
// older: m is from a page before the ones shown (loadOlder): it says nothing of the current model and answers no pending bubble
// A tap on a ready row is the page's instruction to the session, and the owner sees a short, muted bubble of it ("↩ <ref> <line>", waiting.js readyTapShort) instead: the
// server gives the transcript's copy that way already (block.tap, outbox.py tap_view); a raw turn (this page's own pending one) is shortened here. The board id in it is a link
// when the page knows the item's address (a row of the list it was tapped on gave it: tapRefUrls); else it is plain text.
const isTapBlock = (b) => b.kind === "text" && (b.tap === true || SalaWaiting.isReadyTapText(b.text));
function tapBubble(short) {
  const m = /^(\S+) (\S+) (.+)$/.exec(short), url = m && tapRefUrls.get(m[2]);
  const kids = url ? [document.createTextNode(m[1] + " "), el("a", { href: url, ...linkTarget(url), text: m[2] }), document.createTextNode(" " + m[3])] : [document.createTextNode(short)];
  return el("div", { class: "bubble ready-tap" }, ...kids);
}
function renderMessage(m, { live = false, into = null, tools = null, older = false } = {}) {
  if (m.role === "kept") return renderKept(m, into);
  if (!older && m.role === "assistant" && m.model) { state.modelInfo = { model: m.model, effort: m.effort || "" }; updateModelLine(); }
  const host = into || $("#chat");
  if (!older && m.role === "user") mergePending(m, live);
  // a message made only of thinking and tool calls/results disappears whole when they are hidden (no empty gap)
  const toolsOnly = m.blocks.length > 0 && m.blocks.every((b) => b.kind === "tool_use" || b.kind === "tool_result" || b.kind === "thinking");
  const box = el("div", { class: "msg " + m.role + (toolsOnly ? " tools-only" : ""), "data-uuid": m.uuid });
  const images = [], files = [];
  const texts = [];
  const lastText = m.blocks.filter((b) => b.kind === "text").pop();  // the one that may end in a footer
  for (const b of m.blocks) {
    switch (b.kind) {
      case "text":
        if (m.role === "user" && isTapBlock(b)) box.append(tapBubble(b.tap ? b.text : SalaWaiting.readyTapShort(b.text)));   // a tap on a ready row: its short form, never the turn
        else if (m.role === "user") box.append(el("div", { class: "bubble" }, ...SalaQuote.userParts(b.text, linkNodes, userNodes)));
        else box.append(...replyNodes(b.text, b === lastText, b.localImages));
        texts.push(b.text);
        if (b.truncated) box.append(truncNote(b));
        break;
      case "command":
        box.append(el("span", { class: "cmd", text: b.text }));
        break;
      case "notice":
        box.append(fold("notice", [el("span", { class: "sum", text: b.label || "notice" })], [linkedPre(b.text), truncNote(b)]));
        break;
      case "bang_output":
        // the output record is what ends the running command's live block: the box takes its place in this same tick
        if (live && !into) { const lb = $("#live-bang"); if (lb) lb.remove(); }
        box.append(bangOutput(b));
        break;
      case "thinking":
        box.append(fold("thinking", [el("span", { ...tx("app.thinking") })], [md(b.text)]));
        break;
      case "tool_use": {
        const d = fold("tool", [el("b", { text: b.name }), el("span", { class: "sum", text: b.summary || "" })],
          [pre(b.input), truncNote(b), el("div", { class: "result-slot" })]);
        if (b.id) { d.dataset.toolId = b.id; if (tools && !tools.has(b.id)) tools.set(b.id, d); }  // the first one, as a query finds it
        box.append(d);
        break;
      }
      case "tool_result": {
        const res = el("div", { class: "result" + (b.isError ? " err" : "") }, linkedPre(b.text || tl("app.noOutput")), truncNote(b), thumbs(b.images));
        const target = b.toolUseId && ((tools && tools.get(b.toolUseId)) || host.querySelector(`details.tool[data-tool-id="${CSS.escape(b.toolUseId)}"]`));
        if (target) {
          $(".result-slot", target).replaceChildren(res);
          if (b.isError) target.classList.add("err");
        } else {
          box.append(fold("tool" + (b.isError ? " err" : ""), [el("b", { ...tx("app.toolResult") })], [res]));
        }
        break;
      }
      case "image":
        images.push(SalaHost.here(b.url));
        break;
      case "file_image":
        box.append(sentImage(b));
        break;
      case "upload":   // a file the web sent with the message (chatview._fold_files): a video plays in place, any other file downloads
        files.push(SalaAttach.uploadNode(b.ref, b.name));
        break;
    }
  }
  if (files.length) {
    const f = el("div", { class: "sent-files" }, ...files);
    if (m.role === "user") box.prepend(f); else box.append(f);
  }
  if (m.role === "user" && !images.length && ownThumbs.has(`${SalaHost.now}|${m.uuid}`)) images.push(...ownThumbs.get(`${SalaHost.now}|${m.uuid}`));   // the transcript's copy of a sent message may hold no image block: the sender's own pictures stay
  if (images.length) {
    const t = thumbs(images);
    if (m.role === "user") box.prepend(t); else box.append(t);
  }
  if (m.role === "assistant" && Array.isArray(m.cards)) box.append(...m.cards.map(linkCard).filter(Boolean));   // only the chat session's replies carry `cards` (chatkeep.py)
  if (!box.children.length) return false;
  const copy = texts.join("\n\n").trim();
  if (copy) box.append(copyBar(copy, m.ts));  // no text, no copy/time row
  appendToChat(box, into);
  return true;
}

// A link card under a chat-session reply (chatkeep.with_cards): a /mockup/<n> page of this site or a claude.ai artifact the reply links. It is one <a>, so it takes
// the keyboard's focus, and opens in a new tab with rel noopener (a Canvas page too). What it shows is what the server sent (the artifact link text for an artifact, none for a Canvas: its title is "Canvas <n>",
// and what kind of page it is); nothing is fetched here. A card whose address is neither shape is not drawn and the link stays the plain link in the text.
// Its words are the strings chat.card.*; `tx` words them again in place when the language changes.
function linkCard(c) {
  if (!c || typeof c !== "object") return null;
  let href, label;
  if (c.kind === "mockup" && Number.isSafeInteger(c.n) && c.n > 0) {
    // relative: the page may sit under a path prefix. A card of another board's item (`board`, a name as itemref.py reads one) opens mockup/<board>/<n>, which sala forwards to that board
    href = "mockup/" + (typeof c.board === "string" && /^[A-Za-z][A-Za-z0-9_-]{0,39}$/.test(c.board) ? c.board + "/" : "") + c.n;
    label = tx("chat.card.mockup", { n: c.n });
  } else if (c.kind === "artifact" && /^https:\/\/claude\.ai\/(?:code\/)?artifact\/[A-Za-z0-9_-]+\/?$/.test(String(c.url))) {
    href = c.url;
    label = tx("chat.card.artifact");
  } else return null;
  const kids = [c.title ? el("span", { class: "lc-t", text: String(c.title) }) : el("span", { class: "lc-t", ...label })];
  if (c.title) kids.push(el("span", { class: "lc-l", ...label }));
  kids.push(el("span", { class: "lc-o", ...tx("chat.card.opens") }));
  return el("a", { class: "link-card", href, ...linkTarget(href) }, ...kids);
}

// the chat session's kept-back turns (chatkeep.py): one quiet line each, in the thread where the turn started, drawn only while the strip's switch is on
// (style.css, .msg.kept). The server sends a line again with its uuid when the turn's reply lands (it takes the first one's place) and {gone: true} when the turn
// turned out to be for the owner (its reply shows instead). Never counted as a new message: a hidden line is no news.
function keptSource(src) {
  const k = src && src.kind;
  if (k === "sala") return tl("chat.src.sala");
  if (k === "board") return tl("chat.src.board");
  if (k === "session" && src.name) return tl("chat.src.session", { name: src.name });
  if (k === "task") return tl("chat.src.task");
  if (k === "system") return tl("chat.src.system");
  return tl("chat.src.other");
}
function renderKept(m, into) {
  // a page of history (a detached host) holds each line once, the server has folded a line sent again into the first; only the live chat has an earlier copy to replace
  const old = !into && m.uuid ? $("#chat").querySelector(`:scope > .msg.kept[data-uuid="${CSS.escape(m.uuid)}"]`) : null;
  if (m.gone) { if (old) old.remove(); return false; }
  const k = m.kept || {};
  const kids = [];
  const t = stamp(m.ts);
  if (t) kids.push(t);
  kids.push(el("span", { class: "src", text: keptSource(k.src) }));
  if (k.what) kids.push(el("span", { class: "what", text: k.what }));
  if (k.open) kids.push(el("span", { class: "did", ...tx("chat.kept.open") }));
  else if (k.did) kids.push(el("span", { class: "did", text: k.did }));
  const box = el("div", { class: "msg kept", "data-uuid": m.uuid }, ...kids);
  if (old) old.replaceWith(box); else appendToChat(box, into);
  return false;
}

/* ---------- optimistic send: the message shows at once, then merges with the transcript's copy ---------- */
let pendingSeq = 0;
const QUEUED_AFTER_MS = 60000;
// Claude Code records a pasted image as "[Image #N]" in the prompt text; whitespace may differ
// (the server strips Claude Code's <pasted_content id="..."> wrapper too; done here as well so an older server matches)
const normText = (t) => String(t || "").replace(/<\/?pasted_content(?:\s+id="[^"]*")?\s*>/g, " ")
  .replace(/\[Image #\d+\]/g, " ").replace(/^[\s\p{Cc}\p{Cf}\p{Co}\p{Cn}]+(?=[!/#&])/u, "").replace(/\s+/g, " ").trim();

// "! cmd" runs a shell command in the pane (Claude Code's bash mode). Claude Code records it as a <bash-input> entry, which
// the server turns into a "command" block with the text "! cmd", never a text block: a pending bubble for it merges with
// that block by the command, and is never offered a resend or shown as queued (a shell command run twice is the danger).
// The chat session takes such a line as words (the server marks it), so a message to it is never a shell command here.
const opensBang = (t) => /^\s*!/.test(String(t || ""));
// `chat`: the row the message was written to was the chat session's; a bubble brought back (a reload, the outbox) has none and goes by its session
const isBang = (p) => opensBang(p.text) && !(p.chat || SalaWaiting.isChat(p.session));
const bangCmd = (t) => String(t || "").replace(/^\s*!\s*/, "").replace(/\s+/g, " ").trim();

// live: m is a new line from the stream (not the replay in a reset), so it may take the fallback below
const tapShort = (t) => (SalaWaiting.isReadyTapText(t) ? SalaWaiting.readyTapShort(t) : t);
function matchPending(m, live) {
  const first = SalaWaiting.firstSeen(m.uuid);
  const bang = m.blocks.find((b) => b.kind === "command" && opensBang(b.text));
  if (bang) {
    const bts = Date.parse(m.sentTs || m.ts || "");
    const want = bangCmd(bang.text);
    return state.pending.find((p) => p.session === state.selected && isBang(p) && bangCmd(p.text) === want
      && (Number.isNaN(bts) || bts >= p.sentAt - 120000)) || null;
  }
  const texts = m.blocks.filter((b) => b.kind === "text").map((b) => b.text);
  const t = normText(texts.map(tapShort).join("\n"));
  const n = m.blocks.filter((b) => b.kind === "image").length;
  if (!t && !n) return null;
  const ts = Date.parse(m.sentTs || m.ts || "");   // sentTs: a message read mid-turn, whose ts (shown) is when Claude read it
  const cands = state.pending.filter((p) => {
    if (p.session !== state.selected || p.status === "held" || p.state === "held") return false;   // a held message has not been sent: no transcript line is its copy
    if (p.ob && !first) return false;
    // an older identical prompt is not this one (once the server has the message, its time is the transcript's clock: little slack)
    if (!Number.isNaN(ts) && ts < p.sentAt - (p.mid ? 5000 : 120000)) return false;
    const pt = normText(tapShort(p.sent || p.text));
    if (!pt && !t) return p.images.length === n;
    // a long prompt may come back truncated (TEXT_LIMIT): compare the start
    return pt === t || (pt.length >= 40 && t.length >= 40 && pt.slice(0, 200) === t.slice(0, 200));
  });
  const exact = cands.find((p) => p.images.length === n) || cands[0];
  if (exact) return exact;
  // Fallback when Claude Code changed the text in a way not foreseen here: the first new prompt of the owner's own
  // (a text block, not a notice) to arrive after a send is that send, so it takes the oldest pending bubble.
  if (!live || !texts.length) return null;
  // not a message the server tracks: it says itself when such a one was delivered
  return state.pending.find((p) => p.session === state.selected && !p.ob && p.status !== "held" && !isBang(p) && (Number.isNaN(ts) || ts >= p.sentAt - 10000)) || null;
}

// The pictures a message was sent with, by the uuid of its transcript message, for a copy that holds no image block (a prompt read in the
// middle of a turn, or a line the store drew): the bubble that showed them is gone, and the copy keeps showing them. Its object URLs stay
// until the page closes.
const ownThumbs = new Map();
function mergePending(m, live) {
  const p = matchPending(m, live);
  if (!p) return;
  const urls = p.images.filter((im) => !im.file && im.url).map((im) => im.url);
  const keep = !!m.uuid && urls.length > 0 && !m.blocks.some((b) => b.kind === "image");
  if (keep) {
    ownThumbs.set(`${SalaHost.now}|${m.uuid}`, urls);
  }
  dropPending(p, { keepImages: keep });
}
function dropPending(p, { keepImages = false } = {}) {
  clearTimeout(p.timer);
  p.merged = true;
  state.pending = state.pending.filter((x) => x !== p);
  p.node.remove();
  if (!keepImages) for (const im of p.images) if (im.url) URL.revokeObjectURL(im.url);
  if (p.hold) { p.hold = false; persistHeld(); }
  if (p.ob) SalaWaiting.forget(p);
}

// Why a message failed, in the page's own words, by the "why" code the server or the page gave it. A code not listed here,
// or none, gets one line that names no reason: the server's English is never shown. A "!" command has no Retry button, so it
// has lines of its own (BANG_WHY). It says "could not confirm" only when the command may have run.
const PEND_WHY = {
  unsure: "app.pend.unsure", notTaken: "app.pend.notTaken", lost: "app.pend.why.lost", fileMissing: "app.pend.why.fileMissing",
  unknownCommand: "app.pend.why.unknownCommand", pulledBack: "app.pend.why.pulledBack", takeBackUnread: "app.pend.why.takeBackUnread",
  takeBackStillThere: "app.pend.why.takeBackStillThere", takeBackUnconfirmed: "app.pend.why.takeBackUnconfirmed",
  takeBackStray: "app.pend.why.takeBackStray", inputBox: "app.pend.why.inputBox", moving: "app.pend.why.moving",
  movedAway: "app.pend.why.movedAway", tooLong: "app.pend.why.tooLong",
  notLive: "app.pend.why.notLive", noPane: "app.pend.why.noPane", tmux: "app.pend.why.tmux", dialog: "app.pend.why.dialog",
  window: "app.pend.why.window", windowStays: "app.pend.why.windowStays",
  noInput: "app.pend.why.noInput", unknown: "app.pend.why.unknown", noNet: "app.pend.why.noNet", noReason: "app.pend.why.noReason",
};
const BANG_WHY = {
  notLive: "app.pend.why.bang.notLive", noPane: "app.pend.why.bang.noPane", dialog: "app.pend.why.bang.dialog", window: "app.pend.why.bang.window",
  noInput: "app.pend.why.bang.noInput", inputBox: "app.pend.why.bang.inputBox", notTaken: "app.pend.why.bang.notTaken",
  fileMissing: "app.pend.why.bang.fileMissing", behind: "app.pend.why.bang.behind",
  tooLong: "app.pend.why.bang.tooLong",
};
// a 4xx is the server turning the request down before it ran anything; a tmux failure, a 5xx or no answer leaves it open
const bangKey = (p) => (Object.hasOwn(BANG_WHY, p.why) ? BANG_WHY[p.why]
  : String(p.httpStatus || "").startsWith("4") ? "app.pend.why.bang.refused" : "app.pend.why.bang");
// `tried`: it was being sent when the page was reloaded, so whatever was answered since, it may have gone
const whyKey = (p) => (p.tried ? (isBang(p) ? "app.pend.why.bang" : "app.pend.unsure")
  : isBang(p) ? bangKey(p) : Object.hasOwn(PEND_WHY, p.why) ? PEND_WHY[p.why] : "app.pend.why.other");
const failedLine = (p) => tl(whyKey(p), { status: p.httpStatus || "" }).replace("  ", " ");   // a line that names a status closes up when there is none
// a send's refusal as an error that carries its code; a request that got no answer (fetch throws a TypeError) is "noNet"
// Another machine's length limit (peer_guard.typed_refused) comes with no code, only its words
const uncoded = (error) => (error === "the text is too long" ? "tooLong" : error ? null : "noReason");
const refusal = (r, d) =>
  Object.assign(new Error(d.error || ""),
                { why: d.why || uncoded(d.error), httpStatus: `${r.status} ${r.statusText}`.trim() });
const FAR_TEXT_MAX = 200000;   // characters of one message to a session on another machine (appconst.TEXT_MAX)
const failPend = (p, e) => Object.assign(p, { status: "failed", why: e instanceof TypeError ? "noNet" : e.why || null, httpStatus: e.httpStatus });

function pendingNode(p) {
  // the turn of a tap on a ready row is the short muted bubble (tapBubble) while it waits too: nothing else of it is drawn here (its state is the row's: Waiting, and its Cancel)
  if (SalaWaiting.isReadyTap(p)) return el("div", { class: "msg user local pending ready-tap-msg " + p.status }, tapBubble(SalaWaiting.readyTapShort(p.sent || p.text)));
  const waits = SalaWaiting.waits(p);
  // "pending" keeps a bubble at the bottom: what the transcript gets meanwhile goes in above it (appendToChat)
  const box = el("div", { class: "msg user local " + p.status + (waits ? " waiting" : "") + " pending" });
  const t = thumbs(p.images.filter((im) => !im.file).map((im) => im.url));
  if (t) box.append(t);
  const sentFiles = p.images.filter((im) => im.file);
  if (sentFiles.length) box.append(el("div", { class: "sent-files" }, ...sentFiles.map((im) =>
    im.name.includes("/") && SalaAttach.isVideoName(im.file.name) ? SalaAttach.videoCard(im.name, im.file.name) :
    el("div", { class: "sent-file", title: im.file.name }, SalaAttach.fileIcon(), el("span", { class: "sf-name", text: im.file.name }),
      im.file.size ? el("span", { class: "sf-size", text: SalaAttach.humanSize(im.file.size) }) : null))));
  const shown = p.sent || p.text;   // a reply shows the line it answers, quoted, as the transcript's copy will
  if (shown.trim()) box.append(el("div", { class: "bubble" }, ...SalaQuote.userParts(shown, linkNodes, userNodes)));
  if (waits && p.status !== "held") box.append(SalaWaiting.line(p));
  else if (p.status === "sending") box.append(el("div", { class: "note", text: tl("app.pend.sending") }));   // a "!" command from here on, until "held"
  else if (p.status === "sent" && p.late) box.append(el("div", { class: "note", text: tl("app.pend.late") }));
  else if (p.status === "held") {
    // waiting for the session it was sent to, which is asleep: the wake's state is the band's and the bubble's too; Edit takes the message back
    const w = waking.get(p.session);
    const failed = !!w && w.state === "failed";
    box.append(el("div", { class: "note" + (failed ? " err" : ""), text: failed ? tl("app.pend.heldFailed", { name: shownName(p.session) }) : tl("app.pend.held", { name: shownName(p.session) }) }),
      el("div", { class: "note-actions" },
        ...(!w || failed ? [el("button", { type: "button", text: tl(failed ? "app.sleeping.retry" : "app.sleeping.wake"), onclick: () => wakeSleeper(p.session) })] : []),
        el("button", { type: "button", text: tl("app.pend.edit"), onclick: () => editPending(p) })));
  } else if (p.status === "failed") {
    // the pane's input box holds text the owner left there: the 409 carried it, it is shown, and Replace sends this message after
    // clearing the box (the server clears it only while it still reads exactly this text)
    const held = typeof p.boxText === "string";
    if (held) {
      // both box lines say nothing was sent, which a message that was out at a reload cannot say
      box.append(el("div", { class: "note err", text: tl(p.tried ? "app.pend.unsureBox" : p.boxChanged ? "app.pend.boxChanged" : "app.pend.boxHas") }),
        el("pre", { class: "box-text", text: p.boxText }),
        ...(p.boxHidden ? [el("div", { class: "note", text: tl("app.pend.boxMore") })] : []));
    } else {
      box.append(el("div", { class: "note err", text: failedLine(p) }));
    }
    box.append(
      el("div", { class: "note-actions" },
        ...(held ? [el("button", { type: "button", class: "replace-btn", text: tl("app.pend.replace"), title: tl("app.pend.replaceTip"),
                                   onclick: () => replacePending(p) })] : []),
        // no Retry for a shell command: the failed request may have reached the pane, and a second send would run it twice
        ...(isBang(p) ? [] : [el("button", { type: "button", text: tl("app.pend.retry"), onclick: () => retryPending(p) })]),
        ...(SalaWaiting.isReadyTap(p) ? [] : [el("button", { type: "button", text: tl("app.pend.edit"), onclick: () => editPending(p) })]),
        el("button", { type: "button", text: tl("app.pend.dismiss"), onclick: () => (p.ob ? SalaWaiting.dismiss(p) : dropPending(p)) })));
  }
  box.append(copyBar(p.text, waits ? null : p.sentAt));   // a waiting message has no time: the one shown is when it reached Claude
  return box;
}
// "Send now", for a message that waits in the session's terminal queue (the waiting bubble of static/waiting.js offers it, and only
// for those): Claude reads every waiting message at once and the running step moves to the background. The server decides whether
// that is safe at this moment; a refusal presses nothing, and its reason shows in the status line under the composer, in the page's
// language. `button` (the one pressed, if any) is held disabled while the request is out.
// The reason's words by the "code" of the route's answer (sendnow.py CODES); an answer with a code not listed here names its status.
const SEND_NOW_WHY = {
  crossOrigin: "app.sendnow.why.crossOrigin", notJson: "app.sendnow.why.notJson", notLive: "app.sendnow.why.notLive",
  noPane: "app.sendnow.why.noPane", tmux: "app.sendnow.why.tmux", again: "app.sendnow.why.again", dialog: "app.sendnow.why.dialog",
  draft: "app.sendnow.why.draft", noInput: "app.sendnow.why.noInput", unreadable: "app.sendnow.why.unreadable",
  bangMode: "app.sendnow.why.bangMode", agentScreen: "app.sendnow.why.agentScreen", noQueued: "app.sendnow.why.noQueued",
  noStep: "app.sendnow.why.noStep", bang: "app.sendnow.why.bang", notOneStep: "app.sendnow.why.notOneStep",
  noTranscript: "app.sendnow.why.noTranscript", writing: "app.sendnow.why.writing",
};
async function sendNow(session, button) {
  if (button) button.disabled = true;
  clearStatus();
  let why = null;   // why it was not sent, worded each time the status line is drawn (a language change draws it again)
  try {
    const s = state.byName.get(session);
    if (!s) why = () => tl("app.pend.notLive");
    else {
      const r = await fetch(`api/s/${s.pid}/send-now`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      const d = await r.json().catch(() => ({}));
      if (!r.ok || !d.ok) why = () => (Object.hasOwn(SEND_NOW_WHY, d.code) ? tl(SEND_NOW_WHY[d.code])
        : tl(d.error ? "app.why.http" : "app.pend.noReason", { status: `${r.status} ${r.statusText}`.trim() }));
    }
  } catch {   // the request got no answer
    why = () => tl("app.pend.noNet");
  } finally {
    if (button) button.disabled = false;
  }
  if (why) setStatus(() => tl("app.sendnow.failed", { error: why() }), "error");
}
function redrawPending(p) {
  const n = pendingNode(p);
  if (p.node && p.node.isConnected) p.node.replaceWith(n);
  p.node = n;
  placeInflight();   // a bubble that began or stopped waiting
}

async function deliver(p, retry = false, replace = null) {
  const s = state.byName.get(p.session);
  state.sending = true; refreshSendButton();
  delete p.boxText; delete p.boxChanged; delete p.boxHidden;
  try {
    if (!s) throw Object.assign(new Error(), { why: "notLive" });
    // another machine tells a second try of this message from a new one by this id, and so never types it twice
    if (SalaHost.hostOf(p.session) && !p.sendId) { p.sendId = SalaWaiting.newCid(); persistHeld(); }
    if (p.noRequest) { p.noRequest = false; persistHeld(); }   // from here the server may run it
    const r = await fetch(`api/s/${s.pid}/send`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      // retry: this is the bubble's Retry, so a box that already holds this very message is submitted, not pasted again.
      // replace: the text the box held when the send was refused, which the page showed; the server clears the box only
      // while it still reads exactly that
      body: JSON.stringify({ text: p.text, uploads: p.images.map((im) => im.name), ...(retry ? { retry: true } : {}),
                             ...(replace !== null ? { replace } : {}), ...(p.sendId ? { sendId: p.sendId } : {}) }),
    });
    const d = await r.json().catch(() => ({}));
    if (r.status === 409 && typeof d.boxText === "string") {  // text in the pane's box: show it, and offer Replace
      p.boxText = d.boxText; p.boxChanged = d.boxChanged === true; p.boxHidden = d.boxHidden === true;
      throw refusal(r, d);
    }
    if (r.status === 409 && d.duplicate) {  // the server already pasted this exact message moments ago: drop the copy
      p.merged = true; clearTimeout(p.timer); state.pending = state.pending.filter((x) => x !== p);
      if (p.node) p.node.remove();
      setStatus(() => tl("app.st.dup"), "ok");
      return;
    }
    // a message that waited for a wake, asked again: the woken session's pane has no input box yet (nothing was typed), so it is asked again for a while
    if (r.status === 409 && d.noInputBox === true && p.ready && Date.now() < p.ready) { p.noRequest = true; return "notReady"; }   // nothing typed
    if (!r.ok || !d.ok) throw refusal(r, d);
    if (d.dialogAnswer) {  // a keypress answering a dialog: it never shows in the transcript, so no bubble waits for it
      dropPending(p);
      setStatus(() => (d.otherWindow ? tl("app.st.windowOther")
        : d.dialogAnswer === "Escape" ? tl("app.st.dialogEsc") : tl("app.st.dialogKey", { key: d.dialogAnswer })), "ok");
      if (d.otherWindow) window.SalaQuestionCard?.poll();
      return;
    }
    if (d.imagesPasted && d.imagesAttached < d.imagesPasted) {
      setStatus(() => tl("app.st.imgPartial", { have: d.imagesAttached, total: d.imagesPasted }), "error");
    }
    if (p.merged) return;
    p.status = "sent"; redrawPending(p);
    p.timer = setTimeout(() => {
      if (p.merged || p.status !== "sent") return;
      if (isBang(p)) p.late = true; else p.status = "queued";  // a shell command never reads as "queued"
      redrawPending(p);
    }, QUEUED_AFTER_MS);
  } catch (e) {
    if (p.merged) return;
    // a request that never got an answer (fetch throws a TypeError: the server restarting, the connection lost) is told in words
    failPend(p, e); redrawPending(p);
  } finally {
    state.sending = false; refreshSendButton();
    if (p.hold && p.status !== "sending" && p.status !== "held") p.hold = false;   // its request is answered: nothing to keep for a reload
    persistHeld();
  }
}
function retryPending(p) {
  if (p.ob) { SalaWaiting.retry(p); return; }
  if (state.sending) return;
  p.status = "sending"; p.sentAt = Date.now(); redrawPending(p);
  pinToBottom();
  deliver(p, true);
}
function replacePending(p) {
  if (state.sending || typeof p.boxText !== "string") return;
  const seen = p.boxText;
  p.status = "sending"; p.sentAt = Date.now(); redrawPending(p);
  pinToBottom();
  deliver(p, false, seen);
}
function editPending(p) {
  if (p.ob) { SalaWaiting.edit(p); return; }
  dropPending(p, { keepImages: true });
  toComposer(p);
}
// a message taken out of the chat goes back into the composer; of a session that is not the one shown, into its saved draft
function toComposer(p) {
  if (state.selected !== p.session) {
    try {
      const had = localStorage.getItem(draftKey(p.session)) || "";
      localStorage.setItem(draftKey(p.session), (p.text + (had ? "\n" + had : "")).slice(0, DRAFT_MAX));
    } catch { /* storage unavailable */ }
  }
  const cur = getText();
  if (state.selected === p.session) setText(p.text + (cur ? "\n" + cur : ""));
  const host = SalaHost.hostOf(p.session);
  attach.restore(p.images.map((im) => (im.file ? { kind: "file", name: im.name, fileName: im.file.name, size: im.file.size, host }
                                              : { name: im.name, url: im.url, host })), p.session);
  focusEnd();
  updateJump();
}

/* ---------- tabs and terminal ---------- */
function setTab(tab) {
  if (state.tab === "chat" && tab !== "chat") chatScroll.saved = scrollAnchor();   // a message, not a height: older rows may go in above while the chat is away
  state.tab = tab;
  for (const b of document.querySelectorAll(".tab")) { b.classList.toggle("active", b.dataset.tab === tab); b.setAttribute("aria-pressed", String(b.dataset.tab === tab)); }
  $("#chat-pane").classList.toggle("active", tab === "chat");
  $("#terminal-pane").classList.toggle("active", tab === "terminal");
  if (tab === "chat") {
    if (chatScroll.pinned) scrollToBottom();
    else if (chatScroll.saved) {
      const at = chatScroll.saved;
      chatScroll.saved = null;
      restoreAnchor(at);
      // rows that went in above while the chat was away take their real heights in the next frame: put the message back once more
      requestAnimationFrame(() => requestAnimationFrame(() => { if (state.tab === "chat") restoreAnchor(at); }));
    }
  }
  updateJump();
  if (tab === "terminal") loadTerminal();
}
// a session of another machine: this machine's own terminal view (remote-terminal.html), which shows that session's pane alone. Its pid goes bare,
// with the host beside it (SalaHost keeps them apart in the page's own ids)
const loadRemoteTerminal = (s, host) => {
  const pid = s.pid % 2 ** 32, at = `${s.host}/${pid}/${s.sessionId}`;
  if (state.termLoadedFor === at && host.querySelector("iframe")) return;
  state.termLoadedFor = at;
  if (!(pid > 0) || isSleeping(s)) { host.replaceChildren(el("div", { class: "empty", ...tx("term.remote.asleep") })); return; }
  const src = `static/remote-terminal.html?${new URLSearchParams({ host: s.host, pid: String(pid), sid: SalaHost.bare(s.sessionId || ""), lang: document.documentElement.lang })}`;
  host.replaceChildren(el("iframe", { src, title: tl("term.frameTitleFor", { name: SalaHost.bare(s.name) }) }));
};

// The full terminal of another machine's session (SALA_VM_TERMINAL_HOSTS, the admin's alone): this server's own copy of ttyd's page, whose
// connection names the machine and the session id. "" where it is switched off or there is nothing to attach: the text view then, as before.
const vmTerminalUrl = (s) => {
  if (!state.vmTerminalHosts.includes(s.host) || document.documentElement.dataset.admin === "0" || isSleeping(s) || !(s.pid % 2 ** 32 > 0)) return "";
  const sid = SalaHost.bare(s.sessionId || "");
  return sid ? new URL(`vm-term/${encodeURIComponent(s.host)}/${encodeURIComponent(sid)}/`, document.baseURI).href : "";
};

function loadTerminal() {
  const s = state.current;
  const host = $("#terminal-pane");
  if (!s) { host.replaceChildren(el("div", { class: "empty", ...tx("app.pickFirst") })); return; }
  const far = s.host ? vmTerminalUrl(s) : "";
  if (s.host && !far) return loadRemoteTerminal(s, host);
  const held = /** @type {any} */ (host.querySelector("iframe"));
  if (state.termLoadedFor === (far || s.tmuxSession) && held && (!far || held.contentWindow?.term)) return;   // a linked machine's page that drew no terminal is asked for again
  state.termLoadedFor = far || s.tmuxSession;
  const frame = el("iframe", { src: far || state.terminalUrl + encodeURIComponent(s.tmuxSession), title: tl("term.frameTitleFor", { name: far ? SalaHost.bare(s.name) : s.name }), allow: far ? "clipboard-write" : "clipboard-read; clipboard-write" });
  if (far) frame.dataset.vm = s.host;
  host.replaceChildren(frame);
  hookTerminalClipboard(frame);
  hookTerminalFont(frame);   // D2Coding 14px, as in the Shell; the key log is the Shell's alone
}

/* ---------- composer ---------- */
// The composer is CodeMirror 6 (vendor/cm6-composer.min.js, built from web/vendor-src/cm6-composer): a list item is drawn as a dot with a slight indent while the text stays plain markdown ("- item",
// "1. item"), the caret skips the marker, Backspace at an item's start leaves the list, Tab indents. What the keys do (Enter
// and Shift+Enter, Tab and Shift+Tab, the list continuing, Ctrl+arrows, the guard for an IME composition) is in the
// bundle's entry.js; this file wires the editor to the page: the send, the draft, the placeholder, the images.
//
// Its editable is a contenteditable="true" with the id "input" (`input`, below), not a textarea, so that a phone keyboard
// offers its image insertion: a keyboard on Android (its clipboard chips, its GIFs) inserts an image through
// InputConnection.commitContent, which it offers only to an editor that declares image MIME types, and Chrome on Android
// declares them for a contenteditable, not for a textarea (there the attach button worked, but a paste from
// the keyboard did not). It is "true", not "plaintext-only": an <img> the browser inserts on its own is lifted out into a chip
// (liftImage), and a plaintext-only editable refuses the <img> instead (Chromium 155: execCommand insertImage returns
// false there, insertHTML drops it). For the same reason the bundle turns CodeMirror's EditContext off (it would take the
// keyboard away from the contenteditable on Android).
// getText/setText/selectionOf/selectOffsets are the textarea's value and selection API for the rest of this file; the
// document is the text that is sent, byte for byte.
const touchMode = window.matchMedia("(pointer: coarse) and (hover: none)");
// the long placeholder wraps on a phone; there the short one. Wide and in touch mode (a tablet): Enter is a new line there.
const placeholderFor = () => tl(window.matchMedia("(max-width: 760px)").matches ? "app.composer.label"
  : touchMode.matches ? "app.composer.phTouch" : "app.composer.phKeys");
watchForInsertedImages($("#composer-editor"));
// The attached files are part of a session's draft, kept beside its text (attach.js `keep`; the notes at saveDraft below).
// The draft's one key function holds both: the files go under "files:" + name, and a session's name has no ":".
const draftKey = (name) => "salaweb.draft." + name;
const filesKey = (name) => draftKey("files:" + name);
const KEPT_FILES_MS = 7 * 24 * 60 * 60 * 1000;
// a row (or chip) this old is not brought back to a page or a session opened anew; one on an open page's screen stays
const oldKept = (r) => !(Date.now() - r.at < KEPT_FILES_MS);
const loadKeptFiles = (name) => {
  try {
    const rows = JSON.parse(localStorage.getItem(filesKey(name)));
    return Array.isArray(rows) ? rows.filter(Boolean) : [];
  } catch { return []; }
};
// `removing`: a row has left (sent, removed). A write the store refuses then drops the key first: no old row may come back
const saveKeptFiles = (name, rows, removing) => {
  const key = filesKey(name), write = () => (rows.length ? localStorage.setItem(key, JSON.stringify(rows)) : localStorage.removeItem(key));
  try { write(); return true; } catch {
    if (removing) try { localStorage.removeItem(key); write(); } catch { /* the key stays gone */ }
    return false;
  }
};
const keptFileNames = () => {
  try { return Object.keys(localStorage).filter((k) => k.startsWith(filesKey(""))).map((k) => k.slice(filesKey("").length)); } catch { return []; }
};
for (const name of keptFileNames()) {
  const rows = loadKeptFiles(name), young = rows.filter((r) => !oldKept(r));
  if (!young.length || young.length < rows.length) saveKeptFiles(name, young, true);
}
// A file chooser (or the camera) is noted as it opens: a phone may close the page under it. In a browser the note is the
// tab's own (sessionStorage, which a tab keeps through a reload or a discard), so another tab says nothing of it. The app
// has one page and its web view may lose that storage with its process, so there it is in localStorage. {session, at, open:
// not answered, lost: the words that nothing was attached are due}. A file the app hands to the restored page, before that page has a session on screen, is
// the noted session's; after that it is the session's on screen. A page that loads on an open note waits a little for that file,
// then says at the box that nothing was attached, until something is attached or the words are closed. While they stand a
// send is held: the text goes without a file only by the reader's own "Send without it".
const PICK_KEY = "salaweb.draftpick", PICK_MS = 15 * 60 * 1000, PICK_WAIT_MS = 4000;
const pickStore = () => (IN_APP ? localStorage : sessionStorage);
const readPick = () => {
  try { const p = JSON.parse(pickStore().getItem(PICK_KEY)); return p && p.session ? p : null; } catch { return null; }
};
const freshPick = () => { const p = readPick(); return p && Date.now() - p.at < PICK_MS ? p : null; };
let sessionDrawn = false;   // a session has been on screen since this load (restoreDraft)
let pickHeld = false;   // a send was held: the two choices are shown
const paintPickLost = () => {
  const p = readPick(), shown = !!(p && p.lost && !p.open && p.session === state.selected);
  if (!shown) pickHeld = false;
  $("#pick-lost").hidden = !shown;
  $("#pick-held").hidden = !pickHeld;
};
const writePick = (p) => {
  try {
    if (p) pickStore().setItem(PICK_KEY, JSON.stringify(p));
    else pickStore().removeItem(PICK_KEY);
  } catch { /* storage unavailable */ }
  paintPickLost();
};
const noteChooser = (open, files) => {
  const was = readPick();
  if (!open) {
    if (was) writePick(!files && was.lost ? { ...was, open: false } : null);
  } else if (state.selected) {
    saveDraft();
    writePick({ session: state.selected, at: Date.now(), open: true, lost: was?.session === state.selected && !!was.lost });
  }
};
const clearPick = (name = state.selected) => { if (readPick()?.session === name) writePick(null); };
// true when a send is held: the page was closed under a chooser of this session's and no file has come. Before the words
// are up too (the app's file is still waited for), and nothing typed is touched
const holdForPick = () => {
  const p = readPick();
  if (!p || p.session !== state.selected) return false;
  if (!p.lost && !(p.open && !attach.choosing() && Date.now() - p.at < PICK_MS)) return false;
  pickHeld = true;
  writePick({ ...p, open: false, lost: true });
  return true;
};
// whose a file is that this page's own chooser did not choose (pasted, dropped, handed over by the app); null: the next shown
const pickOwner = () => state.selected || (sessionDrawn ? null : freshPick()?.session || hashName() || null);
// The attachment part of the composer (attach.js): its button, chips, uploads, paste de-duplication and drag and drop. The page keeps the send
// button (put in the row's slot), the notices (#send-status) and the editor's own paste and beforeinput glue (composerImageHandlers, liftImage).
const attach = SalaAttach.create($(".compose-row"), {
  endpoint: "api/upload",
  fetch: apiFetch,
  limits: { perFile: 500 * 1024 * 1024, perImageSource: 20 * 1024 * 1024 },   // the server's caps: config.max_file_upload_bytes, config.max_upload_bytes
  chipsEl: $("#chips"),
  onChange: refreshSendButton,
  onStatus: setStatus,
  onUnauthorized: () => window.SalaSignin?.check(),
  t: tl,
  keep: { load: loadKeptFiles, save: saveKeptFiles, old: oldKept },
  pickOwner,
  onChoosing: noteChooser,
  onChosen: () => clearPick(),
  isBusy: () => state.sending,
  dropTarget: window,
  takesDrops: () => $(".compose-row").getClientRects().length > 0,   // not on a page that hides the composer (the board, Search, Jobs, ...)
  renderSend: (slot) => slot.append($("#send")),
});
$("#send").addEventListener("click", send);
$("#pick-lost-close").addEventListener("click", () => clearPick());
$("#pick-again").addEventListener("click", (e) => { e.stopPropagation(); $(".compose-row .attach-btn").click(); });
$("#pick-send").addEventListener("click", () => { clearPick(); send(); });
// another tab wrote its chips: a sent or removed one goes here too
window.addEventListener("storage", (e) => {
  if (e.key === null) attach.sync();
  else if (e.key.startsWith(filesKey(""))) attach.sync(e.key.slice(filesKey("").length));
});
window.addEventListener("pageshow", (e) => { if (e.persisted) attach.sync(); });
// signing out (or switching account) leaves nothing attached behind
document.addEventListener("click", (e) => {
  if (!(e.target instanceof Element) || !e.target.closest(".v3-acc-link")) return;
  attach.forgetAll();
  for (const name of keptFileNames()) saveKeptFiles(name, [], true);
  writePick(null);
}, true);
const pickAtLoad = readPick();
if (pickAtLoad?.open) setTimeout(() => {
  const p = readPick();
  if (p?.open && p.at === pickAtLoad.at && !attach.choosing()) writePick(Date.now() - p.at < PICK_MS || p.lost ? { ...p, open: false, lost: true } : null);
}, PICK_WAIT_MS);
// a press on a button of the composer (Send, attach, voice) never takes the focus: the focus moving would hide or show the phone tab bar and
// shift the composer under the finger, and the click would miss. The click and the keyboard still work.
for (const ev of ["pointerdown", "mousedown"]) {
  $("#composer").addEventListener(ev, (e) => { if (e.target.closest("button")) e.preventDefault(); });
}
// Indent and Outdent for a phone, which has no Tab key: shown only on a touch screen, with the editor focused and the caret on a
// numbered item. They run the Tab and Shift+Tab command (cm6Composer.indentItem), and a press never takes the focus.
const listKeys = $("#list-keys"), coarse = window.matchMedia("(pointer: coarse)");
let composer = null, input = null, unmounted = "";   // the editor (mountComposer, below); until it is in, the text is here
function syncListKeys() { listKeys.hidden = !(coarse.matches && composer?.hasFocus && cm6Composer.onNumberedLine(composer.state)); }
coarse.addEventListener("change", syncListKeys);
for (const b of listKeys.querySelectorAll("button")) {
  for (const ev of ["pointerdown", "mousedown"]) b.addEventListener(ev, (e) => e.preventDefault());
  b.addEventListener("click", () => { cm6Composer.indentItem(composer, b.dataset.dir === "out"); composer.focus(); syncListKeys(); });
}
function mountComposer() {
  composer = cm6Composer.createEditor($("#composer-editor"), {
    id: "input", label: tl("app.composer.label"), placeholder: placeholderFor(),
    // Enter sends on a desktop, and Shift+Enter is a new line. In touch mode, a phone or a tablet typing on its on-screen
    // keyboard (`(pointer: coarse) and (hover: none)`), Enter is a new line and only the Send button or Ctrl/Cmd+Enter sends,
    // as in the Claude app: an on-screen keyboard has no Shift to hold with Enter (Shift+Enter did not give a new line
    // on some phone keyboards). A keyboard attached to a tablet
    // keeps Shift+Enter and Ctrl/Cmd+Enter. Android in desktop mode (desktop windowing) reports a fine pointer with
    // hover and gets the desktop rule; a phone or tablet with a mouse or keyboard attached stays in touch mode, since
    // Chromium keeps the touchscreen its primary pointer there (ui/base/pointer/pointer_device_android.cc). The query is read
    // at the key, not at load, so a dock is followed. Never during an IME composition (keyCode 229 or isComposing): the
    // bundle's commands leave the key to the browser then.
    touch: () => touchMode.matches,
    onSend: () => send(),
    // a change by typing, a paste or a key; setText makes none (callers refresh)
    onChange: () => {
      window.SalaQuestionCard?.typing(state.current, getText()); refreshSendButton(); saveDraftSoon();
    },
    extensions: [composerImageHandlers(),
      cm6Composer.EditorView.updateListener.of((u) => { if (u.docChanged || u.selectionSet || u.focusChanged) syncListKeys(); })],
  });
  input = composer.contentDOM;   // the editable, #input
  if (unmounted) setText(unmounted);
}
// The composer's own words (the box's name and its placeholder) are the page's language NOW. cm6Composer.resetDoc rebuilds the editor's state from the
// extensions it was created with, which hold the words of the moment of creation, so every setText (a send, a session switch, a draft put back) would
// bring those back: English on a Korean page made before the saved language arrived, or the long placeholder after the window narrowed. These words are
// therefore set in one place, painted at start, on a language, width or touch-mode change, and after every setText.
function paintComposerWords() {
  if (!composer) return;
  input.setAttribute("aria-label", tl("app.composer.label"));
  setPlaceholder();
}
SalaI18n.onChange(() => {   // the words around the draft change; the draft itself is not touched
  paintComposerWords();
  attach.render();
  const frame = $("#terminal-pane iframe");
  if (frame && state.current) frame.title = tl("term.frameTitleFor", { name: state.current.name });
});
const getText = () => (composer ? composer.state.doc.toString() : unmounted);
// the text replaced as a textarea's value= does: no change event, no undo step (the history starts over), the caret at the end
function setText(v) { if (!composer) { unmounted = v; return; } cm6Composer.resetDoc(composer, v); paintComposerWords(); syncListKeys(); }
function selectionOf() { if (!composer) return { start: 0, end: 0, backward: false }; const r = composer.state.selection.main; return { start: r.from, end: r.to, backward: r.head < r.anchor }; }
function selectOffsets(start, end, backward = false) {
  if (!composer) return;
  const len = composer.state.doc.length, a = Math.max(0, Math.min(start, len)), b = Math.max(0, Math.min(end, len));
  composer.dispatch({ selection: backward ? { anchor: b, head: a } : { anchor: a, head: b } });
}
function focusEnd() { if (!composer) return; composer.focus(); const n = getText().length; selectOffsets(n, n); composer.dispatch({ effects: cm6Composer.EditorView.scrollIntoView(n) }); }  // as a textarea's value= leaves the caret
// a quote from the reply's selection (chatquote.js) goes to the end of the composer, as if typed: its text, the buttons, the draft and the focus
let quotedText = null;   // the composer's text as the last quote left it: it ends with the newline the quote added
function quoteInto(block) {
  setText(SalaQuote.appendTo(getText(), block)); quotedText = getText();
  window.SalaQuestionCard?.typing(state.current, getText()); refreshSendButton(); saveDraftSoon(); focusEnd();
}
SalaQuote.init({ insert: quoteInto, label: () => tl("chat.quote") });
let statusFn = null;
function setStatus(msg, kind) { const n = $("#send-status"); statusFn = typeof msg === "function" ? msg : null; n.textContent = statusFn ? statusFn() : msg; n.className = kind || ""; }
function clearStatus() { setStatus("", ""); }
function refreshSendButton() {
  $("#send").disabled = state.sending || attach.isUploading() || chatAhead() || (!getText().trim() && !attach.getUploads().some((u) => u.name));
  attach.refresh();   // the attach button: disabled while sending, busy-marked while a file goes up
}

function send() {
  if (chatAhead()) return;   // no session is selected yet to send to: the text stays in the box
  const asleep = state.current ? null : sleeperHere();   // a sleeping session's chat: its first message is held for the wake
  const s = state.current || asleep;
  if (!s) { setStatus(() => tl("app.pickFirst"), "error"); return; }
  if (state.sending) return;
  attach.sync(state.selected);   // what another tab sent or removed is not sent again
  if (attach.checking()) {   // a kept file the server may no longer have: its answer first
    const from = state.selected;
    attach.checked().then(() => { if (state.selected === from) send(); });
    return;
  }
  if (holdForPick()) return;
  // a chip that is still going up or has failed is never left behind without a word
  if (attach.isUploading()) { setStatus(() => tl("app.up.stillUp"), "error"); return; }
  if (attach.hasFailed()) { setStatus(() => tl("app.up.failedHold"), "error"); return; }
  // the box's text, byte for byte; but with nothing typed after a quote, the newline the quote added is not sent
  const text = getText() === quotedText ? quotedText.slice(0, -1) : getText();
  const ups = attach.getUploads().filter((u) => u.name);
  if (!text.trim() && !ups.length) return;
  if (ups.some((u) => (u.host || "") !== SalaHost.hostOf(s.name))) { setStatus(() => tl("app.up.otherHost"), "error"); return; }
  // refused here, before the box is emptied: the words and the attachments stay where they are. Counted as the server
  // counts, by code point
  if (SalaHost.hostOf(s.name) && [...text].length > FAR_TEXT_MAX) {
    setStatus(() => tl("app.st.tooLong", { max: FAR_TEXT_MAX.toLocaleString("en-US") }), "error");
    return;
  }
  // a question of a session in a VM shown on its card takes the words as its answer (dialogcard.js); they stay in the
  // box until it has gone
  const answered = !asleep && !ups.length && window.SalaQuestionCard?.composed(s, text);
  if (answered) {
    const had = getText();
    answered.then((ok) => { if (ok) answeredFromComposer(s.name, had); });
    return;
  }
  // show it at once, like claude.ai; the composer empties now and the bubble holds the text if sending fails
  // the server's outbox takes the message, so it can be edited or cancelled while it waits. Not a "!" command; nor, to a live session with
  // nothing waiting ahead of it, a slash command (the chat session takes its slash text as words, so it goes as any message does); nor what
  // follows a message this page holds itself (the order is kept)
  const behind = state.pending.some((x) => x.session === s.name && x.status === "held");
  const bang = isBang({ text, session: s.name, chat: s.chat === true });
  const ob = !behind && !bang && (!!asleep || !SalaWaiting.isCommand(s.name, s, text) || SalaWaiting.active(s.name));
  const hold = !ob && (!!asleep || behind);
  const p = { id: ++pendingSeq, session: s.name, chat: s.chat === true, text, images: ups.map((u) => ({ name: u.name, url: u.url, file: u.kind === "file" ? { name: u.fileName, size: u.size } : null })),
              status: hold ? "held" : "sending", sentAt: Date.now(), ...(hold ? { hold: true } : {}), ...(ob ? { ob: true, cid: SalaWaiting.newCid() } : {}) };
  state.pending.push(p);
  setText("");
  quotedText = null;
  clearDraft(s.name);   // sent: nothing to come back to
  window.SalaQuestionCard?.typing(s, "");   // and no question it was begun under
  attach.clear();
  clearStatus();
  redrawPending(p);
  const empty = $("#chat > .empty");
  if (empty) empty.remove();
  placeBubble(p.node);
  pinToBottom();
  if (ob) SalaWaiting.post(p);
  else if (asleep) holdForWake(p);
  else if (hold) releaseHeld(s.name);
  else deliver(p);
}

// the composer's words answered a question card: they leave the box, or the draft of a session left meanwhile, unless
// written in since
const answeredFromComposer = (name, had) => {
  if (state.selected !== name) {
    try { if (localStorage.getItem(draftKey(name)) === had) localStorage.removeItem(draftKey(name)); }
    catch { /* storage unavailable */ }
    return;
  }
  if (getText() !== had) return;
  setText(""); quotedText = null; clearDraft(name); refreshSendButton();
};

// The editor's own handlers run after these (EditorView.domEventHandlers, returning true cancels them): a paste of text,
// plain or with an HTML flavour, is the editor's, which inserts its plain text as one undo step; images never reach it
// (an image-only paste would otherwise replace the selection with nothing).
// A passive trace of what the composer receives on a paste, readable in the console as window.__salaPasteLog: the last
// PASTE_LOG_MAX events (paste, beforeinput, input), each with its type, inputType, the kind and type of every dataTransfer item
// and the number of <img> in the editable; no file bytes, no network, no storage. It reads `items`, not `files`: Chromium
// encodes a clipboard image when `files` is first read. It exists to show what a phone's long-press Paste delivers.
const PASTE_LOG_MAX = 40;
window.__salaPasteLog = [];
function logPasteEvent(e) {
  try {
    const dt = e.clipboardData || e.dataTransfer;
    // a keystroke is no paste: beforeinput and input are logged only when they carry a DataTransfer or a paste, drop or replacement
    if (e.type !== "paste" && !dt && !/^insert(FromPaste|FromDrop|ReplacementText)/.test(e.inputType || "")) return false;
    window.__salaPasteLog.push({
      at: Math.round(performance.now()), type: e.type, inputType: e.inputType || "",
      items: dt ? [...(dt.items || [])].map((i) => i.kind + ":" + i.type) : null,
      types: dt ? [...(dt.types || [])] : null,
      data: typeof e.data === "string" ? e.data.length : null,
      imgs: document.querySelectorAll("#input img:not(.cm-widgetBuffer)").length,
    });
    if (window.__salaPasteLog.length > PASTE_LOG_MAX) window.__salaPasteLog.splice(0, window.__salaPasteLog.length - PASTE_LOG_MAX);
  } catch (err) { /* a trace never breaks a paste */ }
  return false;
}
function composerImageHandlers() {
  return cm6Composer.EditorView.domEventHandlers({
    paste: (e) => logPasteEvent(e) || attach.handlePaste(e),
    beforeinput: (e) => logPasteEvent(e) || attach.handleBeforeInput(e),
    input: logPasteEvent,
    // files dropped on the editor are the window's drop handler's (below); the editor must not read them as text
    drop(e) { return !!(e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length); },
  });
}
const lifted = new WeakSet();
let liftSeq = 0;
async function liftImage(img) {
  const at = performance.now();   // when this link began: the fetch below can take a second for a big image
  // CodeMirror's own <img class="cm-widgetBuffer"> beside a widget (a list marker) has no src and is not an image
  if (lifted.has(img) || img.classList.contains("cm-widgetBuffer") || !img.getAttribute("src")) return;
  lifted.add(img);
  const src = img.getAttribute("src");
  const parent = img.parentNode;
  img.remove();   // the editor may have taken it out of its line already
  if (parent && parent !== input && !parent.classList.contains("cm-line") && !parent.childNodes.length) parent.remove();  // the wrapper it came in, now empty
  refreshSendButton();
  try {
    const blob = await (await fetch(src)).blob();
    // the type the keyboard gave if it is an image the server takes; else the bytes tell (a blob of no type, or "application/octet-stream")
    const given = [blob.type, src.startsWith("data:") ? src.slice(5, src.search(/[;,]/)) : ""].find((t) => SalaAttach.IMAGE_EXT[t]);
    const type = given || await SalaAttach.sniffImageType(blob) || blob.type;
    const file = new File([blob], `keyboard-${++liftSeq}.${SalaAttach.IMAGE_EXT[type] || "img"}`, { type });
    if (attach.seenInEarlierLink(3, file, at)) return;  // the paste or beforeinput of this gesture attached it already
    clearPick();
    await attach.addImage(file);
  } catch (e) {
    setStatus(() => tl("app.up.readFailed", { msg: e.message || e }), "error");
  }
}
// An <img> the browser puts into the editable is lifted out into a chip. The observer is made, and watches the editor's
// mount, before the editor exists: observers are called in the order they were made, so this one removes the node (and the
// <div> it came in) before CodeMirror's own observer reads the DOM and takes the new block for a line of text.
function watchForInsertedImages(host) {
  new MutationObserver((muts) => {
    for (const m of muts) for (const n of m.addedNodes) {
      if (n.nodeType !== Node.ELEMENT_NODE) continue;   // not isConnected: the editor may have dropped the node already
      if (n.tagName === "IMG") liftImage(n);
      else for (const im of n.querySelectorAll("img")) liftImage(im);
    }
  }).observe(host, { childList: true, subtree: true });
}
/* ---------- deploys: the reload banner, the connection state, drafts across a reload ---------- */
// The page remembers the version it loaded (rendered into the HTML) and compares it with that of the server that draws the page
// (api/page-version): at the start of every stream, every 60 s, and when the tab comes back into view. api/config and the streams may
// be answered by another machine (split.py), so the versions they carry only make the page ask. The version is a hash of the page's own
// files (the style sheets left out: pageversion.py), so only a change to the page shows the banner; a server restart that changes
// none of them shows nothing. The page reloads by itself only when nothing can be lost (tab hidden, composer empty, no
// upload or unsent message), else it waits for the click. After a reload that still does not have the server's version, the banner says
// so and nothing asks for another. The Terminal iframe is left alone until the page reloads.
// The style sheets have a version of their own: a change there is swapped into the open page (swapStyles), no banner, no
// reload, nothing of the scroll position or the composer lost.
const LOADED_VERSION = document.querySelector('meta[name="sala-web-version"]')?.content || "";
const LOADED_STYLES = document.querySelector('meta[name="sala-web-styles"]')?.content || "";
const upd = { available: false, stale: false, server: "", lastCheck: 0, styles: LOADED_STYLES, configSeen: false, asked: 0, took: 0 };
const AUTO_RELOAD_GAP_MS = 60000;  // never more than one automatic reload a minute in a tab (no reload loop)
const RELOADED_KEY = "salaweb.updateReload";   // {from, to}: the versions of the last reload made for the banner, until the two agree

// A new style version: every local sheet's <link> is copied with the new ?v=, put right after the old one (the cascade order holds)
// and the old one removed when the copy has loaded, so the page is never unstyled and nothing reloads. A copy that fails to load goes
// and the old sheet stays; the version is not taken as seen, so the next check tries again.
function swapStyles(v) {
  if (!v || !LOADED_STYLES || v === upd.styles) return;
  const before = upd.styles;
  upd.styles = v;
  perfMark("styles", { from: before, to: v });
  for (const old of document.querySelectorAll('link[rel="stylesheet"]')) {
    const m = /^(static\/[^?&]+\.css)(?:[?&]|$)/.exec(old.getAttribute("href") || "");
    if (!m) continue;
    const n = old.cloneNode(false);
    n.setAttribute("href", m[1] + "?v=" + encodeURIComponent(v));
    n.addEventListener("load", () => old.remove());
    n.addEventListener("error", () => { n.remove(); if (upd.styles === v) upd.styles = before; });
    old.after(n);
  }
}
function noteVersion(v, styles) {
  perfMark("version", { server: v || "", loaded: LOADED_VERSION, same: v === LOADED_VERSION });
  if (styles) swapStyles(styles);
  if (!v || !LOADED_VERSION) return;
  if (v === LOADED_VERSION) {
    try { sessionStorage.removeItem(RELOADED_KEY); } catch { /* storage unavailable */ }
    return;
  }
  upd.server = v;
  upd.available = true;
  let last = null;
  try { last = JSON.parse(sessionStorage.getItem(RELOADED_KEY)); } catch { /* storage unavailable */ }
  upd.stale = !!last && (last.to === v || last.from === v);   // that reload did not bring this version, or the server went back
  const words = $("#update-banner span"), key = upd.stale ? "ui.banner.stale" : "ui.banner.updated";
  words.dataset.i18n = key;
  words.textContent = tl(key);
  $("#reload-btn").hidden = upd.stale;
  $("#update-banner").hidden = false;
  maybeAutoReload();
}
function safeToAutoReload() {
  return document.hidden && !getText().trim() && !attach.any() && !attach.choosing() && !freshPick()?.open && !state.sending &&
    !state.pending.some((p) => p.status === "sending" || p.status === "failed");
}
function maybeAutoReload() {
  if (!upd.available || upd.stale || !safeToAutoReload()) return;
  let last = 0;
  try { last = Number(sessionStorage.getItem("salaweb.autoReloadAt")) || 0; } catch { /* storage unavailable */ }
  if (Date.now() - last < AUTO_RELOAD_GAP_MS) return;
  try { sessionStorage.setItem("salaweb.autoReloadAt", String(Date.now())); } catch { /* storage unavailable */ }
  reloadPage("auto");
}
// cause: who asked (auto, banner, menu, overview, late), marked for the timing log before the page goes
function reloadPage(cause) {
  // a reload nobody asked for waits while a chooser or the camera is open, or anything is attached
  if (cause === "late" && (attach.choosing() || freshPick()?.open || attach.any())) return;
  perfMark("reload", { cause: cause || "unknown" });
  if (upd.available) {
    try { sessionStorage.setItem(RELOADED_KEY, JSON.stringify({ from: LOADED_VERSION, to: upd.server })); } catch { /* storage unavailable */ }
  }
  saveDraft(); leaving(true); location.reload();
}
// What api/config tells: read at start and again by every version check (the 60 s one, a tab coming back, a focus), so a
// changed title suffix, zone, scope list or Shell name shows without a reload.
function applyConfig(c) {
  if (c.terminalUrl) state.terminalUrl = c.terminalUrl;
  if (c.shellSession) state.shellSession = c.shellSession;
  if (typeof c.host === "string") state.host = c.host;
  state.shellHost = typeof c.shellHost === "string" ? c.shellHost : "";
  state.noLocalShell = c.noLocalShell === true;
  const terminals = Array.isArray(c.vmTerminalHosts) ? c.vmTerminalHosts : [];
  const switched = String(terminals) !== String(state.vmTerminalHosts);
  state.vmTerminalHosts = terminals;
  if (switched && state.tab === "terminal" && state.current?.host) loadTerminal();   // drawn before the config said
  document.documentElement.toggleAttribute("data-shell-host", !!state.shellHost);
  const cardsChanged = state.loginCard !== c.loginCard || state.usageCard !== c.usageCard;
  state.loginCard = c.loginCard; state.usageCard = c.usageCard;   // false: the card is off on this server and is never asked for
  if (cardsChanged) updateInflight();   // switched on or off under an open session: no list read is due to say it
  if (Array.isArray(c.scopes)) {
    const scopes = c.scopes.filter((x) => typeof x === "string");
    const changed = scopes.join() !== ns.scopes.join();
    ns.scopes = scopes;
    if (changed) nsRenderScopes();
  }
  if (typeof c.defaultScope === "string") state.defaultScope = c.defaultScope;
  paintBrand(typeof c.brand === "string" ? c.brand : "");
  const zoneWas = zone.name + "|" + zone.label + "|" + zone.offsetMin;
  applyZone(c);
  if (zoneWas !== zone.name + "|" + zone.label + "|" + zone.offsetMin) {   // a zone changed under the open page, or came after a thread drawn ahead: the times drawn are drawn again
    if (upd.configSeen) overview.redraw();
    retimeStamps();
  }
  upd.configSeen = true;
  paintShellNames();
}
// The drawing server's versions. Two reads can be answered out of order: an earlier-asked one that comes in last is dropped, so it
// never restyles the page over a newer one (the versions are hashes, so their order comes from when they were asked for).
async function checkPage() {
  const n = ++upd.asked;
  try {
    const r = await fetch("api/page-version", { cache: "no-store" });
    if (!r.ok) return false;
    const d = await r.json();
    if (n >= upd.took) { upd.took = n; noteVersion(d.version, d.styles); }
    return true;
  } catch { return false; /* the server is restarting: the next check or the stream will tell */ }
}
// a config answer a stream brought: when its versions are not the page's, the drawing server is asked (live.js runs the message again when that fails)
function heardConfig(c) {
  upd.lastCheck = Date.now();
  applyConfig(c);
  return (c.version && c.version !== LOADED_VERSION) || (c.styles && c.styles !== upd.styles) ? checkPage() : undefined;
}
async function checkVersion() {
  upd.lastCheck = Date.now();
  const readConfig = async () => {
    try {
      const r = await fetch("api/config", { cache: "no-store" });
      if (r.ok) applyConfig(await r.json());
      return r.ok;
    } catch { return false; }
  };
  const [config, page] = await Promise.all([readConfig(), checkPage()]);
  return config && page;
}
const checkSoon = () => { if (Date.now() - upd.lastCheck > 5000) checkVersion(); };

// The composer's text, per session: unsent text is kept for the session it was typed in and comes back when
// The owner returns to it (the composer itself is emptied when he leaves, so it is never sent to another session). Kept in
// localStorage, so it also survives the installed app being closed. The text is saved 400 ms after the last keystroke, on
// leaving the session, when a chooser opens, and when the page goes (pagehide, hidden); removed once it is sent or emptied.
// The attached files are kept beside it, per session, at every change of a chip (attach.js `keep`): an uploaded one by its
// server name, one still going up by its name alone, and it comes back as interrupted. A phone may close the page without
// a word while the camera is open.
const DRAFT_MAX = 20000, DRAFT_MS = 400;
let draftTimer = null;
function saveDraft(name = state.selected) {
  clearTimeout(draftTimer); draftTimer = null;
  if (!name) return;
  try {
    const t = getText();
    if (t.trim()) localStorage.setItem(draftKey(name), t.slice(0, DRAFT_MAX));
    else localStorage.removeItem(draftKey(name));
  } catch { /* storage unavailable */ }
}
function saveDraftSoon() { clearTimeout(draftTimer); draftTimer = setTimeout(saveDraft, DRAFT_MS); }
function clearDraft(name) {
  clearPick(name);
  clearTimeout(draftTimer); draftTimer = null;
  try { localStorage.removeItem(draftKey(name)); sessionStorage.removeItem(draftKey(name)); } catch { /* storage unavailable */ }
}
// a session under a new name: its draft and chips follow it (called once the page is on the new name)
const carryDraft = (from, to) => {
  if (!from || !to || from === to) return;
  const pick = readPick();
  if (pick?.session === from) writePick({ ...pick, session: to });
  try {
    const t = localStorage.getItem(draftKey(from));
    if (t != null) {
      localStorage.removeItem(draftKey(from));
      const cur = getText();
      setText(cur && cur !== t ? t + "\n" + cur : t); refreshSendButton(); saveDraft();
    }
  } catch { /* storage unavailable */ }
  attach.move(from, to);
};
// a waiting list's answer renamed the open session (waiting.js): the box and the chips move as in any rename, the new name
// shown first; the reader's scroll stays
window.SalaComposerRename = (from, to) => {
  leaveComposer();
  state.selected = to;
  restoreDraft(to);
  carryDraft(from, to);
};
function restoreDraft(name) {
  if (!name) return;
  attach.show(name);
  sessionDrawn = true;
  paintPickLost();
  try {
    let t = localStorage.getItem(draftKey(name));
    if (t == null) {   // a draft the first build kept for this tab: carried over once
      t = sessionStorage.getItem(draftKey(name));
      if (t != null) { sessionStorage.removeItem(draftKey(name)); if (t.trim()) localStorage.setItem(draftKey(name), t.slice(0, DRAFT_MAX)); }
    }
    if (t && !getText()) { setText(t); refreshSendButton(); }
  } catch { /* storage unavailable */ }
}
// leaving the session the composer belongs to (another session, the Overview): its text is kept and the box emptied
function leaveComposer() {
  if (!state.selected) return;
  saveDraft();
  if (getText()) { setText(""); refreshSendButton(); }
  attach.show("");
}

// What a sign-in reload (signin.js) would lose besides the saved drafts: messages that did not go out (a held one is kept already)
// and the rest of a draft longer than DRAFT_MAX. After the sign-in the messages are back as not-sent bubbles (Retry,
// Edit; one that did arrive merges with the transcript's copy). The chips are the draft's. It throws, and the page stays, while
// a chooser is open or when the chips cannot be written.
function keptForSignIn() {
  if (attach.choosing() || attach.working() || !attach.keepAll()) throw new Error("not now: choosing or uploading, or the files cannot be kept");
  const unsent = state.pending.filter((p) => !p.hold && !p.mid && (p.status === "failed" || p.status === "sending")).map((p) => ({   // one with a mid is on the server
    session: p.session, text: p.text, at: p.sentAt, ...(p.status === "failed" ? { why: p.why, httpStatus: p.httpStatus } : { why: "noNet" }), ...(p.ob ? { cid: p.cid } : {}),
    images: p.images.map((im) => ({ name: im.name, file: im.file || { name: im.name, size: 0 } })) }));
  const text = getText(), long = state.selected && text.length > DRAFT_MAX ? { session: state.selected, text } : null;
  return unsent.length || long ? { unsent, long } : null;
}
function restoreFromSignIn(kept) {
  for (const m of kept.unsent) {
    const p = { id: ++pendingSeq, session: m.session, text: m.text, status: "failed", why: m.why, httpStatus: m.httpStatus, sentAt: m.at,
                ...(m.cid ? { ob: true, cid: m.cid } : {}), images: m.images.map((im) => ({ ...im, url: null })), };
    state.pending.push(p);
    redrawPending(p);
    if (p.session === state.selected) $("#chat").append(p.node);
  }
  // kept by an earlier build's sign-in reload: carried over once
  attach.restore((kept.files || []).map((f) => ({ kind: "file", name: f.name, fileName: f.fileName, size: f.size })));
  const long = kept.long;
  if (long && long.session === state.selected && getText() === long.text.slice(0, DRAFT_MAX)) { setText(long.text); refreshSendButton(); }
}

// "Reconnecting…" in the header while the stream or the API is unreachable; shown only if it lasts past 800 ms,
// so a quick restart does not flash it (another machine's stream gives it the time a tap is kept: `after`)
const connDown = new Set();
let connTimer = null;
function setConn(key, down, after = 800) {
  if (down) connDown.add(key); else connDown.delete(key);
  if (key === "sse" && !down) farStreamUp();
  const pill = $("#shell-conn");
  if (!connDown.size) { clearTimeout(connTimer); connTimer = null; if (!pill.hidden) { pill.hidden = true; layoutHeader(); } return; }
  if (pill.hidden && !connTimer) {
    connTimer = setTimeout(() => { connTimer = null; if (connDown.size) { pill.hidden = false; layoutHeader(); } }, after);  // it takes room beside the name
  }
}

$("#reload-btn").addEventListener("click", () => reloadPage("banner"));
window.addEventListener("pagehide", () => saveDraft());
document.addEventListener("visibilitychange", () => { if (document.hidden) { saveDraft(); maybeAutoReload(); } else checkSoon(); });
window.addEventListener("focus", checkSoon);

/* ---------- wiring ---------- */
for (const b of document.querySelectorAll(".tab")) b.addEventListener("click", () => { setTab(b.dataset.tab); setTopMenu(false); });
// the view options sit in a menu under the "⋯" button; a click outside or Escape closes it. A mouse opens it on hover and a
// click on the button pins it (hoverPin: open on hover, stick upon click); touch and pen only tap
const topHover = hoverPin(["#top-menu-btn", "#top-tools"], () => document.body.classList.contains("top-menu-open"), () => setTopMenu(true), () => setTopMenu(false), "hover-top-menu");
function setTopMenu(open) {
  topHover.reset();
  document.body.classList.toggle("top-menu-open", open);
  $("#top-menu-btn").setAttribute("aria-expanded", String(open));
}
$("#top-menu-btn").addEventListener("click", (e) => {
  e.stopPropagation();
  if (topHover.pin()) return;   // open by hover: the click pins it
  setTopMenu(!document.body.classList.contains("top-menu-open"));
});
// Reload in the view options (the installed app has no browser bar): the same path as the
// update banner's button, so the composer's draft is in sessionStorage before the page goes
$("#menu-reload").addEventListener("click", (e) => { setTopMenu(false); if (e.detail === 0) $("#top-menu-btn").focus(); reloadPage("menu"); });   // from the keyboard (detail 0) the focus goes back to ⋯, not to the body
// the overview hides the view options, so it carries the same Reload in its own head
$("#sp-reload").addEventListener("click", () => reloadPage("overview"));
$("#ld-reload").addEventListener("click", () => reloadPage("overview"));  // a lane's details page has the same head chip
document.addEventListener("click", (e) => { if (!e.target.closest("#top-tools, #top-menu-btn")) setTopMenu(false); });
// Escape closes the menu and the top layer (one per press); not one an IME is handling (a Korean composition in the mandate box)
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !e.isComposing) { setTopMenu(false); closeTopLayer(); } });
function setPlaceholder() { if (composer) cm6Composer.setPlaceholder(composer, placeholderFor()); }
SalaLate.then(() => { mountComposer(); paintComposerWords(); });
window.matchMedia("(max-width: 760px)").addEventListener("change", setPlaceholder);
touchMode.addEventListener("change", setPlaceholder);
$("#show-back").addEventListener("change", (e) => { savePrefs({ showAll: e.target.checked }); renderSidebar(); });
$("#show-sleeping").addEventListener("change", (e) => { savePrefs({ showSleeping: e.target.checked }); renderSidebar(); });
// tool calls (and their results) are hidden by default; the class keeps them in the page, so the toggle needs no re-render
function applyShowTools() { document.body.classList.toggle("hide-tools", !state.prefs.showTools); $("#show-tools").checked = !!state.prefs.showTools; }
$("#show-tools").addEventListener("change", (e) => { savePrefs({ showTools: e.target.checked }); applyShowTools(); });
/* ---------- the (?) beside a text that explains ----------
   A (?) is a button and the box it names (aria-controls): .exp-help beside a label (index.html, expHtml in i18n.js) and the chat bar's .wait-help. The box
   opens on a press, a tap or Enter ("pin": until another press, a press elsewhere, Escape or the focus moving on) and under the keyboard's focus ("peek":
   it goes when the focus leaves). A mouse over it opens nothing. */
const TIP_BTN = ".exp-help, .wait-help";
function explainSet(btn, on, how = "pin") {
  const pop = document.getElementById(btn.getAttribute("aria-controls"));
  if (!pop) return;
  pop.hidden = !on;
  btn.setAttribute("aria-expanded", String(on));
  btn.dataset.tip = on ? how : "";
  if (on) explainPlace(pop);
}
// a box that would leave the window, or the pane that cuts it off, is moved back inside (sideways only)
function explainPlace(pop) {
  pop.style.left = "0px";
  let min = 0, max = document.documentElement.clientWidth;
  for (let n = pop.parentElement; n && n !== document.body; n = n.parentElement) {
    if (getComputedStyle(n).overflowX === "visible") continue;
    const r = n.getBoundingClientRect();
    min = Math.max(min, r.left); max = Math.min(max, r.right);
  }
  const r = pop.getBoundingClientRect(), shift = Math.max(min + 8 - r.left, Math.min(0, max - 8 - r.right));
  if (shift) pop.style.left = shift + "px";
}
const tipSet = (btn, on, how) => (btn.classList.contains("wait-help") ? chatHelp(on, how) : explainSet(btn, on, how));
const explainOpen = () => [...document.querySelectorAll('.exp-help[aria-expanded="true"]')];
function tipPeek(btn) {
  if (btn.getAttribute("aria-expanded") === "true") return;
  for (const b of explainOpen()) explainSet(b, false);
  tipSet(btn, true, "peek");
}
document.addEventListener("focusin", (e) => {
  const b = e.target.closest ? e.target.closest(TIP_BTN) : null;
  if (b && b.matches(":focus-visible")) tipPeek(b);
});
document.addEventListener("focusout", (e) => {
  const b = e.target.closest ? e.target.closest(TIP_BTN) : null;
  if (b && b.getAttribute("aria-expanded") === "true" && (e.relatedTarget || b.dataset.tip === "peek")) tipSet(b, false);
});
// the chat bar's (?) has its own press and Escape (buildChatStrip); these are the others'
document.addEventListener("click", (e) => {
  const at = e.target.closest ? e.target : null;
  if (at && at.closest(".exp")) e.preventDefault();   // inside a label or a summary: a press on a (?) or its box ticks, focuses and unfolds nothing
  const btn = at ? at.closest(".exp-help") : null;
  for (const b of explainOpen()) if (b !== btn) explainSet(b, false);
  if (btn) explainSet(btn, btn.getAttribute("aria-expanded") !== "true" || btn.dataset.tip === "peek");
});
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || e.isComposing) return;
  const open = explainOpen(), seen = open.some((b) => b.getClientRects().length > 0);
  for (const b of open) explainSet(b, false);
  if (seen) { e.preventDefault(); e.stopPropagation(); }   // this press shuts the box and nothing under it
}, true);
/* ---------- the sidebar on a wide screen ----------
   It is closed on every load; nothing of it is kept (no pref, no storage). The pointer on the
   strip along the left edge (#side-edge) or on the toggle (#side-open) peeks it open, and leaving the three (the strip, the
   toggle, the sidebar itself) closes it after a short moment, so the way from the toggle to the sidebar does not shut it.
   The toggle and the header (.side-head) are one fixed block at the top left, the same in every state (style.css).
   A click on the toggle pins it until the next click, for this page only, and a pinned sidebar DOCKS beside the page (the title bar and chat move right; a peek slides over the page, title bar included). It stays open while the New session form
   is up or a group is being dragged, and while the pointer is still on it. A phone keeps its drawer. */
const narrow = () => window.matchMedia("(max-width: 760px)").matches;
const side = { peek: false, pin: false, timer: 0 };
const SIDE_LEAVE_MS = 250;
function sideApply() {
  document.body.classList.toggle("side-peek", side.peek);
  document.body.classList.toggle("side-pin", side.pin);
  const btn = $("#side-open"), shown = side.peek || side.pin;
  btn.setAttribute("aria-expanded", String(shown));
  btn.setAttribute("aria-label", tl(shown ? "app.side.hideList" : "ui.hdr.showList"));
  btn.title = tl(shown ? "app.side.hideSidebar" : "ui.hdr.showSidebar");
}
function sidePeek() {
  clearTimeout(side.timer);
  if (narrow() || side.pin) return;   // docked: it is open, there is nothing to peek
  side.peek = true;
  sideApply();
}
function sideLeave() {
  clearTimeout(side.timer);
  if (!narrow() && side.peek) side.timer = setTimeout(sideSettle, SIDE_LEAVE_MS);
}
function sideSettle() {
  const held = !!drag || ["#side-edge", "#sidebar", "#side-open"].some((s) => $(s).matches(":hover"));
  if (held) { side.timer = setTimeout(sideSettle, SIDE_LEAVE_MS); return; }
  side.peek = false;
  sideApply();
}
// the update banner sits above the title bar and pushes it down; the fixed toggle and header follow it (style.css, --banner-h)
new ResizeObserver(() => document.documentElement.style.setProperty("--banner-h", $("#update-banner").offsetHeight + "px")).observe($("#update-banner"));
for (const el of [$("#side-edge"), $("#sidebar"), $("#side-open")]) {
  el.addEventListener("mouseenter", sidePeek);
  el.addEventListener("mouseleave", sideLeave);
}
// the drawer is a page of its own on a phone: opened by a tap it has a history entry, and Back closes it ("selection,
// address, history" above); a row tapped in it only hides it, the navigation's own history step closes its entry
$("#side-open").addEventListener("click", () => {
  if (narrow()) { openDrawer(); return; }
  side.pin = !side.pin;
  clearTimeout(side.timer);
  // Pinning docks it (style.css: beside the page, the title bar and chat move right), closing takes it away at once; either way a
  // peek that was under way is over: after a dock the pointer is no longer on the button (it moved right with the title bar), so
  // a peek left standing would only wait for its leave timer, and after a close the pointer is on nothing yet
  side.peek = false;
  if (!side.pin) { const sb = $("#sidebar"); sb.style.transition = "none"; setTimeout(() => { sb.style.transition = ""; }, 60); }   // unpinning: it goes at once, not sliding out over the title bar that has just moved back
  sideApply();
});
$("#side-close").addEventListener("click", closeDrawer);
$("#scrim").addEventListener("click", closeDrawer);
window.matchMedia("(max-width: 760px)").addEventListener("change", (e) => {   // widened: the drawer is no page any more; the sidebar starts closed at either width
  if (!e.matches) closeDrawer();
  clearTimeout(side.timer);
  side.peek = side.pin = false;
  sideApply();
});
// the overview row closes the sliding sidebar as a session row does (also when the overview is already open)
for (const id of ["#side-chat", "#side-ovw", "#side-new", "#side-harness"]) $(id).addEventListener("click", (e) => { if (!(e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0)) setDrawer(false); });

/* ---------- the sidebar's search box ----------
   At the top of the sidebar on every page (the drawer's top on a phone). Enter opens the Search results page with the box's
   defaults (search.js boxHash) in a NEW TAB, so the page and the chat he was on stay as they are; the box has no filters, the page has them.
   Where phoneOrApp() holds (the installed app, a phone's width) the results open in place (search.js fromBox): a new window there lands
   in Chrome's in-app view, outside sala (see the link handler above). A browser that blocks the new tab (window.open answers null) gets
   the in-place search too, so Enter never does nothing. The new tab is the same page with the search address, which the page opens as a
   reload or a shared link does. The results page's own box and filters search again in place. Ctrl+K (or Cmd+K), anywhere, and "/" outside a text field
   and the composer put the cursor in it: on a wide screen a focused box holds the sidebar open (style.css, #sidebar:has(:focus-visible)),
   on a phone the drawer opens first. Escape leaves the box (and the global Escape then closes the drawer on a phone). */
const sideQ = $("#side-q");
function focusSearch() {
  if (narrow() && !drawerIsOpen()) openDrawer();
  sideQ.focus({ preventScroll: true });
  sideQ.select();
}
$("#side-search").addEventListener("submit", (e) => {
  e.preventDefault();
  const h = search.boxHash(sideQ.value);
  if (!h) return;
  if (!phoneOrApp()) {
    const w = window.open(SalaAddress.url(h), "_blank");   // not the "noopener" feature: it always answers null, and null is how a block is told
    if (w) { w.opener = null; sideQ.blur(); return; }
  }
  setDrawer(false);   // hidden now; its history entry goes with the navigation (go)
  sideQ.blur();
  search.fromBox(sideQ.value);
});
sideQ.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !e.isComposing) sideQ.blur();
});
document.addEventListener("keydown", (e) => {
  if (e.isComposing || e.defaultPrevented) return;
  const k = e.key.toLowerCase();
  if (k === "k" && (e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey) { e.preventDefault(); focusSearch(); }
  else if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !inTextField()) { e.preventDefault(); focusSearch(); }
});

// Install as an app: the service worker at the site root (sw.js, served by app.py) is there for the app's
// installability and intercepts nothing (it has no fetch handler); registered once the page has loaded, so it never competes with the first
// paint. A browser without service workers, or a refused registration (a plain http origin, a blocked script),
// changes nothing: the page works the same without it.
if ("serviceWorker" in navigator) {
  // its lifecycle is marked for the timing log: a worker taking over the page (controllerchange) or installing anew
  const watch = (w) => { if (w) w.addEventListener("statechange", () => perfMark("sw:statechange", { state: w.state })); };
  const register = () => {
    navigator.serviceWorker.register("sw.js").then((reg) => {
      perfMark("sw:registered", { controlled: !!navigator.serviceWorker.controller, installing: !!reg.installing, waiting: !!reg.waiting, active: !!reg.active });
      watch(reg.installing);
      reg.addEventListener("updatefound", () => { perfMark("sw:updatefound"); watch(reg.installing); });
    }).catch((e) => perfMark("sw:error", { msg: String(e && e.message || e).slice(0, 120) }));
  };
  navigator.serviceWorker.addEventListener("controllerchange", () => perfMark("sw:controllerchange"));
  if (document.readyState === "complete") register();
  else window.addEventListener("load", register, { once: true });
}

/* ---------- the shell drawer ----------
   A small console under the page (a bottom sheet over it on a phone): the Shell button at the right end of the title bar, on
   every page, opens it; Ctrl+` toggles it unless focus is in a text field. It is sala's ttyd on /tty/?arg=<shell session>, the
   same sign-in as the Terminal tab, attached to the tmux session sala names in SALA_SHELL_SESSION (api/config shellSession; a plain login bash on this machine, never a Claude
   pane). ttyd-tmux-attach attaches only to a session that exists, so each open first asks the server to make sure it does
   (POST api/shell/open: creates it when missing, touches it not at all otherwise); the frame is built the first time the
   drawer opens (lazily, never at page load) and kept while it is closed: closing hides the drawer and the shell keeps running.
   `created: true` in the answer means the old shell had ended (typed `exit`), so the frame is built again.
   Kept: whether it is open, per browser (localStorage: a phone and a desktop differ, and a sheet with a backdrop must not
   come up on the phone because the desktop left it open), and its height on a wide screen in api/prefs (shellHeight, like laneOrder:
   it follows the owner to every browser). The phone's key row (termclip.js) sends keys the soft keyboard lacks through POST api/shell/keys (a
   fixed list of tmux key names, never text) and pastes into the frame's own terminal. */
const SHELL_OPEN_KEY = "salaweb.shellOpen";
const SHELL_MIN_H = 120;
const shell = { open: false, seq: 0, drag: null, noteTimer: 0, saveTimer: 0 };
const shellBtn = $("#shell-btn"), shellDrawer = $("#shell-drawer"), shellHost = $("#shell-term");

// the tallest it may be: three quarters of what is visible, so the page above it always keeps a bar and a composer
function shellMaxH() { const vh = (window.visualViewport && window.visualViewport.height) || window.innerHeight; return Math.max(SHELL_MIN_H, Math.floor(vh * 0.75)); }
function shellClampH(h) { return Math.min(shellMaxH(), Math.max(SHELL_MIN_H, Math.round(Number(h) || 300))); }
function applyShellHeight() { shellDrawer.style.setProperty("--shell-h", shellClampH(state.prefs.shellHeight) + "px"); }
window.addEventListener("resize", () => { if (shell.open && !shell.drag) applyShellHeight(); });

function shellNote(text) {
  const n = $("#shell-note");
  if (!n) return;   // with Advanced off: the drawer is not in the page (v3-advanced.js)
  n.textContent = text;
  clearTimeout(shell.noteTimer);
  if (text) shell.noteTimer = setTimeout(() => { n.textContent = ""; }, 6000);
}

// the frame, as loadTerminal builds the Terminal tab's: same-origin ttyd, the clipboard allowed, OSC 52 hooked; and the Shell's face and key log
async function ensureShellFrame() {
  const seq = ++shell.seq, far = state.shellHost;   // SALA_SHELL_HOST: that machine's shell; nothing is opened here
  let created = false, session = "";
  if (!far && state.noLocalShell) { shellHost.replaceChildren(el("div", { class: "empty", text: tl("app.shell.none") })); return; }
  if (!far) try {
    const r = await apiFetch("api/shell/open", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    const d = await r.json().catch(() => ({}));
    if (!r.ok || !d.ok) throw new Error(d.error || r.statusText);
    created = !!d.created;
    session = d.session;   // the session the server made or found: the frame attaches to that one
    if (!session) throw new Error(tl("app.shell.noName"));
  } catch (e) {
    const old = /** @type {any} */ (shellHost.querySelector("iframe"));
    if (!old || old.dataset.vm) shellHost.replaceChildren(el("div", { class: "empty", text: tl("app.shell.startFail", { msg: e.message }) }));   // a linked machine's frame is not this one's
    else shellNote(tl("app.shell.checkFail", { msg: e.message }));
    return;
  }
  if (!shell.open || seq !== shell.seq) return;   // closed again (or opened again) while the server answered
  shellNote("");
  const held = /** @type {any} */ (shellHost.querySelector("iframe"));
  // kept only while it is the configured machine's ("" = this one); a linked machine's page that drew no terminal is asked for again
  if (!created && held && (held.dataset.vm || "") === far && (!far || held.contentWindow?.term)) return;
  const frame = el("iframe", { src: (far ? vmShellBase() : state.terminalUrl) + encodeURIComponent(session), title: shellTitle(), allow: far ? "clipboard-write" : "clipboard-read; clipboard-write" });
  if (far) frame.dataset.vm = far;
  shellHost.replaceChildren(frame);
  hookTerminalClipboard(frame);
  hookTerminalFont(frame);
  hookShellTerminal(frame);   // the key log is the Shell's alone (the font is every terminal frame's)
  frame.addEventListener("load", () => shellKeys.hookCtrl(frame));
  // the frame takes the focus when it has loaded, unless the drawer was closed meanwhile or the focus went to the composer or another field
  if (!narrow()) frame.addEventListener("load", () => {
    if (!shell.open || inTextField()) return;
    try { frame.contentWindow.focus(); } catch { /* cross-origin */ }
  }, { once: true });
}

/* the names the server told (api/config: this machine's short hostname and sala's SALA_SHELL_SESSION) on the button, the chip and the
   full-size link; painted when the config arrives and again when the drawer opens */
const shellOwner = () => document.documentElement.dataset.owner !== "0" && !(state.shellHost && document.documentElement.dataset.admin === "0");   // a linked machine's shell is the admin's
const shellMachine = () => state.shellHost || state.host;   // whose shell the drawer shows
const shellTitle = () => (shellMachine() ? tl("app.shell.titleOn", { host: shellMachine() }) : tl("common.shell"));
function paintShellNames() {
  if (!shellDrawer.isConnected) return;   // with Advanced off: the drawer and its button are not in the page (v3-advanced.js)
  $("#shell-full").href = (document.documentElement.dataset.shell ? "/shell?arg=" : "terminal?arg=") + encodeURIComponent(state.shellSession);   // the full-size page (terminal.html), not ttyd's bare page: it carries the clipboard code
  $("#shell-chip").textContent = state.shellHost || (state.host ? state.host + " \u00b7 " : "") + state.shellSession;
  paintShellTip();
}
// the button's tooltip is painted by script (the host arrives with api/config), so its markup carries no data-i18n-title: the
// first apply of the markup could otherwise put the generic one back over the host's
function paintShellTip() { shellBtn.title = shellMachine() ? shellTitle() + " (Ctrl+`)" : tl("ui.hdr.shellTip"); }

function setShell(open, remember = true) {
  if (open && (!shellDrawer.isConnected || !shellOwner())) return;   // the Shell is the owner's (the server refuses any other account too), whatever session is open
  if (open && document.body.classList.contains("termpage-open")) {   // on the terminal page the Shell is shown there, not in a drawer under it
    if (!remember) return;
    const view = "#shell=arg=" + encodeURIComponent(state.shellSession);
    if (state.shellSession && termName(termAt) !== state.shellSession) go(view);
    else $("#termpage-pane iframe")?.contentWindow.focus();
    return;
  }
  shell.open = open;
  shellDrawer.hidden = !open;
  document.body.classList.toggle("shell-open", open);
  shellBtn.setAttribute("aria-expanded", String(open));
  if (remember) { try { localStorage.setItem(SHELL_OPEN_KEY, open ? "1" : "0"); } catch { /* storage unavailable */ } }
  if (open) {
    applyShellHeight();
    paintShellNames();
    ensureShellFrame();
  } else {
    shell.seq++;
    shellKeys.reset();
    if (shellDrawer.contains(document.activeElement)) (shellBtn.closest("#top-tools") ? $("#top-menu-btn") : shellBtn).focus();   // folded into the ⋯ menu (closed by now): its button
  }
}
const toggleShell = () => setShell(!shell.open);

// Ctrl+` toggles, unless focus is in a text field (the composer is a contenteditable)
function inTextField() {
  const a = document.activeElement;
  if (!a || a === document.body) return false;
  return /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) || a.isContentEditable;
}
// one handler wherever the button is: in the bar, or folded into the ⋯ menu as a row, where the tap also closes the menu
// A keyboard activation (detail 0) of the folded row puts the focus back on ⋯ (the menu closes under it); a wide screen's drawer then
// takes the focus into its terminal when the frame loads, and a phone's sheet leaves it on ⋯, where closing the sheet returns it too.
shellBtn.addEventListener("click", (e) => {
  if (shellBtn.closest("#top-tools")) { setTopMenu(false); if (e.detail === 0) $("#top-menu-btn").focus(); }
  toggleShell();
});
$("#shell-close").addEventListener("click", () => setShell(false));
$("#shell-scrim").addEventListener("click", () => setShell(false));
document.addEventListener("keydown", (e) => {
  if (e.isComposing) return;
  if (e.key === "`" && e.ctrlKey && !e.metaKey && !e.altKey && !e.shiftKey && !inTextField()) { e.preventDefault(); toggleShell(); }
  else if (e.key === "Escape" && shell.open && narrow()) setShell(false);   // a sheet over the page closes like one
});

// the height: dragged by the handle (a wide screen), or with the arrow keys on it; saved when the move ends
function saveShellHeight(h) { clearTimeout(shell.saveTimer); shell.saveTimer = setTimeout(() => savePrefs({ shellHeight: h }), 300); }
const shellHandle = $("#shell-handle");
shellHandle.addEventListener("pointerdown", (e) => {
  if (narrow() || e.button !== 0) return;
  e.preventDefault();
  try { shellHandle.setPointerCapture(e.pointerId); } catch { /* no capture: the body class still keeps the frame from taking the pointer */ }
  shell.drag = { y: e.clientY, h: shellDrawer.getBoundingClientRect().height, now: null };
  document.body.classList.add("shell-dragging");
});
shellHandle.addEventListener("pointermove", (e) => {
  if (!shell.drag) return;
  shell.drag.now = shellClampH(shell.drag.h + (shell.drag.y - e.clientY));
  shellDrawer.style.setProperty("--shell-h", shell.drag.now + "px");
});
function endShellDrag() {
  if (!shell.drag) return;
  const h = shell.drag.now;
  shell.drag = null;
  document.body.classList.remove("shell-dragging");
  if (h != null) { state.prefs.shellHeight = h; saveShellHeight(h); }
}
for (const t of ["pointerup", "pointercancel", "lostpointercapture"]) shellHandle.addEventListener(t, endShellDrag);
shellHandle.addEventListener("keydown", (e) => {
  if (narrow() || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
  e.preventDefault();
  const h = shellClampH(shellDrawer.getBoundingClientRect().height + (e.key === "ArrowUp" ? 24 : -24));
  state.prefs.shellHeight = h;
  shellDrawer.style.setProperty("--shell-h", h + "px");
  saveShellHeight(h);
});

// the key row and Paste (a phone), shared with the full-size page: termclip.js
const shellKeys = wireShellKeys($("#shell-keys"), { frame: () => shellHost.querySelector("iframe"), send: sendShellKey, note: shellNote });
async function sendShellKey(key) {
  if (state.shellHost) { typeShellKey(shellHost.querySelector("iframe"), shellNote, key); return; }
  try {
    const r = await apiFetch("api/shell/keys", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key }) }, { tries: 1 });
    if (!r.ok) {
      const d = await r.json().catch(() => ({}));
      throw new Error(d.error || r.statusText);
    }
  } catch (e) {
    shellNote(tl("app.shell.keyFail", { msg: e.message }));
  }
}

/* a link to the Shell (its full-size page, on this page's origin or the board's) opens the drawer where the reader is, on a phone and in the app:
   the app has no session on the board's browser address, and Back closes the sheet. Any other terminal link stays the browser's. */
function isShellLink(a) {
  if (a.id === "shell-full" || !state.shellSession) return false;
  let u;
  try { u = new URL(a.href); } catch { return false; }
  const board = (($("#v3-board") || {}).dataset?.origins || "").split(" ");
  if (u.origin !== location.origin && !board.includes(u.origin.toLowerCase())) return false;
  return [new URL("terminal", document.baseURI).pathname, "/sessions/terminal", ...(document.documentElement.dataset.shell ? ["/shell"] : [])].includes(u.pathname) && u.searchParams.get("arg") === state.shellSession;
}
function shellLinkClick(e) {
  if (e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  const a = e.target.closest && e.target.closest("a[href]");
  if (!a || !shellOwner() || !(narrow() || window.salaApp) || !isShellLink(a)) return;
  e.preventDefault();
  setShell(true);
}
document.addEventListener("click", shellLinkClick);

// on load: the same open/closed as this browser left it (the frame is built only then, still lazily)
function shellRestore() {
  let was = false;
  try { was = localStorage.getItem(SHELL_OPEN_KEY) === "1"; } catch { /* storage unavailable */ }
  applyShellHeight();
  if (was) setShell(true, false);
}

// the title bar's name: "salamander", then " : <suffix>" when the config (SALA_BRAND_SUFFIX, via api/config) has one; textContent only
function paintBrand(suffix) {
  const el = document.querySelector(".brand");
  if (el) el.textContent = TITLE_END ? "stackshot" : suffix ? "salamander : " + suffix : "salamander";
}

// the language control at the foot of the session list: the choice is kept on the server with the other settings, and the page is
// served in it (<html lang>), so a reload starts in it with no flash of the other
for (const b of document.querySelectorAll(".side-lang [data-lang]")) {
  b.addEventListener("click", () => {
    const next = SalaI18n.norm(b.dataset.lang);
    SalaI18n.setLang(next);   // the language already chosen too: its words are asked for again if they never came
    if (next !== state.prefs.lang) savePrefs({ lang: next });
  });
}
SalaI18n.onChange(() => {
  renderSidebar();
  showSideNote();
  sideApply();
  paintShellNames();
  const frame = shellHost.querySelector("iframe");
  if (frame) frame.title = shellTitle();
});

// text that script paints over the markup (the header's name, the shell button's tooltip) has no data-i18n in the markup, so it is
// worded here in the page's language at start; a language change repaints it through the onChange hooks above
retitle();
paintShellTip();

(async function init() {
  perfMark("init", { controlled: !!(navigator.serviceWorker && navigator.serviceWorker.controller), hash: here().slice(0, 40) });
  // the chat view's thread is drawn from the request chatboot.js sent at the top of the page, waiting for nothing below
  if (window.SalaThreadLayer) SalaThreadLayer.early(window.SalaFirstRead);
  const lanes = Promise.race([loadLaneNames(), sleep(800)]);   // the lanes' display names (sala's): a view that draws sessions waits for them briefly (a label says the lane code until they come, and the next poll draws them)
  await Promise.all([
    (async () => {
      try {
        upd.lastCheck = Date.now();
        applyConfig(await (await apiFetch("api/config", { cache: "no-store" })).json());
      } catch { /* default */ }
    })(),
    loadPrefs(),
  ]);
  // the toggle used to live in this browser's localStorage: carry it over once
  try {
    const legacy = localStorage.getItem("salaweb.showBack");
    if (legacy != null) {
      localStorage.removeItem("salaweb.showBack");
      if (JSON.parse(legacy) === true && !state.prefs.showAll) savePrefs({ showAll: true });
    }
  } catch { /* storage unavailable */ }
  $("#show-back").checked = !!state.prefs.showAll;
  $("#show-sleeping").checked = !!state.prefs.showSleeping;
  overview.redraw();   // the Agents list's saved grouping and folds, if the list was drawn before the prefs came
  applyShowTools();
  loadChatMarks();   // the sidebar's chat entry: its name and marks, whichever view opens first
  // a page that reads nothing of the session list is drawn now, not after it; one Advanced keeps back is left for below, where its redirect knows the chat
  const listless = (jobsHash() || harnessHash() || termHash() || machinesHash() || usageHash() || boardShown()) && !(window.SalaV3Advanced && SalaV3Advanced.route(here()) !== null);
  const drawnAt = listless ? here() : null;
  if (listless) route();
  // the view the page opens on decides what is read: the address's, or for a launch with none the one it is rewritten to below (one Advanced keeps back is the chat's)
  const bare = hashName() === null && !overviewFamily() && !newPageHash() && !searchHash() && !harnessHash() && !termHash() && !jobsHash() && !boardShown();
  // a phone or the installed app launched with no view: the view it was last on (a saved Session list is the Agents
  // tab, a saved Overview the Usage page), else the default. A wide browser: the default. With a chat session,
  // address.js `reopened` says what counts
  const saved = bare && phoneOrApp() ? SalaAddress.reopened(rememberedView(), chatSessionName()) : "";
  const last = saved === "#list" ? "#sessions" : saved === "#overview" ? "#usage" : saved;
  const opening = !bare ? here() : PAGE_HASHES.includes(last) || hashName(last) !== null ? last : SalaAddress.fallback(!!chatSessionName());
  openedView = opening;
  const wholeList = listWanted((window.SalaV3Advanced && SalaV3Advanced.route(opening)) || opening);
  if (wholeList) await lanes;
  const asked = wholeList ? await readList() : await loadSessionRows(window.SalaFirstRead && window.SalaFirstRead.rows);   // readList: a tab drawn above has asked already
  restoreHeld(asked);   // what a reload left held for a sleeping session comes back before the chat is drawn
  movedAway.watch();
  const name = hashName();
  if (name) perfMark("restore", { session: name });
  if (bare) {
    // the launch entry is rewritten (replaceState), so Back is what it is for a /usage deep link; a saved view wins over the default while its session is live
    const lastName = hashName(last);
    navWrite(nav.cur, (lastName !== null && state.byName.has(lastName)) || PAGE_HASHES.includes(last) ? last : SalaAddress.fallback(!!chatSessionName()), false);
  }
  const pushedTo = SalaAddress.takeMessage();   // a push's link `chat#m=<id>`: the chat opens at that message (below, as a Search result does)
  if (pushedTo && hashName()) state.focusAt = pendingFocus(hashName(), pushedTo);
  if (location.hash && SalaAddress.read(location)) navWrite(nav.cur, here(), false);   // a link of before (/#s=<name>) leaves the address as the view's own path (address.js leaves a session's to this, which knows its id)
  if (here() !== drawnAt) route();  // the overview or the session (not drawn above, or the reader has moved since); the session's draft goes back into the composer (selectSession)
  window.SalaSignin?.keeps({ save: keptForSignIn, restore: restoreFromSignIn });
  if (nav.reload) { const n = nav.reload; nav.reload = 0; navBack(n); }  // layers the page had before a reload are left: Back then leaves
  if (IN_APP) {   // the parents of the view the page opened on: appArrive
    const owe = () => setTimeout(() => { nav.owed = true; appArrive(); }, 300);
    if (document.readyState === "complete") owe(); else window.addEventListener("load", owe, { once: true });
  }
  refreshSendButton();
  shellRestore();
  // a hidden page asks nothing; it refreshes when it is shown again (below). The stream stands for the sessions, version and marks timers (resting)
  setInterval(() => { if (!document.hidden && !resting()) refreshSessions(); }, 10000);
  setInterval(() => { if (!document.hidden && !resting()) checkVersion(); }, 60000);   // shown again, it checks at once (checkSoon)
  setInterval(() => { if (!document.hidden && !resting() && document.body.classList.contains("new-open")) loadBoard(); }, BOARD_MS);
  setInterval(() => { if (!resting()) pollChatMarks(); }, CHAT_MARKS_MS);   // whether or not the chat session is open
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) return;
    pollChatMarks();
    refreshSessions();  // the sessions, and a reply that landed while the page was hidden, are read now that it is in view
    if (document.body.classList.contains("new-open") && Date.now() - board.lastAt > 5000) loadBoard();
  });
})();

