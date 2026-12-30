"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import URL, WORD, api_chat, open_page
from sala_web import chatmatters as CM

DAY = 86400


@pytest.fixture
def old_list(monkeypatch):
    """The server sends no `matters`, so the band draws the list of promised answers: a test against the real
    server that reads that list asks for this. The list of matters is test_chat_matters_ui.py's."""
    monkeypatch.setattr(CM.Matters, "doc", lambda self, **kw: None)

PIN = "document.querySelector('#chat-strip-wait')"

MOVE_TAB = "document.querySelector('#chat-strip-tab-move')"

ONIT_TAB = "document.querySelector('#chat-wait-band-line')"   # the band's head: the list has no tab of its own, it is always open

HELP_BTN = "document.querySelector('#chat-strip-wait .wait-help')"

MOVE_PANEL, ONIT_PANEL = "chat-strip-wait-panel", "chat-strip-onit-panel"

NOTE_TEXT = "What the assistant has said it will report back on in this chat. When it is done, the line leaves this list; what waits for you is in the {group} list. Tap a line marked Reply ready and the session checks where it stands now and answers at the bottom of the chat. The tap shows only a short bubble marked with an arrow on your side. If no session is running, nothing is sent and the original message is shown under this list instead."

NOTE = NOTE_TEXT.replace("{group}", "Your move")   # no group served: sala's own name for the first list

MOVE_NOTE = "These lines are the board's own. No model writes them or decides whether you see them."


def cp(*codes) -> str:
    return "".join(chr(c) for c in codes)


def line(text: str, ago: float = 60) -> dict:
    """One row of `motion`: an answer promised and not shown yet, asked `ago` seconds ago."""
    return {"text": text, "sent": int(time.time() - ago)}


def promises() -> list[dict]:
    """Four lines set 4 hours, 2 days, an hour ago and just now."""
    return [line("Promise 11", 4 * 3600 + 60), line("Promise 12", 2 * DAY + 3600), line("Promise 13", 3600), line("Promise 14")]


def hostile(n: int = 3) -> list[dict]:
    """Lines no width can hold unwrapped: one very long word, an address, Korean with and without spaces (longer than the server sends, which is stricter)."""
    long_text = "a promise that keeps going and going " * 6 + WORD + " " + URL
    first = [line(long_text, 8 * DAY), line("w" * 400, 3 * DAY + 3600), line(cp(0xD50C, 0xB8E8, 0xB9AC, 0xC6C0) * 60), line(URL.replace(" ", "") * 3), line(WORD)]
    return (first + [line(long_text, 8 * DAY) for _ in range(len(first), n)])[:n]


def waiting(n: int = 2, long: bool = False) -> list[dict]:
    subject = ("an item subject that keeps going " * 6 + WORD + " " + URL) if long else "to answer"
    return [{"id": f"demo#{i}", "subject": f"Move {i} {subject}", "url": f"https://example.com/moves/{i}"} for i in range(1, n + 1)]


def open_strip(browser, served, monkeypatch, size, hash_=None, **over) -> None:
    over.setdefault("waiting", waiting())
    over.setdefault("motion", promises())
    open_page(browser, served, monkeypatch, size, api_chat(**over), hash_=hash_)   # hash_ "v3/chat": the chat view of the v3 page
    assert wait_for(browser, "!document.querySelector('#chat-strip').hidden", 15.0)
    if over["waiting"] or over["motion"]:
        assert wait_for(browser, f"!{PIN}.hidden", 15.0)


def change(browser, **over) -> None:
    """api/chat answers differently from now on (a key set to None is left out of it), and the page reads it."""
    browser.evaluate("(() => { const d = Object.assign({}, window.__chat, " + json.dumps(over) + "); for (const k of Object.keys(d)) if (d[k] === null) delete d[k]; "
                     "window.__chat = d; loadChatMarks(); return ''; })()")


def click(browser, node: str) -> None:
    browser.evaluate(node + ".click(); ''")


def on_phone(browser) -> bool:
    """The page is a phone's (up to 760 px): the strip has no tabs there, the drawer's rows open the lists."""
    return bool(browser.evaluate("document.documentElement.clientWidth <= 760"))


