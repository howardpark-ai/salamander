"""What a browser is given of a tap on a ready row: the owner's short form, never the page's instruction to the session (no browser, no pane).

A tap sends the session a turn (`[ready-tap] <time> ready · <ref> · <line>` and two English sentences, outbox.READY_TAP). The owner sees a short bubble of it instead
("↩ <ref> <line>", outbox.ready_tap_short). The stored transcript and what the session reads stay as they are; every answer that returns turns to a browser goes through
`outbox.tap_view`, and the strip never makes a row of the turn. What a wrong answer costs: a page opened before this change (it still sends the older Korean shape) shows the
raw turn, the search tab shows it, the strip shows a "Working" row whose title is the tag. Held here:

- `ready_tap_short` for the new shape, the older Korean shape, a turn with and without a board reference, an empty line and the bare tag; a text that is no tap's is None;
- `tap_view` copies and never changes a cached message, flags the block (`tap`), leaves an assistant's answer that quotes the tap, a message that only mentions the tag and
  every other block alone;
- an older-shape tap from a stale tab is stored and typed in the current shape, with the same time and line, and holds no Hangul (`normalize_tap`, POST /api/outbox/<name>);
- GET /api/s/<pid>/transcript (the plain view and the chat view, a page of the end and one around a line) and the search's snippets show the short form, while the file holds
  the turn untouched;
- the strip: `chatpending.asked` makes no row of a tap's turn (either shape) and still makes one of a message; GET /api/chat has no row that holds the tag after a tap.

All names are invented."""

from __future__ import annotations

import json
import os
import time

from sala_web import chatpending as PD
from sala_web import chatturns as CT
from sala_web import outbox as OB
from sala_web import search as SE
from test_chat_ready_tap import HINT, LINE, OLD_TURN, TAP, TURN, lines, rows  # noqa: F401  (lines: a fixture)
from test_chatturns import assistant, human
from test_outbox_send import NAME, SID, append, env, iso, transcript, until, user_line  # noqa: F401  (env: a fixture)

ARROW = "↩"
HOME_TURN = f"[ready-tap] 09:05 KST ready · demo#2386 · {LINE}\n{HINT}"
LEAK = ("[ready-tap]", "The owner tapped", OB.READY_ASK_OLD, OB.READY_WORD_OLD)


def hangul(text: str) -> bool:
    return any(0x1100 <= ord(c) <= 0x11FF or 0x3130 <= ord(c) <= 0x318F or 0xAC00 <= ord(c) <= 0xD7AF for c in text)


def test_the_short_form_for_every_shape():
    assert OB.ready_tap_short(TURN) == f"{ARROW} {LINE}"
    assert OB.ready_tap_short(OLD_TURN) == f"{ARROW} {LINE}", "the older Korean shape"
    assert OB.ready_tap_short(HOME_TURN) == f"{ARROW} demo#2386 {LINE}"
    assert OB.ready_tap_short(f"[ready-tap] 09:05 KST ready · demo-dev#s441 · {LINE}\n{HINT}") == f"{ARROW} demo-dev#s441 {LINE}"
    assert OB.ready_tap_short(f"[ready-tap] 09:05 KST ready · a   spaced \t line\n{HINT}") == f"{ARROW} a spaced line"


def test_an_empty_line_and_a_turn_of_no_known_shape_fall_back_to_the_word_ready():
    for text in ("[ready-tap]", "[ready-tap] anything at all", f"[ready-tap] 09:05 KST ready · \n{HINT}", f"[ready-tap] 09:05 KST ready · {LINE}\nnot the hint"):
        assert OB.ready_tap_short(text) == f"{ARROW} ready", text


def test_a_text_that_is_no_taps_turn_has_no_short_form():
    for text in ("", "plain words", " [ready-tap] x", "please look at the [ready-tap] marker", ARROW + " typed"):
        assert OB.ready_tap_short(text) is None, text


def test_no_short_form_holds_the_tag_the_sentences_or_the_old_korean():
    for t in (TURN, OLD_TURN, HOME_TURN, "[ready-tap]"):
        short = OB.ready_tap_short(t)
        assert short.startswith(ARROW) and not any(x in short for x in LEAK) and not hangul(short), short


def msg(role: str, *blocks: dict, uuid: str = "m-1") -> dict:
    return {"uuid": uuid, "role": role, "ts": "2026-12-03T09:05:00.000Z", "blocks": list(blocks)}


def test_tap_view_changes_a_copy_flags_the_block_and_leaves_everything_else_alone():
    tap = msg("user", {"kind": "text", "text": OLD_TURN, "truncated": False}, {"kind": "image", "url": "x"}, uuid="u-tap")
    plain = msg("user", {"kind": "text", "text": "please look at the [ready-tap] marker"}, uuid="u-plain")
    quote = msg("assistant", {"kind": "text", "text": TURN}, uuid="a-quote")
    note = msg("user", {"kind": "notice", "label": "n", "text": TURN}, uuid="u-note")
    before = json.dumps([tap, plain, quote, note], sort_keys=True)
    got = OB.tap_view([tap, plain, quote, note])
    assert json.dumps([tap, plain, quote, note], sort_keys=True) == before, "the messages it was given (they may be cached) are not changed"
    assert got[0]["blocks"][0] == {"kind": "text", "text": f"{ARROW} {LINE}", "truncated": False, "tap": True} and got[0]["blocks"][1] == {"kind": "image", "url": "x"}
    assert got[1:] == [plain, quote, note], "a mention, an assistant's answer that quotes the tap (not filtered) and a notice are not touched"
    assert OB.tap_view([]) == []


