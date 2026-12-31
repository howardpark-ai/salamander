"""The peer key (docs/web-proxy.md, *The peer key*): another machine of the same person reads this one's session list
and chats, and nothing else.

A request that carries the header `X-Sala-Peer-Key` is a peer request, whatever else it carries, and is judged here
alone:

  - SALA_PEER_KEY_FILE and SALA_PEER_KEY_FILE_2 each name a file with a secret, re-read when its mtime changes; either
    secret is served. Unset, empty, unreadable, a wrong
    or repeated header, or the same
    secret as SALA_TRUSTED_PROXY_KEY_FILE: a bare 401. So emptying a file switches that key off with no restart.
  - SALA_PEER_READ_KEY_FILE names the file of a key that only reads: the (method, route) pairs of READ_ONLY with their
    query parameters, whatever SEND, CHAT and the headers say. A secret that sits in this file and in another has this
    reach, only while this file holds it: it is switched off by emptying every file that does.
  - While SALA_PEER_LOCAL_ONLY is on, a request that does not come from this machine (from_this_machine) gets 403.
  - With either of the first two keys, only the (method, route) pairs of ALLOWED are served, SEND while SALA_PEER_SEND
    is on, and CHAT while SALA_PEER_CHAT is on. Everything else gets a bare 403 (a websocket is closed).
  - JOBS (the run list of one job of this machine, its switch and run-now) only while SALA_PEER_JOBS is on, whatever
    SEND and CHAT say: with an owner's address, from this machine as CHAT asks it, with no query and in no
    percent-encoded spelling. routes_jobs.py then takes only a job of this machine's own list.
  - SHELL and SESSION_TTY, a full terminal on this machine's shell session or on one of its sessions, need more
    (shell_allowed, terminal_allowed): a switch each (SALA_PEER_SHELL, SALA_PEER_TERMINAL), CHAT's checks, and the
    signed-in address being the one SALA_PEER_ADMIN_EMAIL names. Refused, each is answered as an address this server
    does not know.

Each served request is logged (method, path, source address, the key's setting name); the session list at most once per
source and key in LIST_LOG_EVERY_S, and the events read the same. With the read-only key every request is logged,
served or refused, with the status it was answered.

A served request is marked in the ASGI scope (no client can set it), and the sign-in guard and the owner gate behind
this one let it through: the key is its whole identity, and no owner address is asked but by CHAT, JOBS, SHELL and
SESSION_TTY. A request without the header is passed on untouched.

THE EVENTS KEY is a second, narrower one, for another machine's notifier (vmpush.py): the file SALA_PUSH_EVENTS_KEY_FILE
names it, and it is sent in `X-Sala-Peer-Key`, the one header a member's web server passes on unasked. It opens EVENTS
alone: no list, no conversation, nothing that types, whatever SALA_PEER_SEND says. It is refused (401) while the setting
is unset, when its file is open to another account and when it holds the relay key's secret; a secret that a peer key's
file also holds is that peer key and opens no events. It is served to a request from this machine alone, whatever
SALA_PEER_LOCAL_ONLY says: the asking machine opens a forward. On a unix socket a listener in front must say the source
address (FROM_HEADER): with none said, it is refused.
"""

from __future__ import annotations

import hmac
import ipaddress
import logging
import os
import re

from collections.abc import Callable
from time import monotonic
from typing import NamedTuple
from urllib.parse import parse_qsl

from starlette.datastructures import Headers
from starlette.routing import Match
from starlette.types import ASGIApp, Receive, Scope, Send

from . import owner as OW
from . import sessionref as SR
from . import vmhosts as VM
from .appconst import UPLOAD_RE
from .apphelpers import valid_file_ref
from .config import chat_session, sala_setting

