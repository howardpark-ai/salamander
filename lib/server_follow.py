#!/usr/bin/env python3
"""The web server's deploy: it follows the branch `released`, and only that (docs/web-server.md). A timer runs it.

It runs as the account that owns the checkout and its environment, fetches over https with no credential, and takes `released`
only when it is a commit `main` holds that contains the running one: never an older one. After the checkout: `uv sync`, restart of the units, probe of the web app. A step that
fails puts the previous commit back, the one way the server goes back. The one step that needs more than this account is the restart, which the machine grants
for these units alone (polkit). Each run writes the status file that sala-web hands out (web/src/sala_web/server_status.py).

Settings, from the environment:
  SALA_FOLLOW_URL            the repository, https://, with no user or password in it
  SALA_FOLLOW_CHECKOUT       the checkout this account owns (made on the first run)
  SALA_FOLLOW_UNITS          the units to restart, space separated
  SALA_FOLLOW_PROBE_URL      an http:// address of the web app on this machine that answers 200 when it is up
  SALA_FOLLOW_PROBE_SOCKET   the unix socket to ask it on, when the app listens on one (optional)
  SALA_FOLLOW_PROBE_SECONDS  how long to wait for that answer after a restart (default 60)
  SALA_STATUS_FILE           the status file

Exit: 0 healthy, 1 this run or the released commit failed (the status says which), 2 a setting is wrong.
"""

from __future__ import annotations

import contextlib
import fcntl
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse

REF = "released"
# the checkout's whole git config, written before every git call: nothing left in it can redirect the remote or run a program
CONFIG = """[core]
\trepositoryformatversion = 0
\tbare = false
\thooksPath = /dev/null
\tlogAllRefUpdates = false
\tcommitGraph = false
[gc]
\tauto = 0
[maintenance]
\tauto = false
"""
# files under .git that would bring in other config, history, attributes or objects
FOREIGN = ("commondir", "config.worktree", "info/attributes", "info/grafts", "objects/info/alternates",
           "objects/info/http-alternates", "shallow")
# under .git: the last commit that answered its probe. A file of the updater's own, not a ref; the status file is only a report
RECORD = "sala-running"
HAVE = "refs/sala/running"  # made from it in each run, so a fetch brings only what is new
TRIES = 3  # a commit that failed this often is left alone until `released` moves: every try restarts the server twice
GIT_S, SYNC_S, RESTART_S = 120, 600, 90


