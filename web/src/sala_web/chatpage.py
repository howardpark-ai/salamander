"""The data behind the chat session's entry and strip (GET /api/chat; web/README.md, *The chat session in sala's own view*).

Pure functions over what the server already reads, so each can be tested alone:

  cards(text, host)   the link cards under a message: a /mockup/<n> link of this site and a claude.ai artifact link (chatkeep.with_cards)
  waiting(board_doc, your_move)    the owner's moves: stackshot's whole Your move list (yourmove.py) when there is one, else the board feed (board.py's cache)
  assemble(...)                    (its `motion` also carries the derived "asked" row and the derived "Reply ready" row, chatpending.py) the whole answer: whether a session is set, its name, whether it is live, sleeping or absent and works, the count of kept-back lines, the moves, the motion lines
                                   (the strip's second list)

No address is ever fetched from here and no file is read for a card: a /mockup/<n> card has no title (the page says "Canvas <n>"; the address answers a
redirect to the canvas), and an artifact link's title is the link text or nothing (the page says "Claude artifact").
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import board as B
from . import chatanswer as CA
from . import chatpending as PD
from . import chatturns as CT
from . import itemref as IR
from . import motion as MO
from . import transcript as TR

CARDS_MAX = 6
TITLE_MAX = 90
_LINK = re.compile(r"\[([^\]\n]*)\]\(\s*(<[^>\n]+>|[^\s)]+)[^)\n]*\)|https?://[^\s<>\"'\]\)]+|(?<![\w/.:-])/mockup/[1-9][0-9]{0,9}\b")
_MOCKUP_PATH = re.compile(r"^/mockup/([1-9][0-9]{0,9})$")
_ARTIFACT = re.compile(r"^https://claude\.ai/(?:code/)?artifact/[A-Za-z0-9_-]{1,80}/?$")


def _same_host(url: str, host: str) -> str | None:
    """The path of `url` when it is an address on `host` (or already a path), else None."""
    if url.startswith("/") and not url.startswith("//"):
        return url.split("?", 1)[0].split("#", 1)[0]
    m = re.match(r"^https?://([^/?#]+)(/[^?#]*)?", url)
    if m and host and m.group(1).lower() == host.lower():
        return m.group(2) or "/"
    return None


def cards(text: str, host: str) -> list[dict]:
    """The link cards of a message's text, in the order the links appear, each address once, at most CARDS_MAX:
    {"kind": "mockup", "url": "/mockup/<n>", "n": n, "title": ""} for a /mockup/<n> link on this site, and
    {"kind": "artifact", "url": <the claude.ai address>, "title": <the link text, or "">} for a claude.ai artifact link. Any other link is
    left to the message's own text: it gets no card."""
    out: list[dict] = []
    seen: set[str] = set()
    for m in _LINK.finditer(text or ""):
        label = (m.group(1) or "").strip() if m.group(1) is not None else ""
        raw = (m.group(2) or m.group(0)).strip("<>")
        raw = raw.rstrip(".,;:!?")
        path = _same_host(raw, host)
        mm = _MOCKUP_PATH.match(path or "")
        if mm:
            n = int(mm.group(1))
            url = f"/mockup/{n}"
            if url in seen:
                continue
            seen.add(url)
            out.append({"kind": "mockup", "url": url, "n": n, "title": ""})
        elif _ARTIFACT.match(raw):
            if raw in seen:
                continue
            seen.add(raw)
            out.append({"kind": "artifact", "url": raw, "title": " ".join(label.split())[:TITLE_MAX] if not label.startswith("http") else ""})
        if len(out) >= CARDS_MAX:
            break
    return out


