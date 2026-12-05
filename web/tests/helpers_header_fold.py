"""Helpers that other web test files import, moved here from the test file that first defined them."""


def inside(inner: dict, outer: dict, tol: float = 0.5) -> bool:
    return (inner["l"] >= outer["l"] - tol and inner["r"] <= outer["r"] + tol
            and inner["t"] >= outer["t"] - tol and inner["b"] <= outer["b"] + tol)


def set_width(browser, w: int) -> dict:
    browser.send("Emulation.setDeviceMetricsOverride", {"width": w, "height": 844, "deviceScaleFactor": 1, "mobile": w <= 760})
    browser.evaluate("new Promise((r) => setTimeout(r, 100))")  # the page lays out at the new size (a timer: a frame callback can wait long on a fresh window)
    return {"width": browser.evaluate("innerWidth")}
