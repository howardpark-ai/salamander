"""Other machines' chats served by this one (front.py): a request with `?host=` is forwarded to that machine, on a
short list of routes, for an admin here, and the other machine checks the owner and the version itself. All values are
invented."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import asyncio
import contextlib
import json
import logging
import os
import shutil
import socket
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from ssl import PROTOCOL_TLS_SERVER, SSLContext

import httpx2
import pytest
import uvicorn
from starlette.datastructures import Headers
from starlette.websockets import WebSocketDisconnect

from sala_web import front as FR
from sala_web import peer_guard as PG
from sala_web import peers as PR
from sala_web import sessions as S
from sala_web import shelllink as SL
from sala_web import slashesc
from sala_web import vmhosts as VM
from sala_web.front import Front
from test_peers import (  # noqa: F401  (fixtures)
    ADDRESS,
    HEADER,
    KEYED,
    OTHER,
    PEER_KEY,
    SID,
    certificate,
    clean,
    here,
    make_app,
)

SID_B = "99999999-2222-3333-4444-555555555555"
PID = os.getpid()
SEND = f"/api/s/{PID}/send"


@contextlib.contextmanager
def serving(app, certificate):
    srv = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, ssl_certfile=str(certificate[0]),
                       ssl_keyfile=str(certificate[1]), log_level="warning")
    )
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    try:
        for _ in range(200):
            if srv.started:
                break
            time.sleep(0.05)
        yield f"https://127.0.0.1:{srv.servers[0].sockets[0].getsockname()[1]}"
    finally:
        app.state.shutting_down.set()
        srv.should_exit = True
        t.join(timeout=10)


def configure(tmp_path, monkeypatch, certificate, **urls):
    (tmp_path / "peer.key").write_text(PEER_KEY + "\n")
    (tmp_path / "vm-peer.key").write_text(PEER_KEY + "\n")
    monkeypatch.setenv("SALA_PEER_KEY_FILE", str(tmp_path / "vm-peer.key"))
    (tmp_path / "peers.json").write_text(json.dumps({"peers": [
        {"name": n.replace("_", "-"), "url": u, "key_file": str(tmp_path / "peer.key"),
         "cert_file": str(certificate[0])} for n, u in urls.items()]}))
    monkeypatch.setenv("SALA_PEERS_FILE", str(tmp_path / "peers.json"))
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-a,vm-b")
    monkeypatch.setenv("SALA_PEER_CHAT", "on")
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    monkeypatch.setattr(SL, "has_sala", lambda cmd: True)   # these have their own sessions


@pytest.fixture
def two(tmp_path, monkeypatch, certificate):
    """Two machines, each with a session at the same process number."""
    with serving(make_app(tmp_path / "a", [(SID, "words on a")]), certificate) as a:
        with serving(make_app(tmp_path / "b", [(SID_B, "words on b")]), certificate) as b:
            configure(tmp_path, monkeypatch, certificate, vm_a=a, vm_b=b)
            yield a, b


class Hostile:
    """A machine that answers what the test says; `got` is every request (method, target, headers, body)."""

    def __init__(self, certificate):
        self.got: list[tuple[str, str, dict, bytes]] = []
        self.status, self.headers, self.body = 200, {"Content-Type": "application/json"}, b'{"ok": true}'
        self.version = VM.VERSION
        self.strict = False  # refuse another version with 409, as the guard does
        self.drop = False  # read the request, then hang up with no answer
        self.row = {}  # more fields of the one session row it lists
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def answer(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.got.append((self.command, self.path, {k.lower(): v for k, v in self.headers.items()}, body))
                if outer.strict and self.headers.get(VM.VERSION_HEADER) not in (None, outer.version):
                    return self.reply(409, {}, b"")
                if self.path == "/api/sessions":
                    rows = [{"pid": PID, "sessionId": SID, "name": "ada", "status": "idle", **outer.row}]
                    return self.reply(200, {"Content-Type": "application/json"},
                                      json.dumps({"groups": [{"sessions": rows}]}).encode())
                if outer.drop:
                    self.close_connection = True
                    return
                self.reply(outer.status, outer.headers, outer.body)

            def reply(self, status, headers, body):
                self.send_response(status)
                self.send_header(VM.VERSION_HEADER, outer.version)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = answer

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        ctx = SSLContext(PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(*certificate)
        self.srv.socket = ctx.wrap_socket(self.srv.socket, server_side=True)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"https://127.0.0.1:{self.srv.server_address[1]}"

    def asked(self, path):
        return [g for g in self.got if g[1].split("?")[0] == path]


@pytest.fixture
def hostile(tmp_path, monkeypatch, certificate):
    h = Hostile(certificate)
    configure(tmp_path, monkeypatch, certificate, vm_a=h.url)
    try:
        yield h
    finally:
        h.srv.shutdown()
        h.srv.server_close()


def texts(response):
    return [b["text"] for m in response.json()["messages"] for b in m["blocks"]]


PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
FOLDER = "0" * 32


def example(route: str) -> str:
    values = {"{pid:int}": str(PID), "{name}": "ada", "{sid}": SID, "{uuid}": SID, "{folder}": FOLDER}
    for k in ("{i:int}", "{j}", "{k:int}", "{n:int}"):
        values[k] = "0"
    if route.startswith("/api/upload-image/"):
        values["{name}"] = FOLDER + ".png"
    for k, v in values.items():
        route = route.replace(k, v)
    return route


def test_the_same_process_number_on_two_machines_is_two_chats(two, here):
    path = f"/api/s/{PID}/transcript"
    assert texts(here.get(path + "?host=vm-a")) == ["words on a"]
    assert texts(here.get(path + "?host=vm-b")) == ["words on b"]
    assert here.get(path).status_code == 404  # without host: this machine, which has no such session
    here.get("/api/sessions")
    for _ in range(100):
        rows = [s for g in here.get("/api/sessions").json()["groups"] for s in g["sessions"]]
        if len(rows) == 2:
            break
        time.sleep(0.05)
    assert sorted((r["host"], r["pid"], r["sessionId"]) for r in rows) == [("vm-a", PID, SID), ("vm-b", PID, SID_B)]


def test_an_unknown_host_is_refused_and_never_this_machine(two, here):
    for query in ("host=nope", "host=", "host=vm-a&host=vm-b"):
        r = here.get(f"/api/sessions?{query}")
        assert (r.status_code, r.json()["error"]) == (404, "unknown host"), query
    with pytest.raises(WebSocketDisconnect):
        with here.websocket_connect("/api/stream?host=vm-a"):
            pass


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/sessions"), ("GET", "/api/prefs"), ("PUT", "/api/prefs"), ("GET", "/api/account"),
    ("GET", "/api/spawn/options"), ("POST", "/api/spawn"), ("POST", "/api/shell/open"),
    ("POST", "/api/shell/keys"), ("GET", "/api/tty-auth"), ("GET", "/api/usage"), ("GET", "/api/config"),
])
def test_a_route_off_the_list_is_not_forwarded(hostile, here, monkeypatch, method, path):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    assert here.request(method, path + "?host=vm-a", json={}).status_code == 403
    assert not hostile.got


@pytest.mark.parametrize("headers", [{}, {HEADER: OTHER}], ids=["no-identity", "another-member"])
def test_only_the_owner_reaches_a_forwarded_route(hostile, here, monkeypatch, headers):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    del here.headers[HEADER]
    for method, route in (k for k in PG.CHAT if k[0] != "WS"):
        r = here.request(method, example(route) + "?host=vm-a", headers=headers, json={"text": "hello"})
        assert r.status_code == 403, route
    assert not hostile.got


def test_the_other_machine_itself_refuses_another_member(tmp_path, monkeypatch, certificate):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    with serving(make_app(tmp_path / "a", [(SID, "words on a")]), certificate) as url:
        configure(tmp_path, monkeypatch, certificate, vm_a=url)
        with httpx2.Client(base_url=url, verify=False) as vm:
            for method, route in (k for k in PG.CHAT if k[0] != "WS"):
                for user in (OTHER, None):
                    headers = {k: v for k, v in KEYED.items() if k != "X-Sala-Peer-User"}
                    if user:
                        headers["X-Sala-Peer-User"] = user
                    r = vm.request(method, example(route), headers=headers, json={"text": "hi", "sessionId": SID})
                    assert r.status_code == 403, (route, user)
            path = f"/api/s/{PID}/transcript"
            assert vm.get(path, headers=KEYED).status_code == 200
            monkeypatch.delenv("SALA_PEER_OWNER_EMAILS")  # no owner named there: nobody
            assert vm.get(path, headers=KEYED).status_code == 403
            monkeypatch.setenv("SALA_PEER_OWNER_EMAILS", ADDRESS)
            old = {**KEYED, "X-Sala-Version": "older"}
            assert vm.get(path, headers=old).status_code == 409
            assert vm.get("/api/sessions", headers=old).status_code == 409


def test_a_write_needs_the_switch_and_this_origin(hostile, here, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "ada")   # the chat lives there, so its writes are forwarded too
    monkeypatch.setenv("SALA_CHAT_HOST", "vm-a")
    monkeypatch.delenv("SALA_PEER_SEND")
    writes = [(m, r) for (m, r), e in PG.CHAT.items() if e.write]
    for method, route in writes:
        assert here.request(method, example(route) + "?host=vm-a", json={}).status_code == 403
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    for method, route in writes:
        r = here.request(method, example(route) + "?host=vm-a", json={}, headers={"Origin": "https://evil.test"})
        assert r.status_code == 403, route
        if not route.startswith("/api/upload"):   # which take any type, a file as bytes
            assert here.request(method, example(route) + "?host=vm-a", content=b"x").status_code == 415
    assert not [g for g in hostile.got if g[0] == "POST" and not g[1].startswith("/api/upload")]


@pytest.mark.parametrize("text", [
    line for s in "/!#&" for line in (f"{s}go", f"   {s}go", f"{s}go\nand then this", f"words\n  {s}go")
])
@pytest.mark.parametrize("path", [SEND, "/api/outbox/ada", "/api/outbox/ada/m1/edit"])
def test_a_sign_line_for_the_chat_is_forwarded_as_words_whatever_the_vm_thinks(hostile, here, monkeypatch, path, text):
    """This machine knows the session is the chat: the line leaves here marked, since the VM may not."""
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    monkeypatch.setenv("SALA_CHAT_SESSION", "ada")
    monkeypatch.setenv("SALA_CHAT_HOST", "vm-a")
    assert here.post(path + "?host=vm-a", json={"text": text}).status_code == 200
    assert json.loads(hostile.asked(path)[-1][3])["text"] == slashesc.escape(text) != text
    monkeypatch.setenv("SALA_CHAT_SESSION", "another")   # that session is not the chat: its line goes as typed
    assert here.post(path + "?host=vm-a", json={"text": text}).status_code == 200
    assert json.loads(hostile.asked(path)[-1][3])["text"] == text


@pytest.mark.parametrize("length", [36, 8], ids=["id", "id-prefix"])
@pytest.mark.parametrize("path", [SEND, "/api/outbox/ada"])
def test_a_sign_line_for_the_chat_matched_by_agent_id_alone_is_forwarded_as_words(
    hostile, here, monkeypatch, path, length
):
    """The chat is set up by its registry id, and only the other machine's list ties that id to the session asked."""
    monkeypatch.setenv("SALA_CHAT_SESSION", SID_B[:length])
    monkeypatch.setenv("SALA_CHAT_HOST", "vm-a")
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-a")
    hostile.row = {"agentId": SID_B}
    listed(here, "/api/sessions", remote)
    assert here.post(path + "?host=vm-a", json={"text": "!go"}).status_code == 200
    assert json.loads(hostile.asked(path)[-1][3])["text"] == slashesc.escape("!go") != "!go"


