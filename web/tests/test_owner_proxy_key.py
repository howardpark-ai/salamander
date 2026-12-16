"""The trusted-proxy key (owner.py): a proxy on another box sends the owner's address and a shared secret; the address counts only with the secret.

  - SALA_TRUSTED_PROXY_KEY_FILE unset: nothing changes (the identity header is read as before, no key is asked for);
  - set, key header right (constant-time compare): the identity header answers as before;
  - set, key header wrong or missing while the identity header or a key header is sent: the identity is ignored and the request is not the owner's,
    even with SALA_OWNER_EMAILS unset;
  - set, a request with neither header (the existing sign-in doors: their cookie) is judged as before;
  - the key file is re-read when its mtime changes (a rotation needs no restart); an empty or missing file lets no request pass, and the log line
    never holds the secret.
All values are invented."""

from __future__ import annotations

import logging
import os

import pytest
from starlette.requests import Request

from sala_web import owner as OW

OWNER = "owner@example.test"
OTHER = "trial@example.test"
IDENT = "X-Forwarded-User"
KEY = "fake-key-for-tests-0001"


class NoAccount:
    def __init__(self, email=None):
        self.email = email

    def email_of(self, cookie):
        return self.email


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in ("SALA_OWNER_EMAILS", "SALA_TRUSTED_PROXY_KEY_FILE", "SALA_TRUSTED_PROXY_KEY_HEADER"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", IDENT)
    OW._key_cache.clear()
    OW._key_warned.clear()
    keyfile = tmp_path / "proxy-key"
    keyfile.write_text(KEY + "\n")
    return {"mp": monkeypatch, "key": keyfile}


def req(**headers):
    raw = [(k.lower().encode(), v.encode("latin-1")) for k, v in headers.items()]
    return Request({"type": "http", "method": "GET", "path": "/", "headers": raw})


def hdr(email=None, key=None, name="X-Stackshot-Proxy-Key"):
    h = {}
    if email:
        h[IDENT] = email
    if key is not None:
        h[name] = key
    return h


def on(env):
    env["mp"].setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(env["key"]))


def with_list(env):
    env["mp"].setenv("SALA_OWNER_EMAILS", OWNER)


def test_setting_unset_changes_nothing(env):
    o = OW.Owner(NoAccount(), None)
    assert o.is_owner(req())
    assert o.is_owner(req(**hdr(OTHER, "whatever")))
    with_list(env)
    assert o.is_owner(req(**hdr(OWNER)))
    assert not o.is_owner(req(**hdr(OTHER)))
    assert not o.is_owner(req())


def test_right_key_trusts_the_identity_header(env):
    on(env)
    with_list(env)
    o = OW.Owner(NoAccount(), None)
    assert o.email_of(req(**hdr(OWNER, KEY))) == OWNER
    assert o.is_owner(req(**hdr(OWNER, KEY)))
    assert not o.is_owner(req(**hdr(OTHER, KEY)))


def test_wrong_or_missing_key_ignores_the_identity_and_is_not_the_owner(env):
    on(env)
    with_list(env)
    o = OW.Owner(NoAccount(), None)
    for h in (hdr(OWNER, "wrong"), hdr(OWNER), hdr(None, "wrong"), hdr(OWNER, "")):
        assert o.email_of(req(**h)) is None
        assert not o.is_owner(req(**h))


def test_with_no_list_a_bad_key_is_still_not_the_owner(env):
    on(env)
    o = OW.Owner(NoAccount(), None)
    assert o.is_owner(req(**hdr(OWNER, KEY)))
    assert not o.is_owner(req(**hdr(OWNER, "wrong")))
    assert not o.is_owner(req(**hdr(OWNER)))
    assert not o.is_owner(req(**hdr(None, "wrong")))


def test_a_request_with_neither_header_is_judged_as_before(env):
    on(env)
    assert OW.Owner(NoAccount(), None).is_owner(req())
    with_list(env)
    assert not OW.Owner(NoAccount(), None).is_owner(req())
    assert OW.Owner(NoAccount(OWNER), None).is_owner(req(cookie="x=1"))


def test_a_custom_key_header_name(env):
    on(env)
    env["mp"].setenv("SALA_TRUSTED_PROXY_KEY_HEADER", "X-Other-Key")
    with_list(env)
    o = OW.Owner(NoAccount(), None)
    assert o.is_owner(req(**hdr(OWNER, KEY, "X-Other-Key")))
    assert not o.is_owner(req(**hdr(OWNER, KEY)))


def test_rotation_by_rewriting_the_file_needs_no_restart(env):
    on(env)
    with_list(env)
    o = OW.Owner(NoAccount(), None)
    assert o.is_owner(req(**hdr(OWNER, KEY)))
    env["key"].write_text("rotated-fake-key-0002\n")
    st = env["key"].stat()
    os.utime(env["key"], ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    assert not o.is_owner(req(**hdr(OWNER, KEY)))
    assert o.is_owner(req(**hdr(OWNER, "rotated-fake-key-0002")))


def test_missing_or_empty_key_file_fails_closed_and_logs_without_the_secret(env, caplog):
    on(env)
    with_list(env)
    o = OW.Owner(NoAccount(), None)
    env["key"].write_text("")
    with caplog.at_level(logging.WARNING, logger="sala_web.owner"):
        assert not o.is_owner(req(**hdr(OWNER, "")))
        assert not o.is_owner(req(**hdr(OWNER, KEY)))
        env["key"].unlink()
        assert not o.is_owner(req(**hdr(OWNER, KEY)))
        assert not o.is_owner(req(**hdr(OWNER, KEY)))
    lines = [r.getMessage() for r in caplog.records]
    assert 1 <= len(lines) <= 2 and all(KEY not in m for m in lines)
    assert o.is_owner(req(**hdr(OWNER, KEY))) is False
    env["key"].write_text(KEY)
    assert o.is_owner(req(**hdr(OWNER, KEY)))
