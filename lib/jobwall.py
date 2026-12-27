#!/usr/bin/env python3
"""lib/jobwall.py — job walls: the root applier that makes this machine match the job records inside an approved list (docs/units.md, "Walled jobs").

Standard library only, no model call. It runs as root from a ROOT-OWNED COPY of this one file (it imports nothing else of this checkout). Root
trusts nothing another account can write: the approved list and the code are read, by root, from root-owned clones, and what needs the sign-in of the
account that runs sala ("the owner": the job records and the run reports) runs as that account, from root-owned programs only.

  apply [--dry-run]   one pass, what the applier's timer runs: read the approved list and the job records, then make accounts, code, the firewall
                      rule, units and switches match. A list or a record read that fails changes nothing and exits 1; a list's repo that
                      is not fetched has the last fetched list applied, and the pass exits 1. A rejected entry or record raises one alert.
  guard JOB           a walled unit's ExecStartPre=+: load the firewall rule, and fail (so the job does not start) when it cannot
  after JOB           a walled unit's ExecStopPost=+: the run record, one retry, the failed-job item and a one-off's archive (`sala job alert walled`)
  remove              undo: the units, the accounts, the code and state folders, the firewall rule. The sign-in store is kept.
                      It leaves /etc/sala-jobs/removed, and apply builds nothing while that file is there
  account --board B [--member M]    the account name of a wall
  signin set WALL NAME (the value on stdin) | list [WALL] | rm WALL NAME    the sign-in store; no command prints a value
  seed NAME...        a walled unit's ExecStartPre=, as the wall: copy a token file the job rewrites into its state folder, once for each stored value
  claude ...          what `claude` is inside a wall: run it only while the wall's model spend today is known and under its daily cap

The approved list is JSON, {"jobs": [{name, machine, class, board, member, trigger, schedule, repo, script, args, sign_ins, code, allow, description,
lane, project}]}: `repo` is the checkout as the record holds it, `code` the paths of it that are copied, `script` one file among them, `allow` the
{"address", "port"} pairs the wall may reach besides DNS, `sign_ins` the names it is handed from the store (and `seed` those among them that are token files
the job rewrites). A record only switches a listed job on or off. A record that differs from the list in what
runs (class, board, member, repo, script, args, sign_ins, account) leaves the job off; a difference in schedule or wording is reported, not applied.
Every value is held to one allow rule (RULES). The job of an entry that breaks one is left as it was built: its record can switch it off, nothing else moves.

The settings are /etc/sala-jobs/config.json, written by whoever installs the applier: owner, salamander (a root-owned copy of this repo), list_repo (a
root-owned clone of the list's repo), list_ref, list_path, client (a root-owned copy of stackshot's client.py), clones ({a `repo` of the list: the
root-owned clone its code is read from}), and optionally records (the argv that prints the records as JSON, `{machine}` replaced; else the client's),
machine, env, refuse_ports, refuse_nets, and for jobs that call a model model: {region, daily_usd (the soft cap of each wall, in US dollars a day),
and optionally sign_in (the name of the model's key in the store, `bedrock`), prefix, opus, sonnet, haiku}. The settings, each path they name and
everything under it must be root's and writable by no one else, as must the tools the walled jobs run (TOOLS). The settings, the list's clone, the code's
clones and a folder here that one of those fetches from give other accounts no permission at all. SALA_WALL_ROOT and SALA_WALL_{SYSTEMCTL,NFT,SYSUSERS,SYSTEMD_RUN,JOURNALCTL,IP,USERDEL,PASSWD,CONFIG} are for the
tests and are ignored when this runs as root.
"""
import ctypes, datetime, fcntl, hashlib, io, ipaddress, json, os, pwd, re, shlex, shutil, signal, socket, stat, subprocess, sys, tarfile, tempfile, time

MARK = "# written by sala jobwall: edits here are overwritten"
TABLE = "sala_jobs"
ACCOUNT_MAX = 31                 # systemd-sysusers refuses a longer user name
CLASSES = ("user", "operations")     # server jobs stay on the admin account
TRIGGERS = ("repeating", "on-demand", "one-off")
APPLIER_TIMER = "sala-job-walls.timer"
# refused whatever the approved list says
PRIVATE_DIRS = ("context", "projects", "project", "handoffs", "handoff", ".git")
REFUSED_PORTS = (5037, 8443, 8444, 8445, 8446)      # adb, and what the web UI and its proxy are served on in front of its sockets
# refused to every wall: this machine's own addresses are refused by their type, these are the private, shared (tailnet) and link ranges
NETS4 = ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16", "224.0.0.0/4")
NETS6 = ("::1/128", "fc00::/7", "fe80::/10", "ff00::/8")
RETRY_DELAY = "5min"
# guard and after inherit the walled unit's PATH, which holds no /usr/sbin, where nft and runuser are
ROOT_PATH = "/usr/sbin:/usr/bin:/sbin:/bin"
TOOLS = "/usr/local/lib/sala-jobs/tools"      # the installer's root-owned uv, claude and the like
# what systemd hands a unit's hooks: as root, nothing else of the environment it was started with is kept
UNIT_ENV = ("INVOCATION_ID", "SERVICE_RESULT", "EXIT_CODE", "EXIT_STATUS")
OUTPUT_LINES = 200
LINK_HOPS = 40                   # as many as the kernel follows
SIGN_IN_MAX = 64 * 1024          # a stored value's size
CAP_WAIT = 600                   # seconds a `claude` waits for the wall's run before it
# a wall's spend record before its first run: the applier makes it, `claude` never does, so a record that is not there is no first run
NO_SPEND = '{"day": "", "replies": {}, "open": null}\n'
CLAUDE_NO_MODEL = ("--version", "-v", "--help", "-h", "mcp", "plugin", "config", "doctor", "update", "install")   # a first word that calls no model
# the model's key in the store and the Bedrock models a wall starts with (lib/common.sh's lane holds the same ids)
MODEL_DEFAULTS = {"sign_in": "bedrock", "prefix": "global", "opus": "global.anthropic.claude-opus-5-5", "sonnet": "global.anthropic.claude-sonnet-5-5",
                  "haiku": "global.anthropic.claude-haiku-5-5"}
# $ per MTok: input, cache write 5m, cache write 1h, cache read, output. The rows of web/src/sala_web/spend.py PRICES, which this file cannot import
# (root runs it alone); tests/jobwall.sh holds the two in step.
PRICES = {
    "claude-opus-5-6": (4, 5, 8, 0.20, 20),
    "claude-opus-5-5": (4, 5, 8, 0.20, 20),
    "claude-fable-5-2": (8, 10, 16, 0.20, 40),
    "claude-fable-5-1": (10, 12.5, 20, 0.25, 50),
    "claude-sonnet-5-6": (2, 2.5, 4, 0.10, 10),
    "claude-sonnet-5-5": (2, 2.5, 4, 0.10, 10),
    "claude-opus-5": (5, 6.25, 10, 0.50, 25),
    "claude-opus-4-8": (5, 6.25, 10, 0.50, 25),
    "claude-sonnet-5": (2, 2.5, 4, 0.20, 10),
    "claude-haiku-5-5": (0.1, 0.125, 0.2, 0.01, 0.5),
    "claude-haiku-4-5": (1, 1.25, 2, 0.10, 5),
}
# a clone's remote served over the network: a scheme git speaks itself, or [user@]host:path. Not `file:`, another scheme or `helper::address`.
NETWORK_URL = r"(https?|ssh|git)://[^/]+(/.*)?|(?![A-Za-z0-9+.-]+://)([^/:\[]*@)?(\[[^/\]]*\]|[^/:]+):(?!:).*"
# The one rule for every value of the list or a record that reaches a unit file, a path, a unit or user name, a command line or the firewall rule. It says
# what is allowed and is matched whole (`$` would let a last newline through), so no control character, NUL, %, $, quote, backslash or `../` gets in.
_SLUG = r"[a-z0-9][a-z0-9_.-]{0,60}"
_WORD = r"[A-Za-z0-9_.,:=@+/-]+"
_PART = r"[A-Za-z0-9_.@+][A-Za-z0-9_.@+-]*"
RULES = {
    "name": r"[a-z0-9][a-z0-9_.-]{0,59}",               # lib/unitjob.py NAME_RE
    "machine": r"[a-z0-9][a-z0-9_.-]{0,62}",
    "class": "|".join(CLASSES),
    "trigger": "|".join(TRIGGERS),
    "board": _SLUG,
    "member": r"\S(.{0,252}\S)?",                    # as the record has it (an invited member's is an email address); only account_of reads it
    "sign_in": r"[a-z0-9][a-z0-9_.-]{0,47}",
    "schedule": r"(?!.*\.\./)(OnCalendar|OnBootSec|OnStartupSec|OnUnitActiveSec|OnUnitInactiveSec|OnActiveSec)=[A-Za-z0-9 *:/.,~+_-]{1,120}",
    "repo": r"(/[A-Za-z0-9_.@+-]+)+",
    "path": r"%s(/%s)*" % (_PART, _PART),               # a code path and the script, inside the repo
    "args": r"(?!.*\.\.)(?=.{1,1000}\Z)%s( %s)*" % (_WORD, _WORD),
    "address": r"[0-9A-Fa-f.:]{2,45}",
    "lane": r"[a-z][a-z0-9-]{0,30}",
    "project": r"(?=.{1,80}\Z)[a-z][a-z0-9-]*/[a-z0-9][a-z0-9._-]*",
    # prose, written only as a unit's Description= (head_lines). A last backslash would join the next line to it, so it is refused.
    "description": r"(?!.*\.\./)(?!.*\\\s*\Z).{1,300}",
    "wall": r"job-[a-z0-9_-]{1,27}",                   # account_of
    # the settings' model section, written into a unit's Environment=
    "region": r"[a-z]{2}(-[a-z]+)+-[0-9]",
    "prefix": r"global|us|eu|apac|jp|au",
    "model_id": r"[A-Za-z0-9][A-Za-z0-9._:-]{0,120}",
}


class Stop(Exception):
    """Nothing can be decided: change nothing."""


class Unknown(Exception):
    """What a wall spent cannot be told: no paid run is let through."""


def test_env(name):
    return "" if os.geteuid() == 0 else os.environ.get(name, "")


def at(path):
    return test_env("SALA_WALL_ROOT") + path


