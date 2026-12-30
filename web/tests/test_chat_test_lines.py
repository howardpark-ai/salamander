"""A line a test sent is marked (`test`): kept in the store, never drawn,
counted, waited on or taken for the owner's words. All names are invented."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from starlette.testclient import TestClient

from sala_web import chatstore as CS
from sala_web import chatunread as CU
from sala_web import chatview as CV
from sala_web import panelstore as PS
from sala_web import promises as PM
from sala_web.app import create_app
from test_chat_store import NAME, SESS, _no_age_roll, _rm_tmp, projects, state  # noqa: F401  (fixtures)
from test_chatturns import OWNER, assistant, human, ts
from test_send import register, tmux_env  # noqa: F401  (tmux_env is a fixture)

REPO = Path(__file__).resolve().parents[2]
T0 = int(datetime.fromisoformat(ts(0).replace("Z", "+00:00")).timestamp() * 1000)


def thread(root, projects_dir) -> list[str]:
    page = CV.answer(name=NAME, sess=SESS, projects_dir=projects_dir, owner=OWNER, n=100,
                     before=None, after=None, host="", cache={}, state_dir=root)
    return [b["text"] for m in page["messages"] for b in m["blocks"]]


def turn(root, words, reply, at, *, test=False):
    """A web line, the prompt hook's claim of it, the reply and the turn's end."""
    line = CS.write_input(root, NAME, words, "web", ts_ms=at, test=test)
    CS.write_input(root, NAME, words, "hook-prompt", ts_ms=at + 1)
    rid = CS.write_reply(root, NAME, reply, ts_ms=at + 2)
    CS.write_turn_end(root, NAME, ts_ms=at + 3)
    return line, rid


def test_a_marked_line_and_its_reply_are_kept_and_neither_drawn_nor_counted(tmp_path):
    root = state(tmp_path)
    turn(root, "real words", "real answer", T0)
    line, reply = turn(root, "probe words", "[pre-answer] probe answer", T0 + 60_000, test=True)
    said = [human("real words", 0), assistant("real answer", 0),
            human("probe words", 1), assistant("[pre-answer] probe answer", 1)]
    transcript = projects(tmp_path, said)
    assert thread(root, transcript) == ["real words", "real answer"]
    kept = {r["id"]: r for r in CS.lines(root, NAME)}
    assert kept[line]["test"] and kept[reply]["test"] and kept[line]["body"] == "probe words"
    assert CU.store_count_since(root, NAME, 0, owner=OWNER) == 1
    assert PM.open_of(root, NAME) == []
    cols = PS.lines_of(root, NAME, {})
    assert [s for i, s in zip(cols.ids, cols.shown, strict=True) if i in (line, reply)] == [False, False]


def test_a_marked_line_withdraws_no_waiting_send_and_a_send_in_its_turn_is_marked(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "real words", "hook-prompt", ts_ms=T0)
    CS.write_send(root, NAME, "first", send="news", owner=OWNER, ts_ms=T0 + 1)
    waiting, _ = CS.write_send(root, NAME, "second", send="news", owner=OWNER, other_topic=(2,), ts_ms=T0 + 2)
    CS.write_turn_end(root, NAME, ts_ms=T0 + 3)
    before = CS.send_states(CS.lines(root, NAME), {})[waiting]
    CS.write_input(root, NAME, "probe words", "web", ts_ms=T0 + 4, test=True)
    CS.write_input(root, NAME, "probe words", "hook-prompt", ts_ms=T0 + 5)
    # names no unread number
    probe, _ = CS.write_send(root, NAME, "probe answer", send="answer", owner=OWNER, ts_ms=T0 + 6)
    rows = CS.lines(root, NAME)
    assert CS.send_states(rows, {})[waiting] == before
    assert next(r for r in rows if r["id"] == probe)["test"]


def cli(root, *args, **more):
    env = {**os.environ, "SALA_STATE_DIR": str(root), **more}
    env = {k: v for k, v in env.items() if v is not None}
    cmd = [sys.executable, "-I", "-S", str(REPO / "lib" / "chatmark.py"), *args]
    return subprocess.run(cmd, env=env, capture_output=True, text=True)


def test_the_command_finds_and_marks_existing_lines_by_id_and_prints_no_text(tmp_path):
    root = state(tmp_path)
    turn(root, "real words", "real answer", T0)
    line, reply = turn(root, "probe: one", "[pre-answer] probe answer", T0 + 60_000)
    assert len(PM.open_of(root, NAME)) == 1
    PS.lines_of(root, NAME, cache := {})
    found = cli(root, "--session", NAME, "--find", "probe:")
    assert (found.returncode, found.stdout.split()) == (0, ["input", line, "reply", reply])
    done = cli(root, "--session", NAME, line, reply)
    assert done.returncode == 0 and done.stdout == f"{line}\n{reply}\nmarked 2, already marked 0\n", done.stderr
    assert cli(root, "--session", NAME, line).stdout == "marked 0, already marked 1\n"
    assert PM.open_of(root, NAME) == []
    assert CU.store_count_since(root, NAME, 0, owner=OWNER) == 1
    c = PS.lines_of(root, NAME, cache)
    assert [s for i, s in zip(c.ids, c.shown, strict=True) if i in (line, reply)] == [False, False]
    assert thread(root, tmp_path / "none") == ["real words", "real answer"]
    bad = cli(root, "--session", NAME, "r:demo-chat:999")
    assert bad.returncode == 1 and "999" in bad.stderr


def shown(root, ids, cache):
    c = PS.lines_of(root, NAME, cache)
    return [s for i, s in zip(c.ids, c.shown, strict=True) if i in ids]


def test_unmark_brings_a_real_line_back_with_the_promise_the_mark_voided(tmp_path):
    root = state(tmp_path)
    turn(root, "real words", "real answer", T0)
    line, reply = turn(root, "more words", "[pre-answer] on it", T0 + 60_000)
    cache, both = {}, (line, reply)
    assert shown(root, both, cache) == [True, True]
    assert CU.store_count_since(root, NAME, 0, owner=OWNER) == 2
    assert cli(root, "--session", NAME, line, reply).returncode == 0
    assert shown(root, both, cache) == [False, False] and PM.open_of(root, NAME) == []
    assert CU.store_count_since(root, NAME, 0, owner=OWNER) == 1
    done = cli(root, "--unmark", "--session", NAME, line, reply)
    assert done.stdout == f"{line}\n{reply}\npromise open again: {reply}\nunmarked 2, not marked 0\n", done.stderr
    assert shown(root, both, cache) == [True, True]
    assert CU.store_count_since(root, NAME, 0, owner=OWNER) == 2
    assert thread(root, tmp_path / "none") == ["real words", "real answer", "more words", "on it"]
    [(_, rec)] = PM.open_of(root, NAME)
    assert rec["id"] == reply and "why" not in rec
    assert not any(r.get("test") for r in CS.lines(root, NAME))
    again = cli(root, "--unmark", "--session", NAME, line)
    assert again.stdout == "unmarked 0, not marked 1\n"
    assert cli(root, "--session", NAME, line).stdout.endswith("marked 1, already marked 0\n")      # the later one wins
    assert shown(root, both, cache) == [False, True]
    bad = cli(root, "--unmark", "--session", NAME, reply, "r:demo-chat:999")
    assert bad.returncode == 1 and "999" in bad.stderr


def test_unmark_of_lines_written_marked_shows_them_and_opens_the_promise(tmp_path):
    root = state(tmp_path)
    line, reply = turn(root, "words", "[pre-answer] on it", T0, test=True)
    assert PM.open_of(root, NAME) == []
    assert cli(root, "--unmark", "--session", NAME, line, reply).returncode == 0
    assert thread(root, tmp_path / "none") == ["words", "on it"]
    assert CU.store_count_since(root, NAME, 0, owner=OWNER) == 1
    [(_, rec)] = PM.open_of(root, NAME)
    assert rec["id"] == reply and rec["asked"]["id"] == line


def test_unmark_reopens_no_promise_of_a_refused_or_closed_reply(tmp_path):
    root = state(tmp_path)
    _, closed = turn(root, "words", "[pre-answer] on it", T0)
    [(path, _)] = PM.open_of(root, NAME)
    PM.close(root, path, PM.REMOVED, T0 + 10, PM.OWNER)
    _, refused = turn(root, "more", "[pre-answer] looking", T0 + 60_000)
    assert cli(root, "--session", NAME, closed, refused).returncode == 0
    CS.append(root, NAME, frm=NAME, to="user", kind="void", ref=refused, src="hook-stop")
    assert cli(root, "--unmark", "--session", NAME, closed, refused).returncode == 0
    assert PM.open_of(root, NAME) == []


def test_each_mark_and_unmark_line_says_who_wrote_it(tmp_path):
    root = state(tmp_path)
    line, _ = turn(root, "words", "answer", T0)
    reg = tmp_path / "reg"
    reg.mkdir()
    sid = "99999999-2222-3333-4444-555555555555"
    (reg / "0.json").write_text(json.dumps({"name": "demo-helper", "sessionId": sid}))
    row = {"id": "demo-helper", "name": "demo-helper", "state": "live", "transcripts": [{"id": sid}]}
    (root / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {"demo-helper": row}}))
    for flags, who in (((), sid), (("--unmark",), "unknown-conversation"), ((), None)):
        r = cli(root, *flags, "--session", NAME, line, SALA_REG_DIR=str(reg), CLAUDE_CODE_SESSION_ID=who)
        assert r.returncode == 0, r.stderr
    by = [r["by"] for r in CS._raw(root, NAME) if r.get("kind") == "test"]
    assert by == ["demo-helper", "conversation unknown-conversation", f"shell uid {os.getuid()}"]


def test_the_send_route_marks_a_test_line_before_it_types_it(tmux_env):
    register(tmux_env, tmux_env["pid"], tmux_env["pane"])
    client = TestClient(create_app(tmux_env["settings"]))
    url = f"/api/s/{tmux_env['pid']}/send"
    assert client.post(url, json={"text": "probe words", "test": "yes"}).status_code == 400
    r = client.post(url, json={"text": "probe words", "test": True})
    assert r.status_code == 200, r.text
    rows = CS.lines(tmux_env["settings"].sala_state_dir, f"s{tmux_env['pid']}")
    assert [(r["body"], r.get("test")) for r in rows] == [("probe words", True)]
    r = client.post(f"/api/outbox/s{tmux_env['pid']}", json={"text": "probe words", "test": True})
    assert r.status_code == 400 and "send" in json.loads(r.text)["error"]
