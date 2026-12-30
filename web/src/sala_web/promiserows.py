"""The rows of the "Answer in preparation" panel: the open promise records (promises.py) of the chat session, and the replies the chat holds back. A prompt, a board
item or a message of another session is no row by itself.

One promise is one row, however many of its messages are held back (the reply that made it and every reply that keeps it): the row shows the furthest state.

One row is one message of the owner's: the records that name the same one (`asked.id`) are one row, with the id, the words and the time of the oldest. A record that names
none has its own. A row of two or more records says how many (`n`) and lists them, newest first (`reqs`, each with its own id, words, time, state and held reply), for the
page to open the row into. The header number is the number of rows (`count`), so what it says is what he sees without a tap. A record removed at the owner's request takes
the reply held for it with it.

Rows of one topic are one row (`topics`, deliveryqueue.topics: a send that replaced another, or stands beside it on the same topic): it says `topic`, shows the
furthest state and the newest words, and opens into one entry per record or held reply. So are the rows that point at the same reply (one reply that keeps two promises):
it is one answer, listed once and counted once.

So are a promise and the ones it continues (`after`, promises.py CHAINS): a chain is one row, and it goes when its
newest is answered.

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
    return {"state": SP.ANSWER_READY, "answer": h["answer"], **({"pressable": True} if h["pressable"] else {}),
            **({"writing": True} if h.get("writing") else {}), **({"reply_head": h["head"]} if h["head"] else {})}


def _held_for(rec: dict, answers: list[str], held: list[dict]) -> tuple[dict | None, list[dict]]:
    """(the held reply a press on `rec`'s row opens, all of `rec`'s held replies). Its own are those that have a kept reply of it (`answers`, store line ids, newest
    first), those to the same message of his, and the promise itself, still waiting to be seen. A press opens the first of them in that order; an answer that is written and
    not held back (the chat has it) is what he is owed, so then the held promise does not stand in front of it."""
    mid = (rec.get("asked") or {}).get("mid")
    told = [h for a in answers for h in held if a in h["ids"]] + [h for h in held if mid and h["mid"] == mid]
    own = [h for h in held if rec["id"] in h["ids"] and not h["past"]]
    return (told[0] if told else None if answers else next(iter(own), None)), told + own


def compute(records: list[dict], answered: dict[str, str] | None = None, held: list[dict] | None = None, removed: list[dict] | None = None,
            drawn: dict[str, str] | None = None, earlier: dict[str, list[str]] | None = None, topics: dict[str, str] | None = None) -> list[dict]:
    """`records`: the open records of the session. `answered`: {record id: the store line id of the newest reply that keeps it}; `earlier`: {record id: those of the older ones,
    oldest first}. `held`: the held replies
    (stripsource.held). `removed`: the records closed as purged_on_request. `drawn`: {store line id: the uuid the chat draws that message under}
    (promisewatch.drawn_ids), of the arrived records' answers and prompts. An answer without one goes by its store line id; a prompt by the uuid noted on the record
    (promisewatch.reconcile: some seconds after the record opens, and of the transcript the session had then), else by its store line id. `topics`: {store line id:
    its topic} of the sends tied to another (deliveryqueue.topics)."""
    answered, held, drawn, earlier = answered or {}, held or [], drawn or {}, earlier or {}

    def told(rec_id: str) -> list[str]:      # every reply that keeps the record, newest first
        return [a for a in [answered.get(rec_id), *reversed(earlier.get(rec_id, []))] if a]

    rows: dict[str, dict] = {}
    lines: dict[str, set[str]] = {}      # a row's key -> the store lines it stands for
    taken: set[str] = set()
    handed = {i for r in records for i in r.get("after") or []}
    chains: dict[str, set[str]] = {}      # a row's key -> the ids of its records' chains
    for rec in sorted(records, key=lambda r: (r.get("opened_at") or 0, r["id"])):      # oldest first: the first record of a message makes the row
        asked, answer = rec.get("asked") or {}, answered.get(rec["id"])
        mid = drawn.get(asked.get("id")) or asked.get("mid") or asked.get("id")
        h, mine = _held_for(rec, told(rec["id"]), held)
        taken.update(x["answer"] for x in mine)      # all of them are this row: none is a row of its own
        own = {"id": rec["id"], "text": asked.get("title") or rec.get("text") or "", "state": SP.WORKING, "sent": int((rec.get("opened_at") or 0) // 1000),
               **({"mid": mid} if mid else {})}
        row = rows.setdefault(asked.get("id") or rec["id"], {**own, "reqs": []})
        if rec.get("after") or rec["id"] in handed:
            chains.setdefault(asked.get("id") or rec["id"], set()).update((rec["id"], *(rec.get("after") or [])))
        lines.setdefault(asked.get("id") or rec["id"], set()).update(told(rec["id"]), *(x["ids"] for x in mine))
        now = _ready(h) if h is not None else {"state": "arrived", "answer_mid": drawn.get(answer, answer)} if answer else {}
        row["reqs"].append({**own, **{k: v for k, v in now.items() if k != "reply_head"}})
        if _FAR[now.get("state", SP.WORKING)] > _FAR[row["state"]]:
            row.update(now)
    for row in rows.values():
        reqs = row.pop("reqs")
        row["_reqs"] = reqs
        if len(reqs) > 1:
            row.update(n=len(reqs), reqs=reqs[::-1])
    for rec in removed or []:
        taken.update(h["answer"] for h in _held_for(rec, told(rec["id"]), held)[1])
    alone = [({"text": h["text"] or h["head"], "sent": h["sent"], **({"mid": h["mid"]} if h["mid"] else {}), **_ready(h if h["text"] else {**h, "head": ""})},
              set(h["ids"])) for h in held if h["answer"] not in taken and not h["past"]]
    return sorted(_by_topic([(row, lines[k], chains.get(k, set())) for k, row in rows.items()] + [(*a, set()) for a in alone], topics or {}), key=lambda r: -r["sent"])


def _by_topic(rows: list[tuple[dict, set[str], set[str]]], topics: dict[str, str]) -> list[dict]:
    """The rows of `rows` ((row, the store lines it stands for, the ids of its chain)), those that share a topic or a chain or point at the same reply made one."""
    groups: list[tuple[set[str], list[dict]]] = []
    for row, ids, chain in rows:
        keys = {topics[i] for i in ids if i in topics} | chain
        keys |= {e.get("answer") or e.get("answer_mid") for e in row.get("_reqs") or [row]} - {None}
        joined = [g for g in groups if g[0] & keys]
        for g in joined:
            groups.remove(g)
            keys |= g[0]
        groups.append((keys, [r for g in joined for r in g[1]] + [row]))
    out = []
    for keys, got in groups:
        for row in got:
            reqs = row.pop("_reqs", None)
            if reqs and len(reqs) > 1:
                row.update(n=len(reqs), reqs=reqs[::-1])
        if len(got) == 1:
            out.append(got[0])
            continue
        entries = sorted((e for row in got for e in row.get("reqs") or [{"id": row.get("id") or row["answer"], **{k: v for k, v in row.items() if k != "reply_head"}}]),
                         key=lambda e: -e["sent"])
        top = max(got, key=lambda r: (_FAR[r["state"]], r["sent"]))
        out.append({**{k: v for k, v in top.items() if k != "reply_head"}, "id": min(keys), "text": entries[0]["text"], "sent": entries[0]["sent"],
                    "n": len(entries), "reqs": entries, "topic": True})
    return out
