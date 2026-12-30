"""The peer key (docs/web-proxy.md, *The peer key*): another machine of the same person reads this one's session list
and chats, and nothing else.

A request that carries the header `X-Sala-Peer-Key` is a peer request, whatever else it carries, and is judged here
alone:

  - SALA_PEER_KEY_FILE and SALA_PEER_KEY_FILE_2 each name a file with a secret, re-read when its mtime changes; either
    secret is served. Unset, empty, unreadable, a wrong
    or repeated header, or the same
    secret as SALA_TRUSTED_PROXY_KEY_FILE: a bare 401. So emptying a file switches that key off with no restart.
  - While SALA_PEER_LOCAL_ONLY is on, a request that does not come from this machine (from_this_machine) gets 403.
  - With the right key, only the (method, route) pairs of ALLOWED are served, and SEND while SALA_PEER_SEND is on.
    Everything else gets a bare 403 (a websocket is closed).

Each served request is logged (method, path, source address, the key's setting name); the session list at most once per
source and key in LIST_LOG_EVERY_S, and the events read the same.

A served request is marked in the ASGI scope (no client can set it), and the sign-in guard and the owner gate behind
this one let it through: the key is
its whole identity, and no owner address is asked. A request without either header is passed on untouched.

THE EVENTS KEY is a second, narrower one, for another machine's notifier (vmpush.py): the header `X-Sala-Events-Key`
and the file SALA_PUSH_EVENTS_KEY_FILE names. It opens EVENTS alone: no list, no conversation, nothing that types,
whatever SALA_PEER_SEND says. It is refused (401) while the setting is unset, when it holds either peer key's or the
relay key's secret, and when the request carries the peer key's header too. It is served to a request from this machine
alone, whatever SALA_PEER_LOCAL_ONLY says: the asking machine opens a forward.
"""

from __future__ import annotations

import hmac
import ipaddress
import logging
import re

from time import monotonic
from typing import NamedTuple
from urllib.parse import parse_qsl

from starlette.datastructures import Headers
from starlette.routing import Match
from starlette.types import ASGIApp, Receive, Scope, Send

from . import owner as OW
from . import vmhosts as VM
from .appconst import UPLOAD_RE
from .apphelpers import valid_file_ref
from .config import sala_setting

HEADER = "x-sala-peer-key"
# two, so a second machine's key is added while the first keeps its own
KEY_FILE_ENVS = ("SALA_PEER_KEY_FILE", "SALA_PEER_KEY_FILE_2")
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
CHAT_ENV = "SALA_PEER_CHAT"  # the chats and terminal of this machine for another one; off unless set
LOCAL_ENV = "SALA_PEER_LOCAL_ONLY"  # the key is served only to a request from this machine; off unless set
LIST_LOG_EVERY_S = 300  # the session list and the events are polled: one line per source and key in this long
TYPED_MAX = 4000
ATTACHED_MAX = 8  # pictures and files together in one message from another machine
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



class Route(NamedTuple):
    kind: str  # what the answer is: "json", "sse", "image" (checked by its bytes), "file"
    # (a download) or "tty" (a websocket of text frames, farterm.py)
    write: bool  # changes something: only while SEND_ENV is on, sent once
    # the lowest exchange number the OTHER side must speak for this call. A change that adds a protection the older side
    # would ignore raises vmhosts.EXCHANGE and writes the new number here, and both ends refuse the call below it
    since: int = 0


