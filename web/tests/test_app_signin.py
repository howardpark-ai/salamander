"""The server half of the Android app's sign-in (appsignin.py, web/docs/spec/app-sign-in.md): a one-time code that carries the gate's cookie home.

The app is served in-process (starlette's TestClient) with sala's settings isolated in a temporary folder that pytest removes when a test ends; the
clock the codes and the rate limits read is a fake the test moves, so nothing sleeps. A client address is told apart by X-Forwarded-For, the way the
app reads it behind its proxy.

What a wrong answer costs: a code that works twice or after its minute (a stolen cookie), a start that issues without a gate cookie, a pickup that tells a guesser why it failed, a cookie or code in the log.

Not covered: the gate itself (the tailnet proxy and Cloudflare skip pickup, outside this repo), the app's Auth Tab, a real browser's cookie jar."""

from __future__ import annotations

import base64
import hashlib
import logging
import re
from urllib.parse import parse_qs, urlsplit

import pytest
from starlette.testclient import TestClient

from sala_web import appsignin as AS
from sala_web.app import create_app
from sala_web.config import Settings

VERIFIER = "v" * 43 + "-._~" + "A1" * 10
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()
STATE = "state-0123456789abcdef"
COOKIE = "__Host-sala_signin"
SECRET = "sess-ion-value_9f8e7d6c5b4a"
FORM = {"content-type": "application/x-www-form-urlencoded"}


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def client(tmp_path, monkeypatch, clock):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.delenv(AS.SCHEME_ENV, raising=False)
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "salastate",
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    app = create_app(settings)
    app.state.app_signin.clock = clock
    with TestClient(app) as c:
        yield c


def start(c, cookie: str | None = f"{COOKIE}={SECRET}", challenge=CHALLENGE, state=STATE):
    return c.get("/app-signin/start", params={"c": challenge, "s": state}, headers={"cookie": cookie} if cookie else {}, follow_redirects=False)


def code_of(r) -> str:
    assert r.status_code == 303, r.text
    return parse_qs(urlsplit(r.headers["location"]).query)["code"][0]


def pickup(c, code, verifier=VERIFIER, addr="203.0.113.1"):
    return c.post("/app-signin/pickup", data={"code": code, "verifier": verifier}, headers={**FORM, "x-forwarded-for": addr}, follow_redirects=False)


# --- start ----------------------------------------------------------------------------------------------------------------------------------

def test_start_goes_straight_back_to_the_app_with_no_page(client):
    r = start(client)
    assert r.status_code == 303 and r.content == b""
    assert r.headers["cache-control"] == "no-store"
    assert "access-control-allow-origin" not in r.headers


@pytest.mark.parametrize("c", ["", "short", CHALLENGE + "A", CHALLENGE[:-1], CHALLENGE[:-1] + "=", CHALLENGE[:-1] + "+", CHALLENGE[:-1] + '"', CHALLENGE[:-1] + "\n", CHALLENGE + "\n"])
def test_start_refuses_a_bad_challenge_and_issues_nothing(client, c):
    r = start(client, challenge=c)
    assert r.status_code == 400 and "location" not in r.headers
    assert client.app.state.app_signin._codes == {}


@pytest.mark.parametrize("s", ["", "a" * 15, "a" * 65, "a" * 15 + "/", "a" * 15 + " ", "a" * 15 + "<", "a" * 15 + "\n", STATE + "\n"])
def test_start_refuses_a_bad_state_and_issues_nothing(client, s):
    r = start(client, state=s)
    assert r.status_code == 400 and "location" not in r.headers
    assert client.app.state.app_signin._codes == {}


def test_start_accepts_the_state_length_limits(client):
    for s in ("a" * 16, "Z" * 64, "a-_" * 5 + "b"):
        assert start(client, state=s).status_code == 303


def test_start_without_either_is_400(client):
    assert client.get("/app-signin/start", headers={"cookie": f"{COOKIE}={SECRET}"}).status_code == 400
    assert client.get("/app-signin/start").status_code == 400


