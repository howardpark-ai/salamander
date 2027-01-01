"""The data behind the chat session's entry and strip (GET /api/chat; web/docs/spec/chat-session.md, *The chat session in sala's own view*).

Pure functions over what the server already reads, so each can be tested alone:

  cards(text, host)   the link cards under a message: a /mockup/<n> link of this site and a claude.ai artifact link (chatkeep.with_cards)
  waiting(board_doc, your_move)    the owner's moves: stackshot's whole Your move list (yourmove.py) when there is one, else the board feed (board.py's cache)
  assemble(...)                    the whole answer: whether a session is set, its name, whether it is live, sleeping or absent and works, the count of kept-back lines,
                                   the moves, and the rows of the "Answer in preparation" panel: the session's open promise records (promiserows.py)

No address is ever fetched from here and no file is read for a card: a /mockup/<n> card has no title (the page says "Canvas <n>"; the address answers a
redirect to the canvas), and an artifact link's title is the link text or nothing (the page says "Claude artifact").
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from . import chatturns as CT
from . import itemref as IR
from . import panelstore as PS
from . import promiserows as PW
from . import promises as PM
from . import stripsource as SS
from . import transcript as TR

CARDS_MAX = 6
TITLE_MAX = 90
# Every repeat of a markdown link is bounded, and a bare address is taken whole (the lookahead) before the rest is
# tried: the match time grows with the text's length, never with its square, whatever a reply holds.
_LINK = re.compile(r"\[([^\]\n]{0,500})\]"
                   r"\(\s{0,100}(<[^>\n]{1,2000}>|[^\s)]{1,2000}(?![^\s)]))[^)\n]{0,300}\)"
                   r"|https?://[^\s<>\"'\]\)]+|(?<![\w/.:-])/mockup/[1-9][0-9]{0,9}\b")
_MOCKUP_PATH = re.compile(r"^/mockup/([1-9][0-9]{0,9})$")
_ARTIFACT = re.compile(r"^https://claude\.ai/(?:code/)?artifact/[A-Za-z0-9_-]{1,80}/?$")

log = logging.getLogger("sala_web")      # apphelpers' own logger by name: this module imports no third-party package (lib/chatdelivered.py loads it)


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
    in the board's own order. Rows are passed through as sent (id, subject, url): nothing here writes, rewrites, re-sorts or caps them.
    A feed row says its `kind` as a Your move row does (yourmove.py), here from `needs`: "decision" when it holds decision (the one case
    in which stackshot sends an `ask`), else "step"."""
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
            row = {"id": iid, "subject": str(it.get("subject") or ""), "url": str(it.get("url") or ""), **IR.other_board_ref(iid)}
            if isinstance(it.get("needs"), list):
                row["kind"] = "decision" if any(str(n).strip().lower() == "decision" for n in it["needs"]) else "step"
            out.append(row)
    return out


def panel(state_dir: Path, name: str, sess, projects_dir: Path, owner: str, now_ms: int, cache: dict, spoken: set | None = None) -> list[dict]:
    """The panel's rows: the open promise records of session `name`, with what the chat store says of each one's reply, and the replies the chat holds back
    (promiserows.compute). A failed read of the store or of the held replies drops no record: its row says less. A sent answer his next message withdrew
    (deliveryqueue.send_states) answers nothing here: its record stays open and its row goes back to working. `spoken`, when given, takes the store ids of
    every reply a row stands for: each record's own, those that keep it, and the held ones."""
    from . import chatcausal as CC, chatstore as CST, chatsuperseded as SUP, deliveryqueue as DQ     # here, not at the top: they build on chatkeep, which imports this module
    mine = [r for _, r in PM.of_session(state_dir, name)]
    records = [r for r in mine if r.get("state") == PM.OPEN]
    removed = [r for r in mine if r.get("why") == PM.REMOVED]
    known = records + removed      # a removed record's kept reply is looked up too: held back, it goes with the row
    answered, earlier, held, topics = {}, {}, [], {}
    if sess is not None:
        held = SS.held(sess, projects_dir, state_dir, now_ms / 1000, cache.setdefault("strip", {}), CC._FACTS, CC._LOCK, owner)
    try:
        # the store is read again only when its file or the set of open records changed: a poll every few seconds does not parse the day's lines each time
        key = (PS.stamp(state_dir, name), SUP.stamp(state_dir), tuple(sorted(r["id"] for r in known)))
        memo = cache.get("promise-answered")      # one slot: the chat session's; a record id names its session, so another's records make another key
        wanted = bool(known) or len(held) > 1      # one held reply and no record: no row it could share a topic with
        if wanted and (memo is None or memo[0] != key):
            got = CST.lines(state_dir, name)
            states = CST.send_states(got, SUP.released_at(state_dir))
            gone = {i for i, s in states.items() if s == DQ.WITHDRAWN}
            found = PM.answered([r for r in got if r["id"] not in gone], known)
            memo = cache["promise-answered"] = (key, {i: lines[-1]["id"] for i, lines in found.items()}, {i: [d["id"] for d in lines[:-1]] for i, lines in found.items()},
                                                DQ.topics(states,
                                                          CST.declared(got, "replaces", "same_topic", "corrects")))
        if wanted:
            answered, earlier, topics = memo[1], memo[2], memo[3]
    except Exception as ex:      # noqa: BLE001
        log.warning("promise panel: replies not read: %s", type(ex).__name__)
    drawn = {}
    if answered and sess is not None:      # where an arrived row's press goes: its answer, or its prompt when the thread does not have that answer
        try:
            from . import promisewatch     # here, as above: it builds on chatkeep
            prompts = {(r.get("asked") or {}).get("id") for r in records if r["id"] in answered} - {None}
            drawn = promisewatch.drawn_ids(state_dir, name, {*answered.values(), *prompts}, sess, projects_dir, owner, cache.setdefault("drawn", {}))
        except Exception as ex:      # noqa: BLE001 - the row then aims at the store line's own id, or the prompt's noted one
            log.warning("promise panel: the arrived rows' places not read: %s", type(ex).__name__)
    if spoken is not None:      # open records only: the answer of a removed one has no row, so the menu counts it with the unread replies
        for i in (r["id"] for r in records):
            spoken.update((i, *earlier.get(i, ()), *([answered[i]] if i in answered else [])))
        spoken.update(i for h in held for i in (h["answer"], *h.get("ids", ())))
    return PW.compute(records, answered, held, removed, drawn, earlier, topics)