def open_list(browser, which: str) -> None:
    """Open one list the way a person does: on a phone with the drawer's row ("move" is the Your move row, there on a page with no Board address; "onit" the On it row),
    which closes the drawer and opens that list in the strip; from 761 px with the strip's tab. "onit" opens nothing: the band shows it."""
    if which == "onit":   # the waiting list is the band above the input: there is nothing to open, it is drawn while a row waits
        assert wait_for(browser, f"!!document.querySelector('#{ONIT_PANEL}') && document.querySelector('#{ONIT_PANEL}').getClientRects().length > 0", 10.0)
        return
    if not on_phone(browser):
        click(browser, MOVE_TAB)
        return
    assert wait_for(browser, "!nav.busy", 10.0)   # the last drawer's close (a step back in the history) has landed: a new open then stands
    browser.evaluate("(() => { if (!document.body.classList.contains('side-open')) document.getElementById('v3-rail-open').click(); return ''; })()")   # the class, not the box: a drawer just shut is still on its way out
    assert wait_for(browser, "(document.getAnimations().forEach((a) => { try { a.finish(); } catch (e) {} }), document.body.classList.contains('side-open') && document.getElementById('sidebar').getBoundingClientRect().left === 0)", 10.0), browser.evaluate(
        "[document.body.className, document.getElementById('sidebar').getBoundingClientRect().left, !!document.getElementById('v3-rail-open')]")
    click(browser, f"document.getElementById('v3-nav-{'move' if which == 'move' else 'onit'}')")
    panel = MOVE_PANEL if which == "move" else ONIT_PANEL
    assert wait_for(browser, f"(document.getAnimations().forEach((a) => {{ try {{ a.finish(); }} catch (e) {{}} }}), !document.body.classList.contains('side-open') && document.getElementById('sidebar').getBoundingClientRect().right <= 0 && "
                             f"!!document.querySelector('#{panel}:not([hidden])') && !nav.busy)", 10.0)   # the drawer is wholly away: it does not cover the strip


def phone(browser, width: int) -> None:
    browser.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": 844, "deviceScaleFactor": 1, "mobile": True})
    assert wait_for(browser, f"document.documentElement.clientWidth === {width}", 10.0)

STATE = """(() => { const p = document.querySelector('#chat-strip-wait'), shown = (n) => !!n && n.getClientRects().length > 0, q = (s) => p.querySelector(s);
  const list = q('[role=tablist]');
  return { pin: shown(p), h: p.getBoundingClientRect().height, bar: shown(q('.wait-bar')), text: p.innerText.trim(),
    tablist: list ? list.getAttribute('aria-label') : null,
    tabs: [...p.querySelectorAll('[role=tab]')].map((t) => ({ id: t.id, text: t.textContent.trim(), selected: t.getAttribute('aria-selected'), index: t.getAttribute('tabindex'),
      controls: t.getAttribute('aria-controls'), label: t.getAttribute('aria-label'), zero: t.classList.contains('zero'), tag: t.tagName, type: t.type,
      expanded: t.getAttribute('aria-expanded'), chevs: t.querySelectorAll('.chev').length, up: [...t.querySelectorAll('.chev')].map((c) => new DOMMatrix(getComputedStyle(c).transform).a < 0)[0] === true })),
    farChev: !!q('.wait-chev'),
    panels: [...p.querySelectorAll('.wait')].map((w) => ({ id: w.id, shown: shown(w), role: w.getAttribute('role'), by: w.getAttribute('aria-labelledby'), rows: w.querySelectorAll('.wait-row').length })),
    open: [...p.querySelectorAll('.wait')].filter(shown).map((w) => w.id), focus: document.activeElement ? document.activeElement.id : null }; })()"""


def rested(browser) -> None:
    """The chevron turns over .12 s (style.css .chev), so a read straight after a press sees it mid-turn: the turn is taken out of the page, and the chevron is at its end."""
    browser.evaluate("(() => { if (!document.getElementById('no-turn')) { const s = document.createElement('style'); s.id = 'no-turn'; "
                     "s.textContent = '#chat-strip-wait .chev { transition: none !important; }'; document.head.append(s); } return ''; })()")


def state(browser) -> dict:
    rested(browser)
    return browser.evaluate(STATE)


def key(browser, name: str, code: str, vk: int, text: str | None = None) -> None:
    down = {"type": "keyDown", "key": name, "code": code, "windowsVirtualKeyCode": vk}
    if text is not None:
        down["text"] = text
    browser.send("Input.dispatchKeyEvent", down)
    browser.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": name, "code": code, "windowsVirtualKeyCode": vk})

# ── the (?) and its help line ────────────────────────────────────────────────
HELP = """(() => { const p = document.querySelector('#chat-strip-wait'), b = p.querySelector('.wait-help'), pop = p.querySelector('.wait-pop'), vw = document.documentElement.clientWidth;
  const shown = (n) => !!n && n.getClientRects().length > 0, r = pop.getBoundingClientRect(), bar = p.querySelector('.wait-bar').getBoundingClientRect();
  return { btn: shown(b), expanded: b.getAttribute('aria-expanded'), label: b.getAttribute('aria-label'), controls: b.getAttribute('aria-controls'), type: b.type, tag: b.tagName,
    inTabs: !!b.closest('[role=tablist]'), inBar: !!b.closest('.wait-bar'), pop: shown(pop), popId: pop.id, text: pop.textContent, role: pop.getAttribute('role'),
    box: shown(pop) ? { left: r.left, right: r.right, bottom: r.bottom, w: r.width, vw, vh: innerHeight, below: r.top >= bar.bottom - 0.5, scrollW: pop.scrollWidth, clientW: pop.clientWidth } : null,
    elsewhere: [__NOTE__, __MOVE__].some((n) => document.body.innerText.includes(n) && !shown(pop)), caps: p.querySelectorAll('.wait-cap').length }; })()""".replace(
    "__NOTE__", json.dumps(NOTE)).replace("__MOVE__", json.dumps(MOVE_NOTE))


