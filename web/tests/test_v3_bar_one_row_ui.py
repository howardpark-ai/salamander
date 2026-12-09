"""The /v3 page's bar is ONE row on a phone, 360 to 430 px wide, with Advanced off and on and in both languages, in a headless Chromium (skipped when none is
installed; GitHub CI runs it). All names are invented. The world is the chat strip's: two lines in "Your move", one in "On it".
At 360, 390 and 412 px, in English and in Korean, with Advanced off and on, in light and dark:
  - the bar is one row: at most 46 px high, the tabs' top is the top of the drawer's button and of the buttons' row, the bar does not scroll sideways;
  - every tab and button box lies inside the bar and is at least 36 px tall and 36 px wide;
  - the tab words are the same in both languages (English: Your move and On it; Korean: two words, spelled with chr());
  - a tap on a tab opens its list under the bar, as wide as the bar, and a second tap closes it.
Also, at 360 px the tabs and the three buttons and a fourth 36 px button fit one row."""

from __future__ import annotations

import json
import urllib.request

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat
from helpers_v3_bar_ui import chat_at

KO = {"move": "".join(chr(c) for c in (0xB0B4, 0x20, 0xCC28, 0xB840)), "onit": "".join(chr(c) for c in (0xC9C4, 0xD589, 0x20, 0xC911))}
EN = {"move": "Your move", "onit": "On it"}

ROW = r"""(() => {
  const q = (s) => document.querySelector(s);
  const shown = (e) => !!e && e.getClientRects().length > 0;
  const box = (e) => { const b = e.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom, w: b.width, h: b.height }; };
  const bar = q('#v3-bar');
  const ids = ['#v3-rail-open', '#shell-btn', '#menu-reload', '#top-menu-btn'];
  const parts = {};
  for (const s of ids) { const e = q(s); if (shown(e)) parts[s] = box(e); }
  const tabs = [...document.querySelectorAll('#chat-strip-wait .wait-tab')].map(box);
  const who = q('#v3-rail-who');
  return { w: innerWidth, bar: box(bar), scroll: [bar.scrollWidth, bar.clientWidth], page: [document.documentElement.scrollWidth, innerWidth], parts, tabs,
           text: [...document.querySelectorAll('#chat-strip-wait .wait-tab')].map((t) => t.textContent.trim()),
           who: shown(who) ? box(who) : null }; })()"""

PANEL = r"""(() => { const p = document.querySelector('#chat-strip-wait .wait[role="tabpanel"]:not([hidden])'); if (!p) return null;
  const b = p.getBoundingClientRect(), bar = document.querySelector('#v3-bar').getBoundingClientRect();
  return { t: b.top, l: b.left, r: b.right, barB: bar.bottom, barL: bar.left, barR: bar.right }; })()"""


def set_lang(served, lang):
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"lang": lang}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()


def row_at(browser, served, monkeypatch, width, lang, advanced, scheme="dark"):
    set_lang(served, lang)
    waiting = [{"id": f"item#{n}", "subject": f"Move number {n}", "url": f"https://example.com/moves/{n}"} for n in range(1, 11)]   # a count of 10, as a busy day has
    chat_at(browser, served, monkeypatch, (width, 800), scheme, advanced=advanced, doc=api_chat(waiting=waiting))
    return browser.evaluate(ROW)


def check_one_row(m, lang, width):
    bar = m["bar"]
    assert bar["h"] <= 46, m
    assert m["scroll"][0] <= m["scroll"][1] and m["page"][0] <= m["page"][1], m
    assert len(m["tabs"]) == 2, m
    words = KO if lang == "ko" else EN
    assert [t.split(" " + chr(0xB7) + " ")[0] for t in m["text"]] == [words["move"], words["onit"]], m
    everything = list(m["tabs"]) + list(m["parts"].values())
    top = min(b["t"] for b in everything)
    for b in everything:
        assert b["t"] - top <= 8 and b["h"] >= 36 and b["w"] >= 36, (b, m)
        assert b["l"] >= bar["l"] - 0.5 and b["r"] <= bar["r"] + 0.5 and b["t"] >= bar["t"] - 0.5 and b["b"] <= bar["b"] + 0.5, (b, m)
    for b in m["tabs"]:
        assert b["t"] - bar["t"] <= 1 and b["h"] >= 40, (b, m)
    rects = sorted(everything, key=lambda b: b["l"])
    for a, b in zip(rects, rects[1:]):
        assert a["r"] <= b["l"] + 0.5, ("overlap", a, b, m)


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("advanced", [False, True], ids=["adv-off", "adv-on"])
@pytest.mark.parametrize("lang", ["en", "ko"])
@pytest.mark.parametrize("width", [360, 390, 412])
def test_the_bar_is_one_row_on_a_phone(served, browser, monkeypatch, width, lang, advanced, scheme):
    m = row_at(browser, served, monkeypatch, width, lang, advanced, scheme)
    check_one_row(m, lang, width)


@pytest.mark.parametrize("advanced", [False, True], ids=["adv-off", "adv-on"])
@pytest.mark.parametrize("width", [360, 412])
def test_a_tab_opens_its_list_under_the_bar_and_a_second_tap_closes_it(served, browser, monkeypatch, width, advanced):
    row_at(browser, served, monkeypatch, width, "en", advanced)
    for key in ("move", "onit"):
        browser.evaluate("document.querySelector('#chat-strip-wait .wait-tab[data-list=\"%s\"]').click()" % key)
        assert wait_for(browser, "!!document.querySelector('#chat-strip-wait .wait[role=\"tabpanel\"]:not([hidden])')", 10.0)
        p = browser.evaluate(PANEL)
        assert p["t"] >= 44 - 1 and p["t"] <= p["barB"] + 1, p   # under the 44 px row, inside the bar's box the open list makes taller
        assert abs(p["l"] - p["barL"]) <= 1 and abs(p["r"] - p["barR"]) <= 1, p
        browser.evaluate("document.querySelector('#chat-strip-wait .wait-tab[data-list=\"%s\"]').click()" % key)
        assert wait_for(browser, "!document.querySelector('#chat-strip-wait .wait[role=\"tabpanel\"]:not([hidden])')", 10.0)


# a fourth button of the same size added to the right-hand group (the call button that is to come)
FOURTH = r"""(() => { const end = document.querySelector('#v3-bar-end'); const b = document.createElement('button'); b.id = 'probe-call';
  b.style.cssText = 'box-sizing:border-box;width:36px;min-width:36px;height:36px;margin:0;padding:0;border:0;flex:none'; end.insertBefore(b, end.firstChild); })()"""


@pytest.mark.parametrize("advanced", [False, True], ids=["adv-off", "adv-on"])
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_the_row_holds_down_to_360_px_with_a_fourth_button(served, browser, monkeypatch, lang, advanced):
    row_at(browser, served, monkeypatch, 360, lang, advanced)
    browser.evaluate(FOURTH)
    m = browser.evaluate(ROW)
    assert m["bar"]["h"] <= 46 and m["scroll"][0] <= m["scroll"][1], m
    assert all(b["t"] - m["bar"]["t"] <= 8 for b in m["tabs"]), m
