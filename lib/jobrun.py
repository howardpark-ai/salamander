#!/usr/bin/env python3
"""lib/jobrun.py — the run record: one line per run of a scheduled job, written by a wrapper around the job's own command (docs/units.md, "The run record").

Standard library only, no model call. A unit's ExecStart= is
    /usr/bin/python3 -I -S %h/salamander/lib/jobrun.py run %n -- COMMAND [ARGS…]
(`sala job add` writes it into every new job; `sala job set-record NAME|--all` into an existing one's service file in git; `sala job unset-record` takes it out.)

  run UNIT -- COMMAND…   runs COMMAND with this process's stdin, passes its stdout and stderr through as they come (to the same two descriptors), and ends with
                         COMMAND's own status: its exit code, or, when a signal ended it, the same signal on this process. When it ended, one JSON line is appended
                         to <state folder>/job-runs/<UNIT>.jsonl:
                           {"v":1,"job":…,"start":epoch,"end":epoch,"result":"ok"|"failed"|"skipped","exit":N,"summary":"…","reason":"…","item":"…"}
                         summary: the text of the last `sala-run-summary: TEXT` line the job printed, else the last line of its output, else `exit status N`.
                         `sala-run-skipped: WHY` (exit 0) makes the run `skipped`, WHY its summary.
                         item (optional): the last `sala-run-item: REF` line the job printed, when REF looks like a board item (`team/123`): the
                         item a failed run links to. Any other text is dropped, and a record without the key is as valid as one with it. reason (a failed run only): the last line of its stderr
                         (else of its output), else `exit status N` or `killed by signal N`.
  A successful run of a one-off (X-Job-Trigger=one-off in its unit, user scope) is followed by `sala job archive JOB`.
  The record is a courtesy: any error in writing it is one line on stderr, nothing else, and never changes the status the job ends with. A job whose command
  cannot be started ends 127 (a shell's code for it) and leaves a failed record.

The file keeps the last RUN_KEEP runs: once it holds more than TRIM_AT lines the oldest are dropped (under a lock on <job>.lock, by a rename), so a job that runs every two
minutes (sala-watch: 720 lines a day) cannot grow without bound. A run killed outright (SIGKILL of this process) leaves no record.

SALA_STATE_DIR (else $XDG_STATE_HOME/salamander, else ~/.local/state/salamander) is where job-runs/ lives; the web UI reads it from the same place (schedules.py).
"""
import fcntl, json, os, re, signal, subprocess, sys, threading, time

RUN_KEEP = 500                   # runs kept per job
TRIM_AT = RUN_KEEP + RUN_KEEP // 5   # the file is cut back to RUN_KEEP lines when it holds more than this many
FLAP_WINDOW_S = 24 * 60 * 60
FLAP_EPISODES = 5   # this many separate failures (each after a run that did not fail) inside the window is a fault of the job, however many good runs lie between
TEXT_MAX = 300                   # characters of the summary and of the reason
LINE_MAX = 8192                  # characters of an output line looked at (a longer line is cut)
SUMMARY_PREFIX = "sala-run-summary:"
SKIPPED_PREFIX = "sala-run-skipped:"
ITEM_PREFIX = "sala-run-item:"
ITEM_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,60}/[0-9]{1,9}$")
UNIT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_.@\\-]{0,200}$")
DIR_NAME = "job-runs"
# what `job add` and `job set-record` put in front of a job's own command; %n is the unit's name
RECORD_PREFIX = "/usr/bin/python3 -I -S %h/salamander/lib/jobrun.py run %n -- "
WRAPPED = re.compile(r"^(?:\S*/)?python3?\s+-I\s+-S\s+\S*/jobrun\.py\s+run\s+\S+\s+--\s+")
EXEC_PREFIX_CHARS = "-@:+!"      # systemd's ExecStart= prefixes: the wrapper cannot carry them, so a line with one is left alone


def state_dir():
    base = os.environ.get("SALA_STATE_DIR")
    if base:
        return base
    return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state"), "salamander")


def runs_dir():
    return os.path.join(state_dir(), DIR_NAME)


def job_of(unit):
    return unit[:-8] if unit.endswith(".service") else unit


