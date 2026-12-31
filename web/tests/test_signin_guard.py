"""The default-deny sign-in guard (signin_guard.py, docs/web-proxy.md, *Require a sign-in*).

Held, no browser:
  - SALA_REQUIRE_SIGNIN off (the default): every route answers as before, with or without an identity;
  - on, no identity: one route of each group answers 401 with a one-line text body and no redirect, a websocket is closed before it is accepted (1008), and an
    unknown path is refused too (default deny, not a 404 that tells which routes exist); this holds with SALA_OWNER_EMAILS unset;
  - on, the allow-listed requests (and only those: another method of the same path is refused) reach their own handlers;
  - on, an identity (the forwarded header, or a gate cookie the source vouches for) is served; an owner-only route still answers 403 to an identity
    that is not on the owner list;
  - every route of the app, walked from its route table, is refused when unsigned unless it is on the allow-list: a route added later with no line of its
    own in the guard fails here if it is not covered.
All addresses and paths are invented."""

from __future__ import annotations

import logging
import re

import pytest
from starlette.requests import Request
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from sala_web import routes_stream
from sala_web import signin_guard as SG
from sala_web.app import create_app
from sala_web.config import Settings

DEMO = "demo@example.test"
OTHER = "guest@example.test"
HEADER = "X-Test-Identity"
GATE = "__Host-sala_signin"
BODY = "signed out: open the board in the browser to sign in again"

# one route of each group the guard covers: (method, path)
GROUPS = {
    "pages": [("GET", "/"), ("GET", "/chat"), ("GET", "/s/demo-lane"), ("GET", "/sessions")],
    "chat": [("GET", "/api/chat"), ("GET", "/api/chat/session"), ("GET", "/api/chat/thread"), ("GET", "/api/chat/replies"), ("POST", "/api/chat/open")],
    "sessions and overview": [("GET", "/api/sessions"), ("GET", "/api/overview"), ("GET", "/api/lane-names"), ("GET", "/api/search")],
    "board items": [("GET", "/api/board-items"), ("GET", "/api/v3/item/demo"), ("GET", "/api/v3/canvas/1")],
    "prefs": [("GET", "/api/prefs"), ("PUT", "/api/prefs"), ("PUT", "/api/account/name")],
    "transcripts and streams": [("GET", "/api/s/1/transcript"), ("GET", "/api/s/1/stream"), ("GET", "/api/sleeping/demo/transcript")],
    "images": [("GET", "/api/image/a/b/1/c"), ("GET", "/api/file-image/a/b/1/2"), ("GET", "/api/md-image/a/b/1/2")],
    "send and session actions": [("POST", "/api/s/1/send"), ("GET", "/api/s/1/dialog"), ("POST", "/api/s/1/dialog"), ("POST", "/api/s/1/stop"),
                                 ("POST", "/api/s/1/send-now")],
    "outbox": [("GET", "/api/outbox/demo"), ("POST", "/api/outbox/demo"), ("POST", "/api/outbox/demo/m1/cancel"), ("POST", "/api/outbox/demo/m1/edit")],
    "upload": [("POST", "/api/upload"), ("GET", "/api/upload/f/n.png")],
    "wake and spawn": [("POST", "/api/wake"), ("POST", "/api/spawn"), ("GET", "/api/spawn/status")],
    "owner-only": [("GET", "/api/schedules"), ("GET", "/api/machines"), ("GET", "/api/usage"), ("GET", "/api/shell/open"), ("GET", "/api/push/key")],
    "static (not on the list)": [("GET", "/static/app.js"), ("GET", "/static/icons/slack-logo.svg"), ("GET", "/static/vendor/marked.min.js")],
}
ALL = [(g, m, p) for g, rows in GROUPS.items() for m, p in rows]
ALLOWED_OPEN = [("GET", "/manifest.webmanifest"), ("HEAD", "/manifest.webmanifest"), ("GET", "/sw.js"), ("GET", "/api/account"),
                ("GET", "/static/icons/icon-192.png"), ("GET", "/static/icons/icon-512.png"), ("GET", "/static/icons/icon-512-maskable.png"),
                ("GET", "/static/icons/apple-touch-icon.png"), ("GET", "/static/vendor/cm6-composer.min.js"),
                ("GET", "/static/icons/stackshot-apple-touch-icon.png"),
                ("POST", "/app-signin/pickup"), ("POST", "/app-signin/nonce"), ("POST", "/app-signin/google"), ("GET", "/app-signin/verify"),
                ("GET", "/app-signin/link"), ("POST", "/app-signin/link"),
                ("GET", "/app-signin/done"), ("GET", "/.well-known/assetlinks.json"),
                ("GET", "/oauth2/callback"), ("POST", "/oauth2/callback")]


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in ("SALA_REQUIRE_SIGNIN", "SALA_OWNER_EMAILS", "SALA_OWNER_IDENTITY_HEADER", "SALA_ACCOUNT_SOURCE", "SALA_BOARD_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    app = create_app(settings)
    return {"app": app, "client": TestClient(app, follow_redirects=False), "mp": monkeypatch, "dir": tmp_path}


def on(env, header=True):
    env["mp"].setenv("SALA_REQUIRE_SIGNIN", "1")
    if header:
        env["mp"].setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)


