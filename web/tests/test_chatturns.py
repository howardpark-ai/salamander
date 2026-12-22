"""The chat session's turns (chatturns.py): who started a turn, what shows, what is kept back.

The rule was established from real transcripts (the module's docstring has it and the shapes below are the ones those transcripts hold); the
fixtures here are small, made-up lines of exactly those shapes. Names and texts are invented (`chat-test`, `chat-other`, "Rowan").

What is held:
  - typed (origin.kind human; a queued_command attachment with origin human; a slash command typed in the pane) starts the owner's turn;
  - delivered (peer, task-notification, plugin, the meta lines with no origin, an sdk prompt, an unknown kind, and any line whose text starts
    with sala's mark `<!-- sala -->` and a space, whatever its origin says) starts a hidden turn;
  - tool results, sidechain lines and compaction stubs are no turn at all;
  - only the FINAL reply of a turn shows: narration before a tool call (stop_reason tool_use) never does;
  - a hidden turn shows only when its final reply opens with the owner's mark, `[for Rowan]`, and then without the mark;
  - every other hidden turn is one kept line (never nothing), with the source in plain words and the reply's last line, footer notes aside.
"""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from sala_web import chatkeep as CK
from sala_web import chatview as CV
from sala_web import chatturns as CT
from test_reply_footer import NODE, SHARED

OWNER = "Rowan"
_n = [0]


def ts(minute: int, hour: int = 10, day: int = 14) -> str:
    return f"2026-10-{day:02d}T{hour:02d}:{minute:02d}:00.000Z"


def _id() -> str:
    _n[0] += 1
    return f"u-{_n[0]}"


def human(text, minute=0, **kw):
    d = {"type": "user", "uuid": _id(), "timestamp": ts(minute), "origin": {"kind": "human"}, "promptSource": "typed",
         "message": {"role": "user", "content": text}}
    d.update(kw)
    return d


def queued(text, minute=0, origin="human"):
    return {"type": "attachment", "uuid": _id(), "timestamp": ts(minute),
            "attachment": {"type": "queued_command", "prompt": text, "origin": {"kind": origin}, "commandMode": "prompt"}}


def peer(text, minute=0, **kw):
    d = {"type": "user", "uuid": _id(), "timestamp": ts(minute), "isMeta": True, "origin": {"kind": "peer"},
         "message": {"role": "user", "content": [{"type": "text", "text": text}]}}
    d.update(kw)
    return d


def assistant(text, minute=0, stop="end_turn", tool=False):
    content = [{"type": "text", "text": text}]
    if tool:
        content.append({"type": "tool_use", "id": "t1", "name": "Bash", "input": {}})
    return {"type": "assistant", "uuid": _id(), "timestamp": ts(minute),
            "message": {"role": "assistant", "model": "claude-opus-5-5", "stop_reason": stop, "content": content}}


def tool_result(minute=0):
    return {"type": "user", "uuid": _id(), "timestamp": ts(minute), "toolUseResult": {"stdout": "ok"},
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}}


def bang(command, minute=0):
    """A `!` shell command the person typed in the pane: no origin."""
    return {"type": "user", "uuid": _id(), "timestamp": ts(minute), "message": {"role": "user", "content": f"<bash-input>{command}</bash-input>"}}


def bang_result(out="ran", minute=0):
    return {"type": "user", "uuid": _id(), "timestamp": ts(minute),
            "message": {"role": "user", "content": f"<bash-stdout>{out}</bash-stdout><bash-stderr></bash-stderr>"}}


def entries(lines, owner=OWNER, strict=False):
    return view(CT.build_turns(lines, strict), owner)


