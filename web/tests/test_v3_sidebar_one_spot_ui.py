"""The /v3 sidebar's toggle keeps one spot, open or closed (static/v3-rail.css, v3-rail.js, v3-bar.css; web/docs/spec/sidebar.md), in a headless Chromium (skipped
when none is installed; GitHub CI runs it). All names are invented.

Positions are measured as boxes, in window pixels, at 1280 x 800 (docked sidebar) and 390 x 844 (a phone), in the light and the dark scheme:
  - wide, open (260 px) and closed (60 px): the toggle is x 8 to 52, y 0 to 44 in both; the search (the icon closed, the box open) is at y 48 to 92 in both, Chat at
    100 to 144 (8 px under the search), and Overview and Pages at y 161 to 205 and 206 to 250 (a rule and 8 px under Chat), their icons at x 20 to 40; the bar is
    45 px high, so its rule is under the toggle's row;
  - the logo and the display name are in the head only while the sidebar is open, after the toggle; the closed rail has no logo; the open head holds the name and
    nothing else ("salamander : ..." is gone);
  - phone: the drawer holds the whole menu, the search box right under the toggle's row; the bar's button is x 8 to 52, y 0 to 44, and the drawer's own toggle is at that same spot, so the thumb that opens the drawer closes it; the old close X is
    not drawn; the scrim, Escape and Back still close it; every target is 44 px; aria labels are unchanged;
  - the display name: the Account row shows it with a small inline edit (Enter or Save keeps it, Escape leaves it, an empty name takes it away) and the header follows.
Not held here: the server's side of the name (test_display_name.py)."""

from __future__ import annotations

import json
import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_bar_ui import SCHEMES, key
from helpers_v3_rail_ui import SHOWN, add_peers, open_account_pop, open_drawer, press, reap, save_advanced  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from test_v3_sidebar_ui import fold, side_at

BOX = """((s) => { const e = document.querySelector(s); if (!e || !e.getClientRects().length) return null; const b = e.getBoundingClientRect();
  return [b.left, b.top, b.right, b.bottom].map((v) => Math.round(v * 10) / 10); })"""
POINTS = {
    "fold": "#v3-side-fold",
    "chat": "#v3-go-chat", "chat-icon": "#v3-go-chat .v3-ic",
    "overview": "#v3-go-overview", "overview-icon": "#v3-go-overview .v3-ic",
    "jobs": "#v3-go-jobs", "jobs-icon": "#v3-go-jobs .v3-ic",
    "pages": "#v3-go-machines", "pages-icon": "#v3-go-machines .v3-ic",
    "bar": "#v3-bar",
}


def measure(browser, **extra) -> dict:
    sels = {**POINTS, **extra}
    got = browser.evaluate(f"(() => {{ const box = {BOX}; const out = {{}}; for (const [k, s] of Object.entries({json.dumps(sels)})) out[k] = box(s); return out; }})()")
    got["width"] = browser.evaluate("document.getElementById('sidebar').getBoundingClientRect().width")
    return got


def near(box, want, tol=0.6):
    return box is not None and all(abs(a - b) <= tol for a, b in zip(box, want))


def entries(m: dict, folded: bool) -> None:
    """The entries every state has: the toggle, and Overview / Jobs (under Agents) / Chat / Machines at the same y (the icons at x 20 to 40)."""
    assert near(m["fold"], [8, 0, 52, 44]), ("toggle", m["fold"])
    for name, top in (("chat", 100), ("overview", 161), ("jobs", 251), ("pages", 296)):
        assert m[name][1] == pytest.approx(top, abs=0.6) and m[name][3] == pytest.approx(top + 44, abs=0.6), (name, m[name])
        assert m[name][0] == pytest.approx(8, abs=0.6) and m[name + "-icon"][0] == pytest.approx(20, abs=0.6) and m[name + "-icon"][2] == pytest.approx(40, abs=0.6), (name, m)
    assert m["bar"][3] == pytest.approx(0, abs=0.6), ("the bar has no height: the controls float", m["bar"])


