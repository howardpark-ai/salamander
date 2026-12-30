"""A session put to sleep for a move into a VM (`sala op sleep --only NAME --for-move VM`, the mark in `<sleep
dir>.moving/`) is not woken by the page, and a message held for it from before is sent to its conversation
once that runs in the VM.

The pane is a made-up screen (helpers_outbox_send.py); the VM is a stand-in for the two peer reads.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

from helpers_outbox_send import NAME, PANE, SID, env, until  # noqa: F401  (the fixture)

from sala_web import peers as PR
from sala_web import sessions as S


def mark(env) -> None:
    folder = env.settings.sleep_dir.parent / (env.settings.sleep_dir.name + ".moving")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / SID).write_text("vm-a\n")


def moved(env, rows: list, sent: list):
    env.row.unlink()
    sleeper = S.Session(pid=0, session_id=SID, name=NAME, cwd="/tmp", status="sleeping", tmux=f"me:@0.{PANE}",
                        sleeping="2026-11-26T01:00:00Z")
    env.monkeypatch.setattr(S, "read_sleeping_sessions", lambda settings, live: [sleeper])
    mark(env)
    env.monkeypatch.setenv("SALA_PEER_SEND", "on")

    async def listing(self):
        return {"rows": list(rows)}

    async def send(self, key, text):
        sent.append((key, text))
        return 200, {"ok": True}

    env.monkeypatch.setattr(PR.Collector, "listing", listing)
    env.monkeypatch.setattr(PR.Collector, "send", send)


def test_the_page_does_not_wake_it(env):
    moved(env, [], [])
    r = env.client.post("/api/wake", json={"name": NAME, "how": "send"})
    assert r.status_code == 409 and "not woken here" in r.json()["error"], r.text


def test_a_message_held_from_before_the_move_goes_to_the_session_in_the_vm(env):
    rows: list = []
    sent: list = []
    moved(env, rows, sent)
    (env.settings.sleep_dir.parent / (env.settings.sleep_dir.name + ".moving") / SID).unlink()
    m = env.post("before the move").json()["message"]
    mark(env)
    time.sleep(0.4)
    assert (m["state"], m["reason"]) == ("held", "asleep") and sent == []
    rows.append({"machine": "vm-a", "sessionId": SID, "key": "vm-a:x", "sleeping": None})
    assert until(lambda: [x["state"] for x in env.msgs()] == ["delivered"])
    time.sleep(0.4)
    assert sent == [("vm-a:x", "before the move")] and env.pane.submitted == []


def test_the_watch_never_wakes_it_for_a_waiting_line(tmp_path):
    """lib/wrapup.sh wake_candidates: two sleepers with a line each, one marked for a move long ago."""
    root = Path(__file__).resolve().parents[2]
    sleep_dir, inbox = tmp_path / "sleeping", tmp_path / "inbox"
    for d in (sleep_dir, tmp_path / "sleeping.moving", inbox / "msg"):
        d.mkdir(parents=True)
    rows = []
    for name, uid in (("ada", "aaaa-0001"), ("bea", "bbbb-0002")):
        (sleep_dir / uid).write_text(f"2026-11-26T01:00:00Z {name}\n")
        rows.append(f"{name}\t{uid}\t{name}\t/srv/demo\n")
        (inbox / "msg" / f"{name}.json").write_text(json.dumps({"to": name, "text": "hello"}))
    mark = tmp_path / "sleeping.moving" / "aaaa-0001"
    mark.write_text("vm-a\n")
    os.utime(mark, (0, 0))
    (tmp_path / "pane-map").write_text("".join(rows))
    script = f'. "{root}/lib/common.sh"; . "{root}/lib/wrapup.sh"; SALA_SIDECAR="{tmp_path}/pane-map"; wake_candidates'
    env_ = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "SALA_ROOT": str(root), "SALA_SLEEP_DIR": str(sleep_dir),
            "SALA_STACKSHOT_INBOX": str(inbox), "SALA_INBOX_MODE": "local", "SALA_TMUX_SOCKET": str(tmp_path / "tmux")}
    got = subprocess.run(["bash", "-c", script], env=env_, capture_output=True, text=True, timeout=60)
    assert [line.split("\t")[0] for line in got.stdout.splitlines()] == ["bea"], got.stdout + got.stderr
