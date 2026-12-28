"""A session's outbox is addressed and kept by its permanent registry id, so a rename never splits or loses its list.

The pane is a made-up screen (helpers_outbox_send.py); the registry file is written here with `demo-*` names and ids.
"""
from __future__ import annotations
import json
import os
import threading
from types import SimpleNamespace
from sala_web import outbox as OB
from helpers_outbox_send import NAME, SID, env  # noqa: F401  (the fixture)

RID = "demo-id-1"


def registry(env, *rows):
    d = env.settings.sala_state_dir
    d.mkdir(parents=True, exist_ok=True)
    (d / "sessions.json").write_text(json.dumps({"sessions": {r["id"]: r for r in rows}}))


def row(rid, name, aliases=()):
    """A registry row: demo-id-2 has the conversation of the tests' second live process, any other that of the first."""
    return {"id": rid, "name": name, "pane": name, "state": "live", "aliases": list(aliases),
            "transcripts": [{"id": "demo-id-3" if rid == "demo-id-2" else SID}]}


def texts(env, ref):
    return [m["text"] for m in env.client.get(f"/api/outbox/{ref}").json()["messages"]]


def test_a_post_under_the_id_the_name_and_an_old_name_lands_in_one_list(env):
    registry(env, row(RID, NAME, ["demo-a"]))
    env.pane.mode = "dialog"                                               # held: nothing is typed, the list stays as sent
    by_id = env.client.post(f"/api/outbox/{RID}", json={"text": "one"})
    assert by_id.status_code == 200, by_id.text
    assert by_id.json()["id"] == RID and "renamedTo" not in by_id.json()    # the answer carries the id; an id is never "renamed"
    by_name = env.client.post(f"/api/outbox/{NAME}", json={"text": "two"})
    assert by_name.json()["id"] == RID and "renamedTo" not in by_name.json()
    by_old = env.client.post("/api/outbox/demo-a", json={"text": "three"})
    assert by_old.json()["id"] == RID and by_old.json()["renamedTo"] == NAME   # PR 945's answer for an old name stays
    for ref in (RID, NAME, "demo-a"):
        assert texts(env, ref) == ["one", "two", "three"]
    assert (env.settings.outbox_dir / f"{RID}.json").is_file()              # kept under the id
    assert not (env.settings.outbox_dir / f"{NAME}.json").exists()


def test_a_rename_between_two_sends_keeps_one_list(env):
    registry(env, row(RID, NAME))
    env.pane.mode = "dialog"
    assert env.client.post(f"/api/outbox/{NAME}", json={"text": "before"}).status_code == 200
    registry(env, row(RID, "demo-b", [NAME]))                               # the owner renames the session
    env.register(name="demo-b")
    after = env.client.post(f"/api/outbox/{RID}", json={"text": "after"})
    assert after.status_code == 200 and after.json()["id"] == RID
    assert texts(env, RID) == ["before", "after"]
    assert texts(env, "demo-b") == ["before", "after"]
    assert texts(env, NAME) == ["before", "after"]                          # the old name still reaches it


def test_edit_and_cancel_by_id(env):
    registry(env, row(RID, NAME))
    env.pane.mode = "dialog"
    mid = env.client.post(f"/api/outbox/{RID}", json={"text": "first"}).json()["message"]["id"]
    e = env.client.post(f"/api/outbox/{RID}/{mid}/edit", json={"text": "second"})
    assert e.status_code == 200 and e.json()["withdrawn"] == mid and e.json()["id"] == RID
    c = env.client.post(f"/api/outbox/{RID}/{e.json()['message']['id']}/cancel")
    assert c.status_code == 200 and c.json()["message"]["state"] == "withdrawn"


def test_a_list_kept_under_the_name_moves_under_the_id_once(env):
    registry(env, row(RID, NAME, ["demo-a"]))
    env.pane.mode = "dialog"
    legacy = OB.Outbox(env.settings.outbox_dir)                             # the file an older server wrote: <name>.json
    legacy.add(NAME, "kept from before", [])
    legacy.add("demo-a", "kept under the old name", [])
    assert (env.settings.outbox_dir / f"{NAME}.json").is_file()
    assert texts(env, RID) == ["kept from before", "kept under the old name"]
    assert texts(env, NAME) == texts(env, RID)                              # a second read adds nothing
    env.client.post(f"/api/outbox/{RID}", json={"text": "new"})
    assert len(texts(env, "demo-a")) == 3
    assert not (env.settings.outbox_dir / f"{NAME}.json").exists()
    assert not (env.settings.outbox_dir / "demo-a.json").exists()
    assert (env.settings.outbox_dir / f"{RID}.json").is_file()


