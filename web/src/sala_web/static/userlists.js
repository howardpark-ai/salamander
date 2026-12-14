/* Lists in the owner's own message bubble. A reply's markdown lists (marked, with mdPrep from shared.js) show as lists in the
   bubble too, and nothing else of markdown does: the text outside a list is the text as typed (line breaks, "[Image #N]",
   "snake_case", "2*3*4", "# x", backticks, links, bold, "<b>" all keep their characters), and so is the text inside an item.
   marked's lexer only tells where a list is and where each item starts and ends. Every piece of text shown is then cut from
   the typed source by those positions (never from a token's own raw, which marked rewrites: a line that follows an item is
   given a blank line, a leading tab becomes four spaces), so no newline is added or lost. What an item shows is its source
   with the marker and the one space after it removed, and the item's content indent taken off the start of each following
   line (at most: a line typed with less keeps what it has); that indent is the list's padding now. The item's own text is cut
   the same way again, so a nested list is found by the lexer on the item's content. A line right after an item
   ("- a\n  continuation", a lazy line, "[Image #1]", a prose line after the last item) stays inside that item, verbatim,
   because that is where marked puts it. Each item keeps the line break that ends its last line, and the one after the last
   item of a list is taken into it too: a block's last line break shows as nothing, so the lines around a list sit as they do
   around plain text, and a blank line typed there is a blank line shown. A "\r\n" is one line break ("\n").
   Whatever does not fit these positions (a boundary inside a line) shows the whole message as plain text, as before.
   One deviation from CommonMark, for what the owner types: a list item line indented two or more columns deeper than its parent item's
   marker is that item's child (nestShifts below). The nodes are built here, never from HTML.
   A list's items carry data-mark (the marker as typed: "-", "*", "3.") so that a selection copied from the bubble gets its "- " and
   "1. " back (the copy event below); the copy button of a message copies the raw text and needs none of this. */
