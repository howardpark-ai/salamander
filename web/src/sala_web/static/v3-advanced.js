"use strict";
/* The /v3 page's advanced gate. The server puts this script in the page at /v3 only (index.html, <!--v3-->); the old page never loads it.

   What the page shows only with Advanced on (the saved setting v3Advanced, switched in the menu: v3-menu.js) is one table, GATE below: a row names a piece of the
   page (an element, by selector) or a view (by the form of its address) and says when it is shown. It is the design's Keep / Advanced / Drop table as data:

     when "advanced"   shown with Advanced on, absent with it off
     when "never"      no state shows it (the New session page and its quick form: no new session on /v3)

   Absent is not in the page: with Advanced off the element is taken out of the document (`replaceWith` a comment that holds its place) and is put back, the same
   node, when the switch goes on; nothing is hidden by a style or a zero size, and nothing is cloned, so every handler the page wired stays on it. A view in the table
   with its state off is not drawn: app.js's `route` asks `SalaV3Advanced.route(view)` first and, when the answer is an address, writes that address over the one it
   was given (the chat's, as `/chat` redirects to it today) and draws that. No other condition in the page gates one of these: a new row is a new line of the table.

   Taken out and put in again only from `route` (the page's first draw comes after its prefs are read, so a reload with Advanced on never shows the gated pieces out)
   and when the switch changes. Loaded before app.js, which it reads when it is used, never at load: app.js caches some of these elements by id when it starts, and a
   cached node stays good while it is out of the page.

   Besides the gate this script adds three things the table names or the Overview needs:
     the Fleet tools group in the menu   Schedules, Machines, Usage analysis and Shell, the entries of what the table brings back
     the fleet line on the Overview      one line, drawn from the rows the Overview already loads for its own table (sessions.js hands them over: no request)
     the search scope                    the Search page's request carries `scope=all` (search.py: background agents' messages are in it)

   The Chat / Terminal switch, the session's facts and the Shell button are the page's own elements, and the Shell button is moved into the Fleet tools group with
   `append`: the header, where it lives, is not drawn on /v3. */
