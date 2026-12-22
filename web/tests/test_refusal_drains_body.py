"""A refusal reaches a client that is still sending its body (drain_refused.py).

A route that answers 4xx before it has read the request body used to leave the body unread when the server closed the connection; the kernel answers
that with a TCP reset, and the client got ConnectionResetError instead of the status. The middleware reads the rest of the body before the response
start of a refusal goes out. The first half drives one refusal of each kind through the served app with a bare-socket client (the head, then the body as
a send of its own, as urllib sends it) and reads the whole answer; the second half is the middleware on a fake ASGI app, with a small time cap.

All names are invented. Nothing here writes outside the test's own tmp_path (the served fixture's)."""

from __future__ import annotations

import asyncio
import json
import socket

import pytest

from sala_web import chatrendered as RN
from sala_web import debuglog as DL
from sala_web.drain_refused import DrainRefused

RUNS = 15
JSON = {"Content-Type": "application/json"}
FOREIGN = {**JSON, "Origin": "https://elsewhere.example"}
SMALL = [b"x" * 2000, b"y" * 40000]      # not a body the route reads: it refuses first


def two_parts(cap: int) -> list[bytes]:
    """A body over a route's `cap` in two sends: the first alone is already over it, so the route refuses with the second still to come."""
    return [b"x" * (cap + 100), b"y" * 20000]


def raw_request(url, method, path, headers, parts):
    """The status and the JSON body of the answer (None for a 204), or the OSError (a reset) that met the client while it sent or read."""
    host, port = url.split("//")[1].split(":")
    head = "".join(f"{k}: {v}\r\n" for k, v in headers.items())
    total = sum(len(p) for p in parts)
    try:
        with socket.create_connection((host, int(port)), timeout=20) as s:
            s.sendall(f"{method} {path} HTTP/1.1\r\nHost: {host}:{port}\r\nContent-Length: {total}\r\nConnection: close\r\n{head}\r\n".encode())
            for part in parts:
                s.sendall(part)
            got = b""
            while True:
                chunk = s.recv(65536)
                if not chunk:
                    break
                got += chunk
            head_, _, body = got.partition(b"\r\n\r\n")
            return int(head_.split(b" ")[1]), (json.loads(body) if body.strip().startswith(b"{") else None)
    except OSError as e:
        return e


# (id, method, path, headers, parts, the refusal's status). Every route below answers its refusal before it reads the body.
CASES = [
    ("rendered-403", "POST", "/api/chat/rendered", FOREIGN, SMALL, 403),
    ("rendered-415", "POST", "/api/chat/rendered", {"Content-Type": "text/plain"}, SMALL, 415),
    ("rendered-413", "POST", "/api/chat/rendered", JSON, two_parts(RN.MAX_BODY), 413),
    ("read-403", "POST", "/api/read", FOREIGN, SMALL, 403),
    ("read-415", "POST", "/api/read", {"Content-Type": "text/plain"}, SMALL, 415),
    ("read-413", "POST", "/api/read", JSON, two_parts(4096), 413),
    ("colors-403", "POST", "/api/colors/combos", FOREIGN, SMALL, 403),       # read_json_post
    ("colors-415", "POST", "/api/colors/combos", {"Content-Type": "text/plain"}, SMALL, 415),
    ("colors-413", "POST", "/api/colors/combos", JSON, two_parts(16 * 1024), 413),
    ("push-403", "POST", "/api/push/subscribe", FOREIGN, SMALL, 403),         # read_json_post
    ("spawn-project-403", "POST", "/api/spawn/project-list", FOREIGN, SMALL, 403),   # read_json_post
    ("spawn-403", "POST", "/api/spawn", FOREIGN, SMALL, 403),
    ("spawn-415", "POST", "/api/spawn", {"Content-Type": "text/plain"}, SMALL, 415),
    ("debug-403", "POST", "/api/debug/timing", FOREIGN, SMALL, 403),
    ("debug-415", "POST", "/api/debug/timing", {"Content-Type": "text/plain"}, SMALL, 415),
    ("debug-413", "POST", "/api/debug/timing", JSON, two_parts(DL.MAX_BODY), 413),
    ("shell-keys-403", "POST", "/api/shell/keys", FOREIGN, SMALL, 403),
    ("shell-keys-415", "POST", "/api/shell/keys", {"Content-Type": "text/plain"}, SMALL, 415),
    ("dialog-403", "POST", "/api/s/1/dialog", FOREIGN, SMALL, 403),
    ("dialog-415", "POST", "/api/s/1/dialog", {"Content-Type": "text/plain"}, SMALL, 415),
    ("send-403", "POST", "/api/s/1/send", FOREIGN, SMALL, 403),
    ("send-415", "POST", "/api/s/1/send", {"Content-Type": "text/plain"}, SMALL, 415),
    ("stop-403", "POST", "/api/s/1/stop", FOREIGN, SMALL, 403),
    ("stop-415", "POST", "/api/s/1/stop", {"Content-Type": "text/plain"}, SMALL, 415),
    ("send-now-403", "POST", "/api/s/1/send-now", FOREIGN, SMALL, 403),
    ("outbox-403", "POST", "/api/outbox/example-alpha", FOREIGN, SMALL, 403),
    ("outbox-415", "POST", "/api/outbox/example-alpha", {"Content-Type": "text/plain"}, SMALL, 415),
    ("upload-403", "POST", "/api/upload", {"Content-Type": "image/png", "Origin": "https://elsewhere.example"}, SMALL, 403),
    ("upload-415", "POST", "/api/upload", {"Content-Type": "text/plain"}, SMALL, 415),
    ("logincard-403", "POST", "/api/s/1/logincard/open", FOREIGN, SMALL, 403),
    ("logincard-415", "POST", "/api/s/1/logincard/open", {"Content-Type": "text/plain"}, SMALL, 415),
    ("callrecord-403", "POST", "/api/call-record", {"Content-Type": "application/zip", "Origin": "https://elsewhere.example"}, SMALL, 403),
    ("callrecord-415", "POST", "/api/call-record", {"Content-Type": "text/plain"}, SMALL, 415),
    ("apperror-403", "POST", "/api/app-error", {"Content-Type": "application/json", "Origin": "https://elsewhere.example"}, SMALL, 403),
    ("apperror-415", "POST", "/api/app-error", {"Content-Type": "text/plain"}, SMALL, 415),
    ("prefs-403", "PUT", "/api/prefs", FOREIGN, SMALL, 403),
    ("prefs-415", "PUT", "/api/prefs", {"Content-Type": "text/plain"}, SMALL, 415),
]


