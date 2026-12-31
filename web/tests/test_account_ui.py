"""The Account section of the /v3 ⋯ menu (static/v3-menu.js paintAccount, v3-menu.css; web/docs/spec/account.md).

A headless Chromium at 390 x 844 and 1280 x 800, light and dark (skipped where none is installed; GitHub CI runs it). api/account is answered by a script
put in the page before it loads (the route itself is test_account.py), so every case is the same page with a different answer. All addresses are invented.

Held:
  - no account source on the server (`"source": false`, the default): the menu has no Account section at all, and nothing else of it moves;
  - signed in: the section is the first of the account popup, named Account (no title over it), with the address (its letter in a circle is in the account row) (shown whole when long, wrapping inside its row, never wider
    than the menu, no sideways scroll), then Switch account and, last in the popup, Sign out as links to the two paths the server named; no image is in the section;
  - a source with no one signed in: one grey row "Not signed in here" and neither link, and the account row's circle holds a cog, not a letter;
  - the address row's explanation is a click tooltip: it opens on a click, closes on a second click, a click outside and Escape, and never on a hover alone;
  - every entry is at least 44 px high at 390 px, and the address row's (?) takes a press over 44 px; each menu entry of the sidebar's foot has its icon;
    the circle and the grey follow light and dark; Korean words come at once from the table.
Not held here: a real sign-in proxy's sign-out page (a link is followed by the browser, which this test does not do)."""

from __future__ import annotations

import json
import os
import re
import socket
import time
import urllib.request

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE, api_chat
from helpers_v3_bar_ui import SCHEMES, STRIP_UP, key, open_at, steady
from helpers_v3_menu_ui import CONFIG, SIDE_OPEN, center, click, mouse, open_menu, tip_state
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from sala_web import appgoogle as AG

SIZES = [pytest.param(DESKTOP, id="wide"), pytest.param(PHONE, id="phone")]
OUT, SWITCH = "/oauth2/sign_out", "/oauth2/sign_out?rd=%2Foauth2%2Fstart"
LONG = "a-very-long-given-name.and-a-very-long-family-name@a-long-company-domain.example.com"


def stub(doc: dict) -> str:
    return """(() => { const real = window.fetch.bind(window);
  window.fetch = (url, opts) => /(^|\\/)api\\/account$/.test(String(url))
    ? Promise.resolve(new Response(%s, { headers: { 'Content-Type': 'application/json' } })) : real(url, opts); })()""" % json.dumps(json.dumps(doc))


def signed(email, source=True):
    return {"email": email, "source": source, "signOut": OUT, "switch": SWITCH}


def account_menu(browser, served, monkeypatch, size, doc, scheme="dark"):
    open_at(browser, served, monkeypatch, "/chat", size, scheme, doc=api_chat(), scripts=[CONFIG, stub(doc)])
    assert wait_for(browser, STRIP_UP, 15.0)
    steady(browser, "#chat-pane")
    open_menu(browser)
    if doc.get("source"):
        assert wait_for(browser, "(() => { const s = document.getElementById('v3-sec-account'); return !!s && !s.hidden; })()", 5.0)