def helped(browser) -> dict:
    return browser.evaluate(HELP)

# ── no sideways scroll, the height cap, the touch targets ────────────────────
WIDE = """(() => { const root = document.scrollingElement, p = document.querySelector('#chat-strip-wait'), pane = document.querySelector('#chat-pane'), vw = document.documentElement.clientWidth;
  const shown = (n) => n.getClientRects().length > 0, name = (n) => (n.id || n.className || n.tagName) + ' ';
  // what is seen of a box: its rect cut by every ancestor that clips sideways (a title that ends in an ellipsis is wider than what is shown of it)
  const seen = (n) => { const r = n.getBoundingClientRect(); let left = r.left, right = r.right;
    for (let a = n.parentElement; a && a !== p.parentElement; a = a.parentElement) { if (getComputedStyle(a).overflowX === 'visible') continue;
      const c = a.getBoundingClientRect(); left = Math.max(left, c.left); right = Math.min(right, c.right); }
    return { left, right }; };
  const over = [...p.querySelectorAll('*')].filter(shown).filter((n) => { const r = seen(n); return r.right > vw + 0.5 || r.left < -0.5; }).map(name);
  const wide = [p, ...p.querySelectorAll('.wait-bar, .wait-tabs, .wait-tab, .wait, .wait-list, .wait-row, .wait-meta, .wait-cap')].filter(shown)
    .filter((n) => n.scrollWidth > n.clientWidth + 1).map((n) => name(n) + n.scrollWidth + '>' + n.clientWidth);
  const outRow = [];
  for (const row of [...p.querySelectorAll('.wait-row')].filter(shown)) { const rr = row.getBoundingClientRect();
    for (const n of row.querySelectorAll('.wait-id, .wait-link, .wait-title, .wait-meta, .wait-meta > span')) { const r = seen(n); if (r.right > rr.right + 0.5 || r.left < rr.left - 0.5) outRow.push(name(n)); } }
  const parts = [...p.querySelectorAll('.wait-tab, .wait-help')].filter(shown).map((n) => n.getBoundingClientRect());
  const overlap = parts.some((a, i) => parts.slice(i + 1).some((b) => a.right > b.left + 0.5 && b.right > a.left + 0.5));
  return { vw, doc: [root.scrollWidth, root.clientWidth], body: [document.body.scrollWidth, document.body.clientWidth], pane: [pane.scrollWidth, pane.clientWidth], over, wide, outRow, overlap,
           open: [...p.querySelectorAll('.wait')].filter(shown).map((w) => w.id), parts: parts.length }; })()"""

# The selected tab's underline against its list: at rest where the list's first line starts, then scrolled to the end: how far under the underline the list is
# cut, what of the list answers in the 4 px under it, and (`below`) at how many of the same places across it answers just under the cut, so an empty `inside` is
# not a probe that finds nothing anywhere. elementFromPoint answers for the 1 px square that starts at its point, so the last place wholly in the gap is 3 px
# under the underline: from 3.5 the square already reaches the list.
CUT = """(() => { const w = document.getElementById('__PANEL__'); w.style.scrollBehavior = 'auto'; w.scrollTop = 0;
  // the selected tab's underline; a phone's strip draws no tab, and the bar that holds the (?) is what the list sits under
  const tab = document.querySelector('#chat-strip-wait .wait-tab[aria-selected="true"]'), bar = document.querySelector('#chat-strip-wait .wait-bar');
  const under = (tab.getClientRects().length ? tab : bar).getBoundingClientRect().bottom;
  const first = [...w.children].find((n) => n.getClientRects().length).getBoundingClientRect().top;
  w.scrollTop = w.scrollHeight; const r = w.getBoundingClientRect(), inside = []; let below = 0;
  const list = (x, y) => { const n = document.elementFromPoint(x, y); return n && n.closest('.wait') ? n : null; };
  for (const x of [r.left + 20, r.left + r.width / 2, r.right - 20]) { for (const dy of [0, 1, 2, 3]) { const n = list(x, under + dy); if (n) inside.push([x, dy, n.className]); }
    if (list(x, r.top + 1)) below++; }
  return { rest: first - under, gap: r.top - under, scrolled: Math.round(w.scrollTop), inside, below }; })()"""


