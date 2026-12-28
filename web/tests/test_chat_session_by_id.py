"""The chat session (SALA_CHAT_SESSION) is found by its registry id as well as by its name, and a rename never loses it.

The setting holds a session's name or its id (chatcapture.py, sessionref.is_ref). Every place that asks "is this the chat session" has to ask the way
sessionref does, or an id setting (or a rename of the session) empties the chat page, the strip, the unread count and the push. Held here, once with the
setting an id and once with that session renamed under the same id: the chat page's document, the thread, the replies and the hand-off rows find the session;
the payload carries `chat: true`; the unread count takes the chat session's path; the chat store keeps the chat session's long window.
Names and ids are invented (`demo-*`)."""

from __future__ import annotations

import json
import shutil

import pytest

from sala_web import chatpage as CP
from sala_web import chatstore as CS
from sala_web import chatview as CV
from sala_web import handoff as HO
from sala_web import sessions as S
from sala_web import stripsource as SS
from sala_web import unread as UR
from helpers_outbox_send import NAME, SID, env  # noqa: F401  (the fixture)
from helpers_unread_count import scopes_of

RID = "demo-id-1"
DAY = 86400 * 1000


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def reg_row(rid, name, aliases=()):
    return {"id": rid, "name": name, "pane": name, "state": "live", "aliases": list(aliases),
            "transcripts": [{"id": SID}] if rid == RID else []}


def registry(root, *rows):
    root.mkdir(parents=True, exist_ok=True)
    (root / "sessions.json").write_text(json.dumps({"sessions": {r["id"]: r for r in rows}}))


# the two ways the id setting meets the session: its name as it was, and its name after a rename
CASES = [pytest.param(NAME, id="by-id"), pytest.param("demo-renamed", id="renamed")]


def spies(monkeypatch):
    """The chat page, the thread, the replies and the hand-off rows each take the session they found: record it."""
    seen = {}
    monkeypatch.delenv(CV.FLAG, raising=False)      # the thread is read from the store (chatview), not from the transcript

    def spy(key, ret):
        def f(*a, **kw):
            seen[key] = kw.get("sess", a[0] if a else None)
            return ret
        return f

    monkeypatch.setattr(CP, "assemble", spy("page", {"configured": True}))
    monkeypatch.setattr(CV, "answer", spy("thread", {"messages": []}))
    monkeypatch.setattr(SS, "replies", spy("replies", {}))
    monkeypatch.setattr(SS, "rows", spy("rows", []))

    async def loop(st, settings, rows_of, *rest):
        seen["rows_of"] = rows_of

    monkeypatch.setattr(HO, "handoff_loop", loop)
    return seen


@pytest.fixture
def seen(monkeypatch):
    return spies(monkeypatch)


@pytest.mark.parametrize("now", CASES)
def test_the_page_the_thread_the_replies_and_the_handoff_find_the_session_by_its_id(seen, env, monkeypatch, now):
    monkeypatch.setenv("SALA_CHAT_SESSION", RID)
    registry(env.settings.sala_state_dir, reg_row(RID, now, [NAME] if now != NAME else []))
    env.register(name=now)
    assert env.client.get("/api/chat").status_code == 200
    assert env.client.get("/api/chat/thread").status_code == 200
    assert env.client.get("/api/chat/replies?ids=m-00000001").status_code == 200
    seen["rows_of"]()
    for key in ("page", "thread", "replies", "rows"):
        assert seen.get(key) is not None and seen[key].name == now, key


def sess(name, agent_id):
    return S.Session(pid=1, session_id=name, name=name, cwd="/srv/u/work", status="idle", tmux="", agent_id=agent_id)


@pytest.mark.parametrize("now", ["demo-a", "demo-renamed"])
def test_the_payload_marks_the_session_the_id_setting_names(monkeypatch, now):
    monkeypatch.setenv("SALA_CHAT_SESSION", RID)
    assert sess(now, RID).to_json().get("chat") is True
    assert "chat" not in sess(now, "demo-id-2").to_json()      # another session: no mark, though it may carry the name the setting once had


def test_the_name_setting_still_marks_by_name(monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-a")
    assert sess("demo-a", RID).to_json().get("chat") is True
    assert sess("demo-a", None).to_json().get("chat") is True
    assert "chat" not in sess("demo-b", "demo-id-2").to_json()


@pytest.mark.parametrize("now", ["demo-a", "demo-renamed"])
def test_unread_takes_the_chat_path_for_the_session_the_id_setting_names(tmp_path, monkeypatch, now):
    calls = []

    def reply_count(self, cwd, sid, since, strict=False, name="", chat=None, store=None):
        calls.append(chat)
        return 0

    monkeypatch.setattr(UR.ReadState, "reply_count", reply_count)
    monkeypatch.setattr(UR.CU, "from_store", lambda root: False)
    sala = tmp_path / "sala"
    registry(sala, reg_row(RID, now))
    state = UR.ReadState(tmp_path / "state" / UR.FILE_NAME, tmp_path / "projects", chat=lambda: RID, store_root=sala)
    s = {"name": now, "cwd": "/srv/u/work", "sessionId": "demo-conv", "status": "idle", "role": "front", "agentId": RID}
    state.annotate(scopes_of(s), 1_790_000_000_000)           # first sight: the row is made
    state.annotate(scopes_of(s), 1_790_000_001_000)
    assert calls == [True]
    other = {**s, "name": "demo-other", "agentId": "demo-id-2"}
    state.annotate(scopes_of(other), 1_790_000_002_000)
    state.annotate(scopes_of(other), 1_790_000_003_000)
    assert calls == [True]


@pytest.mark.parametrize("now", ["demo-a", "demo-renamed"])
def test_the_chat_store_keeps_the_long_window_for_the_session_the_id_setting_names(tmp_path, monkeypatch, now):
    monkeypatch.setattr(CS, "ROLL_DAYS", 90)
    monkeypatch.setattr(CS, "SIDE_DAYS", 14)
    monkeypatch.setenv("SALA_CHAT_SESSION", RID)
    root = tmp_path / "state"
    registry(root, reg_row(RID, now, ["demo-a"] if now != "demo-a" else []), reg_row("demo-id-2", "demo-side"))
    stamp = int(CS.time.time() * 1000)
    for name in (now, "demo-side"):
        for i, age in enumerate((60, 30, 20, 10, 1)):
            CS.append(root, name, frm=name, to="user", body=f"b{i}", ts_ms=stamp - age * DAY)
    assert [r["body"] for r in CS.read(root, now)] == ["b0", "b1", "b2", "b3", "b4"], "the chat session: inside 90 days nothing rolls"
    assert [r["body"] for r in CS.read(root, "demo-side")] == ["b3", "b4"], "a side session: 14 days"
