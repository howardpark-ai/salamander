"""How many replies each front agent (and each session with no agent role) has written since the owner last opened it (the sidebar's orange count; it replaced
the "New" chip).

The read state lives on the server, in `state_dir/read-state.json` (`$XDG_STATE_HOME/sala-web/read-state.json`), so the phone
and the desktop agree: `{"version": 1, "sessions": {"<key>": {"read": <epoch ms>, "seen": <epoch ms>}}}`. The key is the session's permanent registry id (it outlives a rename), else
its name (a session with no registry row, or a name the registry cannot tell apart). A row an older server wrote under the name, or under an old name of the
session (one only that session ever had: chatstore._writer_row, the rule the chat store files by), folds into the id row the first time the file is written:
the later "read" and the later "seen" win, the `store` flag is kept, and the id row and the removal of the name rows go out in one atomic file replace, so a
crash loses nothing. Writes are under a lock on the folder and merge what is on disk, so two servers lose no row.
"read" is the time of the latest reply the owner has opened that session on or after; "seen" is the last time the session was
listed (entries not seen for SEEN_KEEP_DAYS are dropped, so the file does not grow with every session that ever lived).

`annotate` sets two fields on every session: `unread_count`, the number of replies with a timestamp after "read", and
`unread`, which is `unread_count > 0`. A reply is the text of a turn that ended (transcript._ends_turn: a main-thread
assistant line with text that is not followed by a tool call; narration between tool calls is not one). Only a front
agent (stackshot's role `front`) and a session with a project and no role at all (the owner's own, made with `sala spawn --role none`) have a count; a background agent, a Slack agent (`surface` "slack": the owner reads it in Slack,
so it has no read-marker row either), a quick session and a session with no project have 0.
A turn still running does not count yet: while the session is not `idle` (busy, or waiting for an answer) only a line that
says it ended its turn counts, so the text being written at this moment is left out, and the replies of turns that already
ended stay counted. A session with no entry yet is on first sight: its entry is made at the latest reply's time, so
nothing is unread on the first list after a deploy, and only a reply after that is.

The CHAT SESSION (SALA_CHAT_SESSION) is the one exception. Its count is read from the chat store (chatstore.py), not the transcript: the replies the session wrote
the owner would see (a store line from the session, status ok, of a turn the owner typed or a scheduled one, or opening with his `[for <owner>]` mark: the Keeper's rule, so a peer's plain reply adds nothing) after the marker (a marker the transcript made is moved up once, over STORE_GRACE_MS, to the store reply that stands for it: `_adopt`);
counted in chatunread.py: store_count_since; SALA_CHAT_FROM=transcript keeps the rule below, with the transcript's tail and the Keeper, less the replies of turns from the switch to sent lines on,
which the screen does not draw: chatstore.sends_only_since).
The rule below is that older one: Its page shows every reply the session writes, whatever started the turn (chatthread.py), so for that
session alone `unread_count` counts, and "read" moves to, the replies the owner would see (chatunread.py: the same Keeper the page runs, the same owner name), a reply
of a turn another session, the board, sala, a task notice or a hook started included. Every other session keeps the plain rule above.

The count is read from the transcript's tail (transcript.count_replies_since; the chat session's: chatunread.count_since) and capped at COUNT_MAX = transcript.REPLY_COUNT_MAX
(10): the scan stops there, so `10` means "10 or more" and the page shows 9+ for anything above 9. A session so far behind that
10 replies lie past the scan's byte limit (16 MB of tail) shows fewer; 9+ is a floor, never an exact number. The chat session's scan that had to widen
past the first window (its marker lags behind hidden turns) is reused for 15 s (chatunread.CHAT_TTL) even when the file changed, so its count is at most
15 s stale and a poll storm costs one wide scan per 15 s; a scan inside the first window is exact on every poll.

Opening a session in the UI posts POST /api/read, which moves "read" up to the session's latest reply (never down; the chat session's: its latest reply the owner would see). The server
computes the time itself from the transcript, so a page cannot mark a reply it has not been shown by sending a time. For a Slack
agent the endpoint answers `moved: false` and writes nothing, so the page's post on opening one is harmless (it ignores the body).
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import logging
import os
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from . import chatcausal as CC
from . import chatstore as CS
from . import chatunread as CU
from . import config as CFG
from . import sessionref as SR
from . import transcript as TR

log = logging.getLogger("sala.unread")
FILE_NAME = "read-state.json"
FORMAT_VERSION = 1
MISS_RECHECK_S = 30       # a session whose transcript was not found is looked for again after this long
PATH_CACHE_MAX = 500
COUNT_MAX = TR.REPLY_COUNT_MAX   # the most replies counted for one session: 10 = "10 or more"
STORE_GRACE_MS = 120 * 1000   # a marker made from the transcript's time: a store reply this soon after it is that reply (the Stop hook writes it a moment later)
SEEN_KEEP_DAYS = 30
SEEN_REFRESH_MS = 24 * 3600 * 1000   # "seen" is rewritten at most once a day per session: a poll does not write the file


def _write(path: Path, data: dict) -> None:
    """Temp file in the same directory, fsync, rename over the old file: a reader sees the old state or the new, never half."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".read-state-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def counts_unread(s: dict) -> bool:
    """Whether a session of group_sessions()'s result has an unread count: a front agent, and a session the owner works with that has a project and no role
    (one made with `sala spawn --role none`: it is on no agents map, and shows as a front agent does). Not a background agent, a Slack agent, a quick (side)
    session, or a session with no project."""
    if s.get("surface") == "slack":
        return False
    role = s.get("role")
    return role == "front" or (not role and bool(s.get("project")) and not s.get("side"))


