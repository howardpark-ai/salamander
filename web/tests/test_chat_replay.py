"""The ledger replay (chatreplay.py, web/tools/ledger_replay.py): it rebuilds from the record and the delivered log which requests have had a reply drawn, and
lists the rows of the ledger that disagree. The record, the delivered log and the ledger here are made up, in the real shapes; each test writes under its own
tmp_path."""

from __future__ import annotations

import datetime
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from sala_web import chatcapture as CC
from sala_web import chatledger as LG
from sala_web import chatrecord as RC
from sala_web import chatrendered as CR
from sala_web import chatreplay as RP
from test_chat_capture import human, peer, put, reply
from test_chat_ledger import item, two_prompts_one_plain_answer

ZONE = ZoneInfo("Europe/Berlin")
NOW = int(datetime.datetime(2026, 10, 14, 12, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)
DAY = RC.day_of(NOW, ZONE)
MIN = 60_000
S = 1000
SESSION = "chat-x"
TOOL = Path(__file__).resolve().parent.parent / "tools" / "ledger_replay.py"


@pytest.fixture(autouse=True)
def _session(monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", SESSION)


def drawn(root: Path, uuid: str, ms: int) -> None:
    CR.record(root, SESSION, [{"id": uuid, "kind": "assistant", "text": "a made up reply"}], ZONE, now=ms / 1000)


def run(root: Path) -> dict:
    return RP.replay(root, DAY, ZONE)


def real_shapes(tmp_path: Path) -> Path:
    """A day the way the real one went: a question answered by a reply written twice (the second drawn); two quoted fragments typed in one turn, answered the same
    way; a peer exchange between; a question whose reply was never drawn; a question still waiting for its reply."""
    root = tmp_path / "state"
    t = tmp_path / "t.jsonl"
    put(t, [human("h1", "a made up question", NOW), reply("r1", "plain", NOW + 20 * S), reply("r2", "labelled", NOW + 29 * S),
            human("h2", "> a made up quote\nwhy?", NOW + 5 * MIN), human("h3", "> another made up quote\nand that too", NOW + 5 * MIN + 30 * S),
            reply("r3", "plain", NOW + 7 * MIN), reply("r4", "labelled", NOW + 7 * MIN + 9 * S),
            peer("n1", "Another Claude session sent a message:\nfrom: peer-one\nplain words", NOW + 8 * MIN), reply("rp", "ack", NOW + 8 * MIN + 10 * S),
            human("h4", "a made up question nobody saw the answer to", NOW + 10 * MIN), reply("r5", "never drawn", NOW + 11 * MIN),
            human("h5", "a made up question still waiting", NOW + 20 * MIN)], "w")
    CC.Watcher(root, now=lambda: NOW / 1000 + 25 * 60).tick(t, ZONE)
    drawn(root, "r2", NOW + 40 * S)
    drawn(root, "r4", NOW + 8 * MIN)
    drawn(root, "rp", NOW + 9 * MIN)
    LG.settle(root, NOW + 25 * MIN, ZONE)
    return root


def test_a_ledger_fed_by_the_real_path_has_no_disagreement(tmp_path):
    root = real_shapes(tmp_path)
    got = run(root)
    assert (got["rows"], got["open"]) == (5, 1)
    assert got["open_but_answered"] == [] and got["closed_but_unanswered"] == [] and got["unjoined"] == 0
    assert RP.main(["--state-dir", str(root), "--day", DAY, "--zone", "Europe/Berlin"]) == 0


def test_a_row_left_open_after_its_reply_was_drawn_is_listed(tmp_path):
    root = real_shapes(tmp_path)
    LG.append(root, [LG.event("open", "p:" + "h-lost", NOW + 12 * MIN, src="terminal", session=SESSION)], ZONE)       # a row with no record line: unjoined, not a disagreement
    RC.append(root, [RC.event("prompt", "p:h6", NOW + 13 * MIN, "a made up question"), RC.event("delivery", "d:r6", NOW + 14 * MIN, "reply", to="human")], ZONE)
    drawn(root, "r6", NOW + 15 * MIN)
    LG.append(root, [LG.event("open", "p:h6", NOW + 13 * MIN, src="terminal", session=SESSION)], ZONE)             # the ledger was never told the reply was drawn
    got = run(root)
    assert got["open_but_answered"] == ["p:h6"] and got["unjoined"] == 1


def test_a_row_closed_as_rendered_with_no_reply_drawn_is_listed(tmp_path):
    root = real_shapes(tmp_path)
    LG.append(root, [LG.event("close", "p:h5", NOW + 21 * MIN, why="rendered", by="d:nothing")], ZONE)
    assert run(root)["closed_but_unanswered"] == ["p:h5"]


def test_a_row_closed_by_a_click_or_its_item_is_no_disagreement(tmp_path):
    root = real_shapes(tmp_path)
    LG.append(root, [LG.event("close", "p:h5", NOW + 21 * MIN, why="click"), LG.event("close", "p:h4", NOW + 21 * MIN, why="item_done")], ZONE)
    got = run(root)
    assert got["closed_but_unanswered"] == [] and got["open_but_answered"] == []


def test_the_oracle_does_not_use_the_ledgers_own_rule(tmp_path):
    rec = [RC.event("prompt", "p:a", 1000, "x"), RC.event("delivery", "d:r1", 2000, "x", to="human"), RC.event("delivery", "d:r2", 3000, "x", to="human"),
           RC.event("prompt", "p:b", 4000, "x"), RC.event("delivery", "d:r3", 5000, "x", to="peer"), RC.event("delivery", "d:r4", 6000, "x", to="human")]
    assert RP.answered(rec, {"r2": 1.0}) == {"p:a": "d:r2"}
    assert RP.answered(rec, {"r3": 1.0}) == {}                       # a reply to a peer answers nobody
    assert RP.answered(rec, {"r4": 1.0}) == {"p:b": "d:r4"}          # and a drawn reply of a later turn does not answer an earlier one
    assert RP.answered(rec, {"r1": 1.0, "r4": 1.0}) == {"p:a": "d:r1", "p:b": "d:r4"}


def test_an_open_row_after_which_the_page_drew_a_line_the_record_does_not_hold_is_told_apart(tmp_path):
    root = real_shapes(tmp_path)
    drawn(root, "a-midturn-text", NOW + 21 * MIN)           # the session wrote words in the middle of a turn: no delivery, but drawn
    got = run(root)
    assert got["open_unanswered_with_unrecorded_draw"] == ["p:h5"]
    assert got["open_but_answered"] == []


def test_the_command_prints_counts_and_ids_and_no_text(tmp_path):
    root = real_shapes(tmp_path)
    LG.append(root, [LG.event("close", "p:h5", NOW + 21 * MIN, why="rendered", by="d:nothing")], ZONE)
    out = subprocess.run([sys.executable, str(TOOL), "--state-dir", str(root), "--day", DAY, "--zone", "Europe/Berlin"], capture_output=True, text=True, timeout=60)
    assert out.returncode == 1, out.stderr
    assert f"day {DAY}: rows 5" in out.stdout and "closed_but_unanswered: 1  [p:h5]" in out.stdout and "open_but_answered: 0" in out.stdout
    assert "made up" not in out.stdout


def test_a_day_with_no_record_is_reported(tmp_path, capsys):
    assert RP.main(["--state-dir", str(tmp_path)]) == 2
    assert "no chat record" in capsys.readouterr().err


def test_replay_does_not_call_a_reopened_row_open_but_answered(tmp_path):
    lines, links = two_prompts_one_plain_answer(tmp_path)
    t = NOW + 7 * MIN + 24_000        # the plain reply that closed the row first
    LG.sync_items(tmp_path, lines, links, [item("demo-a#7", "m-1f2e3d4c")], NOW + 12 * MIN, ZONE)
    evs = LG.events(tmp_path, NOW + 13 * MIN, zone=ZONE)
    rec = RC.events_between(tmp_path, RC.day_of(NOW - 3 * RC.DAY_MS, ZONE), RC.day_of(NOW + 13 * MIN, ZONE))
    res = RP.compare(rec, evs, {"r1": (t + 5_000) / 1000})
    assert res["open_but_answered"] == []
