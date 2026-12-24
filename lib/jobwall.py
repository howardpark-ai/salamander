#!/usr/bin/env python3
"""lib/jobwall.py — job walls: the root applier that makes this machine match the job records inside an approved list (docs/units.md, "Walled jobs").

Standard library only, no model call. It runs as root from a ROOT-OWNED COPY of this one file (it imports nothing else of this checkout), with the
account that runs sala ("the owner") doing everything that needs the owner's sign-in or files.

  apply [--dry-run]   one pass, what the applier's timer runs: read the approved list and the job records, then make accounts, code, the firewall
                      rule, units and switches match. A list or a record read that fails changes nothing and exits 1; a list's repo that
                      is not fetched has the last fetched list applied, and the pass exits 1.
  guard JOB           a walled unit's ExecStartPre=+: load the firewall rule, and fail (so the job does not start) when it cannot
  after JOB           a walled unit's ExecStopPost=+: the run record, one retry, the failed-job item and a one-off's archive (`sala job alert walled`)
  remove              undo: the units, the accounts, the code and state folders, the firewall rule
  account --board B [--member M]    the account name of a wall

The approved list is JSON, {"jobs": [{name, machine, class, board, member, trigger, schedule, repo, script, args, sign_ins, code, allow, description,
lane, project}]}: `repo` is the checkout as the record holds it, `code` the paths of it that are copied, `script` one file among them, `allow` the
{"address", "port"} pairs the wall may reach besides DNS. A record only switches a listed job on or off. A record that differs from the list in what
runs (class, board, member, repo, script, args, sign_ins, account) leaves the job off; a difference in schedule or wording is reported, not applied.

The settings are /etc/sala-jobs/config.json, written by whoever installs the applier: owner, salamander (that checkout), list_repo, list_ref,
list_path, records (the argv that prints the records as JSON, `{machine}` replaced) or client (stackshot's client.py), and optionally machine, env,
refuse_ports, refuse_nets. SALA_WALL_ROOT and SALA_WALL_{SYSTEMCTL,NFT,SYSUSERS,SYSTEMD_RUN,JOURNALCTL,IP,USERDEL,PASSWD,CONFIG} are for the
tests and are ignored when this runs as root.
"""
import fcntl, hashlib, io, ipaddress, json, os, pwd, re, shlex, shutil, signal, socket, subprocess, sys, tarfile, tempfile, time

MARK = "# written by sala jobwall: edits here are overwritten"
TABLE = "sala_jobs"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,59}$")          # lib/unitjob.py NAME_RE
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,60}$")
SIGN_IN_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,47}$")
SCHEDULE_RE = re.compile(r"^(OnCalendar|OnBootSec|OnStartupSec|OnUnitActiveSec|OnUnitInactiveSec|OnActiveSec)=[A-Za-z0-9 *:/.,~+_-]{1,120}$")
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
OUTPUT_LINES = 200


class Stop(Exception):
    """Nothing can be decided: change nothing."""


def test_env(name):
    return "" if os.geteuid() == 0 else os.environ.get(name, "")


def at(path):
    return test_env("SALA_WALL_ROOT") + path


def command(name, default):
    return shlex.split(test_env("SALA_WALL_" + name) or default)


def config_path():
    return test_env("SALA_WALL_CONFIG") or at("/etc/sala-jobs/config.json")


def units_dir():
    return at("/etc/systemd/system")


def lib_dir():
    return at("/usr/local/lib/sala-jobs")


def state_dir():
    return at("/var/lib/sala-jobs")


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


def run(argv, timeout=60, data=None, env=None, binary=False):
    try:
        return subprocess.run(argv, capture_output=True, text=not binary, timeout=timeout, env=env, cwd="/", **({"input": data} if data is not None else {"stdin": subprocess.DEVNULL}))
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(argv, 127, b"" if binary else "", str(e).encode() if binary else str(e))


def load_config():
    try:
        with open(config_path(), encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError) as e:
        raise Stop("the settings %s cannot be read: %s" % (config_path(), one_line(e)))
    need = ["owner", "salamander", "list_repo", "list_path"] + ([] if cfg.get("records") else ["client"])
    missing = [k for k in need if not cfg.get(k)]
    if missing:
        raise Stop("the settings %s name no %s" % (config_path(), ", ".join(missing)))
    cfg.setdefault("machine", socket.gethostname().split(".")[0].lower())
    cfg.setdefault("list_ref", "origin/main")
    return cfg


