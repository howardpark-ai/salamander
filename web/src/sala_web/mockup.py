"""The old Canvas address: GET /mockup/<n> is a redirect to the canvas on the board, and nothing else.

Design pages moved to canvases on the board; nothing is stored or read here any more. With SALA_CANVAS_FORWARD on, a plain number answers a 302 to
<SALA_CANVAS_FORWARD_URL>/canvas/<n> (and /mockup/<board>/<n>, for a board listed in the boards file, to that board's own web address); every other address, and every address while forwarding is off, is a 404. Every response under /mockup/ (a
redirect, a 404, a 405) carries the headers below, as it always did:

  Content-Security-Policy: sandbox allow-scripts; ...   the policy the pages were served under (an opaque origin, no network)
  X-Content-Type-Options: nosniff, Referrer-Policy: no-referrer, Cache-Control: private, no-cache

Sign-in: none here. sala-web has no login of its own, the proxy in front of the site is the login (docs/web-proxy.md), and this route is served by the
same app on the same socket as every other route, so it is behind that login with them.
"""

from __future__ import annotations

import re

CSP = "; ".join([
    "sandbox allow-scripts",
    "default-src 'none'",
    "script-src 'unsafe-inline'",
    "style-src 'unsafe-inline' https://fonts.googleapis.com",
    "font-src https://fonts.gstatic.com data:",
    "img-src data:",
    "media-src data:",
    "connect-src 'none'",
    "frame-src 'none'",
    "worker-src 'none'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'none'",
    "frame-ancestors 'self'",
])

METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]   # all answered by the route, so a refusal has the headers too

HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "private, no-cache",
}


# Forwarding to the board (SALA_CANVAS_FORWARD, SALA_CANVAS_FORWARD_URL). Off unless the first is on.
# The target is built from two things only: the configured base, which must be https://host[:port] with nothing after it, and an integer read
# from the address with a strict all-digits match. Nothing else of the request (host, query, the rest of the path) reaches the target.
FORWARD_ON = ("on", "1", "true", "yes")
FORWARD_BASE_RE = re.compile(r"https://(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*(?::[0-9]{1,5})?/?")
FORWARD_N_RE = re.compile(r"[0-9]{1,15}")


def forward_on(value: str) -> bool:
    return value.strip().lower() in FORWARD_ON


def forward_target(raw: str, base: str, others: dict | None = None) -> tuple[str | None, str]:
    """(url, "") for the board address of canvas `raw` (the text after /mockup/), or (None, why) when there is none to send to. A `raw` that
    is not plain digits (a version address, `1/`, `1%0d`, `../x`, a sign, a space, non-ASCII digits) gets (None, "") : it is not a canvas number,
    so the route answers 404. A base that is not valid gives (None, why) so the caller can log it."""
    if "/" in raw and others:
        # `<board>/<n>`: the canvas of another board listed in the boards file (itemref.py), forwarded to that board's own web address
        name, _, num = raw.partition("/")
        o = others.get(name.lower())
        if o is None or not FORWARD_N_RE.fullmatch(num):
            return None, ""
        if not FORWARD_BASE_RE.fullmatch(o.web):
            return None, f"the web address of board {o.name} is unset or not https://host[:port] with no path, query or credentials"
        return o.web.rstrip("/") + "/canvas/" + str(int(num)), ""
    if not FORWARD_N_RE.fullmatch(raw):
        return None, ""
    if not FORWARD_BASE_RE.fullmatch(base):
        return None, "SALA_CANVAS_FORWARD_URL is unset or not https://host[:port] with no path, query or credentials"
    return base.rstrip("/") + "/canvas/" + str(int(raw)), ""