def as_(email):
    return {HEADER: email} if email else {}


def turned_away(r) -> bool:
    if r.request.method == "HEAD":   # no body to read
        return r.status_code == 401 and "location" not in r.headers
    return r.status_code == 401 and r.text == BODY and "location" not in r.headers and r.headers.get("content-type", "").startswith("text/plain")


def call(client, method, path, **kw):
    return client.request(method, path, **kw)


@pytest.mark.parametrize("group,method,path", ALL)
def test_off_by_default_no_route_is_refused_for_want_of_a_sign_in(env, group, method, path):
    assert not turned_away(call(env["client"], method, path)), (method, path)


@pytest.mark.parametrize("value", ["0", "false", "off", "no", "", "maybe"])
def test_a_value_that_is_not_on_leaves_the_guard_off(env, value):
    env["mp"].setenv("SALA_REQUIRE_SIGNIN", value)
    assert not turned_away(env["client"].get("/api/prefs"))


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "on", "Yes"])
def test_the_on_values(env, value):
    env["mp"].setenv("SALA_REQUIRE_SIGNIN", value)
    assert turned_away(env["client"].get("/api/prefs"))


def test_the_setting_is_read_from_sala_s_config_file_on_each_request(env):
    cfg = env["dir"] / "config"
    cfg.write_text("SALA_REQUIRE_SIGNIN=1\n")
    env["mp"].setenv("SALA_CONFIG", str(cfg))
    assert turned_away(env["client"].get("/api/prefs"))
    cfg.write_text("SALA_REQUIRE_SIGNIN=0\n")
    assert not turned_away(env["client"].get("/api/prefs"))


@pytest.mark.parametrize("group,method,path", ALL)
def test_on_with_no_identity_every_group_is_turned_away(env, group, method, path):
    on(env)
    r = call(env["client"], method, path)
    assert turned_away(r), (group, method, path, r.status_code)


@pytest.mark.parametrize("group,method,path", ALL)
def test_on_with_no_owner_list_and_no_identity_every_group_is_still_turned_away(env, group, method, path):
    on(env, header=False)   # SALA_OWNER_EMAILS unset: the owner check says "everyone", the guard must not
    assert turned_away(call(env["client"], method, path)), (group, method, path)


def test_an_unknown_path_and_an_unknown_method_are_turned_away_too(env):
    on(env)
    c = env["client"]
    assert turned_away(c.get("/no/such/route"))
    assert turned_away(c.request("PROPFIND", "/api/prefs"))
    assert turned_away(c.get("/static/../api/prefs"))


@pytest.mark.parametrize("method,path", ALLOWED_OPEN)
def test_on_the_allow_listed_requests_reach_their_own_handlers(env, method, path):
    on(env)
    r = call(env["client"], method, path)
    assert not turned_away(r), (method, path, r.status_code)


def test_the_app_sign_in_doors_keep_their_own_answers(env):
    on(env)
    c = env["client"]
    assert c.post("/app-signin/pickup", data={"code": "x", "verifier": "y"}).status_code == 400   # its own refusal, not the guard's 401
    assert c.get("/api/account").json()["email"] is None   # the page's "not signed in"


