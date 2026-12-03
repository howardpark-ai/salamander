"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import urllib.request

from helpers_board_items_ui import wait_for

SIDE_IN = "document.getElementById('sidebar').getBoundingClientRect().left === 0"


def put_prefs(served, prefs: dict) -> None:
    req = urllib.request.Request(f"{served['url']}/api/prefs", data=json.dumps(prefs).encode(), method="PUT", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        assert r.status == 200


def get_prefs(served) -> dict:
    with urllib.request.urlopen(f"{served['url']}/api/prefs", timeout=10) as r:
        return json.load(r)


def show_panel(browser) -> None:
    browser.evaluate("(() => { if (document.getElementById('sidebar').getBoundingClientRect().left !== 0) document.querySelector('#side-open').click(); return ''; })()")
    assert wait_for(browser, SIDE_IN, 5.0)
    assert wait_for(browser, "document.querySelectorAll('#session-list .sess').length > 0 || document.querySelector('#session-list .empty') !== null", 8.0)
