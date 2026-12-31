"""The board server's answer decides who may use this server (web/docs/spec/sign-in-check.md). On where SALA_SIGNIN_CHECK_URL names a board
server, or SALA_SIGNIN_CHECK_DECIDES is on.

With it on, an identity (owner.Owner.email_of) is admitted only while the board server's answer to `POST /client/may-sign-in` (signin_check.ask, the server
SALA_SIGNIN_CHECK_URL names) is yes. This server's own lists (SALA_OWNER_EMAILS, SALA_APP_ALLOWED_EMAILS_FILE) are then not consulted.

  - yes: admitted.
  - no: 403 "owner only" (400 at the app's native sign-in, as for any account it refuses). A no that comes after the wait counts too (signin_check.ask_late):
    the request that waited got "unavailable", the ones after it get this.
  - no answer (unreachable, slow, any status but 200, unreadable, no pass for this server's key, no server named): 503 "unavailable". Never an entry, and
    never a sign-out: no cookie is expired, so the Android app and a browser keep their session and get back in with the next yes.

An answer is held in memory until it expires (10 minutes at most) and never on disk, so a restart holds none. A no answer is held SHORT_S, then asked again.
Nothing runs past a yes's expiry. The web terminals are another program's (ttyd), reached through the proxy, so this server cannot tell whose each one is: all
of them are ended when a sign-in that could be driving one really ends. That is a "no" for an identity this server has admitted (or one on SALA_OWNER_EMAILS),
the owner's sign-out from this server (app.py) and the end of an emergency session (emergency_button.py). A start, no answer and an expired answer end none.
Only the server systemd started by its socket ends them (`live`, app.main): another one run beside it leaves the user's terminals alone. The tmux sessions
stay, and a terminal opened again is judged at its open. Where live terminals go through a relay this is no guarantee (only an identity held here is acted on):
stackshot's relay gives it.
The terminals this server relays to a linked machine (Relays, vmtty.py) are its own sockets:
they are ended at the same moments, `live` or not.

The emergency way in (routes_emergency.py) never waits on an answer: the link asks nothing, and the button opens only while there is none. Each yes or no this
gate hears is passed on (`on_answer`), a no that came late included (signin_check.ask_late): a no shuts the button and ends its session, and `recheck` asks at
a press of the button and again while its session is open (emergency_button.py).

When the gate comes on and there is nothing to ask with (no address in the setting, or no pass for this server's `sala-web` key), a warning says what to do.
One log line per change of an identity's answer and one per refusal, with the door, the answer, its reason and the member's name. No address, token or key.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import os
import signal
import threading
import time
from pathlib import Path
from typing import Callable, Iterator, NamedTuple

from starlette.concurrency import run_in_threadpool
from starlette.responses import PlainTextResponse, Response

from . import formpass as FP
from . import owner as OW
from . import refusal_log
from . import signin_check as SIC
from .config import sala_setting, signin_board_named, signin_check_url

log = logging.getLogger("sala_web.signin_gate")

SETTING = "SALA_SIGNIN_CHECK_DECIDES"
ON_VALUES = ("1", "true", "on", "yes")
WAIT_S = SIC.WAIT_S + 0.5       # how long a request waits for the answer; the pass may have to be traded first
SHORT_S = 5                     # a no answer (or an answer already past its expiry) is held this long
WATCH_S = 15                    # how often the watcher looks
UNAVAILABLE = "unavailable"
TTYD = b"ttyd"                  # the program whose children are the web terminals
CLOSED = "Everyone is refused (503), an emergency link (`sala sign-in-link`) aside."
NO_URL = "SALA_SIGNIN_CHECK_URL names no http or https address. " + CLOSED
NO_PASS = ("no pass for this server's sala-web key (not enrolled, not approved, or the board server does not answer: salamander-stackshot-key.log says "
           "which). " + CLOSED + " Run `sala stackshot-key enroll --web` on this machine and approve the sala-web key on the board server.")


class Decision(NamedTuple):
    allowed: bool | None        # None: no answer
    reason: str
    member: str | None = None
    why: str = ""

    @property
    def word(self) -> str:
        return "none" if self.allowed is None else "yes" if self.allowed else "no"


EMERGENCY = Decision(True, "emergency")


class _Held:
    """One identity's answer. The address stays in memory, to ask again; it is never written."""

    def __init__(self, address: str, door: str):
        self.address, self.door = address, door
        self.decision: Decision | None = None
        self.until = 0.0
        self.asking: threading.Event | None = None
        self.asked = float("-inf")          # time.monotonic of the last question
        self.admitted = False               # a yes was heard (or it is on the owner list) and no "no" since: a terminal may be its


