"""The read markers are kept under the session's permanent registry id, so a rename keeps the unread count.

A row an older server wrote under the name (or under an old name only this session had) folds into the id row the first time the file is written:
the later read and seen win, the store flag stays, no row is dropped, and the id row and the removal of the name rows go out in one atomic replace.
The registry file is written here with `demo-*` names; the old-name rule is chatstore._writer_row's, the one the chat store files by.
"""
from __future__ import annotations

import json
import multiprocessing
import time
import uuid

import pytest

from sala_web import sessions as S
from sala_web import unread as UR
from helpers_outbox_send import NAME, SID, env  # noqa: F401  (the fixture of the HTTP case)
from helpers_unread_count import scopes_of

T0 = 1_790_000_000_000
CWD = "/srv/u/work"


def reg_row(rid, name, aliases=(), state="live", **extra):
    return {"id": rid, "name": name, "pane": name, "state": state, "aliases": list(aliases),
            "transcripts": [{"id": SID}] if rid == "demo-id-1" else [], **extra}


def registry(root, *rows):
    root.mkdir(parents=True, exist_ok=True)
    (root / "sessions.json").write_text(json.dumps({"sessions": {r["id"]: r for r in rows}}))


def reply_line(ms: int, n: int) -> str:
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ms / 1000)) + f".{ms % 1000:03d}Z"
    return json.dumps({"type": "assistant", "uuid": f"r{n}", "timestamp": stamp,
                       "message": {"role": "assistant", "stop_reason": "end_turn", "content": [{"type": "text", "text": "Done."}]}}) + "\n"


@pytest.fixture
def world(tmp_path):
    """A transcript with one reply at T0, a sala state dir (the registry), and a ReadState over them."""
    from sala_web import transcript as TR
    sid = str(uuid.uuid4())
    d = tmp_path / "projects" / TR.project_slug(CWD)
    d.mkdir(parents=True)
    t = d / f"{sid}.jsonl"
    t.write_text(reply_line(T0, 0))
    sala = tmp_path / "sala"
    sala.mkdir()
    path = tmp_path / "state" / UR.FILE_NAME

    class W:
        pass
    w = W()
    w.sid, w.transcript, w.sala, w.path, w.projects = sid, t, sala, path, tmp_path / "projects"
    w.state = lambda: UR.ReadState(path, w.projects, store_root=sala)
    w.rows = lambda: json.loads(path.read_text())["sessions"]
    w.put = lambda rows: (path.parent.mkdir(parents=True, exist_ok=True), path.write_text(json.dumps({"version": 1, "sessions": rows})))
    w.reply = lambda ms, n: t.open("a").write(reply_line(ms, n))
    w.sess = lambda name, aid=None: {"name": name, "cwd": CWD, "sessionId": sid, "status": "idle", "role": "front", **({"agentId": aid} if aid else {})}
    return w


def count(w, name, aid, now):
    s = w.sess(name, aid)
    w.state().annotate(scopes_of(s), now)
    return s["unread_count"]


def test_a_marker_is_kept_under_the_registry_id(world):
    registry(world.sala, reg_row("demo-id-1", "demo-a"))
    assert count(world, "demo-a", "demo-id-1", T0 + 1) == 0
    assert world.rows() == {"demo-id-1": {"read": T0, "seen": T0 + 1}}      # the id, not the name
    world.reply(T0 + 5000, 1)
    assert count(world, "demo-a", "demo-id-1", T0 + 6000) == 1
    assert world.state().mark_read("demo-a", CWD, world.sid, T0 + 7000, "demo-id-1") is True
    assert world.rows()["demo-id-1"]["read"] == T0 + 5000 and set(world.rows()) == {"demo-id-1"}


