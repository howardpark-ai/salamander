"""The aws-platform and bedrock lanes' week and month figures (lanedays.py: the daily job's record of dollars per UTC hour and lane, and the sums the
lane cards read).

What a wrong answer costs: a week that is not the ultra card's week, a month that is not the KST month the card's "This month" already is, a
last month that counts a different month's replies, a period the record does not reach back to shown as $0.00 (it must be None: the card draws a
dash), a reply counted twice (a fork's copy), a reply of a subscription lane or of another session counted on an AWS lane, or a record that
cannot be read being taken for an empty one. Every transcript and state file is a fake in tmp_path (test_usage.py's World); nothing asks Anthropic
or AWS.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from sala_web import lanedays as LD
from sala_web import sessions as S
from sala_web import usage as USG
from test_usage import A, B, C, D, NOW, SECRET, World, at, iso, reply

OPUS = "claude-opus-5-5"   # output $20 per MTok: 1M output tokens are $20.00
RESET = at(28, 5)          # Wed Oct 28th 05:00 UTC, 14:00 KST: the weekly reset after NOW (Fri Oct 23rd 12:00 UTC)


def ts(month, day, hour=0, minute=0) -> float:
    return datetime(2026, month, day, hour, minute, tzinfo=timezone.utc).timestamp()


# ── the periods ───────────────────────────────────────────────────────────────
def test_the_week_runs_from_the_reset_and_with_none_from_monday_midnight_in_kst():
    s0, s1, known = LD.week_edges(RESET, NOW)
    assert (s0, s1, known) == (ts(10, 21, 5), ts(10, 14, 5), True)       # Wed Oct 21st 14:00 KST, a week before the next reset
    s0, s1, known = LD.week_edges(None, NOW)
    assert (s0, s1, known) == (ts(10, 18, 15), ts(10, 11, 15), False)   # Mon Oct 19th 00:00 KST is Oct 18th 15:00 UTC
    # Sunday 23:59 KST is still the week of the Monday before; one minute later is the next
    assert LD.week_edges(None, ts(10, 18, 14, 59))[0] == ts(10, 11, 15)
    assert LD.week_edges(None, ts(10, 18, 15, 0))[0] == ts(10, 18, 15)


def test_a_reset_that_has_passed_still_gives_the_running_week():
    assert LD.week_edges(ts(10, 14, 5), NOW)[:2] == (ts(10, 21, 5), ts(10, 14, 5))


DOC = {"v": 1, "generated": int(NOW), "from": int(ts(8, 31, 15)), "hours": {   # Sep 1st 00:00 KST
    "2026-08-31T23": {"bedrock": 128.0},
    "2026-09-01T00": {"bedrock": 64.0, "aws-platform": 0.5},
    "2026-09-30T23": {"bedrock": 32.0},
    "2026-10-01T00": {"bedrock": 1000.0},
    "2026-10-14T04": {"bedrock": 4.0},
    "2026-10-14T05": {"bedrock": 8.0},
    "2026-10-21T04": {"bedrock": 1.0},
    "2026-10-21T05": {"bedrock": 2.0, "aws-platform": 0.25},
    "2026-10-23T11": {"bedrock": 4.0},
}}


def test_the_periods_sum_their_hours_and_a_week_starts_at_its_first_hour():
    got = LD.periods(DOC, "bedrock", NOW, RESET)
    assert got["weekUsd"] == 6.0                    # 2 + 4: the 05:00 hour is this week's, the 04:00 hour is last week's
    assert got["lastWeekUsd"] == 9.0               # 8 + 1: Oct 14th 05:00 up to Oct 21st 05:00 (04:00 on the 21st is in it, 04:00 on the 14th is not)
    assert got["lastMonthUsd"] == 192.0             # Sep 1st 00:00 KST (Aug 31st 15:00 UTC) up to Oct 1st 00:00 KST: Aug 31st 23:00 UTC (08:00 KST on the 1st) is in it, Sep 30th 23:00 UTC (08:00 KST on Oct 1st) is not
    assert got["weekStart"] == int(ts(10, 21, 5)) and got["weekStartKnown"] is True
    assert LD.periods(DOC, "aws-platform", NOW, RESET)["weekUsd"] == 0.25      # each lane has its own hours
    assert LD.periods(DOC, "aws-platform", NOW, RESET)["lastMonthUsd"] == 0.5


def test_the_month_rolls_over_with_the_kst_calendar():
    got = LD.periods({**DOC, "generated": int(ts(11, 2, 12))}, "bedrock", ts(11, 2, 12), None)                       # Nov 2nd: last month is October
    assert got["lastMonthUsd"] == 32.0 + 1000.0 + 4.0 + 8.0 + 1.0 + 2.0 + 4.0   # every October hour (Sep 30th 23:00 UTC is Oct 1st 08:00 KST), none of September's
    got = LD.periods({**DOC, "generated": int(ts(1, 5, 12))}, "bedrock", ts(1, 5, 12), None)                       # Jan 5th: last month is December, which the record does not reach
    assert got["lastMonthUsd"] is None
    got = LD.periods({**DOC, "from": int(ts(8, 1)), "generated": int(ts(10, 5))}, "bedrock", ts(10, 5), None)   # Oct 5th: September, whole
    assert got["lastMonthUsd"] == 192.0


def test_a_period_the_record_does_not_reach_back_to_has_no_figure_never_zero():
    for start, week, last_week, last_month in (
            (ts(8, 31, 15), 6.0, 9.0, 192.0),     # Sep 1st 00:00 KST
            (ts(8, 31, 16), 6.0, 9.0, None),      # one hour short of September's first hour
            (ts(10, 14, 5), 6.0, 9.0, None),      # reaches back exactly to last week's first hour
            (ts(10, 14, 6), 6.0, None, None),
            (ts(10, 21, 5), 6.0, None, None),
            (ts(10, 21, 6), None, None, None)):
        got = LD.periods({**DOC, "from": int(start)}, "bedrock", NOW, RESET)
        assert (got["weekUsd"], got["lastWeekUsd"], got["lastMonthUsd"]) == (week, last_week, last_month), start
    # a lane with no hour in a measured period is $0.00, which is true; no record at all is no figure
    assert LD.periods({**DOC, "generated": int(ts(10, 5)), "hours": {"2026-09-01T00": {"bedrock": 64.0}}}, "bedrock", ts(10, 5), None)["weekUsd"] == 0.0
    none = LD.periods(None, "bedrock", NOW, RESET)
    assert (none["weekUsd"], none["lastWeekUsd"], none["lastMonthUsd"]) == (None, None, None) and none["weekStart"] == int(ts(10, 21, 5))


def figures(gen, now, reset=RESET, doc=DOC):
    d = {k: v for k, v in doc.items() if k != "generated"}
    if gen is not None:
        d["generated"] = int(gen)
    got = LD.periods(d, "bedrock", now, reset)
    return got["weekUsd"], got["lastWeekUsd"], got["lastMonthUsd"]


def test_a_week_that_began_after_the_last_job_has_no_figure_never_zero():
    # the job writes at 05:00 KST; the week resets Wed 14:00 KST (Oct 28th 05:00 UTC)
    assert LD.periods(DOC, "bedrock", ts(10, 28, 11), RESET)["weekStart"] == int(ts(10, 28, 5))
    wed_job, thu_job = ts(10, 27, 20), ts(10, 28, 20)      # Wed 05:00 KST, Thu 05:00 KST
    before = figures(wed_job, ts(10, 28, 11))               # Wed 20:00 KST: the week is not in the record, the last week is cut short
    assert before[0] is None and before[1] is None
    after = figures(thu_job, ts(10, 28, 21))
    assert after[0] is not None and after[1] is not None and after[2] is not None
    # one counted hour inside the week is enough for its (lagging) figure
    assert figures(ts(10, 28, 6), ts(10, 28, 11))[0] == 0.0 and figures(ts(10, 28, 5), ts(10, 28, 11))[0] is None
    # the finished week needs the record to reach its end
    assert figures(ts(10, 28, 5), ts(10, 28, 11))[1] is not None and figures(ts(10, 28, 4), ts(10, 28, 11))[1] is None


def test_last_month_needs_the_record_to_reach_the_month_end():
    now = ts(11, 30, 15, 30)    # Dec 1st 00:30 KST: November ended at 15:00 UTC
    assert figures(ts(11, 30, 12), now, None)[2] is None
    assert figures(ts(11, 30, 15, 10), now, None)[2] is not None
    assert figures(ts(11, 30, 15), now, None)[2] is not None and figures(ts(11, 30, 14, 20), now, None)[2] is None


def test_a_record_without_a_generated_time_claims_no_coverage():
    assert figures(None, NOW) == (None, None, None)
    for bad in ("x", True, None):
        assert LD.periods({**DOC, "generated": bad}, "bedrock", NOW, RESET)["weekUsd"] is None


def test_a_week_edge_off_the_hour_goes_to_the_nearest_hour():
    doc = {**DOC, "hours": {"2026-10-21T05": {"bedrock": 2.0}, "2026-10-21T06": {"bedrock": 10.0}}}
    assert LD.periods(doc, "bedrock", NOW, RESET - 20 * 60)["weekUsd"] == 12.0     # a reset at 04:40: from 05:00
    assert LD.periods(doc, "bedrock", NOW, RESET + 20 * 60)["weekUsd"] == 12.0     # a reset at 05:20 (the week's start 05:20): from 05:00
    assert LD.periods(doc, "bedrock", NOW, RESET + 40 * 60)["weekUsd"] == 10.0     # 05:40: from 06:00


def test_a_record_that_is_not_one_reads_as_none(tmp_path):
    p = tmp_path / "lane-hours.json"
    rec = LD.Record(p)
    assert rec.get() is None
    p.write_text("not json")
    assert LD.read(p) is None
    p.write_text(json.dumps({**DOC, "v": 9}))
    assert LD.read(p) is None
    p.write_text(json.dumps(DOC))
    assert rec.get() == DOC and rec.get() is rec.get()          # read again only when the file changed


# ── the count: the record from transcripts ───────────────────────────────────
@pytest.fixture
def w(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "live_tmux_names", lambda: {})
    return World(tmp_path)


def old_transcript(w):
    """A transcript of no AWS session from before the window: what says the machine's transcripts reach back past the month before last."""
    w.transcript(D, reply("old", OPUS, ts(8, 1), out=1), mtime=ts(8, 1))


