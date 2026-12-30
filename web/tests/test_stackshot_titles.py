"""The title and icon of every page by the address it is served on (pagetitle.py `whole`, config.on_stackshot): sala's
own keeps "<page> · sala"; served as part of
stackshot (a trusted proxy's prefix, or a prefix set beside a board) it is "<page> - stackshot" or "<page> - <board> -
stackshot", with stackshot's icon.
The pages are found by walking the app's route table. The script's titles in a browser: test_page_titles_ui.py. All
values are invented."""

from __future__ import annotations

import dataclasses
import html
import json
import re
import shutil
import subprocess

import pytest
from starlette.routing import Route
from starlette.testclient import TestClient

from sala_web import app as A
from sala_web import emergency, owner_signin
from sala_web import appsignin as AS
from sala_web import pagetitle as PT
from test_page_titles import env, save, table  # noqa: F401 (a fixture)

KEY = "invented-proxy-key-0123456789abcdef"
ORIGIN = "https://testserver"
STACKSHOT = {"X-Stackshot-Proxy-Key": KEY, "X-Forwarded-Prefix": "/sessions", "X-Forwarded-Chat-Root": "1",
    "X-Forwarded-Shell": "1"}
# stackshot with its chat_at_root off: every page under /sessions/
UNDER = {k: v for k, v in STACKSHOT.items() if k not in ("X-Forwarded-Chat-Root", "X-Forwarded-Shell")}
ADDRESSES = {"sala": {}, "stackshot": STACKSHOT, "stackshot-under": UNDER}
# routes with no GET page of their own without this much set up are reached by the fakes below
MUST_BE_SERVED = {"/", "/chat", "/agents", "/machines", "/usage", "/lane/{id}", "/jobs", "/jobs/{name}", "/new",
    "/side", "/search", "/harness", "/board",
                  "/terminal", "/s/{name:path}", emergency.ROUTE, owner_signin.ROUTE, AS.DONE_PATH}


class Ready:
    ready = True

    def email_of(self, cookie):
        return ""

    def finish(self, request, token):
        return "", "no token"

    def start(self, request):
        return None


@pytest.fixture
def client(env, tmp_path, monkeypatch):
    key = tmp_path / "proxy-key"
    key.write_text(KEY + "\n")
    key.chmod(0o600)
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(key))
    save(env, v3Advanced=True)
    app = A.create_app(dataclasses.replace(env, home_board="quay"))
    button = app.state.emergency_button
    monkeypatch.setattr(button, "enabled", lambda: True)
    monkeypatch.setattr(button, "signin", Ready())
    with TestClient(app, base_url=ORIGIN) as c:
        yield c


def served(client, headers) -> dict[str, str]:
    """route path -> the HTML of every GET route of the app that answers with a page."""
    pages = {}
    routes = [r for r in client.app.router.routes if isinstance(r, Route)]
    assert len(routes) > 50
    for route in routes:
        # /api answers data, never a page; its event stream does not end
        if re.match(r"/api(/|$)", route.path) or (route.methods is not None and "GET" not in route.methods):
            continue
        r = client.get(re.sub(r"\{[^}]*\}", "x", route.path), headers=headers, follow_redirects=False)
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("text/html"):
            pages[route.path] = r.text
    return pages


def wrong(address: str, text: str) -> str:
    """What is wrong with a page's title or icon on this address, or ""."""
    titles = [html.unescape(t) for t in re.findall(r"<title>(.*?)</title>", text, re.S)]
    icons = re.findall(r'<link rel="icon" href="([^"]*)"', text)
    if len(titles) != 1:
        return f"titles: {titles}"
    if address.startswith("stackshot"):
        if not re.fullmatch(r"[^\u00b7{}]+ - stackshot", titles[0]):
            return f"title: {titles[0]}"
        if icons != [PT.STACKSHOT_ICON]:
            return f"icon: {[i[-80:] for i in icons]}"
        if re.search(r'rel="apple-touch-icon" href="(?![^"]*stackshot-apple-touch-icon)', text):
            return "sala's apple-touch-icon"
        # the name and mark at the top of the page
        if re.search(r'>sala</span>|class="brand">salamander|src="static/icons/icon-192', text):
            return "sala's name or mark at the top"
    elif not re.fullmatch(r"[^{}]+ \u00b7 sala",
        titles[0]) or PT.STACKSHOT_ICON in text or "stackshot-apple" in text or "data-title-end" in text:
        return f"title or icon of stackshot: {titles[0]}"
    return ""


