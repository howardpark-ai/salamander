"""Helpers that other web test files import, moved here from the test file that first defined them."""

from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat
from helpers_v3_bar_ui import STRIP_UP, open_at, steady

IS_OPEN = "document.body.classList.contains('top-menu-open')"

VERSION = "sala v1.2.3"

# api/config answers with a version, as the machine's command would (v3.js reads it from that answer)
CONFIG = """(() => { const real = window.fetch.bind(window);
  window.fetch = (url, opts) => /(^|\\/)api\\/config$/.test(String(url)) ? real(url, opts).then((r) => r.json()).then((c) =>
    new Response(JSON.stringify({ ...c, salaVersion: '%s' }), { headers: { 'Content-Type': 'application/json' } })) : real(url, opts); })()""" % VERSION


# ── the menu, drawn ──────────────────────────────────────────────────────────
def menu_at(browser, served, monkeypatch, size, scheme="dark", v3=True, config=True, popup=True):
    """The chat session's page with the menu open."""
    open_at(browser, served, monkeypatch, ("/chat" if v3 else f"/s/{NAME}"), size, scheme, doc=api_chat(), scripts=[CONFIG] if config and v3 else ())
    assert wait_for(browser, STRIP_UP, 15.0)
    steady(browser, "#chat-pane")
    open_menu(browser, v3, popup)

# the entries the ⋯ menu held live in the sidebar's lower part (#v3-side-foot); on a phone the sidebar is the drawer the ☰ button opens, on a desktop it is docked
SIDE_OPEN = ("(() => { const f = document.getElementById('v3-side-foot'); return !!f && f.getClientRects().length > 0 && "
             "(innerWidth > 760 || document.body.classList.contains('side-open')); })()")


def open_menu(browser, v3=True, popup=True) -> None:
    """The entries are reachable: the sidebar's lower part on /v3 (the drawer opened on a phone), the page's own ⋯ menu on the old page."""
    if not v3:
        if not browser.evaluate(IS_OPEN):
            browser.evaluate("document.getElementById('top-menu-btn').click(); ''")
        assert wait_for(browser, f"{IS_OPEN} && document.getElementById('top-tools').getClientRects().length > 0", 5.0)
        return
    if not browser.evaluate(SIDE_OPEN):
        browser.evaluate("document.getElementById('v3-rail-open').click(); ''")
    assert wait_for(browser, f"(document.getAnimations().forEach((a) => a.finish()), {SIDE_OPEN})", 5.0)
    # the controls (theme, language, notifications, advanced, account) are in the one popup the account row opens
    if popup and browser.evaluate("!!document.getElementById('v3-acc-pop') && document.getElementById('v3-acc-pop').hidden"):
        browser.evaluate("document.getElementById('v3-acc-row').click(); ''")
    assert not popup or wait_for(browser, "!document.getElementById('v3-acc-pop') || !document.getElementById('v3-acc-pop').hidden", 5.0)


def center(browser, selector: str) -> tuple[float, float]:
    got = browser.evaluate(f"(() => {{ const e = document.querySelector({selector!r}); if (!e) return null; const b = e.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; }})()")
    assert got, selector
    return got[0], got[1]


def mouse(browser, kind: str, x: float, y: float) -> None:
    browser.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left" if kind != "mouseMoved" else "none", "clickCount": 1 if kind != "mouseMoved" else 0})


def click(browser, selector: str) -> None:
    """A real press at the centre of the element: what a hand does, so a cover over it would take the tap."""
    x, y = center(browser, selector)
    mouse(browser, "mouseMoved", x, y)
    mouse(browser, "mousePressed", x, y)
    mouse(browser, "mouseReleased", x, y)


def click_at(browser, x: float, y: float) -> None:
    mouse(browser, "mouseMoved", x, y)
    mouse(browser, "mousePressed", x, y)
    mouse(browser, "mouseReleased", x, y)


# ── search ───────────────────────────────────────────────────────────────────
def ctrl_k(browser) -> None:
    browser.send("Input.dispatchKeyEvent", {"type": "rawKeyDown", "key": "k", "code": "KeyK", "windowsVirtualKeyCode": 75, "modifiers": 2})
    browser.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "k", "code": "KeyK", "windowsVirtualKeyCode": 75, "modifiers": 2})


def tip_state(browser) -> dict:
    return browser.evaluate("""(() => { const t = document.getElementById('v3-tip'), b = t.getBoundingClientRect(), on = [...document.querySelectorAll('.v3-tip-btn')].filter((x) => x.getAttribute('aria-expanded') === 'true');
      const shown = t.getClientRects().length > 0;
      return { shown, hidden: t.hidden, text: t.textContent, b: { l: b.left, r: b.right, t: b.top, b: b.bottom }, open: on.map((x) => x.dataset.tip), w: innerWidth, h: innerHeight,
               menu: document.getElementById('v3-side-foot').getClientRects().length > 0 && (innerWidth > 760 || document.body.classList.contains('side-open')) }; })()""")
