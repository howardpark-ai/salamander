"""Shared fixtures for the tests that read the rendered page in a headless Chromium.

`served` runs the app on a loopback port (tests only: production listens on a unix socket) with one fake live session
whose pid is this process and a sample transcript; `browser` drives a headless Chromium over --remote-debugging-pipe
(JSON messages, NUL-separated, on fds 3 and 4), so no browser library is needed. A Chromium is looked for on PATH
(chromium, chromium-browser, google-chrome) and in playwright's cache (~/.cache/ms-playwright, chrome-headless-shell);
without one, or when it cannot start here, a test that asks for `browser` is skipped, or fails where
SALA_TEST_BROWSER=required. Nothing here touches a tmux server: the page is only read, and the fake session points at no
pane.
"""

from __future__ import annotations

import atexit
import base64
import fcntl
import glob
import json
import os
import pwd
import re
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

import pytest

# A temporary folder that outlives a killed run is removed by a later one: it is locked while its run lives, and marked.
PROFILE_PREFIX = "sala-chrome-"
CONFIG_PREFIX = "salaweb-test-config-"
# a file in each folder made here, written once it is locked: the sweep removes no other folder
PROFILE_MARK = "sala-test-profile"
PROFILE_YOUNG = 60   # seconds: a folder this new may not be locked yet
RUN_PREFIX = "sala-pt-"   # a run's tmp_path folders; short, for the unix sockets tests make under them
# `python -c _REMOVER <pid> <folder>`: a process of its own that removes the folder once that one has ended, however
# it ended
_REMOVER = """
import os, select, shutil, sys
if os.fork():
    os._exit(0)
os.setsid()
try:
    select.select([os.pidfd_open(int(sys.argv[1]))], [], [])
except ProcessLookupError:
    pass
shutil.rmtree(sys.argv[2], ignore_errors=True)
"""


def _sweep_profiles(root: str | None = None, prefix: str = PROFILE_PREFIX) -> None:
    """Remove the folders made here (under `root`, else the temp folder) that no live test process holds locked."""
    for d in Path(root or tempfile.gettempdir()).glob(prefix + "*"):
        try:
            if time.time() - d.lstat().st_mtime < PROFILE_YOUNG or not (d / PROFILE_MARK).is_file():
                continue
            fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except OSError:   # gone, or another account's
            continue
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            shutil.rmtree(d, ignore_errors=True)
        except BlockingIOError:
            pass
        finally:
            os.close(fd)


def _new_folder(root: str, prefix: str) -> tuple[str, int]:
    """A new folder under `root` and the locked descriptor that says this process is using it."""
    _sweep_profiles(root, prefix)
    path = tempfile.mkdtemp(prefix=prefix, dir=root)
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    fcntl.flock(fd, fcntl.LOCK_EX)
    Path(path, PROFILE_MARK).touch()
    return path, fd