@pytest.mark.parametrize("address", list(ADDRESSES))
def test_every_page_of_the_route_table_has_the_address_s_title_form_and_icon(client, address):
    pages = served(client, ADDRESSES[address])
    # with the pages at the root, "/", "/search" and "/terminal" are redirects there; /find is the search page and
    # /shell the terminal page
    missing = (MUST_BE_SERVED - {"/", "/search", "/terminal"} | {"/find",
        "/shell"} if address == "stackshot" else MUST_BE_SERVED) - set(pages)
    assert not missing, missing
    assert {path: w for path, text in pages.items() if (w := wrong(address, text))} == {}


@pytest.mark.parametrize("address", list(ADDRESSES))
def test_the_sign_in_pages_a_post_is_answered_with(client, monkeypatch, address):
    button = client.app.state.emergency_button
    monkeypatch.setattr(button, "press", lambda *a: ("limit", None))
    same = {**ADDRESSES[address], "Origin": ORIGIN, "Sec-Fetch-Site": "same-origin"}
    for path, data in ((emergency.ROUTE, {"press": "t"}), (owner_signin.ROUTE, {"id_token": "x"})):
        r = client.post(path, data=data, headers=same)
        assert r.headers["content-type"].startswith("text/html"), (path, r.status_code, r.text)
        assert wrong(address, r.text) == "", path


def test_the_page_named_done_lets_its_inline_icon_load(client):
    assert "img-src data:" in client.get(AS.DONE_PATH, headers=STACKSHOT).headers["content-security-policy"]
    assert "img-src" not in client.get(AS.DONE_PATH).headers["content-security-policy"]


# address -> the whole title on stackshot's address: a board page names its board (the home board, "quay", when the
# address names none), an item keeps its id first
TITLES = {
    "/usage": "Usage - stackshot",
    "/overview": "Usage - stackshot",   # redirects to /usage
    "/chat": "Zed - stackshot",
    "/terminal?framed=1": "Terminal - stackshot",
    "/terminal?arg=box-b-shell&framed=1": "box-b-shell - stackshot",
    "/s/demo-other": "demo-other - stackshot",
    "/shell?arg=box-b-shell": "box-b-shell - stackshot",
    "/shell": "Terminal - stackshot",
    "/jobs/nightly-sync": "nightly-sync - stackshot",
    "/board?board=x": "Zed - stackshot",
    "/board": "Board - quay - stackshot",
    "/board?/pier/": "Board - pier - stackshot",
    "/board?/pier/items/5": "pier#5 - pier - stackshot",
    "/board?/items/5": "quay#5 - quay - stackshot",
    "/board?/pier/closed": "Closed - pier - stackshot",
    "/board?/projects": "Projects - quay - stackshot",
}


def test_the_titles_on_stackshots_address(client):
    got = {a: html.unescape(re.search(r"<title>(.*?)</title>", client.get(a, headers=STACKSHOT).text,
        re.S)[1]) for a in TITLES}
    assert got == TITLES


def test_the_titles_on_stackshots_address_are_in_the_saved_language(client, env):
    ko = table("ko")
    save(env, lang="ko", v3Advanced=True)
    for address, want in (("/usage", f"{ko['v3.menu.usage']} - stackshot"), ("/board?/pier/closed",
        f"{ko['v3.board.done']} - pier - stackshot"),
                          ("/board", f"{ko['v3.menu.board']} - quay - stackshot")):
        assert f"<title>{want}</title>" in client.get(address, headers=STACKSHOT).text, address


