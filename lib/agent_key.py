#!/usr/bin/env python3
"""`sala agent-key`: a pane's own stackshot agent key, for a direct MCP connection (docs/agent-keys.md). Standard library only.

  ensure <session>   make the session's key when it has none, or the one it has was issued under an earlier name of it (asks the board host over ssh, the
                     answer goes straight into a 0600 file) and write its MCP config file; prints `ok` or `already there`, never the key
  header <session>   one JSON object of request headers for Claude Code's `headersHelper`; non-zero and a short text when there is no key
  revoke <session>   revoke the key on the board host, then delete the key file and the config file; a missing key is fine
  list               the sessions that have a key file (names only)
  orphans            the agent names a key was issued under that its session was renamed away from and no session row or published fleet row carries
  path <session>     the session's MCP config file
  migrate            move files named by a session name to ids again, after an unmigrate
  unmigrate [--dry-run]   before a rollback: put the files back under session names, and keep them there until `migrate`

The key is never printed, logged, put in an environment variable, a command line or a settings file: it lives in the key file, and `header` hands it to
Claude Code on standard output.

<session> is a registry id or the name of a live session (lib/sessions.py). The files are named by the board and the id (<board>-<id>.key, .mcp.json, .board, .agent), so a
rename moves nothing and a new session of an old name never finds another's key. `.agent` holds the name (and board) the board host issued the key under,
since it issues and revokes by name; each further line is an earlier one still to be revoked. Files named by a session name (the layout before) are moved
to their session's id by any verb. A registry that cannot be read refuses every verb that touches a key (with SALA_SESSIONS=off, `revoke` alone still runs). Configuration is read by the caller (bin/salamander sources the config file) from SALA_AGENT_KEY_* variables."""
import calendar
import fcntl
import fnmatch
import glob
import json
import os
import re
import shlex
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
WORD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@:-]{0,127}$")
PATH_RE = re.compile(r"^[A-Za-z0-9/._~+-]{1,512}$")
HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9-]{1,64}$")
KEY_MAX = 4096
SESSION_ID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
KINDS = ("key", "mcp.json", "board", "agent", "pending", "owner")   # the key first: with it gone no launch line carries the config file


class Refused(Exception):
    """A short text for the caller; never holds a key."""


class Held(Refused):
    """Refused because another session runs on the key (exit 3): a launch under the name goes without the config file."""


def env(name, default=""):
    return os.environ.get("SALA_AGENT_KEY_" + name, default)


def state_dir():
    v = os.environ.get("SALA_STATE_DIR")
    if v:
        return v
    return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state"), "salamander")


def keys_dir():
    return os.path.join(state_dir(), "agent-keys")


def check_name(s):
    if not isinstance(s, str) or not NAME_RE.match(s):
        raise Refused("not a session name: %r" % s[:40] if isinstance(s, str) else "no session name")
    return s


def raw_file(disk, ext):
    """The file of the on-disk stem DISK, as written."""
    return os.path.join(keys_dir(), check_name(disk) + "." + ext)


def variants(sid):
    """The on-disk stems the files of the id SID are under now: `<prefix>-<id>` or the bare id."""
    try:
        names = os.listdir(keys_dir())
    except OSError:
        return []
    pat = re.compile(r"^((?:[A-Za-z0-9][A-Za-z0-9._-]*-)?%s)\.(?:%s)$" % (re.escape(sid), "|".join(map(re.escape, KINDS))))
    return sorted({m.group(1) for m in map(pat.match, names) if m})


def disk(stem):
    """The on-disk stem of STEM. A bare id is looked up (the stem with the newest key file first); a name, or a stem that has its prefix, is as written."""
    if not SESSION_ID_RE.fullmatch(stem):
        return stem
    def age(v):
        try:
            return os.path.getmtime(raw_file(v, "key"))
        except OSError:
            return -1.0
    found = variants(stem)
    return max(found, key=lambda v: (age(v), v != stem)) if found else stem


def logical(stem):
    """The id an on-disk stem `<prefix>-<id>` holds; any other stem is itself."""
    m = re.search(r"-(%s)$" % SESSION_ID_RE.pattern, stem)
    return m.group(1) if m else stem


def tagged(sid, name, board):
    """The on-disk stem of a new file of the id SID. Every key's files begin with the board it is for (else the board its session name begins
    with, else the name's first word), so a rule that matches paths can tell one board's keys from another's."""
    if not SESSION_ID_RE.fullmatch(sid):
        return sid
    if not WORD_RE.match(board or ""):
        known = [b for b in board_configs() if name.startswith(b)]
        board = max(known, key=len) if known else name.split("-")[0]
    return "%s-%s" % (board, sid) if WORD_RE.match(board) else sid


