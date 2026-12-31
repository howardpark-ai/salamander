"""Starting a session in a VM from a page whose machine has none (web/docs/spec/peers.md, *Starting a session
there*): one verb, POST /api/start, forwarded to the VM, which checks the name, the project and the model itself and
queues the start with a fake `sala` here. All values are invented."""

from __future__ import annotations

import json
import logging
import sys

import httpx2
import pytest
from starlette.testclient import TestClient

from helpers_new_session import OP, click, open_form, pick, sala, set_value, wait_state  # noqa: F401  (fixtures)
from sala_web import vmhosts as VM
from test_front import configure, serving
from test_peers import ADDRESS, KEYED, OTHER, SID, certificate, clean, make_app  # noqa: F401  (fixtures)
from test_signin_gate import HEADER

OK = {"name": "demo-one", "project": "projects/demo", "model": "opus"}
FAKE_SALA = """#!{python}
import json, sys
with open({seen!r}, "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
if sys.argv[1:3] == ["op", "spawn"]:
    if sys.argv[3] == "taken":
        print("sala: 'taken' is running already", file=sys.stderr)
        sys.exit(1)
    print("queued op 1700000000-42: spawn")
"""


@pytest.fixture
def vm_setup(tmp_path, monkeypatch):
    """The VM's own things: its page list and a `sala` that only records what it was asked."""
    brain = tmp_path / "brain" / "projects"
    brain.mkdir(parents=True)
    (brain / "demo.md").write_text("---\ntitle: Demo\ntype: project\n---\n")
    seen = tmp_path / "sala.argv"
    fake = tmp_path / "sala-fake"
    fake.write_text(FAKE_SALA.format(python=sys.executable, seen=str(seen)))
    fake.chmod(0o700)
    monkeypatch.setenv("SALA_WEB_BRAIN_DIR", str(tmp_path / "brain"))
    monkeypatch.setenv("SALA_WEB_PAGE_DIRS", "projects")
    monkeypatch.setenv("SALA_WEB_PROJECTS_CMD", "false")
    monkeypatch.setenv("SALA_WEB_SALA_CMD", str(fake))
    return seen


def calls(seen) -> list[list[str]]:
    return [json.loads(x) for x in seen.read_text().splitlines()] if seen.exists() else []


def spawns(seen) -> list[list[str]]:
    return [c for c in calls(seen) if c[:2] == ["op", "spawn"]]


@pytest.fixture
def two(tmp_path, monkeypatch, certificate, vm_setup):
    """(the page's machine as a client signed in as the owner, the VM's address, the VM's sala calls)."""
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    there = make_app(tmp_path / "vm", [(SID, "words on a")])
    here = make_app(tmp_path / "here", [])
    with serving(there, certificate) as url:
        configure(tmp_path, monkeypatch, certificate, vm_a=url)
        with TestClient(here, base_url="https://testserver", headers={HEADER: ADDRESS}) as client:
            yield client, url, vm_setup
            here.state.shutting_down.set()


def post(client, body=OK, **headers):
    return client.post("/api/start?host=vm-a", json=body, headers=headers)


def ask_vm(url, body=OK, **headers):
    with httpx2.Client(base_url=url, verify=False) as vm:
        return vm.post("/api/start", json=body, headers={**KEYED, **headers})


def start_lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "sala_web.start"]


def test_the_owner_starts_a_session_in_the_vm_and_one_line_says_so(two, caplog):
    client, _, seen = two
    caplog.set_level(logging.INFO)
    r = post(client)
    assert (r.status_code, r.json()["op"], r.json()["name"]) == (200, "1700000000-42", "demo-one"), r.text
    [argv] = spawns(seen)
    assert argv[:-1] == ["op", "spawn", "demo-one", "--project", "projects/demo", "--role", "none", "--model", "opus",
                         "--from", "sala-web", "--words"]
    [line] = start_lines(caplog)
    fields = (f"caller={ADDRESS}", "name=demo-one", "project=projects/demo", "model=opus", "outcome=queued")
    for part in ("time=", *fields):
        assert part in line


def test_no_model_means_the_vm_s_own_default(two):
    client, _, seen = two
    assert post(client, {"name": "demo-one", "project": "projects/demo"}).status_code == 200
    assert "--model" not in spawns(seen)[0]


@pytest.mark.parametrize("change", [
    {"name": "-x"}, {"name": "a b"}, {"name": "demo-one\n"}, {"name": "x;id"}, {"name": "a" * 49}, {"name": 5},
    {"project": "projects/nothing"}, {"project": "../demo"}, {"project": "projects/demo\n"},
    {"model": "gpt"}, {"model": "--cwd"}, {"model": "claude-opus-5"},
    {"mandate": "do this"}, {"cwd": "/"}, {"role": "back"}, {"lane": "x"}, {"effort": "max"},
], ids=repr)
def test_the_vm_refuses_anything_else_and_starts_nothing(two, caplog, change):
    _, url, seen = two
    caplog.set_level(logging.INFO)
    r = ask_vm(url, {**OK, **change})
    assert r.status_code in (400, 409), r.text
    assert not spawns(seen)
    [line] = start_lines(caplog)
    assert "outcome=refused" in line
    for free in ("do this", "--cwd", "x;id", "a b", "../demo", "gpt"):
        assert free not in line


