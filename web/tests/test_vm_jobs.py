"""A VM's jobs switched and run from the page of another machine (peer_guard.py JOBS, routes_jobs.py, cardfeed.py): two
real servers in one process, the VM's `sala` a stub that records what it was asked. All values are invented."""

from __future__ import annotations

import contextlib
import json
import logging
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from ssl import PROTOCOL_TLS_SERVER, SSLContext

import httpx2
import pytest

from sala_web import cardfeed as CFD
from sala_web import jobs as JB
from sala_web import peer_guard as PG
from sala_web import vmhosts as VM
from sala_web.app import create_app
from sala_web.config import Settings
from test_cards_feed import OTHER, OWNER, clean, client, hold, reading, until  # noqa: F401  (`clean`: a fixture)
from test_front import serving
from test_peers import ADDRESS, PEER_KEY, certificate  # noqa: F401  (a fixture)
from test_signin_gate import HEADER

HOST = JB.machine_name()
KEY = {"X-Sala-Peer-Key": PEER_KEY}
ASKS = {**KEY, VM.USER_HEADER: ADDRESS, VM.VERSION_HEADER: VM.VERSION}   # as the asking page sends a call
# a stand-in for `sala`: what it was asked, one line a call, and the marker `sala job off` leaves
STUB = """import json, pathlib, sys
argv, state = sys.argv[1:], pathlib.Path({state!r})
if argv[:1] != ["job"]:      # the app also asks `sala` other things of its own
    sys.exit(1)
with open({log!r}, "a") as f:
    f.write(json.dumps(argv) + "\\n")
marker = state / "job-off" / argv[2]
marker.parent.mkdir(parents=True, exist_ok=True)
if argv[1] == "off":
    marker.touch()
elif argv[1] == "on":
    marker.unlink(missing_ok=True)
print("done:", argv[1], argv[2])
"""


def timer(name: str, **more) -> dict:
    return {"name": f"{name}.timer", "scope": "user", "summary": "an invented job", "plain": "every day at 09:00",
            "next": {"epoch": int(time.time()) + 3600}, "result": {"state": "ok"}, **more}


TIMERS = [timer("tidy"), timer("nightly-backup-x"), timer("root-owned", scope="system")]


@pytest.fixture(autouse=True)
def switches(monkeypatch, tmp_path, clean):
    """The VM's settings, and no journal read for a run list."""
    for k in ("SALA_PEER_JOBS", "SALA_PEER_CHAT", "SALA_PEER_SEND", "SALA_PEER_LOCAL_ONLY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_PEER_JOBS", "on")
    monkeypatch.setenv("SALA_PEER_OWNER_EMAILS", ADDRESS)
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    (tmp_path / "vm-peer.key").write_text(PEER_KEY + "\n")
    monkeypatch.setenv("SALA_PEER_KEY_FILE", str(tmp_path / "vm-peer.key"))
    monkeypatch.setattr(JB, "run_ssh", lambda *a: pytest.fail("ssh was used"))


class Machine:
    """One VM served for real, with its own state folder, job reading and stub `sala`."""

    def __init__(self, top: Path, timers: list):
        top.mkdir(parents=True)
        self.state, self.asked_log = top / "sala", top / "asked"
        stub = top / "sala-stub.py"
        stub.write_text(STUB.format(state=str(self.state), log=str(self.asked_log)))
        self.app = create_app(Settings(socket=top / "s.sock", state_dir=top / "state", claude_dir=top / "claude",
                                       sala_state_dir=self.state, tmux_socket_name="salaweb-pytest-unused",
                                       roles_cmd=["false"], sala_cmd=[sys.executable, str(stub)]))
        self.url = ""
        self.read(timers)

    def read(self, timers: list, at_ms: float | None = None) -> None:
        hold(self.app.state.schedules._swr, {**reading(timers), "fetchedAt": int(at_ms or time.time() * 1000)})

    def asked(self) -> list[list[str]]:
        return [json.loads(x) for x in self.asked_log.read_text().splitlines()] if self.asked_log.exists() else []


