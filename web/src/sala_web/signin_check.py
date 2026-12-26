"""Ask the board server "may this address sign in?" beside each sign-in, and log whether it agrees with what this server did (web/readme/217-the-sign-in-check.md).

The comparison decides nothing. This server's own lists (the sign-in proxy's, SALA_APP_ALLOWED_EMAILS_FILE, SALA_OWNER_EMAILS) still decide every outcome. A
caller here only queues the question; one thread of its own asks it, so a slow or failed answer delays, changes and breaks nothing.

The question is stackshot's `POST /client/may-sign-in` (its client contract, *May this address sign in?*): sender `sala-web`, a pass of this server's own key
(`sala stackshot-key enroll --web`; formpass.py), the door `relay` | `app` | `tailnet`, 3 s to answer. A timeout, any status but 200 and a reply that cannot be
read are `no_answer`. Where the answer decides (ask_late), a no is also taken when it comes late, within LATE_S.

One log line per comparison: the door, the old decision, the board's answer and reason, agree or differ, the member's name. The address is held in memory until
asked and is never logged; neither is a token or a key.

Off unless SALA_SIGNIN_CHECK_URL names the board server (read on each sign-in, so no restart).
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import queue
import re
import threading
import time
import urllib.error
import urllib.request
from typing import Callable, NamedTuple

from . import appsignin
from . import clientkind as CK
from . import formpass as FP
from .config import signin_check_url
from .door import is_app_door
from .owner import proxy_key_matches

log = logging.getLogger("sala_web.signin_check")

SENDER = "sala-web"
WAIT_S = 3.0                 # the contract's wait; a yes later than this is no answer
LATE_S = 10.0                # how long the question that decides (ask_late) still listens: a no that comes late is still a no
LIFE_S = 600                 # a yes or a no holds this long: an identity that requests carry is asked about once in it
RETRY_S = 60                 # ... and after no answer (or an answer already past its end), this long
QUEUE_MAX = 64               # questions waiting; past it one is dropped (the next request of that identity asks again)
SEEN_MAX = 512
ANSWER_MAX = 4096            # bytes of a reply that are read
MEMBER_MAX = 60
REASON_RE = re.compile(r"[a-z_]{1,40}")
NO_ANSWER = "no_answer"


class Answer(NamedTuple):
    allowed: bool | None     # None = no answer
    reason: str
    member: str | None
    expires_at: float
    why: str = ""            # for no answer: what went wrong (a word, a status or an error's type name)


def no_answer(why: str) -> Answer:
    return Answer(None, NO_ANSWER, None, 0.0, why)


def read_answer(raw: bytes) -> Answer:
    """The body of a 200, or no answer when it is not the contract's shape."""
    try:
        d = json.loads(raw.decode("utf-8"))
        allowed, reason, member, expires = d["allowed"], d["reason"], d["member"], d["expires_at"]
    except (ValueError, KeyError, TypeError, RecursionError):
        return no_answer("unreadable")
    if not isinstance(allowed, bool) or not isinstance(reason, str) or not REASON_RE.fullmatch(reason) or reason == NO_ANSWER \
            or not (member is None or isinstance(member, str)) or isinstance(expires, bool) or not isinstance(expires, (int, float)) or not math.isfinite(expires):
        return no_answer("unreadable")
    return Answer(allowed, reason, member, float(expires))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None          # the address and the pass go to the set server only; a redirect is a status that is not 200


