"""Compact a named session's conversation ahead of time, while it sits idle, with Claude Code's own `/compact`.

Claude Code compacts by itself when the context nears its window, which is in the middle of work, and (its idle
compaction) about 54 minutes after the last request, a time that cannot be set. This loop covers the pauses between: for
each session named in SALA_IDLE_COMPACT (none by default) it types `/compact` into the pane once all of these hold: the
context holds SALA_IDLE_COMPACT_TOKENS or more, it grew by MIN_GROWTH since the last compaction, the registry says idle
(no turn, no compaction, no background work), no
transcript record has been written for SALA_IDLE_COMPACT_MINUTES, no message from a page waits for the session, no
promised answer is open in its chat, and its input box is there and empty. At most one `/compact` per usage record, so
one that does not happen is never typed again before the session has had another turn. A message typed while it runs is
queued by Claude Code and answered next.

The words are typed here, not through the chat's send path, which escapes a leading "/" so that nothing the owner writes
runs as a command. While it types, it holds the pane's composer lock, which the shell's `tui_send` takes too, so the two
never type into one box at once. Enter is pressed only when the box holds exactly `/compact`, and a `/compact` that did
not go in is taken out of the box again, at once or, if the pane draws it late, at a later look. When the box does not
read as expected after the first key of that, it is logged `not_cleared` and left to its owner.

Each trigger and what came of it is a line of `idle-compact.jsonl` in sala's state folder: times, session names and ids,
token counts and record ids, never a word of a conversation. The file is also the loop's memory across restarts."""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from starlette.concurrency import run_in_threadpool

from . import outbox as OB
from . import promises as PM
from . import sessionref as SR
from . import tmuxio as T
from . import transcript as TR
from . import tz as TZ
from .apphelpers import log
from .config import sala_setting
from .sendcore import PASTE_DRAW_WAIT

TICK_S = 30.0
DRAW_LOOKS = 10      # how many times, PASTE_DRAW_WAIT apart, a pasted command is waited for before it is given up on
COMMAND = "/compact"
# Claude Code's own compaction of a 1M model starts near 368,000 and leaves 130,000 to 180,000: from 250,000 there is
# something to free and still room to finish the next piece of work before it starts.
DEFAULT_TOKENS = 250_000
# a compaction takes 2 to 5 minutes: a shorter pause is more likely to end while it runs
DEFAULT_MINUTES = 5.0
# a conversation that stays large after a compaction is not compacted again until it has grown this much
MIN_GROWTH = 40_000
# Claude Code's idle compaction starts about 54 minutes after the last request and nothing outside says it is running: a
# `/compact` typed beside it would compact a second time.
NATIVE_FROM_MS, NATIVE_TO_MS = 52 * 60_000, 65 * 60_000
SETTLE_MS = 15 * 60 * 1000         # a trigger with no compaction in the transcript after this long did not happen
BACK_CHUNK = 256 * 1024
BACK_MAX = 64 * 1024 * 1024        # how far back a transcript is read for the last compaction
LOG_NAME = "idle-compact.jsonl"
LOCK_DIR = "composer-locks"        # one file per pane id; lib/common.sh tui_send locks the same one


@dataclass(frozen=True)
class Context:
    """What the end of a transcript says."""
    occupancy: int       # tokens the last request held, its reply included
    record: str          # the uuid of the reply that says so
    floor: int           # the same for the first reply after the last compaction; 0 when there was none
    last_ms: int         # when the newest user or assistant record was written
    mid_turn: bool       # the last reply asked for a tool: its turn is not over


