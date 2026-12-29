#!/usr/bin/env python3
"""One ssh connection, through a jump host, that forwards a local port to each peer's listener (web/docs/spec/peers.md). Nothing else.

It reads the same file as sala-web (SALA_PEERS_FILE, else the first argument that is not a flag):

    {"forward": {"jump": "user@jump.example.test", "key": "/path/forward.key"},
     "peers": [{"name": "vm-a", "url": "https://127.0.0.1:18443", "forward": "192.0.2.10:8443", "key_file": "...", "cert_file": "..."}]}

A peer with "forward" is reached at its url's local port; the jump host must already be in known_hosts. With no "forward" section, or no peer that
has one, there is nothing to do (a machine that reaches its peers directly).

  peer-forward.py [peers.json]                        run the forward in the foreground (sala-peer-forward.service)
  peer-forward.py [peers.json] --authorized-key PUB   print the jump host's authorized_keys line for the public key in PUB, and change nothing
  peer-forward.py [peers.json] --sshd-config ACCOUNT  print the jump host's sshd_config block for the forward's own account, and change nothing
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

_TARGET = re.compile(r"(\[[0-9A-Fa-f:]+\]|[A-Za-z0-9][A-Za-z0-9.-]*):([0-9]{1,5})")
_JUMP = re.compile(r"[A-Za-z_][A-Za-z0-9._-]*@[A-Za-z0-9][A-Za-z0-9.-]*")
_ACCOUNT = re.compile(r"[a-z_][a-z0-9_-]{0,31}")
KEYS_FILE = "/etc/ssh/sala-peer-forward.keys"  # root's file, so the account cannot change what its key may do


def settings_file(args: list[str]) -> Path:
    path = args[0] if args else os.environ.get("SALA_PEERS_FILE", "")
    if not path:
        config = Path(os.environ.get("SALA_CONFIG") or "~/.config/salamander/config").expanduser()
        lines = config.read_text().splitlines() if config.is_file() else []
        found = [line.split("=", 1)[1].strip().strip("\"'") for line in lines if line.startswith("SALA_PEERS_FILE=")]
        path = found[-1] if found else ""
    if not path:
        raise SystemExit("peer-forward: SALA_PEERS_FILE is not set and no file was named")
    return Path(path).expanduser()


def forwards(doc: dict) -> list[tuple[int, str]]:
    """(local port, address:port behind the jump host) for every peer that has one."""
    out = []
    for peer in doc.get("peers", []):
        target = peer.get("forward")
        if target is None:
            continue
        url = urlsplit(peer.get("url", ""))
        if not (isinstance(target, str) and _TARGET.fullmatch(target)) or url.hostname != "127.0.0.1" or not url.port:
            raise SystemExit(
                'peer-forward: a peer with "forward" needs address:port there and a url of https://127.0.0.1:<port>'
            )
        out.append((url.port, target))
    return out


def ssh_command(doc: dict) -> list[str]:
    via, pairs = doc.get("forward") or {}, forwards(doc)
    jump, key = via.get("jump", ""), via.get("key", "")
    if not pairs or not (isinstance(jump, str) and _JUMP.fullmatch(jump) and isinstance(key, str) and key):
        raise SystemExit(
            'peer-forward: the file needs "forward": {"jump": "user@host", "key": path} and a peer with "forward"'
        )
    argv = ["ssh", "-F", "/dev/null", "-N", "-T", "-i", os.path.expanduser(key)]
    for option in (
        "BatchMode=yes",
        "IdentitiesOnly=yes",
        "IdentityAgent=none",
        "StrictHostKeyChecking=yes",
        "ExitOnForwardFailure=yes",
        "ConnectTimeout=10",
        "ServerAliveInterval=15",
        "ServerAliveCountMax=3",
    ):
        argv += ["-o", option]
    for port, target in pairs:
        argv += ["-L", f"127.0.0.1:{port}:{target}"]
    return [*argv, "--", jump]


def authorized_line(doc: dict, public_key: str) -> str:
    """The line that lets the key forward to those addresses and do nothing else: no command, no shell, no forward back."""
    parts = public_key.split()
    if (
        len(parts) < 2
        or not re.fullmatch(r"(ssh|ecdsa|sk)-[A-Za-z0-9@.-]+", parts[0])
        or not re.fullmatch(r"[A-Za-z0-9+/=]+", parts[1])
    ):
        raise SystemExit("peer-forward: not a public key")
    targets = sorted({target for _, target in forwards(doc)})
    if not targets:
        raise SystemExit('peer-forward: no peer has "forward"')
    opens = ",".join(f'permitopen="{t}"' for t in targets)
    # restrict takes a shell's trimmings but still runs commands, and port-forwarding also allows a listener on the far side: both are closed here
    return f'restrict,port-forwarding,{opens},permitlisten="127.0.0.1:1",command="/bin/false" {parts[0]} {parts[1]} sala-peer-forward'


def sshd_config(doc: dict, account: str) -> str:
    """The jump host's block for an account that holds the forwarding key and nothing else. No authorized_keys option stops a listener
    on a unix socket there, so that is closed here, with every session and every other forward."""
    if not _ACCOUNT.fullmatch(account) or account == "root":
        raise SystemExit("peer-forward: --sshd-config takes the name of the forward's own account, never root")
    targets = sorted({target for _, target in forwards(doc)})
    if not targets:
        raise SystemExit('peer-forward: no peer has "forward"')
    lines = [
        f"AuthorizedKeysFile {KEYS_FILE}",
        "AuthenticationMethods publickey",
        "PasswordAuthentication no",
        "KbdInteractiveAuthentication no",
        "AllowTcpForwarding local",
        f"PermitOpen {' '.join(targets)}",
        "PermitListen none",
        "AllowStreamLocalForwarding no",
        "AllowAgentForwarding no",
        "X11Forwarding no",
        "PermitTunnel no",
        "GatewayPorts no",
        "PermitTTY no",
        "PermitUserRC no",
        "MaxSessions 0",  # no shell, command or subsystem; forwarding still works
        "ForceCommand /bin/false",
    ]
    return "\n".join([f"Match User {account}", *(f"    {line}" for line in lines), "Match all", ""])


def main(argv: list[str]) -> None:
    public = account = None
    if "--sshd-config" in argv:
        i = argv.index("--sshd-config")
        if i + 1 >= len(argv):
            raise SystemExit("peer-forward: --sshd-config takes the account's name")
        account, argv = argv[i + 1], argv[:i] + argv[i + 2 :]
    if "--authorized-key" in argv:
        i = argv.index("--authorized-key")
        if i + 1 >= len(argv):
            raise SystemExit("peer-forward: --authorized-key takes the public key file")
        public, argv = argv[i + 1], argv[:i] + argv[i + 2 :]
    doc = json.loads(settings_file(argv).read_text())
    if public is not None:
        print(authorized_line(doc, Path(public).read_text()))
        return
    if account is not None:
        print(sshd_config(doc, account), end="")
        return
    command = ssh_command(doc)
    os.execvp(command[0], command)


if __name__ == "__main__":
    main(sys.argv[1:])
