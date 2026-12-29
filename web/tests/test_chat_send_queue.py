"""One queue for the messages `sala chat send` stores (deliveryqueue.send_states), and what reads it: the thread, the unread count, the "answer ready" rows.

Held here: a send shows at once when the last chat line is the owner's or an interim, else it waits; urgent and `--soon` show at once; a tap releases a waiting one; the
owner's next message withdraws what still waits, and the promise stays open. Also the sends and the final reply around a blocked Stop, a delivered message, a
recovered reply and a turn no message of the owner's started. Temporary state folders only; names and words are invented."""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from sala_web import chatcausal as CC
from sala_web import chatpage as CP
from sala_web import chatopen as CO
from sala_web import chatstore as CS
from sala_web import chatrendered as RN
from sala_web import chatsuperseded as SUP
from sala_web import chatunread as CU
from sala_web import deliveryqueue as DQ
from sala_web import promises as PM
from sala_web import promisewatch as PWA
from sala_web import stripsource as SS
from test_chat_send import NAME, SESS, _rm_tmp, at, box, final_to, hook, lines, no_age_roll, ok, projects, screen, send, sent      # noqa: F401 - fixtures
from test_chatturns import human, queued

PEER = "Another Claude session sent a message: the build finished"
URGENT = ("--kind", "urgent", "--reason", "writes fail now")
LIVE = SimpleNamespace(**vars(SESS), sleeping=None, pid=1)      # what the rows ask of a session on top of the thread's


@pytest.fixture(autouse=True)
def _from_the_store(monkeypatch):
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)      # the tests' default is the old path (conftest): the strip and the panel read the store here


def states(*entries, released=None):
    """send_states of lines written one second apart: (id, code) each."""
    return DQ.send_states([(i, n * 1000, code) for n, (i, code) in enumerate(entries, 1)], released or {})


# ── the queue rule ─────────────────────────────────────────────────────────────
def test_an_answer_after_an_answer_waits_and_urgent_shows():
    got = states(("h", "owner"), ("a", "send"), ("b", "send"), ("c", "now"), ("d", "send"))
    assert got == {"a": DQ.SHOWN, "b": DQ.WAITING, "c": DQ.SHOWN, "d": DQ.WAITING}


def test_the_first_send_of_an_empty_chat_shows():
    assert states(("a", "send")) == {"a": DQ.SHOWN}


@pytest.mark.parametrize("before,shown", [("owner", True), ("interim", True), ("send-interim", True), ("reply", False), ("send", False), ("now", False)])
def test_what_the_last_chat_line_is_decides(before, shown):
    got = states(("h", "owner"), ("x", before), ("a", "send"))
    assert got["a"] == (DQ.SHOWN if shown else DQ.WAITING)


def test_a_line_the_chat_does_not_hold_does_not_move_the_queue():
    assert states(("h", "owner"), ("p", ""), ("a", "send"))["a"] == DQ.SHOWN


def test_his_typing_withdraws_what_waits_and_opens_the_chat_again():
    got = states(("h", "owner"), ("a", "send"), ("b", "send"), ("h2", "owner"), ("c", "send"))
    assert got == {"a": DQ.SHOWN, "b": DQ.WITHDRAWN, "c": DQ.SHOWN}


def test_a_released_send_is_shown_and_counts_from_the_tap():
    lines_ = [("h", 1000, "owner"), ("a", 2000, "send"), ("i", 3000, "send-interim"), ("b", 9000, "send")]
    assert DQ.send_states(lines_, {}) == {"a": DQ.SHOWN, "i": DQ.WAITING, "b": DQ.WAITING}
    assert DQ.send_states(lines_, {"i": 5}) == {"a": DQ.SHOWN, "i": DQ.SHOWN, "b": DQ.SHOWN}      # the released interim opens the chat for b
    assert DQ.send_states(lines_, {"i": 12}) == {"a": DQ.SHOWN, "i": DQ.SHOWN, "b": DQ.WAITING}      # tapped after b was stored
    assert DQ.send_states(lines_ + [("h2", 20000, "owner")], {"i": 12}) == {"a": DQ.SHOWN, "i": DQ.SHOWN, "b": DQ.WITHDRAWN}


