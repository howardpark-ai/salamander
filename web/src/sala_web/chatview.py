"""The chat screen's thread drawn from the chat store (GET /api/chat/thread, stage P2e). What the owner wrote and what was answered to them is decided by the store
(chatstore.py: one line per input and per final reply, `to` "user" or "sessions", status "ok" or "refused"); the transcript only lends what the store does not hold.
The old path (chatthread.answer, the transcript alone) stays behind SALA_CHAT_FROM=transcript until a later stage deletes it.

THE MESSAGES, in time order.
  1. Every store line that is the owner's input, or a reply to the owner (to "user", status ok), is drawn: a reply to a turn another session started (a relayed
     answer) too, which the transcript path leaves out unless it carries the owner's mark. A line the reconcile job wrote (`recovered`) is drawn with the key
     `recovered: true`, and the page puts a small note on it. A reply to sessions only, a refused line and a delivered message (`from` "other") are not drawn.
     A reply with nothing to read (the stub `No response requested.`, or only the label and the footer: chatkeep.is_void) to a delivered message is not drawn either
     (the store keeps the line); one to the owner's own message is.
     A held reply stays held however old it is, until the owner reads or answers it (a release).
     A message the chat session sent (`sala chat send`) is drawn whatever started its turn, when the queue shows it (deliveryqueue.send_states): one that waits on
     its "answer ready" row is not drawn (a tap has it written afresh), and one the owner's next message withdrew is
     not drawn at all. One a tap of an earlier version released is drawn where it was sent.
     A message another send replaced stays where it was sent and is listed in `changed` {uuid: {"by": the uuid of the one in its place, "at": that one's time,
     "folded": replaced while unread, "waiting": the new one still waits}}: the page folds or marks it (chatstore.changed_sends).
  2. A store line that the transcript also holds (same words, same role, within MATCH_MS) is drawn as the transcript's message: its uuid, time, cards, images
     and files. An owner's line is compared and drawn without Claude Code's pasted_content wrapper and any system-reminder block (the transcript drops them
     too), so a line with an image chip or a paste is the transcript's message and never drawn twice, tags and all. A line the transcript does not hold (the relayed answer, a recovered one, a web message not yet delivered) is built from the line alone, its uuid
     the line's id. Such a reply gets what a transcript reply gets: its board ids linked, cards for its links, and a URL
     for each picture it names (`api/md-image/STORE_ID/STORE_ID/<seq>/<n>`, read back from the store by stored_image).
  3. The rest of what the thread shows is not in the store: the words a turn writes on the way to a tool call (a transcript block of type `thinking` the API
     labels narration, drawn as text), the files and questions of a reply, an interrupt, a command's output. The store holds final replies and inputs only, so these
     still come from the transcript (chatthread's selector over the page's time window), and the board ids in them are linked here: the reply-links mod
     (outside this repo) links a reply's text as it streams and never sees these lines. A transcript message that is none of the store's (and is not held back by
     the store: a reply to sessions only, a refused one) is kept, so no line the old screen draws goes missing.

PAGES keep the keys the page reads: {"session", "messages", "offset", "before", "start", "busy", "cards"}; a cursor is a store line's `seq` (`before`: the first
line of the page; `after`: its last). A page covers the time from its first store line to the next page's first. `later` is gone (the store line is written when
the Stop hooks have passed, so nothing waits). A page looks for its lines' copies (and a message's line) by time, SLACK_S either side, never by a count of lines, so a message queued long before it was
delivered is drawn once whatever the page size. `around` and `entry` (a Search result's transcript position) are the old path's.

LINKING. In a mid-turn line and in a reply built from a store line: `<board>#N` (or `<board>#sN`) for each board that has a
web address (the boards file's, and the home board's own), by shape, in text outside code and links, the same shapes the
reply-links mod links, with the run `<board>#1, #2 and #3` continuing its board. The address is never a fixed host; a
board with no address is left as written."""

from __future__ import annotations

