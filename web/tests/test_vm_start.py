"""Starting a session in a VM from a page whose machine has none (web/docs/spec/peers.md, *Starting a session
there*): one verb, POST /api/start, forwarded to the VM, which checks the name, the project, the model, the lane and the
effort itself and queues the start with a fake `sala` here; GET /api/start says what the VM offers. All values are
invented."""

from __future__ import annotations

import json
import logging
import sys
import time

import httpx2
import pytest
from starlette.testclient import TestClient

from helpers_new_session import (  # noqa: F401  (fixtures)
    OP, ROWS_LOADED, click, open_page, pick, sala, set_scope, set_value, wait_for, wait_state)
from sala_web import shelllink as SL
from sala_web import vmhosts as VM
from test_front import configure, serving
from test_peers import ADDRESS, KEYED, OTHER, SID, certificate, clean, make_app  # noqa: F401  (fixtures)
from test_signin_gate import HEADER

OK = {"name": "demo-one", "project": "projects/demo", "model": "opus"}
FAKE_SALA = """#!{python}
import json, sys
with open({seen!r}, "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
if sys.argv[1:] == ["lane", "--json"]:
    print(json.dumps({{"default": "subscription-2", "lanes": []}}))
elif sys.argv[1:3] == ["op", "spawn"]:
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


def vm_own_settings(tmp_path):
    """The VM's defaults and its record of a dormant lane: the page's machine has neither."""
    (tmp_path / "vm" / "claude" / "settings.json").write_text('{"model": "sonnet", "effortLevel": "low"}')
    (tmp_path / "vm" / "sala").mkdir(exist_ok=True)
    (tmp_path / "vm" / "sala" / "lane-state.tsv").write_text("bedrock\tdormant\tno seat\t2026-01-01T00:00:00Z\n")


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
    vm_own_settings(tmp_path)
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
    {"mandate": "do this"}, {"cwd": "/"}, {"role": "back"},
    {"lane": "x"}, {"lane": "--cwd"}, {"lane": "api\n"}, {"lane": "max"}, {"lane": "bedrock"}, {"lane": 5},
    {"effort": "ultra"}, {"effort": "--cwd"}, {"effort": "max "}, {"effort": None},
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


def test_the_lane_and_effort_reach_sala_as_its_own_options(two, caplog):
    client, _, seen = two
    caplog.set_level(logging.INFO)
    assert post(client, {**OK, "lane": "api", "effort": "max"}).status_code == 200
    [argv] = spawns(seen)
    assert argv[:-1] == ["op", "spawn", "demo-one", "--project", "projects/demo", "--role", "none", "--lane", "api",
                         "--model", "opus", "--effort", "max", "--from", "sala-web", "--words"]
    [line] = start_lines(caplog)
    assert "lane=api effort=max " in line


def test_no_lane_or_effort_means_the_vm_s_own(two):
    client, _, seen = two
    assert post(client, {**OK, "lane": "", "effort": ""}).status_code == 200
    assert not {"--lane", "--effort"} & set(spawns(seen)[0])


def test_the_choices_and_defaults_are_the_vm_s(two, tmp_path):
    client, url, seen = two
    (tmp_path / "here" / "claude" / "settings.json").write_text('{"model": "haiku", "effortLevel": "high"}')
    r = client.get("/api/start?host=vm-a")
    assert r.status_code == 200, r.text
    got = r.json()
    assert set(got) == {"lanes", "efforts", "models", "defaults"}
    assert got["defaults"] == {"lane": "subscription-2", "model": "sonnet", "effort": "low"}
    assert "subscription-1" in got["lanes"] and "bedrock" not in got["lanes"]
    assert got["efforts"] == ["low", "medium", "high", "xhigh", "max"]
    assert got["models"] == ["opus", "sonnet", "haiku", "fable"]
    assert not spawns(seen)
    with httpx2.Client(base_url=url, verify=False) as vm:
        assert vm.get("/api/start", headers={**KEYED, "X-Sala-Peer-User": OTHER}).status_code == 403
    assert client.get("/api/start?host=vm-a", headers={HEADER: OTHER}).status_code == 403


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


def pages_only(monkeypatch, tmp_path):
    """The page's machine has no sessions of its own. The VM shares this process's environment and keeps its own."""
    monkeypatch.setenv("SALA_NO_OWN_SESSIONS", "1")
    real = SL.no_local_shell
    monkeypatch.setattr(SL, "no_local_shell",
                        lambda settings: not settings.claude_dir.is_relative_to(tmp_path / "vm") and real(settings))


def test_a_page_server_starts_in_the_vm_and_never_on_itself(two, tmp_path, monkeypatch):
    client, _, seen = two
    pages_only(monkeypatch, tmp_path)
    r = client.post("/api/start", json=OK)
    assert (r.status_code, r.json()["code"]) == (403, "noShell"), r.text
    for host in ("gone", "", "vm-a&host=vm-a"):
        assert client.post(f"/api/start?host={host}", json=OK).status_code == 404, host
    assert not calls(seen)
    assert post(client).status_code == 200
    assert len(spawns(seen)) == 1
    monkeypatch.delenv("SALA_VM_CHAT_HOSTS")   # nothing is forwarded now
    assert post(client).status_code == 404
    assert len(spawns(seen)) == 1


def test_a_machine_with_no_shell_of_its_own_takes_no_start_from_a_peer(two, monkeypatch, caplog):
    _, url, seen = two
    caplog.set_level(logging.INFO)
    monkeypatch.setenv("SALA_NO_OWN_SESSIONS", "1")
    r = ask_vm(url)
    assert (r.status_code, r.json()["code"]) == (403, "noShell"), r.text
    assert not calls(seen)
    [line] = start_lines(caplog)
    assert "outcome=refused" in line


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
    vm_own_settings(tmp_path)
    sala.lane_default("subscription-2")
    with serving(there, certificate) as url:
        configure(tmp_path, monkeypatch, certificate, vm_a=url, vm_b=url)
        monkeypatch.setenv("SALA_START_HOSTS", "vm-a,vm-b")
        browser.send("Network.enable")
        browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: ADDRESS}})
        # not open_form: with two machines and none picked there is no lane list to wait for
        open_page(browser, served, 1280, 800)
        click(browser, "#side-new")
        assert wait_for(browser, ROWS_LOADED, 10.0)
        set_scope(browser, "example")
        shown = ("['.ns-role', '#ns-mandate', '#ns-lane', '#ns-effort', '#ns-host']"
                 ".map((s) => document.querySelector(s).getClientRects().length > 0)")
        browser.evaluate("document.querySelector('#ns-form details').open = true; ''")
        assert browser.evaluate(shown) == [False, False, True, True, True]
        pick(browser, "projects/demo")
        set_value(browser, "#ns-name", "demo-one")
        assert browser.evaluate("document.querySelector('#ns-submit').disabled") is True   # two: a person picks
        browser.evaluate("const h = document.querySelector('#ns-host'); h.value = 'vm-b'; "
                         "h.dispatchEvent(new Event('change')); ''")
        # what "use default" stands for is what the picked machine follows
        labels = ("['#ns-lane', '#ns-model', '#ns-effort']"
                  ".map((s) => document.querySelector(s).options[0].textContent).join(' | ')")
        deadline = time.monotonic() + 10
        while "sonnet" not in browser.evaluate(labels) and time.monotonic() < deadline:
            time.sleep(0.05)
        lane, model, effort = browser.evaluate(labels).split(" | ")
        assert "sonnet" in model and "low" in effort and lane != effort, (lane, model, effort)
        assert browser.evaluate("[...document.querySelector('#ns-lane').options].map((o) => o.value)"
                                ".includes('bedrock')") is False
        assert browser.evaluate("[...document.querySelector('#ns-model').options].map((o) => o.value)"
                                ".includes('__other')") is False
        browser.evaluate("document.querySelector('#ns-lane').value = 'subscription-1'; "
                         "document.querySelector('#ns-effort').value = 'high'; ''")
        click(browser, "#ns-submit")
        wait_state(browser, "demo-one@vm-b: queued")
        [argv] = [r["argv"] for r in sala.spawns()]
        assert argv[:-1] == ["op", "spawn", "demo-one", "--project", "projects/demo", "--role", "none",
                             "--lane", "subscription-1", "--effort", "high", "--from", "sala-web", "--words"]
        ops = tmp_path / "vm" / "sala" / "ops"   # the state folder of the machine that runs the start
        ops.mkdir(parents=True)
        (ops / f"{OP}.op").write_text("verb=spawn\nstate=stuck\nresult=no lane\nfrom=sala-web\n")
        assert "no lane" in wait_state(browser, "demo-one@vm-b: failed")["status"]
