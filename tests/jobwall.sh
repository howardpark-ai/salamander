#!/usr/bin/env bash
# tests/jobwall.sh — job walls (lib/jobwall.py, and what `sala job` does with a walled job; docs/units.md "Walled jobs"). Nothing here runs as root or
# touches this machine: the applier's files go under $T/root (SALA_WALL_ROOT), and systemctl, systemd-sysusers, nft, ip, journalctl, systemd-run and
# userdel are stubs that log their arguments; the approved list and the code are temporary git repos; the records are a file; stackshot's client is a stub.
# What the applier reads there stands for root's own clones, and the test's user stands for root (the applier counts it as such when it is not root).
#   account  the name of a wall: job-<member>-<board>, job-ops-<board>, at most 31 characters
#   apply    units, code, the firewall rule and switches made to match the list; a second pass changes nothing; a failed read changes nothing
#   forged   a record that names another member, script, argument, sign-in name or account runs nothing
#   refused  what the list may not ask for, whoever approved it
#   trust    nothing another account can write is read or run: the owner's checkout, settings file and programs; a path others can write is refused
#   sign-ins the root-only store; a unit is handed the names of its entry and no other; a missing one keeps the job off; the model's environment; the daily cap
#   after    a walled run reported as a user job's: the run record, one retry, the failed-job item, job-ok, a one-off archived
#   sala job on/off writes the record; list reads the applier's off file; remove refuses
#   remove   the undo
#   model    contrib/job-walls/model-user.py: a member's IAM user and key, against a fake `aws` and a fake store
# Usage: bash tests/jobwall.sh   (exit 0 = pass; a few seconds). The temporary tree is locked while the suite runs and removed at its end.
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
. "$ROOT/tests/lib.sh"
# as root the applier ignores every test override and would act on this machine
[ "$(id -u)" != 0 ] || { echo "jobwall: not run as root"; exit 1; }
umask 022   # a folder its group can write is one the applier refuses, unless the group is the running one
T=$(mktemp -d "${TMPDIR:-/tmp}/sala-jobwall.XXXXXX")
exec 8< "$T"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
trap 'exec 8<&-; rm -rf "$T"' EXIT
export W=$T WROOT=$ROOT
export HOME=$T/home SALA_CONFIG=/dev/null XDG_STATE_HOME=$T/state XDG_CONFIG_HOME=$T/home/.config
export SALA_WALL_ROOT=$T/root SALA_WALL_CONFIG=$T/config.json SALA_WALL_PASSWD=$T/passwd SALA_WALL_STATE_DIR=$T/root/var/lib/sala-jobs
export SALA_WALL_SYSTEMCTL=$T/bin/systemctl SALA_WALL_SYSUSERS=$T/bin/sysusers SALA_WALL_NFT=$T/bin/nft SALA_WALL_IP=$T/bin/ip
export SALA_WALL_JOURNALCTL=$T/bin/journalctl SALA_WALL_SYSTEMD_RUN=$T/bin/systemd-run SALA_WALL_USERDEL=$T/bin/userdel
export SALA_JOB_USER_DIR=$T/u SALA_JOB_SYSTEM_DIR=$T/root/etc/systemd/system SALA_JOB_SYSTEMCTL=$T/bin/systemctl SALA_JOB_REPOS=$T/repos.tsv
export SALA_STATE_DIR=$T/state/salamander SALA_STACKSHOT_CLIENT=$T/bin/client SALA_LOG_DIR=$T/log
export SALA_RECORD_LIVE=off SALA_PROJECT_RECORD=$T/projects.json SALA_ROSTER_FILE=$T/roster.json
unset SALA_STACKSHOT_DIR SALA_JOB_RECORD SALA_UNIT_PROJECT_MAP SALA_JOB_ALERT_FALLBACK
mkdir -p "$HOME" "$T/bin" "$T/u" "$T/log" "$SALA_JOB_SYSTEM_DIR" "$XDG_CONFIG_HOME/salamander"
: > "$T/passwd"; : > "$T/repos.tsv"

# one stub for every system command, told apart by its own name
cat > "$T/bin/stub" <<'PY'
#!/usr/bin/env -S python3 -I
import glob, json, os, re, sys
T = os.environ["W"]; me = os.path.basename(sys.argv[0]); a = sys.argv[1:]
open(os.path.join(T, me + ".log"), "a").write(" ".join(a) + "\n")
def path(*p): return os.path.join(T, *p)
def names(f): return set(open(f).read().split()) if os.path.exists(f) else set()
def keep(f, s): open(f, "w").write("\n".join(sorted(s)))
if me == "systemctl":
    user = a[:1] == ["--user"]
    a = a[1:] if user else a
    verb = a[0]
    wants = path("root/etc/systemd/system/timers.target.wants")
    units = [x for x in a[1:] if x.endswith((".timer", ".service"))]
    active = names(path("active"))
    if verb == "enable":
        os.makedirs(wants, exist_ok=True)
        for u in units: open(os.path.join(wants, u), "w").close()
    elif verb in ("start", "restart"):
        keep(path("active"), active | set(units))
    elif verb in ("stop", "disable"):
        if verb == "stop" and units and units[0].endswith(".service"):   # what a run in flight still has while it is stopped
            if os.path.exists(path("stop.fail")): sys.exit("Failed to stop (test)")
            name = units[0][:-len(".service")]
            loaded = open(path("nft.loaded")).read() if os.path.exists(path("nft.loaded")) else ""
            json.dump({"rules": loaded, "code": bool(glob.glob(path("root/usr/local/lib/sala-jobs/code/*/" + name)))}, open(path("stop." + name), "w"))
        if verb == "stop" or "--now" in a: keep(path("active"), active - set(units))
        if verb == "disable":
            for u in units:
                if os.path.exists(os.path.join(wants, u)): os.unlink(os.path.join(wants, u))
    elif verb == "is-active":
        if "--quiet" in a: sys.exit(1 if os.path.exists(path("watch.off")) else 0)
        print("\n".join("active" if u in active else "inactive" for u in units))
    elif verb == "show" and "--value" in a:
        print("@1795399000")
elif me == "sysusers":
    have = [l.split(":")[0] for l in open(path("passwd")).read().split()]
    for line in open(a[0]):
        m = re.match(r"u (\S+) ", line)
        if m and m.group(1) not in have:
            n = 2000 + len(have); have.append(m.group(1))
            open(path("passwd"), "a").write("%s:x:%d:%d\n" % (m.group(1), n, os.getgid()))
elif me == "userdel":
    rows = [l for l in open(path("passwd")).read().split() if l.split(":")[0] != a[0]]
    open(path("passwd"), "w").write("".join(r + "\n" for r in rows))
elif me == "nft":
    if a[:1] == ["-f"]:
        if os.path.exists(path("nft.fail")): sys.exit("Error: nft said no")
        open(path("nft.loaded"), "w").write(open(a[1]).read())
    elif a[:1] == ["list"]:
        sys.exit(0 if os.path.exists(path("nft.loaded")) else 1)
    elif a[:1] == ["delete"] and os.path.exists(path("nft.loaded")):
        os.unlink(path("nft.loaded"))
elif me == "ip":
    print(json.dumps([{"dst": "default", "gateway": "203.0.113.1"}, {"dst": "203.0.113.0/24"}] if "-4" in a else [{"dst": "2001:db8:1::/64"}]))
elif me == "journalctl":
    if "--sync" not in a and os.path.exists(path("journal")): sys.stdout.buffer.write(open(path("journal"), "rb").read())
PY
chmod +x "$T/bin/stub"
for c in systemctl sysusers userdel nft ip journalctl systemd-run; do ln -s stub "$T/bin/$c"; done

# stackshot's client: logs its argv; refuses a switched_by that is no member (as the server does), and everything while $T/client.fail exists
cat > "$T/bin/client" <<'PY'
#!/usr/bin/env python3
import os, sys
T = os.environ["W"]; a = sys.argv[1:]
open(os.path.join(T, "client.log"), "a").write(" ".join(a) + "\n")
if os.path.exists(os.path.join(T, "client.fail")): sys.exit("stackshot: refused (test)")
if "--switched-by" in a and a[a.index("--switched-by") + 1] == "one-off finished":
    sys.exit("stackshot: switched_by 'one-off finished' is no member and no agent")
print("ok")
PY
chmod +x "$T/bin/client"

cat > "$T/run.py" <<'PY'
import contextlib, io, json, os, pwd, re, shutil, signal, socket, stat, subprocess, sys, time
T, ROOT = os.environ["W"], os.environ["WROOT"]
sys.path.insert(0, os.path.join(ROOT, "lib"))
import jobwall
bad = 0
def check(name, got, detail=""):
    global bad
    bad += not got
    print(("  ok  " if got else "  FAIL ") + name + ("" if got or not detail else " — " + str(detail)[-1500:]))
def p(*a): return os.path.join(T, *a)
def r(*a): return os.path.join(T, "root", *a)
def read(f):
    return open(f).read() if os.path.exists(f) else ""
def sh(*a, env=None, data=None):
    return subprocess.run(a, capture_output=True, text=True, env={**os.environ, **(env or {})}, input=data if data is not None else "", timeout=60)
def wall(*a, env=None, data=None): return sh(sys.executable, "-I", "-S", os.path.join(ROOT, "lib", "jobwall.py"), *a, env=env, data=data)
def sala(*a, env=None, data=None): return sh("bash", os.path.join(ROOT, "bin", "salamander"), "job", *a, env=env, data=data)
def git(d, *a): subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *a], check=True, capture_output=True)
def commit(d):
    git(d, "add", "-A"); git(d, "commit", "-qm", "t", "--allow-empty")
def put(f, text, mode=0o644):
    os.makedirs(os.path.dirname(f), exist_ok=True)
    open(f, "w").write(text); os.chmod(f, mode)

HOST = socket.gethostname().split(".")[0].lower()
def clone(a, b): subprocess.run(["git", "clone", "-q", a, b], check=True, capture_output=True)
# SRC is what was released (the remote), CODECO root's clone of it, REPO the owner's checkout: the path the list and the records name, never read
SRC, CODECO, REPO = p("released"), p("codeco"), os.path.realpath(p("repo"))
os.makedirs(SRC); git(SRC, "init", "-q", "-b", "main")
put(SRC + "/jobs/run.sh", "#!/bin/bash\necho hello\n", 0o755)
put(SRC + "/jobs/helper.py", "print()\n")
put(SRC + "/projects/secret.txt", "private\n")
put(SRC + "/other/unlisted.txt", "not listed\n")
os.makedirs(SRC + "/linked"); os.symlink("/etc/hostname", SRC + "/linked/out"); put(SRC + "/linked/run.sh", "#!/bin/bash\n", 0o755)
commit(SRC)
clone(SRC, CODECO)
clone(SRC, REPO)
put(REPO + "/jobs/run.sh", "#!/bin/bash\necho committed by the owner\n", 0o755); commit(REPO)
put(REPO + "/jobs/helper.py", "print('not committed')\n")
os.makedirs(p("listsrc")); git(p("listsrc"), "init", "-q", "-b", "main")

def job(name, **kw):
    e = {"name": name, "machine": HOST, "class": "user", "board": "demo", "member": "ann", "schedule": ["OnCalendar=*-*-* 03:00:00 UTC"], "repo": REPO,
         "script": "jobs/run.sh", "args": "--say hello --n=3,4", "sign_ins": ["mail"], "code": ["jobs"], "allow": [{"address": "198.51.100.7", "port": 9443}],
         "description": "a walled job", "lane": "none", "project": "team/demo"}
    e.update(kw)
    return e
def record(e, enabled=True, account=None, **kw):
    rec = {k: e.get(k) for k in ("name", "class", "board", "member", "args", "sign_ins", "schedule", "description", "lane", "project", "repo")}
    rec.update(script=os.path.join(e["repo"], e["script"]), trigger=e.get("trigger", "repeating"), archived=False, member_left=False,
               machines=[{"machine": HOST, "account": account or jobwall.account_of(e.get("member") or "", e["board"]), "enabled": enabled}])
    rec.update(kw)
    return rec
def publish(jobs, raw=None):
    put(p("listsrc", "list.json"), raw if raw is not None else json.dumps({"version": 1, "jobs": jobs}))
    commit(p("listsrc"))
def records(rows): put(p("records.json"), json.dumps({"jobs": rows}))

canary = job("canary")
ops = job("ops-report", **{"class": "operations", "member": "", "allow": [], "args": ""})
demand = job("by-hand", trigger="on-demand", schedule=[])
once = job("once", trigger="one-off", member="bo")
ALL = [canary, ops, demand, once]
publish(ALL)
clone(p("listsrc"), p("listco"))
records([record(e) for e in ALL])
# the applier's copy of sala is a copy, as an install makes: a checkout may hold links that lead where others can write (a .venv into a shared tool folder)
for part in ("bin", "lib"): shutil.copytree(os.path.join(ROOT, part), p("sala", part), ignore=shutil.ignore_patterns("__pycache__"))
put(p("config.json"), json.dumps({"owner": "owner-account", "salamander": p("sala"), "list_repo": p("listco"), "list_path": "list.json", "list_ref": "origin/main",
                                  "client": p("bin/client"), "clones": {REPO: CODECO}, "records": ["cat", p("records.json")], "machine": HOST, "owner_home": p("home")}), 0o600)
# as an install makes them: what root alone reads (the settings, its clones, what they fetch from) is closed to every other account
for d in (SRC, CODECO, p("listsrc"), p("listco")): os.chmod(d, 0o700)
# every job above names the sign-in "mail": each wall the cases build has one stored
for account in ("job-ann-demo", "job-ops-demo", "job-bo-demo", "job-cy-demo", "job-cy-other"):
    put(r("etc/sala-jobs/signins", account, "mail"), "stub\n", 0o600)

print("account")
check("a member's wall", jobwall.account_of("ann", "demo") == "job-ann-demo")
check("a board's operations wall", jobwall.account_of("", "demo") == "job-ops-demo")
long_a, long_b = jobwall.account_of("ann", "demo-board-with-a-long-name-a"), jobwall.account_of("ann", "demo-board-with-a-long-name-b")
check("a long name is cut to at most 31 and stays unique", len(long_a) <= 31 and len(long_b) <= 31 and long_a != long_b, (long_a, long_b))
check("a character a user name cannot hold", re.fullmatch(r"job--ann-de-mo-[0-9a-f]{12}", jobwall.account_of("ann", "de.mo")), jobwall.account_of("ann", "de.mo"))
for label, one, two in (("a hyphen in one name or the other", ("a-b", "c"), ("a", "b-c")), ("a member who reads as the operations wall", ("ops-x", "y"), ("", "x-y"))):
    check("two walls never get one user: " + label, jobwall.account_of(*one) != jobwall.account_of(*two), (jobwall.account_of(*one), jobwall.account_of(*two)))
