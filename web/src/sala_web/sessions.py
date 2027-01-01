"""Live Claude Code sessions (from ~/.claude/sessions/<pid>.json) and their roles (from stackshot).

Read-only: nothing here writes to tmux or to the session registry.
"""

from __future__ import annotations

import asyncio
import json
import mmap
import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import scopes as SC
from . import swr as SWR
from . import turnstate as TS
from . import moving as MV
from .config import SHELL_SESSION, Settings, chat_session, sala_setting
from .spend import normalize_model

ROLE_ORDER = {"front": 0, "back": 1}  # any other role (an old registry row) sorts after back
UNREGISTERED = "Unregistered"


@dataclass
class Session:
    pid: int
    session_id: str
    name: str
    cwd: str
    status: str
    tmux: str  # "session:@window.%pane"
    updated_at: int | None = None
    role: str | None = None
    project: str | None = None
    lane: str | None = None
    started_at: int | None = None  # the registry's startedAt: when this claude process started, epoch ms
    side: dict | None = None  # a quick (side) session's record, {"kind", "origin", "item"}; None for every other session
    parked_job: str | None = None  # the background job its conversation moved into (registry parkedJobId), else None
    agent_id: str | None = None  # sala's permanent id for the agent (sessions.json row id; outlives a rename, a recycle, a /clear), else None
    aliases: tuple[str, ...] = ()  # the names the agent had before (the registry row's aliases)
    surface: str | None = None  # "slack" for a front agent that answers the owner on Slack (the registry row's or the roles entry's surface); None is a sala session
    own_project: str | None = None  # the project the registry row names, when the row is marked no_role or carries a role (the fallback when stackshot's roles map misses the session), else None
    row_role: str | None = None  # the role the registry row carries, with a project or without (the fallback when the roles map misses the session; None for a no_role row), else None
    sleeping: str | None = None  # the ISO-Z time a sleeping session went to sleep (sala's marker); None for every live one. A sleeper has no process: pid 0, status "sleeping"
    # a sleeper's VM by this machine's move mark, when it has no link to that VM: what a row says instead of "sleeping"
    moved_to: str | None = None
    raw_status: str = ""  # the registry's own word, before turnstate.shown_status: "busy" also while a typed /compact or background work runs

    @property
    def tmux_session(self) -> str:
        return self.tmux.split(":", 1)[0] if self.tmux else ""

    @property
    def pane_id(self) -> str | None:
        m = re.search(r"(%\d+)$", self.tmux or "")
        return m.group(1) if m else None

    def _is_chat(self) -> bool:
        """Whether this is the chat session (SALA_CHAT_SESSION holds its name or its registry id)."""
        from . import sessionref      # here, not at the top: sessionref imports this module
        return sessionref.is_ref(self, chat_session())

    def to_json(self) -> dict:
        out = {
            "pid": self.pid,
            "sessionId": self.session_id,
            "name": self.name,
            "cwd": self.cwd,
            "status": self.status,
            "tmux": self.tmux,
            "tmuxSession": self.tmux_session,
            "paneId": self.pane_id,
            "role": self.role,
            "project": self.project,
            "lane": self.lane,
            "updatedAt": self.updated_at,
            "startedAt": self.started_at,
        }
        if self.side:   # only a side session carries the key, so every other session's payload is as it was
            out["side"] = self.side
        if self.parked_job:   # likewise only a parked pane: the label reads "in background job <id>"
            out["parkedJob"] = self.parked_job
        if self.agent_id:     # the page keys the owner's saved order on it (a name changes, the id does not); absent: it keys on the name
            out["agentId"] = self.agent_id
            if self.aliases:
                out["aliases"] = list(self.aliases)
        if self.surface == "slack":   # only a slack agent carries the key (absent means sala), so every other session's payload is as it was
            out["surface"] = "slack"
        if self.sleeping is not None:   # only a sleeping session carries the key, so every other session's payload is as it was
            out["sleeping"] = self.sleeping
        if self.moved_to:
            out["movedTo"] = self.moved_to
        if self._is_chat():   # only the chat session (SALA_CHAT_SESSION) carries the key: the page adds its strip to that session's view
            out["chat"] = True
        return out


# sala's lanes (salamander lib/common.sh, proc_lane), in its order: an Agent SDK entrypoint is the sdk lane (the API
# credit), CLAUDE_CODE_USE_BEDROCK=1 the bedrock lane, CLAUDE_CODE_USE_ANTHROPIC_AWS=1 the aws-platform lane
# (Claude Platform on AWS; Bedrock is asked first, as the CLI's routing does), an API key in the environment
# is the api lane, a CLAUDE_CONFIG_DIR names a second login (subscription-2), none of these is the subscription-1 login in ~/.claude
# (the two had other names once: lanestate.RENAMED reads the old words, nothing here writes them). The two
# AWS flags are the whole test, as in sala (no key sits in those lanes' environment). The directories are sala's defaults.
# the second and third logins' default config directories
LANE_DIRS = {"subscription-2": Path.home() / ".claude-team", "subscription-3": Path.home() / ".claude-ultra-2"}
# the lanes a new session can be spawned on (the New session form's list): the subscription-1 login, the second logins,
# the API key, the two AWS lanes (sala refuses one that cannot launch yet, and says why). Not sdk: its pane program only
# resumes a conversation (lib/spawn.sh refuses it; a session is spawned on another lane and moved with `sala lane sdk NAME`)
SPAWN_LANES = ("subscription-1", *LANE_DIRS, "api", "bedrock", "aws-platform")


def proc_lane(pid: int) -> str | None:
    """The lane a claude process runs on, read from its environment as `sala lane` does; None when unreadable."""
    try:
        env = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    except OSError:
        return None
    if any(e.startswith(b"CLAUDE_CODE_ENTRYPOINT=sdk-") for e in env):
        return "sdk"
    if b"CLAUDE_CODE_USE_BEDROCK=1" in env:
        return "bedrock"
    if b"CLAUDE_CODE_USE_ANTHROPIC_AWS=1" in env:
        return "aws-platform"
    if any(e.startswith(b"ANTHROPIC_API_KEY=") and len(e) > len(b"ANTHROPIC_API_KEY=") for e in env):
        return "api"
    cfg = next((e.split(b"=", 1)[1].decode(errors="replace") for e in env if e.startswith(b"CLAUDE_CONFIG_DIR=")), "")
    if not cfg:
        return "subscription-1"
    # subscription-1 signed in by a token file runs in subscription-3's directory and says so (sala's lane_config_dir)
    if b"SALA_LANE_MARK=subscription-1" in env and Path(cfg).resolve() == LANE_DIRS["subscription-3"].resolve():
        return "subscription-1"
    for lane, d in LANE_DIRS.items():
        if Path(cfg).resolve() == d.resolve():
            return lane
    return "other"