def clip(text, n=TEXT_MAX):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n - 1] + "…"


# ---- the record file ---------------------------------------------------------------------------------------------------------------------

def append_record(job, rec):
    """Append one line to the job's file and cut the file back when it is TRIM_AT lines long; raises on any failure (the caller says so and goes on).
    The lock is on a sidecar file, <job>.lock, never on the data file: the cut replaces the data file by a rename, and a process that waited on the old
    file's lock would then append to a file nobody reads. The folder is 0700 and the files 0600 (set with chmod, whatever the umask)."""
    if not UNIT_RE.match(job):
        raise ValueError("%r is not a unit name" % job)
    d = runs_dir()
    os.makedirs(d, mode=0o700, exist_ok=True)
    if os.stat(d).st_mode & 0o777 != 0o700:
        os.chmod(d, 0o700)
    path = os.path.join(d, job + ".jsonl")
    line = json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n"
    lock = os.open(path[:-len(".jsonl")] + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        os.fchmod(lock, 0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.fchmod(fd, 0o600)
            os.write(fd, line.encode("utf-8"))
            data = b""
            if os.fstat(fd).st_size > TRIM_AT * 64:   # a record is rarely shorter than 64 bytes: a smaller file cannot have TRIM_AT lines, so most runs read nothing
                os.lseek(fd, 0, os.SEEK_SET)
                chunks = []
                while True:
                    b = os.read(fd, 1 << 20)
                    if not b:
                        break
                    chunks.append(b)
                data = b"".join(chunks)
            lines = data.splitlines(keepends=True)
            if len(lines) > TRIM_AT:
                tmp = path + ".tmp.%d" % os.getpid()
                try:
                    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
                        os.fchmod(f.fileno(), 0o600)
                        f.write(b"".join(lines[-RUN_KEEP:]))
                    os.replace(tmp, path)   # every writer holds the sidecar lock, so none appends to the file this replaces
                except BaseException:
                    try:
                        os.unlink(tmp)
                    except OSError:
                        pass
                    raise
        finally:
            os.close(fd)
    finally:
        os.close(lock)   # the lock ends with the descriptor


def read_records(job, limit=None):
    """The job's runs, newest first (at most `limit`); a line that does not parse is skipped. [] when there is no file."""
    try:
        with open(os.path.join(runs_dir(), job + ".jsonl"), "r", encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    out = []
    for raw in reversed(lines):
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if isinstance(rec, dict) and rec.get("result") in ("ok", "failed", "skipped") and isinstance(rec.get("start"), (int, float)):
            out.append(rec)
            if limit and len(out) >= limit:
                break
    return out


def failure_episodes(records, now=None):
    """How many separate failures began inside FLAP_WINDOW_S. `records`: newest first, as read_records gives them. Failed runs in a row are one failure; a skipped run is none."""
    since = (time.time() if now is None else now) - FLAP_WINDOW_S
    runs = [r for r in records if r["result"] != "skipped"]
    return sum(1 for i, r in enumerate(runs) if r["result"] == "failed" and r["start"] >= since and (i + 1 == len(runs) or runs[i + 1]["result"] != "failed"))


def failed_once(records, now=None):
    """The newest run failed, the one before it did not, and the job does not fail often: what another run is expected to mend."""
    runs = [r for r in records if r["result"] != "skipped"]
    return len(runs) > 1 and runs[0]["result"] == "failed" and runs[1]["result"] == "ok" and failure_episodes(runs, now) < FLAP_EPISODES


# ---- the wrapper -------------------------------------------------------------------------------------------------------------------------

class Tail:
    """What the run printed that the record needs: the last summary and skipped lines, the last non-blank line of the stream (and of both)."""

    def __init__(self):
        self.summary = self.skipped = self.item = self.last = self.last_err = None

    def line(self, text, is_err):
        text = text.strip()
        if not text:
            return
        if text.startswith(SUMMARY_PREFIX):
            self.summary = text[len(SUMMARY_PREFIX):].strip()
        elif text.startswith(SKIPPED_PREFIX):
            self.skipped = text[len(SKIPPED_PREFIX):].strip()
        elif text.startswith(ITEM_PREFIX):
            ref = text[len(ITEM_PREFIX):].strip()
            if ITEM_RE.match(ref):
                self.item = ref
        if is_err:
            self.last_err = text
        self.last = text


def relay(fd_in, fd_out, is_err, tail, lock):
    """Copy a pipe to the descriptor the job would have written to, as the bytes come; keep the lines for the record. A closed destination is ignored
    (the pipe is still read to its end, so the job never blocks on it)."""
    buf = b""
    alive = True
    while True:
        try:
            chunk = os.read(fd_in, 65536)
        except OSError:
            break
        if not chunk:
            break
        if alive:
            view = memoryview(chunk)
            try:
                while view:
                    n = os.write(fd_out, view)
                    view = view[n:]
            except OSError:
                alive = False
        buf += chunk
        *whole, buf = buf.split(b"\n")
        buf = buf[:LINE_MAX]
        with lock:
            for raw in whole:
                tail.line(raw[:LINE_MAX].decode("utf-8", "replace"), is_err)
    if buf:
        with lock:
            tail.line(buf.decode("utf-8", "replace"), is_err)


def record_of(job, start, end, code, sig, tail, started):
    if not started:
        result, reason = "failed", "the command could not be started"
    elif code == 0 and sig == 0:
        result, reason = ("skipped", "") if tail.skipped is not None else ("ok", "")
    else:
        result = "failed"
        reason = clip(tail.last_err or tail.last or "") or ("killed by signal %d" % sig if sig else "exit status %d" % code)
    if tail.summary:
        summary = clip(tail.summary)
    elif result == "skipped":
        summary = clip(tail.skipped) or "skipped"
    else:
        summary = clip(tail.last) or ("killed by signal %d" % sig if sig else "exit status %d" % code)
    rec = {"v": 1, "job": job, "start": round(start, 3), "end": round(end, 3), "result": result, "exit": code}
    if sig:
        rec["signal"] = sig
    rec["summary"] = summary
    if reason:
        rec["reason"] = reason
    if tail.item:
        rec["item"] = tail.item
    return rec


def is_one_off(unit):
    """Whether `job add --trigger one-off` wrote the unit: X-Job-Trigger=one-off in its file."""
    folder = os.environ.get("SALA_JOB_USER_DIR") or os.path.join(os.path.expanduser("~"), ".config", "systemd", "user")
    try:
        with open(os.path.join(folder, unit), encoding="utf-8", errors="replace") as f:
            return any(line.strip() == "X-Job-Trigger=one-off" for line in f)
    except OSError:
        return False


def archive(job):
    """`sala job archive JOB`, through bin/salamander so it runs with this box's settings; like the record, never a reason to fail the job."""
    sala = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "salamander")
    try:
        rc = subprocess.run([sala, "job", "archive", job], stdin=subprocess.DEVNULL, timeout=90).returncode
        why = "" if rc == 0 else "exit status %d" % rc
    except (OSError, subprocess.TimeoutExpired) as e:
        why = str(e)
    if why:
        print("jobrun: one-off %s ran but was not archived: %s" % (job, why), file=sys.stderr)


def cmd_run(args):
    if len(args) < 3 or args[1] != "--":
        print("usage: jobrun.py run UNIT -- COMMAND [ARGS…]", file=sys.stderr)
        return 2
    job, argv = job_of(args[0]), args[2:]
    start = time.time()
    tail, lock = Tail(), threading.Lock()
    started, code, sig = True, 0, 0
    proc = None
    try:
        proc = subprocess.Popen(argv, stdin=None, stdout=subprocess.PIPE, stderr=subprocess.PIPE, close_fds=True)
    except OSError as e:
        started, code = False, 127
        print("jobrun: cannot start %s: %s" % (argv[0], e.strerror or e), file=sys.stderr)
    if proc is not None:
        def forward(signum, _frame):   # a stop reaches the command, not only this process
            try:
                proc.send_signal(signum)
            except OSError:
                pass
        for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP, signal.SIGQUIT, signal.SIGUSR1, signal.SIGUSR2):
            signal.signal(s, forward)
        threads = [threading.Thread(target=relay, args=(proc.stdout.fileno(), 1, False, tail, lock), daemon=True),
                   threading.Thread(target=relay, args=(proc.stderr.fileno(), 2, True, tail, lock), daemon=True)]
        for t in threads:
            t.start()
        rc = proc.wait()
        for t in threads:   # a grandchild that keeps a pipe open must not hold the run up for ever: the command is done
            t.join(2.0)
        if rc < 0:
            sig = -rc
            code = 128 + sig
        else:
            code = rc
    end = time.time()
    rec = None
    try:
        with lock:
            rec = record_of(job, start, end, code, sig, tail, started)
        append_record(job, rec)
    except Exception as e:   # the record is a courtesy: never a reason to fail the job
        try:
            print("jobrun: no record written for %s: %s" % (job, e), file=sys.stderr)
        except Exception:
            pass
    if rec and rec["result"] == "ok" and is_one_off(args[0]):   # a skipped run did nothing: the job stays
        sys.stdout.flush()
        archive(job)
    if sig:
        try:
            signal.signal(sig, signal.SIG_DFL)
            os.kill(os.getpid(), sig)
        except (OSError, ValueError):   # SIGKILL's handler cannot be set; the status below is what a shell reports
            pass
        time.sleep(0.5)
    return code


# ---- the unit's ExecStart= ---------------------------------------------------------------------------------------------------------------

def unwrap(argv):
    """argv of a wrapped ExecStart (the words after `--`), else argv as it was."""
    if "--" in argv:
        i = argv.index("--")
        if any(a.endswith("/jobrun.py") for a in argv[:i]):
            return argv[i + 1:]
    return argv


def _service_span(lines):
    s = next((i for i, l in enumerate(lines) if l.strip() == "[Service]"), None)
    if s is None:
        return None
    return s, next((i for i in range(s + 1, len(lines)) if lines[i].strip().startswith("[")), len(lines))


def with_record(text):
    """The service text with its one ExecStart= run through the wrapper; everything else byte for byte. The same text when it is wrapped already.
    Raises ValueError(why) for a unit the wrapper does not fit: no [Service], a Type= that is not oneshot (a service that stays up has no runs to
    record), no ExecStart= or more than one, an ExecStart= with a systemd prefix (-, @, :, +, !)."""
    lines = text.split("\n")
    span = _service_span(lines)
    if span is None:
        raise ValueError("no [Service] section")
    s, e = span
    types = [l.strip().partition("=")[2].strip() for l in lines[s + 1:e] if l.strip().startswith("Type=")]
    if not types or types[-1] != "oneshot":
        raise ValueError("not Type=oneshot (a run is what the record is of)")
    idx = [i for i in range(s + 1, e) if lines[i].startswith("ExecStart=")]
    if len(idx) != 1:
        raise ValueError("%s ExecStart= lines (the wrapper takes exactly one)" % ("no" if not idx else len(idx)))
    value = lines[idx[0]][len("ExecStart="):]
    if WRAPPED.match(value):
        return text
    if not value.strip():
        raise ValueError("an empty ExecStart=")
    if value[0] in EXEC_PREFIX_CHARS:
        raise ValueError("its ExecStart= starts with %r, a systemd prefix the wrapper cannot carry" % value[0])
    lines[idx[0]] = "ExecStart=" + RECORD_PREFIX + value
    return "\n".join(lines)


def without_record(text):
    """with_record undone: the wrapper words taken off the ExecStart=; the same text when it is not wrapped."""
    lines = text.split("\n")
    span = _service_span(lines)
    if span is None:
        raise ValueError("no [Service] section")
    for i in range(span[0] + 1, span[1]):
        if lines[i].startswith("ExecStart=") and WRAPPED.match(lines[i][len("ExecStart="):]):
            lines[i] = "ExecStart=" + WRAPPED.sub("", lines[i][len("ExecStart="):], count=1)
    return "\n".join(lines)


def main(argv):
    if argv and argv[0] == "run":
        return cmd_run(argv[1:])
    print("usage: jobrun.py run UNIT -- COMMAND [ARGS…]   (a unit's ExecStart=; docs/units.md)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
