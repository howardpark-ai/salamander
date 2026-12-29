"""Phone notifications for sessions on another machine (docs/spec/notifications.md, *Sessions on another machine*). Both
ends of one read.

THE FAR END (Reader): GET /api/push/events answers the replies there that ring under the notifier's own rule
(notify.Notifier._reply_events), the newest of
each conversation, with ids, times and the words a notification shows. What is remembered between asks is in memory: the
read writes nothing, and after a
restart it answers the last MAX_AGE_S again, which the asking side knows by their ids.

THIS END (Watch): SALA_PUSH_VMS_FILE names a JSON file, read at every tick:

    {"vms": [{"name": "vm-a", "url": "http://127.0.0.1:18443", "key_file": "/path/vm-a.key"}]}

The url is the local end of a forward to that machine's sala-web, on loopback only (the key goes over plain HTTP);
key_file holds that machine's peer key
(peer_guard.py). Each machine is asked by its own task, so one that is slow or gone holds nothing else back. The push
key and the subscriptions stay here.

What a machine answers is not trusted: size, count and length are limited, only the fields below are copied, and no
address of its is used."""

from __future__ import annotations

import asyncio
import http.client
import ipaddress
import json
import logging
import re
import socket
import threading
import time
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool

from . import chatturns as CT
from . import notify as NF
from . import webpush as WP
from .config import sala_setting
from .peer_guard import HEADER

log = logging.getLogger("sala_web.vmpush")

FILE_ENV = "SALA_PUSH_VMS_FILE"
ROUTE = "/api/push/events"
MODES = ("chat", "mine", "all", "off")  # SALA_PUSH_REPLIES, the asking side's
SECONDS = 5.0  # the whole of one ask
BYTES = 256 << 10
MAX_VMS = 8
MAX_EVENTS = 200
WHO_MAX = 80
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
_ID = re.compile(r"[A-Za-z0-9._:-]{1,128}")
_ADDRESS = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://\S*|www\.\S*|<[^<>]*>")


# ── the far end ──────────────────────────────────────────────────────────────
class Reader:
    def __init__(self, settings, now=time.time):
        self.settings, self.now = settings, now
        self._lock = threading.Lock()
        self._kept: dict[
            str, tuple[NF.Notifier, dict, dict]
        ] = {}  # replies mode -> (its notifier, that one's state, tag -> the newest event)

    def events(self, mode: str) -> list[dict]:
        with self._lock:
            now = self.now()
            if mode not in self._kept:
                store = WP.Store(self.settings.state_dir)     # the read sends nothing and asks no page
                notifier = NF.Notifier(self.settings, store, NF.Presence(), now=self.now, grace=0)
                self._kept[mode] = (notifier, {"since": now - NF.MAX_AGE_S, "done": {}}, {})
            notifier, state, newest = self._kept[mode]
            prefs = NF.Prefs(yourmove=False, replies=mode, scheduled=True, preview="line", quiet=None)
            for e in notifier._reply_events(state, prefs):
                newest.pop(e["tag"], None)
                newest[e["tag"]] = {
                    "id": e["key"],
                    "kind": e["kind"],
                    "agent": e["tag"].partition(":")[2],
                    "chat": e["url"].partition("#")[0] == "chat",
                    "message": e.get("id"),
                    "who": e["who"],
                    "line": e["line"],
                    "ts": e["read"][2] if "read" in e else int(now * 1000),
                }
            for tag, e in list(newest.items()):
                if e["ts"] < (now - NF.MAX_AGE_S) * 1000:
                    del newest[tag]
            return list(newest.values())[-MAX_EVENTS:]


# ── this end ─────────────────────────────────────────────────────────────────
class VM(NamedTuple):
    name: str
    host: str
    port: int
    key_file: str


def _vm(x: object) -> VM | None:
    if not isinstance(x, dict):
        return None
    name, url, key = (x.get(k) for k in ("name", "url", "key_file"))
    if not (isinstance(name, str) and _NAME.fullmatch(name) and isinstance(url, str) and isinstance(key, str)):
        return None
    try:
        at = urlsplit(url)
        port, host = at.port, at.hostname or ""
        loopback = host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return None
    if at.scheme != "http" or not loopback or port is None or at.path not in ("", "/") or at.query or at.username:
        return None
    return VM(name, host, port, key)


