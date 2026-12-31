"""The fleet cards filled from other machines (cardfeed.py, cardfields.py): GET /api/cards sends a fixed list of fields
and nothing else, and a machine with SALA_CARD_PEERS draws them. All values are invented; the other machines are
stand-ins on loopback."""

from __future__ import annotations

import base64
import contextlib
import fcntl
import http.client
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from sala_web import bedrockcard as BR
from sala_web import cardfeed as CFD
from sala_web import cardfields as CF
from sala_web import jobs as JB
from sala_web import machines as MCH
from sala_web import owner as OW
from sala_web import quota as Q
from sala_web import sessions as S
from sala_web import spend as SPD
from sala_web.app import create_app
from sala_web.config import Settings
from test_peers import ADDRESS, PEER_KEY, Fake, certificate, fake, peers_file  # noqa: F401  (fixtures)
from test_signin_gate import HEADER

OTHER = "second@example.test"
KEY = {"X-Sala-Peer-Key": PEER_KEY}
OWNER = {HEADER: ADDRESS}
NOW_MS = int(time.time() * 1000)
# what must never cross, in the shapes a source could hold it
TOKEN = "sk-ant-oat01-" + "Zq9" * 10
EMAIL = "who@example.test"
SECRET_PATH = "/srv/invented/secret/token"
SESSION = "invented-session-name"
SUMMARY = "invented job summary words"
NEVER = (TOKEN, EMAIL, SECRET_PATH, SESSION, SUMMARY)
JUNK = {"token": TOKEN, "email": EMAIL, "path": SECRET_PATH, "session": SESSION, "summary": SUMMARY}


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setitem(globals(), "NOW_MS", int(time.time() * 1000))   # now, not when the file was loaded
    ours = ("SALA_PEER", "SALA_OWNER_E", "SALA_OWNER_I", "SALA_BEDROCK", "SALA_AWS")
    for k in [k for k in os.environ if k.startswith(ours)]:
        monkeypatch.delenv(k)
    for k in ("SALA_CARD_PEERS", "SALA_REQUIRE_SIGNIN", "SALA_TRUSTED_PROXY_KEY_FILE", "SALA_SIGNIN_CHECK_URL",
              "SALA_JOBS_PEER", "SALA_FLEET_HOSTS", "SALA_JOBS_WINDOWS", "SALA_JOBS_STATUS_FILE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state-home"))
    monkeypatch.setattr(S, "live_tmux_names", lambda: {})
    monkeypatch.setattr(MCH, "machine_list", lambda *a, **k: [])
    OW._key_cache.clear()
    OW._key_warned.clear()


def app_at(top: Path):
    app = create_app(Settings(socket=top / "s.sock", state_dir=top / "state", claude_dir=top / "claude",
                              sala_state_dir=top / "sala", tmux_socket_name="salaweb-pytest-unused",
                              roles_cmd=["false"]))
    # no real sign-in and no real systemd: empty lane folders, a fetch that must not run, an invented job reading
    app.state.quota.lanes = {lane: top / lane for lane in ("subscription-1", "subscription-2")}
    app.state.quota.fetch = lambda token: pytest.fail("the usage endpoint was asked")
    hold(app.state.schedules._swr, {**reading([]), "fetchedAt": NOW_MS})
    return app


@contextlib.contextmanager
def client(app, **headers):
    app.state.shutting_down.set()
    with TestClient(app, base_url="https://testserver", follow_redirects=False, headers=headers) as c:
        yield c


def reading(timers: list) -> dict:
    return {"generated": {"epoch": 1}, "timezone": "", "tzLabel": "", "timers": timers, "cron": [],
            "counts": {}, "scopes": {"user": True, "system": True}, "groups": []}


def hold(cache, state: dict) -> None:
    """A source's cache made to hold exactly this, never due again."""
    cache.state = state
    cache._next = float("inf")


