"""Records of this machine being in use, as times on two empty files beside the app's socket: `typed`, touched when a
person taps or types on a sala page, and `answering`, touched while an answer is open. They are meant for a quiet wait
before an update restarts sala-web; no update script reads them yet.

An answer is open when a message the owner sent from a page is on its way to its session (held, being typed or not yet
taken) and was sent less than DELIVERY_MS ago, or was sent less than ANSWER_MS ago to a session whose turn still runs.
Both are bounded, so that a message stuck behind a dialog, or a session that works on for hours, does not count as open
without end.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging

from starlette.concurrency import run_in_threadpool

from . import outbox as OB

log = logging.getLogger("sala_web")

TICK_S = 10.0
DELIVERY_MS = 15 * 60 * 1000
ANSWER_MS = 30 * 60 * 1000


def _touch(settings, name: str) -> None:
    with contextlib.suppress(OSError):   # no file: nothing is recorded
        (settings.socket.parent / name).touch(mode=0o600)


def mark_typed(settings) -> None:
    _touch(settings, "typed")


def answer_open(recent: list[tuple[str, str]], delivering: list[tuple[str, str]], busy: set[str]) -> bool:
    """`recent`: (session key, state) of the messages sent within ANSWER_MS; `delivering`: those within DELIVERY_MS;
    `busy`: the keys of the sessions whose turn runs."""
    if any(state in (OB.HELD, OB.TYPING, OB.QUEUED) for _, state in delivering):
        return True
    return any(state in (OB.QUEUED, OB.DELIVERED) and key in busy for key, state in recent)


async def answering_loop(st, settings, live_and_sleeping) -> None:
    while not st.shutting_down.is_set():
        try:
            recent = st.outbox.recent(ANSWER_MS)   # the store is read on the event loop's thread only (outbox.py)
            if recent:
                rows = await run_in_threadpool(live_and_sleeping)
                busy = {OB.key_of(s) for s in rows if s.status == "busy"}
                if answer_open(recent, st.outbox.recent(DELIVERY_MS), busy):
                    _touch(settings, "answering")
        except Exception as e:   # never ends the loop; a failed turn records nothing
            log.warning("activity: %s", type(e).__name__)
        await asyncio.sleep(TICK_S)