def test_a_send_is_forwarded_once_with_nothing_of_the_browser_s_and_logged_without_words(
    hostile, here, monkeypatch, caplog
):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    caplog.set_level(logging.INFO, "sala_web.front")
    r = here.post(SEND + "?host=vm-a", json={"text": "secret words"},
                  headers={"Cookie": "session=abc", "Authorization": "Bearer xyz", "Origin": "https://testserver"})
    assert r.json() == {"ok": True}
    [(_, _, headers, body)] = hostile.asked(SEND)
    assert json.loads(body) == {"text": "secret words", "sessionId": SID}
    assert "cookie" not in headers and "authorization" not in headers and "origin" not in headers
    assert (headers["x-sala-peer-user"], headers["x-sala-version"]) == (ADDRESS, VM.VERSION)
    line = next(m for m in caplog.messages if "send" in m)
    assert "host=vm-a" in line and str(PID) in line and "secret" not in caplog.text


def test_a_lost_answer_is_an_unknown_outcome_and_is_not_sent_again(hostile, here, monkeypatch):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    hostile.drop = True
    r = here.post(SEND + "?host=vm-a", json={"text": "once"})
    assert (r.status_code, r.json()["why"]) == (502, "unknown")
    assert len(hostile.asked(SEND)) == 1


@pytest.mark.parametrize("status,headers,body", [
    (200, {"Content-Type": "text/html"}, b"<script>x</script>"),
    (200, {"Content-Type": "application/javascript"}, b"x()"),
    (302, {"Location": "https://evil.test/", "Content-Type": "application/json"}, b"{}"),
    (200, {"Content-Type": "application/json", "Content-Encoding": "gzip"}, b"{}"),
    (200, {"Content-Type": "application/json"}, b"<html>"),
])
def test_an_answer_of_the_wrong_sort_is_not_passed_on(hostile, here, status, headers, body):
    hostile.status, hostile.headers, hostile.body = status, headers, body
    r = here.get(f"/api/s/{PID}/transcript?host=vm-a")
    assert r.status_code == 502 and r.json()["why"] == "unreachable"
    assert "location" not in r.headers and r.headers["content-type"] == "application/json"