def test_start_without_a_gate_cookie_is_403_not_signed_in_and_issues_nothing(client):
    for cookie in (None, "theme=dark", "other=1; __Host-sala_signinX=1", "x__Host-sala_signin=1"):
        r = start(client, cookie=cookie)
        assert r.status_code == 403 and r.text == "not signed in" and r.headers["cache-control"] == "no-store"
        assert "location" not in r.headers
    assert client.app.state.app_signin._codes == {}


def test_start_takes_any_origin_since_the_code_is_no_use_without_the_verifier(client):
    r = client.get("/app-signin/start", params={"c": CHALLENGE, "s": STATE}, headers={"cookie": f"{COOKIE}={SECRET}", "origin": "https://elsewhere.example"}, follow_redirects=False)
    assert r.status_code == 303


def test_start_only_answers_get(client):
    for method in ("head", "post", "put", "delete", "patch", "options"):   # a HEAD must not take a slot either
        r = getattr(client, method)("/app-signin/start", params={"c": CHALLENGE, "s": STATE}, headers={"cookie": f"{COOKIE}={SECRET}"})
        assert r.status_code == 405 and r.headers["allow"] == "GET" and "location" not in r.headers
    assert client.app.state.app_signin._codes == {}


def test_a_start_redirects_to_the_app_with_a_code_and_the_state(client):
    r = start(client)
    assert r.status_code == 303
    assert r.headers["cache-control"] == "no-store"
    u = urlsplit(r.headers["location"])
    assert (u.scheme, u.netloc, u.path) == ("hp.ops.calltest.trial", "signin", "")
    q = parse_qs(u.query)
    assert q["state"] == [STATE] and len(q["code"]) == 1
    assert len(q["code"][0]) == 43 and re.fullmatch(r"[A-Za-z0-9_-]+", q["code"][0])   # 32 random bytes
    assert q["code"][0] != code_of(start(client))                                      # a fresh code each time
    assert not r.cookies and "set-cookie" not in r.headers


def test_the_scheme_is_a_constant_that_an_env_var_may_override(tmp_path, monkeypatch):
    assert AS.DEFAULT_SCHEME == "hp.ops.calltest.trial"
    for value, expected in (("my.app+x-1", "my.app+x-1"), ("Bad", AS.DEFAULT_SCHEME), ("1abc", AS.DEFAULT_SCHEME), ("ab", AS.DEFAULT_SCHEME),
                            ("a" * 62, AS.DEFAULT_SCHEME), ("a" * 61, "a" * 61), ("javascript:x", AS.DEFAULT_SCHEME), ("", AS.DEFAULT_SCHEME)):
        monkeypatch.setenv(AS.SCHEME_ENV, value)
        assert AS.AppSignin().scheme == expected
    monkeypatch.delenv(AS.SCHEME_ENV)
    assert AS.AppSignin().scheme == AS.DEFAULT_SCHEME


def test_the_code_goes_to_the_overridden_scheme(client, monkeypatch):
    client.app.state.app_signin.scheme = "my.app"
    assert start(client).headers["location"].startswith("my.app://signin?code=")


# --- pickup ---------------------------------------------------------------------------------------------------------------------------------

def test_start_then_pickup_sets_the_cookie_with_its_exact_attributes(client):
    code = code_of(start(client))
    r = pickup(client, code)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert r.headers["cache-control"] == "no-store"
    assert r.headers.get_list("set-cookie") == [f"{COOKIE}={SECRET}; Secure; HttpOnly; Path=/; SameSite=Lax; Max-Age=2592000"]
    assert "domain" not in r.headers["set-cookie"].lower()
    assert not [h for h in r.headers if h.lower().startswith("access-control")]


