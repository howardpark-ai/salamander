"""The chat session's plain view (the transcript and stream read with `?all=1`) draws every row it always drew, but in a turn its owner did not start it leaves out
the model's empty-reply stub (English `No response requested.` or its Korean form, alone or with only the Stop hook's footer) and a reply a Stop hook refused (the
assistant line right before a `Stop hook feedback:` line of the same turn). A reply that opens with the owner's mark, or any reply of a scheduled turn, stays. A turn
the owner started is untouched. The rule is chatkeep's own (Keeper with plain=True: the same turn-start classification and is_stub); the chat view is unchanged.

What a wrong answer costs: a phone view that shows "No response requested." under every task notice, or the same reply twice (refused, then rewritten).
Fixtures are synthetic; the names are invented."""

from __future__ import annotations

import json
import shutil

import pytest

from conftest import NAME, transcript_file
from sala_web import chatkeep as CK
from sala_web import chatthread as CT_THREAD
from sala_web import chatunread as CU
from sala_web import transcript as TR
from test_chatkeep import SID, get_json, pid, texts, write
from test_chatturns import OWNER, assistant, human, peer, tool_result, ts, _id

EN = "No response requested."
KO = "\uc694\uccad\ubc1b\uc740 \uc751\ub2f5\uc740 \uc5c6\uc2b5\ub2c8\ub2e4."     # the Korean sentence for "No response requested." (Hangul is written as escapes)
FOOTER = "Write-up: none, nothing to write\nBoard: no change"


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def task(minute=0):
    return {"type": "user", "uuid": _id(), "timestamp": ts(minute), "origin": {"kind": "task-notification"},
            "message": {"role": "user", "content": "<task-notification>\n<summary>Agent \"x\" finished</summary>\n</task-notification>"}}


def hook(minute=0):
    return {"type": "user", "uuid": _id(), "timestamp": ts(minute), "isMeta": True,
            "message": {"role": "user", "content": "Stop hook feedback:\n[hook]: add a line"}}


def from_peer(text="from: chat-other\n\nBuild green.", minute=0):
    return peer("Another Claude session sent a message:\n" + text, minute)


def plain(tmp_path, lines, n=10_000):
    p = tmp_path / f"{SID}.jsonl"
    write(p, lines)
    msgs, cursor, _end, _kp = CK.read_tail_page(p, SID, OWNER, n, False, plain=True)
    assert cursor == 0
    return p, msgs


def said(msgs, role="assistant"):
    return [texts(m) for m in msgs if m["role"] == role and texts(m)]


def test_a_notice_turn_s_stub_is_not_drawn_and_the_notice_row_stays(tmp_path):
    _, msgs = plain(tmp_path, [human("go", 1), assistant("Started.", 1), task(2), assistant(EN, 3)])
    assert said(msgs) == ["Started."]
    assert any("finished" in json.dumps(m) for m in msgs)       # the pill is still a row
    _, msgs = plain(tmp_path, [task(1), assistant("Looking.", 1, stop="tool_use", tool=True), tool_result(1), assistant(EN, 2)])
    assert said(msgs) == ["Looking."] and len(msgs) >= 3                          # the tool rows and the notice stay


@pytest.mark.parametrize("stub", [EN, KO, EN + "\n\n" + FOOTER, KO + "\n" + FOOTER, "  " + KO + "  "], ids=["en", "ko", "en-footer", "ko-footer", "ko-spaces"])
def test_both_stub_languages_count_with_or_without_the_hook_footer(tmp_path, stub):
    assert CK.is_stub(stub)
    _, msgs = plain(tmp_path, [from_peer(minute=1), assistant(stub, 2)])
    assert said(msgs) == []


def test_a_stub_with_other_words_is_a_reply_and_stays(tmp_path):
    _, msgs = plain(tmp_path, [from_peer(minute=1), assistant(EN + "\nBut item 7 needs a look.", 2)])
    assert said(msgs) == [EN + "\nBut item 7 needs a look."]


