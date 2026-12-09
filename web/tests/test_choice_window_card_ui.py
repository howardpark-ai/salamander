"""The card of a choice window (the /model picker, a trust or login window) over a session whose status is not "waiting", in a headless Chromium.

The CLI does not always mark a session "waiting" while a numbered window is open, so the page also asks api/s/<pid>/dialog for a session that is
idle (or whose status is unknown), slower, and draws a card only when the pane shows one. The rules held here:
  - an idle session whose pane shows a window gets the card, at once and again when the window changes;
  - when the window is closed the card goes, and an idle session whose pane shows nothing gets no card and the thread is told nothing
    (SalaQuestionCard.standing() stays undefined: no "the Terminal tab answers it" line under an open question);
  - a session that is busy is asked too (slowly): a permission dialog can open while the registry still says busy, and its card shows; a busy
    session whose pane shows none gets no card;
  - a registry-less answer: when api/s/<pid>/dialog says 404, the page asks again with the session's tmux name (`?name=`).
Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented."""

from __future__ import annotations

import json
import time

import pytest

from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import open_page
from helpers_question_card_ui import choice

STUB = """(() => {
  const real = window.fetch.bind(window), json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { "Content-Type": "application/json" } });
  window.__card = %s; window.__gets = []; window.__only_by_name = %s;
  window.fetch = (url, opts) => {
    if (/^api\\/s\\/\\d+\\/dialog(\\?name=.*)?$/.test(String(url))) {
      window.__gets.push(String(url));
      if (window.__only_by_name && !/\\?name=/.test(String(url))) return Promise.resolve(json({ error: "no live session with that pid" }, 404));
      return Promise.resolve(json({ card: window.__card }));
    }
    return real(url, opts);
  };
})()"""


def serve(browser, card, by_name=False) -> None:
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB % (json.dumps(card), "true" if by_name else "false")})


def open_view(browser, served, monkeypatch, card, by_name=False) -> None:
    serve(browser, card, by_name)
    open_page(browser, served, monkeypatch, (390, 844), None, hash_="v3/chat", layer=True, ready=False)


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_an_idle_session_whose_pane_shows_a_window_gets_the_card(served, browser, monkeypatch):
    open_view(browser, served, monkeypatch, choice(5))
    assert wait_for(browser, "!!document.querySelector('#v3-choice > .q-card')", 20.0)
    assert browser.evaluate("document.querySelectorAll('#v3-choice > .q-card button.q-opt').length") == 5


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_the_card_goes_when_the_window_closes_and_an_idle_pane_with_none_says_nothing(served, browser, monkeypatch):
    open_view(browser, served, monkeypatch, choice(5))
    assert wait_for(browser, "!!document.querySelector('#v3-choice > .q-card')", 20.0)
    browser.evaluate("window.__card = null; window.SalaQuestionCard.poll(); ''")
    assert wait_for(browser, "!document.querySelector('#v3-choice > .q-card')", 10.0)
    assert browser.evaluate("window.SalaQuestionCard.standing() === undefined")


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_a_404_is_asked_again_with_the_sessions_tmux_name(served, browser, monkeypatch):
    open_view(browser, served, monkeypatch, choice(3), by_name=True)
    assert wait_for(browser, "!!document.querySelector('#v3-choice > .q-card')", 20.0)
    assert browser.evaluate("window.__gets.some((u) => u.includes('?name=' + encodeURIComponent(%s)))" % json.dumps(NAME))


@pytest.mark.parametrize("served", [{"status": "busy"}], indirect=True)
def test_a_busy_session_whose_pane_shows_a_dialog_gets_the_card(served, browser, monkeypatch):
    open_view(browser, served, monkeypatch, choice(2))
    assert wait_for(browser, "!!document.querySelector('#v3-choice > .q-card')", 20.0)
    assert browser.evaluate("window.__gets.length") >= 1


@pytest.mark.parametrize("served", [{"status": "busy"}], indirect=True)
def test_a_busy_session_whose_pane_shows_nothing_gets_no_card(served, browser, monkeypatch):
    open_view(browser, served, monkeypatch, None)
    assert wait_for(browser, "window.__gets.length >= 1", 20.0)
    assert browser.evaluate("!document.querySelector('#v3-choice > .q-card')")
    assert browser.evaluate("window.SalaQuestionCard.standing() === undefined")