@contextlib.contextmanager
def machine(top: Path, certificate, timers: list = TIMERS):
    m = Machine(top, timers)
    with serving(m.app, certificate) as m.url:
        yield m


def feed_from(tmp_path: Path, monkeypatch, certificate, **urls) -> None:
    """The showing machine's peers file and SALA_CARD_PEERS, the peers named `vm_a` as "vm-a"."""
    (tmp_path / "peer.key").write_text(PEER_KEY + "\n")
    peers = [{"name": n.replace("_", "-"), "url": u, "key_file": str(tmp_path / "peer.key"),
              "cert_file": str(certificate[0])} for n, u in urls.items()]
    (tmp_path / "peers.json").write_text(json.dumps({"peers": peers}))
    monkeypatch.setenv("SALA_PEERS_FILE", str(tmp_path / "peers.json"))
    monkeypatch.setenv("SALA_CARD_PEERS", "jobs=" + ",".join(p["name"] for p in peers))


@contextlib.contextmanager
def page(top: Path, **headers):
    app = create_app(Settings(socket=top / "s.sock", state_dir=top / "state", claude_dir=top / "claude",
                              sala_state_dir=top / "sala", tmux_socket_name="salaweb-pytest-unused",
                              roles_cmd=["false"]))
    hold(app.state.schedules._swr, {**reading([]), "fetchedAt": int(time.time() * 1000)})
    with client(app, **(headers or OWNER)) as c:
        yield c


def row(doc: dict, name: str = "tidy") -> dict:
    return next(r for r in doc["jobs"] if r["name"] == name)


def fed(c, name: str = "tidy") -> dict:
    return row(until(c, "/api/jobs", lambda d: d["jobs"]), name)


def switch(c, to: str, name: str = "tidy", on: str = "vm-a", **more):
    return c.post(f"/api/jobs/{name}/switch", json={"state": to, "machine": on, **more})


@pytest.fixture
def one(tmp_path, monkeypatch, certificate):
    """(the VM "vm-a", the page fed by it)."""
    with machine(tmp_path / "vm", certificate) as vm:
        feed_from(tmp_path, monkeypatch, certificate, vm_a=vm.url)
        with page(tmp_path / "page") as c:
            yield vm, c


# ── end to end ──
def test_a_vms_job_is_switched_run_and_its_runs_read(one, caplog):
    vm, c = one
    runs = vm.state / "job-runs"
    runs.mkdir(parents=True)
    (runs / "tidy.jsonl").write_text(json.dumps(
        {"start": 1700000000, "end": 1700000007, "result": "ok", "summary": "3 files"}) + "\n")
    before = fed(c)
    assert (before["switchable"], before["readonly"], before["state"], before["machine"]) == (True, False, "on", "vm-a")
    assert "peer" not in before and "there" not in before
    assert [x for x in before["copies"] if x.get("vm")] and not before["copies"][0].get("say")
    with caplog.at_level(logging.INFO, logger="sala_web"):
        r = switch(c, "off")
        assert (r.status_code, r.json()["ok"], r.json()["machine"]) == (200, True, "vm-a"), r.text
        off = row(c.get("/api/jobs").json())
        assert (off["state"], off["next"]) == ("off", None), "the new state shows at once"
        assert switch(c, "on").status_code == 200
        assert c.post("/api/jobs/tidy/run", json={"machine": "vm-a"}).status_code == 200
        got = c.get("/api/jobs/tidy/runs?machine=vm-a").json()
    assert vm.asked() == [["job", to, "tidy", "--by", ADDRESS] for to in ("off", "on", "run")]
    assert got["state"] == "ok"
    assert [(x["result"], x["seconds"], x["summary"], x["start"]["epoch"]) for x in got["runs"]] == [
        ("ok", 7, "3 files", 1700000000)]
    said = [x.getMessage() for x in caplog.records if x.getMessage().startswith("peer job ")]
    for method, route in (("POST", "switch"), ("POST", "run"), ("GET", "runs")):
        assert f"peer job {method} /api/jobs/{{job}}/{route} job='tidy' who='{ADDRESS}' outcome='200'" in said, said