(function () {
  const root = document.documentElement;
  if (root.dataset.ui !== "v3" || typeof SalaI18n === "undefined") return;
  const I = SalaI18n;

  // <gate-table> (the tests run what is between these two markers in node)
  // kind "element": `at` is a selector, `into` (optional) the selector of the element it is put in when it is shown (else it goes back where it was)
  // kind "view":    `at` is a pattern for the view form of an address (address.js: "#schedules", "#lane=api", "#s=<name>", ...)
  const GATE = [
    { name: "terminal-tab", kind: "element", at: "#menu-view .tabs", when: "advanced" },
    { name: "session-facts", kind: "element", at: "#menu-session", when: "advanced" },
    { name: "fleet-tools", kind: "element", at: "#v3-sec-fleet", when: "advanced" },
    { name: "shell-button", kind: "element", at: "#shell-btn", into: "#v3-shell-row", when: "advanced" },
    { name: "shell-drawer", kind: "element", at: "#shell-drawer", when: "advanced" },
    { name: "pages-row", kind: "element", at: "#v3-go-pages", when: "advanced" },
    { name: "overview-tabs", kind: "element", at: "#overview-pane .ov-bar", when: "advanced" },
    { name: "agents-table", kind: "element", at: "#ov-agents", when: "advanced" },
    { name: "schedules-panel", kind: "element", at: "#ov-schedules", when: "advanced" },
    { name: "machines-panel", kind: "element", at: "#ov-machines", when: "advanced" },
    { name: "usage-panel", kind: "element", at: "#ov-usage", when: "advanced" },
    { name: "schedules-view", kind: "view", at: "^#schedules$", when: "advanced" },
    { name: "machines-view", kind: "view", at: "^#machines$", when: "advanced" },
    { name: "usage-view", kind: "view", at: "^#usage$", when: "advanced" },
    { name: "lane-view", kind: "view", at: "^#lane=", when: "advanced" },
    { name: "new-view", kind: "view", at: "^#new$", when: "never" },
    { name: "side-view", kind: "view", at: "^#side=", when: "never" },
  ];
  // is a row shown, given the switch
  const shown = (row, on) => row.when === "advanced" && on === true;
  // the first view row an address falls under and is not shown: its row, or null
  const closed = (view, on) => GATE.find((r) => r.kind === "view" && new RegExp(r.at).test(view) && !shown(r, on)) || null;
  // </gate-table>

  // <leave-closed> (the tests run what is between these two markers in node)
  // what the page still shows of a piece the gate took out: the Terminal tab (back to the chat, by the page's own setTab) and the Shell drawer's room
  // (setShell, not asked to forget the saved choice: with Advanced on again the drawer is what the reader left it)
  function leaveClosed(now) {
    const open = (name) => shown(GATE.find((r) => r.name === name), now);
    if (!open("terminal-tab") && state.tab === "terminal") setTab("chat");
    if (!open("shell-drawer") && shell.open) setShell(false, false);
  }
  // </leave-closed>

  const $ = (s, r = document) => r.querySelector(s);
  function el(tag, props, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (k === "class") n.className = v;
      else if (k === "text") { n.textContent = I.t(v); n.setAttribute("data-i18n", v); }
      else n.setAttribute(k, v);
    }
    n.append(...kids);
    return n;
  }

  const on = () => { try { return state.prefs.v3Advanced === true; } catch { return false; } };

  /* ---- the Fleet tools group in the menu: put in the page now, so the gate takes it out like the rest ---- */
  const addr = window.SalaAddress;
  const link = (id, key, view) => {
    const a = el("a", { class: "v3-row v3-link", id, href: addr ? addr.path(view) || "v3" : "v3", text: key });
    a.addEventListener("click", () => { if (typeof setTopMenu === "function") setTopMenu(false); });
    return a;
  };
  const menu = $("#top-tools"), after = $("#v3-sec-advanced");
  if (menu && after) {
    const h = el("h3", { class: "menu-head", id: "v3-h-fleet", text: "v3.adv.fleetTools" });
    after.after(el("section", { class: "menu-sec v3-sec", id: "v3-sec-fleet", "aria-labelledby": h.id }, h,
      link("v3-go-schedules", "ui.ov.schedules", "#schedules"), link("v3-go-machines", "common.machines", "#machines"), link("v3-go-usage", "ui.ov.usage", "#usage"),
      el("div", { class: "v3-row v3-shell", id: "v3-shell-row" })));
  }

  /* ---- the fleet line on the Overview ---- */
  const line = el("p", { id: "v3-fleet", class: "sp-note", role: "status", hidden: "" });
  const head = $("#overview-pane .sp-head");
  if (head) head.after(line);

  // what the rows say: how many wait for the reader (the page's own status "needs input"), and the line's words for it
  function fleet(rows) {
    if (!Array.isArray(rows)) return;
    const n = rows.filter((r) => r && r.status === "needs input").length, key = n ? "v3.fleet.blocked" : "v3.fleet.normal";
    line.textContent = I.t(key, { n });
    line.setAttribute("data-i18n", key);
    line.setAttribute("data-i18n-vars", JSON.stringify({ n }));
    line.hidden = false;
  }

  /* ---- the gate ---- */
  const held = new Map();   // name -> { node, mark }: the element, and the comment that holds its place while it is out of the page
  function keep(row) {
    let h = held.get(row.name);
    if (!h) {
      const node = $(row.at);
      if (!node) return null;
      h = { node, mark: document.createComment("v3-advanced: " + row.name) };
      held.set(row.name, h);
    }
    return h;
  }
  let applied = null;   // the switch the page is in step with
  function sync() {
    const now = on();
    if (now === applied) return;
    const first = applied === null;
    applied = now;
    leaveClosed(now);   // before the pieces go: the drawer closes with its own buttons in the page
    for (const row of GATE) {
      if (row.kind !== "element") continue;
      const h = keep(row), into = row.into && $(row.into);
      if (!h) continue;
      if (shown(row, now)) {
        if (into) { if (h.node.parentElement !== into) { into.append(h.node); I.apply(h.node); } }
        else if (!h.node.isConnected && h.mark.isConnected) { h.mark.replaceWith(h.node); I.apply(h.node); }   // a language change while it was out of the page did not reach it
      } else if (h.node.isConnected) {
        if (row.into) h.node.remove(); else h.node.replaceWith(h.mark);
      }
    }
    if (first) return;
    if (typeof overview !== "undefined") { overview.redraw(); overview.recards(); }   // the table was not drawn while it was out; a lane card has its page's link only with Advanced on
  }

  // the address a closed view is sent to: the chat session's own view, else the Overview (always shown)
  function chatAddress() {
    try { if (chatView.data && chatView.data.session) return "#s=" + encodeURIComponent(chatView.data.session); } catch { /* not read yet */ }
    return "#sessions";
  }
  // app.js route(): the pieces of the page in step with the switch, then null to draw `view`, or the address to draw in its place
  function route(view) {
    sync();
    return closed(view, on()) ? chatAddress() : null;
  }

  // the switch in the menu changed (v3-menu.js saves it with savePrefs, which sets the page's copy at once): the page follows now, and leaves a view that closed
  document.addEventListener("change", (e) => {
    if (!e.target || e.target.id !== "v3-advanced") return;
    sync();
    if (closed(window.SalaAddress.here(), on())) window.route();   // app.js: draws what route() above answers
  });

  // the Search page asks with the scope that holds background agents' messages too (search.py); the old page's request has none
  const real = window.fetch.bind(window);
  window.fetch = function (input, init) {
    if (typeof input === "string" && /(?:^|\/)api\/search\?/.test(input) && !/[?&]scope=/.test(input)) input += "&scope=all";
    return real(input, init);
  };

  window.SalaV3Advanced = { route, fleet, daily: () => !on(), gate: GATE };
})();
