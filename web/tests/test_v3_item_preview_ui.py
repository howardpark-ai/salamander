"""The item sheet's inline canvas at /v3 in a headless Chromium (skipped when none is installed; GitHub CI runs it). The route is test_v3_preview_read.py, the
sheet's other parts test_v3_item_ui.py. All names are invented.

The world: test_v3_item_ui's, plus api/v3/canvas/<n> answered by a stand-in (window.__canvas: the answer, or { __status: 404 }; each read counted in
window.__canvasReads). Held, at 390 x 844 and 1280 x 800, light and dark:
  - the item's first canvas is drawn in a frame under the Canvas heading: sandbox `allow-scripts` and nothing else (never allow-same-origin: the page behind the
    frame cannot be reached from it), the board's html as its srcdoc; the second canvas (and a canvas link of another site) stays a link; the full-size link
    stays under the frame;
  - a phone: collapsed to 220 px with an Expand button (44 px high), and a collapsed frame takes no touch; the button opens it to at most 560 px, says Collapse,
    and a second press collapses it again; the page never scrolls sideways;
  - a desktop: one set height (480 px) and no button;
  - the box sits on the page's tokens (its colours are the page's panel and border in both schemes);
  - a canvas the route cannot return (404, a failed read) leaves the link alone and one quiet line, no frame, no button, no alert role;
  - one read of the canvas opens the sheet and a second open within 15 s asks for nothing."""

from __future__ import annotations

import json
import time

import pytest

from helpers_board_items_ui import wait_for
from test_chat_onit_ui import click
from test_v3_item_ui import open_item_page, press, wait_content, wait_open
from test_v3_strip_ui import DESKTOP, PHONE, SCHEMES, SIZES

CANVAS_HTML = ("<!doctype html><html><head><meta charset=utf-8><style>html,body{margin:0;background:#d8ecff;color:#0b2a4a}"
               "h1{padding:24px}</style></head><body><h1>Pier lighting sketch</h1><div style='height:2000px'>tall</div></body></html>")
# api/v3/canvas/<n> is answered from window.__canvas (the answer, or { __status: 404 }); each read is counted in window.__canvasReads
CANVAS_STUB = """(() => { if (window.top !== window) return; const real = window.fetch.bind(window); window.__canvas = null; window.__canvasReads = [];
  window.fetch = (u, o) => { const m = /^api\\/v3\\/canvas\\/(\\d+)/.exec(String(u)); if (!m) return real(u, o);
    window.__canvasReads.push({ n: m[1], url: String(u) });
    const c = window.__canvas;
    return Promise.resolve(!c || c.__status ? new Response(JSON.stringify({ ok: false }), { status: (c && c.__status) || 404 })
      : new Response(JSON.stringify(c), { headers: { 'Content-Type': 'application/json' } })); }; })()"""

BOX = """(() => { const b = document.querySelector('#v3-item .v3-item-canvas'); if (!b) return null;
  const v = b.querySelector('.v3-item-canvas-view'), f = b.querySelector('iframe'), t = b.querySelector('.v3-item-canvas-toggle'), n = b.querySelector('.v3-item-canvas-note');
  const shown = (x) => !!x && x.getClientRects().length > 0, vw = document.documentElement.clientWidth, sc = document.querySelector('#v3-item .v3-item-scroll');
  const probe = document.createElement('div'); probe.style.cssText = 'background: var(--panel); border-color: var(--border); border-style: solid; border-width: 1px'; document.body.append(probe);
  const want = { bg: getComputedStyle(probe).backgroundColor, border: getComputedStyle(probe).borderTopColor }; probe.remove();
  return { state: b.dataset.state, open: b.dataset.open, view: shown(v) ? Math.round(v.getBoundingClientRect().height) : 0, frame: !!f && shown(f), sandbox: f && f.getAttribute('sandbox'),
    srcdoc: f && f.getAttribute('srcdoc'), csp: f && f.getAttribute('csp'), touch: f && getComputedStyle(f).pointerEvents, inside: (() => { try { return !!f && f.contentDocument === null; } catch { return true; } })(),
    toggle: shown(t) ? { text: t.textContent, h: Math.round(t.getBoundingClientRect().height), expanded: t.getAttribute('aria-expanded') } : null,
    note: shown(n) ? { text: n.textContent, role: n.getAttribute('role') } : null,
    links: [...b.querySelectorAll('a')].map((a) => a.getAttribute('href')), colours: { bg: getComputedStyle(v).backgroundColor, border: getComputedStyle(v).borderTopColor, want },
    fit: (() => { if (!f) return null; const r = f.getBoundingClientRect(), cs = getComputedStyle(f);
      return { dw: Math.abs(r.width - v.clientWidth), dh: Math.abs(r.height - v.clientHeight), border: cs.borderTopWidth + '/' + cs.borderRightWidth + '/' + cs.borderBottomWidth + '/' + cs.borderLeftWidth, display: cs.display }; })(),
    wide: Math.max(document.documentElement.scrollWidth, sc.scrollWidth) > vw, right: v.getBoundingClientRect().right <= vw }; })()"""


def open_canvas_page(browser, served, monkeypatch, size, dark=False, canvas=None) -> None:
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": CANVAS_STUB})
    open_item_page(browser, served, monkeypatch, size, dark=dark)
    browser.evaluate("(() => { window.__canvas = %s; return ''; })()" % json.dumps(canvas if canvas is not None else {"number": 12, "title": "Pier", "html": CANVAS_HTML, "csp": "default-src 'none'"}))
    press(browser, "5")
    wait_open(browser)
    wait_content(browser)


