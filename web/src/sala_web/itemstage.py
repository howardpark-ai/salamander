"""The stage of a board item a waiting row stands for, read from the fields panelrows.compute already receives for it (requestitems.parse and the per-item read):
`phase` (the board's own state word), `progress` (the work text the item last wrote) and `expected_by` (an estimate, epoch seconds, when the item data carries one).
No field is added to the data path. The answer is {"kind": "test" | "queue" | "live", "by": epoch (test only, only with an estimate)} or None (the row looks as before).

The work text is free words, so a stage is named only by a phrase that names it (English, and the owner's second language as \\u escapes: a source file keeps its
non-ASCII words escaped, as the i18n files do). The furthest stage wins: live and being checked, then the release queue, then in test. A phase of "verifying" is live and
being checked by itself."""

from __future__ import annotations

import re

LIVE = ("live and", "is live", "now live", "released and", "verifying", "being checked", "\ubc18\uc601\ub428")
QUEUE = ("release queue", "merge queue", "in the queue", "\ubc18\uc601 \ub300\uae30")
TEST = ("in test", "under test", "being tested", "testing", "\uc2dc\ud5d8 \uc911", "\ud14c\uc2a4\ud2b8 \uc911")


def _words(phrases: tuple[str, ...]) -> re.Pattern:
    """The phrases as whole words: no letter or digit of a longer word touches either end ("contesting" is not "testing"; Korean words are matched as written)."""
    return re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(p) for p in phrases) + r")(?![a-z0-9])")


_LIVE, _QUEUE, _TEST = _words(LIVE), _words(QUEUE), _words(TEST)


def stage_of(it: dict) -> dict | None:
    """The stage of one item (see the module docstring), None when it has none."""
    text = " ".join(str(it.get("progress") or "").lower().split())
    if it.get("phase") == "verifying" or _LIVE.search(text):
        return {"kind": "live"}
    if _QUEUE.search(text):
        return {"kind": "queue"}
    if _TEST.search(text):
        by = it.get("expected_by")
        ok = isinstance(by, (int, float)) and not isinstance(by, bool) and by > 0
        return {"kind": "test", **({"by": int(by)} if ok else {})}
    return None
