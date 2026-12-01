"""The page at /v3 (the first stage of the second page, built beside the first): the server's side, the address script's rules and the
version line's script, none of it needing a browser (the browser's side is test_v3_shell_ui.py).

What is held:
  - /v3 and the views under it answer with the page `/old/` serves plus `<html data-ui="v3">`, the v3 style sheet and script and the right
    <base>; a path that is no view is a 404, as for the old paths;
  - the page at `/old/` is the same bytes as the markup without the v3 blocks: `<html data-ui="old">`, no v3 script or style sheet, the row to /v3;
  - static/address.js, run under node: on /v3 a view's path has "v3/" in front, on /old/ "old/", and reads back; a link of before (#s=<name>) is
    written to the prefixed path on each;
  - /api/config carries `salaVersion` from `sala --version`: absent when the command fails or prints nothing, the first line trimmed to 40
    characters, and the command is not run for each request (once, then in the background every 10 minutes);
  - the old menu's row that opens /v3 is in the old page always (never in /v3), the /v3 menu's row that opens /old/ is in v3-menu.js, and their
    words are in both tables;
  - static/v3.js, run under node, draws the version line from the page's own api/config answers and makes no request of its own.

What a wrong answer costs: a change to the page the owner uses every day (the old page's bytes), an address that reads as another view, a
version line that costs a request per page or runs a command per request. All names are invented."""

from __future__ import annotations

import json
import re
import shutil
import stat
import subprocess
import time
from html import escape
from pathlib import Path
from urllib.parse import urljoin

import pytest
from starlette.testclient import TestClient

from sala_web import app as A
from sala_web import pageversion as PV
from sala_web.config import Settings
from test_i18n import EN, KO

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")
INDEX = A.STATIC / "index.html"
BASE = re.compile(r'<base href="([^"]*)">')
OLD_VIEWS = {"/old/": "../", "/old/overview": "../", "/old/schedules": "../", "/old/machines": "../", "/old/usage": "../", "/old/new": "../",
             "/old/side": "../", "/old/search": "../", "/old/harness": "../", "/old/lane/api": "../../", "/old/s/x": "../../", "/old/s/a%2Fb": "../../",
             "/old/s/a/b": "../../../", "/old/side?item%2338": "../", "/old/s/x?debug=timing": "../../"}
VIEWS = {"/v3": "./", "/v3/overview": "../", "/v3/schedules": "../", "/v3/machines": "../", "/v3/usage": "../", "/v3/new": "../",
         "/v3/side": "../", "/v3/search": "../", "/v3/lane/api": "../../", "/v3/s/x": "../../", "/v3/s/a%2Fb": "../../",
         "/v3/s/a/b": "../../../", "/v3/side?item%2338": "../", "/v3/s/x?debug=timing": "../../"}