def web_terminals() -> list[int]:
    """The processes this user's ttyd runs for its web terminals: every child of a `ttyd`. Only ttyd starts them, so whatever it runs counts, whatever that
    program is called and wherever it is installed; a tmux attach from ssh or a desktop terminal has another parent. Empty where there is no /proc."""
    proc = Path("/proc")
    ttyd: dict[int, bool] = {}
    found = []
    try:
        names = os.listdir(proc)
    except FileNotFoundError:
        return []
    except OSError as e:
        log.warning("sign-in gate: web terminals cannot be listed (%s)", type(e).__name__)
        return []
    unread, kind = 0, ""
    for name in names:
        if not name.isdigit():
            continue
        try:
            if os.stat(proc / name).st_uid != os.getuid():
                continue
            parent = int((proc / name / "stat").read_bytes().rsplit(b")", 1)[1].split()[1])     # "pid (command) state ppid ..."
            if parent not in ttyd:
                ttyd[parent] = os.path.basename((proc / str(parent) / "cmdline").read_bytes().split(b"\0")[0]) == TTYD
        except (FileNotFoundError, ProcessLookupError):
            continue          # the process ended while being read
        except (OSError, ValueError, IndexError) as e:
            unread, kind = unread + 1, type(e).__name__
            continue
        if ttyd[parent]:
            found.append(int(name))
    if unread:
        log.warning("sign-in gate: processes not read while looking for web terminals: count=%d (%s)", unread, kind)
    return sorted(found)


def web_key_pass(base: str) -> bool:
    """Whether this server's `sala-web` key gets a pass from the board server now. Blocking."""
    return bool(FP.form_pass(base, web=True))


def end_web_terminals() -> None:
    """Hang up each web terminal (SIGHUP): a tmux client detaches and its session stays."""
    ended, failed, kind = 0, 0, ""
    for pid in web_terminals():
        try:
            os.kill(pid, signal.SIGHUP)
            ended += 1
        except ProcessLookupError:
            pass
        except OSError as e:
            failed, kind = failed + 1, type(e).__name__
    if failed:
        log.warning("sign-in gate: web terminals that could not be ended: count=%d (%s)", failed, kind)
    if ended:
        log.info("sign-in gate: web terminals ended: count=%d", ended)
    else:
        log.warning("sign-in gate: web terminals ended: count=0")


class Relayed:
    """One relayed terminal's hold on Relays, from before it opens."""

    def __init__(self, relays: Relays, since: int):
        self._relays, self.since = relays, since
        self._loop = asyncio.get_running_loop()
        self._told = asyncio.Event()

    def over(self) -> bool:
        """True as soon as the sign-ins have ended, on whichever thread that was."""
        return self._relays.ended != self.since

    async def wait(self) -> None:
        await self._told.wait()

    def tell(self) -> None:
        with contextlib.suppress(RuntimeError):      # its loop is closed: nothing is relayed on it
            self._loop.call_soon_threadsafe(self._told.set)


class Relays:
    """The web terminals this process relays itself, a linked machine's (vmtty.py). No signal reaches them, so
    close_terminals ends them here. `ended` counts those ends: a token or a socket asked for before the latest one
    opens nothing."""

    def __init__(self):
        self.ended = 0
        self._lock = threading.Lock()
        self._held: set[Relayed] = set()

    def end(self) -> None:
        with self._lock:
            self.ended += 1
            for one in self._held:
                one.tell()

    def open(self) -> bool:
        return bool(self._held)

    @contextlib.contextmanager
    def held(self, since: int) -> Iterator[Relayed]:
        """`since` is `ended` as it was before the asker's standing was checked. On the loop that relays."""
        one = Relayed(self, since)
        with self._lock:
            self._held.add(one)
            if one.over():
                one.tell()
        try:
            yield one
        finally:
            with self._lock:
                self._held.discard(one)


