"""Helpers that other web test files import, moved here from the test file that first defined them."""


READY = "document.querySelectorAll('#q-cards .lane-chip:not(.lane-chip-pending)').length === 7"


def theme(browser, scheme: str) -> None:
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": scheme}]})
