"""The stage of a board item a waiting row stands for, read from the fields panelrows.compute already receives for it (requestitems.parse and the per-item read):
`phase` (the board's own state word), `progress` (the work text the item last wrote) and `expected_by` (an estimate, epoch seconds, when the item data carries one).
No field is added to the data path. The answer is {"kind": "test" | "queue" | "live", "by": epoch (test only, only with an estimate)} or None (the row looks as before).

The work text is free words, so a stage is named only by a phrase that names it (English, and the owner's second language as \\u escapes: a source file keeps its
non-ASCII words escaped, as the i18n files do). The furthest stage wins: live and being checked, then the release queue, then in test. A phase of "verifying" is live and
being checked by itself."""

from __future__ import annotations

LIVE = ("live and", "is live", "now live", "released and", "verifying", "being checked", "\ubc18\uc601\ub428")
QUEUE = ("release queue", "merge queue", "in the queue", "\ubc18\uc601 \ub300\uae30")
TEST = ("in test", "under test", "being tested", "testing", "\uc2dc\ud5d8 \uc911", "\ud14c\uc2a4\ud2b8 \uc911")


def stage_of(it: dict) -> dict | None:
    """The stage of one item (see the module docstring), None when it has none."""
    text = " ".join(str(it.get("progress") or "").lower().split())
    if it.get("phase") == "verifying" or any(w in text for w in LIVE):
        return {"kind": "live"}
    if any(w in text for w in QUEUE):
        return {"kind": "queue"}
    if any(w in text for w in TEST):
        by = it.get("expected_by")
        ok = isinstance(by, (int, float)) and not isinstance(by, bool) and by > 0
        return {"kind": "test", **({"by": int(by)} if ok else {})}
    return None