SECTION = """(() => {
  const s = document.getElementById('v3-sec-account'), menu = document.getElementById('v3-acc-pop');
  const shown = (e) => !!e && e.getClientRects().length > 0;
  const txt = (e) => e.textContent.replace(/\\s+/g, ' ').trim();
  const box = (e) => { const b = e.getBoundingClientRect(); return { t: b.top, b: b.bottom, l: b.left, r: b.right, h: b.height, w: b.width }; };
  const first = [...menu.children].find(shown);
  const out = document.getElementById('v3-sec-signout');   // the popup's last section holds Sign out, apart from the account's own rows
  const rows = s ? [...s.querySelectorAll('.v3-row'), ...(out ? out.querySelectorAll('.v3-row') : [])].filter(shown) : [];
  const mail = s && s.querySelector('.v3-acc-mail'), dot = document.querySelector('#v3-acc-row .v3-acc-dot'), none = s && s.querySelector('.v3-acc-none');
  const cs = (e, p) => (e ? getComputedStyle(e)[p] : null);
  return { shown: shown(s), firstId: first ? first.id : null, head: s && shown(s.querySelector('h3')) ? txt(s.querySelector('h3')) : null, label: s ? s.getAttribute('aria-label') : null,
    rows: rows.map((r) => ({ text: txt(r), cls: r.className, h: r.getBoundingClientRect().height, href: r.getAttribute('href'), box: box(r) })),
    mail: mail && shown(mail) ? { text: mail.textContent, over: mail.scrollWidth > mail.clientWidth, overflow: cs(mail, 'textOverflow'), box: box(mail) } : null,
    dot: shown(dot) ? { cog: dot.querySelectorAll('svg').length, text: dot.textContent, bg: cs(dot, 'backgroundColor'), w: dot.getBoundingClientRect().width, h: dot.getBoundingClientRect().height, radius: cs(dot, 'borderRadius') } : null,
    none: none && shown(none) ? { text: txt(none), color: cs(none, 'color'), muted: getComputedStyle(document.documentElement).getPropertyValue('--muted').trim() } : null,
    imgs: s ? s.querySelectorAll('img, image, picture, [style*="url("]').length : 0, menu: box(menu), w: innerWidth, scrollW: document.documentElement.scrollWidth,
    menuScrollW: menu.scrollWidth, menuClientW: menu.clientWidth,
    hasSec: !!s, tipBtns: [...menu.querySelectorAll('.v3-tip-btn')].map((b) => b.dataset.tip),
    ids: [...menu.children].filter(shown).map((e) => e.id) }; })()"""


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_with_no_source_the_menu_has_no_account_section(served, browser, monkeypatch, size, scheme):
    account_menu(browser, served, monkeypatch, size, {"email": None, "source": False}, scheme)
    time.sleep(0.4)
    m = browser.evaluate(SECTION)
    assert m["shown"] is False and "v3-sec-account" not in m["ids"], m["ids"]
    # the popup: the Reload row first (the bar has no such button, at any width), then Settings and the Advanced switch; the version line is in the foot, outside it
    assert m["ids"] == ["v3-sec-tools", "v3-sec-settings", "v3-sec-advanced"], m["ids"]
    assert "v3.menu.accountTip" not in m["tipBtns"]


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_signed_in_the_account_is_the_first_section_with_a_letter_the_address_and_two_links(served, browser, monkeypatch, size, scheme):
    account_menu(browser, served, monkeypatch, size, signed("a@example.com"), scheme)
    m = browser.evaluate(SECTION)
    assert m["firstId"] == "v3-sec-account" and m["head"] is None and m["label"] == "Account", (m["firstId"], m["head"], m["label"])   # no title over the address: the section is named for a screen reader
    assert [r["text"].replace("?", "").strip() for r in m["rows"]] == ["a@example.com", "Switch account", "Sign out"], m["rows"]   # Sign out is the popup's last row
    assert [r["href"] for r in m["rows"][1:]] == [SWITCH, OUT], "the paths come from the server's settings"
    assert m["dot"]["text"] == "A" and m["dot"]["cog"] == 0 and m["dot"]["w"] == m["dot"]["h"] and m["dot"]["radius"] != "0px", m["dot"]   # the letter is the circle in the account row
    assert m["imgs"] == 0, "a letter in a circle, no picture"
    assert m["tipBtns"][0] == "v3.menu.accountTip"
    assert all(r["h"] >= 43.9 for r in m["rows"] if "v3-acc-id" not in r["cls"]), m["rows"]
    # the address is not an entry, so its row is lower than one; its (?) still takes a press 21 px above and below its centre
    taps = browser.evaluate(f"""(() => {{ const b = document.querySelector({SEL!r}), r = b.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
      return [-21, 0, 21].map((d) => b.contains(document.elementFromPoint(x, y + d))); }})()""")
    assert taps == [True, True, True], taps
    assert m["menu"]["r"] <= m["w"] and m["scrollW"] <= m["w"] and m["menuScrollW"] <= m["menuClientW"] + 1, m


