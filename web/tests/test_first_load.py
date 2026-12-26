"""What keeps the Overview's and the Jobs page's first visit short: scripts and sheets served minified, the composer and the markdown libraries named for after
the first drawing, and the server's newest overview given at once to the page's first ask, with the time it was read."""

from __future__ import annotations

import re
import shutil
import time

import brotli
import pytest
from starlette.testclient import TestClient

from sala_web import app as A
from sala_web import minify, routes_reads
from sala_web.config import Settings

KEPT = "private, max-age=31536000, immutable"
REFERENCE = re.compile(r'(?:src|href)="(static/[^"]+\.(?:js|css)\?[^"]*)"')
LATE = re.compile(r'<script type="text/late" data-src="static/([^"?]+)')
LIBRARIES = {"vendor/marked.min.js", "vendor/marked-cjk-friendly.js", "vendor/purify.min.js", "vendor/cm6-composer.min.js"}


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The app serving a copy of the real static/ folder, so a test can change a file the way a release does."""
    static = tmp_path / "static"
    shutil.copytree(A.STATIC, static)
    monkeypatch.setattr(A, "STATIC", static)
    (tmp_path / "claude" / "sessions").mkdir(parents=True)
    (tmp_path / "claude" / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=tmp_path / "claude",
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    with TestClient(A.create_app(settings)) as client:
        yield client, static


def address(client: TestClient, name: str) -> str:
    """The address the main page asks `name` by (with the version of what it holds)."""
    found = {a.split("?")[0]: a for a in REFERENCE.findall(client.get("/").raise_for_status().text)}
    return "/" + found["static/" + name]


@pytest.mark.parametrize("name", ["app.js", "sessions.js", "style.css"])
def test_a_script_or_sheet_a_page_asks_for_is_served_minified_and_revalidates(site, name):
    client, static = site
    source = (static / name).read_bytes()
    where = address(client, name)
    got = client.get(where, headers={"Accept-Encoding": "gzip"})
    assert got.status_code == 200 and got.headers["cache-control"] == KEPT
    assert got.headers["content-encoding"] == "gzip" and "Accept-Encoding" in got.headers["vary"]
    assert len(got.content) < 0.8 * len(source)
    br = client.get(where, headers={"Accept-Encoding": "gzip, br"})
    assert br.headers["content-encoding"] == "br" and br.content == got.content
    assert int(br.headers["content-length"]) < int(got.headers.get("content-length", len(source)))
    again = client.get(where, headers={"Accept-Encoding": "gzip", "If-None-Match": got.headers["etag"]})
    assert again.status_code == 304
    assert client.get("/static/" + name).content == source   # any other address answers the file as it is


def test_a_file_brotli_cannot_compress_is_served_minified_in_gzip(site, monkeypatch):
    client, static = site

    def fail(_body):
        raise brotli.error("demo")

    monkeypatch.setattr(minify.brotli, "compress", fail)
    monkeypatch.setattr(minify, "MINIFIED", minify.Minified())   # nothing kept from another test
    got = client.get(address(client, "app.js"), headers={"Accept-Encoding": "gzip, br"})
    assert got.status_code == 200 and got.headers["content-encoding"] == "gzip"
    assert len(got.content) < 0.8 * len((static / "app.js").read_bytes())


def test_a_vendor_file_is_served_as_it_is(site):
    client, static = site
    name = "vendor/marked.min.js"
    assert client.get(address(client, name)).content == (static / name).read_bytes()


def test_a_changed_file_is_minified_again(site):
    client, static = site
    before = address(client, "address.js")
    client.get(before).raise_for_status()
    with (static / "address.js").open("a") as f:
        f.write('\nwindow.demoAfterRelease = "demo-after";   // a comment that goes\n')
    after = address(client, "address.js")
    assert after != before
    body = client.get(after).text
    assert "demo-after" in body and "a comment that goes" not in body


@pytest.mark.parametrize("page, lang, late", [
    ("/overview", "en", LIBRARIES | {"i18n-ko.js"}),
    ("/jobs", "en", LIBRARIES | {"i18n-ko.js"}),
    ("/overview", "ko", LIBRARIES | {"i18n-en.js"}),
    ("/jobs", "ko", LIBRARIES | {"i18n-en.js"}),
    ("/", "en", set()),
])
def test_the_overview_and_jobs_pages_name_what_comes_after_their_first_drawing(site, page, lang, late):
    client, _ = site
    client.put("/api/prefs", json={"lang": lang}).raise_for_status()
    html = client.get(page).raise_for_status().text
    assert set(LATE.findall(html)) == late
    for name in late:
        assert f'<script src="static/{name}' not in html and f'<script src="../static/{name}' not in html
    assert not re.search(r'<script src="[^"]*" data-late', html)   # the mark is the server's: no served tag keeps it


def test_the_first_ask_of_the_overview_takes_the_newest_answer_and_says_when_it_was_read(site, monkeypatch):
    client, _ = site
    fresh = client.get("/api/overview").raise_for_status().json()
    assert "asOf" not in fresh
    kept = client.get("/api/overview?cached=1").raise_for_status().json()
    assert kept["stale"] is False and kept["sessions"] == fresh["sessions"]
    assert client.get("/api/overview?cached=1").json()["asOf"] == kept["asOf"]   # nothing was read for either
    monkeypatch.setattr(routes_reads, "OVERVIEW_STALE_S", 0.0)
    time.sleep(0.01)   # asOf counts milliseconds
    assert client.get("/api/overview?cached=1").json()["stale"] is True
    assert "asOf" not in client.get("/api/overview").json()
    assert client.get("/api/overview?cached=1").json()["asOf"] > kept["asOf"]   # the newest read is what is kept
