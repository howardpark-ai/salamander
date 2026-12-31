"""A page server's settings about linked machines, who may use their terminals, and what the page is told (api/config).

SALA_SHELL_HOST names the linked machine whose shell the Shell drawer opens (vmtty.py, on both machines). It is the
drawer's switch and no other terminal's.
SALA_VM_TERMINAL_HOSTS (comma list) names the linked machines whose sessions get the full terminal in their Terminal
view, in place of the text one. Each must be in SALA_VM_CHAT_HOSTS too; a machine added later is not included by itself.
A name in either counts only while this server would open a terminal there: a chat host over a loopback peer.
Both terminals are for one reader, this server's signed-in admin whose address SALA_PEER_ADMIN_EMAIL names (admin()),
and nobody else is told of them.
no_local_shell() says whether this server has no shell of its own: it draws the page for other machines
(SALA_SHELL_HOST or SALA_NO_OWN_SESSIONS is set, or linked machines are configured and it has no sala).
Then no route here opens, types into or attaches a terminal of this machine, none starts or wakes a session
on it, and the proxy's question (GET /api/tty-auth) is refused for the addresses it hands to ttyd
(may_reach_terminal()). The linked machines' terminals and wakes are not touched by it.
All are off unless set, and then nothing changes."""

from __future__ import annotations

import logging
import re
import shutil
from typing import cast
from urllib.parse import unquote

from starlette.requests import HTTPConnection, Request

from . import peers as PR
from . import spawn as SP
from . import vmhosts as VM
from .config import sala_setting
from .peer_guard import admin_address, is_peer

HOST_ENV = "SALA_SHELL_HOST"
TERMINALS_ENV = "SALA_VM_TERMINAL_HOSTS"
NO_OWN_ENV = "SALA_NO_OWN_SESSIONS"
TERMINAL_KEYS = ("shellHost", "vmTerminalHosts")     # of api/config's answer: admin()'s alone

log = logging.getLogger("sala_web")


def _served(name: str) -> bool:
    peer = VM.chat_host(name)
    return peer is not None and peer.loopback


def shell_host() -> str:
    """The machine whose shell the drawer opens, "" for none. Reads the peers file."""
    name = sala_setting(HOST_ENV).strip()
    return name if name and _served(name) else ""


def terminal_hosts() -> set[str]:
    """The machines whose sessions get the full terminal. Reads the peers file."""
    listed = (x.strip() for x in sala_setting(TERMINALS_ENV).split(","))
    return {x for x in listed if x and _served(x)}


def admin(owners, conn: HTTPConnection) -> str | None:
    """The signed-in address of whoever may have a linked machine's terminal here: an admin of this server whose address
    is the one SALA_PEER_ADMIN_EMAIL names, here as on that machine. None for anyone else, and while none is named.
    Blocking."""
    asking = cast(Request, conn)      # the sign-in rules read headers and cookies alone
    if is_peer(conn.scope) or not PR.may_see(owners, asking):
        return None
    user = owners.email_of(asking)
    return user if user and admin_address(user) else None


def has_sala(cmd: list[str]) -> bool:
    """The sala the app would run (spawn.resolve_cmd) is there to run."""
    found = SP.resolve_cmd(cmd)
    return bool(found) and shutil.which(found[0]) is not None


def _linked() -> bool:
    return any(sala_setting(name).strip() for name in (VM.CHAT_ENV, TERMINALS_ENV, VM.FILE_ENV))


def warn_if_unsaid() -> None:
    """One line in the log when linked machines are configured and nobody said whether this one has sessions of its own.
    Reads sala's config."""
    if _linked() and not sala_setting(NO_OWN_ENV).strip():
        log.warning("linked machines are configured and %s is not set: set it to 1 on a server that only draws pages "
                    "for them, to 0 on a machine with sessions of its own", NO_OWN_ENV)


def no_local_shell(settings) -> bool:
    """True on a server that has no shell of its own (the module's first lines). Any doubt about a switch's word counts
    as set. Reads sala's config."""
    no_own = sala_setting(NO_OWN_ENV).strip().lower() not in ("", "0", "false", "off", "no")
    if no_own or sala_setting(HOST_ENV).strip():
        return True
    return _linked() and not has_sala(settings.sala_cmd)


def may_reach_terminal(uris: list[str]) -> bool:
    """True when the request a proxy asks about could be one it hands to this machine's ttyd (/tty and /tty/*, matched
    with no regard to case on the decoded, cleaned path), and in any doubt. `uris` is every X-Forwarded-Uri of the
    question. False only for one path from the root, with no dot step, whose first name is of plain characters and does
    not start with "tty": cleaning such a path leaves that name first, so it cannot become /tty."""
    if len(uris) != 1 or not uris[0].startswith("/"):
        return True
    names = unquote(uris[0].partition("?")[0]).split("/")
    if "." in names or ".." in names:
        return True
    first = next((name for name in names if name), "")
    return not re.fullmatch(r"[A-Za-z0-9._~-]*", first) or first.lower().startswith("tty")


def page_config() -> dict:
    """What api/config adds, before for_reader(); no key for a setting that is off. Reads the peers file."""
    out: dict = {}
    if host := shell_host():
        out["shellHost"] = host
    if hosts := terminal_hosts():
        out["vmTerminalHosts"] = sorted(hosts)
    return out


def for_reader(doc: dict, owners, conn: HTTPConnection) -> dict:
    """api/config's answer as this reader gets it, from the route or a stream: the terminals' keys for admin() alone.
    `doc` is shared between readers and is not changed. Blocking."""
    if not any(key in doc for key in TERMINAL_KEYS) or admin(owners, conn):
        return doc
    return {k: v for k, v in doc.items() if k not in TERMINAL_KEYS}
