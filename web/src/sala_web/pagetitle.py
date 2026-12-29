"""The tab's title and icon of each page, as the server sends them. Every title comes from `whole`, in the form of the
address the page is served on
(config.on_stackshot): on sala's own, the page's name then the app's (the i18n key app.tab.title, in the saved
language); on stackshot's,
"<page> - stackshot", or "<page> - <board> - stackshot" for a page of a board. The page's script says the same words
after an in-page move
(static/app.js setTitle, from the <html>'s data-title-end); this is the copy for the first paint.

A title says nothing the page would not: a job's name is the owner's (routes_jobs.py), a view Advanced keeps back is titled as the one the page
draws in its place (static/v3-advanced.js), and of a board page only what its address holds is said (its items and canvases are the board's, which
answers for who may see them).

A name is (i18n key, its placeholders), or the text itself (a session's name, a job's)."""

from __future__ import annotations

import html
import json
import re
from functools import lru_cache
from urllib.parse import parse_qs
from pathlib import Path
from urllib.parse import unquote

from . import lanestate as LS
from . import profile as PF
from . import sessionref as SR
from . import sessions as S
from .config import board_url, chat_session, on_stackshot

Name = str | tuple[str, dict]

LANE_WORDS = {"api": "metered", "sdk": "sdk", "aws-platform": "aws-platform", "bedrock": "bedrock"}   # static/shared.js LANE_LABEL
_BOARD_WORDS = {"closed": "v3.board.done", "open": "v3.board.open", "projects": "app.tab.projects", "canvas": "v3.board.canvas", "runners": "app.tab.runners",
                "audits": "app.tab.audits", "search": "app.tab.search"}   # static/app.js BOARD_WORDS
_BOARD_HOME: Name = ("v3.menu.board", {})

SALA_FORM = "{page} \u00b7 sala"   # for the pages with no i18n table (the sign-in pages); app.tab.title says the same
STACKSHOT_END = " - stackshot"
# stackshot's tab icon (its check on the dark tile), inline like sala's own, so no address it is served at has to hold
# the file
STACKSHOT_ICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E"
                  "%3Crect width='64' height='64' rx='14' fill='%231f1f21'/%3E"
                  "%3Cpath d='M15 34l12 12 22-26' fill='none' stroke='%23f0a06a' stroke-width='8' "
                  "stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E")
# the installed app on stackshot's address: these keys replace the manifest file's, its identity keys (id, start_url,
# scope) never. The icons are the tab icon (full-bleed for "maskable": the launcher cuts its own shape) and the home
# screen's
_APP_SVG = STACKSHOT_ICON.replace("viewBox", "width='512' height='512' viewBox")
STACKSHOT_APP = {"name": "stackshot", "short_name": "stackshot", "icons": [
    {"src": _APP_SVG, "sizes": "any", "type": "image/svg+xml"},
    {"src": "static/icons/stackshot-apple-touch-icon.png", "sizes": "180x180", "type": "image/png"},
    {"src": _APP_SVG.replace(" rx='14'", ""), "sizes": "any", "type": "image/svg+xml", "purpose": "maskable"}]}
# static/sw.js's name and icon of a notification; an image there cannot be SVG
_WORKER_APP = 'const APP = { name: "sala", icon: "static/icons/icon-192.png" };'
_STACKSHOT_WORKER_APP = 'const APP = { name: "stackshot", icon: "static/icons/stackshot-apple-touch-icon.png" };'
_ICON_LINK = re.compile(r'<link rel="icon" href="data:image/svg\+xml,[^"]*">')
_TOUCH_ICON = re.compile(r"static/icons/(apple-touch-icon\.png)")
# where static/'s pages say sala at the top
_NAMES = (('<span class="v3-home-word">sala</span>', '<span class="v3-home-word">stackshot</span>'),
    ("<span>sala</span></a>", "<span>stackshot</span></a>"),
          ('aria-label="sala, back to chat" data-i18n-aria-label="v3.bar.home"',
              'aria-label="stackshot, back to chat" data-i18n-aria-label="v3.bar.homeSite"'))


def whole(page: str, board: str = "", form: str = SALA_FORM) -> str:
    """The whole title of the page named `page`, of the board `board` ("" for a page of none). `form`: sala's own, with
    "{page}" in it."""
    if on_stackshot():
        return " - ".join(p for p in (page, board) if p) + STACKSHOT_END if page else "stackshot"
    return form.replace("{page}", page) if page and form else "sala"


def head(page: str) -> str:
    """The <title>, and on stackshot's address the icon, of a page that is written here and not filled from static/ (the
    sign-in pages)."""
    icon = f'<link rel="icon" href="{STACKSHOT_ICON}">' if on_stackshot() else ""
    return f"<title>{html.escape(whole(page))}</title>{icon}"


def as_site(page_html: str) -> str:
    """A page of static/ with the name and icons of the address it is served on: as written on sala's own, stackshot's
    on stackshot's (the tab icon, the home
    screen's, and the name and mark at the top of the page)."""
    if not on_stackshot():
        return page_html
    page_html = _ICON_LINK.sub(lambda m: f'<link rel="icon" href="{STACKSHOT_ICON}">', page_html)
    page_html = _TOUCH_ICON.sub(r"static/icons/stackshot-\1", page_html)
    page_html = page_html.replace('src="static/icons/icon-192.png', 'src="static/icons/stackshot-apple-touch-icon.png')
    for old, new in _NAMES:
        page_html = page_html.replace(old, new)
    return page_html


def worker_as_site(script: str) -> str:
    """static/sw.js as served on stackshot's address: its notifications carry stackshot's name and icon."""
    return script.replace(_WORKER_APP, _STACKSHOT_WORKER_APP)


