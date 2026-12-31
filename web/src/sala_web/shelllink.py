"""A page server's settings about linked machines, and what the page is told of them (api/config).

SALA_SHELL_HOST names the linked machine whose shell the Shell drawer opens (vmtty.py, on both machines). It is the
drawer's switch and no other terminal's.
SALA_VM_TERMINAL_HOSTS (comma list) names the linked machines whose sessions get the full terminal in their Terminal
view, in place of the text one. Each must be in SALA_VM_CHAT_HOSTS too; a machine added later is not included by itself.
SALA_NO_OWN_SESSIONS hides the cards that count only this server.
All are off unless set, and then nothing changes."""

from __future__ import annotations

from . import vmhosts as VM
from .config import sala_setting

HOST_ENV = "SALA_SHELL_HOST"
TERMINALS_ENV = "SALA_VM_TERMINAL_HOSTS"
NO_OWN_ENV = "SALA_NO_OWN_SESSIONS"


def shell_host() -> str:
    return sala_setting(HOST_ENV).strip()


def terminal_hosts() -> set[str]:
    return {x.strip() for x in sala_setting(TERMINALS_ENV).split(",") if x.strip()} & VM.chat_names()


def page_config() -> dict:
    """What api/config adds; no key for a setting that is off."""
    out: dict = {}
    if host := shell_host():
        out["shellHost"] = host
    if hosts := terminal_hosts():
        out["vmTerminalHosts"] = sorted(hosts)
    if sala_setting(NO_OWN_ENV).strip().lower() in ("1", "true", "on", "yes"):
        out["noOwnSessions"] = True
    return out
