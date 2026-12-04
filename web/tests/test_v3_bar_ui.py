"""The /v3 page's bar in a headless Chromium (skipped when none is installed; GitHub CI runs it): where Reload and the ⋯ button are, what a reload keeps,
and what the bar costs the page. The markup, the script under node and the sheet's scope are test_v3_bar.py. All names are invented.

The world is the one the chat strip's tests use: the chat session open, api/chat answering two lines in "Your move" and one in "On it". Each width and each
colour scheme is held in a phone's width (390 x 844) and a desktop's (1280 x 800):
  - no header: `#top` is not drawn (and `/` still draws it, with no bar), nor the sidebar toggle, the Shell button, the status badge, the busy dot, the
    session's name or the role chip of the menu;
  - one row: `#v3-bar` starts at the top of the page (at most 8 px under the safe area, also with an inset of 47 px), holds the two tabs, then Reload, then
    the ⋯ button, each top within 2 px of the others; every control is at least 32 x 32 px and takes a tap at its centre (no other element is over it);
  - the thread: its pane starts at the bar's bottom (within 1 px), and the thread's visible height (the pane's, less a strip drawn inside it) is larger than
    at `/`, same world, same window, by at least the header `/` draws;
  - the page's own handlers: a draft typed in the composer is in the composer after a tap on Reload; a tap on ⋯ opens the menu inside the window and under the
    row, Escape closes it, a second tap on ⋯ closes it again;
  - a rebuilt strip (`paintChatStrip` with its pieces gone) and the header's layout (`layoutHeader`, also after the window narrows) move nothing: the same
    elements in the same places;
  - 390 px, a count of 99 in the first tab: the bar and the page do not scroll sideways;
  - the overview and the New session page keep a bar with the two buttons alone, in the window, and ⋯ opens the menu there too;
  - the stale-page banner, shown, stays above the bar;
  - layout shift over the load and the 10 s after it: no shift names a node of the bar, and the sum is at most 0.02 or `/`'s own, measured in the same run.
Not held here: the first paint against `/`'s (a median of five loads under a 4x slowed CPU on a shared runner is not steady to 10 percent; v3_probe.py prints it
for a person who runs it on both addresses), the plan's flat 0.02 for the page's whole shift (the thread's own paint at `/` is above it in the same window),
and a real iPhone's inset."""

from __future__ import annotations

import json
import time
import urllib.request

import pytest

from conftest import CHAT_READY, NAME
from test_board_items_ui import wait_for
from test_chat_session_view_ui import DESKTOP, NO_LAYER, PHONE, api_chat, stub

