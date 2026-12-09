"""The data behind the chat session's entry and strip (GET /api/chat; web/README.md, *The chat session in sala's own view*).

Pure functions over what the server already reads, so each can be tested alone:

  cards(text, host)   the link cards under a message: a /mockup/<n> link of this site and a claude.ai artifact link (chatkeep.with_cards)
  waiting(board_doc, your_move)    the owner's moves: stackshot's whole Your move list (yourmove.py) when there is one, else the board feed (board.py's cache)
  assemble(...)                    (its `motion` is the session's own lines only: a question the owner asks in the chat makes no row) the whole answer: whether a session is set, its name, whether it is live, sleeping or absent and works, the count of kept-back lines, the moves, the motion lines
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
from . import chatturns as CT
from . import config as CFG
from . import itemref as IR
from . import motion as MO
from . import stripsource as SS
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
            out.append({"id": iid, "subject": str(it.get("subject") or ""), "url": str(it.get("url") or ""), **other_board_ref(iid)})
    return out


def other_board_ref(item: str) -> dict:
    """{"ref": item} for an id that names another board of the boards file (`pier#7`), else {}: what the Your move list's rows carry (yourmove.py), so a
    card of another board is read on that board by the page and never as the home board's item of the same number. A home id carries none."""
    ref = IR.parse(item)
    route = IR.boards().route(ref) if ref and ref.board else None
    return {"ref": item} if route and route.board is not None else {}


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


_ID_IN_TEXT = re.compile(r"(?<![\w.#-])([A-Za-z][A-Za-z0-9_-]*)#([a-z]?)([1-9][0-9]{0,8})(?![\w])")


def names_item(text: str, item: str) -> bool:
    """True when `text` already holds the id of `item`: the same board and number (`ops#N` twice), the older `board#N` and a bare number being the
    home board's, so `board#N` in the text and `ops#N` as the item (or the reverse) are one item. Another number or another board is not."""
    mine = IR.parse(item)
    if mine is None or not isinstance(text, str):
        return False
    home = CFG.home_board_name() or "board"
    own = lambda board: home if board in ("", "board") else board
    return any(own(m.group(1).lower()) == own(mine.board) and m.group(2) == mine.letter and int(m.group(3)) == mine.number
               for m in _ID_IN_TEXT.finditer(text))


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
        row["item"] = {"id": item, "url": known[item], **home, **(other_board_ref(item) if isinstance(item, str) else {})}
    elif ref and (route is None or route.board is not None):
        # a reference of another board: its page on its own board, and the page reads it by the reference (never by the number alone); one sala
        # cannot read or link is a plain label
        url = route.page_url() if route else ""
        row["item"] = {"id": item, "url": url, **({"ref": item} if url else {})}
    elif item and B.item_url(web_base, item):
        row["item"] = {"id": item, "url": B.item_url(web_base, item)}
    if isinstance(row.get("item"), dict) and names_item(x.get("text"), item):
        row["item"]["named"] = True   # the text already says which item: the page draws no id label (render only; the stored text is kept)
    return row


def on_it(lines: list[dict], board_doc: dict, your_move: list[dict] | None = None, web_base: str = "") -> list[dict]:
    """The open lines of the second list, each with its item as with_item resolves it (the same sources the first list is drawn from, then the board's
    page address for an item they do not know); a line that names none carries no `item`, and the page draws it as plain text."""
    known = known_items(board_doc, your_move)
    return [with_item(x, known, web_base) for x in lines]


