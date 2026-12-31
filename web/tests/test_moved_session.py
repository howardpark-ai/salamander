"""A session moved from this machine into a VM: the sleeping copy kept here gives way to the VM's row of the same id,
and only for a name this machine has released to that VM (the never-start list and the peer's own "released" list).
All values are invented.

The VM is a stand-in HTTPS server with a small memory of its chat; this machine's pane is a made-up screen
(helpers_outbox_send.py).
"""
from __future__ import annotations

import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ssl import PROTOCOL_TLS_SERVER, SSLContext

import pytest

from helpers_outbox_send import NAME, SID, env, until  # noqa: F401  (the fixture)
from sala_web import routes_reads as RR
from sala_web import shelllink as SL
from sala_web import vmhosts as VM
from test_peers import ADDRESS, HEADER, PEER_KEY, certificate, clean  # noqa: F401  (fixtures)

AGENT = "abcdef01-2222-3333-4444-555555555555"
EARLIER = "said before the move"
FAR_PID = 4321
OLDER = "cafebabe-0002"       # a conversation the agent had before
OTHER = "cafebabe-0003"       # another session's conversation


def message(role: str, text: str) -> dict:
    return {"role": role, "ts": "2026-11-26T01:00:00Z", "blocks": [{"kind": "text", "text": text}]}


class Machine:
    """One VM: the session it runs (none once retired), its chat, and every line it was sent."""

    def __init__(self, certificate):
        self.row: dict | None = {"pid": FAR_PID, "sessionId": SID, "name": NAME, "status": "idle"}
        self.chat = [message("user", EARLIER)]
        self.sent: list[dict] = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, doc):
                raw = json.dumps(doc).encode()
                self.send_response(200)
                self.send_header(VM.VERSION_HEADER, VM.VERSION)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                path = self.path.split("?")[0]
                if path == "/api/sessions":
                    self.reply({"groups": [{"sessions": [outer.row] if outer.row else []}]})
                elif path == f"/api/s/{FAR_PID}/transcript":
                    self.reply({"session": {"sessionId": SID}, "messages": outer.chat})
                else:
                    self.reply({})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.sent.append(body)
                outer.chat += [message("user", body["text"]), message("assistant", f"answer to {body['text']}")]
                self.reply({"ok": True})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        context = SSLContext(PROTOCOL_TLS_SERVER)
        context.load_cert_chain(*certificate)
        self.srv.socket = context.wrap_socket(self.srv.socket, server_side=True)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"https://127.0.0.1:{self.srv.server_address[1]}"

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def isolated(tmp_path, monkeypatch, clean):
    """Set before `env` builds its settings: this machine's sala state, markers and lists are all the test's own."""
    monkeypatch.setenv("SALA_WEB_SALA_STATE", str(tmp_path / "sala"))
    monkeypatch.setenv("SALA_SLEEP_DIR", str(tmp_path / "sleeping"))
    monkeypatch.setenv("SALA_SIDECAR", str(tmp_path / "pane-map.tsv"))
    monkeypatch.setenv("SALA_NEVER_START_FILE", str(tmp_path / "never-start"))
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-a,vm-b")
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    monkeypatch.setattr(SL, "has_sala", lambda cmd: True)   # this machine has sessions of its own
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)


