"""The chat session's unread count follows what its page shows (chatunread.py, unread.py).

The chat session (SALA_CHAT_SESSION) keeps back every turn its owner did not start, and a reply to such a turn shows only when it opens with
the owner's mark, `[for Rowan]` (chatturns.py, chatkeep.py). The sidebar's count and the read marker follow the same rule for that session alone: an
unmarked reply to a turn the owner did not start shows nothing, so it is no unread reply and moves no marker. Every other session counts every reply.

Held here, without a browser (the lines are the shapes test_chatturns.py holds, with invented names):
  - a turn the owner typed, with its reply: counted; a turn he spoke into (a delivered turn he then typed into): counted;
  - a turn a peer session, the board or a task notice started, with an unmarked reply: not counted; a reply that opens with the mark: counted;
  - a non-chat session over the same lines: every reply counts, as before;
  - the read marker (POST /api/read) moves to the latest reply the owner would see, never to a hidden one, and a hidden reply after it adds nothing;
  - a turn still running does not count yet (strict), and the count stops at COUNT_MAX;
  - the count equals what the chat view shows over the same transcript, whatever the window, and the scan does not read further back than the plain one;
  - a reader far behind (a hidden pile past the first window): the widened scan is kept 15 s (CHAT_TTL) though the file changes, then rescanned; a first-window scan is
    exact on every call; a changed owner name changes the count with the file untouched;
  - the HTTP route: the chat session's list entry and POST /api/read.

What a wrong answer costs: an orange number for a reply the owner cannot find on the page, a marker moved onto a reply he never saw, or a reply for him that
raises no number. Every temporary folder is removed as the test ends."""

from __future__ import annotations

import json
import shutil
import time
from datetime import datetime, timezone

import pytest

from conftest import transcript_file
from sala_web import chatkeep as CK
from sala_web import chatstore as CS
from sala_web import chatturns as CT
from sala_web import chatunread as CU
from sala_web import transcript as TR
from sala_web import unread as UR
from test_chatturns import OWNER, assistant, human, peer, queued, tool_result, ts, view
from helpers_unread_count import call, me, scopes_of

SID = "99999999-8888-7777-6666-555555555555"
CWD = "/srv/work/site"
CHAT = "chat-test"
MS = lambda minute: CT._ms(ts(minute))    # noqa: E731  (the epoch ms of a made-up line's minute)


@pytest.fixture(autouse=True)
def _writer_sends_every_reply(monkeypatch):
    """These tests are about what the view, the count and the push do with a stored reply addressed to the owner, including one of a turn he did not start. The Stop hook now
    stores no such reply for him (chatstore.delivers_to_chat), so the writer is set to send every reply, and the view's own rules are held as before."""
    monkeypatch.setattr(CS, "delivers_to_chat", lambda origin, text: True)


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.fixture(autouse=True)
def _fresh_store_reads():
    """Each test's store file is a new one that may take a freed inode number and the folder name a test before had: nothing of a test before is kept."""
    CU._KEPT.clear()
    CU._BAD.clear()
    yield


def task_notice(minute):
    return {"type": "user", "uuid": f"tn-{minute}", "timestamp": ts(minute), "origin": {"kind": "task-notification"},
            "message": {"role": "user", "content": "<task-notification><summary>Background command finished</summary></task-notification>"}}


@pytest.fixture
def store(tmp_path):
    projects = tmp_path / "projects"
    d = projects / TR.project_slug(CWD)
    d.mkdir(parents=True)
    t = d / f"{SID}.jsonl"
    state = UR.ReadState(tmp_path / "state" / UR.FILE_NAME, projects, chat=lambda: CHAT, owner=lambda: OWNER)

    class S:
        path, transcript, st = tmp_path / "state" / UR.FILE_NAME, t, state

        @staticmethod
        def write(lines):
            t.write_text("".join(json.dumps(d) + "\n" for d in lines), encoding="utf-8")

        @staticmethod
        def append(lines):
            with t.open("a", encoding="utf-8") as f:
                f.write("".join(json.dumps(d) + "\n" for d in lines))

        @staticmethod
        def count(since=0, name=CHAT, strict=False):
            return state.reply_count(CWD, SID, since, strict=strict, name=name)

    return S


# ---------- which replies count ----------

def test_a_turn_the_owner_typed_and_its_reply_count(store):
    store.write([human("What is due on Friday?", 1), assistant("Let me look.", 1, stop="tool_use", tool=True), tool_result(1),
                 assistant("The deck is due at noon.", 2)])
    assert store.count() == 1                       # the narration before the tool call is no reply


def test_a_peer_message_turn_with_an_unmarked_reply_does_not_count(store):
    store.write([peer("Another Claude session sent a message:\nfrom: chat-other\n\nThe slides are drawn.", 1),
                 assistant("Noted. Nothing for you; I filed it.", 2)])
    assert store.count() == 0
    assert store.count(name="example-alpha-main") == 1       # another session counts it, as it always did


def test_a_peer_turn_whose_reply_opens_with_the_owners_mark_counts(store):
    store.write([peer("Another Claude session sent a message:\nfrom: stackshot\n\nItem 7 changed.", 1),
                 assistant("[for Rowan] Item 7 needs your answer today.", 2)])
    assert store.count() == 1


def test_a_reply_that_is_only_the_mark_is_not_a_reply_for_the_owner(store):
    """The page shows nothing for it (chatkeep: the turn stays kept back), so nothing is counted."""
    store.write([peer("Another Claude session sent a message:\nfrom: chat-other\n\nhi", 1), assistant("[for Rowan]", 2)])
    assert store.count() == 0


def test_the_stub_with_an_image_block_still_counts(store):
    reply = assistant("No response requested.", 2)
    reply["message"]["content"].append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0K"}})
    store.write([peer("Another Claude session sent a message:\nfrom: chat-other\n\n[scheduled-turn] FYI.", 1), reply])
    assert store.count() == 1


