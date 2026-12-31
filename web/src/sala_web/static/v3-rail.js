"use strict";
/* The page's sidebar. The server puts this script in the page (index.html, <!--v3-->).

   The page's sidebar element (#sidebar) is the one sidebar of the page, drawn always (Advanced does not gate it; it gates entries inside it). Top to bottom:

     the head        one row, 44 px high, the same in every state: the toggle at x 8 to 52, and after it, only while the sidebar is open, the sala logo and the signed-in
                     account's display name (a link to the chat, the chat session's chat view, #chat). The closed rail has no logo (Chat is the same link). On a phone the
                     drawer has the same row, so the button of the bar that opens it and the toggle that closes it are one spot
     Search          the box of the old sidebar, moved by v3-menu.js, as wide as the entries. Folded: an icon that opens the sidebar and puts the cursor in the box
     Chat            the chat's own entry, directly under Search. It carries one number, what waits in the chat: the answers in preparation and the unread replies beside them
     Board           Open items (with the number on the owner's move, and a red dot while there is one; board-open-count.js), Closed, Projects and Canvas (each greyed until the board's
                     address for it is known) and, with Advanced on and for the board's admin, Audits; links to the board's address, drawn only when the page has a Board link (#v3-board, SALA_BOARD_URL)
     Sessions        Overview, Jobs, Runners, Machines, Usage (Machines is Advanced's, Usage the owner's: v3-advanced.js; Runners the board admin's, and a page
                     of the board drawn in the shell's frame); the open one is marked (aria-current).
                     Overview carries no number (the session list is not on this page); Machines carries the number its tab has read. Folded: icons only; the name is the aria-label, shown beside the icon on hover and keyboard focus (rail-tip.js; no native title), a click follows the link
     the foot        Account, Theme, Language, the Advanced switch, the version line (v3-menu.js, v3-advanced.js, v3.js).
                     What the ⋯ menu held and the page itself does not need to keep in a menu moved here; the menu keeps the open session's facts and the Chat / Terminal switch.

   On a phone (under 760 px) Chat, Overview and the Board are a tab bar at the bottom of the main column (#v3-tabs), and Search is the drawer's own box (the bar has no icon for it). The chat strip has no tabs on a phone: the drawer's top has an "On it" row (and a "Your move" row where
   the bar has no Board tab), and the account popup has Reload (v3-menu.js); the drawer holds both groups, the search box and the foot. The bar is hidden while the
   composer's editor has the focus, so the keyboard never leaves it floating over the composer.

   The sidebar lists no session: the sessions are on the Overview's Agents tab. renderSidebar (app.js) hands the drawing to paint() here, and
   the old sidebar's grouped list is not drawn: no project grouping, no drag, no fold, no fork, no Unread-only or Show-all, no New session row, no colour foot.

   On a wide screen the sidebar is docked beside the thread: 260 px, or a 60 px rail of icons when it is folded. The fold button toggles it and the choice
   is kept in this browser (localStorage `sala-v3-side`, "folded" or "open", like the theme); with no choice made it is open from 1100 px and folded below
   that. A press on the Search icon of the folded rail opens it for this page only (the saved choice is not changed). On a phone it is the
   page's own drawer, opened by a button at the left of the bar (openDrawer: its Back entry and its scrim are the page's) and closed by the toggle in its own
   top row (the same spot), a row, the scrim, Escape or Back. The icons of the rail keep their x and y open or closed (the Search icon at x 20 to 40, y 48 to 92, the Chat icon under it).

   Attributes on <html> carry the state: `data-v3-side` ("open" or "folded": the width of the docked sidebar), `data-v3-advanced` (the switch is on) and
   `data-advanced` (the switch is on and a session other than the front agent is open: v3-names.js names the sender by its tmux name, and the label in the
   bar names the session). With the front agent open the page is the daily one. */
