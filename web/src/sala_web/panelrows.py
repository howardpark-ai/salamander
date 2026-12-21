"""The rows of the "Waiting for an answer" panel, from ONE pure function: `compute(lines, links, items, opened, texts, summaries)` returns the list the page draws, and the
page's header number is the sum of the rows' counts (`count`, sent beside it), so the header and the rows can never disagree.

THE RULE: a row is something owed to the owner IN THE CHAT, an answer to a message he sent there (a cause, a plan, an ETA, a lookup result). Work a board item tracks (a fix
in test, a release, a live check) is no row: the board holds it, and once the chat answer is given the rest is followed on the item. So a request the ledger links to a board
item (`item`) is not drawn while its line is only asked or being worked, and an item with no request of the owner's is never a row of its own.

Which requests are rows is the request ledger's say (chatledger.py): an open ledger row is a row, a closed one is none. The ledger opens a row when sala first learns of a
request and closes it only on what sala sees first-hand (a reply drawn, a click on the row, the linked board item done, or a later request typed after a reply that was
never reported drawn; a drawn reply labelled pre-answer closes no row), so nothing here guesses from the shape of a message whether it is over, and no clock hides a row. The
lines (stripsource, from the transcript) only say how an open row looks: its state (working, a reply written, a reply held), the reply's first words, its time. `links` are the
hand-off message ids of each line as (ids, only) in the same order, `items` the board items requestitems.parse gives, or None when the board was not read; they only say which
request an item stands for (`_as_open`, with no ledger). A request linked to an item is still drawn when its own line says something is owed in the chat besides the work
(a reply written and not drawn yet, a held one, a stuck one): that is chat delivery, not the item's work.

The words of a row are his own: the lines of his message that are not a quote (stripproject.title_of), else the words the ledger kept, else the first clause of a reply as the last
fallback; a message that is only a quote has no title of its own.

The open prompts of the session that have no item and are being worked are ONE row (`_one_topic`): `n` says how many, `sent` is the OLDEST one's time (the row says so in words), and `reqs` lists each request (`mid`, `text`, `sent`) newest first, for the page to open the row into. Every row carries a time, `sent`, the moment the message was
sent. The order is one sort over the final list: newest first. There is no cap: the header counts every open prompt and the panel scrolls.
"""

from __future__ import annotations

from . import stripproject as SP


def shown_at(r: dict) -> float:
    """The time a row shows, which the sort goes by: when the message was sent, else the row's own time."""
    return r.get("sent") or r.get("at") or 0


def newest(rows: list, key=shown_at) -> list:
    """`rows` newest first (a stable sort: rows of one time keep their order), all of them."""
    return sorted(rows, key=lambda r: -key(r))


def _plain(row: dict, text: str = "") -> dict:
    """A line as a row: `mid` (the prompt's transcript uuid, which the page scrolls to) stays; `text` is the one-line summary when there is one."""
    return {**row, **({"text": text} if text else {})}


def _from_ledger(r: dict, text: str) -> dict:
    """The row of a request the ledger holds open that no line of the transcript shows (a message sent and not yet read, or one with no work launched): working, with the
    ledger's own time and the words it kept."""
    return {"text": text, "state": SP.WORKING, "why": "", "sent": int(r["pts"] // 1000), **({"mid": r["id"][2:]} if r["id"].startswith("p:") else {})}


def _one_topic(loose: list[tuple[float, dict, str]]) -> dict:
    """The open prompts of the session that have no board item and are being worked, as ONE row (`loose`: (prompt time, its row, the words of the reply as a last fallback)):
    the newest prompt's row (its `mid`), titled by the newest prompt that has words of its own (a prompt that is only a quote has none: the next newest one's words name
    the row), `sent` the OLDEST one's time, `n` how many prompts it stands for and `reqs` each of them, newest first ({mid, text, sent}), for the page to open the row into
    (all only when there is more than one). It never guesses a topic from words: the agent that owes the answers is the same, so they are one thing owed. A prompt answered or
    closed leaves `loose` (the ledger no longer holds it open), so `n` falls and the row goes with the last."""
    ordered = sorted(loose, key=lambda x: -x[0])
    rows = [r for _, r, _ in ordered]
    title = next((r["text"] for r in rows if r.get("text")), "") or next((w for _, _, w in ordered if w), "")
    sent = min((r["sent"] for r in rows if r.get("sent")), default=0)
    out = {**rows[0], "text": title, **({"sent": int(sent)} if sent else {})}
    if len(rows) > 1:
        out["n"] = len(rows)
        out["reqs"] = [{"mid": r.get("mid") or "", "text": r.get("text") or "", **({"sent": int(r["sent"])} if r.get("sent") else {})} for r in rows]
    return out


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


def compute(lines: list[dict], links: list, items: list[dict] | None, opened: list[dict] | None = None, texts: dict | None = None, summaries: dict | None = None) -> list[dict]:
    """The panel's rows. `opened`: the request ledger's open rows of the chat session (chatledger.fold rows), the one list that says which requests are rows; None
    when there is no ledger to read (then each line is a request of its own, `_as_open`). Each open row is drawn as its line (the one whose `mid` is the row's `p:` id: the
    state, the reply, the time), else as a working row of the ledger's own words (`texts[row id]`, the owner's own lines of the prompt in the record, else `t`, what the ledger kept; a row with no
    words at all is drawn only when a reply's first clause, `summaries` {row id: one line}, names it). A request linked to a board item (`item`) is no row while its line is
    asked or being worked, or it has none: the board tracks that work (the module text). The open prompts of the session with no item that are being worked are one row (`_one_topic`).
    The caller's `lines` are not changed."""
    if opened is None:
        opened = _as_open(lines, links, items)
    texts = texts or {}
    summaries = summaries or {}
    by_mid = {"p:" + str(row.get("mid") or f"line{i}"): row for i, row in enumerate(lines)}
    kept: list[dict] = []
    loose: list[tuple[float, dict, str]] = []      # (prompt time, row, a reply's words) of the open prompts of this session with no board item that are being worked
    for r in sorted(opened, key=lambda r: (r["pts"], r["id"])):
        ids = (r["id"], *r["aliases"])
        line = next((by_mid[i] for i in ids if i in by_mid), None)
        if r["item"] and (line is None or line.get("state") in (SP.OPEN, SP.WORKING)):
            continue      # the board tracks this work: the chat owes no answer for it besides the one the ledger closes when it is drawn
        said = next((summaries[i] for i in ids if summaries.get(i)), "")
        own = SP.head_of(next((texts[i] for i in ids if texts.get(i)), "") or r["t"] or "")      # what is owed: his own words, cut the way a reply's head is
        if line is not None:
            row = _plain(line, "" if line.get("text") else own)      # the line's own text is his words already
        elif own or said:
            row = _from_ledger(r, own)
        else:
            continue
        if not r["item"] and row.get("state") == SP.WORKING:
            loose.append((r["pts"], row, said))      # no item, still being worked: one row for the session's prompts (below)
        else:
            if not row.get("text"):
                row = {**row, "text": said}
            kept.append(row)
    if loose:
        kept.append(_one_topic(loose))
    return newest(kept)