def test_the_released_times_are_the_newest_tap_of_each_id_and_a_caller_cannot_change_them(tmp_path):
    assert SUP.released_at(None) == {} == SUP.released_at(tmp_path)
    SUP.add(tmp_path, ["a", "b"], now=10, key="released")
    SUP.add(tmp_path, ["a"], now=20, key="released")
    SUP.add(tmp_path, ["c"], now=30)      # superseded, not tapped
    with open(tmp_path / SUP.FILE, "a", encoding="utf-8") as fh:
        fh.write('{"released": ["d"]}\n')      # a line without a time names none
    got = SUP.released_at(tmp_path)
    assert got == {"a": 20, "b": 10}
    got.clear()
    assert SUP.released_at(tmp_path) == {"a": 20, "b": 10}      # the file has not changed, so this read is the cached one


# ── the lines the queue reads ──────────────────────────────────────────────────
def queue(box):
    got = CS.send_states(CS.lines(box[0], NAME), SUP.released_at(box[0]))
    return {r["body"].splitlines()[-1]: got[r["id"]] for r in sent(box)}


def named(box) -> tuple:
    """The numbers of the answers sent so far: a send of a test of the queue names them as other topics, so it can be sent while one of them waits."""
    return tuple(r["seq"] for r in sent(box) if r.get("label") != "pre-answer")


def naming(box) -> tuple:
    """`named` as the command's flag."""
    got = ",".join(map(str, named(box)))
    return ("--other-topic", got) if got else ()


def test_the_stored_lines_queue_the_same_way(box):
    hook(box, "prompt", prompt="What happened?")
    ok(send(box, "Answer A.", "--kind", "answer"))
    ok(send(box, "Answer B.", "--kind", "answer"))
    ok(send(box, "News.", "--kind", "news", *naming(box)))
    ok(send(box, "Soon C.", "--kind", "answer", "--soon", *naming(box)))
    ok(send(box, "Urgent D.", *URGENT, *naming(box)))
    assert queue(box) == {"Answer A.": DQ.SHOWN, "Answer B.": DQ.WAITING, "News.": DQ.WAITING, "Soon C.": DQ.SHOWN, "Urgent D.": DQ.SHOWN}


@pytest.mark.parametrize("prompt,withdraws", [("And the disk?", True), (PEER, False), ("<task-notification>done</task-notification>", False),
                                              ("[open-reply r:demo-c] the line he opened", False)], ids=["typed", "peer", "notice", "tap"])
def test_only_his_own_message_withdraws(box, prompt, withdraws):
    hook(box, "prompt", prompt="What happened?")
    ok(send(box, "Answer A.", "--kind", "answer"))
    ok(send(box, "Answer B.", "--kind", "answer"))
    hook(box, "prompt", prompt=prompt)
    assert queue(box)["Answer B."] == (DQ.WITHDRAWN if withdraws else DQ.WAITING)


def test_news_holds_the_next_answer(box):
    hook(box, "prompt", prompt="Status?")
    ok(send(box, "A release went out.", "--kind", "news"))
    ok(send(box, "All green.", "--kind", "answer"))
    assert queue(box) == {"A release went out.": DQ.SHOWN, "All green.": DQ.WAITING}


def test_a_final_reply_is_not_a_chat_line_and_holds_no_send(box):
    hook(box, "prompt", prompt="Status?")
    assert final_to(box, "All green.") == "sessions"
    ok(send(box, "One more.", "--kind", "answer"))
    assert queue(box) == {"One more.": DQ.SHOWN}


# ── what reads the queue ───────────────────────────────────────────────────────
def held_rows(box, tmp_path, transcript):
    return SS.held(LIVE, projects(tmp_path, transcript), box[0], at(30) / 1000, {}, {}, threading.Lock(), "Rowan")


