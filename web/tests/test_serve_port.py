"""The test server's port is never free between the moment it is picked and the moment the server holds it: another process that binds in that
gap makes the server fail with "address already in use". The fixtures bind once and hand the bound socket to uvicorn."""

from __future__ import annotations

import errno
import socket

import urllib.error
import urllib.request

import pytest
import uvicorn


def status(url: str) -> int:
    try:
        return urllib.request.urlopen(url, timeout=10).status
    except urllib.error.HTTPError as e:
        return e.code


@pytest.fixture
def probes(monkeypatch):
    """For each server that starts: whether a second socket could take its port at the moment `Server.run` is entered (a free port: it could)."""
    seen: list[bool] = []
    real = uvicorn.Server.run

    def run(self, sockets=None):
        port = sockets[0].getsockname()[1] if sockets else self.config.port
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
                seen.append(True)
            except OSError as e:
                assert e.errno == errno.EADDRINUSE, e
                seen.append(False)
        return real(self, sockets=sockets)

    monkeypatch.setattr(uvicorn.Server, "run", run)
    return seen


def test_the_served_app_holds_its_port_before_the_server_starts(probes, served):
    assert probes == [False], "the port was free when the server started: another process could take it"
    assert status(served["url"] + "/") == 200


def test_serve_app_holds_its_port_before_the_server_starts_and_frees_it_after(probes):
    from helpers_serve import serve_app

    async def app(scope, receive, send):   # an ASGI app that answers every request with an empty 404
        if scope["type"] == "http":
            await send({"type": "http.response.start", "status": 404, "headers": []})
            await send({"type": "http.response.body", "body": b""})

    server, thread, port = serve_app(app)
    try:
        assert probes == [False]
        assert status(f"http://127.0.0.1:{port}/") == 404
    finally:
        server.should_exit = True
        thread.join(timeout=10)
    assert not thread.is_alive()
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)   # (a closed connection may still wait out its time)
        probe.bind(("127.0.0.1", port))   # no listener is left: the socket was closed with the server


def test_serve_app_sends_without_nagle(monkeypatch):
    """Accepted connections have TCP_NODELAY, as when uvicorn binds the port itself: without it each response stalls about 40 ms."""
    from uvicorn.protocols.http.auto import AutoHTTPProtocol
    from helpers_serve import serve_app

    nodelay: list[int] = []
    real = AutoHTTPProtocol.connection_made

    def connection_made(self, transport):
        nodelay.append(transport.get_extra_info("socket").getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY))
        real(self, transport)

    monkeypatch.setattr(AutoHTTPProtocol, "connection_made", connection_made)

    async def app(scope, receive, send):
        if scope["type"] == "http":
            await send({"type": "http.response.start", "status": 404, "headers": []})
            await send({"type": "http.response.body", "body": b""})

    server, thread, port = serve_app(app)
    try:
        assert status(f"http://127.0.0.1:{port}/") == 404
    finally:
        server.should_exit = True
        thread.join(timeout=10)
    assert nodelay and all(nodelay)