def view(turns, owner=OWNER):
    """The rule's plain view of a transcript, one entry per thing the owner would read: what he typed ("me"), the final reply of a turn he started ("reply"),
    a marked reply of a turn something else started ("own") and one quiet line for every other hidden turn ("kept"). The chat session's thread is drawn by
    chatkeep.Keeper (test_chatkeep.py holds that); this view is only how these tests read what build_turns decided."""
    mark = CT._mark_re(owner)
    out = []
    for t in turns:
        if t.by == "human":
            if t.user is not None:
                out.append({"k": "me", "ts": t.user["ts"], "id": t.user["uuid"], "text": t.user["text"], "images": t.user["images"]})
            for r in t.replies:
                if r.get("extra_user"):
                    x = r["extra_user"]
                    out.append({"k": "me", "ts": x["ts"], "id": x["uuid"], "text": x["text"], "images": x["images"]})
                elif r["text"]:
                    out.append({"k": "reply", "ts": r["ts"], "id": r["uuid"], "text": mark.sub("", r["text"], count=1).strip() or r["text"]})
            continue
        last = next((r for r in reversed(t.replies) if r["text"]), None)
        if last is not None and mark.match(last["text"]) and mark.sub("", last["text"], count=1).strip():
            out.append({"k": "own", "ts": last["ts"], "id": last["uuid"], "text": mark.sub("", last["text"], count=1).strip()})
            continue
        src = t.src or {"kind": "other", "name": ""}
        out.append({"k": "kept", "ts": t.start_ts, "id": t.uuid, "src": {"kind": src["kind"], "name": src.get("name", "")},
                    "what": CT._phrase(src) if src.get("text") is not None else "",
                    "did": CT._last_line(mark.sub("", last["text"], count=1)) if last else "", "open": last is None})
    return out


def kinds(es):
    return [e["k"] for e in es]


# ---------- what the owner typed, and the final reply ----------

def test_a_typed_message_and_the_final_reply_show_and_the_tool_calls_do_not():
    es = entries([human("What is due on Friday?", 1),
                  assistant("Let me look.", 1, stop="tool_use", tool=True), tool_result(1),
                  assistant("Checking the notes too.", 2, stop="tool_use", tool=True), tool_result(2),
                  assistant("The deck is due at noon.", 3)])
    assert kinds(es) == ["me", "reply"]
    assert es[0]["text"] == "What is due on Friday?" and es[1]["text"] == "The deck is due at noon."


def test_a_reply_that_is_still_being_written_does_not_show_while_the_session_works():
    lines = [human("Hello", 1), assistant("Half a thought", 2, stop=None)]
    assert kinds(entries(lines, strict=True)) == ["me"]
    assert kinds(entries(lines, strict=False)) == ["me", "reply"]


def test_a_message_typed_while_the_session_works_joins_the_turn_and_one_reply_follows():
    es = entries([human("Start the redraw", 1), assistant("On it.", 1, stop="tool_use", tool=True), tool_result(1),
                  queued("and use headline B", 2), assistant("Redrawn with headline B.", 3)])
    assert kinds(es) == ["me", "me", "reply"]
    assert es[1]["text"] == "and use headline B"


def test_a_message_after_a_final_reply_starts_a_new_turn():
    es = entries([human("one", 1), assistant("first", 2), human("two", 3), assistant("second", 4)])
    assert kinds(es) == ["me", "reply", "me", "reply"]


def test_a_slash_command_typed_in_the_pane_is_the_owners_and_its_output_is_not_a_turn():
    cmd = {"type": "user", "uuid": _id(), "timestamp": ts(1), "message": {"role": "user", "content": "<command-name>/model</command-name>\n<command-args>opus</command-args>"}}
    out = {"type": "user", "uuid": _id(), "timestamp": ts(1), "message": {"role": "user", "content": "<local-command-stdout>Set model</local-command-stdout>"}}
    es = entries([cmd, out])
    assert kinds(es) == ["me"] and es[0]["text"] == "/model opus"


def test_a_bang_command_after_a_closed_turn_is_the_persons_and_so_is_its_answer():
    es = entries([human("go", 1), assistant("Done.", 2), bang("ls demo", 3), bang_result("a.txt", 3), assistant("One file.", 4)])
    assert kinds(es) == ["me", "reply", "me", "reply"] and es[2]["text"] == "! ls demo" and es[3]["text"] == "One file."


@pytest.mark.parametrize("lines, shown", [
    ([bang("ls", 1), bang_result("a", 1), peer("news", 2), assistant("Filed.", 2)], ["me", "kept"]),
    ([human("go", 1), assistant("On it.", 1, stop="tool_use", tool=True), bang("ls", 2), bang_result("a", 2), peer("news", 3), assistant("Done.", 3)],
     ["me", "me", "reply"]),
    ([bang("ls", 1), bang_result("a", 1), assistant("Reading.", 2, stop="tool_use", tool=True), tool_result(2), peer("news", 2), assistant("Read.", 3)],
     ["me", "reply"]),
    ([bang("sleep 9", 1), peer("news", 2), assistant("Waited.", 3)], ["me", "reply"]),
], ids=["nothing-answers-it", "in-an-open-turn", "the-session-answers", "still-running"])
def test_a_bang_command_that_found_no_turn_open_ends_its_turn_at_its_output(lines, shown):
    assert kinds(entries(lines)) == shown