ICONS = """[...document.querySelectorAll('#v3-side-foot .v3-row, #v3-acc-pop .v3-row')].filter((r) => r.getClientRects().length).map((r) => {
  const i = [...r.querySelectorAll(':scope > svg.v3-row-ic')];
  return i.map((s) => [s.dataset.ic, s.getBoundingClientRect().width, s.getBoundingClientRect().height]); })"""


@pytest.mark.parametrize("size", SIZES)
def test_each_of_the_foot_and_popup_rows_has_a_20_px_icon_and_keeps_it_in_the_other_language(served, browser, monkeypatch, size):
    urllib.request.urlopen(urllib.request.Request(served["url"] + "/api/prefs", data=b'{"v3Advanced": true}', method="PUT", headers={"Content-Type": "application/json"}), timeout=10).read()
    account_menu(browser, served, monkeypatch, size, {**signed("a@example.com"), "name": "Sam"})
    assert wait_for(browser, "!!document.getElementById('v3-go-machines')", 5.0)
    # the foot holds the account row only; the rest are in the popup, Sign out last (Schedules, Machines and Usage are rows of the Sessions group, with their own icons)
    # (the popup has the Reload row between the account's rows and Settings: the bar has no such button, at any width)
    names = [None, "name", "switchAccount", "reload", "theme", "colors", "language", "notifications", "advanced", "signOut"]   # the dark scheme: the colour picker has its line
    for lang in ("en", "ko"):
        browser.evaluate(f"SalaI18n.setLang({lang!r}); ''")
        assert wait_for(browser, f"document.documentElement.lang === {lang!r}", 5.0)
        got = browser.evaluate(ICONS)
        # the popup's first row is the address: a letter in a circle, not an entry, no icon
        assert got == [[] if n is None else [[n, 20, 20]] for n in names], (lang, got)


def test_a_long_address_is_shown_whole_wrapping_and_the_menu_stays_in_the_window(served, browser, monkeypatch):
    account_menu(browser, served, monkeypatch, PHONE, signed(LONG))
    m = browser.evaluate(SECTION)
    assert m["mail"]["text"] == LONG and m["mail"]["over"] is False and m["mail"]["overflow"] != "ellipsis", m["mail"]
    assert m["mail"]["box"]["h"] > 1.5 * 15 * 1.2, "more than one line: the address wrapped"
    assert browser.evaluate("document.querySelector('.v3-acc-mail').title") == LONG
    assert m["menu"]["r"] <= m["w"] and m["scrollW"] <= m["w"] and m["menuScrollW"] <= m["menuClientW"] + 1, m
    assert all(r["box"]["r"] <= m["menu"]["r"] + 0.5 for r in m["rows"]), m["rows"]


PIECES = """(() => { const el = document.querySelector('.v3-acc-mail'), out = [];
  for (const n of el.childNodes) { if (n.nodeType !== 3) continue; const r = document.createRange(); r.selectNodeContents(n);
    const rects = Array.from(r.getClientRects()), w = Math.max(...rects.map(q => q.width));
    out.push({ text: n.data, lines: new Set(rects.map(q => Math.round(q.top))).size, fits: w < el.clientWidth }); }
  return { text: el.textContent, pieces: out, wbr: el.querySelectorAll('wbr').length }; })()"""


@pytest.mark.parametrize("mail", ["someone@example.invalid", "someone.with.a.long.name@example.invalid"])
def test_an_address_breaks_after_the_at_sign_or_a_dot_never_inside_a_piece(served, browser, monkeypatch, mail):
    account_menu(browser, served, monkeypatch, PHONE, signed(mail))
    got = browser.evaluate(PIECES)
    assert got["text"] == mail and got["wbr"] == len(got["pieces"]) - 1, got
    assert all(p["lines"] == 1 for p in got["pieces"] if p["fits"]), got["pieces"]
    assert [p["text"] for p in got["pieces"]] == re.split(r"(?<=[@.])", mail)


