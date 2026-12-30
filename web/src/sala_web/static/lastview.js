"use strict";
/* The last view, drawn from this browser's own storage while the server is asked.

   What is kept (localStorage "salaweb.lastShown"): the HTML of the last messages of a chat or session thread, and of the Agents page, at most
   VIEWS_MAX of them, each no longer than MAX_CHARS and no older than MAX_AGE_MS. Only for an account the server names on the page (<html data-viewer>, a
   hash of its address and role: routes_pages.py): a page that names none, or another one, removes it, and so does a press on Sign out or Switch account,
   a 401, a 403 to a read of the sessions or the account, or a failed answer for the chat's thread. A page whose answers name another account
   (the x-sala-who header against <html data-who>) keeps and restores nothing more. An entry past its age is deleted when a page sees it.

   The composer's drafts are kept here too (SalaDrafts, below; app.js saves and restores through it): the text under salaweb.sessionDraft.<name>, and in
   salaweb.draftOf the session's id, the account and the time. A draft or a view is given back only to the session with that id (sala's permanent one,
   else the conversation's), never to another that has the name now. Drafts older than MAX_AGE_MS, of another account or with no id are removed at load;
   all of them go on Sign out, Switch account, a 401 and such a 403. The app before this one kept its drafts under salaweb.draft.<name>, with no id: those are
   left as stored (that app finds them again) and given to no session, and only that clearing removes them. salaweb.draftsCleared holds when, so that no open page (this one or
   another tab) writes back a text it has not changed since; after a Sign out none writes at all.

   The copy is a picture, never the app's page: it lies over the real pane, carries no handler, address or control that works, and goes the moment the real
   pane has drawn what the server answered. It runs at the end of the body, ahead of the other scripts there but the first rows' (first_rows.py),
   which may have drawn the real rows while this file was fetched: then no copy of them is drawn.

   With a thread's copy goes a plain text box in the composer's place, so typing works before the composer's scripts are in. app.js takes its text as it
   mounts the composer (SalaLastView.hand), the one thing it asks of this file. */
