"""A reply that is only `[quiet]`, drawn in a headless Chromium (the server's rule and the page's rule in node are test_quiet_reply.py).

A background agent that has nothing for the owner answers `[quiet]` and nothing else. The session view draws that as one small dim line ("no news"), not a
bubble; replies of that kind that follow one another are one line with a count ("no news x3"); a reply that merely contains the marker is drawn as any reply; and
a quiet reply is no new message (no "new messages" mark on the jump button). Held at 1280 x 800 and 390 x 844 against the real server and a real transcript.

What a wrong answer costs: a flood of full bubbles for replies with nothing in them, a real reply hidden because it mentioned the marker, one line per quiet
reply, or a "new messages" mark for a reply with no news. Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped;
GitHub CI runs it. All names are invented."""

from __future__ import annotations

import time

import pytest

from conftest import NAME, transcript_file, transcript_line

WAIT = "document.querySelectorAll('#chat > .msg').length >= %d"

LINES = """(() => { const chat = document.querySelector('#chat');
  const quiet = [...chat.querySelectorAll(':scope > .msg.quiet')];
  return { quiet: quiet.map((n) => ({ text: (n.querySelector('.lbl') || {}).textContent, bubbles: n.querySelectorAll('.bubble, .copybar, details').length,
                                    h: Math.round(n.getBoundingClientRect().height), sw: chat.scrollWidth <= chat.clientWidth + 1 })),
           order: [...chat.querySelectorAll(':scope > .msg')].map((n) => n.classList.contains('quiet') ? 'quiet' : n.textContent.trim().slice(0, 24)),
           jump: (document.querySelector('#jump') || {}).textContent || '' }; })()"""


def say(text: str, uuid: str) -> str:
    return transcript_line("assistant", [{"type": "text", "text": text}], uuid, model="claude-opus-5-5")


def ask(text: str, uuid: str) -> str:
    return transcript_line("user", [{"type": "text", "text": text}], uuid, human=True)


TRANSCRIPT = (
    ask("Check the board.", "u-1") + say("Nothing is due.", "a-1")
    + say("[quiet]", "q-1") + say("  [quiet]\n", "q-2") + say("[quiet]", "q-3")
    + ask("And now?", "u-2") + say("The board says [quiet] in its title.", "a-2")
    + say("[quiet]", "q-4"))


@pytest.mark.parametrize("w,h,mobile", [(1280, 800, False), (390, 844, True)])
def test_a_quiet_reply_is_one_dim_line_and_a_run_of_them_is_one_line_with_a_count(served, browser, w, h, mobile):
    transcript_file(served).write_text(TRANSCRIPT)
    browser.send("Emulation.setDeviceMetricsOverride", {"width": w, "height": h, "deviceScaleFactor": 1, "mobile": mobile})
    browser.open(f"{served['url']}/#s={NAME}")
    browser.wait_ready(WAIT % 6)
    got = browser.evaluate(LINES)
    assert [q["text"] for q in got["quiet"]] == ["no news ×3", "no news"], got
    for q in got["quiet"]:
        assert q["bubbles"] == 0 and q["h"] <= 30 and q["sw"], q       # one compact line: no bubble, no copy row, no fold, no sideways scroll
    assert got["order"][2] == "quiet" and got["order"][-1] == "quiet" and got["order"].count("quiet") == 2, got
    page = browser.evaluate("document.querySelector('#chat').innerText")
    assert "The board says [quiet] in its title." in page, "a reply that only contains the marker is drawn whole"
    assert page.count("[quiet]") == 1, "no reply that is only the marker shows its text"


def test_a_quiet_reply_that_arrives_while_the_page_is_open_joins_the_line_and_is_no_new_message(served, browser):
    transcript_file(served).write_text(ask("Check the board.", "u-1") + say("Nothing is due.", "a-1") + say("[quiet]", "q-1"))
    browser.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False})
    browser.open(f"{served['url']}/#s={NAME}")
    browser.wait_ready(WAIT % 3)
    with transcript_file(served).open("a", encoding="utf-8") as f:
        f.write(say("[quiet]", "q-2"))
    ok = False
    for _ in range(100):
        if browser.evaluate("((document.querySelector('#chat > .msg.quiet') || document).querySelector('.lbl') || {}).textContent") == "no news ×2":
            ok = True
            break
        time.sleep(0.1)
    assert ok, browser.evaluate(LINES)
    got = browser.evaluate(LINES)
    assert len(got["quiet"]) == 1 and got["order"].count("quiet") == 1, got
    assert "new" not in got["jump"].lower(), got
