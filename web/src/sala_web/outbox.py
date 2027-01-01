"""The server's outbox: the messages the owner sends from a page, kept per session on disk until the session has taken them.

A message sent from any page goes to the session even while a turn runs (Claude Code queues it). What the page can not hand over at
once is HELD here, on the server, and sent when the pane can take it, in the order it was sent: a permission or question dialog is
open, the terminal's input box holds text, there is no input box, the session sleeps or its pane is gone. The browser keeps nothing
(it used to keep a sleeper's message in localStorage): a reload, a second tab and a phone all read the same list.

Text in the terminal's input line is never the owner's (he writes from the pages, never in the terminal sala drives), so it does not hold a message:
the sender clears the line first, and keeps what it cleared in a log of its own (ClearedLog, `<state dir>/outbox-cleared.jsonl`) so that it can be found.
A message waits only for what is not safe to press into: a dialog or overlay, no input box, a sleeping session, a pane that is not found.

One file per session, `<state dir>/outbox/<key>.json` (the key is the session's registry id, `key_of`; a session with no id keeps its name), written whole to a temporary file and renamed into place (mode 700 for the
folder, 600 for a file). A message is an entry with a state:

  held       waiting: `reason` says for what (REASONS); only the oldest held message is tried, the rest wait behind it ("ahead")
  typing     being pasted into the pane right now (a restart in this state leaves it `failed`: it may or may not have gone in)
  queued     pasted and submitted; the session has it (in its input queue or already taken) and no transcript line
             shows it yet. One still not shown after the session has been idle a while is failed (why "unsure")
  delivered  a transcript line shows the session took it
  withdrawn  the owner cancelled or edited it before it was typed
  failed     it could not be sent (`error` says why); the text stays, so Edit takes it back. One of unknown outcome
             (why "unsure") is kept however old, until the owner answers it (Retry, Edit or Dismiss)

A held entry counts its failed tries (`tries`, up to STUCK_TRIES); from then on the page says why it is not sent. When
that many tries in a row (`fails`) failed in the message's own send, with the pane ready at the look before each, it is
also marked `passed`: the messages behind it are sent, and it stays held, tried first at every pass, until it goes in or
the owner takes it back.

A held or failed message is taken back by withdrawing it. A queued one that the session has not read yet is first taken out of the
CLI's own queue (routes_outbox.py, _take_back): one Up pulls the whole queue into the input box, the transcript's popAll lines and the box itself
say what came back, and the others are typed again in order. The Up is not pressed while a message just typed has no transcript line
yet (the CLI writes it seconds after the Enter, and an Up pulls such a message too), nor while the box reads anything but empty. Text
in the box that is none of the messages is kept as a failed entry; a box that can not be read whole is left as it is. A box that draws a
long paste folded, or has rows out of view above, is read only when it holds the messages the popAll lines name, in their order, up to
its end, and nothing else (box_matches). Once the session has taken a message from its queue the answer is `tooLate`.

The matching of what the transcript shows (a user line, a queued_command attachment, a queue-operation line) is here as plain
functions, so that it is tested on made-up lines. Everything of the store runs on the event loop's thread, never in a worker.
"""

from __future__ import annotations

import contextlib
import functools
import json
import os
import re
import secrets
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path

from . import chatturns as CT
from . import clientkind as CK
from . import slashesc
from . import transcript as TR
from .appconst import TEXT_MAX

HELD, TYPING, QUEUED, DELIVERED, WITHDRAWN, FAILED = "held", "typing", "queued", "delivered", "withdrawn", "failed"
STATES = (HELD, TYPING, QUEUED, DELIVERED, WITHDRAWN, FAILED)
UNSENT = (HELD, TYPING, FAILED)   # never went in, and can be taken back
ACTIVE = (HELD, TYPING)        # the states sala still owns
# what a held message waits for; the page words each (static/app.js, app.pend.ob.*)
REASONS = ("asleep",           # the session sleeps: its pane has no Claude (the page asks for the wake)
           "gone",             # no session of that name is listed now (it may be relaunching)
           "pane",             # the session's pane is not found, or is not the session's own
           "tmux",             # tmux did not answer
           "noInput",          # the pane shows no input box (a menu, a screen being drawn, a woken session still loading)
           "dialog",           # a permission or question dialog is open: only its option number or esc passes
           "window",           # a window with no numbers is open (`detail`: its title): only esc passes, and closes it
           "draft",            # the terminal's input line holds text that sala could not clear (`detail` is that text)
           "ahead")            # an earlier message waits first
RETAIN_S = 6 * 3600            # how long an ended entry stays (the page shows it, then it goes); not an _unanswered one
SETTLE_WATCH_S = 3600      # how long after its failure a message of unknown outcome is looked for in the transcript
STUCK_TRIES = 4             # failed tries before the page says why a message is held (static/waiting.js, same number)
MAX_ENTRIES = 200
MAX_TEXT = TEXT_MAX
MAX_UNREAD = 1000              # chat-store lines of dropped entries that were never delivered, kept per session (not_read)
SLACK_MS = 3000                # a transcript line may be stamped this much before the entry's own clock


CLEARED_FILE = "outbox-cleared.jsonl"
CLEARED_MAX = 256 * 1024       # the log never grows past this: a write that would pass it keeps the newest half first


class NotFound(LookupError):
    pass


class TooLate(Exception):
    """The message is no longer sala's to take back (typed, queued or delivered); `entry` says which."""

    def __init__(self, entry: dict):
        super().__init__(entry["state"])
        self.entry = entry


_SAFE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")


def file_key(name: str) -> str:
    """The file stem a session name is kept under: the name itself when it is plain, else a made-safe form with a short hash,
    so that two odd names never share a file and no name can name a path."""
    if _SAFE_RE.match(name) and not name.endswith(".json"):
        return name
    import hashlib
    return re.sub(r"[^A-Za-z0-9._-]", "_", name).lstrip(".-")[:60] + "-" + hashlib.sha1(name.encode("utf-8", "replace")).hexdigest()[:10]


def key_of(s) -> str:
    """The key a session's list is kept under: its permanent registry id (it outlives a rename and a resume), else its name (a session with no registry row)."""
    return getattr(s, "agent_id", None) or s.name


def _now_ms() -> int:
    return int(time.time() * 1000)


def _unanswered(e: dict) -> bool:
    """A failure of unknown outcome the owner has not withdrawn: perhaps the only copy of a line that never arrived."""
    return e["state"] == FAILED and e.get("why") == "unsure"


