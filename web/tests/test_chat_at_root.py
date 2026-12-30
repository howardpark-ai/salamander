"""The pages at the root of the address (prefix_header.chat_root_prefix, web/docs/spec/hosts.md): a trusted front server that serves the app under a
prefix and sends `X-Forwarded-Chat-Root: 1` has every page at the root of its own address; assets, the API, the service worker and the terminal stay
under the prefix.

  - without the header, or from a sender that does not pass the proxy-key check, nothing is different;
  - with it, the pages link to the root addresses, /search is find, and the addresses that can be told apart redirect for good;
  - the header chooses addresses only: every page answers the same account the same way.
The server's side and the scripts' own rules (node). All values are invented."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import uuid
from urllib.parse import parse_qs, urlsplit

import pytest
from starlette.testclient import TestClient

from sala_web import app as A
from sala_web import pagetitle as PT
from sala_web import wheresight as WS
from sala_web.config import Settings

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")

HOST = "sala.example.test"
KEY = "fake-key-for-tests-0002"
PROXIED = {"X-Stackshot-Proxy-Key": KEY, "X-Forwarded-Prefix": "/sessions"}
ROOT = {**PROXIED, "X-Forwarded-Chat-Root": "1"}
CHAT_ID, OTHER_ID, HELP_ID = (str(uuid.uuid4()) for _ in range(3))   # made at run time: the registry's ids
PAGES = ["/chat", f"/s/{OTHER_ID}", "/agents", "/machines", "/usage", "/lane/api", "/jobs", "/jobs/nightly-sync", "/jobs/nightly-sync/on/box-b",
         "/new", "/side", "/find", "/harness", "/board"]
# every address a client without the header, or with one that does not count, is asked here
EVERY = PAGES + ["/", "/overview", "/search", "/list", "/schedules", "/sessions", "/s/demo-chat", "/s/demo-other", "/old", "/v3/s/demo-chat", "/terminal",
                 "/manifest.webmanifest", "/sw.js", "/find/", "/?arg=demo", "/search?q=zebra"]


def row(sid: str, name: str) -> dict:
    return {"id": sid, "name": name, "aliases": [], "project": None, "role": None, "state": "live", "created": "2026-01-01T00:00:00Z", "retired_at": None}


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in ("SALA_WEB_PATH_PREFIX", "SALA_WEB_TERMINAL_URL", "SALA_TRUSTED_PROXY_KEY_HEADER", "SALA_OWNER_EMAILS", "SALA_OWNER_IDENTITY_HEADER",
              "SALA_BOARD_URL", "SALA_REQUIRE_SIGNIN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    keyfile = tmp_path / "proxy-key"
    keyfile.write_text(KEY + "\n")
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(keyfile))
    monkeypatch.setenv("SALA_ACCOUNT_SOURCE", "http://127.0.0.1:9/userinfo")
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-chat")
    monkeypatch.setenv("SALA_HELP_SESSION", "demo-help")
    monkeypatch.setattr(WS, "note", lambda request, settings: None)
    return monkeypatch


@pytest.fixture
def client(env, tmp_path):
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    (tmp_path / "sala").mkdir()
    rows = {CHAT_ID: row(CHAT_ID, "demo-chat"), OTHER_ID: row(OTHER_ID, "demo-other"), HELP_ID: row(HELP_ID, "demo-help")}
    (tmp_path / "sala" / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": rows}))
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "sala",
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    with TestClient(A.create_app(settings), base_url=f"https://{HOST}") as c:
        yield c


def ask(c, path, headers):
    return c.get(path, headers=headers, follow_redirects=False)


def answer(r) -> tuple:
    return r.status_code, {k: v for k, v in r.headers.items() if k not in ("date", "set-cookie")}, r.content


def links(text: str) -> list[str]:
    return [h for h in re.findall(r'<a\s[^>]*?href="([^"]*)"', text) if not h.startswith(("http:", "https:", "#"))]


# ── without the header, or from a sender it does not count from ───────────────

def test_without_the_header_the_pages_are_where_they_were(client):
    page = ask(client, "/", PROXIED)
    assert page.status_code == 200 and '<base href="./">' in page.text and "data-pages" not in page.text
    assert {"usage", "new", "side", f"s/{HELP_ID}"} <= set(links(page.text))
    assert ask(client, "/search", PROXIED).status_code == 200
    assert [ask(client, p, PROXIED).status_code for p in ("/find", "/find/", "/find?q=a")] == [404, 404, 404]
    assert client.post("/find", headers=PROXIED).status_code == 404
    for path, to in (("/list", "agents"), ("/schedules", "jobs"), ("/sessions", "./agents"), ("/v3", "./"), ("/v3/search?q=a", "../search?q=a")):
        r = ask(client, path, PROXIED)
        assert (r.status_code, r.headers["location"]) == (302, to), path
    # the file, under stackshot's name and icons (test_stackshot_titles.py)
    was = json.loads((A.STATIC / "manifest.webmanifest").read_text())
    assert ask(client, "/manifest.webmanifest", PROXIED).json() == {**was, **PT.STACKSHOT_APP}


@pytest.mark.parametrize("sent", [{"X-Forwarded-Chat-Root": "1"}, {"X-Forwarded-Chat-Root": "1", "X-Forwarded-Prefix": "/sessions"},
                                  {"X-Forwarded-Chat-Root": "1", "X-Forwarded-Prefix": "/sessions", "X-Stackshot-Proxy-Key": "fake-wrong-key"},
                                  {**PROXIED, "X-Forwarded-Chat-Root": "0"}, {**PROXIED, "X-Forwarded-Chat-Root": "true"},
                                  {"X-Stackshot-Proxy-Key": KEY, "X-Forwarded-Chat-Root": "1"}],
                         ids=["no-key", "prefix-no-key", "wrong-key", "value-0", "value-true", "no-prefix"])
def test_a_header_that_does_not_count_changes_no_answer(client, sent):
    without = {k: v for k, v in sent.items() if k != "X-Forwarded-Chat-Root"}
    for path in EVERY:
        assert answer(ask(client, path, sent)) == answer(ask(client, path, without)), path


def test_a_header_that_does_not_count_passes_no_sign_in_gate(env, client):
    env.setenv("SALA_REQUIRE_SIGNIN", "1")
    for path in EVERY:
        assert answer(ask(client, path, {"X-Forwarded-Chat-Root": "1"})) == answer(ask(client, path, {})), path


# ── with it ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("path", PAGES)
def test_every_page_names_the_prefix_as_its_root_and_links_to_the_root_addresses(client, path):
    r = ask(client, path, ROOT)
    assert r.status_code == 200, (path, r.status_code, r.headers.get("location"))
    assert '<base href="/sessions/" data-pages>' in r.text and "{{" not in r.text
    found = set(links(r.text))
    assert {"/chat", "/usage", "/new", "/side", "/harness", f"/s/{HELP_ID}"} <= found, found
    assert {h for h in found if not h.startswith("/")} == {"terminal"}, found   # the terminal stays under the app's root
    # assets stay relative, so <base> takes them under the prefix
    assert 'src="static/address.js?v=' in r.text and 'href="manifest.webmanifest"' in r.text


def test_every_page_link_is_an_address_the_server_answers_with_no_redirect(client):
    for href in links(ask(client, "/chat", ROOT).text):
        r = ask(client, "/" + href.lstrip("/"), ROOT)
        assert r.status_code == 200, (href, r.status_code)


@pytest.mark.parametrize("path, to", [
    ("/chat", "/chat"), ("/", "/chat"), ("/s/demo-other?debug=1", "/s/demo-other?debug=1"), ("/search?q=a", "/find?q=a"),
    ("/board?board=x", "/board?board=x"), ("/terminal?arg=demo", "/sessions/terminal?arg=demo"), ("/?arg=demo", "/sessions/?arg=demo")])
def test_signing_in_lands_on_the_page_s_address_at_the_root(env, client, path, to):
    env.setenv("SALA_REQUIRE_SIGNIN", "1")
    env.setenv("SALA_BOARD_URL", f"https://{HOST}")
    r = ask(client, path, {**ROOT, "Accept": "text/html"})
    assert r.status_code == 302 and parse_qs(urlsplit(r.headers["location"]).query)["next"] == [to], r.headers["location"]


def test_the_terminal_page_stays_and_its_links_move(client):
    r = ask(client, "/terminal", ROOT)
    assert r.status_code == 200
    assert {"/chat", "/find", "/agents", "/usage", "/jobs", "/machines"} == set(links(r.text))
    assert 'src="static/terminal.js?v=' in r.text


@pytest.mark.parametrize("path, to", [
    ("/", "/chat"), ("/?debug=timing", "/chat?debug=timing"), ("/search", "/find"), ("/search?q=zebra&hours=24", "/find?q=zebra&hours=24"),
    ("/list?x=1", "/agents?x=1"), ("/schedules", "/jobs"), ("/sessions", "/agents"), ("/old", "/chat"), ("/v3", "/chat"),
    ("/v3/s/demo-chat?debug=1", "/s/demo-chat?debug=1"), ("/v3/search?q=a", "/find?q=a"), ("/old/list", "/agents"), ("/v3/s/a%2Fb", "/s/a%2Fb"),
    ("/v3/jobs/nightly-sync/on/box-b", "/jobs/nightly-sync/on/box-b")])
def test_an_address_the_server_can_tell_apart_redirects_for_good(client, path, to):
    r = ask(client, path, ROOT)
    assert (r.status_code, r.headers["location"], r.headers["cache-control"]) == (301, to, "no-store")


def test_what_is_no_page_redirects_as_before(client):
    for path in ("/v3/terminal", "/v3/api/config", "/v3//evil.example.test", "/old/%2F%2Fevil.example.test"):
        r, before = ask(client, path, ROOT), ask(client, path, PROXIED)
        assert (r.status_code, r.headers["location"]) == (before.status_code, before.headers["location"]), path
        assert r.headers["location"].startswith("."), path   # relative: no other host
    assert ask(client, "/?arg=demo", ROOT).headers["location"] == "/sessions/terminal?arg=demo"


def test_a_name_address_reaches_the_root_addresses(client):
    for name, to in (("demo-chat", "/chat"), ("demo-other", f"/s/{OTHER_ID}"), ("unknown-name", "/chat")):
        r = ask(client, f"/s/{name}", ROOT)
        assert r.status_code == 302 and str(r.url.join(r.headers["location"]).path) == to, (name, r.headers.get("location"))


def test_with_no_chat_session_the_root_leads_to_the_usage_page_and_chat_is_left_to_the_front_server(env, client):
    env.delenv("SALA_CHAT_SESSION")
    r = ask(client, "/", ROOT)
    assert (r.status_code, r.headers["location"]) == (301, "/overview")   # which answers by account
    r = ask(client, "/overview", ROOT)
    assert (r.status_code, r.headers["location"]) == (301, "/usage")
    r = ask(client, "/chat", ROOT)
    assert (r.status_code, r.headers["location"]) == (302, "./")   # as without the header: the front server says what its "/" is then
    assert ask(client, "/usage", ROOT).status_code == 200
    assert ask(client, "/manifest.webmanifest", ROOT).json()["start_url"] == "/overview"


def test_the_manifest_takes_the_whole_address_and_keeps_the_app_s_identity(client):
    was = json.loads((A.STATIC / "manifest.webmanifest").read_text())
    r = ask(client, "/manifest.webmanifest", ROOT)
    assert r.headers["content-type"].startswith("application/manifest+json") and r.headers["cache-control"] == "no-cache"
    # the installed app's identity is its old start_url, the prefix
    assert r.json() == {**was, **PT.STACKSHOT_APP, "id": "/sessions/", "start_url": "/chat", "scope": "/"}


@pytest.mark.parametrize("signed", [{}, {"X-Forwarded-User": "user@example.test"}], ids=["another", "owner"])
def test_a_page_answers_the_same_account_the_same_way(env, client, signed):
    env.setenv("SALA_OWNER_EMAILS", "user@example.test")
    env.setenv("SALA_OWNER_IDENTITY_HEADER", "X-Forwarded-User")
    for path in PAGES + ["/terminal", "/s/demo-chat"]:
        old = {"/find": "/search"}.get(path, path)
        was, now = ask(client, old, {**PROXIED, **signed}), ask(client, path, {**ROOT, **signed})
        assert now.status_code == was.status_code, path
        assert ('data-owner="0"' in now.text) == ('data-owner="0"' in was.text), path
    assert ask(client, "/terminal", {**ROOT, **signed}).status_code == (200 if signed else 403)


# ── the scripts' own rules ───────────────────────────────────────────────────
# `load(path, pages)`: address.js run for the page's v3 at `path` of BOARD whose <base> reads "/sessions/", with data-pages or without
HARNESS = """
const vm = require("vm"), code = require("fs").readFileSync(%s, "utf8");
const BOARD = "https://board.example.test";
const load = (path, pages = true, board = "/") => {
  let attr = "/sessions/"; const location = new URL(BOARD + path), replaced = [];
  const tag = { dataset: pages ? { pages: "" } : {}, get href() { return new URL(attr, location.href).href; }, set href(v) { attr = v; } };
  const link = { dataset: {}, getAttribute: () => board };
  const document = { querySelector: () => tag, get baseURI() { return tag.href; }, documentElement: { dataset: { ui: "v3" } }, getElementById: () => link };
  const history = { state: null, replaceState: (state, _, url) => { replaced.push(url); location.href = new URL(url, tag.href).href; } };
  const window = {};
  vm.runInNewContext(code, { window, document, location, history, URL, Map });
  return { A: window.SalaAddress, location, replaced, at: (p) => new URL(BOARD + p) };
};
"""


def run_node(body: str):
    script = HARNESS % json.dumps(str(A.STATIC / "address.js")) + body
    r = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


FORMS = [("", "/"), ("#chat", "/chat"), ("#sessions", "/agents"), ("#machines", "/machines"), ("#usage", "/usage"), ("#new", "/new"),
         ("#harness", "/harness"), ("#jobs", "/jobs"), ("#job=nightly-sync&on=box-b", "/jobs/nightly-sync/on/box-b"), ("#lane=api", "/lane/api"),
         ("#s=demo-main", "/s/demo-main"), ("#search", "/find"), ("#search?q=zebra&hours=24", "/find?q=zebra&hours=24"), ("#side=", "/side"),
         ("#side=item%2338", "/side?item%2338"), ("#board=", "/board"), ("#board=/items/7", "/items/7"), ("#board=/quay/canvas/3", "/quay/canvas/3"), ("#board=/?item=a", "/board?/?item=a")]


@needs_node
def test_a_view_becomes_its_address_at_the_root_and_is_read_back():
    got = run_node(f"""console.log(JSON.stringify({json.dumps(FORMS)}.map(([view, path]) => {{
      const from = load("/chat"), there = load(path);
      return [from.A.path(view), from.A.url(view), there.A.here(), there.replaced]; }})));""")
    for (view, path), (name, url, here, replaced) in zip(FORMS, got, strict=True):
        assert (name, url) == (path, "https://board.example.test" + path), view
        assert replaced == [], (view, replaced)
        assert here == view, (view, here)


@needs_node
def test_an_old_address_under_the_app_s_root_takes_the_page_s_own():
    cases = [("/sessions/chat", "/chat"), ("/sessions/usage?debug=timing", "/usage?debug=timing"), ("/sessions/search?q=a", "/find?q=a"),
             ("/sessions/s/demo-main", "/s/demo-main"), ("/sessions/jobs/nightly-sync", "/jobs/nightly-sync"), ("/sessions/chat#m=abc-1", "/chat#m=abc-1"),
             ("/sessions/board?/items/7", "/board?/items/7"), ("/sessions/usage#usage", "/usage")]
    got = run_node(f"""console.log(JSON.stringify({json.dumps(cases)}.map(([from]) => {{
      const p = load(from); return [p.location.pathname + p.location.search + p.location.hash, p.A.takeMessage(), load(from, false).replaced]; }})));""")
    for (start, after), (now, message, before) in zip(cases, got, strict=True):
        assert now == after, start
        assert message == ("abc-1" if "#m=" in start else None), start
        assert all(u.startswith("https://board.example.test/sessions/") for u in before), (start, before)   # without data-pages: under the root, as ever


@needs_node
def test_the_board_s_addresses_and_this_app_s_are_not_mistaken_for_each_other():
    got = run_node("""const p = load("/chat"), off = load("/chat", false);
      const B = p.A.board;
      console.log(JSON.stringify({
        home: B.src("#board="), homeAnchor: B.src("#board=/%23x"), item: B.src("#board=/items/7"), query: B.src("#board=/?item=a"), offHome: off.A.board.src("#board="),
        views: ["/?view=board", "/?view=board#x", "/", "/?item=a", "/items/7", "/boards", "/chat", "/find?q=a", "/jobs", "/sessions/usage"].map((u) => B.view(p.at(u))),
        own: ["/chat", "/chat?x=1", "/s/demo", "/sessions/chat", "/find", "/", "/?view=board", "/items/7", "/boards", "/sessions/static/app.js", "/sessions/terminal"].map((u) => p.A.own(p.at(u))),
        read: ["/sessions/usage", "/usage", "/boards", "/?item=a", "/items/7"].map((u) => p.A.read(p.at(u))),
        offRead: off.A.read(off.at("/usage")), offOwn: off.A.own(off.at("/chat")),
      }));""")
    b = "https://board.example.test"
    assert got["home"] == b + "/?view=board" and got["homeAnchor"] == b + "/?view=board#x" and got["offHome"] == b + "/"
    assert got["item"] == b + "/items/7" and got["query"] == b + "/?item=a"
    assert got["views"] == ["#board=", "#board=/%23x", "#board=", "#board=/?item=a", "#board=/items/7", "#board=/boards", None, None, None, None]
    assert got["own"] == ["#chat", "#chat", "#s=demo", "#chat", "#search", None, None, None, None, None, None]
    assert got["read"] == ["#usage", "#usage", None, None, None]
    assert got["offRead"] is None and got["offOwn"] is None


WORKER = r"""
const handlers = {}, opened = [], focused = [], posted = [];
const windows = JSON.parse(process.argv[2]).map((w) => w.split(" ")).map(([url, frameType]) => ({ url, frameType: frameType || "top-level", focus: () => focused.push(url), postMessage: (m) => posted.push(m.url) }));
globalThis.self = {
  addEventListener: (name, f) => { handlers[name] = f; },
  skipWaiting: () => {},
  registration: { scope: "https://board.example.test/sessions/", showNotification: async () => {} },
  clients: { claim: async () => {}, matchAll: async () => windows, openWindow: async (u) => opened.push(u) },
};
require(process.argv[1]);
(async () => {
  let p; handlers.notificationclick({ notification: { close: () => {}, data: JSON.parse(process.argv[3]) }, waitUntil: (x) => { p = x; } }); await p;
  console.log(JSON.stringify({ opened, focused, posted }));
})();
"""


@needs_node
@pytest.mark.parametrize("windows, url, focused, opened", [
    (["/", "/chat"], "chat#m=abc-1", "/chat", None), (["/s/a1b2"], "s/a1b2#m=abc-1", "/s/a1b2", None), (["/sessions/chat"], "chat#m=abc-1", "/sessions/chat", None),
    (["/", "/usage"], "chat#m=abc-1", None, "/sessions/chat#m=abc-1"), (["/"], "./", None, "/sessions/"), (["/s/other"], "s/a1b2", None, "/sessions/s/a1b2"),
    (["/quay/items/7"], "board?/quay/items/7", "/quay/items/7", None), (["/quay/items/7?lang=en#notes"], "board?/quay/items/7?lang=en%23top", "/quay/items/7?lang=en#notes", None),
    (["/quay/items/8"], "board?/quay/items/7", None, "/sessions/board?/quay/items/7"),
    (["/quay/items/7 nested", "/chat"], "board?/quay/items/7", None, "/sessions/board?/quay/items/7")],
    ids=["chat-at-the-root", "session-at-the-root", "chat-under-the-prefix", "no-chat-window", "the-board-home-is-no-match", "another-session",
         "a-board-page-at-its-own-path", "its-query-and-anchor", "another-item", "a-board-page-s-frame-is-no-match"])
def test_a_tap_finds_the_window_of_a_page_at_the_root(windows, url, focused, opened):
    base = "https://board.example.test"
    out = subprocess.run([NODE, "-e", WORKER, str(A.STATIC / "sw.js"), json.dumps([base + w for w in windows]), json.dumps({"url": url, "id": "abc-1"})],
                         capture_output=True, text=True, timeout=30, check=True).stdout
    assert json.loads(out) == {"focused": [base + focused] if focused else [], "opened": [base + opened] if opened else [], "posted": [url] if focused else []}


@pytest.mark.parametrize("path", ["/chat", "/usage"])
def test_the_apps_page_names_the_boards_at_the_root_too(client, path):
    app = {**ROOT, "User-Agent": "Mozilla/5.0 (Linux; Android 16; wv) salaapp/0.5.11"}
    page = ask(client, path, app).text
    assert " data-pages" in page and " data-boards=" in page
    assert " data-boards=" not in ask(client, path, ROOT).text
