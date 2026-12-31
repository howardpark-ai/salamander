"""A tap on a decision card in the chat, server side (tapanswer.py): POST /api/v3/item/<key>/answer, behind SALA_CHAT_TAP_ANSWER, no browser.

The route forwards the owner's pick and the ask's reference to the board's `POST /client/answer`. Everything runs against the stand-in
(fake_stackshot.py) and a stand-in key script for sala's pass (formpass.py); the real board is never called.

What is held:
  - flag off (the default): the route is 404 and nothing reaches the board; the served page is not marked data-tap, and the item read carries
    the eleven fields alone. Flag on: the page of the owner is marked, and the read also carries `ask_ref` and `options`;
  - the board's answer reaches the page as 200 {"ok", "code": "sent"}, its 409 as 409 with the plain word (`stale`), and every other failure as
    502 with one short word; nothing of the token, the address or the board's own words is in an answer or a log line;
  - what the board is sent is the item as the board names it, the pick (a label or free words, exactly one) and the reference, and nothing else;
  - the answer goes with a pass of sala's key for the board that is asked, never with a machine token; with no pass nothing is sent; a refusal is
    502 `refused` and one log line with the status;
  - a request that is not the owner's is 403 and nothing reaches the board; a wrong body or key is 400 and nothing
    reaches the board;
  - `X-Sala-Signed-In` carries the address the page verified on the tap, to a listed board alone, and is in no log
    line; with no verified address (no identity, an emergency session) it is not sent.

What a wrong answer costs: a tap that answers a question other than the one drawn, a card that says it was answered when it was not, a secret in a
reply or a log, a route live for users before the flag is on. All names are invented."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from fake_stackshot import FakeStackshot
from sala_web.app import create_app
from sala_web.owner import Owner
from sala_web.config import Settings

SAMPLE = json.loads((Path(__file__).parent / "fixtures" / "client-item-sample.json").read_text())
ELEVEN = ["key", "title", "state", "mover", "needs", "ask", "step", "brief", "description", "canvases", "updated"]
FLAG = "SALA_CHAT_TAP_ANSWER"
URL = "/api/v3/item/demo-a%237/answer"
BODY = {"choice": "Paper", "ref": "ref-1"}
BOARD_WORDS = "words-of-the-board-that-must-not-travel"
OTHER_PASS = "ssp_standin-other-board-pass"


@pytest.fixture
def world(tmp_path, monkeypatch):
    ss = FakeStackshot(tmp_path / "stackshot-cfg")
    monkeypatch.setenv("SALA_WEB_STACKSHOT_TOKEN", str(ss.token_file))
    monkeypatch.setenv("SALA_WEB_STACKSHOT_URL", str(ss.url_file))
    monkeypatch.delenv("SALA_OWNER_EMAILS", raising=False)
    monkeypatch.delenv("SALA_OWNER_IDENTITY_HEADER", raising=False)
    monkeypatch.delenv(FLAG, raising=False)
    # the stand-in key script: `form-pass [--board NAME]` prints that board's pass (nothing when the file `no-pass` is there), every call is noted
    script, asked = tmp_path / "standin_key.py", tmp_path / "asked"
    script.write_text(f"""import pathlib, sys
with open({str(asked)!r}, "a") as f:
    f.write(" ".join(sys.argv[1:]) + "\\n")
if sys.argv[1] == "form-pass":
    if pathlib.Path({str(tmp_path / "no-pass")!r}).exists():
        sys.exit(1)
    print({OTHER_PASS!r} if sys.argv[2:] == ["--board", "demo-b"] else {ss.answer_pass!r})
