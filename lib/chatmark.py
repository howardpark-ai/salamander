"""`sala chat mark-test` and `unmark-test` (`--unmark`): mark stored chat lines as a test's, or take the mark off (web/src/sala_web/chatstore.py, LINES A TEST SENT). Prints ids and counts only, never a line's text.

Exit 0 done, 1 nothing written (no such line, or the store failed), 2 a call that is wrong. Run as `python3 -I -S lib/chatmark.py`."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent


def caller(state: str) -> str:
    """Who is calling, for the mark's line: the registry name of the calling conversation, else its id, else the shell's
    user id. A record, not a check: nothing is refused for it."""
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID") or ""
    if not sid:
        return f"shell uid {os.getuid()}"
    try:
        sys.path.insert(0, str(HERE))
        import chatstore as hook      # lib/chatstore.py: the hooks' identity check
        reg = os.environ.get("SALA_REG_DIR") or ""
        row = hook.registered(state, reg, sid) if reg else None
    except Exception:      # noqa: BLE001 - who called is never a reason to fail the mark
        row = None
    return row["name"] if row else f"conversation {sid}"


def main(argv: list[str]) -> int:
    off = argv[:1] == ["--unmark"]
    verb = "unmark-test" if off else "mark-test"
    p = argparse.ArgumentParser(prog=f"sala chat {verb}", description="Take the test mark off chat lines: shown, counted and waited on again." if off
                                else "Mark chat lines a test sent: kept, but not shown, counted or waited on.")
    p.add_argument("--session", required=True)
    if not off:
        p.add_argument("--find", metavar="START", help="mark nothing: list the unmarked lines that begin with START, and the replies of their turns")
    p.add_argument("ids", nargs="+" if off else "*", metavar="ID")
    a = p.parse_args(argv[1:] if off else argv)
    find = None if off else a.find
    if not off and bool(a.ids) == bool(find):
        p.error("give line ids, or --find START")
    state = os.environ.get("SALA_STATE_DIR") or ""
    if not state:
        print(f"sala chat {verb}: SALA_STATE_DIR is not set", file=sys.stderr)
        return 1
    sys.path.insert(0, str(HERE.parent / "web" / "src"))
    from sala_web import chatstore as CS, tz
    try:
        if find:
            for kind, rid in CS.find_test(Path(state), a.session, find):
                print(kind, rid)
            return 0
        try:
            zone = tz.zone()
        except Exception:      # noqa: BLE001 - as the hooks: no zone is the process's own
            zone = None
        if off:
            new, had, again = CS.unmark_test(Path(state), a.session, a.ids, zone, caller(state))
            out = [*new, *(f"promise open again: {i}" for i in again), f"unmarked {len(new)}, not marked {had}"]
        else:
            new, had = CS.mark_test(Path(state), a.session, a.ids, zone, caller(state))
            out = [*new, f"marked {len(new)}, already marked {had}"]
    except ValueError as e:      # names the ids and the session, never a line
        print(f"sala chat {verb}: {e}", file=sys.stderr)
        return 1
    except Exception as e:      # noqa: BLE001 - the text of an error may quote a line
        print(f"sala chat {verb}: failed: {type(e).__name__}", file=sys.stderr)
        return 1
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