def count(w, now=NOW):
    return LD.count(w.settings, [], now, {"path": w.state / LD.SCAN_FILE})


def test_the_record_holds_dollars_per_utc_hour_and_lane_for_the_last_kst_month_and_this_one(w):
    w.registry("bed-one", A, lane="bedrock")
    w.registry("aws-one", B, lane="aws-platform")
    w.registry("sub-one", C, lane="subscription-1")
    old_transcript(w)
    w.transcript(A, reply("a1", OPUS, ts(9, 30, 14, 30), out=1_000_000), reply("a5", OPUS, ts(8, 31, 15, 30), out=100_000),
                 reply("a2", OPUS, ts(10, 1, 0, 10), out=500_000),
                 reply("a3", OPUS, ts(10, 22, 7, 5), out=250_000), reply("a0", OPUS, ts(8, 31, 14, 59), out=9_000_000),   # before the window (Aug 31st 23:59 KST)
                 reply("a4", "claude-nonesuch-1", ts(10, 22, 7, 6), out=1_000_000))                                     # no price: $0, not counted
    w.transcript(B, reply("b1", OPUS, ts(10, 22, 7, 30), out=100_000))
    w.transcript(C, reply("c1", OPUS, ts(10, 22, 7, 31), out=1_000_000))                                                # a subscription lane
    doc = count(w)
    assert doc["hours"] == {"2026-08-31T15": {"bedrock": 2.0}, "2026-09-30T14": {"bedrock": 20.0}, "2026-10-01T00": {"bedrock": 10.0},
                            "2026-10-22T07": {"bedrock": 5.0, "aws-platform": 2.0}}
    assert doc["v"] == 1 and doc["generated"] == int(NOW)
    got = LD.periods(doc, "bedrock", NOW, RESET)
    assert got["weekUsd"] == 5.0 and got["lastMonthUsd"] == 22.0 and got["lastWeekUsd"] == 0.0


