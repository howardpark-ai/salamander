"""In a real page: a server restart shows no "Reload" strip, a change to the page shows it, and a change to the style sheets alone is
swapped in place, with no strip and no reload.

The app serves a copy of static/ (`static_copy`), so a test can change the files the way a release does and then run the page's own
version check (the one that runs every 60 s): the page asks api/page-version and compares the answer with what it
loaded.

- a "restart": every file touched (a new modification time, the same bytes) and the check run: no strip, nothing reloaded (a marker
  on the window survives), and the versions the page holds are the ones it had;
- a page change: one more line in app.js: the strip comes up (the page is visible and its composer holds text, so it does not
  reload by itself) and its Reload button is the same one as before;
- a style-only change: a rule added to style.css: the page swaps the sheet link in place, the new rule is in force within moments,
  there is still one link per sheet, no strip, the marker and the composer's text are as they were;
- the title suffix, the zone and the Shell names changed on the server are on the page after the same check, with no reload;
- another version from api/config or a stream (the sessions' machine) shows no strip; after a reload that still does
  not have the drawing server's version the strip says so, with no button, and nothing reloads by itself.

Runs in a headless Chromium when one is installed, else skipped (conftest.py: `served`, `browser`).
"""

from __future__ import annotations

import os
import shutil
import time

import pytest

from conftest import CHAT_READY, NAME
from sala_web import app as A

SLOW_S = 4
STRIP = "(() => { const b = document.getElementById('update-banner'); return !!b && !b.hidden && b.offsetHeight > 0; })()"
CHECK = "checkVersion().then(() => ({ strip: %s, styles: upd.styles, loaded: LOADED_STYLES, marker: window.__marker === 1 }))" % STRIP


@pytest.fixture
def static_copy(tmp_path, monkeypatch):
    """The app serves this copy of static/, which a test changes the way a release does (it must come before `served`)."""
    dst = tmp_path / "static"
    shutil.copytree(A.STATIC, dst)
    monkeypatch.setattr(A, "STATIC", dst)
    return dst


def touch_all(root) -> None:
    now = time.time() + 100   # a later time on every file: a checkout that wrote the same bytes again
    for p in root.rglob("*"):
        if p.is_file():
            os.utime(p, (now, now))


def wait_for(browser, condition: str, timeout_ms: int = 15000):
    return browser.evaluate("new Promise((res) => { const t0 = Date.now(); (function poll() {"
                            f"  const v = ({condition});"
                            f"  if (v || Date.now() - t0 > {timeout_ms}) return res(v);"
                            "  setTimeout(poll, 100); })(); })")


def open_chat(served, browser):
    browser.open(f"{served['url']}/#s={NAME}")
    browser.wait_ready(CHAT_READY)
    browser.evaluate("window.__marker = 1; ''")


def test_a_restart_that_changes_no_page_file_shows_no_strip(static_copy, served, browser):
    open_chat(served, browser)
    before = browser.evaluate("({ v: LOADED_VERSION, s: LOADED_STYLES })")
    assert before["v"] and before["s"]
    touch_all(static_copy)
    got = browser.evaluate(CHECK)
    assert got == {"strip": False, "styles": before["s"], "loaded": before["s"], "marker": True}, got
    assert browser.evaluate("upd.available") is False


def test_a_change_to_the_page_shows_the_strip(static_copy, served, browser):
    open_chat(served, browser)
    browser.evaluate("document.querySelector('#input').focus(); ''")
    browser.send("Input.insertText", {"text": "typed, not sent"})   # a composer with text never reloads by itself
    app_js = static_copy / "app.js"
    app_js.write_text(app_js.read_text() + "\n// a release changed the page\n")
    got = browser.evaluate(CHECK)
    assert got["strip"] is True and got["marker"] is True, got
    assert browser.evaluate("upd.available") is True
    assert browser.evaluate("document.getElementById('reload-btn').textContent.trim()") == "Reload"


