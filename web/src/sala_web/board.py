"""Each live session's open board items, read from stackshot's client API (the page's one reader of them is the
New session page's board item picker; the title bar's item count button, the items sheet and the Agents table's count
that used to show them were removed).

Read ONLY when the New session page asks (GET api/board-items); nothing here or on the page runs on a timer. One ask,
GET <server>/client/items-batch?key=<names> with this machine's token as a bearer, takes every live session (at most
BATCH_MAX names a request); a server without that route (404) is asked GET <server>/client/items?key=<name> once per
session instead. Either way one request is unanswered at a time, and the answer is cached (swr.py): the last good one is
served at once, one round of reads runs at a time (a second asker waits on it or reuses it), a new round starts only
when asked and the last is `period` old, and it is kept under the state dir as text only (ids, subjects, needs, urls;
never the token).

"Waiting on the owner" is an item whose needs lists "decision" and which is not held: stackshot parks a held item (on
hold, or after another item) out of his queue ("an item waiting on him is never held", its server.py). "external" in
needs is waiting on someone else, not him. Since stackshot's one rule for an item that waits each
item also carries its mover {kind: session | owner (an older spelling) | outside, who, via?}, the kind of wait, expected_by (epoch
seconds), overdue and step; they pass through as they come (they make a row's detail line), and with them "waiting on
the owner" is mover.kind "owner" (or an older spelling) with no `via` (an item that waits after another is in his queue under that one, not
twice); that `waiting` only tags a row. An older stackshot sends none of them: the rule above stands.

Which of stackshot's three lists an item is in ("Your move", "Agents at work", "Waiting") is decided by two more fields
that pass through as they come: `state` (stackshot's per-row state: doing, queued, your-call, your-step, outside, blocked,
parked, verifying) and, once stackshot sends it, `list` (your-move | agents | waiting). The page no longer sorts them.

The token is read from its file at each refresh and only ever sent as the Authorization header: never logged, never
put in an error string, a response or the state file. HTTP errors carry only their status code.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import accesstoken as AT
from . import swr as SWR

TTL = 300.0          # an answer this old is read again by the next asker, failed or not (SALA_WEB_BOARD_ITEMS_PERIOD)
ASK_TIMEOUT = 240.0  # longer than the server has taken for one read (170 s): an ask stays open while it works
BATCH_MAX = 100      # session names in one batch request
WAIT_MAX = 90.0      # how long a page's request is held for a running round; under a proxy's 100 s
REFUSED = "stackshot refused this machine's token (HTTP 401)"
SUBJECT_MAX = 300
WHO_MAX = 200
STATE_MAX = 40
LISTS = ("your-move", "agents", "waiting")   # stackshot's home page lists (home.list_of), in its order
WAIT_KINDS = ("after", "failed", "hold", "wake", "recycle", "due", "check", "needs", "end", "idle")   # "end": a verifying item's end date
_SHOWN_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*)#(\d+)$")


class ConfigError(Exception):
    """A plain message for the page (never carries a secret)."""


class NoToken(ConfigError):
    """The board's token file is missing, unreadable or empty (the reason class "no token file")."""


class Unauthorized(Exception):
    pass


class HttpError(RuntimeError):
    """A read the server answered with an HTTP error; `code` is its status, 0 where there is none."""

    code = 0


class NoBatch(RuntimeError):
    """The server has no batch route (HTTP 404)."""


class StillWorking(HttpError):
    """A read given up unanswered (a timeout, a gateway's 504 or 524): the server is likely still at it."""


def read_token(path: Path) -> str:
    try:
        token = path.read_text().strip()
    except FileNotFoundError:
        raise NoToken("No stackshot token on this machine.") from None
    except OSError:
        raise NoToken("The stackshot token file could not be read.") from None
    if not token:
        raise NoToken("The stackshot token file is empty.")
    return token


def read_url_file(path: Path) -> str:
    """The address in a file (one line), checked to be a URL; ConfigError otherwise."""
    try:
        url = path.read_text().strip()
    except OSError:
        raise ConfigError("No stackshot server address on this machine.") from None
    if not url.startswith(("http://", "https://")):
        raise ConfigError("The stackshot server address is not a URL.")
    return url.rstrip("/")


