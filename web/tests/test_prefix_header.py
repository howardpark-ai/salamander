"""The path prefix per request (prefix_header.py, web/docs/spec/hosts.md): a trusted proxy sends X-Forwarded-Prefix and that request builds its links
and redirects under it; every other request builds them as SALA_WEB_PATH_PREFIX says.

  - the header counts only with SALA_TRUSTED_PROXY_KEY_FILE set and the key header right; without the key, with a wrong key or with the setting off it is ignored;
  - a value that is not a usable prefix (a `.` or `..` segment, a space, over 100 characters, empty) is ignored, never an error;
  - the setting keeps working alone, and the header beats it only on a trusted request;
  - nothing leaks from one request to the next, concurrent ones included, and a long-lived stream keeps its request's value for its whole life.
All values are invented."""

from __future__ import annotations

import asyncio
import json

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from sala_web.app import create_app
from sala_web.config import Settings, header_prefix, path_prefix
from sala_web.prefix_header import PrefixHeader

HOST = "sala.example.test"
KEY = "fake-key-for-tests-0002"
KEY_HEADER = "X-Stackshot-Proxy-Key"
PFX_HEADER = "X-Forwarded-Prefix"
SOURCE = "http://127.0.0.1:9/userinfo"


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in ("SALA_WEB_PATH_PREFIX", "SALA_WEB_TERMINAL_URL", "SALA_TRUSTED_PROXY_KEY_FILE", "SALA_TRUSTED_PROXY_KEY_HEADER", "SALA_OWNER_EMAILS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    keyfile = tmp_path / "proxy-key"
    keyfile.write_text(KEY + "\n")
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(keyfile))
    monkeypatch.setenv("SALA_ACCOUNT_SOURCE", SOURCE)
    return monkeypatch


def real_client(tmp_path):
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "salastate",
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    return TestClient(create_app(settings), base_url=f"https://{HOST}")


TRUSTED = {KEY_HEADER: KEY}


def ask(c, path="/", headers=None):
    return c.get(path, headers=headers or {}, follow_redirects=False)


def redirect_of(c, headers=None):
    r = ask(c, "/?arg=demo", headers)
    assert r.status_code == 302
    return r.headers["location"]


def signout_of(c, headers=None):
    """Where the menu's Sign out ends up: the row's link is sala-web's own sign-out, under the prefix, and that redirects to the proxy's."""
    h = {"Accept": "*/*", **(headers or {})}
    link = c.get("/api/account", headers=h).json()["signOut"]
    at = link.index("/app-signin/signout?to=sign-out")
    target = c.get(link[at:], headers=h, follow_redirects=False).headers["location"]      # the proxy stripped the prefix
    assert target == link[:at] + "/oauth2/sign_out", link
    return target


def test_a_trusted_header_puts_the_prefix_on_the_redirect_and_the_absolute_link(env, tmp_path):
    with real_client(tmp_path) as c:
        h = {**TRUSTED, PFX_HEADER: "/sessions"}
        assert redirect_of(c, h) == "/sessions/terminal?arg=demo"
        assert signout_of(c, h) == "/sessions/oauth2/sign_out"
        assert c.get("/api/config", headers={"Accept": "*/*", **h}).json()["terminalUrl"] == "/sessions/tty/?arg="


def test_the_prefix_does_not_leak_to_the_next_request(env, tmp_path):
    with real_client(tmp_path) as c:
        h = {**TRUSTED, PFX_HEADER: "/sessions"}
        assert redirect_of(c, h) == "/sessions/terminal?arg=demo"
        assert redirect_of(c) == "/terminal?arg=demo"
        assert signout_of(c) == "/oauth2/sign_out"
        assert c.get("/api/config", headers={"Accept": "*/*"}).json()["terminalUrl"] == "/tty/?arg="
        assert redirect_of(c, TRUSTED) == "/terminal?arg=demo"   # a key without the header is no prefix
        assert path_prefix() == ""


def test_the_header_is_ignored_without_the_key_or_with_a_wrong_one(env, tmp_path):
    with real_client(tmp_path) as c:
        assert redirect_of(c, {PFX_HEADER: "/sessions"}) == "/terminal?arg=demo"
        assert redirect_of(c, {KEY_HEADER: "wrong", PFX_HEADER: "/sessions"}) == "/terminal?arg=demo"
        assert redirect_of(c, {KEY_HEADER: "", PFX_HEADER: "/sessions"}) == "/terminal?arg=demo"
        assert signout_of(c, {PFX_HEADER: "/sessions"}) == "/oauth2/sign_out"


def test_the_header_is_ignored_when_no_key_file_is_set(env, tmp_path):
    env.delenv("SALA_TRUSTED_PROXY_KEY_FILE")
    with real_client(tmp_path) as c:
        assert redirect_of(c, {**TRUSTED, PFX_HEADER: "/sessions"}) == "/terminal?arg=demo"


def test_the_header_is_ignored_when_the_key_file_is_empty(env, tmp_path):
    (tmp_path / "proxy-key").write_text("")
    with real_client(tmp_path) as c:
        assert redirect_of(c, {KEY_HEADER: "", PFX_HEADER: "/sessions"}) == "/terminal?arg=demo"


