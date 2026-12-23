"""The chat session's transcript, with the turns the owner did not start kept back (the server's half of the kept-back switch).

The chat session (SALA_CHAT_SESSION) is opened in sala's own view of a session: the same reads (GET /api/s/<pid>/transcript, the stream, the
sleeping session's transcript) and the same renderer. For that one session the server changes what those reads hold, by the rule in chatturns.py
(its module docstring is the rule: who started a turn is read from the line's own record of where its text came from, a line it does not
recognize counts as delivered):

  - a turn the owner started streams WHOLE, every line as sala shows it (tool calls, narration, results), as it arrives;
  - a turn something else started (another session, the board, sala, a background task, a plugin, a hook) is kept back: its lines are not sent. In
    their place goes ONE message of role "kept", at the place the turn started: {"uuid", "role": "kept", "ts", "blocks": [], "kept": {"src":
    {kind, name}, "what", "did", "open"}}. It is sent again with the same uuid when the turn's reply lands (the page replaces the line it has),
    so a line is never lost and never doubled;
  - a hidden turn whose whole reply is `No response requested.` or a bare "nothing to tell" line (trimmed; no other extra word, and no image or other block beside it), alone or with only the Stop-hook footer in its known shapes (see is_stub), shows nothing and is not counted unread;
    a hidden turn's reply that is only the reply-class label and the Write-up / Board / Page notes (nothing left once the page's footer cut is made: chatturns.is_empty_body) is the same (is_void);
  - a hidden turn whose reply opens with the owner's mark, `[for <owner>]`, is shown as that reply alone, the mark taken off, and its kept line
    is withdrawn: {"uuid", "role": "kept", "gone": true} (the mark is never displayed, in any turn);
  - a hidden turn whose first message carries the scheduled-turn mark (`[scheduled-turn]` at the start of the text, past the arrival header: chatturns.is_scheduled)
    shows every reply, as a reply with the owner's mark shows, and has no kept line. No other reply of a hidden turn reaches the page; the thread and the unread
    count run the same rule;
  - the owner speaking into a turn something else started makes it his: its kept line stays (the delivered message is on record) with "open"
    false, and everything from there on is shown;
  - the owner's `!` shell command is their message: it, its output and what the session answers to it are shown. A command that found no turn
    open ends its turn at the output, so the next delivered line is kept back as any other; a line of the model's takes the turn up again;
  - a background task's notice (a `<task-notification>` line: a subagent or a background command finished) is not drawn at all: not as the pill it is in a
    turn the owner started, and not as a kept line when it starts a turn of its own (that turn's lines stay back, as any hidden turn's, and a reply that
    opens with the owner's mark still shows). Such a turn is not counted either (chatturns.kept_today skips `Turn.task`), so the count stays the number
    of lines. Only this view drops it; the transcript file and every other session's reads keep it.

THE PLAIN VIEW (Keeper(plain=True), the transcript and stream reads with ?all=1: the session's own address, every turn). It draws every row the plain read of any
session draws (no kept line, no mark taken off, no cards), in the same whole-turn pages, with two kinds of reply left out of a turn the owner did not start: the stub
(is_stub, and not in a scheduled turn) and a reply a Stop hook refused, which the transcript records as the assistant line right before a `Stop hook feedback:` line
(the line classify_user calls a continuation). A reply that opens with the owner's mark, and any reply of a scheduled turn, is drawn at once. Any other reply of such
a turn is held until the next line that says anything (a hook line drops it, any other line lets it go); the stream lets it go after one idle look (Keeper.flush).
A turn the owner started is drawn whole, refused replies included.

One state machine does all of it (Keeper), fed the transcript's lines in FILE order, so a page of history, an older page, a page around a Search
result and the live stream agree. A read starts from a point where no turn is open (just after a closing reply, found by looking back), and pages
hold whole turns, so a page never cuts a turn in two and the cursor of an older page is always the start of a turn. A line that belongs to no turn
(the file starts there, or the look back found no closing reply) is shown, never dropped.

A reply of this session that links a /mockup/<n> page of this site or a claude.ai artifact carries `cards` (with_cards: chatpage.cards,
read from the reply's text blocks alone, nothing fetched): [{"kind": "mockup" | "artifact", "url", "title", and "n" for a mockup}], which the page draws as link
cards under the reply. A message without such a link has no `cards` key.

The count of the switch is chatturns.kept_today (the same rule, over the turns of today); a test holds that it equals the kept lines.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import chatpage as CP
from . import chatturns as CT
from . import transcript as TR

KEPT = "kept"
STUB = "No response requested."   # a reply of this text alone (trimmed, no image or other block) of a turn the owner did not start is not drawn and not counted
STUB_KO = "\uc694\uccad\ubc1b\uc740 \uc751\ub2f5\uc740 \uc5c6\uc2b5\ub2c8\ub2e4."   # the Korean sentence for "No response requested."; the repo keeps Hangul out of source files by rule, so it is written as escapes
STUBS = (STUB, STUB_KO)
_REASON = r"(?:[,:].*)?"
_WRITEUP = re.compile(r"Write-up:(?:\s*|\s*none" + _REASON + ")")
_BOARD = re.compile(r"Board:(?:\s*|\s*(?:no change|updated)" + _REASON + ")")
_ID = r"(?:[A-Za-z0-9_-]+#)?\d+"
_BULLET = re.compile(r"- (?:" + _ID + r"|\[" + _ID + r"\]\([^\s)]+\)): (?:no change|updated)" + _REASON)   # `- 12: ...`, `- name#12: ...` or the link form `- [name#12](url): ...`
# A first line that says only "nothing to tell the owner", whole line, one final period at most (a second sentence is content). Korean as escapes: [\uc9c0\uae08[\uc740]] [<token>\uaed8] [\uc9c0\uae08] [\ub530\ub85c]
# \ub9d0\uc500\ub4dc\ub9b4 (\uac83\uc740|\uac83\uc774|\uac8c) \uc5c6\uc2b5\ub2c8\ub2e4
_NOTHING = re.compile(
    r"(?:\uc9c0\uae08\uc740? )?(?:\S*\uaed8 )?(?:\uc9c0\uae08 )?(?:\ub530\ub85c )?\ub9d0\uc500\ub4dc\ub9b4 (?:\uac83\uc740|\uac83\uc774|\uac8c) \uc5c6\uc2b5\ub2c8\ub2e4\.?"
    r"|[Nn]othing (?:new )?to report\.?|[Nn]othing (?:to tell|for) \S+ right now\.?")


def is_hook_feedback(d: dict, e: dict | None = None) -> bool:
    """`d` is the Stop hook's feedback line: a meta user line with no origin that classify_user calls a continuation and whose text opens with the hook's words.
    `e` is classify_user(d), when the caller has it."""
    if d.get("type") != "user" or d.get("isMeta") is not True or d.get("origin") is not None:
        return False
    e = e if e is not None else CT.classify_user(d)
    return bool(e) and e["by"] == "other" and bool(e.get("cont")) and e["text"].startswith(CT._CONTINUATION_TEXT)


def is_refusal(d: dict) -> bool:
    """`d` says a Stop hook refused the reply before it: the feedback line (is_hook_feedback), or a `stop_hook_summary` system line with a non-empty `hookErrors`."""
    if d.get("type") == "system" and d.get("subtype") == "stop_hook_summary":
        errs = d.get("hookErrors")
        return isinstance(errs, list) and bool(errs)
    return is_hook_feedback(d)


def is_stub(text: str) -> bool:
    """Whether a reply is the stub and nothing a reader needs: a first line that is `No response requested.` (or its Korean form, STUB_KO) or says only that there is nothing to tell
    the owner (`Nothing to report.`, `Nothing to tell <name> right now.`, the Korean "no need to tell you anything right now" in its plain polite forms: _NOTHING, the whole line, no second
    sentence) and, besides it, only the footer a Stop hook has the session
    append, in its known shapes: `Write-up: none` (then end of line, or `,`/`:` and a reason); `Board: no change|updated` (same ending); a bare
    `Board:` with `- <item id>: no change|updated, <reason>` bullets under it (an id is `<name>#<number>` or a number, bare or as a link `[<id>](<url>)`). Blank lines are ignored. Any
    other line, a `Write-up:` that says anything but none, or a bullet with no `Board:` line above it, is a reply and shows. The one place that decides it."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines or not (lines[0] in STUBS or _NOTHING.fullmatch(lines[0])):
        return False
    board = False
    for ln in lines[1:]:
        if _WRITEUP.fullmatch(ln):
            board = False
        elif _BOARD.fullmatch(ln):
            board = True
        elif not (board and _BULLET.fullmatch(ln)):
            return False
    return True