(function () {
  const KEY = "salaweb.lastShown";
  const VIEWS_MAX = 3, MAX_CHARS = 200000, MAX_MESSAGES = 30, MAX_AGE_MS = 7 * 24 * 3600 * 1000, GIVE_UP_MS = 30000, SAVE_AFTER_MS = 3000, MARK_AFTER_MS = 1500;
  const $ = (s) => document.querySelector(s);
  const viewer = document.documentElement.dataset.viewer || "", who = document.documentElement.dataset.who || "";
  let otherAccount = false;   // an answer named another account than the page's: the cookie changed under this tab
  let stopped = !viewer;   // nothing is kept or drawn for a page that names no account

  const stored = () => { try { return JSON.parse(localStorage.getItem(KEY)) || null; } catch { return null; } };
  const forget = () => { try { localStorage.removeItem(KEY); } catch { /* no storage: nothing was kept */ } };
  const before = stored();
  const fresh = (kept) => Date.now() - kept.at < MAX_AGE_MS;
  const unexpired = (views) => Object.fromEntries(Object.entries(views).filter(([, kept]) => fresh(kept)));
  if (!viewer || (before && before.viewer !== viewer)) forget();
  else if (before && !Object.values(before.views).every(fresh)) {
    before.views = unexpired(before.views);
    try { localStorage.setItem(KEY, JSON.stringify(before)); } catch { forget(); }
  }

  /* ---- drafts ---- */
  const DRAFT = "salaweb.sessionDraft.", OLD = "salaweb.draft.", OF = "salaweb.draftOf", CLEARED = "salaweb.draftsCleared";
  let signedOut = false;
  const clearedAt = () => { try { return parseInt(localStorage.getItem(CLEARED), 10) || 0; } catch { return 0; } };
  const records = () => { try { return JSON.parse(localStorage.getItem(OF)) || {}; } catch { return {}; } };
  const usable = (r) => !!r && r.viewer === viewer && fresh(r);
  function put(key, text, record) {
    try {
      const all = records();
      if (record) { localStorage.setItem(key, text); all[key] = record; } else { localStorage.removeItem(key); delete all[key]; }
      localStorage.setItem(OF, JSON.stringify(all));
    } catch { /* storage unavailable or full */ }
  }
  window.SalaDrafts = {
    // the text kept for the session called `name` that has one of `ids`: "" for none, null when what is kept is another session's
    read(name, ids) {
      if (otherAccount) return "";
      const key = DRAFT + name, r = records()[key];
      try {
        if (usable(r)) return ids.includes(r.id) ? localStorage.getItem(key) || "" : null;
      } catch { return ""; }
      put(key);
      return "";
    },
    // `at`: when the text was last changed
    write(name, id, text, at = Date.now()) {
      if (signedOut || otherAccount || !id || at <= clearedAt()) return;   // no id: whose text it is cannot be said, so nothing stored changes
      const key = DRAFT + name, r = records()[key];
      if (text.trim()) put(key, text, { id, viewer, at: Date.now() });
      else if (!r || r.id === id) put(key);
    },
    remove(name) { put(DRAFT + name); },
    cleared: (at) => at <= clearedAt(),
    signedOut: () => signedOut,
    clear(out = false) {
      signedOut ||= out;
      try {
        localStorage.setItem(CLEARED, Date.now() + (out ? " out" : ""));
        for (const key of Object.keys(localStorage)) if (key.startsWith(DRAFT) || key.startsWith(OLD)) localStorage.removeItem(key);
        localStorage.removeItem(OF);
      } catch { /* storage unavailable */ }
    },
  };
  try {
    const all = records();
    for (const key of Object.keys(localStorage)) if (key.startsWith(DRAFT) && !usable(all[key])) put(key);
  } catch { /* storage unavailable */ }

  // signed out or refused: the copy goes, and this page draws and keeps no view after it
  const refuse = () => { stopped = true; drop(); forget(); };
  // The app's own session and account reads: a 403 there refuses the account. A 403 elsewhere (a role's page, the board server's, a refused write)
  // says nothing of it, and neither does one about another machine's session (?host=, e.g. typing into it is off).
  const OWN = /\/api\/(account|chat|config|prefs|sessions|overview|resolve|s|sleeping|search)(\/|$)/;
  const answered = (url, r, method = "GET") => {
    if (!r) return;
    const { pathname: path, searchParams } = new URL(url, document.baseURI);
    if (!path.includes("/api/")) return;
    const named = r.headers.get("x-sala-who");
    if (named && who && named !== who) { otherAccount = true; stopped = true; drop(); return; }
    if (r.status === 401 || (r.status === 403 && method.toUpperCase() === "GET" && OWN.test(path) && !searchParams.has("host"))) { window.SalaDrafts.clear(); refuse(); }
    else if (!r.ok && path.endsWith("/api/chat/thread")) refuse();
  };
  const real = window.fetch.bind(window);
  window.fetch = (input, init) => real(input, init).then((r) => { answered(r.url || String(input), r, init?.method || /** @type {Request} */ (input).method); return r; });

  // signing out or switching: removed at once, and nothing is kept again by this page (or by another tab, told by the storage event)
  addEventListener("click", (e) => {
    if (/** @type {Element} */ (e.target).closest?.('a[href*="app-signin/signout"], a.v3-acc-out, a.v3-acc-switch, #v3-acc-out, #v3-acc-switch')) { window.SalaDrafts.clear(true); refuse(); }
  }, true);
  addEventListener("storage", (e) => {
    if (e.key === KEY && e.newValue === null) { stopped = true; drop(); }
    if (e.key === CLEARED && e.newValue?.endsWith(" out")) { signedOut = stopped = true; drop(); }   // KEY may have been absent already
  });

  const kindOf = (view) => (view === "#chat" || /^#s=/.test(view) ? "thread" : view === "#sessions" ? "list" : null);

  const PAGES = ["#overview", "#sessions", "#machines", "#usage"];   // app.js PAGE_HASHES: a saved one of these opens again
  // the view this load opens, as app.js's init decides it (a test holds the files together)
  function opening() {
    const here = window.SalaAddress ? SalaAddress.here() : "";
    if (here) return here;
    let last = "";
    if (matchMedia("(max-width: 760px)").matches || matchMedia("(display-mode: standalone)").matches) {
      try { last = localStorage.getItem("salaweb.lastView3") || ""; } catch { /* storage unavailable */ }
    }
    if (last === "#list") last = "#sessions";
    return PAGES.includes(last) || /^#s=/.test(last) ? last : window.SalaAddress ? SalaAddress.fallback(!!$("script[data-chat-session]")) : "";
  }

  /* ---- keep ---- */
  // a copy with nothing that acts or asks for anything: no handler, address, id of a message, frame or field that works
  function still(source) {
    const copy = source.cloneNode(true);
    for (const n of copy.querySelectorAll("script, iframe, object, embed, video, audio, canvas, template")) n.remove();
    for (const n of copy.querySelectorAll("img")) if (!/^static\//.test(n.getAttribute("src") || "")) n.remove();
    for (const n of [copy, ...copy.querySelectorAll("*")]) {
      for (const a of [...n.attributes]) if (/^on|^(href|action|formaction|name|autofocus|contenteditable|data-uuid|data-key|srcset)$/i.test(a.name)) n.removeAttribute(a.name);
      if (/^(BUTTON|INPUT|SELECT|TEXTAREA)$/.test(n.tagName)) n.setAttribute("disabled", "");
      if (/^(INPUT|TEXTAREA)$/.test(n.tagName)) n.removeAttribute("value");
    }
    return copy;
  }

  function snapshot(kind) {
    if (kind === "list") {
      const sp = $("#overview-pane > .sp");
      if (!sp || !$("body.overview-open") || $("body.lane-open") || !sp.querySelector("#sp-table tbody td:not(.sp-empty)")) return null;
      const html = still(sp).innerHTML;
      return html.length <= MAX_CHARS ? html : null;
    }
    const chat = $("#chat");
    // a thread opened far back (its ".newer" line) is not what a launch shows
    if (!chat || !chat.querySelector(":scope > .msg") || chat.querySelector(":scope > .newer")) return null;
    // only what is on screen as part of the thread: not the lines about reading it (older, failed, empty), nor what the page hides
    const shown = [...chat.children].map((n) => !n.matches(".older, .empty, .cl-fail, [hidden]") && getComputedStyle(n).display !== "none");
    const kids = [...chat.children].filter((_, i) => shown[i]).map((n) => still(n)).filter((n) => !n.matches("script, iframe, img")).slice(-MAX_MESSAGES).map((n) => n.outerHTML);
    let size = kids.reduce((a, k) => a + k.length, 0);
    while (kids.length && size > MAX_CHARS) size -= kids.shift().length;
    return kids.length ? kids.join("") : null;
  }

  function keep() {
    if (stopped || cover) return;
    const view = window.SalaAddress ? SalaAddress.here() : "", kind = kindOf(view);
    const html = kind && snapshot(kind);
    if (!html) return;
    const was = stored(), views = was && was.viewer === viewer ? unexpired(was.views) : {};
    const session = kind === "thread" && typeof state !== "undefined" ? state.selected : null;   // whose draft the stand-in box shows
    const id = session && typeof composerOwner !== "undefined" && composerOwner?.name === session ? composerOwner.id : null;
    if (kind === "thread" && !id) return;   // a thread that cannot be told from another of the same name is not kept
    // the room under the thread (the composer, its model line): the copy keeps the same, so the fresh thread lands where the copy stood
    const pane = $("#chat-pane"), main = $("#main");
    const below = kind === "thread" && pane.getBoundingClientRect().height ? Math.round(main.getBoundingClientRect().bottom - pane.getBoundingClientRect().bottom) : 0;
    const label = typeof SalaI18n !== "undefined" ? SalaI18n.t("app.composer.label") : "";   // for the stand-in box, drawn before the catalogs are in
    views[view] = { html, session, id, below, label, at: Date.now(), lang: document.documentElement.lang, cls: ["chat-session", "chat-layer"].filter((c) => document.body.classList.contains(c)) };
    const newest = Object.entries(views).sort((a, b) => b[1].at - a[1].at).slice(0, VIEWS_MAX);
    try { localStorage.setItem(KEY, JSON.stringify({ viewer, views: Object.fromEntries(newest) })); } catch { forget(); }   // full: the older copy must not outlive what was seen since
  }

  /* ---- the text box, until the composer is mounted ---- */
  let box = null;
  function standIn(session, id, label) {
    const slot = $("#composer-editor");
    if (!slot || slot.firstChild || !session || !id) return;
    const draft = window.SalaDrafts.read(session, [id]);
    if (draft === null) return;   // the name's draft is another session's by now
    box = document.createElement("textarea");
    box.id = "lastview-input";
    box.dataset.session = session;
    box.dataset.id = id;
    box.rows = 1;
    if (label) box.setAttribute("aria-label", label);
    box.style.cssText = "box-sizing:border-box;width:100%;min-height:var(--ctl);resize:none;border:0;outline:none;background:transparent;color:var(--text);font:inherit;font-size:16px;padding:6px 8px";
    box.value = draft;
    box.addEventListener("input", (e) => window.SalaDrafts.write(session, id, /** @type {HTMLTextAreaElement} */ (e.target).value));
    slot.append(box);
  }
  // app.js, as it mounts the composer: what was typed, and whether the caret was there
  window.SalaLastView = {
    hand() {
      if (!box) return null;
      const typed = { text: box.value, focused: document.activeElement === box, session: box.dataset.session, id: box.dataset.id };
      box.remove();
      box = null;
      return typed;
    },
    // the sessions the server answered: a view kept for a session whose name another one has now is deleted, and taken off the screen
    check(rows) {
      const gone = (kept) => kept.session && rows.some((s) => s.name === kept.session && kept.id !== s.agentId && kept.id !== s.sessionId);
      if (shown && gone(shown)) drop();
      const was = stored();
      if (!was) return;
      const left = Object.entries(was.views).filter(([, kept]) => !gone(kept));
      if (left.length === Object.keys(was.views).length) return;
      try { localStorage.setItem(KEY, JSON.stringify({ ...was, views: Object.fromEntries(left) })); } catch { forget(); }
    },
  };

  /* ---- draw ---- */
  let cover = null, shown = null, watchers = [], timers = [];
  function drop() {
    if (!cover) return;
    cover.remove();
    cover = null;
    shown = null;
    for (const w of watchers) w.disconnect();
    for (const t of timers) clearInterval(t);
    watchers = []; timers = [];
  }

  function draw() {
    const view = opening(), kind = kindOf(view);
    const kept = !stopped && kind && before && before.viewer === viewer && before.views[view];
    if (!kept || kept.lang !== document.documentElement.lang || !fresh(kept)) return;
    const thread = kind === "thread", pane = $(thread ? "#chat-pane" : "#overview-pane"), main = $("#main");
    if (!pane || !main) return;
    if (!thread && $("#sp-table tbody td:not(.sp-empty)")) return;   // the first rows are in already (first-rows.js)
    // the same ids and classes as the real pane, so every style holds; it comes after the real one, so a lookup by id finds the real one
    const copy = document.createElement("section");
    copy.id = pane.id;
    copy.className = "pane active lastview";
    if (!thread) copy.dataset.tab = "sessions";   // the Agents page: the pane's other panels and the lane cards stay hidden (sessions.css)
    copy.setAttribute("aria-busy", "true");
    const inner = document.createElement("div");
    if (thread) inner.id = "chat"; else inner.className = "sp";
    inner.innerHTML = kept.html;
    copy.append(inner);
    const style = document.createElement("style");
    style.textContent = ".pane.lastview { display: flex; position: fixed; box-sizing: border-box; z-index: 3; margin: 0; overflow-y: auto; background: var(--bg); }"
      + " #overview-pane.lastview { display: block; }"
      // the "refreshing" mark: a thin line, only when the answer takes a while
      + " .lastview::before { content: ''; position: fixed; height: 2px; width: inherit; background: var(--accent); opacity: 0;"
      + ` animation: lastview 1s ease-in-out ${MARK_AFTER_MS}ms infinite alternate both; }`
      + " @keyframes lastview { from { opacity: 0; } 30% { opacity: .4; } to { opacity: 1; } }"
      + ` @media (prefers-reduced-motion: reduce) { .lastview::before { animation: lastview 1ms linear ${MARK_AFTER_MS}ms forwards; } }`;
    copy.prepend(style);
    for (const c of kept.cls || []) document.body.classList.add(c);   // the chat's own look; app.js sets these by what it reads
    main.append(copy);
    cover = copy;
    shown = kept;
    if (thread) standIn(kept.session, kept.id, kept.label);

    const place = () => {
      const top = pane.getBoundingClientRect().height ? pane : $("#chat-pane"), m = main.getBoundingClientRect(), r = top.getBoundingClientRect();
      const bottom = thread ? r.bottom : m.bottom;
      const atEnd = copy.scrollHeight - copy.scrollTop - copy.clientHeight < 2;
      Object.assign(copy.style, { left: m.left + "px", width: m.width + "px", top: r.top + "px", height: Math.max(0, bottom - r.top) + "px",
        paddingBottom: (thread ? Math.max(0, kept.below - (m.bottom - r.bottom)) : 0) + "px" });
      if (thread && atEnd) copy.scrollTop = copy.scrollHeight;   // a thread opens at its latest message, as the real one does
    };
    place();
    if (thread) copy.scrollTop = copy.scrollHeight;

    // a press on the copy does nothing and reaches nothing: stopped at the window, before any handler of the page. A press elsewhere is a move away
    const swallow = (e) => {
      if (!cover) return;
      // a press elsewhere is a move to another view; one in the composer is typing
      const at = /** @type {Element} */ (e.target);
      if (!cover.contains(at)) { if (e.type === "click" && !at.closest?.("#composer")) drop(); return; }
      e.stopImmediatePropagation();
      if (e.type !== "pointerdown" && e.type !== "touchstart") e.preventDefault();
    };
    for (const type of ["click", "auxclick", "contextmenu", "pointerdown", "touchstart", "submit"]) addEventListener(type, swallow, true);

    const target = thread ? $("#chat") : $("#sp-table");
    const arrived = () => (thread ? !!target.querySelector(':scope > .msg, :scope > .cl-fail, :scope > .empty:not([data-i18n="app.loadingTranscript"])')
      : !!target.querySelector("tbody td:not(.sp-empty)"));
    const landed = new MutationObserver(() => {
      if (!arrived()) return;
      performance.mark("lastview:replaced");
      drop();
    });
    landed.observe(target, { childList: true, subtree: true });
    const sized = new ResizeObserver(place);
    sized.observe(pane); sized.observe(main);
    watchers.push(landed, sized);
    // the reader has gone to another view, or nothing came
    timers.push(setInterval(() => { place(); const now = SalaAddress.here(); if (now && now !== view) drop(); }, 200), setTimeout(drop, GIVE_UP_MS));
    requestAnimationFrame(() => requestAnimationFrame(() => performance.mark("lastview:painted")));
  }

  // the thread and the rows asked for at the top of the page (chatboot.js), ahead of this file
  const first = window.SalaFirstRead;
  if (first) for (const [url, got] of [["api/chat/thread", first.answer], ["api/chat", first.chat], ["api/chat/session", first.rows]]) got.then((r) => answered(url, r));
  try { draw(); } catch (e) { drop(); forget(); console.warn("the last view was not drawn:", e); }

  let soon = 0;
  const later = new MutationObserver(() => { clearTimeout(soon); soon = setTimeout(keep, SAVE_AFTER_MS); });
  // the real panes: a lookup by id finds them ahead of the copy
  for (const s of ["#chat", "#sp-table"]) if ($(s) && !stopped) later.observe($(s), { childList: true, subtree: true });
  addEventListener("pagehide", keep);
  document.addEventListener("visibilitychange", () => { if (document.hidden) keep(); });
})();
