"""Answering a waiting item from the chat session's page (static/chatanswer.js), without a browser; test_chat_answer_ui.py holds the page.

What is held:
  - the served page: off it names neither of the two files; on, they stand on the chat layer's two include lines, after the layer's own, before app.js;
  - app.js hands the first list over in one place, chatlayer.js asks in one place, and no other file knows the module;
  - the module names no address of a board (the frame's origin comes from the item's own link) and posts to a named origin only;
  - every rule of its sheet is under the chat session's body class;
  - its pure functions, run in node: which link is a board item's and where its frame is, which lines of a reply are card markers and how the reply
    reads with them taken out, which messages are the board's.

What a wrong answer costs: a page without the files, a frame of a wrong address, a message from another page taken for the board's, an item
named by another item's number. Names and texts are invented; every temporary folder is removed as the test ends."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from sala_web.app import STATIC
from test_chat_layer import own_config, text  # noqa: F401  (own_config: an autouse fixture, this file's own config and its removal)

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")

JS = STATIC / "chatanswer.js"
SOURCE = JS.read_text(encoding="utf-8")
BOARD, LOCAL = "https://board.example", "http://127.0.0.1:8123"     # invented boards


def code(name: str) -> list[str]:
    """The lines of a script without their // comments (an address in a string keeps its //)."""
    return [re.sub(r"(^|\s)//\s.*$", "", line).strip() for line in (STATIC / name).read_text(encoding="utf-8").splitlines()]


# ── the page ─────────────────────────────────────────────────────────────────
def test_the_two_files_are_on_the_layers_include_lines(served):
    on = text(served["url"] + "/")
    sheet = re.search(r'<link rel="stylesheet" href="static/chatlayer\.css\?v=[^"{}]+"><link rel="stylesheet" href="static/chatanswer\.css\?v=[^"{}]+">', on)
    script = re.search(r'<script src="static/chatlayer\.js\?v=[^"{}]+"></script><script src="static/chatanswer\.js\?v=[^"{}]+"></script>', on)
    assert sheet and script
    assert script.end() < on.index('<script src="static/app.js')
    assert "window.SalaAnswerFrame" in text(served["url"] + "/static/chatanswer.js")
    assert "body.chat-session" in text(served["url"] + "/static/chatanswer.css")


def test_the_shared_script_and_the_layer_hand_over_in_one_place_each():
    uses = [line for line in code("app.js") if "SalaAnswerFrame" in line]
    assert uses == ["if (window.SalaAnswerFrame) text = SalaAnswerFrame.hideMarks(text);",
                    "if (window.SalaAnswerFrame) SalaAnswerFrame.strip(u.waitList, waiting, chatWaitRow);",
                    "if (show && window.SalaAnswerFrame?.covers?.(b)) b.hidden = true;"]
    assert [line for line in code("app.js") if "chatWaitRow(w)" in line] == ["else u.waitList.replaceChildren(...waiting.map((w) => chatWaitRow(w)));"]
    assert [line for line in code("chatlayer.js") if "SalaAnswerFrame" in line] == [
        "const under = window.SalaAnswerFrame ? SalaAnswerFrame.thread(drawn.map(([m]) => m).filter((m) => !folded(m.uuid)), redraw) : null;"]
    for f in sorted(STATIC.glob("*.js")):
        if f.name not in ("app.js", "chatlayer.js", "chatanswer.js", "v3-item.js", "v3-strip.js"):
            assert "SalaAnswerFrame" not in f.read_text(encoding="utf-8"), f.name
    # the /v3 strip's open row asks the module for the link to the item's page, and for the step's words (again when it is opened), once each
    assert [line.strip() for line in code("v3-strip.js") if "SalaAnswerFrame" in line] == [
        "if (window.SalaAnswerFrame) SalaAnswerFrame.show(title.dataset.id);",
        "const page = window.SalaAnswerFrame ? SalaAnswerFrame.itemPage(title.dataset.url) : title.dataset.url;",
        "const e = window.SalaAnswerFrame && SalaAnswerFrame.words ? SalaAnswerFrame.words({ id: title.dataset.id, ref: title.dataset.ref || \"\", home: !!title.dataset.home }, soon) : null;",
        "const opts = e ? SalaAnswerFrame.tapOptions(e.ask, e.options) : [], stepped = !!row.querySelector(\":scope > .ans-step\");",
        "const kids = e && e.ask ? SalaAnswerFrame.askLines(e.ask) : [];",
        "const readAgain = (title) => window.SalaAnswerFrame?.reopen?.({ id: title.dataset.id, ref: title.dataset.ref || \"\", home: !!title.dataset.home });"]
    # the /v3 item sheet asks the module for a frame of its own, once (the one new place; the strip's rows and cards are not touched by it)
    assert [line.strip() for line in code("v3-item.js") if "SalaAnswerFrame" in line] == [
        "const a = window.SalaAnswerFrame && typeof SalaAnswerFrame.attach === \"function\" ? SalaAnswerFrame.attach(ck, parts.slot, (plain) => { if (cur) { cur.plain = plain; showAsk(); } }) : null;"]


