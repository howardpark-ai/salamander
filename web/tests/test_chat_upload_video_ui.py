"""A video the web sent shows in the chat as a player (a headless Chromium at a phone's 390 px, in the light and the dark theme), and a stored file is read back
from the server with byte ranges. Held here: a message with an `upload` block draws a `<video controls preload="metadata" playsinline>` card whose src is the
stored file's route with `#t=0.1` and whose name is under it; another file is a link that downloads it, by its name and not by its folder; the card is no wider
than the column and the page does not scroll sideways; the waiting message restored from the server shows the same card with the file's name, not its folder;
the page's own request for the file with a Range answers 206. Runs when a Chromium is installed (conftest.py), else is skipped; GitHub CI runs it. Names are invented.
Not covered: that a given codec plays (a headless Chromium may carry none): the card is checked, not the decoding."""

from __future__ import annotations

import json
import urllib.request

import pytest

from conftest import CHAT_READY, NAME
from helpers_waiting_ui import STUB, msg, settle

HEX = "0123456789abcdef0123456789abcdef"
REF = f"{HEX}/demo-clip.mp4"
PDF = f"{HEX[::-1]}/notes.pdf"
MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + bytes(range(256)) * 40

DRAW = """(() => {
  document.querySelector('#chat').replaceChildren();
  renderMessage({ role: "user", uuid: "demo-u1", ts: "2026-10-14T10:00:00.000Z", blocks: [
    { kind: "upload", ref: %s, name: "demo-clip.mp4", video: true },
    { kind: "upload", ref: %s, name: "notes.pdf", video: false },
    { kind: "text", text: "look at both", truncated: false }] });
  return true; })()"""

MEASURE = """(() => {
  const chat = document.querySelector('#chat'), c = chat.getBoundingClientRect(), v = document.querySelector('#chat .sent-video'), r = v.getBoundingClientRect();
  const vid = v.querySelector('video'), a = document.querySelector('#chat a.sent-file');
  return { vw: innerWidth, scrollW: document.documentElement.scrollWidth, chatRight: c.right, cardLeft: r.left, cardRight: r.right, cardW: r.width,
           videoW: vid.getBoundingClientRect().width, videoH: vid.getBoundingClientRect().height, controls: vid.controls, preload: vid.getAttribute('preload'),
           inline: vid.hasAttribute('playsinline'), src: vid.getAttribute('src'), cap: v.querySelector('.sv-name').textContent,
           link: a && { text: a.querySelector('.sf-name').textContent, href: a.getAttribute('href'), download: a.getAttribute('download'),
                        under: getComputedStyle(a.querySelector('.sf-name')).textDecorationLine },
           capClipped: v.querySelector('.sv-name').scrollWidth > v.querySelector('.sv-name').clientWidth + 1 && getComputedStyle(v.querySelector('.sv-name')).textOverflow !== 'ellipsis' };
})()"""


def store(served):
    """The file really stored, so the card's video loads from the route and does not stall the page on a 404."""
    return json.loads(urllib.request.urlopen(urllib.request.Request(
        served["url"] + "/api/upload?name=demo-clip.mp4", data=MP4, headers={"Content-Type": "video/mp4"}), timeout=10).read())["name"]


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
def test_a_sent_video_is_a_player_card_inside_the_phone_column_and_a_file_a_download_link(served, browser, dark):
    REF = store(served)
    browser.open(f"{served['url']}/#s={NAME}", dark=dark)
    browser.wait_ready(CHAT_READY)
    assert browser.evaluate(DRAW % (json.dumps(REF), json.dumps(PDF)))
    settle(browser)
    got = browser.evaluate(MEASURE)
    assert got["vw"] == 390, got
    assert got["preload"] == "metadata" and got["controls"] and got["inline"], got
    assert got["src"] == f"api/upload/{REF}#t=0.1" and got["cap"] == "demo-clip.mp4", got
    assert got["scrollW"] <= got["vw"] and got["cardRight"] <= got["chatRight"] + 1 and got["cardLeft"] >= 0, got
    assert 0 < got["cardW"] <= 390 and got["videoW"] <= got["cardW"] + 1 and got["videoH"] > 0, got
    assert got["link"] == {"text": "notes.pdf", "href": f"api/upload/{PDF}", "download": "notes.pdf", "under": "underline"}, got
    assert not got["capClipped"], got


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
def test_a_waiting_message_restored_from_the_server_shows_the_video_card_with_the_file_name(served, browser, dark):
    browser.open(f"{served['url']}/#s={NAME}", dark=dark)
    browser.wait_ready(CHAT_READY)
    assert browser.evaluate(STUB)
    box = [msg(1, "", uploads=(REF,)), msg(2, "", uploads=(PDF,))]
    browser.evaluate("window.__box = %s; SalaWaiting.sync(%s, __box, true); ''" % (json.dumps(box), json.dumps(NAME)))
    got = browser.evaluate("""(() => ({ video: [...document.querySelectorAll('#chat .msg.pending .sent-video .sv-name')].map((n) => n.textContent),
      files: [...document.querySelectorAll('#chat .msg.pending .sent-file .sf-name')].map((n) => n.textContent),
      text: document.querySelector('#chat').textContent.includes(%s), scrollW: document.documentElement.scrollWidth, vw: innerWidth }))()""" % json.dumps(HEX))
    assert got["video"] == ["demo-clip.mp4"] and got["files"] == ["notes.pdf"] and not got["text"] and got["scrollW"] <= got["vw"], got


def test_the_page_reads_a_stored_video_back_with_a_byte_range(served, browser):
    ref = json.loads(urllib.request.urlopen(urllib.request.Request(
        served["url"] + "/api/upload?name=demo-clip.mp4", data=MP4, headers={"Content-Type": "video/mp4"}), timeout=10).read())["name"]
    browser.open(f"{served['url']}/#s={NAME}")
    browser.wait_ready(CHAT_READY)
    got = browser.evaluate("""fetch(%s, { headers: { Range: "bytes=0-9" } }).then(async (r) => ({ status: r.status, type: r.headers.get("content-type"),
      range: r.headers.get("content-range"), n: (await r.arrayBuffer()).byteLength }))""" % json.dumps("api/upload/" + ref))
    assert got == {"status": 206, "type": "video/mp4", "range": f"bytes 0-9/{len(MP4)}", "n": 10}, got


@pytest.mark.parametrize("width", [1280, 390])
def test_a_file_chip_keeps_its_own_height_beside_a_video_card_and_stacks_on_a_phone(served, browser, width):
    browser.width = width
    ref = store(served)
    browser.open(f"{served['url']}/#s={NAME}")
    browser.wait_ready(CHAT_READY)
    assert browser.evaluate(DRAW % (json.dumps(ref), json.dumps(PDF)))
    settle(browser)
    got = browser.evaluate("""(() => { const v = document.querySelector('#chat .sent-video').getBoundingClientRect(), f = document.querySelector('#chat .sent-file').getBoundingClientRect();
      return { vTop: v.top, vBottom: v.bottom, vH: v.height, fTop: f.top, fH: f.height, vw: innerWidth }; })()""")
    assert got["vw"] == width, got
    assert got["fH"] < 60 and got["fH"] < got["vH"], got                    # not stretched to the card's height
    if width >= 1000:
        assert abs(got["fTop"] - got["vTop"]) < 1, got                      # side by side, the chip at the card's top
    else:
        assert got["fTop"] >= got["vBottom"] - 1, got                       # stacked under it
