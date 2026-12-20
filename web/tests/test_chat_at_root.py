"""The chat view and a session's view at a proxy's own root (routes_pages.py, static/address.js, web/readme/250-hosts.md).

A trusted proxy that serves /chat and /s/<ref> at its root, and everything else under a prefix, sends X-Forwarded-Prefix with those requests:
  - the page's <base> is "<prefix>/" (assets and fetches stay under the prefix) and it carries data-pages="<prefix>", which address.js reads;
  - the 302s of those paths (a name to the chat or to an id, "no chat session" to the root) are root-absolute or under the prefix, never relative to the base;
  - without the header, or with one that is not trusted, the page and the redirects are what they were.
All values are invented."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest
from starlette.testclient import TestClient

from sala_web.app import create_app
from sala_web.config import Settings
from test_addresses import ADDRESS_JS

HOST = "sala.example.test"
KEY = "fake-key-for-tests-0003"
KEY_HEADER = "X-Stackshot-Proxy-Key"
PFX = {"X-Forwarded-Prefix": "/sessions"}
ROOT = {"X-Forwarded-Chat-Root": "1"}
PFX_ONLY = {KEY_HEADER: KEY, **PFX}
TRUSTED = {KEY_HEADER: KEY, **PFX, **ROOT}
BASE = re.compile(r'<base href="([^"]*)"([^>]*)>')
ID = "0a1b2c3d-1111-4222-8333-444455556666"
NODE = shutil.which("node")


@pytest.fixture
def client(tmp_path, monkeypatch):
    for k in ("SALA_WEB_PATH_PREFIX", "SALA_TRUSTED_PROXY_KEY_HEADER", "SALA_OWNER_EMAILS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    (tmp_path / "proxy-key").write_text(KEY + "\n")
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(tmp_path / "proxy-key"))
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-chat")
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    state = tmp_path / "salastate"
    state.mkdir()
    rows = {ID: {"id": ID, "name": "other-one", "aliases": [], "project": "projects/demo", "role": "back", "state": "live", "created": "2026-01-01T00:00:00Z",
                 "retired_at": None, "transcripts": []}}
    (state / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": rows}))
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=state,
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    with TestClient(create_app(settings), base_url=f"https://{HOST}") as c:
        yield c


def get(c, path, headers=None):
    return c.get(path, headers=headers or {}, follow_redirects=False)


def base_of(r):
    return BASE.search(r.text).groups()


@pytest.mark.parametrize("path", ["/chat", f"/s/{ID}", "/overview"])
def test_a_trusted_prefix_puts_the_base_under_it_and_marks_the_page(client, path):
    r = get(client, path, TRUSTED)
    assert r.status_code == 200 and base_of(r) == ("/sessions/", ' data-pages="/sessions"')


@pytest.mark.parametrize("path, base", [("/chat", "./"), (f"/s/{ID}", "../"), ("/overview", "./")])
def test_without_the_header_the_page_is_what_it_was(client, path, base):
    r = get(client, path)
    assert base_of(r) == (base, "") and "data-pages" not in r.text
    assert get(client, path, {KEY_HEADER: KEY}).text == r.text   # a key alone is no prefix


@pytest.mark.parametrize("headers", [{**PFX, **ROOT}, {KEY_HEADER: "wrong", **PFX, **ROOT}, {KEY_HEADER: "", **PFX, **ROOT}, {KEY_HEADER: KEY, "X-Forwarded-Prefix": "/a/../b", **ROOT},
                                     {KEY_HEADER: KEY, **ROOT}, PFX_ONLY, {**PFX_ONLY, "X-Forwarded-Chat-Root": "true"}, {**PFX_ONLY, "X-Forwarded-Chat-Root": "0"}, {**PFX_ONLY, "X-Forwarded-Chat-Root": "11"}])
def test_a_forged_or_unusable_prefix_is_ignored(client, headers):
    r = get(client, "/chat", headers)
    assert base_of(r) == ("./", "") and "data-pages" not in r.text
    s = get(client, f"/s/{ID}", headers)
    assert base_of(s) == ("../", "") and "data-pages" not in s.text


def test_the_redirects_of_a_name_are_root_pages_from_a_trusted_prefix(client):
    r = get(client, "/s/other-one?x=1", TRUSTED)
    assert (r.status_code, r.headers["location"]) == (302, f"/s/{ID}?x=1")
    assert get(client, "/s/demo-chat", TRUSTED).headers["location"] == "/chat"
    assert get(client, "/s/no-such", TRUSTED).headers["location"] == "/chat"
    # untouched without the header: relative to the page
    assert get(client, "/s/other-one?x=1").headers["location"] == f"../s/{ID}?x=1"
    assert get(client, "/s/no-such", PFX_ONLY).headers["location"] == "../chat"   # the prefix alone keeps the old meaning
    assert get(client, "/s/other-one", {KEY_HEADER: KEY, **ROOT}).headers["location"] == f"../s/{ID}"


def test_chat_with_no_chat_session_goes_to_the_prefix_root_from_a_trusted_prefix(client, monkeypatch):
    monkeypatch.delenv("SALA_CHAT_SESSION")
    assert get(client, "/chat", TRUSTED).headers["location"] == "/sessions/"
    assert get(client, "/chat").headers["location"] == "./"
    assert get(client, "/chat", PFX_ONLY).headers["location"] == "./"


def test_the_prefix_alone_leaves_the_page_and_the_redirects_as_they_were(client):
    for path in ("/chat", f"/s/{ID}", "/overview"):
        assert get(client, path, PFX_ONLY).text == get(client, path, {KEY_HEADER: KEY}).text
    assert "data-pages" not in get(client, "/chat", PFX_ONLY).text


def test_the_prefix_does_not_leak_to_the_next_page(client):
    assert base_of(get(client, "/chat", TRUSTED))[0] == "/sessions/"
    assert base_of(get(client, "/chat", PFX_ONLY))[0] == "./"
    assert base_of(get(client, "/chat"))[0] == "./"


# the script itself, under node (the browser run is test_chat_at_root_ui.py)
HARNESS = """
const vm = require("vm"), code = require("fs").readFileSync(%s, "utf8");
const load = (href, base, pages) => {
  const location = new URL(href), replaced = [];
  const tag = { href: base, dataset: pages ? { pages } : {} };
  Object.defineProperty(tag, "href", { get() { return new URL(this._a, location.href).href; }, set(v) { this._a = v; } });
  tag.href = base;
  const document = { querySelector: () => tag, get baseURI() { return tag.href; }, documentElement: { dataset: { ui: "v3" } } };
  const history = { state: null, replaceState: (s, _, url) => { replaced.push(url); } };
  const window = {};
  vm.runInNewContext(code, { window, document, location, history, URL, Map });
  return window.SalaAddress;
};
"""


def run_node(body: str):
    r = subprocess.run([NODE, "-e", HARNESS % json.dumps(str(ADDRESS_JS)) + body], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_address_js_builds_the_two_root_pages_at_the_root_and_the_rest_under_the_prefix():
    out = run_node("""
const A = load("https://x.test/chat", "/sessions/", "/sessions");
const B = load("https://x.test/sessions/overview", "/sessions/", "");
console.log(JSON.stringify({
  chat: A.url("#chat"), s: A.url("#s=abc"), ov: A.url("#sessions"), lane: A.url("#lane=7"), root: A.url(""),
  here: A.here(), readChat: A.read(new URL("https://x.test/chat")), readS: A.read(new URL("https://x.test/s/abc")),
  readOv: A.read(new URL("https://x.test/sessions/overview")), readOther: A.read(new URL("https://x.test/other")),
  plain: B.url("#chat"), plainRead: B.read(new URL("https://x.test/chat")),
}));""")
    assert out == {"chat": "https://x.test/chat", "s": "https://x.test/s/abc", "ov": "https://x.test/sessions/overview", "lane": "https://x.test/sessions/lane/7",
                   "root": "https://x.test/sessions/", "here": "#chat", "readChat": "#chat", "readS": "#s=abc", "readOv": "#sessions", "readOther": None,
                   "plain": "https://x.test/sessions/chat", "plainRead": None}
