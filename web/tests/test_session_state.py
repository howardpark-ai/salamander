"""The session report (lib/agentstate.py, docs/stackshot-contracts.md interface 50): what a machine with its own key
posts, each of its limits, and that the heartbeat posts nothing else with it on. All values are invented."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).parent / "fixtures"
spec = importlib.util.spec_from_file_location("sala_agentstate_report", ROOT / "lib" / "agentstate.py")
AS = importlib.util.module_from_spec(spec)
spec.loader.exec_module(AS)

SID = "11111111-2222-3333-4444-555555555555"
NOW = 1_800_000_000
WORDS = "INVENTED-WORDS"
KEY = "ssk_" + "invented-key-for-tests".ljust(43, "x")


def screen(name: str) -> str:
    """A fixture as `capture-pane -p` gives it: no escapes."""
    return re.sub(r"\x1b\[[0-9;]*m", "", (FIXTURES / name).read_text(encoding="utf-8"))


def row(name: str, sid: str = SID, **more) -> dict:
    return {"name": name, "state": "live", "transcripts": [{"id": sid}], "role": WORDS, "project": WORDS,
            "cwd": "/w/" + WORDS, **more}


def pane(name: str, status: str = "busy", sid: str = SID, **more) -> dict:
    return {"ids": [sid], "sessionId": sid, "name": name, "kind": "interactive", "status": status,
            "since": (NOW - 90) * 1000, "at": (NOW - 5) * 1000, "title": WORDS, **more}


STARTED = NOW - 500          # when the running process started, unless a test says otherwise


RULE = "─" * 60
BOX = f"{RULE}\n❯ \n{RULE}\n  ? for shortcuts\n"


def footed(line: str) -> str:
    return f"{RULE}\n❯ \n{RULE}\n  {line}\n"


def report(tmp_path, rows, panes, shown: str | None = None, moving: str = "", launched: str = "",
           find=lambda name: None) -> dict:
    return AS.session_report(rows, panes, NOW + 0.7, [str(tmp_path)], lambda p: shown, moving,
                             find=find, facts=lambda pid: (STARTED, launched))


def stamp(t: int) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))


def turn(mode, at: int = NOW - 100, **more) -> dict:
    return {"type": "user", "permissionMode": mode, "timestamp": stamp(at), **more}


def transcript(tmp_path, *lines: dict, sid: str = SID) -> None:
    (tmp_path / "proj").mkdir(exist_ok=True)
    (tmp_path / "proj" / f"{sid}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))


def test_the_body_holds_these_fields_and_no_words(tmp_path):
    transcript(tmp_path, turn("plan", message={"content": WORDS}),
               {"type": "ai-title", "title": WORDS})
    got = report(tmp_path, [row("d1")], [pane("d1", "waiting")], screen("capture-dialog.txt"))
    assert got == {"schema": 1, "written": NOW, "sessions": {
        "d1": {"mode": "plan", "activity": "working", "since": NOW - 90, "window": "permission"}}}
    assert WORDS not in AS.dump(got) and "hostname" not in AS.dump(got)


def test_the_value_lists():
    assert AS.MODES == ("default", "acceptEdits", "plan", "auto", "bypassPermissions", "dontAsk", "unknown")
    assert set(AS.ACTIVITY.values()) == {"working", "idle"}       # "asleep" is a sleeper's
    assert AS.WINDOWS == ("none", "permission", "question", "other", "startup", "unknown")


@pytest.mark.parametrize("status,activity", [("busy", "working"), ("waiting", "working"), ("idle", "idle"),
                                             ("shell", "idle")])
def test_activity(tmp_path, status, activity):
    assert report(tmp_path, [row("a")], [pane("a", status)])["sessions"]["a"]["activity"] == activity


def test_a_status_sala_does_not_know_is_reported_as_unknown(tmp_path):
    for status in ("", "compacting", WORDS):
        got = report(tmp_path, [row("a")], [pane("a", status)])
        assert got["sessions"]["a"]["activity"] == "unknown" and WORDS not in AS.dump(got)
    assert report(tmp_path, [row("a")], [])["sessions"] == {}          # no pane and not asleep


@pytest.mark.parametrize("name", ["a b", "é", "-a1", "b" * 65, "c/d", ""])
def test_a_name_that_is_no_name_is_left_out(tmp_path, name):
    assert report(tmp_path, [row(name)], [pane(name)])["sessions"] == {}


def test_two_rows_of_one_name_and_a_retired_row_are_left_out(tmp_path):
    rows = [row("a"), row("a", "2" * 36), row("g1", "3" * 36, state="retired")]
    assert report(tmp_path, rows, [pane("a"), pane("g1", sid="3" * 36)])["sessions"] == {}


@pytest.mark.parametrize("recorded,sent", [("default", "default"), ("acceptEdits", "acceptEdits"),
                                           ("auto", "auto"), ("bypassPermissions", "bypassPermissions"),
                                           ("dontAsk", "dontAsk"), ("manual", "default"), (WORDS, "unknown"),
                                           (["x"], "unknown")])
def test_mode_is_of_the_list(tmp_path, recorded, sent):
    transcript(tmp_path, turn("plan"), {"type": "permission-mode", "permissionMode": "plan"},
               {"type": "permission-mode", "permissionMode": recorded},
               {"type": "permission-mode", "permissionMode": "plan", "isSidechain": True},
               {"type": "assistant", "permissionMode": "plan"})
    assert report(tmp_path, [row("a")], [pane("a")])["sessions"]["a"]["mode"] == sent


def test_mode_is_unknown_with_no_record(tmp_path):
    assert AS.permission_mode(SID, [str(tmp_path)], STARTED) == "unknown"
    assert AS.permission_mode("../*", [str(tmp_path)], STARTED) == "unknown"


def mode_of(tmp_path, shown: str | None = None, launched: str = "") -> str:
    return report(tmp_path, [row("a")], [pane("a", "idle")], shown, launched=launched)["sessions"]["a"]["mode"]


def test_relaunched_with_no_turn_since(tmp_path):
    transcript(tmp_path, turn("auto", STARTED - 60), {"type": "permission-mode", "permissionMode": "auto"})
    assert mode_of(tmp_path, footed("⏵⏵ bypass permissions on (shift+tab to cycle)")) == "bypassPermissions"
    assert mode_of(tmp_path, launched="bypassPermissions") == "bypassPermissions"      # no screen to read
    assert mode_of(tmp_path) == "unknown"                                              # the old record is never used


def test_the_footer_beats_the_transcript_and_the_launch(tmp_path):
    transcript(tmp_path, turn("auto", STARTED + 60))
    assert mode_of(tmp_path, footed("⏸ plan mode on · ← for agents"), "bypassPermissions") == "plan"
    assert mode_of(tmp_path, None, "bypassPermissions") == "auto"                      # the record beats the launch


def test_a_record_with_no_time_counts_after_one_the_process_wrote(tmp_path):
    transcript(tmp_path, turn("auto", STARTED - 60), {"type": "system", "timestamp": stamp(STARTED + 5)},
               {"type": "permission-mode", "permissionMode": "plan"})
    assert mode_of(tmp_path) == "plan"


@pytest.mark.parametrize("line,mode", [
    ("⏵⏵ bypass permissions on", "bypassPermissions"), ("⏵⏵ accept edits on (shift+tab to cycle)", "acceptEdits"),
    ("⏵⏵ auto mode on (shift+tab to cycle) · esc to interrupt", "auto"), ("⏸ plan mode on", "plan"),
    ("⏸ manual mode on · ← for agents", "default"), ("⏵⏵ don't ask on", "dontAsk"),
    # no mode words: the hint line stands in every mode, so it says nothing
    ("? for shortcuts", "unknown"), ("! for shell mode", "unknown"), ("the words auto mode on", "unknown"),
])
def test_the_footer_s_mode_words(tmp_path, line, mode):
    assert mode_of(tmp_path, footed(line)) == mode


def test_mode_words_in_the_conversation_never_count(tmp_path):
    quoted = f"● a reply\n  ⏵⏵ bypass permissions on\n  {RULE}\n  ❯ \n  {RULE}\n  ⏵⏵ bypass permissions on\n"
    assert mode_of(tmp_path, quoted + footed("? for shortcuts")) == "unknown"
    assert mode_of(tmp_path, quoted) == "unknown"


def test_stuck_at_a_startup_window(tmp_path):
    never = row("a", transcripts=[])
    found = {"tmux": "%1", "pid": 7}
    got = report(tmp_path, [never], [], TRUST, find=lambda name: found if name == "a" else None)
    assert got["sessions"] == {"a": {"mode": "unknown", "activity": "unknown", "since": STARTED, "window": "startup"}}
    assert report(tmp_path, [never], [], TRUST)["sessions"] == {}                      # nothing runs: no row


def test_a_running_session_the_cli_has_not_recorded_has_a_row(tmp_path):
    got = report(tmp_path, [row("a", transcripts=[], sleeping="2027-01-01T00:00:00Z")], [], None,
                 find=lambda name: {"tmux": "%1", "pid": 7})
    assert got["sessions"] == {"a": {"mode": "unknown", "activity": "unknown", "since": None, "window": "unknown"}}


def test_an_unrecorded_session_at_any_window_is_at_startup(tmp_path):
    asked = f"{RULE}\n Some warning\n ❯ 1. Yes\n   2. No\n\n Enter to confirm · Esc to cancel\n"
    assert AS.window_kind(asked) == "other"

    def said(panes, shown):
        got = report(tmp_path, [row("a", transcripts=[])], panes, shown, launched="plan",
                     find=lambda name: {"tmux": "%1", "pid": 7})["sessions"]["a"]
        return got["window"], got["mode"]

    assert said([], asked) == ("startup", "unknown")
    assert said([], BOX) == ("none", "plan") and said([], "$ ls\n") == ("unknown", "plan")
    assert said([pane("a", pid=8)], asked) == ("other", "plan")           # the CLI has recorded it: it got past startup
    assert said([pane("b", pid=7, sid="2" * 36)], asked) == ("other", "plan")    # recorded under another name


def test_the_running_process_s_start_and_launch_mode():
    for flags, mode in ((["--permission-mode", "plan"], "plan"), (["--permission-mode=manual"], "default"),
                        (["--permission-mode", "auto", "--dangerously-skip-permissions"], "bypassPermissions"),
                        (["--permission-mode", WORDS], ""), ([], "")):
        child = subprocess.Popen(["python3", "-c", "import time; time.sleep(30)", *flags])
        try:
            started, launched = AS.process_facts(child.pid)
            assert launched == mode and abs(started - time.time()) < 5
        finally:
            child.kill()
            child.wait()
    assert AS.process_facts(0) == (None, "")


@pytest.mark.skipif(not (shutil.which("tmux") and Path("/proc/self/stat").exists()), reason="needs tmux and /proc")
def test_a_running_claude_is_found_in_its_tmux_session(tmp_path):
    fake = tmp_path / "claude"
    shutil.copy(os.path.realpath("/bin/sh"), fake)      # a shell: it waits for a line, under its copy's name
    sock = str(tmp_path / "s")
    tmux = ["tmux", "-S", sock, "-f", "/dev/null"]
    try:
        subprocess.run([*tmux, "new-session", "-d", "-s", "a", f"{fake} -c 'read x'; true"], check=True)
        subprocess.run([*tmux, "new-session", "-d", "-s", "b", "sleep 30"], check=True)
        find = AS.unrecorded(sock)
        for _ in range(100):
            got = find("a")
            if got:
                break
            time.sleep(0.05)
            find = AS.unrecorded(sock)
        assert got and os.readlink(f"/proc/{got['pid']}/exe") == str(fake)
        assert AS.screens(sock)(got) is not None
        assert find("b") is None and find("c") is None
    finally:
        subprocess.run([*tmux, "kill-server"], capture_output=True)


def test_since_is_when_the_status_changed_never_the_last_write(tmp_path):
    silent = pane("a")
    del silent["since"]
    assert report(tmp_path, [row("a")], [silent])["sessions"]["a"]["since"] is None


def test_a_sleeper_and_one_moved_to_a_vm(tmp_path):
    rows = [row("n1", sleeping="2027-01-01T00:00:00Z")]
    moving = tmp_path / "sleeping.moving"
    assert report(tmp_path, rows, [], moving=str(moving))["sessions"] == {
        "n1": {"mode": "unknown", "activity": "asleep", "since": 1798761600, "window": "unknown"}}
    moving.mkdir()
    (moving / SID).write_text("vm-a\n")
    assert report(tmp_path, rows, [], moving=str(moving))["sessions"] == {}


TRUST = (f"$ claude\n{RULE}\n Trust this folder?\n\n /w/demo\n\n Some words about it.\n\n ❯ No, exit\n"
         "   Yes, I trust this folder\n\n Enter to confirm · esc to cancel\n")
TRUST_BOXED = ("╭──────────────╮\n│ Do you trust the files in this folder? │\n│ /w/demo │\n│ ❯ 1. Yes, proceed │\n"
               "│   2. No, exit │\n╰──────────────╯\n  Enter to confirm · Esc to exit\n")


@pytest.mark.parametrize("shown,kind", [
    (screen("capture-empty.txt"), "none"),
    (screen("capture-content.txt"), "none"),
    (screen("capture-fleet-busy.txt"), "none"),
    (BOX, "none"),
    (screen("capture-dialog.txt"), "permission"),
    (screen("capture-ask-multi.txt"), "question"),
    (screen("capture-ask-multi-submit.txt"), "question"),
    (screen("synthetic-ask-preview.txt"), "question"),
    (screen("capture-overlay-model-picker.txt"), "other"),
    (screen("capture-overlay-history-search.txt"), "other"),
    (screen("capture-overlay-transcript.txt"), "other"),
    (TRUST, "startup"),
    (TRUST_BOXED, "startup"),
    # the question quoted above an input box, or in another window, is no startup window
    (TRUST.replace(RULE, "  " + RULE) + BOX, "unknown"),
    (f"{RULE}\n Trust this folder?\n ❯ 1. Yes\n   2. No\n\n Esc to cancel\n", "other"),
    # a window over an input box left under it, and one not recognised: never "none"
    (f"Teach auto mode?\n ❯ 1. Yes\n   2. Not now\n\n Enter to confirm · Esc to cancel\n{BOX}", "unknown"),
    ("A window nobody knows\n  [ OK ]\n", "unknown"),
    ("$ ls\n", "unknown"),
    ("", "unknown"),
    (None, "unknown"),
])
def test_window_kind(shown, kind):
    assert AS.window_kind(shown) == kind


def test_a_waiting_session_is_never_said_to_have_no_window(tmp_path):
    assert report(tmp_path, [row("a")], [pane("a", "waiting")], BOX)["sessions"]["a"]["window"] == "unknown"
    assert report(tmp_path, [row("a")], [pane("a", "busy")], None)["sessions"]["a"]["window"] == "unknown"


def test_a_screen_is_read_only_from_the_session_s_own_pane(tmp_path):
    read = AS.screens(str(tmp_path / "no-tmux-server"))
    assert read({"tmux": "x:@0.%0", "pid": os.getpid()}) is None


# --- helpers ----------------------------------------------------------------------------------------------------------


def tie(*subs: dict, error: Exception | None = None):
    """stackshot's subagent_tie, as far as the report uses it."""
    def running(sid, roots, now):
        if error:
            raise error
        return list(subs)
    return SimpleNamespace(running=running, RUNNING_S=5400.0)


