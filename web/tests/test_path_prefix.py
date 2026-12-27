"""The app served under a path prefix (SALA_WEB_PATH_PREFIX, docs/web-proxy.md *Under a path prefix*) behind a strip-prefix proxy, and unchanged without one.

The proxy is a few lines of ASGI in front of the real app: it removes `/pfx` from the path (and the raw path), keeps the Host and every other header, and
passes the body through, which is what a strip-prefix route of a reverse proxy does. The app has no route of its own for the prefix.

What a wrong answer costs: a page that loads from `/` (the site root, another app or a 404) instead of the prefix, a Sign out row or a terminal frame that
leaves the prefix, a redirect that lands outside it, or, with no prefix set, any of those values changing from what a root-served app has always sent.

Not covered: the browser drawing the page (the script lines that build the two root links are checked as source here, and run in a browser by the menu's
and the terminal's own tests), ttyd's own websocket address under a prefix (a real ttyd behind a real proxy), the proxy's redirect of the bare prefix."""

from __future__ import annotations

import json
import os
import re

import pytest
from starlette.testclient import TestClient

from sala_web import appconst
from sala_web import sessions as S
from sala_web.app import STATIC, create_app
from sala_web.config import Settings, path_prefix

HOST = "sala.example.test"
PFX = "/pfx"
SOURCE = "http://127.0.0.1:9/userinfo"   # a gate that is set and not answering: the account answer still names its rows


def strip_prefix(app, prefix: str):
    """A strip-prefix reverse proxy: /pfx/x -> /x, Host unchanged; the bare /pfx is the proxy's own redirect to /pfx/ (not the app's)."""
    async def proxy(scope, receive, send):
        if scope["type"] != "http":
            return await app(scope, receive, send)
        path = scope["path"]
        if path == prefix:
            return await send_redirect(send, prefix + "/")
        if not path.startswith(prefix + "/"):
            return await send_redirect(send, None)
        inner = dict(scope, path=path[len(prefix):])
        raw = scope.get("raw_path")
        if raw is not None:
            inner["raw_path"] = raw[len(prefix):]
        return await app(inner, receive, send)
    return proxy


async def send_redirect(send, to):
    await send({"type": "http.response.start", "status": 301 if to else 404, "headers": [(b"location", to.encode())] if to else []})
    await send({"type": "http.response.body", "body": b""})


def build(tmp_path, monkeypatch, prefix: str):
    cfg = tmp_path / "no-config"   # sala's own config file is not read
    monkeypatch.setenv("SALA_CONFIG", str(cfg))
    for name in ("SALA_WEB_PATH_PREFIX", "SALA_WEB_TERMINAL_URL"):
        monkeypatch.delenv(name, raising=False)
    if prefix:
        monkeypatch.setenv("SALA_WEB_PATH_PREFIX", prefix)
    monkeypatch.setenv("SALA_ACCOUNT_SOURCE", SOURCE)
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "salastate",
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    pid = os.getpid()   # this test process stands in for a live session
    rec = {"pid": pid, "sessionId": "a" * 8 + "-0000-0000-0000-000000000000", "cwd": "/srv/u/demo", "name": "me",
           "status": "idle", "tmux": "", "procStart": S.proc_start(pid)}
    (claude / "sessions" / f"{pid}.json").write_text(json.dumps(rec))
    app = create_app(settings)
    return app, pid, prefix


@pytest.fixture(params=["", PFX])
def site(request, tmp_path, monkeypatch):
    """(client, where, pid): `where` is what a browser's address has before the app's own path, "" or "/pfx"."""
    app, pid, where = build(tmp_path, monkeypatch, request.param)
    front = strip_prefix(app, where) if where else app
    with TestClient(front, base_url=f"https://{HOST}") as c:
        c.app_state = app
        yield c, where, pid


def test_the_setting_is_one_normalized_path_or_nothing(monkeypatch, tmp_path):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "none"))
    for raw, want in (("", ""), ("/", ""), ("pfx", "/pfx"), ("/pfx/", "/pfx"), (" /a/b ", "/a/b"), ("/a b", ""), ("/a?b", ""), ("https://x/y", "")):
        monkeypatch.setenv("SALA_WEB_PATH_PREFIX", raw)
        assert path_prefix() == want, raw
    monkeypatch.delenv("SALA_WEB_PATH_PREFIX")
    assert path_prefix() == ""


def test_the_page_is_served_at_exactly_the_base_and_links_nothing_outside_it(site):
    c, where, _ = site
    r = c.get(where + "/", headers={"Accept": "text/html"})
    assert r.status_code == 200 and '<base href="./">' in r.text
    # every address the page and its scripts make is relative to <base>: none starts at the site root
    for tag in re.findall(r"""\b(?:href|src|action)=["']([^"']*)["']""", r.text):
        assert not tag.startswith("/") or tag.startswith("//"), tag
    assert 'rel="manifest" href="manifest.webmanifest"' in r.text
    if where:
        assert c.get("/", follow_redirects=False).status_code == 404   # outside the prefix is not the app
        bare = c.get(where, follow_redirects=False)
        assert bare.status_code == 301 and bare.headers["location"] == where + "/"   # the proxy's redirect, not the app's


