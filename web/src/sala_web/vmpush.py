"""Phone notifications for sessions on another machine (the repository's docs/web-proxy.md, *The events key*).
Both ends of one read.

THE FAR END (Reader): GET /api/push/events says that a reply came, in which session, when, whether it is urgent and
whether it was opened there since, for each reply there of a session that is no throwaway (throwaway.py) that
rings under the notifier's own rule (notify.Notifier._reply_events), the newest of each conversation. No word of a
reply is in it, and no title but the session's name. Only the events key opens it (peer_guard.py). What is remembered
between asks is in memory: the read writes nothing, and after a restart it answers the last MAX_AGE_S again, which the
asking side knows by their ids.

THIS END (Watch): SALA_PUSH_VMS_FILE names a JSON file, read at every tick:

    {"vms": [{"name": "vm-a", "url": "https://127.0.0.1:18443", "key_file": "/path/vm-a.key",
              "cert_file": "/path/vm-a.crt"}]}

The url is the local end of a forward to that machine's sala-web or web server: https, on loopback only. It names the
one certificate accepted (cert_file), compared before the key is sent. key_file holds that
machine's events key, its own, in a file closed to other accounts: a machine with no key, with a key file open to others
or with another's key is not asked.
Each machine is asked by its own task, so one that is slow or gone holds nothing else back.
The push key and the subscriptions stay here, and the notification's words are composed here.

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
import ssl
import threading
import time
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool

from . import notify as NF
from . import throwaway as TW
from . import webpush as WP
from .config import sala_setting
from .peer_guard import HEADER, private_file

log = logging.getLogger("sala_web.vmpush")

FILE_ENV = "SALA_PUSH_VMS_FILE"
ROUTE = "/api/push/events"
MODES = ("chat", "mine", "all", "off")  # SALA_PUSH_REPLIES, the asking side's
SECONDS = 5.0  # the whole of one ask
BYTES = 256 << 10
MAX_VMS = 8
MAX_EVENTS = 200
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
_ID = re.compile(r"[A-Za-z0-9._:-]{1,128}")
# a session name that may be a title: no dot, colon, slash or bracket, so it can never read as an address or a tag
_TITLE = re.compile(r"[\w -]{1,64}")
# True in tests alone: a plain http url would send the key to whatever holds that loopback port
PLAIN_HTTP = False


# ── the far end ──────────────────────────────────────────────────────────────
class Reader:
    def __init__(self, settings, now=time.time, opened_upto=None):
        self.settings, self.now = settings, now
        self.opened_upto = opened_upto or (lambda name, agent_id: 0)      # unread.ReadState.opened_upto
        self._lock = threading.Lock()
        self._kept: dict[
            str, tuple[NF.Notifier, dict, dict]
        ] = {}  # replies mode -> (its notifier, that one's state, tag -> the newest event)

    def events(self, mode: str) -> list[dict]:
        with self._lock:
            now = self.now()
            if mode not in self._kept:
                store = WP.Store(self.settings.state_dir)  # the read sends nothing and asks no page
                notifier = NF.Notifier(self.settings, store, NF.Presence(), now=self.now, grace=0)
                self._kept[mode] = (notifier, {"since": now - NF.MAX_AGE_S, "done": {}}, {})
            notifier, state, newest = self._kept[mode]
            prefs = NF.Prefs(yourmove=False, replies=mode, scheduled=True, preview="line", quiet=None)
            for e in notifier._reply_events(state, prefs):
                name, agent_id, ts = e["read"] if "read" in e else ("", None, int(now * 1000))
                if name and TW.check(name)[0]:     # a test session rings no phone
                    continue
                newest.pop(e["tag"], None)
                newest[e["tag"]] = {
                    "id": e["key"],
                    "kind": e["kind"],
                    "agent": e["tag"].partition(":")[2],
                    "chat": e["url"].partition("#")[0] == "chat",
                    "who": name,
                    "ts": ts,
                    "urgent": e.get("urgent", False),
                    "read": (name, agent_id),
                }
            for tag, e in list(newest.items()):
                if e["ts"] < (now - NF.MAX_AGE_S) * 1000:
                    del newest[tag]
            out = []
            for e in list(newest.values())[-MAX_EVENTS:]:
                name, agent_id = e["read"]
                seen = bool(name) and self.opened_upto(name, agent_id) >= e["ts"]     # asked at each read
                out.append({**{k: v for k, v in e.items() if k != "read"}, "seen": seen})
            return out


# ── this end ─────────────────────────────────────────────────────────────────
class VM(NamedTuple):
    label: str  # the file's "name"
    host: str
    port: int
    key_file: str
    cert_file: str = ""  # the pinned certificate of an https url; "" for a test's http one


def _vm(x: object) -> VM | None:
    if not isinstance(x, dict):
        return None
    name, url, key, cert = (x.get(k) for k in ("name", "url", "key_file", "cert_file"))
    if not (isinstance(name, str) and _NAME.fullmatch(name) and isinstance(url, str) and isinstance(key, str)):
        return None
    try:
        at = urlsplit(url)
        port, host = at.port, at.hostname or ""
        loopback = host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return None
    tls = at.scheme == "https"
    if tls and not (isinstance(cert, str) and cert):
        return None
    if not (tls or (PLAIN_HTTP and at.scheme == "http")) or not loopback or port is None:
        return None
    if at.path not in ("", "/") or at.query or at.username:
        return None
    return VM(name, host, port, key, str(cert) if tls else "")


_skipped: list[int] = []  # the entries last said to be skipped: the file is read at every tick


def configured() -> list[VM]:
    """The machines of SALA_PUSH_VMS_FILE, read now; [] when it is unset, unreadable or not of the shape above."""
    path = sala_setting(FILE_ENV).strip()
    if not path:
        return []
    try:
        got = json.loads(Path(path).expanduser().read_text())["vms"]
        if not isinstance(got, list):
            raise TypeError
    except (OSError, ValueError, KeyError, TypeError, RecursionError, RuntimeError):
        log.warning("%s cannot be read as a list of machines", FILE_ENV)
        return []
    found, skipped = {}, []
    for n, x in enumerate(got, 1):
        v = _vm(x) if n <= MAX_VMS else None
        if v is None or v.label in found:
            skipped.append(n)
        if v:
            found[v.label] = v
    if skipped != _skipped:
        _skipped[:] = skipped
        if skipped:  # positions only: an entry holds an address and a key's path
            log.warning("%s: entries %s are unusable, repeated or past the first %d", FILE_ENV,
                        ", ".join(map(str, skipped[:20])), MAX_VMS)
    return list(found.values())


_unusable: list[str] = []  # the machines last said to have no key of their own


def own_key(vms: list[VM]) -> list[VM]:
    """The machines whose key file holds a secret that no other machine's does: with none nothing is asked, and one
    machine's secret is never sent to another."""
    keys = {}
    for v in vms:
        try:
            path = Path(v.key_file).expanduser()
            keys[v.label] = path.read_text().strip() if private_file(str(path)) else ""
        except (OSError, ValueError, RuntimeError):
            keys[v.label] = ""
    held = list(keys.values())
    out = [v for v in vms if keys[v.label] and held.count(keys[v.label]) == 1]
    skipped = sorted(set(keys) - {v.label for v in out})
    if skipped != _unusable:
        _unusable[:] = skipped
        if skipped:
            log.warning("push: not asked, no key of its own in a file closed to others: %s", ", ".join(skipped))
    return out


