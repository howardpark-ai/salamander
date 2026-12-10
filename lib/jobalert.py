#!/usr/bin/env python3
"""lib/jobalert.py — a failed scheduled job reaches stackshot through systemd's OnFailure=, and its next success closes it (docs/units.md).

Standard library only, no model call; run as `python3 -I -S jobalert.py <verb> …` by lib/job.sh.

  alert failed UNIT   what systemd/sala-job-failed@.service runs when UNIT fails. The first failure of a user oneshot unit posts nothing: the marker
                      `failed/UNIT` in the state folder says `retrying` and a transient timer (systemd-run) runs `alert retry UNIT` 5 minutes later. A failure
                      while the marker says so, and any failure of a unit that is not run again (no_retry_reason), posts ONE call,
                      `client.py job-failed UNIT HOST TIME PROJECT` (TIME = when the failing run ended, ISO-8601 UTC with a Z; PROJECT = the unit's X-Project=
                      value, or a single `-` when it has none)
  alert retry UNIT    what that timer runs: starts UNIT, only if the marker still says `retrying`, waits for the run, and posts the failure when the job
                      did not run (a false Condition=, a start limit)
  alert sweep         what sala watch runs: posts each failure whose retry has had no outcome for RETRY_LOST_S (the timer was lost to a restart)
  alert ok UNIT       what a job's ExecStopPost= runs after every run: nothing, unless the run succeeded (SERVICE_RESULT) and the marker exists. A marker that
                      says `retrying` is removed and nothing is posted; after a posted failure it posts `client.py job-ok UNIT HOST TIME` (TIME = now) and
                      removes the marker (a failed post keeps the marker: the next success tries again)
  set-alert NAME [--checkout DIR] [--quiet]   write the two lines (OnFailure=, ExecStopPost=) into an existing job's service file in git; prints what to commit
  (`sala job add` writes the same two lines into every new service: with_alert_lines)

Which units are never run again is the machine's own table, ~/.config/salamander/job-flow.tsv (flow_refusal).

The alert verbs fail soft: a missing or refusing client, a state folder that cannot be written, any error at all is one log line on stderr (the journal) and
exit 0, so a failed post never fails the job or the template unit. Nothing polls the jobs: the template starts only when a unit fails, ExecStopPost= runs
after a run, and the sweep reads only the markers.

The stackshot client's verbs are named once, in CLIENT_VERBS: if stackshot renames them (or files them under `post`), change that line.

Environment (the tests point these at a temporary tree): SALA_STATE_DIR, SALA_JOB_USER_DIR, SALA_JOB_SYSTEM_DIR, SALA_JOB_SYSTEMCTL, SALA_STACKSHOT_CLIENT /
SALA_STACKSHOT_DIR (as for `sala job check`), SALA_UNIT_PROJECT_MAP (the project is written as the Schedules tab shows it), XDG_CONFIG_HOME (where
job-flow.tsv is), SALA_JOB_SYSTEMD_RUN (systemd-run), SALA_JOB_RETRY_DELAY (5min) and SALA_JOB_SWEEP_TIMER (sala-watch.timer), both for tests only.
"""
import fnmatch, os, re, shlex, socket, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)   # run with -I -S: the script's folder is not on the path by itself

# the stackshot client's calls: the argv words after client.py for each kind. The one place to change when stackshot names them otherwise.
CLIENT_VERBS = {"failed": ("job-failed",), "ok": ("job-ok",)}
CLIENT_TIMEOUT = 30
RETRY_DELAY = "5min"
RETRY_LOST_S = 15 * 60       # a retry with no outcome by then, and the unit not running, is lost: sala watch posts the failure
RETRY_HUNG_S = 6 * 60 * 60   # ... and by then even when the unit is still running
SWEEP_TIMER = "sala-watch.timer"   # what runs the sweep: with it inactive, no failure is held back
RETRYING = "retrying"   # the marker's third field while the one retry is waiting; a marker without it is a reported failure
EX_CONFIG = 78          # sysexits: a script exits with it to say that another run is no use
# what the retry's transient unit is handed, when set: it runs under the user manager's environment, not this one's
RETRY_ENV = ("SALA_CONFIG", "SALA_STACKSHOT_CLIENT", "SALA_STACKSHOT_DIR", "SALA_UNIT_PROJECT_MAP", "XDG_CONFIG_HOME", "XDG_STATE_HOME")
TEMPLATE = "sala-job-failed@.service"
ONFAILURE_LINE = "OnFailure=sala-job-failed@%n.service"
STOPPOST_LINE = "ExecStopPost=-%h/salamander/bin/salamander job alert ok %n"
UNIT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_.@\\-]{0,200}$")   # a unit name: also the marker's file name, so no slash and no leading dot
USAGE = {"alert": "usage: sala job alert failed UNIT | sala job alert ok UNIT | sala job alert retry UNIT | sala job alert sweep   (run by systemd: OnFailure=, ExecStopPost=, the retry's timer, sala watch; docs/units.md)",
         "set-alert": "usage: sala job set-alert NAME [--checkout DIR] [--quiet]"}