def test_a_split_cookie_comes_back_piece_by_piece_and_only_the_gate_cookies_are_kept(client):
    cookie = f"theme=dark; {COOKIE}_0=aaa; {COOKIE}_1=bbb; CF_Authorization=ccc; stray=1"
    r = pickup(client, code_of(start(client, cookie=cookie)))
    assert r.status_code == 303
    assert r.headers.get_list("set-cookie") == [f"{n}={v}; Secure; HttpOnly; Path=/; SameSite=Lax; Max-Age=2592000"
                                                for n, v in ((f"{COOKIE}_0", "aaa"), (f"{COOKIE}_1", "bbb"), ("CF_Authorization", "ccc"))]


def test_a_cookie_value_is_given_back_as_it_came(client):
    value = "eyJhbGciOi.JIUzI1NiJ9-_~=/+"
    r = pickup(client, code_of(start(client, cookie=f"{COOKIE}={value}")))
    assert r.headers.get_list("set-cookie")[0].startswith(f"{COOKIE}={value}; ")


def test_a_cookie_that_would_not_survive_a_header_is_left_out(client):
    assert start(client, cookie=f'{COOKIE}="a b"').status_code == 403
    assert start(client, cookie=f"{COOKIE}=a\\b").status_code == 403
    assert start(client, cookie=f"{COOKIE}=a,b").status_code == 403
    assert pickup(client, code_of(start(client, cookie=f"{COOKIE}=a=b=="))).headers["set-cookie"].startswith(f"{COOKIE}=a=b==; ")   # only the first = splits


def test_a_wrong_verifier_burns_the_code(client):
    code = code_of(start(client))
    r = pickup(client, code, verifier="w" * 43)
    assert r.status_code == 400 and r.text == "sign-in failed" and "set-cookie" not in r.headers
    r = pickup(client, code)   # the right one, too late
    assert r.status_code == 400 and r.text == "sign-in failed" and "set-cookie" not in r.headers


def test_a_malformed_verifier_burns_the_code_too(client):
    code = code_of(start(client))
    assert pickup(client, code, verifier="short").status_code == 400
    assert pickup(client, code).status_code == 400


def test_a_code_works_once(client):
    code = code_of(start(client))
    assert pickup(client, code).status_code == 303
    r = pickup(client, code)
    assert (r.status_code, r.text) == (400, "sign-in failed") and "set-cookie" not in r.headers


def test_a_code_lives_sixty_seconds(client, clock):
    live, late = code_of(start(client)), code_of(start(client))
    clock.now += 59.9
    assert pickup(client, live).status_code == 303
    clock.now += 0.2
    r = pickup(client, late)
    assert (r.status_code, r.text) == (400, "sign-in failed") and "set-cookie" not in r.headers


def test_every_failure_answers_the_same(client):
    code = code_of(start(client))
    answers = {(r.status_code, r.text, r.headers["cache-control"]) for r in (
        pickup(client, code, verifier="x" * 43, addr="203.0.113.1"),            # wrong verifier
        pickup(client, code, addr="203.0.113.2"),                               # gone
        pickup(client, "nope", addr="203.0.113.3"),                             # not a code
        pickup(client, "A" * 43, addr="203.0.113.4"),                           # never issued
        pickup(client, "A" * 43, verifier="bad", addr="203.0.113.5"),
        client.post("/app-signin/pickup", content=b"zzz", headers={"x-forwarded-for": "203.0.113.6"}),
    )}
    assert answers == {(400, "sign-in failed", "no-store")}


def test_pickup_wants_no_cookie_and_no_same_origin(client):
    code = code_of(start(client))
    r = client.post("/app-signin/pickup", data={"code": code, "verifier": VERIFIER}, headers={"origin": "https://elsewhere.example", "x-forwarded-for": "203.0.113.9"}, follow_redirects=False)
    assert r.status_code == 303


@pytest.mark.parametrize("method", ["get", "head", "put", "delete", "patch"])
def test_pickup_refuses_other_methods(client, method):
    r = getattr(client, method)("/app-signin/pickup")
    assert r.status_code == 405 and r.headers["cache-control"] == "no-store" and r.headers["allow"] == "POST"


def test_the_issue_route_is_gone(client):
    assert client.post("/app-signin/issue", data={"c": CHALLENGE, "s": STATE}, headers={"cookie": f"{COOKIE}={SECRET}", "origin": "http://testserver"}).status_code == 404


