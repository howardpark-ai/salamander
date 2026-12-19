"""The request ledger keyed by the session's registry id (chatledger.py `sid`, `mine`): an open row carries the id beside the name, a reader matches the id first and
the name second, the capture finds its transcript by the id, and a day file is never rewritten. Every name and id is made up; each test writes under its own tmp_path."""

from __future__ import annotations

import datetime
import json
import uuid as uuidlib
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from sala_web import chatcapture as CC
from sala_web import chatledger as LG
from sala_web import sessionref as SR
from sala_web import sessions as S
from test_chat_capture import human, put
from test_chat_ledger import _check_cli

ZONE = ZoneInfo("Europe/Berlin")
NOW = int(datetime.datetime(2026, 10, 14, 12, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)
MIN = 60_000
SID_A, SID_B = "demo-id-1", "demo-id-2"


def registry(root: Path, *rows: dict) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "sessions.json").write_text(json.dumps({"sessions": {r["id"]: r for r in rows}}))


def reg_row(rid: str, name: str, aliases=(), state: str = "live") -> dict:
    return {"id": rid, "name": name, "pane": name, "state": state, "aliases": list(aliases), "transcripts": []}


def day_bytes(root: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted((root / "chat-record" / "ledger").glob("*.jsonl"))}


def open_row(root: Path, ident: str, ms: int, session: str, sid: str = "") -> None:
    LG.append(root, [LG.event("open", ident, ms, src="terminal", session=session, sid=sid, h=ident)], ZONE)


def rows_of(root: Path, name: str, sid: str = "") -> list[str]:
    return [r["id"] for r in LG.open_rows(root, NOW, ZONE) if LG.mine(r, name, sid)]


# ── the events carry the id ─────────────────────────────────────────────────────────────────────────────────

def test_a_web_open_carries_the_id_beside_the_name_and_one_with_no_id_keeps_the_old_shape(tmp_path):
    assert LG.open_web(tmp_path, "m1", "a made up request", NOW, "demo-a", ZONE, None, SID_A) == 1
    assert LG.open_web(tmp_path, "m2", "another made up request", NOW + MIN, "demo-a", ZONE) == 1
    lines = [json.loads(x) for p in (tmp_path / "chat-record" / "ledger").glob("*.jsonl") for x in p.read_text().splitlines()]
    first, second = (next(e for e in lines if e["id"] == i) for i in ("o:m1", "o:m2"))
    assert (first["session"], first["sid"]) == ("demo-a", SID_A)
    assert second["session"] == "demo-a" and "sid" not in second