@pytest.fixture
def front(tmp_path, monkeypatch, certificate, isolated, env):
    """This machine after NAME moved away: asleep here, listed as never started, released to vm-a, live in vm-a."""
    env.client.headers[HEADER] = ADDRESS
    env.never = tmp_path / "never-start"
    env.never.write_text(f"{NAME}\n")
    env.pane_map = tmp_path / "pane-map.tsv"
    env.pane_map.write_text(f"{NAME}\t{SID}\t{NAME}\t/tmp\n")
    (tmp_path / "sala").mkdir(exist_ok=True)
    (tmp_path / "sala" / "sessions.json").write_text(json.dumps(
        {"sessions": {AGENT: {"id": AGENT, "name": NAME, "state": "live", "transcripts": [{"id": SID}]}}}))
    env.marker = tmp_path / "sleeping" / SID
    env.marker.parent.mkdir()
    (tmp_path / "peer.key").write_text(PEER_KEY + "\n")
    machines: dict[str, Machine] = {}

    def vms(**released):
        """The peers file: one VM a keyword, `vm_a=[names]`; None leaves its "released" key out."""
        peers = []
        for key, names in released.items():
            label = key.replace("_", "-")
            m = machines.get(label) or machines.setdefault(label, Machine(certificate))
            peers.append({"name": label, "url": m.url, "key_file": str(tmp_path / "peer.key"),
                          "cert_file": str(certificate[0]), **({} if names is None else {"released": names})})
        (tmp_path / "peers.json").write_text(json.dumps({"peers": peers}))
        monkeypatch.setenv("SALA_PEERS_FILE", str(tmp_path / "peers.json"))

    def sleep_here():
        env.row.unlink(missing_ok=True)
        env.marker.write_text(f"2026-11-26T01:00:00Z {NAME}\n")

    def get(path: str) -> dict:
        env.client.get("/api/peers")    # each VM's list is read once first: the session list never waits for one
        return env.client.get(path).json()

    def listed() -> list[tuple[str | None, bool]]:
        """(host, asleep) of every row of the session list that has NAME's conversation."""
        groups = get("/api/sessions")["groups"]
        return [(s.get("host"), "sleeping" in s) for g in groups for s in g["sessions"] if s["sessionId"] == SID]

    def overview() -> list[str | None]:
        rows = get("/api/overview")["sessions"]
        return [s.get("host") for s in rows if s["sessionId"] == SID]

    def resolved(ref: str) -> str | None:
        return get(f"/api/resolve/{ref}").get("name")

    env.vms, env.machines, env.sleep_here = vms, machines, sleep_here
    env.listed, env.overview, env.resolved = listed, overview, resolved
    vms(vm_a=[NAME])
    sleep_here()
    env.tr_file = env.claude / "projects" / "-tmp" / f"{SID}.jsonl"
    try:
        yield env
    finally:
        for m in machines.values():
            m.close()


def texts(response) -> list[str]:
    assert response.status_code == 200, response.text
    return [b["text"] for m in response.json()["messages"] for b in m["blocks"]]


def local_line(env, role: str, text: str) -> None:
    env.tr_file.parent.mkdir(parents=True, exist_ok=True)
    with env.tr_file.open("a") as f:
        f.write(json.dumps({"type": role, "timestamp": "2026-11-26T02:00:00Z", "sessionId": SID,
                            "message": {"role": role, "content": text if role == "user"
                                        else [{"type": "text", "text": text}]}}) + "\n")


def test_a_moved_session_opens_and_takes_one_line(front):
    assert front.listed() == [("vm-a", False)]
    assert front.overview() == ["vm-a"]
    assert front.resolved(NAME) == front.resolved(AGENT) == f"{NAME}@vm-a"
    chat = f"/api/s/{FAR_PID}/transcript?host=vm-a"
    assert texts(front.client.get(chat)) == [EARLIER]
    r = front.client.post(f"/api/s/{FAR_PID}/send?host=vm-a", json={"text": "one line"})
    assert r.status_code == 200 and r.json()["ok"] is True, r.text
    assert front.machines["vm-a"].sent == [{"text": "one line", "sessionId": SID}]
    assert texts(front.client.get(chat)) == [EARLIER, "one line", "answer to one line"]
    assert front.pane.submitted == []


