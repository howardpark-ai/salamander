"""The waiting band's merged row, in a headless Chromium (skipped when none is installed; GitHub CI runs it).

Three open prompts of one session with no board item are ONE row with a count. Held at a phone's width (390) and on a desktop:
  - a tap on the count, or on the row, opens the row into its three requests, newest first, each with its own words and time; a second tap shuts it;
  - a tap on a request goes to that request's own prompt (the chat's `chatToPrompt`, given its `mid`);
  - the row's title is his own words: no quote mark starts it;
  - the row's time says it is the OLDEST request's ("oldest ...");
  - a row opened into many requests is taller than the band and the band's list scrolls (scrollHeight over clientHeight, and a scroll moves it).
All names are invented."""

from __future__ import annotations

import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE, api_chat
from helpers_v3_bar_ui import open_at, steady

LIST = "document.querySelector('#chat-strip-onit-panel')"
ROW = "document.querySelector('#chat-strip-onit-panel .back-row')"


def merged(n: int) -> list[dict]:
    """One merged row of `n` open requests of the session (what promiserows.compute sends): newest first, the row dated by the oldest."""
    now = int(time.time())
    reqs = [{"mid": f"u{i}", "text": f"Request number {i} with some words of his own", "sent": now - 600 * (n - i) - 60} for i in range(n, 0, -1)]
    return [{"text": reqs[0]["text"], "state": "working", "why": "", "mid": reqs[0]["mid"], "sent": reqs[-1]["sent"], "n": n, "reqs": reqs}]


def show(browser, served, monkeypatch, size, n=3):
    open_at(browser, served, monkeypatch, "/v3/chat", size, "light", doc=api_chat(motion=merged(n), waiting=[]))
    assert wait_for(browser, f"!!{ROW}", 15.0)
    steady(browser, "#chat-pane")


SIZES = [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")]


@pytest.mark.parametrize("size", SIZES)
def test_three_open_prompts_are_one_row_that_opens_into_three_requests(served, browser, monkeypatch, size):
    show(browser, served, monkeypatch, size)
    assert browser.evaluate("document.querySelectorAll('#chat-strip-onit-panel .back-row').length") == 1
    assert browser.evaluate(f"{ROW}.querySelector('.back-n').textContent") == "3"
    assert browser.evaluate(f"{ROW}.querySelectorAll('.back-req').length") == 0
    browser.evaluate(f"{ROW}.querySelector('.back-n').click(); ''")      # the count
    assert wait_for(browser, f"{ROW}.querySelectorAll('.back-req').length === 3", 5.0)
    got = browser.evaluate(f"[...{ROW}.querySelectorAll('.back-req')].map((b) => b.querySelector('.back-req-text').textContent)")
    assert got == [f"Request number {i} with some words of his own" for i in (3, 2, 1)]
    assert all(browser.evaluate(f"[...{ROW}.querySelectorAll('.back-req-ago')].map((e) => e.textContent.length > 0)"))
    browser.evaluate(f"{ROW}.click(); ''")      # the row: shuts it again
    assert wait_for(browser, f"{ROW}.querySelectorAll('.back-req').length === 0", 5.0)
    browser.evaluate(f"{ROW}.click(); ''")
    assert wait_for(browser, f"{ROW}.querySelectorAll('.back-req').length === 3", 5.0)


@pytest.mark.parametrize("size", SIZES)
def test_a_request_goes_to_its_own_prompt(served, browser, monkeypatch, size):
    show(browser, served, monkeypatch, size)
    browser.evaluate("window.__to = []; window.chatToPrompt = (m) => { window.__to.push(m.mid); }; ''")
    browser.evaluate(f"{ROW}.querySelector('.back-n').click(); ''")
    assert wait_for(browser, f"{ROW}.querySelectorAll('.back-req').length === 3", 5.0)
    browser.evaluate(f"{ROW}.querySelectorAll('.back-req')[2].click(); ''")
    assert browser.evaluate("window.__to") == ["u1"]


@pytest.mark.parametrize("size", SIZES)
def test_the_title_is_his_own_words_and_the_time_is_the_oldests(served, browser, monkeypatch, size):
    show(browser, served, monkeypatch, size)
    title = browser.evaluate(f"{ROW}.querySelector('.wait-title, .wait-link').textContent")
    assert ">" not in title and "Request number 3" in title
    assert "oldest" in browser.evaluate(f"{ROW}.innerText")


@pytest.mark.parametrize("size", SIZES)
def test_a_row_opened_into_many_requests_scrolls_inside_the_band(served, browser, monkeypatch, size):
    show(browser, served, monkeypatch, size, n=14)
    browser.evaluate(f"{ROW}.querySelector('.back-n').click(); ''")
    assert wait_for(browser, f"{ROW}.querySelectorAll('.back-req').length === 14", 5.0)
    m = browser.evaluate(f"(() => {{ const l = {LIST}; l.style.scrollBehavior = 'auto'; const before = l.scrollTop; l.scrollTop = l.scrollHeight; "
                         "return { sh: l.scrollHeight, ch: l.clientHeight, oy: getComputedStyle(l).overflowY, top: l.scrollTop, before, ih: innerHeight, "
                         "band: document.querySelector('#chat-wait-band').getBoundingClientRect().height }; })()")
    assert m["oy"] in ("auto", "scroll") and m["sh"] > m["ch"] + 8, m
    assert m["top"] > m["before"], m
    assert m["band"] <= m["ih"] * 0.4 + 1, m
