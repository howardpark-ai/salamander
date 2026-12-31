"""The sessions this machine still holds asleep that run in a linked VM now. Such a copy is not listed, not opened,
not woken and takes no text. Decided from what this machine holds alone, so it stands while the VM answers late or not
at all: the move mark, the names released to that VM (with the never-start list) and the chat session's VM. A peers file
that can not be read leaves the last good list standing. A session awake here is never one of them."""

from __future__ import annotations

from . import moving as MV
from . import peers as PR
from . import sessions as S
from . import vmhosts as VM


def gone(settings, live: list[S.Session] | None = None) -> dict[str, tuple[str, S.Session]]:
    """Conversation id -> (the VM's name in the peers file, the sleeping copy kept here)."""
    linked = {p.label for p in VM.hosts(keep=True)}
    if not linked:
        return {}
    released = VM.released(keep=True)
    home = PR.chat_home(settings.sala_state_dir, keep=True)
    out = {}
    for s in S.read_sleeping_sessions(settings, S.read_live_sessions(settings) if live is None else live):
        mark = MV.vm_of(settings.sleep_dir, s.session_id)
        named = (vm for vm, names in released.items() if s.name.lower() in names)
        there = mark if mark in linked else next(named, None)
        if there is None and home and home.holds(s):
            there = home.peer.label
        if there is not None:
            out[s.session_id] = (there, s)
    return out


def runs_in(settings, s: S.Session) -> str | None:
    """The VM `s` runs in when it is only the sleeping copy of it, else None: nothing may be typed to it or started
    from it. A linked VM (gone), or one this machine cannot ask, which the move mark alone names (Session.moved_to)."""
    if s.sleeping is None:
        return None
    return s.moved_to or gone(settings).get(s.session_id, (None,))[0]


def said(s: S.Session, vm: str) -> str:
    return f"'{s.name}' runs in {vm} now: the copy kept here takes no text and is not woken"