def test_the_stub_reply_of_a_peer_turn_counts_for_nothing_and_a_near_miss_counts(store):
    stub = "No response requested."
    store.write([peer("Another Claude session sent a message:\nfrom: chat-other\n\nFYI.", 1), assistant(stub, 2)])
    assert store.count() == 0
    assert CU.latest(store.transcript, OWNER) is None
    assert store.count(name="example-alpha-main") == 1       # another session counts every reply, as it always did
    store.write([peer("Another Claude session sent a message:\nfrom: chat-other\n\n[scheduled-turn] FYI.", 1), assistant(stub + " Thanks", 2),
                 peer("Another Claude session sent a message:\nfrom: chat-other\n\n[scheduled-turn] Again.", 3), assistant(stub.lower(), 4),
                 peer("Another Claude session sent a message:\nfrom: chat-other\n\n[scheduled-turn] Once more.", 5), assistant("  " + stub + " \n", 6)])
    assert store.count() == 2


def test_the_stub_with_a_stop_hook_footer_counts_for_nothing_and_with_other_words_counts(store):
    note = "Another Claude session sent a message:\nfrom: chat-other\n\n[scheduled-turn] FYI."
    store.write([peer(note, 1), assistant("No response requested.\n\nWrite-up: none\nBoard:\n- 12: no change, read only", 2)])
    assert store.count() == 0
    assert CU.latest(store.transcript, OWNER) is None
    store.write([peer(note, 1), assistant("No response requested. Thanks\nBoard: no change", 2)])
    assert store.count() == 1


@pytest.mark.parametrize("footer", ["\nBoard: updated, x", "\nWrite-up: none, r\nBoard: no change, r", "\nBoard:\n- acme#2498: no change, r\n- 7: updated, s"])
def test_the_stub_with_a_known_footer_shape_counts_for_nothing(store, footer):
    store.write([peer("Another Claude session sent a message:\nfrom: chat-other\n\n[scheduled-turn] FYI.", 1), assistant("No response requested." + footer, 2)])
    assert store.count() == 0


@pytest.mark.parametrize("footer", ["\nBoard: The real answer.", "\nWrite-up: lesson saved to page X", "\nBoard: nochange", "\nBoard:\nthe answer", "\nBoard:\n- x#y: updated, r"])
def test_the_stub_followed_by_a_real_answer_in_a_footer_line_counts(store, footer):
    store.write([peer("Another Claude session sent a message:\nfrom: chat-other\n\n[scheduled-turn] FYI.", 1), assistant("No response requested." + footer, 2)])
    assert store.count() == 1


def test_a_task_notification_turn_with_an_unmarked_reply_does_not_count(store):
    store.write([task_notice(1), assistant("The build finished; nothing to do.", 2)])
    assert store.count() == 0
    store.append([task_notice(3), assistant("[for Rowan] The build failed.", 4)])
    assert store.count() == 1


def test_a_sala_typed_line_and_a_hook_turn_are_not_the_owners(store):
    sala = human("<!-- sala --> wake up", 1)
    store.write([sala, assistant("Awake.", 2)])
    assert store.count() == 0
    hook = {"type": "user", "uuid": "hook-3", "timestamp": ts(3), "isMeta": True, "message": {"role": "user", "content": "A hook says the build is red."}}
    assert CT.classify_user(hook)["by"] == "other" and CT.classify_user(sala)["by"] == "other"
    store.append([hook, assistant("Seen.", 4)])
    assert store.count() == 0


STARTERS = {
    "a plugin": lambda m: {**peer("A plugin has a note.", m), "origin": {"kind": "plugin"}},
    "a queued task notification": lambda m: queued("<task-notification><summary>a job finished</summary></task-notification>", m, origin="task-notification"),
    "a hook line with no origin": lambda m: {"type": "user", "uuid": f"hook-{m}", "timestamp": ts(m), "isMeta": True, "message": {"role": "user", "content": "A hook says the build is red."}},
}


@pytest.mark.parametrize("name", list(STARTERS))
def test_a_turn_a_plugin_a_queued_task_notice_or_a_hook_started_counts_no_unmarked_reply(store, name):
    store.write([STARTERS[name](1), assistant("Noted. Nothing for you; I filed it.", 2)])
    assert store.count() == 0
    assert store.count(name="example-alpha-main") == 1       # another session counts it, as it always did


def test_a_scheduled_turns_replies_count_and_those_of_an_unprompted_turn_and_a_mid_text_mark_do_not(store):
    sched = "Another Claude session sent a message:\n[stackshot message] from chat-timer · Sat 10:00 · to chat-test\n\n[scheduled-turn] Summarize the night."
    store.write([peer("Another Claude session sent a message:\nfrom: chat-other\n\nFYI", 1), assistant("Noted.", 2),
                 peer("Another Claude session sent a message:\nfrom: chat-other\n\nSee [scheduled-turn] here", 3), assistant("Seen.", 4)])
    assert store.count() == 0
    store.append([peer(sched, 5), assistant("Night summary.", 6), human("<!-- sala --> [scheduled-turn] noon round", 7), assistant("Noon round.", 8)])
    assert store.count() == 2
    store.append([human("and the owner's own?", 9), assistant("Yes.", 10)])
    assert store.count() == 3


def test_the_owner_speaking_into_a_delivered_turn_makes_it_his(store):
    store.write([peer("Another Claude session sent a message:\nfrom: chat-third\n\nPlease review.", 1),
                 assistant("Looking.", 1, stop="tool_use", tool=True), tool_result(1),
                 human("hold on, what is this?", 2), assistant("A review request; I will pass it on.", 3)])
    assert store.count() == 1
    # typed while the session works (a queued line) is the same
    store.write([peer("Another Claude session sent a message:\nfrom: chat-third\n\nPlease review.", 1),
                 queued("what is this?", 2), assistant("A review request.", 3)])
    assert store.count() == 1


def test_only_the_replies_after_the_marker_count_and_hidden_ones_between_do_not(store):
    store.write([human("one", 1), assistant("Reply one.", 2),
                 peer("Another Claude session sent a message:\nfrom: chat-other\n\nbuild green", 3), assistant("Fine.", 4),
                 human("two", 5), assistant("Reply two.", 6),
                 peer("Another Claude session sent a message:\nfrom: chat-other\n\nagain", 7), assistant("[for Rowan] urgent: Look at this.", 8),
                 peer("Another Claude session sent a message:\nfrom: chat-other\n\nlast", 9), assistant("Fine.", 10)])
    assert store.count(0) == 3
    assert store.count(MS(2)) == 2
    assert store.count(MS(6)) == 1
    assert store.count(MS(8)) == 0


