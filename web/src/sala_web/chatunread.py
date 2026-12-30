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
import time
from pathlib import Path

from . import chatkeep as CK
from . import chatstore as CS
from . import chatsuperseded as SUP
from . import chatturns as CT
from . import clientkind as CLK
from . import deliveryqueue as DQ
from . import transcript as TR

log = logging.getLogger("sala.chatunread")
CHAT_TTL = 15.0   # seconds a widened scan's answer is kept (see above)
STORE_SLOTS = 8   # the (store, session) pairs whose reading is kept at once
SESSIONS_MARK = "[sessions only] "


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
        st = CS.live_path(Path(root), session).stat()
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
    path = CS.live_path(Path(root), session)
    try:
        st = path.stat()
    except OSError as e:
        _KEPT.pop(key, None)
        _BAD.pop(key, None)
        if isinstance(e, FileNotFoundError) and not path.is_symlink():
            return None                   # no file: the session has no store yet
        raise StoreUnreadable(type(e).__name__) from e      # a dangling link, a link loop, a folder in the way: the file is there and cannot be read
    sig = (st.st_ino, st.st_size, st.st_mtime_ns)
    if _BAD.get(key) == sig:
        raise StoreUnreadable("unchanged since it failed")
    _BAD.pop(key, None)
    kept = _KEPT.pop(key, None)
    if kept is not None and (kept["ino"] != st.st_ino or kept["size"] > st.st_size or (kept["seen"] == st.st_size and kept["mtime"] != st.st_mtime_ns)):
        kept = None                       # another file (a roll), one that shrank, or one rewritten to the same size: read it whole
    if kept is not None and kept["seen"] == st.st_size:
        _KEPT[key] = kept                 # nothing came since the last read (a torn last line is waited for, not read again at each call)
        return kept
    try:
        with open(path, "rb") as f:
            start = 0 if kept is None else kept["size"]
            f.seek(start)
            data = f.read()
        whole = data[:data.rfind(b"\n") + 1]          # a half line at the end is read when it is finished
        raw = ([] if kept is None else kept["raw"]) + [r for r in map(CS._parse, whole.split(b"\n")) if r is not None and isinstance(r.get("id"), str) and (r.get("kind") not in ("void", "claim", "test")
                                                              or isinstance(r.get("ref"), str))]
        # a mark or unmark can change who started a later turn, which the memo's void tests depend on
        memo = {} if kept is None or any(r.get("kind") == "test" for r in raw[len(kept["raw"]):]) else kept["memo"]
        rows = CS._fold(raw)
        replies = _replies(raw, session, memo, rows)
    except Exception as e:
        _remember_bad(key, sig, e)
        raise StoreUnreadable(type(e).__name__) from e
    kept = {"ino": st.st_ino, "size": start + len(whole), "seen": st.st_size, "mtime": st.st_mtime_ns, "raw": raw, "replies": replies, "memo": memo, "shown": {},
            "rows": rows if any(r["sent"] for r in replies) else None}      # the queue reads them (_states)
    while len(_KEPT) >= STORE_SLOTS:
        del _KEPT[next(iter(_KEPT))]
    _KEPT[key] = kept
    return kept


FUTURE_MS = 24 * 3600 * 1000   # a reply timed later than this ahead of now is a damaged line: it is no reply (it would make the read marker unreachable)


def _input(r: dict) -> tuple[str, bool, bool]:
    """(who started a turn, whether it is a scheduled turn, whether it is a hook's follow-up to the turn before) for an input line of the store, told from its words
    as chatturns.classify_user tells a transcript line: sala's own mark at the start is delivered (and its text past the mark says whether the turn is scheduled),
    a delivered message is `other`, a message typed in the web chat is the owner's whatever it says, and a terminal prompt (`hook-prompt`) that is a Stop hook's
    feedback or a background task's notice is delivered, not the owner's typing."""
    body = CLK.unstamp(r["body"] if isinstance(r["body"], str) else "").strip()
    marked = CT._SALA_MARK_AT_START.match(body)
    if marked:
        return "other", CT.is_scheduled(body[marked.end():].strip()), False
    cont = body.startswith(CT._CONTINUATION_TEXT)
    if r["from"] == "other":
        return "other", CT.is_scheduled(body), cont
    if r.get("src") != "web" and (cont or body.startswith("<task-notification")):
        return "other", False, cont
    return "human", False, False