def test_a_reply_in_two_transcripts_counts_once_the_largest_of_each_count(w):
    w.registry("bed-one", A, lane="bedrock")
    w.registry("bed-two", B, lane="bedrock")
    old_transcript(w)
    w.transcript(A, reply("m1", OPUS, ts(10, 22, 7, 5), out=100_000), reply("m2", OPUS, ts(10, 22, 8, 5), out=100_000))
    w.transcript(B, reply("m1", OPUS, ts(10, 22, 7, 5), out=100_000), reply("m2", OPUS, ts(10, 22, 8, 5), out=300_000))    # a fork's copy, one grown
    doc = count(w)
    assert doc["hours"] == {"2026-10-22T07": {"bedrock": 2.0}, "2026-10-22T08": {"bedrock": 6.0}}


def test_a_subagent_transcript_belongs_to_its_session_and_a_session_moved_between_lanes_splits(w):
    w.registry("moving", A, lane="bedrock")
    old_transcript(w)
    (w.sala / "lanes.log").write_text(
        f"{iso(ts(10, 10, 0))}\tset\tmoving\taws-platform → bedrock\tx\n")     # at Oct 10th 00:00 it was set to bedrock; before that, aws-platform
    w.transcript(A, reply("e1", OPUS, ts(10, 9, 12), out=100_000), reply("e2", OPUS, ts(10, 11, 12), out=100_000))
    w.transcript(A, reply("s1", OPUS, ts(10, 11, 13), out=100_000), sub="agent-x.jsonl")
    doc = count(w)
    assert doc["hours"] == {"2026-10-09T12": {"aws-platform": 2.0}, "2026-10-11T12": {"bedrock": 2.0}, "2026-10-11T13": {"bedrock": 2.0}}


