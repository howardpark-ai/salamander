"""A session with no label says its name in the header and the tab, in a headless Chromium (the function and the text of the script are test_session_label.py).

On the default page the header keeps the session's own name: a label is drawn on the sessions rail's row only (test_v3_rail_ui.py).
Held here, at 1280 x 800 and 390 x 844, with api/chat replaced in the page and the real server behind everything else (the fake session
is `demo-one`, with no chat session configured): the header's text and the tab's title are the name, and the header has no tooltip.
What a wrong answer costs: a header that says anything but the session's own name when it has no label. Runs in a headless Chromium
when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented."""

from __future__ import annotations

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import SIZES, api_chat, open_page

NAME = "demo-one"

READ = """(() => { const n = document.querySelector('#title .name'), t = n.querySelector('[title]');
  return { header: n.textContent, tip: t ? t.getAttribute('title') : null, ownTip: n.getAttribute('title'), tipNodes: n.querySelectorAll('[title]').length,
           docTitle: document.title, hash: SalaAddress.here(), selected: state.selected }; })()"""


def says_name(text: str) -> str:
    """The header and the tab title say `text`, and nothing in the header has a tooltip."""
    return (f"(() => {{ const n = document.querySelector('#title .name'); return n.textContent === {text!r} && document.title === {text + ' \u00b7 sala'!r} "
            f"&& !n.hasAttribute('title') && n.querySelectorAll('[title]').length === 0; }})()")


@pytest.mark.parametrize("served", [{"name": NAME}], indirect=True)
@pytest.mark.parametrize("size", SIZES)
def test_with_no_label_the_header_and_the_tab_say_the_name_and_have_no_tooltip(served, browser, monkeypatch, size):
    open_page(browser, served, monkeypatch, size, api_chat(configured=False), chat=None, hash_="#s=" + NAME, ready=False)
    assert wait_for(browser, says_name(NAME), 10.0), browser.evaluate(READ)