@pytest.mark.parametrize("method,path", [("POST", "/api/account"), ("DELETE", "/manifest.webmanifest"), ("GET", "/app-signin/pickup"),
                                         ("GET", "/app-signin/start"), ("GET", "/app-signin/signout"), ("POST", "/app-signin/verify"),
                                         ("GET", "/api/config"), ("GET", "/static/icons/icon-192.png/")])
def test_on_another_method_or_path_next_to_the_list_is_refused(env, method, path):
    on(env)
    assert turned_away(call(env["client"], method, path)), (method, path)


@pytest.mark.parametrize("group,method,path", [r for r in ALL if r[0] != "owner-only"])
def test_on_with_an_identity_the_route_is_served_by_its_own_handler(env, group, method, path):
    on(env)
    r = call(env["client"], method, path, headers=as_(DEMO))
    assert not turned_away(r), (group, method, path, r.status_code)


def test_on_with_an_identity_a_read_answers_with_its_content(env):
    on(env)
    r = env["client"].get("/api/prefs", headers=as_(DEMO))
    assert r.status_code == 200 and isinstance(r.json(), dict)


def test_a_gate_cookie_the_source_vouches_for_is_an_identity_and_the_answer_is_kept(env):
    env["mp"].setenv("SALA_REQUIRE_SIGNIN", "1")
    env["mp"].setenv("SALA_ACCOUNT_SOURCE", "http://127.0.0.1:9/oauth2/userinfo")
    asked = []

    def fetch(src, cookie):
        asked.append(cookie)
        return DEMO if cookie.endswith("=good-value") else None

    env["app"].state.account.fetch = fetch
    c = env["client"]
    good, bad = {"cookie": f"{GATE}=good-value"}, {"cookie": f"{GATE}=bad-value"}
    assert turned_away(c.get("/api/prefs", headers=bad))
    assert turned_away(c.get("/api/prefs"))
    for _ in range(3):
        assert not turned_away(c.get("/api/prefs", headers=good))
    assert asked.count(f"{GATE}=good-value") == 1, "the proxy is asked once per cookie, not once per request"


def test_an_owner_only_route_keeps_its_403_for_an_identity_that_is_not_the_owner(env):
    on(env)
    env["mp"].setenv("SALA_OWNER_EMAILS", DEMO)
    c = env["client"]
    r = c.get("/api/schedules", headers=as_(OTHER))
    assert r.status_code == 403 and r.text == "owner only"
    assert turned_away(c.get("/api/schedules"))
    assert c.get("/api/schedules", headers=as_(DEMO)).status_code not in (401, 403)


def test_a_websocket_with_no_identity_is_closed_before_it_is_accepted(env):
    from starlette.routing import WebSocketRoute

    accepted = []

    async def probe(ws):
        accepted.append(1)
        await ws.accept()
        await ws.send_text("hello")
        await ws.close()

    env["app"].router.routes.append(WebSocketRoute("/srv/u/probe", probe))
    on(env)
    c = env["client"]
    with pytest.raises(WebSocketDisconnect) as e:
        with c.websocket_connect("/srv/u/probe"):
            pass
    assert e.value.code == 1008 and not accepted
    with c.websocket_connect("/srv/u/probe", headers=as_(DEMO)) as ws:
        assert ws.receive_text() == "hello"
    env["mp"].delenv("SALA_REQUIRE_SIGNIN")
    with c.websocket_connect("/srv/u/probe") as ws:
        assert ws.receive_text() == "hello"


def test_a_failing_identity_lookup_never_passes_the_request_through(env):
    from starlette.applications import Starlette
    from starlette.middleware import Middleware
    from starlette.responses import PlainTextResponse

    env["mp"].setenv("SALA_REQUIRE_SIGNIN", "1")
    reached = []

    def broken(conn):
        raise RuntimeError("identity lookup failed")

    async def handler(request):
        reached.append(request.url.path)
        return PlainTextResponse("served")

    app = Starlette(routes=[Route("/srv/u/data", handler)], middleware=[Middleware(SG.SigninGuard, email_of=broken)])
    r = TestClient(app, follow_redirects=False, raise_server_exceptions=False).get("/srv/u/data")
    assert r.status_code in (401, 500)
    assert r.text != "served" and not reached


