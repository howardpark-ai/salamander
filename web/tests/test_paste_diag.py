"""POST /api/paste-diag: what a phone's paste delivered to the composer, as one line in the server's log (pastediag.py).

The page posts a short summary of each paste, drop or replacement event it logs in `window.__salaPasteLog`; the server keeps only the
whitelisted fields, caps them, and writes one line through the "sala_web" logger (the journal of sala-web.service). A bad body is a 400
and writes nothing, the sixty-first line in a minute is a 429 and writes nothing, and nothing of what was pasted (bytes, text, file
names, URLs, ids) has a field to land in. The page's half (one image pasted, one summary arrives) is test_composer_attach.py's.
No tmux, no browser, no network: the app on a temp folder.
"""

from __future__ import annotations

import json
import logging

import pytest
from starlette.testclient import TestClient

from sala_web import pastediag as PD
from sala_web.app import create_app
from sala_web.config import Settings

URL = "/api/paste-diag"
UA = "Mozilla/5.0 (Linux; Android 14; SM-S911B) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36"


@pytest.fixture
def client(tmp_path):
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    return TestClient(create_app(settings))


def good(**over) -> dict:
    return {**{"type": "paste", "inputType": "", "items": ["file:image/png", "string:text/plain"], "files": 1, "itemCount": 2, "imgs": 0,
               "handlers": ["paste-image"], "added": True, "ua": UA, "at": 12345}, **over}


def post(client, body, **kw):
    kw.setdefault("headers", {"Content-Type": "application/json"})
    return client.post(URL, content=body if isinstance(body, (bytes, str)) else json.dumps(body), **kw)


def diag(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "sala_web" and r.getMessage().startswith("paste-diag")]


@pytest.fixture(autouse=True)
def info(caplog):
    caplog.set_level(logging.INFO, logger="sala_web")


def test_a_good_summary_is_204_and_one_line_in_the_log(client, caplog):
    r = post(client, good())
    assert r.status_code == 204 and r.content == b""
    assert diag(caplog) == [
        f'paste-diag type=paste inputType=- items=file:image/png,string:text/plain files=1 itemCount=2 imgs=0 handlers=paste-image '
        f'added=yes at=12345 ua={json.dumps(UA)}']


def test_the_line_for_each_event_type_and_a_replacement(client, caplog):
    post(client, good(type="beforeinput", inputType="insertFromPaste", handlers=["beforeinput-image", "img-lift"]))
    post(client, good(type="input", inputType="insertReplacementText", items=[], files=0, itemCount=0, handlers=["none"], added=False))
    a, b = diag(caplog)
    assert " type=beforeinput inputType=insertFromPaste " in a and " handlers=beforeinput-image,img-lift " in a
    assert " type=input inputType=insertReplacementText items=none files=0 itemCount=0 " in b and " added=no " in b


def test_a_field_missing_is_a_dash(client, caplog):
    assert post(client, {"type": "paste"}).status_code == 204
    assert diag(caplog) == ['paste-diag type=paste inputType=- items=- files=- itemCount=- imgs=- handlers=- added=- at=- ua=""']


def test_the_whitelist_drops_every_other_field_and_no_text_or_bytes_reach_the_log(client, caplog):
    secret = "hunter2-the-pasted-text"
    extra = {"text": secret, "data": secret, "bytes": "iVBORw0KGgo", "name": "private-shot.png", "url": "https://example.com/secret",
             "session": "sess-123", "conversation": "conv-456", "key": secret, "clipboard": {"text/plain": secret}, "files_names": [secret]}
    assert post(client, {**good(), **extra}).status_code == 204
    (line,) = diag(caplog)
    for needle in (secret, "iVBORw0KGgo", "private-shot", "example.com", "sess-123", "conv-456"):
        assert needle not in line and needle not in caplog.text
    assert line.count("\n") == 0
    # the fields the line names are exactly the whitelist
    assert [w.split("=")[0] for w in line.split(" ")[1:] if "=" in w][:9] == [
        "type", "inputType", "items", "files", "itemCount", "imgs", "handlers", "added", "at"]


