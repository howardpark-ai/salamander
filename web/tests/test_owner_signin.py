"""The emergency button with no sign-in proxy in front (owner_signin.py, web/docs/spec/emergency-link.md):
sala-web asks Google who is there.

Google is test keys handed to the app's verifier, the board server test_emergency_button.py's stand-in, and addresses
are made up. What a wrong answer costs: a way in for another account, or for a client that wrote its own header,
cookie or token."""

from __future__ import annotations

import json
import re
import urllib.parse

import jwt
import pytest

from sala_web import appgoogle as AG
from test_app_google import OTHER_PEM, PEM, jwks
from test_emergency_button import GATE_COOKIE, IDENT, ORIGIN, OTHER, OWNER, ROSTER, BoardServer, Clock, Web, env, server  # noqa: F401  (fixtures)
from test_signin_check import key  # noqa: F401

CLIENT_ID = "1234-example.apps.example.invalid"
NOW = 1_800_000_000.0
COOKIE = "__Host-sala_owner"      # written out apart from owner_signin.py
SESSION_S = 30 * 86400


@pytest.fixture
def web(tmp_path, monkeypatch, env):
    """The gate switched off: no identity header setting and no account source, only the app sign-in's two files."""
    monkeypatch.delenv("SALA_OWNER_IDENTITY_HEADER", raising=False)
    (tmp_path / "client").write_text(CLIENT_ID + "\n")
    (tmp_path / "secret").write_bytes(b"s3cret-" + b"k" * 40)
    monkeypatch.setenv(AG.CLIENT_ID_ENV, str(tmp_path / "client"))
    monkeypatch.setenv(AG.SECRET_ENV, str(tmp_path / "secret"))
    return lambda: start(tmp_path)


def start(tmp_path) -> Web:
    w = Web(tmp_path, Clock(NOW), Clock(1000.0))
    g = w.client.app.state.app_google
    g.clock, g.fetch = w.wall, lambda: (jwks(), 3600)
    return w


def page(w, **headers):
    return w.client.get("/app-signin/link", headers=headers)


def ticket_of(r) -> str:
    return re.search(r'name="press" id="press" value="([^"]*)"', r.text).group(1)


def google_of(r) -> dict[str, str]:
    """The query the page sends the browser to Google with."""
    url = json.loads(re.search(r"const signin = (.*);\n", r.text).group(1))
    assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    return dict(urllib.parse.parse_qsl(url.partition("?")[2]))


def token(w, nonce, pem=PEM, **over) -> str:
    claims = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "azp": CLIENT_ID, "email": OWNER,
              "email_verified": True, "nonce": nonce,
              "iat": int(w.wall.now), "exp": int(w.wall.now) + 3600, **over}
    return jwt.encode(claims, pem, algorithm="RS256", headers={"kid": "k1"})


def back(w, tok, **headers):
    return w.client.post("/oauth2/callback", data={"id_token": tok},
                         headers={"sec-fetch-site": "same-origin", **headers}, follow_redirects=False)


def sign_in(w, **over):
    return back(w, token(w, google_of(page(w))["nonce"], **over))


def press(w, ticket):
    return w.client.post("/app-signin/link", data={"code": "", "press": ticket},
                         headers={"sec-fetch-site": "same-origin"}, follow_redirects=False)


def nothing_opened(w, r):
    assert r.status_code == 403 and COOKIE not in r.headers.get("set-cookie", "")
    assert ticket_of(page(w)) == ""
    assert w.client.get(ROSTER).status_code in (401, 403)


def test_with_the_gate_off_the_owner_signs_in_and_the_button_opens(web):
    w = web()
    first = page(w)
    query = google_of(first)
    assert ticket_of(first) == ""
    assert query["redirect_uri"] == f"{ORIGIN}/oauth2/callback" and query["client_id"] == CLIENT_ID
    assert query["response_type"] == "id_token" and query["prompt"] == "select_account"
    assert "history.replaceState" in w.client.get("/oauth2/callback").text
    r = back(w, token(w, query["nonce"]))
    assert r.status_code == 303 and r.headers["location"] == "/app-signin/link"
    cookie = next(c for c in r.headers.get_list("set-cookie") if c.startswith(COOKIE + "="))
    assert all(part in cookie for part in ("Secure", "HttpOnly", "Path=/", "SameSite=Lax"))
    assert press(w, ticket_of(page(w))).status_code == 303
    assert w.client.get(ROSTER).status_code == 200


def test_a_link_in_the_address_is_not_sent_to_google(web):
    text = page(web()).text
    # the code is after "#": only the page's script sees it
    assert 'if (!code && !document.getElementById("press").value) {' in text


def test_no_identity_is_refused(web):
    w = web()
    assert ticket_of(page(w)) == ""
    assert press(w, "").status_code == 403
    assert w.client.get(ROSTER).status_code in (401, 403)


def test_strangers_posts_do_not_shut_the_owner_out(web):
    w = web()
    # past the whole process's 120 a minute
    said = [back(w, "a.b.c", **{"x-forwarded-for": f"192.0.2.{n}"}).status_code for n in range(121)]
    assert said[0] == 403 and said[-1] == 429
    assert sign_in(w).status_code == 303
    assert back(w, "a.b.c").status_code == 429          # refused posts are still counted


