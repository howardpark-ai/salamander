"""A row of the "Answer in preparation" band says a one-line summary and a press on it goes to his prompt in the chat (a headless Chromium; skipped where none is
installed, GitHub CI runs it). All names and texts are invented.

At 1280 and 390 px:
  - the row's text is the summary the server sent (here Korean, for a Korean prompt), on one line, and is not his prompt;
  - a press on the row scrolls the chat to the prompt the row names (its `mid`) and lights it, with no expand control on the row.
"""

from __future__ import annotations

import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_layer_ui import write
from helpers_chat_onit_ui import ONIT_PANEL
from helpers_chat_session_view_ui import DESKTOP, PHONE, api_chat
from test_chat_layer_ui import open_chat
from test_chatturns import assistant, human


def ko(*codes) -> str:
    return "".join(chr(c) for c in codes)


SUMMARY = ko(0xBE4C, 0xB4DC, 0x20, 0xD655, 0xC778, 0xC744, 0x20, 0xC2DC, 0xC791, 0xD588, 0xC2B5, 0xB2C8, 0xB2E4, 0x2E)
ASKED = ko(0xB370, 0xBAA8, 0x20, 0xBE4C, 0xB4DC, 0xB97C, 0x20, 0xD655, 0xC778, 0xD574, 0x20, 0xC8FC, 0xC138, 0xC694) + " (user@example.test)"
TARGET = "demo-p3"


def thread() -> list[dict]:
    lines = []
    for n in range(1, 9):
        lines.append(human(ASKED if n == 3 else f"Filler request number {n}, " + "padding words " * 12, n, uuid=f"demo-p{n}"))
        lines.append(assistant(f"Filler reply number {n}. " + "more padding words " * 20, n))
    return lines


@pytest.mark.parametrize("size", [pytest.param(DESKTOP, id="1280"), pytest.param(PHONE, id="390")])
def test_the_row_says_the_summary_and_a_press_lights_his_prompt(served, browser, monkeypatch, size):
    write(served, *thread())
    now = int(time.time())
    doc = api_chat(waiting=[], motion=[{"mid": TARGET, "text": SUMMARY, "state": "working", "sent": now - 300}])
    open_chat(browser, served, monkeypatch, size, doc=doc)
    assert wait_for(browser, f"document.querySelectorAll('#{ONIT_PANEL} .back-row').length === 1", 20.0)
    assert wait_for(browser, "document.querySelectorAll('#chat > .msg[data-uuid]').length >= 8", 20.0)
    row = browser.evaluate(f"""(() => {{ const r = document.querySelector('#{ONIT_PANEL} .back-row'), t = r.querySelector('.wait-title, .wait-link');
      return {{ title: t.textContent, h: t.getBoundingClientRect().height, lh: parseFloat(getComputedStyle(t).lineHeight) || 20, toggles: r.querySelectorAll('.ans-toggle, details, [aria-expanded]').length }}; }})()""")
    assert row["title"] == SUMMARY and "example.test" not in row["title"] and row["h"] <= row["lh"] * 1.5 and row["toggles"] == 0, row
    browser.evaluate(f"document.querySelector('#{ONIT_PANEL} .back-row').click(); ''")
    assert wait_for(browser, f"!!document.querySelector('#chat > .msg.search-hit')", 20.0)
    lit = browser.evaluate("""(() => { const m = document.querySelector('#chat > .msg.search-hit'), b = m.getBoundingClientRect();
      return { uuid: m.dataset.uuid, inView: b.bottom > 0 && b.top < innerHeight }; })()""")
    assert lit["uuid"] == TARGET and lit["inView"], lit