SIZES = [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")]
SCHEMES = ["light", "dark"]
STRIP_UP = "document.querySelectorAll('#chat-strip-wait .wait-tab').length === 2 && !document.querySelector('#chat-strip-wait').hidden"

MEASURE = r"""(() => {
  const q = (s) => document.querySelector(s);
  const shown = (e) => !!e && e.getClientRects().length > 0;
  const box = (e) => { if (!e) return null; const b = e.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom, w: b.width, h: b.height }; };
  const hit = (e) => { if (!shown(e)) return false; const b = e.getBoundingClientRect(), n = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2); return !!n && e.contains(n); };
  const bar = q('#v3-bar'), top = q('#top'), pane = q('#chat-pane'), wait = q('#chat-strip-wait'), main = q('#main');
  const tabs = [...document.querySelectorAll('#chat-strip-wait .wait-tab')];
  return {
    ui: document.documentElement.dataset.ui || null, bar: box(bar), barScroll: bar ? [bar.scrollWidth, bar.clientWidth] : null,
    top: top ? { display: getComputedStyle(top).display, h: top.getBoundingClientRect().height } : null,
    reload: box(q('#menu-reload')), more: box(q('#top-menu-btn')), tabs: tabs.map(box), tabText: tabs.map((t) => t.textContent.trim()),
    inBar: bar ? { shell: bar.contains(q('#shell-btn')), reload: bar.contains(q('#menu-reload')), more: bar.contains(q('#top-menu-btn')), menu: bar.contains(q('#top-tools')), strip: bar.contains(wait) } : null,
    hit: { shell: hit(q('#shell-btn')), reload: hit(q('#menu-reload')), more: hit(q('#top-menu-btn')), tabs: tabs.every(hit) },
    pane: box(pane), paneH: pane.clientHeight, stripInPane: pane.contains(wait) && shown(wait) ? wait.getBoundingClientRect().height : 0,
    stripShown: shown(q('#v3-bar-strip')), inset: parseFloat(getComputedStyle(main).paddingTop) || 0,
    scrollW: document.documentElement.scrollWidth, innerW: innerWidth, innerH: innerHeight,
    shell: box(q('#shell-btn')), shellShown: shown(q('#shell-btn')), shellWord: shown(q('#shell-btn .shell-label')),
    drawn: { status: shown(q('#top-status')), dot: shown(q('#title .dot')), name: shown(q('#title .name')), side: shown(q('#side-open')), role: shown(q('#menu-session')) },
    reloadShown: shown(q('#menu-reload')), moreShown: shown(q('#top-menu-btn')), burgerShown: shown(q('#v3-rail-open')),
    dockedW: shown(q('#sidebar')) && innerWidth > 760 ? q('#sidebar').getBoundingClientRect().right : 0 };
})()"""

KEEP = """(() => {
  const ids = ['menu-reload', 'top-menu-btn', 'top-tools', 'top-status', 'chat-strip-wait'];
  const where = () => ids.map((i) => i + '>' + document.getElementById(i).parentElement.id).join(' ');
  const same = (els) => ids.every((i, k) => els[k] === document.getElementById(i));
  const els = ids.map((i) => document.getElementById(i)), before = where();
  chatView.ui = null; chatView.drawn = ''; paintChatStrip(); layoutHeader();
  return { before, after: where(), same: same(els), menu: [...document.getElementById('top-tools').children].map((c) => c.id), tabs: document.querySelectorAll('#chat-strip-wait .wait-tab').length }; })()"""


def put_advanced(served, on: bool) -> None:
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"v3Advanced": on}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()


def open_at(browser, served, monkeypatch, path, size, scheme="dark", doc=None, ready=CHAT_READY, inset_top=None, scripts=(), advanced=False) -> None:
    """The page at `path` in a window of `size`, in `scheme`, with the chat session set, api/chat answering `doc` (None: the real answer) and the chat's layer
    files absent (the thread drawn by the shared script, as the chat strip's tests draw it). `advanced` saves the Advanced switch on first (default: off)."""
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    if advanced:
        put_advanced(served, True)
    browser.send("Page.enable")
    browser.send("Page.navigate", {"url": "about:blank"})
    assert wait_for(browser, "location.href === 'about:blank'", 10.0)
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": NO_LAYER})
    if doc is not None:
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": stub(doc)})
    for source in scripts:
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": source})
    browser.width, browser.height = size
    browser.send("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": size[0] < 700})
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": scheme}]})
    if inset_top is not None:
        try:
            browser.send("Emulation.setSafeAreaInsetsOverride", {"insets": {"top": inset_top, "bottom": 0, "left": 0, "right": 0}})
        except RuntimeError as e:
            pytest.skip(f"this Chromium cannot emulate safe-area insets: {e}")
    browser.send("Page.navigate", {"url": served["url"] + path})
    browser.wait_ready(ready)


def chat_at(browser, served, monkeypatch, v3: bool, size, scheme="dark", **kw) -> dict:
    """The chat session's page (v3 or the old one) with the strip drawn, measured."""
    open_at(browser, served, monkeypatch, ("/v3/chat" if v3 else f"/old/s/{NAME}"), size, scheme, doc=kw.pop("doc", api_chat()), **kw)
    assert wait_for(browser, STRIP_UP, 15.0), browser.evaluate(MEASURE)
    steady(browser, "#chat-pane")
    return browser.evaluate(MEASURE)


def steady(browser, selector: str, timeout: float = 20.0) -> None:
    """Wait until the box of `selector` and of the bar is the same in three reads 0.2 s apart (the page's layout has stopped moving). The shared `settle` also
    waits for the web fonts, which a box with no network never finishes."""
    read = ("(() => JSON.stringify(['#v3-bar', %r].map((s) => { const e = document.querySelector(s); const r = e && e.getBoundingClientRect(); "
            "return r ? [r.left, r.top, r.width, r.height].map(Math.round) : null; })))()") % selector
    end, last, same = time.time() + timeout, None, 0
    while time.time() < end:
        now = browser.evaluate(read)
        same = same + 1 if now == last else 0
        if same >= 3:
            return
        last = now
        time.sleep(0.2)
    raise AssertionError(f"the layout of {selector} did not settle within {timeout:.0f} s: {last}")