def _records_back(path: Path):
    """The main conversation's records, newest first. Lines being written, subagents' lines and lines that do not parse
    are     left out."""
    with open(path, "rb") as f:
        end = f.seek(0, os.SEEK_END)
        stop, carry = max(0, end - BACK_MAX), b""
        while end > stop:
            start = max(stop, end - BACK_CHUNK)
            f.seek(start)
            parts = (f.read(end - start) + carry).split(b"\n")
            carry, end = parts[0] if start > 0 else b"", start
            for raw in reversed(parts[1:] if start > 0 else parts):
                if not (b'"user"' in raw or b'"assistant"' in raw or b"compact_boundary" in raw):
                    continue
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(d, dict) and not d.get("isSidechain") and isinstance(d.get("timestamp"), str):
                    yield d


def _ms(d: dict) -> int:
    return int(datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp() * 1000)


def _tokens(d: dict) -> int:
    msg = d.get("message") if d.get("type") == "assistant" else None
    use = msg.get("usage") if isinstance(msg, dict) else None
    if not isinstance(use, dict):
        return 0
    keys = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")
    return sum(int(use.get(k) or 0) for k in keys)


def read_context(path: Path) -> Context | None:
    """None when no reply says how full the context is: an empty transcript, or nothing answered since the last
    compaction."""
    last_ms = newest = None
    floor = 0
    for d in _records_back(path):
        if d.get("subtype") == "compact_boundary":
            break
        if last_ms is None and d.get("type") in ("user", "assistant"):
            last_ms = _ms(d)
        n = _tokens(d)
        if n:
            floor = n
            if newest is None:
                newest = (n, str(d.get("uuid")), d["message"].get("stop_reason") == "tool_use")
    else:
        floor = 0      # no compaction in what was read
    if newest is None or last_ms is None:
        return None
    return Context(newest[0], newest[1], floor, last_ms, newest[2])


def compaction_since(path: Path, since_ms: int) -> dict | None:
    """The compactMetadata of a compaction written after `since_ms`, else None."""
    for d in _records_back(path):
        if _ms(d) < since_ms:
            return None
        if d.get("subtype") == "compact_boundary":
            return d.get("compactMetadata") or {}
    return None


def _number(name: str, default: float) -> float:
    try:
        v = float(sala_setting(name))
    except ValueError:
        return default
    return v if v > 0 else default


def named() -> list[str]:
    return [n for n in re.split(r"[\s,]+", sala_setting("SALA_IDLE_COMPACT")) if n]


def due(ctx: Context, now_ms: int, done_record: str) -> bool:
    """Whether the transcript alone allows a compaction now."""
    return (ctx.occupancy >= _number("SALA_IDLE_COMPACT_TOKENS", DEFAULT_TOKENS)
            and ctx.occupancy - ctx.floor >= MIN_GROWTH
            and not ctx.mid_turn
            and ctx.record != done_record
            and now_ms - ctx.last_ms >= _number("SALA_IDLE_COMPACT_MINUTES", DEFAULT_MINUTES) * 60_000
            and not NATIVE_FROM_MS <= now_ms - ctx.last_ms < NATIVE_TO_MS)


def _last_entry(path: Path, agent: str) -> dict:
    try:
        rows = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return {}
    for raw in reversed(rows):
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if d.get("agent") == agent:
            return d
    return {}


def _record(path: Path, now_ms: int, session: str, event: str, **more) -> None:
    at = datetime.fromtimestamp(now_ms / 1000, TZ.zone()).isoformat(timespec="seconds")
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps({"at": at, "ts": now_ms, "session": session, "event": event, **more}) + "\n")
    log.info("idle compaction: %s: %s %s", session, event, more.get("occupancy", ""))


def _waiting(st, root: Path, s, last_ms: int) -> bool:
    """A page's message the session has not read (the outbox's, or one the send route typed), or an answer it still owes
    in the chat. A message typed in before the newest record and still not seen by the transcript check is not waited
    for: the session has moved on since."""
    unread = any(e["state"] in (OB.HELD, OB.TYPING) or (e["state"] == OB.QUEUED and (e.get("sentAt") or 0) > last_ms)
                 for e in st.outbox.entries(OB.key_of(s)))
    direct = any(d["sentAt"] > last_ms for d in st.typed_direct.get(s.pane_id, []))
    return unread or direct or bool(PM.open_of(root, s.name))


