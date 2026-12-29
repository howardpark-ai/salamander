#!/usr/bin/env python3
"""Is NAME free on the other machine VM of SALA_PEERS_FILE? Asked by `salamander sleep NAME --for-move VM` (lib/sleep.sh).

    python3 -I peernames.py PEERS_FILE VM NAME

Exit 0: free. Exit 1, one line on stdout: not free, no such VM, or the VM could not be asked (no answer is never "free").
The request is the peers list sala-web reads (web/src/sala_web/peers.py, GET /api/sessions, sleeping sessions included),
with the same pinned certificate and peer key. Standard library only: this runs without sala-web's environment."""

from __future__ import annotations

import http.client
import json
import ssl
import sys
from pathlib import Path
from urllib.parse import urlsplit


def why(peers_file: str, vm: str, name: str) -> str | None:
    try:
        peers = {p["name"]: p for p in json.loads(Path(peers_file).expanduser().read_text())["peers"]}
    except (OSError, ValueError, KeyError, TypeError):
        return "no list of VMs can be read (SALA_PEERS_FILE)"
    if vm not in peers:
        return f"unknown VM '{vm}' (SALA_PEERS_FILE names: {', '.join(sorted(peers)) or 'none'})"
    try:
        p = peers[vm]
        at = urlsplit(p["url"])
        key = Path(p["key_file"]).expanduser().read_text().strip()
        pin = ssl.PEM_cert_to_DER_cert(Path(p["cert_file"]).expanduser().read_text().strip())
        if at.scheme != "https" or not key:
            raise ValueError("not an https peer with a key")
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE  # the pin below is the check, before a byte of the request
        conn = http.client.HTTPSConnection(at.hostname, at.port, context=ctx, timeout=10)
        try:
            conn.connect()
            if conn.sock.getpeercert(binary_form=True) != pin:
                raise ValueError("another certificate")
            conn.request("GET", "/api/sessions", headers={"X-Sala-Peer-Key": key, "Connection": "close"})
            r = conn.getresponse()
            if r.status != 200:
                raise ValueError(f"status {r.status}")
            names = {s["name"] for g in json.loads(r.read(2 << 20))["groups"] for s in g["sessions"]}
        finally:
            conn.close()
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as e:
        return f"the VM '{vm}' could not be asked for its session names ({type(e).__name__})"
    return f"the name '{name}' is taken in the VM '{vm}'" if name in names else None


if __name__ == "__main__":
    reason = why(*sys.argv[1:4])
    if reason:
        print(reason)
        sys.exit(1)