def _run_folder(prefix: str, root: str | None = None) -> str:
    """A folder that lasts as long as this process: removed at exit, by a process of its own when a signal ends this one
    (_REMOVER), and by a later run's sweep when both were killed."""
    path, _lock = _new_folder(root or tempfile.gettempdir(), prefix)   # never unlocked: the lock ends with the process
    owner = os.getpid()
    # not at a forked child's exit
    atexit.register(lambda: os.getpid() == owner and shutil.rmtree(path, ignore_errors=True))
    if hasattr(os, "pidfd_open"):
        subprocess.run([sys.executable, "-c", _REMOVER, str(owner), path], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    return path


@pytest.hookimpl(tryfirst=True)   # before pytest reads basetemp
def pytest_configure(config):
    """Without --basetemp pytest keeps the tmp_path folders of its last three runs (pytest-of-<user>/pytest-N): each run
    gets a folder of its own instead, gone when it ends. A --basetemp that is given is left as it is."""
    if not config.option.basetemp:
        config.option.basetemp = os.path.join(_run_folder(RUN_PREFIX), "t")


# The sala settings the pages read (sala_web.config.sala_setting) are fixed for the whole run, before sala_web is imported: not this
# box's real ~/.config/salamander/config, whatever it sets. The zone is Asia/Dubai (UTC+4 all year, no daylight saving, whole hours)
# because the checks below were written against it (their expected strings carry its label "+04"); a test of another zone or of
# none sets or deletes SALA_TZ itself.
os.environ["SALA_CONFIG"] = "/nonexistent/sala-config-for-tests"
os.environ["SALA_STACKSHOT_PASS"] = "off"   # the form calls take no pass in the tests (formpass.py); test_formpass.py turns it on against a stand-in
os.environ.pop("SALA_SHELL_SESSION", None)
os.environ["SALA_WEB_SAID_VOUCH"] = "off"   # the app's said-vouch task posts nothing in the tests (vouch.py); test_vouch.py runs the class against a stand-in
os.environ["SALA_WEB_PROJECTS_CMD"] = "false"   # the New session form's project record is not asked of a real stackshot: it "does not answer" and the pages checkout is scanned; test_pages_record.py gives its own stub
# No test server or `sala` run asks a real board for its roster: each has a fresh state folder, so nothing is kept.
os.environ["SALA_WEB_ROSTER_CMD"] = "false"
os.environ["SALA_RECORD_LIVE"] = "off"
os.environ["SALA_TZ"] = "Asia/Dubai"
# The scopes are a setting (scopes.py): stackshot's own file under XDG_CONFIG_HOME first, then SALA_SCOPES. Not this box's stackshot
# file, so an empty config home that is removed when the run ends; the scope names the older tests were written against ("example
# beta gamma") are the made-up fleet they assume, set here the way a config line would. test_scopes_brand.py sets its own.
_REAL_XDG_CONFIG_HOME = os.environ.get("XDG_CONFIG_HOME")   # kept for guard_pattern, which reads the owner's deny file
_CONFIG_HOME = _run_folder(CONFIG_PREFIX)
os.environ["XDG_CONFIG_HOME"] = _CONFIG_HOME
os.environ["SALA_SCOPES"] = "example beta gamma"
os.environ["SALA_DEFAULT_SCOPE"] = "gamma"
os.environ.pop("SALA_BRAND_SUFFIX", None)
# The Get Help chip opens a session named by a setting (config.help_session): a made-up one, as a config line would set it.
os.environ["SALA_HELP_SESSION"] = "help-session"
# The owner's name in the words a form sends (config.owner_name): a made-up one, as a config line would set it. test_owner_name.py sets its own.
os.environ["SALA_OWNER_NAME"] = "Rowan"
# The chat thread route reads the chat store by default (chatview.py); the tests that write a transcript and read the thread from it keep the old path, which
# stays behind this setting until it is deleted. test_chat_view.py turns it off for itself.
os.environ["SALA_CHAT_FROM"] = "transcript"


@pytest.fixture(autouse=True)
def no_real_web_terminals(monkeypatch):
    """The web server hangs up every ttyd's children (signin_gate.py): no test may reach this box's own."""
    from sala_web import signin_gate
    monkeypatch.setattr(signin_gate, "TTYD", b"no-ttyd-in-tests", raising=False)


@pytest.fixture
def before_the_switch(monkeypatch):
    """The chat as it was before `sala chat send` alone reached it: a Stop's reply is stored by the origin rules and its transcript words are drawn and rung. For the
    tests of what the screen, the count and the push do with such lines, which stay in the history."""
    from sala_web import chatstore
    monkeypatch.setattr(chatstore, "_is_chat", lambda root, session, stem: False)


class _Guard:
    """What the checks that the shipped page, manifest and units name nobody look for. The same deny data the clean-text check reads
    (.github/scripts/clean_text.py: the CLEAN_TEXT_DENY variable when it holds a pattern, else $XDG_CONFIG_HOME/salamander/clean-text-deny,
    one regex per line), unless SALA_TEST_GUARD_NAMES (names separated by commas) is set, which replaces it. With neither there is
    nothing to look for, and the test that asks skips with that reason. Read on each call, so a module can hold it at import."""

    def __init__(self, flags: int, word: bool):
        self.flags, self.word = flags, word

    def _rules(self) -> "list[re.Pattern[str]]":
        names = [n.strip() for n in os.environ.get("SALA_TEST_GUARD_NAMES", "").split(",") if n.strip()]
        if names:
            edge = r"\b" if self.word else ""
            return [re.compile(edge + "(?:" + "|".join(re.escape(n) for n in names) + ")" + edge, self.flags)]
        import importlib.util
        from pathlib import Path
        script = Path(__file__).resolve().parents[2] / ".github" / "scripts" / "clean_text.py"
        if not script.is_file():
            return []
        spec = importlib.util.spec_from_file_location("clean_text_for_tests", script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        env = {"CLEAN_TEXT_DENY": os.environ.get("CLEAN_TEXT_DENY", ""), "XDG_CONFIG_HOME": _REAL_XDG_CONFIG_HOME or ""}
        raw, source, _ = mod.local_deny(env)
        return mod.deny_rule(raw, source)

    def search(self, text: str):
        rules = self._rules()
        if not rules:
            import pytest
            pytest.skip("no names to keep out: set SALA_TEST_GUARD_NAMES, CLEAN_TEXT_DENY, or the file salamander/clean-text-deny in the config home")
        for rx in rules:
            m = rx.search(text)
            if m:
                return m
        return None


def guard_pattern(flags: int = 0, word: bool = False) -> _Guard:
    """The names the shipped page, manifest and units must not carry (see _Guard); `.search(text)` as on a compiled pattern."""
    return _Guard(flags, word)


from sala_web import sessions as S
from sala_web import transcript as TR
from sala_web.app import create_app
from sala_web.config import Settings

SID = "a" * 8 + "-0000-4000-8000-000000000001"
NAME = "pytest-fake"
CWD = "/home/alex/work"
ASSISTANT_MD = """Done. Tracked on [board#16](https://board.example.test/items/16).

Bare URL: https://board.example.test/items/134 and www.example.com/x

- a list item with [a link](https://example.com/list)

| what | where |
|---|---|
| item | [board#17](https://board.example.test/items/17) |

**bold [link](https://example.com/bold) inside**

[javascript link](javascript:alert(1)) and <https://example.com/angle>
"""
USER_TEXT = "please look at [board#16](https://board.example.test/items/16) and https://example.com/user"
NOTICE = ("Another Claude session sent a message:\nfrom: demo\n\n"
          "Alex's go on [board#16](https://board.example.test/items/16); see https://example.com/notice too.")


def transcript_line(t: str, content: list, uuid: str, meta: bool = False, model: str | None = None, human: bool = False) -> str:
    """One transcript line. `human`: a line the person typed (Claude Code records `origin: {kind: human}` for it; the chat session keeps back a user line without one)."""
    msg: dict = {"role": t, "content": content}
    if model:
        msg["model"] = model
    d: dict = {"type": t, "uuid": uuid, "timestamp": "2026-10-14T03:00:00.000Z", "message": msg}
    if human:
        d["origin"] = {"kind": "human"}
        d["promptSource"] = "typed"
    if meta:
        d["isMeta"] = True
    return json.dumps(d) + "\n"


SAMPLE_TRANSCRIPT = (
    transcript_line("user", [{"type": "text", "text": USER_TEXT}], "u-1")
    + transcript_line("assistant", [{"type": "text", "text": ASSISTANT_MD}], "a-1", model="claude-opus-5-5")
    + transcript_line("user", [{"type": "text", "text": NOTICE}], "u-2", meta=True)
    + transcript_line("user", [{"type": "tool_result", "tool_use_id": "t1", "content": "see [x](https://example.com/tool)"}], "u-3"))


@pytest.fixture(autouse=True)
def no_real_board(tmp_path, monkeypatch):
    """Every page polls api/board-items, and Settings() defaults to stackshot's real token and address files: point them
    at files that do not exist, so no test reads the real board (the endpoint answers its plain "no token" error). A
    test of the board itself passes its own paths to Settings."""
    monkeypatch.setenv("SALA_WEB_STACKSHOT_TOKEN", str(tmp_path / "no-stackshot-token"))
    monkeypatch.setenv("SALA_WEB_STACKSHOT_URL", str(tmp_path / "no-stackshot-url"))
    monkeypatch.delenv("STACKSHOT_URL", raising=False)
    monkeypatch.setenv("SALA_WEB_BOARDS", str(tmp_path / "no-boards-file"))   # the Your move read asks every other board: none unless a test lists one


@pytest.fixture(autouse=True)
def no_real_sala_state(tmp_path, monkeypatch):
    """Settings() defaults to sala's real state directory, where the dormant record (lane-state.tsv) hides a
    lane's card and the New session form's choice: point it at a directory that has none. A test of the record itself
    passes its own sala_state_dir to Settings."""
    monkeypatch.setenv("SALA_WEB_SALA_STATE", str(tmp_path / "no-sala-state"))


@pytest.fixture(autouse=True)
def no_real_sala_command(tmp_path, monkeypatch):
    """The AWS spend card (spend.py) asks sala's lane table whether each lane is set up, on every count the app
    starts: point the sala command at a program that does not exist, so no test runs the real `sala` (the answer is then
    "not known", which the card reads as active). A test of the lane table or of the form sets its own command after this."""
    monkeypatch.setenv("SALA_WEB_SALA_CMD", str(tmp_path / "no-sala"))


@pytest.fixture(autouse=True)
def no_real_stackshot_state(tmp_path, monkeypatch):
    """The Machines tab reads stackshot's state folder, the fleet names and machine-follow's list and records (config.Settings, machines.py):
    point all four at places that do not exist, so no test reads this machine's real ones (the tab then says "No reading yet"). A test of the
    tab passes its own paths to Settings, or sets them on the served app's settings."""
    monkeypatch.setenv("SALA_WEB_STACKSHOT_STATE", str(tmp_path / "no-stackshot-state"))
    monkeypatch.setenv("SALA_WEB_FLEET_NAMES", str(tmp_path / "no-fleet-names.tsv"))
    monkeypatch.setenv("SALA_WEB_MACHINE_FOLLOW_MACHINES", str(tmp_path / "no-machines.toml"))
    monkeypatch.setenv("SALA_WEB_MACHINE_FOLLOW_STATE", str(tmp_path / "no-machine-follow"))


@pytest.fixture(autouse=True)
def no_real_job_records(monkeypatch):
    """The Jobs page reads the job records with this box's stackshot client (jobrecords.py): set the command empty, so no test reads them.
    A test of the records sets its own command after this."""
    monkeypatch.setenv("SALA_WEB_JOB_RECORDS_CMD", "")


@pytest.fixture(autouse=True)
def no_real_tmux_server(monkeypatch):
    """Settings() defaults to the user's own tmux server, and the app makes the Shell's session at start (app.bring_up_shell) when a
    server answers: point the default at a private socket name nothing listens on, so a test that starts an app with `Settings()` never
    finds a real server (and never makes a session on it). A test that wants a live server passes its own `tmux_socket_name`."""
    monkeypatch.setenv("SALA_WEB_TMUX_SOCKET", "salaweb-pytest-none")


@pytest.fixture(autouse=True)
def no_real_login_dirs(monkeypatch):
    """The Usage analysis tab (usage.py) reads the second login's transcripts too, from sessions.LANE_DIRS, which is built on the real home
    directory: count none of them, so no test reads this machine's transcripts. A test of the tab sets `usage._login_dirs` itself."""
    from sala_web import usage as USG
    monkeypatch.setattr(USG, "_login_dirs", lambda: {})


@pytest.fixture
def served(tmp_path, monkeypatch, request):
    """{"url", "settings", "name"}: the app on 127.0.0.1:<free port>, the fake session NAME with SAMPLE_TRANSCRIPT.
    A test may give the fake session another name, a role, a lane and a status
    (`@pytest.mark.parametrize("served", [{"name": ..., "role": "front", "lane": "subscription-2", "status": "busy"}], indirect=True)`):
    the role (and a `surface`, "slack" for a Slack agent) comes through a roles command that prints it, the lane by patching proc_lane (the pid is this process's)."""
    want = getattr(request, "param", None) or {}
    name = want.get("name", NAME)
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    cwd = CWD
    pid = os.getpid()
    (claude / "sessions" / f"{pid}.json").write_text(json.dumps(
        {"pid": pid, "sessionId": SID, "name": name, "cwd": cwd, "status": want.get("status", "idle"), "tmux": "x:@0.%0",
         "procStart": S.proc_start(pid)}))
    proj = claude / "projects" / TR.project_slug(cwd)
    proj.mkdir(parents=True)
    (proj / f"{SID}.jsonl").write_text(SAMPLE_TRANSCRIPT)
    monkeypatch.setattr(S, "live_tmux_names", lambda: {})  # never the default tmux server's names
    roles_cmd = ["false"]
    if "role" in want:
        entry = {"role": want["role"], **({"surface": want["surface"]} if "surface" in want else {})}
        roles_cmd = [sys.executable, "-c", f"print({json.dumps({'sessions': {name: entry}})!r})"]
    if "lane" in want:
        monkeypatch.setattr(S, "proc_lane", lambda _pid, lane=want["lane"]: lane)
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                        tmux_socket_name="salaweb-pytest-none", roles_cmd=roles_cmd, sala_models=tmp_path / "none.tsv",
                        admin_key=tmp_path / "none-key")
    # the Overview's Get Help chip is the registry's row for the help session (its address is the id, never the name): a registry with that one row
    import uuid
    help_row = {"id": str(uuid.uuid4()), "name": os.environ["SALA_HELP_SESSION"], "aliases": [], "project": "projects/demo-help", "role": "back", "state": "live",
                "created": "2026-01-01T00:00:00Z", "retired_at": None, "transcripts": []}
    settings.sala_state_dir.mkdir(parents=True, exist_ok=True)
    (settings.sala_state_dir / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {help_row["id"]: help_row}}))
    app = create_app(settings)
    from helpers_board_stub import add_board_stub
    add_board_stub(app)   # a tiny local page at /board-stub, the board of the tests that set SALA_BOARD_URL to this server's own address
    from helpers_serve import serve_app
    server, t, port = serve_app(app)   # the port is bound once and handed to the server, never picked and closed
    global _SERVED_NOW
    _SERVED_NOW = {"url": f"http://127.0.0.1:{port}", "settings": settings, "name": name}
    yield _SERVED_NOW
    _SERVED_NOW = None
    # a page still open holds its event stream, which ends only on shutting_down: without it the join waits its 10 s out
    if hasattr(app, "state"):
        app.state.shutting_down.set()
    else:   # a test put a plain ASGI function in front of the app: uvicorn cancels what is still open after 1 s
        server.config.timeout_graceful_shutdown = 1
    server.should_exit = True
    t.join(timeout=10)


