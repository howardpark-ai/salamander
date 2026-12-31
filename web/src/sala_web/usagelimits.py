"""The weekly limits where no sign-in is: Claude Code leaves each subscription lane's reading in a small file on the
machine its sessions run on ($XDG_STATE_HOME/usage/<lane>.json), that machine answers GET /api/usage-limits to a peer,
and a server with SALA_USAGE_LIMITS_PEERS set draws its cards from those answers (quota.py). Neither side passes
anything through: the file and each answer are checked and rebuilt, numbers and fixed words only. No error says what a
file or an answer held."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import socket
import stat
import time
from datetime import UTC, datetime
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import owner as OW
from . import swr as SWR
from . import vmhosts as VM
from .config import _state_home, sala_setting
from .peer_guard import is_peer

log = logging.getLogger("sala_web.usagelimits")

PATH = "/api/usage-limits"
PEERS_ENV = "SALA_USAGE_LIMITS_PEERS"  # names from the peers file, comma list: whose readings this server shows
DIR_ENV = "SALA_USAGE_READINGS_DIR"  # where the reading files are; unset: $XDG_STATE_HOME/usage
# a reading's kind -> the label the page knows it by (quota.limit_label)
LABELS = {"five_hour": "Current session", "seven_day": "This week"}
FILE_MAX = 4096  # bytes of one reading file
ANSWER_MAX = 8192  # bytes of a peer's answer
FUTURE_S = 300.0  # a reading time further ahead than this is not believed
ASK_EVERY = 60.0  # one answer of a peer serves every lane and is reused this long
ASK_SECONDS = 10.0


def _number(v: object, low: float, high: float) -> float | None:
    """`v` when it is a number (no bool) within low..high, which NaN and the infinities are not."""
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and low <= v <= high else None


def _time(v: object, latest: float = 1e11) -> int | None:
    """An epoch second, positive and not after `latest`."""
    got = _number(v, 1, latest)
    return None if got is None else int(got)


# ── the answering side ────────────────────────────────────────────────────────
def readings_dir() -> Path:
    path = sala_setting(DIR_ENV).strip()
    return Path(path).expanduser() if path else _state_home() / "usage"


def _document(path: Path) -> dict | None:
    """The JSON object of a small regular file that is no symlink; None for anything else."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                return None
            raw = f.read(FILE_MAX + 1)
        got = json.loads(raw) if len(raw) <= FILE_MAX else None
    except (OSError, ValueError, RecursionError):
        return None
    return got if isinstance(got, dict) else None


def read_lane(folder: Path, lane: str, now: float) -> list[dict]:
    """One lane's entries of the answer from <folder>/<lane>.json: one per time its windows were read at, since "readAt"
    is an entry's. A window past its reset is left out. `lane` is one of this app's own, never a name from outside."""
    doc = _document(folder / f"{lane}.json")
    if doc is None or doc.get("lane") != lane:
        return []
    entries: dict[int, list[dict]] = {}
    for kind in LABELS:
        got = doc.get(kind)
        if not isinstance(got, dict):
            continue
        percent = _number(got.get("used_percentage"), 0, 100)
        resets, read = _time(got.get("resets_at")), _time(got.get("read_at", doc.get("read_at")), now + FUTURE_S)
        if percent is None or resets is None or resets <= now or read is None:
            continue
        entries.setdefault(read, []).append({"kind": kind, "percent": percent, "resetsAt": resets})
    return [{"lane": lane, "readAt": read, "limits": limits} for read, limits in entries.items()]


def answer(folder: Path, lanes, now: float) -> dict:
    """The route's whole body. Only <lane>.json of each of `lanes` is opened; the folder is never listed."""
    return {"lanes": [entry for lane in lanes for entry in read_lane(folder, lane, now)]}


