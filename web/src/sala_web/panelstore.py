"""The panel's lines drawn by the same rule as the screen's (stage P2f): the chat store decides which messages and replies the chat draws (chatview.py), and the
strip's facts (stripfacts.py, read from the transcript) are corrected to say the same.

The panel's ROWS still come from the request ledger and the transcript's work (a launch, its end): the store holds neither. What the store changes is the
`messages` and `replies` facts, the lines the panel's gate (deliveryqueue.decide, through stripproject) reads as "what the chat shows":
  - a transcript reply the store holds as a line the screen does not draw (a reply to sessions only, a refused or voided one, a stub of a turn the owner did
    not start: chatview._lines) becomes `void`, so it is nobody's answer and no row waits for it;
  - a store line the screen draws and the transcript has no copy of (a relayed answer, a line the reconcile job recovered, a web message not delivered yet)
    is added, under its own id (the id the screen draws it under) and as the turn of its own, so the gate knows the chat's last message is that one.
The match of a transcript line to a store line is chatview._match, the screen's own. SALA_CHAT_FROM=transcript leaves the facts as they were read. Nothing is
written. The facts passed in are never changed: the lists and the dicts of a changed line are new.
"""

from __future__ import annotations

import functools
from pathlib import Path

from . import transcript as TR


def active() -> bool:
    """False behind SALA_CHAT_FROM=transcript (the old path: the facts as the transcript gave them)."""
    from . import chatview as CV      # here, not at the top: chatview builds on the chat page, which imports stripsource
    return not CV.from_transcript()


def stamp(root: Path | None, session: str | None):
    """What the memo of the strip's rows keys on for the store: (size, time) of the session's live file, None when there is none or no store is asked for."""
    if root is None or not session:
        return None
    from . import chatstore as CS
    try:
        st = (CS._dir(Path(root)) / f"{CS._stem(session)}.jsonl").stat()
    except (OSError, ValueError):
        return None
    return (st.st_size, st.st_mtime_ns)


def lines_of(root: Path, session: str, cache: dict) -> list:
    """The screen's reading of the store's lines (chatview._lines), kept in `cache` while the file is unchanged."""
    from . import chatstore as CS
    from . import chatturns as CT
    from . import chatview as CV
    key = (str(root), session, stamp(root, session))
    hit = cache.get("lines")
    if hit is not None and hit[0] == key:
        return hit[1]
    out = CV._lines(CS.lines(Path(root), session), CT._mark_re(""))
    cache["lines"] = (key, out)
    return out


@functools.lru_cache(maxsize=16384)
def _words(role: str, text: str) -> str:
    from . import chatstore as CS
    if role == "user":
        text = TR.PASTED_RE.sub("", TR.REMINDER_RE.sub("", text)).strip()
    return CS._norm(text)


def _pair(lines: list, ts: list[float], texts: list[str]) -> dict[int, object]:
    """{index of a transcript line: the store line it is the copy of} for lines of ONE role: chatview._match's rule (the unused one with the same words, or one
    inside the other, nearest in time and within MATCH_MS, a store line taking its turn in order), found by the words first so that a day of lines costs one
    look-up each and not a pass over the window; a store line with no line of the same words falls back to the rule's own scan."""
    import bisect
    from . import chatview as CV
    by_words: dict[str, list[int]] = {}
    for i in sorted(range(len(texts)), key=lambda i: (ts[i], i)):
        by_words.setdefault(texts[i], []).append(i)
    stamps = {w: [ts[i] for i in ix] for w, ix in by_words.items()}
    order = sorted(range(len(texts)), key=lambda i: (ts[i], i))
    all_ts = [ts[i] for i in order]
    out: dict[int, object] = {}
    for ln in lines:
        if not ln.words:
            continue
        best, gap = None, 0.0
        ix = by_words.get(ln.words, ())
        keys = stamps.get(ln.words, ())
        for k in range(bisect.bisect_left(keys, ln.ts - CV.MATCH_MS), bisect.bisect_right(keys, ln.ts + CV.MATCH_MS)):
            i = ix[k]
            if i not in out:
                d = abs(ts[i] - ln.ts)
                if best is None or d < gap or (d == gap and i < best):
                    best, gap = i, d
        if best is None:
            for k in range(bisect.bisect_left(all_ts, ln.ts - CV.MATCH_MS), bisect.bisect_right(all_ts, ln.ts + CV.MATCH_MS)):
                i = order[k]
                if i in out or not CV._same_words(texts[i], ln.words):
                    continue
                d = abs(ts[i] - ln.ts)
                if best is None or d < gap or (d == gap and i < best):
                    best, gap = i, d
        if best is not None:
            out[best] = ln
    return out


def apply(facts: dict, lines: list, since: float) -> dict:
    """`facts` (stripfacts.read_facts, with its `messages` and `replies`) corrected by the store's lines as the module text says (`lines`: lines_of). `since`: epoch
    seconds, the start of the time the facts cover; a store line older than that (less the screen's own slack) is left out of the match."""
    from . import chatturns as CT
    from . import chatview as CV
    lo = (since - CV.SLACK_S) * 1000
    lines = [ln for ln in lines if ln.ts >= lo]
    if not lines:
        return facts
    replies = list(facts.get("replies", []))      # a line that changes is replaced by a copy: the facts' own dicts are the cache's
    messages = list(facts.get("messages", []))
    asst = [ln for ln in lines if ln.role == "assistant"]
    owner = [ln for ln in lines if ln.role == "user"]
    got_r = _pair(asst, [r["ts"] * 1000 for r in replies], [_words("assistant", r.get("text") or "") for r in replies])
    got_m = _pair(owner, [m["ts"] * 1000 for m in messages], [_words("user", m.get("text") or "") for m in messages])
    held = {id(ln) for ln in got_r.values()} | {id(ln) for ln in got_m.values()}
    for i, ln in got_r.items():
        if not ln.shown:
            replies[i] = {**{k: v for k, v in replies[i].items() if k != "text"}, "void": True}
    twin: list = []      # the shown owner's lines the transcript has no copy of, so far: two of the same words within DUP_MS are one message the store wrote twice (the longer is kept)
    for ln in lines:
        if id(ln) in held or not ln.shown or not ln.words:
            continue
        if ln.role == "assistant":
            replies.append({"uuid": ln.r["id"], "ts": ln.ts / 1000, "turn": ln.r["id"], "text": ln.words})
        elif not CT.is_click(ln.words):      # a click on a ready row is no message of his (chatturns.is_click)
            near = next((x for x in reversed(twin) if ln.ts - x.ts <= CV.DUP_MS and CV._same_words(x.words, ln.words)), None)
            if near is not None and len(near.words) >= len(ln.words):
                continue
            if near is not None:
                messages[:] = [m for m in messages if m.get("id") != near.r["id"]]
            twin.append(ln)
            messages.append({"id": ln.r["id"], "ts": ln.ts / 1000, "text": ln.words, "turn": ln.r["id"]})
    return {**facts, "messages": messages, "replies": replies}