class Outbox:
    """The per-session lists, in memory and on disk. `version(name)` changes with every change, which is what an open stream compares."""

    def __init__(self, root: Path, clock=_now_ms):
        self.root = Path(root)
        self._clock = clock
        self._boxes: dict[str, list[dict]] = {}
        self._versions: dict[str, int] = {}
        self._unread: dict[str, list[str]] = {}      # lines that stay hidden after their entry is dropped
        self._scanned = False
        self._adopted: set[str] = set()        # keys whose name-keyed lists were moved in (adopt)
        self._add_lock = threading.Lock()      # `add` reads the list for its cid and appends under it, so a cid never makes two entries
        self._posting: dict[object, tuple[str, str | None]] = {}      # a message not yet in its entry here: (key, its chat-store line once named)

    # ── disk ──────────────────────────────────────────────────────────────────────────────────────────────
    def _file(self, name: str) -> Path:
        return self.root / (file_key(name) + ".json")

    def _read(self, path: Path) -> tuple[str, list[dict], list[str]] | None:
        try:
            with open(path, "rb") as f:
                raw = f.read()      # all of it: cut short, the list reads as none and is written over
            d = json.loads(raw)
        except (OSError, ValueError):
            return None
        if not isinstance(d, dict) or not isinstance(d.get("name"), str) or not isinstance(d.get("messages"), list):
            return None
        out = []
        for e in d["messages"]:
            if isinstance(e, dict) and isinstance(e.get("id"), str) and e.get("state") in STATES and isinstance(e.get("text"), str):
                e.setdefault("uploads", [])
                out.append(e)
        unread = d.get("unread")
        return d["name"], out, [x for x in unread if isinstance(x, str)] if isinstance(unread, list) else []

    def _settle_after_restart(self, entries: list[dict]) -> bool:
        """An entry left `typing` by a stopped server may or may not have gone in: it is failed (its text stays, Edit takes it back), never resent."""
        changed = False
        for e in entries:
            if e["state"] == TYPING:
                e.update(state=FAILED, reason=None, why="unsure", updated=self._clock(),
                         error="sala-web restarted while this message was being typed; it may or may not have been sent")
                changed = True
        return changed

    def _load(self, name: str) -> list[dict]:
        box = self._boxes.get(name)
        if box is not None:
            return box
        got = self._read(self._file(name)) if self._file(name).exists() else None
        box = got[1] if got and got[0] == name else []
        self._boxes[name] = box
        self._unread[name] = got[2] if got and got[0] == name else []
        self._versions.setdefault(name, 1)
        if self._settle_after_restart(box):
            self._save(name)
        return box

    def _save(self, name: str) -> None:
        box = self._boxes[name]
        cutoff = self._clock() - RETAIN_S * 1000
        live = (HELD, TYPING, QUEUED)
        keep = [e for e in box if e["state"] in live or _unanswered(e) or e.get("updated", 0) >= cutoff]
        over = {e["id"] for e in [e for e in keep if not _unanswered(e)][:-MAX_ENTRIES]}    # nor does it count
        keep = [e for e in keep if e["id"] not in over]
        kept = {e["id"] for e in keep}
        unread = self._unread.get(name, []) + [e["line"] for e in box if e["id"] not in kept and e.get("line") and e["state"] != DELIVERED]
        self._unread[name] = unread = unread[-MAX_UNREAD:]
        box[:] = keep
        self._versions[name] = self._versions.get(name, 0) + 1
        path = self._file(name)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.root, 0o700)
        tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "name": name, "messages": box, **({"unread": unread} if unread else {})}, f, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def _scan(self) -> None:
        """At the first look, every session's file in the folder is read, so that work left by a stopped server is picked up."""
        if self._scanned:
            return
        self._scanned = True
        try:
            files = sorted(self.root.glob("*.json"))
        except OSError:
            return
        for p in files:
            got = self._read(p)
            if got and got[0] not in self._boxes:
                self._boxes[got[0]] = got[1]
                self._unread[got[0]] = got[2]
                self._versions.setdefault(got[0], 1)
                if self._settle_after_restart(got[1]):
                    self._save(got[0])

    def adopt(self, key: str, legacy: list[str]) -> bool:
        """Move the lists kept under `legacy` names (the session's name and its old ones, before lists were kept by id) into the list of `key`, once.
        The merged list is written under the key first and the old files are removed after, so a stop in between only repeats the merge: an entry
        already in the key's list (same id) is never added twice. True when anything moved. Safe to call at every request."""
        if key in self._adopted:
            return False
        with self._add_lock:
            moved = False
            names = [n for n in dict.fromkeys(legacy) if n and n != key]
            found: list[tuple[str, list[dict], list[str]]] = []
            gone: list[str] = []                   # names whose file is removed after the merge: read and merged, or not there at all
            for n in names:
                box, lines = self._boxes.get(n), self._unread.get(n, [])
                if self._file(n).exists():
                    got = self._read(self._file(n))
                    if not got or got[0] != n:
                        continue                   # unreadable or kept for another name: left on disk, never deleted unmerged (whatever a look cached)
                    if box is None:
                        box, lines = got[1], got[2]
                        self._settle_after_restart(box)
                gone.append(n)
                if box or lines:
                    found.append((n, box or [], lines))
            if found:
                mine = self._load(key)
                have = {e["id"] for e in mine}
                for _n, box, lines in found:
                    self._unread[key] += [x for x in lines if x not in self._unread[key]]
                    for e in box:
                        if e["id"] not in have:
                            have.add(e["id"])
                            mine.append(e)
                mine.sort(key=lambda e: e.get("created") or 0)
                self._save(key)
                moved = True
            for n in gone:
                self._boxes.pop(n, None)
                self._unread.pop(n, None)
                self._versions.pop(n, None)
                try:
                    self._file(n).unlink()
                except OSError:
                    pass
            self._adopted.add(key)
            return moved

    def adopt_for(self, s, rows=()) -> str:
        """The key of session `s`, after the lists kept under its names are moved into it (adopt). A name the session once had that another of `rows`
        carries now, or once had too, is not moved (the first is that session's, the second is no one's), so it is left alone. A session with no id keeps its name as its key and nothing moves. With no `rows` only the
        key is given and nothing moves (the holders of the old names are not known, and a move marks the key done, so a wrong one could not be repaired)."""
        key = key_of(s)
        if getattr(s, "agent_id", None) and rows:
            others = [x for x in rows if x is not s and getattr(x, "agent_id", None) != s.agent_id]
            held = {x.name for x in others} | {a for x in others for a in (getattr(x, "aliases", None) or ())}   # a name two sessions share moves to neither
            self.adopt(key, [s.name, *(a for a in s.aliases if a not in held)])
        return key

    # ── reading ───────────────────────────────────────────────────────────────────────────────────────────
    def version(self, name: str) -> int:
        self._load(name)
        return self._versions.get(name, 0)

    def entries(self, name: str) -> list[dict]:
        """The session's entries, oldest first, as copies (the page's view)."""
        return [dict(e) for e in self._load(name)]

    def get(self, name: str, mid: str) -> dict | None:
        for e in self._load(name):
            if e["id"] == mid:
                return e
        return None

    def names_with_work(self) -> list[str]:
        """Sessions that have a held, typing or queued entry: those the sender or the transcript check has work for."""
        self._scan()
        return [n for n, box in self._boxes.items() if any(e["state"] in (HELD, TYPING, QUEUED) for e in box)]

    def recent(self, window_ms: int) -> list[tuple[str, str]]:
        """(name, state) of every entry written less than `window_ms` ago."""
        self._scan()
        since = self._clock() - window_ms
        return [(n, e["state"]) for n, box in self._boxes.items() for e in box if (e.get("created") or 0) >= since]

    def names_unsent(self) -> set[str]:
        """Sessions with a message that never went in (UNSENT)."""
        self._scan()
        return {n for n, box in self._boxes.items() if any(e["state"] in UNSENT for e in box)}

    def names_unsettled(self) -> list[str]:
        """Sessions that have a failed entry of unknown outcome the transcript check still looks for (`unsettled`)."""
        self._scan()
        now = self._clock()
        return [n for n, box in self._boxes.items() if unsettled(box, now)]

    def counts(self, name: str) -> dict[str, int]:
        out: dict[str, int] = {}
        for e in self._load(name):
            out[e["state"]] = out.get(e["state"], 0) + 1
        return out

    def head(self, name: str, skip: set[str] | frozenset[str] = frozenset()) -> dict | None:
        """The message to try next: the oldest held one not in `skip`, and none while another is being typed."""
        box = self._load(name)
        if any(e["state"] == TYPING for e in box):
            return None
        return next((e for e in box if e["state"] == HELD and e["id"] not in skip), None)

    # ── writing ───────────────────────────────────────────────────────────────────────────────────────────
    @contextlib.contextmanager
    def posting(self, name: str):
        """Around a page's message from before its chat-store line is written until its entry here holds that line (not_read). Yields the call that
        names that line."""
        token = object()
        self._posting[token] = (name, None)
        try:
            yield lambda line: self._posting.__setitem__(token, (name, line))
        finally:
            del self._posting[token]

    def not_read(self, name: str) -> set[str]:
        """The chat-store lines of `name`'s messages that Claude has not read, which the page shows as their waiting or failed bubbles and the thread
        must not draw as sent: the line ids of the entries not delivered (held, typing, queued, failed, or withdrawn, so a cancel hides its line
        before the void line is written, and for good when that write fails), those of such entries since dropped from the list, and those of
        messages still being posted, which no entry holds yet."""
        box = self._load(name)
        held = {e.get("line") for e in box}
        ids = {e["line"] for e in box if e.get("line") and e["state"] != DELIVERED}
        ids.update(self._unread.get(name, ()))
        ids.update(line for key, line in self._posting.values() if key == name and line and line not in held)
        return ids

    def line_states(self, name: str) -> tuple[set[str], set[str]]:
        """(the chat-store lines of `name`'s messages still on their way, of those that did not get through).
        On the way: held, typing or queued. Not through: failed, or dropped from the list without having been
        delivered (chatmatters.py; a cancelled one is voided in the store as well)."""
        box = self._load(name)
        way = {e["line"] for e in box if e.get("line") and e["state"] in (HELD, TYPING, QUEUED)}
        lost = {e["line"] for e in box if e.get("line") and e["state"] == FAILED}
        return way, lost | set(self._unread.get(name, ()))

    def add(self, name: str, text: str, uploads: list[str], cid: str | None = None, line: str | None = None,
            plain: bool = False) -> tuple[dict, bool]:
        """A new held entry at the end of the list. A `cid` the list already has (the page asked twice) returns that entry, created False."""
        with self._add_lock:
            return self._add(name, text, uploads, cid, line, plain)

    def _add(self, name: str, text: str, uploads: list[str], cid: str | None, line: str | None,
             plain: bool) -> tuple[dict, bool]:
        box = self._load(name)
        if cid:
            for e in box:
                if e.get("cid") == cid:
                    return e, False
        now = self._clock()
        e = {"id": secrets.token_hex(5), "cid": cid or "", "text": text[:MAX_TEXT], "uploads": list(uploads), "state": HELD, "reason": None,
             "detail": "", "error": "", "created": now, "updated": now, "sentAt": None, "attempts": 0, "resent": False,
             "pasted": False, "pid": None, "procStart": None, "sessionId": ""}
        if plain:
            e["plain"] = True     # another machine's words: typed only into an empty prompt (sendcore.py)
        if line:
            e["line"] = line      # this message's line in the chat store (not_read; a cancel voids it)
        box.append(e)
        self._save(name)
        return e, True

    def update(self, name: str, mid: str, **fields) -> dict:
        e = self.get(name, mid)
        if e is None:
            raise NotFound(mid)
        before = {k: e.get(k) for k in fields}
        if before == fields:
            return e      # nothing changed: nothing written, no new version for the stream to send
        e.update(fields)
        e["updated"] = self._clock()
        self._save(name)
        return e

    def withdraw(self, name: str, mid: str) -> dict:
        """The owner's cancel or edit: a held or failed message becomes withdrawn. Raises TooLate for one the pane has (a queued one is taken
        out of the pane first, by the caller), NotFound for an unknown id.
        A withdrawn one asked for again is returned as it is."""
        e = self.get(name, mid)
        if e is None:
            raise NotFound(mid)
        if e["state"] == WITHDRAWN:
            return e
        if e["state"] not in (HELD, FAILED):
            raise TooLate(e)
        return self.update(name, mid, state=WITHDRAWN, reason=None, detail="")