def test_images_pasted_with_a_message_are_counted_not_shown():
    d = human("see this", 1)
    d["message"]["content"] = [{"type": "text", "text": "see this"}, {"type": "image", "source": {}}]
    es = entries([d, assistant("Seen.", 2)])
    assert es[0]["images"] == 1 and es[0]["text"] == "see this"


# ---------- what something else started ----------

def test_a_turn_another_session_started_is_one_kept_line_with_its_source_and_the_replys_last_line():
    es = entries([peer("Another Claude session sent a message:\nfrom: chat-other\n\nThe slides are drawn, please check them.", 5),
                  assistant("Noted.\nNothing for you; I filed it on the item.", 6)])
    assert kinds(es) == ["kept"]
    k = es[0]
    assert k["src"] == {"kind": "session", "name": "chat-other"}
    assert k["what"] == "The slides are drawn, please check them."
    assert k["did"] == "Nothing for you; I filed it on the item."
    assert k["open"] is False


def test_the_board_sala_and_a_background_task_are_told_apart_in_plain_words():
    cases = [
        ("Another Claude session sent a message:\nfrom: stackshot\n\nAn item changed.", "board"),
        ("Another Claude session sent a message:\n[stackshot message] from chat-other · Tue 10:00 · to x\n\nHello", "session"),
        ("Another Claude session sent a message:\n[sala op 123] reboot done", "sala"),
        ("Another Claude session sent a message:\n[sala note 4] you left a note", "sala"),
        ("Another Claude session sent a message:\n[anchor] item 7: a reply came", "board"),
        ('Another Claude session sent a message:\n<cross-session-message from="x:/y" from-name="chat-other">\nhi\n</cross-session-message>', "session"),
    ]
    for text, kind in cases:
        es = entries([peer(text, 1), assistant("ok", 2)])
        assert es[0]["k"] == "kept" and es[0]["src"]["kind"] == kind, (text, es)
    task = {"type": "user", "uuid": _id(), "timestamp": ts(1), "origin": {"kind": "task-notification"},
            "message": {"role": "user", "content": "<task-notification><summary>Background command \"wait\" completed</summary></task-notification>"}}
    es = entries([task, assistant("ok", 2)])
    assert es[0]["src"]["kind"] == "task" and es[0]["what"] == 'Background command "wait" completed'


def test_a_hidden_turn_shows_only_when_its_reply_opens_with_the_owners_mark_and_the_mark_goes():
    es = entries([peer("Another Claude session sent a message:\nfrom: chat-other\n\nSlide 4 is in.", 1),
                  assistant("[for Rowan] The new slide 4 is in: one chart.", 2)])
    assert kinds(es) == ["own"] and es[0]["text"] == "The new slide 4 is in: one chart."


def test_a_mark_for_someone_else_or_in_the_middle_of_a_reply_does_not_show_the_turn():
    for reply in ("[for Someone] hi", "Noted. [for Rowan] hi", "[for Rowan]"):
        es = entries([peer("Another Claude session sent a message:\nfrom: chat-other\n\nhi", 1), assistant(reply, 2)])
        assert kinds(es) == ["kept"], reply


def test_a_hidden_turn_with_no_reply_yet_is_a_kept_line_that_says_so():
    es = entries([peer("Another Claude session sent a message:\nfrom: chat-other\n\nhi", 1)])
    assert kinds(es) == ["kept"] and es[0]["open"] is True


def test_the_owner_speaking_into_a_turn_something_else_started_makes_it_his():
    es = entries([peer("Another Claude session sent a message:\nfrom: chat-other\n\nhi", 1), human("wait, hold on", 2), assistant("Holding.", 3)])
    assert kinds(es) == ["me", "reply"]


def test_a_delivered_message_while_a_turn_is_open_joins_it_and_adds_no_line():
    es = entries([human("start", 1), assistant("working", 1, stop="tool_use", tool=True), tool_result(1),
                  peer("Another Claude session sent a message:\nfrom: chat-other\n\nFYI", 2), assistant("done", 3)])
    assert kinds(es) == ["me", "reply"]


def test_a_hook_that_sends_a_turn_back_for_one_more_reply_belongs_to_that_turn():
    hook = {"type": "user", "uuid": _id(), "timestamp": ts(3), "isMeta": True,
            "message": {"role": "user", "content": "Stop hook feedback:\n[hook]: add a line"}}
    es = entries([human("go", 1), assistant("first reply", 2), hook, assistant("second reply", 4)])
    assert kinds(es) == ["me", "reply", "reply"]


