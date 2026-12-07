"""A stored "On it" line that the chat has answered goes by itself (GET /api/chat, chatpage.assemble).

A stored line (motion.py, `sala motion add`) only left when its session ran `done`, `drop` or `clear`. A session that asked a
peer and then answered in the chat, in a turn the peer's reply started, often forgot the `done`, and the row stayed for hours; a line added with `--item`
stayed the same way (an item line waits for its session's own `done`, and a `done` of the chat session once put it on the owner's "my turn" list).

THE RULE (the narrowest one that ties a visible reply to a line by what the line itself says; no model, no guess at meaning). A line goes when

  - it is OPEN: not done and not marked ready (a ready row waits for the owner's tap); a board item on the line does not matter;
  - its text ENDS in a parenthesis that holds a session name and nothing else, "... (peer-b)": the peer the question went to;
  - a turn that a message FROM THAT PEER started (Turn.src kind "session", that name; never a turn the owner took over, a task's notice or another
    session's message) has a VISIBLE reply at or after the line's `at`: its last reply, and it opens with the owner's mark and says more than the mark
    (chatturns.kept_today's rule for a turn something else started: the same reply the chat thread draws). A turn still working, one whose last reply
    is not marked, or one from before the line, does not clear it.

THE LOG DECIDES. "The chat" is what was rendered on the owner's screen (chatrendered.py, the delivered log), never what the transcript holds. So the
reply above must itself be in the delivered log for the session, as an `assistant` message of that reply's id: a reply the page never drew (the tab was
shut, hidden or scrolled away) clears nothing, and the line stays. Where the log cannot speak, the rule above stands alone, as before: no log at all, or a
line older than the log's oldest entry (the log began at 01:24 KST on Dec 5th 2026, and a line from before it was never in a position to be reported).

An unrelated reply (another session's turn, a turn the owner started, a peer's turn whose last reply is hidden) clears nothing: the line stays until its
session marks it done. The removal is motion.drop_answered (the CLI's lock, the same write as `confirm`), and leaves one `answered` line in motion.log.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import chatrendered as RN
from . import chatturns as CT
from . import motion as MO

PEER_RE = re.compile(r"\(([A-Za-z0-9][A-Za-z0-9._-]{0,63})\)$")


def asked_peer(row: dict) -> str | None:
    """The session an open stored line says its question went to (its trailing "(name)"), else None: a done or ready line never has one (a line with a
    board item does, as one with none)."""
    if "done" in row or "ready" in row:
        return None
    m = PEER_RE.search(row["text"].rstrip())
    return m.group(1) if m else None


def visible_reply(turn: CT.Turn, mark: re.Pattern) -> dict | None:
    """The turn's last reply, when the chat shows it (it opens with the owner's mark and says more) and it has a time, else None."""
    if turn.open:
        return None
    last = next((r for r in reversed(turn.replies) if r["text"]), None)
    said = CT.unlabeled(last["text"]) if last is not None else ""
    if last is None or last["ts"] is None or not mark.match(said) or not mark.sub("", said, count=1).strip():
        return None
    return last


def visible_reply_ts(turn: CT.Turn, mark: re.Pattern) -> int | None:
    """When the turn's last reply was written (epoch ms), when the chat shows it (visible_reply), else None."""
    last = visible_reply(turn, mark)
    return None if last is None else last["ts"]


def answered(rows: list[dict], turns: list[CT.Turn], owner: str, shown: RN.Shown | None = None) -> list[dict]:
    """The open lines among `rows` (read_lines' dicts) that the chat has answered, by the rule above. With `shown` (the delivered log), a reply must
    also be in it, by its id, for a line the log can speak for (Shown.knows); `shown` None, or a line from before the log, keeps the transcript alone."""
    mark = CT._mark_re(owner)
    out = []
    for r in rows:
        peer = asked_peer(r)
        if peer is None:
            continue
        for t in turns:
            if t.by != "other" or t.task or not t.src or t.src.get("kind") != "session" or t.src.get("name") != peer:
                continue
            rep = visible_reply(t, mark)
            if rep is None or rep["ts"] < r["at"] * 1000:
                continue
            if shown is not None and shown.knows(r["at"]) and rep.get("uuid") not in shown.ids:
                continue   # the transcript has the reply, the owner's screen never showed it: the line stays
            out.append(r)
            break
    return out


def sweep(root: Path, session: str, rows: list[dict], path: Path | None, strict: bool, owner: str, zone: object, now_ms: int, cache: dict,
          rendered: Path | None = None) -> list[dict]:
    """`rows` without the lines the chat has answered, which are taken off the file too. Reads the transcript only when an open line names a peer; a
    transcript or a file that cannot be read leaves every line in place. `rendered`: sala's state directory, where the delivered log is (None: no log,
    the transcript alone decides)."""
    if path is None or not any(asked_peer(r) for r in rows):
        return rows
    try:
        st = path.stat()
        stamp = (st.st_size, st.st_mtime_ns, strict)
    except OSError:
        return rows
    hit = cache.get(str(path))
    if hit is not None and hit[0] == stamp:
        turns = hit[1]
    else:
        turns, _ = CT.read_turns(path, now_ms, zone, strict)
        if len(cache) > 8:
            cache.clear()
        cache[str(path)] = (stamp, turns)
    gone = answered(rows, turns, owner, RN.shown(rendered, session, cache.setdefault("shown", {})) if rendered is not None else None)
    for r in gone:
        try:
            MO.drop_answered(root, session, r["text"], r["at"])
        except OSError:
            return rows
    return [r for r in rows if not any(r is g for g in gone)]
