"""What the turn that is open now returns from, read from the session's transcript: when the work it brings back was
started. chatstore.write_send asks, so the summary a scheduled turn asks for still shows at once when it goes out on a
later turn (a background agent's notice, another session's reply).

A turn returns from work three ways, each tied to the call that started it: a task notice names it (its tool-use-id,
else the task id the launch's result named), a peer's reply names the message it answers (` · re m-...`), and a peer's
line with no such id answers the latest message sent to that peer, no older than PEER_MS. A line that ties to no call
returns from nothing."""

from __future__ import annotations

import json
import mmap
from pathlib import Path

from . import chatturns as CT
from . import stripfacts as SF

PEER_MS = 12 * 3600 * 1000      # a peer's line with no message id answers a message sent to it at most this long before
WINDOW_MAX = 16 << 20           # how much of the transcript's end is read for the lines of the open turn
SCAN_MAX = 2000                 # lines holding a needle that one search parses, newest first
CHAIN_MAX = 4                   # launches followed back: a return whose turn started more work, and so on


def _holding(mm, needle: bytes):
    """The transcript lines that hold `needle`, parsed, newest first."""
    end = len(mm)
    for _ in range(SCAN_MAX):
        i = mm.rfind(needle, 0, end)
        if i < 0:
            return
        start, stop = mm.rfind(b"\n", 0, i) + 1, mm.find(b"\n", i)
        try:
            d = json.loads(mm[start:stop if stop >= 0 else len(mm)])
        except ValueError:
            d = None
        if isinstance(d, dict) and not d.get("isSidechain"):
            yield d
        end = start


def _calls(d: dict) -> list[dict]:
    msg = d.get("message")
    content = msg.get("content") if d.get("type") == "assistant" and isinstance(msg, dict) else None
    blocks = content if isinstance(content, list) else []
    return [b for b in blocks if isinstance(b, dict) and b.get("type") == "tool_use"]


def _call_time(mm, call: str) -> int | None:
    return next((CT._ms(d.get("timestamp")) for d in _holding(mm, call.encode())
                 if any(b.get("id") == call for b in _calls(d))), None)


def _sent_to(d: dict) -> set[str]:
    """Who the messages of this transcript line went to, lowercased."""
    out = set()
    for b in _calls(d):
        name = str(b.get("name") or "")
        inp: dict = b["input"] if isinstance(b.get("input"), dict) else {}
        code = inp.get("code")
        if name != "SendMessage" and SF._message_text(name, inp) is None:
            continue
        to = SF._recipient(code) if isinstance(code, str) else str(inp.get("to") or "").strip().lower()
        out.add(to)
    return out


def _started(mm, e: dict) -> int | None:
    """When the work the delivered line `e` (chatturns.classify_user's) brings back was started, epoch ms; None when it
    ties to no call."""
    text = e["text"]
    if e["src"]["kind"] == "task":
        if SF.WAITING in SF._tag(text, "summary"):      # the agent's own children still run: this is no return
            return None
        call = SF._tag(text, "tool-use-id")
        if call:
            return _call_time(mm, call)
        task = SF._tag(text, "task-id")
        for d in _holding(mm, f"agentId: {task}".encode()) if task else ():
            for call, result in SF._result_texts(d):
                if (m := SF._AGENT_ID.search(result)) and m.group(1) == task:
                    return _call_time(mm, call)
        return None
    message = SF._reply_to(text)
    if message:
        return next((CT._ms(d.get("timestamp")) for d in _holding(mm, f"message id {message}".encode())
                     if any(message in ids for ids in SF._result_ids(d).values())), None)
    peer = e["src"]["name"].lower() if e["src"]["kind"] == "session" else ""
    if not peer:
        return None
    found = []
    for needle in (b"SendMessage", b"stackshot_message", b"mcp__stackshot__message"):
        for d in _holding(mm, needle):
            ts = CT._ms(d.get("timestamp"))
            if ts is None or ts > e["ts"]:
                continue
            if ts < e["ts"] - PEER_MS:
                break
            if peer in _sent_to(d):
                found.append(ts)
                break
    return max(found, default=None)


def _delivered(path: Path, after: int, until: int) -> list[dict]:
    """The lines delivered to the session in (after, until], none when the owner typed there."""
    size = path.stat().st_size
    window = 1 << 20
    while True:
        read = CT._read_window(path, size, window)
        first = next((t for d in read if (t := CT._ms(d.get("timestamp"))) is not None), None)
        if window >= min(size, WINDOW_MAX) or (first is not None and first <= after):
            break
        window *= 4
    got = [e for d in read if not d.get("isSidechain") and (e := CT.classify_user(d))
           and e["ts"] is not None and after < e["ts"] <= until]
    return [] if any(e["by"] == "human" for e in got) else got


def scheduled_sources(path: Path, rows: list[dict], until: int, scheduled_of, depth: int = 0) -> list[str]:
    """The ids `scheduled_of` gives for the scheduled turns whose work the turn open at `until` brings back. `rows`:
    the store's raw lines of the session. `scheduled_of(rows)`: the id of the scheduled turn open at the end of
    `rows`, else None; a launching turn that is not scheduled is followed back to what it returned from."""
    before = [r for r in rows if type(r.get("ts")) is int and r["ts"] <= until]
    ends = [r["ts"] for r in reversed(before) if r.get("kind") == "turn_end"]
    floors = [*ends, 0][:2]      # one turn back: a blocked Stop's continuation has its input before that turn_end
    got = next((g for f in floors if (g := _delivered(path, f, until))), [])
    out: list[str] = []
    with open(path, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        for e in got:
            at = _started(mm, e)
            if at is None or at >= e["ts"]:
                continue
            found = scheduled_of([r for r in before if r["ts"] <= at])
            if found:
                out.append(found)
            elif depth < CHAIN_MAX:
                out += scheduled_sources(path, rows, at, scheduled_of, depth + 1)
    return out
