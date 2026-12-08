"""The chat page's Your move strip lists the owner's moves of every board he is a member of, not only the home board's.

One stackshot server is one board: its `GET /client/your-move` lists that board's items alone, so a move on another board (the boards file,
itemref.py) was never in the strip while the home page counted it. yourmove.py now reads the home board and then each other board with that
board's own token and address, and each entry carries `board`.

Held here: the parse of an answer read from another board (a prefixed id kept, a bare one written with the board's name, the answer's own `board`
word taken when it is a well formed name, the home board's entries carrying no `board`); the cache (the home board's items first and then each
other board's, a dev-board item next to a home-board one, each board asked at its own address with its own token and never the home board's, an
id once, a board that does not answer keeping its last good items for ten minutes and then none, the home board failing a failed read, a board
with no token or address left out, no token in the saved file); the strip's id label (the real chatWaitRow of app.js, run in node: an id of another
board names it, a row's `board` with a bare id is put in front, a home row is as before). The client API is a stand-in. All names are invented."""

import asyncio
import json
import time

from sala_web import chatpage as CP
from sala_web import itemref as IR
from sala_web import yourmove as YM
from test_chat_group_words import piece
from test_i18n import needs_node, run_node

HOME_TOKEN = "[masked home token]"
DEV_TOKEN = "[masked dev token]"
HOME_URL = "http://127.0.0.1:1"
DEV_URL = "http://127.0.0.1:2"


def mv(shown, subject="a decision", **kw):
    return {"shown": shown, "subject": subject, "url": f"https://tracker.example.test/{shown}", "ask": "ok?", "updated": 1792800000.0, **kw}


class Stand:
    """The client API of two boards: answers by address, remembers who asked with which token."""

    def __init__(self, home, dev):
        self.answers = {HOME_URL: home, DEV_URL: dev}
        self.calls: list[tuple[str, str]] = []

    def __call__(self, url, token):
        self.calls.append((url, token))
        got = self.answers[url]
        if isinstance(got, BaseException):
            raise got
        return {"items": got}


def make(tmp_path, stand, boards=True, state=False):
    cfg = tmp_path / "cfg"
    cfg.mkdir(exist_ok=True)
    (cfg / "client.token").write_text(HOME_TOKEN + "\n")
    (cfg / "client.url").write_text(HOME_URL + "\n")
    (cfg / "dev.token").write_text(DEV_TOKEN + "\n")
    listed = {"pier": IR.Board("pier", url=DEV_URL, token_file=cfg / "dev.token")} if boards else {}
    return YM.YourMoveCache(cfg / "client.token", cfg / "client.url", (tmp_path / "state" / "your-move.json") if state else None,
                            fetch=stand, boards=lambda: listed)


async def settled(cache):
    cache.items()
    task = cache._swr._task
    if task is not None:
        await task
    return cache.items()


def run(coro):
    return asyncio.run(coro)


# ---------- the parse ----------

def test_a_prefixed_id_of_another_board_is_kept_and_carries_the_board():
    rows = YM.parse({"items": [mv("pier#495")]}, "pier")
    assert rows == [{"id": "pier#495", "subject": "a decision", "url": "https://tracker.example.test/pier#495", "board": "pier"}]


def test_a_bare_id_of_another_board_is_written_with_the_boards_name():
    assert [(r["id"], r["board"]) for r in YM.parse({"items": [mv("s7"), mv("12")]}, "pier")] == [("pier#s7", "pier"), ("pier#12", "pier")]


def test_the_home_boards_entries_carry_no_board_unless_the_answer_names_one():
    rows = YM.parse({"items": [mv("demo#12"), mv("demo#13", board="Board"), mv("demo#14", board="no good!"), mv("demo#15", board=7)]})
    assert [r.get("board") for r in rows] == [None, "board", None, None]


# ---------- the cache ----------

def test_a_dev_board_item_is_in_the_list_next_to_a_home_board_item_each_asked_with_its_own_token(tmp_path):
    stand = Stand([mv("demo#2485", "home move")], [mv("pier#495", "dev move")])
    got = run(settled(make(tmp_path, stand)))
    assert [(r["id"], r.get("board")) for r in got] == [("demo#2485", None), ("pier#495", "pier")]
    assert sorted(stand.calls) == sorted([(HOME_URL, HOME_TOKEN), (DEV_URL, DEV_TOKEN)])   # never the home token to the other board


