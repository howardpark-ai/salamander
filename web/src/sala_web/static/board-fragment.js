"use strict";
/* The board's pages inside the shell, as the board's content-only FRAGMENT (the request carries `X-Sala-Shell: 1`), in #board-fragment, a part of the Board page
   (app.js showBoardPage; board.css). The board says which pages have a fragment form (<board>/fragment-routes.json: `pages`, and `boxes`, which are framed whole and
   matched first); every other board page stays in the frame (#board-frame), and a fragment that cannot be had (an old board, a failed answer) falls back to the frame,
   so the page is never empty. A list that cannot be read leaves the home and an item page as fragments.

   A fragment leaves out the board's side panel, so above every page but the home, an item's and its brief the shell draws the panel's ways on: Projects,
   and, when <board>/audit/status answers (its admin's alone), Audits (that page has the panel's other cards) and, while the audit is on, Audit now
   (POST <board>/audit/now). The Audits page gets Projects alone: it has its own Audit now buttons.

   Where the reader was on a page is kept for its history entry (show's `entry`), so a Back or a Forward to it returns there; a new navigation starts at the top.

   The board's side of it (its fragment boot, v2): after each swap the shell calls window.SSI_init(host); the wrapper carries data-url, the path and query the
   fragment was fetched from, after any redirect (set here before the init, since the shell's own address is another); a page script that would go somewhere calls SSI_nav(href, replace),
   which fires a cancelable `ssi:navigate` on the document: it is taken here (preventDefault) and goes through the shell's own address. A link clicked in the fragment
   that names a board page is the same. A board address is built only by SalaAddress.board (address.js: src(), view()), so one that leaves the board's origin is refused.

   A bare 401 is the shell's own sign-in (signin.js), never the board's: the host shows the shell's notice (#board-signin) and asks SalaSignin to check.

   init({ go(view, replace), frame(view), drawn() }) is called once by app.js (drawn: a fragment is on the page, so its title() can name the tab); show(view, again, entry) answers true when it takes the view (it starts to draw it; on the first one, once the route list is read,
   so it may still hand it to the frame through `frame`), false for any other board page (the frame's); hide() empties the host (the init runs once on the empty host, so the board's timers and listeners end).

   The board's item panel (#brief) is the shell's to close with Back (app.js POPUPS): panel() is it while open, loading() says a page is being fetched, namesItem() says
   the shown view's address names the item, and closeItem() takes the item out of that view (the panel was closed: the page under it stays drawn) and answers the view. */