def test_the_record_reaches_back_only_as_far_as_the_oldest_transcript_on_the_machine(w):
    w.registry("bed-one", A, lane="bedrock")
    w.transcript(A, reply("a1", OPUS, ts(10, 22, 7, 5), out=100_000), mtime=ts(10, 22, 8))
    # nothing on disk is older than Oct 5th 08:20: September is not known (Claude Code deletes old transcripts), whatever the window says
    w.transcript(B, reply("o1", OPUS, ts(10, 5, 8, 20), out=1), mtime=ts(10, 5, 8, 20))
    doc = count(w)
    assert doc["from"] == int(ts(10, 5, 9))                                      # the next whole hour
    got = LD.periods(doc, "bedrock", NOW, RESET)
    assert got["lastMonthUsd"] is None and got["lastWeekUsd"] == 0.0 and got["weekUsd"] == 2.0
    # a transcript from before the window: the whole window is known
    w.transcript(C, reply("o2", OPUS, ts(8, 20, 1), out=1), mtime=ts(8, 20, 1))
    assert count(w)["from"] == int(ts(8, 31, 15))
    # and none at all: nothing is known
    assert LD.periods({"v": 1, "from": int(NOW), "hours": {}}, "bedrock", NOW, RESET)["weekUsd"] is None


def test_the_job_writes_the_record_atomically_and_a_second_run_leaves_the_same_hours(w):
    w.registry("bed-one", A, lane="bedrock")
    old_transcript(w)
    w.transcript(A, reply("a1", OPUS, ts(10, 22, 7, 5), out=100_000))
    assert LD.job(w.settings, [], NOW) is None
    first = LD.read(w.state / LD.HOURS_FILE)
    assert first["hours"] == {"2026-10-22T07": {"bedrock": 2.0}} and first["from"] == int(ts(8, 31, 15)), first
    assert LD.job(w.settings, [], NOW) is None
    assert LD.read(w.state / LD.HOURS_FILE)["hours"] == first["hours"]
    assert [p.name for p in w.state.iterdir() if p.name.endswith(".tmp")] == []     # no half-written file left
    assert not any(SECRET in p.read_text(errors="ignore") for p in w.state.iterdir() if p.is_file())     # no reply text, no tool input