def test_a_name_row_folds_into_the_id_row_and_the_later_read_and_seen_win(world):
    registry(world.sala, reg_row("demo-id-1", "demo-a"))
    world.put({"demo-a": {"read": T0 + 9000, "seen": T0 + 100, "store": True}, "demo-id-1": {"read": T0 + 2000, "seen": T0 + 800}})
    world.reply(T0 + 5000, 1)
    assert world.state().mark_read("demo-a", CWD, world.sid, T0 + 1000, "demo-id-1") is False      # the name row's later read stands: nothing newer to move to
    # nothing moved, so nothing was written: the fold is lazy, the file is as it was
    assert set(world.rows()) == {"demo-a", "demo-id-1"}
    world.reply(T0 + 20_000, 2)
    assert world.state().mark_read("demo-a", CWD, world.sid, T0 + 30_000, "demo-id-1") is True
    assert world.rows() == {"demo-id-1": {"read": T0 + 20_000, "seen": T0 + 30_000, "store": True}}      # one row, the later of each, the flag kept


def test_the_fold_on_a_write_keeps_the_later_of_each_field(world):
    registry(world.sala, reg_row("demo-id-1", "demo-a"))
    world.put({"demo-a": {"read": T0 + 9000, "seen": T0 + 100}, "demo-id-1": {"read": T0 + 2000, "seen": T0 + 800}, "demo-other": {"read": T0, "seen": T0 + 50}})
    assert count(world, "demo-a", "demo-id-1", T0 + 2 * UR.SEEN_REFRESH_MS) == 0
    rows = world.rows()
    assert rows["demo-id-1"]["read"] == T0 + 9000 and rows["demo-id-1"]["seen"] == T0 + 2 * UR.SEEN_REFRESH_MS
    assert "demo-a" not in rows and rows["demo-other"] == {"read": T0, "seen": T0 + 50}      # a row of no session here is left as it was


def test_a_rename_keeps_the_unread_count(world):
    registry(world.sala, reg_row("demo-id-1", "demo-a"))
    world.put({"demo-a": {"read": T0, "seen": T0}})                                                    # written by an older server, under the name
    world.reply(T0 + 5000, 1)
    world.reply(T0 + 6000, 2)
    assert count(world, "demo-a", "demo-id-1", T0 + 7000) == 2
    registry(world.sala, reg_row("demo-id-1", "demo-b", ["demo-a"]))                                   # renamed
    assert count(world, "demo-b", "demo-id-1", T0 + 8000) == 2                                         # the count follows the id, no first sight
    world.state().mark_read("demo-b", CWD, world.sid, T0 + 9000, "demo-id-1")
    assert set(world.rows()) == {"demo-id-1"}
    assert count(world, "demo-b", "demo-id-1", T0 + 10_000) == 0
    world.reply(T0 + 11_000, 3)
    assert count(world, "demo-b", "demo-id-1", T0 + 12_000) == 1


def test_a_rename_after_the_marker_moved_to_the_id_keeps_it_too(world):
    registry(world.sala, reg_row("demo-id-1", "demo-a"))
    world.reply(T0 + 5000, 1)
    count(world, "demo-a", "demo-id-1", T0 + 1)                                                        # first sight: read up to the sample's reply
    world.state().mark_read("demo-a", CWD, world.sid, T0 + 2, "demo-id-1")
    registry(world.sala, reg_row("demo-id-1", "demo-b", ["demo-a"]))
    world.reply(T0 + 9000, 2)
    assert count(world, "demo-b", "demo-id-1", T0 + 3) == 1
    assert set(world.rows()) == {"demo-id-1"}


def test_an_old_name_client_write_lands_on_the_id_row(world):
    registry(world.sala, reg_row("demo-id-1", "demo-b", ["demo-a"]))
    world.reply(T0 + 5000, 1)
    assert world.state().mark_read("demo-a", CWD, world.sid, T0 + 6000) is True                        # a caller that only knows the old name, no id
    assert world.rows() == {"demo-id-1": {"read": T0 + 5000, "seen": T0 + 6000}}


def test_the_post_under_an_old_name_reaches_the_session_and_its_id_row(env):
    """POST /api/read with an old name: the session that is the only one to have had it is marked, under its id."""
    d = env.settings.sala_state_dir
    registry(d, reg_row("demo-id-1", NAME, ["demo-a"]))
    r = env.client.post("/api/read", json={"name": "demo-a"})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == NAME
    assert list(json.loads((env.settings.state_dir / UR.FILE_NAME).read_text())["sessions"]) == ["demo-id-1"]
    registry(d, reg_row("demo-id-1", NAME, ["demo-a"]), reg_row("demo-id-2", "demo-b", ["demo-a"]))      # an old name two sessions had is nobody's
    assert env.client.post("/api/read", json={"name": "demo-a"}).status_code == 404


