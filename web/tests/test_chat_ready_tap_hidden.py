"""The turn a tap on a ready row sends is the page's instruction to the session, and the owner sees a short muted bubble of it instead (node, no browser; the page's side in a
real browser is test_chat_ready_row_tap_ui.py, the server's view of it is test_chat_ready_tap_view.py).

What a wrong answer costs: a bubble of words the owner did not write (the tap's header and its model-facing sentences on the owner's side of the chat), a turn that holds
Hangul (a language hook reads that as the owner writing Korean), a turn the server cannot read back to its line, or a real message of the owner's that changes because it
mentions the tag. Held here:

- the turn text has no Hangul at all, and the page's text is the server's: `readyTapText` round-trips through `ready_tap_line`, the server's constants are the page's words;
- a user turn is a tap's when its text starts with the tag, whatever follows (the older shape with the Korean word and question too); a message that only mentions the tag
  further in is none;
- the short form the page makes (`readyTapShort`) is the server's `ready_tap_short` for every shape, an empty line and the bare tag included;
- the transcript's copy of a tap's turn is drawn as the short bubble (raw shapes and the server's flagged block), and a message that only mentions the tag is a plain bubble;
- the page's own pending turn of a tap is that short bubble in every state (sending, waiting, failed).

All names are invented."""

from __future__ import annotations

import json
import re
import subprocess

from sala_web import app as AP
from sala_web import outbox as OB
from test_addresses import needs_node
from test_addresses import NODE as node

LINE = "research on the cache"
NEW = f"[ready-tap] 09:05 KST ready · {LINE}\n{OB.READY_HINT}"
OLD = ("[ready-tap] 09:05 KST " + OB.READY_WORD_OLD + " · " + LINE + "\n" + OB.READY_ASK_OLD + "\n" + OB.READY_HINT_OLD)
HOME = f"[ready-tap] 09:05 KST ready · demo#2386 · {LINE}\n{OB.READY_HINT}"
DEV = f"[ready-tap] 09:05 KST ready · demo-dev#s441 · {LINE}\n{OB.READY_HINT}"
MENTION = "please look at the [ready-tap] marker in this note"
ARROW = "↩"
APP_JS = (AP.STATIC / "app.js").read_text(encoding="utf-8")
WAITING = json.dumps(str(AP.STATIC / "waiting.js"))


def hangul(text: str) -> bool:
    return any(0x1100 <= ord(c) <= 0x11FF or 0x3130 <= ord(c) <= 0x318F or 0xAC00 <= ord(c) <= 0xD7AF for c in text)


