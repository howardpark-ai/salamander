"""The facts of the strip (stripproject.py) read from the files: `read_facts(transcript, chat_rendered_paths, now, since)` (stage G4a-3a).

Nothing here draws, stores or decides a row; the same files give the same facts. No global, lock or thread: pure functions and a `cache` dict the caller keeps.
Nothing calls it yet (G4a-3b adds a shadow tick). The `session` fact (alive, asleep, dead; the G1 flag) is not in a file read here: the caller sets it.

What each fact is, in the session's transcript (each rule was checked against real transcripts):

  messages  a `user` line of origin.kind "human" (not isMeta), and an attachment of type queued_command with a human origin (typed while the session was busy),
            read by chatturns.classify_user: `promptSource` typed and queued both count, a line that starts with sala's mark never does (sala's own lines carry
            origin human too), a slash or `!` command does, a peer (origin peer, isMeta) and a task notice never do. A line of a sidechain is no fact at all.
  launched  an assistant `tool_use` block (its id, `toolu_...`, is the launch id; its turn is the turn of the assistant line that carries it):
              Agent that runs in the background           -> "agent"   (a foreground Agent answers in its own tool result and sends no notice)
              Bash with run_in_background true            -> "bash"
              a stackshot message, found by the call's own text (sessions send through the Portal: `portal_codemode_execute` whose code calls
              `stackshot_message`), or a tool named for it -> "message", with `text` the text it sends
            Monitor is left out: its notices are events of a watch, not an end of work.
  ends      a task notice (a user line of origin task-notification, or a queued_command attachment of commandMode task-notification): `tool-use-id` is the end's
            id, `status` completed -> done, killed -> stopped, anything else (failed and the rest) -> failed. A notice with no tool-use-id is dropped (about
            one in eight), and so is one whose summary says the agent "is waiting on its own background work": it is not an end. A peer's reply to a stackshot
            message ends nothing yet: the reply carries no id of the message it answers (see G4a-1 in _walk).
  replies   an assistant line of the session's own model that is a final reply by chatturns.reply_of (strict): uuid, time, turn.
  drawn     the `assistant` and `user` lines of chat-rendered.log and chat-rendered.log.1 (chatrendered.drawn_lines). A message missing there is "not known
            drawn", never "not drawn" (the log began at some moment, and a rotated copy is only so long).

A turn is the one chatturns.build_turns draws: a human line opens a turn (or joins the open one); something else (a notice, a peer line) opens one when none is
open; a final reply closes it. The turn id is the uuid of the line that opened it. A line with no turn open before it (the window began after it) has turn None.

Reading bound: the transcript is read from its end in growing windows (chatturns.WINDOW_FIRST, 4x, up to WINDOW_CAP), until the window reaches back past `since`
(the time of the oldest open row, or a day), so a launch before the window whose notice lies inside is not lost to a window that starts too late. The read is
cached per transcript by (device, inode, size, mtime): an unchanged transcript costs one stat, and a cached read is used again when it reached back far enough
or stopped at the cap (no later read of the same file would reach further).

Two keys beyond the facts say what the read covered (stage G4a-3b-i): `window_capped` is True when the read stopped at the cap before `since`, so a launch older
than `oldest_covered` (epoch seconds of the window's first line; None when the whole file was read) is not among the facts and its notice would be an end of no launch.
The shadow tick logs it. It follows the `since` asked, also on a cached read.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

from . import chatrendered as CR
from . import chatturns as CT

DAY = 24 * 3600.0
WAITING = "is waiting on its own background work"
MAX_TEXT = 4000                 # a message launch's text, as far as it is kept
CACHE_ENTRIES = 8
_STATUS = {"completed": "done", "killed": "stopped"}
_TEXT_ARG = re.compile(r'\btext\s*:\s*"((?:[^"\\]|\\.)*)"')


def _tag(text: str, name: str) -> str:
    m = re.search(rf"<{name}>(.*?)</{name}>", text, re.S)
    return m.group(1).strip() if m else ""


def _background(v: object) -> bool:
    return v is True or (isinstance(v, str) and v.strip().lower() == "true")


def _message_text(name: str, inp: dict) -> str | None:
    """The text a stackshot message sends when this tool call is one, else None. Found by the call's text, not by a tool name: the Portal's one tool carries it."""
    code = inp.get("code")
    if isinstance(code, str) and "stackshot_message" in code:
        parts = [m.replace('\\"', '"').replace("\\n", "\n") for m in _TEXT_ARG.findall(code)]
        return ("\n".join(parts) if parts else code)[:MAX_TEXT]
    if "stackshot_message" in name:
        t = inp.get("text")
        return t[:MAX_TEXT] if isinstance(t, str) else ""
    return None


def _launches(d: dict, turn: str | None, ts: float) -> list[dict]:
    msg = d.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    out = []
    for b in content if isinstance(content, list) else ():
        if not isinstance(b, dict) or b.get("type") != "tool_use" or not isinstance(b.get("id"), str):
            continue
        name, inp = str(b.get("name") or ""), b.get("input") if isinstance(b.get("input"), dict) else {}
        row = {"id": b["id"], "ts": ts, "turn": turn}
        text = _message_text(name, inp)
        if text is not None:
            out.append({**row, "kind": "message", "text": text})
        elif name in ("Agent", "Task") and _background(inp.get("run_in_background")):
            out.append({**row, "kind": "agent"})
        elif name == "Bash" and _background(inp.get("run_in_background")):
            out.append({**row, "kind": "bash"})
    return out


def _notice(text: str, ts: float, turn: str | None) -> dict | None:
    """The end a task notice records, or None for one that is no end (no tool-use-id, or the agent waits on its own background work)."""
    ident = _tag(text, "tool-use-id")
    if not ident or WAITING in _tag(text, "summary"):
        return None
    return {"id": ident, "ts": ts, "turn": turn, "status": _STATUS.get(_tag(text, "status"), "failed")}


def _walk(lines: list[dict]) -> dict:
    """Facts from parsed transcript lines in file order (messages, launched, ends, replies; no `drawn`)."""
    facts: dict = {"messages": [], "launched": [], "ends": [], "replies": []}
    cur: str | None = None          # the turn the next line belongs to
    is_open = False
    for d in lines:
        if not isinstance(d, dict) or d.get("isSidechain"):
            continue
        if d.get("type") == "assistant":
            ms = CT._ms(d.get("timestamp"))
            if ms is None or not CT.from_model(d):
                continue
            facts["launched"] += _launches(d, cur, ms / 1000)
            r = CT.reply_of(d, True)
            if r is not None and r["uuid"] and r["ts"] is not None:
                facts["replies"].append({"uuid": r["uuid"], "ts": r["ts"] / 1000, "turn": cur})
                is_open = False
            continue
        e = CT.classify_user(d)
        if e is None or not e["uuid"] or e["ts"] is None:
            continue
        ts = e["ts"] / 1000
        if e["by"] == "human":
            if not (is_open and cur):
                cur, is_open = e["uuid"], True
            facts["messages"].append({"id": e["uuid"], "ts": ts, "text": e["text"], "turn": cur})
            continue
        if e.get("cont") and cur and not is_open:
            is_open = True          # a hook's follow-up: the same turn goes on
        elif not is_open:
            cur, is_open = e["uuid"], True
        if e["src"]["kind"] == "task":
            end = _notice(e["text"], ts, cur)
            if end is not None:
                facts["ends"].append(end)
        # G4a-1: a peer's reply to a stackshot message goes here once the reply carries the id of the message it answers (`reply_to`): append
        # {"id": <that id>, "ts": ts, "turn": cur, "status": "done"} to facts["ends"]. Until then a reply ends nothing (the envelope names no message).
    return facts


def _first_ts(lines: list[dict]) -> float | None:
    for d in lines:
        ms = CT._ms(d.get("timestamp"))
        if ms is not None:
            return ms / 1000
    return None


def _read_transcript(path: Path, size: int, since: float) -> tuple[dict, float, bool]:
    """(facts, how far back the read reached as an epoch second (-inf when it read the whole file, +inf when the window holds no time), whether it stopped
    at the cap: then no read of this file would reach further, so the read serves any `since`)."""
    window = CT.WINDOW_FIRST
    while True:
        lines = CT._read_window(path, size, window)
        first = _first_ts(lines)
        whole = window >= size
        if whole or window >= CT.WINDOW_CAP or (first is not None and first <= since):
            return _walk(lines), float("-inf") if whole else (first if first is not None else float("inf")), not whole and window >= CT.WINDOW_CAP
        window = min(window * 4, CT.WINDOW_CAP)


def _stamp(p: Path):
    try:
        st = p.stat()
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
    except OSError:
        return None


def read_facts(transcript: Path, chat_rendered_paths, now: float, since: float | None = None, cache: dict | None = None) -> dict:
    """The facts dict `stripproject.project` takes (without `session`), from the session's transcript and the chat-rendered log files. `since` (epoch seconds;
    default a day before `now`) is how far back the transcript must be read: the oldest open row's time. `cache` is a dict the caller keeps for this function
    alone. A missing transcript or log gives empty lists."""
    since = now - DAY if since is None else since
    transcript = Path(transcript)
    cache = {} if cache is None else cache
    stamp = _stamp(transcript)
    hit = cache.get(("t", str(transcript)))
    if stamp is None:
        base, reach = {"messages": [], "launched": [], "ends": [], "replies": []}, float("-inf")
    elif hit is not None and hit[0] == stamp and (hit[1] <= since or hit[3]):
        base, reach = hit[2], hit[1]
    else:
        base, reach, maxed = _read_transcript(transcript, stamp[2], since)
        if ("t", str(transcript)) not in cache and sum(1 for k in cache if k[0] == "t") >= CACHE_ENTRIES:
            for k in [k for k in cache if k[0] == "t"]:
                del cache[k]
        cache[("t", str(transcript))] = (stamp, reach, base, maxed)
    paths = [Path(p) for p in chat_rendered_paths]
    dstamp = tuple(_stamp(p) for p in paths)
    dhit = cache.get("drawn")
    if dhit is not None and dhit[0] == (tuple(map(str, paths)), dstamp):
        drawn = dhit[1]
    else:
        drawn = CR.drawn_lines(paths)
        cache["drawn"] = ((tuple(map(str, paths)), dstamp), drawn)
    out = {k: list(v) for k, v in base.items()}
    out["drawn"] = list(drawn)
    out["window_capped"] = reach > since            # the read stopped at the cap before `since`: a launch older than `oldest_covered` is not in the facts
    out["oldest_covered"] = reach if math.isfinite(reach) else None      # (None: the whole file was read, or no line in the window has a time)
    return out
