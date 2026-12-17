"""Quoting a reply's selected text into the composer, in a headless Chromium (chatquote.js, the composer hook in app.js, the bubble in renderMessage and pendingNode).

The rule: a button (desktop) or a chip (touch) shows only for a selection inside one assistant reply. A tap puts the selected lines, each with "> ", at the END of
the composer: what is already typed stays byte for byte, the quote starts on a new line, two quotes with nothing typed between are separated by one empty line.
Nothing is sent by the tap, the draft is kept, and a send carries the box's text byte for byte, less the quote's own closing newline when nothing was typed after it. A user's message shows its "> " runs as a blockquote with the
lines after it outside it, the links kept.

Held here: the button and the chip shown for a reply and not for the composer, the user's message or the sidebar; the composer text for a single line, a multi-line
selection, typed text before a quote and two quotes in a row; the draft kept and nothing sent; the send's text, with and without typing after a quote; the bubble with the line after a quote and the links
inside a quote; the quote's look (tinted box, accent edge, 13px, message text colour) in both themes at desktop and 360 px; on a phone (390 x 844, touch) the chip above the bottom 78 px and outside the two 56 px strips where iOS may draw its own selection menu (below the selection's end, above its start; for a two-line selection mid-screen, near the bottom, near the top, and a selection that fills the screen; the placement is checked against the strips, a real iPhone callout is not driven); on a desktop the button beside the END of the selection for a single line, a multi-line
selection and a selection dragged backwards, and above the line when text follows the end. What a wrong answer costs: typed text changed, a quote that lands mid-draft or is sent by the tap, a bubble that swallows the line after the
quote, a chip under the phone's bottom band where the browser's own bar sits, a button that jumps to the start of the selection or hides the words after it. Runs in a headless Chromium when one
is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All text is invented."""

from __future__ import annotations

import json
import time

import pytest

from conftest import NAME, transcript_file, transcript_line
from send_stub import spy_send
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat, open_page
from test_composer_editable import typed

REPLY = "Alpha line one is here.\n\nBeta second paragraph text.\n\nGamma third line ends now."
USER = "My own question"
PHONE, DESKTOP = (390, 844), (1280, 800)
BTN = ".quote-btn:not([hidden]), .quote-chip:not([hidden])"
BAR_H = 78
SPY = spy_send()


def transcript() -> str:
    return (transcript_line("user", [{"type": "text", "text": USER}], "q-1", human=True)
            + transcript_line("assistant", [{"type": "text", "text": REPLY}], "q-2", model="claude-opus-5-5"))


def open_reply(browser, served, monkeypatch, size, touch: bool = False, chat=NAME, doc=None) -> None:
    transcript_file(served).write_text(transcript())
    open_page(browser, served, monkeypatch, size, doc, chat=chat)
    assert wait_for(browser, "!!document.querySelector('.msg.assistant .md p')", 10.0)
    if touch:
        browser.touch(True)
        assert wait_for(browser, "matchMedia('(pointer: coarse) and (hover: none)').matches", 10.0)
    browser.evaluate(SPY)


def select(browser, start: str, end: str, backward: bool = False) -> None:
    """Selects from the first `start` to the `end` in the reply (dragged backwards when asked: the anchor is at the end)."""
    browser.evaluate("""(() => {
  const nodes = [], w = document.createTreeWalker(document.querySelector('.msg.assistant .md'), NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) nodes.push(n);
  const a = nodes.find((x) => x.textContent.includes(%(s)s)), b = nodes.find((x) => x.textContent.includes(%(e)s));
  const so = a.textContent.indexOf(%(s)s), eo = b.textContent.indexOf(%(e)s) + %(elen)d;
  const r = document.createRange(); r.setStart(a, so); r.setEnd(b, eo);
  const s = getSelection(); s.removeAllRanges();
  if (%(back)s) s.setBaseAndExtent(b, eo, a, so); else s.addRange(r);
  return s.toString(); })()""" % {"s": json.dumps(start), "e": json.dumps(end), "elen": len(end), "back": "true" if backward else "false"})
    assert wait_for(browser, f"!!document.querySelector({json.dumps(BTN)})", 5.0)


