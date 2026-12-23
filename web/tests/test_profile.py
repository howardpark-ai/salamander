"""The chat session's picture and name as the owner sets them on the page (sala_web.profile, routes_profile).

What a wrong answer costs: a picture that was there before is gone, a photo keeps the place it was taken, a file that runs script is served
from the page, or someone who is not the owner renames the chat. All names are made up (demo-front, Ada).
"""

from __future__ import annotations

import errno
import io
import json
import logging
from types import SimpleNamespace
import os
from pathlib import Path

import pytest
from PIL import Image
from starlette.testclient import TestClient

from sala_web import app as A
from sala_web import config as CFG
from sala_web import owner as OW
from sala_web import profile as PF
from sala_web.notify import Notifier
from sala_web import routes_profile as RP
from sala_web import wheresight as WS
from sala_web.config import Settings

KOREAN = "".join(map(chr, (0xD55C, 0xB098)))   # two Hangul syllables, built so that no file holds them
ART = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2 2"><rect width="2" height="2" fill="#c33"/></svg>'
RED, BLUE = (220, 30, 30), (30, 30, 220)


@pytest.fixture(autouse=True)
def own_setup(tmp_path, monkeypatch):
    """Sala's config folder is the test's own, never this box's."""
    monkeypatch.setattr(WS, "note", lambda request, settings: None)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "sala-config"))
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-front")
    monkeypatch.delenv("SALA_CHAT_NAME", raising=False)


@pytest.fixture
def client(tmp_path) -> TestClient:
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    made = TestClient(A.create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                                            sala_state_dir=tmp_path / "sala-state", tmux_socket_name="salaweb-pytest-unused",
                                            roles_cmd=["false"], sala_cmd=["false"])))
    made.app_registry = tmp_path / "sala-state" / "sessions.json"
    return made


def picture(colour=RED, size=(600, 400), fmt="JPEG", **save) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, fmt, **save)
    return out.getvalue()


def send(client, data: bytes, ctype="image/jpeg", **headers):
    return client.post("/api/profile/picture", content=data, headers={"Content-Type": ctype, **headers})


def shown(client) -> bytes | None:
    """The bytes of the chat session's picture as the page reads it; None for the letter."""
    faces = client.get("/api/config").json().get("avatars", {})
    return client.get("/" + faces["demo-front"]).content if "demo-front" in faces else None


def colour_of(data: bytes) -> str:
    r, _, b = Image.open(io.BytesIO(data)).convert("RGB").getpixel((256, 256))
    return "red" if r > b else "blue"


def test_an_upload_is_stored_as_a_512_square_jpeg_and_served(client, tmp_path, caplog):
    with caplog.at_level(logging.INFO, logger="sala_web"):
        r = send(client, picture(fmt="PNG"), "image/png")
    assert r.status_code == 200 and r.json()["removable"] is True and r.json()["canBack"] is True, r.text
    got = Image.open(io.BytesIO(shown(client)))
    assert got.format == "JPEG" and got.size == (512, 512)
    assert any("profile: picture saved" in m for m in caplog.messages)


def test_the_photo_comes_out_upright_and_keeps_no_place(client):
    # 40x20, left red and right blue, marked "turn a quarter clockwise": upright it is red above blue
    im = Image.new("RGB", (40, 20), BLUE)
    im.paste(RED, (0, 0, 20, 20))
    exif = Image.Exif()
    exif[0x0112] = 6                                     # Orientation
    exif[0x8825] = {1: "N", 2: (37.0, 30.0, 0.0)}        # GPS
    out = io.BytesIO()
    im.save(out, "JPEG", exif=exif, comment=b"taken at home")
    assert Image.open(out).getexif().get_ifd(0x8825), "the sample does carry a place"
    assert send(client, out.getvalue()).status_code == 200
    got = Image.open(io.BytesIO(shown(client)))
    assert not got.getexif() and "comment" not in got.info
    top, bottom = got.getpixel((256, 20)), got.getpixel((256, 490))
    assert top[0] > 150 > top[2] and bottom[2] > 150 > bottom[0], (top, bottom)


