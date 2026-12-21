"""One board item, read for the v3 item panel: `GET /api/v3/item/<key>`.

The route reads stackshot's `GET /client/items/<key>` (the same call helper, token and address files as the other board reads: projpick.py's
`_request`) and hands the page the item's eleven fields and nothing else:

  key, title, state, mover, needs, ask, step, brief, description, canvases ([{number, title, url}]), updated

The read is tolerant. A field the board leaves out, or sends as the wrong kind of value, is an empty value ("" or an empty list); a field
this module does not know is dropped, so a newer board never widens what the browser gets. The board's token goes only in the request
header (projpick.py) and is in nothing built here.

The key is checked before it is put in a URL: digits only, no leading zero, at most 9 of them. Anything else is refused with no
request to the board.

`?ref=<reference>` names the item's board (itemref.py: `pier#s7`, `s7`, `name#7`; its number is the key). Without it the key is read
on this machine's board, as before. The reference is read once, there; the board it names is asked with that board's own address and
token, and a cached copy is kept per board and id, so two boards never share an entry. A reference that names no board sala can read is a
404 with no request (never another board's item); a malformed one is a 400 with none. An item of another listed board is answered with one more
key, `board` (that board's name), so the sheet's canvas cards keep the board; an item of the home board has no such key.

Answers, as (HTTP status, body):
  - 200 the item; a read of the same key less than TTL ago is served from memory, with no second request;
  - a failed read (the board unreachable, slow, refusing this machine's token, or answering an error or a body that is no item) is
    answered with the last good copy of that key, plus `"stale": true`, while that copy is no older than STALE_MAX; with none, 502 and one
    short sentence (never a trace);
  - 404 when the board says there is no such item (its copy is dropped); 400 for a key that is not valid.
"""

from __future__ import annotations

import re
import threading
import time
import urllib.parse
import weakref
from pathlib import Path

from . import board as B
from . import itemref as IR
from . import projpick as PP
from . import tapanswer as TAP

TTL = 15.0            # a read of one key is reused this long (seconds)
STALE_MAX = 600.0     # a failed read answers the last good copy this long
REFUSED = "stackshot refused this machine's token (HTTP 401)"
TIMEOUT = 3.0         # the board read's own timeout
KEEP = 200            # keys kept in memory; the oldest goes first
KEY_RE = re.compile(r"[1-9][0-9]{0,8}")
TEXT_MAX = 20000
SHORT_MAX = 300
LINKS_MAX = 50
FIELDS = ("key", "title", "state", "mover", "needs", "ask", "step", "brief", "description", "canvases", "updated")


def _sentence(rep: PP.Reply, what: str, gone: str) -> tuple[int, str]:
    """(HTTP status for the page, a plain sentence) for a call that did not give a 200. `what` is the action, `gone` the words
    for a 404. Stackshot's own message is added when it is one short line."""
    s = rep.status
    if s == -1:
        return 502, rep.error
    if s == 401:
        return 502, REFUSED
    if s == 0:
        return 502, rep.error or "stackshot could not be reached"
    msg = rep.error if isinstance(rep.data, dict) else ""
    extra = f" (stackshot says: {msg})" if msg and len(msg) <= 160 and "\n" not in msg else ""
    if s == 403:
        return 403, f"stackshot does not let this page {what}: it accepts that only from sala on the machine that runs the agents" + extra
    if s == 404:
        return 404, gone + extra
    if s == 400:
        return 400, f"stackshot did not accept that request to {what}" + extra
    return 502, f"stackshot answered HTTP {s}" + extra


def valid_key(raw: object) -> str | None:
    """The key when it is an item number (digits, no leading zero, 1 to 9 of them), else None."""
    return raw if isinstance(raw, str) and KEY_RE.fullmatch(raw) else None


def _text(v: object, n: int) -> str:
    return v.strip()[:n] if isinstance(v, str) else ""


