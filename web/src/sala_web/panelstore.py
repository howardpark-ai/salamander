"""The panel's lines drawn by the same rule as the screen's (stage P2f): the chat store decides which messages and replies the chat draws (chatview.py), and the
strip's facts (stripfacts.py, read from the transcript) are corrected to say the same.

The strip's rows come from the transcript's work (a launch, its end), which the store does not hold. What the store changes is the
`messages` and `replies` facts, the lines the panel's gate (deliveryqueue.decide, through stripproject) reads as "what the chat shows":
  - a transcript reply the store holds as a line the screen does not draw (a reply to sessions only, a refused or voided one, a stub of a turn the owner did
    not start: chatview._lines) becomes `void`, so it is nobody's answer and no row waits for it (but the chat session's unshown final reply keeps its row
    waiting: _ask);
  - a store line the screen draws and the transcript has no copy of (a relayed answer, a line the reconcile job recovered, a web message not delivered yet)
    is added, under its own id (the id the screen draws it under) and as the turn of its own, so the gate knows the chat's last message is that one.
The match of a transcript line to a store line is chatview._match, the screen's own. SALA_CHAT_FROM=transcript leaves the facts as they were read. Nothing is
written. The facts passed in are never changed: the lists and the dicts of a changed line are new.
"""

from __future__ import annotations

import itertools
import json
import operator
import re
import threading
from pathlib import Path
from types import SimpleNamespace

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
        st = CS.live_path(Path(root), session).stat()
    except (OSError, ValueError):
        return None
    return (st.st_size, st.st_mtime_ns)


SLOTS = 64      # the sessions (store and transcript pairs) whose store work a caller's cache keeps at once
_SLOTS_LOCK = threading.Lock()      # the slots of every cache: taking one, making one and dropping the oldest are one step


def slot(cache: dict, root: Path | None, session: str, path: str) -> dict:
    """The part of the caller's `cache` that holds the store work of ONE (store, session, transcript) alone: the screen's reading of the store's lines, what it
    continues from and the pairing (lines_of, apply). A poll that goes round many sessions finds each one's work where it left it; a cache that held one set
    would have each session throw out the one before it and read the whole store again. The least recently used set is dropped past SLOTS.
    The slot's "lock" is held by whoever works on it (lines_of and apply read and replace what it keeps in several steps): the page's requests run in a
    threadpool on one cache, and two of the same session must not interleave. A slot dropped while a request works on it is that request's alone till it ends."""
    with _SLOTS_LOCK:
        slots = cache.setdefault("store-slots", {})
        key = (str(root), session, path)
        got = slots.pop(key, None)
        if got is None:
            got = {"lock": threading.Lock()}
            while len(slots) >= SLOTS:
                del slots[next(iter(slots))]
        slots[key] = got
        return got


_DECODER = json.JSONDecoder()      # the decoder json.loads uses (no hooks)
_SPACE = re.compile(r"[ \t\n\r]*")      # the space json.loads lets a document end with (json.decoder.WHITESPACE)


def _rows_of(data: bytes) -> list[dict]:
    """The rows of bytes of the store's file, as chatstore._raw reads them: each line by chatstore._parse, and those that are a dict with a string id.
    The bytes are decoded once, and a line that opens with "{" (every line the store writes does) is scanned where it stands in the text by the scanner
    json.loads runs: it is a row when the scan ends inside the line with only space after it. That is _parse's answer: the text is the same (a newline byte is
    never part of a character, so one decode of the file and a decode of each line put the same text between the newlines), and a scan that ends inside the
    line read nothing past it. Any other line is _parse's own. A day's file is thousands of short lines, and a decode, a copy and json.loads' own steps for
    each were a sixth of reading it."""
    from . import chatstore as CS
    text = data.decode("utf-8", "replace")
    scan, space, find = _DECODER.scan_once, _SPACE.match, text.find
    out = []
    at, n = 0, len(text)
    while at < n:
        end = find("\n", at)
        if end < 0:
            end = n
        if text.startswith("{", at):
            try:
                d, stop = scan(text, at)
            except (ValueError, StopIteration):      # a line json.loads cannot read (raw_decode turns StopIteration into a ValueError)
                d = None
            else:
                if stop != end and (stop > end or space(text, stop, end).end() != end):      # the document runs past the line, or more than space follows it
                    d = None
        else:
            d = CS._parse(text[at:end].encode()) if end > at else None      # the line's own bytes decode to this text, so _parse reads it as it read them
        if type(d) is dict and isinstance(d.get("id"), str):
            out.append(d)
        at = end + 1
    return out


class _Row(SimpleNamespace):
    """One line of _Lines as the screen's reading of it (chatview._Line) looks to a reader: r (the id alone), role, shown, words, ts, sent, code, ask, void."""


