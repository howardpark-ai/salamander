"use strict";
/* The page's addresses. Each view has a path of its own under the app's root, and the page's code names a view by a short "#..." form:

     view form                  address
     #sessions                  overview
     #schedules, #machines,     schedules, machines,
     #usage, #new, #harness     usage, new, harness
     (#list, list               read as #sessions: the Session list of before is the Agents tab)
     #s=<name>                  s/<name> in Advanced; outside it chat or s/<the session's id> (`named` below)
     #chat                      chat                (the page only: the chat session's chat view, its strip and panel; #s=<that session> is its plain view)
     #lane=<id>                 lane/<id>
     #search?<query>            search?<query>
     #side=<payload>            side?<payload>      (a "#" inside the payload, as in a board item's id, is %23)
     ""                         the root itself: no view

   Every path is relative, so the app may sit under a proxy's path prefix. The server puts <base href> in the page ("./", or "../" for the
   two-segment paths s/<name> and lane/<id>; app.py _page); this script fixes it to the root's full address before the page's address
   changes, so "api/…", "static/…" and the links keep resolving against the root whatever view is shown.

   An address of before, with the view after "#" (/#s=<name>, /#sessions, …: saved and shared links use them), is read as that view, and is
   rewritten to the view's path in place: here at a load, by app.js when it arrives in an open page. The server never sees a fragment.

   On the page (<html data-ui="v3">) a view's path has no prefix (s/<name>, overview, and the root itself); a path with the "v3/" it had before is
   read as the same view.

   A launch with no view opens `fallback(chat)`: on the page the chat view when a chat session is set, else the Overview (an address or a saved view wins).

   Loaded in the head, before signin.js, chatboot.js and app.js read the address. */
(function () {
  const base = document.querySelector("base[href]");
  if (base) base.href = base.href;

  const html = document.documentElement;
  const UI = html && html.dataset ? html.dataset.ui : "";
  const V3 = UI === "v3";
  const PLAIN = new Map([["#sessions", "overview"], ["#schedules", "schedules"], ["#machines", "machines"], ["#usage", "usage"], ["#new", "new"], ["#harness", "harness"]]);
  const root = () => new URL("./", document.baseURI);
  /* Behind a proxy that serves the chat view and a session's view at its own root and everything else under a prefix, the server marks the base
     (data-pages="<prefix>"): "chat" and "s/<ref>" are then root-absolute addresses (/chat, /s/<ref>), the other views stay under the root above. */
  const ROOT_PAGES = !!(base && base.dataset && base.dataset.pages);
  const atOrigin = (p) => p === "chat" || p.startsWith("s/");
  const decode = (t) => { try { return decodeURIComponent(t); } catch { return t; } };
  const hasPayload = (view) => /^#(search|side=)/.test(view);   // a view whose address has a query of its own

  // a view form -> its path under the root; null for what names no view
  function path(view) {
    if (view === "") return "";
    if (PLAIN.has(view)) return PLAIN.get(view);
    if (view === "#list") return "overview";
    if (view === "#chat") return V3 ? "chat" : null;   // the chat view is a view of the page: the session's own address is its plain view
    const own = (t) => t.replace(/#/g, "%23");
    if (view === "#search" || view.startsWith("#search?")) return "search" + own(view.slice("#search".length));
    if (view.startsWith("#side=")) { const q = own(view.slice("#side=".length)); return q ? "side?" + q : "side"; }
    const lane = /^#lane=([^&]+)$/.exec(view);
    if (lane) return "lane/" + encodeURIComponent(decode(lane[1]));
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
    if (rest === "chat") return V3 ? "#chat" : null;
    if (rest === "search") return "#search" + at.search;
    // typed with a bare "#" in the item's id (side?item#38), the rest of the payload is in the fragment
    if (rest === "side") return "#side=" + at.search.slice(1) + at.hash;
    let m = /^s\/(.+)$/.exec(rest);
    if (m) return "#s=" + encodeURIComponent(decode(m[1]));
    m = /^lane\/([^/]+)$/.exec(rest);
    return m ? "#lane=" + encodeURIComponent(decode(m[1])) : null;
  }

  /* The view of an address (location, or a link: pathname, search, hash): its form, "" for the root, null for an address that is not one of
     this page's views (another path, or another query than the page's own on a view that has none). A view written after "#" wins. */
  function read(at) {
    const top = root().pathname;
    const rest = at.pathname.startsWith(top) ? at.pathname.slice(top.length) : ROOT_PAGES && atOrigin(at.pathname.slice(1)) ? at.pathname.slice(1) : null;
    if (rest === null) return null;
    const own = ofPath(rest, at);
    if (own === null) return null;
    const view = at.hash && path(at.hash) !== null ? at.hash : own;
    return !hasPayload(view) && at.search && at.search !== location.search ? null : view === "#list" ? "#sessions" : view;
  }

  const here = () => read(location) || "";

  /* The view a launch with no view in its address (and no saved one to reopen) opens: THE one place the default lives. On the page it is the chat
     view when a chat session is configured (`chat`), else the Overview. */
  const fallback = (chat) => (V3 && chat === true ? "#chat" : "#sessions");

  // the full address of a view; the page's own query (?debug=…) goes along, never another view's
  function url(view) {
    const p = path(view) || "";
    const to = ROOT_PAGES && atOrigin(p) ? new URL("/" + p, root()) : new URL(p, root());
    if (!hasPayload(view) && !hasPayload(here())) to.search = location.search;
    return to.href;
  }

  window.SalaAddress = { path, read, here, url, fallback, named: (fn) => { named = fn; } };

  const written = location.hash && path(location.hash);
  if (written !== "" && written !== null && !/^s\//.test(written) && read(location) !== null) history.replaceState(history.state, "", url(location.hash));   // a session's name waits for app.js: its address is not the name outside Advanced
})();