import bisect
import logging
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from . import chatcausal as CC
from . import chatkeep as CK
from . import chatstore as CS
from . import chatsuperseded as SUP
from . import chatthread as CTH
from . import chatturns as CT
from . import deliveryqueue as DQ
from . import outbox as OB
from . import readyauto as RA
from . import transcript as TR
from .appconst import VIDEO_TYPES
from .uploadname import valid_file_ref

log = logging.getLogger("sala_web")

FLAG = "SALA_CHAT_FROM"
SLACK_S = 3600.0               # seconds a transcript window reaches past a page's store lines, to find the transcript's copy of a line (a message queued while busy)
DUP_MS = 5000                  # two store lines of one role with the same words this close are one message the store wrote twice (a chip line after the words line)
MATCH_MS = CS.JOIN_MS          # a store line and a transcript message with the same words are one when they meet within this
PROBE = 64 << 10               # the binary search for a time stops this close, then reads on line by line
CACHE_MAX = CTH.CACHE_MAX
# the sid and the uuid in the URL of a picture a store line names: no transcript and no line has them
STORE_ID = "00000000-0000-0000-0000-000000000000"
TBASE = 1 << 44                # a page cursor from here up is a transcript byte position (TBASE + position), below it a store line's `seq`


def from_transcript() -> bool:
    """Whether the old path is asked for (SALA_CHAT_FROM=transcript)."""
    return os.environ.get(FLAG, "").strip().lower() == "transcript"


# ── board ids in a reply's text ────────────────────────────────────────────────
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
        out.append(f"[{m.group(1)}#{m.group(2)}{m.group(3)}]({web}/items/{m.group(3)})")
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


def _file_lines(lines: list[_Line]) -> list[_Line]:
    """The owner's store lines that carry a file that is no image (a video, a PDF): the terminal types such a file's path as plain text, so the transcript's
    copy of the message opens with the path."""
    return [ln for ln in lines if ln.role == "user" and any(not u.get("image") for u in CS._uploads_of(ln.r))]


def _upload_block(path: str) -> dict | None:
    """The attachment block of a stored file, named by the last two parts of its path ("<hex>/<name>"), or None for a path that is not one."""
    parts = path.replace("\\", "/").rsplit("/", 2)[-2:]
    ref = "/".join(parts)
    if len(parts) != 2 or not valid_file_ref(ref):
        return None
    return {"kind": "upload", "ref": ref, "name": parts[1], "video": os.path.splitext(parts[1])[1].lower() in VIDEO_TYPES}


def _fold_files(msgs: list[dict], files: list[_Line]) -> list[dict]:
    """The owner's transcript messages whose text opens with the path of a file the web sent (the store line's uploads: one token per upload in order, then the
    line's own words) drawn without those paths and with one attachment block per file instead, so a video is a player and a file a chip, and the stored
    path is never shown as a message. A path holds a random folder, so a line is told by it alone, whatever the time. Any other message is returned as it is."""
    if not files:
        return msgs
    out = []
    for m in msgs:
        blocks = m.get("blocks") or []
        i = next((k for k, b in enumerate(blocks) if b.get("kind") == "text"), None)
        if m.get("role") != "user" or i is None:
            out.append(m)
            continue
        text = blocks[i].get("text") or ""
        for ln in files:
            ups = CS._uploads_of(ln.r)
            rest = CS.after_uploads(text.lstrip(), ups)
            if rest is None or " ".join(rest.split()) != ln.words:
                continue
            made = [b for u in ups if not u.get("image") and (b := _upload_block(u["path"]))]
            if not made:
                break
            keep = [{**blocks[i], "text": rest}] if rest.strip() else []
            out.append({**m, "blocks": made + keep + blocks[:i] + blocks[i + 1:]})
            break
        else:
            out.append(m)
    return out


def _words(m: dict) -> str:
    return "\n".join(b.get("text", "") for b in m.get("blocks", []) if b.get("kind") not in ("image", "file_image"))


