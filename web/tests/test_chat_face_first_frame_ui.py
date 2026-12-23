"""The chat session's picture is on its face from the first frame that draws one (static/v3-names.js SalaAvatar; the served page carries the picture,
app.py _chat_face), in a headless Chromium (skipped when none is installed).

api/config and api/chat answer late, as on a slow network. Every write to a face of the chat session (the sender line's, the header pill's) is checked for a letter,
and every frame that shows such a face for a loaded picture. With no picture the letter is right. A picture changed or removed since the last load is not drawn
again after the next load. Pictures and names are made up; every temporary folder is removed as the test ends."""

from __future__ import annotations

import io
import json
import shutil

import pytest
from PIL import Image

from sala_web import profile as PF

from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_chat_boot_ui import second_session
from helpers_chat_layer_ui import write
from test_chatturns import assistant, human

DISPLAY = "Zed"
PHONE, DESKTOP = (390, 844), (1280, 800)
SIZES = [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")]
RED, BLUE = (220, 30, 30), (30, 30, 220)

# letters: every letter a face of the chat session ever held. frames: every animation frame's faces of it that are on screen, with what each draws
RECORD = """(() => {
  const letters = window.__letters = [], frames = window.__frames = [];
  const faces = () => [...document.querySelectorAll('.v3-avatar, .v3-pill-face')].filter((n) => n.dataset.session === %s);
  const where = (n) => n.classList.contains('v3-pill-face') ? 'pill' : 'line';
  new MutationObserver(() => { for (const n of faces()) if (n.textContent) letters.push([where(n), n.textContent]); })
    .observe(document, { subtree: true, childList: true, characterData: true, attributes: true });
  const read = () => {
    for (const n of faces()) {
      if (!n.checkVisibility({ visibilityProperty: true }) || !n.getBoundingClientRect().width) continue;
      const img = n.querySelector('img');
      let color = null;
      if (img && img.complete && img.naturalWidth) {
        const c = document.createElement('canvas').getContext('2d'); c.drawImage(img, 0, 0, 1, 1);
        color = c.getImageData(0, 0, 1, 1).data[0] > 128 ? 'red' : 'blue';
      }
      frames.push([where(n), color, n.textContent]);
    }
    requestAnimationFrame(read);
  };
  requestAnimationFrame(read);
})()""" % json.dumps(NAME)

LATE = """(() => {
  const real = window.fetch.bind(window), late = { "api/config": ["__config", 2500], "api/chat": ["__chat", 4000] };
  for (const [flag] of Object.values(late)) window[flag] = false;
  window.fetch = (url, o) => {
    const hit = late[String(url)];
    if (!hit) return real(url, o);
    return new Promise((r) => setTimeout(r, hit[1])).then(() => real(url, o)).then((a) => { window[hit[0]] = true; return a; });
  };
})()"""


@pytest.fixture(autouse=True)
def own_setup(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "sala-config"))
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_CHAT_NAME", DISPLAY)
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def registry(served):
    return served["settings"].sala_state_dir / "sessions.json"


def upload(served, color) -> None:
    out = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(out, "PNG")
    PF.set_picture(PF.normalize_picture(out.getvalue()), registry(served))


def start(browser, served, size, dark) -> None:
    second_session(served)
    write(served, human("are you there", 1), assistant("yes", 2))   # a reply, so a sender line is drawn
    browser.send("Page.enable")
    for source in (RECORD, LATE):
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": source})
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}]})
    browser.width, browser.height = size
    browser.send("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": size[0] < 700})
    browser.send("Page.navigate", {"url": f"{served['url']}/chat"})


def drawn(browser) -> tuple[list, list]:
    """Once both late answers are in and both faces (the sender line's, the header pill's) are on screen: (letters ever held, frames)."""
    seen = "[...new Set(window.__frames.map((f) => f[0]))].sort().join() === 'line,pill'"
    assert wait_for(browser, f"window.__config && window.__chat && {seen}", 60.0), browser.evaluate("[window.__config, window.__chat, window.__frames.slice(-4)]")
    return browser.evaluate("new Promise((r) => setTimeout(() => r([window.__letters, window.__frames]), 500))")


def reload(browser) -> None:
    browser.evaluate("window.__old = 1")
    browser.send("Page.reload")
    assert wait_for(browser, "!window.__old && window.__chat === false", 30.0)


def only_picture(browser, color: str) -> None:
    letters, frames = drawn(browser)
    assert letters == [], f"a letter was drawn where a picture is set: {letters[:6]}"
    wrong = [f for f in frames if f[1] != color]
    assert not wrong, f"a frame showed a face without the {color} picture: {wrong[:6]}"


def only_letter(browser) -> None:
    _, frames = drawn(browser)
    wrong = [f for f in frames if f[1] is not None or f[2] != "Z"]
    assert not wrong, f"a face without a picture is its letter: {wrong[:6]}"


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
@pytest.mark.parametrize("size", SIZES)
def test_the_picture_is_on_the_face_from_the_first_frame_on_a_cold_start_and_a_reload(browser, served, size, dark):
    upload(served, RED)
    start(browser, served, size, dark)
    only_picture(browser, "red")
    reload(browser)
    only_picture(browser, "red")


@pytest.mark.parametrize("size", SIZES)
def test_a_changed_or_removed_picture_is_not_drawn_again_after_the_next_load(browser, served, size):
    upload(served, RED)
    start(browser, served, size, False)
    only_picture(browser, "red")
    upload(served, BLUE)
    reload(browser)
    only_picture(browser, "blue")
    PF.remove_picture(registry(served))
    reload(browser)
    only_letter(browser)


@pytest.mark.parametrize("size", SIZES)
def test_with_no_picture_set_the_face_is_the_letter(browser, served, size):
    start(browser, served, size, False)
    only_letter(browser)

