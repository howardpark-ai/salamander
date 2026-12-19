"""The page at the root (the v3 page is the app's page; /v3 and /old are redirects to it): the server's side, the address script's rules and the
version line's script, none of it needing a browser (the browser's side is test_v3_shell_ui.py).

What is held:
  - `/` and the views under it answer with the page: `<html data-ui="v3">`, the v3 style sheet and script and the right <base>, no link with a
    prefix, no link to another page; a path that is no view is a 404;
  - /v3, /v3/<view>, /old and /old/<view> are a relative 302 to the same path without the prefix, the query kept;
  - the manifest's start address opens the page with no redirect;
  - static/address.js, run under node: a view's path has no prefix, reads back, a legacy "v3/" path is the same view, and a link of before (#s=<name>)
    is written to the view's path;
  - /api/config carries `salaVersion` from `sala --version`: absent when the command fails or prints nothing, the first line trimmed to 40
    characters, and the command is not run for each request (once, then in the background every 10 minutes);
  - no row, key or marker of the page's old link to another page is left, and the words of every row that is left are in both tables;
  - static/v3.js, run under node, draws the version line from the page's own api/config answers and makes no request of its own.

What a wrong answer costs: a link, bookmark or installed app that lands on a 404 or loops, an address that reads as another view, a
version line that costs a request per page or runs a command per request. All names are invented."""

from __future__ import annotations

import json
import re
import shutil
import stat
import subprocess
import time
from pathlib import Path
from urllib.parse import urljoin

import pytest
from starlette.testclient import TestClient

from sala_web import app as A
from sala_web.config import Settings
from test_i18n import EN, KO
from helpers_v3_shell import app_client, needs_node, NODE, visits  # noqa: F401 (visits used only as fixtures)

BASE = re.compile(r'<base href="([^"]*)">')
VIEWS = {"/": "./", "/overview": "./", "/schedules": "./", "/machines": "./", "/usage": "./", "/new": "./",
         "/side": "./", "/search": "./", "/harness": "./", "/lane/api": "../", "/s/x": "../", "/s/a%2Fb": "../",
         "/s/a/b": "../../", "/side?item%2338": "./", "/s/x?debug=timing": "../"}
# the earlier addresses and where each goes: relative, the query kept
MOVED = {"/v3": "./", "/v3/": "../", "/v3/overview": "../overview", "/v3/schedules": "../schedules", "/v3/machines": "../machines",
         "/v3/usage": "../usage", "/v3/new": "../new", "/v3/side": "../side", "/v3/search": "../search", "/v3/harness": "../harness",
         "/v3/lane/api": "../../lane/api", "/v3/s/x": "../../s/x", "/v3/s/a%2Fb": "../../s/a%2Fb", "/v3/s/a/b": "../../../s/a/b",
         "/v3/chat": "../chat", "/v3/side?item%2338": "../side?item%2338", "/v3/s/x?debug=timing": "../../s/x?debug=timing",
         "/v3?entry=5": "./?entry=5", "/v3/overview?x=1&y=2": "../overview?x=1&y=2"}
# the removed old page's addresses go the same way
MOVED.update({"/old": "./", "/old/": "../", "/old/overview": "../overview", "/old/schedules": "../schedules", "/old/new": "../new",
              "/old/lane/api": "../../lane/api", "/old/s/x": "../../s/x", "/old/s/a%2Fb": "../../s/a%2Fb", "/old/s/a/b": "../../../s/a/b",
              "/old?entry=5": "./?entry=5", "/old/overview?x=1&y=2": "../overview?x=1&y=2"})


@pytest.fixture
def client(tmp_path):
    return app_client(tmp_path)


def fake_sala(tmp_path, body: str, name: str = "sala"):
    """A `sala` that appends a line to `calls` each time it runs, then does `body` (a shell fragment)."""
    p = tmp_path / name
    p.write_text(f'#!/bin/sh\necho "$@" >> "{tmp_path}/calls"\n[ "$1" = "--version" ] || exit 2\n{body}\n')
    p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return p


