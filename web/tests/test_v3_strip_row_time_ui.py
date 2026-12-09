"""The time of a strip row keeps ONE place, whatever button the row carries, in a headless Chromium (conftest.py: `served`, `browser`; GitHub CI runs it).

The rule: in the open "On it" list of the chat at `/v3/chat`, the "how long ago" of a row (`.v3-ago`) ends at the same x on every row and keeps its place
when a row changes state: a row that is Working (no button), a row that is Reply ready (a button, no extra column content), the same row after a tap (Waiting: the
turn the tap sent waits to be read; no button) and after the turn is cancelled (Reply ready again). The 64 px column at the row's end that every row keeps, whatever it
holds, keeps the time from being squeezed to the left on one row while the next row's time sits at the edge. Rows that say the same words (the tapped row and the second
open line: "2 hours ago") also keep the same left edge.

Held at 1280 x 800 and 390 x 844, in light and in dark, in English and in Korean, with the outbox answered in the page (the tap and the cancel are the page's own calls
to api/outbox, the server's side is test_chat_ready_tap.py): the time's right and left edges are the same on every row and in every state, no row has an Undo button
(there is none), the waiting row is no button, and nothing scrolls sideways. Set STRIP_SHOTS to a folder to save a screenshot of the open list per state.
All names are invented."""

from __future__ import annotations

import os
import time

import pytest

from helpers_board_items_ui import wait_for
from test_chat_motion_done import write_motion
from helpers_chat_onit_ui import ONIT_TAB, PIN, click, open_strip, phone
from helpers_chat_ready_row_tap_ui import STUB
from helpers_chat_session_view_ui import api_chat, open_page
from helpers_v3_shell import visits  # noqa: F401  (autouse)
from helpers_v3_strip_ui import DESKTOP, open_v3, scheme

ROWS = "[...document.querySelectorAll('#chat-strip-onit-panel .wait-row')]"
READY = "document.querySelector('#chat-strip-onit-panel .back-row.ready, #chat-strip-onit-panel .back-row.tapped')"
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

    assert browser.evaluate(STUB)
    click(browser, READY)                                   # a tap on the ready row: its turn is queued (a busy session) and the row says Waiting
    states.append(("2-waiting", settled(browser, f"{READY}.classList.contains('tapped') && !{READY}.querySelector('.back-undo') && !{READY}.hasAttribute('role')")))
    shot(browser, f"{tag}-2-waiting")

    browser.evaluate(f"{READY}.querySelector('.tap-cancel').click(); ''")   # the row's own Cancel: the turn has no bubble
    assert wait_for(browser, "typeof window.__answer === 'function'", 10.0)
    browser.evaluate("__answer(200, {ok: true, messages: []}); setTimeout(loadChatMarks, 300); ''")
    states.append(("3-after-cancel", settled(browser, f"{READY}.classList.contains('ready') && !{READY}.querySelector('.back-undo')")))
    shot(browser, f"{tag}-3-cancelled")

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
            assert r["undo"] is None, ("there is no Undo button any more", name, r)
    assert any(r["state"] in ("Waiting", "\ub300\uae30 \uc911") for r in states[1][1]["rows"]), "the tapped row says Waiting"
    assert not any(r["state"] in ("Waiting", "\ub300\uae30 \uc911") for r in states[2][1]["rows"]), "a cancel brings the row back"


def sent_rows(now: int) -> list[dict]:
    """A computed row whose work just ended (`at`, 5 s ago) for a request sent 5 minutes ago (`sent`), and a row with no `sent` that began 2 hours ago."""
    return [{"text": "Sent line", "at": now - 5, "sent": now - 300},
            {"text": "Stored line", "at": now - 2 * 3600 - 5}]


# the label and the tooltip of each On it row, by the row's words (paintBackRow draws them in `.wait-meta > span`, which v3 hides; v3-strip.js draws `.v3-ago`)
LABELS = """(sel) => Object.fromEntries([...document.querySelectorAll('#chat-strip-onit-panel .wait-row')].map((r) => { const n = r.querySelector(sel);
  return [r.querySelector('.wait-subj').textContent, { label: n.textContent, tip: n.getAttribute('title') || '' }]; }))"""


def test_a_v3_strip_row_shows_when_the_request_was_sent(served, browser, monkeypatch):
    now = int(time.time())
    open_v3(browser, served, monkeypatch, DESKTOP, doc=api_chat(waiting=[], motion=sent_rows(now)))
    assert wait_for(browser, f"{ROWS}.length === 2 && {ROWS}.every((r) => r.querySelector('.v3-ago').textContent.length > 0)", 15.0)
    got = browser.evaluate(f"({LABELS})('.v3-ago')")
    assert got["Sent line"]["label"] == "5 min ago", got          # the sent time, not the row's own "just now"
    assert got["Stored line"]["label"] == "2 hours ago", got      # a row with no `sent` keeps the time it was set
    assert got["Sent line"]["tip"] != got["Stored line"]["tip"] != "", got


def test_a_back_rows_own_paint_shows_when_the_request_was_sent(served, browser, monkeypatch):
    now = int(time.time())
    open_strip(browser, served, monkeypatch, DESKTOP, hash_="v3/chat", motion=sent_rows(now))
    click(browser, ONIT_TAB)
    assert wait_for(browser, f"{ROWS}.length === 2", 15.0)
    got = browser.evaluate(f"({LABELS})('.wait-meta > span')")
    assert got["Sent line"]["label"] == "5 min ago", got
    assert got["Stored line"]["label"] == "2 hours ago", got
    assert got["Sent line"]["tip"] != got["Stored line"]["tip"] != "", got
    assert browser.evaluate(f"{ROWS}.find((r) => r.textContent.includes('Sent line')).title") == got["Sent line"]["tip"], got