def test_a_get_with_the_right_fields_does_not_pick_up(client):
    code = code_of(start(client))
    r = client.get("/app-signin/pickup", params={"code": code, "verifier": VERIFIER})
    assert r.status_code == 405 and "set-cookie" not in r.headers
    assert pickup(client, code).status_code == 303   # the code was not touched


def test_options_gets_no_cors_answer(client):
    r = client.options("/app-signin/pickup", headers={"origin": "https://elsewhere.example", "access-control-request-method": "POST"})
    assert r.status_code == 405 and not [h for h in r.headers if h.lower().startswith("access-control")]


# --- the cap and the rate limits ------------------------------------------------------------------------------------------------------------

def test_twenty_codes_may_be_live_and_the_next_is_429(client, clock):
    codes = [code_of(start(client)) for _ in range(20)]
    assert len(set(codes)) == 20
    r = start(client)
    assert r.status_code == 429 and "location" not in r.headers
    assert pickup(client, codes[0]).status_code == 303          # a freed place...
    assert start(client).status_code == 303                     # ...is taken again
    assert start(client).status_code == 429


def test_expired_codes_are_swept_before_the_cap_is_counted(client, clock):
    for _ in range(20):
        code_of(start(client))
    clock.now += 61
    assert start(client).status_code == 303
    assert len(client.app.state.app_signin._codes) == 1


def test_one_client_gets_five_attempts_a_minute(client, clock):
    for _ in range(5):
        assert pickup(client, "A" * 43, addr="198.51.100.1").status_code == 400
    r = pickup(client, "A" * 43, addr="198.51.100.1")
    assert r.status_code == 429 and r.headers["cache-control"] == "no-store"
    assert pickup(client, "A" * 43, addr="198.51.100.2").status_code == 400    # another client is not slowed
    clock.now += 60.1
    assert pickup(client, "A" * 43, addr="198.51.100.1").status_code == 400


def test_a_limited_attempt_touches_no_code(client):
    code = code_of(start(client))
    for _ in range(5):
        pickup(client, "A" * 43, addr="198.51.100.1")
    assert pickup(client, code, addr="198.51.100.1").status_code == 429
    assert pickup(client, code, addr="198.51.100.2").status_code == 303        # still there


def test_the_process_gets_a_hundred_and_twenty_attempts_a_minute(client, clock):
    for i in range(120):
        assert pickup(client, "A" * 43, addr=f"192.0.2.{i}").status_code == 400
    clock.now += 30
    code = code_of(start(client))
    assert pickup(client, code, addr="192.0.2.200").status_code == 429
    assert AS.GLOBAL_PER_MIN == 120 and AS.CLIENT_PER_MIN == 5
    clock.now += 30.1
    assert pickup(client, code, addr="192.0.2.200").status_code == 303


def test_a_process_limited_attempt_touches_no_code(client):
    code = code_of(start(client))
    for i in range(120):
        pickup(client, "A" * 43, addr=f"192.0.2.{i}")
    assert pickup(client, code, addr="192.0.2.250").status_code == 429
    s = client.app.state.app_signin
    assert len(s._codes) == 1                                    # the code is still stored, nothing was looked up


@pytest.mark.parametrize("c, s", [(CHALLENGE[:-1] + "\n", STATE), (CHALLENGE + "\n", STATE), (CHALLENGE, STATE + "\n"), (CHALLENGE, "a" * 15 + "\n")])
def test_start_refuses_a_trailing_newline_in_c_or_s(client, c, s):
    r = start(client, challenge=c, state=s)
    assert r.status_code == 400 and "location" not in r.headers


@pytest.mark.parametrize("field", ["code", "verifier"])
def test_pickup_refuses_a_trailing_newline_in_code_or_verifier(client, field):
    code = code_of(start(client))
    fields = {"code": code, "verifier": VERIFIER}
    fields[field] = fields[field][:-1] + "\n" if field == "code" else fields[field] + "\n"
    r = client.post("/app-signin/pickup", data=fields, headers={**FORM, "x-forwarded-for": "203.0.113.1"}, follow_redirects=False)
    assert (r.status_code, r.text) == (400, "sign-in failed") and "set-cookie" not in r.headers