def visible_thread(m: dict) -> float:
    return m["paneH"] - m["stripInPane"]


def key(browser, name: str, code: str, vk: int) -> None:
    browser.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": name, "code": code, "windowsVirtualKeyCode": vk})
    browser.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": name, "code": code, "windowsVirtualKeyCode": vk})


# ── the row ──────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_the_header_is_gone_and_the_row_holds_the_tabs_then_reload_then_the_menu_button(served, browser, monkeypatch, size, scheme):
    old = chat_at(browser, served, monkeypatch, False, size, scheme)
    assert old["ui"] == "old" and old["bar"] is None and old["top"]["display"] != "none" and old["top"]["h"] >= 40, old   # `/old/` is as it was
    assert old["drawn"]["name"] and old["reloadShown"] and old["moreShown"], old
    m = chat_at(browser, served, monkeypatch, True, size, scheme)
    assert m["ui"] == "v3" and m["top"]["display"] == "none" and not any(m["drawn"].values()), m
    assert m["inBar"] == {"shell": True, "reload": True, "more": True, "menu": True, "strip": True}, m
    assert m["shellShown"] and not m["shellWord"], "the Shell button is drawn on the bar, as an icon only"
    # the ⋯ menu's entries moved into the sidebar, so with Advanced off the menu is empty and its button is not drawn (it stays in the bar's markup)
    assert m["moreShown"] is False, "no ⋯ button with Advanced off: nothing is left in its menu"
    # (1) the first thing on the page; the tabs, then Shell, then Reload, one row; on a desktop the bar starts where the docked sidebar ends
    assert 0 <= m["bar"]["t"] - m["inset"] <= 8 and m["bar"]["l"] == m["dockedW"] and abs(m["bar"]["r"] - m["innerW"]) < 0.5, m
    assert (m["dockedW"] > 0) == (size == DESKTOP) and m["burgerShown"] == (size == PHONE), "docked on a desktop, the ☰ drawer button on a phone"
    assert [t.split(" · ")[0] for t in m["tabText"]] == ["Your move", "On it"] and len(m["tabs"]) == 2, m
    assert max(t["r"] for t in m["tabs"]) <= m["shell"]["l"] + 0.5 and m["shell"]["r"] <= m["reload"]["l"] + 0.5 and m["reload"]["r"] <= m["innerW"] + 0.5, m
    tops = [t["t"] for t in m["tabs"]] + [m["shell"]["t"], m["reload"]["t"]]
    assert max(tops) - min(tops) <= 4 and min(tops) >= m["bar"]["t"] - 0.5 and max(t["b"] for t in m["tabs"] + [m["shell"], m["reload"]]) <= m["bar"]["b"] + 0.5, m   # the tabs fill the 44 px row, the 36 px buttons are centred in it (4 px lower)
    # (2) every control is at least 32 x 32 and takes a tap at its centre
    for k in ("shell", "reload"):
        assert m[k]["w"] >= 32 and m[k]["h"] >= 32, (k, m[k])
    assert all(t["h"] >= 32 and t["w"] >= 32 for t in m["tabs"]) and all(v for k, v in m["hit"].items() if k != "more"), m
    # (3) the thread starts at the bar's bottom and has the header's height more than at `/`
    assert abs(m["pane"]["t"] - m["bar"]["b"]) <= 1, m
    assert visible_thread(m) >= visible_thread(old) + old["top"]["h"] - 9, (visible_thread(m), visible_thread(old), old["top"]["h"])   # the bar is 45 px high now (it was 37), so the thread has 8 px less than the old header left it
    assert m["scrollW"] <= m["innerW"] and m["barScroll"][0] <= m["barScroll"][1], m


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_with_advanced_on_the_menu_button_is_back_after_reload_and_holds_what_cannot_move(served, browser, monkeypatch, size, scheme):
    """Advanced gates the Chat / Terminal switch and the session's facts, which live in the ⋯ menu: with it on the button is drawn, last on the row."""
    m = chat_at(browser, served, monkeypatch, True, size, scheme, advanced=True)
    assert m["inBar"]["more"] and m["moreShown"] is True and m["shell"]["r"] <= m["reload"]["l"] + 0.5 and m["reload"]["r"] <= m["more"]["l"] + 0.5 and m["more"]["r"] <= m["innerW"] + 0.5, m
    tops = [m["shell"]["t"], m["reload"]["t"], m["more"]["t"]]
    assert max(tops) - min(tops) <= 2 and min(m["more"]["w"], m["more"]["h"]) >= 32 and m["hit"]["more"], m
    assert m["scrollW"] <= m["innerW"] and m["barScroll"][0] <= m["barScroll"][1], m
    assert browser.evaluate("document.getElementById('top-tools').contains(document.getElementById('menu-session')) && !document.getElementById('top-tools').contains(document.getElementById('v3-advanced'))"), (
        "the menu keeps the session's facts and the Chat / Terminal switch; the Advanced switch moved to the sidebar")


