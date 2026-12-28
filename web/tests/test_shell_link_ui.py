"""A link to the Shell, the menu's Shell entry and the phone's key row and Paste, at 390 px (the app and a narrow mobile web page).

The tmux half is test_shell_drawer.py's fake and the terminal inside the frame is a stand-in object: nothing here reaches a real shell.
Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else skipped.
"""

from __future__ import annotations

import json

import pytest

from conftest import CHAT_READY, NAME, advanced_on
from helpers_v3_menu_ui import click as press
from test_shell_drawer import SESSION, fake, settle, until, wait_keys  # noqa: F401  (fake is a fixture)

BOARD = "https://board.example.test"
LINK = f"{BOARD}/sessions/terminal?arg={SESSION}"
VALUE = "made-up words, not a secret 1234"
OPEN = "(() => !document.querySelector('#shell-drawer').hidden)()"


@pytest.fixture
def chat(served, browser, fake, monkeypatch, request):
    monkeypatch.setenv("SALA_BOARD_URL", BOARD)
    advanced = getattr(request, "param", True)
    if advanced:
        advanced_on(served)
    browser.open(f"{served['url']}/#s={NAME}" if advanced else f"{served['url']}/", keep_advanced=True)
    browser.wait_ready(CHAT_READY if advanced else "typeof state !== 'undefined'")
    until(browser, "typeof state !== 'undefined' && state.current && state.shellSession")
    return browser


def put_link(b, href, target="_blank", where="#main", doc="document"):
    b.evaluate(f"""(() => {{ const d = {doc}, a = d.createElement("a"); a.id = "t-link"; a.href = {json.dumps(href)}; a.textContent = "open the shell";
      if ({json.dumps(target)}) a.target = {json.dumps(target)}; a.style.cssText = "position:fixed;left:40px;top:200px;z-index:80;padding:12px;background:#fff;color:#000";
      d.querySelector({json.dumps(where)}).append(a);
      // what the page leaves to the browser is recorded and then stopped, so the test page never goes away
      window.__left = 0; window.addEventListener("click", (e) => {{ if (!e.defaultPrevented) {{ window.__left++; e.preventDefault(); }} }}); }})()""")
    settle(b)


@pytest.mark.parametrize("chat", [True, False], indirect=True, ids=["advanced", "daily"])
@pytest.mark.parametrize("target", ["_blank", ""])
def test_a_shell_link_opens_the_shell_in_the_page_and_back_returns(chat, fake, target):
    b = chat
    before = b.evaluate("location.href")
    put_link(b, LINK, target)
    press(b, "#t-link")
    assert until(b, OPEN), "the Shell did not open"
    assert until(b, "document.querySelectorAll('#shell-term iframe').length")
    assert b.evaluate("window.__left") == 0 and b.evaluate("location.href") == before
    assert until(b, "history.state && history.state.sala && history.state.sala.layers.length")
    b.evaluate("history.back()")
    assert until(b, "document.querySelector('#shell-drawer').hidden")
    assert b.evaluate("location.href") == before


@pytest.mark.parametrize("href", [f"{BOARD}/sessions/terminal?arg=some-agent", f"https://else.example.test/sessions/terminal?arg={SESSION}"])
def test_another_terminal_or_another_origin_stays_the_browsers(chat, href):
    b = chat
    put_link(b, href)
    press(b, "#t-link")
    settle(b)
    assert b.evaluate("window.__left") == 1 and not b.evaluate(OPEN)


def test_an_account_that_is_not_the_owner_gets_no_shell_from_a_link(chat, fake):
    b = chat
    b.evaluate("document.documentElement.dataset.owner = '0'; ''")
    put_link(b, LINK)
    press(b, "#t-link")
    b.evaluate("setShell(true); ''")
    settle(b)
    assert not b.evaluate(OPEN) and fake.opens == 0


def test_a_link_on_a_board_page_in_the_frame_opens_the_shell(chat, served, monkeypatch):
    b = chat
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + "/board-stub")
    b.open(f"{served['url']}/#board=/canvas/7")
    assert until(b, "(() => { const f = document.querySelector('#board-frame'); return f && f.contentDocument && f.contentDocument.getElementById('where') && state.shellSession; })()")
    put_link(b, f"{served['url']}/terminal?arg={SESSION}", "", "body", "document.querySelector('#board-frame').contentDocument")
    b.evaluate("document.querySelector('#board-frame').contentDocument.querySelector('#t-link').click(); ''")
    assert until(b, OPEN)


