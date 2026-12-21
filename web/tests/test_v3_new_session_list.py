"""New session (its address) on the v3 page, for the owner's accounts only, and /list, the address of the Session list of before.

What a wrong answer costs: a way to start a session from the web that any signed-in account can use (a trial user queuing work on the owner's machine), an
owner with no way to start a session from the web once the old page is gone, or a saved /list link that leads nowhere.

Held without a browser (the routes): for a request that is not the owner's, every /api/spawn route answers 403 `owner only` and the handler does not run; for the
owner the same routes answer as before; /list redirects to the Overview.
Held in a headless Chromium (390 and 1280 px, against the real server and the stand-in sala of test_new_session.py): no menu has a New session or a Session
list row; for the owner the address /new opens the form in the v3 shell, and Create queues a spawn through the stand-in; for an account that is not the owner
the address #new is replaced; /list opens the Agents tab with every session, and a name there opens its session; with Advanced off there is no Agents table.
Names and addresses are invented (example.test)."""

from __future__ import annotations

import json

import pytest
from starlette.testclient import TestClient

from conftest import CHAT_READY, NAME
from sala_web.app import create_app
from sala_web.config import Settings
from helpers_board_items_ui import wait_for
from helpers_new_session import OPTIONS_LOADED, ROWS_LOADED, click, ns, pick, sala, wait_state  # noqa: F401  (sala: fixture)
from test_owner import HEADER, OTHER, OWNER, as_, configure, env, refused  # noqa: F401  (env: fixture)
from test_v3_advanced_ui import found, page_at
from helpers_chat_session_view_ui import DESKTOP, PHONE, api_chat
from helpers_v3_bar_ui import SIZES, open_at
from helpers_v3_rail_ui import PEERS, SESSIONS_STUB, add_peers, reap, save_advanced  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

SPAWN_GET = ["/api/spawn/options", "/api/spawn/suggest?project=projects/x&role=none", "/api/spawn/status?op=1", "/api/spawn/item?id=ops%23102",
             "/api/spawn/projects?scope=all", "/api/spawn/project/job?id=x"]
SPAWN_POST = ["/api/spawn", "/api/spawn/project", "/api/spawn/project-list", "/api/spawn/project-agent"]
JSON_HEAD = {"Content-Type": "application/json"}


# -- the routes -----------------------------------------------------------------------
@pytest.mark.parametrize("path", SPAWN_GET)
def test_a_non_owner_gets_403_on_every_spawn_read(env, path):
    configure(env)
    c = env["client"]
    assert refused(c.get(path, headers=as_(OTHER))), path
    assert refused(c.get(path)), path
    assert not refused(c.get(path, headers=as_(OWNER))), path


@pytest.mark.parametrize("path", SPAWN_POST)
def test_a_non_owner_gets_403_on_every_spawn_write_and_the_owner_is_let_through(env, path):
    configure(env)
    c = env["client"]
    assert refused(c.post(path, content=b"{}", headers={**JSON_HEAD, **as_(OTHER)})), path
    assert refused(c.post(path, content=b"{}", headers=JSON_HEAD)), path
    assert not refused(c.post(path, content=b"{}", headers={**JSON_HEAD, **as_(OWNER)})), path


OPS_ROUTES = [("get", "/terminal?arg=x"), ("get", "/api/debug/timing"), ("post", "/api/debug/timing")]


@pytest.mark.parametrize("method, path", OPS_ROUTES)
def test_the_terminal_page_and_the_debug_logs_are_the_owner_s(env, method, path):
    configure(env)
    c = env["client"]
    send = lambda headers: getattr(c, method)(path, headers=headers, **({"content": b"{}"} if method == "post" else {}))  # noqa: E731
    assert refused(send({**JSON_HEAD, **as_(OTHER)})), path
    assert refused(send(JSON_HEAD)), path
    assert not refused(send({**JSON_HEAD, **as_(OWNER)})), path


def test_wake_is_not_gated_because_the_daily_session_view_calls_it(env):
    configure(env)
    assert not refused(env["client"].post("/api/wake", content=b"{}", headers={**JSON_HEAD, **as_(OTHER)}))


WAKE_OP, SPAWN_OP = "1760000000-111", "1760000001-222"


@pytest.fixture
def ops(tmp_path, monkeypatch):
    """An app with a list of owners and a queue folder holding a failed wake op and a spawn op (marker files as lib/op.sh writes them)."""
    for k in ("SALA_OWNER_EMAILS", "SALA_OWNER_IDENTITY_HEADER", "SALA_ACCOUNT_SOURCE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    state = tmp_path / "sala-state"
    (state / "ops" / "done").mkdir(parents=True)
    (state / "ops" / "done" / f"{WAKE_OP}.op").write_text(
        "state=stuck\nresult=pane gone\nverb=wake\nfrom=sala-web\ntime=2026-12-05T01:00:00Z\narg=--only\narg=ada\nunit=secret-unit\n")
    (state / "ops" / "done" / f"{SPAWN_OP}.op").write_text("state=stuck\nresult=boom\nverb=spawn\narg=--project\narg=projects/secret\n")
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, tmux_socket_name="salaweb-pytest-unused",
                        roles_cmd=["false"], sala_state_dir=state)
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    return TestClient(create_app(settings), follow_redirects=False)