HEADER = "x-sala-peer-key"
# two, so a second machine's key is added while the first keeps its own
KEY_FILE_ENVS = ("SALA_PEER_KEY_FILE", "SALA_PEER_KEY_FILE_2")
READ_KEY_ENV = "SALA_PEER_READ_KEY_FILE"  # the key that only reads (READ_ONLY)
SCOPE_MARK = "sala.peer"
EVENTS_KEY_FILE_ENV = "SALA_PUSH_EVENTS_KEY_FILE"
EVENTS = ("GET", "/api/push/events")  # all that the events key opens
EVENTS_MARK = "sala.events"
READ_MARK = "sala.peer.read"  # served with the read-only key
ADMIN_MARK = "sala.peer.admin"  # served (CHAT) for the signed-in address ADMIN_ENV names
WS_POLICY_CLOSE = 1008
SEND_ENV = "SALA_PEER_SEND"  # typing into a session, for both ends; off unless set
SEND = (
    "POST",
    "/api/s/{pid:int}/send",
)  # the one write, allowed only while SEND_ENV is on (routes_send.py: plain text but from the admin, commands_ok)
CHAT_ENV = "SALA_PEER_CHAT"  # the chats and terminal of this machine for another one; off unless set
JOBS_ENV = "SALA_PEER_JOBS"  # another machine switches and runs this one's jobs and reads their runs; off unless set
LOCAL_ENV = "SALA_PEER_LOCAL_ONLY"  # the key is served only to a request from this machine; off unless set
SHELL_ENV = "SALA_PEER_SHELL"  # the Shell drawer of another machine's page, for its admin (SHELL); off unless set
TERMINAL_ENV = "SALA_PEER_TERMINAL"  # a full terminal on a session for that admin (SESSION_TTY); off unless set
LIST_LOG_EVERY_S = 300  # the session list and the events are polled: one line per source and key in this long
TYPED_MAX = 4000  # with the key alone, and a typed answer to a question; a message of the owner's chat: TEXT_MAX
# a message that opens with one of these is a command of the program and not words to the session: a shell command, a
# settings command, a memory write, a task sent elsewhere. On a later line it is plain text, so the start alone is
# judged
_COMMAND_MARKS = ("!", "/", "#", "&")
_SIGNS = ("!", "/", "#")  # of those, what the admin types on a session's page as on this machine's own (commands_ok)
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
        ("GET", "/api/retired/{ref}/transcript"),  # a retired session's
        ("GET", "/api/chat/thread"),  # the chat session's thread
        ("GET", "/api/cards"),  # the fleet cards' numbers and states, a fixed list of fields (cardfields.py)
    }
)

# What the read-only key is served: (method, route) -> the query parameters it may carry. Each changes nothing, and no
# parameter selects another conversation or draws more of one (?all=1, ?name=). The chat thread is not here: its handler
# loads the chat session's outbox, and a first load after a restart can write that file (outbox._load).
_PAGE = ("n", "before", "after")
READ_ONLY: dict[tuple[str, str], tuple[str, ...]] = {
    ("GET", "/api/sessions"): (),
    ("GET", "/api/s/{pid:int}/transcript"): _PAGE,
    ("GET", "/api/sleeping/{name}/transcript"): _PAGE,
    ("GET", "/api/s/{pid:int}/dialog"): (),  # the question a session waits on
}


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
    ("GET", "/api/retired/{ref}/transcript"): Route("json", False),  # read a retired session's conversation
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
    # start a session with no agent role (name, project, model, lane, effort: checked in routes_spawn.py); GET: that
    # start's state, or with no ?op= the lanes, models, efforts and defaults a start here may take
    ("POST", "/api/start"): Route("json", True, since=2),
    ("GET", "/api/start"): Route("json", False, since=2),
}
# This machine's shell session, and the full terminal of one session by its id (vmtty.py). Not in CHAT: they ask more
# (shell_allowed, terminal_allowed), and no older release on either side knows them, so one that is asked refuses and
# one that asks never does. The exchange number stays. Neither is a route of the app's: switched off, nothing there
# knows the address.
SHELL = ("WS", "/api/shell/tty")
SESSION_TTY = ("WS", "/api/session/tty/{sid}")
_SESSION_TTY = SESSION_TTY[1].removesuffix("{sid}")
SESSION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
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
# This machine's own jobs, for another one's Jobs page (routes_jobs.py), while JOBS_ENV is on and at no other time.
# A machine from before them lists none and answers them a bare 403; none needs a number of its own (Route.since).
JOBS: dict[tuple[str, str], Route] = {
    ("GET", "/api/jobs/{job}/runs"): Route("json", False),  # one job's run history
    ("POST", "/api/jobs/{job}/switch"): Route("json", True),  # switch it on or off
    ("POST", "/api/jobs/{job}/run"): Route("json", True),  # run it now
}
OWNERS_ENV = "SALA_PEER_OWNER_EMAILS"  # who the asking machine's signed-in account must be; else SALA_OWNER_EMAILS
# the one address whose ! / # commands are taken, of those OWNERS_ENV lets in; unset or empty: nobody's
ADMIN_ENV = "SALA_PEER_ADMIN_EMAIL"

