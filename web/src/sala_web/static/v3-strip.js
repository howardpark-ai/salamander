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

   The title was a link that opened the board's page in a new tab; it is a `button.wait-link.v3-title` with the same words. The item's page (the sheet,
   v3-item.js) is asked for by `v3:open-item`, which bubbles to the document: detail { key, id, url, title }, `key` the item's number as digits (what
   api/v3/item/<key> reads; "" when the id holds none), `ref` the reference as written for an item of another board (api/v3/item/<key>?ref=; "" for the page's own board), `id` the label as the board wrote it, `url` the link the title had.

   On a phone (a narrow screen or a finger) a press on the title (a tap, Enter or Space) raises it at once. On a wide screen with a mouse the press opens
   the row in place (`.v3-open`; a row with an answer frame opens that too), and the open row ends with a link, `a.v3-page`: a plain click raises the
   event, a modified or middle click is the browser's own and goes to the item's address. One row is open at a time. The arrow of a row opens and shuts it
   as the title does.

   No owner's name is drawn per row: every row of the panel is the open session's, so the name would say the same on each. How long ago is the line's own time: when a line of the second list was set;
   the rows of the first list carry no time in what the server sends, so theirs is empty. A row of the second list's own
   since text is drawn by app.js and kept in the page; v3-strip.css shows this script's text in its place, in the same tone.

   The pass runs after a change of the strip's markup (a microtask, so no frame shows a row half settled) and is the same when run twice: it writes
   only what differs, so it ends on its own. */
(function () {
  const strip = document.getElementById("chat-strip-wait");
  if (!strip) return;
  const roots = [strip, document.getElementById("chat-wait-band")].filter(Boolean);   // the Your move list's bar and the band above the composer, which holds the waiting rows
  const phone = matchMedia("(max-width: 640px), (pointer: coarse)");   // the same line v3-strip.css draws
  let scheduled = 0, openKey = null;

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

  const titleOf = (row) => row.querySelector(":scope > .wait-line > .wait-subj > button.v3-title");
  // what names a row across a redraw of its list: the list, the item, and for a line of the second list when it began
  const keyOf = (row, title) => JSON.stringify([row.closest(".wait").id, title.dataset.id, title.dataset.url, row.line ? row.line.at || 0 : 0]);

  // the open row of a wide screen and the link it ends with; a shut row holds no link
  function paintOpen(row, title) {
    const open = !phone.matches && keyOf(row, title) === openKey;
    row.classList.toggle("v3-open", open);
    if (phone.matches) title.removeAttribute("aria-expanded");
    else if (title.getAttribute("aria-expanded") !== String(open)) title.setAttribute("aria-expanded", String(open));
    let more = row.querySelector(":scope > .v3-more");
    if (!open) { if (more) more.remove(); const w = row.querySelector(":scope > .v3-words"); if (w) w.remove(); return; }
    if (window.SalaAnswerFrame) SalaAnswerFrame.show(title.dataset.id);   // a step row's words are read now (chatanswer.js), shown above this link
    paintWords(row, title);
    if (!more) {
      more = document.createElement("p");
      more.className = "v3-more";
      const a = document.createElement("a");
      a.className = "v3-page";
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.dataset.i18n = "v3.strip.page";
      a.textContent = SalaI18n.t("v3.strip.page");
      more.append(a);
      row.append(more);
    }
    const a = more.firstElementChild;
    // the link opens the item's brief page (chatanswer.js reads the row's address); the row's own url is kept as it is
    const page = window.SalaAnswerFrame ? SalaAnswerFrame.briefPage(title.dataset.url) : title.dataset.url;
    if (a.getAttribute("href") !== page) a.setAttribute("href", page);
  }

  // The words of the row's item, read for ANY row (a row of the first list, a card of the band, one a reply carries or not): its ask, the options and a step's words, from the item's own read
  // (api/v3/item/<key>, chatanswer.js words()), drawn under the link to its page (the link does not move when they arrive). Where the board's own frame is up it draws the question and the choices itself (.ans-framed hides this)
  function paintWords(row, title) {
    const e = window.SalaAnswerFrame && SalaAnswerFrame.words ? SalaAnswerFrame.words({ id: title.dataset.id, ref: title.dataset.ref || "", home: !!title.dataset.home }, soon) : null;
    let box = row.querySelector(":scope > .v3-words");
    const opts = e ? SalaAnswerFrame.tapOptions(e.ask, e.options) : [], stepped = !!row.querySelector(":scope > .ans-step");   // a step row of the first list shows its step in its own box
    const key = e ? JSON.stringify([e.ask, opts, stepped ? "" : e.text]) : "";
    if (!box) {
      box = document.createElement("div");
      box.className = "v3-words";
    }
    if (box.dataset.key !== key) {
      box.dataset.key = key;
      const kids = e && e.ask ? SalaAnswerFrame.askLines(e.ask) : [];
      if (opts.length) {
        const ul = document.createElement("ul");
        ul.className = "v3-opts";
        for (const o of opts) { const li = document.createElement("li"); li.textContent = o.label; li.classList.toggle("v3-rec", o.rec); ul.append(li); }
        kids.push(ul);
      }
      if (e && e.text && !stepped) {
        const p = document.createElement("p");
        p.className = "v3-step";
        p.textContent = e.text;
        kids.push(p);
      }
      box.replaceChildren(...kids);
    }
    box.hidden = !box.firstChild;
    const more = row.querySelector(":scope > .v3-more");
    if (more) { if (more.nextElementSibling !== box) more.after(box); } else if (box.parentNode !== row) row.append(box);
  }

  // the row's time in seconds (app.js chatRowAt: when the owner asked); 0 when the page has no time for it
  function timeOf(row) {
    return row.line ? (chatRowAt(row.line) || 0) : 0;
  }

  function settle(row, now) {
    const line = row.querySelector(":scope > .wait-line");
    const subj = line && line.querySelector(":scope > .wait-subj");
    if (!subj) return;
    const link = subj.querySelector(":scope > a.wait-link");
    if (link) link.replaceWith(button(link, subj));
    const title = titleOf(row);
    if (title) paintOpen(row, title);
    const box = facts(line);
    const at = timeOf(row), ago = box.lastElementChild;
    set(ago, at ? chatRowAgo(row.line, now) : "");
    const exact = at && typeof chatRowTimeLabel === "function" ? chatRowTimeLabel(row.line, now) : "";
    for (const attr of ["title", "aria-label"]) {
      if ((ago.getAttribute(attr) || "") !== exact) { if (exact) ago.setAttribute(attr, exact); else ago.removeAttribute(attr); }
    }
  }

  function pass() {
    scheduled = 0;
    const now = Date.now();
    for (const root of roots) for (const row of root.querySelectorAll(".wait-row")) settle(row, now);
  }
  function soon() {
    if (scheduled) return;
    scheduled = 1;
    queueMicrotask(pass);
  }

  function raise(from, title) {
    from.dispatchEvent(new CustomEvent("v3:open-item", {
      bubbles: true,
      detail: { key: title.dataset.key, id: title.dataset.id, url: title.dataset.url, title: title.textContent, ref: title.dataset.ref || "", home: !!title.dataset.home },
    }));
  }

  // a row the owner opens reads its item again (chatanswer.js)
  const readAgain = (title) => window.SalaAnswerFrame?.reopen?.({ id: title.dataset.id, ref: title.dataset.ref || "", home: !!title.dataset.home });

  function toggle(row, title) {
    const want = !row.classList.contains("v3-open");
    const framed = row.classList.contains("ans") && !row.classList.contains("ans-plain");
    // the answer frame is chatanswer.js's, opened and shut by its arrow: this row's when it has one, else that of another row that is open
    const arrow = framed ? (row.classList.contains("ans-open") !== want ? row.querySelector(".ans-toggle") : null)
      : want ? strip.querySelector(".wait-row.ans-open .ans-toggle") : null;
    if (arrow) arrow.click();
    openKey = want ? keyOf(row, title) : null;
    if (want) readAgain(title);
    pass();
  }

  const onClick = (e) => {
    const t = e.target instanceof Element ? e.target : null;
    const row = t && t.closest(".wait-row");
    const title = row && roots.some((r) => r.contains(row)) ? titleOf(row) : null;
    if (!title) return;
    if (t.closest("button.v3-title")) {
      if (phone.matches) raise(title, title); else toggle(row, title);
    } else if (t.closest(".ans-toggle")) {   // chatanswer.js has opened or shut the frame by now
      openKey = row.classList.contains("ans-open") ? keyOf(row, title) : null;
      if (openKey) readAgain(title);
      pass();
    } else if (t.closest("a.v3-page")) {
      // a modified click is the browser's; so is a click on an item whose id holds no number, which the sheet cannot read
      if (e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || !title.dataset.key) return;
      e.preventDefault();
      raise(t.closest("a.v3-page"), title);
    }
  };
  for (const root of roots) root.addEventListener("click", onClick);

  phone.addEventListener("change", soon);

  for (const root of roots) new MutationObserver(soon).observe(root, { childList: true, subtree: true });
  setInterval(soon, 60000);   // the minute: each time again, as the page's own refresh of the second list
  soon();
})();
