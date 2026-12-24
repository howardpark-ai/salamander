"""The sidebar's top row: the wordmark (the app's icon and the name) on one line, and the page's markup.

The old page drew "salamander : <suffix>" (the SALA_BRAND_SUFFIX setting) in a header that peeked, pinned and fixed itself over the page.
The default page draws its own wordmark: the icon and the signed-in account's display name, or the bare "salamander" with none, after the fold
button (v3-rail.js). The brand suffix is not in it; this file sets a made-up one so a wordmark that took it would fail.

Held here:
- the page markup (no browser): the old page's header (served under /old/) keeps its icon <img> with alt="" and a fixed width and height, the text
  exact, the page <title> ends in "sala" and the manifest still says it;
- in a headless Chromium (skipped when none is installed; GitHub CI runs it), the wordmark at 1280 px (docked) and at 390 px (the drawer): the icon
  loaded, 24 x 24 and decorative, the name on one line, the toggle, icon and name in that order on one row, nothing cut or beyond the sidebar, no suffix."""

from __future__ import annotations

import re

import pytest
from starlette.testclient import TestClient

from sala_web.app import create_app
from sala_web.config import Settings
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_rail_ui import open_drawer, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from test_v3_sidebar_ui import settle, side_at

SUFFIX = "example fleet"
TEXT = "salamander : " + SUFFIX


@pytest.fixture(autouse=True)
def brand_suffix(monkeypatch):
    monkeypatch.setenv("SALA_BRAND_SUFFIX", SUFFIX)

MEASURE = r"""(() => {
  const mark = document.getElementById('v3-wordmark'), head = mark.parentElement, img = mark.querySelector('img'), text = mark.querySelector('.v3-wordmark-t'), fold = document.getElementById('v3-side-fold');
  const r = (e) => { const b = e.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom, w: b.width, h: b.height }; };
  // the name is on one line when every client rect of its text node has the same top
  const range = document.createRange(); range.selectNodeContents(text);
  const tops = [...range.getClientRects()].filter((x) => x.width > 0).map((x) => Math.round(x.top));
  const sb = document.getElementById('sidebar').getBoundingClientRect(), ir = r(img), tr = r(text);
  return { alt: img.getAttribute('alt'), src: img.getAttribute('src'), loaded: img.complete && img.naturalWidth > 0, attrW: img.getAttribute('width'), attrH: img.getAttribute('height'),
    img: ir, text: tr, fold: r(fold), textContent: text.textContent, markText: mark.textContent, tops: [...new Set(tops)], headH: head.getBoundingClientRect().height,
    sbLeft: sb.left, sbRight: sb.right, nameCut: text.scrollWidth - text.clientWidth, headScroll: head.scrollWidth - head.clientWidth,
    sameRow: Math.abs((ir.t + ir.b) / 2 - (tr.t + tr.b) / 2) <= 3, docScroll: document.documentElement.scrollWidth - document.documentElement.clientWidth }; })()"""


def client(tmp_path):
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    return TestClient(create_app(settings))


def test_the_markup_has_the_icon_and_the_words_and_the_name_stays_sala(tmp_path):
    c = client(tmp_path)
    html = c.get("/").text
    assert re.search(r'<img class="brand-icon" src="static/icons/icon-192\.png\?v=\w+" width="20" height="20" alt="">', html)
    assert f'<span class="brand">{TEXT}</span>' in html and "{{brand}}" not in html           # the full text is in the served page (no flash); app.js repaints it from api/config
    assert c.get("/api/config").json()["brand"] == SUFFIX
    assert "sala</title>" in html and '<span data-i18n="ui.banner.updated">sala was updated.</span>' in html          # the page's name and the banner keep "sala"
    assert c.get("/manifest.webmanifest").json()["name"] == "sala"
    assert c.get("/static/icons/icon-192.png").status_code == 200                              # the file the header and the installed app share


def check(got, where):
    assert got["alt"] == "" and got["src"].split("?")[0].endswith("static/icons/icon-192.png") and got["loaded"], (where, got)   # decorative, the app's icon, loaded
    assert got["attrW"] == "24" and got["attrH"] == "24" and (got["img"]["w"], got["img"]["h"]) == (24, 24), (where, "the icon's size is not fixed", got)
    assert got["textContent"] == "salamander" and got["markText"].strip() == "salamander" and SUFFIX not in got["markText"], (where, "the wordmark is the name, not the brand suffix", got)
    assert len(got["tops"]) == 1 and got["sameRow"] and got["text"]["h"] < 30 and got["headH"] <= 56, (where, "not one line", got)
    assert got["fold"]["r"] <= got["img"]["l"] + 0.5 and got["img"]["r"] <= got["text"]["l"] + 0.5, (where, "the toggle, the icon and the name are not in that order", got)
    assert got["nameCut"] <= 0 and got["headScroll"] <= 0 and got["docScroll"] <= 0, (where, "something is cut or scrolls", got)
    assert got["img"]["l"] >= got["sbLeft"] and got["text"]["r"] <= got["sbRight"], (where, "outside the sidebar", got)


def test_a_docked_sidebar_at_1280_shows_the_icon_and_the_wordmark_on_one_line(served, browser, monkeypatch):
    side_at(browser, served, monkeypatch, "/chat", DESKTOP)
    settle(browser)
    assert browser.evaluate("document.documentElement.getAttribute('data-v3-side')") == "open"
    check(browser.evaluate(MEASURE), "docked 1280")


def test_the_drawer_at_390_shows_the_icon_and_the_wordmark_on_one_line(served, browser, monkeypatch):
    side_at(browser, served, monkeypatch, "/chat", PHONE)
    open_drawer(browser)
    assert wait_for(browser, "document.body.classList.contains('side-open')", 5.0)
    got = browser.evaluate(MEASURE)
    assert browser.evaluate("getComputedStyle(document.getElementById('side-close')).display") == "none"   # the old page's close X is not drawn: the fold button closes the drawer
    check(got, "drawer 390")