class SignInGate:
    """The held answers. `url`, `ask`, `clock`, `wait`, `has_pass`, `terminals` and `end_terminals` are what a test hands in."""

    def __init__(self, url: Callable[[], str] = signin_check_url, ask: Callable = SIC.ask_late, clock: Callable[[], float] = time.time):
        self.url, self.ask, self.clock = url, ask, clock
        self.wait = WAIT_S
        self.EMERGENCY = EMERGENCY
        self.has_pass: Callable[[str], bool] = web_key_pass
        self.terminals: Callable[[], list[int]] = web_terminals
        self.end_terminals: Callable[[], None] = end_web_terminals
        self.relays = Relays()
        self._lock = threading.Lock()
        self._held: dict[tuple[str, str], _Held] = {}      # (board server, SHA-256 of the address)
        self._was_on = False
        self.live = False          # set by app.main on the server systemd started by its socket: only that one ends the user's web terminals
        self.on_answer: Callable[[str, bool], None] | None = None        # (address, allowed), for each yes or no heard

    def on(self) -> bool:
        """Read on each request. Where a board server is named it decides, whatever SALA_SIGNIN_CHECK_DECIDES says."""
        return signin_board_named() or sala_setting(SETTING).strip().lower() in ON_VALUES

    # --- the answer ---------------------------------------------------------------------------------------------------------------------------

    def decide(self, address: str, door: str) -> Decision:
        """The held answer for `address`, else the board server's, waiting at most `wait`. Blocking: call it in a thread."""
        address = address.strip().lower()
        base = self.url()
        if not base:
            return Decision(None, SIC.NO_ANSWER, why="no_url")
        start = False
        with self._lock:
            held = self._hold(base, address, door)
            if held.decision is not None and held.until > self.clock():
                return held.decision
            if held.asking is None:
                held.asking, held.door, held.asked, start = threading.Event(), door, time.monotonic(), True
            asking = held.asking
        if start and not self._start(base, held, asking):
            return Decision(None, SIC.NO_ANSWER, why="no_thread")
        if not asking.wait(self.wait):
            return Decision(None, SIC.NO_ANSWER, why="slow")
        return held.decision or Decision(None, SIC.NO_ANSWER, why="failed")

    def recheck(self, address: str, door: str, max_age: float) -> threading.Event | None:
        """Ask about `address` again, whatever is held, unless it was asked within `max_age` seconds. Returns at once: the event set when the question under way
        (this one, or one already asked) has ended, None when there is none. No answer leaves a held answer that is still in time as it was."""
        address = address.strip().lower()
        base = self.url()
        if not base:
            return None
        with self._lock:
            held = self._hold(base, address, door)
            if held.asking is not None:
                return held.asking
            if time.monotonic() - held.asked < max_age:
                return None
            held.asking, held.door, held.asked = threading.Event(), door, time.monotonic()
            asking = held.asking
        return asking if self._start(base, held, asking, keep=True) else None

    def _hold(self, base: str, address: str, door: str) -> _Held:
        """The entry for `address` at `base`, made when there is none. Called with the lock held."""
        key = self._key(base, address)
        held = self._held.get(key)
        if held is None:
            self._trim()
            held = self._held[key] = _Held(address, door)
            held.admitted = address in (OW.owners() or ())
        return held

    @staticmethod
    def _key(base: str, address: str) -> tuple[str, str]:
        return base, hashlib.sha256(address.encode("utf-8", "replace")).hexdigest()

    def admitted(self, address: str) -> bool:
        """Whether `address` has a sign-in here that no "no" has ended: admitted before, or on the owner list. Asks nothing, so it answers with the board
        server unreachable."""
        address = address.strip().lower()
        with self._lock:
            held = self._held.get(self._key(self.url(), address))
        return held.admitted if held else address in (OW.owners() or ())

    def close_terminals(self, why: str) -> None:
        """A sign-in that could be driving a web terminal has ended: end them all. Those this process relays are its own,
        so they end on any server; ttyd's only on the server that may (`live`). Blocking."""
        self.relays.end()
        if not self.live:
            log.warning("sign-in gate: web terminals left open (%s): systemd did not start this server by its socket", why)
            return
        self.end_terminals()

    def _start(self, base: str, held: _Held, asking: threading.Event, keep: bool = False) -> bool:
        try:
            threading.Thread(target=self._ask, args=(base, held, asking, keep), name="signin-gate", daemon=True).start()
        except RuntimeError:
            held.asking = None
            return False
        return True

    def _trim(self) -> None:
        for key in [k for k, h in self._held.items() if h.asking is None][: max(0, len(self._held) + 1 - SIC.SEEN_MAX)]:
            del self._held[key]

    def _ask(self, base: str, held: _Held, asking: threading.Event, keep: bool = False) -> None:
        try:
            try:
                a = self.ask(base, held.address, held.door)
            except Exception as e:                       # never the error's text: it may hold what was sent
                a = SIC.no_answer(type(e).__name__)
            if a.allowed is not None and self.on_answer is not None:
                try:
                    self.on_answer(held.address, a.allowed)      # before the answer is stored: nothing acts on a no the button has not heard
                except Exception as e:
                    log.warning("sign-in gate: the answer was not passed on (%s)", type(e).__name__)
            elif a.allowed is None and keep and held.until > self.clock():
                return                                           # a recheck that heard nothing: the answer still in time stands
            now = self.clock()
            until = min(a.expires_at, now + SIC.LIFE_S) if a.allowed is not None else 0.0
            decision = Decision(a.allowed, a.reason, a.member, a.why)
            with self._lock:
                was = held.decision.word if held.decision else "-"
                held.decision, held.until, held.asking = decision, until if until > now else now + SHORT_S, None
                refused = a.allowed is False and held.admitted          # an explicit no only: no answer ends no sign-in
                if a.allowed is not None:
                    held.admitted = a.allowed
            if decision.word != was:
                log.info("sign-in gate: answer=%s was=%s door=%s reason=%s member=%s%s", decision.word, was, held.door, decision.reason,
                         SIC.member_word(decision.member, held.address), f" why={decision.why}" if decision.why else "")
            if refused:
                self.close_terminals("refused")
        except Exception as e:
            log.warning("sign-in gate: asking failed (%s)", type(e).__name__)
        finally:
            with self._lock:
                if held.asking is asking:          # it failed before the answer was stored
                    held.asking = None
            asking.set()

    # --- what a caller does with it -----------------------------------------------------------------------------------------------------------

    def for_request(self, request, address: str | None) -> tuple[Decision | None, str]:
        """(the decision, the door) for a request that carried `address`; the decision is None for a request with no identity."""
        door = SIC.door_of(request.headers, request.scope.get("path", ""))
        return (self.decide(address, door) if address else None), door

    def refused(self, decision: Decision | None, route: str) -> None:
        """The log line of one refusal (refusal_log.py)."""
        refusal_log.refused(refusal_log.NO_IDENTITY if decision is None else decision.reason, route)

    @staticmethod
    def refusal(decision: Decision) -> Response:
        """The answer's refusal: "no" and "no answer" differ, so a client can tell a removed account from a board server that cannot be reached."""
        if decision.allowed is False:
            return OW.refusal()
        return PlainTextResponse(UNAVAILABLE, status_code=503, headers={"Cache-Control": "no-store", "Retry-After": str(SHORT_S)})

    def may_notify(self, sub: dict) -> bool:
        """Whether a saved push subscription is sent to now: its `who` (the identity that saved it, routes_push.py) is admitted. Blocking."""
        if not self.on():
            return True
        door = "app" if sub.get("device") == "app" else "tailnet"
        who = sub.get("who")
        decision = self.decide(who, door) if who else None
        if decision is not None and decision.allowed is True:
            return True
        self.refused(decision, "push-notice")
        return False

    # --- the watcher --------------------------------------------------------------------------------------------------------------------------

    def tick(self) -> None:
        """One look. The first with the gate on warns when nobody can get in, and ends nothing. After that, while a web terminal is open, an admitted identity whose
        answer has expired is asked about again, so a removal ends it with no request made."""
        if not self.on():
            self._was_on = False
            return
        if not self._was_on:
            self._was_on = True
            self.warn_if_closed()
            return
        if not (self.relays.open() or self.terminals()):
            return
        now = self.clock()
        with self._lock:
            due = [(h.address, h.door) for h in self._held.values() if h.admitted and h.decision is not None and h.until <= now]
        for address, door in due:
            self.decide(address, door)

    def warn_if_closed(self) -> None:
        """Say what to do when there is nothing to ask the board server with. Blocking."""
        base = self.url()
        if not base:
            log.warning("sign-in gate: %s", NO_URL)
        elif not self.has_pass(base):
            log.warning("sign-in gate: %s", NO_PASS)

    async def warn_at_start(self) -> None:
        """The screen role's one look: it runs no watcher and has no web terminal to end, and still says when nobody can get in."""
        try:
            if self.on():
                await run_in_threadpool(self.warn_if_closed)
        except Exception as e:
            log.warning("sign-in gate: watch failed (%s)", type(e).__name__)

    async def watch(self) -> None:
        while True:
            try:
                await run_in_threadpool(self.tick)
            except Exception as e:
                log.warning("sign-in gate: watch failed (%s)", type(e).__name__)
            await asyncio.sleep(WATCH_S)
