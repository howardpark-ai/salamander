#!/usr/bin/env python3
"""agentstate.py: the per-agent working-state snapshot the heartbeat writes and hands to stackshot (docs/stackshot-contracts.md, interface 38).

stackshot's board server runs on another machine, with no ssh to this one and no notion of which machine an agent is on. It needs, for each REGISTERED AGENT of this box
(a live or sleeping row of the session registry, docs/session-registry.md), whether the agent is busy or idle and what its running subagents are. sala decides, stackshot
only reads. The file is `<live store>/<letter>/agent-state.json`, written atomically on EVERY heartbeat run and never into git (a brief is free text), then posted:

  {"schema": 1, "written": <epoch s>, "agents": {"<agent name>": <entry>}}        the keys of an entry are ENTRY_KEYS below, the one place that names them

  state      busy | idle | unknown   busy: the pane is in a turn, or a subagent applies; idle: the pane is idle, shell or asleep and no subagent applies and read is true;
                                     unknown: read is false, or the pane's state cannot be read, or the name is not one session's. A reader never takes unknown for idle.
  since      epoch s   when the state last changed (the last file's `since` while the state is the same; else the pane's own status stamp when it flipped since the last
                       file, else `written`)
  why        one plain line
  pane       turn | idle | shell | sleeping | unknown   the CLI's registry status of the agent's pane (busy is a turn); sleeping = no claude, its marker; unknown = not readable
  read       false when the subagents could not be read (running() raised): subagents is [] then, and state is unknown
  subagents  stackshot's own `running(session, roots, now)` list (audit/subagent_tie.py), the redundant `text` key dropped and `brief` cut to BRIEF_BYTES bytes at a character
             boundary: [{"id", "description", "brief", "at", "quiet": true?, "unreadable": true?, "meta_at": <epoch s>?}]

stackshot's own code decides which subagents are running: this module IMPORTS `stackshot.audit.subagent_tie` from stackshot's production checkout (SALA_STACKSHOT_CHECKOUT,
default $SALA_STACKSHOT_DIR, else ~/stackshot), never copies its rules and never writes into that checkout (no bytecode, no git). Which of those entries count for a pane that is
not in a turn is sala's own rule (`applies`): stackshot reads the listed subagents as they are and filters none. Standard library only; the heartbeat loads this file and calls `publish` in its own process.

Settings (heartbeat.sh passes them in HB_AS_*): SALA_AGENT_STATE=off writes and posts nothing; SALA_AGENT_STATE_POST_CMD is the command the file's path is appended to (empty = no post; the default is the stackshot client's `post agent-state --file` with the machine token and STACKSHOT_CLIENT_PASS unset, since a pass opens only the New session form's calls);
SALA_AGENT_STATE_TIMEOUT is how long that command may run (30 s); SALA_STACKSHOT_CHECKOUT; SALA_AGENT_STATE_TRANSCRIPTS (the roots of Claude Code's transcripts, `:` separated);
SALA_AGENT_STATE_MAX_BODY (900000 bytes: stackshot refuses a body over 1 MB). A failure to import, write or post logs ONE line per five minutes to
$SALA_LOG_DIR/salamander-agent-state.log and never fails the heartbeat.

THE SESSION REPORT (interface 50; SALA_SESSION_STATE=on, off by default) is for a user VM, which posts with an agent key its maker placed (SALA_AGENT_KEY_PLACED),
and is all such a machine's heartbeat sends: `session_report` and `publish_sessions` below, with `post session-state --file`, the key as the client's
STACKSHOT_CLIENT_PASS and nowhere else. Every value is one of a fixed list or a time, the session's registry name apart,
which is taken only in a name's shape, and `helpers`: how many subagents run (`running_now`, the snapshot's own rule) and the
board item ids their words name, in an id's shape and nothing else. The server refuses a body with any other field or value; one
that does not know `helpers` refuses it too, and then the report goes without it for HELPERS_RETRY seconds."""
from __future__ import annotations

import calendar
import glob
import importlib
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time

SCHEMA = 1
ENTRY_KEYS = ("state", "since", "why", "pane", "read", "subagents")        # the keys of an agent's entry, in the order they are written
SUB_KEYS = ("id", "description", "brief", "at")                           # of a subagent, always; running() adds quiet, unreadable and meta_at only where they hold
SUB_FLAGS = ("quiet", "unreadable")
STATES = ("busy", "idle", "unknown")
PANES = ("turn", "idle", "shell", "sleeping", "unknown")
BRIEF_BYTES = 2048             # of a subagent's brief at most this many bytes are kept
MAX_BODY = 900000              # stackshot refuses a body over 1 MB (400, the old snapshot stays): over this, briefs are shortened
SHRINK_STEPS = (512, 0)        # …longest first, to this many bytes, then to none: an agent and its state are never dropped
LOG_GAP = 300                  # one log line of a kind per this many seconds
LOG_NAME = "salamander-agent-state.log"
STATUS_PANE = {"busy": "turn", "idle": "idle", "shell": "shell"}      # the CLI registry's status → pane; any other status (a dialog open, say) reads unknown, as the audit does
OFF_WORDS = ("off", "0", "no", "false")