def _owner_words(text: str) -> str:
    """An owner's store body as the transcript draws it: Claude Code's pasted_content wrapper and any system-reminder block (the "sent from" line the web
    adds) are not the owner's words and never drawn; the words inside the wrapper stay."""
    return TR.PASTED_RE.sub("", TR.REMINDER_RE.sub("", text)).strip()


def _built(r: dict, role: str, mark) -> dict | None:
    """The message a store line draws as when the transcript has no copy of it."""
    body = r["body"]
    if role == "user" and isinstance(body, str):
        body = _owner_words(body)
        if not body:
            return None
    m = {"uuid": r["id"], "role": role, "ts": _iso(int(r["ts"])), "blocks": [{"kind": "text", "text": body, "truncated": False}]}
    if role == "assistant":
        m = CK._strip_mark(m, mark)
        images = f"api/md-image/{STORE_ID}/{STORE_ID}/{int(r.get('seq') or 0)}"
        m["blocks"] = [TR.reply_text_block(b["text"], b["truncated"], images) for b in m["blocks"]]
        if r.get("recovered"):
            m["recovered"] = True
    return m if m["blocks"] else None


class _Line:
    """One store line of the thread: the line, who wrote it, whether the screen draws it, the words it is matched by, and whether `sala chat send` wrote it."""
    __slots__ = ("r", "role", "shown", "words", "seq", "ts", "peer", "sent")

    def __init__(self, r: dict, mark):
        """`mark`: the owner's mark (CT._mark_re)."""
        self.r = r
        self.role = "user" if r["from"] == "user" else "assistant"
        self.shown = r["status"] == "ok" and (self.role == "user" or r["to"] == "user")
        self.words = _line_words(self.role, r["body"], mark)
        self.seq, self.ts = int(r.get("seq") or 0), int(r.get("ts") or 0)
        self.peer = False      # a reply of a turn a delivered message started (set by `_lines`)
        self.sent = r.get("src") == "send"


def _line_words(role: str, body, mark) -> str:
    """The words a store line of `role` is matched by (_Line.words): its `body` as the screen draws it, normalized. The one place that decides it.
    The patterns are run only on a text that can hold what they take off: the urgent line and the mark open with "[", the owner's wrappers and the web's stamp
    with "<". Any other text is its words as they are (a store holds thousands of lines, and this is read for each)."""
    text = body if isinstance(body, str) else ""
    if role == "assistant":
        if "[" in text:
            text = CT.shown_text(text, mark) or re.sub(r"\A\s*\[for [^\]\n]*\]\s*", "", text)
    elif "<" in text:
        text = _owner_words(text)
    return CS._norm(text) if "<" in text else " ".join(text.split())


def void_ids(rows: list[dict], by: str = "human") -> set[str]:
    """The ids of the store lines the screen hides as a void reply: a reply with nothing to read (the stub, an empty body) of a turn the owner did not start. Kept in
    the store, never drawn (as the transcript path draws none). The one place that decides it; chatstore.compare asks this too.
    `by`: who started the turn the next reply answers: the last input line before it (a delivered message is another's; none yet: the owner's)."""
    out: set[str] = set()
    for r in rows:
        if r.get("kind") != "text" or not isinstance(r.get("id"), str):
            continue
        if r["from"] == "other":
            by = "other"
        elif r["from"] == "user":
            by = "human"
        elif r["status"] == "ok" and r["to"] == "user" and r.get("src") != "send" and by != "human" and isinstance(r["body"], str) and CK.is_void(r["body"], by):
            out.add(r["id"])
    return out


def _lines(rows: list[dict], mark, by: str = "human") -> list[_Line]:
    out = []
    hidden = void_ids(rows, by)
    for r in rows:
        if r.get("kind") != "text" or not isinstance(r.get("id"), str):
            continue
        if r["from"] == "other":
            by = "other"
            continue
        if r["from"] == "user":
            by = "human"
        ln = _Line(r, mark)
        ln.peer = by == "other" and ln.role == "assistant" and not ln.sent      # a send waits by the queue alone, whatever started the turn
        if r["id"] in hidden:
            ln.shown = False
        out.append(ln)
    return out


