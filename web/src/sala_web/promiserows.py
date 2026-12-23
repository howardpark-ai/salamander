"""The rows of the "Waiting for an answer" panel: the open promise records (promises.py) of the chat session, and the replies the chat holds back. A prompt, a board
item or a message of another session is no row by itself.

One row is one message of the owner's: the records that name the same one (`asked.id`) are one row, with the id, the words and the time of the oldest. A record that names
none has its own. A row of two or more records says how many (`n`) and lists them, newest first (`reqs`, each with its own id, words, time, state and held reply), for the
page to open the row into. The header number is the number of rows (`count`), so what it says is what he sees without a tap. A record removed at the owner's request takes
the reply held for it with it.

Every open record is an answer still owed in the chat, so every one is in a row. One linked to a board item (`item`, promiselink.py) is no exception: the link says where
the work is followed, not that the chat is owed nothing.

A row's state says where the answer stands: none written (`working`), written and not drawn (`arrived`), or held back (`answer-ready`: a press opens it, POST
/api/chat/open, when `pressable`). An arrived one carries `answer_mid`, the uuid the chat draws that reply under: its press goes there. A held reply that belongs to no row is a row of its own, or nothing could open it; except one of another session's turn that he has
already written past (`past`), which the chat leaves out for good. Only promisewatch closes a record.

The words of a row are the owner's own (`asked.title`, quoted lines left out), else the first clause of the reply that made the promise. Newest first. There is no cap: the
panel scrolls."""

from __future__ import annotations

from . import stripproject as SP

_FAR = {SP.WORKING: 0, "arrived": 1, SP.ANSWER_READY: 2}      # how far an answer has come: a row of several records shows the furthest


def _ready(h: dict) -> dict:
    return {"state": SP.ANSWER_READY, "answer": h["answer"], **({"pressable": True} if h["pressable"] else {}), **({"reply_head": h["head"]} if h["head"] else {})}


def _held_for(rec: dict, answer: str | None, held: list[dict]) -> dict | None:
    """The held reply that is the answer to `rec`: the one that has its kept reply (`answer`, a store line id), else the one to the same message of his, else the one that is the
    promise itself, still waiting to be seen."""
    mid = (rec.get("asked") or {}).get("mid")
    return next((h for h in held if answer and answer in h["ids"]), None) or next((h for h in held if mid and h["mid"] == mid), None) \
        or next((h for h in held if rec["id"] in h["ids"] and not h["past"]), None)


def compute(records: list[dict], answered: dict[str, str] | None = None, held: list[dict] | None = None, removed: list[dict] | None = None,
            drawn: dict[str, str] | None = None) -> list[dict]:
    """`records`: the open records of the session. `answered`: {record id: the store line id of the newest reply that keeps it}. `held`: the held replies
    (stripsource.held). `removed`: the records closed as purged_on_request. `drawn`: {store line id: the uuid the chat draws that message under}
    (promisewatch.drawn_ids), of the arrived records' answers and prompts. An answer without one goes by its store line id; a prompt by the uuid noted on the record
    (promisewatch.reconcile: some seconds after the record opens, and of the transcript the session had then), else by its store line id."""
    answered, held, drawn = answered or {}, held or [], drawn or {}
    rows: dict[str, dict] = {}
    taken: set[str] = set()
    for rec in sorted(records, key=lambda r: (r.get("opened_at") or 0, r["id"])):      # oldest first: the first record of a message makes the row
        asked, answer = rec.get("asked") or {}, answered.get(rec["id"])
        mid = drawn.get(asked.get("id")) or asked.get("mid") or asked.get("id")
        h = _held_for(rec, answer, held)
        own = {"id": rec["id"], "text": asked.get("title") or rec.get("text") or "", "state": SP.WORKING, "sent": int((rec.get("opened_at") or 0) // 1000),
               **({"mid": mid} if mid else {})}
        row = rows.setdefault(asked.get("id") or rec["id"], {**own, "reqs": []})
        if h is not None:
            taken.add(h["answer"])
        now = _ready(h) if h is not None else {"state": "arrived", "answer_mid": drawn.get(answer, answer)} if answer else {}
        row["reqs"].append({**own, **{k: v for k, v in now.items() if k != "reply_head"}})
        if _FAR[now.get("state", SP.WORKING)] > _FAR[row["state"]]:
            row.update(now)
    for row in rows.values():
        reqs = row.pop("reqs")
        if len(reqs) > 1:
            row.update(n=len(reqs), reqs=reqs[::-1])
    for rec in removed or []:
        while (h := _held_for(rec, answered.get(rec["id"]), [h for h in held if h["answer"] not in taken])) is not None:
            taken.add(h["answer"])
    alone = [{"text": h["text"] or h["head"], "sent": h["sent"], **({"mid": h["mid"]} if h["mid"] else {}), **_ready(h if h["text"] else {**h, "head": ""})}
             for h in held if h["answer"] not in taken and not h["past"]]
    return sorted([*rows.values(), *alone], key=lambda r: -r["sent"])