class _Lines:
    """The screen's reading of the store's lines (chatview._lines) kept as columns of plain values: one tuple each of id, time, role, drawn or not, and words. What a
    session keeps between reads is then a few tuples and not an object a line, so a poll that goes round many sessions does not fill the process with tens of
    thousands of objects the collector walks on every pass (that walk, and not the match, was what made a round of 24 sessions slower than the transcript alone).
    Tuples and not lists: the collector stops tracking a tuple of plain values once it has seen it, and walks every item of a list on each full pass.
    Iterating or indexing gives a row for each line looked at; the panel's own match reads the columns."""
    __slots__ = ("ids", "ts", "words", "role", "shown", "peer", "sent", "code", "ask", "void", "folds", "merged", "own")

    def __init__(self, ids=(), ts=(), words=(), role=(), shown=(), peer=(), sent=(), code=(), ask=(), void=(),
                 folds=(), merged=(), own=()) -> None:
        """`peer`: per line, the body of a reply a hold may keep out of the chat (chatview.peer_candidate), else "" (all "" when not given). `sent`: per line,
        whether `sala chat send` wrote it (all False when not given). `code`: per line, what it is to the send queue (chatstore.chat_code; all "" when not given).
        `ask`: per line, what it is to a waiting row (_ask; all "" when not given).
        `void`: per line, whether it is a reply with nothing to read (chatview._nothing_to_read; all False when not given).
        `folds`, `merged`: per line, the ids of the drafts it took in (chatstore.taken_in; all () when not given).
        `own`: per line that opens with what it corrects, the words without that line (chatstore.own_body), else ""
        (all "" when not given)."""
        self.ids, self.ts, self.words, self.role, self.shown = tuple(ids), tuple(ts), tuple(words), tuple(role), tuple(shown)
        self.peer = tuple(peer) if peer else ("",) * len(self.ids)
        self.sent = tuple(sent) if sent else (False,) * len(self.ids)
        self.code = tuple(code) if code else ("",) * len(self.ids)
        self.ask = tuple(ask) if ask else ("",) * len(self.ids)
        self.void = tuple(void) if void else (False,) * len(self.ids)
        self.folds = tuple(folds) if folds else ((),) * len(self.ids)
        self.merged = tuple(merged) if merged else ((),) * len(self.ids)
        self.own = tuple(own) if own else ("",) * len(self.ids)

    @classmethod
    def of(cls, lines) -> "_Lines":
        from . import chatstore as CS
        from . import chatturns as CT
        from . import chatview as CV
        mark = CT._mark_re("")
        own = [ln.own if isinstance(ln, _Row)
               else CV._line_words(ln.role, CS.own_body(ln.r), mark) if ln.r.get("correction") else "" for ln in lines]
        return cls([ln.r["id"] for ln in lines], [ln.ts for ln in lines], [ln.words for ln in lines], [ln.role for ln in lines], [ln.shown for ln in lines],
                   [_candidate(ln.r, ln.peer, ln.shown) for ln in lines], [ln.sent for ln in lines], [CS.chat_code(ln.r) for ln in lines], [_ask(ln.r) for ln in lines],
                   [CV._nothing_to_read(ln.role, ln.r["body"]) for ln in lines],
                   [CS.ids_of(ln.r, "folds") for ln in lines],
                   [CS.ids_of(ln.r, "merged") for ln in lines], own)

    def __add__(self, lines) -> "_Lines":
        more = lines if isinstance(lines, _Lines) else _Lines.of(lines)
        return _Lines(self.ids + more.ids, self.ts + more.ts, self.words + more.words, self.role + more.role,
                      self.shown + more.shown, self.peer + more.peer,
                      self.sent + more.sent, self.code + more.code, self.ask + more.ask, self.void + more.void,
                      self.folds + more.folds,
                      self.merged + more.merged, self.own + more.own)

    def __len__(self) -> int:
        return len(self.ids)

    def _row(self, k: int) -> _Row:
        return _Row(r={"id": self.ids[k]}, ts=self.ts[k], words=self.words[k], role=self.role[k], shown=self.shown[k], peer=self.peer[k], sent=self.sent[k], code=self.code[k],
                    ask=self.ask[k], void=self.void[k], folds=self.folds[k], merged=self.merged[k], own=self.own[k])

    def __getitem__(self, k):
        if isinstance(k, slice):
            return [self._row(i) for i in range(*k.indices(len(self)))]
        return self._row(k if k >= 0 else k + len(self))

    def __iter__(self):
        return (self._row(k) for k in range(len(self)))


def _ask(r: dict) -> str:
    """What the stored line `r` (folded) is to a waiting row (stripproject): "waits" for the chat session's final reply that the chat never showed (`unsent`, and
    neither refused nor marked for the sessions only): it answers nothing; "answers" for a sent answer or urgent message that is not interim; else ""."""
    if r.get("status") != "ok":
        return ""
    if r.get("unsent"):
        return "" if r.get("aside") else "waits"
    final = r.get("src") == "send" and r.get("send") in ("answer", "urgent") and r.get("label") != "pre-answer" and r.get("to") == "user"
    return "answers" if final else ""