def test_a_peer_turn_s_refused_reply_is_dropped_and_its_rewrite_stays(tmp_path):
    lines = [from_peer(minute=1), assistant("First draft of the answer.", 2), hook(3), assistant("Rewritten answer.", 4)]
    _, msgs = plain(tmp_path, lines)
    assert said(msgs) == ["Rewritten answer."]
    assert len([m for m in msgs if m["role"] == "user"]) >= 1            # the peer message row (and the hook's line, as today) stay


def test_a_refused_reply_and_a_rewrite_that_is_a_stub_leave_nothing_to_read(tmp_path):
    _, msgs = plain(tmp_path, [task(1), assistant("Draft.", 2), hook(3), assistant(KO, 4)])
    assert said(msgs) == []


def test_a_reply_for_the_owner_stays_in_a_notice_turn_with_the_mark_as_it_always_drew_it(tmp_path):
    _, msgs = plain(tmp_path, [task(1), assistant(f"[for {OWNER}] The deck is ready.", 2)])
    assert said(msgs) == [f"[for {OWNER}] The deck is ready."]


def test_a_scheduled_turn_keeps_every_reply_even_a_stub(tmp_path):
    lines = [from_peer("from: cron\n\n[scheduled-turn] morning round", 1), assistant("Round done.", 2), hook(3), assistant(EN, 4)]
    _, msgs = plain(tmp_path, lines)
    assert said(msgs) == ["Round done.", EN]


def test_a_turn_the_owner_started_is_unchanged_a_short_reply_and_a_refused_one_stay(tmp_path):
    lines = [human("hi", 1), assistant("ok", 2), hook(3), assistant("Second try.", 4), human("again", 5), assistant(EN, 6)]
    _, msgs = plain(tmp_path, lines)
    assert said(msgs) == ["ok", "Second try.", EN]


def test_the_owner_speaking_into_a_notice_turn_makes_it_his(tmp_path):
    lines = [task(1), assistant("Working.", 1, stop="tool_use", tool=True), human("what is this?", 2), assistant("Draft.", 3), hook(4), assistant("Final.", 5)]
    _, msgs = plain(tmp_path, lines)
    assert said(msgs) == ["Working.", "Draft.", "Final."]


def test_a_hook_line_right_after_a_page_cut_does_not_turn_the_owner_s_turn_into_a_notice_turn(tmp_path):
    # the page starts at the hook's line (as a look back that stops after a closing reply does): the rewrite belongs to the turn the owner started
    p = tmp_path / f"{SID}.jsonl"
    write(p, [hook(3), assistant(EN, 4)])
    msgs, _c, _e, _k = CK.read_tail_page(p, SID, OWNER, 100, False, plain=True)
    assert said(msgs) == [EN]


def test_every_row_the_plain_view_drew_before_is_still_there_except_the_two_kinds(tmp_path):
    lines = [human("go", 1), assistant("Looking.", 1, stop="tool_use", tool=True), tool_result(1), assistant("Done.", 2),
             task(3), assistant(EN, 3), from_peer(minute=4), assistant("Hm.", 4), hook(5), assistant("Hm, final.", 5),
             from_peer("from: chat-third\n\nPing.", 6), assistant(KO, 6)]
    p = tmp_path / f"{SID}.jsonl"
    write(p, lines)
    old, _ = TR.read_tail(p, SID, 1000)
    _, new = plain(tmp_path, lines)
    dropped = [m for m in old if m not in new]
    assert [texts(m) for m in dropped] == [EN, "Hm.", KO]
    assert [m for m in new if m in old] == new and len(new) == len(old) - 3