def test_remove_and_one_step_back(client):
    assert send(client, picture(RED)).status_code == 200
    assert send(client, picture(BLUE)).status_code == 200
    assert colour_of(shown(client)) == "blue"
    r = client.post("/api/profile/picture/back")
    assert r.status_code == 200 and colour_of(shown(client)) == "red"
    assert client.post("/api/profile/picture/back").status_code == 200 and colour_of(shown(client)) == "blue"
    r = client.delete("/api/profile/picture")
    assert r.status_code == 200 and r.json()["removable"] is False and shown(client) is None
    assert client.delete("/api/profile/picture").status_code == 200, "removing nothing changes nothing"
    assert client.post("/api/profile/picture/back").status_code == 200 and colour_of(shown(client)) == "blue"


def test_only_the_shown_and_the_previous_upload_stay_on_disk(client, tmp_path):
    for colour in (RED, BLUE, RED, BLUE):
        send(client, picture(colour))
    assert len(list((tmp_path / "profile").glob("*.jpg"))) == 2


def test_a_picture_placed_by_hand_is_never_lost_and_the_newer_one_shows(client, tmp_path):
    folder = tmp_path / "avatars"
    folder.mkdir()
    hand = folder / "demo-front.svg"
    hand.write_text(ART)
    assert shown(client) == ART.encode()
    assert send(client, picture(BLUE)).status_code == 200
    assert colour_of(shown(client)) == "blue", "the older .svg does not cover the upload"
    assert client.post("/api/profile/picture/back").status_code == 200 and shown(client) == ART.encode()
    send(client, picture(RED))
    send(client, picture(BLUE))
    r = client.delete("/api/profile/picture")
    assert shown(client) == ART.encode() and r.json()["removable"] is False, "remove returns to the hand-placed picture"
    assert client.delete("/api/profile/picture").status_code == 200 and shown(client) == ART.encode()
    assert client.post("/api/profile/picture/back").status_code == 200 and colour_of(shown(client)) == "blue", "and that is one step back"
    client.delete("/api/profile/picture")
    assert shown(client) == ART.encode() and hand.read_text() == ART, "no page action writes or deletes the file"
    os.utime(hand, ns=(2**62, 2**62))
    assert shown(client) == ART.encode(), "a file placed after the last change shows"
    send(client, picture(RED))
    assert colour_of(shown(client)) == "red", "and an upload after it shows again, whatever the file's date says"


def test_the_picture_goes_by_the_sessions_name_when_the_setting_holds_its_id(client, tmp_path, monkeypatch):
    state = tmp_path / "sala-state"
    state.mkdir()
    (state / "sessions.json").write_text('{"sessions": {"a": {"id": "3f2a9c1e-0000-4000-8000-000000000001", "name": "demo-front", "state": "live"}}}')
    monkeypatch.setenv("SALA_CHAT_SESSION", "3f2a9c1e-0000-4000-8000-000000000001")
    assert send(client, picture()).status_code == 200
    assert list(client.get("/api/config").json()["avatars"]) == ["demo-front"]


def test_two_chat_sessions_keep_their_own(client, monkeypatch):
    client.post("/api/profile/name", json={"name": "Ada"})
    monkeypatch.setenv("SALA_CHAT_SESSION", "other-desk")
    got = client.get("/api/profile").json()
    assert got["name"] == "Desk" and got["custom"] == "" and got["removable"] is False