def press_at(browser, x: float, y: float) -> None:
    """A real mouse press and release at a point of the page (what a finger or a mouse does: it carries a position, which click() does not)."""
    for kind in ("mousePressed", "mouseReleased"):
        browser.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1})


def states() -> list[dict]:
    """The rows of the panel: a working one and three whose answer is held back, the first of them pressable."""
    now = int(time.time())
    held = {"state": "answer-ready"}
    return [{"text": "Working line", "state": "working", "sent": now - 400},
            {"text": "Oldest line", **held, "sent": now - 300, "answer": "u-oldest", "pressable": True, "reply_head": "Oldest reply"},
            {"text": "Ready line", **held, "sent": now - 200, "answer": "u-ready", "reply_head": "Ready reply"},
            {"text": "Ready, second", **held, "sent": now - 100, "answer": "u-second", "reply_head": "Second reply"}]


SPY = """(() => { window.__errs = []; window.__opened = [];
  window.addEventListener('error', (e) => window.__errs.push(String(e.message)));
  window.addEventListener('unhandledrejection', (e) => window.__errs.push(String(e.reason)));
  const ce = console.error; console.error = (...a) => { window.__errs.push(a.join(' ')); ce.apply(console, a); };
  document.addEventListener('click', (e) => { if (e.target.closest && e.target.closest('#chat-strip-wait a')) e.preventDefault(); });   // no new tab
})()"""
# a turn sent to the session (POST api/outbox/<name>): the page's fetch records each one and answers it as taken (queued), or as refused when `__refuse` is set (a press of a held reply sends none);
# with `__keep` set it also holds each taken turn and lists it (GET api/outbox/<name>) the way the server does, so the page's own refresh does not find the turn gone
SPY_POST = """(() => { window.__posts = []; window.__refuse = false; window.__keep = false; const box = [], real = window.fetch;
  const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  window.fetch = (u, o) => {
    const url = String(u);
    if (url.startsWith("api/outbox/") && window.__keep && (!o || o.method !== "POST")) return Promise.resolve(json({ ok: true, messages: box }));
    if (!url.startsWith("api/outbox/") || !o || o.method !== "POST") return real(u, o);
    const body = JSON.parse(o.body);
    __posts.push(body.text);
    if (window.__refuse) return Promise.resolve(json({ ok: false, error: "refused", messages: [] }, 500));
    const now = Date.now();
    const message = { id: "p" + __posts.length, cid: body.cid, text: body.text, uploads: [], state: "queued", reason: null, detail: "", error: "", created: now, updated: now };
    if (window.__keep) box.push(message);
    return Promise.resolve(json({ ok: true, message, messages: window.__keep ? box : [] }));
  };
  return ''; })()"""
ROW = "[...document.querySelectorAll('#chat-strip-onit-panel .wait-row')].find((r) => r.textContent.includes(%s))"


def open_states(browser, served, monkeypatch, size, motion=None, hash_=None):
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": SPY})
    open_strip(browser, served, monkeypatch, size, hash_=hash_, waiting=[], motion=states() if motion is None else motion)
    if size[0] < 700:
        phone(browser, size[0])
    browser.settle(PIN)


# WIDE for the v3 page: a row's parts that are not drawn (v3 hides the old time text, `.wait-meta > span`, and draws its own `.v3-ago`) have no place to be outside the row,
# so only the parts that are shown are measured against it, and the v3 title and time are among them.
_OUT = "for (const n of row.querySelectorAll('.wait-id, .wait-link, .wait-title, .wait-meta, .wait-meta > span')) { const r"
assert _OUT in WIDE
WIDE_V3 = WIDE.replace(_OUT, "for (const n of [...row.querySelectorAll('.wait-id, .wait-link, .wait-title, .wait-meta, .wait-meta > span, .v3-title, .v3-ago')].filter(shown)) { const r")


def open_drawer(browser) -> None:
    """The drawer open on a phone, from the bar's button: after a list was opened by a drawer row the drawer is still on its way out and its step back in the history is in flight,
    so the page is waited for first (drawer_open reads the sidebar's box, which a drawer on its way out has not left yet)."""
    assert wait_for(browser, "!nav.busy", 10.0)
    browser.evaluate("(() => { if (!document.body.classList.contains('side-open')) document.getElementById('v3-rail-open').click(); return ''; })()")
    assert wait_for(browser, "(document.getAnimations().forEach((a) => { try { a.finish(); } catch (e) {} }), document.body.classList.contains('side-open') && document.getElementById('sidebar').getBoundingClientRect().left === 0)", 10.0)
