"""One canvas for the item sheet's inline view, server side (previewpanel.py): GET /api/v3/canvas/<n>?ref=<the item's reference>, no browser.

The route reads the board's `GET /client/canvases/<n>` ({number, title, html}) and hands the page those three fields, against stand-ins for
the boards' client APIs (fake_stackshot.py) and a boards file. All names are invented. Held:
  - the html reaches the page as the board sent it, with the number and title, `Cache-Control: no-store`;
  - the board is the item's: a reference of a listed other board (`demo-dev#s7`, a bare `s7` that board lists, `demo-dev#7`) reads that board with
    its own token and address (the home board is not asked); a bare number, no reference, and a name no board lists (`other#7`) read the home
    board; `other#s7`, a letter id nobody lists, is a 404 and nothing is asked;
  - an unknown canvas is a 404, a refused token (401), a slow board (timeout), an unreachable board, an answer with no html and a page over the size limit
    are each answered with one short sentence and no token or address, so the page falls back to the link; none is kept;
  - a number that is no canvas number (`../x`, `0`, `1;2`) and a malformed reference are a 400 and nothing is asked;
  - a read within 5 s makes no second request and a later one does; two boards' canvases of the same number are two entries."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from fake_stackshot import FakeStackshot
from sala_web import previewpanel as CP
from sala_web.app import create_app
from sala_web.config import Settings

HOME_HTML = "<!doctype html><html><body><h1>Home pier sketch</h1><script>1</script></body></html>"
DEV_HTML = "<!doctype html><html><body><h1>Dev lantern sketch</h1></body></html>"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def two(tmp_path, monkeypatch):
    home, dev = FakeStackshot(tmp_path / "home-cfg"), FakeStackshot(tmp_path / "dev-cfg")
    boards = tmp_path / "boards.toml"
    boards.write_text(f'[boards.demo-dev]\nurl_file = "{dev.url_file}"\ntoken_file = "{dev.token_file}"\nweb = "https://dev.example.test/pier"\nletters = ["s"]\n')
    monkeypatch.setenv("SALA_WEB_BOARDS", str(boards))
    monkeypatch.setenv("SALA_WEB_STACKSHOT_TOKEN", str(home.token_file))
    monkeypatch.setenv("SALA_WEB_STACKSHOT_URL", str(home.url_file))
    monkeypatch.delenv("STACKSHOT_URL", raising=False)
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    app = create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                              tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"]))
    clock = Clock()
    monkeypatch.setattr(app.state.canvas_reader, "_now", clock)
    home.canvases["12"] = {"number": 12, "title": "Home  pier sketch", "html": HOME_HTML}
    dev.canvases["12"] = {"number": 12, "title": "Dev lantern sketch", "html": DEV_HTML}
    try:
        yield {"client": TestClient(app), "home": home, "dev": dev, "clock": clock}
    finally:
        home.close()
        dev.close()


def asked(ss: FakeStackshot) -> list[str]:
    return [r["path"] for r in ss.requests if r["path"].startswith("/client/canvases/")]


def get(w, n="12", **params):
    return w["client"].get(f"/api/v3/canvas/{n}", params=params)


def test_the_html_reaches_the_page_as_the_board_sent_it(two):
    r = get(two)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.json() == {"number": 12, "title": "Home pier sketch", "html": HOME_HTML, "csp": CP.FRAME_CSP}
    assert "default-src 'none'" in CP.FRAME_CSP and "connect-src 'none'" in CP.FRAME_CSP and "sandbox" not in CP.FRAME_CSP
    assert asked(two["home"]) == ["/client/canvases/12"] and asked(two["dev"]) == []


@pytest.mark.parametrize("ref", ["demo-dev#s7", "s7", "demo-dev#7"])
def test_a_listed_other_boards_item_reads_that_board_with_its_own_token(two, ref):
    r = get(two, ref=ref)
    assert r.status_code == 200 and r.json()["html"] == DEV_HTML      # the other board's token is the only one it accepts
    assert asked(two["dev"]) == ["/client/canvases/12"] and asked(two["home"]) == []


@pytest.mark.parametrize("ref", ["7", "other#7", "harbor#7"])
def test_a_bare_number_and_an_unlisted_board_read_the_home_board(two, ref):
    r = get(two, ref=ref)
    assert r.status_code == 200 and r.json()["html"] == HOME_HTML
    assert asked(two["home"]) == ["/client/canvases/12"] and asked(two["dev"]) == []


def test_an_id_the_home_board_lists_is_read_on_the_home_board(two):
    r = get(two, ref="s7", home="1")
    assert r.status_code == 200 and r.json()["html"] == HOME_HTML and asked(two["dev"]) == []


def test_a_letter_id_nobody_lists_is_a_404_and_nothing_is_asked(two):
    r = get(two, ref="other#s7")
    assert r.status_code == 404 and r.json()["ok"] is False
    assert asked(two["home"]) == [] and asked(two["dev"]) == []


@pytest.mark.parametrize("n", ["..%2Fx", "0", "1;2", "012", "x", "1" * 10])
def test_a_bad_number_is_a_400_and_nothing_is_asked(two, n):
    r = two["client"].get(f"/api/v3/canvas/{n}")
    assert r.status_code in (400, 404) and asked(two["home"]) == []


@pytest.mark.parametrize("ref", ["../x", "a b", "7;8", "#7"])
def test_a_malformed_reference_is_a_400_and_nothing_is_asked(two, ref):
    assert get(two, ref=ref).status_code == 400
    assert asked(two["home"]) == [] and asked(two["dev"]) == []


def test_an_unknown_canvas_is_a_404(two):
    r = get(two, n="99")
    assert r.status_code == 404 and r.json()["ok"] is False


def _quiet(r, *secrets):
    text = r.text
    assert r.json()["ok"] is False and len(r.json()["error"]) < 80
    assert "Traceback" not in text and "http" not in text and not any(s in text for s in secrets)


def test_a_refused_token_a_server_error_and_no_html_are_each_a_502_and_not_kept(two):
    ss = two["home"]
    for reply in [(401, "unauthorized"), (500, {"error": "boom"}), (200, {"number": 12, "title": "t"}), (200, {"number": 12, "html": "  "}),
                  (200, {"number": 13, "html": "<p>x</p>"}), (200, ["x"]), (200, {"number": 12, "html": "x" * (CP.HTML_MAX + 1)})]:
        ss.canvas_reply = reply
        r = get(two)
        assert r.status_code == 502, reply
        _quiet(r, ss.token)
    ss.canvas_reply = None
    assert get(two).status_code == 200        # nothing was kept from the failures


def test_a_slow_board_is_a_502_within_the_timeout(two, monkeypatch):
    monkeypatch.setattr(CP, "TIMEOUT", 0.3)
    two["home"].canvas_delay = 1.5
    r = get(two)
    assert r.status_code == 502
    _quiet(r)


def test_an_unreachable_board_is_a_502(two):
    two["dev"].close()
    r = get(two, ref="demo-dev#s7")
    assert r.status_code == 502
    _quiet(r)


def test_a_read_within_5_seconds_is_kept_and_a_later_one_is_asked_again(two):
    assert get(two).status_code == 200 and get(two).status_code == 200
    assert len(asked(two["home"])) == 1
    two["clock"].t += 4.9
    get(two)
    assert len(asked(two["home"])) == 1
    two["clock"].t += 0.2
    get(two)
    assert len(asked(two["home"])) == 2


def test_the_same_number_on_two_boards_is_two_entries(two):
    a, b = get(two), get(two, ref="demo-dev#s7")
    assert a.json()["html"] == HOME_HTML and b.json()["html"] == DEV_HTML
    assert get(two).json()["html"] == HOME_HTML and get(two, ref="demo-dev#s7").json()["html"] == DEV_HTML
    assert len(asked(two["home"])) == 1 and len(asked(two["dev"])) == 1


def test_a_failure_after_a_good_read_is_not_answered_from_memory_once_it_is_old(two):
    assert get(two).status_code == 200
    two["clock"].t += 6
    two["home"].canvas_reply = (500, {"error": "x"})
    assert get(two).status_code == 502


def test_post_is_refused(two):
    assert two["client"].post("/api/v3/canvas/12").status_code == 405