def test_what_is_no_turn_start_is_skipped_and_what_is_not_recognized_is_kept_back_not_lost():
    side = peer("hi", 1, isSidechain=True)
    stub = {"type": "user", "uuid": _id(), "timestamp": ts(1), "isCompactSummary": True, "message": {"role": "user", "content": "This session is being continued"}}
    sdk = {"type": "user", "uuid": _id(), "timestamp": ts(2), "promptSource": "sdk", "message": {"role": "user", "content": "Summarize the page"}}
    odd = peer("Something new", 3, origin={"kind": "brand-new-kind"}, isMeta=False)
    es = entries([side, stub, sdk, assistant("ok", 2), odd, assistant("ok", 3)])
    assert kinds(es) == ["kept", "kept"]
    assert es[0]["src"]["kind"] == "system" and es[1]["src"]["kind"] == "other"   # an sdk prompt is the system's; an unknown origin kind is "another session"


def test_a_typed_message_in_a_queued_attachment_is_the_owners_and_a_peer_one_is_not():
    es = entries([queued("typed while busy", 1), assistant("ok", 2), queued("Another Claude session sent a message:\nfrom: chat-other\n\nx", 3, origin="peer"), assistant("ok", 4)])
    assert kinds(es) == ["me", "reply", "kept"]


# ---------- lines sala types into the pane: recorded as the owner's keys, told apart by the mark ----------

MARK = "<!-- sala -->"
MANDATE = MARK + " Read /tmp/chat-test/brief.md in full - that is your mandate. Then wait for the first job."


def test_a_line_sala_typed_starts_a_hidden_turn_and_the_kept_line_says_from_sala_without_the_mark():
    es = entries([human(MANDATE, 1), assistant("Read it. Waiting for the first job.", 2)])
    assert kinds(es) == ["kept"]
    k = es[0]
    assert k["src"] == {"kind": "sala", "name": ""}
    assert k["what"].startswith("Read /tmp/chat-test/brief.md in full") and "<!--" not in k["what"] and "sala -->" not in k["what"]
    assert k["did"] == "Read it. Waiting for the first job." and k["open"] is False


def test_the_reply_of_a_sala_line_shows_as_own_without_the_mark_only_when_it_opens_with_the_owners_mark():
    es = entries([human(MANDATE, 1), assistant("[for Rowan] The brief needs a decision from you.", 2)])
    assert kinds(es) == ["own"] and es[0]["text"] == "The brief needs a decision from you."
    assert kinds(entries([human(MANDATE, 1), assistant("Nothing for Rowan. [for Rowan] hi", 2)])) == ["kept"]
    assert kinds(entries([human(MANDATE, 1), assistant("[for Someone] hi", 2)])) == ["kept"]


def test_the_mark_after_leading_whitespace_still_counts():
    es = entries([human("  \n" + MARK + " wake up, a job is waiting", 1), assistant("ok", 2)])
    assert kinds(es) == ["kept"] and es[0]["src"]["kind"] == "sala" and es[0]["what"] == "wake up, a job is waiting"


def test_a_mark_in_the_middle_of_a_message_is_no_mark_and_the_message_stays_the_owners():
    for text in ("Why does the page show " + MARK + " in a message?", "Note: " + MARK + " Read the file", "a\n" + MARK + " b"):
        es = entries([human(text, 1), assistant("Looking.", 2)])
        assert kinds(es) == ["me", "reply"] and es[0]["text"] == text, text


def test_a_marked_line_in_a_queued_attachment_with_origin_human_is_delivered_too():
    es = entries([queued(MARK + " wake line: check the inbox", 1), assistant("Checked.", 2),
                  queued("typed by the owner", 3), assistant("Fine.", 4)])
    assert kinds(es) == ["kept", "me", "reply"]
    assert es[0]["src"]["kind"] == "sala" and es[0]["what"] == "wake line: check the inbox"


def test_a_marked_line_while_a_turn_is_open_joins_it_and_adds_no_line():
    es = entries([human("start", 1), assistant("working", 1, stop="tool_use", tool=True), tool_result(1),
                  human(MARK + " wake line", 2), assistant("done", 3)])
    assert kinds(es) == ["me", "reply"]


