"""The rows of the "In progress" panel, from ONE pure function: `compute(lines, links, items, opened)` returns the list the page draws, and the page's header number
is the length of that list (`count`, sent beside it), so the header and the rows can never disagree.

Which requests are rows is the request ledger's say (chatledger.py): an open ledger row is a row, a closed one is none. The ledger opens a row when sala first learns of a
request and closes it only on what sala sees first-hand (a reply drawn, a click on the row, the linked board item done, or a later request typed after a reply that was
never reported drawn; a drawn reply labelled pre-answer closes no row), so nothing here guesses from the shape of a message whether it is over, and no clock hides a row. The lines (stripsource, from the transcript) only
say how an open row looks: its state (working, a reply written, a reply held), the reply's first words, its time. `links` are the hand-off message ids of each line as (ids,
only) in the same order, `items` the board items requestitems.parse gives (the ones a hand-off message filed on the board, which only a request of the owner's files),
or None when the board was not read.

An open row linked to a board item (the ledger's `item`, set by chatledger.sync_items) whose line sent only hand-off messages (or that has no line) is drawn as the item's row
(it says more: who holds it, how far it is): one row for the request and its item, never two. The panel holds what he asked and has not yet received, so a row ends when the
answer reaches his screen, whatever state its item is in: the ledger closes the request row then, and the item (`answered`, the items of rows closed that way) is no row
of its own after it. The item's own life stays on the board. An item that is not done and not parked, that no row of the ledger (open, or closed by an answer drawn) stands
for, is a "working" row of its own (an item a session opened with nobody asking in the chat). A parked item is one the
board lists as waiting (on news only the person relays, an until date) or as the owner's move (its `phase` is "waiting" or "your-move", requestitems.py): its mover has
nothing left to do, so with no request row it is no row of its own. With a request row open it stays open in the ledger until the answer is drawn or the item ends, and is drawn only while the item is worked. A done item is no row. The item row is: text (the item's subject), `mover` (who holds it), `progress` (its newest step line, left out
when there is none), `sent` (when it was asked, else when the transcript line that made it was sent, else the ledger's time), `at` (its LAST PROGRESS: the newer of when its progress was written and the board's own last write; left out when neither is known, and then
only `sent` is there, which is the creation, no progress: the page words it "asked") and `item` {id, url} (and `ref`, for an item of another board).

Every row carries a time, `sent` or `at` (a request's row `sent`, when the message was sent; an item's row `at`, its last progress: the page says "last progress" on the
item's rows, so one is never read for the other). A row is drawn with no time only when there is none anywhere to be had.

The order is one sort over the final list: newest first (by the message's time). There is no cap: the header counts every open row and the panel scrolls. Every row is live, so no row outranks another.
"""

from __future__ import annotations

from . import itemref as IR
from . import itemstage as IS
from . import stripproject as SP

PARKED = ("waiting", "your-move")     # the board's own lists an open item is in when it is not being worked: it waits on news or on a decision (requestitems.py `phase`)


def shown_at(r: dict) -> float:
    """The time a row shows, which the sort goes by: an item's row its last progress `at`, else when it was asked; a request's row when it was sent."""
    return (r.get("at") if r.get("item") else None) or r.get("sent") or r.get("at") or 0


def newest(rows: list, key=shown_at) -> list:
    """`rows` newest first (a stable sort: rows of one time keep their order), all of them."""
    return sorted(rows, key=lambda r: -key(r))


def parked(it: dict) -> bool:
    """Whether an open item is not being worked: the board lists it as waiting, or as the owner's move (its `phase`; an item whose phase was not read is worked)."""
    return it.get("phase") in PARKED


def _row(it: dict, asked: float | None = None) -> dict:
    sent = it.get("asked_at") or asked
    at = max(it.get("progress_at") or 0, it.get("updated") or 0)      # last progress: the newer of its newest step and the board's last write; none is no progress time
    note = it.get("progress")
    stage = IS.stage_of(it)      # how far the item is, from its own fields (itemstage.py); none leaves the row as it was
    return {"text": it["title"], "state": SP.WORKING, "why": "", **({"stage": stage} if stage else {}), **({"at": int(at)} if at else {}), **({"sent": int(sent)} if sent else {}),
            **({"mover": it["mover"]} if it.get("mover") else {}), **({"progress": note} if note else {}),
            "item": {"id": it["id"], "url": it.get("url", ""), **IR.other_board_ref(it["id"])}}


def _plain(row: dict, text: str = "") -> dict:
    """A line as a row: `mid` (the prompt's transcript uuid, which the page scrolls to) stays; `text` is the one-line summary when there is one."""
    return {**row, **({"text": text} if text else {})}


