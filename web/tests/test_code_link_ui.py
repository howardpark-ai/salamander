"""Inline code in a reply: an http(s) address is a link, a value alone on its line gets a copy button.

Code inside a sentence, a table cell or a heading keeps its place, and no scheme but http(s) becomes a link.
Rendered from a fake transcript in a headless Chromium at a desktop and a phone width, light and dark (conftest.py:
`served`, `browser`), else skipped.
"""

from __future__ import annotations

import time

import pytest

from conftest import NAME, transcript_line, transcript_file

# the address points at the served page itself, so the tab a tap opens loads without an outside server
REPLY = (
    "Sign in here:\n\n"
    "`{url}/manifest.webmanifest?code=ab_cd`\n\n"
    "Your code is\n`WXYZ-1234`\n\n"
    "- `sala ls --all`\n"
    "- run `make` first, or open `{url}/manifest.webmanifest?in-sentence=1` in a tab\n\n"
    "| cell |\n|---|\n| `in-a-cell` |\n"
)
ALONE = ["{url}/manifest.webmanifest?code=ab_cd", "WXYZ-1234", "sala ls --all"]

HOSTILE = [
    "javascript:alert(1)",
    "JAVASCRIPT:alert(1)",
    "data:text/html,<script>window.pwned=1</script>",
    "vbscript:msgbox(1)",
    "file:///etc/passwd",
    "https://a.example/ <img src=x onerror=window.pwned=1>",
    "<img src=x onerror=window.pwned=1>",
]
QUOTED = 'https://a.example/"onmouseover="window.pwned=1'

WAIT = """
new Promise((res) => { const t0 = Date.now(); (function poll() {
  const n = document.querySelectorAll("#chat .md code").length;
  if (n >= CODES || Date.now() - t0 > 15000) document.fonts.ready.then(() => res(n)); else setTimeout(poll, 100);
})(); })
"""

DRAWN = r"""
(() => ({
  boxed: [...document.querySelectorAll("#chat .md .codebox")].map((b) => ({
    text: b.querySelector("pre").textContent, button: !!b.querySelector(".code-copy") })),
  inline: [...document.querySelectorAll("#chat .md code")].filter((c) => !c.closest("pre")).map((c) => c.textContent),
  links: [...document.querySelectorAll("#chat .md a[href]")]
    .map((a) => [a.getAttribute("href"), a.textContent, a.target, a.rel]),
  overflow: document.documentElement.scrollWidth - innerWidth,
}))()
"""

# the middle of an element's first line box, once still for a few frames (the chat pins itself to the bottom)
AT = r"""
new Promise((res) => {
  let prev = "", same = 0;
  (function frame() {
    const e = document.querySelectorAll(SELECTOR)[INDEX];
    if (!e) return requestAnimationFrame(frame);
    e.scrollIntoView({ block: "center" });
    const r = e.getClientRects()[0], at = [r.left + Math.min(r.width / 2, 40), r.top + r.height / 2];
    same = JSON.stringify(at) === prev ? same + 1 : 0;
    prev = JSON.stringify(at);
    if (same >= 10) res(at); else requestAnimationFrame(frame);
  })();
})
"""

# the n-th text handed to the clipboard, or null after 5 seconds
COPIED = """
new Promise((res) => { const t0 = Date.now(); (function poll() {
  if (window.__copied.length > INDEX || Date.now() - t0 > 5000) res(window.__copied[INDEX] || null);
  else setTimeout(poll, 20);
})(); })
"""

CATCH_COPY = r"""
(() => {
  window.__copied = [];
  const writeText = (t) => { window.__copied.push(t); return Promise.resolve(); };
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  document.execCommand = () => { window.__copied.push(document.activeElement.value); return true; };
})()
"""


def show(served, browser, reply, codes, width, height, mobile, scheme):
    transcript_file(served).write_text(
        transcript_line("user", [{"type": "text", "text": "the link please"}], "l-1")
        + transcript_line("assistant", [{"type": "text", "text": reply}], "l-2", model="claude-opus-5-5"))
    browser.open(f"{served['url']}/#s={NAME}")
    browser.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1,
                                                        "mobile": mobile})
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": scheme}]})
    assert browser.evaluate(WAIT.replace("CODES", str(codes))) == codes


def press(browser, selector, index, mobile):
    """A real tap (a phone) or click (a desktop) on the element."""
    x, y = browser.evaluate(AT.replace("SELECTOR", repr(selector)).replace("INDEX", str(index)))
    if mobile:
        browser.send("Emulation.setTouchEmulationEnabled", {"enabled": True})
        browser.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
        browser.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    else:
        for kind in ("mousePressed", "mouseReleased"):
            browser.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1})


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width,height,mobile", [(1280, 800, False), (390, 844, True)])
def test_address_is_a_link_and_a_value_on_its_own_line_copies(served, browser, width, height, mobile, scheme):
    url = served["url"]
    show(served, browser, REPLY.format(url=url), 6, width, height, mobile, scheme)
    got = browser.evaluate(DRAWN)
    alone = [v.format(url=url) for v in ALONE]
    linked = [f"{url}/manifest.webmanifest?code=ab_cd", f"{url}/manifest.webmanifest?in-sentence=1"]
    assert got["boxed"] == [{"text": v, "button": True} for v in alone], got
    assert got["inline"] == ["make", linked[1], "in-a-cell"], got
    assert got["links"] == [[u, u, "_blank", "noopener noreferrer"] for u in linked], got
    assert got["overflow"] <= 0, got

    browser.evaluate(CATCH_COPY)
    for i, value in enumerate(alone):
        press(browser, "#chat .md .code-copy", i, mobile)
        assert browser.evaluate(COPIED.replace("INDEX", str(i))) == value

    def pages():
        return [t["url"] for t in browser.call("Target.getTargets")["targetInfos"] if t["type"] == "page"]

    # the tap on the link opens its address in a new tab and leaves the chat where it is
    before = browser.evaluate("location.href")
    press(browser, "#chat .md a[href]", 0, mobile)
    deadline = time.monotonic() + 10
    while linked[0] not in pages() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert linked[0] in pages(), pages()
    assert browser.evaluate("location.href") == before


def test_no_other_scheme_becomes_a_link_and_the_value_stays_text(served, browser):
    reply = "".join(f"`{v}`\n\n" for v in HOSTILE) + f"`{QUOTED}`\n"
    show(served, browser, reply, len(HOSTILE) + 1, 1280, 800, False, "light")
    got = browser.evaluate(DRAWN)
    assert [b["text"] for b in got["boxed"]] == [*HOSTILE, QUOTED], got
    # the one http(s) value is a link whose address is its own text; a quote in it starts no attribute
    assert [(a[0], a[1]) for a in got["links"]] == [(QUOTED, QUOTED)], got
    injected = "#chat .md img, #chat .md script, #chat .md [onmouseover]"
    seen = browser.evaluate(f"[window.pwned === undefined, document.querySelectorAll({injected!r}).length]")
    assert seen == [True, 0]
