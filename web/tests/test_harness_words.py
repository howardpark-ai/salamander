"""The Harness page's pure words (static/harness.js, the block between the harness-words markers), run under node: the header's generated_at in KST,
and a path cut after each slash. The page itself is in test_harness_ui.py (browser).

Held: a Z instant, a +09:00 instant, an offset that is not KST and a no-colon offset each come out as the same KST wording ("Mon Nov 30th 19:59":
weekday, month, day with its ordinal, 24-hour HH:MM, no seconds, no zone); a conversion across midnight moves the day and weekday; 1st 2nd 3rd 4th and
11th 12th 13th 21st 22nd 23rd are spelled right; a text that is no instant (empty, a date without a zone, prose) and a non-text value come back as they were;
a path is cut after each slash and joins back unchanged.

What a wrong answer costs: a header an hour or a day off, "11st", an error thrown on the page for a catalog the producer wrote in another form.
"""

from __future__ import annotations

import json
import re
import subprocess

import pytest

from sala_web import app as A
from helpers_v3_shell import NODE, needs_node

HARNESS_JS = A.STATIC / "harness.js"


def words(expr: str, arg=None):
    m = re.search(r"// <harness-words>[^\n]*\n([\s\S]*?)// </harness-words>", HARNESS_JS.read_text())
    assert m, "the marked block is gone"
    prog = f"{m.group(1)}\nconst a = {json.dumps(arg)};\nconsole.log(JSON.stringify({expr}));\n"
    return json.loads(subprocess.run([NODE, "-e", prog], check=True, capture_output=True, text=True).stdout)


@needs_node
@pytest.mark.parametrize("given, shown", [
    ("2026-11-30T10:59:48Z", "Mon Nov 30th 19:59"),
    ("2026-11-30T19:59:48+09:00", "Mon Nov 30th 19:59"),
    ("2026-11-30T19:59:48+0900", "Mon Nov 30th 19:59"),
    ("2026-11-30T05:59:48-05:00", "Mon Nov 30th 19:59"),     # a non-KST offset is converted, not printed as it is
    ("2026-11-30T12:00:00+02:00", "Mon Nov 30th 19:00"),
    ("2026-11-30T15:30:00Z", "Tue Dec 1st 00:30"),            # across midnight: the day, the weekday and the month move
    ("2026-12-02T00:00:00Z", "Wed Dec 2nd 09:00"),
    ("2026-12-03T00:00:00Z", "Thu Dec 3rd 09:00"),
    ("2026-12-04T00:00:00Z", "Fri Dec 4th 09:00"),
    ("2026-12-11T00:00:00Z", "Fri Dec 11th 09:00"),
    ("2026-12-12T00:00:00Z", "Sat Dec 12th 09:00"),
    ("2026-12-13T00:00:00Z", "Sun Dec 13th 09:00"),
    ("2026-12-21T00:00:00Z", "Mon Dec 21st 09:00"),
    ("2026-12-22T00:00:00Z", "Tue Dec 22nd 09:00"),
    ("2026-12-23T00:00:00Z", "Wed Dec 23rd 09:00"),
    ("2026-11-30T10:59Z", "Mon Nov 30th 19:59"),
])
def test_an_instant_is_shown_in_kst(given, shown):
    assert words("kstWords(a)", given) == shown


@needs_node
@pytest.mark.parametrize("given", ["", "   ", "yesterday", "2026-11-30", "2026-11-30T10:59:48", "2026-13-45T99:99:99Z", "not-a-time+09:00"])
def test_a_text_that_is_no_instant_is_shown_as_it_is(given):
    assert words("kstWords(a)", given) == given


@needs_node
def test_a_value_that_is_no_text_comes_back_and_nothing_throws():
    assert words("kstWords(a)", None) is None
    assert words("kstWords(a)", 5) == 5


@needs_node
@pytest.mark.parametrize("path", ["a/b/c.py", "scripts/hooks/reply-check.py", "/abs/x", "dir/", "plain.md:32", ""])
def test_a_path_is_cut_after_each_slash_and_joins_back_unchanged(path):
    parts = words("slashParts(a)", path)
    assert "".join(parts) == path
    assert all(p.endswith("/") for p in parts[:-1]) and all("/" not in p[:-1] for p in parts)


ROWS = [
    {"id": "a", "is_code": True, "strength": "block"},
    {"id": "b", "is_code": True, "strength": "notify"},
    {"id": "c", "is_code": False, "strength": "notify"},
    {"id": "d", "is_code": False, "strength": "text-only"},
    {"id": "e", "is_code": True, "strength": "text-only"},
    {"id": "f", "strength": "weird"},                      # no is_code: in neither the rules nor the mechanisms chip
]


@needs_node
@pytest.mark.parametrize("filter_, strength, expect", [
    ("all", "", "abcdef"),
    ("text", "", "cd"),                  # a rule: is_code false
    ("code", "", "abe"),                 # a mechanism: is_code true
    ("text-only", "", "de"),             # strength text-only, whatever is_code says
    ("all", "block", "a"),               # a strength chip alone
    ("all", "notify", "bc"),
    ("all", "text-only", "de"),
    ("all", "weird", "f"),
    ("text", "notify", "c"),             # both rows must match
    ("code", "notify", "b"),
    ("code", "block", "a"),
    ("text", "block", ""),
    ("text-only", "notify", ""),
    ("text-only", "text-only", "de"),
])
def test_the_top_chip_and_the_strength_chip_must_both_match(filter_, strength, expect):
    got = words("visibleRows(a.rows, a.f, a.s).map((r) => r.id)", {"rows": ROWS, "f": filter_, "s": strength})
    assert "".join(got) == expect
