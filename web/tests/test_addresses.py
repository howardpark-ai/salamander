"""The page's addresses: each view of the page has a path of its own under the root (/s/<name>, /overview, …), and no address of sala's holds
a "#" (static/address.js; web/docs/spec/addresses.md, *Addresses*). The page is served at "/" and at every view's path, with no prefix; /v3 (the
address it had) is a 302 to the same path without the prefix (test_v3_shell.py). The server's side (routes_pages.py): every view's path is served by the
same handler, under the same checks, as "/"; and the script's own rules, run under node. In a browser: test_addresses_ui.py.

What is held:
  - a view's path answers as "/" does: the same page and headers, the same methods, the same redirect of ?arg=, the same record of the visit; only
    the page's <base> differs, which climbs back to the app's root from a deeper path, under any path prefix;
  - a path that is no view is a 404, a session's with no name included;
  - /chat is the chat view (the page) with a chat session set and a relative 302 to the root with none; /sessions leads to a view's path, relative to
    wherever the app is mounted; /s/<chat session> is the plain view, as is any session's, with Advanced on (test_name_address.py holds the redirects of Advanced off);
  - the links in the served page (the help link among them) are paths the server answers, with no redirect;
  - the script turns a view into its path and back, and rewrites a link of before (/#s=<name>) to the path, which the server never
    needs to see: a browser keeps the part after "#" to itself.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import uuid
from urllib.parse import urljoin

import pytest
from starlette.testclient import TestClient

from sala_web import app as A
from sala_web import first_rows
from sala_web import wheresight as WS
from sala_web.config import Settings

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")
ADDRESS_JS = A.STATIC / "address.js"

# a view's path -> the <base> its page carries: the way back to the app's root
PLAIN = {"/overview": "./", "/machines": "./", "/usage": "./", "/new": "./", "/side": "./", "/search": "./", "/harness": "./",
         "/s/demo-main": "../", "/s/a%2Fb": "../", "/s/item%2338%3F": "../", "/s/a/b": "../../", "/lane/api": "../",
         "/lane/subscription-1": "../", "/jobs": "./", "/jobs/nightly-sync": "../", "/jobs/nightly-sync/on/box-b": "../../../"}
QUERIED = {"/side?item%2338": "./", "/side?from:demo-main": "./", "/search?q=zebra&hours=24": "./", "/s/demo-main?debug=timing": "../"}
VIEWS = {**PLAIN, **QUERIED}
BASE = re.compile(r'<base href="([^"]*)">')
TITLE = re.compile(r"<title>.*?</title>")   # each page has its own (test_page_titles.py)
HELP_ID = str(uuid.uuid4())


@pytest.fixture
def client(tmp_path):
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    # Advanced on (the saved setting): its /s/<name> is the page, which is what these tests read; outside Advanced a name is a redirect (test_name_address.py).
    # The registry has the help session, whose id the help chip's link names
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "prefs.json").write_text(json.dumps({"v3Advanced": True}))
    (tmp_path / "sala").mkdir()
    (tmp_path / "sala" / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {HELP_ID: {
        "id": HELP_ID, "name": "help-session", "aliases": [], "project": None, "role": None, "state": "live", "created": "2026-01-01T00:00:00Z", "retired_at": None}}}))
    return TestClient(A.create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "sala",
                                            tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])))


@pytest.fixture
def visits(monkeypatch):
    """The paths whose visit was recorded (`sala where`), nothing run."""
    seen: list[str] = []
    monkeypatch.setattr(WS, "note", lambda request, settings: seen.append(request.url.path))
    return seen


def headers(r) -> dict:
    return {k: v for k, v in r.headers.items() if k not in ("content-length", "date")}


# ── every view is a path under the root ──────────────────────────────────────
@pytest.mark.parametrize("path", VIEWS)
def test_a_view_s_path_serves_the_same_page_as_the_root_and_only_its_base_and_title_differ(client, visits, monkeypatch, path):
    # leaving aside the scripts written into the two pages that draw their rows first (test_first_rows.py)
    monkeypatch.setattr(first_rows, "response", lambda static, page, *args: page)
    root = client.get("/", follow_redirects=False)
    r = client.get(path, follow_redirects=False)
    assert r.status_code == root.status_code == 200
    assert headers(r) == headers(root)
    assert BASE.findall(root.text) == ["./"] and BASE.findall(r.text) == [VIEWS[path]]
    # the Overview and Jobs pages name some scripts as ones app.js runs after the first drawing (routes_pages.late_scripts)
    ran = re.sub(r'<script type="text/late" data-src="([^"]*)"></script>', r'<script src="\1"></script>', r.text)
    assert TITLE.sub("", BASE.sub('<base href="./">', ran)) == TITLE.sub("", root.text) and "{{" not in r.text
    assert len(visits) == 2, "the visit is recorded as the root's is"


@pytest.mark.parametrize("path", VIEWS)
def test_the_base_leads_back_to_the_app_s_root_under_any_path_prefix(path):
    for root in ("https://sala.example.test/", "https://sala.example.test/some/prefix/"):
        assert urljoin(urljoin(root + path[1:], VIEWS[path]), "static/app.js") == root + "static/app.js"


@pytest.mark.parametrize("path", PLAIN)
def test_a_view_s_path_takes_the_methods_the_root_takes_and_no_other(client, visits, path):
    for method in ("HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        want = client.request(method, "/", follow_redirects=False)
        got = client.request(method, path, follow_redirects=False)
        assert got.status_code == want.status_code, method
        assert got.headers.get("allow") == want.headers.get("allow"), method


@pytest.mark.parametrize("path", ["/"] + list(PLAIN))
def test_an_old_terminal_query_redirects_from_a_view_s_path_as_from_the_root(client, visits, path):
    got = client.get(path + "?arg=demo", follow_redirects=False)
    assert (got.status_code, got.headers["location"]) == (302, "/terminal?arg=demo")
    assert visits == []


@pytest.mark.parametrize("path", ["/s", "/s/", "/lane", "/lane/", "/lane/a/b", "/jobs/a/b", "/overview/x", "/new/x", "/side/x", "/search/x", "/Overview", "/nothing",
                                  "/chat/x", "/static/s/demo", "/harness/x"])
def test_a_path_that_is_no_view_is_not_found(client, visits, path):
    assert client.get(path, follow_redirects=False).status_code in (404, 307), path   # 307: the router's own slash redirect, which ends in the 404
    assert client.get(path).status_code == 404
    assert visits == []


# The ways into the chat session (SALA_CHAT_SESSION), and whether each opens the chat view (/chat, `#chat`) or the plain session view (/s/<it>, `#s=<it>`), read in the code:
#   /chat, a bare launch, the strip's link, the sidebar entry, the rail's first row, the menu's Chat row
#                                      the chat view: `SalaAddress.fallback`, `#chat` (address.js, app.js chatEntry, v3-rail.js, v3-menu.js)
#   /s/<chat>                          the plain view, deliberately: every turn, no strip (no redirect, below; PR 443)
#   a saved view (`salaweb.lastView3`) the view as it was written: `#chat` reopens the chat view, `#s=<chat>` the plain one (app.js route/rememberView)
#   /#s=<chat> (old bookmark, fragment) the plain view: the browser keeps the fragment, the server never sees it, address.js reads it as `#s=<chat>`
#   Search result, a done line's "result" jump
#                                      the plain view: app.js openAt goes to `#s=<name>`; deliberate for Search (the line may be one the chat keeps back).
#                                      A "Reply ready" row has no jump: its tap sends the session a turn and the answer lands at the chat's bottom
#   the Overview's rows, a lane's rows the plain view: sessions.js links `#s=<name>` for every session, the chat session included (the Overview lists all)
@pytest.mark.parametrize("path", ["/s/demo-chat", "/s/demo-other", "/s/demo-chat?debug=timing"])
def test_every_session_s_path_is_the_plain_view_with_no_redirect_the_chat_session_s_included(client, visits, monkeypatch, path):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-chat")
    r = client.get(path, follow_redirects=False)
    assert r.status_code == 200 and 'data-ui="v3"' in r.text and "location" not in r.headers
    monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    assert client.get(path, follow_redirects=False).status_code == 200


def test_a_link_an_agent_wrote_opens_the_session_with_no_redirect(client):
    r = client.get("https://sala.example.test/s/demo-main", follow_redirects=True)
    assert r.status_code == 200 and str(r.url) == "https://sala.example.test/s/demo-main" and 'data-ui="v3"' in r.text and not r.history
    r = client.get("/", follow_redirects=True)
    assert r.status_code == 200 and r.url.path == "/" and 'data-ui="v3"' in r.text and not r.history


def test_the_start_address_of_the_installed_app_opens_the_page(client):
    manifest = client.get("/manifest.webmanifest").json()
    assert (manifest["start_url"], manifest["scope"]) == ("./", "./")
    r = client.get(urljoin("https://sala.example.test/", manifest["start_url"]), follow_redirects=True)
    assert r.url.path == "/" and 'data-ui="v3"' in r.text and not r.history


def test_the_routes_that_stay_stay(client):
    for path in ("/terminal", "/manifest.webmanifest", "/sw.js", "/static/address.js", "/api/config", "/sessions"):
        assert client.get(path, follow_redirects=False).status_code in (200, 302), path
    assert client.get("/sessions", follow_redirects=False).headers["location"] == "./agents"


# ── the redirects ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("session", ["demo-chat", None])
def test_chat_is_the_chat_view_with_a_chat_session_and_leads_to_the_root_with_none(client, visits, monkeypatch, session):
    if session:
        monkeypatch.setenv("SALA_CHAT_SESSION", session)
    else:
        monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    r = client.get("/chat", follow_redirects=False)
    if session:
        assert r.status_code == 200 and 'data-ui="v3"' in r.text and BASE.findall(r.text) == ["./"]
    else:
        assert (r.status_code, r.headers["location"]) == (302, "./")
        assert urljoin("https://sala.example.test/prefix/chat", "./") == "https://sala.example.test/prefix/"
    assert client.get("/chat").status_code == 200


def test_the_old_sessions_page_leads_to_the_agents_path(client, visits):
    r = client.get("/sessions", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (302, "./agents")
    assert client.get("/sessions").url.path == "/agents"   # the address of before, which leads on to the page


# ── the served page ──────────────────────────────────────────────────────────
def test_the_help_link_is_the_help_session_s_path_and_is_absent_with_none_set(client, visits, monkeypatch):
    monkeypatch.setenv("SALA_HELP_SESSION", "help-session")
    for path in ("/", "/overview", "/s/demo-main"):
        assert re.search(r'<a id="sp-help"[^>]* href="s/' + HELP_ID + '"', client.get(path).text), path
    monkeypatch.delenv("SALA_HELP_SESSION")
    assert 'id="sp-help"' not in client.get("/overview").text


def test_every_page_link_in_the_served_page_is_a_path_the_server_answers(client, visits, monkeypatch):
    monkeypatch.setenv("SALA_HELP_SESSION", "help-session")
    links = [h for h in re.findall(r'<a\s[^>]*?href="([^"]*)"', client.get("/").text) if not h.startswith(("http:", "https:"))]
    assert {"overview", "new", "side", f"s/{HELP_ID}"} <= set(links), links
    for href in links:
        assert not href.startswith(("#", "/", "v3", "old")), href
        r = client.get("/" + href, follow_redirects=False)   # no redirect: a link that bounces through one is not a path of the page
        assert r.status_code == 200, (href, r.status_code)


def test_the_base_comes_before_every_address_in_the_page_and_the_script_before_what_reads_it(client, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-chat")
    page = client.get("/s/demo-chat").text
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
FORMS = [("#sessions", "agents"), ("#overview", "overview"),
         ("#machines", "machines"), ("#usage", "usage"), ("#new", "new"),
         ("#s=demo-main", "s/demo-main"), ("#s=a%2Fb", "s/a%2Fb"), ("#s=item%2338%3F", "s/item%2338%3F"),
         ("#lane=subscription-1", "lane/subscription-1"), ("#jobs", "jobs"), ("#job=nightly-sync", "jobs/nightly-sync"), ("#job=nightly-sync&on=box-b", "jobs/nightly-sync/on/box-b"), ("#search", "search"), ("#search?q=zebra&hours=24", "search?q=zebra&hours=24"),
         ("#side=", "side"), ("#side=from:demo-main", "side?from:demo-main"), ("#side=item%2338", "side?item%2338")]


def run_node(body: str):
    script = HARNESS % json.dumps(str(ADDRESS_JS)) + body
    r = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def up(path: str) -> str:
    """The <base> the server writes for a path under the root."""
    return "../" * path.split("?")[0].count("/") or "./"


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
        if path.startswith("s/"):    # a session's name is no address outside Advanced: the page writes its id or chat once it knows (test_name_address.py)
            assert replaced == [] and here == view, (view, replaced, here)
            continue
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
        ("s/demo#sessions", "../", "agents", "#sessions"),
        # what names no view is left alone
        ("#top", "./", "#top", ""),
        ("overview#top", "./", "overview#top", "#overview"),
    ]
    got = run_node(f"""const root = {json.dumps(root)};
      console.log(JSON.stringify({json.dumps(cases)}.map(([from, base]) => {{ const at = load(root + from, base); return [at.location.href, at.A.here()]; }})));""")
    for (start, _, after, view), row in zip(cases, got, strict=True):
        assert row == [root + after, view], (start, row)


@needs_node
def test_the_query_of_a_reply_notice_is_no_part_of_the_address():
    root = ROOTS[1]
    links = [root + p for p in ("s/main?notice=b#m=b", "s/demo?notice=b#m=b", "overview")]
    got = run_node(f"""console.log(JSON.stringify({json.dumps([root + "overview", root + "overview?notice=a"])}.map((from) => {{
      const page = load(from);
      return {json.dumps(links)}.map((u) => page.A.read(new URL(u))); }})));""")
    assert got == [["#s=main", "#s=demo", "#overview"]] * 2


@needs_node
def test_an_address_that_is_no_view_of_this_app_is_not_read_as_one():
    root = ROOTS[1]
    others = [root + p for p in ("api/config", "terminal", "static/app.js", "mockup/1", "s/", "lane/a/b", "overview/x", "overview?x=1")]
    others += ["https://sala.example.test/overview", "https://sala.example.test/s/demo"]   # outside the prefix
    got = run_node(f"""const page = load({json.dumps(root)});
      console.log(JSON.stringify({json.dumps(others)}.map((u) => page.A.read(new URL(u)))));""")
    assert got == [None] * len(others), list(zip(others, got))


# the board at the origin's root and the app under a path of its own: [the page's <base>, data-pages] -> the view of each link pressed
@needs_node
@pytest.mark.parametrize("pages", [False, True], ids=["under-the-prefix", "pages-at-the-root"])
def test_with_the_board_at_the_root_the_app_s_own_paths_are_no_board_page(pages):
    app = "https://sala.example.test/sessions/"
    links = {app: None, app + "?debug=timing": None, app + "open": None, app + "projects/demo": None,
             "https://sala.example.test/demo/": "#board=/demo/", "https://sala.example.test/demo/items/7": "#board=/demo/items/7",
             "https://sala.example.test/projects/a%20b": "#board=/projects/a%2520b",
             "https://sala.example.test/demo/infra/caf\u00e9": "#board=/demo/infra/caf%25C3%25A9"}
    got = run_node(f"""const vm2 = require("vm");
      const tag = {{ href: {json.dumps(app)}, dataset: {json.dumps({"pages": ""} if pages else {})} }}, location = new URL({json.dumps(app + "chat")}), window = {{}};
      const board = {{ dataset: {{ at: "https://sala.example.test/" }} }};
      const document = {{ querySelector: () => tag, baseURI: tag.href, documentElement: {{ dataset: {{ ui: "v3" }} }}, getElementById: () => board }};
      vm2.runInNewContext(code, {{ window, document, location, history: {{ replaceState: () => {{}} }}, URL, Map }});
      console.log(JSON.stringify({json.dumps(list(links))}.map((u) => window.SalaAddress.board.page(new URL(u)))));""")
    assert dict(zip(links, got, strict=True)) == links
