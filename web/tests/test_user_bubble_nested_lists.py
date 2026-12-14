"""A sub-item the owner typed under a list item is drawn nested in the bubble (static/userlists.js, run in node with a small stand-in for the DOM).

The cause this guards: CommonMark nests an item only from its parent's content column ("1. " has it at 3), so a sub-item typed with two spaces
under "1. a" was read as a sibling and the whole list showed flat, while GitHub, Slack and Claude's own screen show it nested. userlists.js now
moves an item line typed two or more columns deeper than its parent's marker (and short of the parent's content column) to that column before
marked reads it. One column deeper stays a sibling, text inside a code fence is never moved, and a well-formed nesting is drawn as before.

Each case is asserted on the drawn structure: a tree of lists, each item as [its first line, the lists inside it]. All text is invented."""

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

HARNESS = r"""
const MARKED = %(marked)s, MDPREP = %(mdprep)s, USERLISTS = %(userlists)s, CASES = %(cases)s;
globalThis.window = globalThis;
const mk = (tag) => ({ nodeType: 1, localName: tag, className: "", dataset: {}, childNodes: [], attrs: {},
  append(...n) { this.childNodes.push(...n); }, setAttribute(k, v) { this.attrs[k] = v; } });
globalThis.document = { createElement: mk, addEventListener() {} };
globalThis.marked = require(MARKED);
(0, eval)(MDPREP);
(0, eval)(USERLISTS);
const linkNodes = (t) => [{ nodeType: 3, data: t }];
const isList = (n) => n.nodeType === 1 && (n.localName === "ul" || n.localName === "ol");
// a block of nodes -> its text pieces (first line only) and its lists as { tag, items: [[first line, [lists inside]]] }
const tree = (nodes) => nodes.map((n) => isList(n)
  ? { tag: n.localName, items: n.childNodes.map((li) => [li.childNodes.filter((c) => !isList(c)).map((c) => c.data).join("").split("\n")[0], tree(li.childNodes.filter(isList))]) }
  : n.data);
const res = {};
for (const [id, typed] of Object.entries(CASES)) res[id] = tree(SalaUserLists.nodes(typed, linkNodes));
console.log(JSON.stringify(res));
"""


def ol(*items):
    return {"tag": "ol", "items": [list(i) for i in items]}


def ul(*items):
    return {"tag": "ul", "items": [list(i) for i in items]}


def item(text, *lists):
    return [text, list(lists)]


