"""A message Claude never read does not come back in the chat thread as sent: not while a cancel is writing its void line, not when that write
fails, and not after an edit. And a cancelled line takes nothing out of the thread: not the message Claude did read, not a resent image, not a
short answer typed at the terminal. The thread is read through the real route, over the chat store; the pane is a made-up screen
(helpers_outbox_send.py)."""
from __future__ import annotations

import asyncio
import json
import time

import pytest
from starlette.testclient import TestClient

from sala_web import chatstore as CST
from sala_web import panelstore as PS
from sala_web import tmuxio as T
from sala_web.app import create_app
from helpers_outbox_send import NAME, append, cancel, env, iso, transcript, until, user_line  # noqa: F401  (env is the fixture)

TEXT = "Please also check the demo footer."


@pytest.fixture(autouse=True)
def chat(monkeypatch):
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)      # conftest.py draws from the transcript; the app draws from the chat store
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)


def drawn(env) -> int:
    """How many of the thread's messages are the owner's with TEXT."""
    r = env.client.get("/api/chat/thread")
    assert r.status_code == 200, r.text
    return sum(1 for m in r.json()["messages"] if m["role"] == "user" and any(TEXT in (b.get("text") or "") for b in m["blocks"]))


def waiting(env, state: str) -> str:
    """A message posted from the page that is `held` (a dialog is open) or `queued` (a turn runs); its id."""
    env.register("busy")
    env.pane.mode = "dialog" if state == "held" else "idle"
    env.pane.busy = True
    r = env.client.post(f"/api/outbox/{NAME}", json={"text": TEXT})
    assert r.status_code == 200, r.text
    assert r.json()["message"]["state"] == state
    assert drawn(env) == 0
    return r.json()["message"]["id"]


def voided(env) -> bool:
    return [x["status"] for x in CST.lines(env.settings.sala_state_dir, NAME) if x["body"] == TEXT] == ["refused"]


@pytest.mark.parametrize("state", ["held", "queued"])
def test_a_read_while_the_cancel_writes_its_void_line_does_not_draw_the_message(env, monkeypatch, state):
    mid = waiting(env, state)
    real, seen = CST.append, []

    def slow(*args, **kw):
        if kw.get("kind") == "void":
            seen.append(drawn(env))      # a thread read that lands before the void line is written
        return real(*args, **kw)

    monkeypatch.setattr(CST, "append", slow)
    r = cancel(env, mid)
    assert r.status_code == 200, r.text
    assert seen == [0]
    assert drawn(env) == 0 and voided(env)


@pytest.mark.parametrize("state", ["held", "queued"])
def test_a_cancelled_message_stays_out_when_the_void_line_can_not_be_written(env, monkeypatch, state):
    mid = waiting(env, state)
    real = CST.append

    def full(*args, **kw):
        if kw.get("kind") == "void":
            raise OSError("demo: no space left")
        return real(*args, **kw)

    monkeypatch.setattr(CST, "append", full)
    assert cancel(env, mid).status_code == 200
    assert drawn(env) == 0


def test_the_old_words_of_an_edited_message_are_not_drawn_as_sent(env):
    mid = waiting(env, "held")
    r = env.client.post(f"/api/outbox/{NAME}/{mid}/edit", json={"text": "Check the demo header."})
    assert r.status_code == 200, r.text
    assert drawn(env) == 0 and voided(env)


def test_a_message_claude_has_read_stays_drawn_when_its_cancel_comes_too_late(env):
    mid = waiting(env, "queued")
    now = int(time.time() * 1000)
    append(transcript(env), [user_line(TEXT, now, "00000000-0000-4000-8000-0000000000bb")])
    assert until(lambda: [m["state"] for m in env.msgs()] == ["delivered"]), env.msgs()
    assert cancel(env, mid).status_code == 409
    assert drawn(env) == 1


def owners(env) -> list[tuple[str, list[str]]]:
    """(words, block kinds) of the thread's messages from the owner."""
    r = env.client.get("/api/chat/thread")
    assert r.status_code == 200, r.text
    return [(" ".join(b.get("text") or "" for b in m["blocks"]).strip(), [b["kind"] for b in m["blocks"]])
            for m in r.json()["messages"] if m["role"] == "user"]


def typed_line(text: str, ms: int, uuid: str) -> dict:
    """The transcript's line of a prompt typed into the pane."""
    return {**user_line(text, ms, uuid), "origin": {"kind": "human"}, "promptSource": "typed"}


def earlier(env) -> None:
    """A message of ten minutes ago that Claude read: the chat already has a line."""
    ms = int(time.time() * 1000) - 600_000
    CST.write_input(env.settings.sala_state_dir, NAME, "Check the demo build.", "hook-prompt", ts_ms=ms)
    append(transcript(env), [typed_line("Check the demo build.", ms, "00000000-0000-4000-8000-0000000000a1")])


def claude_reads(env, typed: str, content=None) -> None:
    """Claude takes `typed` as a prompt: the transcript's line and the prompt hook's."""
    line = typed_line(typed, int(time.time() * 1000), "00000000-0000-4000-8000-0000000000cc")
    if content is not None:
        line["message"]["content"] = content
    append(transcript(env), [line])
    CST.write_input(env.settings.sala_state_dir, NAME, typed, "hook-prompt")