def _candidate(r: dict, peer: bool, shown: bool) -> str:
    """`chatview.peer_candidate` as a column entry: the body, or "" for a line that is not a candidate."""
    from . import chatview as CV
    return CV.peer_candidate(r, peer, shown) or ""


def _cols(rows: list[dict], mark, by: str) -> tuple[_Lines, str]:
    """(the screen's reading of `rows`, who started the turn the next reply answers once they are read): `chatview._lines(chatstore._fold(rows), mark,
    by)` as columns, and the `by` _lines ends with, in one pass and with no object a line. `rows`: as chatstore._raw reads them (each with a string id),
    handed over: they are folded where they are. The rules are those functions' own, step for step (the fold's, chatview.void_ids', chatview._Line's, whose
    words this asks for), and a line either of them cannot read fails here too; a test holds the two equal on every kind of line. The first read of a session's
    store is thousands of lines and the slowest request the panel answers; three passes over them and an object a line were a tenth of that read."""
    from . import chatkeep as CK
    from . import chatstore as CS
    from . import chatview as CV
    voided = {d.get("ref") for d in rows if d.get("kind") == "void"}
    delivered, is_void, words_of, code_of = CS.looks_delivered, CK.is_void, CV._line_words, CS.chat_code
    ids: list[str] = []
    ts: list[int] = []
    words: list[str] = []
    role: list[str] = []
    shown: list[bool] = []
    peer: list[str] = []
    sent: list[bool] = []
    code: list[str] = []
    ask: list[str] = []
    void: list[bool] = []
    folds: list[tuple] = []
    merged: list[tuple] = []
    own: list[str] = []
    hidden: set[str] = set()      # void_ids: the replies of a turn the owner did not start that have nothing to read
    for d in rows:
        kind = d.get("kind")      # the fold: control lines out, the defaults set, a voided line refused, a delivered message another's
        if kind == "void" or kind == "claim" or kind == "turn_end":
            continue
        if not ("status" in d and "src" in d and "body" in d and "from" in d and "to" in d):
            d.setdefault("status", "ok")
            d.setdefault("src", "")
            d.setdefault("body", "")
            d.setdefault("from", "")
            d.setdefault("to", "")
        if d["id"] in voided:
            d["status"] = "refused"
        frm, body = d["from"], d["body"]
        if frm == "user" and d["src"] == "hook-prompt" and kind == "text" and isinstance(body, str) and delivered(body):
            d["from"] = frm = "other"
        if kind != "text":      # the screen's reading: text lines alone, and another's message is no line of the thread but says who starts the next turn
            continue
        if frm == "other":
            by = "other"
            continue
        if frm == "user":
            by = "human"
            who, drawn, nothing = "user", d["status"] == "ok", False
        else:
            who, drawn = "assistant", d["status"] == "ok" and d["to"] == "user"
            nothing = isinstance(body, str) and is_void(body, "other")
            if drawn and d["src"] != "send" and by != "human" and nothing:
                hidden.add(d["id"])
        seq, at = d.get("seq"), d.get("ts")
        if seq and type(seq) is not int:
            int(seq)      # _Line reads the number: a line whose number cannot be read fails as it fails there
        ids.append(d["id"])
        ts.append(at if type(at) is int else int(at or 0))
        words.append(words_of(who, body, mark))
        role.append(who)
        shown.append(drawn)
        sent.append(d["src"] == "send")
        void.append(nothing)
        code.append(code_of(d))
        ask.append(_ask(d))
        folds.append(CS.ids_of(d, "folds"))
        merged.append(CS.ids_of(d, "merged"))
        own.append(words_of(who, CS.own_body(d), mark) if d.get("correction") else "")
        peer.append(body if by == "other" and who == "assistant" and drawn and d["to"] == "user" and d["src"] != "send" and not d.get("recovered") and type(body) is str
                    else "")
    if hidden:      # by id, as _lines hides them: every line of a hidden id
        shown = [s and i not in hidden for i, s in zip(ids, shown)]
        peer = [p if s else "" for p, s in zip(peer, shown)]
    return _Lines(ids, ts, words, role, shown, peer, sent, code, ask, void, folds, merged, own), by


def _whole(root: Path, session: str, path: Path) -> tuple[_Lines, dict | None]:
    """The whole file, read as chatstore.lines reads it (_rows_of, _cols). What a later read continues from is kept only when the file did not change while it
    was read and ends a line."""
    from . import chatturns as CT
    try:
        before = path.stat()
    except OSError:
        before = None
    try:
        data = path.read_bytes()
    except FileNotFoundError:      # as chatstore._raw: no file, no rows
        data = b""
    from . import chatstore as CS
    out, by = _cols(CS.as_read(_rows_of(data), CS.unsent_stands(root, session)), CT._mark_re(""), "human")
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
    return out, {"ino": before.st_ino, "size": before.st_size, "lines": out, "by": by}


