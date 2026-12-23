"""Search's two sources: this app's conversations (api/search) and, where the board is on the page's own origin, the board
(GET <origin>/search.json, stubbed here in the page). All shows the 3 newest of each in two groups; Chat keeps its filters; Board
lists the board's answer. What a wrong answer costs: a board title run as markup, a result that leads off the board's origin, a
board that is down or signed out taking the conversations with it, or a call to the board from a page that cannot reach it.
"""

from __future__ import annotations

import json
import time

import pytest

from conftest import transcript_file
from helpers_search_ui import entry, open_page, prepare, wait

from board_search_stub import BOARD_STUB, XSS, results

QUERY = "#search?q=zebra"
ROWS = 'document.querySelectorAll("#se-board-hits > li")'
CHAT_ROWS = 'document.querySelectorAll("#se-hits > li")'
SHOWN = 'getComputedStyle(document.querySelector("%s")).display !== "none"'


def arrive(browser, expr, what):
    """`wait`, across a navigation: a poll the leaving document cuts off is asked again of the next one."""
    for _ in range(3):
        try:
            return wait(browser, expr, what)
        except RuntimeError:
            time.sleep(0.5)
    return wait(browser, expr, what)


def show(served, browser, monkeypatch, mode="ok", hash_=QUERY, width=1280, board="same"):
    """The search page on a board that is on this origin (`same`), on another (`other`), or not set (`none`)."""
    if board == "same":
        monkeypatch.setenv("SALA_BOARD_URL", served["url"] + "/board-stub")
        monkeypatch.setenv("SALA_BOARD_ORIGINS", served["url"])
    elif board == "other":
        monkeypatch.setenv("SALA_BOARD_URL", "https://board.example.test/home")
        monkeypatch.delenv("SALA_BOARD_ORIGINS", raising=False)
    else:
        monkeypatch.setenv("SALA_BOARD_URL", "")
    prepare(served)
    with open(transcript_file(served), "a", encoding="utf-8") as f:
        for i in range(3):
            f.write(entry("assistant", [{"type": "text", "text": f"older zebra note {i}"}], 2000 + i, f"a-o{i}"))
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": BOARD_STUB.replace("MODE", json.dumps(mode))})
    open_page(served, browser, hash_, width=width, prepared=True)
    wait(browser, f"{CHAT_ROWS}.length > 0 || document.querySelector('#se-chat').hidden", "the conversation results")


def test_all_shows_the_three_newest_of_each_apart_and_each_scope_the_full_list(served, browser, monkeypatch):
    show(served, browser, monkeypatch)
    wait(browser, f"{ROWS}.length === 3 && {CHAT_ROWS}.length === 3", "three of each")
    got = browser.evaluate(f"""({{
      chips: [...document.querySelectorAll("#se-scope [data-in]")].map((c) => [c.dataset.in, c.getAttribute("aria-pressed")]),
      filters: {SHOWN % "#se-filters"},
      ids: [...document.querySelectorAll("#se-board-hits .se-name")].map((n) => n.textContent),
      mixed: document.querySelectorAll("#se-hits .se-title").length,
      title: {ROWS}[0].querySelector(".se-title").textContent,
      injected: document.querySelectorAll("#se-board img, #se-board script").length, pwned: window.__pwned || 0,
      marked: [...document.querySelectorAll("#se-board-hits mark")].map((m) => m.textContent.toLowerCase()),
      links: [...{ROWS}].map((li) => {{ const a = li.querySelector("a"); return a ? a.getAttribute("href") : null; }}),
      missing: document.querySelector("#se-board-status").textContent,
      more: document.querySelector("#se-board-more").textContent,
      calls: window.__boardCalls,
    }})""")
    assert got["chips"] == [["all", "true"], ["chat", "false"], ["board", "false"]]
    assert not got["filters"] and got["mixed"] == 0
    assert got["ids"] == ["alpha#1", "beta#2", "alpha"]   # newest first, whatever order the board sent
    assert got["title"] == XSS and got["injected"] == 0 and got["pwned"] == 0 and "zebra" in got["marked"]
    assert got["links"] == [served["url"] + "/board-stub/items/1", served["url"] + "/board-stub/items/2", served["url"] + "/board-stub/projects/3"]
    assert "gamma" in got["missing"] and got["more"] == "Show %d more" % (len(results()) - 3)
    assert got["calls"] == [served["url"] + "/search.json?q=zebra&limit=100"]

    browser.evaluate('document.querySelector("#se-board-more").click()')
    wait(browser, f"{ROWS}.length === {len(results())}", "the board's full list")
    assert browser.evaluate(f"""location.href.includes("in=board") && !({SHOWN % "#se-chat"}) && !({SHOWN % "#se-filters"})""")
    # a full https href is a link as given (same tab); any other scheme and a protocol-relative string are none
    full = ["https://elsewhere.example.test/x", "https://elsewhere.example.test/y"]
    assert browser.evaluate(f"[...{ROWS}].slice(3).map((li) => {{ const a = li.querySelector('a'); return a && a.getAttribute('href'); }})") == full + [None] * (len(results()) - 5)
    # and a tap on one is left to the browser: nothing in the page takes it over
    assert browser.evaluate(f"""(() => {{
      let taken = null;
      addEventListener("click", (e) => {{ taken = e.defaultPrevented; e.preventDefault(); }}, {{ once: true }});
      const a = {ROWS}[3].querySelector("a");
      a.querySelector(".se-title").click();
      return [taken, a.target];
    }})()""") == [False, ""]

    browser.evaluate('document.querySelector(\'#se-scope [data-in="chat"]\').click()')
    wait(browser, f"{CHAT_ROWS}.length === 6", "the conversations' full list")
    assert browser.evaluate(f"""location.href.includes("in=chat") && {SHOWN % "#se-filters"} && !({SHOWN % "#se-board"})""")
    assert browser.evaluate("window.__boardCalls.length") == 1   # changing the scope asks nothing again