def key_file(stem):
    return raw_file(disk(stem), "key")


def mcp_file(stem):
    return raw_file(disk(stem), "mcp.json")


def board_file(stem):
    return raw_file(disk(stem), "board")


def agent_file(stem):
    return raw_file(disk(stem), "agent")


def pending_file(stem):
    """The name an issue is under way for, from before the key file is put in place until `.agent` says so. An id's is looked for under
    every stem it has: a cut-off issue may have left it under the new one."""
    for v in variants(stem) if SESSION_ID_RE.fullmatch(stem) else []:
        if os.path.lexists(raw_file(v, "pending")):
            return raw_file(v, "pending")
    return raw_file(disk(stem), "pending")


def rollback_marker():
    return os.path.join(keys_dir(), ".unmigrated")


def enabled(s):
    """The feature is on for a session only when the address is set and the session matches the pane list (names, session ids or globs, `*` = every pane)."""
    if not env("MCP_URL").strip():
        return False
    panes = [p for p in re.split(r"[\s,]+", env("PANES").strip()) if p]
    return any(fnmatch.fnmatchcase(s, p) for p in panes) or named_by_id(s, panes)


def named_by_id(s, entries):
    """Whether one of `entries` is the registry id of session `s` (lib/sessions.py setting_row)."""
    import sessions
    try:
        with open(os.environ.get("SALA_SESSIONS_FILE") or os.path.join(state_dir(), "sessions.json"), encoding="utf-8") as f:
            rows = json.load(f)["sessions"]
        found = [sessions.setting_row(rows, e) for e in entries]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False
    return any(r is not None and s in (r.get("name"), r.get("pane")) for r in found)


def placed():
    """Keys are put in the key folder by someone else (a VM made for one person, contrib/member): nothing is issued, replaced or revoked from here."""
    return env("PLACED").strip().lower() in ("1", "on", "true", "yes")


def private_dir(path):
    os.makedirs(os.path.dirname(path), mode=0o755, exist_ok=True)
    try:
        os.mkdir(path, 0o700)
    except FileExistsError:
        pass
    st = os.lstat(path)
    import stat
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
        raise Refused("the key folder is not a private folder of this user")
    if st.st_mode & 0o077:
        os.chmod(path, 0o700)


def write_private(path, data):
    """A new 0600 file next to PATH, then moved over it (the final name is always complete)."""
    tmp = "%s.tmp%d" % (path, os.getpid())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def sala_bin():
    b = os.environ.get("SALA_BIN")
    return os.path.abspath(b) if b else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "salamander")


def mcp_config(s):
    return {"mcpServers": {"stackshot": {"type": "http", "url": env("MCP_URL").strip(),
                                         "headersHelper": "%s agent-key header %s" % (shlex.quote(sala_bin()), s)}}}


def board_configs():
    out = {}
    for pair in env("BOARD_CONFIGS").split():
        n, _, p = pair.partition("=")
        if WORD_RE.match(n) and PATH_RE.match(p):
            out[n] = p
    return out