def configured() -> list[VM]:
    """The machines of SALA_PUSH_VMS_FILE, read now; [] when it is unset, unreadable or not of the shape above."""
    path = sala_setting(FILE_ENV).strip()
    if not path:
        return []
    try:
        got = json.loads(Path(path).expanduser().read_text())["vms"]
        found = [v for v in map(_vm, got[:MAX_VMS]) if v]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        log.warning("%s cannot be read as a list of machines", FILE_ENV)
        return []
    return list({v.name: v for v in found}.values())


def _words(v: object, limit: int) -> str:
    """Their text as one plain line: no address, tag or character that is not printed."""
    if not isinstance(v, str):
        return ""
    v = _ADDRESS.sub("", v[: limit * 4])
    return CT._clip("".join(c for c in v if c.isprintable() or c.isspace()), limit)


def clean(doc: object) -> list[dict]:
    got = doc.get("events") if isinstance(doc, dict) else None
    if not isinstance(got, list):
        raise ValueError("shape")
    out = []
    for x in got[:MAX_EVENTS]:
        if not isinstance(x, dict):
            continue
        key, agent, message, ts, kind = (x.get(k) for k in ("id", "agent", "message", "ts", "kind"))
        line = _words(x.get("line"), NF.LINE_MAX)
        if not (
            isinstance(key, str)
            and _ID.fullmatch(key)
            and isinstance(agent, str)
            and _ID.fullmatch(agent)
            and kind in ("reply", "scheduled")
            and type(ts) is int
            and 0 < ts < 1 << 53
            and line
        ):
            continue
        out.append(
            {
                "id": key,
                "agent": agent,
                "chat": x.get("chat") is True,
                "kind": kind,
                "ts": ts,
                "line": line,
                "who": _words(x.get("who"), WHO_MAX),
                "message": message if isinstance(message, str) and _ID.fullmatch(message) else None,
            }
        )
    return out


def fetch(vm: VM, mode: str) -> list[dict]:
    """One ask. Blocking, SECONDS at most. Raises for anything but a good answer."""
    key = Path(vm.key_file).expanduser().read_text().strip()
    if not key:
        raise ValueError("no key")
    conn = http.client.HTTPConnection(
        vm.host, vm.port, timeout=SECONDS
    )  # follows no redirect and reads no proxy setting
    timer = None
    try:
        conn.connect()
        timer = threading.Timer(SECONDS, socket.socket.shutdown, (conn.sock, socket.SHUT_RDWR))  # a trickle ends too
        timer.daemon = True
        timer.start()
        conn.request(
            "GET",
            f"{ROUTE}?replies={mode}",
            headers={HEADER: key, "Accept-Encoding": "identity", "Connection": "close"},
        )
        answer = conn.getresponse()
        if answer.status != 200:
            raise ValueError("status")
        raw = answer.read(BYTES + 1)
        if len(raw) > BYTES:
            raise ValueError("size")
        return clean(json.loads(raw))
    finally:
        if timer is not None:
            timer.cancel()
        conn.close()


class Watch:
    """The asks in flight and each machine's last answer."""

    def __init__(self):
        self._tasks: dict[str, asyncio.Task] = {}
        self._latest: dict[str, list[dict]] = {}
        self._down: set[str] = set()

    async def _load(self, vm: VM, mode: str) -> None:
        try:
            self._latest[vm.name] = await run_in_threadpool(fetch, vm, mode)
        except Exception as e:  # only the type is said: an error's text could hold what was sent
            if vm.name not in self._down:
                self._down.add(vm.name)
                log.warning("push: no events from %s: %s", vm.name, type(e).__name__)
            return
        self._down.discard(vm.name)

    def poll(self, mode: str) -> dict[str, list[dict]]:
        """Starts an ask of every machine that has none out, and gives each one's last answer without waiting: {name:
        events}."""
        vms = configured()
        for vm in vms:
            task = self._tasks.get(vm.name)
            if task is None or task.done():
                self._tasks[vm.name] = asyncio.create_task(self._load(vm, mode))
        return {vm.name: self._latest.get(vm.name, []) for vm in vms}

    def stop(self) -> None:
        for task in self._tasks.values():
            task.cancel()
