"""Whether a turn is in progress: the one answer behind the web app's wheel, busy dot and "working" words.

The CLI's registry row says "busy" while a turn runs, and also while only background work (subagents, workflows, teammates) runs after
the turn has ended and the pane waits at its prompt (CLI 2.1.332). The end of a turn is a line of the chat store: the Stop hook writes a
`turn_end` line into the session's file (chatstore.write_turn_end) for every Stop. A "busy" row whose newest turn mark is that line
reads "idle" in the web app: sessions.read_live_sessions asks shown_status for every row, so every page and route agree. Only the web
app reads this; sala's own busy checks (recycle, sleep, retire, the typing guards), where background work counts, do not.

The newest line that speaks of the turn decides (chatstore.turn_mark): a turn_end line means the turn is over; a line that reached the
session after it (a typed or web message, a task notification, another session's message) means a turn runs. The session's own
replies and the control lines say nothing. Background work alone never writes either, so it reads idle only after the turn_end line.

Unsure stays as the registry says: no store file, no mark found within chatstore.MARK_SCAN of the file's end, a session the hook could
not name. One more case: a row that turned "busy" after the turn ended, less than GRACE_MS ago, is believed, because the new turn's
first line may not be written yet. A row that was busy all along (background work) gives no such sign, and its next turn shows with its
first line.

Cost: only a "busy" row is looked at. A file whose size and time are unchanged costs one stat; a file that grew is read from its end
back to the newest mark.
"""

from __future__ import annotations

import time
from pathlib import Path

from . import chatstore as CS

GRACE_MS = 30_000
CACHE_MAX = 500

_cache: dict[str, tuple[tuple[int, int, int], int | None]] = {}   # path -> ((inode, size, mtime_ns), when the turn ended, or None)


def ended_at(path: Path) -> int | None:
    """When the store file's last turn ended, in epoch ms; None while one runs, and when the file does not say."""
    try:
        st = path.stat()
    except OSError:
        return None
    stamp = (st.st_ino, st.st_size, st.st_mtime_ns)
    hit = _cache.get(str(path))
    if hit is not None and hit[0] == stamp:
        return hit[1]
    mark = CS.turn_mark(path)
    answer = mark[1] if mark is not None and mark[0] == "end" else None
    if len(_cache) >= CACHE_MAX:
        _cache.clear()
    _cache[str(path)] = (stamp, answer)
    return answer


def shown_status(state_dir: Path, name: str, status: str, since: object) -> str:
    """The status the web app shows for a registry row: `status` as it is, except that a "busy" row whose turn is over reads "idle".
    `name`: the session's name, which names its store file under `state_dir` (sala's state dir). `since`: the row's statusUpdatedAt
    (epoch ms), when it last changed."""
    if status != "busy":
        return status
    try:
        path = CS.live_path(state_dir, name)
    except ValueError:
        return status
    over = ended_at(path)
    if over is None:
        return status
    if isinstance(since, int) and since > over and time.time() * 1000 - since < GRACE_MS:
        return status
    return "idle"