def test_the_shell_is_on_top_of_the_item_sheet(chat):
    b = chat
    b.evaluate("(() => { const s = document.createElement('div'); s.id = 't-sheet'; s.className = 'v3-item'; document.body.append(s); })()")
    put_link(b, LINK, where="#t-sheet")
    press(b, "#t-link")
    assert until(b, "document.querySelectorAll('#shell-term iframe').length")
    settle(b)
    assert b.evaluate("(() => { const r = document.querySelector('#shell-close').getBoundingClientRect(); "
                      "return !!document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2).closest('#shell-drawer'); })()")


def open_menu_drawer(b):
    press(b, "#v3-rail-open")
    assert until(b, "document.body.classList.contains('side-open')")
    b.evaluate("new Promise((r) => setTimeout(r, 400))")


def test_with_advanced_on_the_menu_has_a_shell_entry(chat):
    b = chat
    open_menu_drawer(b)
    assert until(b, "document.querySelector('#v3-go-shell') && document.querySelector('#v3-go-shell').getClientRects().length")
    press(b, "#v3-go-shell")
    assert until(b, OPEN)
    b.evaluate("new Promise((r) => setTimeout(r, 400))")
    assert b.evaluate(OPEN) and not b.evaluate("document.body.classList.contains('side-open')")
    b.evaluate("history.back()")
    assert until(b, "document.querySelector('#shell-drawer').hidden")


@pytest.mark.parametrize("chat", [False], indirect=True, ids=["daily"])
def test_with_advanced_off_the_menu_has_the_shell_entry(chat):
    b = chat
    open_menu_drawer(b)
    assert b.evaluate("!!document.querySelector('#v3-go-shell')"
                      " && document.querySelector('#v3-go-shell').getClientRects().length > 0")


BOXES = "[...document.querySelectorAll('%s button[data-key]')].map((e) => { const r = e.getBoundingClientRect(); return [e.dataset.key, r.width, r.height, r.left, r.right]; })"
KEYS = ["Escape", "Tab", "ctrl", "C-c", "paste", "Left", "Up", "Down", "Right"]
# the terminal in the frame stands in; the clipboard cannot be read, as in the Android app's WebView
STAND_IN = """(() => { const f = document.querySelector('%s iframe'); window.__pasted = []; window.__typed = []; window.__focused = 0;
  f.contentWindow.term = { paste: (t) => window.__pasted.push(t), input: (d) => window.__typed.push(d), focus: () => { window.__focused++; } };
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { readText: () => Promise.reject(new Error("denied")), writeText: () => Promise.resolve() } }); })()"""
PASTE_EVENT = """(() => { const t = document.querySelector('.shell-paste textarea'), d = new DataTransfer(); d.setData('text/plain', %s);
  return t.dispatchEvent(new ClipboardEvent('paste', { clipboardData: d, bubbles: true, cancelable: true })); })()"""


def keys_and_paste(b, fake, row, host):
    boxes = b.evaluate(BOXES % row)
    assert [k for k, *_ in boxes] == KEYS, boxes
    for name, w, h, left, right in boxes:
        assert w >= 44 and h >= 40 and left >= 0 and right <= 390, (name, w, h, left, right)
    press(b, f"{row} [data-key='Left']")
    press(b, f"{row} [data-key='Right']")
    wait_keys(fake, 2)
    assert fake.keys == ["Left", "Right"]
    b.evaluate(STAND_IN % host)
    press(b, f"{row} [data-key='paste']")
    assert until(b, "!!document.querySelector('.shell-paste textarea')")
    b.evaluate(PASTE_EVENT % json.dumps(VALUE))
    settle(b)
    assert b.evaluate("window.__pasted") == [VALUE]
    # nothing of what was pasted stays on the page, and the box is gone
    assert not b.evaluate("!!document.querySelector('.shell-paste')")
    assert VALUE not in b.evaluate("document.body.innerHTML + JSON.stringify(localStorage)")


def test_the_drawer_has_arrows_and_paste(chat, fake):
    b = chat
    b.evaluate("setShell(true); ''")
    assert until(b, "document.querySelectorAll('#shell-term iframe').length")
    settle(b)
    keys_and_paste(b, fake, "#shell-keys", "#shell-term")


def test_a_clipboard_the_page_may_read_is_pasted_at_once(chat):
    b = chat
    b.evaluate("setShell(true); ''")
    assert until(b, "document.querySelectorAll('#shell-term iframe').length")
    settle(b)
    b.evaluate(STAND_IN % "#shell-term")
    b.evaluate("Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { readText: () => Promise.resolve(%s) } }); ''" % json.dumps(VALUE))
    press(b, "#shell-keys [data-key='paste']")
    assert until(b, "window.__pasted.length")
    assert b.evaluate("window.__pasted") == [VALUE] and not b.evaluate("!!document.querySelector('.shell-paste')")