def app_client(tmp_path, **kw) -> TestClient:
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True, exist_ok=True)
    (claude / "projects").mkdir(exist_ok=True)
    return TestClient(A.create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                                            tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"], **kw)))


@pytest.fixture
def client(tmp_path):
    return app_client(tmp_path)


@pytest.fixture(autouse=True)
def visits(monkeypatch):
    """No visit is recorded on this box (`sala where`)."""
    monkeypatch.setattr(A.WS, "note", lambda request, settings: None)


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
def test_a_v3_address_serves_the_page_with_the_v3_attribute_script_and_sheet(client, path):
    r = client.get(path, follow_redirects=False)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
    assert BASE.findall(r.text) == [VIEWS[path]]
    assert re.search(r'<html lang="[a-z]+" data-ui="v3">', r.text)
    assert re.findall(r'<script src="static/v3\.js\?v=\w+"></script>', r.text) and 'href="static/v3.css?v=' in r.text
    assert "{{" not in r.text and "v3-entry" not in r.text
    for root in ("https://sala.example.test/", "https://sala.example.test/some/prefix/"):
        assert urljoin(urljoin(root + path[1:], VIEWS[path]), "static/v3.js") == root + "static/v3.js"


def test_the_v3_script_comes_before_app_js_and_its_sheet_after_the_page_s(client):
    page = client.get("/v3").text
    assert page.index("static/style.css") < page.index("static/v3.css")
    assert page.index("static/i18n.js") < page.index("static/v3.js") < page.index("static/app.js")
    assert client.get("/static/v3.js").status_code == 200 and client.get("/static/v3.css").status_code == 200


@pytest.mark.parametrize("path, old, old_status", [
    ("/v3/nope", "/nope", 404), ("/v3/s", "/s", 307), ("/v3/s/", "/s/", 404), ("/v3/lane", "/lane", 404), ("/v3/lane/", "/lane/", 404),
    ("/v3/lane/a/b", "/lane/a/b", 404), ("/v3/overview/x", "/overview/x", 404), ("/v3/new/x", "/new/x", 404),
    ("/v3/Overview", "/Overview", 404), ("/v3/v3", "/v3", 200), ("/v3x", "/x", 404), ("/v3/static/app.js", "/static/app.js", 200),
    ("/v3/terminal", "/terminal", 200)])
def test_a_v3_path_that_is_no_view_is_not_found_whatever_the_old_path_under_it_answers(client, path, old, old_status):
    assert client.get(path).status_code == 404
    assert client.get(old, follow_redirects=False).status_code == old_status   # the old path's own answer (test_addresses.py has the rest)


def test_the_old_terminal_query_redirects_from_v3_as_from_the_root(client):
    want = client.get("/?arg=demo", follow_redirects=False)
    got = client.get("/v3?arg=demo", follow_redirects=False)
    assert (got.status_code, got.headers["location"]) == (want.status_code, want.headers["location"]) == (302, "/terminal?arg=demo")


def test_a_v3_address_takes_the_methods_the_old_page_takes_and_no_other(client):
    for method in ("HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        want = client.request(method, "/old/", follow_redirects=False)
        got = client.request(method, "/v3", follow_redirects=False)
        assert got.status_code == want.status_code and got.headers.get("allow") == want.headers.get("allow"), method


# ── the old page ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("path", OLD_VIEWS)
def test_an_old_address_serves_the_page_with_the_old_attribute_and_no_v3_script_or_sheet(client, path):
    r = client.get(path, follow_redirects=False)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
    assert BASE.findall(r.text) == [OLD_VIEWS[path]]
    assert re.search(r'<html lang="[a-z]+" data-ui="old">', r.text)
    assert "static/v3." not in r.text and 'id="v3-bar"' not in r.text and "{{" not in r.text
    for root in ("https://sala.example.test/", "https://sala.example.test/some/prefix/"):
        assert urljoin(urljoin(root + path[1:], OLD_VIEWS[path]), "static/address.js") == root + "static/address.js"


def test_a_bare_old_is_a_relative_redirect_to_the_old_root_and_a_path_that_is_no_view_is_not_found(client):
    r = client.get("/old", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (302, "old/")
    assert urljoin("https://sala.example.test/some/prefix/old", "old/") == "https://sala.example.test/some/prefix/old/"
    for path in ("/old/nope", "/old/s/", "/old/lane", "/old/lane/a/b", "/old/overview/x", "/old/old/", "/old/v3", "/old/Overview", "/oldx"):
        assert client.get(path, follow_redirects=False).status_code == 404, path


def test_the_old_terminal_query_redirects_from_old_as_from_the_root(client):
    got = client.get("/old/?arg=demo", follow_redirects=False)
    assert (got.status_code, got.headers["location"]) == (302, "/terminal?arg=demo")


def golden(base: str = "../") -> str:
    """The page text of the old page: index.html with the v3 blocks cut out and the entry row's marks dropped, its tokens filled as the page at `/old/` fills them
    (no chat session, the help session the tests set, the saved language "en")."""
    text = INDEX.read_text()
    for tag in ("v3", "chatboot"):
        text = re.sub(rf"<!--{tag}-->.*?<!--/{tag}-->\n", "", text, flags=re.S)
    text = text.replace("<!--v3link-->", "").replace("<!--/v3link-->", "")
    page, styles = PV.versions(A.STATIC)
    return (text.replace("{{build}}", page).replace("{{v}}", page).replace("{{sv}}", styles).replace("{{brand}}", "salamander")
            .replace("{{owner}}", escape("Rowan")).replace("{{lang}}", "en").replace("{{base}}", base).replace("{{ui}}", ' data-ui="old"')
            .replace("{{pre}}", "old/").replace("{{help}}", "help-session"))


@pytest.mark.parametrize("path, base", [("/old/", "../"), ("/old/overview", "../"), ("/old/s/demo", "../../"), ("/old/lane/api", "../../")])
def test_the_old_page_is_the_markup_without_the_v3_blocks_byte_for_byte(client, monkeypatch, path, base):
    monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    served = client.get(path).text
    assert served == golden(base)
    assert "static/v3." not in served and "v3link" not in served and "<!--v3" not in served and 'data-ui="v3"' not in served


def test_the_markers_are_on_a_line_of_their_own_so_cutting_them_leaves_the_old_markup():
    text = INDEX.read_text()
    for tag in ("v3", "v3link"):
        assert text.count(f"<!--{tag}-->") == text.count(f"<!--/{tag}-->") >= 1
        for m in re.finditer(rf"<!--{tag}-->.*?<!--/{tag}-->\n", text, flags=re.S):
            assert m.start() == 0 or text[m.start() - 1] == "\n", "a block starts a line"


def test_the_markup_s_links_to_the_page_s_views_carry_its_prefix_so_none_opens_the_other_page_by_a_redirect(client):
    for path, pre in {"/old/": "old/", "/v3": "v3/"}.items():
        hrefs = re.findall(r'<a [^>]*\bhref="([^"]*)"', client.get(path).text)
        assert f"{pre}overview" in hrefs and f"{pre}new" in hrefs and f"{pre}harness" in hrefs and f"{pre}side" in hrefs
        bare = [h for h in hrefs if re.match(r"(s/|lane/|overview|schedules|machines|usage|new|side|search|harness)", h)]
        assert bare == [], f"{path}: a link that reaches its page only through a redirect: {bare}"


# ── the switch rows: the old menu to /v3, the /v3 menu to /old/ ──────────────
@pytest.mark.parametrize("path, base", [("/old/", "../"), ("/old/overview", "../"), ("/old/s/demo", "../../"), ("/old/lane/api", "../../")])
def test_the_entry_row_is_the_last_row_of_the_old_menu_always_and_only_there(client, path, base):
    page = client.get(path).text
    row = re.search(r'<a id="v3-entry" class="row-menu-item" href="v3" data-i18n="v3\.entry\.open">Open the new page</a>', page)
    assert row and page.index('id="top-tools"') < row.start() < page.index("</header>")
    assert page[row.end():].lstrip().startswith("</div>") and page[row.end():].split("</div>", 1)[0].count("<") <= 1
    assert urljoin(urljoin("https://sala.example.test/" + path[1:], base), "v3") == "https://sala.example.test/v3"
    for v3 in ("/v3", "/v3/s/demo"):
        assert "v3-entry" not in client.get(v3).text, "the page it opens has no row that opens itself"


def test_the_switch_rows_words_are_in_both_tables_and_the_korean_is_escaped():
    assert EN["v3.entry.open"] == "Open the new page" and KO["v3.entry.open"] and KO["v3.entry.open"] != EN["v3.entry.open"]
    assert EN["v3.menu.old"] == "Open the old page" and KO["v3.menu.old"] and KO["v3.menu.old"] != EN["v3.menu.old"]
    ko = (A.STATIC / "i18n-ko.js").read_bytes()
    assert ko.isascii() and b'"v3.entry.open": "\\u' in ko and b'"v3.menu.old": "\\u' in ko


def test_the_v3_menu_has_one_row_to_the_old_page_after_the_screens_and_never_first():
    js = (A.STATIC / "v3-menu.js").read_text()
    assert re.search(r'el\("a", \{ class: "v3-row v3-link", id: "v3-go-old", href: "old/", text: "v3\.menu\.old" \}\)', js)
    assert js.count("v3-go-old") == 1 and js.count('href: "old/"') == 1
    assert 'section("screens", "v3.menu.screens", ...links, oldRow)' in js, "after Chat, Overview and Pages"


# ── api/config: the version line ─────────────────────────────────────────────
def test_the_config_carries_the_version_sala_prints_and_runs_the_command_once(tmp_path):
    stub = fake_sala(tmp_path, "echo 'sala v1.2.3'")
    c = app_client(tmp_path, sala_cmd=[str(stub)])
    assert calls(tmp_path) == 0, "nothing runs before the first read of the config"
    for _ in range(6):
        r = c.get("/api/config")
        assert r.status_code == 200 and r.json()["salaVersion"] == "sala v1.2.3"
    for path in ("/", "/v3", "/api/sessions"):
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


# ── address.js on /v3 ────────────────────────────────────────────────────────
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
def test_on_v3_a_view_becomes_its_path_under_v3_and_the_path_is_read_back_as_the_view(root):
    cases = [[view, "v3/" + path, "../" * path.count("/") + "../" if path.count("/") else "../"] for view, path in FORMS]
    cases.append(["", "v3", "./"])
    got = run_node(f"""const root = {json.dumps(root)};
      console.log(JSON.stringify({json.dumps(cases)}.map(([view, path, base]) => {{
        const from = load(root, "./", "v3").A.url(view), at = load(root + path, base, "v3");
        return [view, from, at.A.here(), at.replaced.length, at.A.url("#usage"), load(root, "./", "v3").A.path(view)]; }})));""")
    for (view, path, _), row in zip(cases, got, strict=True):
        assert row == [view, root + path, view, 0, root + "v3/usage", path], row


@needs_node
@pytest.mark.parametrize("root", ROOTS, ids=["host-root", "path-prefix"])
def test_on_old_a_view_becomes_its_path_under_old_and_the_path_is_read_back_as_the_view(root):
    cases = [[view, "old/" + path, "../" * path.count("/") + "../" if path.count("/") else "../"] for view, path in FORMS]
    cases.append(["", "old/", "../"])
    got = run_node(f"""const root = {json.dumps(root)};
      console.log(JSON.stringify({json.dumps(cases)}.map(([view, path, base]) => {{
        const from = load(root, "./", "old").A.url(view), at = load(root + path, base, "old");
        return [view, from, at.A.here(), at.replaced.length, at.A.url("#usage"), load(root, "./", "old").A.path(view)]; }})));""")
    for (view, path, _), row in zip(cases, got, strict=True):
        assert row == [view, root + path, view, 0, root + "old/usage", path], row


@needs_node
@pytest.mark.parametrize("root", ROOTS, ids=["host-root", "path-prefix"])
def test_on_old_the_chat_view_is_none_and_the_fallback_is_the_overview_whatever_the_chat_session(root):
    got = run_node(f"""const root = {json.dumps(root)};
      const old = load(root + "old/", "../", "old").A, v3 = load(root + "v3", "./", "v3").A;
      console.log(JSON.stringify([old.path("#chat"), old.fallback(true), old.fallback(false), v3.path("#chat"), v3.fallback(true),
        load(root + "old/chat", "../", "old").A.here()]));""")
    assert got == [None, "#sessions", "#sessions", "v3/chat", "#chat", ""]


@needs_node
@pytest.mark.parametrize("root", ROOTS, ids=["host-root", "path-prefix"])
def test_on_v3_a_path_without_the_prefix_is_no_view_and_on_old_the_v3_paths_are_none_either(root):
    got = run_node(f"""const root = {json.dumps(root)};
      const v3 = load(root + "v3", "./", "v3"), old = load(root + "old/", "../", "old");
      const at = (page, p) => page.A.read(new URL(root + p));
      console.log(JSON.stringify([at(v3, "s/demo"), at(v3, "overview"), at(v3, ""), at(v3, "v3/s/demo"), at(v3, "v3"), at(v3, "v3/"), at(v3, "v3x"),
        at(v3, "old/s/demo"), at(old, "v3/s/demo"), at(old, "v3"), at(old, "s/demo"), at(old, ""), at(old, "old/s/demo"), at(old, "old"), at(old, "old/"),
        at(old, "oldx"), at(old, "old/overview")]));""")
    assert got == [None, None, None, "#s=demo", "", "", None, None, None, None, None, None, "#s=demo", "", "", None, "#sessions"]


@needs_node
@pytest.mark.parametrize("root", ROOTS, ids=["host-root", "path-prefix"])
def test_a_link_of_before_is_written_to_the_prefixed_path_on_v3_and_on_old_and_to_the_plain_path_with_no_ui_attribute(root):
    got = run_node(f"""const root = {json.dumps(root)};
      const run = (path, base, ui, hash) => {{ const p = load(root + path + hash, base, ui); return [p.replaced, p.A.here()]; }};
      console.log(JSON.stringify([run("v3", "./", "v3", "#s=demo-main"), run("v3", "./", "v3", "#sessions"), run("", "./", "", "#s=demo-main"),
        run("", "./", "", "#sessions"), run("v3/overview", "../", "v3", ""), run("overview", "./", "", ""), run("old/", "../", "old", "#s=demo-main"),
        run("old/", "../", "old", "#sessions"), run("old/overview", "../", "old", ""), run("old/", "../", "old", "")]));""")
    assert got == [[[root + "v3/s/demo-main"], "#s=demo-main"], [[root + "v3/overview"], "#sessions"],
                   [[root + "s/demo-main"], "#s=demo-main"], [[root + "overview"], "#sessions"], [[], "#sessions"], [[], "#sessions"],
                   [[root + "old/s/demo-main"], "#s=demo-main"], [[root + "old/overview"], "#sessions"], [[], "#sessions"], [[], ""]]


@needs_node
def test_the_old_page_s_address_script_reads_the_same_with_no_ui_attribute_at_all():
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
const menu = { id: "top-tools", append(e) { kids.push(e); e.parentNode = menu; } };
const document = { baseURI: "https://sala.example.test/v3/s/x", getElementById: (id) => id === "top-tools" ? menu : kids.find((e) => e.id === id) || null,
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
