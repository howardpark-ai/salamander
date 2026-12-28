"""POST /api/call-record: the zip of one voice call is stored privately under sala's state directory.

Held, against a real app and a real filesystem:
  - an accepted record is one 0600 file in a 0700 directory, under a name the server chose, with the bytes as sent, and one log line;
  - the same record zipped again is not stored twice; another record is;
  - with owners configured, a request with no identity, or another one, is refused and nothing is written;
  - a request from another site, or with a content type a cross-site form could send, is refused;
  - too large (declared or only found while reading), not enough disk, not a zip, and a zip that is no call record are refused;
  - a refused upload leaves nothing behind and logs one line.
All addresses are invented (example.test)."""

from __future__ import annotations

import asyncio
import io
import logging
import os
import re
import shutil
import stat
import time
import zipfile

import pytest
from starlette.testclient import TestClient

from sala_web import routes_callrecord
from sala_web.app import create_app
from sala_web.config import Settings

ZIP = {"Content-Type": "application/zip"}
OWNER = "owner@example.test"
HEADER = "X-Test-Identity"
NAME_RE = re.compile(r"call-\d{8}T\d{6}Z-[0-9a-f]{32}\.zip")


@pytest.fixture(autouse=True)
def no_owner_list(monkeypatch):
    monkeypatch.delenv("SALA_OWNER_EMAILS", raising=False)
    monkeypatch.delenv("SALA_OWNER_IDENTITY_HEADER", raising=False)


def make(tmp_path, **kw):
    kw.setdefault("min_free_bytes", 0)
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", sala_state_dir=tmp_path / "sala",
                        claude_dir=tmp_path / "claude", tmux_socket_name="salaweb-pytest-none", roles_cmd=["false"],
                        sala_models=tmp_path / "none.tsv", admin_key=tmp_path / "none-key", **kw)
    return TestClient(create_app(settings)), tmp_path / "sala" / "call-records"


def record(heard="hello", when=(2026, 1, 2, 3, 4, 6), events=True) -> bytes:
    """A zip laid out as the app's: one folder per call with a summary, the event log and the sound."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        def add(name, data):
            z.writestr(zipfile.ZipInfo(f"20260102-030405/{name}", date_time=when), data)
        add("summary.txt", f"heard: {heard}\n")
        if events:
            add("events.log", f"1\t0\tHEARD\t{heard}\n")
        add("audio/chunk-0001.wav", b"RIFF" + bytes(200))
    return out.getvalue()


def stored(folder):
    """Every file left in the directory, partial ones too."""
    return sorted(folder.iterdir()) if folder.exists() else []


def test_a_record_is_stored_privately_under_a_name_the_server_chose(tmp_path, caplog):
    client, folder = make(tmp_path)
    data = record()
    with caplog.at_level(logging.INFO, logger="sala_web"):
        r = client.post("/api/call-record?name=../../escape.sh", content=data,
                        headers={**ZIP, "Content-Disposition": 'attachment; filename="../../escape.sh"'})
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True
    [file] = stored(folder)
    assert file.name == r.json()["name"] and NAME_RE.fullmatch(file.name)
    assert file.read_bytes() == data
    assert stat.S_IMODE(file.stat().st_mode) == 0o600
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert not list(tmp_path.rglob("escape.sh"))
    lines = [m for m in caplog.messages if m.startswith("call record")]
    assert lines == [f"call record stored: {file.name} {len(data)} bytes"]


def test_the_same_record_zipped_again_is_not_stored_twice(tmp_path):
    client, folder = make(tmp_path)
    first = client.post("/api/call-record", content=record(), headers=ZIP)
    again = client.post("/api/call-record", content=record(when=(2026, 5, 6, 7, 8, 10)), headers=ZIP)
    assert first.status_code == again.status_code == 200
    assert again.json()["ok"] is True and again.json()["name"] == first.json()["name"]
    assert len(stored(folder)) == 1
    other = client.post("/api/call-record", content=record(heard="another call"), headers=ZIP)
    assert other.json()["name"] != first.json()["name"]
    assert len(stored(folder)) == 2


@pytest.mark.parametrize("identity", [None, "someone-else@example.test"])
def test_a_request_that_is_not_the_owners_is_refused(tmp_path, monkeypatch, caplog, identity):
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    client, folder = make(tmp_path)
    with caplog.at_level(logging.INFO, logger="sala_web"):
        r = client.post("/api/call-record", content=record(), headers={**ZIP, **({HEADER: identity} if identity else {})})
    assert r.status_code == 403 and r.text == "owner only"
    assert stored(folder) == []
    want = "sign-in refused: reason=not_owner route=/api/call-record time="
    assert len([m for m in caplog.messages if m.startswith(want)]) == 1


def test_the_owner_is_accepted_when_owners_are_configured(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    client, folder = make(tmp_path)
    r = client.post("/api/call-record", content=record(), headers={**ZIP, HEADER: OWNER})
    assert r.status_code == 200, r.text
    assert len(stored(folder)) == 1


@pytest.mark.parametrize("origin", ["https://evil.example.test", "null"])
def test_a_request_from_another_site_is_refused(tmp_path, origin):
    client, folder = make(tmp_path)
    r = client.post("/api/call-record", content=record(), headers={**ZIP, "Origin": origin})
    assert r.status_code == 403, r.text
    assert r.json()["ok"] is False
    assert stored(folder) == []


def test_the_pages_own_origin_is_accepted(tmp_path):
    client, folder = make(tmp_path)
    r = client.post("/api/call-record", content=record(), headers={**ZIP, "Origin": "http://testserver"})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("content_type", ["text/plain", "multipart/form-data; boundary=x", "application/x-www-form-urlencoded", None])
def test_only_a_zip_content_type_is_taken(tmp_path, content_type):
    client, folder = make(tmp_path)
    r = client.post("/api/call-record", content=record(), headers={"Content-Type": content_type} if content_type else {})
    assert r.status_code == 415, r.text
    assert stored(folder) == []


@pytest.mark.parametrize("declared", [True, False])
def test_too_large_is_refused_and_leaves_nothing(tmp_path, caplog, declared):
    data = record()
    client, folder = make(tmp_path, max_file_upload_bytes=len(data) - 1)
    # a generator body is sent chunked, with no Content-Length: the limit has to be found while reading
    body = data if declared else iter([data[:100], data[100:]])
    with caplog.at_level(logging.INFO, logger="sala_web"):
        r = client.post("/api/call-record", content=body, headers=ZIP)
    assert r.status_code == 413, r.text
    assert stored(folder) == []
    assert len([m for m in caplog.messages if m.startswith("call record refused: /api/call-record 413")]) == 1


def test_a_record_that_would_fill_the_disk_is_refused(tmp_path):
    client, folder = make(tmp_path, min_free_bytes=10**18)
    r = client.post("/api/call-record", content=record(), headers=ZIP)
    assert r.status_code == 507, r.text
    assert stored(folder) == []


@pytest.mark.parametrize("declared", [True, False])
def test_the_disk_is_looked_at_again_while_the_record_arrives(tmp_path, monkeypatch, declared):
    # room when the request starts, none once the body is coming in (a chunked body, or other uploads taking the space)
    looks = []

    def disk_usage(path):
        looks.append(path)
        return shutil._ntuple_diskusage(10**12, 0, 10**12 if len(looks) == 1 else 0)

    monkeypatch.setattr(routes_callrecord.shutil, "disk_usage", disk_usage)
    monkeypatch.setattr(routes_callrecord, "UPLOAD_DISK_CHECK_EVERY", 100, raising=False)
    client, folder = make(tmp_path, min_free_bytes=1000)
    data = record()
    r = client.post("/api/call-record", content=data if declared else iter([data[:100], data[100:]]), headers=ZIP)
    assert r.status_code == 507, r.text
    assert len(looks) > 1
    assert stored(folder) == []


def many_files(chunks: int) -> bytes:
    """A record of a long call: the event log and one piece of sound after another."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("20260102-030405/events.log", "1\t0\tHEARD\thello\n")
        for i in range(chunks):
            z.writestr(f"20260102-030405/audio/chunk-{i:06d}.wav", b"")
    return out.getvalue()


