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
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from sala_web import chatturns as CT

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


# ---------- the strip's derived row: the owner's last message with no reply (chatpending.py) ----------

from sala_web import chatpending as PD


def test_the_owners_last_message_with_no_reply_is_asked_and_a_reply_of_text_answers_it():
    asked = PD.asked(CT.build_turns([human("Old question", 1), assistant("Old answer", 2), human("Is the deck done?", 3)]))
    assert asked is not None and asked["text"] == "Is the deck done?" and asked["ts"] == CT._ms(ts(3))
    assert PD.asked(CT.build_turns([human("Is the deck done?", 3), assistant("Working", 4, stop="tool_use", tool=True), tool_result(4)])) is not None
    assert PD.asked(CT.build_turns([human("Is the deck done?", 3), assistant("Yes.", 4)])) is None
    assert PD.asked([]) is None


def test_a_second_message_in_the_open_turn_is_not_a_reply_and_the_first_one_names_the_row():
    turns = CT.build_turns([human("First", 1), human("Second", 2)])
    got = PD.asked(turns)
    assert got is not None and got["text"] == "First" and got["uuid"] == turns[0].user["uuid"]


def test_a_task_notice_is_not_the_owners_message_and_does_not_hide_it():
    note = {"type": "user", "uuid": _id(), "timestamp": ts(5), "origin": {"kind": "task-notification"},
            "message": {"role": "user", "content": "<task-notification>done</task-notification>"}}
    assert PD.asked(CT.build_turns([note])) is None
    assert PD.asked(CT.build_turns([human("Ask", 1), assistant("Reply", 2), note])) is None   # the notice starts a turn of its own: no one's message
    got = PD.asked(CT.build_turns([human("Ask", 1), note]))
    assert got is not None and got["text"] == "Ask"   # the notice joined the open turn


def test_a_turn_the_owner_joined_late_is_named_by_their_own_message_not_the_first_line():
    turns = CT.build_turns([peer("Another Claude session sent a message:\nfrom: chat-other\n\nnews", 1), human("Hold on", 2)])
    got = PD.asked(turns)
    assert turns[0].taken and got is not None and got["text"] == "Hold on"
    assert got["uuid"] == turns[0].user["uuid"] and got["uuid"] != turns[0].uuid


def test_an_interrupted_or_bang_turn_with_no_reply_is_still_asked_so_the_guard_is_the_rows():
    turns = CT.build_turns([human("Earlier", 1), assistant("ok", 2), bang("ls", 3), bang_result("a", 3)])
    got = PD.asked(turns)
    assert got is not None and got["text"].startswith("! ")      # no reply, ever: only PD.row's guard (busy, age, a real line) drops it


def test_the_text_is_one_line_cut_at_the_motion_limit():
    got = PD.asked(CT.build_turns([human("a\n  b " + "x" * 300, 1)]))
    assert "\n" not in got["text"] and len(got["text"]) == PD.MO.MAX_CHARS and got["text"].endswith(chr(0x2026))


def test_row_guard_busy_age_and_a_real_line():
    ask = {"uuid": "u-1", "ts": 1_800_000_000_000, "text": "Ask"}
    now = ask["ts"] + 60_000
    want = {"text": "Ask", "at": 1_800_000_000, "derived": "asked", "id": "u-1"}
    assert PD.row(ask, True, [], now) == want
    assert PD.row(ask, False, [], now) is None
    assert PD.row(None, True, [], now) is None
    assert PD.row(ask, True, [], ask["ts"] + PD.ASKED_MAX_MS) == want
    assert PD.row(ask, True, [], ask["ts"] + PD.ASKED_MAX_MS + 1) is None
    assert PD.row(ask, True, [{"text": "Before", "at": 1_799_999_999}], now) == want
    assert PD.row(ask, True, [{"text": "After", "at": 1_800_000_005, "done": 1_800_000_009}], now) is None


# ---------- case B: a reply ready for the owner with no "Reply ready" row (chatpending.unmarked, ready_row) ----------

def task_note(minute=0):
    return {"type": "user", "uuid": _id(), "timestamp": ts(minute), "origin": {"kind": "task-notification"},
            "message": {"role": "user", "content": "<task-notification>build finished</task-notification>"}}


PEER = "Another Claude session sent a message:\nfrom: chat-other\n\nnews"


def test_the_newest_turn_a_task_or_a_session_started_with_a_reply_of_text_is_a_reply_ready():
    reply = assistant("The build passed.\nTwo warnings remain.", 4)
    for start in (task_note(3), peer(PEER, 3)):
        got = PD.unmarked(CT.build_turns([human("Build it", 1), assistant("On it.", 2), start, reply]), OWNER)
        assert got is not None and got["uuid"] == reply["uuid"] and got["ts"] == CT._ms(ts(4))
        assert got["text"] == "The build passed. Two warnings remain." and got["uuids"] == {reply["uuid"]}