def test_pages_in_whole_turns_make_the_same_thread_as_one_read(tmp_path):
    lines = []
    for i in range(1, 6):
        lines += [task(i), assistant("Draft %d." % i, i), hook(i), assistant(EN if i % 2 else "Final %d." % i, i)]
    p = tmp_path / f"{SID}.jsonl"
    write(p, lines)
    whole, *_ = CK.read_tail_page(p, SID, OWNER, 10_000, False, plain=True)
    got, cursor, _e, _k = CK.read_tail_page(p, SID, OWNER, 2, False, plain=True)
    while cursor:
        older, cursor, _ = CK.read_before(p, SID, OWNER, cursor, 2, False, plain=True)
        got = older + got
    assert got == whole and said(whole) == ["Final 2.", "Final 4."]


def test_the_stream_holds_a_reply_until_the_next_line_shows_it_was_not_refused(tmp_path):
    p = tmp_path / f"{SID}.jsonl"
    write(p, [from_peer(minute=1)])
    _m, _c, off, kp = CK.read_tail_page(p, SID, OWNER, 100, False, plain=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(assistant("Draft.", 2)) + "\n")
    out, off = CK.read_from(p, kp, off, False)
    assert said(out) == []                                             # held: a hook may refuse it in the next line
    assert said(kp.flush()) == ["Draft."]                              # the stream's next idle look lets it go
    assert kp.flush() == []
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(assistant("Draft two.", 3)) + "\n")
    out, off = CK.read_from(p, kp, off, False)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(hook(4)) + "\n" + json.dumps(assistant("Final.", 5)) + "\n")
    out2, off = CK.read_from(p, kp, off, False)
    assert said(out + out2 + kp.flush()) == ["Final."]


def test_the_chat_view_is_unchanged(tmp_path):
    p = tmp_path / f"{SID}.jsonl"
    write(p, [task(1), assistant(KO, 2), human("x", 3), assistant("y", 4)])
    chat, *_ = CK.read_tail_page(p, SID, OWNER, 100, False)
    assert said(chat) == ["y"]


def legacy_hook(minute=0):
    """A user line that starts with the hook's words but is no meta line (no isMeta, no origin): not the Stop hook's feedback."""
    d = hook(minute)
    del d["isMeta"]
    return d


def test_a_line_with_the_hook_s_words_that_is_no_meta_line_does_not_refuse_the_reply_before_it(tmp_path):
    _, msgs = plain(tmp_path, [from_peer(minute=1), assistant("First draft.", 2), legacy_hook(3), assistant("Second.", 4)])
    assert said(msgs) == ["First draft.", "Second."]
    refused = dict(hook(3), origin={"kind": "peer"})            # a meta line that has an origin is not the hook's either
    _, msgs = plain(tmp_path, [from_peer(minute=1), assistant("First draft.", 2), refused, assistant("Second.", 4)])
    assert said(msgs) == ["First draft.", "Second."]


# ── the Korean stub in the chat view, the chat thread and the unread count ────
def chat_view(tmp_path, lines):
    p = tmp_path / f"{SID}.jsonl"
    write(p, lines)
    msgs, cursor, _e, _k = CK.read_tail_page(p, SID, OWNER, 10_000, False)
    assert cursor == 0
    return p, msgs


def thread_of(tmp_path, lines):
    p = tmp_path / f"{SID}.jsonl"
    write(p, lines)
    msgs, cursor, _e, _s = CT_THREAD.read_tail_page(p, SID, OWNER, 10_000)
    assert cursor == 0
    return p, msgs


@pytest.mark.parametrize("starter", [task, from_peer], ids=["task", "peer"])
def test_the_korean_stub_of_a_task_or_peer_turn_is_no_kept_reply_no_thread_row_and_no_unread(tmp_path, starter):
    lines = [human("go", 1), assistant("Started.", 1), starter(minute=2), assistant(KO + "\n" + FOOTER, 3)]
    p, msgs = chat_view(tmp_path, lines)
    assert said(msgs) == ["Started."]
    kept = [m for m in msgs if m["role"] == CK.KEPT]
    assert all(m["kept"]["did"] == "" and m["kept"]["open"] is False for m in kept)       # a line, if any, is closed and carries no reply
    assert KO not in json.dumps(msgs, ensure_ascii=False)
    _, rows = thread_of(tmp_path, lines)
    assert said(rows) == ["Started."] and KO not in json.dumps(rows, ensure_ascii=False)
    assert CU.count_since(p, OWNER, 0) == 1 and CU.latest(p, OWNER)["ts"] == CU.visible_replies(p, OWNER)[0]["ts"]      # only "Started." counts
    write(p, lines[2:])                                                                      # the stub alone: no reply for the owner at all
    assert CU.count_since(p, OWNER, 0) == 0 and CU.latest(p, OWNER) is None


