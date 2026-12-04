"""Helpers that other web test files import, moved here from the test file that first defined them."""



def away(browser) -> None:
    browser.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": 1270, "y": 790})   # over the page, off the sidebar