def _post(url: str, bearer: str, data: bytes, timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Authorization": f"Bearer {bearer}", "Content-Type": "application/json", "User-Agent": "sala-web"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as r:
            return r.status, r.read(ANSWER_MAX)
    except urllib.error.HTTPError as e:
        e.close()
        return e.code, b""


def ask(base: str, address: str, door: str, timeout: float | None = None) -> Answer:
    """The one question, blocking (the pass may have to be traded first). Never raises; nothing it returns carries the pass or the address. A reply later than
    WAIT_S is no answer, except a no that arrives within `timeout` (WAIT_S when not given)."""
    try:
        pw = FP.form_pass(base, web=True)
        if not pw:
            return no_answer("no_pass")          # the reason is in salamander-stackshot-key.log
        data = json.dumps({"sender": SENDER, "address": address, "door": door}).encode("utf-8")
        url = f"{base}/client/may-sign-in"
        began = time.monotonic()
        status, raw = _post(url, pw, data, timeout or WAIT_S)
        if status in (401, 403):                 # a restart of the board server ends every pass: trade a new one and ask once more
            FP.forget(base, web=True)
            pw = FP.form_pass(base, web=True)
            if pw:
                began = time.monotonic()
                status, raw = _post(url, pw, data, timeout or WAIT_S)
        late = time.monotonic() - began > WAIT_S
        answer = read_answer(raw) if status == 200 else no_answer(f"http_{status}")
        return no_answer("slow") if late and answer.allowed is not False else answer
    except Exception as e:                       # never the error's text: it may hold what was sent
        return no_answer(type(getattr(e, "reason", e)).__name__)


def ask_late(base: str, address: str, door: str) -> Answer:
    """ask() for an answer that decides who gets in (signin_gate.py): it listens LATE_S, so a no that comes late is heard."""
    return ask(base, address, door, LATE_S)


def door_of(headers, path: str) -> str:
    """Which way a request's person came in: `app` (the Android app: its WebView, its app-only address, its sign-in's start), else `relay` (the board
    server's relay, which sends the proxy key), else `tailnet` (this server's own address)."""
    if path == "/app-signin/start" or is_app_door(headers) or CK.client_from_user_agent(headers.get("user-agent"))["kind"] == "android-app":
        return "app"
    return "relay" if proxy_key_matches(headers) else "tailnet"


def member_word(member: str | None, address: str) -> str:
    """The member's name as the log line holds it: one quoted line, `-` for none. A name that is an address is not written."""
    name = "".join(c for c in (member or "") if c.isprintable()).strip()[:MEMBER_MAX]
    if not name or "@" in name or name.lower() == address:
        return "-"
    return json.dumps(name, ensure_ascii=False)


class SignInCheck:
    """The queue, the one thread that asks, and which identities were asked about lately. `url`, `ask` and `clock` are what a test hands in."""

    def __init__(self, url: Callable[[], str] = signin_check_url, ask: Callable[[str, str, str], Answer] = ask, clock: Callable[[], float] = time.time):
        self.url, self.ask, self.clock = url, ask, clock
        self._queue: queue.Queue = queue.Queue(maxsize=QUEUE_MAX)
        self._lock = threading.Lock()
        self._seen: dict[tuple[str, str], float] = {}     # (door, SHA-256 of the address) -> not asked again before this
        self._thread: threading.Thread | None = None

    def on(self) -> bool:
        return bool(self.url())

    def observe(self, door: str, address: str, admitted: bool, once: bool = False) -> None:
        """Queue one comparison of `admitted` (what this server did) with the board's answer. `once`: an identity that every request carries, asked about
        once per answer's lifetime. Returns at once and never raises."""
        try:
            base = self.url()
            if not base:
                return
            address = address.strip().lower()
            key = (door, hashlib.sha256(address.encode("utf-8", "replace")).hexdigest()) if once else None
            with self._lock:
                if key:
                    if self._seen.get(key, 0.0) > self.clock():
                        return
                    self._seen.pop(key, None)
                    self._seen[key] = self.clock() + LIFE_S
                    while len(self._seen) > SEEN_MAX:
                        del self._seen[next(iter(self._seen))]
                if self._thread is None:
                    thread = threading.Thread(target=self._work, name="signin-check", daemon=True)
                    thread.start()
                    self._thread = thread
            try:
                self._queue.put_nowait((base, door, address, admitted, key))
            except queue.Full:
                with self._lock:
                    self._seen.pop(key, None)
                log.warning("sign-in check: too many questions waiting, one dropped")
        except Exception as e:
            log.warning("sign-in check: not queued (%s)", type(e).__name__)

    def request_identity(self, request, address: str) -> None:
        """The identity a request carried (the forwarded header or the sign-in proxy's cookie). This server admitted it."""
        try:
            if not self.on():
                return
            path = request.scope.get("path", "")
            if path == "/app-signin/start" and not appsignin.gate_cookies(request.headers.get("cookie")):
                return       # the relay's app sign-in: appsignin.board_identity decides it, and says so itself
            self.observe(door_of(request.headers, path), address, True, once=True)
        except Exception as e:
            log.warning("sign-in check: not queued (%s)", type(e).__name__)

    def flush(self) -> None:
        """Wait until every queued comparison is done (a test's)."""
        self._queue.join()

    def _work(self) -> None:
        while True:
            base, door, address, admitted, key = self._queue.get()
            try:
                self._compare(base, door, address, admitted, key)
            except Exception as e:
                log.warning("sign-in check: comparison failed (%s)", type(e).__name__)
            finally:
                self._queue.task_done()

    def _compare(self, base: str, door: str, address: str, admitted: bool, key: tuple[str, str] | None) -> None:
        a = self.ask(base, address, door)
        if key:
            now = self.clock()
            until = min(a.expires_at, now + LIFE_S) if a.allowed is not None else 0.0
            with self._lock:
                self._seen[key] = until if until > now else now + RETRY_S
        board = "none" if a.allowed is None else "yes" if a.allowed else "no"
        result = "none" if a.allowed is None else "agree" if a.allowed == admitted else "differ"
        log.info("sign-in check: door=%s old=%s board=%s reason=%s result=%s member=%s%s", door, "yes" if admitted else "no", board, a.reason, result,
                 member_word(a.member, address), f" why={a.why}" if a.why else "")