def test_the_module_names_no_board_and_posts_to_a_named_origin_only():
    assert re.findall(r"https?://[\w.-]+", SOURCE) == []
    posts = re.findall(r"\.postMessage\(.*", SOURCE)
    assert len(posts) == 1 and posts[0].endswith(", box.origin);"), posts
    assert "sandbox" not in SOURCE and "innerHTML =" not in SOURCE


def test_every_rule_of_the_sheet_is_under_the_chat_sessions_body_class():
    """The thread's rules are under body.chat-session; the strip's own rows (#chat-strip-wait, drawn on every page by the app shell) are under no page class."""
    css = re.sub(r"/\*.*?\*/", "", (STATIC / "chatanswer.css").read_text(encoding="utf-8"), flags=re.S)
    css = re.sub(r"@media[^{]*\{", "", css)
    rules = [block.rsplit("{", 1)[0].strip() for block in css.split("}") if "{" in block]
    assert rules
    for selectors in rules:
        parts, depth, part = [], 0, ""
        for ch in selectors:
            depth += (ch == "(") - (ch == ")")
            if ch == "," and not depth:
                parts.append(part)
                part = ""
            else:
                part += ch
        for p in parts + [part]:
            assert re.match(r"(body\.chat-session(\.ans-kbd)?|:is\(body\.chat-session, body\)|body\.ans-kbd|#chat-strip-wait) ", p.strip()), selectors


# ── the pure functions, in node ──────────────────────────────────────────────
PROGRAM = r"""
const fs = require('fs');
globalThis.window = {};
eval(fs.readFileSync(process.argv[1], 'utf8'));
const { address, itemPage, markers, hideMarks, read } = window.SalaAnswerFrame;
const c = JSON.parse(fs.readFileSync(0, 'utf8'));
console.log(JSON.stringify({ address: c.address.map(address), brief: c.brief.map(itemPage), markers: c.markers.map((t) => markers(t)), hide: c.hide.map((t) => hideMarks(t)),
  read: c.read.map(([d, item]) => read(d, item)) }));
"""


def run(address=(), markers=(), hide=(), read=(), brief=()) -> dict:
    payload = {"address": list(address), "brief": list(brief),"markers": list(markers), "hide": list(hide), "read": list(read)}
    out = subprocess.run([NODE, "-e", PROGRAM, str(JS)], input=json.dumps(payload), capture_output=True, text=True, check=True, timeout=60).stdout
    return json.loads(out)


def at(origin: str, item: str, path: str) -> dict:
    return {"origin": origin, "item": item, "page": origin + path}


