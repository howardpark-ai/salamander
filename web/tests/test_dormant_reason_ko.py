"""The reason on a dormant lane's card is Korean on the Korean page (sessions.js reasonText, the table static/i18n-ko.js). All names are invented.

The owner's report (Thu Dec 3rd): on the Overview of the Korean page, a lane whose usage check was refused read "Usage check refused" (English) beside the Korean
"as of 45 days ago" line. The reason is sala's own word in lane-state.tsv ("usage check refused"; "credit used up" is the other); sessions.js turns each into a sentence through the
table, and the first had no key. Held here, in node over the shipped scripts and tables, in both languages:
  - the key is in the English table (the words the page showed before) and in the Korean one (Korean only, no English words in it);
  - the reason, with and without the "(who, day)" a hand-set record carries, reads as that key's text, in Korean on the Korean page and unchanged in English;
  - every reason sala writes itself (REASON_WORDS) has a Korean sentence with no English word in it;
  - a reason sala has no key for still shows as it was written (a hand-set reason: the owner's own words), capitalised.
Not covered: the card as drawn (test_lane_cards_nowrap.py, test_lane_dormant.py run it in English)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from i18n_node import prelude
from sala_web.app import STATIC
from test_i18n import EN, KO

NODE = shutil.which("node")
JS = (STATIC / "sessions.js").read_text()
HANGUL = re.compile("[" + chr(0xAC00) + "-" + chr(0xD7A3) + "]")
LATIN_WORD = re.compile("[A-Za-z]{3,}")   # (after the API acronym, which the Korean words keep)
KEY = "ov.reason.usageCheckRefused"
REASONS = ["usage check refused", "Usage check refused", "Usage check refused (Alex, Tue Jan 6th)", "credit used up", "no seat"]


def run(lang: str, reasons: list) -> list:
    start = JS.index("const REASON_WORDS")
    end = JS.index("function dormantLine")
    cap = re.search(r"^const capFirst = .*$", JS, re.M).group(0)
    script = prelude(lang) + cap + "\n" + JS[start:end] + f"\nconsole.log(JSON.stringify({json.dumps(reasons)}.map(reasonText)));"
    return json.loads(subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, check=True, timeout=30).stdout)


def test_the_usage_check_refused_reason_has_a_text_in_both_tables():
    assert EN[KEY] == "Usage check refused"
    assert HANGUL.search(KO[KEY]) and not LATIN_WORD.search(KO[KEY]), KO[KEY]


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_the_reason_is_korean_on_the_korean_page_and_english_on_the_english_one():
    ko, en = run("ko", REASONS), run("en", REASONS)
    assert ko[:3] == [KO[KEY]] * 3, ko
    assert en[:3] == [EN[KEY]] * 3, en


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_every_reason_sala_writes_has_a_korean_sentence():
    words = re.search(r"const REASON_WORDS = (\{.*?\});", JS).group(1)
    keys = re.findall(r'"([^"]+)":', words)
    assert "usage check refused" in keys and "credit used up" in keys, keys
    for lang_out, key in zip(run("ko", keys), keys):
        assert HANGUL.search(lang_out) and not LATIN_WORD.search(lang_out.replace("API", "")), f"{key!r} reads {lang_out!r} on the Korean page"


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_a_reason_with_no_key_still_shows_as_written():
    assert run("ko", ["no seat"]) == ["No seat"] and run("en", ["no seat"]) == ["No seat"]