def _from_ledger(r: dict, text: str) -> dict:
    """The row of a request the ledger holds open that no line of the transcript shows (a message sent and not yet read, or one with no work launched): working, with the
    ledger's own time and the words it kept."""
    return {"text": text, "state": SP.WORKING, "why": "", "sent": int(r["pts"] // 1000), **({"mid": r["id"][2:]} if r["id"].startswith("p:") else {})}


def _one_topic(loose: list[tuple[float, dict]]) -> dict:
    """The open prompts of the session that have no board item and are being worked, as ONE row (`opened` is the one session's rows): the newest prompt's row (its title,
    its `mid`), `sent` the oldest one's time, `n` how many prompts it stands for (only when more than one). It never guesses a topic from words: the agent that owes
    the answers is the same, so they are one thing owed. A prompt answered or closed leaves `loose` (the ledger no longer holds it open), so `n` falls and the row goes with the last."""
    newest_row = max(loose, key=lambda x: x[0])[1]
    sent = min((r["sent"] for _, r in loose if r.get("sent")), default=0)
    return {**newest_row, **({"sent": int(sent)} if sent else {}), **({"n": len(loose)} if len(loose) > 1 else {})}


def _as_open(lines: list[dict], links: list, items: list[dict] | None) -> list[dict]:
    """Open rows for a page with no ledger (no state directory): every line is one request, linked to the item filed for the first message it sent."""
    by_msg = {it["message_id"]: it for it in items or [] if it.get("message_id")}
    out = []
    for i, row in enumerate(lines):
        ids = links[i][0] if i < len(links) else ()
        hit = next((by_msg[k] for k in ids if k in by_msg), None)
        out.append({"id": "p:" + str(row.get("mid") or f"line{i}"), "aliases": [], "pts": int((row.get("sent") or 0) * 1000), "t": row.get("text") or "",
                    "item": str(hit["id"]) if hit else ""})
    return out


def compute(lines: list[dict], links: list, items: list[dict] | None, opened: list[dict] | None = None, texts: dict | None = None, answered=frozenset(), summaries: dict | None = None) -> list[dict]:
    """The panel's rows. `opened`: the request ledger's open rows of the chat session (chatledger.fold rows), the one list that says which requests are rows; None
    when there is no ledger to read (then each line is a request of its own, `_as_open`). Each open row is drawn as its line (the one whose `mid` is the row's `p:` id: the
    state, the reply, the time), else as a working row of the ledger's own words (`t`, else `texts[row id]`, a row with no words is not drawn); when the board item it
    is linked to (`item`) is not done and the row has no line or only hand-off messages (a parked item, `phase` waiting or your-move, draws no row while a working row would stand for it: it stays open in the ledger and is drawn again when the board works it), the item's row stands in for it (a parked item draws no working row: see below); a done item ends the row. An open row with an item the read
    `items` holds no entry for (and no line) is not drawn from the ledger's words: the item's state is unknown, and the row would show as working what may be the owner's move.
    Then the items no row stands for, newest first: `answered` is the set of lowercased item ids whose request row was closed by the answer reaching the chat
    (chatledger.answered_items), which are no row. `summaries` {row id: one line}: the first clause of a pre-answer reply (chatledger.summaries), used only as the LAST fallback, for a row whose own words are empty: a
    reply's opening words ("Got it.") say nothing of what is owed, so a row is titled by its board item, else by his own words. The open prompts of the session with no
    item that are being worked are one row (`_one_topic`, `n` its count). The caller's `lines` are not changed."""
    if opened is None:
        opened = _as_open(lines, links, items)
    texts = texts or {}
    summaries = summaries or {}
    by_mid = {"p:" + str(row.get("mid") or f"line{i}"): (row, links[i] if i < len(links) else ((), False)) for i, row in enumerate(lines)}
    by_item = {str(it["id"]).lower(): it for it in items or []}
    kept: list[dict] = []
    loose: list[tuple[float, dict]] = []      # (prompt time, row) of the open prompts of this session with no board item that are being worked
    shadowed: set[str] = set()      # the message ids of a line that stays: its item is not drawn beside it
    stood: set[str] = set()         # the items a row of the ledger stands for: no second row for them
    for r in sorted(opened, key=lambda r: (r["pts"], r["id"])):
        line, (ids, only) = next((by_mid[i] for i in (r["id"], *r["aliases"]) if i in by_mid), (None, ((), False)))
        it = by_item.get(IR.resolve(r["item"], by_item)) if r["item"] else None
        if it is not None:
            stood.add(str(it["id"]).lower())
            if it.get("state") == "done":
                continue
            if parked(it) and (line is None or only or line.get("state") == SP.WORKING):
                continue      # the item waits (on news or a date, or on the owner): a row that would draw as working is not drawn (it stays open in the ledger; drawn again when the phase changes)
            if line is None or only:
                kept.append(_row(it, r["pts"] // 1000))
                continue
        said = next((summaries[i] for i in (r["id"], *r["aliases"]) if summaries.get(i)), "")
        own = SP.head_of(r["t"] or texts.get(r["id"]) or "")      # what is owed: his own words, cut the way a reply's head is; the reply's words only when there are none
        if line is not None:
            shadowed.update(ids)
            row = _plain(line, "" if line.get("text") else own or said)      # the line's own text is his words already
        elif r["item"] and items is not None:
            continue      # the board was read and says nothing of this row's item (not read yet after a restart, or its read failed): its state is unknown, and an unknown state is not "working"
        elif own or said:
            row = _from_ledger(r, own or said)
        else:
            continue
        if not r["item"] and row.get("state") == SP.WORKING:
            loose.append((r["pts"], row))      # no item, still being worked: one row for the session's prompts (below)
        else:
            kept.append(row)
    if loose:
        kept.append(_one_topic(loose))
    if items is None:
        return newest(kept)
    drawn: set[str] = set()         # the message ids of the item rows so far: one message filed on two boards is one row
    when: dict[str, float] = {}     # a message id -> when the line that holds it was sent: the time of an item no ledger row stands for (a create the session made has no `asked_at`)
    for row, (ids, _) in zip(lines, links):
        for k in ids:
            when.setdefault(k, row.get("sent") or row.get("at") or 0)
    answered = {IR.resolve(a, by_item) for a in answered}      # a row's item as typed (`a7`) is the item `amber#7`
    for it in items:
        if it["state"] == "done" or parked(it) or it.get("quiet") or str(it["id"]).lower() in stood or str(it["id"]).lower() in answered:
            continue
        mid = it.get("message_id")
        if mid not in when or mid in shadowed or mid in drawn:      # a row is the owner's own prompt: an item no line of his made (a hand-off between sessions) is no row
            continue
        kept.append(_row(it, when.get(mid) or None))
        drawn.add(mid)
    return newest(kept)
