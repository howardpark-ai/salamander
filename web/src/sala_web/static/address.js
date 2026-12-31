"use strict";
/* The page's addresses. Each view has a path of its own under the app's root, and the page's code names a view by a short "#..." form:

     view form                  address
     #sessions                  agents
     #machines, #usage,         machines, usage,
     #new, #harness             new, harness
     #jobs                      jobs
     #job=<name>[&on=<machine>] jobs/<name>[/on/<machine>]         (a job's own page: its run history)
     (#overview, overview       read as #usage: the Overview of before is the Usage page)
     (#list, list               read as #sessions: the Session list of before is the Agents page)
     (#schedules, schedules     read as #jobs: the Overview's Schedules tab of before is the Jobs page)
     #s=<name>                  s/<name> in Advanced; outside it chat or s/<the session's id> (`named` below)
     #chat                      chat                (the page only: the chat session's chat view, its strip and panel; #s=<that session> is its plain view)
     #lane=<id>                 lane/<id>
     #search?<query>            search?<query>
     #side=<payload>            side?<payload>      (a "#" inside the payload, as in a board item's id, is %23)
     #board=<payload>           board?<payload>     (the page's v3 only: a page of the board shown in the shell's frame; the payload is the board's own path, query and anchor
                                                     under the board's address, "#" as %23 and "%" as %25; empty: the board's home, the address board)
                                                     With data-pages, a payload that is a page the board frames (BOARD_PAGE) has that page's own path as its address:
                                                     /<board>/items/<n>, not board?/<board>/items/<n>
     ""                         the root itself: no view

   Every path is relative, so the app may sit under a proxy's path prefix. The server puts <base href> in the page ("./", or "../" for the
   two-segment paths s/<name>, lane/<id> and jobs/<name>; app.py _page); this script fixes it to the root's full address before the page's address
   changes, so "api/…", "static/…" and the links keep resolving against the root whatever view is shown.

   With <base data-pages> (the front server serves the pages at the root of its address, web/docs/spec/hosts.md) the addresses above are "/<path>",
   outside the app's root, and search is find (/search is the board's there). "api/…" and "static/…" stay under the app's root, which <base> names.

   A board page's own path is one address for two documents: the whole tab gets this page, a frame gets the board's page. The board server tells them apart by
   the Fetch Metadata request header Sec-Fetch-Dest (W3C Fetch Metadata): "document" from the owner's browser is answered 302 to /board?<path>, which loads this
   page, and navInit (app.js) writes the path back. "iframe", a script's fetch, and a client that sends no such header get the board's page itself, so this
   page is never loaded inside its own frame.

   An address of before, with the view after "#" (/#s=<name>, /#sessions, …: saved and shared links use them), is read as that view, and is
   rewritten to the view's path in place: here at a load, by app.js when it arrives in an open page. The server never sees a fragment.

   On the page (<html data-ui="v3">) a view's path has no prefix (s/<name>, overview, and the root itself); a path with the "v3/" it had before is
   read as the same view.

   A launch with no view opens `fallback(chat)`: on the page the chat view when a chat session is set, else the Usage page (an address or a saved view wins).

   Loaded in the head, before signin.js, chatboot.js and app.js read the address. */
/* A session of another machine is a row with `host`. The page knows a session by one id (its name, agent id, pid), so such a row's ids carry the host
   here (name@host, agent@host, a pid above 2^32) and two machines' ids never mix; a request takes the host back off and says it as ?host=. A row
   without `host` is left as it is. */