def waiting(board_doc: dict, your_move: list[dict] | None = None) -> list[dict]:
    """The owner's moves. `your_move` is stackshot's whole Your move list as yourmove.py keeps it (every item of the group, none dropped,
    in the page's own order): when it is a list, even an empty one, that is the answer, passed on as it is. With None (never read, or the
    reads have failed for too long) the strip falls back to the board feed: every row board.py marks `waiting` (the mover is the owner
    with no `via`, or an older stackshot's needs-a-decision-and-not-held), over every session the cache holds, each item once (by id),
    in the board's own order. Rows are passed through as sent (id, subject, url): nothing here writes, rewrites, re-sorts or caps them."""
    if your_move is not None:
        return [dict(w) for w in your_move]
    out: list[dict] = []
    seen: set[str] = set()
    sessions = board_doc.get("sessions") if isinstance(board_doc, dict) else None
    for name in sorted(sessions) if isinstance(sessions, dict) else []:
        entry = sessions[name]
        for it in entry.get("items", []) if isinstance(entry, dict) else []:
            if not isinstance(it, dict) or not it.get("waiting") or it.get("held"):
                continue
            iid = str(it.get("id") or "")
            if not iid or iid in seen:
                continue
            seen.add(iid)
            out.append({"id": iid, "subject": str(it.get("subject") or ""), "url": str(it.get("url") or "")})
    return out


def known_items(board_doc: dict, your_move: list[dict] | None = None) -> dict[str, str]:
    """Every board item the page can address, id -> url: every item of the board feed that has one, then stackshot's Your move list (it wins)."""
    known: dict[str, str] = {}
    sessions = board_doc.get("sessions") if isinstance(board_doc, dict) else None
    for entry in sessions.values() if isinstance(sessions, dict) else []:
        for it in entry.get("items", []) if isinstance(entry, dict) else []:
            if isinstance(it, dict) and it.get("id") and it.get("url"):
                known.setdefault(str(it["id"]), str(it["url"]))
    for w in your_move or []:
        if w.get("id") and w.get("url"):
            known[str(w["id"])] = str(w["url"])
    return known


def with_item(x: dict, known: dict[str, str], web_base: str = "") -> dict:
    """A line of the session's own as the page gets it: a line that names a board item (`item`, set by `sala motion add --item`) carries it as
    {"id", "url"}. The address is the one the lists know; an item they do not know (a completed one has left both) gets its page under the board's
    web address (`web_base`, board.item_url) when one is set, so the number is never dropped; with neither, the line carries no `item`.
    A letter id the home lists know (`s9`) also carries `ref` and `home`: the sheet reads that exact id on this board. A reference of another board (itemref.py: `pier#s7`) gets that board's own page address and `ref` (the reference, which the item sheet reads the item by);
    one that names no board sala knows gets no address (a plain label). The text is kept as stored."""
    row = {k: v for k, v in x.items() if k != "item"}
    item = x.get("item")
    if isinstance(item, str):
        item = B.shown_id(item)   # one id format for every row: a bare number shows as board#N
    ref = IR.parse(item) if isinstance(item, str) and item not in known else None   # a reference to route (not one the home lists know)
    route = IR.boards().route(ref) if ref else None
    if item in known:
        # a letter id the home board lists (`s9`) is read by that exact id on the home board, never by its digits and never on the board that lists the letter
        own = IR.parse(item) if isinstance(item, str) else None
        home = {"ref": item, "home": True} if own and own.letter and not own.board else {}
        row["item"] = {"id": item, "url": known[item], **home}
    elif ref and (route is None or route.board is not None):
        # a reference of another board: its page on its own board, and the page reads it by the reference (never by the number alone); one sala
        # cannot read or link is a plain label
        url = route.page_url() if route else ""
        row["item"] = {"id": item, "url": url, **({"ref": item} if url else {})}
    elif item and B.item_url(web_base, item):
        row["item"] = {"id": item, "url": B.item_url(web_base, item)}
    return row


def on_it(lines: list[dict], board_doc: dict, your_move: list[dict] | None = None, web_base: str = "") -> list[dict]:
    """The open lines of the second list, each with its item as with_item resolves it (the same sources the first list is drawn from, then the board's
    page address for an item they do not know); a line that names none carries no `item`, and the page draws it as plain text."""
    known = known_items(board_doc, your_move)
    return [with_item(x, known, web_base) for x in lines if "done" not in x]


REPLY_WINDOW_FIRST = 2 << 20     # the first look back from the end of a transcript for a reply at or after a done time
REPLY_WINDOW_MAX = 32 << 20      # and the most it reads (a done line whose reply is further back links nothing)


