"use strict";
/* The key to the session dots, behind a "?" on the Agents tab's Group by bar (index.html #ag-legend). It opens on a click or a tap (v3-menu.js tipButton). */
(function () {
  const root = document.documentElement;
  if (root.dataset.ui !== "v3" || typeof SalaI18n === "undefined") return;
  const I = SalaI18n;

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

  // every class a session's row can give its dot ("" is a status the page does not know)
  const DOTS = [["busy", "v3.dots.working"], ["idle", "v3.dots.idle"], ["waiting", "v3.dots.waiting"], ["shell", "v3.dots.shell"], ["sleeping", "v3.dots.sleeping"], ["", "v3.dots.unknown"]];
  const legend = () => el("ul", { class: "v3-legend" }, ...DOTS.map(([cls, key]) =>
    el("li", {}, el("span", { class: ("dot " + cls).trim(), "aria-hidden": "true" }), el("span", { text: key }))));
  const host = document.getElementById("ag-legend");
  if (!host || !window.SalaV3Menu) return;
  const b = window.SalaV3Menu.tipButton("v3.dots.legend", legend);
  b.setAttribute("aria-label", I.t("v3.dots.legend"));
  b.setAttribute("data-i18n-aria-label", "v3.dots.legend");
  host.append(b);
})();