@contextlib.contextmanager
def _composer(root: Path, pane: str):
    """The pane's composer lock, held while the block runs; yields False, without waiting, while `tui_send` holds it."""
    folder = root / LOCK_DIR
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / pane, "a", encoding="utf-8") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


async def _box(settings, pane: str) -> tuple[str, str, bool]:
    """The input box's state and text, and whether it holds `/compact`, all of it in view, and nothing else."""
    captured = await T.capture(settings, pane)
    state, box = T.input_box(captured)
    return state, box, state == "text" and box.strip() == COMMAND and not any(T.box_hidden(captured))


async def _type_command(settings, pane: str) -> bool:
    """`/compact` and Enter, into a box the caller has just seen empty. Enter is pressed only while the box
    holds exactly the command. False when the command did not go in: the caller then takes it out of the box."""
    await T.paste(settings, pane, COMMAND)
    for _ in range(DRAW_LOOKS):
        await asyncio.sleep(PASTE_DRAW_WAIT)
        _state, text, only = await _box(settings, pane)
        if COMMAND in text:      # words typed meanwhile may be drawn before it
            break
    if not only:
        return False
    for _attempt in (1, 2):      # the command menu takes the first Enter on some versions
        await T.send_enter(settings, pane)
        await asyncio.sleep(PASTE_DRAW_WAIT)
        state, text, only = await _box(settings, pane)
        if not only:      # gone: it went in. Still there with text beside it: it did not
            return not (state == "text" and COMMAND in text)
    return False


async def _take_out(settings, pane: str, just_typed: bool) -> bool | None:
    """Remove a `/compact` of the loop's own from the box and leave every other character. True when it did, None when
    there is nothing to take out, False when the check failed or could not be trusted: the caller never tries that box
    again.

    Words typed beside it are kept: the cursor is taken to sit at the end, where typing leaves it, and the
    first Backspace is checked before the other seven, so a cursor elsewhere costs one character at most.
    Later than the attempt itself, `/compact` followed by a space is someone's own command with its
    instructions, and is left."""
    captured = await T.capture(settings, pane)
    state, text = T.input_box(captured)
    if state != "text" or COMMAND not in text or "\n" in text or any(T.box_hidden(captured)) or T.shell_mode(captured):
        return None
    drawn = text + " " * T.box_trailing_spaces(captured)     # the cursor moves over these too
    if not just_typed and drawn.startswith(COMMAND + " "):
        return None
    if text == COMMAND:
        await T.send_edit_key(settings, pane, "C-u")
        return True
    head, tail = drawn.split(COMMAND, 1)
    if tail.startswith("t"):     # one space uncounted and this "t" goes instead, which the check cannot tell apart
        return False
    for _ in tail:
        await T.send_edit_key(settings, pane, "Left")
    await T.send_edit_key(settings, pane, "BSpace")
    await asyncio.sleep(PASTE_DRAW_WAIT)
    removed = (await _box(settings, pane))[1] == (head + COMMAND[:-1] + tail).strip()
    if removed:
        for _ in COMMAND[:-1]:
            await T.send_edit_key(settings, pane, "BSpace")
    await T.send_edit_key(settings, pane, "End")
    return removed


async def _quiet(settings, s, now_ms: int, done_record: str) -> Context | None:
    """The session's context when its registry status and its transcript allow a compaction now, else None."""
    if s is None or s.sleeping or not s.pid or not s.pane_id or s.parked_job or s.raw_status != "idle":
        return None
    path = await run_in_threadpool(TR.transcript_path, settings.projects_dir, s.cwd, s.session_id)
    ctx = None if path is None else await run_in_threadpool(read_context, path)
    return ctx if ctx is not None and due(ctx, now_ms, done_record) else None


