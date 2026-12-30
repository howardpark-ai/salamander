"""A send that fails says why in plain words on the page, even when the server gave no reason.

The server's refusals carry a `why` code in the JSON body and the bubble words it; its English is never shown.
A reply with no reason (an empty 409, a proxy's page in a 502) used to show the HTTP status text alone, or nothing,
and a request that never got an answer showed the browser's "Failed to fetch". These run in a headless Chromium
(conftest.py: `served`, `browser`) and are skipped without one.
"""

from __future__ import annotations

import pytest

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