# Each screen's frame, made by the module's own functions over a page that holds only what they touch: the strip's row opened, a card under a reply, the
# item sheet's frame, and the row's frame loaded again for a changed question.
STUB = r"""
const fs = require('fs');
const made = [], heard = {}, BOARD = process.argv[2];
function node(tag, props) {
  const attrs = {}, on = {}, kids = {};
  const n = { tag, attrs, on, dataset: {}, style: { setProperty() {}, removeProperty() {} }, children: [], hidden: false, isConnected: true,
    classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
    setAttribute(k, v) { attrs[k] = String(v); }, getAttribute: (k) => (k in attrs ? attrs[k] : null), removeAttribute(k) { delete attrs[k]; },
    addEventListener(k, f) { on[k] = f; }, append() {}, replaceChildren() {}, replaceWith() {}, remove() {}, insertBefore() {},
    querySelector: (s) => (kids[s] = kids[s] || node('div')), closest: () => null, contains: () => false, getClientRects: () => [] };
  n.wline = tag === 'li' ? node('div') : null;
  if (tag === 'iframe') { n.contentWindow = { postMessage() {}, location: { replace(u) { n.reloadedTo = u; } } }; }
  for (const [k, v] of Object.entries(props || {})) attrs[k] = String(v);
  made.push(n);
  return n;
}
globalThis.window = { addEventListener: (k, f) => { heard[k] = f; } };
globalThis.document = { documentElement: node('html'), body: node('body'), addEventListener() {}, activeElement: null };
globalThis.el = (tag, props) => node(tag, props);
globalThis.tx = () => ({});
globalThis.tl = (k) => k;
globalThis.SalaI18n = { lang: 'en' };
globalThis.state = { tab: 'other' };
globalThis.chatScroll = { pinned: false };
const paneNode = node('div');
globalThis.pane = () => paneNode;
globalThis.$ = () => node('div');
globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
globalThis.MutationObserver = globalThis.ResizeObserver = class { observe() {} };
globalThis.requestAnimationFrame = () => 1;
const timers = [];
globalThis.setTimeout = (f) => timers.push(f);
eval(fs.readFileSync(process.argv[1], 'utf8'));
const A = window.SalaAnswerFrame;
const frames = () => made.filter((n) => n.tag === 'iframe');
const newest = () => frames()[frames().length - 1];
"""

SCREENS = STUB + r"""
const out = {};

A.strip(node('ul'), [{ id: 'item#7', subject: 'Pick a venue', url: BOARD + '/items/7' }], () => node('li'));
made.find((n) => n.attrs.class === 'ans-toggle').on.click();
const row = newest();
out.row = row.attrs.src;
A.thread([{ uuid: 'u1', role: 'assistant', blocks: [{ kind: 'text', text: '[card: item#7]' }] }], () => {});
out.card = newest().attrs.src;
A.attach('7', node('div'), () => {});
out.sheet = newest().attrs.src;
heard.message({ source: row.contentWindow, origin: BOARD, data: { source: 'stackshot', kind: 'answer-frame', v: 1, item: '7', state: 'changed' } });
out.reload = row.reloadedTo;
out.count = frames().length;
console.log(JSON.stringify(out));
"""


@needs_node
def test_each_screen_names_itself_in_its_frames_address_and_a_reload_keeps_the_name():
    """The board logs a send from the frame under the `surface` of the frame's address: a name of lower-case letters, digits and hyphens, 32 at most."""
    got = json.loads(subprocess.run([NODE, "-e", SCREENS, str(JS), BOARD], capture_output=True, text=True, check=True, timeout=60).stdout)
    page = BOARD + "/items/7/answer-frame?lang=en&theme=dark&surface="
    assert got == {"row": page + "sala-progress", "card": page + "sala-chat-card", "sheet": page + "sala-item",
                   "reload": page + "sala-progress", "count": 3}


LOADING = STUB + r"""
const mode = process.argv[3], out = {};
A.strip(node('ul'), [{ id: 'item#7', subject: 'Pick a venue', url: BOARD + '/items/7' }], () => node('li'));
const loading = made.find((n) => n.attrs.class === 'ans-loading');
out.before = loading.hidden;
made.find((n) => n.attrs.class === 'ans-toggle').on.click();
out.waiting = loading.hidden;
out.key = loading.attrs['data-i18n'] || null;
if (mode === 'frame') heard.message({ source: newest().contentWindow, origin: BOARD, data: { source: 'stackshot', kind: 'answer-frame', v: 1, item: '7', state: 'open', height: 300 } });
if (mode === 'silent') timers.forEach((f) => f());
out.after = loading.hidden;
console.log(JSON.stringify(out));
"""


