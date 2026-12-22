/* In the Android app, a board item or canvas link opens on the board that serves this page.

   The app holds a session on the board address its pages are opened from and none on the board's browser address, which asks for a Google sign-in there.
   For the app alone the server writes the boards' names and web addresses into data-boards on <html> (applinks.py). With that, and the page's own origin
   among the board's (data-origins on #v3-board), a link is rewritten as it is pressed, so one written by anyone, a reply's text included, is covered.
   chatanswer.js asks for an item's page on that origin for its answer frame. */
window.SalaAppLinks = (() => {
  const ITEM = /^[a-z]?\d+$/, CANVAS = /^\d+$/, NAME = /^[A-Za-z][A-Za-z0-9_-]*$/;
  const originOf = (web) => { try { return new URL(web).origin; } catch { return ""; } };

  // {name, item} or {name, canvas, version} for a link to a board's item or canvas; null for any other link
  function target(url, at) {
    let u;
    try { u = new URL(url, at.base); } catch { return null; }
    const mine = u.origin === at.here || at.origins.includes(u.origin) || at.boards.some(([, web]) => originOf(web) === u.origin);
    if (mine && u.pathname === "/") {
      const [name, item, more] = (u.searchParams.get("item") || "").split("/");
      if (NAME.test(name) && ITEM.test(item) && more === undefined) return { name, item };
      const board = u.searchParams.get("board") || "", canvas = u.searchParams.get("canvas") || "";
      return NAME.test(board) && CANVAS.test(canvas) ? { name: board, canvas, version: u.searchParams.get("v") || "" } : null;
    }
    const full = u.origin + u.pathname;
    const mockups = new URL("mockup/", at.base).href;   // sala's own old address of a canvas, which forwards to the browser address (mockup.py)
    if (full.startsWith(mockups)) {
      const m = /^(?:([A-Za-z][A-Za-z0-9_-]*)\/)?(\d+)$/.exec(full.slice(mockups.length));
      return m && (m[1] || at.home) ? { name: m[1] || at.home, canvas: m[2], version: "" } : null;
    }
    // where a board's pages sit: its web address, and on this origin its name's folder or the path the rail already made of a board link (v3-rail.js rel)
    const under = [];
    for (const [name, web] of at.boards) {
      under.push([web, name], [at.here + "/" + name, name]);
      if (at.origins.includes(originOf(web))) under.push([at.here + new URL(web).pathname.replace(/\/+$/, ""), name]);
    }
    under.sort((a, b) => b[0].length - a[0].length);
    for (const [prefix, name] of under) {
      if (!full.startsWith(prefix + "/")) continue;
      const [kind, id, ...rest] = full.slice(prefix.length + 1).split("/");
      if (kind === "items" && ITEM.test(id) && (!rest.length || rest.join("/") === "brief")) return { name, item: id };
      if (kind === "canvas" && CANVAS.test(id) && !rest.length) return { name, canvas: id, version: "" };
      if (kind === "canvas" && CANVAS.test(id) && rest.length === 2 && rest[0] === "versions") return { name, canvas: id, version: rest[1] };
    }
    return null;
  }

  // `form` "link": the board's home page with the item or canvas open; "page": an item's own page, under which its answer frame is
  function rewrite(url, at, form) {
    const t = target(url, at);
    if (!t) return url;
    if (form === "page") return t.item ? at.here + (t.name === at.home ? "" : "/" + t.name) + "/items/" + t.item : url;
    if (t.item) return at.here + "/?item=" + t.name + "/" + t.item;
    return at.here + "/?board=" + t.name + "&canvas=" + t.canvas + (t.version ? "&v=" + encodeURIComponent(t.version) : "");
  }

  function context() {
    const data = typeof document === "object" && document.documentElement.dataset.boards;
    const link = data && document.getElementById("v3-board");
    const origins = ((link && link.dataset.origins) || "").split(" ");
    return origins.includes(location.origin) ? { ...JSON.parse(data), here: location.origin, base: document.baseURI, origins } : null;
  }
  const here = (url, form) => { const at = context(); return at ? rewrite(url, at, form) : url; };

  window.addEventListener("click", (e) => {   // on the window, capturing: before any handler reads the link
    const a = e.target.closest && e.target.closest("a[href]");
    if (!a || a.closest("#board-fragment")) return;   // the board's own page drawn inside this one: its links are its own
    const to = here(a.href, "link");
    if (to !== a.href) a.href = to;
  }, true);

  return { rewrite, page: (url) => here(url, "page") };
})();