def assemble(*, name: str, display: str, owner: str, sess, projects_dir: Path, zone, now_ms: int, board_doc: dict, cache: dict,
             your_move: list[dict] | None = None, group: dict | None = None, rendered_dir: Path | None = None,
             not_reached: list[dict] | None = None, unseen: list[str] | None = None) -> dict:
    """The whole answer of GET /api/chat for the configured session `name` (`sess`: its Session, live or sleeping, or None when sala has no such
    session). `cache` (a dict kept by the caller) holds the last read of a transcript, keyed by its size and time, so a poll of an unchanged
    file costs a stat (the strip's counts). `your_move`: the owner's whole Your move list when stackshot's read has one (yourmove.py), else None.
    `group`: stackshot's own name for that group, {"en", "ko"}, when its answer carried one (yourmove.py), else None: the strip's words use it in place of sala's own.
    `motion` in the answer: the rows of the "Answer in preparation" panel, one view of the session's open promise records and held replies (promiserows.py): nothing
    else makes a row, and nothing here closes a record (promisewatch.py does). `count` is the length of `motion`. `rendered_dir`: sala's state directory, with the records, the
    chat store and the delivered log (chatrendered.py). `not_reached`: the boards the feeds could not read, [{"board", "reason"}] (board.not_reached), passed on as
    `notReached` (only when there is one): the strip says so for each, never leaves a board out unsaid. `unseen`: the store ids of the replies newer than the read marker
    (unread.ReadState.unseen_ids), when known; `unreadLoose` is how many of them no row stands for, so the menu counts each answer once."""
    kept_today, kept_lines, floor = 0, 0, False
    counts = cache.setdefault("counts", {})
    present = "absent"
    status = ""
    from . import chatcausal as CC     # here, not at the top: chatcausal builds on chatkeep, which imports this module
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
                kept_today, floor, kept_lines = hit[1], hit[2], hit[3]
            elif stamp is not None:
                turns, reached = CT.read_turns(path, now_ms, zone, strict)
                draw = CC.draw(path, owner, state_dir=rendered_dir)      # the causal rule's replies (chatcausal.py): a turn drawn by it is no kept line
                kept_today, floor = CT.kept_today(turns, owner, midnight, draw=draw), not reached
                kept_lines = CT.kept_today(turns, owner, midnight, with_taken=True, draw=draw)
                if len(counts) > 8:
                    counts.clear()
                counts[str(path)] = (stamp, kept_today, floor, kept_lines)
    spoken: set = set()
    computed = panel(rendered_dir, name, sess, projects_dir, owner, now_ms, cache, spoken) if rendered_dir is not None else []
    loose = None if unseen is None else min(TR.REPLY_COUNT_MAX, sum(i not in spoken for i in unseen))
    return {"configured": True, "session": name, "name": display, "present": present, "busy": status in ("busy", "waiting"),
            "keptToday": kept_today, "keptTodayFloor": floor, "keptLines": kept_lines,
            "waiting": waiting(board_doc, your_move), "group": group,
            "motion": computed, "count": len(computed), **({"notReached": list(not_reached)} if not_reached else {}),
            **({"unreadLoose": loose} if loose is not None else {})}