def test_a_waiting_send_is_not_drawn_not_counted_and_has_a_ready_row(box, tmp_path, no_age_roll):
    CS.write_input(box[0], NAME, "What happened?", "hook-prompt", ts_ms=at(1))
    for n, (body, kind) in enumerate((("Answer A.", "answer"), ("Answer B.", "answer"), ("Urgent C.", "urgent")), 2):
        CS.write_send(box[0], NAME, body, send=kind, reason="writes fail" if kind == "urgent" else "", owner="Rowan", ts_ms=at(n), other_topic=named(box))
    a, b, c = sent(box)
    transcript = [human("What happened?", 1)]
    assert screen(box, tmp_path, transcript) == ["What happened?", "Answer A.", "Urgent C."]
    assert CU.store_count_since(box[0], NAME, 0, owner="Rowan") == 2
    assert CU.store_latest(box[0], NAME, "Rowan") == c["ts"]
    (row,) = held_rows(box, tmp_path, transcript)
    assert (row["answer"], row["release"], row["pressable"], row["past"], row["head"]) == (b["id"], [b["id"]], True, False, "Answer B.")

    SUP.add(box[0], [b["id"]], at(5) / 1000, key="released")      # the tap
    assert screen(box, tmp_path, transcript) == ["What happened?", "Answer A.", "Answer B.", "Urgent C."]      # where it was sent
    assert CU.store_count_since(box[0], NAME, 0, owner="Rowan") == 3
    assert held_rows(box, tmp_path, transcript) == []


def test_a_withdrawn_send_is_gone_and_its_promise_stays_open(box, tmp_path, no_age_roll):
    CS.write_input(box[0], NAME, "What happened?", "hook-prompt", ts_ms=at(1))
    CS.write_send(box[0], NAME, "Answer A.", send="answer", owner="Rowan", ts_ms=at(2))
    q = CS.write_send(box[0], NAME, "Looking at the cert.", send="answer", interim=True, owner="Rowan", ts_ms=at(3))[0]
    transcript = [human("What happened?", 1), human("And the disk?", 4)]
    CS.write_input(box[0], NAME, "And the disk?", "hook-prompt", ts_ms=at(4))
    assert screen(box, tmp_path, transcript) == ["What happened?", "Answer A.", "And the disk?"]
    assert CU.store_count_since(box[0], NAME, 0, owner="Rowan") == 1
    assert held_rows(box, tmp_path, transcript) == []
    assert [(r["id"], r["state"]) for r in PM.all_records(box[0])] == [(q, "open")]
    (row,) = panel(box, tmp_path, transcript)
    assert (row["id"], row["state"]) == (q, "working")


def panel(box, tmp_path, transcript):
    CC._FACTS.clear()
    return CP.panel(box[0], NAME, LIVE, projects(tmp_path, transcript), "Rowan", at(30), {})


def test_the_row_of_a_waiting_answer_is_the_promise_row_it_keeps(box, tmp_path, no_age_roll):
    CS.write_input(box[0], NAME, "Why did the sync stop?", "hook-prompt", ts_ms=at(1))
    q = CS.write_send(box[0], NAME, "Looking.", send="answer", interim=True, owner="Rowan", ts_ms=at(2))[0]
    CS.write_send(box[0], NAME, "Unrelated.", send="news", owner="Rowan", ts_ms=at(3))
    a = CS.write_send(box[0], NAME, "The token had expired.", send="answer", to_id=q, owner="Rowan", ts_ms=at(4))[0]
    (row,) = panel(box, tmp_path, [human("Why did the sync stop?", 1)])
    assert (row["id"], row["state"], row["answer"], row["pressable"]) == (q, "answer-ready", a, True)


# ── one promise is one row, however many of its messages are held ──
def promised(box, *, first="Answer A."):
    """His message and an interim for it, sent after `first` (None: the interim is the first send, so the chat shows it). The ids of the interim."""
    CS.write_input(box[0], NAME, "Why did the sync stop?", "hook-prompt", ts_ms=at(1))
    if first:
        CS.write_send(box[0], NAME, first, send="answer", owner="Rowan", ts_ms=at(2))
    return CS.write_send(box[0], NAME, "Looking at the sync.", send="answer", interim=True, owner="Rowan", ts_ms=at(3))[0]