def test_a_reply_still_being_written_does_not_count_while_the_session_works(store):
    store.write([human("go", 1), assistant("Half a thought", 2, stop=None)])
    assert store.count(strict=True) == 0
    assert store.count() == 1


def test_the_count_stops_at_count_max(store):
    store.write([d for i in range(1, 16) for d in (human(f"q{i}", i), assistant(f"a{i}", i))])
    assert store.count() == UR.COUNT_MAX == 10


# ---------- another session is as it was ----------

def test_a_session_that_is_not_the_chat_session_counts_every_reply(store):
    lines = [human("one", 1), assistant("Reply one.", 2),
             peer("Another Claude session sent a message:\nfrom: chat-other\n\nbuild green", 3), assistant("Fine.", 4), task_notice(5), assistant("Done.", 6)]
    store.write(lines)
    assert store.count(name="example-alpha-main") == 3 == TR.count_replies_since(store.transcript, 0)
    assert store.count(name=CHAT) == 1
    # no chat session configured at all: the same plain rule for everyone
    plain = UR.ReadState(store.path, store.transcript.parent.parent, chat=lambda: "", owner=lambda: OWNER)
    assert plain.reply_count(CWD, SID, 0, name=CHAT) == 3


# ---------- the read marker ----------

def sd(name=CHAT, status="idle"):
    return {"name": name, "cwd": CWD, "sessionId": SID, "status": status, "role": "front"}


def test_first_sight_and_mark_read_stop_at_the_latest_reply_the_owner_would_see(store):
    store.write([human("one", 1), assistant("Reply one.", 2),
                 peer("Another Claude session sent a message:\nfrom: chat-other\n\nbuild green", 3), assistant("Fine.", 4)])
    now = MS(20)
    s = sd()
    store.st.annotate(scopes_of(s), now)
    assert json.loads(store.path.read_text())["sessions"][CHAT]["read"] == MS(2)       # not the hidden reply at minute 4
    # a hidden reply lands: no number; a reply for him lands: one
    store.append([peer("Another Claude session sent a message:\nfrom: chat-other\n\nagain", 5), assistant("Fine.", 6)])
    s = sd()
    store.st.annotate(scopes_of(s), now)
    assert (s["unread"], s["unread_count"]) == (False, 0)
    store.append([peer("Another Claude session sent a message:\nfrom: chat-other\n\nlook", 7), assistant("[for Rowan] urgent: Look.", 8),
                  peer("Another Claude session sent a message:\nfrom: chat-other\n\nlast", 9), assistant("Fine.", 10)])
    s = sd()
    store.st.annotate(scopes_of(s), now)
    assert (s["unread"], s["unread_count"]) == (True, 1)
    assert store.st.mark_read(CHAT, CWD, SID, now) is True
    assert json.loads(store.path.read_text())["sessions"][CHAT]["read"] == MS(8)       # the marked reply, not the hidden one after it
    assert store.st.mark_read(CHAT, CWD, SID, now) is False                            # the hidden reply after it moves nothing
    s = sd()
    store.st.annotate(scopes_of(s), now)
    assert (s["unread"], s["unread_count"]) == (False, 0)


def test_a_hidden_reply_alone_leaves_the_marker_where_it_was(store):
    store.write([peer("Another Claude session sent a message:\nfrom: chat-other\n\nhi", 1), assistant("Fine.", 2)])
    store.st.mark_read(CHAT, CWD, SID, MS(20))                       # the entry is made, but there is no reply the owner would see to move it to
    assert json.loads(store.path.read_text())["sessions"][CHAT]["read"] == 0
    assert store.st.mark_read(CHAT, CWD, SID, MS(21)) is False
    other = UR.ReadState(store.path, store.transcript.parent.parent, chat=lambda: CHAT, owner=lambda: OWNER)
    assert other.mark_read("example-alpha-main", CWD, SID, MS(20)) is True      # another session's marker moves to its latest reply as ever


# ---------- the count is what the page shows ----------

def shown_replies(lines) -> int:
    """The replies of the thread the chat view draws (chatkeep.Keeper over the lines): a message of the model that holds text and no tool call is a closing reply."""
    kp = CK.Keeper(SID, OWNER)
    n = 0
    for d in lines:
        if d["type"] == "assistant":
            for m in kp.feed(d):
                n += 1 if m.get("role") == "assistant" and m["blocks"] and all(b["kind"] == "text" for b in m["blocks"]) else 0
        else:
            kp.feed(d)
    return n


def rule_replies(lines) -> int:
    """The same, by the rule's plain view (chatturns.build_turns: a reply of a turn the owner started, a marked reply of a turn something else started)."""
    return sum(1 for e in view(CT.build_turns(lines)) if e["k"] in ("reply", "own"))


def mixed() -> list[dict]:
    return [human("What is due on Friday?", 1), assistant("Looking.", 1, stop="tool_use", tool=True), tool_result(1), assistant("Noon.", 2),
            peer("Another Claude session sent a message:\nfrom: chat-other\n\nThe slides are drawn.", 3), assistant("Noted.", 4),
            peer("Another Claude session sent a message:\nfrom: stackshot\n\nItem 7 changed.", 5), assistant("[for Rowan] Item 7 needs you.", 6),
            task_notice(7), assistant("Done.", 8),
            human("<!-- sala --> wake", 9), assistant("Awake.", 10),
            peer("Another Claude session sent a message:\nfrom: chat-third\n\nPlease review.", 11), human("what is this?", 12), assistant("A review.", 13),
            peer("Another Claude session sent a message:\nfrom: chat-third\n\nlast", 14), assistant("Fine.", 15)]


def test_the_count_equals_what_the_chat_view_shows_over_the_same_transcript(store):
    lines = mixed()
    store.write(lines)
    # his own turn's reply, the marked reply, and the reply of the review he spoke into; the peer, task, sala and hook turns' unmarked replies are not
    assert shown_replies(lines) == rule_replies(lines) == 3
    # the marked reply was written after an answer, so it is held and his next message withdraws it (SA-15, SA-16): the count leaves it out, as the thread does
    assert store.count() == 2


