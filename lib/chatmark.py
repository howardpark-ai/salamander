"""`sala chat mark-test`: mark stored chat lines as a test's (web/src/sala_web/chatstore.py, LINES A TEST SENT). Prints ids and counts only, never a line's text.

Exit 0 done, 1 nothing written (no such line, or the store failed), 2 a call that is wrong. Run as `python3 -I -S lib/chatmark.py`."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="sala chat mark-test", description="Mark chat lines a test sent: kept, but not shown, counted or waited on.")
    p.add_argument("--session", required=True)
    p.add_argument("--find", metavar="START", help="mark nothing: list the unmarked lines that begin with START, and the replies of their turns")
    p.add_argument("ids", nargs="*", metavar="ID")
    a = p.parse_args(argv)
    if bool(a.ids) == bool(a.find):
        p.error("give line ids, or --find START")
    state = os.environ.get("SALA_STATE_DIR") or ""
    if not state:
        print("sala chat mark-test: SALA_STATE_DIR is not set", file=sys.stderr)
        return 1
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web" / "src"))
    from sala_web import chatstore as CS, tz
    try:
        if a.find:
            for kind, rid in CS.find_test(Path(state), a.session, a.find):
                print(kind, rid)
            return 0
        try:
            zone = tz.zone()
        except Exception:      # noqa: BLE001 - as the hooks: no zone is the process's own
            zone = None
        new, had = CS.mark_test(Path(state), a.session, a.ids, zone)
    except ValueError as e:      # names the ids and the session, never a line
        print(f"sala chat mark-test: {e}", file=sys.stderr)
        return 1
    except Exception as e:      # noqa: BLE001 - the text of an error may quote a line
        print(f"sala chat mark-test: failed: {type(e).__name__}", file=sys.stderr)
        return 1
    print("".join(f"{i}\n" for i in new) + f"marked {len(new)}, already marked {had}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
