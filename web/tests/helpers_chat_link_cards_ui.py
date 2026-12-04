"""Helpers that other web test files import, moved here from the test file that first defined them."""


ART = "https://claude.ai/artifact/AbC123_x-9"

ART_LONG = "https://claude.ai/artifact/" + "a" * 80

PLAIN = "https://example.com/some/page"


def reply_text() -> str:
    return (f"Both pages are up: [the pricing page](/mockup/3) and [the plan]({ART}), and the bare {ART_LONG}.\n\n"
            f"Not a card: {PLAIN}, and [a docs page](https://docs.example.test/guide/start).")
