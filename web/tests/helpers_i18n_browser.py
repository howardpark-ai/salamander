"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import time

from conftest import CHAT_READY, NAME


def wait_until(browser, expr: str, timeout_ms: int = 8000):
    return browser.evaluate(f"""new Promise((res) => {{ const t0 = Date.now(); (function poll() {{
      let v = false; try {{ v = ({expr}); }} catch (e) {{}}
      if (v || Date.now() - t0 > {timeout_ms}) res(!!v); else setTimeout(poll, 50);
    }})(); }})""")


def settle(browser, url: str, timeout_s: float = 20.0) -> None:
    """Wait until the navigation to `url` has committed and its document has parsed. Page.navigate returns before the new document is
    attached, so an evaluate straight after browser.open can run in the old (blank) document, or raise because that document went away."""
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        try:
            if browser.evaluate(f"location.href.startsWith({json.dumps(url)}) && !!document.documentElement && document.readyState !== 'loading'"):
                return
        except RuntimeError:
            pass   # the old document went away under the call: ask the new one
        time.sleep(0.05)
    raise AssertionError(f"the page at {url} did not load in {timeout_s} s")


def open_page(served, browser, frag: str = "") -> None:
    browser.open(f"{served['url']}/#s={NAME}{frag}")
    settle(browser, served["url"])
    browser.wait_ready(CHAT_READY)
    # the language is applied by the page's scripts; its control is wired once app.js has run
    assert wait_until(browser, "typeof SalaI18n !== 'undefined' && document.querySelector('.side-lang [data-lang]')")


def choose(browser, lang: str) -> None:
    browser.evaluate(f"document.querySelector('.side-lang [data-lang={lang}]').click()")
    assert wait_until(browser, f"document.documentElement.lang === '{lang}'")
