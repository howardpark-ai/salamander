"""Which account a request belongs to, asked of the sign-in proxy (web/docs/spec/account.md).

Behind a sign-in proxy (oauth2-proxy, web-proxy.md) the proxy signs the browser in and keeps the session in a
cookie. The ⋯ menu shows the signed-in account, so sala-web asks that proxy: it forwards the request's own gate
cookie(s) to the proxy's `/oauth2/userinfo` and reads the `email` of the answer. Nothing is trusted from the request
but the cookie, which the proxy checks.

The setting is SALA_ACCOUNT_SOURCE (the environment, else sala's config file): a unix socket path (starts with "/",
the proxy's own socket; the request is `GET /oauth2/userinfo`) or an http(s) URL of the userinfo endpoint. Read on
each call. Unset (the default): no call is made. With this server's own check on, sala-web's own cookies then name the
account (`Account.answer`); otherwise `/api/account` says `"source": false` and no section is drawn.

What it keeps, and what it never does:
  - the answer of a cookie is kept in memory for 60 s (a failure for 5 s), under the SHA-256 of the gate cookies as forwarded; at most 256 are kept;
  - the cookie and its hash are never written to disk, never logged and never put in an answer; only the email is;
  - a failure of any kind (no source, no cookie, a refused or slow or unreadable answer) is None, never an error to the page; one call takes at most 3 s.

The sign-in log (`<state dir>/signins.log`, mode 0600, 1 MB, the last two rotated files kept as signins.log.1 and .2): when an email is verified for a cookie
this process has not seen before, one line is appended, `<local time ISO with offset> signin email=<addr> source=gate-cookie-first-seen`, and the module
logger says the same. It is the first time sala-web saw that cookie, not the moment of the login (the gate's own journal has that), and a restart
forgets what it saw, so every live session is logged once more after one.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import logging
import os
import re
import socket
import threading
import time
from collections import OrderedDict
from pathlib import Path
from urllib.parse import quote, urlsplit

from . import appsignin, tz
from . import clientkind as CK
from .config import path_prefix, sala_setting

log = logging.getLogger("sala_web")

SOURCE_ENV = "SALA_ACCOUNT_SOURCE"
SIGN_OUT_ENV = "SALA_ACCOUNT_SIGN_OUT_PATH"
SWITCH_ENV = "SALA_ACCOUNT_SWITCH_PATH"
DEFAULT_SIGN_OUT = "/oauth2/sign_out"
APP_SIGN_OUT = "/app-signin/signout"   # appgoogle.py: the app's cookie is cleared, 303 to "/"; a browser's goes on to the proxy (BROWSER_ROWS)
DEFAULT_SWITCH = "/oauth2/sign_out?rd=%2Foauth2%2Fstart"
# these three are links the page follows, so under SALA_WEB_PATH_PREFIX each one starts with it; USERINFO is a call the server makes, never prefixed
USERINFO = "/oauth2/userinfo"
# A browser's two rows go through sala-web's sign-out (appgoogle.py), so it can end the web terminals before the proxy's page: `?to=<key>` picks which of
# these two configured paths it goes on to. (query key, the setting, its default)
BROWSER_ROWS = {"sign-out": (SIGN_OUT_ENV, DEFAULT_SIGN_OUT), "switch": (SWITCH_ENV, DEFAULT_SWITCH)}
OK_TTL = 60.0
FAIL_TTL = 5.0
MAX_CACHED = 256
MAX_SEEN = 4096
TIMEOUT = 3.0
LOG_NAME = "signins.log"
LOG_MAX = 1024 * 1024
LOG_KEEP = 2
EMAIL_RE = re.compile(r"[^\s\x00-\x1f\x7f@<>\"']{1,64}@[A-Za-z0-9.-]{1,190}")   # one address on one line: no space, no quote, nothing a log line could be split by
PATH_RE = re.compile(r"/[A-Za-z0-9._~!$&'()*+,;=:@%/?-]{0,200}")


def source() -> str:
    """The configured account source, or "" (off). Anything that is not a socket path or an http(s) URL is off."""
    v = sala_setting(SOURCE_ENV).strip()
    if v.startswith("/"):
        return v
    u = urlsplit(v)
    return v if u.scheme in ("http", "https") and u.hostname else ""


def prefixed(path: str) -> str:
    """An absolute path of this site, under the path prefix when one is set ("" = the path as it is)."""
    return path_prefix() + path


def path_setting(env: str, default: str) -> str:
    """A path the menu links to (the sign-out and the switch rows): the setting when it is a path on this site, else the default."""
    v = sala_setting(env).strip()
    return v if PATH_RE.fullmatch(v) and not v.startswith("//") else default


def proxy_target(to: str | None) -> str | None:
    """Where a browser's sign-out goes on to, from the settings alone; None when `to` names neither row."""
    if to not in BROWSER_ROWS:
        return None
    env, default = BROWSER_ROWS[to]
    if env == SWITCH_ENV:
        default = default.replace("rd=%2F", "rd=" + quote(path_prefix() + "/", safe=""))
    return path_setting(env, prefixed(default))


class _UnixConnection(http.client.HTTPConnection):
    def __init__(self, path: str, timeout: float):
        super().__init__("localhost", timeout=timeout)
        self._path = path

    def connect(self) -> None:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        s.connect(self._path)
        self.sock = s