def _read_lines(root: Path, session: str, tail: dict | None) -> tuple[_Lines, dict | None]:
    """(the screen's reading of the store's lines, what a later read continues from). The store's file only grows, so when the file is the one `tail` was
    taken from and has grown by whole lines of text, only those new lines are read and the lines before them are the very objects they were (the match below
    keeps its work on that). A void line among the new ones, a half line at the end, a file that shrank or is another one: the whole file is read."""
    from . import chatstore as CS
    from . import chatturns as CT
    path = CS.live_path(Path(root), session)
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
    more, by = _cols(CS.as_read(rows, CS.unsent_stands(root, session)), CT._mark_re(""), tail["by"])
    out = tail["lines"] + more
    return out, {"ino": st.st_ino, "size": tail["size"] + len(data), "lines": out, "by": by}


def lines_of(root: Path, session: str, cache: dict) -> _Lines:
    """The screen's reading of the store's lines (chatview._lines), kept in `cache` while the file is unchanged, and grown by the new lines of the file when it
    only grew (a busy turn writes to the store and the transcript at once, and a read must not parse the whole day again for it)."""
    from . import chatstore as CS
    key = (str(root), session, CS.unsent_stands(root, session), stamp(root, session))
    hit = cache.get("lines")
    if hit is not None and hit[0] == key:
        return hit[1]
    prev = cache.get("lines-tail")
    out, tail = _read_lines(root, session, prev[1] if prev is not None and prev[0] == key[:3] else None)
    cache["lines"] = (key, out)
    cache["lines-tail"] = (key[:3], tail)
    return out


def _words(role: str, text: str) -> str:
    from . import chatstore as CS
    if role == "user" and "<" in text:      # both wrappers open with "<" (chatview._owner_words); the words of a text with none are its own
        text = TR.PASTED_RE.sub("", TR.REMINDER_RE.sub("", text)).strip()
    return CS._norm(text)


def _word_list(known: dict, role: str, texts: list[str]) -> list[str]:
    """The words of each of `texts`, worked out once and kept in `known` ({text: words}) for the next call of the same slot. A text with no "<" holds no wrapper
    and no stamp, and its words are its own split on space; the patterns run on any other text. A cache of fixed size shared by all sessions
    (functools.lru_cache) is thrown out by a poll that goes round more sessions than it holds. Texts that left the facts are dropped once they outnumber the
    ones in them."""
    if not known:      # the first call of the slot: every text is new
        out = [" ".join(t.split()) if type(t) is str and "<" not in t else _words(role, t) for t in texts]
        known.update(zip(texts, out))
        return out
    out = list(map(known.get, texts))      # in C: a day is thousands of texts, and a call adds a few
    if None in out:
        k = out.index(None)
        while True:
            out[k] = _new_words(known, role, texts[k])
            try:
                k = out.index(None, k + 1)
            except ValueError:
                break
    if len(known) > 2 * len(texts) + 64:
        live = set(texts)
        for t in [t for t in known if t not in live]:
            del known[t]
    return out


def _new_words(known: dict, role: str, t) -> str:
    w = known[t] = " ".join(t.split()) if type(t) is str and "<" not in t else _words(role, t)
    return w


_TS = operator.itemgetter("ts")
_TEXT = operator.methodcaller("get", "text")


def _times(items: list) -> tuple:
    """`tuple(x["ts"] * 1000 for x in items)`, in C: apply reads every line of the facts on each call, and a day has thousands."""
    return tuple(map(operator.mul, map(_TS, items), itertools.repeat(1000)))


def _texts(items: list) -> list:
    """`[x.get("text") or "" for x in items]`, in C (as _times)."""
    out = list(map(_TEXT, items))
    if not all(out):
        for k in [*itertools.compress(itertools.count(), map(operator.not_, out))]:
            out[k] = ""
    return out


