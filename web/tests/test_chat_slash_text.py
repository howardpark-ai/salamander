"""A message of the chat page to the cos front agent that begins with "/" reaches it as words and runs nothing.

Claude Code reads a prompt that begins "/" (whitespace before it too) as a command, and drops one it does not know
with only a warning line, so the message never shows in the transcript. The chat session's text is therefore typed
with an invisible mark in front, which no reader of the transcript shows. Every other session is typed as it always
was. The other signs, and later lines, are in test_chat_sign_lines.py. All words here are invented."""

from __future__ import annotations

import time

import pytest

from helpers_outbox_send import NAME, SID, append, env, iso, settled, transcript, until, user_line  # noqa: F401
from sala_web import chatstore as CS
from sala_web import chatturns as CT
from sala_web import outbox as OB
from sala_web import search as SR
from sala_web import transcript as TR

MARK = chr(0x2800)      # what the pane is given before a "/": blank on screen, and not whitespace to the CLI


@pytest.fixture
def chat(env, monkeypatch):
    """The pane's session is the chat session."""
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    return env


def now() -> int:
    return int(time.time() * 1000)


def state_of(env, text: str) -> list[str]:
    return [m["state"] for m in env.msgs() if m["text"] == text and m["state"] != "withdrawn"]


def queued_line(text: str) -> dict:
    """The transcript's line for a message queued while a turn ran, as the CLI writes it when it reads it."""
    return {"type": "attachment", "uuid": "00000000-0000-4000-8000-0000000000aa", "timestamp": iso(now()),
            "sessionId": SID, "attachment": {"type": "queued_command", "prompt": text, "origin": {"kind": "human"},
                                             "commandMode": "prompt"}}


def refusal(name: str) -> dict:
    """The line Claude Code 2.1.358 writes for a command it does not know; it writes no user line."""
    return {"type": "system", "subtype": "informational", "level": "warning",
            "content": f"Unknown command: {name}",
            "timestamp": iso(now()), "uuid": "00000000-0000-4000-8000-0000000000bb", "sessionId": SID}


@pytest.mark.parametrize("busy", [False, True], ids=["idle", "busy"])
@pytest.mark.parametrize("text", ["/clear", "/demo-skill now", "  /demo alpha", "\n/demo beta",
                                  "/demo gamma\nsecond line"])
def test_the_chat_sessions_slash_message_is_typed_with_the_mark_and_shown_without_it(chat, text, busy):
    chat.pane.busy = busy
    assert chat.post(text).status_code == 200
    assert until(lambda: chat.pane.submitted), chat.states()
    # the mark stands on the line that opens with the sign
    assert chat.pane.submitted == ["\n" + MARK + text[1:] if text.startswith("\n") else MARK + text]
    assert [m["text"] for m in chat.msgs()] in ([text], [text.strip()])


@pytest.mark.parametrize("code", [0x200B, 0xFEFF, 0x2060, 0x01], ids=["zero-width", "bom", "joiner", "control"])
def test_a_slash_behind_what_the_input_box_drops_is_marked_delivered_and_refused(chat, code):
    text = chr(code) + "/demo hidden"
    assert chat.post(text).status_code == 200
    assert until(lambda: chat.pane.submitted), chat.states()
    assert chat.pane.submitted == [MARK + "/demo hidden"]
    assert OB.norm_text(text) == OB.norm_text(MARK + "/demo hidden") == "/demo hidden"
    assert until(lambda: [m["state"] for m in chat.msgs()] == ["queued"]), chat.states()
    append(transcript(chat), [refusal("/demo")])
    assert until(lambda: [m["state"] for m in chat.msgs()] == ["failed"]), chat.states()


def test_a_direct_send_to_the_chat_session_is_marked_too(chat):
    r = chat.client.post(f"/api/s/{chat.pid}/send", json={"text": "/demo direct"})
    assert r.status_code == 200, r.text
    assert chat.pane.submitted == [MARK + "/demo direct"]


@pytest.mark.parametrize("text", ["/rename demo-b", "/model haiku"])
def test_another_sessions_slash_message_is_typed_as_it_is(env, monkeypatch, text):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-front")
    env.post(text)
    assert until(lambda: env.pane.submitted), env.states()
    assert env.pane.submitted == [text]


@pytest.mark.parametrize("text", ["plain words !demo", "plain words /demo"])
def test_a_sign_further_in_a_line_is_typed_as_it_is(chat, text):
    r = chat.client.post(f"/api/s/{chat.pid}/send", json={"text": text})
    assert r.status_code == 200, r.text
    assert chat.pane.submitted == [text]