def test_a_non_owner_reads_a_wake_op_s_state_and_result_and_nothing_else(ops):
    for headers in (as_(OTHER), {}):
        r = ops.get(f"/api/spawn/status?op={WAKE_OP}", headers=headers)
        assert r.status_code == 200 and r.json() == {"op": WAKE_OP, "state": "stuck", "result": "pane gone"}, (headers, r.text)


@pytest.mark.parametrize("query", [f"?op={SPAWN_OP}", "?op=1760000002-333", "?op=nonsense", "?op=", ""])
def test_a_non_owner_gets_403_for_a_non_wake_op_an_unknown_op_and_no_op_id(ops, query):
    for headers in (as_(OTHER), {}):
        assert refused(ops.get("/api/spawn/status" + query, headers=headers)), (query, headers)


def test_the_owner_s_status_read_is_unchanged(ops):
    for op, verb in ((WAKE_OP, "wake"), (SPAWN_OP, "spawn")):
        d = ops.get(f"/api/spawn/status?op={op}", headers=as_(OWNER)).json()
        assert d["op"] == op and d["verb"] == verb and d["state"] == "stuck" and d["args"], d
    assert ops.get(f"/api/spawn/status?op={WAKE_OP}", headers=as_(OWNER)).json()["unit"] == "secret-unit"
    assert ops.get("/api/spawn/status?op=nonsense", headers=as_(OWNER)).status_code == 400
    assert ops.get("/api/spawn/status?op=1760000002-333", headers=as_(OWNER)).status_code == 404


