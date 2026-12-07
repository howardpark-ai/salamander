"""The delivered log: one line for each message the chat view put on a visible screen (<sala state>/chat-rendered.log).

"The chat" is what was rendered on the owner's screen in sala's chat view, and nothing else. The session's transcript is a record of what the model wrote
(it holds replies of turns that never render); this log is the record of what was shown. The page reports (static/chatrendered.js): once a message
sits in the chat view, is laid out and in view, and the document is visible, it posts the message's id to POST /api/chat/rendered, and this module
appends one line for it. A server answer alone is never a report.

The file is tab-separated, one line a message, appended in the order the reports arrive (the format lib/chatlog.py reads, `sala chat log`):
    time    session    id    kind    hash    text
  time     ISO 8601 with the zone's offset, to the second (the owner's zone, SALA_TZ, else this machine's own);
  session  the chat session's name (always the configured one: the page never names it);
  id       the message's id as the transcript knows it (its uuid) for `assistant` and `user`; for a `row` of the strip, row:<at>:<hash> (the line's `at`
           as `sala motion` stored it, and the hash of its text);
  kind     assistant | user | row;
  hash     the first 12 hex digits of the SHA-256 of the message's first MAX_TEXT characters with white space folded;
  text     the first PREFIX characters of the same, with every control character folded to a space.
A message is logged once for a session: a report of an id the log already holds (this page load's retry, a reload, a second tab) writes nothing.
One writer (the app, under an exclusive lock on chat-rendered.lock), mode 600; the file keeps at most LOG_CAP bytes plus one rotated copy
(chat-rendered.log.1), the 1 MB x 2 cap motion.log has.
"""

from __future__ import annotations

import datetime
import fcntl
import hashlib
import os
import re
import time
from pathlib import Path

LOG_NAME = "chat-rendered.log"
LOG_CAP = 1024 * 1024
KINDS = ("assistant", "user", "row")
MAX_ITEMS = 100        # ids in one report
MAX_BODY = 64 * 1024   # bytes of one report
MAX_TEXT = 400         # characters of a message the report carries and the hash covers
PREFIX = 80            # characters of a message the log keeps
RATE_MAX = 60          # reports in RATE_WINDOW seconds, all pages together
RATE_WINDOW = 60.0
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
_CTRL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def fold(v: object) -> str:
    """White space and every control character folded to one space, so a field never holds a tab, a newline or an escape code."""
    return " ".join(_CTRL.sub(" ", str(v)).split())


def canon(text: object) -> str:
    """A message's text as the log knows it: folded, cut at MAX_TEXT, trimmed (so cutting twice changes nothing)."""
    return fold(text)[:MAX_TEXT].strip()


def text_hash(text: str) -> str:
    return hashlib.sha256(canon(text).encode("utf-8")).hexdigest()[:12]


class Rate:
    """At most RATE_MAX reports in RATE_WINDOW seconds, kept in memory (a restart forgets it); `take()` is False when the cap is reached."""

    def __init__(self, clock=time.monotonic):
        self.clock, self.hits = clock, []

    def take(self) -> bool:
        now = self.clock()
        self.hits = [t for t in self.hits if now - t < RATE_WINDOW]
        if len(self.hits) >= RATE_MAX:
            return False
        self.hits.append(now)
        return True


def parse(body: object) -> list[dict] | str:
    """The items of a report, each {id, kind, text}, or a sentence saying what is wrong. A body is {"items": [{"id", "kind", "text"} for assistant and user,
    {"kind": "row", "at": <seconds>, "text"} for a row]}: at most MAX_ITEMS, each text a string."""
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list) or not items:
        return 'body must be {"items": [{"id", "kind", "text"}, ...]}'
    if len(items) > MAX_ITEMS:
        return f"at most {MAX_ITEMS} messages in one report"
    out = []
    for it in items:
        if not isinstance(it, dict) or it.get("kind") not in KINDS or not isinstance(it.get("text"), str):
            return "each item needs a kind (assistant, user or row) and a text"
        try:
            it["text"].encode("utf-8")   # a lone surrogate cannot be hashed or written: refused like any other malformed item
        except UnicodeEncodeError:
            return "a text must be valid Unicode"
        text = canon(it["text"])
        if it["kind"] == "row":
            at = it.get("at")
            if isinstance(at, bool) or not isinstance(at, int) or not 0 < at < 10**11:
                return "a row needs its at, in seconds"
            ident = f"row:{at}:{text_hash(text)[:8]}"
        else:
            ident = it.get("id")
            if not isinstance(ident, str) or ID_RE.fullmatch(ident) is None:
                return "a message needs its id"
        out.append({"id": ident, "kind": it["kind"], "text": text})
    return out


