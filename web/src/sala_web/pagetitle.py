"""The tab's title of each page, as the server sends it: the page's own name, then the app's (the i18n key app.tab.title), in the saved language.
The page's script says the same words after an in-page move (static/app.js setTitle); this is the copy for the first paint.

A title says nothing the page would not: a job's name is the owner's (routes_jobs.py), a view Advanced keeps back is titled as the one the page
draws in its place (static/v3-advanced.js), and of a board page only what its address holds is said (its items and canvases are the board's, which
answers for who may see them).

A name is (i18n key, its placeholders), or the text itself (a session's name, a job's)."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

from . import lanestate as LS
from . import profile as PF
from . import sessionref as SR
from . import sessions as S
from .config import board_url, chat_session

Name = str | tuple[str, dict]

LANE_WORDS = {"api": "metered", "sdk": "sdk", "aws-platform": "aws-platform", "bedrock": "bedrock"}   # static/shared.js LANE_LABEL
_BOARD_WORDS = {"closed": "v3.board.done", "open": "v3.board.open", "projects": "app.tab.projects", "canvas": "v3.board.canvas", "runners": "app.tab.runners",
                "audits": "app.tab.audits", "search": "app.tab.search"}   # static/app.js BOARD_WORDS
_BOARD_HOME: Name = ("v3.menu.board", {})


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


def tab(static: Path, lang: str, name: Name) -> str:
    """The whole title, as app.js writes it; the app's name alone when there is no page name (or no table)."""
    words = _words(static, lang)
    if isinstance(name, tuple):
        key, values = name
        name = words.get(key, "")
        for k, v in values.items():
            name = name.replace("{" + k + "}", str(v))
    form = words.get("app.tab.title", "")
    return form.replace("{page}", name) if name and form else "sala"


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


def _board(query: str) -> Name | None:
    """The name of the board page `board?<query>` shows, from the address alone; None when the query is no path of the board (address.js `src`)."""
    payload = re.sub("%(23|25)", lambda m: "#" if m[1] == "23" else "%", query)
    if (payload and payload[0] not in "/?#") or payload.startswith(("//", "/\\")):
        return None
    path = re.split("[?#]", payload)[0]
    segs = [s for s in path.split("/") if s]
    pages = {*_BOARD_WORDS, "items", "canvas", "infra", "index.html"}
    board = segs.pop(0) if segs and segs[0] not in pages and re.fullmatch(r"[A-Za-z][\w-]*", segs[0], re.ASCII) else ""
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
