"""The reconcile job (chatreconcile.py): the last reply of a session that died before its Stop hook ran is put into the chat store, marked recovered.

Held here: one unmatched last reply is appended (src "reconcile", `recovered`, the next number in the line-id sequence, timed as the transcript timed it, and `compare` still
runs over the file); a reply the hook already stored is not doubled, a second tick adds nothing, and a sessions-only reply or one with a label matches too; a hook write
that lands after the job's first look is not doubled (the look under the store's lock); a session with a live process is skipped; a reply stored as refused is not filled
in; a session with no store file is left alone; a tick over 70 sessions is fast. Names and texts are invented; every temporary folder is removed as the test ends."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from sala_web import chatreconcile as CR
from sala_web import chatstore as CS
from sala_web import sessions as S
from sala_web import transcript as TR
from test_chat_thread import write
from test_chatturns import OWNER, assistant, human

CWD = "/w/demo"
T0 = 1_760_000_000_000      # the hook's clock in these tests, epoch ms
MIN = 60_000


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.fixture(autouse=True)
def _no_age_roll(monkeypatch):
    """The lines are written at the transcript's own fixed dates, so the store's age limits stay out of these tests."""
    monkeypatch.setattr(CS, "ROLL_DAYS", 10 ** 6)
    monkeypatch.setattr(CS, "SIDE_DAYS", 10 ** 6)


def _dead_pid() -> int:
    p = subprocess.Popen(["true"])
    p.wait()
    return p.pid


class World:
    """A scratch state folder, a registry folder and a projects folder, with sessions in them."""

    def __init__(self, base: Path):
        self.state = base / "state"
        self.state.mkdir()
        self.claude = base / "claude"
        (self.claude / "sessions").mkdir(parents=True)
        (self.claude / "projects").mkdir()
        self.settings = SimpleNamespace(sessions_dir=self.claude / "sessions", projects_dir=self.claude / "projects", sala_state_dir=self.state,
                                        sleep_dir=base / "no-sleeping", pane_map=base / "no-pane-map.tsv",
                                        tmux_socket_name="salaweb-pytest-unused")
        self.n = 0
        self.rows: dict[str, dict] = {}

    def register(self, name: str, sid: str) -> None:
        """sala's registry: the session `name` has the conversation."""
        new = {"id": f"row-{name}", "name": name, "state": "live", "transcripts": []}
        self.rows.setdefault(name, new)["transcripts"].append({"id": sid})
        (self.state / "sessions.json").write_text(json.dumps({"sessions": {r["id"]: r for r in self.rows.values()}}))

    def session(self, name: str, replies: list[str], alive: bool = False, hook: list[tuple[str, int]] | None = None, minute: int = 5) -> str:
        """A session `name`: its row in sala's registry and in the CLI's (a live process or a dead one), a transcript
        that ends in `replies`, and a store holding `hook` (text, ts) lines."""
        self.n += 1
        sid = f"{self.n:08d}-2222-3333-4444-555555555555"
        pid = os.getpid() if alive else _dead_pid()
        (self.claude / "sessions" / f"{pid}-{self.n}.json").write_text(json.dumps(
            {"pid": pid, "sessionId": sid, "name": name, "cwd": CWD, "status": "idle", "procStart": S.proc_start(pid) if alive else "1"}))
        self.register(name, sid)
        lines = [human("hello", 1)] + [assistant(t, minute + i) for i, t in enumerate(replies)]
        p = self.claude / "projects" / TR.project_slug(CWD) / f"{sid}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        write(p, lines)
        for text, ts in hook or []:
            CS.write_reply(self.state, name, text, ts_ms=ts)
        return sid

    def tick(self, seen=None) -> list[str]:
        return CR.reconcile(self.settings, self.state, None, seen)

    def stored(self, name: str) -> list[dict]:
        return CS.read(self.state, name)


@pytest.fixture
def w(tmp_path) -> World:
    return World(tmp_path)


# transcript replies are stamped 2026-10-14T10:MM; the hook lines in these tests are stamped just after them, so they use that clock
REPLY_TS = int(datetime(2026, 10, 14, 10, 6, tzinfo=timezone.utc).timestamp() * 1000)


def test_unmatched_last_reply_is_appended_as_recovered(w):
    w.session("demo-a", ["Earlier note.", "The tide chart is updated."], hook=[("Earlier note.", REPLY_TS - 60 * MIN)])
    added = w.tick()
    rows = w.stored("demo-a")
    assert added == ["r:demo-a:2"]
    assert [r["body"] for r in rows] == ["Earlier note.", "The tide chart is updated."]
    r = rows[1]
    assert (r["id"], r["seq"], r["from"], r["to"], r["kind"], r["status"], r["src"], r["recovered"]) == ("r:demo-a:2", 2, "demo-a", "user", "text", "ok", "reconcile", True)
    assert r["ts"] == REPLY_TS and r["day"] == "2026-10-14"
    assert "recovered" not in rows[0]


def test_recovered_line_does_not_break_compare_or_the_sequence(w):
    sid = w.session("demo-a", ["The tide chart is updated."], hook=[("Hello there.", REPLY_TS - 60 * MIN)])
    w.tick()
    CS.write_reply(w.state, "demo-a", "A later note.", ts_ms=REPLY_TS + MIN)      # the next hook write takes the next number
    assert [r["id"] for r in w.stored("demo-a")] == ["r:demo-a:1", "r:demo-a:2", "r:demo-a:3"]
    sess = SimpleNamespace(cwd=CWD, session_id=sid, status="idle")
    rows = CS.compare(w.state, "demo-a", sess=sess, projects_dir=w.settings.projects_dir, owner=OWNER)
    assert [r["id"] for r in rows] == ["r:demo-a:1", "r:demo-a:2", "r:demo-a:3"]
    assert next(r for r in rows if r["id"] == "r:demo-a:2")["from"] == "demo-a"      # compare ran over the line (what the screen draws is not this PR's to change)


