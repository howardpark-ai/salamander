"""The request log. A request's line holds method, path, status, size and time; of its query only the parameter names,
and the values of the cursors and counts listed in KEPT. A query carries what a person typed and may carry a secret.

HTTP lines are written here (RequestLog, around the whole app), in place of uvicorn's access line, which quotes the
query and has neither size nor time. uvicorn writes a websocket's accept or refusal to `uvicorn.error`: that line is
kept, with its query cut the same way."""

from __future__ import annotations

import contextlib
import logging
import re
import time
import traceback
from urllib.parse import quote

from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = logging.getLogger("sala_web.requests")

# The parameters whose value a line keeps: each a cursor or a count a fault is found by. A value is kept only when it is
# digits, since a caller can send anything under any name. Add a name here only if it can never carry text or a secret.
KEPT = frozenset({
    "after", "around", "before",   # cursors into a transcript or a chat
    "limit", "n",                  # how many rows
    "offset", "size",              # bytes of an upload
    "week",                        # which week of the usage counts
})
_COUNT = re.compile(r"[0-9]{1,18}")
_NAME = re.compile(r"[A-Za-z0-9_-]{1,32}")
_CLIENT = re.compile(r"[0-9A-Za-z.:%_-]{1,64}")
PARAMS_MAX = 20
# A session as the forwarding lines (front.py) may write one from a query: a name (lowercase letters, digits and dashes,
# as spawn names them; a pid is one too) or a session id. Those lines are the record of what was sent where, so
# they keep `session` and `host`; a host is written only as a configured machine's name.
_SESSION = re.compile(r"[a-z0-9][a-z0-9-]{0,31}|[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}")


def plain_session(value: str | None) -> str:
    """`value` when it is a session name, id or pid; `-` with none; else `?`, so that no text rides in under it."""
    if value is None:
        return "-"
    return value if _SESSION.fullmatch(value) else "?"


def safe_query(query: str) -> str:
    """`query` as a line may show it. A part with no value (`?words`, or base64 and its `=` padding) is all "name",
    which could be anything: it shows as `?`, as does a name that is not short and plain. Nothing is percent-decoded."""
    parts = [p for p in query.split("&", PARAMS_MAX * 4) if p]
    shown = []
    for part in parts[:PARAMS_MAX]:
        name, _, value = part.partition("=")
        if not value.strip("=") or not _NAME.fullmatch(name):
            shown.append("?")
        elif name in KEPT and _COUNT.fullmatch(value):
            shown.append(f"{name}={value}")
        else:
            shown.append(name)
    if len(parts) > PARAMS_MAX:
        shown.append("...")
    return "&".join(shown)


def safe_target(target: str) -> str:
    """A path, already percent-encoded, with its query (`path?query`) cut by safe_query."""
    path, _, query = target.partition("?")
    shown = safe_query(query)
    return f"{path}?{shown}" if shown else path


def _client(address: str) -> str:
    """The caller's address. A trusted proxy's forwarding header sets it, so it is held to an address's letters."""
    return address if not address or _CLIENT.fullmatch(address) else "?"


def _lost(why: Exception) -> None:
    """Says that a line could not be written, by the fault's type alone (its words may quote a query). Never raises."""
    with contextlib.suppress(Exception):
        logging.getLogger("sala_web").warning("a request's log line could not be written: %s", type(why).__name__)


class RequestLog:
    """One line for each HTTP request, written when the answer's last byte is handed over (or the request ends without
    one): an open stream's line comes when it closes. The size is the body's bytes as sent. A fault in logging loses
    the line and nothing else: the request, its answer and the app's own error go on as without it."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start = time.monotonic()
        status: int | str = "-"   # "-": no answer was started (the caller went away)
        size = 0
        written = False

        def write() -> None:
            nonlocal written
            if written:
                return
            written = True
            try:
                client = scope.get("client")
                query = scope.get("query_string", b"").decode("latin-1")
                target = quote(scope["path"]) + (f"?{query}" if query else "")
                log.info('%s - "%s %s HTTP/%s" %s %dB %dms', _client(f"{client[0]}:{client[1]}") if client else "",
                         scope["method"][:20], safe_target(target), scope.get("http_version", "1.1"), status,
                         size, (time.monotonic() - start) * 1000)
            except Exception as e:
                _lost(e)

        async def counted(message: Message) -> None:
            nonlocal status, size
            if message.get("type") == "http.response.start":
                status = message.get("status", "-")
            elif message.get("type") == "http.response.body":
                if scope.get("method") != "HEAD":
                    with contextlib.suppress(TypeError):   # no length: the server's to refuse, not the log's
                        size += len(message.get("body", b""))
                if not message.get("more_body", False):
                    write()
            await send(message)

        try:
            await self.app(scope, receive, counted)
        finally:
            write()


def _drop(record: logging.LogRecord) -> bool:
    return False


def _where(fault: BaseException, seen: set[int]) -> str:
    """A traceback with each fault's type and frames and none of its words, which may quote the query: the chain it came
    from first, as Python prints it."""
    seen.add(id(fault))
    before = fault.__cause__ or (None if fault.__suppress_context__ else fault.__context__)
    out = [_where(before, seen)] if before is not None and id(before) not in seen else []
    out.append("".join(traceback.format_tb(fault.__traceback__)) + type(fault).__name__)
    if isinstance(fault, BaseExceptionGroup):
        out += [_where(f, seen) for f in fault.exceptions if id(f) not in seen]
    return "\n".join(out)


def _cut_queries(record: logging.LogRecord) -> bool:
    """uvicorn's (and, at debug level, the websockets library's) lines that carry a path with its query, and its
    traceback of an unhandled error. A filter that raises would fail the request: one it cannot cut is dropped."""
    try:
        if record.exc_info and record.exc_info[1] is not None:
            record.exc_text = _where(record.exc_info[1], set())   # what a formatter appends in place of its own
            record.exc_info = None
        args = record.args
        if isinstance(args, tuple):
            socket_line = str(record.msg).startswith('%s - "WebSocket %s"')
            record.args = tuple(
                safe_target(a) if isinstance(a, str) and "?" in a and (a.startswith("/") or (socket_line and i == 1))
                else a for i, a in enumerate(args))
    except Exception as e:
        _lost(e)
        return False
    return True


def install() -> None:
    """Put the rules on uvicorn's loggers, however the server is started: filters outlive the logging configuration a
    uvicorn.Config applies, and one already there is not added again. `uvicorn.access` is RequestLog's line, unredacted;
    `uvicorn.asgi` prints whole scopes, query included, at trace level."""
    logging.getLogger("uvicorn.access").addFilter(_drop)
    logging.getLogger("uvicorn.asgi").addFilter(_drop)
    logging.getLogger("uvicorn.error").addFilter(_cut_queries)