(function () {
  const A = window.SalaAddress;
  if (!A || !A.board) return;
  const $ = (id) => document.getElementById(id);
  let quiet = false;
  let hooks = null, loaded = "", drawnAt = "", shownView = "", token = 0, ctl = null, on = false, pending = false;   // loaded: the address asked for; drawnAt: the one answered (a redirect's end)

  const host = () => $("board-fragment");
  // the fetch address of a view as a URL, null when it names no board page
  const srcOf = (view) => { const s = A.board.src(view); try { return s ? new URL(s) : null; } catch { return null; } };
  // a first path part that can be a board's name: not one of the board's own pages
  const OWN_NAME = /^\/(?!(?:items|canvas|closed|projects|search|open|runners|audits|boards|landed)(?:\/|$))[A-Za-z][\w-]*(?=\/|$)/;
  // a view's path below the board's address, as it is and, for a board at the origin's root, without a board's name in front ("/<board>" is that board's own address); null off the board
  function below(u) {
    const b = A.board.base();
    if (!u || !b) return null;
    const top = b.pathname.replace(/\/+$/, "");
    if (u.pathname !== top && !u.pathname.startsWith(top + "/")) return null;
    const rest = u.pathname.slice(top.length);
    return top ? [rest] : [rest, rest.replace(OWN_NAME, "")];
  }
  // a listed route ("/items/{id}/brief") as a test of such a path: each {name} is one part of it
  const pattern = (route) => new RegExp("^" + route.replace(/\/+$/, "").split(/\{\w+\}/).map((s) => s.replace(/[.*+?^()|[\]\\]/g, "\\$&")).join("[^/]+") + "/?$");
  const HOME_AND_ITEM = { pages: ["/", "/items/{id}"].map(pattern), boxes: [] };
  const NO_WAYS = [...HOME_AND_ITEM.pages, pattern("/items/{id}/brief")];   // the pages drawn with no ways() bar
  const matches = (patterns, paths) => patterns.some((p) => paths.some((x) => p.test(x)));
  const drawable = (list, paths) => !matches(list.boxes, paths) && matches(list.pages, paths);   // a box first: it is framed whatever the pages say
  const lists = new Map();   // the list's address -> { now: the list once read, done: its promise }; one read for each board address
  async function readRoutes(url) {
    const r = await fetch(url, { headers: { "X-Sala-Shell": "1" }, credentials: "same-origin", signal: AbortSignal.timeout(10000) });
    if (r.status === 404) return HOME_AND_ITEM;   // a board from before the list
    const { pages, boxes } = await r.json();
    if (!r.ok) throw new Error("no route list");
    const folders = new Set([...pages, ...(boxes || [])].map((p) => p.route.split("/")[1]));   // first parts that are the board's own, never a board's name
    return { pages: pages.map((p) => pattern(p.route)), boxes: (boxes || []).map((p) => pattern(p.route)), folders };
  }
  function routes() {
    const b = A.board.base(), url = b.origin + b.pathname.replace(/\/+$/, "") + "/fragment-routes.json";
    let list = lists.get(url);
    if (!list) {
      list = { now: null };
      // a read that failed (signed out, the board away) is not kept: the next page asks again
      list.done = readRoutes(url).then((l) => (list.now = l), () => { lists.delete(url); return HOME_AND_ITEM; });
      lists.set(url, list);
    }
    return list;
  }
  const keyOf = (u) => u.pathname + u.search;
  const places = new Map();   // history entry -> { view, top }: where the reader was on that entry's page
  let entry = null;
  const placeOf = (view) => { const p = places.get(entry); return p && p.view === view ? p.top : null; };
  host() && host().addEventListener("scroll", () => { if (on && !pending && entry !== null) places.set(entry, { view: shownView, top: host().scrollTop }); });

  // the one board an address at the origin's root names, as "/<name>/..." or "?board=<name>"; "" for none or several. It is read from the address the view asked for:
  // the board's redirect of it (to /audits, /runners, /closed?board=...) takes the name out of the path, and an account page's takes it out altogether
  function boardNamed(u, folders) {
    const name = (OWN_NAME.exec(u.pathname) || [""])[0].slice(1);
    if (name && !(folders && folders.has(name))) return name;
    const asked = u.searchParams.getAll("board").join(",").split(",").filter(Boolean);
    return asked.length === 1 ? asked[0] : "";
  }
  // a board answers /projects?board=<name> for its own board alone (another name is 404), and the page cannot tell which that is: so the link names a board only once the
  // named address has answered. Until then, and otherwise, it stays the bare /projects, which the board sends to its home
  const namedProjects = new Set();   // the named addresses that have answered
  function nameProjects(link, board) {
    const url = "/projects?board=" + encodeURIComponent(board);
    const use = () => link.setAttribute("href", url);
    if (namedProjects.has(url)) return use();
    fetch(url, { method: "HEAD", headers: { "X-Sala-Shell": "1" }, credentials: "same-origin", cache: "no-store" })
      .then((r) => { if (r.ok && !r.redirected) { namedProjects.add(url); use(); } })
      .catch(() => { /* the bare link stays */ });
  }
  // the side panel's ways on, above a page that had the panel in the frame; folders: the first parts the board's list names
  function ways(u, folders) {
    const b = A.board.base(), top = b.pathname.replace(/\/+$/, "");
    const name = top ? "" : (OWN_NAME.exec(u.pathname) || [""])[0];
    const root = top + (folders && folders.has(name.slice(1)) ? "" : name);   // a board at the origin's root keeps its "/<name>"
    const board = top ? "" : boardNamed(srcOf(shownView), folders);
    const say = (tag, key, props) => {
      const n = Object.assign(document.createElement(tag), props, { textContent: SalaI18n.t(key) });
      n.setAttribute("data-i18n", key);
      return n;
    };
    const bar = document.createElement("div");
    bar.className = "board-ways";
    bar.setAttribute("role", "navigation");
    const projects = say("a", "app.tab.projects", { href: board ? "/projects" : root + "/projects" });
    if (board) nameProjects(projects, board);
    bar.append(projects);
    if (matches([pattern("/audits")], below(u))) return bar;
    fetch(root + "/audit/status", { credentials: "same-origin", cache: "no-store", headers: { Accept: "application/json" } })
      .then((r) => (r.ok && !r.redirected ? r.json() : null))
      .then((d) => {
        if (!d) return;   // refused: the reader is no admin, and the board would refuse the Audits page too
        bar.append(say("a", "app.tab.audits", { href: root + "/audits" }));   // with the audit off too: that page has the panel's other cards
        if (!d.enabled) return;
        const now = say("button", "v3.board.auditNow", { type: "button", disabled: !!d.running }), said = document.createElement("span");
        said.setAttribute("role", "status");
        now.addEventListener("click", async () => {
          now.disabled = true;
          said.textContent = "";
          said.removeAttribute("data-i18n");
          let ok = false, status = 0;
          try {
            const r = await fetch(root + "/audit/now", { method: "POST", credentials: "same-origin", cache: "no-store" });
            // the board answers in plain text; anything else (a proxy's error page) is never shown
            const plain = !r.redirected && r.status !== 401 && (r.headers.get("content-type") || "").startsWith("text/plain");
            const text = plain ? (await r.text()).trim().slice(0, 300) : "";
            ok = r.status === 202;
            status = r.status;
            if (text) said.textContent = text;
          } catch { /* said below */ }
          if (!ok) now.disabled = false;
          if (said.textContent) return;
          const key = ok ? "v3.board.auditCued" : "v3.board.auditFailed";
          said.textContent = SalaI18n.t(key);
          if (!ok && status >= 400) said.textContent += ` (${status})`;
          else said.setAttribute("data-i18n", key);
        });
        bar.append(now, said);
      })
      .catch(() => { /* no audit to offer */ });
    return bar;
  }

  function visible(v) {
    on = v;
    document.body.classList.toggle("board-fragment", v);
    if (!v) $("board-signin").hidden = true;
  }
  function scrollToHash(hash) {
    const h = host();
    if (!h) return;
    let id = "";
    try { id = hash ? decodeURIComponent(hash.slice(1)) : ""; } catch { return; }   // a malformed anchor names nothing: no scroll, and the page stays
    const t = id ? h.querySelector("#" + CSS.escape(id)) : null;
    if (t) t.scrollIntoView(); else if (!id) h.scrollTop = 0;
  }
  // the board's home script names the row titles it opens itself in window.ssBrief (app.js asks it): it goes with the page, and a page that has one defines it again
  function empty() {
    const h = host();
    if (!h) return;
    h.replaceChildren();
    delete window.ssBrief;
    if (typeof window.SSI_init === "function") { try { window.SSI_init(h); } catch { /* the board's own cleanup failed: the host is empty anyway */ } }
  }
  /* The board's page CSS is written for a page of its own (`html`, `body`, `:root`, bare tags): inserted as it is, it would restyle the shell. Each <style> of the fragment
     is rebuilt rule by rule, from the browser's own parse of it, so that it reaches only the wrapper's content:
       - a selector that starts at the page (`:root`, `html`, `body`, with any attribute or pseudo on it, e.g. `:root[data-theme=dark]`) names the wrapper instead, so the
         board's variables, font, colors and background are still defined for its content; what is put on the page element (the shell's `data-theme`) stays a condition
         on the page: `html[data-theme=dark] [data-ss-fragment]`;
       - every other selector is made a descendant of the wrapper;
       - @media, @supports, @layer and @container blocks are rebuilt inside; @font-face, @keyframes and the other at-rules stay as they are (global by name). */
  const WRAP = "[data-ss-fragment]";
  // the end of the selector part that starts at i: the first character matching `stop` outside any bracket, parenthesis or string
  function partEnd(s, i, stop) {
    let depth = 0, q = "";
    for (; i < s.length; i++) {
      const c = s[i];
      if (q) { if (c === "\\") i++; else if (c === q) q = ""; continue; }
      if (c === '"' || c === "'") q = c;
      else if (c === "[" || c === "(") depth++;
      else if (c === "]" || c === ")") depth--;
      else if (depth === 0 && stop.test(c)) break;
    }
    return i;
  }
  function splitList(s) {   // a selector list at its top-level commas
    const out = [];
    for (let at = 0; at <= s.length; ) {
      const end = partEnd(s, at, /,/);
      out.push(s.slice(at, end).trim());
      at = end + 1;
    }
    return out.filter(Boolean);
  }
  function scopeSelector(sel) {
    const mods = { html: "", body: "" };
    let rest = sel, took = false;
    for (;;) {   // the leading `html`, `:root`, `body` compounds (`html body main` and `:root > body` too)
      const m = /^(:root|html|body)(?![\w-])/i.exec(rest);
      if (!m) break;
      const end = partEnd(rest, 0, /[\s>+~,]/);
      const mod = rest.slice(m[0].length, end);
      if (m[1].toLowerCase() === "body") mods.body += mod; else mods.html += mod;
      took = true;
      rest = rest.slice(end);
      const c = /^\s*[>\s]\s*/.exec(rest);
      if (!c || !/^(:root|html|body)(?![\w-])/i.test(rest.slice(c[0].length))) break;
      rest = rest.slice(c[0].length);
    }
    if (!took) return WRAP + " " + sel;
    const head = (mods.html ? "html" + mods.html + " " : "") + (mods.body ? "body" + mods.body + " " : "");
    return head + WRAP + rest;
  }
  function scopeRules(rules) {
    let out = "";
    for (const r of rules) {
      if (r instanceof CSSStyleRule) {
        const sel = splitList(r.selectorText).map(scopeSelector).join(", ");
        const t = r.cssText;
        out += sel + (t.startsWith(r.selectorText) ? t.slice(r.selectorText.length) : " {" + r.style.cssText + "}") + "\n";
      } else if (r instanceof CSSGroupingRule) {
        const t = r.cssText;
        out += t.slice(0, t.indexOf("{")) + "{" + scopeRules(r.cssRules) + "}\n";
      } else out += r.cssText + "\n";
    }
    return out;
  }
  function scopeStyles(frag) {
    for (const el of Array.from(frag.querySelectorAll("style"))) {
      try {
        const sheet = new CSSStyleSheet();
        sheet.replaceSync(el.textContent);
        el.textContent = scopeRules(sheet.cssRules);
      } catch { el.remove(); }   // a sheet that cannot be read is dropped: an unstyled board page, never a restyled shell
    }
    return frag;
  }
  function swap(text, u, folders) {   // u: the address that answered
    const h = host();
    h.replaceChildren();
    delete window.ssBrief;
    const range = document.createRange();
    range.selectNodeContents(h);
    h.appendChild(scopeStyles(range.createContextualFragment(text)));   // a script element made by the parser's fragment runs when it is inserted: the board's boot
    const w = h.querySelector("[data-ss-fragment]");
    drawnAt = keyOf(u);
    w.setAttribute("data-url", drawnAt);
    // The board's page listens for popstate to follow its own address, which here is the shell's: it would close its panel on any step of the shell's history (a popup's
    // entry left, over an open item). Added before the board's first init, so after the shell's own listeners and ahead of every one of the board's.
    if (!quiet) { quiet = true; window.addEventListener("popstate", (e) => { if (on) e.stopImmediatePropagation(); }); }
    window.SSI_init(h);
    // a board under a path prefix redirects an item to its name's address, so this one is read without the name whatever the board's address
    if (!matches(NO_WAYS, [below(u)[0].replace(OWN_NAME, "")])) h.prepend(ways(u, folders));   // below(u)[0] has its name: stripped once, never twice
    $("board-signin").hidden = true;
    h.scrollTop = 0;
  }
  function signedOut() {
    empty();
    loaded = drawnAt = "";
    $("board-signin").hidden = false;
    if (window.SalaSignin) SalaSignin.check();
  }
  function fallback(view) {
    visible(false);
    empty();
    loaded = drawnAt = "";
    hooks.frame(view);
  }

  // the address that answered; null when a redirect took it off the board's address: such a page is the frame's, with its own panel and links
  function answered(r, u) {
    const at = r.redirected ? new URL(r.url) : u;
    return below(at) ? at : null;
  }

  async function draw(view, u, paths, list, hash, top) {
    const my = ++token;
    pending = true;
    if (ctl) ctl.abort();
    ctl = new AbortController();
    try {
      const known = list.now || await list.done;
      if (my !== token) return;
      if (!drawable(known, paths)) { fallback(view); return; }
      const r = await fetch(u.href, { headers: { "X-Sala-Shell": "1" }, credentials: "same-origin", cache: "no-store", signal: ctl.signal });
      if (my !== token) return;
      if (r.status === 401) { signedOut(); return; }
      const text = r.ok ? await r.text() : "";
      if (my !== token) return;
      const from = answered(r, u);
      if (!r.ok || !from || !/^\s*<div[^>]*data-ss-fragment/.test(text)) { fallback(view); return; }
      const here = host().scrollTop;
      swap(text, from, known.folders);
      loaded = keyOf(u);
      if (top === "here") host().scrollTop = here; else if (top === null) scrollToHash(hash); else host().scrollTop = top;
    } catch (e) {
      if (my === token && !(e && e.name === "AbortError")) fallback(view);
    } finally {
      if (my === token) { pending = false; hooks.drawn(); }
    }
  }

  function show(view, again, at, stay) {
    const u = srcOf(view), paths = below(u);
    const list = paths && routes();
    if (!list || (list.now && !drawable(list.now, paths))) { hide(); return false; }
    const hash = u.hash;
    u.hash = "";
    const frame = $("board-frame");
    if (frame && frame.getAttribute("src")) frame.contentWindow.location.replace("about:blank");   // no entry of its own in the tab's history (app.js boardFrame)
    visible(true);
    shownView = view;
    if (at !== undefined) entry = at;
    // stay: the board's own reload in place; asked while the next page is still on its way, what is scrolled is the old page, so the new one opens where its move would
    const top = again && !(stay && pending) ? (stay ? "here" : null) : placeOf(view);
    if (!again && !pending && loaded === keyOf(u)) {   // the same page, another anchor
      if (top === null) scrollToHash(hash); else host().scrollTop = top;
      return true;
    }
    draw(view, u, paths, list, hash, top);
    return true;
  }
  // the shown page, fetched again in place (a pull to refresh): "done"; "kept" when `keep()` says the page holds what a redraw would lose, asked again once the answer
  // is here; "failed" when it could not be read. Unlike a first draw, a failure leaves the page on screen as it is.
  async function reload(keep) {
    const u = on ? srcOf(shownView) : null;
    if (!u) return "failed";
    u.hash = "";
    if (loaded !== keyOf(u)) return "done";   // still on its first draw: that fetch is the refresh, and it is not cut short
    if (keep()) return "kept";
    const my = ++token;
    pending = false;   // a draw of this page still in flight is cut short here, and its own end no longer clears it
    if (ctl) ctl.abort();
    ctl = new AbortController();
    const timer = setTimeout(() => ctl && my === token && ctl.abort(), 15000);
    try {
      const r = await fetch(u.href, { headers: { "X-Sala-Shell": "1" }, credentials: "same-origin", cache: "no-store", signal: ctl.signal });
      if (r.status === 401 && my === token) { signedOut(); return "done"; }
      const text = r.ok ? await r.text() : "";
      if (my !== token) return "done";   // the reader has moved: that move draws its own page
      const from = answered(r, u);
      if (from && !/^\s*<div[^>]*data-ss-fragment/.test(text)) return "failed";
      if (keep()) return "kept";
      if (!from) { fallback(shownView); return "done"; }
      swap(text, from, routes().now?.folders);
      loaded = keyOf(u);
      hooks.drawn();
      return "done";
    } catch {
      return my !== token ? "done" : "failed";   // cut short by a move elsewhere: nothing to say there
    } finally {
      clearTimeout(timer);
    }
  }
  function hide() {   // true when the fragment was shown
    const was = on;
    token++;
    pending = false;
    if (ctl) ctl.abort();
    ctl = null;
    loaded = drawnAt = "";
    shownView = "";
    if (host() && (on || host().firstChild)) empty();
    visible(false);
    return was;
  }

  // the board asks to go somewhere: a board page is the shell's own view; an empty address asks for this page again, in place
  document.addEventListener("ssi:navigate", (e) => {
    if (!on || !hooks) return;
    const d = e.detail || {};
    if (!d.href) { e.preventDefault(); show(shownView, true, undefined, true); return; }
    const view = viewOf(d.href);
    if (!view) return;
    e.preventDefault();
    hooks.go(view, !!d.replace);
  });
  // a board address (as the board wrote it, against the page it was drawn for) as the shell's view form
  function viewOf(href) {
    try { return A.board.view(new URL(href, new URL(drawnAt || "/", location.origin))); } catch { return null; }
  }
  document.addEventListener("click", (e) => {
    if (!on || !hooks || e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    const h = host(), a = e.target.closest && e.target.closest("a[href]");
    if (!h || !a || !h.contains(a) || (a.target && a.target !== "_self") || a.hasAttribute("download")) return;
    const href = a.getAttribute("href");
    if (href.startsWith("#")) { e.preventDefault(); scrollToHash(href); return; }
    const view = viewOf(href);
    if (!view) return;
    e.preventDefault();
    hooks.go(view, false);
  });
  // A board page's GET form (the search filters) would load the shell's own document: it is the shell's move instead. On `window`, so the board's handlers on the form
  // and on the document have had their say; a POST form and one aimed at another window stay the browser's.
  window.addEventListener("submit", (e) => {
    const h = host(), f = e.target, b = e.submitter;
    if (!on || !hooks || e.defaultPrevented || !h || !h.contains(f)) return;
    const attr = (name) => (b && b.getAttribute("form" + name)) ?? f.getAttribute(name);
    const target = attr("target");
    if (/^(post|dialog)$/i.test(attr("method")) || (target && target !== "_self")) return;
    let u;
    try { u = new URL(attr("action") || "", new URL(drawnAt || "/", location.origin)); } catch { return; }
    u.search = new URLSearchParams(new FormData(f, b)).toString();
    const view = viewOf(u.href);
    if (!view) return;
    e.preventDefault();
    if (view === shownView) show(view, true); else hooks.go(view, false);   // the same address again is fetched again, as a sent form is
  });
  $("board-signin-go") && $("board-signin-go").addEventListener("click", () => {
    if (window.SalaSignin) SalaSignin.check();
    location.reload();   // the sign-in in front of the shell takes it from here
  });

  // the shown page's own title ("" while a page is on its way)
  const title = () => (on && !pending && host() && host().querySelector("[data-ss-fragment]")?.getAttribute("data-title")) || "";
  const panel = () => (on && !pending && host() ? host().querySelector("#brief:not([hidden])") : null);
  const namesItem = () => { const u = srcOf(shownView); return !!u && u.searchParams.has("item"); };
  function closeItem() {
    const u = srcOf(shownView);
    u.searchParams.delete("item");
    const view = A.board.view(u), at = srcOf(view);
    token++;   // a refresh in flight (reload) was asked for the page with the item in it: its answer must not draw the closed panel again
    if (ctl) ctl.abort();
    loaded = keyOf(at);
    shownView = view;
    const drawn = new URL(drawnAt || loaded, location.origin);
    drawn.searchParams.delete("item");
    drawnAt = keyOf(drawn);
    const w = host().querySelector("[data-ss-fragment]");
    if (w) w.setAttribute("data-url", drawnAt);
    return view;
  }

  window.SalaBoardFragment = { init(h) { hooks = h; }, show, hide, reload, loading: () => on && pending, title, panel, namesItem, closeItem };
})();