def _fill(path: str) -> str:
    return re.sub(r"\{[^}]*\}", lambda m: "1" if ":int" in m.group(0) else "x", path)


def _walk(routes, prefix=""):
    for r in routes:
        if isinstance(r, Mount):
            yield ("GET", prefix + r.path + "/probe.js")
        elif isinstance(r, WebSocketRoute):
            yield ("WEBSOCKET", prefix + _fill(r.path))
        elif isinstance(r, Route):
            for m in sorted(r.methods or {"GET"}):
                yield (m, prefix + _fill(r.path))


def test_every_route_of_the_app_is_refused_unsigned_unless_it_is_on_the_allow_list(env):
    on(env)
    c = env["client"]
    seen = list(_walk(env["app"].router.routes))
    assert len(seen) > 100, "the walk found the app's routes"
    open_ones, missed = [], []
    for method, path in seen:
        if method == "WEBSOCKET":
            continue
        r = c.request(method, path)
        if SG.is_allowed(method, path):
            open_ones.append((method, path))
        elif not turned_away(r):
            missed.append((method, path, r.status_code))
    assert not missed, f"routes the guard does not cover: {missed}"
    assert open_ones, "the walk reached the allow-listed routes"


def test_the_allow_list_is_exactly_the_documented_one():
    assert set(SG.ALLOWED) == {p for _, p in ALLOWED_OPEN}
    assert {p for p, ms in SG.ALLOWED.items() if "POST" in ms} == {"/app-signin/pickup", "/app-signin/nonce", "/app-signin/google", "/app-signin/link", "/oauth2/callback"}
    assert all(ms == ("POST",) for p, ms in SG.ALLOWED.items() if p.startswith("/app-signin/") and p not in ("/app-signin/verify", "/app-signin/link", "/app-signin/done"))
    assert SG.ALLOWED["/app-signin/link"] == ("GET", "POST")   # the emergency link's page and its one form
    assert not any(m in ("PUT", "PATCH", "DELETE") for ms in SG.ALLOWED.values() for m in ms)


HTML = {"accept": "text/html,application/xhtml+xml"}
BOARD = "https://board.example.test"


def test_a_script_call_gets_the_board_s_text_401(env):
    on(env)
    env["mp"].setenv("SALA_BOARD_URL", BOARD)
    r = env["client"].get("/api/prefs", headers={"accept": "application/json"})
    assert r.status_code == 401
    assert r.headers["content-type"] == "text/plain; charset=utf-8"
    assert r.content == b"signed out: open the board in the browser to sign in again"
    assert r.headers["cache-control"] == "no-store"
    assert "location" not in r.headers
    p = env["client"].post("/api/prefs", headers=HTML)   # not a GET: no redirect even for a browser's Accept
    assert p.status_code == 401 and "location" not in p.headers


def test_a_browser_navigation_is_sent_to_the_board_login_with_next(env):
    on(env)
    env["mp"].setenv("SALA_BOARD_URL", BOARD + "/home")
    r = env["client"].get("/s/demo-lane?tab=a b&x=1", headers=HTML)
    assert r.status_code == 302
    assert r.headers["location"] == BOARD + "/ui/login?next=%2Fs%2Fdemo-lane%3Ftab%3Da%2520b%26x%3D1"
    assert r.headers["cache-control"] == "no-store"


def test_the_login_is_a_relative_address_when_the_board_is_on_the_request_s_own_host(env):
    on(env)
    env["mp"].setenv("SALA_BOARD_URL", "https://testserver")
    r = env["client"].get("/chat", headers=HTML)
    assert r.status_code == 302 and r.headers["location"] == "/ui/login?next=%2Fchat"


