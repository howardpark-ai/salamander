"""A line of the chat page that opens with "!", "/", "#" or "&" is words to the chat session and runs nothing: it is
typed behind slashesc's mark, on every such line, and read back as it was typed. Any other session takes it as it
always did. All words here are invented."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from helpers_outbox_send import NAME, env, until  # noqa: F401  (env is a fixture)
from sala_web import outbox as OB
from sala_web import peer_guard as PG
from sala_web import slashesc
from sala_web import tmuxio as T
from sala_web import transcript as TR

MARK = chr(0x2800)
SID = "11111111-2222-3333-4444-555555555555"
SIGNS = ("!", "/", "#", "&")
SHAPES = ("  {}demo", "{}demo alpha\nmore words", "some words\n  {}demo beta\nlast words",     # start, later line
          "{}", "some words {} demo gamma")                                                     # alone, in the middle
TEXTS = [shape.format(sign) for sign in SIGNS for shape in SHAPES]


def marked(text: str) -> str:
    return "\n".join(MARK + line if line.lstrip().startswith(SIGNS) else line for line in text.split("\n"))


def taken_as_commands(prompts: list[str]) -> list[str]:
    """The prompts Claude Code would run rather than read: those that begin with a sign, blanks aside. It judges the
    start of a prompt alone (seen on 2.1.358)."""
    return [p for p in prompts if p.lstrip().startswith(SIGNS)]


@pytest.fixture
def chat(env, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    return env


@pytest.mark.parametrize("text", TEXTS)
def test_the_marked_text_passes_the_guard_and_reads_back_word_for_word(text):
    typed = slashesc.escape(text)
    assert typed == marked(text)
    assert PG.typed_refused(typed) is None
    assert slashesc.unescape(typed) == text
    assert slashesc.escape(typed) == typed
    assert OB.norm_text(typed) == OB.norm_text(text)
    shown = TR._user_text_block(typed)     # what the page shows of it
    assert (shown["kind"], shown["text"]) == ("text", text.strip())


def test_every_line_break_starts_a_line():
    assert slashesc.escape("a\r\n!b\r#c") == f"a\r\n{MARK}!b\r{MARK}#c"


@pytest.mark.parametrize("chat_ref", ["ada", "ada-before", "99999999", SID])
def test_the_admin_runs_no_line_in_a_chat_set_up_under_any_of_its_names_and_ids(monkeypatch, chat_ref):
    session = SimpleNamespace(name="ada", aliases=("ada-before",), agent_id="99999999-1111", session_id=SID)
    admin = {PG.ADMIN_MARK: True}
    monkeypatch.setenv("SALA_CHAT_SESSION", chat_ref)
    assert not PG.commands_ok(admin, session)
    monkeypatch.setenv("SALA_CHAT_SESSION", "another")
    assert PG.commands_ok(admin, session)


@pytest.mark.parametrize("text", TEXTS)
def test_a_chat_line_from_the_outbox_is_typed_as_words(chat, text):
    r = chat.post(text)
    assert r.status_code == 200, r.text
    assert until(lambda: chat.pane.submitted), chat.states()
    assert chat.pane.submitted == [marked(text)]
    assert taken_as_commands(chat.pane.submitted) == []
    assert [m["text"] for m in chat.msgs()] in ([text], [text.strip()])


@pytest.mark.parametrize("text", TEXTS)
def test_a_direct_send_to_the_chat_session_is_typed_as_words(chat, text):
    r = chat.client.post(f"/api/s/{chat.pid}/send", json={"text": text})
    assert r.status_code == 200, r.text
    assert chat.pane.submitted == [marked(text)]
    assert taken_as_commands(chat.pane.submitted) == []


@pytest.mark.parametrize("text", TEXTS)
def test_another_session_takes_the_line_as_typed(env, monkeypatch, text):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-front")
    r = env.client.post(f"/api/s/{env.pid}/send", json={"text": text})
    assert r.status_code == 200, r.text
    assert env.pane.submitted == [text]
    assert taken_as_commands(env.pane.submitted) == ([text] if text.lstrip().startswith(SIGNS) else [])


def test_another_session_s_bang_is_still_never_held(env, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-front")
    assert env.post("!demo").status_code == 400
    assert env.pane.submitted == []


@pytest.mark.parametrize("draft", ["", "half typed"])
@pytest.mark.parametrize("way", ["send", "outbox"])
def test_a_chat_message_is_never_typed_into_a_box_in_shell_mode(chat, monkeypatch, way, draft):
    """A pane left in shell mode runs what is typed there, so nothing is typed or pressed and the words are kept."""
    chat.pane.draft = draft
    drawn = chat.pane.screen
    monkeypatch.setattr(chat.pane, "screen", lambda: drawn().replace(T.PROMPT + "\u00a0", T.SHELL + "\u00a0"))
    words = "plain words; demo"
    if way == "send":
        r = chat.client.post(f"/api/s/{chat.pid}/send", json={"text": words})
        assert (r.status_code, r.json()["why"]) == (409, "inputBox"), r.text
    else:
        assert chat.post(words).status_code == 200
        assert until(lambda: [m["state"] for m in chat.msgs()] == [OB.FAILED]), chat.states()
        assert [m["text"] for m in chat.msgs()] == [words]
    pane = chat.pane
    assert (pane.draft, pane.submitted, pane.enters, pane.keys, pane.edits) == (draft, [], 0, [], [])


def test_a_chat_message_is_not_typed_once_a_scrolled_shell_box_has_been_emptied(chat, monkeypatch):
    """A box that has scrolled shows no "!", so shell mode is seen only after the text left there is cleared."""
    chat.pane.draft = "a long line"
    drawn = chat.pane.screen

    def screen():
        chat.pane.cut = "above" if chat.pane.draft else ""
        return drawn().replace(T.PROMPT + "\u00a0", T.SHELL + "\u00a0")

    monkeypatch.setattr(chat.pane, "screen", screen)
    assert chat.post("plain words; demo").status_code == 200
    assert until(lambda: [m["state"] for m in chat.msgs()] == [OB.FAILED]), chat.states()
    assert (chat.pane.submitted, chat.pane.enters) == ([], 0)