# ── the holding machine's sources, every listed field filled and junk beside each ──
def fill(app, monkeypatch, top: Path) -> None:
    limit = {"label": "This week", "percent": 40, "severity": "normal", "resetsAt": "2031-01-05T01:00:00Z", **JUNK}
    one = {"lane": "subscription-1", "plan": "Max (20x)", "limits": [limit],
           "fetchedAt": NOW_MS - 3_600_000,   # old: "stale"
           "nextTry": NOW_MS,
           "errorKind": "failed", "error": "upstream said " + TOKEN, "pending": False, **JUNK}
    two = {"lane": "subscription-2", "plan": EMAIL, "limits": [], "fetchedAt": NOW_MS, "error": Q.NO_SIGN_IN, **JUNK}
    hold(app.state.quota._swr["subscription-1"], one)
    hold(app.state.quota._swr["subscription-2"], two)
    app.state.quota.lanes["subscription-3"] = top / "subscription-3"
    (top / "sala").mkdir(parents=True, exist_ok=True)
    (top / "sala" / "lane-state.tsv").write_text(
        f"bedrock\tdormant\tset by hand ({SESSION})\t2031-01-01\napi\tdormant\t{SUMMARY}\t2031-01-02\n"
        "subscription-3\tdormant\tno seat\t2031-01-03\n")
    priced = {"model": "claude-test-1", "type": "output_tokens", "count": 5, "usd": 0.5, **JUNK}
    hold(app.state.credit._swr, {
        **{k: 1.5 for k in ("todayUsd", "monthUsd", "todayEstimatedUsd", "monthEstimatedUsd", "todayListPriceUsd",
                            "monthListPriceUsd", "weekUsd", "lastWeekUsd", "lastMonthUsd")},
        "today": "2031-01-03", "month": "2031-01", "weekStart": 1, "weekStartKnown": True,
        **{k: "2031-01-03T00:00:00Z" for k in ("estimatedFrom", "exactThrough", "usageThrough")},
        "calibratedOn": "2031-01-02", "listPriced": [priced, {**priced, "model": SECRET_PATH}], "unpriced": [priced],
        "consoleUrl": "https://example.test/billing?org=" + TOKEN, "fetchedAt": NOW_MS, "pending": False,
        "errorKind": "failed", "error": SUMMARY, "configured": True, **JUNK})
    lane = {"configured": True, "monthUsd": 2.0, "calls": 3, "models": [{"model": "claude-test-1", "usd": 1.0, **JUNK}],
            "unpriced": [{"model": "claude-test-2", "calls": 1, **JUNK}], "sessions": [{"name": SESSION, "usd": 1}],
            **JUNK}
    hold(app.state.spend._swr, {"month": "2031-01", "since": "2031-01-01T00:00:00Z", "fetchedAt": NOW_MS,
                                "pending": False, "errorKind": "failed", "error": TOKEN, "unmatched": [SESSION],
                                "lanes": [{**lane, "lane": "aws-platform"}, {**lane, "lane": "bedrock"}], **JUNK})
    monkeypatch.setattr(SPD, "read_api_limit", lambda *a, **k: {
        "limit": 100, "tier": 2, "pausedUntil": "2031-02-01", "emailDate": "2031-01-01", "pauseEnded": False,
        "stale": False, "staleDays": 1, "org": EMAIL, **JUNK})
    row = {"in": 1, "out": 2, "cacheRead": 3, "cacheWrite": 4, "usd": 0.1, "partial": False, **JUNK}
    monkeypatch.setattr(BR.LaneCounts, "get", lambda self, reset=None: {
        "state": "ok", "reason": "failed", "pricesAsOf": "2031-01-01", "fetchedAt": NOW_MS, "weekStart": 1,
        "lastWeekStart": 1, "monthStart": 1, "lastMonthStart": 1, "weekStartKnown": True,
        "models": [{"model": "m-1", "name": "Model One", "week": row, **JUNK}],
        "total": {"lastWeek": row, "month": row, "lastMonth": row, **JUNK}, **JUNK})
    at = {"epoch": 1900000000, "text": SECRET_PATH}
    timer = {"name": "backup.timer", "scope": "user", "summary": SUMMARY, "summary_ko": SUMMARY,
             "lane": "subscription-1", "project": SESSION, "plain": "every day at 09:00", "next": at, "last": at,
             "held": False,
             "result": {"state": "ok", "text": SUMMARY}, "record": {"result": "failed", "summary": SUMMARY,
             "reason": SUMMARY, "start": at}, "flags": [{"code": "x", "text": SECRET_PATH}], **JUNK}
    hold(app.state.schedules._swr, {**reading([timer]), "fetchedAt": NOW_MS})
    health = {"side": "linux", "from": 1, "to": 2, "maxStep": 3, "points": [[1, 2, None, 4, 5, 6]],
              "cpu": {"limit": 90, "use": [1, 2, False], "wait": [1, 2], "overS": 0, **JUNK},
              "mem": {"limit": 90, "use": [1, 2, True], "wait": None, "overS": 0}, **JUNK}
    card = {"name": "box-a", "online": True, "alert": True, "health": health,
            "rows": [{"package": "stackshot", "version": "1.2.3", "state": "latest", "latest": "1.2.3", **JUNK}],
            "alerts": [{"kind": "update", "at": 1.0, "step": "apt", "what": "stackshot", "from": "1.0", "to": "1.1",
                        "reason": SUMMARY, **JUNK}],
            "follow": {"kind": "follows", "source": "box-b", "at": 1.0, **JUNK}, **JUNK}
    monkeypatch.setattr(MCH, "collect", lambda *a, **k: {"updated": 1700000000.0, "tzLabel": SECRET_PATH,
                                                         "machines": {"ok": True, "cards": [card], **JUNK}, **JUNK})


@pytest.fixture
def holder(tmp_path, monkeypatch):
    """A machine with an owner list and a peer key, holding every card's numbers: (app, a client of it, key file)."""
    key = tmp_path / "peer-in.key"
    key.write_text(PEER_KEY + "\n")
    monkeypatch.setenv("SALA_PEER_KEY_FILE", str(key))
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    app = app_at(tmp_path / "holder")
    fill(app, monkeypatch, tmp_path / "holder")
    with client(app) as c:
        yield app, c, key


