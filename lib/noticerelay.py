#!/usr/bin/env python3
"""lib/noticerelay.py: send a new `sala notice` on to the sessions of the VMs
that run their own sala (standard library only; lib/notice.sh calls it after `add`, for a listed sender).

  noticerelay.py ID UNTIL_TEXT

$SALA_NOTICE_VMS names the VMs, space separated, each `[board:]machine`: the machine's fleet name, and the board whose server it reports to (left out: this machine's own
board). A VM's notices are its own sala's, so the line goes the way any message to another machine goes: stackshot's client sends it to the server, and the VM's puller,
which already asks the server for what waits, hands it to the session. Nothing is logged in to, opened or stored on a VM for it.

For each VM the live sessions come from that board's `get state-files`; one that ended or sleeps is left out (a waiting line would wake a sleeper). Each gets one
`message --fyi`, once: nothing is retried, and `sala notice drop` does not take a sent message back.
Exit 0 every VM was read and every session sent to · 3 something was not sent (one line each on stderr) · 2 misuse.
"""
import json
import os
import re
import subprocess
import sys

STATE = os.environ.get("SALA_STATE_DIR") or os.path.expanduser("~/.local/state/salamander")
SENDER = "sala-notice"
CALL_TIMEOUT_S = 30
NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*")   # the VM reports its session names: one that is an option or a page key is never sent to


def stored(nid):
    """-> (sender, text) of notice `nid` as notices.tsv holds it, or None."""
    with open(os.path.join(STATE, "notices.tsv"), encoding="utf-8") as fh:
        for line in fh:
            f = line.rstrip("\n").split("\t", 4)
            if len(f) == 5 and f[0] == nid:
                return f[2], f[4]
    return None


def client(path, *args):
    """-> (exit code, stdout, the last line it said)."""
    # The machine's own token, as lib/owner.py uses it: a pane's own pass reaches its one board only.
    env = {k: v for k, v in os.environ.items() if k != "STACKSHOT_CLIENT_PASS"}
    try:
        r = subprocess.run(["python3", path, *args], capture_output=True, text=True, timeout=CALL_TIMEOUT_S, env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, "", type(e).__name__
    said = (r.stderr.strip() or r.stdout.strip()).splitlines()
    return r.returncode, r.stdout, said[-1][:200] if said else "exit %d" % r.returncode


def live_names(fleet, machine):
    """-> the names of the live sessions on `machine`, or None when the board lists no such machine."""
    found = None
    for card in fleet.values():
        if (card.get("machine") or {}).get("fleet") != machine:
            continue
        found = found or set()
        for row in (card.get("sessions") or {}).values():
            if not row.get("gone") and not row.get("sleeping") and NAME.fullmatch(str(row.get("name") or "")):
                found.add(row["name"])
    return None if found is None else sorted(found)


def relay(path, vms, line):
    """Send `line` to every live session of every VM -> (sent, failed): lists of printable strings."""
    sent, failed, fleets = [], [], {}
    for entry in vms:
        board, _, machine = entry.rpartition(":")
        flag = ["--board", board] if board else []
        if board not in fleets:
            rc, out, said = client(path, "get", "state-files", *flag)
            try:
                fleets[board] = (dict(json.loads(out)["fleet"]), "") if rc == 0 else (None, said)
            except (ValueError, KeyError, TypeError):
                fleets[board] = (None, "the answer does not read")
        fleet, why = fleets[board]
        if fleet is None:
            failed.append("%s: its sessions could not be read (%s)" % (entry, why))
            continue
        names = live_names(fleet, machine)
        if names is None:
            failed.append("%s: the board lists no machine of that name" % entry)
            continue
        if not names:
            sent.append("%s: no live session" % entry)
        for name in names:
            rc, _, said = client(path, "message", name, line, "--sender", SENDER, "--fyi", *flag)
            (sent if rc == 0 else failed).append("%s: %s" % (entry, name) if rc == 0 else "%s: %s (%s)" % (entry, name, said))
    return sent, failed


def main(argv):
    if len(argv) != 2:
        return 2
    vms = os.environ.get("SALA_NOTICE_VMS", "").split()
    if not vms:
        return 0
    nid, until = argv
    path = os.environ.get("SALA_NOTICE_CLIENT", "")
    row = stored(nid)
    if not path or row is None:
        sent, failed = [], ["%s: %s" % (" ".join(vms), "no stackshot client.py on this machine" if not path else "the notice is no longer stored")]
    else:
        sent, failed = relay(path, vms, "[sala notice %s from %s, until %s] %s" % (nid, row[0], until, row[1]))
    for s in sent:
        print("  VM %s" % s)
    for f in failed:
        print("✗ VM %s: NOT sent" % f, file=sys.stderr)
    return 3 if failed else 0


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