def reply_pos(path: Path, done_ms: int, strict: bool, cache: dict) -> tuple[int, str] | None:
    """(the byte offset of the line that starts the first final reply (chatturns.reply_of) at or after `done_ms` in the transcript, the cursor
    GET transcript?around= takes; its uuid), None when there is none yet, or it lies further back than REPLY_WINDOW_MAX.

    A transcript is only appended to, so `cache` (kept by the caller, for this function alone) holds per (path, done_ms, strict) what was
    found: a reply never changes and is kept; after a miss only what was appended since the last look is read; a miss because the read
    would have gone past REPLY_WINDOW_MAX stays one (a later reply is not the first). A file that shrank or is another file (device and
    inode) is looked at afresh."""
    key = (str(path), done_ms, strict)
    was = cache.get(key)     # read before the stat, so the size it holds is never newer than the one seen here
    try:
        st = path.stat()
    except OSError:
        return None
    ident = (st.st_dev, st.st_ino)
    if was is not None and (was[0] != ident or st.st_size < was[1]):
        was = None
    try:
        if was is None:
            hit, seen = _reply_back(path, st.st_size, done_ms, strict)
        else:
            _, size, hit, seen = was
            if hit is None and seen is not None and st.st_size > size:
                hit, seen = _reply_since(path, seen, done_ms, strict)
    except OSError:
        return None          # nothing is recorded: the next poll looks again
    if key not in cache and len(cache) >= 64:
        cache.clear()
    cache[key] = (ident, st.st_size, hit, seen)
    return hit


def _line(part: bytes) -> dict | None:
    """One transcript line, parsed; None for an empty one, a cut one or one that is no object."""
    if not part.strip():
        return None
    try:
        d = json.loads(part)
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def _reply_at(d: dict, done_ms: int, strict: bool) -> str | None:
    """The line's uuid when it is a final reply at or after `done_ms`, else None."""
    r = CT.reply_of(d, strict)
    return r["uuid"] if r is not None and r["ts"] is not None and r["ts"] >= done_ms else None


def _reply_back(path: Path, size: int, done_ms: int, strict: bool) -> tuple[tuple[int, str] | None, int | None]:
    """The first look, from the end of the first `size` bytes: the read doubles until it reaches a line older than `done_ms` (so the first reply
    after it is the first one in the file). (the reply or None, the offset after the last whole line looked at; None for the offset when the
    read would have gone past REPLY_WINDOW_MAX)."""
    window = REPLY_WINDOW_FIRST
    while True:
        start = max(0, size - window)
        with open(path, "rb") as f:
            f.seek(start)
            raw = f.read(size - start)
        pos, lines = start, []
        for part in raw.split(b"\n"):
            lines.append((pos, part))
            pos += len(part) + 1
        if start > 0:
            lines = lines[1:]     # the first piece is cut mid-line
        found, first = None, None
        for off, part in lines:
            d = _line(part)
            if d is None:
                continue
            ts = CT._ms(d.get("timestamp"))
            if ts is not None and first is None:
                first = ts
            if found is None:
                uuid = _reply_at(d, done_ms, strict)
                if uuid is not None:
                    found = (off, uuid)
        if start == 0 or (first is not None and first < done_ms):
            return found, start + raw.rfind(b"\n") + 1
        if window >= REPLY_WINDOW_MAX:
            return None, None
        window *= 2


def _reply_since(path: Path, start: int, done_ms: int, strict: bool) -> tuple[tuple[int, str] | None, int]:
    """After a miss: the lines from byte `start` (the start of a line) on. (the first reply or None, the offset to look from next time: a line
    still being written is read again)."""
    with open(path, "rb") as f:
        f.seek(start)
        off = start
        for part in f:
            d = _line(part)
            uuid = _reply_at(d, done_ms, strict) if d is not None else None
            if uuid is not None:
                return (off, uuid), off + len(part)
            if not part.endswith(b"\n"):
                break
            off += len(part)
    return None, off


