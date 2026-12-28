"""The app's native Google sign-in (appgoogle.py, web/docs/spec/app-google-sign-in.md): a Google ID token in, sala's own session cookie out.

The app is served in-process (starlette's TestClient) with sala's settings isolated in a temporary folder. There is no network and no real Google: the test
makes an RSA key, serves its public half as the JWKS through the injectable key fetch, and mints the tokens itself. The clock the nonces, the token checks, the
cookie and the rate limits read is a fake the test moves, so nothing sleeps.

What a wrong answer costs: a token that signs in when it should not (a wrong audience or issuer, an expired one, an address off the list, an unverified
address, a forged or algorithm-confused signature, a replayed or foreign nonce), a verify that accepts a forged, old or removed account's cookie, a refusal that
tells a guesser why it failed, a token, nonce, secret or cookie in the log.

Not covered: Google's real keys and the real app, the gate's forward_auth call (outside this repo), a browser's cookie jar."""

from __future__ import annotations

import itertools
import json
import logging
import re

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient

from sala_web import appgoogle as AG
from sala_web.app import create_app
from sala_web.config import Settings

CLIENT_ID = "1234-example.apps.example.invalid"
EMAIL = "Alice@example.com"
FORM = {"content-type": "application/x-www-form-urlencoded"}
SECRET_BYTES = b"s3cret-" + b"k" * 40
NOW = 1_800_000_000.0
FAILED = "sign-in failed"


def make_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


KEY = make_key()
OTHER = make_key()
PEM = KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
OTHER_PEM = OTHER.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def jwks(key=KEY, kid="k1"):
    d = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    d.update(kid=kid, use="sig", alg="RS256")
    return {"keys": [d]}


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def files(tmp_path, monkeypatch):
    d = tmp_path / "conf"
    d.mkdir()
    (d / "client").write_text(CLIENT_ID + "\n")
    (d / "allowed").write_text("# the list\nalice@example.com\n\nBob@Example.com\n")
    (d / "secret").write_bytes(SECRET_BYTES + b"\n")
    monkeypatch.setenv(AG.CLIENT_ID_ENV, str(d / "client"))
    monkeypatch.setenv(AG.ALLOWED_ENV, str(d / "allowed"))
    monkeypatch.setenv(AG.SECRET_ENV, str(d / "secret"))
    return d


def build(tmp_path, monkeypatch, clock, config=None):
    monkeypatch.setenv("SALA_CONFIG", str(config or tmp_path / "no-config"))   # never the real config file
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "salastate",
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    app = create_app(settings)
    g = app.state.app_google
    g.clock = clock
    g.fetch = lambda: (jwks(), 3600)
    return app


@pytest.fixture
def client(tmp_path, monkeypatch, clock, files):
    with TestClient(build(tmp_path, monkeypatch, clock)) as c:
        yield c


_addr = itertools.count(1)


def new_addr() -> str:
    return f"203.0.113.{next(_addr) % 250 + 1}"


def nonce_of(c, addr=None) -> str:
    r = c.post("/app-signin/nonce", headers={"x-forwarded-for": addr or new_addr()})
    assert r.status_code == 200, r.text
    return r.text


def token(n, clock, key_pem=PEM, **over):
    claims = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "exp": int(clock.now) + 3600, "iat": int(clock.now) - 5,
              "email": EMAIL, "email_verified": True, "nonce": n, "sub": "1"}
    claims.update(over)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key_pem, algorithm="RS256", headers={"kid": "k1"})


def post_google(c, tok, nonce, addr=None):
    return c.post("/app-signin/google", data={"id_token": tok, "nonce": nonce}, headers={**FORM, "x-forwarded-for": addr or new_addr()})


def sign_in(c, clock, **over):
    n = nonce_of(c)
    return post_google(c, token(n, clock, **over), n)


def verify(c, cookie):
    return c.get("/app-signin/verify", headers={"cookie": f"{AG.COOKIE}={cookie}"} if cookie is not None else {})


def cookie_of(r) -> str:
    m = re.match(rf"{re.escape(AG.COOKIE)}=([^;]+);", r.headers["set-cookie"])
    assert m, r.headers
    return m.group(1)


def assert_refused(r):
    assert r.status_code == 400 and r.text == FAILED and "set-cookie" not in r.headers


# --- a good sign-in ---------------------------------------------------------------------------------------------------------------------------

def test_a_good_token_signs_in_and_the_cookie_verifies(client, clock):
    r = sign_in(client, clock)
    assert r.status_code == 204 and r.content == b""
    attrs = r.headers["set-cookie"].split("; ")
    assert attrs[1:] == ["Secure", "HttpOnly", "Path=/", "SameSite=Lax", "Max-Age=2592000"]
    assert attrs[0].startswith("__Host-sala_app=")
    v = verify(client, cookie_of(r))
    assert v.status_code == 200 and v.headers["x-auth-request-email"] == "alice@example.com"
    assert v.headers["cache-control"] == "no-store"