# ── a message that is a tap on a ready row ────────────────────────────────────────────────────────────────
# The turn an earlier page sent when the owner tapped a ready row of the "In progress" list (the page no longer sends it; the transcripts hold such turns and
# the chat draws them as a short bubble):
#   [ready-tap] <when the line became ready> ready \u00b7 <the item's reference, with its board: demo#2386, demo-dev#s441> \u00b7 <the line>
#   (a line that names no board item has no reference part: `ready \u00b7 <the line>`, and a turn of the page before the reference was added has none either)
#   <READY_HINT: two English sentences for the session's model>
# The turn was the page's instruction, not the owner's words: the page draws only a short bubble of it, `\u21a9 <ref> <line>`, sent or waiting (ready_tap_short; static/waiting.js isReadyTapText: any user turn that starts with READY_TAP), and it holds no Hangul, which a language hook would read as the owner writing Korean.
# An older page sent a header with the Korean ready word (READY_WORD_OLD) and a Korean question (READY_ASK_OLD) in place of the English ones: such a turn is still a tap.
READY_TAP = "[ready-tap]"
READY_WORD = "ready"
READY_HINT = ("The owner tapped this ready row. Answer now about this line from live reads, not from memory of what was written earlier: "
              "start by naming the line in a few words, and give every time relative to now.")   # static/waiting.js READY_HINT, word for word