def command(name, default):
    return shlex.split(test_env("SALA_WALL_" + name) or default)


def removed_path():
    return at("/etc/sala-jobs/removed")


def config_path():
    return test_env("SALA_WALL_CONFIG") or at("/etc/sala-jobs/config.json")


def units_dir():
    return at("/etc/systemd/system")


def lib_dir():
    return at("/usr/local/lib/sala-jobs")


def state_dir():
    return at("/var/lib/sala-jobs")


def store_dir():
    return at("/etc/sala-jobs/signins")


def sysusers_conf():
    return at("/etc/sysusers.d/sala-job-walls.conf")


def rules_path():
    return os.path.join(state_dir(), "nft.rules")


def state_file(kind, job):
    return os.path.join(state_dir(), kind, job)


def say(msg):
    print("jobwall: " + msg, flush=True)


def one_line(text):
    return " ".join(str(text or "").split())[:300]


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def write(path, text, mode=0o644):
    """Replace PATH in one step when its text differs. -> whether it changed."""
    if read(path) == text:
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    return True


def remove(path):
    try:
        os.unlink(path)
        return True
    except OSError:
        return False


def unsafe(path, tree=False, missing_ok=False):
    """Why an account other than root could change what PATH names, or ''. Each folder and link passed through on the way, links followed one hop at a
    time, and the target must be root's and writable by no one else (a sticky folder on the way, as /tmp, lets no one replace another's entry); TREE:
    everything under it too, and under each folder a link in it leads to.
    MISSING_OK: a path that is not there passes when the folder it would be made in lets no one else make it.
    The tests never run as root: there the running user and group count as root's."""
    users, groups = {0, os.geteuid()}, {0, os.getegid()}

    def shared(st, on_the_way):
        if st.st_uid not in users:
            return True
        if stat.S_ISLNK(st.st_mode):
            return False      # a link's own mode means nothing
        wide = st.st_mode & stat.S_IWOTH or st.st_mode & stat.S_IWGRP and st.st_gid not in groups
        return bool(wide) and not (on_the_way and st.st_mode & stat.S_ISVTX)

    def changed(where):
        return "%s can be changed by another account than root" % where

    def way(target, missing_ok):
        here, todo, links = "/", [p for p in target.split("/") if p], 0
        if shared(os.lstat(here), True):
            return changed(here)
        while todo:
            name = todo.pop(0)
            if name in (".", ".."):      # `here` holds no link, so its parent is the folder above it
                here = os.path.dirname(here) if name == ".." else here
                continue
            entry = os.path.join(here, name)
            try:
                st = os.lstat(entry)
            except FileNotFoundError:
                if not missing_ok:
                    return "%s is not there" % target
                return changed(here) if shared(os.lstat(here), False) else ""
            if shared(st, bool(todo)):
                return changed(entry)
            if not stat.S_ISLNK(st.st_mode):
                here = entry
                continue
            links += 1
            if links > LINK_HOPS:
                return "%s leads through too many links" % target
            link = os.readlink(entry)
            here = "/" if os.path.isabs(link) else here
            todo = [p for p in link.split("/") if p] + todo
        return changed(here) if shared(os.lstat(here), False) else ""

    def stop(error):
        raise error

    if not os.path.isabs(path):
        return "%s is not a full path" % path
    try:
        why = way(path, missing_ok)
        if why or not tree:
            return why
        roots, seen = [os.path.realpath(path)], set()
        while roots:
            root = roots.pop()
            if root in seen:
                continue
            seen.add(root)
            if not os.path.lexists(root):
                continue
            for folder, folders, files in os.walk(root, onerror=stop):
                for name in folders + files:
                    entry = os.path.join(folder, name)
                    st = os.lstat(entry)
                    if shared(st, False):
                        return changed(entry)
                    if stat.S_ISLNK(st.st_mode):
                        why = way(entry, True)
                        if why:
                            return why
                        if os.path.isdir(entry):
                            roots.append(os.path.realpath(entry))
    except OSError as e:
        return "%s was not checked: %s" % (path, one_line(e))
    return ""


def exposed(path):
    """Why an account other than root could read what PATH holds, or ''. A walled job is such an account, and what root alone reads names members and may
    hold a fetch credential."""
    try:
        mode = os.stat(path).st_mode
    except FileNotFoundError:
        return ""
    except OSError as e:
        return "%s was not checked: %s" % (path, one_line(e))
    return "%s can be read by another account than root (give others no permission on it)" % path if mode & stat.S_IRWXO else ""


def run(argv, timeout=60, data=None, env=None, binary=False):
    try:
        # a job's output is any bytes: what is not UTF-8 is replaced, never a reason to stop
        return subprocess.run(argv, capture_output=True, text=not binary, encoding=None if binary else "utf-8", errors=None if binary else "replace", timeout=timeout, env=env, cwd="/", **({"input": data} if data is not None else {"stdin": subprocess.DEVNULL}))
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(argv, 127, b"" if binary else "", str(e).encode() if binary else str(e))


def load_config():
    try:
        with open(config_path(), encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError) as e:
        raise Stop("the settings %s cannot be read: %s" % (config_path(), one_line(e))) from e
    why = unsafe(config_path()) or exposed(config_path())
    if why:
        raise Stop("the settings are not used: " + why)
    need = ["owner", "salamander", "list_repo", "list_path", "client"]
    missing = [k for k in need if not cfg.get(k)]
    if missing:
        raise Stop("the settings %s name no %s" % (config_path(), ", ".join(missing)))
    cfg.setdefault("machine", socket.gethostname().split(".")[0].lower())
    cfg.setdefault("list_ref", "origin/main")
    return cfg


def owner_path():
    """Where a program is looked for when it runs as the owner: folders only root can change. The owner's own (~/.local/bin) are not among them."""
    return [d for d in [at(TOOLS), "/usr/local/bin"] + ROOT_PATH.split(":") if not unsafe(d)]


def as_owner(cfg, argv, timeout=60, data=None, env=None):
    """ARGV, a program only root can change, as the owner: for what needs the owner's sign-in. The environment points it at no program or settings file
    of the owner's: those would be run too."""
    if os.geteuid() == 0:
        pw = pwd.getpwnam(cfg["owner"])
        base = {"HOME": pw.pw_dir, "XDG_RUNTIME_DIR": "/run/user/%d" % pw.pw_uid, "LANG": "C.UTF-8"}
        argv = [shutil.which("runuser") or "runuser", "-u", cfg["owner"], "--"] + argv      # named in full: the clean PATH below does not hold it
    else:
        base = dict(os.environ)
    # SALA_CONFIG is sourced by the shell, and sala falls back to ~/stackshot and ~/.local/bin/uv
    base.update({"PATH": ":".join(owner_path()), "SALA_CONFIG": "/dev/null", "SALA_STACKSHOT_CLIENT": cfg.get("client") or "", "SALA_STACKSHOT_DIR": "",
                 "SALA_STACKSHOT_UV": at(TOOLS + "/uv"), "PYTHONNOUSERSITE": "1"})
    base.update(cfg.get("env") or {})
    base.update(env or {})
    return run(argv, timeout, data, base)


def unsafe_programs(cfg):
    """Why what the applier has the owner run, or a walled job runs, could be changed by another account than root, or ''."""
    client_root = os.path.dirname(cfg["client"])
    if cfg["client"].endswith("/stackshot/fleet/client.py"):
        client_root = os.path.dirname(os.path.dirname(client_root))
    return unsafe(cfg["salamander"], tree=True) or unsafe(client_root, tree=True) or unsafe(cfg["client"]) or unsafe(at(TOOLS), tree=True, missing_ok=True)


def sala(cfg, args, timeout=90, data=None, env=None):
    """`sala ARGS` as the owner, from the root-owned copy."""
    why = unsafe_programs(cfg)
    if why:
        return subprocess.CompletedProcess(args, 126, "", why)
    return as_owner(cfg, [os.path.join(cfg["salamander"], "bin", "salamander")] + args, timeout, data, env)


# ---- root's own clones -----------------------------------------------------------------------------------------------------------------------

def root_git(repo, args, binary=False, git_dir=".git"):
    """git on REPO's own .git with none of the caller's environment: GIT_DIR, HOME or GIT_CONFIG_* would each name something else to read."""
    env = {"HOME": pwd.getpwuid(os.geteuid()).pw_dir, "PATH": ROOT_PATH, "LANG": "C.UTF-8", "GIT_TERMINAL_PROMPT": "0"}
    # --git-dir: of a .git that is no repository git would read the one around it
    return run(["git", "-C", repo, "--git-dir=" + git_dir] + args, 120, None, env, binary)


def unsafe_clone(repo, remote):
    """Why root does not read from the clone REPO, or ''. A clone that borrows objects or fetches from a folder another account can write is that
    account's to fill; one another account can read is open to a walled job."""
    if not os.path.isdir(os.path.join(repo, ".git")):
        return "%s is no clone with a .git folder of its own" % repo
    why = unsafe(repo, tree=True) or exposed(repo)
    if why:
        return why
    if any(os.path.exists(os.path.join(repo, ".git", f)) for f in ("commondir", "objects/info/alternates")):
        return "%s borrows another repo's objects" % repo
    p = root_git(repo, ["config", "--no-includes", "--show-scope", "--name-only", "--list", "-z"])
    if p.returncode != 0:
        return "the git settings of %s were not read: %s" % (repo, one_line(p.stderr))
    fields = p.stdout.split("\0")      # scope, name, scope, name
    if any(fields[i] in ("local", "worktree") and fields[i + 1].startswith(("include.", "includeif.")) for i in range(0, len(fields) - 1, 2)):
        return "%s has git settings that include another file" % repo
    p = root_git(repo, ["remote", "get-url", remote])
    if p.returncode != 0:      # git would take the name itself for a path
        return "%s has no remote %s" % (repo, remote)
    url = p.stdout.rstrip("\n")
    if url.startswith("file://") and "%" in url:      # git decodes it, so the folder checked below would not be the one read
        return "%s fetches from an escaped file URL" % repo
    folder = url[len("file://"):] if url.startswith("file://") else url
    if not folder.startswith("/"):
        return "" if re.fullmatch(NETWORK_URL, url) else "%s fetches from neither a network URL nor a full path" % repo
    why = unsafe(folder, tree=True) or exposed(folder)
    if why:
        return why
    # git goes on to <folder>.git, or where a .git file points, when the folder itself holds no repository: what was checked must be what is read
    dot = os.path.join(folder, ".git")
    own_dir = ".git" if os.path.lexists(dot) else "."
    if os.path.lexists(dot) and not os.path.isdir(dot) or root_git(folder, ["rev-parse", "--git-dir"], git_dir=own_dir).returncode != 0:
        return "%s fetches from a path that is no repository itself" % repo
    return ""