@pytest.fixture
def advanced(served):
    """The v3 page's Advanced switch saved on, as the owner who uses the views Advanced opens (Usage, Machines, Schedules, the lane cards, the
    Overview's tabs) has it: with it off those views are not shown at "/"."""
    import urllib.request
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"v3Advanced": True}).encode(), method="PUT",
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()


_SERVED_NOW: dict | None = None
_NAMED_OPENER = re.compile(r"^(?!/api/)[^#?]*?/s/(?![0-9a-f-]{8,}(?:[/?#]|$))[^/?#]+|#(?:[^&]*&)*s=(?![0-9a-f-]{8,}(?:&|$))")   # an id (hex) is no name


def _name_opener_needs_advanced(url: str) -> bool:
    """Whether `url` opens the running test app's page by a session's name while Advanced is not saved on: a name is an address in Advanced only
    (outside it /s/<name> is a redirect), so `CDP.open` saves it on first. A test of the redirect itself opens with `keep_advanced=True`."""
    if not _SERVED_NOW or not url.startswith(_SERVED_NOW["url"]) or not _NAMED_OPENER.search(url[len(_SERVED_NOW["url"]):]):
        return False
    try:
        return json.loads((_SERVED_NOW["settings"].state_dir / "prefs.json").read_text()).get("v3Advanced") is not True
    except (OSError, ValueError):
        return True


