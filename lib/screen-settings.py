#!/usr/bin/env python3
"""Copy the screen server's settings to the second machine (docs/web-proxy.md, *Screens on one machine, sessions on another*).

Run on the machine that runs sala, not on the screen machine:

    python3 lib/screen-settings.py [--from FILE]... [--check] [--overwrite] <ssh destination>

A setting is taken from the first of: --from FILE (NAME=value lines, the last --from wins), this environment, the running
sala-web.service, sala's config file. The second machine gets ~/.config/sala-screen/env, mode 600, and the files its *_FILE settings
name, mode 600. Its other lines are kept. Where it holds a different value, nothing at all is written unless --overwrite is given; the
same where a *_FILE setting there names a file outside that folder which does not already hold these bytes. In a value sent as it is,
a leading ~ and $HOME mean the second machine's home.
--check writes nothing and says for each name whether that machine has it: the running server's settings where its account's install has
listed their names (/etc/sala-screen.names), else ~/.config/sala-screen/env.

No value is printed, and none is an argument of any command: they travel on ssh's standard input only.
Exit: 0 done; 1 something required is missing, differs or failed there; 2 usage; 3 ssh failed.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

REQUIRED, OPTIONAL = "required", "optional"

# copied as they are
VALUES = {
    "SALA_SIGNIN_CHECK_URL": REQUIRED,
    "SALA_SCREEN_NAME": REQUIRED,
    "SALA_SCREEN_SESSION_ADDRESS": REQUIRED,
    "SALA_SCREEN_SESSION_NAME": REQUIRED,
    "SALA_BOARD_URL": OPTIONAL,
    "SALA_BOARD_ORIGINS": OPTIONAL,
    "SALA_OWNER_EMAILS": OPTIONAL,
    "SALA_OWNER_IDENTITY_HEADER": OPTIONAL,
    "SALA_OWNER_NAME": OPTIONAL,
    "SALA_REQUIRE_SIGNIN": OPTIONAL,
    "SALA_TRUSTED_PROXY_KEY_HEADER": OPTIONAL,
    "SALA_APP_ORIGINS": OPTIONAL,
    "SALA_APP_SIGNIN_SCHEME": OPTIONAL,
    "SALA_APP_SIGNIN_LINK_ONLY": OPTIONAL,
    "SALA_APP_LINK_URL": OPTIONAL,
    "SALA_APP_LINK_PACKAGE": OPTIONAL,
    "SALA_APP_LINK_CERT_SHA256": OPTIONAL,
    "SALA_WEB_PATH_PREFIX": OPTIONAL,
    "SALA_SCREEN_PORT": OPTIONAL,
    "SALA_SCREEN_BIND": OPTIONAL,
    "SALA_SCREEN_RELAY_ADDRESS": OPTIONAL,
    "SALA_SCREEN_SESSION_CA": OPTIONAL,
    "SALA_SCREEN_PEERS_ADDRESS": OPTIONAL,
    "SALA_SCREEN_PEERS_NAME": OPTIONAL,
    "SALA_SCREEN_PEERS_CA": OPTIONAL,
    "SALA_CHAT_SESSION": OPTIONAL,
    "SALA_HELP_SESSION": OPTIONAL,
    "SALA_BRAND_SUFFIX": OPTIONAL,
    "SALA_CANVAS_FORWARD": OPTIONAL,
    "SALA_CANVAS_FORWARD_URL": OPTIONAL,
}
LISTS = ("SALA_OWNER_EMAILS", "SALA_APP_ORIGINS", "SALA_BOARD_ORIGINS")
# the setting names a file here; the file is copied, and there the setting names the copy: name -> (need, file name there)
FILES = {
    "SALA_TRUSTED_PROXY_KEY_FILE": (REQUIRED, "proxy-key"),
    "SALA_APP_SESSION_SECRET_FILE": (OPTIONAL, "app-session-secret"),
    "SALA_APP_GOOGLE_CLIENT_ID_FILE": (OPTIONAL, "app-google-client-id"),
    "SALA_APP_GOOGLE_AZP_FILE": (OPTIONAL, "app-google-azp"),
    "SALA_SCREEN_PEERS_KEY_FILE": (OPTIONAL, "peers-key"),
}
# paths on the second machine, where the certificate is put by hand: name -> (need, file name there when the setting is not given)
THERE = {
    "SALA_SCREEN_CERT": (REQUIRED, "screen.crt"),
    "SALA_SCREEN_TLS_KEY": (REQUIRED, "screen.key"),
}
NEED = {**VALUES, **{n: v[0] for n, v in FILES.items()}, **{n: v[0] for n, v in THERE.items()}}

# Runs on the second machine as `python3 -c`. It holds no value: those arrive as JSON on stdin, and only names and states go back.
REMOTE = r'''
import base64, json, os, re, sys, tempfile

def unquote(v):
    v = v.strip()
    if len(v) > 1 and v[0] == v[-1] == '"':
        return re.sub(r"\\(.)", r"\1", v[1:-1])
    if len(v) > 1 and v[0] == v[-1] == "'":
        return v[1:-1]
    return v

def expand(v, home):   # sala's reading of ~ and $HOME, with this machine's home
    if v == "~" or v.startswith("~/"):
        v = home + v[1:]
    return v.replace("${HOME}", home).replace("$HOME", home)

def quote(v):
    if v == v.strip() and not set(v) & set("\"'\\"):
        return v
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'

def read(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None

def write(path, data):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".new-")   # mode 600 from the start
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def run(job):
    home = os.path.expanduser("~")
    folder = os.path.join(home, ".config", "sala-screen")
    envfile = os.path.join(folder, "env")
    text = (read(envfile) or b"").decode("utf-8")
    lines = text.splitlines()
    name_of = lambda line: (re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)=", line) or [None, None])[1]
    have = {name_of(l): unquote(l.split("=", 1)[1]) for l in lines if name_of(l)}
    if job["check"]:
        if job["live"]:   # the account's settings are closed to this user; its install lists the names that are set
            root = os.environ.get("SALA_SCREEN_ROOT", "")   # the tests' stand-in for /
            listed = read(root + "/etc/sala-screen.names")
            if listed is not None:
                job["source"] = "live"
                set_there = dict((l.split() + [""])[:2] for l in listed.decode("utf-8").splitlines() if l.strip())
                return {n: "missing" if n not in set_there else "nofile" if set_there[n] else "present" for n in job["names"]}
            job["source"] = "unlisted" if os.path.isdir(root + "/etc/sala-screen") else ""
        state = {}
        for name in job["names"]:
            value = have.get(name, "")
            if not value:
                state[name] = "missing"
            elif name in job["paths"] and not (os.path.isfile(value) and os.path.getsize(value)):
                state[name] = "nofile"
            else:
                state[name] = "present"
        return state
    state, env, files = {}, {}, {}
    for name, value in job["values"].items():
        value = expand(value, home)
        state[name] = "same" if have.get(name) == value else "differs" if have.get(name) else "written"
        env[name] = value
    for name, spec in job["files"].items():
        data = base64.b64decode(spec["data"])
        path = have.get(name) or os.path.join(folder, spec["file"])
        if not os.path.isabs(path):
            state[name], path = "differs", os.path.join(folder, spec["file"])
        else:
            old = read(path)
            state[name] = "same" if old == data and have.get(name) == path else "written" if old is None or old == data else "differs"
            parent, root = os.path.realpath(os.path.dirname(path)), os.path.realpath(folder)   # where a write would land
            if old != data and not job["overwrite"] and os.path.commonpath([parent, root]) != root:
                state[name] = "outside"
        env[name] = path
        files[name] = (path, data)
    for name, file in job["there"].items():
        if not have.get(name):
            env[name] = os.path.join(folder, file)
            state[name] = "written"
    if {"differs", "outside"} & set(state.values()) and not job["overwrite"]:
        return {n: s if s != "written" else "held" for n, s in state.items()}
    os.makedirs(folder, mode=0o700, exist_ok=True)
    os.chmod(folder, 0o700)
    for name, (path, data) in files.items():
        if read(path) != data:
            write(path, data)
        os.chmod(path, 0o600)
    changed = {n: v for n, v in env.items() if have.get(n) != v}
    if changed:
        kept = [l for l in lines if name_of(l) not in changed]
        write(envfile, "".join(l + "\n" for l in kept + [n + "=" + quote(v) for n, v in changed.items()]).encode("utf-8"))
    if os.path.exists(envfile):
        os.chmod(envfile, 0o600)
    return {n: "replaced" if s == "differs" else s for n, s in state.items()}

try:
    job = json.load(sys.stdin)
    state = run(job)
    print(json.dumps({"state": state, "source": job.get("source", "")}))
except BaseException as e:   # the type alone: a message or a traceback could carry a value
    print(json.dumps({"error": type(e).__name__}))
'''

WORDS = {
    "written": "copied",
    "same": "already the same",
    "replaced": "replaced",
    "differs": "DIFFERS there (kept)",
    "held": "not copied (another one blocks it)",
    "outside": "NOT written (there it names a file outside ~/.config/sala-screen)",
    "present": "present",
    "missing": "missing",
    "nofile": "missing (set, but the file it names is not there)",
}

# what --check says about where the names below were read
SOURCES = {
    "live": "The running server's settings, by name (/etc/sala-screen.names there):",
    "unlisted": "The screen server's account is installed there but has no list of its settings: run its install again.\n"
                "Read from the copy in ~/.config/sala-screen instead:",
}

CERTIFICATE = """\
The second machine's root step takes these settings and fetches its certificate, from a clone only root can change
(docs/web-proxy.md, *The screen server's account*):
  sudo bash /root/sala-screen-setup/web/contrib/sala-screen-account install --settings ~/.config/sala-screen --allow <sessions' address:port>
  sudo bash /root/sala-screen-setup/web/contrib/sala-screen-account cert <SALA_SCREEN_NAME>
The second runs `tailscale cert`. It expires after 90 days: run it again before then."""


def config_value(raw: str) -> str:
    """A value of sala's config file, read as sala_web.config reads it (text, never sourced); ~ and $HOME are left for `expand`."""
    raw = raw.strip()
    if raw[:1] in ("'", '"'):
        end = raw.find(raw[0], 1)
        value = raw[1:end] if end > 0 else raw[1:]
    else:
        value = re.split(r"\s+#", raw, maxsplit=1)[0].strip()
    return value


def expand(value: str) -> str:
    """A path on this machine: a leading ~ and $HOME are this home. A value bound for the second machine is expanded there instead."""
    home = str(Path.home())
    if value.startswith("~/") or value == "~":
        value = home + value[1:]
    return value.replace("${HOME}", home).replace("$HOME", home)


def assignments(text: str) -> dict[str, str]:
    found = {}
    for line in text.splitlines():
        m = re.match(r"\s*(?:export\s+)?(SALA_[A-Z0-9_]+)=(.*)$", line)
        if m:
            found[m[1]] = config_value(m[2])
    return found


def running_web() -> dict[str, str]:
    """The SALA_ settings of the running sala-web, its unit's drop-ins and environment files included; empty when it cannot be asked."""
    try:
        pid = subprocess.run(["systemctl", "--user", "show", "-p", "MainPID", "--value", "sala-web.service"],
                             capture_output=True, text=True, timeout=10).stdout.strip()
        if not pid.isdigit() or pid == "0":
            return {}
        raw = Path(f"/proc/{pid}/environ").read_bytes()
    except (OSError, subprocess.SubprocessError):
        return {}
    pairs = (p.decode("utf-8", "replace").partition("=") for p in raw.split(b"\0"))
    return {name: value for name, eq, value in pairs if eq and name.startswith("SALA_")}


def settings(extra: list[str]) -> dict[str, str]:
    path = os.environ.get("SALA_CONFIG") or str(Path.home() / ".config" / "salamander" / "config")
    try:
        found = assignments(Path(path).read_text("utf-8"))
    except FileNotFoundError:
        found = {}
    for layer in (running_web(), dict(os.environ), *(assignments(Path(f).read_text("utf-8")) for f in extra)):
        found.update({name: value for name, value in layer.items() if value and name.startswith("SALA_")})
    return found


def stop(message: str, code: int = 2) -> None:
    print(f"screen-settings: {message}", file=sys.stderr)
    raise SystemExit(code)


def gather(found: dict[str, str]) -> tuple[dict, dict]:
    """What there is to send: (values, files)."""
    values, files = {}, {}
    for name in [*VALUES, *THERE]:
        value = found.get(name, "")
        value = " ".join(value.split()) if name in LISTS else value
        if not value:
            continue
        if any(c in value for c in "\r\n\0"):
            stop(f"{name} holds a line break; nothing was sent")
        values[name] = value
    for name, (_, file) in FILES.items():
        if not found.get(name):
            continue
        try:
            data = Path(expand(found[name])).read_bytes()
        except OSError:
            stop(f"{name} names a file that cannot be read here; nothing was sent")
        if not data.strip():
            stop(f"{name} names an empty file here; nothing was sent")
        files[name] = {"file": file, "data": base64.b64encode(data).decode("ascii")}
    return values, files


def ask(host: str, job: dict) -> tuple[dict[str, str], str]:
    command = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, "python3 -c " + shlex.quote(REMOTE)]
    try:
        done = subprocess.run(command, input=json.dumps(job), capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        stop(f"ssh failed ({type(e).__name__})", 3)
    if done.returncode == 255:   # ssh's own failure; its words are about the connection
        stop("ssh failed: " + (done.stderr.strip().splitlines() or ["no reason given"])[-1][:160], 3)
    try:
        answer = json.loads(done.stdout.strip().splitlines()[-1])
        if "error" in answer:
            error = str(answer["error"])
            stop(f"failed on the second machine ({error if error.isidentifier() else 'unreadable'})", 1)
        return {n: s for n, s in answer["state"].items() if n in NEED and s in WORDS}, str(answer.get("source", ""))
    except (ValueError, IndexError, KeyError, TypeError, AttributeError):
        stop(f"no answer from the second machine (exit {done.returncode}); it needs python3", 1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    parser.add_argument("host", help="the second machine's ssh destination")
    parser.add_argument("--from", dest="extra", action="append", default=[], metavar="FILE", help="a file of NAME=value lines")
    parser.add_argument("--check", action="store_true", help="write nothing; say which names that machine has")
    parser.add_argument("--overwrite", action="store_true", help="replace a different value or file there")
    args = parser.parse_args(argv)
    if args.host.startswith("-") or not re.fullmatch(r"[A-Za-z0-9_.@-]+", args.host):
        stop("that is not an ssh destination")

    if args.check:
        state, source = ask(args.host, {"check": True, "live": True, "names": list(NEED), "paths": [*FILES, *THERE]})
        if source in SOURCES:
            print(SOURCES[source])
        for name, need in NEED.items():
            print(f"{name}: {WORDS[state.get(name, 'missing')]} ({need})")
        return int(any(state.get(n) != "present" for n, need in NEED.items() if need == REQUIRED))

    try:
        found = settings(args.extra)
    except (OSError, UnicodeDecodeError):
        stop("a settings file cannot be read; nothing was sent")
    values, files = gather(found)
    there = {name: file for name, (_, file) in THERE.items() if name not in values}
    job = {"check": False, "overwrite": args.overwrite, "values": values, "files": files, "there": there}
    state, _ = ask(args.host, job)
    for name, need in NEED.items():
        print(f"{name}: {WORDS[state[name]] if name in state else f'not set here ({need})'}")
    if "differs" in state.values():
        print("\nNothing was written. --overwrite replaces what differs.")
    if "outside" in state.values():
        print("\nNothing was written. A *_FILE setting on the second machine names a file outside ~/.config/sala-screen. "
              "Remove that line there, or --overwrite writes the secret to the file it names.")
    if {"differs", "outside"} & set(state.values()):
        return 1
    source = found.get("SALA_ACCOUNT_SOURCE", "")
    if source:
        print("\nSALA_ACCOUNT_SOURCE is not copied: it names this machine's sign-in proxy. Without it the screen server does not know a "
              "browser by the gate's cookie; it knows one by SALA_OWNER_IDENTITY_HEADER (with the proxy key), the app's cookie or an emergency link.")
    if "SALA_OWNER_IDENTITY_HEADER" not in values:
        print("\nSALA_OWNER_IDENTITY_HEADER is not set here. Unless the second machine has it, nobody who comes through a sign-in proxy is known there.")
    print("\n" + CERTIFICATE)
    print("\nOnce the first of these has run, --check says what the running server still lacks.")
    check, _ = ask(args.host, {"check": True, "live": False, "names": list(NEED), "paths": [*FILES, *THERE]})
    lacking = [n for n, need in NEED.items() if need == REQUIRED and check.get(n) != "present"]
    if lacking:
        print("\nStill missing there: " + ", ".join(lacking))
    return int(bool(lacking))


if __name__ == "__main__":
    sys.exit(main())