@pytest.mark.parametrize("path, to", [("/list", "overview"), ("/list?debug=1", "overview?debug=1")])
def test_the_old_list_address_redirects_to_the_overview(env, path, to):
    r = env["client"].get(path, follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == to, (r.status_code, r.headers)


# -- the page --------------------------------------------------------------------------
@pytest.mark.parametrize("size", SIZES)
def test_the_owner_s_sessions_group_has_no_session_list_row_and_no_menu_offers_new_session(served, browser, monkeypatch, size):
    page_at(browser, served, monkeypatch, f"/s/{NAME}", True, size)
    got = browser.evaluate("[...document.querySelectorAll('#v3-screens-top a.v3-nav, #v3-screens a.v3-nav')].map((a) => a.id + ' ' + new URL(a.href).pathname)")
    assert [x.split(" ")[0] for x in got] == ["v3-go-chat", "v3-go-overview", "v3-go-jobs", "v3-go-schedules", "v3-go-machines", "v3-go-usage"], got
    assert not any("/old/" in x for x in got), got
    drawn = browser.evaluate("""[...document.querySelectorAll('a[href]')].filter((a) => !a.closest('#new-pane') && new URL(a.href).pathname === '/new'
      && a.getClientRects().length > 0).map((a) => a.id)""")
    assert drawn == [], drawn


AGENT_NAMES = "[...document.querySelectorAll('#sp-table tbody td:first-child a')].map((a) => a.textContent)"


@pytest.mark.parametrize("size", SIZES)
def test_the_old_list_address_opens_the_agents_tab_with_every_session_and_a_name_opens_it(served, browser, monkeypatch, size):
    page_at(browser, served, monkeypatch, "/list", True, size, ready="")
    want = json.dumps([NAME, *PEERS])
    assert wait_for(browser, f"document.body.classList.contains('overview-open') && {want}.every((n) => ({AGENT_NAMES}).includes(n))", 20.0), browser.evaluate(
        f"[location.href, document.body.className, {AGENT_NAMES}]")
    assert browser.evaluate("location.pathname.endsWith('/overview') && document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    assert browser.evaluate(f"(() => {{ const a = [...document.querySelectorAll('#sp-table tbody td:first-child a')].find((x) => x.textContent === {json.dumps(PEERS[0])}); a.click(); return true; }})()")
    assert wait_for(browser, f"SalaAddress.here() === '#s={PEERS[0]}' && !document.body.classList.contains('overview-open')", 10.0), browser.evaluate("[location.href, document.body.className]")


SAVED_LIST = "try { if (location.protocol === 'http:') localStorage.setItem('salaweb.lastView3', '#list'); } catch (e) {}"


def test_a_phone_whose_saved_view_is_the_old_list_opens_the_agents_tab(served, browser, monkeypatch):
    page_at(browser, served, monkeypatch, "/", True, PHONE, ready="", scripts=[SAVED_LIST])   # a chat session is set, so the fallback view is the chat
    assert wait_for(browser, "SalaAddress.here() === '#sessions' && document.body.classList.contains('overview-open') && !!document.querySelector('#sp-table')", 20.0), browser.evaluate(
        "[location.href, document.body.className]")


def test_with_advanced_off_the_old_list_address_shows_no_agents_table(served, browser, monkeypatch):
    page_at(browser, served, monkeypatch, "/list", False, ready="")
    # the redirect lands before the page's scripts have taken the Advanced pieces out, so the wait is for the pieces to be gone
    gone = "document.readyState === 'complete' && location.pathname.endsWith('/overview') && !document.querySelector('#ov-agents') && !document.querySelector('#v3-go-schedules')"
    assert wait_for(browser, gone, 15.0), browser.evaluate("[location.href, document.body.className]")


@pytest.mark.parametrize("path", ["/new", "/list", "/side"])
def test_for_an_account_that_is_not_the_owner_neither_page_opens_and_there_is_no_row(served, browser, monkeypatch, path):
    add_peers(served)
    save_advanced(served, True)   # the owner's saved setting is on, saved before the list is set
    monkeypatch.setenv("SALA_OWNER_EMAILS", "owner@example.test")   # a list is set and this visit carries no identity on it
    open_at(browser, served, monkeypatch, path, DESKTOP, "light", doc=api_chat(), scripts=[SESSIONS_STUB], ready="")
    assert browser.evaluate("document.documentElement.dataset.owner") == "0"
    assert found(browser, ["#v3-go-new", "#v3-go-schedules", "#v3-go-usage"]) == []
    assert wait_for(browser, "!document.body.classList.contains('new-open')", 15.0), browser.evaluate("[location.href, document.body.className]")
    if path == "/list":   # it lands on the Overview, which has no Agents table for this account
        # the table is in the markup until the page's scripts take it out, so the wait is for it to be gone
        assert wait_for(browser, "location.pathname.endsWith('/overview') && !document.querySelector('#ov-agents')", 15.0), browser.evaluate("[location.href, document.body.className]")
        assert found(browser, ["#ov-agents"]) == []


@pytest.mark.parametrize("size", SIZES)
def test_the_owner_opens_new_session_by_its_address_and_creates_one_through_the_stand_in_sala(sala, served, browser, monkeypatch, size):  # noqa: F811
    page_at(browser, served, monkeypatch, "/new", True, size, ready="")
    assert wait_for(browser, "document.body.classList.contains('new-open') && !nav.busy", 10.0), browser.evaluate("[location.href, document.body.className]")
    assert wait_for(browser, ROWS_LOADED, 15.0), ns(browser)
    assert wait_for(browser, OPTIONS_LOADED, 15.0), ns(browser)
    g = browser.evaluate("""(() => { const r = (s) => { const b = document.querySelector(s).getBoundingClientRect(); return [Math.round(b.left), Math.round(b.top), Math.round(b.width)]; };
      return { ui: document.documentElement.dataset.ui, bar: r('#v3-bar'), pane: r('#new-pane'), over: document.documentElement.scrollWidth - document.documentElement.clientWidth,
               title: document.querySelector('#title .name').textContent, quick: document.getElementById('np-quick').getAttribute('href') }; })()""")
    assert g["ui"] == "v3" and g["over"] <= 0 and g["title"] == "New session" and g["quick"] == "side", g
    assert g["pane"][2] > 0 and g["pane"][0] + g["pane"][2] <= size[0], g
    click(browser, "#ns-scopes .ns-chip[data-scope=gamma]")
    assert wait_for(browser, ROWS_LOADED, 15.0), ns(browser)
    pick(browser, "projects/gamma-harbor")
    assert wait_for(browser, "document.querySelector('#ns-name').value === 'gamma-harbor-pink'", 15.0)
    click(browser, "#ns-submit")
    wait_state(browser, "gamma-harbor-pink: queued")
    (rec,) = sala.spawns()
    assert rec["argv"][2:7] == ["gamma-harbor-pink", "--project", "projects/gamma-harbor", "--role", "none"], rec


def test_the_quick_session_form_opens_in_the_v3_shell(sala, served, browser, monkeypatch):  # noqa: F811
    page_at(browser, served, monkeypatch, "/side", True, ready="")
    assert wait_for(browser, "document.body.classList.contains('new-open') && document.body.classList.contains('side-mode')", 15.0), browser.evaluate("[location.href, document.body.className]")
    assert browser.evaluate("document.documentElement.dataset.ui") == "v3" and json.loads(json.dumps(ns(browser)["open"])) is True