def is_filler(text: str) -> bool:
    """Whether a reply is the filler line `No response requested.` and nothing to read beside it (the hidden markers, the reply-class label and the Stop-hook
    footer aside). A turn that already sent a message keeps it off the chat (chatstore._covered)."""
    said = CT.unlabeled(CT.strip_markers(text)).strip()
    return said.partition("\n")[0].rstrip() == STUB and is_stub(said)


def is_void(text: str, by: str | None) -> bool:
    """Whether a reply is drawn nowhere: the stub (is_stub, in any turn), or, in a turn the owner did not start (`by` is not "human"), a reply with an empty body
    (CT.is_empty_body). A reply of a turn the owner started with an empty body is drawn as it always was. The one place that decides it; every reader of is_stub asks this.
    The hidden markers come off first: a stored line still ends in them."""
    text = CT.strip_markers(text)
    return is_stub(CT.unlabeled(text)) or (by != "human" and CT.is_empty_body(text))


SYNC_MAX = 8 << 20        # how far back a read looks for a point where no turn is open
WINDOW_FIRST = 1 << 20    # the first window of a read of the end of the file; doubled until the page is full
SCAN_MAX = 64 << 20       # a read gives up growing here (as read_tail does), the cursor says where to go on from
CHUNK = TR.CHUNK


