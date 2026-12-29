"""The full-size terminal's own address, /shell (prefix_header.shell_routed): behind a front server that routes it the
page is there and /terminal, its address of before, answers 301 to it with the query; behind one that does not (no
`X-Forwarded-Shell`) nothing moves; and /shell lets in and refuses exactly whom /terminal did.
All values are invented."""

from __future__ import annotations

from test_chat_at_root import PROXIED, ROOT, ask, client, env  # noqa: F401  (env and client are fixtures)

SHELL = {**ROOT, "X-Forwarded-Shell": "1"}
OWNER = {"X-Forwarded-User": "user@example.test"}
QUERY = "?arg=demo%3Fa%23b&x=1"


def owned_by_user(env):
    env.setenv("SALA_OWNER_EMAILS", "user@example.test")
    env.setenv("SALA_OWNER_IDENTITY_HEADER", "X-Forwarded-User")


def test_the_page_is_at_shell_with_the_apps_root_as_its_base(env, client):
    r = ask(client, "/shell" + QUERY, SHELL)
    assert r.status_code == 200 and '<base href="/sessions/">' in r.text and 'id="term-full"' in r.text
    assert ask(client, "/api/config", SHELL).json()["shellPage"] == "/shell"


def test_the_address_of_before_redirects_with_its_query(env, client):
    r = ask(client, "/terminal" + QUERY, SHELL)
    assert r.status_code == 301 and r.headers["location"] == "/shell" + QUERY
    assert r.headers["cache-control"] == "no-store"
    assert ask(client, "/?arg=demo", SHELL).headers["location"] == "/shell?arg=demo"


def test_everywhere_else_the_page_stays_at_terminal(env, client):
    for headers, prefix in (({}, ""), (PROXIED, "/sessions"), (ROOT, "/sessions")):
        assert ask(client, "/terminal?arg=demo", headers).status_code == 200
        assert ask(client, "/?arg=demo", headers).headers["location"] == prefix + "/terminal?arg=demo"
        assert ask(client, "/api/config", headers).json()["shellPage"] == "terminal"
    assert ask(client, "/terminal", SHELL).status_code == 200   # no session named


def test_the_header_alone_without_the_proxy_key_counts_for_nothing(env, client):
    r = ask(client, "/terminal?arg=demo", {"X-Forwarded-Chat-Root": "1", "X-Forwarded-Shell": "1"})
    assert r.status_code == 200


def test_another_account_is_refused_at_shell_as_at_the_address_of_before(env, client):
    owned_by_user(env)
    for headers in (ROOT, SHELL, {}):
        old = ask(client, "/terminal?arg=demo", headers)
        assert old.status_code == 403
        for h, path in ((SHELL, "/shell"), (headers, "/shell")):
            r = ask(client, path + "?arg=demo", h)
            assert (r.status_code, r.content) == (old.status_code, old.content), (path, h)
    assert ask(client, "/shell?arg=demo", {**SHELL, **OWNER}).status_code == 200


def test_a_signed_out_browser_gets_no_page_at_either_address(env, client):
    owned_by_user(env)
    env.setenv("SALA_REQUIRE_SIGNIN", "1")
    env.setenv("SALA_BOARD_URL", "https://board.example.test")
    nav = {**SHELL, "Accept": "text/html"}
    old, new = ask(client, "/terminal?arg=demo", nav), ask(client, "/shell?arg=demo", nav)
    assert old.status_code == new.status_code != 200 and 'id="term-full"' not in new.text
    old, new = ask(client, "/terminal?arg=demo", SHELL), ask(client, "/shell?arg=demo", SHELL)
    assert old.status_code == new.status_code != 200 and 'id="term-full"' not in new.text
