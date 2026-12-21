"""The rows of the "Waiting for an answer" panel: the open promise records (promises.py) of the chat session, and nothing else. A prompt, a board item or a peer
message alone is no row. The header number is the sum of the rows' counts (`count`, sent beside it), so the header and the rows can never disagree.

A row's state says where the answer stands, read from the store lines that carry `kept:<record id>`: none yet (`working`), written and held back
(`answer-ready`: the row's press releases it, POST /api/chat/open), or written and not yet drawn (`arrived`). Only promisewatch closes a record.

The words of a row are the owner's own (the record's `asked.title`, quoted lines left out), else the first clause of the reply that made the promise. The records
still being worked are ONE row: `n` says how many, `sent` is the OLDEST record's own open time (the row says so in words), and `reqs` lists each request (`mid`, `text`,
`sent`) newest first, for the page to open the row into, each going to its own prompt. The order is newest first. There is no cap: the panel scrolls."""

from __future__ import annotations

from . import stripproject as SP


def _row(rec: dict) -> dict:
    asked = rec.get("asked") or {}
    mid = asked.get("mid") or asked.get("id")
    at = int((rec.get("opened_at") or 0) // 1000)
    return {"id": rec["id"], "text": asked.get("title") or rec.get("text") or "", "state": SP.WORKING, "sent": at, **({"mid": mid} if mid else {})}


def _one_row(rows: list[dict]) -> dict:
    """The rows being worked (newest first) as one: the newest's `id` and `mid`, titled by the newest with words, the oldest's time, `n` and `reqs` (only past one)."""
    title = next((r["text"] for r in rows if r["text"]), "")
    out = {**rows[0], "text": title, "sent": min(r["sent"] for r in rows)}
    if len(rows) > 1:
        out["n"] = len(rows)
        out["reqs"] = [{"mid": r.get("mid") or "", "text": r["text"], "sent": r["sent"]} for r in rows]
    return out


def compute(records: list[dict], answered: dict[str, str] | None = None, held: list[list[dict]] | None = None) -> list[dict]:
    """`records`: the open records of the session. `answered`: {record id: the store line id of the newest reply that keeps it}. `held`: the held groups of
    replies (stripsource.peers), each reply {"id", "text", ...}; a kept reply in one makes its row `answer-ready`, its `answer` the group's first id (what the
    release names)."""
    answered = answered or {}
    groups = {m["id"]: g for g in held or [] for m in g}
    loose: list[dict] = []
    out: list[dict] = []
    for rec in sorted(records, key=lambda r: (-(r.get("opened_at") or 0), r["id"])):
        row = _row(rec)
        line = answered.get(rec["id"])
        if line is None:
            loose.append(row)
            continue
        group = groups.get(line)
        if group:
            head = SP.head_of(group[0].get("text") or "")
            row.update(state=SP.ANSWER_READY, answer=group[0]["id"], pressable=True, **({"reply_head": head} if head else {}))
        else:
            row["state"] = "arrived"      # written, not drawn yet
        out.append(row)
    if loose:
        out.append(_one_row(loose))
    return sorted(out, key=lambda r: -r["sent"])