def _kept_msg(uuid: str, ts: object, src: dict, what: str, did: str, open_: bool) -> dict:
    return {"uuid": uuid, "role": KEPT, "ts": ts, "blocks": [],
            "kept": {"src": {"kind": src.get("kind", "other"), "name": src.get("name", "")}, "what": what, "did": did, "open": open_}}


def _gone_msg(uuid: str) -> dict:
    return {"uuid": uuid, "role": KEPT, "ts": None, "blocks": [], "gone": True}


def _strip_mark(m: dict, mark) -> dict:
    """The owner's mark taken off the first text block of a shown reply (a reply that is only the mark keeps its text: nothing is dropped). When the mark opens
    an urgent marker line (`[for <owner>] urgent: <reason>`) the whole line goes too; a reply that is only that line shows its reason (CT.shown_text)."""
    for b in m.get("blocks", []):
        if b.get("kind") == "text":
            raw = CT.unlabeled(b.get("text") or "")      # the reply-class label never shows
            body = (CT.shown_text(raw, mark) or mark.sub("", raw, count=1).strip()) if mark.match(raw) else ""
            if body:
                b["text"] = body
            elif raw.strip():
                b["text"] = raw
            else:
                m["blocks"] = [x for x in m["blocks"] if x is not b]     # a reply that is only the label shows nothing
            break
    return _strip_addressed(m)


def _strip_addressed(m: dict) -> dict:
    """The addressed and kept markers (CT.strip_markers) taken off the end of the last text block of a shown reply; a block that is only the marker goes. A reply with no marker is untouched."""
    for b in reversed(m.get("blocks", [])):
        if b.get("kind") == "text":
            text = b.get("text") or ""
            if CT.strip_markers(text) != text:
                if CT.strip_markers(text).strip():
                    b["text"] = CT.strip_markers(text)
                else:
                    m["blocks"] = [x for x in m["blocks"] if x is not b]
            break
    return m


def with_cards(msgs: list[dict], host: str) -> list[dict]:
    """`msgs` (a read's messages, built fresh by each read) with `cards` added to every reply that holds a link to a mockup page of this site (`host`) or to a
    claude.ai artifact: chatpage.cards over the reply's text blocks, in order, each address once, at most CARDS_MAX. A mockup card has no title (the page
    words it "Canvas <n>"), an artifact's is its link text; nothing is fetched. Only a reply (role "assistant") gets cards, and a reply with no such link has no key."""
    for m in msgs:
        if m.get("role") != "assistant":
            continue
        text = "\n".join(b.get("text") or "" for b in m.get("blocks", []) if b.get("kind") == "text")
        c = CP.cards(text, host) if text else []
        if c:
            m["cards"] = c
    return msgs


def _text_only(content: object) -> bool:
    """Whether a message holds text and nothing else: a block of any other kind (an image, a file) keeps the message in sight."""
    return isinstance(content, str) or (isinstance(content, list) and all(isinstance(b, dict) and b.get("type") == "text" for b in content))