def as_owner(cfg, argv, timeout=60, data=None, env=None, binary=False):
    """ARGV as the owner, with a clean environment: the owner's files and sign-in are never read by root."""
    if os.geteuid() == 0:
        pw = pwd.getpwnam(cfg["owner"])
        base = {"HOME": pw.pw_dir, "PATH": "%s/.local/bin:/usr/local/bin:/usr/bin:/bin" % pw.pw_dir, "XDG_RUNTIME_DIR": "/run/user/%d" % pw.pw_uid, "LANG": "C.UTF-8"}
        argv = [shutil.which("runuser") or "runuser", "-u", cfg["owner"], "--"] + argv      # named in full: the clean PATH below does not hold it
    else:
        base = dict(os.environ)
    base.update(cfg.get("env") or {})
    base.update(env or {})
    return run(argv, timeout, data, base, binary)


# ---- the approved list and the records -------------------------------------------------------------------------------------------------------

def read_list(cfg):
    """-> (the entries, whether they are an older fetch's because this one failed)."""
    git = ["git", "-C", cfg["list_repo"]]
    stale = False
    if "/" in cfg["list_ref"]:
        p = as_owner(cfg, git + ["fetch", "--quiet", cfg["list_ref"].split("/")[0]])
        stale = p.returncode != 0
        if stale:
            say("the list's repo was not fetched: " + one_line(p.stderr))
    p = as_owner(cfg, git + ["show", "%s:%s" % (cfg["list_ref"], cfg["list_path"])])
    if p.returncode != 0:
        raise Stop("the approved list was not read: " + one_line(p.stderr))
    try:
        jobs = json.loads(p.stdout)["jobs"]
        assert isinstance(jobs, list) and all(isinstance(j, dict) for j in jobs)
    except (ValueError, KeyError, TypeError, AssertionError):
        raise Stop("the approved list is not {\"jobs\": [{...}]}")
    return jobs, stale


def read_records(cfg):
    argv = cfg.get("records") or ["python3", cfg.get("client"), "get", "jobs", "--machine", "{machine}", "--json"]
    p = as_owner(cfg, [a.replace("{machine}", cfg["machine"]) for a in argv])
    if p.returncode != 0:
        raise Stop("the job records were not read: " + one_line(p.stderr or p.stdout))
    try:
        rows = json.loads(p.stdout)["jobs"]
        return {r["name"]: r for r in rows}
    except (ValueError, KeyError, TypeError):
        raise Stop("the records command did not print {\"jobs\": [...]}")


def account_of(member, board):
    """job-<member>-<board>, or job-ops-<board>; a name sysusers would refuse or cut is shortened and made unique by a hash of the whole."""
    base = "job-%s-%s" % (member or "ops", board)
    clean = re.sub(r"[^a-z0-9_-]", "-", base)
    if clean == base and len(clean) <= ACCOUNT_MAX:
        return clean
    return "%s-%s" % (clean[:ACCOUNT_MAX - 9].rstrip("-"), hashlib.sha256(base.encode()).hexdigest()[:8])


def relative(path):
    """PATH as a plain path inside a repo: no root, no `..`, no private folder, nothing git would read as an option or a pattern."""
    if not isinstance(path, str) or not path or path != os.path.normpath(path) or path.startswith(("/", "-", ":")) or path == "." or any(c in path for c in "*?[\n\\"):
        return False
    return not any(part in PRIVATE_DIRS or part == ".." for part in path.lower().split("/"))