def box(browser, state: str) -> dict:
    assert wait_for(browser, "(() => { const b = document.querySelector('#v3-item .v3-item-canvas'); return !!b && b.dataset.state === %s; })()" % json.dumps(state), 10.0), browser.evaluate("document.getElementById('v3-item').innerText")
    return browser.evaluate(BOX)


def assert_frame_fills_its_box(got: dict) -> None:
    """The frame's own box, not the view's: it fills the view's content box, has no border and is a block (a rule that misses leaves the browser's 300 x 150 with a border)."""
    fit = got["fit"]
    assert fit["dw"] <= 1 and fit["dh"] <= 1 and fit["border"] == "0px/0px/0px/0px" and fit["display"] == "block", got


@pytest.mark.parametrize("dark", SCHEMES)
def test_on_a_phone_the_canvas_is_collapsed_with_an_expand_button_and_opens_and_closes_without_sideways_scroll(served, browser, monkeypatch, dark):
    open_canvas_page(browser, served, monkeypatch, PHONE, dark=dark)
    got = box(browser, "ready")
    assert got["open"] == "0" and got["view"] == 220 and got["frame"], got
    assert got["toggle"] == {"text": "Expand", "h": got["toggle"]["h"], "expanded": "false"} and got["toggle"]["h"] >= 44, got
    assert got["touch"] == "none", "a collapsed frame takes no touch: a swipe over it scrolls the sheet"
    assert_frame_fills_its_box(got)
    assert not got["wide"] and got["right"], got
    click(browser, "document.querySelector('#v3-item .v3-item-canvas-toggle')")
    got = browser.evaluate(BOX)
    assert got["open"] == "1" and 220 < got["view"] <= 560 and got["toggle"]["text"] == "Collapse" and got["toggle"]["expanded"] == "true" and got["touch"] == "auto", got
    assert_frame_fills_its_box(got)
    assert not got["wide"] and got["right"], got
    click(browser, "document.querySelector('#v3-item .v3-item-canvas-toggle')")
    got = browser.evaluate(BOX)
    assert got["open"] == "0" and got["view"] == 220 and got["toggle"]["text"] == "Expand" and not got["wide"], got


@pytest.mark.parametrize("dark", SCHEMES)
def test_on_a_desktop_the_canvas_has_one_set_height_and_no_button(served, browser, monkeypatch, dark):
    open_canvas_page(browser, served, monkeypatch, DESKTOP, dark=dark)
    got = box(browser, "ready")
    assert got["view"] == 480 and got["frame"] and got["toggle"] is None and not got["wide"] and got["right"], got
    assert_frame_fills_its_box(got)


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("dark", SCHEMES)
def test_the_frame_is_sandboxed_holds_the_boards_html_sits_on_the_pages_tokens_and_the_link_stays(served, browser, monkeypatch, size, dark):
    open_canvas_page(browser, served, monkeypatch, size, dark=dark)
    got = box(browser, "ready")
    assert got["sandbox"] == "allow-scripts" and "same-origin" not in got["sandbox"], got
    assert got["srcdoc"] == CANVAS_HTML and got["csp"] == "default-src 'none'", got
    assert got["inside"] is True, "the sala page cannot read into the frame"
    assert got["colours"]["bg"] == got["colours"]["want"]["bg"] and got["colours"]["border"] == got["colours"]["want"]["border"], got
    assert got["links"][0] == "mockup/12" and "mockup/13" not in got["links"], "the first canvas is inline with its full-size link; the second stays a link outside"
    assert browser.evaluate("document.querySelectorAll('#v3-item .v3-item-canvas iframe').length") == 1


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("status", [404, 502])
def test_a_canvas_the_route_cannot_return_leaves_the_link_and_one_quiet_line(served, browser, monkeypatch, size, status):
    open_canvas_page(browser, served, monkeypatch, size, canvas={"__status": status})
    got = box(browser, "none")
    assert got["frame"] is False and browser.evaluate("document.querySelectorAll('#v3-item .v3-item-canvas iframe').length") == 0 and got["view"] == 0 and got["toggle"] is None, got
    assert got["note"] == {"text": "The preview is not available.", "role": None}, got
    assert got["links"] == ["mockup/12"] and not got["wide"], got
    assert "error" not in browser.evaluate("document.getElementById('v3-item').innerText").lower()
    assert browser.evaluate("!!document.querySelector('#v3-item .v3-item-note:not([hidden])')") is False, "the sheet's own failed line is not shown"


def test_one_read_opens_the_sheet_and_a_second_open_within_15_s_asks_for_nothing(served, browser, monkeypatch):
    open_canvas_page(browser, served, monkeypatch, DESKTOP)
    box(browser, "ready")
    assert browser.evaluate("window.__canvasReads.length") == 1
    click(browser, "document.querySelector('#v3-item .v3-item-back')")
    wait_open(browser, False)
    assert wait_for(browser, "history.state.sala.layers.length === 0", 10.0)
    press(browser, "5")
    wait_open(browser)
    wait_content(browser)
    time.sleep(0.5)
    assert browser.evaluate("window.__canvasReads.length") == 1 and box(browser, "ready")["frame"]
