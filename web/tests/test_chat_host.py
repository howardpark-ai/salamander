"""The chat session lives in a VM (SALA_CHAT_HOST): this machine's /chat routes are answered from there, a line typed
there arrives there once, and nothing else of that machine is reached through them. All values are invented."""

from __future__ import annotations

import json
import logging
import os
import shutil
import time

import httpx2
import pytest
from starlette.testclient import TestClient

from helpers_outbox_send import Pane
from sala_web import chatstore as CS
from sala_web import tmuxio as T
from test_chat_sign_lines import TEXTS, marked
from test_front import configure, serving
from test_peers import ADDRESS, CWD, KEYED, OTHER, SID, certificate, clean, make_app  # noqa: F401  (fixtures)
from test_sent_images import png
from test_signin_gate import HEADER

NAME, AGENT = "ada", "agent-ada"
AWAY = f"{NAME}@vm-a"
PID = os.getpid()
OLD = "a line of the old chat here"
FAR = "an answer written in the other machine"


def registry(app, state: str) -> None:
    root = app.state.settings.sala_state_dir
    root.mkdir(parents=True, exist_ok=True)
    row = {"id": AGENT, "name": NAME, "aliases": ["ada-old"], "state": state, "role": "front",
           "transcripts": [{"id": SID}]}
    (root / "sessions.json").write_text(json.dumps({"sessions": {AGENT: row}}))


def stored(app, text: str) -> None:
    root = app.state.settings.sala_state_dir
    # an hour old, never a fixed date: the store's next write rolls lines older than CS.ROLL_DAYS out of the thread
    CS.write_send(root, NAME, text, send="answer", owner="", ts_ms=int((time.time() - 3600) * 1000))


def set_aside(app) -> None:
    """The sleeping copy a move leaves behind here."""
    s = app.state.settings
    s.sleep_dir.mkdir(parents=True, exist_ok=True)
    (s.sleep_dir / SID).write_text(f"2026-01-01T00:00:00Z {NAME}\n")
    s.pane_map.write_text(f"{NAME}\t{SID}\t{NAME}\t{CWD}\n")


def fake_pane(monkeypatch) -> Pane:
    pane = Pane()

    async def pane_pid(_s, _pane):
        return PID

    async def capture(_s, _pane):
        return pane.screen()

    async def paste(_s, _pane, text):
        pane.draft += text

    async def send_enter(_s, _pane):
        if pane.draft:
            pane.submitted.append(pane.draft)
            pane.draft = ""

    async def clear_box(_s, _pane):
        pane.draft = ""
        return True, ""

    for fake in (pane_pid, capture, paste, send_enter, clear_box):
        monkeypatch.setattr(T, fake.__name__, fake)
    return pane


@pytest.fixture
def apps(tmp_path, monkeypatch, certificate):
    """(this machine, the VM, the VM's address, the VM's pane): the chat session runs in the VM alone, and this machine
    keeps its registry row and its old chat."""
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)   # conftest reads the transcript; here it is the chat store
    pane = fake_pane(monkeypatch)
    there = make_app(tmp_path / "vm", [(SID, "words on the other machine")])
    here = make_app(tmp_path / "here", [])
    registry(there, "live")
    registry(here, "retired")
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    stored(there, FAR)
    stored(here, OLD)
    with serving(there, certificate) as url:
        configure(tmp_path, monkeypatch, certificate, vm_a=url)
        monkeypatch.setenv("SALA_CHAT_HOST", "vm-a")
        yield here, there, url, pane


def owner(app) -> TestClient:
    return TestClient(app, base_url="https://testserver", follow_redirects=False, headers={HEADER: ADDRESS})


@pytest.fixture
def page(apps):
    here = apps[0]
    with owner(here) as client:
        yield client
        here.state.shutting_down.set()


def words(client, query: str = "") -> str:
    r = client.get("/api/chat/thread?replies=1" + query)
    assert r.status_code == 200, r.text
    return r.text


def until(true, seconds: float = 20.0) -> None:
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end
        time.sleep(0.1)


@pytest.mark.parametrize("sleeper", [False, True], ids=["no-copy-here", "sleeping-copy-here"])
def test_the_chat_is_answered_from_the_vm(apps, page, sleeper):
    if sleeper:
        set_aside(apps[0])
    got = page.get("/api/chat").json()
    assert (got["configured"], got["session"], got["present"]) == (True, AWAY, "live")
    thread = page.get("/api/chat/thread?replies=1").json()
    assert thread["session"] == AWAY
    assert FAR in words(page) and OLD not in words(page)
    [row] = page.get("/api/chat/session").json()["sessions"]
    assert (row["name"], row["host"], row["chatHere"], row["pid"], row["sessionId"], row["agentId"]) == (
        NAME, "vm-a", True, PID, SID, AGENT)
    assert f'data-chat-session="{AWAY}"' in page.get("/chat").text

    def listed():
        rows = [r for g in page.get("/api/sessions").json()["groups"] for r in g["sessions"] if r.get("host")]
        return [(r["name"], r.get("chat"), r.get("chatHere")) for r in rows] == [(NAME, True, True)]
    until(listed)


