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
import threading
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


def _by_after(rows: list[dict], by: str) -> str:
    """Who started the turn the next reply answers once `rows` are read (chatview._lines' `by`), starting from `by`."""
    for r in reversed(rows):
        if r.get("kind") == "text" and isinstance(r.get("id"), str):
            if r["from"] == "other":
                return "other"
            if r["from"] == "user":
                return "human"
    return by


def _rows_of(data: bytes) -> list[dict]:
    """The rows of bytes of the store's file, as chatstore._raw reads them."""
    from . import chatstore as CS
    return [r for raw in data.split(b"\n") if raw.strip() and (r := CS._parse(raw)) is not None and isinstance(r.get("id"), str)]


def _whole(root: Path, session: str, path: Path) -> tuple[list, dict | None]:
    """The whole file, read by chatstore.lines. What a later read continues from is kept only when the file did not change while it was read and ends a line."""
    from . import chatstore as CS
    from . import chatturns as CT
    from . import chatview as CV
    try:
        before = path.stat()
    except OSError:
        before = None
    rows = CS.lines(Path(root), session)
    out = CV._lines(rows, CT._mark_re(""))
    if before is None or before.st_size == 0:
        return out, None
    try:
        after = path.stat()
        with open(path, "rb") as f:
            f.seek(before.st_size - 1)
            end = f.read(1)
    except OSError:
        return out, None
    if (after.st_size, after.st_ino) != (before.st_size, before.st_ino) or end != b"\n":
        return out, None
    return out, {"ino": before.st_ino, "size": before.st_size, "lines": out, "by": _by_after(rows, "human")}


def _read_lines(root: Path, session: str, tail: dict | None) -> tuple[list, dict | None]:
    """(the screen's reading of the store's lines, what a later read continues from). The store's file only grows, so when the file is the one `tail` was
    taken from and has grown by whole lines of text, only those new lines are read and the lines before them are the very objects they were (the match below
    keeps its work on that). A void line among the new ones, a half line at the end, a file that shrank or is another one: the whole file is read."""
    from . import chatstore as CS
    from . import chatturns as CT
    from . import chatview as CV
    path = CS._dir(Path(root)) / f"{CS._stem(session)}.jsonl"
    if tail is None:
        return _whole(root, session, path)
    try:
        st = path.stat()
        if st.st_ino != tail["ino"] or st.st_size < tail["size"]:
            return _whole(root, session, path)
        with open(path, "rb") as f:
            f.seek(tail["size"])
            data = f.read()
    except OSError:
        return _whole(root, session, path)
    if not data:
        return tail["lines"], tail
    rows = _rows_of(data)
    if not data.endswith(b"\n") or any(r.get("kind") == "void" for r in rows):
        return _whole(root, session, path)
    folded = CS._fold(rows)
    out = tail["lines"] + CV._lines(folded, CT._mark_re(""), tail["by"])
    return out, {"ino": st.st_ino, "size": tail["size"] + len(data), "lines": out, "by": _by_after(folded, tail["by"])}


def lines_of(root: Path, session: str, cache: dict) -> list:
    """The screen's reading of the store's lines (chatview._lines), kept in `cache` while the file is unchanged, and grown by the new lines of the file when it
    only grew (a busy turn writes to the store and the transcript at once, and a read must not parse the whole day again for it)."""
    key = (str(root), session, stamp(root, session))
    hit = cache.get("lines")
    if hit is not None and hit[0] == key:
        return hit[1]
    prev = cache.get("lines-tail")
    out, tail = _read_lines(root, session, prev[1] if prev is not None and prev[0] == key[:2] else None)
    cache["lines"] = (key, out)
    cache["lines-tail"] = ((key[0], key[1]), tail)
    return out


@functools.lru_cache(maxsize=16384)
def _words(role: str, text: str) -> str:
    from . import chatstore as CS
    if role == "user":
        text = TR.PASTED_RE.sub("", TR.REMINDER_RE.sub("", text)).strip()
    return CS._norm(text)