# The chat of a session on another machine: the one list both ends enforce (front.py forwards these alone; the guard
# below takes them from a peer only with an owner's address and an exchange number it serves).
CHAT: dict[tuple[str, str], Route] = {
    ("GET", "/api/s/{pid:int}/transcript"): Route("json", False),  # read a live session's conversation
    ("GET", "/api/sleeping/{name}/transcript"): Route("json", False),  # read a sleeping session's conversation
    ("GET", "/api/s/{pid:int}/stream"): Route("sse", False),  # follow a live session's new turns and state
    ("GET", "/api/search"): Route("json", False),  # search its transcripts (front.py keeps known fields)
    ("GET", "/api/s/{pid:int}/dialog"): Route("json", False),  # read the question the session is waiting on
    ("GET", "/api/stream"): Route("sse", False),  # the page's stream, cut to one session's question (topic "dialog")
    ("GET", "/api/outbox/{name}"): Route("json", False),  # read the messages held for a session
    ("GET", "/api/image/{sid}/{uuid}/{i:int}/{j}"): Route("image", False),  # a picture in a conversation
    ("GET", "/api/file-image/{sid}/{uuid}/{i:int}/{k:int}"): Route("image", False),  # a picture a session sent
    ("GET", "/api/md-image/{sid}/{uuid}/{i:int}/{n:int}"): Route("image", False),  # a picture a reply names
    ("GET", "/api/upload-image/{name}"): Route("image", False),  # a picture that was attached
    ("GET", "/api/upload/{folder}/{name}"): Route("file", False),  # download a file that was attached
    ("POST", "/api/upload"): Route("json", True),  # store one picture or file to go with a message
    ("POST", "/api/upload/chunked"): Route("json", True),  # open a large file's upload, under this machine's limits
    ("GET", "/api/upload/chunked/{folder}"): Route("json", True),  # how much of that upload is held
    ("PUT", "/api/upload/chunked/{folder}"): Route("json", True),  # add the next piece
    ("POST", "/api/upload/chunked/{folder}"): Route("json", True),  # close it into a stored file
    ("DELETE", "/api/upload/chunked/{folder}"): Route("json", True),  # drop an unfinished upload
    ("POST", "/api/read"): Route("json", True),  # move a session's read marker
    ("POST", "/api/outbox/{name}"): Route("json", True),  # hold plain words for a session until its prompt takes them
    ("POST", "/api/outbox/{name}/{mid}/cancel"): Route("json", True),  # take a held or queued message back
    ("POST", "/api/outbox/{name}/{mid}/edit"): Route("json", True),  # replace a held or queued message's words
    ("POST", "/api/wake"): Route("json", True),  # wake a sleeping session whose chat was opened or written to
    ("WS", "/api/s/{pid:int}/tty"): Route("tty", False),  # see that session's pane; type into it while SEND_ENV is on
    # type plain words into the session's prompt; Retry submits, and Replace clears, its box's text, once per send id
    ("POST", "/api/s/{pid:int}/send"): Route("json", True),
    ("POST", "/api/s/{pid:int}/dialog"): Route("json", True),  # answer that question (this can grant a permission)
    ("POST", "/api/s/{pid:int}/stop"): Route("json", True),  # stop the session's running ! command
    ("POST", "/api/s/{pid:int}/send-now"): Route("json", True),  # interrupt the turn so a queued message goes in
}
# The chat view's own routes, about the session SALA_CHAT_SESSION names on the machine asked and no other, with the only
# query parameters each takes from another machine (none may select a session). front.py forwards them to
# SALA_CHAT_HOST alone.
CHAT_VIEW: dict[tuple[str, str], tuple[str, ...]] = {
    ("GET", "/api/chat"): (),
    ("GET", "/api/chat/session"): (),
    ("GET", "/api/chat/thread"): ("n", "before", "around", "after", "entry", "replies"),
    ("GET", "/api/chat/replies"): ("ids",),
    ("GET", "/api/chat/ready"): ("uuid",),
    ("POST", "/api/chat/rendered"): (),
    ("POST", "/api/chat/open"): (),
}
CHAT.update({asked: Route("json", asked[0] == "POST") for asked in CHAT_VIEW})
OWNERS_ENV = "SALA_PEER_OWNER_EMAILS"  # who the asking machine's signed-in account must be; else SALA_OWNER_EMAILS

log = logging.getLogger("sala_web.peer_guard")


def is_events(scope: Scope) -> bool:
    """This request passed the guard with the events key."""
    return scope.get(EVENTS_MARK) is True


