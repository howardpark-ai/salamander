#!/usr/bin/env python3
"""`sala agent-key`: a pane's own stackshot agent key, for a direct MCP connection (docs/agent-keys.md). Standard library only.

  ensure <session>   make the pane's key when there is none, or the one there was issued to an earlier session of the name (asks the board host over ssh, the
                     answer goes straight into a 0600 file) and write the pane's MCP config file; prints `ok` or `already there`, never the key
  header <session>   one JSON object of request headers for Claude Code's `headersHelper`; non-zero and a short text when there is no key
  revoke <session>   revoke the key on the board host, then delete the key file and the config file; a missing key is fine
  list               the sessions that have a key file (names only)
  orphans            of those, the names a session of this machine was renamed away from and no session row or published fleet row carries
  path <session>     the pane's MCP config file

The key is never printed, logged, put in an environment variable, a command line or a settings file: it lives in the key file, and `header` hands it to
Claude Code on standard output. Configuration is read by the caller (bin/salamander sources the config file) from SALA_AGENT_KEY_* variables."""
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


def key_file(s):
    return os.path.join(keys_dir(), check_name(s) + ".key")


def mcp_file(s):
    return os.path.join(keys_dir(), check_name(s) + ".mcp.json")


def enabled(s):
    """The feature is on for a session only when the address is set and the session matches the pane list (names or globs, `*` = every pane)."""
    if not env("MCP_URL").strip():
        return False
    return any(fnmatch.fnmatchcase(s, p) for p in re.split(r"[\s,]+", env("PANES").strip()) if p)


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


def board_file(s):
    return os.path.join(keys_dir(), check_name(s) + ".board")


def owner_file(s):
    return os.path.join(keys_dir(), check_name(s) + ".owner")


def read_owner(s):
    """The registry id of the session the key was issued to; "" when none was noted."""
    try:
        with open(owner_file(s), encoding="utf-8") as f:
            return f.read(80).strip()
    except OSError:
        return ""


