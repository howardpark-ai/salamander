"""The request log (request_log.py): method, path, status, size and time; of a query only the parameter names, and the
values of the cursors and counts it lists. The server is the real `sala-web` on a socket of its own, and its output is
what is read. All values are invented."""

from __future__ import annotations

import ast
import asyncio
import base64
import logging
import os
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import quote

import pytest
import uvicorn

SECRET = "sk-made-up-4f9a1c7e-secret"
TEXT = "please send the quarterly figures tonight"
PEER = "fake-peer-key-for-tests"
# what may not show, in the plain form and as a query writes it
BANNED = (SECRET, "4f9a1c7e", TEXT, quote(TEXT), TEXT.replace(" ", "+"), "quarterly")
SRC = Path(__file__).resolve().parent.parent / "src"


def ask(sock: Path, target: str, headers: dict[str, str] | None = None) -> bytes:
    """One raw HTTP request on a unix socket, so that the target goes out exactly as written."""
    head = {"Host": "localhost", "Connection": "close", **(headers or {})}
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(20)
        s.connect(str(sock))
        request = [f"GET {target} HTTP/1.1", *(f"{k}: {v}" for k, v in head.items()), "", ""]
        s.sendall("\r\n".join(request).encode())
        got = b""
        while piece := s.recv(65536):
            got += piece
            if head.get("Upgrade") and b"\r\n\r\n" in got:
                break
    return got


def upgrade() -> dict[str, str]:
    return {"Connection": "Upgrade", "Upgrade": "websocket", "Sec-WebSocket-Version": "13",
            "Sec-WebSocket-Key": base64.b64encode(os.urandom(16)).decode()}


def wait_for(sock: Path, alive) -> None:
    for _ in range(400):
        assert alive(), "the server ended at start"
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            try:
                s.connect(str(sock))
                return
            except OSError:
                time.sleep(0.05)
    raise AssertionError("the server did not start")


