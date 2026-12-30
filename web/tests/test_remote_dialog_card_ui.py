"""The question card of a session on another machine, in headless Chromium (app.js, dialogcard.js): the machine's
stream carries no "dialog" topic, so the card that shows after the page opened comes by the timed read, stays, and its
press goes to that machine. The other machine is a stub of fetch and EventSource in the page; all values are invented.
Never run where there is no Chromium (conftest.py: `served`, `browser`); GitHub CI runs it."""

from __future__ import annotations

import json
import time

import pytest

from conftest import advanced_on
from helpers_board_items_ui import wait_for
from helpers_question_card_ui import choice

HOST = "box-b"
CARD = ".q-card"
STUB = """
(() => {
  window.__reads = 0; window.__posts = []; window.__bodies = []; window.__refuse = false;
  const real = window.fetch;
  const head = { headers: { "Content-Type": "application/json" } };
  const json = (o) => Promise.resolve(new Response(JSON.stringify(o), head));
  window.fetch = async (url, opts) => {
    const u = String(url);
    if (u.includes("host=HOST")) {
      if (!u.includes("/dialog")) return json({ ok: true });
      if (opts && opts.method === "POST") {
        window.__posts.push(u); window.__bodies.push(JSON.parse(opts.body));
        const no = () => Promise.resolve(new Response('{"ok":false,"changed":true}', { ...head, status: 409 }));
        const reply = () => (window.__refuse ? no() : json({ ok: true, sent: [] }));
        return window.__hold ? new Promise((done) => { window.__release = () => done(reply()); }) : reply();
      }
      const now = window.__card === undefined ? CARD_DOC : window.__card;
      return json({ card: ++window.__reads > 1 ? now : null });   // the question opens after the first read
    }
    const r = await real(url, opts);
    const overview = u.startsWith("api/overview");
    if (u !== "api/sessions" && !overview) return r;
    const d = await r.json();
    const rows = overview ? d.sessions : d.scopes[0].groups[0].sessions;
    rows.push({ ...rows[0], host: "HOST", status: "waiting" });
    return json(d);
  };
  window.EventSource = class {
    static OPEN = 1; static CLOSED = 2; readyState = 1;
    addEventListener() {}
    close() {}
  };
})();
""".replace("HOST", HOST)


def stub(card: dict) -> str:
    return STUB.replace("CARD_DOC", json.dumps(card))


def typed_card() -> dict:
    card = choice(3)
    card["options"][2] = {"n": 3, "label": "Type something.", "description": "", "checked": False}
    return {**card, "free": 3}


@pytest.mark.parametrize("width", [1280, 390])
def test_a_question_of_another_machine_s_session_appears_stays_and_is_answered_there(served, browser, width):
    advanced_on(served)
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": stub(choice(3))})
    browser.width = width
    browser.open(f"{served['url']}/s/{served['name']}%40{HOST}")
    browser.wait_ready()
    shown = f"!!document.querySelector('{CARD}')"
    assert wait_for(browser, shown, 20.0)
    time.sleep(5.0)   # two timed reads more
    assert browser.evaluate(shown) and browser.evaluate("window.__reads") > 2
    browser.evaluate(f"document.querySelector('{CARD} button.q-opt').click(); ''")
    assert wait_for(browser, "window.__posts.length === 1", 10.0)
    [post] = browser.evaluate("window.__posts")
    assert post.startswith("api/s/") and post.endswith(f"/dialog?host={HOST}"), post


def type_words(browser, words: str) -> None:
    """The owner's own input into the composer."""
    browser.evaluate("document.querySelector('#input').focus(); ''")
    browser.send("Input.insertText", {"text": words})


def empty_composer(browser) -> None:
    for k, vk, modifiers in (("a", 65, 2), ("Backspace", 8, 0)):
        event = {"key": k, "code": "KeyA" if k == "a" else k, "windowsVirtualKeyCode": vk, "modifiers": modifiers}
        browser.send("Input.dispatchKeyEvent", {"type": "rawKeyDown", **event})
        browser.send("Input.dispatchKeyEvent", {"type": "keyUp", **event})