def test_a_name_two_sessions_had_or_a_retired_row_had_stays_a_name_row(world):
    # the chat store's rule (chatstore._writer_row): such a name is nobody's, so its marker is not folded into an id
    registry(world.sala, reg_row("demo-id-1", "demo-b", ["demo-a"]), reg_row("demo-id-2", "demo-c", ["demo-a"]))
    world.put({"demo-a": {"read": T0, "seen": T0}})
    world.reply(T0 + 5000, 1)
    assert world.state().mark_read("demo-a", CWD, world.sid, T0 + 6000) is True
    assert set(world.rows()) == {"demo-a"}
    registry(world.sala, reg_row("demo-id-1", "demo-b", ["demo-z"]), reg_row("demo-id-2", "demo-c", ["demo-z"], state="retired", retired_at="2026-01-01"))
    assert count(world, "demo-z", None, T0 + 9000) == 0
    assert "demo-z" in world.rows() and "demo-id-1" not in world.rows()                                # nobody's: the name row stands


def test_a_retired_row_that_holds_the_name_now_is_the_id(world):
    registry(world.sala, reg_row("demo-id-1", "demo-a", state="retired", retired_at="2026-01-01"))
    world.put({"demo-a": {"read": T0, "seen": T0}})
    world.reply(T0 + 5000, 1)
    assert world.state().mark_read("demo-a", CWD, world.sid, T0 + 6000) is True
    assert set(world.rows()) == {"demo-id-1"} and world.rows()["demo-id-1"]["read"] == T0 + 5000


def test_a_session_with_no_registry_row_stays_under_its_name(world):
    assert count(world, "demo-a", None, T0 + 1) == 0
    world.reply(T0 + 5000, 1)
    assert world.state().mark_read("demo-a", CWD, world.sid, T0 + 6000) is True
    assert set(world.rows()) == {"demo-a"}


def test_a_write_that_fails_loses_nothing(world, monkeypatch):
    registry(world.sala, reg_row("demo-id-1", "demo-a"))
    world.put({"demo-a": {"read": T0, "seen": T0}})
    before = world.path.read_text()
    world.reply(T0 + 5000, 1)

    def boom(path, data):
        raise OSError("disk")
    monkeypatch.setattr(UR, "_write", boom)
    world.state().mark_read("demo-a", CWD, world.sid, T0 + 6000, "demo-id-1")
    assert world.path.read_text() == before                                                            # the name row is still the whole truth
    monkeypatch.undo()
    assert world.state().mark_read("demo-a", CWD, world.sid, T0 + 7000, "demo-id-1") is True
    assert world.rows() == {"demo-id-1": {"read": T0 + 5000, "seen": T0 + 7000}}


def test_a_state_folder_that_cannot_be_made_is_swallowed(world):
    blocker = world.path.parent.parent / "demo-blocker"
    blocker.write_text("")                                                                             # a file where the state folder's parent should be
    world.path = blocker / "state" / UR.FILE_NAME
    st = UR.ReadState(world.path, world.projects, store_root=world.sala)
    s = world.sess("demo-a")
    st.annotate(scopes_of(s), T0 + 1)                                                                  # no 500: the markers stay in memory
    assert s["unread_count"] == 0
    world.reply(T0 + 5000, 1)
    s = world.sess("demo-a")
    st.annotate(scopes_of(s), T0 + 6000)
    assert s["unread_count"] == 1
    assert st.mark_read("demo-a", CWD, world.sid, T0 + 7000) is True
    s = world.sess("demo-a")
    st.annotate(scopes_of(s), T0 + 8000)
    assert s["unread_count"] == 0
    assert not world.path.exists()


def _mark_at_once(args):
    path, projects, sala, name, aid, sid, barrier = args
    st = UR.ReadState(path, projects, store_root=sala)
    st._load()
    barrier.wait(10)
    st.mark_read(name, CWD, sid, T0 + 50_000, aid)