def select_element(browser, selector: str) -> None:
    browser.evaluate("(() => { const r = document.createRange(); r.selectNodeContents(document.querySelector(%s));"
                     " const s = getSelection(); s.removeAllRanges(); s.addRange(r); })()" % json.dumps(selector))
    time.sleep(0.5)   # the selection event runs on the next frame; the absence is checked after it


def tap(browser, selector: str = BTN) -> None:
    x, y = browser.evaluate("(() => { const r = document.querySelector(%s).getBoundingClientRect();"
                            " return [r.left + r.width / 2, r.top + r.height / 2]; })()" % json.dumps(selector))
    for kind in ("mousePressed", "mouseReleased"):
        browser.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1})


RECT = "(() => { const b = document.querySelector(%s); if (!b) return null; const r = b.getBoundingClientRect();" \
       " return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, cls: b.className, vw: innerWidth, vh: innerHeight }; })()" % json.dumps(BTN)
END_CHAR = """(() => { const r = getSelection().getRangeAt(0), e = r.endContainer, o = r.endOffset;
  const c = document.createRange(); c.setStart(e, o - 1); c.setEnd(e, o); const q = c.getBoundingClientRect();
  return { left: q.left, right: q.right, top: q.top, bottom: q.bottom }; })()"""
# how many boxes of the reply after the selection's end the button lies over
HIDDEN_AFTER = """(() => { const b = document.querySelector('.quote-btn').getBoundingClientRect();
  const s = getSelection().getRangeAt(0), after = document.createRange();
  after.setStart(s.endContainer, s.endOffset); after.setEndAfter(document.querySelector('.msg.assistant .md').lastChild);
  return [...after.getClientRects()].filter((q) => q.width > 0.5 && b.left < q.right && b.right > q.left
    && b.top < q.bottom && b.bottom > q.top).length; })()"""
COMPOSER = "getText()"


def composer_is(browser, text: str) -> bool:
    return wait_for(browser, "getText() === %s" % json.dumps(text), 5.0)


# ── presence and absence ─────────────────────────────────────────────────────
@pytest.mark.parametrize("size", [pytest.param(DESKTOP, id="desktop"), pytest.param(PHONE, id="phone")])
def test_the_button_shows_for_a_reply_selection_and_not_elsewhere(served, browser, monkeypatch, size):
    open_reply(browser, served, monkeypatch, size)
    select(browser, "Alpha", "is here.")
    assert browser.evaluate(RECT)["cls"] in ("quote-btn", "quote-chip")
    browser.evaluate("setText('typed words'); document.querySelector('#input').focus();")
    select_element(browser, "#input")
    assert browser.evaluate(f"!document.querySelector({json.dumps(BTN)})"), "the composer's own text"
    select_element(browser, ".msg.user .bubble")
    assert browser.evaluate(f"!document.querySelector({json.dumps(BTN)})"), "the user's own message"
    select_element(browser, "#sidebar")
    assert browser.evaluate(f"!document.querySelector({json.dumps(BTN)})"), "the sidebar"


def test_the_button_shows_in_the_chat_session_view_too(served, browser, monkeypatch):
    open_reply(browser, served, monkeypatch, DESKTOP, chat=NAME, doc=api_chat())
    select(browser, "Alpha", "is here.")
    assert browser.evaluate(RECT)["cls"] == "quote-btn"


# ── a triple click on a reply's last line ────────────────────────────────────
# A triple click ends its selection at the start of the next drawn block, which for a reply's last line is outside the
# reply. What lies between can hold text that is not drawn: the reply's footer (hidden unless Advanced is on) or a tool
# call (hidden unless tool calls are shown).
FOOTER = "\n\nWrite-up: not needed.\nBoard: nothing open."
LAST_LINES = {   # the reply's text, the element its last line is in, that line
    "paragraph": ("Intro paragraph.\n\nClosing paragraph of the reply.", "p:last-child", "Closing paragraph of the reply."),
    "list-item": ("Intro paragraph.\n\n- first item\n- last item of the reply.", "li:last-child", "last item of the reply."),
    "code-block": ("Run this:\n\n```\necho one\necho two\n```", "pre", "echo two"),
}
# a point on the last drawn line of an element, the element scrolled to the middle of the screen
LAST_LINE_POINT = """(() => { const e = document.querySelector(%s); e.scrollIntoView({ block: 'center' });
  const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT); let n, last;
  while ((n = w.nextNode())) if (n.textContent.trim()) last = n;
  const r = document.createRange(); r.selectNodeContents(last);
  const q = [...r.getClientRects()].filter((c) => c.width > 1).pop();
  return [q.left + 10, q.top + q.height / 2]; })()"""


