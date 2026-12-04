"""One canvas, read for the item sheet's inline view: `GET /api/v3/canvas/<n>?ref=<the item's reference>`.

The sheet shows an item's canvas above its options, in a sandboxed frame. This route reads the board's `GET /client/canvases/<n>`
(`{number, title, html}`; an unknown number is a 404, a missing or refused token a 401) and hands the page those three fields and the policy to frame them under (`csp`: the limits the old canvas address was served with).

The board is the item's: `?ref=` is the reference of the item the canvas belongs to (itemref.py, read the way itempanel.py reads it), so a
canvas of an item on a listed other board is read from that board with its own address and token, and an item on none (no `ref`, or an id the
home board lists with `home=1`) reads the home board. A reference that names no board sala can read is a 404 with no request; a malformed
one, or a number that is no canvas number, a 400 with none. The token goes only in the request header (projpick.py).

The read is short: 3 s at most, and the answer of one canvas is kept 5 s per board and number, so a sheet opened twice in a row asks once.
A failure is never kept and never carries a trace, an address or a token: the page shows the canvas as a link, with a quiet note.

Answers, as (HTTP status, body): 200 `{number, title, html, csp}`; 404 `{ok: false, error}` for an unknown canvas or a board that is not listed;
400 for a bad number or reference; 502 for anything else (the board unreachable, slow, refusing this machine's token, or sending no canvas).
"""

from __future__ import annotations

import threading
import time

from . import itempanel as IP
from . import mockup as MK

TTL = 5.0             # the answer of one canvas is reused this long (seconds)
TIMEOUT = 3.0         # the board read's own timeout
KEEP = 20             # canvases kept in memory; the oldest goes first
HTML_MAX = 2_000_000  # a page larger than this is not shown inline
TITLE_MAX = 300
# The limits a canvas page has always been served under (mockup.CSP), less the two directives an iframe's `csp` attribute does not take: the frame's
# own `sandbox` attribute (allow-scripts only, never allow-same-origin) and frame-ancestors.
FRAME_CSP = "; ".join(d for d in MK.CSP.split("; ") if not d.startswith(("sandbox", "frame-ancestors")))


def parse(body: object, asked: int) -> dict | None:
    """`{number, title, html, csp}` of a board answer, or None when it is no canvas (no html text, too large, or another number)."""
    if not isinstance(body, dict):
        return None
    html = body.get("html")
    if not isinstance(html, str) or not html.strip() or len(html) > HTML_MAX:
        return None
    n = body.get("number")
    if isinstance(n, int) and not isinstance(n, bool) and n != asked:
        return None
    title = body.get("title")
    return {"number": asked, "title": " ".join(title.split())[:TITLE_MAX] if isinstance(title, str) else "", "html": html, "csp": FRAME_CSP}


class CanvasReader:
    """Reads one canvas at a time (blocking: run it in a thread) through the item reader's boards, addresses and tokens."""

    def __init__(self, items: IP.ItemReader, now=time.monotonic):
        self.items, self._now = items, now
        self._good: dict[tuple[str, int], tuple[float, dict]] = {}
        self._lock = threading.Lock()

    def read(self, number: object, ref: object = None, home: bool = False) -> tuple[int, dict]:
        k = IP.valid_key(number)
        if k is None:
            return 400, {"ok": False, "error": "The canvas number is a number."}
        route = self.items.route_of(ref, home)
        if route == "bad":
            return 400, {"ok": False, "error": "The item reference is not valid."}
        if route is None:
            return 404, {"ok": False, "error": "That canvas was not found on this board."}
        ck = (route.key[0], int(k))
        now = self._now()
        with self._lock:
            hit = self._good.get(ck)
        if hit and now - hit[0] < TTL:
            return 200, dict(hit[1])
        rep = self.items._get(route, f"canvases/{int(k)}", TIMEOUT)  # read at the call, so a test can shorten it
        canvas = parse(rep.data, int(k)) if rep.status == 200 else None
        if canvas is not None:
            with self._lock:
                self._good.pop(ck, None)
                self._good[ck] = (now, canvas)
                while len(self._good) > KEEP:
                    self._good.pop(next(iter(self._good)))
            return 200, dict(canvas)
        with self._lock:
            self._good.pop(ck, None)
        if rep.status == 404:
            return 404, {"ok": False, "error": "That canvas was not found on this board."}
        return 502, {"ok": False, "error": "The canvas could not be read."}
