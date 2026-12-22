"""The chat page's top, in a headless Chromium (skipped when none is installed; GitHub CI runs it): the front agent's avatar and name, and no Board link.

The page has a board address (SALA_BOARD_URL) on its own origin. At 1152, 1440 and 390 px wide, on the chat page:
  - the bar draws no Board link, and the board is still reached (the rail's Board group on a wide screen, the Board tab on a phone);
  - the pill (the avatar with the name's first letter, and the name) is drawn at the top centre, and the thread starts under it.
On a wide screen the pill belongs to the chat only: the Overview draws none."""

from __future__ import annotations

import pytest

from conftest import transcript_file, transcript_line
from helpers_board_items_ui import wait_for
from helpers_board_stub import BASE
from helpers_chat_session_view_ui import api_chat
from helpers_v3_bar_ui import STRIP_UP, open_at, steady
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

MEASURE = r"""(() => {
  const q = (s) => document.querySelector(s);
  const shown = (e) => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
  const box = (e) => { if (!shown(e)) return null; const b = e.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom, w: b.width, h: b.height }; };
  const msg = [...document.querySelectorAll('#chat > *')].find((e) => !e.classList.contains('older') && !e.classList.contains('newer') && e.getBoundingClientRect().height > 0);
  const main = q('#main').getBoundingClientRect();
  return {
    link: box(q('#v3-board')), pill: box(q('#v3-pill')), face: box(q('#v3-pill .v3-pill-face')), msg: box(msg), mid: (main.left + main.right) / 2,
    letter: q('#v3-pill .v3-pill-face').textContent, name: q('#v3-pill .v3-pill-name').textContent, title: q('#title .name').textContent.trim(),
    rail: shown(q('#v3-board-open')), tab: shown(q('#v3-tab-board')),
  };
})()"""


def chat_page(browser, served, monkeypatch, width):
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + BASE)
    monkeypatch.setenv("SALA_BOARD_ORIGINS", served["url"])
    transcript_file(served).write_text(transcript_line("user", [{"type": "text", "text": "question one"}], "f-1", human=True)
                                       + transcript_line("assistant", [{"type": "text", "text": "an answer"}], "f-2", model="claude-opus-5-5"), encoding="utf-8")
    open_at(browser, served, monkeypatch, "/v3/chat", (width, 844), "light", doc=api_chat())
    assert wait_for(browser, STRIP_UP, 15.0)
    assert wait_for(browser, "!!document.querySelector('#v3-pill') && !document.querySelector('#v3-pill').hidden && !!document.querySelector('#v3-board-open')", 15.0)
    steady(browser, "#chat-pane")
    return browser.evaluate(MEASURE)


@pytest.mark.parametrize("width", [1152, 1440, 390])
def test_the_chat_top_draws_the_avatar_and_no_board_link(served, browser, monkeypatch, width):
    m = chat_page(browser, served, monkeypatch, width)
    assert m["link"] is None, ("the bar still draws the Board link", m)
    assert m["pill"] and m["face"], ("the chat's top draws no avatar", m)
    assert m["name"] == m["title"] and m["letter"] == m["name"][0].upper(), m
    assert abs((m["pill"]["l"] + m["pill"]["r"]) / 2 - m["mid"]) <= 2, ("centred over the thread's column", m)
    assert m["msg"]["t"] >= m["pill"]["b"], ("the pill covers the thread's first line", m)
    assert m["tab" if width <= 760 else "rail"], ("no way to the board is left", m)


@pytest.mark.parametrize("width", [1152, 1440])
def test_a_wide_overview_draws_no_pill(served, browser, monkeypatch, width):
    chat_page(browser, served, monkeypatch, width)
    browser.evaluate("document.getElementById('v3-go-overview').click()")
    assert wait_for(browser, "document.body.classList.contains('overview-open')", 10.0)
    assert browser.evaluate("document.getElementById('v3-pill').getClientRects().length") == 0
    assert browser.evaluate("document.getElementById('v3-board').getClientRects().length") == 0