def _replies(raw: list[dict], session: str, memo: dict | None = None, rows: list[dict] | None = None) -> list[dict]:
    """The replies of `session` that the chat draws, oldest first: a store line from the session (to the owner or to sessions only: the turn decides what it is,
    as in the transcript), status ok (a voided line is refused), not `covered` by a send of its turn and not `unsent` (the chat session's own, send-only), that the screen does not hide as a void reply (chatview.void_ids, chatkeep.is_void). Each is
    {"id", "ts", "body", "by", "scheduled", "sent"}: `sent` is a line `sala chat send` wrote (it has `send` too, its kind, and is never a void reply), `by` is who started the turn it answers ("human" or "other"), `scheduled` whether that was a scheduled turn, or the line is a scheduled turn's summary sent on a later one (`summary_of`). The turns
    are told as chatturns._turns_of tells them: an input line of the owner opens a turn (or takes an open one), a delivered line opens one only when none is open,
    a hook's follow-up reopens the turn that closed (and changes nothing else), and a line of the session closes it. A reply with no input line before it (the
    store's window starts after its turn) is taken as the owner's turn; the transcript would know the real one. `memo` keeps the void test of each reply between reads.
    `rows`: `raw` already folded (chatstore._fold), when the caller has it."""
    from . import chatview as CV      # here, not at the top: chatview builds on the chat page
    memo = {} if memo is None else memo
    rows = CS._fold(raw) if rows is None else rows
    hidden = CV.void_ids(rows)
    horizon = int(time.time() * 1000) + FUTURE_MS
    out: list[dict] = []
    by, scheduled, live, replied, have = "human", False, False, False, False   # the turn in hand: who started it, scheduled, open, has a reply, exists
    for r in rows:
        if r.get("kind", "text") != "text" or r.get("test"):      # a test's lines start, close and count nothing
            continue
        if r["from"] in ("user", "other"):
            who, sched, cont = _input(r)
            if who == "human":
                replied = replied and live
                by, scheduled, live, have = "human", False, True, True      # the owner starts a turn, or speaks into one: it is theirs now
            elif live:
                continue                                    # a message delivered into an open turn is part of it
            elif cont and have and replied:
                live = True                                 # a hook's follow-up: the same turn goes on
            else:
                by, scheduled, live, replied, have = "other", sched, True, False, True
        elif r["from"] == session:
            live, replied = False, True                     # a reply of the session closes its turn
            ts = r.get("ts")
            if r["status"] != "ok" or r["id"] in hidden or r.get("covered") or r.get("unsent") or type(ts) is not int or ts > horizon:
                continue
            body = r["body"] if isinstance(r["body"], str) else ""
            if r.get("to") == "sessions":
                body = SESSIONS_MARK + body                 # the transcript's text, as the writer cut the mark off (chatstore.write_reply)
            sent = r.get("src") == "send"
            void = False if sent else memo.get(r["id"])
            if void is None:
                void = memo[r["id"]] = by != "human" and CK.is_void(body, by)       # a stub of a turn the owner typed is kept, as chatview.void_ids keeps it
            if not void:
                out.append({"id": r["id"], "ts": ts, "body": body, "by": by, "scheduled": scheduled or sent and bool(r.get("summary_of")), "sent": sent, **({"send": r.get("send")} if sent else {})})
    return out


def _states(root: Path, kept: dict) -> dict:
    """{id: deliveryqueue's state} of the sends among the kept replies, worked out again when a tap is written; empty, with nothing read, when none was sent."""
    if not any(r["sent"] for r in kept["replies"]):
        return {}
    stamp = SUP.stamp(root)
    got = kept.get("states")
    if got is None or got[0] != stamp:
        states = CS.send_states(kept["rows"], SUP.released_at(root))
        states.update(dict.fromkeys(SUP.uuids(root), DQ.WITHDRAWN))     # superseded: neither counts nor rings
        got = kept["states"] = (stamp, states)
    return got[1]


def _shown(root: Path, kept: dict, owner: str) -> list[int]:
    """The times, oldest first, of the replies the owner would see (the rule of chatkeep.Keeper without the causal draw): a reply of a turn the owner started, of a
    scheduled turn, or of any other turn when it opens with his mark and says more than the mark (chatturns.says); a sent line, whatever started its turn, when the
    queue shows it (deliveryqueue.send_states). Kept for each owner name until the file grows or a tap is written."""
    states = _states(root, kept)
    key = (owner, kept["states"][0] if states else None)
    got = kept["shown"].get(key)
    if got is None:
        mark = CT._mark_re(owner)
        got = sorted(r["ts"] for r in kept["replies"] if _seen_by(mark, states, r))
        kept["shown"][key] = got
    return got


def _seen_by(mark, states: dict, r: dict) -> bool:
    """Whether the owner would see the reply `r` (`_shown`'s rule)."""
    if r["sent"]:
        return states.get(r["id"], DQ.SHOWN) == DQ.SHOWN
    return r["by"] == "human" or r["scheduled"] or CT.says(mark, CT.unlabeled(r["body"]))


def _owner(owner: str | None) -> str:
    from .config import owner_name      # here, not at the top: config is only needed by a caller that gave no name
    return owner_name() if owner is None else owner


