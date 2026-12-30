#!/usr/bin/env python3
"""lib/jobalert.py — a failed scheduled job reaches stackshot through systemd's OnFailure=, and its next success closes it (docs/units.md).

Standard library only, no model call; run as `python3 -I -S jobalert.py <verb> …` by lib/job.sh.

  alert walled UNIT   what a walled job's root hook (lib/jobwall.py `after`) runs after every run, the run's output on stdin: writes the run record,
                      closes a failure on success, and on a first failure prints `retry` (the hook starts the unit again 5 minutes later) instead of posting
  alert failed UNIT   what systemd/sala-job-failed@.service runs when UNIT fails. The first failure of a user oneshot unit posts nothing: the marker
                      `failed/UNIT` in the state folder says `retrying` and a transient timer (systemd-run) runs `alert retry UNIT` 5 minutes later. A failure
                      while the marker says so, and any failure of a unit that is not run again (no_retry_reason), posts ONE call,
                      `client.py job-failed UNIT HOST TIME PROJECT` (TIME = when the failing run ended, ISO-8601 UTC with a Z; PROJECT = the unit's X-Project=
                      value, or a single `-` when it has none)
  alert retry UNIT    what that timer runs: starts UNIT, only if the marker still says `retrying`, waits for the run, and posts the failure when the job
                      did not run (a false Condition=, a start limit)
  alert sweep         what sala watch runs: posts each failure whose retry has had no outcome for RETRY_LOST_S (the timer was lost to a restart)
                      A long-running service (a loaded user unit that is not oneshot) has no run that ends:
                      it is posted at most once in SERVICE_S, the sweep closes its failure once it has been up that
                      long, and posts it once more when it is still failed that long after the post
  alert ok UNIT       what a job's ExecStopPost= runs after every run: nothing, unless the run succeeded (SERVICE_RESULT) and the marker exists. A marker that
                      says `retrying` is removed and nothing is posted; after a posted failure it posts `client.py job-ok UNIT HOST TIME` (TIME = now) and
                      removes the marker (a failed post keeps the marker: the next success tries again)
  A job that fails often (lib/jobrun.py FLAP_EPISODES separate failures in a day, by its run record) is not run again before the post, and its good runs post no `job-ok`
  until the count falls below that, so a failure that every other run mends is still reported.
  A post that stackshot refuses or that does not go rewrites the marker as `TIME TAB PROJECT TAB unsent TAB the refusal`, tells every live session once (`sala notice`), and is
  posted again by `alert sweep` an hour after the last try (the log line names the refusal of the try before); a success removes an `unsent` marker with nothing posted,
  except the marker of a job that fails often: a good run mends nothing there, so it is kept until the post goes (a fifth field, `often`, keeps it past the day's count).
  While a post is refused the unit is also on <state>/undelivered-alarms.json as a "job" alarm
  (web/src/sala_web/undelivered.py).
  check-alerts [--quiet]   offline, for every scheduled job (the `sala job list` rows): the X-Project= it would post, the project page that names and the agent that takes
                      the item, the way `send_failed` resolves them; exits 1 listing the jobs whose route does not resolve, 2 when the project record cannot be read
  set-alert NAME [--checkout DIR] [--quiet]   write the two lines (OnFailure=, ExecStopPost=) into an existing job's service file in git; prints what to commit
  (`sala job add` writes the same two lines into every new service: with_alert_lines)

Which units are never run again is the machine's own table, ~/.config/salamander/job-flow.tsv (flow_refusal).

The alert verbs fail soft: a missing or refusing client, a state folder that cannot be written, any error at all is one log line on stderr (the journal) and
exit 0, so a failed post never fails the job or the template unit. Nothing polls the jobs: the template starts only when a unit fails, ExecStopPost= runs
after a run, and the sweep reads only the markers.

The stackshot client's verbs are named once, in CLIENT_VERBS: if stackshot renames them (or files them under `post`), change that line.

Environment (the tests point these at a temporary tree): SALA_STATE_DIR, SALA_JOB_USER_DIR, SALA_JOB_SYSTEM_DIR, SALA_JOB_SYSTEMCTL, SALA_STACKSHOT_CLIENT /
SALA_STACKSHOT_DIR (as for `sala job check`), SALA_UNIT_PROJECT_MAP (the project is written as the Jobs page's flag reads it), XDG_CONFIG_HOME (where
job-flow.tsv is), SALA_JOB_ALERT_FALLBACK (a project page key: where a failure goes when its X-Project= is no project page), SALA_PROJECT_RECORD / SALA_ROSTER_FILE / SALA_RECORD_LIVE (where the
record and the roster are read, lib/stackshot_record.py), SALA_JOB_SYSTEMD_RUN (systemd-run), SALA_JOB_RETRY_DELAY (5min) and SALA_JOB_SWEEP_TIMER (sala-watch.timer), both for tests only.
"""
import fnmatch, json, os, re, shlex, signal, socket, sys, time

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
UNSENT = "unsent"       # ... or while the post of the failure was refused or did not go; the fourth field is the refusal. `alert sweep` posts it again each UNSENT_RETRY_S
UNSENT_RETRY_S = 60 * 60
OFTEN = "often"       # ... and the fifth: the unsent report is of a job that fails often, so no success drops it
AGAIN = "again"       # the third field of a service's reported failure once the sweep has posted it a second time
SERVICE_S = 10 * 60   # a service: posted at most once in this, closed once up this long, posted again when still failed
SAID_KEPT = 300         # characters of a refusal the marker keeps
INACTIVE = ("done", "retired", "archived", "moved")   # a project page in one of these states is no place to file under
EX_CONFIG = 78          # sysexits: a script exits with it to say that another run is no use
# what the retry's transient unit is handed, when set: it runs under the user manager's environment, not this one's
RETRY_ENV = ("SALA_CONFIG", "SALA_STACKSHOT_CLIENT", "SALA_STACKSHOT_DIR", "SALA_STACKSHOT_UV", "SALA_UNIT_PROJECT_MAP", "SALA_JOB_ALERT_FALLBACK", "XDG_CONFIG_HOME", "XDG_STATE_HOME")
TEMPLATE = "sala-job-failed@.service"
ONFAILURE_LINE = "OnFailure=sala-job-failed@%n.service"
STOPPOST_LINE = "ExecStopPost=-%h/salamander/bin/salamander job alert ok %n"
UNIT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_.@\\-]{0,200}$")   # a unit name: also the marker's file name, so no slash and no leading dot
USAGE = {"check-alerts": "usage: sala job check-alerts [--quiet]",
         "alert": "usage: sala job alert failed UNIT | sala job alert walled UNIT | sala job alert ok UNIT | sala job alert retry UNIT | sala job alert sweep   (run by systemd: OnFailure=, ExecStopPost=, the retry's timer, sala watch; docs/units.md)",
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
    """The unit's X-Project= (as schedules.py reads it for the Jobs page: SALA_UNIT_PROJECT_MAP applied) when it is scope/project, else `-`."""
    u = uj()
    for d in (u.user_dir(), u.system_dir()):
        p = os.path.join(d, unit)
        if os.path.exists(p):
            v = u.mapped_project((u.last_value(u.unit_sections(u.read_text(p)), "Unit", "X-Project") or "").strip())
            return v if u.PROJECT_RE.match(v) and len(v) <= 80 else "-"
    return "-"


# ---- where a failure is filed ---------------------------------------------------------------------------------------------------------------

def fallback_page():
    """SALA_JOB_ALERT_FALLBACK: the project page a failure goes to when its X-Project= is no project page, '' when unset."""
    return (os.environ.get("SALA_JOB_ALERT_FALLBACK") or "").strip().strip("/")


def read_record():
    """stackshot's project record as (by_key, projects, '') or (None, None, why): live through the client, else the file copy (lib/stackshot_record.py)."""
    try:
        import stackshot_record as SR
        got = SR.resolve("projects")
        if got["source"] == "none":
            return None, None, "the project record cannot be read (%s)" % (got.get("why") or got.get("note") or "no copy")
        with open(got["path"], encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d.get("by_key"), dict) or not isinstance(d.get("projects"), dict):
            return None, None, "the project record is not in the shape this version reads"
        return d["by_key"], d["projects"], ""
    except Exception as e:   # noqa: BLE001 - whatever is wrong with the record, the post goes on as it would have
        return None, None, "the project record cannot be read (%s)" % type(e).__name__


def page_state(key, rec, seats):
    """-> (the agent that takes an item filed under KEY, '') or ('', why KEY is not a place to file under): an active project page that has a front or builder agent."""
    by_key, projects, _ = rec
    entry = projects.get(by_key.get(key, ""))
    if not isinstance(entry, dict):
        return "", "%s is no project page" % key
    if entry.get("type") != "project" or entry.get("retired") or str(entry.get("status") or "") in INACTIVE:
        return "", "%s is not an active project page" % key
    agent = seats.of(key, entry).contact()[0] or str(entry.get("keeper_agent") or "")
    return (agent, "") if agent else ("", "%s lists no front or builder agent" % key)


def route(project, rec, seats):
    """How a failure of a job whose X-Project= (mapped) is PROJECT is filed, the way stackshot does it: the project page itself, else SALA_JOB_ALERT_FALLBACK's.
    -> {project (what the post names), page, agent, via ('page', 'fallback' or ''), why (when via is '')}"""
    agent, why = page_state(project, rec, seats) if project != "-" else ("", "the job names no project")
    if agent:
        return {"project": project, "page": project, "agent": agent, "via": "page", "why": ""}
    fb = fallback_page()
    if not fb:
        return {"project": project, "page": "", "agent": "", "via": "", "why": why + ", and SALA_JOB_ALERT_FALLBACK is not set"}
    agent, fwhy = page_state(fb, rec, seats)
    if not agent:
        return {"project": project, "page": "", "agent": "", "via": "", "why": why + ", and the fallback " + fwhy}
    return {"project": fb, "page": fb, "agent": agent, "via": "fallback", "why": why}


def sent_project(project):
    """-> (the project the post names, a note for the log): PROJECT when it is a project page or nothing can be checked (the post goes as it always did), else the fallback page."""
    by_key, projects, _ = read_record()
    if by_key is None:
        return project, ""   # nothing to check against: the post goes as it always did
    try:
        import roster
        r = route(project, (by_key, projects, ""), roster.Seats("job-alert"))
    except Exception:   # noqa: BLE001 - a roster that cannot be read never holds back a report
        return project, ""
    if r["via"] == "fallback":
        return r["project"], "%s: %s, so it goes to %s" % (project, r["why"], r["project"])
    return project, ("" if r["via"] else "no route here: " + r["why"])


ANSWER_CUT = 600   # characters of the server's answer the journal keeps


def client_call(kind, unit, host, when, project="-"):
    """The one call to stackshot's client: `client.py <CLIENT_VERBS[kind]> UNIT HOST TIME [PROJECT]` (PROJECT for `failed` only). → (exit code, one line of what it said)."""
    u = uj()
    c = u.client_path()
    if not c or not os.path.isfile(c):
        return 127, "no stackshot client.py on this box (SALA_STACKSHOT_CLIENT, SALA_STACKSHOT_DIR)"
    p = u.run(u.client_argv() + list(CLIENT_VERBS[kind]) + [unit, host, when] + ([project] if kind == "failed" else []), CLIENT_TIMEOUT)
    # the client prints its notes first, then the answer or refusal: its last `stackshot: ` line (else the last line) leads with whatever follows it (a proxy's
    # error page spans many lines), so no note can push it past a cut
    notes = [l for l in str(p.stderr or "").splitlines() if l.strip()]
    lead = next((i for i in reversed(range(len(notes))) if notes[i].startswith("stackshot: ")), len(notes) - 1)
    notes = notes[lead:] + notes[:lead]
    # a good call can answer on both streams (the item id on stdout, a note about it on stderr); a failed one says why on stderr
    said = [p.stdout] + notes if p.returncode == 0 else notes or [p.stdout]
    return p.returncode, u.one_line("\n".join(str(l or "") for l in said))[:ANSWER_CUT]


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


def marker_age(unit):
    try:
        return time.time() - os.path.getmtime(marker_path(unit))
    except OSError:
        return 0


def note_undelivered(unit, refused):
    """<state>/undelivered-alarms.json, written by its one writer (web/src/sala_web/undelivered.py): UNIT's alarm goes
    on it when its post is refused and comes off when a post goes or the failure is over. Fails soft."""
    try:
        import importlib.util
        path = os.path.join(os.path.dirname(HERE), "web", "src", "sala_web", "undelivered.py")
        spec = importlib.util.spec_from_file_location("sala_undelivered", path)
        lib = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(lib)
        ids = [lib.job_id(unit)]
        if refused:
            lib.put(uj().state_dir(), ids, lib.JOB, int(time.time()))
        else:
            lib.drop(uj().state_dir(), ids)
    except Exception as e:   # noqa: BLE001 - the list is for a watcher: the alarm's own road goes on without it
        log("%s: the list of undelivered alarms was not written (%s: %s)" % (unit, type(e).__name__, e))


def remove_marker(unit):
    note_undelivered(unit, False)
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


def flapping(unit):
    """'' while UNIT fails now and then, else what says it fails often: FLAP_EPISODES separate failures in a day, by its run records. A job with no record never counts.
    Nor does the wall's report of a refused job (lib/jobwall.py alert_rejected): it stands for a state, not a run, and is closed as soon as the job is accepted."""
    if unit.startswith("sala-wall-refused-"):
        return ""
    import jobrun
    n = jobrun.failure_episodes(jobrun.read_records(jobrun.job_of(unit)))
    return "%d separate failures in 24 h" % n if n >= jobrun.FLAP_EPISODES else ""


def send_failed(unit, when, project):
    """Post one failure and log the answer. -> (True, '') when it went, else (False, the refusal in one line)."""
    sent, note = sent_project(project)
    rc, said = client_call("failed", unit, socket.gethostname(), when, sent)
    if note:
        log("%s: project %s" % (unit, note))
    if rc != 0:
        why = "client exit %s%s" % (rc, ": " + said if said else "")
        log("%s failed at %s: the post to stackshot did not go (%s)" % (unit, when, why))
        return False, why.replace("\t", " ")[:SAID_KEPT]
    log("%s failed at %s: stackshot answered: %s" % (unit, when, said or "nothing"))   # the journal is where a person looks: was an item filed, and which
    return True, ""


def is_unsent(marker):
    return marker is not None and marker[2:3] == [UNSENT]


def refusal_of(marker):
    return marker[3] if is_unsent(marker) and len(marker) > 3 else ""


def is_often(marker):
    return is_unsent(marker) and marker[4:5] == [OFTEN]


def tell_sessions(unit, why):
    """One `sala notice` for every live session: a failed job nothing was told about is not a quiet one. Fails soft."""
    text = ("job alert: %s failed and stackshot did not take the report (%s). Nothing is filed; sala watch posts it again every hour. "
            "Check every job's route with: sala job check-alerts" % (unit, why[:170]))
    p = uj().run([os.path.join(os.path.dirname(HERE), "bin", "salamander"), "notice", "add", text[:400], "--from", "sala-job-alert", "--until", "2d"], 30)
    if p.returncode != 0:
        log("%s: the notice to the sessions did not go (exit %s: %s)" % (unit, p.returncode, uj().one_line(p.stderr)[:200]))


def post_failed(unit, when, project):
    """Mark the failure as reported and post it. A post that does not go leaves the marker as `unsent` with the refusal in it, and the first such refusal is told to the sessions."""
    before = read_marker(unit)
    if is_unsent(before):
        log("%s: the post before this one was refused too: %s" % (unit, refusal_of(before) or "no reason kept"))
    write_marker(unit, when, project)   # no marker means the next success cannot close the item; the failure is still posted
    ok, why = send_failed(unit, when, project)
    if ok:
        note_undelivered(unit, False)
    else:
        if read_marker(unit) != [when, project]:   # the post is slow: a success (or a newer failure) may have closed or replaced this marker meanwhile
            log("%s: the post was refused (%s), but its marker changed while it was sent: left as it is" % (unit, why))
            return ok
        often = is_often(before) or bool(flapping(unit))
        write_marker(unit, when, project, UNSENT, why, *([OFTEN] if often else []))
        note_undelivered(unit, True)
        if not is_unsent(before):
            tell_sessions(unit, why)
    return ok


def alert_failed(unit):
    u = uj()
    when, project = failed_at(unit), project_of(unit)
    c = u.client_path()
    if not c or not os.path.isfile(c):
        log("%s failed at %s: no stackshot client.py on this box, nothing posted" % (unit, when))
        return
    marker = read_marker(unit)
    # a service in a crash loop fails every few seconds
    if marker is not None and not is_retrying(marker) and marker_age(unit) < SERVICE_S and service_of(unit):
        log("%s failed at %s: a service posted less than %d minutes ago, not posted again yet"
            % (unit, when, SERVICE_S // 60))
        return
    if marker is None:   # a first failure; with a marker, the retry failed too, or the failure is reported already
        why = flapping(unit) or no_retry_reason(unit)
        if not why:
            delay = os.environ.get("SALA_JOB_RETRY_DELAY") or RETRY_DELAY
            # the marker first: the timer starts the unit only when it finds `retrying`
            why = schedule_retry(unit, delay) if write_marker(unit, when, project, RETRYING) else "the marker could not be written"
            if not why:
                log("%s failed at %s: it runs once more in %s, nothing posted yet" % (unit, when, delay))
                return
        log("%s failed at %s: no retry, posting now (%s)" % (unit, when, why))
    post_failed(unit, when, project)


def show(unit, *props, scope=("--user",)):
    """`systemctl show` (the user manager's, unless scope is ()) of those properties as a dict; {} when it does not answer."""
    u = uj()
    p = u.run(u.systemctl_argv(*scope, "show", *[w for name in props for w in ("-p", name)], unit), 10)
    return dict(l.split("=", 1) for l in p.stdout.splitlines() if "=" in l) if p.returncode == 0 else {}


def service_of(unit):
    """What the user manager says of UNIT when it is a long-running service (loaded, not Type=oneshot), else {}."""
    got = show(unit, "LoadState", "Type", "ActiveState", "ActiveEnterTimestampMonotonic")
    return got if got.get("LoadState") == "loaded" and got.get("Type") not in (None, "", "oneshot") else {}


def check_service(unit, marker):
    """A reported failure of a long-running service has no next run to close it, so the sweep reads its state. Up for
    SERVICE_S: closed, as a job's next success closes one. Still failed SERVICE_S after the post: posted once more,
    since stackshot may hold a first failure until a later call."""
    got = service_of(unit)
    if got.get("ActiveState") == "active":
        if time.monotonic() - int(got.get("ActiveEnterTimestampMonotonic") or 0) / 1e6 >= SERVICE_S:
            alert_ok(unit)
    elif got.get("ActiveState") == "failed" and marker[2:3] != [AGAIN] and marker_age(unit) >= SERVICE_S:
        log("%s: still failed %d minutes after it was posted, posting once more" % (unit, SERVICE_S // 60))
        if post_failed(unit, marker[0], marker[1]) and read_marker(unit) == marker[:2]:
            write_marker(unit, marker[0], marker[1], AGAIN)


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
    got = show(unit, "ActiveState", "Job", scope=() if uj().walled_unit(unit) else ("--user",))
    return got.get("ActiveState") in ("activating", "active", "reloading", "deactivating") or bool(got.get("Job"))


def alert_sweep():
    """What sala watch runs: post each failure whose retry never reported an outcome (a restart of the machine drops the transient timer), and each failure whose
    post was refused UNSENT_RETRY_S ago. Nothing is started. A post that does not go leaves an `unsent` marker with the refusal, so the next run tries again."""
    try:
        units = sorted(os.listdir(os.path.join(uj().state_dir(), "failed")))
    except FileNotFoundError:
        return
    for unit in units:
        marker = read_marker(unit) if UNIT_RE.match(unit) else None
        if not is_retrying(marker) and not is_unsent(marker):
            if marker and len(marker) >= 2:
                check_service(unit, marker)
            continue
        try:
            age = time.time() - os.path.getmtime(marker_path(unit))
        except OSError:
            continue   # a success removed it just now
        if is_unsent(marker):
            if age < UNSENT_RETRY_S:
                continue
            log("%s: the post was refused %d minutes ago (%s), posting again" % (unit, age // 60, refusal_of(marker) or "no reason kept"))
        elif age < RETRY_LOST_S or (age < RETRY_HUNG_S and is_running(unit)):
            continue
        else:
            log("%s: no outcome of its retry after %d minutes, posting the first failure" % (unit, age // 60))
        post_failed(unit, marker[0], marker[1])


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
    if is_unsent(marker):   # stackshot never took the failure: there is no item to close
        often = flapping(unit)
        if often or is_often(marker):   # the marker is left as it is: the sweep counts its hour from the last try
            log("%s succeeded, but it %s and stackshot never took the report (%s): it is still to be posted"
                % (unit, "has " + often if often else "failed often", refusal_of(marker) or "no reason kept"))
            return
        remove_marker(unit)
        log("%s succeeded after a failure that stackshot never took (%s): nothing to close" % (unit, refusal_of(marker) or "no reason kept"))
        return
    often = flapping(unit)
    if often:   # a success here and there closes nothing: the report stands until the job stops failing often
        log("%s succeeded, but %s: the failure stays reported" % (unit, often))
        return
    rc, said = client_call("ok", unit, socket.gethostname(), iso_z())
    if rc != 0:
        log("%s succeeded after a failure: the post to stackshot did not go (client exit %s%s); the marker stays, the next success tries again" % (unit, rc, ": " + said if said else ""))
        return
    remove_marker(unit)


def alert_walled(unit):
    """A walled job is a system unit under its own user, which cannot write here: its root hook hands this account the run's result and output. The record
    line, the one retry (printed as `retry`: only root can start the unit) and the failure are a user job's. `settled` is printed once stackshot has taken what
    there was to say: without it the failure is not posted yet, or its item not closed."""
    import jobrun
    result = os.environ.get("SERVICE_RESULT", "success")
    status = os.environ.get("EXIT_STATUS", "")
    code, sig = 0, 0
    if os.environ.get("EXIT_CODE") == "exited" and status.isdigit():
        code = int(status)
    elif os.environ.get("EXIT_CODE") in ("killed", "dumped"):
        sig = int(getattr(signal, "SIG" + status, 0))
        code = 128 + sig
    if result != "success" and code == 0:   # it did not get to run, or systemd ended it (a timeout): no status of its own
        code = 1
    end = time.time()
    try:
        start = float(os.environ.get("SALA_WALL_STARTED") or end)
    except ValueError:
        start = end
    tail = jobrun.Tail()
    for line in sys.stdin.read().splitlines():
        tail.line(line[:jobrun.LINE_MAX], False)
    job = jobrun.job_of(unit)
    try:
        jobrun.append_record(job, jobrun.record_of(job, start or end, end, code, sig, tail, True))
    except Exception as e:   # noqa: BLE001 - the record is a courtesy: the failure is reported all the same
        log("%s: no run record written: %s" % (unit, e))
    if result == "success":
        alert_ok(unit)
        if read_marker(unit) is None:
            print("settled")
        return
    if read_marker(unit) is None:
        timer = os.environ.get("SALA_JOB_SWEEP_TIMER") or SWEEP_TIMER
        if code == EX_CONFIG:
            why = "it exited %d: another run is no use" % EX_CONFIG
        else:
            why = flapping(unit) or flow_refusal(unit)
        if not why and uj().run(uj().systemctl_argv("--user", "is-active", "--quiet", timer), 10).returncode != 0:
            why = "%s is not active: nothing would report a retry that is lost" % timer
        if not why and write_marker(unit, iso_z(end), project_of(unit), RETRYING):
            log("%s failed: it runs once more, nothing posted yet" % unit)
            print("retry")
            return
        log("%s failed: no retry, posting now (%s)" % (unit, why or "the marker could not be written"))
    if post_failed(unit, iso_z(end), project_of(unit)):
        print("settled")


ALERT_VERBS = {"failed": alert_failed, "ok": alert_ok, "retry": alert_retry, "walled": alert_walled}


def cmd_alert(args):
    if args == ["sweep"]:
        run = alert_sweep
    elif len(args) == 2 and args[0] in ALERT_VERBS and UNIT_RE.match(args[1]) and (args[0] == "walled" or ".." not in args[1]):
        # a walled job's name may hold `..` (`a..b`, or `a.` before `.service`); UNIT_RE allows no slash and no leading dot, so it is still only a file name
        run = lambda: ALERT_VERBS[args[0]](args[1])
    else:
        print(USAGE["alert"], file=sys.stderr)
        return 2
    try:
        run()
    except Exception as e:   # fail soft: whatever went wrong, the job and the template unit do not fail for it
        log("%s: %s: %s" % (" ".join(args), type(e).__name__, e))
    return 0


# ---- check-alerts -------------------------------------------------------------------------------------------------------------------------

def cmd_check_alerts(args):
    """Every scheduled job's route, offline (no post): the project it would send, the page and agent that take it. Exit 1 lists the jobs with no route."""
    if any(a != "--quiet" for a in args):
        print(USAGE["check-alerts"], file=sys.stderr)
        return 2
    quiet = "--quiet" in args
    u = uj()
    by_key, projects, why = read_record()
    if by_key is None:
        print("sala job check-alerts: %s; nothing was checked" % why, file=sys.stderr)
        return 2
    rows, bad = [], []
    try:
        import roster
        seats = roster.Seats("job-alert")
        found = []
        for row in u.scan(u.load_repos()):
            label = row["project"] or "-"
            label = label if u.PROJECT_RE.match(label) and len(label) <= 80 else "-"
            found.append((row["service"], label, route(label, (by_key, projects, ""), seats)))
    except Exception as e:   # noqa: BLE001 - a record of a shape this version does not read must not look like "no route"
        print("sala job check-alerts: the project record or roster is not in a shape this version reads (%s: %s); nothing was checked" % (type(e).__name__, uj().one_line(str(e))[:150]), file=sys.stderr)
        return 2
    for name, label, r in found:
        if r["via"]:
            rows.append((name, label, r["page"] + (" (fallback: %s)" % r["why"] if r["via"] == "fallback" else ""), r["agent"]))
        else:
            bad.append((name, label, r["why"]))
    if not quiet:
        for name, label, page, agent in rows:
            print("%-48s %-24s -> %s, %s" % (name, label, page, agent))
    for name, label, why in bad:
        print("NO ROUTE %-39s %-24s %s" % (name, label, why))
    print("%d job(s) checked: %d with a route, %d with none%s" % (len(rows) + len(bad), len(rows), len(bad),
          "; map each label to a project page with SALA_UNIT_PROJECT_MAP, or set SALA_JOB_ALERT_FALLBACK (docs/units.md)" if bad else ""))
    return 1 if bad else 0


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
        if ck == rec["checkout"]:
            u.die("--checkout is the production checkout of %s; use a worktree" % repo, "set-alert")
        target = u.copy_in(real, ck)
    else:
        ck = u.checkout_for(rec, repo, o, "set-alert")
        target = u.copy_in(real, ck) if o.get("checkout") else real
    if not os.path.isfile(target):
        u.die("%s is not in %s (the checkout is not on a branch that has the job)" % (u.tilde(target), u.tilde(ck)), "set-alert", 1)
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
    if verb == "check-alerts":
        return cmd_check_alerts(argv[1:])
    print("usage: sala job alert failed|ok|retry UNIT | sala job alert sweep | sala job set-alert NAME | sala job check-alerts …  (sala job --help)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
