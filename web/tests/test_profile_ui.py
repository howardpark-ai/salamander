"""The profile sheet (static/v3-profile.js) in a headless Chromium (skipped when none is installed), at a phone's and a wide screen's width: a photo
chosen, cut and saved, and a name changed, as a person does it. test_profile.py holds what needs no browser.

What a wrong answer costs: a photo stored on its side, a name that does not fit the header or shows in one place and not another, or a picture
the browser cannot open with no word about it. Names are made up; every temporary folder is removed as the test ends."""

from __future__ import annotations

import io
import json
import shutil

import pytest
from PIL import Image

from conftest import NAME
from helpers_board_items_ui import wait_for

DISPLAY = "Ada"
PHONE, DESKTOP = (390, 844), (1280, 800)
SIZES = [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")]
RED, BLUE = (220, 30, 30), (30, 30, 220)
WIDE_NAME = chr(0xD55C) * 10   # ten Hangul syllables, the widest name the server takes

FACE, PILL_NAME = "#v3-pill .v3-pill-face", "#v3-pill .v3-pill-name"
FACE_BTN = "#v3-pill-face-btn"
SHOWN = "(s) => { const n = document.querySelector(s); return !!n && n.offsetParent !== null; }"


@pytest.fixture(autouse=True)
def own_setup(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "sala-config"))
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_CHAT_NAME", DISPLAY)
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def open_chat(browser, served, size) -> None:
    browser.width, browser.height = size
    browser.send("Page.enable")
    browser.send("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": size[0] < 700})
    browser.send("Page.navigate", {"url": f"{served['url']}/v3/chat"})
    browser.wait_ready("!!state.selected")
    assert wait_for(browser, f"document.querySelector('{FACE_BTN}')?.hidden === false", 20.0), "the chat's avatar opens the sheet"


def shown(browser, selector: str) -> bool:
    return wait_for(browser, f"({SHOWN})({json.dumps(selector)})", 20.0)


def press(browser, selector: str) -> None:
    """A real mouse press at the middle of the element."""
    assert shown(browser, selector), selector
    browser.settle(f"document.querySelector({json.dumps(selector)})")
    x, y = browser.evaluate(f"(() => {{ const b = document.querySelector({json.dumps(selector)}).getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 2]; }})()")
    for kind in ("mousePressed", "mouseReleased"):
        browser.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1})


def open_sheet(browser) -> None:
    press(browser, FACE_BTN)
    assert shown(browser, "#v3-profile-name")
    assert wait_for(browser, "!document.getElementById('v3-profile-name').disabled", 20.0)


def choose(browser, path) -> None:
    doc = browser.send("DOM.getDocument", {})
    node = browser.send("DOM.querySelector", {"nodeId": doc["root"]["nodeId"], "selector": ".v3-profile-file"})
    browser.send("DOM.setFileInputFiles", {"files": [str(path)], "nodeId": node["nodeId"]})


def fits(browser) -> None:
    """The card is inside the window and the page does not scroll sideways."""
    left, right, top, bottom, width, height, scroll = browser.evaluate(
        "(() => { const b = document.querySelector('.v3-profile-card').getBoundingClientRect();"
        " return [b.left, b.right, b.top, b.bottom, innerWidth, innerHeight, document.documentElement.scrollWidth]; })()")
    assert left >= 0 and right <= width and top >= 0 and bottom <= height + 1 and scroll <= width, (left, right, top, bottom, width, height, scroll)


def box(browser, selector: str) -> list:
    """left, top, right, bottom."""
    return browser.evaluate(f"(() => {{ const b = document.querySelector({json.dumps(selector)}).getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; }})()")


@pytest.mark.parametrize("size", SIZES)
def test_the_avatar_is_its_own_button_wide_enough_for_a_finger(browser, served, size):
    open_chat(browser, served, size)
    assert browser.evaluate(f"(() => {{ const b = document.querySelector('{FACE_BTN}'); return b.tagName === 'BUTTON' && !b.parentElement.closest('button, [role=button]'); }})()")
    assert browser.evaluate("!document.querySelector('#v3-pill button, #v3-pill [role=button], #v3-pill [tabindex]')"), "no control inside the pill"
    btn, face, name = box(browser, FACE_BTN), box(browser, FACE), box(browser, PILL_NAME)
    assert btn[2] - btn[0] >= 44 and btn[3] - btn[1] >= 44 and btn[0] <= face[0] and btn[2] >= face[2], (btn, face)
    assert btn[2] <= name[0] + 0.5, f"a press on the name is still the pill's: {btn} {name}"