const SalaHost = (() => {
  const BIG = 2 ** 32, hosts = [""];
  const KEY = /^(.+)@([^@]+)$/;
  const own = new Set();   // this machine's names that hold an "@": they name no host
  const tags = new Map();  // a host's name -> what the page shows for it, where its row says (`tag`)
  const split = (v) => (own.has(v) ? null : KEY.exec(String(v || "")));
  const bare = (v) => { const m = split(v); return m ? m[1] : v; };
  const hostOf = (v) => { const m = split(v); return m ? m[2] : ""; };
  const enc = encodeURIComponent;
  const dec = (t) => { try { return decodeURIComponent(t); } catch { return t; } };
  function on(url, host) {
    if (!host || typeof url !== "string" || /[?&]host=/.test(url)) return url;
    const [head, ...frag] = url.split("#");
    return head + (head.includes("?") ? "&" : "?") + "host=" + enc(host) + (frag.length ? "#" + frag.join("#") : "");
  }
  function row(s) {
    if (s && !s.host) for (const v of [s.name, ...(s.aliases || [])]) if (String(v).includes("@")) own.add(v);
    if (s && typeof s.host === "string" && s.host) {
      tags.set(s.host, typeof s.tag === "string" && s.tag ? s.tag : s.host);
    }
    if (!s || typeof s.host !== "string" || !s.host || s.qualified) return s;
    const join = (v) => (v ? `${v}@${s.host}` : v);
    s.qualified = true;
    s.name = join(s.name);
    s.agentId = join(s.agentId);
    s.sessionId = join(s.sessionId);
    if (s.aliases) s.aliases = s.aliases.map(join);
    if (s.pid > 0) {
      let k = hosts.indexOf(s.host);
      if (k < 0) k = hosts.push(s.host) - 1;
      s.pid = k * BIG + s.pid;
    }
    s.chat = s.chatHere === true;   // this page's chat session is one of its own machine, or the one the server says lives there (chatHere)
    return s;
  }
  // a request's address: an id that carries a host goes out bare, with the host beside it
  function path(url) {
    if (typeof url !== "string" || !url.startsWith("api/")) return url;
    const at = url.indexOf("?"), seg = (at < 0 ? url : url.slice(0, at)).split("/");
    let query = at < 0 ? "" : url.slice(at), host = "";
    if (seg[1] === "s" && Number(seg[2]) >= BIG) {
      host = hosts[Math.floor(Number(seg[2]) / BIG)];
      seg[2] = String(Number(seg[2]) % BIG);
      query = query.replace(/([?&]name=)([^&]*)/, (all, k, v) => k + enc(bare(dec(v))));   // the dialog's session name
    } else if (["sleeping", "outbox", "resolve"].includes(seg[1]) && seg[2]) {
      const ref = dec(seg[2]);
      host = hostOf(ref);
      if (host) seg[2] = enc(bare(ref));
    }
    return host ? on(seg.join("/") + query, host) : url;
  }
  const tag = (host) => tags.get(host) || host;

  /* A tap on a session of another machine that meets a restart, here or there, is kept and asked again for KEEP_MS; then its answer stands.
     Nothing is carried out twice: a write is asked again only when it certainly never arrived, or when its receiver remembers it across a
     restart. A request marked `poll` comes round by itself and is not held. */
  const KEEP_MS = 20000, GAPS_MS = [500, 1000, 2000, 3000];
  const GATEWAY = new Set([502, 503, 504, 520, 521, 522, 523, 524, 530]);
  // whether a request goes to another machine: it names a host, or it is the chat's and the chat session lives there (the server forwards those)
  const far = (url) => { const to = path(url); return /[?&]host=/.test(to) || (to.startsWith("api/chat") && api.chatFar()); };
  // what the receiver answers a second time as it did the first: a read, a read marker, a rendered report, a reply's open (by the reply), a
  // held message (by its cid), a send (by its sendId, kept on disk there). Not an upload: each one that arrives is stored
  function repeatable(url, init) {
    const method = String(init?.method || "GET").toUpperCase(), route = url.split("?")[0];
    if (method === "GET" || method === "HEAD" || /^api\/(read|chat\/(open|rendered))$/.test(route)) return true;
    let body;
    try { body = JSON.parse(String(init.body)); } catch { return false; }
    return (/^api\/outbox\/[^/]+$/.test(route) && !!body?.cid) || (/^api\/s\/\d+\/send$/.test(route) && !!body?.sendId);
  }
  // what a failed answer says of its request: "" it is the answer, "never" nothing of it was carried out, "maybe"
  async function lost(r) {
    if (!GATEWAY.has(r.status)) return "";
    const why = await r.clone().json().then((d) => d?.why, () => undefined);
    if (why === "unreachable" || why === "version") return "never";
    return !why || why === "unknown" || why === "refused" ? "maybe" : "";
  }
  async function kept(real, url, init) {
    const until = Date.now() + KEEP_MS, say = init?.waiting || api.opening;
    let waiting = false, unsure = null;   // a try that may have arrived: its answer is the one to give up with, not a later "nothing was done"
    try {
      for (let i = 0; ; i++) {
        let r, failed = null;
        try { r = await real.call(window, url, init); } catch (e) { failed = e; }
        const how = failed ? "maybe" : await lost(r);
        const gap = GAPS_MS[Math.min(i, GAPS_MS.length - 1)];
        if (how === "maybe") unsure = unsure || { r, failed };
        if (!how || (how === "maybe" && !repeatable(url, init)) || Date.now() + gap >= until || init?.signal?.aborted) {
          const last = how && unsure ? unsure : { r, failed };
          if (last.failed) throw last.failed;
          return last.r;
        }
        if (!waiting) { waiting = true; say(true); }
        await new Promise((res) => setTimeout(res, gap));
      }
    } finally { if (waiting) say(false); }
  }

  // chatFar and opening are the page's to say (app.js)
  const api = { bare, hostOf, on, row, path, tag, far, KEEP_MS, now: "", here: (url) => on(url, api.now), chatFar: () => false,
    opening: /** @type {(on: boolean) => void} */ (() => {}) };
  if (window.fetch) {
    const real = window.fetch;
    window.fetch = (input, /** @type {(RequestInit & { poll?: boolean }) | undefined} */ init) => {
      const to = typeof input === "string" ? path(input) : input;
      return typeof to === "string" && !init?.poll && far(to) ? kept(real, to, init) : real.call(window, to, init);
    };
  }
  return api;
})();
window.SalaHost = SalaHost;

