"""An open row names a board item that the request feed does not list (the feed holds only items filed from a hand-off message): the page has the item reader follow it,
so the row closes (why item_done) once the board says the item is over, and stays open when the board says open or cannot be read. Made-up boards and ids."""

from __future__ import annotations

import asyncio

import pytest

from sala_web import chatledger as LG
from sala_web import chatpage as CP
from sala_web import requestitems as RI
from sala_web import tz as TZ
from test_chat_ledger import MIN, NOW, SESSION, ZONE, item, state


@pytest.fixture(autouse=True)
def _no_boards_file(monkeypatch, tmp_path):
    monkeypatch.setenv("SALA_WEB_BOARDS", str(tmp_path / "none.toml"))


def ask(root, text: str, cid: str = "ab12", at: int = NOW) -> None:
    LG.open_web(root, cid, text, at, SESSION, ZONE)


class Reader:
    """A fake `requestitems.fetch_item`: one answer per item number, every call kept."""

    def __init__(self, answers: dict):
        self.answers = answers
        self.calls: list[int] = []

    def __call__(self, url, token, number, locale="en"):
        self.calls.append(number)
        got = self.answers.get(number, {"state": "agents", "title": "a made up item"})
        if isinstance(got, BaseException):
            raise got
        return got


def make(tmp_path, reader, feed=(), home="demo"):
    cfg = tmp_path / "cfg"
    cfg.mkdir(exist_ok=True)
    (cfg / "client.token").write_text("made-up-token\n")
    (cfg / "client.url").write_text("https://board.example.test\n")
    return RI.RequestItemsCache(cfg / "client.token", cfg / "client.url", None, fetch=lambda url, token, hours=24, locale="en": {"items": list(feed)},
                                boards=lambda: {}, home_name=home, read_item=reader)


class Page:
    """The chat page's polls of one cache: `poll()` asks for the items now (and the refresh it starts is awaited), `shown()` is one assemble over them."""

    def __init__(self, tmp_path, cache, now=NOW + 5 * MIN):
        self.root, self.cache, self.now = tmp_path / "state", cache, now

    def shown(self) -> dict:
        return CP.assemble(name=SESSION, display="Ada", owner="Rowan", sess=None, projects_dir=self.root, zone=TZ.zone(), now_ms=self.now, board_doc={"sessions": {}},
                           cache={}, rendered_dir=self.root, requests=self.cache.items(), watch=self.cache.watch, home=self.cache.home_name)

    def refresh(self) -> None:
        """The next read of the board is due now: run it to its end."""
        self.cache._swr._next = 0.0

        async def go():
            self.cache.items()
            task = self.cache._swr._task
            if task is not None:
                await task
        asyncio.run(go())

    def two_polls(self) -> None:
        """Poll, let the feed be read, poll again (the page names the row's item), let the reader follow it, poll once more."""
        self.refresh()
        self.shown()
        self.refresh()
        self.shown()


def settle(tmp_path, reader, text="please look at demo#12", feed=(), home="demo"):
    root = tmp_path / "state"
    ask(root, text)
    page = Page(tmp_path, make(tmp_path, reader, feed, home))
    page.two_polls()
    return root, page


def test_a_row_whose_item_the_feed_does_not_list_closes_when_the_board_says_the_item_is_done(tmp_path):
    reader = Reader({12: {"state": "closed", "title": "a made up item", "updated": NOW / 1000}})
    root, page = settle(tmp_path, reader)
    assert reader.calls == [12]
    assert state(root, NOW + 9 * MIN) == {"o:ab12": ("closed", "item_done")}


def test_a_row_whose_item_the_board_says_is_open_stays_open(tmp_path):
    reader = Reader({12: {"state": "agents", "title": "a made up item"}})
    root, page = settle(tmp_path, reader)
    assert reader.calls == [12]
    assert state(root, NOW + 9 * MIN) == {"o:ab12": ("open", "")}


@pytest.mark.parametrize("exc", [RuntimeError("stackshot unreachable"), TimeoutError(), OSError("down")])
def test_a_board_that_cannot_be_read_leaves_the_row_open_and_the_page_unchanged(tmp_path, exc):
    reader = Reader({12: exc})
    root, page = settle(tmp_path, reader)
    before = page.shown()
    assert reader.calls == [12]
    assert page.shown() == before
    assert state(root, NOW + 9 * MIN) == {"o:ab12": ("open", "")}


def test_a_row_whose_item_the_feed_lists_is_not_read_one_by_one_for_the_ledger(tmp_path):
    root = tmp_path / "state"
    ask(root, "please look at demo#12")
    assert LG.unread_items(root, [], NOW + MIN, ZONE, SESSION) == ["demo#12"]
    assert LG.unread_items(root, [item("demo#12", "m-1", "open")], NOW + MIN, ZONE, SESSION) == []
    assert LG.unread_items(root, None, NOW + MIN, ZONE, SESSION) == []


def test_a_row_with_no_item_or_one_with_no_board_is_never_looked_up(tmp_path):
    root = tmp_path / "state"
    ask(root, "no item named here", "aa01")
    ask(root, "please look at 7", "aa02")
    ask(root, "please look at demo#3", "aa03")
    assert LG.unread_items(root, [], NOW + MIN, ZONE, SESSION) == ["demo#3"]
    root = tmp_path / "other"
    ask(root, "no item named here", "aa01")
    ask(root, "please look at 7", "aa02")
    assert LG.unread_items(root, [], NOW + MIN, ZONE, SESSION) == []