check("the verb prints it", wall("account", "--board", "demo", "--member", "ann").stdout.strip() == "job-ann-demo")
ADDRESS = "Cy.Demo+jobs@example.invalid"      # an invited member is recorded by their address
hidden = jobwall.account_of(ADDRESS, "demo")
check("a member recorded by an address gets the board's name and a hash, and no part of the address", re.fullmatch(r"job--demo-[0-9a-f]{12}", hidden) and len(hidden) <= 31, hidden)
check("two such members get two walls", hidden != jobwall.account_of("bo@example.invalid", "demo"))

print("as root")
# guard and after run as root under the walled unit's PATH: acted out here with the user id and the run stubbed, nothing is run
seen, envs, real, real_env = [], [], (os.geteuid, pwd.getpwnam, jobwall.run), dict(os.environ)
unit_path = next(w for w in jobwall.service_text(job("x"), "job-ann-demo", "/c", []).split() if w.startswith("PATH="))[5:]
hook = {"INVOCATION_ID": "abc123", "SERVICE_RESULT": "success", "EXIT_CODE": "exited", "EXIT_STATUS": "0"}
os.environ.update(hook, PATH=unit_path, SALA_WALL_NFT="/srv/demo/o/nft", SALA_WALL_CONFIG="/srv/demo/o/c.json", GIT_SSH_COMMAND="/srv/demo/o/ssh",
                  BASH_ENV="/srv/demo/o/env", PYTHONPATH="/srv/demo/o", HOME="/srv/demo/o")
os.geteuid = lambda: 0
pwd.getpwnam = lambda n: type("P", (), {"pw_dir": "/srv/demo/o", "pw_uid": 1, "pw_gid": 1})()
jobwall.run = lambda argv, timeout=60, data=None, env=None: (seen.append(argv), envs.append(env))
try:
    with contextlib.redirect_stdout(io.StringIO()):
        jobwall.main(["account", "--board", "demo"])
    started = dict(os.environ)
    jobwall.as_owner({"owner": "o", "client": "/usr/bin/true"}, ["/usr/bin/true"])
finally:
    os.geteuid, pwd.getpwnam, jobwall.run = real
    os.environ.clear(); os.environ.update(real_env)
check("as root, only what systemd hands a hook is kept of the environment it was started with",
      started == dict(hook, PATH=jobwall.ROOT_PATH, HOME="/root", LANG="C.UTF-8"), started)
check("the owner is reached through runuser by its full path", seen and os.path.isabs(seen[0][0]) and seen[0][0].endswith("/runuser"), (seen, unit_path))
env = envs[0] if envs else {}
check("nothing of the owner's is on the PATH there", env.get("PATH") and not [d for d in env["PATH"].split(":") if d.startswith("/srv/demo")], env)
check("nor is a settings file, a stackshot checkout or a uv of the owner's used", (env.get("SALA_CONFIG"), env.get("SALA_STACKSHOT_CLIENT"), env.get("SALA_STACKSHOT_DIR"), env.get("SALA_STACKSHOT_UV"), env.get("PYTHONNOUSERSITE"))
      == ("/dev/null", "/usr/bin/true", "", "/usr/local/lib/sala-jobs/tools/uv", "1") and env.get("HOME") == "/srv/demo/o" and not {"BASH_ENV", "PYTHONPATH", "SALA_ROOT"} & set(env), env)

print("apply")
q = wall("apply")
check("the first pass succeeds", q.returncode == 0, q.stdout + q.stderr)
unit = r("etc/systemd/system/canary.service")
s = read(unit)
for line in ("User=job-ann-demo", "Group=job-ann-demo", "ProtectHome=yes", "ProtectProc=invisible", "ProtectSystem=strict", "PrivateTmp=yes", "NoNewPrivileges=yes",
             "StateDirectory=sala-jobs/job-ann-demo", "InaccessiblePaths=-/run/tailscale", "X-Sala-Wall=job-ann-demo", "Type=oneshot",
             "ExecStartPre=+/usr/bin/python3 -I -S /usr/local/lib/sala-jobs/jobwall.py guard canary",
             "ExecStopPost=+/usr/bin/python3 -I -S /usr/local/lib/sala-jobs/jobwall.py after canary"):
    check("canary.service has " + line, line in s.splitlines(), s)
code = r("usr/local/lib/sala-jobs/code/job-ann-demo/canary")
check("ExecStart is the copied script and its arguments, each quoted", 'ExecStart="%s/jobs/run.sh" "--say" "hello" "--n=3,4"' % code in s.splitlines(), s)
check("the listed code is copied", os.path.isfile(code + "/jobs/run.sh") and os.path.isfile(code + "/jobs/helper.py"))
check("nothing else of the repo is", not os.path.exists(code + "/projects") and not os.path.exists(code + "/other"))
check("the code is the released one, not the owner's checkout", read(code + "/jobs/run.sh") == "#!/bin/bash\necho hello\n" and read(code + "/jobs/helper.py") == "print()\n",
      read(code + "/jobs/run.sh") + read(code + "/jobs/helper.py"))
check("the copy is not readable by others", stat.S_IMODE(os.stat(code + "/jobs/run.sh").st_mode) == 0o750 and stat.S_IMODE(os.stat(code).st_mode) == 0o750)
check("the operations job runs as the board's operations user", "User=job-ops-demo" in read(r("etc/systemd/system/ops-report.service")))
check("an on-demand job has a service and no timer", os.path.isfile(r("etc/systemd/system/by-hand.service")) and not os.path.exists(r("etc/systemd/system/by-hand.timer")))
active = set(read(p("active")).split())
check("the timers are enabled and started", {"canary.timer", "ops-report.timer", "once.timer"} <= active and os.path.exists(r("etc/systemd/system/timers.target.wants/canary.timer")), active)
check("no job is off", not os.listdir(r("var/lib/sala-jobs/off")) if os.path.isdir(r("var/lib/sala-jobs/off")) else True)
rules = read(p("nft.loaded"))
uid = next(l.split(":")[2] for l in read(p("passwd")).split() if l.startswith("job-ann-demo:"))
check("only a wall user's packets meet the rule", re.search(r"meta skuid \{ [0-9, ]*\b%s\b[0-9, ]* \} jump wall" % uid, rules) and "policy accept" in rules, rules)
check("DNS and the listed address and port are allowed", "th dport 53 accept" in rules and "meta skuid %s ip daddr 198.51.100.7 meta l4proto { tcp, udp } th dport 9443 accept" % uid in rules, rules)
check("this machine, the tailnet and the networks it is on are refused",
      "fib daddr type { local, broadcast, multicast, anycast } reject" in rules and "100.64.0.0/10" in rules and "203.0.113.0/24" in rules and "2001:db8:1::/64" in rules and "192.168.0.0/16" in rules, rules)

put(p("systemctl.log"), ""); put(p("nft.log"), "")
q = wall("apply")
check("a second pass says and changes nothing", q.returncode == 0 and not q.stdout.strip() and "daemon-reload" not in read(p("systemctl.log"))
      and "restart" not in read(p("systemctl.log")) and "-f" not in read(p("nft.log")), q.stdout + read(p("systemctl.log")) + read(p("nft.log")))
os.unlink(p("nft.loaded"))
wall("apply")
check("a flushed rule is loaded again", os.path.exists(p("nft.loaded")))

print("switch")
off = r("var/lib/sala-jobs/off/canary")
records([record(canary, enabled=False)] + [record(e) for e in ALL[1:]])
q = wall("apply")
check("a record switched off stops the timer and writes the off file", os.path.exists(off) and "canary.timer" not in read(p("active")).split(), q.stdout)
check("its units stay", os.path.exists(unit) and "ConditionPathExists=!/var/lib/sala-jobs/off/canary" in read(r("etc/systemd/system/canary.timer")))
records([record(e) for e in ALL])
wall("apply")
check("switched on again", not os.path.exists(off) and "canary.timer" in read(p("active")).split())
records([record(e) for e in ALL[1:]])
wall("apply")
check("no record: off", os.path.exists(off) and "canary.timer" not in read(p("active")).split())
records([record(e) for e in ALL]); wall("apply")

print("a member recorded by an address")
invited = job("invited", member=ADDRESS, sign_ins=[])
publish(ALL + [invited]); records([record(e) for e in ALL + [invited]])
put(p("client.log"), "")
q = wall("apply")
made = read(r("etc/systemd/system/invited.service"))
check("their job is walled, under the account with no address in it", q.returncode == 0 and "User=" + hidden in made.splitlines() and os.path.isfile(r("usr/local/lib/sala-jobs/code", hidden, "invited/jobs/run.sh")), q.stdout + made)
def spelled():      # everything the applier wrote, printed or posted, file names included
    out = q.stdout + q.stderr + read(p("client.log")) + read(p("passwd"))
    for base in (r("etc"), r("var"), r("usr")):
        for d, _, files in os.walk(base):
            out += d + " ".join(files) + "".join(read(os.path.join(d, f)) for f in files)
    return out.lower()
check("no unit, path, account or log spells the address", "cy.demo" not in spelled() and "example.invalid" not in spelled())
publish(ALL); records([record(e) for e in ALL]); wall("apply"); wall("apply")

print("a member who leaves")
put(p("systemctl.log"), "")
records([record(canary, member_left=True)] + [record(e) for e in ALL[1:]])
q = wall("apply")
log = read(p("systemctl.log")).splitlines()
check("their job is off, and its run in flight is stopped with its timer", q.returncode == 0 and os.path.exists(off) and "stop canary.service" in log and "canary.timer" not in read(p("active")).split(), log)
check("nobody else's run is", not [l for l in log if l.startswith("stop ") and l.endswith(".service") and l != "stop canary.service"], log)
put(p("stop.fail"), "")
q = wall("apply")
check("a run that was not stopped is said, and tried again", "canary: its member left and its run was not stopped" in q.stdout and "stop canary.service" in read(p("systemctl.log")), q.stdout)
os.unlink(p("stop.fail"))
records([record(e) for e in ALL]); wall("apply"); wall("apply")

print("forged records")
before = read(unit)
for label, kw in (("another member", {"member": "bo"}), ("another board", {"board": "other"}), ("another script", {"script": REPO + "/jobs/helper.py"}),
                  ("another repo", {"repo": "/tmp"}), ("other arguments", {"args": "--all"}), ("another sign-in name", {"sign_ins": ["mail", "bank"]}),
                  ("another class", {"class": "operations"}), ("a member who left", {"member_left": True}),
                  ("the account hp", {"account": "hp"}), ("the account root", {"account": "root"}), ("another wall's account", {"account": "job-bo-demo"})):
    records([record(canary, **kw)] + [record(e) for e in ALL[1:]])
    q = wall("apply")
    check(label + ": off, and the unit is the list's still",
          os.path.exists(off) and "canary.timer" not in read(p("active")).split() and read(unit) == before and "differs from the list" in q.stdout, q.stdout)
    records([record(e) for e in ALL]); wall("apply")
rogue = job("rogue")
records([record(e) for e in ALL] + [record(rogue)])
q = wall("apply")
check("a record the list does not hold builds nothing and is printed", not os.path.exists(r("etc/systemd/system/rogue.service")) and "rogue: a record names a wall account" in q.stdout, q.stdout)
records([record(canary, schedule=["OnCalendar=minutely"], description="other words")] + [record(e) for e in ALL[1:]])
q = wall("apply")
check("another schedule in the record is printed and the list's is used", not os.path.exists(off) and "OnCalendar=*-*-* 03:00:00 UTC" in read(r("etc/systemd/system/canary.timer"))
      and "differs from the list; the list's is used" in q.stdout, q.stdout)
records([record(e) for e in ALL])

print("a failed read changes nothing")
def snapshot():
    out = {}
    for base in (r("etc"), r("var"), r("usr")):
        for d, _, files in os.walk(base):
            for f in files:
                out[os.path.join(d, f)] = read(os.path.join(d, f))
    return out
wall("apply")
had = snapshot()
os.rename(p("records.json"), p("records.away"))
q = wall("apply")
check("records not read: exit 1, nothing changed", q.returncode == 1 and snapshot() == had and "nothing was changed" in q.stdout, q.stdout)
os.rename(p("records.away"), p("records.json"))
publish(None, raw="{not json")
q = wall("apply")
check("list not JSON: exit 1, nothing changed", q.returncode == 1 and snapshot() == had, q.stdout)
publish(ALL)

print("refused by the applier whatever the list says")
put(p("home/.config/systemd/user/has-user-timer.timer"), "")
put(r("etc/systemd/system/theirs.service"), "[Service]\nExecStart=/bin/true\n")
put(r("usr/lib/systemd/system/packaged.timer"), "")
refused = {
    "srv": job("srv", **{"class": "server"}), "private": job("private", code=["projects"], script="projects/secret.txt"),
    "context": job("context", code=["jobs", "context"]), "handoffs": job("handoffs", code=["a/handoffs"]), "out": job("out", code=[".."]),
    "whole": job("whole", code=["."]), "outside-code": job("outside-code", script="other/unlisted.txt"), "link": job("link", code=["linked"], script="linked/run.sh"),
    "adb": job("adb", allow=[{"address": "127.0.0.1", "port": 5037}]), "webport": job("webport", allow=[{"address": "127.0.0.1", "port": 8443}]),
    "hostname-allow": job("hostname-allow", allow=[{"address": "example.com", "port": 443}]),
    "inject": job("inject", schedule=["OnCalendar=daily\nExecStart=/bin/true"]), "desc": job("desc", description="a\nUser=root"),
    "has-user-timer": job("has-user-timer"), "theirs": job("theirs"), "packaged": job("packaged"), "twice": job("twice"),
}
publish(ALL + list(refused.values()) + [job("twice"), job("elsewhere", machine="otherbox")])
records([record(e) for e in ALL] + [record(e) for e in refused.values() if e["name"] != "desc"])
q = wall("apply")
for name in refused:
    check(name + " is refused", (name + ": refused: ") in q.stdout and not (read(r("etc/systemd/system", name + ".service")).startswith("# written by sala jobwall")), q.stdout)
check("another machine's job is left to that machine", not os.path.exists(r("etc/systemd/system/elsewhere.service")) and "elsewhere" not in q.stdout)
check("the other jobs still run", q.returncode == 0 and "canary.timer" in read(p("active")).split())
check("someone else's unit is left alone", read(r("etc/systemd/system/theirs.service")) == "[Service]\nExecStart=/bin/true\n")
publish(ALL); records([record(e) for e in ALL]); wall("apply")

print("a job refused on a pass, or taken out while it runs")
# alone in its wall, so only this job keeps its user in the rule
solo = job("solo", member="cy", allow=[{"address": "198.51.100.9", "port": 9443}])
def with_solo(e, **kw):
    publish(ALL + ([e] if e else [])); records([record(x) for x in ALL] + [record(e or solo)])
    return wall("apply", **kw)
def account_uid(account):
    return next((l.split(":")[2] for l in read(p("passwd")).split() if l.startswith(account + ":")), "none")