def test_the_count_and_the_view_agree_at_every_marker_and_every_window(store):
    """The scan starts where the Keeper has no turn open (a closing reply found inside its window), so a small window must give the answer a whole read gives."""
    store.write(mixed())
    whole = [r["ts"] for r in CU.visible_replies(store.transcript, OWNER, since_ms=-1, first=1 << 20)]
    for first in (1, 300, 900, 1 << 20):
        got = [r["ts"] for r in CU.visible_replies(store.transcript, OWNER, since_ms=-1, first=first, cap=1 << 20)]
        assert got == whole[-len(got):] and len(got) > 0, first
    for since in [0] + [MS(m) for m in range(1, 16)]:
        want = sum(1 for t in whole if t > since)
        for first in (1, 700, 1 << 20):
            assert CU.count_since(store.transcript, OWNER, since, first=first, cap=1 << 20) == want
            assert len([r for r in CU.visible_replies(store.transcript, OWNER, since_ms=since, first=first, cap=1 << 20) if r["ts"] > since]) == want, (since, first)


def test_the_scan_reads_no_further_back_than_the_plain_one_for_a_reader_who_is_current(store, monkeypatch):
    """A reader whose marker is at the latest reply costs one first-sized window in both scans."""
    filler = [tool_result(1) for _ in range(30)]
    store.write([human("q", 1), assistant("a", 2)] + filler + [human("q2", 3), assistant("a2", 4)])
    sizes = []
    real = CT._read_window
    monkeypatch.setattr(CT, "_read_window", lambda path, size, window: sizes.append(window) or real(path, size, window))
    assert CU.count_since(store.transcript, OWNER, MS(4)) == 0
    assert sizes == [TR.REPLY_TAIL]


# ---------- the cost of a reader far behind ----------

def _hidden_pile(n=20, kb=20):
    """`n` hidden turns (a peer message and its unmarked reply, `kb` KB each): more than the first window of traffic the owner never sees."""
    pad = "x" * (kb * 1024)
    return [d for i in range(n) for d in (peer(f"from: board\n\n{pad}", 3 + i), assistant(f"done {i}", 3 + i))]


def _clocked(store, monkeypatch):
    """A TTL clock the test moves, and a list of the windows the scan read."""
    clock = [1000.0]
    store.st.chat_now = lambda: clock[0]
    windows = []
    real = CT._read_window
    monkeypatch.setattr(CT, "_read_window", lambda path, size, window: windows.append(window) or real(path, size, window))
    return clock, windows


def test_a_widened_scan_is_not_repeated_within_the_ttl_and_is_rescanned_after_it(store, monkeypatch):
    store.write([human("q", 1), assistant("a", 2)] + _hidden_pile())
    clock, windows = _clocked(store, monkeypatch)
    assert store.count(MS(2)) == 0                       # the hidden pile is no unread reply
    assert max(windows) > TR.REPLY_TAIL                  # it had to widen past the first window
    first = len(windows)
    store.append([human("q2", 30), assistant("a2", 31)])  # the file changes, the clock does not move on
    clock[0] += CU.CHAT_TTL - 1
    assert store.count(MS(2)) == 0 and len(windows) == first            # kept, at most CHAT_TTL stale
    clock[0] += 2
    assert store.count(MS(2)) == 1 and len(windows) > first             # after the TTL it reads again and sees the new reply


def test_the_latest_reply_scan_is_kept_for_the_ttl_too(store, monkeypatch):
    store.write([human("q", 1), assistant("a", 2)] + _hidden_pile())
    clock, windows = _clocked(store, monkeypatch)
    assert store.st.reply_ts(CWD, SID, name=CHAT) == MS(2)
    first = len(windows)
    assert first > 1
    store.append([human("q2", 30), assistant("a2", 31)])
    assert store.st.reply_ts(CWD, SID, name=CHAT) == MS(2) and len(windows) == first
    clock[0] += CU.CHAT_TTL + 1
    assert store.st.reply_ts(CWD, SID, name=CHAT) == MS(31)


def test_a_scan_inside_the_first_window_is_exact_on_every_call(store, monkeypatch):
    store.write([human("q", 1), assistant("a", 2)])
    clock, windows = _clocked(store, monkeypatch)
    assert store.count(MS(2)) == 0
    for i in range(1, 4):
        store.append([human(f"q{i}", 10 + i), assistant(f"a{i}", 10 + i)])
        assert store.count(MS(2)) == i                    # no clock move, every append seen at once
    assert set(windows) <= {TR.REPLY_TAIL, CT.WINDOW_FIRST}   # the causal rule is always on: its one read of the facts is the only other window


def test_a_changed_owner_name_changes_the_count_without_a_file_change(store):
    store.write([peer("from: board\n\nItem 7 changed.", 1), assistant("[for Rowan] Item 7 needs your answer.", 2)])
    assert store.count() == 1
    store.st._owner = lambda: "Dana"
    assert store.count() == 0
    store.st._owner = lambda: OWNER
    assert store.count() == 1


# ---------- the route ----------

@pytest.mark.parametrize("served", [{"name": "example-alpha-main", "role": "front"}], indirect=True)
def test_the_chat_sessions_list_entry_and_post_read_follow_the_page(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", served["name"])
    path = transcript_file(served)
    now = int(time.time() * 1000)

    def at(sec):
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime((now + sec * 1000) / 1000)) + ".000Z"

    def put(lines):
        with path.open("a") as f:
            f.write("".join(json.dumps(d) + "\n" for d in lines))

    def stamped(d, sec):
        d["timestamp"] = at(sec)
        return d

    assert me(served)["unread_count"] == 0                     # first sight
    put([stamped(human("hello", 0), 60), stamped(assistant("Hi.", 0), 61)])
    assert me(served)["unread_count"] == 1
    put([stamped(peer("Another Claude session sent a message:\nfrom: chat-other\n\nbuild green", 0), 62), stamped(assistant("Fine.", 0), 63)])
    assert me(served)["unread_count"] == 1                     # the unmarked reply to it adds none
    code, body = call(served["url"], "POST", "/api/read", {"name": served["name"]})
    assert (code, body["ok"], body["moved"]) == (200, True, True)
    assert me(served)["unread_count"] == 0
    put([stamped(peer("Another Claude session sent a message:\nfrom: chat-other\n\nagain", 0), 64), stamped(assistant("Fine.", 0), 65)])
    assert me(served)["unread_count"] == 0
    assert call(served["url"], "POST", "/api/read", {"name": served["name"]})[1]["moved"] is False   # nothing the owner would see is newer


