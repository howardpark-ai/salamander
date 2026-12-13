"""The rows of the "In progress" panel that come from board items, put beside the rows computed from the chat's transcript (stripsource.py).

`merge(computed, links, items, replies)` is a pure function. `computed` are the shaped rows of stripsource (newest first) and `links` the hand-off message ids of
each, as (ids, only) in the same order; `items` are the items requestitems.parse gives (the ones a hand-off message filed on the board, which only a request of the
owner's files: reports, fyi and questions file none); `replies` is stripproject.reply_status (what the chat has drawn of the replies to its hand-offs).

An item is a row, whoever holds it:

  open   a "working" row: text (the item's subject), `mover` (who holds it), `progress` (its newest step line, left out when there is none), `sent` (when it was
         asked), `at` (when its progress was written, else when it was asked) and `item` {id, url}, the link of its title (and `ref`, the id again, for an item of another board, so the page reads it there)
  done   (inside the server's window) a "closed" row, the finished row the panel already draws: `progress` is the outcome, `at` when it was done. A done item whose
         reply the chat has drawn has no row: an answered message has none (the same rule as for a line of the transcript, stripsource.py)

A line that only sent hand-off messages and was answered (`replied`: the chat drew a reply to it while the work goes on) stands for work the board does not show
when no item of its messages is open: a message that filed no item (one that names an open item, a report) never ends by its own reply, and an item that closed is
no longer open in the feed. Such a line is dropped STALE_AFTER after he sent it, so it does not stay the whole day the transcript's aging allows. A line not answered
yet, one that holds other work too, a younger one, and one with an open item behind any of its messages stay.

One message, one row. A line of the transcript and an item are for the same message when the item's `message_id` is one of the ids the line's work sent. When the
line's work is only such messages, the item's row stands in for the line (it says more: who holds it, how far it is). When the line also holds other work (an
agent, a Bash) the line stays, and the item is not drawn beside it. A line with no message id, or an item with none, is never taken for the other.

The rows are newest first (by the message's time), at most ROWS_MAX, a live row before a finished one (stripsource.cap's rule).
"""

from __future__ import annotations

import time

from . import itemref as IR
from . import stripproject as SP
from .stripsource import ROWS_MAX

WORKING, CLOSED = SP.WORKING, SP.CLOSED
STALE_AFTER = 3 * 3600.0       # an answered line with no open item behind it is dropped this long after he sent it (the page's own "late" bound)


def _row(it: dict) -> dict:
    done = it["state"] == "done"
    sent = it.get("asked_at")
    at = it.get("done_at") if done else (it.get("progress_at") or sent)
    note = it.get("outcome") if done else it.get("progress")
    return {"text": it["title"], "state": CLOSED if done else WORKING, "why": "", **({"at": int(at)} if at else {}), **({"sent": int(sent)} if sent else {}),
            **({"mover": it["mover"]} if it.get("mover") else {}), **({"progress": note} if note else {}),
            "item": {"id": it["id"], "url": it.get("url", ""), **IR.other_board_ref(it["id"])}}


def merge(computed: list[dict], links: list, items: list[dict], replies: dict, now: float | None = None) -> list[dict]:
    """The panel's rows from the computed ones and the items (the module text), newest first and capped."""
    have = {it["message_id"] for it in items if it.get("message_id")}
    opened = {it["message_id"] for it in items if it.get("message_id") and it["state"] != "done"}
    now = time.time() if now is None else now
    kept: list[dict] = []
    shadowed: set[str] = set()      # the message ids of a line that stays: its item is not drawn beside it
    for i, row in enumerate(computed):
        ids, only = links[i] if i < len(links) else ((), False)
        hit = have.intersection(ids)
        if hit and only and have.issuperset(ids):
            continue                # every message of the line has an item: the items' rows stand in for it
        if only and ids and row.get("replied") and row.get("sent") and now - row["sent"] > STALE_AFTER and not opened.intersection(ids):
            continue                # answered, nothing open behind it, and old: the work it was shown for is over
        shadowed |= hit
        kept.append(row)
    rows = list(kept)
    drawn: set[str] = set()         # the message ids of the item rows so far: one message filed on two boards is one row
    for it in items:
        mid = it.get("message_id")
        if mid and (mid in shadowed or mid in drawn):
            continue
        if it["state"] == "done" and (replies.get(mid) or {}).get("drawn"):
            continue                # answered: the chat has drawn the reply to it
        rows.append(_row(it))
        if mid:
            drawn.add(mid)
    rows.sort(key=lambda r: -(r.get("sent") or 0))
    if len(rows) <= ROWS_MAX:
        return rows
    live = [r for r in rows if r["state"] != CLOSED][:ROWS_MAX]
    closed = iter(r for r in rows if r["state"] == CLOSED)
    keep = {id(r) for r in live} | {id(r) for r, _ in zip(closed, range(ROWS_MAX - len(live)))}
    return [r for r in rows if id(r) in keep]