class _Pairing:
    """{index of a transcript line: the store line it is the copy of} for lines of ONE role: chatview._match's rule (the unused one with the same words, or one
    inside the other, nearest in time and within MATCH_MS, a store line taking its turn in order), found by the words first so that a day of lines costs one
    look-up each and not a pass over the window; a store line with no line of the same words falls back to the rule's own scan.

    It keeps its work from one call to the next. A busy turn grows the transcript on each request and the store now and then, and the matching of the lines
    the growth cannot reach is what it was: a call with the earlier lines and the earlier transcript lines as its prefix redoes the store lines from the first
    one an added transcript line can reach (the same words within MATCH_MS, or, for a line that took no copy of its own words, the words inside one another)
    and the lines added; any other call starts again. The answer is what a call that starts again gives. `version` moves whenever the answer may have
    changed, so a caller that keeps what it made of the answer knows when to make it again.
    One caller at a time: apply's pairings live in a slot, and its lock is held around them (slot)."""

    def __init__(self) -> None:
        self.version = 0
        self._reset()

    def _reset(self) -> None:
        self.version += 1
        # What is kept from one call to the next is in tuples and in dicts of plain values: the collector stops tracking those once it has seen them, where a
        # list's every item is visited on each full pass. A poll that goes round many sessions keeps tens of thousands of these items a session.
        self.lw: tuple[str, ...] = ()      # the store lines' words and times, as the last call had them
        self.lt: tuple[int, ...] = ()
        self.lv: tuple[bool, ...] = ()     # per store line, whether it is a reply with nothing to read
        self.ts: tuple[float, ...] = ()
        self.texts: tuple[str, ...] = ()
        self.by_text: dict[str, tuple[int, ...]] = {}      # words -> the transcript lines with those words, by index
        self.order: tuple[int, ...] = ()                    # every transcript line, by (time, index)
        self.all_ts: tuple[float, ...] = ()
        self.assign: tuple[int | None, ...] = ()            # per store line: the transcript line it took
        self.fb: tuple[int, ...] = ()                       # the store lines that found no unused copy of their own words (they scan for words inside one another)
        self.by_line: dict[str, tuple[int, ...]] = {}      # words -> the store lines with those words, by index (a line with no words is in none)
        self.out: dict[int, int] = {}      # transcript line -> the store line it took

    def _first_reached(self, ts_x: float, words_x: str, end: int) -> int:
        """The first store line below `end` the transcript line (ts_x, words_x) could be the copy of, else `end`."""
        from . import chatview as CV
        m = CV.MATCH_MS
        for j in self.by_line.get(words_x, ()):
            if j >= end:
                break
            if self.lt[j] - m <= ts_x <= self.lt[j] + m:
                end = j
                break
        for j in self.fb:
            if j >= end:
                break
            if self.lt[j] - m <= ts_x <= self.lt[j] + m and CV._same_words(words_x, self.lw[j]):
                return j
        return end

    def run(self, lines: list, ts: list[float], texts: list[str]) -> dict[int, object]:
        """The match for store lines that carry .words and .ts: {transcript line: its store line}."""
        got = self.run_cols([ln.words for ln in lines], [ln.ts for ln in lines], ts, texts, [getattr(ln, "void", False) for ln in lines])
        return {i: lines[j] for i, j in got.items()}

    def run_cols(self, lw, lt, ts, texts, lv=()) -> dict[int, int]:
        """The match for store lines given as their words and times (sequences): {transcript line: index of its store line}. `lv`: per store line, whether it
        is a reply with nothing to read (all False when not given)."""
        return dict(self.update(lw, lt, ts, texts, lv))

    def update(self, lw, lt, ts, texts, lv=()) -> dict[int, int]:
        """run_cols' match, as the dict it keeps: read it before the next call (which changes it in place), never change it."""
        lw, lt, ts, texts = tuple(lw), tuple(lt), tuple(ts), tuple(texts)
        lv = tuple(lv) if lv else (False,) * len(lw)
        try:
            return self._run(lw, lt, lv, ts, texts)
        except BaseException:
            self._reset()      # a call cut short leaves nothing half done for the next one
            raise

    def _run(self, lw: tuple, lt: tuple, lv: tuple, ts: tuple, texts: tuple) -> dict[int, int]:
        import bisect
        from . import chatkeep as CK
        from . import chatview as CV
        nl, nt = len(self.lw), len(self.ts)
        if not (len(lw) >= nl and len(ts) >= nt and lw[:nl] == self.lw and lt[:nl] == self.lt and lv[:nl] == self.lv and ts[:nt] == self.ts and texts[:nt] == self.texts):
            self._reset()
            nl = nt = 0
        if nl == len(lw) and nt == len(ts):      # nothing added: the match is the one kept
            return self.out
        first = nl
        if first:
            for i in range(nt, len(ts)):
                first = self._first_reached(ts[i], texts[i], first)
                if not first:
                    break
        out, by_line, by_text = self.out, self.by_line, self.by_text
        if first == len(lw):      # no store line to match (none added, none an added transcript line can reach): what they took stays as it is
            assign, fb = self.assign, self.fb
        elif first == 0:      # every store line is matched again: what they took is all of it
            out, by_line = {}, {}
            assign: list[int | None] = []
            fb: list[int] = []
        else:
            assign = list(self.assign)
            for j in range(first, nl):      # what the store lines from `first` on took is taken back, to be found again
                if assign[j] is not None:
                    del out[assign[j]]
            for w in set(self.lw[first:nl]):
                if w:
                    kept = by_line[w][:bisect.bisect_left(by_line[w], first)]
                    if kept:
                        by_line[w] = kept
                    else:
                        del by_line[w]
            del assign[first:]
            fb = list(self.fb[:bisect.bisect_left(self.fb, first)])
        if nt == 0:
            by_text = _grouped(texts, 0)
        else:
            for i in range(nt, len(ts)):
                by_text[texts[i]] = by_text.get(texts[i], ()) + (i,)
        new = ts[nt:]
        total = sum(ts) if nt == 0 else 0.0
        if nt == 0 and total == total:      # from nothing: one sort gives what the inserts below give (no NaN time, as one makes the sum NaN: the order is total)
            all_ts = sorted(ts)
            if all_ts == list(ts):      # in time order already (a transcript is): the sort keeps each line where it is
                order = range(len(ts))
            else:
                order = sorted(range(len(ts)), key=ts.__getitem__)
                all_ts = [ts[i] for i in order]
        elif not new:
            order, all_ts = self.order, self.all_ts
        elif nt and new[0] >= self.all_ts[-1] and all(new[k] <= new[k + 1] for k in range(len(new) - 1)):      # lines later than all before, in order: the inserts below each go at the end
            order, all_ts = self.order + tuple(range(nt, len(ts))), self.all_ts + new
        else:
            order, all_ts = list(self.order), list(self.all_ts)
            for i in range(nt, len(ts)):
                at = bisect.bisect_right(all_ts, ts[i])
                all_ts.insert(at, ts[i])
                order.insert(at, i)
        m = CV.MATCH_MS
        for j in range(first, len(lw)):
            words, at_ms, void = lw[j], lt[j], lv[j]
            best, gap = None, 0.0
            if words:
                lo, hi = at_ms - m, at_ms + m
                same = by_text.get(words, ())
                if len(same) == 1:      # one line of these words (most are): it, if it is free and in the window
                    i = same[0]
                    if lo <= ts[i] <= hi and i not in out:
                        best = i
                else:
                    if len(same) > 32:      # many lines of these words (a job that sends one text all day): look at those in the window, if fewer
                        a, b = bisect.bisect_left(all_ts, lo), bisect.bisect_right(all_ts, hi)
                        if b - a < len(same):
                            same = [i for i in order[a:b] if texts[i] == words]
                    for i in same:      # the nearest wins and then the lower index, so the order they are looked at in is no matter
                        if lo <= ts[i] <= hi and i not in out:
                            d = abs(ts[i] - at_ms)
                            if best is None or d < gap or (d == gap and i < best):
                                best, gap = i, d
                if best is None:
                    fb.append(j)
                    for k in range(bisect.bisect_left(all_ts, lo), bisect.bisect_right(all_ts, hi)):
                        i = order[k]
                        if i in out or not CV._same_words(texts[i], words) or (void and not CK.is_void(texts[i], "other")):
                            continue
                        d = abs(ts[i] - at_ms)
                        if best is None or d < gap or (d == gap and i < best):
                            best, gap = i, d
                if best is not None:
                    out[best] = j
            assign.append(best)
        if first == 0:
            by_line = _grouped(lw, 0)
            by_line.pop("", None)      # a line with no words is in none
        elif first < len(lw):
            for w, got in _grouped(lw[first:], first).items():
                if w:
                    by_line[w] = by_line.get(w, ()) + got
        if first < len(lw):
            self.version += 1
        self.lw, self.lt, self.lv, self.ts, self.texts = lw, lt, lv, ts, texts
        self.out, self.by_line, self.by_text = out, by_line, by_text
        self.assign, self.fb, self.order, self.all_ts = tuple(assign), tuple(fb), tuple(order), tuple(all_ts)
        return out


