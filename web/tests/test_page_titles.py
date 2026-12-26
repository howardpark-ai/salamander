"""The title in the HTML the server sends for each page (pagetitle.py): the page's own name, then the app's, in the saved language, and nothing the page itself
would keep from the account asking. The page's script saying the same after an in-page move and Back: test_page_titles_ui.py. All values are invented."""

from __future__ import annotations

import html
import json
import re
import uuid
from pathlib import Path

import pytest
from starlette.routing import Route
from starlette.testclient import TestClient

from sala_web import app as A
from sala_web import wheresight as WS
from sala_web.config import Settings

CHAT_ID, OTHER_ID, GONE_ID, HELP_ID = (str(uuid.uuid4()) for _ in range(4))   # made at run time: the registry's ids
NOBODY = str(uuid.uuid4())
OWNER, HEADER = "owner@example.test", "X-Test-Identity"
AS_OWNER = {HEADER: OWNER}
AS_OTHER = {HEADER: "guest@example.test"}

# address -> the page's name, for the owner with Advanced on
PAGES = {
    "/": "Zed", "/chat": "Zed",
    "/overview": "Overview", "/machines": "Machines", "/usage": "Usage", "/lane/api": "Lane metered",
    "/jobs": "Scheduled jobs", "/jobs/nightly-sync": "nightly-sync", "/jobs/nightly-sync/on/box-b": "nightly-sync",
    "/new": "New session", "/side": "Quick session", "/search": "Search", "/harness": "Harness",
    f"/s/{OTHER_ID}": "demo-other", "/s/demo-other": "demo-other", f"/s/{GONE_ID}": "demo-gone", f"/s/{NOBODY}": "Session", "/s/nobody-here": "nobody-here",
    "/board": "Board",
    "/board?/quay/items/5": "quay#5", "/board?/items/5": "#5", "/board?/quay/items/a12": "a12",
    "/board?/quay/canvas/3": "Canvas 3", "/board?/quay/closed": "Closed", "/board?/quay/open": "Open items", "/board?/quay/projects": "Projects",
    "/board?/quay/projects/harbor%2520wall": "harbor wall", "/board?/quay/infra/box-b": "box-b", "/board?/quay/runners": "Runners",
    "/board?/quay/audits": "Audits", "/board?/quay/search": "Board search", "/board?/quay/": "quay", "/board?/quay/index.html": "quay",
    "/board?/quay/items/5%23notes": "quay#5", "/board??owner=x": "Board", "/board?board=x": "Zed",
    "/terminal": "Terminal", "/terminal?arg=shell-demo": "shell-demo",
}
# what an account that is not the owner's is told: the job names are the owner's, and the views Advanced keeps are drawn as the chat
NOT_OWNER = {"/jobs": "Scheduled jobs", "/jobs/nightly-sync": "Scheduled jobs", "/jobs/nightly-sync/on/box-b": "Scheduled jobs",
             "/usage": "Zed", "/machines": "Zed", "/lane/api": "Zed", "/new": "Zed", "/side": "Zed", "/overview": "Overview"}


def row(sid: str, name: str, state: str = "live") -> dict:
    return {"id": sid, "name": name, "aliases": [], "project": None, "role": None, "state": state, "created": "2026-01-01T00:00:00Z",
            "retired_at": None if state == "live" else "2026-01-02T00:00:00Z", "transcripts": []}


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in ("SALA_WEB_PATH_PREFIX", "SALA_WEB_TERMINAL_URL", "SALA_TRUSTED_PROXY_KEY_HEADER", "SALA_TRUSTED_PROXY_KEY_FILE", "SALA_OWNER_EMAILS",
              "SALA_OWNER_IDENTITY_HEADER", "SALA_REQUIRE_SIGNIN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.setenv("SALA_ACCOUNT_SOURCE", "http://127.0.0.1:9/userinfo")
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-chat")
    monkeypatch.setenv("SALA_CHAT_NAME", "Zed")
    monkeypatch.setenv("SALA_HELP_SESSION", "demo-help")
    monkeypatch.setenv("SALA_BOARD_URL", "https://board.example.test/")
    monkeypatch.setattr(WS, "note", lambda request, settings: None)
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=tmp_path / "claude", tmux_socket_name="salaweb-pytest-none",
                        roles_cmd=["false"], sala_models=tmp_path / "none.tsv", admin_key=tmp_path / "none-key")
    settings.sala_state_dir.mkdir(parents=True, exist_ok=True)
    rows = [row(CHAT_ID, "demo-chat"), row(OTHER_ID, "demo-other"), row(GONE_ID, "demo-gone", "retired"), row(HELP_ID, "demo-help")]
    (settings.sala_state_dir / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {r["id"]: r for r in rows}}))
    return settings


def save(settings, **prefs) -> None:
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    (settings.state_dir / "prefs.json").write_text(json.dumps(prefs))


