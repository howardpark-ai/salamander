"""The time of a strip row keeps ONE place, whatever button the row carries, in a headless Chromium (conftest.py: `served`, `browser`; GitHub CI runs it).

The rule: in the open "On it" list of the chat at `/v3/chat`, the "how long ago" of a row (`.v3-ago`) ends at the same x on every row and keeps its place
when a row changes state: a row that is Working (no button), a row that is Reply ready (no button), the same row after a tap (In chat, with the Undo button
at the row's end) and after Undo (Reply ready again). The Undo button has a column of its own that every row keeps, so the time is never squeezed to the left
of it on one row while the next row's time sits at the edge. Rows that say the same words (the tapped row and the second open line: "2 hours ago") also keep the same left edge.

Held at 1280 x 800 and 390 x 844, in light and in dark, in English and in Korean, with the real server answering (the tap and Undo are the page's own calls to
api/chat/released, not markup): the time's right and left edges are the same on every row and in every state, the time never touches the button (at least 4 px
between them), the button is at least 44 x 44 px, and nothing scrolls sideways. Set STRIP_SHOTS to a folder to save a screenshot of the open list per state.
All names are invented."""

from __future__ import annotations

import os
import time

import pytest

from test_board_items_ui import wait_for
from test_chat_motion_done import write_motion
from test_chat_onit_ui import IN_CHAT, ONIT_TAB, PIN, click, delivered_chat, phone
from test_chat_session_view_ui import open_page
from test_v3_shell import visits  # noqa: F401  (autouse)
from test_v3_strip_ui import scheme

ROWS = "[...document.querySelectorAll('#chat-strip-onit-panel .wait-row')]"
READY = "document.querySelector('#chat-strip-onit-panel .back-row.ready, #chat-strip-onit-panel .back-row.released')"
MEASURE = """(() => { const box = (n) => { const b = n.getBoundingClientRect(); return { left: b.left, right: b.right, top: b.top, bottom: b.bottom, w: b.width, h: b.height }; };
  return { rows: %s.map((r) => { const ago = r.querySelector('.v3-ago'), undo = r.querySelector('.back-undo'), line = r.querySelector('.wait-line');
      return { cls: r.className, text: ago.textContent, ago: box(ago), undo: undo ? box(undo) : null, row: box(r), line: box(line), state: r.querySelector('.back-state').textContent }; }),
    sideways: document.documentElement.scrollWidth > innerWidth }; })()""" % ROWS


def lines(now: int) -> list[dict]:
    """Two open lines and one line the session marked ready (its reply is the held one), their ages 1, 2 and 2 hours (under the 3 hours after which a row turns amber and bold, so no row's face changes)."""
    return [{"text": "First open line", "at": now - 3600 - 5},
            {"text": "Second open line", "at": now - 2 * 3600 - 5},
            {"text": "Ready line", "at": now - 2 * 3600 - 5, "ready": now - 50}]


def settled(browser, want: str) -> dict:
    """Read until two reads 100 ms apart agree (the page's fonts and the strip's own redraw), with `want` true on the page."""
    assert wait_for(browser, want, 15.0), want
    last = None
    for _ in range(50):
        now = browser.evaluate(MEASURE)
        if now == last:
            return now
        last = now
        time.sleep(0.1)
    raise AssertionError(f"the strip kept changing: {last}")


def shot(browser, name: str) -> None:
    folder = os.environ.get("STRIP_SHOTS")
    if not folder:
        return
    os.makedirs(folder, exist_ok=True)
    r = browser.evaluate("(() => { const b = document.querySelector('#chat-strip-wait').getBoundingClientRect(); return { x: b.left, y: b.top, w: b.width, h: b.height }; })()")
    data = browser.send("Page.captureScreenshot", {"format": "png", "clip": {"x": r["x"], "y": r["y"], "width": r["w"], "height": min(r["h"], 400), "scale": 1}})
    import base64
    with open(os.path.join(folder, name + ".png"), "wb") as f:
        f.write(base64.b64decode(data["data"]))


@pytest.mark.parametrize("lang", ["en", "ko"])
@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
@pytest.mark.parametrize("width", [1280, 390])
def test_the_time_of_a_row_has_one_place_on_every_row_and_in_every_state(served, browser, monkeypatch, width, dark, lang):
    delivered_chat(served)
    write_motion(served["settings"].motion_dir, served["name"], lines(int(time.time())))
    size = (width, 800 if width > 700 else 844)
    open_page(browser, served, monkeypatch, size, hash_="v3/chat", layer=True, ready=False)
    scheme(browser, dark)
    assert wait_for(browser, f"!document.querySelector('#chat-strip').hidden && !{PIN}.hidden", 15.0)
    if width < 700:
        phone(browser, width)
    if lang == "ko":
        browser.evaluate("SalaI18n.setLang('ko'); ''")
    click(browser, ONIT_TAB)
    tag = f"{width}-{'dark' if dark else 'light'}-{lang}"
    every_row_has_a_time = f"{ROWS}.length === 3 && {ROWS}.every((r) => r.querySelector('.v3-ago').textContent.length > 0)"
    states = [("1-working-and-ready", settled(browser, every_row_has_a_time + f" && !!{READY} && {READY}.classList.contains('ready')"))]
    shot(browser, f"{tag}-1-ready")

    click(browser, READY)                                   # a tap on the ready row: its reply goes to the chat and the row is gray with an Undo
    states.append(("2-in-chat", settled(browser, f"{IN_CHAT} && {READY}.classList.contains('released') && !!{READY}.querySelector('.back-undo')")))
    shot(browser, f"{tag}-2-in-chat")

    browser.evaluate(READY + ".querySelector('.back-undo').click(); ''")        # Undo: ready again, no button
    states.append(("3-after-undo", settled(browser, f"{READY}.classList.contains('ready') && !{READY}.querySelector('.back-undo')")))
    shot(browser, f"{tag}-3-undone")

    rights, lefts = [], []
    for name, s in states:
        assert len(s["rows"]) == 3 and not s["sideways"], (name, s)
        for r in s["rows"]:
            rights.append((name, r["cls"], round(r["ago"]["right"], 1)))
            lefts.append((r["text"], r["cls"], round(r["ago"]["left"], 1), name))
    # THE ONE PLACE: the right edge is the same on all nine rows (three rows in three states), and so is the left edge of the same words
    assert max(x[2] for x in rights) - min(x[2] for x in rights) <= 0.6, rights
    for text in {x[0] for x in lefts}:   # the same words: the same left edge (a different digit may be a pixel wider in a fallback face)
        same = [x[2] for x in lefts if x[0] == text]
        assert max(same) - min(same) <= 0.6, lefts
    for name, s in states:
        for r in s["rows"]:
            assert r["ago"]["right"] <= r["row"]["right"] and r["ago"]["left"] >= r["row"]["left"], (name, r)
            if r["undo"]:
                assert r["undo"]["w"] >= 44 and r["undo"]["h"] >= 44, (name, r)
                assert r["undo"]["right"] <= r["row"]["right"] + 0.5 and r["ago"]["right"] + 4 <= r["undo"]["left"], f"the time touches the button: {r}"
    assert any(r["undo"] for r in states[1][1]["rows"]), "the tapped row carries the Undo button"