def open_thread(browser, served, monkeypatch, *messages) -> None:
    """messages: (uuid, role, blocks), a str for blocks being one text block."""
    lines = ""
    for uuid, role, blocks in messages:
        blocks = [{"type": "text", "text": blocks}] if isinstance(blocks, str) else blocks
        extra = {"human": True} if role == "user" else {"model": "claude-opus-5-5"}
        lines += transcript_line(role, blocks, uuid, **extra)
    transcript_file(served).write_text(lines)
    open_page(browser, served, monkeypatch, DESKTOP)
    assert wait_for(browser, "!!document.querySelector('[data-uuid=\"%s\"] .actions')" % messages[-1][0], 10.0)


def triple_click(browser, selector: str) -> str:
    """Three real mouse clicks on the element's last line; returns the selected text, less its closing newlines."""
    browser.evaluate(LAST_LINE_POINT % json.dumps(selector))
    time.sleep(0.5)   # the chat may still be moving to its end
    x, y = browser.evaluate(LAST_LINE_POINT % json.dumps(selector))
    for n in (1, 2, 3):
        for kind in ("mousePressed", "mouseReleased"):
            browser.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": n})
    time.sleep(0.5)   # the second click's word already shows a button; wait for the third click's selection event
    return browser.evaluate("getSelection().toString().replace(/\\n+$/, '')")


@pytest.mark.parametrize("footer", [pytest.param("", id="no-footer"), pytest.param(FOOTER, id="hidden-footer")])
@pytest.mark.parametrize("kind", list(LAST_LINES))
@pytest.mark.parametrize("which", ["older", "newest"])
def test_a_triple_click_on_a_replys_last_line_offers_a_quote(served, browser, monkeypatch, which, kind, footer):
    reply, element, line = LAST_LINES[kind]
    messages = [("q-1", "user", USER), ("q-2", "assistant", reply + footer)]
    if which == "older":
        messages += [("q-3", "user", "Next question"), ("q-4", "assistant", "Next answer.")]
    open_thread(browser, served, monkeypatch, *messages)
    assert triple_click(browser, f'[data-uuid="q-2"] .md:not(.footer) {element}') == line
    assert wait_for(browser, f"!!document.querySelector({json.dumps(BTN)})", 5.0)
    tap(browser)
    assert composer_is(browser, f"> {line}\n"), browser.evaluate(COMPOSER)


def test_a_triple_click_offers_a_quote_when_a_hidden_tool_call_follows_the_text(served, browser, monkeypatch):
    blocks = [{"type": "text", "text": "I will look it up."},
              {"type": "tool_use", "id": "t-1", "name": "Bash", "input": {"command": "ls"}}]
    open_thread(browser, served, monkeypatch, ("q-1", "user", USER), ("q-2", "assistant", blocks))
    assert browser.evaluate("getComputedStyle(document.querySelector('[data-uuid=\"q-2\"] details.tool')).display") == "none"
    assert triple_click(browser, '[data-uuid="q-2"] .md p') == "I will look it up."
    assert wait_for(browser, f"!!document.querySelector({json.dumps(BTN)})", 5.0)


def test_a_triple_click_on_a_users_last_line_offers_no_quote(served, browser, monkeypatch):
    open_thread(browser, served, monkeypatch, ("q-1", "user", "First line\nlast line of mine"),
                ("q-2", "assistant", "An answer." + FOOTER))
    assert triple_click(browser, '[data-uuid="q-1"] .bubble') == "last line of mine"
    time.sleep(0.5)
    assert browser.evaluate(f"!document.querySelector({json.dumps(BTN)})")


