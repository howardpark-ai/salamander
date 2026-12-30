"""Whether the owner is in the chat now: a send that would wait on its "answer ready" row shows at once then
(chatstore.write_send asks).

Two signals, both needed. He did something in the last ACTIVE_S: a message of his in the store, or a tap on a ready row
(chatsuperseded.py). And the chat is on a screen: the open stream of a visible page whose open session is the chat
session touches the file STAMP in sala's state folder (routes_stream.py); a hidden page holds no stream
(static/live.js), so the stamp is older than ON_SCREEN_S soon after. A signal that is absent or cannot be read counts
as not there: the send waits.

Each time the question is asked, one line of ids and flags goes to the file LOG there (never the message's words). The
sender is `sala chat send`, a process of its own with no log handler, so the line is written here. Standard library
only."""

from __future__ import annotations

import os
import time
from pathlib import Path

from . import chatsuperseded as SUP

ACTIVE_S = 300.0        # how long after a message or a tap of his he counts as active
ON_SCREEN_S = 25.0      # an open stream touches the stamp every 10 s (routes_stream.PRESENCE_S)
STAMP = "chat-on-screen"      # its mtime
LOG = "chat-active.log"
LOG_MAX = 128 * 1024    # past this the file is moved to LOG + ".1"


def mark_on_screen(state_dir) -> None:
    """The chat is on a screen now."""
    try:
        (Path(state_dir) / STAMP).touch(mode=0o600)
    except OSError:
        pass        # the send then waits


def look(state_dir, typed_ms: int, now_ms: int) -> dict[str, bool]:
    """{"msg", "tap", "screen"} at `now_ms`, `typed_ms` being when his newest message was stored (0 for none)."""
    since = now_ms / 1000 - ACTIVE_S
    try:
        screen = time.time() - (Path(state_dir) / STAMP).stat().st_mtime <= ON_SCREEN_S
    except OSError:
        screen = False
    return {"msg": typed_ms / 1000 >= since, "tap": SUP.last_tap(state_dir) >= since, "screen": screen}


def shows(seen: dict[str, bool]) -> bool:
    return seen["screen"] and (seen["msg"] or seen["tap"])


def note(state_dir, rid: str, seen: dict[str, bool]) -> None:
    """Logs the decision on the send `rid`."""
    f = Path(state_dir) / LOG
    flags = " ".join(f"{k}={int(v)}" for k, v in {"shown": shows(seen), **seen}.items())
    try:
        if f.exists() and f.stat().st_size > LOG_MAX:
            os.replace(f, f.with_name(LOG + ".1"))
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_CLOEXEC, 0o600)
        try:
            os.write(fd, f"{int(time.time())}\t{rid}\t{flags}\n".encode())
        finally:
            os.close(fd)
    except OSError:
        pass        # a decision that cannot be logged still stands