# the session report: its values, and its limits
MODES = ("default", "acceptEdits", "plan", "auto", "bypassPermissions", "dontAsk", "unknown")
ACTIVITY = {"busy": "working", "waiting": "working", "idle": "idle", "shell": "idle"}     # the CLI registry's status; a sleeper is "asleep", any other status "unknown"
WINDOWS = ("none", "permission", "question", "other", "startup", "unknown")
# the mode words Claude Code draws under the input box, each after its mark
FOOTER_MODES = {"bypass permissions": "bypassPermissions", "accept edits": "acceptEdits", "auto mode": "auto",
                "plan mode": "plan", "manual mode": "default", "don't ask": "dontAsk"}
REPORT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
CONVERSATION = re.compile(r"[0-9a-fA-F-]{36}")
REPORT_GAP = 60                # a change is sent at most this often, in seconds
REPORT_ALIVE = 300             # with no change it is sent this often; a post that failed is not tried again sooner
REPORT_SLACK = 30              # an unchanged report this close to REPORT_ALIVE goes now: a 5-minute timer's runs are not exactly 300 s apart
REPORT_LOG = "salamander-session-state.log"
REPORT_SENT = "salamander-session-state.sent"
AGENT_KEY = re.compile(r"ssk_[A-Za-z0-9_-]{43}")      # an agent key as the board issues it
REPORT_MAX_BODY = 64000        # the client refuses a bigger report before sending it: over this it goes without `helpers`
HELPERS_MAX = 100              # the most helpers a session's `count` says
ITEMS_MAX = 20                 # the most item ids sent for one session
HELPERS_RETRY = 3600           # after a server refused `helpers`, the report goes without it this long
ITEM_ID = re.compile(r"(?<![A-Za-z0-9_#./-])[a-z][a-z0-9-]{0,39}#[1-9][0-9]{0,8}(?![A-Za-z0-9_#-])")     # a board item's full id
MODE_TAILS = (256 << 10, 4 << 20)     # how much of a transcript's end is read for the running process's permission mode
FOOTER_ROWS = 20               # the most non-blank lines taken for a footer under the input box


# ---- the snapshot --------------------------------------------------------------------------------------------------------------
def cut_bytes(text: str, limit: int) -> str:
    """`text` cut to at most `limit` bytes of UTF-8, at a character boundary (a cut character is dropped whole)."""
    b = text.encode("utf-8")
    return text if len(b) <= limit else b[:limit].decode("utf-8", "ignore")


def entry(state: str, since: int, why: str, pane: str, read: bool, subagents: list) -> dict:
    """One agent's entry: every key of ENTRY_KEYS, in order."""
    vals = {"state": state, "since": since, "why": why, "pane": pane, "read": read, "subagents": subagents}
    return {k: vals[k] for k in ENTRY_KEYS}


def shape(s: dict) -> dict:
    """One subagent of running()'s list as the file carries it: no `text`; description and brief always a string; times whole seconds."""
    out = {"id": str(s.get("id") or ""), "description": str(s.get("description") or ""), "brief": cut_bytes(str(s.get("brief") or ""), BRIEF_BYTES), "at": int(float(s.get("at") or 0))}
    for k in SUB_FLAGS:
        if s.get(k):
            out[k] = True
    if s.get("meta_at") is not None:
        out["meta_at"] = int(float(s["meta_at"]))
    return out


def applies(s: dict, pane: str, now: float, running_s: float) -> bool:
    """Does a subagent from running() count for this pane? The one place this is decided (stackshot filters none of what it is sent): a pane in a turn
    keeps every entry (a quiet subagent may wait on a long CI or suite run); for an idle, shell or sleeping pane a quiet one is dropped (a recycled or killed pane leaves one behind), and so is
    an unreadable one whose meta file (`meta_at`) is older than `running_s` (subagent_tie.RUNNING_S, 90 minutes: a meta with no transcript beside it). An unreadable one with no `meta_at` is kept."""
    if pane == "turn":
        return True
    if s.get("quiet"):
        return False
    return not (s.get("unreadable") and s.get("meta_at") is not None and now - float(s["meta_at"]) > running_s)


def running_now(tie, sid: str, pane: str, now: float, roots: list) -> list:
    """The entries of stackshot's running() that count for this pane (`applies`). Raises as running() does."""
    return [s for s in tie.running(sid, roots, now) if applies(s, pane, now, float(tie.RUNNING_S))]


def _plural(n: int) -> str:
    return "%d subagent%s" % (n, "" if n == 1 else "s")


def find_pane(names: set, ids: set, panes: list) -> dict | None:
    """The live pane of an agent: the registry's rows of live interactive panes (heartbeat.sh builds `panes`) whose conversation is one of the agent's or whose name is its name, the newest status wins
    (stackshot's `pane_row`, fleet/liveness.py)."""
    best = None
    for p in panes:
        if p.get("kind") not in (None, "interactive"):
            continue
        if not ((set(p.get("ids") or ()) & ids) or (p.get("name") and p["name"] in names)):
            continue
        if best is None or float(p.get("at") or 0) > float(best.get("at") or 0):
            best = p
    return best


def _iso_epoch(v) -> int | None:
    try:
        return calendar.timegm(time.strptime(str(v), "%Y-%m-%dT%H:%M:%SZ"))
    except (ValueError, TypeError, OverflowError):
        return None