@pytest.mark.parametrize("end", ["q-3", "q-4"], ids=["into-the-next-question", "into-the-next-reply"])
def test_a_selection_that_runs_into_another_message_offers_no_quote(served, browser, monkeypatch, end):
    open_thread(browser, served, monkeypatch, ("q-1", "user", USER), ("q-2", "assistant", "First answer." + FOOTER),
                ("q-3", "user", "Next question"), ("q-4", "assistant", "Next answer."))
    text = browser.evaluate("""(() => { const text = (s) => document.createTreeWalker(document.querySelector(s), NodeFilter.SHOW_TEXT).nextNode();
  const a = text('[data-uuid="q-2"] .md p'), b = text('[data-uuid="%s"] :is(.md p, .bubble)');
  getSelection().setBaseAndExtent(a, 0, b, 4); return getSelection().toString(); })()""" % end)
    assert text.startswith("First answer.") and text.endswith("Next")
    time.sleep(0.5)
    assert browser.evaluate(f"!document.querySelector({json.dumps(BTN)})")


# ── the composer text ────────────────────────────────────────────────────────
def test_a_tap_on_an_empty_composer_puts_the_quote_at_its_end_and_sends_nothing(served, browser, monkeypatch):
    open_reply(browser, served, monkeypatch, DESKTOP)
    select(browser, "Alpha", "is here.")
    tap(browser)
    assert composer_is(browser, "> Alpha line one is here.\n")
    assert browser.evaluate("(window.__sent || []).length") == 0
    assert browser.evaluate("document.activeElement === document.querySelector('#input')")
    assert browser.evaluate(f"!document.querySelector({json.dumps(BTN)})")


def test_a_quote_after_typed_text_starts_on_the_next_line(served, browser, monkeypatch):
    open_reply(browser, served, monkeypatch, DESKTOP)
    browser.evaluate("document.querySelector('#input').focus()")
    typed(browser, "Hello")
    select(browser, "Alpha", "is here.")
    tap(browser)
    assert composer_is(browser, "Hello\n> Alpha line one is here.\n")


@pytest.mark.parametrize("draft,kept", [
    pytest.param("Hello  ", "Hello  \n", id="trailing-spaces"),
    pytest.param("- q\n- ", "- q\n- \n", id="open-list-marker"),
    pytest.param("  indented\n\n\n", "  indented\n\n\n", id="empty-lines-at-the-end"),
])
def test_a_quote_leaves_the_typed_text_byte_for_byte(served, browser, monkeypatch, draft, kept):
    open_reply(browser, served, monkeypatch, DESKTOP)
    browser.evaluate("setText(%s); refreshSendButton();" % json.dumps(draft))
    select(browser, "Alpha", "is here.")
    tap(browser)
    assert composer_is(browser, kept + "> Alpha line one is here.\n"), browser.evaluate(COMPOSER)


def test_two_quotes_with_nothing_typed_between_are_one_empty_line_apart(served, browser, monkeypatch):
    open_reply(browser, served, monkeypatch, DESKTOP)
    select(browser, "Alpha", "is here.")
    tap(browser)
    assert composer_is(browser, "> Alpha line one is here.\n")
    select(browser, "Beta", "text.")
    tap(browser)
    assert composer_is(browser, "> Alpha line one is here.\n\n> Beta second paragraph text.\n")


def test_a_multi_line_selection_quotes_every_selected_line(served, browser, monkeypatch):
    open_reply(browser, served, monkeypatch, DESKTOP)
    select(browser, "Alpha", "ends now.")
    tap(browser)
    assert wait_for(browser, "getText().endsWith('> Gamma third line ends now.\\n')", 5.0)
    # one ">" line between paragraphs, so the quote stays one block
    assert browser.evaluate(COMPOSER) == ("> Alpha line one is here.\n>\n> Beta second paragraph text.\n>\n"
                                          "> Gamma third line ends now.\n")


def test_the_draft_is_kept_after_a_quote(served, browser, monkeypatch):
    open_reply(browser, served, monkeypatch, DESKTOP)
    select(browser, "Alpha", "is here.")
    tap(browser)
    assert composer_is(browser, "> Alpha line one is here.\n")
    assert wait_for(browser, "Object.values(localStorage).includes(getText())", 8.0)
    assert browser.evaluate("!document.querySelector('#send').disabled")