# The turn sala itself once sent for a ready row, when nobody tapped: the same first line, and the same rest, but the first sentence says so.
READY_HINT_AUTO = READY_HINT.replace("The owner tapped this ready row.", "Sala sent this ready row itself; the owner did not tap it.")
READY_WORD_OLD = "\uc900\ube44\ub428"
READY_ASK_OLD = "\uc544\uae4c \uadf8\uac74 \uc5b4\ub5bb\uac8c \ub410\uc5b4?"   # Korean, as escapes: static/i18n-ko.js is the only file that holds Hangul
READY_HINT_OLD = "Answer now from live state, with every time relative to now."
# the time is what the page's chatExactText makes: "09:05 KST", or with the date ("Sun, Nov 22, 15:10 KST"; the page's locale words): ends in HH:MM and a zone label
_WHEN = r" ([^\n\u00b7]{0,30}[0-2]\d:[0-5]\d [^\s\u00b7]{1,12}) "
# the item's reference as the page writes it (itemref.py REF_RE, but never a bare number: a board name and a number, or a letter id): `demo#2386`, `demo-dev#s441`, `s9`
_REF = r"((?:[A-Za-z][A-Za-z0-9_-]{0,39}#[a-z]?|[a-z])[1-9][0-9]{0,8})"
_READY_TURN = re.compile(re.escape(READY_TAP) + _WHEN + READY_WORD + " \u00b7 (?:" + _REF + " \u00b7 )?([^\n]+)\n" + "(?:" + re.escape(READY_HINT) + "|" + re.escape(READY_HINT_AUTO) + ")")
_READY_TURN_OLD = re.compile(re.escape(READY_TAP) + _WHEN + READY_WORD_OLD + " \u00b7 ([^\n]+)\n" + re.escape(READY_ASK_OLD) + "\n" + re.escape(READY_HINT_OLD))


def _ready_parts(text: str) -> tuple[str | None, str] | None:
    m = _READY_TURN.fullmatch(text)
    if m:
        return m.group(2), m.group(3)
    m = _READY_TURN_OLD.fullmatch(text)
    return (None, m.group(2)) if m else None


TAP_MARK = "↩"   # the arrow the owner's bubble of a tap starts with (static/waiting.js TAP_MARK)


def ready_tap_short(text: str) -> str | None:
    """What the owner sees of a tap's turn: `↩ <reference> <line>` (no reference part when the turn names none), `↩ ready` when the line is empty or the
    turn is only the tag. None when `text` is no tap's turn (it does not start with READY_TAP). The turn itself is never changed: this is the view
    of it (tap_view), the same text static/waiting.js readyTapShort makes."""
    if CT.is_click(text):
        return TAP_MARK + " " + READY_WORD      # the turn a click on a ready row types (chatopen.py): the owner sees a short line, never the prompt
    if not text.startswith(READY_TAP):
        return None
    p = _ready_parts(text)
    line = " ".join(p[1].split()) if p else ""
    if not line:
        return TAP_MARK + " " + READY_WORD
    return TAP_MARK + " " + (p[0] + " " if p[0] else "") + line


def _is_tap_block(b: dict) -> bool:
    return b.get("kind") == "text" and isinstance(b.get("text"), str) and (b["text"].startswith(READY_TAP) or CT.is_click(b["text"]))


def tap_view(msgs: list[dict]) -> list[dict]:
    """`msgs` (display messages, transcript.parse_line's shape) as a browser may be given them: a user text block that is a tap's turn (starts with
    READY_TAP, whatever shape) holds `ready_tap_short` of it instead, so no page, old or new, shows the tap's header, its sentences or the older
    Korean question. The messages passed in are never changed (they may be cached): a changed one is a copy. The stored transcript and what the
    session read are untouched. An assistant answer that quotes the tap in its own words is not touched."""
    out = []
    for m in msgs:
        blocks = m.get("blocks") if m.get("role") == "user" else None
        if blocks and any(_is_tap_block(b) for b in blocks):
            m = {**m, "blocks": [{**b, "text": ready_tap_short(b["text"]), "truncated": False, "tap": True} if _is_tap_block(b) else b for b in blocks]}
        out.append(m)
    return out


# ── what the page is given ────────────────────────────────────────────────────────────────────────────────
PUBLIC = ("id", "cid", "text", "uploads", "state", "reason", "detail", "error", "created", "updated", "sentAt", "attempts", "resent",
          "why", "tries", "passed")


def unsettled(entries: list[dict], now: int) -> list[dict]:
    """The failed entries of unknown outcome that the transcript may still show (SETTLE_WATCH_S from the failure),
    each with `sentAt` set to when it was written: no line before that is its own. One whose words another entry also
    has (unless withdrawn) is left out: the line may be that one's."""
    out = []
    for i, e in enumerate(entries):
        if e["state"] != FAILED or e.get("why") != "unsure" or now - e.get("updated", 0) > SETTLE_WATCH_S * 1000:
            continue
        others = entries[:i] + entries[i + 1:]
        if not any(x["state"] != WITHDRAWN and norm_text(x["text"]) == norm_text(e["text"]) for x in others):
            out.append({**e, "sentAt": e.get("created")})
    return out


def public(entries: list[dict]) -> list[dict]:
    """The entries as the page reads them. A held entry that is not the head says it waits for the one before it; one
    marked `passed` is waited for by none. A message being tried again after STUCK_TRIES failures still reads held, so
    its line on the page does not change."""
    out = []
    seen_active = False
    for e in entries:
        v = {k: e.get(k) for k in PUBLIC}
        v["text"] = CK.unstamp(v["text"])      # the "sent from" line (clientkind.stamp) is for the session, not for the page
        if e["state"] == TYPING and (e.get("tries") or 0) >= STUCK_TRIES:
            v["state"] = HELD
        if e["state"] in ACTIVE:
            if seen_active and e["state"] == HELD:
                v["reason"] = "ahead"
            seen_active = seen_active or not e.get("passed")
        out.append(v)
    return out


