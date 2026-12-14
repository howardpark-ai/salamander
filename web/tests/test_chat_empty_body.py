"""A reply of a turn the owner did not start whose body is empty after the reply-class label and the footer is drawn nowhere and leaves no record row.

The footer is the Write-up / Board / Page notes a session ends a reply with (`splitFooter` in shared.js; its Python twin is chatturns.split_footer). A reply
that is only the label plus those notes has nothing to read: the chat drew it as a cell with a time and a copy button. chatkeep.is_stub only knew the tiny
"nothing to tell" shapes, so a `Write-up: <any sentence>` footer slipped through. `chatkeep.is_empty_body` is the one rule, `chatkeep.is_void` adds the turn:
a turn the owner started draws as before, empty or not. Held here: the rule over the shapes (and its agreement with splitFooter, run in node), the Keeper
(hidden turn, scheduled turn, plain view, the kept line), the record's delivery events (live capture and backfill), and the strip's void mark.
All texts are made up; Korean is written with chr()."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from sala_web import chatcapture as CAP
from sala_web import chatkeep as CK
from sala_web import chatrecord as RC
from sala_web import chatturns as CT
from test_chatkeep import OWNER, SCHED_PEER, SID, fold, texts
from test_chatturns import assistant, human, peer
from test_reply_footer import (ASK, BLOCK, BOLD_ASK, CODE, LISTED, MIDDLE, ONE_LINE, PAGES, TWO_TAIL, WHOLE, WRITEUP, NODE, SHARED)

KO = "".join(chr(c) for c in (0xC644, 0xB8CC, 0xD588, 0xC2B5, 0xB2C8, 0xB2E4))      # a Korean sentence, "done"
URL = "https://example.test/x"

FOOT_NONE = "Write-up: none, nothing new\nBoard: no change, not touched"
FOOT_SENTENCE = "Write-up: Wrote the plan into the project page.\nBoard:\n- ops#4: no change, reason\n- ops#3: updated, moved to review"
FOOT_LINKS = f"Write-up: Wrote the plan.\nBoard:\n- [ops#4]({URL}): updated, reason\n- [ops#3]({URL}): no change, reason"
FOOT_KO = f"Write-up: {KO}\nBoard: no change, {KO}"

# every shape whose body is empty
EMPTY = [
    "[answer]\n\n" + FOOT_NONE,
    "[pre-answer]\n\n" + FOOT_SENTENCE,
    "[answer]\n\n" + FOOT_LINKS,
    "[pre-answer]\n\n" + FOOT_KO,
    "[answer]\nBoard ops#4: no change, the item is not touched.",
    "[answer]\n\nWrite-up: none.\n\nPage projects/demo: updated.",
    FOOT_SENTENCE,                       # the footer with no label
    "[answer]\n\nWrite-up: none",        # the label and a one-line footer
    "[answer]", "[pre-answer]", "[answer]\n\n", "", "  \n",    # the label alone, nothing
    "**Write-up:** none, nothing new\n**Board:** no change, not touched",
]
# every shape that says something
WITH_BODY = [
    "[answer]\nDone, merged.\n\n" + FOOT_NONE,
    "[pre-answer]\nDone, merged.\n\n" + FOOT_SENTENCE,
    f"[answer]\n{KO}\n\n" + FOOT_KO,
    "Done, merged.",
    "[answer]\nWrite-up: none, nothing new\n\nShould I go on with the second part?",     # the closing ask after the footer is body
    "[answer]\nWrite-up: none, nothing new\nBoard: no change\nI will wait for you.",   # a prose line after the notes is the notes' wrapped line or a tail: words
    "[answer]\nThe Board: column is wrong.",
]


@pytest.mark.parametrize("text", EMPTY)
def test_a_reply_that_is_the_label_and_the_footer_only_has_an_empty_body(text):
    assert CT.is_empty_body(text) is True
    assert CK.is_void(text, "other") is True
    assert CK.is_void(text, "human") is CK.is_stub(CT.unlabeled(text))       # the owner's turn: as before


@pytest.mark.parametrize("text", WITH_BODY)
def test_a_reply_with_words_has_a_body_with_or_without_the_footer(text):
    assert CT.is_empty_body(text) is False
    assert CK.is_void(text, "other") is False


def test_the_stub_is_void_in_any_turn_as_before():
    stub = "[answer]\nNo response requested.\n\n" + FOOT_NONE
    assert CK.is_stub(CT.unlabeled(stub)) and CK.is_void(stub, "human") and CK.is_void(stub, "other")


CASES = [WRITEUP, BLOCK, ONE_LINE, LISTED, PAGES, MIDDLE, WHOLE, CODE, ASK, BOLD_ASK, TWO_TAIL, *EMPTY, *WITH_BODY]


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_split_footer_agrees_with_the_pages_split_footer():
    """The Python twin cuts every case where shared.js cuts: same body, same closing paragraph."""
    unlabeled = [CT.unlabeled(t) for t in CASES]
    out = subprocess.run([NODE, "-e", SHARED + f"\nconsole.log(JSON.stringify({json.dumps(unlabeled)}.map(splitFooter)));"],
                         capture_output=True, text=True, check=True, timeout=30).stdout
    for text, js in zip(unlabeled, json.loads(out)):
        assert CT.split_footer(text) == (js["body"], js["tail"]), text


# ── the Keeper ───────────────────────────────────────────────────────────────
def feed_all(lines, plain=False, draw=frozenset()):
    """The page after the Keeper has read `lines` one by one (the stream's way), kept lines folded."""
    kp = CK.Keeper(SID, OWNER, plain=plain, draw=draw)
    out = []
    for d in lines:
        out += kp.feed(d, False)
    out += kp.flush() if hasattr(kp, "flush") else []
    return fold(out)


def shown(msgs):
    return [texts(m) for m in msgs if m["role"] == "assistant"]


def scheduled(reply_text):
    return [human("Hello", 1), assistant("Hi.", 1), peer(SCHED_PEER, 3), assistant(reply_text, 4)]


HIDDEN = "Another Claude session sent a message:\nfrom: chat-other\n\nFYI"


@pytest.mark.parametrize("text", EMPTY[:4])
def test_an_empty_body_reply_of_a_scheduled_turn_is_not_drawn_in_the_chat_view(text):
    assert shown(feed_all(scheduled(text))) == ["Hi."]


def test_the_same_scheduled_turn_with_a_body_line_is_drawn():
    assert shown(feed_all(scheduled("[answer]\nThe night summary is ready.\n\n" + FOOT_SENTENCE)))[-1].startswith("The night summary is ready.")


@pytest.mark.parametrize("text", EMPTY[:4])
def test_the_plain_view_holds_back_an_empty_body_reply_of_a_turn_the_owner_did_not_start(text):
    lines = [human("Hello", 1), assistant("Hi.", 1), peer(HIDDEN, 3), assistant(text, 4), human("next", 5)]
    assert shown(feed_all(lines, plain=True)) == ["Hi."]


def test_the_plain_view_draws_the_same_turn_with_a_body_line():
    lines = [human("Hello", 1), assistant("Hi.", 1), peer(HIDDEN, 3), assistant("[answer]\nThe build is green.\n\n" + FOOT_SENTENCE, 4), human("next", 5)]
    assert "The build is green." in shown(feed_all(lines, plain=True))[-1]


@pytest.mark.parametrize("text", EMPTY[:4])
def test_an_empty_body_reply_the_causal_rule_draws_is_not_drawn_in_a_hidden_turn(text):
    lines = [human("Hello", 1), assistant("Hi.", 1), peer("Another Claude session sent a message:\nfrom: chat-other\n\nFYI", 3), assistant(text, 4)]
    uuid = lines[-1]["uuid"]
    msgs = feed_all(lines, draw=frozenset({uuid}))
    assert shown(msgs) == ["Hi."]
    kept = [m for m in msgs if m["role"] == CK.KEPT]
    assert len(kept) == 1 and kept[0]["kept"]["open"] is False and kept[0]["kept"]["did"] == ""     # the line closes, with no words of the footer in it


def test_the_same_hidden_turn_with_a_body_line_is_drawn_when_the_causal_rule_draws_it():
    lines = [human("Hello", 1), assistant("Hi.", 1), peer("Another Claude session sent a message:\nfrom: chat-other\n\nFYI", 3),
             assistant("[answer]\nThe build is green.\n\n" + FOOT_SENTENCE, 4)]
    msgs = feed_all(lines, draw=frozenset({lines[-1]["uuid"]}))
    assert shown(msgs)[-1].startswith("The build is green.")


@pytest.mark.parametrize("text", EMPTY[:3])
def test_a_turn_the_owner_started_draws_an_empty_body_reply_as_before(text):
    for plain in (False, True):
        msgs = feed_all([human("What is left?", 1), assistant(text, 2)], plain=plain)
        assert len(shown(msgs)) == 1


def test_the_alert_text_follows_the_same_rule():
    from sala_web import notify as NF
    empty, said = "[answer]\n\n" + FOOT_SENTENCE, "[answer]\nThe build is green.\n\n" + FOOT_SENTENCE
    assert NF.first_line(said, OWNER, "other").startswith("The build is green.")
    assert NF.first_line(empty, OWNER, "other") == ""
    assert NF.first_line(empty, OWNER, "human").startswith("Write-up:")      # a turn he started: as before


# ── the chat record ──────────────────────────────────────────────────────────
def reply_line(text):
    d = assistant(text, 4)
    return d


@pytest.mark.parametrize("text", EMPTY[:4])
def test_a_peer_turns_empty_body_reply_leaves_no_delivery_row_live_and_in_backfill(text):
    lines = [human("Hello", 1), assistant("Hi.", 1), peer("Another Claude session sent a message:\nfrom: chat-other\n\nFYI", 3), reply_line(text)]
    live = [e for e in CAP.events_of(lines) if e["kind"] == "delivery"]
    assert [e["id"] for e in live] == ["d:" + lines[1]["uuid"]]       # only the reply to the owner
    owner_turn = [human("Hello", 1), reply_line(text)]
    assert [e["to"] for e in CAP.events_of(owner_turn) if e["kind"] == "delivery"] == ["human"]      # the owner's turn keeps its row, empty or not


def test_a_peer_turns_reply_with_a_body_keeps_its_row_and_so_does_a_reply_that_answers_inbox_items():
    body = "[answer]\nThe build is green.\n\n" + FOOT_NONE
    lines = [human("Hello", 1), assistant("Hi.", 1), peer("Another Claude session sent a message:\nfrom: chat-other\n\nFYI", 3), reply_line(body)]
    assert [e["to"] for e in CAP.events_of(lines) if e["kind"] == "delivery"] == ["human", "peer"]
    inbox = [e for e in CAP.events_of(lines) if e["kind"] == "inbox_in"][0]["id"]
    empty = [human("Hello", 1), assistant("Hi.", 1), peer("Another Claude session sent a message:\nfrom: chat-other\n\nFYI", 3),
             reply_line("[answer]\n\n" + FOOT_NONE + f"\n<!-- addressed: {inbox} -->")]
    row = [e for e in CAP.events_of(empty) if e["kind"] == "delivery"]
    assert [(e["to"], e["addresses"]) for e in row][-1] == ("peer", [inbox])       # it closes an inbox item: the record keeps that fact


# ── the strip's void mark ────────────────────────────────────────────────────
def test_the_strip_marks_an_empty_body_reply_of_a_hidden_turn_void_and_not_one_of_the_owners_turn(tmp_path):
    from sala_web import stripfacts as SF
    lines = [human("Hello", 1), assistant("[answer]\n\n" + FOOT_SENTENCE, 2),
             peer("Another Claude session sent a message:\nfrom: chat-other\n\nFYI", 3), assistant("[answer]\n\n" + FOOT_SENTENCE, 4),
             peer("Another Claude session sent a message:\nfrom: chat-other\n\nAgain", 5), assistant("[answer]\nThe build is green.", 6)]
    p = tmp_path / "t.jsonl"
    p.write_text("".join(json.dumps(d) + "\n" for d in lines), encoding="utf-8")
    f = SF.read_facts(p, [], 4_000_000_000, None, None)
    by_uuid = {r["uuid"]: r for r in f["replies"]}
    assert [bool(by_uuid[d["uuid"]].get("void")) for d in (lines[1], lines[3], lines[5])] == [False, True, False]


@pytest.fixture(autouse=True)
def _tidy(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)