def read_url(path: Path) -> str:
    """The board server's address: STACKSHOT_URL in the environment (stackshot's own override), else the file."""
    url = os.environ.get("STACKSHOT_URL", "").strip()
    if not url:
        return read_url_file(path)
    if not url.startswith(("http://", "https://")):
        raise ConfigError("The stackshot server address is not a URL.")
    return url.rstrip("/")


def board_target(board: object) -> tuple[str, str]:
    """(token, address) of a board of the boards file (itemref.Board): its own token and address, never this machine's (STACKSHOT_URL names
    the home board only). ConfigError with a plain message, NoToken when the token is the problem; never carries a secret."""
    if board.token_file is None:
        raise NoToken("No token is set for that board.")
    token = read_token(board.token_file)
    base = board.url.rstrip("/") if board.url else (read_url_file(board.url_file) if board.url_file else "")
    if not base.startswith(("http://", "https://")):
        raise ConfigError("The address of that board is not set.")
    return token, base


# ── the boards a feed reads ──────────────────────────────────────────────────
NO_ANSWER = "no answer"
REFUSED_SIGN_IN = "refused sign-in"
NO_TOKEN_FILE = "no token file"


@dataclass(frozen=True)
class Source:
    """One board a feed reads: its name (what its item ids carry), the web address its items are linked under, and `target()`, which
    gives (token, address) when called (ConfigError when this machine has no usable setup for it)."""
    name: str
    web: str
    target: Callable[[], tuple[str, str]]


def sources(home_name: str, home_token: Path, home_url: Path, home_web: str, others: dict | None = None) -> list[Source]:
    """This machine's own board first, then every board of the boards file (itemref.other_boards) in the file's order; a listed board that
    has the home board's name is the home board."""
    out = [Source(home_name, home_web, lambda: (read_token(home_token), read_url(home_url)))]
    for name, b in (others or {}).items():
        if name != home_name:
            out.append(Source(name, b.web, lambda b=b: board_target(b)))
    return out


def reason_of(exc: BaseException) -> str:
    """The class of a board's failure, as a feed shows it: no token file, refused sign-in (401, 403) or no answer (anything else)."""
    if isinstance(exc, NoToken):
        return NO_TOKEN_FILE
    if isinstance(exc, Unauthorized):
        return REFUSED_SIGN_IN
    return NO_ANSWER


def qualify(board: str, shown: str, multi: bool) -> str:
    """An item id as shown: with more than one board it always names its board (`name#7`, `name#s7`), never a bare number or letter id."""
    return f"{board}#{shown}" if multi and "#" not in shown else shown


def board_status(name: str, reason: str | None) -> dict:
    return {"name": name, "reached": reason is None, **({"reason": reason} if reason else {})}


def not_reached(*docs: object) -> list[dict]:
    """The boards a feed's answers say were not reached, once each, as {"board", "reason"} (the first reason said), in the order met."""
    out: dict[str, dict] = {}
    for doc in docs:
        rows = doc.get("boards") if isinstance(doc, dict) else None
        for b in rows if isinstance(rows, list) else []:
            if isinstance(b, dict) and b.get("reached") is False and isinstance(b.get("name"), str) and b["name"] not in out:
                out[b["name"]] = {"board": b["name"], "reason": str(b.get("reason") or NO_ANSWER)}
    return list(out.values())


def norm_lang(lang: object) -> str:
    """The UI language a client-API read is made in: "ko" or "en" (anything else is English)."""
    return "ko" if lang == "ko" else "en"


def locale_query(lang: object) -> dict:
    """The client API's `locale` parameter for a UI language. English asks for none: the read is the one stackshot always answered (English)."""
    return {"locale": "ko"} if lang == "ko" else {}


def read_in(fetch, lang: object, *args):
    """Call a client-API read `fetch(*args)`, in Korean (`locale="ko"`) when the UI is Korean; for English the call is the one it always was."""
    return fetch(*args, locale="ko") if lang == "ko" else fetch(*args)


def lang_path(path: Path | None, lang: object) -> Path | None:
    """The file a cache keeps its answer of one UI language in: the given one for English, `<name>-ko<suffix>` beside it for Korean."""
    return path.with_name(f"{path.stem}-ko{path.suffix}") if path is not None and lang == "ko" else path