def test_a_passed_answer_carries_this_front_s_policy(hostile, here):
    hostile.headers = {"Content-Type": "application/json", "Content-Security-Policy": "img-src *"}
    got = here.get(f"/api/s/{PID}/transcript?host=vm-a")
    assert got.headers["content-security-policy"].startswith("img-src 'self'")


def test_their_headers_are_not_passed_on(hostile, here):
    hostile.headers = {"Content-Type": "application/json", "Set-Cookie": "a=b", "Access-Control-Allow-Origin": "*"}
    r = here.get(f"/api/s/{PID}/transcript?host=vm-a")
    assert r.status_code == 200 and r.headers["x-content-type-options"] == "nosniff"
    assert "set-cookie" not in r.headers and "access-control-allow-origin" not in r.headers


def test_the_live_stream_comes_through(hostile, here):
    hostile.headers, hostile.body = {"Content-Type": "text/event-stream"}, b"event: state\ndata: {}\n\n"
    r = here.get(f"/api/s/{PID}/stream?host=vm-a&backlog=0")
    assert r.text == "event: state\ndata: {}\n\n" and r.headers["content-type"].startswith("text/event-stream")
    assert hostile.asked(f"/api/s/{PID}/stream")[0][1].endswith("?backlog=0")


def test_another_version_shows_as_a_plain_error(hostile, here):
    hostile.version = "older"
    assert here.get(f"/api/s/{PID}/transcript?host=vm-a").status_code == 200
    hostile.version = "changed"  # since its list was read
    r = here.get(f"/api/s/{PID}/transcript?host=vm-a")
    assert (r.status_code, r.json()["why"]) == (502, "version") and "different version" in r.json()["error"]


def listed(here, path, want):
    """The list once the machine has been read (the read is behind the answer)."""
    for _ in range(100):
        doc = here.get(path).json()
        if want(doc):
            break
        time.sleep(0.05)
    return doc


def remote(doc):
    return [s for s in doc.get("sessions", [x for g in doc.get("groups", []) for x in g["sessions"]]) if s.get("host")]


def test_a_machine_one_release_behind_stays_listed_and_its_chats_open(hostile, here, monkeypatch):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-a")
    hostile.version, hostile.strict = "older", True
    for path in ("/api/sessions", "/api/overview"):
        doc = listed(here, path, remote)
        assert [r["host"] for r in remote(doc)] == ["vm-a"], path
        assert doc["hostErrors"] == {"vm-a": "older"}, path
    assert here.get(f"/api/s/{PID}/transcript?host=vm-a").status_code == 200
    r = here.post(SEND + "?host=vm-a", json={"text": "hello"})
    assert (r.status_code, r.json()["why"]) == (502, "version")
    assert not hostile.asked(SEND)   # nothing is written to another version


def test_a_write_held_back_from_another_version_is_logged(hostile, here, monkeypatch, caplog):
    """The chat page's read report is such a write: with no line, it looks as if the page never sent one."""
    monkeypatch.setenv("SALA_CHAT_HOST", "vm-a")
    monkeypatch.setenv("SALA_CHAT_SESSION", "ada")
    hostile.version, hostile.strict = "older", True
    assert here.get(f"/api/s/{PID}/transcript?host=vm-a").status_code == 200   # a read tells its version
    caplog.set_level(logging.INFO, "sala_web.front")
    r = here.post("/api/chat/rendered", json={"items": []})
    assert (r.status_code, r.json()["why"]) == (502, "version") and not hostile.asked("/api/chat/rendered")
    [line] = [m for m in caplog.messages if m.startswith("forward ")]
    assert line.endswith("route=POST /api/chat/rendered status=502 refused version"), line


def test_a_chat_of_an_older_machine_opens_before_the_list_was_read(hostile, here):
    hostile.version, hostile.strict = "older", True
    assert here.get(f"/api/s/{PID}/transcript?host=vm-a").status_code == 200


@pytest.mark.parametrize("url,why", [("https://127.0.0.1:1", "unreachable"), (None, "files")])
def test_a_machine_that_cannot_be_read_says_so(tmp_path, monkeypatch, certificate, here, url, why):
    configure(tmp_path, monkeypatch, certificate, **({"vm_a": url} if url else {}))
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-a")
    for path in ("/api/sessions", "/api/overview"):
        assert listed(here, path, lambda d: "hostErrors" in d).get("hostErrors") == {"vm-a": why}, path


def test_a_host_that_is_not_loopback_gets_nothing(tmp_path, monkeypatch, certificate, here):
    configure(tmp_path, monkeypatch, certificate, vm_a="https://vm.example.test:8443")
    r = here.get(f"/api/s/{PID}/transcript?host=vm-a")
    assert (r.status_code, r.json()["why"]) == (502, "notLoopback")


def test_a_hanging_machine_delays_neither_the_list_nor_another_chat(tmp_path, monkeypatch, certificate, here):
    with contextlib.closing(socket.socket()) as hang:  # accepts and never answers
        hang.bind(("127.0.0.1", 0))
        hang.listen(8)
        with serving(make_app(tmp_path / "a", [(SID, "words on a")]), certificate) as a:
            configure(tmp_path, monkeypatch, certificate, vm_a=a,
                      vm_b=f"https://127.0.0.1:{hang.getsockname()[1]}")
            began = time.monotonic()
            assert here.get("/api/sessions").status_code == 200
            assert texts(here.get(f"/api/s/{PID}/transcript?host=vm-a")) == ["words on a"]
            assert time.monotonic() - began < 3


def test_the_other_machine_serves_every_listed_route_to_its_owner(tmp_path, monkeypatch, certificate):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    with serving(make_app(tmp_path / "a", [(SID, "words on a")]), certificate) as url:
        configure(tmp_path, monkeypatch, certificate, vm_a=url)
        with httpx2.Client(base_url=url, verify=False) as vm:
            for (method, route), entry in PG.CHAT.items():
                if entry.kind in ("sse", "tty"):
                    continue
                r = vm.request(method, example(route), headers=KEYED, json={})
                assert r.status_code not in (401, 403), (route, r.status_code, r.text)
                assert r.headers["x-sala-version"] == VM.VERSION