def test_nothing_is_ready_when_the_owner_wrote_after_it_or_the_turn_is_still_running_or_has_no_reply():
    note = task_note(3)
    assert PD.unmarked(CT.build_turns([human("Build it", 1), assistant("On it.", 2), note, assistant("Done.", 4), human("Thanks", 5)]), OWNER) is None   # answered
    assert PD.unmarked(CT.build_turns([human("Build it", 1), assistant("On it.", 2), note, assistant("Done.", 4), bang("ls", 5), bang_result("a", 5)]), OWNER) is None
    assert PD.unmarked(CT.build_turns([human("Build it", 1), assistant("On it.", 2), note]), OWNER) is None                      # no reply yet
    assert PD.unmarked(CT.build_turns([human("Build it", 1), assistant("On it.", 2), note, assistant("Looking", 3, stop="tool_use", tool=True)]), OWNER) is None
    hook = {"type": "user", "uuid": _id(), "timestamp": ts(5), "isMeta": True, "message": {"role": "user", "content": "Stop hook feedback:\n[hook]: add"}}
    assert PD.unmarked(CT.build_turns([note, assistant("Done.", 4), hook]), OWNER) is None                                       # sent back: running again
    assert PD.unmarked(CT.build_turns([note, assistant("Done.", 4), hook, assistant("Done, with the line.", 6)]), OWNER)["text"] == "Done, with the line."
    assert PD.unmarked([], OWNER) is None


def test_the_owners_own_turn_and_a_turn_the_owner_joined_make_no_reply_ready():
    assert PD.unmarked(CT.build_turns([human("Build it", 1), assistant("Done.", 2)]), OWNER) is None
    assert PD.unmarked(CT.build_turns([peer(PEER, 1), human("Hold on", 2), assistant("Yes?", 3)]), OWNER) is None


def test_a_line_sala_typed_a_hook_or_the_board_makes_no_reply_ready():
    sala = peer("Another Claude session sent a message:\nfrom: sala\n\nmark the line done", 1)
    board = peer("Another Claude session sent a message:\nfrom: stackshot\n\nan item moved", 1)
    hook = {"type": "user", "uuid": _id(), "timestamp": ts(1), "isMeta": True, "message": {"role": "user", "content": "Stop hook feedback:\n[hook]: add"}}
    for start in (sala, board, hook):
        assert PD.unmarked(CT.build_turns([start, assistant("Done.", 2)]), OWNER) is None


def test_a_reply_that_carries_the_owners_mark_is_in_the_chat_already_and_one_that_is_only_the_mark_says_nothing():
    note = task_note(3)
    assert PD.unmarked(CT.build_turns([note, assistant("[for Rowan] The build passed.", 4)]), OWNER) is None
    assert PD.unmarked(CT.build_turns([note, assistant("[for Rowan]", 4)]), OWNER) is None
    assert PD.unmarked(CT.build_turns([note, assistant("[for Someone] hi", 4)]), OWNER)["text"] == "[for Someone] hi"


def test_the_last_reply_of_a_turn_that_has_several_names_the_row_and_every_one_is_kept_for_the_marks():
    first, second = assistant("First.", 4), assistant("Second.", 5)
    got = PD.unmarked(CT.build_turns([task_note(3), first, second]), OWNER)
    assert got["uuid"] == second["uuid"] and got["uuids"] == {first["uuid"], second["uuid"]}


def test_ready_row_guard_busy_age_and_a_line_that_points_at_the_turn():
    rep = {"uuid": "r-2", "ts": 1_800_000_000_500, "text": "Done.", "uuids": frozenset({"r-1", "r-2"})}
    now = rep["ts"] + 60_000
    want = {"text": "Done.", "at": 1_800_000_000, "ready": 1_800_000_000, "derived": "ready", "id": "r-2"}
    assert PD.ready_row(rep, False, set(), now) == want
    assert PD.ready_row(rep, True, set(), now) is None and PD.ready_row(None, False, set(), now) is None
    assert PD.ready_row(rep, False, {"r-9"}, now) == want
    assert PD.ready_row(rep, False, {"r-1"}, now) is None and PD.ready_row(rep, False, {"r-2", "r-9"}, now) is None
    assert PD.ready_row(rep, False, set(), rep["ts"] + PD.READY_MAX_MS) == want
    assert PD.ready_row(rep, False, set(), rep["ts"] + PD.READY_MAX_MS + 1) is None