def test_the_owner_speaking_into_a_turn_a_sala_line_started_takes_it_over():
    es = entries([human(MANDATE, 1), assistant("Reading.", 1, stop="tool_use", tool=True), tool_result(1),
                  human("wait, change of plan", 2), assistant("Switching.", 3)])
    assert kinds(es) == ["me", "reply"] and es[0]["text"] == "wait, change of plan"


def test_a_marked_line_is_not_counted_as_the_owners_and_kept_today_counts_it():
    turns = CT.build_turns([human(MANDATE, 1), assistant("ok", 2)])
    assert CT.kept_today(turns, OWNER, 0) == 1


def test_a_marker_with_nothing_after_it_is_still_a_sala_line_and_the_phrase_has_no_mark():
    es = entries([human(MARK, 1), assistant("ok", 2)])
    assert kinds(es) == ["kept"] and es[0]["src"]["kind"] == "sala" and es[0]["what"] == ""


# ---------- the owner's mark is never displayed, in his own turns either ----------

def test_a_reply_in_a_turn_the_owner_started_loses_a_leading_owner_mark():
    es = entries([human("status?", 1), assistant("[for Rowan] hello", 2)])
    assert kinds(es) == ["me", "reply"] and es[1]["text"] == "hello"
    for reply, body in (("[FOR rowan]: Done.", "Done."), ("  [for owner]\nThe deck is in.", "The deck is in."), ("[for the owner] ok", "ok")):
        es = entries([human("status?", 1), assistant(reply, 2)])
        assert es[1]["k"] == "reply" and es[1]["text"] == body, reply


def test_a_reply_that_is_only_the_mark_keeps_its_text_and_a_mark_in_the_middle_stays():
    es = entries([human("status?", 1), assistant("[for Rowan]", 2)])
    assert kinds(es) == ["me", "reply"] and es[1]["text"] == "[for Rowan]"
    es = entries([human("status?", 1), assistant("Noted. [for Rowan] hi", 2)])
    assert es[1]["text"] == "Noted. [for Rowan] hi"
    es = entries([human("status?", 1), assistant("[for Someone] hi", 2)])
    assert es[1]["text"] == "[for Someone] hi"


def test_every_reply_of_a_turn_a_hook_sent_back_loses_its_mark_and_a_sala_turn_is_unchanged():
    hook = {"type": "user", "uuid": _id(), "timestamp": ts(3), "isMeta": True, "message": {"role": "user", "content": "Stop hook feedback:\n[hook]: add"}}
    es = entries([human("go", 1), assistant("[for Rowan] first", 2), hook, assistant("[for Rowan] second", 4)])
    assert [e["text"] for e in es] == ["go", "first", "second"]
    es = entries([human(MANDATE, 1), assistant("[for Rowan] The brief needs you.", 2)])
    assert kinds(es) == ["own"] and es[0]["text"] == "The brief needs you."
    es = entries([human(MANDATE, 1), assistant("[for Rowan]", 2)])
    assert kinds(es) == ["kept"]


def test_the_owners_mark_never_reaches_a_kept_lines_did():
    peer_line = "Another Claude session sent a message:\nfrom: chat-other\n\nhi"
    for reply in ("[for Rowan]", "[for rowan]:  \n", "  [FOR OWNER]"):
        es = entries([peer(peer_line, 1), assistant(reply, 2)])
        assert kinds(es) == ["kept"] and es[0]["did"] == "" and es[0]["open"] is False, reply
    es = entries([peer(peer_line, 1), assistant("[for Someone] hi", 2)])
    assert es[0]["did"] == "[for Someone] hi"       # another name's mark is no owner mark: unchanged
    es = entries([peer(peer_line, 1), assistant("Handled. [for Rowan] hi", 2)])
    assert es[0]["did"] == "Handled. [for Rowan] hi"  # only a leading mark is taken off


# ---------- the kept line's words ----------

def test_the_replys_last_line_skips_the_footer_notes():
    reply = "Handled.\nThe slide is redrawn and checked.\n\nWrite-up: none, nothing new.\nBoard: [item 9](https://tracker.example.test/t/9)\n- item one\n"
    es = entries([peer("Another Claude session sent a message:\nfrom: chat-other\n\nhi", 1), assistant(reply, 2)])
    assert es[0]["did"] == "The slide is redrawn and checked."