def routes(lanes) -> list[Route]:
    async def usage_limits(request: Request) -> Response:
        if not is_peer(request.scope):  # a browser, the owner's too: this is the peer link's alone
            return OW.refusal()
        if request.scope.get("query_string"):
            return Response(status_code=403)
        body = await run_in_threadpool(answer, readings_dir(), list(lanes), time.time())
        return JSONResponse(body, headers={"Cache-Control": "no-store"})

    return [Route(PATH, usage_limits)]


# ── the page server's side ────────────────────────────────────────────────────
def peer_names() -> list[str]:
    """The names of PEERS_ENV; empty: this server reads its own sign-ins as ever."""
    return list(dict.fromkeys(x for x in re.split(r"[\s,]+", sala_setting(PEERS_ENV).strip()) if x))


def checked(doc: object, lanes, now: float) -> dict[str, list[tuple[int, dict]]]:
    """{lane: [(read at, limit)]} of what a peer answered, as strictly as the file is read; whatever does not fit is
    left out. A lane comes once per read time; of a kind given twice the newer is taken."""
    out: dict[str, dict[str, tuple[int, dict]]] = {}
    rows = doc.get("lanes") if isinstance(doc, dict) else None
    for row in rows[:16] if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        lane, read, given = row.get("lane"), _time(row.get("readAt"), now + FUTURE_S), row.get("limits")
        if not isinstance(lane, str) or lane not in lanes or read is None or not isinstance(given, list):
            continue
        for lim in given[:8]:
            if not isinstance(lim, dict) or not isinstance(kind := lim.get("kind"), str) or kind not in LABELS:
                continue
            percent, resets = _number(lim.get("percent"), 0, 100), _time(lim.get("resetsAt"))
            held = out.get(lane, {}).get(kind)
            if percent is not None and resets is not None and (held is None or read > held[0]):
                out.setdefault(lane, {})[kind] = (read, {"kind": kind, "percent": percent, "resetsAt": resets})
    return {lane: [kinds[k] for k in LABELS if k in kinds] for lane, kinds in out.items()}


