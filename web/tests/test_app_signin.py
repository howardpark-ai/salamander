"""The server half of the Android app's sign-in (appsignin.py, web/readme/215-the-app-sign-in.md): a one-time code that carries the gate's cookie home.

The app is served in-process (starlette's TestClient) with sala's settings isolated in a temporary folder that pytest removes when a test ends; the
clock the codes and the rate limits read is a fake the test moves, so nothing sleeps. A client address is told apart by X-Forwarded-For, the way the
app reads it behind its proxy.

What a wrong answer costs: a code that works twice or after its minute (a stolen cookie), a button-less page that signs in on a stranger's link, a
cross-site form that issues a code, a pickup that tells a guesser why it failed, a cookie or code in the log.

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
SAME = {"origin": "http://testserver"}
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


def issue(c, cookie: str | None = f"{COOKIE}={SECRET}", challenge=CHALLENGE, state=STATE, headers=SAME, **fields):
    h = {**FORM, **headers}
    if cookie:
        h["cookie"] = cookie
    data = {"c": challenge, "s": state, **fields}
    return c.post("/app-signin/issue", data=data, headers=h, follow_redirects=False)


def code_of(r) -> str:
    assert r.status_code == 303, r.text
    return parse_qs(urlsplit(r.headers["location"]).query)["code"][0]


def pickup(c, code, verifier=VERIFIER, addr="203.0.113.1"):
    return c.post("/app-signin/pickup", data={"code": code, "verifier": verifier}, headers={**FORM, "x-forwarded-for": addr}, follow_redirects=False)


# --- the page -------------------------------------------------------------------------------------------------------------------------------

def test_start_is_a_page_with_one_post_form_and_one_button(client):
    r = client.get(f"/app-signin/start?c={CHALLENGE}&s={STATE}")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    assert "<title>Sign in the sala app</title>" in r.text
    assert len(re.findall(r"<form\b", r.text)) == 1 and 'method="post"' in r.text and 'action="/app-signin/issue"' in r.text
    assert f'name="c" value="{CHALLENGE}"' in r.text and f'name="s" value="{STATE}"' in r.text
    assert len(re.findall(r"<button\b", r.text)) == 1 and ">Sign in the app</button>" in r.text
    assert "<script" not in r.text
    assert "viewport" in r.text and "prefers-color-scheme: dark" in r.text   # readable at phone width, both palettes written out
    assert r.headers["x-frame-options"] == "DENY"
    assert "access-control-allow-origin" not in r.headers


@pytest.mark.parametrize("c", ["", "short", CHALLENGE + "A", CHALLENGE[:-1], CHALLENGE[:-1] + "=", CHALLENGE[:-1] + "+", CHALLENGE[:-1] + '"', CHALLENGE[:-1] + "\n", CHALLENGE + "\n"])
def test_start_refuses_a_bad_challenge(client, c):
    assert client.get("/app-signin/start", params={"c": c, "s": STATE}).status_code == 400


@pytest.mark.parametrize("s", ["", "a" * 15, "a" * 65, "a" * 15 + "/", "a" * 15 + " ", "a" * 15 + "<", "a" * 15 + "\n", STATE + "\n"])
def test_start_refuses_a_bad_state(client, s):
    assert client.get("/app-signin/start", params={"c": CHALLENGE, "s": s}).status_code == 400


def test_start_accepts_the_state_length_limits(client):
    for s in ("a" * 16, "Z" * 64, "a-_" * 5 + "b"):
        assert client.get("/app-signin/start", params={"c": CHALLENGE, "s": s}).status_code == 200


def test_start_without_either_is_400(client):
    assert client.get("/app-signin/start").status_code == 400


# --- issue ----------------------------------------------------------------------------------------------------------------------------------

def test_issue_without_a_gate_cookie_is_403_not_signed_in(client):
    for cookie in (None, "theme=dark", "other=1; __Host-sala_signinX=1", "x__Host-sala_signin=1"):
        r = issue(client, cookie=cookie)
        assert r.status_code == 403 and r.text == "not signed in"
        assert "location" not in r.headers


@pytest.mark.parametrize("headers", [
    {"origin": "https://evil.example"},
    {"origin": "http://testserver.evil.example"},
    {"origin": "null"},
    {},
    {"sec-fetch-site": "cross-site"},
    {"sec-fetch-site": "same-site"},
    {"origin": "https://evil.example", "sec-fetch-site": "cross-site"},
])
def test_issue_across_origins_is_403(client, headers):
    r = issue(client, headers=headers)
    assert r.status_code == 403
    assert "location" not in r.headers


def test_issue_takes_sec_fetch_site_same_origin_when_there_is_no_origin(client):
    assert issue(client, headers={"sec-fetch-site": "same-origin"}).status_code == 303


@pytest.mark.parametrize("fields", [{"challenge": "x" * 42}, {"challenge": "x" * 44}, {"challenge": "x" * 42 + "!"}, {"state": "a" * 15}, {"state": "a" * 65}, {"state": "a b" * 6}])
def test_issue_checks_the_fields_after_the_cookie(client, fields):
    assert issue(client, **fields).status_code == 400


def test_issue_with_a_body_that_is_not_a_form_is_400(client):
    r = client.post("/app-signin/issue", content=b'{"c": "x"}', headers={"content-type": "application/json", "cookie": f"{COOKIE}={SECRET}", **SAME})
    assert r.status_code == 400


def test_issue_redirects_to_the_app_with_a_code_and_the_state(client):
    r = issue(client)
    assert r.status_code == 303
    assert r.headers["cache-control"] == "no-store"
    u = urlsplit(r.headers["location"])
    assert (u.scheme, u.netloc, u.path) == ("hp.ops.calltest.trial", "signin", "")
    q = parse_qs(u.query)
    assert q["state"] == [STATE] and len(q["code"]) == 1
    assert len(q["code"][0]) == 43 and re.fullmatch(r"[A-Za-z0-9_-]+", q["code"][0])   # 32 random bytes
    assert q["code"][0] != code_of(issue(client))                                      # a fresh code each time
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
    assert issue(client).headers["location"].startswith("my.app://signin?code=")


# --- pickup ---------------------------------------------------------------------------------------------------------------------------------

def test_issue_then_pickup_sets_the_cookie_with_its_exact_attributes(client):
    code = code_of(issue(client))
    r = pickup(client, code)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert r.headers["cache-control"] == "no-store"
    assert r.headers.get_list("set-cookie") == [f"{COOKIE}={SECRET}; Secure; HttpOnly; Path=/; SameSite=Lax; Max-Age=2592000"]
    assert "domain" not in r.headers["set-cookie"].lower()
    assert not [h for h in r.headers if h.lower().startswith("access-control")]


def test_a_split_cookie_comes_back_piece_by_piece_and_only_the_gate_cookies_are_kept(client):
    cookie = f"theme=dark; {COOKIE}_0=aaa; {COOKIE}_1=bbb; CF_Authorization=ccc; stray=1"
    r = pickup(client, code_of(issue(client, cookie=cookie)))
    assert r.status_code == 303
    assert r.headers.get_list("set-cookie") == [f"{n}={v}; Secure; HttpOnly; Path=/; SameSite=Lax; Max-Age=2592000"
                                                for n, v in ((f"{COOKIE}_0", "aaa"), (f"{COOKIE}_1", "bbb"), ("CF_Authorization", "ccc"))]


def test_a_cookie_value_is_given_back_as_it_came(client):
    value = "eyJhbGciOi.JIUzI1NiJ9-_~=/+"
    r = pickup(client, code_of(issue(client, cookie=f"{COOKIE}={value}")))
    assert r.headers.get_list("set-cookie")[0].startswith(f"{COOKIE}={value}; ")


def test_a_cookie_that_would_not_survive_a_header_is_left_out(client):
    assert issue(client, cookie=f'{COOKIE}="a b"').status_code == 403
    assert issue(client, cookie=f"{COOKIE}=a\\b").status_code == 403
    assert issue(client, cookie=f"{COOKIE}=a,b").status_code == 403
    assert pickup(client, code_of(issue(client, cookie=f"{COOKIE}=a=b=="))).headers["set-cookie"].startswith(f"{COOKIE}=a=b==; ")   # only the first = splits


def test_a_wrong_verifier_burns_the_code(client):
    code = code_of(issue(client))
    r = pickup(client, code, verifier="w" * 43)
    assert r.status_code == 400 and r.text == "sign-in failed" and "set-cookie" not in r.headers
    r = pickup(client, code)   # the right one, too late
    assert r.status_code == 400 and r.text == "sign-in failed" and "set-cookie" not in r.headers


def test_a_malformed_verifier_burns_the_code_too(client):
    code = code_of(issue(client))
    assert pickup(client, code, verifier="short").status_code == 400
    assert pickup(client, code).status_code == 400


def test_a_code_works_once(client):
    code = code_of(issue(client))
    assert pickup(client, code).status_code == 303
    r = pickup(client, code)
    assert (r.status_code, r.text) == (400, "sign-in failed") and "set-cookie" not in r.headers


def test_a_code_lives_sixty_seconds(client, clock):
    live, late = code_of(issue(client)), code_of(issue(client))
    clock.now += 59.9
    assert pickup(client, live).status_code == 303
    clock.now += 0.2
    r = pickup(client, late)
    assert (r.status_code, r.text) == (400, "sign-in failed") and "set-cookie" not in r.headers


def test_every_failure_answers_the_same(client):
    code = code_of(issue(client))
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
    code = code_of(issue(client))
    r = client.post("/app-signin/pickup", data={"code": code, "verifier": VERIFIER}, headers={"origin": "https://elsewhere.example", "x-forwarded-for": "203.0.113.9"}, follow_redirects=False)
    assert r.status_code == 303


@pytest.mark.parametrize("method", ["get", "head", "put", "delete", "patch"])
def test_pickup_and_issue_refuse_other_methods(client, method):
    for path in ("/app-signin/pickup", "/app-signin/issue"):
        r = getattr(client, method)(path)
        assert r.status_code == 405 and r.headers["cache-control"] == "no-store" and r.headers["allow"] == "POST"


def test_a_get_with_the_right_fields_does_not_pick_up(client):
    code = code_of(issue(client))
    r = client.get("/app-signin/pickup", params={"code": code, "verifier": VERIFIER})
    assert r.status_code == 405 and "set-cookie" not in r.headers
    assert pickup(client, code).status_code == 303   # the code was not touched


def test_options_gets_no_cors_answer(client):
    r = client.options("/app-signin/pickup", headers={"origin": "https://elsewhere.example", "access-control-request-method": "POST"})
    assert r.status_code == 405 and not [h for h in r.headers if h.lower().startswith("access-control")]


# --- the cap and the rate limits ------------------------------------------------------------------------------------------------------------

def test_twenty_codes_may_be_live_and_the_next_is_429(client, clock):
    codes = [code_of(issue(client)) for _ in range(20)]
    assert len(set(codes)) == 20
    r = issue(client)
    assert r.status_code == 429 and "location" not in r.headers
    assert pickup(client, codes[0]).status_code == 303          # a freed place...
    assert issue(client).status_code == 303                     # ...is taken again
    assert issue(client).status_code == 429


def test_expired_codes_are_swept_before_the_cap_is_counted(client, clock):
    for _ in range(20):
        code_of(issue(client))
    clock.now += 61
    assert issue(client).status_code == 303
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
    code = code_of(issue(client))
    for _ in range(5):
        pickup(client, "A" * 43, addr="198.51.100.1")
    assert pickup(client, code, addr="198.51.100.1").status_code == 429
    assert pickup(client, code, addr="198.51.100.2").status_code == 303        # still there


def test_the_process_gets_a_hundred_and_twenty_attempts_a_minute(client, clock):
    for i in range(120):
        assert pickup(client, "A" * 43, addr=f"192.0.2.{i}").status_code == 400
    clock.now += 30
    code = code_of(issue(client))
    assert pickup(client, code, addr="192.0.2.200").status_code == 429
    assert AS.GLOBAL_PER_MIN == 120 and AS.CLIENT_PER_MIN == 5
    clock.now += 30.1
    assert pickup(client, code, addr="192.0.2.200").status_code == 303


def test_a_process_limited_attempt_touches_no_code(client):
    code = code_of(issue(client))
    for i in range(120):
        pickup(client, "A" * 43, addr=f"192.0.2.{i}")
    assert pickup(client, code, addr="192.0.2.250").status_code == 429
    s = client.app.state.app_signin
    assert len(s._codes) == 1                                    # the code is still stored, nothing was looked up


@pytest.mark.parametrize("c, s", [(CHALLENGE[:-1] + "\n", STATE), (CHALLENGE + "\n", STATE), (CHALLENGE, STATE + "\n"), (CHALLENGE, "a" * 15 + "\n")])
def test_issue_refuses_a_trailing_newline_in_c_or_s(client, c, s):
    r = issue(client, challenge=c, state=s)
    assert r.status_code == 400 and "location" not in r.headers


@pytest.mark.parametrize("field", ["code", "verifier"])
def test_pickup_refuses_a_trailing_newline_in_code_or_verifier(client, field):
    code = code_of(issue(client))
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
    code = code_of(issue(client, cookie=cookie))
    issue(client, headers={"origin": "https://evil.example"}, cookie=cookie)
    issue(client, cookie=None)
    pickup(client, code, verifier="w" * 43)
    pickup(client, code)
    ok = code_of(issue(client, cookie=cookie))
    assert pickup(client, ok).status_code == 303
    pickup(client, "A" * 43, addr="203.0.113.99")
    text = "\n".join(r.getMessage() for r in caplog.records) + caplog.text
    for secret in (SECRET, "firsthalf", "secondhalf", code, ok, VERIFIER, CHALLENGE, STATE):
        assert secret not in text
    mine = [r.getMessage() for r in caplog.records if r.getMessage().startswith("app-signin: ")]
    assert "app-signin: issued" in mine and "app-signin: picked up" in mine
    assert all(re.fullmatch(r"app-signin: (issued|picked up|refused: [a-z ]+)", m) for m in mine), mine


# --- nothing else moved -----------------------------------------------------------------------------------------------------------------------

def test_the_three_paths_are_the_only_new_routes_and_nothing_stores_to_disk(client, tmp_path):
    code_of(issue(client))
    written = [p for p in tmp_path.rglob("*") if p.is_file() and SECRET in p.read_text(errors="ignore")]
    assert written == []
    paths = {r.path for r in client.app.routes if r.path.startswith("/app-signin")}
    assert paths == {"/app-signin/start", "/app-signin/issue", "/app-signin/pickup"}