def advanced_on(served: dict) -> None:
    """The saved Advanced setting on. Outside it a session's name is no address (a /s/<name> page redirects), so a test that opens one by its name saves it first.
    The file is written, not the API called: the app may sit behind a path prefix, where a request to /api/prefs is outside it."""
    path = served["settings"].state_dir / "prefs.json"
    try:
        prefs = json.loads(path.read_text())
    except (OSError, ValueError):
        prefs = {}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**prefs, "v3Advanced": True}))


def register_session(served: dict, name: str, sid: str) -> str:
    """The registry's row for the live session `name` (its Claude session id `sid`), added to the rows there: outside Advanced a session's address is its id, so a
    session with no row has none and the page cannot open it. The id is made from the name, the same on every call. Returns it."""
    row_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "registry/" + name))
    path = served["settings"].sala_state_dir / "sessions.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = json.loads(path.read_text()) if path.exists() else {"schema": 1, "sessions": {}}
    doc["sessions"][row_id] = {"id": row_id, "name": name, "aliases": [], "project": "projects/demo", "role": "back", "state": "live",
                               "created": "2026-01-03T00:00:00Z", "retired_at": None, "transcripts": [{"id": sid, "why": "add"}]}
    path.write_text(json.dumps(doc))
    return row_id


def transcript_file(served: dict):
    """The fake session's transcript: a test writes its own lines there before it opens the page (the stream reads the
    tail when it opens)."""
    return served["settings"].claude_dir / "projects" / TR.project_slug(CWD) / f"{SID}.jsonl"


def chromium_binary() -> str | None:
    for n in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        if p := shutil.which(n):
            return p
    shells = sorted(glob.glob(os.path.expanduser(
        "~/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell")))
    return shells[-1] if shells else None


# What wait_ready() waits for on every page: the document has loaded and app.js has run (see CDP.wait_ready). CHAT_READY is the
# extra condition of a session page, which draws chat messages; the "new session" page and the overview have none.
# The last part is the page's own walk back over the layers (the open drawer) a reloaded history entry had: app.js does it once its first
# list has come in (init), and a tap before it is done is undone by it.
# (SalaLate: the Overview and Jobs pages run some scripts after their first drawing; a page is up when those are in too)
PAGE_READY = ("document.readyState === 'complete' && typeof loadSessions === 'function' && !!document.getElementById('sidebar') && "
              "typeof nav !== 'undefined' && nav.reload === 0 && !nav.busy && !window.__stale && !window.SalaLate?.waiting()")