def test_when_the_account_turns_signed_out_the_hidden_row_keeps_no_address(served, browser, monkeypatch):
    account_menu(browser, served, monkeypatch, PHONE, signed("someone@example.invalid"))
    assert browser.evaluate("document.querySelector('.v3-acc-mail').textContent") == "someone@example.invalid"
    browser.evaluate(stub({"email": None, "source": True, "signOut": OUT, "switch": SWITCH}) + "; ''")
    # the menu asks again when it opens on an answer 30 s old: it is shut, the page's clock is moved on 40 s, and it is opened
    browser.evaluate("(() => { const row = document.getElementById('v3-acc-row'), now = Date.now; row.click(); Date.now = () => now() + 40000; row.click(); })(); ''")
    assert wait_for(browser, "(() => { const n = document.querySelector('.v3-acc-none'); return !!n && n.getClientRects().length > 0; })()", 5.0)
    got = browser.evaluate("""(() => { const m = document.querySelector('.v3-acc-mail'), d = document.querySelector('.v3-acc-dot');
      return { text: m.textContent, title: m.hasAttribute('title'), dot: d.textContent }; })()""")
    assert got == {"text": "", "title": False, "dot": ""}, got


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_source_with_no_one_signed_in_is_one_grey_row_and_neither_link(served, browser, monkeypatch, scheme):
    account_menu(browser, served, monkeypatch, PHONE, {"email": None, "source": True, "signOut": OUT, "switch": SWITCH}, scheme)
    m = browser.evaluate(SECTION)
    assert m["label"] == "Account" and [r["text"] for r in m["rows"]] == ["Not signed in here"], m["rows"]
    assert m["none"]["color"] != "" and m["none"]["muted"], m["none"]
    assert browser.evaluate("(() => { const n = document.querySelector('.v3-acc-none'); const p = document.createElement('i'); p.style.color = getComputedStyle(document.documentElement).getPropertyValue('--muted'); document.body.append(p); const ok = getComputedStyle(p).color === getComputedStyle(n).color; p.remove(); return ok; })()"), "the row is the page's grey"
    assert m["mail"] is None and m["dot"]["text"] == "" and m["dot"]["cog"] == 1 and "v3.menu.accountTip" not in m["tipBtns"]   # no letter: the row's circle holds a small cog
    assert browser.evaluate("document.getElementById('v3-acc-out').getClientRects().length + document.getElementById('v3-acc-switch').getClientRects().length") == 0


def test_the_circle_and_the_grey_follow_light_and_dark(served, browser, monkeypatch):
    got = {}
    for scheme in SCHEMES:
        account_menu(browser, served, monkeypatch, PHONE, signed("a@example.com"), scheme)
        got[scheme] = browser.evaluate(SECTION)["dot"]["bg"]
    assert len(set(got.values())) == 2, got


KEY = "v3.menu.accountTip"
SEL = f".v3-tip-btn[data-tip='{KEY}']"


def test_the_explanation_is_a_click_tooltip_that_opens_on_a_click_and_never_on_a_hover(served, browser, monkeypatch):
    account_menu(browser, served, monkeypatch, PHONE, signed("a@example.com"))
    words = browser.evaluate(f"SalaI18n.t({KEY!r})")
    assert words == "You are signed in to this site with this account. Only this machine sees it."
    x, y = center(browser, SEL)
    mouse(browser, "mouseMoved", x, y)
    browser.evaluate(f"(() => {{ const b = document.querySelector({SEL!r}); for (const t of ['mouseover', 'mouseenter', 'pointerover', 'pointerenter', 'mousemove']) b.dispatchEvent(new MouseEvent(t, {{ bubbles: true }})); }})(); ''")
    time.sleep(0.3)
    assert tip_state(browser)["shown"] is False
    assert words not in browser.evaluate("document.getElementById('sidebar').innerText"), "no explanation inline"
    click(browser, SEL)
    s = tip_state(browser)
    assert s["shown"] and s["open"] == [KEY] and s["text"] == words and 0 <= s["b"]["l"] and s["b"]["r"] <= s["w"], s
    click(browser, SEL)
    assert tip_state(browser)["shown"] is False
    click(browser, SEL)
    assert tip_state(browser)["shown"]
    click(browser, "#v3-sec-account .v3-acc-mail")   # a press elsewhere in the popup
    assert tip_state(browser)["shown"] is False
    click(browser, SEL)
    key(browser, "Escape", "Escape", 27)
    s = tip_state(browser)
    assert s["shown"] is False and s["menu"] is True, "Escape closes the box and leaves the sidebar open"
    assert browser.evaluate(SIDE_OPEN)