@needs_node
@pytest.mark.parametrize("mode, after", [("none", False), ("frame", True), ("silent", True)])
def test_an_opened_row_shows_a_loading_line_until_its_frame_reports_or_falls_silent(mode, after):
    """A frame that has not reported is hidden, so the opened body must say it is loading instead of showing an empty box."""
    got = json.loads(subprocess.run([NODE, "-e", LOADING, str(JS), BOARD, mode], capture_output=True, text=True, check=True, timeout=60).stdout)
    assert got["before"] is True      # a shut row shows no loading line
    assert got["waiting"] is False    # opened, nothing heard: the loading line stands in the frame's place
    assert got["after"] is after


@needs_node
def test_only_the_address_of_a_boards_item_page_gives_a_frame():
    cases = [
        (BOARD + "/items/42", at(BOARD, "42", "/items/42")),
        (BOARD + "/items/42/", at(BOARD, "42", "/items/42")),
        (BOARD + "/sub/items/tmp-7?x=1#y", at(BOARD, "tmp-7", "/sub/items/tmp-7")),
        (LOCAL + "/items/9", at(LOCAL, "9", "/items/9")),
        (BOARD + "/items/a%23b", at(BOARD, "a#b", "/items/a%23b")),
        # the link the board writes now: the home page with the item open, the item's page under the board's name
        (BOARD + "/?item=demo/42", at(BOARD, "42", "/demo/items/42")),
        (BOARD + "?item=demo/tmp-7", at(BOARD, "tmp-7", "/demo/items/tmp-7")),
        (BOARD + "/?item=demo/a%23b&x=1", at(BOARD, "a#b", "/demo/items/a%23b")),
        (BOARD + "/?item=42", None),
        (BOARD + "/?item=demo/", None),
        (BOARD + "/?item=demo/4/2", None),
        (BOARD + "/?item=../x/4", None),
        (BOARD + "/?other=demo/42", None),
        (BOARD + "/closed?item=demo/42", None),
        (BOARD + "/moves/42", None),
        (BOARD + "/items/", None),
        (BOARD + "/items/42/answer-frame", None),
        (BOARD + "/?next=/items/42", None),
        ("/items/42", None),
        ("javascript:alert(1)//items/42", None),
        ("data:text/html,/items/42", None),
        ("", None),
        (None, None),
    ]
    assert run(address=[u for u, _ in cases])["address"] == [w for _, w in cases]


@needs_node
def test_a_card_is_asked_for_by_a_marker_line_of_its_own_outside_code_and_quotes():
    page = BOARD + "/items/7"
    cases = [
        ("[card: item#7]", [{"i": 0, "url": None, "id": "item#7"}]),
        ("   [card: item#7]  ", [{"i": 0, "url": None, "id": "item#7"}]),
        ("Intro.\n[card: item#7]\nOutro.", [{"i": 1, "url": None, "id": "item#7"}]),
        (f"[card: [item#7]({page})]", [{"i": 0, "url": page, "id": None}]),
        ("[card: item#7]\n[card: item#8]", [{"i": 0, "url": None, "id": "item#7"}, {"i": 1, "url": None, "id": "item#8"}]),
        ("[card: item#8]\n[card: item#7]\n[card: item#8]", [{"i": 0, "url": None, "id": "item#8"}, {"i": 1, "url": None, "id": "item#7"},
                                                               {"i": 2, "url": None, "id": "item#8"}]),
        ("item#7 is ready.", []),                        # a plain mention is no card
        (f"Look at {page}.", []),                         # nor a plain link
        ("item [card: item#7] is ready.", []),           # in a sentence
        ("    [card: item#7]", []),                      # four spaces: an indented code block
        ("> [card: item#7]", []),                         # a quote
        ("- [card: item#7]", []),                         # a list item
        ("`[card: item#7]`", []),                         # inline code
        ("[card: item#7`]", []),                          # a backquote is not a character of an id
        ("[card: item#7", []),                            # still being written
        ("[card: item#7] and more", []),
        ("[card: ]", []),
        ("[card: board 7]", []),
        ("[card: [item#7](ftp://board.example/items/7)]", []),
        ("[card: item#7]]", []),
        ("```\n[card: item#7]\n```", []),                # a fenced block
        ("~~~\n[card: item#7]\n~~~", []),
        ("````\n```\n[card: item#7]\n````\n[card: item#8]", [{"i": 4, "url": None, "id": "item#8"}]),   # closes only with its own length
        ("```\n[card: item#7]", []),                      # a fence that is not closed runs to the end
        ("```\n```\n[card: item#7]", [{"i": 2, "url": None, "id": "item#7"}]),
    ]
    got = run(markers=[t for t, _ in cases])["markers"]
    assert got == [w for _, w in cases], [(c[0], g) for c, g in zip(cases, got) if g != c[1]]


