"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import pytest
import stat
import sys
from sala_web import sessions as S
from sala_web.config import Settings

from helpers_board_items_ui import wait_for

SLEEP_UUID = "7e0b1d52-0a6c-4f1e-9d77-5b1c3a2f9e10"

LIVE_UUID = "c0ffee00-0000-4000-8000-0000000000aa"

SINCE = "2026-11-22T06:10:00Z"             # 15:10 KST; the test zone (conftest: SALA_TZ) is Dubai, +04

OP = "1760600000-4242"

NAME = "demo-sleeper"

STUB = r'''#!@@PY@@
"""pytest's stand-in for sala (web/tests/test_sleeping_sessions.py): records its argv, answers as the queue does in the mode the test set."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
try:
    mode = open(os.path.join(HERE, "wake-mode"), encoding="utf-8").read().strip() or "queued"
except OSError:
    mode = "queued"
with open(os.path.join(HERE, "wake-record.jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps({"argv": sys.argv[1:]}) + "\n")
if mode == "queued":
    print("queued op @@OP@@: wake demo-sleeper")
elif mode == "awake":
    print("demo-sleeper: not sleeping, nothing to wake")
elif mode == "refused":
    print("refused: the words are not the owner's", file=sys.stderr)
    sys.exit(3)
else:
    print("something else entirely")
'''


class Wake:
    """The stand-in `sala`, the sala state directory (markers, pane map, ops) and helpers to make a sleeper."""

    def __init__(self, tmp_path):
        self.dir = tmp_path / "wakebin"
        self.dir.mkdir()
        self.cmd = self.dir / "sala"
        self.cmd.write_text(STUB.replace("@@PY@@", sys.executable).replace("@@OP@@", OP))
        self.cmd.chmod(self.cmd.stat().st_mode | stat.S_IXUSR)
        self.state = tmp_path / "sala-state"
        (self.state / "sleeping").mkdir(parents=True)
        (self.state / "ops").mkdir()
        self.pane_map = self.state / "pane-map.tsv"
        self.pane_map.write_text("")

    def mode(self, m: str) -> None:
        (self.dir / "wake-mode").write_text(m)

    def sleeper(self, uuid: str = SLEEP_UUID, name: str = NAME, when: str = SINCE, cwd: str = "/w/work-a", mapped: bool = True) -> None:
        (self.state / "sleeping" / uuid).write_text(f"{when} {name}\n")
        if mapped:
            with self.pane_map.open("a", encoding="utf-8") as f:
                f.write(f"{name}\t{uuid}\t{name}\t{cwd}\n")

    def wake_up(self, uuid: str = SLEEP_UUID) -> None:
        (self.state / "sleeping" / uuid).unlink(missing_ok=True)

    def op(self, state: str, result: str = "") -> None:
        (self.state / "ops" / f"{OP}.op").write_text(f"verb=wake\nstate={state}\nresult={result}\nfrom=sala-web\ntime=1760600000\narg=x\n")

    def wakes(self) -> list[list[str]]:
        """The `op wake` calls only: a page also asks sala for its lane names and the like."""
        return [a for a in self.records() if a[:2] == ["op", "wake"]]

    def records(self) -> list[list[str]]:
        p = self.dir / "wake-record.jsonl"
        return [json.loads(l)["argv"] for l in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


@pytest.fixture
def wake(tmp_path, monkeypatch) -> Wake:
    w = Wake(tmp_path)
    monkeypatch.setenv("SALA_WEB_SALA_CMD", str(w.cmd))
    monkeypatch.setenv("SALA_WEB_SALA_STATE", str(w.state))
    monkeypatch.delenv("SALA_SLEEP_DIR", raising=False)
    monkeypatch.delenv("SALA_SIDECAR", raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-sala-config"))   # a setting in the machine's own config must not move the markers
    return w


def settings_for(tmp_path, wake: Wake, live: list[dict] | None = None) -> Settings:
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True, exist_ok=True)
    (claude / "projects").mkdir(exist_ok=True)
    for d in live or []:
        (claude / "sessions" / f"{d['pid']}.json").write_text(json.dumps(d))
    return Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, tmux_socket_name="salaweb-pytest-unused",
                    roles_cmd=["false"], sala_cmd=[str(wake.cmd)], sala_state_dir=wake.state)


@pytest.fixture(autouse=True)
def no_tmux_names(monkeypatch):
    monkeypatch.setattr(S, "live_tmux_names", lambda: {})
    monkeypatch.setattr(S, "proc_lane", lambda _pid: "subscription-1")


def live_row(pid: int, name: str, sid: str) -> dict:
    return {"pid": pid, "sessionId": sid, "name": name, "cwd": "/w/live-a", "status": "idle", "tmux": f"{name}:@1.%1",
            "procStart": S.proc_start(pid)}


# ── the browser ─────────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def slept(wake, served):
    """The served app, with one sleeper beside its live fake session; the sleeper is made after the app starts (the lists are read per request)."""
    wake.sleeper()
    return served


LIST_READY = "!!document.querySelector('#session-list .sess')"   # the old page's own sidebar list
V3_READY = "state.byName.size > 0"   # the v3 page draws no such list (its rail is Advanced's): the sessions the page has read


def open_page(browser, served, hash_: str = "", ready: str = V3_READY) -> None:
    browser.send("Page.enable")
    browser.send("Emulation.setDeviceMetricsOverride", {"width": 1100, "height": 800, "deviceScaleFactor": 1, "mobile": False})
    browser.send("Page.navigate", {"url": served["url"] + "/" + hash_})
    assert wait_for(browser, f"document.readyState === 'complete' && typeof loadSessions === 'function' && {ready}")

SIDEBAR_ROW = ("(() => { const r = [...document.querySelectorAll('#session-list .sess')].find(e => e.querySelector('.label').textContent === %s);"
               " return r ? { dot: r.querySelector('.dot').className, tag: (r.querySelector('.slp') || {}).textContent || '', title: r.title } : null; })()")

LIST_ROW = ("(() => { const r = [...document.querySelectorAll('#list-rows .v3-list-row')].find(e => e.dataset.key === %s);"
            " return r ? { dot: r.querySelector('.dot').className, asleep: r.classList.contains('v3-list-asleep') } : null; })()")   # the v3 Session list (#list, Advanced)