def _get(url: str, token: str, path: str) -> Any:
    """One GET of a client route (blocking). Raises Unauthorized on 401 and 403, RuntimeError otherwise, with a message
    that carries neither the token nor the URL; an HTTP status is raised as HttpError."""
    req = urllib.request.Request(f"{url}{path}", headers={"Authorization": f"Bearer {token}", "User-Agent": "sala-web"})
    AT.add(req)
    try:
        with urllib.request.urlopen(req, timeout=ASK_TIMEOUT) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise Unauthorized(e.code) from None
        error = (StillWorking if e.code in (504, 524) else HttpError)(f"stackshot answered HTTP {e.code}")
        error.code = e.code
        raise error from None
    except urllib.error.URLError as e:  # the reason names the network fault (refused, reset, a timeout); no token or URL in it
        kind = StillWorking if isinstance(e.reason, TimeoutError) else RuntimeError
        raise kind(f"stackshot unreachable ({str(e.reason)[:80]})") from None
    except TimeoutError:
        raise StillWorking("stackshot unreachable (TimeoutError)") from None
    except OSError as e:
        raise RuntimeError(f"stackshot unreachable ({type(e).__name__})") from None
    except ValueError:
        raise RuntimeError("stackshot sent an unreadable answer") from None


def fetch_items(url: str, token: str, key: str, locale: str = "en") -> dict:
    """GET /client/items?key=<session> (blocking; run it in a thread). `locale` "ko" asks for the stored Korean text."""
    return _get(url, token, f"/client/items?{urllib.parse.urlencode({'key': key, **locale_query(locale)})}")


def fetch_batch(url: str, token: str, names: list[str], locale: str = "en") -> dict:
    """GET /client/items-batch?key=<a>,<b> (blocking): {"items": {name: what fetch_items answers for it}, "taken": epoch}.
    Each name is percent-encoded on its own, so a comma in one cannot split it. NoBatch when the server has no such
    route: 404, or 403 to a token it keeps to a list of routes (a token refused everywhere gets its 403 from
    fetch_items)."""
    query = "key=" + ",".join(urllib.parse.quote(n, safe="") for n in names)
    if locale == "ko":
        query += "&" + urllib.parse.urlencode(locale_query(locale))
    try:
        return _get(url, token, f"/client/items-batch?{query}")
    except Unauthorized as e:
        if e.args == (403,):
            raise NoBatch("stackshot has no batch read for this token") from None
        raise
    except HttpError as e:
        if e.code == 404:
            raise NoBatch("stackshot has no batch read") from None
        if e.code == 503:
            raise RuntimeError("stackshot has no items kept yet (HTTP 503)") from None
        raise


def item_href(shown: str) -> str:
    """The id in an item's page address, as stackshot's ghsync.href_id writes it: "<board name>#N" → "N" for every name
    ("ops#N" and the older "board#N" are both /items/<number>), a temporary "board-tmp-box#N" → "board-tmp-box-N", an
    older "sN" → "sN"."""
    m = _SHOWN_RE.match(shown)
    if not m:
        return shown
    prefix, n = m.groups()
    return f"{prefix}-{n}" if prefix.startswith("board-tmp-") else n


def shown_id(item: str) -> str:
    """An item id as the board's rows show it: a bare number is the older "board#N" form; every other form is as given."""
    return f"board#{item}" if item.isascii() and item.isdigit() else item


def item_url(web_base: str, shown: str) -> str:
    """The item's page address under the board's web address; "" when none is set (the item then carries no link)."""
    if not web_base.strip():
        return ""
    return f"{web_base.rstrip('/')}/items/{urllib.parse.quote(item_href(shown), safe='')}"


OWNER_KINDS = frozenset({"owner"})              # mover.kind that means the owner
OWNER_NEEDS = frozenset({"decision", "owner"})  # needs values that put an item in the owner's queue
MOVER_KINDS = frozenset({"session", "outside"}) | OWNER_KINDS


def waits_on_owner(needs: list[str], held: bool) -> bool:
    return not held and any(n.strip().lower() in OWNER_NEEDS for n in needs)


