"""GET /app-update/latest and /app-update/apk: the sala Android app asks which version is published and downloads it.

Held, against a real app and a real filesystem:
  - the two files are `app-update/latest.json` and `app-update/app.apk` under sala's state directory, read afresh on every request;
  - /latest answers {versionCode, versionName, size, sha256} and nothing else; 404 {"error": "none published"} with no files;
  - /apk answers the bytes as the Android package type, with its length, when the file's SHA-256 is the one latest.json names;
  - a hash or size that does not match, a missing apk, a latest.json that is not one: 503 and no bytes (never half a pair);
  - both routes have the guard of the app's other calls (`owned`: with owners configured, no identity or another one is 403);
  - a name in the query never picks a file.
All addresses are invented (example.test)."""

from __future__ import annotations

import hashlib
import json
import logging
import shutil

import pytest
from starlette.testclient import TestClient

from sala_web.app import create_app
from sala_web.config import Settings

OWNER = "owner@example.test"
HEADER = "X-Test-Identity"
APK = b"PK\x03\x04" + bytes(range(256)) * 40
APK_TYPE = "application/vnd.android.package-archive"


@pytest.fixture(autouse=True)
def no_owner_list(monkeypatch):
    monkeypatch.delenv("SALA_OWNER_EMAILS", raising=False)
    monkeypatch.delenv("SALA_OWNER_IDENTITY_HEADER", raising=False)


@pytest.fixture
def root(tmp_path):
    """A private state directory; removed when the test ends, pass or fail."""
    try:
        yield tmp_path
    finally:
        shutil.rmtree(tmp_path / "sala", ignore_errors=True)


def make(root, **kw):
    kw.setdefault("min_free_bytes", 0)
    settings = Settings(socket=root / "s.sock", state_dir=root / "state", sala_state_dir=root / "sala",
                        claude_dir=root / "claude", tmux_socket_name="salaweb-pytest-none", roles_cmd=["false"],
                        sala_models=root / "none.tsv", admin_key=root / "none-key", **kw)
    return TestClient(create_app(settings)), root / "sala" / "app-update"


