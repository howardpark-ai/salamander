"""A message the pane never takes: the page says why after four tries, and the messages behind it are not blocked."""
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
    """The record's shape: the look finds the pane ready (the pane's mod sees the box), and the send of a message with
    an upload, which reads the screen, finds no box and types nothing."""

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
    """A picture message held for noInput after 149 tries, three texts behind it, all added to the outbox at once."""
    env.settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    (env.settings.uploads_dir / UP).write_bytes(b"png")
    with tempfile.TemporaryDirectory() as scratch:
        apart = OB.Outbox(Path(scratch))
        texts = (("look at this", [UP]), ("one", []), ("two", []), ("three", []))
        made = [apart.add(NAME, text, up)[0] for text, up in texts]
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
    assert [t.split()[0] for t in env.pane.submitted] == ["one", "two", "three"]
    assert (first["state"], first["reason"]) == ("held", "noInput")
    assert (first["passed"], first["tries"]) == (True, OB.STUCK_TRIES)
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


def test_waits_of_the_session_do_not_count_toward_passing_the_stuck_message(env, monkeypatch):
    _unreadable_for_the_picture(env, monkeypatch)
    env.blind = False        # the look itself finds no box: the whole session waits
    _record(env)
    assert until(lambda: env.msgs()[0].get("tries") == OB.STUCK_TRIES), env.states()
    assert env.pane.submitted == [] and not env.msgs()[0]["passed"]
    sends_before = env.msgs()[0]["attempts"]
    box, enter, at_first = env.app.state.outbox, T.send_enter, []

    async def send_enter(s, pane_id):
        at_first.append(box.entries(NAME)[0]["attempts"] - sends_before)
        await enter(s, pane_id)

    monkeypatch.setattr(T, "send_enter", send_enter)
    env.blind = True
    assert until(lambda: len(env.pane.submitted) >= 3), env.states()
    settled(env)
    assert at_first[0] == OB.STUCK_TRIES, at_first