def test_the_cookie_is_the_signed_pair_the_gate_expects(client, clock):
    c = cookie_of(sign_in(client, clock))
    part, sig = c.split(".")
    assert AG.unb64(part).decode() == f"alice@example.com|{int(NOW) + 2592000}"
    import hashlib
    import hmac
    assert AG.unb64(sig) == hmac.new(SECRET_BYTES, part.encode(), hashlib.sha256).digest()


def test_the_account_log_records_the_address_only(client, clock, tmp_path):
    r = sign_in(client, clock)
    text = (tmp_path / "state" / "signins.log").read_text()
    assert "signin email=alice@example.com source=app-google" in text
    assert cookie_of(r) not in text and "eyJ" not in text


def test_the_list_is_case_insensitive(client, clock):
    assert sign_in(client, clock, email="BOB@example.COM").status_code == 204


# --- every refusal is the same 400 -------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("over", [
    {"aud": "someone-else.apps.example.invalid"},
    {"iss": "https://accounts.example.org"},
    {"iss": "accounts.google.com.evil.example"},
    {"exp": int(NOW) - 1},
    {"exp": int(NOW)},
    {"exp": None},
    {"exp": float("nan")},
    {"exp": float("inf")},
    {"exp": True},
    {"exp": "9999999999"},
    {"iat": float("nan")},
    {"iat": float("-inf")},
    {"iat": True},
    {"iat": "1"},
    {"nbf": int(NOW) + 61},
    {"nbf": float("nan")},
    {"nbf": float("inf")},
    {"nbf": True},
    {"nbf": "1"},
    {"iat": int(NOW) + 61},
    {"iat": None},
    {"email_verified": False},
    {"email_verified": "true"},
    {"email_verified": None},
    {"email": "mallory@example.com"},
    {"email": None},
    {"nonce": None},
    {"nonce": "x" * 43},
], ids=lambda o: ",".join(f"{k}={v}" for k, v in o.items())[:60])
def test_a_bad_claim_is_the_same_refusal(client, clock, over):
    assert_refused(sign_in(client, clock, **over))


def test_the_edges_of_exp_and_iat_are_taken(client, clock):
    assert sign_in(client, clock, exp=int(NOW) + 1, iat=int(NOW) + 60).status_code == 204


def test_the_edge_of_nbf_is_taken_and_a_past_nbf_too(client, clock):
    assert sign_in(client, clock, nbf=int(NOW) + 60).status_code == 204
    assert sign_in(client, clock, nbf=int(NOW) - 100).status_code == 204


# --- the optional list of authorized parties (azp) ---------------------------------------------------------------------------------------------

AZP_OK = "5678-android.apps.example.invalid"


@pytest.fixture
def azp_file(files, monkeypatch):
    (files / "azp").write_text("# authorized parties\n\n" + AZP_OK + "\nother-one.apps.example.invalid\n")
    monkeypatch.setenv(AG.AZP_ENV, str(files / "azp"))
    return files / "azp"


def test_with_no_azp_list_the_azp_claim_is_not_looked_at(client, clock):
    assert sign_in(client, clock).status_code == 204
    assert sign_in(client, clock, azp="anything").status_code == 204
    assert sign_in(client, clock, azp=5).status_code == 204


def test_an_empty_azp_list_is_no_check(tmp_path, monkeypatch, clock, files):
    (files / "azp").write_text("\n# nothing\n")
    monkeypatch.setenv(AG.AZP_ENV, str(files / "azp"))
    with TestClient(build(tmp_path, monkeypatch, clock)) as c:
        assert sign_in(c, clock).status_code == 204


@pytest.mark.parametrize("over", [{}, {"azp": "not-listed.apps.example.invalid"}, {"azp": 5}, {"azp": True}, {"azp": [AZP_OK]}, {"azp": AZP_OK + " "}],
                         ids=["missing", "wrong", "number", "bool", "list", "padded"])
def test_with_an_azp_list_a_missing_or_wrong_azp_is_the_same_refusal(tmp_path, monkeypatch, clock, azp_file, over):
    with TestClient(build(tmp_path, monkeypatch, clock)) as c:
        assert_refused(sign_in(c, clock, **over))


def test_with_an_azp_list_a_listed_azp_signs_in(tmp_path, monkeypatch, clock, azp_file):
    with TestClient(build(tmp_path, monkeypatch, clock)) as c:
        assert sign_in(c, clock, azp=AZP_OK).status_code == 204
        assert sign_in(c, clock, azp="other-one.apps.example.invalid").status_code == 204


