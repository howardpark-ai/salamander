"""The settings of a page server with no sessions of its own, and what the page is told of them (api/config).

SALA_SHELL_HOST names the linked machine whose shell the Shell drawer opens (vmtty.py, on both machines). It is the
drawer's switch and no other terminal's.
SALA_NO_OWN_SESSIONS hides the cards that count only this server. Both are off unless set, and then nothing changes."""

from __future__ import annotations

from .config import sala_setting

HOST_ENV = "SALA_SHELL_HOST"
NO_OWN_ENV = "SALA_NO_OWN_SESSIONS"


def shell_host() -> str:
    return sala_setting(HOST_ENV).strip()


def page_config() -> dict:
    """What api/config adds; no key for a setting that is off."""
    out: dict = {}
    if host := shell_host():
        out["shellHost"] = host
    if sala_setting(NO_OWN_ENV).strip().lower() in ("1", "true", "on", "yes"):
        out["noOwnSessions"] = True
    return out
