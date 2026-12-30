#!/usr/bin/env python3
"""lib/unitjob.py — `sala job`: scheduled jobs as systemd units kept in git, and the watcher for the ones that are not (docs/units.md).

Standard library only, no model call anywhere; run as `python3 -I -S unitjob.py <verb> …` by lib/job.sh and lib/watch.sh.

  add NAME --repo R --script PATH --schedule S [--schedule S …] --description TEXT --lane LANE --project PROJECT
           [--runs-with servers|sessions|home] [--note TEXT] [--args TEXT] [--scope user|system] [--checkout DIR] [--off]
  add NAME --repo R --existing [--off] [--checkout DIR]   installs the NAME.service and NAME.timer the repo already holds, writing no unit file
           writes NAME.service and NAME.timer into the repo's unit folder (the repo table, ~/.config/salamander/unit-repos.tsv), links them into the user unit folder,
           daemon-reload, enable --now (--off: enable, and leave the timer off as `off` does); the system scope only prints the root command. Prints what to commit; commits nothing.
           Then writes the job's record on the board server (client.py post job put; --class, --job-board and --runs-as go there): see write_record.
  on NAME [--by WHO] | off NAME [--by WHO]   switch a job on or off: off stops its timer and keeps it stopped across a reboot (a marker file under the state folder's job-off/
                                 and a drop-in beside the timer; never `systemctl disable`, which would delete the link of a linked unit), on starts it again;
                                 every change appends two lines to <state folder>/job-switch.log, `result` "started" before anything is touched and
                                 "done" or "failed" after it: a JSON object with switched_at, switched_by, name, machine, account, enabled, from, to,
                                 result (and caller, the account that came in through sudo or the second user's job socket). `run NAME` starts the service once, from "-", to "run"
  list [--unplaced]   our timers (not shipped by a package): name, repo, schedule, lane, project, runs with (servers, sessions, home or unplaced), in git yes/no, scope, state (on or off);
                                 --unplaced: only the jobs with no valid placement
  set-project NAME PROJECT [--checkout DIR] [--quiet]   write X-Project=PROJECT into the service's git file (replacing one, or after X-Model-Lane=); prints what to commit
  set-runs-with NAME PLACEMENT [--checkout DIR] [--quiet]   write X-Runs-With=PLACEMENT (servers | sessions | home) into the service's git file (replacing one, or after X-Project=); prints what to commit
  set-record NAME|--all [--checkout DIR] [--quiet]   run the job's ExecStart= through the run-record wrapper (lib/jobrun.py), in the service's git file; prints what to commit;
                                 unset-record NAME|--all takes the wrapper out again
  archive NAME                   run by lib/jobrun.py after a one-off's run succeeded: switches its timer off and archives its record
  remove NAME [--checkout DIR]   stop, clear the timer's stamp (systemctl clean), disable, unlink (skipping a link disable already removed), daemon-reload, reset-failed, delete the files from the repo checkout; prints what to commit; drops the job's rows from sala's config tables and removes its record (post job remove; a finished one-off's stays, archived)
  --checkout DIR on set-*, unset-record, set-alert and remove: only DIR's copy is changed or deleted, in a flow-main repo too
  relink NAME                    point every link to a job (.wants and .requires too) at the production checkout once its pull request is deployed
  check [--post] [--quiet]       the gap watcher: our timers with no Description=, no X-Model-Lane=, no X-Project= or not in git; --post opens each gap as one
                                 board item (client.py post job-gap open; stackshot sets its mover to the builder of the repo that owns the
                                 script; deduped by unit + gap code) and, for a gap that is fixed, closes the item (post job-gap clear) and
                                 drops the record

Environment (the tests point these at a temporary tree): SALA_JOB_USER_DIR (~/.config/systemd/user), SALA_JOB_SYSTEM_DIR
(/etc/systemd/system, read only), SALA_JOB_SYSTEMCTL (systemctl), SALA_JOB_ANALYZE (systemd-analyze), SALA_JOB_REPOS
(the repo table: ~/.config/salamander/unit-repos.tsv when the box has one, else the tracked lib/unit-repos.tsv, which lists no repo), SALA_JOB_GITHUB (the GitHub owner/name for a gap whose repo has none; empty = such a gap is not posted), SALA_UNIT_PROJECT_MAP (`from=to` pairs: a unit's X-Project= shown as another project; unset = as written), SALA_JOB_RECORD (`off` = add and remove neither write nor print the job's record), SALA_STATE_DIR, SALA_STACKSHOT_CLIENT / SALA_STACKSHOT_DIR (the client the board call goes through).

The gap logic mirrors web/src/sala_web/schedules.py (`unit_file_state`, the not-git / no-lane / bad-lane / no-project flags; the same packaged rule:
a unit file under /usr/ or /lib/ is a package's and never ours), reading files instead of asking systemd, so a pass costs file reads and
no systemctl call.
"""
import fcntl, functools, getpass, json, os, re, shlex, shutil, socket, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # run with -I -S: the script's folder is not on the path by itself
import jobalert   # the failure alert's two unit lines (lib/jobalert.py)
import jobrun   # the run record's wrapper words in a service's ExecStart= (lib/jobrun.py)
import lanewords   # the lane words (lib/lanewords.py): an X-Model-Lane= still saying max or team is read as subscription-1 or subscription-2

# where a job runs when the fleet moves: with the servers (they go to another box), with the sessions and sala (they stay), or only on the home box;
# kept as X-Runs-With= in the service's [Unit]. A job with no valid value is "unplaced" (a flag in add and list, never an error).
RUNS_WITH = ("servers", "sessions", "home")
CLASSES = ("user", "operations", "server")   # the classes of a job's record (stackshot's registry/jobs.py)
TRIGGERS = ("repeating", "on-demand", "one-off")   # how it starts, the record's words; on-demand: a condition starts it
SIGN_IN_RE = re.compile(r"[a-z0-9][a-z0-9_.-]{0,47}")   # a sign-in's name, as the record takes it
UNPLACED = "unplaced"
LANES = ("subscription-1", "bedrock", "aws-platform", "api", "subscription-2", "subscription-3", "sdk", "none")
# `add --lane L` runs the script as `salamander lane exec L -- …`; none (no model call) and api and sdk (a key read in a shell: lane exec has no environment to hand a job) stay bare
WRAPPED_LANES = tuple(l for l in LANES if l not in ("none", "api", "sdk"))
LANE_EXEC = "%%h/.local/bin/salamander lane exec %s -- "
# a job's project, in the label the web UI's Agents table shows as an agent's name tooltip (sessions.py: scope + "/" + the project's title)
PROJECT_RE = re.compile(r"^[a-z][a-z0-9-]*/[a-z0-9][a-z0-9._-]*$")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
HOME = os.path.expanduser("~")
PACKAGED = ("/usr/", "/lib/")
PACKAGED_DIRS = {"user": ("/usr/lib/systemd/user", "/lib/systemd/user", "/etc/systemd/user"), "system": ("/usr/lib/systemd/system", "/lib/systemd/system")}
ONKEYS = ("OnCalendar", "OnBootSec", "OnStartupSec", "OnActiveSec", "OnUnitActiveSec", "OnUnitInactiveSec")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,59}$")
RENDERED = re.compile(r"^#\s*Rendered by\s+\S+\s+from\s+(\S+\.in)\b")   # stackshot's install.sh header (schedules.py RENDERED)
SENDER = "sala-unit-gaps"
GITHUB_DEFAULT = os.environ.get("SALA_JOB_GITHUB", "").strip()   # the owner/name stackshot's job-gap call takes for a script in no known repo (the * row) and for a row with no github column; empty (the default) = none, and such a gap is not posted
UV_PROBE_TIMEOUT = 60                      # uv_refusal: long enough for a first build of the client's environment
DETAIL_MAX = 600                           # client.py post job-gap open --detail: at most this many characters
MAX_POSTS_PER_PASS = 3
GAP_WORDS = {"no-description": "has no Description= in its [Unit] section", "no-lane": "has no X-Model-Lane= in its [Unit] section",
             "no-project": "has no X-Project= in its [Unit] section",
             "bad-lane": "has an X-Model-Lane= that is none of " + ", ".join(LANES), "not-git": "is not kept in a git repo", "git-differs": "is a copy that differs from its git file"}
USAGE = {
    "add": "usage: sala job add NAME --repo REPO --script PATH --schedule SCHEDULE [--schedule SCHEDULE …] --description \"…\" --lane LANE\n"
           "                    --project PROJECT [--runs-with PLACEMENT] [--note \"…\"] [--args \"…\"] [--scope user|system] [--checkout DIR]\n"
           "                    [--class user|operations|server] [--job-board BOARD] [--runs-as AGENT]\n"
           "                    [--sign-in NAME …] [--trigger repeating|on-demand|one-off] [--off]\n"
           "       sala job add NAME --repo REPO --existing [--off] [--checkout DIR] [--class …] [--job-board BOARD] [--runs-as AGENT] [--sign-in NAME …]\n"
           "  --existing  install the NAME.service and NAME.timer REPO already holds (its links in the user unit folder may exist); they are not rewritten\n"
           "  --off       link and enable the timer but leave it off, as `sala job off` does (user scope); `sala job on NAME` starts it\n"
           "  REPO      %s\n  SCHEDULE  an OnCalendar expression (\"*-*-* 03:00:00 UTC\", \"daily\") or OnXxx=value (\"OnBootSec=5min\", \"OnUnitActiveSec=1h\")\n"
           "  LANE      " + " | ".join(LANES) + "   (the model lane the script runs on; none = no model call; any lane but none, api and sdk runs it as `salamander lane exec LANE -- SCRIPT`, and the run clears the credentials and lane variables the unit set)\n"
           "  PROJECT   scope/project, as an agent's name tooltip on the Agents table shows it (for example team/demo, team/web-app)\n"
           "            (a job with none is flagged `no project` on the Jobs page; kept as X-Project= in the service's [Unit])\n"
           "  --runs-with " + " | ".join(RUNS_WITH) + "   where the job runs when the fleet moves (kept as X-Runs-With=): servers = with the servers, sessions = with the\n"
           "            Claude sessions and sala, home = only on the home box; left out, the job is added and reported unplaced\n"
           "  --class, --job-board, --runs-as, --sign-in, --trigger   for the job's record on the board server: add needs a class; class user needs a board and an agent of it\n"
           "            to run as, operations a board, server neither. --sign-in (repeats): the name of a sign-in the job may use. --trigger one-off: archived after a run succeeds",
    "remove": "usage: sala job remove NAME [--checkout DIR]",
    "relink": "usage: sala job relink NAME",
    "list": "usage: sala job list [--unplaced]",
    "on": "usage: sala job on NAME [--by WHO]\n  starts the job's timer again and keeps it on across a reboot; NAME is a job of `sala job list`; one line is added to the switch log",
    "off": "usage: sala job off NAME [--by WHO]\n  stops the job's timer and keeps it stopped across a reboot (never systemctl disable); NAME is a job of `sala job list`; one line is added to the switch log",
    "check": "usage: sala job check [--post] [--quiet]",
    "set-project": "usage: sala job set-project NAME PROJECT [--checkout DIR] [--quiet]",
    "set-record": "usage: sala job set-record NAME|--all [--checkout DIR] [--quiet]",
    "unset-record": "usage: sala job unset-record NAME|--all [--checkout DIR] [--quiet]",
    "set-runs-with": "usage: sala job set-runs-with NAME PLACEMENT [--checkout DIR] [--quiet]\n  PLACEMENT  " + " | ".join(RUNS_WITH),
}