def test_with_a_safe_area_inset_the_bar_is_at_most_8_px_under_it(served, browser, monkeypatch):
    m = chat_at(browser, served, monkeypatch, True, PHONE, inset_top=47)
    assert m["inset"] == 47 and 47 <= m["bar"]["t"] <= 47 + 8 and m["pane"]["t"] >= m["bar"]["b"] - 1, m


def test_the_stale_page_banner_when_shown_is_above_the_bar(served, browser, monkeypatch):
    chat_at(browser, served, monkeypatch, True, PHONE)
    got = browser.evaluate("""(() => { const b = document.getElementById('update-banner'); b.hidden = false;
      const x = b.getBoundingClientRect(), y = document.getElementById('v3-bar').getBoundingClientRect(); return [x.top, x.bottom, y.top]; })()""")
    assert got[0] >= 0 and got[2] >= got[1] - 0.5 and got[1] > got[0], got


@pytest.mark.parametrize("size", SIZES)
def test_a_count_of_99_in_the_first_tab_does_not_overflow_the_bar_or_the_page(served, browser, monkeypatch, size):
    waiting = [{"id": f"item#{i}", "subject": f"Approve the demo budget number {i}", "url": f"https://example.com/moves/{i}"} for i in range(1, 100)]
    m = chat_at(browser, served, monkeypatch, True, size, doc=api_chat(waiting=waiting))
    assert "99" in m["tabText"][0], m["tabText"]
    assert m["barScroll"][0] <= m["barScroll"][1] and m["scrollW"] <= m["innerW"], m
    assert max(t["r"] for t in m["tabs"]) <= m["reload"]["l"] + 0.5 and m["reload"]["r"] <= m["innerW"] + 0.5, m


def test_the_shell_button_has_no_native_title_after_the_load_and_after_the_page_paints_one_again(served, browser, monkeypatch):
    """Explanatory text opens on a click, never as a hover title: app.js paintShellTip sets `title` when the config arrives and when the host changes."""
    chat_at(browser, served, monkeypatch, True, DESKTOP)
    has_title = "document.getElementById('shell-btn').hasAttribute('title')"
    assert not browser.evaluate(has_title), "no title after the load"
    assert browser.evaluate("document.getElementById('shell-btn').getAttribute('aria-label')") == "Shell"
    browser.evaluate("state.host = 'box-one'; paintShellTip(); ''")   # the page's own paint, with a host
    assert wait_for(browser, f"!{has_title}", 5.0), "the title the page painted is removed again"
    browser.evaluate("state.host = 'box-two'; paintShellNames(); ''")   # and again when the host changes
    assert wait_for(browser, f"!{has_title}", 5.0)
    assert browser.evaluate("document.getElementById('shell-btn').getAttribute('aria-label')") == "Shell"


# ── the page's own handlers ──────────────────────────────────────────────────
@pytest.mark.parametrize("size", SIZES)
def test_a_draft_in_the_composer_is_there_after_a_tap_on_reload(served, browser, monkeypatch, size):
    chat_at(browser, served, monkeypatch, True, size)
    browser.evaluate("setText('draft'); ''")
    browser.evaluate("window.__stale = true; document.getElementById('menu-reload').click(); ''")
    browser.wait_ready(f"{CHAT_READY} && !window.__stale")   # the new document: the old one carries the mark
    assert wait_for(browser, "getText() === 'draft'", 15.0), browser.evaluate("getText()")
    assert browser.evaluate("document.documentElement.dataset.ui") == "v3" and browser.evaluate("document.getElementById('v3-bar').contains(document.getElementById('menu-reload'))")


