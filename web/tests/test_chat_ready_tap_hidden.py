"""The turn a tap on a ready row sends is the page's instruction to the session, not the owner's words (node, no browser; the page's side in a real
browser is test_chat_ready_row_tap_ui.py).

What a wrong answer costs: a bubble of words the owner did not write (the tap's header and its model-facing sentences on the owner's side of the chat), a turn that holds
Hangul (a language hook reads that as the owner writing Korean), a turn the server cannot read back to its line, or a real message of the owner's that vanishes because it
mentions the tag. Held here:

- the turn text has no Hangul at all, and the page's text is the server's: `readyTapText` round-trips through `ready_tap_line`, the server's constants are the page's words;
- a user turn is a tap's when its text starts with the tag, whatever follows (the older shape with the Korean word and question too); a message that only mentions the tag
  further in is none;
- the transcript's copy of a tap's turn is not drawn (new shape, old shape), and a message that only mentions the tag is;
- the page's own pending turn of a tap is an empty hidden node in both its states (sending, waiting), never a bubble; a plain message's is a bubble.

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
MENTION = "please look at the [ready-tap] marker in this note"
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
      console.log(JSON.stringify([{json.dumps(NEW)}, {json.dumps(OLD)}, "[ready-tap]", "[ready-tap] anything at all", {json.dumps(MENTION)}, " [ready-tap] x", "", null, "ready-tap"].map((t) => W.isReadyTapText(t))));""")
    assert got == [True, True, True, True, False, False, False, False, False]


@needs_node
def test_the_transcripts_copy_of_a_tap_is_not_drawn_in_either_shape_and_a_message_that_only_mentions_the_tag_is():
    fn = cut(r"^function renderMessage\(.*?\n\}\n")
    got = run(f"""
const drawn = [], matched = [];
global.matchPending = (m) => {{ matched.push(m.uuid); return null; }};
global.dropPending = () => {{}};
global.$ = () => ({{}});
global.el = (...a) => {{ drawn.push(1); throw new Error("drawn"); }};
{fn}
const out = [];
for (const text of [{json.dumps(NEW)}, {json.dumps(OLD)}, "[ready-tap]", {json.dumps(MENTION)}, "plain words"]) {{
  const before = drawn.length;
  let ret = null;
  try {{ ret = renderMessage({{ uuid: "u-1", role: "user", blocks: [{{ kind: "text", text }}] }}, {{ live: true }}); }} catch (e) {{ ret = "drawn"; }}
  out.push([ret, drawn.length > before]);
}}
console.log(JSON.stringify([out, matched.length]));""")
    out, matched = got
    assert out == [[False, False], [False, False], [False, False], ["drawn", True], ["drawn", True]], out
    assert matched == 5, "a pending bubble of the page is still matched and dropped by the transcript's copy"


@needs_node
def test_the_pending_turn_of_a_tap_is_an_empty_hidden_node_in_both_states_and_a_plain_message_is_a_bubble():
    fn = cut(r"^function pendingNode\(p\) \{.*?\n\}\n")
    got = run(f"""
const calls = [];
global.el = (tag, attrs = {{}}, ...kids) => {{ calls.push([tag, attrs.class || "", attrs.hidden === true]); if (!attrs.hidden) throw new Error("bubble"); return {{ tag, attrs, kids }}; }};
{fn}
const tap = (status, state) => ({{ status, state, text: {json.dumps(NEW)}, images: [], reply: {{ text: {json.dumps(LINE)}, at: 1, ready: 5 }}, ob: true }});
const out = [];
for (const p of [tap("sending"), tap("waiting", "queued"), tap("waiting", "held"), tap("failed"),
                 {{ status: "waiting", state: "queued", text: "ordinary", images: [], ob: true }}, {{ status: "sending", text: {json.dumps(NEW)}, images: [] }}]) {{
  let node = null;
  try {{ node = pendingNode(p); }} catch (e) {{ node = "bubble"; }}
  out.push(node === "bubble" ? "bubble" : [node.attrs.class, node.attrs.hidden, node.kids.length]);
}}
console.log(JSON.stringify(out));""")
    hold = ["ready-tap-hold", True, 0]
    assert got == [hold, hold, hold, hold, "bubble", hold], got


HOME = f"[ready-tap] 09:05 KST ready · demo#2386 · {LINE}\n{OB.READY_HINT}"
DEV = f"[ready-tap] 09:05 KST ready · demo-dev#s441 · {LINE}\n{OB.READY_HINT}"


@needs_node
def test_a_board_qualified_turn_is_a_tap_too_and_is_never_drawn_and_its_old_bare_shape_still_is():
    got = run(f"""const W = window.SalaWaiting;
      console.log(JSON.stringify([{json.dumps(HOME)}, {json.dumps(DEV)}, {json.dumps(NEW)}, {json.dumps(OLD)}, "demo#2386 · {LINE}"].map((t) => W.isReadyTapText(t))));""")
    assert got == [True, True, True, True, False]
    assert not hangul(HOME) and not hangul(DEV)
    fn = cut(r"^function renderMessage\(.*?\n\}\n")
    drawn = run(f"""
const drawn = [];
global.matchPending = () => null;
global.dropPending = () => {{}};
global.$ = () => ({{}});
global.el = () => {{ drawn.push(1); throw new Error("drawn"); }};
{fn}
const out = [];
for (const text of [{json.dumps(HOME)}, {json.dumps(DEV)}, {json.dumps(NEW)}, {json.dumps(OLD)}]) {{
  try {{ out.push(renderMessage({{ uuid: "u-1", role: "user", blocks: [{{ kind: "text", text }}] }}, {{ live: true }})); }} catch (e) {{ out.push("drawn"); }}
}}
console.log(JSON.stringify([out, drawn.length]));""")
    assert drawn == [[False, False, False, False], 0], drawn


@needs_node
def test_the_pending_turn_names_its_item_and_stays_a_hidden_node_and_the_tap_is_found_by_its_reply_whatever_the_text():
    got = run(f"""const W = window.SalaWaiting;
      console.log(JSON.stringify([{json.dumps(HOME)}, {json.dumps(OLD)}].map((t) => W.isReadyTap({{ text: t }}))));""")
    assert got == [True, True]
    fn = cut(r"^function pendingNode\(p\) \{.*?\n\}\n")
    out = run(f"""
global.el = (tag, attrs = {{}}, ...kids) => {{ if (!attrs.hidden) throw new Error("bubble"); return {{ tag, attrs, kids }}; }};
{fn}
const res = [];
for (const t of [{json.dumps(HOME)}, {json.dumps(DEV)}, {json.dumps(OLD)}]) {{
  const n = pendingNode({{ status: "waiting", state: "queued", text: t, images: [], reply: {{ text: {json.dumps(LINE)}, at: 1, ready: 5 }}, ob: true }});
  res.push([n.attrs.class, n.attrs.hidden, n.kids.length]);
}}
console.log(JSON.stringify(res));""")
    assert out == [["ready-tap-hold", True, 0]] * 3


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