def test_a_name_set_on_the_page_wins_and_the_default_comes_back(client, monkeypatch, caplog):
    monkeypatch.setenv("SALA_CHAT_NAME", "Setting")
    with caplog.at_level(logging.INFO, logger="sala_web"):
        r = client.post("/api/profile/name", json={"name": f"  {KOREAN}   Ada "})
    assert r.status_code == 200 and r.json()["name"] == f"{KOREAN} Ada" and r.json()["defaultName"] == "Setting", r.text
    assert client.get("/api/config").json()["chatName"] == f"{KOREAN} Ada"
    notifier = SimpleNamespace(settings=SimpleNamespace(sala_state_dir=client.app_registry.parent))
    pushed = Notifier._reply_event(notifier, SimpleNamespace(name="demo-front", agent_id=None), "reply", "u1", "line")
    assert pushed["who"] == f"{KOREAN} Ada", "a notification of the chat session says it too"
    assert f'data-chat-name="{KOREAN} Ada"' in client.get("/").text
    assert any("profile: name saved" in m for m in caplog.messages)
    r = client.post("/api/profile/name", json={"name": " "})
    assert r.status_code == 200 and r.json()["custom"] == "" and r.json()["name"] == "Setting"


@pytest.mark.parametrize("bad", ["x" * (CFG.PROFILE_NAME_MAX + 1), "a\u202eb", "a\x07b", 7, None], ids=["long", "bidi", "control", "number", "missing"])
def test_a_name_that_cannot_be_drawn_is_refused(client, bad):
    r = client.post("/api/profile/name", json={"name": bad})
    assert r.status_code == 400, r.text
    assert client.get("/api/profile").json()["custom"] == ""


@pytest.mark.parametrize("data,ctype,status", [
    (ART.encode(), "image/svg+xml", 415),
    (ART.encode(), "image/jpeg", 400),
    (b"not a picture", "image/png", 400),
    (b"GIF89a\x01\x00\x01\x00\x00\x00\x00;", "image/jpeg", 400),
    (picture()[:200], "image/jpeg", 400),
    (b"", "image/jpeg", 400),
    (b"x" * (RP.MAX_BYTES + 1), "image/jpeg", 413),
], ids=["svg", "svg-called-jpeg", "text", "gif-called-jpeg", "cut-short", "empty", "too-large"])
def test_a_file_that_is_no_picture_is_refused_and_changes_nothing(client, tmp_path, data, ctype, status):
    send(client, picture(RED))
    r = send(client, data, ctype)
    assert r.status_code == status and r.json()["ok"] is False, r.text
    assert colour_of(shown(client)) == "red"


def test_a_picture_of_too_many_pixels_is_refused(client, monkeypatch):
    monkeypatch.setattr(PF, "MAX_PIXELS", 100)
    assert send(client, picture(size=(20, 20))).status_code == 400


def test_there_is_nothing_to_go_back_to_at_the_start(client):
    assert client.post("/api/profile/picture/back").status_code == 409


WRITES = [("POST", "/api/profile/picture", {"content": picture(), "headers": {"Content-Type": "image/jpeg"}}),
          ("DELETE", "/api/profile/picture", {}),
          ("POST", "/api/profile/picture/back", {}),
          ("POST", "/api/profile/name", {"json": {"name": "Eve"}})]


@pytest.mark.parametrize("method,path,extra", WRITES, ids=["upload", "remove", "back", "name"])
def test_a_write_from_another_site_is_refused(client, tmp_path, method, path, extra):
    headers = {**extra.get("headers", {}), "Origin": "https://elsewhere.example"}
    r = client.request(method, path, **{**extra, "headers": headers})
    assert r.status_code == 403 and not (tmp_path / "profile").exists(), r.text


@pytest.mark.parametrize("method,path,extra", WRITES + [("GET", "/api/profile", {})], ids=["upload", "remove", "back", "name", "read"])
def test_someone_who_is_not_the_owner_is_refused(client, tmp_path, monkeypatch, method, path, extra):
    monkeypatch.setenv(OW.OWNERS_ENV, "owner@example.com")
    r = client.request(method, path, **extra)
    assert r.status_code == 403 and r.text == "owner only" and not (tmp_path / "profile").exists()


@pytest.mark.parametrize("method,path,extra", WRITES, ids=["upload", "remove", "back", "name"])
def test_with_no_chat_session_nothing_is_written(client, tmp_path, monkeypatch, method, path, extra):
    monkeypatch.delenv("SALA_CHAT_SESSION")
    assert client.request(method, path, **extra).status_code == 404
    assert not (tmp_path / "profile").exists()