def sub(description: str = "", brief: str = "", **more) -> dict:
    return {"id": "x", "description": description, "brief": brief, "at": NOW, **more}


def helpers(tmp_path, module, status: str = "busy"):
    got = AS.session_report([row("a")], [pane("a", status)], NOW, [str(tmp_path)], lambda p: None,
                            facts=lambda pid: (STARTED, ""), tie=module)
    assert WORDS not in AS.dump(got)
    return got["sessions"]["a"].get("helpers")


def test_helpers_are_a_count_and_item_ids_and_no_words(tmp_path):
    subs = (sub(f"{WORDS} sample#1", f"{WORDS} (sample#2), sample#1. owner/repo#3 x#0 #4 sample#5x"
                                  " PR#12 C#9 Sample#8 9sample#9"),
            sub(WORDS, "x" * 3000 + " other#7"))
    assert helpers(tmp_path, tie(*subs)) == {"count": 2, "items": ["sample#1", "sample#2", "other#7"]}
    assert helpers(tmp_path, tie()) == {"count": 0, "items": []}


def test_helpers_are_bounded(tmp_path):
    many = [sub(f"sample#{n}") for n in range(1, 131)]
    assert helpers(tmp_path, tie(*many)) == {"count": 100, "items": [f"sample#{n}" for n in range(1, 21)]}