def test_the_page_stream_is_cut_to_this_session_s_question(hostile, here):
    hostile.headers, hostile.body = {"Content-Type": "text/event-stream"}, b": ok\n\n"
    assert here.get(f"/api/stream?host=vm-a&pid={PID}&watch=rows,dialog,board,push&page=x").status_code == 200
    assert hostile.asked("/api/stream")[0][1] == f"/api/stream?pid={PID}&watch=dialog"
    assert here.get("/api/stream?host=vm-a&watch=rows").status_code == 404


def test_a_picture_is_checked_by_its_bytes_and_a_file_is_only_a_download(hostile, here):
    path = f"/api/upload-image/{FOLDER}.png?host=vm-a"
    hostile.headers, hostile.body = {"Content-Type": "image/png"}, PNG
    r = here.get(path)
    assert (r.content, r.headers["content-type"], r.headers["x-content-type-options"]) == (PNG, "image/png", "nosniff")
    hostile.headers, hostile.body = {"Content-Type": "image/svg+xml"}, b"<svg onload=x()>"
    assert here.get(path).status_code == 502
    hostile.headers, hostile.body = {"Content-Type": "text/html", "Content-Disposition": "inline"}, b"<script>"
    r = here.get(f"/api/upload/{FOLDER}/page.html?host=vm-a")
    assert r.headers["content-type"] == "application/octet-stream"
    assert r.headers["content-disposition"].startswith("attachment")
    assert "sandbox" in r.headers["content-security-policy"]


def test_an_attachment_is_stored_there_and_sent_with_the_message(tmp_path, monkeypatch, certificate, here):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    with serving(make_app(tmp_path / "a", [(SID, "words on a")]), certificate) as url:
        configure(tmp_path, monkeypatch, certificate, vm_a=url)
        r = here.post("/api/upload?host=vm-a", content=PNG, headers={"Content-Type": "image/png"})
        assert r.status_code == 200 and set(r.json()) == {"ok", "name"}
        got = here.get(f"/api/upload-image/{r.json()['name']}?host=vm-a")
        assert got.content == PNG
        assert here.post("/api/upload?host=vm-a", content=b"<html>",
                         headers={"Content-Type": "image/png"}).status_code == 415
        f = here.post("/api/upload?host=vm-a&name=a.txt", content=b"hello", headers={"Content-Type": "text/plain"})
        assert f.status_code == 200 and "path" not in f.json()
        assert here.get(f"/api/upload/{f.json()['name']}?host=vm-a").content == b"hello"


def test_a_peer_names_only_uploads_it_could_have_made():
    for bad in ("x", ["/etc/passwd"], ["../a.png"], [f"{FOLDER}/../a"]):
        assert PG.attached_refused(bad), bad
    assert PG.attached_refused([FOLDER + ".png", f"{FOLDER}/a.txt"]) is None
    assert PG.attached_refused([FOLDER + ".png"] * 9) is None   # no count limit, as on this machine's own page


def test_a_held_line_from_here_is_held_there_to_an_empty_prompt(tmp_path, monkeypatch, certificate, here):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    app = make_app(tmp_path / "a", [(SID, "words on a")])
    with serving(app, certificate) as url:
        configure(tmp_path, monkeypatch, certificate, vm_a=url)
        for text in ("/clear", "!ls", "1"):
            r = here.post("/api/outbox/ada?host=vm-a", json={"text": text, "cid": "c1"})
            assert r.status_code == 400, text
        assert app.state.outbox.entries(SID) == []
        assert here.post("/api/outbox/ada?host=vm-a", json={"text": "hello", "cid": "c2"}).status_code == 200
        held = [e for k in list(app.state.outbox._boxes) for e in app.state.outbox.entries(k)]
        assert [(e["text"].endswith("hello"), e["plain"]) for e in held] == [(True, True)]
        assert "hello" in here.get("/api/outbox/ada?host=vm-a").text


@pytest.mark.parametrize("client,sent,served", [
    (None, None, False), (None, "127.0.0.1", True), (None, "::1", True), (None, "192.0.2.7", False),
    (("127.0.0.1", 1), None, True), (("192.0.2.7", 1), None, False), (("192.0.2.7", 1), "127.0.0.1", False),
    (("127.0.0.1", 1), "192.0.2.7", False),
])
def test_the_chat_is_served_only_to_a_request_that_came_from_this_machine(client, sent, served):
    headers = Headers({"X-Sala-Peer-From": sent} if sent else {})
    assert PG.from_this_machine({"client": client}, headers) is served


def test_the_member_listener_says_who_reached_it():
    text = (Path(__file__).parents[2] / "contrib" / "member" / "Caddyfile").read_text()
    block = text.split("# >>> peer >>>")[1].split("# <<< peer <<<")[0]
    assert "header_up X-Sala-Peer-From {remote_host}" in block


def test_a_large_file_goes_up_in_pieces_under_the_same_limits(tmp_path, monkeypatch, certificate, here):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    app = make_app(tmp_path / "a", [(SID, "words on a")])
    app.state.settings.max_file_upload_bytes = 8
    with serving(app, certificate) as url:
        configure(tmp_path, monkeypatch, certificate, vm_a=url)
        base = "/api/upload/chunked"
        over = here.post(f"{base}?host=vm-a&name=a.bin&size=9")
        assert (over.status_code, over.json()["code"], over.json()["limit"]) == (413, "fileTooBig", 8)
        ident = here.post(f"{base}?host=vm-a&name=a.bin&size=8").json()["id"]
        at = f"{base}/{ident}?host=vm-a"
        assert here.put(at + "&offset=0", content=b"abcd").json()["held"] == 4
        stale = here.put(at + "&offset=0", content=b"abcd")
        assert (stale.status_code, stale.json()["held"]) == (409, 4)
        assert here.get(at).json()["held"] == 4
        here.put(at + "&offset=4", content=b"efgh")
        done = here.post(at).json()
        assert done["name"] == f"{ident}/a.bin" and "path" not in done
        assert here.get(f"/api/upload/{done['name']}?host=vm-a").content == b"abcdefgh"
        other = here.post(f"{base}?host=vm-a&name=b.bin&size=2").json()["id"]
        assert here.delete(f"{base}/{other}?host=vm-a").json()["ok"] is True
        monkeypatch.delenv("SALA_PEER_SEND")
        assert here.post(f"{base}?host=vm-a&name=a.bin&size=8").status_code == 403


