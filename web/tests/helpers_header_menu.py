"""Helpers that other web test files import, moved here from the test file that first defined them."""


FRONT = {"name": "demo", "role": "front", "lane": "subscription-1", "status": "idle"}


def key(browser, k: str, code: str, vk: int, text: str | None = None) -> None:
    ev = {"key": k, "code": code, "windowsVirtualKeyCode": vk}
    browser.send("Input.dispatchKeyEvent", {"type": "keyDown", **ev, **({"text": text} if text else {})})
    browser.send("Input.dispatchKeyEvent", {"type": "keyUp", **ev})