def stored_image(state_dir: Path, session: str, seq: int, n: int, owner: str) -> str | None:
    """The path, as written, of the n-th picture `_built` offers for the store line numbered `seq` of `session`; None
    when there is none. Only a reply the session wrote to the owner names a picture: never an input, a delivered
    message, a reply to sessions only or a refused one."""
    mark = CT._mark_re(owner)
    for ln in _lines(CS.lines(Path(state_dir), session), mark):
        if ln.seq != seq or ln.role != "assistant" or not ln.shown:
            continue
        m = _built(ln.r, ln.role, mark)
        offered = [o for b in (m["blocks"] if m else []) for o in b.get("localImages", [])]
        return offered[n]["src"] if 0 <= n < len(offered) else None
    return None


def sent_lines(state_dir: Path, session: str, owner: str) -> list[tuple[str, int, str]]:
    """(id, ts in ms, words as drawn) of each line `sala chat send` wrote that the chat session's thread draws, oldest first, from the live window the thread
    itself reads: what a search matches as that session's messages (search.py)."""
    rows = CS.lines(Path(state_dir), session)
    queued, changed = CS.send_states(rows, SUP.released_at(state_dir)), CS.changed_sends(rows, SUP.released_at(state_dir))
    mark = CT._mark_re(owner)
    replaced = SUP.uuids(state_dir)
    out = []
    for ln in _lines(rows, mark):
        if ln.sent and ln.shown and ln.words and ln.r["id"] not in replaced and _draws(ln.r["id"], queued, changed):
            m = _built(ln.r, ln.role, mark)
            if m is not None:
                out.append((ln.r["id"], ln.ts, _words(m)))
    return out


def peer_candidate(r: dict, peer: bool, shown: bool) -> str | None:
    """The body of a store line `r` a hold may keep out of the chat: a reply the screen draws, to the owner, of a turn a delivered message started (`peer`), not
    written by the reconcile job and with a text body; None for any other line."""
    if not peer or not shown or r["to"] != "user" or r.get("recovered") or not isinstance(r["body"], str):
        return None
    return r["body"]


def holds(ident: str, body: str, ts: int, copy_uuid: str | None, drawable: frozenset, released: frozenset, mark, owner: str, now: float,
          superseded: frozenset = frozenset()) -> bool:
    """Whether the candidate reply (`peer_candidate`) with store id `ident`, words `body` written at `ts` (ms) waits (the module text): it is not urgent, not marked for
    the owner, not released and not drawn before under its own id (`ident in drawable`: the chat-rendered logs, chatcausal; unless a click superseded the copy).
    `copy_uuid`: the uuid of the transcript's copy of it (None: the transcript has none, or has not caught up yet); `drawable`: the uuids the causal rule draws by
    any rule, and the ids the page has drawn (CC.drawable); `released`: the ids a tap released (chatsuperseded.released); `superseded`: the uuids a click replaced
    (chatsuperseded.uuids); `now`: epoch seconds. The turn's start is the
    store's (the last input line before the reply), so a transcript that lags does not change the answer: the line waits until its copy shows up and the rule says.
    A line the transcript has no copy of waits by deliveryqueue.decide with the gate closed (the owner did not start the turn, so nothing opens it): only the urgent
    mark delivers it. The strip's rows (panelstore.peer_held) ask this same function."""
    if ident in released or copy_uuid in released:
        return False
    if ident in drawable and copy_uuid not in superseded:      # drawn once from this line: it stays, whatever the copy's turn now says
        return False
    text = CT.unlabeled(body)
    if copy_uuid is not None:
        return copy_uuid not in drawable and not RA.urgent_mark(text, owner)      # the causal rule decided it (urgent: deliveryqueue.decide's, in groups_from)
    if CT.says(mark, text):
        return False
    closed = DQ.Ctx({"by": "reply", "ts": ts}, lambda _ts: "answer", None)
    return DQ.decide(DQ.ReplyFacts(ident, ts, RA.urgent_mark(text, owner)), closed).kind == DQ.HOLD