def test_a_long_phrase_is_clipped_and_links_become_their_text():
    long = "word " * 80
    es = entries([peer("Another Claude session sent a message:\nfrom: chat-other\n\n" + long, 1),
                  assistant("See [the page](https://example.com/page) " + long, 2)])
    assert len(es[0]["what"]) <= CT.PHRASE_MAX and es[0]["what"].endswith("\u2026")
    assert len(es[0]["did"]) <= CT.DID_MAX and "https://" not in es[0]["did"]


# ---------- today's count and the window ----------

def test_kept_today_counts_the_hidden_turns_since_midnight_in_the_zone():
    zone = ZoneInfo("Asia/Dubai")   # UTC+4: midnight is 20:00 UTC the evening before
    lines = [peer("Another Claude session sent a message:\nfrom: chat-other\n\nold", 0, timestamp="2026-10-13T19:59:00.000Z"), assistant("ok", 1, ),
             peer("Another Claude session sent a message:\nfrom: chat-other\n\nnew one", 0, timestamp="2026-10-13T20:01:00.000Z"), assistant("ok", 2),
             peer("Another Claude session sent a message:\nfrom: chat-other\n\nnew two", 0, timestamp="2026-10-14T05:00:00.000Z"), assistant("[for Rowan] shown", 3),
             peer("Another Claude session sent a message:\nfrom: stackshot\n\nnew three", 0, timestamp="2026-10-14T06:00:00.000Z"), assistant("ok", 4)]
    turns = CT.build_turns(lines)
    now = int(datetime(2026, 10, 14, 12, 0, tzinfo=timezone.utc).timestamp() * 1000)
    midnight = CT.day_start_ms(now, zone)
    assert midnight == int(datetime(2026, 10, 13, 20, 0, tzinfo=timezone.utc).timestamp() * 1000)
    assert CT.kept_today(turns, OWNER, midnight) == 2   # "new one" and "new three"; the marked one is shown, the old one is yesterday


# ---------- the scheduled-turn mark: a timed turn shows every reply, any other turn the owner did not start shows none ----------
SCHED_SHAPES = {
    "a stackshot message": "Another Claude session sent a message:\n[stackshot message] from chat-timer · Sat 10:00 · to chat-test\n\n[scheduled-turn] Summarize the night.",
    "a message with a from line": "Another Claude session sent a message:\nfrom: chat-timer\n\n[scheduled-turn] Summarize the night.",
    "a cross-session tag": 'Another Claude session sent a message:\n<cross-session-message from-name="chat-timer">[scheduled-turn] Summarize the night.',
    "a sala notice": "Another Claude session sent a message:\n[sala notice 7 from chat-timer] [scheduled-turn] Summarize the night.",
    "a bare mark": "[scheduled-turn] Summarize the night.",
}


@pytest.mark.parametrize("shape", list(SCHED_SHAPES))
def test_the_mark_at_the_start_of_a_delivered_message_past_its_header_is_recognized(shape):
    assert CT.is_scheduled(SCHED_SHAPES[shape]) is True
    e = CT.classify_user(peer(SCHED_SHAPES[shape], 1))
    assert e["by"] == "other" and e["scheduled"] is True


@pytest.mark.parametrize("text", [
    "Another Claude session sent a message:\nfrom: chat-timer\n\nPlease note [scheduled-turn] is a mark.",
    "Another Claude session sent a message:\n[stackshot message] from chat-timer · Sat 10:00\n\nFirst line.\n[scheduled-turn] second line",
    "Another Claude session sent a message:\n[stackshot message] from chat-timer · Sat 10:00 · [scheduled-turn]\n\nhello",
    "Another Claude session sent a message:\nfrom: chat-timer\n\nscheduled-turn without the brackets",
    "Another Claude session sent a message:\nfrom: chat-timer\n\n",
    ""])
def test_the_mark_anywhere_but_the_start_is_no_mark(text):
    assert CT.is_scheduled(text) is False


def test_a_line_sala_typed_carries_the_mark_after_its_own_and_one_without_it_does_not():
    e = CT.classify_user(human("<!-- sala --> [scheduled-turn] morning round", 1))
    assert e["by"] == "other" and e["src"]["kind"] == "sala" and e["scheduled"] is True
    assert CT.classify_user(human("<!-- sala --> morning round [scheduled-turn]", 1))["scheduled"] is False


def test_a_line_the_owner_typed_with_the_mark_stays_the_owners():
    e = CT.classify_user(human("[scheduled-turn] my own test", 1))
    assert e["by"] == "human" and "scheduled" not in e


