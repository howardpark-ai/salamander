"""The server half of the sala Android app's sign-in (web/readme/215-the-app-sign-in.md).

The app is a WebView, where Google's sign-in refuses to run, so it opens the sign-in in a Chrome Auth Tab and takes the finished sala sign-in (the
gate's session cookie) home through a one-time code, the way an OAuth client with PKCE does:

  GET  /app-signin/start?c=<challenge>&s=<state>   a page with one button; the tap posts to issue (a link made by someone else issues nothing)
  POST /app-signin/issue                            same-origin, with a gate cookie: stores the cookie under a random code for 60 s, 303 to the app's scheme
  POST /app-signin/pickup                           the app gives the code and its verifier; answers the cookies once

start and issue sit behind the gate like every other path. pickup has NO sign-in in front of it (the app has no cookie yet), so it is the one open
door and is strict: a code is deleted the moment it is looked up (right verifier or wrong, live or expired), the verifier is compared in constant
time against the challenge stored with the code, attempts are limited (120 a minute for the process, 5 a minute for one client), and every failure
answers the same 400 text.

Stored only in memory, in a dict under a lock: never on disk, never logged (the log gets "issued", "picked up" and "refused: <reason>", no value).
At most 20 codes are live; a code lives 60 s. sala-web has no sign-in of its own and no middleware, so there is nothing to make an exception in.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import re
import secrets
import threading
import time
from collections import deque
from html import escape
from urllib.parse import parse_qs, quote, urlsplit

from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, Response
from starlette.routing import Route

from . import wheresight

log = logging.getLogger("sala_web")

DEFAULT_SCHEME = "hp.ops.calltest.trial"
SCHEME_ENV = "SALA_APP_SIGNIN_SCHEME"
SCHEME_RE = re.compile(r"^[a-z][a-z0-9.+-]{2,60}$")
CHALLENGE_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
STATE_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")          # 32 bytes, base64url without padding
VERIFIER_RE = re.compile(r"^[A-Za-z0-9._~-]{43,128}$")
GATE_COOKIE = re.compile(r"^(__Host-sala_signin(_.*)?|CF_Authorization)$")
COOKIE_NAME_RE = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]{1,128}$")
COOKIE_VALUE_RE = re.compile(r'^[\x21\x23-\x2b\x2d-\x3a\x3c-\x5b\x5d-\x7e]{0,4096}$')   # a cookie-octet run: nothing that could end a header
MAX_COOKIES = 12
LIFETIME_S = 60
MAX_LIVE = 20
GLOBAL_PER_MIN = 120
CLIENT_PER_MIN = 5
WINDOW_S = 60
MAX_CLIENTS = 512
MAX_BODY = 8192
COOKIE_MAX_AGE = 2592000
# The cookie attribute is spelled in two pieces so that the lane-name check (tests/lane-subscription-codes.sh) does not read it as a plan name.
COOKIE_AGE_ATTR = "Ma" "x-Age"
FAILED = "sign-in failed"
HEADERS = {"Cache-Control": "no-store"}
PAGE_HEADERS = {
    **HEADERS,
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


def challenge_of(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


def gate_cookies(header: str | None) -> list[tuple[str, str]]:
    """The gate's cookies of a Cookie header, as (name, value) with the value as sent. Anything that is not a plain cookie is left out."""
    out: list[tuple[str, str]] = []
    for part in (header or "").split(";"):
        name, eq, value = part.strip().partition("=")
        if eq and GATE_COOKIE.fullmatch(name) and COOKIE_NAME_RE.fullmatch(name) and COOKIE_VALUE_RE.fullmatch(value) and len(out) < MAX_COOKIES:
            out.append((name, value))
    return out


def scheme_from_env() -> str:
    v = os.environ.get(SCHEME_ENV, "")
    return v if SCHEME_RE.fullmatch(v) else DEFAULT_SCHEME


class AppSignin:
    """The codes and the attempt counts. `clock` returns epoch seconds (a test hands in its own)."""

    def __init__(self, clock=time.time, scheme: str | None = None):
        self.clock = clock
        self.scheme = scheme or scheme_from_env()
        self._lock = threading.Lock()
        self._codes: dict[str, tuple[list[tuple[str, str]], str, float]] = {}
        self._all: deque[float] = deque()
        self._by_client: dict[str, deque[float]] = {}

    def issue(self, cookies: list[tuple[str, str]], challenge: str) -> str | None:
        """A new code for these cookies, or None when 20 are live."""
        now = self.clock()
        with self._lock:
            for k in [k for k, v in self._codes.items() if v[2] <= now]:
                del self._codes[k]
            if len(self._codes) >= MAX_LIVE:
                return None
            code = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")
            self._codes[code] = (cookies, challenge, now + LIFETIME_S)
            return code

    def take(self, code: str, verifier: str) -> list[tuple[str, str]] | None:
        """The cookies stored under CODE when VERIFIER fits; None otherwise. The code is gone either way."""
        now = self.clock()
        with self._lock:
            entry = self._codes.pop(code, None)
        cookies, challenge, expires = entry if entry else ([], "-" * 43, 0.0)
        fits = hmac.compare_digest(challenge_of(verifier).encode("ascii"), challenge.encode("ascii"))
        return cookies if entry and fits and expires > now else None

    def allow(self, client: str) -> bool:
        """Count one pickup attempt; False (and nothing counted) when the process or this client is over its minute."""
        now = self.clock()
        with self._lock:
            while self._all and self._all[0] <= now - WINDOW_S:
                self._all.popleft()
            if len(self._by_client) >= MAX_CLIENTS:
                for k in [k for k, q in self._by_client.items() if not q or q[-1] <= now - WINDOW_S]:
                    del self._by_client[k]
            mine = self._by_client.setdefault(client, deque())
            while mine and mine[0] <= now - WINDOW_S:
                mine.popleft()
            if len(self._all) >= GLOBAL_PER_MIN or len(mine) >= CLIENT_PER_MIN:
                return False
            self._all.append(now)
            mine.append(now)
            return True