def test_adopt_is_idempotent_and_safe_to_race(tmp_path):
    root = tmp_path / "outbox"
    OB.Outbox(root).add("demo-a", "x", [])
    ob = OB.Outbox(root)
    results = []
    threads = [threading.Thread(target=lambda: results.append(ob.adopt("demo-id-9", ["demo-a", "demo-b"]))) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 1
    assert [m["text"] for m in ob.entries("demo-id-9")] == ["x"]
    again = OB.Outbox(root)                                                 # a restart: the file is read as it is
    again.adopt("demo-id-9", ["demo-a"])
    assert [m["text"] for m in again.entries("demo-id-9")] == ["x"]
    assert sorted(p.name for p in root.glob("*.json")) == ["demo-id-9.json"]


def test_a_stop_between_the_write_and_the_remove_repeats_without_duplicates(tmp_path):
    root = tmp_path / "outbox"
    OB.Outbox(root).add("demo-a", "x", [])
    first = OB.Outbox(root)
    first.adopt("demo-id-9", ["demo-a"])
    (root / "demo-a.json").write_text(json.dumps({"version": 1, "name": "demo-a", "messages": first.entries("demo-id-9")}))   # the old file came back
    second = OB.Outbox(root)
    second.adopt("demo-id-9", ["demo-a"])
    assert [m["text"] for m in second.entries("demo-id-9")] == ["x"]
    assert not (root / "demo-a.json").exists()


def test_a_session_with_no_id_keeps_its_name_as_the_key():
    assert OB.key_of(SimpleNamespace(name="demo-a", agent_id=None)) == "demo-a"
    assert OB.key_of(SimpleNamespace(name="demo-a", agent_id="demo-id-1")) == "demo-id-1"


def test_an_ambiguous_old_name_is_still_refused_but_an_id_is_not(env):
    registry(env, row(RID, NAME, ["demo-a"]), row("demo-id-2", "demo-b", ["demo-a"]))
    ppid = os.getppid()
    from sala_web import sessions as S
    (env.claude / "sessions" / f"{ppid}.json").write_text(json.dumps({"pid": ppid, "sessionId": "demo-id-3", "cwd": "/tmp", "name": "demo-b",
                                                                      "status": "idle", "tmux": "demo-b:@1.%9", "procStart": S.proc_start(ppid)}))
    assert env.client.post("/api/outbox/demo-a", json={"text": "hello"}).status_code == 404
    env.pane.mode = "dialog"
    assert env.client.post(f"/api/outbox/{RID}", json={"text": "hello"}).status_code == 200


def test_the_stream_never_takes_an_old_name_that_another_live_session_holds_now(env):
    registry(env, row(RID, NAME, ["demo-b"]), row("demo-id-2", "demo-b"))      # the session once had the name that another now holds
    ppid = os.getppid()
    from sala_web import sessions as S
    (env.claude / "sessions" / f"{ppid}.json").write_text(json.dumps({"pid": ppid, "sessionId": "demo-id-3", "cwd": "/tmp", "name": "demo-b",
                                                                      "status": "idle", "tmux": "demo-b:@1.%9", "procStart": S.proc_start(ppid)}))
    legacy = OB.Outbox(env.settings.outbox_dir)
    legacy.add("demo-b", "for the other session", [])                          # kept by name, before lists were kept by id
    legacy.add(NAME, "for this session", [])
    app = env.client.app
    app.state.shutting_down.set()                                               # the stream opens, moves nothing else, and ends at its first tick
    try:
        assert env.client.get(f"/api/s/{os.getpid()}/stream").status_code == 200
    finally:
        app.state.shutting_down.clear()
    assert (env.settings.outbox_dir / "demo-b.json").is_file()                  # the other session's list is where it was
    assert texts(env, RID) == ["for this session"]                              # a later, correct look finds nothing of the other's
    assert [m["text"] for m in OB.Outbox(env.settings.outbox_dir).entries("demo-b")] == ["for the other session"]


def test_renamed_to_is_sent_exactly_when_the_ref_was_an_old_name_even_a_hex_looking_one(env):
    long_id = "deadbeef01"
    registry(env, row(long_id, NAME, ["a", "dead"]))
    for old in ("a", "dead"):
        body = env.client.get(f"/api/outbox/{old}").json()
        assert body["id"] == long_id and body["renamedTo"] == NAME, old          # an old name that happens to start the id is still an old name
    for ref in (long_id, "deadbeef", "deadbeef0", NAME):
        body = env.client.get(f"/api/outbox/{ref}").json()
        assert body["id"] == long_id and "renamedTo" not in body, ref


def test_an_old_name_two_sessions_share_moves_to_neither(tmp_path):
    root = tmp_path / "outbox"
    OB.Outbox(root).add("demo-w", "held for the second", [])
    a = SimpleNamespace(name="demo-a", agent_id="demo-id-1", aliases=["demo-w"])
    b = SimpleNamespace(name="demo-b", agent_id="demo-id-2", aliases=["demo-w"])
    ob = OB.Outbox(root)
    for s in (a, b):
        ob.adopt_for(s, [a, b])
    assert ob.entries("demo-id-1") == [] and ob.entries("demo-id-2") == []
    assert (root / "demo-w.json").is_file()


def test_an_unreadable_old_file_stays_and_the_readable_ones_still_move(tmp_path):
    root = tmp_path / "outbox"
    OB.Outbox(root).add("demo-b", "readable", [])
    root.mkdir(exist_ok=True)
    (root / "demo-a.json").write_text("{not json")
    ob = OB.Outbox(root)
    assert ob.adopt("demo-id-1", ["demo-a", "demo-b"]) is True
    assert [m["text"] for m in ob.entries("demo-id-1")] == ["readable"]
    assert (root / "demo-id-1.json").is_file()
    assert (root / "demo-a.json").read_text() == "{not json"
    assert not (root / "demo-b.json").exists()


def test_a_corrupt_old_file_stays_even_when_its_name_was_looked_at_first(tmp_path):
    root = tmp_path / "outbox"
    OB.Outbox(root).add("demo-b", "readable", [])
    (root / "demo-a.json").write_text("{not json")
    ob = OB.Outbox(root)
    assert ob.entries("demo-a") == []                                       # a look caches an empty list for the name
    assert ob.adopt("demo-id-1", ["demo-a", "demo-b"]) is True
    assert [m["text"] for m in ob.entries("demo-id-1")] == ["readable"]
    assert (root / "demo-id-1.json").is_file()
    assert (root / "demo-a.json").read_text() == "{not json"
    assert not (root / "demo-b.json").exists()


def test_a_file_kept_for_another_name_stays_even_when_its_name_was_looked_at_first(tmp_path):
    root = tmp_path / "outbox"
    OB.Outbox(root).add("demo-b", "readable", [])
    (root / "demo-a.json").write_text(json.dumps({"version": 1, "name": "demo-w", "messages": [
        {"id": "m1", "state": "held", "text": "held for another", "created": 1, "updated": 1}]}))
    ob = OB.Outbox(root)
    assert ob.version("demo-a") >= 1                                        # a look caches an empty list for the name
    assert ob.adopt("demo-id-1", ["demo-a", "demo-b"]) is True
    assert [m["text"] for m in ob.entries("demo-id-1")] == ["readable"]
    assert (root / "demo-a.json").is_file()
    assert "held for another" in (root / "demo-a.json").read_text()
    assert not (root / "demo-b.json").exists()


def test_an_alias_that_is_anothers_current_name_moves_to_neither_until_that_one_looks(tmp_path):
    root = tmp_path / "outbox"
    OB.Outbox(root).add("demo-b", "held for b", [])
    a = SimpleNamespace(name="demo-a", agent_id="demo-id-1", aliases=["demo-b"])
    b = SimpleNamespace(name="demo-b", agent_id="demo-id-2", aliases=[])
    ob = OB.Outbox(root)
    assert ob.adopt_for(a, [a, b]) == "demo-id-1"
    assert ob.entries("demo-id-1") == []
    assert (root / "demo-b.json").is_file()
    assert ob.adopt_for(b, [a, b]) == "demo-id-2"
    assert [m["text"] for m in ob.entries("demo-id-2")] == ["held for b"]
    assert not (root / "demo-b.json").exists()