# ---------- the count reads the chat store (SALA_CHAT_FROM unset) ----------
# The store's times are made from now (a line older than the store's window rolls out of the live file, so a fixed date would break one day).
# The chat session's count is the store lines the session wrote to the owner (`to` "user") after the marker; the transcript is not read at all for it.

NOW = int(time.time() * 1000)
AT = lambda minute: NOW - 3600_000 + minute * 60_000    # noqa: E731  (the epoch ms of a minute, an hour before the test started)


@pytest.fixture
def from_store(store, tmp_path, monkeypatch):
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)
    root = tmp_path / "sala"
    root.mkdir()
    store.st.store_root = root

    class F:
        st, root_dir = store.st, root

        @staticmethod
        def typed(text, at):
            CS.append(root, CHAT, frm="user", to=CHAT, body=text, src="web", ts_ms=at)

        @staticmethod
        def delivered(text, at):
            CS.append(root, CHAT, frm="other", to=CHAT, body=text, src="hook-prompt", ts_ms=at)

        @staticmethod
        def reply(text, at):
            CS.write_reply(root, CHAT, text, ts_ms=at)

        @staticmethod
        def count(since=0):
            return store.st.reply_count(CWD, SID, since, name=CHAT)

    return F


def test_a_relayed_answer_the_transcript_hides_adds_one_to_the_count(store, from_store):
    # the 02:11 case: another session's message starts the turn and the reply to the owner does not open with his mark; the transcript rule hides it
    store.write([peer("Another Claude session sent a message:\nfrom: chat-other\n\nbuild green", 1), assistant("The build is green.", 2)])
    from_store.typed("anything new?", AT(0))
    from_store.delivered("Another Claude session sent a message:\nfrom: chat-other\n\nbuild green", AT(1))
    from_store.reply("The build is green.", AT(2))
    assert from_store.count() == 1
    assert from_store.st.reply_ts(CWD, SID, name=CHAT) == AT(2)


def test_a_reply_to_sessions_only_adds_nothing_and_moves_no_marker(store, from_store):
    from_store.typed("hi", AT(1))
    from_store.reply("Hello.", AT(2))
    from_store.delivered("Another Claude session sent a message:\nfrom: chat-other\n\nping", AT(3))
    from_store.reply("[sessions only] Acknowledged, nothing for the owner.", AT(4))
    assert from_store.count() == 1
    assert from_store.st.reply_ts(CWD, SID, name=CHAT) == AT(2)
    assert from_store.count(since=AT(2)) == 0


def test_the_marker_and_the_count_follow_the_store_lines(store, from_store):
    s = sd()
    from_store.reply("Reply one.", AT(2))
    from_store.st.annotate(scopes_of(s), AT(20))                        # first sight: nothing is unread
    assert json.loads(store.path.read_text())["sessions"][CHAT]["read"] == AT(2)
    from_store.reply("Reply two.", AT(5))
    from_store.delivered("Another Claude session sent a message:\nfrom: chat-other\n\nnote", AT(6))
    from_store.reply("[sessions only] Filed.", AT(7))
    s = sd()
    from_store.st.annotate(scopes_of(s), AT(20))
    assert (s["unread"], s["unread_count"]) == (True, 1)
    assert from_store.st.mark_read(CHAT, CWD, SID, AT(20)) is True
    assert json.loads(store.path.read_text())["sessions"][CHAT]["read"] == AT(5)
    assert from_store.st.mark_read(CHAT, CWD, SID, AT(21)) is False       # the sessions-only line moves nothing
    s = sd()
    from_store.st.annotate(scopes_of(s), AT(20))
    assert (s["unread"], s["unread_count"]) == (False, 0)


def test_a_refused_reply_and_a_void_reply_to_a_delivered_message_are_not_counted(store, from_store):
    from_store.typed("hi", AT(1))
    from_store.reply("Hello.", AT(2))
    CS.write_reply(from_store.root_dir, CHAT, "Draft.", ts_ms=AT(3), status="refused")
    from_store.delivered("Another Claude session sent a message:\nfrom: chat-other\n\nping", AT(4))
    from_store.reply("No response requested.", AT(5))
    assert from_store.count() == 1


def test_a_store_that_grows_is_counted_again_and_a_rolled_file_is_read_whole(store, from_store):
    from_store.reply("One.", AT(1))
    assert from_store.count() == 1
    from_store.reply("Two.", AT(2))
    assert from_store.count() == 2                                       # the new line only was read
    live = CS._dir(from_store.root_dir) / f"{CHAT}.jsonl"
    keep = live.read_bytes().split(b"\n")[1] + b"\n"
    live.write_bytes(keep)                                               # a roll left a shorter file
    assert from_store.count() == 1


def test_the_old_path_is_kept_behind_the_flag(store, from_store, monkeypatch):
    from_store.reply("Only in the store.", AT(2))
    store.write([human("hi", 1), assistant("In the transcript.", 3)])
    assert from_store.count() == 1
    monkeypatch.setenv("SALA_CHAT_FROM", "transcript")
    assert from_store.st.reply_ts(CWD, SID, name=CHAT) == MS(3)


# ---------- a store that cannot be read never fails the list ----------

def _hand_written(root, name, rows):
    d = CS._dir(root)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{CS._stem(name)}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


def _line(seq, frm, to, body, at, **more):
    return {"v": 1, "id": f"r:{CHAT}:{seq}", "seq": seq, "from": frm, "to": to, "kind": "text", "status": "ok", "label": None, "bg": 0, "body": body, "ts": at,
            "day": "2026-12-01", "src": "hook-stop", **more}


def test_a_store_that_cannot_be_opened_does_not_fail_the_list_and_the_transcript_is_read(store, from_store):
    store.write([human("hi", 1), assistant("From the transcript.", 3)])
    (CS._dir(from_store.root_dir) / f"{CHAT}.jsonl").mkdir(parents=True)          # a store that cannot be opened
    s = sd()
    from_store.st.annotate(scopes_of(s), AT(20))                         # first sight
    store.append([peer("Another Claude session sent a message:\nfrom: chat-other\n\nlook", 4), assistant("[for Rowan] urgent: Look.", 5)])
    s = sd()
    from_store.st.annotate(scopes_of(s), AT(20))
    assert (s["unread"], s["unread_count"]) == (True, 1)                 # the transcript's answer for this call
    assert from_store.st.mark_read(CHAT, CWD, SID, AT(20)) is True