def test_a_row_of_another_board_carries_its_id_as_the_reference_and_a_home_row_carries_none(tmp_path):
    # the home board's id names the board by whatever name it knows itself by (`harbor#7`, a bare `7`): none of them is a reference
    stand = Stand([mv("harbor#7"), mv("9")], [mv("pier#7"), mv("s3")])
    got = run(settled(make(tmp_path, stand)))
    assert [(r["id"], r.get("ref")) for r in got] == [("harbor#7", None), ("9", None), ("pier#7", "pier#7"), ("pier#s3", "pier#s3")]


def test_without_another_board_the_list_is_the_home_boards_alone(tmp_path):
    stand = Stand([mv("demo#1")], [mv("pier#495")])
    assert [r["id"] for r in run(settled(make(tmp_path, stand, boards=False)))] == ["demo#1"]
    assert stand.calls == [(HOME_URL, HOME_TOKEN)]


def test_an_id_stands_once_and_the_home_boards_row_wins(tmp_path):
    stand = Stand([mv("item#3", "from home")], [mv("item#3", "from dev")])
    got = run(settled(make(tmp_path, stand)))
    assert [(r["id"], r["subject"]) for r in got] == [("item#3", "from home")]


def test_a_board_that_does_not_answer_keeps_its_last_good_items_for_ten_minutes_then_has_none(tmp_path, monkeypatch):
    stand = Stand([mv("demo#1")], [mv("pier#495")])
    cache = make(tmp_path, stand)
    assert [r["id"] for r in run(settled(cache))] == ["demo#1", "pier#495"]
    stand.answers[DEV_URL] = RuntimeError("down")
    cache._swr.expire()
    assert [r["id"] for r in run(settled(cache))] == ["demo#1", "pier#495"]
    real = time.time
    monkeypatch.setattr(YM.time, "time", lambda: real() + YM.STALE_MAX + 5)
    cache._swr.expire()
    assert [r["id"] for r in run(settled(cache))] == ["demo#1"]


def test_the_home_board_failing_is_a_failed_read_even_when_the_other_board_answers(tmp_path):
    stand = Stand(RuntimeError("down"), [mv("pier#495")])
    assert run(settled(make(tmp_path, stand))) is None


def test_a_board_with_no_token_or_no_address_is_left_out_and_the_home_list_stands(tmp_path):
    stand = Stand([mv("demo#1")], [mv("pier#495")])
    cache = make(tmp_path, stand)
    cache.boards = lambda: {"a": IR.Board("a", url=DEV_URL), "b": IR.Board("b", token_file=tmp_path / "cfg" / "dev.token")}
    assert [r["id"] for r in run(settled(cache))] == ["demo#1"]


def test_the_saved_list_carries_the_other_boards_items_and_no_token(tmp_path):
    stand = Stand([mv("demo#1")], [mv("pier#495")])
    run(settled(make(tmp_path, stand, state=True)))
    text = (tmp_path / "state" / "your-move.json").read_text()
    assert "pier#495" in text and HOME_TOKEN not in text and DEV_TOKEN not in text


def test_the_strip_carries_the_board_of_each_row():
    rows = YM.parse({"items": [mv("pier#495")]}, "pier")
    assert CP.waiting({}, rows)[0]["board"] == "pier"
    assert CP.known_items({}, rows)["pier#495"].endswith("pier#495")


# ---------- the strip's id label ----------

ROW = r"""
const el = (tag, attrs, ...kids) => { const n = { tag, ...attrs, kids: [], append(...k) { this.kids.push(...k); } }; n.kids.push(...kids); return n; };
const tx = () => ({});
const chatView = { fresh: new Set() };
const tapRefUrls = new Map();
%(row)s
const label = (w) => { const r = chatWaitRow(w, false), subj = r.wline.kids[0], id = subj.kids.find((k) => k.class === "wait-id"); return id ? id.text : null; };
console.log(JSON.stringify(%(cases)s.map(label)));
"""


@needs_node
def test_the_ids_label_names_the_board_of_the_row():
    cases = [{"id": "pier#495", "subject": "S", "board": "pier"},   # stackshot's own id form: as it is
             {"id": "demo#12", "subject": "S"},                                        # a home row: as before
             {"id": "7", "subject": "S", "board": "pier"},                              # a bare id with the board named: the board in front
             {"id": "pier#7", "subject": "S", "board": "pier"},
             {"id": "pier#7", "subject": ""}]                                           # no subject: the id is the title, not a label
    prog = ROW % {"row": piece(r"function chatWaitRow\(w, tagNew = true\) \{.*?\n\}\n"), "cases": json.dumps(cases)}
    assert run_node(prog) == ["pier#495", "demo#12", "pier#7", "pier#7", None]