def run(body: str):
    program = f"""global.window = {{}}; global.document = {{ addEventListener() {{}} }};
      require({WAITING});
      global.SalaWaiting = window.SalaWaiting;
""" + body
    r = subprocess.run([node, "-e", program], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def cut(pattern: str) -> str:
    return re.search(pattern, APP_JS, re.S | re.M).group(0)


@needs_node
def test_the_turn_text_has_no_hangul_and_the_page_and_the_server_say_it_the_same_way():
    page = run(f"""const W = window.SalaWaiting;
      console.log(JSON.stringify([W.readyTapText({json.dumps(LINE)}, "09:05 KST"), W.readyTapText("a & <b> \\"c\\"", "Thu, Oct 22, 09:05 KST")]));""")
    assert page[0] == NEW, "the page words the turn as the server's constants say"
    assert not hangul(page[0]) and not hangul(page[1]) and not hangul(OB.READY_HINT) and not hangul(OB.READY_WORD) and not hangul(OB.READY_TAP)
    assert OB.ready_tap_line(page[0]) == LINE
    assert OB.ready_tap_line(page[1]) == 'a & <b> "c"'


def test_the_older_shape_still_names_its_line_and_it_is_the_one_that_has_hangul():
    assert hangul(OLD) and OB.ready_tap_line(OLD) == LINE
    assert OB.ready_tap_line(NEW) == LINE
    for other in (OLD.replace(OB.READY_ASK_OLD, "how is it?"), NEW.replace("ready ·", "finished ·"), NEW + "\nmore"):
        assert OB.ready_tap_line(other) is None, other


@needs_node
def test_a_turn_is_a_taps_when_it_starts_with_the_tag_whatever_follows_and_a_mention_further_in_is_none():
    got = run(f"""const W = window.SalaWaiting;
      console.log(JSON.stringify([{json.dumps(NEW)}, {json.dumps(OLD)}, {json.dumps(HOME)}, {json.dumps(DEV)}, "[ready-tap]", "[ready-tap] anything at all", {json.dumps(MENTION)}, " [ready-tap] x", "", null, "ready-tap", "demo#2386 · x"].map((t) => W.isReadyTapText(t))));""")
    assert got == [True, True, True, True, True, True, False, False, False, False, False, False]


@needs_node
def test_the_short_form_the_page_makes_is_the_servers_for_every_shape():
    cases = [NEW, OLD, HOME, DEV, "[ready-tap]", "[ready-tap] 09:05 KST ready · \n" + OB.READY_HINT, "[ready-tap] 09:05 KST ready · a   b\n" + OB.READY_HINT]
    page = run(f"""const W = window.SalaWaiting; console.log(JSON.stringify({json.dumps(cases)}.map((t) => W.readyTapShort(t))));""")
    assert page == [OB.ready_tap_short(t) for t in cases], page
    assert page == [f"{ARROW} {LINE}", f"{ARROW} {LINE}", f"{ARROW} demo#2386 {LINE}", f"{ARROW} demo-dev#s441 {LINE}", f"{ARROW} ready", f"{ARROW} ready", f"{ARROW} a b"]
    assert not any(hangul(p) for p in page)


def drawn_by_render(texts: list[str], flagged: bool = False) -> list:
    """What renderMessage makes of each user text (node, an `el` that records): [class of the bubble, its text, its link or None], or "plain" for the ordinary bubble."""
    fn = cut(r"^function renderMessage\(.*?\n\}\n")
    helpers = cut(r"^const tapRefUrls = new Map\(\);") + "\n" + cut(r"^const isTapBlock = .*?^\}\n")   # the link table, then the tap helpers beside renderMessage
    return run(f"""
const out = [];
global.matchPending = () => null;
global.dropPending = () => {{}};
global.$ = () => ({{}});
global.linkTarget = () => ({{}});
global.document = {{ addEventListener() {{}}, createTextNode: (t) => ({{ text: t }}) }};
global.el = (tag, attrs = {{}}, ...kids) => ({{ tag, attrs, kids, children: [], append(...k) {{ this.children.push(...k); }}, prepend() {{}} }});
global.copyBar = () => null;
global.appendToChat = (box) => {{ global.lastBox = box; }};
global.thumbs = () => null;
global.SalaQuote = {{ userParts: () => [] }};
global.linkNodes = global.userNodes = () => [];
{helpers}
{fn}
for (const text of {json.dumps(texts)}) {{
  global.lastBox = null;
  renderMessage({{ uuid: "u-1", role: "user", blocks: [{{ kind: "text", text{", tap: true" if flagged else ""} }}] }}, {{ live: true }});
  const b = global.lastBox && global.lastBox.children[0];
  if (!b) {{ out.push("none"); continue; }}
  if (b.attrs.class === "bubble") {{ out.push("plain"); continue; }}
  out.push([b.attrs.class, b.kids.map((k) => (k.text !== undefined ? k.text : k.attrs.text)).join(""), (b.kids.find((k) => k.tag === "a") || {{ attrs: {{ href: null }} }}).attrs.href]);
}}
console.log(JSON.stringify(out));""")


@needs_node
def test_the_transcripts_copy_of_a_tap_is_drawn_as_the_short_bubble_in_every_shape_and_a_mention_is_a_plain_bubble():
    got = drawn_by_render([NEW, OLD, HOME, "[ready-tap]", MENTION, "plain words"])
    short = ["bubble ready-tap"]
    assert got == [short + [f"{ARROW} {LINE}", None], short + [f"{ARROW} {LINE}", None], short + [f"{ARROW} demo#2386 {LINE}", None],
                   short + [f"{ARROW} ready", None], "plain", "plain"], got
    assert not any(hangul(json.dumps(x, ensure_ascii=False)) for x in got)


@needs_node
def test_a_block_the_server_already_shortened_is_the_short_bubble_and_a_typed_arrow_without_the_flag_is_plain():
    assert drawn_by_render([f"{ARROW} demo#1 the line"], flagged=True) == [["bubble ready-tap", f"{ARROW} demo#1 the line", None]]
    assert drawn_by_render([f"{ARROW} typed by the owner"]) == ["plain"]


@needs_node
def test_the_pending_turn_of_a_tap_is_the_short_bubble_in_every_state_and_a_plain_message_is_not():
    fn = cut(r"^function pendingNode\(p\) \{.*?\n\}\n")
    out = run(f"""
global.tapBubble = (s) => ({{ bubble: s }});
global.el = (tag, attrs = {{}}, ...kids) => {{ if (!String(attrs.class).includes("ready-tap-msg")) throw new Error("not the tap's"); return {{ cls: attrs.class, kids }}; }};
{fn}
const tap = (status, state, text) => ({{ status, state, text, images: [], reply: {{ text: {json.dumps(LINE)}, at: 1, ready: 5 }}, ob: true }});
const res = [];
for (const [s, st, t] of [["sending", undefined, {json.dumps(HOME)}], ["waiting", "queued", {json.dumps(HOME)}], ["failed", undefined, {json.dumps(NEW)}], ["waiting", "held", {json.dumps(OLD)}]]) {{
  const n = pendingNode(tap(s, st, t));
  res.push([n.cls, n.kids[0].bubble]);
}}
let plain = "tap";
try {{ pendingNode({{ status: "waiting", state: "queued", text: "ordinary", images: [], ob: true }}); }} catch (e) {{ plain = "bubble"; }}
console.log(JSON.stringify([res, plain]));""")
    res, plain = out
    assert [r[1] for r in res] == [f"{ARROW} demo#2386 {LINE}", f"{ARROW} demo#2386 {LINE}", f"{ARROW} {LINE}", f"{ARROW} {LINE}"]
    assert all(r[0].startswith("msg user local pending ready-tap-msg") for r in res)
    assert plain == "bubble"


def test_the_fullmatch_takes_the_reference_and_rejects_a_lookalike_and_an_old_bare_number_turn_is_still_read():
    assert OB.ready_tap_ref(HOME) == "demo#2386" and OB.ready_tap_line(HOME) == LINE
    assert OB.ready_tap_ref(DEV) == "demo-dev#s441" and OB.ready_tap_line(DEV) == LINE
    assert OB.ready_tap_ref(NEW) is None and OB.ready_tap_line(NEW) == LINE, "the turn before the reference was added"
    assert OB.ready_tap_ref(OLD) is None and OB.ready_tap_line(OLD) == LINE, "the older Korean turn"
    # not the shape of a tap's turn at all
    for bad in (HOME.replace("ready ·", "finished ·"), HOME + "\nmore", HOME.replace(OB.READY_HINT, "how is it?"), "x" + HOME, HOME.replace("[ready-tap]", "[ready tap]")):
        assert OB.ready_tap_line(bad) is None and OB.ready_tap_ref(bad) is None, bad
    # the shape of a turn, but the reference part is no reference: it stays part of the line, which is then not the row's
    for part in ("2386 · ", "demo# · ", "de mo#2386 · ", "demo#2386 ", "demo#02386 · "):
        turn = f"[ready-tap] 09:05 KST ready · {part}{LINE}\n{OB.READY_HINT}"
        assert OB.ready_tap_ref(turn) is None and OB.ready_tap_line(turn) == part + LINE and not OB.ready_tap_names(turn, LINE), part
