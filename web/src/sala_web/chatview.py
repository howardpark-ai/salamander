"""The chat screen's thread drawn from the chat store (GET /api/chat/thread, stage P2e). What the owner wrote and what was answered to them is decided by the store
(chatstore.py: one line per input and per final reply, `to` "user" or "sessions", status "ok" or "refused"); the transcript only lends what the store does not hold.
The old path (chatthread.answer, the transcript alone) stays behind SALA_CHAT_FROM=transcript until a later stage deletes it.

THE MESSAGES, in time order.
  1. Every store line that is the owner's input, or a reply to the owner (to "user", status ok), is drawn: a reply to a turn another session started (a relayed
     answer) too, which the transcript path leaves out unless it carries the owner's mark. A line the reconcile job wrote (`recovered`) is drawn with the key
     `recovered: true`, and the page puts a small note on it. A reply to sessions only, a refused line and a delivered message (`from` "other") are not drawn.
  2. A store line that the transcript also holds (same words, same role, within MATCH_MS) is drawn as the transcript's message: its uuid, time, cards, images
     and files. A line the transcript does not hold (the relayed answer, a recovered one, a web message not yet delivered) is built from the line alone, its uuid
     the line's id.
  3. The rest of what the thread shows is not in the store: the words a turn writes on the way to a tool call (a transcript block of type `thinking` the API
     labels narration, drawn as text), the files and questions of a reply, an interrupt, a command's output. The store holds final replies and inputs only, so these
     still come from the transcript (chatthread's selector over the page's time window), and the board ids in them are linked here: the reply-links mod
     (outside this repo) links a reply's text as it streams and never sees these lines. A transcript message that is none of the store's (and is not held back by
     the store: a reply to sessions only, a refused one) is kept, so no line the old screen draws goes missing.

PAGES keep the keys the page reads: {"session", "messages", "offset", "before", "start", "busy", "cards"}; a cursor is a store line's `seq` (`before`: the first
line of the page; `after`: its last). A page covers the time from its first store line to the next page's first. `later` is gone (the store line is written when
the Stop hooks have passed, so nothing waits). `around` and `entry` (a Search result's transcript position) are the old path's.

LINKING. `<board>#N` (or `<board>#sN`) for each board that has a web address (the boards file's, and the home board's own), by shape, in text outside code and
links, the same shapes the reply-links mod links, with the run `<board>#1, #2 and #3` continuing its board. The address is never a fixed host; a board with no
address is left as written."""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from . import chatcausal as CC
from . import chatkeep as CK
from . import chatstore as CS
from . import chatthread as CTH
from . import chatturns as CT
from . import outbox as OB
from . import transcript as TR

log = logging.getLogger("sala_web")

FLAG = "SALA_CHAT_FROM"
SLACK_S = 3600.0               # seconds a transcript window reaches past a page's store lines, to find the transcript's copy of a line (a message queued while busy)
MATCH_MS = CS.JOIN_MS          # a store line and a transcript message with the same words are one when they meet within this
PROBE = 64 << 10               # the binary search for a time stops this close, then reads on line by line
CACHE_MAX = CTH.CACHE_MAX


def from_transcript() -> bool:
    """Whether the old path is asked for (SALA_CHAT_FROM=transcript)."""
    return os.environ.get(FLAG, "").strip().lower() == "transcript"


# ── board ids in a mid-turn line ───────────────────────────────────────────────
_PROTECT = re.compile(r"```.*?(?:```|\Z)|~~~.*?(?:~~~|\Z)|`[^`\n]*`|\[[^\]\n]*\]\([^)\n]*\)|https?://\S+", re.S)
_RUN = re.compile(r"(?:\s*,\s*(?:(?:and|or)\s+)?|\s+(?:and|or)\s+|\s*/\s*)#([1-9][0-9]{0,8})(?![A-Za-z0-9_])")


def _id_re(webs: dict[str, str]):
    names = sorted(webs, key=len, reverse=True)
    return re.compile(r"(?<![A-Za-z0-9_#/-])(" + "|".join(re.escape(b) for b in names) + r")#(s?)([1-9][0-9]{0,8})(?![A-Za-z0-9_])")


def _link(text: str, webs: dict[str, str], ids) -> str:
    out, at = [], 0
    for m in ids.finditer(text):
        if m.start() < at:
            continue
        web = webs.get(m.group(1))
        if not web:
            continue
        out.append(text[at:m.start()])
        out.append(f"[{m.group(1)}#{m.group(3)}]({web}/items/{m.group(3)})")
        at = m.end()
        while True:
            run = _RUN.match(text, at)
            if run is None:
                break
            out.append(text[at:run.start(1) - 1])
            out.append(f"[#{run.group(1)}]({web}/items/{run.group(1)})")
            at = run.end()
    out.append(text[at:])
    return "".join(out)


def link_ids(text: str, webs: dict[str, str]) -> str:
    """`text` with the board ids that name a board of `webs` ({board: web address}) as markdown links; code, links and bare addresses are left as they are."""
    if not webs or "#" not in text:
        return text
    ids = _id_re(webs)
    out, at = [], 0
    for p in _PROTECT.finditer(text):
        out.append(_link(text[at:p.start()], webs, ids))
        out.append(p.group(0))
        at = p.end()
    out.append(_link(text[at:], webs, ids))
    return "".join(out)