def waits_on_owner_by_mover(mover: dict) -> bool:
    """With stackshot's mover: it is the owner's move itself, not one he is reached through (`via`: waiting after an item)."""
    return mover.get("kind") in OWNER_KINDS and not mover.get("via")


def wait_fields(it: dict) -> dict:
    """The one rule's fields of an item, as stackshot's client API sends them, cleaned: mover {kind, who, via?}, wait (one
    of WAIT_KINDS), expected_by (epoch seconds), overdue, step. A field that is absent or malformed is left out, so an older
    stackshot's answer gives the page nothing new and it falls back to `held`."""
    out: dict = {}
    mv = it.get("mover")
    if isinstance(mv, dict) and mv.get("kind") in MOVER_KINDS:
        m = {"kind": mv["kind"], "who": str(mv.get("who") or "").strip()[:WHO_MAX]}
        if mv.get("via"):
            m["via"] = str(mv["via"]).strip()[:WHO_MAX]
        out["mover"] = m
    if it.get("wait") in WAIT_KINDS:
        out["wait"] = it["wait"]
    eb = it.get("expected_by")
    if isinstance(eb, (int, float)) and not isinstance(eb, bool) and eb > 0:
        out["expected_by"] = int(eb)
    if isinstance(it.get("overdue"), bool):
        out["overdue"] = it["overdue"]
    step = it.get("step")
    if isinstance(step, int) and not isinstance(step, bool) and step >= 0:
        out["step"] = step
    return out


def list_fields(it: dict) -> dict:
    """The row's `state` (doing, queued, your-call, your-step, outside, blocked, parked, verifying; passed on as a short
    string, the page decides what an unknown one means) and, once stackshot sends it, its `list` (one of LISTS): the page
    groups the items by them. An absent or malformed one is left out, so the page falls back to `state`, then
    to Waiting."""
    out: dict = {}
    st = it.get("state")
    if isinstance(st, str) and st.strip():
        out["state"] = st.strip()[:STATE_MAX]
    if it.get("list") in LISTS:
        out["list"] = it["list"]
    return out


def parse_items(body: object, web_base: str, board: str = "", multi: bool = False) -> list[dict]:
    """The items of one session's answer, in the page's shape: waiting ones first, then the rest, held ones last (the page
    groups them by `state` or `list`). With more than one board (`multi`) each item carries its `board` and its id names it (`qualify`)."""
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list):
        raise RuntimeError("stackshot sent an unexpected answer")
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        shown = str(it.get("shown") or it.get("gid") or "").strip()
        if not shown:
            continue
        shown = qualify(board, shown, multi)
        raw = it.get("needs")
        needs = [n for n in raw if isinstance(n, str)] if isinstance(raw, list) else []
        held = bool(it.get("held"))
        fields = {**wait_fields(it), **list_fields(it)}
        waiting = waits_on_owner_by_mover(fields["mover"]) if "mover" in fields else waits_on_owner(needs, held)
        out.append({"id": shown, "subject": str(it.get("subject") or "").strip()[:SUBJECT_MAX], "needs": needs,
                    "waiting": waiting, "held": held, "url": item_url(web_base, shown), **({"board": board} if multi else {}), **fields})
    out.sort(key=lambda i: (i["held"], not i["waiting"]))  # a stable sort: the server's order within each group
    return out


def session_entry(items: list[dict]) -> dict:
    return {"items": items, "waiting": sum(1 for i in items if i["waiting"])}


class _Read:
    """One board's round: `sessions` (session -> items, None where its read failed), the exception of a failed read per session, and
    `config` when this machine has no usable setup for the board (nothing was asked then)."""

    def __init__(self, sessions: dict, errors: dict, config: ConfigError | None = None):
        self.sessions, self.errors, self.config = sessions, errors, config

    def reason(self) -> str | None:
        """None when the board answered (a session or two failing leaves it reached), else the class of why it did not."""
        if self.config is not None:
            return reason_of(self.config)
        errs = list(self.errors.values())
        if any(isinstance(e, Unauthorized) for e in errs):
            return REFUSED_SIGN_IN
        return NO_ANSWER if errs and len(errs) == len(self.sessions) else None


