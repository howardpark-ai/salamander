"""The chat store: what was said to the owner and by the owner, kept as its own record, apart from the session transcripts (stage 1: written, never read by the screen).

Today the web chat is a view of each session's transcript, and a reply is drawn only when the transcript says it was meant for the owner. A reply that missed the
mark is hidden and nobody can tell. The store is the other half of the design: writing a reply here is the delivery, and what the screen draws is presentation. In this
stage the store is only written, and `compare` lists which of its lines the screen path (chatview.answer; chatthread.answer when SALA_CHAT_FROM=transcript) does not draw. Nothing here changes the ledger, the
panel, a count or a notification.

THE FILE. One append-only file per session: <state>/chat-record/store/<stem>.jsonl, one JSON line each, numbered per session. The stem is the session's registry id
(`key_of`: it outlives a rename), else its name (a session with no registry row or no id). The number and the write share one exclusive lock (<stem>.lock beside it),
so two writers never take the same number. A file kept under a name moves to the id (`adopt_for`, see MOVING TO THE ID) and the line ids stay as they were stored, so the
`<session>` below is the name the line was written under, not the file's name. A line holds:
  v, id ("r:<session>:<seq>"), seq, from ("user", the session's name, or "other" for a message that was delivered to it), to ("user", a session's name, or
  "sessions": a reply the session marked as for sessions only), kind ("text"; card, file, question, interrupt and command output are reserved for later stages),
  status ("ok" or "refused"), label ("pre-answer", "answer" or null: read off the reply when it is written), bg (the background tasks and crons running at the Stop:
  stored then, never recomputed), body, ts (epoch ms), day (the owner's day, YYYY-MM-DD, in the zone sala is set to), src ("hook-stop", "hook-prompt", "web", "reconcile" or "send"). A reply the reconcile job filled in (`append_recovered`: the session died before its Stop hook ran, the words come from its transcript) also holds `recovered`: true. A web line with files also holds `uploads`: [{"path", "image"}], read only by the claim match (write_input); a reader that does not know it ignores it. A web line whose body was cut at CT.TEXT_MAX also holds `digest`, of all its words, read by the claim match alone.
Two kinds of control line sit in the same file and take a number too: {"kind": "void", "ref": id} (the reply `ref` was refused after it was stored) and
{"kind": "claim", "ref": id} (the terminal's copy of a web message already stored as `ref`). `lines` folds them in: a voided line reads as status "refused", a claim is
dropped. A line is never rewritten. A third kind, {"kind": "turn_end"}, is the Stop hook's mark that the session's turn is over (`write_turn_end`, bg as at that Stop); it
is no message, `lines` drops it, and `turn_mark` reads it for the wheel (turnstate.py).

LINES A TEST SENT. Such a line holds `test`: true, written with it (the send route's `test`) or given later by a control
line {"kind": "test", "ref": id} (`mark_test`, `sala chat mark-test`), which `lines` folds in and drops. The record is
kept; the line is not drawn, counted, waited on or taken for the owner's words. A control line with `off`: true takes the
mark off again (`unmark_test`, `sala chat unmark-test`); of the two the later one wins, over the line's own `test` too.
Each control line holds `by`, who wrote it. A reply or a send of a turn whose every
input is marked is written marked too (`_test_turn`); an urgent send never is. It is never guessed from the words.

WHO WRITES. The Stop hook (`write_reply`): the session's final reply. THE CHAT SESSION (SALA_CHAT_SESSION) delivers by `sala chat send` alone: its final reply is stored
`to` "sessions" with `unsent`: true whatever started the turn, and draws, counts and rings as nothing (one that opens with `[sessions only]` also holds `aside`: true, so no waiting row waits on it); its first Stop also marks the file `<stem>.sends-only` with
that time (`sends_only_since`), and from then on the screen and the phone leave out the free words of its transcript (`chatthread.without_free_words`). Lines written
before the mark are read as they were, and so is what was written since with the store off (`note_off`, the hooks' call then) or by code without this rule
(a Stop's reply with no `unsent`): the reader saw it, so it stays drawn (`withheld`; `<stem>.sends-only.shown`). EVERY OTHER SESSION: the sending side picks the destination at write time, from the last prompt event of the turn
(`turn_origin`, `delivers_to_chat`): a turn the owner's prompt started goes to him (`to` "user"); a turn a peer's or a script's message started goes to him only when the reply
opens with his `[for <name>]` mark; a turn a background task's notice started never does; a scheduled turn does. Anything else is `to` "sessions": kept in the record, off his
chat. A reply that opens with `[sessions only]` is `to` "sessions" whatever started the turn. No reader judges the words to tell whose turn it was. The UserPromptSubmit hook and the web input route (`write_input`): what the owner typed.
`[pre-answer]` is stored as such and `[answer]` as such; only a later stage closes a request, and only on `[answer]`. A hook cannot see another Stop hook's verdict
(they run side by side), so a refusal is learned the one way the payload shows it: the next Stop of that session arrives with stop_hook_active true, which means the last
reply was blocked and the session is writing again; that line is voided (`void_last`). The writer takes `status="refused"` when the caller knows.

SENDS (`write_send`, `sala chat send`): a line the chat session stored on purpose, `src` "send". It also holds `send` (answer, urgent or news), and when given `soon`,
`reason`, `at_once` (it showed when it was stored, and nothing takes it off), `kept` (the open promise ids it answers) and `reply_to` (the ids named with `--to` that have no open record). The same words sent twice in one turn with the same
`--to`, interim and soon, and no turn_end between them, are one line (a blocked Stop writes a turn_end too: the send repeated after it is a second line, which shows,
while the other guess would lose a real send), except that an urgent send is only ever a repeat of an urgent one with the same reason. A sent line is never taken for the copy of
transcript text: the screen, the panel and the notice read it from the store as sent.
An urgent send's body opens with the urgent line readyauto.py reads. The Stop's final reply of a turn that sent an answer or an urgent message (not an interim one), or
those same words, is stored to "sessions" and marked `covered`: the send already said it, so it counts and rings as nothing. A turn starts after the last input line
(or claim) or turn_end; for the final reply of a Stop that continues a blocked one, after the turn_end before the blocked Stop's own (its turn_end line is marked
`continued`, so a chain of blocked Stops is stepped over whole) and after the last input line (or claim). An interim send repeated while the promise it opened is
still open, with no input line since, is one line whatever turn_end lies between. A void (`void_last`) never names a sent line, nor an `unsent` reply. Whether a send is drawn now, waits
or was withdrawn is deliveryqueue.send_states over these lines (`send_states`). A send made in a scheduled turn
(`_in_scheduled_turn`) is stored `at_once`: it shows without a tap. A scheduled turn may end before its summary is
ready: the first answer or news send (not an interim one) of a later turn that brings back work the scheduled turn
started (chatreturns.py) is stored `at_once` too, while no send names that turn yet. `summary_of` on a send holds the
id of the scheduled message it is the summary of; one such send closes it.

LIMITS AND NAMES. The live file stays under ROLL_BYTES (8 MiB) and holds no day older than ROLL_DAYS (90): past either, the writer (right after it wrote its line, still
under the lock) moves the old lines to <session>.<day>.<last seq>.jsonl.gz, gzip, byte for byte, and keeps the newest lines, at most KEEP_BYTES, in the live file. `seq`
goes on (the live file's last line is never rolled). A rolled line sits in the gz and in no other file; if a roll dies between its two steps the lines are in both, and
the reader that takes the archives drops a number it has already. `lines` reads the live window only (a read costs what the window costs); `lines(..., archive=True)`
adds the gz files. A roll that fails is a log line and is tried again at the next write: the line being written is already in the file. A session that has no chat
screen (the chat session is configured, and this is another) keeps SIDE_DAYS (14) days in its live file instead of ROLL_DAYS: its older lines roll to a gz like any other's,
so the record is kept and only the live window is shorter. No line is ever dropped and no gz is ever deleted. A session name outside NAME_RE
(a space, any text but a slash or a control character, at most 256 characters) names its file `~<safe prefix>-<sha256 prefix>`: stable, safe in a path, and the line's id
still holds the name itself. A name inside NAME_RE keeps its own name for the file.

MOVING TO THE ID. `adopt_for` moves the file of a session's name, and of each old name only it ever had, with their rolled files, to <id>.jsonl, under the id's lock and the
sources' (taken in sorted order); both there: merged by line id. The id file is written whole, fsynced and renamed in before a source is removed, so a stop at any
point leaves the old files or the whole new one and a rerun finishes. Every writer runs it first (a session with an id and a leftover file), and `adopt_all` runs it
over the registry. A file that belongs to no registry row is never touched. The next number continues past every file of the session that is still unmoved, so two
lines never share a number. `python3 -m sala_web.chatstore adopt-check <copy of the state dir>` runs it on a copy and compares counts and ids (counts printed only).
`python3 -m sala_web.chatstore adopt-all --root <state dir> [--dry-run]` (`sweep`) is the one-time move of every file still under a name: only a name that resolves to exactly one live row
moves; a file under a name with no row, a retired row or several rows stays untouched and is not read (a reader and a writer file a session by `write_stem`: its id, else its name).

NO RAISE. `safely` runs a writer and turns any error into a log line and None: a store failure never reaches a session's turn (hooks) or a request (web).

The module is stdlib only apart from chatrecord, chatturns and clientkind (also stdlib only), so lib/chatstore.py can run it under `python3 -I -S`."""

from __future__ import annotations

import fcntl
import gzip
import hashlib
import json
import logging
import os
import re
import time
import unicodedata
import zlib
from pathlib import Path

from . import chatrecord as RC
from . import chatsuperseded as SUP
from . import config as CFG
from . import chatturns as CT
from . import clientkind as CK
from . import deliveryqueue as DQ
from . import chatlinks as LK
from . import promiselink as PL
from . import promises as PM
from . import slashesc
from .readyauto import urgent_mark
from . import transcript as TR

log = logging.getLogger("sala.chatstore")

DIR_NAME = "store"
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
ROLL_BYTES = 8 * 1024 * 1024    # a live file past this rolls its old lines to a gz
KEEP_BYTES = 4 * 1024 * 1024    # what a roll leaves in the live file at most, so the next roll is far off
ROLL_DAYS = 90                  # a live file whose first line is older than this rolls
SIDE_DAYS = 14                  # a session with no chat screen keeps this many days in its live file (older lines roll to a gz)
DAY_MS = 86400 * 1000
NAME_MAX = 256
SESSIONS_ONLY = re.compile(r"\A\s*\[sessions only\]\s*", re.IGNORECASE)
SEND_KINDS = ("answer", "urgent", "news")
# The owner's mark, with the urgent line it may open: not part of a message's words.
SEND_LEAD = re.compile(r"\A\s*\[for [^\]\n]{1,40}\][ \t]*:?(?:[ \t]*urgent[ \t]*:[^\n]*(?:\n|\Z))?", re.IGNORECASE)
JOIN_MS = 6 * 3600 * 1000      # a web message and the terminal's copy of it are the same one when they meet within this
# A prompt a hook sees that nobody typed: the first line says what delivered it. Kept as a list of starts, checked on the unstamped text. The last four are the
# harness's own: the timer prompt of an autonomous loop, a plugin's check note, and the summary a session starts with after its context was compacted.
# HARNESS_NOTICES are Claude Code's notices about another session or agent. Its transcript marks them (isMeta,
# promptSource "system"), the hook's payload does not, so their first words are all the store has.
HARNESS_NOTICES = ("[Cross-session delivery notice]", "[Cross-session idle notice]",
                   "<agent-message ", "<agent-notification", "<teammate-message")
DELIVERED = ("<!-- sala -->", "<task-notification", "Another Claude session sent a message", "<cross-session-message", "[stackshot", "[sala ", "[anchor]",
             "[scheduled-turn]", "<system-reminder>", "# Autonomous loop check", "[write-up check]", "The write-up-check plugin", "This session is being continued from a previous conversation",
             *HARNESS_NOTICES)
# A message another session or a script sent arrives in an envelope: a first line "from: <sender>" and then a line that opens with a bracket tag. A typed line that
# only begins with "from:" has no such second line.
ENVELOPE = re.compile(r"from: \S[^\n]{0,199}\n\s*\[")


def enabled() -> bool:
    return os.environ.get("SALA_CHAT_STORE", "on").strip().lower() not in ("off", "0", "no", "false")


def _dir(root: Path) -> Path:
    return Path(root) / RC.DIR_NAME / DIR_NAME


def _check_session(session: str) -> str:
    """A session name: a string of 1 to NAME_MAX characters with no slash, no control character and no leading dot (the file name is made from it by `_stem`)."""
    if not isinstance(session, str) or not 0 < len(session) <= NAME_MAX or session.strip() != session or session.startswith(".") \
            or "/" in session or any(ord(c) < 32 or ord(c) == 127 for c in session):
        raise ValueError(f"not a session name: {session!r}")
    return session


def _stem(session: str) -> str:
    """The file name of a session, without its suffix: the name itself when NAME_RE takes it, else one stable encoding (`~`, the name's safe characters, a hash)."""
    session = _check_session(session)
    if NAME_RE.fullmatch(session):
        return session
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", session)[:40]
    return f"~{safe}-{hashlib.sha256(session.encode('utf-8')).hexdigest()[:16]}"


def key_of(s) -> str:
    """The key a session's store file can be kept under: its permanent registry id (it outlives a rename and a resume), else its name (a session with no registry
    row). As outbox.key_of."""
    return getattr(s, "agent_id", None) or s.name


_REG: dict[str, tuple[tuple, list[dict]]] = {}      # registry path -> (its (inode, size, mtime_ns), its rows), so a poll reads the file again only when it changed


def _registry_rows(root: Path) -> list[dict]:
    """The rows of sala's session registry beside the chat-record folder (`<root>/sessions.json`); [] when it is absent or unreadable."""
    path = os.path.join(os.fspath(root), "sessions.json")      # plain strings: a write asks for this every time
    try:
        st = os.stat(path)
    except OSError:
        _REG.pop(path, None)
        return []
    sig = (st.st_ino, st.st_size, st.st_mtime_ns)
    hit = _REG.get(path)
    if hit is not None and hit[0] == sig:
        return hit[1]
    from . import sessions as S      # here, not at the top: sessions imports turnstate, which imports this module
    rows = S.load_registry_rows(Path(path))
    if len(_REG) >= 16:
        _REG.clear()
    _REG[path] = (sig, rows)
    return rows


def _row_named(root: Path, name: str) -> dict | None:
    """The registry row that holds `name` now: the live row with that name, else the one retired last. No alias is looked at."""
    named = [r for r in _registry_rows(root) if r.get("name") == name]
    if not named:
        return None
    live = [r for r in named if r.get("state") != "retired"]
    return sorted(live, key=lambda r: (r.get("created") or "", r["id"]))[0] if live else sorted(named, key=lambda r: (r.get("retired_at") or "", r["id"]))[-1]