def _waits(ln: _Line, mark, owner: str, copy_uuid: str | None, drawable: frozenset, now: float, released: frozenset = frozenset(),
           superseded: frozenset = frozenset()) -> bool:
    """Whether the store line `ln` waits (`holds`); False for a line that is not a candidate (`peer_candidate`)."""
    got = peer_candidate(ln.r, ln.peer, ln.shown)
    return got is not None and holds(ln.r["id"], got, ln.ts, copy_uuid, drawable, released, mark, owner, now, superseded)


def _stamp_ms(m: dict) -> float:
    return CTH._epoch(m.get("ts")) * 1000


def _same_words(a: str, b: str) -> bool:
    """chatstore._same on words that are already normalized (`_norm`): the same, or one inside the other."""
    return bool(a) and bool(b) and (a == b or a in b or b in a)


def _nothing_to_read(role: str, body: object) -> bool:
    """Whether a store line is a reply that is a stub or a footer and no more, whoever started its turn and whether or not the screen draws it."""
    return role == "assistant" and isinstance(body, str) and CK.is_void(body, "other")


def _match(lines: list[_Line], msgs: list[dict], skip: set[int] | None = None) -> dict[int, _Line]:
    """{index in msgs: the store line it is the transcript's copy of}: per line in order, the unused message of the same role with the same words that is
    nearest in time and within MATCH_MS. A message's words are normalized once, and only when a line comes near it; the messages of a role are sorted by
    time, so a line looks at those within MATCH_MS only. `skip`, when given, takes the id of each shown user line that is only a second store line of a message
    (the same words within DUP_MS of a line that claimed the transcript's copy, or of a store-only line, of which the longer is kept): drawn nowhere.
    A refused line of the owner's (a cancelled message's) takes no transcript message: what the transcript has of those words is another message, or one
    that was read after all.
    A sent line (`src` "send") is nobody's copy: it takes no message, so the screen draws it as sent, whatever transcript text holds its words.
    A reply with nothing to read (_nothing_to_read: drawn or hidden) takes only a message with nothing to read: its words are a stub or a footer, which a
    longer reply may hold too, and that reply would be left with no copy."""
    out: dict[int, _Line] = {}
    stamps = [_stamp_ms(m) for m in msgs]
    by_role: dict[str, tuple[list[float], list[int]]] = {}
    for role in {m.get("role") for m in msgs}:
        order = sorted((i for i, m in enumerate(msgs) if m.get("role") == role), key=lambda i: (stamps[i], i))
        by_role[role] = ([stamps[i] for i in order], order)
    texts: dict[int, str] = {}
    seen: list[tuple[_Line, bool]] = []      # the shown user lines so far, and whether each claimed a transcript message
    gone: set[int] = skip if skip is not None else set()
    for ln in lines:
        if ln.sent or not ln.words or (ln.role == "user" and not ln.shown):
            continue
        best, gap = None, 0.0
        if ln.role in by_role:
            keys, order = by_role[ln.role]
            for k in range(bisect.bisect_left(keys, ln.ts - MATCH_MS), bisect.bisect_right(keys, ln.ts + MATCH_MS)):
                i = order[k]
                if i in out:
                    continue
                if i not in texts:
                    texts[i] = CS._norm(_words(msgs[i]))
                if not _same_words(texts[i], ln.words):
                    continue
                if texts[i] != ln.words and _nothing_to_read(ln.role, ln.r["body"]) and not CK.is_void(_words(msgs[i]), "other"):
                    continue
                d = abs(stamps[i] - ln.ts)
                if best is None or d < gap or (d == gap and i < best):
                    best, gap = i, d
        if best is not None:
            out[best] = ln
        if ln.role != "user" or not ln.shown:
            continue
        twin = None
        if best is None:
            for x, claimed in reversed(seen):
                if ln.ts - x.ts > DUP_MS:
                    break
                if id(x) not in gone and abs(ln.ts - x.ts) <= DUP_MS and _same_words(x.words, ln.words):
                    twin = (x, claimed)
                    break
        if twin is None:
            seen.append((ln, best is not None))
        elif twin[1] or len(twin[0].words) >= len(ln.words):
            gone.add(id(ln))
        else:      # two store-only lines: the one with more words (the chip) is the one drawn
            gone.add(id(twin[0]))
            seen.append((ln, False))
    return out