async def _in_daemon_thread(fn, *args):
    """asyncio.to_thread for a call that may block for ASK_TIMEOUT: a daemon thread, so a restart does not wait."""
    loop = asyncio.get_running_loop()
    done = loop.create_future()

    def settle(value, error):
        if not done.done():
            done.set_exception(error) if error is not None else done.set_result(value)

    def run():
        try:
            out = (fn(*args), None)
        except BaseException as e:
            out = (None, e)
        with contextlib.suppress(RuntimeError):   # the loop has closed: nobody waits any more
            loop.call_soon_threadsafe(settle, *out)

    threading.Thread(target=run, daemon=True, name="board-read").start()
    return await done


async def _ask(fetch, lang: object, *args):
    """One read in a thread. A read the server has not answered (StillWorking) is waited out until ASK_TIMEOUT after it
    was sent, so the next one does not pile on it; any unexpected error becomes a RuntimeError naming its type only."""
    sent = asyncio.get_running_loop().time()
    try:
        return await _in_daemon_thread(read_in, fetch, lang, *args)
    except StillWorking:
        await asyncio.sleep(max(0.0, sent + ASK_TIMEOUT - asyncio.get_running_loop().time()))
        raise
    except (Unauthorized, RuntimeError):
        raise
    except Exception as e:  # never str(e): an unexpected error could carry anything
        raise RuntimeError(f"board could not be read ({type(e).__name__})") from None