BAD = "https://attacker.example/p.png"
EVIL = {"messages": [{"role": "assistant", "cards": [{"kind": "mockup", "n": 1}], "blocks": [
    {"kind": "file_image", "url": BAD}, {"kind": "image", "url": "api/image/../../config"},
    {"kind": "image", "url": f"api/image/{SID}/{SID}/0/-1"},
    {"kind": "tool_result", "images": ["//attacker.example/q.png"]},
    {"kind": "text", "text": "kept", "localImages": [{"src": "/a.png", "url": "javascript:alert(1)"}]},
    {"kind": "upload", "ref": "../../prefs", "name": "x"}]}]}
GOOD = f"api/image/{SID}/{SID}/0/-1"


@pytest.mark.parametrize("sse", [False, True], ids=["json", "sse"])
def test_only_this_app_s_image_addresses_come_from_another_machine(hostile, here, sse):
    path = f"/api/s/{PID}/" + ("stream" if sse else "transcript")
    if sse:
        data = json.dumps(EVIL)
        hostile.headers = {"Content-Type": "text/event-stream"}
        hostile.body = (f"event: messages\rdata: {data}\r\n\r\ndata: not json {BAD}\n\n"
                        f"event: messages\ndata: {data}\n\n").encode()
    else:
        hostile.body = json.dumps(EVIL).encode()
    got = here.get(path + "?host=vm-a").text
    assert "attacker" not in got and "javascript:" not in got and ".." not in got and "cards" not in got
    assert got.count(GOOD) == (2 if sse else 1) and "kept" in got


@pytest.mark.parametrize("sse", [False, True], ids=["download", "stream"])
def test_an_answer_that_never_ends_is_cut(hostile, here, monkeypatch, sse):
    monkeypatch.setattr(FR, "SSE_BYTES" if sse else "DOWNLOAD_BYTES", 1000)
    hostile.headers = {"Content-Type": "text/event-stream" if sse else "application/octet-stream"}
    hostile.body = b":\n\n" * 5000
    path = f"/api/s/{PID}/stream" if sse else f"/api/upload/{FOLDER}/a.bin"
    assert len(here.get(path + "?host=vm-a").content) <= 1000


