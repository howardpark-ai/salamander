"""The chat session's chat view and its plain session view have addresses of their own on /v3 (static/address.js, app.py, app.js; web/README.md,
*Addresses* and *The chat session*), without a browser (test_chat_view_address_ui.py holds the page).

The rule: on /v3 `/v3/chat` (the view form `#chat`) is the chat view, with the strip and panel, the kept-back replies, the chat layer, the header's label and the
first paint of chatboot.js; `/v3/s/<the chat session>` (`#s=<name>`) is the same session as a plain session view: no strip, every turn shown (the page asks the
transcript and the stream for `?all=1`). On the old page `#chat` names no view and the session's own address is the chat view, as it was.

Held:
  - address.js, run under node on both pages: `#chat` <-> `chat` on /v3 only (path, url, read, here, the rewrite of a link of before), no view on the old page;
  - the server: `/v3/chat` is the /v3 page with a chat session set and a relative 302 to the /v3 root with none, its trailing slash answers as its neighbours', the
    plain `/v3/s/<name>` is as it was; `/chat` and the old `/s/<chat session>` are a 302 to the chat view, any other `/s/<name>` still to `/v3/s/<name>`;
  - the transcript and the stream of the chat session: without the flag the turns its owner did not start are kept back, with `?all=1` every turn is given, as for
    any session, in every kind of read (last page, before, around, after); the flag changes nothing for another session;
  - the words the page code shares: which session is the chat view (shared.js), which load chatboot.js holds, and the rail's look for a plain chat session.

What a wrong answer costs: the plain view that still holds turns back (the owner reads a thread with holes and no switch), a chat view with no strip, a launch of the
installed app that reopens the wrong view. Names are invented."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import time
import urllib.request
from urllib.parse import urljoin

import pytest

from conftest import NAME, transcript_file
from sala_web import app as A
from sala_web import chatkeep as CK
from test_addresses import ADDRESS_JS, BASE, ROOTS
from test_chatkeep import fold, get_json, pid, read_events, scenario, write
from test_chatturns import OWNER
from test_v3_shell import app_client, visits  # noqa: F401  (visits: the autouse fixture that keeps visits off this box)

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")
SHARED_JS = A.STATIC / "shared.js"
BOOT_JS = A.STATIC / "chatboot.js"
RAIL_JS = A.STATIC / "v3-rail.js"
APP_JS = A.STATIC / "app.js"


# ── address.js ───────────────────────────────────────────────────────────────
# the script run for a page at `href` whose <base> reads `base`, on the page `ui` ("v3" or "" for the old page)
HARNESS = """
const vm = require("vm"), code = require("fs").readFileSync(__CODE__, "utf8");
const load = (href, base = "./", ui = __UI__) => {
  let attr = base; const location = new URL(href), replaced = [];
  const tag = { get href() { return new URL(attr, location.href).href; }, set href(v) { attr = v; } };
  const document = { querySelector: () => tag, get baseURI() { return tag.href; }, documentElement: { dataset: ui ? { ui } : {} } };
  const history = { state: { kept: 1 }, replaceState: (state, _, url) => { replaced.push([state, url]); location.href = new URL(url, tag.href).href; } };
  const window = {};
  vm.runInNewContext(code, { window, document, location, history, URL, Map });
  return { A: window.SalaAddress, location, replaced };
};
"""


def run_node(ui: str, body: str):
    script = HARNESS.replace("__CODE__", json.dumps(str(ADDRESS_JS))).replace("__UI__", json.dumps(ui)) + body
    r = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
@pytest.mark.parametrize("root", ROOTS, ids=["host-root", "path-prefix"])
def test_on_v3_the_chat_view_is_the_path_chat_and_the_path_is_read_back_as_the_view(root):
    got = run_node("v3", f"""const root = {json.dumps(root)};
      const page = load(root + "v3");
      const at = load(root + "v3/chat", "../");
      const plain = load(root + "v3/s/demo-chat", "../../");
      console.log(JSON.stringify({{
        path: page.A.path("#chat"), url: page.A.url("#chat"),
        here: at.A.here(), rewrites: at.replaced.length, read: at.A.read(new URL(root + "v3/chat")), next: at.A.url("#usage"),
        plainHere: plain.A.here(), plainUrl: plain.A.url("#s=demo-chat"),
        bare: page.A.read(new URL(root + "chat")),               // no v3/ in front: no view of this page
        deeper: page.A.read(new URL(root + "v3/chat/x")),
        query: page.A.read(new URL(root + "v3/chat?x=1")),        // another query than the page's own, on a view that has none
      }}));""")
    assert got == {"path": "v3/chat", "url": root + "v3/chat", "here": "#chat", "rewrites": 0, "read": "#chat", "next": root + "v3/usage",
                   "plainHere": "#s=demo-chat", "plainUrl": root + "v3/s/demo-chat", "bare": None, "deeper": None, "query": None}, got


@needs_node
@pytest.mark.parametrize("root", ROOTS, ids=["host-root", "path-prefix"])
def test_on_v3_a_link_of_before_to_the_chat_view_is_rewritten_to_its_path_and_a_session_link_is_not(root):
    got = run_node("v3", f"""const root = {json.dumps(root)};
      console.log(JSON.stringify(["v3#chat", "v3#s=demo-chat"].map((from) => {{ const at = load(root + from); return [at.replaced.map((r) => r[1]), at.A.here()]; }})));""")
    assert got == [[[root + "v3/chat"], "#chat"], [[root + "v3/s/demo-chat"], "#s=demo-chat"]], got


@needs_node
@pytest.mark.parametrize("root", ROOTS, ids=["host-root", "path-prefix"])
def test_on_the_old_page_chat_names_no_view_in_either_direction(root):
    got = run_node("", f"""const root = {json.dumps(root)};
      const page = load(root);
      const hash = load(root + "#chat");
      console.log(JSON.stringify({{
        path: page.A.path("#chat"), url: page.A.url("#chat"),
        readPath: page.A.read(new URL(root + "chat")), readV3: page.A.read(new URL(root + "v3/chat")),
        hashRewrites: hash.replaced.length, hashHere: hash.A.here(), session: page.A.url("#s=demo-chat"),
      }}));""")
    assert got == {"path": None, "url": root, "readPath": None, "readV3": None, "hashRewrites": 0, "hashHere": "", "session": root + "s/demo-chat"}, got


# ── the server's routes ──────────────────────────────────────────────────────
@pytest.fixture
def client(tmp_path):
    return app_client(tmp_path)


def test_v3_chat_is_the_v3_page_when_a_chat_session_is_set(client, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-chat")
    root, r = client.get("/v3", follow_redirects=False), client.get("/v3/chat", follow_redirects=False)
    assert r.status_code == root.status_code == 200
    assert {k: v for k, v in r.headers.items() if k != "content-length"} == {k: v for k, v in root.headers.items() if k != "content-length"}
    assert BASE.findall(root.text) == ["./"] and BASE.findall(r.text) == ["../"]
    assert BASE.sub('<base href="./">', r.text) == root.text and "{{" not in r.text
    assert re.search(r'<html lang="[a-z]+" data-ui="v3">', r.text) and 'data-chat-session="demo-chat"' in r.text


def test_v3_chat_with_no_chat_session_is_a_relative_redirect_to_the_v3_root(client, monkeypatch):
    monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    r = client.get("/v3/chat", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (302, "../v3")
    for base in ("https://sala.example.test/v3/chat", "https://sala.example.test/prefix/v3/chat"):
        assert urljoin(base, "../v3") == base[: -len("/chat")]
    again = client.get("/v3/chat")
    assert again.status_code == 200 and again.url.path == "/v3" and 'data-ui="v3"' in again.text


@pytest.mark.parametrize("session", ["demo-chat", None])
def test_the_trailing_slash_of_v3_chat_answers_as_its_neighbours_do(client, monkeypatch, session):
    if session:
        monkeypatch.setenv("SALA_CHAT_SESSION", session)
    else:
        monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    want = client.get("/v3/overview/", follow_redirects=False)
    got = client.get("/v3/chat/", follow_redirects=False)
    assert got.status_code == want.status_code
    assert got.headers.get("location", "").rstrip("/").endswith("/v3/chat") == want.headers.get("location", "").rstrip("/").endswith("/v3/overview")


def test_v3_chat_takes_the_methods_the_root_takes_and_no_other(client, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-chat")
    for method in ("HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        want = client.request(method, "/v3", follow_redirects=False)
        got = client.request(method, "/v3/chat", follow_redirects=False)
        assert got.status_code == want.status_code and got.headers.get("allow") == want.headers.get("allow"), method


def test_the_plain_session_path_and_the_old_ones_are_as_they_were(client, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-chat")
    plain, other = client.get("/v3/s/demo-chat", follow_redirects=False), client.get("/v3/s/demo-other", follow_redirects=False)
    assert plain.status_code == other.status_code == 200, "no redirect from the chat session's own path"
    assert plain.text == other.text and BASE.findall(plain.text) == ["../../"]
    assert client.get("/old/s/demo-chat", follow_redirects=False).status_code == 200
    old = client.get("/chat", follow_redirects=False)
    assert (old.status_code, old.headers["location"]) == (302, "./v3/chat")
    assert client.get("/v3/chat/x", follow_redirects=False).status_code == 404


# ── the transcript and the stream ────────────────────────────────────────────
def kept(msgs) -> list:
    return [m for m in msgs if m["role"] == CK.KEPT]


def test_all_asks_every_turn_of_the_chat_session_in_every_kind_of_read(served, monkeypatch):
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    path = transcript_file(served)
    write(path, scenario())
    base = f"{served['url']}/api/s/{pid()}/transcript"
    monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    plain = {q: get_json(f"{base}?{q}") for q in ("n=200", "around=0&n=6", "after=0&n=1000")}   # any other session's read: the whole thread
    assert not kept(plain["n=200"]["messages"]) and "Checking." in json.dumps(plain["n=200"]["messages"])
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    # the chat view: no flag, the turns are kept back
    held = get_json(f"{base}?n=200")
    assert len(kept(held["messages"])) == 4 and "Checking." not in json.dumps(held["messages"])
    # the plain view: every turn, the same messages as any other session's read
    for q, want in plain.items():
        got = get_json(f"{base}?{q}&all=1")
        assert got["messages"] == want["messages"], q
        assert not kept(got["messages"]), q
    older = get_json(f"{base}?before={plain['n=200']['before']}&all=1")
    assert older["messages"] == [] and older["start"] is True
    assert get_json(f"{base}?n=200&all=1")["offset"] == path.stat().st_size


@pytest.mark.parametrize("value", ["0", "", "true", "yes", "2"])
def test_only_all_1_gives_the_chat_session_s_every_turn(served, monkeypatch, value):
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    write(transcript_file(served), scenario())
    d = get_json(f"{served['url']}/api/s/{pid()}/transcript?all={value}")
    assert len(kept(d["messages"])) == 4, "the chat view's default is kept"


def test_all_changes_nothing_for_another_session(served, monkeypatch):
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    write(transcript_file(served), scenario())
    url = f"{served['url']}/api/s/{pid()}/transcript"
    assert get_json(url + "?all=1")["messages"] == get_json(url)["messages"]


def events_of(url: str, want: int, mid=None) -> list:
    """The first events of a stream (`want`, or until the reset has come), the reader stopped and the response closed at the end."""
    out: list = []
    stop = threading.Event()
    resp = urllib.request.urlopen(url, timeout=20)
    t = threading.Thread(target=read_events, args=(resp, want, out, stop), daemon=True)
    t.start()
    try:
        end = time.time() + 15
        while time.time() < end and not any(e == "reset" for e, _ in out):
            time.sleep(0.1)
        if mid:
            mid()
        time.sleep(2.5)
    finally:
        stop.set()
        resp.close()
    return out


def test_the_stream_with_all_sends_every_turn_and_without_it_keeps_them_back(served, monkeypatch):
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    path = transcript_file(served)
    lines = scenario()
    write(path, lines[:6])
    held = next(d for e, d in events_of(f"{served['url']}/api/s/{pid()}/stream", 99) if e == "reset")
    assert len(kept(held["messages"])) == 1 and "Checking." not in json.dumps(held["messages"])
    out = events_of(f"{served['url']}/api/s/{pid()}/stream?all=1", 99,
                    mid=lambda: path.open("a", encoding="utf-8").write("".join(json.dumps(d) + "\n" for d in lines[6:])))
    reset = next(d for e, d in out if e == "reset")
    appended = [m for e, d in out if e == "append" for m in d["messages"]]
    both = fold(reset["messages"] + appended)
    assert appended and not kept(both) and "Checking." in json.dumps(both)
    monkeypatch.delenv("SALA_CHAT_SESSION")
    plain = get_json(f"{served['url']}/api/s/{pid()}/transcript?n=200")["messages"]
    assert both == plain


# ── the words the page code shares ───────────────────────────────────────────
def node(program: str):
    out = subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def block(path, tag: str) -> str:
    m = re.search(rf"// <{tag}>[^\n]*\n([\s\S]*?)// </{tag}>", path.read_text(encoding="utf-8"))
    assert m, f"the marked block {tag} is gone"
    return m.group(1)


@needs_node
@pytest.mark.parametrize("s, v3, open_, shown", [
    ({"name": "a", "chat": True}, False, False, True),    # the old page: the session's own address is the chat view
    ({"name": "a", "chat": True}, False, True, True),
    ({"name": "a", "chat": True}, True, True, True),      # /v3 at #chat
    ({"name": "a", "chat": True}, True, False, False),    # /v3 at #s=<name>: a plain session
    ({"name": "a"}, True, True, False),                   # another session is never the chat view
    ({"name": "a", "chat": False}, False, True, False),
    (None, True, True, False),
])
def test_only_the_chat_session_opened_at_the_chat_address_is_the_chat_view_on_v3(s, v3, open_, shown):
    prog = block(SHARED_JS, "chat-view-words") + f"console.log(JSON.stringify(chatViewShown({json.dumps(s)}, {json.dumps(v3)}, {json.dumps(open_)})));"
    assert node(prog) is shown


@needs_node
@pytest.mark.parametrize("hash_, reopens, last, v3, wanted", [
    ("#chat", False, "", True, True),
    ("#s=demo-chat", False, "", True, False),             # /v3: the session's own address is the plain view, nothing to draw ahead of
    ("#s=demo-chat", True, "#chat", True, False),         # an address wins over the last view
    ("", True, "#chat", True, True),                      # the installed app reopens where it was: the chat view
    ("", True, "#s=demo-chat", True, False),              # ... or the plain view
    ("", False, "#chat", True, True),                     # a wide browser with no view opens the default: the chat view on /v3
    ("", False, "", True, True),
    ("", True, "", True, True),                           # nothing saved: the default
    ("#sessions", False, "", True, False),                # an explicit overview address wins over the default
    ("", False, "", False, False),                        # the old page: no default chat view
    ("#sessions", True, "#chat", True, False),
    ("#chat", False, "", False, False),                   # the old page: #chat names no view
    ("#s=demo-chat", False, "", False, True),             # ... and the session's own address is the chat view
    ("", True, "#s=demo-chat", False, True),
    ("", True, "#chat", False, False),
])
def test_the_first_paint_is_held_only_on_the_way_to_the_chat_view(hash_, reopens, last, v3, wanted):
    prog = block(BOOT_JS, "chat-boot-words") + f"console.log(JSON.stringify(chatBootWanted(...{json.dumps(['demo-chat', hash_, reopens, last, v3, '#chat' if v3 else '#sessions'])})));"
    assert node(prog) is wanted


@needs_node
@pytest.mark.parametrize("plain, other", [(None, False), (False, False), (True, True)])
def test_the_rail_counts_a_plain_chat_session_as_another_session(plain, other):
    sessions = [{"name": "front-1"}, {"name": "peer-1"}]
    prog = (block(RAIL_JS, "rail-words") + f"const m = railModel({json.dumps(sessions)}, {{configured: true, session: 'front-1', name: 'Ada'}}, 'front-1', true, null, {json.dumps(plain)});"
            "console.log(JSON.stringify(m.other));")
    assert node(prog) is other


def test_the_page_asks_for_every_turn_wherever_it_reads_the_chat_session_s_thread():
    app = APP_JS.read_text(encoding="utf-8")
    for read in ("api/s/${s.pid}/stream", "api/s/${s.pid}/transcript?around=${f.pos}", "api/sleeping/${encodeURIComponent(name)}/transcript"):
        assert re.search(r"withPlain\(`" + re.escape(read) + r"`", app), read
    assert app.count("plainFlag()") >= 4, "loadOlder and loadNewer add it to the cursor reads"
    assert 'return chatViewShown(s, V3, ' not in app and "chatViewShown(s, V3," in app
    # the sidebar entry, the rail's row, the menu's Chat row and the closed view's fallback all name the chat view
    assert 'SalaAddress.path("#chat")' in app
    assert '"#chat"' in (A.STATIC / "v3-advanced.js").read_text() and '"#chat"' in (A.STATIC / "v3-menu.js").read_text()
    assert '"#chat" : "#s="' in RAIL_JS.read_text()


# ── the default view of a bare /v3 ───────────────────────────────────────────
@needs_node
@pytest.mark.parametrize("ui, chat, want", [("v3", True, "#chat"), ("v3", False, "#sessions"), ("v3", None, "#sessions"), ("", True, "#sessions"), ("", False, "#sessions")])
def test_the_default_view_of_a_launch_is_the_chat_view_on_v3_with_a_chat_session_and_the_overview_otherwise(ui, chat, want):
    got = run_node(ui, f"""const page = load("https://sala.example.test/" + ({json.dumps(ui)} ? "v3" : ""));
      console.log(JSON.stringify([page.A.fallback({json.dumps(chat)}), page.A.here(), page.A.url("#sessions"), page.replaced.length]));""")
    assert got[0] == want and got[1] == "" and got[3] == 0, got
    assert got[2].endswith("/v3/overview" if ui else "/overview"), "an explicit overview is still its own address"


def test_the_bare_v3_is_served_as_the_one_page_with_no_redirect(client, monkeypatch):
    for session in ("demo-chat", None):
        if session:
            monkeypatch.setenv("SALA_CHAT_SESSION", session)
        else:
            monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
        r = client.get("/v3", follow_redirects=False)
        assert r.status_code == 200 and BASE.findall(r.text) == ["./"] and 'data-ui="v3"' in r.text
    assert client.get("/v3/overview", follow_redirects=False).status_code == 200


def test_the_page_takes_its_default_from_the_one_function_and_a_saved_view_wins():
    app = APP_JS.read_text(encoding="utf-8")
    assert app.count("SalaAddress.fallback(") == 2 and '"#sessions", false' not in app
    assert 'last === "#sessions" ? last : SalaAddress.fallback(' in app, "a saved view wins over the default"
    assert "SalaAddress.fallback(true)" in BOOT_JS.read_text(encoding="utf-8"), "the first paint holds for the same default"