def _linked(m: dict, webs: dict[str, str]) -> dict:
    """The message with its text blocks linked (a copy; the transcript read's messages are the cache's own)."""
    if m.get("role") != "assistant" or not any(b.get("kind") == "text" for b in m.get("blocks", [])):
        return m
    return {**m, "blocks": [{**b, "text": link_ids(b.get("text") or "", webs)} if b.get("kind") == "text" else b for b in m["blocks"]]}


# ── the transcript's part ──────────────────────────────────────────────────────
_TS = re.compile(rb'"timestamp":\s*"([^"]+)"')


def _line_ts(line: bytes) -> float | None:
    m = _TS.search(line)
    return CTH._epoch(m.group(1).decode("ascii", "replace")) if m else None


def _pos_at(path: Path, ts: float) -> int:
    """The start of the first line whose time is `ts` or later (the complete end of the file when none is). A search by halves, then a read on from where it
    stopped, so the cost is the same for a file of any size; a line with no time (a summary) takes its neighbor's."""
    end = TR.complete_end(path)
    lo, hi = 0, end
    with path.open("rb") as f:
        while hi - lo > PROBE:
            mid = (lo + hi) // 2
            f.seek(mid)
            f.readline()
            at = f.tell()
            t = None
            while t is None and f.tell() < hi:
                line = f.readline()
                if not line:
                    break
                t = _line_ts(line)
            if t is None:
                hi = mid          # nothing with a time between here and `hi`: look before
            elif t < ts:
                lo = at
            else:
                hi = mid
        f.seek(lo)
        while f.tell() < end:
            at = f.tell()
            line = f.readline()
            t = _line_ts(line)
            if t is not None and t >= ts:
                return at
    return end


def _window(path: Path, sid: str, owner: str, rest: bool, draw: frozenset, lo: float, hi: float | None, cache: dict) -> tuple[list[dict], list[dict]]:
    """(the messages the thread's selector shows, the final replies it still holds for their Stop hooks) of the lines from time `lo` (epoch seconds) up to `hi`
    (None: the file's end), starting at the turn that holds `lo`. Kept in `cache` while the file is unchanged, as chatthread.tail keeps the newest page."""
    st = path.stat()
    key = ("view", str(path), rest, int(lo), None if hi is None else int(hi))
    stamp = (st.st_size, st.st_mtime_ns, sid, owner, draw)
    hit = cache.get(key)
    if hit is not None and hit[0] == stamp and (hit[2] is None or hit[2] > CTH._now()):
        return hit[1]
    end = TR.complete_end(path)
    stop = end if hi is None else _pos_at(path, hi)
    start = CTH._turn_start(path, _pos_at(path, lo))
    if stop <= start:
        found: tuple[list[dict], list[dict]] = ([], [])
        due = None
    else:
        groups, sel = CTH._scan(path, sid, owner, start, stop, rest, draw)
        found = ([it["m"] for g in groups for it in g], [h["m"] for h in sel.hold])
        due = sel.due()
    if len(cache) >= CACHE_MAX:
        cache.clear()
    cache[key] = (stamp, found, due)
    return found


# ── the store's part ───────────────────────────────────────────────────────────
def _iso(ts_ms: int) -> str:
    return datetime.fromtimestamp(ts_ms / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{int(ts_ms) % 1000:03d}Z"


def _words(m: dict) -> str:
    return "\n".join(b.get("text", "") for b in m.get("blocks", []) if b.get("kind") not in ("image", "file_image"))


def _built(r: dict, role: str, mark) -> dict | None:
    """The message a store line draws as when the transcript has no copy of it."""
    m = {"uuid": r["id"], "role": role, "ts": _iso(int(r["ts"])), "blocks": [{"kind": "text", "text": r["body"], "truncated": False}]}
    if role == "assistant":
        m = CK._strip_mark(m, mark)
        if r.get("recovered"):
            m["recovered"] = True
    return m if m["blocks"] else None


class _Line:
    """One store line of the thread: the line, who wrote it, whether the screen draws it, and the words it is matched by."""
    __slots__ = ("r", "role", "shown", "words", "seq", "ts")

    def __init__(self, r: dict, mark):
        self.r = r
        self.role = "user" if r["from"] == "user" else "assistant"
        self.shown = r["status"] == "ok" and (self.role == "user" or r["to"] == "user")
        text = r["body"] if isinstance(r["body"], str) else ""
        if self.role == "assistant":
            text = CT.shown_text(text, mark) or re.sub(r"\A\s*\[for [^\]\n]*\]\s*", "", text)
        self.words = CS._norm(text)
        self.seq, self.ts = int(r.get("seq") or 0), int(r.get("ts") or 0)


def _lines(rows: list[dict], mark) -> list[_Line]:
    return [_Line(r, mark) for r in rows if r.get("kind") == "text" and r["from"] != "other" and isinstance(r.get("id"), str)]


def _stamp_ms(m: dict) -> float:
    return CTH._epoch(m.get("ts")) * 1000


def _match(lines: list[_Line], msgs: list[dict]) -> dict[int, _Line]:
    """{index in msgs: the store line it is the transcript's copy of}: per line in order, the unused message of the same role with the same words that is
    nearest in time and within MATCH_MS."""
    out: dict[int, _Line] = {}
    stamps = [_stamp_ms(m) for m in msgs]
    texts = [CS._norm(_words(m)) for m in msgs]
    for ln in lines:
        if not ln.words:
            continue
        best = None
        for i, m in enumerate(msgs):
            if i in out or m.get("role") != ln.role or abs(stamps[i] - ln.ts) > MATCH_MS or not CS._same(texts[i], ln.words):
                continue
            if best is None or abs(stamps[i] - ln.ts) < abs(stamps[best] - ln.ts):
                best = i
        if best is not None:
            out[best] = ln
    return out


def _cursor(v: object) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, str)) or (isinstance(v, str) and not (v.isascii() and v.isdigit() and len(v) <= 18)):
        raise TR.BadCursor("cursor is not an integer")
    return int(v)