class BoardCache:
    """Every live session's items, read only when `get` is called: served at once from the last good answer (kept in
    memory and in a file under the state dir, so a restart has it too) and, once that is `period` old, read again in one
    round. One round runs at a time, whatever the language, with one request unanswered at a time; a caller that asks
    while it runs shares it. A read the server has not answered (StillWorking) is waited out until ASK_TIMEOUT after it
    was sent. A session whose read fails keeps its last answer while the others are refreshed; a round in which nothing
    could be read keeps everything, adds an error and is retried after a period. The file holds the items as text (ids,
    subjects, needs, urls), never the token. `peek` gives the kept answer and reads nothing.

    A round asks `batch` for all the names; a server without that route is asked `fetch` once per session. A caller that
    gives its own `fetch` and no `batch` gets `fetch` alone.

    More than one board (`sources`: this machine's own and every one of the boards file, `sources()` above) are each asked, one after
    the other failing alone: every item carries its `board` and an id that names it (`name#7`), and the answer says per board
    whether it was reached ("boards": [{"name", "reached", "reason"?}], the reason a class: no answer, refused sign-in, no token file).
    A board not reached keeps its last answer's items; its status is the word. No round of several boards is a failure: the statuses are the answer."""

    def __init__(self, token_path: Path, url_path: Path, web_base: str, state_path: Path | None = None,
                 fetch=fetch_items, sources: Callable[[], list[Source]] | None = None,
                 period: float = TTL, batch=None):
        self.token_path = token_path
        self.url_path = url_path
        self.web_base = web_base
        self.fetch = fetch
        self.batch = batch
        self.period = period
        self._round = asyncio.Lock()        # English and Korean are kept apart but never read at once
        self._sources = sources or (lambda: [Source("", web_base, lambda: (read_token(token_path), read_url(url_path)))])
        self._state_path = state_path
        self._swr = self._new_swr("en")     # the English answer; the Korean one is made at the first Korean read (`_for`)
        self._swr_ko: SWR.Revalidating | None = None

    def _new_swr(self, lang: str) -> SWR.Revalidating:
        return SWR.Revalidating(lang_path(self._state_path, lang), self.period, self.period, {"sessions": {}},
                                valid=lambda d: isinstance(d.get("sessions"), dict))

    def _for(self, lang: object) -> SWR.Revalidating:
        """The answer kept for a UI language: each language has its own, so a Korean page never gets the English text (or the reverse)."""
        if lang != "ko":
            return self._swr
        if self._swr_ko is None:
            self._swr_ko = self._new_swr("ko")
        return self._swr_ko

    async def get(self, names: list[str], lang: str = "en", wait: bool = False) -> dict:
        """The kept answer, a round started when one is due and none runs. `wait`: a running round is waited for,
        WAIT_MAX at most."""
        names = list(dict.fromkeys(n for n in names if isinstance(n, str) and n))
        swr = self._for(lang)
        out = swr.serve(lambda: self._refresh(names, lang, swr))
        if wait and swr.running:
            await swr.settled(WAIT_MAX)
            out = swr.peek()
        return out

    def peek(self, lang: str = "en") -> dict:
        """The kept answer; nothing is read."""
        return self._for(lang).peek()

    async def _read(self, src: Source, names: list[str], multi: bool, lang: str = "en") -> _Read:
        """One board's items for `names`: the one place the board is asked."""
        try:
            token, url = src.target()
        except ConfigError as e:
            return _Read({}, {}, e)

        def answered(asked: str, body: object) -> tuple[str, list[dict] | None, BaseException | None]:
            try:
                return asked, parse_items(body, src.web, src.name, multi), None
            except Exception as e:
                if not isinstance(e, RuntimeError):
                    e = RuntimeError(f"board could not be read ({type(e).__name__})")
                return asked, None, e

        rows: list[tuple[str, list[dict] | None, BaseException | None]] = []   # one per name asked, in `names` order
        batch = self.batch or (fetch_batch if self.fetch is fetch_items else None)
        if batch:
            for at in range(0, len(names), BATCH_MAX):
                chunk = names[at:at + BATCH_MAX]
                try:
                    body = await _ask(batch, lang, url, token, chunk)
                except NoBatch:
                    break
                except (Unauthorized, RuntimeError) as e:
                    rows += [(n, None, e) for n in chunk]
                    continue
                kept = body.get("items") if isinstance(body, dict) else None
                kept = kept if isinstance(kept, dict) else {}
                rows += [answered(n, kept.get(n)) for n in chunk]   # keyed by the board's names
        for n in names[len(rows):]:   # all of them without a batch read, the rest after a 404 or 403
            try:
                rows.append(answered(n, await _ask(self.fetch, lang, url, token, n)))
            except (Unauthorized, RuntimeError) as e:
                rows.append((n, None, e))
        return _Read({n: items for n, items, _ in rows}, {n: e for n, _, e in rows if e is not None})

    @staticmethod
    def _message(e: BaseException) -> str:
        return REFUSED if isinstance(e, Unauthorized) else (str(e) or "board could not be read")

    async def _refresh(self, names: list[str], lang: str = "en", swr: SWR.Revalidating | None = None) -> dict:
        async with self._round:
            srcs = self._sources()
            multi = len(srcs) > 1
            reads = [await self._read(src, names, multi, lang) for src in srcs]
        prev = (swr or self._swr).state.get("sessions") or {}
        if not multi:
            r = reads[0]
            if r.config is not None:
                raise SWR.Failed(str(r.config))
            sessions: dict[str, dict] = {}
            for name in names:
                items = r.sessions.get(name)
                if items is None:
                    if name in prev:
                        sessions[name] = prev[name]  # the last answer stands for a session whose read failed
                else:
                    sessions[name] = session_entry(items)
            errors = [self._message(e) for e in r.errors.values()]
            if REFUSED in errors:
                raise SWR.Failed(REFUSED)
            if errors and len(errors) == len(names):
                raise SWR.Failed(errors[0])
            out: dict = {"sessions": sessions}
            if errors:
                out["partial"] = len(errors)  # how many sessions kept their earlier answer this round
            return out
        merged: dict[str, list[dict]] = {n: [] for n in names}
        statuses = []
        partial = 0
        for src, r in zip(srcs, reads):
            statuses.append(board_status(src.name, r.reason()))
            for name in names:
                items = r.sessions.get(name)
                if items is None:   # not read: this board's items of the last answer stand
                    items = [i for i in ((prev.get(name) or {}).get("items") or []) if isinstance(i, dict) and i.get("board") == src.name]
                    partial += 1 if r.config is None and r.reason() is None else 0
                merged[name].extend(items)
        for items in merged.values():
            items.sort(key=lambda i: (i["held"], not i["waiting"]))
        out = {"sessions": {n: session_entry(items) for n, items in merged.items()}, "boards": statuses}
        if partial:
            out["partial"] = partial
        return out