class Keeper:
    """The state of the turn a transcript is in, and what each next line shows. feed(d, strict) -> the messages that line adds to the page, in
    order: display messages (as transcript.parse_line makes them) and kept lines (a role "kept" message, which replaces an earlier one with its
    uuid, or {"gone": true}, which withdraws it). `turn` counts the turns started so far (a page groups its messages by it)."""

    def __init__(self, session_id: str, owner: str, plain: bool = False, draw: frozenset = frozenset()):
        self.draw = draw                # the uuids of the replies the causal rule draws in a turn the owner did not start (chatcausal.py); empty: the rule of the module text
        self.plain = plain              # the plain view (module docstring): every row, less the stubs and the refused replies of a turn the owner did not start
        self.pending: list[dict] = []   # plain: the reply of a turn the owner did not start, held until the next line shows whether a Stop hook refused it
        self.sid = session_id
        self.mark = CT._mark_re(owner)
        self.by: str | None = None      # who started the turn the transcript is in: "human", "other", or None before the first
        self.open = False
        self.replies = 0                # closing replies the turn has had (a hook's follow-up reopens it)
        self.kept: dict | None = None   # the kept line of the open hidden turn, while it stands
        self.owned = False              # a reply of the hidden turn showed: its kept line is withdrawn for good
        self.turn = 0
        self.bang: bool | None = None   # the owner's `!` command whose output is still to come: whether a turn was open as it was typed
        self.stopped = False            # the turn ended with no reply: a line of the model's takes it up again
        self.scheduled = False   # the hidden turn's first message carries the scheduled-turn mark (chatturns.is_scheduled): every reply of it shows

    # -- the parts ---------------------------------------------------------
    def _shown(self, d: dict) -> list[dict]:
        m = TR.parse_line(d, self.sid)
        if m is None:
            return []
        if self.plain:
            if m["role"] != "assistant":
                return [m]
            _strip_addressed(m)
            return [m] if m["blocks"] else []      # a reply that was only the marker shows nothing, as a reply that is only the label does
        if m["role"] == "assistant":
            _strip_mark(m, self.mark)
            if not m["blocks"]:
                return []
        return [m]

    def _start(self, by: str) -> None:
        self.by, self.open, self.replies, self.kept, self.owned, self.scheduled = by, True, 0, None, False, False
        self.turn += 1

    def _stop(self) -> None:
        """The turn is over without a reply: closed, and no hook's follow-up reopens it, so the next delivered line starts a turn of its own."""
        self.open, self.replies, self.stopped = False, 0, True

    def _resume(self, d: dict) -> None:
        """A line of the model's takes up a turn that ended with no reply."""
        if self.stopped and CT.from_model(d):
            self.stopped, self.open = False, True

    def _bang_end(self, d: dict) -> bool:
        """Whether a line is the output of the owner's `!` command. A command that found no turn open ends its turn here."""
        if self.bang is None or not CT.bang_output(d):
            return False
        if not self.bang:
            self._stop()
        self.bang = None
        return True

    def _kept_copy(self) -> dict:
        k = self.kept
        return _kept_msg(k["uuid"], k["ts"], k["kept"]["src"], k["kept"]["what"], k["kept"]["did"], k["kept"]["open"])

    def settle(self, d: dict) -> list[dict]:
        """Plain view: what the held reply becomes as line `d` comes: dropped when `d` is the Stop hook's feedback (the reply was refused), let go when `d` is
        any other user or assistant line that starts, continues or answers something, kept when `d` says nothing (an attachment, a tool result). Call it before feed."""
        if not self.pending:
            return []
        if d.get("type") != "assistant":
            e = CT.classify_user(d)
            if e is None:
                return []
            if is_hook_feedback(d, e):
                self.pending = []
                return []
        return self.flush()

    def flush(self) -> list[dict]:
        """Plain view: the held reply, now that nothing refused it."""
        out, self.pending = self.pending, []
        return out

    # -- one line ----------------------------------------------------------
    def feed(self, d: dict, strict: bool = False) -> list[dict]:
        if not isinstance(d, dict):
            return []
        if d.get("type") == "assistant":
            self._resume(d)
            return self._assistant(d, strict)
        e = CT.classify_user(d)
        if e is None:     # a tool result, a command's own output, a sidechain or a summary: part of the turn it is in
            out = [] if self.by == "other" and not self.plain else self._shown(d)
            self._bang_end(d)
            return out
        self.bang, self.stopped = self.open if e.get("bang") else None, False
        if e["by"] == "human":
            out: list[dict] = []
            if self.open and self.by == "other":      # they spoke into a turn something else started: it is theirs now
                if self.kept is not None:
                    self.kept["kept"]["open"] = False
                    out.append(self._kept_copy())
                    self.kept = None
                self.by = "human"
            elif not (self.open and self.by == "human"):
                self._start("human")
            return out + self._shown(d)
        # delivered: it joins an open turn, goes on a closed one as a hook's follow-up, or starts a hidden turn
        task = e["src"].get("kind") == "task"      # a background task's notice: drawn nowhere in this view
        if self.open:
            return [] if (self.by == "other" or task) and not self.plain else self._shown(d)
        if e.get("cont") and self.by is not None and self.replies:
            self.open = True
            return [] if self.by == "other" and not self.plain else self._shown(d)
        if self.plain and e.get("cont") and self.by is None and e["text"].startswith(CT._CONTINUATION_TEXT):
            self._start("human")      # a page that starts at a hook's line (after a closing reply): the turn it belongs to began earlier, and nothing says it was not the owner's
            return self._shown(d)
        self._start("other")
        self.scheduled = bool(e.get("scheduled"))
        if self.plain:
            return self._shown(d)
        if task or self.scheduled:
            return []          # a hidden turn with no kept line (and no count: chatturns.kept_today); its reply for the owner still shows
        uuid = e.get("uuid") or f"kept-{e.get('ts') or self.turn}"
        src = {**e["src"], "text": e["text"], "images": e["images"]}
        self.kept = _kept_msg(uuid, d.get("timestamp"), e["src"], CT._phrase(src), "", True)
        return [self._kept_copy()]

    def _assistant(self, d: dict, strict: bool) -> list[dict]:
        r = CT.reply_of(d, strict)
        if r is None:                                  # a tool call, narration, an empty or unfinished line: part of the turn it is in
            return [] if self.by == "other" and not self.plain else self._shown(d)
        self.open = False
        self.replies += 1
        if self.by != "other":
            return self._shown(d)
        text = CT.unlabeled(r["text"])
        if self.plain:
            if self.scheduled or CT.says(self.mark, text, r.get("uuid"), self.draw):
                return self._shown(d)
            if is_void(r["text"], "other") and _text_only(d["message"]["content"]):
                return []
            self.pending = self._shown(d)
            return []
        if is_void(r["text"], "other") and _text_only(d["message"]["content"]):
            # the session's "nothing to say" to a peer or a task: no message, so no row and no unread count; the kept line, if one stands, closes
            if self.kept is None or self.owned:
                return []
            self.kept["kept"]["open"] = False
            return [self._kept_copy()]
        if self.scheduled or CT.says(self.mark, text, r.get("uuid"), self.draw) or (self.draw and r.get("uuid") in self.draw):
            # a hidden turn that speaks to the owner: the reply alone, without the mark, and its kept line withdrawn
            m = TR.parse_line(d, self.sid)
            out: list[dict] = []
            if m is not None:
                m["blocks"] = [b for b in m["blocks"] if b.get("kind") == "text"]
                _strip_mark(m, self.mark)
                if m["blocks"]:
                    out.append(m)
            if self.kept is not None:
                out.append(_gone_msg(self.kept["uuid"]))
                self.kept = None
            self.owned = True
            return out
        if self.kept is None or self.owned:
            return []
        self.kept["kept"]["did"] = CT._last_line(self.mark.sub("", text, count=1))
        self.kept["kept"]["open"] = False
        return [self._kept_copy()]