def test_a_session_name_the_store_rejects_does_not_fail_the_list(store, from_store):
    bad = ".bad-name"
    state = UR.ReadState(store.path, store.transcript.parent.parent, chat=lambda: bad, owner=lambda: OWNER, store_root=from_store.root_dir)
    store.write([human("hi", 1), assistant("Hello.", 2)])
    s = sd(bad)
    state.annotate(scopes_of(s), AT(20))
    store.append([human("again", 7), assistant("Second.", 8)])
    s = sd(bad)
    state.annotate(scopes_of(s), AT(20))
    assert (s["unread"], s["unread_count"]) == (True, 1)
    assert state.mark_read(bad, CWD, SID, AT(21)) is True


# ---------- the marker a transcript made, at the first read of the store ----------

def test_a_store_reply_just_after_a_transcripts_marker_is_that_reply_and_a_later_one_is_new(store, from_store):
    marker = AT(10)
    store.path.parent.mkdir(parents=True, exist_ok=True)
    store.path.write_text(json.dumps({"version": 1, "sessions": {CHAT: {"read": marker, "seen": marker}}}))
    from_store.reply("The reply the owner already read.", marker + 5_000)
    s = sd()
    from_store.st.annotate(scopes_of(s), AT(20))
    assert (s["unread"], s["unread_count"]) == (False, 0)
    from_store.reply("A new one.", marker + 300_000)
    s = sd()
    from_store.st.annotate(scopes_of(s), AT(20))
    assert (s["unread"], s["unread_count"]) == (True, 1)
    from_store.st.mark_read(CHAT, CWD, SID, AT(20))
    assert json.loads(store.path.read_text())["sessions"][CHAT]["store"] is True      # the marker is a store time now: no grace
    from_store.reply("Right after it.", marker + 300_000 + 5_000)
    s = sd()
    from_store.st.annotate(scopes_of(s), AT(20))
    assert s["unread_count"] == 1


# ---------- the grace is spent once; the store flag follows the store; a poisoned file is parsed once; the others cost no store work ----------

def _legacy_marker(store, at):
    store.path.parent.mkdir(parents=True, exist_ok=True)
    store.path.write_text(json.dumps({"version": 1, "sessions": {CHAT: {"read": at, "seen": at}}}))


def test_the_grace_of_a_transcripts_marker_is_spent_by_the_first_read_of_the_store(store, from_store):
    marker = AT(10)
    _legacy_marker(store, marker)
    from_store.reply("The reply the owner already read.", marker + 5_000)
    s = sd()
    from_store.st.annotate(scopes_of(s), marker + 10_000)           # no mark_read anywhere
    assert (s["unread"], s["unread_count"]) == (False, 0)
    assert json.loads(store.path.read_text())["sessions"][CHAT]["store"] is True
    from_store.reply("New, one minute after the marker.", marker + 60_000)
    s = sd()
    from_store.st.annotate(scopes_of(s), marker + 70_000)
    assert (s["unread"], s["unread_count"]) == (True, 1)


def test_the_store_flag_is_set_only_for_a_time_that_came_from_the_store(store, from_store):
    store.write([human("hi", 1), assistant("From the transcript.", 3)])
    (CS._dir(from_store.root_dir) / f"{CHAT}.jsonl").mkdir(parents=True)
    s = sd()
    from_store.st.annotate(scopes_of(s), AT(20))                                  # first sight, the transcript answers
    assert "store" not in json.loads(store.path.read_text())["sessions"][CHAT]
    store.append([human("again", 7), assistant("Second.", 8)])
    assert from_store.st.mark_read(CHAT, CWD, SID, AT(21)) is True
    assert "store" not in json.loads(store.path.read_text())["sessions"][CHAT]    # the time was the transcript's


def test_a_file_that_cannot_be_parsed_is_parsed_once_for_each_change(store, from_store, monkeypatch):
    _hand_written(from_store.root_dir, CHAT, [_line(1, CHAT, "user", "Hello.", AT(1))])
    folds = []

    def broken(rows):
        folds.append(1)
        raise ValueError("a file that cannot be folded")
    monkeypatch.setattr(CS, "_fold", broken)
    for _ in range(4):
        assert from_store.count() == 0                                            # no transcript: 0, and no failure
    assert len(folds) == 1
    with (CS._dir(from_store.root_dir) / f"{CHAT}.jsonl").open("a") as f:
        f.write(json.dumps(_line(3, CHAT, "user", "More.", AT(3))) + "\n")
    from_store.count()
    from_store.count()
    assert len(folds) == 2


def test_a_store_file_that_cannot_be_opened_falls_back_like_a_corrupt_one(store, from_store):
    store.write([human("hi", 1), assistant("From the transcript.", 3)])
    (CS._dir(from_store.root_dir) / f"{CHAT}.jsonl").mkdir(parents=True)          # stat works, open does not
    assert from_store.count() == 1
    assert from_store.st.reply_ts(CWD, SID, name=CHAT) == MS(3)


def test_a_timestamp_that_is_a_bool_is_no_reply_time(store, from_store):
    _hand_written(from_store.root_dir, CHAT, [_line(1, CHAT, "user", "Hi.", AT(1)), _line(2, CHAT, "user", "Odd.", True), _line(3, CHAT, "user", "Fine.", AT(3))])
    assert from_store.count() == 2                                                # the line with a bool for its time is none of them
    assert from_store.st.reply_ts(CWD, SID, name=CHAT) == AT(3)


def test_the_other_sessions_cost_no_store_work_and_the_chat_name_is_read_once(store, from_store, monkeypatch):
    names = []
    state = UR.ReadState(store.path, store.transcript.parent.parent, chat=lambda: (names.append(1), CHAT)[1], owner=lambda: OWNER, store_root=from_store.root_dir)
    store.write([human("hi", 1), assistant("Hello.", 2)])
    from_store.reply("Hello.", AT(2))
    checked = []
    real = CU.from_store
    monkeypatch.setattr(CU, "from_store", lambda root: (checked.append(1), real(root))[1])
    state.annotate(scopes_of(*[sd(CHAT)] + [sd(f"demo-{n}") for n in range(6)]), AT(20))
    names.clear(), checked.clear()
    state.annotate(scopes_of(*[sd(CHAT)] + [sd(f"demo-{n}") for n in range(6)]), AT(20))
    assert len(names) == 1 and len(checked) == 1


