#!/usr/bin/env python3
"""lib/owner.py: this machine's side of the owner record stackshot keeps (which machine may run each session; docs/stackshot-contracts.md, "The owner record").
Called by lib/common.sh (owner_py), which hands it SALA_OWNER_CLIENT (stackshot's client.py), SALA_OWNER_BOOT (this boot's id) and SALA_OWNER_CACHE.

  check <session>              may this machine start it?  (the one question of the start gate)
  free <session>               may this machine claim it?  (a spawn, before it registers anything; its dry run)
  claim <session>              record this machine as its owner; prints `made` when the name had no record before
  release <session>            take back a claim that was never moved or renamed (a spawn that made no session)
  rename-check <old> <new>     would a rename of the record go through?
  rename <old> <new>           move the record to the new name
  list                         every record, as the server answers now
  takeover <session> <why>     take the record of a session from a machine stackshot no longer hears from (a person's --take-over; stackshot judges the silence)
  taken                        the sessions another machine has taken over, one name a line, as the server answers now
  record <session>             this machine and the session's record, as the server answers now: `here=`, `machine=`, `epoch=`, `state=` (empty values when there is no record)
  set <session> <epoch> <machine> <owned|moving>   the move's write (lib/move.sh): only the owner, at the record's epoch
  unanswered <session>         may a person start it by hand? (`salamander owner start`, before it asks for the typed confirmation)

Exit 0 yes or done; 3 another machine owns it, or it is moving (the reason on stdout); 4 no record, or no answer; 2 misuse.

The answer a start is judged by is the server's. When it does not answer, `check` alone falls back on the last answer of this run of the machine: a crashed session restarts. A
kept answer carries a stamp (see `stamp`), and a machine that booted again, was suspended or saved and resumed, or came back from a copied or old disk starts nothing until the
server answers. Everything that writes a record, or decides whether one may be written, needs the server's answer now.

One exception, a person's: while the server does not answer, `check` passes for the session a running `salamander owner start` names, to that command's own children. It never
passes against a server that answers (any 4xx is an answer too; a 5xx, a timeout or no connection is none), or against a kept answer of any boot that says another machine owns the session."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time

CALL_TIMEOUT_S = 30
STAMP_SLACK_S = 10   # the hardware clock reads whole seconds and drifts a little from the kernel's
RTC = "/sys/class/rtc/rtc0/since_epoch"   # SALA_OWNER_RTC names another file (tests)
COMMAND = os.path.realpath(os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "bin", "salamander"))   # the SALA_BIN of this checkout, never the caller's


class No(Exception):
    def __init__(self, code: int, why: str):
        super().__init__(why)
        self.code = code


def client(*args: str) -> tuple[int, str, str]:
    path = os.environ.get("SALA_OWNER_CLIENT", "")
    if not path:
        return 1, "", "no stackshot client.py on this machine"
    env = {k: v for k, v in os.environ.items() if k != "STACKSHOT_CLIENT_PASS"}   # the machine's own token: the record names the machine, never a session's pass
    try:
        r = subprocess.run(["python3", path, *args], capture_output=True, text=True, timeout=CALL_TIMEOUT_S, env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, "", type(e).__name__
    return r.returncode, r.stdout, r.stderr


def answer(raw: str) -> dict | None:
    try:
        a = json.loads(raw)
        ok = isinstance(a["machine"], str) and a["machine"] and isinstance(a["owners"], dict) and all(isinstance(r, dict) for r in a["owners"].values())
    except (ValueError, TypeError, KeyError, AttributeError):
        return None
    return a if ok else None


def stamp() -> dict | None:
    """This run of the machine, None when it cannot be told. `boot` changes with a boot. `clock`, the hardware clock minus the kernel's running time, moves when the machine was stopped
    and resumed (a virtual machine's hardware clock follows its host; the kernel's time stands still meanwhile). `slept` grows over a suspend the kernel saw itself."""
    boot = os.environ.get("SALA_OWNER_BOOT", "")
    try:
        with open(os.environ.get("SALA_OWNER_RTC") or RTC, encoding="ascii") as f:
            rtc = int(f.read())
        up = time.clock_gettime(time.CLOCK_BOOTTIME)
        slept = up - time.clock_gettime(time.CLOCK_MONOTONIC)
    except (OSError, ValueError, AttributeError):
        return None
    return {"boot": boot, "clock": rtc - up, "slept": slept} if boot else None


def same_run(was: object) -> bool:
    now = stamp()
    try:
        return now is not None and was["boot"] == now["boot"] and all(abs(now[k] - was[k]) <= STAMP_SLACK_S for k in ("clock", "slept"))
    except (KeyError, TypeError):
        return False


def heard() -> tuple[dict | None, str]:
    """(the server's answer now, kept with this run's stamp, or None; the 4xx status client.py reports, "" when there is none)."""
    at = stamp()   # before the call: a machine stopped while it waits must not stamp the answer as of after
    rc, out, _ = client("get", "owners")
    a = answer(out) if rc == 0 else None
    refused = re.match(r"\[(4\d\d)\]", out) if rc != 0 else None
    cache = os.environ.get("SALA_OWNER_CACHE", "")
    if a and cache:
        tmp = f"{cache}.{os.getpid()}"
        try:
            os.makedirs(os.path.dirname(cache), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"stamp": at, "machine": a["machine"], "owners": a["owners"]}, f)
            os.replace(tmp, cache)
        except OSError:
            pass
    return a, refused[1] if refused else ""


def fetch() -> dict | None:
    return heard()[0]


def kept(this_run: bool) -> dict | None:
    """The last answer written down here: of this run of the machine, or of any."""
    try:
        with open(os.environ.get("SALA_OWNER_CACHE", ""), encoding="utf-8") as f:
            raw = f.read()
        same = same_run(json.loads(raw).get("stamp"))
    except (OSError, ValueError, AttributeError):
        return None
    return answer(raw) if same or not this_run else None


def now() -> dict:
    a = fetch()
    if a is None:
        raise No(4, "owner record: stackshot did not answer, so nothing is changed")
    return a


def stands(name: str, rec: dict) -> str:
    moving = ", moving" if rec.get("state") == "moving" else ""
    return f"'{name}' is owned by {rec.get('machine')}{moving}"


def mine(a: dict, rec: dict) -> bool:
    return rec.get("machine") == a["machine"] and rec.get("state") == "owned"


def elsewhere(name: str) -> str:
    """What the last answer kept here, of any boot, says when it gives the session to another machine or has it moving; "" otherwise."""
    a = kept(this_run=False)
    rec = a["owners"].get(name) if a else None
    return stands(name, rec) if rec is not None and not mine(a, rec) else ""


def by_hand(name: str) -> bool:
    """A person's start: an ancestor of this call is bash running COMMAND with exactly `owner start <name>` (lib/owner.sh), which starts anything only after a person at a
    terminal typed the confirmation. A command line that only ends in those words (`bash -c '…' salamander owner start <name>`) is not it. Nothing is written down, so a
    watch run, a retry worker or a pane's shell, none of them its child, gets nothing from it. This stops accidents: the same user can imitate the process."""
    pid = os.getppid()
    while pid > 1:
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                argv = f.read().split(b"\0")[:-1]
            with open(f"/proc/{pid}/stat", "rb") as f:
                parent = int(f.read().rsplit(b")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            return False
        if len(argv) == 5 and argv[2:] == [b"owner", b"start", name.encode()] and runs_command(pid, os.fsdecode(argv[1])):
            return True
        pid = parent
    return False


def runs_command(pid: int, script: str) -> bool:
    """Is this process bash, and its script COMMAND?"""
    try:
        exe, cwd = os.readlink(f"/proc/{pid}/exe"), os.readlink(f"/proc/{pid}/cwd")
    except OSError:
        return False
    return os.path.basename(exe) == "bash" and os.path.realpath(os.path.join(cwd, script)) == COMMAND


def check(name: str) -> None:
    live, refused = heard()
    silent = live is None and not refused
    if silent and by_hand(name):
        other = elsewhere(name)
        if other:
            raise No(3, f"owner record: {other}")
        return
    a = live or kept(this_run=True)
    hint = f" (a person at a terminal: salamander owner start {name})" if silent else ""
    if a is None:
        raise No(4, f"owner record: stackshot did not answer, and this machine has no answer from this boot that still holds (none since it was last booted or resumed){hint}")
    rec = a["owners"].get(name)
    if rec is None:
        raise No(4, f"owner record: '{name}' has no owner record (salamander owner claim {name}){hint}")
    if not mine(a, rec):
        raise No(3, f"owner record: {stands(name, rec)}")


def unanswered(name: str) -> None:
    live, refused = heard()
    if refused:
        raise No(3, f"owner record: the owner read came back [{refused}], and any 4xx counts as an answer; a start by hand is only for no answer or a 5xx")
    if live is not None:
        rec = live["owners"].get(name)
        said = stands(name, rec) if rec else f"'{name}' has no owner record"
        raise No(3, f"owner record: stackshot answers ({said}); a start by hand is only for when it does not answer")
    other = elsewhere(name)
    if other:
        raise No(3, f"owner record: the last answer kept on this machine says {other}")
    a = kept(this_run=False)
    rec = a["owners"].get(name) if a else None
    print(f"the last answer kept here: {stands(name, rec)} (this machine)" if rec else "no answer kept here names it")


def free(name: str) -> None:
    a = now()
    rec = a["owners"].get(name)
    if rec is not None and not mine(a, rec):
        raise No(3, f"owner record: {stands(name, rec)}")


def write(*args: str) -> None:
    rc, _, err = client("post", "owner", *args)
    if rc != 0:
        said = err.strip().splitlines()[-1] if err.strip() else f"client exit {rc}"
        raise No(3 if rc == 3 else 4, f"owner record: {said}")


def claim(name: str) -> None:
    had = name in now()["owners"]
    write("claim", name)
    fetch()
    if not had:
        print("made")


def release(name: str) -> None:
    a = now()
    rec = a["owners"].get(name)
    if rec is None:
        return
    if not mine(a, rec):
        raise No(3, f"owner record: {stands(name, rec)}")
    write("release", name, str(rec.get("epoch")))
    fetch()


def renamable(old: str, new: str) -> dict | None:
    """The record a rename would move, None when there is none to move; raises when the rename may not happen."""
    a = now()
    rec, taken = a["owners"].get(old), a["owners"].get(new)
    if rec is None:
        if taken is not None and not mine(a, taken):
            raise No(3, f"owner record: {stands(new, taken)}")
        return None
    if not mine(a, rec):
        raise No(3, f"owner record: {stands(old, rec)}")
    if taken is not None:
        raise No(3, f"owner record: {stands(new, taken)} already, so '{old}' cannot take that name")
    return rec


def rename(old: str, new: str) -> None:
    rec = renamable(old, new)
    if rec is not None:
        write("rename", old, str(rec.get("epoch")), new)
        fetch()


def takeover(name: str, why: str) -> None:
    a = now()
    rec = a["owners"].get(name)
    if rec is None:
        raise No(4, f"owner record: '{name}' has no owner record (salamander owner claim {name})")
    if not mine(a, rec):
        write("takeover", name, str(rec.get("epoch")), why)
        fetch()


def taken() -> None:
    a = now()
    for _, rec in sorted(a["owners"].items()):
        for lost in rec.get("lost") or []:      # kept by the server until the record is this machine's again
            name = lost.get("name")      # the name this machine knows it by; it may have been renamed since
            if lost.get("machine") == a["machine"] and name and (a["owners"].get(name) or {}).get("machine") != a["machine"]:
                print(name)


def listing() -> None:
    a = now()
    print(f"this machine: {a['machine']}")
    for name in sorted(a["owners"]):
        rec = a["owners"][name]
        print(f"{name}\t{rec.get('machine')}\t{rec.get('state')}\tepoch {rec.get('epoch')}")


def record(name: str) -> None:
    a = now()
    rec = a["owners"].get(name) or {}
    print(f"here={a['machine']}")
    for key in ("machine", "epoch", "state"):
        print(f"{key}={rec.get(key, '')}")


def put(name: str, epoch: str, machine: str, state: str) -> None:
    write("set", name, epoch, machine, state)
    fetch()


VERBS = {"record": (record, 1), "set": (put, 4), "check": (check, 1), "free": (free, 1), "claim": (claim, 1), "release": (release, 1), "rename-check": (renamable, 2), "rename": (rename, 2), "list": (listing, 0),
         "unanswered": (unanswered, 1), "takeover": (takeover, 2), "taken": (taken, 0)}


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in VERBS or len(argv) - 1 != VERBS[argv[0]][1]:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        VERBS[argv[0]][0](*argv[1:])
    except No as e:
        print(e)
        return e.code
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
