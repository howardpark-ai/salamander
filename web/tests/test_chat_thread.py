"""The chat session's own thread (chatthread.py, GET /api/chat/thread), without a browser: what the owner wrote and what was answered to them, and nothing else.

Who wrote a line is chatturns.classify_user's decision (test_chatturns.py holds that rule) and the turns are chatkeep.Keeper's; this file holds what the
thread does with them:
  - shown: every message the owner wrote (typed, typed while busy and queued, an accepted suggestion, no promptSource, a queued_command attachment, a slash
    command or a `!` shell command typed in the pane; text and image blocks), the final replies of the turns they started (whatever stop reason, cut off
    included), the words they wrote on the way to a tool call (the first line of a turn and its progress lines, as a text block or as a thinking block
    labelled narration; they stay above the final reply, with the owner's mark off), and a reply of any other turn only when it opens with the owner's
    mark, without it;
  - not shown: tool calls and results, thinking (the kind that is not narration), delivered messages (another session, a task notice, a hook, a line sala
    typed), command output (without replies=1), sidechain, synthetic and compaction lines, the words a turn something else started wrote on the way to a
    tool call, a line still without a stop reason;
  - the owner speaking into a delivered turn takes it over; a turn is open until a reply closes it, an interrupt of the owner's turn ends it, their slash
    command turns out to have run locally (which leaves the turn as the command found it), or a `!` command that found no turn open gives its output, so a
    later delivered message's reply needs the mark; the session's answer to a `!` command is the owner's;
  - a page, an older page, a newer page, a page around a line and a tail read followed by appends cut at every line give the same thread; pages hold whole
    turns, every cursor is a line's start, and a long transcript is not read whole for one page;
  - with replies=1, also: in the owner's turns alone, the files of a SendUserFile call (an image's own block; any other file's name, never its path), the
    questions of an AskUserQuestion call and the answers they got (marked), an API error's line and the interrupt line (marked); and the output of the owner's
    `!` or slash command (marked). No turn starts, ends or reopens at one, and the answer without it holds none;
  - the route: nothing with no chat session set, the configured session alone (live or sleeping), 400 for a bad query.

What a wrong answer costs: another session's words or a tool's output in the thread, a message of the owner's or its answer missing, a page that repeats or
drops a line. Names and texts are invented; every temporary folder is removed as the test ends."""

from __future__ import annotations

import base64
import json
import os
import shutil
import urllib.error
import urllib.request

import pytest
from starlette.testclient import TestClient

from conftest import NAME, transcript_file
from sala_web import chatthread as T
from sala_web import sessions as S
from sala_web import transcript as TR
from sala_web.app import create_app
from test_chatturns import OWNER, assistant, bang, bang_result, human, peer, queued, tool_result, ts
from helpers_sleeping_sessions import NAME as SLEEPER, SLEEP_UUID, settings_for, wake  # noqa: F401  (wake is a fixture)

SID = "11111111-2222-3333-4444-555555555555"
PEER = "Another Claude session sent a message:\nfrom: demo-other\n\n"
ART = "https://claude.ai/artifact/demo-plan"


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


# ── lines ────────────────────────────────────────────────────────────────────
def slash(name: str, args: str, minute: int = 0) -> dict:
    """A slash command typed in the pane: no origin."""
    text = f"<command-name>{name}</command-name>\n<command-message>{name[1:]}</command-message>\n<command-args>{args}</command-args>"
    return {"type": "user", "uuid": f"cmd-{minute}", "timestamp": ts(minute), "message": {"role": "user", "content": text}}


def command_output(text: str, minute: int = 0) -> dict:
    return {"type": "user", "uuid": f"out-{minute}", "timestamp": ts(minute),
            "message": {"role": "user", "content": f"<local-command-stdout>{text}</local-command-stdout>"}}


def meta(text: str, minute: int = 0) -> dict:
    """A hook's feedback or a skill's text: meta, no origin."""
    return {"type": "user", "uuid": f"meta-{minute}-{len(text)}", "timestamp": ts(minute), "isMeta": True, "message": {"role": "user", "content": text}}


def refusal(minute: int = 0, text: str = "add a line for the record") -> list[dict]:
    """What Claude Code records when a Stop hook refuses a reply, in file order: the meta user line "Stop hook feedback:" (the refusal event itself), the
    hook_blocking_error attachment and the stop_hook_summary system line (both say it again and add nothing to the thread)."""
    return [
        {"type": "user", "uuid": f"refusal-{minute}", "timestamp": ts(minute), "isMeta": True, "isSidechain": False, "sessionId": SID,
         "message": {"role": "user", "content": f"Stop hook feedback:\n{text}"}},
        {"type": "attachment", "uuid": f"blocked-{minute}", "timestamp": ts(minute), "isSidechain": False, "sessionId": SID,
         "attachment": {"type": "hook_blocking_error", "hookName": "Stop", "hookEvent": "Stop", "blockingError": text}},
        {"type": "system", "subtype": "stop_hook_summary", "uuid": f"summary-{minute}", "timestamp": ts(minute), "isSidechain": False,
         "hookCount": 1, "hasOutput": True, "preventedContinuation": False, "stopReason": ""},
    ]


def task(minute: int = 0) -> dict:
    return {"type": "user", "uuid": f"task-{minute}", "timestamp": ts(minute), "origin": {"kind": "task-notification"},
            "message": {"role": "user", "content": "<task-notification><summary>a job finished</summary></task-notification>"}}


def system_output(text: str, minute: int = 0) -> dict:
    """A command's local output recorded as a system line."""
    return {"type": "system", "subtype": "local_command", "uuid": f"sys-{minute}", "timestamp": ts(minute), "isMeta": False, "level": "info",
            "content": f"<local-command-stdout>{text}</local-command-stdout>"}


def system_command(name: str, minute: int = 0) -> dict:
    """A command recorded as a system line, the form that is no turn line."""
    return system_output("", minute) | {"uuid": f"syscmd-{minute}", "content": f"<command-name>{name}</command-name>"}


def error_output(text: str, minute: int = 0) -> dict:
    return {"type": "user", "uuid": f"err-{minute}", "timestamp": ts(minute),
            "message": {"role": "user", "content": f"<local-command-stderr>{text}</local-command-stderr>"}}


def caveat(minute: int = 0) -> dict:
    """The notice Claude Code writes ahead of a command it runs locally."""
    return meta("<local-command-caveat>Caveat: a command run here follows.</local-command-caveat>", minute)


def local(name: str, minute: int = 0, output=command_output) -> list[dict]:
    """A command typed in the pane that ran locally, as the transcript holds it."""
    return [caveat(minute), slash(name, "", minute), output("done", minute)]


def banged(command: str, minute: int = 0, out: str = "ran") -> list[dict]:
    """A `!` command typed in the pane and its output, as the transcript holds them."""
    return [bang(command, minute), bang_result(out, minute)]


def skill(name: str, minute: int = 0) -> dict:
    """A command the session answers: recorded with the owner's origin."""
    return human(f"<command-message>{name[1:]}</command-message>\n<command-name>{name}</command-name>", minute)


def interrupt(minute: int = 0, tool: bool = False) -> dict:
    words = "[Request interrupted by user for tool use]" if tool else "[Request interrupted by user]"
    return {"type": "user", "uuid": f"int-{minute}", "timestamp": ts(minute), "promptId": "demo-prompt",
            "message": {"role": "user", "content": [{"type": "text", "text": words}]}}


def follow_up(text: str, minute: int = 0) -> dict:
    """A plugin's follow-up to the turn before it."""
    return meta(text, minute) | {"origin": {"kind": "plugin"}}


def work(minute: int = 0) -> list[dict]:
    """A tool call written with no words before it."""
    return [assistant("", minute, stop="tool_use", tool=True), tool_result(minute)]


def queued_peer(text: str, minute: int = 0) -> dict:
    d = queued(PEER + text, minute, origin="peer")
    d["attachment"]["isMeta"] = True
    return d


def hook_success(minute: int = 0) -> dict:
    return {"type": "attachment", "uuid": f"hook-{minute}", "timestamp": ts(minute),
            "attachment": {"type": "hook_success", "hookName": "Stop", "content": "hook output nobody wrote", "stdout": "ok"}}


def thinking(text: str, minute: int = 0, signature: str = "") -> dict:
    d = assistant("x", minute)
    d["message"]["content"] = [{"type": "thinking", "thinking": text, "signature": signature}]
    return d


def narration_signature() -> str:
    """A thinking block's signature that labels it narration (transcript.signature_kind): protobuf field 2 > field 1 > field 8, a string."""
    word = b"narration"
    inner = bytes([0x42, len(word)]) + word
    middle = bytes([0x0A, len(inner)]) + inner
    return base64.b64encode(bytes([0x12, len(middle)]) + middle).decode()


def sourced(text: str, source: str | None, minute: int = 0) -> dict:
    d = human(text, minute)
    if source is None:
        del d["promptSource"]
    else:
        d["promptSource"] = source
    return d


def scenario() -> list[dict]:
    return [
        human("What is due on Friday?", 1),
        assistant("Let me look.", 1, stop="tool_use", tool=True), tool_result(1),
        thinking("weighing the dates", 1),
        assistant("The deck is due at noon.", 2),
        peer(PEER + "The slides are drawn.", 3),
        assistant("Checking.", 3, stop="tool_use", tool=True), tool_result(3),
        assistant("Noted, nothing to report.", 4),
        peer(PEER.replace("demo-other", "stackshot") + "demo#7 changed.", 5),
        assistant("[for Rowan] demo#7 needs your answer today.", 6),
        task(7), assistant("Filed the job.", 7),
        task(8), assistant("[for Rowan]: The job finished.", 8),
        human("<!-- sala --> wake up", 9), assistant("Awake.", 9),
        human("Draw slide 4", 10),
        assistant("On it.", 10, stop="tool_use", tool=True), tool_result(10),
        peer(PEER + "The build is green.", 11),                         # relayed in the middle of the owner's turn
        hook_success(11),
        assistant("Slide 4 is drawn.", 11),
        meta("Stop hook feedback:\nadd a line for the record", 12),
        assistant("And the line is added.", 12),
        queued("and slide 5?", 13),
        queued_peer("Another thing.", 13),
        assistant("Slide 5 is next.", 14),
        sourced("typed while you worked", "queued", 15), assistant("Read.", 15),
        sourced("yes, do that", "suggestion_accepted", 16), assistant("Doing it.", 16),
        sourced("no source on record", None, 17), assistant("Recorded.", 17),
        slash("/demo", "one two", 18), command_output("demo ran", 18), assistant("The command is done.", 18),
        meta("Base directory for this skill: /nowhere", 19),            # a hidden turn nobody marked
        assistant("Skill read.", 19),
        peer(PEER + "Please review.", 20),
        assistant("Looking at it.", 20, stop="tool_use", tool=True), tool_result(20),
        human("hold on, what is this?", 21),                            # the owner takes the delivered turn over
        assistant("A review request; I will pass it on.", 22),
    ]


THREAD = [
    ("user", "What is due on Friday?"),
    ("assistant", "Let me look."),                    # written on the way to a tool call: shown, above the final reply
    ("assistant", "The deck is due at noon."),
    ("assistant", "Noted, nothing to report."),        # a reply of a turn a peer started shows, marked or not
    ("assistant", "demo#7 needs your answer today."),
    ("assistant", "Filed the job."),                  # a task notice's turn too
    ("assistant", "The job finished."),
    ("assistant", "Awake."),                          # and a line sala typed
    ("user", "Draw slide 4"),
    ("assistant", "On it."),
    ("assistant", "And the line is added."),
    ("user", "and slide 5?"),
    ("assistant", "Slide 5 is next."),
    ("user", "typed while you worked"),
    ("assistant", "Read."),
    ("user", "yes, do that"),
    ("assistant", "Doing it."),
    ("user", "no source on record"),
    ("assistant", "Recorded."),
    ("user", "/demo one two"),
    ("assistant", "The command is done."),
    ("assistant", "Skill read."),
    ("user", "hold on, what is this?"),
    ("assistant", "A review request; I will pass it on."),
]


