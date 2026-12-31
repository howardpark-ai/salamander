"""The first rows of /agents (its pane is "overview") and /jobs, drawn before the page's other scripts are in.

The rows are drawn by the page's own code, so there is one renderer: the tags of the few files that draw a row are taken out of the end of the body, and
those same files are written into the page above every script tag that is left, with static/first-rows.js after them. No data is written in: first-rows.js
draws from the answers the top of the page already asked the API for, so the page is the same for everyone who gets it."""

from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path

from starlette.datastructures import Headers
from starlette.responses import Response

from .minify import MINIFIED

log = logging.getLogger(__name__)

# view -> the files that draw its rows, in the page's own order. The page holds one i18n-<lang>.js tag (the other language's is late), so one of the two is found
SCRIPTS = {
    "overview": ("i18n-en.js", "i18n-ko.js", "i18n.js", "shared.js", "live.js", "sessions.js"),
    "jobs": ("i18n-en.js", "i18n-ko.js", "i18n.js", "shared.js", "schedules-words.js", "jobs.js"),
}
OPTIONAL = ("i18n-en.js", "i18n-ko.js")
MARK = "<!--first-rows-->"   # index.html, above the body's script tags


def _source(path: Path) -> str | None:
    """The file as it may stand inside a <script> element, or None when it may not."""
    small = MINIFIED.get(path)
    text = (small[0] if small else path.read_bytes()).decode()
    return None if "</script" in text.lower() or "<!--" in text else text


def write_in(static: Path, html: str, view: str, advanced: bool = False) -> str:
    """`html` with `view`'s row-drawing scripts written in; `html` as it was when one of them cannot be. `advanced`: the saved Advanced setting, which the
    panes' layout follows."""
    out, code = html, []
    for name in (*SCRIPTS[view], "first-rows.js"):
        found = None if name == "first-rows.js" else re.search(rf'<script src="static/{re.escape(name)}\?v=[^"]*"></script>\n?', out)
        if found is None and name in OPTIONAL:
            continue
        text = _source(static / name)
        if text is None or (found is None and name != "first-rows.js"):
            log.warning("the first rows of %s are not written in: %s cannot be", view, name)
            return html
        if found:
            out = out[:found.start()] + out[found.end():]
        code.append(text)
    last = code.pop()
    setting = ' data-advanced="1"' if advanced else ""
    blocks = "".join(f"<script>{text}</script>\n" for text in code) + f'<script data-first-rows="{view}"{setting}>{last}</script>'
    return out.replace(MARK, blocks, 1) if MARK in out else html


def response(static: Path, page: Response, view: str, advanced: bool, asked: Headers) -> Response:
    """`page` with the rows' scripts written in, and an ETag of its own: the scripts make the page big, and a browser that has it gets a 304. Blocking."""
    body = write_in(static, page.body.decode(), view, advanced).encode()
    tag = '"' + hashlib.sha256(body).hexdigest()[:32] + '"'
    headers = {"Cache-Control": page.headers["cache-control"], "ETag": "W/" + tag}   # weak: the answer may be sent gzipped
    if "content-security-policy" in page.headers:
        headers["Content-Security-Policy"] = page.headers["content-security-policy"]
    if tag in (t.strip().removeprefix("W/") for t in asked.get("if-none-match", "").split(",")):
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="text/html", headers=headers)
