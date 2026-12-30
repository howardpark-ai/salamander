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
  window.__reads = 0; window.__posts = [];
  const real = window.fetch;
  const head = { headers: { "Content-Type": "application/json" } };
  const json = (o) => Promise.resolve(new Response(JSON.stringify(o), head));
  window.fetch = async (url, opts) => {
    const u = String(url);
    if (u.includes("host=HOST")) {
      if (!u.includes("/dialog")) return json({ ok: true });
      if (opts && opts.method === "POST") { window.__posts.push(u); return json({ ok: true, sent: [] }); }
      return json({ card: ++window.__reads > 1 ? CARD_DOC : null });   // the question opens after the first read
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
""".replace("HOST", HOST).replace("CARD_DOC", json.dumps(choice(3)))


@pytest.mark.parametrize("width", [1280, 390])
def test_a_question_of_another_machine_s_session_appears_stays_and_is_answered_there(served, browser, width):
    advanced_on(served)
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB})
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