def _fetch_userinfo(src: str, cookie: str) -> str | None:
    """The email the source gives for this Cookie header, or None. Raises on a failure (the caller turns that into None)."""
    if src.startswith("/"):
        conn: http.client.HTTPConnection = _UnixConnection(src, TIMEOUT)
        target = USERINFO
    else:
        u = urlsplit(src)
        cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
        conn = cls(u.hostname, u.port, timeout=TIMEOUT)
        target = (u.path or "/") + (("?" + u.query) if u.query else "")
    try:
        conn.request("GET", target, headers={"Cookie": cookie, "Accept": "application/json", "Connection": "close"})
        r = conn.getresponse()
        body = r.read(65536)
        if r.status != 200:
            return None
        email = json.loads(body.decode("utf-8")).get("email")
    finally:
        conn.close()
    return email if isinstance(email, str) and EMAIL_RE.fullmatch(email) else None


class Account:
    """The answers kept in memory and the sign-in log. `clock` returns epoch seconds and `fetch` asks the source (a test hands in its own)."""

    def __init__(self, state_dir: Path, clock=time.time, fetch=_fetch_userinfo, app_email=None, own_check=None):
        self.state_dir = Path(state_dir)
        self.clock = clock
        self.fetch = fetch
        self.app_email = app_email   # Cookie header -> the address of the app's own session cookie (appgoogle.py) or None; unset = no such sign-in
        self.own_check = own_check   # () -> this server checks sign-in itself (board server, or SALA_REQUIRE_SIGNIN)
        self._lock = threading.Lock()
        self._answers: OrderedDict[str, tuple[str | None, float]] = OrderedDict()
        self._seen: OrderedDict[str, None] = OrderedDict()

    def email_of(self, cookie_header: str | None) -> str | None:
        src = source()
        if not src:
            return None
        pairs = appsignin.gate_cookies(cookie_header)
        if not pairs:
            return None
        cookie = "; ".join(f"{n}={v}" for n, v in pairs)
        key = hashlib.sha256(cookie.encode("ascii")).hexdigest()
        now = self.clock()
        with self._lock:
            hit = self._answers.get(key)
            if hit and hit[1] > now:
                return hit[0]
        try:
            email = self.fetch(src, cookie)
            ttl = OK_TTL
        except Exception:   # a source that is down, slow or answering nonsense is "not known", never an error of the page
            email, ttl = None, FAIL_TTL
            log.debug("account source did not answer")
        first = False
        with self._lock:
            self._answers[key] = (email, now + ttl)
            self._answers.move_to_end(key)
            while len(self._answers) > MAX_CACHED:
                self._answers.popitem(last=False)
            if email and key not in self._seen:
                first = True
                self._seen[key] = None
                while len(self._seen) > MAX_SEEN:
                    self._seen.popitem(last=False)
        if first:
            self._record(email)
        return email

    def _record(self, email: str, source: str = "gate-cookie-first-seen") -> None:
        line = f"{tz.now().isoformat(timespec='seconds')} signin email={email} source={source}"
        log.info("signin email=%s source=%s", email, source)
        try:
            self._append(line + "\n")
        except OSError:
            log.warning("signin log not written")

    def _append(self, text: str) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        path = self.state_dir / LOG_NAME
        with self._lock:
            try:
                big = path.stat().st_size + len(text) > LOG_MAX
            except OSError:
                big = False
            if big:
                for i in range(LOG_KEEP, 1, -1):
                    try:
                        os.replace(f"{path}.{i - 1}", f"{path}.{i}")
                    except OSError:
                        pass
                os.replace(path, f"{path}.1")
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.fchmod(fd, 0o600)
                os.write(fd, text.encode("utf-8"))
            finally:
                os.close(fd)
            for i in range(1, LOG_KEEP + 1):
                try:
                    os.chmod(f"{path}.{i}", 0o600)
                except OSError:
                    pass

    def answer(self, cookie_header: str | None, user_agent: str | None = None, owner_email=None) -> dict:
        """The body of GET /api/account. The gate's answer for the request's gate cookie, else the address of the app's own session cookie (the Android
        app's WebView carries that one and no gate cookie); a request with neither has no address.

        With no source and this server's own check on, sala-web's own cookies name the account: the app's
        session, else `owner_email()` (the address of the emergency button's live session, "" for anyone else). Both
        rows are then this server's own sign-out, which expires those cookies."""
        src = source()
        own = bool(not src and self.own_check and self.own_check())
        gate = self.email_of(cookie_header) if src else None
        app = (self.app_email(cookie_header) if self.app_email else None) if own or (src and not gate) else None
        button = (owner_email() or None) if own and not app and owner_email else None
        out: dict = {"email": gate or app or button, "source": bool(src or app or button)}
        # the app's own session, or any request from the app's WebView (its User-Agent ends in `salaapp/<version>`: the browser sign-in leaves gate cookies there,
        # no app cookie): both rows end it and land on the app's own sign-in (the WebView cannot take the gate's, and the app never loads the gate's sign-out page)
        if src and (app or CK.client_from_user_agent(user_agent)["kind"] == "android-app"):
            out["signOut"] = out["switch"] = prefixed(APP_SIGN_OUT)
        elif src:
            out["signOut"] = prefixed(APP_SIGN_OUT) + "?to=sign-out"
            out["switch"] = prefixed(APP_SIGN_OUT) + "?to=switch"
        elif app or button:
            out["signOut"] = out["switch"] = prefixed(APP_SIGN_OUT)
        return out