def test_after_the_way_back_the_local_copy_wins_again(front):
    local_line(front, "user", EARLIER)
    assert front.listed() == [("vm-a", False)]
    front.never.write_text("")          # contrib/member/never-start.sh remove, while the VM still answers with its row
    assert front.listed() == [(None, True)]
    assert front.overview() == [None]
    assert front.resolved(NAME) == front.resolved(AGENT) == NAME
    assert texts(front.client.get(f"/api/sleeping/{NAME}/transcript")) == [EARLIER]
    front.machines["vm-a"].row = None
    front.marker.unlink()
    front.register()                    # woken here
    assert front.listed() == [(None, False)]
    assert front.post("back again").status_code == 200
    assert until(lambda: front.pane.submitted == ["back again"])
    local_line(front, "user", "back again")
    local_line(front, "assistant", "answer to back again")
    time.sleep(0.4)                     # several passes of the sender: none types it again
    assert texts(front.client.get(f"/api/s/{front.pid}/transcript")) == [EARLIER, "back again", "answer to back again"]
    assert front.pane.submitted == ["back again"] and front.machines["vm-a"].sent == []


def test_the_sleeping_copy_need_not_be_here(front):
    front.marker.unlink()
    assert front.listed() == [("vm-a", False)]
    assert front.resolved(NAME) == front.resolved(AGENT) == f"{NAME}@vm-a"
    assert texts(front.client.get(f"/api/s/{FAR_PID}/transcript?host=vm-a")) == [EARLIER]


def test_setting_the_sleeping_copy_aside_keeps_the_vm_s_row(front):
    assert front.listed() == [("vm-a", False)]
    front.marker.unlink()
    assert front.listed() == [("vm-a", False)]


def test_without_a_release_the_old_address_does_not_lead_to_the_vm(front):
    front.vms(vm_a=None)
    front.marker.unlink()
    assert front.resolved(NAME) == front.resolved(AGENT) == NAME


def test_a_name_on_the_list_in_other_capitals_is_released(front):
    front.never.write_text(f"# moved\n{NAME.upper()}\n")
    assert front.listed() == [("vm-a", False)]


def kept_here(front, caplog, awake: bool = False) -> None:
    caplog.set_level(logging.WARNING, "sala_web.peers")
    assert front.listed() == [(None, not awake)]
    assert front.overview() == [None]
    assert front.resolved(NAME) == NAME
    assert "dropped 1 rows with another machine's id" in caplog.text
    assert PEER_KEY not in caplog.text and EARLIER not in caplog.text


def test_a_vm_never_takes_the_place_of_a_session_awake_here(front, caplog):
    front.marker.unlink()
    front.register()
    kept_here(front, caplog, awake=True)


def test_a_session_woken_here_is_no_longer_the_vm_s_at_once(front):
    assert front.listed() == [("vm-a", False)]
    front.register()
    assert front.listed() == [(None, False)]


@pytest.mark.parametrize("released", [None, [], ["someone-else"], NAME, [NAME, 7]])
def test_a_name_not_released_to_that_vm_stays_here(front, caplog, released):
    front.vms(vm_a=released)
    kept_here(front, caplog)


def test_a_name_released_but_not_on_the_never_start_list_stays_here(front, caplog):
    front.never.write_text("someone-else\n")
    kept_here(front, caplog)


@pytest.mark.parametrize("how", ["missing", "a folder", "unset"])
def test_an_unreadable_never_start_list_releases_nothing(front, caplog, monkeypatch, how):
    front.never.unlink()
    if how == "a folder":
        front.never.mkdir()
    if how == "unset":
        monkeypatch.delenv("SALA_NEVER_START_FILE")
    kept_here(front, caplog)


def test_a_name_released_to_two_vms_goes_to_neither(front, caplog):
    front.vms(vm_a=[NAME], vm_b=[NAME.upper()])
    kept_here(front, caplog)


def test_of_two_vms_with_the_id_only_the_one_it_was_released_to_shows_it(front, caplog):
    front.vms(vm_a=[NAME], vm_b=["someone-else"])
    caplog.set_level(logging.WARNING, "sala_web.peers")
    assert front.listed() == [("vm-a", False)]
    assert "peer=vm-b dropped 1 rows with another machine's id" in caplog.text
    assert PEER_KEY not in caplog.text