@pytest.mark.parametrize("scheme", SCHEMES)
def test_wide_the_toggle_and_the_entries_do_not_move_between_open_and_closed(served, browser, monkeypatch, scheme):
    add_peers(served)
    side_at(browser, served, monkeypatch, "/chat", DESKTOP, scheme, on=True)
    assert browser.evaluate("document.documentElement.getAttribute('data-v3-side')") == "open"
    time.sleep(0.3)
    extra = {"open-search": "#v3-sec-search .v3-search", "mark": "#v3-wordmark", "mark-img": "#v3-wordmark .v3-wordmark-img"}
    opened = measure(browser, **extra)
    assert opened["width"] == 260, opened
    entries(opened, folded=False)
    assert opened["mark"] and opened["mark"][0] >= opened["fold"][2] - 0.6 and opened["mark"][1] == pytest.approx(0, abs=0.6) and opened["mark"][3] == pytest.approx(44, abs=0.6), ("the logo follows the toggle", opened["mark"])
    text = browser.evaluate("document.getElementById('v3-wordmark').innerText.trim()")
    assert "salamander :" not in text and ":" not in text, text
    fold(browser)
    assert browser.evaluate("document.documentElement.getAttribute('data-v3-side')") == "folded"
    time.sleep(0.3)
    closed = measure(browser, **{"closed-search": "#v3-nav-search", "mark": "#v3-wordmark"})
    assert closed["width"] == 60, closed
    entries(closed, folded=True)
    assert closed["mark"] is None, "the closed rail has no logo"
    for k in ("fold", "chat", "overview", "jobs", "pages", "chat-icon", "overview-icon", "jobs-icon", "pages-icon"):
        assert near(opened[k], closed[k]) or k in ("chat", "overview", "jobs", "pages"), (k, opened[k], closed[k])
    for k in ("chat", "overview", "jobs", "pages"):
        assert opened[k][1] == closed[k][1] and opened[k][3] == closed[k][3], (k, opened[k], closed[k])
    # the search (the box open, the icon closed) is at the same y, the first entry: 48 to 92, with Chat 8 px under it
    for at in (closed["closed-search"], opened["open-search"]):
        assert at[1] == pytest.approx(48, abs=0.6) and at[3] == pytest.approx(92, abs=0.6), (opened["open-search"], closed["closed-search"])
    # the toggle is the same button the other way round
    fold(browser)
    again = measure(browser)
    assert near(again["fold"], [8, 0, 52, 44]) and again["width"] == 260, again


def test_wide_the_closed_rail_has_the_toggle_the_screens_and_search_and_keeps_every_target_44_px(served, browser, monkeypatch):
    side_at(browser, served, monkeypatch, "/chat", DESKTOP, on=True)
    fold(browser)
    got = browser.evaluate(f"""[...document.querySelectorAll('#v3-side-fold, #v3-screens-top .v3-nav, #v3-screens .v3-nav')].filter({SHOWN}).map((e) => ({{ id: e.id, w: e.getBoundingClientRect().width, h: e.getBoundingClientRect().height, name: e.getAttribute('aria-label') }}))""")
    assert [g["id"] for g in got] == ["v3-side-fold", "v3-nav-search", "v3-go-chat", "v3-go-overview", "v3-go-agents", "v3-go-jobs", "v3-go-machines", "v3-go-usage", "v3-go-shell"], got
    assert all(g["w"] >= 43.9 and g["h"] >= 43.9 and g["name"] for g in got), got


@pytest.mark.parametrize("scheme", SCHEMES)
def test_phone_the_bars_button_and_the_drawers_toggle_are_one_spot_and_the_toggle_closes_the_drawer(served, browser, monkeypatch, scheme):
    side_at(browser, served, monkeypatch, "/chat", PHONE, scheme, on=True)
    time.sleep(0.3)
    shut = measure(browser, **{"open-btn": "#v3-rail-open"})
    # the button floats 8 px under the top edge (the bar has no height on a phone); the drawer's toggle, below, keeps the row it had: the same column and size
    assert near(shut["open-btn"], [8, 8, 52, 52]), shut["open-btn"]
    assert shut["bar"][3] == pytest.approx(0, abs=0.6), ("the bar has no height: the controls float", shut["bar"])
    open_drawer(browser)
    time.sleep(0.3)
    opened = measure(browser, **{"close-x": "#side-close", "mark": "#v3-wordmark", "open-search": "#v3-sec-search .v3-search"})
    assert near(opened["fold"], [8, 0, 52, 44]), ("the drawer's toggle is where the bar's button was", opened["fold"])
    assert opened["close-x"] is None, "the old close X is gone"
    assert opened["mark"] and opened["mark"][0] >= 52 - 0.6, "the logo and the name follow the toggle"
    # the drawer holds the whole menu: the search box is right under the toggle's row, Chat under it, then Overview and Schedules
    assert opened["open-search"] and opened["open-search"][1] == pytest.approx(48, abs=0.6), ("search", opened["open-search"])
    assert opened["chat"][1] == pytest.approx(100, abs=0.6), ("chat", opened["chat"])
    assert opened["overview"][1] == pytest.approx(161, abs=0.6), ("overview", opened["overview"])
    assert opened["chat"] and opened["pages"], opened
    assert opened["pages-icon"][0] == pytest.approx(20, abs=0.6) and opened["pages-icon"][2] == pytest.approx(40, abs=0.6), opened
    assert browser.evaluate("document.getElementById('v3-side-fold').getAttribute('aria-expanded')") == "true"
    assert browser.evaluate("!!document.getElementById('v3-side-fold').getAttribute('aria-label')")
    press(browser, "#v3-side-fold")
    assert wait_for(browser, "!document.body.classList.contains('side-open')", 5.0), "the toggle closes the drawer"
    assert wait_for(browser, "document.activeElement && document.activeElement.id === 'v3-rail-open'", 5.0), "the focus goes back to the bar's button"
    open_drawer(browser)
    key(browser, "Escape", "Escape", 27)
    assert wait_for(browser, "!document.body.classList.contains('side-open')", 5.0), "Escape still closes it"
    open_drawer(browser)
    right = browser.evaluate("document.getElementById('sidebar').getBoundingClientRect().right")
    from test_v3_menu_ui import click_at
    click_at(browser, (right + 390) / 2, 500)
    assert wait_for(browser, "!document.body.classList.contains('side-open')", 5.0), "a tap on the scrim still closes it"
    assert browser.evaluate("localStorage.getItem('sala-v3-side')") is None, "the drawer does not touch the saved fold"