@pytest.mark.parametrize("draft,sent", [
    pytest.param("", "> Alpha line one is here.", id="a-quote-alone"),
    pytest.param("  hi ", "  hi \n> Alpha line one is here.", id="typed-before"),
])
def test_sending_right_after_a_quote_leaves_out_the_newline_it_added(served, browser, monkeypatch, draft, sent):
    open_reply(browser, served, monkeypatch, DESKTOP)
    browser.evaluate("setText(%s); refreshSendButton();" % json.dumps(draft))
    select(browser, "Alpha", "is here.")
    tap(browser)
    assert composer_is(browser, sent + "\n"), browser.evaluate(COMPOSER)
    tap(browser, "#send")
    assert wait_for(browser, "(window.__sent || []).length === 1", 8.0)
    assert browser.evaluate("window.__sent[0].text") == sent


def test_text_typed_after_a_quote_is_sent_byte_for_byte(served, browser, monkeypatch):
    open_reply(browser, served, monkeypatch, DESKTOP)
    select(browser, "Alpha", "is here.")
    tap(browser)
    assert composer_is(browser, "> Alpha line one is here.\n")
    typed(browser, "my answer ")
    tap(browser, "#send")
    assert wait_for(browser, "(window.__sent || []).length === 1", 8.0)
    assert browser.evaluate("window.__sent[0].text") == "> Alpha line one is here.\nmy answer "


def test_a_text_the_button_did_not_make_is_sent_byte_for_byte(served, browser, monkeypatch):
    open_reply(browser, served, monkeypatch, DESKTOP)
    text = "\n\n  \n> Alpha line one is here.\n\n"
    send_text(browser, text)
    assert wait_for(browser, "(window.__sent || []).length === 1", 8.0)
    assert browser.evaluate("window.__sent[0].text") == text


# ── the user's bubble ────────────────────────────────────────────────────────
BUBBLE = """(() => { const b = [...document.querySelectorAll('.msg.user .bubble')].pop();
  return { kids: [...b.children].map((c) => [c.tagName, c.textContent]),
           margin: getComputedStyle(b.querySelector('blockquote')).marginTop + ' ' + getComputedStyle(b.querySelector('blockquote')).marginBottom,
           links: [...b.querySelectorAll('blockquote a')].map((a) => a.getAttribute('href')),
           outside: [...b.querySelectorAll(':scope > div a')].map((a) => a.getAttribute('href')) }; })()"""


def send_text(browser, text: str) -> None:
    browser.evaluate("setText(%s); refreshSendButton();" % json.dumps(text))
    tap(browser, "#send")


def test_a_sent_quote_is_a_blockquote_and_the_line_after_it_is_outside(served, browser, monkeypatch):
    open_reply(browser, served, monkeypatch, DESKTOP)
    send_text(browser, "> Alpha line one is here.\n> Beta\nAfter the quote")
    assert wait_for(browser, "!!document.querySelector('.msg.user .bubble blockquote')", 8.0)
    b = browser.evaluate(BUBBLE)
    assert b["kids"] == [["BLOCKQUOTE", "Alpha line one is here.\nBeta"], ["DIV", "After the quote"]], b
    assert b["margin"] == "0px 8px", b      # nothing above the box, 8px between it and the line after it