def proc_start(pid: int) -> str | None:
    """Field 22 of /proc/<pid>/stat (start time in clock ticks), as the CLI records it in procStart."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    # comm (field 2) may contain spaces and parens; split after the last ')'.
    rest = stat.rsplit(")", 1)[1].split()
    return rest[19] if len(rest) > 19 else None


def pid_alive(pid: int, recorded_start: str | None) -> bool:
    start = proc_start(pid)
    if start is None:
        return False
    # Guard against pid reuse when the registry recorded the process start time.
    return recorded_start is None or str(recorded_start) == start


def parent_pid(pid: int) -> int | None:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    rest = stat.rsplit(")", 1)[1].split()
    return int(rest[1]) if len(rest) > 1 else None


def is_same_or_descendant(pid: int, ancestor: int, max_depth: int = 8) -> bool:
    cur: int | None = pid
    for _ in range(max_depth):
        if cur is None or cur <= 1:
            return False
        if cur == ancestor:
            return True
        cur = parent_pid(cur)
    return False


def live_tmux_names() -> dict[str, str]:
    """pane id -> the current name of its tmux session. The registry keeps the name from launch, so a rename
    (sala rename) would otherwise show the old one. {} if tmux cannot be asked."""
    try:
        out = subprocess.run(["tmux", "list-panes", "-a", "-F", "#{pane_id}\t#{session_name}"],
                             capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    return dict(line.split("\t", 1) for line in out.splitlines() if "\t" in line)


def _with_live_name(tmux: str, names: dict[str, str]) -> str:
    m = re.search(r"(%\d+)$", tmux or "")
    if not m or m.group(1) not in names or ":" not in tmux:
        return tmux
    return names[m.group(1)] + ":" + tmux.split(":", 1)[1]


def job_row(parked: str, rows: list[dict], own_pid: int) -> dict | None:
    """The registry row of the background job a pane's conversation moved into. CLI 2.1.312 writes `parkedJobId` (the short
    job id, 8 characters) on the pane's row and a second row, `kind` "bg", whose `jobId` is the same and whose `sessionId` is
    the job's conversation; older CLIs wrote the fork's whole uuid in parkedJobId. So: the row whose jobId is it, else the one
    whose sessionId is it or starts with it (a short id). Never the pane's own row. sala's lib/common.sh parked_job_pid_r reads
    the same fields the same way."""
    for d in rows:
        if d["pid"] != own_pid and d.get("jobId") == parked:
            return d
    for d in rows:
        sid = d.get("sessionId") or ""
        if d["pid"] != own_pid and sid and (sid == parked or (len(parked) >= 8 and sid.startswith(parked))):
            return d
    return None


def read_live_sessions(settings: Settings) -> list[Session]:
    """The live sessions, one row each. A conversation can be moved into a background job (the CLI's "← for agents" view):
    the pane's claude stays as a viewer (status "shell", `parkedJobId`) and the registry holds a second row, the job's, under
    the same name. They are ONE session: the pane's row carries the identity (pane, name) and is marked
    `parked_job`; its status is the job's (the viewer's own is always "shell"), its sessionId the job's conversation (the
    transcript and the model are read from there), and the job's row is not listed. A job with no pane row stays listed.
    Each comes identified (identify): its registry id and name, or neither for a run sala never registered.
    A status of "busy" means a turn in progress: a "busy" row whose turn is over (background work alone) reads "idle" (turnstate.py)."""
    out: list[Session] = []
    since: dict[int, object] = {}   # a pid -> when its status changed
    names = live_tmux_names()
    rows: list[dict] = []
    for f in settings.sessions_dir.glob("*.json"):
        try:
            d = json.loads(f.read_text())
            d["pid"] = int(d["pid"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not pid_alive(d["pid"], d.get("procStart")):
            continue
        rows.append(d)
    jobs: dict[int, dict] = {}   # a parked pane's pid -> its job's row
    claimed: set[int] = set()    # the pids of job rows folded into a pane's
    for d in rows:
        parked = d.get("parkedJobId")
        if isinstance(parked, str) and parked and d.get("tmux"):
            job = job_row(parked, rows, d["pid"])
            if job is not None:
                jobs[d["pid"]] = job
                claimed.add(job["pid"])
    for d in rows:
        pid = d["pid"]
        if pid in claimed:
            continue
        parked = d.get("parkedJobId") if isinstance(d.get("parkedJobId"), str) and d.get("parkedJobId") else None
        job = jobs.get(pid)
        status, sid, updated = d.get("status", "unknown"), d.get("sessionId", ""), d.get("updatedAt")
        since[pid] = (job or d).get("statusUpdatedAt")
        if job is not None:
            status = job.get("status", "unknown")
            sid = job.get("sessionId") or sid
            if isinstance(job.get("updatedAt"), int):
                updated = max(updated, job["updatedAt"]) if isinstance(updated, int) else job["updatedAt"]
            parked = job.get("jobId") or parked
        out.append(Session(
            pid=pid,
            session_id=sid,
            name=d.get("name") or f"pid-{pid}",
            cwd=d.get("cwd", ""),
            status=status,
            raw_status=status,
            tmux=_with_live_name(d.get("tmux", ""), names),
            updated_at=updated,
            lane=proc_lane(pid),
            started_at=d.get("startedAt") if isinstance(d.get("startedAt"), int) else None,
            parked_job=parked,
        ))
    # the Shell drawer's tmux session is no Claude session: a registry row that points into it (a claude started by
    # hand inside it) is not listed either, so no list, count or send can ever aim at the owner's shell
    out = [s for s in out if s.tmux_session != SHELL_SESSION]
    identify(settings, out)
    for s in out:   # by the identified name: a copied name never reads another session's turns
        s.status = TS.shown_status(settings.sala_state_dir, s.name, s.status, since[s.pid])
    return out


SLEEP_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")   # one word that cannot read as an option: what a marker may name, and what a wake may be asked for


def read_sleeping_sessions(settings: Settings, live: list[Session]) -> list[Session]:
    """The sleeping sessions: sala ended their claude on purpose and kept their tmux session and pane-map row (sala's common.sh, THE SLEEPING SESSIONS), so
    no registry file lists them and read_live_sessions never will. One marker file a session, `<sleeping dir>/<conversation id>`, one line `<ISO-Z time> <name>`;
    a row of the pane map with that id must exist (a marker left behind by a session that is gone is no session), and it gives the working directory. Each is a
    Session with pid 0, status "sleeping" and `sleeping` set to the marker's time, so the sidebar and the overview list it and every pid-keyed call
    (transcript, stream, send) finds nothing at pid 0. A session that is live already (a wake in flight: its
    conversation, its registry row or, for a conversation no row has, its name) is not listed twice. `live` is
    read_live_sessions(), and the sleepers come identified as those do. Read-only; [] when there is no marker."""
    try:
        files = sorted(p for p in settings.sleep_dir.iterdir() if p.is_file() and not p.name.startswith("."))
    except OSError:
        return []
    if not files:
        return []
    rows: dict[str, tuple[str, str]] = {}   # conversation id -> (name, cwd)
    try:
        for line in settings.pane_map.read_text(encoding="utf-8", errors="replace").splitlines():
            c = line.split("\t")
            if len(c) >= 3 and c[1]:
                rows[c[1]] = (c[2], c[3] if len(c) > 3 else "")
    except OSError:
        return []
    have_sid = {s.session_id for s in live}
    have_name = {s.name for s in live}
    have_id = {s.agent_id for s in live if s.agent_id}
    row_of = by_conversation(load_registry_rows(settings.sala_state_dir / "sessions.json"))
    out: list[Session] = []
    for p in files:
        try:
            when, _, name = p.read_text(encoding="utf-8", errors="replace").splitlines()[0].partition(" ")
        except (OSError, IndexError):
            continue
        name = name.strip()
        if p.name not in rows or not name or not SLEEP_NAME_RE.match(name) or p.name in have_sid:
            continue
        if row_of[p.name]["id"] in have_id if p.name in row_of else name in have_name:
            continue
        out.append(Session(pid=0, session_id=p.name, name=name, cwd=rows[p.name][1], status="sleeping", tmux="",
                           sleeping=when or "", moved_to=MV.vm_of(settings.sleep_dir, p.name)))
    if any(s.moved_to for s in out):   # only a VM this machine cannot ask: a linked one says itself what runs there
        from . import vmhosts as VM   # here: it needs h11, and lib's `python3 -I -S` scripts import this module
        linked = {h.label for h in VM.hosts()}
        for s in out:
            if s.moved_to and (s.moved_to in linked or not VM._NAME.fullmatch(s.moved_to)):
                s.moved_to = None
    identify(settings, out)
    return out


# The model a pane runs NOW, for the sessions table. The transcript's latest reply alone lags: a session relaunched on a
# new model keeps showing the old one until it answers (panes kept showing the old model for an hour after a relaunch onto
# a newer one). So the sources, in order: the claude process's own command line (`--model`,
# `--effort`: sala puts both on every resume line, lib/common.sh resume_cmd), then sala's record for the session
# (models.tsv: what its next relaunch takes), then the latest reply. A CLI alias on the line (opus, sonnet) has no
# version, and the table must always show one, so it is resolved as the CLI resolves it:
# the session's own latest reply when it is of that family, else the process's ANTHROPIC_DEFAULT_<ALIAS>_MODEL, else the
# alias's default in the CLI's alias table (the model catalog of the binary the process runs). When none of these answers
# the row shows the family's name alone.
MODEL_FAMILIES = ("opus", "sonnet", "haiku", "fable")   # the CLI's aliases (sala's SALA_MODEL_FAMILIES)
ALIAS_RE = re.compile(r"([a-z]+)(\[1m\])?", re.I)       # opus, sonnet[1m]: a model name with no version


def parse_launch_flags(argv: list[str]) -> dict:
    """{"model", "effort"} from a claude command line (`--model x` or `--model=x`, the same for --effort), each only
    when present; the last occurrence wins, as the CLI's parser takes it."""
    out: dict[str, str] = {}
    for i, a in enumerate(argv):
        for flag in ("model", "effort"):
            if a == f"--{flag}" and i + 1 < len(argv) and argv[i + 1]:
                out[flag] = argv[i + 1]
            elif a.startswith(f"--{flag}=") and len(a) > len(flag) + 3:
                out[flag] = a[len(flag) + 3:]
    return out


def launch_flags(pid: int) -> dict:
    """The --model and --effort on the process's own command line (/proc/<pid>/cmdline); {} when unreadable."""
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return {}
    return parse_launch_flags([a.decode(errors="replace") for a in raw.split(b"\0") if a])


_ENV_OVERRIDE = re.compile(rb"ANTHROPIC_DEFAULT_([A-Z]+)_MODEL=(.+)", re.S)


def model_env(pid: int) -> dict[str, str]:
    """The process's alias overrides, ANTHROPIC_DEFAULT_<ALIAS>_MODEL: alias (lowercase) -> model. Nothing else is read
    out of the environment. {} when unreadable."""
    try:
        env = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    except OSError:
        return {}
    out: dict[str, str] = {}
    for e in env:
        m = _ENV_OVERRIDE.fullmatch(e)
        if m:
            out[m.group(1).decode().lower()] = m.group(2).decode(errors="replace").strip()
    return out


# The catalog Claude Code embeds in its binary (2.1.29x), as plain bytes:
#   aliases:{opus:{default:"claude-opus-5-5",per_provider:{...}},sonnet:{...},...},defaults:{},best:"fable",
#   latest_per_family:{fable:"claude-fable-5-1",opus:"claude-opus-5-5",...}
# The binary is ~250 MB: it is mapped, not read, the one anchor found with mmap.find, and only a window before it parsed.
CATALOG_ANCHOR = b"latest_per_family:{"
CATALOG_WINDOW = 16 << 10   # how far before the anchor the aliases block may start
_CATALOG_ID = rb'"(claude-[A-Za-z0-9.\-\[\]]{1,80})"'
_ALIAS_ENTRY = re.compile(rb"([a-z][a-z0-9_]{0,31}):\{default:" + _CATALOG_ID)
_FAMILY_ENTRY = re.compile(rb"([a-z][a-z0-9_]{0,31}):" + _CATALOG_ID)


def parse_catalog(path: str | Path) -> dict:
    """{"aliases": {alias: first-party id}, "latest": {family: id}} from a Claude Code binary; {} when the file has no
    catalog (another program, an older or newer layout) or cannot be read."""
    try:
        with open(path, "rb") as f:
            if os.fstat(f.fileno()).st_size == 0:
                return {}
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
                pos = m.find(CATALOG_ANCHOR)
                for _ in range(8):   # the first anchor with a catalog around it; a stray match is skipped
                    if pos == -1:
                        break
                    got = _catalog_at(m, pos)
                    if got:
                        return got
                    pos = m.find(CATALOG_ANCHOR, pos + 1)
    except (OSError, ValueError):
        return {}
    return {}


def _catalog_at(m: mmap.mmap, pos: int) -> dict:
    body = pos + len(CATALOG_ANCHOR)
    end = m.find(b"}", body, body + 4096)
    latest = {k.decode(): v.decode() for k, v in _FAMILY_ENTRY.findall(m[body:end])} if end != -1 else {}
    window = m[max(0, pos - CATALOG_WINDOW):pos]
    start = window.rfind(b"aliases:{")
    aliases = {k.decode(): v.decode() for k, v in _ALIAS_ENTRY.findall(window[start:])} if start != -1 else {}
    return {"aliases": aliases, "latest": latest} if aliases or latest else {}


# CLI 2.1.356 and later no longer hold that table as readable bytes; the CLI keeps the catalog it was served in its
# cache instead (<config dir>/cache/model-catalog/<account>-cc.json, provider_alias_targets: {alias: {"default": id}}).
# A model list, no sign-in in it.
CATALOG_CACHE_DIR = Path.home() / ".claude" / "cache" / "model-catalog"
# a box whose sessions all run under a second login's directory has its cache there only
CATALOG_CACHE_DIRS = (CATALOG_CACHE_DIR, *(d / "cache" / "model-catalog" for d in LANE_DIRS.values()))


def served_catalog(*folders: Path) -> dict:
    """parse_catalog's shape from the most recently fetched catalog in the CLI's caches; {} when there is none."""
    best: tuple[float, dict] = (-1, {})
    for f in (f for folder in folders for f in folder.glob("*-cc.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            targets = d["catalog"]["config"]["provider_alias_targets"]
            aliases = {k: v["default"] for k, v in targets.items()
                       if isinstance(v, dict) and isinstance(v.get("default"), str)}
            at = d.get("fetchedAt") or 0
            if aliases and at > best[0]:
                best = (at, {"aliases": aliases, "latest": {}})
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return best[1]


class CatalogCache:
    """parse_catalog of the binary a process runs (/proc/<pid>/exe, so a pane still on an older or since-deleted version
    gets that version's catalog), scanned once per binary for the server's lifetime: keyed by the file's device, inode,
    size and mtime. Each entry also names the binary ("binary": its file name, the CLI version). A binary with no
    readable table is answered from the CLI's cached catalog (served_catalog), read each time since the CLI
    refreshes it."""

    def __init__(self, served: Path | None = None) -> None:
        self._served = (served,) if served else CATALOG_CACHE_DIRS
        self._by_file: dict[tuple, dict] = {}
        self._lock = threading.Lock()   # overview polls run in a threadpool: one scan per binary, not one per poll

    def for_pid(self, pid: int) -> dict:
        return self.for_exe(f"/proc/{pid}/exe")

    def for_exe(self, exe: str) -> dict:
        """The catalog of the binary at `exe`: /proc/<pid>/exe for a running process, or the path of the `claude` a wake would start."""
        try:
            st = os.stat(exe)
            name = os.readlink(exe) if exe.startswith("/proc/") else os.path.realpath(exe)
        except OSError:
            return {}
        key = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
        with self._lock:
            if key not in self._by_file:
                got = parse_catalog(exe)
                if got:
                    got["binary"] = Path(name.removesuffix(" (deleted)")).name
                self._by_file[key] = got
            if self._by_file[key]:
                return self._by_file[key]
            got = served_catalog(*self._served)
        return {**got, "binary": Path(name.removesuffix(" (deleted)")).name} if got else {}


# THE SLEEPERS' WAKE PLAN. A sleeping session has no process to read a launch line, an environment or a binary from, so its Agents row says what a wake
# will start: the lane and the model, as sala resolves them for the wake (`sala sleep --list --json`, lib/sleep.sh: `lane_for_session`, and the model, effort
# and lane model ids `resume_cmd` puts on the line a wake types). The version of a model family ("opus") is then read as the CLI reads it on that lane: the
# lane's own ANTHROPIC_DEFAULT_<ALIAS>_MODEL id when it pins one (the AWS lanes), else the catalog of the `claude` the wake starts. None of sala's rules is
# copied here.
WAKE_PLAN_TTL = 30.0       # seconds an answer is kept: sala reads each sleeper's transcript for it, and the page asks every 10 s
WAKE_PLAN_TIMEOUT = 20.0
_ENV_NAME = re.compile(r"ANTHROPIC_DEFAULT_([A-Z]+)_MODEL")


def parse_wake_plans(text: str) -> dict[str, dict]:
    """{session name: {"lane", "model", "effort", "env": {alias: model}}} from `sala sleep --list --json`; {} for anything that is not that
    list (an old sala that does not know --json prints its plain list, a failing one nothing). A malformed element is skipped."""
    try:
        doc = json.loads(text)
    except ValueError:
        return {}
    out: dict[str, dict] = {}
    for d in doc if isinstance(doc, list) else []:
        if not isinstance(d, dict) or not isinstance(d.get("name"), str) or not d["name"]:
            continue
        env = d.get("env") if isinstance(d.get("env"), dict) else {}
        out[d["name"]] = {
            "lane": d["lane"] if isinstance(d.get("lane"), str) and d["lane"] else None,
            "model": d["model"] if isinstance(d.get("model"), str) and d["model"] else None,
            "effort": d["effort"] if isinstance(d.get("effort"), str) and d["effort"] else None,
            "env": {m.group(1).lower(): v for k, v in env.items() if isinstance(v, str) and v and (m := _ENV_NAME.fullmatch(k))},
        }
    return out


class WakePlans:
    """`sala sleep --list --json`, kept WAKE_PLAN_TTL seconds and asked only while a session sleeps. A sala that cannot answer (missing, slow, an
    older one) gives {} for that time, and the rows then keep what sala's record and the transcript say."""

    def __init__(self, cmd: list[str]):
        self._cmd = cmd
        self._at: float | None = None
        self._plans: dict[str, dict] = {}
        self._lock = threading.Lock()   # overview polls run in a threadpool: one sala run at a time
        self._answered = False

    def latest(self) -> dict[str, dict]:
        """The last plans at once, however old: an expired read runs in its own thread for the next ask. Only the first ask waits for sala."""
        if not self._answered:
            return self.get()
        if time.monotonic() - self._at >= WAKE_PLAN_TTL and not self._lock.locked():
            threading.Thread(target=self.get, daemon=True).start()
        return self._plans

    def get(self) -> dict[str, dict]:
        with self._lock:
            if self._at is not None and time.monotonic() - self._at < WAKE_PLAN_TTL:
                return self._plans
            self._at = time.monotonic()
            try:
                done = subprocess.run([*self._cmd, "sleep", "--list", "--json"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                      errors="replace", timeout=WAKE_PLAN_TIMEOUT, check=False)
                self._plans = parse_wake_plans(done.stdout) if done.returncode == 0 else {}
            except (OSError, subprocess.SubprocessError):
                self._plans = {}
            self._answered = True
            return self._plans


def wake_catalog(catalogs: "CatalogCache", live_pids: list[int]) -> dict:
    """The model catalog of the `claude` a wake starts: the one on PATH (else in ~/.local/bin, where the installer links it), else the one a live session runs."""
    got = catalogs.for_exe(shutil.which("claude") or str(Path.home() / ".local" / "bin" / "claude"))
    for pid in live_pids:
        if got:
            break
        got = catalogs.for_pid(pid)
    return got


def sala_models(path: Path) -> dict[str, dict]:
    """sala's models.tsv: tmux session -> {"model", "effort"} (no effort, "-": the transcript's is kept -> None).
    {} when the file is missing or unreadable; a malformed line is skipped."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    out: dict[str, dict] = {}
    for line in text.splitlines():
        parts = line.rstrip("\n").split("\t")
        if len(parts) < 2 or not parts[0] or not parts[1]:
            continue
        effort = parts[2] if len(parts) > 2 and parts[2] not in ("", "-") else None
        out[parts[0]] = {"model": parts[1], "effort": effort}
    return out


def _ts_ms(ts: object) -> float | None:
    """A timestamp as epoch milliseconds: a transcript line's ISO string (Z or an offset; none = UTC) or a number already in
    epoch ms. None when it is neither or does not read."""
    if isinstance(ts, (int, float)) and not isinstance(ts, bool):
        return float(ts)
    if not isinstance(ts, str):
        return None
    try:
        when = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.timestamp() * 1000


def _after_start(ts: object, started_at: int | None) -> bool:
    """Is the transcript line's ISO timestamp after the process start (epoch ms)? False when either is unknown."""
    if not isinstance(ts, str) or started_at is None:
        return False
    when = _ts_ms(ts)
    return when is not None and when >= started_at


def _reply_is_newer(reply: dict, record: dict, started_at: int | None) -> bool:
    """Is the latest reply later than the launch (the process start) and than the record's own time, when the record carries
    one ("ts": epoch ms or ISO)? False when the reply has no readable time or the start is unknown: nothing to compare."""
    if not _after_start(reply.get("ts"), started_at):
        return False
    made = _ts_ms(record.get("ts"))
    return made is None or _ts_ms(reply["ts"]) >= made


def is_alias(model: object) -> bool:
    return isinstance(model, str) and not model.startswith("claude-") and ALIAS_RE.fullmatch(model) is not None


_PLAIN_ID = re.compile(r"claude-[a-z0-9.-]+(\[1m\])?", re.I)


def plain_model_id(model: str) -> str:
    """A model id as the table shows it: 'claude-sonnet-5-5' from a provider's spelling of it (the bedrock lane's
    ANTHROPIC_DEFAULT_SONNET_MODEL=global.anthropic.claude-sonnet-5-5, an ARN, Vertex's @date: spend.normalize_model, with a
    [1m] kept). An id already in the plain claude- form is returned as it is, date and all."""
    if _PLAIN_ID.fullmatch(model):
        return model
    out = normalize_model(model)
    return out + "[1m]" if out.startswith("claude-") and model.lower().endswith("[1m]") else out


def resolve_alias(alias: str, reply: dict, env: dict, catalog: dict) -> tuple[str | None, str | None]:
    """(exact id, how) for a bare alias, how being "reply", "env" or "catalog"; (None, None) when nothing names it.
    A [1m] on the alias carries over to the id."""
    m = ALIAS_RE.fullmatch(alias)
    name, wide = m.group(1).lower(), m.group(2) or ""

    def widen(model: str) -> str:
        return model if not wide or model.lower().endswith("[1m]") else model + wide

    default = (catalog.get("aliases") or {}).get(name) or (catalog.get("latest") or {}).get(name)
    default = plain_model_id(default) if isinstance(default, str) else default
    fam_m = re.match(r"claude-([a-z]+)-", default or "")
    fam = name if name in MODEL_FAMILIES else (fam_m.group(1) if fam_m else None)
    full = reply.get("model")
    if fam and isinstance(full, str) and full.startswith(f"claude-{fam}-"):
        return widen(full), "reply"
    override = env.get(name)
    if override and not is_alias(override):
        return widen(plain_model_id(override)), "env"
    if default:
        return widen(default), "catalog"
    return None, None


def model_family(model: object) -> str | None:
    """The family a model names: 'opus' for claude-opus-5-5[1m], a provider's spelling of it, or the bare alias opus[1m]; None
    when it names none (or nothing)."""
    if not isinstance(model, str) or not model:
        return None
    m = re.search(r"claude-([a-z]+)-", model, re.I) or ALIAS_RE.fullmatch(model)
    return m.group(1).lower() if m else None


def pane_config_dir(pid: int) -> str:
    """The CLAUDE_CONFIG_DIR in the process's environment: "" when it sets none or the environment is unreadable."""
    try:
        env = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    except OSError:
        return ""
    return next((e.split(b"=", 1)[1].decode(errors="replace") for e in env if e.startswith(b"CLAUDE_CONFIG_DIR=")), "")


def running_model(launch: dict, record: dict | None, reply: dict, started_at: int | None,
                  env: dict | None = None, catalog: dict | None = None, default: dict | None = None) -> dict:
    """{"model", "effort", "modelSource", "effortSource", "modelAlias"} of what a pane runs now (None where nothing says).
    The model: the launch line's, else sala's record, else the latest reply's ("launch", "record", "reply"), except that a
    reply newer than the launch (started_at) and than the record's own "ts" (epoch ms or ISO, when the record has one) names
    the model whatever those say (a /model typed in the pane after it started): modelSource "reply", modelAlias None; a reply
    with no readable time, or an older one, changes nothing. When none of
    the three names one (a session on the default model that sala's idle wrap-up just cleared), the CLI's default
    (`default["model"]`, spawn.claude_defaults: the default lane's settings.json), modelSource "default".
    A bare alias from any of them (opus) is resolved (resolve_alias: the latest reply of its family, the env override `env`,
    the binary's `catalog`): modelSource is then "alias", or stays "default" for the default's, and modelAlias says
    {"name": the alias, "from": "launch", "record" or "default", "via": "reply", "env", "catalog" or None, "binary": the
    CLI version whose catalog answered}. Unresolved, the model stays the alias with via None, which the page shows as the
    family's name alone. The effort: the launch line's, the record's, the reply's, else `default["effort"]`, effortSource
    naming which ("launch", "record", "reply", "default"), with a newer reply's effort, when it carries one, first; the default's effort is taken only when the model is the
    default one or of the default model's family (after an alias is resolved: `--model opus` resolved to claude-opus-5-5
    is of opus), since it is that family's setting: another family's pane keeps effort None. A default that is empty or
    missing is no default: the model and effort stay None, as before."""
    record = record or {}
    default = default or {}
    model = source = None
    for src, d in (("launch", launch), ("record", record), ("reply", reply), ("default", default)):
        if isinstance(d.get("model"), str) and d["model"]:
            model, source = d["model"], src
            break
    alias = None
    if is_alias(model):
        full, via = resolve_alias(model, reply, env or {}, catalog or {})
        alias = {"name": model, "from": source, "via": via,
                 "binary": (catalog or {}).get("binary") if via == "catalog" else None}
        model, source = full or model, "default" if source == "default" else "alias"
    # a reply newer than the launch (and than the record) is what the pane runs now, whatever the launch line or the record
    # say: a /model typed in the pane. The same model keeps the marks it already has (launch, or an alias a reply resolved).
    newer = _reply_is_newer(reply, record, started_at)
    reply_model = reply.get("model")
    if newer and isinstance(reply_model, str) and reply_model and not is_alias(reply_model) and reply_model != model:
        model, source, alias = reply_model, "reply", None
    effort = effort_source = None
    # the default's effort belongs to the default model's family (claude_defaults reads it from that family's settings): it
    # fills the gap only when the model is the default itself, or of the same family once an alias is resolved
    fam = model_family(model)
    default_fits = source == "default" or (fam is not None and fam == model_family(default.get("model")))
    for src, d in (("launch", launch), ("record", record), ("reply", reply), ("default", default)):
        if src == "default" and not default_fits:
            continue
        if isinstance(d.get("effort"), str) and d["effort"]:
            effort, effort_source = d["effort"], src
            break
    if newer and isinstance(reply.get("effort"), str) and reply["effort"] and reply["effort"] != effort:
        effort, effort_source = reply["effort"], "reply"
    return {"model": model, "effort": effort, "modelSource": source, "effortSource": effort_source, "modelAlias": alias}


class RolesCache(SWR.Held):
    """`client.py get roles`, cached for settings.roles_ttl seconds. A failure keeps the last good answer. `get` waits for a read
    that is due; `listed` is the session list's, which waits only when swr.Held says so."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._roles: dict[str, dict] = {}
        self._fetched: float | None = None   # None: not asked yet (0.0 would look "just asked" within roles_ttl of the machine's boot)
        self.last_error: str | None = None
        super().__init__()

    async def get(self) -> dict[str, dict]:
        await self.fresh()
        return self._roles

    async def listed(self, mark=None) -> dict[str, dict]:
        await self.held(mark)
        return self._roles

    def _due(self) -> bool:
        return self._fetched is None or time.monotonic() - self._fetched >= self.settings.roles_ttl

    async def _load(self) -> None:
        self._fetched = time.monotonic()
        if not self.settings.roles_cmd:   # SALA_STACKSHOT_DIR is empty: no stackshot on this box, nothing to ask
            self.last_error = "no roles command: SALA_STACKSHOT_DIR is empty (no stackshot on this box)"
            return
        try:
            proc = await asyncio.create_subprocess_exec(
                *self.settings.roles_cmd,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=15)
            if proc.returncode != 0:
                raise RuntimeError(f"roles command exited {proc.returncode}")
            sessions = json.loads(stdout).get("sessions") or {}
            if not isinstance(sessions, dict):
                raise ValueError("roles: 'sessions' is not an object")
            self._roles = sessions
            self.last_error = None
        except Exception as e:  # tolerate failure: keep the last good roles
            self.last_error = f"{type(e).__name__}: {e}"


class RosterCache:
    """`client.py get roster`, cached for settings.roster_ttl seconds. A failure keeps the last good answer."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._roster: dict = {}
        self._fetched: float | None = None
        self._lock = asyncio.Lock()
        self.last_error: str | None = None

    async def get(self) -> dict:
        async with self._lock:
            if self._fetched is not None and time.monotonic() - self._fetched < self.settings.roster_ttl:
                return self._roster
            self._fetched = time.monotonic()
            if not self.settings.roster_cmd:   # SALA_STACKSHOT_DIR is empty: no stackshot on this box, nothing to ask
                self.last_error = "no roster command: SALA_STACKSHOT_DIR is empty (no stackshot on this box)"
                return self._roster
            try:
                proc = await asyncio.create_subprocess_exec(
                    *self.settings.roster_cmd,
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
                stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=15)
                if proc.returncode != 0:
                    raise RuntimeError(f"roster command exited {proc.returncode}")
                roster = json.loads(stdout)
                if not isinstance(roster, dict) or not isinstance(roster.get("agents"), dict):
                    raise ValueError("roster: 'agents' is not an object")
                self._roster = roster
                self.last_error = None
            except Exception as e:  # tolerate failure: keep the last good roster
                self.last_error = f"{type(e).__name__}: {e}"
            return self._roster


# The fleet names sessions <scope>-<project>...; the scopes are this box's (scopes.py: SALA_SCOPES, else stackshot's list, else
# none); anything else is "other".
OTHER_SCOPE = "other"


def session_scope(name: str) -> str:
    prefix = name.split("-", 1)[0]
    return prefix if prefix in SC.names() else OTHER_SCOPE


def project_title(slug: str, scope: str) -> str:
    """'projects/demo-docs' under demo -> 'docs'; 'example/field-notes' -> 'field-notes'; 'projects/tracker' -> 'tracker'."""
    t = slug.split("/", 1)[1] if "/" in slug else slug
    if scope != OTHER_SCOPE and t.startswith(scope + "-") and len(t) > len(scope) + 1:
        t = t[len(scope) + 1:]
    return t


def _project_scope(members: list[Session]) -> str:
    """The scope most of the project's sessions carry; a tie goes to the first session in role order (front first)."""
    counts: dict[str, int] = {}
    for s in members:
        counts[session_scope(s.name)] = counts.get(session_scope(s.name), 0) + 1
    top = max(counts.values())
    for s in members:  # already sorted front, back, then by name
        if counts[session_scope(s.name)] == top:
            return session_scope(s.name)
    return OTHER_SCOPE


def load_registry_rows(path: Path) -> list[dict]:
    """Every row of sala's session registry (`sessions.json`, docs/session-registry.md), live and retired; [] when the file is missing or
    unreadable. Read-only."""
    try:
        with open(path, encoding="utf-8") as f:
            rows = (json.load(f) or {}).get("sessions") or {}
    except (OSError, ValueError, AttributeError):
        return []
    if not isinstance(rows, dict):
        return []
    return [r for r in rows.values() if isinstance(r, dict) and isinstance(r.get("id"), str) and r["id"]]


def fleet_pane_pids(socket_name: str = "") -> dict[str, int]:
    """tmux session name -> the pid of its first pane, on sala's own tmux server (sala's fleet_socket), whichever
    server the caller is in. A pane id repeats from server to server, a pid does not. {} if it cannot be asked."""
    default = f"{os.environ.get('TMUX_TMPDIR') or '/tmp'}/tmux-{os.geteuid()}/default"
    where = ["-L", socket_name] if socket_name else ["-S", sala_setting("SALA_TMUX_SOCKET") or default]
    try:
        fields = "#{window_index}\t#{pane_index}\t#{pane_pid}\t#{session_name}"
        out = subprocess.run(["tmux", *where, "list-panes", "-a", "-F", fields],
                             capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    first: dict[str, tuple[int, int, int]] = {}
    for line in out.splitlines():
        c = line.split("\t", 3)
        if len(c) == 4 and all(x.isdigit() for x in c[:3]):
            pane = (int(c[0]), int(c[1]), int(c[2]))
            first[c[3]] = min(pane, first.get(c[3], pane))
    return {name: pane[2] for name, pane in first.items()}


def own_pane_check(sessions_dir: Path, socket_name: str = "") -> Callable[[Session, dict], bool]:
    """Whether a session is the registry row's own claude, for a row its conversation id does not name: its process
    runs under the first pane of the row's tmux session on sala's server, with no other claude (a registry record)
    between the two. A run on another server, in another pane or window, outside tmux, or started by the session's
    claude is not."""
    panes: dict[str, int] | None = None

    def own(s: Session, row: dict) -> bool:
        nonlocal panes
        if panes is None:
            panes = fleet_pane_pids(socket_name)
        root = panes.get(str(row.get("pane") or row.get("name")))
        pid: int | None = s.pid
        while root and pid and pid > 1:
            if pid != s.pid and _is_claude(sessions_dir, pid):
                return False
            if pid == root:
                return True
            pid = parent_pid(pid)
        return False

    return own


def _is_claude(sessions_dir: Path, pid: int) -> bool:
    """Whether a live claude's registry record names this pid."""
    try:
        record = json.loads((sessions_dir / f"{pid}.json").read_text())
        return pid_alive(pid, record.get("procStart"))
    except (OSError, ValueError, AttributeError):
        return False


def by_conversation(rows: list[dict]) -> dict[str, dict]:
    """Conversation id -> the registry row it belongs to (its `transcripts`); a live row wins over a retired one."""
    out: dict[str, dict] = {}
    for r in sorted(rows, key=lambda r: r.get("state") == "retired"):
        for t in r.get("transcripts") or []:
            if isinstance(t, dict) and isinstance(t.get("id"), str) and t["id"]:
                out.setdefault(t["id"], r)
    return out


def registered_rows(sessions: list[Session], rows: list[dict],
                    own: Callable[[Session, dict], bool]) -> list[dict | None]:
    """THE IDENTITY CHECK: for each session, the live row of sala's registry it is; None for a run never registered.
    Whatever asks which session a process, a transcript or a reply belongs to asks here: the lists and the notifier
    (through read_live_sessions), the chat store's hook and `sala chat send` (lib/chatstore.py).
    A session is a row's by its conversation id (the row's `transcripts`). A conversation not recorded yet (a new
    session, a /clear) is the row's when `own` (own_pane_check) says its claude is the one in the row's own pane.
    A name proves nothing, any claude can be given one: here it only finds the row to ask `own` about, as the tmux
    session does. A row is one session's: of several with its conversations, the one in its pane, else the latest."""
    live = [r for r in rows if r.get("state") != "retired"]
    row_of = by_conversation(live)
    out: list[dict | None] = [None] * len(sessions)
    taken: set[str] = set()
    holders: dict[str, list[int]] = {}
    for i, s in enumerate(sessions):
        if s.session_id in row_of:
            holders.setdefault(row_of[s.session_id]["id"], []).append(i)
    # the conversation first, for every session, so no other match takes a row another session owns by it
    for rid, found in holders.items():
        row = row_of[sessions[found[0]].session_id]
        if len(found) > 1:
            order = [t.get("id") for t in row["transcripts"] if isinstance(t, dict)]
            found.sort(key=lambda i: (own(sessions[i], row), order.index(sessions[i].session_id)), reverse=True)
        out[found[0]] = row
        taken.add(rid)
    for i, s in enumerate(sessions):
        if out[i] is None:
            free = (r for r in live if r["id"] not in taken)
            asked = (r for r in free if r.get("name") == s.name or r.get("pane") == s.tmux_session)
            mine = next((r for r in asked if own(s, r)), None)
            if mine is not None:
                out[i] = mine
                taken.add(mine["id"])
    return out


def _held(name: str, rows: list[dict]) -> bool:
    """Whether `name` addresses a registry row, live or retired: its name, one it had, its id (or the start of it), one
    of its conversations."""
    return name in by_conversation(rows) or any(
        name in (r["id"], r.get("name"), *(r.get("aliases") or ())) or (len(name) >= 8 and r["id"].startswith(name))
        for r in rows)


def attach_agent_ids(sessions: list[Session], rows: list[dict], own: Callable[[Session, dict], bool]) -> None:
    """Make each session what the registry says it is (registered_rows). One with a row gets the row's permanent id, so
    a saved order survives what changes a name (a rename, a recycle that resumes a new conversation, a /clear), its name
    (the claude's own record may still carry the old one, or one typed into it), its old names and its project.
    One with no row (a headless run, one started by hand) gets no id, and keeps its name only while no row has or had
    it: a run that goes by a registered session's name is listed as `pid-<pid>`, as a claude with no name is. So whatever is
    looked up by a session's name afterwards (role, project, read marker, outbox, chat) is never another session's."""
    for s, row in zip(sessions, registered_rows(sessions, rows, own), strict=True):
        if row is None:
            if _held(s.name, rows):
                s.name = f"pid-{s.pid}" if s.pid else s.session_id
            continue
        s.agent_id = row["id"]
        if isinstance(row.get("name"), str) and row["name"]:
            s.name = row["name"]
        s.aliases = tuple(a for a in row.get("aliases") or [] if isinstance(a, str) and a)
        if row.get("surface") == "slack":
            s.surface = "slack"
        project = row["project"] if isinstance(row.get("project"), str) and row["project"] else None
        if isinstance(row.get("role"), str) and row["role"]:
            s.own_project, s.row_role = project, row["role"]   # an agent the roles map may miss (an agent of no project; a project page that moved or became a redirect): the row still names role and any project
        elif row.get("no_role"):
            s.own_project = project   # `spawn --role none`: the row, not stackshot's roles map, knows the project


def identify(settings: Settings, sessions: list[Session]) -> None:
    """attach_agent_ids with this box's registry and panes. The two readers call it, so no caller holds a session that
    was not identified."""
    attach_agent_ids(sessions, load_registry_rows(settings.sala_state_dir / "sessions.json"),
                     own_pane_check(settings.sessions_dir, settings.tmux_socket_name))


def board_pair(roles: dict[str, dict]) -> dict[str, dict]:
    """{"front" and/or "back": {"id", "name"}} of the board's own agents that sit on no project: the roles map's
    `board_agent` entries (one that says `renamed_to` is passed over: the new name has its own). "id" is the registry
    id, None when the entry has none. {} when the map holds two of one side: it also carries other boards' agents, and
    no entry says whose it is."""
    pair: dict[str, dict] = {}
    for n, e in roles.items():
        if isinstance(e, dict) and e.get("board_agent") and not e.get("renamed_to"):
            side = str(e.get("role"))
            if side in pair:
                return {}
            pair[side] = {"id": e.get("id") or None, "name": n}
    return pair


def keep_board_pair(sessions: list[Session], roles: dict[str, dict], rows: list[dict]) -> None:
    """Keep the board's own two agents in one group while they sit on no project (board_pair, matched by registry id):
    the project the back agent's registry row names, else the front's; neither names one: nothing changes. The
    sessions come identified from the readers (identify); `rows` is load_registry_rows()."""
    pair = board_pair(roles)
    ids = [i for side in ("back", "front") if (i := pair.get(side, {}).get("id"))]
    projects = {r["id"]: r.get("project") for r in rows}
    home = next((p for i in ids if isinstance(p := projects.get(i), str) and p), None)
    for s in sessions:
        if home and s.agent_id in ids:
            s.own_project = home


def side_records(side_dir: Path | None) -> dict[str, dict]:
    """sala's side records (`<sala state>/side/<name>.side`, key=value lines written by `sala spawn --side`):
    session name -> the record's {"kind": fork | discuss, "origin", "project", "item"}. {} when the directory is missing or
    unreadable; a file that cannot be read is skipped. Read-only; the retired ones (side/retired/) are not here."""
    out: dict[str, dict] = {}
    if side_dir is None:
        return out
    try:
        files = list(side_dir.glob("*.side"))
    except OSError:
        return out
    for f in files:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rec: dict[str, str] = {}
        for line in text.splitlines():
            k, sep, v = line.partition("=")
            if sep and k and k not in rec:
                rec[k] = v
        name = rec.get("name") or f.name[:-len(".side")]
        out[name] = {"kind": rec.get("kind", ""), "origin": rec.get("origin", ""), "project": rec.get("project", ""),
                     "item": rec.get("item", "")}
    return out


def side_project(name: str, records: dict[str, dict], roles: dict[str, dict]) -> str | None:
    """The project a side session is grouped under, from its record: a discuss session's is the project of its item; a
    fork's is the group its origin has now (the origin's own entry in `roles`, or, when the origin is itself a side session,
    the one its record gives, up the chain), else the project the record kept when the fork was made. None when there is no
    record, or it leads to no project (the session then stays in Unregistered)."""
    seen: set[str] = set()
    while name in records and name not in seen:
        seen.add(name)
        rec = records[name]
        if rec["kind"] == "discuss":
            return rec["project"] or None
        origin = rec["origin"]
        if origin:
            proj = (roles.get(origin) or {}).get("project")
            if proj:
                return proj
        if rec["project"]:
            return rec["project"]
        name = origin
    return None


def nearest_project(slug: str, types: dict[str, str]) -> str | None:
    """The page a session's group is: `slug` itself when its page is `type: project`, else its nearest parent by slug prefix
    that is (`projects/a/b/c` -> `projects/a/b` -> `projects/a`; the directory alone is no page). None when no page on the way
    is a project, or `types` (spawn.page_types: page key -> type) does not know it."""
    parts = slug.split("/")
    for n in range(len(parts), 1, -1):
        key = "/".join(parts[:n])
        if types.get(key) == "project":
            return key
    return None


def roles_by_id(roles: dict[str, dict]) -> dict[str, dict]:
    """The roles map's entries by the conversation id each carries (an entry sala could not read has none and is not in it)."""
    out: dict[str, dict] = {}
    for e in roles.values():
        if isinstance(e, dict) and isinstance(e.get("id"), str) and e["id"]:
            out.setdefault(e["id"], e)
    return out


def role_entry(s: Session, roles: dict[str, dict], by_id: dict[str, dict] | None = None) -> dict:
    """The roles entry of a session: by its id (a rename keeps it; the entry under the session's own name wins when two names carry
    the id), else by its name (an entry that carries an id counts only when the session has no agent_id to differ from it), else the entry keyed on its Claude session id. {} when none.
    `by_id` is roles_by_id(roles), built once by a caller that asks for many sessions."""
    by_id = roles_by_id(roles) if by_id is None else by_id
    for i in (s.agent_id, s.session_id):
        if i and i in by_id:
            own = roles.get(s.name)
            return own if isinstance(own, dict) and own.get("id") == i else by_id[i]
    own = roles.get(s.name)
    if isinstance(own, dict) and (not own.get("id") or not s.agent_id):   # no agent_id: nothing of the entry's id kind to compare, so the name finds it
        return own
    return roles.get(s.session_id) or {}


def group_sessions(sessions: list[Session], roles: dict[str, dict], side: dict[str, dict] | None = None,
                   types: dict[str, str] | None = None) -> list[dict]:
    """Scopes (this box's, then other), each holding its project groups (by title), each holding its sessions
    (front agents first). Sessions with no project go to a last 'Unregistered' scope that holds one group of the
    same name, not split by scope. `side` is side_records(): a quick session is on no page's agents map, so when stackshot
    gives it no project its record does (side_project), and it is grouped there, with no role of its own.
    `types` is the pages' `type` field (spawn.page_types): a group exists only for a page whose type is `project`, and a
    session whose page is a sub-page or a note page is grouped under its nearest parent that is one (nearest_project); one
    with none stays in Unregistered unless its registry row names a project (own_project): then it is grouped there, under that
    project's nearest project parent; when it has none, under the row's own key if `types` knows the page the roles name, else under the roles' key.
    None (no pages checkout to read) leaves the project as stackshot's roles name it."""
    groups: dict[str, list[Session]] = {}
    side = side or {}
    by_id = roles_by_id(roles)
    for s in sessions:
        r = role_entry(s, roles, by_id)
        s.role = r.get("role")
        s.project = r.get("project")
        if not s.project:   # the roles map misses the session (a no_role session or an agent of no project is on no agents map; an agent's page may be a redirect): its registry row gives the project, and the role when the map has none
            s.project = s.own_project
            s.role = s.role or s.row_role
        if r.get("surface") == "slack":   # the roles file's entry says so too (only when slack); the registry row's mark, set by attach_agent_ids, stays
            s.surface = "slack"
        rec = side.get(s.name)
        if rec:
            s.side = {"kind": rec["kind"], "origin": rec["origin"], "item": rec["item"]}
            if not s.project:
                s.project = side_project(s.name, side, roles)
        if types is not None and s.project:
            near = nearest_project(s.project, types)
            if near is None and s.own_project:
                # the page the map names is no project but the row names one: its nearest project parent. When `types` knows neither, the map's
                # key stands if `types` has never heard of it (a project the record does not list): the row was written when the session started
                near = nearest_project(s.own_project, types) or (s.own_project if s.project in types else s.project)
            s.project = near
        groups.setdefault(s.project or UNREGISTERED, []).append(s)

    by_scope: dict[str, list[dict]] = {}
    for k, ms in groups.items():
        members = sorted(ms, key=lambda s: (ROLE_ORDER.get(s.role or "", 2), s.name.lower()))
        if k == UNREGISTERED:
            continue
        scope = _project_scope(members)
        by_scope.setdefault(scope, []).append(
            {"key": k, "title": project_title(k, scope), "scope": scope, "sessions": [s.to_json() for s in members]})
    result = []
    for scope in (*SC.names(), OTHER_SCOPE):
        if scope in by_scope:
            gs = sorted(by_scope[scope], key=lambda g: (g["title"].lower(), g["key"]))
            result.append({"key": scope, "title": scope, "groups": gs})
    if UNREGISTERED in groups:
        members = sorted(groups[UNREGISTERED], key=lambda s: s.name.lower())
        result.append({"key": UNREGISTERED, "title": UNREGISTERED, "flat": True, "groups": [
            {"key": UNREGISTERED, "title": UNREGISTERED, "scope": UNREGISTERED, "sessions": [s.to_json() for s in members]}]})
    return result


STATUS_LABEL = {"busy": "working", "shell": "shell", "waiting": "needs input"}   # "sleeping" and "idle" go as they are


NO_BOARD = "none"   # the Board column of an agent the roster does not list, or lists with no board


def roster_boards(roster: dict) -> dict[str, str]:
    """Each agent's own board from stackshot's roster (`client.py get roster`: {"agents": {name: {"board", "aliases", ...}}}), keyed
    by the agent's name and by each alias (a name wins over another agent's alias). An agent the roster gives no board is not in it."""
    agents = roster.get("agents") if isinstance(roster, dict) else None
    if not isinstance(agents, dict):
        return {}
    out: dict[str, str] = {}
    for name, a in agents.items():
        if isinstance(a, dict) and isinstance(a.get("board"), str) and a["board"].strip():
            out[name] = a["board"].strip()
    for name, a in agents.items():
        if name in out:
            for alias in a.get("aliases") or []:
                if isinstance(alias, str):
                    out.setdefault(alias, out[name])
    return out


def overview_rows(sessions: list[Session], roles: dict[str, dict], side: dict[str, dict] | None = None,
                  types: dict[str, str] | None = None, boards: dict[str, str] | None = None) -> list[dict]:
    """One row per session for the sessions table, in the sidebar's order (scope, project, front/back, name).
    The rows carry cwd, sessionId, tmuxSession and startedAt so the caller can find each transcript and sala's record
    and tell a reply newer than the process; it adds the model (running_model). `board` is the agent's own board (`boards` is
    roster_boards(): looked up by the session's name, then its id), "none" when the roster does not give it one."""
    boards = boards or {}
    rows = []
    for sc in group_sessions(sessions, roles, side, types):
        for g in sc["groups"]:
            for s in g["sessions"]:
                rows.append({
                    "name": s["name"], "pid": s["pid"], "sessionId": s["sessionId"], "cwd": s["cwd"],
                    "tmuxSession": s["tmuxSession"], "startedAt": s["startedAt"],
                    "scope": sc["key"], "project": s["project"],
                    "projectTitle": g["title"] if s["project"] else None,
                    "role": s["role"], "status": STATUS_LABEL.get(s["status"], s["status"]), "lane": s["lane"],
                    "board": boards.get(s["name"]) or boards.get(s["sessionId"]) or NO_BOARD,
                    **({"parkedJob": s["parkedJob"]} if s.get("parkedJob") else {}),
                    **({"surface": "slack"} if s.get("surface") == "slack" else {}),
                    **({"sleeping": s["sleeping"]} if s.get("sleeping") is not None else {}),
                    **({"movedTo": s["movedTo"]} if s.get("movedTo") else {}),
                })
    return rows


def find_session(settings: Settings, pid: int) -> Session | None:
    for s in read_live_sessions(settings):
        if s.pid == pid:
            return s
    return None