def test_a_scheduled_turn_is_no_kept_line():
    lines = [peer(SCHED_SHAPES["a stackshot message"], 1), assistant("Done.", 2),
             peer("Another Claude session sent a message:\nfrom: chat-other\n\nFYI", 3), assistant("ok", 4)]
    turns = CT.build_turns(lines)
    assert [t.scheduled for t in turns] == [True, False]
    assert CT.kept_today(turns, OWNER, 0) == 1


def test_read_turns_reads_a_transcript_from_the_end_and_says_when_it_reached_today(tmp_path):
    p = tmp_path / "t.jsonl"
    p.write_text("\n".join(json.dumps(d) for d in [human("hello", 1), assistant("hi", 2)]) + "\n")
    now = int(datetime(2026, 10, 14, 12, 0, tzinfo=timezone.utc).timestamp() * 1000)
    turns, reached = CT.read_turns(p, now, ZoneInfo("Asia/Dubai"))
    assert reached is True and len(turns) == 1
    assert CT.read_turns(tmp_path / "missing.jsonl", now, ZoneInfo("UTC")) == ([], True)


def test_a_half_written_last_line_and_foreign_lines_are_skipped(tmp_path):
    p = tmp_path / "t.jsonl"
    p.write_text(json.dumps(human("hello", 1)) + "\n" + json.dumps({"type": "summary", "x": 1}) + "\nnot json\n" + json.dumps(assistant("hi", 2)) + '\n{"type": "assistant", "mess')
    turns, _ = CT.read_turns(p, int(datetime(2026, 10, 14, 12, tzinfo=timezone.utc).timestamp() * 1000), ZoneInfo("UTC"))
    assert [e["k"] for e in view(turns)] == ["me", "reply"]




# THE KEPT MARKER (`<!-- kept: q:<id>,q:<id> -->`): same trailing rule as the addressed marker; invented ids and words.
KEPT = "<!-- kept: q:r:demo:3,q:r:demo:5 -->"
ADDR = "<!-- addressed: i:a1,i:b2 -->"


def test_kept_marker_alone_gives_ids_and_no_text():
    assert CT.kept_ids(KEPT) == ["r:demo:3", "r:demo:5"]
    assert CT.strip_kept(KEPT) == ""
    r = CT.reply_of(assistant(KEPT), True)
    assert (r["text"], r["kept"]) == ("", ["r:demo:3", "r:demo:5"])


def test_kept_marker_after_text_is_taken_off_with_trailing_space():
    text = "Done, shipped.\n\n" + KEPT + "  \n"
    assert CT.strip_kept(text) == "Done, shipped."
    assert CT.kept_ids(text) == ["r:demo:3", "r:demo:5"]
    r = CT.reply_of(assistant(text), True)
    assert (r["text"], r["kept"]) == ("Done, shipped.", ["r:demo:3", "r:demo:5"])


@pytest.mark.parametrize("text, ids", [("<!-- kept: q:none -->", []), ("<!-- kept:q:none-->", []), ("<!-- kept: q:none,q:r:demo:3 -->", ["r:demo:3"])])
def test_the_word_none_names_no_record_and_its_marker_is_taken_off(text, ids):
    for body in ("An aside.\n" + text, "An aside.\n" + text + "\n" + ADDR, "An aside.\n" + ADDR + "\n" + text):
        r = CT.reply_of(assistant(body), True)
        assert (r["text"], r["kept"]) == ("An aside.", ids), body
        assert CT.kept_ids(body) == ids and CT.strip_markers(body) == "An aside."


def test_kept_ids_are_in_order_and_each_once():
    assert CT.kept_ids("x <!--kept:q:b,q:a ,q:b-->") == ["b", "a"]


@pytest.mark.parametrize("order", ["ak", "ka"])
def test_both_markers_end_a_reply_in_either_order(order):
    marks = [ADDR, KEPT] if order == "ak" else [KEPT, ADDR]
    text = "All done.\n" + "\n".join(marks)
    assert CT.strip_markers(text) == "All done."
    assert CT.kept_ids(text) == ["r:demo:3", "r:demo:5"]
    assert CT.addressed_tail(text).group(1) == "i:a1,i:b2"
    assert CT.strip_kept(text) == "All done.\n" + ADDR
    assert CT.strip_addressed(text) == "All done.\n" + KEPT
    r = CT.reply_of(assistant(text), True)
    assert (r["text"], r["kept"]) == ("All done.", ["r:demo:3", "r:demo:5"])
    assert CT.reply_of(assistant("\n".join(marks)), True)["text"] == ""