def is_peer(scope: Scope) -> bool:
    """This request passed the guard with the peer key or the events key: the sign-in guards let it through."""
    return scope.get(SCOPE_MARK) is True


def send_on() -> bool:
    return sala_setting(SEND_ENV).strip().lower() in ("1", "true", "on", "yes")


def chat_on() -> bool:
    """Whether this machine serves another one its chats and terminal (CHAT), with the identity and version checks."""
    return sala_setting(CHAT_ENV).strip().lower() in ("1", "true", "on", "yes")


def local_only() -> bool:
    return sala_setting(LOCAL_ENV).strip().lower() in ("1", "true", "on", "yes")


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


def attached_refused(names: object) -> str | None:
    """Why `names` may not go with another machine's message, or None: only names the upload route makes."""
    if not isinstance(names, list) or not all(
            isinstance(n, str) and (UPLOAD_RE.fullmatch(n) or valid_file_ref(n)) for n in names):
        return "bad upload names"
    if len(names) > ATTACHED_MAX:
        return f"at most {ATTACHED_MAX} attachments in one message"
    return None


def key_matches(headers: Headers) -> str | None:
    """The setting whose file holds the key that was sent, or None. Every file is compared, in constant time."""
    sent = headers.getlist(HEADER)
    if len(sent) != 1:
        return None
    given, proxy, used = sent[0].strip().encode("latin-1", "replace"), OW._proxy_key(), None
    for env in KEY_FILE_ENVS:
        secret = OW.file_key(env, "that peer key is refused")
        if secret and secret != proxy and hmac.compare_digest(given, secret):
            used = used or env
    return used


def events_key_matches(headers: Headers) -> bool:
    if HEADER in headers or not sala_setting(EVENTS_KEY_FILE_ENV).strip():
        return False
    secret = OW.file_key(EVENTS_KEY_FILE_ENV, "the events key is refused")
    sent = headers.getlist(EVENTS_HEADER)
    if not secret or len(sent) != 1 or secret == OW._proxy_key():
        return False
    if any(secret == OW.file_key(env, "that peer key is refused") for env in KEY_FILE_ENVS):
        return False
    return hmac.compare_digest(sent[0].strip().encode("latin-1", "replace"), secret)


def events_from_here(scope: Scope, headers: Headers) -> bool:
    """from_this_machine, and a unix socket with no listener in front, which only this machine reaches."""
    if not scope.get("client") and not headers.getlist(VM.FROM_HEADER):
        return True
    return from_this_machine(scope, headers)


def peer_owner(headers: Headers) -> bool:
    """The account signed in at the asking machine is an owner here. No list set here: nobody is."""
    listed = frozenset(x for x in re.split(r"[,\s]+", sala_setting(OWNERS_ENV).strip().lower()) if x)
    listed = listed or OW.owners() or frozenset()
    sent = headers.getlist(VM.USER_HEADER)
    return len(sent) == 1 and sent[0].strip().lower() in listed


def _loopback(host: str) -> bool:
    if "%" in host:  # ip_address takes any text after it as an IPv6 zone
        return False
    try:
        return ipaddress.ip_address(host.strip().strip("[]")).is_loopback
    except ValueError:
        return False


def from_this_machine(scope: Scope, headers: Headers) -> bool:
    """The request reached this machine from itself, which is where a forwarded port ends. A listener in front says who
    reached it (FROM_HEADER, which it sets over whatever was sent); with none in front the connection itself says.
    Neither: no."""
    client = scope.get("client")
    near = client[0] if client else ""
    try:
        if not ipaddress.ip_address(near).is_loopback:
            return False
    except ValueError:
        pass      # a unix socket has no address
    sent = headers.getlist(VM.FROM_HEADER)
    return len(sent) == 1 and _loopback(sent[0]) if sent else _loopback(near)


