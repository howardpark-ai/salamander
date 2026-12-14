"""Lists typed in the composer show as lists in the owner's own message bubble, in a headless Chromium (static/userlists.js, userNodes in app.js, chatquote.js).

The cause: a user's bubble was text and links only (linkNodes, with chatquote's "> " blockquotes), so "- " and "1. " lines showed as typed, with the dash.
Now marked's lexer finds the lists (after mdPrep, as a reply's are found) and only they are drawn as `<ul>`/`<ol>`: the pieces between them are the typed
text, cut from the source, and so is each item's text. Nothing else of markdown applies in the bubble.

Held here: dash, star, numbered (a list starting at 3) and nested lists drawn as lists with the marker as typed in `data-mark`; plain multi-line text
and "[Image #N]" left as typed; text that only looks like markup (snake_case_word, 2*3*4, "# not a heading", backticks, bold, a link) and the same inside an
item left as typed; `<b>` and `<script>` shown literally, in the text and in an item; the text around a list and the blank line between kept; the sent
bubble (pending) and the one from the transcript the same HTML; the message's copy button gives the raw text, and a selection copied from the bubble gives
the typed text with its "- " and "1. " back (what is selected only: a selection that starts inside an item has no marker for it); a bubble with a quote keeps
the browser's own copy; the look at 390 and 1280 px (inside the bubble, no sideways scroll, no space between the list and the lines around it). Runs
in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All text is invented."""

from __future__ import annotations

import json

import pytest

from conftest import NAME, transcript_file, transcript_line
from send_stub import spy_send
from helpers_board_items_ui import wait_for
from test_chat_quote_ui import send_text
from helpers_chat_session_view_ui import open_page

PHONE, DESKTOP = (390, 844), (1280, 800)
SPY = spy_send()

DASH = "Shopping:\n- milk\n- eggs"
STAR = "* red\n* blue"
NUM = "1. one\n2. two\n3. three"
NUM3 = "3. three\n4. four"
NESTED = "- a\n  - b\n  - c\n- d"
MIXED = "Intro line\n\n1. first\n   - inner\n2. second\n\nOutro line\nlast"
PLAIN = "line one\nline two\n\nline four [Image #1] and [Image #2]"
LOOKS = "snake_case_word and 2*3*4\n# not a heading\n`code` **bold** _under_ <i>x</i>"
HTML = "<b>bold?</b>\n- <script>alert(1)</script> item"
HTML_PLAIN = "<b>bold?</b>\n<script>alert(1)</script> &amp; <i>x</i>"

BUBBLE = "[...document.querySelectorAll('.msg.user .bubble')].pop()"
HTML_OF = "(() => { const b = %s; return b ? b.innerHTML : null; })()" % BUBBLE
TEXT_OF = "(() => { const b = %s; return b ? b.textContent : null; })()" % BUBBLE


def transcript(text: str | None) -> str:
    out = transcript_line("assistant", [{"type": "text", "text": "ready"}], "u-1", model="claude-opus-5-5")
    if text is not None:
        out += transcript_line("user", [{"type": "text", "text": text}], "u-2", human=True)
    return out


def open_chat(browser, served, monkeypatch, size, text: str | None = None) -> None:
    transcript_file(served).write_text(transcript(text))
    open_page(browser, served, monkeypatch, size)
    assert wait_for(browser, "!!document.querySelector('.msg.assistant .md')", 10.0)
    browser.evaluate(SPY)


def reloaded(browser, served, monkeypatch, text: str, size=DESKTOP) -> str:
    open_chat(browser, served, monkeypatch, size, text)
    assert wait_for(browser, "!!document.querySelector('.msg.user .bubble')", 10.0)
    return browser.evaluate(HTML_OF)


def sent(browser, served, monkeypatch, text: str, size=DESKTOP) -> str:
    open_chat(browser, served, monkeypatch, size)
    send_text(browser, text)
    assert wait_for(browser, "!!document.querySelector('.msg.user.pending .bubble')", 10.0)
    return browser.evaluate(HTML_OF)


def ul(*items: str, mark: str = "-") -> str:
    # an item keeps the line break that ends its line (a block's last break shows as nothing); the last item of a list has none
    return '<ul class="user-list">' + "".join(f'<li data-mark="{mark}">{i}{"" if n == len(items) - 1 else chr(10)}</li>' for n, i in enumerate(items)) + "</ul>"