def test_a_name_that_is_not_json_is_refused(client):
    assert client.post("/api/profile/name", content=b'{"name":"Eve"}', headers={"Content-Type": "text/plain"}).status_code == 415


def test_a_hand_picture_older_than_the_removal_is_still_what_remove_returns_to(client, tmp_path):
    send(client, picture(RED))
    client.delete("/api/profile/picture")
    (tmp_path / "avatars").mkdir()
    hand = tmp_path / "avatars" / "demo-front.svg"
    hand.write_text(ART)
    os.utime(hand, ns=(1, 1))   # moved in with an old date
    assert shown(client) == ART.encode()


@pytest.mark.parametrize("odd", [{"a": 1}, ["x"], 7], ids=["object", "list", "number"])
def test_a_state_file_with_a_picture_entry_that_is_no_text_still_works(client, tmp_path, odd):
    folder = tmp_path / "profile"
    folder.mkdir()
    (folder / "demo-front.json").write_text(json.dumps({"previous": odd, "current": odd, "at": 1}))
    assert client.get("/api/profile").status_code == 200
    assert client.post("/api/profile/picture/back").status_code == 409
    assert send(client, picture(RED)).status_code == 200
    assert client.delete("/api/profile/picture").status_code == 200


@pytest.mark.parametrize("fails", [".jpg", ".part", "replace"])
def test_a_save_that_fails_leaves_no_file_behind(client, tmp_path, monkeypatch, fails):
    send(client, picture(RED))
    folder = tmp_path / "profile"
    before = {p.name: p.read_bytes() for p in folder.iterdir()}

    def full(*args, **kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    if fails == "replace":
        monkeypatch.setattr(PF.os, "replace", full)
    else:
        for method in ("write_bytes", "write_text"):
            real = getattr(Path, method)

            def write(self, data, *a, _real=real, **k):
                if self.name.endswith(fails):
                    _real(self, data[:3], *a, **k)   # part of it lands, then the disk is full
                    full()
                return _real(self, data, *a, **k)

            monkeypatch.setattr(Path, method, write)
    assert send(client, picture(BLUE)).status_code == 500
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before


@pytest.mark.parametrize("codes", [(0x3164,), (0x115F,), (0x1160,), (0xFFA0,), (0x2800,), (0x0301, 0x0302), (0x034F,), (0x200B, 0x2060), (0x3164, 0x20, 0x2800)],
                         ids=lambda c: "-".join(f"{x:04x}" for x in c))
def test_a_name_with_nothing_to_see_is_refused(client, codes):
    client.post("/api/profile/name", json={"name": "Ada"})
    r = client.post("/api/profile/name", json={"name": "".join(map(chr, codes))})
    assert r.status_code == 400 and r.json()["error"] == "the name is empty", r.text
    assert client.get("/api/profile").json()["custom"] == "Ada"


def test_a_renamed_chat_session_keeps_its_picture_and_name(client, tmp_path, monkeypatch):
    """The files go by the registry id: after `sala rename` moved the row's name and the setting, nothing was moved and everything is there."""
    state = tmp_path / "sala-state"
    state.mkdir(exist_ok=True)
    one = "3f2a9c1e-0000-4000-8000-000000000001"

    def row(name, aliases=()):
        (state / "sessions.json").write_text(json.dumps({"sessions": {one: {"id": one, "name": name, "aliases": list(aliases), "state": "live"}}}))

    row("demo-front")
    assert send(client, picture(BLUE)).status_code == 200
    assert client.post("/api/profile/name", json={"name": "Ada"}).status_code == 200
    assert (tmp_path / "profile" / f"{one}.json").is_file()
    row("demo-desk", ["demo-front"])
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-desk")
    got = client.get("/api/profile").json()
    assert got["name"] == "Ada" and got["removable"] is True, got
    assert list(client.get("/api/config").json()["avatars"]) == ["demo-desk"]