def test_reply_the_hook_already_stored_is_not_doubled(w):
    w.session("demo-a", ["The tide chart is updated."], hook=[("The tide chart is updated.", REPLY_TS + 5_000)])
    assert w.tick() == []
    assert len(w.stored("demo-a")) == 1
    # a second tick, and a label or the sessions-only mark on the stored copy, change nothing
    w.session("demo-b", ["[answer] Ferry runs at nine."], hook=[("[answer] Ferry runs at nine.", REPLY_TS + 5_000)])
    w.session("demo-c", ["[sessions only] Pier is shut."], hook=[("[sessions only] Pier is shut.", REPLY_TS + 5_000)])
    assert w.tick() == [] and w.tick() == []
    assert [len(w.stored(n)) for n in ("demo-a", "demo-b", "demo-c")] == [1, 1, 1]


def test_hook_write_that_lands_after_the_first_look_is_not_doubled(w, monkeypatch):
    w.session("demo-a", ["The tide chart is updated."], hook=[("Hello there.", REPLY_TS - 60 * MIN)])
    real = CS.has_reply

    def look_then_hook_lands(root, session, text, ts_ms):
        found = real(root, session, text, ts_ms)
        assert found is False      # the job's own look saw nothing
        CS.write_reply(root, session, text, ts_ms=REPLY_TS + 3_000)      # and now the late hook write lands
        return found

    monkeypatch.setattr(CS, "has_reply", look_then_hook_lands)
    assert w.tick() == []
    rows = w.stored("demo-a")
    assert [r["body"] for r in rows] == ["Hello there.", "The tide chart is updated."]
    assert rows[1]["src"] == "hook-stop" and "recovered" not in rows[1]


def test_session_with_a_live_process_is_skipped(w):
    w.session("demo-live", ["The tide chart is updated."], alive=True, hook=[("Hello there.", REPLY_TS - 60 * MIN)])
    assert w.tick() == []
    assert [r["body"] for r in w.stored("demo-live")] == ["Hello there."]


def test_refused_reply_is_not_filled_in(w):
    w.session("demo-a", ["The tide chart is updated."])
    CS.write_reply(w.state, "demo-a", "The tide chart is updated.", ts_ms=REPLY_TS + 2_000, status="refused")      # stored as refused when written
    assert w.tick() == []
    # and one voided after it was stored
    w.session("demo-b", ["The ferry is late."])
    CS.write_reply(w.state, "demo-b", "The ferry is late.", ts_ms=REPLY_TS + 2_000)
    CS.void_last(w.state, "demo-b")
    assert w.tick() == []
    assert [(r["body"], r["status"]) for r in w.stored("demo-a")] == [("The tide chart is updated.", "refused")]
    assert [(r["body"], r["status"]) for r in w.stored("demo-b")] == [("The ferry is late.", "refused")]


def test_session_with_no_store_file_is_left_alone(w):
    w.session("demo-a", ["The tide chart is updated."])
    assert w.tick() == []
    assert not (CS._dir(w.state) / "demo-a.jsonl").exists()


def test_a_quiet_dead_session_is_looked_at_once(w, monkeypatch):
    w.session("demo-a", ["The tide chart is updated."], hook=[("Hello there.", REPLY_TS - 60 * MIN)])
    seen: dict = {}
    assert len(w.tick(seen)) == 1
    calls = []
    real = CR.last_reply
    monkeypatch.setattr(CR, "last_reply", lambda *a, **k: calls.append(1) or real(*a, **k))
    assert w.tick(seen) == [] and calls == []


def test_tick_over_70_sessions_is_fast(w):
    for i in range(70):
        w.session(f"demo-{i:02d}", [f"Note {i} one.", f"Note {i} two."], hook=[(f"Note {i} one.", REPLY_TS - 60 * MIN)] if i % 2 else [(f"Note {i} two.", REPLY_TS + 1_000)])
    t = time.perf_counter()
    added = w.tick({})
    ms = (time.perf_counter() - t) * 1000
    print(f"tick over 70 sessions: {ms:.0f} ms, {len(added)} recovered")
    assert len(added) == 35
    assert ms < 200


def test_session_with_only_an_old_name_file_is_adopted_and_its_reply_is_not_doubled(w):
    """A reply kept under a name the session had: reconcile moves that file under the session's id, sees the reply there, and writes nothing."""
    rid = str(uuid.uuid4())
    # the transcript's reply is stamped at the stored line's minute: reconcile reaches the duplicate check
    sid = w.session("demo-b", ["The tide chart is updated."], minute=6)
    CS.write_reply(w.state, "demo-a", "The tide chart is updated.", ts_ms=REPLY_TS)      # written before the registry knew the session: under the old name
    row = {"id": rid, "name": "demo-b", "state": "live", "aliases": ["demo-a"], "transcripts": [{"id": sid}]}
    (w.state / "sessions.json").write_text(json.dumps({"sessions": {rid: row}}))
    old = CS._dir(w.state) / "demo-a.jsonl"
    before = old.read_bytes()
    assert w.tick() == []
    assert not old.exists() and not (CS._dir(w.state) / "demo-b.jsonl").exists()
    assert (CS._dir(w.state) / f"{rid}.jsonl").read_bytes() == before