log = logging.getLogger("sala_web.peer_guard")


def is_events(scope: Scope) -> bool:
    """This request passed the guard with the events key."""
    return scope.get(EVENTS_MARK) is True


def is_peer(scope: Scope) -> bool:
    """This request passed the guard with a peer key or the events key: the sign-in guards let it through."""
    return scope.get(SCOPE_MARK) is True


def read_only(scope: Scope) -> bool:
    """This request passed the guard with the read-only key."""
    return scope.get(READ_MARK) is True


def send_on() -> bool:
    return sala_setting(SEND_ENV).strip().lower() in ("1", "true", "on", "yes")


def chat_on() -> bool:
    """Whether this machine serves another one its chats and terminal (CHAT), with the identity and version checks."""
    return sala_setting(CHAT_ENV).strip().lower() in ("1", "true", "on", "yes")


def shell_on() -> bool:
    return sala_setting(SHELL_ENV).strip().lower() in ("1", "true", "on", "yes")


def shell_allowed(headers: Headers) -> bool:
    """What SHELL asks beyond one of KEY_FILE_ENVS, at the connect and while the shell is open."""
    return shell_on() and chat_on() and peer_owner(headers) and peer_admin(headers)


def terminal_on() -> bool:
    return sala_setting(TERMINAL_ENV).strip().lower() in ("1", "true", "on", "yes")


def terminal_allowed(headers: Headers) -> bool:
    """The same for SESSION_TTY, under its own switch."""
    return terminal_on() and chat_on() and peer_owner(headers) and peer_admin(headers)


def linked_terminal(path: str) -> tuple[Callable[[Headers], bool], str] | None:
    """(what allows it, the session id it names or "") for a linked terminal's address; None for any other path."""
    if path == SHELL[1]:
        return shell_allowed, ""
    sid = path.removeprefix(_SESSION_TTY)
    if path.startswith(_SESSION_TTY) and SESSION_ID.fullmatch(sid):
        return terminal_allowed, sid
    return None


def local_only() -> bool:
    return sala_setting(LOCAL_ENV).strip().lower() in ("1", "true", "on", "yes")


def jobs_on() -> bool:
    """Whether this machine takes another one's switches and run-now for its own jobs (JOBS)."""
    return sala_setting(JOBS_ENV).strip().lower() in ("1", "true", "on", "yes")


def owners_named() -> frozenset[str]:
    """The addresses a peer's signed-in account may be (OWNERS_ENV, else this machine's owners); empty: nobody."""
    listed = frozenset(x for x in re.split(r"[,\s]+", sala_setting(OWNERS_ENV).strip().lower()) if x)
    return listed or OW.owners() or frozenset()


def commands_ok(scope: Scope, session) -> bool:
    """Whether a peer's message to `session` may start with ! / or #, as one typed on this machine may: only the
    signed-in admin's request (peer_admin), and never to the chat session."""
    return scope.get(ADMIN_MARK) is True and not SR.may_be_chat(session, chat_session())


def typed_refused(text: str, longest: int = TYPED_MAX, commands: bool = False, chat: bool = False) -> str | None:
    """Why `text` may not be typed into a session from another machine, or None. A caller passes TEXT_MAX as `longest`
    only for a request the guard took with the owner's address (CHAT). `commands`: commands_ok's answer. `chat`:
    SR.may_be_chat as this machine judges it, never as the asker says: sendcore.py asks the same and types such a
    message behind its mark (slashesc.py), so no sign refuses it."""
    if not text.strip():
        return "nothing to send"
    if len(text) > longest:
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
    marks = tuple(m for m in _COMMAND_MARKS if not (commands and m in _SIGNS))
    if not chat and text.lstrip().startswith(marks):
        return "the text may not start with ! / # or &"
    if text.strip().lower() in _EXIT_WORDS:
        return "that word ends the session"
    return None


def attached_refused(names: object) -> str | None:
    """Why `names` may not go with another machine's message, or None: only names the upload route makes."""
    if not isinstance(names, list) or not all(
            isinstance(n, str) and (UPLOAD_RE.fullmatch(n) or valid_file_ref(n)) for n in names):
        return "bad upload names"
    return None