def test_a_result_opens_and_back_returns_to_the_search(served, browser, monkeypatch):
    show(served, browser, monkeypatch, hash_=QUERY + "&in=board")
    wait(browser, f"{ROWS}.length > 0", "the board results")
    browser.evaluate(f"setTimeout(() => {ROWS}[0].querySelector('a').click(), 0)")
    arrive(browser, "location.pathname === '/board' && document.getElementById('board-frame').contentWindow.location.pathname === '/board-stub/items/1'", "the item's page in the Board view's frame")
    browser.evaluate("setTimeout(() => history.back(), 0)")
    arrive(browser, f"location.href.includes('search?q=zebra') && {ROWS}.length > 0", "the search again")


@pytest.mark.parametrize("mode,says", [("wide", "at most 8 words"), ("short", "at least 2 characters"), ("building", "still indexing, so some results may be absent: delta.")])
def test_the_board_says_why_an_answer_is_short(served, browser, monkeypatch, mode, says):
    show(served, browser, monkeypatch, mode=mode)
    wait(browser, f"document.querySelector('#se-board-status').textContent.includes({json.dumps(says)})", "the board line")


@pytest.mark.parametrize("mode", ["401", "404", "bad", "hang"])
def test_a_board_that_does_not_answer_leaves_the_conversations(served, browser, monkeypatch, mode):
    show(served, browser, monkeypatch, mode=mode)
    wait(browser, "document.querySelector('#se-board-status').textContent.includes('Board results are unavailable.')", "the board line", ms=14000)
    assert browser.evaluate(f"{CHAT_ROWS}.length === 3 && {ROWS}.length === 0")
    signin = browser.evaluate("document.querySelector('#se-board-status').textContent.includes('Sign in')")
    assert signin == (mode == "401")


def test_a_board_elsewhere_is_one_link_and_no_call(served, browser, monkeypatch):
    show(served, browser, monkeypatch, board="other", hash_=QUERY + "&in=board")
    wait(browser, f"{CHAT_ROWS}.length === 6", "every conversation result")
    assert browser.evaluate(f"""!({SHOWN % "#se-scope"}) && !({SHOWN % "#se-board"}) && {SHOWN % "#se-filters"}""")
    assert browser.evaluate("document.querySelector('#se-board-link').href") == "https://board.example.test/sessions/search?q=zebra"
    assert browser.evaluate("window.__boardCalls.length") == 0


def test_no_board_no_link(served, browser, monkeypatch):
    show(served, browser, monkeypatch, board="none")
    wait(browser, f"{CHAT_ROWS}.length === 6", "every conversation result")
    assert browser.evaluate(f"""!({SHOWN % "#se-elsewhere"}) && !({SHOWN % "#se-board"}) && window.__boardCalls.length === 0""")


def test_the_phone_page_does_not_scroll_sideways(served, browser, monkeypatch):
    show(served, browser, monkeypatch, width=390)
    wait(browser, f"{ROWS}.length === 3", "the board results")
    assert browser.evaluate("document.querySelector('#search-pane').scrollWidth <= document.querySelector('#search-pane').clientWidth")