def _seen(root: Path, session: str) -> set[str]:
    ids: set[str] = set()
    for p in (root / (LOG_NAME + ".1"), root / LOG_NAME):
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                for line in f:
                    cols = line.rstrip("\n").split("\t")
                    if len(cols) >= 3 and cols[1] == session:
                        ids.add(cols[2])
        except OSError:
            pass
    return ids


def record(root: Path, session: str, items: list[dict], zone=None, now: float | None = None) -> int:
    """Append a line for each item whose id the log does not hold for `session`; returns how many were written. `root` is sala's state directory,
    `zone` the owner's tzinfo (None: this machine's own). Under an exclusive lock, so two writers (two app workers, a test) never lose or double a line.
    Raises OSError when the file cannot be written: the caller answers 500, and the page reports the message again."""
    when = datetime.datetime.fromtimestamp(time.time() if now is None else now, zone) if zone else datetime.datetime.fromtimestamp(
        time.time() if now is None else now).astimezone()
    stamp = when.isoformat(timespec="seconds")
    root.mkdir(parents=True, exist_ok=True)
    lock = os.open(root / "chat-rendered.lock", os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        have = _seen(root, session)
        lines = []
        for it in items:
            if it["id"] in have:
                continue
            have.add(it["id"])
            text = canon(it["text"])
            lines.append("\t".join((stamp, fold(session), fold(it["id"]), it["kind"], text_hash(text), text[:PREFIX].rstrip())) + "\n")
        if not lines:
            return 0
        path = root / LOG_NAME
        try:
            if path.stat().st_size >= LOG_CAP:
                os.replace(path, str(path) + ".1")
        except OSError:
            pass
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write("".join(lines))
        return len(lines)
    finally:
        os.close(lock)


class Shown:
    """What the log holds, read for one session: `ids` the ids of its `assistant` messages (what the page drew), `began` the epoch second of the oldest
    line of any session (None: the log has no line at all), the moment from which an absence in the log means "not shown"."""

    __slots__ = ("ids", "began")

    def __init__(self, ids: set[str], began: float | None):
        self.ids, self.began = ids, began

    def knows(self, at: float) -> bool:
        """Whether the log can speak for a moment `at` (epoch seconds): it has lines, and the oldest is not newer than `at`. Before that (the log began
        later) or with no log at all, nothing is known and the caller keeps the older rule (the transcript's)."""
        return self.began is not None and at >= self.began


def shown(root: Path, session: str, cache: dict | None = None) -> Shown:
    """The log of `root` (sala's state directory) as a Shown for `session`. A missing or unreadable file is an empty Shown. `cache` (a dict the caller
    keeps) holds the last read, keyed by the size and time of both files, so a poll of an unchanged log costs two stats."""
    paths = [root / (LOG_NAME + ".1"), root / LOG_NAME]
    stamp = []
    for p in paths:
        try:
            st = p.stat()
            stamp.append((st.st_size, st.st_mtime_ns))
        except OSError:
            stamp.append(None)
    key = (str(root), session, tuple(stamp))
    if cache is not None and cache.get("key") == key:
        return cache["val"]
    ids: set[str] = set()
    began: float | None = None
    for p in paths:
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                for line in f:
                    cols = line.rstrip("\n").split("\t")
                    if len(cols) < 5:
                        continue
                    try:
                        t = datetime.datetime.fromisoformat(cols[0])
                    except ValueError:
                        continue
                    if t.tzinfo is None:
                        continue
                    ts = t.timestamp()
                    began = ts if began is None or ts < began else began
                    if cols[1] == session and cols[3] == "assistant":
                        ids.add(cols[2])
        except OSError:
            pass
    val = Shown(ids, began)
    if cache is not None:
        cache.clear()
        cache.update(key=key, val=val)
    return val


def drawn_lines(paths) -> list[dict]:
    """Every `assistant` and `user` line of the log files `paths` (the rotated copy first) as {uuid, ts}, ts in epoch seconds (the line's time, to the second), for any
    session: a message id is unique. A missing file or an unreadable line is skipped: an absence means "not known drawn", never "not drawn"."""
    out: list[dict] = []
    for p in paths:
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                for line in f:
                    cols = line.rstrip("\n").split("\t")
                    if len(cols) < 5 or cols[3] not in ("assistant", "user"):
                        continue
                    try:
                        t = datetime.datetime.fromisoformat(cols[0])
                    except ValueError:
                        continue
                    if t.tzinfo is not None:
                        out.append({"uuid": cols[2], "ts": t.timestamp()})
        except OSError:
            pass
    return out