class ReadState:
    """The per-session read markers (see the module docstring); safe to call from several threads."""

    def __init__(self, path: Path, projects_dir: Path, chat=None, owner=None, store_root: Path | None = None):
        """`chat` and `owner` return the chat session's name (SALA_CHAT_SESSION, "" = none) and its owner's name; read on each use, as the page reads them.
        `store_root` is sala's state dir, the folder that holds the chat store: with it the chat session is counted from the store (see the module docstring)."""
        self.path = path
        self.projects_dir = projects_dir
        self.store_root = store_root
        self._chat = chat or CFG.chat_session
        self._owner = owner or CFG.owner_name
        self.replies = TR.ReplyCache()
        # the chat session counts only the replies its owner would see (chatunread.py), so its replies are read through the chat view's rule
        # a widened scan is kept CU.CHAT_TTL seconds (at most that stale) and the owner name is in the key; `now` is the TTL clock (tests replace it)
        self.chat_now = time.monotonic
        self.chat_replies = TR.ReplyCache(latest=self._chat_latest, count=self._chat_count, salt=lambda: (self._owner(), "causal", self._cut()), ttl=CU.CHAT_TTL,
                                          now=lambda: self.chat_now())
        self._paths: dict[tuple[str, str], tuple[Path | None, float]] = {}
        self._lock = threading.Lock()
        self._sessions: dict[str, dict] | None = None   # loaded on first use
        self._folds: dict[str, str] = {}   # a name a row was seen under -> the id its row folds into (applied again at each write)
        self._opened: dict[str, int] = {}  # the row's key -> the latest reply's time when the owner last opened the session (opened_upto)

    def _cut(self) -> int | None:
        """The epoch ms from which the chat screen draws none of the chat session's own words (chatstore.sends_only_since), None before its switch."""
        return CS.sends_only_since(self.store_root, self._chat())

    def _chat_latest(self, path: Path):
        stats: dict = {}
        return CU.latest(path, self._owner(), stats, CC.draw(path, self._owner()), self._cut()), bool(stats.get("widened"))

    def _chat_count(self, path: Path, since: int, strict: bool):
        stats: dict = {}
        return CU.count_since(path, self._owner(), since, strict, stats=stats, draw=CC.draw(path, self._owner()), cut=self._cut()), bool(stats.get("widened"))

    @staticmethod
    def _parse(path: Path) -> dict[str, dict]:
        out: dict[str, dict] = {}
        try:
            saved = json.loads(path.read_text())
            rows = saved.get("sessions") if isinstance(saved, dict) else None
            for name, e in (rows.items() if isinstance(rows, dict) else ()):
                if isinstance(name, str) and isinstance(e, dict) and isinstance(e.get("read"), (int, float)) \
                        and not isinstance(e.get("read"), bool):
                    seen = e.get("seen")
                    out[name] = {"read": int(e["read"]), "seen": int(seen) if isinstance(seen, (int, float)) else 0, **({"store": True} if e.get("store") is True else {})}
        except (OSError, ValueError):
            pass   # no file yet, or an unreadable one: every session is on first sight again (read, never a flood of chips)
        return out

    def _load(self) -> dict[str, dict]:
        if self._sessions is None:
            self._sessions = self._parse(self.path)
        return self._sessions

    def _ident(self, name: str, agent_id: str | None) -> tuple[str, list[str]]:
        """(the key of the session's row, the names whose rows fold into it). The key is the registry id: `agent_id` when the caller knows it, else the id of the row
        that `chatstore._writer_row` files `name` under (the row that holds the name now, or the one live row that is the only one to have had it); with no id, the
        name and nothing to fold. The names are `name` and each old name of that row that `_writer_row` also gives to it."""
        row = CS._writer_row(self.store_root, name) if self.store_root else None
        aid = agent_id or (row.get("id") if row else None)
        if not aid:
            return name, []
        names = [name]
        if self.store_root:
            owner = next((r for r in CS._registry_rows(self.store_root) if r.get("id") == aid), None)
            for a in (owner.get("aliases") or []) if owner else ():
                w = CS._writer_row(self.store_root, a) if isinstance(a, str) and a and a != name else None
                if w is not None and w.get("id") == aid:
                    names.append(a)
        for n in names:
            self._folds[n] = aid
        return aid, names

    @staticmethod
    def _later(a: dict | None, b: dict | None) -> dict | None:
        """Two rows of one session as one: the later read and the later seen, and the store flag when either has it."""
        if a is None or b is None:
            return a or b
        return {"read": max(a["read"], b["read"]), "seen": max(a["seen"], b["seen"]), **({"store": True} if a.get("store") or b.get("store") else {})}

    def _fold(self, rows: dict[str, dict], key: str, names: list[str]) -> None:
        for n in names:
            if n != key and n in rows:
                rows[key] = self._later(rows.get(key), rows.pop(n))

    def _save(self, rows: dict[str, dict], now_ms: int) -> None:
        """Write the file under its lock: what another server wrote since this one read is merged in (nothing moves down), the name rows seen so far are
        folded into their id rows, and the whole is written by one atomic replace (the id row and the removal of the name rows land together)."""
        lock = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            lock = os.open(self.path.parent, os.O_RDONLY)      # the folder itself is locked: no lock file is left beside the markers
            fcntl.flock(lock, fcntl.LOCK_EX)
        except OSError:
            pass   # no lock: the write is as safe as it was before (atomic, last writer wins)
        try:
            for n, e in self._parse(self.path).items():
                rows[n] = self._later(rows.get(n), e)
            for n, key in list(self._folds.items()):
                self._fold(rows, key, [n])
            cutoff = now_ms - SEEN_KEEP_DAYS * 86400 * 1000
            for n in [n for n, e in rows.items() if e["seen"] < cutoff]:
                del rows[n]
            try:
                _write(self.path, {"version": FORMAT_VERSION, "sessions": rows})
            except OSError:
                pass   # the markers stay in memory; the next change writes again
        finally:
            if lock is not None:
                os.close(lock)

    def _path(self, cwd: str, session_id: str, fresh: bool = False) -> Path | None:
        """transcript_path, remembered per session: a transcript not under the cwd's slug costs a glob over every project
        directory, which a poll every 10 s per front agent should not repeat. A found path is reused while the file exists;
        a miss is reused for MISS_RECHECK_S (the transcript of a new session appears with its first message)."""
        key = (cwd, session_id)
        hit = self._paths.get(key)
        if hit is not None:
            path, at = hit
            if path is not None and path.is_file():
                return path
            if path is None and not fresh and time.monotonic() - at < MISS_RECHECK_S:
                return None
        path = TR.transcript_path(self.projects_dir, cwd, session_id)
        if len(self._paths) >= PATH_CACHE_MAX:
            self._paths.clear()
        self._paths[key] = (path, time.monotonic())
        return path

    def _cache(self, chat: bool) -> TR.ReplyCache:
        return self.chat_replies if chat else self.replies

    def _is_chat(self, name: str, agent_id: str | None = None, chat: str | None = None) -> bool:
        """Whether the session is the chat session: SALA_CHAT_SESSION holds its name or its registry id (`chat`: that setting, read once by a caller that has it)."""
        c = self._chat() if chat is None else chat
        return SR.is_ref(SimpleNamespace(name=name, agent_id=agent_id), c)

    def _kind(self, name: str, chat: bool | None, store: bool | None) -> tuple[bool, bool]:
        """(is the chat session, are its replies read from the store) for `name`; annotate knows both and passes them, so the others cost no store work."""
        if chat is None:
            chat = self._is_chat(name)
        if store is None:
            store = chat and CU.from_store(self.store_root)
        # A session with no store file (or one that cannot be stat'ed) is read from the transcript, as a store that cannot be parsed is. A reply missing from a
        # store file that EXISTS is not covered: the store is the source of truth there.
        return chat, bool(store and chat and CU.signature(self.store_root, name) is not None)

    def _ts(self, cwd: str, session_id: str, fresh: bool, name: str, chat: bool | None, store: bool | None) -> tuple[int | None, bool]:
        """(the time of the latest reply, whether it came from the store). A store that cannot be read gives the transcript's time."""
        chat, store = self._kind(name, chat, store)
        if store:
            try:
                return CU.store_latest(self.store_root, name, self._owner()), True
            except Exception as e:      # noqa: BLE001 - a store that cannot be read never fails a request: this call reads the transcript
                log.debug("unread: the chat store could not be read: %s", type(e).__name__)
        path = self._path(cwd, session_id, fresh)
        got = self._cache(chat).get(path) if path else None
        return (got["ts"] if got else None), False

    def reply_ts(self, cwd: str, session_id: str, fresh: bool = False, name: str = "", chat: bool | None = None, store: bool | None = None) -> int | None:
        """The time (epoch ms) of the session's latest reply (for the chat session `name`: the latest the owner would see), None when it has none (or no
        transcript). `fresh` looks for a transcript again even when a recent look found none (opening a session is not a poll). `chat` and `store` (is `name` the
        chat session, and is it read from the store) are looked up when not given."""
        return self._ts(cwd, session_id, fresh, name, chat, store)[0]

    def reply_count(self, cwd: str, session_id: str, since_ms: int, strict: bool = False, name: str = "", chat: bool | None = None, store: bool | None = None) -> int:
        """The replies of the session newer than `since_ms` (for the chat session `name`: those the owner would see), at most COUNT_MAX; 0 with no transcript."""
        chat, store = self._kind(name, chat, store)
        if store:
            try:
                return CU.store_count_since(self.store_root, name, since_ms, COUNT_MAX, self._owner())
            except Exception as e:      # noqa: BLE001 - as in _ts
                log.debug("unread: the chat store could not be read: %s", type(e).__name__)
        path = self._path(cwd, session_id)
        return self._cache(chat).count_since(path, since_ms, strict) if path else 0

    def _adopt(self, e: dict, name: str) -> bool:
        """The first time the chat session is read from the store with a marker the transcript made (no `store` flag): a store reply up to STORE_GRACE_MS after
        that time is the reply the marker stands for (the Stop hook writes it a moment after the transcript's line), so the marker moves up to the latest such reply
        and is flagged `store`; from then on a reply newer than the marker is new, the grace is spent. True when the row changed. Nothing is changed when the store
        cannot be read (the transcript answers then, and the next read tries again)."""
        try:
            shown = CU.store_shown(self.store_root, name, self._owner())
        except Exception as ex:      # noqa: BLE001
            log.debug("unread: the chat store could not be read: %s", type(ex).__name__)
            return False
        if e["read"]:
            within = [t for t in shown if t <= e["read"] + STORE_GRACE_MS]
            if within:
                e["read"] = max(e["read"], max(within))
        e["store"] = True
        return True

    def annotate(self, scopes: list[dict], now_ms: int | None = None) -> None:
        """Set `unread_count` (an int) and `unread` (a bool, count > 0) on every session dict of group_sessions()'s result,
        making the entry of a front agent seen for the first time (read: nothing is unread on first sight)."""
        now = int(time.time() * 1000) if now_ms is None else now_ms
        chat = self._chat()      # read once: only the chat session has store work, the others none
        store_on: bool | None = None
        with self._lock:
            rows = self._load()
            dirty = False
            for sc in scopes:
                for g in sc["groups"]:
                    for s in g["sessions"]:
                        s["unread"] = False
                        s["unread_count"] = 0
                        if not counts_unread(s):
                            continue
                        name = s["name"]
                        is_chat = self._is_chat(name, s.get("agentId"), chat)
                        if is_chat and store_on is None:
                            store_on = CU.from_store(self.store_root)
                        use = self._kind(name, is_chat, bool(store_on))[1]
                        cwd, sid = s.get("cwd") or "", s.get("sessionId") or ""
                        key, names = self._ident(name, s.get("agentId"))
                        self._fold(rows, key, names)      # in memory only: the file is rewritten by the next write
                        e = rows.get(key)
                        if e is None:
                            ts, from_store = self._ts(cwd, sid, False, name, is_chat, use)
                            rows[key] = {"read": ts or 0, "seen": now, **({"store": True} if from_store else {})}
                            dirty = True
                            continue
                        if now - e["seen"] > SEEN_REFRESH_MS:
                            e["seen"] = now
                            dirty = True
                        if use and not e.get("store") and self._adopt(e, name):
                            dirty = True
                        strict = s.get("status") != "idle"
                        if is_chat:
                            n = self.reply_count(cwd, sid, e["read"], strict=strict, name=name, chat=True, store=use)
                        else:      # the plain path, as before the store: no more work than that for each of the other sessions
                            path = self._path(cwd, sid)
                            n = self.replies.count_since(path, e["read"], strict) if path else 0
                        s["unread_count"] = n
                        s["unread"] = n > 0
            if dirty:
                self._save(rows, now)

    def unseen_ids(self, name: str, agent_id: str | None = None) -> list[str] | None:
        """The store ids of the chat session `name`'s replies newer than its read marker, so that the chat's page can tell which of the unread ones a row of
        its panel already stands for; [] with no marker yet, None when the replies are not read from the store or it cannot be read."""
        if not self._kind(name, True, None)[1]:
            return None
        with self._lock:
            rows = self._load()
            key, names = self._ident(name, agent_id)
            self._fold(rows, key, names)
            e = rows.get(key)
        if e is None:
            return []
        try:
            return CU.store_unseen(self.store_root, name, e["read"], self._owner())
        except Exception as ex:      # noqa: BLE001 - as in _ts
            log.debug("unread: the chat store could not be read: %s", type(ex).__name__)
            return None

    def opened_upto(self, name: str, agent_id: str | None = None) -> int:
        """The time (epoch ms) of the latest reply there was when the session was last opened on any device; 0 when it was not since this
        server started. Unlike the marker, which a session seen for the first time gets without anyone reading it."""
        with self._lock:
            return self._opened.get(self._ident(name, agent_id)[0], 0) if self._opened else 0

    def mark_read(self, name: str, cwd: str, session_id: str, now_ms: int | None = None, agent_id: str | None = None) -> bool:
        """The session's marker moves up to its latest reply (the chat session's: its latest one the owner would see); True when it moved (or was made)."""
        now = int(time.time() * 1000) if now_ms is None else now_ms
        with self._lock:
            rows = self._load()
            got, from_store = self._ts(cwd, session_id, True, name, self._is_chat(name, agent_id), None)
            ts = got or 0
            key, names = self._ident(name, agent_id)
            self._fold(rows, key, names)
            self._opened[key] = max(ts, self._opened.get(key, 0))
            e = rows.get(key)
            if e is not None and ts <= e["read"]:
                return False
            rows[key] = {"read": max(ts, e["read"] if e else 0), "seen": now, **({"store": True} if from_store or (e and e.get("store")) else {})}
            self._save(rows, now)
            return True


