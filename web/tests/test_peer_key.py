"""The peer key (peer_guard.py): another machine reads the session list and chats, and nothing else. All values are
invented."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from pathlib import Path

import pytest
from starlette.datastructures import Headers
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from sala_web import owner as OW
from sala_web import peer_guard as PG
from sala_web import sessions as S
from sala_web import tmuxio as T
from sala_web import transcript as TR
from sala_web import vmhosts as VM
from sala_web.app import create_app
from sala_web.config import Settings

OWNER = "user@example.test"
IDENT = "X-Test-Identity"
RELAY = "fake-relay-key-for-tests"
PEER = "fake-peer-key-for-tests"
SID = "11111111-2222-3333-4444-555555555555"
CWD = "/srv/demo/work"
HEAD = {"X-Sala-Peer-Key": PEER}
# a chat is read for the owner's account alone, at the same version
CHAT_HEAD = {**HEAD, VM.USER_HEADER: OWNER, VM.VERSION_HEADER: VM.VERSION, VM.FROM_HEADER: "127.0.0.1"}


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in (
        "SALA_OWNER_EMAILS",
        "SALA_OWNER_IDENTITY_HEADER",
        "SALA_REQUIRE_SIGNIN",
        "SALA_TRUSTED_PROXY_KEY_FILE",
        "SALA_PEER_KEY_FILE",
        "SALA_PEER_KEY_FILE_2",
        "SALA_PEER_READ_KEY_FILE",
        "SALA_PEER_SEND",
        "SALA_PEER_CHAT",
        "SALA_PEER_LOCAL_ONLY",
    ):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state-home"))
    monkeypatch.setenv("SALA_CHAT_SESSION", "ada")
    monkeypatch.setattr(S, "live_tmux_names", lambda: {})  # never the default tmux server
    OW._key_cache.clear()
    OW._key_warned.clear()
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    pid = os.getpid()
    (claude / "sessions" / f"{pid}.json").write_text(
        json.dumps(
            {
                "pid": pid,
                "sessionId": SID,
                "name": "ada",
                "cwd": CWD,
                "status": "idle",
                "tmux": "x:@0.%0",
                "procStart": S.proc_start(pid),
            }
        )
    )
    proj = claude / "projects" / TR.project_slug(CWD)
    proj.mkdir(parents=True)
    (proj / f"{SID}.jsonl").write_text(
        json.dumps(
            {
                "type": "user",
                "uuid": "u1",
                "timestamp": "2026-01-01T00:00:00Z",
                "message": {"role": "user", "content": "invented words"},
            }
        )
        + "\n"
    )
    settings = Settings(
        socket=tmp_path / "s.sock",
        state_dir=tmp_path / "state",
        claude_dir=claude,
        sala_state_dir=tmp_path / "sala",
        tmux_socket_name="salaweb-pytest-unused",
        roles_cmd=["false"],
    )
    relay, peer = tmp_path / "relay-key", tmp_path / "peer-key"
    relay.write_text(RELAY + "\n")
    peer.write_text(PEER + "\n")
    # the member VM's settings: an owner list, the relay's key and the sign-in guard, and the peer key beside them
    for k, v in {
        "SALA_OWNER_EMAILS": OWNER,
        "SALA_OWNER_IDENTITY_HEADER": IDENT,
        "SALA_TRUSTED_PROXY_KEY_FILE": str(relay),
        "SALA_REQUIRE_SIGNIN": "1",
        "SALA_PEER_KEY_FILE": str(peer),
    }.items():
        monkeypatch.setenv(k, v)
    app = create_app(settings)
    app.state.shutting_down.set()
    return {
        "app": app,
        "client": TestClient(app, follow_redirects=False, base_url="https://testserver"),
        "mp": monkeypatch,
        "peer": peer,
        "tmp": tmp_path,
        "pid": pid,
    }


def concrete(path: str) -> str:
    return re.sub(r"\{\w+(:\w+)?\}", lambda m: {":int": "1", ":path": "a/b"}.get(m.group(1), "x"), path)


def every_request(app):
    """(method, the route's path, a concrete path) for every route the app has, plus the writing methods on every one of
    them."""
    for route in app.routes:
        path = concrete(route.path) + ("/a.js" if route.path == "/static" else "")
        for method in sorted(
            set(getattr(route, "methods", None) or {"GET"}) | {"POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
        ):
            yield method, route.path, path


def reads(env):
    return ["/api/sessions", f"/api/s/{env['pid']}/transcript", "/api/chat/thread"]


def test_the_list_names_routes_the_app_has_and_reads_only(env):
    served = {r.path for r in env["app"].routes}
    assert {path for _, path in PG.ALLOWED} <= served
    assert {method for method, _ in PG.ALLOWED} == {"GET"}


def test_the_key_alone_reads_no_conversation(env, monkeypatch):
    monkeypatch.setenv("SALA_PEER_CHAT", "on")
    monkeypatch.setenv("SALA_PEER_OWNER_EMAILS", OWNER)
    assert env["client"].get(f"/api/s/{env['pid']}/transcript", headers=HEAD).status_code == 403


def test_the_session_list_and_chats_are_read(env, monkeypatch):
    monkeypatch.setenv("SALA_PEER_OWNER_EMAILS", OWNER)
    c = env["client"]
    rows = [
        r for sc in c.get("/api/sessions", headers=HEAD).json()["scopes"] for g in sc["groups"] for r in g["sessions"]
    ]
    assert [(r["name"], r["status"]) for r in rows] == [("ada", "idle")]
    assert "invented words" in c.get(f"/api/s/{env['pid']}/transcript", headers=CHAT_HEAD).text
    assert c.get("/api/chat/thread", headers=HEAD).json()["session"] == "ada"
    r = c.get("/api/sleeping/nobody/transcript", headers=CHAT_HEAD)
    assert (r.status_code, "sleeping session" in r.text) == (404, True)


def test_every_other_route_and_method_is_refused(env):
    asked = [(m, p) for m, route, p in every_request(env["app"]) if (m, route) not in PG.ALLOWED]
    assert len(asked) > 500
    wrong = [
        (m, p, r.status_code)
        for m, p in asked
        if (r := env["client"].request(m, p, headers=HEAD)).status_code != 403 or r.content
    ]
    assert wrong == []


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/tty/"),
        ("GET", "/tty/ws"),
        ("GET", "/api/tty-auth"),
        ("GET", "/terminal"),
        ("POST", "/api/shell/open"),
        ("POST", "/api/shell/keys"),
        ("GET", "/api/shell/keylog"),
        ("POST", "/api/spawn"),
        ("POST", "/api/wake"),
        ("POST", "/api/upload"),
        ("GET", "/api/prefs"),
        ("PUT", "/api/prefs"),
        ("POST", "/api/s/1/send"),
        ("POST", "/api/s/1/send-now"),
        ("POST", "/api/s/1/stop"),
        ("POST", "/api/s/1/dialog"),
        ("POST", "/api/outbox/ada"),
        ("POST", "/api/read"),
        ("POST", "/api/chat/open"),
        ("POST", "/api/chat/rendered"),
        ("GET", "/api/s/1/stream"),
        ("GET", "/api/stream"),
        ("GET", "/api/search"),
        ("GET", "/api/sessions/"),
        ("GET", "/api/sessions/../shell/keylog"),
        ("GET", "/api/account"),
        ("GET", "/static/app.js"),
    ],
)
def test_named_ways_in_are_refused_even_with_the_owner_s_credentials_beside_the_key(env, method, path):
    both = {**HEAD, IDENT: OWNER, "X-Stackshot-Proxy-Key": RELAY, "Content-Type": "application/json"}
    assert env["client"].request(method, path, headers=both).status_code == 403


def test_every_websocket_is_refused(env):
    for path in sorted({p for _, _, p in every_request(env["app"])} | {"/tty/ws"}):
        with pytest.raises(WebSocketDisconnect) as stopped:
            with env["client"].websocket_connect(path, headers=HEAD):
                pass
        assert stopped.value.code == PG.WS_POLICY_CLOSE, path


def refused_401(env, headers=HEAD):
    got = [env["client"].get(p, headers=headers) for p in reads(env)]
    return all(r.status_code == 401 and not r.content for r in got)


def test_no_setting_refuses(env):
    env["mp"].delenv("SALA_PEER_KEY_FILE")
    assert refused_401(env)


@pytest.mark.parametrize("content", ["", " \n", "another-key\n"])
def test_an_empty_or_other_key_file_refuses(env, content):
    env["peer"].write_text(content)
    assert refused_401(env)


def test_a_missing_key_file_refuses(env):
    env["peer"].unlink()
    assert refused_401(env)


def test_emptying_the_file_switches_it_off_live(env):
    assert env["client"].get("/api/sessions", headers=HEAD).status_code == 200
    env["peer"].write_text("")
    st = env["peer"].stat()
    os.utime(
        env["peer"], ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000)
    )  # a coarse clock can give both writes one time
    assert refused_401(env)


@pytest.mark.parametrize(
    "sent",
    [{"X-Sala-Peer-Key": ""}, {"X-Sala-Peer-Key": "wrong"}, [("X-Sala-Peer-Key", PEER), ("X-Sala-Peer-Key", PEER)]],
    ids=["empty", "wrong", "twice"],
)
def test_a_bad_header_is_refused_and_the_owner_s_credentials_do_not_rescue_it(env, sent):
    owner = [(IDENT, OWNER), ("X-Stackshot-Proxy-Key", RELAY)]
    assert refused_401(env, owner + list(sent.items() if isinstance(sent, dict) else sent))


def test_the_relay_s_key_as_the_peer_key_is_refused(env):
    env["peer"].write_text(RELAY + "\n")
    assert refused_401(env, {"X-Sala-Peer-Key": RELAY})


def test_the_peer_secret_is_not_the_relay_s(env):
    r = env["client"].get("/api/sessions", headers={IDENT: OWNER, "X-Stackshot-Proxy-Key": PEER})
    assert r.status_code in (401, 403)


def test_without_the_header_the_owner_is_answered_as_before(env):
    assert env["client"].get("/api/tty-auth", headers={IDENT: OWNER, "X-Stackshot-Proxy-Key": RELAY}).status_code == 204
    assert env["client"].get("/api/sessions").status_code == 401


def test_a_peer_s_reads_write_nothing(env, monkeypatch):
    monkeypatch.setenv("SALA_PEER_OWNER_EMAILS", OWNER)
    def files():
        return {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in env["tmp"].rglob("*")
            if p.is_file() and p.suffix != ".lock"
        }

    before = files()
    for path in reads(env):
        assert env["client"].get(path, headers=CHAT_HEAD).status_code == 200
    assert files() == before


def test_the_refusal_log_holds_no_key(env, caplog):
    env["client"].get("/api/shell/keylog?k=1", headers=HEAD)
    env["client"].get("/api/sessions", headers={"X-Sala-Peer-Key": "wrong-secret"})
    assert "peer refused" in caplog.text
    assert PEER not in caplog.text and "wrong-secret" not in caplog.text


def test_send_on_without_chat_is_as_before(env, monkeypatch):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    r = env["client"].get(f"/api/s/{env['pid']}/transcript", headers={**HEAD, VM.VERSION_HEADER: "another"})
    assert r.status_code == 200 and VM.VERSION_HEADER not in r.headers
    assert env["client"].get(f"/api/s/{env['pid']}/stream", headers=CHAT_HEAD).status_code == 403
    r = env["client"].post(f"/api/s/{env['pid']}/send", headers=HEAD,
                           json={"text": "a", "sessionId": SID, "uploads": []})
    assert r.json()["error"] == "send takes text and sessionId"


# --- the key that only reads ------------------------------------------------------------------------------------------

READ = "fake-read-only-key-for-tests"
READS = {"X-Sala-Peer-Key": READ}
# every header a caller could add in the hope of more: the owner's identity and the relay's key, an owner's address, the
# exchange number and a loopback source
LOUD = {**READS, IDENT: OWNER, "X-Stackshot-Proxy-Key": RELAY, VM.USER_HEADER: OWNER, VM.VERSION_HEADER: VM.VERSION,
        VM.FROM_HEADER: "127.0.0.1", "Content-Type": "application/json"}
NAPPING = "99999999-2222-3333-4444-555555555555"


@pytest.fixture
def switches_on(env, monkeypatch):
    """Both widening switches on, and no tmux at all: every command the server would give it is kept instead."""
    ran = []

    async def tmux(settings, *args, **kw):
        ran.append(args)
        raise T.TmuxError("no tmux in this test")

    monkeypatch.setattr(T, "run_tmux", tmux)
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    monkeypatch.setenv("SALA_PEER_CHAT", "on")
    monkeypatch.setenv("SALA_PEER_OWNER_EMAILS", OWNER)
    return ran


@pytest.fixture
def reader(env, switches_on):
    """A machine with the read-only key beside the other one, both switches on."""
    path = env["tmp"] / "read-key"
    path.write_text(READ + "\n")
    env["mp"].setenv("SALA_PEER_READ_KEY_FILE", str(path))
    return {**env, "read": path, "tmux": switches_on}


def transcript_file(env) -> Path:
    return env["tmp"] / "claude" / "projects" / TR.project_slug(CWD) / f"{SID}.jsonl"


def record(env, *lines: dict) -> None:
    with transcript_file(env).open("a") as f:
        f.write("".join(json.dumps(x) + "\n" for x in lines))


def mode_line(mode, **over) -> dict:
    return {"type": "permission-mode", "permissionMode": mode, "sessionId": SID, **over}


def sleeper(env) -> None:
    settings = env["app"].state.settings
    settings.sleep_dir.mkdir(parents=True)
    (settings.sleep_dir / NAPPING).write_text("2026-01-01T00:00:00Z nap\n")
    settings.pane_map.parent.mkdir(parents=True, exist_ok=True)
    settings.pane_map.write_text(f"x\t{NAPPING}\tnap\t{CWD}\n")
    (transcript_file(env).parent / f"{NAPPING}.jsonl").write_text(
        json.dumps({"type": "user", "uuid": "n1", "timestamp": "2026-01-01T00:00:00Z", "permissionMode": "plan",
                    "message": {"role": "user", "content": "words before the sleep"}}) + "\n")


def rows(env, headers=READS) -> dict[str, dict]:
    doc = env["client"].get("/api/sessions", headers=headers).json()
    return {r["name"]: r for sc in doc["scopes"] for g in sc["groups"] for r in g["sessions"]}


@pytest.mark.parametrize("switches", ["on", "off"])
def test_the_read_only_key_reads_the_list_the_transcripts_and_the_question(reader, monkeypatch, switches):
    sleeper(reader)
    if switches == "off":
        monkeypatch.delenv("SALA_PEER_SEND")
        monkeypatch.delenv("SALA_PEER_CHAT")

    async def pane_pid(settings, pane):
        return reader["pid"]

    async def capture(settings, pane):
        return "a screen"

    monkeypatch.setattr(T, "pane_pid", pane_pid)
    monkeypatch.setattr(T, "capture", capture)
    monkeypatch.setattr(T, "card", lambda captured, vm=False: {"text": "an invented question"})
    c, pid = reader["client"], reader["pid"]
    # the key alone: no owner's address, no version, no loopback source
    assert set(rows(reader)) == {"ada", "nap"}
    assert "invented words" in c.get(f"/api/s/{pid}/transcript?n=5", headers=READS).text
    assert "before the sleep" in c.get("/api/sleeping/nap/transcript", headers=READS).text
    assert c.get(f"/api/s/{pid}/dialog", headers=READS).json() == {"card": {"text": "an invented question"}}
    assert reader["tmux"] == []


def test_the_read_only_key_is_refused_every_other_route_and_method(reader):
    assert {method for method, _ in PG.READ_ONLY} == {"GET"}
    served = {("GET", r.path) for r in reader["app"].routes if "GET" in (getattr(r, "methods", None) or ())}
    assert set(PG.READ_ONLY) <= served
    asked = [(m, p) for m, route, p in every_request(reader["app"]) if (m, route) not in PG.READ_ONLY]
    assert len(asked) > 500
    wrong = [
        (m, p, r.status_code)
        for m, p in asked
        if (r := reader["client"].request(m, p, headers=LOUD)).status_code != 403 or r.content
    ]
    assert wrong == []
    assert reader["tmux"] == []


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("POST", "/api/s/{pid}/send", {"text": "a", "sessionId": SID, "uploads": []}),
        ("POST", "/api/s/{pid}/dialog", {"expect": "a", "key": "1"}),
        ("POST", "/api/upload", None),
        ("POST", "/api/upload/chunked", {"name": "a.txt", "size": 1}),
        ("POST", "/api/wake", {"name": "ada"}),
        ("POST", "/api/read", {"name": "ada"}),
        ("POST", "/api/outbox/ada", {"text": "a"}),
        ("GET", "/api/s/{pid}/stream", None),
        ("GET", "/api/search?q=a", None),
        ("GET", "/api/chat/thread", None),
    ],
)
def test_the_read_only_key_writes_nothing_with_both_switches_on(reader, method, path, body):
    r = reader["client"].request(method, path.format(pid=reader["pid"]), headers=LOUD, json=body)
    assert (r.status_code, r.content) == (403, b"")
    assert reader["tmux"] == []


def test_the_read_only_key_opens_no_websocket(reader):
    paths = {p for _, _, p in every_request(reader["app"])} | {f"/api/s/{reader['pid']}/tty?sid={SID}", "/tty/ws"}
    for path in sorted(paths):
        with pytest.raises(WebSocketDisconnect) as stopped:
            with reader["client"].websocket_connect(path, headers=LOUD):
                pass
        assert stopped.value.code == PG.WS_POLICY_CLOSE, path
    assert reader["tmux"] == []


@pytest.mark.parametrize(
    "path",
    [
        "/api/sessions?host=vm-a",
        "/api/sessions?x=",
        "/api/s/{pid}/transcript?all=1",
        "/api/s/{pid}/transcript?n=5&all=0",
        "/api/s/{pid}/transcript?%61ll=1",
        "/api/s/{pid}/transcript?host=vm-a",
        "/api/s/{pid}/transcript?around=0",
        "/api/sleeping/nap/transcript?all=1",
        "/api/s/1/dialog?name=other",
    ],
)
def test_a_query_that_could_widen_a_read_is_refused(reader, path):
    r = reader["client"].get(path.format(pid=reader["pid"]), headers=LOUD)
    assert (r.status_code, r.content) == (403, b"")
    assert reader["tmux"] == []


@pytest.mark.parametrize("other", ["SALA_PEER_KEY_FILE", "SALA_PEER_KEY_FILE_2"])
def test_a_secret_that_also_sits_in_another_key_file_only_reads(reader, monkeypatch, other):
    both = reader["tmp"] / "both-key"
    both.write_text(READ + "\n")
    monkeypatch.setenv(other, str(both))
    c, pid = reader["client"], reader["pid"]
    body = {"text": "a", "sessionId": SID, "uploads": []}
    assert c.post(f"/api/s/{pid}/send", headers=LOUD, json=body).status_code == 403
    assert c.get("/api/chat/thread", headers=LOUD).status_code == 403
    assert c.get("/api/sessions", headers=READS).status_code == 200
    reader["read"].write_text("")      # switched off as a read-only key: the other file's reach is the secret's again
    st = reader["read"].stat()
    os.utime(reader["read"], ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    assert c.get("/api/chat/thread", headers=LOUD).status_code == 200


def test_the_relay_s_key_is_no_read_only_key(reader):
    reader["read"].write_text(RELAY + "\n")
    assert refused_401(reader, {"X-Sala-Peer-Key": RELAY})


def test_the_read_only_key_keeps_to_this_machine_when_told_to(reader, monkeypatch):
    monkeypatch.setenv("SALA_PEER_LOCAL_ONLY", "on")
    c = reader["client"]
    assert c.get("/api/sessions", headers=READS).status_code == 403
    assert c.get("/api/sessions", headers={**READS, VM.FROM_HEADER: "192.0.2.7"}).status_code == 403
    assert c.get("/api/sessions", headers={**READS, VM.FROM_HEADER: "127.0.0.1"}).status_code == 200


def test_every_request_of_the_read_only_key_is_logged_with_its_status(reader, caplog):
    caplog.set_level(logging.INFO, logger="sala_web.peer_guard")
    c, src = reader["client"], {**READS, VM.FROM_HEADER: "192.0.2.7"}
    c.get("/api/sessions", headers=src)
    c.get("/api/sessions", headers=src)
    c.get("/api/s/1/transcript", headers=src)
    c.post("/api/wake?note=secret-words", headers=src, json={"name": "secret-words"})
    named = "from 192.0.2.7 with SALA_PEER_READ_KEY_FILE"
    assert [r.getMessage() for r in caplog.records if r.name == "sala_web.peer_guard"] == [
        f"peer accepted 'GET' '/api/sessions' {named}, answered 200",
        f"peer accepted 'GET' '/api/sessions' {named}, answered 200",
        f"peer accepted 'GET' '/api/s/1/transcript' {named}, answered 404",
        f"peer refused 'POST' '/api/wake' {named}, answered 403",
    ]
    assert READ not in caplog.text and "secret-words" not in caplog.text and "invented words" not in caplog.text


def test_the_read_only_key_s_reads_write_no_file(reader):
    sleeper(reader)
    record(reader, mode_line("plan"))

    def files():
        return {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in reader["tmp"].rglob("*") if p.is_file() and p.suffix != ".lock"}

    before = files()
    pid = reader["pid"]
    for path in ("/api/sessions", f"/api/s/{pid}/transcript", "/api/sleeping/nap/transcript", f"/api/s/{pid}/dialog"):
        assert reader["client"].get(path, headers=READS).status_code == 200, path
    assert files() == before


def test_a_row_says_the_permission_mode_the_conversation_last_recorded(reader):
    sleeper(reader)
    assert "permissionMode" not in rows(reader)["ada"]
    record(reader, mode_line("bypassPermissions"))
    assert rows(reader)["ada"]["permissionMode"] == "bypassPermissions"
    # a later user line says it too; a subagent's line and words that only quote the field do not count
    record(reader,
           {"type": "user", "uuid": "u2", "permissionMode": "acceptEdits",
            "message": {"role": "user", "content": "more"}},
           mode_line("plan", isSidechain=True),
           {"type": "user", "uuid": "u3", "message": {"role": "user", "content": '"permissionMode":"default"'}})
    listed = rows(reader)
    assert listed["ada"]["permissionMode"] == "acceptEdits"
    assert "permissionMode" not in listed["nap"]      # asleep: no process is in a mode
    record(reader, mode_line("a-mode-nobody-knows"))      # not guessed from an older line
    assert "permissionMode" not in rows(reader)["ada"]


def test_only_the_read_only_key_is_told_the_permission_mode(reader):
    record(reader, mode_line("plan"))
    assert "permissionMode" not in rows(reader, HEAD)["ada"]
    owner = {IDENT: OWNER, "X-Stackshot-Proxy-Key": RELAY}
    assert "permissionMode" not in rows(reader, owner)["ada"]


def test_with_no_read_only_key_set_nothing_changes(env, switches_on, caplog):
    record(env, mode_line("plan"))
    c, pid = env["client"], env["pid"]
    assert refused_401(env, READS)
    assert "permissionMode" not in rows(env, HEAD)["ada"]
    assert c.get("/api/chat/thread", headers=HEAD).status_code == 200
    assert c.get(f"/api/s/{pid}/transcript?all=1", headers=CHAT_HEAD).status_code == 200
    r = c.post(f"/api/s/{pid}/send", headers=CHAT_HEAD, json={"text": "a", "sessionId": SID, "uploads": []})
    assert r.status_code != 403      # typing is served as before, to an owner's page
    c.get("/api/shell/keylog", headers=HEAD)
    assert "peer refused 'GET' '/api/shell/keylog', answered 403" in caplog.text


@pytest.mark.parametrize("route,switch,allowed", [
    (PG.SHELL, "SALA_PEER_SHELL", PG.shell_allowed), (PG.SESSION_TTY, "SALA_PEER_TERMINAL", PG.terminal_allowed),
], ids=["shell", "session"])
def test_a_terminal_route_is_on_no_other_list_and_asks_every_switch_and_the_admin_s_address(env, monkeypatch, route,
                                                                                            switch, allowed):
    assert route[1] not in {r.path for r in env["app"].routes}      # switched off, nothing knows it (vmtty.py)
    assert route not in PG.ALLOWED and route not in PG.CHAT and route not in PG.READ_ONLY
    admin = Headers({VM.USER_HEADER: OWNER})
    settings = {switch: "on", "SALA_PEER_CHAT": "on", "SALA_PEER_OWNER_EMAILS": OWNER, "SALA_PEER_ADMIN_EMAIL": OWNER}
    for name in ("SALA_PEER_SHELL", "SALA_PEER_TERMINAL"):
        monkeypatch.delenv(name, raising=False)
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    assert allowed(admin)
    assert not allowed(Headers({VM.USER_HEADER: "second@example.test"}))
    for name, value in settings.items():
        monkeypatch.delenv(name)
        if name != "SALA_PEER_OWNER_EMAILS":      # with no list of its own, SALA_OWNER_EMAILS stands for it
            assert not allowed(admin), name
        monkeypatch.setenv(name, value)


def test_only_a_session_id_names_a_session_s_terminal():
    assert PG.linked_terminal(PG.SHELL[1]) == (PG.shell_allowed, "")
    assert PG.linked_terminal("/api/session/tty/ab-1_2") == (PG.terminal_allowed, "ab-1_2")
    for path in ("/api/session/tty/", "/api/session/tty/a/b", "/api/session/tty/..", "/api/session/tty/a%20b",
                 "/api/session/tty/=work", "/api/shell/tty/x"):
        assert PG.linked_terminal(path) is None, path