def test_a_fed_row_is_listed_and_pressed_while_the_pages_views_are_moving(tmp_path, monkeypatch, certificate):
    with machine(tmp_path / "vm", certificate) as vm:
        feed_from(tmp_path, monkeypatch, certificate, vm_a=vm.url)
        monkeypatch.setenv("SALA_VIEWS_MOVING", "schedules,jobs")      # the page alone: the VM is already built
        with page(tmp_path / "page") as c:
            assert fed(c)["machine"] == "vm-a"
            got = switch(c, "off")
            assert got.status_code == 200, got.text
            got = c.post("/api/jobs/tidy/run", json={"machine": "vm-a"})
            assert got.status_code == 200, got.text
        assert vm.asked() == [["job", to, "tidy", "--by", ADDRESS] for to in ("off", "run")]


def test_a_vm_whose_own_views_are_moving_still_serves_a_peers_press(tmp_path, monkeypatch, certificate):
    monkeypatch.setenv("SALA_VIEWS_MOVING", "schedules,jobs")
    with machine(tmp_path / "vm", certificate) as vm:
        assert call(vm, "GET", "/api/jobs", OWNER).json()["jobs"] == [], "its own page lists nothing"
        (vm.state / "job-runs").mkdir(parents=True)
        (vm.state / "job-runs" / "tidy.jsonl").write_text('{"start": 1700000000, "result": "ok"}\n')
        for path, body in ((SWITCH, OFF), (RUN, {})):
            r = call(vm, "POST", path, body=body)
            assert r.status_code == 200, (path, r.text)
        r = call(vm, "GET", RUNS)
        assert (r.status_code, [x["result"] for x in r.json()["runs"]]) == (200, ["ok"]), r.text
        assert vm.asked() == [["job", to, "tidy", "--by", ADDRESS] for to in ("off", "run")]


def test_the_feed_says_which_rows_take_a_press(tmp_path, monkeypatch, certificate):
    def takes(vm):
        r = httpx2.get(vm.url + "/api/cards", headers=KEY, verify=False)
        assert r.status_code == 200
        return {x["name"] for x in r.json()["cards"]["jobs"]["rows"] if x.get("takes")}

    with machine(tmp_path / "vm", certificate) as vm:
        assert takes(vm) == {"tidy", "nightly-backup-x"}      # not the system unit, which this machine can not switch
        monkeypatch.delenv("SALA_PEER_JOBS")
        assert takes(vm) == set()
        monkeypatch.setenv("SALA_PEER_JOBS", "on")
        monkeypatch.delenv("SALA_PEER_OWNER_EMAILS")
        monkeypatch.delenv("SALA_OWNER_EMAILS")
        assert takes(vm) == set(), "no address may press there, so no button is offered"


def test_a_vm_without_the_setting_gets_no_button_and_no_call(one, monkeypatch):
    vm, c = one
    monkeypatch.delenv("SALA_PEER_JOBS")
    r = fed(c)
    assert (r["switchable"], r["readonly"], r["copies"][0].get("say")) == (False, True, True)
    got = switch(c, "off")
    assert (got.status_code, got.json()["code"]) == (409, "readonly")
    assert c.get("/api/jobs/tidy/runs?machine=vm-a").json()["state"] == "off"
    assert vm.asked() == []


def test_an_older_vm_that_lost_the_routes_answers_that_nothing_changed(one, monkeypatch):
    vm, c = one
    fed(c)
    monkeypatch.setattr(PG, "JOBS", {})      # the release that lists no such route answers its bare 403
    got = switch(c, "off")
    assert (got.status_code, got.json()["code"]) == (502, "refused"), got.text
    assert vm.asked() == []


