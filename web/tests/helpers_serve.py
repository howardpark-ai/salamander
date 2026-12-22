"""Start the app under uvicorn on a loopback port the test already holds.

Picking a free port, closing it, and then letting uvicorn bind it leaves a gap in which another process can take the
port (`OSError: [Errno 98] address already in use`). Here the socket is bound once, listens from that moment, and is
handed to the server, so the port is never free between the pick and the use."""

from __future__ import annotations

import socket
import threading
import time


def bound_socket() -> socket.socket:
    """A listening loopback socket on a free port (`sock.getsockname()[1]`)."""
    # IPPROTO_TCP by name: asyncio sets TCP_NODELAY only on a socket whose `proto` says TCP (the default is 0), and accepted
    # connections take the listener's. Without it every response waits about 40 ms on Nagle and the delayed ACK.
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    sock.listen(100)
    return sock


def serve_app(app) -> tuple:
    """(server, thread, port): `app` served on a socket bound once and handed to uvicorn, waited on until it has started.
    Stop it with `server.should_exit = True` and `thread.join()`; the socket is closed when the server returns."""
    import uvicorn

    sock = bound_socket()
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))

    def run() -> None:
        try:
            server.run(sockets=[sock])
        finally:
            sock.close()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started
    return server, thread, port