def ready_hit(path: Path, ready_s: int, owner: str, cache: dict) -> tuple[int, str] | None:
    """(the byte offset of the line, the uuid) of the reply a ready line at `ready_s` (epoch seconds) is about: the first final reply at or after that time
    THE CHAT THREAD SHOWS (chatthread.finals_from: a reply a Stop hook refused, one with no stop reason yet, and one the thread drops as unplaced do not count;
    one still waiting for its Stop hooks does), None when there is none yet. The hold (held_by_ready) and the derived row's guard (marked_uuids) take their
    reply from here, so they cannot point at different ones. Kept in `cache` while the transcript is unchanged."""
    from . import chatthread as CTH     # here, not at the top: chatkeep imports this module and chatthread builds on chatkeep
    ms = ready_s * 1000
    first = reply_pos(path, ms, True, cache)     # the first line that is a final reply by its own shape: what the thread shows is at or after it
    if first is None:
        return None
    try:
        st = path.stat()
    except OSError:
        return None
    key = ("shown", str(path), ms, owner)
    stamp = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
    was = cache.get(key)
    if was is not None and was[0] == stamp:
        return was[1]
    hit = None
    try:
        for f in CTH.finals_from(path, path.stem, owner, first[0]):
            ts = CT._ms(f["m"].get("ts"))
            if ts is not None and ts >= ms:
                hit = (f["at"], f["m"]["uuid"])
                break
    except OSError:
        return None
    if key not in cache and len(cache) >= 64:
        cache.clear()
    cache[key] = (stamp, hit)
    return hit


def marked_uuids(lines: list[dict], path: Path | None, strict: bool, cache: dict, owner: str = "") -> set[str]:
    """The uuids of the replies the session's own ready and done lines point at (a done line's `jump` is the same find): what the derived ready row (chatpending.py) leaves alone."""
    out: set[str] = set()
    for r in lines:
        t = r.get("done") or r.get("ready")
        if t and path is not None:
            hit = reply_pos(path, t * 1000, strict, cache) if "done" in r else ready_hit(path, t, owner, cache)
            if hit is not None:
                out.add(hit[1])
    return out


def derived_ready(rep: dict | None, path: Path | None, status: str, lines: list[dict], now_ms: int, cache: dict, owner: str = "") -> dict | None:
    """The derived "Reply ready" row for `rep` (chatpending.unmarked), or None: the guard (chatpending.ready_row) drops it, or the reply is not found in
    the transcript at its own time (then no row: the reply the row is about is not there)."""
    if rep is None or path is None:
        return None
    strict = status in ("busy", "waiting")
    row = PD.ready_row(rep, strict, marked_uuids(lines, path, strict, cache, owner), now_ms)
    if row is None:
        return None
    hit = reply_pos(path, rep["ts"], strict, cache)
    if hit is None or hit[1] != rep["uuid"]:
        return None
    return row


def held_by_ready(lines: list[dict], path: Path | None, strict: bool, cache: dict, owner: str = "") -> frozenset:
    """The uuids of the replies the thread keeps out while the line is open: the reply each open ready line is about (ready_hit: the first final reply the
    thread would show at or after the line's time). The session writes a one-line stub there when it marks a line ready (the answer comes on the owner's tap,
    as a reply to the turn the tap sends), and that stub is never part of the chat. A line that is done, dropped or cleared holds nothing; a reply printed
    before the line was marked ready is not this line's and is not held. `strict` is kept for the callers' signature: the thread always needs a stop reason,
    and so does ready_hit.

    A stated choice: this hold is the CHAT's alone. The raw transcript viewer routes (/api/s/{pid}/transcript, /api/sleeping/{name}/transcript) and search
    text are the full-transcript view and stay unfiltered; the thread and its `?entry=` read (chatthread.entry_answer) honor the hold."""
    out: set[str] = set()
    if path is None:
        return frozenset()
    for r in lines:
        if "ready" in r and "done" not in r:
            hit = ready_hit(path, r["ready"], owner, cache)
            if hit is not None:
                out.add(hit[1])
    return frozenset(out)


ASKS_KEPT = 60       # the newest turns of the transcript whose first words `answered` reads
ASK_TEXT_MAX = 4000  # and how much of each
ASK_TEXT_MIN = 12    # a row's own words must be this long (counted whole) to be found in a message by them


