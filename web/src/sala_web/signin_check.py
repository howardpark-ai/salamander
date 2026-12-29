"""The question to the board server, "may this address sign in?", and how its answer is read (web/docs/spec/sign-in-check.md). signin_gate.py
asks it and acts on the answer.

The question is stackshot's `POST /client/may-sign-in` (its client contract, *May this address sign in?*): sender `sala-web`, a pass of this server's own key
(`sala stackshot-key enroll --web`; formpass.py), the door `relay` | `app` | `tailnet`, 3 s to answer. A timeout, any status but 200 and a reply that cannot be
read are `no_answer`. Where the answer decides (ask_late), a no is also taken when it comes late, within LATE_S. Nothing here logs: neither the address, the pass nor a key leaves this module's return values and the one request.
"""

from __future__ import annotations

import json
import math
import re
import time
import urllib.error
import urllib.request
from typing import NamedTuple

from . import accesstoken as AT
from . import clientkind as CK
from . import formpass as FP
from .door import is_app_door
from .owner import proxy_key_matches

SENDER = "sala-web"
WAIT_S = 3.0                 # the contract's wait; a yes later than this is no answer
LATE_S = 10.0                # how long the question that decides (ask_late) still listens: a no that comes late is still a no
LIFE_S = 600                 # a yes is held this long at most, whatever its own end says
SEEN_MAX = 512               # identities whose answer is held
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
    AT.add(req, url)      # url is built from the sign-in check's configured address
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
