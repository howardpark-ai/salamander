"use strict";
/* The page's addresses. Each view has a path of its own under the app's root, and the page's code names a view by a short "#..." form:

     view form                  address
     #sessions                  overview
     #schedules, #machines,     schedules, machines,
     #usage, #new, #harness,    usage, new, harness,
     #list                      list                (the /v3 page: the Session list)
     #s=<name>                  s/<name>
     #chat                      chat                (the /v3 page only: the chat session's chat view, its strip and panel; #s=<that session> is its plain view)
     #lane=<id>                 lane/<id>
     #search?<query>            search?<query>
     #side=<payload>            side?<payload>      (a "#" inside the payload, as in a board item's id, is %23)
     ""                         the root itself: no view

   Every path is relative, so the app may sit under a proxy's path prefix. The server puts <base href> in the page ("./", or "../" for the
   two-segment paths s/<name> and lane/<id>; app.py _page); this script fixes it to the root's full address before the page's address
   changes, so "api/…", "static/…" and the links keep resolving against the root whatever view is shown.

   An address of before, with the view after "#" (/#s=<name>, /#sessions, …: saved and shared links use them), is read as that view, and is
   rewritten to the view's path in place: here at a load, by app.js when it arrives in an open page. The server never sees a fragment.

   On the /v3 page (<html data-ui="v3">) every view's path has "v3/" in front (v3/s/<name>, v3/overview, and "v3" for the root), and on the old
   page (<html data-ui="old">) "old/" (old/s/<name>, old/overview, and "old/" for the root), and a path without it is no view of that page: both
   are this page served at another address, so a view's form is the same on both.

   A launch with no view opens `fallback(chat)`: on /v3 the chat view when a chat session is set, else the Overview (an address or a saved view wins).

   Loaded in the head, before signin.js, chatboot.js and app.js read the address. */
(function () {
  const base = document.querySelector("base[href]");
  if (base) base.href = base.href;

  const html = document.documentElement;
  const UI = html && html.dataset ? html.dataset.ui : "";
  const V3 = UI === "v3";
  const PRE = UI === "old" ? "old" : "";   // the address prefix of this page's views ("" on the v3 page, which is served at the root, and on a page with none: the terminal, a test page)
  const HOME = PRE === "old" ? "old/" : PRE;   // the root view's path: the old page's is the folder (the server redirects a bare /old to it), the v3 page's is bare
  const PLAIN = new Map([["#sessions", "overview"], ["#schedules", "schedules"], ["#machines", "machines"], ["#usage", "usage"], ["#new", "new"], ["#harness", "harness"], ["#list", "list"]]);
  const root = () => new URL("./", document.baseURI);
  const decode = (t) => { try { return decodeURIComponent(t); } catch { return t; } };
  const hasPayload = (view) => /^#(search|side=)/.test(view);   // a view whose address has a query of its own

  // a view form -> its path under the root; null for what names no view
  function path(view) {
    const p = plain(view);
    return p === null || !PRE ? p : p === "" ? HOME : PRE + "/" + p;
  }
  function plain(view) {
    if (view === "") return "";
    if (PLAIN.has(view)) return PLAIN.get(view);
    if (view === "#chat") return V3 ? "chat" : null;   // the chat view is a view of the /v3 page only: on the old page the session's own address is the chat view
    const own = (t) => t.replace(/#/g, "%23");
    if (view === "#search" || view.startsWith("#search?")) return "search" + own(view.slice("#search".length));
    if (view.startsWith("#side=")) { const q = own(view.slice("#side=".length)); return q ? "side?" + q : "side"; }
    const lane = /^#lane=([^&]+)$/.exec(view);
    if (lane) return "lane/" + encodeURIComponent(decode(lane[1]));
    const name = view.startsWith("#") && /(?:^|&)s=([^&]+)/.exec(view.slice(1));
    return name ? "s/" + encodeURIComponent(decode(name[1])) : null;
  }

  // the view a path names (rest: the path under the root); "" the root, null a path that is no view
  function ofPath(rest, at) {
    if (PRE) {   // only the prefixed paths are this page's views; "v3" alone, and "old/", is the root
      if (rest !== PRE && !rest.startsWith(PRE + "/")) return null;
      rest = rest.slice(PRE.length + 1);
    } else if (V3 && (rest === "v3" || rest.startsWith("v3/"))) {   // the prefix the v3 page had before it was served at the root: a link written then reads as the same view
      rest = rest.slice(3).replace(/^\//, "");
    }
    if (rest === "") return "";
    for (const [view, p] of PLAIN) if (rest === p) return view;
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
    if (!at.pathname.startsWith(top)) return null;
    const own = ofPath(at.pathname.slice(top.length), at);
    if (own === null) return null;
    const view = at.hash && path(at.hash) !== null ? at.hash : own;
    return !hasPayload(view) && at.search && at.search !== location.search ? null : view;
  }

  const here = () => read(location) || "";

  /* The view a launch with no view in its address (and no saved one to reopen) opens: THE one place the default lives. On the /v3 page it is the chat
     view when a chat session is configured (`chat`), else the Overview; on the old page the Overview. When /v3 becomes the app's root and drops its
     prefix, this line and the server's bare /v3 route (routes_pages.py, where the same page is served) are all that move. */
  const fallback = (chat) => (V3 && chat === true ? "#chat" : "#sessions");

  // the full address of a view; the page's own query (?debug=…) goes along, never another view's
  function url(view) {
    const to = new URL(path(view) || "", root());
    if (!hasPayload(view) && !hasPayload(here())) to.search = location.search;
    return to.href;
  }

  window.SalaAddress = { path, read, here, url, fallback };

  if (location.hash && path(location.hash) !== null && read(location) !== null) history.replaceState(history.state, "", url(location.hash));
})();
