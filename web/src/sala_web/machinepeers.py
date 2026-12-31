"""Another host's machine readings over the peer link: a host answers GET /api/machine-readings to a peer with its own
readings file cut to fixed fields, and a server with SALA_MACHINE_READINGS_PEERS set merges those answers into its
Machines tab (machines.py), the newer `read_at` of each machine winning. An answer is checked as the local file is. No
error says what a file or an answer held."""

from __future__ import annotations

import asyncio
import logging
import re
import socket
import time

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import machines as MCH
from . import owner as OW
from . import vmhosts as VM
from .config import sala_setting
from .peer_guard import is_peer

log = logging.getLogger("sala_web.machinepeers")

PATH = "/api/machine-readings"
PEERS_ENV = "SALA_MACHINE_READINGS_PEERS"  # names from the peers file, comma list
ANSWER_MAX = 2 * 1024 * 1024  # bytes of a peer's answer; a collector's file stays under 1 MiB
ASK_EVERY = 60.0
ASK_SECONDS = 10.0


def answer(path, now: float) -> dict | None:
    """This host's own file, rebuilt from what passed its checks; None with no readable file."""
    got = MCH.read_readings(path, now) if path is not None else None
    if got is None:
        return None
    return {
        "schema": 1,
        "written": got.written,
        "machines": {
            name: {"read_at": r.read_at, "last_seen": r.last_seen, "online": r.online, "versions": r.versions,
                   "points": r.points, "why": r.why}
            for name, r in got.by_name.items()
        },
    }


def routes(settings) -> list[Route]:
    async def machine_readings(request: Request) -> Response:
        if not is_peer(request.scope):  # a browser, the owner's too: this is the peer link's alone
            return OW.refusal()
        if request.scope.get("query_string"):
            return Response(status_code=403)
        body = await run_in_threadpool(answer, settings.machine_readings_file, time.time())
        if body is None:
            return Response(status_code=404)
        return JSONResponse(body, headers={"Cache-Control": "no-store"})

    return [Route(PATH, machine_readings)]


def peer_names() -> list[str]:
    return list(dict.fromkeys(x for x in re.split(r"[\s,]+", sala_setting(PEERS_ENV).strip()) if x))


class PeerReadings:
    """Each named peer's last good answer, kept in memory. Asks run beside the page and nothing waits for them."""

    def __init__(self) -> None:
        self.docs: dict[str, dict] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._asked: dict[str, float] = {}
        self._heard: set[str] = set()

    def poll(self, names: list[str]) -> list[dict]:
        """Starts an ask of each peer that is due; returns the answers held now."""
        own = socket.gethostname().split(".")[0].lower()
        for name in names:
            last, task = self._asked.get(name), self._tasks.get(name)
            if name == own or (task and not task.done()) or (last is not None and time.monotonic() - last < ASK_EVERY):
                continue
            if peer := VM.host(name):
                self._asked[name] = time.monotonic()
                self._tasks[name] = asyncio.get_running_loop().create_task(self._one(name, peer))
        return [self.docs[n] for n in names if n in self.docs]

    @property
    def waiting_first(self) -> bool:
        """An ask runs of a peer that has not been heard from yet: the page asks again shortly."""
        return any(not t.done() and name not in self._heard for name, t in self._tasks.items())

    async def _one(self, name: str, peer) -> None:
        from . import peers as PR

        try:
            status, doc = await asyncio.to_thread(PR.ask, peer, "GET", PATH, ASK_SECONDS, ANSWER_MAX)
            if status == 200 and MCH.parse_readings(doc, time.time()) is not None:
                self.docs[name] = doc
        except Exception as e:  # never str(e): it could carry what the peer sent
            log.debug("no machine readings from peer %s (%s)", name, type(e).__name__)
        finally:
            self._heard.add(name)