@pytest.mark.parametrize("ref", [NAME, AGENT, SID, "ada-old", AWAY])
def test_every_old_address_of_the_chat_session_leads_to_the_vm_s_row(page, ref):
    got = page.get(f"/api/resolve/{ref}").json()
    assert (got["found"], got["state"], got["name"]) == (True, "live", AWAY)


@pytest.mark.parametrize("off", ["SALA_CHAT_HOST", "SALA_VM_CHAT_HOSTS"])
def test_with_the_setting_or_the_link_off_the_chat_is_this_machine_s(apps, page, monkeypatch, off):
    monkeypatch.delenv(off)
    got = page.get("/api/chat").json()
    assert (got["session"], got["present"]) == (NAME, "absent")
    assert OLD in words(page) and FAR not in words(page)
    assert page.get("/api/chat/session").json() == {"sessions": []}
    assert f'data-chat-session="{NAME}"' in page.get("/chat").text
    assert page.get(f"/api/resolve/{AGENT}").json()["name"] == NAME
    asked = page.get("/api/chat?host=vm-a")   # as before: refused with the link on, no forwarding at all with it off
    assert FAR not in asked.text and (asked.status_code, off) in ((403, "SALA_CHAT_HOST"), (200, "SALA_VM_CHAT_HOSTS"))


def test_a_line_typed_at_chat_arrives_in_the_vm_once(apps, page):
    pane = apps[3]
    [row] = page.get("/api/chat/session").json()["sessions"]
    r = page.post(f"/api/s/{row['pid']}/send?host=vm-a", json={"text": "typed at chat"},
                  headers={"Origin": "https://testserver"})
    assert r.status_code == 200, r.text
    until(lambda: pane.submitted)
    time.sleep(1.5)
    assert pane.submitted == ["typed at chat"]


@pytest.mark.parametrize("text", TEXTS)
@pytest.mark.parametrize("way", ["send", "outbox"])
def test_a_sign_line_typed_at_chat_arrives_in_the_vm_as_words(apps, page, way, text):
    there, pane = apps[1], apps[3]
    [row] = page.get("/api/chat/session").json()["sessions"]
    url = f"/api/s/{row['pid']}/send?host=vm-a" if way == "send" else f"/api/outbox/{NAME}?host=vm-a"
    r = page.post(url, json={"text": text}, headers={"Origin": "https://testserver"})
    assert r.status_code == 200, r.text
    until(lambda: pane.submitted)
    assert pane.submitted == [marked(text)]
    if way == "outbox":     # the message the page shows and the VM's chat store holds is the one typed, unmarked
        assert r.json()["message"]["text"] in (text, text.strip())
        root = there.state.settings.sala_state_dir
        assert [x["body"] for x in CS.lines(root, NAME) if x["from"] == "user"] == [text.strip()]


@pytest.mark.parametrize("text", TEXTS)
@pytest.mark.parametrize("way", ["send", "outbox"])
def test_the_chat_s_machine_takes_an_unmarked_sign_line_and_types_it_as_words(tmp_path, monkeypatch, way, text):
    """The asker marked nothing: the machine the chat is on decides by itself what is its chat."""
    monkeypatch.setenv("SALA_PEER_CHAT", "on")
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    (tmp_path / "k").write_text(KEYED["X-Sala-Peer-Key"])
    monkeypatch.setenv("SALA_PEER_KEY_FILE", str(tmp_path / "k"))
    pane = fake_pane(monkeypatch)
    vm = TestClient(make_app(tmp_path / "vm", [(SID, "x")]), headers=KEYED)
    if way == "send":
        r = vm.post(f"/api/s/{PID}/send", json={"text": text, "sessionId": SID})
    else:
        r = vm.post(f"/api/outbox/{NAME}", json={"text": text})
    assert r.status_code == 200, r.text
    until(lambda: pane.submitted)
    assert pane.submitted == [marked(text)]
    if way == "outbox":
        assert r.json()["message"]["text"] in (text, text.strip())