def test_the_capture_writes_the_registry_id_of_the_chat_session_and_none_for_a_name_with_no_row(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-a")
    t = tmp_path / "t.jsonl"
    put(t, [human("u1", "a made up request", NOW)])
    CC.Watcher(tmp_path, now=lambda: NOW / 1000 + 60).tick(t, ZONE)          # no registry yet: the name alone
    registry(tmp_path, reg_row(SID_A, "demo-a"))
    put(t, [human("u2", "a second made up request", NOW + MIN)])
    CC.Watcher(tmp_path, now=lambda: NOW / 1000 + 120).tick(t, ZONE)
    got = {r["id"]: r for r in LG.rows(tmp_path, NOW + 120 * 1000, zone=ZONE)}
    assert got["p:u1"]["sid"] == "" and got["p:u1"]["session"] == "demo-a"
    assert (got["p:u2"]["sid"], got["p:u2"]["session"]) == (SID_A, "demo-a")


def test_the_capture_takes_over_a_web_row_of_the_same_session_even_after_a_rename(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-b")
    registry(tmp_path, reg_row(SID_A, "demo-b", aliases=["demo-a"]))
    LG.open_web(tmp_path, "m1", "a made up request", NOW, "demo-a", ZONE, None, SID_A)      # typed before the rename
    t = tmp_path / "t.jsonl"
    put(t, [human("u1", "a made up request", NOW + 10_000)])
    CC.Watcher(tmp_path, now=lambda: NOW / 1000 + 60).tick(t, ZONE)
    got = LG.rows(tmp_path, NOW + 60_000, zone=ZONE)
    assert [(r["id"], r["aliases"], r["sid"]) for r in got] == [("p:u1", ["o:m1"], SID_A)]


# ── a row follows the session ───────────────────────────────────────────────────────────────────────────────

def test_a_rename_keeps_the_row_with_its_session(tmp_path):
    open_row(tmp_path, "p:r1", NOW, "demo-a", SID_A)
    assert rows_of(tmp_path, "demo-a", SID_A) == ["p:r1"]
    assert rows_of(tmp_path, "demo-b", SID_A) == ["p:r1"]       # the session is called demo-b now: the id still finds the row


def test_a_session_renamed_twice_keeps_every_row(tmp_path):
    open_row(tmp_path, "p:r1", NOW, "demo-a", SID_A)
    open_row(tmp_path, "p:r2", NOW + MIN, "demo-b", SID_A)
    open_row(tmp_path, "p:r3", NOW + 2 * MIN, "demo-c", SID_A)
    assert rows_of(tmp_path, "demo-c", SID_A) == ["p:r1", "p:r2", "p:r3"]
    assert rows_of(tmp_path, "demo-a", SID_B) == []             # another session under the first name takes none of them


def test_a_name_a_later_session_reused_does_not_take_the_old_sessions_rows(tmp_path):
    open_row(tmp_path, "p:r1", NOW, "demo-a", SID_A)            # the first session, called demo-a then, renamed since
    open_row(tmp_path, "p:r2", NOW + MIN, "demo-a", SID_B)      # the later session that took the name
    assert rows_of(tmp_path, "demo-a", SID_B) == ["p:r2"]
    assert rows_of(tmp_path, "demo-z", SID_A) == ["p:r1"]


def test_a_row_with_no_id_still_matches_by_name_and_a_caller_with_no_id_matches_by_name(tmp_path):
    open_row(tmp_path, "p:old", NOW, "demo-a")                  # a row written before the id was added
    open_row(tmp_path, "p:new", NOW + MIN, "demo-a", SID_A)
    assert rows_of(tmp_path, "demo-a", SID_A) == ["p:old", "p:new"]
    assert rows_of(tmp_path, "demo-a", SID_B) == ["p:old"]      # a different id: the old row has none to deny it, the new one is another session's
    assert rows_of(tmp_path, "demo-a") == ["p:old", "p:new"]    # a name with no registry row: the names decide
    assert rows_of(tmp_path, "demo-z", SID_A) == ["p:new"]


def test_a_row_that_carries_both_is_counted_once(tmp_path):
    open_row(tmp_path, "p:r1", NOW, "demo-a", SID_A)
    open_row(tmp_path, "p:r2", NOW + MIN, "demo-a")
    mine = [r for r in LG.open_rows(tmp_path, NOW + MIN, ZONE) if LG.mine(r, "demo-a", SID_A)]
    assert sorted(r["id"] for r in mine) == ["p:r1", "p:r2"] and len(mine) == 2


def test_two_rows_of_one_session_across_a_rename_are_the_same_session_and_a_reused_name_is_not(tmp_path):
    open_row(tmp_path, "p:r1", NOW, "demo-a", SID_A)
    open_row(tmp_path, "p:r2", NOW + MIN, "demo-b", SID_A)
    open_row(tmp_path, "p:r3", NOW + 2 * MIN, "demo-a", SID_B)
    r1, r2, r3 = LG.rows(tmp_path, NOW + 3 * MIN, zone=ZONE)
    assert LG.same_session(r1, r2) and not LG.same_session(r1, r3)


def test_the_items_a_session_is_followed_for_come_by_id_across_a_rename(tmp_path):
    LG.append(tmp_path, [LG.event("open", "p:r1", NOW, src="terminal", session="demo-a", sid=SID_A, item="demo#7"),
                         LG.event("open", "p:r2", NOW + MIN, src="terminal", session="demo-a", sid=SID_B, item="demo#8")], ZONE)
    asked = lambda name, sid: LG.unread_items(tmp_path, [], NOW + 2 * MIN, ZONE, name, sid=sid, home="demo")
    assert asked("demo-b", SID_A) == ["demo#7"]
    assert asked("demo-a", SID_B) == ["demo#8"]


def test_sala_chat_log_check_finds_a_row_after_a_rename_and_not_one_of_a_session_that_took_the_name(tmp_path):
    registry(tmp_path, reg_row(SID_A, "demo-b", aliases=["demo-a"]), reg_row(SID_B, "demo-a"))
    LG.append(tmp_path, [LG.event("open", "p:r1", NOW, src="terminal", session="demo-a", sid=SID_A, item="demo#7"),
                         LG.event("open", "p:r2", NOW + MIN, src="terminal", session="demo-a", sid=SID_B)], ZONE)
    cli = _check_cli()
    assert cli.ledger_lines(str(tmp_path), "demo-b", ZONE, now_ms=NOW + 2 * MIN)[0] == ["found p:r1 item demo#7 state open"]
    assert cli.ledger_lines(str(tmp_path), "demo-a", ZONE, now_ms=NOW + 2 * MIN)[0] == ["not found p:r2"]


# ── the day files are only appended to ──────────────────────────────────────────────────────────────────────

def test_a_later_write_leaves_the_bytes_already_written_alone(tmp_path):
    open_row(tmp_path, "p:old", NOW, "demo-a")
    before = day_bytes(tmp_path)
    open_row(tmp_path, "p:new", NOW + MIN, "demo-a", SID_A)
    after = day_bytes(tmp_path)
    assert all(after[k].startswith(v) for k, v in before.items())
    assert rows_of(tmp_path, "demo-a", SID_A) == ["p:old", "p:new"]


def test_a_line_with_a_field_the_reader_does_not_know_is_read_as_before(tmp_path):
    d = tmp_path / "chat-record" / "ledger"
    d.mkdir(parents=True)
    day = datetime.datetime.fromtimestamp(NOW / 1000, ZONE).strftime("%Y-%m-%d")
    (d / f"{day}.jsonl").write_text(json.dumps({"kind": "open", "id": "p:r1", "ts": NOW, "session": "demo-a", "sid": SID_A, "later": {"x": 1}}) + "\n")
    assert rows_of(tmp_path, "demo-a", SID_A) == ["p:r1"]


# ── the capture finds its transcript by the id ──────────────────────────────────────────────────────────────

def _found(monkeypatch, ref: str, sessions: list) -> Path | None:
    monkeypatch.setenv("SALA_CHAT_SESSION", ref)
    monkeypatch.setattr(S, "read_live_sessions", lambda settings: sessions)
    monkeypatch.setattr(S, "read_sleeping_sessions", lambda settings, live: [])
    monkeypatch.setattr(CC.TR, "transcript_path", lambda projects, cwd, sid: Path("/srv/u") / cwd / sid)
    return CC.chat_transcript(type("St", (), {"projects_dir": Path("/srv/u/p")})())


def _sess(name: str, agent_id: str, sid: str) -> S.Session:
    return S.Session(pid=1, session_id=sid, name=name, cwd=name, status="idle", tmux="s:@1.%1", agent_id=agent_id)


def test_the_transcript_is_found_by_the_registry_id_whatever_the_session_is_called_now(monkeypatch):
    conv = str(uuidlib.uuid4())
    other = str(uuidlib.uuid4())
    now = [_sess("demo-b", SID_A, conv), _sess("demo-a", SID_B, other)]      # the first was called demo-a once; the name went to a later session
    assert _found(monkeypatch, SID_A, now) == Path("/srv/u/demo-b") / conv
    assert _found(monkeypatch, "demo-a", now) == Path("/srv/u/demo-a") / other       # a name still finds the session that holds it now
    assert _found(monkeypatch, "demo-id-9", now) is None


def test_a_unique_id_prefix_finds_the_session_and_one_that_fits_two_finds_none(monkeypatch):
    first, second = str(uuidlib.uuid4()), str(uuidlib.uuid4())
    head = str(uuidlib.uuid4())[:8]
    a, b = head + "-1111", head + "-2222"
    now = [_sess("demo-a", a, first), _sess("demo-b", b, second)]
    assert _found(monkeypatch, head + "-11", now) == Path("/srv/u/demo-a") / first
    assert _found(monkeypatch, head, now) is None


def test_id_of_gives_the_registry_id_of_a_name_an_old_name_or_an_id_and_nothing_for_a_stranger(tmp_path):
    registry(tmp_path, reg_row(SID_A, "demo-b", aliases=["demo-a"]))
    reg = tmp_path / "sessions.json"
    assert [SR.id_of(reg, r) for r in ("demo-b", "demo-a", SID_A)] == [SID_A] * 3
    assert SR.id_of(reg, "demo-z") == "" and SR.id_of(tmp_path / "none.json", "demo-b") == ""


@pytest.mark.parametrize("ref", ["demo-a", ""])
def test_a_name_that_no_session_has_finds_nothing(monkeypatch, ref):
    assert _found(monkeypatch, ref, [_sess("demo-b", SID_A, "c1")]) is None