def asks_of(turns: list) -> tuple:
    """What `answered` reads of the transcript's newest turns, one entry for each turn that has words of its first message: (its time in ms, the words in one
    line, whether the turn ended with a reply of text). Whoever sent the first message: the sender is never looked at."""
    out = []
    for t in turns[-ASKS_KEPT:]:
        u = t.user if isinstance(t.user, dict) else t.src if isinstance(t.src, dict) else None   # a person's message, else what was delivered
        ts = t.start_ts or ((t.user or {}).get("ts") if isinstance(t.user, dict) else None)
        words = " ".join(str((u or {}).get("text") or "").split())[:ASK_TEXT_MAX]
        if words and ts:
            out.append((ts, words, any(r["text"] for r in t.replies)))
    return tuple(out)


def answered(rows: list[dict], asks: tuple) -> set[tuple[str, int]]:
    """(text, at) of the ready rows the chat has answered, so that they leave the list by themselves. A row is answered when a message that STARTED a
    turn after the row became ready, and that turn ended with a reply of text, names the row: its words hold the row's item reference as a whole token
    (`demo#2386`, never the start of `demo#23860`), or hold the row's whole text (at least ASK_TEXT_MIN characters). Whoever sent the message does not
    matter and no message is read for who it is from. What is NOT enough: a reply that only mentions the item (the answer is never searched, only what
    was asked), a turn still running or one that ended with no text, a message from before the row was ready, and a reference two rows share (which of
    the two it meant cannot be told, so neither is taken). A derived row (`derived`) is not read: it leaves by its own rule (chatpending.py)."""
    refs: dict[str, int] = {}
    for r in rows:
        ref = _row_ref(r)
        if ref:
            refs[ref] = refs.get(ref, 0) + 1
    out: set[tuple[str, int]] = set()
    for r in rows:
        if "ready" not in r or r.get("derived") or not isinstance(r.get("ready"), int):
            continue
        ref = _row_ref(r)
        pat = re.compile(r"(?<![A-Za-z0-9_#-])" + re.escape(ref) + r"(?![A-Za-z0-9_-])") if ref and refs[ref] == 1 else None
        words = " ".join(str(r.get("text") or "").split())
        for ts, said, done in asks:
            if not done or ts <= r["ready"] * 1000:
                continue
            if (pat and pat.search(said)) or (len(words) >= ASK_TEXT_MIN and words in said):
                out.add((r["text"], r["at"]))
                break
    return out


def _row_ref(row: dict) -> str:
    item = row.get("item")
    return str(item.get("ref") or item.get("id") or "") if isinstance(item, dict) else ""