(function () {
  const base = document.querySelector("base[href]");
  if (base) base.href = base.href;
  const ROOT_PAGES = !!(base && base.dataset) && base.dataset.pages !== undefined;

  const html = document.documentElement;
  const UI = html && html.dataset ? html.dataset.ui : "";
  const V3 = UI === "v3";
  const PLAIN = new Map([["#sessions", "agents"], ["#machines", "machines"], ["#usage", "usage"], ["#new", "new"], ["#harness", "harness"], ["#jobs", "jobs"]]);
  const SHELL_PAGE = ROOT_PAGES && !!(html && html.dataset) && html.dataset.shell !== undefined;   // the terminal page is a view at /shell?arg=
  const root = () => new URL("./", document.baseURI);
  const decode = (t) => { try { return decodeURIComponent(t); } catch { return t; } };
  const hasPayload = (view) => /^#(search|side=|board=|shell=)/.test(view);   // a view whose address has a query of its own

  // a view form -> its page's address: the path under the root, or with data-pages the address at the root (a board page's: its own path); null for what names no view
  function path(view) {
    const board = boardPath(view);
    if (board) return board;
    const p = under(view);
    return !ROOT_PAGES || p === null ? p : "/" + p.replace(/^search(?=\?|$)/, "find");
  }

  // a view form -> its path under the root; null for what names no view
  function under(view) {
    if (view === "") return "";
    if (PLAIN.has(view)) return PLAIN.get(view);
    if (view === "#list") return "agents";
    if (view === "#overview") return "usage";
    if (view === "#schedules") return "jobs";
    if (view === "#chat") return V3 ? "chat" : null;   // the chat view is a view of the page: the session's own address is its plain view
    const own = (t) => t.replace(/#/g, "%23");
    if (view === "#search" || view.startsWith("#search?")) return "search" + own(view.slice("#search".length));
    if (view.startsWith("#side=")) { const q = own(view.slice("#side=".length)); return q ? "side?" + q : "side"; }
    if (view.startsWith("#board=")) { if (!V3) return null; const q = own(view.slice("#board=".length)); return q ? "board?" + q : "board"; }
    if (view.startsWith("#shell=")) return SHELL_PAGE ? "shell?" + view.slice("#shell=".length) : null;
    const lane = /^#lane=([^&]+)$/.exec(view);
    if (lane) return "lane/" + encodeURIComponent(decode(lane[1]));
    const job = /^#job=([^&]+)(?:&on=([^&]+))?$/.exec(view);   // &on=<machine>: the job of that machine (one name can be on both)
    if (job) return "jobs/" + encodeURIComponent(decode(job[1])) + (job[2] ? "/on/" + encodeURIComponent(decode(job[2])) : "");
    const name = view.startsWith("#") && /(?:^|&)s=([^&]+)/.exec(view.slice(1));
    if (!name) return null;
    const ref = decode(name[1]), given = named ? named(ref) : null;
    return typeof given === "string" ? given : "s/" + encodeURIComponent(ref);
  }

  /* Outside Advanced a session's name is never an address (a name is renamed and reused): app.js hands over `named(name) -> path`, "chat" for the chat
     session, "s/<its id>" for another, "" (the root) for one with no id, or null for the name itself, which is what Advanced keeps. With no hook yet (the
     page's first lines) the name is written as it was, and the load below leaves a link of before with a name for app.js to write. */
  let named = null;

  // the view a path names (rest: the path under the root); "" the root, null a path that is no view
  function ofPath(rest, at) {
    if (V3 && (rest === "v3" || rest.startsWith("v3/"))) {   // the prefix the page had before it was served at the root: a link written then reads as the same view
      rest = rest.slice(3).replace(/^\//, "");
    }
    if (rest === "") return "";
    for (const [view, p] of PLAIN) if (rest === p) return view;
    if (rest === "list") return "#sessions";
    if (rest === "overview") return "#usage";
    if (rest === "schedules") return "#jobs";
    if (rest === "chat") return V3 ? "#chat" : null;
    if (rest === "search" || (ROOT_PAGES && rest === "find")) return "#search" + at.search;
    // typed with a bare "#" in the item's id (side?item#38), the rest of the payload is in the fragment
    if (rest === "side") return "#side=" + at.search.slice(1) + at.hash;
    // board?<payload>; a plain query (board?x=1) is the board's home with that query, so it gets the payload's "?". Only name=value does: anything else stays no path of the board
    if (rest === "board") { const q = at.search.slice(1); return V3 ? "#board=" + (/^[\w.%-]+=/.test(q) ? "?" + q : q) + at.hash : null; }
    // without ?arg= the address is the front server's own page, a person's machine: no view of this one
    if (rest === "shell") return SHELL_PAGE && new URLSearchParams(at.search).has("arg") ? "#shell=" + at.search.slice(1) + at.hash : null;
    let m = /^s\/(.+)$/.exec(rest);
    if (m) return "#s=" + encodeURIComponent(decode(m[1]));
    m = /^lane\/([^/]+)$/.exec(rest);
    if (m) return "#lane=" + encodeURIComponent(decode(m[1]));
    m = /^jobs\/([^/]+)(?:\/on\/([^/]+))?$/.exec(rest);
    return m ? "#job=" + encodeURIComponent(decode(m[1])) + (m[2] ? "&on=" + encodeURIComponent(decode(m[2])) : "") : null;
  }

  // with data-pages: the path of one of this page's own addresses at the root, less its "/"; null for any other (the bare root and the board's pages)
  const AT_ROOT = /^(chat|agents|overview|machines|usage|new|harness|side|find|board|jobs|(s|lane|jobs)\/.+)$/;
  const atRoot = (at) => (ROOT_PAGES && (AT_ROOT.test(at.pathname.slice(1)) || (at.pathname === "/shell" && ofPath("shell", at) !== null)) ? at.pathname.slice(1) : null);
  // the path of an address as ofPath reads it: under the app's root, or one of the pages at the root
  const restOf = (at) => { const top = root().pathname; return at.pathname.startsWith(top) ? at.pathname.slice(top.length) : atRoot(at); };

  // a reply's push link has `?notice=<id>`, there only to make it another document (notify.py render): it is no part of the address
  const ownQuery = (search) => search.replace(/^\?notice=[^&]*&?/, "?").replace(/^\?$/, "");

  /* The view of an address (location, or a link: pathname, search, hash): its form, "" for the root, null for an address that is not one of
     this page's views (another path, or another query than the page's own on a view that has none). A view written after "#" wins. */
  function read(at) {
    const rest = restOf(at);
    if (rest === null) return null;
    const own = ofPath(rest, at);
    if (own === null) return null;
    const view = at.hash && path(at.hash) !== null ? at.hash : own;
    return !hasPayload(view) && ownQuery(at.search) && ownQuery(at.search) !== ownQuery(location.search) ? null : view === "#list" ? "#sessions" : view === "#overview" ? "#usage" : view === "#schedules" ? "#jobs" : view;
  }

  const here = () => read(location) || boardHere() || "";

  // data-pages: the address is a board page's own path: its view. Only the location is read so: a link to a board page is BOARD.page's (app.js)
  const boardHere = () => (ROOT_PAGES && BOARD.framed(location) ? BOARD.view(location) : null);
  // data-pages: a board page's own path as the address of its view; null for every other view. Two kinds of browser keep board?<path>, told by the User-Agent: the
  // Android app (salaapp/), which shows no address and whose Back compares the address with the one a tapped notification opened, and WebKit on iOS and iPadOS, which
  // sends no beforeunload (below), so a reload at an own path would lose the entry's record. An iPad asks as a Mac, and is told apart by its touch points
  const ua = (typeof navigator === "object" && navigator && navigator.userAgent) || "";
  const SHELL_FORM = /\bsalaapp\/|\b(iPhone|iPad|iPod)\b/.test(ua) || (/\bMacintosh\b/.test(ua) && navigator.maxTouchPoints > 1);
  function boardPath(view) {
    if (!ROOT_PAGES || SHELL_FORM || !view.startsWith("#board=")) return null;
    const src = BOARD.src(view);
    if (!src) return null;
    const u = new URL(src);
    // the front server redirects a whole page to the shell only for a path of these characters as sent (no percent escape): another keeps board?<path>
    return BOARD.framed(u) && /^[\w./-]+$/.test(u.pathname) ? u.pathname + u.search + u.hash : null;
  }

  /* A reload at a board page's own path is redirected to board?<path>, and a redirected reload loses the entry's record (history.state). So the page leaves under
     the redirect's target already. app.js navInit writes the own path back once it loads; this page does when it did not leave after all (a download, or back
     from the back/forward cache). Not at once: an address written before the redirect answers loses the record too. */
  const leaving = () => {
    if (!boardHere()) return;
    const mine = location.href;
    history.replaceState(history.state, "", "/board?" + (location.pathname + location.search).replace(/%/g, "%25") + location.hash);
    const held = location.href, back = () => { if (location.href === held) history.replaceState(history.state, "", mine); };
    setTimeout(back, 30000);
    window.addEventListener("pageshow", back, { once: true });
  };
  // listened to only while the address is a board page's own path, so no other view has a beforeunload (docs/spec/back.md); app.js calls this after the address changes
  const watch = () => window[boardHere() ? "addEventListener" : "removeEventListener"]("beforeunload", leaving);

  /* The view a launch with no view in its address (and no saved one to reopen) opens: THE one place the default lives. On the page it is the chat
     view when a chat session is configured (`chat`), else the Usage page. */
  const fallback = (chat) => (V3 && chat === true ? "#chat" : "#usage");

  /* The saved view `last` (salaweb.lastView3) as a launch with none of its own reopens it, "" for none (it opens
     fallback()); app.js and chatboot.js ask here. With a chat session `chat` ("name" or "name@host"): the Android app
     reopens nothing, so an app start is the chat (coming back to the app loads nothing: the page stays); and a saved
     plain view of the chat session, under its name with or without the machine, is the chat view. */
  const reopened = (last, chat) => {
    if (!V3 || !chat) return last;
    if (/\bsalaapp\//.test(ua)) return "";
    const m = /^#s=([^&]*)/.exec(last), name = m ? decode(m[1]) : "";
    return name === chat || name === SalaHost.bare(chat) || SalaHost.bare(name) === chat ? "#chat" : last;
  };

  // with data-pages: the view of one of this page's own addresses (never the bare root), whatever its query; null otherwise. A document at one
  // inside the board's frame is this app inside itself (app.js boardSync)
  function own(at) {
    if (!ROOT_PAGES || at.origin !== location.origin) return null;
    const rest = restOf(at);
    return rest ? ofPath(rest, at) : null;
  }

  // the full address of a view; the page's own query (?debug=…) goes along, never another view's
  function url(view) {
    const to = new URL(path(view) || "", root());
    if (!hasPayload(view) && !hasPayload(here())) to.search = location.search;
    return to.href;
  }

  /* The board in the shell's frame (app.js showBoardPage). It is mounted only when the board's address has this page's own origin (the board refuses a frame of another
     origin): base() is that address (a URL, no trailing "/"), null otherwise, and the board's links then stay plain links. v3-rail.js keeps the address it settled on in
     #v3-board's data-at (the link itself becomes the shell's address). view(at) names the board page `at` (a link or a location) as a view form, null for another page;
     src(view) is the address the frame loads; at(path) is a path under the board as a full address (null off this origin); link(href) is a board address as the shell's own address when the frame is on, else the address it was. */
  // the board's pages that are drawn in the frame: the same set the board itself sends there when one is opened as a whole page, under a board's name or not; "/<board>/" is that board's home. The page folders are the board's configured ones
  const ITEM_ID = "(?:[a-z]\\d+|[1-9]\\d*|board-tmp-[a-z0-9-]*[a-z0-9]-[1-9]\\d*)";
  const BOARD_PAGE = new RegExp("^(?:(?:/[A-Za-z][\\w-]*)?/(?:(?:items/" + ITEM_ID + "(?:/brief|/answer-frame)?|canvas/\\d+(?:/versions/[\\w.-]+)?(?:/raw)?|closed|projects|canvas|search|open|runners|audits|index\\.html)/?|(?:projects|infra)/.+)|/[A-Za-z][\\w-]*/)$");
  const HELD = /(\/items\/[^/]+(?=\/answer-frame)|\/canvas\/\d+(?:\/versions\/[\w.-]+)?(?=\/raw))\/(?:answer-frame|raw)\/?$/;   // a page another page draws in a frame: the page that holds it
  const BOARD = {
    base() {
      const a = V3 ? document.getElementById("v3-board") : null, h = a && (a.dataset.at || a.getAttribute("href"));
      if (!h) return null;
      try {
        const u = new URL(h, location.href);
        if (u.origin !== location.origin) return null;
        u.search = ""; u.hash = ""; u.pathname = u.pathname.replace(/\/+$/, "");
        return u;
      } catch { return null; }
    },
    framed(at) {   // is `at` (a URL or a location) a board page the board draws in the frame (BOARD_PAGE) and none of this page's own addresses
      const b = BOARD.base();
      const top = b && b.pathname.replace(/\/+$/, "");
      return !!b && at.origin === b.origin && at.pathname.startsWith(top + "/") && BOARD_PAGE.test(at.pathname.slice(top.length)) && own(at) === null;
    },
    view(at) {
      const b = BOARD.base();
      const top = b && b.pathname.replace(/\/+$/, "");   // a board at the origin's root has the pathname "/" (a URL's pathname is never empty): no prefix
      if (!b || !at || at.origin !== b.origin || !(at.pathname === top || at.pathname.startsWith(top + "/"))) return null;
      if (own(at) !== null) return null;   // one of this page's own addresses, not the board's
      let rest = at.pathname.slice(top.length) + at.search + at.hash;
      if (ROOT_PAGES) rest = rest.replace(/^\/\?view=board(?=#|$)/, "/");   // the home's address in the frame (src below)
      return "#board=" + (rest === "/" ? "" : rest).replace(/%/g, "%25").replace(/#/g, "%23");   // the board's home is the bare view, whether the board is at the root or in a folder
    },
    src(view) {   // "" for a payload that is no path of the board: it must be empty or start with "/", "?" or "#" (never "@host", "https:", "javascript:", "//host" or "/\\host") and stay on the board's origin
      const b = BOARD.base();
      const p = view.slice("#board=".length).replace(/%(23|25)/g, (m, x) => (x === "23" ? "#" : "%"));
      if (!b || (p && !/^[/?#]/.test(p)) || /^[/\\]{2}/.test(p) || p.startsWith("/\\")) return "";
      try {
        const u = new URL(b.pathname.replace(/\/+$/, "") + p || "/", b.origin + "/");
        if (ROOT_PAGES && u.pathname === "/" && !u.search) u.search = "view=board";   // the bare root of the address opens the chat: the board's home is asked for with a query
        return u.origin === b.origin ? u.href : "";
      } catch { return ""; }
    },
    at(path) {   // a path under the board's address as a full address on the page's own origin (a path or a query of the board, "/..."); null when the board is not on this origin
      const b = BOARD.base();
      return b && /^\/(?![/\\])/.test(path || "") ? new URL(b.pathname.replace(/\/+$/, "") + path, b.origin + "/").href : null;
    },
    page(at) {   // the view form of a link to a board's page (BOARD_PAGE; the board's home under its own name), `?item=<board>/<id>` and `?board=&canvas=` written as that page's one path; null for any other link
      const b = BOARD.base();
      if (!b || !at || at.origin !== b.origin) return null;
      const top = b.pathname.replace(/\/+$/, "");
      if (!at.pathname.startsWith(top + "/")) return null;
      const app = root().pathname;
      if (app.length > top.length + 1 && at.pathname.startsWith(app)) return null;   // the app sits below the board's address: its root ("./") and what is under it are its own
      const rest = at.pathname.slice(top.length);
      let to = at;
      if (rest === "/") {
        const item = new RegExp("^([A-Za-z][\\w-]*)/(" + ITEM_ID + "|\\d+)$").exec(at.searchParams.get("item") || "");
        const name = at.searchParams.get("board") || "", canvas = at.searchParams.get("canvas") || "", v = at.searchParams.get("v");
        if (item) to = new URL("/" + item[1] + "/items/" + item[2] + at.hash, b.origin);
        else if (/^[A-Za-z][\w-]*$/.test(name) && /^\d+$/.test(canvas)) to = new URL("/" + name + "/canvas/" + canvas + (v ? "/versions/" + encodeURIComponent(v) : "") + at.hash, b.origin);
        else if (!top && !canvas) return null;   // the bare root is this page's own; under its name the board's home
      } else if (!BOARD_PAGE.test(rest)) return null;
      else if (HELD.test(rest)) to = new URL(at.pathname.replace(HELD, "$1"), b.origin);
      return BOARD.view(to);
    },
    link(href) {
      if (!href) return href;
      try { const v = BOARD.view(new URL(href, location.href)); return v ? url(v) : href; } catch { return href; }
    },
    runners: (view) => /^#board=(?:\/[A-Za-z][\w-]*)?\/runners\/?(?:\?|%23|$)/.test(view),   // the runners page, which has its own sidebar entry and name
  };

  /* A push's link is `<view>#m=<id>`: the id of a message of that view's thread (its data-uuid). It names no view (path() has none), so the view is the path's
     and the fragment is left over; takeMessage() hands it over once (app.js lights the message), and the address is rewritten to the view's own path. */
  const messageOf = (hash) => { const m = /^#m=([^&]+)$/.exec(hash || ""); return m ? decode(m[1]) : null; };
  let pushed = messageOf(location.hash);

  window.SalaAddress = { path, read, here, own, url, watch, fallback, reopened, board: BOARD,
    named: (fn) => { named = fn; }, messageOf, takeMessage: () => { const id = pushed; pushed = null; return id; } };

  // data-pages at an address from before the move (under the app's root): the page's own address takes its place. A front server that passes both on
  // alike leaves nothing for the server to tell them apart by
  const top = root().pathname;
  if (ROOT_PAGES && location.pathname.startsWith(top)) {
    const rest = location.pathname.slice(top.length).replace(/^search$/, "find");
    if (AT_ROOT.test(rest)) history.replaceState(history.state, "", "/" + rest + location.search + location.hash);
  }

  const written = location.hash && under(location.hash);
  if (written !== "" && written !== null && !/^s\//.test(written) && read(location) !== null) history.replaceState(history.state, "", url(location.hash));   // a session's name waits for app.js: its address is not the name outside Advanced
})();