def _links(raw: object) -> list[dict]:
    out: list[dict] = []
    for c in raw if isinstance(raw, list) else []:
        if not isinstance(c, dict):
            continue
        n = c.get("number")
        n = n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else (int(n) if isinstance(n, str) and KEY_RE.fullmatch(n) else 0)
        url = _text(c.get("url"), 500)
        if not url.startswith(("http://", "https://", "/")) or url.startswith("//"):
            url = ""
        if n or url:
            out.append({"number": n, "title": _text(c.get("title"), SHORT_MAX), "url": url})
        if len(out) >= LINKS_MAX:
            break
    return out


def _options(raw: object) -> list[str]:
    """The labels of the options a decision offers (`ask_options` of the board's item read, strings or {label}); [] when the board sends none."""
    out: list[str] = []
    for o in raw if isinstance(raw, list) else []:
        label = _text(o.get("label") if isinstance(o, dict) else o, SHORT_MAX)
        if label and label not in out:
            out.append(label)
    return out[:12]


def parse(body: object, asked: str, tap: bool = False) -> dict | None:
    """The panel's eleven fields of one board answer, or None when the answer is no item at all (not a JSON object). `asked` stands in for
    a missing or odd `key`."""
    if not isinstance(body, dict):
        return None
    key = body.get("key")
    updated = body.get("updated")
    # a card that can be tapped (tapanswer.py, SALA_CHAT_TAP_ANSWER) also needs the ask's reference and its options; with the flag off the eleven fields are all there is
    more = {"ask_ref": _text(body.get("ask_ref"), 400), "options": _options(body.get("ask_options"))} if tap else {}
    return {
        **more,
        "key": str(key) if isinstance(key, int) and not isinstance(key, bool) else (_text(key, 80) or asked),
        "title": " ".join(_text(body.get("title"), SHORT_MAX).split()),
        "state": _text(body.get("state"), 80),
        "mover": _text(body.get("mover"), SHORT_MAX),
        "needs": _text(body.get("needs"), SHORT_MAX),
        "ask": _text(body.get("ask"), TEXT_MAX),
        "step": _text(body.get("step"), TEXT_MAX),
        "brief": _text(body.get("brief"), TEXT_MAX),
        "description": _text(body.get("description"), TEXT_MAX),
        "canvases": _links(body.get("canvases")),
        "updated": updated if isinstance(updated, (int, float)) and not isinstance(updated, bool) else _text(updated, 80),
    }


def _on(item: dict, route: IR.Route) -> dict:
    """A copy of `item` for the browser. An item of another listed board also carries `board`, that board's name, so the sheet's canvas cards open
    `mockup/<board>/<n>`; an item of the home board carries no such key and the answer is the eleven fields as before."""
    return {**item, "board": route.board.name} if route.board is not None else dict(item)


