"""Back in the Android app (app.js, "the app's Back stack"; web/docs/spec/back.md, *In the Android app*): what is on top
closes first; a detail goes up to its list; a tab goes to the chat; the chat leaves. A browser keeps its own history.
A headless Chromium at 390 px with the app's user agent, its own history and a sentinel page before sala, so that
leaving can be asserted. A page opened by a tapped notification or link is a fresh load of its address after that
page."""

from __future__ import annotations

import time

import pytest

from helpers_back_button import SENTINEL, settle, tap
from helpers_board_items_ui import wait_for
from helpers_board_stub import BASE
from helpers_v3_rail_ui import PEERS, open_drawer, press, rail_at, reap  # noqa: F401  (reap: autouse)
from helpers_v3_shell import visits  # noqa: F401  (autouse: keeps visits off this box)

PHONE = (390, 500)   # short, so the lists scroll
PEER = PEERS[0]
READY = ("typeof nav !== 'undefined' && !!nav.cur && !nav.busy && state.listRead === true"
         " && !window.SalaLate?.waiting() && document.readyState === 'complete'")
CHAT = ("!['board-open', 'overview-open', 'jobs-open'].some((c) => document.body.classList.contains(c))"
        " && location.pathname.endsWith('/chat')")
OVERVIEW = "document.body.classList.contains('overview-open') && location.pathname.endsWith('/overview')"
AGENTS = "document.body.classList.contains('overview-open') && location.pathname.endsWith('/agents')"
JOBS = "document.body.classList.contains('jobs-open') && location.pathname.endsWith('/jobs')"
SESSION = f"state.selected === '{PEER}' && !document.body.classList.contains('overview-open')"
CANVAS = "document.body.classList.contains('board-open') && location.href.includes('canvas/7')"
JOB = "document.body.classList.contains('jobs-open') && location.pathname.endsWith('/jobs/nightly')"


def board(path: str) -> str:
    """The board's page `path` (under its address) shown, drawn as a fragment."""
    return ("document.body.classList.contains('board-open')"
            f" && document.querySelector('#board-fragment #where')?.textContent === '{path}'")


class App:
    def __init__(self, browser, served):
        self.b, self.served = browser, served

    def history(self) -> tuple[int, list[str]]:
        end = time.time() + 5
        while True:
            try:
                h = self.b.send("Page.getNavigationHistory")
                return h["currentIndex"], [e["url"] for e in h["entries"]]
            except RuntimeError as e:   # the tab is changing documents
                if "Not attached" not in str(e) or time.time() > end:
                    raise
                time.sleep(0.02)

    def depth(self) -> int:
        """How many entries Back walks before it leaves the app's page."""
        return self.history()[0] - self.first

    def until(self, js: str, depth: int | None = None) -> None:
        deep = "" if depth is None else f" && (nav.cur.stack || []).length === {depth} && !nav.cur.layers.length"
        seen = "[location.href, document.body.className, JSON.stringify(history.state)]"
        assert wait_for(self.b, f"({js}){deep}", 10.0), (js, depth, self.b.evaluate(seen), self.history())
        settle(self.b)
        if depth is not None:
            assert self.depth() == depth, (self.history(), self.first)

    def open(self, path: str) -> None:
        """What a tapped notification or link does: the address loaded afresh over the page before sala."""
        self.b.send("Page.navigate", {"url": self.served["url"] + SENTINEL})
        assert wait_for(self.b, f"location.pathname === '{SENTINEL}'")
        self.first = self.history()[0] + 1
        self.b.send("Page.navigate", {"url": self.served["url"] + path})
        assert wait_for(self.b, READY, 20.0)

    def back(self) -> int:
        before = self.history()[0]
        self.b.evaluate_navigating("history.back(); ''")
        end = time.time() + 5
        while self.history()[0] == before:
            assert time.time() < end, "Back did nothing"
            time.sleep(0.02)
        return self.history()[0]

    def back_to(self, js: str, depth: int | None) -> None:
        assert self.back() >= self.first, "Back left the app"
        self.until(js, depth)

    def back_leaves(self) -> None:
        assert self.back() < self.first, ("Back did not leave", self.history())


