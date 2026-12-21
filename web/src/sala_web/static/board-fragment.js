"use strict";
/* The board's home and item page inside the shell, as the board's content-only FRAGMENT (the request carries `X-Sala-Shell: 1`), in #board-fragment, a part of the
   Board page (app.js showBoardPage; board.css). Every other board page stays in the frame (#board-frame); a fragment that cannot be had (an old board, a failed answer)
   falls back to the frame, so the page is never empty.

   The board's side of it (its fragment boot, v2): after each swap the shell calls window.SSI_init(host); the wrapper carries data-url, the path and query the
   fragment was fetched from (set here before the init, since the shell's own address is another); a page script that would go somewhere calls SSI_nav(href, replace),
   which fires a cancelable `ssi:navigate` on the document: it is taken here (preventDefault) and goes through the shell's own address. A link clicked in the fragment
   that names a board page is the same. A board address is built only by SalaAddress.board (address.js: src(), view()), so one that leaves the board's origin is refused.

   A bare 401 is the shell's own sign-in (signin.js), never the board's: the host shows the shell's notice (#board-signin) and asks SalaSignin to check.

   init({ go(view, replace), frame(view) }) is called once by app.js; show(view) answers true when the view is the fragment's (it starts to draw it), false for any other
   board page (the frame's); hide() empties the host (the init runs once on the empty host, so the board's timers and listeners end). */
(function () {
  const A = window.SalaAddress;
  if (!A || !A.board) return;
  const $ = (id) => document.getElementById(id);
  let hooks = null, loaded = "", shownView = "", token = 0, ctl = null, on = false;

  const host = () => $("board-fragment");
  // the fetch address of a view as a URL, null when it names no board page
  const srcOf = (view) => { const s = A.board.src(view); try { return s ? new URL(s) : null; } catch { return null; } };
  // the board's home and an item page are the fragment's; the rest of the board's routes stay in the frame until the board lists its fragment routes
  function eligible(u) {
    const b = A.board.base();
    if (!u || !b) return false;
    const top = b.pathname.replace(/\/+$/, "");
    if (u.pathname !== top && !u.pathname.startsWith(top + "/")) return false;
    const rest = u.pathname.slice(top.length);
    return rest === "" || rest === "/" || /^\/items\/[^/]+\/?$/.test(rest);
  }
  const keyOf = (u) => u.pathname + u.search;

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
  function empty() {
    const h = host();
    if (!h) return;
    h.replaceChildren();
    if (typeof window.SSI_init === "function") { try { window.SSI_init(h); } catch { /* the board's own cleanup failed: the host is empty anyway */ } }
  }
  function swap(text, u) {
    const h = host();
    h.replaceChildren();
    const range = document.createRange();
    range.selectNodeContents(h);
    h.appendChild(range.createContextualFragment(text));   // a script element made by the parser's fragment runs when it is inserted: the board's boot
    const w = h.querySelector("[data-ss-fragment]");
    w.setAttribute("data-url", keyOf(u));
    window.SSI_init(h);
    $("board-signin").hidden = true;
    h.scrollTop = 0;
  }
  function signedOut() {
    empty();
    loaded = "";
    $("board-signin").hidden = false;
    if (window.SalaSignin) SalaSignin.check();
  }
  function fallback(view) {
    visible(false);
    empty();
    loaded = "";
    hooks.frame(view);
  }

  async function draw(view, u, hash) {
    const my = ++token;
    if (ctl) ctl.abort();
    ctl = new AbortController();
    try {
      const r = await fetch(u.href, { headers: { "X-Sala-Shell": "1" }, credentials: "same-origin", cache: "no-store", signal: ctl.signal });
      if (my !== token) return;
      if (r.status === 401) { signedOut(); return; }
      const text = r.ok ? await r.text() : "";
      if (my !== token) return;
      if (!r.ok || !/^\s*<div[^>]*data-ss-fragment/.test(text)) { fallback(view); return; }
      swap(text, u);
      loaded = keyOf(u);
      scrollToHash(hash);
    } catch (e) {
      if (my === token && !(e && e.name === "AbortError")) fallback(view);
    }
  }

  function show(view, again) {
    const u = srcOf(view);
    if (!u || !eligible(u)) { hide(); return false; }
    const hash = u.hash;
    u.hash = "";
    const frame = $("board-frame");
    if (frame && frame.getAttribute("src") && frame.getAttribute("src") !== "about:blank") frame.src = "about:blank";
    visible(true);
    shownView = view;
    if (!again && loaded === keyOf(u)) { scrollToHash(hash); return true; }   // the same page, another anchor
    draw(view, u, hash);
    return true;
  }
  function hide() {   // true when the fragment was shown
    const was = on;
    token++;
    if (ctl) ctl.abort();
    ctl = null;
    loaded = "";
    shownView = "";
    if (host() && (on || host().firstChild)) empty();
    visible(false);
    return was;
  }

  // the board asks to go somewhere: a board page is the shell's own view; an empty address asks for this page again, in place
  document.addEventListener("ssi:navigate", (e) => {
    if (!on || !hooks) return;
    const d = e.detail || {};
    if (!d.href) { e.preventDefault(); show(shownView, true); return; }
    const view = viewOf(d.href);
    if (!view) return;
    e.preventDefault();
    hooks.go(view, !!d.replace);
  });
  // a board address (as the board wrote it, against the page it was drawn for) as the shell's view form
  function viewOf(href) {
    try { return A.board.view(new URL(href, new URL(loaded || "/", location.origin))); } catch { return null; }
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
  $("board-signin-go") && $("board-signin-go").addEventListener("click", () => {
    if (window.SalaSignin) SalaSignin.check();
    location.reload();   // the sign-in in front of the shell takes it from here
  });

  window.SalaBoardFragment = { init(h) { hooks = h; }, show, hide, eligible: (view) => eligible(srcOf(view)) };
})();
