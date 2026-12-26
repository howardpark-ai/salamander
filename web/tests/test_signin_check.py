"""The question to the board server (signin_check.py, web/readme/217-the-sign-in-check.md): what is sent, how the reply is read, which door a request came
in by and how a member's name is written in a log line. What is done with the answer is test_signin_gate.py's.

The board server is a stand-in on loopback; the pass is a stand-in script's (SALA_STACKSHOT_KEY_PY). Addresses are made up.

What a wrong answer costs: a reply read as yes that is not the contract's; an address or a pass in what is returned; a redirect or a refused status taken for
an answer.

Not covered: the board server's own rules (its contract's tests), a real key and its approval."""

from __future__ import annotations

import json
import stat
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from sala_web import signin_check as SIC

ADDRESS = "user@example.test"
PASS = "ssp_standin-pass-for-the-test"


# --- the reply ---------------------------------------------------------------------------------------------------------------------------------

def body(**over):
    d = {"allowed": True, "reason": "admin", "member": "Pat", "expires_at": 4_000_000_000}
    d.update(over)
    return json.dumps(d).encode()


def test_a_reply_of_the_contracts_shape_is_read():
    assert SIC.read_answer(body()) == SIC.Answer(True, "admin", "Pat", 4_000_000_000.0)
    assert SIC.read_answer(body(allowed=False, reason="not_admin", member=None)).allowed is False


@pytest.mark.parametrize("raw", [b"", b"<html>", b"[]", b"null", b'{"allowed": true}', body(allowed="yes"), body(allowed=1), body(reason=""),
                                 body(reason="Not Admin"), body(reason="no_answer"), body(member=5), body(expires_at="soon"), body(expires_at=True),
                                 b'{"allowed": true, "reason": "admin", "member": null, "expires_at": NaN}'])
def test_any_other_reply_is_no_answer(raw):
    a = SIC.read_answer(raw)
    assert a.allowed is None and a.reason == "no_answer" and a.why == "unreadable"


# --- the question ------------------------------------------------------------------------------------------------------------------------------

class Server:
    def __init__(self):
        self.calls: list[dict] = []
        self.statuses: list[int] = []        # one per call to come; none left = 200
        self.reply = body()
        self.delay = 0.0
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.calls.append({"path": self.path, "bearer": self.headers.get("Authorization"), "type": self.headers.get("Content-Type"),
                                    "body": json.loads(raw)})
                time.sleep(outer.delay)
                status = outer.statuses.pop(0) if outer.statuses else 200
                self.send_response(status)
                if status == 302:
                    self.send_header("Location", "/elsewhere")
                self.send_header("Content-Length", str(len(outer.reply)))
                self.end_headers()
                self.wfile.write(outer.reply)

            def do_GET(self):
                outer.calls.append({"path": self.path})
                self.send_response(200)
                self.end_headers()

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def server():
    s = Server()
    yield s
    s.close()


@pytest.fixture
def key(tmp_path, monkeypatch):
    """A stand-in for lib/stackshot_key.py that notes how it was called; STANDIN_MODE=none has no pass to give."""
    log = tmp_path / "standin.log"
    script = tmp_path / "standin_key.py"
    script.write_text("import os, sys\n"
                      "open(os.environ['STANDIN_LOG'], 'a').write(' '.join(sys.argv[1:]) + ' url=' + os.environ.get('STACKSHOT_URL', '') + '\\n')\n"
                      "if sys.argv[1] == 'form-pass':\n"
                      "    if os.environ.get('STANDIN_MODE') == 'none': sys.exit(1)\n"
                      f"    print('{PASS}')\n")
    script.chmod(stat.S_IRUSR | stat.S_IWUSR)
    monkeypatch.setenv("SALA_STACKSHOT_PASS", "on")
    monkeypatch.setenv("SALA_STACKSHOT_KEY_PY", str(script))
    monkeypatch.setenv("STANDIN_LOG", str(log))
    monkeypatch.delenv("STANDIN_MODE", raising=False)
    return lambda: log.read_text().splitlines() if log.exists() else []


def test_the_question_is_the_contracts_with_the_web_keys_pass(server, key):
    a = SIC.ask(server.url, ADDRESS, "relay")
    assert a.allowed is True and a.reason == "admin" and a.member == "Pat"
    assert server.calls == [{"path": "/client/may-sign-in", "bearer": f"Bearer {PASS}", "type": "application/json",
                             "body": {"sender": "sala-web", "address": ADDRESS, "door": "relay"}}]
    assert key() == [f"form-pass --web url={server.url}"]


@pytest.mark.parametrize("status", [401, 403])
def test_a_refused_pass_is_dropped_and_traded_once_more(server, key, status):
    server.statuses = [status]
    assert SIC.ask(server.url, ADDRESS, "app").allowed is True
    assert len(server.calls) == 2
    assert key() == [f"form-pass --web url={server.url}", f"forget-pass --web url={server.url}", f"form-pass --web url={server.url}"]


@pytest.mark.parametrize("statuses,why", [([403, 403], "http_403"), ([400], "http_400"), ([500], "http_500"), ([201], "http_201"), ([302], "http_302")])
def test_any_status_but_200_is_no_answer_and_no_redirect_is_followed(server, key, statuses, why):
    server.statuses = list(statuses)
    a = SIC.ask(server.url, ADDRESS, "tailnet")
    assert (a.allowed, a.reason, a.why) == (None, "no_answer", why)
    assert [c["path"] for c in server.calls] == ["/client/may-sign-in"] * len(statuses)


def test_a_slow_server_is_no_answer(server, key, monkeypatch):
    monkeypatch.setattr(SIC, "WAIT_S", 0.2)
    server.delay = 0.8
    began = time.monotonic()
    a = SIC.ask(server.url, ADDRESS, "app")
    assert a.allowed is None and a.reason == "no_answer"
    assert time.monotonic() - began < 10


def test_no_pass_and_no_server_are_no_answer(server, key, monkeypatch):
    server.close()
    a = SIC.ask(server.url, ADDRESS, "app")
    assert a.allowed is None and a.why and ADDRESS not in a.why and PASS not in a.why
    monkeypatch.setenv("STANDIN_MODE", "none")
    assert SIC.ask(server.url, ADDRESS, "app").why == "no_pass"


# --- the member's name and the door ----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["user@example.test", "someone else <x@example.test>", None, "", "  "])
def test_a_member_name_that_is_an_address_or_empty_is_not_written(name):
    assert SIC.member_word(name, ADDRESS) == "-"


def test_a_member_name_is_one_line():
    assert SIC.member_word("Pat\nsign-in check: door=app", ADDRESS) == '"Patsign-in check: door=app"'


@pytest.mark.parametrize("headers,path,door", [
    ({}, "/", "tailnet"),
    ({"x-sala-door": "app"}, "/", "app"),
    ({}, "/app-signin/start", "app"),
    ({"user-agent": "Mozilla/5.0 (Linux; Android 15) salaapp/1.0"}, "/", "app"),
])
def test_the_door_of_a_request(monkeypatch, headers, path, door):
    monkeypatch.delenv("SALA_TRUSTED_PROXY_KEY_FILE", raising=False)
    from starlette.datastructures import Headers
    assert SIC.door_of(Headers(headers), path) == door