def _writer_row(root: Path, name: str) -> dict | None:
    """The row a writer files `name` under: the row that holds the name now (`_row_named`), else, for an old name, the one live row that has it as an alias when no
    other row of any state holds or had that name (the rule `_sources_of` takes old names by). A name two rows had, or one a retired row had, is nobody's."""
    row = _row_named(root, name)
    if row is not None:
        return row
    held = [r for r in _registry_rows(root) if name in (r.get("aliases") or [])]
    return held[0] if len(held) == 1 and held[0].get("state") != "retired" else None


def _safe_stem(ref: str) -> str | None:
    try:
        return _stem(ref)
    except ValueError:
        return None


def _holds_file(d: Path, stem: str) -> bool:
    return (d / f"{stem}.jsonl").is_file() or bool(_archives(d, stem))


def write_stem(root: Path, who) -> str:
    """The file stem a session's record is kept under, for a writer and a reader alike: the registry id of the row that holds the name now (`_writer_row`), else the
    name's own stem (no row, or a row with no id). `who` is a session name, or a row with `name` and `agent_id` (`key_of`). Raises ValueError for a bad name.
    Nothing is moved (`adopted_stem` does that, and `adopt_all` for every session at once): a file left under a name that no row owns is not read."""
    if not isinstance(who, str):
        return _safe_stem(key_of(who)) or _stem(who.name)
    own = _stem(who)
    row = _writer_row(root, who)
    return (row and row.get("id") and _safe_stem(row["id"])) or own


def stems_of(root: Path, ref: str) -> frozenset[str]:
    """Every stem the records of one session stand under, whatever it was called when each was written: its registry id, its name, and the old names no other session
    held. `ref`: its name, its id (or the id's prefix) or an old name. The one test of "is this the same session" for what is filed by stem (promises.py). Raises
    ValueError for a bad name."""
    from . import sessionref      # here, not at the top: sessionref imports sessions, which imports this module
    own = _stem(ref)
    row = _writer_row(root, ref)
    if row is None:
        row = sessionref.find(_registry_rows(root), ref)
        if row is not None and not sessionref.names_id(row.get("id") or "", ref):
            row = None      # an old name two sessions had is nobody's
    if row is None or not row.get("id"):
        return frozenset([own])
    return frozenset(s for s in (own, _safe_stem(row["id"]), *_sources(root, row)) if s)


def _listing(d: Path) -> set[str]:
    try:
        return set(os.listdir(d))
    except OSError:
        return set()


_ARCHIVE_TAIL = re.compile(r"\d{4}-\d\d-\d\d\.\d+\.jsonl\.gz")


def _holds_in(names: set[str], stem: str) -> bool:
    if f"{stem}.jsonl" in names:
        return True
    pre = stem + "."
    return any(n.startswith(pre) and n.endswith(".jsonl.gz") and _ARCHIVE_TAIL.fullmatch(n, len(pre)) for n in names)


_SRC: dict[str, tuple[list, str, list[str]]] = {}      # root + id -> (the registry rows it was worked out from, the row's name and aliases, the stems)


def _sources(root: Path, row: dict) -> list[str]:
    """`_sources_of`, kept while the registry rows are the same list (`_registry_rows` hands back one list until the file changes): a write asks it every time."""
    rows, key, sig = _registry_rows(root), f"{os.fspath(root)}\0{row['id']}", (row.get("name"), repr(row.get("aliases")))
    hit = _SRC.get(key)
    if hit is not None and hit[0] is rows and hit[1] == sig:
        return hit[2]
    out = _sources_of(root, row)
    if len(_SRC) >= 512:
        _SRC.clear()
    _SRC[key] = (rows, sig, out)
    return out


def _sources_of(root: Path, row: dict) -> list[str]:
    """The stems, other than its own id's, whose files belong to this one session and to no other: the file of its name (when no other row holds that name now,
    or the row is the one retired last that had it) and of each old name no other row holds or had. Stricter than `_writer_row`: a name another row of any state
    carries, or that two rows had, is nobody's to take."""
    rid, name = row["id"], row.get("name")
    rows = _registry_rows(root)
    others = [r for r in rows if r.get("id") != rid]
    held = {r.get("name") for r in others} | {a for r in others for a in (r.get("aliases") or []) if isinstance(a, str)}
    cands: list[str | None] = []
    if isinstance(name, str) and name and (owner := _row_named(root, name)) is not None and owner.get("id") == rid:
        cands.append(_safe_stem(name))
    for a in row.get("aliases") or []:
        if isinstance(a, str) and a and a != name and a not in held:
            cands.append(_safe_stem(a))
    own = _safe_stem(rid)
    return [c for c in dict.fromkeys(cands) if c is not None and c != own]


class _Locks:
    """The store locks of several stems, taken in sorted order so two adopters never wait on each other, released at exit."""

    def __init__(self, d: Path, stems):
        self.d, self.stems, self.fds = d, sorted(set(stems)), []

    def __enter__(self):
        try:
            for st in self.stems:
                fd = os.open(self.d / f"{st}.lock", os.O_WRONLY | os.O_CREAT, 0o600)
                self.fds.append(fd)
                fcntl.flock(fd, fcntl.LOCK_EX)
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *exc):
        for fd in self.fds:
            os.close(fd)
        self.fds = []


def _keyed(raw: bytes) -> tuple[str, dict | None]:
    """A line's identity: its id when it has one, else its bytes (a line that does not parse keeps its place and is never merged away unless identical)."""
    r = _parse(raw)
    return (r["id"], r) if r is not None and isinstance(r.get("id"), str) else ("\0" + raw.decode("utf-8", "replace"), r)


def _items(data: bytes) -> list[tuple[str, bytes, dict | None]]:
    return [(k, raw, r) for raw in data.split(b"\n") if raw.strip() for k, r in [_keyed(raw)]]


def _merge(chunks: list[bytes]) -> tuple[bytes, int]:
    """The union of the lines of `chunks` (the first is kept whole): one line per key, the first seen kept, and, when any line was added, ordered by number then time
    as a reader reads them (a line with no number takes the one before it). Returns (the file, how many lines were added to the first chunk)."""
    seen: dict[str, tuple] = {}      # key -> (body, ts) of the line kept under it
    prints: set[str] = set()         # every kept line without its id and number: a line already re-numbered by an earlier, stopped merge is not added again
    top = max([r["seq"] for c in chunks for _, _, r in _items(c) if r and isinstance(r.get("seq"), int)] or [0])
    out: list[tuple[int, int, int, bytes]] = []       # (seq, ts, order, raw)
    added = 0
    for i, chunk in enumerate(chunks):
        last = 0
        for k, raw, r in _items(chunk):
            r = r or {}
            if isinstance(r.get("seq"), int):
                last = r["seq"]
            if k in seen:
                if i == 0 or k[0] == "\0" or seen[k] == (r.get("body"), r.get("ts")):
                    continue
                fp = json.dumps({a: b for a, b in r.items() if a not in ("id", "seq")}, sort_keys=True)
                if fp in prints:
                    continue
                top += 1      # the same id with other words: a different line, kept under a new id and number
                r = {**r, "id": f"{k.rsplit(':', 1)[0]}:{top}", "seq": top}
                raw, k, last = json.dumps(r, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), r["id"], top
            seen[k] = (r.get("body"), r.get("ts"))
            prints.add(json.dumps({a: b for a, b in r.items() if a not in ("id", "seq")}, sort_keys=True))
            added += i > 0
            out.append((last, r["ts"] if isinstance(r.get("ts"), int) else 0, len(out), raw))
    if added:
        out.sort()
    return b"".join(raw + b"\n" for _, _, _, raw in out), added