def test_a_long_calls_record_is_taken(tmp_path):
    client, folder = make(tmp_path)
    r = client.post("/api/call-record", content=many_files(20_000), headers=ZIP)   # 11 hours at a piece every 2 seconds
    assert r.status_code == 200, r.text


def test_a_zip_with_too_many_files_is_refused(tmp_path):
    client, folder = make(tmp_path)
    r = client.post("/api/call-record", content=many_files(50_000), headers=ZIP)
    assert r.status_code == 400, r.text
    assert stored(folder) == []


def test_a_huge_file_list_is_refused_without_being_read(tmp_path, monkeypatch):
    data = many_files(100_000)
    opened = []
    real = zipfile.ZipFile
    monkeypatch.setattr(routes_callrecord.zipfile, "ZipFile", lambda *a, **kw: opened.append(a) or real(*a, **kw))
    client, folder = make(tmp_path)
    r = client.post("/api/call-record", content=data, headers=ZIP)
    assert r.status_code == 400, r.text
    assert opened == []   # opening a zip loads its whole file list into memory
    assert stored(folder) == []


def test_a_partial_file_left_by_a_killed_server_is_removed_at_start(tmp_path):
    client, folder = make(tmp_path)
    folder.mkdir(parents=True)
    old, fresh, kept = folder / ".0123456789abcdef.partial", folder / ".fedcba9876543210.partial", folder / "call-old.zip"
    for p in (old, fresh, kept):
        p.write_bytes(b"x")
    two_days_ago = time.time() - 2 * 86400
    for p in (old, kept):
        os.utime(p, (two_days_ago, two_days_ago))
    with client:   # runs the app's start-up
        pass
    assert stored(folder) == [fresh, kept]


def test_a_client_that_goes_away_is_one_log_line(tmp_path, caplog):
    client, folder = make(tmp_path)
    incoming = iter([{"type": "http.request", "body": b"PK" + bytes(100), "more_body": True}, {"type": "http.disconnect"}])

    async def receive():
        return next(incoming)

    async def send(message):
        pass

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
             "path": "/api/call-record", "raw_path": b"/api/call-record", "query_string": b"", "root_path": "",
             "headers": [(b"host", b"testserver"), (b"content-type", b"application/zip")],
             "client": ("testclient", 50000), "server": ("testserver", 80)}
    with caplog.at_level(logging.INFO, logger="sala_web"):
        asyncio.run(client.app(scope, receive, send))   # raising here is what makes the server print a traceback
    lines = [r.getMessage() for r in caplog.records if r.name == "sala_web"]
    assert lines == ["call record: /api/call-record the client went away before the request was complete"]
    assert stored(folder) == []


@pytest.mark.parametrize("data", [b"", b"not a zip at all", record()[:150], record(events=False)],
                         ids=["empty", "not-a-zip", "cut-off", "no-event-log"])
def test_bad_content_is_refused_and_leaves_nothing(tmp_path, data):
    client, folder = make(tmp_path)
    r = client.post("/api/call-record", content=data, headers=ZIP)
    assert r.status_code == 400, r.text
    assert r.json()["ok"] is False
    assert stored(folder) == []


def test_get_is_not_served(tmp_path):
    client, _ = make(tmp_path)
    assert client.get("/api/call-record").status_code == 405