# ---- settings and small helpers --------------------------------------------------------------------------------------------------

def user_dir():
    return os.environ.get("SALA_JOB_USER_DIR") or os.path.join(HOME, ".config", "systemd", "user")


def system_dir():
    return os.environ.get("SALA_JOB_SYSTEM_DIR") or "/etc/systemd/system"


def state_dir():
    return os.environ.get("SALA_STATE_DIR") or os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(HOME, ".local", "state"), "salamander")


def systemctl_argv(*args):
    return shlex.split(os.environ.get("SALA_JOB_SYSTEMCTL") or "systemctl") + list(args)


def project_map():
    """SALA_UNIT_PROJECT_MAP: space-separated `from=to` pairs; a unit's X-Project= value that equals a `from` is shown (and checked) as its `to`.
    The units are copied byte for byte, so an instance that files these jobs under its own category says so here. A pair with no `=`, or an
    empty side, is ignored; a `from` named twice takes the last. Unset or empty: no mapping. Mirrors web/src/sala_web/schedules.py `project_map`."""
    out = {}
    for pair in (os.environ.get("SALA_UNIT_PROJECT_MAP") or "").split():
        a, eq, b = pair.partition("=")
        if eq and a and b:
            out[a] = b
    return out


def mapped_project(value):
    return project_map().get(value, value)


def say(*a):
    print(*a)


class Skip(Exception):
    """What die raises while SOFT is set: `set-record --all` goes on to the next job and reports why this one was left."""


SOFT = [False]


def die(msg, verb=None, code=2):
    if SOFT[0]:
        raise Skip(msg)
    print("sala job%s: %s" % (" " + verb if verb else "", msg), file=sys.stderr)
    if verb in USAGE and code == 2:
        print(USAGE[verb].replace("%s", repos_phrase()), file=sys.stderr)
    sys.exit(code)


def one_line(s):
    return " ".join(str(s or "").split())


def tilde(p):
    return "~" + p[len(HOME):] if p == HOME or p.startswith(HOME + "/") else p


