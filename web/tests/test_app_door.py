"""The app-only door (door.py): the two app-update GET routes answer with no sign-in when the proxy marked the request `X-Sala-Door: app`, and only then.

Held, against a real app and a real filesystem:
  - is_app_door is true only for the header value exactly `app` (the name is case-insensitive); `App`, `APP`, ` app`, `app `, `app,x`, an empty value, a
    repeated header and no header are the normal door;
  - app door and no owner: 200 on GET /app-update/latest and /app-update/apk, with the same bytes the owner gets;
  - normal door and no owner (owners configured): 403 "owner only", unchanged; a wrong header value is 403 too;
  - another method on those paths is refused (405 with the header, 403 without), and nothing is stored or changed;
  - every other route under the app door with no owner is unchanged (owner-only routes stay 403);
  - the sign-in guard (SALA_REQUIRE_SIGNIN on): the two GET paths pass it only with the app-door header, any other request to them gets the guard's 401, and
    the header opens nothing else.
All addresses are invented (example.test)."""

from __future__ import annotations

import hashlib
import json
import shutil

import pytest
from starlette.datastructures import Headers
from starlette.testclient import TestClient

from sala_web import signin_guard as SG
from sala_web.app import create_app
from sala_web.config import Settings
from sala_web.door import is_app_door

OWNER = "owner@example.test"
IDENT = "X-Test-Identity"
APK = b"PK\x03\x04" + bytes(range(256)) * 40
PATHS = ["/app-update/latest", "/app-update/apk"]
DOOR = {"X-Sala-Door": "app"}


@pytest.fixture(autouse=True)
def owners(monkeypatch):
    """Owners are configured, so a request with no identity is not the owner's."""
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", IDENT)
    monkeypatch.delenv("SALA_REQUIRE_SIGNIN", raising=False)
    monkeypatch.delenv("SALA_ACCOUNT_SOURCE", raising=False)
    monkeypatch.setenv("SALA_CONFIG", "/nonexistent/sala-config")


@pytest.fixture
def root(tmp_path):
    try:
        yield tmp_path
    finally:
        shutil.rmtree(tmp_path / "sala", ignore_errors=True)


@pytest.fixture
def client(root):
    settings = Settings(socket=root / "s.sock", state_dir=root / "state", sala_state_dir=root / "sala", claude_dir=root / "claude",
                        tmux_socket_name="salaweb-pytest-none", roles_cmd=["false"], sala_models=root / "none.tsv", admin_key=root / "none-key",
                        min_free_bytes=0)
    folder = root / "sala" / "app-update"
    folder.mkdir(parents=True)
    (folder / "app.apk").write_bytes(APK)
    (folder / "latest.json").write_text(json.dumps({"versionCode": 7, "versionName": "1.0.7", "size": len(APK), "sha256": hashlib.sha256(APK).hexdigest()}))
    return TestClient(create_app(settings), follow_redirects=False)


@pytest.mark.parametrize("name", ["x-sala-door", "X-Sala-Door", "X-SALA-DOOR"])
def test_the_header_name_is_case_insensitive(name):
    assert is_app_door(Headers({name: "app"}))
    assert is_app_door({"x-sala-door": "app"})


@pytest.mark.parametrize("value", ["App", "APP", " app", "app ", "app,x", "app, app", "", "apps", "ap", "1", "true", "app\t"])
def test_only_the_exact_value_app_is_the_app_door(value):
    assert not is_app_door(Headers(raw=[(b"x-sala-door", value.encode())]))
    assert not is_app_door({"x-sala-door": value})


def test_no_header_and_a_repeated_header_are_the_normal_door():
    assert not is_app_door(Headers(raw=[]))
    assert not is_app_door({})
    assert not is_app_door(Headers(raw=[(b"x-sala-door", b"app"), (b"x-sala-door", b"app")]))
    assert not is_app_door(Headers(raw=[(b"x-sala-door", b"app"), (b"x-sala-door", b"other")]))


