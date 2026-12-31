#!/usr/bin/env python3
"""machinereadings.py: ask each configured machine over ssh and put one file of readings where the web pages run
(docs/machine-readings.md).

  machinereadings.py collect --config <file.toml> [--dry-run]

One run asks every machine whether it answers and which claude and sala it runs, takes a CPU and memory sample when the
last is machinehealth.PERIOD_S old (lib/machinehealth.py keeps the series, in the state folder), and puts
machine-readings.json into each [[put]] by temporary file and rename. The asked machines are only read. ssh's own
messages are never printed or stored.
"""

from __future__ import annotations

import argparse
import fcntl
import importlib.util
import json
import os
import re
import shlex
import sys
import tempfile
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HOST_S = 35  # one machine's whole time, all its logins together
PUT_S = 15  # one put's whole time; the puts run at once, after the machines: under a minute in all
SLOTS_MAX = 1024 * 1024  # bytes the test slots answer may be
HOSTS_MAX, ROWS_MAX, LABEL_MAX = 20, 200, 80
HOST_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,39}")
SESSION_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
LABEL_WORD_RE = re.compile(r"[A-Za-z0-9_-]{1,60}((\.test|\.spec)?\.(py|sh|go|rs|ts|tsx|js|mjs))?")
DASHED_QUAD_RE = re.compile(r"\d{1,3}(-\d{1,3}){3}")
VERSION_RES = {
    "claude": re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,6}([-+][A-Za-z0-9.]{1,20})?"),
    "sala": re.compile(r"[0-9a-f]{4,40}"),
}
MAX_FILE = 1024 * 1024 - 1  # the readings file stays under 1 MiB
FIELDS = ("online", "versions", "cpu", "mem")
ADDRESS_RE = re.compile(r"@|:|\d+\.\d+\.\d+\.\d+")  # a target that is more than an ssh alias is not printed

# POSIX sh on the asked machine's stdin: it only reads. `</dev/null`: the script itself is on stdin.
# sala's commit is the checkout the `sala` command links into, read as lib/machines.py `sala_commit` reads it.
# The usual places of an install a login without the user's shell profile does not have on PATH come last.
VERSIONS = """PATH="$HOME/.local/bin:$HOME/.claude/local:$PATH:/usr/local/bin:$HOME/.npm-global/bin:$HOME/.npm/bin:$HOME/.bun/bin:$HOME/.volta/bin:$HOME/bin"
for d in "$HOME"/.nvm/versions/node/*/bin; do [ -d "$d" ] && nvm="$d:$nvm"; done
PATH="$PATH:$nvm"; PATH=${PATH%:}
limit=; command -v timeout >/dev/null 2>&1 && limit="timeout 10"
echo answered
command -v claude >/dev/null 2>&1 && echo "claude $($limit claude --version </dev/null 2>/dev/null | head -n 1)"
root=$HOME/salamander
s=$(command -v sala 2>/dev/null) && s=$(readlink -f "$s" 2>/dev/null) && root=$(dirname "$(dirname "$s")")
[ -e "$root/.git" ] && echo "sala $(GIT_OPTIONAL_LOCKS=0 git -C "$root" rev-parse --short HEAD </dev/null 2>/dev/null)"
exit 0
"""

# what `python3 -` gets for the test slots: the module's source run as a module (not as a program), then its reading()
SLOTS = """import json, os, sys, types
m = types.ModuleType("testslots")
sys.modules["testslots"] = m
exec(compile({source!r}, "testslots.py", "exec"), m.__dict__)
print(json.dumps(m.reading(os.path.expanduser({folder!r}), {now!r})))
"""


def _health():
    mod = sys.modules.get("sala_lib_machinehealth")
    if mod is None:
        spec = importlib.util.spec_from_file_location(
            "sala_lib_machinehealth", Path(__file__).resolve().parent / "machinehealth.py"
        )
        mod = importlib.util.module_from_spec(spec)
        sys.modules["sala_lib_machinehealth"] = mod
        spec.loader.exec_module(mod)
    return mod


# ---- the config ------------------------------------------------------------------------------------------------------


def _need(ok: bool, what: str) -> None:
    if not ok:
        raise ValueError(what)