def stored(browser) -> Image.Image:
    """The picture the server serves for the chat session, read by the page."""
    data = browser.evaluate("fetch('api/config').then((r) => r.json()).then((c) => fetch(c.avatars[%s])).then((r) => r.arrayBuffer())"
                            ".then((b) => [...new Uint8Array(b)])" % json.dumps(NAME))
    return Image.open(io.BytesIO(bytes(data))).convert("RGB")


@pytest.mark.parametrize("size", SIZES)
def test_a_photo_taken_sideways_is_framed_and_saved_upright_and_can_be_undone(browser, served, tmp_path, size):
    # stored 1200x800 with the left half red and marked "turn a quarter clockwise": upright it is red above blue
    photo = Image.new("RGB", (1200, 800), BLUE)
    photo.paste(RED, (0, 0, 600, 800))
    exif = Image.Exif()
    exif[0x0112] = 6
    path = tmp_path / "photo.jpg"
    photo.save(path, "JPEG", exif=exif)
    open_chat(browser, served, size)
    open_sheet(browser)
    fits(browser)
    choose(browser, path)
    assert wait_for(browser, "!!document.querySelector('.v3-profile-stage canvas, .v3-profile-stage img') &&"
                             " !document.querySelector('.v3-profile-crop .v3-profile-main').disabled", 30.0)
    fits(browser)
    press(browser, ".v3-profile-crop .v3-profile-main")
    assert wait_for(browser, "document.getElementById('v3-profile').hidden", 30.0)
    if size == PHONE:
        toast, composer = box(browser, "#v3-profile-toast"), box(browser, "#composer")
        assert composer[3] > composer[1], "the message box is drawn"
        assert toast[3] <= composer[1] or toast[1] >= composer[3], f"the toast covers the message box: {toast} {composer}"
    got = stored(browser)
    assert got.size == (512, 512)
    top, bottom = got.getpixel((256, 40)), got.getpixel((256, 470))
    assert top[0] > 150 > top[2] and bottom[2] > 150 > bottom[0], (top, bottom)
    assert wait_for(browser, f"!!document.querySelector('{FACE} img')", 20.0), "the header wears it"
    press(browser, "#v3-profile-toast .v3-profile-undo")
    assert wait_for(browser, f"!document.querySelector('{FACE} img')", 20.0), "undo brings the letter back"


@pytest.mark.parametrize("size", SIZES)
def test_a_new_name_shows_everywhere_and_fits_the_header_and_the_default_comes_back(browser, served, size):
    open_chat(browser, served, size)
    open_sheet(browser)
    browser.evaluate(f"document.getElementById('v3-profile-name').value = {json.dumps(WIDE_NAME)}")
    press(browser, ".v3-profile-row .v3-profile-main")
    name = json.dumps(WIDE_NAME)
    assert wait_for(browser, f"document.querySelector('{PILL_NAME}').textContent === {name} && document.title === {name} + ' \u00b7 sala'", 30.0)
    assert browser.evaluate("document.querySelector('script[data-chat-name]').getAttribute('data-chat-name')") == WIDE_NAME
    assert wait_for(browser, f"document.querySelector('#title .name').textContent === {name}")
    cut = browser.evaluate(f"(() => {{ const n = document.querySelector('{PILL_NAME}'); return [n.scrollWidth, n.clientWidth]; }})()")
    assert cut[0] <= cut[1], f"the name is cut in the header: {cut}"
    open_sheet(browser)
    press(browser, ".v3-profile-reset")
    assert wait_for(browser, f"document.querySelector('{PILL_NAME}').textContent === {json.dumps(DISPLAY)}", 30.0)


def test_a_file_the_browser_cannot_open_is_said_in_words(browser, served, tmp_path):
    path = tmp_path / "photo.heic"
    path.write_bytes(b"\0\0\0\x18ftypheic not a picture this browser reads")
    open_chat(browser, served, PHONE)
    open_sheet(browser)
    choose(browser, path)
    assert wait_for(browser, "(() => { const p = document.querySelector('.v3-profile-status'); return !p.hidden && p.textContent.length > 0; })()", 30.0)
    assert browser.evaluate("document.querySelector('.v3-profile-crop').hidden")


@pytest.mark.parametrize("size", SIZES)
def test_the_sheet_is_a_layer_that_back_and_the_keyboard_work(browser, served, size):
    open_chat(browser, served, size)
    browser.evaluate(f"document.querySelector('{FACE_BTN}').focus()")
    for kind in ("keyDown", "keyUp"):
        browser.send("Input.dispatchKeyEvent", {"type": kind, "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13, **({"text": chr(13)} if kind == "keyDown" else {})})
    assert shown(browser, "#v3-profile-name")
    browser.evaluate("history.back()")
    assert wait_for(browser, "document.getElementById('v3-profile').hidden && !document.getElementById('app').inert", 20.0)
