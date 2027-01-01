"""The chat's matters (chatmatters.py): one row for one message of the owner's with the exchange up to the real answer,
derived from the chat store, the promise records, the board writes the session's transcript shows and the board's items.
All names, items and words are invented."""

import json
import shutil
from datetime import UTC, datetime

import pytest

from sala_web import board as B
from sala_web import chatmatters as CM
from sala_web import chatpage as CP
from sala_web import chatstore as CS
from sala_web import outbox as OB
from sala_web import promises as PM

NAME = "demo-chat"
HOME = "quay"
WEB = "https://board.example.test"
BOARDS = {HOME: WEB}
MIN = 60_000
T = 1_800_000_000_000      # the first message; NOW is an hour later, the same day in UTC
NOW = T + 60 * MIN


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    monkeypatch.setattr(CS, "ROLL_DAYS", 10 ** 6)      # the lines are written at fixed dates
    monkeypatch.setattr(CS, "SIDE_DAYS", 10 ** 6)
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.fixture
def root(tmp_path):
    d = tmp_path / "state"
    d.mkdir()
    return d


def ask(root, text, at):
    return CS.write_input(root, NAME, text, "hook-prompt", ts_ms=at)


def reply(root, at, text, *records):
    """A turn's final reply; `records` are the promises it answers."""
    marker = "" if not records else " <!-- kept:" + ",".join("q:" + r for r in records) + " -->"
    rid = CS.write_reply(root, NAME, text + marker, ts_ms=at)
    CS.write_turn_end(root, NAME, ts_ms=at + 1000)
    return rid


def close(root, record, at, by):
    path = next(p for p, r in PM.open_of(root, NAME) if r["id"] == record)
    assert PM.close(root, path, PM.SHOWN, at, by)


def item(number, state="agents", **kw):
    return {"id": f"{HOME}#{number}", "subject": f"Lamp {number}", "url": f"{WEB}/items/{number}", "needs": [],
            "waiting": state == "your-move", "held": state == "waiting", "list": state,
            "mover": {"kind": "session", "who": "quay-lead"}, "next": "quay-lead: wire it", **kw}


def feed(*items):
    return {"sessions": {"quay-lead": {"items": list(items)}}}


def stamp(at):
    return datetime.fromtimestamp(at / 1000, UTC).isoformat()


def call(tool, at, result, ident="toolu_1", inp=None, **result_extra):
    """The two transcript lines of one tool call and its answer."""
    use = {"type": "tool_use", "id": ident, "name": tool, "input": inp or {}}
    answer = {"type": "tool_result", "tool_use_id": ident, "content": result, **result_extra}
    return [{"type": "assistant", "timestamp": stamp(at - 1000), "message": {"content": [use]}},
            {"type": "user", "timestamp": stamp(at), "message": {"content": [answer]}}]


def transcript(path, *lines):
    path.write_text("".join(json.dumps(d) + "\n" for pair in lines for d in pair), "utf-8")
    return path


def read(matters, root, *, path=None, board=None, now=NOW, running=False, lost=(), way=(), read_item=lambda i: None):
    panel = CP.panel(root, NAME, None, root / "projects", "Rowan", now, {})
    return matters.doc(root=root, name=NAME, transcript=path, board_doc=board or feed(), panel=panel,
                       on_the_way=set(way), lost=set(lost), running=running, boards=BOARDS, home=HOME,
                       read_item=read_item, now_ms=now, zone=UTC)


def matters():
    return CM.Matters(spawn=lambda work: work())


def test_an_item_is_named_by_its_board_or_its_page_and_never_by_a_bare_number():
    older, other = "board", "pier"
    # a letter straight after the number still ends it
    text = (f"See {HOME}#12号, {older}#13, [the lamp]({WEB}/items/14), "
            f"{other}#3 and #15; {HOME}#12 again.")
    assert CM.mentioned(text, BOARDS, HOME) == ["quay#12", "quay#13", "quay#14"]


def test_the_transcript_shows_the_writes_the_board_accepted():
    pending = {}
    lines = [
        *call("mcp__stackshot__create", T, f"created [quay#12]({WEB}/items/12) — it is being published", "a"),
        *call("mcp__portal__portal_codemode_execute", T + 1000, json.dumps({"result": "updated quay#13.\nmore"}), "b",
              {"code": "await codemode.stackshot_update({})"}),
        *call("mcp__stackshot__message", T + 2000,
              "message id m-0a1b2c3d\nrequest item quay#14 filed for this request, moved by quay-lead", "c"),
        *call("mcp__stackshot__update", T + 3000, "updated quay#15.", "d", is_error=True),
        *call("mcp__stackshot__update", T + 4000, "Refused: name a step. Nothing was written.", "e"),
        *call("mcp__stackshot__get", T + 5000, "updated quay#16.", "f"),
    ]
    got = CM.writes_in([json.dumps(d).encode() for d in lines], pending)
    assert got == [(T, "quay#12"), (T + 1000, "quay#13"), (T + 2000, "quay#14")] and not pending