def key_matches(headers: Headers) -> str | None:
    """The setting whose file holds the key that was sent, or None. Every file is compared, in constant time."""
    sent = headers.getlist(HEADER)
    if len(sent) != 1:
        return None
    given, proxy, used = sent[0].strip().encode("latin-1", "replace"), OW._proxy_key(), None
    for env in (READ_KEY_ENV, *KEY_FILE_ENVS):  # read-only first: a secret in it keeps that reach wherever else it is
        secret = OW.file_key(env, "that peer key is refused")
        if secret and secret != proxy and hmac.compare_digest(given, secret):
            used = used or env
    return used


_open_to_others: set[str] = set()  # the key files last said to be readable by others: the read is polled


def private_file(path: str) -> bool:
    """No group or other account may read or write the file. An events key in any other file is not used."""
    try:
        return not os.stat(path).st_mode & 0o077
    except OSError:
        return False


def events_key_matches(headers: Headers) -> bool:
    path = sala_setting(EVENTS_KEY_FILE_ENV).strip()
    if not path:
        return False
    if not private_file(path):
        if path not in _open_to_others:
            _open_to_others.add(path)
            log.warning("%s is missing or open to other accounts (chmod 600): the events key is refused",
                        EVENTS_KEY_FILE_ENV)
        return False
    _open_to_others.discard(path)
    secret = OW.file_key(EVENTS_KEY_FILE_ENV, "the events key is refused")
    sent = headers.getlist(HEADER)
    if not secret or len(sent) != 1 or secret == OW._proxy_key():
        return False
    if any(secret == OW.file_key(env, "that peer key is refused") for env in (READ_KEY_ENV, *KEY_FILE_ENVS)):
        return False
    return hmac.compare_digest(sent[0].strip().encode("latin-1", "replace"), secret)


def peer_owner(headers: Headers) -> bool:
    """The account signed in at the asking machine is an owner here. No list set here: nobody is."""
    sent = headers.getlist(VM.USER_HEADER)
    return len(sent) == 1 and sent[0].strip().lower() in owners_named()


def admin_address(address: str) -> bool:
    """`address` is the one ADMIN_ENV names here. None named: none is."""
    admin = sala_setting(ADMIN_ENV).strip().lower()
    return bool(admin) and address.strip().lower() == admin


def peer_admin(headers: Headers) -> bool:
    """The account signed in at the asking machine is the address ADMIN_ENV names here."""
    sent = headers.getlist(VM.USER_HEADER)
    return len(sent) == 1 and admin_address(sent[0])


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


def _named(scope: Scope, headers: Headers, key: str) -> tuple[str, str, str, str]:
    """A log line's (method, path, source address, key's setting name); the path is the caller's, so cut short."""
    return str(scope.get("method", "WS"))[:20], str(scope.get("path", ""))[:200], _source(scope, headers), key


def _terminal_refused(scope: Scope, headers: Headers, version: str | None, allowed: Callable) -> int | None:
    """refused() for SHELL and SESSION_TTY with a full key."""
    if not (allowed(headers) and from_this_machine(scope, headers)):
        return 403
    if not VM.serves(version):
        return 409
    scope[ADMIN_MARK] = True
    return None


