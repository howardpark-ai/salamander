"""The chat session's unread replies: only the replies its owner would see (the sidebar's orange count and the read marker of that one session).

The chat session (SALA_CHAT_SESSION) shows the replies of the turns its owner started, and of the timed turns (chatturns.py is the rule, chatkeep.Keeper draws the
thread from it). The count follows the same rule, because a number the page cannot explain is worse than none. A reply counts
when it is a reply (chatturns.reply_of: the closing text of a turn, not narration before a tool call, not a line still being written while the session works)
and the chat view shows it:

  - a reply in a turn the owner started (or spoke into),
  - a reply in a turn something else started (another session, the board, sala, a background task, a hook) whose first message carries the scheduled-turn mark
    (`[scheduled-turn]` at the start of its text, chatturns.is_scheduled), and
  - a reply that opens with the owner's mark (and says more than the mark) in any other such turn.
  - with SALA_WEB_CHAT_CAUSAL=on, a reply that digests an open strip row's notice and that the thread draws (chatcausal.py; the `draw` argument, empty otherwise).

No other reply of a turn the owner did not start counts, and none moves the read marker.

There is no second copy of "who started a turn": the lines are fed to chatkeep.Keeper, the state machine the chat view runs, and a reply counts when the
Keeper draws it as a message. The owner's name is the one the view uses (config.owner_name).

The scan keeps unread.py's bounds. It reads the transcript's tail (a 256 KB window, widened 4x at a time up to 16 MB) and stops at COUNT_MAX. The Keeper
needs a start with no turn open, as the chat view does (chatkeep._sync: just after a closing reply): here the first closing reply inside the window is
the start, and the read widens only when that reply is itself newer than the marker (so the turn it closes cannot be classified), which is the same
condition that widens the plain scan. At the cap, or at the file's start, the Keeper starts at the first line it holds (a line that belongs to no turn
counts, as the chat view shows it), so a reader that far behind sees at most the plain count, never less than the view shows.

Cost bound. The read marker is the latest reply the owner would see, so it can lag far behind the file's tail (hidden turns pile up after it), and the scan
then widens on every poll while the file keeps changing. A scan that went beyond the first window is therefore kept for CHAT_TTL (15 s) by the chat
session's transcript.ReplyCache (unread.py) even when the file changed: the sidebar count may be at most 15 s stale for such a reader, and a poll storm
rescans at most once per 15 s. A scan inside the first window is exact on every call, and a reader who is current costs one window. The cache key
holds the owner name, so a changed SALA_OWNER_NAME changes the answer without a file change.
"""

from __future__ import annotations

from pathlib import Path

from . import chatkeep as CK
from . import chatturns as CT
from . import transcript as TR

CHAT_TTL = 15.0   # seconds a widened scan's answer is kept (see above)


def _feed(lines: list[dict], owner: str, strict: bool, draw: frozenset = frozenset()) -> list[dict]:
    """The replies (chatturns.reply_of's {"text", "ts", "uuid"}) of `lines`, in file order, that the chat view draws for `owner`."""
    kp = CK.Keeper("", owner, False, draw)
    out: list[dict] = []
    for d in lines:
        shown = kp.feed(d, strict)
        if d.get("type") != "assistant" or not any(m.get("role") == "assistant" for m in shown):
            continue
        r = CT.reply_of(d, strict)
        if r is not None and r["ts"] is not None:
            out.append(r)
    return out


def visible_replies(path: Path, owner: str, strict: bool = False, since_ms: int | None = None, limit: int = TR.REPLY_COUNT_MAX,
                    first: int = TR.REPLY_TAIL, cap: int = TR.REPLY_TAIL_MAX, stats: dict | None = None, draw: frozenset = frozenset()) -> list[dict]:
    """The replies the owner would see at the end of the transcript, oldest first, as far back as the scan has to look. With `since_ms` it looks back until
    it has read a closing reply that is not newer (or holds `limit` newer ones); without, until it has found one reply the owner would see.
    `stats["widened"]` is set to whether the scan went beyond the first window."""
    try:
        size = path.stat().st_size
    except OSError:
        return []
    window = first
    while True:
        lines = CT._read_window(path, size, window)
        end = window >= size or window >= cap          # the file's start is in, or the scan may not look further back
        anchor = None
        if not end:
            for i, d in enumerate(lines):
                r = CT.reply_of(d, True)
                if r is not None and r["ts"] is not None:
                    anchor = (i, r["ts"])
                    break
        out = _feed(lines if anchor is None else lines[anchor[0] + 1:], owner, strict, draw)
        if since_ms is not None:
            newer = sum(1 for r in out if r["ts"] > since_ms)
            done = newer >= limit or (anchor is not None and anchor[1] <= since_ms)
        else:
            done = bool(out)
        if end or done:
            if stats is not None:
                stats["widened"] = window > first
            return out
        window = min(window * 4, cap)


def count_since(path: Path, owner: str, since_ms: int, strict: bool = False, limit: int = TR.REPLY_COUNT_MAX,
                first: int = TR.REPLY_TAIL, cap: int = TR.REPLY_TAIL_MAX, stats: dict | None = None, draw: frozenset = frozenset()) -> int:
    """How many replies newer than `since_ms` the owner would see, at most `limit` (the chat session's transcript.count_replies_since)."""
    return min(limit, sum(1 for r in visible_replies(path, owner, strict, since_ms, limit, first, cap, stats, draw) if r["ts"] > since_ms))


def latest(path: Path, owner: str, stats: dict | None = None, draw: frozenset = frozenset()) -> dict | None:
    """The latest reply the owner would see: {"uuid", "ts"} (the chat session's transcript.latest_reply); None when there is none within the scan."""
    got = visible_replies(path, owner, stats=stats, draw=draw)
    return {"uuid": got[-1]["uuid"], "ts": got[-1]["ts"]} if got else None
