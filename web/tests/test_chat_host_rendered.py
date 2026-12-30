"""The chat lives in a VM (SALA_CHAT_HOST): the page served here reports what it drew (static/chatrendered.js -> POST
api/chat/rendered, with no `?host=`), this server forwards the report, and the VM logs it and closes the promise record
the drawn reply keeps. Two real servers on loopback ports, the VM's over TLS with a made-up peer key. All values are
invented."""

from __future__ import annotations

import contextlib
import threading
import time

import pytest
import uvicorn

from sala_web import chatrendered as RN
from sala_web import chatstore as CS
from sala_web import promises as PM
from sala_web import promisewatch as PWA
from helpers_board_items_ui import wait_for
from test_chat_host import NAME, apps, owner  # noqa: F401  (a fixture)
from test_peers import ADDRESS, certificate, clean  # noqa: F401  (fixtures)
from test_signin_gate import HEADER


@pytest.fixture(autouse=True)
def no_tick(monkeypatch):
    """The servers' own round over the records never comes: what closes one here is the report."""
    monkeypatch.setattr(PWA, "TICK_S", 3600.0)


def owed(app) -> tuple[str, str]:
    """An open promise and the reply that keeps it in `app`'s chat store, not drawn yet: (record id, reply's id)."""
    root = app.state.settings.sala_state_dir
    now = int(time.time() * 1000)
    how = {"send": "answer", "owner": "", "soon": True}
    CS.write_send(root, NAME, "Looking. Back soon.", interim=True, ts_ms=now - 60_000, **how)
    [(_, record)] = PM.open_of(root, NAME)
    reply, _ = CS.write_send(root, NAME, "Here it is.", to_id=record["id"], ts_ms=now - 30_000, **how)
    return record["id"], reply


def state_of(app, record: str) -> dict:
    [r] = [r for _, r in PM.entries(app.state.settings.sala_state_dir) if r["id"] == record]
    return r


def logged(app) -> list[list[str]]:
    p = app.state.settings.sala_state_dir / RN.LOG_NAME
    return [x.split("\t") for x in p.read_text().splitlines()] if p.exists() else []


def test_a_report_to_this_server_closes_the_record_in_the_vm(apps):
    here, there = apps[0], apps[1]
    record, reply = owed(there)
    report = {"items": [{"id": reply, "kind": "assistant", "text": "Here it is."}]}
    assert state_of(there, record)["state"] == PM.OPEN
    with owner(here) as client:
        r = client.post("/api/chat/rendered", json=report, headers={"Origin": "https://testserver"})
        here.state.shutting_down.set()
    assert (r.status_code, r.json()) == (200, {"ok": True, "written": 1}), r.text
    assert [row[1:4] for row in logged(there)] == [[NAME, reply, "assistant"]]
    closed = state_of(there, record)
    assert (closed["state"] != PM.OPEN, closed["why"], closed["closed_by"]) == (True, PM.SHOWN, reply), closed
    assert logged(here) == [], "nothing is logged on the machine that only forwards"


@contextlib.contextmanager
def plain(app):
    """This machine's page server on a loopback port without TLS, as behind the proxy that names who signed in."""
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    try:
        for _ in range(200):
            if srv.started:
                break
            time.sleep(0.05)
        yield f"http://127.0.0.1:{srv.servers[0].sockets[0].getsockname()[1]}"
    finally:
        app.state.shutting_down.set()
        srv.should_exit = True
        t.join(timeout=10)


def test_the_forwarded_chat_page_reports_a_new_reply_and_the_vm_closes_the_record(apps, browser):
    here, there = apps[0], apps[1]
    with plain(here) as url:
        browser.send("Network.enable")
        browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: ADDRESS}})
        browser.open(f"{url}/chat")
        assert wait_for(browser, "!!document.body && document.body.classList.contains('chat-session')"
                                 " && document.querySelector('#chat').textContent.includes('an answer written')",
                        30.0), "the forwarded page never draws the VM's chat"
        record, reply = owed(there)   # the reply arrives while the page is open
        drawn = f"!!document.querySelector('#chat > .msg[data-uuid=\"{reply}\"]')"
        assert wait_for(browser, drawn, 30.0), "the open page never draws the new reply"
        end = time.monotonic() + 30
        while state_of(there, record)["state"] == PM.OPEN and time.monotonic() < end:
            time.sleep(0.2)
        closed = state_of(there, record)
        sent = browser.evaluate("({ ...window.SalaChatRendered.last, pending: window.SalaChatRendered.pending() })")
    assert (closed.get("why"), closed.get("closed_by")) == (PM.SHOWN, reply), (closed, logged(there), sent)
    assert reply in [row[2] for row in logged(there)] and logged(here) == []