window.SalaUserLists = (() => {
  const MARK = /^([ \t]*)([-*+]|\d{1,9}[.)])( ?)/;
  const OPTS = { gfm: true, breaks: true };
  const bad = (why) => { throw new Error("userlists: " + why); };

  /* the lines mdPrep added: indexes (in its output) of the blank lines it put before a numbered item */
  function addedLines(orig, prepped) {
    const a = orig.split("\n"), b = prepped.split("\n"), added = new Set();
    for (let i = 0, j = 0; i < b.length; i++) {
      if (j < a.length && b[i] === a[j]) j++;
      else added.add(i);
    }
    return added;
  }

  /* The one place the owner's typing is read differently from CommonMark. CommonMark nests a list item only from its parent's content
     column ("1. " has it at 3), so "1. a\n  1. b", typed with two spaces as GitHub, Slack and Claude's own screen read it, comes out as
     two siblings and the sub-list shows flat. A list item line typed at least two columns deeper than its parent item's marker, and
     still short of the parent's content column, is moved to that column in the text marked lexes (the source shown is untouched). One
     column deeper stays a sibling, as before. Lines inside a code fence, and every other line, are left as they are; a child of a moved
     item moves with it (the content column it is measured from is the moved one). */
  const ITEM = /^( *)([-*+]|\d{1,9}[.)])( +)(?=\S)/;
  const FENCE = /^ {0,3}(`{3,}|~{3,})/;
  const columns = (l) => { let c = 0; for (const ch of l) { if (ch === " ") c++; else if (ch === "\t") c += 4 - (c % 4); else break; } return c; };
  /* per line, the columns to put in front of it (0 for nearly every line); a leading tab counts to the next multiple of four */
  function nestShifts(lines) {
    const shifts = [], stack = [];   // stack: the open items, { p: marker column as typed, c: content column as drawn }
    let open = null, blank = true;
    for (const l of lines) {
      shifts.push(0);
      const f = FENCE.exec(l);
      if (open) {
        if (f && f[1][0] === open[0] && f[1].length >= open.length && !l.slice(f[0].length).trim()) open = null;
        continue;
      }
      if (f) { open = f[1]; blank = false; continue; }
      if (!l.trim()) { blank = true; continue; }
      const m = ITEM.exec(l.replace(/^[ \t]+/, (w) => " ".repeat(columns(w)))), ind = columns(l), after = blank;
      blank = false;
      if (!m) {   // a line after a blank that is outside the open items closes them
        if (after) while (stack.length && stack[stack.length - 1].c > ind) stack.pop();
        continue;
      }
      while (stack.length && stack[stack.length - 1].p >= ind) stack.pop();
      const top = stack[stack.length - 1];
      let shift = 0;
      if (top && ind - top.p >= 2 && ind < top.c) shift = top.c - ind;
      shifts[shifts.length - 1] = shift;
      stack.push({ p: ind, c: ind + shift + m[2].length + (m[3].length <= 4 ? m[3].length : 1) });
    }
    return shifts;
  }

  /* what marked lexes (the prepped text, each line's leading tabs turned to four spaces each) and how to get from a position in it
     back to the typed source: only a line's start and a line's end are positions that map */
  function locate(src, prepped) {
    const sl = src.split("\n"), pl = prepped.split("\n");
    const added = prepped === src ? new Set() : addedLines(src, prepped);
    const sStart = [];
    for (let i = 0, o = 0; i < sl.length; i++) { sStart.push(o); o += sl[i].length + 1; }
    const pStart = [], srcOf = [];
    const tabbed = pl.map((l) => l.replace(/^( *)(\t+)/, (_, sp, t) => sp + "    ".repeat(t.length)));   // marked's own tab rule
    const shifts = nestShifts(tabbed), lines = tabbed.map((l, i) => " ".repeat(shifts[i]) + l);
    let o = 0, k = 0;
    lines.forEach((e, i) => {
      pStart.push(o); srcOf.push(added.has(i) ? -1 : k++);
      o += e.length + 1;
    });
    if (k !== sl.length) bad("lines");
    const toSrc = (p) => {
      let lo = 0, hi = pStart.length - 1;
      while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (pStart[mid] <= p) lo = mid; else hi = mid - 1; }
      const j = srcOf[lo];
      if (j < 0) { const n = srcOf.slice(0, lo).filter((x) => x >= 0).length; return n < sl.length ? sStart[n] : src.length; }
      if (p === pStart[lo]) return sStart[j];
      if (p === pStart[lo] + lines[lo].length) return sStart[j] + sl[j].length;
      if (!lines[lo].slice(p - pStart[lo]).trim()) return sStart[j] + sl[j].length;   // marked cuts a list's last line short of its trailing spaces
      return bad("position");
    };
    return { text: lines.join("\n"), toSrc };
  }

  /* a line without up to w columns of its leading white space (a tab counts to the next multiple of four; one that reaches past w gives back
     the columns it has left as spaces, so a nested item typed with a tab is still nested in the item's content) */
  function dedent(line, w) {
    let i = 0, cols = 0;
    while (i < line.length && cols < w) {
      if (line[i] === " ") cols++;
      else if (line[i] === "\t") {
        const step = 4 - (cols % 4);
        if (cols + step > w) return " ".repeat(cols + step - w) + line.slice(i + 1);
        cols += step;
      } else break;
      i++;
    }
    return line.slice(i);
  }

  /* an item's source -> the <li>: the marker as data-mark, the content (marker, its one space and the content indent gone) as nodes */
  function itemNode(text, linkNodes) {
    const nl = text.indexOf("\n");
    const first = nl < 0 ? text : text.slice(0, nl);
    const m = MARK.exec(first) || bad("marker");
    const li = document.createElement("li");
    li.dataset.mark = m[2];
    if (m[1]) li.dataset.indent = m[1];   // the indent typed before the marker, so a copy gives it back
    const after = first.slice(m[1].length + m[2].length), gap = / */.exec(after)[0].length;
    const w = m[1].replace(/\t/g, "    ").length + m[2].length + (gap >= 1 && gap <= 4 && after.trim() ? gap : 1);
    const lines = [first.slice(m[0].length)];
    if (nl >= 0) {   // a nested item typed short of this item's content column was moved to it for marked (nestShifts): the same here
      const rest = text.slice(nl + 1).split("\n"), shifts = nestShifts([first, ...rest]).slice(1);
      lines.push(...rest.map((l, i) => dedent(l, Math.max(0, w - shifts[i]))));
    }
    const content = lines.join("\n");
    li.append(...(build(content, linkNodes) || (content ? linkNodes(content) : [])));
    return li;
  }

  /* a list token at [a, b) of the lexed text, its source ending at sb: the items cut from the source one after the other */
  function listNode(list, loc, src, a, b, sb, linkNodes) {
    const ul = document.createElement(list.ordered ? "ol" : "ul");
    ul.className = "user-list";
    if (list.ordered && list.start !== "" && list.start !== 1) ul.setAttribute("start", String(list.start));
    let at = a;
    list.items.forEach((item, i) => {
      if (!loc.text.startsWith(item.raw, at)) bad("item");
      const last = i === list.items.length - 1;
      const from = loc.toSrc(at);
      at += item.raw.length;
      if (last && at > b) bad("end");
      ul.append(itemNode(src.slice(from, last ? sb : loc.toSrc(at)), linkNodes));
    });
    return ul;
  }

  /* text -> nodes with its lists as lists, or null when it holds none */
  function build(src, linkNodes) {
    const prepped = typeof mdPrep === "function" ? mdPrep(src) : src;
    if (!window.marked || !marked.lexer(prepped, OPTS).some((t) => t.type === "list")) return null;
    const loc = locate(src, prepped), tokens = marked.lexer(loc.text, OPTS);   // the text with its nested items moved (nestShifts)
    if (tokens.map((t) => t.raw).join("") !== loc.text) bad("tokens");
    const out = [];
    let at = 0, from = 0;   // at: where the next token starts in the lexed text; from: where the text not yet shown starts in the source
    for (const t of tokens) {
      const a = at, b = at + t.raw.length;
      at = b;
      if (t.type !== "list") continue;
      const sa = loc.toSrc(a);
      let sb = loc.toSrc(b);
      if (sa < from || sb < sa) bad("order");
      if (sa > from) out.push(...linkNodes(src.slice(from, sa)));
      if (!src.slice(sa, sb).endsWith("\n") && src[sb] === "\n") sb++;   // the break that ends the last item's line
      out.push(listNode(t, loc, src, a, b, sb, linkNodes));
      from = sb;
    }
    if (from < src.length) out.push(...linkNodes(src.slice(from)));
    return out;
  }

  /* text -> nodes: the lists as lists, the rest through linkNodes (the page's text-with-links nodes) */
  function nodes(text, linkNodes) {
    const src = String(text);
    try { return build(src.replace(/\r\n?/g, "\n"), linkNodes) || linkNodes(src); } catch { return linkNodes(src); }
  }

  /* ---- selection copy: the markers a list shows without being text ---- */
  const isList = (n) => n.nodeType === 1 && (n.localName === "ul" || n.localName === "ol");
  /* the text of a node cut to the selection range r */
  function clip(n, r) {
    if (!r.intersectsNode(n)) return "";
    if (n.nodeType === 3) return n.data.slice(n === r.startContainer ? r.startOffset : 0, n === r.endContainer ? r.endOffset : n.data.length);
    return [...n.childNodes].map((c) => clip(c, r)).join("");
  }
  /* a list as text: each item's marker as typed when the selection covers the item's start, nested lists indented under the text.
     The items' own text carries its line breaks, so the pieces are joined as they are */
  function listText(list, r, indent) {
    let out = "";
    for (const li of list.children) {
      if (!r.intersectsNode(li)) continue;
      const mark = li.dataset.mark || (list.localName === "ol" ? "1." : "-");
      const first = li.firstChild && li.firstChild.nodeType === 3 ? li.firstChild : li;
      if (r.comparePoint(first, 0) >= 0) out += " ".repeat(indent) + (li.dataset.indent || "") + mark + " ";
      for (const c of li.childNodes) {
        if (!isList(c)) out += clip(c, r);
        else if (r.intersectsNode(c)) out += listText(c, r, c === li.firstChild ? 0 : indent + (li.dataset.indent || "").length + mark.length + 1);
      }
    }
    return out;
  }
  /* the selection as the text typed: the text around a list and the items hold their own line breaks */
  function plain(bubble, r) {
    let out = "";
    for (const c of bubble.childNodes) {
      if (!r.intersectsNode(c)) continue;
      out += isList(c) ? listText(c, r, 0) : clip(c, r);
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