def _grouped(words: tuple, base: int) -> dict[str, tuple[int, ...]]:
    """{words: the indexes (from `base`) of the items with those words, in order}: one look-up a line, built in one go when no words come twice (most days)."""
    if len(set(words)) == len(words):
        return {w: (base + k,) for k, w in enumerate(words)}
    got: dict[str, list[int]] = {}
    for k, w in enumerate(words):
        got.setdefault(w, []).append(base + k)
    return {w: tuple(ks) for w, ks in got.items()}


def _pair(lines: list, ts: list[float], texts: list[str]) -> dict[int, object]:
    """The match of one call alone (_Pairing, from nothing)."""
    return _Pairing().run(lines, ts, texts)


def _unpaired(took: tuple) -> itertools.compress:
    """The store lines (by their place) that took no transcript line, from a pairing's `assign`; in C, as most took one."""
    return itertools.compress(range(len(took)), map(operator.is_, took, itertools.repeat(None)))


def _store_side(lines: _Lines, lo: float, was: tuple | None) -> tuple:
    """apply's side of the match that is the store's alone, for `lines` from `lo` on: (lines, lo, how many lines are from `lo` on, the assistant's lines and the
    owner's (by index), the words and times of each (no words to match by for an assistant's sent line, which takes no transcript line: chatview._match), then by
    place in those: whether an assistant's line is one apply adds when it takes no transcript line (drawn, with words), whether an owner's line is (drawn, with
    words, no click: chatturns.is_click), the lines of any other role that are (by index), and the assistant's lines the screen does not draw (a transcript reply that
    is the copy of one is void)). An owner's line the screen does not draw has no words here, so it takes no transcript line (chatview._match).
    Grown from `was`, the one made for the lines before, when these are those lines with more after them (the store's file only grows, and a busy turn adds a
    line on each request): the new lines alone are looked at, and the answer is the one a start from nothing gives."""
    from . import chatturns as CT
    at, role, words, shown, sent, void = lines.ts, lines.role, lines.words, lines.shown, lines.sent, lines.void
    n = 0
    if was is not None and was[1] == lo:
        old = was[0]
        n = len(old.ts)
        if not (len(at) >= n and at[:n] == old.ts and role[:n] == old.role and words[:n] == old.words and shown[:n] == old.shown and sent[:n] == old.sent
                and void[:n] == old.void):
            n = 0
    if n:
        _, _, kept, asst, owner, lw_a, lt_a, lw_o, lt_o, ok_r, ok_m, others, hide_r, lv_a = was
    else:
        kept, asst, owner, lw_a, lt_a, lw_o, lt_o, ok_r, ok_m, others, hide_r, lv_a = 0, (), (), (), (), (), (), (), (), (), (), ()
    new = [k for k in range(n, len(at)) if at[k] >= lo]
    if new:
        a = tuple(k for k in new if role[k] == "assistant")
        o = tuple(k for k in new if role[k] == "user")
        hide_r += tuple(len(asst) + x for x, k in enumerate(a) if not shown[k])
        ok_r += tuple(bool(shown[k] and words[k]) for k in a)
        ok_m += tuple(bool(shown[k] and words[k] and not CT.is_click(words[k])) for k in o)
        others += tuple(k for k in new if role[k] != "assistant" and role[k] != "user" and shown[k] and words[k] and not CT.is_click(words[k]))
        kept += len(new)
        asst, owner = asst + a, owner + o
        lw_a, lt_a = lw_a + tuple("" if sent[k] else words[k] for k in a), lt_a + tuple(at[k] for k in a)
        lv_a += tuple(void[k] for k in a)
        lw_o, lt_o = lw_o + tuple(words[k] if shown[k] else "" for k in o), lt_o + tuple(at[k] for k in o)
    return (lines, lo, kept, asst, owner, lw_a, lt_a, lw_o, lt_o, ok_r, ok_m, others, hide_r, lv_a)