def start(browser, served, monkeypatch, agent: str) -> App:
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + BASE)
    ua = browser.evaluate("navigator.userAgent") + agent
    browser.send("Emulation.setUserAgentOverride", {"userAgent": ua})   # this test's own browser context
    rail_at(browser, served, monkeypatch, PHONE, path="/chat", on=True)
    assert wait_for(browser, "!!document.getElementById('v3-board-open')", 20.0)
    return App(browser, served)


@pytest.fixture
def app(served, browser, monkeypatch) -> App:
    a = start(browser, served, monkeypatch, " salaapp/0.5.2")
    a.open("/chat")
    a.until(CHAT, 0)
    return a


def scroller(box: str) -> str:
    return (f"[document.querySelector({box!r}), ...document.querySelectorAll({box!r} + ' *')]"
            ".find((e) => e.scrollHeight > e.clientHeight + 20 && /auto|scroll/.test(getComputedStyle(e).overflowY))")


def session_link() -> str:
    return f"#sp-table a[href='s/{PEER}']"


# 1. what lies on top closes first
def test_back_closes_the_drawer_and_a_menu_before_it_goes_anywhere(app):
    tap(app.b, "#v3-tab-overview")
    app.until(OVERVIEW, 1)
    open_drawer(app.b)
    settle(app.b)
    app.back_to(OVERVIEW + " && !document.body.classList.contains('side-open')", 1)
    open_drawer(app.b)
    settle(app.b)
    tap(app.b, "#v3-acc-row")
    app.until("!document.getElementById('v3-acc-pop').hidden")
    app.back_to("document.getElementById('v3-acc-pop').hidden && document.body.classList.contains('side-open')", None)
    app.back_to(OVERVIEW + " && !document.body.classList.contains('side-open')", 1)
    app.back_to(CHAT, 0)
    app.back_leaves()


# 3 and 4. a tab goes to the chat however many were visited; the chat leaves
def test_tabs_replace_each_other_and_back_goes_to_the_chat_then_leaves(app):
    overview, jobs = ("#v3-tab-overview", OVERVIEW), ("#v3-tab-jobs", JOBS)
    for sel, js in (overview, jobs, ("#v3-tab-board", board("/")), overview, jobs):
        tap(app.b, sel)
        app.until(js, 1)
    app.back_to(CHAT, 0)
    app.back_leaves()


def test_the_chat_tab_goes_down_to_the_chat_and_back_leaves_from_it(app):
    tap(app.b, "#v3-tab-overview")
    app.until(OVERVIEW, 1)
    tap(app.b, "#v3-tab-chat")
    app.until(CHAT, 0)
    app.back_leaves()


# 2. a detail goes up to its list, the list where it was left
def test_back_from_a_session_returns_to_the_list_at_the_same_place(app):
    tap(app.b, "#v3-tab-overview")
    app.until(OVERVIEW, 1)
    app.b.evaluate("go('#sessions'); ''")   # the Agents page holds the session list; it takes the tab's place
    app.until(AGENTS + f" && !!document.querySelector(\"{session_link()}\")", 1)
    box = scroller("#main")
    top = app.b.evaluate(f"(() => {{ const e = {box}; e.scrollTop = 60; return e.scrollTop; }})()")
    assert top > 0
    press(app.b, session_link())
    app.until(SESSION, 2)
    app.back_to(AGENTS, 1)
    assert app.b.evaluate(f"{box}.scrollTop") == top
    app.back_to(CHAT, 0)
    app.back_leaves()


def test_back_from_a_board_item_returns_to_the_board_list_it_was_opened_from_at_the_same_place(app):
    tap(app.b, "#v3-tab-board")
    app.until(board("/"), 1)
    press(app.b, "#board-fragment #to-closed")
    app.until(board("/closed"), 1)   # a list page takes the tab's place
    top = app.b.evaluate("(() => { const h = document.getElementById('board-fragment');"
                         " h.scrollTop = 200; return h.scrollTop; })()")
    assert top > 0
    settle(app.b)   # the scroll event, which keeps the place, comes with the next frame
    press(app.b, "#board-fragment #to-item")
    app.until(board("/items/a1"), 2)
    press(app.b, "#board-fragment #to-canvas")   # a detail opened from a detail takes its place
    app.until(CANVAS, 2)
    app.back_to(board("/closed"), 1)
    assert app.b.evaluate("document.getElementById('board-fragment').scrollTop") == top
    app.back_to(CHAT, 0)
    app.back_leaves()


