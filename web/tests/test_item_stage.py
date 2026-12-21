"""A waiting row linked to a board item says how far the item is.

The stage is read from fields the item data already carries (`phase`, the work text `progress`, an estimate `expected_by` when there is one), so it follows the item
as it moves: in test (with the estimate when the item has one), in the release queue, live and being checked. A row with no item looks as before, and nothing here
changes when a row closes. All names and texts are invented."""

from __future__ import annotations

import pytest

from sala_web import itemstage as IS
from sala_web import panelrows as PR

ITEM_URL = "https://example.com/demo-a/items/"
ASKED = 1_800_000_000
EST = ASKED + 7200


def item(progress="", **more):
    return {"id": "demo#5", "board": "demo", "url": ITEM_URL + "5", "title": "Fix the sample", "mover": "", "state": "open", "asked_at": float(ASKED),
            "done_at": None, "outcome": "", "progress": progress, "progress_at": float(ASKED + 60), "message_id": "m1", **more}


def rows(it, linked=True):
    opened = [{"id": "p:u1", "aliases": [], "pts": ASKED * 1000, "t": "Please fix the sample", "item": "demo#5" if linked else ""}]
    return PR.compute([], [], [it] if it else [], opened)


@pytest.mark.parametrize("progress, kind", [
    ("The change is in test on the staging copy", "test"),
    ("Being tested now", "test"),
    ("Merged and waiting in the release queue", "queue"),
    ("It is live and being checked", "live"),
    ("\uc2dc\ud5d8 \uc911", "test"),
    ("\ubc18\uc601 \ub300\uae30\uc5f4", "queue"),
    ("\ubc18\uc601\ub428", "live"),
])
def test_each_stage_is_read_from_the_work_text(progress, kind):
    [row] = rows(item(progress))
    assert row["stage"] == {"kind": kind}
    assert row["item"]["id"] == "demo#5" and row["state"] == "working"


def test_the_estimate_rides_with_the_test_stage_only_when_the_item_has_one():
    [row] = rows(item("in test", expected_by=EST))
    assert row["stage"] == {"kind": "test", "by": EST}
    [row] = rows(item("in test"))
    assert row["stage"] == {"kind": "test"}
    [row] = rows(item("in test", expected_by=True))
    assert row["stage"] == {"kind": "test"}, "a flag is no time"
    [row] = rows(item("in the release queue", expected_by=EST))
    assert row["stage"] == {"kind": "queue"}


def test_the_furthest_stage_wins_and_a_phase_of_verifying_is_live():
    [row] = rows(item("was in test, now in the release queue"))
    assert row["stage"]["kind"] == "queue"
    [row] = rows(item("in test, released and verifying"))
    assert row["stage"]["kind"] == "live"
    [row] = rows(item("", phase="verifying"))
    assert row["stage"]["kind"] == "live"


def test_it_follows_the_item_as_it_moves():
    kinds = [rows(item(p))[0].get("stage", {}).get("kind") for p in ("started", "in test", "in the release queue", "live and being checked")]
    assert kinds == [None, "test", "queue", "live"]


@pytest.mark.parametrize("progress", ["", "Working on it", "Added tests for the parser"])
def test_an_item_with_no_stage_words_looks_as_before(progress):
    [row] = rows(item(progress))
    assert "stage" not in row and row["state"] == "working"


def test_a_row_with_no_linked_item_has_no_stage():
    [row] = rows(None, linked=False)
    assert "stage" not in row and row["text"] == "Please fix the sample"
    assert IS.stage_of({"progress": "in test"}) == {"kind": "test"}      # the item's own words are read only for a row that has the item


def test_the_stage_does_not_change_when_a_row_closes():
    done = item("in test", state="done")
    assert rows(done) == []
    parked = item("in test", phase="waiting")
    assert rows(parked) == []


@pytest.mark.parametrize("progress", ["Contesting the result", "The latesting pass", "Unreleased and unverifying", "the requeue queue", "Pretesting is done"])
def test_a_phrase_inside_a_longer_word_gives_no_stage(progress):
    assert IS.stage_of({"progress": progress}) is None


def test_the_estimate_reaches_the_row_through_parse():
    from sala_web import requestitems as RI
    body = {"items": [{"number": 5, "board": "demo", "title": "Fix the sample", "progress": "in test", "expected_by": EST},
                      {"number": 6, "board": "demo", "title": "Other", "progress": "in test", "expected_by": ""}]}
    first, second = RI.parse(body)
    assert first["expected_by"] == EST and "expected_by" not in second
    [row] = PR.compute([], [], [first], [{"id": "p:u1", "aliases": [], "pts": ASKED * 1000, "t": "Please fix", "item": first["id"]}])
    assert row["stage"] == {"kind": "test", "by": EST}