def reply(box, to, body="The token had expired.", minute=4, **kw):
    return CS.write_send(box[0], NAME, body, send="answer", to_id=to, owner="Rowan", ts_ms=at(minute), **kw)[0]


def settle(box, tmp_path, transcript, *drawn):
    """The page reports `drawn`, and the server takes its round."""
    RN.record(box[0], NAME, [{"id": i, "kind": "assistant", "text": "shown"} for i in drawn])
    PWA.reconcile(box[0], NAME, LIVE, projects(tmp_path, transcript), "Rowan", {}, at(29))
    PWA.drop_held(box[0], NAME, LIVE, projects(tmp_path, transcript), "Rowan", {}, at(29))


HIS = [human("Why did the sync stop?", 1)]


def test_a_held_interim_and_its_held_answer_are_one_row_that_opens_the_answer(box, tmp_path, no_age_roll):
    q = promised(box)
    a = reply(box, q)
    (row,) = panel(box, tmp_path, HIS)
    assert (row["id"], row["state"], row["answer"], row["pressable"]) == (q, "answer-ready", a, True)


def test_every_held_answer_of_one_promise_is_in_its_one_row(box, tmp_path, no_age_roll):
    q = promised(box)
    reply(box, q, "The token had expired.")
    b = reply(box, q, "It is renewed now.", 5, other_topic=named(box))
    (row,) = panel(box, tmp_path, HIS)
    assert (row["id"], row["state"], row["answer"]) == (q, "answer-ready", b)


def test_two_promises_stay_two_rows(box, tmp_path, no_age_roll):
    q = promised(box)
    CS.write_input(box[0], NAME, "And the disk?", "peer", ts_ms=at(5))
    r = CS.write_send(box[0], NAME, "Looking at the disk.", send="answer", interim=True, owner="Rowan", ts_ms=at(6))[0]
    reply(box, q, minute=7)
    reply(box, r, "The disk is fine.", 8)
    assert sorted(row["id"] for row in panel(box, tmp_path, HIS)) == sorted([q, r])


def test_an_interim_already_drawn_and_a_held_answer_are_one_row(box, tmp_path, no_age_roll):
    q = promised(box, first=None)
    CS.write_send(box[0], NAME, "Unrelated.", send="news", owner="Rowan", ts_ms=at(4))      # shown after the interim: the answer waits behind it
    b = reply(box, q, minute=5)
    RN.record(box[0], NAME, [{"id": q, "kind": "assistant", "text": "shown"}])
    (row,) = panel(box, tmp_path, HIS)
    assert (row["id"], row["state"], row["answer"]) == (q, "answer-ready", b)
    assert screen(box, tmp_path, HIS) == ["Why did the sync stop?", "Looking at the sync.", "Unrelated."]


def test_a_tap_on_the_answer_takes_the_held_interim_with_it_and_neither_is_drawn(box, tmp_path, no_age_roll):
    q = promised(box)
    a = reply(box, q)
    drafts, ids = PWA.draft_ids(box[0], NAME, held_rows(box, tmp_path, HIS), a)
    assert drafts == [q, a] and set(drafts) <= set(ids)
    SUP.add_tap(box[0], drafts, ids, "[open-reply x]", at(28) / 1000)
    number = next(r["seq"] for r in CS.lines(box[0], NAME) if r["id"] == a)
    fresh = reply(box, "", "It is renewed now.", 28, tapped=number)
    shown = screen(box, tmp_path, HIS)
    assert shown[-1] == "It is renewed now."
    assert "Looking at the sync." not in shown and "The token had expired." not in shown
    settle(box, tmp_path, HIS, fresh)
    assert panel(box, tmp_path, HIS) == []