def calls(tmp_path) -> int:
    f = tmp_path / "calls"
    return len(f.read_text().splitlines()) if f.exists() else 0


# ── the addresses ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("path", VIEWS)
def test_an_address_serves_the_page_with_the_v3_attribute_script_and_sheet(client, path):
    r = client.get(path, follow_redirects=False)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
    assert BASE.findall(r.text) == [VIEWS[path]]
    assert re.search(r'<html lang="[a-z]+" data-ui="v3">', r.text)
    assert re.findall(r'<script src="static/v3\.js\?v=\w+"></script>', r.text) and 'href="static/v3.css?v=' in r.text
    assert "{{" not in r.text and 'id="v3-bar"' in r.text
    for root in ("https://sala.example.test/", "https://sala.example.test/some/prefix/"):
        assert urljoin(urljoin(root + path[1:], VIEWS[path]), "static/v3.js") == root + "static/v3.js"


def test_no_link_of_the_page_carries_a_v3_prefix_and_none_opens_another_page(client):
    page = client.get("/").text
    hrefs = re.findall(r'<a [^>]*\bhref="([^"]*)"', page)
    assert "overview" in hrefs and "new" in hrefs and "harness" in hrefs and "side" in hrefs
    assert [h for h in hrefs if h.startswith(("v3", "old", "/v3", "/old"))] == []
    assert "v3-entry" not in page and "v3-go-old" not in page and "v3link" not in page and "{{pre}}" not in page


def test_the_v3_script_comes_before_app_js_and_its_sheet_after_the_page_s(client):
    page = client.get("/").text
    assert page.index("static/style.css") < page.index("static/v3.css")
    assert page.index("static/i18n.js") < page.index("static/v3.js") < page.index("static/app.js")
    assert client.get("/static/v3.js").status_code == 200 and client.get("/static/v3.css").status_code == 200


@pytest.mark.parametrize("path, status", [
    ("/nope", 404), ("/s/", 404), ("/lane", 404), ("/lane/", 404), ("/lane/a/b", 404), ("/overview/x", 404), ("/new/x", 404),
    ("/Overview", 404), ("/v3x", 404), ("/oldx", 404), ("/static/app.js", 200), ("/terminal", 200)])
def test_a_path_that_is_no_view_is_not_found(client, path, status):
    assert client.get(path, follow_redirects=False).status_code == status


