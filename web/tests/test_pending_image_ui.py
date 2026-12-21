"""A message sent with a picture keeps its thumbnail in every state of its life: while it is sent, while it waits (queued), when Claude read it in
the middle of a turn, and once the transcript's copy of it is drawn. The transcript's copy of a prompt read mid-turn (a queued_command line) may hold
no image block, and the bubble that showed the picture is dropped when that copy arrives; the copy has to keep showing the sender's own picture.

The page runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`); without one these are skipped. The bubble is made the
way send() makes it (a pending entry with an object URL), since the fake session has no pane to send to."""

from __future__ import annotations

from conftest import CHAT_READY, NAME

MAKE = """(() => {
  const url = URL.createObjectURL(new Blob([Uint8Array.from([137, 80, 78, 71])], { type: "image/png" }));
  const p = { id: 9001, session: state.selected, text: "look at this", images: [{ name: "a0.png", url, file: null }], status: "sending", sentAt: Date.now() };
  state.pending.push(p); redrawPending(p); placeBubble(p.node); window.__url = url; return url; })()"""
PENDING_THUMBS = """[...document.querySelectorAll("#chat > .msg.local.pending img.thumb")].map((i) => i.src)"""
COPY_THUMBS = """[...document.querySelectorAll('#chat > .msg[data-uuid="mid-1"] img.thumb')].map((i) => i.src)"""
COPY = """renderMessage({ role: "user", uuid: "mid-1", ts: new Date().toISOString(), blocks: [{ kind: "text", text: "look at this" }] }, { live: true })"""


def opened(browser, served) -> str:
    browser.open(f"{served['url']}/#s={NAME}")
    browser.wait_ready(CHAT_READY)
    return browser.evaluate(MAKE)


def test_the_thumbnail_shows_while_the_message_is_sent(served, browser):
    url = opened(browser, served)
    assert browser.evaluate(PENDING_THUMBS) == [url]


def test_the_thumbnail_stays_while_the_message_waits_in_the_queue(served, browser):
    url = opened(browser, served)
    browser.evaluate("""(() => { const p = state.pending[0]; Object.assign(p, { ob: true, cid: "c1", mid: "m1", state: "queued", status: "waiting" }); redrawPending(p); return 1; })()""")
    assert browser.evaluate("""!!document.querySelector("#chat > .msg.local.waiting")""")
    assert browser.evaluate(PENDING_THUMBS) == [url]


def test_the_thumbnail_stays_when_a_prompt_read_mid_turn_comes_without_an_image_block(served, browser):
    url = opened(browser, served)
    browser.evaluate("""(() => { const p = state.pending[0]; Object.assign(p, { ob: true, cid: "c1", mid: "m1", state: "queued", status: "waiting" }); redrawPending(p); return 1; })()""")
    assert browser.evaluate(COPY)
    assert browser.evaluate("state.pending.length") == 0                      # the copy took the bubble's place
    assert browser.evaluate(COPY_THUMBS) == [url]


def test_the_thumbnail_stays_when_the_copy_is_drawn_again(served, browser):
    url = opened(browser, served)
    assert browser.evaluate(COPY)
    browser.evaluate("""document.querySelector('#chat > .msg[data-uuid="mid-1"]').remove(); 1""")
    assert browser.evaluate(COPY)                                              # a re-render of the chat draws it again, the bubble long gone
    assert browser.evaluate(COPY_THUMBS) == [url]


def test_a_copy_that_holds_its_own_image_block_shows_that_one_only(served, browser):
    opened(browser, served)
    browser.evaluate("""renderMessage({ role: "user", uuid: "mid-1", ts: new Date().toISOString(),
      blocks: [{ kind: "image", url: "api/image/x/mid-1/0/-1" }, { kind: "text", text: "look at this" }] }, { live: true })""")
    got = browser.evaluate(COPY_THUMBS)
    assert len(got) == 1 and got[0].endswith("api/image/x/mid-1/0/-1"), got


FROM_SERVER = """(() => { SalaWaiting.sync(%r, [{ id: "m9", cid: "c9", text: "look at this", state: "queued", reason: null, created: Date.now(), updated: Date.now(),
  uploads: ["0123456789abcdef0123456789abcdef.png", "0123456789abcdef0123456789abcdef/notes.pdf"] }], true); return 1; })()"""
SERVER_THUMBS = """[...document.querySelectorAll("#chat > .msg.local.pending img.thumb")].map((i) => i.getAttribute("src"))"""
SERVER_FILES = """[...document.querySelectorAll("#chat > .msg.local.pending .sent-file")].length"""


def test_a_waiting_message_from_the_server_shows_its_picture_on_a_page_that_did_not_send_it(served, browser):
    browser.open(f"{served['url']}/#s={NAME}")
    browser.wait_ready(CHAT_READY)
    browser.evaluate(FROM_SERVER % NAME)
    assert browser.evaluate(SERVER_THUMBS) == ["api/upload-image/0123456789abcdef0123456789abcdef.png"]
    assert browser.evaluate(SERVER_FILES) == 1                                 # the pdf stays a file chip
