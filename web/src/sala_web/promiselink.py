"""Which promise records (promises.py) a board item tracks. The link hides no row of the panel (promiserows.py).

A record is linked when its `item` names one. Two things link it, and nothing else:
  - his message names exactly one item id (`item_in`): set when the record is opened;
  - the work of his message's turn handed it off as an item: a stackshot message the server filed as one (GET <server>/client/requests names the message's id), or an item
    the session created with a mover (`create:board#N`, read from the transcript).
`link` (the server's own round, promisewatch.tick) sets `item` for what was not known at the open, records opened before this rule included. A link is kept for good and
changes nothing else about the record: it closes and is alerted about as any other."""

from __future__ import annotations

import json
import logging
import urllib.request
from pathlib import Path

from . import accesstoken as AT
from . import itemref as IR      # board.py is imported where the feed is read: the Stop hook loads this module for `item_in` alone

log = logging.getLogger("sala_web")
BARE_LETTER = "s"      # the bare letter id of the dev board, which links with no boards file; any other owns its letter only in the boards file
FEED_TTL = 60.0        # one read of the filed items a minute
FEED_HOURS = 24        # an item done this recently is still listed, so a hand-off closed at once still links
TIMEOUT = 3.0


def _owns_letter(letter: str) -> bool:
    """A bare letter id (`s9`) names an item only when a board owns the letter (itemref.resolve's rule): `s`, the first letter of a board's name in the boards file, or a letter it lists."""
    return bool(letter) and (letter == BARE_LETTER or any(letter == n[0] or letter in b.letters for n, b in IR.other_boards().items()))


def item_in(text: str) -> str:
    """The board item id the request text names, or "" when it names none or more than one. An id is a word of the text that is, whole (edge punctuation off), an
    itemref.REF_RE reference with a board name (`demo#12`, `demo#s9`) or a bare letter id (`s9`) that a board owns (`_owns_letter`); a bare number is a count, not an item, and a letter
    and digits no board owns (`q17`) is an ordinary name such as an account, not an item. Compared as written, lowercase."""
    found = set()
    for w in (text or "").split():
        w = w.strip("()[]{}<>,.;:!?\"'`")
        m = IR.REF_RE.fullmatch(w) if w.isascii() else None
        if m and (m.group(1) or _owns_letter(m.group(2) or "")):
            found.add(w.lower())
    return found.pop() if len(found) == 1 else ""


def _read_board(token: str, url: str) -> list:
    req = urllib.request.Request(f"{url}/client/requests?done_hours={FEED_HOURS}", headers={"Authorization": f"Bearer {token}", "User-Agent": "sala-web"})
    AT.add(req)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        body = json.loads(r.read())
    items = body.get("items") if isinstance(body, dict) else None
    return items if isinstance(items, list) else []


def filed(settings, cache: dict, now_s: float) -> dict[str, str]:
    """{message id: item} of the hand-off messages the boards filed as items, read again after FEED_TTL. A board that cannot be read adds nothing this time."""
    if now_s - cache.get("at", float("-inf")) < FEED_TTL:
        return cache["filed"]
    from . import board as B
    out = dict(cache.get("filed") or {})
    for src in B.sources(settings.home_board or "board", settings.stackshot_token, settings.stackshot_url, "", IR.other_boards()):
        try:
            token, url = src.target()
            for it in _read_board(token, url):
                if isinstance(it, dict) and it.get("from_request") is not False and it.get("message_id") and isinstance(it.get("number"), int):
                    out[str(it["message_id"])] = str(it.get("shown") or f"{src.name}#{it['number']}")
        except Exception as e:      # noqa: BLE001 - no setup, refused or no answer: the class only, never the address or the token
            log.warning("promise: filed items of board %s not read: %s", src.name, type(e).__name__)
    cache.update(at=now_s, filed=out)
    return out


def link(settings, name: str, sess, cache: dict, now_ms: int) -> None:
    """Set `item` on each open record of session `name` that has none and whose request a board item tracks."""
    from . import chatstore as CS, promises as PM, stripproject as SP, stripsource as SS, transcript as TR     # chatstore imports promises, which imports this module
    root = settings.sala_state_dir
    records = [(p, r) for p, r in PM.open_of(root, name) if not r.get("item") and r.get("asked")]
    if not records:
        return
    said = {d.get("id"): d.get("body") for d in CS.lines(root, name)}
    path = None if sess is None else TR.transcript_path(settings.projects_dir, sess.cwd, sess.session_id)
    facts = None
    for file, rec in records:
        asked = rec["asked"]
        item = item_in(said.get(asked.get("id")) or "")
        if not item and path is not None and asked.get("mid"):
            facts = facts or SS.visible(SS.gather(path, root, sess, now_ms / 1000, cache.setdefault("facts", {})))
            ids = SP.handoffs_of(facts, asked["mid"], now_ms / 1000)
            item = next((i[len("create:"):] for i in ids if i.startswith("create:")), "")
            if not item and ids:
                by_message = filed(settings, cache.setdefault("feed", {}), now_ms / 1000)
                item = next((by_message[i] for i in ids if i in by_message), "")
        if item:
            def note(r, item=item):
                if r.get("state") != PM.OPEN:
                    return False
                r["item"] = item
            PM.update(root, file, note)