def apply(facts: dict, lines: list, since: float, memo: dict | None = None) -> dict:
    """`facts` (stripfacts.read_facts, with its `messages` and `replies`) corrected by the store's lines as the module text says (`lines`: lines_of). `since`: epoch
    seconds, the start of the time the facts cover; a store line older than that (less the screen's own slack) is left out of the match. `memo`: a dict the caller
    keeps between calls, which holds what the match found, so that a call with a little more transcript or store than the last redoes a little (_Pairing), and
    what was made of it, so that a call whose match did not change makes nothing again. The facts themselves when nothing in them changes."""
    from . import chatview as CV
    lo = (since - CV.SLACK_S) * 1000
    if not isinstance(lines, _Lines):
        lines = _Lines.of(lines)
    if memo is None:
        memo = {}
    at, words, ids = lines.ts, lines.words, lines.ids
    cols = memo.get("cols")      # the store's side of the match: the same while the lines are the same objects
    if cols is None or cols[0] is not lines or cols[1] != lo:
        cols = memo["cols"] = _store_side(lines, lo, cols)
    _, _, kept, asst, owner, lw_a, lt_a, lw_o, lt_o, ok_r, ok_m, others, hide_r, lv_a = cols
    if not kept:
        return facts
    replies, messages = facts.get("replies", []), facts.get("messages", [])
    if "pairing" not in memo:
        memo["pairing"] = {"assistant": _Pairing(), "user": _Pairing()}
        memo["words"] = {"assistant": {}, "user": {}}
    pairs, known = memo["pairing"], memo["words"]
    by_r, by_m = pairs["assistant"], pairs["user"]
    by_r.update(lw_a, lt_a, _times(replies), _word_list(known["assistant"], "assistant", _texts(replies)), lv_a)
    by_m.update(lw_o, lt_o, _times(messages), _word_list(known["user"], "user", _texts(messages)))
    plan = memo.get("plan")      # what the match makes of the facts: the same while the store's side and the match are
    if plan is None or plan[0] is not cols or plan[1] is not by_r or plan[2] != by_r.version or plan[3] is not by_m or plan[4] != by_m.version:
        # what each store line took is in its pairing's `assign` (None: no transcript line): the lines a call looks at are the few that took none, and the
        # few the screen does not draw, and not every line of the day
        took_r, took_m = by_r.assign, by_m.assign
        voids = tuple((took_r[j], lines.ask[asst[j]] == "waits") for j in hide_r if took_r[j] is not None)
        add_r = [asst[j] for j in _unpaired(took_r) if ok_r[j]]
        ks = [owner[j] for j in _unpaired(took_m) if ok_m[j]]
        if others:
            ks = sorted(ks + list(others))
        add_m: list[tuple[int, int | None]] = []      # (the line, the earlier line of the same message it takes the place of)
        twin: list[int] = []      # the shown owner's lines the transcript has no copy of, so far: two of the same words within DUP_MS are one message the store wrote twice (the longer is kept)
        for k in ks:
            near = next((x for x in reversed(twin) if at[k] - at[x] <= CV.DUP_MS and CV._same_words(words[x], words[k])), None)
            if near is not None and len(words[near]) >= len(words[k]):
                continue
            twin.append(k)
            add_m.append((k, near))
        # the lines added are made once a plan (the store's lines and the match are the same while it is) and handed to every call it answers: no call
        # changes a line of the facts it is given, and a request a second makes a hundred of them on a day with many relayed lines
        plan = memo["plan"] = (cols, by_r, by_r.version, by_m, by_m.version, voids,
                               tuple({"uuid": ids[k], "ts": at[k] / 1000, "turn": ids[k], "text": words[k], **({"answers": True} if lines.ask[k] == "answers" else {})} for k in add_r),
                               tuple((None if near is None else ids[near], {"id": ids[k], "ts": at[k] / 1000, "text": words[k], "turn": ids[k]}) for k, near in add_m))
    voids, add_r, add_m = plan[5], plan[6], plan[7]
    if not (voids or add_r or add_m):
        return facts
    replies = list(replies)      # a line that changes is replaced by a copy: the facts' own dicts are the cache's
    messages = list(messages)
    for i, waits in voids:
        void = {k: v for k, v in replies[i].items() if k != "text"}
        if waits and not void.get("void"):      # a reply with words the chat did not show: its row waits on (one with no words is still "nothing to say")
            void["unsent"] = True
        void["void"] = True
        replies[i] = void
    replies.extend(add_r)
    for near, line in add_m:
        if near is not None:
            messages[:] = [m for m in messages if m.get("id") != near]
        messages.append(line)
    return {**facts, "messages": messages, "replies": replies}