def test_the_client_is_the_right_most_forwarded_address_else_the_peer(client):
    h = {**FORM, "x-forwarded-for": "6.6.6.6, 203.0.113.33"}
    for _ in range(5):
        client.post("/app-signin/pickup", data={"code": "A" * 43, "verifier": VERIFIER}, headers=h)
    # a client that prepends its own entries is still counted by the proxy's
    r = client.post("/app-signin/pickup", data={"code": "A" * 43, "verifier": VERIFIER}, headers={**FORM, "x-forwarded-for": "7.7.7.7, 203.0.113.33"})
    assert r.status_code == 429
    for _ in range(5):                                               # no header: the peer's address, one bucket
        assert client.post("/app-signin/pickup", data={"code": "A" * 43, "verifier": VERIFIER}, headers=FORM).status_code in (400, 429)


def test_the_client_table_stays_bounded(client, clock):
    s = client.app.state.app_signin
    for i in range(AS.MAX_CLIENTS + 50):
        clock.now += 7        # one attempt every 7 s stays far under both limits
        s.allow(f"c{i}")
    assert len(s._by_client) <= AS.MAX_CLIENTS + 1


# --- the log --------------------------------------------------------------------------------------------------------------------------------

def test_the_log_holds_no_cookie_value_and_no_code(client, caplog):
    caplog.set_level(logging.DEBUG)
    cookie = f"{COOKIE}_0=firsthalf-{SECRET}; {COOKIE}_1=secondhalf-{SECRET}"
    code = code_of(start(client, cookie=cookie))
    start(client, challenge="bad", cookie=cookie)
    start(client, cookie=None)
    pickup(client, code, verifier="w" * 43)
    pickup(client, code)
    ok = code_of(start(client, cookie=cookie))
    assert pickup(client, ok).status_code == 303
    pickup(client, "A" * 43, addr="203.0.113.99")
    ours = [r for r in caplog.records if r.name == "sala_web"]   # not the test client's own httpx line, which echoes the request URL it sent
    text = "\n".join(r.getMessage() for r in ours)
    for secret in (SECRET, "firsthalf", "secondhalf", code, ok, VERIFIER, CHALLENGE, STATE):
        assert secret not in text
    mine = [r.getMessage() for r in caplog.records if r.getMessage().startswith("app-signin: ")]
    assert "app-signin: issued" in mine and "app-signin: picked up" in mine
    assert all(re.fullmatch(r"app-signin: (issued|picked up|refused: [a-z ]+)", m) for m in mine), mine


# --- nothing else moved -----------------------------------------------------------------------------------------------------------------------

def test_the_two_paths_are_the_only_new_routes_and_nothing_stores_to_disk(client, tmp_path):
    code_of(start(client))
    written = [p for p in tmp_path.rglob("*") if p.is_file() and SECRET in p.read_text(errors="ignore")]
    assert written == []
    paths = {r.path for r in client.app.routes if r.path.startswith("/app-signin")}
    assert paths == {"/app-signin/start", "/app-signin/pickup", "/app-signin/done",
                     "/app-signin/nonce", "/app-signin/google", "/app-signin/verify",
                     "/app-signin/signout",   # these four are appgoogle.py's
                     "/app-signin/link"}   # routes_emergency.py's


# --- the board's relay signs the owner in (proxy key + identity header, no cookie) -------------------------------------------------------------

OWNER = "owner@example.test"
STRANGER = "stranger@example.test"
PROXY_KEY = "proxy-key-sentinel-0001"
APP_SECRET = b"app-secret-sentinel-" + b"k" * 30
IDENT = "X-Forwarded-User"
KEY_HEADER = "X-Stackshot-Proxy-Key"


