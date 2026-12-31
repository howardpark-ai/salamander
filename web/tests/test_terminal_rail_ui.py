"""The full-size terminal page keeps the left menu (static/terminal.html #term-rail) in a headless Chromium (skipped when none is installed; GitHub CI runs it).

The rule (the owner, Sun Dec 20th: the left sidebar must be there on every page): the terminal page has no sidebar of its own, so it carries the sidebar's
icon rail as plain links. Held at 390 x 844 and 1280 x 800:
  - the rail is drawn at the left edge under the bar, inside the window, and the terminal's frame starts right of it (nothing over the frame);
  - the icons are Search, Chat, Overview, Schedules, Machines, Usage, in that order, each a link with its name as aria-label and no title;
  - a tap at the centre of each icon reaches it, and it leaves the terminal page for the app's page (which carries the sidebar; with Advanced off a view of Advanced's opens the chat in its place).
All names are invented."""

from __future__ import annotations

import json

import pytest

from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE

ORDER = [("search", "Search"), ("chat", "Chat"), ("jobs", "Scheduled jobs"), ("machines", "Machines"), ("usage", "Usage")]

FACTS = r"""(() => {
  const rail = document.getElementById('term-rail');
  if (!rail) return null;
  const frame = document.getElementById('term-full');
  const rb = rail.getBoundingClientRect(), fb = frame.getBoundingClientRect();
  const links = [...rail.querySelectorAll('a')].filter((a) => a.getClientRects().length).map((a) => {
    const r = a.getBoundingClientRect(), over = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return { id: a.id, name: a.getAttribute('aria-label'), title: a.getAttribute('title'), href: a.getAttribute('href'), reached: !!over && a.contains(over), w: r.width, h: r.height };
  });
  return { shown: rail.getClientRects().length > 0, left: rb.left, right: rb.right, top: rb.top, bottom: rb.bottom, frameLeft: fb.left, w: innerWidth, h: innerHeight, links };
})()"""


def open_terminal(browser, served, monkeypatch, size) -> None:
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    browser.width, browser.height = size
    browser.send("Page.enable")
    browser.send("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": size[0] < 700})
    browser.send("Page.navigate", {"url": served["url"] + "/terminal?arg=demo"})
    assert wait_for(browser, "document.readyState === 'complete' && !!document.getElementById('v3-home')", 30.0), "the terminal page did not load"


SIZES = [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")]


@pytest.mark.parametrize("size", SIZES)
def test_the_terminal_page_has_the_icon_rail_in_the_menus_order_and_the_frame_starts_right_of_it(served, browser, monkeypatch, size):
    open_terminal(browser, served, monkeypatch, size)
    got = browser.evaluate(FACTS)
    assert got is not None, "the terminal page has no left menu (#term-rail)"
    assert got["shown"] and got["left"] == 0 and 0 < got["right"] <= 56 and got["bottom"] <= got["h"], got
    assert got["frameLeft"] >= got["right"] - 0.5, f"the terminal's frame is under the rail: {got}"
    assert [l["id"].removeprefix("term-go-") for l in got["links"]] == [k for k, _ in ORDER], got["links"]
    for link, (key, name) in zip(got["links"], ORDER):
        assert link["name"] == name and link["title"] is None and link["href"] == key, link
        assert link["reached"] and link["w"] >= 40 and link["h"] >= 40, f"{key}: a tap at its centre does not reach it, or it is small: {link}"


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("key", [k for k, _ in ORDER])
def test_a_tap_on_a_rail_icon_of_the_terminal_page_goes_to_its_page(served, browser, monkeypatch, size, key):
    open_terminal(browser, served, monkeypatch, size)
    r = browser.evaluate(f"(() => {{ const r = document.getElementById('term-go-{key}').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }})()")
    for kind in ("mousePressed", "mouseReleased"):
        browser.send("Input.dispatchMouseEvent", {"type": kind, "x": r[0], "y": r[1], "button": "left", "clickCount": 1})
    assert wait_for(browser, "!location.pathname.endsWith('/terminal') && !!document.getElementById('sidebar')", 30.0), f"{key}: the tap did not leave the terminal page for the app: " + json.dumps(browser.evaluate("location.pathname"))