REPLY_WINDOW_FIRST = 2 << 20     # the first look back from the end of a transcript for a reply at or after a time
REPLY_WINDOW_MAX = 32 << 20      # and the most it reads (a ready line whose reply is further back holds nothing)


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
    one still waiting for its Stop hooks does), None when there is none yet. The hold (held_by_ready) takes its
    reply from here. Kept in `cache` while the transcript is unchanged."""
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


def held_by_ready(lines: list[dict], path: Path | None, strict: bool, cache: dict, owner: str = "") -> frozenset:
    """The uuids of the replies the thread keeps out while the line is open: the reply each open ready line is about (ready_hit: the first final reply the
    thread would show at or after the line's time). The session writes a one-line stub there when it marks a line ready (the answer comes on the owner's tap,
    as a reply to the turn the tap sends), and that stub is never part of the chat. A line that is done, dropped or cleared holds nothing; a reply printed
    before the line was marked ready is not this line's and is not held. `strict` is kept for the callers' signature: the thread always needs a stop reason,
    and so does ready_hit.

    Stored-rows mode only: with SALA_WEB_STRIP_SOURCE=facts (config.strip_source) the strip rows are computed and carry no `ready`, so no row is drawn and
    nothing can be tapped; a stored line holds nothing there, and the reply reaches the chat.

    A stated choice: this hold is the CHAT's alone. The raw transcript viewer routes (/api/s/{pid}/transcript, /api/sleeping/{name}/transcript) and search
    text are the full-transcript view and stay unfiltered; the thread and its `?entry=` read (chatthread.entry_answer) honor the hold."""
    out: set[str] = set()
    if path is None or CFG.strip_source() == "facts":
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
    the two it meant cannot be told, so neither is taken). A derived row (`derived`) is not read: there is none now."""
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
             taps: dict[tuple[str, int], bool] | None = None, answers: bool = False, answered_out: list | None = None,
             rendered_dir: Path | None = None, not_reached: list[dict] | None = None) -> dict:
    """The whole answer of GET /api/chat for the configured session `name` (`sess`: its Session, live or sleeping, or None when sala has no such
    session). `cache` (a dict kept by the caller) holds the last read of a transcript, keyed by its size and time, so a poll of an unchanged
    file costs a stat (the strip's counts). `your_move`: the owner's whole Your move list when stackshot's read has one (yourmove.py), else None.
    `group`: stackshot's own name for that group, {"en", "ko"}, when its answer carried one (yourmove.py), else None: the strip's words use it in place of sala's own.
    `motion` in the answer: the lines of `name` alone, the configured chat session (motion.py). `taps`: the turns the owner's taps on ready rows sent
    (the outbox's, outbox.READY_TAP), {(line text, line `at`): whether the turn is still waiting to be read}: a ready row with a waiting turn carries
    `tapped` (the page says "Waiting" on it), and one whose turn the session has read is left out (its line is removed when the turn is read, outbox
    delivery; this covers the moment between, and a removal that failed). `answers`: also leave out the ready rows the chat has answered (`answered`),
    and add their (text, at) to `answered_out` when a list is given (the caller removes those lines for good). `rendered_dir`: sala's state directory, with the delivered
    log (chatrendered.py): a stored line the chat answered is taken off only when the log shows the answer was drawn (chatanswer.py); None: the transcript alone.
    `not_reached`: the boards the feeds could not read, [{"board", "reason"}] (board.not_reached), passed on as `notReached` (only when there is one): the strip says so for each, never leaves a board out unsaid."""
    kept_today, kept_lines, floor, asks = 0, 0, False, ()
    counts = cache.setdefault("counts", {})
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
            from . import chatcausal as CC     # here, not at the top: chatcausal builds on chatkeep, which imports this module
            try:
                st = path.stat()
                stamp = (st.st_size, st.st_mtime_ns, midnight, strict, owner, CFG.chat_causal(), CC.pressed_stamp(rendered_dir) if CFG.chat_causal() else None)
            except OSError:
                stamp = None
            hit = counts.get(str(path))
            if stamp is not None and hit is not None and hit[0] == stamp:
                kept_today, floor, kept_lines, asks = hit[1], hit[2], hit[3], hit[4]
            elif stamp is not None:
                turns, reached = CT.read_turns(path, now_ms, zone, strict)
                draw = CC.draw(path, owner, state_dir=rendered_dir)      # the causal rule's replies (chatcausal.py): a turn drawn by it is no kept line; empty with the switch off
                kept_today, floor = CT.kept_today(turns, owner, midnight, draw=draw), not reached
                kept_lines = CT.kept_today(turns, owner, midnight, with_taken=True, draw=draw)
                if len(counts) > 8:
                    counts.clear()
                asks = asks_of(turns)
                counts[str(path)] = (stamp, kept_today, floor, kept_lines, asks)
    if CFG.strip_source() == "facts":
        # the rows are computed from sala's own facts (stripsource.py), never stored: no sweep, no ready row, no tap. None (any error): the stored lines below
        from . import chatcausal as CC     # (as above: the module imports this one)
        computed = SS.rows(sess, projects_dir, rendered_dir, now_ms / 1000, cache.setdefault("strip", {}), CC._FACTS, CC._LOCK)
        if computed is not None:
            return {"configured": True, "session": name, "name": display, "present": present, "busy": status in ("busy", "waiting"),
                    "keptToday": kept_today, "keptTodayFloor": floor, "keptLines": kept_lines,
                    "waiting": waiting(board_doc, your_move), "group": group,
                    "motion": computed, **({"notReached": list(not_reached)} if not_reached else {})}
    lines = MO.read_lines(motion_dir, name)
    lines = CA.sweep(motion_dir, name, lines, path, status in ("busy", "waiting"), owner, zone, now_ms, cache.setdefault("answered", {}), rendered_dir)   # chatanswer.py
    motion = on_it(lines, board_doc, your_move, web_base)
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
    return {"configured": True, "session": name, "name": display, "present": present, "busy": status in ("busy", "waiting"),
            "keptToday": kept_today, "keptTodayFloor": floor, "keptLines": kept_lines,
            "waiting": waiting(board_doc, your_move), "group": group,
            "motion": motion, **({"notReached": list(not_reached)} if not_reached else {})}
