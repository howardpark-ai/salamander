"""Helpers that other web test files import, moved here from the test file that first defined them."""

from helpers_board_items_ui import wait_for


def sheet_open(browser) -> bool:
    return browser.evaluate("(() => { const s = document.getElementById('v3-item'); return !!s && !s.hidden && s.getClientRects().length > 0; })()")


def wait_open(browser, want=True) -> None:
    assert wait_for(browser, f"(() => {{ const s = document.getElementById('v3-item'); return {str(want).lower()} === (!!s && !s.hidden); }})()", 10.0), browser.evaluate("document.getElementById('v3-item') && document.getElementById('v3-item').hidden")