def test_a_matter_goes_from_preparing_to_working_to_done_and_takes_his_later_message_inside(root, tmp_path):
    keeper = matters()
    first = ask(root, "Fix the harbor lamp", T)
    promised = reply(root, T + MIN, "[pre-answer] On it.")
    got = read(keeper, root)
    assert [(r["id"], r["state"], r["text"]) for r in got["open"]] == [(first, "preparing", "Fix the harbor lamp")]

    path = transcript(tmp_path / "t.jsonl", call("mcp__stackshot__create", T + 2 * MIN, "created quay#12."))
    answered = reply(root, T + 3 * MIN, "[answer] Filed; the lead has it.", promised)
    close(root, promised, T + 3 * MIN, answered)
    got = read(keeper, root, path=path, board=feed(item(12)))
    (row,) = got["open"]
    assert row["state"] == "working" and row["item"] == {"id": "quay#12", "label": "#12", "url": f"{WEB}/items/12"}
    assert row["items"][0]["who"] == "quay-lead" and row["items"][0]["next"] == "quay-lead: wire it"
    assert row["answer"]["head"] == "Filed; the lead has it." and row["answer"]["interim"] is False

    asked = "Is the lamp wired yet?\n" + "and if not, say when. " * 9
    later = ask(root, asked, T + 4 * MIN)
    reply(root, T + 5 * MIN, "Not yet: quay#12 is being wired.")
    got = read(keeper, root, path=path, board=feed(item(12)))
    assert [r["id"] for r in got["open"]] == [first] and [m["id"] for m in got["open"][0]["later"]] == [later]
    assert got["open"][0]["later"][0]["text"] == asked.strip()      # the whole message, not its title

    done = {"state": "done", "subject": "Lamp 12", "url": f"{WEB}/items/12", "who": "", "done_at": T + 6 * MIN}
    read(keeper, root, path=path, read_item=lambda i: done)      # gone from the feed: read in the background
    got = read(keeper, root, path=path, read_item=lambda i: done)
    assert not got["open"] and [r["id"] for r in got["done"]] == [first]
    assert read(keeper, root, path=path, now=NOW + 24 * 60 * MIN) is None      # yesterday's is not listed


def test_what_the_transcript_showed_is_kept_when_the_session_starts_a_new_one(root, tmp_path):
    ask(root, "Order the lamp glass", T)
    reply(root, T + 2 * MIN, "Filed.")
    path = transcript(tmp_path / "old.jsonl", call("mcp__stackshot__create", T + MIN, "created quay#12."))
    read(matters(), root, path=path, board=feed(item(12, "waiting")))
    got = read(matters(), root, path=tmp_path / "new.jsonl", board=feed(item(12, "waiting")))
    assert [r["state"] for r in got["waiting"]] == ["waiting"]


def test_a_write_in_a_turn_that_read_no_message_of_his_belongs_to_none(root, tmp_path):
    ask(root, "What time is high tide?", T)
    reply(root, T + MIN, "At nine.")
    path = transcript(tmp_path / "t.jsonl", call("mcp__stackshot__create", T + 5 * MIN, "created quay#12."))
    assert read(matters(), root, path=path, board=feed(item(12))) is None


def test_a_write_older_than_the_chat_window_is_under_no_message(root, tmp_path):
    ask(root, "Fix the harbor lamp", T)
    reply(root, T + 2 * MIN, "Filed.")
    path = transcript(tmp_path / "t.jsonl",
                      call("mcp__stackshot__create", T - 60 * MIN, "created quay#11.", "a"),
                      call("mcp__stackshot__create", T + MIN, "created quay#12.", "b"))
    (row,) = read(matters(), root, path=path, board=feed(item(11), item(12)))["open"]
    assert [i["id"] for i in row["items"]] == ["quay#12"]


def test_an_item_that_is_his_move_is_left_to_the_top_bar(root):
    ask(root, "Pick the lamp colour", T)
    reply(root, T + MIN, "Yours to pick: quay#12.")
    assert read(matters(), root, board=feed(item(12, "your-move"))) is None


def test_a_message_naming_items_of_two_matters_stays_its_own(root):
    ask(root, "Lamp one", T)
    reply(root, T + MIN, "quay#1 is open.")
    ask(root, "Lamp two", T + 2 * MIN)
    reply(root, T + 3 * MIN, "quay#2 is open.")
    ask(root, "Status of everything?", T + 4 * MIN)
    reply(root, T + 5 * MIN, "quay#1 and quay#2 are open.")
    got = read(matters(), root, board=feed(item(1), item(2)))
    assert [(r["text"], r["later"]) for r in got["open"]] == [("Lamp two", []), ("Lamp one", [])]


def test_an_unanswered_message_is_preparing_only_while_its_turn_runs(root):
    mine = ask(root, "Check the pier light", T)
    got = read(matters(), root, running=True)
    assert [(r["id"], r["state"]) for r in got["open"]] == [(mine, "preparing")]
    assert read(matters(), root) is None
    CS.write_turn_end(root, NAME, ts_ms=T + MIN)
    assert read(matters(), root, running=True) is None


def test_a_message_that_did_not_get_through_says_so_and_a_cancelled_one_is_gone(root):
    line = CS.write_input(root, NAME, "Buy a new bulb", "web", ts_ms=T)
    got = read(matters(), root, lost=[line])
    assert [r["state"] for r in got["open"]] == ["undelivered"]
    CS.append(root, NAME, frm="user", to=NAME, kind="void", ref=line, src="web", ts_ms=T + MIN)
    assert read(matters(), root, lost=[line]) is None


def test_the_outbox_says_which_lines_are_on_their_way_and_which_were_lost(tmp_path):
    box = OB.Outbox(tmp_path / "outbox")
    waiting, _ = box.add(NAME, "one", [], "c1", "r:demo-chat:1")
    failed, _ = box.add(NAME, "two", [], "c2", "r:demo-chat:2")
    box.update(NAME, failed["id"], state=OB.FAILED)
    assert box.line_states(NAME) == ({"r:demo-chat:1"}, {"r:demo-chat:2"})


def test_the_board_feed_carries_an_items_next_step():
    listed = {"shown": "quay#1", "subject": "Lamp", "next": "- quay-lead: wire it\n- quay-lead: test it"}
    got = B.parse_items({"items": [listed, {"shown": "quay#2"}]}, WEB)
    assert [i.get("next") for i in got] == ["quay-lead: wire it", None]