# ── each tap reaches the draft it was made on ──
def two_drafts(box):
    """Two answers that wait, neither with a promise: (id, number) of each."""
    CS.write_input(box[0], NAME, "Why did the sync stop?", "hook-prompt", ts_ms=at(1))
    CS.write_send(box[0], NAME, "Shown at once.", send="news", owner="Rowan", ts_ms=at(2))
    a = CS.write_send(box[0], NAME, "The token had expired.", send="answer", owner="Rowan", ts_ms=at(3))[0]
    number = {r["id"]: r["seq"] for r in CS.lines(box[0], NAME)}
    b = CS.write_send(box[0], NAME, "The disk is fine.", send="answer", owner="Rowan", other_topic=(number[a],),
                      ts_ms=at(4))[0]
    number = {r["id"]: r["seq"] for r in CS.lines(box[0], NAME)}
    return (a, number[a]), (b, number[b])


def tap(box, draft, second=0):
    SUP.add_tap(box[0], [draft], [draft], CO.tag(draft), at(28) / 1000 + second)


def test_the_turn_that_answers_one_tapped_draft_leaves_the_other_being_written(box, tmp_path):
    (a, _), (b, _) = two_drafts(box)
    assert a in CO.tag(a) and CO.tag(a) != CO.tag(b)
    tap(box, a)
    tap(box, b, 1)
    transcript = tmp_path / "read.jsonl"
    transcript.write_text(json.dumps(human(CO.tag(a) + " Time now.", 29)) + "\n")      # only the first prompt is read
    CS.write_turn_end(box[0], NAME, ts_ms=at(30))
    assert CS.writing(box[0], NAME, transcript, at(31) / 1000) == {b}


INTERRUPTED = {"type": "user", "uuid": "stop-1", "timestamp": human("x", 30)["timestamp"],
               "message": {"role": "user", "content": "[Request interrupted by user]"}}


@pytest.mark.parametrize("after,being_written", [
    (INTERRUPTED, False), (human("And the disk?", 30), False), (queued("And the disk?", 30), True)],
    ids=["interrupted", "newer-turn", "taken-up-by-the-turn"])
def test_a_tapped_turn_with_no_stop_holds_the_row_only_while_it_runs(box, tmp_path, after, being_written):
    (a, _), _ = two_drafts(box)
    tap(box, a)
    transcript = tmp_path / "read.jsonl"
    lines = [human(CO.tag(a) + " Time now.", 29), after]
    transcript.write_text("".join(json.dumps(d) + "\n" for d in lines))
    assert CS.writing(box[0], NAME, transcript, at(31) / 1000) == ({a} if being_written else set())


def test_a_tapped_send_of_words_already_sent_this_turn_is_still_the_fresh_writing(box, tmp_path, no_age_roll):
    (a, na), (b, nb) = two_drafts(box)
    tap(box, a)
    plain = CS.write_send(box[0], NAME, "Nothing has changed.", send="answer", owner="Rowan", other_topic=(na, nb),
                          ts_ms=at(29))[0]
    fresh, wrote = CS.write_send(box[0], NAME, "Nothing has changed.", send="answer", owner="Rowan", tapped=na,
                                 other_topic=(nb,), ts_ms=at(29))
    assert wrote and fresh != plain and a in SUP.uuids(box[0])
    assert screen(box, tmp_path, HIS).count("Nothing has changed.") == 1
    # the same call again writes nothing more
    assert CS.write_send(box[0], NAME, "Nothing has changed.", send="answer", owner="Rowan", tapped=na,
                         other_topic=(nb,), ts_ms=at(29)) == (fresh, False)
    # the second draft, answered in the same words: its own fresh writing, not "already sent"
    tap(box, b, 1)
    other, wrote = CS.write_send(box[0], NAME, "Nothing has changed.", send="answer", owner="Rowan", tapped=nb,
                                 other_topic=(next(r["seq"] for r in CS.lines(box[0], NAME) if r["id"] == fresh),),
                                 ts_ms=at(29))
    assert wrote and other != fresh and b in SUP.uuids(box[0])


