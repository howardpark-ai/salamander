"""The first paint does not wait for the vendor libraries (marked, DOMPurify, the composer's CodeMirror bundle).

They are large and nothing draws from them until app.js runs, so index.html names them at the end of the body, before the scripts that use them. In the head
they stopped the parser before the body, so nothing could be painted until the last of them had arrived. The test holds each one's request unanswered and
waits for what a paint needs, the body's markup and the app's stylesheets; then it lets the file go and checks that the page still comes up whole, the
composer made by the bundle included. The page is the one at the app's root: on the Overview and Jobs pages these files come after the first drawing
altogether (test_first_load_ui.py). It does not wait for the browser's own paint entry: headless Chromium does not report one reliably on a busy machine."""

from __future__ import annotations

import time

import pytest

PAINTABLE = ("!!document.getElementById('drop-hint') && "
             "[...document.querySelectorAll('link[rel=stylesheet][href^=\\'static/\\']')].every((l) => !!l.sheet) && "
             "document.querySelectorAll('link[rel=stylesheet][href^=\\'static/\\']').length > 0")
UP = "typeof marked === 'object' && typeof DOMPurify === 'function' && !!document.querySelector('#composer-editor [contenteditable]')"


@pytest.mark.parametrize("vendor", ["marked.min.js", "purify.min.js", "cm6-composer.min.js"])
def test_the_page_can_paint_while_a_vendor_library_has_not_arrived(served, browser, vendor):
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": "*static/vendor/" + vendor + "*"}]})   # held: nothing answers it
    browser.open(served["url"] + "/")
    try:
        end = time.time() + 30
        while not browser.evaluate(PAINTABLE):
            assert time.time() < end, f"the page had no body and styles to paint while {vendor} was held"
            time.sleep(0.1)
        assert browser.evaluate("document.readyState") == "loading", "the file was not held"
    finally:
        browser.send("Fetch.disable")   # lets the held request go on
    browser.wait_ready(UP)