# ── what the transcript shows ─────────────────────────────────────────────────────────────────────────────
_WRAP_RE = re.compile(r"</?pasted_content(?:\s+id=\"[^\"]*\")?\s*>")
_CHIP_RE = re.compile(r"\[Image #\d+\]")
# what the input box draws in place of a long paste. Only a whole row "[Pasted text #1 +5 lines]" (5 = the paste's line breaks) or
# "[Pasted text #1]" (a long paste with none) can be read (box_matches); any other form is a part of the box that can not be seen
PASTE_CHIP_RE = re.compile(r"\[(?:\.\.\.)?(?:Pasted|Truncated) text #\d+")
_CHIP_ROW_RE = re.compile(r"\s*\[Pasted text #\d+(?: \+([1-9]\d*) lines)?\]\s*")
# when Claude Code 2.1.332 folds a paste (measured in a pane): more characters than this, counted as UTF-16 units with a tab as four
# spaces, or more line breaks than this
FOLD_PAST_CHARS = 800
FOLD_PAST_BREAKS = 2


def norm_text(text: object) -> str:
    """A message as the page and the transcript can both be compared: Claude Code's pasted_content wrapper and image chips out, whitespace collapsed
    (the same rule as the page's normText), and the "sent from" line (clientkind.stamp) off the end."""
    # the wrapper becomes a space as it always did; the stamp comes off again after it, for a folded paste can wrap the stamp, which then
    # is not at the end until the wrapper tag is gone
    unwrapped = CK.unstamp(_WRAP_RE.sub(" ", CK.unstamp(str(text or ""))))
    return re.sub(r"\s+", " ", slashesc.unescape(_CHIP_RE.sub(" ", unwrapped))).strip()