# ── reading ──────────────────────────────────────────────────────────────────
def _decode(line: bytes) -> dict | None:
    if b'"user"' not in line and b'"assistant"' not in line and b'"queued_command"' not in line:
        return None
    try:
        d = json.loads(line)
    except ValueError:
        return None
    return d if isinstance(d, dict) and d.get("type") in ("user", "assistant", "attachment") else None


def _lines(path: Path, start: int, end: int):
    """(offset, bytes) of each complete line in [start, end), `start` a line's start and `end` a line's start or the end of the complete lines."""
    with path.open("rb") as f:
        pos, leftover, left_at = start, b"", start
        while pos < end:
            f.seek(pos)
            data = leftover + f.read(min(CHUNK, end - pos))
            pos = f.tell()
            parts = data.split(b"\n")
            leftover = parts.pop()
            off = left_at
            for p in parts:
                yield off, p
                off += len(p) + 1
            left_at = off


def _sync(path: Path, pos: int) -> int:
    """A line start at or before `pos` where no turn is open: just after the nearest closing reply that ends before `pos`. When the look back
    (SYNC_MAX bytes) finds none: the start of the first whole line it holds, or 0."""
    if pos <= 0:
        return 0
    lo = max(0, pos - SYNC_MAX)
    with path.open("rb") as f:
        f.seek(lo)
        parts = f.read(pos - lo).split(b"\n")
    offs, o = [], lo
    for p in parts:
        offs.append(o)
        o += len(p) + 1
    first = 1 if lo > 0 else 0          # the first piece is the tail of a line that began before `lo`
    for i in range(len(parts) - 2, first - 1, -1):      # the last piece is the head of the line `pos` cuts (empty when `pos` is a line's start)
        p = parts[i]
        if b'"assistant"' not in p:
            continue
        try:
            d = json.loads(p)
        except ValueError:
            continue
        if isinstance(d, dict) and CT.reply_of(d, True) is not None:
            return offs[i] + len(p) + 1
    return offs[first] if first < len(parts) - 1 else 0