def load_config(path: Path) -> dict:
    """{state: Path, ssh_config: path or "", machines: {name: target}, puts: [(target, path)], slots: {ssh, module, dir} | None}.
    ValueError names the key that is wrong, never its value."""
    with open(path, "rb") as f:
        d = tomllib.load(f)
    _need(isinstance(d.get("state"), str) and d["state"] != "", "state must be a folder")
    ssh_config = d.get("ssh_config")
    if ssh_config is not None:
        ok = isinstance(ssh_config, str) and ssh_config != "" and Path(ssh_config).expanduser().is_file()
        _need(ok, "ssh_config must name a regular file")
        ssh_config = str(Path(ssh_config).expanduser())
    machines = d.get("machines", {})
    _need(isinstance(machines, dict), "machines must be tables")
    for m in machines.values():
        _need(isinstance(m, dict) and isinstance(m.get("ssh"), str), 'every machine needs ssh = "<target>"')
    puts = d.get("put", [])
    _need(isinstance(puts, list), "put must be [[put]] tables")
    for p in puts:
        _need(
            isinstance(p, dict)
            and isinstance(p.get("ssh"), str)
            and isinstance(p.get("path"), str)
            and p["path"].startswith("/"),
            "every [[put]] needs ssh and an absolute path",
        )
    slots = d.get("test_slots")
    _need(
        slots is None
        or (isinstance(slots, dict) and all(isinstance(slots.get(k), str) for k in ("ssh", "module", "dir"))),
        "test_slots needs ssh, module and dir",
    )
    return {
        "state": Path(d["state"]).expanduser(),
        "ssh_config": ssh_config or "",
        "machines": {n: m["ssh"] for n, m in machines.items()},
        "puts": [(p["ssh"], p["path"]) for p in puts],
        "slots": slots,
    }


# ---- the commands ----------------------------------------------------------------------------------------------------


def slots_argv(target: str) -> list[str]:
    return _health().ssh_argv(target, "python3 -") if target else [sys.executable, "-"]


def put_argv(target: str, path: str, size: int | str) -> list[str]:
    """Content on stdin to a temporary file beside `path`, renamed over it only when all of it arrived."""
    folder, q = shlex.quote(os.path.dirname(path)), shlex.quote
    script = (
        f"trap 'exit 1' HUP INT TERM; [ ! -d {q(path)} ] || exit 1; umask 022; "
        f"mkdir -p -- {folder} && t=$(mktemp {folder}/.machine-readings.XXXXXX) || exit 1; "
        f"""trap 'rm -f -- "$t"' EXIT; cat > "$t" && [ "$(wc -c < "$t")" -eq {size} ] && chmod 0644 "$t" && """
        f"""mv -f -- "$t" {q(path)}"""
    )
    return _health().ssh_argv(target, "sh -c " + q(script)) if target else ["sh", "-c", script]


def dry_run(cfg: dict) -> None:
    def shown(argv: list[str], target: str) -> str:
        return shlex.join("<target>" if a == target and ADDRESS_RE.search(a) else a for a in argv)

    mh = _health()
    mh.SSH_CONFIG = cfg.get("ssh_config", "")
    for name, target in cfg["machines"].items():
        opts = ("-M", "-o", "ControlPath=<tmp>/c", "-o", f"ControlPersist={mh.SSH_TIMEOUT}")
        line = shown(mh.ssh_argv(target, "sh -s", opts), target)
        print(f"{name}: {line} < the version script")
        print(f"{name}: {line} < the CPU and memory probe (when the last sample is {mh.PERIOD_S} s old)")
    if cfg["slots"]:
        target = cfg["slots"]["ssh"]
        print(f"test slots: {shown(slots_argv(target), target)} < the testslots module and its reading() call")
    for i, (target, path) in enumerate(cfg["puts"], 1):
        print(f"put {i}: {shown(put_argv(target, path, '<bytes>'), target)} < machine-readings.json")


# ---- one machine -----------------------------------------------------------------------------------------------------


def _versions(out: str) -> tuple[dict | None, dict]:
    """(versions, why) from the VERSIONS script's output; "" when it never ran."""
    said = {w[0]: w[1:] for w in (ln.split() for ln in out.splitlines()) if w}
    got = {k: said[k][0] if said.get(k) and r.fullmatch(said[k][0]) else "" for k, r in VERSION_RES.items()}
    missing = {k: "error" if k in said or "answered" not in said else "none_here" for k, v in got.items() if not v}
    if len(missing) < len(got):
        return got, missing
    return None, {"versions": "error" if "error" in missing.values() else "none_here"}


def _point_ok(p: list, now: int) -> bool:
    """A stored point whose figures can be: it comes from another machine's words."""
    bounds = ((0, now + 3600), (1, 100), (3, 100), (5, 86400))
    waits = all(p[i] is None or _number(p[i], 100) is not None for i in (2, 4))
    return waits and all(_number(p[i], top) is not None for i, top in bounds)