def build(rows: list, panes: list, now: float, prev: dict | None, tie, roots: list) -> dict:
    """The snapshot: one entry for the name of every live row (a sleeping one too; a retired row is no agent). `rows` are the session registry's published rows (lib/sessions.py export_doc),
    `panes` the CLI registry's live panes of this box, `prev` the last file (for `since`), `tie` stackshot's subagent_tie module."""
    now_i = int(now)
    pw = prev.get("written") if isinstance(prev, dict) and isinstance(prev.get("written"), int) else 0
    pa = prev.get("agents") if isinstance(prev, dict) and isinstance(prev.get("agents"), dict) else {}
    live = [r for r in rows if isinstance(r, dict) and r.get("state") == "live" and r.get("name")]
    count: dict = {}
    for r in live:
        count[r["name"]] = count.get(r["name"], 0) + 1
    agents: dict = {}
    for r in live:
        name = str(r["name"])
        if name in agents and count[name] > 1:
            continue
        tr = [t.get("id") for t in (r.get("transcripts") or []) if isinstance(t, dict) and t.get("id")]
        stamp = None
        if count[name] > 1:
            state, why, pane, read, subs = "unknown", "two live sessions share this name", "unknown", False, []
        else:
            p = find_pane({name}, set(tr), panes)
            sid = (p.get("sessionId") if p else None) or (tr[-1] if tr else "")
            if p:
                pane = STATUS_PANE.get(str(p.get("status") or ""), "unknown")
                if pane != "unknown" and p.get("at"):
                    stamp = int(float(p["at"]) / 1000.0)
            elif r.get("sleeping"):
                pane, stamp = "sleeping", _iso_epoch(r.get("sleeping"))
            else:
                pane = "unknown"
            subs: list = []
            read = False
            if pane == "unknown":
                st = str(p.get("status") or "") if p else ""
                state, why = "unknown", ("the pane's status is '%s', not one sala reads" % st if st else "no live pane of this session on this box")
            elif not sid:
                state, why = "unknown", "the session has no transcript yet"
            else:
                try:
                    subs = [shape(s) for s in running_now(tie, sid, pane, now, roots)]
                    read = True
                except Exception as e:       # Unreadable (no transcript here, a folder that cannot be listed) or anything else: nothing can be said, and nothing is guessed
                    subs, read = [], False
                    state, why = "unknown", ("transcript not readable on this box" if e.__class__.__name__ == "Unreadable" else "subagents not readable (%s)" % e.__class__.__name__)
                else:
                    n = len(subs)
                    if pane == "turn":
                        state, why = "busy", "in a turn" + ("; %s running" % _plural(n) if n else "")
                    elif n:
                        state, why = "busy", "no turn%s; %s running" % (" (background shell)" if pane == "shell" else "", _plural(n))
                    else:
                        state, why = "idle", ("asleep" if pane == "sleeping" else "no turn") + (" (background shell)" if pane == "shell" else "") + ", no subagents"
        old = pa.get(name) if isinstance(pa.get(name), dict) else {}
        if old.get("state") == state and isinstance(old.get("since"), int) and old["since"] <= now_i:
            since = old["since"]
        elif stamp and pw and pw < stamp <= now_i:      # the pane flipped since the last file: that is the better time (no earlier file: `written`, the time of the first look)
            since = stamp
        else:
            since = now_i
        agents[name] = entry(state, since, why, pane, read, subs)
    return {"schema": SCHEMA, "written": now_i, "agents": agents}


