"""The page's text face comes from sala itself (static/fonts/pretendard/):
a browser draws with it, on a first visit and on a later one, and asks no other host for anything."""

from __future__ import annotations

from urllib.parse import urlsplit

import pytest

from helpers_board_items_ui import wait_for

HANGUL = "".join(map(chr, (0xC0AC, 0xB77C)))   # two syllables, so that a Korean subset is asked for too
LOADED = "[...document.fonts].filter((f) => f.family.replace(/\"/g, '') === '%s' && f.status === 'loaded').length"


def asked(browser) -> list[str]:
    browser.send("Browser.getVersion")   # reads what the browser has sent so far, events included
    urls = [e["params"]["request"]["url"] for e in browser.events if e.get("method") == "Network.requestWillBeSent"]
    return [u for u in urls if u.startswith("http")]


@pytest.mark.parametrize("visit", ["first", "later"])
def test_the_text_face_comes_from_the_pages_own_origin(served, browser, visit):
    browser.fallback_face()   # none of the test browser's own copy: what is drawn is what the server gave
    browser.send("Page.enable")
    browser.send("Network.enable")
    browser.send("Network.setCacheDisabled", {"cacheDisabled": True})
    if visit == "later":
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": "localStorage.setItem('sala.font', '1')"})
    browser.events.clear()
    browser.open(served["url"] + "/")
    browser.wait_ready()
    if visit == "first":   # the face is only warmed into the cache, under a family nothing is drawn in
        family = "sala warm"
        warmed = wait_for(browser, "localStorage.getItem('sala.font') === '1'", 20.0)
        assert warmed, ("the face was never fetched", asked(browser))
    else:
        family = "Pretendard Variable"
    browser.evaluate(f"document.fonts.load('14px \"{family}\"', 'a{HANGUL}').catch(() => null)")
    urls = asked(browser)
    own = urlsplit(served["url"]).netloc
    assert not [u for u in urls if urlsplit(u).netloc != own], "asked of another host"
    assert browser.evaluate(LOADED % family) >= 2, ("no Latin and Korean subset loaded", urls)
    faces = [u for u in urls if "/static/fonts/pretendard/" in u and ".woff2" in u]
    versioned = faces and all("?v=" in u for u in faces)
    assert versioned, ("each subset by its version, so it is kept without re-checking", faces)
