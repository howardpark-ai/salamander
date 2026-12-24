"""What the one stream of a page (routes_stream.py) watches. A topic is one thing the chat screen reads; the hub reads its source once
for every open stream and compares a fingerprint of the answer, and the stream says `changed`, with the answer, when it differs.

Nothing here runs by itself: a source is read only when a stream asks (look), in a task of its own so that a slow read holds no
stream up, and then only when its cheap stamp (a few stats) moved or its answer is older than a request of the page would have been.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable

LOOK_EVERY = 2.0      # seconds between two looks at a source's stamp, however many streams ask
WATCHES_MAX = 200     # sources remembered (the cards' are one per session)
FORGET_S = 10.0       # no stream asked for this long: the last answer says nothing about now
VOLATILE = frozenset({"fetchedAt", "refreshing", "nextTry", "expires_in"})    # fields that move although nothing a page draws did

log = logging.getLogger("sala_web")


@dataclass(frozen=True)
class Topic:
    read: Callable[[], Awaitable[object]]                     # the answer the page's own request would get
    every: float | Callable[[object], float] = 60.0           # read again after this long, stamp or not (of the last answer)
    stamp: Callable[[], object] = lambda: None                # cheap: a change reads the source again now
    look: float = LOOK_EVERY
    gap: float = 0.0                                          # the shortest time between two `changed` of one stream
    owner: bool = False                                       # the route it stands for is the owner's
    push: bool = False                                        # the answer is read after a stream opened before that stream carries it
    volatile: frozenset = VOLATILE                            # the fields that say no change


def fingerprint(doc: object, volatile: frozenset = VOLATILE) -> str:
    def steady(v: object) -> object:
        if isinstance(v, dict):
            return {k: steady(x) for k, x in v.items() if k not in volatile}
        if isinstance(v, list):
            return [steady(x) for x in v]
        return v

    return hashlib.sha1(json.dumps(steady(doc), sort_keys=True, default=str).encode()).hexdigest()[:16]


def file_stamp(*paths: Path) -> tuple:
    out = []
    for p in paths:
        try:
            st = os.stat(p)
            out.append((st.st_mtime_ns, st.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


def dir_stamp(*dirs: Path) -> tuple:
    """Every file of each directory with its time and size."""
    out = []
    for d in dirs:
        rows = []
        try:
            with os.scandir(d) as entries:
                for e in entries:
                    try:
                        st = e.stat()
                    except OSError:
                        continue
                    rows.append((e.name, st.st_mtime_ns, st.st_size))
        except OSError:
            pass
        out.append(tuple(sorted(rows)))
    return tuple(out)


@dataclass
class _Watch:
    fp: str | None = None
    doc: object = None            # the answer fp was taken from
    looked: float | None = None
    read_at: float = 0.0
    done_at: float = float("-inf")   # when the last finished read began
    ttl: float = 0.0
    stamp: object = None
    due: bool = False             # poke(): read again at the next look, stamp or not
    task: asyncio.Task | None = None


class Hub:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._watches: dict[str, _Watch] = {}

    def now(self) -> float:
        return self._clock()

    def look(self, key: str, topic: Topic, since: float | None = None) -> str | None:
        """The fingerprint of the last read of this source (None until one has finished), starting another when one is due.
        With `since` (by now()), None until a read begun at or after it has finished, and one is started for it."""
        w = self._watches.get(key)
        if w is None:
            while len(self._watches) >= WATCHES_MAX:
                del self._watches[next(iter(self._watches))]
            w = self._watches[key] = _Watch()
        now = self._clock()
        if w.task is None and w.looked is not None and now - w.looked >= max(FORGET_S, 2 * topic.look):
            w.fp = w.doc = None
        stale = since is not None and w.done_at < since
        if w.task is None and (stale or w.looked is None or now - w.looked >= topic.look):
            w.looked = now
            try:
                stamp = topic.stamp()
            except OSError:
                stamp = None
            if stale or w.due or w.fp is None or stamp != w.stamp or now - w.read_at >= w.ttl:
                w.stamp, w.read_at, w.due = stamp, now, False
                w.task = asyncio.get_running_loop().create_task(self._read(key, w, topic))
        return None if since is not None and w.done_at < since else w.fp

    def poke(self, key: str) -> None:
        """Something that no stamp shows changed: read this source again at its next look."""
        if w := self._watches.get(key):
            w.due = True

    def doc(self, key: str) -> object:
        """The answer of the last read that succeeded, None with none."""
        w = self._watches.get(key)
        return w.doc if w else None

    async def _read(self, key: str, w: _Watch, topic: Topic) -> None:
        try:
            doc = await topic.read()
            w.ttl = topic.every(doc) if callable(topic.every) else topic.every
            w.fp, w.doc = fingerprint(doc, topic.volatile), doc
        except Exception as e:      # noqa: BLE001 - a source that cannot be read keeps its last answer; the page's own read says what is wrong
            log.warning("stream: could not read %s: %s", key.partition(":")[0], type(e).__name__)
            w.ttl = topic.every(None) if callable(topic.every) else topic.every
            w.fp, w.doc = w.fp or "unread", None   # no stream that opens is handed an answer from before the failure
        finally:
            w.task, w.done_at = None, w.read_at
