"""Helpers that other web test files import, moved here from the test file that first defined them."""

from helpers_board_items_ui import wait_for


def overview_up(browser) -> None:
    assert wait_for(browser, "document.body.classList.contains('overview-open') && !!document.getElementById('v3-fleet') && document.getElementById('v3-fleet').textContent.trim() !== ''", 20.0), browser.evaluate(
        "[location.href, document.body.className, document.getElementById('v3-fleet') && document.getElementById('v3-fleet').outerHTML]")
