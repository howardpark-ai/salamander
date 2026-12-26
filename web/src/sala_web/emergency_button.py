"""The button on the emergency page: the owner's way in with only a phone, while the board server does not answer (web/readme/218-the-emergency-link.md).

This decides; emergency.py keeps what is counted and issued; routes_emergency.py is the page. The button exists only where the board server's answer decides who
may use this server (signin_gate.py), SALA_OWNER_EMAILS names the owner, and a proxy in front says who is asking. A press opens a session only when
  - the request's identity is on that list, and it did not come in through the board server's own relay (the key door) or the Android app's own address;
  - it came from a page of this address holding a ticket that was never used and is less than emergency.PRESS_S old;
  - it is one of emergency.TRY_MAX in emergency.TRY_WINDOW_S;
  - the last answer the board server gave for that address was not "no";
  - the board server does not answer now (probe()).
The session is one browser's, emergency.SESSION_S long, and holds only while the same identity comes with it and no "no" has been heard.

"Does not answer": within PROBE_S no attempt brought back a response. A refused, reset or closed connection, a name that does not resolve, a TLS failure, a
timeout, and a gateway saying the server behind it is not there (GATEWAY) are that. Any other status is an answer, 500 included, and the button stays shut: what
is not clearly silence is not treated as it. The probe sends no pass and no address, so it learns nothing but whether something answers.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import urllib.error
import urllib.request

from starlette.concurrency import run_in_threadpool

from . import account as ACC
from . import emergency
from . import owner as OW
from . import signin_check as SIC
from .config import sala_setting
from .door import is_app_door, is_key_door
from .old_address import on_key_door

log = logging.getLogger("sala_web")

PROBE_S = SIC.WAIT_S                 # no response within this is no answer: the wait the sign-in check gives it
RETRY_S = 0.5                        # a failure that comes back at once is tried again within PROBE_S, so one dropped connection opens nothing
GATEWAY = frozenset((502, 503, 504, *range(520, 528), 530))
WATCH_S = 15                         # how often the open session is looked at, and the board server asked about its owner


def _once(url: str, timeout: float) -> int | None:
    """The status of one request, or None when no response came."""
    req = urllib.request.Request(url, data=b"{}", method="POST", headers={"Content-Type": "application/json", "User-Agent": "sala-web"})
    try:
        with urllib.request.build_opener(SIC._NoRedirect).open(req, timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        e.close()
        return e.code
    except Exception:
        return None


def probe(base: str, wait: float = PROBE_S) -> str | None:
    """None when the board server at `base` does not answer within `wait`, else the word for its answer. Blocking."""
    url = f"{base}/client/may-sign-in"
    end = time.monotonic() + wait
    answered: list[int] = []
    done = threading.Event()

    def ask() -> None:
        while (left := end - time.monotonic()) > 0:
            status = _once(url, left)
            if status is not None and status not in GATEWAY:
                answered.append(status)
                break
            time.sleep(min(RETRY_S, max(0.0, end - time.monotonic())))
        done.set()

    threading.Thread(target=ask, name="emergency-probe", daemon=True).start()     # its own thread: a socket's timeout does not bound the whole exchange
    done.wait(wait)
    return f"http_{answered[0]}" if answered else None


class Button:
    """`store` is emergency.Store, `gate` signin_gate.SignInGate, `account` account.Account; `probe` is what a test hands in."""

    def __init__(self, store: emergency.Store, gate, account, probe=probe):
        self.store, self.gate, self.account, self.probe = store, gate, account, probe
        self._address = ""          # the identity last seen with the open session, in memory only, so the watcher can ask about it
        self._open = ""             # the hash of the session whose web terminals are to be ended when it ends
        self._lock = threading.Lock()

    def enabled(self) -> bool:
        source = ACC.source() or OW.HEADER_RE.fullmatch(sala_setting(OW.HEADER_ENV).strip())
        return bool(self.gate.on() and self.gate.url() and OW.owners() and source)

    def identity(self, request) -> str:
        """The owner's address this request carries, "" for anyone else. The gate's cookie, asked of the sign-in proxy, when that is set up, and then no header is
        read; else the header the proxy forwards. Never the Android app's cookie: the app does not open while the board server is down."""
        if is_app_door(request.headers) or is_key_door(request.headers) or on_key_door(request.scope):
            return ""
        email = None
        if ACC.source():
            email = self.account.email_of(request.headers.get("cookie"))
        else:
            name = sala_setting(OW.HEADER_ENV).strip()
            if name and OW.HEADER_RE.fullmatch(name) and OW._proxy_state(request) in ("off", "ok"):
                value = (request.headers.get(name) or "").strip()
                email = value if OW.EMAIL_RE.fullmatch(value) else None
        email = (email or "").lower()
        return email if email in (OW.owners() or ()) else ""

    def session(self, request) -> bool:
        """Whether this request holds the button's live session. Blocking."""
        cookie = request.headers.get("cookie")
        if not emergency.cookie_value(cookie):
            return False
        who = self.store.button_who(cookie)
        if not who or not self.enabled():
            return False
        address = self.identity(request)
        if not address or emergency.who_hash(address) != who or self.store.refused(who):
            return False
        self._address = address
        self.gate.recheck(address, "tailnet", WATCH_S)
        return True

    def page_ticket(self, request) -> str:
        """A ticket for the page the owner is being shown, "" for anyone else."""
        if not self.enabled():
            return ""
        address = self.identity(request)
        if not address:
            return ""
        try:
            return self.store.mint_press(emergency.who_hash(address))
        except OSError as e:
            log.warning("emergency button: the store cannot be written (%s)", type(e).__name__)
            return ""

    def press(self, request, ticket: str, allow=lambda: True) -> tuple[str, str | None]:
        """(the outcome's word, the session cookie's value when it is "opened"). Every press and what came of it is logged; no address, ticket or cookie is.
        `allow` is the per-client limit for a request that is not the owner's. Blocking. OSError when nothing can be counted or kept."""
        heard = ""
        if request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
            word, session = "cross-origin", None                      # not counted: another site cannot use up the owner's tries
        elif emergency.cookie_value(request.headers.get("cookie")) and (self.store.signed_in(request.headers.get("cookie")) or self.session(request)):
            word, session = "already", None
        elif not (address := self.identity(request)):
            word, session = "not-owner", None
            if not allow() or self.store.try_button("other", "", "") == "limit":
                word = "limit"
        else:
            word, session, heard = self._owners_press(address, ticket)
        said = {"opened": "opened", "already": "already signed in", "cross-origin": "refused: sent by another site", "not-owner": "refused: not the owner's account",
                "limit": "refused: too many tries", "ticket": "refused: no unused ticket of this page", "no": "refused: the board server last said no",
                "answers": f"refused: the board server answers ({heard})", "busy": "refused: another browser is signed in"}[word]
        log.warning("emergency button: %s", said)
        if word != "opened":                  # the store logged the opening as it saved it
            self.store.note(f"button: {said}")
        return word, session

    def _owners_press(self, address: str, ticket: str) -> tuple[str, str | None, str]:
        who = emergency.who_hash(address)
        got = self.store.try_button("owner", who, ticket)
        if got != "ok":
            return got, None, ""
        if self.store.refused(who):
            return "no", None, ""
        heard = self.probe(self.gate.url())
        if heard:
            return "answers", None, heard
        if self.store.refused(who):           # a no that arrived while the probe waited
            return "no", None, ""
        with self._lock:
            session = self.store.open_button(who)
            if not session:
                return "busy", None, ""
            row = self.store.button_row()
            self._address, self._open = address, row["hash"] if row else self._open
        return "opened", session, ""

    def answered(self, address: str, allowed: bool) -> None:
        """A yes or a no the board server gave the sign-in gate (signin_gate.py). A no for the owner shuts the button and ends its session."""
        address = address.strip().lower()
        if address not in (OW.owners() or ()):
            return
        who = emergency.who_hash(address)
        try:
            self.store.answered(who, allowed)
        except OSError as e:
            log.warning("emergency button: the board server's answer cannot be written (%s)", type(e).__name__)
        if not allowed:
            row = self.store.button_row()
            if row and row["who"] == who:
                self.store.end_button("button: cut: the board server said no")
                log.warning("emergency button: cut: the board server said no")
                self.tick()

    def tick(self) -> float | None:
        """One look at the session: the seconds it has left, or None. When the one seen before is over (its hour, a sign-out, a no, another in its place), the web
        terminals are ended: ttyd's connections outlive the cookie that opened them. The tmux sessions stay."""
        with self._lock:
            row = self.store.button_row()
            if row and not (self.enabled() and row["who"] in {emergency.who_hash(a) for a in OW.owners() or ()} and not self.store.refused(row["who"])):
                row = None
            now = row["hash"] if row else ""
            ended = bool(self._open) and now != self._open
            self._open = now
        if ended:
            log.warning("emergency button: the session has ended")
            self.store.note("button: the session has ended")
            self.gate.end_terminals()
        if not row:
            return None
        if self._address and emergency.who_hash(self._address) == row["who"]:
            self.gate.recheck(self._address, "tailnet", WATCH_S)
        return self.store.seconds_left(row)

    async def watch(self) -> None:
        while True:
            left = None
            try:
                left = await run_in_threadpool(self.tick)
            except Exception as e:
                log.warning("emergency button: watch failed (%s)", type(e).__name__)
            await asyncio.sleep(WATCH_S if left is None else min(WATCH_S, max(0.5, left)))
