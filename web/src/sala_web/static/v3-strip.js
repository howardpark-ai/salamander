"use strict";
/* The page's strip rows. The server puts this script in the page (index.html, <!--v3-->).

   The rows of the two lists (Your move, On it) are drawn by app.js (chatWaitRow, chatBackRow; the
   first list through chatanswer.js, which keeps the rows that hold an answer frame and never moves the frame). They are not drawn again here: this
   script settles each row after it is drawn, in place, so every row has the same shape and its title is a button:

     li.wait-row
       .wait-line
         .wait-subj     the item's number (.wait-id), the title (a button, or plain text for a line with no board item), the "new" tag
         .v3-facts      how long ago (.v3-ago); empty when the row has no time
         ...            what the row already had (the answer frame's word and arrow)

   The title was a link that opened the board's page in a new tab; it is a `button.wait-link.v3-title` with the same words. Pressing it (a tap, Enter or
   Space) raises `v3:open-item` on the button, which bubbles to the document: detail { key, id, url, title }, `key` the item's number as digits (what
   api/v3/item/<key> reads; "" when the id holds none), `ref` the reference as written for an item of another board (api/v3/item/<key>?ref=; "" for the page's own board), `id` the label as the board wrote it, `url` the link the title had. Nothing else answers it
   yet; until a later stage does, a press does nothing, and no window is opened. The answer frame of a row is opened by the row's own arrow, as before.

   No owner's name is drawn per row: every row of the panel is the open session's, so the name would say the same on each. How long ago is the line's own time: when a line of the second list was set;
   the rows of the first list carry no time in what the server sends, so theirs is empty. A row of the second list's own
   since text is drawn by app.js and kept in the page; v3-strip.css shows this script's text in its place, in the same tone.

   The pass runs after a change of the strip's markup (a microtask, so no frame shows a row half settled) and is the same when run twice: it writes
   only what differs, so it ends on its own. */
(function () {
  const strip = document.getElementById("chat-strip-wait");
  if (!strip) return;
  let scheduled = 0;

  const digits = (id, url) => {
    const m = /(\d+)$/.exec(id) || (url ? /(\d+)\/?$/.exec(String(url).split(/[?#]/)[0]) : null);
    return m ? m[1] : "";
  };

  // the link of a title becomes a button of the same words
  function button(link, subj) {
    const idNode = subj.querySelector(":scope > .wait-id");
    const id = idNode ? idNode.textContent : (subj.closest(".wait-row") || {dataset: {}}).dataset.itemId || link.textContent;   // a row with no subject shows the id as its title; one whose text names the id draws no label
    const b = document.createElement("button");
    b.type = "button";
    b.className = "wait-link v3-title";
    b.textContent = link.textContent;
    b.dataset.id = id;
    b.dataset.key = digits(id, link.getAttribute("href"));
    b.dataset.url = link.getAttribute("href") || "";
    const ref = subj.closest(".wait-row") ? subj.closest(".wait-row").dataset.ref : "";   // set by app.js for an item of another board
    if (ref) { b.dataset.ref = ref; if (subj.closest(".wait-row").dataset.home) b.dataset.home = "1"; }
    // the label in place, and the attributes that word it again on a language change
    for (const [k, v] of Object.entries(SalaI18n.attrs("v3.strip.open", { title: link.textContent }, "aria-label"))) b.setAttribute(k, v);
    return b;
  }

  const set = (node, text) => { if (node.textContent !== text) node.textContent = text; };

  function facts(line) {
    let box = line.querySelector(":scope > .v3-facts");
    if (!box) {
      box = document.createElement("span");
      box.className = "v3-facts";
      const ago = document.createElement("span");
      ago.className = "v3-ago";
      box.append(ago);
      line.append(box);
    }
    return box;
  }

  // when the row's message was sent (a computed row's `sent`), else when its line began, in seconds; 0 when the page has no time for it
  function timeOf(row) {
    return row.line ? (row.line.sent || row.line.at || 0) : 0;
  }

  function settle(row, now) {
    const line = row.querySelector(":scope > .wait-line");
    const subj = line && line.querySelector(":scope > .wait-subj");
    if (!subj) return;
    const link = subj.querySelector(":scope > a.wait-link");
    if (link) link.replaceWith(button(link, subj));
    const box = facts(line);
    const at = timeOf(row), ago = box.lastElementChild;
    set(ago, at ? relTime(at * 1000, now) : "");
    const exact = at && typeof chatExactText === "function" ? chatExactText(at, now) : "";
    if ((ago.getAttribute("title") || "") !== exact) { if (exact) ago.setAttribute("title", exact); else ago.removeAttribute("title"); }
  }

  function pass() {
    scheduled = 0;
    const now = Date.now();
    for (const row of strip.querySelectorAll(".wait-row")) settle(row, now);
  }
  function soon() {
    if (scheduled) return;
    scheduled = 1;
    queueMicrotask(pass);
  }

  // a press on a title: the event, nothing else (no link is followed: a button has none)
  strip.addEventListener("click", (e) => {
    const b = e.target instanceof Element ? e.target.closest("button.v3-title") : null;
    if (!b || !strip.contains(b)) return;
    b.dispatchEvent(new CustomEvent("v3:open-item", {
      bubbles: true,
      detail: { key: b.dataset.key, id: b.dataset.id, url: b.dataset.url, title: b.textContent, ref: b.dataset.ref || "", home: !!b.dataset.home },
    }));
  });

  new MutationObserver(soon).observe(strip, { childList: true, subtree: true });
  setInterval(soon, 60000);   // the minute: each time again, as the page's own refresh of the second list
  soon();
})();