def test_an_azp_list_that_cannot_be_read_turns_the_feature_off(tmp_path, monkeypatch, clock, files):
    monkeypatch.setenv(AG.AZP_ENV, str(files / "missing"))
    with TestClient(build(tmp_path, monkeypatch, clock)) as c:
        assert c.post("/app-signin/nonce").status_code == 404


# --- the settings may come from sala's config file instead of the environment ---------------------------------------------------------------

def _config_lines(d, quoted=False):
    return (f'SALA_APP_GOOGLE_CLIENT_ID_FILE={d / "client"}\n'
            f'export SALA_APP_ALLOWED_EMAILS_FILE="{d / "allowed"}"\n' if quoted else
            f'SALA_APP_GOOGLE_CLIENT_ID_FILE={d / "client"}\n'
            f'SALA_APP_ALLOWED_EMAILS_FILE={d / "allowed"}\n') + f'SALA_APP_SESSION_SECRET_FILE={d / "secret"}\n'


@pytest.fixture
def config_only(tmp_path, monkeypatch, files):
    """The three files exist, the environment names none of them; only a config file does."""
    for n in (AG.CLIENT_ID_ENV, AG.ALLOWED_ENV, AG.SECRET_ENV, AG.AZP_ENV):
        monkeypatch.delenv(n, raising=False)
    cfg = tmp_path / "sala-config"
    cfg.write_text(_config_lines(files))
    return cfg


def test_settings_in_the_config_file_alone_turn_the_feature_on(tmp_path, monkeypatch, clock, config_only):
    with TestClient(build(tmp_path, monkeypatch, clock, config_only)) as c:
        assert c.post("/app-signin/nonce").status_code == 200
        assert sign_in(c, clock).status_code == 204


def test_the_environment_wins_over_the_config_file(tmp_path, monkeypatch, clock, files, config_only):
    config_only.write_text(_config_lines(tmp_path / "nowhere"))   # the file names files that do not exist
    for n, f in ((AG.CLIENT_ID_ENV, "client"), (AG.ALLOWED_ENV, "allowed"), (AG.SECRET_ENV, "secret")):
        monkeypatch.setenv(n, str(files / f))
    with TestClient(build(tmp_path, monkeypatch, clock, config_only)) as c:
        assert sign_in(c, clock).status_code == 204


def test_with_no_environment_and_no_config_the_routes_are_404(tmp_path, monkeypatch, clock, config_only):
    config_only.unlink()
    with TestClient(build(tmp_path, monkeypatch, clock, config_only)) as c:
        assert c.post("/app-signin/nonce").status_code == 404
        assert c.post("/app-signin/google").status_code == 404
        assert c.get("/app-signin/verify").status_code == 404


def test_a_quoted_value_and_a_home_relative_value_in_the_config_file_are_understood(tmp_path, monkeypatch, clock, files, config_only):
    home = tmp_path / "home"
    (home / "keys").mkdir(parents=True)
    (files / "secret").rename(home / "keys" / "secret")
    monkeypatch.setenv("HOME", str(home))
    config_only.write_text(_config_lines(files, quoted=True).replace(f'SALA_APP_SESSION_SECRET_FILE={files / "secret"}',
                                                                      "SALA_APP_SESSION_SECRET_FILE=~/keys/secret  # the cookie secret"))
    with TestClient(build(tmp_path, monkeypatch, clock, config_only)) as c:
        assert sign_in(c, clock).status_code == 204


def test_both_google_issuer_spellings_are_taken(client, clock):
    assert sign_in(client, clock, iss="accounts.google.com").status_code == 204


def test_a_bad_signature_is_refused(client, clock):
    n = nonce_of(client)
    assert_refused(post_google(client, token(n, clock, key_pem=OTHER_PEM), n))
    n = nonce_of(client)
    t = token(n, clock)
    head, body, sig = t.split(".")
    assert_refused(post_google(client, f"{head}.{body}.{sig[:-4]}AAAA", n))


def test_a_changed_payload_is_refused(client, clock):
    n = nonce_of(client)
    head, body, sig = token(n, clock).split(".")
    forged = AG.b64(json.dumps({"iss": "accounts.google.com", "aud": CLIENT_ID, "exp": int(NOW) + 99, "iat": int(NOW), "email": "bob@example.com",
                                "email_verified": True, "nonce": n}).encode())
    assert_refused(post_google(client, f"{head}.{forged}.{sig}", n))