def keys(doc, at="") -> set[str]:
    """Every key of the answer at every level, as dotted paths."""
    if isinstance(doc, dict):
        return {p for k, v in doc.items() for p in {at + k} | keys(v, at + k + ".")}
    if isinstance(doc, list):
        return {p for v in doc for p in keys(v, at + "[].")}
    return set()


def under(prefix: str, words: str) -> set[str]:
    return {prefix} | {f"{prefix}.{w}" for w in words.split()}


def items(prefix: str, words: str) -> set[str]:
    return {f"{prefix}.[].{w}" for w in words.split()}


def fixed_list() -> set[str]:
    """The whole answer, written out here: a field added to the list or slipped in from a source fails the test."""
    aws = "cards.spend.lanes.[].aws"
    row = "in out cacheRead cacheWrite usd partial"
    cards = "cards.machines.cards"
    health = f"{cards}.[].health"
    out = {"schema", "written", "cards"}
    out |= under("cards.quota", "lanes")
    out |= items("cards.quota.lanes", "lane plan limits dormant fetchedAt nextTry errorKind configured pending stale")
    out |= {"cards.quota.lanes.[].dormant.reason", "cards.quota.lanes.[].dormant.since"}
    out |= items("cards.quota.lanes.[].limits", "label percent severity resetsAt")
    money = "today month todayUsd monthUsd todayEstimatedUsd monthEstimatedUsd todayListPriceUsd monthListPriceUsd "
    out |= under("cards.credit", money + "weekUsd lastWeekUsd lastMonthUsd weekStart weekStartKnown estimatedFrom "
                 "exactThrough usageThrough calibratedOn listPriced unpriced dormant fetchedAt pending configured "
                 "errorKind")
    out |= items("cards.credit.listPriced", "model type count usd") | items("cards.credit.unpriced", "model type count")
    out |= under("cards.credit.dormant", "reason since")
    out |= under("cards.spend", "month since fetchedAt pending errorKind lanes")
    out |= items("cards.spend.lanes", "lane configured monthUsd weekUsd lastWeekUsd lastMonthUsd weekStart "
                 "weekStartKnown weekNote calls dormant models unpriced api_limit aws")
    out |= {"cards.spend.lanes.[].dormant.reason", "cards.spend.lanes.[].dormant.since"}
    out |= items("cards.spend.lanes.[].models", "model usd") | items("cards.spend.lanes.[].unpriced", "model calls")
    out |= {f"cards.spend.lanes.[].api_limit.{w}" for w in
            "limit tier pausedUntil emailDate pauseEnded stale staleDays".split()}
    out |= {f"{aws}.{w}" for w in "state reason pricesAsOf fetchedAt weekStart lastWeekStart monthStart lastMonthStart "
            "weekStartKnown models total".split()}
    out |= items(f"{aws}.models", "model name week") | {f"{aws}.models.[].week.{w}" for w in row.split()}
    out |= {f"{aws}.total.{p}" for p in ("lastWeek", "month", "lastMonth")}
    out |= {f"{aws}.total.{p}.{w}" for p in ("lastWeek", "month", "lastMonth") for w in row.split()}
    out |= under("cards.jobs", "at rows")
    out |= items("cards.jobs.rows",
                 "name machine kind state held walled stale lane schedule next result lastRun view tab")
    out |= under("cards.machines", "at cards")
    out |= items(cards, "name online alert rows alerts follow health")
    out |= items(f"{cards}.[].rows", "package version state latest")
    out |= items(f"{cards}.[].alerts", "kind at step what from to")
    out |= {f"{cards}.[].follow.{w}" for w in ("kind", "source", "at")}
    out |= {f"{health}.{w}" for w in "side from to maxStep points cpu mem".split()}
    out |= {f"{health}.{m}.{w}" for m in ("cpu", "mem") for w in "limit use wait overS".split()}
    return out


# ── the address: what it sends ──
def test_the_answer_holds_exactly_the_fixed_list(holder):
    _, c, _ = holder
    r = c.get("/api/cards", headers=KEY)
    assert r.status_code == 200
    doc = r.json()
    assert keys(doc) == fixed_list()
    assert doc["schema"] == 1
    for bad in NEVER:
        assert bad not in r.text
    lanes = {x["lane"]: x for x in doc["cards"]["quota"]["lanes"]}
    assert lanes["subscription-1"]["limits"][0]["percent"] == 40
    assert lanes["subscription-2"]["configured"] is False
    assert doc["cards"]["credit"]["dormant"]["reason"] == ""   # a reason that is not one of sala's own words
    bedrock = next(x for x in doc["cards"]["spend"]["lanes"] if x["lane"] == "bedrock")
    assert bedrock["dormant"]["reason"] == "set by hand"
    job = doc["cards"]["jobs"]["rows"][0]
    assert (job["name"], job["state"], job["result"], job["next"]) == ("backup", "on", "failed", 1900000000)


@pytest.mark.parametrize("value", [TOKEN, EMAIL, SECRET_PATH, "see ~/notes", "<b>x</b>", "a\nb", "x" * 81,
                                   "arn:aws:iam::123456789012:role/x", 7, None, ["x"], {"a": 1}])