def ts_ms(ts: object) -> int | None:
    if isinstance(ts, (int, float)):
        return int(ts)
    if not isinstance(ts, str):
        return None
    try:
        return int(datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return None


def rows_from_messages(msgs: list[dict]) -> list[tuple[int, str, int]]:
    """(time ms, normalized text, image count) of the owner's lines among the transcript messages sala reads (user lines and queued_command
    attachments both come as role user; a notice, a task notification and a command output are not text blocks). A message Claude read
    mid-turn is taken at the time it was sent (`sentTs`): its `ts`, when Claude read it, can follow the send of a later message with the
    same words, which that line must not mark delivered."""
    rows = []
    for m in msgs:
        if m.get("role") != "user":
            continue
        t = ts_ms(m.get("sentTs") or m.get("ts"))
        if t is None:
            continue
        blocks = m.get("blocks") or []
        text = norm_text("\n".join(b.get("text") or "" for b in blocks if b.get("kind") == "text"))
        n = sum(1 for b in blocks if b.get("kind") == "image")
        if text or n:
            rows.append((t, text, n))
    rows.sort(key=lambda r: r[0])
    return rows


# How far back a delivered check reads for a message typed before the tail page's first line. A page is PAGE_N messages; at most
# BACK_PAGES older pages are read (about 2000 messages in all), each up to BACK_PAGE_BYTES, so a transcript of any size costs at most
# 16 MB of reading once per queued entry (the caller remembers it did), and never an unbounded read.
PAGE_N = 120
BACK_PAGES = 16
BACK_PAGE_BYTES = 1 << 20


def _first_ms(msgs: list[dict]) -> int | None:
    for m in msgs:
        t = ts_ms(m.get("ts"))
        if t is not None:
            return t
    return None


def needs_back(msgs: list[dict], cursor: int, since_ms: int) -> bool:
    """Whether the page `msgs` (read back to byte `cursor`; 0 is the file's start) may lack lines of `since_ms` on: it began after that time
    and the file has more before it."""
    first = _first_ms(msgs)
    return bool(cursor) and (first is None or first > since_ms)


def read_back_to(path: Path, session_id: str, msgs: list[dict], cursor: int, since_ms: int) -> list[dict]:
    """`msgs` (a tail page, read back to byte `cursor`) with the older pages read before it until the oldest message is not after
    `since_ms`, the file's start is reached, or BACK_PAGES pages have been read."""
    for _ in range(BACK_PAGES):
        if not needs_back(msgs, cursor, since_ms):
            break
        older, cursor, _start = TR.read_before(path, session_id, cursor, PAGE_N, BACK_PAGE_BYTES)
        msgs = older + msgs
    return msgs


def read_messages_since(path: Path, session_id: str, since_ms: int) -> list[dict]:
    """The transcript's last PAGE_N messages and, when they begin after `since_ms`, the older ones back to it (read_back_to's bounds)."""
    msgs, cursor, _end = TR.read_tail_page(path, session_id, PAGE_N)
    return read_back_to(path, session_id, msgs, cursor, since_ms)


def _after_files(rest: str, e: dict) -> str | None:
    """`rest` (a transcript row's words) without the stored paths of the message's files that are no image, which the terminal types first, one per file in
    order (a path ends in the file's "<folder>/<name>" reference; an image's is a chip, which norm_text has taken off). None when the message has no such
    file or the row does not open with them all."""
    refs = [u for u in e.get("uploads") or [] if isinstance(u, str) and "/" in u]
    if not refs:
        return None
    for ref in refs:
        end = "/" + ref
        i = rest.find(end)
        if i < 0 or (i + len(end) < len(rest) and not rest[i + len(end)].isspace()) or any(c.isspace() for c in rest[:i]):
            return None
        rest = rest[i + len(end):].lstrip()
    return rest


def _whole_row(row: str, images: int, e: dict) -> bool:
    files = _after_files(row, e)
    left = row if files is None else files
    want = norm_text(e["text"])
    return left == want and bool(want or (e.get("uploads") and (images or files is not None)))


def delivered_ids(queued: list[dict], rows: list[tuple[int, str, int]]) -> list[str]:
    """The ids among `queued` (oldest first, each with a sentAt) that the transcript rows show the session took.

    Claude Code may join messages queued together into one line ("T1 T2"), and a file's path is written before the text, so a row is
    read as the messages that begin it, in the order they were sent: the oldest undelivered message whose text is the start of the row
    (or its end, for a file's path before it) takes that part, and the rest of the row goes to the next. A message of images alone
    takes a row with no text, and one of files alone (a video) a row that is only their paths. Nothing is matched earlier than the message's own time (less SLACK_MS). An older message that matches
    nothing does not stop the ones after it; one found past it must start the row with whole words (the row's end counts only for a
    message with an upload).

    A failed message of unknown outcome (unsettled) takes no part of a row and no turn in that order: only a row that
    is its whole text, after its files' paths, is its own."""
    lost = [e for e in queued if e.get("sentAt") and e.get("state") == FAILED and e.get("why") == "unsure"]
    out = [e["id"] for e in lost if any(t >= e["sentAt"] - SLACK_MS and _whole_row(text, n, e) for t, text, n in rows)]
    todo = [e for e in queued if e.get("sentAt") and e not in lost]
    for t, text, n in rows:
        rest = text
        i = 0
        while i < len(todo):
            e = todo[i]
            if t < e["sentAt"] - SLACK_MS:
                break
            want = norm_text(e["text"])
            files = _after_files(rest, e)       # a file that is no image has no chip: its path opens the row
            left = rest if files is None else files
            if want:
                if left.startswith(want) and (i == 0 or left == want or left.startswith(want + " ")):
                    left = left[len(want):].strip()
                elif left.endswith(want) and (i == 0 or e.get("uploads")):
                    left = left[:-len(want)].strip()
                else:
                    i += 1
                    continue
            elif not (e.get("uploads") and (n or files is not None) and not left):
                i += 1
                continue
            rest = left
            out.append(e["id"])
            todo.pop(i)
            if not rest:
                break
    return out


def _parse_ops(lines: list[bytes], since_ms: int) -> list[dict]:
    out = []
    for ln in lines:
        if b'"queue-operation"' not in ln:
            continue
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if not isinstance(d, dict) or d.get("type") != "queue-operation" or not isinstance(d.get("operation"), str):
            continue
        t = ts_ms(d.get("timestamp"))
        if t is None or t < since_ms:
            continue
        c = d.get("content")
        out.append({"op": d["operation"], "ts": t, "text": norm_text(c) if isinstance(c, str) else None,
                    "raw": slashesc.unescape(_WRAP_RE.sub("", c).strip("\n")) if isinstance(c, str) else None})
    out.sort(key=lambda o: o["ts"])
    return out


def snapshot_ops(path: Path, since_ms: int, max_bytes: int) -> tuple[int, list[dict]]:
    """read_ops of the transcript's end, with the offset just past the last whole line it read: a later read_ops from that offset gives the
    lines written after this look, none twice and none lost. (0, []) when the file can not be read."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            first = max(0, f.tell() - max_bytes)
            f.seek(first)
            raw = f.read()
    except OSError:
        return 0, []
    whole = raw[:raw.rfind(b"\n") + 1]
    lines = whole.split(b"\n")
    return first + len(whole), _parse_ops(lines[1:] if first else lines, since_ms)


def read_ops(path: Path, since_ms: int, max_bytes: int = 512 * 1024, start: int | None = None) -> list[dict]:
    """The queue-operation lines at the end of a transcript (or from the byte `start` on) that are stamped `since_ms` or later:
    {"op", "ts", "text", "raw"} (text normalized, raw as typed without Claude Code's paste wrapper; both None when the line carries none: a
    dequeue, and an enqueue made during a compaction). The CLI writes these when a message is typed while it works
    (Claude Code 2.1.332; not a documented contract: nothing here acts on a line that is not in this shape)."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - max_bytes) if start is None else start)
            raw = f.read()
            cut = start is None and size > max_bytes
    except OSError:
        return []
    lines = raw.split(b"\n")
    if cut:
        lines = lines[1:]    # the first line is a part
    return _parse_ops(lines, since_ms)


_REFUSED_RE = re.compile(r"Unknown command: (/\S+)")


def read_refusals(path: Path, since_ms: int, max_bytes: int = 512 * 1024) -> list[tuple[int, str]]:
    """(ts, "/name") of the commands the CLI said it does not know in the transcript's end, stamped `since_ms` or
    later. It drops such a prompt and writes no user line for it (Claude Code 2.1.358; not a documented contract:
    nothing here acts on a line that is not in this shape)."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            first = max(0, f.tell() - max_bytes)
            f.seek(first)
            lines = f.read().split(b"\n")
    except OSError:
        return []
    out = []
    for ln in lines[1:] if first else lines:
        if b"Unknown command: /" not in ln:
            continue
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if (not isinstance(d, dict) or d.get("type") != "system" or d.get("subtype") != "informational"
                or not isinstance(d.get("content"), str)):
            continue
        m, t = _REFUSED_RE.match(d["content"]), ts_ms(d.get("timestamp"))
        if m and t is not None and t >= since_ms:
            out.append((t, m.group(1)))
    return out


def refused_ids(queued: list[dict], refusals: list[tuple[int, str]], used: set) -> list[str]:
    """The ids among `queued` (oldest first) that a refusal names: the message begins with that command and was sent
    before the line (less SLACK_MS). One line refuses one message, ever: the lines that did are kept in `used`, so
    that a message sent again at once is not failed by the line of its first try."""
    left = sorted(r for r in refusals if r not in used)
    out = []
    for e in queued:
        words = slashesc.unescape(str(e.get("text") or "")).split()
        if not words or not e.get("sentAt"):
            continue
        hit = next((r for r in left if r[1] == words[0] and r[0] >= e["sentAt"] - SLACK_MS), None)
        if hit:
            left.remove(hit)
            used.add(hit)
            out.append(e["id"])
    return out


RESOLVING = ("remove", "dequeue", "popAll")


def lost_ids(queued: list[dict], ops: list[dict]) -> list[str]:
    """Of `queued` (oldest first; the caller has already taken out what the transcript shows delivered, and has found that the process these were
    sent to has ended), the ids with positive evidence that the session never took them: an enqueue line carrying exactly the message, and
    not as many remove, dequeue or popAll lines after the first as that enqueue's place in the line (the CLI's queue is first in, first out;
    popAll writes one line per message). A message with no such enqueue line is not named: a wrong "lost" would send it twice."""
    if not queued:
        return []
    start = min(e["sentAt"] for e in queued if e.get("sentAt")) - SLACK_MS
    enq = [o for o in ops if o["op"] == "enqueue" and o["ts"] >= start]
    resolved = sum(1 for o in ops if o["op"] in RESOLVING and o["ts"] >= start)
    out = []
    taken: set[int] = set()    # an enqueue line is one message's: two equal messages take one line each
    for e in queued:
        want = norm_text(e["text"])
        if not want or not e.get("sentAt"):
            continue
        for place, o in enumerate(enq):
            if place not in taken and o["text"] == want and o["ts"] >= e["sentAt"] - SLACK_MS:
                taken.add(place)
                if place >= resolved:
                    out.append(e["id"])
                break
    return out


TAKE_BACK_MAX_BYTES = 32 * 1024 * 1024  # the most of a transcript's end read to find the CLI's queue for a take-back

# queue items Claude Code adds itself: never the owner's messages, and an Up leaves them where they are
_SYSTEM_ITEMS = ("<task-notification", "<agent-notification", "<teammate-message", "<cross-session-message", "<system-reminder")


def system_item(text: object) -> bool:
    return isinstance(text, str) and text.startswith(_SYSTEM_ITEMS)


def queue_items(ops: list[dict]) -> list[str | None]:
    """The texts the CLI's queue holds after `ops` (read_ops, in file order), oldest first: an enqueue line adds one; a remove or popAll line
    takes the item with its text (a line whose text is not there is about an item from before `ops`, and takes nothing); a line with no text
    (a dequeue) takes the oldest item that is not the CLI's own notice. An enqueue line with no text is None, which matches no message."""
    q: list[str | None] = []
    for o in ops:
        if o["op"] == "enqueue":
            q.append(o["text"])
        elif o["op"] in RESOLVING:
            if o["text"] is not None:
                if o["text"] in q:
                    q.remove(o["text"])
            elif q:
                del q[next((i for i, t in enumerate(q) if not system_item(t)), 0)]
    return q