def test_an_answer_shown_before_the_held_interim_takes_the_row_and_it_is_never_drawn(box, tmp_path, no_age_roll):
    q = promised(box)
    a = reply(box, q, soon=True)      # shown at once, past the one that waits
    (row,) = panel(box, tmp_path, HIS)
    assert (row["id"], row["state"], row["answer_mid"]) == (q, "arrived", a)
    assert "Looking at the sync." not in screen(box, tmp_path, HIS)
    settle(box, tmp_path, HIS, a)
    assert panel(box, tmp_path, HIS) == []
    assert "Looking at the sync." not in screen(box, tmp_path, HIS)
    (dropped,) = [r["id"] for r in CS.lines(box[0], NAME) if r.get("label") == "pre-answer"]
    assert dropped not in CU.store_unseen(box[0], NAME, 0, owner="Rowan")      # never drawn, so never unread


def test_an_interim_his_next_message_withdrew_is_not_brought_back(box, tmp_path, no_age_roll):
    q = promised(box)
    CS.write_input(box[0], NAME, "Still there?", "hook-prompt", ts_ms=at(5))
    a = reply(box, q, minute=6)
    settle(box, tmp_path, HIS, a)
    assert panel(box, tmp_path, HIS) == []
    assert "Looking at the sync." not in screen(box, tmp_path, HIS)


def test_without_a_send_nothing_reads_a_queue(box):
    hook(box, "prompt", prompt="Status?")
    hook(box, "stop", last_assistant_message="All green.")
    assert CS.send_states(CS.lines(box[0], NAME), {}) == {}


# ── sends and the final reply, around a blocked Stop and turns no message of his started ──
def test_no_reply_of_a_later_blocked_turn_is_counted_beside_the_send(box, no_age_roll):
    hook(box, "prompt", prompt="What now?")
    ok(send(box, "Restart it.", "--kind", "answer"))
    hook(box, "stop", last_assistant_message="I sent it.")
    assert final_to(box, "The restart finished.") == "sessions"      # a later turn, started with no input line
    assert final_to(box, "The restart has finished.", stop_hook_active=True) == "sessions"
    assert final_to(box, "The restart is finished.", stop_hook_active=True) == "sessions"      # blocked twice
    assert CU.store_count_since(box[0], NAME, 0, owner="Rowan") == 1


def test_an_interim_sent_again_after_a_blocked_stop_keeps_one_promise(box):
    hook(box, "prompt", prompt="Why did the sync stop?")
    first = ok(send(box, "Looking at the sync.", "--kind", "answer", "--interim"))
    hook(box, "stop", last_assistant_message="")
    again = ok(send(box, "Looking at the sync.", "--kind", "answer", "--interim"))
    (rec,) = PM.all_records(box[0])
    assert f"--to q:{rec['id']}" in first.stdout and f"--to q:{rec['id']}" in again.stdout and len(sent(box)) == 1


def test_a_send_after_a_message_delivered_mid_turn_is_counted(box, no_age_roll):
    hook(box, "prompt", prompt="What now?")
    ok(send(box, "Looking.", "--kind", "answer", "--interim"))
    hook(box, "prompt", prompt=PEER)
    ok(send(box, "Restart it.", "--kind", "answer", "--no-promise"))
    assert CU.store_count_since(box[0], NAME, 0, owner="Rowan") == 2


def test_a_recovered_old_reply_is_not_covered_by_a_newer_turns_send(box, no_age_roll):
    CS.write_input(box[0], NAME, "What now?", "hook-prompt", ts_ms=at(1))
    CS.write_input(box[0], NAME, "And the disk?", "hook-prompt", ts_ms=at(4))
    CS.write_send(box[0], NAME, "The disk is fine.", send="answer", owner="Rowan", ts_ms=at(5))
    assert CS.append_recovered(box[0], NAME, "Restart it.", at(2))
    assert [r["to"] for r in lines(box) if r["src"] == "reconcile"] == ["user"]


@pytest.mark.parametrize("prompt", [PEER, "<task-notification>done</task-notification>", "[scheduled-turn] morning report"], ids=["peer", "notice", "scheduled"])
@pytest.mark.parametrize("args,body", [(("--kind", "answer"), "The build is green."), (("--kind", "news"), "A release went out."),
                                       (("--kind", "answer", "--interim"), "Looking at the build."), (("--kind", "news"), "[answer] Done.")],
                         ids=["answer", "news", "interim", "short"])