# ── lists are drawn ──────────────────────────────────────────────────────────
@pytest.mark.parametrize("text,want", [
    pytest.param(DASH, "Shopping:\n" + ul("milk", "eggs"), id="dash"),
    pytest.param(STAR, ul("red", "blue", mark="*"), id="star"),
    pytest.param(NUM, '<ol class="user-list"><li data-mark="1.">one\n</li><li data-mark="2.">two\n</li><li data-mark="3.">three</li></ol>', id="numbered"),
    pytest.param(NUM3, '<ol class="user-list" start="3"><li data-mark="3.">three\n</li><li data-mark="4.">four</li></ol>', id="numbered-from-3"),
    pytest.param(NESTED, '<ul class="user-list"><li data-mark="-">a\n<ul class="user-list"><li data-mark="-">b\n</li><li data-mark="-">c\n</li></ul></li>'
                 '<li data-mark="-">d</li></ul>', id="nested"),
    # the typed text exactly: the blank line before the list is there, and so is the one break after it
    pytest.param(MIXED, 'Intro line\n\n<ol class="user-list"><li data-mark="1.">first\n<ul class="user-list"><li data-mark="-">inner\n</li></ul></li>'
                 '<li data-mark="2.">second\n</li></ol>\nOutro line\nlast', id="text-around"),
])
def test_a_typed_list_is_a_list_in_the_bubble(served, browser, monkeypatch, text, want):
    assert reloaded(browser, served, monkeypatch, text) == want


# a sub-item typed with two spaces under "1. " is nested, in the transcript's bubble and in the pending one (userlists.js nestShifts)
TWO_SPACE = "1. alpha\n  1. one\n  2. two\n2. beta\n  1. three\n\nafter the list"
NESTED_SHAPE = """(() => [...%s.querySelectorAll(':scope > ol > li')].map((li) => [...li.querySelectorAll(':scope > ol > li')].length))()""" % BUBBLE


def test_a_two_space_sub_item_is_nested_in_the_transcript_bubble_and_the_pending_one(served, browser, monkeypatch):
    reloaded(browser, served, monkeypatch, TWO_SPACE)
    assert browser.evaluate(NESTED_SHAPE) == [2, 1]
    assert browser.evaluate("%s.querySelectorAll('ol ol').length" % BUBBLE) == 2
    sent(browser, served, monkeypatch, TWO_SPACE)
    assert browser.evaluate(NESTED_SHAPE) == [2, 1]


# ── nothing else changes ─────────────────────────────────────────────────────
@pytest.mark.parametrize("text", [PLAIN, LOOKS, HTML_PLAIN], ids=["plain", "markup-looking", "html"])
def test_what_is_not_a_list_stays_as_typed(served, browser, monkeypatch, text):
    reloaded(browser, served, monkeypatch, text)
    assert browser.evaluate(TEXT_OF) == text                     # every character, the line breaks and the markers of "[Image #N]" included
    assert browser.evaluate("%s.querySelector('strong, em, code, h1, h2, h3, b, script, p, br') === null" % BUBBLE)


def test_plain_text_is_exactly_what_it_was_before(served, browser, monkeypatch):
    # no list: the bubble holds the one text node (a link, when there is one, an <a>), as it always did
    assert reloaded(browser, served, monkeypatch, PLAIN) == PLAIN
    assert reloaded(browser, served, monkeypatch, "see https://example.com/y now").count('<a ') == 1


def test_text_that_looks_like_markup_inside_an_item_stays_as_typed(served, browser, monkeypatch):
    text = "- snake_case_word 2*3*4\n- **not bold** `not code`\n- # not a heading <b>x</b>"
    reloaded(browser, served, monkeypatch, text)
    assert browser.evaluate("[...%s.querySelectorAll('li')].map((l) => l.textContent)" % BUBBLE) == [
        "snake_case_word 2*3*4\n", "**not bold** `not code`\n", "# not a heading <b>x</b>"]
    assert browser.evaluate("%s.querySelector('strong, em, code, h1, b') === null" % BUBBLE)


def test_html_is_escaped_in_the_text_and_in_an_item(served, browser, monkeypatch):
    got = reloaded(browser, served, monkeypatch, HTML)
    assert "&lt;b&gt;bold?&lt;/b&gt;" in got and "&lt;script&gt;alert(1)&lt;/script&gt; item" in got and "<script" not in got
    assert browser.evaluate("%s.querySelectorAll('b, script').length" % BUBBLE) == 0


# ── the sent bubble and the one from the transcript ─────────────────────────
@pytest.mark.parametrize("text", [DASH, NUM3, NESTED, MIXED, PLAIN, LOOKS, HTML], ids=["dash", "numbered", "nested", "mixed", "plain", "looks", "html"])
def test_the_sent_bubble_and_the_reloaded_one_are_the_same(served, browser, monkeypatch, text):
    first = sent(browser, served, monkeypatch, text)
    assert reloaded(browser, served, monkeypatch, text) == first