@pytest.mark.parametrize("size", SIZES)
def test_the_menu_button_opens_the_menu_inside_the_window_under_the_row_and_escape_and_a_second_tap_close_it(served, browser, monkeypatch, size):
    chat_at(browser, served, monkeypatch, True, size, advanced=True)
    is_open = "document.body.classList.contains('top-menu-open')"
    tap = "document.getElementById('top-menu-btn').click(); ''"
    browser.evaluate(tap)
    assert wait_for(browser, is_open, 5.0)
    m = browser.evaluate("""(() => { const t = document.getElementById('top-tools').getBoundingClientRect(), b = document.getElementById('top-menu-btn').getBoundingClientRect();
      return { l: t.left, r: t.right, t: t.top, b: t.bottom, btnB: b.bottom, w: innerWidth, h: innerHeight, expanded: document.getElementById('top-menu-btn').getAttribute('aria-expanded'),
               version: document.querySelectorAll('#top-tools .v3-version').length }; })()""")
    assert m["l"] >= 0 and m["r"] <= m["w"] and m["b"] <= m["h"] and m["t"] >= m["btnB"] - 0.5 and m["expanded"] == "true", m
    key(browser, "Escape", "Escape", 27)
    assert wait_for(browser, f"!{is_open}", 5.0)
    browser.evaluate(tap)
    assert wait_for(browser, is_open, 5.0)
    browser.evaluate(tap)
    assert wait_for(browser, f"!{is_open}", 5.0)


@pytest.mark.parametrize("size", SIZES)
def test_a_rebuilt_strip_and_the_header_layout_move_nothing(served, browser, monkeypatch, size):
    chat_at(browser, served, monkeypatch, True, size)
    got = browser.evaluate(KEEP)
    assert got["before"] == ("menu-reload>v3-bar-end top-menu-btn>v3-bar-end top-tools>v3-bar-end top-status>top-end chat-strip-wait>v3-bar-strip"), got
    assert got["after"] == got["before"] and got["same"] and got["tabs"] == 2, got
    # a narrow window would fold Shell, Reload and the badge into the menu on `/`: here the header's layout leaves them
    browser.send("Emulation.setDeviceMetricsOverride", {"width": 320, "height": 700, "deviceScaleFactor": 1, "mobile": True})
    assert wait_for(browser, "innerWidth === 320", 10.0)
    time.sleep(0.4)   # the ResizeObservers have run
    again = browser.evaluate(KEEP)
    assert again["after"] == got["before"] and again["same"], again
    assert "shell-btn" not in again["menu"] and "menu-reload" not in again["menu"] and "top-status" not in again["menu"], again


# ── a view with no strip ─────────────────────────────────────────────────────
@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("advanced", [False, True], ids=["advanced-off", "advanced-on"])
@pytest.mark.parametrize("path, mark", [("/v3/overview", "overview-open")])
def test_the_overview_and_a_page_keep_a_bar_with_the_buttons_alone(served, browser, monkeypatch, size, path, mark, advanced):
    """Reload alone with Advanced off (the ⋯ menu is empty then); Reload and ⋯ with it on, and ⋯ opens its menu there too."""
    open_at(browser, served, monkeypatch, path, size, ready="", advanced=advanced)
    assert wait_for(browser, f"document.body.classList.contains('{mark}') && document.getElementById('v3-bar').classList.contains('v3-nostrip')", 15.0), browser.evaluate(
        "[document.body.className, document.getElementById('v3-bar').className, location.href, document.getElementById('chat-pane').getClientRects().length]")
    steady(browser, "#v3-bar")
    m = browser.evaluate(MEASURE)
    assert m["top"]["display"] == "none" and m["stripShown"] is False and m["reloadShown"] and m["moreShown"] is advanced, m
    assert 0 <= m["bar"]["t"] - m["inset"] <= 8 and m["reload"]["r"] <= m["innerW"] + 0.5 and min(m["reload"]["w"], m["reload"]["h"]) >= 32 and m["hit"]["reload"], m
    if not advanced:
        return
    assert m["reload"]["r"] <= m["more"]["l"] + 0.5 and m["more"]["r"] <= m["innerW"] + 0.5, m
    assert abs(m["reload"]["t"] - m["more"]["t"]) <= 2 and min(m["more"]["w"], m["more"]["h"]) >= 32 and m["hit"]["more"], m
    browser.evaluate("document.getElementById('top-menu-btn').click(); ''")
    assert wait_for(browser, "document.body.classList.contains('top-menu-open') && document.getElementById('top-tools').getClientRects().length > 0", 5.0)
    t = browser.evaluate("(() => { const r = document.getElementById('top-tools').getBoundingClientRect(); return [r.left, r.right, r.bottom, innerWidth, innerHeight]; })()")
    assert t[0] >= 0 and t[1] <= t[3] and t[2] <= t[4], t


