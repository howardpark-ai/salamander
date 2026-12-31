"""Cloudflare Access service token headers for the calls made here to the board's `/<board>/client/` routes, so a
machine that holds only a service token can reach them.

The token is CF_ACCESS_CLIENT_ID and CF_ACCESS_CLIENT_SECRET: the environment, else
~/.config/stackshot/access-token.env (NAME=value lines). With neither, a request is left as it was; with one alone,
neither is sent. The headers go only over https to the configured board's origin, only on a path under
/<board>/client/ or on /<board>/keys/pass (lib/stackshot_key.py's pass trade with a listed board), and as
unredirected headers, so no redirect carries them on.

Standard library only: contrib/briefing/holds.py and lib/stackshot_key.py load this file by path.
"""

from __future__ import annotations

import logging
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

ID, SECRET = "CF_ACCESS_CLIENT_ID", "CF_ACCESS_CLIENT_SECRET"
HEADERS = {ID: "CF-Access-Client-Id", SECRET: "CF-Access-Client-Secret"}
CLIENT_PATH = re.compile(r"/[^/]+/(?:client/|keys/pass$)")

_said_half = False


def _token() -> dict[str, str]:
    """{header: value}, both or nothing."""
    global _said_half
    found: dict[str, str] = {}
    try:
        path = Path.home() / ".config" / "stackshot" / "access-token.env"
        for line in path.read_text(encoding="utf-8").splitlines():
            name, sep, value = line.partition("=")
            if sep and name.strip() in HEADERS:
                found[name.strip()] = value.strip()
    except (OSError, UnicodeError):
        pass
    for name in HEADERS:
        found[name] = os.environ.get(name, "").strip() or found.get(name, "")
    # http.client puts a value it cannot send into its error's text: such a value counts as absent
    got = {HEADERS[n]: v for n, v in found.items() if v and v.isascii() and v.isprintable()}
    if len(got) == 1 and not _said_half:
        _said_half = True
        logging.getLogger("sala_web").warning("only one of %s and %s is usable: neither is sent", ID, SECRET)
    return got if len(got) == len(HEADERS) else {}


def _home() -> str:
    """This machine's board address, as board.read_url finds it: STACKSHOT_URL, else the address file."""
    url = os.environ.get("STACKSHOT_URL", "").strip()
    if url:
        return url
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    try:
        path = Path(os.environ.get("SALA_WEB_STACKSHOT_URL") or config / "stackshot" / "client.url")
        return path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return ""


def _origin(url: str) -> tuple[str, str | None, int]:
    parts = urllib.parse.urlsplit(url)
    return parts.scheme, parts.hostname, parts.port or 443


def add(req: urllib.request.Request, board: str = "") -> None:
    """Put the headers on `req` when it goes to a client route (or the pass trade) of the configured board.
    `board` is the configured
    address the call was built from, where that is not this machine's own (the sign-in check's); another listed board
    on another origin gets nothing."""
    try:
        origin = _origin(req.full_url)
        if (origin[0] != "https" or not CLIENT_PATH.match(urllib.parse.urlsplit(req.full_url).path)
                or origin != _origin(board or _home())):
            return
    except ValueError:
        return
    for header, value in _token().items():
        req.add_unredirected_header(header, value)