def test_a_quiet_helper_counts_in_a_turn_only(tmp_path):
    quiet = tie(sub("sample#1", quiet=True))
    assert helpers(tmp_path, quiet) == {"count": 1, "items": ["sample#1"]}
    assert helpers(tmp_path, quiet, "idle") == {"count": 0, "items": []}


@pytest.mark.parametrize("module,status", [
    (None, "busy"), (tie(error=ValueError(WORDS)), "busy"), (tie(sub(unreadable=True)), "busy"),
    (tie(), "waiting"), (tie(), WORDS),
])
def test_helpers_that_are_not_known_are_left_out(tmp_path, module, status):
    assert helpers(tmp_path, module, status) is None


def test_a_server_that_refuses_helpers_gets_the_report_without_them(send, tmp_path, monkeypatch):
    subs = [sub("sample#1")]
    monkeypatch.setattr(AS, "load_tie", lambda checkout: tie(*subs))
    send.env["HB_AS_CHECKOUT"] = str(tmp_path)
    (tmp_path / "old").write_text("")
    assert send(0) == 2
    assert ["helpers" in p["sessions"]["a"] for p in posts(tmp_path)] == [True, False]
    subs.append(sub("sample#2"))
    assert send(60) == 2                      # helpers are not sent, so their change is none
    assert send(120, "idle") == 3 and "helpers" not in posts(tmp_path)[-1]["sessions"]["a"]
    (tmp_path / "old").unlink()
    assert send(3600, "idle") == 4
    assert posts(tmp_path)[-1]["sessions"]["a"]["helpers"] == {"count": 2, "items": ["sample#1", "sample#2"]}