def _source(scope: Scope, headers: Headers) -> str:
    """Who reached this machine, for the log: what the listener in front says, else the connection. Only an address is
    copied."""
    sent = headers.getlist(VM.FROM_HEADER)
    near = scope.get("client")
    if not sent and near:
        sent = [near[0]]
    try:
        return str(ipaddress.ip_address(sent[0])) if len(sent) == 1 and "%" not in sent[0] else "unknown"
    except ValueError:
        return "unknown"


class PeerGuard:
    def __init__(self, app: ASGIApp, routes: list):
        self.app = app
        self.routes = routes
        self.listed: dict[tuple[str, str], float] = {}  # (source, key) -> when its session list read was last logged

    def log_accepted(self, scope: Scope, headers: Headers, key: str) -> None:
        method, path, source = str(scope.get("method", "WS")), str(scope.get("path", "")), _source(scope, headers)
        if (method, path) in (("GET", "/api/sessions"), EVENTS):   # both are polled
            now = monotonic()
            self.listed = {k: t for k, t in self.listed.items() if now - t < LIST_LOG_EVERY_S}
            if (source, key) in self.listed:
                return
            self.listed[source, key] = now
        log.info("peer accepted %r %r from %s with %s", method[:20], path[:200], source, key)

    def asked(self, scope: Scope) -> tuple[str, str] | None:
        """The router's own choice of route, so what is checked here is what would run."""
        for route in self.routes:
            if route.matches(scope)[0] is Match.FULL:
                return (scope.get("method", "WS"), getattr(route, "path", ""))
        return None

    def refused(self, scope: Scope, headers: Headers) -> int | None:
        """The status a peer's request is refused with, or None."""
        if local_only() and not from_this_machine(scope, headers):
            return 403
        on = chat_on()      # off: the reach is ALLOWED, and SEND while SEND_ENV is on, with no other check
        version = headers.get(VM.VERSION_HEADER) if on else None
        asked = self.asked(scope)
        if asked is None:
            return 403
        entry = CHAT.get(asked) if on else None
        if version is None and asked == ("GET", "/api/chat/thread"):
            entry = None      # a reader with the key alone (the chat's thread): as with SALA_PEER_CHAT off
        if entry is None:
            if asked not in ALLOWED and not (asked == SEND and send_on()):
                return 403
            return None if version is None or VM.serves(version) else 409
        if (entry.write and not send_on()) or not peer_owner(headers) or not from_this_machine(scope, headers):
            return 403
        if asked in CHAT_VIEW:
            query = parse_qsl(scope.get("query_string", b"").decode("latin-1"), keep_blank_values=True)
            if any(k not in CHAT_VIEW[asked] for k, _ in query):
                return 403
        return None if VM.serves(version, entry.since) else 409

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
        status: int | None = 401
        extra: list[tuple[bytes, bytes]] = []
        if EVENTS_HEADER in headers:
            if events_key_matches(headers):
                if kind == "http" and self.asked(scope) == EVENTS and events_from_here(scope, headers):
                    scope[SCOPE_MARK] = scope[EVENTS_MARK] = True
                    self.log_accepted(scope, headers, EVENTS_KEY_FILE_ENV)
                    await self.app(scope, receive, send)
                    return
                status = 403
        elif used := key_matches(headers):
            # answered in the asker's number when it is served, since the asker checks for its own word back; else in
            # this side's, which is how the asker learns what to say
            said = headers.get(VM.VERSION_HEADER)
            word = said if said is not None and VM.serves(said) else VM.VERSION
            extra = [(VM.VERSION_HEADER.encode(), word.encode())] if chat_on() else []
            status = self.refused(scope, headers)
            if status is None:
                scope[SCOPE_MARK] = True
                self.log_accepted(scope, headers, used)

                async def versioned(message) -> None:
                    if message["type"] in ("http.response.start", "websocket.accept"):
                        message = {**message, "headers": [*message.get("headers", []), *extra]}
                    await send(message)

                await self.app(scope, receive, versioned)
                return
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
        await send({"type": "http.response.start", "status": status, "headers": [(b"content-length", b"0"), *extra]})
        await send({"type": "http.response.body", "body": b""})
