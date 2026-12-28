"""The display name of a signed-in account (apphelpers.py clean_name / display_name, GET /api/account "name", PUT /api/account/name, state_dir/prefs.json displayNames).

The sidebar header shows the signed-in account's display name. sala-web knows the address (the sign-in proxy's answer for the request's own cookie, account.py) and
keeps a machine-wide prefs file that is not per user, so the name is saved per address inside it, set only by this route and by no other: not by PUT /api/prefs, not
by a field of the body that names an address. Unset, the part of the address before the @ shows. The source here is test_account.py's fake proxy; every address is
a@example.com or like it.

What a wrong answer costs: one user setting another's name, a name that reaches every browser through GET /api/prefs, a name that breaks the header (a newline, a
page-long text), a hand-edited prefs file that loses the other settings, a prefs write by PUT /api/prefs that drops the names, a name set by a request that is
not signed in.

Not covered: the header and the inline edit drawn (test_v3_sidebar_one_spot_ui.py)."""

from __future__ import annotations

import json
import logging

import pytest

from sala_web import account as ACC
from sala_web.appconst import NAME_MAX
from sala_web.apphelpers import clean_name, display_name
from test_account import COOKIE_B, client, cookie, source  # noqa: F401  (the fake proxy and the app on it)


@pytest.fixture
def on(source, monkeypatch):  # noqa: F811
    monkeypatch.setenv(ACC.SOURCE_ENV, source.sock)


def prefs_file(client):
    return json.loads((client.app.state.settings.state_dir / "prefs.json").read_text())


def name_of(client, c=None):
    return client.get("/api/account", headers={"cookie": c or cookie()}).json().get("name")


def test_unset_the_name_is_the_part_of_the_address_before_the_at_sign(client, on):
    assert name_of(client) == "a" and name_of(client, cookie(COOKIE_B)) == "b"
    assert display_name({}, "first.last@example.com") == "first.last"
    assert display_name({"displayNames": {"x@example.com": ""}}, "x@example.com") == "x", "an empty saved name is no name"


def test_without_an_address_the_answer_has_no_name(client, source):  # noqa: F811
    assert "name" not in client.get("/api/account").json(), "no source"
    source.mode = "500"
    assert "name" not in client.get("/api/account", headers={"cookie": cookie()}).json()


def test_a_saved_name_is_the_one_of_its_address_alone_and_is_kept_in_the_prefs_file(client, on):
    r = client.put("/api/account/name", json={"name": "  HP  "}, headers={"cookie": cookie()})
    assert r.status_code == 200 and r.json() == {"ok": True, "name": "HP"}
    assert name_of(client) == "HP" and name_of(client, cookie(COOKIE_B)) == "b", "each address has its own"
    assert prefs_file(client)["displayNames"] == {"a@example.com": "HP"}
    assert r.headers["cache-control"] == "no-store"


def test_the_address_is_the_one_of_the_requests_own_cookie_never_one_named_in_the_body(client, on):
    for body in ({"name": "X", "email": "b@example.com"}, {"name": "X", "address": "b@example.com"}, {"email": "b@example.com"}):
        assert client.put("/api/account/name", json=body, headers={"cookie": cookie()}).status_code == 400, body
    client.put("/api/account/name", json={"name": "Bee"}, headers={"cookie": cookie(COOKIE_B)})
    assert name_of(client) == "a" and name_of(client, cookie(COOKIE_B)) == "Bee"


def test_an_empty_name_takes_the_saved_one_away(client, on):
    client.put("/api/account/name", json={"name": "HP"}, headers={"cookie": cookie()})
    r = client.put("/api/account/name", json={"name": "   "}, headers={"cookie": cookie()})
    assert r.json() == {"ok": True, "name": "a"} and name_of(client) == "a"
    assert prefs_file(client)["displayNames"] == {}


@pytest.mark.parametrize("bad", ["x" * (NAME_MAX + 1), "two\nlines", "tab\there", "bell\x07", "line\u2028sep", 5, None, ["HP"], {"a": 1}])
def test_a_name_that_is_not_one_short_line_of_text_is_refused_and_nothing_is_written(client, on, bad):
    r = client.put("/api/account/name", json={"name": bad}, headers={"cookie": cookie()})
    assert r.status_code == 400, r.text
    assert name_of(client) == "a"
    assert not (client.app.state.settings.state_dir / "prefs.json").exists()


