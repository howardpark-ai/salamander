"""`sala view-door` (lib/view-door.py): the read-only door a headless render on this box opens sala-web's signed-in pages through.

Held, against a fake sala-web on a unix socket (the app itself is not needed: the door is judged by what reaches the fake):
  - a GET is forwarded with the identity headers added and the request's own Cookie and Authorization dropped, a Set-Cookie of the answer dropped;
  - a POST (the two page beacons too) is refused 403 and the fake sees nothing; no websocket upgrade, no body;
  - a path off the list is refused (the terminal, the shell, debug, upload, push, spawn and key routes, dot segments, a doubled slash);
  - X-Forwarded-For and the other proxy headers, and a Host that is not loopback with the door's port, are refused;
  - one JSON log line per request, refused ones too, mode 0600, with the query's keys and never a value, header, cookie, identity or key;
  - the door listens on 127.0.0.1 only;
  - `exec` returns the command's exit code (a signal as 128+n, a missing command as 127) and the door is gone when it ends, with a start and a stop line;
  - --lang: Accept-Language added when the request has none, the page's and /api/prefs' language shown;
  - --board: the page's Board link becomes the door's own address; each listed board path is forwarded (GET and HEAD) to a stub board on loopback with the fake
    cookie file's line, which reaches only the stub, never sala-web, never the answer or the log; X-Sala-Shell as the render sent it; a redirect to a listed path of
    the same board is relayed and any other refused; a POST, a path off the board list and a missing cookie file are refused; a Set-Cookie of the board is dropped; with the switch off the board paths are refused;
  - --sample-board: the board paths go to a sample server run from the checkout (a fake uv and server here), with no cookie, credential or secret
    variable, sala-web and the set board see none of them, and the server's PID is gone when `exec` ends;
  - the help text and the doc page carry the private-content guard;
  - samples (lib/view_door_samples.py): a refused GET a page draws from is answered by the door with SAMPLE data and logged "sample", sala-web sees nothing of
    it (a refused page is drawn from /overview), writes and everything else stay refused, /api/config's card switches read on, --no-samples turns it all off.
All addresses, keys and names are invented."""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import http.client
import importlib.util
import json
import os
import shutil
import socket
import socketserver
import stat
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "lib" / "view-door.py"
_spec = importlib.util.spec_from_file_location("view_door", SCRIPT)
VD = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(VD)

OWNER = "user@example.test"
IDENT = "X-Test-Identity"
KEY = "demo-proxy-key-0000"
KEY_HEADER = "X-Stackshot-Proxy-Key"
COOKIE = "session=cookie-secret-1111"
BEARER = "Bearer bearer-secret-2222"
QUERY_VALUE = "query-value-3333"
GUARD = "never uploaded to a board, canvas, pull request or CI artifact"


class FakeUpstream(socketserver.ThreadingMixIn, HTTPServer):
    address_family = socket.AF_UNIX
    daemon_threads = True

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "fake", 0


class FakeHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def reply(self):
        self.server.seen.append({"method": self.command, "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}})
        if self.path in self.server.redirects:
            self.send_response(302)
            self.send_header("Location", self.server.redirects[self.path])
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body, ctype = b'{"ok": true}', "application/json"
        if self.path in self.server.answers:
            body, ctype = self.server.answers[self.path]
        elif self.path.startswith("/api/prefs"):
            body = b'{"lang": "en", "showAll": false}'
        elif self.path in ("/", "/chat"):
            body, ctype = b'<!DOCTYPE html>\n<html lang="en" data-ui="v3"><body>page</body></html>', "text/html; charset=utf-8"
        elif self.path.endswith("/stream"):
            body, ctype = b"retry: 1000\n\nevent: hello\ndata: {}\n\n", "text/event-stream"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Set-Cookie", "minted=cookie-secret-4444")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = reply


@pytest.fixture
def env():
    tmp = Path(tempfile.mkdtemp(prefix="vd-"))
    lock = open(tmp / ".lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX)
    saved = {k: os.environ.get(k) for k in ("SALA_REQUIRE_SIGNIN", "SALA_OWNER_IDENTITY_HEADER", "SALA_OWNER_EMAILS", "SALA_TRUSTED_PROXY_KEY_FILE",
                                           "SALA_TRUSTED_PROXY_KEY_HEADER", "SALA_CONFIG", "SALA_STATE_DIR", "SALA_WEB_SOCKET")}
    keyfile = tmp / "key"
    keyfile.write_text(KEY + "\n")
    os.environ.update({"SALA_REQUIRE_SIGNIN": "1", "SALA_OWNER_IDENTITY_HEADER": IDENT, "SALA_OWNER_EMAILS": OWNER, "SALA_TRUSTED_PROXY_KEY_FILE": str(keyfile),
                       "SALA_CONFIG": str(tmp / "no-config"), "SALA_STATE_DIR": str(tmp / "state"), "SALA_WEB_SOCKET": str(tmp / "w.sock")})
    os.environ.pop("SALA_TRUSTED_PROXY_KEY_HEADER", None)
    up = FakeUpstream(str(tmp / "w.sock"), FakeHandler)
    up.seen, up.answers, up.redirects = [], {}, {}
    threading.Thread(target=up.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    doors = []

    def make(lang=None, samples=False):
        door = VD.Door(("unix", str(tmp / "w.sock")), lang, VD.Log(str(tmp / "state")), **({"samples": True} if samples else {}))
        threading.Thread(target=door.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        doors.append(door)
        return door

    try:
        yield {"tmp": tmp, "up": up, "make": make, "state": tmp / "state"}
    finally:
        for d in doors:
            d.shutdown()
            d.server_close()
        up.shutdown()
        up.server_close()
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        lock.close()
        shutil.rmtree(tmp, ignore_errors=True)


def ask(door, method="GET", path="/", headers=None, body=None):
    h = {"Host": f"127.0.0.1:{door.port}", **(headers or {})}
    c = http.client.HTTPConnection("127.0.0.1", door.port, timeout=10)
    try:
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        return r.status, dict(r.getheaders()), r.read()
    finally:
        c.close()


def log_lines(env):
    files = sorted((env["state"] / "view-door").glob("*.jsonl"))
    return [json.loads(x) for f in files for x in f.read_text().splitlines()]


def ask_logged(env, door, *args, **kw):
    """ask(), then wait (up to 10 s) for this request's row: the door writes it after the answer has gone out, so the next request's row could land first."""
    before = len(log_lines(env))
    out = ask(door, *args, **kw)
    deadline = time.monotonic() + 10
    while len(log_lines(env)) <= before:
        assert time.monotonic() < deadline, "the request's log row did not appear within 10 s"
        time.sleep(0.01)
    return out


def test_get_forwarded_with_identity_and_without_the_requests_credentials(env):
    door = env["make"]()
    status, headers, body = ask(door, path="/api/config?v=" + QUERY_VALUE, headers={"Cookie": COOKIE, "Authorization": BEARER, IDENT: "other@example.test",
                                                                                   KEY_HEADER: "wrong-key", "Accept": "application/json"})
    assert status == 200 and json.loads(body) == {"ok": True}
    assert "set-cookie" not in {k.lower() for k in headers}
    (seen,) = env["up"].seen
    assert seen["method"] == "GET" and seen["path"] == "/api/config?v=" + QUERY_VALUE
    assert seen["headers"][IDENT.lower()] == OWNER and seen["headers"][KEY_HEADER.lower()] == KEY
    assert "cookie" not in seen["headers"] and "authorization" not in seen["headers"]
    assert seen["headers"]["accept"] == "application/json"
    status, _, _ = ask(door, "HEAD", "/api/prefs")
    assert status == 200
    status, headers, body = ask(door, path="/api/s/12/stream")
    assert status == 200 and body.startswith(b"retry:") and headers["Content-Type"] == "text/event-stream"
    env["up"].seen.clear()
    status, _, _ = ask(door, path="/api/stream?watch=rows&page=p1", headers={"X-Sala-View-Door": "no"})
    assert status == 200
    assert env["up"].seen[0]["headers"]["x-sala-view-door"] == "1"      # the door's own word, which holds no phone notification


@pytest.mark.parametrize("path", ["/api/chat/rendered", "/api/read", "/api/prefs", "/api/config", "/api/page-version"])
@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE"])
def test_other_methods_are_refused_and_never_reach_sala_web(env, method, path):
    door = env["make"]()
    status, _, _ = ask(door, method, path, body=b"{}", headers={"Content-Type": "application/json"})
    assert status == 403 and env["up"].seen == []


def test_upgrade_and_a_body_are_refused(env):
    door = env["make"]()
    assert ask(door, path="/api/s/1/stream", headers={"Upgrade": "websocket", "Connection": "Upgrade"})[0] == 403
    assert ask(door, "GET", "/api/config", body=b"x")[0] == 403
    assert env["up"].seen == []


@pytest.mark.parametrize("path", [
    "/terminal", "/tty/", "/api/shell/open", "/api/shell/keys", "/api/debug/timing", "/api/upload", "/api/upload/abc/f", "/api/push", "/api/push/key",
    "/api/spawn", "/api/spawn/options", "/api/file-image/aaaa1111/bbbb2222/1/1", "/api/md-image/aaaa1111/bbbb2222/1/1", "/api/image", "/api/image/aaaa1111/bbbb2222/1",
    "/api/image/aaaa1111/bbbb2222/1/x", "/api/image/aaaa1111/bbbb2222/1/1/extra", "/api/image/../config/aaaa1111/1/1", "/api/image/zz/bbbb2222/1/1", "/api/bedrock-key", "/api/s/abc/transcript", "/api/s/1/send", "/api/machines", "/api/schedules/nightly/runs", "/api/usage/replies", "/api/usage/other", "/api/jobs/x/switch", "/api/lanes/ultra", "/jobs/nightly", "/usage/x", "/schedules/x",
    "/api/outbox/x", "/machines", "/new", "/s/a/b", "/api/config/x", "/static/../app.py", "/static/%2e%2e/app.py", "/static/a/../../x",
    "/api//config", "/api/config%00", "/static/a\\b", "/sw.js",
    "/api/page-version/", "/api/page-version/x", "/api/page-versions", "/api/page",
    "/x/api/page-version", "/api/page%2Dversion"])
def test_a_path_off_the_list_is_refused(env, path):
    door = env["make"]()
    assert ask(door, path=path)[0] == 403
    assert env["up"].seen == []


def raw_ask(door, target: bytes) -> tuple[int, bytes]:
    """One GET with the request target sent byte for byte (http.client refuses control characters)."""
    with socket.create_connection(("127.0.0.1", door.port), timeout=10) as c:
        c.sendall(b"GET " + target + b" HTTP/1.1\r\nHost: 127.0.0.1:" + str(door.port).encode() + b"\r\n\r\n")
        data = b""
        while chunk := c.recv(65536):
            data += chunk
    return (int(data.split(b" ", 2)[1]) if data.startswith(b"HTTP/") else 0), data   # 0: an answer with no status line (a two-word request line)


@pytest.mark.parametrize("target", [
    b"http://evil.example.test/api/config", b"http://127.0.0.1/api/config", b"https://evil.example.test/", b"*", b"evil.example.test:443", b"",
    b"api/config", b"/api/config#/x", b"/api/config#", b"/api/config?a=1#/api/shell", b"/api/config\x00", b"/api/config%00",
    b"/api/config\x7f", b"/api/con\xc3\xa9", b"/api/config?a=\x01",
    b"/s/a%2fapi%2fshell", b"/s/a%2Fb", b"/s/a%5cb", b"/s/%2e%2e", b"/static/%2e%2e/app.py", b"/static/%2E%2E%2fapp.py", b"/static/a\\b",
    b"/static/a/./b", b"//evil.example.test/api/config"])
def test_a_target_that_is_not_one_listed_origin_form_path_is_refused_and_never_forwarded(env, target):
    door = env["make"]()
    status, _ = raw_ask(door, target)
    assert status in (0, 400, 403) and env["up"].seen == []


def test_the_forwarded_target_is_the_judged_string(env):
    door = env["make"]()
    for target in ("/api/config?a=1&b=%2e%2e%2f", "/s/agent%20two?x=/..", "/static/fonts/a.woff2?v=1?2"):
        env["up"].seen.clear()
        assert raw_ask(door, target.encode())[0] == 200
        assert [x["path"] for x in env["up"].seen] == [target]


@pytest.mark.parametrize("path", ["/", "/chat", "/board", "/overview", "/s/agent-one", "/s/agent%20two", "/static/app.js", "/static/fonts/a.woff2",
                                  "/api/s/42/transcript", "/api/sleeping/agent-one/transcript", "/api/v3/item/proj%3A7", "/api/v3/canvas/9", "/api/resolve/abc",
                                  "/api/chat/session?also=agent-one", "/api/chat/thread?n=5", "/api/lane-names", "/api/board-items", "/api/image/0a1b2c3d-0000-4000-8000-00000000abcd/1f2e3d4c-0000-4000-8000-00000000dcba/0/-1",
                                  "/api/image/aaaa1111/bbbb2222/2/3", "/api/quota", "/api/credit", "/api/spend", "/api/sessions",
                                  "/usage", "/schedules", "/jobs", "/api/usage?week=1", "/api/usage/digest?week=0", "/api/schedules?fresh=1", "/api/jobs",
                                  "/api/page-version", "/api/page-version?t=1"])
def test_the_listed_paths_are_forwarded(env, path):
    door = env["make"]()
    assert ask(door, path=path)[0] == 200
    assert len(env["up"].seen) == 1


# ── a session's question card: read only ─────────────────────────────────────
CARD = b'{"card": {"kind": "choice", "text": "card-words-5555", "title": "card-words-5555", "options": []}}'


@pytest.mark.parametrize("samples", [False, True])
@pytest.mark.parametrize("query", ["", "?host=demo-box"])
def test_the_question_card_is_read_from_sala_web_and_logged_without_its_words(env, samples, query):
    env["up"].answers["/api/s/42/dialog" + query] = (CARD, "application/json")
    door = env["make"](samples=samples)
    status, _, body = ask_logged(env, door, path="/api/s/42/dialog" + query,
                                 headers={"Cookie": COOKIE, "Authorization": BEARER})
    assert status == 200 and body == CARD
    (seen,) = env["up"].seen
    assert (seen["method"], seen["path"]) == ("GET", "/api/s/42/dialog" + query)
    assert seen["headers"][IDENT.lower()] == OWNER
    assert "cookie" not in seen["headers"] and "authorization" not in seen["headers"]
    row = log_lines(env)[-1]
    got = (row["decision"], row["path"], row["upstream_status"], row["bytes"])
    assert got == ("allow", "/api/s/42/dialog", 200, len(CARD))
    assert row["query_keys"] == sorted(k.split("=")[0] for k in query[1:].split("&") if k)
    text = json.dumps(log_lines(env))
    assert "card-words" not in text and "demo-box" not in text


@pytest.mark.parametrize("samples", [False, True])
@pytest.mark.parametrize("method", ["HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
def test_the_question_card_takes_no_other_method(env, samples, method):
    door = env["make"](samples=samples)
    for query in ("", "?host=demo-box"):
        assert ask(door, method, "/api/s/42/dialog" + query)[0] == 403
    assert env["up"].seen == []


@pytest.mark.parametrize("samples", [False, True])
@pytest.mark.parametrize("path", [
    "/api/s/42/dialog/", "/api/s/42/dialog/x", "/api/s/42/dialogs", "/api/s/42/dialo", "/api/s/42/Dialog",
    "/api/s/42/%64ialog", "/api/s/42%2fdialog", "/api/s/42/dialog%00", "/api/s/42/dialog;x", "/api/s//dialog",
    "/api/s/abc/dialog", "/api/s/-1/dialog", "/api/s/1234567890/dialog", "/api/s/demo/42/dialog",
    "/api/s/42/transcript/../dialog", "/api/s/42/%2e%2e/42/dialog", "/x/api/s/42/dialog", "/api/s/42/send/dialog",
    "/api/s/42/dialog?key=1", "/api/s/42/dialog?host=demo-box&pid=1", "/api/s/42/dialog?names=demo",
    "/api/s/42/dialog?=1",
    # no `name`: for a pid with no live session, sala-web would read any tmux session of that name
    "/api/s/42/dialog?name=demo-agent", "/api/s/42/dialog?name=demo-agent&host=demo-box",
    "/api/s/42/dialog?host=demo-box&name=", "/api/s/42/dialog?n%61me=demo-agent"])
def test_a_near_miss_of_the_question_card_never_reaches_sala_web(env, samples, path):
    assert ask(env["make"](samples=samples), path=path)[0] == 403
    assert env["up"].seen == []


@pytest.mark.parametrize("header", ["Forwarded", "X-Forwarded-For", "X-Forwarded-Host", "Cf-Connecting-Ip", "Cf-Ray"])
def test_a_proxied_request_is_refused(env, header):
    door = env["make"]()
    assert ask(door, path="/api/config", headers={header: "198.51.100.7"})[0] == 403
    assert env["up"].seen == []


@pytest.mark.parametrize("host", ["example.test", "example.test:{port}", "127.0.0.1", "127.0.0.1:1", "localhost:1", "192.0.2.1:{port}", "[::2]:{port}"])
def test_a_host_that_is_not_loopback_with_the_doors_port_is_refused(env, host):
    door = env["make"]()
    assert ask(door, path="/api/config", headers={"Host": host.format(port=door.port)})[0] == 403
    assert env["up"].seen == []


def test_localhost_with_the_doors_port_is_served(env):
    door = env["make"]()
    assert ask(door, path="/api/config", headers={"Host": f"localhost:{door.port}"})[0] == 200


def test_the_door_listens_on_loopback_only(env):
    door = env["make"]()
    assert door.server_address[0] == "127.0.0.1"
    assert door.socket.getsockname()[0] == "127.0.0.1"


def test_every_request_is_logged_without_values(env):
    door = env["make"]()
    ask_logged(env, door, path="/api/config?v=" + QUERY_VALUE + "&b=1", headers={"Cookie": COOKIE, "Authorization": BEARER})
    ask_logged(env, door, "POST", "/api/read?z=" + QUERY_VALUE, headers={"Cookie": COOKIE})
    ask_logged(env, door, path="/terminal", headers={"Cookie": COOKIE})
    ask_logged(env, door, path="/api/config", headers={"X-Forwarded-For": "198.51.100.7", "Authorization": BEARER})
    files = list((env["state"] / "view-door").glob("*.jsonl"))
    assert len(files) == 1 and stat.S_IMODE(files[0].stat().st_mode) == 0o600
    assert stat.S_IMODE((env["state"] / "view-door").stat().st_mode) == 0o700
    text = files[0].read_text()
    for secret in (QUERY_VALUE, COOKIE, BEARER, "cookie-secret", "bearer-secret", KEY, OWNER, "198.51.100.7"):
        assert secret not in text
    rows = log_lines(env)
    assert [(r["method"], r["path"], r["decision"], r["reason"], r["upstream_status"]) for r in rows] == [
        ("GET", "/api/config", "allow", None, 200), ("POST", "/api/read", "refuse", "method", None),
        ("GET", "/terminal", "refuse", "path-not-listed", None), ("GET", "/api/config", "refuse", "proxied", None)]
    assert rows[0]["query_keys"] == ["b", "v"] and rows[0]["bytes"] == len(b'{"ok": true}') and rows[1]["query_keys"] == ["z"]
    assert all(r["t"].endswith("Z") and r["event"] == "request" for r in rows)


def test_lang_sets_accept_language_only_when_the_request_has_none_and_shows_the_language(env):
    door = env["make"]("ko")
    ask(door, path="/api/config")
    ask(door, path="/api/config", headers={"Accept-Language": "fr-FR"})
    assert [s["headers"]["accept-language"] for s in env["up"].seen] == ["ko-KR", "fr-FR"]
    assert b'<html lang="ko" data-ui="v3">' in ask(door, path="/chat")[2]
    assert json.loads(ask(door, path="/api/prefs")[2]) == {"lang": "ko", "showAll": False}
    plain = env["make"]()
    ask(plain, path="/api/config")
    assert "accept-language" not in env["up"].seen[-1]["headers"]
    assert b'lang="en"' in ask(plain, path="/chat")[2]


def run_exec(env, *args, timeout=60):
    e = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([sys.executable, "-I", str(SCRIPT), "exec", *args], env=e, capture_output=True, text=True, timeout=timeout)


CHILD = """
import os, sys, urllib.request
url = os.environ['SALA_VIEW_DOOR_URL']
r = urllib.request.urlopen(url + '/api/config?x=1', timeout=10)
open(sys.argv[1], 'w').write(url + ' ' + str(r.status))
sys.exit(7)
"""


def test_exec_runs_the_door_only_while_the_command_runs_and_returns_its_exit_code(env):
    out = env["tmp"] / "child-out"
    p = run_exec(env, "--", sys.executable, "-c", CHILD, str(out))
    assert p.returncode == 7, p.stderr
    url, status = out.read_text().split()
    assert status == "200" and url.startswith("http://127.0.0.1:")
    port = int(url.rsplit(":", 1)[1])
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=2).close()
    rows = log_lines(env)
    assert [r["event"] for r in rows] == ["start", "request", "stop"]
    assert rows[0]["command"] == os.path.basename(sys.executable) and rows[0]["port"] == port and rows[2]["exit"] == 7
    assert str(out) not in json.dumps(rows) and "-c" not in json.dumps(rows)
    assert [s["path"] for s in env["up"].seen] == ["/api/config?x=1"]


def test_exec_exit_codes_for_a_signal_and_a_missing_command(env):
    p = run_exec(env, "--", sys.executable, "-c", "import os, signal; os.kill(os.getpid(), signal.SIGTERM)")
    assert p.returncode == 128 + 15
    p = run_exec(env, "--env", "TEST_DOOR_URL", "--", sys.executable, "-c", "import os, sys; sys.exit(0 if os.environ.get('TEST_DOOR_URL', '').startswith('http://127.0.0.1:') else 3)")
    assert p.returncode == 0
    p = run_exec(env, "--", "no-such-command-for-the-door")
    assert p.returncode == 127
    stops = [r for r in log_lines(env) if r["event"] == "stop"]
    assert [r["exit"] for r in stops] == [143, 0, 127]


def test_exec_refuses_bad_calls_before_starting_anything(env):
    assert run_exec(env).returncode == 2
    assert run_exec(env, "--lang", "fr", "--", "true").returncode == 2
    assert run_exec(env, "--upstream", "http://192.0.2.1:80", "--", "true").returncode == 2
    assert run_exec(env, "--bogus", "--", "true").returncode == 2
    assert log_lines(env) == []


def test_help_and_doc_carry_the_private_content_guard(env):
    h = subprocess.run([sys.executable, "-I", str(SCRIPT), "--help"], capture_output=True, text=True, timeout=30)
    words = " ".join(h.stdout.split())   # the help wraps its lines
    assert h.returncode == 0 and "Private content" in words and GUARD in words and "layout facts only" in words
    doc = (ROOT / "docs" / "subcommands" / "696-view-door.md").read_text()
    assert "Private content" in doc and GUARD in doc and "layout facts only" in doc
    assert VD.HELP == h.stdout


def test_web_proxy_doc_guard_names_real_chats_and_test_content():
    text = " ".join((ROOT / "docs" / "web-proxy.md").read_text().split())
    assert "a render of a real chat stays on this box, never on a board item, canvas, PR or CI artifact; checks use test content" in text


# -- --board ------------------------------------------------------------------------------------------------------------------------------------
FAKE_COOKIE = "fake_ui=fake-render-cookie-5555"


class StubBoard(socketserver.ThreadingMixIn, HTTPServer):      # as the board, it answers the door's question about its name while a request is open
    daemon_threads = True


class StubHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def handle(self):
        with contextlib.suppress(ConnectionResetError):      # the door closes without reading a redirect's body
            super().handle()

    def reply(self):
        self.server.seen.append({"method": self.command, "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}})
        body = b'<div data-ss-fragment="1">board</div>'
        status, location = self.server.redirect or (200, None)
        if self.path == "/demo-board/":      # this board's home at its own name, as the board writes its sign-in link there
            body += f'<a href="{self.server.home}" id="conn-signin">Sign in</a>'.encode()
            status, location = 200, None
        self.send_response(status)
        if location is not None:
            self.send_header("Location", location.format(port=self.server.server_address[1]))
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Set-Cookie", "minted=cookie-secret-6666")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_GET = do_HEAD = do_POST = reply


@pytest.fixture
def board(env):
    stub = StubBoard(("127.0.0.1", 0), StubHandler)
    stub.seen, stub.redirect, stub.home = [], None, "/demo-board/"
    threading.Thread(target=stub.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    cdir = env["tmp"] / "stackshot"
    cdir.mkdir()
    (cdir / "render-cookie").write_text(FAKE_COOKIE + "\n")
    route = VD.BoardRoute(f"http://127.0.0.1:{stub.server_address[1]}", str(cdir))
    door = VD.Door(("unix", str(env["tmp"] / "w.sock")), None, VD.Log(str(env["state"])), route)
    threading.Thread(target=door.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    try:
        yield {"stub": stub, "door": door, "cookie_file": cdir / "render-cookie"}
    finally:
        door.shutdown()
        door.server_close()
        stub.shutdown()
        stub.server_close()


def test_board_link_in_the_served_page_is_the_doors_own_address(env, board):
    html = b'<a id="v3-board" class="v3-board" href="https://board.example.test/x" data-origins="a">Board</a><html lang="en">'
    out = board["door"].RequestHandlerClass.rewritten(type("H", (), {"server": board["door"]})(), html, "/chat")
    assert out.startswith(f'<a id="v3-board" class="v3-board" href="http://127.0.0.1:{board["door"].port}/_board"'.encode())
    assert b"board.example.test" not in out


@pytest.mark.parametrize("path,upstream", [("/_board", "/"), ("/_board/", "/"), ("/_board/items/abc-1", "/items/abc-1"), ("/_board/?q=1", "/?q=1")])
def test_board_frame_paths_reach_the_board_with_the_cookie_only(env, board, path, upstream):
    env["up"].seen.clear()
    status, headers, body = ask(board["door"], path=path, headers={"X-Sala-Shell": "1", "Cookie": "mine=client-cookie-7777"})
    assert status == 200 and b"data-ss-fragment" in body
    seen = board["stub"].seen[-1]
    assert seen["path"] == upstream and seen["headers"]["x-sala-shell"] == "1"
    assert seen["headers"]["cookie"] == FAKE_COOKIE
    assert env["up"].seen == []                       # sala-web never saw the request
    assert not any(k.lower() == "set-cookie" for k in headers)
    assert FAKE_COOKIE.encode() not in body and "fake-render-cookie-5555" not in json.dumps(headers)
    assert "fake-render-cookie-5555" not in "".join(f.read_text() for f in (env["state"] / "view-door").glob("*.jsonl"))


def test_board_head_is_forwarded(env, board):
    assert ask(board["door"], "HEAD", "/_board")[0] == 200
    assert board["stub"].seen[-1]["method"] == "HEAD"


def test_the_cookie_never_goes_to_sala_web(env, board):
    ask(board["door"], path="/api/config")
    ask(board["door"], path="/chat")
    assert env["up"].seen and all("fake-render-cookie-5555" not in json.dumps(s) for s in env["up"].seen)
    assert board["stub"].seen == []


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE"])
def test_a_refused_method_never_reaches_the_board(env, board, method):
    status, _, _ = ask(board["door"], method, "/_board", body=b"x=1" if method != "DELETE" else None)
    assert status == 403 and board["stub"].seen == []


@pytest.mark.parametrize("path", ["/_board/api/x", "/_board/items", "/_board/../chat", "/_board/items/%2e%2e", "/_board//x", "/_boardx", "/_board/items/a%2fb",
                                  "/_board/items/a/answer-frame", "/_board/items/a/answer-tokens", "/_board/items/a/files/1", "/_board/answer-tokens", "/_board/token",
                                  "/_board/ui/login", "/_board/authorize", "/_board/audit/status", "/_board/audit/now", "/_board/runners.json", "/_board/runners/switch",
                                  "/_board/open-counts.json", "/_board/board.md", "/_board/render-stamp", "/_board/canvas/1/revision", "/_board/canvas/1/versions/20260101T000000.000000Z",
                                  "/_board/projects/a/b", "/_board/other/a", "/_board/demo-board", "/_board/api/closed", "/_board/ui/open",
                                  "/_board/static/app.js", "/closed/x", "/items/a", "/fragment-routes.json", "/canvas/1", "/_board/static/0123456789AB.js", "/fonts/../x"])
def test_a_path_off_the_board_list_is_refused(env, board, path):
    status, _, _ = ask(board["door"], path=path)
    assert status == 403 and board["stub"].seen == []


LISTED = ["/fragment-routes.json", "/items/a1", "/items/a1/brief", "/projects/alpha-page", "/infra/alpha-box", "/runners", "/closed", "/projects", "/canvas", "/audits",
          "/search", "/open", "/canvas/7", "/canvas/7/raw", "/static/0123456789ab.js", "/static/0123456789ab.css", "/fonts/a.woff2",
          "/demo-board/", "/demo-board/items/a1", "/demo-board/fragment-routes.json", "/demo-board/projects/alpha-page"]
FILES = ["/canvas/7/raw?fit=1", "/static/0123456789ab.js", "/static/0123456789ab.css", "/fonts/a.woff2", "/demo-board/canvas/7/raw"]


@pytest.mark.parametrize("path", LISTED)
@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_each_listed_board_path_is_forwarded(env, board, path, method):
    status, _, _ = ask_logged(env, board["door"], method, "/_board" + path)
    assert status == 200 and env["up"].seen == []
    seen = board["stub"].seen[-1]
    assert (seen["method"], seen["path"], seen["headers"]["cookie"]) == (method, path, FAKE_COOKIE)
    row = log_lines(env)[-1]
    assert (row["path"], row["decision"]) == ("/_board" + path, "allow")


@pytest.mark.parametrize("path", LISTED)
def test_a_post_on_a_listed_board_path_is_refused(env, board, path):
    assert ask(board["door"], "POST", "/_board" + path, body=b"x=1")[0] == 403
    assert board["stub"].seen == []


@pytest.mark.parametrize("path", FILES)
def test_a_file_the_board_names_by_its_own_address_reaches_the_board(env, board, path):
    assert ask(board["door"], path=path)[0] == 200
    assert board["stub"].seen[-1]["path"] == path and env["up"].seen == []


BRIEFS = ["/items/a1/brief", "/demo-board/items/a1/brief?x=1"]


@pytest.mark.parametrize("path", BRIEFS)
@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_an_items_brief_is_read_at_the_boards_own_address(env, board, path, method):
    assert ask(board["door"], method, path, headers={"Sec-Fetch-Dest": "empty"})[0] == 200
    seen = board["stub"].seen[-1]
    assert (seen["method"], seen["path"], seen["headers"]["sec-fetch-dest"]) == (method, path, "empty")
    assert env["up"].seen == []


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE"])
@pytest.mark.parametrize("path", BRIEFS)
def test_an_items_brief_takes_no_write(env, board, path, method):
    assert ask(board["door"], method, path, body=b"x=1" if method != "DELETE" else None)[0] == 403
    assert board["stub"].seen == []


BESIDE_BRIEF = ["/items/a1", "/items/a1/brief/", "/items/a1/briefs", "/items/brief", "/items/a1/answer",
                "/items/a1/answer-frame",
                "/items/a1/files/1", "/items/a%2fb/brief", "/other-board/items/a1/brief"]


@pytest.mark.parametrize("path", BESIDE_BRIEF)
def test_a_path_beside_an_items_brief_is_refused(env, board, path):
    assert ask(board["door"], path=path)[0] == 403
    assert all(s["path"] == "/other-board/" for s in board["stub"].seen) and env["up"].seen == []


def test_a_board_under_a_path_answers_a_brief_there(env, board):
    board["door"].board.prefix = "/demo-board"
    assert ask(board["door"], path="/demo-board/items/a1/brief")[0] == 200
    assert board["stub"].seen[-1]["path"] == "/demo-board/items/a1/brief"


def test_a_board_under_a_path_answers_at_that_path_only(env, board):
    board["door"].board.prefix = "/demo-board"
    for path, upstream in (("/_board/closed?q=1", "/demo-board/closed?q=1"), ("/demo-board/canvas/7/raw", "/demo-board/canvas/7/raw"),
                           ("/demo-board/static/0123456789ab.js", "/demo-board/static/0123456789ab.js")):
        assert ask(board["door"], path=path)[0] == 200
        assert board["stub"].seen[-1]["path"] == upstream
    board["stub"].seen.clear()
    refused = ("/canvas/7/raw", "/demo-board/closed", "/demo-board/items/a1", "/items/a1/brief",
               "/_board/other-board/closed")
    for path in refused:
        assert ask(board["door"], path=path)[0] == 403
    assert board["stub"].seen == []


def test_the_shell_header_goes_on_only_when_the_render_sends_it(env, board):
    ask(board["door"], path="/_board/closed", headers={"X-Sala-Shell": "1"})
    ask(board["door"], path="/_board/canvas/7", headers={"Sec-Fetch-Dest": "iframe"})
    fragment, frame = (s["headers"] for s in board["stub"].seen)
    assert fragment["x-sala-shell"] == "1"
    assert "x-sala-shell" not in frame and frame["sec-fetch-dest"] == "iframe"


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
@pytest.mark.parametrize("location,relayed", [("/demo-board/items/a1", "/_board/demo-board/items/a1"), ("a1?x=1#c", "/_board/items/a1?x=1#c"),
                                              ("http://127.0.0.1:{port}/items/a1/brief", "/_board/items/a1/brief")])
def test_a_redirect_on_the_same_board_stays_on_the_door(env, board, status, location, relayed):
    board["stub"].redirect = (status, location)
    got, headers, body = ask(board["door"], path="/_board/items/a0")
    assert (got, headers["Location"], body) == (status, relayed, b"")
    assert not any(k.lower() == "set-cookie" for k in headers)


@pytest.mark.parametrize("location", ["https://elsewhere.example.test/items/a1", "//elsewhere.example.test/items/a1", "http://127.0.0.1:1/items/a1",
                                      "https://127.0.0.1:{port}/items/a1", "http://user@127.0.0.1:{port}/items/a1", "http://127.0.0.1:99999/items/a1",
                                      "/ui/login?next=/items/a1", "/items/a1/answer-frame", "/items/%2e%2e/token", ""])
def test_any_other_redirect_is_refused(env, board, location):
    board["stub"].redirect = (302, location)
    status, headers, body = ask_logged(env, board["door"], path="/_board/items/a0")
    assert status == 403 and b"board-redirect-not-listed" in body and "Location" not in headers
    row = log_lines(env)[-1]
    assert (row["decision"], row["reason"], row["upstream_status"]) == ("refuse", "board-redirect-not-listed", 302)


def test_a_redirect_out_of_the_boards_path_is_refused(env, board):
    board["door"].board.prefix = "/demo-board"
    board["stub"].redirect = (302, "/other-board/items/a1")
    assert ask(board["door"], path="/_board/items/a0")[0] == 403


def test_a_missing_cookie_file_is_a_clear_refusal_and_nothing_is_sent(env, board):
    board["cookie_file"].unlink()
    status, _, body = ask(board["door"], path="/_board")
    assert status == 503 and b"board-cookie-missing" in body and board["stub"].seen == []
    assert ask(board["door"], path="/api/config")[0] == 200   # the rest of the door still works


def test_a_cookie_file_that_is_not_one_cookie_line_is_refused(env, board):
    board["cookie_file"].write_text("a=b; c=d\n")
    assert ask(board["door"], path="/_board")[0] == 503 and board["stub"].seen == []


def test_the_board_paths_are_refused_when_the_switch_is_off(env):
    door = env["make"]()
    status, _, _ = ask(door, path="/_board")
    assert status == 403
    assert not env["up"].seen


def test_the_cookie_goes_to_the_pinned_host_only():
    r = VD.BoardRoute("https://board.example.test/stackshot-dev", "/nonexistent")
    assert (r.scheme, r.host, r.port, r.prefix) == ("https", "board.example.test", 443, "/stackshot-dev")
    assert r.cookie_file.endswith("render-cookie")
    for bad in ("", "ftp://x.test", "http://board.example.test", "https://x.test/?a=1"):
        with pytest.raises(ValueError):
            VD.BoardRoute(bad, "/nonexistent")


def test_exec_board_needs_a_board_url(env, monkeypatch):
    monkeypatch.delenv("SALA_BOARD_URL", raising=False)
    p = run_exec(env, "--board", "--", sys.executable, "-c", "pass")
    assert p.returncode == 2 and "SALA_BOARD_URL" in p.stderr


NOT_THE_BOARDS = ["/answer-tokens/", "/sessions/search", "/routing/closed", "/colors/", "/render-stamp/", "/sessions/canvas/1/raw",
                  "/sessions/static/0123456789ab.js", "/drive/fonts/x"]


@pytest.mark.parametrize("path", ["/_board" + p for p in NOT_THE_BOARDS[:5]] + NOT_THE_BOARDS[5:] + ["/_board" + p for p in NOT_THE_BOARDS[5:]])
def test_a_route_of_the_board_server_is_not_taken_as_a_boards_name(env, board, path):
    assert ask(board["door"], path=path)[0] == 403
    assert board["stub"].seen == []


@pytest.mark.parametrize("location", NOT_THE_BOARDS)
def test_a_redirect_to_a_route_of_the_board_server_is_refused(env, board, location):
    board["stub"].redirect = (302, location)
    status, headers, _ = ask(board["door"], path="/_board/items/a0")
    assert status == 403 and "Location" not in headers
    assert [s["path"] for s in board["stub"].seen] == ["/items/a0"]


@pytest.mark.parametrize("path", ["/_board/other-board/items/a1", "/_board/other-board/", "/other-board/canvas/7/raw"])
def test_a_name_that_is_not_the_boards_own_is_refused(env, board, path):
    assert ask(board["door"], path=path)[0] == 403
    assert all(s["path"] == "/other-board/" for s in board["stub"].seen)      # only the question, never the address asked for


def test_the_boards_name_is_asked_of_the_board_once(env, board):
    for path in ("/_board/demo-board/items/a1", "/_board/demo-board/closed"):
        assert ask(board["door"], path=path)[0] == 200
    assert ask(board["door"], path="/_board/other-board/closed")[0] == 403
    assert [s["path"] for s in board["stub"].seen] == ["/demo-board/", "/demo-board/items/a1", "/demo-board/closed"]


def test_a_board_that_does_not_name_itself_gets_no_name(env, board):
    board["stub"].home = "/"
    assert ask(board["door"], path="/_board/demo-board/items/a1")[0] == 403
    assert [s["path"] for s in board["stub"].seen] == ["/demo-board/"]


@pytest.mark.parametrize("path", ["/items/%00", "/items/%0d%0a", "/items/a%09b", "/projects/a%7f", "/items/%c2%85"])
def test_a_control_character_in_a_board_path_is_refused(env, board, path):
    assert ask(board["door"], path="/_board" + path)[0] == 403
    assert board["stub"].seen == []
    board["stub"].redirect = (302, path)
    assert ask(board["door"], path="/_board/items/a0")[0] == 403


@pytest.mark.parametrize("value", ["0", "true", "1, 1", "11"])
def test_the_shell_header_goes_on_only_as_the_value_the_shell_sends(env, board, value):
    assert ask(board["door"], path="/_board/closed", headers={"X-Sala-Shell": value})[0] == 200
    assert "x-sala-shell" not in board["stub"].seen[-1]["headers"]


# ── samples ──────────────────────────────────────────────────────────────────
SAMPLED = [
    "/api/bedrock-key", "/api/s/1/logincard", "/api/s/1/usagecard", "/api/outbox/demo", "/api/lanes/ultra", "/api/machines", "/api/harness",
    "/api/usage/replies", "/api/schedules/nightly/runs", "/api/jobs/nightly/runs", "/api/search", "/api/profile", "/api/colors/combos", "/api/spawn/options",
    "/api/spawn/projects", "/api/spawn/suggest", "/api/spawn/item",
]
PICTURES = ["/api/avatar/demo", "/api/upload-image/demo.png", "/api/upload/folder/a.JPG", "/api/file-image/aaaa1111/bbbb2222/1/1", "/api/md-image/aaaa1111/bbbb2222/1/1"]
SHELL_HTML = b'<!DOCTYPE html>\n<html lang="en" data-ui="v3"><head><base href="./"></head><body>shell</body></html>'


# Every epoch a sample carries, by path, key and unit: the unit is the one the real producer of that answer writes (seconds "s", milliseconds "ms"). The
# producers that are cheap to run are run below; the others are machines.py and usagecard.py (s), search.py (from/to s, ts ms), schedules.zone_time (s),
# usage.py (generated s), bedrockcard.figures (the starts, s).
EPOCHS = {
    "/api/bedrock-key": {"fetchedAt": "ms", "weekStart": "s", "lastWeekStart": "s", "monthStart": "s", "lastMonthStart": "s"},
    "/api/s/1/usagecard": {"card.resetsAt": "s"},
    "/api/outbox/demo": {"messages.created": "ms", "messages.updated": "ms"},
    "/api/machines": {"generated": "s", "updated": "s", "machines.ts": "s", "machines.cards.alerts.at": "s"},
    "/api/usage/replies": {"generated": "s"},
    "/api/schedules/nightly/runs": {"runs.start.epoch": "s", "runs.end.epoch": "s"},
    "/api/jobs/nightly/runs": {"runs.start.epoch": "s", "runs.end.epoch": "s"},
    "/api/search": {"from": "s", "to": "s", "results.ts": "ms"},
}


def unit_of(value: float) -> str:
    return "ms" if value > 1e11 else "s"


def epochs(doc, at: str = "") -> dict:
    """{dotted key: unit} of every number in a document that is large enough to be a time."""
    if isinstance(doc, dict):
        return {k: v for key, child in doc.items() for k, v in epochs(child, f"{at}.{key}" if at else key).items()}
    if isinstance(doc, list):
        return {k: v for child in doc for k, v in epochs(child, at).items()}
    return {at: unit_of(doc)} if isinstance(doc, (int, float)) and doc > 1e9 else {}


@pytest.mark.parametrize("path", SAMPLED)
def test_a_samples_times_are_in_the_unit_the_real_answer_uses(path):
    content_type, body = VD.SAMPLES.answer(path, "", time.time())
    assert epochs(json.loads(body)) == EPOCHS.get(path, {})


def test_the_units_the_sample_times_are_held_to_are_the_real_producers(tmp_path):
    from sala_web import bedrockcard, outbox, swr

    async def nothing():
        return {}

    reading = swr.Revalidating(None, 60, 60, {})
    asyncio.run(reading._run(nothing))
    assert unit_of(reading.state["fetchedAt"]) == EPOCHS["/api/bedrock-key"]["fetchedAt"]
    entry, _ = outbox.Outbox(tmp_path).add("demo", "text", [])
    for key in ("created", "updated"):
        assert unit_of(entry[key]) == EPOCHS["/api/outbox/demo"][f"messages.{key}"]
    starts = bedrockcard.figures({}, [], datetime.now(timezone.utc), None)
    for key in ("weekStart", "lastWeekStart", "monthStart", "lastMonthStart"):
        assert unit_of(starts[key]) == EPOCHS["/api/bedrock-key"][key]


@pytest.mark.parametrize("path", SAMPLED)
def test_a_refused_read_a_card_draws_from_is_answered_by_the_door_and_sala_web_sees_nothing(env, path):
    door = env["make"](samples=True)
    status, headers, body = ask_logged(env, door, path=path + "?q=" + QUERY_VALUE)
    assert status == 200 and headers["Content-Type"] == "application/json" and headers["Cache-Control"] == "no-store"
    assert json.loads(body) and env["up"].seen == []
    row = log_lines(env)[-1]
    assert (row["decision"], row["reason"], row["upstream_status"], row["bytes"]) == ("sample", "data", None, len(body))
    status, _, head = ask_logged(env, door, "HEAD", path)
    assert status == 200 and head == b"" and env["up"].seen == []


@pytest.mark.parametrize("path", PICTURES)
def test_a_refused_picture_is_a_drawing_that_says_sample(env, path):
    status, headers, body = ask_logged(env, env["make"](samples=True), path=path)
    assert status == 200 and headers["Content-Type"] == "image/svg+xml" and b">SAMPLE</text>" in body
    assert env["up"].seen == [] and log_lines(env)[-1]["reason"] == "picture"


@pytest.mark.parametrize("path, base", [("/machines", "./"), ("/harness", "./"), ("/new", "./"), ("/side", "./"), ("/search", "./"), ("/find", "./"),
                                        ("/lane/ultra", "../"), ("/jobs/nightly", "../"), ("/jobs/nightly/on/box", "../../../")])
def test_a_refused_page_is_the_listed_shell_drawn_at_its_address(env, path, base):
    env["up"].answers["/overview"] = (SHELL_HTML, "text/html; charset=utf-8")
    status, _, body = ask_logged(env, env["make"](samples=True), path=path + "?q=" + QUERY_VALUE, headers={"If-None-Match": '"x"'})
    assert status == 200 and f'<base href="{base}">'.encode() in body and b'id="view-door-sample"' in body
    (seen,) = env["up"].seen
    assert seen["path"] == "/overview" and "if-none-match" not in seen["headers"]
    row = log_lines(env)[-1]
    assert (row["decision"], row["reason"], row["path"]) == ("sample", "page", path)


@pytest.mark.parametrize("path", ["/terminal", "/tty", "/tty/ws", "/tty/token", "/tty/x", "/sample-shell/x", "/api/shell/open", "/api/shell/keys", "/api/debug/timing", "/api/upload", "/api/upload/abc/f.txt",
                                  "/api/push/key", "/api/spawn", "/api/s/1/send", "/api/spawn/job/1", "/api/lanes/ultra/switch", "/sw.js",
                                  "/api/outbox/..", "/api/lanes/%2e%2e", "/api//machines", "/api/avatar/a%2fb"])
def test_with_samples_on_everything_else_is_still_refused(env, path):
    status, _, body = ask(env["make"](samples=True), path=path)
    assert status == 403 and body == b"refused: path-not-listed\n" and env["up"].seen == []


@pytest.mark.parametrize("path", SAMPLED + ["/machines", "/api/config"])
@pytest.mark.parametrize("method", ["POST", "DELETE"])
def test_with_samples_on_a_write_is_refused_and_never_answered(env, path, method):
    status, _, body = ask(env["make"](samples=True), method, path)
    assert status == 403 and body == b"refused: method\n" and env["up"].seen == []


def test_with_samples_on_the_other_rules_still_stand(env):
    door = env["make"](samples=True)
    assert ask(door, path="/api/bedrock-key", headers={"X-Forwarded-For": "192.0.2.1"})[2] == b"refused: proxied\n"
    assert ask(door, path="/api/bedrock-key", headers={"Host": "demo.example.test"})[2] == b"refused: host-not-loopback\n"
    assert env["up"].seen == []


def test_the_card_switches_read_on_and_nothing_else_of_the_config_changes(env):
    env["up"].answers["/api/config"] = (b'{"loginCard": false, "usageCard": false, "host": "demo"}', "application/json")
    door = env["make"](samples=True)
    assert json.loads(ask_logged(env, door, path="/api/config")[2]) == {"loginCard": True, "usageCard": True, "host": "demo"}
    assert (log_lines(env)[-1]["decision"], log_lines(env)[-1]["reason"]) == ("sample", "switches-on")
    env["up"].answers["/api/config"] = (b'{"loginCard": true, "usageCard": true}', "application/json")
    assert ask_logged(env, door, path="/api/config")[2] == b'{"loginCard": true, "usageCard": true}'
    assert log_lines(env)[-1]["decision"] == "allow"
    env["up"].answers["/api/config"] = (b'{"loginCard": false}', "application/json")
    assert ask(env["make"](), path="/api/config")[2] == b'{"loginCard": false}'


def test_the_terminal_is_a_stand_in_the_door_answers_itself(env):
    door = env["make"](samples=True)
    status, headers, body = ask_logged(env, door, path="/tty/?arg=a-real-session")
    assert status == 200 and headers["Content-Type"].startswith("text/html")
    assert b"SAMPLE terminal: invented text, not a real shell" in body and b"a-real-session" not in body and b"WebSocket" not in body
    assert env["up"].seen == []
    assert log_lines(env)[-1]["decision"] == "sample"


@pytest.mark.parametrize("method, path, headers", [("GET", "/tty/", {"Upgrade": "websocket", "Connection": "Upgrade"}), ("POST", "/tty/", {}),
                                                   ("POST", "/api/shell/open", {}), ("POST", "/api/shell/keys", {}), ("POST", "/api/shell/keylog", {}),
                                                   ("POST", "/sample-shell", {})])
def test_the_stand_in_takes_no_socket_and_no_write(env, method, path, headers):
    door = env["make"](samples=True)
    assert ask(door, method, path, headers=headers)[0] == 403
    assert env["up"].seen == []


@pytest.mark.parametrize("path", ["/tty/", "/sample-shell"])
def test_without_samples_the_terminal_and_the_drawer_page_are_refused(env, path):
    door = env["make"]()
    assert ask(door, path=path)[0] == 403
    assert env["up"].seen == []


def test_the_drawer_page_is_the_listed_shell_with_its_opener(env):
    env["up"].answers["/overview"] = (b'<!DOCTYPE html>\n<html lang="en"><head><base href="./"></head><body><script src="static/app.js"></script></body></html>',
                                      "text/html; charset=utf-8")
    door = env["make"](samples=True)
    status, _, body = ask(door, path="/sample-shell")
    assert status == 200 and b'id="view-door-drawer"' in body
    assert [x["path"] for x in env["up"].seen] == ["/overview"]
    assert b'id="view-door-drawer"' not in ask(door, path="/overview")[2]   # no other page opens it


REAL = b"https://terminal.example.test/?arg="


@pytest.mark.parametrize("with_board", [False, True], ids=["no-board", "board"])
@pytest.mark.parametrize("samples", [True, False], ids=["samples", "no-samples"])
def test_no_payload_names_the_machines_terminal(env, samples, with_board):
    doc = b'{"terminalUrl":"' + REAL + b'","host":"demo \\"terminalUrl\\""}'
    stream = b"retry: 1000\n\nevent: config\ndata: " + doc + b"\n\nevent: hello\ndata: {}\n\n"
    env["up"].answers["/api/config"] = (doc, "application/json")
    for path in ("/api/stream", "/api/s/1/stream"):
        env["up"].answers[path] = (stream, "text/event-stream; charset=utf-8")
    door = env["make"](samples=samples)
    if with_board:
        door.board = VD.BoardRoute("http://127.0.0.1:9", str(env["tmp"]))
    status, headers, body = ask(door, path="/api/config", headers={"If-None-Match": '"x"'})
    assert status == 200 and int(headers["Content-Length"]) == len(body)
    assert json.loads(body) == {"terminalUrl": "tty/?arg=", "host": 'demo "terminalUrl"'}
    assert "if-none-match" not in env["up"].seen[-1]["headers"]
    for path in ("/api/stream", "/api/s/1/stream"):
        body = ask(door, path=path)[2]
        assert body == stream.replace(REAL, b"tty/?arg="), body


@pytest.mark.parametrize("location", ["https://new.example.test/sessions/overview", "//new.example.test/x", "/\\new.example.test/x", "HTTP://127.0.0.1:9/x"])
@pytest.mark.parametrize("samples", [True, False], ids=["samples", "no-samples"])
def test_a_redirect_off_the_door_is_refused(env, samples, location):
    env["up"].redirects = {"/overview": location}
    door = env["make"](samples=samples)
    for path in ("/overview",) + (("/machines",) if samples else ()):   # a sample page is drawn from /overview
        status, headers, body = ask_logged(env, door, path=path)
        assert status == 403 and "Location" not in headers and body == b"refused: redirect-off-door\n"


@pytest.mark.parametrize("location", ["./overview", "../overview?x=1", "/terminal?arg=demo"])
def test_a_redirect_that_stays_on_the_door_is_relayed(env, location):
    env["up"].redirects = {"/schedules": location}
    status, headers, _ = ask(env["make"](), path="/schedules")
    assert status == 302 and headers["Location"] == location


@pytest.mark.parametrize("path", ["/machines", "/harness", "/new", "/side", "/search", "/find", "/lane/demo", "/jobs/demo"])
def test_no_other_page_the_door_draws_opens_the_drawer(env, path):
    env["up"].answers["/overview"] = (b'<!DOCTYPE html>\n<html lang="en"><head><base href="./"></head><body><script src="static/app.js"></script></body></html>',
                                      "text/html; charset=utf-8")
    status, _, body = ask(env["make"](samples=True), path=path)
    assert status == 200 and b'id="view-door-drawer"' not in body


def test_exec_answers_samples_unless_no_samples(env):
    get = "import os,urllib.request,urllib.error\nu=os.environ['SALA_VIEW_DOOR_URL'].rstrip('/')+'/api/bedrock-key'\n" \
          "try: print(urllib.request.urlopen(u).status)\nexcept urllib.error.HTTPError as e: print(e.code)"
    assert run_exec(env, "--", sys.executable, "-c", get).stdout.strip() == "200"
    assert run_exec(env, "--no-samples", "--", sys.executable, "-c", get).stdout.strip() == "403"
    assert env["up"].seen == []


@pytest.mark.parametrize("path", ["/_board/open-counts.json", "/_board/runners.json", "/_board/audit/status"])
def test_the_shells_board_chips_are_drawn_from_samples_and_the_board_sees_nothing(env, board, path):
    board["door"].samples = VD.SAMPLES
    status, _, body = ask(board["door"], path=path)
    assert status == 200 and json.loads(body)
    assert ask(board["door"], "HEAD", path)[0] == 200
    assert ask(board["door"], "POST", path)[0] == 403
    assert board["stub"].seen == [] and env["up"].seen == []


def test_a_board_chip_is_refused_when_the_board_is_off(env):
    assert ask(env["make"](samples=True), path="/_board/open-counts.json")[0] == 403


# -- --sample-board --------------------------------------------------------------------------------------------------------------------------

# A stand-in for uv and for the `stackshot` it would install: `uv sync` writes the server into UV_PROJECT_ENVIRONMENT/bin. The server notes its PID, its
# environment's names and every request's headers in files beside the fake uv.
FAKE_SERVER = """#!{python}
import http.server, json, os, sys
here = {here!r}
open(here + "/pid", "w").write(str(os.getpid()))
open(here + "/env", "w").write(json.dumps(sorted(os.environ)))

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        open(here + "/seen", "a").write(json.dumps([self.path, {{k.lower(): v for k, v in self.headers.items()}}]) + "\\n")
        body = b"sample page " + self.path.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        if self.path != "/render-stamp?live=1":
            self.send_header("Content-Length", str(len(body)))
        self.send_header("Set-Cookie", "minted=cookie-secret-4444")
        self.end_headers()
        self.wfile.write(body)

s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
print(json.dumps({{"url": "http://127.0.0.1:%d" % s.server_address[1], "pages": {{}}}}), flush=True)
s.serve_forever()
"""
FAKE_UV = """#!{python}
import json, os, sys
here = {here!r}
open(here + "/uv-args", "w").write(json.dumps(sys.argv[1:]))
bin = os.path.join(os.environ["UV_PROJECT_ENVIRONMENT"], "bin")
os.makedirs(bin, exist_ok=True)
with open(os.path.join(bin, "stackshot"), "w") as f:
    f.write({server!r})
os.chmod(os.path.join(bin, "stackshot"), 0o755)
"""
# The wrapped command: each path through the door, with credentials of its own.
ASK_PATHS = """
import json, os, sys, urllib.request
out = []
for path in sys.argv[2:]:
    r = urllib.request.Request(os.environ["SALA_VIEW_DOOR_URL"] + path, headers={"Cookie": "mine=client-cookie-7777", "Authorization": "Bearer bearer-secret-2222", "X-Sala-Shell": "1"})
    try:
        with urllib.request.urlopen(r, timeout=10) as a:
            out.append([path, a.status, a.read().decode(), a.headers.get("Set-Cookie")])
    except urllib.error.HTTPError as e:
        out.append([path, e.code, e.read().decode(), None])
open(sys.argv[1], "w").write(json.dumps(out))
"""


@pytest.fixture
def sample(env, monkeypatch):
    here = env["tmp"] / "fake"
    checkout = env["tmp"] / "checkout"
    here.mkdir()
    checkout.mkdir()
    (checkout / "pyproject.toml").write_text("[project]\nname = 'demo'\n")
    uv = here / "uv"
    uv.write_text(FAKE_UV.format(python=sys.executable, here=str(here), server=FAKE_SERVER.format(python=sys.executable, here=str(here))))
    uv.chmod(0o755)
    home = env["tmp"] / "home"
    (home / ".config" / "stackshot").mkdir(parents=True)
    (home / ".config" / "stackshot" / "render-cookie").write_text("fake_ui=fake-render-cookie-5555\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SALA_STACKSHOT_DIR", str(checkout))
    monkeypatch.setenv("SALA_STACKSHOT_UV", str(uv))
    monkeypatch.setenv("SALA_BOARD_URL", "https://board.example.test")   # never asked: the sample takes its place
    monkeypatch.setenv("DEMO_API_TOKEN", "token-secret-8888")
    return {"here": here, "checkout": checkout}


def gone(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def test_exec_sample_board_serves_the_board_paths_from_the_sample_without_any_credential(env, sample):
    out = env["tmp"] / "answers"
    paths = ["/_board", "/_board/items/s1/brief", "/_board/projects/sample-app", "/fonts/a.woff2", "/render-stamp?live=1", "/favicon.svg",
             "/answer-tokens?ids=s1,s2", "/_board/fragment-routes.json"]
    p = run_exec(env, "--sample-board", "--", sys.executable, "-c", ASK_PATHS, str(out), *paths, "/_board/token", "/items/s1")
    assert p.returncode == 0, p.stderr
    answers = json.loads(out.read_text())
    assert [a[1] for a in answers] == [200] * len(paths) + [403, 403]
    assert answers[1][2] == "sample page /items/s1/brief" and all(a[3] is None for a in answers)
    seen = [json.loads(line) for line in (sample["here"] / "seen").read_text().splitlines()]
    assert [s[0] for s in seen] == ["/", "/items/s1/brief", "/projects/sample-app", "/fonts/a.woff2", "/render-stamp?live=1", "/favicon.svg",
                                    "/answer-tokens?ids=s1,s2", "/fragment-routes.json"]
    assert all(s[1]["x-sala-shell"] == "1" for s in seen if s[0] in ("/", "/fragment-routes.json", "/items/s1/brief"))   # the page's fragment is asked for as one
    sent = json.dumps(seen)
    for secret in ("cookie", "authorization", IDENT.lower(), KEY_HEADER.lower(), "fake-render-cookie-5555", "client-cookie", "bearer-secret", KEY, OWNER):
        assert secret not in sent
    assert env["up"].seen == []
    names = json.loads((sample["here"] / "env").read_text())
    assert not [n for n in names if n.startswith("SALA_") or n == "DEMO_API_TOKEN"]
    args = json.loads((sample["here"] / "uv-args").read_text())
    assert args[0] == "sync" and "--frozen" in args and str(sample["checkout"]) in args
    assert os.listdir(sample["checkout"]) == ["pyproject.toml"]
    assert gone(int((sample["here"] / "pid").read_text()))


def test_exec_sample_board_stops_the_server_when_the_command_fails_or_the_door_is_signalled(env, sample):
    p = run_exec(env, "--sample-board", "--", "/nonexistent-command")
    assert p.returncode == 127 and gone(int((sample["here"] / "pid").read_text()))
    child = "import os, signal, time; os.kill(os.getppid(), signal.SIGTERM); time.sleep(30)"
    p = run_exec(env, "--sample-board", "--", sys.executable, "-c", child)
    assert p.returncode == 128 + 15 and gone(int((sample["here"] / "pid").read_text()))


def test_exec_sample_board_refuses_a_second_board_and_a_missing_checkout(env, sample, monkeypatch):
    p = run_exec(env, "--sample-board", "--board", "--", "true")
    assert p.returncode == 2 and not (sample["here"] / "uv-args").exists()
    monkeypatch.setenv("SALA_STACKSHOT_DIR", str(env["tmp"] / "no-checkout"))
    p = run_exec(env, "--sample-board", "--", "true")
    assert p.returncode == 2 and "stackshot checkout" in p.stderr


@pytest.fixture
def sample_door(env, board):
    """A door on the sample route, the stub board standing in for the sample server."""
    door = VD.Door(("unix", str(env["tmp"] / "w.sock")), None, VD.Log(str(env["state"])),
                   VD.SampleBoard(f"http://127.0.0.1:{board['stub'].server_address[1]}"), samples=True)
    threading.Thread(target=door.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    try:
        yield door
    finally:
        door.shutdown()
        door.server_close()


@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_the_samples_answer_tokens_are_asked_of_the_sample_with_no_credential(env, board, sample_door, method):
    env["up"].seen.clear()
    status, headers, _ = ask(sample_door, method, "/answer-tokens?ids=s1,s2",
                             headers={"Accept": "application/json", "Cookie": "mine=client-cookie-7777", "Authorization": "Bearer bearer-secret-2222",
                                      IDENT: OWNER, KEY_HEADER: KEY})
    assert status == 200 and not any(k.lower() == "set-cookie" for k in headers)
    [seen] = board["stub"].seen
    assert (seen["method"], seen["path"], seen["headers"]["accept"]) == (method, "/answer-tokens?ids=s1,s2", "application/json")
    assert not {"cookie", "authorization", IDENT.lower(), KEY_HEADER.lower()} & set(seen["headers"])
    assert env["up"].seen == []


@pytest.mark.parametrize("path", ["/answer-tokens/", "/answer-tokens/s1", "/answer-tokensx",    # longer
                                  "/answer%2Dtokens", "/%61nswer-tokens", "/answer-token%73",     # percent-encoded
                                  "/Answer-Tokens", "/ANSWER-TOKENS"])                            # another letter case
@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_only_the_exact_answer_tokens_path_is_asked_of_the_sample(env, board, sample_door, path, method):
    env["up"].seen.clear()
    assert ask(sample_door, method, path + "?ids=s1,s2")[0] == 403
    assert board["stub"].seen == [] and env["up"].seen == []


@pytest.mark.parametrize("path", ["/answer-tokens", "/_board/items/s1/answer", "/items/s1/answer", "/_board/fragment-routes.json"])
@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_the_sample_takes_no_write(env, board, sample_door, path, method):
    env["up"].seen.clear()
    status, _, body = ask(sample_door, method, path)
    assert (status, body) == (403, b"refused: method\n") and board["stub"].seen == [] and env["up"].seen == []


@pytest.mark.parametrize("path", ["/answer-tokens", "/answer-tokens?ids=a1", "/_board/answer-tokens?ids=a1", "/demo-board/answer-tokens?ids=a1"])
@pytest.mark.parametrize("method", ["GET", "HEAD", "POST"])
def test_the_real_boards_answer_tokens_are_refused(env, board, path, method):
    env["up"].seen.clear()
    board["door"].samples = VD.SAMPLES
    assert ask(board["door"], method, path)[0] == 403
    assert env["up"].seen == [] and not [s for s in board["stub"].seen if "answer-tokens" in s["path"]]