@needs_node
def test_a_reply_reads_without_its_marker_lines_and_its_code_and_quotes_keep_theirs():
    cases = [
        ("Done.\n[card: item#7]\nNext.", "Done.\nNext."),
        ("[card: item#7]", ""),
        ("[card: item#7]\n[card: item#8]\nTwo.", "Two."),
        ("```\n[card: item#7]\n```", "```\n[card: item#7]\n```"),
        ("> [card: item#7]\nText [card: item#7]", "> [card: item#7]\nText [card: item#7]"),
        ("No marker here.", "No marker here."),
    ]
    got = run(hide=[t for t, _ in cases])["hide"]
    assert got == [w for _, w in cases], list(zip(cases, got))


@needs_node
def test_only_the_boards_message_about_the_frames_own_item_is_read_and_its_height_is_held_to_a_range():
    good = {"source": "stackshot", "kind": "answer-frame", "v": 1, "item": "42", "height": 200, "state": "open", "typing": False}

    def one(**over) -> list:
        return [{**good, **over}, "42"]

    states = ["open", "sending", "answered", "changed", "closed", "signed_out"]
    got = run(read=[one(state=s) for s in states])["read"]
    assert got == [{"state": s, "height": 200, "typing": False} for s in states]
    wrong = [one(source="sala"), one(kind="other"), one(v=2), one(v="1"), one(item="43"), one(item=42), one(state="gone"), one(state=None),
             [None, "42"], ["open", "42"], [[good], "42"]]
    assert run(read=wrong)["read"] == [None] * len(wrong)
    press = {"source": "stackshot", "kind": "answer-frame", "v": 1, "item": "42", "event": "pressed"}
    got = run(read=[[press, "42"], [press, "43"], [{**press, "source": "sala"}, "42"]])["read"]
    assert got == [{"pressed": True}, None, None]
    heights = [(1, 40), (40, 40), (199.2, 200), (2000, 2000), (10 ** 9, 2000), (0, None), (-3, None), ("300", None), (None, None)]
    got = run(read=[one(height=h) for h, _ in heights])["read"]
    assert [m["height"] for m in got] == [w for _, w in heights]
    assert [m["typing"] for m in run(read=[one(typing=True), one(typing="yes"), one(typing=1)])["read"]] == [True, False, False]


LEGACY = """globalThis.window = {}; eval(require('fs').readFileSync(process.argv[1], 'utf8'));
const f = window.SalaAnswerFrame.legacyId, c = JSON.parse(require('fs').readFileSync(0, 'utf8'));
console.log(JSON.stringify(c.map(([id, ids]) => f(id, ids))));"""


OLD = "bo" + "ard"  # the older id form, built at run time so no literal old id sits in this public file


@needs_node
def test_a_marker_names_its_item_by_either_form_of_the_id():
    """ops#9001 and the older form of 9001 both make a card; an old marker finds the one listed item that carries its number under a board's name."""
    both = run(markers=[f"[card: ops#9001]\n[card: {OLD}#9001]\n[card: ops#9001x]"])["markers"][0]
    assert both == [{"i": 0, "url": None, "id": "ops#9001"}, {"i": 1, "url": None, "id": f"{OLD}#9001"}, {"i": 2, "url": None, "id": "ops#9001x"}]
    cases = [
        [f"{OLD}#9001", ["ops#9001", "ops#7"]],        # the old form finds the named one
        [f"{OLD}#9001", ["ops#9001", "desk#9001"]],    # two boards carry that number: no guess
        [f"{OLD}#9001", ["ops#7"]],                    # none
        [f"{OLD}#9001", [f"{OLD}#9001"]],              # an item that still carries the old form is found as itself
        ["ops#9001", ["desk#9001"]],                   # only the old form is matched by number
        [f"{OLD}#20", ["ops#9001", "ops#120"]],        # a number, not a prefix or a suffix
        [None, ["ops#9001"]],
    ]
    out = subprocess.run([NODE, "-e", LEGACY, str(JS)], input=json.dumps(cases), capture_output=True, text=True, check=True, timeout=60).stdout
    assert json.loads(out) == ["ops#9001", None, None, f"{OLD}#9001", None, None, None]