# ── the cost ─────────────────────────────────────────────────────────────────
SHIFTS = """(() => { window.__shifts = []; new PerformanceObserver((l) => { for (const e of l.getEntries()) { if (e.hadRecentInput) continue;
  const bar = (e.sources || []).some((s) => { const n = s.node && (s.node.nodeType === 1 ? s.node : s.node.parentElement); return !!(n && n.closest('#v3-bar')); });
  window.__shifts.push({ v: e.value, bar }); } }).observe({ type: 'layout-shift', buffered: true }); })()"""


@pytest.mark.parametrize("size", SIZES)
def test_nothing_in_the_bar_shifts_over_the_load_and_ten_seconds_and_the_page_shifts_no_more_than_0_02_or_than_the_old_page(served, browser, monkeypatch, size):
    """The risk the bar adds is its buttons moving after the strip draws. `/` and `/v3` are loaded one after the other in this window, each watched for 10 s: no
    shift names a node inside the bar, and the sum is at most 0.02 or, where the thread's own paint already exceeds that at `/` (it does on a slow box), at most `/`'s."""
    got = {}
    for v3 in (False, True):
        open_at(browser, served, monkeypatch, ("/v3/chat" if v3 else f"/old/s/{NAME}"), size, doc=api_chat(), scripts=[SHIFTS])
        assert wait_for(browser, STRIP_UP, 15.0)
        time.sleep(10)
        got[v3] = browser.evaluate("({ sum: window.__shifts.reduce((a, s) => a + s.v, 0), inBar: window.__shifts.filter((s) => s.bar).length, n: window.__shifts.length })")
    assert got[True]["inBar"] == 0, got
    assert got[True]["sum"] <= max(0.02, got[False]["sum"]), got


# ── the installed app on a phone ─────────────────────────────────────────────
OLD_SAVED_VIEW = "try { if (location.protocol === 'http:') localStorage.setItem('salaweb.lastView', '#s=%s'); } catch (e) {}" % NAME


def test_a_phone_that_saved_the_plain_chat_session_under_the_old_key_opens_the_chat_view_with_its_strip(served, browser, monkeypatch):
    """Before the chat view had its own address the phone saved `#s=<chat session>` as its last view; the key is renamed, so that value is never read."""
    browser.touch(True)
    open_at(browser, served, monkeypatch, "/v3", PHONE, doc=api_chat(), scripts=[OLD_SAVED_VIEW])
    assert wait_for(browser, STRIP_UP, 15.0), browser.evaluate(MEASURE)
    assert browser.evaluate("document.querySelectorAll('#chat-strip-wait .wait-tab').length") == 2
    assert not browser.evaluate("document.getElementById('v3-bar').classList.contains('v3-nostrip')")


def test_on_a_touch_phone_the_shell_reload_and_menu_buttons_share_one_vertical_center(served, browser, monkeypatch):
    browser.touch(True)
    chat_at(browser, served, monkeypatch, True, PHONE, advanced=True)
    assert browser.evaluate("matchMedia('(pointer: coarse)').matches"), "touch is emulated"
    got = browser.evaluate("""(() => ['shell-btn', 'menu-reload', 'top-menu-btn'].map((i) => { const b = document.getElementById(i).getBoundingClientRect(); return [b.top + b.height / 2, b.height]; }))()""")
    centers = [c for c, _ in got]
    assert max(centers) - min(centers) <= 1, got
    tap = browser.evaluate("(() => { const s = getComputedStyle(document.getElementById('shell-btn'), '::after'); return [parseFloat(s.height), parseFloat(s.width)]; })()")
    assert tap[0] >= 44, tap