def test_another_member_s_chat_never_reaches_the_vm(apps, page, caplog):
    pane = apps[3]
    caplog.set_level(logging.INFO, "sala_web.front")
    del page.headers[HEADER]
    reads = ("/chat", "/api/chat", "/api/chat/thread", "/api/chat/session", f"/api/resolve/{AGENT}")
    writes = ("/api/chat/open", "/api/chat/rendered", f"/api/s/{PID}/send?host=vm-a", f"/api/outbox/{NAME}?host=vm-a")
    for headers in ({}, {HEADER: OTHER}):
        for method, path in [("GET", p) for p in reads] + [("POST", p) for p in writes]:
            r = page.request(method, path, headers={**headers, "Origin": "https://testserver"},
                             **({"json": {"text": "not theirs"}} if method == "POST" else {}))
            assert r.status_code in (401, 403) and FAR not in r.text and AWAY not in r.text, (path, r.status_code)
    assert pane.submitted == []
    assert not [m for m in caplog.messages if m.startswith("forward ") and not m.endswith("refused")]


def test_with_no_owner_named_here_nothing_is_forwarded(apps, page, monkeypatch, caplog):
    """The gates in front pass everyone then: the forwarder's own owner check is what refuses."""
    caplog.set_level(logging.INFO, "sala_web.front")
    monkeypatch.delenv("SALA_OWNER_EMAILS")
    for path in ("/api/chat", "/api/chat/thread", "/api/chat/session"):
        r = page.get(path)
        assert r.status_code == 403 and FAR not in r.text, (path, r.status_code)
    assert not [m for m in caplog.messages if m.startswith("forward ") and not m.endswith("refused")]


def test_no_parameter_reaches_another_session(apps, page):
    url = apps[2]
    with httpx2.Client(base_url=url, verify=False) as vm:
        for path in ("/api/chat/session?also=other", "/api/chat/thread?entry=1&session=" + SID, "/api/chat?name=x"):
            assert vm.get(path, headers=KEYED).status_code == 403, path
        assert vm.get("/api/chat", headers=KEYED).status_code == 200
    # this end drops them before it asks
    assert [r["name"] for r in page.get("/api/chat/session?also=nobody").json()["sessions"]] == [NAME]
    assert page.get("/api/chat/thread?session=other&replies=1").json()["session"] == AWAY


def test_a_write_needs_the_switch(page, monkeypatch):
    monkeypatch.delenv("SALA_PEER_SEND")
    for path in ("/api/chat/open", "/api/chat/rendered"):
        r = page.post(path, json={}, headers={"Origin": "https://testserver"})
        assert r.status_code == 403, (path, r.text)


@pytest.fixture
def pictures(tmp_path, monkeypatch):
    """(the only root a picture is served from, a folder outside it), one picture in each, and a board with a web
    address. Listed before `apps`, which reads them."""
    home, out = tmp_path / "pictures", tmp_path / "out"
    try:
        for p in (home / "mock.png", out / "elsewhere.png"):
            p.parent.mkdir(parents=True)
            p.write_bytes(png())
        monkeypatch.setenv("SALA_WEB_IMAGE_ROOTS", str(home))
        monkeypatch.setenv("SALA_WEB_HOME_BOARD", "demo")
        monkeypatch.setenv("SALA_WEB_STACKSHOT_WEB", "https://board.example.test/demo")
        monkeypatch.setenv("SALA_WEB_BOARDS", str(tmp_path / "no-boards.toml"))
        yield home, out
    finally:
        shutil.rmtree(home, ignore_errors=True)
        shutil.rmtree(out, ignore_errors=True)


def test_a_sent_line_keeps_its_picture_and_item_ids_through_the_peer_path(pictures, apps, page):
    home, out = pictures
    there, url = apps[1:3]
    words = f"Filed demo#12.\n\n![mock]({home}/mock.png)\n\n![out]({out}/elsewhere.png)"
    CS.write_send(there.state.settings.sala_state_dir, NAME, words, send="answer", owner="", soon=True)
    messages = page.get("/api/chat/thread?replies=1").json()["messages"]
    blk = next(b for m in messages for b in m["blocks"] if "Filed" in b.get("text", ""))
    assert "[demo#12](https://board.example.test/demo/items/12)" in blk["text"]
    shown, refused = [f"/{o['url']}?host=vm-a" for o in blk["localImages"]]      # the page adds the host (localImage)
    r = page.get(shown)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png", r.text
    r = page.get(refused)
    assert r.status_code == 404 and r.json()["code"] == "imgOutside", r.text
    # another member of this machine
    assert [page.get(u, headers={HEADER: OTHER}).status_code for u in (shown, refused)] == [403, 403]
    with httpx2.Client(base_url=url, verify=False) as vm:       # the asked machine's own guard; the key alone gets none
        for u in (shown, refused):
            path = u.split("?")[0]
            assert vm.get(path, headers={**KEYED, "X-Sala-Peer-User": OTHER}).status_code == 403
            assert vm.get(path, headers={"X-Sala-Peer-Key": KEYED["X-Sala-Peer-Key"]}).status_code == 403