def _fold(items: list[dict], by_kept: dict, off: int, turn: int, m: dict) -> None:
    """One message into a page's list: a kept line sent again takes the place of the first, a withdrawn one leaves (or, when it is not in the
    page, goes on as a message of its own, for the live stream)."""
    if m.get("role") != KEPT:
        items.append({"off": off, "turn": turn, "m": m})
        return
    u = m["uuid"]
    if m.get("gone"):
        it = by_kept.pop(u, None)
        if it is not None:
            it["m"] = None
        else:
            items.append({"off": off, "turn": turn, "m": m})
        return
    it = by_kept.get(u)
    if it is not None:
        it["m"] = m
        return
    it = {"off": off, "turn": turn, "m": m}
    by_kept[u] = it
    items.append(it)


def _scan(path: Path, sid: str, owner: str, start: int, end: int, strict: bool, keeper: Keeper | None = None, plain: bool = False) -> tuple[list[dict], Keeper]:
    kp = keeper or Keeper(sid, owner, plain)
    items: list[dict] = []
    by_kept: dict = {}
    tstart: dict[int, int] = {}
    for off, line in _lines(path, start, end):
        d = _decode(line)
        if d is None:
            continue
        d = TR.as_delivered(path, off, d)
        tstart.setdefault(kp.turn, off)       # every message of a turn is at the turn's start: a page's cursor is the start of a turn, never the middle of one
        for m in kp.settle(d):                # plain: a held reply goes (or is dropped) before the line that follows it, in the turn it is in
            _fold(items, by_kept, tstart[kp.turn], kp.turn, m)
        out = kp.feed(d, strict)
        tstart.setdefault(kp.turn, off)
        for m in out:
            _fold(items, by_kept, tstart[kp.turn], kp.turn, m)
    if keeper is None:                        # a read of its own ends with what it holds; the stream's keeper lets it go at its next idle look
        for m in kp.flush():
            _fold(items, by_kept, tstart.get(kp.turn, start), kp.turn, m)
    return [it for it in items if it["m"] is not None], kp


def _groups(items: list[dict]) -> list[list[dict]]:
    out: list[list[dict]] = []
    for it in items:
        if out and out[-1][0]["turn"] == it["turn"]:
            out[-1].append(it)
        else:
            out.append([it])
    return out


def read_back(path: Path, sid: str, owner: str, end: int, n: int, strict: bool = False,
              max_bytes: int = SCAN_MAX, plain: bool = False) -> tuple[list[dict], int, Keeper]:
    """The last `n` or more messages that end before byte `end` (a line's start), in whole turns, the cursor of the next older page (the start of
    the first turn taken; 0 when the file's start is in) and the Keeper in the state it reaches at `end`."""
    window = WINDOW_FIRST
    while True:
        want = max(0, end - window)
        b = _sync(path, want)
        items, kp = _scan(path, sid, owner, b, end, strict, plain=plain)
        groups = _groups(items)
        taken: list[list[dict]] = []
        count = 0
        for g in reversed(groups):
            taken.append(g)
            count += len(g)
            if count >= n:
                break
        taken.reverse()
        if count >= n or b == 0 or end - b >= max_bytes:
            msgs = [it["m"] for g in taken for it in g]
            if len(taken) == len(groups):
                cursor = 0 if b == 0 else b
            else:
                cursor = taken[0][0]["off"]
            return msgs, cursor, kp
        window *= 2


