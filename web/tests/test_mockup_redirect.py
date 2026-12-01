"""The old /mockup/<n> address: design pages moved to canvases on the board, so the route is a redirect and nothing else.

With SALA_CANVAS_FORWARD on (and SALA_CANVAS_FORWARD_URL a plain https base), GET and HEAD of /mockup/<n> answer a 302 to <base>/canvas/<n>. With it
off, or for any address that is not a plain number, the answer is a 404. Nothing but GET and HEAD is allowed (405). Every answer carries the
route's headers. A request can never change the target: it is built from the configured base and the digits alone.
"""

import re
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from sala_web import chatpage as CP
from sala_web import mockup as MK
from sala_web.app import create_app
from sala_web.config import Settings

STATIC = Path(__file__).resolve().parent.parent / "src" / "sala_web" / "static"
BOARD = "https://board.example.com"


@pytest.fixture
def client(tmp_path, monkeypatch):
    """The app with sala's settings isolated (no config file, neither forwarding setting in the environment)."""
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.delenv("SALA_CANVAS_FORWARD", raising=False)
    monkeypatch.delenv("SALA_CANVAS_FORWARD_URL", raising=False)
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "salastate",
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    return TestClient(create_app(settings))


@pytest.fixture
def on(monkeypatch):
    def switch(base=BOARD, flag="on"):
        monkeypatch.setenv("SALA_CANVAS_FORWARD", flag)
        monkeypatch.setenv("SALA_CANVAS_FORWARD_URL", base)
    return switch


def get(c, path, **kw):
    return c.get(path, follow_redirects=False, **kw)


def check_headers(r) -> None:
    assert r.headers["content-security-policy"] == MK.CSP
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["cache-control"] == "private, no-cache"
    assert "set-cookie" not in r.headers


@pytest.mark.parametrize("n", [1, 7, 12, 23, 100, 132, 168, 169, 170, 171, 9999999999])
def test_a_number_is_a_302_to_the_boards_canvas_with_the_routes_headers(client, on, n):
    on()
    for method in ("GET", "HEAD"):
        r = client.request(method, f"/mockup/{n}", follow_redirects=False)
        assert r.status_code == 302 and r.headers["location"] == f"{BOARD}/canvas/{n}", (method, n)
        assert r.content == b""
        check_headers(r)


@pytest.mark.parametrize("base,expect", [
    ("https://board.example.com", "https://board.example.com/canvas/3"),
    ("https://board.example.com/", "https://board.example.com/canvas/3"),
    ("https://board.example.com:8443", "https://board.example.com:8443/canvas/3"),
])
def test_the_target_is_the_configured_base_and_the_number(client, on, base, expect):
    on(base)
    assert get(client, "/mockup/3").headers["location"] == expect


def test_a_leading_zero_is_dropped(client, on):
    on()
    assert get(client, "/mockup/007").headers["location"] == BOARD + "/canvas/7"


def test_the_request_cannot_change_the_target(client, on):
    on()
    r = get(client, "/mockup/3?next=//evil.example&host=evil.example#//evil.example",
            headers={"Host": "evil.example", "X-Forwarded-Host": "evil.example", "X-Forwarded-Proto": "http", "Referer": "https://evil.example/"})
    assert r.status_code == 302 and r.headers["location"] == BOARD + "/canvas/3"


@pytest.mark.parametrize("path", [
    "/mockup/3/",                       # a trailing slash
    "/mockup/3%2F",                     # an encoded slash
    "/mockup/3%2f..%2f..%2fx",
    "/mockup/%2F%2Fevil.example",       # //evil as the number
    "/mockup//evil.example",
    "/mockup/3//evil.example",
    "/mockup/3/evil.example",
    "/mockup/3%5Cevil.example",         # an encoded backslash
    "/mockup/%5C%5Cevil.example",
    "/mockup/3\\evil.example",
    "/mockup/3@evil.example",
    "/mockup/%40evil.example",
    "/mockup/3%0d%0aLocation:%20https://evil.example",   # CRLF
    "/mockup/3%0d",
    "/mockup/%0d%0a3",
    "/mockup/3%00",
    "/mockup/abc", "/mockup/-3", "/mockup/+3", "/mockup/3.5", "/mockup/1e3", "/mockup/0x10", "/mockup/%203", "/mockup/3%20",
    "/mockup/%D9%A3",                   # an Arabic-Indic digit three
    "/mockup/%EF%BC%93",                # a full-width digit three
    "/mockup/3/versions/20260101T000000.000000Z",   # a version address of the old store
    "/mockup/..", "/mockup/%2e%2e", "/mockup/", "/mockup",
    "/mockup/1234567890123456",         # 16 digits
    "/mockup/" + "9" * 400,
])
def test_nothing_but_a_bare_integer_is_ever_redirected(client, on, path):
    on()
    r = get(client, path)
    if path == "/mockup/..":   # the client folds it to "/", the root's own 302 to the v3 page: the one redirect that may answer, and never to a Canvas
        assert r.headers.get("location") in (None, "./v3"), (path, r.status_code, r.headers.get("location"))
        return
    assert r.status_code != 302 and "location" not in r.headers, (path, r.status_code, r.headers.get("location"))