# ---------- the count is the transcript's (the Keeper's rule), from the store's lines ----------

TURNS = {
    "typed": [("human", "status?"), ("reply", "Done.")],
    "peer plain": [("peer", "Another Claude session sent a message:\nfrom: demo-a\n\nbuild green"), ("reply", "The build is green.")],
    "peer for owner": [("peer", "Another Claude session sent a message:\nfrom: demo-a\n\nbuild green"), ("reply", "[for Rowan] The build is green.")],
    "peer urgent": [("peer", "Another Claude session sent a message:\nfrom: demo-a\n\nbuild red"), ("reply", "[for Rowan] urgent: the disk is full.")],
    "task plain": [("task", "<task-notification><summary>Background command finished</summary></task-notification>"), ("reply", "The command finished.")],
    "task for owner": [("task", "<task-notification><summary>Background command finished</summary></task-notification>"), ("reply", "[for Rowan] It finished.")],
    "stackshot plain": [("peer", "[stackshot message] from board-x\n\nnote"), ("reply", "Noted.")],
    "scheduled": [("peer", "[scheduled-turn] morning report"), ("reply", "Report: all quiet.")],
    "scheduled sala-marked": [("sala", "<!-- sala --> [scheduled-turn] morning report"), ("reply", "Report: all quiet.")],
    "scheduled from header": [("peer", "from: demo-a\n[scheduled-turn] morning report"), ("reply", "Report: all quiet.")],
    "scheduled stackshot header": [("peer", "[stackshot message] from board-x\n[scheduled-turn] morning report"), ("reply", "Report: all quiet.")],
    "sessions only in a typed turn": [("human", "status?"), ("reply", "[sessions only] Filed.")],
    "sessions only in a peer turn": [("peer", "Another Claude session sent a message:\nfrom: demo-a\n\nping"), ("reply", "[sessions only] Filed.")],
    "peer then typed": [("peer", "Another Claude session sent a message:\nfrom: demo-a\n\nping"), ("reply", "Plain."), ("human", "and?"), ("reply", "Answer.")],
    "hook feedback after a peer turn": [("peer", "Another Claude session sent a message:\nfrom: demo-a\n\nping"), ("reply", "Plain."),
                                        ("hook", "Stop hook feedback:\nsay it again"), ("reply", "Plain again.")],
}


@pytest.mark.parametrize("name", list(TURNS))
def test_the_store_count_is_the_transcripts(name, store, from_store, tmp_path):
    lines, minute = [], 0
    for kind, text in TURNS[name]:
        minute += 1
        if kind == "human":
            lines.append(human(text, minute))
            from_store.typed(text, AT(minute))
        elif kind == "reply":
            lines.append(assistant(text, minute))
            from_store.reply(text, AT(minute))
        elif kind == "sala":
            lines.append(human(text, minute))
            from_store.delivered(text, AT(minute))
        elif kind == "task":
            lines.append(task_notice(minute))
            CS.write_input(from_store.root_dir, CHAT, text, "hook-prompt", ts_ms=AT(minute))
        elif kind == "hook":
            lines.append({"type": "user", "uuid": f"h-{minute}", "timestamp": ts(minute), "isMeta": True, "message": {"role": "user", "content": text}})
            CS.write_input(from_store.root_dir, CHAT, text, "hook-prompt", ts_ms=AT(minute))
        else:
            lines.append(peer(text, minute))
            from_store.delivered(text, AT(minute))
    store.write(lines)
    plain = UR.ReadState(tmp_path / "state" / "plain.json", store.transcript.parent.parent, chat=lambda: CHAT, owner=lambda: OWNER)
    assert from_store.count() == plain.reply_count(CWD, SID, 0, name=CHAT)


def test_a_peers_plain_reply_adds_nothing_and_an_urgent_or_marked_one_adds_one(from_store):
    from_store.delivered("Another Claude session sent a message:\nfrom: demo-a\n\nping", AT(1))
    from_store.reply("Plain.", AT(2))
    assert from_store.count() == 0
    from_store.reply("[for Rowan] urgent: the disk is full.", AT(3))
    assert from_store.count() == 1 and from_store.st.reply_ts(CWD, SID, name=CHAT) == AT(3)


def test_a_stop_hook_feedback_line_does_not_make_the_next_reply_the_owners(from_store):
    CS.write_input(from_store.root_dir, CHAT, "Another Claude session sent a message:\nfrom: demo-a\n\nping", "hook-prompt", ts_ms=AT(1))
    from_store.reply("Plain.", AT(2))
    CS.write_input(from_store.root_dir, CHAT, "Stop hook feedback:\nsay it again", "hook-prompt", ts_ms=AT(3))
    from_store.reply("Plain again.", AT(4))
    assert from_store.count() == 0
    from_store.typed("what now?", AT(5))                       # the owner's own words are his
    from_store.reply("This.", AT(6))
    assert from_store.count() == 1


def test_a_reply_timed_far_ahead_is_no_reply_and_cannot_make_the_marker_unreachable(from_store):
    from_store.typed("hi", AT(1))
    from_store.reply("Real.", AT(2))
    from_store.reply("Odd.", AT(0) + 400 * 86400 * 1000)
    assert from_store.count() == 1
    assert from_store.st.reply_ts(CWD, SID, name=CHAT) == AT(2)


def test_mark_read_keeps_the_store_flag_when_the_transcript_gave_the_time(store, from_store):
    s = sd()
    from_store.typed("hi", AT(1))
    from_store.reply("Hello.", AT(2))
    from_store.st.annotate(scopes_of(s), AT(20))
    assert json.loads(store.path.read_text())["sessions"][CHAT]["store"] is True
    from_store.st.mark_read(CHAT, CWD, SID, AT(21))
    later = assistant("From the transcript.", 3)
    later["timestamp"] = datetime.fromtimestamp(AT(10) / 1000, timezone.utc).isoformat().replace("+00:00", "Z")
    store.write([human("hi", 1), later])
    (CS._dir(from_store.root_dir) / f"{CHAT}.jsonl").unlink()
    (CS._dir(from_store.root_dir) / f"{CHAT}.jsonl").mkdir()          # the store cannot be read now: the transcript's time is used
    assert from_store.st.mark_read(CHAT, CWD, SID, AT(22)) is True
    assert json.loads(store.path.read_text())["sessions"][CHAT]["store"] is True


