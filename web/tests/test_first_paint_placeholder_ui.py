"""No "Pick a session on the left." on screen before app.js has decided what to draw.

The served #chat is empty. A phone's width on the Overview's address, or with no address at all, paints the body while the scripts at the end of the body are
still on their way, ahead of app.js and of the language files: any words served in #chat would show there, in English whatever the saved language. The test
holds one script's request unanswered (the composer bundle with no address; on the Overview's address that bundle and the other language's words come
after the first drawing, so the saved language's own words file) and reads the painted page, then lets it go and checks the page still comes up."""

from __future__ import annotations

import json
import time
import urllib.request

import pytest
from helpers_chat_boot_ui import WORDS
from helpers_chat_session_view_ui import PHONE

PICKS = [t["app.pickSession"] for t in WORDS.values()]

PAINTABLE = ("!!document.getElementById('drop-hint') && !!document.querySelector('#chat') && "
             "[...document.querySelectorAll('link[rel=stylesheet][href^=\\'static/\\']')].every((l) => !!l.sheet)")


@pytest.mark.parametrize("lang", ["en", "ko"])
@pytest.mark.parametrize("path", ["overview", ""], ids=["overview", "root"])
def test_no_placeholder_shows_while_a_script_has_not_arrived(served, browser, path, lang):
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"lang": lang}).encode(), method="PUT",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        assert r.status == 200
    browser.width, browser.height = PHONE
    held = f"i18n-{lang}.js" if path == "overview" else "vendor/cm6-composer.min.js"
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": f"*static/{held}*"}]})   # held: nothing answers it
    browser.open(f"{served['url']}/{path}")
    try:
        end = time.time() + 30
        while not browser.evaluate(PAINTABLE):
            assert time.time() < end, "the page had no body and styles to paint while the script was held"
            time.sleep(0.1)
        assert browser.evaluate("document.readyState") == "loading", "the script was not held"
        assert browser.evaluate("document.querySelector('#chat').textContent.trim()") == ""
        shown = browser.evaluate("document.body.innerText")
        assert not any(p in shown for p in PICKS), shown
    finally:
        browser.send("Fetch.disable")   # lets the held request go on
    browser.wait_ready()
