"""A held message the pane never takes: it is told on the page after four tries, and the messages behind it are not held for good."""
from __future__ import annotations

import tempfile
from pathlib import Path
from types import SimpleNamespace

from helpers_outbox_send import NAME, env, settled, until  # noqa: F401  (env is a fixture)

from sala_web import modbox as MB
from sala_web import outbox as OB
from sala_web import tmuxio as T

UP = "0" * 32 + ".png"


def _unreadable_for_the_picture(env, monkeypatch):
    """The record's shape: the look finds the pane ready (the pane's mod sees the box), and the send of a message with an upload, which
    reads the screen, finds no box and types nothing."""

    env.pane.mode = "blank"
    env.blind = True

    async def fill(_s, pid, text, how):
        if not env.blind:
            return None
        if how == "replace":
            env.pane.draft = text
        return SimpleNamespace(refusal=None, is_filled=True, text=env.pane.draft)

    async def draft(_s, pid):
        return env.pane.draft

    async def send_enter(_s, pane_id):
        if env.pane.draft:
            env.pane.submitted.append(env.pane.draft)
            env.pane.draft = ""

    monkeypatch.setattr(MB, "fill", fill)
    monkeypatch.setattr(MB, "draft", draft)
    monkeypatch.setattr(T, "send_enter", send_enter)


def _record(env):
    """The picture message held for noInput after 149 tries, and three text messages behind it, put in the running outbox in one step."""
    env.settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    (env.settings.uploads_dir / UP).write_bytes(b"png")
    with tempfile.TemporaryDirectory() as scratch:
        apart = OB.Outbox(Path(scratch))
        made = [apart.add(NAME, text, up)[0] for text, up in (("look at this", [UP]), ("one", []), ("two", []), ("three", []))]
    made[0].update(reason="noInput", attempts=149)
    box = env.app.state.outbox
    box._load(NAME).extend(made)
    box._save(NAME)


def test_the_later_messages_go_once_the_stuck_one_is_marked_and_it_stays_held(env, monkeypatch):
    _unreadable_for_the_picture(env, monkeypatch)
    _record(env)
    assert until(lambda: len(env.pane.submitted) >= 3), env.states()
    settled(env)
    first, *rest = env.msgs()
    assert env.pane.submitted == ["one", "two", "three"] or [t.split()[0] for t in env.pane.submitted] == ["one", "two", "three"]
    assert (first["state"], first["reason"], first["passed"], first["tries"]) == ("held", "noInput", True, OB.STUCK_TRIES)
    assert [m["state"] for m in rest] == ["queued"] * 3
    on_disk = OB.Outbox(env.app.state.outbox.root).entries(NAME)       # what a restarted server reads
    assert (on_disk[0]["passed"], on_disk[0]["tries"]) == (True, OB.STUCK_TRIES)
    assert [m["state"] for m in on_disk[1:]] == ["queued"] * 3


def test_a_failure_of_the_whole_session_keeps_the_order_and_still_says_why(env):
    env.pane.mode = "blank"
    env.post("first")
    env.post("second")
    assert until(lambda: env.msgs()[0].get("tries") == OB.STUCK_TRIES), env.states()
    first, second = env.msgs()
    assert (first["reason"], first["passed"], second["reason"]) == ("noInput", False, "ahead")
    assert env.pane.submitted == []