def test_a_bad_value_is_left_out_not_passed_on(value):
    got = CF.clean(CF.CARDS, {"spend": {"lanes": [{"lane": "bedrock", "models": [{"model": value, "usd": 1}]}]},
                              "quota": {"lanes": [{"lane": "subscription-1", "plan": value, "errorKind": value,
                                                   "fetchedAt": value if value != 7 else True, "stale": value}]}})
    assert got["spend"]["lanes"][0]["models"] == []
    assert got["quota"]["lanes"][0] == ({"lane": "subscription-1", "fetchedAt": None} if value is None
                                        else {"lane": "subscription-1"})


def test_words_outside_their_list_and_too_many_items_are_left_out():
    job = {"name": "a", "machine": "box-a", "state": "maybe"}
    got = CF.clean(CF.CARDS, {"jobs": {"rows": [job, {**job, "state": "on", "result": "exploded", "lane": "A B",
                                                     "schedule": "s" * 121}]},
                              "quota": {"lanes": [{"lane": "l"}] * 50}})
    assert got["jobs"]["rows"] == [{"name": "a", "machine": "box-a", "state": "on"}]
    assert len(got["quota"]["lanes"]) == 8


def test_asking_starts_no_more_upstream_calls_than_the_page(holder, monkeypatch, tmp_path):
    app, c, _ = holder
    asked = []
    lane = tmp_path / "signed-in"
    lane.mkdir()
    (lane / ".credentials.json").write_text(json.dumps({"claudeAiOauth": {"accessToken": "invented-token"}}))
    quota = app.state.quota
    quota.lanes = {"subscription-1": lane}
    quota.fetch = lambda token: asked.append(token) or {"limits": []}
    quota._swr["subscription-1"]._next = 0.0
    for _ in range(5):
        c.get("/api/cards", headers=KEY)
        c.get("/api/quota", headers=OWNER)
        time.sleep(0.02)
    assert len(asked) == 1


# ── the address: who and how ──
NEIGHBOURS = [("GET", "/api/cards/"), ("GET", "/api/cards/x"), ("GET", "/api/cards?x=1"), ("GET", "/api%2Fcards"),
              ("GET", "/api/cards%2F"), ("GET", "//api/cards"), ("GET", "/api//cards"), ("GET", "/v3/api/cards"),
              ("GET", "/sessions/api/cards"), ("GET", "/api/quota"), ("GET", "/api/credit"), ("GET", "/api/spend"),
              ("GET", "/api/lanes/subscription-1"), ("GET", "/api/machines"), ("GET", "/api/jobs"),
              ("GET", "/api/schedules"), ("POST", "/api/jobs/backup/switch"), ("POST", "/api/jobs/backup/run")]