def ask(state: Path, name: str, target: str, listed: set[str]) -> dict:
    """One machine's entry, but for last_seen."""
    mh = _health()
    report: dict = {}
    deadline = time.monotonic() + HOST_S
    out = mh.probe(target, script=VERSIONS, report=report, deadline=deadline)
    now = int(time.time())
    entry = {
        "read_at": now,
        "last_seen": None,
        "online": True,
        "versions": None,
        "cpu": None,
        "mem": None,
        "points": [],
        "why": {},
    }
    if target and (report.get("rc") is None or report["rc"] == 255):
        refused = report.get("refused", False)
        entry["online"] = None if refused else False
        entry["why"] = dict.fromkeys(FIELDS, "no_login" if refused else "unreachable")
    path = mh.doc_path(state, name)
    tried = False
    if entry["online"] is True:
        entry["versions"], entry["why"] = _versions(out)
        if path:
            last = mh.read_doc(path).get("last")
            if not last or now - last["t"] >= mh.PERIOD_S:
                tried = True
                raw = mh.parse(mh.probe(target, state / f".{path.stem}.hold", deadline=deadline), time.time())
                if raw:
                    mh.record(state, name, raw, listed)
    doc = mh.read_doc(path) if path else {}
    points, last = doc.get("points", []), doc.get("last")
    points = [p for p in points if _point_ok(p, now)]
    entry["points"] = [p for p in points if now - mh.WINDOW_S < p[0]]
    impossible = False
    if entry["online"] is True:
        if last and -mh.PERIOD_S <= now - last["t"] <= 2 * mh.PERIOD_S:
            entry["mem"] = _number(last["mem"], 100)
            impossible = entry["mem"] is None
            entry["cpu"] = points[-1][1] if points and points[-1][0] == last["t"] else None
        for k in ("cpu", "mem"):
            if entry[k] is None:
                entry["why"][k] = "error" if impossible or (tried and entry["mem"] is None) else "none_here"
    return entry


def _number(v, top: float):
    """`v` when it is a number from 0 to `top`, else None (NaN and the infinities too)."""
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= top else None


def _word(v, pattern: re.Pattern) -> str:
    return v if isinstance(v, str) and pattern.fullmatch(v) and not DASHED_QUAD_RE.search(v) else ""


def _label(v) -> str:
    """A run's label when every word of it is a plain word or a file's base name: no address, host name or path fits."""
    if not isinstance(v, str) or len(v) > LABEL_MAX:
        return ""
    ok = all(_word(w.removesuffix(":"), LABEL_WORD_RE) for w in v.split(" ")) if v else False
    return v if ok else ""


def clean_slots(got, now: int) -> dict:
    """The module's answer rebuilt field by field; ValueError when it is not one. What is over a limit counts as bad."""
    if not (isinstance(got, dict) and isinstance(got.get("ok"), bool) and isinstance(got.get("hosts"), dict)):
        raise ValueError("not a reading")
    bad = int(_number(got.get("bad"), 10**6) or 0)
    hosts: dict = {}
    for name, h in got["hosts"].items():
        if len(hosts) >= HOSTS_MAX or not _word(name, HOST_RE) or not isinstance(h, dict):
            bad += 1
            continue
        total = h.get("total")
        row = {"total": total if isinstance(total, int) and _number(total, 1000) is not None else 0}
        for key in ("running", "waiting"):
            runs = h.get(key) if isinstance(h.get(key), list) else []
            bad += max(0, len(runs) - ROWS_MAX)
            row[key] = [{"session": _word(r.get("session"), SESSION_RE), "label": _label(r.get("label")),
                         "since": _number(r.get("since"), now + 300) or 0}
                        for r in runs[:ROWS_MAX] if isinstance(r, dict)]
        hosts[name] = row
    return {"at": now, "ok": got["ok"], "bad": bad, "hosts": hosts}


def test_slots(cfg: dict | None) -> dict:
    """{at, ok, bad, hosts}: at is this run's time; not ok with no hosts when there is no [test_slots] or it cannot be
    read."""
    now = int(time.time())
    none = {"at": now, "ok": False, "bad": 0, "hosts": {}}
    if not cfg:
        return none
    try:
        source = Path(cfg["module"]).expanduser().read_text(encoding="utf-8")
        script = SLOTS.format(source=source, folder=cfg["dir"], now=now)
        rc, out = _health().run_limited(slots_argv(cfg["ssh"]), script, HOST_S, cap=SLOTS_MAX)
        if rc == 0:
            return clean_slots(json.loads(out.strip().splitlines()[-1]), now)
    except Exception:   # noqa: BLE001 - whatever the answer is, the run goes on
        pass
    print("machine-readings: the test slots were not read", file=sys.stderr)
    return none