def test_the_korean_stub_of_a_turn_the_owner_started_is_still_drawn_and_counted(tmp_path):
    lines = [human("hi", 1), assistant(KO, 2)]
    p, msgs = chat_view(tmp_path, lines)
    assert said(msgs) == [KO]
    _, rows = thread_of(tmp_path, lines)
    assert said(rows) == [KO]
    assert CU.count_since(p, OWNER, 0) == 1


# ── the HTTP routes ──────────────────────────────────────────────────────────
def served_lines():
    return [human("go", 1), assistant("Started.", 1), task(2), assistant(KO, 3), from_peer(minute=4), assistant("Draft.", 5), hook(6), assistant("Final.", 7)]


def test_the_route_with_all_draws_the_notice_turns_without_stub_and_refused_reply(served, monkeypatch):
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    write(transcript_file(served), served_lines())
    base = f"{served['url']}/api/s/{pid()}/transcript"
    for q in ("n=200", "n=2", "around=0&n=6", "after=0&n=1000"):
        got = get_json(f"{base}?{q}&all=1")["messages"]
        assert KO not in " ".join(said(got)) and "Draft." not in said(got), q
    got = get_json(f"{base}?n=200&all=1")["messages"]
    assert said(got) == ["Started.", "Final."]
    monkeypatch.delenv("SALA_CHAT_SESSION")        # another session's read draws everything, as ever
    assert said(get_json(f"{base}?n=200")["messages"]) == ["Started.", KO, "Draft.", "Final."]


def test_the_stream_with_all_draws_the_same_thread_as_the_read_and_lets_the_held_reply_go(served, monkeypatch):
    from test_chat_view_address import events_of
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    path = transcript_file(served)
    lines = served_lines()
    write(path, lines[:3])
    out = events_of(f"{served['url']}/api/s/{pid()}/stream?all=1", 99,
                    mid=lambda: path.open("a", encoding="utf-8").write("".join(json.dumps(d) + "\n" for d in lines[3:])))
    reset = next(d for e, d in out if e == "reset")
    appended = [m for e, d in out if e == "append" for m in d["messages"]]
    assert said(reset["messages"] + appended) == ["Started.", "Final."]
    assert KO not in json.dumps(reset["messages"] + appended)
    # a last reply that nothing refuses is drawn after one idle look
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(from_peer("from: chat-third\n\nPing.", 9)) + "\n" + json.dumps(assistant("Pong.", 9)) + "\n")
    out = events_of(f"{served['url']}/api/s/{pid()}/stream?all=1", 99)
    assert said([m for e, d in out if e == "reset" for m in d["messages"]])[-1] == "Pong."


# ---------- a bare "nothing to tell" first line and link-form Board bullets ----------

