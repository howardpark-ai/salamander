"""Helpers that other web test files import, moved here from the test file that first defined them."""

import time

# The viewport override reaches the renderer a moment after its DevTools call returns: wait until the page is that wide.
SETTLED = "new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(() => ok(innerWidth))))"


def resize(browser, width: int, height: int, mobile: bool) -> None:
    browser.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": mobile})
    deadline = time.monotonic() + 10
    while browser.evaluate(SETTLED) != width:
        assert time.monotonic() < deadline, f"the {width}px viewport never took effect"
        time.sleep(0.05)