def answer(*, name: str, sess, projects_dir: Path, owner: str, n: int, before, after, host: str, cache: dict, rest: bool = False,
           state_dir: Path | None = None, webs: dict[str, str] | None = None) -> dict:
    """The answer of GET /api/chat/thread for the chat session `name` (module docstring); at most one of `before` and `after` is given, and a bad one raises
    TR.BadCursor. `webs`: {board: web address} for the ids of a mid-turn line. `sess` may be None: the store alone is read."""
    webs = {b: w for b, w in (webs or {}).items() if b and w}
    path = TR.transcript_path(projects_dir, sess.cwd, sess.session_id) if sess is not None else None
    working = sess is not None and sess.status in ("busy", "waiting")
    mark = CT._mark_re(owner)
    lines = _lines(CS.lines(Path(state_dir), name), mark) if state_dir is not None else []
    vis = [ln for ln in lines if ln.shown and ln.words]
    # the page's store lines, and the time it covers: from its first line to the next page's first
    if before is not None:
        cut = _cursor(before)
        older = [ln for ln in vis if ln.seq < cut]
        page = older[-n:]
        nxt = next((ln for ln in vis if ln.seq >= cut), None)
    elif after is not None:
        cut = _cursor(after)
        newer = [ln for ln in vis if ln.seq > cut]
        page = newer[:n]
        nxt = newer[n] if len(newer) > n else None
    else:
        page = vis[-n:]
        nxt = None
    lo_ms = page[0].ts if page else 0
    hi_ms = nxt.ts if nxt is not None else None
    first_seq, last_seq = (page[0].seq, page[-1].seq) if page else (0, 0)
    at_start = not page or page[0] is vis[0]
    at_end = nxt is None and (after is None or not page or page[-1] is vis[-1])
    on_page = {id(ln) for ln in page}

    t_shown: list[dict] = []
    t_held: list[dict] = []
    if path is not None and page:
        draw = CC.draw(path, owner, state_dir=state_dir)
        t_shown, t_held = _window(path, sess.session_id, owner, rest, draw, lo_ms / 1000 - SLACK_S, None if hi_ms is None else hi_ms / 1000 + SLACK_S, cache)
    near = [ln for ln in lines if lo_ms - SLACK_S * 1000 <= ln.ts and (hi_ms is None or ln.ts < hi_ms + SLACK_S * 1000)]
    matched = _match(near, t_shown + t_held)

    kept: list[dict] = []
    got: set[int] = set()              # the store lines of this page that the transcript's messages stand for
    for i, m in enumerate(t_shown + t_held):
        ln = matched.get(i)
        if ln is not None:
            if id(ln) in on_page:
                got.add(id(ln))
                kept.append({**m, "recovered": True} if ln.r.get("recovered") else m)    # the store line is on this page: drawn as the transcript has it
            continue                   # on another page, or the store keeps it off the screen
        if i >= len(t_shown) or not (lo_ms <= _stamp_ms(m) and (hi_ms is None or _stamp_ms(m) < hi_ms)):
            continue
        kept.append(_linked(m, webs) if webs else m)
    stamps = [_stamp_ms(m) for m in kept]
    for ln in page:
        if id(ln) in got:
            continue
        m = _built(ln.r, ln.role, mark)
        if m is None:
            continue
        at = len(kept)
        while at > 0 and stamps[at - 1] > ln.ts:
            at -= 1
        kept.insert(at, m)
        stamps.insert(at, ln.ts)

    msgs = OB.tap_view(CK.with_cards([dict(m) for m in kept], host))
    open_ = bool(working and path is not None and CTH.is_open(path, sess.session_id, owner))
    doc: dict = {"session": name, "messages": msgs, "busy": bool(working and open_), "cards": {m["uuid"]: m["cards"] for m in msgs if "cards" in m}}
    if after is not None:
        doc.update(after=last_seq, end=at_end)
    else:
        doc.update(before=0 if at_start else first_seq, start=at_start)
        if before is None:
            doc["offset"] = last_seq
    return doc