def read_tail_page(path: Path, sid: str, owner: str, n: int, strict: bool = False, plain: bool = False) -> tuple[list[dict], int, int, Keeper]:
    """(messages, cursor, end, keeper): the page the stream's reset and GET transcript send; `end` is where the live stream goes on from."""
    end = TR.complete_end(path)
    msgs, cursor, kp = read_back(path, sid, owner, end, n, strict, plain=plain)
    return msgs, cursor, end, kp


def read_before(path: Path, sid: str, owner: str, before: object, n: int, strict: bool = False, plain: bool = False) -> tuple[list[dict], int, bool]:
    """An older page: (messages, the new cursor, whether the file's start is in). A bad cursor raises TR.BadCursor."""
    end = TR.check_cursor(path, before)
    msgs, cursor, _ = read_back(path, sid, owner, end, n, strict, plain=plain)
    return msgs, cursor, cursor == 0


def read_fwd(path: Path, sid: str, owner: str, start: int, n: int, strict: bool = False,
             max_bytes: int = SCAN_MAX, plain: bool = False) -> tuple[list[dict], int, int]:
    """The `n` or more messages from byte `start` on (a turn's start), in whole turns: (messages, the cursor to go on from, the end of the
    complete lines). The cursor is the start of the first turn left out, or the end when the file's end is in."""
    end = TR.complete_end(path)
    window = WINDOW_FIRST
    while True:
        stop = min(end, start + window)
        b = _sync(path, start)
        items, _kp = _scan(path, sid, owner, b, stop, strict, plain=plain)
        items = [it for it in items if it["off"] >= start]
        groups = _groups(items)
        reached = stop >= end
        # a turn the window cuts is not whole: left for the next page unless it is the end of the file
        usable = groups if reached else groups[:-1]
        taken: list[list[dict]] = []
        count = 0
        for g in usable:
            taken.append(g)
            count += len(g)
            if count >= n:
                break
        if count >= n or reached or stop - start >= max_bytes:
            msgs = [it["m"] for g in taken for it in g]
            if len(taken) < len(groups):
                cursor = groups[len(taken)][0]["off"]
            else:
                cursor = end if reached else stop
            return msgs, cursor, end
        window *= 2


def read_after(path: Path, sid: str, owner: str, after: object, n: int, strict: bool = False, plain: bool = False) -> tuple[list[dict], int, bool]:
    start = TR.check_cursor(path, after)
    msgs, cursor, end = read_fwd(path, sid, owner, start, n, strict, plain=plain)
    return msgs, cursor, cursor >= end


def read_around(path: Path, sid: str, owner: str, at: object, n: int, strict: bool = False, plain: bool = False) -> dict:
    """A page around the line that starts at byte `at` (a Search result's pos), whole turns: the turn the line is in, older ones before it and
    newer ones after it, with the cursors and flags GET transcript?around= gives."""
    at = TR.check_cursor(path, at)
    b = _sync(path, at)
    # the start of the turn `at` is in: the last message at or before it (a line that shows nothing is in the turn the last message before it started)
    items, _kp = _scan(path, sid, owner, b, min(TR.complete_end(path), at + 1 + (1 << 20)), strict, plain=plain)
    first = [it["off"] for g in _groups(items) for it in g[:1] if it["off"] <= at]
    t = first[-1] if first else b
    half = max(1, n // 2)
    older, before, _ = read_back(path, sid, owner, t, half, strict, plain=plain)
    newer, after, end = read_fwd(path, sid, owner, t, max(1, n - len(older)), strict, plain=plain)
    return {"messages": older + newer, "before": before, "start": before == 0, "after": after, "end": after >= end}


def read_from(path: Path, keeper: Keeper, offset: int, strict: bool = False) -> tuple[list[dict], int]:
    """The stream's append: the messages the complete lines after `offset` add, given the state `keeper` is in, and the new offset."""
    end = TR.complete_end(path)
    if end <= offset:
        return [], offset
    items, _ = _scan(path, keeper.sid, "", offset, end, strict, keeper)
    return [it["m"] for it in items], end
