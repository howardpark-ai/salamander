"""The sender line of the page at /v3 (static/v3-names.js, v3-names.css), the part that needs no browser (test_v3_names_ui.py holds the rest).

What is held:
  - /api/config carries `chatName`, the name the chat session's entry shows (profile.chat_name: SALA_CHAT_NAME, else the session's last word
    capitalized), and has no such key when no chat session is set; a Korean name and one of 40 characters reach the page whole;
  - the page at /v3 loads the script and the style sheet, the page at `/` loads neither (its other bytes are test_v3_shell.py's golden), and both
    files are served;
  - every rule of v3-names.css sits under html[data-ui="v3"], so none can reach the old page;
  - the avatar's words are in both tables with the same placeholder, the Korean written as escapes;
  - a session's picture: a file in the folder `avatars` beside sala's config is listed by api/config and served; no other name is; the
    chat session's picture is embedded in the page at /v3 up to 256 KB and not past it;
  - the script leaves the two renderers alone: it names neither renderMessage nor nodeOf in code.

What a wrong answer costs: a label that names no one or the wrong one, a style that changes the page the owner uses every day. All names are
invented."""

from __future__ import annotations

import os
import re

import pytest
from starlette.testclient import TestClient

from sala_web import app as A
from sala_web import wheresight as WS
from sala_web.config import Settings
from test_i18n import EN, KO

KOREAN = "".join(map(chr, (0xD55C, 0xB098)))   # two Hangul syllables, built so that no file holds them


@pytest.fixture(autouse=True)
def own_setup(tmp_path, monkeypatch):
    """No visit is recorded, no setting of the machine's own, and no chat session until a test sets one."""
    monkeypatch.setattr(WS, "note", lambda request, settings: None)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "sala-config"))
    for k in ("SALA_CHAT_SESSION", "SALA_CHAT_NAME"):
        monkeypatch.delenv(k, raising=False)


@pytest.fixture
def client(tmp_path) -> TestClient:
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    return TestClient(A.create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                                            tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"], sala_cmd=["false"])))


# ── api/config ───────────────────────────────────────────────────────────────
def test_the_config_has_no_chat_name_when_no_chat_session_is_set(client):
    r = client.get("/api/config")
    assert r.status_code == 200 and "chatName" not in r.json()


def test_the_config_names_the_chat_session_as_its_entry_does(client, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-front")
    assert client.get("/api/config").json()["chatName"] == "Front", "the part after the last hyphen, capitalized"
    monkeypatch.setenv("SALA_CHAT_NAME", "  Ada   Demo ")
    assert client.get("/api/config").json()["chatName"] == "Ada Demo", "the setting wins, on one line"


@pytest.mark.parametrize("name", [KOREAN, "x" * 60], ids=["korean", "long"])
def test_the_config_carries_the_name_whole_up_to_forty_characters(client, monkeypatch, name):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-front")
    monkeypatch.setenv("SALA_CHAT_NAME", name)
    got = client.get("/api/config").json()["chatName"]
    assert got == name[:40]


def test_the_config_keeps_every_other_key(client, monkeypatch):
    before = set(client.get("/api/config").json())
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-front")
    after = set(client.get("/api/config").json())
    assert after - before == {"chatName"} and before <= after


def test_a_sessions_picture_is_listed_and_served_from_the_folder_beside_the_config(client, tmp_path):
    assert "avatars" not in client.get("/api/config").json()
    folder = tmp_path / "avatars"
    folder.mkdir()
    art = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2 2"><rect width="2" height="2" fill="#c33"/></svg>'
    (folder / "demo-front.svg").write_text(art)
    (folder / "notes.txt").write_text("not a picture")
    (tmp_path / "outside.svg").write_text(art)
    faces = client.get("/api/config").json()["avatars"]
    assert list(faces) == ["demo-front"] and re.fullmatch(r"api/avatar/demo-front\?v=\d+", faces["demo-front"]), faces
    r = client.get("/" + faces["demo-front"])
    assert r.status_code == 200 and r.text == art and r.headers["content-type"].startswith("image/svg+xml")
    assert r.headers["x-content-type-options"] == "nosniff" and "sandbox" in r.headers["content-security-policy"]
    for other in ("notes", "outside", "..%2Foutside", "none"):
        assert client.get(f"/api/avatar/{other}").status_code == 404, other
    # a newer file of another kind takes over, with no restart
    (folder / "demo-front.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    os.utime(folder / "demo-front.png", ns=(2**61, 2**61))
    assert client.get("/api/avatar/demo-front").headers["content-type"] == "image/png"


# ── the page ─────────────────────────────────────────────────────────────────
def test_the_page_at_v3_loads_the_script_and_the_sheet(client):
    v3 = client.get("/v3").text
    assert re.search(r'<script src="static/v3-names\.js\?v=[^"]+"></script>', v3)
    assert re.search(r'<link rel="stylesheet" href="static/v3-names\.css\?v=[^"]+">', v3)
    for path in ("v3-names.js", "v3-names.css"):
        assert client.get(f"/static/{path}").status_code == 200, path


def test_the_script_comes_before_app_js_so_the_first_config_read_is_seen(client):
    html = client.get("/v3").text
    assert html.index("static/v3-names.js") < html.index("static/app.js")


@pytest.mark.parametrize("size, embedded", [(256 * 1024, True), (256 * 1024 + 1, False)], ids=["at-the-limit", "one-byte-over"])
def test_the_page_embeds_the_chat_picture_up_to_256_kb_and_no_more(client, monkeypatch, tmp_path, size, embedded):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-front")
    (tmp_path / "avatars").mkdir()
    head = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2 2"><rect width="2" height="2" fill="#c33"/><!--'
    tail = '--></svg>'
    art = head + "x" * (size - len(head) - len(tail)) + tail
    (tmp_path / "avatars" / "demo-front.svg").write_text(art, encoding="ascii")
    assert len(art.encode("ascii")) == size
    assert ('name="chat-face"' in client.get("/v3").text) is embedded, size


def test_every_rule_of_the_sheet_is_under_the_v3_attribute():
    css = re.sub(r"/\*.*?\*/", "", (A.STATIC / "v3-names.css").read_text(), flags=re.S)
    selectors = [s.strip() for block in re.findall(r"([^{}]+)\{", css) for s in block.split(",") if s.strip()]
    assert selectors and all(s.startswith('html[data-ui="v3"]') for s in selectors), selectors


def test_the_script_does_not_call_the_renderers():
    code = re.sub(r"/\*.*?\*/", "", (A.STATIC / "v3-names.js").read_text(), flags=re.S)
    assert "renderMessage" not in code and "nodeOf" not in code


# ── words ────────────────────────────────────────────────────────────────────
def test_the_avatars_words_are_in_both_tables_with_the_same_placeholder_and_the_korean_is_escaped():
    assert EN["v3.names.avatar"] == "Avatar of {name}"
    assert "{name}" in KO["v3.names.avatar"] and KO["v3.names.avatar"] != EN["v3.names.avatar"]
    ko = (A.STATIC / "i18n-ko.js").read_bytes()
    assert ko.isascii() and re.search(rb'"v3\.names\.avatar": "\{name\}\\u', ko)