def test_korean_words_come_from_the_table_at_once(served, browser, monkeypatch):
    account_menu(browser, served, monkeypatch, PHONE, signed("a@example.com"))
    click(browser, ".side-lang [data-lang='ko']")
    assert wait_for(browser, "document.documentElement.lang === 'ko'", 5.0)
    m = browser.evaluate(SECTION)
    want = browser.evaluate("['v3.menu.account', 'v3.menu.signOut', 'v3.menu.switchAccount'].map((k) => SalaI18n.t(k))")
    assert m["label"] == want[0] and [r["text"].replace("?", "").strip() for r in m["rows"][1:]] == [want[2], want[1]], (m["label"], m["rows"], want)
    assert want[0] != "Account" and all(w and not w.startswith("v3.menu") for w in want), want


# ── no proxy: sala-web's own check and its own session cookie, against the real routes ──────────────────────────────
ROW = """(() => { const a = document.querySelector(__ROW__); if (!a || !a.getClientRects().length) return null;
  a.scrollIntoView({ block: 'center' });
  return document.querySelector('#v3-sec-account').textContent.includes(__WHO__); })()"""
# true when a press at the row's centre would hit it: the same centre over two frames, with the row on top there
STILL = """new Promise((done) => { const a = document.querySelector(__ROW__);
  const at = () => { const b = a.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; };
  a.scrollIntoView({ block: 'center' });
  const [x, y] = at();
  requestAnimationFrame(() => requestAnimationFrame(() => {
    const [u, v] = at();
    done(u === x && v === y && a.contains(document.elementFromPoint(x, y))); })); })"""


@pytest.fixture
def own_signin(tmp_path, monkeypatch):
    """sala-web's own sign-in and check, no account source (set before `served`: the app reads its two files at start).
    The board's address is a port that is held and never listened on: only the browser is sent there."""
    with socket.socket() as board:
        board.bind(("127.0.0.1", 0))
        (tmp_path / "client").write_text("1234-example.apps.example.invalid\n")
        (tmp_path / "secret").write_bytes(b"k" * 40)
        (tmp_path / "allowed").write_text("user@example.test\n")
        monkeypatch.delenv("SALA_ACCOUNT_SOURCE", raising=False)
        monkeypatch.setenv(AG.CLIENT_ID_ENV, str(tmp_path / "client"))
        monkeypatch.setenv(AG.SECRET_ENV, str(tmp_path / "secret"))
        monkeypatch.setenv(AG.ALLOWED_ENV, str(tmp_path / "allowed"))
        monkeypatch.setenv("SALA_REQUIRE_SIGNIN", "1")
        monkeypatch.setenv("SALA_BOARD_URL", f"http://127.0.0.1:{board.getsockname()[1]}")
        yield


@pytest.mark.parametrize("row", ["#v3-acc-out", "#v3-acc-switch"], ids=["sign-out", "switch"])
def test_with_no_account_source_sala_s_own_session_is_named_and_both_rows_end_it(browser, own_signin, served, row):
    browser.send("Network.enable")
    cookie = AG.AppGoogle().make_cookie("user@example.test")
    browser.send("Network.setCookie", {"name": AG.COOKIE, "value": cookie, "url": served["url"], "path": "/",
                                       "secure": True, "httpOnly": True})
    browser.send("Page.enable")
    browser.open(served["url"] + "/")
    assert wait_for(browser, "document.readyState === 'complete' && !!document.getElementById('sidebar')", 30.0)
    # the menu's elements exist before app.js has drawn the view it opens on, which moves what is under a press
    browser.wait_ready("state.listRead && !!document.getElementById('v3-rail-open') && !!document.getElementById('v3-acc-pop')")
    open_menu(browser)
    named = ROW.replace("__ROW__", json.dumps(row)).replace("__WHO__", json.dumps("user@example.test"))
    assert wait_for(browser, named, 10.0), "the menu names no account or has no such row"
    assert wait_for(browser, STILL.replace("__ROW__", json.dumps(row)), 10.0), "the row never stays still under a press"
    click(browser, row)
    board = os.environ["SALA_BOARD_URL"] + "/ui/login?next=%2F"
    at, end = None, time.time() + 30.0
    # sign-out, then "/", which is refused and sent to the board's login (the history keeps the address)
    while at != board and time.time() < end:
        try:
            history = browser.send("Page.getNavigationHistory")
            at = history["entries"][history["currentIndex"]]["url"]
        except RuntimeError as e:               # asked while the navigation swaps the page
            if "Not attached to an active page" not in str(e):
                raise
        time.sleep(0.1)
    assert at == board, f"the person does not land on the sign-in page: {at}"
    names = [c["name"] for c in browser.send("Network.getAllCookies")["cookies"]]
    assert AG.COOKIE not in names, "the session cookie is still there"
    browser.open(served["url"] + "/manifest.webmanifest")   # a page of this origin that needs no sign-in, to ask from
    status = browser.evaluate("fetch('/api/config', { cache: 'no-store' }).then((r) => r.status)")
    assert status == 401, "the next request is not refused"


