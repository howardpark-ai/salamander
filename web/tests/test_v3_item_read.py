"""One board item for the v3 item panel, server side (itempanel.py): GET /api/v3/item/<key>, no browser.

The route reads stackshot's `GET /client/items/<key>` with this machine's token and hands the page eleven fields. The board's route
is not live yet: the stand-in (fake_stackshot.py) answers the recorded sample (fixtures/client-item-sample.json, written from the agreed
field list), and nothing here reaches a real board or the network.

What is held:
  - the sample parses to the route's answer field for field; the answer carries those eleven fields and nothing else (no unknown field
    the board adds, no token, no address), `Cache-Control: no-store`;
  - each missing or wrongly typed field is an empty value, never an error; an unknown field is dropped;
  - an unknown item is 404; a board answering 500, 401 or no item, a timeout and an unreachable board are 502 with one short sentence and
    no trace, and the page-facing text carries neither the token nor the address;
  - a key that is not an item number (`../x`, letters, `1;2`, empty, 200 characters, a leading zero) is 400 and no request reaches the board;
  - a read within 15 s makes no second request; a failed read after a good one answers the last copy with `stale: true`, for 10 minutes;
  - the route takes GET only and sends no CORS header, so another site's page cannot read it (the other GETs are the same: the origin
    check is on the POSTs).

What a wrong answer costs: an unchecked value in a URL to the board, a trace or a secret on the page, a panel that breaks on a board
that sends less or more than agreed, a request per open instead of one per 15 s. All names are invented."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from fake_stackshot import FakeStackshot
from sala_web import itempanel as IP
from sala_web.app import create_app
from sala_web.config import Settings

SAMPLE = json.loads((Path(__file__).parent / "fixtures" / "client-item-sample.json").read_text())
ELEVEN = ["key", "title", "state", "mover", "needs", "ask", "step", "brief", "description", "canvases", "updated"]


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def world(tmp_path, monkeypatch):
    ss = FakeStackshot(tmp_path / "stackshot-cfg")
    monkeypatch.setenv("SALA_WEB_STACKSHOT_TOKEN", str(ss.token_file))
    monkeypatch.setenv("SALA_WEB_STACKSHOT_URL", str(ss.url_file))
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    app = create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                              tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"]))
    clock = Clock()
    monkeypatch.setattr(app.state.item_reader, "_now", clock)
    ss.items["4417"] = SAMPLE
    try:
        yield {"client": TestClient(app), "ss": ss, "clock": clock}
    finally:
        ss.close()


def asked(ss: FakeStackshot) -> list[dict]:
    return [r for r in ss.requests if r["path"].startswith("/client/items/")]


def get(w, key: str = "4417", **kw):
    return w["client"].get(f"/api/v3/item/{key}", **kw)


# ── the answer ───────────────────────────────────────────────────────────────
def test_the_sample_parses_to_the_routes_answer_field_for_field(world):
    r = get(world)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.json() == {
        "key": "4417", "title": SAMPLE["title"], "state": "open", "mover": "Rowan", "needs": "decision", "ask": SAMPLE["ask"], "step": SAMPLE["step"],
        "brief": SAMPLE["brief"], "description": SAMPLE["description"], "updated": "2026-11-27T09:30:00Z",
        "canvases": [{"number": 12, "title": "Pier lighting sketch", "url": "https://sala.example.test/mockup/12"},
                   {"number": 13, "title": "Lantern designs side by side", "url": "https://sala.example.test/mockup/13"}]}
    assert asked(world["ss"]) == [{"method": "GET", "path": "/client/items/4417", "query": {}}]


def test_the_browser_gets_the_eleven_fields_and_nothing_else(world):
    world["ss"].items["4417"] = {**SAMPLE, "token": "board-secret", "owner_email": "x@example.test", "canvases": [{"number": 1, "title": "t", "url": "/mockup/1", "internal": "x"}]}
    r = get(world)
    assert list(r.json()) == ELEVEN and list(r.json()["canvases"][0]) == ["number", "title", "url"]
    raw = r.text
    assert world["ss"].token not in raw and world["ss"].url not in raw and "board-secret" not in raw and "x@example.test" not in raw
    assert "stale" not in r.json()


@pytest.mark.parametrize("field", ELEVEN)
def test_a_missing_field_is_an_empty_value(world, field):
    body = {k: v for k, v in SAMPLE.items() if k != ("canvases" if field == "canvases" else field)}
    world["ss"].items["4417"] = body
    r = get(world)
    assert r.status_code == 200 and list(r.json()) == ELEVEN
    want = [] if field == "canvases" else ("4417" if field == "key" else "")
    assert r.json()[field] == want
    assert all(r.json()[k] == get_sample(k) for k in ELEVEN if k != field)


def get_sample(k: str):
    return IP.parse(SAMPLE, "4417")[k]


def test_an_empty_object_is_an_item_with_every_field_empty(world):
    world["ss"].items["4417"] = {}
    assert get(world).json() == {"key": "4417", "title": "", "state": "", "mover": "", "needs": "", "ask": "", "step": "", "brief": "", "description": "",
                                 "canvases": [], "updated": ""}


def test_wrongly_typed_fields_and_odd_canvas_entries_are_empty_not_errors(world):
    world["ss"].items["4417"] = {"title": {"a": 1}, "state": 5, "mover": None, "brief": ["x"], "updated": True, "key": ["x"],
                                 "canvases": ["x", None, {"number": "7", "title": 3, "url": "javascript:alert(1)"}, {"number": 8, "url": "//evil.example.test/x"},
                                              {"title": "no number and no link"}, {"number": 9, "title": "ok", "url": "/mockup/9"}]}
    j = get(world).json()
    assert j["title"] == j["state"] == j["mover"] == j["brief"] == j["updated"] == "" and j["key"] == "4417"
    assert j["canvases"] == [{"number": 7, "title": "", "url": ""}, {"number": 8, "title": "", "url": ""}, {"number": 9, "title": "ok", "url": "/mockup/9"}]


def test_a_board_answer_that_is_no_item_is_a_short_error(world):
    for body in ([], "text", 5, None):
        world["ss"].items["4417"] = body
        world["clock"].t += 100
        r = get(world)
        assert r.status_code == 502 and r.json() == {"ok": False, "error": "stackshot sent an unexpected answer"}


# ── the board's refusals ─────────────────────────────────────────────────────
def test_an_unknown_item_is_404(world):
    r = get(world, "999")
    assert r.status_code == 404 and r.json() == {"ok": False, "error": "That item is not on the board."} and r.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("status", [500, 503, 401, 403, 400])
def test_a_board_error_is_502_with_one_short_sentence(world, status):
    world["ss"].item_reply = (status, {"error": "boom\nTraceback (most recent call last):\n  File x"})
    r = get(world)
    assert r.status_code == 502 and r.json()["ok"] is False
    err = r.json()["error"]
    assert "Traceback" not in err and "\n" not in err and len(err) < 300
    assert world["ss"].token not in r.text and world["ss"].url not in r.text


def test_a_board_that_answers_text_is_502(world):
    world["ss"].item_reply = (500, "<html>internal error</html>")
    r = get(world)
    assert r.status_code == 502 and r.json()["ok"] is False and "<html>" not in r.text


def test_a_slow_board_is_502_within_the_timeout(world, monkeypatch):
    monkeypatch.setattr(IP, "TIMEOUT", 0.3)
    world["ss"].item_delay = 1.5
    r = get(world)
    assert r.status_code == 502 and r.json()["ok"] is False and "in time" in r.json()["error"]


def test_a_stopped_board_is_502(world):
    world["ss"].close()
    r = get(world)
    assert r.status_code == 502 and r.json()["ok"] is False and "Traceback" not in r.text
    world["ss"].close = lambda: None     # already closed: the fixture's own close is a no-op


def test_no_board_setup_is_502(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_WEB_STACKSHOT_TOKEN", str(tmp_path / "none"))
    monkeypatch.setenv("SALA_WEB_STACKSHOT_URL", str(tmp_path / "none-url"))
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    c = TestClient(create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                                       tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])))
    r = c.get("/api/v3/item/4417")
    assert r.status_code == 502 and r.json()["ok"] is False


# ── the key ──────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("key", ["abc", "board%234417", "1;2", "..%2Fx", "%2e%2e%2f", "1%2F2", "0", "007", "12%20", "1" * 200, "10000000000",
                                 "%E0%A5%A7", "-1", "4.5", "4417%3Fx%3D1", ""])
def test_a_bad_key_is_400_and_nothing_reaches_the_board(world, key):
    r = get(world, key)
    assert r.status_code == 400, key
    assert r.json() == {"ok": False, "error": "The item key is a number."} and r.headers["cache-control"] == "no-store"
    assert world["ss"].requests == []


def test_a_key_with_a_newline_in_front_never_reaches_the_board(world):
    # the router's own pattern does not match it (a 404 before the route runs); either way no request is made
    assert get(world, "%0A4417").status_code in (400, 404) and world["ss"].requests == []


def test_the_key_check_on_its_own():
    good = ["1", "4417", "999999999"]
    bad = ["", "0", "01", "../x", "1;2", "a", " 1", "1 ", "1\n", "1" * 10, "１２", None, 5, ["1"]]
    assert [IP.valid_key(k) for k in good] == good
    assert [IP.valid_key(k) for k in bad] == [None] * len(bad)


# ── the cache ────────────────────────────────────────────────────────────────
def test_a_read_within_15_seconds_makes_no_second_request(world):
    for _ in range(10):
        assert get(world).status_code == 200
        world["clock"].t += 1
    assert len(asked(world["ss"])) == 1
    world["clock"].t += 10      # 20 s after the first read
    assert get(world).status_code == 200 and len(asked(world["ss"])) == 2


def test_two_reads_of_one_key_at_once_make_one_request(world, monkeypatch):
    """The sheet and a strip row's words ask for the same item together: the board is read once and both get the copy."""
    import threading
    import time

    reader, real, calls = world["client"].app.state.item_reader, IP.ItemReader._get, []

    def slow(route, *a, **k):
        calls.append(1)
        time.sleep(0.3)
        return real(reader, route, *a, **k)

    monkeypatch.setattr(reader, "_get", slow)
    out = []
    ts = [threading.Thread(target=lambda: out.append(reader.read("4417")[0])) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert out == [200] * 4 and len(calls) == 1


def test_each_key_has_its_own_copy(world):
    world["ss"].items["12"] = {"title": "Other"}
    assert get(world).json()["title"] == SAMPLE["title"] and get(world, "12").json()["title"] == "Other"
    assert len(asked(world["ss"])) == 2


def test_a_failed_read_after_a_good_one_answers_the_stale_copy(world):
    good = get(world).json()
    world["clock"].t += 20
    world["ss"].item_reply = (500, {"error": "down"})
    r = get(world)
    assert r.status_code == 200 and r.json() == {**good, "stale": True}
    world["clock"].t += 500         # 520 s after the good read: inside 10 minutes
    assert get(world).json() == {**good, "stale": True}
    world["clock"].t += 100         # 620 s: too old
    assert get(world).status_code == 502
    world["ss"].item_reply = None   # the board is back
    assert get(world).json() == good


def test_a_missing_item_drops_its_copy(world):
    get(world)
    world["clock"].t += 20
    del world["ss"].items["4417"]
    assert get(world).status_code == 404
    world["ss"].item_reply = (500, {})
    world["clock"].t += 20
    assert get(world).status_code == 502      # no stale copy of an item the board says is gone


def test_the_cache_is_bounded(world):
    for n in range(1, IP.KEEP + 20):
        world["ss"].items[str(n)] = {"title": str(n)}
        assert get(world, str(n)).status_code == 200
    assert len(world["client"].app.state.item_reader._good) == IP.KEEP


# ── the route ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_only_get_is_accepted(world, method):
    r = getattr(world["client"], method)("/api/v3/item/4417")
    assert r.status_code == 405 and world["ss"].requests == []


def test_a_cross_origin_page_gets_no_cors_grant(world):
    r = get(world, headers={"Origin": "https://evil.example.test"})
    assert not any(h.lower().startswith("access-control-") for h in r.headers)


def test_the_token_never_leaves_in_the_headers(world):
    r = get(world)
    assert world["ss"].token not in "".join(f"{k}: {v}" for k, v in r.headers.items())


def test_a_canvas_url_passes_through_unchanged_and_a_non_http_one_is_dropped():
    """itempanel._links never repairs an address: a doubled prefix from the board reaches the page as sent (it is the board's defect to fix)."""
    doubled = "https://board.example.test/myboard/myboard/canvas/7"
    got = IP._links([{"number": 1, "title": "a", "url": "https://board.example.test/myboard/canvas/7"}, {"number": 2, "title": "b", "url": doubled},
                     {"number": 3, "title": "c", "url": "http://board.example.test/x?a=1&b=2#f"}, {"number": 4, "title": "d", "url": "ftp://board.example.test/x"},
                     {"number": 5, "title": "e", "url": "javascript:alert(1)"}, {"number": 6, "title": "f", "url": "data:text/html,x"}])
    assert [c["url"] for c in got] == ["https://board.example.test/myboard/canvas/7", doubled, "http://board.example.test/x?a=1&b=2#f", "", "", ""]
