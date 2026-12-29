"""The peer key (docs/web-proxy.md, *The peer key*): another machine of the same person reads this one's session list
and chats, and nothing else.

A request that carries the header `X-Sala-Peer-Key` is a peer request, whatever else it carries, and is judged here
alone:

  - SALA_PEER_KEY_FILE names a file with the secret, re-read when its mtime changes. Unset, empty, unreadable, a wrong
    or repeated header, or the same
    secret as SALA_TRUSTED_PROXY_KEY_FILE: a bare 401. So emptying the file switches it off with no restart.
  - With the right key, only the (method, route) pairs of ALLOWED are served, and SEND while SALA_PEER_SEND is on.
    Everything else, every websocket included, gets a bare 403.

A served request is marked in the ASGI scope (no client can set it), and the sign-in guard and the owner gate behind
this one let it through: the key is
its whole identity, and no owner address is asked. A request without either header is passed on untouched.

THE EVENTS KEY is a second, narrower one, for another machine's notifier (vmpush.py): the header `X-Sala-Events-Key`
and the file SALA_PUSH_EVENTS_KEY_FILE names. It opens EVENTS alone: no list, no conversation, nothing that types,
whatever SALA_PEER_SEND says. It is refused (401) while the setting is unset, when it holds the peer key's or the
relay key's secret, and when the request carries the peer key's header too.
"""

from __future__ import annotations

import hmac
import logging
import re

from starlette.datastructures import Headers
from starlette.routing import Match
from starlette.types import ASGIApp, Receive, Scope, Send

from . import owner as OW
from .config import sala_setting

HEADER = "x-sala-peer-key"
KEY_FILE_ENV = "SALA_PEER_KEY_FILE"
SCOPE_MARK = "sala.peer"
EVENTS_HEADER = "x-sala-events-key"
EVENTS_KEY_FILE_ENV = "SALA_PUSH_EVENTS_KEY_FILE"
EVENTS = ("GET", "/api/push/events")  # all that the events key opens
EVENTS_MARK = "sala.events"
WS_POLICY_CLOSE = 1008
SEND_ENV = "SALA_PEER_SEND"  # typing into a session, for both ends; off unless set
SEND = (
    "POST",
    "/api/s/{pid:int}/send",
)  # the one write, allowed only while SEND_ENV is on (routes_send.py holds a peer to plain text)
TYPED_MAX = 4000
# a line that opens with one of these is a command of the program and not words to the session: a shell command, a
# settings command, a memory
# write, a task sent elsewhere
_COMMAND_MARKS = ("!", "/", "#", "&")
# alone at the prompt, the program takes these as its exit command
_EXIT_WORDS = ("exit", "quit", ":q", ":q!", ":wq", ":wq!")
# the tags the program writes around its own words. A session takes them for the program's, and the transcript reader
# hides some of them (transcript.py), so a peer's text holds none, open or closing, in any case
_HARNESS_TAG = re.compile(
    r"</?(?:system-reminder|command-(?:name|message|args)|local-command-(?:stdout|stderr|caveat)"
    r"|bash-(?:input|stdout|stderr)|task-notification|cross-session-message|pasted_content|user-prompt-submit-hook)",
    re.I,
)

# (method, the route's path as app.routes writes it). Each entry reads and writes nothing; the one write is SEND above,
# behind its setting.
ALLOWED = frozenset(
    {
        ("GET", "/api/sessions"),  # the session list, each row with its state
        ("GET", "/api/s/{pid:int}/transcript"),  # a live session's conversation
        ("GET", "/api/sleeping/{name}/transcript"),  # a sleeping session's
        ("GET", "/api/chat/thread"),  # the chat session's thread
    }
)

log = logging.getLogger("sala_web.peer_guard")


def is_events(scope: Scope) -> bool:
    """This request passed the guard with the events key."""
    return scope.get(EVENTS_MARK) is True


def is_peer(scope: Scope) -> bool:
    """This request passed the guard with the peer key or the events key: the sign-in guards let it through."""
    return scope.get(SCOPE_MARK) is True