def test_a_body_over_the_limit_goes_without_helpers(send, tmp_path, monkeypatch):
    monkeypatch.setattr(AS, "load_tie", lambda checkout: tie(sub("sample#1")))
    monkeypatch.setattr(AS, "REPORT_MAX_BODY", 1)
    send.env["HB_AS_CHECKOUT"] = str(tmp_path)
    assert send(0) == 1
    assert "helpers" not in posts(tmp_path)[0]["sessions"]["a"]


def test_a_change_in_helpers_is_a_change(send, tmp_path, monkeypatch):
    subs: list = []
    monkeypatch.setattr(AS, "load_tie", lambda checkout: tie(*subs))
    send.env["HB_AS_CHECKOUT"] = str(tmp_path)
    assert send(0) == 1
    subs.append(sub("sample#1"))
    assert send(60) == 2


# --- when it is sent --------------------------------------------------------------------------------------------------


def poster(tmp_path) -> Path:
    """A post command that keeps what it is given; it fails while `fail` is there (a client with no such verb)."""
    script = tmp_path / "post.sh"
    script.write_text('#!/bin/sh\nd=$(dirname "$0"); cat "$2" >>"$d/$1.posts"\n'
                      'echo "$STACKSHOT_CLIENT_PASS" >>"$d/$1.bearer"; echo "$*" >>"$d/$1.args"\n'
                      'if grep -qsxF "$STACKSHOT_CLIENT_PASS" "$d/refused"; then echo "[401] no" >&2; exit 1; fi\n'
                      'if [ -e "$d/old" ] && grep -q helpers "$2"; then '
                      'echo "not sent [400] unknown field" >&2; exit 1; fi\n'
                      'if [ -e "$d/fail" ]; then echo "usage: client.py $STACKSHOT_CLIENT_PASS" >&2; exit 1; fi\n'
                      'echo \'{"ok":true}\'\n')
    script.chmod(0o755)
    return script