def run(argv: list[str], seconds: int, env: dict | None = None) -> tuple[int, str]:
    """(exit code, stdout); what a failed step printed goes to the journal, which stays on this machine."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=seconds, env=env)
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"{argv[0]}: {e}", file=sys.stderr)
        return 127, ""
    if done.returncode:
        print(f"{' '.join(argv)}: exit {done.returncode}\n{done.stderr[-2000:]}", file=sys.stderr)
    return done.returncode, done.stdout


def remove(path: str) -> None:
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
        return
    with contextlib.suppress(FileNotFoundError):
        os.remove(path)


def write_new(path: str, text: str) -> None:
    """Replace `path` by a new file: whatever sat at either name, a link included, is removed and never written through."""
    part = path + ".part"
    remove(part)
    with open(part, "x", encoding="utf-8") as f:
        f.write(text)
    os.chmod(part, 0o644)  # the web app reads the status as another account
    os.replace(part, path)


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path: str, timeout: float):
        super().__init__("localhost", timeout=timeout)
        self.socket_path = path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.socket_path)


class Follow:
    def __init__(self, env: dict[str, str]):
        self.url = env["SALA_FOLLOW_URL"]
        parts = urllib.parse.urlsplit(self.url)
        if parts.scheme != "https" or "@" in parts.netloc:
            raise ValueError("SALA_FOLLOW_URL must be a https:// address with no user or password")
        self.checkout = env["SALA_FOLLOW_CHECKOUT"]
        self.units = env["SALA_FOLLOW_UNITS"].split()
        if not self.units or any(u.startswith("-") for u in self.units):
            raise ValueError("SALA_FOLLOW_UNITS must name units")
        self.probe_url = urllib.parse.urlsplit(env["SALA_FOLLOW_PROBE_URL"])
        if self.probe_url.scheme != "http" or not self.probe_url.hostname:
            raise ValueError("SALA_FOLLOW_PROBE_URL must be a http:// address on this machine")
        self.probe_socket = env.get("SALA_FOLLOW_PROBE_SOCKET", "")
        self.probe_seconds = float(env.get("SALA_FOLLOW_PROBE_SECONDS") or 60)
        self.status_file = env["SALA_STATUS_FILE"]
        self.state: dict = {}

    def own_config(self) -> None:
        meta = os.path.join(self.checkout, ".git")
        if not os.path.isdir(meta):
            return
        for name in FOREIGN:
            remove(os.path.join(meta, name))
        config = os.path.join(meta, "config")
        if os.path.isdir(config):
            remove(config)
        write_new(config, CONFIG)

    def sweep(self) -> None:
        """Before git reads the checkout. Links go, so nothing is read or written through one. Every ref goes: none is
        asked what to take, and a symref would have a write land on another. A lock is what a killed git left, as only
        this run uses the checkout (it holds the updater's lock) and git starts nothing in the background. A HEAD that is
        no HEAD goes, for `git init` to make again."""
        meta = os.path.join(self.checkout, ".git")
        if os.path.islink(meta) or os.path.isfile(meta):
            os.remove(meta)
        for folder, folders, files in os.walk(meta):
            for name in folders + files:
                path = os.path.join(folder, name)
                if os.path.islink(path) or (name in files and name.endswith(".lock")):
                    os.remove(path)
        remove(os.path.join(meta, "refs"))
        remove(os.path.join(meta, "packed-refs"))
        head = os.path.join(meta, "HEAD")
        try:
            with open(head, "rb") as f:
                valid = re.fullmatch(rb"([0-9a-f]{40}|ref: refs/[!-~]+)\n?", f.read(300))
        except OSError:
            valid = None
        if not valid:
            remove(head)

    def recorded(self) -> str:
        try:
            with open(os.path.join(self.checkout, ".git", RECORD), "rb") as f:
                found = re.fullmatch(rb"([0-9a-f]{40})\n?", f.read(100))
        except OSError:
            return ""
        return found[1].decode() if found else ""

    def git(self, *args: str) -> tuple[int, str]:
        self.own_config()
        # no GIT_* variable and no user or system config, so no credential helper and no rewritten address; https or nothing.
        # A replace ref does not redraw main's history
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SSH_ASKPASS"}
        env |= {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
                "GIT_ALLOW_PROTOCOL": "https", "GIT_NO_REPLACE_OBJECTS": "1"}
        # the directory is named, so a broken one is an error and no repository around it is used instead
        where = [f"--git-dir={os.path.join(self.checkout, '.git')}", f"--work-tree={self.checkout}"]
        rc, out = run(["git", *where, "-c", "credential.helper=", *args], GIT_S, env)
        return rc, out.strip()

    def commit_of(self, name: str) -> str | None:
        rc, out = self.git("rev-parse", "-q", "--verify", name + "^{commit}")
        return out if rc == 0 else None

    def holds(self, later: str, earlier: str) -> bool:
        return self.git("merge-base", "--is-ancestor", earlier, later)[0] == 0

    def load(self) -> None:
        try:
            with open(self.status_file, encoding="utf-8") as f:
                state = json.load(f)
        except (OSError, ValueError):
            state = {}
        self.state = state if isinstance(state, dict) else {}
        failures, retry = self.state.get("failures"), self.state.get("retry")
        self.state.setdefault("commit", None)
        if not (isinstance(failures, dict) and all(type(failures.get(k)) is int for k in ("total", "in_a_row"))):
            self.state["failures"] = {"total": 0, "in_a_row": 0}
        if not (isinstance(retry, dict) and type(retry.get("tries")) is int):
            self.state["retry"] = None

    def failed_units(self) -> list[str]:
        rc, out = run(["systemctl", "list-units", "--state=failed", "--plain", "--no-legend", "--no-pager", "--full"], 30)
        return [line.split()[0] for line in out.splitlines() if line.split()] if rc == 0 else ["unknown"]

    def write(self, result: str) -> None:
        self.state.update(result=result, checked=int(time.time()), units_failed=self.failed_units())
        write_new(self.status_file, json.dumps(self.state))

    def finish(self, result: str, count: bool = True) -> int:
        failures = self.state["failures"]
        if result == "ok":
            failures["in_a_row"] = 0
        elif count:
            failures["total"] += 1
            failures["in_a_row"] += 1
        self.write(result)
        print(f"result: {result}, deployed: {self.state['commit']}")
        return 0 if result == "ok" else 1

    def answers(self) -> bool:
        url = self.probe_url
        c = UnixConnection(self.probe_socket, 5) if self.probe_socket else http.client.HTTPConnection(url.hostname, url.port, timeout=5)
        try:
            c.request("GET", url.path or "/", headers={"Host": url.netloc})
            return c.getresponse().status == 200
        except (OSError, http.client.HTTPException) as e:
            print(f"probe: {e}", file=sys.stderr)
            return False
        finally:
            c.close()

    def probe(self) -> bool:
        end = time.monotonic() + self.probe_seconds
        while True:
            if self.answers() and all(run(["systemctl", "is-active", "--quiet", u], 30)[0] == 0 for u in self.units):
                return True
            if time.monotonic() >= end:
                return False
            time.sleep(1)

    def apply(self, commit: str) -> str | None:
        """Put `commit` in service; None, or the step that failed."""
        self.state["dirty"] = True  # until this succeeds the files, the environment and the running app may not agree
        self.write("updating")
        if self.git("checkout", "--quiet", "--force", "--detach", commit)[0]:
            return "checkout-failed"
        web = os.path.join(self.checkout, "web")
        if run(["uv", "sync", "--quiet", "--frozen", "--no-build", "--no-install-project", "--no-dev", "--project", web], SYNC_S)[0]:
            return "sync-failed"
        if run(["systemctl", "--no-ask-password", "restart", *self.units], RESTART_S)[0]:
            return "restart-failed"
        if not self.probe():
            return "probe-failed"
        write_new(os.path.join(self.checkout, ".git", RECORD), commit + "\n")
        self.state.update(commit=commit, dirty=False)
        return None

    def update(self) -> int:
        os.makedirs(self.checkout, exist_ok=True)
        self.sweep()
        if self.git("init", "--quiet")[0]:  # every run: it makes again whatever of an empty repository is gone
            return self.finish("checkout-failed")
        head, record = self.commit_of("HEAD"), self.recorded()
        good = self.commit_of(record) if record else None
        self.state["commit"] = good
        if good and self.git("update-ref", HAVE, good)[0]:
            return self.finish("checkout-failed")
        # the ids come from the remote's own answer, and the fetch writes no ref: nothing kept here stands for them
        wanted = [f"refs/heads/{REF}", "refs/heads/main"]
        rc, out = self.git("ls-remote", self.url, *wanted)
        ids = {name: commit for commit, _, name in (line.partition("\t") for line in out.splitlines())}
        if rc:
            return self.finish("fetch-failed")
        if wanted[0] not in ids:
            return self.finish("ref-missing")
        if wanted[1] not in ids or self.git("fetch", "--quiet", "--no-tags", "--no-write-fetch-head", "--refmap=", self.url, *wanted)[0]:
            return self.finish("fetch-failed")
        target, main = self.commit_of(ids[wanted[0]]), self.commit_of(ids[wanted[1]])
        if not target or not main:
            return self.finish("fetch-failed")
        if not self.holds(main, target):
            return self.finish("ref-not-on-main")
        # what is checked out is what runs; `released` must contain it (the way back below is the only way down)
        if any(running and not self.holds(target, running) for running in (head, record)):
            return self.finish("ref-older")

        dirty = self.state.get("dirty", False)
        previous = good or head
        previous = None if previous == target else previous
        if target == good == head and not dirty:
            self.state["retry"] = None  # `released` moved off a commit that failed: it gets its tries again
            return self.finish("ok")
        retry = self.state.get("retry") or {}
        if retry.get("commit") == target and retry.get("tries", 0) >= TRIES:
            if dirty and previous and self.apply(previous):
                return self.finish("rollback-failed")
            return self.finish(retry.get("result", "probe-failed"), count=False)

        tries = retry.get("tries", 0) + 1 if retry.get("commit") == target else 1
        # written before the attempt, so a run that is killed counts too
        self.state["retry"] = {"commit": target, "tries": tries, "result": "probe-failed"}
        failed = self.apply(target)
        if failed is None:
            self.state["retry"] = None
            return self.finish("ok")
        self.state["retry"]["result"] = failed
        if previous and self.apply(previous):
            return self.finish("rollback-failed")
        return self.finish(failed)


def main() -> int:
    try:
        follow = Follow(dict(os.environ))
    except (KeyError, ValueError) as e:
        print(f"server follow: {e}", file=sys.stderr)
        return 2
    os.umask(0o022)
    os.makedirs(os.path.dirname(os.path.abspath(follow.status_file)), exist_ok=True)
    with open(follow.status_file + ".lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("server follow: another run holds the lock")
            return 0
        follow.load()
        return follow.update()


if __name__ == "__main__":
    sys.exit(main())
