#!/usr/bin/env python3
"""A fake stackshot client.py for tests/owner.sh, tests/owner-start.sh and tests/move.sh: the calls lib/owner.py makes, `get owners` and `post owner claim|release|rename|set`, with the real ones' exit codes
(0 done, 3 the server refused, 1 no answer). `post project-agent` (the spawn gate's registration) is always refused. Records live in $FAKE_OWNER_DIR/owners.json; this machine is $FAKE_OWNER_ME (`box-one` when unset). A file $FAKE_OWNER_DIR/down stands for a server
that does not answer, $FAKE_OWNER_DIR/deny for one that refuses this machine's token, $FAKE_OWNER_DIR/status for one that answers with the HTTP status written in it, $FAKE_OWNER_DIR/norelease for one that has no release; $FAKE_OWNER_DIR/late loses the answer of the next `set` to another machine and applies it later; $FAKE_OWNER_DIR/late.restore (JSON [name, epoch, machine]) is a commit that lands just before this machine's next `set … owned` of the name. Every call is one line of $FAKE_OWNER_DIR/calls. No network."""
import json
import os
import sys

ME = os.environ.get("FAKE_OWNER_ME", "box-one")
DIR = os.environ["FAKE_OWNER_DIR"]
STORE = os.path.join(DIR, "owners.json")


def late(owners):
    """A write whose caller gave up (`late` present) lands after the second read that follows it, if the record still has the epoch it named."""
    path = os.path.join(DIR, "late.call")
    if not os.path.exists(path):
        return
    with open(path) as f:
        call = json.load(f)
    call["reads"] += 1
    if call["reads"] < 2:
        with open(path, "w") as f:
            json.dump(call, f)
        return
    os.remove(path)
    name, epoch, to, state = call["args"]
    rec = owners.get(name)
    if rec and rec["epoch"] == int(epoch):
        owners[name] = {"machine": to, "epoch": int(epoch) + 1, "state": state}
        with open(STORE, "w") as f:
            json.dump(owners, f)


def main(argv):
    with open(os.path.join(DIR, "calls"), "a") as f:
        f.write(" ".join(argv) + "\n")
    if os.path.exists(os.path.join(DIR, "down")):
        print("[0] server not reached")
        return 1
    if os.path.exists(os.path.join(DIR, "deny")):
        print("[401] unknown token")
        return 1
    if os.path.exists(os.path.join(DIR, "status")):
        with open(os.path.join(DIR, "status")) as f:
            print(f"[{f.read().strip()}] an error")
        return 1
    try:
        with open(STORE) as f:
            owners = json.load(f)
    except FileNotFoundError:
        owners = {}
    if argv == ["get", "owners"]:
        print(json.dumps({"machine": ME, "owners": owners}))
        late(owners)
        return 0
    if argv[:2] == ["post", "project-agent"]:
        print("stackshot: not listed [403] refused by the test", file=sys.stderr)
        return 3
    if argv[:2] != ["post", "owner"]:
        return 2
    op, rest = argv[2], argv[3:]
    name = rest[0]
    if os.path.exists(os.path.join(DIR, "late")) and op == "set" and rest[2] != ME:
        os.remove(os.path.join(DIR, "late"))
        with open(os.path.join(DIR, "late.call"), "w") as f:
            json.dump({"args": rest, "reads": 0}, f)
        print("[0] server not reached")
        return 1
    path = os.path.join(DIR, "late.restore")
    if os.path.exists(path) and op == "set" and rest[2:] == [ME, "owned"]:
        with open(path) as f:
            late_name, epoch, to = json.load(f)
        os.remove(path)
        if owners.get(late_name, {}).get("epoch") == epoch:
            owners[late_name] = {"machine": to, "epoch": epoch + 1, "state": "owned"}
            with open(STORE, "w") as f:
                json.dump(owners, f)
    rec = owners.get(name)
    if op == "takeover":   # $FAKE_OWNER_DIR/silent-<machine> stands for a machine stackshot no longer hears from
        if rec and rec["machine"] == ME and rec["state"] == "owned":
            return 0
        if len(rest) != 3 or not rest[2].strip():
            print("stackshot: owner record not written [400] reason = why the session is taken over", file=sys.stderr)
            return 3
        if not rec or rec["epoch"] != int(rest[1]) or not os.path.exists(os.path.join(DIR, "silent-" + rec["machine"])):
            print("stackshot: owner record not written [409] its machine has not been silent", file=sys.stderr)
            return 3
        lost = [e for e in rec.get("lost", []) if e["machine"] not in (ME, rec["machine"])] + [{"machine": rec["machine"], "name": name}]
        owners[name] = {"machine": ME, "epoch": rec["epoch"] + 1, "state": "owned", "by": "takeover", "from": rec["machine"], "lost": lost}
        with open(STORE, "w") as f:
            json.dump(owners, f)
        return 0
    if op == "claim":
        if rec and (rec["machine"] != ME or rec["state"] != "owned"):
            print(f"stackshot: owner record not written [409] '{name}' is owned by {rec['machine']}", file=sys.stderr)
            return 3
        owners.setdefault(name, {"machine": ME, "epoch": 1, "state": "owned"})
    elif op == "release":
        if os.path.exists(os.path.join(DIR, "norelease")) or not rec or rec["machine"] != ME or rec["epoch"] != int(rest[1]) or rec["epoch"] != 1:
            print(f"stackshot: owner record not written [409] '{name}' cannot be released", file=sys.stderr)
            return 3
        del owners[name]
    elif op == "rename":
        epoch, new = int(rest[1]), rest[2]
        if not rec or rec["machine"] != ME or rec["epoch"] != epoch or new in owners:
            print(f"stackshot: owner record not written [409] '{name}' cannot be renamed", file=sys.stderr)
            return 3
        owners[new] = {**owners.pop(name), "epoch": epoch + 1}
    elif op == "set":
        epoch, to, state = int(rest[1]), rest[2], rest[3]
        if not rec or rec["machine"] != ME or rec["epoch"] != epoch or state not in ("owned", "moving"):
            print(f"stackshot: owner record not written [409] '{name}' cannot be set", file=sys.stderr)
            return 3
        marks = {} if to == rec.get("from") else {k: rec[k] for k in ("by", "from") if k in rec}
        if lost := [e for e in rec.get("lost", []) if e["machine"] != to]:
            marks["lost"] = lost
        owners[name] = {**marks, "machine": to, "epoch": epoch + 1, "state": state}
    else:
        return 2
    with open(STORE, "w") as f:
        json.dump(owners, f)
    print(json.dumps({"ok": True}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