def send_on() -> bool:
    return sala_setting(SEND_ENV).strip().lower() in ("1", "true", "on", "yes")


def typed_refused(text: str) -> str | None:
    """Why `text` may not be typed into a session from another machine, or None."""
    if not text.strip():
        return "nothing to send"
    if len(text) > TYPED_MAX:
        return "the text is too long"
    if any(not (c.isprintable() or c in "\n\t ") for c in text):  # a control character can press a key in the terminal
        return "the text holds a control character"
    if any(0xE0100 <= ord(c) <= 0xE01EF for c in text):  # variation selectors: not seen, and can carry words
        return "the text holds an invisible character"
    if _HARNESS_TAG.search(text):
        return "the text holds a tag of the program's own"
    if any(line.lstrip().startswith("<") for line in text.split("\n")):
        return "a line may not start with <"
    if text.lstrip().startswith("["):  # "[ready-tap]", "[open-reply <id>]": both pages show such a turn as "ready" only
        return "the text may not start with ["
    if text.strip().isdigit():  # a lone number can answer a prompt that appears as it is typed
        return "a number alone is not sent"
    if any(line.lstrip().startswith(_COMMAND_MARKS) for line in text.split("\n")):
        return "a line may not start with ! / # or &"
    if text.strip().lower() in _EXIT_WORDS:
        return "that word ends the session"
    return None


def _matches(headers: Headers, header: str, secret: bytes | None) -> bool:
    sent = headers.getlist(header)
    if not secret or len(sent) != 1 or secret == OW._proxy_key():
        return False
    return hmac.compare_digest(sent[0].strip().encode("latin-1", "replace"), secret)


def key_matches(headers: Headers) -> bool:
    return _matches(headers, HEADER, OW.file_key(KEY_FILE_ENV, "the peer key is refused"))


def events_key_matches(headers: Headers) -> bool:
    if HEADER in headers or not sala_setting(EVENTS_KEY_FILE_ENV).strip():
        return False
    secret = OW.file_key(EVENTS_KEY_FILE_ENV, "the events key is refused")
    if secret and secret == OW.file_key(KEY_FILE_ENV, "the peer key is refused"):
        return False
    return _matches(headers, EVENTS_HEADER, secret)


class PeerGuard:
    def __init__(self, app: ASGIApp, routes: list):
        self.app = app
        self.routes = routes

    def asked(self, scope: Scope) -> tuple[str, str] | None:
        """The router's own choice of route, so what is checked here is what would run."""
        for route in self.routes:
            if route.matches(scope)[0] is Match.FULL:
                return (scope["method"], getattr(route, "path", ""))
        return None

    def allowed(self, scope: Scope) -> bool:
        asked = self.asked(scope)
        return asked in ALLOWED or (asked == SEND and send_on())

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        kind = scope["type"]
        if kind not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        scope.pop(SCOPE_MARK, None)
        scope.pop(EVENTS_MARK, None)
        headers = Headers(scope=scope)
        if HEADER not in headers and EVENTS_HEADER not in headers:
            await self.app(scope, receive, send)
            return
        status = 401
        if EVENTS_HEADER in headers:
            if events_key_matches(headers):
                if kind == "http" and self.asked(scope) == EVENTS:
                    scope[SCOPE_MARK] = scope[EVENTS_MARK] = True
                    await self.app(scope, receive, send)
                    return
                status = 403
        elif key_matches(headers):
            if kind == "http" and self.allowed(scope):
                scope[SCOPE_MARK] = True
                await self.app(scope, receive, send)
                return
            status = 403
        # never the key; the path is the caller's, so repr() and cut short
        log.warning(
            "peer refused %r %r, answered %d",
            str(scope.get("method", "WS"))[:20],
            str(scope.get("path", ""))[:100],
            status,
        )
        if kind == "websocket":
            await receive()  # the connect message
            await send({"type": "websocket.close", "code": WS_POLICY_CLOSE})
            return
        await send({"type": "http.response.start", "status": status, "headers": [(b"content-length", b"0")]})
        await send({"type": "http.response.body", "body": b""})