def dump(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n"


def _size(s: str) -> int:
    return len(json.dumps(s, ensure_ascii=False).encode("utf-8"))


def fit(doc: dict, limit: int = MAX_BODY) -> tuple[str, bool]:
    """(the file's text, whether briefs were shortened). Over `limit` bytes, every brief is cut longest first to SHRINK_STEPS[0] bytes, and if the body is still over, longest first to none, stopping
    as soon as it fits. Never drops an agent, a subagent or any field but the brief's own words."""
    text = dump(doc)
    total = len(text.encode("utf-8"))
    if total <= limit:
        return text, False
    subs = [s for a in doc["agents"].values() for s in a["subagents"]]
    for cap in SHRINK_STEPS:
        for s in sorted(subs, key=lambda x: -_size(x["brief"])):
            if total <= limit:
                break
            if len(s["brief"].encode("utf-8")) > cap:
                before = _size(s["brief"])
                s["brief"] = cut_bytes(s["brief"], cap)
                total -= before - _size(s["brief"])
        if total <= limit:
            break
    return dump(doc), True


def counts(doc: dict) -> str:
    """Numbers only, for a dry run and the report: never a brief or any free text."""
    a = doc["agents"]
    c = {k: sum(1 for v in a.values() if v["state"] == k) for k in STATES}
    return "%d agents: %d busy, %d idle, %d unknown; %d subagents" % (len(a), c["busy"], c["idle"], c["unknown"], sum(len(v["subagents"]) for v in a.values()))


# ---- stackshot's module, the file, the log, the post ---------------------------------------------------------------------------
def load_tie(checkout: str):
    """stackshot's `stackshot.audit.subagent_tie` from its checkout, imported without writing bytecode into it and without leaving the checkout on sys.path."""
    ck = os.path.expanduser(checkout or "")
    if not os.path.isfile(os.path.join(ck, "stackshot", "audit", "subagent_tie.py")):
        raise ImportError("no stackshot checkout with audit/subagent_tie.py at %s" % (ck or "(unset)"))
    sys.dont_write_bytecode = True
    sys.path.insert(0, ck)
    try:
        return importlib.import_module("stackshot.audit.subagent_tie")
    finally:
        try:
            sys.path.remove(ck)
        except ValueError:
            pass


def note(log_dir: str, kind: str, msg: str, now: float | None = None, gap: float = LOG_GAP, log_name: str = LOG_NAME, tag: str = "agent-state") -> None:
    """One line in salamander-agent-state.log, at most one per `gap` seconds for each `kind` (the mark is a file beside the log). Never raises; never holds a secret.
    `log_name` and `tag` let another snapshot (lib/machinespost.py) keep its own log and marks with this same code: the mark is `<log name without .log>.<kind>.mark`."""
    try:
        now = time.time() if now is None else now
        os.makedirs(log_dir, exist_ok=True)
        mark = os.path.join(log_dir, "%s.%s.mark" % (log_name[:-4] if log_name.endswith(".log") else log_name, kind))
        try:
            if 0 <= now - os.stat(mark).st_mtime < gap:
                return
        except OSError:
            pass
        with open(mark, "w", encoding="utf-8"):
            pass
        os.utime(mark, (now, now))
        with open(os.path.join(log_dir, log_name), "a", encoding="utf-8") as f:
            f.write("[%s] %s: %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now)), tag, " ".join(str(msg).split())[:400]))
    except OSError:
        pass


def write_atomic(path: str, text: str) -> None:
    """Temp file beside it, then replace: a reader never sees a torn file. The temp file is removed when the write fails."""
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, ".%s.%d.tmp" % (os.path.basename(path), os.getpid()))
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def post(cmd: str, path: str, timeout: float, log_dir: str, log_name: str = LOG_NAME, tag: str = "agent-state", key: str = "", refused: list | None = None) -> bool:
    """Hand the file to stackshot: `cmd` (shell words) with the file's path as its last argument, at most `timeout` seconds (then its process group is killed). Anything but a clean answer is ONE
    log line per five minutes and nothing else: exit status other than 0, a timeout, a command that cannot start, or an answer on stdout that is JSON and says ok is not true (stackshot answers
    200 {ok, agents}). Returns True only when the command ran and answered cleanly, False for no command or any failure. Never raises. `log_name` and `tag` as in `note`.
    `key`: sent in place of the machine token, in the command's environment alone (STACKSHOT_CLIENT_PASS); it is taken out of whatever is logged.
    `refused`: gets the status when the command says the server refused who asked (the client's `[401]` or `[403]`), so a caller with another key can try it,
    or what was sent (`[400]`)."""
    def say(msg: str) -> None:
        note(log_dir, "post", msg, log_name=log_name, tag=tag)
    try:
        words = shlex.split(cmd or "")
    except ValueError:
        words = []
    if not words:
        return False
    try:
        p = subprocess.Popen(words + [path], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace", start_new_session=True,
                             env={**os.environ, "STACKSHOT_CLIENT_PASS": key} if key else None)
    except OSError as e:
        say("not handed to stackshot: the post command cannot start (%s)" % e.__class__.__name__)
        return False
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)       # our own child's group (start_new_session), never a process found by name
        except OSError:
            pass
        try:
            p.communicate(timeout=5)
        except Exception:      # noqa: BLE001
            pass
        say("not handed to stackshot: the post command ran longer than %s s and was stopped" % timeout)
        return False
    if key:
        out, err = (out or "").replace(key, "***"), (err or "").replace(key, "***")
    tail = " ".join((err or out or "").split())[-160:]
    if p.returncode != 0:
        status = re.search(r"\[(40[013])\]", (err or "") + (out or ""))
        if refused is not None and status:
            refused.append(int(status.group(1)))
        say("not handed to stackshot: the post command exited %d%s" % (p.returncode, (": " + tail) if tail else ""))
        return False
    try:
        ans = json.loads((out or "").strip())
    except ValueError:
        return True
    if isinstance(ans, dict) and ans.get("ok") is not True:
        say("not handed to stackshot: the answer was not ok (%s)" % " ".join(str(ans)[:120].split()))
        return False
    return True


# ---- the session report --------------------------------------------------------------------------------------------------------
def _mode(value) -> str:
    """A mode as the CLI names it, as one of MODES."""
    if value == "manual":      # the CLI's newer name for "default"
        return "default"
    return value if isinstance(value, str) and value in MODES else "unknown"