def posts(tmp_path, what: str = "session") -> list[dict]:
    f = tmp_path / f"{what}.posts"
    return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []


def place_key(folder: Path, key: str = KEY) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "d1.key").write_text(key + "\n")


def test_the_key_goes_in_the_environment_alone(send, tmp_path):
    (tmp_path / "fail").write_text("")
    assert send(0) == 1
    assert (tmp_path / "session.bearer").read_text() == KEY + "\n"
    log = (tmp_path / "log" / "salamander-session-state.log").read_text()
    assert "***" in log
    others = [p for p in tmp_path.rglob("*") if p.is_file() and p.name not in ("session.bearer", "d1.key")]
    assert others and not any(KEY in p.read_text() for p in others)


def test_a_refused_key_gives_way_to_the_next(send, tmp_path):
    second = KEY[:-1] + "y"
    (tmp_path / "agent-keys" / "o1.key").write_text(second + "\n")
    (tmp_path / "refused").write_text(KEY + "\n")
    assert send(0) == 2
    assert (tmp_path / "session.bearer").read_text().split() == [KEY, second]
    logged = (tmp_path / "log" / "salamander-session-state.log").read_text()
    assert KEY not in (tmp_path / "session.args").read_text() + logged
    assert send(60, "idle") == 4          # sent with the second key, so the next change waits a minute only