# the chat view draws its thread before a session is selected: ready is the thread, the session, the stream's first answer and the read asked after it
# (a thread drawn again drops what a test has added to it)
CHAT_READY = ("document.querySelectorAll('#chat > .msg').length >= 1 && !!state.selected && "
              "!(window.SalaThreadLayer && SalaThreadLayer.settling())")

# Chromium's switches for a test browser: it asks nothing of an outside server. Its proxy is a port nothing listens on (Chromium never proxies
# this machine's own addresses), so a request to anywhere else fails at once. The app's page links its text face's stylesheet on a CDN, and one
# that did not answer held the load event back until a wait for a ready page ran out. The tests get that face from fonts/ (PAGE_FONT_SCRIPT). A test
# that needs an outside address answers it itself (Fetch.fulfillRequest), which is asked before the request leaves.
OFFLINE_ARGS = ["--proxy-server=http://127.0.0.1:9"]

# A Chromium given no --user-data-dir makes a `scoped_dir*` profile of its own under ~/.config and ~/.cache and leaves
# the cache there when it closes (both folders when it is killed). Each launch gets its own folder instead: close()
# removes it, a process of its own removes it when the run is killed (_LAUNCH), and the next launch removes one that
# both missed.
def _real_home() -> str:
    return pwd.getpwuid(os.getuid()).pw_dir


def profile_root(binary: str) -> str:
    """Where a browser's profile folder goes: the temp folder. A snap's browser (its command is a link to `snap`) has a
    private /tmp, so a profile named there is written where this process cannot see or remove it: it gets the snap's own
    folder in the home instead."""
    if os.path.basename(os.path.realpath(binary)) != "snap":
        return tempfile.gettempdir()
    root = os.path.join(_real_home(), "snap", os.path.basename(binary), "common")
    os.makedirs(root, exist_ok=True)
    return root


# What launches the browser: `python -c _LAUNCH <pipe in> <pipe out> <run's pid> <profile> <browser> <args...>`. It
# puts the pipe ends on 3 and 4 and execs the browser: pass_fds alone leaves them at whatever numbers the parent had
# free (under pytest, 8 and 11), a sh redirection cannot name a two-digit fd (dash: "Bad fd number"), and os.dup makes
# non-inheritable fds (PEP 446), so 3 and 4 are made inheritable by hand. A browser exits when the pipe closes, which
# a forked child of the run can prevent and a hung browser never sees. So on Linux it first forks a process that waits
# for the run or the browser to end, kills the browser if the run ended, and removes the profile. That process has a
# session of its own, so a kill of the run's process group leaves it. PR_SET_PDEATHSIG covers its own death, but not
# for a snap's browser: the kernel drops it across the exec of a privileged program.
_LAUNCH = """
import ctypes, os, select, shutil, signal, sys, time
r_in, w_out, run = (int(n) for n in sys.argv[1:4])
profile, command = sys.argv[4], sys.argv[5:]
browser = os.getpid()
if hasattr(os, "pidfd_open") and not os.fork():
    os.setsid()
    os.close(r_in)
    os.close(w_out)
    ends = [os.pidfd_open(browser)]
    try:
        ends.append(os.pidfd_open(run))
        if ends[1] not in select.select(ends, [], [])[0]:
            select.select(ends[1:], [], [], 5)   # the browser ended first: a live run is closing it
        signal.pidfd_send_signal(ends[0], signal.SIGKILL)
    except ProcessLookupError:
        pass
    select.select(ends[:1], [], [])
    for _ in range(20):   # its child processes may still be writing
        shutil.rmtree(profile, ignore_errors=True)
        time.sleep(0.1)
        if not os.path.exists(profile):
            break
    os._exit(0)
sys.platform == "linux" and ctypes.CDLL(None).prctl(1, signal.SIGKILL)
a, b = os.dup(r_in), os.dup(w_out)
os.dup2(a, 3)
os.dup2(b, 4)
os.set_inheritable(3, True)
os.set_inheritable(4, True)
os.execv(command[0], command)
"""


def _page_font_script() -> str:
    """JS for every new document of a test browser: the page's own text face. Its stylesheet is on the CDN, which a test browser does not
    reach, so the Latin subsets of Pretendard 1.3.9 are kept in fonts/ (SIL Open Font License, fonts/LICENSE-pretendard.txt); pretendard.txt
    names each file and its unicode-range. Hangul is drawn in the machine's own face."""
    fonts = Path(__file__).parent / "fonts"
    faces = [(base64.b64encode((fonts / name).read_bytes()).decode(), rng)
             for name, rng in (line.split(" ", 1) for line in (fonts / "pretendard.txt").read_text().splitlines())]
    return ("""for (const [data, range] of %s) document.fonts.add(new FontFace("Pretendard Variable",
      Uint8Array.from(atob(data), (c) => c.charCodeAt(0)), { weight: "45 920", unicodeRange: range }));""" % json.dumps(faces))


PAGE_FONT_SCRIPT = _page_font_script()

# A test that answers a route itself puts its own `window.fetch` in the page, and the event stream is the real server's: its `changed` would bring the real
# answer past the test's. CDP.send puts this ahead of such a script: the stream then says what changed and brings no answer, and says nothing of the chat
# thread, as a server from before the answers did, so the page reads the test's. A script that says STREAM_ANSWERS_STAND answers no route the stream carries, and keeps the answers.
STREAM_ANSWERS_STAND = "stream answers stand"
_STUBS_FETCH = re.compile(r"window\.fetch\s*=")
NO_STREAM_ANSWERS = """(() => { const Real = window.EventSource; if (!Real || Real.noAnswers) return;
  window.EventSource = class extends Real {
    static noAnswers = true;
    addEventListener(name, fn, opts) {
      if (name !== 'changed' && name !== 'version') return super.addEventListener(name, fn, opts);
      return super.addEventListener(name, (e) => { const d = JSON.parse(e.data); delete d.doc; delete d.z; delete d.carries;
        if (name === 'changed' && d.topic === 'thread') return;
        fn(new MessageEvent(name, { data: JSON.stringify(d) })); }, opts);
    }
  }; })();
"""