@pytest.fixture
def board(tmp_path, monkeypatch, clock):
    """The app with the app's own sign-in on, the owner list and the proxy key set, as on a box behind the board's relay."""
    d = tmp_path / "conf"
    d.mkdir()
    (d / "client").write_text("client-id.example.invalid\n")
    (d / "allowed").write_text(f"{OWNER}\n{STRANGER}\n")
    (d / "secret").write_bytes(APP_SECRET + b"\n")
    (d / "key").write_text(PROXY_KEY + "\n")
    for name, value in (("SALA_APP_GOOGLE_CLIENT_ID_FILE", d / "client"), ("SALA_APP_ALLOWED_EMAILS_FILE", d / "allowed"),
                        ("SALA_APP_SESSION_SECRET_FILE", d / "secret"), ("SALA_TRUSTED_PROXY_KEY_FILE", d / "key")):
        monkeypatch.setenv(name, str(value))
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)           # STRANGER is on the app's list but not an owner
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", IDENT)
    monkeypatch.delenv("SALA_TRUSTED_PROXY_KEY_HEADER", raising=False)
    from sala_web import owner as OW
    OW._key_cache.clear()
    OW._key_warned.clear()
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.delenv(AS.SCHEME_ENV, raising=False)
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "salastate",
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    app = create_app(settings)
    app.state.app_signin.clock = clock
    app.state.app_google.clock = clock
    with TestClient(app) as c:
        yield c


def relay(email=OWNER, key=PROXY_KEY):
    h = {}
    if email is not None:
        h[IDENT] = email
    if key is not None:
        h[KEY_HEADER] = key
    return h


def board_start(c, headers):
    return c.get("/app-signin/start", params={"c": CHALLENGE, "s": STATE}, headers=headers, follow_redirects=False)


def test_the_relay_starts_and_picks_up_and_gets_the_apps_own_cookie(board, clock):
    from sala_web import appgoogle as AG
    code = code_of(board_start(board, relay()))
    r = pickup(board, code)
    assert r.status_code == 303 and r.headers["location"] == "/"
    cookies = r.headers.get_list("set-cookie")
    assert len(cookies) == 1
    name_value, *attrs = [p.strip() for p in cookies[0].split(";")]
    name, _, value = name_value.partition("=")
    assert name == "__Host-sala_app"
    assert attrs == ["Secure", "HttpOnly", "Path=/", "SameSite=Lax", "Max-Age=2592000"]
    assert "domain" not in cookies[0].lower()
    assert board.app.state.app_google.email_of_cookie(value) == OWNER       # what the app's hasSession check (verify) accepts
    ok = board.get("/app-signin/verify", headers={"cookie": f"__Host-sala_app={value}"})
    assert ok.status_code == 200 and ok.headers["x-auth-request-email"] == OWNER
    assert AG.cookie_value(f"__Host-sala_app={value}") == value


def test_the_relays_code_still_works_once_and_only_with_the_verifier(board):
    code = code_of(board_start(board, relay()))
    assert pickup(board, code, verifier="w" * 43).status_code == 400
    assert pickup(board, code).status_code == 400


@pytest.mark.parametrize("headers, why", [
    ({IDENT: OWNER}, "the identity header with no key"),
    (relay(key="wrong-key"), "a wrong key"),
    (relay(email=STRANGER), "an identity that is not an owner"),
    (relay(email="nobody@example.test"), "an identity on neither list"),
    ({KEY_HEADER: PROXY_KEY}, "a right key with no identity"),
    ({}, "nothing"),
])
def test_the_relay_is_refused_the_way_a_missing_cookie_is(board, headers, why):
    r = board_start(board, headers)
    assert (r.status_code, r.text) == (403, "not signed in"), why
    assert "location" not in r.headers and board.app.state.app_signin._codes == {}


def test_a_wrong_key_on_the_key_door_is_refused_before_the_route(board):
    r = board_start(board, {**relay(key="wrong-key"), "x-sala-door": "key"})
    assert r.status_code == 401 and board.app.state.app_signin._codes == {}


