"""The items the stackshot server files for hand-off messages, for the chat session's "In progress" panel (panelrows.py draws them).

The server answers `GET <server>/client/requests?done_hours=24` with this machine's token as a bearer (the same token and address files board.py and
yourmove.py read): {"items": [{board, number, shown, url, title, requested_by, asked_at, mover, state, done_at, outcome, progress, progress_at, message_id,
from_request}]}, newest request first. Every open item is listed, and every one done within `done_hours`. `state` is "open" or "done"; the times are epoch
seconds, `done_at` null while open; `progress` is the newest step line of an open item; `outcome` is the close's text; `mover` is who holds it; `message_id` is the
hand-off message's id (the key that matches an item to a line of the chat's own transcript). The server files an item only for a sender on its own list, which is
empty until it is set, so an empty answer is an ordinary one. A server that does not know the call answers 404, which reads as no items.

It is kept the way yourmove.py keeps its list (swr.py): one background refresh per TTL however many pages poll, a page view never makes a request of its own, a
read has a 3 s timeout, and the answer is saved under the state dir as plain text (never the token, which goes only in the Authorization header and in no error
text, log line or file). One server is one board, so the home board is read, then each other board of the boards file with its own token and address; a board that
cannot be read keeps its last good items for STALE_MAX and is said not reached (board.not_reached), and when no board can be read the answer is None (no item rows;
the panel is the chat's own lines, as before).

The refresh cadence. The server writes an item's progress line once an hour, so an hour is the longest an item may go unread, and the TTL is a minute: a
new hand-off shows within a minute and an hour's new progress line within a minute of being written, for one small read a minute. RequestItemsCache.items() is
what the panel asks on each read of GET /api/chat.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import board as B
from . import itemref as IR
from . import swr as SWR

TTL = 60.0           # one read a minute, however many pages poll (never longer than an hour: the server's progress line is an hour old at most)
ERROR_RETRY = 60.0
TIMEOUT = 3.0
STALE_MAX = 3 * 3600.0     # a board that does not answer keeps its last good items this long (seconds)
DONE_HOURS = 24            # an item done within this many hours is still read (the server's own default; 168 at most): no row, but it tells that a line of the transcript has its item (panelrows.py)
TEXT_MAX = 300
MOVER_MAX = 80
ITEMS_MAX = 200            # no more items than this from one board
READS_MAX = 24             # items one refresh reads one by one (their state), over every board
WATCH_KEEP = 600.0         # a followed item is read until this long after the page last asked for it (seconds)
WATCH_MAX = 40
# A followed item's last good entry is kept when its one-item read fails (or the board answers with no title) for as long as the cache keeps any board's answer, STALE_MAX
# (3 h): the panel must never be told "unknown" for an item it already knew (panelrows.py). It is dropped when a read says the item is closed (its entry turns done), when it is
# no longer followed (WATCH_KEEP after the last ask, and open ledger rows ask again on each refresh), or when its last good read is older than STALE_MAX.
_REF = re.compile(r"[a-z][\w-]*#\d+")
CREATE_KEY = "create:"      # the `message_id` of an item the session made itself: `create:board#N` (the key stripfacts gives the line of that create)


def fetch_requests(url: str, token: str, hours: int = DONE_HOURS, locale: str = "en") -> object:
    """GET /client/requests?done_hours=<hours> (blocking; run it in a thread); `locale` "ko" asks for the stored Korean text. A 404 is an older server with no such call: {"items": []}. Raises board.Unauthorized
    on 401 and 403, RuntimeError otherwise, with a message that carries neither the token nor the URL."""
    req = urllib.request.Request(f"{url}/client/requests?{urllib.parse.urlencode({'done_hours': int(hours), **B.locale_query(locale)})}", headers={"Authorization": f"Bearer {token}", "User-Agent": "sala-web"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {"items": []}
        if e.code in (401, 403):
            raise B.Unauthorized() from None
        raise RuntimeError(f"stackshot answered HTTP {e.code}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"stackshot unreachable ({str(e.reason)[:80]})") from None
    except (TimeoutError, OSError) as e:
        raise RuntimeError(f"stackshot unreachable ({type(e).__name__})") from None
    except ValueError:
        raise RuntimeError("stackshot sent an unreadable answer") from None


def fetch_item(url: str, token: str, number: int, locale: str = "en") -> dict:
    """GET /client/items/<number>: {state, title, mover, updated, ...} of one item (blocking). `state` is "closed" for a finished item, else the list the item is in:
    "agents" (worked), "waiting" (parked on news or a date) or "your-move" (the owner's). Errors as `fetch_requests`; a 404 is RuntimeError too (no such item)."""
    req = urllib.request.Request(f"{url}/client/items/{int(number)}{'?' + urllib.parse.urlencode(B.locale_query(locale)) if locale == 'ko' else ''}", headers={"Authorization": f"Bearer {token}", "User-Agent": "sala-web"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            body = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise B.Unauthorized() from None
        raise RuntimeError(f"stackshot answered HTTP {e.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise RuntimeError("stackshot unreachable") from None
    except ValueError:
        raise RuntimeError("stackshot sent an unreadable answer") from None
    if not isinstance(body, dict):
        raise RuntimeError("stackshot sent an unexpected answer")
    return body


def _linked(it: dict, web: str) -> dict:
    """`it` with the page address of its board when it has none (a followed item is read by number and carries none): every item row links its item."""
    n = str(it.get("id") or "").rpartition("#")[2]
    if it.get("url") or not web.strip() or not n.isdigit():
        return it
    return {**it, "url": f"{web.strip().rstrip('/')}/items/{n}"}


def _text(v: object, n: int) -> str:
    return " ".join(v.split())[:n] if isinstance(v, str) else ""


def _time(v: object) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def parse(body: object, board: str = "", multi: bool = False) -> list[dict]:
    """The items of one answer, in the order sent, each id once: {id, board, url, title, mover, state, asked_at, done_at, outcome, progress, progress_at,
    message_id, expected_by (epoch seconds, only when the item has an estimate)}. `id` is `shown` (with more than one board, `name#N`); an item whose `from_request` is false or that has no id or no title is left out.
    RuntimeError for an answer that is no list of items."""
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list):
        raise RuntimeError("stackshot sent an unexpected answer")
    out: list[dict] = []
    seen: set[str] = set()
    for it in items:
        if not isinstance(it, dict) or it.get("from_request") is False:
            continue
        name = it.get("board") if isinstance(it.get("board"), str) and IR.NAME_RE.fullmatch(it["board"].strip().lower()) else board
        shown = _text(it.get("shown"), 80) or (f"{name}#{it['number']}" if name and isinstance(it.get("number"), int) else "")
        shown = B.qualify(board, shown, multi) if shown else shown
        title = _text(it.get("title"), TEXT_MAX)
        if not shown or not title or shown in seen:
            continue
        seen.add(shown)
        url = str(it.get("url") or "").strip()
        out.append({"id": shown, "board": name.lower() if name else "", "url": url[:500] if url.startswith(("http://", "https://", "/")) and not url.startswith("//") else "",
                    "title": title, "mover": _text(it.get("mover"), MOVER_MAX), "state": "done" if it.get("state") == "done" else "open",
                    "asked_at": _time(it.get("asked_at")), "done_at": _time(it.get("done_at")), "outcome": _text(it.get("outcome"), TEXT_MAX),
                    "progress": _text(it.get("progress"), TEXT_MAX), "progress_at": _time(it.get("progress_at")),
                    "message_id": _text(it.get("message_id"), 40),
                    **({"expected_by": _time(it.get("expected_by"))} if _time(it.get("expected_by")) else {})})
        if len(out) >= ITEMS_MAX:
            break
    return out


class RequestItemsCache:
    """The items of every board, served at once from the last good answer and refreshed in the background once it is TTL old."""

    def __init__(self, token_path: Path, url_path: Path, state_path: Path | None = None, fetch=fetch_requests, boards=None, home_name: str = "", read_item="auto", seed=None, home_web: str = ""):
        self.token_path = token_path
        self.url_path = url_path
        self.fetch = fetch
        # `read_item(url, token, number)`: one item's state (`fetch_item`). "auto" reads items with the real call when `fetch` is the real one; None reads none (then no item is parked and no create is followed)
        self.read_item = (fetch_item if fetch is fetch_requests else None) if read_item == "auto" else read_item
        self._watch: dict[str, float] = {}      # item `board#N` (lowercased) -> when the page last asked for it (monotonic)
        self.seed = seed      # `seed()`: the `board#N` ids the request ledger's open rows name (chatledger.unread_items); followed on each refresh, so a restart forgets none
        self.home_name = home_name
        self.home_web = home_web      # the web address the home board's items are linked under
        self.boards = boards or IR.other_boards
        self._state_path = state_path
        self._swr = self._new_swr("en")     # the English answer; the Korean one is made at the first Korean read (`_for`)
        self._swr_ko: SWR.Revalidating | None = None

    def _new_swr(self, lang: str) -> SWR.Revalidating:
        return SWR.Revalidating(B.lang_path(self._state_path, lang), TTL, ERROR_RETRY, {"parts": {}}, valid=lambda d: isinstance(d.get("parts"), dict))

    def _for(self, lang: object) -> SWR.Revalidating:
        """The answer kept for a UI language: each language has its own, so a Korean page never gets the English text (or the reverse)."""
        if lang != "ko":
            return self._swr
        if self._swr_ko is None:
            self._swr_ko = self._new_swr("ko")
        return self._swr_ko

    def _current(self, lang: str = "en") -> dict | None:
        doc = self._for(lang).serve(lambda: self._refresh(lang))
        fetched = doc.get("fetchedAt")
        if not isinstance(fetched, int) or not isinstance(doc.get("parts"), dict):
            return None
        return doc

    def items(self, lang: str = "en") -> list[dict] | None:
        """The items now (a refresh started when one is due, never waited for): each board's last good items that are no older than STALE_MAX, the home board's
        first, each id once; None when nothing was ever read, or every board has failed for too long."""
        doc = self._current(lang)
        if doc is None:
            return None
        out: list[dict] = []
        seen: set[str] = set()
        live = False
        for part in doc["parts"].values():
            if not isinstance(part, dict) or not isinstance(part.get("at"), int) or not isinstance(part.get("items"), list):
                continue
            if time.time() - part["at"] / 1000 > STALE_MAX:
                continue
            live = True
            for it in part["items"]:
                if isinstance(it, dict) and it.get("id") not in seen:
                    seen.add(it.get("id"))
                    out.append(it)
        return out if live else None

    def watch(self, refs) -> None:
        """Say which board items the page needs read next to the filed ones: `create:board#N` for an item the session made (it is an item row, its key the `message_id`),
        `board#N` for one a message names (read only to learn that it is done, never a row). Any case. Never waits and reads nothing: the next refresh reads them, and each
        is read until WATCH_KEEP after the last ask."""
        now = time.monotonic()
        for r in refs:
            r = str(r).strip().lower()
            if _REF.fullmatch(r.removeprefix(CREATE_KEY)):
                self._watch.pop(r, None)
                self._watch[r] = now
        for r in [r for r, t in self._watch.items() if now - t > WATCH_KEEP]:
            del self._watch[r]
        while len(self._watch) > WATCH_MAX:
            del self._watch[next(iter(self._watch))]

    async def _states(self, src: B.Source, token: str, url: str, items: list[dict], multi: bool, lang: str = "en", before: list[dict] | None = None) -> list[dict]:
        """`items` with the state of each open one read from the board (`phase`: "agents", "waiting", "your-move"), and an item for each followed ref of this board that is not in
        them (`message_id` `create:board#N`; done when the board says closed). A read that fails leaves a filed item as it was (no phase: worked) and gives a followed one its last good
        entry from `before` (this board's previous items) while that read is no older than STALE_MAX; with none, it stays out."""
        if self.read_item is None:
            return items
        read = self.read_item
        name = src.name.lower()
        have = {it["id"].lower() for it in items}
        todo: list[tuple[dict | None, str, int]] = []      # (the filed item, or None for a followed ref; the id or the watch key; the number)
        for it in items:
            n = it["id"].rpartition("#")[2]
            if it["state"] == "open" and n.isdigit():
                todo.append((it, it["id"], int(n)))
        made = {r.removeprefix(CREATE_KEY) for r in self._watch if r.startswith(CREATE_KEY)}
        for ref in list(self._watch):
            bare = ref.removeprefix(CREATE_KEY)
            b, _, n = bare.partition("#")
            if b == name and bare not in have and (ref.startswith(CREATE_KEY) or bare not in made):
                todo.append((None, ref, int(n)))
        got = await asyncio.gather(*(asyncio.to_thread(B.read_in, read, lang, url, token, n) for _, _, n in todo[:READS_MAX]), return_exceptions=True)
        out = list(items)
        last = {str(b.get("id")).lower(): b for b in before or [] if isinstance(b, dict) and isinstance(b.get("seen_at"), (int, float))}      # only a followed item's entry has `seen_at`
        now = time.time()

        def keep(ident: str, quiet: bool) -> None:      # a followed item whose read failed: its last good entry while that read is no older than STALE_MAX
            old = last.get(ident.lower())
            if old is not None and now - old["seen_at"] <= STALE_MAX:
                out.append({**{k: v for k, v in old.items() if k != "quiet"}, "message_id": "" if quiet else f"{CREATE_KEY}{ident.lower()}", **({"quiet": True} if quiet else {})})

        for (it, ident, n), body in zip(todo, got):
            quiet = it is None and not ident.startswith(CREATE_KEY)
            ident = f"{src.name}#{n}" if it is None else ident
            if isinstance(body, BaseException) or not isinstance(body, dict):
                if it is None:
                    keep(ident, quiet)
                continue
            phase = _text(body.get("state"), 40)
            if it is not None:
                it["phase"] = phase
                continue
            title = _text(body.get("title"), TEXT_MAX)
            if not title:
                keep(ident, quiet)
                continue
            closed = phase == "closed"
            at = _time(body.get("updated"))
            out.append({"id": ident, "board": name, "url": "", "title": title, "mover": _text(body.get("mover"), MOVER_MAX), "state": "done" if closed else "open",
                        "asked_at": None, "done_at": at if closed else None, "outcome": "", "progress": "", "progress_at": None, "updated": at,
                        "message_id": "" if quiet else f"{CREATE_KEY}{ident.lower()}", "phase": phase, "seen_at": now, **({"quiet": True} if quiet else {})})
        return out

    def statuses(self, lang: str = "en") -> list[dict]:
        """The per-board statuses of the answer `items()` serves ([] with one board, or no answer)."""
        doc = self._current(lang)
        rows = doc.get("boards") if doc is not None else None
        return [b for b in rows if isinstance(b, dict)] if isinstance(rows, list) else []

    def _sources(self) -> list[B.Source]:
        try:
            others = dict(self.boards())
        except Exception:
            others = {}
        return B.sources(self.home_name, self.token_path, self.url_path, self.home_web, others)

    async def _refresh(self, lang: str = "en") -> dict:
        if self.seed is not None:      # the open ledger rows' items are followed from the first read, with no page poll: after a restart nothing else has named them yet
            try:
                self.watch(await asyncio.to_thread(self.seed))
            except Exception:
                pass
        srcs = self._sources()
        multi = len(srcs) > 1
        before = self._for(lang).state.get("parts")
        before = before if isinstance(before, dict) else {}

        async def one(src: B.Source) -> tuple[str, dict | None, dict]:
            try:
                token, url = src.target()
                body = await asyncio.to_thread(B.read_in, self.fetch, lang, url, token)
                prev = before.get(src.name)
                items = await self._states(src, token, url, parse(body, src.name, multi), multi, lang, prev.get("items") if isinstance(prev, dict) and isinstance(prev.get("items"), list) else None)
                return src.name, {"at": int(time.time() * 1000), "items": [_linked(it, src.web) for it in items]}, B.board_status(src.name, None)
            except Exception as e:   # never the error's text: only its class is kept
                old = before.get(src.name)
                ok = isinstance(old, dict) and isinstance(old.get("at"), int) and isinstance(old.get("items"), list) and time.time() - old["at"] / 1000 <= STALE_MAX
                return src.name, old if ok else None, B.board_status(src.name, B.reason_of(e))

        got = await asyncio.gather(*(one(s) for s in srcs))
        parts = {n: p for n, p, _ in got if p is not None}
        if not parts:
            raise SWR.Failed("the board's items could not be read")
        return {"parts": parts, "boards": [st for _, _, st in got]}