def released(cfg, repo, fetched):
    """-> (the commit at list_ref of the root-owned clone REPO, whether its fetch failed), fetched once in a pass into FETCHED; raises ValueError."""
    if repo not in fetched:
        ref = cfg["list_ref"]
        remote, _, branch = ref.partition("/")
        if not branch:
            raise ValueError("list_ref is not <remote>/<branch>")
        why = unsafe_clone(repo, remote)
        if why:
            raise ValueError(why)
        p = root_git(repo, ["fetch", "--quiet", "--no-tags", remote])
        failed = p.returncode != 0
        if failed:
            say("%s was not fetched: %s" % (repo, one_line(p.stderr)))
        # the fetched branch by its full name: the short name would take a tag of the same name first
        p = root_git(repo, ["show-ref", "--verify", "--hash", "refs/remotes/" + ref])
        if p.returncode != 0:
            raise ValueError("%s has no %s" % (repo, ref))
        fetched[repo] = (p.stdout.strip(), failed)
    return fetched[repo]


# ---- the approved list and the records -------------------------------------------------------------------------------------------------------

def read_list(cfg, fetched):
    """-> (the entries, whether they are an older fetch's because this one failed)."""
    try:
        commit, stale = released(cfg, cfg["list_repo"], fetched)
    except ValueError as e:
        raise Stop("the approved list was not read: %s" % e) from e
    p = root_git(cfg["list_repo"], ["show", "%s:%s" % (commit, cfg["list_path"])])
    if p.returncode != 0:
        raise Stop("the approved list was not read: " + one_line(p.stderr))
    try:
        jobs = json.loads(p.stdout)["jobs"]
        assert isinstance(jobs, list) and all(isinstance(j, dict) for j in jobs)
    except (ValueError, KeyError, TypeError, AssertionError) as e:
        raise Stop("the approved list is not {\"jobs\": [{...}]}") from e
    return jobs, stale


def read_records(cfg):
    argv = [a.replace("{machine}", cfg["machine"]) for a in cfg.get("records") or ["python3", cfg["client"], "get", "jobs", "--machine", "{machine}", "--json"]]
    program = shutil.which(argv[0], path=":".join(owner_path()))
    if not program:
        raise Stop("the job records were not read: %s is in no folder only root can change" % argv[0])
    for word in [program] + [a for a in argv[1:] if os.path.isabs(a)]:
        why = unsafe(word)
        if why:
            raise Stop("the job records were not read: " + why)
    p = as_owner(cfg, [program] + argv[1:])
    if p.returncode != 0:
        raise Stop("the job records were not read: " + one_line(p.stderr or p.stdout))
    try:
        rows = json.loads(p.stdout)["jobs"]
        assert isinstance(rows, list)
    except (ValueError, KeyError, TypeError, AssertionError) as e:
        raise Stop("the records command did not print {\"jobs\": [...]}") from e
    return {r["name"]: held(r) for r in rows if isinstance(r, dict) and fits("name", r.get("name"))}


def held(r):
    """A record's row in the shape the comparisons read: sign-ins that are no list of names differ from every entry, machines that are no rows are none."""
    signs, machines = r.get("sign_ins") or [], r.get("machines")
    if not isinstance(signs, list) or not all(fits("sign_in", s) for s in signs):
        signs = [None]
    return dict(r, sign_ins=signs, machines=[m for m in machines if isinstance(m, dict)] if isinstance(machines, list) else [])


def account_of(member, board):
    """job-<member>-<board>, or job-ops-<board>. No two walls get one name: where that could be read two ways (a `-` in the member's name), is too long or holds
    a character a user name cannot, the name is `job--` (no plain one starts so), its start and a hash of member and board kept apart. A member who is no plain
    name (an invited member is recorded as an email address) gives no part of it: the start is the board's, so no address reaches a unit, a path or a log."""
    plain = not member or bool(re.fullmatch(_SLUG, member))
    base = "job-%s-%s" % (member or "ops", board) if plain else "job-" + board
    clean = re.sub(r"[^a-z0-9_-]", "-", base)
    if plain and clean == base and len(clean) <= ACCOUNT_MAX and "-" not in member:
        return clean
    digest = hashlib.sha256(json.dumps([member, board]).encode()).hexdigest()[:12]
    return "job--%s-%s" % (clean[4:ACCOUNT_MAX - 14].rstrip("-"), digest)


def fits(field, value):
    """Whether FIELD of the list or a record may hold VALUE (RULES)."""
    if field == "port":
        return type(value) is int and 0 < value < 65536
    if not isinstance(value, str) or not value.isprintable() or not re.fullmatch(RULES[field], value):
        return False
    if field == "address":
        try:
            ipaddress.ip_address(value)
        except ValueError:
            return False
    if field in ("repo", "path"):      # plain, and in no private folder
        return value == os.path.normpath(value) and value != "." and not any(part == ".." or part in PRIVATE_DIRS for part in value.lower().split("/"))
    return True


def refused_ports(cfg):
    return set(REFUSED_PORTS) | set(cfg.get("refuse_ports") or [])


def refusals(e, cfg):
    """Why the applier will not build this entry of the list, whoever approved it; [] when it will. No reason repeats a value."""
    def value(key, absent=""):
        v = e.get(key)
        return absent if v is None else v

    if not fits("name", e.get("name")):
        return ["its name is not a job name"]
    out = []
    cls, board, member = e.get("class"), e.get("board"), value("member")
    if not fits("machine", e.get("machine")):
        out.append("its machine is not a machine name")
    if not fits("class", cls):
        out.append("its class gets no wall")
    if not fits("board", board):
        out.append("it names no board")
    if member != "" and not fits("member", member) or cls == "user" and member in ("", "ops"):
        out.append("a user job names its member")
    if cls == "operations" and member != "":
        out.append("an operations job has no member")
    if not fits("trigger", e.get("trigger", "repeating")):
        out.append("its trigger is none of " + ", ".join(TRIGGERS))
    schedule = value("schedule", [])
    if not isinstance(schedule, list) or not all(fits("schedule", s) for s in schedule):
        out.append("its schedule is not a list of OnCalendar=/On…Sec= lines")
    elif not schedule and e.get("trigger") != "on-demand":
        out.append("it has no schedule")
    if not fits("repo", e.get("repo")):
        out.append("its repo is not the plain path of a checkout")
    code, script = e.get("code"), e.get("script")
    if not isinstance(code, list) or not code or not all(fits("path", p) for p in code):
        out.append("its code paths are not plain paths inside the repo, outside " + ", ".join(PRIVATE_DIRS[:-1]))
    elif not fits("path", script) or not any(script == p or script.startswith(p + "/") for p in code):
        out.append("its script is not in its code paths")
    args = value("args")
    if args != "" and not fits("args", args):
        out.append("its arguments are not plain words with one space between them")
    signs = value("sign_ins", [])
    if not isinstance(signs, list) or not all(fits("sign_in", s) for s in signs):
        out.append("a sign-in name is not a plain name")
    else:
        seed = value("seed", [])
        if not isinstance(seed, list) or not all(s in signs for s in seed):
            out.append("a seeded sign-in is not one of its sign-ins")
    for key in ("description", "lane", "project"):
        if value(key) != "" and not fits(key, value(key)):
            out.append("its %s holds what it may not" % key)
    allow = value("allow", [])
    if not isinstance(allow, list):
        return out + ["its allowed addresses are not a list"]
    for pair in allow:
        if not isinstance(pair, dict) or not fits("address", pair.get("address")) or not fits("port", pair.get("port")):
            out.append("an allowed address is not an IP address and a port")
        elif pair["port"] in refused_ports(cfg):
            out.append("port %d is refused (the web UI's and adb's ports)" % pair["port"])
    return out


def pairs(e):
    """The (address, port) pairs of an accepted entry, each address in its one written form."""
    return sorted({(str(ipaddress.ip_address(p["address"])), p["port"]) for p in e.get("allow") or []})


def built_pairs(name, cfg):
    """The pairs the job's service unit was built with, each held to the rule again."""
    out = []
    for word in unit_value(read(os.path.join(units_dir(), name + ".service")) or "", "X-Sala-Allow").split():
        address, _, port = word.rpartition("#")
        if fits("address", address) and re.fullmatch(r"[0-9]{1,5}", port) and fits("port", int(port)) and int(port) not in refused_ports(cfg):
            out.append((address, int(port)))
    return out


def row_of(record, machine):
    return next((m for m in (record or {}).get("machines") or [] if m.get("machine") == machine), None)


def differences(e, account, record, machine):
    """(what differs in what would run, what differs otherwise) between the record and the list's entry."""
    row = row_of(record, machine)
    want = {"class": e["class"], "board": e["board"], "member": e.get("member") or "", "repo": e["repo"], "script": os.path.join(e["repo"], e["script"]),
            "args": e.get("args") or "", "sign_ins": sorted(e.get("sign_ins") or [])}
    have = {k: sorted(record.get(k) or []) if k == "sign_ins" else record.get(k) or "" for k in want}
    runs = [k for k in want if want[k] != have[k]]
    if row is None:
        runs.append("machine")
    elif row.get("account") != account:
        runs.append("account")
    if record.get("member_left"):
        runs.append("member (left the board)")
    other = [k for k, v in (("schedule", e.get("schedule") or []), ("trigger", e.get("trigger", "repeating")), ("description", e.get("description") or ""),
                             ("lane", e.get("lane") or ""), ("project", e.get("project") or "")) if (record.get(k) or type(v)()) != v]
    return runs, other


# ---- sign-ins and the model ----------------------------------------------------------------------------------------------------------------