def session_rows():
    """The session registry's rows by id (lib/sessions.py), read only; {} when it cannot be read."""
    path = os.environ.get("SALA_SESSIONS_FILE") or os.path.join(state_dir(), "sessions.json")
    try:
        with open(path, encoding="utf-8") as f:
            rows = json.load(f)["sessions"]
        return {i: r for i, r in rows.items() if isinstance(r, dict)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def holder(s):
    """The registry id of the live session called S now (the newest, as sessions.py picks it); "" when the registry tells none."""
    live = [(str(r.get("created") or ""), i) for i, r in session_rows().items() if r.get("state") == "live" and r.get("name") == s]
    return max(live)[1] if live else ""


def agent_board(s, remembered=False):
    """The agent's board: the one noted when its key was made (revoke, after the roster has dropped a retired agent), else the roster's."""
    if remembered:
        try:
            with open(board_file(s), encoding="utf-8") as f:
                b = f.read(80).strip()
            if WORD_RE.match(b):
                return b
        except OSError:
            pass
    import roster
    board, why = roster.Seats("agent-key").agent_board(s)
    if not board:
        raise Refused("the roster does not place %s on a board (%s)" % (s, why))
    if not WORD_RE.match(board):
        raise Refused("the roster's board for %s is not a plain name" % s)
    return board


def remote_cmd(verb, s):
    """The command the board host runs: the configured template with {agent}, {board} and {board_config} filled in with checked words."""
    tpl = env(verb.upper() + "_CMD").strip()
    host = env("BOARD_HOST").strip()
    if not tpl or not host:
        raise Refused("agent_key.board_host and agent_key.%s_cmd are not set" % verb)
    if not HOST_RE.match(host):
        raise Refused("agent_key.board_host is not a plain host name")
    board = agent_board(s, remembered=(verb == "revoke"))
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


def drop_files(s):
    """The key first: with it gone no launch line carries the config file."""
    for f in (key_file(s), mcp_file(s), board_file(s), owner_file(s)):
        try:
            os.unlink(f)
        except OSError:
            pass


def run_revoke(host, cmd):
    try:
        p = subprocess.run(ssh_argv(host, cmd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout())
        return p.returncode, p.stderr
    except (subprocess.TimeoutExpired, OSError) as e:
        return -1, type(e).__name__.encode()


def renamed_away(s):
    """Positive evidence that the key held here for S belongs to a session of this machine that goes by another name now: the registry row of the key's
    owner, or, for a key with no owner noted, a rename of S in this machine's rename log made after the key was issued. No evidence: False."""
    owner = read_owner(s)
    if owner:
        name = (session_rows().get(owner) or {}).get("name")
        return bool(name) and name != s
    log = os.path.join(os.environ.get("SALA_LOG_DIR") or state_dir(), "salamander-renames.jsonl")
    try:
        issued = int(os.path.getmtime(key_file(s)))
        with open(log, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                    if r["from"] == s and r["to"] != s and calendar.timegm(time.strptime(r["at"], "%Y-%m-%dT%H:%M:%SZ")) >= issued:
                        return True
                except (ValueError, KeyError, TypeError):
                    pass
    except OSError:
        pass
    return False


def in_use(s):
    """A claude of this user runs with S's config file. An answer that cannot be had counts as in use."""
    try:
        p = subprocess.run(["ps", "-ww", "-u", str(os.getuid()), "-o", "args="], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30)
    except (subprocess.TimeoutExpired, OSError):
        return True
    needle = " --mcp-config %s " % mcp_file(s)
    return p.returncode != 0 or any(needle in line + " " for line in p.stdout.decode("utf-8", "replace").splitlines())


def keep_renamed(s):
    """The name is free again but the session renamed away from it still runs on this key: the server replaces and revokes by name, so neither is asked."""
    if renamed_away(s) and in_use(s):
        raise Held("a renamed session still runs on the key of %s, so it is left alone" % s)


def drop_stale(s):
    """A key of an earlier session of the name. The files go before the board host is asked, so a slow or unreachable one never leaves the key in use; a
    revoke that fails is left to the issue that follows, which replaces the earlier key."""
    try:
        revoke = remote_cmd("revoke", s)[:2]
    except Refused:
        revoke = None
    drop_files(s)
    if revoke:
        run_revoke(*revoke)


def cmd_ensure(s):
    check_name(s)
    if not enabled(s):
        raise Refused("agent keys are off for %s (agent_key.mcp_url, agent_key.panes)" % s)
    kd = keys_dir()
    private_dir(kd)
    kf = key_file(s)
    lock = os.open(os.path.join(kd, s + ".lock"), os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)   # one issue at a time: issue replaces an earlier key, so a second one would break the first
        have = os.path.lexists(kf)
        now = holder(s)
        if placed() and not have:
            raise Refused("no key is placed for %s" % s)
        if placed():   # never issued anew, so the holder is noted: a renamed session still running on the key is not joined, and later gets none
            keep_renamed(s)
            if now:
                write_private(owner_file(s), (now + "\n").encode("utf-8"))
        if have and now and read_owner(s) != now and not placed():
            keep_renamed(s)
            drop_stale(s)
            have = False
        if not have:
            host, cmd, board = remote_cmd("issue", s)
            if SESSION_ID_RE.fullmatch(now):   # the published registry the board host reads can trail this one; an older stackshot ignores the variable
                cmd = "export STACKSHOT_KEY_SESSION=%s; %s" % (now, cmd)
            cmd = "export STACKSHOT_KEY_MARK=ordinary; %s" % cmd   # the kind of key asked for; set in the remote command: ssh forwards no local variable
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
                write_private(board_file(s), (board + "\n").encode("utf-8"))
                write_private(owner_file(s), (now + "\n").encode("utf-8"))
                os.rename(tmp, kf)
            finally:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        write_private(mcp_file(s), (json.dumps(mcp_config(s), indent=2) + "\n").encode("utf-8"))
    finally:
        os.close(lock)
    print("already there" if have else "ok")


def read_key(s):
    try:
        with open(key_file(s), "rb") as f:
            k = f.read(KEY_MAX + 1).strip()
    except OSError:
        k = b""
    if not k or len(k) > KEY_MAX:
        raise Refused("no agent key for %s (sala agent-key ensure %s)" % (s, s))
    return k.decode("utf-8", "replace")


def cmd_header(s):
    k = read_key(s)
    # a session renamed away from S keeps asking for S: once another session's key is there, it gets none. SALA_SESSION_ID is the pane's row (spawn); an id
    # that never had the name proves nothing (a tmux server can hand its own to a pane), so only a row that did is refused.
    mine, owner = os.environ.get("SALA_SESSION_ID", ""), read_owner(s)
    if owner and mine != owner:
        row = session_rows().get(mine) or {}
        if s == row.get("name") or s in (row.get("aliases") or []):
            raise Refused("the key for %s belongs to a later session of the name" % s)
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


def cmd_revoke(s):
    check_name(s)
    if placed():   # the name's next session needs the same key, and only its issuer can revoke it
        print("placed key, kept")
        return
    kf = key_file(s)
    if not os.path.lexists(kf):
        drop_files(s)
        print("no key")
        return
    keep_renamed(s)
    host, cmd, _board = remote_cmd("revoke", s)
    rc, err = run_revoke(host, cmd)
    if rc != 0:
        why = note(err)
        raise Refused("revoke failed (exit %s), the key file stays%s" % (rc, ": " + why if why else ""))
    drop_files(s)
    print("revoked")


def key_names():
    try:
        return sorted(f[:-4] for f in os.listdir(keys_dir()) if f.endswith(".key") and NAME_RE.match(f[:-4]))
    except OSError:
        return []


def cmd_list():
    for n in key_names():
        print(n)


def carried_names():
    """Every name a session goes by now: this machine's registry rows that are not retired, and each machine's published rows. The board host
    revokes by name, so a name another machine runs is carried too. A file that is there and cannot be read carries unknown names: refused."""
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
            names |= {r.get("name") for r in rows.values() if isinstance(r, dict) and r.get("state") != "retired"}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError, TypeError) as e:
            raise Refused("cannot read %s, so no key is called an orphan" % f) from e
    return names


def cmd_orphans():
    if placed():   # nothing here is ever revoked
        return
    held = carried_names()
    for n in key_names():
        if n not in held and renamed_away(n):
            print(n)


def usage():
    return ("usage: sala agent-key ensure <session> | header <session> | revoke <session> | list | orphans | path <session>\n"
            "see sala agent-key --help")


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        sys.stdout.write(__doc__.split("\n\n")[0] + "\n")
        return 0 if argv else 2
    verb, rest = argv[0], argv[1:]
    try:
        if verb in ("list", "orphans") and not rest:
            cmd_list() if verb == "list" else cmd_orphans()
        elif verb in ("ensure", "header", "revoke", "path", "enabled") and len(rest) == 1:
            if verb == "path":
                print(mcp_file(rest[0]))
            elif verb == "enabled":   # exit 0 when the feature is on for the session (used by the launch lines' tests)
                return 0 if enabled(check_name(rest[0])) else 1
            else:
                {"ensure": cmd_ensure, "header": cmd_header, "revoke": cmd_revoke}[verb](rest[0])
        else:
            sys.stderr.write("salamander agent-key: " + ("unknown verb '%s'" % verb if verb not in ("ensure", "header", "revoke", "path", "list", "orphans") else "wrong arguments") + "\n" + usage() + "\n")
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