def store_ids(lines: "_Lines", memo: dict, replies: list, uuids: frozenset) -> dict[str, str]:
    """{the uuid of a transcript reply: the id of the store line it is the copy of}, for the ones of `uuids` the last `apply` paired (`memo`, `replies`: as in peer_held)."""
    cols, pairing = memo.get("cols"), memo.get("pairing")
    if not uuids or cols is None or cols[0] is not lines or pairing is None:
        return {}
    took = pairing["assistant"].assign
    return {replies[j]["uuid"]: lines.ids[k] for k, j in zip(cols[3], took) if j is not None and j < len(replies) and replies[j].get("uuid") in uuids}


def peer_held(lines: "_Lines", memo: dict, replies: list, owner: str, now: float, drawable: frozenset, released: frozenset,
              superseded: frozenset = frozenset()) -> tuple[list[list[dict]], bool]:
    """(the replies the chat holds back that came of a turn another session started (chatview.holds, the screen's own rule), by turn, oldest first: each group is the
    replies with no message of the owner's between, [{"id": the store line's id, "ts": ms, "text": its body, "copy": the uuid of its transcript copy or None}];
    whether he has written since the newest of them: the chat still hides them then, and he has gone on without them). Read from the work the last `apply` kept in `memo` (the same `lines`, the pairing of the store's replies to the
    transcript's `replies`, the facts' replies as `apply` was given them): no read of the transcript or the store, and a pass over the day's replies for the few that
    are candidates. No group when `apply` has not worked on `lines` (no store line in the day). `drawable`: chatcausal.drawable; `released`: chatsuperseded.released; `superseded`: chatsuperseded.uuids."""
    from . import chatturns as CT
    from . import chatview as CV
    cols, pairing = memo.get("cols"), memo.get("pairing")
    if cols is None or cols[0] is not lines or pairing is None:
        return [], False
    asst, peers, ids, at, role = cols[3], lines.peer, lines.ids, lines.ts, lines.role
    took = pairing["assistant"].assign
    mark = CT._mark_re(owner)
    out: list[list[dict]] = []
    last = -1      # the line of the newest held reply so far
    for p, k in enumerate(asst):
        body = peers[k]
        if not body:
            continue
        j = took[p] if p < len(took) else None
        copy = replies[j].get("uuid") if j is not None and j < len(replies) else None
        if not CV.holds(ids[k], body, at[k], copy, drawable, released, mark, owner, now, superseded):
            continue
        if out and "user" not in role[last + 1:k]:      # no message of the owner's between: the same turn
            out[-1].append({"id": ids[k], "ts": at[k], "text": body, "copy": copy})
        else:
            out.append([{"id": ids[k], "ts": at[k], "text": body, "copy": copy}])
        last = k
    return out, bool(out) and "user" in role[last + 1:]