""")
    monkeypatch.setenv("SALA_STACKSHOT_PASS", "on")
    monkeypatch.setenv("SALA_STACKSHOT_KEY_PY", str(script))
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    app = create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                              tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"]))
    ss.items["7"] = {**SAMPLE, "ask_ref": "ref-1", "ask_options": ["Paper", {"label": "Glass"}, "Paper", 3]}
    try:
        yield {"client": TestClient(app), "ss": ss, "mp": monkeypatch, "tmp": tmp_path}
    finally:
        ss.close()


def on(w):
    w["mp"].setenv(FLAG, "1")


def posts(ss: FakeStackshot) -> list[dict]:
    return [r for r in ss.requests if r["method"] == "POST" and r["path"] == "/client/answer"]


def plain(r, ss: FakeStackshot) -> None:
    assert r.headers["cache-control"] == "no-store"
    assert ss.token not in r.text and ss.url not in r.text and BOARD_WORDS not in r.text and "Bearer" not in r.text


# ── the flag ─────────────────────────────────────────────────────────────────
def test_flag_off_the_route_is_not_there(world):
    r = world["client"].post(URL, json=BODY)
    assert r.status_code == 404 and posts(world["ss"]) == []


@pytest.mark.parametrize("value", ["0", "off", "no", "", "maybe"])
def test_only_a_clear_yes_turns_the_flag_on(world, value):
    world["mp"].setenv(FLAG, value)
    assert world["client"].post(URL, json=BODY).status_code == 404


def test_flag_off_the_page_and_the_read_are_as_before(world):
    assert 'data-tap="1"' not in world["client"].get("/").text
    r = world["client"].get("/api/v3/item/7")
    assert r.status_code == 200 and sorted(r.json()) == sorted(ELEVEN)


def test_flag_on_the_page_is_marked_and_the_read_carries_the_reference_and_options(world):
    on(world)
    assert 'data-tap="1"' in world["client"].get("/").text
    r = world["client"].get("/api/v3/item/7")
    assert r.status_code == 200 and r.json()["ask_ref"] == "ref-1" and r.json()["options"] == ["Paper", "Glass"]


def test_a_read_after_a_stale_answer_is_not_the_kept_copy(world):
    on(world)
    c, ss = world["client"], world["ss"]
    assert c.get("/api/v3/item/7").json()["ask_ref"] == "ref-1"
    ss.items["7"] = {**ss.items["7"], "ask_ref": "ref-2"}
    assert c.get("/api/v3/item/7").json()["ask_ref"] == "ref-1"                 # within 15 s: the copy
    assert c.get("/api/v3/item/7?fresh=1").json()["ask_ref"] == "ref-2"         # a card refused as stale asks again
    assert c.get("/api/v3/item/7").json()["ask_ref"] == "ref-2"


# ── the answers ──────────────────────────────────────────────────────────────
def test_a_tap_is_sent_to_the_board_as_the_boards_own_item_and_taken(world):
    on(world)
    r = world["client"].post(URL, json=BODY)
    assert r.status_code == 200 and r.json() == {"ok": True, "code": "sent", "sent": "decision"}
    plain(r, world["ss"])
    assert [p["body"] for p in posts(world["ss"])] == [{"key": "demo-a#7", "choice": "Paper", "text": "", "ref": "ref-1"}]


def asked(w) -> list[str]:
    p = w["tmp"] / "asked"
    return p.read_text().splitlines() if p.exists() else []


def tap_lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "sala_web.tapanswer"]


def test_the_answer_goes_with_salas_pass_and_not_the_machine_token(world):
    on(world)
    r = world["client"].post(URL, json=BODY)
    assert r.status_code == 200 and r.json() == {"ok": True, "code": "sent", "sent": "decision"}
    assert world["ss"].refused == [] and len(posts(world["ss"])) == 1 and asked(world) == ["form-pass"]


def test_a_refused_tap_is_told_to_the_page_and_is_one_log_line(world, caplog):
    on(world)
    world["ss"].answer_reply = (403, {"error": BOARD_WORDS})
    with caplog.at_level(logging.DEBUG):
        r = world["client"].post(URL, json=BODY)
    assert r.status_code == 502 and r.json() == {"ok": False, "code": "refused"}
    assert len(posts(world["ss"])) == 1                                     # a refusal is a decision: not sent again, and never with the token
    assert len(tap_lines(caplog)) == 1 and "403" in tap_lines(caplog)[0]
    assert world["ss"].answer_pass not in caplog.text and world["ss"].token not in caplog.text and BOARD_WORDS not in caplog.text


def test_with_no_pass_nothing_is_sent_and_the_page_is_told(world, caplog):
    on(world)
    (world["tmp"] / "no-pass").touch()
    with caplog.at_level(logging.DEBUG):
        r = world["client"].post(URL, json=BODY)
    assert r.status_code == 502 and r.json() == {"ok": False, "code": "refused"}
    assert posts(world["ss"]) == [] and world["ss"].refused == []
    assert len(tap_lines(caplog)) == 1 and "no pass" in tap_lines(caplog)[0]


def test_an_ended_pass_is_traded_again_once(world, caplog):
    on(world)
    world["ss"].answer_pass, old = "ssp_after-a-restart", world["ss"].answer_pass   # the script still gives the old one
    with caplog.at_level(logging.DEBUG):
        r = world["client"].post(URL, json=BODY)
    assert r.status_code == 502 and r.json() == {"ok": False, "code": "refused"}
    assert asked(world) == ["form-pass", "forget-pass", "form-pass"] and world["ss"].refused == ["other", "other"]
    assert len(tap_lines(caplog)) == 1 and "401" in tap_lines(caplog)[0] and old not in caplog.text


def test_a_listed_board_is_asked_with_that_boards_own_pass(world):
    on(world)
    other = FakeStackshot(world["tmp"] / "other-cfg")
    other.answer_pass = OTHER_PASS
    try:
        boards = world["tmp"] / "boards.toml"
        boards.write_text(f'[boards.demo-b]\nurl = "{other.url}"\nweb = "https://b.example.test"\ntoken_file = "{other.token_file}"\n')
        world["mp"].setenv("SALA_WEB_BOARDS", str(boards))
        r = world["client"].post("/api/v3/item/demo-b%237/answer", json=BODY)
        assert r.status_code == 200 and r.json()["ok"] is True
        assert len(posts(other)) == 1 and other.refused == [] and posts(world["ss"]) == [] and asked(world) == ["form-pass --board demo-b"]
    finally:
        other.close()


SIGNED = "x-sala-signed-in"


@pytest.fixture
def listed(world):
    """A second board in the boards file, `demo-b`, with its own stand-in and its own pass."""
    on(world)
    other = FakeStackshot(world["tmp"] / "other-cfg")
    other.answer_pass = OTHER_PASS
    other.items["demo-b#7"] = world["ss"].items["7"]
    boards = world["tmp"] / "boards.toml"
    web = 'web = "https://b.example.com"'
    table = ['[boards.demo-b]', f'url = "{other.url}"', web, f'token_file = "{other.token_file}"']
    boards.write_text("\n".join(table) + "\n")
    world["mp"].setenv("SALA_WEB_BOARDS", str(boards))
    try:
        yield other
    finally:
        other.close()


def identified(w):
    w["mp"].setenv("SALA_OWNER_EMAILS", "owner@example.com")
    w["mp"].setenv("SALA_OWNER_IDENTITY_HEADER", "X-Test-Email")
    return {"X-Test-Email": "Owner@Example.com"}


def test_a_listed_board_is_told_who_tapped(world, listed, caplog):
    headers = identified(world)
    with caplog.at_level(logging.DEBUG):
        r = world["client"].post("/api/v3/item/demo-b%237/answer", json=BODY, headers=headers)
    assert r.status_code == 200
    assert [h.get(SIGNED) for h in listed.answer_headers] == ["owner@example.com"]
    assert "owner@example.com" not in caplog.text.lower() and "owner@example.com" not in r.text


def test_the_address_goes_again_with_the_second_try(world, listed, caplog):
    headers = identified(world)
    listed.answer_pass = "ssp_after-a-restart"
    with caplog.at_level(logging.DEBUG):
        r = world["client"].post("/api/v3/item/demo-b%237/answer", json=BODY, headers=headers)
    assert r.status_code == 502 and [h.get(SIGNED) for h in listed.answer_headers] == ["owner@example.com"] * 2
    assert "owner@example.com" not in caplog.text.lower() and "owner@example.com" not in r.text


def test_the_home_board_is_not_told_who_tapped(world, listed):
    r = world["client"].post(URL, json=BODY, headers=identified(world))
    assert r.status_code == 200 and [SIGNED in h for h in world["ss"].answer_headers] == [False]


def test_with_no_identity_no_address_is_sent(world, listed):
    forged = {SIGNED: "someone@example.com", "X-Test-Email": "someone@example.com"}
    r = world["client"].post("/api/v3/item/demo-b%237/answer", json=BODY, headers=forged)
    assert r.status_code == 200 and [SIGNED in h for h in listed.answer_headers] == [False]


@pytest.mark.parametrize("emergency,header,named", [
    (False, "Owner@Example.com", "owner@example.com"),
    (True, "owner@example.com", ""),            # an emergency session names no one
    (False, "", ""),
    (False, "ownér@example.com", ""),           # no header can carry it
])
def test_the_address_the_page_can_name(monkeypatch, emergency, header, named):
    from types import SimpleNamespace
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", "X-Test-Email")
    monkeypatch.delenv("SALA_TRUSTED_PROXY_KEY_FILE", raising=False)
    no_cookie = SimpleNamespace(email_of=lambda cookie: None)
    owners = Owner(no_cookie, SimpleNamespace(on=False), emergency=lambda cookie: emergency)
    request = SimpleNamespace(headers={"X-Test-Email": header} if header else {})
    assert owners.verified_address(request) == named


def test_free_words_are_sent_as_text(world):
    on(world)
    r = world["client"].post(URL, json={"text": "  Neither, ask again next week  ", "ref": "ref-1"})
    assert r.status_code == 200
    assert posts(world["ss"])[0]["body"] == {"key": "demo-a#7", "choice": "", "text": "Neither, ask again next week", "ref": "ref-1"}


def test_a_changed_ask_is_409_stale_and_says_nothing_else(world):
    on(world)
    world["ss"].answer_reply = (409, {"sent": "stale", "error": BOARD_WORDS})
    r = world["client"].post(URL, json=BODY)
    assert r.status_code == 409 and r.json() == {"ok": False, "code": "stale"}
    plain(r, world["ss"])


@pytest.mark.parametrize("word", ["closed", "asksnothing"])
def test_the_boards_other_409_words_stay_409(world, word):
    on(world)
    world["ss"].answer_reply = (409, {"sent": word})
    r = world["client"].post(URL, json=BODY)
    assert r.status_code == 409 and r.json() == {"ok": False, "code": word}


@pytest.mark.parametrize("status,code", [(400, "failed"), (401, "refused"), (403, "refused"), (404, "gone"), (500, "failed"), (409, "failed")])
def test_every_other_failure_is_502_with_one_word(world, status, code, caplog):
    on(world)
    world["ss"].answer_reply = (status, {"error": BOARD_WORDS, "sent": "nonsense"})
    with caplog.at_level(logging.DEBUG):
        r = world["client"].post(URL, json=BODY)
    assert r.status_code == 502 and r.json() == {"ok": False, "code": code}
    plain(r, world["ss"])
    assert BOARD_WORDS not in caplog.text and world["ss"].token not in caplog.text and world["ss"].url not in caplog.text


def test_a_board_that_is_not_there_is_502_unreachable(world):
    on(world)
    world["ss"].close()
    r = world["client"].post(URL, json=BODY)
    assert r.status_code == 502 and r.json() == {"ok": False, "code": "unreachable"}
    plain(r, world["ss"])


def test_a_taken_answer_is_logged_without_the_pick_or_the_board(world, caplog):
    on(world)
    with caplog.at_level(logging.DEBUG):
        world["client"].post(URL, json={"choice": "Paper", "ref": "ref-1"})
    assert "Paper" not in caplog.text and "ref-1" not in caplog.text and world["ss"].token not in caplog.text


# ── who and what ─────────────────────────────────────────────────────────────
def test_a_request_that_is_not_the_owners_is_403_and_the_board_hears_nothing(world):
    on(world)
    world["mp"].setenv("SALA_OWNER_EMAILS", "owner@example.test")
    r = world["client"].post(URL, json=BODY)
    assert r.status_code == 403 and posts(world["ss"]) == []


def test_the_owner_listed_and_identified_is_taken(world):
    on(world)
    world["mp"].setenv("SALA_OWNER_EMAILS", "owner@example.test")
    world["mp"].setenv("SALA_OWNER_IDENTITY_HEADER", "X-Test-Email")
    r = world["client"].post(URL, json=BODY, headers={"X-Test-Email": "owner@example.test"})
    assert r.status_code == 200


@pytest.mark.parametrize("body", [
    {"choice": "Paper"},                                   # no reference: no answer without saying which question
    {"choice": "Paper", "ref": ""},
    {"ref": "ref-1"},                                      # nothing picked
    {"choice": "Paper", "text": "and more", "ref": "ref-1"},   # two picks
    {"choice": 3, "ref": "ref-1"},
    {"choice": "x" * 401, "ref": "ref-1"},
    {"text": "x" * 4001, "ref": "ref-1"},
    {"choice": "Paper", "ref": "r" * 401},
    ["Paper"],
])
def test_a_wrong_body_is_400_and_the_board_hears_nothing(world, body):
    on(world)
    r = world["client"].post(URL, json=body)
    assert r.status_code == 400 and r.json() == {"ok": False, "code": "bad"} and posts(world["ss"]) == []


@pytest.mark.parametrize("key", ["abc", "demo-a%230", "demo-a%2307", "x%20y", "1%3B2"])
def test_a_key_that_is_no_item_is_400_and_the_board_hears_nothing(world, key):
    on(world)
    r = world["client"].post(f"/api/v3/item/{key}/answer", json=BODY)
    assert r.status_code == 400 and posts(world["ss"]) == []


def test_a_post_from_another_site_is_refused(world):
    on(world)
    r = world["client"].post(URL, json=BODY, headers={"Origin": "https://elsewhere.example"})
    assert r.status_code == 403 and posts(world["ss"]) == []


def test_the_route_takes_a_json_post_only(world):
    on(world)
    assert world["client"].post(URL, content="choice=Paper", headers={"Content-Type": "text/plain"}).status_code == 415
    assert posts(world["ss"]) == []
