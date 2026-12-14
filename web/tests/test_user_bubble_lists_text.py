"""The text a user's bubble shows is the text that was typed (static/userlists.js, run in node with a small stand-in for the DOM, no browser).

The cause this guards: an item's text was put together from marked's own text tokens, and marked rewrites what it hands back (a line right after
an item came out as "a\\n\\ncontinuation", a leading tab as four spaces), and one line break before a list was cut off as the block's edge. The bubble
then showed a blank line nobody typed, and lost one somebody did. Now every piece shown is cut from the typed source.

The equivalence asserted, for every input in CASES (the DOM walked in order, each item's `data-mark` plus one space put back in front of its text,
which is what the browser draws as a bullet or a number and keeps out of textContent), once "\\r\\n" is one line break "\\n":
  1. the shown text and the typed text have the same number of lines (a line break added or lost fails here);
  2. a line outside every list is equal to the typed line, character for character;
  3. a line that starts an item is equal to the typed line with only its indent and the one space after its marker taken off, the marker put
     back with one space ("-\\tb" shows "- \\tb": the tab stays);
  4. any other line inside a list is equal to the typed line once the spaces and tabs at the start of both are taken off (the item's content
     indent, now the list's padding).
A case that is drawn with no list at all would pass 1 to 4 trivially, so each case also names how many lists it must draw.
The same check run on text with a line break added to, or taken out of, every piece shown must fail (CONTROLS), so it is known to see it.
All text is invented."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from sala_web.app import STATIC

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")
SHARED = (STATIC / "shared.js").read_text()
MDPREP = SHARED[SHARED.index("function proseAbove"):SHARED.index("// Strikethrough takes")]
USERLISTS = (STATIC / "userlists.js").read_text()
MARKED = STATIC / "vendor" / "marked.min.js"

# id -> (typed text, lists it must draw, at the top level and nested together)
CASES = {
    "lazy-continuation": ("- a\n  continuation\n- b", 1),
    "image-line-after-item": ("- a\n[Image #1]\n- b", 1),
    "prose-after-last-item": ("- a\n- b\ntail line", 1),
    "numbered-and-more": ("Items:\n1. one\n2. two\nand more", 1),
    "three-lines-in-one-item": ("- a\n  b\n  c", 1),
    "trailing-newline": ("- a\n- b\n", 1),
    "trailing-blank-lines": ("- a\n- b\n\n\n", 1),
    "crlf": ("- a\r\n- b\r\n\r\ntail\r\n", 1),
    "blank-lines-between-items": ("- a\n\n- b\n\n\n- c\n\ntail", 1),
    "blank-line-before": ("before\n\n- a\n- b", 1),
    "no-blank-line-before": ("before\n- a\n- b", 1),
    "blank-line-after": ("- a\n- b\n\nafter", 1),
    "blank-lines-around": ("one\n\n\n- a\n\n\ntwo\nthree", 1),
    "nested-2": ("- a\n  - b\n  - c\n- d", 2),
    "nested-4": ("- a\n    - b\n        - c\n- d", 3),
    "nested-tab": ("- a\n\t- b\n\t\t- c\n- d", 3),
    "nested-numbered": ("1. first\n   - inner\n2. second\n\nlast", 2),
    "number-under-prose": ("Shopping list\n2. milk\n3. eggs\nand more", 1),
    "number-under-prose-after-blank": ("intro\n\ntext words\n2. two\n3. three\n\nend", 1),
    "image-between-items": ("[Image #1] look\n- a\n[Image #2]\n- b", 1),
    "image-after-last-item": ("- a\n- b\n\n[Image #3]", 1),
    "image-line-after-list": ("- a\n- b\n\n[Image #4]\nmore", 1),
    "quote-then-list": ("> quoted\n- one\n- two", 1),
    "quote-in-item": ("- a\n  > quoted\n- b", 1),
    "fence-with-dash": ("```\n- x\n```\nafter", 0),
    "fence-after-list": ("- a\n\n```\n- x\n```", 1),
    "fence-in-item": ("- a\n  ```\n  - x\n  ```\n- c", 1),
    "tab-after-marker": ("-\tb\n-\tc", 1),
    "extra-spaces-after-marker": ("-   b\n- c", 1),
    "tab-in-prose": ("\tindented\n- a\n\n\tmore", 1),
    "star-and-plus": ("* a\n+ b", 2),
    "looks-like-markup": ("- snake_case 2*3*4\n- **x** `y` <b>z</b>\ntext _u_", 1),
    "empty-item": ("-\n- b", 1),
    "no-list": ("plain\ntext\n\nnot- a list: x\n1.5 and 2) more", 0),
    # the indent typed before a marker (li.dataset.indent), for COPIED below
    "indent-2-dash": ("  - a\n  - b", 1),
    "indent-2-numbered": ("  1. a\n  2. b", 1),
    "indent-2-under-prose": ("x\n  - a\n  - b", 1),
    "indent-2-after-blank-line": ("x\n\n  1. a\n  2. b", 1),
    "indent-2-with-a-nested-list-dash": ("  - a\n    - b", 2),
    "indent-2-with-a-nested-list-numbered": ("  1. a\n     1. b", 2),
    "indent-4-nested-dash": ("- a\n    - b", 2),
    "indent-4-nested-numbered": ("1. a\n    1. b", 2),
    "indent-2-and-4-three-deep": ("- a\n  - b\n    - c", 3),
    "indent-tab-nested-dash": ("- a\n\t- b", 2),
    "indent-tab-nested-numbered": ("1. a\n\t1. b", 2),
    "indent-under-the-content-indent-dash": ("- a\n - b", 1),
    "indent-under-the-content-indent-numbered": ("1. a\n 2. b", 1),
    "indent-under-the-content-indent-nested": ("1. one\n  - b", 2),
    "indent-under-the-content-indent-wide-number": ("10. a\n  - b\n  - c", 2),
}

# what a select-all copy of the bubble gives back (SalaUserLists.plain, the text the copy listener puts on the clipboard): the typed text,
# marker and indent, for each case here. A tab typed before a nested marker is given back as the four columns it spans.
COPIED = {id_: CASES[id_][0] for id_ in CASES if id_.startswith("indent-")}
COPIED["indent-tab-nested-dash"] = "- a\n    - b"
COPIED["indent-tab-nested-numbered"] = "1. a\n    1. b"
# a bullet typed two columns under a numbered item is that item's child now (userlists.js nestShifts), so a copy puts it under the item's content
COPIED["indent-under-the-content-indent-nested"] = "1. one\n   - b"
COPIED["indent-under-the-content-indent-wide-number"] = "10. a\n    - b\n    - c"

HARNESS = r"""
const MARKED = %(marked)s, MDPREP = %(mdprep)s, USERLISTS = %(userlists)s, CASES = %(cases)s, MODE = %(mode)s;
globalThis.window = globalThis;
const mk = (tag) => ({ nodeType: 1, localName: tag, className: "", dataset: {}, childNodes: [], attrs: {},
  get children() { return this.childNodes; }, get firstChild() { return this.childNodes[0] || null; },
  append(...n) { this.childNodes.push(...n); }, setAttribute(k, v) { this.attrs[k] = v; } });