def test_a_proxy_that_is_not_trusted_changes_nothing(client):
    text = client.get("/usage", headers={"X-Forwarded-Prefix": "/sessions"}).text
    assert wrong("sala", text) == ""


def test_a_prefix_set_beside_a_board_is_stackshots_address_and_a_prefix_alone_is_not(client, monkeypatch):
    monkeypatch.setenv("SALA_WEB_PATH_PREFIX", "/sessions")
    assert wrong("stackshot", client.get("/usage").text) == ""
    monkeypatch.delenv("SALA_BOARD_URL")
    assert wrong("sala", client.get("/usage").text) == ""


def manifest(client, headers) -> dict:
    r = client.get("/manifest.webmanifest", headers=headers)
    assert r.headers["content-type"].startswith("application/manifest+json")
    assert r.headers["cache-control"] == "no-cache"
    return r.json()


def test_salas_own_address_serves_the_manifest_and_the_worker_as_written(client):
    for path, name in (("/manifest.webmanifest", "manifest.webmanifest"), ("/sw.js", "sw.js")):
        assert client.get(path).content == (A.STATIC / name).read_bytes(), path


# what an installed app is known by (its id, else its start_url) and what its window holds: as they were before the name
IDENTITY = {"stackshot": {"id": "/sessions/", "start_url": "/chat", "scope": "/"},
            "stackshot-under": {"start_url": "./", "scope": "./"}}


@pytest.mark.parametrize("address", list(IDENTITY))
def test_the_app_installed_from_stackshots_address_is_named_stackshot_and_keeps_its_identity(client, address):
    m = manifest(client, ADDRESSES[address])
    assert (m["name"], m["short_name"]) == ("stackshot", "stackshot")
    assert {k: m[k] for k in ("id", "start_url", "scope") if k in m} == IDENTITY[address]
    for icon in m["icons"]:
        src = icon["src"]
        if src.startswith("data:"):
            assert "%23f0a06a" in src and "M15 34l12 12 22-26" in src, src   # stackshot's check, not sala's glyph
        else:
            assert src == "static/icons/stackshot-apple-touch-icon.png"
            assert client.get("/" + src, headers=ADDRESSES[address]).headers["content-type"] == "image/png"
    assert {i.get("purpose", "any") for i in m["icons"]} == {"any", "maskable"}


# the served worker with no browser: what it shows for each push
WORKER = r"""
const handlers = {}, shown = [];
globalThis.self = {
  addEventListener: (name, f) => { handlers[name] = f; }, skipWaiting: () => {}, clients: { claim: async () => {} },
  registration: { showNotification: async (title, o) => shown.push([title, o.icon]), getNotifications: async () => [] },
};
eval(require("fs").readFileSync(0, "utf8"));
(async () => {
  for (const m of [{}, { title: "sala", body: "New reply" }, { title: "demo-other", body: "done" }]) {
    let p;
    handlers.push({ data: { json: () => m }, waitUntil: (x) => { p = x; } });
    await p;
  }
  console.log(JSON.stringify(shown));
})();
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
@pytest.mark.parametrize("address,app,icon", [
    ("sala", "sala", "static/icons/icon-192.png"),
    ("stackshot", "stackshot", "static/icons/stackshot-apple-touch-icon.png"),
    ("stackshot-under", "stackshot", "static/icons/stackshot-apple-touch-icon.png")])
def test_a_notification_names_and_draws_the_app_of_the_address(client, address, app, icon):
    r = client.get("/sw.js", headers=ADDRESSES[address])
    assert r.headers["content-type"].startswith("text/javascript") and r.headers["cache-control"] == "no-cache"
    out = subprocess.run(["node", "-e", WORKER], input=r.text, capture_output=True, text=True, timeout=30,
                         check=True).stdout
    assert json.loads(out) == [[app, icon], [app, icon], ["demo-other", icon]]
