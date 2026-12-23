"""The board's item sheet (the board's own `#brief`, in the board's fragment inside the shell) leaves the shell's navigation on screen: the tab bar on a phone, the
sidebar on a window too narrow for the board's docked panel (under 800 px the board draws the sheet, from 761 px the shell draws the sidebar). Driven in a headless
Chromium. The board is the stand-in of helpers_board_stub.py, its home given here an open sheet, scrim and toast placed by the board's own rules."""

from __future__ import annotations

import json

import pytest

import helpers_board_stub as stubmod
from helpers_board_items_ui import wait_for
from helpers_board_stub import BASE
from helpers_v3_rail_ui import rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

PHONE = (390, 844)
NARROW = (780, 900)

# the board's rules for the three, as its page carries them
SHEET_CSS = ("#brief{position:fixed;z-index:30;top:0;right:0;bottom:0;width:560px;display:flex;flex-direction:column;background:#fff;color:#000}"
             "#brief-scrim{position:fixed;inset:0;z-index:29;background:rgba(0,0,0,.42)}"
             "#brief-toast{position:fixed;left:50%;bottom:24px;z-index:32;height:40px;background:#fff;color:#000}"
             "@media(max-width:799.98px){#brief{top:auto;left:0;width:auto;height:92vh;height:92dvh}}")
HOME = ('<div data-ss-fragment="1" data-title="stub board" data-lang="en" style="display:contents">'
        f"<style data-ss-style>{SHEET_CSS}</style><main><h1 id=\"where\">/</h1></main>"
        '<div id="brief-scrim"></div><section id="brief"><p>head</p><button type="button" style="margin-top:auto;min-height:44px">send</button></section>'
        '<div id="brief-toast">sent</div><script data-ss-boot>window.SSI_init=function(){}</script></div>')

SHOWN = "!!document.querySelector('#board-fragment #brief')"
BOXES = """(() => { const r = (q) => { const b = document.querySelector(q).getBoundingClientRect(); return { l: b.left, t: b.top, r: b.right, b: b.bottom }; };
  return { sheet: r('#board-fragment #brief'), scrim: r('#board-fragment #brief-scrim'), toast: r('#board-fragment #brief-toast'), nav: r(%s) }; })()"""
# the taps that land on something else than the navigation: one point at the middle of each control
COVERED = """[...document.querySelectorAll(%s)].filter((e) => e.getClientRects().length).filter((e) => { const b = e.getBoundingClientRect();
  return !e.contains(document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2)); }).map((e) => e.id)"""


def open_sheet(browser, served, monkeypatch, size) -> None:
    plain = stubmod.fragment
    monkeypatch.setattr(stubmod, "fragment", lambda path: HOME if path == "/" else plain(path))
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + BASE)
    rail_at(browser, served, monkeypatch, size, path="/board", on=False, ready="true")
    assert wait_for(browser, SHOWN, 20.0)


def test_the_phone_item_sheet_stops_at_the_tab_bar(served, browser, monkeypatch):
    open_sheet(browser, served, monkeypatch, PHONE)
    assert wait_for(browser, "!!document.getElementById('v3-tabs')", 20.0)
    m = browser.evaluate(BOXES % json.dumps("#v3-tabs"))
    top = m["nav"]["t"]
    assert m["sheet"]["b"] <= top + 1 and m["scrim"]["b"] <= top + 1 and m["toast"]["b"] <= top, ("the board's sheet covers the tab bar", m)
    assert m["sheet"]["b"] >= top - 1 and 0 <= m["sheet"]["t"] < 100, ("the sheet keeps its top and sits on the bar", m)
    assert browser.evaluate(COVERED % json.dumps("#v3-tabs .v3-tab")) == [], "a tab cannot be tapped"
    browser.evaluate("document.getElementById('v3-tab-chat').click()")
    assert wait_for(browser, "!document.body.classList.contains('board-open') && !document.querySelector('#board-fragment #brief')", 10.0), "Chat did not open over the sheet"


def test_a_narrow_windows_item_sheet_leaves_the_sidebar(served, browser, monkeypatch):
    open_sheet(browser, served, monkeypatch, NARROW)
    m = browser.evaluate(BOXES % json.dumps("#sidebar"))
    right = m["nav"]["r"]
    assert m["sheet"]["l"] >= right - 1 and m["scrim"]["l"] >= right - 1, ("the board's sheet covers the sidebar", m)
    assert m["sheet"]["b"] <= NARROW[1] + 1 and m["sheet"]["t"] >= 0, ("the sheet is inside the window", m)
    assert browser.evaluate(COVERED % json.dumps("#v3-go-chat")) == [], "the sidebar cannot be clicked"