def test_a_board_link_in_the_chat_puts_the_board_under_the_item(app):
    app.b.evaluate(f"const a = document.createElement('a'); a.href = '{BASE}/items/a1'; a.id = 'probe';"
                   " a.textContent = 'item'; document.getElementById('chat').append(a); ''")
    press(app.b, "#probe")
    app.until(board("/items/a1"), 2)
    app.back_to(board("/"), 1)
    app.back_to(CHAT, 0)
    app.back_leaves()


# 2, opened by a notification or a link: the parents are there although the page was never on them
DEEP = {
    "a session": (f"/s/{PEER}", SESSION, AGENTS),
    "a board item": ("/board?/items/a1", board("/items/a1"), board("/")),
    "a canvas": ("/board?/canvas/7", CANVAS, board("/canvas")),
    "a job": ("/jobs/nightly", JOB, JOBS),
}


@pytest.mark.parametrize("path,there,up", DEEP.values(), ids=DEEP.keys())
def test_a_detail_opened_from_outside_has_its_list_and_the_chat_under_it(app, path, there, up):
    app.open(path)
    app.until(there, 2)
    app.back_to(up, 1)
    app.back_to(CHAT, 0)
    app.back_leaves()


def test_a_tab_opened_from_outside_has_the_chat_under_it(app):
    app.open("/overview")
    app.until(OVERVIEW, 1)
    app.back_to(CHAT, 0)
    app.back_leaves()


def test_a_reload_keeps_the_stack(app):
    app.open(f"/s/{PEER}")
    app.until(SESSION, 2)
    app.b.reload(f"{READY} && ({SESSION})")
    app.until(SESSION, 2)
    app.back_to(AGENTS, 1)
    app.back_to(CHAT, 0)


# a page in the board's frame (one under a board's name the stub draws no fragment for) adds no entry of its own
FRAMED = "/board?/other/items/3"
LIST = "/other/"


def framed(path: str) -> str:
    """The frame shows the board's page `path`, loaded."""
    return ("document.body.classList.contains('board-open') && !document.body.classList.contains('board-fragment')"
            " && document.querySelector('#board-frame').contentDocument?.querySelector('#where')?.textContent"
            f" === '{path}'"
            " && document.querySelector('#board-frame').contentDocument.readyState === 'complete'")


def in_frame(app, js: str) -> None:
    """`js` run over the framed page's document `d` and window `w`, as after a tap (Back may skip one made without)."""
    code = f"(() => {{ const w = document.querySelector('#board-frame').contentWindow, d = w.document; {js} }})(); ''"
    app.b.send("Runtime.evaluate", {"expression": code, "userGesture": True})


def add(html: str, press_on: str = "#probe") -> str:
    return f"d.body.insertAdjacentHTML('afterbegin', `{html}`); d.querySelector('{press_on}').click();"


ITEM4 = f"{BASE}/other/items/4"
MOVES = {
    "a link": (add(f'<a id="probe" href="{ITEM4}">next</a>'), "/other/items/4"),
    "a form": (add(f'<form action="{ITEM4}"><button id="probe">go</button></form>'), "/other/items/4"),
    "an anchor": (add('<a id="probe" href="#part">part</a>'), "/other/items/3"),
    "a script": (f"w.location.href = '{ITEM4}';", "/other/items/4"),
}


@pytest.mark.parametrize("js,there", MOVES.values(), ids=MOVES.keys())
def test_a_move_inside_the_frame_adds_no_entry_and_back_goes_up(app, js, there):
    app.open(FRAMED)
    app.until(framed("/other/items/3"), 2)
    in_frame(app, js)
    app.until(framed(there) + " && location.href.includes('items/')", 2)
    app.back_to(framed(LIST), 1)
    app.back_to(CHAT, 0)
    app.back_leaves()