@pytest.mark.parametrize("method, path, headers, parts, status", [c[1:] for c in CASES], ids=[c[0] for c in CASES])
def test_a_refusal_reaches_a_client_that_is_still_sending_its_body(served, method, path, headers, parts, status):
    for _ in range(RUNS):      # the loss is a race, so one try proves little
        got = raw_request(served["url"], method, path, headers, parts)
        assert isinstance(got, tuple) and got[0] == status, got


def test_a_refusal_with_no_body_and_a_good_answer_are_not_held_up(served):
    # a GET refusal (405) and an answer below 400 carry no body to drain; both come back as before
    host = served["url"]
    assert raw_request(host, "GET", "/api/read", {}, [])[0] == 405
    assert raw_request(host, "GET", "/api/prefs", {}, [])[0] == 200


# ---------- the middleware on a fake app ----------

def run(coro):
    return asyncio.run(asyncio.wait_for(coro, 10))     # a hang fails the test, not the suite


def scope(body=True, kind="http"):
    headers = [(b"content-length", b"10" if body else b"0")] if kind == "http" else []
    return {"type": kind, "method": "POST", "path": "/x", "headers": headers}


class Feed:
    """A scripted receive: the messages in order, then (stall=True) a wait that never ends or (else) a disconnect."""

    def __init__(self, messages, log, stall=False):
        self.messages, self.log, self.stall = list(messages), log, stall

    async def __call__(self):
        self.log.append("recv")
        if self.messages:
            return self.messages.pop(0)
        if self.stall:
            await asyncio.Event().wait()
        return {"type": "http.disconnect"}


def req(body=b"x", more=True):
    return {"type": "http.request", "body": body, "more_body": more}


def answering(status, log, reads=0):
    """An app that reads `reads` messages of the body, then answers."""
    async def app(scope, receive, send):
        for _ in range(reads):
            await receive()
        await send({"type": "http.response.start", "status": status, "headers": []})
        log.append("start")
        await send({"type": "http.response.body", "body": b"{}", "more_body": False})
        log.append("end")
    return app


async def drive(mw, sc, feed, sent):
    async def send(m):
        sent.append(m["type"])
    await mw(sc, feed, send)


def test_a_refusal_is_held_until_the_rest_of_the_body_is_read():
    log = []
    feed = Feed([req(), req(), req(b"", False)], log)
    sent = []
    run(drive(DrainRefused(answering(403, log)), scope(), feed, sent))
    assert log == ["recv", "recv", "recv", "start", "end"] and sent == ["http.response.start", "http.response.body"]


def test_an_answer_below_400_is_not_touched():
    log = []
    feed = Feed([req()], log)
    run(drive(DrainRefused(answering(200, log)), scope(), feed, []))
    assert log == ["start", "end"] and feed.messages == [req()]


def test_a_refusal_after_the_body_was_read_in_full_waits_for_nothing():
    log = []
    feed = Feed([req(), req(b"", False)], log)
    run(drive(DrainRefused(answering(413, log, reads=2)), scope(), feed, []))
    assert log == ["recv", "recv", "start", "end"]


def test_a_refusal_with_no_body_adds_no_await():
    log = []
    feed = Feed([], log)
    sent = []
    run(drive(DrainRefused(answering(405, log)), scope(body=False), feed, sent))
    assert log == ["start", "end"] and sent == ["http.response.start", "http.response.body"]


def test_a_body_over_the_cap_does_not_hang():
    log = []

    class Endless(Feed):
        async def __call__(self):
            self.log.append("recv")
            return req(b"x" * 1000)

    sent = []
    run(drive(DrainRefused(answering(403, log), max_bytes=10_000, seconds=30), scope(), Endless([], log), sent))
    assert log.count("recv") == 11 and log[-2:] == ["start", "end"]      # stops past the cap, then answers


def test_a_stalled_client_ends_at_the_time_cap():
    log = []
    sent = []
    loop_time = []

    async def go():
        t = asyncio.get_running_loop().time()
        await drive(DrainRefused(answering(403, log), seconds=0.05), scope(), Feed([req()], log, stall=True), sent)
        loop_time.append(asyncio.get_running_loop().time() - t)

    run(go())
    assert log[-2:] == ["start", "end"] and 0.04 <= loop_time[0] < 2


def test_a_disconnect_while_draining_is_swallowed():
    log = []
    run(drive(DrainRefused(answering(403, log)), scope(), Feed([req()], log), []))
    assert log == ["recv", "recv", "start", "end"]       # the second receive was the disconnect


def test_a_websocket_scope_passes_straight_through():
    seen = []

    async def app(scope, receive, send):
        seen.append((scope["type"], receive, send))

    feed, sent = Feed([], []), []

    async def send(m):
        sent.append(m)

    run(DrainRefused(app)(scope(kind="websocket"), feed, send))
    assert seen == [("websocket", feed, send)]