@pytest.mark.parametrize("path", PATHS)
def test_the_app_door_is_answered_with_no_owner(client, path):
    r = client.get(path, headers=DOOR)
    assert r.status_code == 200, r.text
    if path.endswith("apk"):
        assert r.content == APK
    else:
        assert r.json()["versionCode"] == 7


@pytest.mark.parametrize("path", PATHS)
def test_the_app_door_gives_the_owner_the_same_answer(client, path):
    assert client.get(path, headers=DOOR).content == client.get(path, headers={IDENT: OWNER}).content


@pytest.mark.parametrize("path", PATHS)
def test_the_normal_door_with_no_owner_is_403_as_before(client, path):
    r = client.get(path)
    assert r.status_code == 403 and r.text == "owner only"
    r = client.get(path, headers={IDENT: "guest@example.test"})
    assert r.status_code == 403 and r.text == "owner only"


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("value", ["App", "APP", "app ", " app", "app,x", ""])
def test_a_header_value_that_is_not_exactly_app_is_403(client, path, value):
    r = client.get(path, headers={"X-Sala-Door": value})
    assert r.status_code == 403 and r.text == "owner only", value


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH"])
@pytest.mark.parametrize("headers", [{}, DOOR])
def test_another_method_is_refused_as_before(client, path, method, headers):
    r = client.request(method, path, headers=headers)
    assert r.status_code == (405 if headers else 403), (method, headers)   # off the app door a request that is not the owner's stops at the owner check


@pytest.mark.parametrize("path", PATHS)
def test_a_missing_publication_under_the_app_door_is_still_an_honest_404(client, root, path):
    (root / "sala" / "app-update" / "latest.json").unlink()
    assert client.get(path, headers=DOOR).status_code == 404


@pytest.mark.parametrize("method,path", [("GET", "/api/schedules"), ("GET", "/api/machines"), ("GET", "/api/usage"), ("GET", "/api/push/key")])
def test_every_other_owner_route_is_unchanged_under_the_app_door(client, method, path):
    plain = client.request(method, path)
    door = client.request(method, path, headers=DOOR)
    assert plain.status_code == 403 and door.status_code == 403
    assert door.text == plain.text == "owner only"


def test_a_neighbouring_path_is_not_opened(client):
    for path in ("/app-update/latest/", "/app-update/other", "/app-update", "/app-update/apk/x"):
        assert client.get(path, headers=DOOR).status_code in (307, 404, 403), path


# the sign-in guard


@pytest.fixture
def guarded(client, monkeypatch):
    monkeypatch.setenv("SALA_REQUIRE_SIGNIN", "1")
    return client


def refused(r) -> bool:
    return r.status_code == 401 and r.text == "signed out: open the board in the browser to sign in again"


@pytest.mark.parametrize("path", PATHS)
def test_the_guard_passes_the_two_paths_with_the_app_door_header_and_no_identity(guarded, path):
    r = guarded.get(path, headers=DOOR)
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("headers", [{}, {"X-Sala-Door": "App"}, {"X-Sala-Door": "app,x"}, {"X-Sala-Door": ""}])
def test_the_guard_turns_the_two_paths_away_on_any_other_door(guarded, path, headers):
    assert refused(guarded.get(path, headers=headers))


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "HEAD"])
def test_the_guard_does_not_pass_another_method_of_those_paths(guarded, path, method):
    r = guarded.request(method, path, headers=DOOR)
    assert r.status_code == 401


@pytest.mark.parametrize("method,path", [("GET", "/api/prefs"), ("GET", "/api/schedules"), ("GET", "/api/sessions"), ("POST", "/api/spawn"),
                                         ("GET", "/"), ("GET", "/app-update/latest/")])
def test_the_guard_still_turns_everything_else_away_under_the_app_door(guarded, method, path):
    assert guarded.request(method, path, headers=DOOR).status_code == 401, path