@pytest.mark.parametrize("line", [lambda t: user_line(t, now(), "00000000-0000-4000-8000-0000000000cc"), queued_line],
                         ids=["user-line", "queued-command"])
def test_the_marked_line_in_the_transcript_delivers_the_message(chat, line):
    chat.post("/demo delivered")
    assert until(lambda: state_of(chat, "/demo delivered") == ["queued"]), chat.states()
    append(transcript(chat), [line(MARK + "/demo delivered")])
    assert until(lambda: state_of(chat, "/demo delivered") in (["delivered"], [])), chat.states()


def test_a_message_the_cli_refused_is_failed_and_can_be_sent_again(chat):
    chat.post("/demo refused")
    assert until(lambda: state_of(chat, "/demo refused") == ["queued"]), chat.states()
    append(transcript(chat), [refusal("/demo")])
    assert until(lambda: state_of(chat, "/demo refused") == ["failed"]), chat.states()
    failed = chat.msgs()[0]
    assert failed["why"] == "unknownCommand"
    # the page's Retry: the failed one is withdrawn and posted again
    assert chat.client.post(f"/api/outbox/{NAME}/{failed['id']}/cancel").status_code == 200
    chat.post("/demo refused")
    assert until(lambda: len(chat.pane.submitted) == 2), chat.states()
    assert until(lambda: state_of(chat, "/demo refused") == ["queued"]), chat.states()
    settled(chat)
    assert state_of(chat, "/demo refused") == ["queued"], "the refusal of the first try is not the second try's"


def test_a_refusal_line_in_another_session_fails_nothing(env, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-front")
    env.post("/demo kept")
    assert until(lambda: state_of(env, "/demo kept") == ["queued"]), env.states()
    append(transcript(env), [refusal("/demo")])
    settled(env)
    assert state_of(env, "/demo kept") == ["queued"]


def test_a_refusal_of_another_command_fails_nothing(chat):
    chat.post("/demo kept")
    assert until(lambda: state_of(chat, "/demo kept") == ["queued"]), chat.states()
    append(transcript(chat), [refusal("/other")])
    settled(chat)
    assert state_of(chat, "/demo kept") == ["queued"]


def test_a_queued_slash_message_is_taken_back_out_of_the_pane(chat):
    chat.pane.busy = True
    chat.post("/demo take back")
    assert until(lambda: state_of(chat, "/demo take back") == ["queued"]), chat.states()
    r = chat.client.post(f"/api/outbox/{NAME}/{chat.msgs()[0]['id']}/cancel")
    assert r.status_code == 200, r.text
    assert chat.pane.draft == "" and chat.pane.queue == []


def test_no_reader_of_the_transcript_shows_the_mark(tmp_path):
    said = user_line(MARK + "/clear", now(), "00000000-0000-4000-8000-0000000000dd")
    said["origin"] = {"kind": "human"}
    later = queued_line("  " + MARK + "/compact keep the notes")
    folded = user_line(f'<pasted_content id="c7ce">\n{MARK}/demo long\n</pasted_content id="c7ce">', now(),
                       "00000000-0000-4000-8000-0000000000ee")
    for d, want in ((said, "/clear"), (later, "/compact keep the notes")):
        assert CT.classify_user(d)["text"] == want
        assert [b["text"] for b in TR.parse_line(d, SID)["blocks"]] == [want]
        assert not CS._is_command(d, want), "a chat message is a message, not a command the CLI took"
    assert [t for _k, _l, t in SR.entries(said)] == ["/clear"]
    for d in (said, later, folded):
        assert MARK not in str(TR.parse_line(d, SID)) and MARK not in str(CT.classify_user(d))
    assert OB.norm_text(MARK + "/clear") == "/clear"


def test_a_blank_braille_character_of_the_owners_own_is_kept():
    assert OB.norm_text(f"a{MARK}b {MARK} c") == f"a{MARK}b {MARK} c"


def test_the_prompt_hook_claims_the_web_line_of_a_marked_message(tmp_path):
    CS.write_input(tmp_path, NAME, "/demo claimed", "web", ts_ms=now())
    CS.write_input(tmp_path, NAME, MARK + "/demo claimed", "hook-prompt", ts_ms=now())
    said = [r for r in CS.lines(tmp_path, NAME) if r["from"] == "user"]
    assert [(r["src"], r["body"]) for r in said] == [("web", "/demo claimed")]
