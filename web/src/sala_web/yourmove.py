"""The owner's whole "Your move" group, for the chat session's Your move strip.

The board feed (board.py) is asked once per live session, so it lists only the moves some session of this machine is tied to. stackshot
serves the whole group in one read, `GET <server>/client/your-move` with this machine's token as a bearer (the same token and address
files board.py reads): {"items": [{"shown", "subject", "url", "ask", "updated"}]}, every item of the home page's Your move group, no cap,
in the page's own order (the owner's longest wait first). This module reads it and keeps it the way board.py keeps the feed (swr.py):

  - one refresh per TTL in the background, whatever the number of pages polling; a page view never makes a request of its own and is
    served at once from the last good answer; the read itself has a 3 s timeout;
  - a failed read keeps the last good answer, and `items()` hands it out while it is no older than STALE_MAX (10 minutes), saying
    nothing is wrong; older, or never read, `items()` is None and the caller falls back to the board feed, so the strip is never emptier
    than it was before this read existed;
  - the answer is kept under the state dir as text (id, subject, url, a digest of the ask) so a restart has it too: never the token. The
    token goes only in the Authorization header and in no error text, log line or file.

The answer also carries the group's own name, "group": {"en", "ko"}, which the page draws in the strip's words (the pinned line, its
titles, the sidebar chip) in place of its own copy, so a rename in stackshot cannot leave the old words here. `parse_group` accepts only a
dict with a string `en` and a string `ko`, each 1..40 characters once stripped, no control character and no markup; anything else, or
no `group` key (an older stackshot), is None: no group, never an error, and the page uses its own words.

One stackshot server is one board, and its `your-move` lists that board's items only. The owner's home page counts every board he is a member
of, so this module reads the answer of the home board (the token and address files) and then that of each other board in the boards file
(itemref.py: its own token and address), and the strip lists them all. A board that cannot be read this time keeps its last good items for
STALE_MAX; the home board failing is a failed read as before (the strip falls back to the board feed).

An item is passed on as {"id": shown, "subject", "url"} (the strip's entry shape), plus "kind" ("decision" when its `ask` has words, "step"
when it is empty: a step's row gets no answer frame) when the answer has an `ask`, plus "rev", its `updated` time, when it has one (the page reads an item's words
again when it changes), plus "board" (the board's name) when it is known: the
answer's own `board` word, else the name of the other board it was read from (the home board's items carry its name in the id, `demo#7`, which
the strip draws as the id's label). A bare id read
from another board is written with that board's name in front (`s7` of `pier` is `pier#s7`), so an id is never taken for the home board's own.
Items come in the order stackshot sent, the home board's first and then each other board's in the boards file's order, each id once, none
dropped and none re-sorted. An empty group is an empty list, which is an answer (the strip draws no pinned line).

The notifier (notify.py) reads the same list with `watched()`, whose rows say two things more that the page is not given: "askId", a
digest of the item's `ask` line, and, on a row of another board, "source", that board's name in the boards file.
`boards_read()` says which boards the list holds, so that a board with no items is told from one that could not be read.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import accesstoken as AT
from . import board as B
from . import itemref as IR
from . import swr as SWR

TTL = 30.0           # one read per 30 s, however many pages poll
ERROR_RETRY = 30.0   # after a failure, try again at the next poll
TIMEOUT = 3.0        # the read's own timeout: the page never waits on it, the background refresh does
STALE_MAX = 600.0    # the last good list stands this long (seconds) while the read keeps failing
SUBJECT_MAX = 300
SHOWN_MAX = 80
GROUP_MAX = 40       # the longest word of the group's name taken, in characters, once stripped
WATCH_ONLY = ("askId", "source")   # what a row holds for the notifier and not for the page


def fetch_your_move(url: str, token: str, locale: str = "en") -> object:
    """GET /client/your-move (blocking; run it in a thread); `locale` "ko" asks for the stored Korean text. Raises board.Unauthorized on 401, RuntimeError otherwise, with a message
    that carries neither the token nor the URL."""
    req = urllib.request.Request(f"{url}/client/your-move{'?' + urllib.parse.urlencode(B.locale_query(locale)) if locale == 'ko' else ''}", headers={"Authorization": f"Bearer {token}", "User-Agent": "sala-web"})
    AT.add(req)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise B.Unauthorized() from None
        raise RuntimeError(f"stackshot answered HTTP {e.code}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"stackshot unreachable ({str(e.reason)[:80]})") from None
    except (TimeoutError, OSError) as e:
        raise RuntimeError(f"stackshot unreachable ({type(e).__name__})") from None
    except ValueError:
        raise RuntimeError("stackshot sent an unreadable answer") from None


def _board_of(it: dict, shown: str, read_from: str) -> str:
    """The board name of one item: the answer's own `board` word when it is a well formed name, else the board the answer was read from ("" for
    the home board, whose items carry the name in their id (`demo#7`) and need no other)."""
    own = it.get("board")
    return own.strip().lower() if isinstance(own, str) and IR.NAME_RE.fullmatch(own.strip().lower()) else read_from


def ask_digest(text: str) -> str:
    """What tells one ask line or step line from another: a digest of its words, however they are spaced."""
    return hashlib.sha256(" ".join(text.split()).encode("utf-8", "replace")).hexdigest()[:16]


def parse(body: object, board: str = "", watch: bool = False) -> list[dict]:
    """The strip's entries of one answer, in the order sent, each id once. `board` is the name of the board the answer was read from, given when
    the machine reads more than one: each entry then carries it and its id names it (`name#7`, never bare), so two boards' items never share an
    id. "" with one board, or for this machine's own board when it has no name here: its ids and `board` word are as the answer sent them.
    `watch`: each row also carries what WATCH_ONLY names.
    RuntimeError for an answer that is no list of items."""
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list):
        raise RuntimeError("stackshot sent an unexpected answer")
    out: list[dict] = []
    seen: set[str] = set()
    for it in items:
        if not isinstance(it, dict):
            continue
        shown = str(it.get("shown") or "").strip()
        shown = B.qualify(board, shown, bool(board))[:SHOWN_MAX] if shown else shown
        if not shown or shown in seen:
            continue
        seen.add(shown)
        url = str(it.get("url") or "").strip()
        row = {"id": shown, "subject": " ".join(str(it.get("subject") or "").split())[:SUBJECT_MAX],
               "url": url[:500] if url.startswith(("http://", "https://", "/")) and not url.startswith("//") else ""}
        name = _board_of(it, shown, board)
        if name:
            row["board"] = name
        if isinstance(it.get("ask"), str):   # stackshot sends the open ask line, "" for an item that asks nothing; with no such field the kind is not known
            row["kind"] = "decision" if it["ask"].strip() else "step"
            if watch and it["ask"].strip():
                row["askId"] = ask_digest(it["ask"])
        if isinstance(it.get("updated"), (int, float)):   # the page reads an item's words again when this changes (chatanswer.js)
            row["rev"] = it["updated"]
        out.append(row)
    return out


def _group_word(v: object) -> str | None:
    """One word of the group's name: a string of 1..GROUP_MAX characters once stripped, with no control or format character (a newline, a
    zero-width mark, a bidi override: checked before the strip) and no markup (`<` or `>`); else None."""
    if not isinstance(v, str) or "<" in v or ">" in v or any(unicodedata.category(c).startswith("C") for c in v):
        return None
    v = v.strip()
    return v if 1 <= len(v) <= GROUP_MAX else None


def parse_group(body: object) -> dict | None:
    """The group's name of one answer, {"en", "ko"}, or None: no `group` (an older stackshot), or one that is not a dict with both words
    well formed. Never raises: a bad name is no name, and the list is still the answer."""
    g = body.get("group") if isinstance(body, dict) else None
    if not isinstance(g, dict):
        return None
    en, ko = _group_word(g.get("en")), _group_word(g.get("ko"))
    return {"en": en, "ko": ko} if en is not None and ko is not None else None


class YourMoveCache:
    """The owner's Your move list, served at once from the last good answer and refreshed in the background once it is TTL old.

    Each board of the boards file is read with its own token and address (board.sources), this machine's own first. With more than one, an entry
    carries its `board` and an id that names it, a board that cannot be read keeps its last good items for STALE_MAX and says so in the answer
    ("boards": [{"name", "reached", "reason"?}], as board.py's; `statuses()`), and this machine's own board failing is a failed read (the caller
    then falls back to the feed, which carries every board's status as well)."""

    def __init__(self, token_path: Path, url_path: Path, state_path: Path | None = None, fetch=fetch_your_move, boards=None, home_name: str = ""):
        self.token_path = token_path
        self.url_path = url_path
        self.fetch = fetch
        self.home_name = home_name   # what this machine's own board is called, so a bare id of it is written `name#7` once there is another board; "" leaves its ids as sent
        self.boards = boards or IR.other_boards   # the other boards to read, name -> itemref.Board, asked at every refresh (the file may change)
        self._state_path = state_path
        self._swr = self._new_swr("en")     # the English answer; the Korean one is made at the first Korean read (`_for`)
        self._swr_ko: SWR.Revalidating | None = None

    def _new_swr(self, lang: str) -> SWR.Revalidating:
        return SWR.Revalidating(B.lang_path(self._state_path, lang), TTL, ERROR_RETRY, {"items": []}, valid=lambda d: isinstance(d.get("items"), list))

    def _for(self, lang: object) -> SWR.Revalidating:
        """The answer kept for a UI language: each language has its own, so a Korean page never gets the English text (or the reverse)."""
        if lang != "ko":
            return self._swr
        if self._swr_ko is None:
            self._swr_ko = self._new_swr("ko")
        return self._swr_ko

    def _current(self, lang: str = "en") -> dict | None:
        """The last good answer while it is no older than STALE_MAX (a refresh started when one is due, never waited for), else None."""
        doc = self._for(lang).serve(lambda: self._refresh(lang))
        fetched = doc.get("fetchedAt")
        if not isinstance(fetched, int) or not isinstance(doc.get("items"), list):
            return None
        if time.time() - fetched / 1000 > STALE_MAX:
            return None
        return doc

    def items(self, lang: str = "en") -> list[dict] | None:
        """The list now (a refresh started when one is due, never waited for): the last good answer while it is no older than STALE_MAX,
        else None (never read, or the reads have been failing for too long) and the caller uses the board feed."""
        rows = self.watched(lang)
        return None if rows is None else [{k: v for k, v in r.items() if k not in WATCH_ONLY} for r in rows]

    def watched(self, lang: str = "en") -> list[dict] | None:
        """`items()` with what the notifier compares besides (WATCH_ONLY)."""
        doc = self._current(lang)
        return None if doc is None else doc["items"]

    def boards_read(self) -> list[str]:
        """The boards whose items `watched()` holds, as its rows' "source" names them: "" for this machine's own, then each other board that
        has been read (now, or no longer than STALE_MAX ago)."""
        doc = self._current()
        if doc is None:
            return []
        parts = doc.get("parts")
        return ["", *(parts if isinstance(parts, dict) else ())]

    def statuses(self, lang: str = "en") -> list[dict]:
        """The per-board statuses of the answer `items()` serves ([] with one board, or no answer)."""
        doc = self._current(lang)
        rows = doc.get("boards") if doc is not None else None
        return [b for b in rows if isinstance(b, dict)] if isinstance(rows, list) else []

    def group(self) -> dict | None:
        """The group's name {"en", "ko"} of the answer `items()` serves, or None (an older stackshot sent none, or a bad one, or there is no
        answer): the page then uses its own words."""
        doc = self._current()
        g = None if doc is None else doc.get("group")
        ok = isinstance(g, dict) and _group_word(g.get("en")) is not None and _group_word(g.get("ko")) is not None   # a saved file is read again, not trusted
        return {"en": g["en"], "ko": g["ko"]} if ok else None

    async def _read(self, src: B.Source, multi: bool, lang: str = "en") -> tuple[list[dict], dict | None]:
        """One board's list and group name; raises what a failed read raises (ConfigError, Unauthorized, RuntimeError)."""
        token, url = src.target()
        body = await asyncio.to_thread(B.read_in, self.fetch, lang, url, token)
        return parse(body, src.name if multi else "", watch=True), parse_group(body)

    def _sources(self) -> list[B.Source]:
        """This machine's own board, then the other boards of the boards file, read again at each refresh (the file may change)."""
        try:
            others = dict(self.boards())
        except Exception:
            others = {}
        return B.sources(self.home_name, self.token_path, self.url_path, "", others)

    async def _refresh(self, lang: str = "en") -> dict:
        home_src, *others = self._sources()
        multi = bool(others)
        try:
            home, group = await self._read(home_src, multi, lang)
        except B.ConfigError as e:
            raise SWR.Failed(str(e)) from None
        except B.Unauthorized:
            raise SWR.Failed(B.REFUSED) from None
        except RuntimeError as e:
            raise SWR.Failed(str(e)) from None
        except Exception as e:  # never str(e): an unexpected error could carry anything
            raise SWR.Failed(f"your move could not be read ({type(e).__name__})") from None
        parts, statuses = await self._other_boards(others, lang)
        out: list[dict] = []
        seen: set[str] = set()
        # a row of another board carries its id as `ref`: the item sheet reads it on that board, never the home board's item of the same number; the home board's rows carry none
        for row in [*home, *({**r, "ref": r["id"], "source": name} for name, p in parts.items() for r in p["items"])]:
            if row["id"] not in seen:
                seen.add(row["id"])
                out.append(row)
        doc = {"items": out, "group": group, "parts": parts}
        if multi:
            doc["boards"] = [B.board_status(home_src.name, None), *statuses]
        return doc

    async def _other_boards(self, srcs: list[B.Source], lang: str = "en") -> tuple[dict, list[dict]]:
        """Each other board's items, {name: {"at": ms, "items": [entries]}}, and its status: read in parallel; a board that cannot be read keeps what it
        had while that is no older than STALE_MAX, else it has no part, and its status says why not (the class, B.reason_of). Never raises: the home
        board's answer stands without them."""
        before = self._for(lang).state.get("parts")
        before = before if isinstance(before, dict) else {}

        async def one(src: B.Source) -> tuple[str, dict | None, dict]:
            try:
                items, _ = await self._read(src, True, lang)
                return src.name, {"at": int(time.time() * 1000), "items": items}, B.board_status(src.name, None)
            except Exception as e:   # a board that does not answer is left out of this read, whatever the reason; only the class is kept, never the error
                old = before.get(src.name)
                ok = (isinstance(old, dict) and isinstance(old.get("at"), int) and isinstance(old.get("items"), list)
                      and time.time() - old["at"] / 1000 <= STALE_MAX)
                return src.name, old if ok else None, B.board_status(src.name, B.reason_of(e))

        got = await asyncio.gather(*(one(s) for s in srcs))
        return {n: p for n, p, _ in got if p is not None}, [st for _, _, st in got]
