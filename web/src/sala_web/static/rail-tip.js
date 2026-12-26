"use strict";
/* The name of an icon-only entry of the left menu, shown beside it on a mouse's hover and on keyboard focus: the sidebar's folded rail (v3-rail.js) and the terminal
   page's rail (terminal.html). One element in the body, fixed, so no overflow of the narrow rail clips it. It shows the name the entry already has for a screen
   reader (in the page's language), so it is hidden from one. `on()`, when given, says whether the rail is icons only right now. */
window.SalaRailTip = function (rail, selector, on) {
  const tip = document.createElement("div");
  tip.id = "v3-rail-tip";
  tip.setAttribute("aria-hidden", "true");
  tip.hidden = true;
  document.body.append(tip);
  let at = null;
  const hide = () => { at = null; tip.hidden = true; };
  const show = (entry) => {
    const lbl = entry.querySelector(".v3-lbl");
    const name = (lbl && lbl.textContent) || entry.getAttribute("aria-label");
    // an entry whose popup is open (the account row) has that beside it
    if (!name || entry.getAttribute("aria-expanded") === "true" || (on && !on())) return hide();
    at = entry;
    tip.textContent = name;
    tip.hidden = false;
    const r = entry.getBoundingClientRect();
    tip.style.left = r.right + 8 + "px";
    tip.style.top = r.top + (r.height - tip.offsetHeight) / 2 + "px";
  };
  const entryOf = (e) => e.target.closest(selector);
  rail.addEventListener("pointerover", (e) => { const t = e.pointerType !== "touch" && entryOf(e); if (t) show(t); });
  rail.addEventListener("pointerout", (e) => { if (at && !at.contains(e.relatedTarget)) hide(); });
  rail.addEventListener("focusin", (e) => { const t = entryOf(e); if (t && t.matches(":focus-visible")) show(t); });
  rail.addEventListener("focusout", hide);
  rail.addEventListener("click", hide);
  rail.addEventListener("scroll", () => { if (at) show(at); }, true);   // tabbing to an entry out of view scrolls the rail under its name
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") hide(); });
  window.addEventListener("resize", hide);
};
// the terminal page's rail is fixed HTML and icons only at every width (terminal.html)
if (document.getElementById("term-rail")) window.SalaRailTip(document.getElementById("term-rail"), "a");
