"""The usage card's reader (usagecard.py): what the tail of a transcript says about a usage-limit stop.

Held on small transcripts written here in the shapes of tests/fixtures/limit-*.jsonl (invented ids and text, epoch seconds for the reset).
  - a weekly, a 5-hour and an unnamed limit stop each give a limit card with the reset time; no reset time gives none, and a passed one says so;
  - the stops that are no login lane's (credits of one model, the API lane's credit, any other API error) give no card;
  - a normal assistant record after the stop gives done for a minute, then nothing; a user line or a synthetic record after the stop does not;
  - the answer holds the limit, the reset time and the state, never a word of the record.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

import pytest

from sala_web import usagecard as UC

NOW = 1_800_000_000.0
RESET = int(NOW + 7200)


def iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def stop(at=NOW - 30, kind="seven_day", reset=RESET, **over):
    q = {"status": "rejected", "rateLimitType": kind}
    if reset is not None:
        q["resetsAt"] = reset
    d = {"type": "assistant", "timestamp": iso(at), "isApiErrorMessage": True, "error": "rate_limit", "apiError": "usage_limit_reached", "quotaLimits": q,
         "message": {"model": "<synthetic>", "role": "assistant", "content": [{"type": "text", "text": "SECRET-WORDS of the record"}]}}
    d.update(over)
    return d


def worked(at, model="demo-model"):
    return {"type": "assistant", "timestamp": iso(at), "message": {"model": model, "role": "assistant", "content": [{"type": "text", "text": "SECRET-WORDS ok"}]}}


def user(at):
    return {"type": "user", "timestamp": iso(at), "message": {"role": "user", "content": "SECRET-WORDS hello"}}


@pytest.fixture
def write(tmp_path):
    def w(*recs, raw_head=b""):
        p = tmp_path / "t.jsonl"
        p.write_bytes(raw_head + b"".join(json.dumps(r).encode() + b"\n" for r in recs))
        os.utime(p, (NOW, NOW))
        return p
    return w


def test_a_weekly_stop_is_a_limit_card_with_its_reset_time(write):
    c = UC.card(write(user(NOW - 90), stop()), NOW)["card"]
    assert c == {"state": "limit", "limit": "week", "resetsAt": RESET, "passed": False}


def test_the_5_hour_and_an_unnamed_limit_are_named_as_such(write):
    assert UC.card(write(stop(kind="five_hour")), NOW)["card"]["limit"] == "five_hour"
    assert UC.card(write(stop(kind="seven_day_demo-model")), NOW)["card"]["limit"] == "week"
    assert UC.card(write(stop(kind="something_new")), NOW)["card"]["limit"] == "other"


def test_an_older_record_with_only_the_rejected_status_is_a_stop(write):
    rec = stop()
    del rec["apiError"]
    assert UC.card(write(rec), NOW)["card"]["state"] == "limit"


def test_the_reset_time_may_sit_under_the_rate_limit_info(write):
    rec = stop(reset=None, apiErrorParams={"rate_limit_info": {"resetsAt": RESET, "rateLimitType": "five_hour"}})
    c = UC.card(write(rec), NOW)["card"]
    assert c["resetsAt"] == RESET and c["passed"] is False


def test_no_reset_time_is_none_and_a_passed_one_says_so(write):
    assert UC.card(write(stop(reset=None)), NOW)["card"] == {"state": "limit", "limit": "week", "resetsAt": None, "passed": False}
    c = UC.card(write(stop(reset=int(NOW - 5))), NOW)["card"]
    assert c["passed"] is True and c["resetsAt"] == int(NOW - 5)


def test_a_reset_time_in_milliseconds_is_read_as_seconds(write):
    assert UC.card(write(stop(reset=RESET * 1000)), NOW)["card"]["resetsAt"] == RESET


@pytest.mark.parametrize("rec", [
    stop(apiError="model_requires_usage_credits"),
    {"type": "assistant", "timestamp": iso(NOW), "isApiErrorMessage": True, "error": "billing_error", "apiErrorStatus": 400,
     "message": {"model": "<synthetic>", "content": [{"type": "text", "text": "Credit balance is too low"}]}},
    {"type": "assistant", "timestamp": iso(NOW), "isApiErrorMessage": True, "error": "server_error", "message": {"model": "<synthetic>", "content": []}},
    worked(NOW),
], ids=["one-model", "api-credit", "other-api-error", "normal"])
def test_other_records_make_no_card(write, rec):
    assert UC.card(write(rec), NOW) == {"card": None}


def test_a_normal_record_after_the_stop_is_done_for_a_minute(write):
    p = write(stop(at=NOW - 40), worked(NOW - 10))
    assert UC.card(p, NOW) == {"card": {"state": "done"}}
    assert UC.card(p, NOW + UC.DONE_WINDOW + 5) == {"card": None}


def test_a_user_line_or_a_synthetic_record_after_the_stop_is_not_working_again(write):
    assert UC.card(write(stop(), user(NOW - 5)), NOW)["card"]["state"] == "limit"
    assert UC.card(write(stop(), worked(NOW - 5, model="<synthetic>")), NOW)["card"]["state"] == "limit"


def test_a_later_stop_after_working_is_a_card_again(write):
    assert UC.card(write(stop(at=NOW - 300), worked(NOW - 200), stop(at=NOW - 20)), NOW)["card"]["state"] == "limit"


def test_the_answer_holds_no_word_of_the_record(write):
    out = json.dumps(UC.card(write(stop()), NOW))
    assert "SECRET" not in out and "usage_limit" not in out and "http" not in out


def test_a_cut_first_line_of_a_long_tail_is_dropped(write, monkeypatch):
    monkeypatch.setattr(UC, "TAIL_BYTES", 600)
    p = write(worked(NOW - 900), stop(), raw_head=b"x" * 5000)
    assert UC.card(p, NOW)["card"]["state"] == "limit"


def test_no_file_an_old_file_and_a_bad_line_are_no_card(write, tmp_path):
    assert UC.card(None, NOW) == {"card": None}
    assert UC.card(tmp_path / "missing.jsonl", NOW) == {"card": None}
    assert UC.card(write(stop()), NOW + UC.MAX_AGE + 1) == {"card": None}
    p = tmp_path / "bad.jsonl"
    p.write_bytes(b'{"type": "assistant" not json\n' + json.dumps(stop()).encode() + b"\n")
    os.utime(p, (NOW, NOW))
    assert UC.card(p, NOW)["card"]["state"] == "limit"