def refusals(e, cfg):
    """Why the applier will not build this entry of the list, whoever approved it; [] when it will."""
    def text(v):
        return isinstance(v, str) and "\n" not in v and "\r" not in v

    if not isinstance(e.get("name"), str) or not NAME_RE.match(e["name"]):
        return ["its name is not a job name"]
    out = []
    cls, board, member = e.get("class"), e.get("board") or "", e.get("member") or ""
    if cls not in CLASSES:
        out.append("class %r gets no wall" % cls)
    if not isinstance(board, str) or not SLUG_RE.match(board):
        out.append("it names no board")
    if cls == "user" and (not isinstance(member, str) or not SLUG_RE.match(member) or member == "ops"):
        out.append("a user job names its member")
    if cls == "operations" and member:
        out.append("an operations job has no member")
    if e.get("trigger", "repeating") not in TRIGGERS:
        out.append("its trigger is none of " + ", ".join(TRIGGERS))
    schedule = e.get("schedule") or []
    if not isinstance(schedule, list) or not all(isinstance(s, str) and SCHEDULE_RE.match(s) for s in schedule):
        out.append("its schedule is not a list of OnCalendar=/On…Sec= lines")
    elif not schedule and e.get("trigger") != "on-demand":
        out.append("it has no schedule")
    repo = e.get("repo")
    if not text(repo) or not os.path.isabs(repo) or repo != os.path.normpath(repo) or any(p in PRIVATE_DIRS for p in repo.lower().split("/")):
        out.append("its repo is not the plain path of a checkout")
    code = e.get("code")
    if not isinstance(code, list) or not code or not all(relative(p) for p in code):
        out.append("its code paths are not plain paths inside the repo, outside " + ", ".join(PRIVATE_DIRS[:-1]))
    elif not relative(e.get("script")) or not any(e["script"] == p or e["script"].startswith(p + "/") for p in code):
        out.append("its script is not in its code paths")
    args = e.get("args") or ""
    try:
        assert text(args)
        shlex.split(args)
    except (AssertionError, ValueError):
        out.append("its arguments are not one line of words")
    signs = e.get("sign_ins") or []
    if not isinstance(signs, list) or not all(isinstance(s, str) and SIGN_IN_RE.match(s) for s in signs):
        out.append("a sign-in name is not a plain name")
    ports = set(REFUSED_PORTS) | set(cfg.get("refuse_ports") or [])
    allow = e.get("allow") or []
    if not isinstance(allow, list):
        return out + ["its allowed addresses are not a list"]
    for pair in allow:
        try:
            ipaddress.ip_address(pair["address"])
            port = pair["port"]
            assert type(port) is int and 0 < port < 65536 and "%" not in pair["address"]
        except (ValueError, KeyError, TypeError, AssertionError):
            out.append("an allowed address is not an IP address and a port")
            continue
        if port in ports:
            out.append("port %d is refused (the web UI's and adb's ports)" % port)
    if not all(text(e.get(k) or "") for k in ("description", "lane", "project")):
        out.append("its description, lane and project are one line each")
    return out


def differences(e, account, record, machine):
    """(what differs in what would run, what differs otherwise) between the record and the list's entry."""
    row = next((m for m in record.get("machines") or [] if m.get("machine") == machine), None)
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


def ensure_code(cfg, e, account, gid):
    """The listed paths of the released commit (the checkout's HEAD), in a root-owned folder only the wall reads. -> the folder; raises ValueError."""
    dest = os.path.join(lib_dir(), "code", account, e["name"])
    git = ["git", "-C", e["repo"]]
    p = as_owner(cfg, git + ["rev-parse"] + ["HEAD:" + c for c in e["code"]])
    if p.returncode != 0:
        raise ValueError("its code is not in the released commit: " + one_line(p.stderr))
    stamp = json.dumps({"code": e["code"], "script": e["script"], "objects": p.stdout.split(), "gid": gid})
    if read(os.path.join(dest, ".tree")) == stamp:
        return dest
    p = as_owner(cfg, git + ["archive", "--format=tar", "HEAD", "--"] + e["code"], binary=True)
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

def systemd_word(word):
    return '"%s"' % word.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$")


def entry_hash(e):
    return hashlib.sha256(json.dumps(e, sort_keys=True).encode()).hexdigest()[:16]


def head_lines(e, account):
    lines = [MARK, "[Unit]", "Description=" + (e.get("description") or "walled job " + e["name"]).replace("%", "%%"), "X-Sala-Wall=" + account]
    lines += ["%s=%s" % (key, e[k].replace("%", "%%")) for key, k in (("X-Model-Lane", "lane"), ("X-Project", "project")) if e.get(k)]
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