def publish(folder, data=APK, **over):
    folder.mkdir(parents=True, exist_ok=True)
    meta = {"versionCode": 42, "versionName": "1.2.3", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    meta.update(over)
    (folder / "app.apk").write_bytes(data)
    (folder / "latest.json").write_text(json.dumps(meta))
    return meta


def test_latest_answers_the_published_version(root):
    client, folder = make(root)
    meta = publish(folder)
    (folder / "latest.json").write_text(json.dumps({**meta, "extra": "not passed on"}))
    r = client.get("/app-update/latest")
    assert r.status_code == 200, r.text
    assert r.json() == meta
    assert r.headers["cache-control"] == "no-store"


def test_apk_answers_the_published_bytes(root):
    client, folder = make(root)
    meta = publish(folder)
    r = client.get("/app-update/apk")
    assert r.status_code == 200, r.text
    assert r.content == APK
    assert r.headers["content-type"] == APK_TYPE
    assert int(r.headers["content-length"]) == meta["size"] == len(APK)


def test_nothing_published_is_a_404(root):
    client, _ = make(root)
    for path in ("/app-update/latest", "/app-update/apk"):
        r = client.get(path)
        assert r.status_code == 404 and r.json() == {"error": "none published"}, path


def test_a_hash_that_does_not_match_is_a_503_and_no_bytes(root, caplog):
    client, folder = make(root)
    publish(folder, sha256="0" * 64)
    with caplog.at_level(logging.INFO, logger="sala_web"):
        r = client.get("/app-update/apk")
    assert r.status_code == 503 and "error" in r.json()
    assert APK[:20] not in r.content
    assert any("/app-update/apk 503" in m for m in caplog.messages)


def test_a_size_that_does_not_match_is_a_503(root):
    client, folder = make(root)
    publish(folder, size=len(APK) + 1)
    assert client.get("/app-update/apk").status_code == 503


def test_a_missing_apk_is_a_503(root):
    client, folder = make(root)
    publish(folder)
    (folder / "app.apk").unlink()
    assert client.get("/app-update/apk").status_code == 503
    assert client.get("/app-update/latest").status_code == 503


@pytest.mark.parametrize("text", ["not json", "[]", "{}", json.dumps({"versionCode": "1", "versionName": "x", "size": 1, "sha256": "a" * 64}),
                                  json.dumps({"versionCode": True, "versionName": "x", "size": 1, "sha256": "a" * 64}),
                                  json.dumps({"versionCode": 1, "versionName": "x", "size": 1, "sha256": "xyz"})])
def test_a_latest_json_that_is_not_one_is_a_503(root, text):
    client, folder = make(root)
    publish(folder)
    (folder / "latest.json").write_text(text)
    assert client.get("/app-update/latest").status_code == 503
    assert client.get("/app-update/apk").status_code == 503


def test_a_new_publication_is_seen_without_a_restart(root):
    client, folder = make(root)
    publish(folder)
    assert client.get("/app-update/latest").json()["versionCode"] == 42
    newer = APK + b"newer"
    publish(folder, newer, versionCode=43)
    assert client.get("/app-update/latest").json()["versionCode"] == 43
    assert client.get("/app-update/apk").content == newer


def test_a_name_in_the_request_picks_no_file(root):
    client, folder = make(root)
    publish(folder)
    (root / "sala" / "secret.txt").write_text("secret")
    r = client.get("/app-update/apk?name=../secret.txt&file=../secret.txt")
    assert r.content == APK
    assert client.get("/app-update/apk/../secret.txt").status_code in (404, 405)


@pytest.mark.parametrize("path", ["/app-update/latest", "/app-update/apk"])
@pytest.mark.parametrize("identity", [None, "someone-else@example.test"])
def test_a_request_that_is_not_the_owners_is_refused(root, monkeypatch, path, identity):
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    client, folder = make(root)
    publish(folder)
    r = client.get(path, headers={HEADER: identity} if identity else {})
    assert r.status_code == 403 and r.text == "owner only"


@pytest.mark.parametrize("path", ["/app-update/latest", "/app-update/apk"])
def test_the_owner_is_accepted_when_owners_are_configured(root, monkeypatch, path):
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    client, folder = make(root)
    publish(folder)
    assert client.get(path, headers={HEADER: OWNER}).status_code == 200


def test_only_a_get_is_answered(root):
    client, folder = make(root)
    publish(folder)
    assert client.post("/app-update/apk").status_code == 405
    assert client.put("/app-update/latest").status_code == 405


def get_apk(client, range_header=None, **headers):
    if range_header is not None:
        headers["Range"] = range_header
    return client.get("/app-update/apk", headers=headers)


def test_a_full_reply_offers_ranges(root):
    client, folder = make(root)
    publish(folder)
    r = get_apk(client)
    assert r.status_code == 200 and r.content == APK
    assert r.headers["accept-ranges"] == "bytes"


def test_an_open_ended_range_is_a_206_with_the_rest(root):
    client, folder = make(root)
    publish(folder)
    r = get_apk(client, "bytes=10-")
    assert r.status_code == 206, r.text
    assert r.content == APK[10:]
    assert r.headers["content-range"] == f"bytes 10-{len(APK) - 1}/{len(APK)}"
    assert int(r.headers["content-length"]) == len(APK) - 10
    assert r.headers["accept-ranges"] == "bytes"
    assert r.headers["content-type"] == APK_TYPE


def test_a_closed_range_is_that_slice(root):
    client, folder = make(root)
    publish(folder)
    r = get_apk(client, "bytes=4-19")
    assert r.status_code == 206 and r.content == APK[4:20]
    assert r.headers["content-range"] == f"bytes 4-19/{len(APK)}" and r.headers["content-length"] == "16"


def test_a_range_past_the_end_is_cut_to_the_end(root):
    client, folder = make(root)
    publish(folder)
    r = get_apk(client, f"bytes=100-{len(APK) + 500}")
    assert r.status_code == 206 and r.content == APK[100:]
    assert r.headers["content-range"] == f"bytes 100-{len(APK) - 1}/{len(APK)}"


def test_a_suffix_range_is_the_last_bytes(root):
    client, folder = make(root)
    publish(folder)
    r = get_apk(client, "bytes=-5")
    assert r.status_code == 206 and r.content == APK[-5:]
    assert r.headers["content-range"] == f"bytes {len(APK) - 5}-{len(APK) - 1}/{len(APK)}"
    assert r.headers["content-length"] == "5"


def test_a_suffix_longer_than_the_file_is_the_whole_file_as_a_206(root):
    client, folder = make(root)
    publish(folder)
    r = get_apk(client, f"bytes=-{len(APK) + 9}")
    assert r.status_code == 206 and r.content == APK
    assert r.headers["content-range"] == f"bytes 0-{len(APK) - 1}/{len(APK)}"


@pytest.mark.parametrize("spec", ["bytes={n}-", "bytes={n}-{m}", "bytes=-0"])
def test_an_unsatisfiable_range_is_a_416(root, spec):
    client, folder = make(root)
    publish(folder)
    r = get_apk(client, spec.format(n=len(APK), m=len(APK) + 5))
    assert r.status_code == 416
    assert r.headers["content-range"] == f"bytes */{len(APK)}"
    assert APK[:20] not in r.content


@pytest.mark.parametrize("spec", ["bytes=abc", "bytes=5", "bytes=-", "items=0-4", "bytes=9-3", "bytes=0-4,8-9", "bytes=--5", ""])
def test_a_malformed_range_is_ignored(root, spec):
    client, folder = make(root)
    publish(folder)
    r = get_apk(client, spec)
    assert r.status_code == 200 and r.content == APK
    assert "content-range" not in r.headers


@pytest.mark.parametrize("spec", ["bytes={d}-", "bytes=-{d}", "bytes=0-{d}", "bytes={e}-", "bytes=0-{e}"])
def test_a_long_number_in_a_range_is_ignored(root, spec):
    client, folder = make(root)
    publish(folder)
    r = get_apk(client, spec.format(d="9" * 5000, e="9" * 19))
    assert r.status_code == 200 and r.content == APK
    assert "content-range" not in r.headers


def test_ranges_on_the_app_door_need_no_sign_in_and_elsewhere_stay_refused(root, monkeypatch):
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    client, folder = make(root)
    publish(folder)
    r = get_apk(client, "bytes=-5", **{"X-Sala-Door": "app"})
    assert r.status_code == 206 and r.content == APK[-5:]
    assert get_apk(client, "bytes=-5").status_code == 403