def test_sala_s_refusal_reaches_the_page(two, caplog):
    client, _, _ = two
    caplog.set_level(logging.INFO)
    r = post(client, {**OK, "name": "taken"})
    assert r.status_code == 409 and "running already" in r.json()["error"], r.text
    assert "outcome=refused" in start_lines(caplog)[0]


@pytest.mark.parametrize("headers,off", [
    ({"X-Sala-Peer-User": OTHER}, None),
    ({"X-Sala-Peer-From": "203.0.113.9"}, None),
    ({}, "SALA_PEER_CHAT"),
    ({}, "SALA_PEER_SEND"),
    ({"X-Sala-Version": "1"}, None),
], ids=["not-the-owner", "from-elsewhere", "chat-off", "send-off", "an-older-asker"])
def test_the_vm_s_own_guard(two, monkeypatch, headers, off):
    _, url, seen = two
    if off:
        monkeypatch.delenv(off)
    assert ask_vm(url, **headers).status_code in (403, 409)
    assert not spawns(seen)


def test_the_page_s_machine_takes_it_from_the_owner_alone(two):
    client, _, seen = two
    assert post(client, **{HEADER: OTHER}).status_code == 403
    assert post(client, origin="https://elsewhere.example.test").status_code == 403
    assert not calls(seen)


def test_a_request_naming_a_host_never_starts_here(two, monkeypatch):
    client, _, seen = two
    monkeypatch.delenv("SALA_VM_CHAT_HOSTS")   # nothing is forwarded now
    assert post(client).status_code == 404
    assert not spawns(seen)


def test_the_start_s_state_comes_back_from_the_vm(two, tmp_path):
    client, _, _ = two
    ops = tmp_path / "vm" / "sala" / "ops"
    ops.mkdir(parents=True)
    (ops / "1700000000-42.op").write_text("state=stuck\nresult=no lane\nverb=spawn\nfrom=sala-web\narg=demo-one\n")
    (ops / "1700000000-43.op").write_text("state=done\nverb=retire\nfrom=cli\narg=other\n")
    r = client.get("/api/start?op=1700000000-42&host=vm-a")
    assert r.json() == {"op": "1700000000-42", "state": "stuck", "result": "no lane"}, r.text
    assert client.get("/api/start?op=1700000000-43&host=vm-a").status_code == 404


def test_the_form_is_told_which_machines_take_a_start(two, monkeypatch):
    client, _, _ = two
    assert "startHosts" not in client.get("/api/spawn/options").json()   # not set: today's form
    monkeypatch.setenv("SALA_START_HOSTS", "vm-a, gone")
    assert client.get("/api/spawn/options").json()["startHosts"] == [{"name": "vm-a", "tag": "vm-a"}]
    monkeypatch.setenv("SALA_START_HOSTS", "gone")
    assert client.get("/api/spawn/options").json()["startHosts"] == []   # never a start on this machine instead


def test_the_route_is_the_new_format(two):
    assert VM.EXCHANGE == 2


def test_the_form_starts_in_the_picked_machine(tmp_path, monkeypatch, certificate, sala, served, browser):
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    there = make_app(tmp_path / "vm", [(SID, "words on a")])
    with serving(there, certificate) as url:
        configure(tmp_path, monkeypatch, certificate, vm_a=url, vm_b=url)
        monkeypatch.setenv("SALA_START_HOSTS", "vm-a,vm-b")
        browser.send("Network.enable")
        browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: ADDRESS}})
        open_form(browser, served, scope="example")
        shown = ("['.ns-role', '#ns-mandate', '#ns-lane', '#ns-effort', '#ns-host']"
                 ".map((s) => document.querySelector(s).getClientRects().length > 0)")
        browser.evaluate("document.querySelector('#ns-form details').open = true; ''")
        assert browser.evaluate(shown) == [False, False, False, False, True]
        pick(browser, "projects/demo")
        set_value(browser, "#ns-name", "demo-one")
        assert browser.evaluate("document.querySelector('#ns-submit').disabled") is True   # two: a person picks
        browser.evaluate("const h = document.querySelector('#ns-host'); h.value = 'vm-b'; "
                         "h.dispatchEvent(new Event('change')); ''")
        click(browser, "#ns-submit")
        wait_state(browser, "demo-one@vm-b: queued")
        [argv] = [r["argv"] for r in sala.spawns()]
        assert argv[:-1] == ["op", "spawn", "demo-one", "--project", "projects/demo", "--role", "none",
                             "--from", "sala-web", "--words"]
        ops = tmp_path / "vm" / "sala" / "ops"   # the state folder of the machine that runs the start
        ops.mkdir(parents=True)
        (ops / f"{OP}.op").write_text("verb=spawn\nstate=stuck\nresult=no lane\nfrom=sala-web\n")
        assert "no lane" in wait_state(browser, "demo-one@vm-b: failed")["status"]
