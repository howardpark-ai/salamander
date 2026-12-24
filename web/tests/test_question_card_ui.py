"""The card a waiting question is drawn as, in a headless Chromium (the server's reading of the screen is test_question_card.py).

The rules held here, on the v3 page (the card is drawn in the box `#v3-choice`, after the box's name line; the box is the first child of `#chat-pane`, above the thread, which MEASURE checks; test_v3_choice_ui.py holds the box):
  - while the session's status is "waiting" and api/s/<pid>/dialog says a card, the pane has a card: the question's words, a button for each option
    (a question of one answer) or a checkbox row for each (a question of several) with one Send and a hint that names it (both say Next, in the page's
    language, when the pane's button is Next), and a Cancel; the options are not a numbered list;
  - one tap on a button sends that option's number with the words of the question; ticking boxes and tapping Send sends the picks, in order; Cancel sends esc;
  - when the pane shows no question the card is gone;
  - a session whose status is "busy" is asked at the idle pace: when its pane shows a dialog it gets the card, when the pane shows none its box stays hidden;
  - every tap target is at least 44 px tall;
  - NO SIDEWAYS SCROLL, at 1280, 390, 360 and 320 px, with long words, a long address and a long list of options: the page, the pane, the thread, the card and
    everything in it are never wider than the window, and nothing in the card scrolls by its own overflow.

What a wrong answer costs: a question the owner cannot answer from a phone, a card wider than the window, a stale card that answers the wrong question.
Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from sala_web import tmuxio as T
from test_v3_choice_ui import open_v3
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat, open_page
from helpers_question_card_ui import check, choice, MEASURE, multi, serve_card

CARD = "#v3-choice > .q-card"


def open_card(browser, served, monkeypatch, width, card) -> None:
    serve_card(browser, card)
    open_page(browser, served, monkeypatch, (width, 844 if width < 700 else 800), api_chat(waiting=[]), hash_="v3/chat", layer=True, ready=False)
    assert wait_for(browser, f"!!document.querySelector('{CARD}')", 20.0)


@pytest.mark.parametrize("served", [{"status": "waiting"}], indirect=True)
@pytest.mark.parametrize("width", [1280, 390, 360, 320])
@pytest.mark.parametrize("kind", ["choice", "multi"])
def test_no_sideways_scroll_with_long_words_and_many_options(served, browser, monkeypatch, width, kind):
    card = choice(12, long=True) if kind == "choice" else multi(12, long=True)
    open_card(browser, served, monkeypatch, width, card)
    m = browser.evaluate(MEASURE)
    check(m, f"{kind} at {width}")
    assert m["last"] and m["numbered"] == 0
    assert (m["buttons"], m["boxes"]) == ((12, 0) if kind == "choice" else (0, 12))


# test_v3_choice_ui taps the first option and reads the number, the words and the card gone; it does not read the buttons' words or tap another one.
@pytest.mark.parametrize("served", [{"status": "waiting"}], indirect=True)
def test_a_tap_on_an_option_sends_its_number_with_the_words_of_the_question(served, browser, monkeypatch):
    card = choice(3)
    open_card(browser, served, monkeypatch, 390, card)
    assert browser.evaluate(f"[...document.querySelectorAll('{CARD} button.q-opt')].map((b) => b.textContent.trim())") == \
        ["Option 1About 1", "Option 2About 2", "Option 3About 3"]
    browser.evaluate(f"document.querySelectorAll('{CARD} button.q-opt')[1].click(); ''")
    assert wait_for(browser, "window.__posts.length === 1", 10.0)
    assert browser.evaluate("window.__posts[0]") == {"expect": card["text"], "key": "2"}
    assert wait_for(browser, f"!document.querySelector('{CARD}')", 10.0)     # the pane shows no question now


# test_v3_choice_ui counts the boxes and the one Send; it does not tick or send.
@pytest.mark.parametrize("served", [{"status": "waiting"}], indirect=True)
def test_boxes_and_one_send_answer_a_question_of_several(served, browser, monkeypatch):
    card = multi(4)
    open_card(browser, served, monkeypatch, 390, card)
    browser.evaluate(f"(() => {{ const b = document.querySelectorAll('{CARD} input[type=checkbox]'); b[2].click(); b[0].click(); b[3].click(); b[3].click(); }})(); ''")
    assert browser.evaluate(f"[...document.querySelectorAll('{CARD} input')].map((b) => b.checked)") == [True, False, True, False]
    assert browser.evaluate("window.__posts.length") == 0     # nothing is sent by ticking
    browser.evaluate(f"document.querySelector('{CARD} .q-send').click(); ''")
    assert wait_for(browser, "window.__posts.length === 1", 10.0)
    assert browser.evaluate("window.__posts[0]") == {"expect": card["text"], "picks": [1, 3]}


@pytest.mark.parametrize("served", [{"status": "waiting"}], indirect=True)
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_the_send_button_and_its_hint_of_a_question_that_is_not_the_last_say_next_in_the_pages_language(served, browser, monkeypatch, lang):
    open_card(browser, served, monkeypatch, 390, {**multi(3), "button": "Submit"})
    browser.evaluate(f"SalaI18n.setLang('{lang}'); ''")
    for button, key, hint in (("Next", "app.st.cardNext", "app.st.cardMultiNext"), ("Submit", "app.st.cardSend", "app.st.cardMulti")):
        # other words each time, so the card is drawn again in the chosen language
        browser.evaluate(f"window.__card = {json.dumps({**multi(3), 'button': button, 'text': 'Pick ' + button})}; window.SalaQuestionCard.poll(); ''")
        assert wait_for(browser, f"(document.querySelector('{CARD} .q-send') || {{}}).textContent === SalaI18n.t('{key}')", 10.0)
        shown, want, named = browser.evaluate(f"[document.querySelector('{CARD} .q-hint').textContent, SalaI18n.t('{hint}'), SalaI18n.t('{key}')]")
        other = browser.evaluate(f"SalaI18n.t('{'app.st.cardSend' if button == 'Next' else 'app.st.cardNext'}')")
        assert shown == want and named in shown and other not in shown, (button, shown)
    words = browser.evaluate("[SalaI18n.t('app.st.cardNext'), SalaI18n.t('app.st.cardSend'), SalaI18n.lang]")
    assert words[2] == lang and words[0] != words[1] and (words[0] == "Next") == (lang == "en")


@pytest.mark.parametrize("served", [{"status": "waiting"}], indirect=True)
def test_cancel_sends_esc(served, browser, monkeypatch):
    card = choice(2)
    open_card(browser, served, monkeypatch, 390, card)
    browser.evaluate(f"document.querySelector('{CARD} .q-esc').click(); ''")
    assert wait_for(browser, "window.__posts.length === 1", 10.0)
    assert browser.evaluate("window.__posts[0]") == {"expect": card["text"], "key": "esc"}


# test_v3_choice_ui only opens with no question; here a card that is there goes when the pane shows no question.
@pytest.mark.parametrize("served", [{"status": "waiting"}], indirect=True)
def test_the_card_goes_when_the_pane_shows_no_question(served, browser, monkeypatch):
    open_card(browser, served, monkeypatch, 390, choice(2))
    browser.evaluate("window.__card = null; window.SalaQuestionCard.poll(); ''")
    assert wait_for(browser, f"!document.querySelector('{CARD}')", 10.0)


# A session whose status is "busy" is asked at the idle pace (dialogcard.js's modeOf): a dialog that opens under a busy row (a subagent's permission
# prompt) gets its card, and a busy session whose pane shows none keeps its box hidden.
@pytest.mark.parametrize("served", [{"status": "busy"}], indirect=True)
def test_a_session_that_is_busy_gets_the_card_of_its_dialog(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, (390, 844), choice(2))
    assert wait_for(browser, "document.querySelectorAll('#v3-choice > .q-card').length === 1", 20.0)
    assert browser.evaluate("window.__gets.length") >= 1


@pytest.mark.parametrize("served", [{"status": "busy"}], indirect=True)
def test_a_session_that_is_busy_with_no_dialog_has_no_card(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, (390, 844), None)
    assert wait_for(browser, "document.getElementById('v3-choice') !== null", 20.0)
    assert wait_for(browser, "window.__gets.length >= 1", 20.0)
    assert browser.evaluate("document.querySelectorAll('#v3-choice > .q-card').length") == 0
    assert browser.evaluate("document.getElementById('v3-choice').hidden")


# The stream sends a changed card once, so the page keeps the newest one it was sent, also the one that comes while an answer is on its way: a later change of
# the session's status redraws from that copy. These tests keep the server's stream as it is and stand in for the pane it reads; only the answer is stubbed.
PANE = (Path(__file__).parent / "fixtures" / "capture-dialog.txt").read_text()
NEXT_PANE = PANE.replace("Allow this read outside", "Go on with this read outside")
EMPTY = (Path(__file__).parent / "fixtures" / "capture-empty.txt").read_text()
HOLD_POST = """(() => { /* stream answers stand */ const real = window.fetch.bind(window);
  window.fetch = (u, o) => (/^api\\/s\\/\\d+\\/dialog$/.test(String(u)) && o && o.method === 'POST'
    ? new Promise((done) => { window.__release = () => done(new Response('{"ok":true}', { headers: { 'Content-Type': 'application/json' } })); })
    : real(u, o)); })()"""
WATCH = """(() => { const sync = SalaQuestionCard.sync; SalaQuestionCard.sync = (s) => { sync(s); window.__status = s && s.status; };
  SalaLive.on('dialog', (d) => { window.__brought = d; }); })(); ''"""
SHOWN = "[...document.querySelectorAll('.q-card')].map((n) => [n.textContent.includes('Go on') ? 'next' : 'first', [...n.querySelectorAll('button')].some((b) => !b.disabled)])"


def open_on_pane(browser, served, monkeypatch) -> dict:
    """The session's page with the card of PANE, drawn from the real stream; `pane["screen"]` is what the server reads."""
    pane = {"screen": NEXT_PANE}

    async def pane_pid(*_a):
        return os.getpid()

    async def capture(*_a):
        return pane["screen"]

    monkeypatch.delenv("SALA_LOGIN_CARD", raising=False)
    monkeypatch.delenv("SALA_USAGE_CARD", raising=False)
    monkeypatch.setattr(T, "pane_pid", pane_pid)
    monkeypatch.setattr(T, "capture", capture)
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": HOLD_POST})
    browser.open(f"{served['url']}/s/{served['name']}")
    browser.wait_ready()
    assert wait_for(browser, "!!document.querySelector('.q-card') && !!window.SalaLive?.carries('dialog')", 20.0)
    browser.evaluate(WATCH)
    pane["screen"] = PANE   # a change the test sees arrive: the stream's first word is behind, so none lands in the middle of what follows
    assert wait_for(browser, "window.__brought?.card && JSON.stringify(" + SHOWN + ") === '[[\"first\",true]]'", 20.0)
    browser.evaluate("window.__brought = undefined; ''")
    return pane