def service_text(e, account, code, runner):
    home = "/var/lib/sala-jobs/" + account
    applier = "/usr/bin/python3 -I -S /usr/local/lib/sala-jobs/jobwall.py"
    lines = head_lines(e, account) + [
        "X-Sala-Entry=" + entry_hash(e), "X-Job-Trigger=" + e.get("trigger", "repeating"),
        "ConditionPathExists=!/var/lib/sala-jobs/off/" + e["name"],
        "After=network-online.target nftables.service", "Wants=network-online.target",
        "", "[Service]", "Type=oneshot", "User=" + account, "Group=" + account, "WorkingDirectory=" + code,
        "StateDirectory=sala-jobs/" + account, "StateDirectoryMode=0700",
        "Environment=HOME=%s PATH=/usr/local/lib/sala-jobs/tools:/usr/local/bin:/usr/bin:/bin" % home,
        "ProtectHome=yes", "ProtectProc=invisible", "ProtectSystem=strict", "PrivateTmp=yes", "NoNewPrivileges=yes", "InaccessiblePaths=-/run/tailscale",
        "ExecStartPre=+%s guard %s" % (applier, e["name"]),
        "ExecStart=" + " ".join(systemd_word(w) for w in runner + [os.path.join(code, e["script"])] + shlex.split(e.get("args") or "")),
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
    """-> ({name: {"e", "account", "on", "why"}} to build, {name: why it is refused}, the lines to report)."""
    mine = [e for e in entries if e.get("machine") == cfg["machine"]]
    names = [e.get("name") for e in mine]
    jobs, refused, report = {}, {}, []
    for e in mine:
        name = str(e.get("name"))
        why = refusals(e, cfg)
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
            continue
        jobs[name] = {"e": e, "account": account}
    walls = {}
    for name, j in jobs.items():
        walls.setdefault(j["account"], set()).add((j["e"].get("member") or "", j["e"]["board"]))
    for name in [n for n, j in jobs.items() if len(walls[j["account"]]) > 1]:
        refused[name] = "account %s would be shared by two walls" % jobs.pop(name)["account"]
    for name, j in list(jobs.items()):
        e, record = j["e"], records.get(name)
        if (read(state_file("done", name)) or "").strip() == entry_hash(e) or (record or {}).get("archived"):
            del jobs[name]      # a finished one-off and an archived job have no timer
            continue
        j["on"], j["why"] = False, "no record"
        if record:
            runs, other = differences(e, j["account"], record, cfg["machine"])
            if other:
                report.append("%s: the record's %s differs from the list; the list's is used" % (name, ", ".join(other)))
            if runs:
                j["why"] = "the record's %s differs from the list" % ", ".join(runs)
                report.append("%s: %s, so it is off" % (name, j["why"]))
            else:
                row = next(m for m in record["machines"] if m.get("machine") == cfg["machine"])
                j["on"] = row.get("enabled") is True
                j["why"] = "" if j["on"] else "switched off"
    for name, record in records.items():
        if name not in names and any(m.get("machine") == cfg["machine"] and str(m.get("account")).startswith("job-") for m in record.get("machines") or []):
            report.append("%s: a record names a wall account, but the list does not hold the job" % name)
    report += ["%s: refused: %s" % kv for kv in sorted(refused.items())]
    return jobs, refused, report


def apply(cfg, dry=False):
    (entries, stale), records = read_list(cfg), read_records(cfg)
    jobs, refused, report = decide(cfg, entries, records)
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
    ids = ensure_accounts({j["account"] for j in jobs.values()})
    unbuilt = {}
    for name, j in list(jobs.items()):
        try:
            if j["account"] not in ids:
                raise ValueError("account %s was not made" % j["account"])
            j["code"] = ensure_code(cfg, j["e"], j["account"], ids[j["account"]][1])
            j["runner"] = interpreter(j["e"]["script"], os.path.join(j["code"], j["e"]["script"]))
        except (ValueError, OSError, tarfile.TarError) as e:
            refused[name] = one_line(e)
            report.append("%s: refused: %s" % (name, refused[name]))
            unbuilt[name] = jobs.pop(name)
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
        walls.setdefault(ids[j["account"]][0], []).extend((p["address"], p["port"]) for p in j["e"].get("allow") or [])
    kept = sorted(set(built) & set(refused))
    for name in kept:   # its user stays in the rule, so a run in flight stays walled: with the listed addresses when the entry itself was accepted
        uid_gid, j = account_ids(built[name]), unbuilt.get(name)
        if uid_gid:
            pairs = j["e"].get("allow") or [] if j and j["account"] == built[name] else []
            walls.setdefault(uid_gid[0], []).extend((p["address"], p["port"]) for p in pairs)
    walled = load_firewall(walls, cfg)
    if not walled:
        for j in jobs.values():
            j["on"], j["why"] = False, "no firewall rule"

    gone = sorted(set(built) - set(jobs) - set(refused))
    for name in gone:
        drop_unit(name)
        say("%s: removed" % name)
    reload, restart = bool(gone), set()
    switch = {name: (j["on"], j["why"]) for name, j in jobs.items()}
    switch.update({name: (False, "refused: " + refused[name]) for name in kept})
    for name, (on, why) in sorted(switch.items()):
        off = state_file("off", name)
        if on:
            if remove(off):
                say("%s: switched on" % name)
        elif write(off, why + "\n"):
            say("%s: switched off (%s)" % (name, why))
    for name, j in sorted(jobs.items()):
        service = write(os.path.join(units_dir(), name + ".service"), service_text(j["e"], j["account"], j["code"], j["runner"]))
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
    for name, state in zip(timers, active + ["unknown"] * len(timers)):
        on = switch[name][0]
        if not enabled(name):
            systemctl("enable", name + ".timer")
        if on and (state != "active" or name in restart):
            systemctl("restart", name + ".timer")
        elif not on and state == "active":
            systemctl("stop", name + ".timer")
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
    sala = os.path.join(cfg["salamander"], "bin", "salamander")
    p = as_owner(cfg, [sala, "job", "alert", "walled", unit], 90, lines, env)
    for line in (p.stderr or "").splitlines():
        say(line)
    if p.returncode != 0:
        say("%s: the run was not reported: exit %s" % (job, p.returncode))
    if "retry" in (p.stdout or "").splitlines():
        q = run(command("SYSTEMD_RUN", "systemd-run") + ["--quiet", "--collect", "--unit=sala-wall-retry-" + job, "--on-active=" + RETRY_DELAY, "--timer-property=AccuracySec=1s",
                                                        "--", "systemctl", "start", "--no-block", unit], 30)
        if q.returncode != 0:
            say("%s: the retry was not scheduled: %s" % (job, one_line(q.stderr)))
    skipped = any(l.strip().startswith("sala-run-skipped:") for l in lines.splitlines())
    if env["SERVICE_RESULT"] == "success" and unit_value(text, "X-Job-Trigger") == "one-off" and not skipped:
        write(state_file("done", job), unit_value(text, "X-Sala-Entry") + "\n")      # the applier removes its timer, whatever the record says
        p = as_owner(cfg, [sala, "job", "archive", job], 90)
        if p.returncode != 0:
            say("%s: the one-off ran but its record was not archived: %s" % (job, one_line(p.stderr)))
    return 0


def uninstall():
    if os.path.lexists(os.path.join(units_dir(), APPLIER_TIMER)):   # first, or the next pass builds it all again
        systemctl("disable", "--now", APPLIER_TIMER)
    names = walled_units()
    for name in sorted(names):
        systemctl("stop", name + ".service")
        drop_unit(name)
        say("%s: removed" % name)
    if names:
        systemctl("daemon-reload")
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
    shutil.rmtree(state_dir(), ignore_errors=True)
    say("removed: units, accounts, code, state and the firewall rule")
    return 0


def locked(fn):
    """One applier at a time (the timer and a person's `apply` or `remove`)."""
    path = test_env("SALA_WALL_ROOT") + "/run/sala-jobs.lock"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        return fn()


def main(argv):
    verb, args = (argv[0] if argv else ""), argv[1:]
    if os.geteuid() == 0:
        os.environ["PATH"] = ROOT_PATH
    try:
        if verb == "apply" and args in ([], ["--dry-run"]):
            return apply(load_config(), True) if args else locked(lambda: apply(load_config()))
        if verb == "guard" and len(args) == 1 and NAME_RE.match(args[0]):
            return guard(args[0])
        if verb == "after" and len(args) == 1 and NAME_RE.match(args[0]):
            return after(load_config(), args[0])
        if verb == "remove" and not args:
            return locked(uninstall)
        if verb == "account":
            opts = dict(zip(args[::2], args[1::2]))
            if "--board" in opts and len(args) % 2 == 0 and set(opts) <= {"--board", "--member"}:
                print(account_of(opts.get("--member", ""), opts["--board"]))
                return 0
    except Stop as e:
        say("%s; nothing was changed" % e)
        return 1
    print("usage: jobwall.py apply [--dry-run] | guard JOB | after JOB | remove | account --board B [--member M]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