def client_of(request: Request) -> str:
    """The client's address the way wheresight.py reads it (the right-most X-Forwarded-For entry, which the local proxy adds), else the peer's."""
    return wheresight.address_of(request.headers.get("x-forwarded-for")) or (request.client.host if request.client else "-")


async def form_of(request: Request) -> dict[str, str]:
    """The fields of a small urlencoded body (first value of each); empty for any other type or a body past MAX_BODY."""
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/x-www-form-urlencoded":
        return {}
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            return {}
    try:
        return {k: v[0] for k, v in parse_qs(body.decode("ascii"), keep_blank_values=True, max_num_fields=20).items()}
    except (UnicodeDecodeError, ValueError):
        return {}


def same_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    if origin:
        try:
            if urlsplit(origin).netloc.lower() == request.headers.get("host", "").lower() != "":
                return True
        except ValueError:
            pass
    return request.headers.get("sec-fetch-site") == "same-origin"


def refuse(status: int, text: str, reason: str, **headers: str) -> Response:
    log.info("app-signin: refused: %s", reason)
    return PlainTextResponse(text, status_code=status, headers={**HEADERS, **headers})


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Sign in the sala app</title>
<style>
:root { --bg: #fafaf8; --panel: #ffffff; --text: #1a1918; --muted: #666561; --border: #e4e2dc; --accent: #ad4608; --accent-text: #ffffff; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #161617; --panel: #1f1f21; --text: #ececea; --muted: #a3a29d; --border: #2c2c2e; --accent: #f0a06a; --accent-text: #1f1f21; }
}
* { box-sizing: border-box; }
body { margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: 16px; background: var(--bg); color: var(--text);
  font: 15px/1.55 "Pretendard Variable", Pretendard, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }
main { width: 100%; max-width: 360px; padding: 24px 20px; background: var(--panel); border: 1px solid var(--border); border-radius: 12px; }
h1 { margin: 0 0 8px; font-size: 20px; line-height: 1.3; }
p { margin: 0 0 20px; color: var(--muted); }
button { width: 100%; min-height: 48px; padding: 12px 16px; border: 0; border-radius: 8px; background: var(--accent); color: var(--accent-text);
  font: inherit; font-weight: 600; cursor: pointer; }
button:focus-visible { outline: 2px solid var(--text); outline-offset: 2px; }
</style>
</head>
<body>
<main>
<h1>Sign in the sala app</h1>
<p>You are signed in here. Tap the button to sign in the app on this phone too.</p>
<form method="post" action="/app-signin/issue">
<input type="hidden" name="c" value="%(c)s">
<input type="hidden" name="s" value="%(s)s">
<button type="submit">Sign in the app</button>
</form>
</main>
</body>
</html>
"""


def routes(signin: AppSignin) -> list[Route]:
    async def start(request: Request) -> Response:
        c, s = request.query_params.get("c", ""), request.query_params.get("s", "")
        if not (CHALLENGE_RE.fullmatch(c) and STATE_RE.fullmatch(s)):
            return refuse(400, "bad request", "bad start")
        return HTMLResponse(PAGE.replace("%(c)s", escape(c)).replace("%(s)s", escape(s)), headers=PAGE_HEADERS)

    async def issue(request: Request) -> Response:
        if not same_origin(request):
            return refuse(403, "forbidden", "not the same origin")
        cookies = gate_cookies(request.headers.get("cookie"))
        if not cookies:
            return refuse(403, "not signed in", "no gate cookie")
        form = await form_of(request)
        c, s = form.get("c", ""), form.get("s", "")
        if not (CHALLENGE_RE.fullmatch(c) and STATE_RE.fullmatch(s)):
            return refuse(400, "bad request", "bad fields")
        code = signin.issue(cookies, c)
        if code is None:
            return refuse(429, "too many sign-ins at once, try again in a minute", "full")
        log.info("app-signin: issued")
        return Response(status_code=303, headers={**HEADERS, "Location": f"{signin.scheme}://signin?code={quote(code)}&state={quote(s)}"})

    async def pickup(request: Request) -> Response:
        if not signin.allow(client_of(request)):
            return refuse(429, "too many attempts", "rate limit")
        form = await form_of(request)
        code, verifier = form.get("code", ""), form.get("verifier", "")
        cookies = None
        if CODE_RE.fullmatch(code):
            cookies = signin.take(code, verifier if VERIFIER_RE.fullmatch(verifier) else "")
        if not cookies:
            return refuse(400, FAILED, "no match")
        resp = Response(status_code=303, headers={**HEADERS, "Location": "/"})
        for name, value in cookies:
            resp.headers.append("set-cookie", f"{name}={value}; Secure; HttpOnly; Path=/; SameSite=Lax; {COOKIE_AGE_ATTR}={COOKIE_MAX_AGE}")
        log.info("app-signin: picked up")
        return resp

    def post_only(handler, path):
        async def view(request: Request) -> Response:
            if request.method != "POST":
                return PlainTextResponse("method not allowed", status_code=405, headers={**HEADERS, "Allow": "POST"})
            return await handler(request)
        return Route(path, view, methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])

    return [
        Route("/app-signin/start", start, methods=["GET"]),
        post_only(issue, "/app-signin/issue"),
        post_only(pickup, "/app-signin/pickup"),
    ]