def test_another_failure_tries_one_key(send, tmp_path):
    (tmp_path / "agent-keys" / "o1.key").write_text(KEY[:-1] + "y\n")
    (tmp_path / "fail").write_text("")
    assert send(0) == 1


@pytest.mark.parametrize("held", [None, "", "t-1", "ssp_" + "x" * 43])
def test_with_no_agent_key_nothing_is_sent(send, tmp_path, held):
    key = tmp_path / "agent-keys" / "d1.key"
    if held is None:
        key.unlink()
    else:
        key.write_text(held)
    assert send(0) == 0
    assert not (tmp_path / "state").exists()


@pytest.fixture
def send(tmp_path):
    env = {"HB_STATE": str(tmp_path / "state"), "HB_AS_LOGDIR": str(tmp_path / "log"),
           "HB_AS_ROOTS": str(tmp_path), "HB_SS_CMD": f"{poster(tmp_path)} session",
           "HB_SS_TMUX": str(tmp_path / "no-tmux-server"), "HB_SS_KEYS": str(tmp_path / "agent-keys")}
    place_key(tmp_path / "agent-keys")

    def at(t: float, status: str = "busy", mode: str = "run") -> int:
        AS.publish_sessions(env, "q", [row("a")], [pane("a", status)], mode, NOW + t)
        return len(posts(tmp_path))

    at.env = env
    return at


def test_a_change_waits_a_minute_and_no_change_five(send, tmp_path):
    assert send(0) == 1
    assert send(59, "idle") == 1          # a change, but within a minute of the last post
    assert send(60, "idle") == 2
    assert send(329, "idle") == 2         # no change: not before the sign of life
    assert send(330, "idle") == 3         # 270 s on, so a 5-minute timer never skips one
    assert posts(tmp_path)[-1]["written"] == NOW + 330
    assert set(posts(tmp_path)[-1]) == {"schema", "written", "sessions"}


def test_a_refused_post_waits_five_minutes_and_says_one_line(send, tmp_path, capsys):
    (tmp_path / "fail").write_text("")
    assert send(0) == 1
    assert send(120, "idle") == 1         # a change does not hurry it
    assert send(299, "idle") == 1
    assert send(300, "idle") == 2
    assert capsys.readouterr() == ("", "")
    log = (tmp_path / "log" / "salamander-session-state.log").read_text().splitlines()
    assert len(log) == 1 and "exited 1" in log[0]
    (tmp_path / "fail").unlink()
    assert send(600, "idle") == 3


def test_only_a_run_posts(send):
    assert send(0, mode="nopush") == 0
    assert send(0, mode="dry") == 0