class PeerGuard:
    def __init__(self, app: ASGIApp, routes: list):
        self.app = app
        self.routes = routes
        self.listed: dict[tuple[str, str], float] = {}  # (source, key) -> when its session list read was last logged

    def log_accepted(self, scope: Scope, headers: Headers, key: str) -> None:
        method, path, source, _ = _named(scope, headers, key)
        if (method, path) in (("GET", "/api/sessions"), EVENTS):   # both are polled
            now = monotonic()
            self.listed = {k: t for k, t in self.listed.items() if now - t < LIST_LOG_EVERY_S}
            if (source, key) in self.listed:
                return
            self.listed[source, key] = now
        log.info("peer accepted %r %r from %s with %s", method, path, source, key)

    def asked(self, scope: Scope) -> tuple[str, str] | None:
        """The router's own choice of route, so what is checked here is what would run."""
        for route in self.routes:
            if route.matches(scope)[0] is Match.FULL:
                return (scope.get("method", "WS"), getattr(route, "path", ""))
        return None

    def read_refused(self, scope: Scope) -> int | None:
        """refused() for the read-only key: READ_ONLY and its parameters, whatever other settings and headers say."""
        path = next((getattr(r, "path", "") for r in self.routes if r.matches(scope)[0] is Match.FULL), "")
        taken = READ_ONLY.get((scope.get("method", "WS"), path))
        if taken is None:
            return 403
        # parsed as Starlette parses it for the handler
        query = parse_qsl(scope.get("query_string", b"").decode("latin-1"), keep_blank_values=True)
        return 403 if any(k not in taken for k, _ in query) else None

    def refused(self, scope: Scope, headers: Headers, key: str) -> int | None:
        """The status a peer's request is refused with, or None. The router's own choice of route, so what is checked
        here is what would run."""
        if local_only() and not from_this_machine(scope, headers):
            return 403
        if key == READ_KEY_ENV:
            return self.read_refused(scope)
        on = chat_on()      # off: the reach is ALLOWED, and SEND while SEND_ENV is on, with no other check
        version = headers.get(VM.VERSION_HEADER) if on else None
        path = scope["path"].removeprefix(scope.get("root_path", ""))
        if scope["type"] == "websocket" and (linked := linked_terminal(path)):
            return _terminal_refused(scope, headers, version, linked[0])
        for route in self.routes:
            if route.matches(scope)[0] is Match.FULL:
                asked = (scope.get("method", "WS"), getattr(route, "path", ""))
                if asked in JOBS and jobs_on():
                    return self.jobs_refused(scope, headers, JOBS[asked])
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
                if not VM.serves(version, entry.since):
                    return 409
                scope[ADMIN_MARK] = peer_admin(headers)
                return None
        return 403

    def jobs_refused(self, scope: Scope, headers: Headers, entry: Route) -> int | None:
        """refused() for JOBS while JOBS_ENV is on. A refusal here is logged with who asked: the handler never runs."""
        status = None
        if not peer_owner(headers) or not from_this_machine(scope, headers):
            status = 403
        elif scope.get("query_string") or scope.get("raw_path", b"").split(b"?")[0] != scope["path"].encode():
            status = 403    # a parameter, or a percent-encoded spelling of the path
        elif not VM.serves(headers.get(VM.VERSION_HEADER), entry.since):
            status = 409
        if status is not None:
            log.warning("peer job refused %r %r by %r, answered %d", str(scope.get("method"))[:20],
                        str(scope.get("path", ""))[:200], headers.get(VM.USER_HEADER, "")[:100], status)
        return status

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        kind = scope["type"]
        if kind not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        scope.pop(SCOPE_MARK, None)
        scope.pop(EVENTS_MARK, None)
        scope.pop(ADMIN_MARK, None)
        scope.pop(READ_MARK, None)
        headers = Headers(scope=scope)
        if HEADER not in headers:
            await self.app(scope, receive, send)
            return
        status: int | None = 401
        extra: list[tuple[bytes, bytes]] = []
        if used := key_matches(headers):
            # answered in the asker's number when it is served, since the asker checks for its own word back; else in
            # this side's, which is how the asker learns what to say
            said = headers.get(VM.VERSION_HEADER)
            word = said if said is not None and VM.serves(said) else VM.VERSION
            extra = [(VM.VERSION_HEADER.encode(), word.encode())] if chat_on() else []
            status = self.refused(scope, headers, used)
            if status is None:
                scope[SCOPE_MARK] = True
                reading = used == READ_KEY_ENV
                if reading:
                    scope[READ_MARK] = True
                else:
                    self.log_accepted(scope, headers, used)
                answered = 500      # what an error no handler caught is answered, outside this guard

                async def versioned(message) -> None:
                    nonlocal answered
                    if message["type"] == "http.response.start":
                        answered = message["status"]
                    if message["type"] in ("http.response.start", "websocket.accept"):
                        message = {**message, "headers": [*message.get("headers", []), *extra]}
                    await send(message)

                try:
                    await self.app(scope, receive, versioned)
                finally:
                    if reading:  # every one, the session list too, with what it was answered
                        log.info("peer accepted %r %r from %s with %s, answered %d",
                                 *_named(scope, headers, used), answered)
                return
        elif events_key_matches(headers):
            if kind == "http" and self.asked(scope) == EVENTS and from_this_machine(scope, headers):
                scope[SCOPE_MARK] = scope[EVENTS_MARK] = True
                self.log_accepted(scope, headers, EVENTS_KEY_FILE_ENV)
                await self.app(scope, receive, send)
                return
            status = 403
        # never the key; the path is the caller's, so repr() and cut short
        if used == READ_KEY_ENV:
            log.warning("peer refused %r %r from %s with %s, answered %d", *_named(scope, headers, used), status)
        else:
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