globalThis.document = { createElement: mk, addEventListener() {} };
globalThis.marked = require(MARKED);
(0, eval)(MDPREP);
(0, eval)(USERLISTS);
const tamper = { none: (t) => t, add: (t) => t + "\n", drop: (t) => t.replace("\n", "") }[MODE];
const linkNodes = (t) => [{ nodeType: 3, data: tamper(t) }];

const isList = (n) => n.nodeType === 1 && (n.localName === "ul" || n.localName === "ol");
// the shown text in order, each item's mark and one space put back, cut into lines that remember where they began
function lines(nodes) {
  const segs = [];
  const walk = (n, inList) => {
    if (n.nodeType === 3) segs.push({ s: n.data, list: inList, mark: false });
    else if (n.localName === "li") { segs.push({ s: n.dataset.mark + " ", list: true, mark: true }); n.childNodes.forEach((c) => walk(c, true)); }
    else n.childNodes.forEach((c) => walk(c, inList));
  };
  nodes.forEach((n) => walk(n, false));
  const out = [];
  let cur = null;
  for (const g of segs) {
    g.s.split("\n").forEach((part, i) => {
      if (i > 0) { out.push(cur || { text: "", list: g.list, mark: false }); cur = null; }
      if (part === "") return;
      if (!cur) cur = { text: "", list: g.list, mark: g.mark };
      cur.text += part;
    });
  }
  out.push(cur || { text: "", list: false, mark: false });
  return out;
}
const MARKRE = /^[ \t]*([-*+]|\d{1,9}[.)]) ?/;
function check(typed, nodes) {
  const T = typed.replace(/\r\n?/g, "\n").split("\n"), R = lines(nodes);
  if (T.length !== R.length) return "line count " + T.length + " typed, " + R.length + " shown";
  for (let i = 0; i < T.length; i++) {
    const t = T[i], r = R[i];
    if (!r.list) { if (t !== r.text) return "line " + i + ": typed " + JSON.stringify(t) + " shown " + JSON.stringify(r.text); continue; }
    if (r.mark) {
      const m = MARKRE.exec(t);
      if (!m || m[1] + " " + t.slice(m[0].length) !== r.text) return "item line " + i + ": typed " + JSON.stringify(t) + " shown " + JSON.stringify(r.text);
    } else if (t.replace(/^[ \t]*/, "") !== r.text.replace(/^[ \t]*/, "")) {
      return "list line " + i + ": typed " + JSON.stringify(t) + " shown " + JSON.stringify(r.text);
    }
  }
  return "";
}
const count = (nodes) => nodes.reduce((n, c) => n + (isList(c) ? 1 + c.childNodes.reduce((m, li) => m + count(li.childNodes), 0) : 0), 0);
const shape = (nodes) => nodes.map((c) => !isList(c) ? c.data : { tag: c.localName, start: c.attrs.start || null,
  items: c.childNodes.map((li) => ({ mark: li.dataset.mark, kids: shape(li.childNodes) })) });