@pytest.mark.parametrize("path", MOVED)
def test_v3_and_old_addresses_are_a_relative_redirect_to_the_same_path_without_the_prefix(client, path):
    r = client.get(path, follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (302, MOVED[path])
    for root in ("https://sala.example.test/", "https://sala.example.test/some/prefix/"):
        assert urljoin(root + path[1:], r.headers["location"]) == root + re.sub(r"^/(v3|old)/?", "", path)
    followed = client.get(path)
    assert followed.status_code == 200 and 'data-ui="v3"' in followed.text


def test_the_chat_session_s_chat_view_is_at_chat_and_a_bare_chat_is_the_root_when_none_is_set(tmp_path, monkeypatch):
    monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    r = app_client(tmp_path).get("/chat", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (302, "./")
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-chat")
    c = app_client(tmp_path)
    r = c.get("/chat", follow_redirects=False)
    assert r.status_code == 200 and BASE.findall(r.text) == ["./"] and 'data-chat-session="demo-chat"' in r.text
    assert c.get("/s/demo-chat", follow_redirects=False).status_code == 200, "the session's own address is its plain view"
    assert c.get("/v3/chat", follow_redirects=False).headers["location"] == "../chat"


def test_the_terminal_query_redirects_from_every_earlier_address_as_from_the_root(client):
    want = client.get("/?arg=demo", follow_redirects=False)
    assert (want.status_code, want.headers["location"]) == (302, "/terminal?arg=demo")
    for path, there in (("/v3?arg=demo", "./?arg=demo"),):
        got = client.get(path, follow_redirects=False)
        assert (got.status_code, got.headers["location"]) == (302, there)
        assert client.get(path).url.path == "/terminal"


def test_an_earlier_address_takes_the_methods_the_page_takes_and_no_other(client):
    for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        want = client.request(method, "/", follow_redirects=False)
        for path in ("/v3", "/v3/overview", "/v3/s/x"):
            got = client.request(method, path, follow_redirects=False)
            assert got.status_code == want.status_code and got.headers.get("allow") == want.headers.get("allow"), (method, path)


def test_the_manifest_s_start_address_opens_the_page_with_no_redirect(client):
    r = client.get("/manifest.webmanifest")
    start, scope = r.json()["start_url"], r.json()["scope"]
    for root in ("https://sala.example.test/", "https://sala.example.test/some/prefix/"):
        assert urljoin(root + "manifest.webmanifest", start) == root and urljoin(root + "manifest.webmanifest", scope) == root
    page = client.get(start if start.startswith("/") else "/", follow_redirects=False)
    assert page.status_code == 200 and 'data-ui="v3"' in page.text


# ── the links to another page are gone ───────────────────────────────────────
def test_the_menu_has_no_row_to_the_old_page_and_its_words_are_gone():
    for key in ("v3.menu.old",):
        assert key not in EN and key not in KO
    js = (A.STATIC / "v3-menu.js").read_text()
    assert "v3-go-old" not in js and 'href: "old/"' not in js and "v3.menu.old" not in js
    assert 'section("screens"' not in js, "the Screens are the sidebar's own nav, not a section of the menu's script"
    rail = (A.STATIC / "v3-rail.js").read_text()
    assert 'groupNav("v3-screens", "v3.menu.sessions")' in rail and "v3-go-old" not in rail and 'href: "old/"' not in rail and "v3.menu.old" not in rail
    ko = (A.STATIC / "i18n-ko.js").read_bytes()
    assert ko.isascii() and b"v3.menu.old" not in ko


@pytest.mark.parametrize("path, to", [("/old", "/"), ("/old/", "/"), ("/old/overview", "/overview")])
def test_the_old_page_s_addresses_answer_a_302_to_the_page_s_own(client, path, to):
    r = client.get(path, follow_redirects=False)
    assert r.status_code == 302 and urljoin("https://sala.example.test" + path, r.headers["location"]) == "https://sala.example.test" + to


# a link to the old page: a quoted or bracketed "old" or "/old", on its own or followed by a slash, a query or a fragment (an attribute, a string, a url())
OLD_LINK = re.compile(r"""(?:["'`=]|url\()/?old(?:[/"'`?#)]|$)""")


def test_the_old_link_pattern_finds_a_link_and_leaves_ordinary_words_alone():
    for link in ('<a href="old/overview">', "location = '/old'", 'fetch("/old/s/x")', "url(/old/x)", "`old/${name}`", 'href=old/'):
        assert OLD_LINK.search(link), link
    for word in ("an old page", "bold/", "the old/new pair", "fold('x')", "/v3/old-thing", 'a.className = "old-row"', "// the old page: old/s/<name>"):
        assert not OLD_LINK.search(word), word


def test_nothing_the_page_loads_links_to_the_old_page(client):
    """The link check of the removal: the page at `/`, every script it loads, the service worker and the manifest hold no link to /old."""
    page = client.get("/").text
    scripts = re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', page) + re.findall(r'<link\b[^>]*\bhref="([^"]+\.js(?:\?[^"]*)?)"', page)
    assert len(scripts) >= 10 and "static/app.js" in " ".join(scripts) and "static/address.js" in " ".join(scripts), scripts
    texts = {"/": page, "/sw.js": client.get("/sw.js").text, "/manifest.webmanifest": client.get("/manifest.webmanifest").text}
    for src in scripts:
        r = client.get("/" + src.lstrip("./"))
        assert r.status_code == 200 and "javascript" in r.headers["content-type"], src
        texts[src] = r.text
    assert all(texts.values())
    found = {name: OLD_LINK.findall(text) for name, text in texts.items() if OLD_LINK.search(text)}
    assert found == {}, found


# ── api/config: the version line ─────────────────────────────────────────────
def test_the_config_carries_the_version_sala_prints_and_runs_the_command_once(tmp_path):
    stub = fake_sala(tmp_path, "echo 'sala v1.2.3'")
    c = app_client(tmp_path, sala_cmd=[str(stub)])
    assert calls(tmp_path) == 0, "nothing runs before the first read of the config"
    for _ in range(6):
        r = c.get("/api/config")
        assert r.status_code == 200 and r.json()["salaVersion"] == "sala v1.2.3"
    for path in ("/", "/overview", "/api/sessions"):
        c.get(path)
    assert calls(tmp_path) == 1, "the command is not run for each request"
    assert (tmp_path / "calls").read_text().strip() == "--version"


@pytest.mark.parametrize("body", ["exit 1", "exit 0", "echo", "echo '  '", "echo 'sala v1.2.3'; exit 3"], ids=["fails", "silent", "blank", "spaces", "late-fail"])
def test_the_config_has_no_version_when_the_command_fails_or_prints_nothing(tmp_path, body):
    c = app_client(tmp_path, sala_cmd=[str(fake_sala(tmp_path, body))])
    r = c.get("/api/config")
    assert r.status_code == 200 and "salaVersion" not in r.json()
    assert c.get("/api/config").status_code == 200 and calls(tmp_path) == 1


def test_the_config_has_no_version_when_there_is_no_command_and_still_answers(tmp_path):
    r = app_client(tmp_path, sala_cmd=[str(tmp_path / "no-such-sala")]).get("/api/config")
    assert r.status_code == 200 and "salaVersion" not in r.json() and {"version", "styles", "commit"} <= set(r.json())


def test_the_version_is_the_first_line_in_one_line_of_at_most_40_characters(tmp_path):
    long = "sala v0.1.0-14-g96630d1 " + "x" * 60
    r = app_client(tmp_path, sala_cmd=[str(fake_sala(tmp_path, f"printf '%s\\n\\nsecond line\\n' '{long}'"))]).get("/api/config")
    assert r.json()["salaVersion"] == long[:40] and len(r.json()["salaVersion"]) == 40
    two = tmp_path / "two"
    two.mkdir()
    r = app_client(two, sala_cmd=[str(fake_sala(two, "printf 'sala   v1.2.3\\nsecond\\n'"))]).get("/api/config")
    assert r.json()["salaVersion"] == "sala v1.2.3"


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_the_version_is_read_again_in_the_background_every_ten_minutes_and_never_twice_at_once():
    clock, answers, later = Clock(), iter(["sala v1", "sala v2", "", "sala v4"]), []
    ran = []
    v = A.SalaVersion(["sala"], clock=clock, read=lambda cmd: ran.append(cmd) or next(answers), spawn=later.append)
    assert ran == [] and v.get() == "sala v1" and len(ran) == 1
    clock.now += 599
    assert v.get() == "sala v1" and len(ran) == 1 and later == []
    clock.now += 1
    assert v.get() == "sala v1", "the request that finds it due is answered with the last reading, not held for the command"
    assert len(later) == 1 and len(ran) == 1
    assert v.get() == "sala v1" and len(later) == 1, "a second request while one runs starts none"
    later.pop()()
    assert len(ran) == 2 and v.get() == "sala v2" and later == []
    clock.now += 600
    v.get()
    later.pop()()
    assert v.get() == "", "a failed reading takes the line away"
    assert all(cmd == ["sala"] for cmd in ran)


def test_a_reading_that_raises_is_an_empty_one_and_waits_its_interval_like_any_result():
    clock, later, n = Clock(), [], []

    def read(cmd):
        n.append(1)
        if len(n) in (2, 3):
            raise RuntimeError("boom")
        return "sala v1"
    v = A.SalaVersion(["sala"], clock=clock, read=read, spawn=later.append)
    assert v.get() == "sala v1"
    clock.now += 600
    v.get()
    later.pop()()   # the background reading raises: no exception, the line goes, the flag is let go
    assert v.get() == "" and later == [] and len(n) == 2, "the failure is kept for the interval, not run again at once"
    clock.now += 600
    v.get()
    assert len(later) == 1, "the flag that holds a second start was let go"
    later.pop()()
    assert v.get() == "" and len(n) == 3


def test_a_first_reading_that_raises_is_not_run_again_by_each_request():
    n = []

    def read(cmd):
        n.append(1)
        raise RuntimeError("boom")
    v = A.SalaVersion(["sala"], clock=Clock(), read=read, spawn=lambda fn: None)
    assert [v.get() for _ in range(5)] == [""] * 5 and len(n) == 1


def test_the_config_has_no_version_when_sala_prints_bytes_that_are_not_utf_8_and_still_answers(tmp_path):
    c = app_client(tmp_path, sala_cmd=[str(fake_sala(tmp_path, "printf 'sala \\377\\376 v1\\n'; exit 3"))])
    for _ in range(3):
        r = c.get("/api/config")
        assert r.status_code == 200 and "salaVersion" not in r.json()
    assert calls(tmp_path) == 1
    two = tmp_path / "two"
    two.mkdir()
    r = app_client(two, sala_cmd=[str(fake_sala(two, "printf 'sala \\377 v1\\n'"))]).get("/api/config")
    assert r.status_code == 200 and r.json()["salaVersion"] == "sala \ufffd v1", "bytes that are no UTF-8 are replaced, not fatal"


def test_the_version_is_read_from_the_install_place_when_sala_is_not_on_the_path(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".local" / "bin").mkdir(parents=True)
    fake_sala(home / ".local" / "bin", "echo 'sala v9.9.9'", name="sala-only-here")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    assert shutil.which("sala-only-here") is None
    r = app_client(tmp_path, sala_cmd=["sala-only-here"]).get("/api/config")
    assert r.status_code == 200 and r.json()["salaVersion"] == "sala v9.9.9"


def test_a_command_that_outlasts_the_timeout_is_stopped_with_its_children_and_the_config_still_answers(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "SALA_VERSION_TIMEOUT", 0.5)
    stub = fake_sala(tmp_path, f'sleep 30 &\necho $! > "{tmp_path}/child"\nwait')   # a child that holds the pipe open past the timeout
    t0 = time.monotonic()
    r = app_client(tmp_path, sala_cmd=[str(stub)]).get("/api/config")
    assert r.status_code == 200 and "salaVersion" not in r.json()
    assert time.monotonic() - t0 < 10, "the read is not held by the child"
    pid = int((tmp_path / "child").read_text())
    for _ in range(50):
        if not Path(f"/proc/{pid}").exists() or Path(f"/proc/{pid}/stat").read_text().split(") ")[-1][0] == "Z":
            break
        time.sleep(0.1)
    else:
        raise AssertionError("the child of the stopped command still runs")


# ── address.js ────────────────────────────────────────────────────────
HARNESS = """
const vm = require("vm"), code = require("fs").readFileSync(%s, "utf8");
const load = (href, base, ui) => {
  let attr = base; const location = new URL(href), replaced = [];
  const tag = { get href() { return new URL(attr, location.href).href; }, set href(v) { attr = v; } };
  const document = { querySelector: () => tag, get baseURI() { return tag.href; }, documentElement: { dataset: ui ? { ui } : {} } };
  const history = { state: null, replaceState: (state, _, url) => { replaced.push(url); location.href = new URL(url, tag.href).href; } };
  const window = {};
  vm.runInNewContext(code, { window, document, location, history, URL, Map });
  return { A: window.SalaAddress, location, replaced };
};
"""
ROOTS = ["https://sala.example.test/", "https://sala.example.test/some/prefix/"]
FORMS = [("#sessions", "overview"), ("#schedules", "schedules"), ("#machines", "machines"), ("#usage", "usage"), ("#new", "new"),
         ("#s=demo-main", "s/demo-main"), ("#s=a%2Fb", "s/a%2Fb"), ("#lane=subscription-1", "lane/subscription-1"), ("#search", "search"),
         ("#search?q=zebra&hours=24", "search?q=zebra&hours=24"), ("#side=", "side"), ("#side=item%2338", "side?item%2338")]


def run_node(body: str):
    r = subprocess.run([NODE, "-e", HARNESS % json.dumps(str(A.STATIC / "address.js")) + body], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
@pytest.mark.parametrize("root", ROOTS, ids=["host-root", "path-prefix"])
def test_a_view_becomes_its_path_with_no_prefix_and_the_path_is_read_back_as_the_view(root):
    cases = [[view, path, "../" * path.count("/") or "./"] for view, path in FORMS]
    cases.append(["", "", "./"])
    got = run_node(f"""const root = {json.dumps(root)};
      console.log(JSON.stringify({json.dumps(cases)}.map(([view, path, base]) => {{
        const from = load(root, "./", "v3").A.url(view), at = load(root + path, base, "v3");
        return [view, from, at.A.here(), at.replaced.length, at.A.url("#usage"), load(root, "./", "v3").A.path(view)]; }})));""")
    for (view, path, _), row in zip(cases, got, strict=True):
        assert row == [view, root + path, view, 0, root + "usage", path], row


@needs_node
@pytest.mark.parametrize("root", ROOTS, ids=["host-root", "path-prefix"])
def test_the_chat_view_is_a_view_of_the_page_only_and_the_fallback_is_the_chat_view_only_with_a_chat_session(root):
    got = run_node(f"""const root = {json.dumps(root)};
      const page = load(root, "./", "v3").A, bare = load(root, "./", "").A;
      console.log(JSON.stringify([page.path("#chat"), page.fallback(true), page.fallback(false), bare.path("#chat"),
        load(root + "chat", "./", "v3").A.here(), page.url("#chat")]));""")
    assert got == ["chat", "#chat", "#sessions", None, "#chat", root + "chat"]


@needs_node
@pytest.mark.parametrize("root", ROOTS, ids=["host-root", "path-prefix"])
def test_a_v3_prefixed_path_is_still_read_as_the_view_and_no_other_prefix_is(root):
    got = run_node(f"""const root = {json.dumps(root)};
      const page = load(root, "./", "v3");
      const at = (p) => page.A.read(new URL(root + p));
      console.log(JSON.stringify([at("s/demo"), at("overview"), at(""), at("v3/s/demo"), at("v3/overview"), at("v3"), at("v3/"), at("v3/chat"),
        at("v3x"), at("v3/v3"), at("old/s/demo"), at("old/"), at("old")]));""")
    assert got == ["#s=demo", "#sessions", "", "#s=demo", "#sessions", "", "", "#chat", None, None, None, None, None]


@needs_node
@pytest.mark.parametrize("root", ROOTS, ids=["host-root", "path-prefix"])
def test_a_link_of_before_is_written_to_the_view_s_path_and_a_path_is_left_alone(root):
    got = run_node(f"""const root = {json.dumps(root)};
      const run = (path, base, ui, hash) => {{ const p = load(root + path + hash, base, ui); return [p.replaced, p.A.here()]; }};
      console.log(JSON.stringify([run("", "./", "v3", "#s=demo-main"), run("", "./", "v3", "#sessions"), run("", "./", "", "#s=demo-main"),
        run("", "./", "", "#sessions"), run("overview", "./", "v3", ""), run("overview", "./", "", ""), run("v3/overview", "../", "v3", ""),
        run("", "./", "v3", "")]));""")
    assert got == [[[root + "s/demo-main"], "#s=demo-main"], [[root + "overview"], "#sessions"],
                   [[root + "s/demo-main"], "#s=demo-main"], [[root + "overview"], "#sessions"], [[], "#sessions"], [[], "#sessions"],
                   [[], "#sessions"], [[], ""]]


@needs_node
def test_the_address_script_reads_the_same_with_no_ui_attribute_at_all():
    """address.js is also run by the older tests with a document that has no documentElement: it must not need one."""
    got = subprocess.run([NODE, "-e", """const vm = require("vm"), code = require("fs").readFileSync(%s, "utf8");
      const location = new URL("https://h/s/x"), tag = { href: "../" }, window = {};
      vm.runInNewContext(code, { window, document: { querySelector: () => tag, get baseURI() { return "https://h/"; } }, location,
        history: { replaceState() {} }, URL, Map });
      console.log(JSON.stringify([window.SalaAddress.here(), window.SalaAddress.path("#s=x")]));""" % json.dumps(str(A.STATIC / "address.js"))],
                         capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stderr
    assert json.loads(got.stdout) == ["#s=x", "s/x"]


# ── v3.js: the version line ──────────────────────────────────────────────────
V3_HARNESS = """
const vm = require("vm"), code = require("fs").readFileSync(%s, "utf8");
const kids = [];
const menu = { id: "v3-side-foot", append(e) { kids.push(e); e.parentNode = menu; } };
const document = { baseURI: "https://sala.example.test/s/x", getElementById: (id) => id === "v3-side-foot" ? menu : kids.find((e) => e.id === id) || null,
  createElement: () => ({ set textContent(v) { this._t = String(v); }, get textContent() { return this._t || ""; }, remove() { kids.splice(kids.indexOf(this), 1); } }) };
const asked = [];
const answers = new Map();
const window = { fetch: (input) => { asked.push(typeof input === "string" ? input : input.url); const a = answers.get(asked[asked.length - 1]) || { ok: true, body: {} };
  return Promise.resolve({ ok: a.ok, body: a.body, clone() { return { json: () => (a.json === false ? Promise.reject(new Error("no json")) : Promise.resolve(a.body)) }; } }); } };
vm.runInNewContext(code, { window, document, URL, Promise, setTimeout });
const tick = () => new Promise((r) => setTimeout(r, 5));
const text = () => kids.map((e) => e.textContent);
"""


def run_v3(body: str):
    r = subprocess.run([NODE, "-e", V3_HARNESS % json.dumps(str(A.STATIC / "v3.js")) + body], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
def test_the_script_draws_the_version_from_the_page_s_own_config_answer_and_asks_for_nothing():
    got = run_v3("""(async () => {
      const out = [];
      out.push(text());
      answers.set("api/config", { ok: true, body: { salaVersion: "sala v1.2.3", version: "x" } });
      const r = await window.fetch("api/config", { cache: "no-store" });
      await tick(); out.push(text(), r.ok, r.body.salaVersion, kids[0].id, kids[0].className);
      await window.fetch("api/config"); await tick(); out.push(text());
      answers.set("api/config", { ok: true, body: { version: "x" } });
      await window.fetch("api/config"); await tick(); out.push(text());
      answers.set("api/config", { ok: true, body: { salaVersion: "sala v0.1.0-14-g96630d1 " + "x".repeat(60) } });
      await window.fetch("api/config"); await tick(); out.push(text()[0].length);
      answers.set("api/config", { ok: false, body: { salaVersion: "sala v9" } });
      await window.fetch("api/config"); await tick(); out.push(text()[0].length);
      answers.set("api/config", { ok: true, json: false });
      await window.fetch("api/config"); await tick(); out.push(text()[0].length);
      await window.fetch("api/sessions"); await window.fetch("static/api/config.json"); await tick(); out.push(asked);
      console.log(JSON.stringify(out)); })();""")
    assert got[0] == []
    assert got[1:5] == [["sala v1.2.3"], True, "sala v1.2.3", "v3-version"] and "v3-version" in got[5]
    assert got[6] == ["sala v1.2.3"], "a second answer with the same line draws no second row"
    assert got[7] == [], "an answer with no version takes the row away"
    assert got[8] == 40 and got[9] == 40 and got[10] == 40, "a refused answer, or one that is no JSON, leaves the row as it was"
    assert got[11] == ["api/config"] * 6 + ["api/sessions", "static/api/config.json"], "the script made no request of its own"