@needs_node
def test_the_open_rows_link_goes_to_the_items_page():
    cases = [
        # the link the board writes: the home page with the item open, on each of the three boards
        (BOARD + "/?item=alpha/2806", BOARD + "/alpha/items/2806"),
        (BOARD + "/?item=beta-dev/1246", BOARD + "/beta-dev/items/1246"),
        (BOARD + "/?item=gamma-founder/77", BOARD + "/gamma-founder/items/77"),
        (BOARD + "?item=demo/tmp-7", BOARD + "/demo/items/tmp-7"),
        # the item's page under the board's name, and the older page without one
        (BOARD + "/demo/items/42", BOARD + "/demo/items/42"),
        (BOARD + "/demo/items/42/", BOARD + "/demo/items/42"),
        (BOARD + "/items/5", BOARD + "/items/5"),
        (LOCAL + "/items/9", LOCAL + "/items/9"),
        # already the brief page, or no item page at all: as it came
        (BOARD + "/demo/items/42/brief", BOARD + "/demo/items/42/brief"),
        (BOARD + "/moves/6", BOARD + "/moves/6"),
        (BOARD + "/?item=42", BOARD + "/?item=42"),
        ("not a url", "not a url"),
        ("", ""),
    ]
    assert run(brief=[u for u, _ in cases])["brief"] == [w for _, w in cases]


# ── a step's words, in the card and in the open strip row ───────────────────────
STEPS = STUB + r"""
document.createTextNode = (t) => ({ text: t });
const mode = process.argv[3], out = {};
let flying = 0, peak = 0;
const asked = [];
globalThis.apiFetch = async (url) => {
  asked.push(url);
  flying++; peak = Math.max(peak, flying);
  await new Promise((r) => setImmediate(r));
  flying--;
  if (mode === 'down') return { ok: false, status: 502, json: async () => ({}) };
  return { ok: true, status: 200, json: async () => ({ step: 'Run the check in /srv/u/alpha' }) };
};
const rows = [];
for (let i = 1; i <= 30; i++) rows.push({ id: 'item#' + i, subject: 'Step ' + i, url: BOARD + '/items/' + i, kind: 'step' });
rows.push({ id: 'item#31', subject: 'Pick one', url: BOARD + '/items/31', kind: 'decision' });
A.strip(node('ul'), rows, () => node('li'));
const text = rows.map((r) => '[card: ' + r.id + ']').join('\n');
const messages = [{ uuid: 'u1', role: 'assistant', blocks: [{ kind: 'text', text }] }];
A.thread(messages, () => {});
out.frames = frames().length;
const settle = async () => { for (let i = 0; i < 200; i++) await new Promise((r) => setImmediate(r)); };
(async () => {
  await settle();
  A.thread(messages, () => {});
  A.show('item#1');
  await settle();
  out.asked = asked.length;
  out.distinct = new Set(asked).size;
  out.peak = peak;
  out.first = asked[0];
  console.log(JSON.stringify(out));
})();
"""


def steps(mode: str) -> dict:
    return json.loads(subprocess.run([NODE, "-e", STEPS, str(JS), BOARD, mode], capture_output=True, text=True, check=True, timeout=60).stdout)


