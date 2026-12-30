"""Outside Advanced, a session's name is never an address (routes_pages.py, static/address.js, notify.py, app.py `_page`).

The rule: the page's address of a session is /chat (the viewer's chat session) or /s/<the session's permanent id>, never /s/<name>: a name is
renamed, reused and a person types it. Only Advanced keeps /s/<name> as it was.

Held here (the browser side is test_name_address_ui.py):
  - GET /s/<name>, Advanced off: the chat session's name (or an old name of it) is a 302 to /chat; another session's name, a retired one's too, is a
    302 to /s/<its id>; a name the registry does not know is a 302 to /chat; the query is kept and the path is relative (a path prefix is kept);
  - GET /s/<id> and /s/<a unique id prefix> are the page, no redirect;
  - GET /s/<name>, Advanced on (the saved setting, the owner's): the page, as before;
  - the script: a session's view `#s=<name>` is written as the path the page's hook gives (the chat view, the id, none), never s/<name>; with no hook
    (Advanced, or before the page's script ran) the name is written as before, and the load never rewrites `/#s=<name>` to a name path itself;
  - a notification's url and the help link name the id, never the name.

Every name and id is invented; ids are made at run time."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import uuid
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from sala_web import app as A
from sala_web import notify as N
from sala_web.config import Settings

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")
ADDRESS_JS = A.STATIC / "address.js"

CHAT = "demo-chat"
OLD_CHAT = "demo-chat-old"
OTHER = "demo-other"
GONE = "demo-gone"
HELP = "demo-help"
IDS = {n: str(uuid.uuid4()) for n in (CHAT, OTHER, GONE, HELP)}


def row(name: str, state: str = "live", aliases: list[str] | None = None) -> dict:
    return {"id": IDS[name], "name": name, "aliases": aliases or [], "project": "projects/demo-a", "role": "front", "state": state,
            "created": "2026-01-01T00:00:00Z", "retired_at": "2026-02-01T00:00:00Z" if state == "retired" else None, "transcripts": []}


@pytest.fixture
def app(tmp_path, monkeypatch):
    """{"client", "advanced"}: the app on a temp state folder with a registry of four sessions; `advanced(True)` saves the setting."""
    monkeypatch.setenv("SALA_CHAT_SESSION", CHAT)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-sala-config"))
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "sala",
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    settings.sala_state_dir.mkdir(parents=True)
    rows = [row(CHAT, aliases=[OLD_CHAT]), row(OTHER), row(GONE, state="retired"), row(HELP)]
    (settings.sala_state_dir / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {r["id"]: r for r in rows}}))

    def advanced(on: bool) -> None:
        settings.state_dir.mkdir(parents=True, exist_ok=True)
        (settings.state_dir / "prefs.json").write_text(json.dumps({"v3Advanced": on}))

    return SimpleNamespace(client=TestClient(A.create_app(settings)), advanced=advanced)


def go(app, path: str):
    return app.client.get(path, follow_redirects=False)


# ── the server ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name", [CHAT, OLD_CHAT])
def test_the_chat_session_s_name_leads_to_the_chat_view(app, name):
    r = go(app, f"/s/{name}")
    assert (r.status_code, r.headers["location"]) == (302, "../chat")
    assert app.client.get(f"/s/{name}").url.path == "/chat"


def test_another_session_s_name_leads_to_its_id_and_the_id_is_the_page(app):
    r = go(app, f"/s/{OTHER}")
    assert (r.status_code, r.headers["location"]) == (302, f"../s/{IDS[OTHER]}")
    assert go(app, f"/s/{IDS[OTHER]}").status_code == 200
    assert 'data-ui="v3"' in app.client.get(f"/s/{OTHER}").text


def test_a_retired_session_s_name_leads_to_its_id_too(app):
    assert go(app, f"/s/{GONE}").headers["location"] == f"../s/{IDS[GONE]}"


def test_a_unique_id_prefix_is_the_page(app):
    r = go(app, f"/s/{IDS[OTHER][:12]}")
    assert r.status_code == 200 and "location" not in r.headers


def test_a_name_that_names_nothing_leads_to_the_chat_view(app):
    assert go(app, "/s/demo-nobody").headers["location"] == "../chat"
    assert go(app, "/s/a/b").headers["location"] == "../../chat"   # a name with a "/" is two steps down: the way up is counted on the path as sent


@pytest.mark.parametrize("ref", ["demo-far", IDS[HELP][::-1], "demo-far-old"])
def test_a_session_of_a_chat_host_is_the_page(app, monkeypatch, ref):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-a")
    r = go(app, f"/s/{ref}%40vm-a")
    assert r.status_code == 200 and "location" not in r.headers and 'data-ui="v3"' in r.text


@pytest.mark.parametrize("name", ["demo-far@vm-b", "demo-far@vm-a@vm-b", "demo-far@VM-A", "@vm-a", "demo-far@"])
def test_a_name_that_is_not_a_chat_host_s_still_leads_to_the_chat_view(app, monkeypatch, name):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-a")
    assert go(app, f"/s/{name}").headers["location"] == "../chat"


def test_with_no_chat_host_set_an_address_with_a_host_leads_to_the_chat_view(app, monkeypatch):
    monkeypatch.delenv("SALA_VM_CHAT_HOSTS", raising=False)
    assert go(app, "/s/demo-far%40vm-a").headers["location"] == "../chat"


def test_the_query_is_kept_across_the_redirect(app):
    assert go(app, f"/s/{OTHER}?debug=timing").headers["location"] == f"../s/{IDS[OTHER]}?debug=timing"


def test_with_no_chat_session_set_the_chat_name_is_a_name_like_any_other(app, monkeypatch):
    monkeypatch.delenv("SALA_CHAT_SESSION")
    assert go(app, f"/s/{CHAT}").headers["location"] == f"../s/{IDS[CHAT]}"


@pytest.mark.parametrize("name", [CHAT, OTHER, GONE, "demo-nobody"])
def test_with_advanced_on_the_name_is_the_page_as_before(app, name):
    app.advanced(True)
    r = go(app, f"/s/{name}")
    assert r.status_code == 200 and "location" not in r.headers and 'data-ui="v3"' in r.text
    app.advanced(False)
    assert go(app, f"/s/{name}").status_code == 302


def test_a_name_with_no_text_is_still_not_found(app):
    assert go(app, "/s/").status_code == 404


# ── what the server writes ───────────────────────────────────────────────────
def test_a_push_for_another_session_opens_its_id_and_one_for_the_chat_session_opens_the_chat_view(monkeypatch, tmp_path):
    monkeypatch.setenv("SALA_CHAT_SESSION", CHAT)
    notifier = SimpleNamespace(settings=SimpleNamespace(sala_state_dir=tmp_path))
    other = N.Notifier._reply_event(notifier, SimpleNamespace(name=OTHER, agent_id=IDS[OTHER]), "reply", "u1", "line")
    chat = N.Notifier._reply_event(notifier, SimpleNamespace(name=CHAT, agent_id=IDS[CHAT]), "reply", "u2", "line")
    bare = N.Notifier._reply_event(notifier, SimpleNamespace(name="demo-run", agent_id=None), "reply", "u3", "line")
    assert other["url"] == "s/" + IDS[OTHER] and chat["url"] == "chat" and bare["url"] == "chat"
    assert OTHER not in other["url"]


def test_the_help_link_names_the_id_and_is_absent_when_the_registry_has_no_such_session(app, monkeypatch):
    monkeypatch.setenv("SALA_HELP_SESSION", HELP)
    assert re.search(r'<a id="sp-help"[^>]* href="s/' + IDS[HELP] + '"', app.client.get("/overview").text)
    monkeypatch.setenv("SALA_HELP_SESSION", "demo-nobody")
    assert 'id="sp-help"' not in app.client.get("/overview").text


# ── the script ───────────────────────────────────────────────────────────────
HARNESS = """
const vm = require("vm"), code = require("fs").readFileSync(__CODE__, "utf8");
const load = (href, hash = "") => {
  const location = new URL(href + hash), replaced = [];
  const tag = { href: new URL("./", location.href).href };
  const document = { querySelector: () => tag, get baseURI() { return tag.href; }, documentElement: { dataset: { ui: "v3" } } };
  const history = { state: null, replaceState: (state, _, url) => { replaced.push(url); } };
  const window = {};
  vm.runInNewContext(code, { window, document, location, history, URL, Map });
  return { A: window.SalaAddress, replaced };
};
"""


def run_node(body: str):
    r = subprocess.run([NODE, "-e", HARNESS.replace("__CODE__", json.dumps(str(ADDRESS_JS))) + body], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
def test_a_hook_decides_the_path_of_a_session_s_view_and_no_hook_keeps_the_name():
    got = run_node("""
      const p = load("https://sala.example.test/overview");
      const before = [p.A.path("#s=demo-a"), p.A.path("#s=a%2Fb")];
      p.A.named((name) => (name === "demo-a" ? "s/id-1" : name === "demo-chat" ? "chat" : name === "demo-none" ? "" : null));
      console.log(JSON.stringify({ before, id: p.A.path("#s=demo-a"), chat: p.A.path("#s=demo-chat"), none: p.A.path("#s=demo-none"),
        keep: p.A.path("#s=demo-c"), url: p.A.url("#s=demo-a"), lane: p.A.path("#lane=x"), overview: p.A.path("#sessions") }));
    """)
    assert got["before"] == ["s/demo-a", "s/a%2Fb"]
    assert (got["id"], got["chat"], got["none"], got["keep"]) == ("s/id-1", "chat", "", "s/demo-c")
    assert got["url"] == "https://sala.example.test/s/id-1"
    assert (got["lane"], got["overview"]) == ("lane/x", "overview")


@needs_node
def test_a_link_of_before_with_a_name_is_not_rewritten_to_a_name_path_at_the_load():
    got = run_node("""
      const a = load("https://sala.example.test/", "#s=demo-a"), b = load("https://sala.example.test/", "#sessions");
      console.log(JSON.stringify({ name: a.replaced, view: b.replaced }));
    """)
    assert got == {"name": [], "view": ["https://sala.example.test/overview"]}