(function () {
  const root = document.documentElement;
  const $ = (s, r = document) => r.querySelector(s);
  const side = $("#sidebar"), bar = $("#v3-bar"), toggle = $("#side-open");
  if (root.dataset.ui !== "v3" || !side || !bar || typeof SalaI18n === "undefined") return;
  const I = SalaI18n;

  // <rail-words> (the tests run what is between these two markers in node)
  // What the sidebar takes from the sessions, the chat session's answer (or null), the open session's name and the switch: the front agent (the chat
  // session's row, when one is named and live), whether Advanced is on, and whether a session other than the front agent is open (the advanced look).
  function railModel(sessions, chat, selected, on, plain) {
    const front = chat && chat.configured === true && typeof chat.session === "string" ? chat.session : "";
    return {
      on: on === true,
      front: sessions.find((s) => s.name === front) || null,
      // plain: the front agent's session is open as a plain session view (#s=<name>), which is no more the daily page than another session is
      other: on === true && !!selected && (selected !== front || plain === true),
    };
  }
  // </rail-words>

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

  /* ---- the pieces drawn once ---- */
  const head = $(".side-head", side);
  const addr = window.SalaAddress;

  // line icons of our own on a 24 x 24 grid (static markup)
  const icon = (inner) => {
    const s = el("span", { class: "v3-ic", "aria-hidden": "true" });
    s.innerHTML = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + inner + "</svg>";
    return s;
  };
  const IC = {
    chat: '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/>',
    agents: '<circle cx="9" cy="8.5" r="3.5"/><path d="M3 19c.8-3 3.2-4.5 6-4.5s5.2 1.5 6 4.5M16 5.5a3.5 3.5 0 0 1 0 6.5M18 15c1.6.6 2.6 2 3 4"/>',
    overview: '<rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/>',
    jobs: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    machines: '<path d="M4 4.5h16v6H4zM4 13.5h16v6H4zM7.5 7.5h.01M7.5 16.5h.01"/>',
    usage: '<path d="M4 20h16M7 16v-5M12 16V6M17 16v-8"/>',
    runners: '<rect x="3.5" y="3.5" width="17" height="17" rx="4"/><path d="M10 8.5l5.5 3.5-5.5 3.5z"/>',
    work: '<path d="M13 3L5 13h6l-1 8 8-10h-6z"/>',
    deploy: '<path d="M12 16V5M7.5 9.5L12 5l4.5 4.5M5 19.5h14"/>',
    wait: '<path d="M9 5v14M15 5v14"/>',
    done: '<circle cx="12" cy="12" r="8.5"/><path d="M8 12.5l2.7 2.7L16 9.5"/>',
    projects: '<path d="M3.5 7a1.5 1.5 0 0 1 1.5-1.5h4l2 2.5h8A1.5 1.5 0 0 1 20.5 9.5V18A1.5 1.5 0 0 1 19 19.5H5A1.5 1.5 0 0 1 3.5 18z"/>',
    audits: '<path d="M12 3.5l7 3v5c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9v-5z"/><path d="M9 11.8l2.1 2.1L15 10"/>',
    canvas: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M7.5 9h9M7.5 12.5h9M7.5 16h5"/>',
    onit: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    open: '<path d="M8.5 6.5H20M8.5 12H20M8.5 17.5H20M4 6.5h.01M4 12h.01M4 17.5h.01"/>',
    move: '<circle cx="12" cy="12" r="4"/><circle cx="12" cy="12" r="8.5"/>',
    board: '<rect x="3.5" y="4.5" width="4.5" height="15" rx="1.5"/><rect x="9.75" y="4.5" width="4.5" height="10" rx="1.5"/><rect x="16" y="4.5" width="4.5" height="12.5" rx="1.5"/>',
    shell: '<path d="M5 7l5 5-5 5M13 17h6"/>',
    search: '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
    fold: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M9.5 4.5v15"/>',
  };

  /* ---- the head: the wordmark (a link to the chat) and, on a wide screen, the fold button ---- */
  // the name beside the logo is the signed-in account's display name (api/account, v3-menu.js hands it over through setName); the last one is kept in this browser
  // so a reload draws it at once; with none (no account source, nobody signed in) it is the bare "salamander"
  // <kept-name> (the tests run what is between these two markers in node; v3-menu.js keepName writes it: the address in `sala-v3-who`, the name under `sala-v3-name:<address>`)
  const keptNameOf = (store) => { const who = store.getItem("sala-v3-who"); return who ? store.getItem("sala-v3-name:" + who) || "" : ""; };
  // </kept-name>
  const keptName = () => { try { return keptNameOf(localStorage); } catch { return ""; } };
  const siteName = root.dataset.titleEnd ? "stackshot" : "salamander";   // by the address the page is served on (pagetitle.py)
  const brandImg = $(".brand-icon", side);
  const mark = el("a", { id: "v3-wordmark", class: "v3-wordmark", href: "./", label: root.dataset.titleEnd ? "v3.side.homeSite" : "v3.side.home" });
  const markImg = document.createElement("img");
  markImg.className = "v3-wordmark-img";
  markImg.src = brandImg ? brandImg.getAttribute("src") : "static/icons/icon-192.png";
  markImg.width = 24; markImg.height = 24; markImg.alt = "";
  const markName = el("span", { class: "v3-lbl v3-wordmark-t", raw: keptName() || siteName });
  mark.append(markImg, markName);
  // v3-menu.js (loaded before this script) keeps the name and says so with this event when the answer comes; one that came before this script ran is in the kept name
  document.addEventListener("sala-v3-name", (e) => { markName.textContent = (e.detail || "").trim() || siteName; });
  // the toggle is the first thing in the head, the logo and the name after it; the head is one row, 44 px high, in every state (v3-rail.css)
  const fold = el("button", { type: "button", id: "v3-side-fold", class: "v3-side-fold", "aria-controls": "sidebar", "aria-expanded": "true", label: "v3.side.toggle" });
  fold.append(icon(IC.fold));
  if (head) head.prepend(fold, mark); else side.prepend(fold, mark);

  /* ---- the menu's groups, top to bottom: Search and Chat, the Board group, then Sessions (this app's own views): Overview, Jobs, Machines, Usage; Machines is Advanced's and Usage the owner's
     (v3-advanced.js takes each out of the page, and puts it back, with Advanced off and on). Board (drawn only when the page has a Board link, #v3-board, SALA_BOARD_URL):
     the board's views, each a link to the board's address (the greyed ones no link): with the board on this page's origin the link is the shell's own address (/board or the board page's own path, the page in the shell's frame), else a plain link (the board is another page, with its own sign-in). Folded, only the icons show; each link keeps its
     name as aria-label (shown beside the icon: rail-tip.js); a click on one always goes where the link goes ---- */
  // a small heading over each group, drawn only when there are two (the Sessions group alone needs none: the menu is then as it was, one list at the same places)
  // the board's links: on an origin the board's pages are served on too (the page's data-origins on #v3-board: SALA_BOARD_ORIGINS and the board's own), a link is the
  // board's path on the page's own origin, so a sign-in held there is the one it meets; on any other origin (this app's own address) it keeps the configured address
  const boardEl = $("#v3-board");
  const boardOrigins = ((boardEl && boardEl.dataset.origins) || "").split(" ").filter(Boolean);
  const rel = (href) => {
    if (!href || !boardOrigins.includes(location.origin.toLowerCase())) return href;
    try { const u = new URL(href, location.href); return boardOrigins.includes(u.origin.toLowerCase()) ? u.pathname + u.search + u.hash : href; } catch { return href; }
  };
  if (boardEl && boardEl.getAttribute("href")) { boardEl.setAttribute("href", rel(boardEl.getAttribute("href"))); boardEl.dataset.at = boardEl.getAttribute("href"); }   // data-at: the address the board is at (address.js board.base reads it; the link itself may become the shell's own address below)
  // a board address as the shell's own (the board's page in the shell's frame, address.js) when the board is on this page's origin; any other board stays a plain link
  const inShell = (href) => (addr && addr.board ? addr.board.link(href) : href);
  const boardHref0 = ($("#v3-board") || document.createElement("a")).getAttribute("href") || "";
  const groupNav = (id, key) => el("nav", { id, class: "v3-screens", label: key }, ...(boardHref0 ? [el("div", { class: "v3-gh", role: "heading", "aria-level": "3", text: key })] : []));
  const screens = groupNav("v3-screens", "v3.menu.sessions");
  const top = el("nav", { id: "v3-screens-top", class: "v3-screens" });
  const SCREENS = [["chat", "ui.hdr.chat", ""], ["overview", "common.overview", "#overview"], ["agents", "ui.ov.agents", "#sessions", "plain"], ["jobs", "jobs.title", "#jobs", "plain"], ["machines", "common.machines", "#machines", "plain"], ["usage", "v3.menu.usage", "#usage"]];
  const L = {};
  // a count at the row's end: drawn only while it holds a number this page has (never a made-up one); `hot` is the accent chip of the unread and Your move counts
  const countOf = () => el("span", { class: "v3-nav-count", "aria-hidden": "true", hidden: "" });   // THE badge: every count of the rail is this one element and one style (v3-rail.css)
  const setCount = (a, n) => {
    const c = a.querySelector(".v3-nav-count");
    if (!c) return;
    const has = Number.isFinite(n) && n >= 0;
    c.hidden = !has;
    c.textContent = has ? String(n) : "";
    if (has) c.dataset.n = String(n); else delete c.dataset.n;
  };
  const rowOf = (name, key, href, id, count) => {
    const a = el("a", { class: "v3-nav", id, href, label: key }, icon(IC[name]), el("span", { class: "v3-lbl", text: key }));
    if (count) a.append(countOf());
    a.addEventListener("click", () => { if (typeof setDrawer === "function") setDrawer(false); });
    return a;
  };
  // an account that is not the owner's (data-owner="0") never has Jobs, Machines or Usage: its rows are not made, so no state of the switch, and no wait for the gate, can show them
  const notOwner = root.dataset.owner === "0";
  // an account that is not an admin (data-admin="0", the server's answer: access.py) has no Machines, Usage or Runners row: not made, the same way
  const notAdmin = root.dataset.admin === "0";
  // the Overview is the lane cards and Usage analysis: an account without the latter has no row for it, its cards being on the Agents page
  for (const [name, key, hash, count] of SCREENS) if (!((notOwner || notAdmin) && name === "overview") && !(notOwner && (name === "jobs" || name === "machines" || name === "usage")) && !(notAdmin && (name === "machines" || name === "usage"))) L[name] = rowOf(name, key, (addr && hash && addr.path(hash)) || "./", "v3-go-" + name, count);
  const links = Object.values(L);
  top.append(L.chat);
  screens.append(...links.filter((a) => a !== L.chat));
  // the Shell (the owner's only, whatever Advanced says): app.js's drawer, over the page the reader is on. The row says whether the drawer is open, as the page's own button does
  const shellRow = notOwner ? null : el("button", { type: "button", id: "v3-go-shell", class: "v3-nav", label: "common.shell" }, icon(IC.shell), el("span", { class: "v3-lbl", text: "common.shell" }));
  if (shellRow) {
    shellRow.addEventListener("click", () => { if (typeof closeDrawer === "function") closeDrawer(); setShell(true); });
    const shellBtn = $("#shell-btn");
    if (shellBtn && window.MutationObserver) {
      const say = () => shellRow.setAttribute("aria-expanded", shellBtn.getAttribute("aria-expanded") || "false");
      shellRow.setAttribute("aria-controls", "shell-drawer");
      say();
      new window.MutationObserver(say).observe(shellBtn, { attributes: true, attributeFilter: ["aria-expanded"] });
    }
    screens.append(shellRow);
  }
  const boardLink = $("#v3-board");
  const boardHref = boardLink && boardLink.getAttribute("href") ? boardLink.getAttribute("href") : "";
  // the Board group: ONE link to the open items (the board's home until that page has an address; board-open-count.js holds every address and the count), Closed at its own
  // address, Projects and Canvas greyed at first (a path of null). Each becomes a link once its address is known (askNamed below). A greyed row is a span, not a link: no href, no tab stop, aria-disabled, no hover, and a click does nothing
  const BO = window.SalaBoardOpen;
  const ADDR = BO ? BO.ADDR : { open: "/", closed: "/closed", projects: "/projects", canvas: "/canvas", audits: "/audits" };
  const BOARD = [["open", "v3.board.open", ADDR.open, true], ["done", "v3.board.done", ADDR.closed], ["projects", "app.tab.projects", null], ["canvas", "v3.board.canvas", null]];
  const boardNav = boardHref ? groupNav("v3-board-group", "v3.menu.board") : null;
  const B = {};
  const base = boardHref.replace(/\/+$/, "");
  const boardRow = (name, key, path, count) => {
    const a = rowOf(name, key, inShell(base + path), "v3-board-" + name, count);
    a.dataset.view = (addr && addr.board && addr.board.view(new URL(base + path, location.href))) || "";
    return a;
  };
  if (boardNav) {
    for (const [name, key, path, count] of BOARD) {
      if (path === null) {
        B[name] = el("span", { class: "v3-nav v3-nav-off", id: "v3-board-" + name, role: "link", "aria-disabled": "true", label: key }, icon(IC[name]), el("span", { class: "v3-lbl", text: key }));
        B[name].dataset.view = "";
        continue;
      }
      B[name] = boardRow(name, key, path, count);
    }
    boardNav.append(...Object.values(B));
  }
  /* ---- Projects and Canvas: a server that offers boards by name sends the bare /projects or /canvas home, so the row asks by the board's name, which the count feed reports.
     A feed with no name (one board, or a server from before it named it) leaves the bare address, taken only once it has answered with that page. Until then the row stays greyed ---- */
  const NAMED_ROWS = { projects: "app.tab.projects", canvas: "v3.board.canvas" };
  const bareAsked = new Set();   // the rows whose bare address has given its answer, or is being asked
  async function namedPath(name, own) {
    const bare = ADDR[name];
    if (own) return bare + "?board=" + encodeURIComponent(own);
    const url = addr && addr.board ? addr.board.at(bare) : null;
    if (!url || bareAsked.has(name)) return "";
    bareAsked.add(name);
    try {
      const r = await fetch(url, { method: "HEAD", headers: { "X-Sala-Shell": "1" }, credentials: "same-origin", cache: "no-store" });
      if (r.status === 401 || r.status >= 500) bareAsked.delete(name);   // signed out, or the board away: asked again
      return r.ok && new URL(r.url).pathname.replace(/\/+$/, "").endsWith(bare) ? bare : "";
    } catch { bareAsked.delete(name); return ""; }
  }
  function askNamed(own) {
    for (const [name, key] of Object.entries(NAMED_ROWS)) {
      if (!B[name] || B[name].hasAttribute("href")) continue;
      namedPath(name, own).then((path) => {
        if (!path || B[name].hasAttribute("href")) return;
        const row = boardRow(name, key, path);
        B[name].replaceWith(row);
        B[name] = row;
        paintScreens();
      });
    }
  }
  /* ---- Audits: the group's last row, with Advanced on and for the board's admin alone (the board's audit status answers nobody else) ---- */
  if (boardNav) B.audits = boardRow("audits", "app.tab.audits", ADDR.audits);
  let auditsYes = false, auditsKnown = false, auditsAsking = false;
  function showAudits() {
    if (!B.audits) return;
    if (!auditsYes || !root.hasAttribute("data-v3-advanced")) B.audits.remove();
    else if (!B.audits.isConnected) boardNav.append(B.audits);
  }
  function askAudits() {
    const url = B.audits && addr && addr.board ? addr.board.at("/audit/status") : null;
    if (!url || auditsKnown || auditsAsking) return;
    auditsAsking = true;
    fetch(url, { method: "HEAD", credentials: "same-origin", cache: "no-store" }).then((r) => {
      if (r.status >= 500) return;   // the board is down: no answer either way
      auditsKnown = r.status !== 401;   // signed out of the board: asked again once its count answers
      auditsYes = r.ok && !r.redirected;
      showAudits();
    }).catch(() => { /* no network: asked again later */ }).finally(() => { auditsAsking = false; });
  }
  askAudits();
  /* ---- Runners: the board's CI runners page, an entry of the Sessions group after Jobs. The board admits its admin alone, so the entry is drawn only when the board
     answers this viewer's HEAD of the page's data (the same guard; it starts no read of GitHub), and never with no board on this page's origin. The last yes is kept
     in this browser, so a reload draws the entry at once ---- */
  const RUNNERS_KEY = "sala-v3-runners";
  if (notAdmin) { try { localStorage.removeItem(RUNNERS_KEY); } catch { /* nothing kept */ } }   // a yes kept from before draws nothing
  const runners = boardNav && !notAdmin ? rowOf("runners", "v3.menu.runners", inShell(boardHref.replace(/\/+$/, "") + "/runners"), "v3-go-runners") : null;
  const runnersData = () => (runners && addr && addr.board ? addr.board.at("/runners.json") : null);
  function showRunners(yes) {
    if (!yes) runners.remove();
    else if (!runners.isConnected) (L.jobs || L.agents).after(runners);
  }
  let runnersKnown = false, runnersAsking = false;
  function askRunners() {
    const url = runnersData();
    if (!url || runnersKnown || runnersAsking) return;
    runnersAsking = true;
    fetch(url, { method: "HEAD", credentials: "same-origin" }).then((r) => {
      if (r.status >= 500) return;   // the board is down: no answer either way
      runnersKnown = r.status !== 401;   // signed out of the board: asked again once its count answers
      showRunners(r.ok);
      try { if (r.ok) localStorage.setItem(RUNNERS_KEY, "1"); else localStorage.removeItem(RUNNERS_KEY); } catch { /* not kept */ }
    }).catch(() => { /* no network: asked again later */ }).finally(() => { runnersAsking = false; });
  }
  try { if (runnersData() && localStorage.getItem(RUNNERS_KEY) === "1") showRunners(true); } catch { /* nothing kept */ }
  askRunners();
  // the number of open items waiting on the owner's move (the feed's `mine`) at the row's end, with a red dot while it is above zero; with no answer from the feed, or nothing on his move, neither
  const openDot = el("span", { id: "v3-board-open-dot", class: "v3-nav-dot", role: "img", label: "v3.board.openMove", hidden: "" });
  if (B.open) { B.open.querySelector(".v3-lbl").after(openDot); B.open.querySelector(".v3-nav-count").id = "v3-board-open-count"; }
  // a failed read is tried again a few times and then left to the next word: with a stream up no timer comes back to it
  const COUNT_RETRY_MS = [2000, 8000, 30000];
  let countTries = 0, countRetry = 0;
  function paintOpen(changed, retrying) {
    if (!B.open || !BO) return;
    clearTimeout(countRetry);
    if (retrying !== true) countTries = 0;
    BO.count(changed === true).then((c) => {
      if (c) { askRunners(); askAudits(); askNamed(c.board); }
      if (!c &&countTries < COUNT_RETRY_MS.length && window.SalaLive?.serving()) {
        clearTimeout(countRetry);
        countRetry = setTimeout(() => { if (!document.hidden) paintOpen(true, true); }, COUNT_RETRY_MS[countTries++]);
      }
      const chip = B.open.querySelector(".v3-nav-count");
      const has = !!c && c.mine > 0;
      setCount(B.open, has ? c.mine : NaN);
      openDot.hidden = !has;
      const seen = [];
      if (has) {
        chip.removeAttribute("aria-hidden"); chip.setAttribute("role", "img");
        chip.setAttribute("aria-label", I.t("v3.board.openCount", { n: c.mine }));
        chip.setAttribute("data-i18n-aria-label", "v3.board.openCount");
        chip.setAttribute("data-i18n-vars", JSON.stringify({ n: c.mine }));
        seen.push(chip.id);
      }
      if (!openDot.hidden) seen.push(openDot.id);
      if (seen.length) B.open.setAttribute("aria-describedby", seen.join(" ")); else B.open.removeAttribute("aria-describedby");
    });
  }
  if (B.open) {
    document.addEventListener("sala-board-open", paintOpen);   // board-open-count.js setFeed
    paintOpen();
    setInterval(() => { if (!document.hidden && !window.SalaLive?.serving()) paintOpen(); }, (BO ? BO.KEEP_MS : 30000));   // count() answers from its 30 s keep in between
    // the chat screen: on the stream's word, not the timer. The chat's answer moves for much that is not this count, so only its waiting items ask again
    let waits = null;
    window.SalaLive?.on("chat", (doc) => {
      const now = doc ? JSON.stringify((doc.waiting || []).map((w) => [w.id, w.rev])) : null;
      if (now !== null && now === waits) return;
      waits = now;
      paintOpen(true);
    });
    window.SalaLive?.on("config", () => paintOpen(true));   // said on every new stream: reconnected, or shown again
    document.addEventListener("visibilitychange", () => { if (!document.hidden) paintOpen(); });
  }
  /* ---- the phone's tab bar: Chat, Overview, Jobs (owners) and, when the page has a Board link (#v3-board, SALA_BOARD_URL), the Board, at the bottom of the main column (v3-rail.css
     draws it under 760 px only; the drawer then holds what the bar does not). The first two are the Sessions group's own links, kept in step by paintScreens; the Board tab
     has the bar link's address (the shell's own address for the board's page when the board is on this page's origin, and then the open one while that page is shown) ---- */
  const tabs = el("nav", { id: "v3-tabs", class: "v3-tabs", label: "v3.rail.tabs" });
  const tabOf = (key, name, href) => el("a", { class: "v3-tab", id: "v3-tab-" + name, href }, icon(IC[name]), el("span", { class: "v3-tab-t", text: key }));
  const tabChat = tabOf("ui.hdr.chat", "chat", L.chat.getAttribute("href"));
  const tabOvw = L.overview ? tabOf("common.overview", "overview", L.overview.getAttribute("href")) : tabOf("ui.ov.agents", "agents", L.agents.getAttribute("href"));
  const tabJobs = L.jobs ? tabOf("jobs.tab", "jobs", L.jobs.getAttribute("href")) : null;   // the recurring jobs' page; owners only, as its row is
  tabs.append(tabChat, tabOvw);
  if (tabJobs) tabs.append(tabJobs);
  if (boardLink && boardLink.getAttribute("href")) tabs.append(tabOf("v3.bar.board", "board", inShell(boardLink.getAttribute("href"))));
  if (boardLink && boardLink.dataset.at) boardLink.setAttribute("href", inShell(boardLink.dataset.at));
  const tabCount = el("span", { id: "v3-tab-unread", class: "v3-nav-count", hidden: "", "aria-hidden": "true" });
  tabChat.append(tabCount);
  const mainCol = $("#main");
  if (mainCol) mainCol.append(tabs);
  // Search on a phone is the drawer's own search box (the bar has no icon for it)

  // the icon rail's entry that needs room: it opens the sidebar for this page (the saved choice stays)
  const searchIc = el("button", { type: "button", id: "v3-nav-search", class: "v3-nav v3-nav-folded", label: "common.search" }, icon(IC.search));
  top.prepend(searchIc);
  const searchSec = $("#v3-sec-search");

  /* ---- the Chat entry's ONE number, and the phone's drawer's way to the chat strip's two lists (the strip has no tabs on a phone). The number sits on a button over the
     Chat entry's right end (a 44 px target of its own, on every width: v3-rail.css); a press closes the drawer and opens the On it list in the strip (app.js chatOpenList).
     "Your move" is a row of its own only where the bar has no Board tab (the Board is the Your move list's home; with no Board address a phone would have no way to it).
     app.js paints them with each read of the strip (SalaV3Waits.paint); drawn while a chat session is set ---- */
  const hasBoardTab = !!(boardLink && boardLink.getAttribute("href"));
  const onitCount = el("span", { class: "v3-nav-count", "aria-hidden": "true", raw: "0" });
  const onitRow = { b: el("button", { type: "button", id: "v3-nav-onit", class: "v3-onit-tap", hidden: "" }, onitCount), count: onitCount };
  top.append(onitRow.b);
  let waitRows = [], waitLoose, waitFront = null;
  // The count of ANSWERS that wait, worked out here and nowhere else: those of every row the band draws (a topic's row holds several), and the front agent's unread replies no
  // row stands for (`loose`, api/chat unreadLoose: never more than what is unread now, so an opened chat adds none). A server that cannot tell them apart sends no
  // `loose`: the larger of the two is taken, which counts no reply twice. With Advanced on or off.
  // the answers one row holds: a topic's row (`topic`, promiserows.py) lists each in `reqs`, two of which may stand for one answer
  const answersOf = (row) => (row.topic ? new Set(row.reqs.map((q) => q.answer || q.answer_mid || q.id)).size : 1);
  function chatAnswers(rows, loose, unread) {
    const inRows = rows.reduce((sum, row) => sum + answersOf(row), 0);
    return loose === undefined ? Math.max(inRows, unread) : inRows + Math.min(loose, unread);
  }
  function paintChatCount() {
    let unread = 0;
    try { unread = waitFront ? unreadOf(waitFront) : 0; } catch { unread = 0; }
    const n = chatAnswers(waitRows, waitLoose, unread);
    const shown = n > 9 ? "9+" : String(n);
    onitCount.hidden = tabCount.hidden = !(n > 0);
    onitCount.textContent = tabCount.textContent = shown;
    onitRow.b.setAttribute("aria-label", n > 0 ? I.t("v3.side.chatWaiting", { n }) : I.t("v3.side.onit"));
    if (n > 0) { onitRow.b.setAttribute("data-i18n-aria-label", "v3.side.chatWaiting"); onitRow.b.setAttribute("data-i18n-vars", JSON.stringify({ n })); }
    else onitRow.b.removeAttribute("data-i18n-aria-label");
    if (n > 0) L.chat.setAttribute("aria-describedby", onitRow.b.id); else L.chat.removeAttribute("aria-describedby");   // the link's own name stays "Chat"
    // the tab's own name carries the count (the chip is aria-hidden): "Chat, 4 waiting in chat"
    if (n > 0) tabChat.setAttribute("aria-label", I.t("ui.hdr.chat") + ", " + I.t("v3.side.chatWaiting", { n })); else tabChat.removeAttribute("aria-label");
  }
  const moveName = el("span", { class: "v3-lbl", text: "chat.group" });
  const moveCount = el("span", { class: "v3-nav-count", "aria-hidden": "true", raw: "0" });
  const moveRow = { b: el("button", { type: "button", id: "v3-nav-move", class: "v3-nav" }, icon(IC.move), moveName, moveCount), count: moveCount };
  const waits = el("nav", { id: "v3-waits", class: "v3-screens", label: "chat.onit.tabs", hidden: "" });
  if (!hasBoardTab) waits.append(moveRow.b);
  // top to bottom: the head, the search box, Chat (folded: the search icon, Chat), the Board group (when there is one), the Sessions group, (a phone) the strip's rows, the foot
  // these scroll as one when the window is short (the head and the foot stay), so the foot is never squeezed to nothing
  const menuScroll = el("div", { id: "v3-side-scroll", class: "v3-side-scroll" }, ...(searchSec ? [searchSec] : []), top, ...(boardNav ? [boardNav] : []), screens, waits);
  if (head) head.after(menuScroll); else side.prepend(menuScroll);
  for (const [row, key] of [[onitRow, "onit"], [moveRow, "move"]]) {
    row.b.addEventListener("click", () => {
      if (typeof closeDrawer === "function") closeDrawer();
      // after this click has reached the document: a press outside the strip shuts an open list (app.js shouldCloseStrip), and this one must not
      setTimeout(() => { if (typeof chatOpenList === "function") chatOpenList(key); }, 0);
    });
  }
  window.SalaV3Waits = {
    // on: a chat session is set (the strip is drawn); n: the Your move count; rows: the rows of the band; loose: the unread replies no row stands for; group: the Your
    // move list's name (the group's, as the tab said it)
    paint({ on, n, rows, loose, group }) {
      waitRows = on && rows ? rows : [];
      waitLoose = loose;
      paintChatCount();
      waits.hidden = !on || hasBoardTab;
      onitRow.b.hidden = !on;
      moveRow.count.textContent = String(n);
      if (group) { moveName.textContent = group; moveName.removeAttribute("data-i18n"); }
      moveRow.b.setAttribute("aria-label", moveName.textContent + ", " + n);
    },
  };

  /* ---- the fold: "open" (260 px) or "folded" (56 px, icons) on a wide screen; a phone has the drawer. The saved choice is this browser's (localStorage, like the
     theme); with none, open from 1100 px and folded below (shared.js savedSide). `forced`: the icon rail opened for this page only ---- */
  const wideMq = window.matchMedia(SIDE_WIDE);
  let forced = false;
  const sideState = () => (forced ? "open" : savedSide());   // shared.js
  const narrowNow = () => window.matchMedia("(max-width: 760px)").matches;
  // the toggle says whether the sidebar is open: on a wide screen the docked one, on a phone the drawer
  function syncFold() {
    fold.setAttribute("aria-expanded", String(narrowNow() ? document.body.classList.contains("side-open") : sideState() === "open"));
  }
  function applySide() {
    root.setAttribute("data-v3-side", sideState());
    syncFold();
  }
  fold.addEventListener("click", () => {
    if (narrowNow()) { if (typeof closeDrawer === "function") closeDrawer(); return; }   // a phone: the toggle is at the drawer's top left, where the bar's button is, so it closes the drawer
    const next = sideState() === "open" ? "folded" : "open";
    forced = false;
    try { localStorage.setItem(SIDE_KEY, next); } catch { /* not kept; it still applies to this page */ }
    applySide();
  });
  // the sidebar shows its search box: a phone opens the drawer, a folded rail opens for this page
  function showSearch() {
    if (narrowNow()) { if (typeof openDrawer === "function" && !document.body.classList.contains("side-open")) openDrawer(); return; }
    if (sideState() === "folded") { forced = true; applySide(); }
  }
  searchIc.addEventListener("click", () => { showSearch(); const q = $("#side-q"); if (q) q.focus({ preventScroll: true }); });
  if (wideMq.addEventListener) wideMq.addEventListener("change", applySide);
  applySide();
  // the folded rail's icons say their names on hover and focus; a phone's drawer has them written out
  SalaRailTip(side, "#v3-side-fold, .v3-nav, #v3-acc-row", () => !narrowNow() && sideState() === "folded");

  // the open Screen, and where Chat goes: the chat session's own view (#chat); with none named, the root, which the address opens as the chat
  function paintScreens() {
    let chat = false;
    // ahead of api/chat's answer the page's own word counts: the root would load the page anew, and a phone reopens the view it was last on there
    try { chat = !!(chatView.data ? chatView.data.session : chatSessionName()); } catch { /* the page's state is not there yet */ }
    const chatHref = (chat && addr && addr.path("#chat")) || "./";   // never path(""): with data-pages that is "/", the front server's own
    L.chat.setAttribute("href", chatHref);
    tabChat.setAttribute("href", chatHref);
    mark.setAttribute("href", chatHref);
    const here = addr ? addr.here() : "";
    const on = here === "" || here === "#chat" || here.startsWith("#s=") ? "chat" : here === "#overview" ? "overview" : here === "#sessions" ? "agents" : here === "#jobs" || here.startsWith("#job=") ? "jobs" : ["#machines", "#usage"].includes(here) ? here.slice(1) : "";
    for (const a of links) { if (a.id === "v3-go-" + on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); }
    for (const a of Object.values(B)) { if (a.dataset.view && a.dataset.view === here) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); }
    // the runners page is a board page with an entry of its own: it marks Runners, never the Board
    const atRunners = !!(addr && addr.board && addr.board.runners(here));
    if (runners) { if (atRunners) runners.setAttribute("aria-current", "page"); else runners.removeAttribute("aria-current"); }
    const tabBoard = tabs.querySelector("#v3-tab-board");
    if (tabBoard) { if (here.startsWith("#board=") && !atRunners) tabBoard.setAttribute("aria-current", "page"); else tabBoard.removeAttribute("aria-current"); }
    for (const a of [tabChat, tabOvw, tabJobs].filter(Boolean)) { if (a.id === "v3-tab-" + on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); }
  }
  mark.addEventListener("click", () => { if (typeof setDrawer === "function") setDrawer(false); });
  window.addEventListener("popstate", paintScreens);
  window.addEventListener("hashchange", paintScreens);

  // the bar: the button that opens the drawer (a phone), and the label that names the open session when it is not the front agent
  const openBtn = el("button", { type: "button", id: "v3-rail-open", class: "v3-rail-open", "aria-controls": "sidebar", "aria-expanded": "false", label: "v3.rail.open" });
  const burger = toggle && $("svg", toggle);
  if (burger) openBtn.append(burger.cloneNode(true));
  bar.prepend(openBtn);
  openBtn.addEventListener("click", () => { if (typeof openDrawer === "function") openDrawer(); });
  const who = el("div", { id: "v3-rail-who", class: "v3-rail-who", hidden: "" });
  const slot = $("#v3-bar-strip");
  if (slot) slot.after(who); else bar.append(who);

  // the session's pill, floating at the top centre of a phone (v3-rail.css; a wide screen does not draw it): an avatar and the name of the open session. The avatar is the session's
  // picture (v3-names.js SalaAvatar, by its name), else a circle with the name's first letter, on a colour taken from a hash of the key the page holds for the session (app.js sessKey: stable through a rename). A press
  // opens the ⋯ menu (the session's facts), where that button is drawn (Advanced); with it not drawn the pill is a label and does nothing. Over the chat session's face lies a button of its own that opens its profile sheet (v3-profile.js). app.js updateHeader calls `pill`
  const pillBtn = document.createElement("button"), pillFace = document.createElement("span"), pillName = document.createElement("span");
  pillBtn.id = "v3-pill"; pillBtn.className = "v3-pill"; pillBtn.type = "button"; pillBtn.hidden = true; pillBtn.setAttribute("aria-haspopup", "true");
  pillFace.className = "v3-pill-face"; pillFace.setAttribute("aria-hidden", "true"); pillName.className = "v3-pill-name";
  pillBtn.append(pillFace, pillName);
  const pillBox = document.createElement("div"), faceBtn = document.createElement("button");   // the pill and, beside it in the tree, the face's button
  pillBox.id = "v3-pill-box"; faceBtn.id = "v3-pill-face-btn"; faceBtn.type = "button"; faceBtn.hidden = true;
  pillBox.append(faceBtn, pillBtn);
  bar.append(pillBox);
  const moreBtn = $("#top-menu-btn");
  // read from the attributes, not from getComputedStyle: a style read here, while the page is still starting, held the first frames back in a phone-sized browser
  const moreShown = () => !!moreBtn && !moreBtn.hidden && document.documentElement.hasAttribute("data-v3-advanced");
  pillBtn.addEventListener("click", (e) => {
    e.stopPropagation();   // the page closes the menu on a press outside it; this one opens it through the ⋯ button's own handler
    if (moreShown()) moreBtn.click();
  });
  // FNV-1a over the key's UTF-16 units: the same key is the same number in every browser
  const hueOf = (key) => { let h = 0x811c9dc5; const k = String(key); for (let i = 0; i < k.length; i++) { h ^= k.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; } return (h >>> 0) % 360; };
  function pill(key, label, session) {
    const text = String(label || "").trim();
    pillBtn.hidden = !text;
    if (!text) { faceBtn.hidden = true; return; }
    SalaAvatar(pillFace, session || "", (Array.from(text)[0] || "?").toUpperCase());
    if (window.SalaV3Profile) SalaV3Profile.mark(faceBtn, session || "");   // the chat session's face opens its profile sheet
    pillFace.style.setProperty("--v3-hue", String(hueOf(key || text)));
    if (pillName.textContent !== text) pillName.textContent = text;
  }
  new MutationObserver(() => { openBtn.setAttribute("aria-expanded", String(document.body.classList.contains("side-open"))); syncFold(); })
    .observe(document.body, { attributes: true, attributeFilter: ["class"] });
  window.matchMedia("(max-width: 760px)").addEventListener("change", syncFold);

  function paint() {
    let sessions = [], chat = null, selected = null, on = false, plain = false;
    try {
      sessions = [...state.byName.values()];
      selected = state.selected || null;
      on = !!state.prefs && state.prefs.v3Advanced === true;
      // ahead of api/chat's answer the chat session is the one the page was served with, so it is not read as another session
      chat = chatView.data ? (chatView.data.configured ? chatView.data : null) : { configured: true, session: chatSessionName() };
      const front = chat && sessions.find((s) => s.name === chat.session);
      plain = !!front && front.name === selected && !inChatView(front);   // the chat session is open as a plain session view (#s=<name>)
    } catch { /* the page's state is not there yet: nothing to draw */ }
    const m = railModel(sessions, chat, selected, on, plain);
    root.toggleAttribute("data-v3-advanced", m.on);
    showAudits();
    root.toggleAttribute("data-advanced", m.other);
    who.hidden = !m.other;
    who.textContent = m.other ? selected : "";
    waitFront = m.front;
    paintChatCount();
    paintScreens();
    if (window.SalaV3Menu) SalaV3Menu.refresh();
  }

  // the switch in the menu changed (v3-menu.js saves it with savePrefs, which sets the page's copy at once): what it gates comes or goes now
  document.addEventListener("change", (e) => { if (e.target && e.target.id === "v3-advanced") paint(); });
  // a count the Machines panel has read (machines.js calls this after a load that holds one); the row draws no count until then
  const count = (name, n) => { if (L[name]) setCount(L[name], n); };
  window.SalaV3Rail = { paint, railModel, showSearch, count, rel, pill, hueOf };
  try { if (typeof state !== "undefined" && state.current) pill(sessKey(state.current), ($("#title .name") || {}).textContent, state.current.name); } catch { /* no session is open yet: app.js updateHeader draws the pill when one is */ }
})();