class ItemReader:
    """Reads one item at a time (blocking: run it in a thread) and keeps each item's last good answer in memory, under its board and id."""

    def __init__(self, token_path: Path, url_path: Path, now=time.monotonic):
        self.token_path, self.url_path, self._now = token_path, url_path, now
        self._good: dict[tuple[str, ...], tuple[float, dict]] = {}   # (board, id), and "ko" after them for the Korean text of the same item
        self._lock = threading.Lock()
        self._flight: weakref.WeakValueDictionary = weakref.WeakValueDictionary()   # one lock per key while a read of it is on its way: a second reader of the key waits for the first, then takes its copy

    def _get(self, route: IR.Route, path: str | None = None, timeout: float | None = None, lang: str = "en") -> PP.Reply:
        """One GET of the route's board: the item (`path` None) or another client path of the same board (previewpanel.py). `lang` "ko" asks for the item's stored Korean text."""
        query = B.locale_query(lang) if path is None else None
        path = path or "items/" + urllib.parse.quote(route.id, safe="")
        timeout = TIMEOUT if timeout is None else timeout
        if route.board is None:
            return PP._request(self.token_path, self.url_path, "GET", path, query or None, None, timeout)
        return PP.board_get(route.board, path, query or None, timeout)

    def route_of(self, ref: object, home: bool = False) -> IR.Route | None | str:
        """Where a reference is read: its Route; None when it names no board sala can read; "bad" when it is no reference. No reference is the home board."""
        if ref is None:
            return IR.Boards().route(IR.Ref("", "", 0))
        r = IR.parse(ref)
        if r is None:
            return "bad"
        return IR.Route(None, f"{r.letter}{r.number}", r, "") if home and r.letter and not r.board else IR.boards().route(r)

    def owner_step(self, item_id: str, other_board: bool) -> str | None:
        """The owner's step line of an item on the Your move list, read now (blocking), for the notifier (notify.py); None when it cannot be read
        or the item is no longer the owner's move. `other_board`: the id names a board of the boards file, else it is this machine's own."""
        r = IR.parse(item_id)
        if r is None:
            return None
        route = IR.boards().route(r) if other_board else IR.Route(None, f"{r.letter}{r.number}" if r.letter else r.shown, r)
        if route is None:
            return None
        rep = self._get(route)
        if rep.status != 200 or not isinstance(rep.data, dict) or rep.data.get("state", "your-move") != "your-move":
            return None
        step = rep.data.get("step")
        return step if isinstance(step, str) else None

    def read(self, key: object, ref: object = None, home: bool = False, lang: str = "en", fresh: bool = False) -> tuple[int, dict]:
        """(status, body) for the route. Never raises. `key` is the item's number; `ref` (optional) the reference as written (itemref.py),
        which names the board and must carry the same number. `home`: the reference is an id the home board itself lists (`s9`): it is read
        on this machine's board by that exact id, whatever the boards file says of its letter."""
        k = valid_key(key)
        if k is None:
            return 400, {"ok": False, "error": "The item key is a number."}
        if ref is None:
            route = IR.Boards().route(IR.Ref("", "", int(k)))
        else:
            r = IR.parse(ref)
            if r is None or str(r.number) != k:
                return 400, {"ok": False, "error": "The item reference is not valid."}
            route = IR.Route(None, f"{r.letter}{r.number}", r, "") if home and r.letter and not r.board else IR.boards().route(r)
            if route is None:
                return 404, {"ok": False, "error": "That item was not found on this board."}
        ck = route.key + ("ko",) if lang == "ko" else route.key   # the kept answer is of one language
        now = self._now()
        with self._lock:
            hit = self._good.get(ck)
            if hit and not fresh and now - hit[0] < TTL:   # `fresh`: a card whose answer was refused as stale reads the ask again, not the copy
                return 200, _on(hit[1], route)
            gate = self._flight.get(ck)
            if gate is None:
                gate = self._flight[ck] = threading.Lock()
        with gate:   # the sheet and a row's words ask for the same item together: the board is read once, the other reader takes that copy
            with self._lock:
                late = self._good.get(ck)
            if late and late is not hit and (late[0] >= now if fresh else self._now() - late[0] < TTL):
                return 200, _on(late[1], route)
            return self._read_board(route, ref, ck, lang, now, hit)

    def _read_board(self, route: IR.Route, ref: object, ck: tuple[str, ...], lang: str, now: float, hit: tuple[float, dict] | None) -> tuple[int, dict]:
        rep = self._get(route, lang=lang)
        item = parse(rep.data, route.ref.shown, TAP.enabled()) if rep.status == 200 else None
        if item is not None:
            with self._lock:
                self._good.pop(ck, None)
                self._good[ck] = (now, item)
                while len(self._good) > KEEP:
                    self._good.pop(next(iter(self._good)))
            return 200, _on(item, route)
        if rep.status == 404:
            with self._lock:
                self._good.pop(ck, None)
            return 404, {"ok": False, "error": "That item was not found on this board." if ref is not None else "That item is not on the board."}
        if hit and now - hit[0] <= STALE_MAX:
            return 200, {**_on(hit[1], route), "stale": True}
        if rep.status == 200:
            return 502, {"ok": False, "error": "stackshot sent an unexpected answer"}
        status, msg = _sentence(rep, "read the item", "That item is not on the board.")
        return (502 if status != 404 else 404), {"ok": False, "error": msg}