def open_typed_card(served, browser) -> None:
    advanced_on(served)
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": stub(typed_card())})
    browser.open(f"{served['url']}/s/{served['name']}%40{HOST}")
    browser.wait_ready()
    assert wait_for(browser, f"!!document.querySelector('{CARD}')", 20.0)


READY = f"!!document.querySelector('{CARD} button.q-opt:not([disabled])')"


def test_the_composer_answers_through_the_card_s_post_with_the_same_words(served, browser):
    open_typed_card(served, browser)
    mark = typed_card()["text"]
    browser.evaluate("window.__refuse = true; ''")
    type_words(browser, "teal, please")
    browser.evaluate("send(); ''")
    assert wait_for(browser, "window.__bodies.length === 1", 10.0)
    time.sleep(1.0)
    assert browser.evaluate("getText()") == "teal, please"   # refused: the words stay
    browser.evaluate("window.__refuse = false; ''")
    for n, words in enumerate(("", "1", "esc"), start=2):
        assert wait_for(browser, READY, 10.0)
        if words:
            type_words(browser, words)
        browser.evaluate("send(); ''")
        assert wait_for(browser, f"window.__bodies.length === {n} && getText() === ''", 10.0)
    assert browser.evaluate("window.__bodies") == [
        {"expect": mark, "text": "teal, please"}, {"expect": mark, "text": "teal, please"},
        {"expect": mark, "key": "1"}, {"expect": mark, "key": "esc"}]
    assert all(u.endswith(f"/dialog?host={HOST}") for u in browser.evaluate("window.__posts"))


@pytest.mark.parametrize("words", ["teal, please", "1"], ids=["words", "digit"])
def test_words_begun_under_one_question_never_answer_another(served, browser, words):
    open_typed_card(served, browser)
    type_words(browser, words)
    other = {**typed_card(), "text": "Another\n1. Option 1", "title": "Another question"}
    said = "document.querySelector('#send-status').textContent === tl('app.st.cardMoved')"
    for now, shown in ((other, f"(document.querySelector('{CARD}')?.textContent || '').includes('Another question')"),
                       (None, f"!document.querySelector('{CARD}')")):
        browser.evaluate(f"window.__card = {json.dumps(now)}; setStatus(''); ''")
        assert wait_for(browser, shown, 20.0)
        browser.evaluate("send(); ''")
        assert wait_for(browser, said, 10.0)
        time.sleep(1.0)
        assert browser.evaluate("window.__bodies") == [] and browser.evaluate("getText()") == words
    browser.evaluate(f"window.__card = {json.dumps(other)}; ''")
    assert wait_for(browser, READY, 20.0)
    empty_composer(browser)   # an emptied box starts over, under the question shown now
    assert browser.evaluate("getText()") == ""
    type_words(browser, words)
    browser.evaluate("send(); ''")
    assert wait_for(browser, "window.__bodies.length === 1", 10.0)
    assert browser.evaluate("window.__bodies[0].expect") == other["text"]


@pytest.mark.parametrize("more", [" and more", ""], ids=["typed-on", "as-sent"])
def test_a_reply_after_the_session_was_left_clears_only_the_words_it_sent(served, browser, more):
    open_typed_card(served, browser)
    type_words(browser, "teal")
    browser.evaluate("window.__hold = true; send(); ''")
    assert wait_for(browser, "window.__bodies.length === 1", 10.0)
    if more:
        type_words(browser, more)
    key = json.dumps(f"salaweb.draft.{served['name']}@{HOST}")
    browser.evaluate(f"selectSession({json.dumps(served['name'])}); ''")
    assert browser.evaluate(f"localStorage.getItem({key})") == "teal" + more
    browser.evaluate("window.__release(); ''")
    time.sleep(1.0)
    assert browser.evaluate(f"localStorage.getItem({key})") == ("teal" + more if more else None)
