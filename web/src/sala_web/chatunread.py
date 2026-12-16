"""The chat session's unread replies: only the replies its owner would see (the sidebar's orange count and the read marker of that one session).

The chat session (SALA_CHAT_SESSION) shows the replies of the turns its owner started, and of the timed turns (chatturns.py is the rule, chatkeep.Keeper draws the
thread from it). The count follows the same rule, because a number the page cannot explain is worse than none. A reply counts
when it is a reply (chatturns.reply_of: the closing text of a turn, not narration before a tool call, not a line still being written while the session works)
and the chat view shows it:

  - a reply in a turn the owner started (or spoke into),
  - a reply in a turn something else started (another session, the board, sala, a background task, a hook) whose first message carries the scheduled-turn mark
    (`[scheduled-turn]` at the start of its text, chatturns.is_scheduled), and
  - a reply that opens with the owner's mark (and says more than the mark) in any other such turn.
  - a reply that digests an open strip row's notice and that the thread draws (chatcausal.py; the `draw` argument, empty otherwise).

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

import bisect
import logging
import threading
from pathlib import Path

from . import chatkeep as CK
from . import chatstore as CS
from . import chatturns as CT
from . import clientkind as CLK
from . import transcript as TR

log = logging.getLogger("sala.chatunread")
CHAT_TTL = 15.0   # seconds a widened scan's answer is kept (see above)
STORE_SLOTS = 8   # the (store, session) pairs whose reading is kept at once
SCHEDULED_MARK = "[scheduled-turn]"


def from_store(root: Path | None) -> bool:
    """Whether the chat session's count and bell read the chat store: a store root is known, the store is on, and the old path (SALA_CHAT_FROM=transcript) is not asked for."""
    if root is None or not CS.enabled():
        return False
    from . import chatview as CV      # here, not at the top: chatview builds on the chat page
    return not CV.from_transcript()


# ── the store's replies ──────────────────────────────────────────────────────
# One reading per (store, session), kept while the file is the same one and grown by its new whole lines when it only grew (a count is asked at every poll of the
# session list, and a bell at every tick; neither parses the file again for a file that did not change).
_LOCK = threading.Lock()
_KEPT: dict[tuple[str, str], dict] = {}


_BAD: dict[tuple[str, str], tuple] = {}     # the (inode, size, mtime) of a file that could not be read or parsed: it is not parsed again until it changes


class StoreUnreadable(Exception):
    """A session's store file that cannot be read or parsed; the caller reads the transcript instead."""


def signature(root: Path, session: str) -> tuple | None:
    """The (inode, size, mtime_ns) of the session's live store file, None when it is absent (or the name is one the store rejects)."""
    try:
        st = (CS._dir(Path(root)) / f"{CS._stem(session)}.jsonl").stat()
    except (OSError, ValueError):
        return None
    return (st.st_ino, st.st_size, st.st_mtime_ns)


def _remember_bad(key: tuple[str, str], sig: tuple, why: BaseException) -> None:
    while len(_BAD) >= STORE_SLOTS * 4:
        del _BAD[next(iter(_BAD))]
    _BAD[key] = sig
    log.warning("chat store: a session's file could not be read: %s", type(why).__name__)


