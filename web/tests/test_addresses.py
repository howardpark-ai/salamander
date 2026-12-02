"""The pages' addresses: each view of the main page has a path of its own (/s/<name>, /overview, …), and no address of sala's holds
a "#" (static/address.js; web/README.md, *Addresses*). The old page is served at /old/ and its views under it; "/" and the views' paths of before
are a 302 to the same path under /v3. The server's side (app.py): every view's path under /old/ is served by the same handler, under the same
checks, as "/old/"; and the script's own rules, run under node. In a browser: test_addresses_ui.py.

What is held:
  - a view's path under /old/ answers as "/old/" does: the same page and headers, the same methods, the same redirect of ?arg=, the same record of
    the visit; only the page's <base> differs, which climbs back to the app's root from a deeper path, under any path prefix;
  - "/" and the views' paths of before answer a relative 302 to the same path under /v3, the query kept, the ?arg= redirect to /terminal first;
  - a path that is no view is a 404, a session's with no name included;
  - /chat and /sessions lead to a view's path, relative to wherever the app is mounted; /chat and the old /s/<chat session> lead to the chat view (/v3/chat),
    while /v3/s/<chat session> and another session's /s/<name> stay plain;
  - the links in the served page (the help link among them) are paths the server answers;
  - the script turns a view into its path and back, and rewrites a link of before (/#s=<name>) to the path, which the server never
    needs to see: a browser keeps the part after "#" to itself.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from urllib.parse import urljoin

import pytest
from starlette.testclient import TestClient

from sala_web import app as A
from sala_web.config import Settings

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")
ADDRESS_JS = A.STATIC / "address.js"

# a view's path -> the <base> its page carries: the way back to the app's root
PLAIN = {"/overview": "./", "/schedules": "./", "/machines": "./", "/usage": "./", "/new": "./", "/side": "./", "/search": "./",
         "/s/demo-main": "../", "/s/a%2Fb": "../", "/s/item%2338%3F": "../", "/s/a/b": "../../", "/lane/api": "../",
         "/lane/subscription-1": "../"}
QUERIED = {"/side?item%2338": "./", "/side?from:demo-main": "./", "/search?q=zebra&hours=24": "./", "/s/demo-main?debug=timing": "../"}
VIEWS = {**PLAIN, **QUERIED}
BASE = re.compile(r'<base href="([^"]*)">')
OLD = "/old"   # the old page's views are served under it


def old_base(path: str) -> str:
    """The <base> of the old page's view: one step more than the plain path's, for the folder /old/."""
    return "../" + ("" if VIEWS[path] == "./" else VIEWS[path])


@pytest.fixture
def client(tmp_path):
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    return TestClient(A.create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                                            tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])))


@pytest.fixture
def visits(monkeypatch):
    """The paths whose visit was recorded (`sala where`), nothing run."""
    seen: list[str] = []
    monkeypatch.setattr(A.WS, "note", lambda request, settings: seen.append(request.url.path))
    return seen


def headers(r) -> dict:
    return {k: v for k, v in r.headers.items() if k not in ("content-length", "date")}


# ── the old page's views are /old/<view> ─────────────────────────────────────
@pytest.mark.parametrize("path", VIEWS)
def test_a_view_s_path_serves_the_same_page_as_the_old_root_and_only_its_base_differs(client, visits, path):
    root = client.get("/old/", follow_redirects=False)
    r = client.get(OLD + path, follow_redirects=False)
    assert r.status_code == root.status_code == 200
    assert headers(r) == headers(root)
    assert BASE.findall(root.text) == ["../"] and BASE.findall(r.text) == [old_base(path)]
    assert BASE.sub('<base href="../">', r.text) == root.text and "{{" not in r.text
    assert len(visits) == 2, "the visit is recorded as the root's is"


@pytest.mark.parametrize("path", VIEWS)
def test_the_base_leads_back_to_the_app_s_root_under_any_path_prefix(path):
    for root in ("https://sala.example.test/", "https://sala.example.test/some/prefix/"):
        assert urljoin(urljoin(root + OLD[1:] + path, old_base(path)), "static/app.js") == root + "static/app.js"


@pytest.mark.parametrize("path", PLAIN)
def test_a_view_s_path_takes_the_methods_the_old_root_takes_and_no_other(client, visits, path):
    for method in ("HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        want = client.request(method, "/old/", follow_redirects=False)
        got = client.request(method, OLD + path, follow_redirects=False)
        assert got.status_code == want.status_code, method
        assert got.headers.get("allow") == want.headers.get("allow"), method


@pytest.mark.parametrize("path", PLAIN)
def test_an_old_terminal_query_redirects_from_a_view_s_path_as_from_the_root(client, visits, path):
    want = client.get("/?arg=demo", follow_redirects=False)
    for prefix in ("", OLD):
        got = client.get(prefix + path + "?arg=demo", follow_redirects=False)
        assert (got.status_code, got.headers["location"]) == (want.status_code, want.headers["location"]) == (302, "/terminal?arg=demo")
    assert visits == []


@pytest.mark.parametrize("path", ["/old/s", "/old/s/", "/old/lane", "/old/lane/", "/old/lane/a/b", "/old/overview/x", "/old/new/x", "/old/side/x",
                                  "/old/search/x", "/old/Overview", "/old/nothing", "/old/chat", "/old/static/s/demo", "/oldx", "/old/old/"])
def test_a_path_under_old_that_is_no_view_is_not_found(client, visits, path):
    assert client.get(path).status_code == 404
    assert visits == []


@pytest.mark.parametrize("path", ["/s/", "/lane", "/lane/", "/lane/a/b", "/overview/x", "/new/x", "/side/x", "/search/x", "/Overview", "/nothing",
                                  "/chat/x", "/static/s/demo"])
def test_a_path_that_is_no_view_is_not_found(client, visits, path):
    assert client.get(path, follow_redirects=False).status_code == 404
    assert visits == []


# ── the root and the views of before open /v3 ────────────────────────────────
@pytest.mark.parametrize("path, location", [
    ("/", "./v3"), ("/overview", "./v3/overview"), ("/schedules", "./v3/schedules"), ("/machines", "./v3/machines"), ("/usage", "./v3/usage"),
    ("/new", "./v3/new"), ("/side", "./v3/side"), ("/search", "./v3/search"), ("/harness", "./v3/harness"), ("/lane/api", "../v3/lane/api"),
    ("/s/demo-main", "../v3/s/demo-main"), ("/s/a%2Fb", "../v3/s/a%2Fb"), ("/s/item%2338%3F", "../v3/s/item%2338%3F"), ("/s/a/b", "../../v3/s/a/b")])
def test_a_view_of_before_is_a_relative_302_to_the_same_path_under_v3(client, visits, path, location):
    r = client.get(path, follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (302, location)
    for root in ("https://sala.example.test/", "https://sala.example.test/some/prefix/"):   # one path, under the host's root or a path prefix
        assert urljoin(root + path[1:], location) == root + "v3" + ("" if path == "/" else path)
    assert visits == [], "the redirect records no visit: the page it leads to does"


@pytest.mark.parametrize("path, location", [
    ("/s/demo-main?debug=timing", "../v3/s/demo-main?debug=timing"), ("/search?q=zebra&hours=24", "./v3/search?q=zebra&hours=24"),
    ("/side?from:demo-main", "./v3/side?from:demo-main"), ("/side?item%2338", "./v3/side?item%2338"), ("/?t=1", "./v3?t=1"),
    ("/lane/api?x=a%26b", "../v3/lane/api?x=a%26b")])
def test_the_query_goes_along_to_v3_as_sent(client, path, location):
    r = client.get(path, follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (302, location)


# The ways into the chat session (SALA_CHAT_SESSION), and whether each opens the chat view (/v3/chat, `#chat`) or the plain session view (/v3/s/<it>, `#s=<it>`), read in the code:
#   /chat                              the chat view: the front view is the chat (this file; test_chatpage.py)
#   /s/<chat>  (old bookmark, path)    the chat view: the same, a 302 to v3/chat (below)
#   /v3/s/<chat>                       the plain view, deliberately: every turn, no strip (no redirect, below; PR 443)
#   /v3 bare launch, the strip's link, the sidebar entry, the rail's first row, the menu's Chat row
#                                      the chat view: `SalaAddress.fallback`, `#chat` (address.js, app.js chatEntry, v3-rail.js, v3-menu.js)
#   a saved view (`salaweb.lastView3`) the view as it was written: `#chat` reopens the chat view, `#s=<chat>` the plain one (app.js route/rememberView)
#   /#s=<chat> (old bookmark, fragment) the plain view: the browser keeps the fragment, the server never sees it, address.js reads it as `#s=<chat>`
#   Search result, "Reply ready" row, a done line's "result" jump
#                                      the plain view: app.js openAt goes to `#s=<name>`; deliberate for Search (the line may be one the chat keeps back),
#                                      NOT meant for "Reply ready" (the reply was just released into the chat thread), reported with this change
#   the Overview's rows, a lane's rows the plain view: sessions.js links `#s=<name>` for every session, the chat session included (the Overview lists all)
#   /old/s/<chat>                      the old page's chat view: on the old page `#chat` names no view and the session's own address is the chat view
@pytest.mark.parametrize("path, location", [
    ("/s/demo-chat", "../v3/chat"), ("/s/demo-chat?debug=timing", "../v3/chat?debug=timing")])
def test_the_old_address_of_the_chat_session_is_a_302_to_the_chat_view(client, visits, monkeypatch, path, location):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-chat")
    r = client.get(path, follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (302, location)
    for root in ("https://sala.example.test/", "https://sala.example.test/some/prefix/"):   # relative: a path prefix is kept
        assert urljoin(root + "s/demo-chat", location.split("?")[0]) == root + "v3/chat"
    assert visits == []
    followed = client.get("/s/demo-chat", follow_redirects=True)
    assert followed.status_code == 200 and followed.url.path == "/v3/chat" and 'data-ui="v3"' in followed.text


@pytest.mark.parametrize("path, location", [
    ("/s/demo-other", "../v3/s/demo-other"), ("/s/demo-chat/x", "../../v3/s/demo-chat/x"), ("/s/demo-chats", "../v3/s/demo-chats")])
def test_another_session_and_a_longer_path_still_go_to_the_plain_view_with_a_chat_session_set(client, monkeypatch, path, location):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-chat")
    r = client.get(path, follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (302, location)


def test_the_plain_v3_path_of_the_chat_session_is_no_redirect_and_with_no_chat_session_the_old_path_is_plain(client, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-chat")
    plain = client.get("/v3/s/demo-chat", follow_redirects=False)
    assert plain.status_code == 200 and 'data-ui="v3"' in plain.text and "location" not in plain.headers
    monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    assert client.get("/s/demo-chat", follow_redirects=False).headers["location"] == "../v3/s/demo-chat"


def test_a_link_an_agent_wrote_opens_the_session_at_v3_by_the_redirect(client):
    r = client.get("https://sala.example.test/s/demo-main", follow_redirects=True)
    assert r.status_code == 200 and str(r.url) == "https://sala.example.test/v3/s/demo-main" and 'data-ui="v3"' in r.text
    r = client.get("/", follow_redirects=True)
    assert r.status_code == 200 and r.url.path == "/v3" and 'data-ui="v3"' in r.text


def test_the_start_address_of_the_installed_app_opens_v3(client):
    manifest = client.get("/manifest.webmanifest").json()
    assert (manifest["start_url"], manifest["scope"]) == ("./", "./")
    r = client.get(urljoin("https://sala.example.test/", manifest["start_url"]), follow_redirects=True)
    assert r.url.path == "/v3" and 'data-ui="v3"' in r.text


@pytest.mark.parametrize("path", ["/", "/overview", "/s/demo-main"])
def test_the_redirect_takes_the_methods_the_old_page_took(client, path):
    for method in ("HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        got = client.request(method, path, follow_redirects=False)
        want = client.request(method, "/old/" + path.removeprefix("/"), follow_redirects=False)
        assert got.headers.get("allow") == want.headers.get("allow") and (got.status_code == 302) == (method == "HEAD"), method


def test_the_routes_that_stay_stay(client):
    for path in ("/terminal", "/manifest.webmanifest", "/sw.js", "/static/address.js", "/api/config", "/sessions"):
        assert client.get(path, follow_redirects=False).status_code in (200, 302), path
    assert client.get("/sessions", follow_redirects=False).headers["location"] == "./overview"


# ── the redirects ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("session, location", [("demo-chat", "./v3/chat"), (None, "./")])
def test_chat_leads_to_the_chat_view_or_the_root(client, visits, monkeypatch, session, location):
    if session:
        monkeypatch.setenv("SALA_CHAT_SESSION", session)
    else:
        monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    r = client.get("/chat", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (302, location)
    assert urljoin("https://sala.example.test/prefix/chat", location) == "https://sala.example.test/prefix/" + location[2:]
    assert client.get("/chat").status_code == 200


def test_the_old_overview_page_leads_to_the_overview_s_path(client, visits):
    r = client.get("/sessions", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (302, "./overview")
    assert client.get("/sessions").url.path == "/v3/overview"   # the address of before, which leads on to the page at /v3


# ── the served page ──────────────────────────────────────────────────────────
def test_the_help_link_is_the_help_session_s_path_and_is_absent_with_none_set(client, visits, monkeypatch):
    monkeypatch.setenv("SALA_HELP_SESSION", "help-session")
    for path in ("/old/", "/old/overview", "/old/s/demo-main"):
        assert re.search(r'<a id="sp-help"[^>]* href="old/s/help-session"', client.get(path).text), path
    assert re.search(r'<a id="sp-help"[^>]* href="v3/s/help-session"', client.get("/v3").text)
    monkeypatch.delenv("SALA_HELP_SESSION")
    assert 'id="sp-help"' not in client.get("/old/overview").text


def test_every_page_link_in_the_served_page_is_a_path_the_server_answers(client, visits, monkeypatch):
    monkeypatch.setenv("SALA_HELP_SESSION", "help-session")
    links = [h for h in re.findall(r'<a\s[^>]*?href="([^"]*)"', client.get("/old/").text) if not h.startswith(("http:", "https:"))]
    assert {"old/overview", "old/schedules", "old/machines", "old/usage", "old/new", "old/side", "old/s/help-session", "v3"} <= set(links), links
    for href in links:
        assert not href.startswith(("#", "/")), href
        r = client.get("/" + href, follow_redirects=False)   # no redirect: a link that bounces through one opens the other page
        assert r.status_code == 200, (href, r.status_code)


def test_the_base_comes_before_every_address_in_the_page_and_the_script_before_what_reads_it(client, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-chat")
    page = client.get("/old/s/demo-chat").text
    base = BASE.search(page).start()
    assert base < min(m.start() for m in re.finditer(r'(?:src|href)="(?!\.\./")', page) if m.start() != base + len("<base "))
    at = [page.index(f'<script src="static/{n}.js?v=') for n in ("address", "colortool-sala", "signin", "chatboot", "app")]
    assert base < at[0] and at == sorted(at), at
    r = client.get("/static/address.js")
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]


# ── the script's own rules ───────────────────────────────────────────────────
# `load(href, base)`: address.js run for a page at `href` whose <base> reads `base`, with the parts of the browser it uses
HARNESS = """
const vm = require("vm"), code = require("fs").readFileSync(%s, "utf8");
const load = (href, base = "./") => {
  let attr = base; const location = new URL(href), replaced = [];
  const tag = { get href() { return new URL(attr, location.href).href; }, set href(v) { attr = v; } };
  const document = { querySelector: () => tag, get baseURI() { return tag.href; } };
  const history = { state: { kept: 1 }, replaceState: (state, _, url) => { replaced.push([state, url]); location.href = new URL(url, tag.href).href; } };
  const window = {};
  vm.runInNewContext(code, { window, document, location, history, URL, Map });
  return { A: window.SalaAddress, location, replaced };
};
"""

ROOTS = ["https://sala.example.test/", "https://sala.example.test/some/prefix/"]
# a view form -> its path under the app's root
FORMS = [("#sessions", "overview"), ("#schedules", "schedules"), ("#machines", "machines"), ("#usage", "usage"), ("#new", "new"),
         ("#s=demo-main", "s/demo-main"), ("#s=a%2Fb", "s/a%2Fb"), ("#s=item%2338%3F", "s/item%2338%3F"),
         ("#lane=subscription-1", "lane/subscription-1"), ("#search", "search"), ("#search?q=zebra&hours=24", "search?q=zebra&hours=24"),
         ("#side=", "side"), ("#side=from:demo-main", "side?from:demo-main"), ("#side=item%2338", "side?item%2338")]


def run_node(body: str):
    script = HARNESS % json.dumps(str(ADDRESS_JS)) + body
    r = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def up(path: str) -> str:
    """The <base> the server writes for a path under the root."""
    return "../" if "/" in path.split("?")[0] else "./"


@needs_node
@pytest.mark.parametrize("root", ROOTS, ids=["host-root", "path-prefix"])
def test_a_view_becomes_its_path_and_the_path_is_read_back_as_the_view(root):
    cases = [[view, path, up(path)] for view, path in FORMS + [("", "")]]
    got = run_node(f"""const root = {json.dumps(root)};
      console.log(JSON.stringify({json.dumps(cases)}.map(([view, path, base]) => {{
        const from = load(root).A.url(view), at = load(root + path, base);
        return [view, from, at.A.here(), at.replaced.length, at.A.url("#usage")]; }})));""")
    for (view, path, _), row in zip(cases, got, strict=True):
        assert row == [view, root + path, view, 0, root + "usage"], row


@needs_node
@pytest.mark.parametrize("root", ROOTS, ids=["host-root", "path-prefix"])
def test_a_link_of_before_is_rewritten_to_the_view_s_path_at_the_load(root):
    got = run_node(f"""const root = {json.dumps(root)};
      console.log(JSON.stringify({json.dumps(FORMS)}.map(([view]) => {{
        const at = load(root + view); return [at.replaced, at.A.here()]; }})));""")
    for (view, path), (replaced, here) in zip(FORMS, got, strict=True):
        assert replaced == [[{"kept": 1}, root + path]] and here == view, (view, replaced, here)


@needs_node
def test_the_less_usual_addresses():
    root = ROOTS[0]
    # [the address loaded, its <base>] -> [the address afterwards, the view]
    cases = [
        # an item's id written with its bare "#", in a link of before and typed into the path form
        ("#side=item#38", "./", "side?item%2338", "#side=item%2338"),
        ("side?item#38", "./", "side?item#38", "#side=item#38"),
        # the page's own query goes along with a view that has none of its own; a view with one carries only its own
        ("?debug=timing#usage", "./", "usage?debug=timing", "#usage"),
        ("?debug=timing#search?q=a", "./", "search?q=a", "#search?q=a"),
        # a "#..." on a view's path wins over the path
        ("s/demo#sessions", "../", "overview", "#sessions"),
        # what names no view is left alone
        ("#top", "./", "#top", ""),
        ("overview#top", "./", "overview#top", "#sessions"),
    ]
    got = run_node(f"""const root = {json.dumps(root)};
      console.log(JSON.stringify({json.dumps(cases)}.map(([from, base]) => {{ const at = load(root + from, base); return [at.location.href, at.A.here()]; }})));""")
    for (start, _, after, view), row in zip(cases, got, strict=True):
        assert row == [root + after, view], (start, row)


@needs_node
def test_an_address_that_is_no_view_of_this_app_is_not_read_as_one():
    root = ROOTS[1]
    others = [root + p for p in ("api/config", "terminal", "static/app.js", "mockup/1", "s/", "lane/a/b", "overview/x", "overview?x=1")]
    others += ["https://sala.example.test/overview", "https://sala.example.test/s/demo"]   # outside the prefix
    got = run_node(f"""const page = load({json.dumps(root)});
      console.log(JSON.stringify({json.dumps(others)}.map((u) => page.A.read(new URL(u)))));""")
    assert got == [None] * len(others), list(zip(others, got))