def uj():
    """unitjob, imported when needed: unitjob imports this file for with_alert_lines, so neither can import the other at the top."""
    import unitjob
    return unitjob


def log(msg):
    print("sala job alert: " + msg, file=sys.stderr)


def iso_z(epoch=None):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() if epoch is None else epoch))


# ---- the two lines in a service file ---------------------------------------------------------------------------------------------------

def with_alert(text):
    """The service text with `OnFailure=sala-job-failed@%n.service` at the end of [Unit] and `ExecStopPost=-… job alert ok %n` at the end of [Service]; a line
    that is there already (an OnFailure= naming the template, an ExecStopPost= running `job alert ok`) is not added again. Everything else is kept byte for
    byte. None when the text has no [Unit] or no [Service] section."""
    lines = text.split("\n")

    def span(name):
        s = next((i for i, l in enumerate(lines) if l.strip() == "[%s]" % name), None)
        if s is None:
            return None
        return s, next((i for i in range(s + 1, len(lines)) if lines[i].strip().startswith("[")), len(lines))

    if span("Unit") is None or span("Service") is None:
        return None
    for name, key, mark, new in (("Service", "ExecStopPost=", "job alert ok", STOPPOST_LINE), ("Unit", "OnFailure=", "sala-job-failed@", ONFAILURE_LINE)):   # the later section first: an insert there moves no index of the earlier one
        s, e = span(name)
        if any(l.strip().startswith(key) and mark in l for l in lines[s + 1:e]):
            continue
        at = e
        while at > s + 1 and not lines[at - 1].strip():
            at -= 1
        lines.insert(at, new)
    return "\n".join(lines)


def with_alert_lines(service):
    """with_alert for the list of lines `sala job add` builds (the same lines back; the list unchanged when it has no [Service])."""
    out = with_alert("\n".join(service))
    return service if out is None else out.split("\n")


def template_note(unit_dir):
    """A line for the owner when the template unit is not installed in the unit folder the job's links go into, else ''."""
    if os.path.lexists(os.path.join(unit_dir, TEMPLATE)):
        return ""
    home = os.path.expanduser("~")
    shown = "~" + unit_dir[len(home):] if unit_dir.startswith(home + "/") else unit_dir
    return ("note: %s is not installed in %s: the job's OnFailure= has nothing to start until it is (docs/units.md, 'A failed run reaches stackshot')"
            % (TEMPLATE, shown))


# ---- the alert verbs --------------------------------------------------------------------------------------------------------------------

def marker_path(unit):
    return os.path.join(uj().state_dir(), "failed", unit)


def failed_at(unit):
    """When the unit's last run ended, as an ISO-8601 UTC string: systemd's ExecMainExitTimestamp (else StateChangeTimestamp) of the unit, asked in the user
    manager and then in the system one; now when systemd does not say."""
    u = uj()
    for scope in (("--user",), ()):
        p = u.run(u.systemctl_argv(*scope, "show", "--timestamp=unix", "-p", "ExecMainExitTimestamp", "-p", "StateChangeTimestamp", unit), 10)
        got = dict(l.split("=", 1) for l in p.stdout.splitlines() if "=" in l) if p.returncode == 0 else {}
        for key in ("ExecMainExitTimestamp", "StateChangeTimestamp"):
            m = re.match(r"^@(\d+)$", got.get(key, "").strip())
            if m and int(m.group(1)) > 0:
                return iso_z(int(m.group(1)))
    return iso_z()