def _read(root: Path, session: str) -> dict | None:
    """The kept reading of one session's live file, brought up to date. None when the file is absent; StoreUnreadable when it cannot be opened or parsed (a file
    that failed is not tried again until its size or time changes)."""
    key = (str(root), session)
    path = CS._dir(Path(root)) / f"{CS._stem(session)}.jsonl"
    try:
        st = path.stat()
    except OSError:
        _KEPT.pop(key, None)
        _BAD.pop(key, None)
        return None
    sig = (st.st_ino, st.st_size, st.st_mtime_ns)
    if _BAD.get(key) == sig:
        raise StoreUnreadable("unchanged since it failed")
    _BAD.pop(key, None)
    kept = _KEPT.pop(key, None)
    if kept is not None and (kept["ino"] != st.st_ino or kept["size"] > st.st_size):
        kept = None                       # another file (a roll), or one that shrank: read it whole
    if kept is not None and kept["size"] == st.st_size:
        _KEPT[key] = kept
        return kept
    start = 0 if kept is None else kept["size"]
    try:
        with open(path, "rb") as f:
            f.seek(start)
            data = f.read()
        whole = data[:data.rfind(b"\n") + 1]          # a half line at the end is read when it is finished
        raw = ([] if kept is None else kept["raw"]) + [r for r in map(CS._parse, whole.split(b"\n")) if r is not None and isinstance(r.get("id"), str)]
        replies = _replies(raw, session)
    except Exception as e:
        _remember_bad(key, sig, e)
        raise StoreUnreadable(type(e).__name__) from e
    times = [r["ts"] for r in replies]
    kept = {"ino": st.st_ino, "size": start + len(whole), "raw": raw, "replies": replies, "times": times, "ordered": times == sorted(times)}
    while len(_KEPT) >= STORE_SLOTS:
        del _KEPT[next(iter(_KEPT))]
    _KEPT[key] = kept
    return kept


def _replies(raw: list[dict], session: str) -> list[dict]:
    """The replies of `session` that its owner is to read, oldest first: a store line from the session, to "user", status ok (a voided line is refused), that the
    screen does not hide as a void reply (chatview.void_ids). A reply to sessions only is none. Each is {"id", "ts", "body", "by", "scheduled"}: `by` is who
    started the turn it answers ("human" or "other"), `scheduled` whether that was a scheduled turn. The turns are told as chatturns.build_turns tells them: an input
    line of the owner opens a turn (or takes an open one), a delivered line opens one only when none is open, and a line of the session closes it. A reply with no
    input line before it is a turn of the owner's."""
    from . import chatview as CV      # here, not at the top: chatview builds on the chat page
    rows = CS._fold(raw)
    hidden = CV.void_ids(rows)
    out: list[dict] = []
    by, scheduled, live = "human", False, False       # who started the turn in hand, whether it was a scheduled one, whether it is still open
    for r in rows:
        if r.get("kind", "text") != "text":
            continue
        if r["from"] == "user":
            by, scheduled, live = "human", False, True      # the owner starts a turn, or speaks into one something else started: it is theirs now
        elif r["from"] == "other":
            if live:
                continue                                    # a message delivered into an open turn is part of it, as in chatturns._turns_of
            by, live = "other", True
            scheduled = CLK.unstamp(r["body"] if isinstance(r["body"], str) else "").lstrip().startswith(SCHEDULED_MARK)
        elif r["from"] == session:
            live = False                                    # a reply of the session closes its turn
            if r["to"] == "user" and r["status"] == "ok" and r["id"] not in hidden and type(r.get("ts")) is int:
                out.append({"id": r["id"], "ts": r["ts"], "body": r["body"] if isinstance(r["body"], str) else "", "by": by, "scheduled": scheduled})
    return out


def store_replies(root: Path, session: str) -> list[dict]:
    """The replies of `session` the owner is to read, from the chat store (`_replies`), oldest first; [] when the session has no store file."""
    with _LOCK:
        kept = _read(root, session)
        return [] if kept is None else kept["replies"]


def store_count_since(root: Path, session: str, since_ms: int, limit: int = TR.REPLY_COUNT_MAX) -> int:
    """How many store replies are newer than `since_ms`, at most `limit`. The times are in order unless a recovered reply (timed as its transcript timed it) sits out of place:
    then every one is looked at."""
    with _LOCK:
        kept = _read(root, session)
        if kept is None:
            return 0
        times = kept["times"]
        if kept["ordered"]:
            return min(limit, len(times) - bisect.bisect_right(times, since_ms))
        return min(limit, sum(1 for t in times if t > since_ms))


def store_latest(root: Path, session: str) -> int | None:
    """The time (epoch ms) of the session's latest store reply, None when it has none."""
    got = store_replies(root, session)
    return got[-1]["ts"] if got else None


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