# what a hidden mark holds never affects what is drawn: a mark whose ids do not read is taken off all the same, and names no record
GARBLED = ["<!-- kept: -->", "<!-- kept: r:1 -->", "<!-- kept: q:a, -->", "<!-- kept: q:_x -->", "<!-- kept: q:r:[a](not-a-url):1 -->",
           "<!-- kept: q:r:[a](https://x/y) -->", "<!-- kept: q:r:[a b](https://x/y):1, and more words -->", "<!-- addressed: u1 -->", "<!-- addressed: [i:a](https://x/y) -->"]


@pytest.mark.parametrize("bad", GARBLED)
def test_a_garbled_marker_is_taken_off_and_names_nothing(bad):
    text = "Hello.\n" + bad
    assert CT.kept_ids(text) == [] and CT.addressed_ids(text) == []
    assert CT.strip_markers(text) == "Hello."
    r = CT.reply_of(assistant(text), True)
    assert (r["text"], r["kept"]) == ("Hello.", [])


def test_an_opening_mentioned_in_prose_does_not_take_the_lines_after_it():
    text = "Intro.\n\nType <!-- kept: then ids.\n\nImportant: restart tonight.\n\nFlow: a -->"
    assert CT.strip_markers(text) == text and CT.kept_ids(text) == []
    assert CT.reply_of(assistant(text), True)["text"] == text


@pytest.mark.parametrize("bad", ["<!-- kept: q:a --> tail", "<!-- kept: q:a", "<!-- kept: q:a --> <!-- note -->", "```\n<!-- kept: q:a -->\n```", "`<!-- kept: q:a -->`"])
def test_a_marker_that_is_not_the_end_of_the_reply_is_left_as_text(bad):
    text = "Hello.\n" + bad
    assert CT.kept_ids(text) == []
    assert CT.strip_kept(text) == text
    assert CT.strip_markers(text) == text
    r = CT.reply_of(assistant(text), True)
    assert (r["text"], r["kept"]) == (text, [])


def test_kept_marker_in_the_middle_is_untouched():
    text = "Before " + KEPT + " after."
    assert CT.kept_ids(text) == []
    assert CT.strip_markers(text) == text
    assert CT.reply_of(assistant(text), True)["kept"] == []


def test_a_reply_with_no_marker_has_empty_kept():
    assert CT.reply_of(assistant("Plain."), True)["kept"] == []


LINKED_NAME = "[front-desk](https://example.test/s/5b0c1d2e-0000-4000-8000-000000000001)"
LINKED = f"<!-- kept: q:r:{LINKED_NAME}:4055,q:r:a:1 -->"
NOTES = "Write-up: none, nothing new\nBoard: no change, not touched"


def test_a_kept_marker_whose_session_name_became_a_link_still_names_its_record():
    text = f"The answer.\n{LINKED}"
    assert CT.kept_ids(text) == ["r:front-desk:4055", "r:a:1"]
    assert CT.strip_markers(text) == "The answer."


@pytest.mark.skipif(not NODE, reason="node is not installed")
@pytest.mark.parametrize("mark", [LINKED, "<!-- kept: q:r:[a b](nowhere):x -->", "<!-- addressed: ??? -->", LINKED + "\n<!-- addressed: ??? -->"])
def test_a_reply_ending_in_a_mark_hides_its_write_up_line_stored_or_live(mark):
    reply = f"The answer.\n\n{NOTES}\n{mark}"
    stored = CV._built({"id": "r:demo:1", "ts": 1, "body": reply}, "assistant", CT._mark_re("Rowan"))
    shown = [CT.reply_of(assistant(reply), True)["text"], stored["blocks"][0]["text"]]
    out = subprocess.run([NODE, "-e", SHARED + f"\nconsole.log(JSON.stringify({json.dumps(shown)}.map(splitFooter)));"],
                         capture_output=True, text=True, check=True, timeout=30).stdout
    for text, cut in zip(shown, json.loads(out)):
        assert "<!--" not in text
        assert cut["footer"] is not None and cut["body"] == "The answer."


@pytest.mark.parametrize("mark", [LINKED, "<!-- kept: q:none -->", "<!-- addressed: ??? -->"])
def test_a_marker_after_the_footer_does_not_give_an_empty_reply_a_body(mark):
    assert CK.is_void(f"[answer]\n\n{NOTES}\n{mark}", "other") is True