def test_the_longest_name_and_a_korean_one_are_kept(client, on):
    assert client.put("/api/account/name", json={"name": chr(0xD64D) * NAME_MAX}, headers={"cookie": cookie()}).status_code == 200
    assert name_of(client) == chr(0xD64D) * NAME_MAX


def test_a_request_that_is_not_signed_in_sets_nothing(client, on, source, caplog):  # noqa: F811
    caplog.set_level(logging.INFO, logger="sala_web.refusals")
    assert client.put("/api/account/name", json={"name": "HP"}).status_code == 403
    said = [r.getMessage().partition(" time=")[0] for r in caplog.records if r.name == "sala_web.refusals"]
    assert said == ["sign-in refused: reason=no_identity route=/api/account/name"]
    assert client.put("/api/account/name", json={"name": "HP"}, headers={"cookie": "__Host-sala_signin=forged"}).status_code == 403
    assert not (client.app.state.settings.state_dir / "prefs.json").exists()


def test_with_no_account_source_nobody_can_set_a_name(client, source, monkeypatch):  # noqa: F811
    monkeypatch.delenv(ACC.SOURCE_ENV, raising=False)
    assert client.put("/api/account/name", json={"name": "HP"}, headers={"cookie": cookie()}).status_code == 403


def test_the_route_takes_json_from_its_own_site_only_and_is_a_put_only(client, on):
    h = {"cookie": cookie()}
    assert client.put("/api/account/name", content='{"name": "HP"}', headers={**h, "content-type": "text/plain"}).status_code == 415
    assert client.put("/api/account/name", content="not json", headers={**h, "content-type": "application/json"}).status_code == 400
    assert client.put("/api/account/name", json={"name": "HP"}, headers={**h, "origin": "https://evil.example"}).status_code == 403
    assert client.put("/api/account/name", content=b"x" * 5000, headers={**h, "content-type": "application/json"}).status_code == 413
    assert client.get("/api/account/name").status_code == 405 and client.post("/api/account/name").status_code == 405
    assert name_of(client) == "a"


def test_the_prefs_route_neither_sets_nor_gives_the_names(client, on):
    client.put("/api/account/name", json={"name": "HP"}, headers={"cookie": cookie()})
    r = client.put("/api/prefs", json={"displayNames": {"a@example.com": "Evil", "b@example.com": "Evil"}})
    assert r.status_code == 400 and "api/account/name" in r.text
    assert name_of(client) == "HP" and name_of(client, cookie(COOKIE_B)) == "b"
    assert "displayNames" not in client.get("/api/prefs").json(), "another browser does not read the names of the others"
    r = client.put("/api/prefs", json={"showAll": True})
    assert r.status_code == 200 and "displayNames" not in r.json()
    assert name_of(client) == "HP", "a prefs write keeps the names"
    assert prefs_file(client)["showAll"] is True and prefs_file(client)["displayNames"] == {"a@example.com": "HP"}


def test_a_name_saved_with_another_case_of_the_address_is_the_same_name(client, on):
    client.put("/api/account/name", json={"name": "HP"}, headers={"cookie": cookie()})
    path = client.app.state.settings.state_dir / "prefs.json"
    saved = json.loads(path.read_text())
    saved["displayNames"] = {"A@Example.com": "Upper"}
    path.write_text(json.dumps(saved))
    assert name_of(client) == "Upper"


def test_a_hand_edited_prefs_file_loses_no_other_setting(client, on):
    path = client.app.state.settings.state_dir / "prefs.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"showAll": True, "displayNames": {"a@example.com": "HP", "b@example.com": "x\ny", "c@example.com": 5, "": "nobody"}}))
    assert name_of(client) == "HP" and name_of(client, cookie(COOKIE_B)) == "b", "a bad entry is dropped, the good one stays"
    assert client.get("/api/prefs").json()["showAll"] is True
    path.write_text(json.dumps({"showAll": True, "displayNames": ["not", "a", "map"]}))
    assert name_of(client) == "a" and client.get("/api/prefs").json()["showAll"] is True


def test_clean_name():
    assert clean_name("  HP ") == "HP" and clean_name("") == "" and clean_name("   ") == ""
    assert clean_name("x" * NAME_MAX) == "x" * NAME_MAX and clean_name("x" * (NAME_MAX + 1)) is None
    assert clean_name("a\nb") is None and clean_name(1) is None and clean_name(None) is None