def project_of(unit):
    """The unit's X-Project= (as the Schedules tab shows it: SALA_UNIT_PROJECT_MAP applied) when it is scope/project, else `-`."""
    u = uj()
    for d in (u.user_dir(), u.system_dir()):
        p = os.path.join(d, unit)
        if os.path.exists(p):
            v = u.mapped_project((u.last_value(u.unit_sections(u.read_text(p)), "Unit", "X-Project") or "").strip())
            return v if u.PROJECT_RE.match(v) and len(v) <= 80 else "-"
    return "-"


REGISTRY_NOTE = "registry database: not readable"
ANSWER_CUT = 600   # characters of the server's answer the journal keeps


def client_call(kind, unit, host, when, project="-"):
    """The one call to stackshot's client: `client.py <CLIENT_VERBS[kind]> UNIT HOST TIME [PROJECT]` (PROJECT for `failed` only). → (exit code, one line of what it said)."""
    u = uj()
    c = u.client_path()
    if not c or not os.path.isfile(c):
        return 127, "no stackshot client.py on this box (SALA_STACKSHOT_CLIENT, SALA_STACKSHOT_DIR)"
    p = u.run(u.client_argv() + list(CLIENT_VERBS[kind]) + [unit, host, when] + ([project] if kind == "failed" else []), CLIENT_TIMEOUT)
    # a good call can answer on both streams (the item id on stdout, a note about it on stderr); a failed one says why on stderr
    said = p.stdout + " " + p.stderr if p.returncode == 0 else p.stderr or p.stdout
    # the client opens with a harmless note when the registry database is not readable; it would hide the real answer behind the cut
    said = "\n".join(l for l in str(said or "").splitlines() if not l.lstrip().startswith(REGISTRY_NOTE))
    return p.returncode, u.one_line(said)[:ANSWER_CUT]


def read_marker(unit):
    """The unit's marker as [time, project] or [time, project, RETRYING]; None when there is none. One that cannot be read counts as a reported failure."""
    m = marker_path(unit)
    if not os.path.isfile(m):
        return None
    try:
        with open(m, encoding="utf-8") as f:
            return f.readline().rstrip("\n").split("\t")
    except (OSError, UnicodeError):
        return []


def is_retrying(marker):
    return marker is not None and marker[2:3] == [RETRYING]


def write_marker(unit, *fields):
    """→ True when written; a failure to write is logged."""
    m = marker_path(unit)
    try:
        os.makedirs(os.path.dirname(m), exist_ok=True)
        with open(m, "w", encoding="utf-8") as f:   # what a person looking needs to know: when it failed, under which project, and whether a retry is waiting
            f.write("\t".join(fields) + "\n")
        return True
    except OSError as e:
        log("%s: the marker %s could not be written (%s)" % (unit, uj().tilde(m), e.strerror or type(e).__name__))
        return False


def remove_marker(unit):
    try:
        os.unlink(marker_path(unit))
    except OSError:
        pass


def flow_path():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"), "salamander", "job-flow.tsv")