@lru_cache(maxsize=8)
def _table(path: Path, mtime_ns: int) -> dict[str, str]:
    src = path.read_text(encoding="utf-8")
    return json.loads(src[src.index("{", src.index("window.")):src.rindex("}") + 1])


def _words(static: Path, lang: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for name in dict.fromkeys(("i18n-en.js", f"i18n-{lang}.js")):
        try:
            out.update(_table(static / name, (static / name).stat().st_mtime_ns))
        except (OSError, ValueError):
            pass
    return out


def tab(static: Path, lang: str, name: Name, board: str = "") -> str:
    """The whole title, as app.js writes it; the app's name alone when there is no page name (or no table)."""
    words = _words(static, lang)
    if isinstance(name, tuple):
        key, values = name
        name = words.get(key, "")
        for k, v in values.items():
            name = name.replace("{" + k + "}", str(v))
    return whole(name, board, words.get("app.tab.title", ""))


def page(path: str, query: str, *, owner: bool, advanced: bool, registry: Path, lanes: list[dict]) -> Name:
    """The name of the page at `path` (under the app's root, no leading slash needed) with `query` as sent. `advanced`: the saved switch, the
    owner's only. `lanes`: the lane table as held (lanenames.py)."""
    head, _, rest = path.strip("/").partition("/")
    fallback: Name = PF.chat_name(registry) if chat_session() else ("common.overview", {})   # address.js `fallback`: what names no view opens this
    if head == "chat":
        return fallback
    if head == "s":
        return _session(rest, registry)
    if head == "overview":
        # the page sends an account with no Usage analysis to the Agents page
        return ("common.overview", {}) if owner else ("ui.ov.agents", {})
    if head == "agents":
        return ("ui.ov.agents", {}) if advanced or not owner else ("common.overview", {})
    if head == "machines":
        return ("common.machines", {}) if advanced else fallback
    if head == "usage":
        return ("v3.menu.usage", {}) if owner else fallback
    if head == "lane":
        return ("app.laneTitle", {"name": _lane(rest, lanes)}) if advanced else fallback
    if head == "new":
        return ("ui.newSession", {}) if advanced else fallback
    if head == "side":
        return ("ui.ns.quick", {}) if advanced else fallback
    if head in ("search", "find"):
        return ("common.search", {})
    if head == "shell":   # the terminal page: the session it names (the owner's route)
        return parse_qs(query).get("arg", [""])[0] or ("ui.hdr.terminal", {})
    if head == "harness":
        return ("ui.hx.title", {})
    if head == "jobs":
        job = rest.partition("/")[0]
        return job if job and owner else ("jobs.title", {})
    if head == "board" and board_url():
        return _board(query) or fallback
    return fallback


def _session(ref: str, registry: Path) -> Name:
    row = SR.find(S.load_registry_rows(registry), ref)
    if row:
        return row.get("name") or ("app.tab.session", {})
    return ("app.tab.session", {}) if SR.HEX_PREFIX.fullmatch(ref) else ref


def _lane(code: str, lanes: list[dict]) -> str:
    code = LS.RENAMED.get(code, code)
    return LANE_WORDS.get(code) or next((r["display"].lower() for r in lanes if r["code"] == code), code)


def _board_path(query: str) -> tuple[str, list[str]] | None:
    """(the board's name in the path, or "" for none; what follows it) of `board?<query>`; None when the query is no
    path of the board (address.js `src`)."""
    payload = re.sub("%(23|25)", lambda m: "#" if m[1] == "23" else "%", query)
    if (payload and payload[0] not in "/?#") or payload.startswith(("//", "/\\")):
        return None
    path = re.split("[?#]", payload)[0]
    segs = [s for s in path.split("/") if s]
    pages = {*_BOARD_WORDS, "items", "canvas", "infra", "index.html"}
    board = segs.pop(0) if segs and segs[0] not in pages and re.fullmatch(r"[A-Za-z][\w-]*", segs[0], re.ASCII) else ""
    return board, segs


def of_board(name: Name, path: str, query: str, home: str) -> tuple[Name, str]:
    """(name, board) for the title of the page at `path`: on stackshot's address a page of the Board view is one of a
    board, the one its address names,
    else `home`, the home board ("" when not known). Any other page, and every page on sala's own address, is of
    none."""
    found = _board_path(query) if path.strip("/") == "board" and board_url() and on_stackshot() else None
    if found is None:
        return name, ""
    board, segs = found
    if not segs or segs == ["index.html"]:   # a board's home: the menu's word, not the board's name twice
        name = _BOARD_HOME
    elif isinstance(name, str) and name.startswith("#"):
        name = home + name
    return name, board or home


def _board(query: str) -> Name | None:
    """The name of the board page `board?<query>` shows, from the address alone; None when the query is no path of the
    board."""
    found = _board_path(query)
    if found is None:
        return None
    board, segs = found
    if not segs or segs[0] == "index.html":
        return board or _BOARD_HOME
    head, key = segs[0], segs[1] if len(segs) > 1 else ""
    if head == "items":
        if re.fullmatch("[1-9][0-9]*", key):
            return f"{board}#{key}"
        temporary = re.fullmatch("(board-tmp-[a-z0-9-]*[a-z0-9])-([1-9][0-9]*)", key)
        if temporary:
            return f"{temporary[1]}#{temporary[2]}"
        return key if re.fullmatch("[a-z][0-9]+", key) else _BOARD_HOME
    if head == "canvas" and key:
        return ("app.tab.canvas", {"n": key}) if re.fullmatch("[0-9]+", key) else _BOARD_HOME
    if head in ("projects", "infra") and key:
        return unquote(segs[-1])
    return (_BOARD_WORDS[head], {}) if head in _BOARD_WORDS else _BOARD_HOME