def test_a_style_only_change_is_applied_in_place(static_copy, served, browser):
    open_chat(served, browser)
    browser.evaluate("document.querySelector('#input').focus(); ''")
    browser.send("Input.insertText", {"text": "draft kept"})
    links = browser.evaluate("[...document.querySelectorAll('link[rel=stylesheet][href^=\"static/\"]')].map((l) => l.getAttribute('href').split('?')[0])")
    assert links and "static/style.css" in links
    style = static_copy / "style.css"
    style.write_text(style.read_text() + "\n:root { --page-version-probe: 12px; }\n")
    got = browser.evaluate(CHECK)
    assert got["strip"] is False and got["marker"] is True and got["styles"] != got["loaded"], got
    # the new rule is in force once the new sheets have loaded, and the old ones are gone: one link per sheet
    assert wait_for(browser, "getComputedStyle(document.documentElement).getPropertyValue('--page-version-probe').trim() === '12px'")
    assert wait_for(browser, "document.querySelectorAll('link[rel=stylesheet][href^=\"static/\"]').length === %d" % len(links))
    now = browser.evaluate("[...document.querySelectorAll('link[rel=stylesheet][href^=\"static/\"]')].map((l) => l.getAttribute('href'))")
    assert [h.split("?")[0] for h in now] == links and all(h.endswith("?v=" + got["styles"]) for h in now), now
    # nothing was reloaded or lost
    assert browser.evaluate("window.__marker") == 1
    assert browser.evaluate("performance.getEntriesByType('navigation')[0].type") != "reload"
    assert browser.evaluate("getText()") == "draft kept"
    assert browser.evaluate("upd.available") is False
    # a second check with nothing new swaps nothing
    again = browser.evaluate(CHECK)
    assert again["strip"] is False and again["styles"] == got["styles"]


HREFS = "[...document.querySelectorAll('link[rel=stylesheet][href^=\"static/\"]')].map((l) => l.getAttribute('href').split('?v=')[1])"


@pytest.fixture
def slow_first_version(monkeypatch):
    """The server's first read of `sala --version` takes seconds, so the answer that pays for it comes in after later ones."""
    read = A.SalaVersion._attempt
    monkeypatch.setattr(A.SalaVersion, "_attempt", lambda self: (time.sleep(SLOW_S), read(self))[1])


def test_an_answer_that_comes_in_late_does_not_bring_the_old_styles_back(slow_first_version, static_copy, served, browser):
    open_chat(served, browser)   # the page's first api/config, or its stream's, is still being answered
    style = static_copy / "style.css"
    style.write_text(style.read_text() + "\n:root { --page-version-probe: 12px; }\n")
    got = browser.evaluate(CHECK)
    assert got["styles"] != got["loaded"], got
    time.sleep(SLOW_S + 2)   # the late answer is in
    assert browser.evaluate("upd.styles") == got["styles"]
    assert set(browser.evaluate(HREFS)) == {got["styles"]}


def test_an_old_style_version_from_a_stream_does_not_bring_the_old_styles_back(static_copy, served, browser):
    open_chat(served, browser)
    style = static_copy / "style.css"
    style.write_text(style.read_text() + "\n:root { --page-version-probe: 12px; }\n")
    got = browser.evaluate(CHECK)
    assert wait_for(browser, "getComputedStyle(document.documentElement).getPropertyValue('--page-version-probe').trim() === '12px'")
    browser.evaluate("state.es.dispatchEvent(new MessageEvent('version', { data: JSON.stringify({ version: LOADED_VERSION, styles: LOADED_STYLES }) })); ''")
    time.sleep(1)
    assert browser.evaluate("upd.styles") == got["styles"]
    assert set(browser.evaluate(HREFS)) == {got["styles"]}


# every EventSource the page opens is kept, so a test can put a message on the live one as the server would; the server's own config
# message is noted, as one that lands after the test's would take its place
KEEP_STREAMS = """window.__streams = []; window.EventSource = class extends EventSource {
  constructor(...a) { super(...a); window.__streams.push(this); this.addEventListener('changed', (e) => { if (JSON.parse(e.data).topic === 'config') window.__told = 1; }); } };"""