QUOTE_LOOK = """(() => { const q = [...document.querySelectorAll('.msg.user .bubble blockquote')].pop(), c = getComputedStyle(q);
  const probe = document.createElement('div'); probe.style.color = 'var(--text)'; document.body.append(probe);
  const text = getComputedStyle(probe).color; probe.remove();
  return { size: c.fontSize, color: c.color, text, bg: c.backgroundColor, edge: c.borderLeftWidth + ' ' + c.borderLeftStyle + ' ' + c.borderLeftColor,
           radius: c.borderTopLeftRadius, bubble: getComputedStyle(q.parentElement).backgroundColor,
           qw: q.getBoundingClientRect().right, bw: q.parentElement.getBoundingClientRect().right }; })()"""


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [pytest.param(DESKTOP, id="desktop"), pytest.param((360, 740), id="phone-360")])
def test_a_sent_quote_is_a_tinted_box_with_small_text_in_the_message_colour(served, browser, monkeypatch, size, theme):
    open_reply(browser, served, monkeypatch, size)
    browser.evaluate("document.documentElement.dataset.theme = %s" % json.dumps(theme))
    send_text(browser, "> Alpha line one is here.\nAfter the quote")
    assert wait_for(browser, "!!document.querySelector('.msg.user .bubble blockquote')", 8.0)
    b = browser.evaluate(QUOTE_LOOK)
    assert b["size"] == "13px", b
    assert b["color"] == b["text"], b                      # the quote keeps the text colour, not the muted one
    assert b["radius"] == "8px", b
    assert b["edge"].startswith("4px solid "), b
    assert b["bg"] != "rgba(0, 0, 0, 0)" and b["bg"] != b["bubble"], b   # a tint is drawn over the bubble
    assert b["qw"] <= b["bw"], b                           # the box stays inside the bubble


def test_links_inside_a_quote_stay_links(served, browser, monkeypatch):
    open_reply(browser, served, monkeypatch, DESKTOP)
    send_text(browser, "> See https://example.com/quoted-page here\nand https://example.com/plain")
    assert wait_for(browser, "!!document.querySelector('.msg.user .bubble blockquote a')", 8.0)
    b = browser.evaluate(BUBBLE)
    assert b["links"] == ["https://example.com/quoted-page"], b
    assert b["outside"] == ["https://example.com/plain"], b


# ── placement ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("start,end,backward", [
    pytest.param("Alpha", "is here.", False, id="single-line"),
    pytest.param("Alpha", "ends now.", False, id="multi-line"),
    pytest.param("Alpha", "ends now.", True, id="multi-line-backwards"),
    pytest.param("Alpha", "is here.", True, id="single-line-backwards"),
])
def test_on_a_desktop_the_button_is_beside_the_end_of_the_selection(served, browser, monkeypatch, start, end, backward):
    open_reply(browser, served, monkeypatch, DESKTOP)
    select(browser, start, end, backward)
    b, e = browser.evaluate(RECT), browser.evaluate(END_CHAR)
    assert b["cls"] == "quote-btn", b
    assert 0 <= b["left"] - e["right"] <= 16, (b, e)        # right of the last selected character
    assert b["top"] < e["bottom"] and b["bottom"] > e["top"], (b, e)   # on the same line
    assert 0 <= b["left"] and b["right"] <= b["vw"] and 0 <= b["top"] and b["bottom"] <= b["vh"], b


def test_on_a_desktop_the_button_leaves_the_text_after_the_end_readable(served, browser, monkeypatch):
    open_reply(browser, served, monkeypatch, DESKTOP)
    select(browser, "Beta", "second")
    b, e = browser.evaluate(RECT), browser.evaluate(END_CHAR)
    assert b["cls"] == "quote-btn", b
    assert b["bottom"] <= e["top"], (b, e)                                          # raised above the selected line
    assert b["left"] - e["right"] <= 16 and b["right"] >= e["right"] - 1, (b, e)    # still at the end of the selection
    assert browser.evaluate(HIDDEN_AFTER) == 0, (b, e)


def test_on_a_phone_the_chip_stays_above_the_bottom_band(served, browser, monkeypatch):
    open_reply(browser, served, monkeypatch, PHONE, touch=True)
    select(browser, "Alpha", "is here.")
    b, e = browser.evaluate(RECT), browser.evaluate(END_CHAR)
    assert b["cls"] == "quote-chip", b
    assert b["bottom"] <= b["vh"] - BAR_H, b
    assert 0 <= b["left"] and b["right"] <= b["vw"] and 0 <= b["top"], b
    assert abs(b["top"] - e["top"]) <= 120, (b, e)           # near the end of the selection
    tap(browser)
    assert composer_is(browser, "> Alpha line one is here.\n")


