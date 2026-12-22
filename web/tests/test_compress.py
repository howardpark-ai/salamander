"""Compression: the static files and the JSON answers go out gzipped, and nothing else is changed or held back."""

import asyncio
import gzip
import json
import re

import pytest
from starlette.testclient import TestClient

from sala_web import app as A
from sala_web import compress
from sala_web.config import Settings

PACKED = {"accept-encoding": "gzip"}
PLAIN = {"accept-encoding": "identity"}
NAMED = re.compile(r'(?:src|href)="(static/[\w./-]+\.(?:js|css))\?v=(\w+)"')


@pytest.fixture
def client(tmp_path):
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    return TestClient(A.create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                                            sala_state_dir=tmp_path / "sala", tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])))


def raw(client, url, headers):
    """The response and its body as sent (httpx would undo the gzip)."""
    with client.stream("GET", url, headers=headers) as r:
        return r, b"".join(r.iter_raw())


def test_every_script_and_sheet_of_the_page_is_sent_compressed(client):
    named = NAMED.findall(client.get("/").text)
    assert len(named) > 10
    plain_bytes = sent_bytes = 0
    for path, v in named:
        r, body = raw(client, f"{path}?v={v}", PACKED)
        file = (A.STATIC / path.removeprefix("static/")).read_bytes()
        if len(file) >= compress.MINIMUM_BYTES:
            assert r.headers["content-encoding"] == "gzip" and "Accept-Encoding" in r.headers["vary"], path
            assert gzip.decompress(body) == file, path
        plain_bytes += len(file)
        sent_bytes += len(body)
    assert sent_bytes < plain_bytes / 2


def test_a_request_that_does_not_take_gzip_gets_the_file_as_it_is(client):
    r, body = raw(client, "static/app.js", PLAIN)
    assert "content-encoding" not in r.headers
    assert body == (A.STATIC / "app.js").read_bytes() and int(r.headers["content-length"]) == len(body)


def test_a_recheck_of_a_compressed_file_is_still_a_304(client):
    r, _ = raw(client, "static/app.js", PACKED)
    again, body = raw(client, "static/app.js", {**PACKED, "if-none-match": r.headers["etag"]})
    assert again.status_code == 304 and body == b""


def test_a_part_of_a_file_is_sent_as_it_is(client):
    r, body = raw(client, "static/app.js", {**PACKED, "range": "bytes=10-1999"})
    assert r.status_code == 206 and "content-encoding" not in r.headers
    assert body == (A.STATIC / "app.js").read_bytes()[10:2000]


def test_the_apps_json_answers_are_compressed(client, monkeypatch):
    monkeypatch.setattr(compress, "MINIMUM_BYTES", 100)   # the bare app's answers are short
    r, body = raw(client, "api/config", PACKED)
    plain, plain_body = raw(client, "api/config", PLAIN)
    assert r.headers["content-encoding"] == "gzip" and "content-encoding" not in plain.headers
    assert int(r.headers["content-length"]) == len(body)
    assert json.loads(gzip.decompress(body)) == json.loads(plain_body)


def sent_by(content_type: str, chunks: list[bytes]):
    """What JsonGzip passes on, step by step, for an app that answers in `chunks`: each message is logged with how far the app was."""
    log: list[tuple[int, dict]] = []
    step = 0

    async def app(scope, receive, send):
        nonlocal step
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", content_type.encode())]})
        for i, chunk in enumerate(chunks):
            step = i + 1
            await send({"type": "http.response.body", "body": chunk, "more_body": i + 1 < len(chunks)})

    async def send(message):
        log.append((step, message))

    asyncio.run(compress.JsonGzip(app)({"type": "http", "headers": [(b"accept-encoding", b"gzip")]}, None, send))
    return log


@pytest.mark.parametrize("content_type", ["text/event-stream; charset=utf-8", "application/vnd.android.package-archive", "application/octet-stream"])
def test_a_stream_or_a_download_leaves_as_the_route_sent_it(content_type):
    chunks = [b"data: " + b"x" * 2000 + b"\n\n", b"data: two\n\n"]
    log = sent_by(content_type, chunks)
    assert [(step, m["type"]) for step, m in log] == [(0, "http.response.start"), (1, "http.response.body"), (2, "http.response.body")]
    assert [m["body"] for _, m in log[1:]] == chunks and log[0][1]["headers"] == [(b"content-type", content_type.encode())]


def test_a_small_or_a_piecewise_json_answer_is_left_as_it_is():
    for chunks in ([b'{"ok": true}'], [b"[" + b"1," * 1000, b"1]"]):
        log = sent_by("application/json", chunks)
        assert [m.get("body") for _, m in log[1:]] == chunks
        assert log[0][1]["headers"] == [(b"content-type", b"application/json")]
