/* Lists in the owner's own message bubble. A reply's markdown lists (marked, with mdPrep from shared.js) show as lists in the
   bubble too, and nothing else of markdown does: the text outside a list is the text as typed (line breaks, "[Image #N]",
   "snake_case", "2*3*4", "# x", backticks, links, bold, "<b>" all keep their characters), and so is the text inside an item.
   marked's lexer tells where a list is; the pieces between lists are cut from the source by their raw text, so they are
   exactly what was typed, and the item texts are cut the same way. The nodes are built here, never from HTML.
   A list's items carry data-mark (the marker as typed: "-", "*", "3.") so that a selection copied from the bubble gets its "- " and
   "1. " back (the copy event below); the copy button of a message copies the raw text and needs none of this. */
window.SalaUserLists = (() => {
  const MARK = /^\s*([-*+]|\d{1,9}[.)])(?:[ \t]|$)/;
  const OPTS = { gfm: true, breaks: true };

  /* the lines mdPrep added: indexes (in its output) of the blank lines it put before a numbered item */
  function addedLines(orig, prepped) {
    const a = orig.split("\n"), b = prepped.split("\n"), added = new Set();
    for (let i = 0, j = 0; i < b.length; i++) {
      if (j < a.length && b[i] === a[j]) j++;
      else added.add(i);
    }
    return added;
  }

  function itemNode(item, linkNodes) {
    const li = document.createElement("li");
    const m = MARK.exec(item.raw);
    if (m) li.dataset.mark = m[1];
    if (item.task) li.append(...linkNodes(item.checked ? "[x] " : "[ ] "));
    let run = "";
    const flush = () => {
      const t = run.replace(/\n+$/, "");
      if (t) li.append(...linkNodes(t));
      run = "";
    };
    for (const t of item.tokens) {
      if (t.type === "list") { flush(); li.append(listNode(t, linkNodes)); } else run += t.raw;
    }
    flush();
    return li;
  }

  function listNode(list, linkNodes) {
    const ul = document.createElement(list.ordered ? "ol" : "ul");
    ul.className = "user-list";
    if (list.ordered && list.start !== "" && list.start !== 1) ul.setAttribute("start", String(list.start));
    for (const item of list.items) ul.append(itemNode(item, linkNodes));
    return ul;
  }

  /* text -> nodes: the lists as lists, the rest through linkNodes (the page's text-with-links nodes) */
  function nodes(text, linkNodes) {
    const src = String(text);
    let prepped = src, tokens;
    try {
      if (typeof mdPrep === "function") prepped = mdPrep(src);
      tokens = window.marked ? marked.lexer(prepped, OPTS) : [];
    } catch { return linkNodes(src); }
    if (!tokens.some((t) => t.type === "list")) return linkNodes(src);
    const added = prepped === src ? new Set() : addedLines(src, prepped);
    const out = [];
    let run = "", line = 0, afterList = false, consumed = false;   // consumed: the list's raw took its own line end
    const flush = () => { if (run) out.push(...linkNodes(run)); run = ""; };
    for (const t of tokens) {
      if (t.type === "list") {
        if (run.endsWith("\n")) run = run.slice(0, -1);   // the line break the block's edge stands for
        if (added.has(line - 1) && run.endsWith("\n")) run = run.slice(0, -1);   // the blank line mdPrep put there
        flush();
        out.push(listNode(t, linkNodes));
        consumed = t.raw.endsWith("\n");
        afterList = true;
      } else {
        run += afterList && !consumed && t.raw.startsWith("\n") ? t.raw.slice(1) : t.raw;
        afterList = false;
      }
      line += t.raw.split("\n").length - 1;
    }
    flush();
    return out;
  }

  /* ---- selection copy: the markers a list shows without being text ---- */
  const isList = (n) => n.nodeType === 1 && (n.localName === "ul" || n.localName === "ol");
  /* the text of a node cut to the selection range r */
  function clip(n, r) {
    if (!r.intersectsNode(n)) return "";
    if (n.nodeType === 3) return n.data.slice(n === r.startContainer ? r.startOffset : 0, n === r.endContainer ? r.endOffset : n.data.length);
    return [...n.childNodes].map((c) => clip(c, r)).join("");
  }
  /* a list as lines: each item's marker as typed when the selection covers the item's start, nested lists indented under the text */
  function listLines(list, r, indent) {
    const lines = [];
    for (const li of list.children) {
      if (!r.intersectsNode(li)) continue;
      const mark = li.dataset.mark || (list.localName === "ol" ? "1." : "-");
      const own = [...li.childNodes].filter((c) => !isList(c));
      const first = li.firstChild && li.firstChild.nodeType === 3 ? li.firstChild : li;
      lines.push((r.comparePoint(first, 0) >= 0 ? " ".repeat(indent) + mark + " " : "") + own.map((c) => clip(c, r)).join(""));
      for (const c of li.childNodes) if (isList(c) && r.intersectsNode(c)) lines.push(...listLines(c, r, indent + mark.length + 1));
    }
    return lines;
  }
  /* the selection as the text typed: a list block stands on its own lines, the text around it keeps its line breaks (the
     one break at each edge of a block is not in the text nodes, so it is added back here) */
  function plain(bubble, r) {
    let out = "", afterList = false;
    for (const c of bubble.childNodes) {
      if (!r.intersectsNode(c)) continue;
      if (isList(c)) {
        if (out) out += "\n";
        out += listLines(c, r, 0).join("\n");
        afterList = true;
      } else {
        if (afterList) out += "\n";
        afterList = false;
        out += clip(c, r);
      }
    }
    return out;
  }

  function onCopy(e) {
    const sel = window.getSelection();
    if (!sel || !sel.rangeCount || sel.isCollapsed) return;
    const r = sel.getRangeAt(0);
    const host = (n) => (n && n.nodeType === 1 ? n : n && n.parentElement);
    const a = host(r.startContainer), b = host(r.endContainer);
    const bubble = a && a.closest(".msg.user .bubble");
    if (!bubble || bubble !== (b && b.closest(".msg.user .bubble")) || !bubble.querySelector(".user-list")) return;
    if ([...bubble.children].some((c) => c.localName === "blockquote" || c.localName === "div")) return;   // a quote in it: the browser's own copy
    e.clipboardData.setData("text/plain", plain(bubble, r));
    e.preventDefault();
  }
  document.addEventListener("copy", onCopy);

  return { nodes, plain };
})();
