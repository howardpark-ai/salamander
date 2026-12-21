"""The waiting rows say what is owed and the session's open prompts with no board item are ONE row.

The day this came from: three open prompts about one topic each drew a row titled with the opening words of the quick `[pre-answer]` reply that came back
("Got it.", "OK.", "Not finished yet."), so the band showed three rows that said nothing. Held here:
  - a row is titled by its board item, else by his own words, and by the reply's first clause only when his words are empty (never a one-word acknowledgement);
  - the open prompts of the session with no item that are being worked are ONE row: the newest prompt's title, `n` the count, `sent` the oldest one's time;
  - an answered prompt leaves the count, the last one takes the row with it, and a row with an item stays its own row.
All names and texts are invented; ledger rows are read through the ledger itself."""

from __future__ import annotations

import datetime
from zoneinfo import ZoneInfo

import pytest

from sala_web import chatledger as LG
from sala_web import chatrecord as RC
from sala_web import panelrows as PR

ZONE = ZoneInfo("Europe/Berlin")
NOW = int(datetime.datetime(2026, 10, 14, 12, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)
MIN = 60_000
SESSION = "chat-x"


@pytest.fixture(autouse=True)
def _session(monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", SESSION)


def prompt(uuid, ms, text):
    return RC.event("prompt", "p:" + uuid, ms, text)


def said(uuid, ms, text):
    return RC.event("delivery", "d:" + uuid, ms, text, to="human", addresses=[])


def build(root, prompts, replies=()):
    RC.append(root, [*prompts, *replies], ZONE)
    LG.open_from_record(root, list(prompts), SESSION, ZONE, max(p["ts"] for p in prompts))


def panel(root, at, items=None, lines=()):
    opened = LG.open_rows(root, at, ZONE)
    ids = [i for r in opened for i in (r["id"], *r["aliases"])]
    return PR.compute(list(lines), [], items, opened, {}, summaries=LG.summaries(root, ids, at, ZONE))


def three(tmp_path):
    ps = [prompt("a1", NOW, "check the demo build for the nightly run"), prompt("a2", NOW + 3 * MIN, "also compare the demo build with last week"),
          prompt("a3", NOW + 6 * MIN, "and list what changed in the demo build")]
    rs = [said("r1", NOW + MIN, "[pre-answer] Got it."), said("r2", NOW + 4 * MIN, "[pre-answer] OK."), said("r3", NOW + 7 * MIN, "[pre-answer] Not finished yet.")]
    build(tmp_path, ps, rs)
    return NOW + 8 * MIN


def test_three_prompts_with_one_word_replies_are_one_row_titled_by_the_newest_prompt(tmp_path):
    at = three(tmp_path)
    got = panel(tmp_path, at)
    assert len(got) == 1
    row = got[0]
    assert row["text"] == "and list what changed in the demo build" and row["n"] == 3
    assert row["sent"] == NOW // 1000 and row["mid"] == "a3"      # the oldest open prompt's age; a press goes to the newest prompt
    assert not any(w in row["text"] for w in ("Got it", "OK.", "Not finished"))


def test_a_one_word_reply_is_never_a_title():
    row = {"id": "p:a1", "aliases": [], "pts": NOW, "t": "check the demo build", "item": "", "session": SESSION}
    assert PR.compute([], [], None, [row], {}, summaries={"p:a1": "OK."})[0]["text"] == "check the demo build"


def test_a_long_prompt_is_cut_the_way_a_reply_head_is():
    long = " ".join(["word"] * 40)
    row = {"id": "p:a1", "aliases": [], "pts": NOW, "t": long[:80], "item": "", "session": SESSION}
    text = PR.compute([], [], None, [row], {})[0]["text"]
    assert len(text) <= 61 and text.endswith("\u2026") and "n" not in PR.compute([], [], None, [row], {})[0]


def test_the_reply_is_the_last_fallback_when_his_words_are_empty():
    row = {"id": "p:a1", "aliases": [], "pts": NOW, "t": "", "item": "", "session": SESSION}
    assert PR.compute([], [], None, [row], {"p:a1": "kept words"})[0]["text"] == "kept words"
    assert PR.compute([], [], None, [row], {}, summaries={"p:a1": "Started the check."})[0]["text"] == "Started the check."


def test_an_answered_prompt_leaves_the_count_and_the_last_one_takes_the_row(tmp_path):
    at = three(tmp_path)
    RC.append(tmp_path, [said("r9", at, "[result] The demo build passes.")], ZONE)
    LG.on_rendered(tmp_path, ["r9"], at + MIN, ZONE)
    left = panel(tmp_path, at + 2 * MIN)      # the result answers the turn of the newest prompt only: two stay open
    assert len(left) == 1 and left[0]["n"] == 2 and left[0]["text"] == "also compare the demo build with last week"
    ps = [prompt("b1", NOW, "first ask"), prompt("b2", NOW + MIN, "second ask")]
    root = tmp_path / "two"
    root.mkdir()
    build(root, ps)
    LG.append(root, [LG.event("close", "p:b1", NOW + 2 * MIN, why="click")], ZONE)
    one = panel(root, NOW + 3 * MIN)
    assert [(r["text"], r.get("n")) for r in one] == [("second ask", None)]      # a single prompt is a plain row, no count


def test_a_row_with_a_board_item_keeps_the_item_title_and_stays_its_own_row():
    item = {"id": "demo#7", "title": "Item seven", "state": "open", "message_id": "m-7", "asked_at": NOW // 1000, "progress_at": None, "mover": "build-agent", "url": "", "progress": ""}
    linked = {"id": "p:a1", "aliases": [], "pts": NOW, "t": "first ask", "item": "demo#7", "session": SESSION}
    loose = [{"id": f"p:b{i}", "aliases": [], "pts": NOW + i * MIN, "t": f"loose ask {i}", "item": "", "session": SESSION} for i in (1, 2)]
    got = PR.compute([], [], [item], [linked, *loose], {}, summaries={"p:a1": "OK."})
    assert sorted((r["text"], r.get("n")) for r in got) == [("Item seven", None), ("loose ask 2", 2)]


def test_a_row_that_waits_on_a_reply_is_not_folded_into_the_one_row():
    lines = [{"text": "ready ask", "state": "answer-ready", "why": "", "sent": NOW // 1000 - 60, "mid": "c1", "answer": "d:x"}]
    rows = [{"id": "p:c1", "aliases": [], "pts": NOW - 60_000, "t": "ready ask", "item": "", "session": SESSION},
            {"id": "p:c2", "aliases": [], "pts": NOW, "t": "plain ask", "item": "", "session": SESSION}]
    got = PR.compute(lines, [((), False)], None, rows, {})
    assert sorted((r["text"], r["state"]) for r in got) == [("plain ask", "working"), ("ready ask", "answer-ready")]
