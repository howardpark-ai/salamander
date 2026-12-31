"""The board feeds (board.py's per-session items, yourmove.py's Your move list) read every board of the boards file, not only this machine's own.

What is held, against stand-in boards on real loopback sockets (a board that answers, one that sends 401 or 403, one that is silent, and a missing
token file): each item carries its board and an id that names it (a bare `4` is `main#4` and `pier#4`: never shown bare when two boards exist); a
board that does not answer is in the answer as not reached, with the class of why (no answer, refused sign-in, no token file), and the other board's items
and its feed are not touched; the items a board had before it stopped answering stay, under that status; with one board nothing changes (no `board`
key, no `boards` list, no prefix); the chat answer carries `notReached`; no token or address is in a document, a log line or an error.
Every server a test starts is shut down when it ends. All names and tokens are invented."""

import asyncio
import json
import logging
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from sala_web import board as B
from sala_web import chatpage as CP
from sala_web import itemref as IR
from sala_web import yourmove as YM

HOME_TOKEN = "tok-home-7f31c9"
PIER_TOKEN = "tok-pier-2b84d0"


class Board:
    """A stand-in board on a loopback port. `mode`: ok, 401, 403 or 500; it answers `/client/items` and `/client/your-move` only to its own token."""

    def __init__(self, token, rows, moves):
        self.token, self.rows, self.moves, self.mode, self.asked = token, rows, moves, "ok", []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.asked.append(self.path.split("?")[0])
                if outer.mode in ("401", "403", "500"):
                    return self._send(int(outer.mode), {"error": "no"})
                if self.headers.get("Authorization") != f"Bearer {outer.token}":
                    return self._send(401, {"error": "bad token"})
                if "items-batch" in self.path:
                    return self._send(404, {"error": "no such read"})
                self._send(200, {"items": outer.moves if "your-move" in self.path else outer.rows})

            def _send(self, code, body):
                raw = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)


def silent_url():
    """An address nothing listens on (a port that was free a moment ago)."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return f"http://127.0.0.1:{port}"


def row(n, subject):
    return {"shown": str(n), "subject": subject, "needs": ["decision"], "held": False}


@pytest.fixture
def boards(tmp_path, monkeypatch):
    """Two answering boards, this machine's own (`main`) and `pier` of the boards file; the files are in tmp_path."""
    home = Board(HOME_TOKEN, [row(4, "home four")], [{"shown": "4", "subject": "home move", "url": "https://main.example.test/t/four"}])
    pier = Board(PIER_TOKEN, [row(4, "pier four"), row(9, "pier nine")], [{"shown": "4", "subject": "pier move"}])
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "client.token").write_text(HOME_TOKEN + "\n")
    (cfg / "client.url").write_text(home.url + "\n")
    (cfg / "pier.token").write_text(PIER_TOKEN + "\n")
    env = types_ns(home=home, pier=pier, cfg=cfg, file=cfg / "boards.toml")
    write_boards(env, pier.url)
    monkeypatch.setenv("SALA_WEB_BOARDS", str(env.file))
    monkeypatch.delenv("STACKSHOT_URL", raising=False)
    try:
        yield env
    finally:
        home.close()
        pier.close()


def types_ns(**kw):
    import types
    return types.SimpleNamespace(**kw)


def write_boards(env, url, token_file=None):
    env.file.write_text(f'[boards.pier]\nurl = "{url}"\ntoken_file = "{token_file or env.cfg / "pier.token"}"\nweb = "https://pier.example.test"\n')


def sources(env):
    return lambda: B.sources("main", env.cfg / "client.token", env.cfg / "client.url", "https://main.example.test", IR.other_boards())


def board_cache(env, tmp_path):
    return B.BoardCache(env.cfg / "client.token", env.cfg / "client.url", "https://main.example.test", tmp_path / "state" / "items.json", sources=sources(env))


def your_move(env, tmp_path):
    return YM.YourMoveCache(env.cfg / "client.token", env.cfg / "client.url", tmp_path / "state" / "move.json", home_name="main")


async def feed(cache, names):
    """The answer once the refresh that runs has landed."""
    cache._swr.expire()
    cache._swr._task = None
    await cache.get(names)
    await cache._swr._task
    return await cache.get(names)


def status(doc):
    return {b["name"]: (b["reached"], b.get("reason")) for b in doc["boards"]}


# ---------- the per-session feed ----------

def test_every_board_is_read_and_each_item_names_its_board(boards, tmp_path):
    doc = asyncio.run(feed(board_cache(boards, tmp_path), ["ada"]))
    items = doc["sessions"]["ada"]["items"]
    assert sorted((i["id"], i["board"]) for i in items) == [("main#4", "main"), ("pier#4", "pier"), ("pier#9", "pier")]
    assert {i["id"]: i["url"] for i in items}["pier#9"] == "https://pier.example.test/items/" + str(9)      # linked under its own board's web address
    assert status(doc) == {"main": (True, None), "pier": (True, None)}
    assert "main#4" in {i["id"] for i in items} and not any(i["id"].isdigit() for i in items)    # never bare


def test_a_silent_board_is_not_reached_and_the_other_boards_feed_stands(boards, tmp_path):
    write_boards(boards, silent_url())
    doc = asyncio.run(feed(board_cache(boards, tmp_path), ["ada"]))
    assert status(doc) == {"main": (True, None), "pier": (False, "no answer")}
    assert [i["id"] for i in doc["sessions"]["ada"]["items"]] == ["main#4"]
    assert "error" not in doc and doc.get("fetchedAt")                      # the round is an answer, not a failure


