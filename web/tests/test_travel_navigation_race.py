"""The Back/Forward helper (helpers_back_button.travel) on a traversal that replaces the document before DevTools answers the call that started it.

DevTools answers such a call `Inspected target navigated or closed` although the traversal happened. No browser is needed: a stand-in
for the page answers the DevTools calls the helper makes, and loses the reply to `history.go` the way a loaded runner does.

What a wrong answer costs: a test that fails by chance at the Back that leaves sala (a merge-queue run lost to a lost reply); a helper that
retries `history.go` and so walks twice; a helper that takes the error for a success and passes when no traversal happened.
"""

from __future__ import annotations

import pytest

import helpers_back_button as HB
from conftest import CDP

LOST = RuntimeError("Runtime.evaluate: {'code': -32000, 'message': 'Inspected target navigated or closed'}")


class Page(CDP):
    """The page as DevTools shows it: a tab with the sentinel, then sala, and the position in it."""

    def __init__(self, move: bool, reply_lost: bool = True, error: RuntimeError | None = None):
        self.parent = None
        self.session = "s"
        self.index = 1
        self.go_calls = 0
        self.move, self.reply_lost, self.error = move, reply_lost, error

    def call(self, method, params=None, session=None):
        if method == "Page.getNavigationHistory":
            return {"currentIndex": self.index, "entries": [{"url": "http://x" + HB.SENTINEL}, {"url": "http://x/overview"}]}
        assert method == "Runtime.evaluate", method
        expr = params["expression"]
        if expr.startswith("history.go("):
            self.go_calls += 1
            if self.move:
                self.index += int(expr[len("history.go("):expr.index(")")])
            if self.error is not None:
                raise self.error
            if self.reply_lost:
                raise LOST
            return {"result": {"value": ""}}
        if expr == HB.PAGE:
            return {"result": {"value": {"sala": False, "href": "http://x" + HB.SENTINEL, "hash": "", "len": 2}}}
        return {"result": {"value": True}}   # `true`, the settled check, the animation frames


def test_a_back_whose_reply_was_lost_to_the_navigation_still_returns_the_page_it_left_for():
    p = Page(move=True)
    assert HB.back(p)["left"]
    assert p.go_calls == 1, "history.go must not be run again: that would walk a second entry"


def test_a_back_that_did_not_move_still_fails_when_the_reply_was_lost():
    p = Page(move=False)
    with pytest.raises(AssertionError, match="did not move"):
        HB.back(p)
    assert p.go_calls == 1


def test_another_error_from_the_traversal_surfaces_as_it_is():
    p = Page(move=True, error=RuntimeError("Runtime.evaluate: {'code': -32000, 'message': 'Cannot find context'}"))
    with pytest.raises(RuntimeError, match="Cannot find context"):
        HB.back(p)
