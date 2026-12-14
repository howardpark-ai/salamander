"""The rows of the "In progress" panel, from ONE pure function: `compute(lines, links, items)` returns the list the page draws, and the page's header number
is the length of that list (`count`, sent beside it), so the header and the rows can never disagree.

A row is work that is still open, or a reply that is written and waits to be drawn. Nothing that is finished is a row, and no clock hides one: a message that
was answered, a board item that is done, a reply that is drawn, leave the list the moment the facts say so. `lines` are the shaped rows stripsource computes from
the transcript (stripproject's life, the answered ones already left out), `links` the hand-off message ids of each as (ids, only) in the same order, `items`
the board items requestitems.parse gives (the ones a hand-off message filed on the board, which only a request of the owner's files: reports, fyi and
questions file none), or None when the board was not read (then the list is the lines alone).

An item that is not done and not parked is a "working" row. A parked item is one the board lists as waiting (on news only the person relays, an until date) or as
the owner's move (its `phase` is "waiting" or "your-move", requestitems.py): its mover has nothing left to do, so it is no row, nor is it work that keeps an answered line.
A session that took a request as a board item of its own (a create with a mover) is a line whose message id is `create:board#n`, and the item the reader follows for
it (requestitems.py `watch`) carries the same key: the item's row stands in for the line while the item is worked, and the line goes when it is done or parked. A line of
a create whose item is not read yet stays. The item row is: text (the item's subject), `mover` (who holds it), `progress` (its newest step line, left out when there is none),
`sent` (when it was asked), `at` (when its progress was written, else when it was asked) and `item` {id, url} (and `ref`, for an item of another board). A
done item is no row. It is still read, for one thing: it tells that a message of the transcript has its item, so that line does not stand for work that is over.

One message, one row. A line of the transcript and an item are for the same message when the item's `message_id` is one of the ids the line's work sent. When the
line's work is only such messages, the item's row stands in for the line (it says more: who holds it, how far it is), and when every one of them has an item
that is done the line is gone with them. When the line also holds other work (an agent, a Bash) the line stays, and the item is not drawn beside it. A line with
no message id, or an item with none, is never taken for the other.

A line that only sent hand-off messages and was answered (`replied`: the chat drew a reply to it while the work goes on) stands for work the board does not show
when no item of its messages is open: a message that filed no item (a report) never ends by its own reply, and an item that closed is no longer open. Such a
line is no row. A line not answered yet, one that holds other work too, and one with an open item behind any of its messages stay.

The cap is one sort and one slice over the final list: newest first (by the message's time), at most ROWS_MAX. Every row is live, so no row outranks another.
"""

from __future__ import annotations

from . import itemref as IR
from . import stripproject as SP

PARKED = ("waiting", "your-move")     # the board's own lists an open item is in when it is not being worked: it waits on news or on a decision (requestitems.py `phase`)
ROWS_MAX = 8        # the panel shows at most this many rows, newest first (by his message's time)


def newest(rows: list, key=lambda r: r.get("sent") or 0) -> list:
    """`rows` newest first (a stable sort: rows of one time keep their order), at most ROWS_MAX."""
    return sorted(rows, key=lambda r: -key(r))[:ROWS_MAX]


def parked(it: dict) -> bool:
    """Whether an open item is not being worked: the board lists it as waiting, or as the owner's move (its `phase`; an item whose phase was not read is worked)."""
    return it.get("phase") in PARKED


def _row(it: dict, asked: float | None = None) -> dict:
    sent = it.get("asked_at") or asked
    at = it.get("progress_at") or sent
    note = it.get("progress")
    return {"text": it["title"], "state": SP.WORKING, "why": "", **({"at": int(at)} if at else {}), **({"sent": int(sent)} if sent else {}),
            **({"mover": it["mover"]} if it.get("mover") else {}), **({"progress": note} if note else {}),
            "item": {"id": it["id"], "url": it.get("url", ""), **IR.other_board_ref(it["id"])}}


def compute(lines: list[dict], links: list, items: list[dict] | None) -> list[dict]:
    """The panel's rows: the lines and the items put beside them (the module text), newest first and capped. The caller's `lines` are not changed."""
    if items is None:
        return newest(lines)
    have = {it["message_id"] for it in items if it.get("message_id")}
    opened = {it["message_id"] for it in items if it.get("message_id") and it["state"] != "done" and not parked(it)}
    kept: list[dict] = []
    asked: dict[str, float] = {}    # a message id (or create key) -> when the person sent the line that holds it: the time of an item row that has none of its own
    shadowed: set[str] = set()      # the message ids of a line that stays: its item is not drawn beside it
    for i, row in enumerate(lines):
        ids, only = links[i] if i < len(links) else ((), False)
        hit = have.intersection(ids)
        for k in ids:
            asked.setdefault(k, row.get("sent"))
        if hit and only and have.issuperset(ids):
            continue                # every message of the line has an item: the items' rows stand in for it (a done one is none)
        if only and ids and row.get("replied") and not opened.intersection(ids) and have.issuperset(k for k in ids if k.startswith("create:")):
            continue                # answered, nothing open behind it: the work it was shown for is over (a create whose item is not read yet is open: its item is not known)
        shadowed |= hit
        kept.append(row)
    drawn: set[str] = set()         # the message ids of the item rows so far: one message filed on two boards is one row
    for it in items:
        if it["state"] == "done" or parked(it) or it.get("quiet"):
            continue
        mid = it.get("message_id")
        if mid and (mid in shadowed or mid in drawn):
            continue
        kept.append(_row(it, asked.get(mid) if mid else None))
        if mid:
            drawn.add(mid)
    return newest(kept)