def model_of(cfg):
    """The settings' model section with the defaults filled in, or None when a value is missing or may not be written into a unit."""
    m = cfg.get("model")
    if not isinstance(m, dict):
        return None
    m = dict(MODEL_DEFAULTS, **m)
    cap = m.get("daily_usd")
    if type(cap) not in (int, float) or not 0 < cap < 100000:
        return None
    if not (fits("sign_in", m.get("sign_in")) and fits("region", m.get("region")) and fits("prefix", m.get("prefix"))):
        return None
    return m if all(fits("model_id", m.get(k)) for k in ("opus", "sonnet", "haiku")) else None


def model_sign_in(cfg):
    m = cfg.get("model")
    return (m.get("sign_in") if isinstance(m, dict) else None) or MODEL_DEFAULTS["sign_in"]


def unmet(cfg, e, account):
    """Why a job of this entry cannot have what it names, or ''."""
    signs = e.get("sign_ins") or []
    missing = [s for s in signs if not os.path.isfile(os.path.join(store_dir(), account, s)) or unsafe(os.path.join(store_dir(), account, s))]
    if missing:
        return "the store holds no sign-in %s for %s" % (", ".join(missing), account)
    readable = [s for s in signs if os.stat(os.path.join(store_dir(), account, s)).st_mode & (stat.S_IRWXG | stat.S_IRWXO)]
    if readable:
        return "the stored sign-in %s for %s can be read by another account than root" % (", ".join(readable), account)
    # the model's key is never handed over without the Bedrock environment and the cap, whatever model.sign_in is set to
    if MODEL_DEFAULTS["sign_in"] in signs or model_sign_in(cfg) in signs:
        model = model_of(cfg)
        if not model:
            return "the settings' model section names no region and daily_usd that may be used"
        if model["sign_in"] not in signs:
            return "the settings' model.sign_in is not the model's key this job names"
    return ""


def drop_seeded(account, keep):
    """Delete the wall's copies of seeded sign-ins (seed) whose name KEEP does not keep. -> the names deleted. The wall writes the folder, so root
    goes into it one opened folder at a time and follows no link."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        home = os.open(os.path.join(state_dir(), account), flags)
        try:
            folder = os.open("signins", flags, dir_fd=home)
        finally:
            os.close(home)
    except FileNotFoundError:
        return []
    gone = []
    try:
        files = os.listdir(folder)
        for stamp in files:
            name = stamp[1:-len(".seeded")]
            if not (stamp.startswith(".") and stamp.endswith(".seeded") and fits("sign_in", name)) or keep(name):
                continue
            # the stamp last: a pass that stops half way finds it again
            for entry in [name] + [f for f in files if f.startswith(".%s.tmp." % name)] + [stamp]:
                try:
                    os.unlink(entry, dir_fd=folder)
                except FileNotFoundError:
                    pass
            gone.append(name)
    finally:
        os.close(folder)
    return gone


def drop_copies(cfg, entries, left, accounts):
    """The seeded copies no job should have: of a sign-in the store no longer holds, and, when no entry is bad (a bad one may name the wall wrongly
    and the job's rewritten token would be lost), of one no entry of its wall seeds any more."""
    wanted = {}
    for e in entries:
        member, board, seeds = e.get("member") or "", e.get("board"), e.get("seed")
        if e.get("machine") == cfg["machine"] and isinstance(member, str) and isinstance(board, str) and isinstance(seeds, list):
            wanted.setdefault(account_of(member, board), set()).update(s for s in seeds if isinstance(s, str))
    for account in sorted(accounts):
        def keep(name, account=account):
            return os.path.isfile(os.path.join(store_dir(), account, name)) and (bool(left) or name in wanted.get(account, ()))
        try:
            for name in drop_seeded(account, keep):
                say("%s: the copy of the sign-in %s is deleted" % (account, name))
        except OSError as e:
            say("%s: its copies of sign-ins were not checked: %s" % (account, one_line(e)))


def signin(args):
    """The store: <wall>/<name>, root's, mode 600. A value comes in on stdin only, and no command prints one."""
    verb, rest = (args[0] if args else ""), args[1:]
    if verb == "list" and len(rest) <= 1 and all(fits("wall", w) for w in rest):
        for wall in rest or sorted(os.listdir(store_dir()) if os.path.isdir(store_dir()) else []):
            folder = os.path.join(store_dir(), wall)
            for name in sorted(os.listdir(folder) if os.path.isdir(folder) else []):
                if fits("sign_in", name):
                    print(wall, name)
        return 0
    if verb not in ("set", "rm") or len(rest) != 2 or not fits("wall", rest[0]) or not fits("sign_in", rest[1]):
        print("usage: jobwall.py signin set WALL NAME (value on stdin) | list [WALL] | rm WALL NAME", file=sys.stderr)
        return 2
    wall, name = rest
    path = os.path.join(store_dir(), wall, name)
    if verb == "rm":
        try:
            os.unlink(path)
            was = "deleted"
        except FileNotFoundError:
            was = "was not there"
        except OSError as e:
            say("%s %s: NOT deleted: %s" % (wall, name, one_line(e)))
            return 1
        say("%s %s: %s" % (wall, name, was))
        try:
            drop_seeded(wall, lambda n: n != name)
        except OSError as e:
            say("%s %s: the wall's own copy was NOT deleted: %s" % (wall, name, one_line(e)))
            return 1
        return 0
    if sys.stdin.isatty():
        say("pipe the value in: a typed one would be echoed")
        return 2
    value = sys.stdin.buffer.read(SIGN_IN_MAX + 1)
    if not value or len(value) > SIGN_IN_MAX:
        say("nothing stored: the value is empty or over %d bytes" % SIGN_IN_MAX)
        return 1
    for folder in (store_dir(), os.path.join(store_dir(), wall)):
        os.makedirs(folder, mode=0o700, exist_ok=True)
        os.chmod(folder, 0o700)
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(value)
    os.replace(tmp, path)
    say("%s %s: stored" % (wall, name))
    return 0


def seed(names):
    """As the wall, before its job: copy each named credential into the state folder when the stored value is not the one copied last. The job rewrites
    the copy (a token file); a value stored again replaces it."""
    source, state = os.environ.get("CREDENTIALS_DIRECTORY"), os.environ.get("STATE_DIRECTORY")
    if not source or not state:
        say("seed runs inside a walled unit")
        return 1
    folder = os.path.join(state, "signins")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    for name in names:
        with open(os.path.join(source, name), "rb") as f:
            value = f.read()
        digest, stamp = hashlib.sha256(value).hexdigest(), os.path.join(folder, "." + name + ".seeded")
        if read(stamp) == digest and os.path.exists(os.path.join(folder, name)):
            continue
        tmp = os.path.join(folder, ".%s.tmp.%d" % (name, os.getpid()))
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(value)
        os.replace(tmp, os.path.join(folder, name))
        write(stamp, digest, 0o600)
    return 0


def price(model, tokens):
    """US dollars at list price for [input, cache write 5m, cache write 1h, cache read, output] tokens; a model with no row costs what the dearest does."""
    name = str(model or "").lower().replace("[1m]", "").rsplit("/", 1)[-1]
    name = re.sub(r"^(global|us|eu|apac|jp|au)\.", "", name)
    name = re.sub(r"^anthropic\.", "", name)
    name = re.sub(r"-\d{8}$", "", re.sub(r"(-v\d+(:\d+)?|:\d+)$", "", name))
    rates = PRICES.get(name) or [max(r) for r in zip(*PRICES.values(), strict=True)]
    return sum(t * r for t, r in zip(tokens, rates, strict=True)) / 1e6


def today(now=None):
    """(the KST date of NOW, the time its 00:00 was)."""
    kst = datetime.timezone(datetime.timedelta(hours=9))
    midnight = datetime.datetime.fromtimestamp(time.time() if now is None else now, kst).replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.date().isoformat(), midnight.timestamp()


def add_reply(replies, key, model, tokens):
    """A reply is several lines of one id whose counts grow: each id counts once, at its largest."""
    old = replies.get(key)
    replies[key] = [model, [max(a, b) for a, b in zip(tokens, old[1], strict=True)] if old else tokens]


def replies_since(config_dir, start):
    """{reply id: [model, [five token counts]]} of the transcripts under CONFIG_DIR since START. No transcripts folder holds none; a folder, a file or
    a line that cannot be read or parsed raises Unknown."""
    replies = {}

    def stop(error):
        if not isinstance(error, FileNotFoundError):
            raise error

    try:
        for folder, _, files in os.walk(os.path.join(config_dir, "projects"), onerror=stop):
            for path in [os.path.join(folder, f) for f in files if f.endswith(".jsonl")]:
                st = os.stat(path)
                if st.st_mtime < start:
                    continue
                if not stat.S_ISREG(st.st_mode):
                    raise Unknown("%s is no file" % path)
                with open(path, encoding="utf-8") as f:
                    for line in f:
                        if not line.strip():
                            continue
                        row = json.loads(line)
                        message = row.get("message") if isinstance(row, dict) else None
                        if not isinstance(message, dict) or "usage" not in message:
                            continue
                        use = message["usage"]
                        when = datetime.datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).timestamp()
                        split = use.get("cache_creation") or {}
                        w5, w1 = split.get("ephemeral_5m_input_tokens"), split.get("ephemeral_1h_input_tokens")
                        if w5 is None and w1 is None:
                            w5, w1 = use.get("cache_creation_input_tokens"), 0
                        counts = (use.get("input_tokens"), w5, w1, use.get("cache_read_input_tokens"), use.get("output_tokens"))
                        if any(v is not None and (type(v) not in (int, float) or not v >= 0) for v in counts):
                            raise Unknown("a token count of %s is no count" % path)
                        if when >= start:
                            key = str(message.get("id") or hashlib.sha256(line.encode()).hexdigest())
                            add_reply(replies, key, str(message.get("model")), [int(v or 0) for v in counts])
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError) as e:
        raise Unknown("the transcripts under %s were not read: %s" % (config_dir, one_line(e))) from e
    return replies


def cost(replies):
    return sum(price(model, tokens) for model, tokens in replies.values())


def spent_today(config_dir, now=None):
    """What the transcripts under CONFIG_DIR say was spent since 00:00 KST, in US dollars at list price; raises Unknown."""
    return cost(replies_since(config_dir, today(now)[1]))


# A wall's spend record: {"day": the KST date, "replies": every reply counted that day (replies_since), "open": the run that was started and is not
# counted yet, {"dir": its config folder, "model": whether it calls one}, or null}. It holds what a transcript said after the transcript is gone.
# Its folder is root's, so the wall writes the file in place and can neither delete it nor put a new one there. "closed": true is the applier's, in the
# record it makes for one that was removed: nothing runs until the next day.