def assemble(*, name: str, display: str, owner: str, sess, projects_dir: Path, zone, now_ms: int,
             motion_dir: Path, board_doc: dict, cache: dict, your_move: list[dict] | None = None, group: dict | None = None, web_base: str = "",
             taps: dict[tuple[str, int], bool] | None = None, answers: bool = False, answered_out: list | None = None) -> dict:
    """The whole answer of GET /api/chat for the configured session `name` (`sess`: its Session, live or sleeping, or None when sala has no such
    session). `cache` (a dict kept by the caller) holds the last read of a transcript, keyed by its size and time, so a poll of an unchanged
    file costs a stat (the strip's counts), and apart from it, what reply_pos found for each done line. `your_move`: the owner's whole Your move list when stackshot's read has one (yourmove.py), else None.
    `group`: stackshot's own name for that group, {"en", "ko"}, when its answer carried one (yourmove.py), else None: the strip's words use it in place of sala's own.
    `motion` in the answer: the lines of `name` alone, the configured chat session (motion.py). `taps`: the turns the owner's taps on ready rows sent
    (the outbox's, outbox.READY_TAP), {(line text, line `at`): whether the turn is still waiting to be read}: a ready row with a waiting turn carries
    `tapped` (the page says "Waiting" on it), and one whose turn the session has read is left out (its line is removed when the turn is read, outbox
    delivery; this covers the moment between, and a removal that failed). `answers`: also leave out the ready rows the chat has answered (`answered`),
    and add their (text, at) to `answered_out` when a list is given (the caller removes those lines for good)."""
    kept_today, kept_lines, floor, ask, rep, asks = 0, 0, False, None, None, ()
    counts, replies = cache.setdefault("counts", {}), cache.setdefault("replies", {})   # apart: emptying the one leaves the other
    present = "absent"
    status = ""
    path = None
    if sess is not None:
        present = "sleeping" if sess.sleeping is not None else "live"
        status = sess.status
        path = TR.transcript_path(projects_dir, sess.cwd, sess.session_id)
        if path is not None:
            midnight = CT.day_start_ms(now_ms, zone)
            strict = status in ("busy", "waiting")
            try:
                st = path.stat()
                stamp = (st.st_size, st.st_mtime_ns, midnight, strict, owner)
            except OSError:
                stamp = None
            hit = counts.get(str(path))
            if stamp is not None and hit is not None and hit[0] == stamp:
                kept_today, floor, kept_lines, ask, rep, asks = hit[1], hit[2], hit[3], hit[4], hit[5], hit[6]
            elif stamp is not None:
                turns, reached = CT.read_turns(path, now_ms, zone, strict)
                kept_today, floor = CT.kept_today(turns, owner, midnight), not reached
                kept_lines = CT.kept_today(turns, owner, midnight, with_taken=True)
                ask = PD.asked(turns)   # the same read: the owner's last message with no reply (chatpending.py)
                rep = PD.unmarked(turns, owner)   # and the newest turn's reply nobody marked (chatpending.py, case B)
                if len(counts) > 8:
                    counts.clear()
                asks = asks_of(turns)
                counts[str(path)] = (stamp, kept_today, floor, kept_lines, ask, rep, asks)
    lines = MO.read_lines(motion_dir, name, web_base)
    lines = CA.sweep(motion_dir, name, lines, path, status in ("busy", "waiting"), owner, zone, now_ms, cache.setdefault("answered", {}))   # chatanswer.py
    mine = []
    known = known_items(board_doc, your_move)
    for r in (x for x in lines if "done" in x):
        row = with_item(r, known, web_base)
        num = MO.board_item(row.get("link"), web_base)
        if num is not None:
            row["boardItem"] = num   # the page opens this link in its item sheet (v3-strip.js), by the number alone
        if "link" not in row and path is not None:
            # a done time is epoch seconds (motion.py); the transcript's times are milliseconds (chatturns._ms)
            hit = reply_pos(path, r["done"] * 1000, status in ("busy", "waiting"), replies)
            if hit is not None:
                # the page's own jump (app.js openAt): the transcript cursor (GET transcript?around=), the reply's uuid and the session's id
                row["jump"] = {"pos": hit[0], "uuid": hit[1], "session": sess.session_id}
        mine.append(row)
    motion = on_it(lines, board_doc, your_move, web_base)
    unmarked = derived_ready(rep, path, status, lines, now_ms, replies, owner)   # never stored: a ready row the session did not set
    if unmarked is not None:
        motion.append(unmarked)
    gone = answered([x for x in motion if "ready" in x], asks) if answers else set()
    if gone and answered_out is not None:
        answered_out.extend(sorted(gone))
    out = []
    for row in motion:
        if "ready" in row:
            if (row["text"], row["at"]) in gone:
                continue      # the chat answered it (`answered`)
            tap = (taps or {}).get((row["text"], row["at"]))
            if tap is False:
                continue      # the session has read the turn the tap sent: the row is done
            if tap:
                row["tapped"] = True
        out.append(row)
    motion = out
    derived = PD.row(ask, status in ("busy", "waiting"), lines, now_ms)   # never stored, outside the 8-line limit of real lines
    if derived is not None:
        motion.append(derived)
    return {"configured": True, "session": name, "name": display, "present": present, "busy": status in ("busy", "waiting"),
            "keptToday": kept_today, "keptTodayFloor": floor, "keptLines": kept_lines,
            "waiting": waiting(board_doc, your_move), "group": group,
            "motion": motion, "mine": mine}