def test_a_torn_last_line_is_waited_for_and_the_store_is_not_read_again_from_the_start(from_store, monkeypatch):
    from_store.typed("hi", AT(1))
    from_store.reply("Hello.", AT(2))
    path = CS._dir(from_store.root_dir) / f"{CHAT}.jsonl"
    with path.open("ab") as f:
        f.write(b'{"v": 1, "id": "r:x')                           # a line being written
    folds = []
    real = CU._replies
    monkeypatch.setattr(CU, "_replies", lambda *a, **k: (folds.append(1), real(*a, **k))[1])
    assert from_store.count() == 1
    n = len(folds)
    from_store.count()
    from_store.count()
    assert len(folds) == n                                          # the torn tail is not a reason to read it all again


@pytest.mark.parametrize("kind", ["loop", "dangling"])
def test_a_store_path_that_is_a_broken_link_falls_back_to_the_transcript(kind, store, from_store):
    store.write([human("hi", 1), assistant("From the transcript.", 3)])
    link = CS._dir(from_store.root_dir) / f"{CHAT}.jsonl"
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(link.name if kind == "loop" else "/srv/none/absent.jsonl")
    assert from_store.count() == 1
    assert from_store.st.reply_ts(CWD, SID, name=CHAT) == MS(3)


def test_a_void_line_with_a_list_ref_is_skipped_and_the_rest_of_the_file_is_read(from_store):
    from_store.typed("hi", AT(1))
    from_store.reply("Hello.", AT(2))
    with (CS._dir(from_store.root_dir) / f"{CHAT}.jsonl").open("a") as f:
        f.write(json.dumps({"v": 1, "id": f"r:{CHAT}:3", "seq": 3, "kind": "void", "ref": ["not", "an", "id"], "ts": AT(3)}) + "\n")
    from_store.typed("again", AT(4))
    from_store.reply("Second.", AT(5))
    assert from_store.count() == 2
    assert from_store.st.reply_ts(CWD, SID, name=CHAT) == AT(5)


def test_a_stub_reply_of_a_turn_the_owner_typed_counts_as_it_does_on_the_transcript(from_store):
    from_store.typed("anything?", AT(1))
    from_store.reply("No response requested.", AT(2))
    assert from_store.count() == 1


# ---------- a session with no store file is read from the transcript ----------

def test_a_finished_reply_with_no_store_file_counts_as_the_transcript_counts_it(store, from_store, monkeypatch):
    store.write([human("hi", 1), assistant("From the transcript.", 3)])
    assert not (CS._dir(from_store.root_dir) / f"{CHAT}.jsonl").exists()
    assert from_store.count() == 1
    assert from_store.st.reply_ts(CWD, SID, name=CHAT) == MS(3)
    monkeypatch.setenv("SALA_CHAT_FROM", "transcript")                      # the old path over the same lines
    assert (from_store.count(), from_store.st.reply_ts(CWD, SID, name=CHAT)) == (1, MS(3))


def test_a_link_to_nothing_is_read_from_the_transcript_and_the_store_counts_again_when_it_is_whole(store, from_store):
    store.write([human("hi", 1), assistant("From the transcript.", 3)])
    path = CS._dir(from_store.root_dir) / f"{CHAT}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to("/srv/none/store.jsonl")
    assert from_store.count() == 1
    path.unlink()
    from_store.typed("hi", MS(1))
    from_store.reply("From the transcript.", MS(3) + 2000)
    assert from_store.count() == 1


def test_a_store_file_that_appears_later_does_not_count_the_reply_the_transcript_counted_twice(store, from_store):
    store.write([human("hi", 1), assistant("From the transcript.", 3)])
    s = sd()
    from_store.st.annotate(scopes_of(s), AT(20))                              # first sight, no store file: the marker is the transcript's
    store.append([human("again", 7), assistant("Second.", 8)])
    s = sd()
    from_store.st.annotate(scopes_of(s), AT(20))
    assert (s["unread"], s["unread_count"]) == (True, 1)
    assert "store" not in json.loads(store.path.read_text())["sessions"][CHAT]   # the row is not flagged while the transcript answers
    from_store.typed("hi", MS(1))                                              # the Stop hook's lines arrive, a moment after the transcript's
    from_store.reply("From the transcript.", MS(3) + 2000)
    from_store.typed("again", MS(7))
    from_store.reply("Second.", MS(8) + 2000)
    s = sd()
    from_store.st.annotate(scopes_of(s), AT(20))
    assert s["unread_count"] == 1                                              # the same one reply, not two


def test_a_reply_the_screen_leaves_out_after_the_switch_is_not_counted(store, monkeypatch):
    """SALA_CHAT_FROM=transcript: from the chat session's switch to sent lines on the screen draws none of its turns' words, so none is counted or marks the
    point he has read to; the ones before the switch count as ever, and the switch is seen with no change to the transcript."""
    monkeypatch.setenv("SALA_CHAT_SESSION", CHAT)
    monkeypatch.setenv("SALA_CHAT_FROM", "transcript")
    root = store.path.parent / "sala-state"
    root.mkdir(parents=True)
    st = UR.ReadState(store.path, store.transcript.parent.parent, chat=lambda: CHAT, owner=lambda: OWNER, store_root=root)
    store.write([human("one", 1), assistant("Reply one.", 2), human("two", 3), assistant("Reply two.", 4)])
    assert (st.reply_count(CWD, SID, 0, name=CHAT), st.reply_ts(CWD, SID, name=CHAT)) == (2, MS(4))
    CS._mark_sends_only(root, CS.write_stem(root, CHAT), MS(3))
    assert (st.reply_count(CWD, SID, 0, name=CHAT), st.reply_ts(CWD, SID, name=CHAT)) == (1, MS(2))
