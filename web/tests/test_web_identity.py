"""`sala web-identity --headers` (lib/web-identity.py): the headers a local caller of sala-web's socket sends so the sign-in guard (signin_guard.py) lets it in.

Held, with the real app and a throwaway key file:
  - guard on, the helper's headers: a route that needs a sign-in answers 200; the same request without them answers 401; a wrong key answers 401;
  - guard off: the helper prints nothing, so a caller adds no header (and the app answers the bare request as before);
  - no identity header setting, an unreadable or empty key file: nothing is printed (no door to use);
  - SALA_LOCAL_CALLER_EMAIL is the identity when it holds an address; else the owner list's first, else `sala@localhost`; the key header name follows
    its setting;
  - the command (`bin/salamander web-identity --headers` and the script itself) prints the same lines, and a value is never in its error output.
All addresses and keys are invented."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from sala_web.app import create_app
from sala_web.config import Settings

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("web_identity", ROOT / "lib" / "web-identity.py")
WI = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(WI)

OWNER = "user@example.test"
HEADER = "X-Test-Identity"
KEY = "demo-proxy-key-0000"
KEY_HEADER = "X-Stackshot-Proxy-Key"
PATH = "/api/prefs"   # not on the guard's allow-list: it needs an identity

SETTINGS = ("SALA_REQUIRE_SIGNIN", "SALA_OWNER_EMAILS", "SALA_OWNER_IDENTITY_HEADER", "SALA_TRUSTED_PROXY_KEY_FILE", "SALA_TRUSTED_PROXY_KEY_HEADER",
            "SALA_ACCOUNT_SOURCE", "SALA_BOARD_URL", "SALA_LOCAL_CALLER_EMAIL", "SALA_SIGNIN_CHECK_DECIDES",
            "SALA_SIGNIN_CHECK_URL")


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in SETTINGS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    client = TestClient(create_app(settings), follow_redirects=False)
    keyfile = tmp_path / "proxy-key"
    keyfile.write_text(KEY + "\n")
    return {"client": client, "mp": monkeypatch, "dir": tmp_path, "keyfile": keyfile}


def guard_on(env, key=True, owners=OWNER):
    mp = env["mp"]
    mp.setenv("SALA_REQUIRE_SIGNIN", "1")
    mp.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    if owners:
        mp.setenv("SALA_OWNER_EMAILS", owners)
    if key:
        mp.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(env["keyfile"]))


def sent(env=None) -> dict[str, str]:
    return dict(WI.headers())


def test_guard_on_the_helper_s_headers_are_served_and_a_bare_request_is_refused(env):
    guard_on(env)
    c = env["client"]
    assert c.get(PATH).status_code == 401
    r = c.get(PATH, headers=sent())
    assert r.status_code == 200 and isinstance(r.json(), dict)


def test_guard_on_without_a_key_file_the_identity_header_alone_is_served(env):
    guard_on(env, key=False)
    c = env["client"]
    assert c.get(PATH).status_code == 401
    assert sent() == {HEADER: OWNER}
    assert c.get(PATH, headers=sent()).status_code == 200


def test_guard_on_a_wrong_key_is_refused(env):
    guard_on(env)
    assert env["client"].get(PATH, headers={HEADER: OWNER, KEY_HEADER: "not-the-key"}).status_code == 401
    assert env["client"].get(PATH, headers={HEADER: OWNER}).status_code == 401


def test_guard_on_the_allow_list_is_not_widened(env):
    guard_on(env)
    for path in ("/api/chat", "/api/quota", "/static/app.js", "/"):
        assert env["client"].get(path).status_code in (401, 302), path


def test_an_owner_list_alone_makes_the_helper_name_the_owner(env):
    env["mp"].setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    env["mp"].setenv("SALA_OWNER_EMAILS", OWNER)
    assert sent() == {HEADER: OWNER}
    assert env["client"].get(PATH).status_code == 403
    assert env["client"].get(PATH, headers=sent()).status_code == 200


def test_guard_off_and_no_list_the_helper_adds_no_header(env):
    env["mp"].setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    env["mp"].setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(env["keyfile"]))
    assert WI.headers() == []
    assert env["client"].get(PATH).status_code == 200   # the guard is off: the bare request is answered as before


@pytest.mark.parametrize("value", ["0", "false", "off", "no", "", "maybe"])
def test_a_value_that_is_not_on_prints_nothing(env, value):
    guard_on(env, owners="")
    env["mp"].setenv("SALA_REQUIRE_SIGNIN", value)
    assert WI.headers() == []


def test_no_identity_header_setting_prints_nothing(env):
    guard_on(env)
    env["mp"].delenv("SALA_OWNER_IDENTITY_HEADER")
    assert WI.headers() == []


def test_an_unreadable_or_empty_key_file_prints_nothing(env):
    guard_on(env)
    env["keyfile"].write_text("\n")
    assert WI.headers() == []
    env["mp"].setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(env["dir"] / "missing"))
    assert WI.headers() == []


def test_the_first_owner_address_is_the_identity_and_no_list_gives_the_local_one(env):
    guard_on(env, owners=f"bad-address, {OWNER}\nsecond@example.test")
    assert sent()[HEADER] == OWNER
    env["mp"].delenv("SALA_OWNER_EMAILS")
    assert sent()[HEADER] == "sala@localhost"
    assert env["client"].get(PATH, headers=sent()).status_code == 200


def test_the_local_caller_s_own_setting_names_the_identity_and_an_unusable_one_falls_back(env):
    guard_on(env, owners="")
    env["mp"].setenv("SALA_LOCAL_CALLER_EMAIL", "scripts@example.test")
    assert sent()[HEADER] == "scripts@example.test"
    assert env["client"].get(PATH, headers=sent()).status_code == 200
    env["mp"].setenv("SALA_OWNER_EMAILS", OWNER)
    env["mp"].setenv("SALA_LOCAL_CALLER_EMAIL", "not an address")
    assert sent()[HEADER] == OWNER


def test_a_local_caller_address_off_the_owner_list_gets_no_owner_s_route(env):
    guard_on(env)
    env["mp"].setenv("SALA_LOCAL_CALLER_EMAIL", "scripts@example.test")
    assert sent()[HEADER] == "scripts@example.test"
    assert env["client"].get(PATH, headers=sent()).status_code == 403


def test_the_local_caller_setting_alone_adds_no_header_and_is_read_from_the_config_file(env):
    cfg = env["dir"] / "config"
    cfg.write_text(f"SALA_OWNER_IDENTITY_HEADER={HEADER}\nSALA_LOCAL_CALLER_EMAIL=scripts@example.test\n")
    env["mp"].setenv("SALA_CONFIG", str(cfg))
    assert WI.headers() == []
    cfg.write_text(cfg.read_text() + "SALA_REQUIRE_SIGNIN=1\n")
    assert sent() == {HEADER: "scripts@example.test"}


@pytest.mark.parametrize("guard", [False, True])
def test_with_a_board_server_named_no_address_is_made_up(env, guard):
    env["mp"].setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    env["mp"].setenv("SALA_SIGNIN_CHECK_URL", "https://board.example.test")
    if guard:
        env["mp"].setenv("SALA_REQUIRE_SIGNIN", "1")
    assert WI.headers() == []
    r = run_cli(env, sys.executable, "-I", str(ROOT / "lib" / "web-identity.py"), "--headers")
    assert r.returncode == 0 and r.stdout == "" and "set SALA_LOCAL_CALLER_EMAIL" in r.stderr and "@" not in r.stderr
    env["mp"].setenv("SALA_OWNER_EMAILS", OWNER)                        # the list still says who a local script is, never who gets in
    assert sent() == {HEADER: OWNER}
    env["mp"].setenv("SALA_LOCAL_CALLER_EMAIL", "scripts@example.test")
    assert sent() == {HEADER: "scripts@example.test"}
    r = run_cli(env, sys.executable, "-I", str(ROOT / "lib" / "web-identity.py"), "--headers")
    assert r.stdout == f"{HEADER}: scripts@example.test\n" and r.stderr == ""


def test_the_key_header_name_follows_its_setting(env):
    guard_on(env)
    env["mp"].setenv("SALA_TRUSTED_PROXY_KEY_HEADER", "X-Demo-Key")
    assert sent()["X-Demo-Key"] == KEY
    assert KEY_HEADER not in sent()
    assert env["client"].get(PATH, headers=sent()).status_code == 200


def test_the_settings_are_read_from_sala_s_config_file_at_each_call(env):
    cfg = env["dir"] / "config"
    cfg.write_text(f"SALA_REQUIRE_SIGNIN=1\nexport SALA_OWNER_IDENTITY_HEADER={HEADER}  # the gate's header\nSALA_OWNER_EMAILS='{OWNER}'\n")
    env["mp"].setenv("SALA_CONFIG", str(cfg))
    assert sent() == {HEADER: OWNER}
    assert env["client"].get(PATH, headers=sent()).status_code == 200
    cfg.write_text("SALA_REQUIRE_SIGNIN=0\n")
    assert WI.headers() == []


def run_cli(env, *argv):
    e = {k: v for k, v in os.environ.items() if k not in SETTINGS}
    e["SALA_CONFIG"] = str(env["dir"] / "no-config")
    e.update({k: os.environ[k] for k in SETTINGS if k in os.environ})
    return subprocess.run(list(argv), capture_output=True, text=True, env=e, timeout=30)


@pytest.mark.parametrize("argv", [[sys.executable, "-I", str(ROOT / "lib" / "web-identity.py")], ["bash", str(ROOT / "bin" / "salamander"), "web-identity"]])
def test_the_command_prints_the_header_lines_and_nothing_while_the_guard_is_off(env, argv):
    env["mp"].setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    env["mp"].setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(env["keyfile"]))
    off = run_cli(env, *argv, "--headers")
    assert off.returncode == 0 and off.stdout == "" and off.stderr == ""
    env["mp"].setenv("SALA_REQUIRE_SIGNIN", "1")
    env["mp"].setenv("SALA_OWNER_EMAILS", OWNER)
    on = run_cli(env, *argv, "--headers")
    assert on.returncode == 0 and on.stdout.splitlines() == [f"{HEADER}: {OWNER}", f"{KEY_HEADER}: {KEY}"] and on.stderr == ""


ASKS = [(["--help"], 0), (["-h"], 0), ([], 2), (["--hepl"], 2),
        (["--headers", "--verbose"], 2), (["--headers", "--help"], 0)]


@pytest.mark.parametrize("args,rc", ASKS)
def test_no_value_is_printed_unless_headers_are_asked_for(tmp_path, args, rc):
    (tmp_path / "proxy-key").write_text(KEY + "\n")
    cfg = tmp_path / "config"
    cfg.write_text(f"SALA_REQUIRE_SIGNIN=1\nSALA_OWNER_IDENTITY_HEADER={HEADER}\nSALA_OWNER_EMAILS={OWNER}\n"
                   f"SALA_TRUSTED_PROXY_KEY_FILE={tmp_path}/proxy-key\n")
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "SALA_CONFIG": str(cfg)}   # none of this box's own

    def run(*a):
        argv = ["bash", str(ROOT / "bin" / "salamander"), "web-identity", *a]
        return subprocess.run(argv, env=env, capture_output=True, text=True, timeout=30)

    r = run(*args)
    said = r.stdout + r.stderr
    assert KEY not in said and OWNER not in said
    assert r.returncode == rc and "usage: sala web-identity --headers" in said
    assert run("--headers").stdout == f"{HEADER}: {OWNER}\n{KEY_HEADER}: {KEY}\n"   # the config holds a value