def test_a_row_read_while_the_copy_was_aside_never_hides_it_once_back(front):
    front.vms(vm_a=None)
    front.never.write_text("")
    front.marker.unlink()
    assert front.listed() == [("vm-a", False)]
    front.sleep_here()                  # the copy is back; the VM's list is not read again here
    assert front.listed() == [(None, True)]
    assert front.overview() == [None]
    assert front.resolved(NAME) == front.resolved(AGENT) == NAME


def test_an_agent_awake_here_is_not_led_to_its_older_conversation_in_a_vm(front):
    (front.settings.sala_state_dir / "sessions.json").write_text(json.dumps({"sessions": {AGENT: {
        "id": AGENT, "name": NAME, "state": "live", "transcripts": [{"id": OLDER}, {"id": SID}]}}}))
    front.vms(vm_a=[NAME])
    front.machines["vm-a"].row["sessionId"] = OLDER
    front.marker.unlink()
    front.register()
    assert front.resolved(NAME) == front.resolved(AGENT) == NAME


def test_an_old_address_never_leads_to_another_conversation_of_that_vm(front):
    front.machines["vm-a"].row.update(sessionId=OTHER, name="other")
    front.marker.unlink()
    assert front.resolved(NAME) == front.resolved(AGENT) == NAME


def test_a_vm_never_claims_the_id_of_an_agent_awake_here(front, caplog):
    """The released sleeping copy is filed under an id that is also a running agent's own."""
    (front.settings.sala_state_dir / "sessions.json").write_text(json.dumps({"sessions": {SID: {
        "id": SID, "name": "other", "state": "live", "transcripts": [{"id": OTHER}]}}}))
    front.register(name="other")
    row = json.loads(front.row.read_text())
    front.row.write_text(json.dumps({**row, "sessionId": OTHER}))
    caplog.set_level(logging.WARNING, "sala_web.peers")
    front.client.get("/api/peers")
    rows = [s for g in front.client.get("/api/sessions").json()["groups"] for s in g["sessions"]]
    assert [s for s in rows if s.get("host")] == []
    assert "dropped 1 rows with another machine's id" in caplog.text


def test_a_row_read_before_a_wake_is_left_out_of_the_list():
    """The page's stream merges VM rows it read a few seconds earlier into a newer list of this machine's."""
    here = {"sessionId": SID, "name": NAME}
    far = {"sessionId": SID, "name": NAME, "host": "vm-a"}
    group = {"sessions": [here]}
    listed = RR.with_remote({"scopes": [{"groups": [group]}], "groups": [group]}, [far], {})
    assert [s for g in listed["groups"] for s in g["sessions"]] == [here]
    assert RR.with_remote_overview({"sessions": [here]}, [far])["sessions"] == [here]


def test_a_release_holds_while_the_chat_lives_in_another_vm(front, monkeypatch):
    front.vms(vm_a=[NAME], vm_b=[])
    monkeypatch.setenv("SALA_CHAT_SESSION", "someone-else")
    monkeypatch.setenv("SALA_CHAT_HOST", "vm-b")
    assert front.listed() == [("vm-a", False)]
    assert front.resolved(NAME) == front.resolved(AGENT) == f"{NAME}@vm-a"


@pytest.mark.parametrize("released", [None, [NAME]])
def test_the_chat_session_in_its_vm_gives_one_row_and_its_old_address(front, monkeypatch, released):
    front.vms(vm_a=released)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_CHAT_HOST", "vm-a")
    assert front.listed() == [("vm-a", False)]
    assert front.overview() == ["vm-a"]
    assert front.resolved(NAME) == front.resolved(AGENT) == f"{NAME}@vm-a"


def test_a_released_session_with_a_new_conversation_there_keeps_its_old_address(front):
    front.machines["vm-a"].row["sessionId"] = OTHER
    assert front.resolved(NAME) == front.resolved(AGENT) == f"{NAME}@vm-a"
