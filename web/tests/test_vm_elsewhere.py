"""A session this machine put to sleep for a move into a VM it has no connection to: its row says it is in its own VM,
from this machine's move mark alone, and never that it is asleep. All values are invented."""

from __future__ import annotations

import pytest

from conftest import advanced_on
from helpers_outbox_send import NAME, SID, env  # noqa: F401  (the fixture)
from helpers_serve import serve_app
from test_moved_session import front, isolated  # noqa: F401  (fixtures)
from test_peers import ADDRESS, certificate, clean  # noqa: F401  (fixtures)
from test_peers_ui import until
from test_signin_gate import HEADER


def mark(front, vm: str) -> None:
    folder = front.marker.parent.with_name(front.marker.parent.name + ".moving")
    folder.mkdir(exist_ok=True)
    (folder / SID).write_text(f"{vm}\n")


def rows(front) -> list[dict]:
    """NAME's rows of the Agents table and of the session list."""
    front.client.get("/api/peers")
    table = front.client.get("/api/overview").json()["sessions"]
    listed = [s for g in front.client.get("/api/sessions").json()["groups"] for s in g["sessions"]]
    return [s for s in [*table, *listed] if s["name"] == NAME]


def test_a_mark_for_an_unlinked_vm_says_so(front):
    front.vms(vm_a=None)
    mark(front, "vm-z")
    assert [r.get("movedTo") for r in rows(front)] == ["vm-z", "vm-z"]


@pytest.mark.parametrize("vm", [None, "vm-a", "Not a name"], ids=["no-mark", "linked-vm", "not-a-name"])
def test_without_such_a_record_the_row_is_as_before(front, vm):
    front.never.write_text("")          # nothing released: the sleeping copy is what is listed
    front.machines["vm-a"].row = None
    if vm:
        mark(front, vm)
    # a mark for a linked VM hides the copy, and that VM answers without the session: nothing is made up for it
    assert [r.get("movedTo") for r in rows(front)] == ([] if vm == "vm-a" else [None, None])


@pytest.mark.parametrize("width", [390, 1280])
def test_the_row_does_not_say_asleep(front, browser, width):
    front.vms(vm_a=None)
    front.machines["vm-a"].row = None
    mark(front, "vm-z")
    app = front.client.app
    advanced_on({"settings": app.state.settings})
    server, thread, port = serve_app(app)
    try:
        browser.send("Network.enable")
        browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: ADDRESS}})
        browser.width = width
        browser.open(f"http://127.0.0.1:{port}/overview")
        browser.wait_ready()
        row = "document.querySelector('#sp-table .sp-status')?.textContent"
        until(browser, f"({row} || '').includes('in its own VM')")
        assert "sleeping" not in browser.evaluate(row)
        assert "vm-z" in browser.evaluate("document.querySelector('#sp-table .sp-status').title")
    finally:
        app.state.shutting_down.set()
        server.should_exit = True
        thread.join(timeout=10)