def clean(doc: object) -> list[dict]:
    got = doc.get("events") if isinstance(doc, dict) else None
    if not isinstance(got, list):
        raise ValueError("shape")
    out = []
    for x in got[:MAX_EVENTS]:
        if not isinstance(x, dict):
            continue
        key, agent, ts, kind = (x.get(k) for k in ("id", "agent", "ts", "kind"))
        if not (
            isinstance(key, str)
            and _ID.fullmatch(key)
            and isinstance(agent, str)
            and _ID.fullmatch(agent)
            and kind in ("reply", "scheduled")
            and type(ts) is int
            and 0 < ts < 1 << 53
        ):
            continue
        out.append(
            {
                "id": key,
                "agent": agent,
                "chat": x.get("chat") is True,
                "kind": kind,
                "ts": ts,
                "urgent": x.get("urgent") is True,
                "seen": x.get("seen") is True,
                "who": who if isinstance(who := x.get("who"), str) and _TITLE.fullmatch(who) else "",
                # for the address alone, percent-encoded there: a name with a dot is no title and still a session
                "name": who if isinstance(who, str) and len(who) <= 128 and who.isprintable() else "",
            }
        )
    return out


def fetch(vm: VM, mode: str) -> list[dict]:
    """One ask. Blocking, SECONDS at most. Raises for anything but a good answer."""
    key = Path(vm.key_file).expanduser().read_text().strip()
    if not key:
        raise ValueError("no key")
    pin = b""
    conn: http.client.HTTPConnection
    if vm.cert_file:
        pin = ssl.PEM_cert_to_DER_cert(Path(vm.cert_file).expanduser().read_text().strip())
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE  # the pin below is the check: the one certificate, before a byte of the request
        conn = http.client.HTTPSConnection(vm.host, vm.port, context=ctx, timeout=SECONDS)
    else:
        conn = http.client.HTTPConnection(vm.host, vm.port, timeout=SECONDS)
    timer = None      # neither kind follows a redirect or reads a proxy setting
    try:
        conn.connect()
        sock = conn.sock
        if pin and not (isinstance(sock, ssl.SSLSocket) and sock.getpeercert(binary_form=True) == pin):
            raise ValueError("certificate")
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
            self._latest[vm.label] = await run_in_threadpool(fetch, vm, mode)
        except Exception as e:  # only the type is said: an error's text could hold what was sent
            if vm.label not in self._down:
                self._down.add(vm.label)
                log.warning("push: no events from %s: %s", vm.label, type(e).__name__)
            return
        self._down.discard(vm.label)

    def poll(self, mode: str) -> dict[str, list[dict]]:
        """Starts an ask of every machine that has none out, and gives each one's last answer without waiting: {name:
        events}."""
        vms = own_key(configured())
        for vm in vms:
            task = self._tasks.get(vm.label)
            if task is None or task.done():
                self._tasks[vm.label] = asyncio.create_task(self._load(vm, mode))
        return {vm.label: self._latest.get(vm.label, []) for vm in vms}

    def stop(self) -> None:
        for task in self._tasks.values():
            task.cancel()
