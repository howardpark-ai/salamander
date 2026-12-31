"""A tap on a decision card in the chat, the page's side (static/chatanswer.js, chatanswer.css, the two string tables), without a browser.

What is held:
  - the choices a card offers (tapOptions, run in node): the labels the board sent, the recommended one marked whatever its case and spacing, the
    recommended one alone when the board sent no labels, none when there is nothing to offer (the free text is always there);
  - the body a tap posts (tapBody): exactly one of `choice` and `text`, trimmed, with the ask's reference, and nothing when either is missing;
  - the tap is behind the page's own mark (data-tap), posts to one address only (the item's `/answer`, JSON, the page's own origin) and reads the
    ask again, not the server's copy, after a 409;
  - the strings it shows are in both tables and the Korean ones are escapes (test_i18n holds the rest);
  - every rule of its sheet stays under the chat session's body class (test_chat_answer holds the sheet's general rule).

What a wrong answer costs: a tap that sends a different pick than the one pressed, an answer posted without the ask it answers, a card that shows
buttons when the flag is off. Names are invented."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from sala_web.app import STATIC

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")
JS = STATIC / "chatanswer.js"
SOURCE = JS.read_text(encoding="utf-8")
KEYS = ["tapFailed", "tapOther", "tapRec", "tapRefused", "tapSend", "tapStale"]

PROGRAM = r"""
const fs = require('fs');
globalThis.window = {};
eval(fs.readFileSync(process.argv[1], 'utf8'));
const { tapOptions, tapBody } = window.SalaAnswerFrame;
const c = JSON.parse(fs.readFileSync(0, 'utf8'));
console.log(JSON.stringify({ options: c.options.map(([a, o]) => tapOptions(a, o)), body: c.body.map(([k, v, r]) => tapBody(k, v, r)) }));
"""


def run(options=(), body=()) -> dict:
    out = subprocess.run([NODE, "-e", PROGRAM, str(JS)], input=json.dumps({"options": list(options), "body": list(body)}),
                         capture_output=True, text=True, check=True, timeout=60).stdout
    return json.loads(out)


ASK = "Decide: which lanterns? · Recommend: Paper lanterns · Stakes: low · By: no date"


@needs_node
def test_the_recommended_choice_is_marked_whatever_its_case_and_spacing():
    got = run(options=[[ASK, ["Glass", "  paper   LANTERNS ", 7, ""]]])["options"][0]
    assert got == [{"label": "Glass", "rec": False}, {"label": "  paper   LANTERNS ", "rec": True}]


@needs_node
def test_a_board_that_sends_no_labels_still_offers_the_recommended_one():
    got = run(options=[[ASK, []], [ASK, None], ["Decide: which lanterns?", []], ["", ["Yes", "No"]]])["options"]
    assert got == [[{"label": "Paper lanterns", "rec": True}], [{"label": "Paper lanterns", "rec": True}], [],
                   [{"label": "Yes", "rec": False}, {"label": "No", "rec": False}]]


@needs_node
def test_a_tap_posts_one_pick_and_the_ask_it_answers():
    got = run(body=[["choice", " Glass ", "r1"], ["text", "Neither", "r1"], ["choice", "", "r1"], ["choice", "Glass", ""], ["choice", "Glass", None],
                    ["other", "Glass", "r1"], ["text", 3, "r1"]])["body"]
    assert [json.loads(b) if b else b for b in got] == [{"choice": "Glass", "ref": "r1"}, {"text": "Neither", "ref": "r1"}, None, None, None, None, None]


def test_the_tap_is_behind_the_pages_mark_and_posts_to_one_address():
    assert 'document.documentElement.dataset.tap === "1"' in SOURCE
    assert len(re.findall(r"\btapOn\(\)", SOURCE)) == 1                                   # the one place the card asks whether it can be tapped
    posts = re.findall(r"fetch\(\"api/v3/item/\" \+ encodeURIComponent\(it\.id\) \+ \"/answer\", \{ method: \"POST\", headers: \{ \"Content-Type\": \"application/json\" \}", SOURCE)
    assert len(posts) == 1 and len(re.findall(r"method: \"POST\"", SOURCE)) == 1


def test_the_cards_class_toggles_are_given_a_boolean_never_a_missing_value():
    """classList.toggle(name, undefined) flips the class instead of setting it, so a card with no tap state (the flag off) lost its plain look every other paint."""
    body = SOURCE[SOURCE.index("function paintCard(c)"):]
    body = body[:body.index("\n  }\n")]
    assert "const off = plain(it, c.box) || !!tap || !!c.tapDone;" in body


def test_a_refused_tap_reads_the_ask_again_from_the_board_not_the_copy():
    assert '"fresh=1"' in SOURCE and 'code === "stale"' in SOURCE and "e.fresh = true; e.at = 0;" in SOURCE


# tapSend as the module has it, run over one stubbed answer of the server: what the card holds afterwards
SEND = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const from = src.indexOf('const TAP_NOTES'), to = src.indexOf('function tapControls');
const [status, doc] = JSON.parse(fs.readFileSync(0, 'utf8'));
const it = { id: 'pier#7' }, c = { tapView: { note: '' } };
const body = src.slice(from, to) + '; return { tapSend, TAP_NOTES };';
const send = new Function('fetch', 'tapBody', 'repaint', 'refresh', 'items', body)(
  async () => ({ ok: status === 200, status, json: async () => doc }), () => '{}', () => {}, () => {}, new Map());
const held = () => ({ done: !!c.tapDone, busy: !!c.tapBusy, key: send.TAP_NOTES[c.tapView.note] || '' });
send.tapSend(c, it, { ref: 'r1' }, 'choice', 'Glass').then(() => console.log(JSON.stringify(held())));
"""


@needs_node
@pytest.mark.parametrize("status,doc,done,key", [
    (502, {"ok": False, "code": "refused"}, False, "chat.answer.tapRefused"),
    (502, {"ok": False, "code": "unreachable"}, False, "chat.answer.tapFailed"),
    (409, {"ok": False, "code": "stale"}, False, "chat.answer.tapStale"),
    (200, {"ok": True, "code": "sent"}, True, ""),
])
def test_a_refused_tap_never_looks_sent_and_says_where_to_answer(status, doc, done, key):
    argv, answer = [NODE, "-e", SEND, str(JS)], json.dumps([status, doc])
    out = subprocess.run(argv, input=answer, capture_output=True, text=True, check=True, timeout=60).stdout
    assert json.loads(out) == {"done": done, "busy": False, "key": key}


def test_the_strings_are_in_both_tables_and_the_korean_ones_are_escapes():
    en = (STATIC / "i18n-en.js").read_text(encoding="utf-8")
    ko = (STATIC / "i18n-ko.js").read_bytes().decode("ascii")        # ASCII alone: Hangul is written as \u escapes
    for k in KEYS:
        assert re.search(rf'"chat\.answer\.{k}": ".+",', en), k
        assert re.search(rf'"chat\.answer\.{k}": "(\\u[0-9a-f]{{4}}|[ .,?!{{}}a-z])+",', ko), k
        assert f"chat.answer.{k}" in SOURCE, k


def test_every_rule_of_the_taps_styles_is_under_the_chat_sessions_body_class():
    css = (STATIC / "chatanswer.css").read_text(encoding="utf-8")
    rules = [line for line in css.splitlines() if "ans-tap" in line and "{" in line]
    assert len(rules) >= 8
    for line in rules:
        assert line.lstrip().startswith(("body.chat-session #chat > .ans-under", "@media (pointer: coarse) { body.chat-session #chat > .ans-under")), line