# id -> (typed text, the tree it must draw)
CASES = {
    "two-space-ordered-under-ordered": (
        "1. alpha\n  1. one\n  2. two\n2. beta\n  1. three\n3. gamma\n  1. four\n  2. five\n4. delta\n  1. six",
        [ol(item("alpha", ol(item("one"), item("two"))), item("beta", ol(item("three"))),
             item("gamma", ol(item("four"), item("five"))), item("delta", ol(item("six"))))]),
    "two-space-ordered-sub-items-run-long": (
        "1. alpha\n  1. " + "word " * 40 + "end\n  2. short\n2. beta",
        [ol(item("alpha", ol(item("word " * 40 + "end"), item("short"))), item("beta"))]),
    "four-space-ordered-under-ordered": (
        "1. alpha\n    1. one\n    2. two\n2. beta",
        [ol(item("alpha", ol(item("one"), item("two"))), item("beta"))]),
    "three-space-ordered-under-ordered": (
        "1. alpha\n   1. one\n   2. two\n2. beta",
        [ol(item("alpha", ol(item("one"), item("two"))), item("beta"))]),
    "two-space-bullet-under-ordered": (
        "1. alpha\n  - one\n  - two\n2. beta",
        [ol(item("alpha", ul(item("one"), item("two"))), item("beta"))]),
    "two-space-ordered-under-bullet": (
        "- alpha\n  1. one\n  2. two\n- beta",
        [ul(item("alpha", ol(item("one"), item("two"))), item("beta"))]),
    "two-space-bullet-under-bullet": (
        "- alpha\n  - one\n  - two\n- beta",
        [ul(item("alpha", ul(item("one"), item("two"))), item("beta"))]),
    "two-space-under-a-wide-number": (
        "10. alpha\n  1. one\n  2. two\n11. beta",
        [ol(item("alpha", ol(item("one"), item("two"))), item("beta"))]),
    "three-levels-two-spaces-each": (
        "1. alpha\n  1. one\n    1. deep\n    2. deeper\n  2. two\n2. beta",
        [ol(item("alpha", ol(item("one", ol(item("deep"), item("deeper"))), item("two"))), item("beta"))]),
    "three-levels-mixed": (
        "1. alpha\n  - one\n    1. deep\n- not a sibling of alpha's list",
        [ol(item("alpha", ul(item("one", ol(item("deep")))))), ul(item("not a sibling of alpha's list"))]),
    "blank-line-between-sub-items": (
        "1. alpha\n  1. one\n\n  2. two\n2. beta",
        [ol(item("alpha", ol(item("one"), item("two"))), item("beta"))]),
    "blank-line-then-plain-paragraphs": (
        "1. alpha\n  1. one\n  2. two\n2. beta\n  1. three\n\nfirst paragraph\n\nsecond paragraph",
        [ol(item("alpha", ol(item("one"), item("two"))), item("beta", ol(item("three")))), "\nfirst paragraph\n\nsecond paragraph"]),
    "text-before-the-list": (
        "Plan:\n1. alpha\n  1. one\n2. beta",
        ["Plan:\n", ol(item("alpha", ol(item("one"))), item("beta"))]),
    "tab-sub-items": (
        "1. alpha\n\t1. one\n\t2. two\n2. beta",
        [ol(item("alpha", ol(item("one"), item("two"))), item("beta"))]),
    "trailing-spaces-on-the-last-lines": (
        "1. alpha\n  1. one\n  2. two  \n2. beta\n  1. three   \n\nafter the list",
        [ol(item("alpha", ol(item("one"), item("two  "))), item("beta", ol(item("three   ")))), "\nafter the list"]),
    # what must not move
    "one-space-stays-a-sibling": (
        "1. alpha\n 2. beta",
        [ol(item("alpha"), item("beta"))]),
    "same-column-stays-a-sibling": (
        "  1. alpha\n  2. beta",
        [ol(item("alpha"), item("beta"))]),
    "code-fence-in-an-item-keeps-its-lines": (
        "1. alpha\n   ```\n   1. one\n     1. two\n   ```\n2. beta",
        [ol(item("alpha"), item("beta"))]),
    "code-fence-after-a-list-keeps-its-lines": (
        "1. alpha\n\n```\n1. x\n  1. one\n  2. two\n```\n\n2. beta",
        [ol(item("alpha")), "\n```\n1. x\n  1. one\n  2. two\n```\n\n", {"tag": "ol", "items": [["beta", []]]}]),
    "fence-then-sub-items-after-it": (
        "1. alpha\n   ```\n   x\n   ```\n  1. one\n2. beta",
        [ol(item("alpha", ol(item("one"))), item("beta"))]),
    "well-formed-nesting-as-an-agent-writes-it": (
        "1. alpha\n   - one\n   - two\n2. beta\n   1. three\n3. gamma",
        [ol(item("alpha", ul(item("one"), item("two"))), item("beta", ol(item("three"))), item("gamma"))]),
    "well-formed-bullets-as-an-agent-writes-them": (
        "- alpha\n  - one\n    - deep\n- beta",
        [ul(item("alpha", ul(item("one", ul(item("deep"))))), item("beta"))]),
    "a-line-after-a-blank-is-outside-the-item": (
        "1. alpha\n\nplain line\n  1. one",
        [ol(item("alpha")), "\nplain line\n", ol(item("one"))]),
}


def run() -> dict:
    prog = HARNESS % {
        "marked": json.dumps(str(MARKED)), "mdprep": json.dumps(MDPREP), "userlists": json.dumps(USERLISTS),
        "cases": json.dumps({k: v[0] for k, v in CASES.items()}),
    }
    done = subprocess.run([NODE, "-"], input=prog, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.fixture(scope="module")
def drawn():
    return run()


@needs_node
@pytest.mark.parametrize("case", sorted(CASES))
def test_a_deeper_typed_item_is_drawn_inside_its_parent(drawn, case):
    assert drawn[case] == CASES[case][1]