def test_alg_none_is_refused(client, clock):
    n = nonce_of(client)
    head = AG.b64(json.dumps({"alg": "none", "typ": "JWT", "kid": "k1"}).encode())
    body = AG.b64(json.dumps({"iss": "accounts.google.com", "aud": CLIENT_ID, "exp": int(NOW) + 99, "iat": int(NOW), "email": EMAIL,
                              "email_verified": True, "nonce": n}).encode())
    assert_refused(post_google(client, f"{head}.{body}.", n))
    assert_refused(post_google(client, f"{head}.{body}.AAAA", nonce_of(client)))


def test_an_hs256_token_signed_with_the_public_key_is_refused(client, clock):
    n = nonce_of(client)
    pub = jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())
    head = AG.b64(json.dumps({"alg": "HS256", "typ": "JWT", "kid": "k1"}).encode())
    body = AG.b64(json.dumps({"iss": "accounts.google.com", "aud": CLIENT_ID, "exp": int(NOW) + 99, "iat": int(NOW), "email": EMAIL,
                              "email_verified": True, "nonce": n}).encode())
    import hashlib
    import hmac
    sig = AG.b64(hmac.new(pub.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest())
    assert_refused(post_google(client, f"{head}.{body}.{sig}", n))


def test_an_unknown_key_id_is_refused(client, clock):
    n = nonce_of(client)
    t = jwt.encode({"iss": "accounts.google.com", "aud": CLIENT_ID, "exp": int(NOW) + 99, "iat": int(NOW), "email": EMAIL, "email_verified": True, "nonce": n},
                   PEM, algorithm="RS256", headers={"kid": "nope"})
    assert_refused(post_google(client, t, n))


def test_a_key_fetch_that_fails_fails_closed(client, clock):
    def boom():
        raise OSError("down")
    client.app.state.app_google.fetch = boom
    assert_refused(sign_in(client, clock))


def test_the_keys_are_cached_by_their_max_age(client, clock):
    calls = []
    g = client.app.state.app_google
    g.fetch = lambda: (calls.append(1), (jwks(), 600))[1]
    for _ in range(3):
        assert sign_in(client, clock).status_code == 204
    assert len(calls) == 1
    clock.now += 601
    assert sign_in(client, clock).status_code == 204
    assert len(calls) == 2


# --- the nonce -------------------------------------------------------------------------------------------------------------------------------

def test_a_nonce_is_32_random_bytes_and_fresh_each_time(client):
    a, b = nonce_of(client), nonce_of(client)
    assert a != b and re.fullmatch(r"[A-Za-z0-9_-]{43}", a)
    r = client.post("/app-signin/nonce")
    assert r.headers["cache-control"] == "no-store"


def test_a_nonce_works_once(client, clock):
    n = nonce_of(client)
    t = token(n, clock)
    assert post_google(client, t, n).status_code == 204
    assert_refused(post_google(client, t, n))


def test_a_nonce_that_was_never_issued_is_refused(client, clock):
    n = "n" * 43
    assert_refused(post_google(client, token(n, clock), n))


def test_a_nonce_is_burned_by_a_wrong_token(client, clock):
    n = nonce_of(client)
    assert_refused(post_google(client, token(n, clock, aud="x"), n))
    assert_refused(post_google(client, token(n, clock), n))


def test_a_nonce_lives_300_seconds(client, clock):
    n = nonce_of(client)
    t = token(n, clock, exp=int(NOW) + 9999)
    clock.now += 300
    assert_refused(post_google(client, t, n))
    n = nonce_of(client)
    t = token(n, clock, exp=int(NOW) + 9999)
    clock.now += 299
    assert post_google(client, t, n).status_code == 204


def test_a_token_whose_nonce_claim_is_another_live_nonce_is_refused(client, clock):
    a, b = nonce_of(client), nonce_of(client)
    assert_refused(post_google(client, token(a, clock), b))


def test_at_most_50_nonces_are_live(client, clock):
    for i in range(50):
        assert client.post("/app-signin/nonce", headers={"x-forwarded-for": f"198.51.100.{i}"}).status_code == 200
    r = client.post("/app-signin/nonce", headers={"x-forwarded-for": "198.51.100.200"})
    assert r.status_code == 429
    clock.now += 301
    assert client.post("/app-signin/nonce", headers={"x-forwarded-for": "198.51.100.201"}).status_code == 200


# --- the request -----------------------------------------------------------------------------------------------------------------------------

def test_the_token_is_read_from_a_urlencoded_form_only(client, clock):
    n = nonce_of(client)
    t = token(n, clock)
    r = client.post("/app-signin/google", json={"id_token": t, "nonce": n}, headers={"x-forwarded-for": new_addr()})
    assert_refused(r)
    r = client.post("/app-signin/google", params={"id_token": t, "nonce": n}, headers={"x-forwarded-for": new_addr()})
    assert_refused(r)
    assert post_google(client, t, n).status_code == 204  # neither refusal could read the nonce, so it was not burned


def test_a_body_past_8_kb_is_refused(client, clock):
    n = nonce_of(client)
    r = client.post("/app-signin/google", content=b"id_token=" + b"a" * 9000 + b"&nonce=" + n.encode(), headers={**FORM, "x-forwarded-for": new_addr()})
    assert_refused(r)


def test_only_the_documented_methods_answer(client):
    for path, method in (("/app-signin/nonce", "POST"), ("/app-signin/google", "POST"), ("/app-signin/verify", "GET"), ("/app-signin/signout", "GET")):
        for m in ("get", "head", "post", "put", "delete", "patch", "options"):
            if m.upper() == method:
                continue
            r = getattr(client, m)(path)
            assert r.status_code == 405 and r.headers["allow"] == method


# --- the rate limits -------------------------------------------------------------------------------------------------------------------------

def test_five_attempts_a_minute_for_one_client(client, clock):
    for _ in range(5):
        assert client.post("/app-signin/google", data={"id_token": "x", "nonce": "y"}, headers={**FORM, "x-forwarded-for": "192.0.2.9"}).status_code == 400
    r = client.post("/app-signin/google", data={"id_token": "x", "nonce": "y"}, headers={**FORM, "x-forwarded-for": "192.0.2.9"})
    assert r.status_code == 429
    assert client.post("/app-signin/google", data={}, headers={**FORM, "x-forwarded-for": "192.0.2.10"}).status_code == 400
    clock.now += 61
    assert client.post("/app-signin/google", data={}, headers={**FORM, "x-forwarded-for": "192.0.2.9"}).status_code == 400


def test_120_attempts_a_minute_for_the_process(client, clock):
    for i in range(120):
        assert client.post("/app-signin/google", data={}, headers={**FORM, "x-forwarded-for": f"198.51.100.{i + 1}"}).status_code == 400
    assert client.post("/app-signin/google", data={}, headers={**FORM, "x-forwarded-for": "203.0.113.250"}).status_code == 429
    clock.now += 61
    assert client.post("/app-signin/google", data={}, headers={**FORM, "x-forwarded-for": "203.0.113.250"}).status_code == 400


def test_a_limited_attempt_leaves_the_nonce_alone(client, clock):
    n = nonce_of(client)
    for _ in range(5):
        client.post("/app-signin/google", data={}, headers={**FORM, "x-forwarded-for": "192.0.2.50"})
    assert client.post("/app-signin/google", data={"id_token": token(n, clock), "nonce": n}, headers={**FORM, "x-forwarded-for": "192.0.2.50"}).status_code == 429
    assert post_google(client, token(n, clock), n).status_code == 204


# --- verify ----------------------------------------------------------------------------------------------------------------------------------

def test_verify_without_a_cookie_is_401_with_no_body(client):
    r = verify(client, None)
    assert r.status_code == 401 and r.content == b"" and "x-auth-request-email" not in r.headers and "x-auth-request-expires" not in r.headers


def test_verify_sends_the_cookie_expiry_with_the_email(client, clock):
    c = cookie_of(sign_in(client, clock))
    r = verify(client, c)
    assert r.status_code == 200 and r.headers["x-auth-request-email"] == EMAIL.lower() and r.headers["cache-control"] == "no-store"
    assert r.headers["x-auth-request-expires"] == str(int(NOW) + 2592000)
    clock.now += 100
    assert verify(client, c).headers["x-auth-request-expires"] == str(int(NOW) + 2592000)


def test_verify_refusals_carry_no_body_and_no_expiry(client, clock, files):
    c = cookie_of(sign_in(client, clock))
    part, sig = c.split(".")
    (files / "allowed").write_text("bob@example.com\n")
    off_list = verify(client, c)
    (files / "allowed").write_text("alice@example.com\n")
    clock.now += 2592000
    expired = verify(client, c)
    bad_sig = verify(client, f"{part}.{sig[:-2]}AA")
    for r in (off_list, expired, bad_sig):
        assert r.status_code == 401 and r.content == b"" and "x-auth-request-expires" not in r.headers and "x-auth-request-email" not in r.headers


def test_verify_never_accepts_the_gate_cookie(client):
    r = client.get("/app-signin/verify", headers={"cookie": "__Host-sala_signin=abc.def; _oauth2_proxy=abc.def; CF_Authorization=abc.def"})
    assert r.status_code == 401


def test_a_tampered_cookie_is_401(client, clock):
    c = cookie_of(sign_in(client, clock))
    part, sig = c.split(".")
    other = AG.b64(f"bob@example.com|{int(NOW) + 2592000}".encode())
    for bad in (f"{other}.{sig}", f"{part}.{sig[:-2]}AA", part, "." + sig, f"{part}.", "", "a.b.c", c + "x", sig + "." + part):
        assert verify(client, bad).status_code == 401, bad
    assert verify(client, c).status_code == 200


def test_a_cookie_signed_with_another_secret_is_401(client, clock):
    import hashlib
    import hmac
    part = AG.b64(f"alice@example.com|{int(NOW) + 9999}".encode())
    sig = AG.b64(hmac.new(b"z" * 40, part.encode(), hashlib.sha256).digest())
    assert verify(client, f"{part}.{sig}").status_code == 401


def test_an_expired_cookie_is_401(client, clock):
    c = cookie_of(sign_in(client, clock))
    clock.now += 2592000 - 1
    assert verify(client, c).status_code == 200
    clock.now += 1
    assert verify(client, c).status_code == 401


def test_an_address_removed_from_the_list_is_signed_out(client, clock, files):
    c = cookie_of(sign_in(client, clock))
    assert verify(client, c).status_code == 200
    (files / "allowed").write_text("bob@example.com\n")
    assert verify(client, c).status_code == 401
    (files / "allowed").write_text("bob@example.com\nalice@example.com\n")
    assert verify(client, c).status_code == 200
    (files / "allowed").unlink()
    assert verify(client, c).status_code == 401


# --- off ----------------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("gone", ["client", "allowed", "secret"])
def test_a_missing_file_turns_the_feature_off(tmp_path, monkeypatch, clock, files, gone):
    (files / gone).unlink()
    with TestClient(build(tmp_path, monkeypatch, clock)) as c:
        assert c.post("/app-signin/nonce").status_code == 404
        assert c.post("/app-signin/google", data={"id_token": "a", "nonce": "b"}).status_code == 404
        assert c.get("/app-signin/verify").status_code == 404


def test_a_short_secret_turns_the_feature_off(tmp_path, monkeypatch, clock, files):
    (files / "secret").write_bytes(b"k" * 31)
    with TestClient(build(tmp_path, monkeypatch, clock)) as c:
        assert c.post("/app-signin/nonce").status_code == 404


def test_no_setting_at_all_is_off(tmp_path, monkeypatch, clock):
    for e in (AG.CLIENT_ID_ENV, AG.ALLOWED_ENV, AG.SECRET_ENV):
        monkeypatch.delenv(e, raising=False)
    with TestClient(build(tmp_path, monkeypatch, clock)) as c:
        assert c.get("/app-signin/verify").status_code == 404


def test_the_pickup_door_still_works_with_the_feature_off(tmp_path, monkeypatch, clock):
    for e in (AG.CLIENT_ID_ENV, AG.ALLOWED_ENV, AG.SECRET_ENV):
        monkeypatch.delenv(e, raising=False)
    with TestClient(build(tmp_path, monkeypatch, clock)) as c:
        assert c.get("/app-signin/start").status_code == 400
        assert c.post("/app-signin/pickup", data={"code": "x", "verifier": "y"}, headers=FORM).status_code == 400


def test_start_and_pickup_are_unchanged_beside_it(client):
    assert client.get("/app-signin/start").status_code == 400
    r = client.post("/app-signin/pickup", data={"code": "x", "verifier": "y"}, headers=FORM)
    assert r.status_code == 400 and r.text == FAILED


# --- the log ---------------------------------------------------------------------------------------------------------------------------------

def test_no_secret_token_nonce_or_cookie_is_logged(client, clock, caplog, files):
    caplog.set_level(logging.DEBUG)
    n = nonce_of(client)
    t = token(n, clock)
    r = post_google(client, t, n)
    c = cookie_of(r)
    verify(client, c)
    verify(client, c + "x")
    n2 = nonce_of(client)
    bad = token(n2, clock, aud="x")
    post_google(client, bad, n2)
    post_google(client, bad, n2)
    n3 = nonce_of(client)
    post_google(client, token(n3, clock, email="mallory@example.com"), n3)
    text = caplog.text
    secrets_ = [t, bad, n, n2, n3, c, c.split(".")[0], c.split(".")[1], SECRET_BYTES.decode(), CLIENT_ID, t.split(".")[1], "mallory@example.com"]
    for s in secrets_:
        assert s not in text, s[:12]
    lines = [m for m in (rec.getMessage() for rec in caplog.records) if m.startswith("app-google")]
    assert lines and all(re.fullmatch(r"app-google: (signed in|refused: [a-z_ ]+)", m) for m in lines), lines


def test_no_file_holds_the_token_or_cookie(client, clock, tmp_path):
    n = nonce_of(client)
    t = token(n, clock)
    c = cookie_of(post_google(client, t, n))
    for p in tmp_path.rglob("*"):
        if p.is_file() and p.name not in ("secret",):
            data = p.read_bytes()
            assert t.encode() not in data and c.encode() not in data and n.encode() not in data, p


# --- the menu's account row for the app's WebView (GET /api/account) ----------------------------------------------------------------------------
# The app's WebView carries the app's own cookie and no gate cookie. The row used to ask the gate's userinfo with gate cookies only, so it read "not signed in
# here" for an app that was signed in and chatting.

def account_of(c, cookie=None):
    return c.get("/api/account", headers={"cookie": cookie} if cookie is not None else {}).json()


@pytest.fixture
def account_on(monkeypatch, tmp_path):
    monkeypatch.setenv("SALA_ACCOUNT_SOURCE", str(tmp_path / "no-such-proxy.sock"))   # a gate that answers nobody: only the app cookie can name the account


def test_the_account_row_names_the_app_session_when_there_is_no_gate_cookie(client, clock, account_on):
    c = cookie_of(sign_in(client, clock))
    got = account_of(client, f"theme=dark; {AG.COOKIE}={c}")
    assert got["email"].lower() == "alice@example.com"
    assert got["source"] is True


def test_the_account_row_is_signed_out_with_neither_cookie_or_a_bad_app_cookie(client, clock, account_on):
    c = cookie_of(sign_in(client, clock))
    assert account_of(client)["email"] is None
    assert account_of(client, "theme=dark")["email"] is None
    assert account_of(client, f"{AG.COOKIE}={c[:-2]}xx")["email"] is None, "a forged signature"
    assert account_of(client, f"{AG.COOKIE}=")["email"] is None
    clock.now += AG.SESSION_S + 5
    assert account_of(client, f"{AG.COOKIE}={c}")["email"] is None, "an expired session"


def test_the_account_row_names_nobody_for_an_app_cookie_when_the_feature_is_off(tmp_path, monkeypatch, clock, files, account_on):
    with TestClient(build(tmp_path, monkeypatch, clock)) as c:
        cookie = cookie_of(sign_in(c, clock))
    (files / "secret").unlink()   # the same cookie to a server that has no app sign-in
    (tmp_path / "second").mkdir()
    with TestClient(build(tmp_path / "second", monkeypatch, clock)) as c:
        assert account_of(c, f"{AG.COOKIE}={cookie}")["email"] is None


def test_with_no_account_source_the_row_stays_off_even_for_an_app_cookie(client, clock, monkeypatch):
    monkeypatch.delenv("SALA_ACCOUNT_SOURCE", raising=False)
    c = cookie_of(sign_in(client, clock))
    assert account_of(client, f"{AG.COOKIE}={c}") == {"email": None, "source": False}


def test_with_no_source_and_own_check_the_app_cookie_names_and_sign_out_logs(client, clock, monkeypatch, caplog):
    monkeypatch.delenv("SALA_ACCOUNT_SOURCE", raising=False)
    monkeypatch.setenv("SALA_REQUIRE_SIGNIN", "1")
    cookie = f"{AG.COOKIE}={cookie_of(sign_in(client, clock))}"
    got = account_of(client, cookie)
    assert got["email"].lower() == "alice@example.com" and got["source"] is True
    assert got["signOut"] == got["switch"] == "/app-signin/signout"
    assert account_of(client) == {"email": None, "source": False}
    with caplog.at_level(logging.INFO, logger="sala_web"):
        assert client.get(got["signOut"], headers={"cookie": cookie}, follow_redirects=False).status_code == 303
    assert "signed out (sign-out or switch account)" in caplog.text and "alice" not in caplog.text.lower()


# --- Sign out and Switch account in the app's WebView -----------------------------------------------------------------------------------------------
# The gate's sign-out leaves the app's cookie in place and its sign-in page cannot run in a WebView, so the app's rows end the app's own session instead.

def test_the_app_session_gets_the_app_paths_for_both_rows(client, clock, account_on):
    c = cookie_of(sign_in(client, clock))
    got = account_of(client, f"{AG.COOKIE}={c}")
    assert got["signOut"] == "/app-signin/signout" and got["switch"] == "/app-signin/signout"


def test_a_request_with_no_app_session_keeps_the_gate_paths(client, clock, account_on):
    got = account_of(client)
    assert got["signOut"] == "/app-signin/signout?to=sign-out" and got["switch"] == "/app-signin/signout?to=switch"


def test_signout_clears_the_app_cookie_and_lands_on_the_root(client, clock):
    c = cookie_of(sign_in(client, clock))
    r = client.get("/app-signin/signout", headers={"cookie": f"{AG.COOKIE}={c}"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{AG.COOKIE}=;") and "Max-Age=0" in cookie and "Secure" in cookie and "HttpOnly" in cookie
    assert "no-store" in r.headers["cache-control"]


def test_signout_with_no_cookie_clears_the_same_way(client):
    r = client.get("/app-signin/signout", follow_redirects=False)
    assert r.status_code == 303 and "Max-Age=0" in r.headers["set-cookie"]


def test_signout_still_expires_cookies_with_the_native_sign_in_off(tmp_path, monkeypatch, clock):
    # a build that signs in through the browser only has no app Google sign-in, and its logout must still end the session
    with TestClient(build(tmp_path, monkeypatch, clock)) as c:
        r = c.get("/app-signin/signout", follow_redirects=False)
        assert r.status_code == 303 and "Max-Age=0" in r.headers["set-cookie"]


APP_UA = "Mozilla/5.0 (Linux; Android 14; Pixel) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36 salaapp/0.5.3"
GATE_COOKIES = "CF_Authorization=aaa.bbb.ccc; __Host-sala_signin_1=xyz"


def test_the_app_webview_with_gate_cookies_only_gets_the_app_paths(client, account_on):
    # the browser sign-in leaves the gate's cookies in the WebView and no app cookie: the rows must still end the app's session, not go to the gate's page
    r = client.get("/api/account", headers={"cookie": GATE_COOKIES, "user-agent": APP_UA}).json()
    assert r["signOut"] == "/app-signin/signout" and r["switch"] == "/app-signin/signout"


def test_an_ordinary_browser_with_gate_cookies_keeps_the_gate_paths(client, account_on):
    r = client.get("/api/account", headers={"cookie": GATE_COOKIES, "user-agent": "Mozilla/5.0 Chrome/120.0 Safari/537.36"}).json()
    assert r["signOut"] == "/app-signin/signout?to=sign-out" and r["switch"] == "/app-signin/signout?to=switch"


def test_signout_expires_every_gate_cookie_the_request_carries(client):
    r = client.get("/app-signin/signout", headers={"cookie": f"theme=dark; {GATE_COOKIES}"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    cleared = r.headers.get_list("set-cookie")
    names = sorted(c.split("=", 1)[0] for c in cleared)
    assert names == sorted([AG.COOKIE, "CF_Authorization", "__Host-sala_signin_1"]), names
    assert all(c.split("=", 1)[1].startswith(";") and "Max-Age=0" in c and "Secure" in c and "HttpOnly" in c and "Path=/" in c for c in cleared)
    assert not any("theme" in c for c in cleared), "only the sign-in cookies"


# --- sign-out ends the app's notifications ----------------------------------------------------------------------------------------------------

def _sub(name, device):
    return {"endpoint": f"https://push.example.test/{name}", "p256dh": "k", "auth": "a", "lang": "en", "device": device}


def _seed(client, *subs):
    store = client.app.state.notifier.store
    store.subs_path.parent.mkdir(parents=True, exist_ok=True)
    store._save(list(subs))
    return store


def _devices(store):
    return sorted(s["device"] for s in store.subscriptions())


def test_an_identified_signout_drops_the_app_subscription_and_keeps_the_browser_one(client, clock):
    store = _seed(client, _sub("demo-a", "app"), _sub("demo-b", "browser"))
    c = cookie_of(sign_in(client, clock))
    r = client.get("/app-signin/signout", headers={"cookie": f"{AG.COOKIE}={c}"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert _devices(store) == ["browser"]
    assert json.loads(store.subs_path.read_text())[0]["endpoint"].endswith("demo-b")


def test_an_unidentified_signout_removes_nothing(client):
    store = _seed(client, _sub("demo-a", "app"), _sub("demo-b", "browser"))
    for headers in ({}, {"cookie": f"{AG.COOKIE}=not-a-good-cookie"}):
        r = client.get("/app-signin/signout", headers=headers, follow_redirects=False)
        assert r.status_code == 303
    assert _devices(store) == ["app", "browser"]


def test_the_signout_answer_is_the_same_with_or_without_a_subscription(client, clock):
    c = cookie_of(sign_in(client, clock))
    headers = {"cookie": f"{AG.COOKIE}={c}"}
    bare = client.get("/app-signin/signout", headers=headers, follow_redirects=False)
    _seed(client, _sub("demo-a", "app"))
    held = client.get("/app-signin/signout", headers=headers, follow_redirects=False)
    assert (held.status_code, held.headers.get_list("set-cookie"), held.headers["location"], held.text) == \
           (bare.status_code, bare.headers.get_list("set-cookie"), bare.headers["location"], bare.text)


def test_a_verify_with_no_cookie_writes_one_refusal_line(client, caplog):
    caplog.set_level(logging.INFO, logger="sala_web.refusals")
    assert verify(client, None).status_code == 401
    said = [r.getMessage().partition(" time=")[0] for r in caplog.records if r.name == "sala_web.refusals"]
    assert said == ["sign-in refused: reason=no_identity route=/app-signin/verify"]