# The Paste box under a real keyboard's event order (CDP input, not dispatched events)
BOX = "document.querySelector('.shell-paste textarea')"


@pytest.fixture
def box(chat):
    b = chat
    b.evaluate("setShell(true); ''")
    assert until(b, "document.querySelectorAll('#shell-term iframe').length")
    settle(b)
    b.evaluate(STAND_IN % "#shell-term")
    press(b, "#shell-keys [data-key='paste']")
    assert until(b, f"document.activeElement === {BOX} && !!{BOX}")
    return b


def key(b, name, code, text="", vk=0):
    down = {"type": "keyDown" if text else "rawKeyDown", "key": name, "code": code, "windowsVirtualKeyCode": vk}
    if text:
        down["text"] = text
    b.send("Input.dispatchKeyEvent", down)
    b.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": name, "code": code, "windowsVirtualKeyCode": vk})


def enter(b):
    key(b, "Enter", "Enter", "\r", 13)


def compose(b, word):
    for n in range(1, len(word) + 1):
        b.send("Input.imeSetComposition", {"text": word[:n], "selectionStart": n, "selectionEnd": n})


def typed_so_far(b):
    settle(b)
    assert b.evaluate("window.__pasted") == [], "typed text went as a paste"
    return "".join(b.evaluate("window.__typed"))


def still_open_and_empty(b):
    assert b.evaluate(f"!!{BOX} && document.activeElement === {BOX} && {BOX}.value === ''") and b.evaluate("window.__focused") == 0


def test_keys_typed_into_the_box_reach_the_shell_one_by_one_and_enter_submits(box):
    b = box
    for c in "made up":
        key(b, c, "Space" if c == " " else f"Key{c.upper()}", c)
    assert typed_so_far(b) == "made up"
    still_open_and_empty(b)
    enter(b)
    assert typed_so_far(b) == "made up\r"
    assert not b.evaluate("!!document.querySelector('.shell-paste')") and b.evaluate("window.__focused") == 1


def test_a_keyboard_that_names_no_key_still_types(box):
    b = box
    for c in "xyz":
        b.send("Input.dispatchKeyEvent", {"type": "rawKeyDown", "key": "Unidentified", "windowsVirtualKeyCode": 229})
        b.send("Input.insertText", {"text": c})
        b.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Unidentified", "windowsVirtualKeyCode": 229})
    assert typed_so_far(b) == "xyz"
    still_open_and_empty(b)


def test_a_composed_word_is_masked_then_sent_unsubmitted(box):
    b = box
    compose(b, "made")
    assert typed_so_far(b) == "", "sent before the word was committed"
    assert b.evaluate(f"getComputedStyle({BOX}).webkitTextSecurity") == "disc"
    b.send("Input.insertText", {"text": "made"})
    assert typed_so_far(b) == "made"
    still_open_and_empty(b)
    assert b.evaluate(f"getComputedStyle({BOX}).webkitTextSecurity") == "none"   # the placeholder reads
    compose(b, "up")
    b.send("Input.insertText", {"text": "up"})
    enter(b)
    assert typed_so_far(b) == "madeup\r"


def test_backspace_in_the_emptied_box_goes_to_the_shell(box):
    b = box
    key(b, "a", "KeyA", "a")
    key(b, "Backspace", "Backspace", vk=8)
    assert typed_so_far(b) == "a\x7f"


def test_a_chunk_a_keyboard_inserts_is_pasted_once(box):
    b = box
    b.send("Input.insertText", {"text": VALUE})
    settle(b)
    assert b.evaluate("window.__pasted") == [VALUE] and b.evaluate("window.__typed") == []
    assert not b.evaluate("!!document.querySelector('.shell-paste')")


def test_the_full_size_page_of_the_shell_has_the_keys_and_paste(served, browser, fake):
    b = browser
    b.open(f"{served['url']}/terminal?arg={SESSION}")
    assert until(b, "document.querySelector('#term-full iframe') && !document.querySelector('#term-keys').hidden")
    settle(b)
    inside = b.evaluate("(() => [document.querySelector('#term-full').getBoundingClientRect().bottom, document.querySelector('#term-keys').getBoundingClientRect().top])()")
    assert inside[0] <= inside[1] + 1, inside
    keys_and_paste(b, fake, "#term-keys", "#term-full")


def test_the_full_size_page_of_another_session_has_no_shell_keys(served, browser, fake):
    b = browser
    b.open(f"{served['url']}/terminal?arg=some-agent")
    assert until(b, "!!document.querySelector('#term-full iframe')")
    assert b.evaluate("document.querySelector('#term-keys').hidden")
