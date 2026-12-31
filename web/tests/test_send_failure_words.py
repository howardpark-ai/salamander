"""A send that fails says why in plain words on the page, even when the server gave no reason.

The server's refusals carry a `why` code in the JSON body and the bubble words it; its English is never shown.
A reply with no reason (an empty 409, a proxy's page in a 502) used to show the HTTP status text alone, or nothing,
and a request that never got an answer showed the browser's "Failed to fetch". These run in a headless Chromium
(conftest.py: `served`, `browser`) and are skipped without one.
"""

from __future__ import annotations

import pytest

from helpers_board_items_ui import wait_for
from test_composer_editable import enter, open_composer, typed

# JS: the answer of the send endpoint, by mode; every other request goes through
STUB = """(() => { const real = window.fetch;
  window.fetch = (u, o) => {
    if (!(o && o.method === "POST" && /\\/send$|^api\\/outbox\\//.test(String(u)))) return real(u, o);
    const m = %s;
    if (m.reject) return Promise.reject(new TypeError("Failed to fetch"));
    const headers = m.json ? { "Content-Type": "application/json" } : {};
    return Promise.resolve(new Response(m.body, { status: m.status, statusText: m.statusText || "", headers })); };
  return true; })()"""
NOTE = """new Promise((res) => { const t0 = Date.now(); (function poll() {
  const n = document.querySelector("#chat .note.err");
  if (n || Date.now() - t0 > 10000) res(n ? n.textContent : null); else setTimeout(poll, 100); })(); })"""


@pytest.mark.parametrize("mode, words", [
    ('{status: 409, statusText: "Conflict", body: ""}',
     "Not sent: the server answered 409 Conflict and gave no reason. Press Retry."),
    ('{status: 502, body: "<html>Bad gateway</html>"}',
     "Not sent: the server answered 502 and gave no reason. Press Retry."),
    ('{status: 409, json: true, body: JSON.stringify({ ok: false, why: "noInput", '
     'error: "no input box in the pane (a window may be open; the Terminal tab shows it); nothing sent" })}',
     "Not sent: the session is not ready for input. A window may be open; check the Terminal tab, then press Retry."),
    ('{reject: true}', "Not sent: the connection to the server was lost before it answered. Press Retry."),
])
def test_a_failed_send_says_why(served, browser, mode, words):
    open_composer(browser, served)
    assert browser.evaluate(STUB % mode)
    typed(browser, "hello")
    enter(browser)
    assert browser.evaluate(NOTE) == words


def test_another_machine_s_length_refusal_is_worded_and_edit_gives_the_words_back(served, browser):
    open_composer(browser, served)
    assert browser.evaluate(STUB % '{status: 400, json: true, body: JSON.stringify({ ok: false, '
                                   'error: "the text is too long" })}')
    typed(browser, "hello")
    enter(browser)
    assert browser.evaluate(NOTE) == "Not sent: the message is too long for that machine. Press Edit and shorten it."
    browser.evaluate("[...document.querySelectorAll('#chat .note-actions button')]"
                     ".find((b) => b.textContent === 'Edit').click()")
    # Edit first asks the server whether it holds the message, so the words come back a moment after the click
    assert wait_for(browser, 'getText() === "hello"', 10.0), browser.evaluate("getText()")


def test_a_message_too_long_for_a_vm_session_stays_in_the_box(served, browser):
    open_composer(browser, served)
    # the open session as one of another machine, for the send alone
    got = browser.evaluate("""(() => { SalaHost.hostOf = () => "vm-a";
      setText("x".repeat(200001)); refreshSendButton(); send();
      return [getText().length, state.pending.length, document.querySelector("#send-status").textContent]; })()""")
    assert got == [200001, 0, "Not sent: the message is over 200,000 characters. It is still in the box; shorten it."]