LOOK = """(() => { const b = document.querySelector('.quote-btn:not([hidden]), .quote-chip:not([hidden])'), f = b.firstElementChild;
  const d = document.createElement('i'); d.style.color = getComputedStyle(document.documentElement).getPropertyValue('--accent');
  document.body.appendChild(d); const accent = getComputedStyle(d).color; d.remove();
  const c = getComputedStyle(f), r = f.getBoundingClientRect();
  return { bg: c.backgroundColor, fg: c.color, accent, icon: !!b.querySelector('svg'),
           text: b.querySelector('.q-text').textContent, aria: b.getAttribute('aria-label'), scroll: f.scrollWidth, width: r.width }; })()"""


@pytest.mark.parametrize("size, touch", [(DESKTOP, False), (PHONE, True), ((360, 740), True)])
def test_the_button_is_an_accent_chip_with_a_quote_mark_and_the_word(served, browser, monkeypatch, size, touch):
    open_reply(browser, served, monkeypatch, size, touch=touch)
    select(browser, "Alpha", "is here.")
    look = browser.evaluate(LOOK)
    assert look["bg"] == look["accent"], look               # filled with the page's accent, not a grey panel
    assert look["bg"] != look["fg"], look
    assert look["icon"] and look["text"] == "Quote" and look["aria"] == "Quote", look
    assert look["scroll"] <= look["width"] + 1, look        # the word is not cut off
    tap(browser)
    assert composer_is(browser, "> Alpha line one is here.\n")


# ── the chip stays out of the strips where iOS draws its own selection menu ───
# A real iPhone callout cannot be driven by a browser run: these tests check the chip's touch area against the strips the
# placement reserves (ZONE px below the end of the selection and above its start), not against iOS's actual menu.
# ZONE is MENU_ZONE of chatquote.js: the menu measured 15 to 59 CSS px under the highlight, and 5 px of margin under it.
ZONE = 64
WORDS = "amber brook cedar delta ember fjord glade harbor inlet juniper kelp lagoon meadow nectar orchid prairie quartz".split()


def long_reply() -> str:
    """Fourteen invented paragraphs, so the reply is taller than a phone screen; the seventh carries the two markers."""
    paras = []
    for i in range(14):
        body = " ".join(WORDS[(i + j) % len(WORDS)] for j in range(30))
        if i == 6:
            body = "Opening words of the paragraph SELSTART " + " ".join(WORDS[:14]) + " SELEND and the rest " + body
        paras.append(body)
    return "\n\n".join(paras)


SEL_BOXES = """(() => { const r = getSelection().getRangeAt(0), out = [], c = r.commonAncestorContainer;
  const w = document.createTreeWalker(c.nodeType === 3 ? c.parentNode : c, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) {
    if (!n.textContent.trim() || !r.intersectsNode(n)) continue;
    const s = document.createRange(); s.selectNodeContents(n);
    if (n === r.startContainer) s.setStart(n, r.startOffset);
    if (n === r.endContainer) s.setEnd(n, r.endOffset);
    for (const q of s.getClientRects()) if (q.width > 0.5 && q.height > 0.5) out.push({ top: q.top, bottom: q.bottom });
  }
  const p = document.getElementById('chat-pane').getBoundingClientRect();
  return { firstTop: out[0].top, lastBottom: out[out.length - 1].bottom, lines: new Set(out.map((q) => Math.round(q.top))).size, paneTop: p.top }; })()"""


def settled_rect(browser):
    """The button's box once it has held still for three frames in a row (the placement runs on a frame after the selection)."""
    return browser.evaluate("""new Promise((done) => { let last = null, same = 0, n = 0;
  const look = () => { const r = %s, k = JSON.stringify(r);
    same = k === last ? same + 1 : 0; last = k;
    if ((r && same >= 3) || ++n > 120) done(r); else requestAnimationFrame(look); };
  look(); })""" % RECT)