def title(client: TestClient, address: str, headers: dict | None = None) -> str:
    r = client.get(address, headers=headers or {})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html"), (address, r.status_code)
    found = re.findall(r"<title>(.*?)</title>", r.text, re.S)
    assert len(found) == 1, (address, found)
    return html.unescape(found[0])


def table(lang: str) -> dict:
    src = (A.STATIC / f"i18n-{lang}.js").read_text()
    return json.loads(src[src.index("{", src.index("window.")):src.rindex("}") + 1])


def test_every_page_s_served_title_is_its_own_name_then_the_app_s(env):
    save(env, v3Advanced=True)
    with TestClient(A.create_app(env)) as client:
        got = {address: title(client, address) for address in PAGES}
    assert got == {address: f"{name} \u00b7 sala" for address, name in PAGES.items()}


def test_no_page_route_is_served_the_bare_app_name(env):
    app = A.create_app(env)
    served = []
    with TestClient(app) as client:
        for route in app.router.routes:
            if not isinstance(route, Route) or "GET" not in (route.methods or ()) or re.match(r"/(api|static)(/|$)", route.path):
                continue
            r = client.get(re.sub(r"\{[^}]*\}", "x", route.path))
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("text/html"):
                served.append(route.path)
                name = re.search(r"<title>(.*?)</title>", r.text, re.S).group(1)
                assert name.endswith(" \u00b7 sala") and "{" not in name, (route.path, name)
    assert {"/", "/chat", "/board", "/overview", "/search", "/terminal"} <= set(served), served


def test_an_account_that_is_not_the_owner_s_is_given_no_page_and_so_no_name(env, monkeypatch):
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    save(env, v3Advanced=True)
    with TestClient(A.create_app(env)) as client:
        for address in NOT_OWNER:
            r = client.get(address, headers=AS_OTHER)
            assert (r.status_code, r.text) == (403, "owner only"), address
        assert title(client, "/jobs/nightly-sync", AS_OWNER) == "nightly-sync \u00b7 sala"
        refused = client.get("/terminal?arg=shell-demo", headers=AS_OTHER)
        assert refused.status_code == 403 and "shell-demo" not in refused.text


def test_an_account_that_cannot_open_the_app_is_told_no_session_s_name(env, monkeypatch):
    monkeypatch.setenv("SALA_REQUIRE_SIGNIN", "1")
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    with TestClient(A.create_app(env)) as client:
        for address in (f"/s/{OTHER_ID}", f"/s/{GONE_ID}", "/chat"):
            r = client.get(address, headers={"Accept": "text/html"}, follow_redirects=False)
            assert r.status_code != 200 and not re.search("demo-other|demo-gone|Zed", r.text), (address, r.status_code)
        assert title(client, f"/s/{OTHER_ID}", AS_OWNER) == "demo-other \u00b7 sala"


def test_a_view_advanced_keeps_back_is_titled_as_the_chat_it_is_drawn_as(env):
    with TestClient(A.create_app(env)) as client:
        for address in ("/machines", "/lane/api", "/new", "/side"):
            assert title(client, address) == "Zed \u00b7 sala", address
        assert title(client, "/usage") == "Usage \u00b7 sala"   # the owner's with Advanced off too


def test_the_title_is_in_the_saved_language(env):
    ko = table("ko")
    form = ko["app.tab.title"]
    save(env, lang="ko", v3Advanced=True)
    with TestClient(A.create_app(env)) as client:
        for address, key in (("/overview", "common.overview"), ("/jobs", "jobs.title"), (f"/s/{NOBODY}", "app.tab.session"), ("/board?/quay/closed", "v3.board.done"), ("/board?/quay/canvas", "v3.board.canvas")):
            assert title(client, address) == form.replace("{page}", ko[key]) != form.replace("{page}", table("en")[key]), address
        assert title(client, "/lane/api") == form.replace("{page}", ko["app.laneTitle"].replace("{name}", "metered"))


def test_a_name_from_the_address_is_text_in_the_title_and_fills_no_placeholder(env):
    save(env, v3Advanced=True)
    with TestClient(A.create_app(env)) as client:
        r = client.get("/s/%3C%2Ftitle%3E%7B%7Blang%7D%7D")
    assert "<title>&lt;/title&gt;{{lang}} \u00b7 sala</title>" in r.text


def test_the_server_and_the_page_name_a_lane_the_same_way():
    from sala_web import lanestate, pagetitle
    shared = (Path(A.STATIC) / "shared.js").read_text()
    pairs = lambda name: dict((k or q, v) for q, k, v in re.findall(r'(?:"([\w-]+)"|(\w+)): "([\w-]+)"', re.search(name + r" = \{(.*?)\}", shared).group(1)))
    assert pairs("LANE_RENAMED") == lanestate.RENAMED
    assert pairs("LANE_LABEL") == pagetitle.LANE_WORDS