def _cursor(v: object) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, str)) or (isinstance(v, str) and not (v.isascii() and v.isdigit() and len(v) <= 18)):
        raise TR.BadCursor("cursor is not an integer")
    return int(v)


def _bounded(lines: list[_Line], lo_ms: float, hi_ms: float | None) -> list[_Line]:
    """The store lines whose transcript copies a page can hold: those within SLACK_S of the page's time window, however many lines that is. A line count
    would cut off a queued line whose delivery is further than that many lines on, and the later page would draw the delivery a second time; the time window
    is the same for a line and its copy on every page, so a message is drawn once whatever the page size."""
    return [ln for ln in lines if lo_ms - SLACK_S * 1000 <= ln.ts and (hi_ms is None or ln.ts < hi_ms + SLACK_S * 1000)]


def _cursor_of(pos: int) -> int:
    """The page cursor of a transcript position: a number no store line's `seq` reaches, and 0 for the transcript's start."""
    return TBASE + pos if pos > 0 else 0


def _finish(doc: dict, msgs: list[dict], host: str) -> dict:
    out = OB.tap_view(CK.with_cards([dict(m) for m in msgs], host))
    return {**doc, "messages": out, "cards": {m["uuid"]: m["cards"] for m in out if "cards" in m}}


def _history(path: Path, sess, owner: str, store_start: float, held: set[str], n: int, rest: bool, draw: frozenset, pos: int | None = None):
    """The transcript's messages older than the store's first line (`store_start`, epoch ms), read as the old path reads them, from byte `pos` back (None: from
    the first store line's time): (messages, the cursor of the page before, whether the transcript's start is in). `held`: uuids the store part draws (or the
    store keeps off the screen), left out so no message is drawn twice."""
    if pos is None:
        pos = _pos_at(path, store_start / 1000)
    if pos <= 0:
        return [], 0, True
    msgs, cursor, start = CTH.read_before(path, sess.session_id, owner, pos, n, rest, draw)
    return [m for m in msgs if m["uuid"] not in held], cursor, start


def _older(*, name, sess, path, owner, n, pos, host, cache, rest, state_dir, webs, lines, store_start) -> dict:
    """The page of transcript history older than the store's first line, from byte `pos` back (a cursor of `answer`'s `before` that TBASE marks)."""
    draw = CC.draw(path, owner, state_dir=state_dir)
    at = store_start / 1000
    t_shown, t_held = _window(path, sess.session_id, owner, rest, draw, at - SLACK_S, at + SLACK_S, cache)
    msgs = t_shown + t_held
    near = [ln for ln in lines if store_start - SLACK_S * 1000 <= ln.ts < store_start + SLACK_S * 1000]
    held = {msgs[i]["uuid"] for i in _match(near, msgs) if _stamp_ms(msgs[i]) < store_start}
    got, cursor, start = _history(path, sess, owner, store_start, held, n, rest, draw, pos)
    got = CTH.without_free_words(got, CS.sends_only_since(state_dir, name))      # a store that rolled can start after the switch
    if webs:
        got = [_linked(m, webs) for m in got]
    got = _fold_files(got, _file_lines(lines))
    working = sess.status in ("busy", "waiting")
    return _finish({"session": name, "busy": bool(working and CTH.is_open(path, sess.session_id, owner)), "before": _cursor_of(cursor), "start": start}, got, host)