# --- the heartbeat ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("asked,placed,key,sent", [
    (False, True, True, {"agents": 1, "machines": 1, "session": 0}),
    (True, False, True, {"agents": 1, "machines": 1, "session": 0}),      # a box that issues its own keys
    (True, True, True, {"agents": 0, "machines": 0, "session": 1}),
    (True, True, False, {"agents": 0, "machines": 0, "session": 0}),
])
def test_the_heartbeat_posts_the_report_alone_when_it_is_on(tmp_path, asked, placed, key, sent):
    home = tmp_path / "home"
    (home / ".claude" / "sessions").mkdir(parents=True)
    (home / ".claude" / "sessions" / f"{os.getpid()}.json").write_text(json.dumps(
        {"sessionId": SID, "name": "d1", "status": "idle", "kind": "interactive", "tmux": "x:@0.%0",
         "statusUpdatedAt": (NOW - 60) * 1000, "cwd": "/w/demo"}))
    registry = tmp_path / "xdg" / "salamander" / "sessions.json"
    registry.parent.mkdir(parents=True)
    registry.write_text(json.dumps({"schema": 1, "sessions": {"a1": {
        "id": "a1", "name": "d1", "state": "live", "transcripts": [{"id": SID}]}}}))
    stub = tmp_path / "stub" / "stackshot" / "audit"
    stub.mkdir(parents=True)
    (stub.parent / "__init__.py").write_text("")
    (stub / "__init__.py").write_text("")
    (stub / "subagent_tie.py").write_text(
        "RUNNING_S = 1\nclass Unreadable(Exception): pass\ndef running(*a): return []\n")
    names = tmp_path / "fleet.tsv"
    names.write_text(f"{os.uname().nodename}\tb1\tq\n")
    post = poster(tmp_path)
    if key:
        place_key(tmp_path / "xdg" / "salamander" / "agent-keys")
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "SALA_CONFIG": "/dev/null", "SALA_ROOT": str(ROOT),
           "SALA_BIN": str(ROOT / "bin" / "salamander"), "SALA_CLAUDE": "true", "SALA_AUTO_UPDATE": "off",
           "SALA_STACKSHOT_PASS": "off", "PYTHONDONTWRITEBYTECODE": "1",
           "SALA_TMUX_SOCKET": str(tmp_path / "no-tmux-server"), "SALA_FLEET_NAMES": str(names),
           "SALA_HEARTBEAT_STATE_DIR": str(tmp_path / "state"), "SALA_HEARTBEAT_GIT": "off",
           "XDG_STATE_HOME": str(tmp_path / "xdg"),
           "SALA_STACKSHOT_CHECKOUT": str(tmp_path / "stub"),
           "SALA_AGENT_STATE_POST_CMD": f"{post} agents", "SALA_MACHINES_POST_CMD": f"{post} machines",
           "SALA_SESSION_STATE_POST_CMD": f"{post} session"}
    env.update({"SALA_SESSION_STATE": "on"} if asked else {})
    env.update({"SALA_AGENT_KEY_PLACED": "on"} if placed else {})
    ran = subprocess.run([env["SALA_BIN"], "heartbeat"], env=env, capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    assert {what: len(posts(tmp_path, what)) for what in ("agents", "machines", "session")} == sent
    assert KEY not in ran.stdout + ran.stderr
    assert (tmp_path / "state" / "q" / "agent-state.json").exists()       # written here whether or not it is sent
    if sent["session"]:
        assert posts(tmp_path)[0]["sessions"] == {
            "d1": {"mode": "unknown", "activity": "idle", "since": NOW - 60, "window": "unknown",
                   "helpers": {"count": 0, "items": []}}}
        assert (tmp_path / "session.bearer").read_text() == KEY + "\n"
    else:
        assert not (tmp_path / "state" / "q" / "session-state.json").exists()
    if sent["agents"]:
        assert set(posts(tmp_path, "agents")[0]["agents"]["d1"]) == set(AS.ENTRY_KEYS)
        assert (tmp_path / "agents.bearer").read_text() == "\n"


@pytest.mark.skipif(not (shutil.which("tmux") and Path("/proc/self/stat").exists()), reason="needs tmux and /proc")
def test_a_print_mode_helper_is_never_the_session(tmp_path):
    fake = tmp_path / "claude"
    shutil.copy(os.path.realpath("/bin/sh"), fake)
    sock = str(tmp_path / "s")
    tmux = ["tmux", "-S", sock, "-f", "/dev/null"]
    try:
        for name, words in (("p", "-p"), ("q", "--print"), ("a", "-v")):       # "a" is no helper: the control
            subprocess.run([*tmux, "new-session", "-d", "-s", name, f"{fake} -c 'read x' x {words}; true"], check=True)
        for _ in range(100):
            find = AS.unrecorded(sock)
            if find("a"):
                break
            time.sleep(0.05)
        time.sleep(0.2)
        find = AS.unrecorded(sock)
        assert find("a") and find("p") is None and find("q") is None
    finally:
        subprocess.run([*tmux, "kill-server"], capture_output=True)