METHODS = ["POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]


def refused_callers(tmp_path, key: Path, config: Path, far: dict):
    """(what, the request's header pairs) for each caller that must be refused, each set up as it is yielded."""
    yield "no key", []
    yield "a wrong key", [("X-Sala-Peer-Key", "wrong")]
    yield "a repeated key header", [("X-Sala-Peer-Key", PEER_KEY), ("X-Sala-Peer-Key", PEER_KEY)]
    yield "not the owner", [(HEADER, OTHER)]
    read = tmp_path / "read.key"
    read.write_text("read-only-key-for-tests\n")
    yield "the read-only key", [("X-Sala-Peer-Key", "read-only-key-for-tests")]
    config.write_text("SALA_PEER_LOCAL_ONLY=on\n")
    yield "another machine while local only", [("X-Sala-Peer-Key", PEER_KEY), *far.items()]
    config.write_text("")
    key.write_text("")
    yield "an emptied key file", [("X-Sala-Peer-Key", PEER_KEY)]


@pytest.mark.parametrize("path", ["/api/cards?x=1", "/api/cards?fresh=1"])
def test_no_query_parameter_is_taken(holder, path):
    _, c, _ = holder
    assert c.get(path, headers=KEY).status_code == 400
    assert c.get(path, headers=OWNER).status_code == 400


def test_no_body_is_taken(holder):
    _, c, _ = holder
    assert c.request("GET", "/api/cards", headers=KEY, content=b"x").status_code == 400


def test_every_other_method_is_refused(holder):
    _, c, _ = holder
    for method in METHODS:
        assert c.request(method, "/api/cards", headers=KEY).status_code == 403, method
        assert c.request(method, "/api/cards", headers=OWNER).status_code == 405, method
    for headers in (KEY, OWNER):
        with pytest.raises(WebSocketDisconnect), c.websocket_connect("/api/cards", headers=headers):
            pass


def test_the_key_reaches_no_neighbour(holder):
    _, c, _ = holder
    assert c.get("/api/cards", headers=KEY).status_code == 200
    for method, path in NEIGHBOURS:
        r = c.request(method, "https://testserver" + path, headers=KEY)
        assert r.status_code in (400, 403, 404), (method, path, r.status_code)
        assert '"cards"' not in r.text, path


def test_who_is_refused(holder, tmp_path, monkeypatch):
    _, c, key = holder
    monkeypatch.setenv("SALA_PEER_READ_KEY_FILE", str(tmp_path / "read.key"))
    assert c.get("/api/cards", headers=KEY).status_code == 200
    assert c.get("/api/cards", headers=OWNER).status_code == 200
    for who, headers in refused_callers(tmp_path, key, tmp_path / "config", {"X-Sala-Peer-From": "203.0.113.5"}):
        r = c.get("/api/cards", headers=headers)
        assert r.status_code in (401, 403) and '"cards"' not in r.text, (who, r.status_code)


# ── the same through the real server, and through Caddy where it is installed ──
def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Unix(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=10)
        self.unix = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(10)
        self.sock.connect(self.unix)


@contextlib.contextmanager
def running(argv, env, ready):
    """A process of ours, stopped by its own handle whatever happens."""
    p = subprocess.Popen(argv, env=env, cwd=env["HOME"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(200):
            assert p.poll() is None, f"{argv[0]} ended at once"
            with contextlib.suppress(OSError):
                ready()
                break
            time.sleep(0.05)
        yield p
    finally:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


@pytest.mark.parametrize("front", ["server", "caddy", "caddy, a caller on another machine"])
def test_the_real_server_refuses_the_same(tmp_path, certificate, front):
    caddy = shutil.which("caddy")
    if front != "server" and not caddy:
        pytest.skip("Caddy is not on this machine")
    top = Path(tempfile.mkdtemp(prefix="sc-", dir="/tmp"))   # short: a unix socket's path has a limit
    lock = os.open(top, os.O_RDONLY)
    fcntl.flock(lock, fcntl.LOCK_EX)
    try:
        _real_server(top, certificate, front, caddy, tmp_path)
    finally:
        shutil.rmtree(top, ignore_errors=True)
        os.close(lock)


def _real_server(top: Path, certificate, front: str, caddy: str | None, tmp_path: Path):
    for d in ("run/sala-web", "home", "bin", "conf"):
        (top / d).mkdir(parents=True, mode=0o700)
    key, config, read = top / "peer.key", top / "config", tmp_path / "read.key"
    key.write_text(PEER_KEY + "\n")
    config.write_text("")
    sock = str(top / "run" / "sala-web" / "sala-web.sock")
    # nothing of this box: its own home and state, and a PATH with no tmux, ssh, systemctl or sala on it
    env = {"PATH": str(top / "bin"), "HOME": str(top / "home"), "XDG_RUNTIME_DIR": str(top / "run"),
           **{f"XDG_{k}_HOME": str(top / k.lower()) for k in ("STATE", "CONFIG", "DATA")},
           "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"), "SALA_CONFIG": str(config),
           "SALA_PEER_KEY_FILE": str(key), "SALA_PEER_READ_KEY_FILE": str(read), "SALA_OWNER_EMAILS": ADDRESS,
           "SALA_OWNER_IDENTITY_HEADER": HEADER, "SALA_WEB_SALA_CMD": "false", "SALA_WEB_ROLES_CMD": "false",
           "SALA_WEB_ROSTER_CMD": "false", "SALA_WEB_PROJECTS_CMD": "false", "SALA_WEB_JOB_RECORDS_CMD": "",
           "SALA_WEB_SAID_VOUCH": "off", "SALA_RECORD_LIVE": "off"}
    server = [sys.executable, "-c", "from sala_web.app import main; main()", "--socket", sock,
              "--tmux-socket", "salaweb-pytest-unused"]

    def up():
        conn = Unix(sock)
        conn.connect()
        conn.close()

    with running(server, env, up):
        if front == "server":
            connect = lambda: Unix(sock)  # noqa: E731
            _refusals(connect, tmp_path, key, config, {"X-Sala-Peer-From": "203.0.113.5"})
            return
        port = free_port()
        text = (Path(__file__).resolve().parents[2] / "contrib" / "member" / "Caddyfile").read_text()
        for word, value in (("@PORT@", str(port)), ("@LISTEN@", "127.0.0.1"), ("@CERT@", str(certificate[0])),
                            ("@TLSKEY@", str(certificate[1])), ("@CONF@", str(top / "conf"))):
            text = text.replace(word, value)
        far = front.endswith("another machine")
        if far:   # what Caddy sends on for a caller that is not on this machine: nothing here can call it from one
            assert "header_up X-Sala-Peer-From {remote_host}" in text
            text = text.replace("{remote_host}", "203.0.113.5")
        (top / "Caddyfile").write_text(text)
        tls = ssl.create_default_context()   # a loopback stand-in's own certificate: not what is tested here
        tls.check_hostname = False
        tls.verify_mode = ssl.CERT_NONE

        def connect():
            return http.client.HTTPSConnection("127.0.0.1", port, context=tls, timeout=10)

        def listening():
            socket.create_connection(("127.0.0.1", port), 1).close()

        with running([caddy, "run", "--config", str(top / "Caddyfile"), "--adapter", "caddyfile"], env, listening):
            if far:
                config.write_text("SALA_PEER_LOCAL_ONLY=on\n")
                assert _send(connect, "GET", "/api/cards", [("X-Sala-Peer-Key", PEER_KEY),
                                                            ("X-Sala-Peer-From", "127.0.0.1")])[0] == 403
            else:
                _refusals(connect, tmp_path, key, config, {})


def _send(connect, method, path, headers, body=None):
    conn = connect()
    try:
        conn.putrequest(method, path, skip_accept_encoding=True)
        for k, v in headers:
            conn.putheader(k, v)
        if body is not None:
            conn.putheader("Content-Length", str(len(body)))
        conn.endheaders(body)
        r = conn.getresponse()
        return r.status, b"" if r.status == 101 else r.read()
    finally:
        conn.close()


def _refusals(connect, tmp_path: Path, key: Path, config: Path, far: dict):
    peer = [("X-Sala-Peer-Key", PEER_KEY)]
    status, body = _send(connect, "GET", "/api/cards", peer)
    assert status == 200 and json.loads(body)["schema"] == 1
    assert _send(connect, "GET", "/api/cards", peer, b"x")[0] == 400
    for method in METHODS:
        assert _send(connect, method, "/api/cards", peer)[0] == 403, method
    upgrade = [("Connection", "Upgrade"), ("Upgrade", "websocket"), ("Sec-WebSocket-Version", "13"),
               ("Sec-WebSocket-Key", base64.b64encode(b"0123456789abcdef").decode())]
    assert _send(connect, "GET", "/api/cards", peer + upgrade)[0] == 403
    for method, path in NEIGHBOURS:
        status, body = _send(connect, method, path, peer)
        assert status in (400, 403, 404) and b'"cards"' not in body, (method, path, status)
    for who, headers in refused_callers(tmp_path, key, config, far):
        if who == "another machine while local only" and not far:
            continue   # behind Caddy, which names the caller itself: the third case
        status, body = _send(connect, "GET", "/api/cards", headers)
        assert status in (401, 403) and b'"cards"' not in body, (who, status)


# ── the showing machine ──
def until(c, path: str, good, tries: int = 100) -> dict:
    for _ in range(tries):
        doc = c.get(path).json()
        if good(doc):
            return doc
        time.sleep(0.03)
    raise AssertionError(f"{path} never got there: {doc}")


def lane_of(doc: dict, lane: str = "subscription-1") -> dict:
    return next(x for x in doc["lanes"] if x["lane"] == lane)


def feed_doc(at_ms: int | None = None, percent: int = 40, plan: str = "Max (20x)") -> dict:
    at = NOW_MS if at_ms is None else at_ms
    limits = [{"label": "This week", "percent": percent, "severity": "normal", "resetsAt": "2031-01-05T01:00:00Z"}]
    jobs = [{"name": "backup", "machine": "box-a", "state": "on", "result": "ok", "lastRun": 1700000000,
             "schedule": "every day at 09:00", "next": 1900000000, "view": "server", "tab": "condition"}]
    machine = {"name": "box-a", "online": True, "alert": False, "rows": [], "alerts": [],
               "follow": {"kind": "self"}, "health": None}
    return {"schema": 1, "written": int(time.time()), "cards": {
        "quota": {"lanes": [{"lane": lane, "plan": plan, "limits": limits, "fetchedAt": at}
                            for lane in ("subscription-1", "subscription-2")]},
        "credit": {"todayUsd": 1.25, "monthUsd": 9, "fetchedAt": at},
        "spend": {"month": "2031-01", "fetchedAt": at, "lanes": [{"lane": "bedrock", "monthUsd": 7}]},
        "jobs": {"at": at / 1000, "rows": jobs}, "machines": {"at": at / 1000, "cards": [machine]}}}


ALL = "quota=vm-a spend=vm-a jobs=vm-a machines=vm-a"


@pytest.fixture
def shows(tmp_path, monkeypatch, certificate, fake):
    """A machine whose cards the stand-in peer "vm-a" feeds: (make its app, the peer)."""
    peers_file(tmp_path, monkeypatch, fake.url, certificate[0])
    monkeypatch.setenv("SALA_CARD_PEERS", ALL)
    fake.doc("/api/cards", feed_doc())
    return lambda: app_at(tmp_path / "shows"), fake


def test_unset_gives_this_machine_s_own_answers_and_asks_nobody(shows, monkeypatch):
    make, peer = shows
    monkeypatch.delenv("SALA_CARD_PEERS")
    app = make()
    own = {"lane": "subscription-1", "limits": [], "fetchedAt": NOW_MS}
    hold(app.state.quota._swr["subscription-1"], own)
    hold(app.state.quota._swr["subscription-2"], {**own, "lane": "subscription-2"})
    hold(app.state.credit._swr, {"todayUsd": 3, "monthUsd": 4, "fetchedAt": NOW_MS})
    with client(app) as c:
        assert c.get("/api/quota").content == json.dumps(
            {"lanes": [own, {**own, "lane": "subscription-2"}]}, separators=(",", ":")).encode()
        assert c.get("/api/credit").json() == {"todayUsd": 3, "monthUsd": 4, "fetchedAt": NOW_MS}
        jobs = c.get("/api/jobs").json()
        assert [m["state"] for m in jobs["machines"]] == ["ok", "off"] and "fed" not in json.dumps(jobs)
        assert "updated" in c.get("/api/machines").json()
    assert peer.seen == []


def test_the_peer_s_figures_show_on_every_card(shows):
    make, peer = shows
    with client(make()) as c:
        quota = until(c, "/api/quota", lambda d: lane_of(d).get("limits"))
        assert lane_of(quota)["limits"][0]["percent"] == 40 and lane_of(quota)["fetchedAt"] == NOW_MS
        assert c.get("/api/credit").json()["todayUsd"] == 1.25
        assert c.get("/api/spend").json()["lanes"] == [{"lane": "bedrock", "monthUsd": 7}]
        job = c.get("/api/jobs").json()["jobs"][0]
        assert (job["name"], job["machine"], job["readonly"], job["switchable"]) == ("backup", "box-a", True, False)
        assert (job["view"], job["tab"], job["last"]["result"]) == ("server", "condition", "ok")
        assert c.get("/api/machines").json()["machines"]["cards"][0]["name"] == "box-a"
        assert c.get("/api/lanes/subscription-1").json()["state"] == {"state": "active"}
    assert peer.seen[0]["x-sala-peer-key"] == PEER_KEY


@pytest.mark.parametrize("age", [420, 3 * 86400])
def test_the_age_is_the_reading_s_own(shows, age):
    make, peer = shows
    old = NOW_MS - age * 1000
    peer.doc("/api/cards", feed_doc(old))
    with client(make()) as c:
        assert lane_of(until(c, "/api/quota", lambda d: lane_of(d).get("limits")))["fetchedAt"] == old
        assert c.get("/api/credit").json()["fetchedAt"] == old
        assert c.get("/api/spend").json()["fetchedAt"] == old
        assert c.get("/api/machines").json()["updated"] == old / 1000
        fed = c.get("/api/jobs").json()["machines"][-1]["fed"]
        assert fed == {"at": old / 1000, "old": True}


@pytest.mark.parametrize("at", [NOW_MS + 3_600_000, None])
def test_a_time_ahead_or_missing_is_unknown(shows, at):
    make, peer = shows
    doc = feed_doc(at or 0)
    if at is None:
        for card in doc["cards"].values():
            for entry in [card, *card.get("lanes", [])]:
                entry.pop("fetchedAt", None)
                entry.pop("at", None)
    peer.doc("/api/cards", doc)
    with client(make()) as c:
        assert lane_of(until(c, "/api/quota", lambda d: lane_of(d).get("limits")))["fetchedAt"] is None
        assert c.get("/api/credit").json()["fetchedAt"] is None
        assert c.get("/api/machines").json()["updated"] is None


def test_a_card_never_answered_says_so(shows):
    make, peer = shows
    peer.answers.clear()
    with client(make()) as c:
        words = "No reading yet from vm-a."
        assert lane_of(c.get("/api/quota").json())["error"] == words
        assert c.get("/api/credit").json()["error"] == words
        assert c.get("/api/spend").json()["error"] == words
        assert c.get("/api/machines").json()["machines"]["cards"][0]["none"] is True
        assert c.get("/api/jobs").json()["machines"][-1]["fed"] == {"none": True}


def test_a_silent_or_junk_peer_keeps_the_last_figures(shows, monkeypatch):
    make, peer = shows
    monkeypatch.setattr(CFD, "TTL", 0.0)   # every ask fetches again
    with client(make()) as c:
        until(c, "/api/quota", lambda d: lane_of(d).get("limits"))
        deep = b"[" * 100000 + b"]" * 100000
        junk = [(500, b""), (200, b"not json"), (200, deep), (200, b'{"schema": 2, "cards": {}}'),
                (200, b'{"schema": 1, "cards": []}'), (200, b"x" * (CFD.MAX_BYTES + 1)),
                (200, json.dumps({"schema": 1, "cards": {"quota": "all of it"}}).encode())]
        for status, body in junk:
            peer.answers["/api/cards"] = (status, {}, body)
            asked = len(peer.seen)
            until(c, "/api/quota", lambda d, asked=asked: len(peer.seen) > asked + 1)
            assert lane_of(c.get("/api/quota").json())["limits"][0]["percent"] == 40, (status, body[:40])
            assert lane_of(c.get("/api/quota").json())["fetchedAt"] == NOW_MS


def test_an_unknown_field_is_ignored_and_never_stored(shows, tmp_path):
    make, peer = shows
    doc = feed_doc(plan="<img src=x onerror=alert(1)>")
    doc["cards"]["quota"]["lanes"][0].update(JUNK, error=SUMMARY, limits=[
        {"label": "<b>bold</b>", "percent": 1}, {"label": "This week", "percent": "lots", "note": TOKEN}])
    doc["cards"]["extra"] = JUNK
    doc.update(JUNK)
    peer.doc("/api/cards", doc)
    with client(make()) as c:
        quota = until(c, "/api/quota", lambda d: lane_of(d).get("limits"))
        assert lane_of(quota)["limits"] == [{"label": "This week"}] and "plan" not in lane_of(quota)
        stored = tmp_path / "shows" / "state" / "cards-vm-a.json"
        for _ in range(100):
            if stored.exists():
                break
            time.sleep(0.02)
        text = stored.read_text()
        assert stored.stat().st_mode & 0o777 == 0o600
        for bad in (*NEVER, "<img", "<b>", "lots", "note", "extra"):
            assert bad not in text and bad not in json.dumps(quota), bad


def test_a_restart_keeps_the_last_answer(shows):
    make, peer = shows
    with client(make()) as c:
        until(c, "/api/quota", lambda d: lane_of(d).get("limits"))
    peer.answers.clear()
    with client(make()) as c:
        assert lane_of(c.get("/api/quota").json())["limits"][0]["percent"] == 40


def test_a_peer_that_restarted_keeps_what_it_gave(shows, monkeypatch):
    make, peer = shows
    monkeypatch.setattr(CFD, "TTL", 0.0)
    with client(make()) as c:
        until(c, "/api/quota", lambda d: lane_of(d).get("limits"))
        waiting = {"lane": "subscription-1", "limits": [], "pending": True}
        pending = {"schema": 1, "cards": {"quota": {"lanes": [waiting]}}}
        peer.doc("/api/cards", pending)
        asked = len(peer.seen)
        until(c, "/api/quota", lambda d: len(peer.seen) > asked + 1)
        assert lane_of(c.get("/api/quota").json())["limits"][0]["percent"] == 40
        assert c.get("/api/jobs").json()["jobs"][0]["name"] == "backup"


def test_a_changed_setting_takes_effect(shows, tmp_path, monkeypatch, certificate):
    make, peer = shows
    other = Fake(certificate)
    try:
        other.doc("/api/cards", feed_doc(percent=77))
        file = Path(os.environ["SALA_PEERS_FILE"])
        peers = json.loads(file.read_text())["peers"]
        file.write_text(json.dumps({"peers": [*peers, {**peers[0], "name": "vm-b", "url": other.url}]}))
        with client(make()) as c:
            until(c, "/api/quota", lambda d: lane_of(d).get("limits"))
            monkeypatch.setenv("SALA_CARD_PEERS", "quota=vm-a quota.subscription-2=vm-b")
            two = until(c, "/api/quota", lambda d: lane_of(d, "subscription-2").get("limits"))
            assert lane_of(two)["limits"][0]["percent"] == 40
            assert lane_of(two, "subscription-2")["limits"][0]["percent"] == 77
            assert c.get("/api/credit").json().get("todayUsd") is None   # no longer fed
    finally:
        other.srv.shutdown()
        other.srv.server_close()


def test_a_lane_has_its_own_code_on_each_machine(shows, tmp_path, monkeypatch, certificate):
    make, peer = shows
    other = Fake(certificate)
    try:
        theirs = feed_doc(percent=77)
        theirs["cards"]["quota"]["lanes"] = theirs["cards"]["quota"]["lanes"][:1]   # their subscription-1 alone
        other.doc("/api/cards", theirs)
        file = Path(os.environ["SALA_PEERS_FILE"])
        peers = json.loads(file.read_text())["peers"]
        file.write_text(json.dumps({"peers": [*peers, {**peers[0], "name": "vm-b", "url": other.url}]}))
        monkeypatch.setenv("SALA_CARD_PEERS", "quota.subscription-1=vm-a quota.subscription-3=vm-b:subscription-1")
        app = make()
        app.state.quota.lanes = {k: tmp_path / k for k in ("subscription-1", "subscription-3")}
        with client(app) as c:
            doc = until(c, "/api/quota", lambda d: all(x.get("limits") for x in d["lanes"]))
            assert [(x["lane"], x["limits"][0]["percent"]) for x in doc["lanes"]] == [
                ("subscription-1", 40), ("subscription-3", 77)]
            assert c.get("/api/lanes/subscription-3").json()["lane"] == "subscription-3"
    finally:
        other.srv.shutdown()
        other.srv.server_close()


def test_a_fed_job_is_neither_switched_nor_run_and_no_ssh_is_used(shows, monkeypatch):
    make, _ = shows
    monkeypatch.setenv("SALA_JOBS_PEER", "some-host")
    monkeypatch.setattr(JB, "run_ssh", lambda *a: pytest.fail("ssh was used"))
    with client(make()) as c:
        until(c, "/api/jobs", lambda d: d["jobs"])
        # confirm: "backup" is one of the safety jobs whose switch-off is asked about once more
        for path, body in (("switch", {"state": "off", "machine": "box-a", "confirm": True}),
                           ("run", {"machine": "box-a"})):
            r = c.post(f"/api/jobs/backup/{path}", json=body)
            assert r.status_code == 409 and r.json()["code"] == "readonly", r.text
            assert "read-only here" in r.json()["error"]
        assert c.get("/api/jobs/backup/runs").json()["state"] == "off"
