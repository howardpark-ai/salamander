"""Where the sidebar's toggle and its wordmark sit on a phone, on the default page.

The old page held the toggle and the header as one fixed block at the top left (closed, peeking and pinned, in both themes, following the title bar
down when the update banner showed). The default page has no such block: the sidebar is docked or a drawer, its fold button and wordmark are the
first row of the sidebar itself (test_sidebar_header.py measures the wordmark), and the stale-page banner above its bar is test_v3_bar_ui.py's.

Held here, in a headless Chromium at 390 px (skipped when none is installed; GitHub CI runs it): the drawer's opening button is in the bar and not
fixed over the page, the old page's own toggle and edge strip are not drawn, and the wordmark is in the drawer, not in the bar.

What a wrong answer costs: two toggles on the phone, or a wordmark drawn over the thread."""

from __future__ import annotations

from helpers_chat_session_view_ui import PHONE
from helpers_v3_rail_ui import reap  # noqa: F401  (the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from test_v3_sidebar_ui import side_at


def test_a_phone_keeps_its_toggle_in_the_bar_and_the_wordmark_in_the_drawer(served, browser, monkeypatch):
    side_at(browser, served, monkeypatch, "/chat", PHONE)
    got = browser.evaluate("""(() => { const q = (s) => document.querySelector(s), cs = (s) => getComputedStyle(q(s));
      return { btnPos: cs('#v3-rail-open').position, btnInBar: q('#v3-bar').contains(q('#v3-rail-open')), markInSide: q('#sidebar').contains(q('#v3-wordmark')),
               markInBar: q('#v3-bar').contains(q('#v3-wordmark')), oldToggle: cs('#side-open').display, oldEdge: cs('#side-edge').display }; })()""")
    assert got["btnPos"] != "fixed" and got["btnInBar"] and got["markInSide"] and not got["markInBar"], got
    assert got["oldToggle"] == "none" and got["oldEdge"] == "none", got
