"use strict";
/* The Session list of the page (index.html #list-pane, the address /list; Advanced > Fleet tools, the owner's only: v3-advanced.js gates the view).

   What the rail does not list: every session, by project, with three toggles (Show all sessions: the background
   agents and the Slack agents; Show sleeping sessions; Unread only). The toggles are the page's own prefs (showAll, showSleeping, unreadOnly), kept in the
   saved prefs. A row is a link to the session (the page's own link handler opens it). Nothing here loads: the rows
   are drawn from state.byName's groups, the list the rail draws from, by app.js's visibleSessions, and drawn again each time renderSidebar runs while the view is open.
   No project fold, no drag, no fork menu: the list is a plain list.

   The server marks the page of an account that is not the owner (data-owner="0") and reads its Advanced switch as off, so the gate closes the view for it; this
   script is no gate of its own. */
(function () {
  const root = document.documentElement;
  if (root.dataset.ui !== "v3" || typeof SalaI18n === "undefined") return;
  const pane = document.getElementById("list-pane"), rows = document.getElementById("list-rows");
  if (!pane || !rows) return;
  const I = SalaI18n;
  const ROLE_WORDS = { front: "app.list.roleFront", back: "app.list.roleBack" };
  const TOGGLES = [["list-show-all", "showAll", "#show-back"], ["list-show-sleeping", "showSleeping", "#show-sleeping"], ["list-unread-only", "unreadOnly", null]];

  function el(tag, props, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (k === "class") n.className = v;
      else if (k === "text") { n.textContent = I.t(v); n.setAttribute("data-i18n", v); }
      else if (k === "raw") n.textContent = v;
      else n.setAttribute(k, v);
    }
    n.append(...kids);
    return n;
  }
  const href = (name) => (window.SalaAddress ? window.SalaAddress.path("#s=" + encodeURIComponent(name)) : null) || "s/" + encodeURIComponent(name);

  function row(s) {
    const asleep = s.sleeping !== undefined;
    const a = el("a", { class: "v3-list-row" + (asleep ? " v3-list-asleep" : ""), href: href(s.name), "data-key": s.name },
      el("span", { class: "dot " + (asleep ? "sleeping" : dotClass(s.status)), "aria-hidden": "true" }),
      el("span", { class: "v3-list-name", raw: s.name }));
    if (s.role) a.append(el("span", { class: "v3-list-role", ...(ROLE_WORDS[s.role] ? { text: ROLE_WORDS[s.role] } : { raw: s.role }) }));
    return a;
  }

  // the key to the dots, behind a "?": every class a list row or an Overview row can give one ("" is a status the page does not know)
  const DOTS = [["busy", "v3.dots.working"], ["idle", "v3.dots.idle"], ["waiting", "v3.dots.waiting"], ["shell", "v3.dots.shell"], ["sleeping", "v3.dots.sleeping"], ["", "v3.dots.unknown"]];
  const legend = () => el("ul", { class: "v3-legend" }, ...DOTS.map(([cls, key]) =>
    el("li", {}, el("span", { class: ("dot " + cls).trim(), "aria-hidden": "true" }), el("span", { text: key }))));
  for (const id of ["list-legend", "ag-legend"]) {   // the Session list's title row and the Overview's Group by bar
    const host = document.getElementById(id);
    if (!host || !window.SalaV3Menu) continue;
    const b = window.SalaV3Menu.tipButton("v3.dots.legend", legend);
    b.setAttribute("aria-label", I.t("v3.dots.legend"));
    b.setAttribute("data-i18n-aria-label", "v3.dots.legend");
    host.append(b);
  }

  function paint() {
    if (!document.body.classList.contains("list-open")) return;
    for (const [id, pref] of TOGGLES) {
      const box = document.getElementById(id);
      if (box && box !== document.activeElement) box.checked = !!state.prefs[pref];
    }
    const out = [];
    for (const sc of orderedScopes()) {
      for (const g of orderedGroups(sc)) {
        const shown = visibleSessions(g, state.prefs, true);
        if (!shown.length) continue;
        const title = sc.flat ? tl("app.scope.noProject") : sc.title && sc.title !== g.title ? sc.title + " / " + g.title : g.title;
        out.push(el("section", { class: "v3-list-group" }, el("h3", { class: "v3-list-head", raw: title }), ...shown.map(row)));
      }
    }
    if (!out.length) out.push(el("p", { class: "v3-list-empty", role: "status", text: state.prefs.unreadOnly ? "app.unread.none" : "app.sess.none" }));
    rows.replaceChildren(...out);
  }

  for (const [id, pref, old] of TOGGLES) {
    const box = document.getElementById(id);
    if (!box) continue;
    box.addEventListener("change", () => {
      savePrefs({ [pref]: box.checked });
      const o = old && document.querySelector(old);
      if (o) o.checked = box.checked;   // the sidebar markup's own box (not drawn) stays in step
      renderSidebar();
    });
  }

  window.SalaV3List = { paint };
})();
