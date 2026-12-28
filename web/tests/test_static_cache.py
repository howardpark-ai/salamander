"""A script or style sheet asked for by the version of what it holds now is kept by the browser without re-checking; everything
else is re-checked on every load.

What a wrong answer costs: a file marked immutable under an address that does not change with it leaves a phone on old code
after a release, for up to a year."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from sala_web import app as A
from sala_web import pageversion as PV
from sala_web.config import Settings

KEPT = "private, max-age=31536000, immutable"
REFERENCE = re.compile(r'(?:src|href)="(static/[^"]+\.(?:js|css)(?:\?[^"]*)?)"')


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
    return TestClient(A.create_app(settings)), static


# what a page loads besides its scripts and sheets: the code face and the icons, by the attribute or url() that names each
PICTURE = re.compile(r'''(?:src="|href="|url\("|content=")(static/(?:fonts|icons)/[^"]+)"''')


def pictures(client: TestClient, page: str) -> set[str]:
    return set(PICTURE.findall(client.get(page).raise_for_status().text))


def named(client: TestClient, page: str) -> dict[str, str]:
    """{file: its address} for every script and style sheet the page names."""
    found = REFERENCE.findall(client.get(page).raise_for_status().text)
    assert found, page
    return {address.split("?")[0]: address for address in found}


def caching(client: TestClient, address: str, **headers: str) -> str:
    return client.get("/" + address, headers=headers).headers["cache-control"]


@pytest.mark.parametrize("page", ["/", "/terminal"])
def test_every_script_and_sheet_a_page_names_is_kept_without_rechecking(site, page):
    client, _ = site
    addresses = named(client, page)
    assert {address: caching(client, address) for address in addresses.values()} == dict.fromkeys(addresses.values(), KEPT)


@pytest.mark.parametrize("page, files", [
    ("/", ["fonts/D2Coding-Regular.woff2", "icons/apple-touch-icon.png", "icons/icon-192.png", "icons/slack-logo.svg"]),
    ("/terminal", ["fonts/D2Coding-Regular.woff2", "icons/icon-192.png"]),
])
def test_the_font_and_icons_a_page_names_are_kept_without_rechecking(site, page, files):
    client, _ = site
    found = pictures(client, page)
    assert {address.split("?")[0] for address in found} == {"static/" + file for file in files}
    assert {address: caching(client, address) for address in found} == dict.fromkeys(found, KEPT)


def test_every_text_face_file_is_named_by_its_own_version():
    folder = A.STATIC / "fonts" / "pretendard"
    named_files = dict(re.findall(r"url\(([\w.]+)\?v=(\w+)\)", (folder / "pretendard.css").read_text()))
    assert set(named_files) == {p.name for p in folder.glob("*.woff2")}
    stale = [name for name, v in named_files.items() if not PV.current(A.STATIC, f"fonts/pretendard/{name}", v)]
    assert not stale, "run tools/vendor_font.py"


def test_a_new_font_gets_a_new_address(site):
    client, static = site
    font = static / "fonts" / "D2Coding-Regular.woff2"
    (before,) = [a for a in pictures(client, "/") if "woff2" in a]
    font.write_bytes(font.read_bytes() + b"a release")
    (after,) = [a for a in pictures(client, "/") if "woff2" in a]
    assert after != before
    assert caching(client, before) == "no-cache" and caching(client, after) == KEPT


def test_a_release_gives_a_new_address_only_to_the_file_it_changed(site):
    client, static = site
    before = named(client, "/")
    (static / "app.js").write_text((static / "app.js").read_text() + "\n// a release\n")
    after = named(client, "/")
    assert [file for file in after if after[file] != before[file]] == ["static/app.js"]
    assert caching(client, before["static/app.js"]) == "no-cache"
    assert caching(client, after["static/app.js"]) == KEPT


def test_the_version_of_the_whole_set_is_kept_too(site):
    """app.js asks by it: every sheet by the styles version when it swaps them, its timing script by the page version."""
    client, _ = site
    config = client.get("/api/config").json()
    assert caching(client, f"static/style.css?v={config['styles']}") == KEPT
    assert caching(client, f"static/timing-debug.js?v={config['version']}") == KEPT
    assert caching(client, f"static/style.css?v={config['version']}") == "no-cache"


def test_anything_else_is_still_checked_on_every_load(site):
    client, _ = site
    version = client.get("/api/config").json()["version"]
    for address in ("static/app.js", "static/app.js?v=", "static/app.js?v=000000000000", "static/icons/icon-192.png",
                    f"static/fonts/D2Coding-Regular.woff2?v={version}", "sw.js", "manifest.webmanifest"):
        assert caching(client, address) == "no-cache", address


def test_a_recheck_of_a_kept_file_still_says_it_is_kept(site):
    client, _ = site
    address = named(client, "/")["static/app.js"]
    etag = client.get("/" + address).headers["etag"]
    r = client.get("/" + address, headers={"If-None-Match": etag})
    assert r.status_code == 304 and r.headers["cache-control"] == KEPT
