"""A reply labelled [pre-answer] never closes a row of the "Waiting for an answer" panel, and a row says what is owed (his own words), the reply's first clause only as the last fallback.

The day this came from: four requests with no board item were each answered by a first reply that promised a result, and the first reply closed each row, so the
panel did not list what was still owed. Held here: a drawn pre-answer keeps a row with no item open (through on_rendered and through settle), the later result
reply of the same turn closes it, his click still closes it, the four rows of that day (invented words) stay open until their results, and the row text is the
first clause of the pre-answer, cut at a word, never his prompt. All names and texts are invented."""

from __future__ import annotations

import datetime
from zoneinfo import ZoneInfo

import pytest

from sala_web import chatledger as LG
from sala_web import chatrecord as RC
from sala_web import chatrendered as CR
from sala_web import panelrows as PR
from sala_web import stripproject as SP

ZONE = ZoneInfo("Europe/Berlin")
NOW = int(datetime.datetime(2026, 10, 14, 12, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)
MIN = 60_000
SESSION = "chat-x"


@pytest.fixture(autouse=True)
def _session(monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", SESSION)


def rec(root, *events):
    RC.append(root, list(events), ZONE)


def prompt(uuid, ms, text="a made up request"):
    return RC.event("prompt", "p:" + uuid, ms, text)


def said(uuid, ms, text):
    return RC.event("delivery", "d:" + uuid, ms, text, to="human", addresses=[])


def state(root, at=NOW + 90 * MIN):
    return {r["id"]: (r["state"], r["why"]) for r in LG.rows(root, at, zone=ZONE)}


def opened(root, *prompts):
    LG.open_from_record(root, list(prompts), SESSION, ZONE, max(p["ts"] for p in prompts))


def ko(*codes):
    return "".join(chr(c) for c in codes)


def test_a_pre_answer_drawn_keeps_a_row_with_no_item_open_and_the_result_closes_it(tmp_path):
    rec(tmp_path, prompt("u1", NOW), said("r1", NOW + MIN, "[pre-answer] I will send the result by 12:30."))
    opened(tmp_path, prompt("u1", NOW))
    assert LG.on_rendered(tmp_path, ["r1"], NOW + 2 * MIN, ZONE) == 0
    assert state(tmp_path) == {"p:u1": ("open", "")}
    rec(tmp_path, said("r2", NOW + 30 * MIN, "[result 12:30] The demo build passes."))
    assert LG.on_rendered(tmp_path, ["r2"], NOW + 31 * MIN, ZONE) == 1
    assert state(tmp_path) == {"p:u1": ("closed", "rendered")}


def test_settle_keeps_the_row_too_when_the_pre_answer_was_drawn_before_capture_met_it(tmp_path):
    rec(tmp_path, prompt("u1", NOW), said("r1", NOW + MIN, "[pre-answer] Checking."))
    opened(tmp_path, prompt("u1", NOW))
    CR.record(tmp_path, SESSION, [{"id": "r1", "kind": "assistant", "text": "Checking."}], ZONE, now=(NOW + 2 * MIN) / 1000)
    assert LG.settle(tmp_path, NOW + 3 * MIN, ZONE) == 0
    assert state(tmp_path) == {"p:u1": ("open", "")}


def test_his_click_closes_a_row_a_pre_answer_kept_open(tmp_path):
    rec(tmp_path, prompt("u1", NOW), said("r1", NOW + MIN, "[pre-answer] Checking."))
    opened(tmp_path, prompt("u1", NOW))
    LG.on_rendered(tmp_path, ["r1"], NOW + 2 * MIN, ZONE)
    assert LG.close_for_delivery(tmp_path, "d:r1", "click", NOW + 3 * MIN, ZONE) == 1
    assert state(tmp_path) == {"p:u1": ("closed", "click")}


def test_the_four_rows_of_the_day_stay_listed_until_their_results(tmp_path):
    # two requests answered together, then two more, each first reply a promise labelled [pre-answer]; none has a board item
    rec(tmp_path, prompt("a1", NOW), prompt("a2", NOW + MIN), said("r1", NOW + 8 * MIN, "[pre-answer] Both are started. I will report at 12:40."),
        prompt("a3", NOW + 9 * MIN), said("r2", NOW + 10 * MIN, "[pre-answer] Third one is started."),
        prompt("a4", NOW + 11 * MIN), said("r3", NOW + 12 * MIN, "[pre-answer] Fourth one is started."))
    opened(tmp_path, prompt("a1", NOW), prompt("a2", NOW + MIN), prompt("a3", NOW + 9 * MIN), prompt("a4", NOW + 11 * MIN))
    LG.on_rendered(tmp_path, ["r1", "r2", "r3"], NOW + 13 * MIN, ZONE)
    assert set(state(tmp_path).values()) == {("open", "")} and len(state(tmp_path)) == 4
    rec(tmp_path, said("r4", NOW + 40 * MIN, "[result 12:40] All four are done."))
    LG.on_rendered(tmp_path, ["r4"], NOW + 41 * MIN, ZONE)
    assert state(tmp_path)["p:a4"] == ("closed", "rendered") and state(tmp_path)["p:a3"] == ("open", "")      # the result answers the turn it was written in


def test_a_plain_answer_still_closes_its_row(tmp_path):
    rec(tmp_path, prompt("u1", NOW), said("r1", NOW + MIN, "[answer] Done."))
    opened(tmp_path, prompt("u1", NOW))
    LG.on_rendered(tmp_path, ["r1"], NOW + 2 * MIN, ZONE)
    assert state(tmp_path) == {"p:u1": ("closed", "rendered")}


# ── the row's one line ───────────────────────────────────────────────────────
def test_the_summary_is_the_first_clause_of_the_pre_answer_cut_at_a_word():
    got = LG.clause_of("[for Rowan] [pre-answer] Started the check on the demo build. More words follow here.")
    assert got == "Started the check on the demo build."
    long = LG.clause_of("[pre-answer] " + "word " * 40)
    assert len(long) <= 61 and long.endswith("\u2026") and long[:-1].split(" ")[-1] == "word"


def test_a_korean_summary_is_cut_between_words_never_inside_a_syllable():
    word = ko(0xC815, 0xB9AC, 0xD588, 0xC2B5, 0xB2C8, 0xB2E4)
    got = LG.clause_of("[pre-answer] " + " ".join([word] * 30))
    assert len(got) <= 61 and got.endswith("\u2026") and got[:-1].split(" ")[-1] == word


def test_the_row_says_what_is_owed_and_the_reply_is_only_the_last_fallback(tmp_path):
    asked = "please check the demo build for user@example.test and tell me what you find"
    rec(tmp_path, prompt("u1", NOW, asked), said("r1", NOW + MIN, "[pre-answer] Started the check. I will report at 12:30."))
    opened(tmp_path, prompt("u1", NOW, asked))
    ids = ["p:u1"]
    got = LG.summaries(tmp_path, ids, NOW + 2 * MIN, ZONE)
    assert got == {"p:u1": "Started the check."}
    row = LG.open_rows(tmp_path, NOW + 2 * MIN, ZONE)[0]
    shown = PR.compute([], [], None, [row], {}, summaries=got)
    owed = SP.head_of(row["t"])
    assert [r["text"] for r in shown] == [owed] and shown[0]["mid"] == "u1" and owed.startswith("please check the demo build")      # his words, never the reply's opening
    assert [r["text"] for r in PR.compute([], [], None, [row], {})] == [owed]       # no pre-answer yet: the same
    bare = {**row, "t": ""}
    assert [r["text"] for r in PR.compute([], [], None, [bare], {}, summaries=got)] == ["Started the check."]      # no words of his at all: the reply's clause is the last fallback