def endings() -> dict[str, tuple[list[dict], list[tuple[str, str]]]]:
    """Turns that an interrupt or a local command touches: name -> (its lines, what the thread shows of them). Each ends with its turn closed or ended,
    so the cases read one after another show the same as each read alone."""
    news = PEER + "news"
    return {
        "interrupt, then a delivered message": (
            [human("Draw slide 1", 1), *work(1), interrupt(1, tool=True), peer(news, 2), assistant("Filed the news.", 2)],
            [("user", "Draw slide 1"), ("assistant", "Filed the news.")]),
        "interrupt, then a delivered reply for the owner": (
            [human("Draw slide 2", 3), interrupt(3), peer(news, 4), assistant("[for Rowan] The build broke.", 4)],
            [("user", "Draw slide 2"), ("assistant", "The build broke.")]),
        "interrupt, then the owner's message": (
            [human("Draw slide 3", 5), interrupt(5), human("no, the next one", 6), peer(news, 6), assistant("The next one it is.", 7)],
            [("user", "Draw slide 3"), ("user", "no, the next one"), ("assistant", "The next one it is.")]),
        "interrupt, then the work goes on": (
            [human("Draw slide 5", 8), interrupt(8), *work(8), peer(news, 9), assistant("Slide 5 is drawn.", 9)],
            [("user", "Draw slide 5"), ("assistant", "Slide 5 is drawn.")]),
        "interrupt of a delivered turn": (
            [peer(news, 10), interrupt(10), peer(news, 10), assistant("Filed.", 11)],
            [("assistant", "Filed.")]),
        "local command, then a delivered message": (
            [*local("/model", 12), peer(news, 12), assistant("Filed the model news.", 13)],
            [("user", "/model"), ("assistant", "Filed the model news.")]),
        "output as a system line, then a task notice": (
            [caveat(14), slash("/status", "", 14), system_output("fine", 14), task(14), assistant("Filed the job.", 15)],
            [("user", "/status"), ("assistant", "Filed the job.")]),
        "two commands, then a follow-up": (
            [*local("/one", 16, error_output), *local("/two", 16), follow_up("a plugin adds", 17), assistant("Added.", 17)],
            [("user", "/one"), ("user", "/two"), ("assistant", "Added.")]),
        "command after an interrupt": (
            [human("Draw slide 6", 17), interrupt(17), *local("/clear-up", 17), peer(news, 17), assistant("Filed.", 17)],
            [("user", "Draw slide 6"), ("user", "/clear-up"), ("assistant", "Filed.")]),
        "command while the owner's turn works": (
            [human("Draw slide 7", 18), *work(18), *local("/effort", 19), peer(news, 19), assistant("Slide 7 is drawn.", 20)],
            [("user", "Draw slide 7"), ("user", "/effort"), ("assistant", "Slide 7 is drawn.")]),
        "command before the first reply": (
            [human("Draw slide 8", 20), *local("/fast", 20), peer(news, 20), assistant("Slide 8 is drawn.", 20)],
            [("user", "Draw slide 8"), ("user", "/fast"), ("assistant", "Slide 8 is drawn.")]),
        "command while a delivered turn works": (
            [peer(PEER + "review", 21), *work(21), *local("/cost", 21), peer(news, 21), assistant("Review filed.", 22)],
            [("user", "/cost"), ("assistant", "Review filed.")]),
        "command while a delivered turn works, reply for the owner": (
            [peer(PEER + "review", 21), *work(21), *local("/usage", 21), assistant("[for Rowan] Review done.", 22)],
            [("user", "/usage"), ("assistant", "Review done.")]),
        "command that is answered": (
            [skill("/review", 23), meta("Base directory for this skill: /nowhere", 23), *work(23), peer(news, 24), assistant("Reviewed.", 24)],
            [("user", "/review"), ("assistant", "Reviewed.")]),
        "the interrupt's words, typed or sent": (
            [human("Quote it", 25), human("[Request interrupted by user]", 25), peer(PEER + "[Request interrupted by user]", 25),
             assistant("Understood.", 26)],
            [("user", "Quote it"), ("user", "[Request interrupted by user]"), ("assistant", "Understood.")]),
        "interrupt of a follow-up, then another": (
            [human("Send it", 27), assistant("Sent.", 27), follow_up("add a line", 27), interrupt(27), follow_up("add it again", 27),
             assistant("Added again.", 27)],
            [("user", "Send it"), ("assistant", "Sent."), ("assistant", "Added again.")]),
        "output after the session began to answer": (
            [skill("/deep", 28), *work(28), command_output("ran", 28), peer(news, 28), assistant("Done in depth.", 28)],
            [("user", "/deep"), ("assistant", "Done in depth.")]),
        "output after another message came in": (
            [slash("/odd", "", 29), peer(news, 29), command_output("ran", 29), peer(news, 29), assistant("Counted.", 29)],
            [("user", "/odd"), ("assistant", "Counted.")]),
        "a command recorded as system lines alone, after their message": (
            [human("Draw slide 9", 29), system_command("/status", 29), system_output("fine", 29), peer(news, 29), assistant("Slide 9 is drawn.", 29)],
            [("user", "Draw slide 9"), ("assistant", "Slide 9 is drawn.")]),
        "a reply cut off": (
            [human("Write it all", 30), assistant("The first half", 30, stop="max_tokens"), peer(news, 31), assistant("Filed.", 31)],
            [("user", "Write it all"), ("assistant", "The first half"), ("assistant", "Filed.")]),
    }


def endings_lines() -> list[dict]:
    return [d for lines, _ in endings().values() for d in lines]


ENDINGS_THREAD = [m for _, shown in endings().values() for m in shown]


def commands() -> dict[str, tuple[list[dict], list[tuple[str, str]]]]:
    """Turns a `!` command touches, in the shape of endings()."""
    news = PEER + "news"
    return {
        "after a closed turn, then a delivered message": (
            [human("List it", 1), assistant("Listed.", 1), *banged("ls one", 2), peer(news, 3), assistant("Filed.", 3)],
            [("user", "List it"), ("assistant", "Listed."), ("user", "! ls one"), ("assistant", "Filed.")]),
        "answered": (
            [*banged("ls two", 4), assistant("Two files.", 5)],
            [("user", "! ls two"), ("assistant", "Two files.")]),
        "worked on": (
            [*banged("make three", 6), *work(6), peer(news, 6), assistant("Built.", 7)],
            [("user", "! make three"), ("assistant", "Built.")]),
        "in the owner's turn": (
            [human("Wait here", 8), *work(8), *banged("ls four", 9), peer(news, 9), assistant("Done waiting.", 9)],
            [("user", "Wait here"), ("user", "! ls four"), ("assistant", "Done waiting.")]),
        "in a delivered turn": (
            [peer(news, 10), *work(10), *banged("ls five", 10), assistant("Seen.", 11)],
            [("user", "! ls five"), ("assistant", "Seen.")]),
        "two in a row": (
            [*banged("ls six", 12), *banged("ls seven", 13), peer(news, 13), assistant("Filed.", 14)],
            [("user", "! ls six"), ("user", "! ls seven"), ("assistant", "Filed.")]),
        "then a follow-up": (
            [*banged("ls eight", 15), follow_up("a plugin adds", 15), assistant("Added.", 15)],
            [("user", "! ls eight"), ("assistant", "Added.")]),
        "then a delivered reply for the owner": (
            [*banged("ls nine", 16), peer(news, 16), assistant("[for Rowan] The build broke.", 17)],
            [("user", "! ls nine"), ("assistant", "The build broke.")]),
    }


def commands_lines() -> list[dict]:
    return [d for lines, _ in commands().values() for d in lines]


COMMANDS_THREAD = [m for _, shown in commands().values() for m in shown]


def write(path, lines) -> None:
    path.write_text("".join(json.dumps(d) + "\n" for d in lines), encoding="utf-8")


def said(msgs: list[dict]) -> list[tuple[str, str]]:
    return [(m["role"], "\n".join(b.get("text", "") for b in m["blocks"] if b["kind"] != "image")) for m in msgs]


def thread(tmp_path, lines) -> tuple[list[dict], T.Selector]:
    p = tmp_path / f"{SID}.jsonl"
    write(p, lines)
    msgs, cursor, _end, sel = T.read_tail_page(p, SID, OWNER, 10_000)
    assert cursor == 0
    return msgs, sel


# ── what shows ───────────────────────────────────────────────────────────────
def test_the_thread_is_the_owners_messages_and_the_replies_to_them(tmp_path):
    msgs, sel = thread(tmp_path, scenario())
    assert said(msgs) == THREAD
    assert sel.open is False
    assert {b["kind"] for m in msgs for b in m["blocks"]} == {"text", "command"}
    assert all(m["role"] in ("user", "assistant") for m in msgs), "no kept line"
    assert "[for" not in json.dumps(msgs)


@pytest.mark.parametrize("line", [human("typed", 1), sourced("queued", "queued", 1), sourced("accepted", "suggestion_accepted", 1),
                                  sourced("unnamed", None, 1), queued("while busy", 1), slash("/demo", "", 1)],
                         ids=["typed", "queued", "suggestion", "no-source", "attachment", "slash"])
def test_what_the_owner_wrote_is_drawn_as_the_sessions_page_draws_it(tmp_path, line):
    msgs, sel = thread(tmp_path, [line])
    assert msgs == [TR.parse_line(line, SID)] and sel.open is True


def test_a_line_sala_typed_is_not_the_owners_and_its_reply_shows_with_or_without_the_mark(tmp_path):
    msgs, _ = thread(tmp_path, [human("<!-- sala --> wake up", 1), assistant("Awake.", 1),
                                sourced("<!-- sala --> wrap up", "queued", 2), assistant("[for Rowan] Wrapped up.", 2),
                                queued("<!-- sala --> go on", 3), assistant("Going on.", 3)])
    assert said(msgs) == [("assistant", "Awake."), ("assistant", "Wrapped up."), ("assistant", "Going on.")]


STUB = "No response requested."


def test_the_stub_reply_of_a_turn_the_owner_did_not_start_is_not_drawn(tmp_path):
    """The reply whose whole text is the stub (spaces around it trimmed) is hidden; the turns around it show as before."""
    msgs, _ = thread(tmp_path, [peer(PEER + "FYI, the slides are drawn.", 1), assistant(STUB, 2), peer(PEER + "Again.", 3), assistant("  " + STUB + "\n", 4),
                                human("Status?", 5), assistant("Drawn.", 6)])
    assert said(msgs) == [("user", "Status?"), ("assistant", "Drawn.")]


@pytest.mark.parametrize("text", [STUB + " Thanks", "no response requested.", "No response requested", "No response requested.\n\nSee item 7.", "Thanks. " + STUB,
                                  "[for Rowan] " + STUB])
def test_a_near_miss_of_the_stub_still_shows(tmp_path, text):
    shown = text.removeprefix("[for Rowan] ")
    msgs, _ = thread(tmp_path, [peer(PEER + "FYI, the slides are drawn.", 1), assistant(text, 2)])
    assert said(msgs) == [("assistant", shown)]


FOOTER_ONLY = ["\n\nBoard: no change, this turn changed no board item",
               "\nWrite-up: none\nBoard: no change",
               "\n\nWrite-up: none, nothing to save\nBoard:\n- 12: no change, read only\n- acme#13: updated, status set\n",
               "\nWrite-up: none: read only\nBoard: no change, reason",
               "\nBoard: updated, x",
               "\nBoard:\n- proj-a#12: no change, a\n- tasks#7: updated, b",
               "\nBoard:\n\n",
               "\nWrite-up:"]
FOOTER_PLUS_WORDS = ["\nBoard: no change\nThanks", "\nThanks\nBoard: no change", "\n- 12: no change, read only", "\nboard: no change", " Thanks\nBoard: no change",
                     "\nBoard:\n- 12: no change, read only\nSee item 7.", "\nBoard:\n- twelve changed",
                     "\nBoard: The real answer is 42.", "\nWrite-up: lesson saved to page X", "\nWrite-up: nonexistent", "\nBoard: nochange", "\nBoard: no changes",
                     "\nWrite-up: none, r\nBoard: a real answer", "\nBoard:\nthe answer", "\nBoard:\n- acme#2498 no change", "\nBoard:\n- x#y: updated, r",
                     "\nBoard: no change\nWrite-up: saved\n- 12: no change, r"]


@pytest.mark.parametrize("footer", FOOTER_ONLY)
def test_the_stub_with_only_a_stop_hook_footer_is_not_drawn(tmp_path, footer):
    msgs, _ = thread(tmp_path, [peer(PEER + "FYI, the slides are drawn.", 1), assistant(STUB + footer, 2), human("Status?", 3), assistant("Drawn.", 4)])
    assert said(msgs) == [("user", "Status?"), ("assistant", "Drawn.")]