@needs_node
@pytest.mark.parametrize("mode", ["up", "down"])
def test_thirty_step_cards_read_each_item_once_two_at_a_time_and_make_no_frame_for_a_step(mode):
    """A chat of 30 step cards is 30 reads of the item's own read at most, 2 in flight, none again within the server's 15 s, and a card of a step never holds a frame
    (the one decision in the list does). A board that cannot be read changes nothing but the words."""
    got = steps(mode)
    assert got["frames"] == 1, got
    assert got["asked"] == got["distinct"] == 30 and got["peak"] <= 2, got
    assert got["first"] == "api/v3/item/1", got


@needs_node
def test_the_words_of_a_step_are_split_at_its_links_and_a_read_is_asked_by_the_items_number():
    program = STUB + r"""
    const A2 = window.SalaAnswerFrame;
    console.log(JSON.stringify({
      parts: A2.stepParts('Open [the page](https://x.example/a) then run it, [no](ftp://x) done'),
      none: A2.stepParts(''), bad: A2.stepParts(null),
      home: A2.readOf('item#7', {}), other: A2.readOf('pier#s7', { ref: 'pier#s7' }), letter: A2.readOf('s9', { ref: 's9', home: true }), id: A2.readOf('tmp-x', {}),
    }));
    """
    got = json.loads(subprocess.run([NODE, "-e", program, str(JS), BOARD], capture_output=True, text=True, check=True, timeout=60).stdout)
    assert got["parts"] == [{"text": "Open "}, {"text": "the page", "url": "https://x.example/a"}, {"text": " then run it, [no](ftp://x) done"}]
    assert got["none"] == got["bad"] == []
    assert got["home"] == {"key": "7", "ref": "", "home": False, "ck": "7"}
    assert got["other"]["key"] == "7" and got["other"]["ref"] == "pier#s7" and got["other"]["ck"] == "pier#s7"
    assert got["letter"]["home"] is True and got["letter"]["ck"] == "~s9"
    assert got["id"] is None


@needs_node
def test_an_ask_line_is_split_at_its_field_names_and_nothing_is_lost():
    full = "Decide: Which venue, see [the plan](https://x.example/p)? \u00b7 Recommend: Hall A \u00b7 Stakes: the demo slips \u00b7 By: 2030-01-02"
    program = STUB + r"""
    const A2 = window.SalaAnswerFrame, f = (p) => p.map((x) => [x.field, x.text]);
    const full = JSON.parse(process.argv[3]);
    console.log(JSON.stringify({
      full: f(A2.askParts(full)), link: A2.askParts(full)[0].parts,
      plain: A2.askParts('Which venue should host the demo?'), bad: A2.askParts('Decide: see [a](ftp://x/y) now').map((x) => x.parts),
      only: f(A2.askParts('Decide: Pick one')), nodate: f(A2.askParts('Decide: Q \u00b7 By: no date')),
      inner: f(A2.askParts('Decide: a \u00b7 b? \u00b7 Stakes: s')), twice: A2.askParts('Decide: a \u00b7 Stakes: s \u00b7 Stakes: t').length,
      empty: A2.askParts(''), none: A2.askParts(null),
    }));
    """
    got = json.loads(subprocess.run([NODE, "-e", program, str(JS), BOARD, json.dumps(full)], capture_output=True, text=True, check=True, timeout=60).stdout)
    assert got["full"] == [["decide", "Which venue, see [the plan](https://x.example/p)?"], ["recommend", "Hall A"], ["stakes", "the demo slips"], ["by", "2030-01-02"]]
    assert got["link"] == [{"text": "Which venue, see "}, {"text": "the plan", "url": "https://x.example/p"}, {"text": "?"}]
    assert got["plain"] == [{"field": "", "text": "Which venue should host the demo?", "parts": [{"text": "Which venue should host the demo?"}]}]
    assert got["bad"] == [[{"text": "see [a](ftp://x/y) now"}]]
    assert got["only"] == [["decide", "Pick one"]]
    assert got["nodate"] == [["decide", "Q"], ["by", "no date"]]
    assert got["inner"] == [["decide", "a \u00b7 b?"], ["stakes", "s"]], "a separator before no field name stays in the question"
    assert got["twice"] == 1, "a field named twice is an unknown shape: one part, whole"
    assert got["empty"][0]["text"] == got["none"][0]["text"] == ""