class _Pairing:
    """{index of a transcript line: the store line it is the copy of} for lines of ONE role: chatview._match's rule (the unused one with the same words, or one
    inside the other, nearest in time and within MATCH_MS, a store line taking its turn in order), found by the words first so that a day of lines costs one
    look-up each and not a pass over the window; a store line with no line of the same words falls back to the rule's own scan.

    It keeps its work from one call to the next. A busy turn grows the transcript on each request and the store now and then, and the matching of the lines
    the growth cannot reach is what it was: a call with the earlier lines and the earlier transcript lines as its prefix redoes the store lines from the first
    one an added transcript line can reach (the same words within MATCH_MS, or, for a line that took no copy of its own words, the words inside one another)
    and the lines added; any other call starts again. The answer is what a call that starts again gives."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self._reset()

    def _reset(self) -> None:
        self.lines: list = []
        self.ts: list[float] = []
        self.texts: list[str] = []
        self.by_words: dict[str, list[int]] = {}      # words -> indexes of the transcript lines with them, by (time, index)
        self.stamps: dict[str, list[float]] = {}      # words -> their times, the same order
        self.order: list[int] = []                    # every transcript line, by (time, index)
        self.all_ts: list[float] = []
        self.assign: list[int | None] = []            # per store line: the transcript line it took
        self.fb: list[int] = []                       # the store lines that found no unused copy of their own words (they scan for words inside one another)
        self.line_words: dict[str, list[int]] = {}    # words -> indexes of the store lines with them
        self.out: dict[int, object] = {}

    def _first_reached(self, ts_x: float, words_x: str, end: int) -> int:
        """The first store line below `end` the transcript line (ts_x, words_x) could be the copy of, else `end`."""
        from . import chatview as CV
        m = CV.MATCH_MS
        for j in self.line_words.get(words_x, ()):
            if j >= end:
                break
            if self.lines[j].ts - m <= ts_x <= self.lines[j].ts + m:
                end = j
                break
        for j in self.fb:
            if j >= end:
                break
            ln = self.lines[j]
            if ln.ts - m <= ts_x <= ln.ts + m and CV._same_words(words_x, ln.words):
                return j
        return end

    def run(self, lines: list, ts: list[float], texts: list[str]) -> dict[int, object]:
        import bisect
        from . import chatview as CV
        with self.lock:
            nl, nt = len(self.lines), len(self.ts)
            if not (len(lines) >= nl and len(ts) >= nt and lines[:nl] == self.lines and ts[:nt] == self.ts and texts[:nt] == self.texts):
                self._reset()
                nl = nt = 0
            first = nl
            for i in range(nt, len(ts)):
                if first:
                    first = self._first_reached(ts[i], texts[i], first)
            for j in range(first, nl):      # what the store lines from `first` on took is taken back, to be found again
                if self.assign[j] is not None:
                    del self.out[self.assign[j]]
                w = self.lines[j].words
                if w:
                    lst = self.line_words[w]
                    while lst and lst[-1] >= first:
                        lst.pop()
            del self.assign[first:]
            self.fb = self.fb[:bisect.bisect_left(self.fb, first)]
            for i in range(nt, len(ts)):
                at = bisect.bisect_right(self.all_ts, ts[i])
                self.all_ts.insert(at, ts[i])
                self.order.insert(at, i)
                ix, keys = self.by_words.setdefault(texts[i], []), self.stamps.setdefault(texts[i], [])
                at = bisect.bisect_right(keys, ts[i])
                keys.insert(at, ts[i])
                ix.insert(at, i)
            self.lines, self.ts, self.texts = lines, ts, texts
            out, by_words, stamps, order, all_ts = self.out, self.by_words, self.stamps, self.order, self.all_ts
            for j in range(first, len(lines)):
                ln = lines[j]
                best, gap = None, 0.0
                if ln.words:
                    ix = by_words.get(ln.words, ())
                    keys = stamps.get(ln.words, ())
                    for k in range(bisect.bisect_left(keys, ln.ts - CV.MATCH_MS), bisect.bisect_right(keys, ln.ts + CV.MATCH_MS)):
                        i = ix[k]
                        if i not in out:
                            d = abs(ts[i] - ln.ts)
                            if best is None or d < gap or (d == gap and i < best):
                                best, gap = i, d
                    if best is None:
                        self.fb.append(j)
                        for k in range(bisect.bisect_left(all_ts, ln.ts - CV.MATCH_MS), bisect.bisect_right(all_ts, ln.ts + CV.MATCH_MS)):
                            i = order[k]
                            if i in out or not CV._same_words(texts[i], ln.words):
                                continue
                            d = abs(ts[i] - ln.ts)
                            if best is None or d < gap or (d == gap and i < best):
                                best, gap = i, d
                    if best is not None:
                        out[best] = ln
                    self.line_words.setdefault(ln.words, []).append(j)
                self.assign.append(best)
            return dict(out)


def _pair(lines: list, ts: list[float], texts: list[str]) -> dict[int, object]:
    """The match of one call alone (_Pairing, from nothing)."""
    return _Pairing().run(lines, ts, texts)


def apply(facts: dict, lines: list, since: float, memo: dict | None = None) -> dict:
    """`facts` (stripfacts.read_facts, with its `messages` and `replies`) corrected by the store's lines as the module text says (`lines`: lines_of). `since`: epoch
    seconds, the start of the time the facts cover; a store line older than that (less the screen's own slack) is left out of the match. `memo`: a dict the caller
    keeps between calls, which holds what the match found, so that a call with a little more transcript or store than the last redoes a little (_Pairing)."""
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
    pairs = memo.setdefault("pairing", {}) if memo is not None else {}
    got_r = pairs.setdefault("assistant", _Pairing()).run(asst, [r["ts"] * 1000 for r in replies], [_words("assistant", r.get("text") or "") for r in replies])
    got_m = pairs.setdefault("user", _Pairing()).run(owner, [m["ts"] * 1000 for m in messages], [_words("user", m.get("text") or "") for m in messages])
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
