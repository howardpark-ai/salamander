#!/usr/bin/env python3
"""A fake stackshot client.py for tests/owner.sh: the two calls lib/owner.py makes, `get owners` and `post owner claim|rename`, with the real ones' exit codes
(0 done, 3 the server refused, 1 no answer). Records live in $FAKE_OWNER_DIR/owners.json; this machine is `box-one`. A file $FAKE_OWNER_DIR/down stands for a server
that does not answer. Every call is one line of $FAKE_OWNER_DIR/calls. No network."""
import json
import os
import sys

ME = "box-one"
DIR = os.environ["FAKE_OWNER_DIR"]
STORE = os.path.join(DIR, "owners.json")


def main(argv):
    with open(os.path.join(DIR, "calls"), "a") as f:
        f.write(" ".join(argv) + "\n")
    if os.path.exists(os.path.join(DIR, "down")):
        print("stackshot: server not reached", file=sys.stderr)
        return 1
    try:
        with open(STORE) as f:
            owners = json.load(f)
    except FileNotFoundError:
        owners = {}
    if argv == ["get", "owners"]:
        print(json.dumps({"machine": ME, "owners": owners}))
        return 0
    op, rest = argv[2], argv[3:]
    name = rest[0]
    rec = owners.get(name)
    if op == "claim":
        if rec and (rec["machine"] != ME or rec["state"] != "owned"):
            print(f"stackshot: owner record not written [409] '{name}' is owned by {rec['machine']}", file=sys.stderr)
            return 3
        owners.setdefault(name, {"machine": ME, "epoch": 1, "state": "owned"})
    elif op == "rename":
        epoch, new = int(rest[1]), rest[2]
        if not rec or rec["machine"] != ME or rec["epoch"] != epoch or new in owners:
            print(f"stackshot: owner record not written [409] '{name}' cannot be renamed", file=sys.stderr)
            return 3
        owners[new] = {**owners.pop(name), "epoch": epoch + 1}
    else:
        return 2
    with open(STORE, "w") as f:
        json.dump(owners, f)
    print(json.dumps({"ok": True}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
