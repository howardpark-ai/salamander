"""The terminal page's address beside the site's other pages (routes_pages.py): a front server that routes `/shell?arg=`
to the app sends
`X-Forwarded-Shell: 1` with the chat-root headers; the terminal page is then a view of the app's page at /shell, its old
address under the prefix is a
301 there with the query kept, and the access rules are the terminal page's. The page in a browser:
test_shell_page_ui.py. All values are invented."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from sala_web import app as A
from test_page_titles import env  # noqa: F401 (a fixture)

KEY = "invented-proxy-key-0123456789abcdef"
ROOT = {"X-Stackshot-Proxy-Key": KEY, "X-Forwarded-Prefix": "/sessions", "X-Forwarded-Chat-Root": "1"}
SHELL = {**ROOT, "X-Forwarded-Shell": "1"}


@pytest.fixture
def client(env, tmp_path, monkeypatch):
    key = tmp_path / "proxy-key"
    key.write_text(KEY + "\n")
    key.chmod(0o600)
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(key))
    with TestClient(A.create_app(env), base_url="https://testserver") as c:
        yield c


@pytest.mark.parametrize("old, new", [
    ("/terminal?arg=sala-shell", "/shell?arg=sala-shell"),
    ("/terminal?arg=a%20b%26c&x=%23", "/shell?arg=a%20b%26c&x=%23"),   # the query as sent
    # /shell without ?arg= is the front server's own page
    ("/terminal", "/shell?arg="),
    ("/terminal?x=1", "/shell?arg=&x=1"),
])
def test_the_old_address_forwards_with_the_query(client, old, new):
    r = client.get(old, headers=SHELL, follow_redirects=False)
    assert (r.status_code, r.headers["location"], r.headers["cache-control"]) == (301, new, "no-store")


def test_the_old_root_link_forwards_too(client):
    r = client.get("/?arg=demo", headers=SHELL, follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (302, "/shell?arg=demo")


def test_the_new_address_is_the_app_s_page_and_its_frame_is_the_terminal_page_without_a_menu(client):
    page = client.get("/shell?arg=demo", headers=SHELL)
    assert page.status_code == 200 and 'id="sidebar"' in page.text
    assert 'data-shell="1"' in page.text and 'id="term-rail"' not in page.text
    frame = client.get("/terminal?arg=demo&framed=1", headers=SHELL, follow_redirects=False)
    assert frame.status_code == 200 and 'data-framed="1"' in frame.text and 'id="term-full"' in frame.text


@pytest.mark.parametrize("sent", [{}, ROOT, {**SHELL, "X-Stackshot-Proxy-Key": "invented-wrong-key"}],
    ids=["sala's own", "a front with no /shell", "untrusted"])
def test_without_a_trusted_front_that_routes_it_nothing_moves(client, sent):
    assert client.get("/shell?arg=demo", headers=sent, follow_redirects=False).status_code in (403, 404)
    r = client.get("/terminal?arg=demo", headers=sent, follow_redirects=False)
    assert r.status_code == client.get("/terminal?arg=demo", headers={k: v for k,
        v in sent.items() if k != "X-Forwarded-Shell"}).status_code
    assert "location" not in r.headers


def test_only_the_owner_gets_either_address(client, monkeypatch):
    monkeypatch.setenv("SALA_OWNER_EMAILS", "owner@example.test")
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", "X-Forwarded-User")
    for path in ("/shell?arg=demo", "/terminal?arg=demo", "/terminal?arg=demo&framed=1"):
        member = client.get(path, headers={**SHELL, "X-Forwarded-User": "member@example.test"}, follow_redirects=False)
        assert member.status_code == 403 and "sidebar" not in member.text and "location" not in member.headers, path
        owner = client.get(path, headers={**SHELL, "X-Forwarded-User": "owner@example.test"}, follow_redirects=False)
        assert owner.status_code in (200, 301), path