# ── copy ─────────────────────────────────────────────────────────────────────
SELECT_ALL = "(() => { const b = %s, r = document.createRange(); r.selectNodeContents(b); const s = getSelection(); s.removeAllRanges(); s.addRange(r); })()" % BUBBLE
COPIED = """(() => { const e = new ClipboardEvent('copy', { clipboardData: new DataTransfer(), cancelable: true, bubbles: true });
  const run = document.dispatchEvent(e); return { text: e.clipboardData.getData('text/plain'), prevented: !run }; })()"""
BUTTON = """(async () => { window.__copied = null; copyText = async (t) => { window.__copied = t; return true; };
  [...document.querySelectorAll('.msg.user')].pop().querySelector('.copy-btn').click(); await new Promise((r) => setTimeout(r, 50)); return window.__copied; })()"""


@pytest.mark.parametrize("text", [DASH, STAR, NUM, NUM3, NESTED, MIXED], ids=["dash", "star", "numbered", "numbered-from-3", "nested", "mixed"])
def test_a_selection_copied_from_the_bubble_is_the_typed_text(served, browser, monkeypatch, text):
    reloaded(browser, served, monkeypatch, text)
    browser.evaluate(SELECT_ALL)
    got = browser.evaluate(COPIED)
    assert got["text"] == text and got["prevented"], got


def test_a_partial_selection_has_markers_only_for_the_items_it_starts_at(served, browser, monkeypatch):
    reloaded(browser, served, monkeypatch, "- milk\n- eggs\n- tea")
    browser.evaluate("""(() => { const lis = [...%s.querySelectorAll('li')], r = document.createRange();
      r.setStart(lis[0].firstChild, 2); r.setEnd(lis[1].firstChild, 3); const s = getSelection(); s.removeAllRanges(); s.addRange(r); })()""" % BUBBLE)
    assert browser.evaluate(COPIED)["text"] == "lk\n- egg"


@pytest.mark.parametrize("text", [DASH, NUM3, NESTED, MIXED, PLAIN, LOOKS, HTML], ids=["dash", "numbered", "nested", "mixed", "plain", "looks", "html"])
def test_the_copy_button_gives_the_raw_text(served, browser, monkeypatch, text):
    reloaded(browser, served, monkeypatch, text)
    assert browser.evaluate(BUTTON) == text
    first = sent(browser, served, monkeypatch, text)   # the pending bubble's button too
    assert first and browser.evaluate(BUTTON) == text


def test_a_bubble_with_a_quote_keeps_the_browsers_own_copy(served, browser, monkeypatch):
    reloaded(browser, served, monkeypatch, "- one\n- two")
    browser.evaluate(SELECT_ALL)
    assert browser.evaluate(COPIED)["prevented"] is True       # what the listener does without a quote ...
    reloaded(browser, served, monkeypatch, "> quoted\n- one\n- two")
    browser.evaluate(SELECT_ALL)
    assert browser.evaluate(COPIED)["prevented"] is False      # ... and does not with one


def test_guard_plain_text_selection_is_left_to_the_browser(served, browser, monkeypatch):
    # a guard, not a proof of the feature: it holds with the feature absent too, and fails if the listener ever takes a list-less bubble
    reloaded(browser, served, monkeypatch, PLAIN)
    browser.evaluate(SELECT_ALL)
    assert browser.evaluate(COPIED)["prevented"] is False


# ── the look ─────────────────────────────────────────────────────────────────
LOOK = """(() => { const b = %s, br = b.getBoundingClientRect(), cs = getComputedStyle(b), pad = parseFloat(cs.paddingLeft);
  const lists = [...b.querySelectorAll('ul, ol')].map((l) => { const r = l.getBoundingClientRect(), c = getComputedStyle(l);
    return { tag: l.localName, left: r.left, right: r.right, top: r.top, bottom: r.bottom, pad: parseFloat(c.paddingLeft), mt: c.marginTop, mb: c.marginBottom,
             style: c.listStyleType, pos: c.listStylePosition }; });
  const items = [...b.querySelectorAll('li')].map((l) => { const r = l.getBoundingClientRect(); return { left: r.left, right: r.right }; });
  return { left: br.left, right: br.right, pad, scroll: b.scrollWidth - b.clientWidth, vw: innerWidth, lists, items,
           line: parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.5 }; })()""" % BUBBLE