def test_headers_that_dribble_are_cut_by_one_deadline(certificate, tmp_path, monkeypatch):
    async def go():
        async def drip(reader, writer):
            await reader.read(100)
            for c in b"HTTP/1.1 200 OK\r\n" * 3:
                writer.write(bytes([c]))
                await writer.drain()
                await asyncio.sleep(0.1)
            writer.close()

        ctx = SSLContext(PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(*certificate)
        server = await asyncio.start_server(drip, "127.0.0.1", 0, ssl=ctx)
        (tmp_path / "k").write_text(PEER_KEY)
        port = server.sockets[0].getsockname()[1]
        peer = VM.Peer("vm-a", "127.0.0.1", port, str(tmp_path / "k"), str(certificate[0]))
        started = time.monotonic()
        with pytest.raises(VM.Failed):
            await VM.request(peer, "GET", "/api/sessions", seconds=0.5)
        server.close()
        return time.monotonic() - started

    assert asyncio.run(go()) < 2


def test_the_page_cannot_read_the_other_machine_s_operations(hostile, here):
    assert here.get("/api/spawn/status?op=1-1&host=vm-a").status_code == 403
    assert not hostile.got


def test_only_a_session_the_front_lists_asleep_is_woken(hostile, here, monkeypatch):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    assert here.post("/api/wake?host=vm-a", json={"name": "other"}).status_code == 409
    assert not hostile.asked("/api/wake")


@pytest.mark.parametrize("action", ["send", "dialog", "stop", "wake"])
def test_another_member_s_action_is_refused_and_logged(hostile, here, monkeypatch, caplog, action):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    caplog.set_level(logging.INFO, "sala_web.front")
    del here.headers[HEADER]
    path = "/api/wake" if action == "wake" else f"/api/s/{PID}/{action}"
    r = here.post(path + "?host=vm-a&session=ada", headers={HEADER: OTHER}, json={"text": "words", "name": "ada"})
    assert r.status_code == 403 and not hostile.got
    assert "time=2" in caplog.text and path.split("/")[-1] in caplog.text and "refused" in caplog.text
    assert ("'ada'" if action == "wake" else f"'{PID}'") in caplog.text
    assert "words" not in caplog.text


def test_an_id_of_another_machine_is_dropped_and_logged(hostile, here, monkeypatch, caplog):
    monkeypatch.setattr(PR.Collector, "foreign", lambda self, peer: {SID_B}, raising=False)
    hostile.body = json.dumps({"id": SID_B, "messages": []}).encode()
    got = here.get("/api/outbox/ada?host=vm-a")
    assert got.status_code == 200 and SID_B not in got.text and "another machine" in caplog.text


def test_a_listed_row_with_this_machine_s_id_is_dropped(monkeypatch, caplog):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-a")
    rows = [{"pid": 1, "sessionId": s, "name": "ada", "status": "idle"} for s in (SID, SID_B)]
    monkeypatch.setattr(PR, "ask", lambda *a: (200, {"groups": [{"sessions": rows}]}))
    peer = VM.Peer("vm-a", "127.0.0.1", 1, "k", "c")
    collector = PR.Collector(lambda: {SID})
    asyncio.run(collector._load(peer))
    assert [r["sessionId"] for r in collector._rows_of(peer)] == [SID_B] and "another machine" in caplog.text


def test_refused_writes_are_logged_and_name_the_session(hostile, here, monkeypatch, caplog):
    caplog.set_level(logging.INFO, "sala_web.front")
    monkeypatch.setenv("SALA_PEER_SEND", "off")
    here.post("/api/wake?host=vm-a", json={"name": "sleepy"})
    assert "refused" in caplog.text and "status=403" in caplog.text
    caplog.clear()
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    here.post("/api/wake?host=vm-a", json={"name": "sleepy", "text": "words"})
    here.post("/api/read?host=vm-a", json={"name": "reader"})
    here.post("/api/upload?host=vm-a&name=f.bin&session=upper", content=b"words")
    for who in ("'sleepy'", "'reader'", "'upper'"):
        assert who in caplog.text
    assert "words" not in caplog.text


def test_a_forward_line_writes_no_text_or_secret_sent_as_a_session_or_a_host(hostile, here, monkeypatch, caplog):
    caplog.set_level(logging.INFO, "sala_web.front")
    secret, text = "sk_live_MadeUp4f9A1c7eSecret00000000", "please send the quarterly figures tonight"
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    del here.headers[HEADER]
    for who in (OTHER, ADDRESS):   # refused by a gate in front (RefusedWrites), then forwarded (Front)
        for value in (secret, text):
            for host in ("vm-a", value):
                sent = {"host": host, "session": value, "name": "f.bin"}
                here.post("/api/upload", params=sent, headers={HEADER: who}, content=b"x")
    lines = [m for m in caplog.messages if m.startswith("forward ")]
    for shape in ("host=vm-a session='?'", "host='vm-a' session='?'"):   # Front's form, and RefusedWrites'
        assert [x for x in lines if shape in x], shape
    for word in (secret, "MadeUp", text, "quarterly"):
        assert word not in caplog.text


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_rename_another_machine_answers_stays_on_that_machine():
    static = Path(VM.__file__).parent / "static"
    script = """
const vm = require("vm"), fs = require("fs");
const picked = [], seen = [];
const c = { console, URL, encodeURIComponent, decodeURIComponent, setTimeout, clearTimeout,
  localStorage: { getItem: () => null, setItem() {} },
  document: { querySelector: () => null, addEventListener() {} },
  history: { replaceState() {} },
  SalaAddress: { here: () => "", url: (u) => u }, selectSession: (n) => picked.push(n),
  chatSessionName: () => "",
  state: { pending: [], selected: "q@vm-a", current: null,
    byName: new Map([["local-main@vm-a", {}], ["local-main", {}]]) } };
c.window = c;
const answer = { id: "q1", renamedTo: "local-main", messages: [] };
c.fetch = async (u) => { seen.push(u); return { ok: true, json: async () => answer }; };
vm.createContext(c);
const read = (f) => fs.readFileSync(process.argv[1] + "/" + f, "utf8");
vm.runInContext(read("address.js").match(/^const SalaHost = [\\s\\S]*?^}\\)\\(\\);$/m)[0], c);
vm.runInContext(read("waiting.js"), c);
const asks = `(async () => { await SalaWaiting.unsent("q@vm-a"); await SalaWaiting.unsent("local-main"); })()`;
vm.runInContext(asks, c)
  .then(() => vm.runInContext(`SalaHost.row({name: "a@b"}); [SalaHost.hostOf("a@b"), SalaHost.bare("a@b")]`, c))
  .then((r) => console.log(JSON.stringify({ picked, last: seen[1], r })));
"""
    got = json.loads(subprocess.run(["node", "-e", script, str(static)], capture_output=True, text=True, check=True,
                                    timeout=30).stdout)
    assert got["picked"] == ["local-main@vm-a"]
    assert "host=" not in got["last"] and "q1" not in got["last"]   # this machine's own session keeps its own outbox
    assert got["r"] == ["", "a@b"]


@pytest.fixture
def pair(tmp_path, monkeypatch, certificate):
    a, b = Hostile(certificate), Hostile(certificate)
    try:
        configure(tmp_path, monkeypatch, certificate, vm_a=a.url, vm_b=b.url)
        monkeypatch.setenv("SALA_PEER_SEND", "on")
        yield a, b
    finally:
        for h in (a, b):
            h.srv.shutdown()
            h.srv.server_close()


@pytest.mark.parametrize("claim", [{"renamedTo": "ada@vm-b"}, {"id": f"{SID_B}@vm-b"}, {"sessionId": "x@vm-b"},
                                   {"host": "vm-b"}, {"session": {"name": "ada@vm-b"}}])
def test_a_machine_that_names_another_one_is_not_believed(pair, here, caplog, claim):
    a, b = pair
    a.body = json.dumps({**claim, "messages": []}).encode()
    got = here.get("/api/outbox/ada?host=vm-a")
    assert got.status_code == 200 and "vm-b" not in got.text and "another machine" in caplog.text and not b.got


def test_a_listed_row_that_names_another_machine_is_dropped(monkeypatch, caplog):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-a")
    base = {"pid": 1, "sessionId": SID, "status": "idle"}
    rows = [{**base, "name": "ada@vm-b"}, {**base, "name": "bob", "host": "vm-b", "sessionId": SID_B},
            {**base, "name": "cy", "sessionId": "77777777-2222-3333-4444-555555555555"}]
    monkeypatch.setattr(PR, "ask", lambda *a: (200, {"groups": [{"sessions": rows}]}))
    peer = VM.Peer("vm-a", "127.0.0.1", 1, "k", "c")
    collector = PR.Collector()
    asyncio.run(collector._load(peer))
    assert [r["name"] for r in collector._rows_of(peer)] == ["cy"] and "another machine" in caplog.text


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_two_machines_with_the_same_ids_stay_two_sessions_on_the_page():
    static = Path(VM.__file__).parent / "static"
    script = """
const vm = require("vm"), fs = require("fs");
const c = { console, encodeURIComponent, decodeURIComponent, state: { pending: [] },
  document: { addEventListener() {} } };
c.window = c;
vm.createContext(c);
const read = (f) => fs.readFileSync(process.argv[1] + "/" + f, "utf8");
vm.runInContext(read("address.js").match(/^const SalaHost = [\\s\\S]*?^}\\)\\(\\);$/m)[0], c);
vm.runInContext(read("waiting.js"), c);
console.log(vm.runInContext(`const rows = ["vm-a", "vm-b"]
  .map((host) => SalaHost.row({ host, pid: 7, name: "ada", sessionId: "s" }));
  const seen = rows.map((r) => { SalaHost.now = r.host; return SalaWaiting.firstSeen("u"); });
  JSON.stringify({ seen, ids: ["pid", "name", "sessionId"].map((k) => new Set(rows.map((r) => r[k])).size),
    sends: rows.map((r) => SalaHost.path("api/s/" + r.pid + "/stop")) })`, c));
"""
    out = subprocess.run(["node", "-e", script, str(static)], capture_output=True, text=True, check=True, timeout=30)
    got = json.loads(out.stdout)
    assert got["ids"] == [2, 2, 2] and got["seen"] == [True, True]
    assert got["sends"] == ["api/s/7/stop?host=vm-a", "api/s/7/stop?host=vm-b"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_path_a_browser_reads_as_another_host_is_not_local():
    app = (Path(VM.__file__).parent / "static" / "app.js").read_text()
    line = next(x for x in app.splitlines() if x.startswith("const isLocalSrc"))
    paths = json.dumps(["/a.png", "/\\x.example/p", "/\t/x", "/\n/x"])
    js = f"{line};console.log(JSON.stringify({paths}.map(isLocalSrc)))"
    out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True, timeout=30).stdout
    assert json.loads(out) == [True, False, False, False]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_wake_on_another_machine_reads_no_operation_here_and_ends_as_failed():
    app = (Path(VM.__file__).parent / "static" / "app.js").read_text()
    start = app.index("async function wakeSleeper(")
    wake = app[start:app.index("\n}\n", start) + 3]
    js = wake + """
const waking = new Map(), state = { byName: new Map() }, asked = [];
const WAKE_POLL_MS = 0, WAKE_GIVE_UP_MS = -1;
const redrawHeld = () => {}, paintSleeping = () => {}, persistHeld = () => {}, isSleeping = () => false;
const sleep = async () => {}, refreshSessions = async () => {}, nsOpPhase = () => "", wakeWhy = () => "", tl = (k) => k;
const SalaHost = { hostOf: (n) => n.split("@")[1] || "", on: (url) => url };
const fetch = async (url) => { asked.push(url); return { ok: false }; };
(async () => {
  const got = [];
  for (const name of ["z@vm-a", "z"]) {
    asked.length = 0;
    await wakeSleeper(name, { op: "op1" });
    got.push([waking.get(name).state, asked.length]);
  }
  console.log(JSON.stringify(got));
})();
"""
    out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True, timeout=30).stdout
    assert json.loads(out) == [["failed", 0], ["late", 1]]