def test_only_the_cap_of_items_is_looked_up_per_poll(tmp_path):
    root = tmp_path / "state"
    for n in range(1, 9):
        ask(root, f"please look at demo#{n}", f"ab{n:02d}", NOW + n)
    got = LG.unread_items(root, [], NOW + MIN, ZONE, SESSION)
    assert got == [f"demo#{n}" for n in range(1, LG.UNREAD_MAX + 1)] and len(got) == 5
    assert len(LG.unread_items(root, [], NOW + MIN, ZONE, SESSION, cap=2)) == 2


def test_a_closed_row_is_not_asked_for_again_and_its_item_is_not_read_again(tmp_path):
    reader = Reader({12: {"state": "closed", "title": "a made up item", "updated": NOW / 1000}})
    root, page = settle(tmp_path, reader)
    assert state(root, NOW + 9 * MIN) == {"o:ab12": ("closed", "item_done")}
    assert LG.unread_items(root, [], NOW + 9 * MIN, ZONE, SESSION) == []        # the row is closed: nothing to follow
    page.cache._watch.clear()                                          # what the page asks is all the reader follows
    page.two_polls()
    assert reader.calls == [12]


def test_only_the_pages_own_session_rows_are_looked_up(tmp_path):
    root = tmp_path / "state"
    LG.open_web(root, "ab12", "please look at demo#12", NOW, "chat-other", ZONE)
    assert LG.unread_items(root, [], NOW + MIN, ZONE, SESSION) == []
    assert LG.unread_items(root, [], NOW + MIN, ZONE, "chat-other") == ["demo#12"]


def test_a_row_whose_item_is_a_short_letter_id_is_looked_up_by_its_boards_long_id(tmp_path):
    root = tmp_path / "state"
    ask(root, "please look at s12")
    assert LG.unread_items(root, [], NOW + MIN, ZONE, SESSION, home="stage") == ["stage#12"]
    assert LG.unread_items(root, [item("stage#12", "m-1", "open")], NOW + MIN, ZONE, SESSION, home="stage") == []


def test_a_short_letter_id_of_a_listed_board_is_looked_up_by_that_boards_name(tmp_path, monkeypatch):
    boards = tmp_path / "boards.toml"
    boards.write_text('[boards.demo-b]\nurl = "https://b.example.test"\nletters = ["q"]\n[boards.zeta]\nurl = "https://z.example.test"\n')
    monkeypatch.setenv("SALA_WEB_BOARDS", str(boards))
    root = tmp_path / "state"
    ask(root, "please look at q5", "aa01", NOW + 1)
    ask(root, "please look at z6", "aa02", NOW + 2)
    ask(root, "please look at s7", "aa03", NOW + 3)
    ask(root, "please look at d8", "aa04", NOW + 4)
    assert LG.unread_items(root, [], NOW + MIN, ZONE, SESSION, home="stage") == ["demo-b#5", "zeta#6", "stage#7", "demo-b#8"]


def test_a_short_id_of_no_board_and_a_bare_number_are_never_looked_up(tmp_path):
    root = tmp_path / "state"
    ask(root, "please look at x9", "aa01")
    ask(root, "please look at 7", "aa02")
    ask(root, "please look at s8", "aa03")
    assert LG.unread_items(root, [], NOW + MIN, ZONE, SESSION, home="stage") == ["stage#8"]
    assert LG.unread_items(root, [], NOW + MIN, ZONE, SESSION) == []      # no board named s, no home name: nothing to ask


def test_a_row_typed_as_a_short_id_closes_when_the_board_says_its_item_is_done(tmp_path):
    reader = Reader({12: {"state": "closed", "title": "a made up item", "updated": NOW / 1000}})
    root, page = settle(tmp_path, reader, text="please look at s12", home="stage")
    assert reader.calls == [12]
    assert state(root, NOW + 9 * MIN) == {"o:ab12": ("closed", "item_done")}


def test_a_row_typed_as_a_short_id_stays_open_while_its_item_is_open(tmp_path):
    reader = Reader({12: {"state": "agents", "title": "a made up item"}})
    root, page = settle(tmp_path, reader, text="please look at s12", home="stage")
    assert reader.calls == [12]
    assert state(root, NOW + 9 * MIN) == {"o:ab12": ("open", "")}


def test_a_cache_built_fresh_follows_the_open_rows_items_with_no_page_poll_and_the_row_stays_hidden_on_the_owners_move(tmp_path):
    root = tmp_path / "state"
    ask(root, "please look at demo#12")
    reader = Reader({12: {"state": "your-move", "title": "a made up item"}})
    cache = make(tmp_path, reader)
    cache.seed = lambda: LG.unread_items(root, [], NOW + MIN, ZONE, None, home="demo")
    page = Page(tmp_path, cache)
    page.refresh()      # the first read: no page has named the item yet (a restart)
    assert [(it["id"], it["phase"]) for it in cache.items()] == [("demo#12", "your-move")]
    assert page.shown()["motion"] == [] and reader.calls == [12]
    plain = make(tmp_path, Reader({12: {"state": "your-move", "title": "a made up item"}}))      # with no seed the first read has no entry: the page draws nothing from the ledger either
    Page(tmp_path, plain).refresh()
    assert plain.items() == [] and Page(tmp_path, plain).shown()["motion"] == []