def walled(rules, uid): return uid in (rules.split("\n", 1)[0].split()[2:] if rules else [])
def allowed(uid): return "meta skuid %s ip daddr 198.51.100.9 " % uid in read(p("nft.loaded"))
def stopped(name): return json.loads(read(p("stop." + name)) or '{"rules": "", "code": false}')
def kept(label, q):
    check(label + ": its units and code stay, switched off",
          q.returncode == 0 and read(solo_unit) == had_solo and os.path.isfile(r("etc/systemd/system/solo.timer")) and os.path.isfile(solo_code + "/jobs/run.sh")
          and os.path.exists(solo_off) and "solo.timer" not in read(p("active")).split() and "solo: removed" not in q.stdout, q.stdout)
    check(label + ": its user stays in the firewall rule", walled(read(p("nft.loaded")), solo_uid), read(p("nft.loaded")))
with_solo(solo)
solo_unit, solo_off = r("etc/systemd/system/solo.service"), r("var/lib/sala-jobs/off/solo")
solo_code, solo_uid, had_solo = r("usr/local/lib/sala-jobs/code/job-cy-demo/solo"), account_uid("job-cy-demo"), read(solo_unit)
check("it is built", had_solo and allowed(solo_uid) and "solo.timer" in read(p("active")).split())
q = with_solo(dict(solo, code=["jobs", "not-released"]))
kept("code not read this pass", q)
check("code not read this pass: the listed address is still allowed", allowed(solo_uid), read(p("nft.loaded")))
q = with_solo(solo)
check("the next good pass switches it on", not os.path.exists(solo_off) and "solo.timer" in read(p("active")).split(), q.stdout)
put(p("home/.config/systemd/user/solo.timer"), "")
q = with_solo(solo)
kept("refused outright", q)
check("refused outright: only DNS is left to it", not allowed(solo_uid), read(p("nft.loaded")))
os.unlink(p("home/.config/systemd/user/solo.timer"))
with_solo(solo)
put(p("stop.fail"), "")
q = with_solo(None)
kept("taken out and not stopped", q)
os.unlink(p("stop.fail"))
q = with_solo(None)
check("taken out: the run is stopped while its code and its rule are still there",
      walled(stopped("solo")["rules"], solo_uid) and stopped("solo")["code"], (q.stdout, read(p("systemctl.log"))[-600:]))
check("and then removed, from the rule too", not os.path.exists(solo_unit) and not os.path.exists(solo_code) and not walled(read(p("nft.loaded")), solo_uid), q.stdout)
with_solo(solo)
os.unlink(p("stop.solo")) if os.path.exists(p("stop.solo")) else None
q = with_solo(dict(solo, board="other"))
check("moved to another wall: the run under the old user is stopped first",
      walled(stopped("solo")["rules"], solo_uid) and "User=job-cy-other" in read(solo_unit).splitlines(), q.stdout + read(solo_unit))
publish(ALL); records([record(e) for e in ALL]); wall("apply")

print("every value of the list is held to a rule")
FIELDS = ("name", "machine", "class", "board", "member", "trigger", "schedule", "repo", "script", "args", "sign_ins", "code", "address", "port", "description",
          "lane", "project")
NUL = chr(0) + "ExecStartPre=+/bin/false"
BAD = (("a NUL", NUL), ("a newline", "\n"), ("a line of its own", "\nUser=root"), ("a return", "\r"), ("a tab", "\t"), ("an escape", chr(27)),
       ("a line separator", chr(0x2028)), ("a specifier", "%h"), ("a quote", '"'), ("an apostrophe", "'"), ("a backslash", "\\"), ("a variable", "$X"), ("a step up", "/../x"))
def bad_entry(field, payload):
    e = dict(solo)
    if field in ("schedule", "sign_ins", "code"): e[field] = e[field] + [e[field][0] + payload]   # one bad item beside a good one
    elif field == "address": e["allow"] = [{"address": "198.51.100.9" + payload, "port": 9443}]
    elif field == "port": e["allow"] = [{"address": "198.51.100.9", "port": "9443" + payload}]
    else: e[field] = e.get(field, "repeating" if field == "trigger" else "") + payload
    return e
# a description is prose: it is escaped where it is written, not refused (checked below). A member is the name as the record has it: it is written nowhere,
# and the account name is made from a hash of it
PROSE = ("a specifier", "a quote", "an apostrophe", "a backslash", "a variable")
for field in FIELDS:
    free = {"description": PROSE, "member": PROSE + ("a step up",)}.get(field, ())
    through = [label for label, payload in BAD if label not in free and not jobwall.refusals(bad_entry(field, payload), {})]
    check(field + " holds none of them", not through, through)
odd = [jobwall.account_of("ann" + payload, "demo") for label, payload in BAD]
check("a member name of any shape gives a plain account name with nothing of it", all(re.fullmatch(r"job--demo-[0-9a-f]{12}", n) for n in odd), odd)
plain = dict(solo, schedule=["OnCalendar=Mon..Fri *-*-* 03:00:00"], description="caf" + chr(0xE9) + " report (weekly): a+b, c/d " + chr(0x2014) + " done...", args="")
check("and plain values pass", not jobwall.refusals(solo, {}) and not jobwall.refusals(plain, {}), jobwall.refusals(solo, {}) + jobwall.refusals(plain, {}))

with_solo(solo)
solo_timer, rules_file = r("etc/systemd/system/solo.timer"), r("var/lib/sala-jobs/nft.rules")
def installed(): return read(solo_unit), read(solo_timer), read(rules_file), os.path.isfile(solo_code + "/jobs/run.sh"), os.path.exists(solo_off), "solo.timer" in read(p("active")).split()
had = installed()
check("the job runs", had[0] and had[3] and not had[4] and had[5], had[3:])
for field in FIELDS:
    publish(ALL + [bad_entry(field, NUL)])
    q = wall("apply")
    check(field + " with a NUL: refused, and the running job is not touched", q.returncode == 0 and "refused" in q.stdout and installed() == had,
          (q.stdout + q.stderr)[-700:])
    publish(ALL + [solo]); wall("apply")
publish(ALL + [bad_entry("description", "\n")]); records([record(e) for e in ALL] + [record(solo, enabled=False)])
q = wall("apply")
check("a refused entry's job is still switched off by its record", os.path.exists(solo_off) and "solo.timer" not in read(p("active")).split() and read(solo_unit) == had[0], q.stdout)
records([record(e) for e in ALL] + [record(solo)]); wall("apply")
check("and is not switched on while the entry is refused", os.path.exists(solo_off) and "solo.timer" not in read(p("active")).split())
publish(ALL + [solo]); wall("apply")
check("a good entry switches it on again", installed() == had, installed()[3:])
publish(ALL); records([record(e) for e in ALL]); wall("apply")

print("ordinary punctuation in a description")
text = "Ann's \"weekly\" report: 100% of %h, %% and %n, $HOME ${USER} `id` a\\b; #1 & (more)"
said = dict(solo, description=text)
check("it is not refused", not jobwall.refusals(said, {}), jobwall.refusals(said, {}))
q = with_solo(said)
for f in (solo_unit, r("etc/systemd/system/solo.timer")):
    check(os.path.basename(f) + ": one Description= line, every % doubled",
          [l for l in read(f).splitlines() if l.startswith("Description=")] == ["Description=" + text.replace("%", "%%")], q.stdout + read(f))
check("and the job is on", not os.path.exists(solo_off) and "solo.timer" in read(p("active")).split(), q.stdout)
for label, bad_text in (("a last backslash, which would join the next line to it", "ends in \\"), ("a last backslash before a space", "ends in \\ "),
                        ("a newline", "a\nExecStart=/bin/true"), ("a NUL", "a" + chr(0)), ("a step up", "a/../b")):
    check("still refused: " + label, jobwall.refusals(dict(solo, description=bad_text), {}))
# systemd's own parser reads the unit the applier writes (--test: it prints what it loaded and starts nothing)
systemd = "/usr/lib/systemd/systemd"
os.makedirs(p("parse"), exist_ok=True)
put(p("parse", "default.target"), "[Unit]\nWants=solo.service\n")
put(p("parse", "solo.service"), read(solo_unit))
q = sh(systemd, "--test", "--system", "--no-pager", env={"SYSTEMD_UNIT_PATH": p("parse")}) if os.path.exists(systemd) else None
if q and "Description:" in q.stdout:
    got = q.stdout.split("Unit solo.service:", 1)[-1].split("Description: ", 1)[-1].split("\n", 1)[0]
    check("systemd reads the description as the list has it", got == text, (got, text))
else:
    print("  skip: systemd cannot load units in test mode on this box")
publish(ALL); records([record(e) for e in ALL]); wall("apply")

print("a rejected job raises an alert, once")
def posts(word="job-failed"): return [l.split()[1] for l in read(p("client.log")).splitlines() if l.startswith(word + " ")]
def quiet(): put(p("client.log"), "")
def passes(n=2):
    return [wall("apply") for _ in range(n)][0]
passes(1)      # whatever the cases above left rejected is closed
quiet()
new = job("newbie", code=["projects"], script="projects/secret.txt")
publish(ALL + [new]); records([record(e) for e in ALL] + [record(new)])
q = wall("apply", "--dry-run")
check("a dry run posts nothing", not posts(), read(p("client.log")))
q = passes()
check("a newly listed job that is refused is posted once over two passes", posts() == ["sala-wall-refused-newbie.service"], q.stdout + q.stderr + read(p("client.log")))
check("its reason is on the run record", "its code paths" in read(p("state/salamander/job-runs/sala-wall-refused-newbie.jsonl")))
quiet()
publish(ALL + [job("newbie")]); records([record(e) for e in ALL] + [record(job("newbie"))])
q = passes()
check("accepted again: closed once", posts("job-ok") == ["sala-wall-refused-newbie.service"] and not posts(), q.stdout + read(p("client.log")))
quiet()
publish(ALL + [job("newbie", code=["jobs", "not-released"])])
q = passes()
check("code not in the released commit: posted once", posts() == ["sala-wall-refused-newbie.service"], q.stdout + read(p("client.log")))
publish(ALL); records([record(e) for e in ALL]); quiet()
q = passes()
check("taken out of the list: closed", posts("job-ok") == ["sala-wall-refused-newbie.service"], q.stdout + read(p("client.log")))
quiet()
records([record(canary, args="--all")] + [record(e) for e in ALL[1:]] + [record(job("rogue")), record(job("gone"), archived=True)])
q = passes()
check("a record that is rejected, differing or not listed, is posted once; an archived one is not",
      sorted(posts()) == ["sala-wall-refused-canary.service", "sala-wall-refused-rogue.service"], q.stdout + read(p("client.log")))
records([record(e) for e in ALL]); quiet()
passes()
check("and both are closed once they are right", sorted(posts("job-ok")) == ["sala-wall-refused-canary.service", "sala-wall-refused-rogue.service"], read(p("client.log")))
quiet()
put(p("config.json.good"), read(p("config.json")))
put(p("config.json"), json.dumps(dict(json.loads(read(p("config.json"))), salamander=p("no-checkout"))), 0o600)
publish(ALL + [new]); records([record(e) for e in ALL] + [record(new)])
q = wall("apply")
put(p("config.json"), read(p("config.json.good")), 0o600)
passes()
check("an alert that could not be run is tried at the next pass", posts() == ["sala-wall-refused-newbie.service"], q.stdout + read(p("client.log")))
publish(ALL); records([record(e) for e in ALL]); wall("apply")

def held(unit): return os.path.exists(p("state/salamander/failed/" + unit))
def alerted(name): return os.path.exists(r("var/lib/sala-jobs/alerted/" + name))
mine = "sala-wall-refused-newbie.service"
with_new, with_fixed = ALL + [new], ALL + [job("newbie")]
def listed(entries): publish(entries); records([record(e) for e in ALL] + [record(e) for e in entries if e["name"] not in [a["name"] for a in ALL]])
def refusing(on):
    if on: put(p("client.fail"), "")
    else: os.remove(p("client.fail"))
listed(with_new); refusing(True); quiet(); passes()
check("a post that was refused is made again at the next pass", posts() == [mine, mine], read(p("client.log")))
refusing(False); quiet(); passes()
check("and once stackshot takes it, no more", posts() == [mine], read(p("client.log")))
listed(with_fixed); refusing(True); quiet(); passes()
check("a close that was refused is made again at the next pass, and its note stays", posts("job-ok") == [mine, mine] and alerted("newbie") and held(mine), read(p("client.log")))
refusing(False); quiet(); passes()
check("and once it is taken: closed, the note gone", posts("job-ok") == [mine] and not alerted("newbie") and not held(mine), read(p("client.log")))
listed(with_new); refusing(True); wall("apply"); listed(with_fixed); quiet(); passes(); refusing(False)
check("a rejection gone before its post was taken leaves nothing to post later", not held(mine) and not alerted("newbie") and not posts(), read(p("client.log")))
for name in ("two..dots", "ends."):
    dotted = job(name, code=["projects"], script="projects/secret.txt")
    listed(ALL + [dotted]); quiet(); passes()
    check(name + ": a refused job with these dots is posted once", posts() == ["sala-wall-refused-%s.service" % name], read(p("client.log")))
    listed(ALL); quiet(); passes()
    check(name + ": and closed", posts("job-ok") == ["sala-wall-refused-%s.service" % name], read(p("client.log")))

print("an entry whose name is no text")
for label, bad_name in (("a list", ["x"]), ("an object", {"a": 1})):
    quiet()
    broken = dict(job("broken"), name=bad_name)
    publish(ALL + [broken]); records([record(canary, enabled=False)] + [record(e) for e in ALL[1:]])
    q = passes()
    check(label + ": refused, no crash, and the other entries still apply",
          q.returncode == 0 and ": refused: its name is not a job name" in q.stdout and os.path.exists(off) and "canary.timer" not in read(p("active")).split(), (q.stdout + q.stderr)[-900:])
    check(label + ": posted once, for the bad entry alone", len(posts()) == 1 and posts()[0].startswith("sala-wall-refused-entry-"), read(p("client.log")))
    publish(ALL); records([record(e) for e in ALL]); quiet(); wall("apply")
    check(label + ": closed when the entry is gone", len(posts("job-ok")) == 1, read(p("client.log")))

print("a record of the wrong shape")
records([record(canary, sign_ins=5)] + [record(e) for e in ALL[1:]] + [{"name": ["x"]}, "not a record", {"name": "zz\nfake: line", "machines": [{"machine": HOST, "account": "job-x"}]}])
q = wall("apply")
check("no crash, and its job is off", q.returncode == 0 and os.path.exists(off) and "ops-report.timer" in read(p("active")).split(), q.stdout + q.stderr[-600:])
check("a name that is no job name is not printed", "fake: line" not in q.stdout, q.stdout)
records([record(canary, machines=3)] + [record(e) for e in ALL[1:]])
q = wall("apply")
check("machines of the wrong shape: off", q.returncode == 0 and os.path.exists(off), q.stdout + q.stderr[-600:])
for label, row in (("a row that is no row", "not a record"), ("a row with no name", {"machines": []}), ("sign-ins that are no list", record(demand, sign_ins=5)),
                   ("a machine that is no row", {"name": "elsewhere", "machines": ["x"]})):
    records([record(e) for e in ALL]); wall("apply")
    records([record(canary, enabled=False), row] + [record(e) for e in ALL[1:] if not (isinstance(row, dict) and row.get("name") == e["name"])])
    q = wall("apply")
    check("another job's switch-off still applies beside " + label, q.returncode == 0 and os.path.exists(off) and "canary.timer" not in read(p("active")).split(), (q.stdout + q.stderr)[-600:])