def _fsync_dir(d: Path) -> None:
    fd = os.open(d, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_atomic(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".adopt.tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    _fsync_dir(path.parent)


def _link_archive(src: Path, dst: Path) -> bool:
    """Put the rolled file `src` at `dst` (a second name for the same bytes, else a copy). False when `dst` is there with other bytes."""
    if dst.exists():
        return dst.read_bytes() == src.read_bytes()
    try:
        os.link(src, dst)
    except OSError:
        tmp = dst.with_name(dst.name + ".adopt.tmp")
        tmp.write_bytes(src.read_bytes())
        os.replace(tmp, dst)
    return True


def _adopt_locked(d: Path, tgt: str, srcs: list[str]) -> str:
    """The move, with every lock held (see `adopt_for`). Live lines first: copied (no id file yet) or merged by line id into a temp file, fsynced, renamed in; the
    id file is read back and must hold every source line; then the rolled files are linked under the id and the sources removed, archives first, live file last."""
    tpath = d / f"{tgt}.jsonl"
    live = [(s, d / f"{s}.jsonl") for s in srcs if (d / f"{s}.jsonl").is_file()]
    had = tpath.is_file()
    mine = tpath.read_bytes() if had else b""
    datas = [p.read_bytes() for _, p in live]
    if had or len(datas) != 1:
        merged, added = _merge([mine, *datas])
        write = added > 0 or (not had and bool(datas))
    else:
        merged, write = datas[0] + (b"" if datas[0].endswith(b"\n") or not datas[0] else b"\n"), True
    if write:
        _write_atomic(tpath, merged)
    after = {k for k, _, _ in _items(tpath.read_bytes())} if tpath.exists() else set()
    for data in datas:      # never remove a source whose lines are not all there
        if any(k not in after for k, _, _ in _items(data)):
            raise OSError("adopt: the id file does not hold every source line")
    kept = False
    arch = [(s, last, day, p) for s in srcs for last, day, p in _archives(d, s)]
    for s, last, day, p in arch:
        if not _link_archive(p, d / f"{tgt}.{day}.{last}.jsonl.gz"):
            kept = True
            continue
        os.unlink(p)
    for _, p in live:
        os.unlink(p)
    for s in srcs:
        if not _holds_in(_listing(d), s):
            try:
                os.unlink(d / f"{s}.lock")
            except FileNotFoundError:
                pass
    _fsync_dir(d)
    return "skipped" if kept else ("merged" if had else "moved")


def adopt_for(root: Path, row: dict, dry_run: bool = False) -> str:
    """Move the store files of the session of registry `row` to its id: its name's file and the files of the old names only it ever had (`_sources`), with their
    rolled files (`<stem>.<day>.<lastseq>.jsonl.gz`, renamed to the id with day and last number kept), into `<id>.jsonl`. Under the lock the writers take (the id's;
    the sources' too, all in sorted order). No id file yet: the source is copied, fsynced and renamed in. Both there: merged by line id (the id file's lines kept,
    a source line whose id is absent added, ordered by number then time) into a temp file, fsynced, renamed over. The sources go only after the id file is read back
    and holds every line of them; a stop at any point leaves the old files or the whole new one, a rerun finishes. Line ids stay
    as stored. Returns "moved" (no id file before), "merged", "already" (nothing to move), "skipped" (a source could not be removed or a rolled file differs: it stays).
    `dry_run` changes nothing and says what would happen. Raises OSError when it cannot; the files are then as they were or as far as the step reached."""
    rid = row.get("id")
    tgt = _safe_stem(rid) if isinstance(rid, str) and rid else None
    d = _dir(root)
    if tgt is None or not d.is_dir():
        return "already"
    names = _listing(d)
    srcs = [s for s in _sources(root, row) if _holds_in(names, s)]
    if not srcs:
        return "already"
    if dry_run:
        return "merged" if f"{tgt}.jsonl" in names else "moved"
    with _Locks(d, [tgt, *srcs]):
        srcs = [s for s in srcs if _holds_in(_listing(d), s)]      # asked again under the locks: another adopter may have taken them
        return _adopt_locked(d, tgt, srcs) if srcs else "already"


def adopt_all(root: Path, *, dry_run: bool = False) -> dict[str, int]:
    """`adopt_for` for every row of the registry (retired rows too); a file that belongs to no row is not touched. Returns the counts only: moved, merged, already,
    skipped (an error counts there too, as a log line). `dry_run` changes nothing."""
    out = {"moved": 0, "merged": 0, "already": 0, "skipped": 0}
    for row in _registry_rows(root):
        try:
            out[adopt_for(root, row, dry_run)] += 1
        except Exception as e:      # noqa: BLE001 - one session's trouble is a log line; the others go on
            log.warning("chat store: adopt failed: %s", type(e).__name__)
            out["skipped"] += 1
    return out


def _stems_on_disk(names: set[str]) -> set[str]:
    """Every stem that has a live file or rolled files in the store folder (the lock files are not counted)."""
    out = set()
    for n in names:
        if n.endswith(".jsonl"):
            out.add(n[:-len(".jsonl")])
        elif n.endswith(".jsonl.gz"):
            m = re.fullmatch(r"(.+)\.\d{4}-\d\d-\d\d\.\d+\.jsonl\.gz", n)
            if m:
                out.add(m.group(1))
    return out


def _count_lines(d: Path, stems) -> tuple[int, frozenset[str]]:
    """(raw lines, line ids kept) in the live and rolled files of `stems`: a line counts once per place it is read from."""
    n, keys = 0, set()
    for st in stems:
        chunks = []
        try:
            chunks.append((d / f"{st}.jsonl").read_bytes())
        except OSError:
            pass
        chunks += [b"\n".join(_gz_lines(p)) for _, _, p in _archives(d, st)]
        for c in chunks:
            for k, _, _ in _items(c):
                n += 1
                keys.add(k)
    return n, frozenset(keys)


def sweep(root: Path, *, dry_run: bool = False) -> dict[str, int]:
    """The one-time move of every store file still kept under a name: `adopt_for` for each name that resolves to exactly one live registry row (the rule a writer
    files by: `_writer_row`, and `_sources`, so a name another row holds or had is nobody's). A name with no row, with a retired row only, or with several live
    rows is left where it is and counted; it is never read again once the name key is gone, and never touched. No line is rewritten or dropped. Idempotent.
    Returns counts only: moved (files moved under an id), merged (of those, into an id file that was there), left_no_row, left_retired, left_ambiguous,
    errors, lines_before, lines_after, ids_lost (a line id of before that is no longer anywhere: must be 0). `dry_run` changes nothing and counts what would move."""
    root = Path(root)
    d = _dir(root)
    out = dict.fromkeys(("moved", "merged", "left_no_row", "left_retired", "left_ambiguous", "errors", "lines_before", "lines_after", "ids_lost"), 0)
    if not d.is_dir():
        return out
    rows = _registry_rows(root)
    ids = {_safe_stem(r["id"]) for r in rows if isinstance(r.get("id"), str) and r["id"]}
    names = _listing(d)
    stems = sorted(st for st in _stems_on_disk(names) if st not in ids)
    out["lines_before"], keys_before = _count_lines(d, sorted(_stems_on_disk(names)))
    todo: dict[str, dict] = {}      # row id -> row, for the rows that own at least one name stem
    for st in stems:
        claims = [r for r in rows if isinstance(r.get("id"), str) and r["id"] and st in {_safe_stem(x) for x in [r.get("name"), *(r.get("aliases") or [])] if isinstance(x, str) and x}]
        live = [r for r in claims if r.get("state") != "retired"]
        if not claims:
            out["left_no_row"] += 1
        elif not live:
            out["left_retired"] += 1
        elif len(live) > 1:
            out["left_ambiguous"] += 1
        elif st in _sources(root, live[0]):
            todo[live[0]["id"]] = live[0]
        else:
            out["left_ambiguous"] += 1      # the one live row is not the only one that has or had the name: nobody's to take
    for row in todo.values():
        try:
            srcs = [s for s in _sources(root, row) if _holds_in(_listing(d), s)]
            res = adopt_for(root, row, dry_run)
        except Exception as e:      # noqa: BLE001 - one session's trouble is a log line; the others go on
            log.warning("chat store: sweep failed: %s", type(e).__name__)
            out["errors"] += 1
            continue
        if res in ("moved", "merged"):
            out["moved"] += len(srcs)
            out["merged"] += res == "merged"
        elif res == "skipped":
            out["errors"] += 1
    if dry_run:
        out["lines_after"] = out["lines_before"]
        return out
    after = _listing(d)
    out["lines_after"], keys_after = _count_lines(d, sorted(_stems_on_disk(after)))
    out["ids_lost"] = len(keys_before - keys_after)
    return out


def adopted_stem(root: Path, session: str) -> str:
    """`write_stem`, after the files of the session's names are moved under its id (`adopt_for`; a failure is a log line). The stem a writer writes under."""
    return _prepare(root, session)[0]


_PLAN: dict[tuple[str, str], tuple] = {}


def _prepare(root: Path, session: str) -> tuple[str, list[str]]:
    """(the stem to write `session` under, the source stems that still hold its lines). A leftover is a move that failed or an old-name writer; the next number
    continues past it (`_last_seq`) so a later merge never meets two lines with one number."""
    rows, key = _registry_rows(root), (os.fspath(root), session)
    plan = _PLAN.get(key)
    if plan is None or plan[0] is not rows:      # the registry is the same list until its file changes: the row, id and sources are worked out once
        stem = _stem(session)
        row = _writer_row(root, session)
        tgt = _safe_stem(row["id"]) if row and row.get("id") else None
        base = os.path.join(os.fspath(root), RC.DIR_NAME, DIR_NAME)
        srcs = [(s, os.path.join(base, s + ".jsonl")) for s in _sources(root, row)] if tgt else []
        if len(_PLAN) >= 1024:
            _PLAN.clear()
        plan = _PLAN[key] = (rows, stem, tgt, row, srcs)
    _, stem, tgt, row, srcs = plan
    if tgt is None:
        return stem, []
    left = [s for s, path in srcs if os.path.exists(path)]      # a name file is there whenever its rolled files are (the move removes it last)
    if left:
        try:
            adopt_for(root, row)
        except Exception as e:      # noqa: BLE001 - the write goes on under the id; the move is tried again at the next write
            log.warning("chat store: adopt failed: %s", type(e).__name__)
        names = _listing(_dir(root))
        left = [s for s in left if _holds_in(names, s)]
    return tgt, left


def _has_screen(root: Path, session: str, stem: str) -> bool:
    """False only for a session that has no chat screen: a chat session is configured and this is another. Nothing configured: unknown, the long window.
    The setting holds a name or a registry id (and an old name still reaches the session): it is read as sessionref.find reads a ref, against the registry row
    whose id is this session's file stem or whose name is `session`."""
    try:
        chat = CFG.chat_session()
    except Exception:      # noqa: BLE001 - an unreadable setting is no reason to drop lines
        return True
    return not chat or _is_named(root, stem, chat)


def _is_chat(root: Path, session: str, stem: str) -> bool:
    """Whether `session` is the configured chat session (False with none configured or an unreadable setting)."""
    try:
        chat = CFG.chat_session()
    except Exception:      # noqa: BLE001
        return False
    return bool(chat) and _is_named(root, stem, chat)


def _is_named(root: Path, stem: str, chat: str) -> bool:
    """Whether the lines filed under `stem` (`write_stem` of the writer) are the chat setting's. `chat` is what was typed, resolved here to the registry id
    (sessionref.find), else to the stem a writer of that name files under: a session is never matched by its name."""
    if chat == stem:
        return True
    from . import sessionref      # here, not at the top: sessionref imports sessions, which imports this module
    row = sessionref.find(_registry_rows(root), chat)
    return (row.get("id") if row is not None else _safe_stem(chat)) == stem


SENDS_ONLY_EXT = ".sends-only"      # beside the store file: epoch ms from which the chat session's replies reach the chat by `sala chat send` alone
SHOWN_EXT = ".sends-only.shown"      # beside it: "after upto" lines in epoch ms, the spans since then whose words were written the old way


def _turn_start(rows: list[dict]) -> int | None:
    """The time of the last input line (or claim) of the turn `rows` end in (after the last turn_end), None when they hold none."""
    for r in reversed(rows):
        if r.get("kind") == "turn_end":
            return None
        if (r.get("from") in ("user", "other") or r.get("kind") == "claim") and type(r.get("ts")) is int:
            return r["ts"]
    return None


def _first_unsent_turn(rows: list[dict]) -> int | None:
    """When the turn of the first `unsent` reply of `rows` began (that reply's own time when its input line is not there), None with no such reply."""
    for i, r in enumerate(rows):
        if r.get("unsent") and type(r.get("ts")) is int:
            start = _turn_start(rows[:i])
            return r["ts"] if start is None else min(start, r["ts"])
    return None


def _mark_sends_only(root: Path, stem: str, ts_ms: int) -> None:
    """Keep the time the send-only rule began for this session; a later call leaves it. That is the start of the turn it is first marked in (`ts_ms` when no
    input line says so), so the words that turn wrote before its Stop are covered too; a mark file that was lost is put back from the first unsent reply."""
    d = _dir(root)
    if (d / f"{stem}{SENDS_ONLY_EXT}").exists():
        return
    rows = _raw(root, "", stem=stem)
    began = _first_unsent_turn(rows)
    if began is None:
        start = _turn_start(rows)
        began = ts_ms if start is None else min(start, ts_ms)
    d.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(d / f"{stem}{SENDS_ONLY_EXT}", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return
    with os.fdopen(fd, "w") as fh:
        fh.write(str(began))


def mark_if_chat(root: Path, session: str, ts_ms: int | None = None) -> None:
    """The prompt hook's call, so the chat session's first turn under the rule draws none of its words while it still runs."""
    stem = write_stem(root, session)
    if _is_chat(root, session, stem):
        _mark_sends_only(root, stem, int(time.time() * 1000) if ts_ms is None else int(ts_ms))


class _Cut(int):
    """`sends_only_since`'s answer: the time the send-only rule began, with `shown`: the spans (after, up to] written the old way since (the store off, or code
    without the rule), which the reader saw and the rule leaves drawn. Ask `withheld`, not a comparison."""
    shown: tuple[tuple[int, int], ...] = ()


def withheld(cut: int | None, ts_ms: float) -> bool:
    """Whether the send-only rule (`sends_only_since`'s `cut`) keeps words of the chat session written at `ts_ms` off the chat."""
    return cut is not None and ts_ms >= cut and not any(a < ts_ms <= b for a, b in getattr(cut, "shown", ()))


def _old_way_spans(rows: list[dict]) -> list[tuple[int, int]]:
    """The turns of `rows` whose final reply was not written under the rule (a Stop's text line with no `unsent`): each from the turn_end before it, or
    from the first line of `rows` when a roll has taken that turn_end (never from 0: every word withheld before it would be drawn again)."""
    out, end = [], None
    for r in rows:
        if type(r.get("ts")) is not int:
            continue
        if end is None:
            end = r["ts"] - 1
        if r.get("kind") == "turn_end":
            end = r["ts"]
        elif r.get("kind") == "text" and r.get("src") == "hook-stop" and not r.get("unsent"):
            out.append((end, r["ts"]))
    return out


_SPANS: dict[str, tuple[tuple, list[tuple[int, int]]]] = {}      # live file -> (its (inode, size, mtime_ns), its `_old_way_spans`)


def _live_spans(root: Path, stem: str) -> list[tuple[int, int]]:
    path = os.fspath(_dir(root) / f"{stem}.jsonl")
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return []
    sig = (st.st_ino, st.st_size, st.st_mtime_ns)
    hit = _SPANS.get(path)
    if hit is None or hit[0] != sig:
        if len(_SPANS) >= 16:
            _SPANS.clear()
        hit = _SPANS[path] = (sig, _old_way_spans(_raw(root, "", stem=stem)))
    return hit[1]


def _kept_spans(d: Path, stem: str) -> list[tuple[int, int]]:
    """The spans on file (`_keep_spans`); a torn line is skipped."""
    try:
        got = (d / f"{stem}{SHOWN_EXT}").read_text(encoding="utf-8", errors="replace").split("\n")      # bad bytes spoil their own line alone
    except FileNotFoundError:
        return []
    return [(int(p[0]), int(p[1])) for line in got if len(p := line.split()) == 2 and p[0].isdecimal() and p[1].isdecimal()]


def _keep_spans(d: Path, stem: str, spans: list[tuple[int, int]]) -> None:
    """Add `spans` to the session's file of old-way spans. Only a session under the rule has one."""
    if not spans or not (d / f"{stem}{SENDS_ONLY_EXT}").exists():
        return
    have = set(_kept_spans(d, stem))
    spans = [s for s in spans if s not in have]      # a roll computes the same spans again
    if not spans:
        return
    fd = os.open(d / f"{stem}{SHOWN_EXT}", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write("".join(f"{a} {b}\n" for a, b in spans))


def note_off(root: Path, session: str, prompting: bool = False, ts_ms: int | None = None) -> None:
    """A hook's call with the store off, which writes no line: keep that what the chat session wrote in the current turn was written the old way. Never
    further back: an interrupted turn has no turn_end, and its words stay withheld. `prompting` (the prompt hook): the turn starts now, and the kept span's
    end is the only record of that time, which the Stop's call starts from. A prompt with no line written since the last such call starts from that call."""
    d, stem = _dir(root), write_stem(root, session)
    if not (d / f"{stem}{SENDS_ONLY_EXT}").exists():
        return
    rows = [r for r in _raw(root, session, stem=stem) if type(r.get("ts")) is int]
    now = int(time.time() * 1000) if ts_ms is None else int(ts_ms)
    noted = max((b for _, b in _kept_spans(d, stem)), default=0)
    if prompting:
        start = noted if rows and noted > max(r["ts"] for r in rows) else now
    else:
        end = next((r["ts"] for r in reversed(rows) if r.get("kind") == "turn_end"), rows[0]["ts"] - 1 if rows else now)
        start = max(end, _turn_start(rows) or 0, noted)
    _keep_spans(d, stem, [(start, now)])


def sends_only_since(root: Path | None, session: str) -> int | None:
    """For the chat session, the epoch ms from which no free text of its turns is drawn, counted or rung; None for every other session, before its first prompt
    or Stop, and with the store off."""
    if root is None or not enabled():
        return None
    try:
        stem = write_stem(root, session)
        if not _is_chat(root, session, stem):
            return None
        try:
            since = int((_dir(root) / f"{stem}{SENDS_ONLY_EXT}").read_text())
        except FileNotFoundError:
            since = _first_unsent_turn(_raw(root, session, stem=stem))
        if since is None:
            return None
        cut = _Cut(since)
        cut.shown = (*_kept_spans(_dir(root), stem), *_live_spans(root, stem))
        return cut
    except (OSError, ValueError):
        return None


def _check_root(root: Path) -> None:
    """A root that is no folder, or the chat-record folder itself, would read as an empty store and hide the mistake."""
    if not Path(root).is_dir():
        raise ValueError(f"store root {str(root)!r} is not a directory; expected sala's state dir (it holds {RC.DIR_NAME}/)")
    if (Path(root) / DIR_NAME).is_dir() and not (Path(root) / RC.DIR_NAME).exists():
        raise ValueError(f"store root {str(root)!r} is the {RC.DIR_NAME} folder; expected sala's state dir, the folder that holds {RC.DIR_NAME}/")


def _parse(raw: bytes) -> dict | None:
    try:
        d = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def _last_seq(fd: int) -> int:
    """The highest number in the file, read from its end in chunks, so a file of any size costs the same."""
    size = os.fstat(fd).st_size
    end, carry = size, b""
    while end > 0:
        start = max(0, end - 65536)
        chunk = os.pread(fd, end - start, start) + carry
        parts = chunk.split(b"\n")
        carry = parts[0] if start > 0 else b""
        for raw in reversed(parts[1:] if start > 0 else parts):
            d = _parse(raw) if raw.strip() else None
            if d and isinstance(d.get("seq"), int):
                return d["seq"]
        end = start
    return 0


def _next_seq(d: Path, fd: int, left: list[str]) -> int:
    """The next number: past the live file's last, and past the last of every file of this session that was not moved yet (`left`), whatever name that file's lines carry in their ids."""
    last = _last_seq(fd)
    for s in left:
        try:
            sfd = os.open(d / f"{s}.jsonl", os.O_RDONLY)
        except OSError:
            continue
        try:
            last = max(last, _last_seq(sfd))
        finally:
            os.close(sfd)
    return last + 1


def append(root: Path, session: str, *, frm: str, to: str, body: str = "", kind: str = "text", status: str = "ok", label: str | None = None, bg: int = 0,
           src: str = "", ts_ms: int | None = None, zone=None, ref: str | None = None, uploads: list | None = None, within=None, kept: list | None = None, extra: dict | None = None, once=None, strict: bool = False, noted=None) -> str:
    """Add one line to `session`'s file and return its id. The number is the file's last plus one, taken under the lock the write happens under. Raises OSError when
    the file cannot be written and ValueError for a bad name, before anything is written.
    `within(line, stem)` runs under that lock after the line is written: a promise record opens or voids in the same transaction scope. The reply comes first and is
    never undone: when `within` raises, the error is logged once with the line's id and the line stays (a line with no record is the sign of the failed record).
    `strict` (a send) undoes it instead and raises. `noted(id)` runs under the lock before the write, so it has the id before any reader can see the line. `once(stem)` runs under the lock before the write: an id it returns is returned and nothing is written."""
    if status not in ("ok", "refused"):
        _stem(session)
        raise ValueError(f"bad status {status!r}")
    ts_ms = int(time.time() * 1000) if ts_ms is None else int(ts_ms)
    d = _dir(root)
    stem, left = _prepare(root, session)      # a bad name raises here, before anything is made
    d.mkdir(parents=True, exist_ok=True)
    lock = os.open(d / f"{stem}.lock", os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if once and (had := once(stem)):
            return had
        fd = os.open(d / f"{stem}.jsonl", os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            seq = _next_seq(d, fd, left)
            line = {"v": 1, "id": f"r:{session}:{seq}", "seq": seq, "from": frm, "to": to, "kind": kind, "status": status, "label": label, "bg": int(bg),
                    "body": (body or "")[:CT.TEXT_MAX], "ts": ts_ms, "day": RC.day_of(ts_ms, zone), "src": src}
            if ref:
                line["ref"] = ref
            if kept:
                line["kept"] = list(kept)      # the promise ids a reply's kept marker names (promises.answered)
            if uploads:
                line["uploads"] = [{"path": str(p), "image": bool(img)} for p, img in uploads]
            line.update(extra or {})
            if noted:
                noted(line["id"])
            size = os.fstat(fd).st_size
            glue = b"\n" if size and os.pread(fd, 1, size - 1) != b"\n" else b""     # a cut-short last line ends first
            data = glue + (json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
            if os.write(fd, data) != len(data):
                os.ftruncate(fd, size)
                raise OSError("chat store: short write")
            if within:
                try:
                    within(line, stem)
                except Exception as e:      # noqa: BLE001 - the line is stored; a line with no record is the sign the record failed
                    if strict:
                        os.ftruncate(fd, size)
                        raise
                    log.warning("chat store: record for %s failed: %s", line["id"], type(e).__name__)
        finally:
            os.close(fd)
        try:
            _roll_if_due(root, d, stem, session, int(time.time() * 1000))
        except Exception as e:      # noqa: BLE001 - the line is written; a roll that failed is tried again at the next write
            log.warning("chat store: roll failed: %s", type(e).__name__)
        return line["id"]
    finally:
        os.close(lock)


def _named(root: Path, session: str, ids: list[str]) -> dict[str, dict]:
    """The folded text lines `ids` of `session`. Raises ValueError when an id is no line of the session."""
    have = {r["id"]: r for r in lines(root, session, archive=True) if r.get("kind") == "text"}
    if gone := [i for i in ids if i not in have]:
        raise ValueError(f"no line of this session has the id {', '.join(gone)}")
    return {i: have[i] for i in ids}


def mark_test(root: Path, session: str, ids: list[str], zone=None, by: str = "") -> tuple[list[str], int]:
    """Mark the stored lines `ids` of `session` as a test's (LINES A TEST SENT) and close the open promise of each:
    (the ids marked now, how many were already). Raises ValueError, with nothing written, when an id is no line of the
    session."""
    have = _named(root, session, ids)
    new = [i for i, r in have.items() if not r.get("test")]
    for ref in new:
        append(root, session, frm=session, to="user", kind="test", ref=ref, src="mark", zone=zone, strict=True,
               extra={"by": by}, within=lambda line, stem, ref=ref: PM.void_for(root, session, ref, PM.TEST))
    return new, len(have) - len(new)


def unmark_test(root: Path, session: str, ids: list[str], zone=None,
                by: str = "") -> tuple[list[str], int, list[str]]:
    """Take the test mark off the lines `ids` of `session`: (the ids unmarked now, how many were not marked, the ids
    whose promise is open again). A promise is opened again where the mark voided it, and opened for a `[pre-answer]`
    that was written marked and so never had one; a closed one and a refused reply's stay as they are. Raises
    ValueError as `mark_test`."""
    have = _named(root, session, ids)
    new = [i for i, r in have.items() if r.get("test")]
    again: list[str] = []

    def restore(line: dict, stem: str, old: dict) -> None:
        if old["status"] != "ok":
            return
        opens = old.get("label") == "pre-answer" and old["to"] == "user"
        opens = opens and (old["src"] == "send" or _has_screen(root, session, stem))
        if PM.restore_for(root, session, {**old, "test": False}, stem, opens):
            again.append(old["id"])

    for ref in new:
        append(root, session, frm=session, to="user", kind="test", ref=ref, src="mark", zone=zone, strict=True,
               extra={"by": by, "off": True}, within=lambda line, stem, old=have[ref]: restore(line, stem, old))
    return new, len(have) - len(new), again


def find_test(root: Path, session: str, start: str) -> list[tuple[str, str]]:
    """What `mark_test` may be given: ("input", id) for each unmarked line that reached `session` from the user's side
    and begins with `start`, and ("reply", id) for each unmarked reply or send of a turn that only such lines, and
    marked ones, reached. Read only."""
    raw = _raw(root, session, archive=True, stem=write_stem(root, session))
    marked = marked_ids(raw)
    found = {r["id"] for r in raw
             if r.get("kind") == "text" and r.get("from") in ("user", "other") and isinstance(r.get("body"), str)
             and CK.unstamp(r["body"]).lstrip().startswith(start)}
    out: list[tuple[str, str]] = []
    got: list[str] = []
    for r in raw:
        if r.get("kind") == "turn_end":
            got = []
        got += input_ids([r])
        if r.get("kind") != "text" or r["id"] in marked:
            continue
        if r["id"] in found:
            out.append(("input", r["id"]))
        elif (r.get("from") not in ("user", "other") and r.get("send") != "urgent"
              and set(got) <= found | marked and set(got) & found):
            out.append(("reply", r["id"]))
    return out


# ── limits: rolling the old lines out of the live file ──────────────────────────────────────────────────────

def _archives(d: Path, stem: str) -> list[tuple[int, str, Path]]:
    """The rolled files of one session: (last seq, day, path), oldest first. The pattern is exact, so a session whose name starts with this one's is not mixed in."""
    pat = re.compile(re.escape(stem) + r"\.(\d{4}-\d\d-\d\d)\.(\d+)\.jsonl\.gz")
    out = []
    try:
        names = os.listdir(d)
    except OSError:
        return []
    for n in names:
        m = pat.fullmatch(n)
        if m:
            out.append((int(m.group(2)), m.group(1), d / n))
    return sorted(out)


def _first_ts(path: Path) -> int | None:
    with open(path, "rb") as f:
        head = f.read(65536)
    first = head.split(b"\n", 1)[0] if b"\n" in head else b""
    r = _parse(first) if first.strip() else None
    return r["ts"] if r and isinstance(r.get("ts"), int) else None


def _roll_if_due(root: Path, d: Path, stem: str, session: str, now_ms: int) -> bool:
    """Roll the old lines of one live file when it is past ROLL_BYTES or holds a line older than its window. The caller holds the session's lock. True when it rolled."""
    live = d / f"{stem}.jsonl"
    try:
        size = live.stat().st_size
    except FileNotFoundError:
        return False
    side = not _has_screen(root, session, stem)
    cutoff = now_ms - (SIDE_DAYS if side else ROLL_DAYS) * DAY_MS
    if size <= ROLL_BYTES:
        first = _first_ts(live)
        if first is None or first >= cutoff:
            return False
    items = []      # (raw line, ts, seq, day): blank lines go, a line that does not parse stays with its neighbors
    for raw in live.read_bytes().split(b"\n"):
        if raw.strip():
            r = _parse(raw) or {}
            items.append((raw, r.get("ts") if isinstance(r.get("ts"), int) else None, r.get("seq") if isinstance(r.get("seq"), int) else None,
                          r.get("day") if isinstance(r.get("day"), str) and re.fullmatch(r"\d{4}-\d\d-\d\d", r["day"]) else None))
    cut, kept = len(items), 0
    for i in range(len(items) - 1, -1, -1):
        raw, ts, _, _ = items[i]
        if cut < len(items) and (kept + len(raw) + 1 > KEEP_BYTES or (ts is not None and ts < cutoff)):
            break
        kept += len(raw) + 1      # the newest line is always kept
        cut = i
    old = items[:cut]
    if not old:
        return False
    seq = max([s for _, _, s, _ in old if s is not None] or [0])
    day = next((dy for _, _, _, dy in reversed(old) if dy), RC.day_of(now_ms, None))
    tmp, final = d / f"{stem}.gz.tmp", d / f"{stem}.{day}.{seq}.jsonl.gz"
    with open(tmp, "wb") as f:
        with gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as g:
            g.write(b"".join(raw + b"\n" for raw, _, _, _ in old))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, final)
    _keep_spans(d, stem, _old_way_spans([_parse(raw) or {} for raw, _, _, _ in items]))      # before the live file loses the lines that say so
    tmp = d / f"{stem}.jsonl.tmp"
    with open(tmp, "wb") as f:
        f.write(b"".join(raw + b"\n" for raw, _, _, _ in items[cut:]))
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, live)
    return True


def roll(root: Path, session: str, now_ms: int | None = None) -> bool:
    """Roll `session`'s live file now if it is due (see LIMITS AND NAMES), under its lock. Raises what the roll raises. True when it rolled."""
    _stem(session)
    d = _dir(root)
    if not d.is_dir():
        return False
    stem = adopted_stem(root, session)
    lock = os.open(d / f"{stem}.lock", os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _roll_if_due(root, d, stem, session, int(time.time() * 1000) if now_ms is None else int(now_ms))
    finally:
        os.close(lock)


def safely(fn, *args, **kw):
    """Run a writer; any error is a log line and None. The one wrapper hooks and routes use."""
    try:
        return fn(*args, **kw)
    except Exception as e:      # noqa: BLE001 - the contract: a store failure never reaches the turn
        log.warning("chat store: write failed: %s", type(e).__name__)
        return None


# ── the writers ─────────────────────────────────────────────────────────────────────────────────────────────

def _words_of(body) -> str:
    return _norm(SEND_LEAD.sub("", CT.split_label(CT.strip_markers(body if isinstance(body, str) else ""))[1], count=1))


class Unread(ValueError):
    """A send refused, nothing stored, because unread answers are not named. `unread`: their lines; `related`: up to 3 read ones on the same board item;
    `item`: that item ("" for none); `states`: {id: deliveryqueue's state}; `again`: the call named some, so what is listed came since."""

    def __init__(self, unread: list[dict], related: list[dict], item: str, states: dict, again: bool):
        super().__init__(f"{len(unread)} unread answers are not named")
        self.unread, self.related, self.item, self.states, self.again = unread, related, item, states, again


class NoSuchSend(ValueError):
    """A send names a number that is no sent message of this session."""


def ids_of(r: dict, key: str) -> tuple:
    """The line ids the stored line `r` lists under `key` (a send's "replaces", "same_topic", "folds"); () for none."""
    v = r.get(key)
    return tuple(i for i in v if isinstance(i, str)) if isinstance(v, list) else ()


def declared(rows: list[dict], *keys: str):
    """(id of a line, the ids it lists under `keys`) for each line of `rows` that lists any."""
    return ((r["id"], got) for r in rows if (got := tuple(i for k in keys for i in ids_of(r, k))))


def turn_ended(raw: list[dict]) -> bool:
    """Whether a turn_end comes after everything that reached the session in the raw lines `raw`: what runs now started with no input line."""
    ended = False
    for r in raw:
        kind = r.get("kind")
        if kind == "turn_end":
            ended = True
        elif kind == "claim" or (kind == "text" and r.get("from") in ("user", "other") and r.get("src") != "web"):
            ended = False
    return ended


def _turn_from(raw: list[dict], blocked: bool = False) -> int:
    """Where the open turn of the raw lines `raw` starts: after the last turn_end. `blocked`: see `_turn_sends`."""
    cuts = [i for i, r in enumerate(raw) if r.get("kind") == "turn_end"]
    if blocked:
        while cuts and raw[cuts[-1]].get("continued"):
            cuts.pop()
        del cuts[-1:]
    return cuts[-1] + 1 if cuts else 0


def marked_ids(raw: list[dict]) -> set[str]:
    """The ids of the raw lines `raw` that are marked as a test's now (LINES A TEST SENT)."""
    out: set[str] = set()
    for r in raw:
        if r.get("kind") == "test":
            (out.discard if r.get("off") else out.add)(r["ref"])
        elif r.get("test"):
            out.add(r["id"])
    return out


def input_ids(raw: list[dict]) -> list[str]:
    """The ids of the lines that reached the session in `raw`: an input line, or for a web line the claim that says the
    terminal took it up."""
    return [r["ref"] if r.get("kind") == "claim" else r["id"] for r in raw
            if r.get("kind") == "claim"
            or (r.get("kind") == "text" and r.get("from") in ("user", "other") and r.get("src") != "web")]


def _test_turn(raw: list[dict], blocked: bool = False) -> bool:
    """Whether everything that reached the open turn of `raw` was a test's."""
    got = input_ids(raw[_turn_from(raw, blocked):])
    return bool(got) and set(got) <= marked_ids(raw)


def _turn_sends(raw: list[dict], ends: bool, blocked: bool = False) -> list[dict]:
    """The sent lines of the turn that is open at the end of `raw`: after the last input line or claim, and, with `ends`, after the last turn_end. `blocked`: the
    Stop asking continues a blocked one, so the blocked Stop's turn_end (and those of the blocked Stops before it) ends no turn (see SENDS)."""
    start = _turn_from(raw, blocked) if ends else 0
    for i in range(start, len(raw)):
        r = raw[i]
        kind = r.get("kind")
        if kind == "claim" or (kind == "text" and r.get("from") in ("user", "other") and r.get("src") != "web"):
            start = i + 1
    return [r for r in raw[start:] if r.get("src") == "send" and r.get("status") == "ok"]


def _sent_covers(sends: list[dict], text: str) -> bool:
    """Whether the sends of a turn leave its final reply `text` off the chat: an answer or urgent message that is not interim, or the same words."""
    words = _words_of(text)
    return any((r.get("send") in ("answer", "urgent") and r.get("label") != "pre-answer") or _words_of(r.get("body")) == words for r in sends)


def write_send(root: Path, session: str, body: str, *, send: str, owner: str, interim: bool = False, soon: bool = False, reason: str = "",
               to_id: str = "", zone=None, ts_ms: int | None = None, transcript: Path | None = None, replaces: tuple = (), same_topic: tuple = (),
               other_topic: tuple = (), read_ms: int | None = None, tapped: int | None = None,
               briefing: bool = False) -> tuple[str, bool]:
    """Store a message the chat session sends (`sala chat send`): (its line id, True when this call wrote it). `to_id`: promise record ids, comma-separated; each
    open one of this session goes in `kept` (it closes when the chat draws the line), the others in `reply_to`, comma-separated. `interim` opens a promise record with the line. The same words already
    sent in this turn with the same `to_id` ids, `interim` and `soon` (for urgent: the same urgent message, reason included): that line's id and False. Raises ValueError for a message that is refused and OSError when the line or its record cannot be written; either
    way nothing is stored. `transcript`: the calling session's (`_at_once`).
    `briefing`: this is the scheduled message still owed (`_briefing_owed`), sent late: it shows at once and is named
    on the line (`summary_of`), whatever turn it goes out on. With none owed the line is an ordinary one. A copy of the
    same words still waiting is replaced by this line, so the owner gets them once.
    UNREAD ANSWERS. A sent answer, urgent or news message the owner has not read (it waits, or it was drawn after `read_ms`, the read marker) must be named by its
    number in `replaces`, `same_topic` or `other_topic`, else Unread. A replaced one that is unread is folded (deliveryqueue.fold) and the promises it kept go to
    the new line; a replaced one already read is only marked. "Unread" is decided under the store's lock, so no answer
    slips in between. A read number in `same_topic` or `other_topic` says nothing: it is dropped, never refused, and the
    line counts those in `read_left_out`.
    TAPPED. `tapped`: the number of a stored draft the owner tapped (`writing`); this message is its fresh writing. It
    shows at once, keeps the open promises the
    drafts of that tap kept, and those drafts are then superseded and folded: never drawn, listed or counted. Only that
    draft's own fresh writing makes this call a repeat; the same words sent this turn without `tapped` are replaced."""
    if interim and tapped is not None:
        raise ValueError("an 'on it' is no fresh writing: give --tapped to the answer itself")
    if interim and replaces:
        raise ValueError("an 'on it' replaces nothing: give --replaces to the answer itself")
    to_ids = list(dict.fromkeys(i for i in to_id.split(",") if i))
    if any(i not in to_ids for i in CT.kept_ids(body)):
        raise ValueError("name the promise with --to q:<id>, not with a kept marker")
    body = CT.split_label(CT.strip_markers(body))[1].strip()
    if send not in SEND_KINDS:
        raise ValueError(f"--kind is one of {', '.join(SEND_KINDS)}")
    if interim and send != "answer":
        raise ValueError("--interim goes with --kind answer only")
    if not body:
        raise ValueError("the message on stdin is empty")
    words = _words_of(body)
    if send == "urgent":
        reason = " ".join(reason.split())
        if len(reason.replace(" ", "")) < 3:
            raise ValueError("--kind urgent needs --reason with at least 3 characters")
        if urgent_mark(body, owner):
            raise ValueError("leave the urgent line out of the message: --reason writes it")
        body = f"[for {owner}] urgent: {reason}\n{body}"
    elif urgent_mark(body, owner):
        raise ValueError("the message opens with the urgent line: send it with --kind urgent --reason")
    if len(body) > CT.TEXT_MAX:
        raise ValueError(f"the message is over {CT.TEXT_MAX} characters")
    if address := LK.unlinked(body):
        raise ValueError(f"{address} is in backticks, which the chat shows as neither a link nor a copy box: "
                         "write it as [name](url), or put text to paste elsewhere in a fenced block")
    extra: dict = {"send": send, **({"soon": True} if soon else {}), **({"reason": reason} if reason else {})}
    kept: list[str] = []
    if to_ids:
        owed = {rec["id"] for _, rec in PM.open_of(root, session)}
        kept += [i for i in to_ids if i in owed]
        if missing := [i for i in to_ids if i not in owed]:
            extra["reply_to"] = ",".join(missing)
    had: list[str] = []
    ts_ms = int(time.time() * 1000) if ts_ms is None else int(ts_ms)
    code = ("now" if send == "urgent" or soon else "send") + ("-interim" if interim else "")
    marks = (0, 0)      # read before the store's lock is taken: the hooks of the same session wait on it
    if transcript is not None:
        try:
            marks = _turn_marks(transcript)
        except Exception as e:      # noqa: BLE001 - a transcript that cannot be read never stops a send: the store alone decides
            log.warning("chat store: the transcript could not be read: %s", type(e).__name__)
    summary = send != "urgent" and not interim      # an urgent send shows anyway and an 'on it' is no summary
    returned: list[str] = []      # scheduled turns whose work this turn brings back; read before the lock, as `marks`
    if transcript is not None and summary:
        from . import chatreturns as RT      # not at the top: only a send needs it and the strip's readers it brings
        try:
            raw = _raw(root, session, stem=write_stem(root, session))
            returned = RT.scheduled_sources(transcript, raw, ts_ms, _scheduled_line)
        except Exception as e:      # as above
            log.warning("chat store: the transcript could not be read: %s", type(e).__name__)

    pending = writing(root, session, transcript, ts_ms / 1000)      # read before the lock, as `marks`
    tap: list = []      # the tap `tapped` names, found under the lock
    tap_ids: list = []      # what the fresh writing supersedes

    def repeats(r: dict) -> bool:
        named = {k for k in r.get("kept") or [] if k not in ids_of(r, "inherited")}      # a promise taken over from a folded answer is no --to
        named.update(filter(None, str(r.get("reply_to") or "").split(",")))
        if tapped is not None and r.get("tapped") != tapped:      # only that draft's own fresh writing repeats it
            return False
        if (named, r.get("label") == "pre-answer", bool(r.get("soon"))) != (set(to_ids), interim, soon):
            return False
        if send == "urgent":
            return r.get("send") == "urgent" and _norm(r.get("body")) == _norm(body)
        return _words_of(r.get("body")) == words

    def once(stem: str) -> str | None:
        raw = _raw(root, session, stem=stem)
        test = send != "urgent" and _test_turn(raw)
        late = _briefing_owed(raw, ts_ms) if briefing else None
        turn = _turn_sends(raw, ends=True)
        had.extend(r["id"] for r in turn if repeats(r) and not (late and not r.get("summary_of")))
        if interim and not had:      # sent again after a blocked Stop: the promise it opened is still open, and a second line would open a second one
            open_ids = {rec["id"] for _, rec in PM.open_of(root, session)}
            had.extend(r["id"] for r in _turn_sends(raw, ends=False) if r["id"] in open_ids and repeats(r))
        if had:
            return had[0]
        if test:      # hidden: it replaces, keeps and closes nothing of what he sees
            extra["test"] = True
            kept.clear()
            return None
        declare(raw, late)
        scheduled = _in_scheduled_turn(raw)
        owed = late or (_scheduled_line(raw) if scheduled else _owed(raw, returned))
        if owed and summary:
            extra["summary_of"] = owed
        if tapped is not None or scheduled or owed or _at_once(root, session, raw, code, ts_ms, marks):
            extra["at_once"] = True
        return None

    def declare(raw: list[dict], late: str | None) -> None:
        """Refuse a send that leaves an unread answer unnamed, else put what it declares on the line."""
        rows = _fold(raw)
        sends = {r["seq"]: r for r in rows if r.get("src") == "send" and r.get("kind", "text") == "text" and r["status"] == "ok" and type(r.get("seq")) is int}
        named = {*replaces, *same_topic, *other_topic}
        if gone := named - sends.keys():
            raise NoSuchSend(f"no sent message of this session has the number {', '.join(map(str, sorted(gone)))}")
        states = send_states(rows, SUP.released_at(root))
        def unseen(r: dict) -> bool:
            state = states.get(r["id"])
            return state == DQ.WAITING or state == DQ.SHOWN and read_ms is not None and r["ts"] > read_ms
        named_beside = {*same_topic, *other_topic}
        read = {n for n in named_beside if states.get(sends[n]["id"]) == DQ.SHOWN and not unseen(sends[n])}
        group: list[dict] = []
        if tapped is not None:
            draft = next((r for r in rows if r.get("seq") == tapped and r.get("kind", "text") == "text"), None)
            tap[:] = [t for t in SUP.taps(root) if draft and draft["id"] in t[1]][-1:]
            if draft is None or not tap:
                raise NoSuchSend(f"no draft the owner tapped has the number {tapped}")
            if draft["id"] in SUP.uuids(root):
                raise ValueError(f"draft {tapped} was written afresh already: nothing more is owed for it")
            group = [r for r in rows if r["id"] in tap[0][1]]
        twins = []      # the same words sent this turn without --tapped, still unread: the fresh writing replaces them
        if tapped is not None:
            taken_already = pending | {r["id"] for r in group}
            twins = [sends[r["seq"]] for r in _turn_sends(raw, ends=True)
                     if not r.get("tapped") and _words_of(r.get("body")) == words and r["id"] not in taken_already
                     and r.get("seq") in sends and unseen(sends[r["seq"]])]
            # one that never showed goes as a draft does, never drawn; one on the screen is folded as replaced
            hidden = [r for r in twins if states.get(r["id"]) == DQ.WAITING]
            group += hidden
            tap_ids.extend([*tap[0][2], *(r["id"] for r in hidden)])
            named.update(r["seq"] for r in twins)
            extra["tapped"] = tapped
        drafts = {r["id"] for r in group}
        # the owed scheduled message takes over its own waiting copy; a delivered one is left as it is, as is a tapped draft
        copies = [n for n, r in sends.items()
                  if late and r["id"] not in pending | drafts
                  and states.get(r["id"]) == DQ.WAITING and _words_of(r.get("body")) == words]
        replaced = list(dict.fromkeys([*replaces, *copies]))
        named.update(copies)
        for n in replaces:
            if sends[n]["id"] in pending | drafts:
                raise ValueError(f"number {n} is a draft the owner tapped, which is never shown: send its fresh writing with --tapped {n}, "
                                 "not --replaces")
        answers = [r for r in sends.values() if r.get("label") != "pre-answer"]      # an "on it" is no answer: nothing has to be said about it
        missing = [r for r in answers if unseen(r) and r["seq"] not in named and r["id"] not in pending | drafts]
        if missing:
            item = PL.item_in(body)
            related = [r for r in answers if item and states.get(r["id"]) == DQ.SHOWN and not unseen(r) and r["seq"] not in named and PL.item_in(r["body"]) == item]
            raise Unread(missing, related[-3:][::-1], item, states, bool(named - read))
        if read:
            extra["read_left_out"] = len(read)
        over = [*replaced, *(r["seq"] for r in twins if r not in group)]
        beside = [n for n in same_topic if n not in read and n not in copies]
        for key, numbers in (("replaces", over), ("same_topic", beside)):
            if numbers:
                extra[key] = [sends[n]["id"] for n in dict.fromkeys(numbers)]
        # the fresh writing stands in its drafts' place: a "Changed" line that led to one of them leads on to it
        if rewritten := [r["id"] for r in group if r.get("src") == "send"]:
            extra["replaces"] = list(dict.fromkeys([*extra.get("replaces", ()), *rewritten]))
        folded = [sends[n] for n in dict.fromkeys(over) if unseen(sends[n])]
        folded += [r for r in group if r.get("src") == "send"]
        if folded:
            extra["folds"] = [r["id"] for r in folded]
        folded += [r for r in group if r.get("src") != "send"]
        if not folded:
            return
        open_ids = {rec["id"] for _, rec in PM.open_of(root, session)}
        taken = list(dict.fromkeys(k for r in folded for k in r.get("kept") or [] if k in open_ids and k not in kept))
        if taken:      # the row of a promise a folded answer kept closes when the chat shows the answer in its place
            kept.extend(taken)
            extra["inherited"] = taken

    def opened(line: dict, stem: str) -> None:
        PM.open_for(root, session, line, stem)

    # under the line's own lock: a write that fails undoes the send, so the row stays
    def superseded(line: dict, stem: str) -> None:
        SUP.add(root, tap_ids, ts_ms / 1000)
    rid = append(root, session, frm=session, to="user", body=body, label="pre-answer" if interim else "answer" if send == "answer" else None, src="send",
                 ts_ms=ts_ms, zone=zone, kept=kept, extra=extra, once=once,
                  within=opened if interim else superseded if tapped is not None else None, strict=True)
    return rid, not had


TAP_UNREAD_S = 900      # a tapped prompt the session has not read for this long counts as lost: the row is ready again
TAP_MAX_S = 3600        # and no tap holds its row longer than this


def writing(root: Path, session: str, transcript: Path | None, now: float) -> frozenset:
    """The store ids of the drafts a tap is having written afresh at `now` (epoch seconds): tapped, not superseded,
    and the turn that read the prompt has not ended: no turn_end since, and in the transcript no interrupt and no newer
    turn (an interrupted turn runs no Stop hook).
    A turn that ends with no fresh message stored (it failed, or its send was refused) puts the row back to ready, and
    the draft stands as before."""
    done = SUP.uuids(root)
    latest = {d: (t, tag) for t, drafts, _, tag in SUP.taps(root) for d in drafts}
    live = {d: got for d, got in latest.items() if d not in done and now - got[0] < TAP_MAX_S}
    if not live:
        return frozenset()
    stored = _raw(root, session, stem=write_stem(root, session))
    ends = [r["ts"] for r in stored if r.get("kind") == "turn_end" and type(r.get("ts")) is int]
    out, seen = set(), {}
    for draft, (t, tag) in live.items():
        if (t, tag) not in seen:
            read, over = _read_at(transcript, tag, t * 1000)
            seen[t, tag] = not over and not any(e >= read for e in ends) if read else now - t < TAP_UNREAD_S
        if seen[t, tag]:
            out.add(draft)
    return frozenset(out)


def _read_at(transcript: Path | None, tag: str, since_ms: int) -> tuple[int, bool]:
    """(when (epoch ms) the session read the prompt that opens with `tag`, at or after `since_ms`; whether that turn
    was interrupted or a newer one started after it), (0, False) while it has not or when the transcript cannot be
    read."""
    if transcript is None or not tag:
        return 0, False
    try:
        size = transcript.stat().st_size
        for window in (MARKS_FIRST, MARKS_MAX):
            read = 0
            for d in CT._read_window(transcript, size, window):
                if read:
                    if _ends_turn(d):
                        return read, True
                    continue
                u = CT.classify_user(d)
                if u and u["ts"] and u["ts"] >= since_ms and u["text"].lstrip().startswith(tag):
                    read = u["ts"]
            if read:
                return read, False
            if window >= size:
                break
    except OSError:
        pass
    return 0, False


def _ends_turn(d: dict) -> bool:
    """Whether the transcript line `d`, after a prompt, says that prompt's turn is over: an interrupt of it, or a user
    line that somebody sent and that starts a turn. A message taken up by a running turn is an attachment, and a hook's
    follow-up belongs to its turn: neither does."""
    if CT._from_cli(d) == "interrupt":
        return True
    if d.get("type") != "user" or not d.get("origin"):
        return False
    u = CT.classify_user(d)
    return u is not None and not u.get("cont")


def _in_scheduled_turn(raw: list[dict]) -> bool:
    """Whether a send made after the lines `raw` belongs to a scheduled turn, whose sends all show at once, as its replies do: a scheduled message reached the
    session since the last turn_end and the owner typed nothing since (another delivered message in the same turn does not change that). With no input since that
    turn_end (a turn a blocked Stop continued) the message that last started one decides (`origin_of`)."""
    start = max((i for i, r in enumerate(raw) if r.get("kind") == "turn_end"), default=-1) + 1
    got = [r for r in taken_up(raw[start:]) if r.get("from") in ("user", "other")]
    if not got:
        return origin_of(raw) == "scheduled"
    return all(r["from"] != "user" for r in got) and any(CT.is_scheduled(str(r.get("body") or "")) for r in got)


def _scheduled_line(raw: list[dict]) -> str | None:
    """The id of the scheduled message of the turn open at the end of `raw`, when a send there is a scheduled turn's
    (`_in_scheduled_turn`); else None."""
    if not _in_scheduled_turn(raw):
        return None
    return next((r["id"] for r in reversed(taken_up(raw))
                 if r.get("from") == "other" and CT.is_scheduled(str(r.get("body") or ""))), None)


def _latest_scheduled(raw: list[dict]) -> dict | None:
    return next((r for r in reversed(taken_up(raw))
                 if r.get("from") == "other" and CT.is_scheduled(str(r.get("body") or ""))), None)


BRIEFING_MAX_MS = 6 * 3600 * 1000


def _briefing_owed(raw: list[dict], now_ms: int) -> str | None:
    """The id of the latest scheduled message while it is at most BRIEFING_MAX_MS old and no send names it
    (`summary_of`), however many turns and typed lines came since; else None."""
    line = _latest_scheduled(raw)
    if line is None or now_ms - line["ts"] > BRIEFING_MAX_MS:
        return None
    if any(r.get("src") == "send" and r.get("status") == "ok" and r.get("summary_of") == line["id"] for r in raw):
        return None
    return line["id"]


def briefing_left(root: Path, session: str, transcript: Path) -> str | None:
    """Why a Stop is sent back: the owed scheduled message was to go out (`--briefing`), that send was refused (by a
    hook or by `sala chat send`) and none went out since; else None. The refusal is read from the transcript: a hook
    that denies the call leaves nothing in the store. Only this turn's refusal counts, so one refusal is sent back
    once."""
    raw = _raw(root, session, stem=write_stem(root, session))
    owed = _briefing_owed(raw, int(time.time() * 1000))
    if owed is None:
        return None
    ends = [r["ts"] for r in raw if r.get("kind") == "turn_end" and not r.get("continued")]  # the last is this Stop's
    since = max([next(r["ts"] for r in raw if r.get("id") == owed), *ends[-2:-1]])
    calls: set[str] = set()
    for d in CT._read_window(transcript, transcript.stat().st_size, MARKS_MAX):
        content = (d.get("message") or {}).get("content")
        if d.get("isSidechain") or not isinstance(content, list) or (CT._ms(d.get("timestamp")) or 0) < since:
            continue
        for b in content:
            if not isinstance(b, dict):
                continue
            command = str((b.get("input") or {}).get("command") or "")
            if b.get("type") == "tool_use" and b.get("name") == "Bash" and _BRIEFING_SEND.search(command):
                calls.add(str(b.get("id")))
            elif b.get("type") == "tool_result" and b.get("is_error") is True and b.get("tool_use_id") in calls:
                return BRIEFING_LEFT
    return None


# the send where a command starts, plain or behind an ordinary wrapper,
# so a search for its words that finds nothing is no refused send
_WRAPPER = (r"(?:(?:then|do|else|!|nohup|\w+=\S*"
            r"|env(?:[ \t]+(?:-u[ \t]*\S+|\w+=\S*))*"
            r"|timeout(?:[ \t]+(?:-[ks][ \t]*\S+|--[\w-]+(?:=\S+)?|-v))*[ \t]+\d+(?:\.\d+)?[smhd]?"
            r")[ \t]+)*")
_BRIEFING_SEND = re.compile(r"(?:^|[;&|(])[ \t]*" + _WRAPPER +
                            r"(?:\S*/)?(?:sala|salamander) chat send\b[^\n<]*--briefing\b", re.M)
BRIEFING_LEFT = ("The scheduled message is still owed to the owner: a send of it was refused and none has gone "
                 "out since. Fix what the refusal names and send it with `sala chat send --kind news --briefing`. "
                 "A lookup still running does not drop it: send it when the lookup returns.")

def _owed(raw: list[dict], returned: list[str]) -> str | None:
    """The first of the scheduled turns `returned` that has had no summary: no send stored in `raw` names it (`summary_of`).
    None for a turn he typed in."""
    start = max((i for i, r in enumerate(raw) if r.get("kind") == "turn_end"), default=-1) + 1
    if any(r.get("from") == "user" for r in taken_up(raw[start:])):
        return None
    had = {r.get("summary_of") for r in raw if r.get("src") == "send" and r.get("status") == "ok"}
    return next((i for i in returned if i not in had), None)


def _at_once(root: Path, session: str, raw: list[dict], code: str, ts_ms: int, marks: tuple[int, int]) -> bool:
    """Whether a send of queue code `code`, stored now after the lines `raw`, shows at once. It is kept on the send's line (`at_once`), so nothing written later
    takes it off the screen: a Stop hook's refusal, learned only at the next Stop, voids a reply that may have been what opened the chat. `marks` (`_turn_marks`)
    are two things the store cannot say yet: when the session read a message of his (one he typed while a turn ran is stored when he sends it), and that a Stop
    hook has sent back the reply the store holds last."""
    read, sent_back = marks
    rows = _fold(raw)
    queue = [(r["id"], r["ts"] if type(r.get("ts")) is int else 0, chat_code(r)) for r in rows if r.get("kind") == "text"]
    last = _last_reply(rows, session)
    if last is not None and chat_code(last) == "reply" and sent_back >= last["ts"]:
        queue = [q for q in queue if q[0] != last["id"]]
    if read:      # from then on the chat is open, as after an interim line
        k = len(queue)
        while k and queue[k - 1][1] > read:
            k -= 1
        queue.insert(k, ("", read, "interim"))
    return DQ.send_states([*queue, ("new", ts_ms, code)], SUP.released_at(root))["new"] == DQ.SHOWN


MARKS_FIRST, MARKS_MAX = 1 << 20, 16 << 20      # how much of a transcript's end `_turn_marks` reads: first, and at most
# The CLI's own commands, by name: a line that merely starts with a slash ("/tmp is full") is a message.
_BUILTIN_COMMANDS = ("add-dir agents allowed-tools app bashes branch btw bug checkpoint chrome clear color compact config context continue copy cost desktop diff "
                     "doctor effort exit export extra-usage fast feedback fork help hooks ide init insights install-github-app install-slack-app keybindings login "
                     "logout loop mcp memory mobile model new output-style passes permissions plan plugin pr-comments privacy-settings quit rate-limit-options rc "
                     "release-notes reload-plugins remote-control remote-env rename reset resume review rewind sandbox security-review settings skills stats status "
                     "statusline stickers tasks teleport terminal-setup theme todos upgrade usage vim voice").split()
_SLASH_COMMAND = re.compile(rf"/(?:{'|'.join(map(re.escape, _BUILTIN_COMMANDS))})(?:\s|$)")


def _is_command(d: dict, text: str) -> bool:
    """Whether the transcript line `d`, taken for a message of his, is a command to the CLI, which the store holds no line for: a `!` or slash command typed in
    the pane (a `user` line with no origin), or a slash command queued while a turn ran."""
    if d.get("type") == "user":
        return not d.get("origin")
    raw = (d.get("attachment") or {}).get("prompt")
    if isinstance(raw, str) and slashesc.is_escaped(raw):
        return False      # a message of the chat page, typed so that it is no command (slashesc.py)
    return bool(_SLASH_COMMAND.match(text))


def _turn_marks(path: Path) -> tuple[int, int]:
    """(when the session last read a message of his, when a Stop hook last sent a reply back), epoch ms, from the end of the transcript `path`; 0 for none found
    in its last MARKS_MAX bytes. A message typed while a turn ran is stamped when it was read (transcript.as_delivered)."""
    size = path.stat().st_size
    window = MARKS_FIRST
    while True:
        read = sent_back = 0
        for d in CT._read_window(path, size, window):
            u = CT.classify_user(d)
            if u is None:
                continue
            if u["text"].startswith(CT._CONTINUATION_TEXT):
                sent_back = u["ts"] or sent_back
            elif u["by"] == "human" and not _is_command(d, u["text"]) and chat_code({"from": "user", "status": "ok", "body": u["text"], "uploads": u["images"]}) == "owner":
                read = u["ts"] or read
        if read or window >= min(size, MARKS_MAX):
            return read, sent_back
        window = MARKS_MAX


def write_reply(root: Path, session: str, text: str, bg: int = 0, zone=None, ts_ms: int | None = None, status: str = "ok",
                continued: bool = False) -> str | None:
    """The session's final reply (a Stop). An empty reply writes nothing. Label and `bg` are stored as they are now. `continued`: the Stop follows a blocked one, so
    the turn began before that Stop's turn_end. The chat session's reply is a record only (`unsent`): its chat shows what `sala chat send` wrote."""
    stem = write_stem(root, session)
    chat = _is_chat(root, session, stem)
    if chat:
        _mark_sends_only(root, stem, int(time.time() * 1000) if ts_ms is None else int(ts_ms))
    if not isinstance(text, str) or not text.strip():
        return None
    to = "user"
    m = SESSIONS_ONLY.match(text)
    if m:
        to, text = "sessions", text[m.end():]
    aside = bool(m)
    label, body = CT.split_label(text)
    covered = False
    test = _test_turn(_raw(root, session, stem=stem), blocked=continued)
    if chat:
        to = "sessions"
    else:
        if to == "user" and not delivers_to_chat(turn_origin(root, session), text):
            to = "sessions"  # the sending side decides: a turn his own prompt did not start has no reply in his chat (kept in the record, off the chat)
        covered = _sent_covers(_turn_sends(_raw(root, session, stem=stem), ends=True, blocked=continued), body)
        if covered:
            to = "sessions"  # the turn already sent its message (SENDS)

    def opened(line: dict, stem: str) -> None:
        if _has_screen(root, session, stem):      # a session that has no chat screen promises the owner nothing in the chat
            PM.open_for(root, session, line, stem)
    within = opened if label == "pre-answer" and to == "user" else None      # a promise to answer in the chat opens with the reply
    return append(root, session, frm=session, to=to, body=body.strip(), label=label, bg=bg, status=status, src="hook-stop", ts_ms=ts_ms, zone=zone, within=within,
                  kept=None if test else CT.kept_ids(text),
                  extra={**({"unsent": True, **({"aside": True} if aside else {})} if chat
                            else {"covered": True} if covered else {}), **({"test": True} if test else {})})


# A turn's start, read from the LAST PROMPT EVENT before the Stop (the hook-prompt line, or a web line the terminal has claimed). "human": his own prompt. "notice": a
# background task's notice (the session's own subagent or command finished), which is no one's message to the owner. "other": a message a peer or a script delivered.
# "scheduled": a delivered message with the scheduled-turn mark, whose replies chat has always shown. None: no prompt event is on record.
OWNER_MARK = re.compile(r"\A\s*\[for [^\]\n]{1,40}\]")


def delivers_to_chat(origin: str | None, text: str) -> bool:
    """Whether a reply to a turn of this origin goes to the owner's chat (`to` "user"). His own prompt's turn: yes. A scheduled turn: yes. A peer's or script's message: only
    a reply that opens with the owner's mark (`[for <name>]`), as chat has always drawn it. A background task's notice: never, mark or not. No prompt on record: yes (nothing
    says the turn was not his)."""
    if origin in (None, "human", "scheduled"):
        return True
    if origin == "other":
        return OWNER_MARK.match(CT.unlabeled(text)) is not None
    return False


def turn_origin(root: Path, session: str) -> str | None:
    """Who started the turn a Stop closes, from the last prompt event on the session's file (see above). A web line the terminal has not claimed yet is no such event:
    the owner typed it while the turn ran, the session holds it until this turn ends, and its claim (write_input) is written after this Stop, so it does not make the
    turn his. A terminal-typed line is always his."""
    return origin_of(_raw(root, session, stem=write_stem(root, session)))


def taken_up(raw: list[dict]) -> list[dict]:
    """The text lines of `raw` less the web lines the terminal has not claimed yet (they reached no turn)."""
    claimed = {r.get("ref") for r in raw if r.get("kind") == "claim"}
    return [r for r in raw if r.get("kind") == "text" and not (r.get("from") == "user" and r.get("src") == "web" and r.get("id") not in claimed)]


def origin_of(raw: list[dict]) -> str | None:
    """`turn_origin` of the raw lines `raw`: who started the turn that is open at their end."""
    by = None
    for r in taken_up(raw):
        if r.get("from") == "other":
            body = r.get("body") if isinstance(r.get("body"), str) else ""
            by = "notice" if body.lstrip().startswith("<task-notification") else "scheduled" if CT.is_scheduled(body) else "other"
        elif r.get("from") == "user":
            by = "human"
    return by


def peer_turn(root: Path, session: str) -> bool:
    """Whether the turn a Stop closes was started by something other than the owner: a delivered message or a background task's notice."""
    return turn_origin(root, session) in ("other", "notice", "scheduled")


def write_turn_end(root: Path, session: str, bg: int = 0, zone=None, ts_ms: int | None = None, continued: bool = False) -> str | None:
    """The Stop hook's mark that the session's turn is over, written for every Stop (a reply or not, to the owner or not) after the reply's own line. `continued`:
    the Stop follows a blocked one."""
    return append(root, session, frm=session, to="user", kind="turn_end", bg=bg, src="hook-stop", ts_ms=ts_ms, zone=zone,
                  extra={"continued": True} if continued else None)


def _last_reply(rows: list[dict], session: str) -> dict | None:
    """The last reply a Stop of `session` stored, voided or not, of `rows` (`lines`' rows)."""
    return next((r for r in reversed(rows) if r["from"] == session and r["kind"] == "text" and r["to"] != session and r.get("src") == "hook-stop"), None)


def void_last(root: Path, session: str, zone=None) -> str | None:
    """A Stop that arrives with stop_hook_active true: the session's last stored reply was blocked. Appends a void line for it when it is still `ok`."""
    last = _last_reply(lines(root, session), session)
    if last is None or last["status"] != "ok" or last.get("unsent"):      # an unsent reply was never in the chat: nothing to take back
        return None
    ref = last["id"]
    return append(root, session, frm=session, to="user", kind="void", ref=ref, src="hook-stop", zone=zone, within=lambda line, stem: PM.void_for(root, session, ref))


MARK_SCAN = 4 * 1024 * 1024     # how far back from the end `turn_mark` looks for a line that says whether a turn runs


def live_path(root: Path, session: str) -> Path:
    """The live file of `session`. Raises ValueError for a bad name."""
    return _dir(root) / f"{write_stem(root, session)}.jsonl"


def turn_mark(path: Path) -> tuple[str, int] | None:
    """What the newest line that speaks of the turn says, read from the end of a live file: ("end", ts) for a turn_end line, ("input", ts) for something that reached
    the session (the owner's line, a web line, a delivered message), which starts a turn. The session's own replies, void and claim lines say nothing. None when the
    file is absent or no such line lies within MARK_SCAN of its end, and for a line still being written (it is read when it is whole). No lock is taken."""
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return None
    try:
        size = os.fstat(fd).st_size
        end, carry, step = size, b"", 2048      # the mark is nearly always in the last lines: a small first read, doubling to 64 KiB
        while end > 0 and size - end < MARK_SCAN:
            start = max(0, end - min(step, MARK_SCAN))
            step = min(step * 2, 65536)
            parts = (os.pread(fd, end - start, start) + carry).split(b"\n")
            carry = parts[0] if start > 0 else b""
            for raw in reversed(parts[1:] if start > 0 else parts):
                if b'"kind":"turn_end"' not in raw and b'"kind":"text"' not in raw:
                    continue
                d = _parse(raw)
                if d is None or not isinstance(d.get("ts"), int):
                    continue
                if d.get("kind") == "turn_end":
                    return "end", d["ts"]
                if d.get("kind") == "text" and d.get("from") in ("user", "other"):
                    return "input", d["ts"]
            end = start
    except OSError:
        return None
    finally:
        os.close(fd)
    return None


TAIL_BYTES = 512 * 1024         # how much of the live file's end a recovery looks through for a reply already stored
LATE_MS = 60_000                # a stored reply counts for a transcript reply when it was written no earlier than this before the transcript's time


def _as_stored(text: str) -> tuple[str, str | None, str]:
    """(to, label, body) as `write_reply` would store `text`."""
    to = "user"
    m = SESSIONS_ONLY.match(text)
    if m:
        to, text = "sessions", text[m.end():]
    label, body = CT.split_label(text)
    return to, label, body.strip()


def _stored_tail(fd: int) -> list[dict]:
    """The parsed lines of the last TAIL_BYTES of an open store file (a cut first line is dropped)."""
    size = os.fstat(fd).st_size
    start = max(0, size - TAIL_BYTES)
    parts = os.pread(fd, size - start, start).split(b"\n")
    out = []
    for raw in parts[1:] if start > 0 else parts:
        d = _parse(raw) if raw.strip() else None
        if d is not None:
            out.append(d)
    return out


def _own_names(root: Path, session: str) -> frozenset[str]:
    """The names a line of this session's file may carry in `from`: its name and the old names only it ever had (the lines a move brought under its id keep them)."""
    row = _writer_row(root, session)
    if row is None or not row.get("id"):
        return frozenset([session])
    names = {session}
    for st in _sources(root, row):
        names |= {a for a in (row.get("aliases") or []) if isinstance(a, str) and _safe_stem(a) == st}
    return frozenset(names)


def _holds(rows: list[dict], session, body: str, ts_ms: int) -> bool:
    """True when one of `rows` is a reply of `session` (a name, or a set of the names it had) with these words (any status: a refused reply counts as stored) written not before the transcript's `ts_ms`.
    A sent line (`src` "send") is not a stored copy of any reply."""
    want = _norm(CT.strip_markers(body))
    names = {session} if isinstance(session, str) else session
    for d in rows:
        if d.get("from") in names and d.get("kind", "text") == "text" and d.get("src") != "send" and isinstance(d.get("body"), str) and _norm(CT.strip_markers(d["body"])) == want \
                and isinstance(d.get("ts"), int) and d["ts"] >= ts_ms - LATE_MS:
            return True
    return False


def has_reply(root: Path, session: str, text: str, ts_ms: int) -> bool:
    """Whether the store's end already holds the reply `text` that the transcript timed at `ts_ms` (read without the lock; `append_recovered` asks again under it)."""
    _, _, body = _as_stored(text)
    try:
        fd = os.open(_dir(root) / f"{write_stem(root, session)}.jsonl", os.O_RDONLY)      # the writer's file (under the id once adopted); `_holds` still asks for from == session, the name
    except FileNotFoundError:
        return False
    try:
        return _holds(_stored_tail(fd), _own_names(root, session), body, ts_ms)
    finally:
        os.close(fd)


def append_recovered(root: Path, session: str, text: str, ts_ms: int, zone=None) -> str | None:
    """The reconcile job's write (chatreconcile.py): the last reply of a session that died before its Stop hook ran, read from its transcript. Under the session's lock
    it asks the end of the file once more and writes nothing when the hook's line (or an earlier recovery) is there, so a hook write that landed after the caller's own
    look is never doubled. The line is a reply as `write_reply` makes it, with `src` "reconcile" and `recovered` true, timed as the transcript timed it. Returns its id,
    None when nothing was written."""
    if not isinstance(text, str) or not text.strip():
        return None
    to, label, body = _as_stored(text)
    since = sends_only_since(root, session)
    unsent = withheld(since, ts_ms)      # an older one, or one of a span written the old way, may have been on the screen already
    d = _dir(root)
    stem, left = _prepare(root, session)
    d.mkdir(parents=True, exist_ok=True)
    lock = os.open(d / f"{stem}.lock", os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        fd = os.open(d / f"{stem}.jsonl", os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            tail = _stored_tail(fd)
            if _holds(tail, _own_names(root, session), body, ts_ms):
                return None
            # a newer turn's send covers no older reply; a mark or unmark counts whenever it was written
            before = [r for r in tail if (r.get("ts") or 0) <= ts_ms or r.get("kind") == "test"]
            covered = not unsent and _sent_covers(_turn_sends(before, ends=True), body)
            if covered or unsent:
                to = "sessions"
            seq = _next_seq(d, fd, left)
            line = {"v": 1, "id": f"r:{session}:{seq}", "seq": seq, "from": session, "to": to, "kind": "text", "status": "ok", "label": label, "bg": 0,
                    "body": body[:CT.TEXT_MAX], "ts": int(ts_ms), "day": RC.day_of(int(ts_ms), zone), "src": "reconcile", "recovered": True,
                    **({"covered": True} if covered else {}), **({"test": True} if _test_turn(before) else {}),
                    **({"unsent": True, **({"aside": True} if SESSIONS_ONLY.match(text) else {})} if unsent else {})}
            size = os.fstat(fd).st_size
            glue = b"\n" if size and os.pread(fd, 1, size - 1) != b"\n" else b""
            os.write(fd, glue + (json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
        finally:
            os.close(fd)
        try:
            _roll_if_due(root, d, stem, session, int(time.time() * 1000))
        except Exception as e:      # noqa: BLE001 - the line is written; a roll that failed is tried again at the next write
            log.warning("chat store: roll failed: %s", type(e).__name__)
        return line["id"]
    finally:
        os.close(lock)


def looks_delivered(text: str) -> bool:
    t = CK.unstamp(text).lstrip()
    return t.startswith(DELIVERED) or t.find("<!-- sala -->", 0, 200) >= 0 or (t.startswith("from: ") and ENVELOPE.match(t) is not None)


def _norm(text: str) -> str:
    return " ".join(CK.unstamp(text or "").split())


def _claim_words(text: str) -> str:
    """`text` as the claim match compares it: `_norm`, with Claude Code's paste tags, the characters a terminal draws as nothing and NFC differences out
    too (modbox.normalize)."""
    kept = "".join(c for c in TR.PASTED_RE.sub("", text or "") if c in "\n\t\r" or unicodedata.category(c) not in ("Cc", "Cf"))
    return _norm(unicodedata.normalize("NFC", kept))


def _digest(words: str) -> str:
    return hashlib.sha256(words.encode("utf-8", "surrogatepass")).hexdigest()


CHIP = re.compile(r"\[Image #\d+\](?=\s|\Z)")


def _carries(prompt: str, web: dict) -> bool:
    """The terminal's prompt is this web line: the same words, or (a message with uploads) one leading token per upload, in order, then the same words. The
    typed line is the paths, a space, the text (sendcore); the pane turns an image's path into an "[Image #N]" chip, so an image's token is its path or a chip, a
    file's its path. A path is taken whole, spaces in it included (it is matched as the upload's own text, never split on a space). A message with no text is its
    tokens alone. Never a bare suffix: a short message must not claim a longer prompt that happens to end with it. Unsure is no match (a duplicate line, never
    a lost message). `prompt` is `_claim_words`' output. A body cut in the store is matched by the line's `digest`, never by its cut words."""
    body, digest = _claim_words(web.get("body")), web.get("digest")
    ups = [{**u, "path": _claim_words(u["path"])} for u in _uploads_of(web)]
    if not body and not ups:
        return False

    def same(words: str | None) -> bool:
        return words is not None and (_digest(words) == digest if digest else words == body)

    if body and same(prompt):
        return True
    return bool(ups) and same(after_uploads(prompt, ups))


def _uploads_of(web: dict) -> list[dict]:
    return [u for u in web.get("uploads") or [] if isinstance(u, dict) and isinstance(u.get("path"), str)]


def after_uploads(prompt: str, ups: list[dict]) -> str | None:
    """What is left of `prompt` once one leading token per upload (in order) is taken off: a path (whole, spaces in it included) or, for an image, an
    "[Image #N]" chip. None when the prompt does not open with them all. The rest has its leading space off and is otherwise as given."""
    rest = prompt
    for u in ups:
        path = _norm(u["path"])
        if path and rest.startswith(path) and (len(rest) == len(path) or rest[len(path)].isspace()):
            rest = rest[len(path):].lstrip()
        elif u.get("image") and (m := CHIP.match(rest)):
            rest = rest[m.end():].lstrip()
        else:
            return None
    return rest


def write_input(root: Path, session: str, text: str, src: str, zone=None, ts_ms: int | None = None,
                uploads: list | None = None, noted=None, test: bool = False) -> str | None:
    """What reached `session` as a prompt. `src` "web": typed in the web chat. `src` "hook-prompt": the UserPromptSubmit payload's prompt, which also fires for a
    message that was delivered (the payload carries no origin): a text that looks delivered is stored as from "other"; a typed one that is a web message arriving
    puts in only a claim; any other is the terminal's own input, the words of a voided (cancelled) web line included. A web line arrives only when the prompt
    carries its words (`_carries`). The number in the stamp that ends the prompt (`CK.ref_of`) chooses among lines with the same words: the line it names is
    claimed at any age, again while its turn has not ended (a take-back types the messages that stay once more), and after that turn the prompt is one of its own.
    With no number (a client nobody knows, a slash command, files with no words), or one that names no line with these words, the newest unclaimed web line of the
    last hours that carries them is claimed. `uploads`: (path, is_image) of a web
    message's files, kept on its line so the terminal's copy, which opens with them, can be told from a different prompt that ends in the same words. A web message with files and
    no text is stored too (an empty body), so one upload message is one line. `noted`: `append`'s, for a web line.
    `test`: a web line a test sent."""
    if not isinstance(text, str) or not (text.strip() or (src == "web" and uploads)):
        return None
    ts_ms = int(time.time() * 1000) if ts_ms is None else int(ts_ms)
    if src == "web":
        body = CK.unstamp(text).strip()
        cut: dict = {"digest": _digest(_claim_words(body))} if len(body) > CT.TEXT_MAX else {}
        if test:
            cut["test"] = True
        return append(root, session, frm="user", to=session, body=body, src="web", ts_ms=ts_ms, zone=zone, uploads=uploads, noted=noted, extra=cut)
    text = slashesc.unescape(text)      # the prompt hook's payload is the prompt as typed into the pane
    if looks_delivered(text):
        return append(root, session, frm="other", to=session, body=CK.unstamp(text).strip(), src=src, ts_ms=ts_ms, zone=zone)
    raw = _raw(root, session, stem=adopted_stem(root, session))
    claimed = {r["ref"] for r in raw if r.get("kind") == "claim"}
    over = max((i for i, r in enumerate(raw) if r.get("kind") == "turn_end"), default=-1)
    done = {r["ref"] for r in raw[:over + 1] if r.get("kind") == "claim"}      # claimed in a turn that has ended
    number, want = CK.ref_of(TR.PASTED_RE.sub("", text)), _claim_words(text)      # a paste arrives inside tags, the stamp inside them too
    web = [r for r in reversed(lines(root, session)) if r["src"] == "web" and r["from"] == "user" and r["status"] == "ok"]
    named = next((r for r in web if number is not None and r.get("seq") == number and _carries(want, r)), None)
    if named:
        hit = None if named["id"] in done else named
    else:
        hit = next((r for r in web if r["id"] not in claimed and ts_ms - r["ts"] <= JOIN_MS and _carries(want, r)), None)
    if hit:
        return append(root, session, frm="user", to=session, kind="claim", ref=hit["id"], src=src, ts_ms=ts_ms, zone=zone)
    return append(root, session, frm="user", to=session, body=CK.unstamp(text).strip(), src=src, ts_ms=ts_ms, zone=zone)


# ── the reader ──────────────────────────────────────────────────────────────────────────────────────────────

def _gz_lines(path: Path) -> list[bytes]:
    """The lines of one rolled file; what a damaged or cut-short file still yields is kept, the rest is skipped."""
    buf = b""
    try:
        with gzip.open(path, "rb") as g:
            while chunk := g.read(1 << 20):
                buf += chunk
    except (OSError, EOFError, ValueError, zlib.error):
        pass
    return buf.split(b"\n")


def _raw(root: Path, session: str, archive: bool = False, stem: str | None = None) -> list[dict]:
    """The lines of `session`'s file as read. `stem`: the file to read (`write_stem`'s); None: the session's name file."""
    d, stem = _dir(root), stem or _stem(session)
    parts: list[bytes] = []
    gz: dict[Path, tuple[int, list[bytes]]] = {}      # archive path -> (last seq, its lines)
    if archive:
        for last, _, p in _archives(d, stem):
            gz[p] = (last, _gz_lines(p))
    try:
        live = (d / f"{stem}.jsonl").read_bytes().split(b"\n")
    except FileNotFoundError:
        live = []
    if archive:
        # No lock is taken, so a roll can finish between the first listing and the live read: the live file is then the new window and the gz that holds what
        # rolled out of it is not in the first listing. List again after the live read and take any gz that is new (the seq dedupe below drops a repeat).
        for last, _, p in _archives(d, stem):
            if p not in gz:
                gz[p] = (last, _gz_lines(p))
        for _, lns in sorted(gz.values(), key=lambda v: v[0]):
            parts += lns
    parts += live
    out, seen = [], set()
    for raw in parts:
        if raw.strip() and (r := _parse(raw)) is not None and isinstance(r.get("id"), str):
            # A line with no seq is never deduped (a control line or a line from before numbering has none; each is kept as read).
            if archive and isinstance(r.get("seq"), int):      # a roll that died halfway leaves a line in the gz and the live file
                if r["seq"] in seen:
                    continue
                seen.add(r["seq"])
            out.append(r)
    return out


def lines(root: Path, session: str, archive: bool = False) -> list[dict]:
    """The lines of `session` in order, control lines folded in (see the module docstring). An absent file, a bad line: skipped, never raised. The live window
    only; `archive` adds the rolled gz files before it."""
    stem = write_stem(root, session)
    return _fold(_raw(root, session, archive, stem=stem), unsent_stands(root, session, stem))


def _fold(raw: list[dict], unsent: bool | None = None) -> list[dict]:
    """`lines`' control-line folding on the rows `_raw` read: a void line refuses the line it names, a claim line is dropped, the defaults are set."""
    raw = as_read(raw, enabled() if unsent is None else unsent)
    voided = {d.get("ref") for d in raw if d.get("kind") == "void"}
    tests = marked_ids(raw)
    out = []
    for d in raw:
        if d.get("kind") in ("void", "claim", "turn_end", "test"):
            continue
        d = dict(d)
        d.setdefault("status", "ok")
        d.setdefault("src", "")
        d.setdefault("body", "")
        d.setdefault("from", "")
        d.setdefault("to", "")
        if d["id"] in voided:
            d["status"] = "refused"
        if d["id"] in tests:
            d["test"] = True
        else:
            d.pop("test", None)
        if d["from"] == "user" and d["src"] == "hook-prompt" and d.get("kind") == "text" and isinstance(d["body"], str) and looks_delivered(d["body"]):
            d["from"] = "other"      # stored as the owner's before the rules knew it; the file is append-only, so only what is read changes
        out.append(d)
    return out


def unsent_stands(root: Path, session: str, stem: str | None = None) -> bool:
    """Whether the send-only rule still holds for the `unsent` replies filed for `session`: the store is on and it is the configured chat session."""
    return enabled() and _is_chat(root, session, stem or write_stem(root, session))


def as_read(raw: list[dict], unsent: bool) -> list[dict]:
    """`raw` as a reader takes it. With the store off, or for a session that is not the chat session any more, the `unsent` replies are not there, so they are
    read from the transcript as any session's are (`unsent`: unsent_stands)."""
    return raw if unsent else [r for r in raw if not r.get("unsent")]


def chat_code(r: dict) -> str:
    """What the stored line `r` (as `lines` gives it) is to the send queue (deliveryqueue.send_states)."""
    body = r.get("body") if isinstance(r.get("body"), str) else ""
    if r.get("status") != "ok" or r.get("test"):
        return ""      # a test's line, or a voided line: a refused reply, or a web message that never went in
    if r.get("from") == "user":
        text = CK.unstamp(body).strip()
        typed_for_him = r.get("src") != "web" and (text.startswith(CT._CONTINUATION_TEXT) or "<task-notification" in text)
        return "owner" if (text or r.get("uploads")) and not (typed_for_him or CT._SALA_MARK_AT_START.match(text) or CT.is_click(text)) else ""
    if r.get("from") == "other" or r.get("to") != "user" or not body.strip():
        return ""
    interim = r.get("label") == "pre-answer"
    if r.get("src") == "send":
        return ("now" if r.get("send") == "urgent" or r.get("soon") or r.get("at_once") else "send") + ("-interim" if interim else "")
    return "interim" if interim else "reply"


def send_states(rows: list[dict], released: dict) -> dict[str, str]:
    """{id: deliveryqueue.SHOWN, WAITING, WITHDRAWN or FOLDED} of the sends in `rows` (`lines`' rows); empty, and nothing is read, when there is none."""
    return DQ.fold(_queue_states(rows, released), declared(rows, "folds"))


def _queue_states(rows: list[dict], released: dict) -> dict[str, str]:
    """send_states by the queue alone: a folded send has the state it would have had."""
    if not any(r.get("src") == "send" for r in rows):
        return {}
    return DQ.send_states(((r["id"], r["ts"] if type(r.get("ts")) is int else 0, chat_code(r)) for r in rows if r.get("kind") == "text"), released)


def changed_sends(rows: list[dict], released: dict) -> dict[str, dict]:
    """{id of a replaced send: {"by": the id of the send in its place (deliveryqueue.successors), "at": that one's time in ms, "folded": replaced while unread,
    "waiting": the new one waits on its "answer ready" row, "drawn": the chat draws the old one (it showed before, or the new one shows)}}."""
    if not any(r.get("replaces") for r in rows):
        return {}
    queue = _queue_states(rows, released)
    states = DQ.fold(queue, declared(rows, "folds"))
    at = {r["id"]: r.get("ts") for r in rows}
    return {old: {"by": new, "at": at[new], "folded": states[old] == DQ.FOLDED, "waiting": states[new] == DQ.WAITING,
                  "drawn": DQ.SHOWN in (queue[old], states[new])}
            for old, new in DQ.successors(queue, declared(rows, "replaces")).items() if old in queue and new in queue}


def read(root: Path, session: str, archive: bool = False) -> list[dict]:
    """`lines`, for a caller outside this module: refuses a root that is not sala's state dir, as the ledger's `rows` does."""
    _check_root(root)
    return lines(root, session, archive)


def _screen_messages(root: Path, session: str, *, sess, projects_dir: Path, owner: str, host: str = "") -> list[dict]:
    """The messages the screen draws for `session`, in order. Read only. It follows the route behind GET /api/chat/thread: the store's lines and the transcript's
    mid-turn lines (chatview.answer) by default, the old path (chatthread.answer) when SALA_CHAT_FROM selects it."""
    from . import chatthread as T      # imported here: the writers need none of the web app
    from . import chatview as V
    if V.from_transcript():
        page = T.answer(name=session, sess=sess, projects_dir=Path(projects_dir), owner=owner, n=100000, before=None, around=None, after=None, host=host, cache={},
                        rest=False, state_dir=Path(root))
    else:
        page = V.answer(name=session, sess=sess, projects_dir=Path(projects_dir), owner=owner, n=100000, before=None, after=None, host=host, cache={},
                        rest=False, state_dir=Path(root))
    return page["messages"]


def _words(m: dict) -> tuple[str, str]:
    return (m["role"], "\n".join(b.get("text", "") for b in m["blocks"] if b.get("kind") != "image"))


def drawn_by_screen(root: Path, session: str, *, sess, projects_dir: Path, owner: str, host: str = "") -> list[tuple[str, str]]:
    """What the screen draws for `session`: (role, text) in order (`_screen_messages`)."""
    return [_words(m) for m in _screen_messages(root, session, sess=sess, projects_dir=projects_dir, owner=owner, host=host)]


def _same(drawn: str, stored: str) -> bool:
    a, b = _norm(drawn), _norm(stored)
    return bool(a) and bool(b) and (a == b or a in b or b in a)


def compare(root: Path, session: str, *, sess, projects_dir: Path, owner: str, host: str = "") -> list[dict]:
    """Per store line: {"id", "from", "to", "status", "label", "drawn", "flag", "why"}. `drawn`: the screen path draws it (each drawn message answers one line, in
    order). `flag`: a line the screen should show and does not: a reply or the owner's input with status ok that is not drawn. Never flagged: a refused line
    (never drawn, never filled in), a sessions-only reply, a delivered message, a void reply of a turn the owner did not start (the screen leaves those out by design)."""
    _check_root(root)
    msgs = _screen_messages(root, session, sess=sess, projects_dir=projects_dir, owner=owner, host=host)
    screen = [_words(m) for m in msgs]
    used = [False] * len(screen)
    at = {m.get("uuid"): i for i, m in enumerate(msgs)}      # the screen draws a store line under its own id: that message answers that line, whatever other line has the same words
    for r in lines(root, session):
        if r["kind"] == "text" and r["id"] in at:
            used[at[r["id"]]] = True
    from . import chatview as V
    mark = CT._mark_re(owner)
    void = V.void_ids(lines(root, session))      # the replies the screen hides on purpose: chatview's own rule
    out = []
    for r in lines(root, session):
        role = "user" if r["from"] == "user" else "assistant"
        text = r["body"]
        if role == "assistant":
            text = CT.shown_text(text, mark) or re.sub(r"\A\s*\[for [^\]\n]*\]\s*", "", text)
        else:      # the owner's words as the screen draws them: without Claude Code's pasted_content wrapper and any system-reminder block
            text = TR.PASTED_RE.sub("", TR.REMINDER_RE.sub("", text)).strip()
        hit = at.get(r["id"]) if r["kind"] == "text" else None
        if hit is None and r["kind"] == "text" and r.get("src") != "send" and r["status"] == "ok" and r["from"] != "other" and r["to"] != "sessions" and r["id"] not in void:      # a line the screen leaves out never takes a message
            hit = next((i for i, (ro, tx) in enumerate(screen) if not used[i] and ro == role and _same(tx, text)), None)
            if hit is not None:
                used[hit] = True
            elif role == "user" and r["status"] == "ok":      # the same input stored twice (the typed words, then the hook's line with its chip): the screen draws it once
                hit = next((i for i, (ro, tx) in enumerate(screen) if ro == "user" and abs(V._stamp_ms(msgs[i]) - r["ts"]) <= V.DUP_MS and _same(tx, text)), None)
        should = not r.get("test")
        should = should and r["status"] == "ok" and r["kind"] == "text" and r["from"] != "other" and r["to"] != "sessions" and r["id"] not in void and bool(_norm(text))      # a message of files only has no words to find
        why = "drawn" if hit is not None else "refused: never drawn" if r["status"] != "ok" else "delivered message: not drawn by design" if r["from"] == "other" \
            else "void reply of a delivered message's turn: not drawn by design" if r["id"] in void \
            else "sessions only" if r["to"] == "sessions" else "not drawn by the screen path"
        out.append({"id": r["id"], "from": r["from"], "to": r["to"], "status": r["status"], "label": r.get("label"), "drawn": hit is not None,
                    "flag": should and hit is None, "why": why})
    return out


# ── the staged check: adopt on a copy of the state dir, counts only ─────────────────────────────────────────

def _inventory(d: Path, stems: list[str]) -> tuple[int, frozenset[str]]:
    """(how many distinct lines, their keys) in the live and rolled files of `stems`: what a session's record holds, whatever it is filed under."""
    keys: set[str] = set()
    for st in stems:
        chunks = []
        try:
            chunks.append((d / f"{st}.jsonl").read_bytes())
        except OSError:
            pass
        chunks += [b"\n".join(_gz_lines(p)) for _, _, p in _archives(d, st)]
        keys |= {k for c in chunks for k, _, _ in _items(c)}
    return len(keys), frozenset(keys)


def _live_state_dirs() -> list[Path]:
    out = [Path.home() / ".local" / "state" / "salamander"]
    for var in ("SALA_STATE_DIR",):
        if os.environ.get(var):
            out.append(Path(os.environ[var]))
    try:
        out.append(CFG.Settings().sala_state_dir)
    except Exception:      # noqa: BLE001 - the settings are one more way to name the live dir; the others still refuse
        pass
    return out


def adopt_check(copy: Path) -> tuple[dict[str, int], int]:
    """Run `adopt_all` on `copy` (a copy of sala's state dir that the caller names) and compare, for every session that had files to move, the line count and the set of
    line ids before and after. Returns (counts, exit code). Refuses the live state dir, a path inside or around it, and a folder that holds no store. Counts only."""
    copy = Path(copy)
    real = copy.resolve()
    for live in _live_state_dirs():
        try:
            lv = live.resolve()
        except OSError:
            continue
        if real == lv or lv in real.parents or real in lv.parents or (lv.exists() and real.exists() and os.path.samefile(real, lv)):
            raise ValueError("this is the live state dir (or holds or sits in it); name a copy")
    d = _dir(real)
    if not (real / RC.DIR_NAME).is_dir() or not d.is_dir():
        raise ValueError(f"no {RC.DIR_NAME}/{DIR_NAME} folder in the copy")
    rows = _registry_rows(real)
    before = {}
    for r in rows:
        srcs = [s for s in _sources(real, r) if _holds_in(_listing(d), s)]
        if srcs:
            own = _safe_stem(r["id"])
            before[r["id"]] = _inventory(d, [*srcs, own])
    counts = adopt_all(real)
    mismatches = 0
    for r in rows:
        if r["id"] in before:
            mismatches += _inventory(d, [_safe_stem(r["id"])]) != before[r["id"]]
    counts = {"sessions": len(rows), **counts, "mismatches": mismatches}
    return counts, 1 if mismatches else 0


# ── command line: python -m sala_web.chatstore tail|compare --root STATE_DIR --session NAME, adopt-check COPY, and adopt-all --root STATE_DIR [--dry-run] ──

def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys
    p = argparse.ArgumentParser(prog="python -m sala_web.chatstore", description="Read the chat store (read only), or check the move to ids on a copy.")
    sub = p.add_subparsers(dest="cmd", required=True)
    ac = sub.add_parser("adopt-check", help="move every session's store files under its id in a COPY of the state dir, and compare line counts and ids before and after (counts only)")
    ac.add_argument("copy", help="a copy of sala's state dir (never the live one)")
    aa = sub.add_parser("adopt-all", help="move every store file kept under a name to its session's registry id, once (counts only)")
    aa.add_argument("--root", required=True, help="sala's state dir")
    aa.add_argument("--dry-run", action="store_true", help="change nothing; count what would move")
    for name in ("tail", "compare"):
        s = sub.add_parser(name)
        s.add_argument("--root", required=True, help="sala's state dir")
        s.add_argument("--session", required=True)
        if name == "compare":
            s.add_argument("--projects-dir", required=True, help="the folder of the session transcripts (~/.claude/projects)")
            s.add_argument("--cwd", required=True, help="the session's working directory")
            s.add_argument("--session-id", required=True, help="the session's id (its transcript's name)")
            s.add_argument("--owner", required=True)
    a = p.parse_args(argv)
    try:
        if a.cmd == "adopt-check":
            counts, rc = adopt_check(Path(a.copy))
            print(" ".join(f"{k}={v}" for k, v in counts.items()))
            return rc
        if a.cmd == "adopt-all":
            _check_root(Path(a.root))
            counts = sweep(Path(a.root), dry_run=a.dry_run)
            print(" ".join(f"{k}={v}" for k, v in counts.items()))
            return 1 if counts["ids_lost"] or counts["errors"] else 0
        if a.cmd == "tail":
            for r in read(Path(a.root), a.session):
                print(json.dumps(r, ensure_ascii=False))
            return 0
        from .sessions import Session      # the real record, so the strip's facts (which read its process and sleep marker) work as they do in the web app
        sess = Session(pid=0, session_id=a.session_id, name=a.session, cwd=a.cwd, status="idle", tmux="")
        rows = compare(Path(a.root), a.session, sess=sess, projects_dir=Path(a.projects_dir), owner=a.owner)
    except (ValueError, OSError) as e:
        print(f"chatstore: {e}", file=sys.stderr)
        return 2
    for r in rows:
        print(f"{r['id']}\t{r['from']}->{r['to']}\t{r['status']}\t{'drawn' if r['drawn'] else 'NOT DRAWN'}\t{'FLAG' if r['flag'] else '-'}\t{r['why']}")
    return 1 if any(r["flag"] for r in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
