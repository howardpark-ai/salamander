"""The timing-log reader the browser tests share: a half-written last record is skipped, other bad lines raise."""

import json

import pytest

from helpers_timing_debug import parse_log


def test_a_whole_log_gives_every_record():
    assert parse_log('{"a":1}\n{"b":2}\n') == [{"a": 1}, {"b": 2}]


def test_an_empty_log_gives_no_record():
    assert parse_log("") == []


def test_a_half_written_last_record_is_left_for_the_next_read():
    # the server puts a newline after the half-written line too
    assert parse_log('{"a":1}\n{"b":2}\n{"c":\n') == [{"a": 1}, {"b": 2}]


def test_a_log_of_one_half_written_record_gives_none():
    assert parse_log('{"a":\n') == []


def test_an_unparseable_line_before_the_last_still_raises():
    with pytest.raises(json.JSONDecodeError):
        parse_log('{"a":1}\n{"b":\n{"c":3}\n')