def test_a_string_is_cut_to_120_and_a_line_break_or_non_ascii_cannot_forge_a_line(client, caplog):
    forged = "x\nERROR: sala-web: fake line\r "
    assert post(client, good(ua="u" * 500, inputType=forged, items=[forged], handlers=["h" * 300])).status_code == 204
    (line,) = diag(caplog)
    assert "\n" not in line and "\r" not in line and " " not in line
    assert "u" * 120 in line and "u" * 121 not in line and "h" * 120 in line and "h" * 121 not in line
    assert "x?ERROR:?sala-web:?fake?line??" in line and line.startswith("paste-diag type=paste inputType=x?ERROR:")


def test_a_list_is_cut_to_20_entries(client, caplog):
    assert post(client, good(items=[f"file:image/t{i}" for i in range(50)], handlers=[f"h{i}" for i in range(50)])).status_code == 204
    (line,) = diag(caplog)
    items = line.split(" items=")[1].split(" ")[0].split(",")
    handlers = line.split(" handlers=")[1].split(" ")[0].split(",")
    assert items == [f"file:image/t{i}" for i in range(20)] and handlers == [f"h{i}" for i in range(20)]


@pytest.mark.parametrize("body", [
    "not json", "", "[]", "null", "7", '"paste"', "[" * 100000, "{" + '"a":' * 50,
    {}, {"type": "keydown"}, {"type": "Paste"}, {"type": ["paste"]}, {"type": None},
    good(inputType=5), good(items="file:image/png"), good(items=[1]), good(items=[["file:image/png"]]), good(handlers="x"), good(handlers=[None]),
    good(files="1"), good(files=-1), good(files=1.5), good(files=True), good(files=10_001), good(itemCount=None), good(imgs=[]),
    good(added="yes"), good(added=1), good(ua=["x"]), good(ua=5), good(at="now"), good(at=-1), good(at=True), good(at=1e300),
    good(at="inf"),
])
def test_a_bad_body_is_400_and_writes_nothing(client, caplog, body):
    r = post(client, body)
    assert r.status_code == 400, r.text
    assert diag(caplog) == []
    assert "paste-diag" not in caplog.text


def test_a_body_over_4_kb_is_400_and_writes_nothing(client, caplog):
    r = post(client, json.dumps(good(ua="u" * 5000)))
    assert r.status_code == 400 and diag(caplog) == []


def test_the_guards_are_those_of_the_other_posts(client, caplog):
    assert post(client, good(), headers={"Content-Type": "text/plain"}).status_code == 415
    assert client.post(URL, content=json.dumps(good())).status_code == 415
    assert post(client, good(), headers={"Content-Type": "application/json", "Origin": "https://evil.example"}).status_code == 403
    assert client.get(URL).status_code == 405
    assert diag(caplog) == []
    assert post(client, good(), headers={"Content-Type": "application/json; charset=utf-8", "Origin": "http://testserver"}).status_code == 204
    assert len(diag(caplog)) == 1


def test_the_61st_request_in_a_minute_is_429_and_writes_no_line(client, caplog):
    for i in range(PD.PER_MINUTE):
        assert post(client, good(at=i)).status_code == 204
    assert len(diag(caplog)) == 60
    r = post(client, good(at=999))
    assert r.status_code == 429
    assert len(diag(caplog)) == 60 and not any("at=999 " in m for m in diag(caplog))


def test_a_bad_body_counts_toward_the_rate_so_a_flood_of_them_is_stopped_too(client, caplog):
    for _ in range(PD.PER_MINUTE):
        assert post(client, "nope").status_code == 400
    assert post(client, good()).status_code == 429
    assert diag(caplog) == []


def test_the_rate_window_slides():
    now = [0.0]
    rl = PD.RateLimit(3, clock=lambda: now[0])
    assert [rl.allow("a") for _ in range(4)] == [True, True, True, False]
    assert rl.allow("b")                      # another client has its own count
    now[0] = 59.9
    assert not rl.allow("a")
    now[0] = 60.1
    assert rl.allow("a")                      # the first three have aged out


def test_the_route_is_in_the_apps_docstring_and_the_readme():
    from pathlib import Path

    import sala_web.app as app
    assert "POST /api/paste-diag" in app.__doc__
    readme = (Path(__file__).resolve().parent.parent / "README.md").read_text()
    assert "/api/paste-diag" in readme and "paste-diag" in readme
