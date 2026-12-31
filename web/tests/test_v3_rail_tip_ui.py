"""The names beside the icons of the folded left menu (static/rail-tip.js), in a headless Chromium (skipped when none is installed; GitHub CI runs it).

Held: on the folded rail at 1280 wide every entry drawn, the fold button and the account avatar included, shows its name beside the rail on a mouse's hover and on
keyboard focus, inside the window and outside the rail's box (nothing clips it), in the page's language, in both schemes; the open sidebar and a phone's drawer
show none; the terminal page's rail does the same. The address is invented."""

from __future__ import annotations

import json

import pytest

from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_bar_ui import SCHEMES, key
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from helpers_v3_rail_ui import open_drawer, press, rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)

BOARD = "https://board.example.test"

# the rail's entries that are drawn, each with the name it has: the written label where the entry has one, else its aria-label
ENTRIES = """[...document.querySelectorAll('#sidebar :is(#v3-side-fold, .v3-nav, #v3-acc-row)')].filter((e) => e.getClientRects().length)
  .map((e) => [e.id, e.querySelector('.v3-lbl')?.textContent || e.getAttribute('aria-label')])"""

TIP = """(() => {
  const t = document.getElementById('v3-rail-tip');
  if (!t || !t.getClientRects().length) return null;
  const r = t.getBoundingClientRect(), s = getComputedStyle(t);
  return { text: t.textContent, left: r.left, right: r.right, top: r.top, bottom: r.bottom, mid: r.top + r.height / 2, w: innerWidth, h: innerHeight, bg: s.backgroundColor,
    page: getComputedStyle(document.body).backgroundColor, inBody: t.parentElement === document.body, hidden: t.getAttribute('aria-hidden') };
})()"""


def box(browser, element_id: str):
    return browser.evaluate(f"(() => {{ const r = document.getElementById({json.dumps(element_id)}).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }})()")


def hover(browser, x: float, y: float) -> None:
    browser.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})


def check(browser, element_id: str, name: str, rail: str) -> None:
    assert wait_for(browser, f"({TIP})?.text === {json.dumps(name)}", 2.0), (element_id, name, browser.evaluate(TIP))
    got, (_, y) = browser.evaluate(TIP), box(browser, element_id)
    edge = browser.evaluate(f"document.getElementById({json.dumps(rail)}).getBoundingClientRect().right")
    assert got["inBody"] and got["hidden"] == "true", got
    assert got["left"] >= edge - 4 and got["right"] <= got["w"] and got["top"] >= 0 and got["bottom"] <= got["h"] and abs(got["mid"] - y) <= 2, (element_id, edge, got)
    assert got["bg"] != got["page"], got


def fold(browser) -> None:
    press(browser, "#v3-side-fold")
    assert wait_for(browser, "document.documentElement.getAttribute('data-v3-side') === 'folded'", 5.0)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_every_icon_of_the_folded_rail_shows_its_name_on_hover(served, browser, monkeypatch, scheme):
    monkeypatch.setenv("SALA_BOARD_URL", BOARD + "/")
    rail_at(browser, served, monkeypatch, DESKTOP, scheme)
    assert browser.evaluate("!document.getElementById('v3-rail-tip')?.getClientRects().length")
    fold(browser)
    entries = browser.evaluate(ENTRIES)
    assert {"v3-side-fold", "v3-nav-search", "v3-go-chat", "v3-board-open", "v3-board-canvas", "v3-go-usage", "v3-acc-row"} <= {i for i, _ in entries}, entries
    for element_id, name in entries:
        assert name, element_id
        hover(browser, *box(browser, element_id))
        check(browser, element_id, name, "sidebar")
    hover(browser, 640, 400)
    assert wait_for(browser, f"!({TIP})", 2.0), "the name stays after the mouse left"


def test_the_name_follows_the_keyboard_focus_and_the_language(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch, DESKTOP, "light")
    fold(browser)
    browser.evaluate("SalaI18n.setLang('ko'); ''")
    assert wait_for(browser, "SalaI18n.lang === 'ko'", 10.0)
    want = dict(browser.evaluate(ENTRIES))
    assert want["v3-nav-search"] == browser.evaluate("SalaI18n.t('common.search')") != "Search", want
    browser.evaluate("document.activeElement.blur(); document.getElementById('v3-side-fold').focus(); ''")
    seen = []
    for _ in range(len(want)):
        key(browser, "Tab", "Tab", 9)
        now = browser.evaluate("document.activeElement.id")
        if now in want:
            check(browser, now, want[now], "sidebar")
            seen.append(now)
    assert {"v3-nav-search", "v3-go-chat", "v3-go-usage", "v3-acc-row"} <= set(seen), seen
    key(browser, "Escape", "Escape", 27)
    assert wait_for(browser, f"!({TIP})", 2.0), "Escape does not shut the name"


def test_the_open_sidebar_shows_no_name_tip(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch, DESKTOP, "dark")
    assert browser.evaluate("document.documentElement.getAttribute('data-v3-side')") == "open"
    hover(browser, *box(browser, "v3-go-usage"))
    hover(browser, *box(browser, "v3-go-chat"))
    assert browser.evaluate(f"!({TIP})")


def test_a_phones_drawer_shows_no_name_tip(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch, PHONE, "light")
    browser.evaluate("document.documentElement.setAttribute('data-v3-side', 'folded'); ''")   # a saved fold choice does not turn the drawer into a rail
    open_drawer(browser)
    for element_id in ("v3-go-usage", "v3-acc-row", "v3-side-fold"):
        hover(browser, *box(browser, element_id))
        assert browser.evaluate(f"!({TIP})"), element_id


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_terminal_pages_rail_shows_the_names(served, browser, monkeypatch, scheme):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    browser.width, browser.height = DESKTOP
    browser.send("Page.enable")
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": scheme}]})
    browser.send("Emulation.setDeviceMetricsOverride", {"width": DESKTOP[0], "height": DESKTOP[1], "deviceScaleFactor": 1, "mobile": False})
    browser.send("Page.navigate", {"url": served["url"] + "/terminal?arg=demo"})
    assert wait_for(browser, "document.readyState === 'complete' && !!window.SalaRailTip", 30.0), "the terminal page did not load"
    drawn = "[...document.querySelectorAll('#term-rail a')].filter((a) => a.getClientRects().length)"
    entries = browser.evaluate(drawn + ".map((a) => [a.id, a.getAttribute('aria-label')])")
    # no Agents entry: an admin has Usage in its place
    assert [i for i, _ in entries] == [f"term-go-{n}" for n in ("search", "chat", "jobs", "machines", "usage")], entries
    for element_id, name in entries:
        hover(browser, *box(browser, element_id))
        check(browser, element_id, name, "term-rail")