def _draws(lid: str, states: dict, changed: dict) -> bool:
    """Whether the queue leaves the store line `lid` on the screen: a shown send and every line that is no send, and a send folded behind the one that replaced
    it (chatstore.changed_sends) once it showed or the new one does."""
    if states.get(lid, DQ.SHOWN) == DQ.SHOWN:
        return True
    got = changed.get(lid)
    return bool(got and got["folded"] and got["drawn"])


def answer(*, name: str, sess, projects_dir: Path, owner: str, n: int, before, after, host: str, cache: dict, rest: bool = False,
           state_dir: Path | None = None, webs: dict[str, str] | None = None, now: float | None = None) -> dict:
    """The answer of GET /api/chat/thread for the chat session `name` (module docstring); at most one of `before` and `after` is given, and a bad one raises
    TR.BadCursor. `webs`: {board: web address} for the ids of a mid-turn line. `sess` may be None: the store alone is read. With no store line at all the old
    path answers (chatthread.answer); transcript history older than the store's first line is paged by the old path's reads (cursors TBASE + a byte position).
    `now`: epoch seconds for the hold's window (None: the clock; a test gives its own)."""
    now = time.time() if now is None else now
    webs = {b: w for b, w in (webs or {}).items() if b and w}
    path = TR.transcript_path(projects_dir, sess.cwd, sess.session_id) if sess is not None else None
    working = sess is not None and sess.status in ("busy", "waiting")
    mark = CT._mark_re(owner)
    rows = CS.lines(Path(state_dir), name) if state_dir is not None else []
    lines = _lines(rows, mark)
    queued, changed = CS.send_states(rows, SUP.released_at(state_dir)), CS.changed_sends(rows, SUP.released_at(state_dir))
    replaced = SUP.uuids(state_dir)     # what was written afresh or dropped: never drawn
    for ln in lines:
        # a send that waits on its ready row, that his message withdrew, or folded and never shown
        if ln.r["id"] in replaced or not _draws(ln.r["id"], queued, changed):
            ln.shown = False
    cut = _cursor(before) if before is not None else None
    if not lines:       # no store line: the transcript alone, as the old path draws it
        old = str(cut - TBASE) if cut is not None and cut >= TBASE else before
        return CTH.answer(name=name, sess=sess, projects_dir=projects_dir, owner=owner, n=n, before=old, around=None, after=after, host=host, cache=cache,
                          rest=rest, state_dir=state_dir)
    store_start = min(ln.ts for ln in lines)
    if cut is not None and cut >= TBASE:
        if path is None:
            return {"session": name, "messages": [], "before": 0, "start": True, "busy": False, "cards": {}}
        return _older(name=name, sess=sess, path=path, owner=owner, n=n, pos=cut - TBASE, host=host, cache=cache, rest=rest, state_dir=state_dir, webs=webs,
                      lines=lines, store_start=store_start)
    vis = [ln for ln in lines if ln.shown and ln.words]
    quiet = not vis and any(ln.role == "user" and not ln.shown for ln in lines)      # cancelled lines alone: the transcript is still read
    # the page's store lines, and the time it covers: from its first line to the next page's first
    if before is not None:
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
    first = not page or page[0] is vis[0]      # the page reaches the store's first line
    lo_ms = (store_start if first else page[0].ts) if page else store_start if quiet else 0     # the first page covers the time from the store's start
    hi_ms = nxt.ts if nxt is not None else None
    first_seq, last_seq = (page[0].seq, page[-1].seq) if page else (0, 0)
    at_end = nxt is None and (after is None or not page or page[-1] is vis[-1])
    on_page = {id(ln) for ln in page}

    t_shown: list[dict] = []
    t_held: list[dict] = []
    draw = None
    drawable: frozenset = frozenset()
    if path is not None and (page or quiet):
        draw = CC.draw(path, owner, now, state_dir=state_dir)
        drawable = CC.drawable(path, owner, state_dir, now)      # the same memo as `draw`: no second read
        t_shown, t_held = _window(path, sess.session_id, owner, rest, draw, lo_ms / 1000 - SLACK_S, None if hi_ms is None else hi_ms / 1000 + SLACK_S, cache)
    all_msgs = t_shown + t_held
    twins: set[int] = set()
    matched = _match(_bounded(lines, lo_ms, hi_ms), all_msgs, twins)

    kept: list[dict] = []
    since = CS.sends_only_since(state_dir, name)
    got: set[int] = set()              # the store lines of this page that the transcript's messages stand for, or that wait
    copy_of = {id(ln): all_msgs[i].get("uuid") for i, ln in matched.items()}
    opened = SUP.released(state_dir)    # the held replies a tap on their ready row released
    for ln in page:                    # the hold: a waiting line is neither drawn as the transcript's message nor built from the line
        if _waits(ln, mark, owner, copy_of.get(id(ln)), drawable, now, opened, replaced):
            got.add(id(ln))
    for i, m in enumerate(all_msgs):
        ln = matched.get(i)
        if ln is not None:
            if id(ln) in on_page:
                if id(ln) in got:
                    continue
                got.add(id(ln))
                kept.append({**m, "recovered": True} if ln.r.get("recovered") else m)    # the store line is on this page: drawn as the transcript has it
            continue                   # on another page, or the store keeps it off the screen
        if i >= len(t_shown) or not (lo_ms <= _stamp_ms(m) and (hi_ms is None or _stamp_ms(m) < hi_ms)):
            continue
        for m in CTH.without_free_words([m], since):
            kept.append(_linked(m, webs) if webs else m)
    stamps = [_stamp_ms(m) for m in kept]
    for ln in page:
        if id(ln) in got or id(ln) in twins:
            continue
        m = _built(ln.r, ln.role, mark)
        if m is None:
            continue
        if webs:
            m = _linked(m, webs)
        at = len(kept)
        while at > 0 and stamps[at - 1] > ln.ts:
            at -= 1
        kept.insert(at, m)
        stamps.insert(at, ln.ts)

    kept = _fold_files(kept, _file_lines(lines))
    # a released reply stands where it was sent, above newer lines: `pinned` keeps it in an open page when one read before the tap arrives after it (the stream's)
    kept = [{**m, "pinned": True} if m.get("uuid") in opened else m for m in kept]
    open_ = bool(working and path is not None and CTH.is_open(path, sess.session_id, owner))
    doc: dict = {"session": name, "busy": bool(working and open_)}
    if after is not None:
        doc.update(after=last_seq, end=at_end)
    else:
        back, start = first_seq, False
        if first:      # the store's start: the transcript's history before it goes on, by the old path's reads
            if path is None:
                back, start = 0, True
            else:
                held = {all_msgs[i]["uuid"] for i in matched if _stamp_ms(all_msgs[i]) < store_start}
                pos = _pos_at(path, store_start / 1000)
                more = False
                if pos > 0:      # is there a message older than the store's start (one read of one message)
                    probe, cursor, _ = _history(path, sess, owner, store_start, held, 1, rest, draw if draw is not None else CC.draw(path, owner, state_dir=state_dir), pos)
                    more = bool(probe) or cursor > 0
                back, start = (_cursor_of(pos), False) if more else (0, True)
        doc.update(before=back, start=start)
        if before is None:
            doc["offset"] = last_seq
    if changed:      # every replaced send, not this page's alone: an old message the page already holds is folded or marked by the newest read
        # a send is drawn under its store id (`_match` gives it no transcript copy), so these are the uuids the page holds
        doc["changed"] = {old: {"by": c["by"], "at": _iso(c["at"]), "folded": c["folded"], "waiting": c["waiting"]} for old, c in changed.items()}
    return _finish(doc, kept, host)