def flow_refusal(unit):
    """Why the exceptions table says UNIT is not run again, or '' when it may be. A line is `unit-pattern<TAB>retry 0|1<TAB>why<TAB>why in Korean`; the first
    pattern (fnmatch) that matches the unit's name, with or without .service, or its timer's name wins, and no file or no match means one retry. A table that
    is there but cannot be read, or has one malformed line, refuses every unit: it may name this one as unsafe to run twice."""
    path = flow_path()
    shown = uj().tilde(path)
    try:
        with open(path, encoding="utf-8-sig") as f:
            lines = f.read().split("\n")
    except (OSError, UnicodeError) as e:
        if isinstance(e, FileNotFoundError) and not os.path.islink(path):   # a link to nothing is a table that cannot be read
            return ""
        return "%s cannot be read: %s" % (shown, type(e).__name__)
    rows = []
    for n, line in enumerate(lines, 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        cols = [c.strip() for c in line.split("\t")]
        # the two why columns are for people: their absence does not undo a 0. A unit name has no space, so a pattern with one is a line typed without its tab
        if len(cols) < 2 or cols[0].split() != [cols[0]] or cols[1] not in ("0", "1"):
            return "%s line %d is malformed (not a unit pattern, a tab, then 0 or 1): nothing is run again until it is fixed" % (shown, n)
        rows.append((n, cols))
    stem = unit[:-len(".service")] if unit.endswith(".service") else unit
    for n, cols in rows:
        if any(fnmatch.fnmatchcase(name, cols[0]) for name in (unit, stem, stem + ".timer")):
            if cols[1] == "1":
                return ""
            why = cols[2] if len(cols) > 2 else ""
            return "%s line %d says retry 0%s" % (shown, n, ": " + why if why else "")
    return ""


def no_retry_reason(unit):
    """Why a first failure of UNIT is posted at once, or '' when UNIT gets one more run first."""
    u = uj()
    p = u.run(u.systemctl_argv("--user", "show", "-p", "LoadState", "-p", "Type", "-p", "ExecMainStatus", "-p", "ExecStartPre", unit), 10)
    if p.returncode != 0:
        return "the user manager did not answer about it"
    got = dict(l.split("=", 1) for l in p.stdout.splitlines() if "=" in l)
    if got.get("LoadState") != "loaded":
        return "it is not a user unit"
    if got.get("Type") != "oneshot":
        return "it is not Type=oneshot"
    # a failing ExecStartPre= leaves ExecMainStatus at 0: its status is on its own line, one line per command
    pre = re.compile(r"^ExecStartPre=\{.*; ignore_errors=no ;.*; code=exited ; status=%d(/\S+)? \}$" % EX_CONFIG, re.M)
    if got.get("ExecMainStatus") == str(EX_CONFIG) or pre.search(p.stdout):
        return "it exited %d: another run is no use" % EX_CONFIG
    why = flow_refusal(unit)
    if why:
        return why
    timer = os.environ.get("SALA_JOB_SWEEP_TIMER") or SWEEP_TIMER
    if u.run(u.systemctl_argv("--user", "is-active", "--quiet", timer), 10).returncode != 0:
        return "%s is not active: nothing would report a retry that is lost" % timer
    return ""


def schedule_retry(unit, delay):
    """One `alert retry UNIT` after the delay, as a transient user timer. → '' when scheduled, else why not."""
    u = uj()
    argv = shlex.split(os.environ.get("SALA_JOB_SYSTEMD_RUN") or "systemd-run")
    argv += ["--user", "--quiet", "--collect", "--on-active=" + delay, "--timer-property=AccuracySec=1s", "--description=Run %s once more after its failure" % unit]
    argv += ["--setenv=%s=%s" % (k, os.environ[k]) for k in RETRY_ENV if k in os.environ]
    argv += ["--", os.path.join(os.path.dirname(HERE), "bin", "salamander"), "job", "alert", "retry", unit]
    p = u.run(argv, 30)
    return "" if p.returncode == 0 else "systemd-run did not schedule it, exit %s: %s" % (p.returncode, u.one_line(p.stderr)[:200])


def send_failed(unit, when, project):
    """Post one failure and log the answer. → True when it went."""
    rc, said = client_call("failed", unit, socket.gethostname(), when, project)
    if rc != 0:
        log("%s failed at %s: the post to stackshot did not go (client exit %s%s)" % (unit, when, rc, ": " + said if said else ""))
    else:   # the journal is where a person looks: was an item filed, and which
        log("%s failed at %s: stackshot answered: %s" % (unit, when, said or "nothing"))
    return rc == 0


def post_failed(unit, when, project):
    """Mark the failure as reported and post it."""
    write_marker(unit, when, project)   # no marker means the next success cannot close the item; the failure is still posted
    send_failed(unit, when, project)


def alert_failed(unit):
    u = uj()
    when, project = failed_at(unit), project_of(unit)
    c = u.client_path()
    if not c or not os.path.isfile(c):
        log("%s failed at %s: no stackshot client.py on this box, nothing posted" % (unit, when))
        return
    if read_marker(unit) is None:   # a first failure; with a marker, the retry failed too, or the failure is reported already
        why = no_retry_reason(unit)
        if not why:
            delay = os.environ.get("SALA_JOB_RETRY_DELAY") or RETRY_DELAY
            # the marker first: the timer starts the unit only when it finds `retrying`
            why = schedule_retry(unit, delay) if write_marker(unit, when, project, RETRYING) else "the marker could not be written"
            if not why:
                log("%s failed at %s: it runs once more in %s, nothing posted yet" % (unit, when, delay))
                return
        log("%s failed at %s: no retry, posting now (%s)" % (unit, when, why))
    post_failed(unit, when, project)


def show(unit, *props):
    """`systemctl --user show` of those properties as a dict; {} when it does not answer."""
    u = uj()
    p = u.run(u.systemctl_argv("--user", "show", *[w for name in props for w in ("-p", name)], unit), 10)
    return dict(l.split("=", 1) for l in p.stdout.splitlines() if "=" in l) if p.returncode == 0 else {}


def alert_retry(unit):
    u = uj()
    marker = read_marker(unit)
    if not is_retrying(marker):
        log("%s: not run again, it has succeeded or its failure was posted since" % unit)
        return
    why = flow_refusal(unit)   # the table may have been written or broken since the first failure
    if why:
        log("%s: not run again, posting now (%s)" % (unit, why))
        post_failed(unit, marker[0], marker[1])
        return
    # systemctl's exit status does not say whether the job ran: a false Condition= or ExecCondition= is a successful start of nothing. A new
    # main process does, so the start waits for the run to end and compares its start time.
    key = "ExecMainStartTimestampMonotonic"
    before = show(unit, key).get(key, "")
    p = u.run(u.systemctl_argv("--user", "start", unit), None)
    if not is_retrying(read_marker(unit)):
        return   # the run reported itself: ExecStopPost= cleared the marker, or OnFailure= posted
    after = show(unit, key).get(key, "")
    if after in ("", "0", before):
        said = u.one_line(p.stderr)[:200]
        log("%s: the retry did not run the job, posting now (systemctl exit %s%s)" % (unit, p.returncode, ": " + said if said else ""))
        post_failed(unit, marker[0], marker[1])
    elif p.returncode == 0:
        remove_marker(unit)
        log("%s succeeded after one failure: nothing posted" % unit)
    else:
        log("%s: the retry ran and failed, its OnFailure= posts it" % unit)


def is_running(unit):
    got = show(unit, "ActiveState", "Job")
    return got.get("ActiveState") in ("activating", "active", "reloading", "deactivating") or bool(got.get("Job"))


def alert_sweep():
    """What sala watch runs: post each failure whose retry never reported an outcome (a restart of the machine drops the transient timer). Nothing is
    started. A post that does not go leaves the marker as it was, so the next run tries again."""
    try:
        units = sorted(os.listdir(os.path.join(uj().state_dir(), "failed")))
    except FileNotFoundError:
        return
    for unit in units:
        marker = read_marker(unit) if UNIT_RE.match(unit) else None
        if not is_retrying(marker):
            continue
        try:
            age = time.time() - os.path.getmtime(marker_path(unit))
        except OSError:
            continue   # a success removed it just now
        if age < RETRY_LOST_S or (age < RETRY_HUNG_S and is_running(unit)):
            continue
        log("%s: no outcome of its retry after %d minutes, posting the first failure" % (unit, age // 60))
        if send_failed(unit, marker[0], marker[1]):
            write_marker(unit, marker[0], marker[1])


def alert_ok(unit):
    if os.environ.get("SERVICE_RESULT", "success") != "success":   # ExecStopPost= also runs after a failed run: that one is the template's
        return
    marker = read_marker(unit)
    if marker is None:
        return
    if is_retrying(marker):
        remove_marker(unit)
        log("%s succeeded after one failure: nothing posted" % unit)
        return
    rc, said = client_call("ok", unit, socket.gethostname(), iso_z())
    if rc != 0:
        log("%s succeeded after a failure: the post to stackshot did not go (client exit %s%s); the marker stays, the next success tries again" % (unit, rc, ": " + said if said else ""))
        return
    remove_marker(unit)


ALERT_VERBS = {"failed": alert_failed, "ok": alert_ok, "retry": alert_retry}


def cmd_alert(args):
    if args == ["sweep"]:
        run = alert_sweep
    elif len(args) == 2 and args[0] in ALERT_VERBS and UNIT_RE.match(args[1]) and ".." not in args[1]:
        run = lambda: ALERT_VERBS[args[0]](args[1])
    else:
        print(USAGE["alert"], file=sys.stderr)
        return 2
    try:
        run()
    except Exception as e:   # fail soft: whatever went wrong, the job and the template unit do not fail for it
        log("%s: %s: %s" % (" ".join(args), type(e).__name__, e))
    return 0


# ---- set-alert ----------------------------------------------------------------------------------------------------------------------------

def cmd_set_alert(args):
    """The same walk as `sala job set-project`: the job's service file in its repo (a worktree for a flow-pr repo), edited in place, the commit steps printed."""
    u = uj()
    quiet = "--quiet" in args
    pos, o = u.parse_flags([a for a in args if a != "--quiet"], {"--checkout": ("checkout", 0)}, "set-alert")
    if len(pos) != 1:
        u.die("give the job's name\n" + USAGE["set-alert"], "set-alert")
    name = pos[0][:-8] if pos[0].endswith(".service") else pos[0]
    repos = u.load_repos()
    svc, scope = os.path.join(u.user_dir(), name + ".service"), "user"
    if not os.path.lexists(svc):   # a system-scope job whose unit file links to its git file is edited the same way (no root: the git file is the user's)
        svc, scope = os.path.join(u.system_dir(), name + ".service"), "system"
    if not os.path.lexists(svc):
        u.die("no job %r: no %s.service in %s or %s" % (name, name, u.tilde(u.user_dir()), u.tilde(u.system_dir())), "set-alert", 1)
    real = os.path.realpath(svc)
    if u.is_packaged(real):
        u.die("%s is a package's unit, not ours" % name, "set-alert", 1)
    if not os.path.islink(svc) or not u.git_root(real):
        why = u.in_git(svc, repos, None)[1] or "its unit file is not a link into a git repo"
        u.die("%s: %s; put it in git first (`sala job check` says how), or, for a unit rendered from a template, edit the template" % (name, why), "set-alert", 1)
    repo = u.repo_of(real, repos)
    if not repo:
        u.die("%s: its git file %s is in none of the repos in the repo table (%s)" % (name, u.tilde(real), u.tilde(u.repos_path())), "set-alert", 1)
    rec = repos[repo]
    if rec["flow"] == "pr":
        if not o.get("checkout"):
            u.die("%s goes by branch and pull request: pass the worktree as --checkout (the copy there is edited, not the production one)" % repo, "set-alert")
        ck = u.checkout_for(rec, repo, o, "set-alert")
        if os.path.realpath(ck) == rec["checkout"]:
            u.die("--checkout is the production checkout of %s; use a worktree" % repo, "set-alert")
        target = os.path.join(ck, os.path.relpath(real, u.git_root(real)))
    else:
        ck = os.path.realpath(os.path.expanduser(o["checkout"])) if o.get("checkout") else rec["checkout"]
        target = real
    if not os.path.isfile(target):
        u.die("%s is not in %s (the worktree is not on a branch that has the job)" % (u.tilde(target), u.tilde(ck)), "set-alert", 1)
    text = u.read_text(target)
    out = with_alert(text)
    if out is None:
        u.die("%s has no [Unit] and [Service] section" % u.tilde(target), "set-alert", 1)
    if out == text:
        u.say("%s already has the alert lines (%s, %s): nothing to do" % (name, ONFAILURE_LINE.split("=")[0] + "=", STOPPOST_LINE.split("=")[0] + "="))
        return 0
    tmp = target + ".tmp.%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(out)
    os.replace(tmp, target)
    u.say("set OnFailure= and ExecStopPost= in %s" % u.tilde(target))
    if scope == "user":   # systemd reads the new lines at the reload
        u.ctl("daemon-reload")
    note = template_note(u.user_dir() if scope == "user" else u.system_dir())
    if note:
        u.say(note)
    if not quiet:
        u.git_steps(ck, rec, repo, [target], "%s: failure alert, OnFailure= and ExecStopPost= (sala job set-alert)" % name, name)
    return 0


def main(argv):
    verb = argv[0] if argv else ""
    if verb == "alert":
        return cmd_alert(argv[1:])
    if verb == "set-alert":
        return cmd_set_alert(argv[1:]) or 0
    print("usage: sala job alert failed|ok|retry UNIT | sala job alert sweep | sala job set-alert NAME …  (sala job --help)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
