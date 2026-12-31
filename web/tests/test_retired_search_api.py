"""The retired chats' part of GET /api/search (?archive=1): outside the ordinary searches' slots, and stopped when the
asker leaves. The search itself is replaced; all values are invented."""

from __future__ import annotations

import socket
import threading
import urllib.parse
import urllib.request

from sala_web import search as SR

QUERY = "/api/search?q=needle&hours=1"


def held(monkeypatch):
    """SR.run replaced: an archive search stays until its asker is gone or `release` is set; `stopped` says it saw the
    asker gone."""
    started, stopped, release = threading.Event(), threading.Event(), threading.Event()

    def run(params, *args, archive=False, cancelled=lambda: False, **kw):
        if archive:
            started.set()
            for _ in range(200):
                if cancelled():
                    stopped.set()
                    break
                if release.wait(0.05):
                    break
        return {"results": []}

    monkeypatch.setattr(SR, "run", run)
    return started, stopped, release


def ask(served, query: str) -> socket.socket:
    at = urllib.parse.urlsplit(served["url"])
    s = socket.create_connection((at.hostname, at.port), timeout=10)
    s.sendall(f"GET {query} HTTP/1.1\r\nHost: {at.netloc}\r\n\r\n".encode())
    return s


def test_the_archive_s_part_takes_no_slot_of_the_ordinary_search(served, monkeypatch):
    started, _stopped, release = held(monkeypatch)
    waiting = [ask(served, QUERY + "&archive=1") for _ in range(2)]
    try:
        assert started.wait(10)
        for _ in range(3):
            assert urllib.request.urlopen(served["url"] + QUERY, timeout=10).status == 200
    finally:
        release.set()
        for s in waiting:
            s.close()


def test_the_archive_s_part_stops_when_its_asker_leaves(served, monkeypatch):
    started, stopped, release = held(monkeypatch)
    s = ask(served, QUERY + "&archive=1")
    try:
        assert started.wait(10)
        s.close()
        assert stopped.wait(5)
    finally:
        release.set()
        s.close()