def test_two_processes_folding_at_once_lose_no_marker(world):
    registry(world.sala, reg_row("demo-id-1", "demo-a"), reg_row("demo-id-2", "demo-b", ["demo-c"]))
    world.put({"demo-a": {"read": T0, "seen": T0}, "demo-c": {"read": T0 + 10, "seen": T0 + 10}, "demo-keep": {"read": T0, "seen": T0 + 49_000}})
    world.reply(T0 + 5000, 1)
    ctx = multiprocessing.get_context("fork")
    barrier = ctx.Barrier(2)
    procs = [ctx.Process(target=_mark_at_once, args=((world.path, world.projects, world.sala, n, a, world.sid, barrier),))
             for n, a in (("demo-a", "demo-id-1"), ("demo-b", "demo-id-2"))]
    try:
        for p in procs:
            p.start()
        for p in procs:
            p.join(30)
        assert [p.exitcode for p in procs] == [0, 0]
    finally:
        for p in procs:
            if p.is_alive():
                p.terminate()
                p.join()
    rows = world.rows()
    # both folds landed and the other row is there; a name row the slower writer still held in memory may come back (it is folded again by its next write)
    assert set(rows) - {"demo-a", "demo-c"} == {"demo-id-1", "demo-id-2", "demo-keep"}
    for stale in {"demo-a", "demo-c"} & set(rows):
        assert rows[stale]["read"] <= rows["demo-id-1" if stale == "demo-a" else "demo-id-2"]["read"]      # never ahead of the id row: nothing is lost by folding it again
    assert rows["demo-id-1"]["read"] == T0 + 5000 and rows["demo-id-2"]["read"] == T0 + 5000
    assert rows["demo-keep"] == {"read": T0, "seen": T0 + 49_000}
    world.reply(T0 + 55_000, 9)                                                                        # a new reply, so the next marks write
    again = world.state()
    again.mark_read("demo-a", CWD, world.sid, T0 + 60_000, "demo-id-1")
    again.mark_read("demo-b", CWD, world.sid, T0 + 60_000, "demo-id-2")
    assert set(world.rows()) == {"demo-id-1", "demo-id-2", "demo-keep"}


def _roles_are(monkeypatch, roles):
    async def get(self):
        return roles
    monkeypatch.setattr(S.RolesCache, "get", get)


def test_the_post_finds_a_slack_role_by_the_id_after_a_rename(env, monkeypatch):
    """The roles entry is under the name the session had; it carries the session's id, so the renamed session keeps its Slack surface."""
    registry(env.settings.sala_state_dir, reg_row("demo-id-1", NAME, ["alpha-one"]))
    _roles_are(monkeypatch, {"alpha-one": {"role": "front", "project": "projects/x", "surface": "slack", "id": "demo-id-1"}})
    r = env.client.post("/api/read", json={"name": NAME})
    assert r.status_code == 200, r.text
    assert r.json()["moved"] is False
    assert not (env.settings.state_dir / UR.FILE_NAME).exists()          # a Slack agent has no marker row


def test_the_post_finds_a_slack_role_by_the_name_when_the_entry_has_no_id(env, monkeypatch):
    registry(env.settings.sala_state_dir, reg_row("demo-id-1", NAME))
    _roles_are(monkeypatch, {NAME: {"role": "front", "project": "projects/x", "surface": "slack"}})
    r = env.client.post("/api/read", json={"name": NAME})
    assert r.status_code == 200, r.text
    assert r.json()["moved"] is False


def test_the_post_finds_a_slack_role_by_the_name_when_the_session_has_no_id_and_the_entry_carries_one(env, monkeypatch):
    registry(env.settings.sala_state_dir, reg_row("demo-id-2", "alpha-two"))                    # no registry row for NAME: no agent_id
    _roles_are(monkeypatch, {NAME: {"role": "front", "project": "projects/x", "surface": "slack", "id": "id-001"}})
    r = env.client.post("/api/read", json={"name": NAME})
    assert r.status_code == 200, r.text
    assert r.json()["moved"] is False
    assert not (env.settings.state_dir / UR.FILE_NAME).exists()