@pytest.mark.parametrize("path", ["//evil.example/x", "///evil.example", "/\\evil.example", "/https://evil.example/x", "//", "/%2F%2Fevil.example"])
def test_next_never_leaves_the_site(env, path):
    from urllib.parse import parse_qs, urlsplit

    on(env)
    env["mp"].setenv("SALA_BOARD_URL", BOARD)
    r = env["client"].get(path, headers=HTML)
    assert r.status_code == 302
    u = urlsplit(r.headers["location"])
    assert (u.scheme, u.netloc, u.path) == ("https", "board.example.test", "/ui/login")
    nxt = parse_qs(u.query)["next"][0]
    assert nxt.startswith("/") and not nxt.startswith("//") and not nxt.startswith("/\\")
    assert "://" not in nxt.split("?")[0].split("/")[1]


def test_an_absolute_url_shaped_request_target_stays_a_path(env):
    from urllib.parse import parse_qs, urlsplit

    on(env)
    env["mp"].setenv("SALA_BOARD_URL", BOARD)
    r = env["client"].get("/?u=https://evil.example", headers=HTML)
    nxt = parse_qs(urlsplit(r.headers["location"]).query)["next"][0]
    assert nxt == "/?u=https://evil.example"   # inside the encoded value, so the board reads it as a query of a local path


def test_a_navigation_with_no_board_address_gets_the_text_401(env):
    on(env)
    r = env["client"].get("/", headers=HTML)
    assert turned_away(r)


def test_a_signed_in_navigation_is_served_and_the_guard_off_redirects_nothing(env):
    env["mp"].setenv("SALA_BOARD_URL", BOARD)
    off = env["client"].get("/api/prefs", headers=HTML)   # off by default
    assert off.status_code == 200 and "location" not in off.headers
    on(env)
    r = env["client"].get("/api/prefs", headers={**HTML, **as_(DEMO)})
    assert r.status_code == 200


def test_a_refusal_is_one_line_with_the_reason_the_route_and_the_time(env, caplog):
    on(env)
    caplog.set_level(logging.INFO, logger="sala_web")
    sent = {"Cookie": f"{GATE}=secret-cookie", "X-Forwarded-For": "192.0.2.7"}
    r = env["client"].get("/s/demo-lane?arg=secret-word", headers=sent)
    assert r.status_code == 401
    (line,) = [m for m in caplog.messages if m.startswith("sign-in refused")]
    stamp = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d \S+"
    assert re.fullmatch(r"sign-in refused: reason=no_identity route=/s/\{name:path\} time=" + stamp, line)
    caplog.clear()
    assert env["client"].get("/no/such/demo@example.test").status_code == 401
    (line,) = [m for m in caplog.messages if m.startswith("sign-in refused")]
    assert line.startswith("sign-in refused: reason=no_identity route=other time=")


def refusals(caplog) -> list[str]:
    return [r.getMessage().partition(" time=")[0] for r in caplog.records if r.name == "sala_web.refusals"]


def test_the_owner_wrapper_writes_one_line_when_it_refuses(env, caplog):
    """With no owner list and no guard the access gate stands aside; a proxy key then refuses a bare identity."""
    key = env["dir"] / "proxy.key"
    key.write_text("k" * 40 + "\n")
    key.chmod(0o600)
    env["mp"].setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    env["mp"].setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(key))
    caplog.set_level(logging.INFO, logger="sala_web.refusals")
    assert env["client"].get("/api/tty-auth", headers=as_(DEMO)).status_code == 403
    assert refusals(caplog) == ["sign-in refused: reason=not_owner route=/api/tty-auth"]


class Watcher:
    """An open stream's reader, to an install no board server decides for."""

    def __init__(self, signed_in: bool, owner: bool):
        self._signed_in, self._owner = signed_in, owner

    def gated(self):
        return False

    def signed_in(self, request):
        return self._signed_in

    def is_owner(self, request):
        return self._owner


@pytest.mark.parametrize("signed_in,reason", [(False, "no_identity"), (True, "not_owner")])
def test_an_open_stream_that_is_closed_writes_one_line(env, caplog, signed_in, reason):
    on(env)
    env["mp"].setenv("SALA_OWNER_EMAILS", DEMO)
    request = Request({"type": "http", "method": "GET", "path": "/api/stream", "query_string": b"", "headers": []})
    caplog.set_level(logging.INFO, logger="sala_web.refusals")
    assert routes_stream.admitted(Watcher(signed_in, owner=False), request) is False
    assert refusals(caplog) == [f"sign-in refused: reason={reason} route=/api/stream"]