def _live(rows) -> list:
    return [s for s in rows() if s.agent_id]


async def _one(st, settings, s, rows, readiness, name: str, now_ms: int) -> None:
    if s is None:
        return
    root = settings.sala_state_dir
    logfile = root / LOG_NAME
    last = await run_in_threadpool(_last_entry, logfile, s.agent_id)
    if last.get("event") == "trigger":
        path = await run_in_threadpool(TR.transcript_path, settings.projects_dir, "", last["sid"])
        done = None if path is None else await run_in_threadpool(compaction_since, path, last["ts"])
        kept = {"agent": s.agent_id, "record": last["record"], "sid": last["sid"]}
        if done is not None:
            _record(logfile, now_ms, name, "compacted", **kept, before=done.get("preTokens"),
                    after=done.get("postTokens"), took_ms=done.get("durationMs"))
        elif now_ms - last["ts"] >= SETTLE_MS:
            _record(logfile, now_ms, name, "no_compaction", **kept)
        return
    pane = s.pane_id
    # a paste drawn after the attempt gave up, or mixed with words that could not be told apart then: looked for a while
    if last.get("event") == "not_typed" and pane and now_ms - last["ts"] < SETTLE_MS:
        async with st.send_locks.setdefault(pane, asyncio.Lock()):
            with _composer(root, pane) as mine:
                out = await _take_out(settings, pane, just_typed=False) if mine else None
                if out is not None:
                    _record(logfile, now_ms, name, "cleared" if out else "not_cleared", agent=s.agent_id,
                            record=last["record"], sid=last["sid"])
                    return
    if await _quiet(settings, s, now_ms, last.get("record", "")) is None:
        return
    async with st.send_locks.setdefault(pane, asyncio.Lock()):
        with _composer(root, pane) as mine:      # busy: the next tick looks again
            if not mine:
                return
            # all of it again: the wait for the lock is when a message gets in
            seen, s = s, SR.pick(await run_in_threadpool(_live, rows), name)
            ctx = await _quiet(settings, s, now_ms, last.get("record", ""))
            if ctx is None or (s.pid, s.session_id, s.pane_id) != (seen.pid, seen.session_id, pane):
                return
            if await run_in_threadpool(_waiting, st, root, s, ctx.last_ms):
                return
            if (await readiness(s, pane))[0] is not None or T.shell_mode(await T.capture(settings, pane)):
                return
            entry = {"agent": s.agent_id, "record": ctx.record, "sid": s.session_id, "occupancy": ctx.occupancy,
                     "idle_s": (now_ms - ctx.last_ms) // 1000}
            _record(logfile, now_ms, name, "trigger", **entry)      # before the keys: a restart never types it twice
            if not await _type_command(settings, pane):
                _record(logfile, now_ms, name, "not_typed", **entry)
                out = await _take_out(settings, pane, just_typed=True)
                if out is not None:
                    _record(logfile, now_ms, name, "cleared" if out else "not_cleared", **entry)


async def tick(st, settings, rows, readiness, now_ms: int) -> None:
    """One round over the named sessions. `rows()`: the live and sleeping sessions; `readiness(session, pane)`: the
    outbox's     look at whether the pane can be typed into."""
    names = named()
    if not names:
        return
    live = await run_in_threadpool(_live, rows)
    for name in names:
        try:
            await _one(st, settings, SR.pick(live, name), rows, readiness, name, now_ms)
        except Exception as e:      # one session's trouble never stops the others'
            log.warning("idle compaction: %s: %s", name, type(e).__name__)


async def watch_loop(st, settings, rows, readiness) -> None:
    """The lifespan's task."""
    while True:
        await asyncio.sleep(TICK_S)
        try:
            await tick(st, settings, rows, readiness, int(time.time() * 1000))
        except Exception as e:      # one bad tick never ends the loop
            log.warning("idle compaction: %s", type(e).__name__)