@pytest.fixture
def served(tmp_path):
    """The real `sala-web`, on its own socket and an isolated home. `.stop()` ends it and gives all it printed."""
    for d in ("home", "run", "state"):
        (tmp_path / d).mkdir(mode=0o700)
    key = tmp_path / "peer.key"
    key.write_text(PEER + "\n")
    key.chmod(0o600)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SALA_", "TMUX", "LISTEN_"))}
    env.update(HOME=str(tmp_path / "home"), XDG_CONFIG_HOME=str(tmp_path / "home"),
               XDG_RUNTIME_DIR=str(tmp_path / "run"), XDG_STATE_HOME=str(tmp_path / "state"),
               SALA_CONFIG=str(tmp_path / "no-config"), SALA_PEER_KEY_FILE=str(key),
               PYTHONPATH=str(SRC), PYTHONUNBUFFERED="1")
    sock = tmp_path / "s.sock"
    proc = subprocess.Popen(
        [sys.executable, "-c", "from sala_web.app import main; main()", "--socket", str(sock),
         "--tmux-socket", f"request-log-test-{os.getpid()}"],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    output: list[str] = []
    reader = threading.Thread(target=lambda: output.extend(proc.stdout), daemon=True)
    reader.start()

    class Served:
        path = sock

        def stop(self) -> str:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            reader.join(timeout=10)
            return "".join(output)

    try:
        wait_for(sock, lambda: proc.poll() is None)
        yield Served()
    finally:
        Served().stop()


def lines_with(log: str, part: str) -> list[str]:
    return [line for line in log.splitlines() if part in line]


def clean(log: str) -> None:
    for word in BANNED:
        assert word not in log, f"{word!r} is in the log:\n{log}"


def test_no_request_line_holds_a_value_of_the_query(served):
    t, s = quote(TEXT), SECRET
    ask(served.path, f"/api/sessions?token={s}&q={t}&before=40")                       # a browser's request
    ask(served.path, f"/search?q={t}&c={s}")                                           # the search page
    ask(served.path, f"/api/spawn/projects?q={TEXT.replace(' ', '+')}")
    ask(served.path, f"/api/sessions?code={s}&state={s}", {"X-Sala-Peer-Key": PEER})   # another machine's
    refused = ask(served.path, f"/api/s/1/terminal?s={s}&q={t}", upgrade())            # a websocket
    assert refused.startswith(b"HTTP/1.1 "), refused[:80]
    log = served.stop()
    clean(log)
    [first] = lines_with(log, "GET /api/sessions?token&q&before=40 HTTP/1.1")
    assert re.search(r'" 200 \d+B \d+ms$', first), first
    [page] = lines_with(log, "GET /search?q&c HTTP/1.1")
    assert re.search(r'" 200 [1-9]\d*B \d+ms$', page), page
    assert lines_with(log, "GET /api/spawn/projects?q HTTP/1.1")
    assert lines_with(log, "GET /api/sessions?code&state HTTP/1.1")
    assert lines_with(log, '"WebSocket /api/s/1/terminal?s&q"')
    assert len(lines_with(log, "HTTP/1.1")) == 4, log   # one line a request: uvicorn's own is off


def test_a_hostile_query_neither_breaks_the_log_nor_adds_a_line_to_it(served):
    t = quote(TEXT)
    ask(served.path, f"/api/nothing?{SECRET}")                              # no value: the whole of it is a "name"
    ask(served.path, f"/api/padded?{SECRET}=&{SECRET}==")                   # as base64 padding would end it
    ask(served.path, f"/api/names?{t}=1&{'n' * 200}{SECRET}=1&%71=1&a.b=1&=x")
    ask(served.path, f"/api/kept?before={SECRET}&n={t}&limit=1%0A{t}&offset=-1&size={'9' * 40}&week=2&after=%EF%BC%91")
    ask(served.path, f"/api/broken?q=%zz%{t}&&&x=%0d%0aINFO:{t}")
    ask(served.path, f"/api/long?q={SECRET * 400}&before=7")
    ask(served.path, "/api/many?" + "&".join(f"p{i}={SECRET}" for i in range(300)))
    ask(served.path, f"/api/line%0AINFO:%20forged?q={t}")
    ask(served.path, f"/api/ws%0Aforged?{SECRET}", upgrade())
    log = served.stop()
    clean(log)
    for shown in (
        "GET /api/nothing?? HTTP",
        "GET /api/padded??&? HTTP",
        "GET /api/names??&?&?&?&? HTTP",
        "GET /api/kept?before&n&limit&offset&size&week=2&after HTTP",
        "GET /api/broken?q&x HTTP",
        "GET /api/long?q&before=7 HTTP",
        "GET /api/line%0AINFO%3A%20forged?q HTTP",
        '"WebSocket /api/ws%0Aforged??"',
    ):
        assert lines_with(log, shown), f"{shown!r} is missing:\n{log}"
    [many] = lines_with(log, "/api/many?")
    assert "&..." in many and len(many) < 300
    assert not [line for line in log.splitlines() if line.startswith(("forged", "INFO: forged"))]
    assert "Traceback" not in log, log


def test_a_session_from_a_query_is_written_only_when_it_is_a_plain_one():
    from sala_web.request_log import plain_session

    for kept in ("ada", "example-infra-general", "4242", "11111111-2222-3333-4444-555555555555"):
        assert plain_session(kept) == kept
    for dropped in (TEXT, "sk_live_MadeUp4f9A1c7eSecret00000000", "Ada", "a.b", "a_b", "-x", "a" * 33, "ada\nx", ""):
        assert plain_session(dropped) == "?", dropped
    assert plain_session(None) == "-"


def test_an_accepted_websocket_s_line_holds_no_value(tmp_path, monkeypatch, caplog):
    """A tiny app that accepts, under the filters the real app puts on uvicorn's loggers."""
    from sala_web import request_log

    async def accept(scope, receive, send):
        if scope["type"] == "websocket":
            await receive()
            await send({"type": "websocket.accept"})

    request_log.install()
    sock = tmp_path / "w.sock"
    server = uvicorn.Server(uvicorn.Config(accept, uds=str(sock), log_config=None, lifespan="off"))
    caplog.set_level("INFO", logger="uvicorn.error")
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        wait_for(sock, thread.is_alive)
        got = ask(sock, f"/ws?q={quote(TEXT)}&t={SECRET}&after=12", upgrade())
        assert b" 101 " in got.split(b"\r\n")[0]
    finally:
        server.should_exit = True
        thread.join(timeout=20)
    log = "\n".join(r.getMessage() for r in caplog.records)
    clean(log)
    assert '"WebSocket /ws?q&t&after=12" [accepted]' in log


def refuse_record(record):
    raise RuntimeError("logging is broken")


@pytest.fixture
def broken_log():
    """The request logger with a filter that raises: a fault no handler's own error handling catches."""
    import logging

    logger = logging.getLogger("sala_web.requests")
    logger.addFilter(refuse_record)
    level = logger.level
    logger.setLevel(logging.INFO)
    try:
        yield
    finally:
        logger.removeFilter(refuse_record)
        logger.setLevel(level)


def test_a_request_is_answered_the_same_when_its_line_cannot_be_written(broken_log):
    from starlette.responses import PlainTextResponse
    from starlette.testclient import TestClient

    from sala_web.request_log import RequestLog

    got = TestClient(RequestLog(PlainTextResponse("the answer", status_code=201))).get("/x?q=1")
    assert (got.status_code, got.text) == (201, "the answer")


def test_the_app_s_own_error_is_not_replaced_by_the_log_s(broken_log):
    from starlette.testclient import TestClient

    from sala_web.request_log import RequestLog

    async def failing(scope, receive, send):
        raise LookupError("the app's own")

    with pytest.raises(LookupError, match="the app's own"):
        TestClient(RequestLog(failing)).get("/x")


def test_a_scope_the_line_cannot_be_made_of_does_not_fail_the_request():
    """A lone surrogate in a path is one quote() cannot encode."""
    from sala_web.request_log import RequestLog

    sent: list[dict] = []

    async def answer(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "method": "GET", "path": "/\udcff", "query_string": b"", "client": None}
    asyncio.run(RequestLog(answer)(scope, None, send))
    assert [m.get("body") for m in sent] == [None, b"ok"]


def test_a_websocket_line_that_cannot_be_cut_is_dropped_and_raises_nothing(monkeypatch, caplog):
    import logging

    from sala_web import request_log

    def broken(target):
        raise RuntimeError("logging is broken")

    request_log.install()
    monkeypatch.setattr(request_log, "safe_target", broken)
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    logging.getLogger("uvicorn.error").info('%s - "WebSocket %s" [accepted]', "", f"/ws?q={SECRET}")
    assert SECRET not in "\n".join(str(r.args) + str(r.msg) for r in caplog.records)
    assert not [r for r in caplog.records if "WebSocket" in str(r.msg)]


def test_an_unhandled_error_s_words_reach_no_log_line(tmp_path):
    """A handler that fails on a query value: its own refusal line and uvicorn's traceback name types alone."""
    from starlette.applications import Starlette
    from starlette.routing import Route

    from sala_web import request_log
    from sala_web.apphelpers import logged

    async def handler(request):
        try:
            int(request.query_params["before"])
        except ValueError as e:
            raise RuntimeError(f"bad cursor {request.query_params['before']}") from e

    lines: list[str] = []

    class Keep(logging.Handler):
        def emit(self, record):
            lines.append(self.format(record))

    keep = Keep()
    loggers = [logging.getLogger(n) for n in ("uvicorn.error", "sala_web")]
    request_log.install()
    for logger in loggers:
        logger.addHandler(keep)
    sock = tmp_path / "e.sock"
    app = Starlette(routes=[Route("/fails", logged("probe", handler))])
    server = uvicorn.Server(uvicorn.Config(app, uds=str(sock), log_config=None, lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        wait_for(sock, thread.is_alive)
        for value in (SECRET, quote(TEXT)):
            assert b" 500 " in ask(sock, f"/fails?before={value}").split(b"\r\n")[0]
    finally:
        server.should_exit = True
        thread.join(timeout=20)
        for logger in loggers:
            logger.removeHandler(keep)
    log = "\n".join(lines)
    clean(log)
    assert "probe refused: /fails 500 RuntimeError" in log
    # the traceback still says where, and the type of each fault in the chain
    assert "Exception in ASGI application" in log and "in handler" in log
    assert "ValueError" in log and "RuntimeError" in log


# modules whose log calls may write the words: what fails there holds no request input, and the words explain it
WORDS_ALLOWED = {
    "minify.py",   # esbuild's and Brotli's errors on our own static files: a broken build shows nowhere else
}


def test_no_log_call_writes_an_exception_s_words():
    """In every module of the server: inside `except ... as e`, a log call may name `e` as `type(e)` only, and no call
    hands a traceback (whose last line is the message) to a logger."""
    found = []
    for path in sorted((SRC / "sala_web").glob("*.py")):
        if path.name in WORDS_ALLOWED:
            continue
        tree = ast.parse(path.read_text())
        for call in (n for n in ast.walk(tree) if _is_log_call(n)):
            if any(k.arg == "exc_info" for k in call.keywords) or call.func.attr == "exception":
                found.append(f"{path.name}:{call.lineno} traceback")
        for handler in (n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler) and n.name):
            for call in (n for n in ast.walk(handler) if _is_log_call(n)):
                typed = {id(a) for c in ast.walk(call) if isinstance(c, ast.Call)
                         and isinstance(c.func, ast.Name) and c.func.id == "type" for a in c.args}
                if any(isinstance(n, ast.Name) and n.id == handler.name and id(n) not in typed for n in ast.walk(call)):
                    found.append(f"{path.name}:{call.lineno} {handler.name}")
    assert not found, found


def _is_log_call(node) -> bool:
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and node.func.value.id in ("log", "logger", "logging")
            and node.func.attr in ("debug", "info", "warning", "error", "exception", "critical"))


def test_a_refusal_line_drops_the_words_of_the_tmux_error_its_answer_carries():
    """The answer to the page keeps them; the log line, made from that answer, does not."""
    from starlette.responses import JSONResponse

    from sala_web.apphelpers import refusal_reason

    answer = JSONResponse({"error": f"tmux failed: tmux send-keys: {TEXT} {SECRET}"}, status_code=502)
    assert refusal_reason(answer) == "tmux failed"
    assert refusal_reason(JSONResponse({"error": "pane input box is not empty"})) == "pane input box is not empty"