def record_path(account):
    return os.path.join(state_dir(), "spend", account)


def ensure_records(ids, had):
    """Make each wall's spend record when it has none; one that is there is left as it is, whatever it holds. A wall of HAD was here before this pass, so
    its record was removed and what it spent today is not known: the new one is closed for today."""
    folder = os.path.join(state_dir(), "spend")
    os.makedirs(folder, exist_ok=True)
    own(folder, 0o755, None)
    for account, (uid, gid) in sorted(ids.items()):
        path = record_path(account)
        new = not os.path.lexists(path)
        if new:
            closed = json.dumps({"day": today()[0], "replies": {}, "open": None, "closed": True}) + "\n"
            write(path + ".new", closed if account in had else NO_SPEND, 0o600)
        if os.geteuid() == 0:
            os.chown(path + ".new" if new else path, uid, gid)
        if new:
            os.replace(path + ".new", path)


def load_record(f):
    try:
        f.seek(0)
        record = json.loads(f.read())
        run = record["open"]
        day, closed = record["day"], record.get("closed", False)
        assert isinstance(day, str) and isinstance(closed, bool)
        if day:         # a day that is no date, or one still to come, would read as an earlier day's, and what it counted be dropped
            assert datetime.date.fromisoformat(day).isoformat() == day and day <= today()[0]
        else:           # no day: only the record of a wall that has run nothing
            assert not record["replies"] and run is None and not closed
        assert run is None or isinstance(run["dir"], str) and isinstance(run["model"], bool)
        for model, tokens in record["replies"].values():
            assert isinstance(model, str) and len(tokens) == 5 and all(type(t) is int and t >= 0 for t in tokens)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, AssertionError, RecursionError) as e:
        raise Unknown("the spend record %s is not what a record is" % f.name) from e
    return record


def save_record(f, record):
    """In place (the folder is root's). A write that stops half way leaves a record that does not parse, which lets nothing through."""
    f.seek(0)
    f.write(json.dumps(record) + "\n")
    f.truncate()
    f.flush()
    os.fsync(f.fileno())


def count_run(record, ended_badly=False):
    """Count the record's open run into it. A run that calls a model and left no reply has no usage record: it stays open, so nothing runs until the
    next day, unless it ENDED_BADLY (it exited with an error of its own, as a run that never reached the model does). Raises Unknown."""
    run = record["open"]
    day, start = today()
    crossed = record["day"] != day
    if crossed:
        record.update(day=day, replies={})
    found = replies_since(run["dir"], start)
    new = set(found) - set(record["replies"])
    for key, (model, tokens) in found.items():
        add_reply(record["replies"], key, model, tokens)
    if crossed or new or not run["model"] or ended_badly:
        record["open"] = None
        return True
    return False


def lock_record(f):
    """One run of a wall at a time, so each start sees what the run before it spent. -> False after CAP_WAIT seconds, and at once for a `claude`
    started by the run that holds it, which would wait for itself."""
    until = time.monotonic() + float(test_env("SALA_WALL_CAP_WAIT") or CAP_WAIT)
    while True:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            if os.environ.get("SALA_WALL_CAP_HELD") or time.monotonic() >= until:
                return False
            time.sleep(0.2)


def refuse(why):
    say("claude: %s: not run" % why)
    return 78          # EX_CONFIG: the failed run is posted at once, with no retry


def run_child(argv):
    """Run ARGV, hand it the signals that stop a unit, and wait for it. It is killed when this process dies, so none runs on uncounted beside the next
    one. -> its return code; raises OSError."""
    libc, parent = ctypes.CDLL(None), os.getpid()

    def die_with_parent():
        libc.prctl(1, signal.SIGKILL)       # PR_SET_PDEATHSIG
        if os.getppid() != parent:          # it died before that was set
            os.kill(os.getpid(), signal.SIGKILL)

    child = subprocess.Popen(argv, env=dict(os.environ, SALA_WALL_CAP_HELD="1"), preexec_fn=die_with_parent)
    had = {s: signal.signal(s, lambda number, _: child.send_signal(number)) for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP, signal.SIGQUIT)}
    try:
        return child.wait()
    finally:
        for s, handler in had.items():
            signal.signal(s, handler)


def capped(real, args, limit):
    """Run REAL under the wall's daily cap: only while what the wall spent today is known and under LIMIT, and count the run once it ends."""
    config_dir = os.path.abspath(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.environ.get("HOME", "/"), ".claude"))
    try:
        path = record_path(pwd.getpwuid(os.getuid()).pw_name)
        f = open(path, "r+", encoding="utf-8")
    except (OSError, KeyError) as e:
        return refuse("this wall's spend record cannot be opened (%s; the applier makes it)" % one_line(e))
    with f:
        if not lock_record(f):
            say("claude: another run of this wall is counting against its cap: not run")
            return 75          # EX_TEMPFAIL: the unit's one retry may run it
        try:
            record = load_record(f)
            day, start = today()
            if record["day"] != day:
                record = {"day": day, "replies": {}, "open": None}
            if record.get("closed"):
                return refuse("this wall's spend record was removed today, so today's spend is not known")
            if record["open"]:          # its `claude` was killed before it was counted
                counted = count_run(record)
                save_record(f, record)
                if not counted:
                    return refuse("an earlier run of this wall left no usage record, so today's spend is not known")
            for key, (model, tokens) in replies_since(config_dir, start).items():
                add_reply(record["replies"], key, model, tokens)
            spent = cost(record["replies"])
            if not spent < limit:
                save_record(f, record)
                return refuse("this wall's model spend today is $%.2f, at or over its cap of $%.2f" % (spent, limit))
            record["open"] = {"dir": config_dir, "model": not (args and args[0] in CLAUDE_NO_MODEL)}
            save_record(f, record)
        except Unknown as e:
            return refuse(str(e))
        except OSError as e:
            return refuse("the spend record was not written (%s)" % one_line(e))
        sys.stdout.flush()
        try:
            code = run_child([real] + args)
        except OSError as e:
            record["open"] = None
            save_record(f, record)
            say("claude: it was not started: %s" % one_line(e))
            return 126
        # from here on the run is over: what goes wrong is said on stderr, beside the run's own output, and its exit code stands
        try:
            if not count_run(record, ended_badly=0 < code < 128):
                print("jobwall: claude: this run left no usage record: nothing more runs in this wall until 00:00 KST", file=sys.stderr)
            save_record(f, record)
        except (Unknown, OSError) as e:
            print("jobwall: claude: this run was not counted: %s" % one_line(e), file=sys.stderr)
    if code < 0:      # end as it did
        if -code != signal.SIGKILL:     # its handler cannot be set, and need not be
            signal.signal(-code, signal.SIG_DFL)
        os.kill(os.getpid(), -code)
    return code


def claude(args):
    """The `claude` of a wall's PATH: the soft daily stop. It counts before a run starts, so one long run can end past the cap, and a job that calls
    the model another way is not stopped; deleting the wall's model key is what cuts a person off."""
    if os.geteuid() == 0:
        say("claude: this is what a walled job runs, not root")
        return 2
    real = next((r for r in (at(TOOLS + "/claude"), at("/usr/local/bin/claude")) if os.access(r, os.X_OK)), None)
    cap = os.environ.get("SALA_WALL_CAP_USD")
    limit = None
    if cap or os.environ.get("CLAUDE_CODE_USE_BEDROCK"):
        if "--no-session-persistence" in args:
            return refuse("--no-session-persistence is refused in a wall: the daily cap counts the transcripts")
        try:
            limit = float(cap)
        except (TypeError, ValueError):
            return refuse("this wall has no daily cap")
    if not real:
        say("claude: no claude is installed for the walls")
        return 127
    if limit is not None:
        return capped(real, args, limit)
    sys.stdout.flush()
    os.execv(real, [real] + args)


# ---- accounts, code, firewall -----------------------------------------------------------------------------------------------------------------

def account_ids(name):
    """(uid, gid) of the account, or None."""
    listing = test_env("SALA_WALL_PASSWD")
    if listing:
        for line in (read(listing) or "").splitlines():
            f = line.split(":")
            if f[0] == name:
                return int(f[2]), int(f[3])
        return None
    try:
        pw = pwd.getpwnam(name)
        return pw.pw_uid, pw.pw_gid
    except KeyError:
        return None


def made_accounts():
    return re.findall(r"^u (job-[a-z0-9_-]+) ", read(sysusers_conf()) or "", re.M)


def ensure_accounts(accounts):
    """The sysusers file holds every wall ever made here (`remove` deletes them by it): no password, no shell, no other group.
    -> {account: (uid, gid)} of those in use that exist."""
    every = set(accounts) | set(made_accounts())
    lines = [MARK] + ['u %s - "sala job wall" /var/lib/sala-jobs/%s /usr/sbin/nologin' % (a, a) for a in sorted(every)]
    write(sysusers_conf(), "\n".join(lines) + "\n")
    if any(account_ids(a) is None for a in accounts):
        p = run(command("SYSUSERS", "systemd-sysusers") + [sysusers_conf()])
        if p.returncode != 0:
            say("systemd-sysusers failed: " + one_line(p.stderr))
    return {a: ids for a in accounts for ids in [account_ids(a)] if ids}