def blank_queued(ops: list[dict], since_ms: int) -> bool:
    """Whether an enqueue line with no text, stamped `since_ms` or later, has nothing that took it yet: it may be any
    message's, so while the session is not at rest a message sent then may still wait in the CLI's queue."""
    return None in queue_items([o for o in ops if o["ts"] >= since_ms])


def upload_in_queue(items: list[str | None], e: dict) -> bool:
    """Whether the CLI's queue `items` hold the message `e` with an upload, whose line is its files' paths and its text (match_queue reads
    the text alone). A message that has no words and no path to be known by (images alone) is taken to be there while the queue holds
    anything that is no notice of the CLI's: refusing is the safe side, since nothing is pressed either way."""
    want = norm_text(e["text"])
    refs = [u for u in e.get("uploads") or [] if isinstance(u, str) and "/" in u]
    own = [t for t in items if t and not system_item(t)]
    if not want and not refs:
        return bool(own)
    for t in own:
        rest = _after_files(t, e) if refs else t
        if rest is not None and (rest == want or (want and rest.endswith(want))):
            return True
    return False


def match_queue(items: list[str | None], queued: list[dict]) -> tuple[list[tuple[str, str]], list[str | None]]:
    """Which of `queued` (the outbox's queued entries, oldest first) are in the queue `items`: ([(id, normalized text)] in the queue's
    order, the items that are no entry's). The newest item takes the newest entry with its text, so that an old entry the transcript never
    settled is not taken for a message sent now with the same words. The CLI's own notices are neither."""
    left = list(queued)
    owned: list[tuple[str, str]] = []
    foreign: list[str | None] = []
    for text in reversed(items):
        i = next((i for i in range(len(left) - 1, -1, -1) if text and norm_text(left[i]["text"]) == text), None)
        if i is not None:
            owned.append((left.pop(i)["id"], text))
        elif not system_item(text):
            foreign.append(text)
    return owned[::-1], foreign[::-1]


def unaccounted(typed: list[dict], ops: list[dict]) -> list[dict]:
    """Of `typed` (what was typed into the pane: {text, uploads, sentAt}), those no enqueue line speaks of, oldest first: the CLI may
    hold one in its queue without having written its line yet. A line speaks for one message only. A line written before a popAll that
    pulled the same words out, ahead of this typing, belongs to the earlier typing. A message with an upload is the end of its line (the
    file's path comes first). A shell command's "!" counts on neither side."""
    lines = [o for o in ops if o["op"] == "enqueue" and o["text"] is not None]
    pops = [o for o in ops if o["op"] == "popAll"]
    used: set[int] = set()
    out = []
    for e in sorted(typed, key=lambda e: e["sentAt"]):
        want = norm_text(e["text"])
        since = max([e["sentAt"] - SLACK_MS] + [o["ts"] + 1 for o in pops if o["text"] == want and o["ts"] <= e["sentAt"]])
        i = next((i for i, o in enumerate(lines) if i not in used and o["ts"] >= since
                  and (o["text"].endswith(want) if e.get("uploads") else o["text"].lstrip("! ") == want.lstrip("! "))), None)
        if i is None:
            out.append(e)
        else:
            used.add(i)
    return out


def _solid(text: str) -> list[tuple[str, int]]:
    """The characters of `text` that a pane's wrapping and drawing do not change (no whitespace, nothing drawn as nothing), each with its place."""
    return [(c, i) for i, c in enumerate(text) if not c.isspace() and unicodedata.category(c) not in ("Cc", "Cf")]


def box_parts(box: str, messages: list[str]) -> tuple[list[bool], list[str]]:
    """What the input box's text holds: (for each of `messages`, whether the box has it on lines of its own, whitespace apart, each part of
    the box counted once; the pieces of the box that are none of them, as the box has them)."""
    box = unicodedata.normalize("NFC", box)
    solid = _solid(box)
    flat = "".join(c for c, _i in solid)
    used = [False] * len(flat)
    spans: list[tuple[int, int]] = []
    found: list[bool] = []
    cursor = 0

    def own_lines(first: int, last: int) -> bool:
        end = box.find("\n", last)
        return not box[box.rfind("\n", 0, first) + 1:first].strip() and not box[last + 1:len(box) if end < 0 else end].strip()

    for message in messages:
        want = "".join(c for c, _i in _solid(unicodedata.normalize("NFC", _WRAP_RE.sub("", message))))
        hit = None
        for start in (cursor, 0):      # the box lists them in the queue's order: looked for after the last one first
            at = flat.find(want, start) if want else -1
            while at >= 0 and hit is None:
                if not any(used[at:at + len(want)]) and own_lines(solid[at][1], solid[at + len(want) - 1][1]):
                    hit = at
                at = flat.find(want, at + 1)
            if hit is not None:
                break
        found.append(hit is not None or not want)
        if hit is not None:
            cursor = hit + len(want)
            used[hit:cursor] = [True] * len(want)
            spans.append((solid[hit][1], solid[cursor - 1][1] + 1))
    rest, at = [], 0
    for first, end in sorted(spans) + [(len(box), len(box))]:
        if _solid(box[at:first]):
            rest.append(box[at:first].strip())
        at = end
    return found, rest