def test_a_request_on_the_public_address_cannot_use_the_header(board):
    # the public address carries no key: a client-written identity header gets nothing, with or without a client-written door header
    for extra in ({}, {"x-sala-door": "key"}):
        assert board_start(board, {IDENT: OWNER, **extra}).status_code in (401, 403)
    assert board.app.state.app_signin._codes == {}


def test_a_key_with_the_proxy_key_setting_off_is_refused(board, monkeypatch):
    monkeypatch.delenv("SALA_TRUSTED_PROXY_KEY_FILE")
    assert board_start(board, relay()).status_code == 403


def test_an_owner_taken_off_the_apps_list_is_refused(board, tmp_path):
    (tmp_path / "conf" / "allowed").write_text(f"{STRANGER}\n")
    assert board_start(board, relay()).status_code == 403


def test_the_app_sign_in_off_refuses_the_relay(board, monkeypatch):
    board.app.state.app_google._configured = False
    assert board_start(board, relay()).status_code == 403


def test_the_cookie_flow_is_unchanged_on_a_board_box(board):
    r = pickup(board, code_of(start(board)))
    assert r.headers.get_list("set-cookie") == [f"{COOKIE}={SECRET}; Secure; HttpOnly; Path=/; SameSite=Lax; Max-Age=2592000"]


def test_a_gate_cookie_wins_over_the_relay_headers(board):
    r = pickup(board, code_of(board_start(board, {**relay(), "cookie": f"{COOKIE}={SECRET}"})))
    assert r.headers.get_list("set-cookie") == [f"{COOKIE}={SECRET}; Secure; HttpOnly; Path=/; SameSite=Lax; Max-Age=2592000"]


def test_the_relay_path_logs_no_key_cookie_or_code(board, caplog):
    caplog.set_level(logging.DEBUG)
    code = code_of(board_start(board, relay()))
    board_start(board, relay(key="wrong-key-sentinel"))
    board_start(board, relay(email=STRANGER))
    r = pickup(board, code)
    minted = r.headers["set-cookie"].split(";")[0].partition("=")[2]
    pickup(board, code)
    ours = [x for x in caplog.records if x.name.startswith("sala_web")]
    text = "\n".join(x.getMessage() for x in ours)
    for secret in (PROXY_KEY, "wrong-key-sentinel", APP_SECRET.decode(), minted, minted.split(".")[0], code, VERIFIER, CHALLENGE, STATE):
        assert secret not in text
    mine = [x.getMessage() for x in caplog.records if x.getMessage().startswith("app-signin: ")]
    assert all(re.fullmatch(r"app-signin: (issued|picked up|refused: [a-z ]+)", m) for m in mine), mine


# --- the return as a verified app link ---------------------------------------------------------------

CERT = ":".join(["AB"] * 32)
LINK_BASE = "https://sala.example.test"


@pytest.fixture
def app_link(monkeypatch):
    monkeypatch.setenv("SALA_APP_LINK_URL", LINK_BASE)
    monkeypatch.setenv("SALA_APP_LINK_CERT_SHA256", CERT.lower())


def start_link(c, r="link"):
    headers = {"cookie": f"{COOKIE}={SECRET}"}
    params = {"c": CHALLENGE, "s": STATE, "r": r}
    return c.get("/app-signin/start", params=params, headers=headers, follow_redirects=False)


def test_a_start_that_asks_for_the_link_returns_to_it_and_the_code_picks_up(client, app_link):
    r = start_link(client)
    assert r.status_code == 303 and r.headers["cache-control"] == "no-store"
    u = urlsplit(r.headers["location"])
    # no query and no other path: nothing a server would be sent
    assert (u.scheme, u.netloc, u.path, u.query) == ("https", "sala.example.test", "/app-signin/done", "")
    q = parse_qs(u.fragment)
    assert q["state"] == [STATE]
    assert pickup(client, q["code"][0]).status_code == 303


def test_a_start_that_does_not_ask_still_gets_the_scheme_with_links_set_up(client, app_link):
    assert start(client).headers["location"].startswith("hp.ops.calltest.trial://signin?code=")