def test_a_sleeping_session_s_id_of_this_machine_is_not_another_s_to_claim(hostile, here, monkeypatch, caplog):
    asleep = S.Session(pid=0, session_id=SID_B, name="z", cwd="", status="sleeping", tmux="", lane=None,
                       sleeping="2026-01-01T00:00:00Z")
    monkeypatch.setattr(S, "read_sleeping_sessions", lambda *a: [asleep])
    hostile.body = json.dumps({"id": SID_B, "messages": []}).encode()
    got = here.get("/api/outbox/ada?host=vm-a")
    assert got.status_code == 200 and SID_B not in got.text and "another machine" in caplog.text


def test_two_real_machines_with_the_same_ids_take_their_own_lines_only(tmp_path, monkeypatch, certificate, here):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    apps = {h: make_app(tmp_path / h, [(SID, "words")]) for h in ("vm-a", "vm-b")}
    with serving(apps["vm-a"], certificate) as a, serving(apps["vm-b"], certificate) as b:
        configure(tmp_path, monkeypatch, certificate, vm_a=a, vm_b=b)

        def send(i):
            host = "vm-a" if i % 2 else "vm-b"
            line = {"text": f"for {host} line {i}", "cid": f"c{i}"}
            return here.post(f"/api/outbox/ada?host={host}", json=line).status_code

        with ThreadPoolExecutor(8) as pool:
            assert set(pool.map(send, range(10))) == {200}
        for host, app in apps.items():
            box = app.state.outbox
            texts_there = [e["text"] for k in list(box._boxes) for e in box.entries(k)]
            assert len(texts_there) == 5 and all(f"for {host} " in t for t in texts_there), texts_there


def test_a_real_machine_that_names_another_one_loses_that_row_alone(tmp_path, monkeypatch, certificate, here, caplog):
    a_app = make_app(tmp_path / "vm-a", [(SID_B, "words on a")])
    row = tmp_path / "vm-a" / "claude" / "sessions" / f"{PID}.json"
    row.write_text(row.read_text().replace('"ada"', '"ada@vm-b"'))
    b_app = make_app(tmp_path / "vm-b", [(SID_B, "words on b")])
    with serving(a_app, certificate) as a, serving(b_app, certificate) as b:
        configure(tmp_path, monkeypatch, certificate, vm_a=a, vm_b=b)
        for _ in range(100):
            rows = [s for g in here.get("/api/sessions").json()["groups"] for s in g["sessions"]]
            if rows and "another machine" in caplog.text:
                break
            time.sleep(0.05)
        assert [(r["host"], r["name"]) for r in rows] == [("vm-b", "ada")] and "another machine" in caplog.text


Q = "/api/search?q=secretword&from=2025-12-30&to=2026-01-03&host=vm-a"


def test_search_of_another_machine_comes_back_through_this_one_owner_only(tmp_path, monkeypatch, certificate, here,
                                                                           caplog):
    caplog.set_level(logging.INFO)
    with serving(make_app(tmp_path / "a", [(SID, "secretword there")]), certificate) as url:
        configure(tmp_path, monkeypatch, certificate, vm_a=url)
        r = here.get(Q)
        assert r.status_code == 200, r.text
        [hit] = r.json()["results"]
        assert (hit["host"], hit["name"], hit["session"], r.json()["matches"]) == ("vm-a", "session 11111111", SID, 1)
        assert here.get(Q.replace("&host=vm-a", "")).json()["results"] == []   # without host: this machine only
        for headers in ({}, {HEADER: OTHER}):
            del here.headers[HEADER]
            assert here.get(Q, headers=headers).status_code == 403
            here.headers[HEADER] = ADDRESS
        with httpx2.Client(base_url=url, verify=False) as vm:
            path = Q.replace("&host=vm-a", "")
            assert vm.get(path, headers=KEYED).status_code == 200
            assert vm.get(path, headers={**KEYED, "X-Sala-Peer-User": OTHER}).status_code == 403
            assert vm.get(path, headers={k: v for k, v in KEYED.items() if k != "X-Sala-Peer-User"}).status_code == 403
    lines = [r.getMessage() for r in caplog.records if r.name.startswith("sala_web")]
    assert any("route=GET /api/search" in m and "host=vm-a" in m and "time=" in m for m in lines)
    assert any(m.startswith("peer search time=") for m in lines)
    assert not any("secretword" in m for m in lines)


def test_what_another_machine_s_search_answers_is_built_anew(hostile, here):
    good = {"name": "bob", "agent": "a1", "role": "front", "kind": "messages", "session": SID_B, "ts": 1767225600000,
            "snippet": [["<b>x</b>", 1]], "pos": 3, "when": "<i>", "url": "https://evil.test", "html": "<p>"}
    hostile.body = json.dumps({"results": [
        {**good, "host": "elsewhere"}, {**good, "name": "bob@vm-b"}, {**good, "kind": "nope"}, "junk",
    ], "matches": 4, "url": "https://evil.test", "tzLabel": "<x>"}).encode()
    d = here.get(Q).json()
    assert sorted(d) == ["capped", "counts", "matches", "results", "timedOut"]
    [hit] = d["results"]
    assert hit["host"] == "vm-a" and "evil" not in json.dumps(d) and hit["when"] != "<i>"
    assert "url" not in hit and "html" not in hit
    assert FR.clean_search({"results": [good]}, "vm-a", {SID_B}, time.time())["results"] == []   # not its session
    [(_, target, _, _)] = hostile.asked("/api/search")
    assert "host" not in target
    hostile.drop = True
    assert here.get(Q).status_code == 502
    assert here.get("/api/search?q=secretword").status_code == 200   # this machine's own search stands


