"""A board item reference, parsed once, and the board it belongs to.

A reference is a bare number (`7`), a letter id (`s7`), `<board name>#7` or `<board name>#s7`. It
names a board as much as a number, and sala has more than one board to read: the one its token and address files point at (the home
board) and any other listed in the boards file. Reading a reference by its number alone shows another board's item under the right label.

`parse(text)` is the one reader of the text (None for anything else, so a malformed reference never reaches a request). `Boards.route`
says where a parsed reference is read and linked:

  - a bare number, or a name that is no listed board and has no letter (`<name>#7`, as the home board's own name): the home board; a named
    one is asked as `name#7`, so the home board itself refuses a name that is not its own (a 404, never another item);
  - a listed board's name (`pier#s7`, `pier#7`): that board, with its own address and token;
  - a bare letter id (`s7`): the board that lists the letter (`letters = ["s"]`), none otherwise;
  - anything else (`other#s7` with no such board listed): no route. Nothing is asked, and the page says the item is not on this board.

The boards file is TOML, `SALA_WEB_BOARDS` or `$XDG_CONFIG_HOME/stackshot/boards.toml`; no file is no other board:

    [boards.pier]
    url_file = "~/.config/stackshot/pier.url"      # or url = "https://pier.example.test"
    token_file = "~/.config/stackshot/pier.token"
    web = "https://pier.example.test"              # where an item's page is linked (<web>/items/<id>); none: no link
    letters = ["s"]                                    # optional: bare letter ids (`s7`) that belong to this board

The tokens are only ever sent as the request's header (projpick.py) and are in no value built here.
"""

from __future__ import annotations

import os
import re
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

REF_RE = re.compile(r"(?:([A-Za-z][A-Za-z0-9_-]{0,39})#)?([a-z])?([1-9][0-9]{0,8})")
NAME_RE = re.compile(r"[a-z][a-z0-9_-]{0,39}")


@dataclass(frozen=True)
class Ref:
    board: str     # the board name as written, lowercase; "" when none was written
    letter: str    # "s" of `s7`; "" for a plain number
    number: int

    @property
    def shown(self) -> str:
        return (f"{self.board}#" if self.board else "") + f"{self.letter}{self.number}"


def parse(text: object) -> Ref | None:
    """The reference in `text`, or None when it is none (no leading zero, at most 9 digits, no white space or other character)."""
    m = REF_RE.fullmatch(text) if isinstance(text, str) and text.isascii() else None
    return Ref((m.group(1) or "").lower(), m.group(2) or "", int(m.group(3))) if m else None


def resolve(item: str, ids) -> str:
    """The id among `ids` (lowercase, `board#N` or `board#sN`) that the written reference `item` names, else `item` lowercased. `s7` names `pier#7` when `s` is the first letter
    of that board's name or one the boards file lists for it; `pier#s7` and `pier#7` name each other. Only one id may fit: no fit, or two, leaves `item` as written."""
    item = str(item or "").lower()
    ref = parse(item)
    if ref is None or item in ids or not (ref.board or ref.letter):
        return item
    others = other_boards()
    fit = []
    for i in ids:
        o = parse(i)
        if o is None or not o.board or o.number != ref.number or (ref.board and ref.board != o.board) or (o.letter and ref.letter and o.letter != ref.letter):
            continue
        if not ref.board and not (ref.letter == o.board[0] or ref.letter in getattr(others.get(o.board), "letters", ())):
            continue
        fit.append(i)
    return fit[0] if len(fit) == 1 else item


@dataclass(frozen=True)
class Board:
    name: str
    web: str = ""
    url: str = ""
    url_file: Path | None = None
    token_file: Path | None = None
    letters: tuple[str, ...] = ()


@dataclass(frozen=True)
class Route:
    board: Board | None    # None: the home board
    id: str                # what the board's client API is asked for (`7`, `s7`, `name#7`)
    ref: Ref
    web: str = ""          # the web address the item's page is linked under, "" when none is known

    @property
    def key(self) -> tuple[str, str]:
        """What a cached copy is kept under: the board and the id asked of it, so two boards never share an entry."""
        return (self.board.name if self.board else "", self.id)

    def page_url(self) -> str:
        if not self.web.strip():
            return ""
        r = self.ref
        page = f"{r.letter}{r.number}" if r.letter else str(r.number)
        return f"{self.web.rstrip('/')}/items/{urllib.parse.quote(page, safe='')}"


class Boards:
    def __init__(self, others: dict[str, Board] | None = None, home_web: str = ""):
        self.others = others or {}
        self.home_web = home_web

    def route(self, ref: Ref) -> Route | None:
        other = self.others.get(ref.board) if ref.board else None
        if other is not None:
            return Route(other, f"{ref.letter}{ref.number}" if ref.letter else f"{ref.board}#{ref.number}", ref, other.web)
        if not ref.board and ref.letter:
            owner = next((b for b in self.others.values() if ref.letter in b.letters), None)
            return Route(owner, f"{ref.letter}{ref.number}", ref, owner.web) if owner else None
        if ref.letter:
            return None          # `name#s7` of a board that is not listed: a letter id is only the listed board's own
        return Route(None, f"{ref.board}#{ref.number}" if ref.board else str(ref.number), ref, self.home_web)


_loaded: dict[str, tuple[tuple[int, int], dict[str, Board]]] = {}


def _config_home() -> Path:
    v = os.environ.get("XDG_CONFIG_HOME")
    return Path(v) if v else Path.home() / ".config"


def _file() -> Path:
    v = os.environ.get("SALA_WEB_BOARDS")
    return Path(v).expanduser() if v else _config_home() / "stackshot" / "boards.toml"


def _path(v: object) -> Path | None:
    return Path(v).expanduser() if isinstance(v, str) and v.strip() else None


def other_boards(path: Path | None = None) -> dict[str, Board]:
    """The boards file's tables, by name; {} when there is no file or it does not parse. Read again when the file changes."""
    import tomllib
    p = path or _file()
    try:
        st = p.stat()
        stamp = (st.st_mtime_ns, st.st_size)
        hit = _loaded.get(str(p))
        if hit and hit[0] == stamp:
            return hit[1]
        with open(p, "rb") as f:
            doc = tomllib.load(f)
    except (OSError, ValueError):
        return {}
    out: dict[str, Board] = {}
    tables = doc.get("boards")
    for name, t in (tables.items() if isinstance(tables, dict) else []):
        if not isinstance(name, str) or not NAME_RE.fullmatch(name) or not isinstance(t, dict):
            continue
        letters = t.get("letters")
        out[name] = Board(name, str(t.get("web") or "").strip().rstrip("/"), str(t.get("url") or "").strip().rstrip("/"),
                          _path(t.get("url_file")), _path(t.get("token_file")),
                          tuple(x for x in letters if isinstance(x, str) and re.fullmatch(r"[a-z]", x)) if isinstance(letters, list) else ())
    _loaded[str(p)] = (stamp, out)
    return out


def boards(home_web: str = "") -> Boards:
    return Boards(other_boards(), home_web)


def other_board_ref(item: str) -> dict:
    """{"ref": item} for an id that names another board of the boards file (`pier#7`), else {}: what the Your move list's rows carry (yourmove.py) and the in-progress rows (panelrows.py), so a
    card of another board is read on that board by the page and never as the home board's item of the same number. A home id carries none."""
    ref = parse(item)
    route = boards().route(ref) if ref and ref.board else None
    return {"ref": item} if route and route.board is not None else {}