class CDP:
    """A headless Chromium on --remote-debugging-pipe, one page attached; `send` is a DevTools call on that page. Its scrollbars are hidden; `scrollbars`
    draws them, taking room as on a desktop (a Chromium of its own only: a page in a parent's has the parent's). `outside` lets a Chromium of its
    own reach outside servers (OFFLINE_ARGS): for a tool that reads a real address, never for a test."""

    def __init__(self, binary: str, width: int, height: int, parent: "CDP | None" = None, scrollbars: bool = False,
                 outside: bool = False):
        self.parent = parent
        self.context: str | None = None
        self.width, self.height = width, height
        if parent is not None:
            # a page of its own in a fresh browser context of the parent's Chromium: no cookies, storage, cache or permissions
            # are shared with any other test, and closing it disposes of the context and so of every page it opened
            parent.events.clear()
            self.events = parent.events   # the one list the parent's reads append to: this test sees what its own browser sent
            self.context = parent.call("Target.createBrowserContext", {"disposeOnDetach": False})["browserContextId"]
            try:
                tid = parent.call("Target.createTarget", {"url": "about:blank", "browserContextId": self.context})["targetId"]
                self.session = parent.call("Target.attachToTarget", {"targetId": tid, "flatten": True})["sessionId"]
            except BaseException:
                self.close()
                raise
            self._add_page_font()
            return
        self.profile, self.profile_lock = _new_folder(profile_root(binary), PROFILE_PREFIX)
        self.p = self.w = self.r = None
        try:
            self._launch(binary, width, height, scrollbars, outside)
        except BaseException:
            self.close()   # the caller gets no object to close
            raise

    def _launch(self, binary: str, width: int, height: int, scrollbars: bool, outside: bool) -> None:
        r_in, w_in = os.pipe()
        r_out, w_out = os.pipe()
        args = [binary, f"--user-data-dir={self.profile}", "--headless=new", "--disable-gpu", "--no-sandbox", "--remote-debugging-pipe",
                *([] if scrollbars else ["--hide-scrollbars"]), f"--window-size={width},{height}",
                *([] if outside else OFFLINE_ARGS), "about:blank"]
        self.w, self.r = os.fdopen(w_in, "wb", 0), os.fdopen(r_out, "rb", 0)
        try:
            launch = [sys.executable, "-c", _LAUNCH, str(r_in), str(w_out), str(os.getpid()), self.profile, *args]
            self.p = subprocess.Popen(launch, pass_fds=(r_in, w_out), stdin=subprocess.DEVNULL,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        finally:
            os.close(r_in)
            os.close(w_out)
        self.seq = 0
        self.buf = b""
        self.events: list[dict] = []   # DevTools events (messages with no id), kept for a test that reads them (test_look_browser.py)
        self.session = None
        tid = self.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        self.session = self.call("Target.attachToTarget", {"targetId": tid, "flatten": True})["sessionId"]
        if not outside:
            self._add_page_font()

    def _add_page_font(self) -> None:
        self.send("Page.enable")   # without it Chromium keeps the script and never runs it
        self.font_script = self.send("Page.addScriptToEvaluateOnNewDocument", {"source": PAGE_FONT_SCRIPT})["identifier"]

    def fallback_face(self) -> None:
        """Draw the documents loaded from now on in the machine's own face, as a user's browser does when the font's server is unreachable."""
        self.send("Page.removeScriptToEvaluateOnNewDocument", {"identifier": self.font_script})

    def __getattr__(self, name: str):
        # only reached for a name this object lacks: a page in a shared Chromium reads the connection's own (buf, r, w, _recv, ...)
        if name != "parent" and self.__dict__.get("parent") is not None:
            return getattr(self.parent, name)
        raise AttributeError(name)

    def call(self, method: str, params: dict | None = None, session: str | None = None) -> dict:
        if self.parent is not None:
            if method == "Browser.grantPermissions" and "browserContextId" not in (params or {}):
                params = {**(params or {}), "browserContextId": self.context}   # this test's context, not the browser's default one
            return self.parent.call(method, params, session)
        self.seq += 1
        msg: dict = {"id": self.seq, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        data = memoryview(json.dumps(msg).encode() + b"\0")
        while data:   # the pipe is unbuffered: one write may take only part of a large message, and Chromium waits for the rest
            data = data[self.w.write(data):]
        while True:
            m = self._recv()
            if "id" not in m:
                self.events.append(m)
            if m.get("id") == self.seq:
                if "error" in m:
                    raise RuntimeError(f"{method}: {m['error']}")
                return m.get("result", {})

    keep_advanced = False   # set by `open(keep_advanced=True)` for the one navigation it makes

    def send(self, method: str, params: dict | None = None) -> dict:
        # a navigation to the app's page by a session's name saves Advanced on first, a test's own Page.navigate as well as `open`
        if method == "Page.navigate" and not self.keep_advanced and _name_opener_needs_advanced((params or {}).get("url", "")):
            advanced_on(_SERVED_NOW)
        if method == "Page.addScriptToEvaluateOnNewDocument" and _STUBS_FETCH.search(params["source"]) and STREAM_ANSWERS_STAND not in params["source"]:
            params = {**params, "source": NO_STREAM_ANSWERS + params["source"]}
        return self.call(method, params, self.session)

    def open(self, url: str, dark: bool = True, keep_advanced: bool = False) -> None:
        # the viewport is set here: --window-size applies to the first window only, not to a created target
        self.send("Emulation.setDeviceMetricsOverride", {"width": self.width, "height": self.height,
                                                         "deviceScaleFactor": 1, "mobile": True})
        if dark:
            self.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark"}]})
        self.keep_advanced = keep_advanced
        try:
            self.send("Page.navigate", {"url": url})
        finally:
            self.keep_advanced = False

    def wait_ready(self, extra: str = "", timeout: float = 90.0) -> None:
        """Wait until the page is really up, and fail when it is not: the document has loaded (`readyState` complete) and app.js
        has run
        (`loadSessions`, which it defines, and #sidebar are there) and has settled the history entry it was loaded on (a reload with the
        drawer open walks back over it: `nav`). Until then a call into the page throws, "Cannot read properties of
        null". `extra` is one more JS condition for what the page under test has once it is drawn (CHAT_READY for a session page, which
        has chat messages; the "new session" page has none, so it passes nothing). Never answers true on a timeout: an
        AssertionError names the page's state instead. A document a reload or a navigation replaces still satisfies this until it is
        gone: `reload()` marks it, or a test that navigates to another document marks it itself (window.__stale)."""
        cond = PAGE_READY + (f" && ({extra})" if extra else "")
        end, last = time.time() + timeout, None
        while time.time() < end:
            try:
                if self.evaluate(cond):
                    return
            except RuntimeError as e:   # the condition cannot throw: this is a context a navigation replaced under the call
                last = e
            time.sleep(0.1)
        try:
            state = self.evaluate("({ readyState: document.readyState, url: location.href, loadSessions: typeof loadSessions, "
                                  "sidebar: !!document.getElementById('sidebar'), messages: document.querySelectorAll('#chat > .msg').length, "
                                  "nav: typeof nav === 'undefined' ? null : { reload: nav.reload, busy: !!nav.busy } })")
        except RuntimeError as e:
            state = f"unreadable: {e}"
        raise AssertionError(f"the page was not ready within {timeout:.0f} s (extra condition: {extra or 'none'}): {state}; last error: {last}")

    def reload(self, extra: str = "", timeout: float = 90.0) -> None:
        """Reload the page and wait for the NEW document: the old one is marked first, so its still-complete state does not count."""
        self.evaluate("window.__stale = true; ''")
        self.send("Page.reload")
        self.wait_ready(extra, timeout)

    def settle(self, element: str = "document.documentElement", frame: str | None = None, frames: int = 3, timeout: float = 60.0) -> None:
        """Wait until the layout of what a test is about to measure has stopped moving, and fail when it never does. A page that is "ready"
        (wait_ready) may still be laying out: a web font that arrives after the first layout (a subset is asked for only when text that needs
        it is first drawn) re-wraps the text, and a size change
        queued before a test attaches a `resize` listener is delivered to it at the next frame. So a test that reads a rect, or counts events
        from a listener, calls this first. `element` is a JS expression for the element to watch (asked again on every frame); `frame` is one
        for an iframe whose own document and window are watched too (its fonts, its size, and its frames: a resize event queued for it has
        been delivered once its frames have run). Settled means: every watched document's `fonts.status` is "loaded" and the element's box
        and the watched window's size are the same on `frames` frames in a row. An AssertionError names the state when that does not
        happen within `timeout` s (never answers true on a timeout, as wait_ready)."""
        js = ("""(() => {
          const el = () => (__ELEMENT__), frame = () => (__FRAME__), FRAMES = __FRAMES__, LIMIT = __LIMIT__;
          const read = () => {
            const e = el(); if (!e) return null;
            const f = frame(), win = f ? f.contentWindow : window;
            const b = e.getBoundingClientRect();   // the layout is made (and the fonts it needs are asked for) before the status is read
            const docs = f ? [document, f.contentDocument] : [document];
            return { win, fonts: docs.map((d) => (d ? d.fonts.status : "no document")).join("/"),
                     key: [b.left, b.top, b.right, b.bottom, win.innerWidth, win.innerHeight].map((v) => Math.round(v * 100)).join(",") };
          };
          return new Promise((res) => {
            let last = null, still = 0, s = null, done = false;
            const end = (ok) => { if (!done) { done = true; res({ ok, key: s && s.key, fonts: s && s.fonts }); } };
            setTimeout(() => end(false), LIMIT);
            const step = () => {
              try { s = read(); } catch (e) { s = null; }
              if (s && s.fonts.split("/").every((x) => x === "loaded") && s.key === last) still++; else still = 0;
              last = s ? s.key : null;
              if (still >= FRAMES) return end(true);
              (s ? s.win : window).requestAnimationFrame(step);
            };
            window.requestAnimationFrame(step);
          });
        })()""".replace("__ELEMENT__", element).replace("__FRAME__", frame or "null")
                .replace("__FRAMES__", str(frames)).replace("__LIMIT__", str(int(timeout * 1000))))
        r = self.evaluate(js, timeout_ms=int(timeout * 1000) + 10000)
        assert r["ok"], f"the layout did not settle within {timeout:.0f} s (watching {element}): fonts {r['fonts']}, box {r['key']}"

    def touch(self, on: bool = True) -> None:
        """A touch screen: `(pointer: coarse)` matches (the look's 44 px controls) and `(hover: none)`; set on the open page, live."""
        self.send("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 1} if on else {"enabled": False})

    def evaluate(self, expression: str, timeout_ms: int = 25000):
        """The value of a JS expression on the page; a promise is awaited."""
        r = self.send("Runtime.evaluate", {"expression": expression, "awaitPromise": True, "returnByValue": True,
                                           "timeout": timeout_ms})
        if "exceptionDetails" in r:
            # `text` is only "Uncaught" for a thrown error; the error itself (its stack names the line) is in `exception`
            d = r["exceptionDetails"]
            what = (d.get("exception") or {}).get("description") or d.get("text") or str(d)
            raise RuntimeError(f"{what}\n  in the expression: {expression.strip()[:300]}")
        return r["result"].get("value")

    NAVIGATED = "Inspected target navigated or closed"

    def evaluate_navigating(self, expression: str, timeout_ms: int = 25000) -> None:
        """Run an expression that itself starts a navigation to another document (`history.go(-1)` onto an entry that is not this
        document). The page may replace the document before DevTools has sent the answer to this very call, and DevTools then
        answers `Inspected target navigated or closed` for it: the call did its work and only its reply was lost. That one error
        text is taken as "the navigation started" and nothing is returned; any other error surfaces. It is NOT a retry (running
        `history.go` again would walk twice), and it proves nothing about the navigation: the caller waits for the new document,
        which fails the test when the navigation never happened."""
        try:
            self.evaluate(expression, timeout_ms)
        except RuntimeError as e:
            if self.NAVIGATED not in str(e):
                raise

    def _recv(self) -> dict:
        while b"\0" not in self.buf:
            if not select.select([self.r], [], [], 30)[0]:
                raise RuntimeError("chromium did not answer within 30 s")
            chunk = self.r.read(65536)
            if not chunk:
                raise RuntimeError("chromium closed the pipe")
            self.buf += chunk
        raw, self.buf = self.buf.split(b"\0", 1)
        return json.loads(raw)

    # How long Chromium gets to exit on its own after Browser.close, and to be reaped after a kill. A loaded runner can take
    # far longer than an idle box to wind down, so the first wait is generous; a slow exit is never a test error.
    EXIT_WAIT = 30
    KILL_WAIT = 10

    def close(self) -> None:
        if self.parent is not None:
            if self.context is not None:
                try:
                    self.parent.call("Target.disposeBrowserContext", {"browserContextId": self.context})
                except Exception:
                    pass   # a Chromium that is gone is replaced for the next test (SharedChromium.get)
                self.context = None
            return
        if self.profile_lock is None:
            return   # closed already
        try:
            if self.p is not None:
                try:
                    self.call("Browser.close")
                except Exception:
                    self.p.kill()
                try:
                    self.p.wait(timeout=self.EXIT_WAIT)
                except subprocess.TimeoutExpired:
                    self.p.kill()   # this handle only, never a process by name
                    self.p.wait(timeout=self.KILL_WAIT)
        finally:
            self.w.close()
            self.r.close()
            shutil.rmtree(self.profile, ignore_errors=True)
            os.close(self.profile_lock)
            self.profile_lock = None


class SharedChromium:
    """One Chromium for the whole pytest session. Each test gets a browser context of its own in it (CDP(..., parent=...)), which is as
    clean as a Chromium of its own: no cookies, storage, cache, permissions or open pages carry over. A Chromium that has died (a test
    crashed it) is replaced by a new one for the next test, so one crash fails one test, as it did when every test had its own."""

    cdp: CDP | None = None

    @classmethod
    def get(cls, binary: str) -> CDP:
        if cls.cdp is not None and cls.cdp.p.poll() is not None:
            cls.stop()
        if cls.cdp is None:
            cls.cdp = CDP(binary, 390, 844)
        return cls.cdp

    @classmethod
    def stop(cls) -> None:
        c, cls.cdp = cls.cdp, None
        if c is not None:
            try:
                c.close()
            except Exception:
                pass


@pytest.fixture(scope="session", autouse=True)
def _shared_chromium_at_end():
    yield
    SharedChromium.stop()


_OWN_LAUNCH: dict[str, bool] = {}


def needs_own_chromium(request) -> bool:
    """A test file that reads the clipboard (it grants clipboardReadWrite) keeps a Chromium of its own per test: the clipboard is one for
    the whole browser process, not one per browser context, so a text another test copied would be there to read."""
    path = str(request.module.__file__)
    if request.node.name == "test_the_marks_the_render_and_the_recorder":
        return True   # reads the page's resource timings of a first load; in a shared Chromium the app's own files were not in them
    if path not in _OWN_LAUNCH:
        _OWN_LAUNCH[path] = "clipboardReadWrite" in Path(path).read_text(encoding="utf-8")
    return _OWN_LAUNCH[path]


def no_browser(why: str):
    """Skips a page test on a machine with no usable browser; fails it where SALA_TEST_BROWSER=required."""
    (pytest.fail if os.environ.get("SALA_TEST_BROWSER") == "required" else pytest.skip)(why)


@pytest.fixture
def browser(request):
    """A headless Chromium page at a phone's width (390 x 844), in a browser context of its own in the session's one Chromium; skipped
    when none is installed or it cannot start. A test file that reads the clipboard gets a Chromium of its own (needs_own_chromium)."""
    binary = chromium_binary()
    if not binary:
        no_browser("no headless Chromium (chromium / google-chrome on PATH, or playwright's chrome-headless-shell)")
    if needs_own_chromium(request):
        try:
            c = CDP(binary, 390, 844)
        except RuntimeError as e:
            no_browser(f"{binary} did not start headless here: {e}")
        yield c
        c.close()
        return
    try:
        try:
            c = CDP(binary, 390, 844, parent=SharedChromium.get(binary))
        except RuntimeError:
            SharedChromium.stop()   # the one Chromium is not answering: a new one, once
            c = CDP(binary, 390, 844, parent=SharedChromium.get(binary))
    except RuntimeError as e:
        SharedChromium.stop()
        no_browser(f"{binary} did not start headless here: {e}")
    yield c
    c.close()