def test_a_stream_config_answer_whose_check_fails_is_asked_about_again(static_copy, served, browser):
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": KEEP_STREAMS})
    open_chat(served, browser)
    assert wait_for(browser, "window.__told")
    style = static_copy / "style.css"
    style.write_text(style.read_text() + "\n:root { --page-version-probe: 12px; }\n")
    newer = browser.evaluate("fetch('api/config', { cache: 'no-store' }).then((r) => r.json()).then((c) => { window.__doc = c; return c.styles; })")
    assert newer != browser.evaluate("LOADED_STYLES")
    # the next read of the versions fails, once; then the stream brings the config with the newer style version
    browser.evaluate("window.__failed = 0; const real = window.fetch; "
                     "window.fetch = (url, o) => (url === 'api/page-version' && !window.__failed++ "
                     "? Promise.reject(new TypeError('no answer')) : real(url, o)); "
                     "window.__streams.find((s) => s.url.includes('api/stream') && s.readyState === 1)"
                     ".dispatchEvent(new MessageEvent('changed', { data: JSON.stringify({ topic: 'config', doc: window.__doc }) })); ''")
    assert wait_for(browser, "window.__failed > 0")
    assert wait_for(browser, "getComputedStyle(document.documentElement).getPropertyValue('--page-version-probe').trim() === '12px'"), browser.evaluate("upd.styles")
    assert wait_for(browser, f"{HREFS}.every((v) => v === upd.styles)")   # each old sheet goes once its copy has loaded
    assert browser.evaluate("upd.styles") == newer and set(browser.evaluate(HREFS)) == {newer}


def test_the_suffix_the_zone_and_the_shell_names_follow_the_server_without_a_reload(static_copy, served, browser, monkeypatch):
    open_chat(served, browser)
    assert browser.evaluate("document.querySelector('.brand').textContent") == "salamander"
    monkeypatch.setenv("SALA_BRAND_SUFFIX", "second fleet")
    monkeypatch.setenv("SALA_TZ", "Europe/Berlin")
    monkeypatch.setattr(A, "SHELL_SESSION", "other-shell")
    got = browser.evaluate("checkVersion().then(() => ({ brand: document.querySelector('.brand').textContent, zone: zone.name, "
                           "shell: state.shellSession, chip: document.getElementById('shell-chip').textContent, marker: window.__marker === 1 }))")
    assert got["brand"] == "salamander : second fleet" and got["zone"] == "Europe/Berlin", got
    assert got["shell"] == "other-shell" and got["chip"].endswith("other-shell") and got["marker"] is True, got


# the named reads answer with another version: api/config is the sessions' machine's, api/page-version the drawing server's
def other_version(*paths: str) -> str:
    return ("const real = window.fetch; window.fetch = async (url, o) => { const r = await real(url, o); "
            f"if (!{list(paths)!r}.includes(url)) return r; "
            "return new Response(JSON.stringify({ ...await r.json(), version: 'ffffffffffff' }), "
            "{ headers: { 'Content-Type': 'application/json' } }); };")


def test_another_version_from_the_sessions_machine_shows_no_strip(static_copy, served, browser):
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": other_version("api/config")})
    open_chat(served, browser)
    got = browser.evaluate(CHECK)
    assert got["strip"] is False and got["marker"] is True, got
    # the sessions' machine says it on the stream too: the page asks the server that drew it, which holds what is loaded
    browser.evaluate("state.es.dispatchEvent(new MessageEvent('version', "
                     "{ data: JSON.stringify({ version: 'ffffffffffff', styles: LOADED_STYLES }) })); ''")
    time.sleep(1)
    assert browser.evaluate(STRIP) is False
    assert browser.evaluate("upd.available") is False


def test_a_reload_that_still_mismatches_stops_asking_and_says_so(static_copy, served, browser):
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": other_version("api/config", "api/page-version")})
    open_chat(served, browser)
    browser.evaluate("document.querySelector('#input').focus(); ''")
    browser.send("Input.insertText", {"text": "typed, not sent"})   # a composer with text never reloads by itself
    assert browser.evaluate(CHECK)["strip"] is True
    assert browser.evaluate("document.getElementById('reload-btn').hidden") is False
    browser.evaluate_navigating("document.getElementById('reload-btn').click()")
    assert wait_for_new_document(browser)
    assert browser.evaluate(CHECK)["strip"] is True
    words = browser.evaluate("document.querySelector('#update-banner span').textContent")
    assert words == "This page is still the old version after a reload."
    assert browser.evaluate("document.getElementById('reload-btn').offsetHeight") == 0
    # nothing reloads by itself either, however safe it would be
    browser.evaluate("window.__marker = 1; sessionStorage.removeItem('salaweb.autoReloadAt'); "
                     "safeToAutoReload = () => true; maybeAutoReload(); ''")
    time.sleep(1)
    assert browser.evaluate("window.__marker") == 1


def wait_for_new_document(browser, seconds: float = 30) -> bool:
    """True once the reloaded page is ready: the marker of the old document is gone."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if browser.evaluate(f"window.__marker === undefined && ({CHAT_READY})"):
                return True
        except Exception:   # the old document went away under the call
            pass
        time.sleep(0.2)
    return False
