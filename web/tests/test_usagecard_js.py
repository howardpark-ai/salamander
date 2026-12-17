"""The usage card's page script, held in its source: one link button to the usage page, words set as text, the time in KST.

Pure text: no server, no browser.
"""

from __future__ import annotations

import re

from sala_web.app import STATIC

JS = (STATIC / "usagecard.js").read_text(encoding="utf-8")


def test_the_one_button_is_a_link_to_the_usage_page_in_a_tab_of_its_own():
    assert 'USAGE_URL = "https://claude.ai/settings/usage"' in JS
    assert re.findall(r'mk\("(?:button|input|textarea)"', JS) == []
    assert JS.count('mk("a"') == 1
    assert 'a.target = "_blank"' in JS and 'a.rel = "noopener noreferrer"' in JS and "a.href = USAGE_URL" in JS


def test_words_are_set_as_text_and_the_time_is_in_kst():
    assert "innerHTML" not in JS and "insertAdjacentHTML" not in JS
    assert 'timeZone: "Asia/Seoul"' in JS and '" KST"' in JS


def test_the_card_is_loaded_by_the_page_and_synced_with_the_selected_session():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "static/usagecard.js?v={{v}}" in html
    assert "SalaUsageCard.sync(" in (STATIC / "app.js").read_text(encoding="utf-8")