def test_the_shared_allow_list_is_not_widened():
    assert not SG.is_allowed("GET", "/app-update/latest")
    assert not SG.is_allowed("GET", "/app-update/apk")
    assert "/app-update/latest" not in SG.ALLOWED and "/app-update/apk" not in SG.ALLOWED
    assert SG.is_allowed_at_door("GET", "/app-update/apk", {"x-sala-door": "app"})
    assert not SG.is_allowed_at_door("GET", "/app-update/apk", {})
    assert not SG.is_allowed_at_door("GET", "/api/prefs", {"x-sala-door": "app"})


# the key door: the board's proxy marks `X-Sala-Door: key` and sends its key; the two paths then answer with no identity


KEY = "fake-key-for-tests-0003"
KEY_HEADER = "X-Stackshot-Proxy-Key"
KEY_DOOR = {"X-Sala-Door": "key"}
RIGHT = {**KEY_DOOR, KEY_HEADER: KEY}


@pytest.fixture
def keyed(client, tmp_path, monkeypatch):
    for k in ("SALA_TRUSTED_PROXY_KEY_HEADER",):
        monkeypatch.delenv(k, raising=False)
    keyfile = tmp_path / "proxy-key"
    keyfile.write_text(KEY + "\n")
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(keyfile))
    return client


def bare_401(r) -> bool:
    return r.status_code == 401 and r.content == b"" and "location" not in r.headers


@pytest.mark.parametrize("path", PATHS)
def test_the_key_door_with_the_right_key_is_answered_with_no_identity(keyed, path):
    assert keyed.get(path, headers=RIGHT).status_code == 200


def test_the_key_door_serves_a_range_of_the_package(keyed):
    r = keyed.get("/app-update/apk", headers={**RIGHT, "Range": "bytes=4-19"})
    assert r.status_code == 206 and r.content == APK[4:20]
    assert r.headers["content-range"] == f"bytes 4-19/{len(APK)}"


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("headers", [KEY_DOOR, {**KEY_DOOR, KEY_HEADER: "wrong-key"}])
def test_the_key_door_without_the_right_key_is_a_bare_401(keyed, path, headers):
    assert bare_401(keyed.get(path, headers=headers))


@pytest.mark.parametrize("path", PATHS)
def test_the_right_key_without_the_key_door_is_not_the_owner(keyed, path):
    r = keyed.get(path, headers={KEY_HEADER: KEY})
    assert r.status_code == 403 and r.text == "owner only"


@pytest.mark.parametrize("path", ["/api/prefs", "/app-signin/start"])
def test_other_paths_on_the_key_door_answer_as_without_the_door_header(keyed, path):
    plain = keyed.get(path, headers={KEY_HEADER: KEY})
    on_key_door = keyed.get(path, headers=RIGHT)
    assert (on_key_door.status_code, on_key_door.content) == (plain.status_code, plain.content)


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE"])
def test_the_key_door_does_not_answer_another_method(keyed, path, method):
    assert keyed.request(method, path, headers=RIGHT).status_code == 405


@pytest.mark.parametrize("path", PATHS)
def test_the_guard_passes_the_two_paths_on_the_key_door_with_the_right_key(guarded, tmp_path, monkeypatch, path):
    keyfile = tmp_path / "proxy-key"
    keyfile.write_text(KEY + "\n")
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(keyfile))
    assert guarded.get(path, headers=RIGHT).status_code == 200
    assert bare_401(guarded.get(path, headers=KEY_DOOR))


@pytest.mark.parametrize("method,path", [("GET", "/api/prefs"), ("GET", "/"), ("POST", "/app-update/apk"), ("GET", "/app-update/latest/")])
def test_the_guard_still_turns_everything_else_away_on_the_key_door_with_the_right_key(guarded, tmp_path, monkeypatch, method, path):
    keyfile = tmp_path / "proxy-key"
    keyfile.write_text(KEY + "\n")
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(keyfile))
    assert guarded.request(method, path, headers=RIGHT).status_code == 401, path


def test_the_shared_allow_list_is_not_widened_by_the_key_door():
    assert not SG.is_allowed_at_door("GET", "/app-update/apk", {"x-sala-door": "key"})
