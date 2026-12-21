"""`sala chat settle <record id> <message id>`: close one open promise record by naming the chat message that answered it (web/src/sala_web/promises.py `settle`).
For an answer that carried no `kept` mark. Refused (exit 1) when the record is not open or the message is not an answer in the chat record; exit 2: a wrong call."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: sala chat settle <record id> <message id>", file=sys.stderr)
        return 2
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "src"))
    from sala_web import promises
    state = os.environ.get("SALA_STATE_DIR") or ""
    if not state:
        print("sala chat settle: SALA_STATE_DIR is not set", file=sys.stderr)
        return 2
    why = promises.settle(Path(state), argv[0], argv[1], int(time.time() * 1000))
    if why:
        print(f"sala chat settle: refused: {why}", file=sys.stderr)
        return 1
    print(f"closed {argv[0]} by {argv[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
