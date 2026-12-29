"""The full-size terminal at /shell behind the front server, in a browser: the address of before lands on it with its
query, and the page takes its files and its terminal frame from under the app's root. Runs in a headless Chromium when
one is installed (conftest.py), else skipped."""

from __future__ import annotations

import pytest

from test_chat_at_root_ui import fronted, page  # noqa: F401  (fixtures)
from helpers_board_items_ui import wait_for

FRAME = "document.querySelector('#term-full iframe')"


@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
@pytest.mark.parametrize("width", [1280, 390])
def test_the_old_address_lands_on_shell_and_the_page_works_there(page, fronted, served, width, dark):
    size = {"width": width, "height": 800, "deviceScaleFactor": 1, "mobile": width < 700}
    page.send("Emulation.setDeviceMetricsOverride", size)
    scheme = [{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}]
    page.send("Emulation.setEmulatedMedia", {"features": scheme})
    page.send("Page.navigate", {"url": f"{served['url']}/sessions/terminal?arg=demo"})
    assert wait_for(page, f"location.pathname === '/shell' && !!{FRAME}"), page.evaluate("location.href")
    assert page.evaluate("location.search") == "?arg=demo"
    assert page.evaluate(f"new URL({FRAME}.src).pathname + new URL({FRAME}.src).search") == "/sessions/tty/?arg=demo"
    assert page.evaluate("getComputedStyle(document.querySelector('.term-bar')).position") == "fixed"
    assert page.evaluate("document.querySelector('#v3-home').getAttribute('href')") == "/chat"
    under = fronted["under"]
    assert "/sessions/static/terminal.js" in under and "/sessions/api/config" in under, under
    assert [p for p in fronted["outside"] if not p.startswith("/sessions")] == []


def test_the_pages_link_to_the_shell_is_shell_and_a_tap_on_it_is_known(page):
    assert wait_for(page, "document.querySelector('#shell-full').pathname === '/shell'")
    link = ("(() => { const a = document.createElement('a');"
            " a.href = '%s?arg=' + encodeURIComponent(state.shellSession); return isShellLink(a); })()")
    for path in ("/shell", "/sessions/terminal"):
        assert page.evaluate(link % path), path