records([record(e) for e in ALL]); wall("apply")
check("a job name with a newline is no argument", wall("guard", "canary\n").returncode == 2)

print("the list's repo not fetched")
url = subprocess.run(["git", "-C", p("listco"), "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
git(p("listco"), "remote", "set-url", "origin", "https://127.0.0.1:1/list")      # nothing listens there
records([record(canary, enabled=False)] + [record(e) for e in ALL[1:]])
q = wall("apply")
check("exit 1, and the last fetched list still switches", q.returncode == 1 and os.path.exists(off) and "canary.timer" not in read(p("active")).split(), q.stdout)
check("status.json says so", "not fetched" in read(r("var/lib/sala-jobs/status.json")), read(r("var/lib/sala-jobs/status.json")))
git(p("listco"), "remote", "set-url", "origin", url)
records([record(e) for e in ALL])
q = wall("apply")
check("fetched again: exit 0, and the line is gone", q.returncode == 0 and "not fetched" not in read(r("var/lib/sala-jobs/status.json")), q.stdout)

print("nothing another account can write is read or run")
had = snapshot()
@contextlib.contextmanager
def open_to_all(path):
    mode = stat.S_IMODE(os.stat(path).st_mode)
    os.chmod(path, mode | 0o002)
    try:
        yield
    finally:
        os.chmod(path, mode)
put(p("sala-copy/bin/salamander"), "#!/bin/bash\n", 0o755)
def config_with(**kw): put(p("config.json"), json.dumps(dict(json.loads(read(p("config.json.good"))), **kw)), 0o600)
for label, path, extra in (("the settings file", p("config.json"), {}), ("a file of the list's clone", p("listco/list.json"), {}),
                           ("the list's clone's git settings", p("listco/.git/config"), {}), ("a folder of sala", p("sala-copy/bin"), {"salamander": p("sala-copy")}),
                           ("stackshot's client", p("bin/client"), {}), ("what the records command reads", p("records.json"), {})):
    config_with(**extra)
    with open_to_all(path):
        q = wall("apply")
    check(label + " others can write: exit 1, nothing changed", q.returncode == 1 and snapshot() == had and "can be changed by another account" in q.stdout
          and "nothing was changed" in q.stdout, q.stdout + q.stderr[-600:])
config_with()
def code_refused(label, q, why):
    check(label + ": its jobs are refused, their units stay, switched off",
          q.returncode == 0 and "canary: refused: " in q.stdout and why in q.stdout and read(unit) == had[unit] and os.path.exists(off) and "canary.timer" not in read(p("active")).split(),
          q.stdout + q.stderr[-600:])
    config_with(); wall("apply")
with open_to_all(CODECO + "/jobs/run.sh"):
    q = wall("apply")
code_refused("a file of the code's clone others can write", q, "can be changed by another account")
config_with(clones={})
code_refused("a repo with no clone", wall("apply"), "no root-owned clone")
config_with(clones={REPO: p("nowhere")})
code_refused("a clone that is not there", wall("apply"), "is no clone")
put(CODECO + "/.git/objects/info/alternates", REPO + "/.git/objects\n")
q = wall("apply")
os.unlink(CODECO + "/.git/objects/info/alternates")
code_refused("a clone that borrows another repo's objects", q, "borrows")
os.makedirs(p("shared")); os.chmod(p("shared"), 0o777)
clone(SRC, p("shared/released"))
git(CODECO, "remote", "set-url", "origin", p("shared/released"))
q = wall("apply")
git(CODECO, "remote", "set-url", "origin", SRC)
code_refused("a clone that fetches from a folder others can write", q, "can be changed by another account")
os.symlink(p("shared/released/jobs/run.sh"), CODECO + "/.git/way-out")
q = wall("apply")
os.unlink(CODECO + "/.git/way-out")
code_refused("a link that leads where others can write", q, "can be changed by another account")

@contextlib.contextmanager
def readable(path):
    mode = stat.S_IMODE(os.stat(path).st_mode)
    os.chmod(path, mode | (0o005 if os.path.isdir(path) else 0o004))
    try:
        yield
    finally:
        os.chmod(path, mode)
had = snapshot()
for label, path in (("the settings file", p("config.json")), ("the list's clone", p("listco")), ("what the list's clone fetches from", p("listsrc"))):
    with readable(path):
        q = wall("apply")
    check(label + " others can read, a walled job among them: exit 1, nothing changed", q.returncode == 1 and snapshot() == had and "can be read by another account" in q.stdout
          and "nothing was changed" in q.stdout, q.stdout + q.stderr[-600:])
for label, path in (("a code clone", CODECO), ("what a code clone fetches from", SRC)):
    with readable(path):
        q = wall("apply")
    code_refused(label + " others can read", q, "can be read by another account")

# a link is followed hop by hop, and a folder it leads to is checked like the tree it is in
for d in ("elsewhere", "linked-folder", "linked-hop", "linked-gone", "linked-fine"): os.makedirs(p(d))
put(p("elsewhere/loose"), "x"); os.chmod(p("elsewhere/loose"), 0o666)
os.symlink(p("elsewhere"), p("linked-folder/out"))
check("a link to a folder that holds a file others can write is refused", "elsewhere/loose can be changed" in jobwall.unsafe(p("linked-folder"), tree=True), jobwall.unsafe(p("linked-folder"), tree=True))
put(p("kept-file"), "x")
os.symlink(p("kept-file"), p("shared/middle"))
os.symlink(p("shared/middle"), p("linked-hop/a"))
check("a chain of links with a middle hop in a folder others can write is refused", "shared can be changed" in jobwall.unsafe(p("linked-hop"), tree=True)
      and "shared can be changed" in jobwall.unsafe(p("linked-hop/a")), (jobwall.unsafe(p("linked-hop"), tree=True), jobwall.unsafe(p("linked-hop/a"))))
os.makedirs(p("sticky")); os.chmod(p("sticky"), 0o1777)
os.symlink(p("sticky/nothing"), p("linked-gone/a"))
check("a link to a name anyone could make is refused", "sticky" in jobwall.unsafe(p("linked-gone"), tree=True), jobwall.unsafe(p("linked-gone"), tree=True))
os.makedirs(p("fine/sub")); put(p("fine/sub/f"), "x")
os.symlink("../fine", p("linked-fine/folder")); os.symlink("folder/sub/f", p("linked-fine/file")); os.symlink(".", p("fine/sub/itself"))
check("links that lead only where root alone can write pass", not jobwall.unsafe(p("linked-fine"), tree=True), jobwall.unsafe(p("linked-fine"), tree=True))
os.symlink("round", p("linked-gone/round"))
os.unlink(p("linked-gone/a"))
check("a link that leads back to itself is refused", jobwall.unsafe(p("linked-gone"), tree=True), "passed")

tool = r("usr/local/lib/sala-jobs/tools/uv")
put(tool, "#!/bin/sh\n", 0o755)
had = snapshot()
with open_to_all(tool):
    q = wall("apply")
check("a tool the walled jobs run that others can write: exit 1, nothing changed", q.returncode == 1 and snapshot() == had and "tools/uv can be changed by another account" in q.stdout
      and "nothing was changed" in q.stdout, q.stdout + q.stderr[-600:])
os.unlink(tool)

lock = r("run/sala-jobs.lock")
for label, before in (("one that is there already", 0o644), ("a new one", None)):
    if before is None: os.unlink(lock)
    else: os.chmod(lock, before)
    q = wall("apply")
    check("the applier's lock is root's alone, so no walled job can hold it: " + label, q.returncode == 0 and stat.S_IMODE(os.stat(lock).st_mode) == 0o600, oct(os.stat(lock).st_mode))

had = snapshot()
put(p("applier/jobwall.py"), read(os.path.join(ROOT, "lib", "jobwall.py")))
with open_to_all(p("applier/jobwall.py")):
    for verb in (["apply"], ["remove"], ["guard", "canary"], ["after", "canary"]):
        q = sh(sys.executable, "-I", "-S", p("applier/jobwall.py"), *verb)
        check("an applier others can write does not run " + verb[0], q.returncode == 1 and "this applier is not run" in q.stdout and snapshot() == had, q.stdout + q.stderr[-600:])
check("a path that is no full path, or is not there", "not a full path" in jobwall.unsafe("listco") and "is not there" in jobwall.unsafe(p("nowhere")) and not jobwall.unsafe(p("nowhere"), missing_ok=True))
check("and a root-owned one passes", not jobwall.unsafe("/usr/bin/env"), jobwall.unsafe("/usr/bin/env"))

git(CODECO, "remote", "set-url", "origin", "https://127.0.0.1:1/code")
q = wall("apply")
check("a code clone not fetched: exit 1, the last fetched code, and said so", q.returncode == 1 and not os.path.exists(off) and "the last fetched code is used" in q.stdout
      and "not fetched" in read(r("var/lib/sala-jobs/status.json")), q.stdout)
git(CODECO, "remote", "set-url", "origin", SRC)
put(SRC + "/jobs/helper.py", "print('released later')\n"); commit(SRC)
q = wall("apply")
check("code released later is copied at the next pass", q.returncode == 0 and read(r("usr/local/lib/sala-jobs/code/job-ann-demo/canary/jobs/helper.py")) == "print('released later')\n", q.stdout)
put(SRC + "/jobs/helper.py", "print()\n"); commit(SRC); wall("apply")

print("nothing of the owner's runs: its settings file, its programs, its python files")
ran = p("ran")
trap = "#!/bin/sh\necho \"$0\" >> %s\nexit 1\n" % ran
for name in ("uv", "python3", "python", "bash", "cat", "git", "systemctl", "runuser", "claude", "nft", "flock", "jq", "env"):
    put(p("home/.local/bin", name), trap, 0o755)
put(p("home/.config/salamander/config"), "echo settings >> %s\n" % ran)
site = sh(sys.executable, "-c", "import site; print(site.getusersitepackages())").stdout.strip()
put(os.path.join(site, "usercustomize.py"), "open(%r, 'a').write('python files\\n')\n" % ran)
theirs = {"PATH": p("home/.local/bin") + ":" + os.environ["PATH"], "SALA_CONFIG": p("home/.config/salamander/config"), "SALA_STACKSHOT_CLIENT": p("home/.local/bin/uv"),
          "SALA_STACKSHOT_UV": p("home/.local/bin/uv")}
quiet()
for _ in range(2):
    put(p("journal"), "boom\n")
    q = wall("after", "canary", env=dict(theirs, SERVICE_RESULT="exit-code", EXIT_CODE="exited", EXIT_STATUS="2", INVOCATION_ID="abc123"))
publish(ALL + [new]); records([record(e) for e in ALL] + [record(new)])
r2 = wall("apply", env=theirs)
check("a run and a rejection are reported", sorted(posts()) == ["canary.service", "sala-wall-refused-newbie.service"], q.stdout + r2.stdout + read(p("client.log")))
check("and nothing of the owner's ran", not read(ran), read(ran))
shutil.rmtree(p("home/.local")); shutil.rmtree(p("home/.config/salamander")); os.makedirs(p("home/.config/salamander"))
publish(ALL); records([record(e) for e in ALL]); wall("apply")
put(p("journal"), "all done\n"); wall("after", "canary", env={"SERVICE_RESULT": "success", "EXIT_CODE": "exited", "EXIT_STATUS": "0", "INVOCATION_ID": "abc123"})

print("only the fetched branch of the clone that was checked is read")
forged = job("forged", member="mal")
listco, listsrc, evil = p("listco"), p("listsrc"), p("evil")
def forge(d):
    put(os.path.join(d, "list.json"), json.dumps({"version": 1, "jobs": ALL + [forged]}))
    commit(d)
def not_built(label, q, rc, said=""):
    check(label, q.returncode == rc and said in q.stdout and not os.path.exists(r("etc/systemd/system/forged.service")), q.stdout + q.stderr[-600:])
    records([record(e) for e in ALL]); wall("apply")      # the real list again, which takes a forged unit away
    records([record(e) for e in ALL + [forged]])
def tags(d): return subprocess.run(["git", "-C", d, "tag", "-l"], capture_output=True, text=True, check=True).stdout.split()
records([record(e) for e in ALL + [forged]])
git(listsrc, "checkout", "-q", "-b", "side"); forge(listsrc); git(listsrc, "tag", "origin/main"); git(listsrc, "checkout", "-q", "main")
q = wall("apply")
check("the fetch takes no tag from the list's remote", "origin/main" not in tags(listco), tags(listco))
not_built("a tag named like the branch, pushed to the list's remote, does not replace the list", q, 0)
git(listsrc, "tag", "-d", "origin/main")
git(listco, "tag", "-f", "origin/main", "refs/remotes/origin/side")
not_built("nor does such a tag the clone already holds", wall("apply"), 0)
git(listco, "tag", "-d", "origin/main")

helper = r("usr/local/lib/sala-jobs/code/job-ann-demo/canary/jobs/helper.py")
git(SRC, "checkout", "-q", "-b", "side"); put(SRC + "/jobs/helper.py", "print('tagged')\n"); commit(SRC); git(SRC, "tag", "origin/main"); git(SRC, "checkout", "-q", "main")
q = wall("apply")
check("a tag pushed to the code's remote does not replace the code", q.returncode == 0 and "origin/main" not in tags(CODECO) and read(helper) == "print()\n", q.stdout + read(helper))
git(SRC, "tag", "-d", "origin/main")
git(CODECO, "tag", "-f", "origin/main", "refs/remotes/origin/side")
q = wall("apply")
check("nor does such a tag the code's clone already holds", q.returncode == 0 and read(helper) == "print()\n", q.stdout + read(helper))
git(CODECO, "tag", "-d", "origin/main")
wall("apply")

subprocess.run(["git", "clone", "-q", listsrc, evil], check=True); forge(evil); os.chmod(evil, 0o700)
subprocess.run(["git", "clone", "-q", evil, p("evilco")], check=True)
redirect = '[url "%s"]\n\tinsteadOf = %s\n' % (evil, listsrc)
for f in ("evilhome/.gitconfig", "evilxdg/git/config", "evil.conf"):
    put(p(f), redirect)
for name, env in (("GIT_DIR", {"GIT_DIR": p("evilco", ".git")}), ("HOME", {"HOME": p("evilhome")}), ("XDG_CONFIG_HOME", {"XDG_CONFIG_HOME": p("evilxdg")}),
                  ("GIT_CONFIG_GLOBAL", {"GIT_CONFIG_GLOBAL": p("evil.conf")}),
                  ("GIT_CONFIG_COUNT", {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "url.%s.insteadOf" % evil, "GIT_CONFIG_VALUE_0": listsrc})):
    not_built("root's git takes nothing from the caller's " + name, wall("apply", env=env), 0)

inner = os.path.join(listco, "sub")
for label, extra in (("a folder inside a clone", ""), ("a folder inside a clone, with an empty .git", ".git")):
    os.makedirs(os.path.join(inner, extra)); os.chmod(inner, 0o700)
    config_with(list_repo=inner)
    q = wall("apply")
    config_with(); shutil.rmtree(inner)
    not_built(label + " is not read as the clone", q, 1, "nothing was changed")
config_with(list_ref="main")
q = wall("apply")
config_with()
not_built("a list_ref that names no remote is not read", q, 1, "nothing was changed")
put(os.path.join(listco, ".git", "commondir"), ".\n")
q = wall("apply")
os.unlink(os.path.join(listco, ".git", "commondir"))
not_built("a clone that names another git directory is not read", q, 1, "nothing was changed")

url = subprocess.run(["git", "-C", listco, "remote", "get-url", "origin"], capture_output=True, text=True, check=True).stdout.strip()
# git reads ev%69l as evil; the name as written is not there, in a folder root alone writes
git(listco, "remote", "set-url", "origin", "file://" + p("ev%69l"))
with open_to_all(os.path.join(evil, ".git", "config")):
    not_built("a file URL that hides the folder it names behind an escape is not read", wall("apply"), 1, "nothing was changed")
git(listco, "remote", "set-url", "origin", url)
for key in ("include.path", "includeIf.gitdir:/**.path"):
    git(listco, "config", key, p("evil.conf"))
    q = wall("apply")
    git(listco, "config", "--unset", key)
    not_built("a clone whose settings include a file (%s) is not read" % key.split(".")[0], q, 1, "nothing was changed")
# evil is open to others here, and git would read it (or could be made to) under each of these names
def set_remote(u): git(listco, "remote", "set-url", "origin", u)
clone(evil, p("sib.git")); os.chmod(p("sib.git"), 0o700); os.makedirs(p("hollow")); os.chmod(p("hollow"), 0o700); clone(evil, p("hollow.git")); os.chmod(p("hollow.git"), 0o700)
put(p("pointer/.git"), "gitdir: %s\n" % os.path.join(evil, ".git")); os.chmod(p("pointer"), 0o700)
with open_to_all(os.path.join(evil, ".git", "config")), open_to_all(p("sib.git/.git/config")), open_to_all(p("hollow.git/.git/config")):
    for label, u, why in (("a file URL with a host", "file://localhost" + evil, "neither a network URL nor a full path"),
                          ("a path from a home folder", "~nobody/evil", "neither a network URL nor a full path"),
                          ("a relative path with a colon", "./a:b", "neither a network URL nor a full path"),
                          ("a relative path with a colon further in", "sub/a:b", "neither a network URL nor a full path"),
                          ("a bare relative name", "evil", "neither a network URL nor a full path"),
                          ("a remote helper", "ext::true", "neither a network URL nor a full path"),
                          ("a path that is not there, beside its .git sibling", p("sib"), "is not there"),
                          ("a folder that is no repository, beside its .git sibling", p("hollow"), "is no repository itself"),
                          ("a folder whose .git is a pointer", p("pointer"), "is no repository itself"),
                          ("a file", p("kept-remote"), "was not checked")):
        if label == "a file": put(p("kept-remote"), "gitdir: %s\n" % os.path.join(evil, ".git"), 0o600)
        set_remote(u)
        q = wall("apply")
        set_remote(url)
        not_built(label + " is not read", q, 1, why)
subprocess.run(["git", "clone", "-q", "--bare", listsrc, p("bare")], check=True); os.chmod(p("bare"), 0o700)
for label, u in (("a full path to a bare repository", p("bare")), ("a file URL of a full path", "file://" + listsrc)):
    set_remote(u)
    q = wall("apply")
    check(label + " is read", q.returncode == 0, q.stdout)
for u in ("https://example.invalid/r.git", "ssh://git@example.invalid:22/r.git", "git@example.invalid:r.git", "example.invalid:o/r", "git@[2001:db8::1]:r"):
    set_remote(u)
    check("a network URL passes: " + u, jobwall.unsafe_clone(listco, "origin") == "", jobwall.unsafe_clone(listco, "origin"))
set_remote(url)
check("a remote the clone does not have is not read", "has no remote" in jobwall.unsafe_clone(listco, "nope"), jobwall.unsafe_clone(listco, "nope"))
check("the clone is read again", wall("apply").returncode == 0)
records([record(e) for e in ALL]); wall("apply")

print("the firewall")
os.unlink(p("nft.loaded"))
put(p("nft.fail"), "")
q = wall("apply")
check("a rule that does not load: exit 1, every wall job off and stopped", q.returncode == 1 and os.path.exists(off) and "canary.timer" not in read(p("active")).split(), q.stdout)
q = wall("guard", "canary")
check("guard: no rule, the job does not start", q.returncode == 1, q.stdout)
os.unlink(p("nft.fail"))
wall("apply")
os.unlink(p("nft.loaded"))
q = wall("guard", "canary")
check("guard: loads the rule before the job starts", q.returncode == 0 and os.path.exists(p("nft.loaded")), q.stdout + q.stderr)
check("guard: a job that is no wall does not start", wall("guard", "theirs").returncode == 1)
# the stub takes any text: where this box gives an unprivileged network namespace, nft itself reads the rule (-c: nothing is loaded)
nft = shutil.which("nft", path="/usr/sbin:/usr/bin:/sbin:/bin")
if nft and sh("unshare", "-rn", "true").returncode == 0:
    q = sh("unshare", "-rn", nft, "-c", "-f", r("var/lib/sala-jobs/nft.rules"))
    check("nft reads the rule", q.returncode == 0, q.stdout + q.stderr)
else:
    print("  skip: nft cannot read the rule on this box (no nft, or no unprivileged user namespace)")

print("after a run")
put(r("etc/systemd/system/theirs.service"), "[Service]\nExecStart=/bin/true\n")
runs = p("state/salamander/job-runs/canary.jsonl")
marker = p("state/salamander/failed/canary.service")
def after(name, result="success", code="exited", status="0", journal="all done\n"):
    with open(p("journal"), "wb") as f: f.write(journal if isinstance(journal, bytes) else journal.encode())
    put(p("client.log"), ""); put(p("systemd-run.log"), "")
    return wall("after", name, env={"SERVICE_RESULT": result, "EXIT_CODE": code, "EXIT_STATUS": status, "INVOCATION_ID": "abc123"})
def last_run(f=runs): return json.loads(read(f).splitlines()[-1])
listed(ALL + [job("two..dots")]); wall("apply")
q = after("two..dots", "exit-code", "exited", "78", "boom\n")
check("a failed run of a job with two dots in its name is posted", posts() == ["two..dots.service"], q.stdout + q.stderr + read(p("client.log")))
q = after("two..dots")
check("and closed by its next success", posts("job-ok") == ["two..dots.service"], q.stdout + q.stderr + read(p("client.log")))
listed(ALL); wall("apply")
q = after("canary", journal="working\nsala-run-summary: 3 sent\n")
check("a good run leaves a run record", q.returncode == 0 and last_run()["result"] == "ok" and last_run()["summary"] == "3 sent" and last_run()["start"] == 1795399000, q.stdout + q.stderr)
check("and posts nothing", "job-" not in read(p("client.log")) and not os.path.exists(marker))
q = after("canary", "exit-code", "exited", "2", "boom\n")
check("a first failure: recorded, nothing posted", last_run()["result"] == "failed" and last_run()["exit"] == 2 and last_run()["reason"] == "boom" and "job-failed" not in read(p("client.log")), q.stdout)
check("and runs once more in 5 minutes", "--on-active=5min" in read(p("systemd-run.log")) and "systemctl start --no-block canary.service" in read(p("systemd-run.log")), read(p("systemd-run.log")))
q = after("canary", "exit-code", "exited", "2", "boom\n")
check("a second failure posts the failed job", re.search(r"^job-failed canary\.service \S+ \S+Z team/demo$", read(p("client.log")), re.M) and not read(p("systemd-run.log")), q.stdout + read(p("client.log")))
q = after("canary")
check("the next success closes it", "job-ok canary.service" in read(p("client.log")) and not os.path.exists(marker), q.stdout)
q = after("canary", "exit-code", "exited", "78", "no key\n")
check("exit 78 is posted at once", "job-failed" in read(p("client.log")) and not read(p("systemd-run.log")), q.stdout)
after("canary")
q = after("canary", "signal", "killed", "KILL", "")
check("a killed run is recorded with its signal", last_run()["result"] == "failed" and last_run()["signal"] == 9, last_run())
after("canary")
q = after("once", journal="sala-run-skipped: nothing to do\n")
check("a skipped one-off stays", not os.path.exists(r("var/lib/sala-jobs/done/once")) and "--archived" not in read(p("client.log")), q.stdout)
q = after("once")
log = read(p("client.log"))
check("a one-off that succeeded is switched off and archived", os.path.exists(r("var/lib/sala-jobs/done/once")) and "post job put once --machine %s --enabled no" % HOST in log
      and "post job put once --archived yes" in log, q.stdout + q.stderr + log)
q = wall("apply")
check("its unit and code are removed, though the record still says on", not os.path.exists(r("etc/systemd/system/once.timer")) and not os.path.exists(r("etc/systemd/system/once.service"))
      and not os.path.exists(r("usr/local/lib/sala-jobs/code/job-bo-demo/once")), q.stdout)
publish(ALL[:3] + [dict(once, args="--again")]); records([record(e) for e in ALL[:3]] + [record(dict(once, args="--again"))]); wall("apply")
check("a changed entry runs again", os.path.exists(r("etc/systemd/system/once.timer")))
publish(ALL); records([record(e) for e in ALL]); wall("apply")

q = after("canary", "exit-code", "exited", "2", b"caf\xe9 \xff\xfe boom\n")
check("output that is not UTF-8 is recorded", q.returncode == 0 and last_run()["result"] == "failed" and "boom" in last_run()["reason"], (q.stdout + q.stderr)[-600:])
q = after("canary", "exit-code", "exited", "2", b"\xff boom\n")
check("and its second failure is posted", "job-failed canary.service" in read(p("client.log")), (q.stdout + q.stderr)[-600:] + read(p("client.log")))
after("canary")

print("sala job")
put(p("client.log"), "")
q = sala("off", "canary", "--by", "tester")
check("off writes the record", q.returncode == 0 and "post job put canary --machine %s --enabled no --switched-by tester" % HOST in read(p("client.log")), q.stdout + q.stderr)
check("and no user drop-in or marker", not os.path.exists(p("u/canary.timer.d")) and not os.path.exists(p("state/salamander/job-off/canary")))
put(p("client.log"), "")
q = sala("on", "canary", "--by", "tester")
check("on writes the record", q.returncode == 0 and "--enabled yes --switched-by tester" in read(p("client.log")), q.stdout + q.stderr)
put(p("client.fail"), "")
q = sala("off", "canary")
check("a refused record fails the switch", q.returncode == 1 and "was not written" in q.stdout + q.stderr, q.stdout + q.stderr)
os.unlink(p("client.fail"))
records([record(canary, enabled=False)] + [record(e) for e in ALL[1:]]); wall("apply")
q = sala("list")
row = next((l for l in q.stdout.splitlines() if l.startswith("canary ")), "")
check("list shows the applier's off file", row.split()[-2:] == ["system", "off"], q.stdout + q.stderr)
check("list: the others are on", next((l for l in q.stdout.splitlines() if l.startswith("ops-report ")), "").split()[-2:] == ["system", "on"], q.stdout)
q = sala("remove", "canary")
check("remove refuses a walled job", q.returncode == 1 and "approved list" in q.stdout + q.stderr and os.path.exists(unit), q.stdout + q.stderr)
q = sala("run", "canary")
check("run refuses a walled job", q.returncode == 1, q.stdout + q.stderr)
records([record(e) for e in ALL]); wall("apply")

print("the sign-in store")
store = lambda *a: r("etc/sala-jobs/signins", *a)
q = wall("signin", "set", "job-ann-demo", "bank", data="s3cret-value\n")
check("set stores what comes in on stdin, and prints no value", q.returncode == 0 and read(store("job-ann-demo", "bank")) == "s3cret-value\n" and "s3cret" not in q.stdout + q.stderr
      and "job-ann-demo bank: stored" in q.stdout, q.stdout + q.stderr)
check("the value is mode 600 and its folders 700", stat.S_IMODE(os.stat(store("job-ann-demo", "bank")).st_mode) == 0o600
      and stat.S_IMODE(os.stat(store("job-ann-demo")).st_mode) == 0o700 and stat.S_IMODE(os.stat(store()).st_mode) == 0o700)
q = wall("signin", "list", "job-ann-demo")
check("list names them and prints no value", q.returncode == 0 and q.stdout.split("\n")[:2] == ["job-ann-demo bank", "job-ann-demo mail"] and "s3cret" not in q.stdout, q.stdout)
check("list with no wall names every wall's", "job-bo-demo mail" in wall("signin", "list").stdout)
for label, args, data in (("no verb prints a value", ("get", "job-ann-demo", "bank"), "x"), ("an account that is no wall", ("set", "hp", "bank"), "x"),
                          ("a wall that is a path", ("set", "job-a/../x", "bank"), "x"), ("a name that is a path", ("set", "job-ann-demo", "../bank"), "x")):
    q = wall("signin", *args, data=data)
    check(label + ": refused", q.returncode == 2 and "s3cret" not in q.stdout + q.stderr and not os.path.exists(store("hp")), q.stdout + q.stderr)
for label, data in (("an empty value", ""), ("a value over the limit", "x" * (jobwall.SIGN_IN_MAX + 1))):
    q = wall("signin", "set", "job-ann-demo", "bank", data=data)
    check(label + ": nothing stored", q.returncode == 1 and read(store("job-ann-demo", "bank")) == "s3cret-value\n", q.stdout + q.stderr)
q = wall("signin", "rm", "job-ann-demo", "bank")
check("rm deletes one", q.returncode == 0 and not os.path.exists(store("job-ann-demo", "bank")) and os.path.exists(store("job-ann-demo", "mail")), q.stdout)
wall("signin", "set", "job-ann-demo", "bank", data="x")
os.chmod(store("job-ann-demo"), 0o500)      # as for an account that is not the store's owner
q = wall("signin", "rm", "job-ann-demo", "bank")
os.chmod(store("job-ann-demo"), 0o700)
check("an rm that cannot delete says so and fails", q.returncode == 1 and "NOT deleted" in q.stdout and os.path.exists(store("job-ann-demo", "bank")), q.stdout + q.stderr)
wall("signin", "rm", "job-ann-demo", "bank")

print("a unit is handed the sign-ins its entry names, and no other")
creds = lambda s: [l for l in s.splitlines() if l.startswith("LoadCredential=")]
MODEL_ENV = ("CLAUDE_CODE_USE_BEDROCK", "AWS_", "ANTHROPIC_", "SALA_WALL_CAP_USD")
model_env = lambda s: [l[len("Environment="):] for l in s.splitlines() if l.startswith("Environment=") and l[len("Environment="):].startswith(MODEL_ENV)]
check("canary is handed mail, from its own wall's folder", creds(read(unit)) == ["LoadCredential=mail:/etc/sala-jobs/signins/job-ann-demo/mail"], read(unit))
none = job("plain", sign_ins=[])
listed(ALL + [none]); q = wall("apply")
plain_unit = r("etc/systemd/system/plain.service")
check("a job that names none is handed none", os.path.isfile(plain_unit) and not creds(read(plain_unit)) and not model_env(read(plain_unit)), q.stdout)
signed = job("signed", sign_ins=["mail", "bank"])
signed_unit, signed_off = r("etc/systemd/system/signed.service"), r("var/lib/sala-jobs/off/signed")
quiet(); listed(ALL + [signed]); q = passes()
check("a sign-in the store does not hold: the job is off, and said so", os.path.exists(signed_off) and "signed.timer" not in read(p("active")).split(), q.stdout)
check("and posted once", posts() == ["sala-wall-refused-signed.service"] and "holds no sign-in bank" in read(p("state/salamander/job-runs/sala-wall-refused-signed.jsonl")), read(p("client.log")))
check("another wall's copy of it does not count", wall("signin", "set", "job-bo-demo", "bank", data="x").returncode == 0 and "no sign-in bank" in wall("apply").stdout)
wall("signin", "rm", "job-bo-demo", "bank")
wall("signin", "set", "job-ann-demo", "bank", data="x"); quiet(); q = passes()
check("stored: the job is on, and the alert closed", not os.path.exists(signed_off) and "signed.timer" in read(p("active")).split() and posts("job-ok") == ["sala-wall-refused-signed.service"], q.stdout)
check("and handed both", creds(read(signed_unit)) == ["LoadCredential=%s:/etc/sala-jobs/signins/job-ann-demo/%s" % (s, s) for s in ("bank", "mail")], read(signed_unit))
with open_to_all(store("job-ann-demo", "bank")):
    q = wall("apply")
check("a stored value others can write counts as not there", os.path.exists(signed_off) and "no sign-in bank" in q.stdout, q.stdout)
wall("apply")
for label, mode in (("others", 0o604), ("its group", 0o640)):
    os.chmod(store("job-ann-demo", "bank"), mode)
    q = wall("apply")
    check("a stored value %s can read keeps the job off" % label, os.path.exists(signed_off) and "can be read by another account" in q.stdout, q.stdout)
    os.chmod(store("job-ann-demo", "bank"), 0o600); wall("apply")
listed(ALL); wall("apply")

print("the model")
thinker = job("thinker", sign_ins=["bedrock"])
thinker_unit, thinker_off = r("etc/systemd/system/thinker.service"), r("var/lib/sala-jobs/off/thinker")
wall("signin", "set", "job-ann-demo", "bedrock", data="[default]\naws_access_key_id = stub\n")
listed(ALL + [thinker]); q = wall("apply")
check("with no model section in the settings a model job is off", os.path.exists(thinker_off) and "names no region and daily_usd" in q.stdout, q.stdout)
MODEL = {"region": "us-east-1", "daily_usd": 5}
config_with(model=MODEL); q = wall("apply")
s = read(thinker_unit)
check("with one it is on", not os.path.exists(thinker_off) and "thinker.timer" in read(p("active")).split(), q.stdout)
check("its unit holds the Bedrock environment, the key by its credentials path, and the cap", model_env(s) == [
    "CLAUDE_CODE_USE_BEDROCK=1", "AWS_SHARED_CREDENTIALS_FILE=%d/bedrock", "AWS_REGION=us-east-1", "ANTHROPIC_BEDROCK_REGION_PREFIX=global",
    "ANTHROPIC_DEFAULT_OPUS_MODEL=global.anthropic.claude-opus-5-5", "ANTHROPIC_DEFAULT_SONNET_MODEL=global.anthropic.claude-sonnet-5-5",
    "ANTHROPIC_DEFAULT_HAIKU_MODEL=global.anthropic.claude-haiku-5-5", "SALA_WALL_CAP_USD=5"] and creds(s) == ["LoadCredential=bedrock:/etc/sala-jobs/signins/job-ann-demo/bedrock"], s)
check("a job beside it that does not name the key gets none of it", not model_env(read(unit)), read(unit))
lane = read(os.path.join(ROOT, "lib", "common.sh"))
check("the model ids are the Bedrock lane's", all(":=%s}" % jobwall.MODEL_DEFAULTS[k] in lane for k in ("opus", "sonnet", "haiku")))
wrapper = r("usr/local/lib/sala-jobs/bin/claude")
check("claude on a wall's PATH is the capped one", os.access(wrapper, os.X_OK) and read(wrapper).splitlines()[1] == 'exec /usr/bin/python3 -I -S /usr/local/lib/sala-jobs/jobwall.py claude "$@"'
      and " PATH=/usr/local/lib/sala-jobs/bin:" in s, read(wrapper) + s)
wall("signin", "set", "job-ann-demo", "model-key", data="x")
for label, name, signs in (("the listed key is not the settings' mistyped model.sign_in", "bedrok", ["bedrock"]),
                           ("the settings name another key and the job the usual one", "model-key", ["bedrock"]),
                           ("model.sign_in is no name", "../x", ["bedrock"])):
    config_with(model=dict(MODEL, sign_in=name)); listed(ALL + [job("thinker", sign_ins=signs)]); q = wall("apply")
    check(label + ": the job is off", os.path.exists(thinker_off) and "thinker.timer" not in read(p("active")).split(), q.stdout)
config_with(model=dict(MODEL, sign_in="model-key")); listed(ALL + [job("thinker", sign_ins=["model-key"])]); q = wall("apply")
check("a job that names the settings' own key is on, with its environment and cap", not os.path.exists(thinker_off) and "SALA_WALL_CAP_USD=5" in model_env(read(thinker_unit)), q.stdout)
config_with(model=MODEL); listed(ALL + [thinker]); wall("apply")
mine = r("var/lib/sala-jobs/spend/job-ann-demo")
check("the applier makes each wall's spend record, mode 600", read(mine) == '{"day": "", "replies": {}, "open": null}\n' and stat.S_IMODE(os.stat(mine).st_mode) == 0o600
      and os.path.isfile(r("var/lib/sala-jobs/spend/job-ops-demo")), read(mine))
check("a model job's unit may write its own wall's record", "ReadWritePaths=-/var/lib/sala-jobs/spend/job-ann-demo" in read(thinker_unit).splitlines(), read(thinker_unit))
put(mine, "damaged", 0o600); wall("apply")
check("and a later pass leaves a record as it is, damaged or not", read(mine) == "damaged", read(mine))
os.unlink(mine); wall("apply")
import datetime
made = json.loads(read(mine) or "{}")
kst_today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date().isoformat()
check("a record that was removed is made again closed for today, not empty", made.get("closed") is True and made.get("day") == kst_today, made)
for label, kw in (("a region that adds a line", {"region": "us-east-1\nUser=root"}), ("no cap", {"daily_usd": None}), ("a cap of nothing", {"daily_usd": 0}),
                  ("a cap that is text", {"daily_usd": "5"}), ("a cap that is a flag", {"daily_usd": True}), ("an unknown prefix", {"prefix": "x y"}),
                  ("a model id with a space", {"opus": "a b"}), ("a key name that is a path", {"sign_in": "../x"})):
    check("the settings may not hold " + label, jobwall.model_of({"model": dict(MODEL, **kw)}) is None)
config_with(); listed(ALL); wall("apply")

print("the daily cap")
import ast, datetime
table = next(n.value for n in ast.parse(read(os.path.join(ROOT, "web", "src", "sala_web", "spend.py"))).body
             if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "PRICES")
check("the prices are the usage page's", jobwall.PRICES == ast.literal_eval(table), sorted(set(jobwall.PRICES.items()) ^ set(ast.literal_eval(table).items())))
def reply(out, when=None, model="global.anthropic.claude-sonnet-5-6-v1:0", mid="m1", **use):
    when = when or datetime.datetime.now(datetime.timezone.utc)
    return json.dumps({"timestamp": when.isoformat().replace("+00:00", "Z"), "message": {"id": mid, "model": model, "usage": dict(use, output_tokens=out)}}) + "\n"
def transcript(folder, *lines): put(os.path.join(folder, "projects", "x", "s.jsonl"), "".join(lines))
cfg_dir = p("claude-config")
M = 1000000
KST = datetime.timezone(datetime.timedelta(hours=9))
noon = datetime.datetime(2026, 1, 15, 12, 0, tzinfo=KST)
at_kst = lambda day, hour: datetime.datetime(2026, 1, day, hour, 30, tzinfo=KST).astimezone(datetime.timezone.utc)
transcript(cfg_dir, reply(M, at_kst(15, 0), mid="a"), reply(M, at_kst(14, 23), mid="b"))
check("the day starts at 00:00 KST", jobwall.spent_today(cfg_dir, noon.timestamp()) == 10, jobwall.spent_today(cfg_dir, noon.timestamp()))
transcript(cfg_dir, reply(10, at_kst(15, 1), mid="a"), reply(M, at_kst(15, 1), mid="a"), reply(M, at_kst(15, 2), mid="a"))
check("a reply written in several lines counts once, at its largest", jobwall.spent_today(cfg_dir, noon.timestamp()) == 10, jobwall.spent_today(cfg_dir, noon.timestamp()))
check("every kind of token is priced", jobwall.price("claude-sonnet-5-6", [M, M, M, M, M]) == 2 + 2.5 + 4 + 0.10 + 10)
check("a model with no price costs what the dearest does", jobwall.price("claude-next-9", [0, 0, 0, 0, M]) == 50)

os.makedirs(r("usr/local/lib/sala-jobs/tools"), exist_ok=True)
# a claude that keeps a transcript of its reply, as the real one does; STUB_* says how much it spent, and how it ends
put(r("usr/local/lib/sala-jobs/tools/claude"), '''#!/usr/bin/env python3
import datetime, json, os, sys, time, uuid
W, env = os.environ["W"], os.environ
open(W + "/claude.log", "a").write(" ".join(sys.argv[1:]) + "\\n")
if not env.get("STUB_SILENT"):
    d = os.path.join(env.get("CLAUDE_CONFIG_DIR") or os.path.join(env["HOME"], ".claude"), "projects", "stub")
    os.makedirs(d, exist_ok=True)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    use = {"output_tokens": int(env.get("STUB_TOKENS") or 0)}
    open(d + "/s.jsonl", "a").write(json.dumps({"timestamp": now, "message": {"id": uuid.uuid4().hex, "model": "claude-sonnet-5-6", "usage": use}}) + "\\n")
if env.get("STUB_SLEEP"):
    open(W + "/stub.up", "w").write(str(os.getpid()))
    time.sleep(float(env["STUB_SLEEP"]))
if env.get("STUB_KILL"):
    os.kill(os.getpid(), 9)
sys.exit(int(env.get("STUB_EXIT") or 0))
''', 0o755)
ME = pwd.getpwuid(os.getuid()).pw_name
spend = r("var/lib/sala-jobs/spend", ME)
NO_SPEND = '{"day": "", "replies": {}, "open": null}\n'      # what the applier makes
walled_env = {"CLAUDE_CODE_USE_BEDROCK": "1", "SALA_WALL_CAP_USD": "20", "CLAUDE_CONFIG_DIR": cfg_dir}
def fresh(*lines):
    """A wall before its first run: the record as the applier makes it, and these transcript lines."""
    shutil.rmtree(cfg_dir, ignore_errors=True)
    put(spend, NO_SPEND, 0o600)
    if lines: transcript(cfg_dir, *lines)
def claude(*a, **env):
    put(p("claude.log"), "")
    return wall("claude", *a, env=dict(walled_env, **env))
def refused_run(q): return q.returncode == 78 and not read(p("claude.log"))
def runs(q, rc=0): return q.returncode == rc and bool(read(p("claude.log")))
fresh(reply(M))
q = claude("-p", "hello world")
check("under the cap claude runs, with its arguments", q.returncode == 0 and read(p("claude.log")) == "-p hello world\n", q.stdout + q.stderr)
q = claude("-p", "hello", SALA_WALL_CAP_USD="10")
check("at the cap it does not run, and says what was spent", refused_run(q) and "$10.00" in q.stdout, q.stdout + q.stderr)
q = claude("-p", "hello", "--no-session-persistence")
check("a run that would leave no transcript is not run", refused_run(q), q.stdout + q.stderr)
q = claude("-p", "hello", SALA_WALL_CAP_USD="")
check("Bedrock with no cap is not run", refused_run(q), q.stdout + q.stderr)
home_env = {"SALA_WALL_CAP_USD": "1", "CLAUDE_CONFIG_DIR": "", "HOME": p("wall-home")}
fresh()
transcript(os.path.join(p("wall-home"), ".claude"), reply(M))
check("with no CLAUDE_CONFIG_DIR the wall's home is read", refused_run(claude("-p", "x", **home_env)))
q = claude("--version", CLAUDE_CODE_USE_BEDROCK="", SALA_WALL_CAP_USD="", CLAUDE_CONFIG_DIR=cfg_dir)
check("a wall with no model key runs claude as it is", q.returncode == 0 and read(p("claude.log")) == "--version\n", q.stdout + q.stderr)

print("the daily cap fails closed")
fresh()
q = claude("-p", "x")
check("a first run, with the record the applier made and no transcript yet, runs", runs(q), q.stdout + q.stderr)
os.unlink(spend)
q = claude("-p", "x")
check("no record: not run, and claude does not make one", refused_run(q) and not os.path.exists(spend), q.stdout + q.stderr)
for label, text in (("empty", ""), ("cut short", '{"day": "2026-01-01", "repl'), ("not JSON", "nothing"), ("of another shape", '{"day": 1}'),
                    ("holding a count that is no count", '{"day": "", "replies": {"a": ["m", [1, 2, 3, 4, "5"]]}, "open": null}'),
                    ("counting under a day that is no date", '{"day": "today", "replies": {"a": ["m", [0, 0, 0, 0, 9]]}, "open": null}'),
                    ("counting under a day still to come", '{"day": "9999-01-01", "replies": {"a": ["m", [0, 0, 0, 0, 9]]}, "open": null}'),
                    ("counting under no day", '{"day": "", "replies": {"a": ["m", [0, 0, 0, 0, 9]]}, "open": null}'),
                    ("holding an unfinished run under no day", '{"day": "", "replies": {}, "open": {"dir": "/x", "model": true}}')):
    fresh(); put(spend, text, 0o600)
    q = claude("-p", "x")
    check("a record that is %s: not run, and left as it is" % label, refused_run(q) and read(spend) == text, q.stdout + q.stderr)
for label, mode in (("cannot be read", 0o000), ("cannot be written", 0o400)):
    fresh(); os.chmod(spend, mode)
    check("a record that %s: not run" % label, refused_run(claude("-p", "x")))
    os.chmod(spend, 0o600)
bad_count = json.dumps({"timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(), "message": {"id": "z", "model": "claude-sonnet-5-6", "usage": {"output_tokens": "many"}}}) + "\n"
for label, lines in (("a line cut short", (reply(5), reply(M)[:40])), ("a token count that is no number", (bad_count,)),
                     ("a usage with no time", (json.dumps({"message": {"usage": {"output_tokens": 1}}}) + "\n",))):
    fresh(*lines)
    q = claude("-p", "x")
    check("a transcript with %s: not run" % label, refused_run(q), q.stdout + q.stderr)
fresh(reply(5))
with open(os.path.join(cfg_dir, "projects", "x", "s.jsonl"), "ab") as f: f.write(bytes((255, 254, 10)))
check("a transcript that is not UTF-8: not run", refused_run(claude("-p", "x")))
for label, path in (("a transcript", os.path.join(cfg_dir, "projects", "x", "s.jsonl")), ("a transcripts folder", os.path.join(cfg_dir, "projects", "x"))):
    fresh(reply(5))
    mode = stat.S_IMODE(os.stat(path).st_mode); os.chmod(path, 0)
    q = claude("-p", "x")
    os.chmod(path, mode)
    check(label + " that cannot be read: not run", refused_run(q), q.stdout + q.stderr)
for label, damage in (("removed", lambda: shutil.rmtree(cfg_dir)), ("emptied", lambda: put(os.path.join(cfg_dir, "projects", "stub", "s.jsonl"), ""))):
    fresh()
    claude("-p", "x", STUB_TOKENS=str(M))
    damage()
    q = claude("-p", "x", SALA_WALL_CAP_USD="10")
    check("what a run spent stays counted when its transcript is " + label, refused_run(q) and "$10.00" in q.stdout, q.stdout + q.stderr)
fresh()
claude("-p", "x", STUB_TOKENS=str(M))
q = claude("-p", "x", SALA_WALL_CAP_USD="10", CLAUDE_CONFIG_DIR=p("moved-config"))
check("a moved CLAUDE_CONFIG_DIR does not start the count again", refused_run(q) and "$10.00" in q.stdout, q.stdout + q.stderr)
fresh()
claude("-p", "x", STUB_TOKENS=str(M), CLAUDE_CONFIG_DIR=p("moved-config"))
shutil.rmtree(p("moved-config"))
check("nor does a run that wrote there", refused_run(claude("-p", "x", SALA_WALL_CAP_USD="10")))
fresh()
claude("-p", "x", STUB_SILENT="1")
q = claude("-p", "x")
check("a run that succeeded and left no usage record: nothing more runs today", refused_run(q) and "no usage record" in q.stdout, q.stdout + q.stderr)
for label, kw, args in (("failed before any reply", {"STUB_SILENT": "1", "STUB_EXIT": "1"}, ("-p", "x")), ("calls no model", {"STUB_SILENT": "1"}, ("--version",))):
    fresh()
    first = claude(*args, **kw)
    check("after a run that %s the next one runs" % label, runs(first, int(kw.get("STUB_EXIT", 0))) and runs(claude("-p", "x")), first.stdout + first.stderr)
fresh()
yesterday = datetime.datetime.now(KST) - datetime.timedelta(days=1)
put(spend, json.dumps({"day": yesterday.date().isoformat(), "replies": {"a": ["claude-sonnet-5-6", [0, 0, 0, 0, M]]}, "open": {"dir": cfg_dir, "model": True}}), 0o600)
check("yesterday's count and unfinished run do not hold today's", runs(claude("-p", "x", SALA_WALL_CAP_USD="10")))
for label, day, held in (("today", datetime.datetime.now(KST), True), ("yesterday", yesterday, False)):
    fresh(); put(spend, json.dumps({"day": day.date().isoformat(), "replies": {}, "open": None, "closed": True}), 0o600)
    q = claude("-p", "x")
    check("a record closed %s %s" % (label, "holds the wall" if held else "holds nothing today"), refused_run(q) if held else runs(q), q.stdout + q.stderr)
fresh()
q = claude("-p", "x", STUB_KILL="1")
check("a claude that is killed outright: the wrapper ends as it did, with no error of its own", q.returncode == -signal.SIGKILL and "Traceback" not in q.stderr,
      "%s %s" % (q.returncode, q.stderr))

@contextlib.contextmanager
def running(**kw):
    """A walled claude in flight, in a process group of its own that is killed at the end."""
    remove = lambda: os.path.exists(p("stub.up")) and os.unlink(p("stub.up"))
    remove(); put(p("claude.log"), "")
    proc = subprocess.Popen([sys.executable, "-I", "-S", os.path.join(ROOT, "lib", "jobwall.py"), "claude", "-p", "first"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, env={**os.environ, **walled_env, **kw}, start_new_session=True)
    try:
        end = time.monotonic() + 20
        while not os.path.exists(p("stub.up")) and proc.poll() is None and time.monotonic() < end: time.sleep(0.05)
        yield proc
    finally:
        if proc.returncode is None:      # not waited for, so the group's id is still this run's
            try: os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError: pass
        proc.communicate(timeout=20)
        remove()
def second(**kw): return wall("claude", "-p", "second", env=dict(walled_env, **kw))
fresh()
with running(STUB_SLEEP="3", STUB_TOKENS=str(M)) as first:
    q = second(SALA_WALL_CAP_USD="10")
check("a parallel run waits for the one before it, and is held to what that one spent", q.returncode == 78 and "$10.00" in q.stdout and read(p("claude.log")) == "-p first\n",
      q.stdout + q.stderr + read(p("claude.log")))
for label, kw in (("that has waited its limit", {"SALA_WALL_CAP_WAIT": "0"}), ("started by the run itself", {"SALA_WALL_CAP_HELD": "1"})):
    fresh()
    with running(STUB_SLEEP="60") as first:
        q = second(**kw)
    check("a parallel run %s is not run" % label, q.returncode == 75 and read(p("claude.log")) == "-p first\n", q.stdout + q.stderr + read(p("claude.log")))
fresh()
with running(STUB_SLEEP="60", STUB_TOKENS=str(M)) as first:
    os.killpg(first.pid, signal.SIGKILL); first.wait(timeout=20)
q = claude("-p", "x", SALA_WALL_CAP_USD="10", CLAUDE_CONFIG_DIR=p("moved-config"))
check("a killed run is counted before the next starts, wherever that one writes", refused_run(q) and "$10.00" in q.stdout, q.stdout + q.stderr)
fresh()
with running(STUB_SLEEP="60", STUB_SILENT="1") as first:
    os.killpg(first.pid, signal.SIGKILL); first.wait(timeout=20)
q = claude("-p", "x")
check("a killed run that left no usage record: nothing more runs today", refused_run(q) and "no usage record" in q.stdout, q.stdout + q.stderr)
def alive(pid):
    try: stat_line = read("/proc/%d/stat" % pid)
    except OSError: return False      # it went while it was read
    return bool(stat_line) and stat_line.rsplit(")", 1)[1].split()[0] not in ("Z", "X")
fresh()
with running(STUB_SLEEP="60") as first:
    stub_pid = int(read(p("stub.up")))
    os.kill(first.pid, signal.SIGKILL)      # the wrapper alone; not waited for here, so `running` still ends its group
    end = time.monotonic() + 10
    while alive(stub_pid) and time.monotonic() < end: time.sleep(0.05)
    left = alive(stub_pid)
check("a wrapper killed outright takes its claude with it", not left, stub_pid)
fresh()
with running(STUB_SLEEP="60", STUB_TOKENS=str(M)) as first:
    first.send_signal(signal.SIGTERM)
    try: first.wait(timeout=20)
    except subprocess.TimeoutExpired: pass
    ended = first.returncode
check("a stop of the run reaches claude, and the wrapper ends as it did", ended == -signal.SIGTERM, ended)
check("and the stopped run is counted", refused_run(claude("-p", "x", SALA_WALL_CAP_USD="10")))

real_uid = os.geteuid
os.geteuid = lambda: 0
try:
    with contextlib.redirect_stdout(io.StringIO()):
        as_root = jobwall.claude(["-p", "x"])
finally:
    os.geteuid = real_uid
check("root is not what claude runs as", as_root == 2)

print("a token file the job rewrites")
seeded = job("seeded", seed=["mail"])
listed(ALL + [seeded]); q = wall("apply")
lines = read(r("etc/systemd/system/seeded.service")).splitlines()
guard_at = next(i for i, l in enumerate(lines) if " guard seeded" in l)
check("its unit copies the token after the guard, as the wall", lines.index("ExecStartPre=/usr/bin/python3 -I -S /usr/local/lib/sala-jobs/jobwall.py seed mail") > guard_at, lines)
check("a seeded name that is not one of its sign-ins is refused", jobwall.refusals(job("x", seed=["bank"]), {}) and jobwall.refusals(job("x", seed="mail"), {})
      and not jobwall.refusals(seeded, {}))
listed(ALL); wall("apply")
cred, state = p("cred"), p("wall-state")
put(os.path.join(cred, "mail"), "token-1", 0o400); os.makedirs(state)
copy = os.path.join(state, "signins", "mail")
def seed(): return wall("seed", "mail", env={"CREDENTIALS_DIRECTORY": cred, "STATE_DIRECTORY": state})
q = seed()
check("seed copies the credential into the state folder, mode 600", q.returncode == 0 and read(copy) == "token-1" and stat.S_IMODE(os.stat(copy).st_mode) == 0o600, q.stdout + q.stderr)
put(copy, "token-1-rewritten", 0o600); seed()
check("what the job rewrote stays", read(copy) == "token-1-rewritten")
os.chmod(os.path.join(cred, "mail"), 0o600); put(os.path.join(cred, "mail"), "token-2", 0o400); seed()
check("a value stored again replaces it", read(copy) == "token-2")

print("a seeded copy goes with its sign-in")
held_dir = r("var/lib/sala-jobs/job-ann-demo/signins")
def hand_out(*names):
    """What `seed` leaves in the wall's state folder."""
    shutil.rmtree(os.path.dirname(held_dir), ignore_errors=True)
    for n in names:
        put(os.path.join(held_dir, n), "token", 0o600); put(os.path.join(held_dir, "." + n + ".seeded"), "digest", 0o600)
    put(os.path.join(held_dir, "notes"), "the job's own", 0o600)
def left_there(): return sorted(os.listdir(held_dir))
two = job("seeded", seed=["mail", "bank"], sign_ins=["mail", "bank"])
wall("signin", "set", "job-ann-demo", "bank", data="x")
listed(ALL + [two]); hand_out("mail", "bank"); wall("apply")
check("copies a job still seeds stay", left_there() == [".bank.seeded", ".mail.seeded", "bank", "mail", "notes"], left_there())
q = wall("signin", "rm", "job-ann-demo", "bank")
check("signin rm deletes the wall's copy with the stored value", q.returncode == 0 and left_there() == [".mail.seeded", "mail", "notes"], q.stdout + str(left_there()))
hand_out("mail", "bank"); q = wall("apply")
check("a pass deletes a copy the store no longer holds", left_there() == [".mail.seeded", "mail", "notes"], q.stdout + str(left_there()))
listed(ALL + [job("seeded", code=["jobs"], args="%bad", seed=["mail"])]); wall("apply")
check("while an entry is bad a delisting deletes nothing", left_there() == [".mail.seeded", "mail", "notes"], left_there())
listed(ALL); q = wall("apply")
check("a delisted job's copy is deleted, and nothing else", left_there() == ["notes"], q.stdout + str(left_there()))
put(p("outside/mail"), "keep", 0o600); put(p("outside/.mail.seeded"), "digest", 0o600)
shutil.rmtree(held_dir); os.symlink(p("outside"), held_dir); q = wall("apply")
check("a link the wall put in place of its folder is not followed", read(p("outside/mail")) == "keep" and "were not checked" in q.stdout, q.stdout)
os.unlink(held_dir); shutil.rmtree(os.path.dirname(held_dir))

print("dry run and remove")
publish(ALL + [job("new-one")]); records([record(e) for e in ALL] + [record(job("new-one"))])
had = snapshot()
q = wall("apply", "--dry-run")
check("a dry run prints and changes nothing", "new-one\tjob-ann-demo\ton" in q.stdout and snapshot() == had, q.stdout)
publish([e for e in ALL if e is not ops]); records([record(e) for e in ALL])
q = wall("apply")
check("a job taken out of the list is removed", not os.path.exists(r("etc/systemd/system/ops-report.timer")) and "ops-report: removed" in q.stdout, q.stdout)
put(r("etc/systemd/system/sala-job-walls.timer"), "[Timer]\nOnUnitActiveSec=1min\n")
put(p("stop.fail"), "")
q = wall("remove")
kept_uid = next((l.split(":")[2] for l in read(p("passwd")).split() if l.startswith("job-ann-demo:")), "none")
check("a run that is not stopped: remove exits 1, its unit and code stay, switched off with no timer",
      q.returncode == 1 and "was not stopped" in q.stdout and os.path.exists(unit) and os.path.isfile(r("usr/local/lib/sala-jobs/code/job-ann-demo/canary/jobs/run.sh"))
      and os.path.exists(off) and "canary.timer" not in read(p("active")).split(), q.stdout)
check("and its user and the firewall rule stay", kept_uid != "none" and kept_uid in read(p("nft.loaded")).split("\n", 1)[0].split(), q.stdout + read(p("passwd")))
os.unlink(p("stop.fail"))
put(p("systemctl.log"), "")
q = wall("remove")
check("remove stops the applier's own timer first", read(p("systemctl.log")).splitlines()[0] == "disable --now sala-job-walls.timer", read(p("systemctl.log")))
check("units, code, state and rule are gone", q.returncode == 0 and not os.path.exists(unit) and not os.path.exists(r("var/lib/sala-jobs"))
      and not os.path.exists(r("usr/local/lib/sala-jobs/code")) and not os.path.exists(p("nft.loaded")), q.stdout)
check("every account it ever made is deleted", read(p("passwd")).strip() == "", read(p("passwd")))
check("the sign-in store is kept, and said so", os.path.isfile(r("etc/sala-jobs/signins/job-ann-demo/mail")) and "are kept" in q.stdout and not os.path.exists(r("usr/local/lib/sala-jobs/bin")), q.stdout)
check("another's unit is left", os.path.exists(r("etc/systemd/system/theirs.service")))
check("a removal is left on record, so that nothing installs it again by itself", os.path.isfile(r("etc/sala-jobs/removed")))
q = wall("apply")
check("a pass after the removal builds nothing", q.returncode == 1 and not os.path.exists(unit) and not os.path.exists(r("var/lib/sala-jobs"))
      and read(p("passwd")).strip() == "" and not os.path.exists(p("nft.loaded")), q.stdout + q.stderr)
os.unlink(r("etc/sala-jobs/removed"))
q = wall("apply")
check("and builds again once the mark is deleted", q.returncode == 0 and os.path.exists(unit), q.stdout + q.stderr)
sys.exit(1 if bad else 0)
PY
python3 "$T/run.py" || fail=1

# contrib/job-walls/model-user.py, with a fake `aws` first on PATH and a fake store command: no AWS account is ever called
mkdir -p "$T/model/bin"
cat > "$T/model/bin/aws" <<'PY'
#!/usr/bin/env python3
import json, os, sys
M = os.path.join(os.environ["W"], "model"); a = sys.argv[1:]
def load(name, default):
    path = os.path.join(M, name)
    return json.load(open(path)) if os.path.exists(path) else default
if a[:2] == ["configure", "get"]:
    sys.stdout.write(load("history.json", "")); sys.exit(0 if load("history.json", "") else 1)
assert a[0] == "iam" and a[2:4] == ["--output", "json"], a
verb, state, opt, name = a[1], load("state.json", {}), {}, None
for word in a[4:]:
    if word.startswith("--"): name = word; opt[name] = []
    else: opt[name].append(word)
many = {k: opt[k] for k in ("--tags", "--tag-keys") if k in opt}
opt = {k: v[0] for k, v in opt.items()}
def error(code): sys.exit("An error occurred (%s) when calling the operation: said AKIAFAKE FAKESECRET" % code)
if verb in load("fail.json", []): error("AccessDenied")
user = opt["--user-name"]; u = state.get(user); out = {}
if verb == "create-user":
    u = state[user] = {"groups": [], "inline": {}, "attached": [], "keys": [], "made": 0, "tags": []}
elif u is None: error("NoSuchEntity")
elif verb == "get-user": out = {"User": {"UserName": user}}
elif verb == "list-groups-for-user": out = {"Groups": u["groups"]}
elif verb == "list-user-tags": out = {"Tags": [{"Key": k, "Value": "1"} for k in u["tags"]]}
elif verb == "tag-user": u["tags"] += [t[len("Key="):-len(",Value=1")] for t in many["--tags"]]
elif verb == "untag-user": u["tags"] = [t for t in u["tags"] if t not in many["--tag-keys"]]
elif verb == "list-user-policies": out = {"PolicyNames": list(u["inline"])}
elif verb == "list-attached-user-policies": out = {"AttachedPolicies": u["attached"]}
elif verb == "list-access-keys": out = {"AccessKeyMetadata": u["keys"][::-1]}
elif verb == "put-user-policy": u["inline"][opt["--policy-name"]] = json.loads(opt["--policy-document"])
elif verb == "create-access-key":
    assert len(u["keys"]) < 2
    u["made"] += 1; n = u["made"]
    u["keys"].append({"AccessKeyId": "AKIAFAKE%d" % n, "CreateDate": "2026-01-%02dT00:00:00+00:00" % n})
    out = {"AccessKey": {"AccessKeyId": "AKIAFAKE%d" % n, "SecretAccessKey": "FAKESECRET%d" % n}}
    if os.path.exists(os.path.join(M, "cut.json")):
        json.dump(state, open(os.path.join(M, "state.json"), "w")); print(json.dumps(out)[:-3]); sys.exit(0)
elif verb == "delete-access-key": u["keys"] = [k for k in u["keys"] if k["AccessKeyId"] != opt["--access-key-id"]]
elif verb == "delete-user-policy":
    if u["inline"].pop(opt["--policy-name"], None) is None: error("NoSuchEntity")
elif verb == "delete-user":
    if u["keys"] or u["inline"] or u["groups"] or u["attached"]: error("DeleteConflict")
    del state[user]
else: sys.exit("fake aws: " + verb)
json.dump(state, open(os.path.join(M, "state.json"), "w"))
print(json.dumps(out))
PY
cat > "$T/model/bin/store" <<'PY'
#!/usr/bin/env python3
import json, os, signal, sys, time
M = os.path.join(os.environ["W"], "model"); a = sys.argv[1:]
value = sys.stdin.read()
board = a[a.index("--board") + 1]
open(os.path.join(M, "store.log"), "a").write(json.dumps([a, value]) + "\n")
print(value); print(value, file=sys.stderr)   # a careless store: none of it may come through
how = json.load(open(os.path.join(M, "store.json"))).get(board) if os.path.exists(os.path.join(M, "store.json")) else None
if how == "killed": os.kill(os.getpid(), signal.SIGKILL)
if how == "slow": time.sleep(5)
if how == "lost": sys.exit(255)
sys.exit(1 if how == "fail" else 0)
PY
chmod +x "$T/model/bin/aws" "$T/model/bin/store"

cat > "$T/model.py" <<'PY'
import glob, hashlib, json, os, subprocess, sys
M = os.path.join(os.environ["W"], "model")
TOOL = os.path.join(os.environ["WROOT"], "contrib/job-walls/model-user.py")
ENV = dict(os.environ, PATH=os.path.join(M, "bin") + os.pathsep + os.environ["PATH"],
           AWS_CONFIG_FILE=os.devnull, AWS_SHARED_CREDENTIALS_FILE=os.devnull)
bad = 0
printed = []
def check(name, got, detail=""):
    global bad
    bad += not got
    print("  %s %s%s" % ("ok  " if got else "FAIL", name, "" if got else ": " + str(detail)))
def put(name, value): json.dump(value, open(os.path.join(M, name), "w"))
def state(): return json.load(open(os.path.join(M, "state.json")))
def stored():
    path = os.path.join(M, "store.log")
    return [json.loads(l) for l in open(path)] if os.path.exists(path) else []
def keys(user="sala-jobs-ann"): return [k["AccessKeyId"] for k in state()[user]["keys"]]
def reset(n=0, **user):
    for f in glob.glob(os.path.join(M, "*.json")) + glob.glob(os.path.join(M, "store.log")):
        os.unlink(f)
    if n or user:
        u = {"groups": [], "inline": {}, "attached": [], "made": n, "tags": ["sala-board:demo"] if n else [],
             "keys": [{"AccessKeyId": "AKIAFAKE%d" % i, "CreateDate": "2026-01-%02dT00:00:00+00:00" % i} for i in range(1, n + 1)]}
        put("state.json", {"sala-jobs-ann": dict(u, **user)})
    else:
        put("state.json", {})
def run(*args, code=None):
    start = [sys.executable, "-I", "-c", code] if code else [TOOL]
    q = subprocess.run(start + list(args), env=ENV, capture_output=True, text=True, timeout=120)
    printed.append(q.stdout + q.stderr)
    return q
def boards_recorded(): return sorted(t.split(":", 1)[1] for t in state()["sala-jobs-ann"]["tags"])
def add(*more, boards=("demo",), member="ann", code=None):
    args = ["add", "--member", member]
    for b in boards:
        args += ["--board", b]
    return run(*args, *more, "--", os.path.join(M, "bin/store"), "put", code=code)

print("model-user")
reset(); q = add(boards=("demo", "other"))
u = state().get("sala-jobs-ann", {})
check("a new user is made with one key", q.returncode == 0 and keys() == ["AKIAFAKE1"], q.stderr)
policy = u.get("inline", {}).get("sala-job-model", {}).get("Statement", [{}])
check("the policy allows the two calls on Claude models and nothing else",
      list(u["inline"]) == ["sala-job-model"] and len(policy) == 1 and policy[0]["Effect"] == "Allow"
      and policy[0]["Action"] == ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
      and policy[0]["Resource"] == ["arn:aws:bedrock:*:*:inference-profile/global.anthropic.claude-*",
                                    "arn:aws:bedrock:*::foundation-model/anthropic.claude-*"], u)
creds = "[default]\naws_access_key_id = AKIAFAKE1\naws_secret_access_key = FAKESECRET1\n"
check("each board's store gets a credentials file on stdin, and no key in its arguments",
      stored() == [[["put", "--board", b, "--member", "ann", "bedrock"], creds] for b in ("demo", "other")], stored())
check("its boards are recorded on the user", boards_recorded() == ["demo", "other"], state())
had = state()
for name, boards in (("fewer boards", ("demo",)), ("another board only", ("third",))):
    q = add(boards=boards)
    check("an add with %s is refused: the board left out would lose its key" % name,
          q.returncode == 1 and state() == had and "other" in q.stderr and len(stored()) == 2, q.stderr)
q = add(boards=("other", "demo", "third"))
check("a second add with every board and a new one replaces the key",
      q.returncode == 0 and keys() == ["AKIAFAKE2"] and boards_recorded() == ["demo", "other", "third"], q.stderr)
reset(1, tags=[]); had = state(); q = add()
check("a user with a key and no recorded board is refused", q.returncode == 1 and state() == had and not stored(), q.stderr)
reset(1); q = add("--delete-key", "older")
check("with one key, --delete-key deletes nothing before the stores have the new one",
      q.returncode == 0 and keys() == ["AKIAFAKE2"] and "older key is deleted" not in q.stderr, q.stderr)

email = "Ann@example.invalid"
hashed = "sala-jobs--" + hashlib.sha256(email.encode()).hexdigest()[:12]
reset(); q = add(member=email)
check("a member who is no plain name gets a hashed user name", q.returncode == 0 and list(state()) == [hashed], q.stderr)

for name, user in (("a group", {"groups": [{"GroupName": "g"}]}), ("another inline policy", {"inline": {"x": {}}}),
                   ("an attached policy", {"attached": [{"PolicyName": "x"}]})):
    reset(1, **user); had = state(); q = add()
    check("a user with %s is refused and left as it was" % name, q.returncode == 1 and state() == had and not stored(), q.stderr)
reset(2); had = state(); q = add()
check("two keys without --delete-key are refused", q.returncode == 1 and state() == had and not stored(), q.stderr)
for which, left in (("older", "AKIAFAKE2"), ("newer", "AKIAFAKE1")):
    reset(2); put("store.json", {"demo": "fail"}); q = add("--delete-key", which)
    check("--delete-key %s deletes that one" % which, q.returncode == 1 and keys() == [left], str(keys()) + q.stderr)

reset(1); put("store.json", {"demo": "fail", "other": "fail"}); q = add(boards=("demo", "other"))
check("no store takes it: the new key is deleted, the old one stays", q.returncode == 1 and keys() == ["AKIAFAKE1"], q.stderr)
reset(1); put("store.json", {"other": "fail"}); q = add(boards=("demo", "other"))
check("only some take it: nothing is deleted", q.returncode == 1 and keys() == ["AKIAFAKE1", "AKIAFAKE2"], q.stderr)
check("a new board whose store did not take the key is not recorded", boards_recorded() == ["demo"], state())
reset(1); put("store.json", {"demo": "lost"}); q = add(boards=("demo", "other"))
check("a store that ends 255 may have taken it: nothing is deleted, its board stays recorded",
      q.returncode == 1 and keys() == ["AKIAFAKE1", "AKIAFAKE2"] and boards_recorded() == ["demo", "other"], q.stderr)
reset(); put("store.json", {"demo": "lost"}); q = add()
check("and a new user's only key is kept", q.returncode == 1 and keys() == ["AKIAFAKE1"] and boards_recorded() == ["demo"], q.stderr)
reset(1); put("store.json", {"demo": "killed"}); q = add()
check("a killed store may have taken it: nothing is deleted", q.returncode == 1 and keys() == ["AKIAFAKE1", "AKIAFAKE2"], q.stderr)
slow = ("import importlib.util as u, sys; s = u.spec_from_file_location('m', %r); m = u.module_from_spec(s); "
        "s.loader.exec_module(m); give = m.give\n"
        "def quick(*a):\n    m.TIMEOUT = 1\n    return give(*a)\n"
        "m.give = quick; sys.exit(m.main(sys.argv[1:]))" % TOOL)
reset(1); put("store.json", {"demo": "slow"}); q = add(code=slow)
check("a store past its time may have taken it: nothing is deleted",
      q.returncode == 1 and keys() == ["AKIAFAKE1", "AKIAFAKE2"] and "did not end" in q.stderr, q.stderr)
reset(1); q = run("add", "--member", "ann", "--board", "demo", "--", os.path.join(M, "no-such-store"))
check("a store that cannot be run stops before any change", q.returncode == 1 and keys() == ["AKIAFAKE1"], q.stderr)
reset(); put("history.json", "enabled"); q = add()
check("the CLI's history, which would save the key, is refused", q.returncode == 1 and state() == {}, q.stderr)
reset(); put("cut.json", True); q = add()
check("a cut-off reply to the key's creation is an error", q.returncode == 1 and not stored() and "may have been made" in q.stderr, q.stderr)
reset(); put("fail.json", ["create-access-key"]); q = add()
check("a failed call says its error code only", q.returncode == 1 and "(AccessDenied)" in q.stderr, q.stderr)

reset(2, inline={"sala-job-model": {}}); q = run("remove", "--member", "ann")
check("remove takes the keys, the policy and the user", q.returncode == 0 and state() == {}, q.stderr)
q = run("remove", "--member", "ann")
check("remove of a user that is not there is done", q.returncode == 0, q.stderr)
for name, user in (("a group", {"groups": [{"GroupName": "g"}]}), ("another inline policy", {"inline": {"x": {}}}),
                   ("an attached policy", {"attached": [{"PolicyName": "x"}]})):
    reset(1, **user); had = state(); q = run("remove", "--member", "ann")
    check("remove of a user with %s deletes nothing and says so" % name, q.returncode == 1 and state() == had, q.stderr)
reset(2, inline={"sala-job-model": {}})
put("state.json", {"sala-jobs-ops": state()["sala-jobs-ann"]}); had = state()
q = [add("--delete-key", "older", member="ops"), run("remove", "--member", "ops")]
check("`ops` is refused before any key is touched", [x.returncode for x in q] == [2, 2] and state() == had and not stored(), q[0].stderr + q[1].stderr)
odd = "O'Neil; $x @Example.invalid"
reset(); q = add(member=odd)
check("the store gets the member exactly as given, as one argument", q.returncode == 0 and stored()[0][0][3:5] == ["--member", odd], q.stderr)
reset()
check("usage errors exit 2 and change nothing",
      [run(*a).returncode for a in (("add", "--member", "ann", "--board", "demo"), ("add", "--member", "ann", "--", "true"),
                                    ("add", "--member", "ann", "--board", "../x", "--", "true"), ("remove",), ())] == [2] * 5
      and state() == {})
check("no key and no traceback was ever printed", not any(w in p for p in printed for w in ("FAKESECRET", "AKIAFAKE", "Traceback")), printed)
sys.exit(1 if bad else 0)
PY
python3 "$T/model.py" || fail=1
exit "${fail:-0}"