# ── through the board's relay: no sala cookie, the owner's address with the proxy key, pages mounted under /sessions ─
APP_UA = "Mozilla/5.0 (Linux; Android 15; wv) AppleWebKit/537.36 Chrome/143.0.0.0 Mobile Safari/537.36 salaapp/0.5.17"
PHONE_UA = "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/143.0.0.0 Mobile Safari/537.36"
EMPTY_SECTIONS = """Array.from(document.getElementById('v3-acc-pop').children)
  .filter((s) => s.getClientRects().length && !s.innerText.trim()).map((s) => s.id)"""


@pytest.fixture
def relayed(own_signin, tmp_path, monkeypatch):
    (tmp_path / "proxy-key").write_text("k" * 40)
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(tmp_path / "proxy-key"))
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", "X-Forwarded-User")


def relayed_menu(browser, served, ua):
    browser.send("Network.enable")
    browser.send("Network.setUserAgentOverride", {"userAgent": ua})
    headers = {"X-Forwarded-User": "user@example.test", "X-Stackshot-Proxy-Key": "k" * 40,
               "X-Forwarded-Prefix": "/sessions"}
    browser.send("Network.setExtraHTTPHeaders", {"headers": headers})
    browser.width, browser.height = PHONE
    metrics = {"width": PHONE[0], "height": PHONE[1], "deviceScaleFactor": 1, "mobile": True}
    browser.send("Emulation.setDeviceMetricsOverride", metrics)
    browser.send("Page.enable")
    browser.open(served["url"] + "/")
    assert wait_for(browser, "document.readyState === 'complete' && !!document.getElementById('v3-rail-open')"
                    " && !!document.getElementById('v3-acc-pop')", 30.0)
    open_menu(browser)
    named = "document.querySelector('#v3-sec-account').textContent.includes('user@example.test')"
    assert wait_for(browser, named, 10.0)


def test_the_app_through_the_boards_relay_signs_out_at_the_address_it_watches_for(browser, relayed, served, caplog):
    relayed_menu(browser, served, APP_UA)
    row_shown = ("(() => { const a = document.getElementById('v3-acc-out');"
                 " if (!a || !a.getClientRects().length) return false;"
                 " a.scrollIntoView({ block: 'center' }); return true; })()")
    assert wait_for(browser, row_shown, 5.0), "no Sign out row"
    # the app acts on exactly this path at the root of its address, never under the page's prefix
    for row in ("v3-acc-out", "v3-acc-switch"):
        assert browser.evaluate(f"document.getElementById('{row}').href") == served["url"] + "/app-signin/signout"
    with caplog.at_level("INFO"):
        click(browser, "#v3-acc-out")
        end = time.time() + 30.0
        while "app-google: signed out" not in caplog.text and time.time() < end:
            time.sleep(0.1)
    assert "app-google: signed out" in caplog.text, "the press did not reach sala's sign-out"


def test_a_browser_through_the_relay_has_no_sign_out_and_no_empty_section(browser, relayed, served):
    relayed_menu(browser, served, PHONE_UA)
    assert browser.evaluate(EMPTY_SECTIONS) == []
    assert browser.evaluate("!document.getElementById('v3-acc-out').getClientRects().length")