@pytest.mark.parametrize("name,value", [("SALA_APP_LINK_URL", ""), ("SALA_APP_LINK_URL", "http://sala.example.test"),
                                        ("SALA_APP_LINK_URL", "https://sala.example.test/?x=1"),
                                        ("SALA_APP_LINK_URL", "https://a@sala.example.test"),
                                        ("SALA_APP_LINK_CERT_SHA256", ""), ("SALA_APP_LINK_CERT_SHA256", "AB:CD"),
                                        ("SALA_APP_LINK_PACKAGE", "not a package")])
def test_a_link_that_is_not_set_up_is_refused_with_no_code_and_never_the_scheme(
        client, app_link, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    r = start_link(client)
    assert r.status_code == 400 and r.text == "app link not set up" and "location" not in r.headers
    assert client.app.state.app_signin._codes == {}


@pytest.mark.parametrize("r", ["", "scheme", "Link"])
def test_an_unknown_return_is_a_bad_request(client, app_link, r):
    assert start_link(client, r=r).status_code == 400
    assert client.app.state.app_signin._codes == {}


def test_assetlinks_names_the_app_and_its_certificate(client, app_link):
    r = client.get("/.well-known/assetlinks.json", follow_redirects=False)
    assert r.status_code == 200 and r.headers["content-type"] == "application/json"
    assert r.json() == [{"relation": ["delegate_permission/common.handle_all_urls"],
                         "target": {"namespace": "android_app", "package_name": "hp.ops.calltest",
                                    "sha256_cert_fingerprints": [CERT]}}]


def test_assetlinks_is_404_until_a_certificate_is_set(client):
    assert client.get("/.well-known/assetlinks.json", follow_redirects=False).status_code == 404


def test_the_page_for_a_browser_that_stayed_shows_nothing_it_was_given(client, app_link):
    code = "c" * 43
    # even a code sent in the query is not echoed
    r = client.get("/app-signin/done", params={"code": code, "state": STATE})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert code not in r.text and STATE not in r.text and "<a " not in r.text and "<script" not in r.text
    assert r.headers["cache-control"] == "no-store" and r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["content-security-policy"] == "default-src 'none'" and "set-cookie" not in r.headers


# --- the scheme return turned off --------------------------------------------------------------------

@pytest.mark.parametrize("value", ["1", "true", "on", "Yes"])
def test_link_only_gives_a_start_with_anyone_elses_challenge_no_code_on_the_scheme(
        client, app_link, monkeypatch, value):
    monkeypatch.setenv("SALA_APP_SIGNIN_LINK_ONLY", value)
    # not the app's verifier
    foreign = base64.urlsafe_b64encode(hashlib.sha256(b"w" * 43).digest()).rstrip(b"=").decode()
    r = start(client, challenge=foreign, state="state-chosen-by-another")
    assert r.status_code == 400 and r.text == "update the app to sign in" and "location" not in r.headers
    assert client.app.state.app_signin._codes == {}


def test_link_only_still_returns_to_the_link(client, app_link, monkeypatch):
    monkeypatch.setenv("SALA_APP_SIGNIN_LINK_ONLY", "1")
    assert start_link(client).headers["location"].startswith(LINK_BASE + "/app-signin/done#code=")


def test_link_only_with_links_not_set_up_issues_nothing_either_way(client, monkeypatch):
    monkeypatch.setenv("SALA_APP_SIGNIN_LINK_ONLY", "1")
    assert start(client).status_code == 400 and start_link(client).status_code == 400
    assert client.app.state.app_signin._codes == {}


@pytest.mark.parametrize("value", ["", "0", "false", "no", "off"])
def test_the_scheme_return_stays_while_link_only_is_off(client, monkeypatch, value):
    monkeypatch.setenv("SALA_APP_SIGNIN_LINK_ONLY", value)
    assert start(client).headers["location"].startswith("hp.ops.calltest.trial://signin?code=")