@pytest.mark.parametrize("bad", ["..", "/..", "/a/../b", "/./a", ".", "a b", "/a b", "x" * 101, "/" + "x" * 100, "", "/", "/a?b", "https://x/y", "//a"])
def test_a_value_that_is_not_a_prefix_is_ignored_and_never_an_error(env, tmp_path, bad):
    with real_client(tmp_path) as c:
        r = ask(c, "/?arg=demo", {**TRUSTED, PFX_HEADER: bad})
        assert r.status_code == 302 and r.headers["location"] == "/terminal?arg=demo"


def test_the_longest_allowed_value_and_the_forms_of_a_good_one(env):
    assert header_prefix("x" * 100) == "/" + "x" * 100
    assert header_prefix("/" + "x" * 99) == "/" + "x" * 99   # 100 characters with the slash
    assert header_prefix("sessions") == "/sessions" and header_prefix("/a/b/") == "/a/b" and header_prefix("/.hidden") == "/.hidden"
    assert header_prefix(None) is None


def test_an_invalid_header_falls_back_to_the_setting(env, tmp_path):
    env.setenv("SALA_WEB_PATH_PREFIX", "/fixed")
    with real_client(tmp_path) as c:
        assert redirect_of(c, {**TRUSTED, PFX_HEADER: "/a/../b"}) == "/fixed/terminal?arg=demo"


def test_the_setting_alone_still_works_and_the_header_beats_it_only_when_trusted(env, tmp_path):
    env.setenv("SALA_WEB_PATH_PREFIX", "/fixed")
    with real_client(tmp_path) as c:
        assert redirect_of(c) == "/fixed/terminal?arg=demo"
        assert signout_of(c) == "/fixed/oauth2/sign_out"
        assert redirect_of(c, {PFX_HEADER: "/sessions"}) == "/fixed/terminal?arg=demo"
        assert redirect_of(c, {KEY_HEADER: "wrong", PFX_HEADER: "/sessions"}) == "/fixed/terminal?arg=demo"
        assert redirect_of(c, {**TRUSTED, PFX_HEADER: "/sessions"}) == "/sessions/terminal?arg=demo"
        assert redirect_of(c) == "/fixed/terminal?arg=demo"


def test_an_explicit_terminal_address_is_kept_under_a_trusted_header(env, tmp_path):
    env.setenv("SALA_WEB_TERMINAL_URL", "/elsewhere/tty/?arg=")
    with real_client(tmp_path) as c:
        assert c.get("/api/config", headers={"Accept": "*/*", **TRUSTED, PFX_HEADER: "/sessions"}).json()["terminalUrl"] == "/elsewhere/tty/?arg="


# A small app of its own for what the real one cannot show: a stream that outlives the first bytes, and requests that overlap.

def probe_app():
    async def now(request: Request):
        return JSONResponse({"prefix": path_prefix()})

    async def slow(request: Request):
        await asyncio.sleep(float(request.query_params.get("wait", "0")))
        return JSONResponse({"prefix": path_prefix()})

    async def stream(request: Request):
        async def body():
            for _ in range(3):
                await asyncio.sleep(0.02)
                yield f"data: {path_prefix()}\n\n"
        return StreamingResponse(body(), media_type="text/event-stream")

    return PrefixHeader(Starlette(routes=[Route("/now", now), Route("/slow", slow), Route("/stream", stream)]))


def test_a_stream_keeps_its_requests_prefix_for_its_whole_life(env):
    with TestClient(probe_app(), base_url=f"https://{HOST}") as c:
        with c.stream("GET", "/stream", headers={**TRUSTED, PFX_HEADER: "/sessions"}) as r:
            body = r.read().decode()
        assert body.count("data: /sessions\n\n") == 3
        with c.stream("GET", "/stream") as r:
            assert r.read().decode().count("data: \n\n") == 3


def test_overlapping_requests_each_see_their_own_prefix(env):
    app = probe_app()

    async def call(i):
        if i % 3 == 0:
            extra = [(KEY_HEADER.lower().encode(), KEY.encode()), (PFX_HEADER.lower().encode(), f"/p{i}".encode())]
        elif i % 3 == 1:
            extra = [(PFX_HEADER.lower().encode(), f"/p{i}".encode())]   # no key: ignored
        else:
            extra = []
        scope = {"type": "http", "method": "GET", "path": "/slow", "raw_path": b"/slow", "query_string": f"wait={0.05 * (i % 4)}".encode(),
                 "headers": [(b"host", HOST.encode()), *extra], "scheme": "https", "server": (HOST, 443), "client": ("127.0.0.1", 1), "http_version": "1.1"}
        sent = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            sent.append(message)
        await app(scope, receive, send)
        return json.loads(b"".join(m.get("body", b"") for m in sent))["prefix"], (f"/p{i}" if i % 3 == 0 else "")

    async def run():
        return await asyncio.gather(*(call(i) for i in range(24)))
    for got, want in asyncio.run(run()):
        assert got == want
    assert path_prefix() == ""