@pytest.mark.parametrize("footer", FOOTER_PLUS_WORDS)
def test_the_stub_with_a_footer_and_any_other_content_is_drawn(tmp_path, footer):
    msgs, _ = thread(tmp_path, [peer(PEER + "FYI, the slides are drawn.", 1), assistant(STUB + footer, 2)])
    assert said(msgs) == [("assistant", (STUB + footer).strip())]


def test_the_stub_in_the_middle_of_other_text_is_drawn(tmp_path):
    text = "Done.\n" + STUB + "\nBoard: no change"
    msgs, _ = thread(tmp_path, [peer(PEER + "FYI, the slides are drawn.", 1), assistant(text, 2)])
    assert said(msgs) == [("assistant", text)]


def test_the_stub_is_hidden_only_in_a_turn_the_owner_did_not_start(tmp_path):
    """An answer to the owner's own message is never swallowed."""
    msgs, _ = thread(tmp_path, [human("Anything?", 1), assistant(STUB, 2)])
    assert said(msgs) == [("user", "Anything?"), ("assistant", STUB)]


@pytest.mark.parametrize("extra", [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0K"}},
                                   {"type": "document", "source": {"type": "text", "media_type": "text/plain", "data": "x"}}])
def test_the_stub_with_a_non_text_block_is_still_drawn(tmp_path, extra):
    """Only a reply of the stub's text alone is hidden: one that also carries an image or any other block must not vanish unseen."""
    reply = assistant(STUB, 2)
    reply["message"]["content"].append(extra)
    msgs, _ = thread(tmp_path, [peer(PEER + "FYI, the slides are drawn.", 1), reply])
    assert [m["role"] for m in msgs] == ["assistant"]
    assert msgs[0]["uuid"] == reply["uuid"]