# ---- the run ---------------------------------------------------------------------------------------------------------


def _save(path: Path, doc: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f, separators=(",", ":"))
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _seen(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in d.items() if isinstance(v, int)} if isinstance(d, dict) else {}


def encode(doc: dict) -> bytes:
    """The file's bytes, at most MAX_FILE: the oldest points of all the machines go first."""
    while True:
        content = json.dumps(doc, separators=(",", ":"), allow_nan=False).encode()
        times = sorted(p[0] for m in doc["machines"].values() for p in m["points"])
        if len(content) <= MAX_FILE or not times:
            break
        cut = times[min(len(times) - 1, (len(content) - MAX_FILE) // 40)]  # a point is about 40 bytes
        for m in doc["machines"].values():
            m["points"] = [p for p in m["points"] if p[0] > cut]
    if len(content) > MAX_FILE and doc["test_slots"]["hosts"]:  # no point left to drop: only the slots can be this big
        print("machine-readings: the test slots are too big for the file", file=sys.stderr)
        doc["test_slots"] = {"at": doc["test_slots"]["at"], "ok": False, "bad": 0, "hosts": {}}
        return encode(doc)
    return content


def put(target: str, path: str, content: bytes) -> bool:
    argv = put_argv(target, path, len(content))
    return _health().run_limited(argv, content.decode("ascii"), PUT_S)[0] == 0


def collect(cfg: dict) -> int:
    state = cfg["state"]
    state.mkdir(parents=True, exist_ok=True)
    with open(state / ".lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("machine-readings: another run holds the lock")
            return 0
        _health().SSH_CONFIG = cfg.get("ssh_config", "")  # loaded before the threads: two loading it at once would see it half made
        listed = {n.lower() for n in cfg["machines"]}

        def one(item: tuple[str, str]) -> dict:
            try:
                return ask(state, item[0], item[1], listed)
            except Exception as e:  # one machine's trouble is its own
                print(f"machine-readings: {item[0]}: not read ({type(e).__name__})", file=sys.stderr)
                return {
                    "read_at": int(time.time()),
                    "last_seen": None,
                    "online": None,
                    "versions": None,
                    "cpu": None,
                    "mem": None,
                    "points": [],
                    "why": dict.fromkeys(FIELDS, "error"),
                }

        # a thread each, and one for the slots: no machine waits for another's turn
        with ThreadPoolExecutor(max_workers=len(cfg["machines"]) + 1) as pool:
            slots = pool.submit(test_slots, cfg["slots"])
            machines = dict(zip(cfg["machines"], pool.map(one, cfg["machines"].items()), strict=True))
        seen = _seen(state / "seen.json")
        for name, entry in machines.items():
            if entry["online"] is True:
                seen[name] = entry["read_at"]
            entry["last_seen"] = seen.get(name)
        _save(state / "seen.json", seen)
        doc = {"schema": 1, "written": int(time.time()), "machines": machines, "test_slots": slots.result()}
        content = encode(doc)
        if len(content) > MAX_FILE:
            print("machine-readings: the file is over its size even with no points; nothing put", file=sys.stderr)
            return 1
        with ThreadPoolExecutor(max_workers=max(1, len(cfg["puts"]))) as pool:
            done = list(pool.map(lambda p: put(p[0], p[1], content), cfg["puts"]))
        failed = [i for i, ok in enumerate(done, 1) if not ok]
        for i in failed:
            print(f"machine-readings: put {i} failed", file=sys.stderr)
        answered = sum(e["online"] is True for e in machines.values())
        print(
            f"machine-readings: {answered} of {len(machines)} machines answered, "
            f"{len(cfg['puts']) - len(failed)} of {len(cfg['puts'])} puts done"
        )
        return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="machinereadings.py")
    sub = ap.add_subparsers(dest="verb", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--config", required=True, type=Path)
    c.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    try:
        cfg = load_config(args.config.expanduser())
    except (OSError, ValueError) as e:
        why = str(e) if type(e) is ValueError else type(e).__name__
        print(f"machine-readings: the config cannot be used: {why}", file=sys.stderr)
        return 2
    if args.dry_run:
        dry_run(cfg)
        return 0
    return collect(cfg)


if __name__ == "__main__":
    sys.exit(main())