@pytest.mark.parametrize("mode", ["401", "403"])
def test_one_board_refusing_sign_in_while_the_other_answers(boards, tmp_path, mode):
    boards.pier.mode = mode
    doc = asyncio.run(feed(board_cache(boards, tmp_path), ["ada", "bo"]))
    assert status(doc) == {"main": (True, None), "pier": (False, "refused sign-in")}
    assert [i["id"] for i in doc["sessions"]["bo"]["items"]] == ["main#4"]
    assert "error" not in doc


def test_a_missing_token_file_is_its_own_class_and_nothing_is_asked_of_that_board(boards, tmp_path):
    write_boards(boards, boards.pier.url, boards.cfg / "no-such.token")
    doc = asyncio.run(feed(board_cache(boards, tmp_path), ["ada"]))
    assert status(doc) == {"main": (True, None), "pier": (False, "no token file")}
    assert boards.pier.asked == []


def test_the_home_board_down_leaves_the_listed_board_read(boards, tmp_path):
    boards.home.mode = "401"
    doc = asyncio.run(feed(board_cache(boards, tmp_path), ["ada"]))
    assert status(doc) == {"main": (False, "refused sign-in"), "pier": (True, None)}
    assert sorted(i["id"] for i in doc["sessions"]["ada"]["items"]) == ["pier#4", "pier#9"]


def test_both_boards_down_is_still_an_answer_that_says_so(boards, tmp_path):
    boards.home.mode = boards.pier.mode = "500"
    doc = asyncio.run(feed(board_cache(boards, tmp_path), ["ada"]))
    assert status(doc) == {"main": (False, "no answer"), "pier": (False, "no answer")}
    assert doc["sessions"]["ada"]["items"] == []


def test_a_board_that_stops_answering_keeps_its_last_items_under_the_status(boards, tmp_path):
    cache = board_cache(boards, tmp_path)
    asyncio.run(feed(cache, ["ada"]))
    boards.pier.mode = "500"
    doc = asyncio.run(feed(cache, ["ada"]))
    assert status(doc)["pier"] == (False, "no answer")
    assert sorted(i["id"] for i in doc["sessions"]["ada"]["items"]) == ["main#4", "pier#4", "pier#9"]


def test_with_one_board_nothing_changes(boards, tmp_path):
    cache = B.BoardCache(boards.cfg / "client.token", boards.cfg / "client.url", "https://main.example.test", None)
    doc = asyncio.run(feed(cache, ["ada"]))
    item = doc["sessions"]["ada"]["items"][0]
    assert item["id"] == "4" and "board" not in item and "boards" not in doc


def test_no_token_or_address_is_in_an_answer_a_file_or_a_log(boards, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    boards.pier.mode = "401"
    cache = board_cache(boards, tmp_path)
    doc = asyncio.run(feed(cache, ["ada"]))
    text = json.dumps(doc) + (tmp_path / "state" / "items.json").read_text() + caplog.text
    for secret in (HOME_TOKEN, PIER_TOKEN, boards.home.url, boards.pier.url):
        assert secret not in text


# ---------- the Your move feed ----------

def test_your_move_lists_every_board_with_its_board_and_a_named_id(boards, tmp_path):
    cache = your_move(boards, tmp_path)
    asyncio.run(_move_round(cache))
    items = cache.items()
    assert [(i["id"], i["board"]) for i in items] == [("main#4", "main"), ("pier#4", "pier")]
    assert [b["name"] for b in cache.statuses()] == ["main", "pier"] and cache.statuses()[0]["reached"] and cache.statuses()[1]["reached"]


async def _move_round(cache):
    cache._swr.expire()
    cache.items()
    await cache._swr._task


def test_your_move_with_a_silent_board_lists_the_other_and_says_so(boards, tmp_path):
    write_boards(boards, silent_url())
    cache = your_move(boards, tmp_path)
    asyncio.run(_move_round(cache))
    assert [i["id"] for i in cache.items()] == ["main#4"]
    assert status({"boards": cache.statuses()}) == {"main": (True, None), "pier": (False, "no answer")}


def test_your_move_with_one_board_refusing_keeps_the_other_and_with_every_board_down_uses_the_feed(boards, tmp_path):
    boards.pier.mode = "403"
    cache = your_move(boards, tmp_path)
    asyncio.run(_move_round(cache))
    assert [i["id"] for i in cache.items()] == ["main#4"]
    assert status({"boards": cache.statuses()})["pier"] == (False, "refused sign-in")
    cold = your_move(boards, tmp_path / "other")
    boards.home.mode = "500"
    asyncio.run(_move_round(cold))
    assert cold.items() is None      # no board answered: the caller falls back to the feed (which carries the statuses)


# ---------- what the page gets ----------

def test_not_reached_lists_each_board_once_from_both_feeds():
    a = {"boards": [{"name": "main", "reached": True}, {"name": "pier", "reached": False, "reason": "refused sign-in"}]}
    b = {"boards": [{"name": "pier", "reached": False, "reason": "no answer"}, {"name": "dock", "reached": False, "reason": "no token file"}]}
    assert B.not_reached(a, b, {"sessions": {}}, None) == [{"board": "pier", "reason": "refused sign-in"}, {"board": "dock", "reason": "no token file"}]


def test_the_chat_answer_carries_not_reached(tmp_path):
    kw = dict(name="ada", display="Ada", owner="Rowan", sess=None, projects_dir=tmp_path, zone=None, now_ms=0,
              board_doc={"sessions": {}}, cache={})
    assert "notReached" not in CP.assemble(**kw)
    got = CP.assemble(**kw, not_reached=[{"board": "pier", "reason": "no answer"}])
    assert got["notReached"] == [{"board": "pier", "reason": "no answer"}]