def fold_check(sala_dir: Path, state_file: Path) -> tuple[dict[str, int], int]:
    """Fold every name row of a COPY of the read-state file into its session's id row, with the registry of a copy of sala's state dir, and compare before and after
    (counts only). Returns (counts, exit code: 1 when a marker was lost, or a second run changed the file). The copy is the only thing written."""
    before = ReadState._parse(state_file)
    ids = {r["id"] for r in CS._registry_rows(sala_dir) if r.get("id")}

    def run() -> ReadState:
        st = ReadState(state_file, state_file.parent, store_root=sala_dir)
        rows = st._load()
        for r in CS._registry_rows(sala_dir):
            if isinstance(r.get("name"), str) and r["name"]:
                key, names = st._ident(r["name"], None)
                st._fold(rows, key, names)
        st._save(rows, int(time.time() * 1000))
        return st
    run()
    mid = state_file.read_bytes()
    after = ReadState._parse(state_file)
    run()
    lost = aged = 0
    probe = ReadState(state_file, state_file.parent, store_root=sala_dir)
    for name, e in before.items():
        got = after.get(probe._ident(name, None)[0]) or after.get(name)
        if got is None and e["seen"] < int(time.time() * 1000) - SEEN_KEEP_DAYS * 86400 * 1000:
            aged += 1      # not seen for SEEN_KEEP_DAYS: the file has always dropped such a row
        elif got is None or got["read"] < e["read"] or got["seen"] < e["seen"]:
            lost += 1
    counts = {"before": len(before), "after": len(after), "by_id_before": sum(k in ids for k in before), "by_id_after": sum(k in ids for k in after),
              "by_name_before": sum(k not in ids for k in before), "by_name_after": sum(k not in ids for k in after),
              "folded": len(before) - len(after) - aged, "aged_out": aged, "lost": lost, "second_run_changed": int(state_file.read_bytes() != mid)}
    return counts, 1 if lost or counts["second_run_changed"] else 0


def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(prog="python -m sala_web.unread", description="Check the fold of read markers into id rows on a copy (counts only).")
    sub = p.add_subparsers(dest="cmd", required=True)
    fc = sub.add_parser("fold-check", help="fold the name rows of a COPY of read-state.json into id rows with the registry of a COPY of sala's state dir")
    fc.add_argument("sala_dir", help="a copy of sala's state dir (it holds sessions.json)")
    fc.add_argument("state_file", help="a copy of read-state.json")
    a = p.parse_args(argv)
    counts, rc = fold_check(Path(a.sala_dir), Path(a.state_file))
    print(" ".join(f"{k}={v}" for k, v in counts.items()))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