const res = {};
// a copy of the whole bubble: a range that holds every node, so SalaUserLists.plain gives the text a select-all copy puts on the clipboard
const all = { intersectsNode: () => true, comparePoint: () => 0, startContainer: null, endContainer: null, startOffset: 0, endOffset: 0 };
for (const [id, typed] of Object.entries(CASES)) {
  const nodes = SalaUserLists.nodes(typed, linkNodes);
  res[id] = { why: check(typed, nodes), lists: count(nodes), shape: shape(nodes), copied: SalaUserLists.plain({ childNodes: nodes }, all) };
}
console.log(JSON.stringify(res));
"""


def run(mode: str = "none") -> dict:
    prog = HARNESS % {
        "marked": json.dumps(str(MARKED)), "mdprep": json.dumps(MDPREP), "userlists": json.dumps(USERLISTS),
        "cases": json.dumps({k: v[0] for k, v in CASES.items()}), "mode": json.dumps(mode),
    }
    done = subprocess.run([NODE, "-"], input=prog, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@needs_node
@pytest.mark.parametrize("case", sorted(CASES))
def test_the_bubble_shows_the_typed_text(case):
    got = run()[case]
    assert got["why"] == "", got
    assert got["lists"] == CASES[case][1], got        # drawn as lists, not given up as plain text


@needs_node
@pytest.mark.parametrize("mode", ["add", "drop"])
def test_the_check_sees_a_line_break_added_or_lost(mode):
    got = run(mode)
    failing = {k for k, v in got.items() if v["why"]}
    if mode == "add":
        assert failing == set(CASES), sorted(set(CASES) - failing)
    else:   # only the cases with a line break inside a piece have one to lose
        assert {"lazy-continuation", "three-lines-in-one-item", "blank-line-before", "no-blank-line-before", "blank-line-after",
                "blank-lines-between-items", "no-list"} <= failing, sorted(failing)


@needs_node
@pytest.mark.parametrize("case", sorted(COPIED))
def test_a_copy_of_the_bubble_gives_back_the_indent_typed_before_each_marker(case):
    got = run()[case]
    assert got["copied"] == COPIED[case], got


def leaf(mark, *kids):
    return {"mark": mark, "kids": list(kids)}


def ul(*items, tag="ul", start=None):
    return {"tag": tag, "start": start, "items": list(items)}


@needs_node
@pytest.mark.parametrize("case,want", [
    ("lazy-continuation", [ul(leaf("-", "a\ncontinuation\n"), leaf("-", "b"))]),
    ("image-line-after-item", [ul(leaf("-", "a\n[Image #1]\n"), leaf("-", "b"))]),
    ("prose-after-last-item", [ul(leaf("-", "a\n"), leaf("-", "b\ntail line"))]),
    ("numbered-and-more", ["Items:\n", ul(leaf("1.", "one\n"), leaf("2.", "two\nand more"), tag="ol")]),
    ("three-lines-in-one-item", [ul(leaf("-", "a\nb\nc"))]),
    ("blank-line-before", ["before\n\n", ul(leaf("-", "a\n"), leaf("-", "b"))]),
    ("blank-line-after", [ul(leaf("-", "a\n"), leaf("-", "b\n")), "\nafter"]),
    ("no-blank-line-before", ["before\n", ul(leaf("-", "a\n"), leaf("-", "b"))]),
    ("blank-lines-between-items", [ul(leaf("-", "a\n\n"), leaf("-", "b\n\n\n"), leaf("-", "c\n")), "\ntail"]),
    ("tab-after-marker", [ul(leaf("-", "\tb\n"), leaf("-", "\tc"))]),
])
def test_the_pieces_are_the_typed_text_cut_where_marked_found_the_lists(case, want):
    assert run()[case]["shape"] == want
