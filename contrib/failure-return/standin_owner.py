#!/usr/bin/env python3
"""A stand-in for stackshot's owner record server, for a rehearsal on throwaway machines (rehearse.sh).

Serves the two routes stackshot's client.py uses for the owner record, GET /client/owners and POST /client/owner, with
`Authorization: Bearer <token>`. The records and every rule on them are stackshot's own stackshot/fleet/owners.py, loaded
from --owners with a stub for its config, so no stackshot config is read. Every other path is 404. Plain HTTP and made-up
tokens only: one per machine, in <state>.token-<machine> (0600), kept across restarts and never printed.
"""
from __future__ import annotations

import argparse
import hmac
import importlib.util
import ipaddress
import json
import os
import secrets
import signal
import sys
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BODY_MAX = 65536


def load_owners(source: Path, state: Path):
    """stackshot's owners.py, its records kept in `state`."""
    def where(*parts: str) -> Path:
        if not parts:
            return state.parent
        return state if parts == ("owners.json",) else state.with_name(f"{state.name}.lock")

    for name in ("stackshot", "stackshot.core", "stackshot.core.config", "stackshot.core.flock"):
        sys.modules[name] = types.ModuleType(name)
    sys.modules["stackshot.core.config"].state = where
    sys.modules["stackshot.core"].config = sys.modules["stackshot.core.config"]
    flock = source.with_name("flock.py")
    spec = importlib.util.spec_from_file_location("stackshot.core.flock", flock)
    real = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(real)
    sys.modules["stackshot.core"].flock = sys.modules["stackshot.core.flock"] = real
    spec = importlib.util.spec_from_file_location("standin_owners", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def token(path: Path) -> str:
    """The token in `path`, made there first when there is none."""
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return path.read_text(encoding="ascii").strip()
    value = "standin-" + secrets.token_hex(32)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(value + "\n")
    return value


def handler(owners, tokens: dict[str, str]):
    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def reply(self, status: int, body) -> None:
            raw = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def machine(self) -> str:
            """The machine the call's token belongs to; "" after answering 401."""
            auth = self.headers.get("Authorization", "")
            given = auth[7:].strip().encode("utf-8", "replace") if auth[:7].lower() == "bearer " else b""
            found = next((m for m, t in tokens.items() if hmac.compare_digest(given, t.encode())), "")
            if not found:
                self.reply(401, {"error": "a machine token is required"})
            return found

        def do_GET(self) -> None:
            if not (machine := self.machine()):
                return
            if self.path != "/client/" + owners.READ:
                return self.reply(404, {"error": "the stand-in serves the owner record only"})
            self.reply(*owners.listing(machine))

        def do_POST(self) -> None:
            if not (machine := self.machine()):
                return
            if self.path != "/client/" + owners.VERB:
                return self.reply(404, {"error": "the stand-in serves the owner record only"})
            try:
                size = int(self.headers.get("Content-Length", ""))
                body = json.loads(self.rfile.read(size)) if 0 <= size <= BODY_MAX else None
            except (ValueError, RecursionError):
                body = None
            if not isinstance(body, dict):
                return self.reply(400, {"error": "the body is a JSON object"})
            self.reply(*owners.change(machine, body, set(tokens)))

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description="stand-in owner record server for a rehearsal")
    ap.add_argument("--bind", required=True, help="one IPv4 address of this machine")
    ap.add_argument("--port", required=True, type=int)
    ap.add_argument("--state", required=True, type=Path, help="the records file; tokens and the pid file go beside it")
    ap.add_argument("--machines", required=True, help="the machine names that get a token, comma separated")
    ap.add_argument("--owners", required=True, type=Path, help="stackshot's fleet/owners.py, with its core/flock.py copied beside it")
    args = ap.parse_args()

    address = ipaddress.ip_address(args.bind)
    if address.version != 4 or address.is_unspecified:
        sys.exit("--bind takes one IPv4 address of this machine, never 0.0.0.0")
    state = args.state.resolve()
    owners = load_owners(args.owners.resolve(), state)
    names = [n for n in args.machines.split(",") if n]
    server = ThreadingHTTPServer((args.bind, args.port), handler(owners, {n: token(state.with_name(f"{state.name}.token-{n}")) for n in names}))
    pid = state.with_name(f"{state.name}.pid")
    pid.write_text(f"{os.getpid()}\n", encoding="ascii")

    def stop(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        pid.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
