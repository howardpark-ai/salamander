"""A second machine's sessions, read-only (remote.py, remoteread.py, contrib/remote-read-install.py).

What a wrong answer costs: a key that can run more than the two reads is a shell on the other machine; a remote row an
action reaches acts on a local session of the same name; a list that waits on SSH freezes the screen when the other
machine is away."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from conftest import NAME, transcript_line
from helpers_remote_sessions import (FAR_NAME, FORCED, LABEL, LIVE_ID, SLEEP_ID, UNLISTED_ID, Far, configure,
                                     conversation)

INSTALL = Path(__file__).resolve().parents[1] / "contrib" / "remote-read-install.py"
PUB = "ssh-ed25519 " + "AAAA" + "b" * 40


@pytest.fixture
def far(tmp_path):
    f = Far(tmp_path)
    f.live()
    f.sleeper()
    f.transcript(LIVE_ID, conversation(6))
    f.transcript(SLEEP_ID, conversation(2))
    f.transcript(UNLISTED_ID, conversation(2))
    return f


@pytest.fixture
def remote(served, far, monkeypatch):
    configure(served, far, monkeypatch)
    return served


def ask(served, path: str, body: dict | None = None):
    data = None if body is None else json.dumps(body).encode()
    headers = {} if body is None else {"Content-Type": "application/json"}
    req = urllib.request.Request(served["url"] + path, data=data, headers=headers,
                                 method="GET" if body is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, None


def rows(served) -> list[dict]:
    status, doc = ask(served, "/api/overview")
    assert status == 200
    return doc["sessions"]


def rows_with_remote(served) -> list[dict]:
    end = time.monotonic() + 15
    while time.monotonic() < end:
        got = rows(served)
        if any(r.get("remote") for r in got):
            return got
        time.sleep(0.1)
    raise AssertionError("no remote row appeared")


def forced(far: Far, command: str):
    env = {"PATH": "/nonexistent", "HOME": str(far.dir), "SALA_CONFIG": "/nonexistent/config",
           "SSH_ORIGINAL_COMMAND": command, "SALA_WEB_CLAUDE_DIR": str(far.claude),
           "SALA_WEB_SALA_STATE": str(far.state)}
    return subprocess.run([sys.executable, "-I", str(FORCED)], env=env, capture_output=True, text=True, timeout=60)


# ── the forced command ──────────────────────────────────────────────────────────────────────────────────────
def test_the_forced_command_lists_and_reads_listed_sessions_only(far):
    listed = json.loads(forced(far, "list").stdout)["sessions"]
    got = {(r["sessionId"], r["name"], r["status"]) for r in listed}
    assert got == {(LIVE_ID, FAR_NAME, "busy"), (SLEEP_ID, NAME, "sleeping")}
    page = json.loads(forced(far, f"read {LIVE_ID} 2").stdout)
    assert [m["blocks"][0]["text"] for m in page["messages"]] == ["far line 4", "far line 5"] and not page["start"]
    older = json.loads(forced(far, f"read {LIVE_ID} 10 {page['before']}").stdout)
    assert [m["blocks"][0]["text"] for m in older["messages"]] == [f"far line {i}" for i in range(4)]
    assert older["start"]
    assert json.loads(forced(far, f"read {LIVE_ID} 10 7").stdout) == {"error": "cursor"}
    assert json.loads(forced(far, f"read {UNLISTED_ID} 5").stdout) == {"error": "session"}  # on disk, not listed
    assert json.loads(forced(far, "read ffffffff 5").stdout) == {"error": "session"}


@pytest.mark.parametrize("command", [
    "", "ls", "list ", "list; id", "list\n", "list && id", "read", f"read {LIVE_ID}", f"read {LIVE_ID} 0",
    f"read {LIVE_ID} 2001", f"read {LIVE_ID} 5 -1", f"read {LIVE_ID} 5 1 x", f"read {LIVE_ID} 5\n",
    f"read {LIVE_ID} $(id)", "read ../../../etc/passwd 5", f"read ../{LIVE_ID} 5", "read * 5",
    "cat /etc/passwd", "scp -t /tmp", "internal-sftp"])
def test_the_forced_command_refuses_everything_else(far, command):
    r = forced(far, command)
    assert (r.returncode, r.stdout, r.stderr) == (2, "", "refused\n")


# ── the screen ──────────────────────────────────────────────────────────────────────────────────────────────
def test_off_unless_configured(served, far):
    served["settings"].ssh_cmd = [str(far.ssh)]
    assert [r["name"] for r in rows(served)] == [NAME]
    time.sleep(0.5)
    assert ask(served, f"/api/remote/{LABEL}:{LIVE_ID}/transcript")[0] == 404
    assert far.asked() == []


def test_remote_rows_join_the_list_under_their_own_keys(remote, far):
    got = rows_with_remote(remote)
    mine = [r for r in got if not r.get("remote")]
    theirs = {r["key"]: r for r in got if r.get("remote")}
    assert [r["name"] for r in mine] == [NAME] and "key" not in mine[0]
    assert set(theirs) == {f"{LABEL}:{LIVE_ID}", f"{LABEL}:{SLEEP_ID}"}
    same_name = theirs[f"{LABEL}:{SLEEP_ID}"]
    assert [same_name[k] for k in ("name", "pid", "status", "remote")] == [NAME, 0, "sleeping", LABEL]
    assert theirs[f"{LABEL}:{LIVE_ID}"]["status"] == "working"
    # the sidebar's list, which unread marks, pickers and notifications read, stays this machine's
    assert [s["name"] for g in ask(remote, "/api/sessions")[1]["groups"] for s in g["sessions"]] == [NAME]
    argv = far.asked()[0]
    assert argv[-2:] == ["far.example.test", "list"] and argv[:2] == ["-F", "/dev/null"]
    for option in ("IdentitiesOnly=yes", "BatchMode=yes", "StrictHostKeyChecking=yes", "IdentityAgent=none"):
        assert option in argv


def test_a_remote_conversation_is_read_page_by_page(remote, far):
    status, d = ask(remote, f"/api/remote/{LABEL}:{LIVE_ID}/transcript?n=2")   # before any list was asked for
    assert status == 200
    assert d["session"] == {"name": FAR_NAME, "sessionId": LIVE_ID, "remote": LABEL, "key": f"{LABEL}:{LIVE_ID}"}
    assert [m["blocks"][0]["text"] for m in d["messages"]] == ["far line 4", "far line 5"]
    status, older = ask(remote, f"/api/remote/{LABEL}:{LIVE_ID}/transcript?before={d['before']}")
    assert status == 200 and older["start"] and len(older["messages"]) == 4
    assert ask(remote, f"/api/remote/{LABEL}:{LIVE_ID}/transcript?before=7")[0] == 400
    assert ask(remote, f"/api/remote/{LABEL}:{LIVE_ID}/transcript?before=x")[0] == 400
    for key in (f"other:{LIVE_ID}", f"{LABEL}:{UNLISTED_ID}", LIVE_ID, f"{LABEL}:..%2Fx"):
        assert ask(remote, f"/api/remote/{key}/transcript")[0] == 404, key


def test_pictures_are_left_out(remote, far):
    picture = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "aGk="}}
    far.transcript(LIVE_ID, [transcript_line("user", [picture, {"type": "text", "text": "look"}], "far-img")])
    d = ask(remote, f"/api/remote/{LABEL}:{LIVE_ID}/transcript")[1]
    assert [b["kind"] for b in d["messages"][0]["blocks"]] == ["text"]
    assert "api/image/" not in json.dumps(d)


@pytest.mark.parametrize("mode", ["down", "slow"])
def test_an_unreachable_machine_leaves_the_local_list_as_it_was(remote, far, mode, monkeypatch):
    from sala_web import remote as RM
    monkeypatch.setattr(RM, "LIST_TIMEOUT", 1.0)
    far.mode(mode)
    began = time.monotonic()
    assert [r["name"] for r in rows(remote)] == [NAME]
    assert [r["name"] for r in rows(remote)] == [NAME]
    assert time.monotonic() - began < 5
    assert ask(remote, f"/api/remote/{LABEL}:{LIVE_ID}/transcript")[0] == 502


def test_the_last_answer_stands_while_the_machine_is_away(remote, far, monkeypatch):
    from sala_web import remote as RM
    rows_with_remote(remote)
    monkeypatch.setattr(RM, "LIST_EVERY", 0.0)
    far.mode("down")
    for _ in range(3):
        assert sum(bool(r.get("remote")) for r in rows(remote)) == 2
        time.sleep(0.2)
    monkeypatch.setattr(RM, "LIST_KEEP", 0.0)
    assert not any(r.get("remote") for r in rows(remote))


def test_each_remote_read_is_one_log_line_without_content(remote, far, caplog):
    caplog.set_level(logging.INFO, logger="sala_web")
    assert ask(remote, f"/api/remote/{LABEL}:{LIVE_ID}/transcript")[0] == 200
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("remote read ")]
    wanted = [f"remote read kind={kind} outcome=ok" for kind in ("list", "read")]
    assert [x.split(" ms=")[0] for x in lines] == wanted
    assert not any("far line" in x or LIVE_ID in x for x in lines)


def test_no_action_reaches_a_remote_row(remote, far):
    rows_with_remote(remote)
    key = f"{LABEL}:{SLEEP_ID}"   # its name is the local session's too
    n = len(far.asked())
    for path, body in [(f"/api/outbox/{key}", {"text": "hi", "cid": "c-remote-1"}),
                       (f"/api/outbox/{key}/m1/cancel", {}), (f"/api/outbox/{key}/m1/edit", {}),
                       ("/api/read", {"name": key}), ("/api/wake", {"name": key, "how": "button"}),
                       ("/api/s/0/send", {"text": "hi"}), ("/api/s/0/stop", {}), ("/api/s/0/send-now", {})]:
        status, _ = ask(remote, path, body)
        assert status >= 400, (path, status)
    assert len(far.asked()) == n


# ── the install piece ───────────────────────────────────────────────────────────────────────────────────────
def install(home: Path, pub: str):
    f = home / "key.pub"
    f.write_text(pub + "\n")
    return subprocess.run([sys.executable, str(INSTALL), str(f)], env={**os.environ, "HOME": str(home)},
                          capture_output=True, text=True, timeout=60)


def test_the_install_writes_one_restricted_line_and_keeps_the_others(tmp_path):
    keys = tmp_path / ".ssh" / "authorized_keys"
    keys.parent.mkdir()
    keys.write_text("ssh-ed25519 " + "AAAA" + "z" * 40 + " someone\n")
    assert install(tmp_path, PUB + " any comment").stdout == "written\n"
    once = keys.read_text()
    assert install(tmp_path, PUB).stdout == "unchanged\n"
    assert keys.read_text() == once and keys.stat().st_mode & 0o777 == 0o600
    other, line = once.splitlines()
    assert other.endswith(" someone")
    assert line.startswith('restrict,command="') and line.endswith(f'remoteread.py" {PUB} sala-remote-read')
    assert " -I " in line.split('"')[1]


@pytest.mark.parametrize("pub", [PUB + "\n" + PUB, "not a key", 'command="x" ' + PUB])
def test_the_install_refuses_what_is_not_one_public_key(tmp_path, pub):
    assert install(tmp_path, pub).returncode == 1
    assert not (tmp_path / ".ssh" / "authorized_keys").exists()


def test_the_install_refuses_a_key_another_line_already_grants(tmp_path):
    keys = tmp_path / ".ssh" / "authorized_keys"
    keys.parent.mkdir()
    keys.write_text(PUB + " full\n")
    assert install(tmp_path, PUB).returncode == 1
    assert keys.read_text() == PUB + " full\n"
