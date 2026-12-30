"""A line of the chat page that opens with "!", "/", "#" or "&" is words to the chat session and runs nothing: it is
typed behind slashesc's mark, on every such line, and read back as it was typed. Any other session takes it as it
always did. All words here are invented."""

from __future__ import annotations

import pytest

from helpers_outbox_send import NAME, env, until  # noqa: F401  (env is a fixture)
from sala_web import outbox as OB
from sala_web import peer_guard as PG
from sala_web import slashesc

MARK = chr(0x2800)
SIGNS = ("!", "/", "#", "&")
SHAPES = ("  {}demo", "{}demo alpha\nmore words", "some words\n  {}demo beta\nlast words")
TEXTS = [shape.format(sign) for sign in SIGNS for shape in SHAPES]


def marked(text: str) -> str:
    return "\n".join(MARK + line if line.lstrip().startswith(SIGNS) else line for line in text.split("\n"))


@pytest.fixture
def chat(env, monkeypatch):  # noqa: F811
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


def test_every_line_break_starts_a_line():
    assert slashesc.escape("a\r\n!b\r#c") == f"a\r\n{MARK}!b\r{MARK}#c"


@pytest.mark.parametrize("text", TEXTS)
def test_a_chat_line_from_the_outbox_is_typed_as_words(chat, text):
    r = chat.post(text)
    assert r.status_code == 200, r.text
    assert until(lambda: chat.pane.submitted), chat.states()
    assert chat.pane.submitted == [marked(text)]
    assert [m["text"] for m in chat.msgs()] in ([text], [text.strip()])


@pytest.mark.parametrize("text", TEXTS)
def test_a_direct_send_to_the_chat_session_is_typed_as_words(chat, text):
    r = chat.client.post(f"/api/s/{chat.pid}/send", json={"text": text})
    assert r.status_code == 200, r.text
    assert chat.pane.submitted == [marked(text)]


@pytest.mark.parametrize("text", TEXTS)
def test_another_session_takes_the_line_as_typed(env, monkeypatch, text):  # noqa: F811
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-front")
    r = env.client.post(f"/api/s/{env.pid}/send", json={"text": text})
    assert r.status_code == 200, r.text
    assert env.pane.submitted == [text]


def test_another_session_s_bang_is_still_never_held(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-front")
    assert env.post("!demo").status_code == 400
    assert env.pane.submitted == []
