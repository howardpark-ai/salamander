"""A press on a board item link in a headless Chromium (skipped when none is installed; GitHub CI runs it): in the Android app, on a page opened on the
board's own address, the link and the item's answer frame go to that address; in a browser, and on an address the board does not list, they keep the
address they were written with. All names and addresses are invented."""

from __future__ import annotations

import pytest

from conftest import CHAT_READY
from helpers_board_items_ui import wait_for
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

FRONT = {"name": "demo", "role": "front", "lane": "subscription-1", "status": "idle"}
BOARD = "https://board.example.test"
PLAIN = "Mozilla/5.0 (Linux; Android 16) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Mobile Safari/537.36"
APP = PLAIN + " salaapp/0.5.11"
# a link as a reply draws it (target=_blank), pressed; a capture listener on the document reads where it leads and keeps the page
PRESS = f"""(() => {{
  let got = '';
  const keep = (e) => {{ got = e.target.closest('a').href; e.preventDefault(); }};
  document.addEventListener('click', keep, true);
  const a = document.createElement('a');
  a.href = '{BOARD}/items/7'; a.target = '_blank'; a.textContent = 'item';
  document.body.append(a); a.click(); a.remove();
  document.removeEventListener('click', keep, true);
  return got; }})()"""


@pytest.mark.parametrize("served", [FRONT], indirect=True)
@pytest.mark.parametrize("ua, listed, moved", [(APP, True, True), (PLAIN, True, False), (APP, False, False)], ids=["app", "browser", "app-unlisted"])
def test_a_press_on_an_item_link(served, browser, monkeypatch, ua, listed, moved):
    monkeypatch.setenv("SALA_BOARD_URL", BOARD)
    monkeypatch.setenv("SALA_BOARD_ORIGINS", served["url"] if listed else "")
    served["settings"].stackshot_web, served["settings"].home_board = BOARD, "quay"
    browser.send("Emulation.setUserAgentOverride", {"userAgent": ua})
    browser.open(f"{served['url']}/v3/s/demo")
    browser.wait_ready(CHAT_READY)
    assert browser.evaluate(PRESS) == (served["url"] + "/quay/items/7" if moved else BOARD + "/items/7")
    page = browser.evaluate(f"SalaAnswerFrame.address('{BOARD}/items/7').page")
    assert page == (served["url"] + "/quay" if moved else BOARD) + "/items/7"
    if moved:   # the tap, followed: the page lands on the item's one address, with no home page between
        browser.evaluate_navigating(f"const a = document.createElement('a'); a.href = '{BOARD}/items/7/brief'; document.body.append(a); a.click()")
        assert wait_for(browser, f"location.href === '{served['url']}/quay/items/7'", 10.0), browser.evaluate("location.href")