def set_status(served, status: str) -> None:
    path = served["settings"].claude_dir / "sessions" / f"{os.getpid()}.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "status": status}))


@pytest.mark.parametrize("served", [{"status": "waiting"}], indirect=True)
def test_an_answered_card_does_not_come_back_on_a_status_change(served, browser, monkeypatch):
    pane = open_on_pane(browser, served, monkeypatch)
    browser.evaluate("document.querySelector('.q-card button.q-opt').click(); ''")
    pane["screen"] = EMPTY
    assert wait_for(browser, "window.__brought?.card === null", 20.0)   # the stream's word comes while the answer is on its way
    browser.evaluate("window.__release(); ''")
    assert wait_for(browser, "!document.querySelector('.q-card')", 10.0)
    set_status(served, "busy")
    assert wait_for(browser, "window.__status === 'busy'", 20.0)
    assert browser.evaluate(SHOWN) == []


@pytest.mark.parametrize("served", [{"status": "waiting"}], indirect=True)
def test_a_status_change_draws_no_new_card_while_an_answer_is_on_its_way(served, browser, monkeypatch):
    pane = open_on_pane(browser, served, monkeypatch)
    browser.evaluate("document.querySelector('.q-card button.q-opt').click(); ''")
    pane["screen"] = NEXT_PANE
    assert wait_for(browser, "window.__brought?.card?.text.includes('Go on')", 20.0)
    set_status(served, "busy")
    assert wait_for(browser, "window.__status === 'busy'", 20.0)
    assert browser.evaluate(SHOWN) == [["first", False]]   # a card drawn now would have buttons that send nothing
    browser.evaluate("window.__release(); ''")
    assert wait_for(browser, "JSON.stringify(" + SHOWN + ") === '[[\"next\",true]]'", 10.0)


@pytest.mark.parametrize("served", [{"status": "waiting"}], indirect=True)
def test_a_card_a_read_took_away_does_not_come_back_on_a_status_change(served, browser, monkeypatch):
    open_on_pane(browser, served, monkeypatch)
    # the read says the question is gone before the stream has (the server's pane, which the stream reads, still shows it)
    browser.evaluate("""(() => { const real = window.fetch.bind(window); window.fetch = (u, o) => (/\\/dialog$/.test(String(u))
      ? Promise.resolve(new Response('{"card":null}')) : real(u, o)); window.SalaQuestionCard.poll(); })(); ''""")
    assert wait_for(browser, "!document.querySelector('.q-card')", 10.0)
    set_status(served, "busy")
    assert wait_for(browser, "window.__status === 'busy'", 20.0)
    assert browser.evaluate(SHOWN) == []
