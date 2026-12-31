"""The terminal page at /shell beside the site's other pages, in a headless Chromium (app.js showTermPage,
static/address.js; the server's side:
test_shell_page.py), behind the front of test_chat_at_root_ui.py. Held at a phone's width (390 px) and a desktop's:
  - the old address under the prefix lands on /shell with its query and fragment;
  - the menu and the top are the ones every other page of the app has (the same sidebar rows, no rail or bar of the
  terminal page's own), and the
    terminal fills the main area, attached to the session the address names;
  - leaving for another page takes the terminal away, and Back brings it again."""

from __future__ import annotations

import pytest

from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from test_chat_at_root_ui import fronted  # noqa: F401 (a fixture)

AT = "location.pathname + location.search + location.hash"
INNER = "document.querySelector('#termpage-pane iframe')?.contentDocument"
TTY = f"{INNER}?.querySelector('#term-full iframe')?.getAttribute('src') || ''"
# what the site's frame draws: the sidebar's rows, and which of the top's and the menu's pieces are on the screen
MENU = r"""(() => {
  const seen = (s) => [...document.querySelectorAll(s)].some((e) => e.getClientRects().length > 0);
  return { rows: [...document.querySelectorAll('#sidebar .v3-nav')].map((e) => e.id), home: seen('#v3-home'),
      tabs: seen('#v3-tabs'),
           opener: seen('#v3-rail-open'), wordmark: seen('#v3-wordmark'), side: Math.round(document.getElementById(
               'sidebar').getBoundingClientRect().right) };
})()"""
FILLS = r"""(() => {
  const r = document.querySelector('#termpage-pane iframe').getBoundingClientRect(), d = document.querySelector(
      '#termpage-pane iframe').contentDocument;
  const shown = (s) => [...d.querySelectorAll(s)].some((e) => e.getClientRects().length > 0), f = d.getElementById(
      'term-full').getBoundingClientRect();
  return { left: r.left, right: r.right, height: r.height, rail: shown('#term-rail'), bar: shown('.term-bar'),
      inner: [f.left, f.width], sideways: document.documentElement.scrollWidth - innerWidth };
})()"""


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_the_old_address_lands_on_the_terminal_in_the_site_s_own_frame(fronted, served, browser, monkeypatch, size):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + "/")
    browser.width, browser.height = size
    browser.send("Page.enable")
    browser.send("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1], "deviceScaleFactor": 1,
        "mobile": size[0] < 700})
    browser.open(f"{served['url']}/overview")
    browser.wait_ready("document.body.classList.contains('overview-open')")
    assert wait_for(browser, "!!document.getElementById('v3-go-shell') && !!document.querySelector('#sidebar .v3-nav')")
    menu = browser.evaluate(MENU)

    browser.send("Page.navigate", {"url": f"{served['url']}/sessions/terminal?arg=demo%20one#here"})
    assert wait_for(browser, "location.pathname === '/shell' && document.body?.classList.contains('termpage-open')",
        30.0), browser.evaluate(AT)
    assert wait_for(browser, f"({TTY}).endsWith('/sessions/tty/?arg=demo%20one')", 30.0), browser.evaluate(TTY)
    assert browser.evaluate(AT) == "/shell?arg=demo%20one#here"
    assert browser.evaluate("document.title") == "demo one - stackshot"
    assert browser.evaluate(MENU) == menu
    got = browser.evaluate(FILLS)
    assert not got["rail"] and not got["bar"] and got["inner"][0] == 0 and got["sideways"] <= 0, got
    assert got["right"] == size[0] and got["left"] == (0 if size == PHONE else menu["side"]) and got["height"] > size[
        1] * 0.6, got

    browser.evaluate("go('#sessions'); ''")
    assert wait_for(browser, "location.pathname === '/overview' && !document.querySelector('#termpage-pane iframe')")
    browser.evaluate("history.back(); ''")
    assert wait_for(browser, f"location.pathname === '/shell' && ({TTY}).endsWith('?arg=demo%20one')",
        30.0), browser.evaluate(AT)

    # the menu's Shell row on this page shows the Shell here, not a second terminal in a drawer under it
    browser.evaluate("document.getElementById('v3-go-shell').click(); ''")
    assert wait_for(browser, "location.search === '?arg=sala-shell' && document.title === 'sala-shell - stackshot'",
        30.0), browser.evaluate(AT)
    assert browser.evaluate("document.getElementById('shell-drawer').hidden")
