"""A chat page that was open when its session was renamed keeps posting to the old name: the outbox answers it as the session's current one.

The pane is a made-up screen (helpers_outbox_send.py); the registry file is written here with `demo-*` names.
"""
from __future__ import annotations
import json
import os
from sala_web import sessions as S
from helpers_outbox_send import NAME, SID, env  # noqa: F401  (the fixture)


def registry(env, *rows):
    d = env.settings.sala_state_dir
    d.mkdir(parents=True, exist_ok=True)
    (d / "sessions.json").write_text(json.dumps({"sessions": {r["id"]: r for r in rows}}))


def row(rid, name, aliases, conversation=SID):
    return {"id": rid, "name": name, "pane": name, "state": "live", "aliases": list(aliases),
            "transcripts": [{"id": conversation}]}


def test_a_post_under_an_old_name_lands_in_the_list_of_the_current_name(env):
    registry(env, row("demo-id-1", NAME, ["demo-a"]))
    r = env.client.post("/api/outbox/demo-a", json={"text": "hello"})
    assert r.status_code == 200, r.text
    assert r.json()["renamedTo"] == NAME and r.json()["message"]["text"] == "hello"
    assert [m["text"] for m in env.msgs()] == ["hello"]                      # the list the renamed chat shows
    assert env.client.get("/api/outbox/demo-a").json()["messages"] == env.msgs()
    assert env.client.get("/api/outbox/demo-a").json()["renamedTo"] == NAME


def test_edit_and_cancel_under_an_old_name_reach_the_same_message(env):
    registry(env, row("demo-id-1", NAME, ["demo-a"]))
    env.pane.mode = "dialog"                                                 # held, so it can be edited and cancelled
    mid = env.post("first").json()["message"]["id"]
    e = env.client.post(f"/api/outbox/demo-a/{mid}/edit", json={"text": "second"})
    assert e.status_code == 200, e.text
    assert e.json()["renamedTo"] == NAME and e.json()["withdrawn"] == mid
    new = e.json()["message"]["id"]
    c = env.client.post(f"/api/outbox/demo-a/{new}/cancel")
    assert c.status_code == 200 and c.json()["renamedTo"] == NAME and c.json()["message"]["state"] == "withdrawn"


def test_the_current_name_still_works_and_says_nothing_of_a_rename(env):
    registry(env, row("demo-id-1", NAME, ["demo-a"]))
    r = env.post("hello")
    assert r.status_code == 200 and "renamedTo" not in r.json()
    assert "renamedTo" not in env.client.get(f"/api/outbox/{NAME}").json()


def test_an_old_name_two_sessions_share_matches_neither(env):
    registry(env, row("demo-id-1", NAME, ["demo-a"]), row("demo-id-2", "demo-b", ["demo-a"], "demo-id-3"))
    ppid = os.getppid()                                                       # a second live process for a second session
    (env.claude / "sessions" / f"{ppid}.json").write_text(json.dumps({"pid": ppid, "sessionId": "demo-id-3", "cwd": "/tmp", "name": "demo-b",
                                                                      "status": "idle", "tmux": "demo-b:@1.%9", "procStart": S.proc_start(ppid)}))
    assert {x.name for x in S.read_live_sessions(env.settings)} == {NAME, "demo-b"}
    r = env.client.post("/api/outbox/demo-a", json={"text": "hello"})
    assert r.status_code == 404 and "no session with that name" in r.text


def test_a_live_name_wins_over_the_same_name_as_an_old_one(env):
    registry(env, row("demo-id-1", "demo-b", [NAME], "demo-id-3"), row("demo-id-2", NAME, []))
    assert env.post("hello").status_code == 200
    assert "renamedTo" not in env.client.post(f"/api/outbox/{NAME}", json={"text": "again"}).json()