def test_an_image_the_owner_sent_keeps_its_address(tmp_path):
    line = human([{"type": "text", "text": "look at this"}, {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0K"}}], 1)
    msgs, _ = thread(tmp_path, [line])
    assert [b["kind"] for b in msgs[0]["blocks"]] == ["text", "image"]
    assert msgs[0]["blocks"][1]["url"] == f"api/image/{SID}/{line['uuid']}/1/-1"


def test_a_reply_is_its_text_blocks_alone_and_each_keeps_its_place(tmp_path):
    sig = narration_signature()
    assert TR.signature_kind(sig) == TR.NARRATION
    reply = assistant("x", 2)
    reply["message"]["content"] = [{"type": "thinking", "thinking": "said on the way", "signature": sig},
                                   {"type": "text", "text": "Here it is: ![chart](/w/demo/chart.png)"},
                                   {"type": "tool_use", "id": "t9", "name": "Bash", "input": {}}]
    msgs, _ = thread(tmp_path, [human("show me", 1), thinking("more of the way", 1, sig), reply])
    assert said(msgs)[1] == ("assistant", "Here it is: ![chart](/w/demo/chart.png)")
    assert [b["kind"] for b in msgs[1]["blocks"]] == ["text"]
    assert msgs[1]["blocks"][0]["localImages"][0]["url"] == f"api/md-image/{SID}/{reply['uuid']}/1/0"
    assert msgs[1]["model"] == "claude-opus-5-5"


@pytest.mark.parametrize("mark", ["[for Rowan]", "[for rowan]:", "[for the owner]", "[for owner]\n"])
def test_the_owners_mark_lets_a_hidden_turns_reply_through_and_is_taken_off(tmp_path, mark):
    msgs, _ = thread(tmp_path, [peer(PEER + "news", 1), assistant(f"{mark} Read this.", 2)])
    assert said(msgs) == [("assistant", "Read this.")]


def test_a_reply_that_is_only_the_mark_keeps_its_text_in_every_turn(tmp_path):
    msgs, _ = thread(tmp_path, [peer(PEER + "news", 1), assistant("[for Rowan]", 2), human("and?", 3), assistant("[for Rowan]", 4)])
    assert said(msgs) == [("assistant", "[for Rowan]"), ("user", "and?"), ("assistant", "[for Rowan]")]


def test_a_mark_in_the_middle_of_a_reply_or_for_someone_else_is_no_mark_and_the_text_stays_whole(tmp_path):
    msgs, _ = thread(tmp_path, [peer(PEER + "news", 1), assistant("Read this [for Rowan]", 2),
                                peer(PEER + "more", 3), assistant("[for demo-other] Done.", 4)])
    assert said(msgs) == [("assistant", "Read this [for Rowan]"), ("assistant", "[for demo-other] Done.")]


def test_a_line_that_belongs_to_no_turn_shows_its_reply_and_a_marked_one_without_the_mark(tmp_path):
    msgs, _ = thread(tmp_path, [assistant("Left over from before.", 1)])
    assert said(msgs) == [("assistant", "Left over from before.")]
    msgs, _ = thread(tmp_path, [assistant("[for Rowan] Left over, for you.", 1)])
    assert said(msgs) == [("assistant", "Left over, for you.")]


def test_sidechain_synthetic_and_compaction_lines_are_nothing(tmp_path):
    side, synthetic, side_user = assistant("a subagent speaks", 2), assistant("API Error", 2), human("a subagent is asked", 2)
    side["isSidechain"] = side_user["isSidechain"] = True
    synthetic["message"]["model"] = "<synthetic>"
    summary = human("This session is being continued", 3, isCompactSummary=True)
    msgs, sel = thread(tmp_path, [human("go", 1), side_user, side, synthetic, summary, assistant("Gone.", 4)])
    assert said(msgs) == [("user", "go"), ("assistant", "Gone.")] and sel.open is False


@pytest.mark.parametrize("stop", ["end_turn", "max_tokens", "stop_sequence", "refusal"])
def test_a_final_reply_shows_whatever_stopped_it_and_closes_its_turn(tmp_path, stop):
    msgs, sel = thread(tmp_path, [human("go", 1), assistant("half a sen", 2, stop=stop), peer(PEER + "news", 3), assistant("Noted.", 4)])
    assert said(msgs) == [("user", "go"), ("assistant", "half a sen"), ("assistant", "Noted.")] and sel.open is False
    msgs, sel = thread(tmp_path, [peer(PEER + "news", 1), assistant("[for Rowan] half a sen", 2, stop=stop)])
    assert said(msgs) == [("assistant", "half a sen")] and sel.open is False
    msgs, _ = thread(tmp_path, [peer(PEER + "news", 1), assistant("half a sen", 2, stop=stop)])
    assert said(msgs) == [("assistant", "half a sen")]


@pytest.mark.parametrize("kind", ["no stop reason", "synthetic", "sidechain", "meta"])
def test_what_is_no_final_reply_is_not_shown_and_leaves_the_turn_open(tmp_path, kind):
    line = assistant("not the answer", 2, stop=None if kind == "no stop reason" else "max_tokens")
    if kind == "synthetic":
        line["message"]["model"] = "<synthetic>"
    if kind in ("sidechain", "meta"):
        line["isSidechain" if kind == "sidechain" else "isMeta"] = True
    msgs, sel = thread(tmp_path, [human("go", 1), line])
    assert said(msgs) == [("user", "go")] and sel.open is True


# ── words written on the way to a tool call ──────────────────────────────────
def on_the_way(text: str, minute: int, as_narration: bool = False) -> dict:
    """A line that says `text` and then calls a tool: the text block Claude Code writes, or (as_narration) the thinking block it labels narration."""
    d = assistant(text, minute, stop="tool_use", tool=True)
    if as_narration:
        d["message"]["content"][0] = {"type": "thinking", "thinking": text, "signature": narration_signature()}
    return d


@pytest.mark.parametrize("as_narration", [False, True], ids=["text block", "narration thinking block"])
def test_words_before_the_first_tool_call_and_between_calls_stay_above_the_final_reply(tmp_path, as_narration):
    lines = [human("Check the build", 1),
             on_the_way("Opening the build log.", 1, as_narration), tool_result(1),
             thinking("weighing the options", 2),
             on_the_way("The log is long, reading the failure.", 3, as_narration), tool_result(3),
             assistant("The build fails on one test.", 4)]
    msgs, sel = thread(tmp_path, lines)
    assert said(msgs) == [("user", "Check the build"), ("assistant", "Opening the build log."),
                          ("assistant", "The log is long, reading the failure."), ("assistant", "The build fails on one test.")]
    assert sel.open is False                         # they are still there once the turn has ended
    assert all(b["kind"] == "text" for m in msgs for b in m["blocks"])
    assert "weighing the options" not in json.dumps(msgs)      # real thinking is not words written to the owner
    open_msgs, open_sel = thread(tmp_path, lines[:-1])         # and they show while the turn is still open
    assert open_sel.open is True and said(open_msgs) == said(msgs)[:3]


def test_words_on_the_way_to_a_tool_call_lose_the_owners_mark_and_keep_the_calls_out(tmp_path):
    msgs, _ = thread(tmp_path, [human("go", 1), on_the_way("[for Rowan] Starting now.", 1), tool_result(1), assistant("Done.", 2)])
    assert said(msgs) == [("user", "go"), ("assistant", "Starting now."), ("assistant", "Done.")]
    assert all(b["kind"] == "text" for m in msgs for b in m["blocks"])


def test_words_on_the_way_to_a_tool_call_of_a_turn_something_else_started_stay_hidden_and_its_final_reply_shows(tmp_path):
    lines = [peer(PEER + "Please review.", 1), on_the_way("Looking at it.", 1), tool_result(1), on_the_way("Still reading.", 2, True), tool_result(2)]
    assert said(thread(tmp_path, lines + [assistant("Reviewed.", 3)])[0]) == [("assistant", "Reviewed.")]
    msgs, _ = thread(tmp_path, lines + [assistant("[for Rowan] Reviewed, one thing to fix.", 3)])
    assert said(msgs) == [("assistant", "Reviewed, one thing to fix.")]
    # the owner speaking into it takes the turn over: what is written after that shows, what was written before stays hidden
    msgs, _ = thread(tmp_path, lines + [human("what is it?", 3), on_the_way("Checking.", 3), tool_result(3), assistant("A review.", 4)])
    assert said(msgs) == [("user", "what is it?"), ("assistant", "Checking."), ("assistant", "A review.")]


# ── a turn with no reply ─────────────────────────────────────────────────────
@pytest.mark.parametrize("name", list(endings()))
def test_an_interrupt_or_a_local_command_never_lets_a_delivered_reply_in(tmp_path, name):
    lines, shown = endings()[name]
    assert said(thread(tmp_path, lines)[0]) == shown


def test_the_endings_read_one_after_another_show_the_same(tmp_path):
    msgs, _ = thread(tmp_path, endings_lines())
    assert said(msgs) == ENDINGS_THREAD


@pytest.mark.parametrize("name", list(commands()))
def test_a_bang_command_and_its_answer_are_the_owners_and_nothing_delivered_after_it_gets_in(tmp_path, name):
    lines, shown = commands()[name]
    assert said(thread(tmp_path, lines)[0]) == shown


def test_the_commands_read_one_after_another_show_the_same(tmp_path):
    msgs, _ = thread(tmp_path, commands_lines())
    assert said(msgs) == COMMANDS_THREAD


@pytest.mark.parametrize("lines, is_open", [
    ([human("go", 1), interrupt(2)], False),
    ([human("go", 1), *work(1), interrupt(2, tool=True)], False),
    ([human("go", 1), interrupt(2), *work(3)], True),
    (local("/model", 1), False),
    ([slash("/model", "", 1), system_output("fine", 1)], False),
    ([slash("/model", "", 1)], True),
    ([human("go", 1), *local("/effort", 2)], True),
    ([peer(PEER + "news", 1), *local("/effort", 2)], True),
    ([human("go", 1), assistant("Done.", 2), caveat(3)], False),
    (banged("ls", 1), False),
    ([bang("sleep 9", 1)], True),
    ([human("go", 1), *banged("ls", 2)], True),
    ([*banged("ls", 1), *work(2)], True),
], ids=["interrupt", "interrupt-tool", "work-again", "command", "system-output", "command-alone", "in-their-turn", "in-a-delivered-turn", "caveat",
        "bang", "bang-running", "bang-in-their-turn", "bang-worked-on"])
def test_a_turn_with_no_reply_is_open_only_while_something_is_left_of_it(tmp_path, lines, is_open):
    assert thread(tmp_path, lines)[1].open is is_open
    assert T.is_open(tmp_path / f"{SID}.jsonl", SID, OWNER) is is_open


@pytest.mark.parametrize("lines", [
    [slash("/quiet", "", 1)],
    [human("go", 1), assistant("API Error", 1) | {"isApiErrorMessage": True, "message": {"role": "assistant", "model": "<synthetic>",
                                                  "stop_reason": "stop_sequence", "content": [{"type": "text", "text": "API Error"}]}}],
    [human("go", 1)],
], ids=["command-with-no-output", "api-error", "nothing-recorded"])
def test_a_turn_the_transcript_does_not_end_stays_the_owners(tmp_path, lines):
    """No line says these turns are over, so the next delivered message's reply counts as theirs (the module docstring says so)."""
    msgs, _ = thread(tmp_path, [*lines, peer(PEER + "news", 2), assistant("Counted.", 3)])
    assert said(msgs)[-1] == ("assistant", "Counted.")


def test_a_read_never_starts_at_a_commands_caveat(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "WINDOW_FIRST", 1)
    p = tmp_path / f"{SID}.jsonl"
    write(p, [human("go", 1), assistant("Done.", 2), caveat(3), follow_up("a plugin adds", 3), assistant("Added.", 4)])
    msgs, cursor, _, _ = T.read_tail_page(p, SID, OWNER, 1)
    assert said(msgs) == [("user", "go"), ("assistant", "Done."), ("assistant", "Added.")] and cursor == 0


def test_a_turn_is_open_until_a_reply_closes_it(tmp_path):
    assert thread(tmp_path, [human("go", 1)])[1].open is True
    assert thread(tmp_path, [human("go", 1), assistant("Looking.", 1, stop="tool_use", tool=True), tool_result(1)])[1].open is True
    assert thread(tmp_path, [human("go", 1), assistant("Done.", 2)])[1].open is False
    assert thread(tmp_path, [peer(PEER + "news", 1)])[1].open is True
    p = tmp_path / f"{SID}.jsonl"
    assert T.is_open(p, SID, OWNER) is True
    write(p, [peer(PEER + "news", 1), assistant("Noted.", 2)])
    assert T.is_open(p, SID, OWNER) is False


# ── pages ────────────────────────────────────────────────────────────────────
def long_lines() -> list[dict]:
    """The scenario four times, with a long stretch that shows nothing in the middle and a large tool result in an owner's turn."""
    quiet = [x for i in range(12) for x in (peer(PEER + f"item {i}", 30), on_the_way(f"Filed {i}.", 30), tool_result(30))]
    big = tool_result(31)
    big["toolUseResult"] = {"stdout": "y" * 5000}
    return (scenario() + quiet + [human("read the big file", 31), assistant("Reading.", 31, stop="tool_use", tool=True), big, assistant("Read it.", 31)]
            + scenario() + [peer(PEER + "last", 40), assistant("Filed.", 40)] + scenario() + quiet + scenario())


def long_endings() -> list[dict]:
    """The turns with no reply three times over, with stretches that show nothing between them."""
    quiet = [x for i in range(12) for x in (peer(PEER + f"item {i}", 30), on_the_way(f"Filed {i}.", 30), tool_result(30))]
    return endings_lines() + quiet + endings_lines() + endings_lines()


def long_commands() -> list[dict]:
    """The `!` commands three times over, with stretches that show nothing between them."""
    quiet = [x for i in range(12) for x in (peer(PEER + f"item {i}", 30), on_the_way(f"Filed {i}.", 30), tool_result(30))]
    return commands_lines() + quiet + commands_lines() + commands_lines()


LONG = {"scenario": long_lines, "endings": long_endings, "commands": long_commands}
SIZES = [(1 << 20, 256 << 10, 4 << 20), (300, 128, 900), (64, 7, 1 << 20), (2000, 4096, 1)]   # WINDOW_FIRST, STEP, PAGE_BYTES


@pytest.fixture(params=SIZES, ids=["real", "small", "tiny", "one-turn"])
def sizes(request, monkeypatch):
    for name, value in zip(("WINDOW_FIRST", "STEP", "PAGE_BYTES"), request.param):
        monkeypatch.setattr(T, name, value)


def starts(path) -> set[int]:
    out, o = {0}, 0
    for line in path.read_bytes().split(b"\n")[:-1]:
        o += len(line) + 1
        out.add(o)
    return out


def full(path) -> list[dict]:
    """The whole file read forwards in one go: what every page is a part of."""
    found, _ = T._scan(path, SID, OWNER, 0, TR.complete_end(path))
    return [it["m"] for g in found for it in g]


@pytest.mark.parametrize("which", list(LONG))
def test_a_read_from_any_turn_start_is_the_rest_of_the_whole_read(tmp_path, sizes, which):
    p = tmp_path / f"{SID}.jsonl"
    write(p, LONG[which]())
    end = TR.complete_end(p)
    items = [it for g in T._scan(p, SID, OWNER, 0, end)[0] for it in g]
    for pos in sorted(starts(p)):
        start = T._turn_start(p, pos)
        assert start in starts(p) and start <= pos
        got = [it["m"] for g in T._scan(p, SID, OWNER, start, end)[0] for it in g]
        assert got == [it["m"] for it in items if it["off"] >= start], (pos, start)


@pytest.mark.parametrize("which", list(LONG))
@pytest.mark.parametrize("n", [1, 3, 8, 500])
def test_older_pages_add_up_to_the_whole_thread(tmp_path, sizes, n, which):
    p = tmp_path / f"{SID}.jsonl"
    write(p, LONG[which]())
    want = full(p)
    msgs, cursor, end, _ = T.read_tail_page(p, SID, OWNER, n)
    assert end == p.stat().st_size
    got = msgs
    while cursor:
        assert cursor in starts(p)
        older, nxt, start = T.read_before(p, SID, OWNER, cursor, n)
        assert nxt < cursor and start == (nxt == 0)
        got, cursor = older + got, nxt
    assert got == want
    if which == "endings":
        assert said(want) == ENDINGS_THREAD * 3
    elif which == "commands":
        assert said(want) == COMMANDS_THREAD * 3
    else:
        assert said(want).count(("user", "Draw slide 4")) == 4


@pytest.mark.parametrize("which", list(LONG))
@pytest.mark.parametrize("n", [1, 3, 8, 500])
def test_newer_pages_add_up_to_the_whole_thread(tmp_path, sizes, n, which):
    p = tmp_path / f"{SID}.jsonl"
    write(p, LONG[which]())
    got, cursor, at_end = [], 0, False
    while not at_end:
        more, nxt, at_end = T.read_after(p, SID, OWNER, cursor, n)
        assert nxt > cursor and nxt in starts(p)
        got, cursor = got + more, nxt
    assert got == full(p) and cursor == p.stat().st_size


@pytest.mark.parametrize("which", list(LONG))
def test_a_page_around_a_line_is_a_run_of_the_thread_that_holds_its_turn(tmp_path, sizes, which):
    p = tmp_path / f"{SID}.jsonl"
    write(p, LONG[which]())
    want = full(p)
    ids = [json.dumps(m) for m in want]
    for at in sorted(starts(p))[::5]:
        d = T.read_around(p, SID, OWNER, at, 6)
        got = [json.dumps(m) for m in d["messages"]]
        assert d["start"] == (d["before"] == 0) and d["before"] in starts(p) and d["after"] in starts(p)
        if got:
            assert any(ids[i:i + len(got)] == got for i in range(len(ids))), at
        older: list = []
        cursor = d["before"]
        while cursor:
            more, cursor, _ = T.read_before(p, SID, OWNER, cursor, 10_000)
            older = more + older
        newer: list = []
        cursor, at_end = d["after"], d["end"]
        while not at_end:
            more, cursor, at_end = T.read_after(p, SID, OWNER, cursor, 10_000)
            newer += more
        assert older + d["messages"] + newer == want, at


def test_a_page_around_a_message_holds_it(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "WINDOW_FIRST", 200)
    p = tmp_path / f"{SID}.jsonl"
    lines = long_lines()
    write(p, lines)
    offs, o = [], 0
    for d in lines:
        offs.append(o)
        o += len(json.dumps(d).encode()) + 1
    i = next(i for i, d in enumerate(lines) if d["type"] == "user" and d["message"]["content"] == "read the big file")
    got = T.read_around(p, SID, OWNER, offs[i + 3], 4)                     # the turn's reply: its question comes with it
    assert ("user", "read the big file") in said(got["messages"]) and ("assistant", "Read it.") in said(got["messages"])


def test_a_hooks_follow_up_is_never_cut_from_its_turn(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "WINDOW_FIRST", 1)
    p = tmp_path / f"{SID}.jsonl"
    write(p, [human("go", 1), assistant("Done.", 2), meta("Stop hook feedback:\nadd a line", 3), assistant("Added.", 4)])
    msgs, cursor, _, _ = T.read_tail_page(p, SID, OWNER, 1)
    assert said(msgs) == [("user", "go"), ("assistant", "Added.")] and cursor == 0


# ── a reply a Stop hook refused, and one still waiting for its hooks ────────
def passed(minute: int = 0) -> dict:
    """What Claude Code records when a turn's Stop hooks ran and none refused: the summary system line, after the reply, with no output."""
    return {"type": "system", "subtype": "stop_hook_summary", "uuid": f"passed-{minute}", "timestamp": ts(minute), "isSidechain": False,
            "hookCount": 3, "hasOutput": False, "preventedContinuation": False, "stopReason": ""}


def at(minute: int, seconds: float = 0) -> float:
    """The epoch second `seconds` after the minute ts() names."""
    return T._epoch(ts(minute)) + seconds


def clock(monkeypatch, now: float) -> None:
    monkeypatch.setattr(T, "_now", lambda: now)


def test_a_reply_a_stop_hook_refused_is_never_in_the_thread(tmp_path, monkeypatch):
    clock(monkeypatch, at(9))
    msgs, _ = thread(tmp_path, [human("go", 1), assistant("The whole answer.", 2), *refusal(3)])
    assert said(msgs) == [("user", "go")]
    msgs, _ = thread(tmp_path, [human("go", 1), assistant("The whole answer.", 2), *refusal(3), assistant("The whole answer, again.", 4), passed(4)])
    assert said(msgs) == [("user", "go"), ("assistant", "The whole answer, again.")]


def test_a_summary_with_hook_errors_and_no_feedback_line_drops_the_held_reply(tmp_path, monkeypatch, caplog):
    clock(monkeypatch, at(9))
    crashed = passed(2) | {"hookErrors": ["hook exited with code 1"]}
    with caplog.at_level("INFO", logger="sala_web"):
        msgs, sel = thread(tmp_path, [human("go", 1), assistant("Done.", 2), crashed])
    assert said(msgs) == [("user", "go")] and sel.hold == []
    assert "dropped by refusal (hook errors)" in caplog.text


def test_a_summary_with_empty_hook_errors_passes(tmp_path, monkeypatch):
    clock(monkeypatch, 0.0)
    msgs, _ = thread(tmp_path, [human("go", 1), assistant("Done.", 2), passed(2) | {"hookErrors": []}])
    assert said(msgs) == [("user", "go"), ("assistant", "Done.")]


def test_a_summary_with_hook_errors_missing_or_null_passes(tmp_path, monkeypatch):
    clock(monkeypatch, 0.0)
    assert "hookErrors" not in passed(2)
    for summary in (passed(2), passed(2) | {"hookErrors": None}):
        msgs, _ = thread(tmp_path, [human("go", 1), assistant("Done.", 2), summary])
        assert said(msgs) == [("user", "go"), ("assistant", "Done.")]


def test_a_reply_a_stop_hook_passed_is_shown_before_the_wait_is_over(tmp_path, monkeypatch):
    clock(monkeypatch, at(2, 1))                      # a second after the reply: only the summary can show it
    msgs, sel = thread(tmp_path, [human("go", 1), assistant("Done.", 2), passed(2)])
    assert said(msgs) == [("user", "go"), ("assistant", "Done.")] and sel.hold == [] and sel.hooks is True


def test_a_reply_waits_for_its_hooks_and_shows_when_the_wait_is_over_with_no_summary(tmp_path, monkeypatch):
    lines = [human("go", 1), assistant("Done.", 2)]
    clock(monkeypatch, at(2, T.BARE_WAIT - 1))
    msgs, sel = thread(tmp_path, lines)
    assert said(msgs) == [("user", "go")] and sel.due() == at(2, T.BARE_WAIT), "a session with no Stop hook record yet: the short wait"
    clock(monkeypatch, at(2, T.BARE_WAIT + 1))
    msgs, sel = thread(tmp_path, lines)
    assert said(msgs) == [("user", "go"), ("assistant", "Done.")] and sel.due() is None


def test_a_session_that_has_hooks_waits_longer_for_a_summary(tmp_path, monkeypatch):
    lines = [human("one", 1), assistant("First.", 2), passed(2), human("two", 3), assistant("Second.", 4)]
    clock(monkeypatch, at(4, T.BARE_WAIT + 1))
    msgs, sel = thread(tmp_path, lines)
    assert said(msgs) == [("user", "one"), ("assistant", "First."), ("user", "two")] and sel.due() == at(4, T.HOOK_WAIT)
    clock(monkeypatch, at(4, T.HOOK_WAIT + 1))
    assert said(thread(tmp_path, lines)[0])[-1] == ("assistant", "Second.")


def test_a_reply_nothing_refused_shows_when_anything_else_comes_after_it(tmp_path, monkeypatch):
    clock(monkeypatch, 0.0)                           # no wait is ever over
    msgs, _ = thread(tmp_path, [human("go", 1), assistant("Done.", 2), human("and?", 3)])
    assert said(msgs) == [("user", "go"), ("assistant", "Done."), ("user", "and?")]
    msgs, _ = thread(tmp_path, [human("go", 1), assistant("Done.", 2), assistant("Checking.", 3, stop="tool_use", tool=True)])
    assert said(msgs) == [("user", "go"), ("assistant", "Done."), ("assistant", "Checking.")]


def test_a_reply_written_as_two_lines_waits_as_one(tmp_path, monkeypatch):
    clock(monkeypatch, 0.0)
    first, second = assistant("Part one.", 2), assistant("Part two.", 2)
    msgs, _ = thread(tmp_path, [human("go", 1), first, second, passed(2)])
    assert said(msgs) == [("user", "go"), ("assistant", "Part one."), ("assistant", "Part two.")]
    msgs, _ = thread(tmp_path, [human("go", 1), first, second, *refusal(3)])
    assert said(msgs) == [("user", "go")]


def test_a_sidechain_summary_passes_nothing_and_a_sidechain_refusal_drops_nothing(tmp_path, monkeypatch):
    clock(monkeypatch, 0.0)
    side = passed(2) | {"isSidechain": True}
    msgs, _ = thread(tmp_path, [human("go", 1), assistant("Done.", 2), side])
    assert said(msgs) == [("user", "go")]
    refused = refusal(3)[0] | {"isSidechain": True}
    msgs, _ = thread(tmp_path, [human("go", 1), assistant("Done.", 2), refused, passed(3)])
    assert said(msgs) == [("user", "go"), ("assistant", "Done.")]


def test_a_held_ready_answer_is_decided_before_the_hooks_are(tmp_path, monkeypatch):
    clock(monkeypatch, 0.0)
    answer = assistant("It is ready.", 4)
    lines = [human("go", 1), assistant("Done.", 2), passed(2), peer(PEER + "please check", 3), answer, passed(4)]
    msgs, _ = thread(tmp_path, lines)
    assert said(msgs) == [("user", "go"), ("assistant", "Done."), ("assistant", "It is ready.")], "an unmarked answer to a delivered message shows once its hooks passed"
    # the owner's tap on a ready row is the owner's own turn (a message typed through the outbox): its answer shows once its hooks passed, and waits for them like any reply
    p = tmp_path / f"{SID}.jsonl"
    tap = "[ready-tap] 09:05 KST \uc900\ube44\ub428 · the line\n\uc544\uae4c \uadf8\uac74 \uc5b4\ub5bb\uac8c \ub410\uc5b4?"
    asked = [human("go", 1), assistant("Done.", 2), passed(2), peer(PEER + "please check", 3), assistant("Stub.", 4), passed(4), human(tap, 5), assistant("Now it is ready.", 6), passed(6)]
    write(p, asked)
    msgs = T.read_tail_page(p, SID, OWNER, 100)[0]
    assert said(msgs) == [("user", "go"), ("assistant", "Done."), ("assistant", "Stub."), ("user", tap), ("assistant", "Now it is ready.")], "the answer to the tap shows once its hooks passed, the stub of the peer's turn shows in its place"
    write(p, asked[:-1])
    msgs = T.read_tail_page(p, SID, OWNER, 100)[0]
    assert said(msgs) == [("user", "go"), ("assistant", "Done."), ("assistant", "Stub."), ("user", tap)], "and waits for them like any reply"


def test_three_replies_and_two_refusals_leave_the_last(tmp_path, monkeypatch):
    clock(monkeypatch, at(9))
    lines = [human("go", 1), assistant("One.", 2), *refusal(3), assistant("Two.", 4), *refusal(5), assistant("Three.", 6), passed(6)]
    assert said(thread(tmp_path, lines)[0]) == [("user", "go"), ("assistant", "Three.")]
    assert said(thread(tmp_path, lines[:-1])[0]) == [("user", "go"), ("assistant", "Three.")], "(the wait is over)"
    clock(monkeypatch, at(6, 1))
    assert said(thread(tmp_path, lines[:-1])[0]) == [("user", "go")], "and with the hooks of the last one not yet heard from, none shows"


def test_the_narration_of_a_refused_turn_keeps_its_place(tmp_path, monkeypatch):
    clock(monkeypatch, at(9))
    lines = [human("go", 1), assistant("Checking.", 2, stop="tool_use", tool=True), tool_result(2), assistant("The answer.", 3), *refusal(4),
             assistant("Checking more.", 5, stop="tool_use", tool=True), tool_result(5), assistant("The answer, again.", 6), passed(6)]
    assert said(thread(tmp_path, lines)[0]) == [("user", "go"), ("assistant", "Checking."), ("assistant", "Checking more."), ("assistant", "The answer, again.")]


def test_the_same_transcript_gives_the_same_thread_however_it_is_read(tmp_path, monkeypatch):
    clock(monkeypatch, at(9))
    lines = [human("go", 1), assistant("One.", 2), *refusal(3), assistant("Two.", 4), *refusal(5), assistant("Three.", 6), passed(6),
             human("more", 7), assistant("Four.", 8), passed(8)]
    p = tmp_path / f"{SID}.jsonl"
    write(p, lines)
    want = [("user", "go"), ("assistant", "Three."), ("user", "more"), ("assistant", "Four.")]
    first = T.read_tail_page(p, SID, OWNER, 100)[0]
    assert said(first) == want and T.read_tail_page(p, SID, OWNER, 100)[0] == first, "read again: the same list"
    assert T.read_fwd(p, SID, OWNER, 0, 100)[0] == first
    assert said(full(p)) == want
    clock(monkeypatch, at(9) + 1000)                  # a later clock changes nothing once the hooks have all been heard from
    assert T.read_tail_page(p, SID, OWNER, 100)[0] == first


def test_the_tail_is_read_again_when_the_wait_for_a_reply_s_hooks_is_over(tmp_path, monkeypatch):
    p = tmp_path / f"{SID}.jsonl"
    write(p, [human("go", 1), assistant("Done.", 2)])
    cache: dict = {}
    clock(monkeypatch, at(2, 1))
    (msgs, *_), due = T._tail(p, SID, OWNER, 10, cache, False)
    assert said(msgs) == [("user", "go")] and due == at(2, T.BARE_WAIT)
    clock(monkeypatch, at(2, T.BARE_WAIT + 1))
    (msgs, *_), due = T._tail(p, SID, OWNER, 10, cache, False)
    assert said(msgs) == [("user", "go"), ("assistant", "Done.")] and due is None, "the file did not change; the clock did"


def test_a_range_that_ends_before_the_files_end_lifts_the_reply_that_waits_at_its_end(tmp_path, monkeypatch):
    """An older page ends at a turn's start: the reply before it has no hook left to hear from, so it shows even though no wait is ever over."""
    clock(monkeypatch, 0.0)
    p = tmp_path / f"{SID}.jsonl"
    first = [human("go", 1), assistant("Done.", 2)]
    write(p, [*first, human("again", 3), assistant("More.", 4)])
    cut = len("".join(json.dumps(d) + "\n" for d in first).encode())
    found, sel = T._scan(p, SID, OWNER, 0, cut)
    assert said([it["m"] for g in found for it in g]) == [("user", "go"), ("assistant", "Done.")] and sel.hold == []
    found, sel = T._scan(p, SID, OWNER, 0, TR.complete_end(p))
    assert said([it["m"] for g in found for it in g]) == [("user", "go"), ("assistant", "Done."), ("user", "again")], "at the file's end the last one waits"


def test_a_reply_that_waits_for_its_hooks_keeps_the_turn_open_for_the_view(tmp_path, monkeypatch):
    p = tmp_path / "projects" / TR.project_slug("/w/demo") / f"{SID}.jsonl"
    p.parent.mkdir(parents=True)
    write(p, [human("go", 1), assistant("Done.", 2)])
    sess = S.Session(pid=1, session_id=SID, name="demo-chat", cwd="/w/demo", status="busy", tmux="")

    def ask(**page) -> dict:
        return T.answer(name="demo-chat", sess=sess, projects_dir=tmp_path / "projects", owner=OWNER, n=10, before=None, around=None, after=None,
                        host="", cache={}, **page)

    clock(monkeypatch, at(2, 1))
    d = ask()
    assert said(d["messages"]) == [("user", "go")] and d["busy"] is True and 0 < d["later"] <= T.ASK_AGAIN, "held: the page still shows the working state"
    assert T.is_open(p, SID, OWNER) is True
    clock(monkeypatch, at(2, T.BARE_WAIT + 1))
    d = ask()
    assert said(d["messages"]) == [("user", "go"), ("assistant", "Done.")] and d["busy"] is False and "later" not in d
    assert T.is_open(p, SID, OWNER) is False


def test_each_outcome_of_a_held_reply_is_logged_once_without_its_text(tmp_path, monkeypatch, caplog):
    import logging
    T._logged.clear()
    lines = [human("one", 1), assistant("Kept by summary.", 2), passed(2),
             human("two", 3), assistant("Refused text.", 4), *refusal(5),
             human("three", 6), assistant("Kept by a later message.", 7),
             human("four", 8), assistant("Kept by the wait.", 9)]
    clock(monkeypatch, at(9, T.HOOK_WAIT + 1))
    p = tmp_path / f"{SID}.jsonl"
    write(p, lines)
    with caplog.at_level(logging.INFO, logger="sala_web"):
        for _ in range(3):                                    # polls read the same lines again
            T.read_tail_page(p, SID, OWNER, 100)
    got = [r.getMessage() for r in caplog.records if r.name == "sala_web" and r.getMessage().startswith("chat thread ")]
    uuids = {text: next(d["uuid"] for d in lines if d["type"] == "assistant" and d["message"]["content"][0]["text"] == text)
             for text in ("Kept by summary.", "Refused text.", "Kept by a later message.", "Kept by the wait.")}

    def count(text: str, what: str) -> int:
        return sum(1 for g in got if uuids[text] in g and what in g)

    assert [count(t, "held;") for t in uuids] == [1, 1, 1, 1]
    assert count("Kept by summary.", "lifted by summary") == 1
    assert count("Refused text.", "dropped by refusal (Stop hook feedback)") == 1
    assert count("Kept by a later message.", "lifted by a later message") == 1
    assert count("Kept by the wait.", "lifted by wait expiry") == 1
    assert len(got) == 8, got
    assert all(SID[:8] in g and "chars)" in g for g in got)
    assert not any(t.rstrip(".") in g for g in got for t in uuids), "no text of a reply is logged"
    assert "11111111" in got[0] and SID not in got[0]


def test_a_log_line_that_cannot_be_made_never_fails_a_read(tmp_path, monkeypatch):
    T._logged.clear()
    odd = {"off": 0, "turn": 1, "m": {"uuid": "r-1", "ts": ts(2), "blocks": [{"kind": "text", "text": None}, {"kind": "text"}]}}
    clock(monkeypatch, at(2, 1))
    T._note(T.Selector(SID, OWNER), [odd, {"m": None}, {}], "held")      # a block with no text, and items that are no messages: nothing raises
    lines = [human("go", 1), assistant("Done.", 2), passed(2)]
    monkeypatch.setattr(T.log, "info", lambda *a, **k: (_ for _ in ()).throw(ValueError("the log is broken")))
    T._logged.clear()
    msgs, _ = thread(tmp_path, lines)
    assert said(msgs) == [("user", "go"), ("assistant", "Done.")], "the answer comes back whatever the log does"


def test_the_texts_never_decide_it(tmp_path):
    msgs, _ = thread(tmp_path, [human("go", 1), assistant("Same words.", 2), assistant("Same words.", 3), human("again", 4),
                                assistant("Same words.", 5), *refusal(6), assistant("Other words.", 7)])
    assert said(msgs) == [("user", "go"), ("assistant", "Same words."), ("assistant", "Same words."), ("user", "again"), ("assistant", "Other words.")]


def test_a_transcript_with_no_refusal_is_unchanged(tmp_path):
    msgs, _ = thread(tmp_path, [human("go", 1), assistant("One.", 2), assistant("Two.", 3), human("more", 4), assistant("Three.", 5)])
    assert said(msgs) == [("user", "go"), ("assistant", "One."), ("assistant", "Two."), ("user", "more"), ("assistant", "Three.")]


def test_the_same_thread_comes_in_pages_and_from_a_tail_read_with_appends(tmp_path, monkeypatch):
    lines = [human("go", 1), assistant("One.", 2), *refusal(3), assistant("Two.", 4)]
    p = tmp_path / f"{SID}.jsonl"
    write(p, lines)
    want = [("user", "go"), ("assistant", "Two.")]
    assert said(T.read_fwd(p, SID, OWNER, 0, 100)[0]) == want
    q = tmp_path / "grows.jsonl"
    write(q, lines[:-1])                                                    # before the later reply
    msgs, _, end, sel = T.read_tail_page(q, SID, OWNER, 100)
    assert said(msgs) == [("user", "go")], "the refused reply is never shown"
    write(q, lines)
    more, _ = T.read_from(q, sel, end)
    assert said(more) == [("assistant", "Two.")], "an append only adds, and nothing it adds takes anything back"
    assert said(T.read_tail_page(q, SID, OWNER, 100)[0]) == want


def test_it_holds_with_replies_1_too(tmp_path):
    p = tmp_path / f"{SID}.jsonl"
    write(p, [human("go", 1), assistant("One.", 2), *refusal(3), assistant("Two.", 4)])
    msgs, *_ = T.read_tail_page(p, SID, OWNER, 100, rest=True)
    assert said(msgs) == [("user", "go"), ("assistant", "Two.")]


def test_the_plain_session_view_still_shows_both_replies(tmp_path):
    p = tmp_path / f"{SID}.jsonl"
    write(p, [human("go", 1), assistant("One.", 2), *refusal(3), assistant("Two.", 4)])
    msgs, *_ = TR.read_tail_page(p, SID, 100)
    assert [t for r, t in said(msgs) if r == "assistant"] == ["One.", "Two."]


def test_the_end_of_a_long_transcript_is_read_without_the_rest(tmp_path, monkeypatch):
    for name, value in (("WINDOW_FIRST", 2000), ("STEP", 512), ("PAGE_BYTES", 6000)):
        monkeypatch.setattr(T, name, value)
    p = tmp_path / f"{SID}.jsonl"
    write(p, [x for _ in range(60) for x in scenario()])
    read: list[int] = []
    real = T.CK._lines
    monkeypatch.setattr(T.CK, "_lines", lambda path, start, end: (read.append(start), real(path, start, end))[1])
    msgs, cursor, _, _ = T.read_tail_page(p, SID, OWNER, 10_000)
    assert msgs and 0 < cursor and min(read) > p.stat().st_size * 3 // 4
    assert len(read) == len(set(read)), "no segment is read twice"


def test_a_stretch_that_shows_nothing_does_not_end_a_page_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "WINDOW_FIRST", 100)
    monkeypatch.setattr(T, "PAGE_BYTES", 200)
    p = tmp_path / f"{SID}.jsonl"
    write(p, [human("first", 1), assistant("One.", 1)] + [x for i in range(80) for x in (peer(PEER + f"{i}", 2), on_the_way("Filed.", 2), tool_result(2))])
    msgs, cursor, _, _ = T.read_tail_page(p, SID, OWNER, 5)
    assert said(msgs) == [("user", "first"), ("assistant", "One.")] and cursor == 0


@pytest.mark.parametrize("make", [scenario, endings_lines, commands_lines], ids=["scenario", "endings", "commands"])
@pytest.mark.parametrize("n", [1, 3, 10_000])
def test_a_tail_read_and_appends_equal_the_history_wherever_the_file_is_cut(tmp_path, monkeypatch, n, make):
    monkeypatch.setattr(T, "WINDOW_FIRST", 300)
    monkeypatch.setattr(T, "_now", lambda: 0.0)      # no reply's wait for its Stop hooks is over: only the file decides
    p = tmp_path / f"{SID}.jsonl"
    raw = [(json.dumps(d) + "\n").encode() for d in [*make(), passed(59)]]      # the last reply's hooks passed
    p.write_bytes(b"".join(raw))
    want = full(p)
    for k in range(len(raw) + 1):
        for torn in (b"", raw[k][: len(raw[k]) // 2] if k < len(raw) else b""):      # a line still being written is not read
            p.write_bytes(b"".join(raw[:k]) + torn)
            msgs, _, end, sel = T.read_tail_page(p, SID, OWNER, n)
            p.write_bytes(b"".join(raw))
            more, off = T.read_from(p, sel, end)
            got = msgs + more
            assert off == p.stat().st_size and got == want[len(want) - len(got):] and (n < 10_000 or got == want), (k, bool(torn))


@pytest.mark.parametrize("make, shown", [(scenario, THREAD), (endings_lines, ENDINGS_THREAD), (commands_lines, COMMANDS_THREAD)],
                         ids=["scenario", "endings", "commands"])
def test_appends_one_line_at_a_time_equal_the_history(tmp_path, monkeypatch, make, shown):
    monkeypatch.setattr(T, "_now", lambda: 0.0)      # no reply's wait for its Stop hooks is over: only the file decides
    p = tmp_path / f"{SID}.jsonl"
    p.write_bytes(b"")
    _, _, end, sel = T.read_tail_page(p, SID, OWNER, 10)
    got: list = []
    with p.open("ab") as f:
        for d in [*make(), passed(59)]:                  # the last reply's hooks passed
            f.write((json.dumps(d) + "\n").encode())
            f.flush()
            more, end = T.read_from(p, sel, end)
            got += more
    assert got == full(p) and said(got) == shown


@pytest.mark.parametrize("bad", ["x", "-1", "3", "999999999", ""])
def test_a_bad_cursor_is_refused(tmp_path, bad):
    p = tmp_path / f"{SID}.jsonl"
    write(p, scenario())
    for read in (T.read_before, T.read_after, T.read_around):
        with pytest.raises(TR.BadCursor):
            read(p, SID, OWNER, bad, 5)


def test_the_tail_page_is_read_again_only_when_the_file_changed(tmp_path, monkeypatch):
    p = tmp_path / f"{SID}.jsonl"
    write(p, [human("go", 1)])
    reads: list[int] = []
    real = T.read_tail_page
    monkeypatch.setattr(T, "read_tail_page", lambda *a: (reads.append(1), real(*a))[1])
    cache: dict = {}
    first = T.tail(p, SID, OWNER, 5, cache)
    assert T.tail(p, SID, OWNER, 5, cache) is first and len(reads) == 1 and first[3] is True
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(assistant("Done.", 2)) + "\n")
    msgs, _, end, open_ = T.tail(p, SID, OWNER, 5, cache)
    assert len(reads) == 2 and said(msgs) == [("user", "go"), ("assistant", "Done.")] and open_ is False and end == p.stat().st_size
    for n in range(20, 40):
        T.tail(p, SID, OWNER, n, cache)
    assert len(cache) <= T.CACHE_MAX


# ── the rest of a reply (replies=1) ──────────────────────────────────────────
ASK = [{"header": "Colour", "question": "Which colour?", "multiSelect": False,
        "options": [{"label": "Red", "description": "warm"}, {"label": "Blue", "description": "cool", "preview": "<b>swatch</b>"}]},
       {"header": "Size", "question": "Which size?", "multiSelect": True, "options": [{"label": "Small"}]}]
ASKED = [{"kind": "question", "header": "Colour", "question": "Which colour?",
          "options": [{"label": "Red", "description": "warm", "preview": ""}, {"label": "Blue", "description": "cool", "preview": "<b>swatch</b>"}]},
         {"kind": "question", "header": "Size", "question": "Which size?", "options": [{"label": "Small", "description": "", "preview": ""}],
          "multiSelect": True}]
OVERLOADED = "API Error: 529 Overloaded"


def call(name: str, inp: dict, minute: int = 0) -> dict:
    """An assistant line that holds one tool call, as a transcript writes each block of a reply."""
    d = assistant("", minute, stop="tool_use")
    d["message"]["content"] = [{"type": "tool_use", "id": f"call-{minute}", "name": name, "input": inp}]
    return d


def sent(*names: str, minute: int = 0) -> dict:
    return call("SendUserFile", {"files": [f"/w/demo/{n}" for n in names], "caption": "The drawings", "status": "normal"}, minute)


def asked(minute: int = 0, questions: object = ASK) -> dict:
    return call("AskUserQuestion", {"questions": questions}, minute)


def answered(answers: object, minute: int = 0, questions: object = ASK) -> dict:
    """The result line of an AskUserQuestion call that was answered."""
    return tool_result(minute) | {"toolUseResult": {"questions": questions, "answers": answers}}


def api_error(text: str = OVERLOADED, minute: int = 0) -> dict:
    d = assistant(text, minute, stop="stop_sequence")
    d["message"]["model"] = "<synthetic>"
    return d | {"isApiErrorMessage": True, "error": "server_error"}


def rest_lines() -> list[dict]:
    """One owner turn of each kind, a delivered turn that holds them all, and a turn after it."""
    return [
        human("draw it", 1), sent("a.png", "b.docx", "c.jpg", minute=1), tool_result(1), assistant("Drawn.", 2),
        human("pick one", 3), asked(3), tool_result(3), assistant("Picked.", 4),
        human("go", 5), api_error(minute=5),
        human("again", 6), *work(6), interrupt(6, tool=True),
        peer(PEER + "news", 7), sent("hidden.png", minute=7), asked(7), tool_result(7), api_error(minute=7), interrupt(7),
        assistant("[for Rowan] Filed.", 8),
        human("last", 9), assistant("Done.", 9),
    ]


def shape(msgs: list[dict]) -> list[tuple]:
    """(role, each block's kind and what it says) of each message."""
    word = {"text": "text", "file_image": "name", "file_sent": "name", "question": "question"}
    return [(m["role"], *[(b["kind"], b[word[b["kind"]]]) for b in m["blocks"]]) for m in msgs]


def rest(tmp_path, lines: list[dict]):
    p = tmp_path / f"{SID}.jsonl"
    write(p, lines)
    msgs, _, _, sel = T.read_tail_page(p, SID, OWNER, 10_000, True)
    return msgs, sel


def test_the_rest_of_a_reply_shows_in_the_owners_turns_and_only_when_asked_for(tmp_path):
    lines = rest_lines()
    msgs, sel = rest(tmp_path, lines)
    assert shape(msgs) == [
        ("user", ("text", "draw it")),
        ("assistant", ("file_image", "a.png"), ("file_image", "c.jpg"), ("file_sent", "b.docx")),
        ("assistant", ("text", "Drawn.")),
        ("user", ("text", "pick one")),
        ("assistant", ("question", "Which colour?"), ("question", "Which size?")),
        ("assistant", ("text", "Picked.")),
        ("user", ("text", "go")),
        ("assistant", ("text", OVERLOADED)),
        ("user", ("text", "again")),
        ("user", ("text", "[Request interrupted by user for tool use]")),
        ("assistant", ("text", "Filed.")),
        ("user", ("text", "last")),
        ("assistant", ("text", "Done.")),
    ]
    assert [m.get("interrupt", False) for m in msgs] == [False] * 9 + [True] + [False] * 3 and sel.open is False
    images = msgs[1]["blocks"][:2]
    assert msgs[1]["blocks"][2] == {"kind": "file_sent", "name": "b.docx", "caption": ""}, "the call's caption stands on its images"
    assert [b["caption"] for b in images] == ["The drawings", ""]
    assert images[0]["url"].startswith(f"api/file-image/{SID}/{msgs[1]['uuid']}/0/0") and images[1]["url"].endswith("/0/2")
    assert msgs[4]["blocks"] == ASKED
    assert "/w/demo" not in json.dumps(msgs) and "tool_use" not in json.dumps(msgs) and "hidden.png" not in json.dumps(msgs)
    plain, _ = thread(tmp_path, lines)
    assert said(plain) == [("user", "draw it"), ("assistant", "Drawn."), ("user", "pick one"), ("assistant", "Picked."), ("user", "go"), ("user", "again"),
                           ("assistant", "Filed."), ("user", "last"), ("assistant", "Done.")]
    assert plain == [m for m in msgs if not m.get("interrupt") and all(b["kind"] == "text" for b in m["blocks"]) and m["blocks"][0]["text"] != OVERLOADED]


@pytest.mark.parametrize("line", [
    api_error("No response requested.") | {"isApiErrorMessage": False},
    {k: v for k, v in api_error().items() if k != "isApiErrorMessage"},
    sent("a.png") | {"isSidechain": True},
    asked() | {"isSidechain": True},
    api_error() | {"isSidechain": True},
    sent("a.png") | {"isMeta": True},
    sent("report.docx") | {"isSidechain": True},
    call("SendUserFile", {"files": [5, "", {"name": "no path"}]}),
    call("Bash", {"command": "ls", "files": ["/w/demo/a.png"], "questions": ASK}),
    call("SendUserFile", {"files": "a.png"}),
    asked(questions="Which colour?"),
    asked(questions=[None, "x", {"header": "No question", "options": []}, {"question": 7}]),
    call("AskUserQuestion", None),
], ids=["synthetic", "synthetic-unmarked", "sidechain-sent", "sidechain-asked", "sidechain-error", "meta", "sidechain-file", "no-path",
        "another-tool", "files-not-a-list", "questions-not-a-list", "no-question", "no-input"])
def test_what_is_none_of_the_rest_stays_out(tmp_path, line):
    msgs, _ = rest(tmp_path, [human("go", 1), line])
    assert said(msgs) == [("user", "go")]


def test_a_question_with_odd_options_keeps_the_ones_it_can_number(tmp_path):
    msgs, _ = rest(tmp_path, [human("go", 1), asked(1, [{"question": "Ready?", "options": "yes"}, {"question": "Sure?", "options": [{"label": 5}]}])])
    assert [b["options"] for b in msgs[1]["blocks"]] == [[], [{"label": "", "description": "", "preview": ""}]]


def test_a_sent_file_that_is_no_image_shows_its_name_and_the_calls_caption_once(tmp_path):
    long = "n" * 200 + ".csv"
    files = ["/w/demo/report.docx", {"path": "C:\\w\\demo\\sheet.xlsx"}, "/w/demo/" + long]
    msgs, _ = rest(tmp_path, [human("go", 1), call("SendUserFile", {"files": files, "caption": "The\n  figures " + "c" * 400, "status": "normal"}, 1)])
    caption = ("The figures " + "c" * 400)[:300]
    assert msgs[1]["blocks"] == [{"kind": "file_sent", "name": "report.docx", "caption": caption},
                                 {"kind": "file_sent", "name": "sheet.xlsx", "caption": ""},
                                 {"kind": "file_sent", "name": long[:120], "caption": ""}]


def test_the_answers_to_a_question_show_on_the_owners_side_in_the_order_asked(tmp_path):
    lines = [human("pick one", 1), asked(1), answered({"Which size?": ["Small", "Large"], "Which colour?": "Blue"}, 1), assistant("Picked.", 2)]
    msgs, sel = rest(tmp_path, lines)
    assert msgs[2] == {"uuid": lines[2]["uuid"], "role": "user", "ts": lines[2]["timestamp"], "answer": True,
                       "blocks": [{"kind": "answer", "answers": [{"question": "Which colour?", "answer": "Blue"},
                                                                 {"question": "Which size?", "answer": "Small, Large"}]}]}
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"] and sel.open is False
    assert said(thread(tmp_path, lines)[0]) == [("user", "pick one"), ("assistant", "Picked.")]


@pytest.mark.parametrize("line", [
    tool_result(1) | {"toolUseResult": "User rejected tool use"},
    answered({}, 1),
    answered({"Which colour?": "  ", "Which size?": 4}, 1),
    answered({"Something else?": "Blue"}, 1),
    answered(["Blue"], 1),
    answered({"Which colour?": "Blue"}, 1, questions="Which colour?"),
    answered({"Which colour?": "Blue"}, 1) | {"isSidechain": True},
    answered({"Which colour?": "Blue"}, 1) | {"isMeta": True},
    answered({"Which colour?": "Blue"}, 1) | {"isVisibleInTranscriptOnly": True},
], ids=["cancelled", "none", "blank", "another-question", "answers-not-a-table", "questions-not-a-list", "sidechain", "meta", "transcript-only"])
def test_a_result_with_no_answer_to_show_stays_out(tmp_path, line):
    msgs, _ = rest(tmp_path, [human("go", 1), asked(1), line])
    assert [m["role"] for m in msgs] == ["user", "assistant"]


def test_the_output_of_the_owners_commands_shows_only_with_the_rest_of_the_replies(tmp_path):
    lines = [human("go", 1), assistant("Done.", 2), *banged("ls demo", 3, "a.txt"), assistant("One file.", 4), *local("/model", 5)]
    msgs, _ = rest(tmp_path, lines)
    assert [(m["role"], m["blocks"][0]["kind"], m["blocks"][0]["text"], m.get("output", False)) for m in msgs] == [
        ("user", "text", "go", False), ("assistant", "text", "Done.", False), ("user", "command", "! ls demo", False),
        ("user", "bang_output", "a.txt", True), ("assistant", "text", "One file.", False), ("user", "command", "/model", False),
        ("user", "notice", "done", True)]
    assert msgs[3] == TR.parse_line(lines[3], SID) | {"output": True}, "drawn as the session's page draws it"
    assert said(thread(tmp_path, lines)[0]) == [("user", "go"), ("assistant", "Done."), ("user", "! ls demo"), ("assistant", "One file."), ("user", "/model")]


@pytest.mark.parametrize("lines, shown", [
    ([bang_result("stray", 1)], []),
    ([command_output("stray", 1)], []),
    ([slash("/odd", "", 1), peer(PEER + "news", 1), command_output("late", 1)], ["command"]),
    ([slash("/status", "", 1), system_output("fine", 1)], ["command"]),
    ([*banged("ls", 1, "a"), bang_result("again", 1)], ["command", "bang_output"]),
], ids=["bang-without-command", "slash-without-command", "after-another-message", "system-line", "a-second-record"])
def test_output_that_is_no_command_of_the_owners_stays_out(tmp_path, lines, shown):
    assert [b["kind"] for m in rest(tmp_path, lines)[0] for b in m["blocks"]] == shown


@pytest.mark.parametrize("lines", [
    [sent("a.png"), asked(), api_error()],
    [peer(PEER + "news", 1), sent("a.png", "b.docx", minute=1), asked(1), answered({"Which colour?": "Blue"}, 1), api_error(minute=1), interrupt(1)],
    [human("<!-- sala --> wake up", 1), sent("a.png", minute=1), api_error(minute=1)],
], ids=["no-turn", "another-session", "sala"])
def test_the_rest_of_a_turn_the_owner_did_not_start_stays_back(tmp_path, lines):
    assert rest(tmp_path, lines)[0] == []


def test_an_interrupt_after_the_reply_shows_nothing(tmp_path):
    assert said(rest(tmp_path, [human("go", 1), assistant("Done.", 2), interrupt(3)])[0]) == [("user", "go"), ("assistant", "Done.")]


@pytest.mark.parametrize("lines", [
    [human("go", 1), sent("a.png", minute=1)],
    [human("go", 1), asked(1)],
    [human("go", 1), api_error(minute=1)],
    [human("go", 1), interrupt(1)],
    [human("go", 1), interrupt(1), asked(2)],
    [peer(PEER + "news", 1), sent("a.png", minute=1)],
    [human("go", 1), assistant("Done.", 2), api_error(minute=3)],
    [human("go", 1), asked(1), answered({"Which colour?": "Blue"}, 1)],
    banged("ls", 1),
    [human("go", 1), *banged("ls", 2)],
    local("/model", 1),
], ids=["sent", "asked", "api-error", "interrupt", "work-again", "delivered", "closed", "answered", "bang", "bang-in-their-turn", "command"])
def test_the_rest_of_a_reply_changes_no_turn(tmp_path, lines):
    p = tmp_path / f"{SID}.jsonl"
    write(p, lines)
    states = [(s.open, s.by, s.turn, s.stopped) for s in (T._scan(p, SID, OWNER, 0, TR.complete_end(p), flag)[1] for flag in (False, True))]
    assert states[0] == states[1], states


@pytest.mark.parametrize("n", [1, 3, 500])
def test_pages_and_appends_with_the_rest_of_the_replies_are_the_whole_read(tmp_path, sizes, n):
    p = tmp_path / f"{SID}.jsonl"
    answers = [human("pick", 50), asked(50), answered({"Which colour?": "Blue"}, 50), assistant("Picked.", 50)]
    raw = [(json.dumps(d) + "\n").encode() for d in rest_lines() + endings_lines() + commands_lines() + answers + rest_lines()]
    p.write_bytes(b"".join(raw))
    want = [it["m"] for g in T._scan(p, SID, OWNER, 0, TR.complete_end(p), True)[0] for it in g]
    got, cursor, _, _ = T.read_tail_page(p, SID, OWNER, n, True)
    while cursor:
        older, cursor, _ = T.read_before(p, SID, OWNER, cursor, n, True)
        got = older + got
    assert got == want
    got, cursor, at_end = [], 0, False
    while not at_end:
        more, cursor, at_end = T.read_after(p, SID, OWNER, cursor, n, True)
        got += more
    assert got == want
    around = T.read_around(p, SID, OWNER, len(b"".join(raw[:len(raw) // 2])), n, True)["messages"]
    assert around and any(want[i:i + len(around)] == around for i in range(len(want)))
    for k in range(0, len(raw) + 1, 3):
        p.write_bytes(b"".join(raw[:k]))
        msgs, _, end, sel = T.read_tail_page(p, SID, OWNER, n, True)
        p.write_bytes(b"".join(raw))
        both = msgs + T.read_from(p, sel, end)[0]
        assert both == want[len(want) - len(both):], k


def test_the_route_adds_the_rest_of_the_replies_for_replies_1_alone(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    write(transcript_file(served), rest_lines())
    base = served["url"] + "/api/chat/thread"
    plain = get(base)[2]
    full_ = get(base + "?replies=1")[2]
    assert list(full_) == list(plain) and len(full_["messages"]) == 13 and len(plain["messages"]) == 9
    assert get(base)[2] == plain and get(base + "?replies=1")[2] == full_, "each is cached apart from the other"
    for query in ("?replies=0", "?replies=", "?replies=yes"):
        assert get(base + query)[2] == plain, query
    for query in ("?after=0&n=500", f"?before={full_['offset']}&n=500", "?around=0&n=500"):
        assert len(get(f"{base}{query}&replies=1")[2]["messages"]) == 13, query
        assert len(get(base + query)[2]["messages"]) == 9, query


# ── the route ────────────────────────────────────────────────────────────────
def get(url: str) -> tuple[int, dict, dict]:
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status, dict(r.headers), json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read()
        return e.code, dict(e.headers), json.loads(body) if body.startswith(b"{") else {}


def test_with_no_chat_session_set_the_answer_is_the_empty_one(served, monkeypatch):
    monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    write(transcript_file(served), scenario())
    status, headers, d = get(served["url"] + "/api/chat/thread")
    assert status == 200 and d == {"configured": False} and headers["cache-control"] == "no-store"
    assert get(served["url"] + "/api/chat")[2] == d


def test_the_chat_session_gets_its_thread_with_the_cards_of_its_replies(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    path = transcript_file(served)
    lines = scenario() + [human("the plan?", 50), assistant(f"Here: [the plan]({ART})", 51)]
    write(path, lines)
    status, headers, d = get(served["url"] + "/api/chat/thread")
    assert status == 200 and headers["cache-control"] == "no-store"
    assert list(d) == ["session", "messages", "offset", "before", "start", "busy", "cards"]
    assert d["session"] == NAME and d["offset"] == path.stat().st_size and d["before"] == 0 and d["start"] is True and d["busy"] is False
    assert said(d["messages"]) == THREAD + [("user", "the plan?"), ("assistant", f"Here: [the plan]({ART})")]
    last = d["messages"][-1]
    assert last["cards"] == [{"kind": "artifact", "url": ART, "title": "the plan"}]
    assert d["cards"] == {last["uuid"]: last["cards"]}
    text = json.dumps(d)
    assert "Checking." not in text and "tool_result" not in text and "weighing the dates" not in text and "demo-other" not in text
    assert get(served["url"] + "/api/chat/thread")[2] == d, "a cached page answers the same"


def test_the_cards_follow_the_host_of_each_request_and_leave_the_cached_page_alone(tmp_path):
    p = tmp_path / "projects" / TR.project_slug("/w/demo") / f"{SID}.jsonl"
    p.parent.mkdir(parents=True)
    write(p, [human("page?", 1), assistant("https://here.example.test/mockup/4", 2)])
    sess = S.Session(pid=1, session_id=SID, name="demo-chat", cwd="/w/demo", status="idle", tmux="")
    cache: dict = {}

    def ask(host: str) -> dict:
        return T.answer(name="demo-chat", sess=sess, projects_dir=tmp_path / "projects", owner=OWNER, n=10, before=None, around=None, after=None,
                        host=host, cache=cache)

    assert [c["url"] for c in ask("here.example.test")["messages"][1]["cards"]]
    other = ask("other.example.test")
    assert other["cards"] == {} and "cards" not in other["messages"][1]
    assert all("cards" not in m for m in next(iter(cache.values()))[1][0])


def test_older_newer_and_around_pages_carry_the_transcript_routes_keys(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    write(transcript_file(served), scenario())
    base = served["url"] + "/api/chat/thread"
    tail = get(base + "?n=3")[2]
    assert tail["start"] is False and said(tail["messages"]) == THREAD[-len(tail["messages"]):]
    older = get(f"{base}?before={tail['before']}&n=500")[2]
    assert list(older) == ["session", "messages", "before", "start", "busy", "cards"] and older["start"] is True
    assert said(older["messages"] + tail["messages"]) == THREAD
    newer = get(f"{base}?after=0&n=500")[2]
    assert list(newer) == ["session", "messages", "after", "end", "busy", "cards"] and newer["end"] is True and said(newer["messages"]) == THREAD
    around = get(f"{base}?around={tail['before']}&n=4")[2]
    assert list(around) == ["session", "messages", "before", "start", "after", "end", "busy", "cards"] and around["messages"]


@pytest.mark.parametrize("query", ["n=x", "before=1", "after=x", "around=99999999", "before=0&after=0", "around=0&before=0"])
def test_a_bad_query_is_a_400(served, monkeypatch, query):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    write(transcript_file(served), scenario())
    status, _, d = get(f"{served['url']}/api/chat/thread?{query}")
    assert status == 400 and d["error"]


def test_no_other_session_is_ever_served_here(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-chat")          # configured and not running; the live session is another one
    write(transcript_file(served), scenario())
    base = served["url"] + "/api/chat/thread"
    for query in ("", f"?session={NAME}", f"?pid={os.getpid()}", f"?name={NAME}&n=5"):
        status, _, d = get(base + query)
        assert status == 200 and d == {"session": "demo-chat", "messages": [], "offset": 0, "before": 0, "start": True, "busy": False, "cards": {}}
    for url in (f"{base}/{os.getpid()}", f"{base}/{NAME}"):
        assert get(url)[0] == 404


@pytest.mark.parametrize("served", [{"status": "busy"}, {"status": "waiting"}, {"status": "idle"}], indirect=True, ids=["busy", "waiting", "idle"])
def test_busy_is_an_open_turn_of_a_working_session(served, monkeypatch, request):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    path = transcript_file(served)
    working = request.node.callspec.id != "idle"
    base = served["url"] + "/api/chat/thread"
    write(path, [human("go", 1)])
    assert get(base)[2]["busy"] is working and get(base + "?after=0")[2]["busy"] is working
    write(path, [human("go", 1), assistant("Done.", 2)])
    assert get(base)[2]["busy"] is False and get(base + "?after=0")[2]["busy"] is False


def test_a_sleeping_chat_session_is_read_from_its_file_and_not_woken(tmp_path, monkeypatch, wake):
    monkeypatch.setattr(S, "live_tmux_names", lambda: {})
    monkeypatch.setenv("SALA_CHAT_SESSION", SLEEPER)
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    wake.sleeper()
    settings = settings_for(tmp_path, wake)
    p = settings.claude_dir / "projects" / TR.project_slug("/w/work-a") / f"{SLEEP_UUID}.jsonl"
    p.parent.mkdir(parents=True)
    write(p, [human("before you sleep", 1), assistant("Good night.", 2)])
    d = TestClient(create_app(settings)).get("/api/chat/thread").json()
    assert d["session"] == SLEEPER and d["busy"] is False
    assert said(d["messages"]) == [("user", "before you sleep"), ("assistant", "Good night.")]
    assert wake.records() == []


# ── every reply of the session shows, whatever started the turn ──────────────
STARTERS = {
    "a task notification": lambda m: task(m),
    "a peer message": lambda m: peer(PEER + "The slides are drawn.", m),
    "a message of another session": lambda m: peer(PEER.replace("demo-other", "stackshot") + "demo#7 changed.", m),
    "a queued peer message": lambda m: queued_peer("Another thing.", m),
    "a line sala typed": lambda m: human("<!-- sala --> wake up", m),
}


@pytest.mark.parametrize("name", list(STARTERS))
def test_a_plain_reply_of_a_turn_something_else_started_shows_in_the_chat(tmp_path, name):
    reply = "Noted. I filed it and changed nothing else, so there is nothing to decide."
    msgs, sel = thread(tmp_path, [human("Draw slide 1", 1), assistant("Drawn.", 1), passed(1), STARTERS[name](2), assistant(reply, 2), passed(2)])
    assert said(msgs) == [("user", "Draw slide 1"), ("assistant", "Drawn."), ("assistant", reply)] and sel.open is False


def test_a_queued_command_joined_to_the_owners_turn_shows_its_reply_in_order(tmp_path):
    lines = [human("Draw slide 4", 1), assistant("On it.", 1, stop="tool_use", tool=True), tool_result(1), queued_peer("The build is green.", 2), assistant("Slide 4 is drawn; the build is green.", 3), passed(3)]
    assert said(thread(tmp_path, lines)[0]) == [("user", "Draw slide 4"), ("assistant", "On it."), ("assistant", "Slide 4 is drawn; the build is green.")]


def test_four_replies_in_order_a_task_turn_three_peer_turns_then_the_owners_turn(tmp_path):
    lines = [task(1), assistant("The job finished.", 1), passed(1),
             peer(PEER + "one", 2), assistant("Got one.", 2), passed(2),
             peer(PEER + "two", 3), assistant("Got two.", 3), passed(3),
             peer(PEER + "three", 4), assistant("Got three.", 4), passed(4),
             human("What did I miss?", 5), assistant("Four things, listed above.", 5), passed(5)]
    assert said(thread(tmp_path, lines)[0]) == [("assistant", "The job finished."), ("assistant", "Got one."), ("assistant", "Got two."), ("assistant", "Got three."),
                                                ("user", "What did I miss?"), ("assistant", "Four things, listed above.")]


def test_an_unfinished_reply_of_a_peer_turn_is_held_and_one_without_its_hooks_waits_for_them(tmp_path, monkeypatch):
    clock(monkeypatch, at(2, T.BARE_WAIT - 1))
    msgs, sel = thread(tmp_path, [peer(PEER + "news", 1), assistant("Half a thou", 2, stop=None)])
    assert msgs == [], "no stop reason yet: the reply is still being written"
    msgs, sel = thread(tmp_path, [peer(PEER + "news", 1), assistant("Noted.", 2)])
    assert msgs == [] and sel.due() == at(2, T.BARE_WAIT), "the Stop hooks have not passed yet: the same hold as any reply"
    clock(monkeypatch, at(2, T.BARE_WAIT + 1))
    assert said(thread(tmp_path, [peer(PEER + "news", 1), assistant("Noted.", 2)])[0]) == [("assistant", "Noted.")]
    msgs, _ = thread(tmp_path, [peer(PEER + "news", 1), assistant("Noted.", 2), *refusal(2), assistant("Noted, and the line is added.", 3), passed(3)])
    assert said(msgs) == [("assistant", "Noted, and the line is added.")], "a reply a Stop hook refused never shows"


# ── one test for each kind of starter that is not the owner's own message ────
def task_notice_real(minute: int, task_id: str = "bg-7") -> dict:
    """A subagent's or background job's notice in the shape Claude Code writes it (neutral names): a user line with origin task-notification."""
    body = (f"<task-notification>\n<task-id>{task_id}</task-id>\n<tool-use-id>toolu_demo_{task_id}</tool-use-id>\n<output-file>/tmp/demo/{task_id}.output</output-file>\n"
            "<status>completed</status>\n<summary>Agent \"review the draft\" completed</summary>\n<result>The draft reads well; two typos fixed.</result>\n</task-notification>")
    return {"type": "user", "uuid": f"tn-{minute}-{task_id}", "timestamp": ts(minute), "origin": {"kind": "task-notification"}, "message": {"role": "user", "content": body}}


def task_notice_queued(minute: int) -> dict:
    """The same notice, queued while the session worked: a queued_command attachment."""
    return {"type": "attachment", "uuid": f"tq-{minute}", "timestamp": ts(minute),
            "attachment": {"type": "queued_command", "prompt": task_notice_real(minute)["message"]["content"], "origin": {"kind": "task-notification"}, "commandMode": "task-notification"}}


def plugin_turn(text: str, minute: int) -> dict:
    """A turn a hook or a plugin starts (a scheduled check, a folder-watch hook): origin plugin, meta."""
    return {"type": "user", "uuid": f"plug-{minute}", "timestamp": ts(minute), "isMeta": True, "origin": {"kind": "plugin"}, "message": {"role": "user", "content": text}}


TURN_STARTERS = {
    "a task notification": [task_notice_real(2)],
    "a queued task notification": [task_notice_queued(2)],
    "a peer message": [peer(PEER + "The slides are drawn.", 2)],
    "a scheduled turn of a plugin": [plugin_turn("Scheduled check: the nightly sweep is due. Run it and report.", 2)],
    "a hook's message with no origin": [meta("A folder-watch hook says: the notes folder changed since yesterday.", 2)],
    "a line sala typed": [human("<!-- sala --> check the inbox", 2)],
}


@pytest.mark.parametrize("name", list(TURN_STARTERS))
def test_the_reply_of_each_kind_of_turn_the_owner_did_not_start_shows_in_order_with_the_others(tmp_path, name):
    lines = [human("Draw slide 1", 1), assistant("Slide 1 is drawn.", 1), passed(1), *TURN_STARTERS[name], assistant("Filed, nothing for you to decide.", 3), passed(3),
             human("And slide 2?", 4), assistant("Slide 2 is drawn.", 4), passed(4)]
    assert said(thread(tmp_path, lines)[0]) == [("user", "Draw slide 1"), ("assistant", "Slide 1 is drawn."), ("assistant", "Filed, nothing for you to decide."),
                                                ("user", "And slide 2?"), ("assistant", "Slide 2 is drawn.")]


def test_the_reply_to_a_ready_tap_shows_it_is_the_owners_own_turn(tmp_path):
    tap = "[ready-tap] 09:05 KST ready · the draft\nAnswer now from live state, with every time relative to now."
    lines = [task_notice_real(1), assistant("The draft is reviewed.", 1), passed(1), human(tap, 2), assistant("The draft is reviewed: two typos fixed, nothing else.", 3), passed(3)]
    assert said(thread(tmp_path, lines)[0]) == [("assistant", "The draft is reviewed."), ("user", tap), ("assistant", "The draft is reviewed: two typos fixed, nothing else.")]
