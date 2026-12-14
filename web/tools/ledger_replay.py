"""Replay a day of the chat record against the request ledger and print where they disagree (manual; see sala_web/chatreplay.py).

    uv run --no-project python tools/ledger_replay.py [--state-dir DIR] [--day YYYY-MM-DD] [--zone Asia/Seoul] [--limit 40]
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sala_web.chatreplay import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
