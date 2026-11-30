"""The paste diagnostic: what a phone's paste delivered to the composer, as one line in the server's own log.

Why: on an Android phone the long-press Paste of a copied screenshot did not attach, and the cause is not proven. The page keeps
`window.__salaPasteLog` (static/app.js), which nobody can read without remote debugging on the phone. The page now also posts a short
summary of each paste, drop or replacement event it logs to `POST /api/paste-diag`, and this module checks it and makes the line that
goes to sala-web's log (the journal of sala-web.service), so the cause can be read there after one paste attempt.

Nothing of what was pasted may land here, so the rule is held twice, in the page and again here, where a buggy or hostile client is met:
only the fields in FIELDS are read, every other key is dropped; a string is cut to MAX_STR characters and reduced to printable ASCII
(no line break, so no forged log line); a list is cut to MAX_ITEMS. The fields hold the event's type, its inputType, the `kind:type` of
each clipboard item, counts, the names of the page's handlers, a yes/no and a short user agent: no clipboard bytes, no text, no file
names, no URLs, no session or conversation ids, no typed characters.
"""

from __future__ import annotations

import json
import math
import re
import time
from collections import deque

MAX_BODY = 4096          # bytes of a request body
MAX_STR = 120            # characters of any string
MAX_ITEMS = 20           # entries of a list
MAX_COUNT = 10_000       # a count above it is a bad body
PER_MINUTE = 60          # lines a client may have written in a minute
EVENT_TYPES = ("paste", "beforeinput", "input")
FIELDS = ("type", "inputType", "items", "files", "itemCount", "imgs", "handlers", "added", "ua", "at")
_COUNTS = ("files", "itemCount", "imgs")
_UNSAFE = re.compile(r"[^\x20-\x7e]")
_UNSAFE_SP = re.compile(r"[^\x21-\x7e]")


def _text(v: object, spaces: bool = False) -> str | None:
    """A string cut to MAX_STR and made printable ASCII (anything else becomes "?", a space too unless `spaces`: the line is read
    word by word); None for a value that is not a string."""
    if not isinstance(v, str):
        return None
    return (_UNSAFE if spaces else _UNSAFE_SP).sub("?", v[:MAX_STR])


def _words(v: object) -> list[str] | None:
    if not isinstance(v, list):
        return None
    out = [_text(x) for x in v[:MAX_ITEMS]]
    return None if any(x is None for x in out) else out  # type: ignore[return-value]


def clean(body: object) -> dict | str:
    """The whitelisted summary of a request body, or a sentence saying why the body is bad (the route answers 400 and writes nothing)."""
    if not isinstance(body, dict):
        return "body must be a JSON object"
    t = body.get("type")
    if t not in EVENT_TYPES:
        return "type must be one of: " + ", ".join(EVENT_TYPES)
    out: dict = {"type": t}
    if "inputType" in body:
        s = _text(body["inputType"])
        if s is None:
            return "inputType must be a string"
        out["inputType"] = s
    for name in ("items", "handlers"):
        if name in body:
            w = _words(body[name])
            if w is None:
                return f"{name} must be a list of strings"
            out[name] = w
    for name in _COUNTS:
        if name in body:
            n = body[name]
            if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n <= MAX_COUNT:
                return f"{name} must be a whole number from 0 to {MAX_COUNT}"
            out[name] = n
    if "added" in body:
        if not isinstance(body["added"], bool):
            return "added must be true or false"
        out["added"] = body["added"]
    if "ua" in body:
        s = _text(body["ua"], spaces=True)
        if s is None:
            return "ua must be a string"
        out["ua"] = s
    if "at" in body:
        a = body["at"]
        if isinstance(a, bool) or not isinstance(a, (int, float)) or not math.isfinite(a) or not 0 <= a <= 1e15:
            return "at must be a number from 0 to 1e15"
        out["at"] = round(a)
    return out


def line(d: dict) -> str:
    """The log line for a cleaned summary: `paste-diag type=paste inputType=insertFromPaste items=file:image/png files=1 ...`.
    A missing field is "-", an empty list "none"; the user agent is last and quoted."""
    def lst(k: str) -> str:
        v = d.get(k)
        return "-" if v is None else (",".join(v) or "none")
    def one(k: str) -> str:
        v = d.get(k)
        return "-" if v is None or v == "" else str(v)
    added = d.get("added")
    return (f"paste-diag type={d['type']} inputType={one('inputType')} items={lst('items')} files={one('files')} "
            f"itemCount={one('itemCount')} imgs={one('imgs')} handlers={lst('handlers')} "
            f"added={'-' if added is None else 'yes' if added else 'no'} at={one('at')} ua={json.dumps(d.get('ua', ''))}")


class RateLimit:
    """At most `per_minute` requests a minute for each client key (a sliding window, in memory); the rest are refused."""

    def __init__(self, per_minute: int = PER_MINUTE, clock=time.monotonic):
        self.per_minute, self.clock = per_minute, clock
        self.seen: dict[str, deque] = {}

    def allow(self, key: str) -> bool:
        now = self.clock()
        q = self.seen.setdefault(key, deque())
        while q and now - q[0] >= 60:
            q.popleft()
        if len(q) >= self.per_minute:
            return False
        q.append(now)
        if len(self.seen) > 256:  # keys of clients gone quiet
            for k in [k for k, v in self.seen.items() if not v or now - v[-1] >= 60]:
                del self.seen[k]
        return True