def test_one_job_on_two_vms_is_one_row_and_each_copy_is_pressed_alone(tmp_path, monkeypatch, certificate):
    with machine(tmp_path / "a", certificate) as a, machine(tmp_path / "b", certificate) as b:
        feed_from(tmp_path, monkeypatch, certificate, vm_a=a.url, vm_b=b.url)
        with page(tmp_path / "page") as c:
            got = until(c, "/api/jobs", lambda d: d["jobs"] and len(row(d)["copies"]) == 2)
            assert [r["name"] for r in got["jobs"]].count("tidy") == 1
            assert [(x["machine"], x["vm"]) for x in row(got)["copies"]] == [("vm-a", True), ("vm-b", True)]
            assert switch(c, "off", on="vm-b").status_code == 200
            assert a.asked() == [] and b.asked() == [["job", "off", "tidy", "--by", ADDRESS]]
            assert [x["state"] for x in row(c.get("/api/jobs").json())["copies"]] == ["on", "off"]
            assert c.post("/api/jobs/tidy/run", json={"machine": "vm-a"}).status_code == 200
            assert a.asked() == [["job", "run", "tidy", "--by", ADDRESS]] and len(b.asked()) == 1


def test_only_the_owner_of_the_page_may_press(tmp_path, monkeypatch, certificate):
    with machine(tmp_path / "vm", certificate) as vm:
        feed_from(tmp_path, monkeypatch, certificate, vm_a=vm.url)
        with page(tmp_path / "page", **{HEADER: OTHER}) as c:
            assert switch(c, "off").status_code == 403
            assert c.get("/api/jobs/tidy/runs?machine=vm-a").status_code == 403
        assert vm.asked() == []


# ── what the VM refuses, each rule by itself ──
SWITCH, RUN, RUNS = "/api/jobs/tidy/switch", "/api/jobs/tidy/run", "/api/jobs/tidy/runs"
OFF = {"state": "off"}


def call(vm, method: str, path: str, headers: dict | None = None, body=OFF, **more):
    headers = ASKS if headers is None else headers
    if method != "GET" and "content" not in more:
        more["json"] = body
    with httpx2.Client(base_url=vm.url, verify=False) as c:
        return c.request(method, path, headers=headers, **more)


THREE = (("GET", RUNS), ("POST", SWITCH), ("POST", RUN))


def without(*names: str) -> dict:
    return {k: v for k, v in ASKS.items() if k not in names}


def test_the_setting_off_is_a_bare_403_whatever_else_is_on(tmp_path, monkeypatch, certificate):
    monkeypatch.delenv("SALA_PEER_JOBS")
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    monkeypatch.setenv("SALA_PEER_CHAT", "on")
    with machine(tmp_path / "vm", certificate) as vm:
        for method, path in THREE:
            r = call(vm, method, path, body={})
            assert (r.status_code, r.content) == (403, b""), path
        assert vm.asked() == []


@pytest.mark.parametrize("case, headers, status", [
    ("no key", without("X-Sala-Peer-Key"), 403),
    ("a wrong key", {**ASKS, "X-Sala-Peer-Key": "wrong"}, 401),
    ("the read-only key", {**ASKS, "X-Sala-Peer-Key": "read-only-key-for-tests"}, 403),
    ("no owner's address", without(VM.USER_HEADER), 403),
    ("another address", {**ASKS, VM.USER_HEADER: OTHER}, 403),
    ("a browser's identity, not the peer's", {**without(VM.USER_HEADER), **OWNER}, 403),
    ("from another machine", {**ASKS, VM.FROM_HEADER: "203.0.113.5"}, 403),
    ("no exchange number", without(VM.VERSION_HEADER), 409),
    ("a number too far off", {**ASKS, VM.VERSION_HEADER: "7"}, 409),
])
def test_who_is_refused(tmp_path, monkeypatch, certificate, case, headers, status):
    (tmp_path / "read.key").write_text("read-only-key-for-tests\n")
    monkeypatch.setenv("SALA_PEER_READ_KEY_FILE", str(tmp_path / "read.key"))
    with machine(tmp_path / "vm", certificate) as vm:
        for method, path in THREE:
            r = call(vm, method, path, headers, body=OFF if path == SWITCH else {})
            assert r.status_code == status, (case, path, r.status_code, r.text)
        assert vm.asked() == []