def ensure_code(cfg, e, account, gid, fetched):
    """The listed paths of the released commit (list_ref of the root-owned clone of the entry's repo), in a root-owned folder only the wall reads.
    -> the folder; raises ValueError."""
    dest = os.path.join(lib_dir(), "code", account, e["name"])
    clone = (cfg.get("clones") or {}).get(e["repo"])
    if not clone:
        raise ValueError("the settings name no root-owned clone of its repo")
    commit = released(cfg, clone, fetched)[0]
    p = root_git(clone, ["rev-parse"] + [commit + ":" + c for c in e["code"]])
    if p.returncode != 0:
        raise ValueError("its code is not in the released commit: " + one_line(p.stderr))
    stamp = json.dumps({"code": e["code"], "script": e["script"], "objects": p.stdout.split(), "gid": gid})
    if read(os.path.join(dest, ".tree")) == stamp:
        return dest
    p = root_git(clone, ["archive", "--format=tar", commit, "--"] + e["code"], binary=True)
    if p.returncode != 0:
        raise ValueError("its code was not read: " + one_line(p.stderr.decode("utf-8", "replace")))
    for d, mode, group in ((lib_dir(), 0o755, None), (os.path.join(lib_dir(), "code"), 0o755, None), (os.path.dirname(dest), 0o750, gid)):
        os.makedirs(d, exist_ok=True)
        own(d, mode, group)
    tmp = tempfile.mkdtemp(prefix=".new-", dir=os.path.dirname(dest))
    try:
        with tarfile.open(fileobj=io.BytesIO(p.stdout)) as tar:
            for m in tar.getmembers():
                name = m.name.rstrip("/")
                if not (m.isfile() or m.isdir()):
                    raise ValueError("its code holds a link or a special file: " + name)
                if name != os.path.normpath(name) or os.path.isabs(name) or any(part in PRIVATE_DIRS or part == ".." for part in name.lower().split("/")):
                    raise ValueError("its code holds a private folder or a path out of the tree: " + name)
                target = os.path.join(tmp, name)
                if m.isdir():
                    os.makedirs(target, exist_ok=True)
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(target, "wb") as f:
                    f.write(tar.extractfile(m).read())
                own(target, 0o750 if m.mode & 0o100 else 0o640, gid)
        if not os.path.isfile(os.path.join(tmp, e["script"])):
            raise ValueError("its script is not in the released commit")
        for d, _, _ in os.walk(tmp):
            own(d, 0o750, gid)
        write(os.path.join(tmp, ".tree"), stamp)
        old = None
        if os.path.exists(dest):
            old = tempfile.mkdtemp(prefix=".old-", dir=os.path.dirname(dest))
            os.rename(dest, os.path.join(old, "code"))
        os.rename(tmp, dest)
        if old:
            shutil.rmtree(old, ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    say("%s: code copied" % e["name"])
    return dest


def own(path, mode, gid):
    os.chmod(path, mode)
    if os.geteuid() == 0:
        os.chown(path, 0, 0 if gid is None else gid)


def on_link_nets():
    """The networks this machine reaches with no gateway (the local network, its public IPv6 prefix, bridges)."""
    nets = []
    for family in ("-4", "-6"):
        p = run(command("IP", "ip") + ["-j", family, "route", "show", "table", "main"], 10)
        if p.returncode != 0:
            raise ValueError("the routes were not read: " + one_line(p.stderr))
        for r in json.loads(p.stdout or "[]"):
            if r.get("dst") not in (None, "default") and not r.get("gateway"):
                nets.append(r["dst"])
    return nets


def render_rules(walls, nets):
    """The whole table: a wall user reaches DNS, its listed pairs, and nothing on this machine, the tailnet or the local network.
    walls = {uid: [(ip, port)]}. Only a wall user's packets enter `wall`: one with no socket has no user at all, and must not meet a reject."""
    groups = {4: [], 6: []}
    for net in NETS4 + NETS6 + tuple(nets):
        n = ipaddress.ip_network(net, strict=False)
        groups[n.version].append(n)
    uids = ", ".join(str(u) for u in sorted(walls))
    out = ["# walls: " + uids.replace(",", ""), "add table inet " + TABLE, "delete table inet " + TABLE, "table inet %s {" % TABLE, "  chain wall {",
           "    meta l4proto { tcp, udp } th dport 53 accept"]
    for uid in sorted(walls):
        for address, port in sorted(set(walls[uid])):
            family = "ip" if ipaddress.ip_address(address).version == 4 else "ip6"
            out.append("    meta skuid %d %s daddr %s meta l4proto { tcp, udp } th dport %d accept" % (uid, family, address, port))
    out.append("    fib daddr type { local, broadcast, multicast, anycast } reject")
    for version, family in ((4, "ip"), (6, "ip6")):
        out.append("    %s daddr { %s } reject" % (family, ", ".join(str(n) for n in ipaddress.collapse_addresses(groups[version]))))
    out += ["  }", "  chain on_output {", "    type filter hook output priority 0; policy accept;", "    meta skuid { %s } jump wall" % uids, "  }", "}"]
    return "\n".join(out) + "\n"


def load_firewall(walls, cfg):
    """-> whether the rule is in force."""
    nft = command("NFT", "nft")
    if not walls:
        run(nft + ["delete", "table", "inet", TABLE])
        remove(rules_path())
        return True
    try:
        text = render_rules(walls, on_link_nets() + list(cfg.get("refuse_nets") or []))
    except (ValueError, KeyError, TypeError) as e:
        say("the firewall rule was not made: " + one_line(e))
        return False
    if read(rules_path()) == text and run(nft + ["list", "table", "inet", TABLE]).returncode == 0:
        return True
    write(rules_path() + ".new", text)
    p = run(nft + ["-f", rules_path() + ".new"])
    if p.returncode != 0:
        remove(rules_path() + ".new")
        say("the firewall rule was not loaded: " + one_line(p.stderr))
        return False
    os.replace(rules_path() + ".new", rules_path())
    say("firewall rule loaded")
    return True


# ---- units --------------------------------------------------------------------------------------------------------------------------------

def entry_hash(e):
    return hashlib.sha256(json.dumps(e, sort_keys=True).encode()).hexdigest()[:16]


def head_lines(e, account):
    # systemd reads % in Description= as a specifier; quotes, $ and a backslash inside the line it keeps as written
    description = (e.get("description") or "walled job " + e["name"]).replace("%", "%%")
    lines = [MARK, "[Unit]", "Description=" + description, "X-Sala-Wall=" + account]
    lines += ["%s=%s" % (key, e[k]) for key, k in (("X-Model-Lane", "lane"), ("X-Project", "project")) if e.get(k)]
    return lines


def interpreter(script, path):
    """The words in front of a script that cannot be run by itself, as `sala job add` writes them; [] for one that can."""
    if os.stat(path).st_mode & 0o100:
        return []
    if script.endswith(".py"):
        return ["/usr/local/lib/sala-jobs/tools/uv", "run", "--script"]
    if script.endswith(".sh"):
        return ["/bin/bash"]
    raise ValueError("its script is not executable and is neither .py nor .sh")


def sign_in_lines(e, account, model):
    """The sign-ins the entry names, handed over by systemd (%d is the unit's credentials folder), and for the model's key the Bedrock environment."""
    signs, seeded = sorted(set(e.get("sign_ins") or [])), sorted(set(e.get("seed") or []))
    lines = ["LoadCredential=%s:/etc/sala-jobs/signins/%s/%s" % (s, account, s) for s in signs]
    if model and model["sign_in"] in signs:
        env = [("CLAUDE_CODE_USE_BEDROCK", "1"), ("AWS_SHARED_CREDENTIALS_FILE", "%d/" + model["sign_in"]), ("AWS_REGION", model["region"]),
               ("ANTHROPIC_BEDROCK_REGION_PREFIX", model["prefix"])]
        env += [("ANTHROPIC_DEFAULT_%s_MODEL" % k.upper(), model[k]) for k in ("opus", "sonnet", "haiku")]
        env.append(("SALA_WALL_CAP_USD", "%g" % model["daily_usd"]))
        lines += ["Environment=%s=%s" % pair for pair in env]
        lines.append("ReadWritePaths=-/var/lib/sala-jobs/spend/" + account)      # its spend record, under ProtectSystem=strict
    if seeded:
        lines.append("ExecStartPre=/usr/bin/python3 -I -S /usr/local/lib/sala-jobs/jobwall.py seed " + " ".join(seeded))
    return lines


def service_text(e, account, code, runner, model=None):
    home = "/var/lib/sala-jobs/" + account
    applier = "/usr/bin/python3 -I -S /usr/local/lib/sala-jobs/jobwall.py"
    allow = " ".join("%s#%d" % pair for pair in pairs(e))
    lines = head_lines(e, account) + (["X-Sala-Allow=" + allow] if allow else []) + [
        "X-Sala-Entry=" + entry_hash(e), "X-Job-Trigger=" + e.get("trigger", "repeating"),
        "ConditionPathExists=!/var/lib/sala-jobs/off/" + e["name"],
        "After=network-online.target nftables.service", "Wants=network-online.target",
        "", "[Service]", "Type=oneshot", "User=" + account, "Group=" + account, "WorkingDirectory=" + code,
        "StateDirectory=sala-jobs/" + account, "StateDirectoryMode=0700",
        "Environment=HOME=%s PATH=/usr/local/lib/sala-jobs/bin:/usr/local/lib/sala-jobs/tools:/usr/local/bin:/usr/bin:/bin" % home,
        "ProtectHome=yes", "ProtectProc=invisible", "ProtectSystem=strict", "PrivateTmp=yes", "NoNewPrivileges=yes", "InaccessiblePaths=-/run/tailscale",
        "ExecStartPre=+%s guard %s" % (applier, e["name"]),
    ] + sign_in_lines(e, account, model) + [
        "ExecStart=" + " ".join('"%s"' % w for w in runner + [os.path.join(code, e["script"])] + (e.get("args") or "").split()),
        "ExecStopPost=+%s after %s" % (applier, e["name"]),
    ]
    return "\n".join(lines) + "\n"


def timer_text(e, account):
    lines = head_lines(e, account) + ["ConditionPathExists=!/var/lib/sala-jobs/off/" + e["name"], "", "[Timer]"] + list(e["schedule"])
    return "\n".join(lines + ["Persistent=true", "", "[Install]", "WantedBy=timers.target"]) + "\n"


def walled_units():
    """The names of the units this applier wrote."""
    try:
        files = os.listdir(units_dir())
    except OSError:
        return set()
    return {f.rsplit(".", 1)[0] for f in files if f.endswith((".service", ".timer")) and (read(os.path.join(units_dir(), f)) or "").startswith(MARK)}


def taken(name, cfg):
    """Why a wall may not use this unit name, or ''."""
    for d in ("/etc/systemd/system", "/run/systemd/system", "/usr/local/lib/systemd/system", "/usr/lib/systemd/system"):
        for ext in (".service", ".timer"):
            p = os.path.join(at(d), name + ext)
            if os.path.lexists(p) and not (d == "/etc/systemd/system" and (read(p) or "").startswith(MARK)):
                return "a unit %s%s is already there and is not this applier's" % (name, ext)
    home = cfg.get("owner_home")
    if not home:
        try:
            home = pwd.getpwnam(cfg["owner"]).pw_dir
        except KeyError:
            return ""
    if os.path.lexists(os.path.join(home, ".config/systemd/user", name + ".timer")):
        return "%s still has a user timer of this name: remove it first, or it runs twice" % cfg["owner"]
    return ""


def systemctl(*args):
    p = run(command("SYSTEMCTL", "systemctl") + list(args))
    if p.returncode != 0 and args[0] != "is-active":
        say("systemctl %s failed: %s" % (" ".join(args), one_line(p.stderr)))
    return p


def enabled(name):
    return os.path.lexists(os.path.join(units_dir(), "timers.target.wants", name + ".timer"))


def wall_of(name):
    """The account one of this applier's units runs as, or ''."""
    return unit_value(read(os.path.join(units_dir(), name + ".service")) or "", "X-Sala-Wall")


def stop_run(name):
    """Stop a run in flight and wait for its ExecStopPost=. -> whether the unit is stopped."""
    return not os.path.exists(os.path.join(units_dir(), name + ".service")) or systemctl("stop", name + ".service").returncode == 0


def drop_unit(name):
    """Delete one of this applier's units, its off file and its code. A run in flight is stopped first (stop_run)."""
    if os.path.exists(os.path.join(units_dir(), name + ".timer")):
        systemctl("disable", "--now", name + ".timer")
    account = wall_of(name)
    for ext in (".service", ".timer"):
        p = os.path.join(units_dir(), name + ext)
        if (read(p) or "").startswith(MARK):
            remove(p)
    remove(state_file("off", name))
    if account:
        shutil.rmtree(os.path.join(lib_dir(), "code", account, name), ignore_errors=True)


# ---- apply ----------------------------------------------------------------------------------------------------------------------------------

def decide(cfg, entries, records):
    """-> ({name: {"e", "account", "on", "why"}} to build, {name: why it is refused}, the names whose job is left as it is, the lines to report,
    {key: why} of the entries and records rejected for what they hold, one alert each).

    A job whose entry is bad is left as it is, and a bad entry with no usable name leaves every job the list does not name: it may be that one."""
    machine = cfg["machine"]
    mine = [(i, e) for i, e in enumerate(entries, 1) if e.get("machine") == machine or not fits("machine", e.get("machine"))]
    names = [e.get("name") for _, e in mine]
    jobs, refused, left, report, rejected = {}, {}, set(), [], {}
    for i, e in mine:
        why = refusals(e, cfg)
        name = e["name"] if fits("name", e.get("name")) else "entry %d" % i
        if why:
            left.add(name)
        if names.count(e.get("name")) > 1:
            why = ["the list names it twice"]
        if not why:
            account = account_of(e.get("member") or "", e["board"])
            if account == cfg["owner"]:
                why = ["account %s is refused" % account]
            elif taken(name, cfg):
                why = [taken(name, cfg)]
        if why:
            refused[name] = "; ".join(why)
            # an entry with no usable name is known by what it holds: its place in the list moves
            rejected[name if fits("name", e.get("name")) else "entry-" + entry_hash(e)] = refused[name]
            continue
        jobs[name] = {"e": e, "account": account}
    if not all(fits("name", n) for n in names):
        for name in walled_units() - {n for n in names if isinstance(n, str)}:
            refused[name] = "an entry of the list has no usable name, so no job is removed"
            left.add(name)
    for name in [n for n in left if (records.get(n) or {}).get("archived")]:
        left.discard(name)      # its record ends it, not the entry
        refused.pop(name)
        rejected.pop(name, None)
    walls = {}
    for j in jobs.values():
        walls.setdefault(j["account"], set()).add((j["e"].get("member") or "", j["e"]["board"]))
    for name in [n for n, j in jobs.items() if len(walls[j["account"]]) > 1]:
        refused[name] = rejected[name] = "account %s would be shared by two walls" % jobs.pop(name)["account"]
    for name, j in list(jobs.items()):
        e, record = j["e"], records.get(name)
        if (read(state_file("done", name)) or "").strip() == entry_hash(e) or (record or {}).get("archived"):
            del jobs[name]      # a finished one-off and an archived job have no timer
            continue
        j["on"], j["why"] = False, "no record"
        if record:
            runs, other = differences(e, j["account"], record, machine)
            if other:
                report.append("%s: the record's %s differs from the list; the list's is used" % (name, ", ".join(other)))
            if runs:
                j["why"] = rejected[name] = "the record's %s differs from the list" % ", ".join(runs)
                report.append("%s: %s, so it is off" % (name, j["why"]))
            else:
                j["on"] = row_of(record, machine).get("enabled") is True
                j["why"] = "" if j["on"] else "switched off"
                why = unmet(cfg, e, j["account"]) if j["on"] else ""
                if why:
                    j["on"], j["why"] = False, why
                    rejected[name] = why
                    report.append("%s: %s, so it is off" % (name, why))
    for name, record in records.items():
        if name not in names and any(m.get("machine") == machine and str(m.get("account")).startswith("job-") for m in record.get("machines") or []):
            report.append("%s: a record names a wall account, but the list does not hold the job" % name)
            if not record.get("archived"):      # a finished one-off's record stays behind, on purpose
                rejected[name] = "a record names a wall account, but the list does not hold the job"
    report += ["%s: refused: %s" % kv for kv in sorted(refused.items())]
    return jobs, refused, left, report, rejected


def report_run(cfg, unit, lines, env):
    """A run of UNIT, or what stands for one, given to `sala job alert walled` as the owner, which keeps the record and posts and closes the failure."""
    p = sala(cfg, ["job", "alert", "walled", unit], 90, lines, env)
    for line in (p.stderr or "").splitlines():
        say(line)
    if p.returncode != 0:
        say("%s: the run was not reported: exit %s" % (unit, p.returncode))
    return p


def alert_rejected(cfg, rejected):
    """One failure for each new rejection, as a failed run's, and its success once it is no longer rejected. Its unit is a name of its own, so no run
    of a job closes it. A file under alerted/ means an alert may be open: it holds the reason once stackshot has taken the post, and it goes once stackshot
    has taken the close. Until then each pass makes the call again."""
    folder = os.path.join(state_dir(), "alerted")
    noted = set(os.listdir(folder)) if os.path.isdir(folder) else set()
    for key in sorted(set(rejected) | noted):
        new = key in rejected
        note = state_file("alerted", key)
        if new and read(note):
            continue
        if new:
            write(note, "")   # before the post: a pass that stops half way still closes it
        # 78 (EX_CONFIG): posted at once, with no retry
        env = {"SERVICE_RESULT": "exit-code" if new else "success", "EXIT_CODE": "exited", "EXIT_STATUS": "78" if new else "0"}
        p = report_run(cfg, "sala-wall-refused-%s.service" % key, "refused: %s\n" % rejected[key] if new else "", env)
        if "settled" not in (p.stdout or "").splitlines():
            continue
        if new:
            write(note, rejected[key] + "\n")
        else:
            remove(note)


def apply(cfg, dry=False):
    # read under the lock `remove` holds: a pass that waited for it sees the mark
    if not dry and os.path.lexists(removed_path()):
        raise Stop("the walls were removed (jobwall.py remove): delete %s and install the applier again" % removed_path())
    why = unsafe_programs(cfg)
    if why:
        raise Stop(why)
    fetched = {}
    (entries, stale), records = read_list(cfg, fetched), read_records(cfg)
    jobs, refused, left, report, rejected = decide(cfg, entries, records)
    if stale:
        report.insert(0, "the list's repo was not fetched: the last fetched list is applied, so a later change to it has not taken effect")
    if dry:
        for name, j in sorted(jobs.items()):
            say("%s\t%s\t%s" % (name, j["account"], "on" if j["on"] else "off: " + j["why"]))
        for line in report:
            say(line)
        return 1 if stale else 0
    os.makedirs(state_dir(), exist_ok=True)
    os.chmod(state_dir(), 0o755)
    accounts = {j["account"] for j in jobs.values()}
    had = {a for a in accounts if account_ids(a)}
    ids = ensure_accounts(accounts)
    ensure_records(ids, had)
    write(os.path.join(lib_dir(), "bin", "claude"), "#!/bin/sh\nexec /usr/bin/python3 -I -S /usr/local/lib/sala-jobs/jobwall.py claude \"$@\"\n", 0o755)
    unbuilt = {}
    for name, j in list(jobs.items()):
        try:
            if j["account"] not in ids:
                raise ValueError("account %s was not made" % j["account"])
            j["code"] = ensure_code(cfg, j["e"], j["account"], ids[j["account"]][1], fetched)
            j["runner"] = interpreter(j["e"]["script"], os.path.join(j["code"], j["e"]["script"]))
        except (ValueError, OSError, tarfile.TarError) as e:
            refused[name] = rejected[name] = one_line(e)
            report.append("%s: refused: %s" % (name, refused[name]))
            unbuilt[name] = jobs.pop(name)
    for repo, (_, failed) in sorted(fetched.items()):
        if failed and repo != cfg["list_repo"]:
            stale = True
            report.append("%s was not fetched: the last fetched code is used, so a later change to it has not taken effect" % repo)
    # only a job the list no longer holds (or a finished one-off, or an archived one) loses its units; a refused one keeps its last good ones, switched off.
    # A run of a unit that goes, or moves to another wall, is stopped while its code and its user's place in the rule are still there.
    built = {name: wall_of(name) for name in walled_units()}
    for name in sorted(built):
        if name not in refused and (name not in jobs or jobs[name]["account"] != built[name]) and not stop_run(name):
            jobs.pop(name, None)
            refused[name] = "its run was not stopped, left for a later pass"
            report.append("%s: refused: %s" % (name, refused[name]))
    walls = {}
    for j in jobs.values():
        walls.setdefault(ids[j["account"]][0], []).extend(pairs(j["e"]))
    kept = sorted(set(built) & set(refused))
    for name in kept:   # its user stays in the rule, so a run in flight stays walled: a job left as it is keeps the addresses it was built with
        uid_gid, j = account_ids(built[name]), unbuilt.get(name)
        if uid_gid:
            allow = built_pairs(name, cfg) if name in left else pairs(j["e"]) if j and j["account"] == built[name] else []
            walls.setdefault(uid_gid[0], []).extend(allow)
    walled = load_firewall(walls, cfg)
    if not walled:
        for j in jobs.values():
            j["on"], j["why"] = False, "no firewall rule"

    gone = sorted(set(built) - set(jobs) - set(refused))
    for name in gone:
        drop_unit(name)
        say("%s: removed" % name)
    drop_copies(cfg, entries, left, set(made_accounts()))
    reload, restart = bool(gone), set()
    switch = {name: (j["on"], j["why"]) for name, j in jobs.items()}
    for name in kept:
        record, unit = records.get(name), read(os.path.join(units_dir(), name + ".service")) or ""
        row = row_of(record, cfg["machine"]) or {}
        stays = (walled and row.get("enabled") is True and row.get("account") == built[name] and not record.get("member_left")
                 and (read(state_file("done", name)) or "").strip() != unit_value(unit, "X-Sala-Entry"))
        if not (name in left and stays):      # left as it is: neither switched on nor off
            switch[name] = (False, "refused: " + refused[name])
    for name, (on, why) in sorted(switch.items()):
        off = state_file("off", name)
        if on:
            if remove(off):
                say("%s: switched on" % name)
        elif write(off, why + "\n"):
            say("%s: switched off (%s)" % (name, why))
    for name, j in sorted(jobs.items()):
        service = write(os.path.join(units_dir(), name + ".service"), service_text(j["e"], j["account"], j["code"], j["runner"], model_of(cfg)))
        timer = False
        if j["e"].get("schedule") and j["e"].get("trigger") != "on-demand":
            timer = write(os.path.join(units_dir(), name + ".timer"), timer_text(j["e"], j["account"]))
        elif os.path.exists(os.path.join(units_dir(), name + ".timer")):
            systemctl("disable", "--now", name + ".timer")
            timer = remove(os.path.join(units_dir(), name + ".timer"))
        if service or timer:
            reload = True
            say("%s: units written" % name)
        if timer:
            restart.add(name)
    if reload or restart:
        systemctl("daemon-reload")
    timers = sorted(n for n in switch if os.path.exists(os.path.join(units_dir(), n + ".timer")))
    active = systemctl("is-active", *[n + ".timer" for n in timers]).stdout.split() if timers else []
    for name, state in zip(timers, active + ["unknown"] * len(timers), strict=False):
        on = switch[name][0]
        if not enabled(name):
            systemctl("enable", name + ".timer")
        if on and (state != "active" or name in restart):
            systemctl("restart", name + ".timer")
        elif not on and state == "active":
            systemctl("stop", name + ".timer")
    # a member who left: the off file and the stopped timer keep a new run away, and a run already in flight is stopped too
    for name in sorted(switch):
        if (records.get(name) or {}).get("member_left") and not stop_run(name):
            report.append("%s: its member left and its run was not stopped; the next pass tries again" % name)
    alert_rejected(cfg, rejected)
    write(os.path.join(state_dir(), "status.json"), json.dumps({"jobs": {n: {"account": j["account"], "on": j["on"], "why": j["why"]} for n, j in jobs.items()},
                                                               "report": report}, indent=1, sort_keys=True) + "\n")
    for line in report:
        say(line)
    return 0 if walled and not stale else 1


# ---- guard, after, remove ------------------------------------------------------------------------------------------------------------------

def unit_value(text, key):
    m = re.search(r"^%s=(.*)$" % re.escape(key), text, re.M)
    return m.group(1).strip() if m else ""


def guard(job):
    """The rule is empty at boot and a flush drops it: load it before the job starts, and do not start the job without it."""
    text = read(os.path.join(units_dir(), job + ".service")) or ""
    ids = account_ids(unit_value(text, "X-Sala-Wall")) if text.startswith(MARK) else None
    rules = read(rules_path()) or ""
    if not ids or str(ids[0]) not in rules.split("\n", 1)[0].split()[2:]:
        say("%s: the firewall rule does not cover its account: not started" % job)
        return 1
    p = run(command("NFT", "nft") + ["-f", rules_path()])
    if p.returncode != 0:
        say("%s: the firewall rule was not loaded, not started: %s" % (job, one_line(p.stderr)))
        return 1
    return 0


def after(cfg, job):
    """What a user job's own wrapper, ExecStopPost= and OnFailure= do, for a system unit: the owner's `sala job alert walled` writes the run record and
    keeps the failure's state; this side only does what needs root, the retry's timer and the mark of a finished one-off."""
    unit = job + ".service"
    text = read(os.path.join(units_dir(), unit)) or ""
    if not text.startswith(MARK):
        say("%s is no walled unit" % job)
        return 1
    invocation = os.environ.get("INVOCATION_ID", "")
    lines = ""
    if invocation:
        journal = command("JOURNALCTL", "journalctl")
        run(journal + ["--sync"], 20)
        lines = run(journal + ["-o", "cat", "--no-pager", "-n", str(OUTPUT_LINES), "_SYSTEMD_INVOCATION_ID=" + invocation], 20).stdout
    started = run(command("SYSTEMCTL", "systemctl") + ["show", "--timestamp=unix", "-p", "ExecMainStartTimestamp", "--value", unit], 10).stdout.strip()
    env = {k: os.environ.get(k, "") for k in ("SERVICE_RESULT", "EXIT_CODE", "EXIT_STATUS")}
    env["SALA_WALL_STARTED"] = started.lstrip("@")
    p = report_run(cfg, unit, lines, env)
    if "retry" in (p.stdout or "").splitlines():
        q = run(command("SYSTEMD_RUN", "systemd-run") + ["--quiet", "--collect", "--unit=sala-wall-retry-" + job, "--on-active=" + RETRY_DELAY, "--timer-property=AccuracySec=1s",
                                                        "--", "systemctl", "start", "--no-block", unit], 30)
        if q.returncode != 0:
            say("%s: the retry was not scheduled: %s" % (job, one_line(q.stderr)))
    skipped = any(l.strip().startswith("sala-run-skipped:") for l in lines.splitlines())
    if env["SERVICE_RESULT"] == "success" and unit_value(text, "X-Job-Trigger") == "one-off" and not skipped:
        write(state_file("done", job), unit_value(text, "X-Sala-Entry") + "\n")      # the applier removes its timer, whatever the record says
        p = sala(cfg, ["job", "archive", job])
        if p.returncode != 0:
            say("%s: the one-off ran but its record was not archived: %s" % (job, one_line(p.stderr)))
    return 0


def uninstall():
    if os.path.lexists(os.path.join(units_dir(), APPLIER_TIMER)):   # first, or the next pass builds it all again
        systemctl("disable", "--now", APPLIER_TIMER)
    # whatever installs the applier reads this and leaves it off: a removal holds until someone deletes the file and installs it again
    write(removed_path(), "removed by jobwall.py remove: delete this file to install the applier again\n")
    names = walled_units()
    running = []
    for name in sorted(names):
        if not stop_run(name):     # it keeps its units, code, user and place in the rule, and nothing starts it again
            if os.path.exists(os.path.join(units_dir(), name + ".timer")):
                systemctl("disable", "--now", name + ".timer")
            write(state_file("off", name), "removing: its run was not stopped\n")
            running.append(name)
            continue
        drop_unit(name)
        say("%s: removed" % name)
    if names:
        systemctl("daemon-reload")
    if running:
        say("not removed, run this again: the run of %s was not stopped; the users, code and firewall rule stay" % ", ".join(running))
        return 1
    run(command("NFT", "nft") + ["delete", "table", "inet", TABLE])
    failed = []
    for account in made_accounts():
        if account_ids(account) and run(command("USERDEL", "userdel") + [account]).returncode != 0:
            failed.append(account)
    if failed:
        say("not removed, run this again: accounts %s" % ", ".join(failed))
        return 1
    remove(sysusers_conf())
    shutil.rmtree(os.path.join(lib_dir(), "code"), ignore_errors=True)
    shutil.rmtree(os.path.join(lib_dir(), "bin"), ignore_errors=True)
    shutil.rmtree(state_dir(), ignore_errors=True)
    say("removed: units, accounts, code, state and the firewall rule")
    if os.path.isdir(store_dir()) and os.listdir(store_dir()):
        say("the sign-ins in %s are kept: `signin rm` deletes one" % store_dir())
    return 0


def locked(fn):
    """One applier at a time (the timer and a person's `apply` or `remove`)."""
    path = test_env("SALA_WALL_ROOT") + "/run/sala-jobs.lock"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
    with os.fdopen(fd, "w") as f:
        os.fchmod(fd, 0o600)      # whoever can open it can hold it, and no pass or removal would run
        fcntl.flock(f, fcntl.LOCK_EX)
        return fn()


def main(argv):
    verb, args = (argv[0] if argv else ""), argv[1:]
    if verb == "claude":      # a walled job's own run: its environment is what the job works in, and stays
        return claude(args)
    if os.geteuid() == 0:      # whoever started it, no variable of theirs reaches what root runs
        kept = {k: os.environ[k] for k in UNIT_ENV if k in os.environ}
        os.environ.clear()
        os.environ.update(kept, HOME="/root", LANG="C.UTF-8")
    os.environ["PATH"] = ROOT_PATH
    why = "" if verb == "account" else unsafe(os.path.abspath(__file__))      # `account` only prints a name
    if why:
        say("this applier is not run: %s; nothing was changed" % why)
        return 1
    try:
        if verb == "apply" and args in ([], ["--dry-run"]):
            return apply(load_config(), True) if args else locked(lambda: apply(load_config()))
        if verb == "guard" and len(args) == 1 and fits("name", args[0]):
            return guard(args[0])
        if verb == "after" and len(args) == 1 and fits("name", args[0]):
            return after(load_config(), args[0])
        if verb == "remove" and not args:
            return locked(uninstall)
        if verb == "signin":
            return signin(args)
        if verb == "seed" and args and all(fits("sign_in", a) for a in args):
            return seed(args)
        if verb == "account":
            opts = dict(zip(args[::2], args[1::2], strict=False))
            if "--board" in opts and len(args) % 2 == 0 and set(opts) <= {"--board", "--member"}:
                print(account_of(opts.get("--member", ""), opts["--board"]))
                return 0
    except Stop as e:
        say("%s; nothing was changed" % e)
        return 1
    print("usage: jobwall.py apply [--dry-run] | guard JOB | after JOB | remove | account --board B [--member M] | signin set|list|rm | seed NAME... | claude ...",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