def store_replies(root: Path, session: str) -> list[dict]:
    """Every reply of `session` the chat draws a message for (`_replies`), oldest first; [] when the session has no store file. A sent line has `queue` too, its
    state (deliveryqueue.send_states): one that waits or was withdrawn is listed with that state. What rings is decided from these by
    notify.Notifier._store_events; what counts is `store_count_since`."""
    with _LOCK:
        kept = _read(root, session)
        if kept is None:
            return []
        states = _states(root, kept)
        return [{**r, "queue": states.get(r["id"], DQ.SHOWN)} if r["sent"] else r for r in kept["replies"]] if states else kept["replies"]


def store_count_since(root: Path, session: str, since_ms: int, limit: int = TR.REPLY_COUNT_MAX, owner: str | None = None) -> int:
    """How many replies the owner would see (`_shown`) are newer than `since_ms`, at most `limit`: the same count as the transcript's."""
    with _LOCK:
        kept = _read(root, session)
        if kept is None:
            return 0
        times = _shown(root, kept, _owner(owner))
        return min(limit, len(times) - bisect.bisect_right(times, since_ms))


def store_unseen(root: Path, session: str, since_ms: int, owner: str | None = None) -> list[str]:
    """The ids of the replies the owner would see (`_shown`'s rule) that are newer than `since_ms`."""
    with _LOCK:
        kept = _read(root, session)
        if kept is None:
            return []
        states, mark = _states(root, kept), CT._mark_re(_owner(owner))
        return [r["id"] for r in kept["replies"] if r["ts"] > since_ms and _seen_by(mark, states, r)]


def store_shown(root: Path, session: str, owner: str | None = None) -> list[int]:
    """The times of the replies the owner would see, oldest first ([] with no store file)."""
    with _LOCK:
        kept = _read(root, session)
        return [] if kept is None else list(_shown(root, kept, _owner(owner)))


def store_latest(root: Path, session: str, owner: str | None = None) -> int | None:
    """The time (epoch ms) of the latest reply the owner would see, None when there is none (a time far ahead of now is no reply: `_replies`)."""
    with _LOCK:
        kept = _read(root, session)
        times = [] if kept is None else _shown(root, kept, _owner(owner))
        return times[-1] if times else None


def _feed(lines: list[dict], owner: str, strict: bool, draw: frozenset = frozenset(), cut: int | None = None) -> list[dict]:
    """The replies (chatturns.reply_of's {"text", "ts", "uuid"}) of `lines`, in file order, that the chat view draws for `owner`."""
    kp = CK.Keeper("", owner, False, draw)
    out: list[dict] = []
    for d in lines:
        shown = kp.feed(d, strict)
        if d.get("type") != "assistant" or not any(m.get("role") == "assistant" for m in shown):
            continue
        r = CT.reply_of(d, strict)
        if r is not None and r["ts"] is not None and not CS.withheld(cut, r["ts"]):
            out.append(r)
    return out


def visible_replies(path: Path, owner: str, strict: bool = False, since_ms: int | None = None, limit: int = TR.REPLY_COUNT_MAX,
                    first: int = TR.REPLY_TAIL, cap: int = TR.REPLY_TAIL_MAX, stats: dict | None = None, draw: frozenset = frozenset(), cut: int | None = None) -> list[dict]:
    """The replies the owner would see at the end of the transcript, oldest first, as far back as the scan has to look. With `since_ms` it looks back until
    it has read a closing reply that is not newer (or holds `limit` newer ones); without, until it has found one reply the owner would see.
    `cut` (chatstore.sends_only_since): the chat draws no turn's words written from then on, so none of those replies is one he would see.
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
        out = _feed(lines if anchor is None else lines[anchor[0] + 1:], owner, strict, draw, cut)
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
                first: int = TR.REPLY_TAIL, cap: int = TR.REPLY_TAIL_MAX, stats: dict | None = None, draw: frozenset = frozenset(),
                cut: int | None = None) -> int:
    """How many replies newer than `since_ms` the owner would see, at most `limit` (the chat session's transcript.count_replies_since)."""
    return min(limit, sum(1 for r in visible_replies(path, owner, strict, since_ms, limit, first, cap, stats, draw, cut) if r["ts"] > since_ms))


def latest(path: Path, owner: str, stats: dict | None = None, draw: frozenset = frozenset(), cut: int | None = None) -> dict | None:
    """The latest reply the owner would see: {"uuid", "ts"} (the chat session's transcript.latest_reply); None when there is none within the scan."""
    got = visible_replies(path, owner, stats=stats, draw=draw, cut=cut)
    return {"uuid": got[-1]["uuid"], "ts": got[-1]["ts"]} if got else None