@pytest.mark.parametrize("method, path, body, status", [
    ("POST", "/api/jobs/absent/switch", OFF, 404),
    ("POST", "/api/jobs/absent/run", {}, 404),
    ("GET", "/api/jobs/absent/runs", None, 404),
    ("GET", "/api/jobs/Upper/runs", None, 404),                 # a timer of this machine whose name is no job name
    ("GET", "/api/jobs/gone/runs", None, 404),                  # a run record left behind, and no such job in the list
    ("POST", "/api/jobs/..%2F..%2Fetc/run", {}, 403),
    ("POST", "/api/jobs/%2E%2E/run", {}, 403),
    ("POST", "/api/jobs/%74idy/switch", OFF, 403),              # an encoded spelling of a job that is there
    ("POST", "/api/jobs/tidy/switch?machine=x", OFF, 403),
    ("GET", "/api/jobs/tidy/runs?fresh=1", None, 403),
    ("GET", "/api/jobs/tidy/switch", None, 403),
    ("GET", "/api/jobs/tidy/run", None, 403),
    ("POST", "/api/jobs/tidy/runs", {}, 403),
    ("PUT", "/api/jobs/tidy/switch", OFF, 403),
    ("DELETE", "/api/jobs/tidy/run", {}, 403),
    ("GET", "/api/jobs", None, 403),
    ("POST", SWITCH, {"state": "off", "machine": "another-machine"}, 409),
    ("POST", RUN, {"machine": "another-machine"}, 409),
    ("POST", SWITCH, {"state": "off", "by": "someone"}, 400),
    ("POST", RUN, {"state": "off"}, 400),
    ("POST", SWITCH, {"state": "run"}, 400),
    ("POST", SWITCH, ["off"], 400),
    ("POST", SWITCH, {"state": "off", "machine": "m" * 2000}, 413),
    ("POST", "/api/jobs/root-owned/switch", OFF, 409),          # a system unit: not this machine's to switch
    ("POST", "/api/jobs/root-owned/run", {}, 409),
    ("POST", "/api/jobs/nightly-backup-x/switch", OFF, 409),    # a safety job with no confirm
])
def test_what_is_refused(tmp_path, certificate, method, path, body, status):
    with machine(tmp_path / "vm", certificate, [*TIMERS, timer("Upper")]) as vm:
        (vm.state / "job-runs").mkdir(parents=True)
        for name in ("Upper", "gone"):
            (vm.state / "job-runs" / f"{name}.jsonl").write_text('{"start": 1700000000, "result": "ok"}\n')
        r =call(vm, method, path, body=body)
        assert r.status_code == status, (path, r.status_code, r.text)
        assert vm.asked() == []


def test_a_body_that_is_not_json_is_refused(tmp_path, certificate):
    with machine(tmp_path / "vm", certificate) as vm:
        r = call(vm, "POST", SWITCH, {**ASKS, "Content-Type": "text/plain"}, content=b'{"state": "off"}')
        assert r.status_code == 415
        r = call(vm, "POST", SWITCH, {**ASKS, "Content-Type": "application/json"}, content=b"{")
        assert r.status_code == 400
        assert vm.asked() == []


def test_the_vm_judges_a_safety_job_by_its_own_list(tmp_path, certificate, caplog):
    with machine(tmp_path / "vm", certificate) as vm:
        path = "/api/jobs/nightly-backup-x/switch"
        with caplog.at_level(logging.INFO, logger="sala_web"):
            r = call(vm, "POST", path)
            assert (r.status_code, r.json()["confirm"]) == (409, "backup")
            assert call(vm, "POST", path, body={"state": "off", "confirm": "yes"}).status_code == 409
            assert call(vm, "POST", path, body={"state": "off", "confirm": True}).status_code == 200
            call(vm, "POST", SWITCH, {**ASKS, VM.USER_HEADER: OTHER})
        assert vm.asked() == [["job", "off", "nightly-backup-x", "--by", ADDRESS]]
    said = "\n".join(x.getMessage() for x in caplog.records)
    assert f"job='nightly-backup-x' who='{ADDRESS}' outcome='409 " in said
    assert f"peer job refused 'POST' '{SWITCH}' by '{OTHER}', answered 403" in said