# ── the card's weeks from the Usage tab's count ───────────────────────────────
def usage_answers(w):
    got = w.count(anchor=RESET)
    return [USG.select_week(got, 0), USG.select_week(got, 1)]


def test_a_usage_billed_lane_gets_this_week_and_last_week_from_the_usage_count_with_no_daily_record(w):
    w.registry("bed-one", A, lane="bedrock")
    w.transcript(A, reply("w0", "claude-sonnet-5-5", at(22, 1), out=100_000),     # this week (reset Wed Oct 21st 14:00 KST): $1.00
                 reply("w0b", "claude-sonnet-5-5", at(22, 2), out=200_000),       # $2.00
                 reply("w1", "claude-sonnet-5-5", at(15, 1), out=300_000))        # last week: $3.00
    answers = usage_answers(w)
    got = LD.card_periods(None, "bedrock", NOW, RESET, answers)                      # no lane-hours.json at all
    assert got["weekUsd"] == 3.0 and got["lastWeekUsd"] == 3.0 and "weekNote" not in got
    assert got["weekStart"] == answers[0]["weeks"][0]["start"] and got["weekStartKnown"] is True   # the tab's own window
    # the same figure the Usage tab shows for the lane
    assert got["weekUsd"] == round(sum(r[6] for r in answers[0]["rows"] if r[1] == "bedrock"), 2)
    # a lane with no reply that week is a counted $0.00, not a dash
    assert LD.card_periods(None, "aws-platform", NOW, RESET, answers)["weekUsd"] == 0.0


def test_the_usage_count_wins_over_a_lagging_record_and_the_record_fills_in_when_there_is_no_count():
    answers = [{"weeks": [{"start": 100}], "rows": [["2026-10-22", "bedrock", "m", "p", "a", "f", 5.0, 1, []]], "resetKnown": True},
               {"weeks": [{"start": 50}], "rows": [], "resetKnown": True}]
    got = LD.card_periods(DOC, "bedrock", NOW, RESET, answers)
    assert got["weekUsd"] == 5.0 and got["lastWeekUsd"] == 0.0                       # not the record's 6.0 and 15.0
    got = LD.card_periods(DOC, "bedrock", NOW, RESET, [{"noCount": True, "rows": []}, {"pending": True, "rows": []}])
    record = LD.periods(DOC, "bedrock", NOW, RESET)
    assert got["weekUsd"] == record["weekUsd"] == 6.0 and got["lastWeekUsd"] == record["lastWeekUsd"] and "weekNote" not in got


def test_a_lane_that_spent_after_the_daily_count_shows_this_week_from_the_live_month_not_zero():
    # the count and the record end before a session moved onto aws-platform; the live month figure (spend.py) already has its dollars
    record = {**DOC, "hours": {"2026-10-14T06": {"aws-platform": 3.0},      # last week
                               "2026-10-21T06": {"aws-platform": 1.0}}}      # this week, before the count
    answers = [{"weeks": [{"start": 100}], "rows": [["2026-10-22", "aws-platform", "m", "p", "a", "f", 1.0, 1, []]], "resetKnown": True},
               {"weeks": [{"start": 50}], "rows": [["2026-10-15", "aws-platform", "m", "p", "a", "f", 3.0, 1, []]], "resetKnown": True}]
    live_month = 4.0 + 132.48                                                # the record's 4.00 and the 132.48 spent since
    got = LD.card_periods(record, "aws-platform", NOW, RESET, answers, live_month, "2026-10")
    assert got["weekUsd"] == 133.48 and got["lastWeekUsd"] == 3.0
    # with no count since the record (or the live figure a little behind it) nothing is added
    assert LD.card_periods(record, "aws-platform", NOW, RESET, answers, 4.0, "2026-10")["weekUsd"] == 1.0
    assert LD.card_periods(record, "aws-platform", NOW, RESET, answers, 3.99, "2026-10")["weekUsd"] == 1.0
    # a lane with no hours at all in the record (the first dollars of the lane came after it) is no longer $0.00
    assert LD.card_periods(record, "bedrock", NOW, RESET, [{"weeks": [{"start": 100}], "rows": [], "resetKnown": True}] * 2, 7.5, "2026-10")["weekUsd"] == 7.5
    # a record that does not reach back to the month's start cannot say what the month held, so the week is the count's alone
    short = {**record, "from": int(ts(10, 5))}
    assert LD.card_periods(short, "aws-platform", NOW, RESET, answers, live_month, "2026-10")["weekUsd"] == 1.0