def first_line(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.readline(160).strip()
    except OSError:
        return ""


def session_rows(off_ok=False):
    """The session registry's rows by id (lib/sessions.py), read only. Refused when it cannot be read: a key is a grant, and without the rows nothing
    says whose it is."""
    path = os.environ.get("SALA_SESSIONS_FILE") or os.path.join(state_dir(), "sessions.json")
    if os.environ.get("SALA_SESSIONS") == "off" and not off_ok:
        raise Refused("the session registry is off (SALA_SESSIONS=off), so no key can be told to be a session's")
    try:
        with open(path, encoding="utf-8") as f:
            rows = json.load(f)["sessions"]
        return {i: r for i, r in rows.items() if isinstance(r, dict)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise Refused("the session registry cannot be read, so no key can be told to be a session's") from e


def holder(rows, name):
    """The id of the live session called NAME now, as sessions.py picks it: by its name, else by its tmux session (an adopted one's differ), the
    newest of several; "" when there is none."""
    for key in ("name", "pane"):
        live = [(str(r.get("created") or ""), i) for i, r in rows.items() if r.get("state") == "live" and r.get(key) == name]
        if live:
            return max(live)[1]
    return ""


def goes_by(row, name):
    """NAME is the registry row's name or its tmux session now."""
    return name in (row.get("name"), row.get("pane"))


def live_session(rows, ref):
    """(id, name) of the live session REF addresses, by id or by name; the name is REF when that is its tmux session, which sala calls it by."""
    sid = ref if (rows.get(ref) or {}).get("state") == "live" else holder(rows, ref)
    if not sid or not rows[sid].get("name"):
        raise Refused("the session registry has no live session %s, so there is no key for it" % ref)
    return sid, check_name(ref if rows[sid].get("pane") == ref else rows[sid]["name"])


def had_name(rows, name):
    """The ids of the live sessions that were renamed away from NAME."""
    return [i for i, r in rows.items() if r.get("state") == "live" and not goes_by(r, name) and name in (r.get("aliases") or [])]


def is_id(stem, rows):
    return bool(SESSION_ID_RE.fullmatch(stem)) or stem in rows


def read_agent(stem):
    """[(name, board), …] the key of STEM was issued under: the current one first, then those still to be revoked."""
    try:
        with open(agent_file(stem), encoding="utf-8") as f:
            lines = [line.split() for line in f.read(4096).splitlines()]
    except OSError:
        return []
    return [(w[0], w[1] if len(w) > 1 else "") for w in lines if w and NAME_RE.match(w[0])]


def write_agent(stem, words, at=None):
    """AT keeps the time of the latest issue, which tells a claude started before it (lib/watch.sh) from one started after."""
    if at is None:
        try:
            at = os.path.getmtime(agent_file(stem))
        except OSError:
            pass
    write_private(agent_file(stem), "".join("%s %s\n" % w if w[1] else w[0] + "\n" for w in words).encode("utf-8"))
    if at is not None:
        os.utime(agent_file(stem), (at, at))


def stems():
    try:
        return sorted({logical(f[:-4]) for f in os.listdir(keys_dir()) if f.endswith(".key") and NAME_RE.match(f[:-4])})
    except OSError:
        return []


def records():
    """Every key file here: {stem: [(name, board), …]}. A file still named by a session name is under that name."""
    out = {}
    for stem in stems():
        words, issued = read_agent(stem), first_line(pending_file(stem))
        if NAME_RE.match(issued):   # an issue that was cut off before `.agent` was written: the key may be one under this name
            words = [(issued, first_line(board_file(stem)))] + [w for w in words if w[0] != issued]
        out[stem] = words or [(stem, first_line(board_file(stem)))]
    return out


def agent_board(s, noted=""):
    """The agent's board: the one noted when its key was made (revoke, after the roster has dropped a retired agent), else the roster's."""
    if WORD_RE.match(noted):
        return noted
    import roster
    board, why = roster.Seats("agent-key").agent_board(s)
    if not board:
        raise Refused("the roster does not place %s on a board (%s)" % (s, why))
    if not WORD_RE.match(board):
        raise Refused("the roster's board for %s is not a plain name" % s)
    return board


def remote_cmd(verb, s, noted=""):
    """The command the board host runs: the configured template with {agent}, {board} and {board_config} filled in with checked words."""
    tpl = env(verb.upper() + "_CMD").strip()
    host = env("BOARD_HOST").strip()
    if not tpl or not host:
        raise Refused("agent_key.board_host and agent_key.%s_cmd are not set" % verb)
    if not HOST_RE.match(host):
        raise Refused("agent_key.board_host is not a plain host name")
    board = agent_board(s, noted)
    cfg = board_configs().get(board, "")
    if "{board_config}" in tpl and not cfg:
        raise Refused("agent_key.board_configs has no entry for the board of %s" % s)
    return host, tpl.replace("{agent}", s).replace("{board}", board).replace("{board_config}", cfg), board


def ssh_argv(host, cmd):
    return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", host, cmd]


def timeout():
    try:
        return max(5.0, float(env("TIMEOUT", "90")))
    except ValueError:
        return 90.0


def note(proc_err, secret=b""):
    """The last line of a command's standard error for a failure text, dropped when it holds the secret."""
    line = (proc_err or b"").strip().splitlines()[-1:] or [b""]
    line = line[0][:160]
    if secret and secret in line:
        return ""
    return line.decode("utf-8", "replace").replace("\r", "")


def unlink(*files):
    for f in files:
        try:
            os.unlink(f)
        except OSError:
            pass


def drop_one(on_disk):
    """The files of one on-disk stem. A link's own helper file (unmigrate) goes with it."""
    files = [raw_file(on_disk, k) for k in KINDS]
    linked = [os.path.join(keys_dir(), os.readlink(f)) for f in files if os.path.islink(f)]
    helpers = [t for t in linked if not SESSION_ID_RE.fullmatch(logical(os.path.basename(t).split(".")[0]))]
    unlink(*files, *helpers)


def drop_files(stem):
    """Every file of STEM, under every stem an id has."""
    for v in (variants(stem) or [stem]) if SESSION_ID_RE.fullmatch(stem) else [stem]:
        drop_one(v)


def run_revoke(host, cmd):
    try:
        p = subprocess.run(ssh_argv(host, cmd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout())
        return p.returncode, p.stderr
    except (subprocess.TimeoutExpired, OSError) as e:
        return -1, type(e).__name__.encode()


def renamed_in_log(name, since):
    """This machine's rename log has a rename of NAME at or after SINCE."""
    log = os.path.join(os.environ.get("SALA_LOG_DIR") or state_dir(), "salamander-renames.jsonl")
    try:
        with open(log, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                    if r["from"] == name and r["to"] != name and calendar.timegm(time.strptime(r["at"], "%Y-%m-%dT%H:%M:%SZ")) >= since:
                        return True
                except (ValueError, KeyError, TypeError):
                    pass
    except OSError:
        pass
    return False


def renamed_away(rows, stem, name):
    """Positive evidence that the session holding the key STEM no longer goes by NAME: its registry row, or, for a file still named by the session name,
    a rename in this machine's rename log made after the key was issued. No evidence: False."""
    if is_id(stem, rows):
        row = rows.get(stem) or {}
        return bool(row.get("name")) and not goes_by(row, name)
    try:
        return renamed_in_log(name, int(os.path.getmtime(key_file(stem))))
    except OSError:
        return False


def in_use(stem, name, before=None):
    """A claude of this user runs with the config file of STEM, or of NAME (started when the files were named so); with BEFORE, one started before that
    time. An answer that cannot be had counts as in use."""
    try:
        p = subprocess.run(["ps", "-ww", "-u", str(os.getuid()), "-o", "etimes=,args="], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30)
    except (subprocess.TimeoutExpired, OSError):
        return True
    needles = [re.compile(" --mcp-config %s/%s%s\\.mcp\\.json " % (re.escape(keys_dir()), r"(?:[A-Za-z0-9._-]+-)?" if SESSION_ID_RE.fullmatch(x) else "", re.escape(x))) for x in (stem, name)]
    now = time.time()
    for line in p.stdout.decode("utf-8", "replace").splitlines():
        age, _, args = line.strip().partition(" ")
        if any(n.search(" " + args + " ") for n in needles) and (before is None or not age.isdigit() or int(now - int(age)) < int(before)):
            return True
    return p.returncode != 0


def issued_at(stem):
    try:
        return os.path.getmtime(agent_file(stem))
    except OSError:
        return None


def runs_on(stem, words, name):
    """A claude still runs on the key STEM has under NAME: any claude for its current one, one started before the latest issue for an earlier one."""
    return in_use(stem, name, None if words[0][0] == name else issued_at(stem))


def keep_renamed(rows, recs, name):
    """The name is free again but a session renamed away from it still runs on its key: the server replaces and revokes by name, so neither is asked."""
    for stem, words in recs.items():
        if any(w == name for w, _ in words) and renamed_away(rows, stem, name) and runs_on(stem, words, name):
            raise Held("a renamed session still runs on the key of %s, so it is left alone" % name)


def claim(rows, name, owner):
    """The id of the session the files named NAME belong to; "" when nothing says. The owner noted beside them decides; a key somebody placed here
    (agent_key.placed) has none and goes to the session that runs on it, else to the live session of the name."""
    if owner and is_id(owner, rows) and (not placed() or (rows.get(owner) or {}).get("state") == "live"):   # a placed key is never left with a gone session
        return owner
    if not placed():
        return ""
    renamed, live = had_name(rows, name), holder(rows, name)
    if renamed and (in_use(name, name) or (not live and renamed_in_log(name, 0))):
        return renamed[0] if len(renamed) == 1 else ""
    return live


def mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def migrate(rows):
    """Moves the files named by a session name to the session's id, under its prefix (tagged). The key file is renamed, never copied; its mode is
    made 0600. A newer key already under the id is never overwritten: the older name is only noted, to be revoked. A rerun finishes a move that was
    cut off. Nothing moves for placed keys (the tool that placed them expects the names) or while the files are unmigrated for a rollback."""
    old = [s for s in stems() if not is_id(s, rows)]
    if not old or placed() or os.path.lexists(rollback_marker()):
        return
    lock = os.open(os.path.join(keys_dir(), ".migrate.lock"), os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        dated = []
        for name in old:
            at = mtime(key_file(name))
            if at is not None:   # else: moved by the call that held the lock
                dated.append((at, name))
        for at, name in sorted(dated):
            if os.path.islink(key_file(name)):   # unmigrate's link to a key that never left its id
                drop_one(name)
                continue
            sid = claim(rows, name, first_line(raw_file(name, "owner")))
            if not sid:
                continue
            board = first_line(board_file(name))
            have = mtime(key_file(sid))
            if have is not None and have >= at:
                words = read_agent(sid)
                if words and all(w != name for w, _ in words):
                    write_agent(sid, words + [(name, board)])
                drop_one(name)
                continue
            new = tagged(sid, name, board)
            earlier = [w for w in read_agent(sid) if w[0] != name] if have is not None else []
            os.chmod(key_file(name), 0o600)
            write_agent(new, [(name, board)] + earlier, at)
            if board:
                write_private(board_file(new), (board + "\n").encode("utf-8"))
            write_private(mcp_file(new), (json.dumps(mcp_config(sid), indent=2) + "\n").encode("utf-8"))
            os.rename(key_file(name), raw_file(new, "key"))
            for v in variants(sid):
                if v != new:
                    drop_one(v)
            drop_one(name)
    finally:
        os.close(lock)


def placed_stem(rows, sid):
    """A placed key keeps the name it was put under: the id's own file, else the newest name file that is this session's (claim)."""
    if not placed() or os.path.lexists(key_file(sid)):
        return sid
    mine = [n for n in stems() if not is_id(n, rows) and claim(rows, n, first_line(raw_file(n, "owner"))) == sid]
    return max(mine, key=lambda n: mtime(key_file(n)) or 0) if mine else sid


def cmd_unmigrate(dry):
    """Puts the files back under session names, for a rollback to a release that reads only those, and stops the move to ids until `migrate`.
    A key whose prefix its name does not begin with never gets a file of its own under the name: the name's files are links to prefixed ones."""
    rows = session_rows()
    if placed():
        print("placed keys already go by name")
        return
    if not os.path.isdir(keys_dir()):
        print("no key")
        return
    moves = {}
    for sid in stems():
        if not SESSION_ID_RE.fullmatch(sid):
            continue
        words = records()[sid]
        name = words[0][0] if words and words[0][0] != sid else str((rows.get(sid) or {}).get("name") or "")
        if not NAME_RE.match(name) or SESSION_ID_RE.fullmatch(name):
            print("left as it is, no name for it: %s" % disk(sid))
            continue
        at = mtime(key_file(sid)) or 0
        if name not in moves or at > moves[name][0]:
            moves[name] = (at, sid)
    if not dry:
        write_private(rollback_marker(), b"sala agent-key migrate moves the files to ids again\n")
    for name, (at, sid) in sorted(moves.items()):
        src = disk(sid)
        there = mtime(raw_file(name, "key"))
        if there is not None and there >= at:
            print("kept, the key under the name is as new: %s" % name)
            continue
        tag = src[:-len(sid)]   # `<prefix>-`, or empty
        link = not name.startswith(tag)
        print("%s%s -> %s%s" % ("would move " if dry else "", src, name, " (linked)" if link else ""))
        if dry:
            continue
        board = first_line(board_file(src))
        stem = tag + name if link else name
        write_private(raw_file(stem, "owner"), (sid + "\n").encode("utf-8"))
        write_private(raw_file(stem, "mcp.json"), (json.dumps(mcp_config(name), indent=2) + "\n").encode("utf-8"))
        if link:
            for kind, target in (("owner", stem), ("mcp.json", stem), ("board", src), ("key", src)):
                if kind != "board" or board:
                    unlink(raw_file(name, kind))
                    os.symlink("%s.%s" % (target, kind), raw_file(name, kind))
            continue
        if board:
            os.rename(raw_file(src, "board"), raw_file(name, "board"))
        os.rename(raw_file(src, "key"), raw_file(name, "key"))
        drop_files(sid)


def cmd_migrate():
    unlink(rollback_marker())
    migrate(session_rows())


def ready():
    """The registry rows, the files moved to their ids."""
    rows = session_rows()
    migrate(rows)
    return rows


def cmd_ensure(ref):
    check_name(ref)
    off = "agent keys are off for %s (agent_key.mcp_url, agent_key.panes)"
    if not env("MCP_URL").strip():
        raise Refused(off % ref)
    rows = ready()
    sid, name = live_session(rows, ref)
    if not enabled(name):
        raise Refused(off % name)
    kd = keys_dir()
    private_dir(kd)
    if os.path.lexists(rollback_marker()):
        raise Refused("the key files are back under names for a rollback; `sala agent-key migrate` moves them to ids again")
    lock = os.open(os.path.join(kd, sid + ".lock"), os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)   # one issue at a time: issue replaces an earlier key, so a second one would break the first
        at_id = placed_stem(rows, sid)
        kf = key_file(at_id)
        words = records().get(sid, []) if os.path.lexists(kf) else []
        cut = os.path.lexists(pending_file(sid))   # the last issue was cut off: which name the key is under is not known
        have = not cut and bool(words) and words[0][0] in (name, rows[sid].get("pane"))
        if placed():   # nothing is issued here, so the key at the id's file is this session's, whatever name it was issued under
            have = os.path.isfile(kf) and os.path.getsize(kf) > 0
        if placed() and not have:
            raise Refused("no key is placed for %s (place it at %s)" % (name, raw_file(name, "key")))
        if placed() and at_id != sid:   # remembered, so a rename keeps it and a later session of the name does not get it
            write_private(raw_file(at_id, "owner"), (sid + "\n").encode("utf-8"))
        if not have:
            host, cmd, board = remote_cmd("issue", name)
            recs = {s: w for s, w in records().items() if s != sid}
            keep_renamed(rows, recs, name)
            cmd = "export STACKSHOT_KEY_SESSION=%s; %s" % (sid, cmd) if SESSION_ID_RE.fullmatch(sid) else cmd   # the published registry the board host reads can trail this one; an older stackshot ignores the variable
            cmd = "export STACKSHOT_KEY_MARK=ordinary; %s" % cmd   # the kind of key asked for; set in the remote command: ssh forwards no local variable
            old, new = disk(sid), tagged(sid, name, board)
            kf = raw_file(new, "key")
            tmp = "%s.tmp%d" % (kf, os.getpid())
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
            try:
                try:
                    p = subprocess.run(ssh_argv(host, cmd), stdin=subprocess.DEVNULL, stdout=fd, stderr=subprocess.PIPE, timeout=timeout())
                    rc, err = p.returncode, p.stderr
                except (subprocess.TimeoutExpired, OSError) as e:
                    rc, err = -1, type(e).__name__.encode()
                finally:
                    os.close(fd)
                with open(tmp, "rb") as f:
                    got = f.read(KEY_MAX + 1)
                text = got.strip()
                if rc != 0 or not text or len(got) > KEY_MAX or b"\n" in text or any(c <= 32 for c in text):
                    why = note(err, text) if rc != 0 else "the answer is not a single key"
                    raise Refused("issue failed (exit %s)%s" % (rc, ": " + why if why else ""))
                os.chmod(tmp, 0o600)
                write_private(raw_file(new, "board"), (board + "\n").encode("utf-8"))
                write_private(raw_file(new, "pending"), (name + "\n").encode("utf-8"))
                os.rename(tmp, kf)
                write_agent(new, [(name, board)] + [w for w in words if w[0] not in (name, sid)], time.time())
                unlink(raw_file(new, "pending"))
                if old != new:   # the key this one replaced, under its own prefix
                    drop_one(old)
                # keys of earlier sessions of the name go only now: the issue replaced theirs, and a failed one leaves them as they were
                stale = [(s, w) for s, w in recs.items() if w[0][0] == name]
                for other, w in stale:
                    drop_files(other)
                    if w[0][1] and w[0][1] != board:   # on another board the issue replaced nothing
                        try:
                            run_revoke(*remote_cmd("revoke", name, w[0][1])[:2])
                        except Refused:
                            pass
                for other, w in recs.items():
                    if w[0][0] != name and any(x == name for x, _ in w):
                        write_agent(other, [x for x in w if x[0] != name])
            finally:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        stem = disk(sid)
        if stem == sid and not os.path.lexists(raw_file(sid, "key")):   # a placed key: only the config file is the id's
            stem = tagged(sid, name, "")
        write_private(raw_file(stem, "mcp.json"), (json.dumps(mcp_config(sid), indent=2) + "\n").encode("utf-8"))
    finally:
        os.close(lock)
    print("already there" if have else "ok")


def read_key(stem, ref):
    try:
        with open(key_file(stem), "rb") as f:
            k = f.read(KEY_MAX + 1).strip()
    except OSError:
        k = b""
    if not k or len(k) > KEY_MAX:
        raise Refused("no agent key for %s (sala agent-key ensure %s)" % (ref, ref))
    return k.decode("utf-8", "replace")


def own_tmux_session():
    """The name of the tmux session the caller runs in; "" outside tmux or when tmux cannot say."""
    pane = os.environ.get("TMUX_PANE", "")
    if not os.environ.get("TMUX") or not pane:
        return ""
    try:
        p = subprocess.run(["tmux", "display-message", "-p", "-t", pane, "#{session_name}"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10)
    except (subprocess.TimeoutExpired, OSError):
        return ""
    return p.stdout.decode("utf-8", "replace").strip() if p.returncode == 0 else ""


def header_stem(rows, ref):
    """Whose key `header <ref>` gives. A config file written now names the id. One read by a claude from before names the session, so the caller's own
    row (SALA_SESSION_ID, set by spawn) decides when it had that name, and a name two sessions can claim gets nothing."""
    if ref in rows:
        return ref
    mine = os.environ.get("SALA_SESSION_ID", "")
    if mine not in rows:   # a pane revived or moved without the variable: the tmux session it sits in says which row it is
        mine = holder(rows, own_tmux_session())
    row = rows.get(mine) or {}
    own = bool(row) and (goes_by(row, ref) or ref in (row.get("aliases") or []))
    # a file nothing says the owner of is still under the name; never for a session other than the one that had the name before
    if os.path.lexists(key_file(ref)) and not (own and os.path.lexists(key_file(mine))) and not (own and had_name(rows, ref) not in ([], [mine])):
        return ref
    if own:
        return mine
    live, renamed = holder(rows, ref), had_name(rows, ref)
    if live and not renamed:
        return live
    if not live and len(renamed) <= 1:
        return renamed[0] if renamed else ref
    raise Refused("no one session is meant by %s, so no key is given" % ref)


def cmd_header(ref):
    check_name(ref)
    rows = ready()
    stem = header_stem(rows, ref)
    k = read_key(placed_stem(rows, stem) if stem in rows else stem, ref)
    name = env("HEADER_NAME", "Authorization").strip() or "Authorization"
    fmt = env("HEADER_FORMAT", "Bearer {key}") or "Bearer {key}"
    if not HEADER_NAME_RE.match(name):
        raise Refused("agent_key.header_name is not a header name")
    out = {}
    for line in env("EXTRA_HEADERS").splitlines():   # literal `Name: value` lines; an Authorization credential can be added here later
        n, sep, v = line.partition(":")
        if sep and HEADER_NAME_RE.match(n.strip()):
            out[n.strip()] = v.strip()
    out[name] = fmt.replace("{key}", k)
    sys.stdout.write(json.dumps(out) + "\n")


def own_loose(rows, sid, name):
    """The key still filed under NAME (nothing moved it to an id) is the session SID's to revoke. A revoke goes by name and board, so any sign that
    it is another session's leaves it: another owner noted, another session that goes or went by the name and may run on it (here or published by
    another machine), another board, or, for a key with no owner noted, one older than SID where the name was once another's."""
    row = rows[sid]
    owner = first_line(raw_file(name, "owner"))
    if not goes_by(row, name) or owner not in ("", sid):
        return False
    others = [r for i, r in rows.items() if i != sid and (goes_by(r, name) or name in (r.get("aliases") or []))]
    if any(r.get("state") != "retired" for r in others) or name in carried_names(but=sid):
        return False
    noted = first_line(board_file(name))
    if noted:
        import roster
        board = roster.Seats("agent-key").agent_board(name)[0]
        if board and board != noted:
            return False
    if owner or not others:
        return True
    try:
        return os.path.getmtime(key_file(name)) >= calendar.timegm(time.strptime(str(row.get("created")), "%Y-%m-%dT%H:%M:%SZ"))
    except (OSError, ValueError):
        return False


def revoke_target(rows, recs, ref):
    """(stem, the one earlier name to revoke or None for the whole key) for `revoke <ref>`: an id's key (or, with none, the one still under its
    session's name), the live holder's of a name, else the key issued under the name. (None, None) when there is none."""
    if ref in recs and is_id(ref, rows):
        return ref, None
    if ref in rows:
        for name in (rows[ref].get("name"), rows[ref].get("pane")):
            if name in recs and not is_id(name, rows) and own_loose(rows, ref, name):
                return name, None
    live = holder(rows, ref)
    if live in recs:
        return live, None
    for stem, words in sorted(recs.items(), key=lambda kv: -(issued_at(kv[0]) or 0)):
        if words[0][0] == ref:
            return stem, None
    for stem, words in recs.items():
        if any(w == ref for w, _ in words):
            return stem, ref
    return None, None


def cmd_revoke(ref):
    check_name(ref)
    if placed():   # the key is its issuer's to revoke
        print("placed key, kept")
        return
    if not os.path.isdir(keys_dir()):
        print("no key")
        return
    if os.environ.get("SALA_SESSIONS") == "off":   # a revoke only takes away, so it goes on: the rows are read, when they can be, to find the key
        try:
            rows = session_rows(off_ok=True)
        except Refused:
            rows = {}
    else:
        rows = ready()
    recs = records()
    stem, only = revoke_target(rows, recs, ref)
    if stem is None:
        for gone in {ref, holder(rows, ref) or ref}:
            drop_files(gone)
        print("no key")
        return
    words = recs[stem]
    for name, board in [w for w in words if only in (None, w[0])]:
        if any(s != stem and w[0][0] == name for s, w in recs.items()):
            continue   # a later issue under the name replaced this one on the server: asking would revoke theirs
        keep_renamed(rows, recs, name)
        if rows.get(stem, {}).get("name") and not goes_by(rows[stem], name) and name in carried_names():
            continue   # an earlier name of this session that another session goes by now: the server's key under it is theirs
        host, cmd, _board = remote_cmd("revoke", name, board)
        rc, err = run_revoke(host, cmd)
        if rc != 0:
            why = note(err)
            raise Refused("revoke failed (exit %s), the key file stays%s" % (rc, ": " + why if why else ""))
    if only:
        write_agent(stem, [w for w in words if w[0] != only])
    else:
        drop_files(stem)
    print("revoked")


def cmd_list():
    if not stems():
        return
    rows = ready()
    for n in sorted((rows.get(s) or {}).get("name") or s for s in stems()):
        print(n)


def carried_names(but=""):
    """Every name a session goes by now: this machine's registry rows that are not retired, and each machine's published rows. The board host
    revokes by name, so a name another machine runs is carried too. A file that is there and cannot be read carries unknown names: refused.
    The rows of the id BUT are not counted."""
    path = os.environ.get("SALA_SESSIONS_FILE") or os.path.join(state_dir(), "sessions.json")
    files = [path]
    fleet = os.path.expanduser(os.environ.get("SALA_HEARTBEAT_STATE_DIR", ""))
    if fleet:
        for name in ("sessions.json", "session-registry.json"):
            files += glob.glob(os.path.join(glob.escape(fleet), "*", name))
    names = set()
    for f in files:
        try:
            with open(f, encoding="utf-8") as fh:
                d = json.load(fh)
            rows = d.get("sessions", d)
            names |= {r.get(k) for i, r in rows.items() if i != but and isinstance(r, dict) and r.get("state") != "retired" for k in ("name", "pane")}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError, TypeError) as e:
            raise Refused("cannot read %s, so whose names are in use is not known" % f) from e
    return names


def cmd_orphans():
    if placed() or not stems():   # nothing placed is ever revoked
        return
    held = carried_names()
    rows = ready()
    out = set()
    for stem, words in records().items():
        out |= {w for w, _ in words if w not in held and renamed_away(rows, stem, w) and not runs_on(stem, words, w)}
    for n in sorted(out):
        print(n)


def usage():
    return ("usage: sala agent-key ensure <session> | header <session> | revoke <session> | list | orphans | path <session> | migrate | unmigrate [--dry-run]\n"
            "see sala agent-key --help")


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        sys.stdout.write(__doc__.split("\n\n")[0] + "\n")
        return 0 if argv else 2
    verb, rest = argv[0], argv[1:]
    try:
        if verb in ("list", "orphans") and not rest:
            cmd_list() if verb == "list" else cmd_orphans()
        elif verb == "migrate" and not rest:
            cmd_migrate()
        elif verb == "unmigrate" and rest in ([], ["--dry-run"]):
            cmd_unmigrate(bool(rest))
        elif verb in ("ensure", "header", "revoke", "path", "enabled") and len(rest) == 1:
            if verb == "path":
                print(mcp_file(live_session(ready(), check_name(rest[0]))[0]))
            elif verb == "enabled":   # exit 0 when the feature is on for the session (used by the launch lines' tests)
                return 0 if enabled(check_name(rest[0])) else 1
            else:
                {"ensure": cmd_ensure, "header": cmd_header, "revoke": cmd_revoke}[verb](rest[0])
        else:
            sys.stderr.write("salamander agent-key: " + ("unknown verb '%s'" % verb if verb not in ("ensure", "header", "revoke", "path", "list", "orphans", "migrate", "unmigrate") else "wrong arguments") + "\n" + usage() + "\n")
            return 2
    except Refused as e:
        sys.stderr.write("salamander agent-key: %s\n" % e)
        return 3 if isinstance(e, Held) else 1
    except OSError as e:
        sys.stderr.write("salamander agent-key: %s\n" % type(e).__name__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