def _iso(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _reset(limit: dict) -> float | None:
    """When a saved limit's window ends; None when it says no readable time."""
    try:
        return datetime.fromisoformat(limit["resetsAt"]).timestamp()
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def _passed(limit: dict, now: float) -> bool:
    """The limit's window has reset since it was read, or nothing says when it does: its figure says nothing now."""
    reset = _reset(limit)
    return reset is None or reset <= now


def _read_at(limits: list[dict], now: float) -> int | None:
    """An answer's time: the oldest reading among the figures shown, else the newest reading."""
    shown = [x["readAt"] for x in limits if not _passed(x, now) and x.get("percent") is not None]
    return min(shown) if shown else max((x["readAt"] for x in limits), default=None)


def _newest(*answers: dict | None, now: float) -> list[dict]:
    """One limit per label out of saved answers: the one read last (a limit's "readAt", else its answer's "fetchedAt";
    both ms), at one read time the one that resets later,
    and one that says its reset over one that does not. A saved limit of another label (from the sign-in's
    answer: a model's week) stays only until it resets."""
    best: dict[str, tuple[tuple[bool, int, float], dict]] = {}
    for a in answers:
        for lim in (a or {}).get("limits") or []:
            if not isinstance(lim, dict) or not isinstance(label := lim.get("label"), str):
                continue
            read = lim.get("readAt", (a or {}).get("fetchedAt"))
            if not isinstance(read, int) or (label not in LABELS.values() and _passed(lim, now)):
                continue
            reset = _reset(lim)
            rank = (reset is not None, read, reset or 0.0)
            if label not in best or rank > best[label][0]:
                best[label] = (rank, {**lim, "readAt": read})
    order = list(LABELS.values())
    return sorted(
        (lim for _, lim in best.values()), key=lambda x: order.index(x["label"]) if x["label"] in order else len(order)
    )


class PeerReadings:
    """The peers' readings merged into each lane's saved answer (`stores`, quota.py's Revalidating per lane, so a
    restart or a peer that is away still shows the last one). Each peer is asked on its own and its answer taken as it
    lands: one that is away, slow, older or answers badly holds back and empties nothing of another's. No caller waits
    for an answer unless it asks to (`wait`)."""

    def __init__(self, stores: dict[str, SWR.Revalidating]):
        self.stores = stores
        self._tasks: dict[str, asyncio.Task] = {}
        self._asked: dict[str, float] = {}  # peer -> monotonic time of the last ask
        self._heard: set[str] = set()  # the peers an ask of which has ended, however it ended
        self._lock = asyncio.Lock()  # one merge and save at a time: an older one is never written over a newer

    def poll(self, names: list[str]) -> None:
        """An ask started for each named peer that is due. A name nobody knows, and this machine's own, is skipped."""
        own = socket.gethostname().split(".")[0].lower()
        for name in names:
            last, task = self._asked.get(name), self._tasks.get(name)
            if name == own or (task and not task.done()) or (last is not None and time.monotonic() - last < ASK_EVERY):
                continue
            if peer := VM.host(name):
                self._asked[name] = time.monotonic()
                self._tasks[name] = asyncio.get_running_loop().create_task(self._one(name, peer))

    def running(self) -> list[asyncio.Task]:
        return [t for t in self._tasks.values() if not t.done()]

    @property
    def waiting_first(self) -> bool:
        """An ask runs of a peer that has not been heard from yet."""
        return any(not t.done() and name not in self._heard for name, t in self._tasks.items())

    async def wait(self) -> None:
        if tasks := self.running():
            await asyncio.wait(tasks)

    async def _one(self, name: str, peer) -> None:
        from . import peers as PR  # peers.py reads the session modules, which read quota.py

        try:
            status, doc = await asyncio.to_thread(PR.ask, peer, "GET", PATH, ASK_SECONDS, ANSWER_MAX)
            if status == 200:
                await self._take(checked(doc, self.stores, time.time()))
        except Exception as e:  # never str(e): it could carry what the peer sent
            log.debug("no usage reading from peer %s (%s)", name, type(e).__name__)
        finally:
            self._heard.add(name)

    async def _take(self, got: dict[str, list[tuple[int, dict]]]) -> None:
        async with self._lock:
            for lane, limits in got.items():
                store = self.stores[lane]
                new = {
                    "limits": [
                        {
                            "label": LABELS[x["kind"]],
                            "percent": x["percent"],
                            "severity": "normal",
                            "resetsAt": _iso(x["resetsAt"]),
                            "readAt": read * 1000,
                        }
                        for read, x in limits
                    ]
                }
                merged = _newest(store.state, store.saved(), new, now=time.time())
                if merged and merged != store.state.get("limits"):
                    plan = store.state.get("plan")
                    await store.put(
                        {
                            "lane": lane,
                            "limits": merged,
                            "fetchedAt": _read_at(merged, time.time()),
                            **({"plan": plan} if plan else {}),
                        }
                    )

    def view(self, lane: str, now: float) -> dict:
        """A lane's answer for the page. Each limit carries its own "readAt" (ms). A limit past its reset gives no
        figure, and the five hour window's row goes with it; "fetchedAt" is the oldest reading among the figures shown;
        a lane nobody has given a reading of has no limits and no time."""
        state = self.stores[lane].state
        limits = []
        for lim in _newest(state, now=now):
            passed = _passed(lim, now)
            if passed and lim["label"] == LABELS["five_hour"]:
                continue
            if passed:
                lim["percent"] = None
            limits.append({**lim, "severity": "normal"})
        out = {
            "lane": lane,
            "limits": limits,
            "fetchedAt": _read_at(limits, now),
            "peer": True,
        }
        if state.get("plan"):
            out["plan"] = state["plan"]
        if self.running():
            out["refreshing"] = True  # the page asks again shortly
            if not limits and self.waiting_first:
                out["pending"] = True
        return out