# ── a VM that does not answer, or answers oddly ──
class Odd:
    """A VM that sends a feed and then answers a press as the test says; `posts` is every press it got."""

    def __init__(self, certificate, job: str = "tidy", takes: bool = True):
        self.posts: list[dict] = []
        self.answer: tuple[int, dict] | None = None      # None: read the press, then hang up
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, status: int, doc: dict) -> None:
                self.send_response(status)
                self.end_headers()
                self.wfile.write(json.dumps(doc).encode())

            def do_GET(self):
                row = {"name": job, "machine": "box-a", "state": "on", **({"takes": True} if takes else {})}
                self.send(200, {"schema": 1, "cards": {"jobs": {"at": time.time(), "rows": [row]}}})

            def do_POST(self):
                outer.posts.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                if outer.answer is None:
                    self.close_connection = True
                else:
                    self.send(*outer.answer)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        tls = SSLContext(PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(*certificate)
        self.srv.socket = tls.wrap_socket(self.srv.socket, server_side=True)
        self.url = f"https://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


@pytest.fixture
def odd(tmp_path, monkeypatch, certificate):
    server = Odd(certificate)
    try:
        feed_from(tmp_path, monkeypatch, certificate, vm_a=server.url)
        with page(tmp_path / "page") as c:
            fed_row = until(c, "/api/jobs", lambda d: d["jobs"])
            assert row(fed_row)["machine"] == "box-a"
            yield server, c
    finally:
        server.srv.shutdown()
        server.srv.server_close()


def test_a_press_lost_on_the_way_is_sent_once_and_said_to_be_unknown(odd):
    server, c = odd
    r = switch(c, "off", on="box-a")
    assert (r.status_code, r.json()["code"]) == (502, "unreachable")
    assert "may or may not" in r.json()["error"]
    assert server.posts == [{"machine": "box-a", "state": "off"}]
    assert row(c.get("/api/jobs").json())["state"] == "on", "nothing is drawn as done"


@pytest.mark.parametrize("answer, status, key, value", [
    ((500, {}), 502, "code", "unreachable"),
    ((200, {"ok": False}), 502, "code", "unreachable"),
    ((409, {"error": "a safety job", "confirm": "fencing"}), 409, "confirm", "fencing"),
    ((409, {"error": "a safety job", "confirm": "<b>"}), 409, "error", "a safety job"),
])
def test_what_an_answer_becomes(odd, answer, status, key, value):
    server, c = odd
    server.answer = answer
    r = switch(c, "off", on="box-a")
    assert (r.status_code, r.json()[key]) == (status, value), r.text
    assert answer[1].get("confirm") != "<b>" or "confirm" not in r.json()


def test_a_vm_down_before_the_press_and_back_again(tmp_path, monkeypatch, certificate):
    monkeypatch.setattr(CFD, "TTL", 0.0)
    m = Machine(tmp_path / "vm", TIMERS)
    with serving(m.app, certificate) as url:
        feed_from(tmp_path, monkeypatch, certificate, vm_a=url)
        with page(tmp_path / "page") as c:
            assert fed(c)["stale"] is False
            m.app.state.shutting_down.set()
            (tmp_path / "peers.json").write_text((tmp_path / "peers.json").read_text().replace(url, "https://127.0.0.1:1"))
            got = until(c, "/api/jobs", lambda d: d["jobs"] and row(d)["stale"])
            vm_a = next(x for x in got["machines"] if x["machine"] == "vm-a")
            assert (vm_a["state"], vm_a["kept"], vm_a["fed"]["old"]) == ("unreachable", True, True)
            r = switch(c, "off")
            assert (r.status_code, r.json()["code"]) == (502, "unreachable")
            assert m.asked() == []
            peers = tmp_path / "peers.json"
            peers.write_text(peers.read_text().replace("https://127.0.0.1:1", url))
            back = until(c, "/api/jobs", lambda d: d["jobs"] and not row(d)["stale"])
            assert next(x for x in back["machines"] if x["machine"] == "vm-a")["fed"]["old"] is False


def unforward(tmp_path: Path, url: str) -> None:
    """The peers file as if the VM's address were no forwarded port of this machine."""
    peers = tmp_path / "peers.json"
    peers.write_text(peers.read_text().replace(url, "https://192.0.2.1:1"))


def test_a_press_on_a_peer_that_is_no_forwarded_port_sends_nothing_and_says_so(tmp_path, monkeypatch, certificate):
    with machine(tmp_path / "vm", certificate) as vm:
        feed_from(tmp_path, monkeypatch, certificate, vm_a=vm.url)
        with page(tmp_path / "page") as c:
            assert fed(c)["switchable"] is True
            unforward(tmp_path, vm.url)   # after the page was read, so it still has a button to press
            r = switch(c, "off")
            assert (r.status_code, r.json()["code"]) == (502, "unsent"), r.text
            assert "cannot be reached from this page: nothing was changed" in r.json()["error"]
            assert vm.asked() == []


def test_a_row_of_a_peer_that_is_no_forwarded_port_has_no_button(tmp_path, monkeypatch, certificate):
    with machine(tmp_path / "vm", certificate) as vm:
        feed_from(tmp_path, monkeypatch, certificate, vm_a=vm.url)
        with page(tmp_path / "page") as c:
            fed(c)
            unforward(tmp_path, vm.url)
            got = fed(c)
            assert (got["switchable"], got["readonly"]) == (False, True)
            assert [(x.get("say"), x.get("vm")) for x in got["copies"]] == [(True, None)]


def test_an_old_reading_is_not_drawn_as_now(tmp_path, monkeypatch, certificate):
    monkeypatch.setattr(CFD, "TTL", 0.0)
    past = [timer("tidy", next={"epoch": int(time.time()) - 60})]
    with machine(tmp_path / "vm", certificate) as vm:
        vm.read(past, (time.time() - CFD.JOBS_OLD - 60) * 1000)
        feed_from(tmp_path, monkeypatch, certificate, vm_a=vm.url)
        with page(tmp_path / "page") as c:
            old = fed(c)
            assert (old["stale"], old["next"]) == (True, None)
            vm.read(TIMERS)
            now = until(c, "/api/jobs", lambda d: d["jobs"] and not row(d)["stale"])
            assert row(now)["next"]["epoch"] > time.time()


def test_a_vm_with_no_reading_has_no_rows(tmp_path, monkeypatch, certificate):
    with machine(tmp_path / "vm", certificate) as vm:
        hold(vm.app.state.schedules._swr, {"pending": True})
        feed_from(tmp_path, monkeypatch, certificate, vm_a=vm.url)
        with page(tmp_path / "page") as c:
            got = until(c, "/api/jobs", lambda d: not d.get("refreshing"))
            assert got["jobs"] == []
            assert [x["fed"] for x in got["machines"] if x["machine"] == "vm-a"] == [{"none": True}]


def test_a_row_the_list_can_not_hold_is_counted(tmp_path, monkeypatch, certificate):
    with machine(tmp_path / "vm", certificate, [*TIMERS, timer("Upper"), timer("unit@one")]) as vm:
        feed_from(tmp_path, monkeypatch, certificate, vm_a=vm.url)
        with page(tmp_path / "page") as c:
            got = until(c, "/api/jobs", lambda d: d["jobs"])
            assert "Upper" not in {r["name"] for r in got["jobs"]}
            about = next(x["fed"] for x in got["machines"] if x["machine"] == "vm-a")
            assert about["left"] == 2