def test_a_send_is_drawn_and_counted_whatever_started_the_turn(box, tmp_path, no_age_roll, prompt, args, body):
    hook(box, "prompt", prompt=prompt)
    ok(send(box, body, *args))
    words = body.removeprefix("[answer] ")
    assert words in screen(box, tmp_path, [])
    assert CU.store_count_since(box[0], NAME, 0, owner="Rowan") == 1


# ── a shown send stays shown, and what the store alone cannot tell ──
def _iso(ms: float | None = None) -> str:
    return datetime.fromtimestamp(time.time() if ms is None else ms / 1000, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def told(tmp_path, *transcript) -> dict:
    """The env of a send whose session has this transcript."""
    return {"SALA_PROJECTS": str(projects(tmp_path, list(transcript)))}


def read_mid_turn(text: str, typed_ms: float) -> list[dict]:
    """A message typed while a turn ran, as the transcript holds it once the session has read it (now): the time he sent it on its line, the reading one before it."""
    line = queued(text)
    line["timestamp"] = _iso(typed_ms)
    line["attachment"]["delivery_id"] = "d-1"
    return [{"type": "queue-operation", "operation": "remove", "reason": "absorbed_mid_turn", "deliveryId": "d-1", "timestamp": _iso()}, line]


def refused() -> dict:
    """The transcript's line of a Stop hook that sent the reply back, now."""
    return {"type": "user", "uuid": "u-refused", "isMeta": True, "timestamp": _iso(), "message": {"role": "user", "content": "Stop hook feedback:\nsay it again"}}


@pytest.mark.parametrize("words,opens", [("And the disk?", True), ("[open-reply r:demo-c] the line he opened", False)], ids=["typed", "tap"])
def test_the_answer_to_a_message_typed_mid_turn_shows_once_the_session_has_read_it(box, tmp_path, words, opens):
    hook(box, "prompt", prompt="What happened?")
    typed = time.time() * 1000
    before = [human("What happened?", timestamp=_iso(typed))]
    ok(send(box, "Before he wrote.", "--kind", "answer", **told(tmp_path, *before)))
    ok(send(box, "Waiting when he wrote.", "--kind", "answer", **told(tmp_path, *before)))
    CS.write_input(box[0], NAME, words, "web")
    hook(box, "prompt", prompt=words)      # the hook fires when the message is queued, not when it is read
    ok(send(box, "On the first question.", "--kind", "answer", *naming(box), **told(tmp_path, *before)))
    ok(send(box, "Still on the first.", "--kind", "answer", *naming(box), **told(tmp_path, *before)))
    after = [*before, *read_mid_turn(words, typed)]
    ok(send(box, "On the second.", "--kind", "answer", *naming(box), **told(tmp_path, *after)))
    ok(send(box, "One more.", "--kind", "answer", *naming(box), **told(tmp_path, *after)))
    got = queue(box)
    assert got["On the second."] == (DQ.SHOWN if opens else DQ.WAITING)
    assert got["Waiting when he wrote."] == (DQ.WITHDRAWN if opens else DQ.WAITING)
    assert got["On the first question."] == (DQ.SHOWN if opens else DQ.WAITING)      # sent between his sending and the reading
    assert (got["Before he wrote."], got["Still on the first."], got["One more."]) == (DQ.SHOWN, DQ.WAITING, DQ.WAITING)


def test_a_message_read_before_the_last_answer_opens_nothing(box, tmp_path):
    hook(box, "prompt", prompt="What happened?")
    transcript = [human("What happened?", timestamp=_iso())]
    ok(send(box, "The disk filled up.", "--kind", "answer", **told(tmp_path, *transcript)))
    ok(send(box, "More on it.", "--kind", "answer", **told(tmp_path, *transcript)))
    assert queue(box) == {"The disk filled up.": DQ.SHOWN, "More on it.": DQ.WAITING}


def command_typed() -> dict:
    """A slash command typed in the pane, now: a `user` line with no origin."""
    return {"type": "user", "uuid": "u-command", "timestamp": _iso(), "message": {"role": "user", "content":
            "<command-name>/compact</command-name>\n<command-message>compact</command-message>\n<command-args></command-args>"}}


def command_queued() -> dict:
    """A slash command entered while a turn ran, now."""
    return {**queued("/model demo"), "timestamp": _iso()}


@pytest.mark.parametrize("command", [command_typed, command_queued], ids=["typed", "queued"])
def test_a_slash_command_is_not_a_message_of_his(box, tmp_path, command):
    hook(box, "prompt", prompt="What happened?")
    before = [human("What happened?", timestamp=_iso())]
    ok(send(box, "The disk filled up.", "--kind", "answer", **told(tmp_path, *before)))
    ok(send(box, "Waiting before it.", "--kind", "answer", **told(tmp_path, *before)))
    ok(send(box, "Sent after it.", "--kind", "answer", *naming(box), **told(tmp_path, *before, command())))      # the store has no line for a command
    assert queue(box) == {"The disk filled up.": DQ.SHOWN, "Waiting before it.": DQ.WAITING, "Sent after it.": DQ.WAITING}


def test_a_shown_send_stays_when_the_turns_reply_is_refused(box):
    hook(box, "prompt", prompt="What happened?")
    ok(send(box, "News first.", "--kind", "news"))
    ok(send(box, "I am looking.", "--kind", "answer", "--interim", "--soon"))
    hook(box, "stop", last_assistant_message="[pre-answer] I am looking.")
    ok(send(box, "The cause is the disk.", "--kind", "answer", "--no-promise"))
    assert queue(box)["The cause is the disk."] == DQ.SHOWN
    hook(box, "stop", last_assistant_message="", stop_hook_active=True)
    assert queue(box)["The cause is the disk."] == DQ.SHOWN
    hook(box, "prompt", prompt="And now?")
    assert queue(box)["The cause is the disk."] == DQ.SHOWN


def test_a_send_does_not_wait_behind_a_reply_the_stop_hook_sent_back(box, tmp_path):
    hook(box, "prompt", prompt="What happened?")
    hook(box, "stop", last_assistant_message="The disk filled up.")
    env = told(tmp_path, refused())
    ok(send(box, "The disk filled up, here is why.", "--kind", "answer", **env))
    ok(send(box, "One more.", "--kind", "answer", **env))
    assert queue(box) == {"The disk filled up, here is why.": DQ.SHOWN, "One more.": DQ.WAITING}


def test_a_stop_hook_that_sent_back_an_earlier_reply_opens_nothing(box, tmp_path):
    hook(box, "prompt", prompt="What happened?")
    env = told(tmp_path, refused())
    ok(send(box, "The disk filled up.", "--kind", "answer"))
    ok(send(box, "More on it.", "--kind", "answer", **env))
    assert queue(box) == {"The disk filled up.": DQ.SHOWN, "More on it.": DQ.WAITING}


def test_a_message_of_a_picture_alone_is_his_message(box):
    hook(box, "prompt", prompt="What happened?")
    ok(send(box, "Answer A.", "--kind", "answer"))
    ok(send(box, "Answer B.", "--kind", "answer"))
    CS.write_input(box[0], NAME, "", "web", uploads=[("/w/demo/shot.png", True)])
    ok(send(box, "Answer C.", "--kind", "answer"))
    assert queue(box) == {"Answer A.": DQ.SHOWN, "Answer B.": DQ.WITHDRAWN, "Answer C.": DQ.SHOWN}


def test_a_web_message_that_never_went_in_withdraws_nothing(box):
    hook(box, "prompt", prompt="What happened?")
    ok(send(box, "Answer A.", "--kind", "answer"))
    ok(send(box, "Answer B.", "--kind", "answer"))
    stored = CS.write_input(box[0], NAME, "And the disk?", "web")
    CS.append(box[0], NAME, frm="user", to=NAME, kind="void", ref=stored, src="web")      # as the send route does when the message did not go in
    assert queue(box)["Answer B."] == DQ.WAITING