EVERYTHING = "Plan for today\nsecond plain line\n- dash one\n- dash two with a long tail " + "word " * 12 + "\n  - nested one\n    - nested deeper\n1. step one\n2. step two\n\nclosing line"


@pytest.mark.parametrize("size", [pytest.param(PHONE, id="phone-390"), pytest.param(DESKTOP, id="desktop")])
def test_lists_sit_inside_the_bubble_with_no_extra_space(served, browser, monkeypatch, size):
    reloaded(browser, served, monkeypatch, EVERYTHING, size)
    g = browser.evaluate(LOOK)
    assert g["scroll"] <= 0 and g["right"] <= g["vw"], g                           # no sideways overflow, the bubble inside the page
    assert len(g["lists"]) == 4 and len(g["items"]) == 6, g
    for lst in g["lists"]:
        assert lst["left"] >= g["left"] + g["pad"] - 0.5 and lst["right"] <= g["right"] + 0.5, g    # inside the bubble's own padding
        assert lst["mt"] == "0px" and lst["mb"] == "0px" and lst["pos"] == "outside" and lst["style"] != "none", lst   # a marker, no gap of its own
        assert lst["pad"] >= 20, lst                                               # room for the bullet or the number, inside the bubble
    for item in g["items"]:
        assert item["right"] <= g["right"] + 0.5, g
    top, nested = g["lists"][0], g["lists"][1]
    assert nested["left"] > top["left"], g                                         # a nested list is indented under its item
    # the list follows the line above with the line's own spacing, not a paragraph's
    lines = browser.evaluate("""(() => { const l = %s.querySelector('ul'), prev = document.createRange(); prev.selectNodeContents(l.previousSibling);
      return [prev.getBoundingClientRect().bottom, l.getBoundingClientRect().top]; })()""" % BUBBLE)
    assert 0 <= lines[1] - lines[0] <= 4, lines   # the half-leading of a line, not a paragraph's 8px or more


# ── the gaps around a list are the gaps the same text has with plain text there ─────────────────────────────────────
def gap(browser, a: str, b: str) -> float:
    """Pixels from the bottom of the characters a to the top of the characters b (each "[node, from, to]" in the last bubble)."""
    return browser.evaluate("""(() => { const bub = %s, rc = (n, s, e) => { const r = document.createRange(); r.setStart(n, s); r.setEnd(n, e); return r.getBoundingClientRect(); };
      const A = %s, B = %s; return rc(...B).top - rc(...A).bottom; })()""" % (BUBBLE, a, b))


LI = "bub.querySelectorAll('li')"
# typed text with a list, where its two lines are; the same lines as plain text, where they are
GAPS = [
    pytest.param("before\n\n- a", "[bub.firstChild, 0, 6]", f"[{LI}[0].firstChild, 0, 1]", "before\n\nplain", (0, 6), (8, 13), True, id="blank-line-before"),
    pytest.param("before\n- a", "[bub.firstChild, 0, 6]", f"[{LI}[0].firstChild, 0, 1]", "before\nplain", (0, 6), (7, 12), False, id="no-blank-line-before"),
    pytest.param("- a\n\nafter", f"[{LI}[0].firstChild, 0, 1]", "[bub.lastChild, 1, 6]", "a\n\nafter", (0, 1), (3, 8), True, id="blank-line-after"),
    pytest.param("- a\n\n- b", f"[{LI}[0].firstChild, 0, 1]", f"[{LI}[1].firstChild, 0, 1]", "a\n\nb", (0, 1), (3, 4), True, id="blank-line-between-items"),
    pytest.param("- a\n- b", f"[{LI}[0].firstChild, 0, 1]", f"[{LI}[1].firstChild, 0, 1]", "a\nb", (0, 1), (2, 3), False, id="no-blank-line-between-items"),
]


@pytest.mark.parametrize("text,a,b,plain,pa,pb,blank", GAPS)
def test_the_gap_around_a_list_is_the_gap_plain_text_has(served, browser, monkeypatch, text, a, b, plain, pa, pb, blank):
    reloaded(browser, served, monkeypatch, text)
    listed = gap(browser, a, b)
    reloaded(browser, served, monkeypatch, plain)
    ref = gap(browser, f"[bub.firstChild, {pa[0]}, {pa[1]}]", f"[bub.firstChild, {pb[0]}, {pb[1]}]")
    assert abs(listed - ref) <= 1, (listed, ref)             # the same gap, to the pixel
    assert (ref > 15) is blank, (ref, blank)      # a typed blank line is a whole line of gap; without one only the half-leading of the next line (5px)
