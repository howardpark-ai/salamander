"""A session on its way to another machine (lib/move.sh keeps `moves/<name>/journal` until it is done or undone)
takes no message here: it would stay in this machine's outbox and never reach the session. Refused, the page keeps
the text with its Retry.

The pane is a made-up screen (helpers_outbox_send.py).
"""
from __future__ import annotations

from helpers_outbox_send import NAME, env  # noqa: F401  (the fixture)


def journal(env):
    d = env.settings.sala_state_dir / "moves" / NAME
    d.mkdir(parents=True, exist_ok=True)
    (d / "journal").write_text("step=committed\n")
    return d / "journal"


def test_a_post_during_a_move_is_refused_and_taken_after_it(env):
    env.pane.mode = "dialog"
    path = journal(env)
    r = env.client.post("/api/outbox/" + NAME, json={"text": "hello", "cid": "demo-cid"})
    assert r.status_code == 409 and "is moving to another machine" in r.json()["error"], r.text
    assert env.msgs() == []
    path.unlink()                                       # the move is undone: the page's Retry goes in, once
    for _ in range(2):
        assert env.client.post("/api/outbox/" + NAME, json={"text": "hello", "cid": "demo-cid"}).status_code == 200
    assert [m["text"] for m in env.msgs()] == ["hello"]


def test_an_edit_during_a_move_is_refused_and_the_old_message_stays(env):
    env.pane.mode = "dialog"
    mid = env.post("first").json()["message"]["id"]
    journal(env)
    r = env.client.post(f"/api/outbox/{NAME}/{mid}/edit", json={"text": "second"})
    assert r.status_code == 409 and "is moving to another machine" in r.json()["error"], r.text
    assert [(m["text"], m["state"]) for m in env.msgs()] == [("first", "held")]