def test_an_older_shape_tap_is_normalized_to_the_current_shape_and_nothing_else_is_changed():
    assert OB.normalize_tap(OLD_TURN) == TURN
    assert not hangul(OB.normalize_tap(OLD_TURN))
    assert OB.ready_tap_line(OB.normalize_tap(OLD_TURN)) == LINE
    for text in (TURN, HOME_TURN, "plain words", OLD_TURN + "\nmore", OLD_TURN.replace(OB.READY_ASK_OLD, "how is it?")):
        assert OB.normalize_tap(text) == text


def test_a_tap_from_a_stale_tab_is_stored_and_typed_in_the_current_shape(env, lines):
    r = env.post(OLD_TURN, reply=TAP, cid="c1")
    assert r.status_code == 200, r.text
    m = r.json()["message"]
    assert m["text"] == TURN and m["reply"] == TAP and env.pane.submitted == [TURN], "the session never receives the old Korean question"
    assert not any(hangul(t) for t in env.pane.submitted)
    assert rows(env)[LINE]["tapped"] is True, "the row is found by its line as before"
    append(transcript(env), [user_line(TURN, m["sentAt"] + 400, "00000000-0000-4000-8000-000000000011")])
    assert until(lambda: env.states() == [(TURN, "delivered", None)]), env.states()


def with_taps(env) -> None:
    now = int(time.time() * 1000)
    human_line = lambda text, ms, uuid: {**user_line(text, ms, uuid), "origin": {"kind": "human"}, "promptSource": "typed"}   # noqa: E731
    append(transcript(env), [human_line("a first question", now - 9000, "u-1"),
                             {"type": "assistant", "uuid": "a-1", "timestamp": iso(now - 8000), "sessionId": SID,
                              "message": {"role": "assistant", "stop_reason": "end_turn", "content": [{"type": "text", "text": "A first answer."}]}},
                             human_line(OLD_TURN, now - 7000, "u-old"), human_line(HOME_TURN, now - 5000, "u-home")])


def shown_users(doc: dict) -> list[str]:
    return [b["text"] for m in doc["messages"] if m["role"] == "user" for b in m["blocks"] if b.get("kind") == "text"]


def test_the_transcript_answers_show_the_short_form_and_the_file_keeps_the_turn(env):
    env.register("idle")
    with_taps(env)
    for query in ("?all=1", "?all=1&n=2", ""):
        doc = env.client.get(f"/api/s/{os.getpid()}/transcript{query}").json()
        users = shown_users(doc)
        assert f"{ARROW} {LINE}" in users or f"{ARROW} demo#2386 {LINE}" in users, (query, users)
        assert not any(x in t for t in users for x in LEAK), (query, users)
    doc = env.client.get(f"/api/s/{os.getpid()}/transcript?all=1").json()
    assert shown_users(doc) == ["a first question", f"{ARROW} {LINE}", f"{ARROW} demo#2386 {LINE}"]
    flagged = [b.get("tap") for m in doc["messages"] for b in m["blocks"] if b.get("kind") == "text" and m["role"] == "user"]
    assert flagged == [None, True, True]
    raw = transcript(env).read_text()
    assert "[ready-tap] 09:05 KST" in raw and OB.READY_HINT_OLD in raw and "The owner tapped this ready row" in raw, "the stored transcript is untouched"


def test_a_page_around_a_line_and_the_page_after_a_cursor_show_the_short_form(env):
    env.register("idle")
    with_taps(env)
    path = transcript(env)
    at = path.read_text().index('"uuid": "u-old"')
    start = path.read_text().rfind("\n", 0, at) + 1
    for query in (f"?all=1&around={start}", "?all=1&after=0"):
        users = shown_users(env.client.get(f"/api/s/{os.getpid()}/transcript{query}").json())
        assert users and not any(x in t for t in users for x in LEAK), (query, users)


def test_the_search_finds_and_shows_a_tap_as_the_owner_sees_it():
    line = {"type": "user", "uuid": "u-1", "message": {"role": "user", "content": TURN}}
    got = list(SE.entries(line))
    assert got == [("messages", "", f"{ARROW} {LINE}")], got
    old = {"type": "user", "uuid": "u-2", "message": {"role": "user", "content": [{"type": "text", "text": OLD_TURN}]}}
    assert list(SE.entries(old)) == [("messages", "", f"{ARROW} {LINE}")]
    assert list(SE.entries({"type": "assistant", "uuid": "a", "message": {"role": "assistant", "content": [{"type": "text", "text": TURN}]}})) == [("messages", "", TURN)], "an answer's text is not filtered"


def test_a_tap_is_no_asked_row_in_either_shape_and_a_message_still_is():
    for turn in (TURN, OLD_TURN, HOME_TURN, "[ready-tap]"):
        assert PD.asked(CT.build_turns([human("A question", 1), assistant("An answer.", 2), human(turn, 3)])) is None, turn
    assert PD.asked(CT.build_turns([human("A question", 1), assistant("An answer.", 2), human(TURN, 3), assistant("Now it is ready.", 4)])) is None, "answered: no row either way"
    got = PD.asked(CT.build_turns([human(TURN, 1), assistant("Now it is ready.", 2), human("Is the deck done?", 3)]))
    assert got is not None and got["text"] == "Is the deck done?", "a real message after a tap is a row as before"
    mention = PD.asked(CT.build_turns([human("please look at the [ready-tap] marker", 3)]))
    assert mention is not None and mention["text"] == "please look at the [ready-tap] marker"


def test_the_strips_rows_hold_no_tap_after_a_tap(env, lines):
    env.register("busy")
    with_taps(env)
    doc = env.client.get("/api/chat").json()
    assert not any(x in json.dumps(doc["motion"], ensure_ascii=False) for x in LEAK), doc["motion"]
    assert not any(r.get("derived") == "asked" for r in doc["motion"]), doc["motion"]