@pytest.mark.parametrize("before", [True, False], ids=["after-other-lines", "first-line-of-the-store"])
def test_a_message_claude_read_stays_when_its_failed_bubble_is_cancelled(env, before):
    """The server stopped while typing: the entry is `failed`, and the words had arrived."""
    if before:
        earlier(env)
    mid = waiting(env, "held")
    files = list(env.settings.outbox_dir.glob("*.json"))
    assert files
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        for e in d["messages"]:
            e["state"] = "typing"
        f.write_text(json.dumps(d), encoding="utf-8")
    env.client = TestClient(create_app(env.settings))      # the restarted server
    assert [m["state"] for m in env.client.get(f"/api/outbox/{NAME}").json()["messages"]] == ["failed"]
    claude_reads(env, TEXT)
    assert drawn(env) == 1
    assert cancel(env, mid).status_code == 200
    assert drawn(env) == 1, owners(env)


@pytest.mark.parametrize("again", [TEXT, TEXT + " And the header."], ids=["same-words", "longer-words"])
def test_an_image_sent_again_after_a_cancel_is_drawn_with_its_image(env, again):
    earlier(env)
    env.register("busy")
    env.pane.mode = "dialog"
    up = env.client.post("/api/upload", content=b"\x89PNG fake", headers={"Content-Type": "image/png"}).json()["name"]
    mid = env.client.post(f"/api/outbox/{NAME}", json={"text": TEXT, "uploads": [up]}).json()["message"]["id"]
    assert cancel(env, mid).status_code == 200
    env.pane.mode = "idle"
    r = env.client.post(f"/api/outbox/{NAME}", json={"text": again, "uploads": [up]})
    assert r.status_code == 200, r.text
    assert until(lambda: env.pane.submitted), env.msgs()
    typed = env.pane.submitted[-1]
    words = "[Image #1] " + typed.split(" ", 1)[1]
    claude_reads(env, typed, [{"type": "text", "text": words},
                              {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0KGgo="}}])
    assert until(lambda: env.msgs()[-1]["state"] == "delivered"), env.msgs()
    sent = [kinds for words, kinds in owners(env) if TEXT in words]
    assert len(sent) == 1 and "image" in sent[0], owners(env)


@pytest.mark.parametrize("hook", [True, False], ids=["hook-line", "transcript-only"])
def test_a_short_answer_typed_at_the_terminal_is_not_swallowed_by_a_cancelled_message(env, hook):
    earlier(env)
    env.register("busy")
    env.pane.mode = "dialog"
    mid = env.client.post(f"/api/outbox/{NAME}", json={"text": "yes, ship the demo build tonight"}).json()["message"]["id"]
    assert cancel(env, mid).status_code == 200
    env.pane.mode = "idle"
    append(transcript(env), [typed_line("yes", int(time.time() * 1000), "00000000-0000-4000-8000-0000000000dd")])
    if hook:
        CST.write_input(env.settings.sala_state_dir, NAME, "yes", "hook-prompt")
    assert [words for words, _kinds in owners(env)] == ["Check the demo build.", "yes"]


def test_the_panel_lists_a_message_sent_again_after_a_cancel_once():
    lines = PS._Lines(("r:s1:1", "r:s1:3"), (1_000_000, 1_002_000), ("go on", "go on"), ("user", "user"), (False, True))
    facts = {"messages": [{"id": "t1", "ts": 1003.0, "text": "go on", "turn": "t1"}], "replies": []}
    assert PS.apply(facts, lines, 0.0) == facts


def test_a_read_as_soon_as_the_posted_line_is_written_does_not_draw_it(env, monkeypatch):
    env.register("busy")
    env.pane.busy = True
    real, seen = CST.append, []

    def reading(*args, **kw):
        line = real(*args, **kw)
        if kw.get("src") == "web":
            seen.append(drawn(env))      # the line is on disk and the write has not returned
        return line

    monkeypatch.setattr(CST, "append", reading)
    r = env.client.post(f"/api/outbox/{NAME}", json={"text": TEXT})
    assert r.status_code == 200, r.text
    assert seen == [0]


def test_a_post_on_its_way_hides_no_line_but_its_own(env, monkeypatch):
    earlier(env)
    env.register("busy")
    env.pane.busy = True
    real, seen = T.paste, []

    async def paste(*args):
        if not seen:      # the post has its line and no entry holds it yet: a prompt typed at the terminal gets its hook line
            CST.write_input(env.settings.sala_state_dir, NAME, "Also check the demo header.", "hook-prompt")
            seen.append(await asyncio.to_thread(owners, env))
        await real(*args)

    monkeypatch.setattr(T, "paste", paste)
    r = env.client.post(f"/api/outbox/{NAME}", json={"text": TEXT})
    assert r.status_code == 200, r.text
    assert [[words for words, _kinds in got] for got in seen] == [["Check the demo build.", "Also check the demo header."]]


@pytest.mark.parametrize("state", ["held", "queued"])
def test_the_same_words_typed_at_the_terminal_after_a_cancel_stay_in_the_thread(env, state):
    earlier(env)
    mid = waiting(env, state)
    assert cancel(env, mid).status_code == 200
    claude_reads(env, TEXT)
    assert drawn(env) == 1, owners(env)
    transcript(env).write_text("", encoding="utf-8")      # the session moved to a new transcript: the store is what is left
    assert drawn(env) == 1, owners(env)