# Korean written as escapes (Hangul stays out of source files): the pieces of "there is nothing in particular to tell <owner> right now".
NOW, NOW_TOPIC = "\uc9c0\uae08", "\uc9c0\uae08\uc740"
NAME_KE = "\ub85c\uc6b4\uaed8"                                                     # a name and the particle that closes it
SEP = "\ub530\ub85c"
TELL = "\ub9d0\uc500\ub4dc\ub9b4"
THAT = ("\uac83\uc740", "\uac83\uc774", "\uac8c")
NONE = "\uc5c6\uc2b5\ub2c8\ub2e4"
STILL = "\uc544\uc9c1 \uc9c4\ud589 \uc911\uc785\ub2c8\ub2e4."                      # "still in progress."
NOTHING_KO = [f"{NOW} {NAME_KE} {SEP} {TELL} {THAT[0]} {NONE}.",
              f"{NAME_KE} {NOW} {SEP} {TELL} {THAT[0]} {NONE}.",
              f"{NOW_TOPIC} {SEP} {TELL} {THAT[1]} {NONE}.",
              f"{SEP} {TELL} {THAT[0]} {NONE}",
              f"{TELL} {THAT[2]} {NONE}."]
NOTHING_EN = ["Nothing to report.", "Nothing new to report", "Nothing to tell Rowan right now.", "nothing for Rowan right now."]
NOTHING = NOTHING_KO + NOTHING_EN
WRITEUP_REASON = "Write-up: none, nothing to write"
BOARD_REASON = "Board: no change, nothing moved"
LINK = "- [stack#2750](https://example.test/stack/items/2750): "


@pytest.mark.parametrize("said_", NOTHING)
@pytest.mark.parametrize("label", ["", "[pre-answer]\n"])
@pytest.mark.parametrize("footer", ["", "\n\n" + WRITEUP_REASON + "\n" + BOARD_REASON])
def test_a_bare_nothing_to_tell_reply_is_a_stub(said_, label, footer):
    assert CK.is_stub(CT_THREAD.CT.unlabeled(label + said_ + footer))
    if not label:
        assert CK.is_stub(said_ + footer)


@pytest.mark.parametrize("updated", ["updated, new reason", "no change, same", "no change", "updated"])
@pytest.mark.parametrize("first", [EN, KO, NOTHING_KO[0]])
def test_link_form_board_bullets_count_under_a_board_line(first, updated):
    assert CK.is_stub(f"{first}\n\nWrite-up: none\nBoard:\n{LINK}{updated}\n{LINK}{updated}")
    assert CK.is_stub(f"{first}\nBoard:\n- [2750](https://example.test/x): {updated}")
    assert CK.is_stub(f"{first}\nBoard:\n- 2750: {updated}\n- stack#7: {updated}")      # the plain forms stay


@pytest.mark.parametrize("text", [
    NOTHING_KO[0] + " " + STILL,                                                  # another sentence on the line: content
    NOTHING_KO[0] + "\n" + STILL,                                                 # a non-footer line below
    "Nothing to report. Still measuring.",
    "Nothing to report.\nStill measuring.",
    "Nothing to report.\nWrite-up: wrote it up",
    EN + "\nWrite-up: wrote it up",
    NOTHING_EN[0] + "\n" + LINK + "updated",                                      # link bullets with no Board line above
    EN + "\n" + LINK + "updated",
    EN + "\nBoard:\n" + LINK + "blocked",                                         # a status other than updated / no change
    EN + "\nBoard:\n- [stack#x](https://example.test/x): updated",              # a non-numeric id
    EN + "\nBoard:\n- [stack#1](https://exa mple/x): updated",                  # a url with a space
    "Nothing to report to anyone right now.",
    f"{SEP} {TELL} {THAT[0]} {NONE}. {STILL}",
])
def test_content_next_to_the_nothing_sentence_or_a_loose_bullet_is_a_reply(text):
    assert not CK.is_stub(text)


def test_a_nothing_to_tell_reply_of_a_notice_turn_is_not_drawn(tmp_path):
    for said_ in (NOTHING_KO[0], "[pre-answer]\n" + NOTHING_KO[0]):
        _, msgs = plain(tmp_path, [task(1), assistant(said_ + "\n\n" + WRITEUP_REASON + "\n" + BOARD_REASON, 2)])
        assert said(msgs) == []
    _, msgs = plain(tmp_path, [task(1), assistant(NOTHING_KO[0] + " " + STILL, 2)])
    assert len(said(msgs)) == 1