def read_text(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def run(argv, timeout=20, stdin=None, env=None):
    try:
        return subprocess.run(argv, input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=timeout, env=dict(os.environ if env is None else env, LC_ALL="C", GIT_TERMINAL_PROMPT="0"))
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(argv, 127, "", type(e).__name__)


# ---- the repo table ---------------------------------------------------------------------------------------------------------------

def repos_path():
    """SALA_JOB_REPOS, else ~/.config/salamander/unit-repos.tsv when the box has one, else the tracked lib/unit-repos.tsv (which lists no repo)."""
    p = os.environ.get("SALA_JOB_REPOS")
    if p:
        return p
    mine = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config"), "salamander", "unit-repos.tsv")
    return mine if os.path.isfile(mine) else os.path.join(HERE, "unit-repos.tsv")


def load_repos():
    """{repo: {checkout, user_dir, system_dir, flow, project, builder, note, github}} from the repo table (repos_path()); '-' is None."""
    path = repos_path()
    out = {}
    for line in read_text(path).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        f = (line.split("\t") + [""] * 9)[:9]
        f = [None if x.strip() in ("", "-") else x.strip() for x in f]
        co = os.path.realpath(os.path.expanduser(f[1])) if f[1] else None
        out[f[0]] = {"checkout": co, "user_dir": f[2], "system_dir": f[3], "flow": f[4] or "pr", "project": f[5], "builder": f[6], "note": f[7] or "",
                "github": f[8] or GITHUB_DEFAULT}
    return out


def repos_phrase():
    try:
        return " | ".join(r for r in load_repos() if r != "*") or "(none: the repo table %s lists no repo; add one line to ~/.config/salamander/unit-repos.tsv)" % tilde(repos_path())
    except Exception:
        return "a repo of the repo table (~/.config/salamander/unit-repos.tsv)"


def git_root(path):
    """The directory above path that holds a .git (a directory, or a file for a worktree), else None. File reads only."""
    d = path if os.path.isdir(path) else os.path.dirname(path)
    while d and d != "/":
        if os.path.exists(os.path.join(d, ".git")):
            return d
        d = os.path.dirname(d)
    return None


def checkout_of_root(root, repos):
    """The repo name whose production checkout is root, or whose worktree root is (its .git file names a gitdir under the checkout)."""
    if not root:
        return None
    root = os.path.realpath(root)
    for name, r in repos.items():
        if r["checkout"] and r["checkout"] == root:
            return name
    g = os.path.join(root, ".git")
    if os.path.isfile(g):
        m = re.match(r"gitdir:\s*(\S.*?)\s*$", read_text(g).strip())
        if m:
            gd = os.path.realpath(m.group(1))
            for name, r in repos.items():
                if r["checkout"] and gd.startswith(r["checkout"] + "/.git/"):
                    return name
    return None


def repo_of(path, repos):
    return checkout_of_root(git_root(os.path.realpath(path)), repos)


def is_packaged(real):
    return real.startswith(PACKAGED)


# ---- unit files ---------------------------------------------------------------------------------------------------------------------

def unit_sections(text):
    """{section: [(key, value)]} of a unit file (schedules.py unit_sections)."""
    sections, cur = {}, None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line[0] in "#;":
            continue
        m = re.match(r"^\[([^\]]+)\]$", line)
        if m:
            cur = m.group(1)
            sections.setdefault(cur, [])
        elif cur is not None and "=" in line:
            k, _, v = line.partition("=")
            sections[cur].append((k.strip(), v.strip()))
    return sections


def last_value(sections, section, key):
    found = None
    for k, v in sections.get(section, []):
        if k == key:
            found = v
    return found


def schedule_of(timer_text):
    return [f"{k}={v}" for k, v in unit_sections(timer_text).get("Timer", []) if k in ONKEYS and v]


LANE_WRAPPER = re.compile(r"^\s*(?:\S*/)?salamander\s+lane\s+exec\s+\S+\s+--(?:\s+|$)")


def find_script(service_text, repos):
    """The script a service runs: its ExecStart's first existing file that lies in a known repo, else in any git repo, else the first
    outside the system directories (schedules.py pick_script). A path is a token or a %h/~ path anywhere in the line (bash -c '…')."""
    cands = []
    for k, v in unit_sections(service_text).get("Service", []):
        if k != "ExecStart":
            continue
        v = jobrun.WRAPPED.sub("", v, count=1)   # the run record's wrapper is not the job's script either
        v = LANE_WRAPPER.sub("", v.lstrip("-@:+!"), count=1)   # `salamander lane exec LANE --` is the launcher, not the job's script
        try:
            toks = shlex.split(v)
        except ValueError:
            toks = v.split()
        toks += re.findall(r"(?:%h|~)?/[\w./+-]+", v)
        for t in toks:
            t = t.replace("%h", HOME)
            t = os.path.expanduser(t) if t.startswith("~/") else t
            if t.startswith("/") and os.path.isfile(t):
                cands.append(os.path.realpath(t))
    for pred in (lambda p: repo_of(p, repos), lambda p: git_root(p), lambda p: not p.startswith(("/usr/", "/bin/", "/sbin/", "/lib/", "/etc/", "/opt/", "/snap/"))):
        for p in cands:
            if pred(p):
                return p
    return None


def _twin_search(path, name, roots):
    """(label, the tracked file, identical) for a regular file and the tracked file of the same name in one of `roots` ([(label, dir)]):
    an identical one if any, else the first that differs, else (None, None, False). One `git ls-files` per root."""
    data, differing = None, None
    for label, co in roots:
        if not co or not os.path.isdir(co):
            continue
        p = run(["git", "-C", co, "ls-files", "-z", "--", ":(glob)**/" + name], 8)
        if p.returncode != 0:
            continue
        for rel in [x for x in p.stdout.split("\0") if x]:
            if data is None:
                try:
                    with open(path, "rb") as f:
                        data = f.read()
                except OSError:
                    return None, None, False
            try:
                with open(os.path.join(co, rel), "rb") as f:
                    if f.read() == data:
                        return label, os.path.join(co, rel), True
            except OSError:
                continue
            differing = differing or (label, os.path.join(co, rel), False)
    return differing or (None, None, False)


def _stamp(p):
    try:
        st = os.stat(p)
        return "%d:%d" % (st.st_mtime_ns, st.st_size)
    except OSError:
        return ""


def tracked_twin(path, name, repos, script):
    """(label, tracked file, identical) as _twin_search, over the table's checkouts and the script's own repo (the web page's roots:
    schedules.py known_roots). An identical hit is remembered in unit-gaps.twin (the installed file's and the repo file's mtime and
    size), so the 2-minute pass starts no git process for a file that has not changed; a miss or a difference is searched again (it is
    a gap, and rare)."""
    roots = [(rn, r["checkout"]) for rn, r in repos.items() if r["checkout"]]
    sroot = git_root(script) if script else None
    if sroot and os.path.realpath(sroot) not in [os.path.realpath(c) for _, c in roots]:
        roots.append((sroot, sroot))
    cache = os.path.join(state_dir(), "unit-gaps.twin")
    rows = {}
    for line in read_text(cache).splitlines():
        f = line.split("\t")
        if len(f) == 5:
            rows[f[0]] = f[1:]
    hit = rows.get(path)
    if hit and hit[0] == _stamp(path) and hit[1] in [l for l, _ in roots] and _stamp(hit[2]) == hit[3] != "":
        return hit[1], hit[2], True
    label, rfile, same = _twin_search(path, name, roots)
    if label and same:
        rows[path] = [_stamp(path), label, rfile, _stamp(rfile)]
        try:
            os.makedirs(state_dir(), exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix="unit-gaps.twin.", dir=state_dir())
            with os.fdopen(fd, "w") as f:
                f.write("".join("%s\t%s\n" % (k, "\t".join(v)) for k, v in sorted(rows.items())))
            os.replace(tmp, cache)
        except OSError:
            pass
    return label, rfile, same


def in_git(path, repos, script):
    """(ok, why not, repo, gap code): a symlink whose target lies in a git repo, a stackshot-rendered file whose template exists, or a
    regular file byte-identical to a tracked file of the same name in a known repo (schedules.py unit_file_state: a copy that differs
    from its git file is `git-differs`, a file with no git source `not-git`)."""
    real = os.path.realpath(path)
    base, where = os.path.basename(path), tilde(os.path.dirname(path))
    if os.path.islink(path):
        if git_root(real):
            return True, "", repo_of(real, repos), ""
        return False, "%s links to %s, which is not in a git repo" % (base, tilde(real)), None, "not-git"
    m = RENDERED.match(read_text(real).lstrip("\ufeff").split("\n", 1)[0])
    if m:
        roots = [r["checkout"] for r in repos.values() if r["checkout"]] + ([git_root(script)] if script and git_root(script) else [])
        if any(os.path.isfile(os.path.join(rt, m.group(1))) for rt in roots):
            return True, "", None, ""
    label, rfile, same = tracked_twin(real, base, repos, script)
    if label and same:
        return True, "", label if label in repos else None, ""
    if label:
        return False, "%s (%s) is a copy that differs from %s in git" % (base, where, tilde(rfile)), None, "git-differs"
    return False, "%s is a plain file (%s), not a symlink into a git repo and not a copy of a git file" % (base, where), None, "not-git"


def walled(stext):
    """Whether a service's text is a walled job's: the unit the root applier wrote (lib/jobwall.py)."""
    return bool(last_value(unit_sections(stext), "Unit", "X-Sala-Wall"))


def walled_unit(unit):
    return walled(read_text(os.path.join(system_dir(), unit)))


def wall_off(name):
    """Whether the applier has a walled job switched off (SALA_WALL_STATE_DIR: where it keeps that)."""
    return os.path.lexists(os.path.join(os.environ.get("SALA_WALL_STATE_DIR") or "/var/lib/sala-jobs", "off", name))


def scan(repos):
    """Our timers: [{scope, timer, service, timer_path, service_path, text, ...}] from the two unit folders. A timer whose file (or its
    service's) resolves under /usr/ or /lib/ is a package's and left out; a timer with no readable service unit is left out."""
    rows = []
    for scope, d in (("user", user_dir()), ("system", system_dir())):
        try:
            names = sorted(e for e in os.listdir(d) if e.endswith(".timer") and "@" not in e)
        except OSError:
            continue
        for tname in names:
            tp = os.path.join(d, tname)
            if not os.path.exists(tp) or is_packaged(os.path.realpath(tp)):
                continue
            ttext = read_text(tp)
            sname = last_value(unit_sections(ttext), "Timer", "Unit") or tname[:-6] + ".service"
            sp = os.path.join(d, sname)
            if not os.path.exists(sp):
                if any(os.path.exists(os.path.join(pd, sname)) for pd in PACKAGED_DIRS[scope]):
                    continue
                continue
            if is_packaged(os.path.realpath(sp)):
                continue
            stext = read_text(sp)
            sec = unit_sections(stext)
            script = find_script(stext, repos)
            rows.append({"scope": scope, "timer": tname, "service": sname, "timer_path": tp, "service_path": sp, "ttext": ttext, "stext": stext,
                         "description": (last_value(sec, "Unit", "Description") or "").strip(), "lane": lanewords.norm_lane((last_value(sec, "Unit", "X-Model-Lane") or "").strip().lower()),
                         "project": mapped_project((last_value(sec, "Unit", "X-Project") or "").strip()),
                         "runs_with": (last_value(sec, "Unit", "X-Runs-With") or "").strip().lower(),
                         "schedule": schedule_of(ttext), "script": script})
    return rows


def owner_of(row, repos):
    """(repo name, repo record) of the repo that holds the unit's script; else the repo that holds the unit file; else the * row."""
    for p in (row["script"], os.path.realpath(row["service_path"])):
        name = repo_of(p, repos) if p else None
        if name:
            return name, repos[name]
    return "*", repos.get("*") or {"project": None, "builder": None, "note": "", "github": GITHUB_DEFAULT}


def gaps_of(row, repos):
    out = []
    if not row["description"]:
        out.append(("no-description", "%s %s" % (row["service"], GAP_WORDS["no-description"])))
    if not row["lane"]:
        out.append(("no-lane", "%s %s" % (row["service"], GAP_WORDS["no-lane"])))
    elif row["lane"] not in LANES:
        out.append(("bad-lane", "%s: X-Model-Lane=%s is none of %s" % (row["service"], row["lane"], ", ".join(LANES))))
    if not row["project"]:
        out.append(("no-project", "%s %s" % (row["service"], GAP_WORDS["no-project"])))
    bad = [(w, c) for ok, w, _, c in (in_git(row["service_path"], repos, row["script"]), in_git(row["timer_path"], repos, row["script"])) if not ok]
    for code in ("git-differs", "not-git"):   # one gap per code, the files' sentences together
        why = [w for w, c in bad if c == code]
        if why:
            out.append((code, "; ".join(why)))
    return out


def find_gaps(repos):
    found = []
    for row in scan(repos):
        if walled(row["stext"]):   # written from the approved list, not from a repo's unit files
            continue
        repo, rec = owner_of(row, repos)
        for code, text in gaps_of(row, repos):
            found.append({"unit": row["timer"], "scope": row["scope"], "code": code, "text": text, "repo": repo, "builder": rec["builder"],
                          "project": rec["project"], "github": rec["github"], "script": row["script"], "path": row["timer_path"]})
    return found


# ---- check: the watcher -------------------------------------------------------------------------------------------------------------

def stackshot_client_in(d):
    """The client under stackshot's checkout <d>: stackshot/fleet/client.py, or client.py in the root of a checkout from before the
    package (stackshot leaves a forwarder there until Sun Nov 22nd 2026; lib/stackshot-path.sh is the shell side of this)."""
    new = os.path.join(d, "stackshot", "fleet", "client.py")
    old = os.path.join(d, "client.py")
    return old if os.path.isfile(old) and not os.path.isfile(new) else new

def client_path():
    if os.environ.get("SALA_STACKSHOT_CLIENT"):   # a setting that names the file wins over the probe
        return os.environ["SALA_STACKSHOT_CLIENT"]
    d = os.environ.get("SALA_STACKSHOT_DIR")   # unset: ~/stackshot; set empty: this box has no stackshot (question-board.py)
    if d is None:
        d = os.path.join(HOME, "stackshot")
    return stackshot_client_in(d) if d else ""


def gap_fix(g):
    """The fix for a gap, in words: what to edit or run (a system-scope unit gets root commands, which sala never runs)."""
    svc = g["unit"][:-6] + ".service"
    fix = {"no-description": "add a `Description=<what it does>` line to [Unit] of %s" % svc,
           "no-lane": "add `X-Model-Lane=<lane>` to [Unit] of %s (one of: %s)" % (svc, ", ".join(LANES)),
           "bad-lane": "set `X-Model-Lane=` in [Unit] of %s to one of: %s" % (svc, ", ".join(LANES)),
           "no-project": "run `sala job set-project %s <scope/project>` (an agent's name tooltip on the Agents table shows the scope/project, e.g. team/demo), or add `X-Project=<scope/project>` to [Unit] of %s" % (g["unit"][:-6], svc),
           "not-git": "keep %s and %s in the repo's unit folder and link them into the unit folder (`sala job add` does it for a new job)" % (svc, g["unit"]),
           "git-differs": "make the git file the source (commit the change, or link the unit file to it): `ln -sf <the git file> <the unit file>`, then `systemctl --user daemon-reload`"}[g["code"]]
    if g["scope"] == "system":   # /etc/systemd/system is root's: root commands for a person to run, never run by sala
        root = "sala never runs these; run them as root"
        reload_ = "`sudo systemctl daemon-reload`"
        after = (", then %s; when the unit file is a copy of the git file, re-install it first with "
                 "`sudo install -m 0644 <the git file> /etc/systemd/system/` (%s)" % (reload_, root))
        link = "`sudo systemctl link <the git file>` (or `sudo ln -sf <the git file> <the unit file>`), then %s (%s)" % (reload_, root)
        fix = {"no-description": "edit the git file of %s: add a `Description=<what it does>` line to [Unit]%s" % (svc, after),
               "no-lane": "edit the git file of %s: add `X-Model-Lane=<lane>` to [Unit] (one of: %s)%s" % (svc, ", ".join(LANES), after),
               "bad-lane": "edit the git file of %s: set `X-Model-Lane=` in [Unit] to one of: %s%s" % (svc, ", ".join(LANES), after),
               "no-project": "edit the git file of %s: add `X-Project=<scope/project>` to [Unit] (e.g. team/demo)%s" % (svc, after),
               "not-git": "keep %s and %s in the repo's unit folder (`sala job add --scope system` prints the root line for a new job), then link them: %s" % (svc, g["unit"], link),
               "git-differs": "make the git file the source (commit the change), then link the unit file to it: %s" % link}[g["code"]]
    return fix


def cut(t, n):
    return t if len(t) <= n else t[:n - 3].rstrip() + "..."


def gap_detail(g):
    """The --detail of `post job-gap open`: one line of at most DETAIL_MAX characters. The gap, the files, then the fix; when it is too long the
    head is cut and the fix stays (a fix longer than the limit by itself is cut at its end)."""
    fix = one_line("Fix: %s. Rule: docs/units.md of salamander." % gap_fix(g))
    head = one_line("%s. Timer file %s (%s scope); script %s; owner repo %s." %
                    (g["text"], tilde(g["path"]), g["scope"], tilde(g["script"]) if g["script"] else "not found", g["repo"] if g["repo"] != "*" else "none known"))
    room = DETAIL_MAX - len(fix) - 1
    if room >= 40:
        return cut(head, room) + " " + fix
    return cut(fix, DETAIL_MAX)


@functools.lru_cache(maxsize=None)
def uv_refusal(uv, root):
    """"" when uv runs <root>'s project with the database driver, else why not. Asked before the call, since a failed call cannot be told from a refusal and
    must not be sent twice. It also builds or updates the environment, on its own timeout rather than the call's."""
    p = run([uv, "run", "--quiet", "--frozen", "--project", root, "--extra", "server", "python", "-c", "import psycopg"], UV_PROBE_TIMEOUT)
    return "" if p.returncode == 0 else one_line(p.stderr.strip().split("\n")[-1])[:200] or "exit %d" % p.returncode


def client_argv():
    """The words that start stackshot's client. In a stackshot checkout it runs in that checkout's uv project, which holds the database driver it reads the
    registry with (the plain python3 has none). uv: SALA_STACKSHOT_UV, else PATH, else ~/.local/bin/uv (a systemd unit's PATH has no ~/.local/bin). A client
    outside a checkout, a box with no uv, or a project uv cannot run, runs as it is."""
    c = client_path()
    if not c:
        return None
    root = os.path.dirname(c)
    if c.endswith("/stackshot/fleet/client.py"):
        root = os.path.dirname(os.path.dirname(root))
    local_uv = os.path.join(HOME, ".local", "bin", "uv")
    uv = os.environ.get("SALA_STACKSHOT_UV") or shutil.which("uv") or (local_uv if os.path.isfile(local_uv) else "")
    if uv and os.path.isfile(os.path.join(root, "pyproject.toml")):
        why = uv_refusal(uv, root)
        if not why:
            return [uv, "run", "--quiet", "--frozen", "--project", root, "--extra", "server", "python", c]
        print("sala: uv cannot run the project at %s, so stackshot's client runs under python3: %s" % (root, why), file=sys.stderr)
    return [c] if os.access(c, os.X_OK) else [sys.executable, c]


def client_has_job_gap():
    """False for a stackshot client.py from before the job-gap call (the file does not name it): the pass then does nothing."""
    return "job-gap" in read_text(client_path())


def board_open(g):
    """The one call that gives a gap to the board: `client.py post job-gap open <timer> <code> --repo <owner/name> --detail <text> --sender sala-unit-gaps
    [--project <page>]` (docs/stackshot-contracts.md, interface 26). One open item per timer + code; a repeat prints the same id; the mover is the
    builder of the project that owns the repo, set by stackshot. --project is the repo's project page (the table's project column): the client reads it
    only to pick the board that holds the project; a repo with no project page sends none (the call goes to the machine's own board, as before).
    Returns (exit code, item id, stderr)."""
    argv = client_argv()
    if not argv or not os.path.isfile(client_path()):
        return 127, "", ""
    project = (g.get("project") or "").strip()
    p = run(argv + ["post", "job-gap", "open", g["unit"], g["code"], "--repo", g["github"], "--detail", gap_detail(g), "--sender", SENDER]
            + (["--project", project] if project else []), 20)
    out = p.stdout.strip().splitlines()
    return p.returncode, (out[0].strip() if out else ""), p.stderr.strip()


def board_close(key):
    """A fixed gap: `client.py post job-gap clear <timer> <code> --sender sala-unit-gaps` closes its item (none open: says so, exit 0).
    Returns (exit code, stderr)."""
    argv = client_argv()
    if not argv or not os.path.isfile(client_path()):
        return 127, ""
    unit, _, code = key.partition("|")
    p = run(argv + ["post", "job-gap", "clear", unit, code, "--sender", SENDER], 20)
    return p.returncode, p.stderr.strip()


def state_file():
    return os.path.join(state_dir(), "unit-gaps.tsv")


def read_state():
    out = {}
    for line in read_text(state_file()).splitlines():
        f = line.split("\t")
        if len(f) >= 3 and f[0]:
            out[f[0]] = (f[1], f[2], f[3] if len(f) > 3 else "")   # builder, time, item id ("" = a record of the message era: no item to close)
    return out


def write_state(st):
    os.makedirs(state_dir(), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="unit-gaps.tsv.", dir=state_dir())
    with os.fdopen(fd, "w") as f:
        for k, (b, t, i) in sorted(st.items()):
            f.write("%s\t%s\t%s\t%s\n" % (k, b, t, i))
    os.replace(tmp, state_file())


def cmd_check(args):
    post, quiet = "--post" in args, "--quiet" in args
    bad = [a for a in args if a not in ("--post", "--quiet")]
    if bad:
        die("unknown argument %s" % bad[0], "check")
    repos = load_repos()
    gaps = find_gaps(repos)
    if not post:
        for g in gaps:
            say("%s\t%s\t%s\t%s\t%s" % (g["unit"], g["code"], g["builder"] or "-", g["text"], g["github"] or "-"))
        if not gaps and not quiet:
            say("no gaps: every timer of ours has a Description=, an X-Model-Lane=, an X-Project= and a place in git")
        return 1 if gaps else 0
    os.makedirs(state_dir(), exist_ok=True)
    lock = open(os.path.join(state_dir(), "unit-gaps.lock"), "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0   # another pass is running
    st = read_state()
    now = {"%s|%s" % (g["unit"], g["code"]): g for g in gaps}
    have_client = bool(client_path()) and os.path.isfile(client_path())
    if (now or st) and not have_client:
        if not quiet:
            say("no stackshot client.py on this box (SALA_STACKSHOT_CLIENT, SALA_STACKSHOT_DIR): %d gap(s) not posted" % len(now))
        return 0
    if (now or st) and not client_has_job_gap():
        say("this stackshot client.py has no job-gap call (an old client): %d gap(s) not posted, %d record(s) kept" % (len(now), len(st)))
        return 0
    unposted = [k for k, g in now.items() if not g["github"]]
    if unposted:   # no GitHub owner/name for the gap's repo: stackshot's job-gap call needs one
        if not quiet:
            say("%d gap(s) not posted: no GitHub owner/name for their repo (set the github column in the repo table %s, or SALA_JOB_GITHUB in the sala config)" % (len(unposted), tilde(repos_path())))
    posted, closed, changed, down = 0, 0, False, False
    for key in sorted(st):
        if key in now:
            continue
        if closed >= MAX_POSTS_PER_PASS:
            break
        rc, err = board_close(key)
        if rc != 0:
            say("could not close %s (client exit %s%s): the record stays, tried again at the next pass" % (key.replace("|", " "), rc, ": " + one_line(err)[:200] if err else ""))
            down = True   # a board that does not answer costs one call a pass, not one per gap
            break
        del st[key]
        closed += 1
        changed = True
        say("closed %s (the gap is fixed)" % key.replace("|", " "))
    for key, g in sorted(now.items()):
        if down:
            break
        if not g["github"]:
            continue
        if key in st and st[key][2]:
            continue   # open on the board (a record without an item id is one of the message era: opened again, once)
        if posted >= MAX_POSTS_PER_PASS:
            break
        rc, item, err = board_open(g)
        if rc != 0:
            say("could not open %s on the board (client exit %s%s): tried again at the next pass" % (key.replace("|", " "), rc, ": " + one_line(err)[:200] if err else ""))
            break
        st[key] = (g["builder"] or "-", str(int(time.time())), item or "-")
        posted += 1
        changed = True
        say("opened %s %s on the board as %s (repo %s)" % (g["unit"], g["code"], item or "?", g["github"]))
    if changed:
        write_state(st)
    return 0


# ---- list -------------------------------------------------------------------------------------------------------------------------------

def placement_of(row):
    """The placement a list row shows: servers, sessions or home as written in X-Runs-With=, else `unplaced` (no line, or a value that is none of the three)."""
    return row["runs_with"] if row["runs_with"] in RUNS_WITH else UNPLACED


def cmd_list(args):
    bad = [a for a in args if a != "--unplaced"]
    if bad:
        die("unknown argument %s" % bad[0], "list")
    only_unplaced = "--unplaced" in args
    repos = load_repos()
    rows = []
    for row in scan(repos):
        placed = placement_of(row)
        if only_unplaced and placed != UNPLACED:
            continue
        states = [in_git(row["service_path"], repos, row["script"]), in_git(row["timer_path"], repos, row["script"])]
        repo = next((r for _, _, r, _ in states if r), None) or (repo_of(row["script"], repos) if row["script"] else None)
        git_ok = all(ok for ok, _, _, _ in states)
        name, in_wall = row["timer"][:-6], walled(row["stext"])
        rows.append((name, repo or "-", "; ".join(row["schedule"]) or "-", row["lane"] or "-", row["project"] or "-", placed, "-" if in_wall else "yes" if git_ok else "no", row["scope"],
                     "off" if (wall_off(name) if in_wall else row["scope"] == "user" and is_off(name)) else "on"))
    head = ("NAME", "REPO", "SCHEDULE", "LANE", "PROJECT", "RUNS WITH", "IN GIT", "SCOPE", "STATE")
    w = [max(len(str(x[i])) for x in rows + [head]) for i in range(len(head))]
    for r in [head] + rows:
        say("  ".join(str(c).ljust(w[i]) for i, c in enumerate(r)).rstrip())
    return 0


# ---- on / off ---------------------------------------------------------------------------------------------------------------------------
# A job is OFF when its marker file <state folder>/job-off/NAME exists. `off` writes the marker, puts a drop-in beside the timer
# (~/.config/systemd/user/NAME.timer.d/sala-job-off.conf: ConditionPathExists=!MARKER) so that a boot does not start the timer while the marker
# is there, and stops the timer. It never runs `systemctl disable`: on a linked unit that deletes the link (docs/units.md). `on` removes the marker and
# the drop-in (and the timer.d folder if that leaves it empty), reloads systemd so it forgets the drop-in, then starts the timer.

OFF_DROPIN = "sala-job-off.conf"
SWITCH_LOG = "job-switch.log"
WHO_MAX = 80


def off_dir():
    return os.path.join(state_dir(), "job-off")


def off_marker(name):
    return os.path.join(off_dir(), name)


def is_off(name):
    return os.path.lexists(off_marker(name))


def dropin_dir(name):
    return os.path.join(user_dir(), name + ".timer.d")


def clean_who(text):
    """One printable line of at most WHO_MAX characters, with no tab in it (the log's separator)."""
    out = "".join(c if c.isprintable() and c != "\t" else " " for c in str(text or ""))
    return " ".join(out.split())[:WHO_MAX]


def session_name():
    """The calling session's name: its id (SALA_SESSION_ID) looked up in the registry (<state folder>/sessions.json); "a session" when the registry
    does not know the id (an id is no name, so it is not written); empty when no session calls."""
    sid = (os.environ.get("SALA_SESSION_ID") or "").strip()
    if not sid:
        return ""
    try:
        import json
        rows = json.loads(read_text(os.path.join(state_dir(), "sessions.json"))).get("sessions") or {}
        name = (rows.get(sid) or {}).get("name") if isinstance(rows, dict) else None
    except (ValueError, AttributeError):
        name = None
    return clean_who(name) or "a session"


def switch_who(by):
    """--by WHO (the web gives the signed-in owner), else the calling session's name, else the signed-in user of the shell."""
    who = clean_who(by) or session_name()
    if who:
        return who
    try:
        import getpass
        return clean_who(getpass.getuser()) or "unknown"
    except Exception:
        return "unknown"


def log_switch(who, name, was, now, result):
    """One JSON object a line. `from` / `to` are on | off; a run is `from` "-", `to` "run", on a job that is enabled. `result` is "started",
    written before the job is touched (so a change cut off by a signal still has its line), then "done" or "failed". `enabled` follows `to` only
    on "done"."""
    try:
        account = getpass.getuser()
    except Exception:
        account = "unknown"
    sudo = os.environ.get("SUDO_USER")     # who is claimed is `switched_by`; this is the account sudo (or job_door.py's socket) saw
    line = json.dumps({"switched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "switched_by": who, "name": name, "machine": socket.gethostname(),
                       "account": account, "enabled": (now if result == "done" else was) != "off", "from": was, "to": now,
                       "result": result, **({"caller": sudo} if sudo else {})}, ensure_ascii=False) + "\n"
    os.makedirs(state_dir(), exist_ok=True)
    fd = os.open(os.path.join(state_dir(), SWITCH_LOG), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, line.encode("utf-8"))   # one write: lines of two callers never mix
    finally:
        os.close(fd)


def log_failed(who, name, was, now):
    """The "failed" line, just before `die`. A log that can no longer be written must not replace die's words with a traceback; the
    "started" line stands."""
    try:
        log_switch(who, name, was, now, "failed")
    except OSError:
        pass


def write_marker(name, who):
    os.makedirs(off_dir(), exist_ok=True)
    tmp = off_marker(name) + ".tmp%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("%s\t%s\n" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), who))
    os.replace(tmp, off_marker(name))


def dropin_text(name):
    return ("# Written by `sala job off`: while this file exists, the timer is not started (a reboot keeps the job off). `sala job on` removes it.\n"
            "[Unit]\nConditionPathExists=!%s\n" % off_marker(name).replace("%", "%%"))


def write_dropin(name):
    d = dropin_dir(name)
    path = os.path.join(d, OFF_DROPIN)
    want = dropin_text(name)
    if read_text(path) == want:
        return False
    os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(want)
    os.replace(tmp, path)
    return True


def remove_dropin(name):
    """Remove the drop-in `off` wrote and its folder when that leaves it empty; a folder holding anything else stays."""
    d = dropin_dir(name)
    try:
        os.unlink(os.path.join(d, OFF_DROPIN))
    except OSError:
        pass
    try:
        os.rmdir(d)
    except OSError:
        pass


def cmd_switch(args, to):
    verb = "on" if to == "on" else "off"
    pos, o = parse_flags(args, {"--by": ("by", 0)}, verb)
    if len(pos) != 1:
        die("give the job's name", verb)
    name = pos[0]
    if not NAME_RE.match(name):
        die("%r is not a job name" % name, verb)
    row = next((r for r in scan(load_repos()) if r["timer"] == name + ".timer"), None)   # sala job's own list: ours, not a package's
    if row is None:
        die("no job %r in `sala job list`: sala job switches only the jobs it lists" % name, verb, 1)
    if walled(row["stext"]):
        return switch_walled(name, to, switch_who(o.get("by")), verb)
    if row["scope"] != "user":
        die("%s is a system-scope job: sala never uses root; switch it yourself, as root" % name, verb, 1)
    was = "off" if is_off(name) else "on"
    if was == to:
        say("%s is already %s" % (name, to))
        return 0
    who = switch_who(o.get("by"))
    log_switch(who, name, was, to, "started")
    if to == "off":
        write_marker(name, who)
        write_dropin(name)
        ctl("daemon-reload")
        r = ctl("stop", name + ".timer")
        if r.returncode != 0:
            try:
                os.unlink(off_marker(name))   # not stopped: the job is still on
            except OSError:
                pass
            log_failed(who, name, was, to)
            die("could not stop %s.timer: %s" % (name, one_line(r.stderr)[:200]), verb, 1)
    else:
        try:
            os.unlink(off_marker(name))
        except OSError:
            pass
        remove_dropin(name)
        r = ctl("daemon-reload")
        if r.returncode == 0:
            r = ctl("start", name + ".timer")
        if r.returncode != 0:
            write_marker(name, who)   # not started: the job is still off
            write_dropin(name)
            ctl("daemon-reload")
            log_failed(who, name, was, to)
            die("could not start %s.timer: %s" % (name, one_line(r.stderr)[:200]), verb, 1)
    log_switch(who, name, was, to, "done")
    say("%s switched %s (was %s)" % (name, to, was))
    return 0


def switch_walled(name, to, who, verb):
    """A walled job is switched in its record on the board server: the root applier reads it and starts or stops the timer. There is no
    "already on" here: the off file says what the applier did last, not what the record says."""
    argv = record_client()
    if argv is None:
        die("%s is a walled job: its switch is written to its record on the board server, and records are off or there is no client here" % name, verb, 1)
    was = "off" if wall_off(name) else "on"
    call = ["post", "job", "put", name, "--machine", this_host(), "--enabled", "yes" if to == "on" else "no"]
    log_switch(who, name, was, to, "started")
    p = record_call(argv, call + ["--switched-by", who])
    if p.returncode != 0 and "switched_by" in p.stderr:   # the server takes a member's or an agent's name only
        p = record_call(argv, call)
    if p.returncode != 0:
        log_failed(who, name, was, to)
        die("the record of %s was not written: %s" % (name, one_line(p.stderr or p.stdout)[:300] or "exit %s" % p.returncode), verb, 1)
    log_switch(who, name, was, to, "done")
    say("%s: its record says %s; the applier applies it within two minutes" % (name, to))
    return 0


def cmd_run(args):
    """Start the job's service once, now. Refused for an off job and for one a start condition holds back (a standby copy must not run)."""
    pos, o = parse_flags(args, {"--by": ("by", 0)}, "run")
    if len(pos) != 1:
        die("give the job's name", "run")
    name = pos[0]
    if not NAME_RE.match(name):
        die("%r is not a job name" % name, "run")
    row = next((r for r in scan(load_repos()) if r["timer"] == name + ".timer"), None)
    if row is None:
        die("no job %r in `sala job list`: sala job runs only the jobs it lists" % name, "run", 1)
    if row["scope"] != "user":
        die("%s is a system-scope job: sala never uses root; run it yourself, as root" % name, "run", 1)
    if is_off(name):
        die("%s is off: switch it on first" % name, "run", 1)
    shown = ctl("show", name + ".timer", "--property=ConditionResult,ConditionTimestamp,ActiveState")
    if shown.returncode != 0:
        die("could not read %s.timer: %s" % (name, one_line(shown.stderr)[:200]), "run", 1)
    state = dict(line.split("=", 1) for line in shown.stdout.splitlines() if "=" in line)
    if state.get("ConditionResult") == "no" and state.get("ConditionTimestamp") and state.get("ActiveState") != "active":
        die("%s is on standby here (a start condition holds it back): it is not run" % name, "run", 1)
    who = switch_who(o.get("by"))
    log_switch(who, name, "-", "run", "started")
    r = ctl("start", "--no-block", row["service"])
    if r.returncode != 0:
        log_failed(who, name, "-", "run")
        die("could not start %s: %s" % (row["service"], one_line(r.stderr)[:200]), "run", 1)
    log_switch(who, name, "-", "run", "done")
    say("%s asked to run now" % name)
    return 0


def cmd_on(args):
    return cmd_switch(args, "on")


def cmd_off(args):
    return cmd_switch(args, "off")


# ---- the job's record on the board server ------------------------------------------------------------------------------------------

def this_host():
    return socket.gethostname().split(".")[0].lower()   # as client.py names the machine of a new record


def job_config():
    """The client config of the job commands' own sign-in ("" when this box has none). Its folder holds that sign-in's client.token and client.url.
    Only the record calls of `job add` and `job remove` use it."""
    path = os.path.join(HOME, ".config", "stackshot", "jobs", "stackshot.toml")
    return path if os.path.isfile(path) else ""


def record_command(call):
    """The command a person runs to make the call <call> (the words after client.py) later, with the sign-in record_call uses: a session's pass is taken off."""
    before = ["-u", "STACKSHOT_CLIENT_PASS"] if os.environ.get("STACKSHOT_CLIENT_PASS") else []
    if job_config():
        before.append("STACKSHOT_CONFIG=" + job_config())
    return shlex.join((["env", *before] if before else []) + ["python3", client_path()] + call)


def record_client():
    """The words that start the client for a record call, or None: records are off (SALA_JOB_RECORD=off), or this box has no client (said when one is configured)."""
    if os.environ.get("SALA_JOB_RECORD") == "off" or not client_path():
        return None
    if not os.path.isfile(client_path()):
        say("note: no stackshot client.py on this box (%s): the job's record was left as it is" % tilde(client_path()))
        return None
    return client_argv()


def record_call(argv, call):
    env = {k: v for k, v in os.environ.items() if k != "STACKSHOT_CLIENT_PASS"}
    if job_config():
        env["STACKSHOT_CONFIG"] = job_config()
    return run(argv + call, 30, env=env)


def record_failed(p, verb, call, hint=""):
    why = one_line(p.stderr or p.stdout)[:400] or "exit %s" % p.returncode
    say("note: the job's record was not %s: %s" % ("written" if verb == "put" else "removed", why))
    say("  the unit is not affected. %s it later with%s:" % ("Write" if verb == "put" else "Remove", hint))
    say("  " + record_command(call))


def records_on():
    """Whether this box writes job records: not switched off, and it has a client."""
    return os.environ.get("SALA_JOB_RECORD") != "off" and os.path.isfile(client_path())


def write_record(call):
    """`post job put NAME …` after the units are made. Best effort: a failure is said, with the command, and changes no exit status."""
    argv = record_client()
    if argv is None:
        return
    p = record_call(argv, call)
    if p.returncode == 0:
        for line in p.stdout.splitlines():
            say("job record: " + line)
        return
    record_failed(p, "put", call)


def remove_record(name):
    """This machine's row of the job's record goes; where it is the only one, the server refuses that and the record itself is removed."""
    argv = record_client()
    if argv is None:
        return
    call = ["post", "job", "remove", name, "--machine", this_host()]
    p = record_call(argv, call)
    hint = ""
    if p.returncode != 0 and "only machine" in p.stderr:
        call = call[:4]
        p = record_call(argv, call)
    elif p.returncode != 0:
        hint = " (if the answer is that this is the job's only machine, leave --machine out)"
    if p.returncode != 0:
        record_failed(p, "remove", call, hint)
        return
    for line in p.stdout.splitlines():
        say("job record: " + line)


def done_marker(name):
    """There once a one-off's run succeeded: its record is archived and stays when the job is removed."""
    return os.path.join(state_dir(), "job-done", name)


def archive_record(name):
    """`post job put NAME --archived yes`; a failure is said, with the command. -> whether nothing failed."""
    argv = record_client()
    if argv is None:
        return True
    call = ["post", "job", "put", name, "--archived", "yes"]
    p = record_call(argv, call)
    if p.returncode != 0:
        say("note: the job's record was not archived: %s" % (one_line(p.stderr or p.stdout)[:400] or "exit %s" % p.returncode))
        say("  archive it later with:")
        say("  " + record_command(call))
        return False
    say("job record: archived %s" % name)
    return True


def cmd_archive(args):
    """Run by lib/jobrun.py after a one-off's run succeeded (not by hand): the timer is switched off, so it does not run again, and the record archived."""
    pos, _ = parse_flags(args, {}, "archive")
    if len(pos) != 1 or not NAME_RE.match(pos[0]):
        die("give the job's name", "archive")
    name = pos[0]
    cmd_switch([name, "--by", "one-off finished"], "off")   # dies if the timer stays on: a job that may run again is not archived
    os.makedirs(os.path.dirname(done_marker(name)), exist_ok=True)
    open(done_marker(name), "w").close()
    return 0 if archive_record(name) else 1


# ---- add / remove / relink --------------------------------------------------------------------------------------------------------

def parse_flags(args, spec, verb):
    """spec: {flag: (key, repeatable)}, repeatable None = a flag with no value (True when given); returns (positional, {key: value or [values]})."""
    pos, opts, i = [], {}, 0
    while i < len(args):
        a = args[i]
        if a.startswith("--"):
            flag, eq, val = a.partition("=")
            if flag not in spec:
                die("unknown option %s" % flag, verb)
            key, rep = spec[flag]
            if rep is None:
                if eq:
                    die("%s takes no value" % flag, verb)
                opts[key] = True
                i += 1
                continue
            if not eq:
                i += 1
                if i >= len(args):
                    die("%s needs a value" % flag, verb)
                val = args[i]
            if rep:
                opts.setdefault(key, []).append(val)
            else:
                opts[key] = val
        else:
            pos.append(a)
        i += 1
    return pos, opts


def valid_schedule(s):
    """→ (line 'OnX=value', error). A bare expression is an OnCalendar one; 'OnBootSec=5min' is taken as written."""
    s = s.strip()
    m = re.match(r"^(On\w+)=(.+)$", s)
    key, val = (m.group(1), m.group(2).strip()) if m else ("OnCalendar", s)
    if key not in ONKEYS:
        return None, "%s is not a timer key sala job takes (%s)" % (key, ", ".join(ONKEYS))
    if not val or "\n" in val:
        return None, "empty or multi-line schedule"
    an = shlex.split(os.environ.get("SALA_JOB_ANALYZE") or "systemd-analyze")
    if run(an + ["--version"], 5).returncode == 0:   # validated when systemd-analyze is on the box; otherwise taken as written
        p = run(an + (["calendar", val] if key == "OnCalendar" else ["timespan", val]), 8)
        if p.returncode != 0:
            return None, "systemd does not accept %s=%s (%s)" % (key, val, one_line(p.stderr or p.stdout)[:120])
    return "%s=%s" % (key, val), None


def exec_line(script, args_text):
    p = script.replace(HOME + "/", "%h/", 1) if script.startswith(HOME + "/") else script
    if os.access(script, os.X_OK):
        base = p
    elif script.endswith(".py"):
        base = "%h/.local/bin/uv run --script " + p   # Python goes through uv
    elif script.endswith(".sh"):
        base = "/bin/bash " + p
    else:
        return None
    return base + ((" " + args_text) if args_text else "")


def folder_of(rec, name, scope):
    d = rec["user_dir"] if scope == "user" else rec["system_dir"]
    return d.replace("{name}", name) if d else None


def checkout_for(rec, repo, opts, verb):
    ck = opts.get("checkout")
    if ck:
        ck = os.path.realpath(os.path.expanduser(ck))
        if not os.path.exists(os.path.join(ck, ".git")):
            die("--checkout %s is not a git checkout" % ck, verb)
        return ck
    if rec["flow"] == "pr":
        prod = rec["checkout"]
        die("%s takes changes by branch and pull request, and nobody edits its production checkout (%s): make a worktree and pass it as --checkout\n"
            "  git -C %s fetch origin && git -C %s worktree add ../%s-<topic> -b <topic> origin/main" % (repo, tilde(prod or ""), prod, prod, repo), verb)
    if not rec["checkout"] or not os.path.exists(os.path.join(rec["checkout"], ".git")):
        die("the %s checkout %s is not there" % (repo, tilde(rec["checkout"] or "")), verb)
    return rec["checkout"]


def copy_in(real, ck):
    """The file in checkout ck that stands for the repo file real (a linked unit's target, in whatever checkout of the repo it is in)."""
    return os.path.join(ck, os.path.relpath(real, git_root(real)))


def git_steps(ck, rec, repo, paths, message, name):
    rels = [os.path.relpath(p, ck) for p in paths]
    q = shlex.quote
    say("git status in %s:" % tilde(ck))
    st = run(["git", "-C", ck, "status", "--short", "--"] + rels, 10)
    for l in (st.stdout.splitlines() or ["  (git status printed nothing)"]):
        say("  " + l)
    say("to commit (nothing is committed or pushed here):")
    say("  git -C %s add -- %s" % (q(ck), " ".join(q(r) for r in rels)))
    say("  git -C %s commit -m %s" % (q(ck), q(message)))
    if rec["flow"] == "main":
        say("  git -C %s pull --rebase --autostash && git -C %s push   # %s commits straight to main" % (q(ck), q(ck), repo))
    else:
        say("  git -C %s push -u origin HEAD" % q(ck))
        say("  (cd %s && gh pr create --fill)   # %s goes by branch and pull request; the releaser merges it" % (q(ck), repo))
    if rec["note"]:
        say("note: " + rec["note"].replace("NAME", name))


def link_force(target, link):
    tmp = link + ".tmp.%d" % os.getpid()
    os.symlink(target, tmp)
    os.replace(tmp, link)


def ctl(*args):
    return run(systemctl_argv("--user", *args), 30)


def record_flags(o):
    """The record's flags that only `add`'s command line knows."""
    out = []
    for flag, key in (("--class", "class"), ("--job-board", "job_board"), ("--runs-as", "runs_as")):
        if o.get(key):
            out += [flag, o[key]]
    for s in o.get("sign_in", []):
        out += ["--sign-in", s]
    return out


def clear_done(name):
    try:
        os.unlink(done_marker(name))   # a name used again is a new job
    except FileNotFoundError:
        pass


def install_user(name, paths, off, call):
    """Link the unit files into the user unit folder (a link that is there stays), daemon-reload, enable --now, then write the record.
    `off`: enable without starting, and keep the timer off the way `sala job off` does (marker, drop-in, stop). -> 0, or 1 with the failed step said."""
    os.makedirs(user_dir(), exist_ok=True)
    links = []
    for p in paths:
        link = os.path.join(user_dir(), os.path.basename(p))
        if not os.path.lexists(link):
            os.symlink(p, link)
        links.append(link)
    say("linked %s" % ", ".join(tilde(l) for l in links))
    timer = name + ".timer"
    steps = (("daemon-reload",), ("enable", "--now", timer))
    log = None
    if off:
        who = switch_who(None)
        if not is_off(name):
            log = (who, name, "on", "off")
            log_switch(*log, "started")
            write_marker(name, who)
        write_dropin(name)
        steps = (("daemon-reload",), ("enable", timer), ("stop", timer))
    for step in steps:
        r = ctl(*step)
        if r.returncode != 0:
            if log:
                log_failed(*log)
            print("sala job add: `systemctl --user %s` failed (exit %s): %s" % (" ".join(step), r.returncode, one_line(r.stderr)[:300]), file=sys.stderr)
            say("the files and links stay; fix the cause and run the failed step, or undo with `sala job remove %s`" % name)
            write_record(call)
            return 1
    if log:
        log_switch(*log, "done")
    say("enabled %s and left it off (user scope): `sala job on %s` starts it" % (timer, name) if off else "enabled and started %s (user scope)" % timer)
    write_record(call)
    return 0


def add_existing(name, repo, rec, o):
    """Install the unit files the repo already holds. Nothing in the repo is written, so a flow-pr repo needs no worktree."""
    for key in ("script", "schedule", "description", "lane", "project", "runs_with", "note", "args", "trigger"):
        if key in o:
            die("--existing takes the job from its unit files: leave --%s out" % key.replace("_", "-"), "add")
    folder = folder_of(rec, name, "user")
    if not folder:
        die("repo %s has no unit folder: %s" % (repo, rec["note"] or "none in the repo table (%s)" % tilde(repos_path())), "add", 1)
    ck = checkout_for(dict(rec, flow="main"), repo, o, "add")
    paths = [os.path.join(ck, folder, name + e) for e in (".service", ".timer")]
    for p in paths:
        if not os.path.isfile(p):
            die("--existing: %s is not there (leave the flag out to write the job's unit files)" % tilde(p), "add", 1)
        n = os.path.basename(p)
        link = os.path.join(user_dir(), n)
        for other in [link, os.path.join(system_dir(), n)] + [os.path.join(d, n) for d in PACKAGED_DIRS["user"] + PACKAGED_DIRS["system"]]:
            if os.path.lexists(other) and not (other == link and os.path.islink(link) and os.path.realpath(link) == os.path.realpath(p)):
                die("the name %r is taken: %s exists and is not a link to %s" % (name, tilde(other), tilde(p)), "add", 1)
    call = ["post", "job", "put", name, "--machine", this_host()]
    if o.get("class"):   # a job with no record yet: the whole of it, from the unit files. Without, only this machine is added to the record it has
        service, timer = (read_text(p) for p in paths)
        unit = unit_sections(service)
        script = find_script(service, load_repos())
        call += ["--trigger", "one-off" if last_value(unit, "Unit", "X-Job-Trigger") == "one-off" else "repeating"]
        for flag, value in (("--description", last_value(unit, "Unit", "Description")), ("--lane", last_value(unit, "Unit", "X-Model-Lane")),
                            ("--project", last_value(unit, "Unit", "X-Project")), ("--repo", rec["checkout"] or ck), ("--script", script), ("--scope", "user")):
            if value:
                call += [flag, value]
        for line in schedule_of(timer):
            call += ["--schedule", line]
    call += record_flags(o) + ["--archived", "no"]
    off = o.get("off") or is_off(name)
    clear_done(name)
    note_tpl = jobalert.template_note(user_dir())
    if note_tpl:
        say(note_tpl)
    return install_user(name, paths, off, call)


def cmd_add(args):
    spec = {"--repo": ("repo", 0), "--script": ("script", 0), "--schedule": ("schedule", 1), "--description": ("description", 0), "--lane": ("lane", 0),
            "--project": ("project", 0), "--runs-with": ("runs_with", 0), "--note": ("note", 0), "--args": ("args", 0), "--scope": ("scope", 0), "--checkout": ("checkout", 0),
            "--class": ("class", 0), "--job-board": ("job_board", 0), "--runs-as": ("runs_as", 0), "--sign-in": ("sign_in", 1), "--trigger": ("trigger", 0), "--existing": ("existing", None), "--off": ("off", None)}
    pos, o = parse_flags(args, spec, "add")
    if len(pos) != 1:
        die("give the job a name (one word, lowercase)", "add")
    name = pos[0]
    repos = load_repos()
    scope = o.get("scope", "user")
    if scope not in ("user", "system"):
        die("--scope is user or system", "add")
    if not NAME_RE.match(name):
        die("name %r: lowercase letters, digits, - _ . only, starting with a letter or digit, at most 60 characters" % name, "add")
    existing, off = o.get("existing"), o.get("off")
    if (existing or off) and scope != "user":
        die("--existing and --off are for user-scope jobs: sala never uses root", "add")
    for key in ("repo",) if existing else ("repo", "script", "schedule", "description", "lane", "project"):
        if not o.get(key):
            die("--%s is required" % key, "add")
    repo = o["repo"]
    if repo not in repos or repo == "*":
        die("unknown repo %r (known: %s)" % (repo, repos_phrase()), "add")
    rec = repos[repo]
    if "class" in o and o["class"] not in CLASSES:
        die("--class %r is none of: %s" % (o["class"], ", ".join(CLASSES)), "add")
    trigger = o.get("trigger", "repeating")
    if trigger not in TRIGGERS:
        die("--trigger %r is none of: %s" % (trigger, ", ".join(TRIGGERS)), "add")
    sign_ins = o.get("sign_in", [])
    if not all(SIGN_IN_RE.fullmatch(s) for s in sign_ins):   # the refused text is not repeated: it may be a secret pasted by mistake
        die("--sign-in takes the NAME of a sign-in, never its value: lower-case letters, digits, . _ -, at most 48", "add")
    if records_on():   # before any file is written: the server would refuse the record, and the job would run with none
        cls = o.get("class")
        if not cls and not existing:
            die("--class is required (%s): every job has a record on the board server" % " | ".join(CLASSES), "add")
        if cls not in (None, "server") and not o.get("job_board"):
            die("a job of class %s needs --job-board" % cls, "add")
        if cls == "user" and not o.get("runs_as"):
            die("a job of class user needs --runs-as, an agent of its board", "add")
    if existing:
        return add_existing(name, repo, rec, o)
    desc = o["description"].strip()
    if not desc or "\n" in desc or "\r" in desc or len(desc) > 200:
        die("--description is one line of 1 to 200 characters (it is the job's line on the Jobs page)", "add")
    o["lane"] = lanewords.norm_lane(o["lane"])   # max and team are accepted: the unit is written with the lane's current code
    if o["lane"] not in LANES:
        die("--lane %r is none of: %s (max and team are read as subscription-1 and subscription-2)" % (o["lane"], ", ".join(LANES)), "add")
    if not PROJECT_RE.match(o["project"]) or len(o["project"]) > 80:
        die("--project %r is not scope/project (lower case, as an agent's name tooltip on the Agents table shows it: for example team/demo, team/web-app)" % o["project"], "add")
    runs_with = o["runs_with"].strip().lower() if "runs_with" in o else None
    if runs_with is not None and runs_with not in RUNS_WITH:
        die("--runs-with %r is none of: %s" % (o["runs_with"], ", ".join(RUNS_WITH)), "add")
    note = o.get("note", "").strip()
    if "--note" in args and (not note or "\n" in note or len(note) > 300):
        die("--note is one line of at most 300 characters (leave the flag out for none)", "add")
    script = os.path.realpath(os.path.expanduser(o["script"]))
    if not os.path.isfile(script):
        die("--script %s does not exist" % o["script"], "add")
    args_text = o.get("args", "").strip()
    if "\n" in args_text:
        die("--args is one line", "add")
    ex = exec_line(script, args_text)
    if ex is None:
        die("--script %s is not executable and is neither .py nor .sh: chmod +x it" % tilde(script), "add")
    if o["lane"] in WRAPPED_LANES:
        ex = LANE_EXEC % o["lane"] + ex   # the run goes through the lane's login (salamander lane exec), not bare
    if scope == "user":   # a system unit has no user home: %h is /root there, so the wrapper's path would not exist (docs/units.md, "The run record")
        ex = jobrun.RECORD_PREFIX + ex   # every run leaves one line in the job's record (lib/jobrun.py; `sala job unset-record NAME` takes it out)
    sched = []
    for s in o["schedule"]:
        line, err = valid_schedule(s)
        if err:
            die("--schedule: " + err, "add")
        sched.append(line)
    folder = folder_of(rec, name, scope)
    if not folder:
        why = rec["note"] if rec["user_dir"] is None and scope == "user" else "it has no %s-scope unit folder in the repo table (%s)" % (scope, tilde(repos_path()))
        die("repo %s has no convention sala writes units into: %s" % (repo, why), "add", 1)
    ck = checkout_for(rec, repo, o, "add")
    target = os.path.join(ck, folder)
    names = (name + ".service", name + ".timer")
    taken = [p for n in names for p in [os.path.join(target, n), os.path.join(user_dir(), n), os.path.join(system_dir(), n)] +
             [os.path.join(d, n) for d in PACKAGED_DIRS["user"] + PACKAGED_DIRS["system"]] if os.path.lexists(p)]
    if taken:
        hint = " (the repo already holds the job's unit files: `--existing` installs them)" if all(os.path.isfile(os.path.join(target, n)) for n in names) else ""
        die("the name %r is taken: %s exists%s" % (name, tilde(taken[0]), hint), "add", 1)
    service = ["[Unit]", "Description=" + desc, "X-Model-Lane=" + o["lane"], "X-Project=" + o["project"]] + (["X-Runs-With=" + runs_with] if runs_with else []) + (["X-Model-Note=" + note] if note else []) + (["X-Job-Trigger=one-off"] if trigger == "one-off" else []) + \
              ["", "[Service]", "Type=oneshot", "ExecStart=" + ex, ""]
    timer = ["[Unit]", "Description=%s (timer)" % desc, "", "[Timer]"] + sched + \
            (["Persistent=true"] if any(s.startswith("OnCalendar=") for s in sched) else []) + ["Unit=%s.service" % name, "", "[Install]", "WantedBy=timers.target", ""]
    service = jobalert.with_alert_lines(service)   # OnFailure= and ExecStopPost=: a failed run reaches stackshot, the next success closes it (docs/units.md)
    os.makedirs(target, exist_ok=True)
    clear_done(name)
    written = []
    for n, lines in zip(names, (service, timer), strict=False):
        p = os.path.join(target, n)
        with open(p, "x", encoding="utf-8") as f:
            f.write("\n".join(lines))
        written.append(p)
    say("wrote %s" % ", ".join(tilde(p) for p in written))
    if not runs_with:
        say("note: %s is unplaced: no --runs-with (%s); place it with `sala job set-runs-with %s <%s>`" % (name, " | ".join(RUNS_WITH), name, "|".join(RUNS_WITH)))
    note_tpl = jobalert.template_note(user_dir() if scope == "user" else system_dir())
    if note_tpl:
        say(note_tpl)
    if not any(re.search(r"\b\d{1,2}:\d{2}\b.*\b[A-Za-z]+/[A-Za-z_]+\b", s) for s in sched if s.startswith("OnCalendar=")) and any(s.startswith("OnCalendar=") for s in sched):
        say("note: an OnCalendar time with no zone runs on the box clock; add a zone name after the time (for example UTC) to pin it to that zone")
    call = ["post", "job", "put", name, "--trigger", trigger, "--description", desc, "--lane", o["lane"], "--project", o["project"]]
    for line in sched:
        call += ["--schedule", line]
    call += ["--repo", rec["checkout"] or ck, "--script", script] + (["--args", args_text] if args_text else []) + ["--scope", scope]
    call += record_flags(o) + ["--archived", "no"]   # a name whose record was archived is a live job again
    if scope == "system":
        say("no run record: " + SYSTEM_RECORD_WHY)
        if trigger == "one-off":
            say("note: a system-scope one-off is not archived by itself: once it has run, `client.py post job put %s --archived yes`" % name)
        say("system scope: sala never uses root. Run this yourself, as root, in the web UI's Shell, to install it:")
        say("  sudo install -m 0644 %s /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now %s.timer" %
            (" ".join(shlex.quote(p) for p in written), name))
        if os.environ.get("SALA_JOB_RECORD") != "off" and client_path():
            say("its record on the board server is not written either. Once it is installed, write it with:")
            say("  " + record_command(call))
    else:
        rc = install_user(name, written, off, call)
    git_steps(ck, rec, repo, written, "%s: %s (sala job add)" % (name, desc), name)
    return 0 if scope == "system" else rc


def drop_job_rows(name):
    """Take the job's rows out of this machine's tables in sala's config folder: the lines whose key is exactly the job (a pattern that covers more stays)."""
    base = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config"), "salamander")
    plain = (name, name + ".timer")
    for table, keys in (("job-boards.tsv", plain), ("job-descriptions.ko.tsv", plain), ("job-groups.tsv", plain), ("job-flow.tsv", plain + (name + ".service",)), ("job-safety.tsv", plain)):
        path = os.path.realpath(os.path.join(base, table))
        tmp = None
        try:
            with open(path, encoding="utf-8", newline="") as f:
                lines = f.readlines()
            kept = [ln for ln in lines if ln.lstrip("\ufeff").split("\t")[0].strip() not in keys]
            if len(kept) == len(lines):
                continue
            if lines[0].startswith("\ufeff") and kept and not kept[0].startswith("\ufeff"):
                kept[0] = "\ufeff" + kept[0]
            fd, tmp = tempfile.mkstemp(prefix=table + ".", dir=os.path.dirname(path))
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
                f.writelines(kept)
            shutil.copymode(path, tmp)
            os.replace(tmp, path)
            say("dropped %d row(s) of %s from %s" % (len(lines) - len(kept), name, tilde(path)))
        except FileNotFoundError:
            pass
        except (OSError, UnicodeError) as e:
            say("note: %s not changed (%s): take the rows of %s out by hand" % (tilde(path), one_line(str(e))[:200], name))
        finally:
            if tmp and os.path.exists(tmp):
                os.unlink(tmp)


def cmd_remove(args):
    pos, o = parse_flags(args, {"--checkout": ("checkout", 0)}, "remove")
    if len(pos) != 1:
        die("give the job's name", "remove")
    name = pos[0]
    repos = load_repos()
    scope = "user" if os.path.lexists(os.path.join(user_dir(), name + ".timer")) else "system" if os.path.lexists(os.path.join(system_dir(), name + ".timer")) else None
    if scope is None:
        die("no job %r: no %s.timer in %s or %s" % (name, name, tilde(user_dir()), system_dir()), "remove", 1)
    base = user_dir() if scope == "user" else system_dir()
    files = [os.path.join(base, name + e) for e in (".service", ".timer")]
    files = [f for f in files if os.path.lexists(f)]
    if any(is_packaged(os.path.realpath(f)) for f in files):
        die("%s is a package's unit, not ours: sala job never removes it" % name, "remove", 1)
    if scope == "system" and walled_unit(name + ".service"):
        die("%s is a walled job: it comes from the approved list, and the applier removes it once it is out of that list" % name, "remove", 1)
    # where the repo copies are, and the checkout they go from
    repo_files, ck_repo = [], None
    for f in files:
        real = os.path.realpath(f)
        r = repo_of(real, repos) if os.path.islink(f) else None
        if r:
            ck_repo = r
            repo_files.append(real)
    if scope == "system":   # the root-installed files are plain copies: the repo's own are looked for by name in each repo's system folder
        for rn, rr in repos.items():
            if rr["checkout"] and rr["system_dir"]:
                found = [os.path.join(rr["checkout"], rr["system_dir"], os.path.basename(f)) for f in files]
                found = [p for p in found if os.path.isfile(p)]
                if found:
                    ck_repo, repo_files = rn, found
                    break
    if repo_files:
        rec = repos[ck_repo]
        prod = rec["checkout"]
        if rec["flow"] == "pr" and not o.get("checkout"):
            die("%s goes by branch and pull request: pass the worktree as --checkout (the copy there is deleted, not the production one)" % ck_repo, "remove")
        ck = checkout_for(rec, ck_repo, o, "remove")
        if rec["flow"] == "pr" and ck == prod:
            die("--checkout is the production checkout of %s; use a worktree" % ck_repo, "remove")
        where = [copy_in(p, ck) for p in repo_files] if o.get("checkout") else list(repo_files)
        if o.get("checkout") and not any(os.path.lexists(p) for p in where):   # before anything is disabled or unlinked
            die("%s is not in %s (the checkout is not on a branch that has the job)" % (tilde(where[0]), tilde(ck)), "remove", 1)
    if scope == "user":
        stopped = ctl("stop", name + ".timer").returncode == 0
        # systemd's own stamp of a Persistent= timer goes while the unit is still known (disable takes a linked unit away)
        r = ctl("clean", "--what=state", name + ".timer")
        if r.returncode != 0:
            say("note: systemctl --user clean --what=state %s.timer said: %s" % (name, one_line(r.stderr)[:200]))
        # a stopped linked timer is unloaded by now: `disable --now` would fail on it, so --now only if the stop did not take
        how = ["disable"] if stopped else ["disable", "--now"]
        r = ctl(*how, name + ".timer")
        if r.returncode != 0:
            say("note: systemctl --user %s %s.timer said: %s" % (" ".join(how), name, one_line(r.stderr)[:200]))
        else:
            say("disabled and stopped %s.timer" % name)
    if scope == "user":
        # `systemctl disable` removes the link of a linked unit file itself (real systemd does, for the .timer sala add linked): look before each unlink
        for f in files:
            if os.path.lexists(f):
                os.unlink(f)
                say("unlinked %s" % tilde(f))
            else:
                say("%s was already removed by systemctl disable" % tilde(f))
        for left in (os.path.join(dropin_dir(name), OFF_DROPIN), off_marker(name), os.path.join(state_dir(), "failed", name + ".service")):   # per-job state
            if os.path.lexists(left):
                os.unlink(left)
        try:
            os.rmdir(dropin_dir(name))
        except OSError:
            pass
        ctl("daemon-reload")
        # a timer that failed to start (or was left loaded as failed) would otherwise stay in `systemctl --user` once its file is gone; its errors do not matter
        ctl("reset-failed", name + ".timer", name + ".service")
    else:
        say("system scope: sala never uses root. Run this yourself, as root, in the web UI's Shell:")
        say("  sudo systemctl disable --now %s.timer && sudo rm %s && sudo systemctl daemon-reload" % (name, " ".join(shlex.quote(f) for f in files)))
    drop_job_rows(name)   # whatever --checkout says: the job is off this machine, and a second `remove` finds no job to drop them for
    if scope == "system":
        say("note: this machine's config rows for %s are already gone; a system job keeps running until that command is run" % name)
        if os.environ.get("SALA_JOB_RECORD") != "off" and client_path():
            say("its record on the board server is kept. Once the job is gone, remove it with (leave --machine out if this is its only machine):")
            say("  " + record_command(["post", "job", "remove", name, "--machine", this_host()]))
    elif os.path.lexists(done_marker(name)):
        if archive_record(name):   # a finished one-off keeps its record; a write that failed after the run is made now
            os.unlink(done_marker(name))
    else:
        remove_record(name)
    if not repo_files:
        say("no copy in a known repo was linked from there: nothing to delete from git")
        return 0
    gone = []
    for p in where:
        if os.path.lexists(p):
            os.unlink(p)
            gone.append(p)
            say("deleted %s" % tilde(p))
    if gone:
        git_steps(ck, rec, ck_repo, gone, "%s: remove the job (sala job remove)" % name, name)
    return 0


def links_to_unit(rel):
    """Every symlink to the unit file at repo path rel, in any checkout: its own, an alias, and the ones `systemctl enable` put in another
    unit's .wants/.requires/.upholds. The link's own text decides, so one into a removed worktree counts and a mask (/dev/null) does not."""
    top = user_dir()
    dirs = [top] + sorted(os.path.join(top, d) for d in os.listdir(top) if d.endswith((".wants", ".requires", ".upholds")))
    for d in dirs:
        for n in sorted(os.listdir(d) if os.path.isdir(d) else []):
            p = os.path.join(d, n)
            if os.path.islink(p) and os.readlink(p).endswith(os.sep + rel):
                yield p


def cmd_relink(args):
    pos, _ = parse_flags(args, {}, "relink")
    if len(pos) != 1:
        die("give the job's name", "relink")
    name = pos[0]
    repos = load_repos()
    done = 0
    for e in (".service", ".timer"):
        link = os.path.join(user_dir(), name + e)
        if not os.path.islink(link):
            die("%s is not a link (nothing to relink)" % tilde(link), "relink", 1)
        real = os.path.realpath(link)
        root = git_root(real)
        repo = checkout_of_root(root, repos)
        if not repo:
            die("%s links into no known repo" % tilde(link), "relink", 1)
        prod = repos[repo]["checkout"]
        rel = os.path.relpath(real, os.path.realpath(root))
        new = os.path.join(prod, rel)
        if os.path.realpath(root) == prod:
            say("%s already links into the production checkout" % tilde(link))
        elif not os.path.isfile(new) or read_text(new) != read_text(real):
            die("%s is not in the production checkout %s yet, or differs: wait for the release to deploy" % (os.path.relpath(real, root), tilde(prod)), "relink", 1)
        for other in list(links_to_unit(rel)):
            if os.path.realpath(other) != os.path.realpath(new):
                link_force(new, other)
                say("relinked %s -> %s" % (tilde(other), tilde(new)))
                done += 1
    if done:
        r = ctl("daemon-reload")
        say("daemon-reload %s" % ("done" if r.returncode == 0 else "failed: " + one_line(r.stderr)[:200]))
    return 0


def with_unit_key(text, key, value, after):
    """The service text with `<key>=<value>` in [Unit]: the line replaced where there is one, else added after the last line of the first of the `after`
    prefixes that is there, else just before the blank lines that close [Unit]. Everything else is kept byte for byte.
    None when the text has no [Unit] section."""
    lines = text.split("\n")
    start = next((i for i, l in enumerate(lines) if l.strip() == "[Unit]"), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if lines[i].strip().startswith("[")), len(lines))
    new = "%s=%s" % (key, value)
    for i in range(start + 1, end):
        if lines[i].strip().startswith(key + "="):
            lines[i] = new
            return "\n".join(lines)
    at = end
    for k in after:
        hit = [i for i in range(start + 1, end) if lines[i].strip().startswith(k)]
        if hit:
            at = hit[-1] + 1
            break
    else:   # none of them: just before the blank lines that close [Unit]
        while at > start + 1 and not lines[at - 1].strip():
            at -= 1
    lines.insert(at, new)
    return "\n".join(lines)


def with_project(text, project):
    """The service text with `X-Project=<project>` in [Unit]: replaced where there is one, else added after X-Model-Lane= (or Description=)."""
    return with_unit_key(text, "X-Project", project, ("X-Model-Lane=", "Description="))


def with_runs_with(text, placement):
    """The service text with `X-Runs-With=<placement>` in [Unit]: replaced where there is one, else added after X-Project= (or X-Model-Lane=, or Description=)."""
    return with_unit_key(text, "X-Runs-With", placement, ("X-Project=", "X-Model-Lane=", "Description="))


SYSTEM_RECORD_WHY = "a system-scope unit gets no run-record wrapper (its %h is /root, where lib/jobrun.py is not)"


def set_unit_key(verb, name, key, value, make, o, quiet, what=None, edits=None, every=False, user_only=False):
    """The work of set-project and set-runs-with: write `<key>=<value>` (make(text, value) gives the new text) into the job's service file in its repo and
    print what to commit. A user-scope job's link is followed to its file in the repo; a system-scope job whose unit file links to it is edited the same way.
    what: the words for the change when it is no `key=value` (set-record); make may raise ValueError(why) for a unit it does not fit; edits: a list that gets
    (ck, rec, repo, target, name) for each file written; every: the --all walk, where --checkout applies to the repos that go by pull request and to the repo it is a checkout of;
    user_only: the change is for a user-scope unit (set-record: %h in the wrapper is the user's home), a system-scope one is refused (left and named under --all)."""
    repos = load_repos()
    svc, scope = os.path.join(user_dir(), name + ".service"), "user"
    if not os.path.lexists(svc):   # a system-scope job whose unit file links to its repo file is edited the same way (no root: the repo file is the user's)
        svc, scope = os.path.join(system_dir(), name + ".service"), "system"
    if not os.path.lexists(svc):
        die("no job %r: no %s.service in %s or %s" % (name, name, tilde(user_dir()), tilde(system_dir())), verb, 1)
    real = os.path.realpath(svc)
    if is_packaged(real):
        die("%s is a package's unit, not ours" % name, verb, 1)
    if user_only and scope == "system":
        die("%s is a system-scope unit: %s" % (name, SYSTEM_RECORD_WHY), verb, 1)
    if not os.path.islink(svc) or not git_root(real):
        why = in_git(svc, repos, None)[1] or "its unit file is not a link into a git repo"
        die("%s: %s; put it in git first (`sala job check` says how), or, for a unit rendered from a template, edit the template" % (name, why), verb, 1)
    repo = repo_of(real, repos)
    if not repo:
        die("%s: its git file %s is in none of the repos in the repo table (%s)" % (name, tilde(real), tilde(repos_path())), verb, 1)
    rec = repos[repo]
    if rec["flow"] == "pr":
        if not o.get("checkout"):
            die("%s goes by branch and pull request: pass the worktree as --checkout (the copy there is edited, not the production one)" % repo, verb)
        ck = checkout_for(rec, repo, o, verb)
        if ck == rec["checkout"]:
            die("--checkout is the production checkout of %s; use a worktree" % repo, verb)
        target = copy_in(real, ck)
    else:
        if every and o.get("checkout") and checkout_of_root(os.path.expanduser(o["checkout"]), repos) != repo:
            o = {}   # --all: this checkout is another repo's
        ck = checkout_for(rec, repo, o, verb)
        target = copy_in(real, ck) if o.get("checkout") else real
    if not os.path.isfile(target):
        die("%s is not in %s (the checkout is not on a branch that has the job)" % (tilde(target), tilde(ck)), verb, 1)
    text = read_text(target)
    try:
        out = make(text, value)
    except ValueError as e:
        die("%s: %s" % (name, e), verb, 1)
    if out is None:
        die("%s has no [Unit] section" % tilde(target), verb, 1)
    if out == text:
        say("%s already has %s: nothing to do" % (name, what or "%s=%s" % (key, value)))
        return 0
    tmp = target + ".tmp.%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(out)
    os.replace(tmp, target)
    say("%s in %s" % ("set " + (what or "%s=%s" % (key, value)), tilde(target)))
    if edits is not None:
        edits.append((ck, rec, repo, target, name))
    if scope == "user" and edits is None:   # (systemd reads no X- key: the reload only keeps `systemctl cat` current; a system unit needs root for it and does not need it)
        ctl("daemon-reload")
    if not quiet:
        git_steps(ck, rec, repo, [target], "%s: %s (sala job %s)" % (name, what or "%s=%s" % (key, value), verb), name)
    return 0


def cmd_set_project(args):
    quiet = "--quiet" in args   # no commit steps (the backfill script prints one set for all its jobs)
    pos, o = parse_flags([a for a in args if a != "--quiet"], {"--checkout": ("checkout", 0)}, "set-project")
    if len(pos) != 2:
        die("give the job's name and its project", "set-project")
    name, project = pos
    if not PROJECT_RE.match(project) or len(project) > 80:
        die("project %r is not scope/project (lower case, as an agent's name tooltip on the Agents table shows it: for example team/demo, team/web-app)" % project, "set-project")
    return set_unit_key("set-project", name, "X-Project", project, with_project, o, quiet)


def cmd_set_runs_with(args):
    quiet = "--quiet" in args
    pos, o = parse_flags([a for a in args if a != "--quiet"], {"--checkout": ("checkout", 0)}, "set-runs-with")
    if len(pos) != 2:
        die("give the job's name and its placement (%s)" % " | ".join(RUNS_WITH), "set-runs-with")
    name, placement = pos[0], pos[1].strip().lower()
    if placement not in RUNS_WITH:
        die("placement %r is none of: %s" % (pos[1], ", ".join(RUNS_WITH)), "set-runs-with")
    return set_unit_key("set-runs-with", name, "X-Runs-With", placement, with_runs_with, o, quiet)


def cmd_set_record(args, undo=False):
    """`set-record NAME` (or `--all`): the job's ExecStart= goes through lib/jobrun.py, in the service file in git, like set-project; `unset-record` (undo) takes it out.
    --all walks the same list `sala job list` prints, leaves a unit the wrapper does not fit (say why) and prints ONE set of commit steps per repo."""
    verb = "unset-record" if undo else "set-record"
    quiet = "--quiet" in args
    allj = "--all" in args
    pos, o = parse_flags([a for a in args if a not in ("--quiet", "--all")], {"--checkout": ("checkout", 0)}, verb)
    make = (lambda text, _v: jobrun.without_record(text)) if undo else (lambda text, _v: jobrun.with_record(text))
    what = "the run record's wrapper taken out of ExecStart=" if undo else "the run record's wrapper in ExecStart="
    if not allj:
        if len(pos) != 1:
            die("give the job's name (or --all)", verb)
        return set_unit_key(verb, pos[0], "ExecStart", "", make, o, quiet, what=what, user_only=not undo)
    if pos:
        die("--all takes no job name", verb)
    if o.get("checkout") and checkout_of_root(os.path.expanduser(o["checkout"]), load_repos()) is None:   # else the flow-main jobs would change in production
        die("--checkout %s is not the root of a listed repo's checkout or worktree" % o["checkout"], verb)
    edits, left, same = [], [], 0
    SOFT[0] = True
    try:
        for row in scan(load_repos()):
            name = row["timer"][:-6]
            try:
                n = len(edits)
                set_unit_key(verb, name, "ExecStart", "", make, o, True, what=what, edits=edits, every=True, user_only=not undo)
                same += 0 if len(edits) > n else 1
            except Skip as e:
                left.append((name, str(e)))
    finally:
        SOFT[0] = False
    if edits:
        ctl("daemon-reload")
    say("%s: %d changed, %d already so, %d left as they are" % (verb, len(edits), same, len(left)))
    for name, why in left:
        say("  left: %s" % why if why.startswith(name) else "  left: %s: %s" % (name, why))
    if not quiet:
        by = {}
        for ck, rec, repo, target, name in edits:
            by.setdefault((ck, repo), (rec, []))[1].append((target, name))
        for (ck, repo), (rec, items) in by.items():
            git_steps(ck, rec, repo, [t for t, _ in items], "%d jobs: %s (sala job %s --all)" % (len(items), what, verb), items[0][1])
    return 0


def cmd_unset_record(args):
    return cmd_set_record(args, undo=True)


def main(argv):
    verb = argv[0] if argv else ""
    fn = {"add": cmd_add, "list": cmd_list, "remove": cmd_remove, "relink": cmd_relink, "check": cmd_check, "set-project": cmd_set_project,
          "set-runs-with": cmd_set_runs_with, "set-record": cmd_set_record, "unset-record": cmd_unset_record, "on": cmd_on, "off": cmd_off, "run": cmd_run, "archive": cmd_archive}.get(verb)
    if fn is None:
        print("usage: sala job add|list|on|off|run|remove|relink|check|set-project|set-runs-with|set-record|unset-record …  (sala job --help)", file=sys.stderr)
        return 2
    return fn(argv[1:]) or 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