def test_a_frames_link_to_a_list_takes_the_tabs_place(app):
    app.open(FRAMED)
    app.until(framed("/other/items/3"), 2)
    in_frame(app, "d.querySelector('#to-closed').click();")
    app.until(board("/closed"), 1)
    app.back_to(CHAT, 0)
    app.back_leaves()


# entries nothing can hold: a POST, and a frame of another origin inside the framed page
def post(app) -> None:
    in_frame(app, add(f'<form method="post" action="{BASE}/other/items/4"><button id="probe">send</button></form>'))
    app.until(framed("/other/items/4"))


def sandboxed(app) -> None:
    in_frame(app, "const f = d.createElement('iframe'); f.sandbox = 'allow-scripts'; f.id = 'box';"
                  " f.style.cssText = 'position:fixed;inset:0;width:100%;height:100%';"
                  " f.srcdoc = '<a href=\"about:srcdoc#part\" style=\"display:block;height:100vh\">part</a>';"
                  " d.body.append(f);")
    before = len(app.history()[1])
    time.sleep(0.5)   # its document cannot be asked from outside
    tap(app.b, "#board-frame")
    settle(app.b)
    assert len(app.history()[1]) == before + 1, app.history()


@pytest.mark.parametrize("move", [post, sandboxed], ids=["a POST form", "a sandboxed frame"])
def test_a_tab_tap_is_not_lost_to_an_entry_of_the_frames(app, move):
    app.open(FRAMED)
    app.until(framed("/other/items/3"), 2)
    move(app)
    tap(app.b, "#v3-tab-overview")
    app.until(OVERVIEW, 1)
    app.back_to(CHAT, 0)
    app.back_leaves()


def test_back_from_a_page_a_post_left_in_the_frame_goes_up(app):
    app.open(FRAMED)
    app.until(framed("/other/items/3"), 2)
    post(app)
    app.back_to(framed(LIST), 1)
    app.back_to(CHAT, 0)
    app.back_leaves()


# the parents are put under a view a while after the load; here long enough after it to act first
def slow_arrival(app) -> None:
    app.b.send("Page.addScriptToEvaluateOnNewDocument", {"source":
        "{ const t = window.setTimeout.bind(window);"
        " window.setTimeout = (f, ms, ...a) => t(f, ms === 300 ? 2000 : ms, ...a); }"})


def test_a_drawer_opened_before_the_parents_are_there_only_delays_them(app):
    slow_arrival(app)
    app.open(f"/s/{PEER}")
    open_drawer(app.b)
    assert app.b.evaluate("!nav.cur.stack"), "the parents were there before the drawer"
    settle(app.b)
    time.sleep(2.5)
    app.back_to(SESSION + " && !document.body.classList.contains('side-open')", 2)
    app.back_to(AGENTS, 1)
    app.back_to(CHAT, 0)
    app.back_leaves()


def test_a_reload_before_the_parents_are_there_still_gets_them(app):
    slow_arrival(app)
    app.open(f"/s/{PEER}")
    assert app.b.evaluate("!nav.cur.stack"), "the parents were there before the reload"
    app.b.reload(f"{READY} && ({SESSION})")
    app.until(SESSION, 2)
    app.back_to(AGENTS, 1)
    app.back_to(CHAT, 0)
    app.back_leaves()


# a browser is as it was: every page seen is an entry, and a link opens with nothing under it
def test_a_browser_keeps_its_own_history(served, browser, monkeypatch):
    web = start(browser, served, monkeypatch, "")
    web.open("/chat")
    web.until(CHAT)
    for sel, js in (("#v3-tab-overview", OVERVIEW), ("#v3-tab-jobs", JOBS), ("#v3-tab-overview", OVERVIEW)):
        tap(web.b, sel)
        web.until(js)
    assert web.depth() == 3
    for js in (JOBS, OVERVIEW, CHAT):
        web.back()
        web.until(js)
    web.back_leaves()
    web.open(f"/s/{PEER}")
    web.until(SESSION)
    time.sleep(1)   # past the time the app would have put parents under it
    assert web.depth() == 0
    web.back_leaves()