def fold_count(text: str) -> int | None:
    """How the input box draws `text` pasted into it: None for open, else the line breaks its chip counts (0: a chip with no count).
    tmux pastes a line break as a carriage return, so a CR LF pair is two of them."""
    breaks = text.count("\n") + text.count("\r")
    units = len(text.replace("\t", "    ").encode("utf-16-le", "surrogatepass")) // 2
    return breaks if units > FOLD_PAST_CHARS or breaks > FOLD_PAST_BREAKS else None


def box_matches(box: str, messages: list[str], above: bool = False) -> bool:
    """Whether the input box holds `messages` (what the popAll lines name, in the lines' order, each as it was pasted) up to its end
    and nothing else: read from the last row upwards, each message on rows of its own, either open (the same characters, whitespace
    apart) or as the one chip it is folded into (fold_count). With `above` (the box has rows out of view above) the first row shown
    may be inside a message, and the messages before that one are out of view; without it every message has its place. What a chip or
    a row out of view holds can not be seen: it is known only by this fit. (Which of two messages a chip could stand for does not
    matter: what is typed again comes from the entries and the lines, never from the box.)"""
    rows = unicodedata.normalize("NFC", box).split("\n")
    solid = ["".join(c for c, _i in _solid(row)) for row in rows]
    chips = [_CHIP_ROW_RE.fullmatch(row) for row in rows]
    wants = ["".join(c for c, _i in _solid(unicodedata.normalize("NFC", _WRAP_RE.sub("", m)))) for m in messages]

    @functools.lru_cache(maxsize=None)
    def fits(end: int, count: int) -> bool:      # whether the first `end` rows are where the first `count` messages end
        while end and not solid[end - 1]:
            end -= 1
        if not end:
            return count > 0 if above else count == 0
        if not count:
            return False
        chip = chips[end - 1]
        if chip and fold_count(messages[count - 1]) == int(chip[1] or 0) and fits(end - 1, count - 1):
            return True
        want, got = wants[count - 1], ""
        for first in range(end - 1, -1, -1):
            got = solid[first] + got
            if not want.endswith(got):
                return False
            if got == want and fits(first, count - 1):
                return True
        # the rows reach the top: the message begins out of view. Only one drawn open can: a folded one is never shown in part
        return above and got != want and fold_count(messages[count - 1]) is None

    if not fits(len(rows), len(messages)):
        return False
    if above:
        # a fold pasted at the terminal onto the end would push each fold one message back, out of view, and still fit: not read
        # when the box fits as well without the folds it ends in. A queue of such folds alone is so never read, pasted into or not:
        # left as it is, with every text kept, costs less than clearing a paste nobody here has seen
        end = len(rows)
        while end and not solid[end - 1]:
            end -= 1
        while end > 1 and chips[end - 1]:
            end -= 1
            if fits(end, len(messages)):
                return False
    return True


def pop_order(ops: list[dict], named: list[tuple[str, str]]) -> list[str] | None:
    """The ids of `named` ((id, normalized text): the messages popAll lines speak of) in the order of those lines, which is the order
    the input box lists them in. None when a line is none of them, or one of them has no line."""
    left = list(named)
    out: list[str] = []
    for o in ops:
        if o["op"] != "popAll" or o["text"] is None:
            continue
        i = next((i for i, (_id, text) in enumerate(left) if text == o["text"]), None)
        if i is not None:
            out.append(left.pop(i)[0])
        elif not system_item(o["text"]):
            return None
    return None if left else out


def popped_ids(queued: list[dict], ops: list[dict]) -> list[str]:
    """Of `queued` (not shown delivered), the ids a popAll line stamped after they were sent names: the CLI took them out of its queue into
    the input box. Two equal messages take one line each."""
    lines = [o for o in ops if o["op"] == "popAll" and o["text"]]
    out = []
    for e in queued:
        want = norm_text(e["text"])
        i = next((i for i, o in enumerate(lines) if o["text"] == want and o["ts"] >= e["sentAt"]), None)
        if i is not None:
            lines.pop(i)
            out.append(e["id"])
    return out


def settle_take_back(wanted: list[tuple[str, str]], ops: list[dict]) -> tuple[list[str], list[str], list[str], list[str]]:
    """What the transcript lines written after the Up say of `wanted` (match_queue's first list): (popped: ids the Up pulled into the input
    box, taken: ids the session took from the queue first, left: ids no line speaks of, extra: texts popped that are none of `wanted`).
    Lines with a text are read first; a dequeue (no text) then takes the oldest still unspoken for."""
    left = list(wanted)
    popped: list[str] = []
    taken: list[str] = []
    extra: list[str] = []
    for o in ops:
        if o["op"] not in ("popAll", "remove") or o["text"] is None:
            continue
        i = next((i for i, (_id, t) in enumerate(left) if t == o["text"]), None)
        if i is not None:
            (popped if o["op"] == "popAll" else taken).append(left.pop(i)[0])
        elif o["op"] == "popAll" and not system_item(o["text"]):
            extra.append(o.get("raw") or o["text"])
    for o in ops:
        if o["op"] == "dequeue" and left:
            taken.append(left.pop(0)[0])
    return popped, taken, [i for i, _t in left], extra


class ClearedLog:
    """What sala emptied out of a pane's input line before it typed a message: one JSON object a line (`t` ms since the epoch, `session`, `text`), mode 600, under CLEARED_MAX bytes (a write that would pass it keeps the newest half first, through a
    temporary file renamed into place). The text is written before the keys that clear it, so that a crash between the two loses nothing."""

    def __init__(self, path: Path, clock=_now_ms):
        self.path = Path(path)
        self._clock = clock

    def append(self, session: str, text: str) -> None:
        line = json.dumps({"t": self._clock(), "session": session, "text": text[:MAX_TEXT]}, ensure_ascii=False) + "\n"
        data = line.encode("utf-8")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            size = self.path.stat().st_size
        except OSError:
            size = 0
        if size + len(data) > CLEARED_MAX:
            self._keep_newest_half()
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, data)
        finally:
            os.close(fd)

    def _keep_newest_half(self) -> None:
        try:
            raw = self.path.read_bytes()
        except OSError:
            return
        tail = raw[len(raw) // 2:]
        nl = tail.find(b"\n")
        tail = tail[nl + 1:] if nl >= 0 else b""     # the half starts on a whole line
        tmp = self.path.with_name(f".{self.path.name}.{secrets.token_hex(4)}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(tail)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def read(self) -> list[dict]:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out = []
        for ln in lines:
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if isinstance(d, dict):
                out.append(d)
        return out