def _record(raw: bytes) -> dict:
    try:
        d = json.loads(raw)
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def _written_at(d: dict) -> float | None:
    """The epoch of a transcript record's `timestamp`, or None when it has none."""
    try:
        return calendar.timegm(time.strptime(str(d.get("timestamp"))[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, OverflowError):
        return None


def _mode_since(lines: list, started: float) -> str | None:
    """The last mode in `lines` if it was written after `started`, "unknown" if it is not shown to be, None if `lines` cannot say.
    A "permission-mode" line has no time of its own: it takes the one of the last timed record before it (the file is only appended to)."""
    found = None
    for raw in reversed(lines):
        if found is None:
            if b'"permissionMode"' not in raw:
                continue
            d = _record(raw)
            if d.get("type") not in ("permission-mode", "user") or d.get("isSidechain") or "permissionMode" not in d:
                continue
            found = _mode(d["permissionMode"])
        elif b'"timestamp"' not in raw:
            continue
        else:
            d = _record(raw)
        at = _written_at(d)
        if at is not None:
            return found if at >= started else "unknown"
    return None


def permission_mode(sid: str, roots: list, started: float | None) -> str:
    """The permission mode the conversation's transcript records last (a "permission-mode" line or a user line of the main thread), as one of MODES: only
    one written since the running process started (`started`, epoch s). "unknown" with no such record or no start time."""
    if started is None or not CONVERSATION.fullmatch(sid or ""):
        return "unknown"
    for root in roots:
        for path in glob.glob(os.path.join(glob.escape(root), "*", sid + ".jsonl")):
            for tail in MODE_TAILS:
                try:
                    with open(path, "rb") as f:
                        f.seek(max(0, os.fstat(f.fileno()).st_size - tail))
                        lines = f.read().split(b"\n")
                except OSError:
                    return "unknown"
                mode = _mode_since(lines, started)
                if mode is not None:
                    return mode
            return "unknown"
    return "unknown"


def _launch_mode(argv: list) -> str:
    """The mode the command line names, "" when it names none."""
    if "--" in argv:
        argv = argv[:argv.index("--")]
    if "--dangerously-skip-permissions" in argv:
        return "bypassPermissions"
    named = ""
    for i, word in enumerate(argv):
        if word == "--permission-mode":
            named = _mode(argv[i + 1]) if i + 1 < len(argv) else ""
        elif word.startswith("--permission-mode="):
            named = _mode(word.partition("=")[2])
    return "" if named == "unknown" else named


def process_facts(pid: int) -> tuple[float | None, str]:
    """(when the process started, epoch s; the mode its command line names). (None, "") where /proc does not say. Nothing else of the command line is kept."""
    try:
        with open("/proc/%d/stat" % pid, encoding="utf-8", errors="replace") as f:
            ticks = int(f.read().rsplit(")", 1)[1].split()[19])
        with open("/proc/stat", encoding="ascii", errors="replace") as f:
            boot = next(int(ln.split()[1]) for ln in f if ln.startswith("btime "))
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            argv = f.read().decode("utf-8", "replace").split("\0")
    except (OSError, ValueError, IndexError, StopIteration):
        return None, ""
    return boot + ticks / os.sysconf("SC_CLK_TCK"), _launch_mode(argv)


_CURSOR_ROW = re.compile(r"^[ │┃|]*❯ *[1-9]\. ")
_OPTION_ROW = re.compile(r"^[ │┃|]*(?:❯ *)?[1-9]\. +")
_FOOTER = re.compile(r"(?i)esc to (?:cancel|close|go back|exit|dismiss)|enter to (?:select|confirm|continue|submit)|press enter|any key to continue|showing detailed transcript")
_FREE_ROW = re.compile(r"^[ │┃|]*(?:❯ *)?[1-9]\. +(?:\[[ ✔xX]\] +)?(?:Type something|Chat about this)")
_ASKS = re.compile(r"^[ │┃|]*(?:Do you want to|Allow )[^?]*\?")
_TRUST_TITLE = re.compile(r"(?:Do you trust the files in this folder\?|Quick safety check: Is this a project you created or one you trust|Trust this folder\?$)")
_TRUST_YES = re.compile(r"(?:❯ *)?(?:[1-9]\. +)?Yes, (?:proceed|I trust this folder)$")
_TRUST_NO = re.compile(r"(?:❯ *)?(?:[1-9]\. +)?No, exit$")
_TRUST_FOOTER = re.compile(r"(?i)esc to (?:cancel|exit)|enter to confirm")
_MODE_LINE = re.compile(r"\s*(?:⏵⏵|⏸) (%s) on\b" % "|".join(FOOTER_MODES))


def _lines(screen: str) -> list:
    return [ln.replace("\u00a0", " ").rstrip() for ln in screen.split("\n")]


def _rules(lines: list) -> list:
    return [i for i, ln in enumerate(lines) if ln.startswith("───")]     # column 0: a box quoted in the conversation is indented


def _under_input_box(lines: list) -> list | None:
    """The non-blank lines under the input box of a screen that ends in one, else None."""
    rules = _rules(lines)
    if len(rules) < 2:
        return None
    first = lines[rules[-2] + 1]
    under = [ln for ln in lines[rules[-1] + 1:] if ln]
    return under if first.startswith(("❯", "!")) and not _CURSOR_ROW.match(first) and len(under) <= FOOTER_ROWS else None


def footer_mode(screen: str | None) -> str:
    """The mode the footer under the input box names, else "unknown". Words elsewhere on the screen are the conversation's and never count; a footer
    with no mode words says nothing (a hint can stand in their place in any mode)."""
    for ln in _under_input_box(_lines(screen or "")) or []:
        if m := _MODE_LINE.match(ln):
            return FOOTER_MODES[m.group(1)]
    return "unknown"


def _trust_question(dialog: list) -> bool:
    """The folder-trust question, which Claude Code asks before a session starts: its title, its two answers and a footer as the last line."""
    words = [ln.strip(" │┃|") for ln in dialog if ln.strip(" │┃|╭╮╰╯─")]
    return (bool(words) and bool(_TRUST_FOOTER.search(words[-1])) and any(_TRUST_TITLE.match(w) for w in words)
            and any(_TRUST_YES.match(w) for w in words) and any(_TRUST_NO.match(w) for w in words))


def window_kind(screen: str | None) -> str:
    """The window standing open on a pane's screen (`capture-pane -p` text), as one of WINDOWS. "none" only for a screen that ends in the input box and shows no
    sign of a window; "startup" for the folder-trust question; a screen that cannot be read, or one not recognised, is "unknown"."""
    if screen is None:
        return "unknown"
    lines = _lines(screen)
    shown = [ln for ln in lines if ln]
    if not shown:
        return "unknown"
    rules = _rules(lines)
    if _under_input_box(lines) is not None:
        return "unknown" if any(_CURSOR_ROW.match(ln) or _FOOTER.search(ln) for ln in lines) else "none"
    if _trust_question(lines[rules[-1] + 1:] if rules else lines):
        return "startup"
    footer = " ".join(shown[-2:])
    cursor = any(_CURSOR_ROW.match(ln) for ln in lines)
    if not (_FOOTER.search(footer) or (cursor and _OPTION_ROW.match(shown[-1]))):
        return "unknown"
    if "enter to select" in footer.lower() and ("n to add notes" in footer or any(_FREE_ROW.match(ln) for ln in lines)):
        return "question"
    dialog = lines[rules[-1] + 1:] if rules else lines
    options = [ln[m.end():] for ln in dialog if (m := _OPTION_ROW.match(ln))]
    if (any(_CURSOR_ROW.match(ln) for ln in dialog) and any(_ASKS.match(ln) for ln in dialog)
            and any(re.match(r"Yes\b", o) for o in options) and any(re.match(r"No\b", o) for o in options)):
        return "permission"
    return "other"


def _descends(pid: int, root: int) -> bool:
    for _ in range(8):
        if pid == root:
            return True
        try:
            with open("/proc/%d/stat" % pid, encoding="utf-8", errors="replace") as f:
                pid = int(f.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            return False
        if pid <= 1:
            return False
    return False


def screens(socket: str):
    """pane (as heartbeat.sh builds it) → its screen's text, or None when it cannot be read: asked of sala's tmux server, and only for a pane whose process runs under
    that server's pane of that id. A pane parked on a background job shows another conversation: None."""
    def tmux(*args: str) -> str:
        return subprocess.run(["tmux", "-S", socket, *args], capture_output=True, text=True, errors="replace", timeout=5, check=True).stdout
    try:
        roots = dict(ln.split() for ln in tmux("list-panes", "-a", "-F", "#{pane_id} #{pane_pid}").splitlines())
    except (OSError, subprocess.SubprocessError, ValueError):
        roots = {}

    def read(p: dict) -> str | None:
        m = re.search(r"%\d+$", str(p.get("tmux") or ""))
        if not m or p.get("parked") or m.group(0) not in roots or not _descends(int(p.get("pid") or 0), int(roots[m.group(0)])):
            return None
        try:
            return tmux("capture-pane", "-p", "-t", m.group(0))
        except (OSError, subprocess.SubprocessError):
            return None
    return read


def _print_mode(pid: int) -> bool:
    """Whether the process is a `claude -p` / `--print` run: a helper a session or a script starts, never the session itself."""
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            argv = f.read().split(b"\0")
    except OSError:
        return True       # gone, or not to be told apart from a helper
    if b"--" in argv:
        argv = argv[:argv.index(b"--")]
    return b"-p" in argv or b"--print" in argv


def unrecorded(socket: str):
    """tmux session name → {"tmux", "pid"} of the claude running under a pane of that name, a print-mode one apart, else None. For a session the CLI
    registry does not list (one still at a startup question has no record there)."""
    panes: dict = {}
    running: list = []
    try:
        out = subprocess.run(["tmux", "-S", socket, "list-panes", "-a", "-F", "#{pane_id}\t#{pane_pid}\t#{session_name}"],
                             capture_output=True, text=True, errors="replace", timeout=5, check=True).stdout
        for ln in out.splitlines():
            pane, pid, name = ln.split("\t", 2)
            panes.setdefault(name, []).append((pane, int(pid)))
        for d in os.listdir("/proc"):
            if not d.isdigit():
                continue
            try:
                with open("/proc/%s/comm" % d, encoding="utf-8", errors="replace") as f:
                    if f.read().strip() == "claude":
                        running.append(int(d))
            except OSError:
                pass
    except (OSError, subprocess.SubprocessError, ValueError):
        return lambda name: None

    def find(name: str) -> dict | None:
        for pane, root in panes.get(name, ()):
            for pid in sorted(running):       # the oldest first: a claude it started itself is younger
                if _descends(pid, root) and not _print_mode(pid):
                    return {"tmux": pane, "pid": pid}
        return None
    return find


def helpers_of(tie, sid: str, pane: str, now: float, roots: list) -> dict | None:
    """A session's `helpers`: {"count", "items"}, the running subagents and the item ids their description and brief name. None when that cannot be
    said (no `tie`, a pane or transcript that cannot be read, a subagent listed as unreadable): never a count of 0 on doubt."""
    if tie is None or pane == "unknown" or not sid:
        return None
    try:
        subs = running_now(tie, sid, pane, now, roots)
        if any(s.get("unreadable") for s in subs):
            return None
        ids = [i for s in subs for key in ("description", "brief") for i in ITEM_ID.findall(str(s.get(key) or ""))]
    except Exception:      # noqa: BLE001  — Unreadable or anything else: not known
        return None
    return {"count": min(len(subs), HELPERS_MAX), "items": list(dict.fromkeys(ids))[:ITEMS_MAX]}


def session_report(rows: list, panes: list, now: float, roots: list, read, moving: str = "", find=lambda name: None, facts=process_facts, tie=None) -> dict:
    """The report: {"schema", "written", "sessions": {name: {"mode", "activity", "since", "window"[, "helpers"]}}} for this machine's own registered sessions, running or asleep.
    A running session has a row whether or not the CLI registry lists it (`find`, `unrecorded`); one it has no record of that stands at a window is at "startup". `mode` is the running process's: the footer's words, else a
    transcript record written since it started, else its command line (`facts`, `process_facts`). Left out: a name two rows hold or that is no name, a session
    that neither runs nor sleeps, and a sleeper moved to a VM (`moving`, the move marks: that machine reports it). `since` is when the pane's status last
    changed, when it went to sleep, or for a startup window when the process started: null when none is recorded. `helpers` (`helpers_of`, with
    stackshot's `tie` module) is left out where it is not known."""
    live = [r for r in rows if isinstance(r, dict) and r.get("state") == "live" and isinstance(r.get("name"), str)]
    names = [r["name"] for r in live]
    sessions: dict = {}
    for r in live:
        name = r["name"]
        if names.count(name) > 1 or not REPORT_NAME.fullmatch(name):
            continue
        tr = [t.get("id") for t in (r.get("transcripts") or []) if isinstance(t, dict) and t.get("id")]
        listed = find_pane({name}, set(tr), panes)
        p = listed or find(name)
        if p:
            status = str(p.get("status") or "")
            changed = p.get("since")
            since = int(changed / 1000) if isinstance(changed, (int, float)) and changed > 0 else None
            screen = read(p)
            window = window_kind(screen)
            if status == "waiting" and window == "none":      # the CLI says a window is open
                window = "unknown"
            # the CLI records a session once it is past its startup windows: with no record, any window it stands at is one of them
            if window == "other" and not listed and not any(x.get("pid") == p.get("pid") for x in panes):
                window = "startup"
            started, launched = facts(int(p.get("proc") or p.get("pid") or 0))
            mode = footer_mode(screen)
            if mode == "unknown":
                mode = permission_mode(p.get("sessionId") or "", roots, started)
            if mode == "unknown":
                mode = launched or "unknown"
            if window == "startup":      # no conversation yet: no mode is in force
                mode = "unknown"
                since = since if since is not None or started is None else int(started)
            activity = ACTIVITY.get(status, "unknown")
            state_pane = STATUS_PANE.get(status, "unknown")
        elif r.get("sleeping") and not (moving and any(os.path.exists(os.path.join(moving, str(i))) for i in tr)):
            activity, since, window, mode = "asleep", _iso_epoch(r["sleeping"]), "unknown", "unknown"
            state_pane = "sleeping"
        else:
            continue
        sessions[name] = {"mode": mode, "activity": activity, "since": since, "window": window}
        helpers = helpers_of(tie, (p.get("sessionId") if p else None) or (tr[-1] if tr else ""), state_pane, now, roots)
        if helpers is not None:
            sessions[name]["helpers"] = helpers
    return {"schema": SCHEMA, "written": int(now), "sessions": sessions}


def placed_keys(keys_dir: str) -> list[str]:
    """The agent keys in `keys_dir` (<name>.key, as the VM's maker placed them), by file name. The board takes the machine from any one. Never printed, written or logged."""
    keys: list[str] = []
    if not keys_dir:
        return keys
    for path in sorted(glob.glob(os.path.join(glob.escape(keys_dir), "*.key"))):
        try:
            with open(path, encoding="ascii") as f:
                key = f.read(200).strip()
        except (OSError, ValueError):
            continue
        if AGENT_KEY.fullmatch(key):
            keys.append(key)
    return keys


def publish_sessions(E: dict, letter: str, rows: list, panes: list, mode: str, now: float | None = None) -> str:
    """The heartbeat's call for the session report: build it and, when it is due, write and post it. Due: REPORT_GAP after the last post when the sessions changed,
    REPORT_ALIVE after it when they did not or when it failed. With no placed key nothing is built or sent. `mode` run | nopush | dry; only run posts. Returns a count
    for a dry run, else "". Never raises."""
    log_dir = E.get("HB_AS_LOGDIR") or os.path.join(os.path.expanduser("~"), ".claude")
    try:
        state = E.get("HB_STATE", "")
        keys = placed_keys(E.get("HB_SS_KEYS", ""))
        if not state or not keys or mode == "nopush":
            return ""
        now = time.time() if now is None else now
        roots = [os.path.expanduser(x) for x in str(E.get("HB_AS_ROOTS", "")).split(":") if x] or [os.path.expanduser("~/.claude/projects")]
        sock = E.get("HB_SS_TMUX", "")
        tie = None
        if E.get("HB_AS_CHECKOUT"):
            try:
                tie = load_tie(E["HB_AS_CHECKOUT"])
            except Exception as e:      # noqa: BLE001  — the report goes without `helpers`
                if mode != "dry":
                    note(log_dir, "import", "helpers left out: stackshot's subagent_tie cannot be imported (%s)" % e.__class__.__name__, log_name=REPORT_LOG, tag="session-state")
        doc = session_report(rows, panes, now, roots, screens(sock), E.get("HB_SS_MOVING", ""), find=unrecorded(sock), tie=tie)
        if mode == "dry":
            return "session-state: %d sessions" % len(doc["sessions"])
        sent = os.path.join(log_dir, REPORT_SENT)
        plain = {**doc, "sessions": {n: {k: v for k, v in s.items() if k != "helpers"} for n, s in doc["sessions"].items()}}
        helpers_from = 0.0      # when `helpers` is sent again, after a server refused it
        if len(dump(doc).encode("utf-8")) > REPORT_MAX_BODY:
            doc = plain
        try:
            with open(sent, encoding="utf-8") as f:
                last = json.load(f)
            helpers_from = float(last.get("helpers_from") or 0)
            if now < helpers_from <= now + HELPERS_RETRY:
                doc = plain
            age = now - float(last["at"])
            changed = bool(last["ok"]) and last["sessions"] != doc["sessions"]
            wait = REPORT_GAP if changed else REPORT_ALIVE - (REPORT_SLACK if last["ok"] else 0)
            if 0 <= age < wait:
                return ""
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        path = os.path.join(state, letter, "session-state.json")
        write_atomic(path, dump(doc))
        mark = {"at": now, "ok": False, "sessions": doc["sessions"], "helpers_from": helpers_from}
        write_atomic(sent, dump(mark))       # before the post: a run that is killed in it still counts as a try
        try:
            timeout = float(E.get("HB_AS_TIMEOUT") or 30)
        except ValueError:
            timeout = 30.0
        def send(key: str, refused: list) -> bool:
            return post(E.get("HB_SS_CMD", ""), path, timeout, log_dir, log_name=REPORT_LOG, tag="session-state", key=key, refused=refused)

        for key in keys:
            refused: list = []
            ok = send(key, refused)
            if 400 in refused and doc != plain:      # a server that does not know `helpers` refuses the whole body: busy and idle still go
                refused = []
                write_atomic(path, dump(plain))
                ok = send(key, refused)
                if ok:
                    mark = {**mark, "sessions": plain["sessions"], "helpers_from": now + HELPERS_RETRY}
                    note(log_dir, "helpers", "the server refused the report with helpers, so it goes without them for %d s" % HELPERS_RETRY, log_name=REPORT_LOG, tag="session-state")
            if ok:
                write_atomic(sent, dump({**mark, "ok": True}))
            if not {401, 403} & set(refused):      # sent, or a failure another key would meet too
                break
    except Exception as e:      # noqa: BLE001  — nothing here may fail the heartbeat
        note(log_dir, "error", "not published (%s)" % e.__class__.__name__, log_name=REPORT_LOG, tag="session-state")
    return ""


def publish(E: dict, letter: str, rows: list, panes: list, mode: str) -> str:
    """The heartbeat's call: build, write and post. `E` is the heartbeat's environment (HB_AS_*), `mode` run | nopush | dry. Returns a one-line summary of counts for a dry run, else "". Never raises."""
    try:
        if str(E.get("HB_AS_ON", "on")).lower() in OFF_WORDS:
            return ""
        state = E.get("HB_STATE", "")
        log_dir = E.get("HB_AS_LOGDIR") or os.path.join(os.path.expanduser("~"), ".claude")
        if not state:
            return ""      # the live store only: with none there is nowhere to write
        path = os.path.join(state, letter, "agent-state.json")
        try:
            tie = load_tie(E.get("HB_AS_CHECKOUT", ""))
        except Exception as e:      # noqa: BLE001  — any failure to import stackshot's module: no new file, the last good one stays
            if mode != "dry":
                note(log_dir, "import", "agent-state.json not written, the last good file stays: stackshot's subagent_tie cannot be imported (%s: %s)" % (e.__class__.__name__, e))
            return ("agent-state: stackshot's subagent_tie cannot be imported (%s)" % e.__class__.__name__) if mode == "dry" else ""
        try:
            with open(path, encoding="utf-8") as f:
                prev = json.load(f)
        except (OSError, ValueError):
            prev = None
        roots = [os.path.expanduser(x) for x in str(E.get("HB_AS_ROOTS", "")).split(":") if x] or [os.path.expanduser("~/.claude/projects")]
        doc = build(rows, panes, time.time(), prev, tie, roots)
        try:
            limit = int(E.get("HB_AS_MAX_BODY") or MAX_BODY)
        except ValueError:
            limit = MAX_BODY
        text, shortened = fit(doc, limit)
        if mode == "dry":
            return "agent-state: %s; %d bytes%s" % (counts(doc), len(text.encode("utf-8")), " (briefs shortened)" if shortened else "")
        if shortened:
            note(log_dir, "shrink", "the body was over %d bytes, so subagent briefs were shortened (%d bytes now); no agent or state was dropped" % (limit, len(text.encode("utf-8"))))
        try:
            write_atomic(path, text)
        except OSError as e:
            note(log_dir, "write", "agent-state.json not written (%s)" % e.__class__.__name__)
            return ""
        if mode == "run":
            try:
                timeout = float(E.get("HB_AS_TIMEOUT") or 30)
            except ValueError:
                timeout = 30.0
            post(E.get("HB_AS_CMD", ""), path, timeout, log_dir)
    except Exception as e:      # noqa: BLE001  — nothing here may fail the heartbeat
        if E.get("HB_AS_LOGDIR"):
            note(E["HB_AS_LOGDIR"], "error", "not published (%s: %s)" % (e.__class__.__name__, e))
    return ""