def test_a_script_relative_call_the_static_files_and_the_manifest_work_through_the_proxy(site):
    c, where, _ = site
    cfg = c.get(where + "/api/config", headers={"Accept": "*/*"})
    assert cfg.status_code == 200
    assert c.get(where + "/api/sessions", headers={"Accept": "*/*"}).status_code == 200
    for path in ("/static/app.js", "/static/style.css", "/manifest.webmanifest", "/sw.js"):
        assert c.get(where + path).status_code == 200, path
    man = c.get(where + "/manifest.webmanifest").json()
    assert man["start_url"] == "./" and man["scope"] == "./" and all(not i["src"].startswith("/") for i in man["icons"])
    # a write is judged by Origin against the Host, which the proxy passes on unchanged: the prefix is no part of either
    ok = c.put(where + "/api/prefs", json={"showAll": True}, headers={"Origin": f"https://{HOST}"})
    assert ok.status_code == 200
    bad = c.put(where + "/api/prefs", json={"showAll": False}, headers={"Origin": "https://other.example.test"})
    assert bad.status_code == 403


def test_the_stream_answers_through_the_proxy_with_its_first_bytes(site):
    c, where, pid = site
    c.app_state.state.shutting_down.set()   # the stream ends at once instead of tailing
    with c.stream("GET", f"{where}/api/s/{pid}/stream", headers={"Accept": "text/event-stream"}) as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        body = r.read().decode()
    assert body.startswith(f"retry: {appconst.SSE_RETRY_MS}\n\n") and "event: version" in body
    assert not re.search(r"""(?:^|\s)(?:data|id): ?/""", body)


def test_the_sign_out_rows_start_with_the_prefix(site):
    c, where, _ = site
    doc = c.get(where + "/api/account", headers={"Accept": "*/*"}).json()
    assert doc["source"] is True
    assert doc["signOut"] == where + "/app-signin/signout?to=sign-out" and doc["switch"] == where + "/app-signin/signout?to=switch"
    rd = "%2F" if not where else "%2Fpfx%2F"
    assert c.get(doc["signOut"], follow_redirects=False).headers["location"] == where + "/oauth2/sign_out"
    assert c.get(doc["switch"], follow_redirects=False).headers["location"] == f"{where}/oauth2/sign_out?rd={rd}oauth2%2Fstart"
    app_ua = c.get(where + "/api/account", headers={"Accept": "*/*", "User-Agent": "Mozilla/5.0 salaapp/1.2.3"}).json()
    assert app_ua["signOut"] == app_ua["switch"] == where + "/app-signin/signout"


def test_a_redirect_lands_inside_the_prefix(site):
    c, where, _ = site
    # ttyd's old link form
    r = c.get(where + "/?arg=demo", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == where + "/terminal?arg=demo"
    # the app's own sign-out (the app's cookie cleared, back to the root of the app)
    r = c.get(where + "/app-signin/signout", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == where + "/"
    # the relative redirects stay relative: they resolve against the page's own address, so the prefix is kept by the browser
    assert c.get(where + "/sessions", follow_redirects=False).headers["location"] == "./overview"
    assert c.get(where + "/v3/overview", follow_redirects=False).headers["location"] == "../overview"


def test_the_terminal_address_is_under_the_prefix_and_the_page_is_served(site):
    c, where, _ = site
    assert c.get(where + "/api/config", headers={"Accept": "*/*"}).json()["terminalUrl"] == where + "/tty/?arg="
    r = c.get(where + "/terminal?arg=demo", headers={"Accept": "text/html"})
    assert r.status_code == 200 and "terminal.js" in r.text
    for tag in re.findall(r"""\b(?:href|src|action)=["']([^"']*)["']""", r.text):
        assert not tag.startswith("/") or tag.startswith("//"), tag


def test_an_explicit_terminal_address_is_kept_as_written(tmp_path, monkeypatch):
    app, _, _ = build(tmp_path, monkeypatch, PFX)
    monkeypatch.setenv("SALA_WEB_TERMINAL_URL", "/elsewhere/tty/?arg=")
    claude = tmp_path / "claude"
    s = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, tmux_socket_name="x", roles_cmd=["false"])
    assert s.terminal_url == "/elsewhere/tty/?arg=" and s.path_prefix == PFX


def test_the_scripts_build_their_two_root_links_from_the_page_base_not_a_literal():
    # the three places that had the site root written in: the menu's Sign out row, the Terminal tab's and the full-size terminal's default address
    menu = (STATIC / "v3-menu.js").read_text()
    assert 'href: new URL("oauth2/sign_out", document.baseURI).pathname' in menu
    for name in ("app.js", "terminal.js"):
        assert 'new URL("tty/?arg=", document.baseURI)' in (STATIC / name).read_text(), name
    # and no script (the vendored files left out) writes either address as a literal any more
    for f in sorted(STATIC.glob("*.js")):
        for n, line in enumerate(f.read_text().splitlines(), 1):
            code = line.split("//")[0] if "//" in line and "://" not in line else line
            assert not re.search(r"""["'`]/(?:tty/|oauth2/|terminal\b|app-signin/)""", code), f"{f.name}:{n}: {line.strip()[:120]}"


def test_without_a_prefix_every_value_is_what_a_root_served_app_always_sent(tmp_path, monkeypatch):
    app, _, _ = build(tmp_path, monkeypatch, "")
    with TestClient(app, base_url=f"https://{HOST}") as c:
        assert c.get("/api/config", headers={"Accept": "*/*"}).json()["terminalUrl"] == "/tty/?arg="
        doc = c.get("/api/account", headers={"Accept": "*/*"}).json()
        assert doc["signOut"] == "/app-signin/signout?to=sign-out" and doc["switch"] == "/app-signin/signout?to=switch"
        assert c.get(doc["switch"], follow_redirects=False).headers["location"] == "/oauth2/sign_out?rd=%2Foauth2%2Fstart"
        assert c.get("/?arg=x", follow_redirects=False).headers["location"] == "/terminal?arg=x"
        assert c.get("/app-signin/signout", follow_redirects=False).headers["location"] == "/"
