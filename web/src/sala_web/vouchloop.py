"""The said-vouch loop, moved out of app.py's create_app: the owner's typed messages in the front agents' transcripts, told to the board (vouch.py).

`vouch_loop(st, settings)` takes the shared state as `st`. The lifespan in app.py starts it as a task and stops it by `st.shutting_down` and
`st.vouch_stop`. The helpers `_vouch_path` and `_vouch_targets` moved with it as they were, except that they take `st` and `settings` as arguments.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

from starlette.concurrency import run_in_threadpool

from . import sessions as S
from . import transcript as TR
from . import vouch as VCH
from .apphelpers import log
from .config import said_vouch


def _vouch_path(st, settings, s: S.Session) -> Path | None:
    key = (s.cwd, s.session_id)
    path = st.vouch_paths.get(key)
    if path is None or not path.is_file():
        path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)   # a miss globs every project folder
        if len(st.vouch_paths) > 500:
            st.vouch_paths.clear()
        if path:
            st.vouch_paths[key] = path
    return path


def _vouch_targets(st, settings, r: dict, roster: dict) -> list[VCH.Target]:
    live = S.read_live_sessions(settings)
    S.attach_agent_ids(live, S.load_agent_rows(settings.sala_state_dir / "sessions.json"))
    return VCH.front_targets(live, r, lambda s: _vouch_path(st, settings, s), roster)


def _vouch_cycle(st, settings, r: dict, roster: dict) -> None:
    st.vouching.cycle(_vouch_targets(st, settings, r, roster))


async def vouch_loop(st, settings) -> None:
    """Said-vouch (vouch.py): the owner's typed messages in the front agents' transcripts, told to the board. Never raises, never blocks the loop."""
    while not st.shutting_down.is_set():
        try:
            if said_vouch() and time.monotonic() >= st.vouching.wait_until:
                r = await st.roles.get()
                roster = await st.roster.get()
                await run_in_threadpool(_vouch_cycle, st, settings, r, roster)
        except Exception as e:
            log.warning("said-vouch: %s", type(e).__name__)
        try:
            await asyncio.wait_for(st.vouch_stop.wait(), VCH.CYCLE_S)
        except asyncio.TimeoutError:
            pass