@pytest.mark.parametrize("path", ["/mockup/abc", "/mockup/3/", "/mockup/3/evil.example", "/mockup/-3", "/mockup/3%20", "/mockup/1234567890123456", "/mockup"])
def test_an_address_that_is_not_a_number_is_a_plain_404_with_the_routes_headers(client, on, path):
    on()
    r = get(client, path)
    assert r.status_code == 404 and r.text == "no such Canvas" and "location" not in r.headers, path
    check_headers(r)


def test_fifteen_digits_is_the_longest_number_redirected(client, on):
    on()
    assert get(client, "/mockup/" + "9" * 15).headers["location"] == BOARD + "/canvas/" + "9" * 15


@pytest.mark.parametrize("flag", ["", "off", "0", "no", "false", "onn", "2"])
def test_a_flag_that_is_not_on_answers_404(client, on, flag):
    on(flag=flag)
    r = get(client, "/mockup/1")
    assert r.status_code == 404 and "location" not in r.headers
    check_headers(r)


def test_with_forwarding_off_by_default_every_address_is_a_404(client):
    for path in ("/mockup/1", "/mockup/170", "/mockup/abc", "/mockup"):
        r = get(client, path)
        assert r.status_code == 404 and "location" not in r.headers, path


def test_a_base_without_the_flag_redirects_nothing(client, monkeypatch):
    monkeypatch.setenv("SALA_CANVAS_FORWARD_URL", BOARD)
    assert get(client, "/mockup/1").status_code == 404


@pytest.mark.parametrize("base", [
    "", "http://board.example.com", "board.example.com", "https://board.example.com/path", "https://board.example.com?x=1",
    "https://user@board.example.com", "https://board.example.com@evil.example", "https://board.example.com\\evil.example",
    " https://board.example.com", "https://board.example.com:123456", "https://[::1]", "javascript:alert(1)",
])
def test_an_invalid_base_redirects_nothing_and_logs_a_line(client, on, base, caplog):
    on(base)
    with caplog.at_level("WARNING", logger="sala_web"):
        r = get(client, "/mockup/1")
    assert r.status_code == 404 and "location" not in r.headers
    assert any("SALA_CANVAS_FORWARD_URL" in m for m in caplog.messages), caplog.messages


def test_a_path_that_is_not_a_number_logs_nothing(client, on, caplog):
    on("http://bad.example")
    with caplog.at_level("WARNING", logger="sala_web"):
        get(client, "/mockup/abc")
    assert not caplog.messages


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete", "options"])
def test_nothing_but_get_and_head_is_allowed_and_never_redirected(client, on, method):
    on()
    for path in ("/mockup/1", "/mockup/abc", "/mockup"):
        r = client.request(method.upper(), path, content=b"x", follow_redirects=False)
        assert r.status_code == 405 and "location" not in r.headers and r.headers["allow"] == "GET, HEAD", (method, path)
        check_headers(r)


def test_the_settings_are_read_from_sala_config_per_request(client, monkeypatch, tmp_path):
    cfg = tmp_path / "config"
    cfg.write_text(f'SALA_CANVAS_FORWARD=on\nSALA_CANVAS_FORWARD_URL="{BOARD}"   # the board\n', encoding="utf-8")
    monkeypatch.setenv("SALA_CONFIG", str(cfg))
    assert get(client, "/mockup/5").headers["location"] == BOARD + "/canvas/5"
    cfg.write_text("SALA_CANVAS_FORWARD=off\n", encoding="utf-8")
    assert get(client, "/mockup/5").status_code == 404


def test_one_route_serves_the_whole_prefix_so_it_sits_behind_the_proxys_sign_in_like_the_rest(client):
    routes = [r for r in client.app.routes if getattr(r, "path", "").startswith("/mockup")]
    assert {r.path for r in routes} == {"/mockup/{n:path}", "/mockup"}
    assert len({r.endpoint for r in routes}) == 1


def test_forward_target_builds_from_the_base_and_the_integer_only():
    assert MK.forward_target("12", BOARD) == (BOARD + "/canvas/12", "")
    assert MK.forward_target("x", BOARD) == (None, "")
    url, why = MK.forward_target("12", "http://board.example.com")
    assert url is None and "SALA_CANVAS_FORWARD_URL" in why
    assert MK.forward_target("12\n", BOARD)[0] is None


def test_the_service_worker_leaves_mockup_addresses_alone():
    src = (STATIC / "sw.js").read_text()
    code = "\n".join(line for line in src.splitlines() if not line.lstrip().startswith("//"))
    handles_fetch = re.search(r"""addEventListener\(\s*["']fetch["']|\bonfetch\b""", code)
    assert not handles_fetch                                        # no fetch handler: the worker sees no request at all
    assert not re.search(r"\bcaches\b|\bCache\b|respondWith|navigationPreload|offline", code), code
    assert "/mockup/" in src                                        # the worker's comment says why, for whoever adds a handler


def test_a_chat_link_to_a_canvas_address_still_renders_as_a_card_that_links_it():
    cards = CP.cards("see [the design](/mockup/12) and /mockup/170 and https://sala.example.test/mockup/23", "sala.example.test")
    assert [(c["kind"], c["url"], c["n"]) for c in cards] == [("mockup", "/mockup/12", 12), ("mockup", "/mockup/170", 170), ("mockup", "/mockup/23", 23)]
    assert [c["title"] for c in cards] == ["", "", ""]              # no store is read: the page words each one "Canvas <n>"