def test_a_usage_count_newer_than_the_record_is_not_topped_up_with_the_gap_a_second_time():
    # a Reload counted after the daily job: the count already holds the spend since the record ended
    record = {**DOC, "generated": int(NOW) - 3600, "hours": {"2026-10-21T06": {"aws-platform": 1.0}}}
    rows = [["2026-10-22", "aws-platform", "m", "p", "a", "f", 5.0, 1, []]]
    live_month = 1.0 + 4.0                                                   # the record's 1.00 and the 4.00 spent since
    reload = [{"weeks": [{"start": 100}], "rows": rows, "resetKnown": True, "generated": int(NOW) - 60}, {"weeks": [{"start": 50}], "rows": [], "resetKnown": True}]
    assert LD.card_periods(record, "aws-platform", NOW, RESET, reload, live_month, "2026-10")["weekUsd"] == 5.0
    # a count as old as the record (the daily job's own) is still topped up
    daily = [{**reload[0], "generated": int(NOW) - 7200}, reload[1]]
    assert LD.card_periods(record, "aws-platform", NOW, RESET, daily, live_month, "2026-10")["weekUsd"] == 9.0


def test_a_month_figure_of_the_month_before_is_not_added_to_the_week():
    # Nov 30th 05:00 KST record with $500 of November; the cached spend answer still holds November's $540 at Dec 1st 00:02 KST
    now = ts(11, 30, 15, 2)
    record = {"v": 1, "generated": int(ts(11, 29, 20)), "from": int(ts(10, 31, 15)), "hours": {"2026-11-10T00": {"aws-platform": 500.0}}}
    answers = [{"weeks": [{"start": 100}], "rows": [["2026-11-29", "aws-platform", "m", "p", "a", "f", 100.0, 1, []]], "resetKnown": True},
               {"weeks": [{"start": 50}], "rows": [], "resetKnown": True}]
    reset = ts(12, 2, 5)
    assert LD.card_periods(record, "aws-platform", now, reset, answers, 540.0, "2026-11")["weekUsd"] == 100.0      # last month's answer: ignored
    assert LD.card_periods(record, "aws-platform", now, reset, answers, 540.0)["weekUsd"] == 100.0                 # no month named: ignored
    assert LD.card_periods(record, "aws-platform", now, reset, answers, 3.0, "2026-12")["weekUsd"] == 103.0       # this month's answer: added


def test_a_week_with_no_count_and_no_record_says_why_instead_of_a_dash():
    none = [{"noCount": True, "rows": []}, {"noCount": True, "rows": []}]
    got = LD.card_periods(None, "bedrock", NOW, RESET, none)
    assert got["weekUsd"] is None and got["lastWeekUsd"] is None and got["weekNote"] == "noCount"
    got = LD.card_periods(None, "bedrock", NOW, None, none)                          # no weekly reset to cut the week by either
    assert got["weekNote"] == "noReset" and got["weekStartKnown"] is False
    assert LD.card_periods(None, "bedrock", NOW, RESET, [None, None])["weekNote"] == "noCount"