def chip_after_select(browser, served, monkeypatch, end_at=None, start_at=None, above_floor=None):
    """Opens a long reply on a phone, scrolls so the selection's end line bottom is at `end_at` (or its start line top at
    `start_at`), selects SELSTART..SELEND there, and returns (the chip's touch area, the selection's boxes). The pane is
    scrolled first and the selection made after it: a headless run sends no scroll event for a script's scroll."""
    monkeypatch.setitem(globals(), "REPLY", long_reply())
    open_reply(browser, served, monkeypatch, PHONE, touch=True)
    if above_floor is not None:   # `above_floor` px over the lowest line the chip may sit on: the bottom band, or the chat's own bottom where that is higher (the phone's tab bar and the composer are under it)
        end_at = min(PHONE[1] - BAR_H, browser.evaluate("document.getElementById('chat-pane').getBoundingClientRect().bottom")) - above_floor
    # the page opens at the end of the chat: bring the marked paragraph to the middle, select, and measure where it is
    browser.evaluate("""(() => { const p = [...document.querySelectorAll('.msg.assistant .md p')].find((x) => x.textContent.includes('SELSTART'));
      document.getElementById('chat-pane').scrollBy(0, p.getBoundingClientRect().top - 350); })()""")
    assert wait_for(browser, """(() => { const p = [...document.querySelectorAll('.msg.assistant .md p')].find((x) => x.textContent.includes('SELSTART'));
      return Math.abs(p.getBoundingClientRect().top - 350) < 1.5; })()""", 5.0)
    select(browser, "SELSTART", "SELEND")
    s = browser.evaluate(SEL_BOXES)
    by = s["lastBottom"] - end_at if end_at is not None else s["firstTop"] - start_at
    browser.evaluate("document.getElementById('chat-pane').scrollBy(0, %s)" % json.dumps(by))
    key, want = ("lastBottom", end_at) if end_at is not None else ("firstTop", start_at)
    assert wait_for(browser, "Math.abs((%s).%s - %s) < 1.5" % (SEL_BOXES, key, json.dumps(want)), 5.0), (s, by)
    select(browser, "SELSTART", "SELEND")
    return settled_rect(browser), browser.evaluate(SEL_BOXES)


def assert_out_of_the_menu_strips(b, s):
    for lo, hi in ((s["lastBottom"], s["lastBottom"] + ZONE), (s["firstTop"] - ZONE, s["firstTop"])):
        assert not (b["top"] < hi and b["bottom"] > lo), ("the chip's touch area is inside a menu strip", b, s, (lo, hi))


def test_on_a_phone_the_chip_is_out_of_the_menu_strips_for_a_two_line_selection_mid_screen(served, browser, monkeypatch):
    b, s = chip_after_select(browser, served, monkeypatch, end_at=380)
    assert b["cls"] == "quote-chip" and s["lines"] >= 2, (b, s)
    assert b["bottom"] <= b["vh"] - BAR_H and b["top"] >= s["paneTop"], (b, s)
    assert_out_of_the_menu_strips(b, s)


def test_on_a_phone_the_chip_is_out_of_the_menu_strips_for_a_selection_near_the_bottom(served, browser, monkeypatch):
    # the end line sits just above the bottom band (or the chat's bottom, where the tab bar and the composer make that higher): no spot below it exists, so the chip goes above the start's strip
    b, s = chip_after_select(browser, served, monkeypatch, above_floor=10)
    assert b["cls"] == "quote-chip", (b, s)
    assert b["bottom"] <= b["vh"] - BAR_H and b["top"] >= s["paneTop"], (b, s)
    assert_out_of_the_menu_strips(b, s)


def test_on_a_phone_the_chip_is_out_of_the_menu_strips_for_a_selection_near_the_top(served, browser, monkeypatch):
    # the start line sits at the top of the chat: the strip above it is cut by the top, the chip goes below the end's strip
    b, s = chip_after_select(browser, served, monkeypatch, start_at=90)
    assert b["cls"] == "quote-chip", (b, s)
    assert b["bottom"] <= b["vh"] - BAR_H and b["top"] >= s["paneTop"], (b, s)
    assert_out_of_the_menu_strips(b, s)


def test_on_a_phone_the_chip_still_shows_when_the_selection_fills_the_screen(served, browser, monkeypatch):
    monkeypatch.setitem(globals(), "REPLY", long_reply())
    open_reply(browser, served, monkeypatch, PHONE, touch=True)
    select_element(browser, ".msg.assistant .md")
    assert wait_for(browser, f"!!document.querySelector({json.dumps(BTN)})", 5.0)
    b = browser.evaluate(RECT)
    assert b["cls"] == "quote-chip" and b["bottom"] <= b["vh"] - BAR_H and 0 <= b["top"], b