def test_another_google_account_is_refused(web):
    w = web()
    nothing_opened(w, sign_in(w, email=OTHER))


@pytest.mark.parametrize("over", [{"pem": OTHER_PEM}, {"aud": "another.apps.example.invalid"},
                                  {"iss": "https://example.test"}, {"email_verified": False},
                                  {"exp": int(NOW) - 1}],
                         ids=["signature", "audience", "issuer", "unverified", "expired"])
def test_a_token_that_is_not_googles_for_this_server_is_refused(web, over):
    w = web()
    nothing_opened(w, sign_in(w, **over))


def test_a_token_from_another_sign_in_is_refused(web):
    w = web()
    nonce = google_of(page(w))["nonce"]
    w.client.cookies.clear()
    nothing_opened(w, back(w, token(w, nonce)))          # no browser that started it
    google_of(page(w))
    nothing_opened(w, back(w, token(w, nonce)))          # a browser that started another


def test_another_site_cannot_post_a_token(web):
    w = web()
    tok = token(w, google_of(page(w))["nonce"])
    nothing_opened(w, back(w, tok, **{"sec-fetch-site": "cross-site"}))


@pytest.mark.parametrize("name", [IDENT, "X-Auth-Request-Email", "X-Forwarded-Email",
                                  "Cf-Access-Authenticated-User-Email"])
def test_an_identity_header_the_client_sends_is_refused(web, name):
    w = web()
    r = page(w, **{name: OWNER})
    assert ticket_of(r) == "" and google_of(r)          # not taken for the owner: asked who it is
    assert w.client.get(ROSTER, headers={name: OWNER}).status_code in (401, 403)


def test_a_cookie_the_client_made_is_refused(web):
    w = web()
    good = sign_in(w).headers.get_list("set-cookie")[0].split(";")[0].partition("=")[2]
    part, _, sig = good.partition(".")
    other = AG.b64(f"{OWNER}|{int(NOW) + 10**9}".encode())
    app_cookie = w.client.app.state.app_google.make_cookie(OWNER)          # signed for the app, not for this
    for forged in (f"{other}.{sig}", f"{part}.{'A' * len(sig)}", app_cookie):
        w.client.cookies.clear()
        r = page(w, cookie=f"{COOKIE}={forged}")
        assert ticket_of(r) == "" and google_of(r)
    w.client.cookies.clear()
    assert ticket_of(page(w, cookie=f"{COOKIE}={good}"))


def test_the_cookie_alone_admits_to_nothing_and_ends(web):
    w = web()
    sign_in(w)
    assert w.client.get(ROSTER).status_code in (401, 403)
    w.pass_time(SESSION_S + 1)
    assert ticket_of(page(w)) == ""


def test_signing_out_forgets_the_browser(web):
    w = web()
    sign_in(w)
    r = w.client.get("/app-signin/signout", follow_redirects=False)
    assert any(c.startswith(f"{COOKIE}=;") for c in r.headers.get_list("set-cookie"))


@pytest.mark.parametrize("name", [AG.CLIENT_ID_ENV, AG.SECRET_ENV, "SALA_OWNER_EMAILS", "SALA_SIGNIN_CHECK_URL"])
@pytest.mark.parametrize("how", ["missing", "unreadable"])
def test_a_missing_or_unreadable_setting_admits_nobody(web, tmp_path, monkeypatch, name, how):
    if how == "missing":
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, str(tmp_path / "not-there") if name.endswith("_FILE") else "")
    w = web()
    r = page(w)
    assert ticket_of(r) == "" and "const signin = \"\";" in r.text
    assert w.client.get("/oauth2/callback").status_code == 404
    assert back(w, "a.b.c").status_code == 404
    assert press(w, "").status_code != 303


def test_the_app_door_is_not_offered_a_sign_in(web):
    w = web()
    assert 'const signin = "";' in page(w, **{"X-Sala-Door": "app"}).text


def test_a_sign_in_proxy_that_no_longer_answers_does_not_shut_the_button(web, tmp_path, monkeypatch):
    # the setting outlives the proxy for a release
    monkeypatch.setenv("SALA_ACCOUNT_SOURCE", str(tmp_path / "no-proxy.sock"))
    w = web()
    r = page(w, cookie=f"{GATE_COOKIE}=left-over")
    assert ticket_of(r) == ""
    assert back(w, token(w, google_of(r)["nonce"])).status_code == 303
    assert press(w, ticket_of(page(w))).status_code == 303
    assert w.client.get(ROSTER).status_code == 200


def test_the_log_holds_no_token_cookie_or_address(web, caplog):
    w = web()
    caplog.set_level("INFO")
    tok = token(w, google_of(page(w))["nonce"], email=OTHER)
    back(w, tok)
    r = sign_in(w)
    value = r.headers.get_list("set-cookie")[0].split(";")[0].partition("=")[2]
    assert not any(x in caplog.text for x in (tok, value, OWNER, OTHER))