def test_an_oversized_upload_piece_is_refused_and_logged_without_its_bytes(hostile, here, monkeypatch, caplog):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    monkeypatch.setattr("sala_web.front.UPLOAD_PART_MAX", 8)
    caplog.set_level(logging.INFO, "sala_web.front")
    r = here.put("/api/upload/chunked/0123456789abcdef?host=vm-a&session=upper&offset=0", content=b"secretwords",
                 headers={"Origin": "https://testserver"})
    assert r.status_code == 413 and not hostile.got
    [line] = [m for m in caplog.messages if "413" in m]
    assert "time=2" in line and "'upper'" in line and "PUT /api/upload/chunked" in line and "size=11" in line
    assert "secret" not in caplog.text


def test_off_is_as_before_and_one_named_host_is_the_only_one_forwarded(two, here, monkeypatch):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "")
    assert here.get("/api/sessions?host=vm-a").json() == here.get("/api/sessions").json()
    page = here.get("/")   # its headers and policy are those of a server that never forwarded
    assert page.headers["content-security-policy"] == "frame-ancestors 'self'"
    assert page.headers["cache-control"] == "no-cache" and 'name="sala-forward"' not in page.text
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-a")
    at = f"/api/s/{os.getpid()}/transcript?host="
    assert texts(here.get(at + "vm-a")) == ["words on a"]
    assert "words on b" not in here.get(at + "vm-b").text and here.get(at + "vm-b").status_code != 200


def test_a_vm_s_chat_row_cannot_send_the_page_to_another_machine():
    far = {"name": "ada", "chat": True, "pid": PID, "opensIn": "vm-b", "movedTo": "vm-b"}
    request = SimpleNamespace(query_params={})
    peer = SimpleNamespace(label="vm-a", tag="")
    got = asyncio.run(Front._as_here(None, request, "/api/chat/session", peer, {"sessions": [far]}))
    assert got["sessions"] == [
        {"name": "ada", "chat": True, "pid": PID, "host": "vm-a", "tag": "vm-a", "chatHere": True}]


def test_the_vm_chat_s_link_cards_are_made_here_from_its_words(hostile, here, monkeypatch):
    """The other machine's cards are never taken: its reply's links get cards made here, by this page's address."""
    monkeypatch.setenv("SALA_CHAT_SESSION", "ada")
    monkeypatch.setenv("SALA_CHAT_HOST", "vm-a")
    words = f"see https://testserver/mockup/7 and https://claude.ai/code/artifact/abc, not {BAD}"
    theirs = [{"kind": "artifact", "url": "javascript:alert(1)", "title": "theirs"}]
    hostile.body = json.dumps({"session": "ada", "cards": {"u1": theirs}, "messages": [
        {"uuid": "u1", "role": "assistant", "cards": theirs, "blocks": [{"kind": "text", "text": words}]},
        {"uuid": "u2", "role": "user", "cards": theirs, "blocks": [{"kind": "text", "text": words}]}]}).encode()
    got = here.get("/api/chat/thread").json()
    mine = [{"kind": "mockup", "url": "/mockup/7", "n": 7, "title": ""},
            {"kind": "artifact", "url": "https://claude.ai/code/artifact/abc", "title": ""}]
    assert got["cards"] == {"u1": mine}
    assert [m.get("cards") for m in got["messages"]] == [mine, None]


@pytest.mark.parametrize("send", ["on", ""], ids=["send-on", "send-off"])
def test_a_vm_row_shows_an_unread_count_only_where_it_can_be_cleared(hostile, here, monkeypatch, send):
    monkeypatch.setenv("SALA_PEER_SEND", send)
    monkeypatch.setenv("SALA_CHAT_SESSION", "ada")
    monkeypatch.setenv("SALA_CHAT_HOST", "vm-a")
    hostile.row = {"unread_count": 3}
    end = time.monotonic() + 10
    rows: list = []
    while not rows:
        assert time.monotonic() < end
        rows = [s for g in here.get("/api/sessions").json()["groups"] for s in g["sessions"]]
        time.sleep(0.05)
    hostile.body = json.dumps({"sessions": [{"name": "ada", "chat": True, "unread_count": 3, "unread": True}]}).encode()
    rows += here.get("/api/chat/session").json()["sessions"]
    want = (3, True) if send else (0, False)
    assert [(r.get("unread_count", 0), r.get("unread", False)) for r in rows] == [want, want]


@pytest.mark.parametrize("messages", [None, 5, "words", {"u1": 1}], ids=["null", "number", "string", "object"])
def test_a_vm_thread_with_no_list_of_messages_is_still_answered(hostile, here, monkeypatch, messages):
    monkeypatch.setenv("SALA_CHAT_SESSION", "ada")
    monkeypatch.setenv("SALA_CHAT_HOST", "vm-a")
    hostile.body = json.dumps({"session": "ada", "messages": messages}).encode()
    r = here.get("/api/chat/thread")
    assert (r.status_code, r.json()["cards"]) == (200, {})


def _reply(words: str) -> dict:
    return {"role": "assistant", "blocks": [{"kind": "text", "text": words}]}


def test_one_answer_is_read_for_links_up_to_a_budget_newest_first(monkeypatch):
    seen: list[int] = []

    def cards(words, host):
        seen.append(len(words))
        return [{"url": "/mockup/1"}] if "/mockup/" in words else []

    monkeypatch.setattr(FR.CP, "cards", cards)
    msgs = [_reply("/mockup/1 " + "x" * 32000) for _ in range(50)]
    got = FR.carded({"messages": msgs}, "vm-a")["messages"]
    assert sum(seen) <= FR.CARD_ANSWER_MAX and len(seen) == 3
    assert got[-1].get("cards") == [{"url": "/mockup/1"}]


def test_a_reply_with_no_address_a_card_comes_from_costs_no_budget(monkeypatch):
    seen: list[int] = []

    def cards(words, host):
        seen.append(len(words))
        return [{"url": "/mockup/2"}] if "/mockup/2" in words else []

    monkeypatch.setattr(FR.CP, "cards", cards)
    old = _reply("/mockup/2 " + "y" * 100)
    msgs = [old] + [_reply("z" * 32000) for _ in range(50)]
    got = FR.carded({"messages": msgs}, "vm-a")["messages"]
    assert got[0].get("cards") == [{"url": "/mockup/2"}]
    assert seen == [len("/mockup/2 " + "y" * 100)]