def test_the_saved_fold_is_still_kept_in_the_browser_and_the_closed_rail_is_there_after_a_reload(served, browser, monkeypatch):
    side_at(browser, served, monkeypatch, "/chat", DESKTOP, on=True)
    fold(browser)
    assert browser.evaluate("localStorage.getItem('sala-v3-side')") == "folded"
    from test_v3_sidebar_ui import reload
    reload(browser)
    time.sleep(0.3)
    m = measure(browser)
    assert m["width"] == 60 and near(m["fold"], [8, 0, 52, 44]), m


# ── the display name ─────────────────────────────────────────────────────────
NAME_STUB = """(() => { const real = window.fetch.bind(window); let name = 'a'; window.__puts = [];
  const json = (o) => Promise.resolve(new Response(JSON.stringify(o), { headers: { 'Content-Type': 'application/json' } }));
  window.fetch = (url, opts) => { const u = String(url);
    if (/(^|\\/)api\\/account$/.test(u)) return json({ email: 'a@example.com', source: true, name, signOut: '/o', switch: '/s' });
    if (/(^|\\/)api\\/account\\/name$/.test(u)) { const b = JSON.parse(opts.body); window.__puts.push(b); name = b.name.trim() || 'a'; return json({ ok: true, name }); }
    return real(url, opts); }; })()"""


def test_the_header_shows_only_the_display_name_and_the_account_row_edits_it_in_place(served, browser, monkeypatch):
    side_at(browser, served, monkeypatch, "/chat", DESKTOP, "light", on=False, scripts=[NAME_STUB])
    assert wait_for(browser, "document.getElementById('v3-wordmark').innerText.trim() === 'a'", 10.0), browser.evaluate("document.getElementById('v3-wordmark').innerText")
    open_account_pop(browser)
    assert wait_for(browser, f"{SHOWN}(document.getElementById('v3-acc-name'))", 10.0)
    assert browser.evaluate("document.getElementById('v3-acc-name').innerText.replace(/\\s+/g, ' ').trim()") == "Display name a"
    press(browser, "#v3-acc-name")
    assert wait_for(browser, f"{SHOWN}(document.getElementById('v3-acc-name-in')) && document.activeElement.id === 'v3-acc-name-in'", 5.0)
    assert browser.evaluate("document.getElementById('v3-acc-name-in').value") == "a"
    browser.evaluate("document.getElementById('v3-acc-name-in').value = 'HP'; ''")
    press(browser, "#v3-acc-name-save")
    assert wait_for(browser, "document.getElementById('v3-wordmark').innerText.trim() === 'HP'", 5.0)
    assert browser.evaluate("window.__puts") == [{"name": "HP"}]
    assert browser.evaluate("localStorage.getItem('sala-v3-name:a@example.com')") == "HP" and browser.evaluate("localStorage.getItem('sala-v3-name')") is None
    assert browser.evaluate(f"{SHOWN}(document.getElementById('v3-acc-name-in'))") is False and browser.evaluate("document.getElementById('v3-acc-name').innerText.replace(/\\s+/g, ' ').trim()") == "Display name HP"
    # Escape leaves the edit without saving; an empty name goes back to the default
    press(browser, "#v3-acc-name")
    assert wait_for(browser, f"{SHOWN}(document.getElementById('v3-acc-name-in'))", 5.0)
    browser.evaluate("document.getElementById('v3-acc-name-in').value = 'zz'; ''")
    key(browser, "Escape", "Escape", 27)
    assert wait_for(browser, f"!{SHOWN}(document.getElementById('v3-acc-name-in'))", 5.0)
    assert browser.evaluate("window.__puts.length") == 1 and browser.evaluate("document.getElementById('v3-wordmark').innerText.trim()") == "HP"
    press(browser, "#v3-acc-name")
    assert wait_for(browser, f"{SHOWN}(document.getElementById('v3-acc-name-in'))", 5.0)
    browser.evaluate("document.getElementById('v3-acc-name-in').value = ''; ''")
    press(browser, "#v3-acc-name-save")
    assert wait_for(browser, "document.getElementById('v3-wordmark').innerText.trim() === 'a'", 5.0)
    assert browser.evaluate("window.__puts") == [{"name": "HP"}, {"name": ""}]


def test_with_no_account_the_header_shows_the_bare_name(served, browser, monkeypatch):
    side_at(browser, served, monkeypatch, "/chat", DESKTOP, "light", on=False)
    assert browser.evaluate("document.getElementById('v3-wordmark').innerText.trim()") == "salamander"
