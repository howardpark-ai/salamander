"""The request ledger: one row for each request the person makes, written when sala first learns of it, closed only by what sala sees first-hand.

This is the store the chat panel's "in progress" strip reads (panelrows.compute): an open row is a row of the panel. Nothing here changes the chat record
(chatrecord.py): the ledger is a second, smaller file set beside it, joined to it by the record's own ids (`p:<uuid>` for a prompt, `i:<uuid>` for an inbox item).

Where: <sala state>/chat-record/ledger/YYYY-MM-DD.jsonl, one file for each day of the event's `ts` (zone as the record's), appended under one exclusive lock
(chat-record/ledger/.lock). A file for each day, not one file, because a day file is read whole for each append (to refuse a repeat) and the panel reads only
the last LOOKBACK_DAYS days: a single file would grow for good and be read whole each time. Events are JSON lines {kind, id, ts, ...}; `ts` is epoch ms:

  open   {id, ts, src, session, sid?, item?, h?, c?, t?, pts?, alias?, client?}  a request arrived. `id` is the record's `p:<uuid>` (or `i:<uuid>`), or `o:<outbox id>` for a message
         typed in the web chat that capture has not met yet. `src` is "web", "terminal" or an inbox kind. `session` is the session's name when the row was written; `sid` (rows written since the registry id was added; older rows have none, and a name with no registry row writes none) is its registry id, which a rename does not change: `mine` matches the id first, then the name. `h` is a hash of the message's normalized text (the join
         of an outbox message with its transcript line), `c` a hash of the strip's cut of the text, `t` that cut itself (the words the panel draws on the row; older rows have none), `pts` the prompt's own time when
         the row's `ts` is the earlier time it was typed. `alias` names the `o:` row this open takes over (one request, one row, never two).
         `client` (an `o:` row of the web chat only; older rows have none) is where the message was sent from: {kind, app_version, label, ua, web_build?}, clientkind.py.
  link   {id, ts, item}  the board item the request turned into (known after the work is launched). A link written at most LATE_LINK_MS after a `rendered` close of a row
         that had no item reopens the row (the reply was no answer to the work, which was handed off after it): there is no reopen event, `fold` reads the link as one.
  close  {id, ts, why, by?}  `why` is rendered (a reply addressed to the person was drawn in the chat; a drawn `[pre-answer]` reply closes no row, linked to a board item or not), click (he clicked the row), item_done (the linked board
         item finished) or superseded_by_later_turn (a reply to it is recorded, the page never reported it drawn, and he has since typed a later request in the same
         session: `supersede`) or purged_on_request (the owner asked for the open row to be closed; it was not answered). `by` is the delivery that closed it, or the owner.

A row is open when it has an open and no close. A repeated append writes nothing (a key of kind, id and why or item). The rule that ties a reply to requests
(`windows`): a reply is a record `delivery`; one whose `to` is not "peer" answers the prompts of its turn (those since the previous turn's last reply, and
every reply of the turn answers all of them, so drawing either of two replies one turn wrote closes the row), and the inbox items it addresses (`addresses`);
a reply to a peer closes nothing. A session replying to another session never closes a row. web/tools/ledger_replay.py replays a day of the record against
the ledger (sala_web/chatreplay.py) and lists the rows the two disagree on.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
from pathlib import Path

from . import chatrecord as RC
from . import chatrendered as CR
from . import chatturns as CT
from . import itemref as IR
from . import outbox as OB
from . import stripproject as SP

DIR_NAME = "ledger"
KINDS = ("open", "link", "close")
WHYS = ("rendered", "click", "item_done", "superseded_by_later_turn", "purged_on_request")
LOOKBACK_DAYS = 3                 # a row older than this is not read (the panel covers a day)
JOIN_MAX_MS = 6 * 3_600_000       # an outbox message and its transcript line are at most this far apart
LATE_LINK_MS = 30 * 60_000        # a row a reply closed (why rendered) with no item is given back when its hand-off item is linked at most this long after the close
JOIN_SLACK_MS = 60_000            # the transcript's time may sit a little before the outbox's (clock rounding)
OPEN_INBOX_SRC: tuple = ()        # inbox kinds that open a row. None: the current panel makes a row only for a message the person typed (stripfacts `messages`)
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,159}")


def _h(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def text_hash(text: str) -> str:
    return _h(OB.norm_text(text))


def cut_hash(text: str) -> str:
    return _h(SP._cut(text))


def _dir(root: Path) -> Path:
    return Path(root) / RC.DIR_NAME / DIR_NAME


def _key(e: dict) -> tuple:
    return (e["kind"], e["id"], e.get("why") or e.get("item") or "", e.get("by") or "" if e["kind"] == "close" else "")


def event(kind: str, ident: str, ts: int, **extra) -> dict:
    """One ledger event. Raises ValueError for an unknown kind, a bad id or ts, or a close with a `why` that is not one of WHYS."""
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}")
    if not isinstance(ident, str) or _ID.fullmatch(ident) is None:
        raise ValueError(f"bad id {ident!r}")
    if isinstance(ts, bool) or not isinstance(ts, int) or ts <= 0:
        raise ValueError("ts is epoch milliseconds")
    if kind == "close" and extra.get("why") not in WHYS:
        raise ValueError("a close needs a why")
    if kind == "link" and not extra.get("item"):
        raise ValueError("a link needs an item")
    return {"kind": kind, "id": ident, "ts": ts, **{k: v for k, v in extra.items() if v not in (None, "")}}


def valid(e) -> bool:
    """Whether a parsed ledger line is an event the reader keeps: a dict with a known kind, a string id and an integer `ts` (a bool is not one)."""
    return isinstance(e, dict) and e.get("kind") in KINDS and isinstance(e.get("id"), str) and isinstance(e.get("ts"), int) and not isinstance(e.get("ts"), bool)


def _read(path: Path) -> list[dict]:
    out: list[dict] = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if valid(e):
                    out.append(e)
    except OSError:
        pass
    return out


def append(root: Path, events: list[dict], zone=None) -> int:
    """Append each event the day's file does not hold yet (same kind, id and why or item); returns how many were written. One exclusive lock, so two
    writers never lose or double a line. Raises OSError when a file cannot be written, ValueError (before anything is written) for a bad event."""
    clean = [event(e["kind"], e["id"], e["ts"], **{k: v for k, v in e.items() if k not in ("kind", "id", "ts")}) for e in events]
    if not clean:
        return 0
    d = _dir(root)
    d.mkdir(parents=True, exist_ok=True)
    lock = os.open(d / ".lock", os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        held: dict[str, set] = {}
        lines: dict[str, list[str]] = {}
        for e in clean:
            day = RC.day_of(e["ts"], zone)
            if day not in held:
                held[day] = {_key(x) for x in _read(d / f"{day}.jsonl")}
            if _key(e) in held[day]:
                continue
            held[day].add(_key(e))
            lines.setdefault(day, []).append(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n")
        written = 0
        for day, rows in lines.items():
            fd = os.open(d / f"{day}.jsonl", os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a+", encoding="utf-8") as f:
                size = os.fstat(fd).st_size
                glue = "\n" if size and os.pread(fd, 1, size - 1) != b"\n" else ""
                f.write(glue + "".join(rows))
            written += len(rows)
        return written
    finally:
        os.close(lock)


_cache: dict = {}


def day_files(root: Path, now_ms: int, back: int = LOOKBACK_DAYS, zone=None) -> list[str]:
    """The names of the day files `events` reads: dated files from `back` days before today up to today, oldest first. Raises OSError when the folder cannot be listed."""
    first, last = RC.day_of(now_ms - back * RC.DAY_MS, zone), RC.day_of(now_ms, zone)
    return sorted(p.name for p in _dir(root).iterdir() if p.name.endswith(".jsonl") and RC.DAY_RE.fullmatch(p.name[:-6]) and first <= p.name[:-6] <= last)


def events(root: Path, now_ms: int, back: int = LOOKBACK_DAYS, zone=None) -> list[dict]:
    """The ledger events of the last `back` days up to today, oldest day first. Kept by the files' sizes and times: an unchanged set costs the stats."""
    d = _dir(root)
    try:
        names = day_files(root, now_ms, back, zone)
    except OSError:
        return []
    stamp = []
    for n in names:
        try:
            st = (d / n).stat()
            stamp.append((n, st.st_size, st.st_mtime_ns))
        except OSError:
            pass
    key = (str(d), tuple(stamp))
    if _cache.get("key") == key:
        return _cache["val"]
    out: list[dict] = []
    for n, _s, _m in stamp:
        out.extend(_read(d / n))
    if len(_cache) > 4:
        _cache.clear()
    _cache["key"], _cache["val"] = key, out
    return out


def fold(evs: list[dict]) -> list[dict]:
    """The rows of `evs`, oldest first: {id, ts, src, session, sid, item, aliases, pts, h, c, t, state, why, closed_at, by, reopened_at, reopened_by[, client]}. `state` is "open" or "closed". An `o:` row
    an open names in `alias` is merged into that open's row (the earlier time stays), and a close or link on either id counts for the row."""
    rows: dict[str, dict] = {}
    canon: dict[str, str] = {}
    ordered = sorted(evs, key=lambda e: (e["ts"], e["kind"] != "open"))
    for e in ordered:
        if e["kind"] != "open":
            continue
        row = rows.get(e["id"]) or {"id": e["id"], "ts": e["ts"], "src": e.get("src") or "", "session": e.get("session") or "", "sid": e.get("sid") or "", "item": "", "aliases": [],
                                     "pts": e.get("pts") or e["ts"], "h": e.get("h") or "", "c": e.get("c") or "", "t": e.get("t") or "", "state": "open", "why": "", "closed_at": None, "by": "", "reopened_at": None, "reopened_by": ""}
        if isinstance(e.get("client"), dict):
            row["client"] = e["client"]
        rows[e["id"]] = row
        old = e.get("alias")
        if old and old != e["id"]:
            if old in rows:
                prior = rows.pop(old)
                row["ts"] = min(row["ts"], prior["ts"])
                row["item"] = row["item"] or prior["item"]
                row["h"] = row["h"] or prior["h"]
                row["t"] = row["t"] or prior["t"]
                row["src"] = row["src"] or prior["src"]
                row["sid"] = row["sid"] or prior["sid"]
                if prior.get("client") and not row.get("client"):
                    row["client"] = prior["client"]
            row["aliases"].append(old)
            canon[old] = e["id"]
        if e.get("item") and not row["item"]:
            row["item"] = e["item"]
    for e in ordered:
        r = rows.get(canon.get(e["id"], e["id"]))
        if r is None:
            continue
        if e["kind"] == "link" and not r["item"]:
            r["item"] = e["item"]
            if r["state"] == "closed" and r["why"] == "rendered" and e["ts"] - r["closed_at"] <= LATE_LINK_MS:
                r.update(state="open", why="", closed_at=None, by="", reopened_at=e["ts"], reopened_by=r["by"])
        elif e["kind"] == "close" and r["state"] == "open":
            r.update(state="closed", why=e["why"], closed_at=e["ts"], by=e.get("by") or "")
    return sorted(rows.values(), key=lambda r: (r["ts"], r["id"]))


def _rows(root: Path, now_ms: int, back: int = LOOKBACK_DAYS, zone=None) -> list[dict]:
    return fold(events(root, now_ms, back, zone))


def rows(root: Path, now_ms: int, back: int = LOOKBACK_DAYS, zone=None) -> list[dict]:
    """The rows of the last `back` days (see `fold`). `root` is sala's state dir (~/.local/state/salamander), not the chat-record folder inside it: a path that
    does not exist, or the chat-record folder itself, raises ValueError, because the answer would be 0 rows that hide the mistake. A state dir with no ledger
    yet, or no row in the days asked, gives []. `zone` None is the process's own timezone; pass the zone of the person's days (KST) to read his days.
    Only this function refuses: the writers and the panel's read (`open_rows`) keep reading an absent ledger as empty, so a service never fails on it."""
    if not Path(root).is_dir():
        raise ValueError(f"ledger root {str(root)!r} is not a directory; expected sala's state dir (it holds {RC.DIR_NAME}/)")
    if (Path(root) / DIR_NAME).is_dir() and not (Path(root) / RC.DIR_NAME).exists():
        raise ValueError(f"ledger root {str(root)!r} is the {RC.DIR_NAME} folder; expected sala's state dir, the folder that holds {RC.DIR_NAME}/")
    return _rows(root, now_ms, back, zone)


def mine(row: dict, name: str, sid: str = "") -> bool:
    """Whether `row` is a row of the session called `name` whose registry id is `sid` ("" when the name has no registry row). A row that carries an id and a caller that
    knows one match on the ids alone, so a rename keeps the row and a name a later session took over does not take the old session's rows; otherwise (an older row has no id,
    or the caller has none) the names decide. One test for each row, so a row that carries both is never counted twice."""
    if row.get("sid") and sid:
        return row["sid"] == sid
    return row["session"] == name


def same_session(a: dict, b: dict) -> bool:
    """Whether two rows are of one session: the ids when both carry one, else the names."""
    if a.get("sid") and b.get("sid"):
        return a["sid"] == b["sid"]
    return a["session"] == b["session"]


def open_rows(root: Path, now_ms: int, zone=None) -> list[dict]:
    return [r for r in _rows(root, now_ms, zone=zone) if r["state"] == "open"]


# ── the writers: opening ────────────────────────────────────────────────────────────────────────────────────

def _skip(text: str) -> bool:
    t = (text or "").lstrip()
    return CT.is_click(t) or t.startswith(OB.READY_TAP) or t.startswith("!")      # a click or a tap on a ready row is no request of his, nor is a shell command


BARE_LETTER = "s"      # the bare letter id of the dev board, which links with no boards file; any other owns its letter only in the boards file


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


def open_web(root: Path, outbox_id: str, text: str, ts: int, session: str, zone=None, client: dict | None = None, sid: str = "") -> int:
    """A message typed in the web chat reached the outbox: its row opens now, as `o:<outbox id>`. Returns 1 when written. `client` is where it was sent from
    (clientkind.client_from_user_agent), kept on the open as `client`; `sid` is the session's registry id."""
    if not outbox_id or _skip(text):
        return 0
    mine = "o:" + outbox_id
    if any(mine in (r["id"], *r["aliases"]) for r in _rows(root, ts, zone=zone)):
        return 0
    return append(root, [event("open", "o:" + outbox_id, ts, src="web", session=session, sid=sid, h=text_hash(text), c=cut_hash(text), t=SP._cut(text), client=client, item=item_in(text))], zone)


def open_from_record(root: Path, evs: list[dict], session: str, zone=None, now_ms: int | None = None, sid: str = "") -> int:
    """Open a row for each request among the record events `evs` (what capture just wrote or met again): a prompt of the person's, and an inbox item whose
    `src` is in OPEN_INBOX_SRC. A request that already has a row (as itself, or as the `o:` row it took over) writes nothing; a prompt whose text is that of an
    unclaimed outbox row takes that row over (one request, one row). Returns how many opens were written."""
    want = [e for e in evs if (e["kind"] == "prompt" and not _skip(e.get("text") or "")) or (e["kind"] == "inbox_in" and e.get("src") in OPEN_INBOX_SRC)]
    now = now_ms if now_ms is not None else max((e["ts"] for e in want), default=0)
    want = [e for e in want if e["ts"] >= now - LOOKBACK_DAYS * RC.DAY_MS]      # an older one is no longer read: a catch-up over a week writes no row for it
    if not want:
        return 0
    have = _rows(root, now, zone=zone)
    known = {r["id"] for r in have} | {a for r in have for a in r["aliases"]}
    taken = {a for r in have for a in r["aliases"]}      # the `o:` rows a prompt has already taken over
    out: list[dict] = []
    for e in sorted(want, key=lambda e: e["ts"]):
        if e["id"] in known:
            continue
        known.add(e["id"])
        extra: dict = {}
        if e["kind"] == "prompt":
            claim = next((r for r in have if r["id"].startswith("o:") and r["id"] not in taken and mine(r, session, sid) and r["h"] == text_hash(e.get("text") or "")
                          and -JOIN_SLACK_MS <= e["ts"] - r["ts"] <= JOIN_MAX_MS), None)
            if claim is not None:
                taken.add(claim["id"])
                out.append(event("open", e["id"], claim["ts"], src="web", session=session, sid=sid, h=claim["h"], c=cut_hash(e.get("text") or ""), t=SP._cut(e.get("text") or ""), pts=e["ts"], alias=claim["id"], item=item_in(e.get("text") or "")))
                continue
            extra = {"src": "terminal", "h": text_hash(e.get("text") or ""), "c": cut_hash(e.get("text") or ""), "t": SP._cut(e.get("text") or ""), "item": item_in(e.get("text") or "")}
        else:
            extra = {"src": e.get("src") or ""}
        out.append(event("open", e["id"], e["ts"], session=session, sid=sid, **extra))
    return append(root, out, zone) if out else 0


# ── the writers: closing ────────────────────────────────────────────────────────────────────────────────

def windows(rec: list[dict]) -> dict[str, list[str]]:
    """{delivery id: the record ids it answers} over record events `rec`. A turn is the prompts the person typed up to the first reply after them, and every reply
    to the person that follows with no new prompt between: a turn can write its reply twice (a plain one and a labelled one a few seconds on), the page draws
    either, so each of them answers the whole turn. A reply to a person's turn (a delivery whose `to` is not "peer") answers the turn's prompts and each inbox id
    it addresses; a prompt typed after a reply starts the next turn. A delivery to a peer answers nothing and does not end a turn (the record's own rule,
    chatrecord.unfulfilled_prompts)."""
    out: dict[str, list[str]] = {}
    turn: list[str] = []
    replied = False
    for e in sorted(rec, key=lambda e: (e["ts"], e["kind"] != "prompt")):
        if e["kind"] == "prompt":
            if replied:
                turn, replied = [], False
            turn.append(e["id"])
        elif e["kind"] == "delivery":
            if e.get("to") == "peer":
                out[e["id"]] = []
            else:
                out[e["id"]] = list(dict.fromkeys(turn + [a for a in e.get("addresses") or () if isinstance(a, str)]))
                replied = True
    return out


def _record(root: Path, now_ms: int, zone=None) -> list[dict]:
    return RC.events_between(root, RC.day_of(now_ms - LOOKBACK_DAYS * RC.DAY_MS, zone), RC.day_of(now_ms, zone))


def pre_answers(rec: list[dict]) -> set[str]:
    """The ids of the record deliveries the writer labelled `[pre-answer]` (chatturns.split_label): a first look, such as "this became item N", not the result."""
    return {e["id"] for e in rec if e["kind"] == "delivery" and CT.split_label(e.get("text") or "")[0] == "pre-answer"}


def answers(rec: list[dict], open_: list[dict]) -> dict[str, list[str]]:
    """`windows(rec)`, and beside it the result of a handed-off request: a reply to anyone (a result the session was sent and wrote into the chat is a reply to a
    peer's turn, `windows` gives it no request) that is not a `[pre-answer]` and names the board item an open row is linked to answers that row, when it was
    written after the row opened. Accepted as they are: an unlabelled reply that says a request "became item N" closes the row, and so does a later reply that
    only mentions the item in passing.

    Only rows linked to an item can be answered this way, and only a delivery written after the oldest of them can answer one, so no other delivery is read."""
    out = windows(rec)
    linked = [(r["item"], r) for r in open_ if r["item"]]
    if not linked:
        return out
    since = min(r["ts"] for _, r in linked)
    for e in rec:
        if e["ts"] < since or e["kind"] != "delivery":
            continue
        named = set(SP.named_items(e.get("text") or ""))
        if not named:
            continue
        hit = [r for item, r in linked if IR.resolve(item, named) in named and e["ts"] >= r["ts"] and e["id"] != r.get("reopened_by")]
        if hit and CT.split_label(e.get("text") or "")[0] != "pre-answer":
            ids = out.setdefault(e["id"], [])
            for r in hit:
                if r["id"] not in ids:
                    ids.append(r["id"])
    return out


def _close(root: Path, ids_by_delivery: dict[str, list[str]], why: str, now_ms: int, zone=None, rec: list[dict] | None = None) -> int:
    """Close the open rows `ids_by_delivery` names. With `rec` (the record's events) given, a drawn `[pre-answer]` reply (why rendered) closes no row, linked to a board item
    or not: the request is still unreceived, and its result, his click, or the item's end, closes it later. A row given back by a late link is not closed again by the
    delivery that closed it first (`reopened_by`); a later reply, or one written between the hand-off and the link, closes it."""
    rs = [r for r in _rows(root, now_ms, zone=zone) if r["state"] == "open"]
    if not rs:
        return 0
    first = pre_answers(rec) if rec is not None and why == "rendered" else set()
    at: dict[str, dict] = {}
    for r in rs:
        for i in [r["id"], *r["aliases"]]:
            at[i] = r
    out = []
    done: set[str] = set()
    for did, ids in ids_by_delivery.items():
        for i in ids:
            r = at.get(i)
            if r is not None and r["id"] not in done and did not in first and did != r["reopened_by"]:
                done.add(r["id"])
                out.append(event("close", r["id"], now_ms, why=why, by=did))
    return append(root, out, zone) if out else 0


def close_for_delivery(root: Path, delivery_id: str, why: str, now_ms: int, zone=None) -> int:
    """Close the open rows the record delivery `delivery_id` answers (`windows`). 0 when there is no open row, the record has no such delivery, or it went to a peer."""
    if not open_rows(root, now_ms, zone):
        return 0
    got = windows(_record(root, now_ms, zone)).get(delivery_id)
    return _close(root, {delivery_id: got}, why, now_ms, zone) if got else 0


def on_rendered(root: Path, uuids: list[str], now_ms: int, zone=None) -> int:
    """The page drew the assistant lines `uuids`: close what each one's delivery answers (why rendered). A line that is no delivery in the record (yet) closes
    nothing; `settle` meets it once capture has written it."""
    if not uuids or not open_rows(root, now_ms, zone):
        return 0
    rec = _record(root, now_ms, zone)
    w = answers(rec, open_rows(root, now_ms, zone))
    return _close(root, {d: w[d] for d in ("d:" + u for u in uuids) if w.get(d)}, "rendered", now_ms, zone, rec)


def settle(root: Path, now_ms: int, zone=None) -> int:
    """Close what the delivered log says was drawn: every record delivery of the last days whose uuid the log holds (capture calls this after it wrote
    deliveries, so a reply drawn before capture met it still closes its rows)."""
    if not open_rows(root, now_ms, zone):
        return 0
    drawn = {d["uuid"] for d in CR.drawn_lines([root / (CR.LOG_NAME + ".1"), root / CR.LOG_NAME])}
    rec = _record(root, now_ms, zone)
    w = answers(rec, open_rows(root, now_ms, zone))
    return _close(root, {d: ids for d, ids in w.items() if ids and RC.uuid_of(d) in drawn}, "rendered", now_ms, zone, rec)


def supersede(root: Path, now_ms: int, zone=None) -> int:
    """Close the rows whose reply is recorded but was never reported drawn (a hidden tab draws nothing) once he has typed a later request in the same session:
    why `superseded_by_later_turn`, `by` the first reply that answers it (`windows`). A later request is a row of the same session whose time is after that
    reply's, so a request typed in the same turn, before the reply, keeps both rows open until the reply is drawn. A row with a reply the delivered log holds as
    drawn is left to `rendered` (the page's report may be a moment behind). Returns how many closes were written."""
    all_ = _rows(root, now_ms, zone=zone)
    open_ = [r for r in all_ if r["state"] == "open"]
    if not open_:
        return 0
    rec = _record(root, now_ms, zone)
    at = {e["id"]: e["ts"] for e in rec if e["kind"] == "delivery"}
    first: dict[str, tuple[int, str]] = {}      # record id -> (when the first reply to it was written, that delivery's id)
    drawn = {d["uuid"] for d in CR.drawn_lines([root / (CR.LOG_NAME + ".1"), root / CR.LOG_NAME])}
    shown: set[str] = set()      # record ids with a reply the log holds as drawn: `rendered` (settle, on_rendered) closes those, never this
    for did, ids in windows(rec).items():
        for i in ids:
            if RC.uuid_of(did) in drawn:
                shown.add(i)
            if did in at and (i not in first or at[did] < first[i][0]):
                first[i] = (at[did], did)
    out = []
    for r in open_:
        got = min((first[i] for i in (r["id"], *r["aliases"]) if i in first), default=None)
        if got is not None and not any(i in shown for i in (r["id"], *r["aliases"])) and any(x["id"] != r["id"] and same_session(x, r) and x["ts"] > got[0] for x in all_):
            out.append(event("close", r["id"], now_ms, why="superseded_by_later_turn", by=got[1]))
    return append(root, out, zone) if out else 0


def answered_items(root: Path, now_ms: int, zone=None) -> set[str]:
    """The board items (lowercased ids) of the rows that were closed because the answer reached the person (why rendered, or his click on the row's reply): the panel
    draws no row for such an item from the item's state alone, whatever state it is in."""
    return {r["item"].lower() for r in _rows(root, now_ms, zone=zone) if r["state"] == "closed" and r["item"] and r["why"] in ("rendered", "click")}


def texts(root: Path, ids: list[str], now_ms: int, zone=None) -> dict[str, str]:
    """{row id: the words the panel draws on it} for the rows among `ids` that kept none (an older row has no `t`): the cut of the prompt's text in the chat record,
    by the row's own id or one it took over."""
    if not ids:
        return {}
    want = {i for i in ids}
    return {e["id"]: SP._cut(e.get("text") or "") for e in _record(root, now_ms, zone) if e["kind"] == "prompt" and e["id"] in want}


_MARK = re.compile(r"^\s*\[for [^\]\n]{1,40}\][ \t]*:?[ \t]*", re.I)
_CLAUSE_END = re.compile(r"(?<=[.!?\u3002])\s|\n")


def clause_of(text: str) -> str:
    """The first clause of a reply as a row's one-line summary: the label and the owner's mark taken off, the words up to the first sentence end or line break, cut by
    SP.head_of (at most HEAD_CHARS graphemes, at a space when one is near, so never inside a word or a Hangul syllable). "" when nothing is left."""
    body = _MARK.sub("", CT.split_label(text)[1], count=1).strip()
    return SP.head_of(_CLAUSE_END.split(body, maxsplit=1)[0].strip()) if body else ""


def summaries(root: Path, ids: list[str], now_ms: int, zone=None) -> dict[str, str]:
    """{row id: one line} for the rows among `ids` that a `[pre-answer]` reply to the person answered (`windows`): the first clause of the earliest such reply, in the
    language the reply is written in. The row says this instead of his own words; a row with no pre-answer is not in the result."""
    if not ids:
        return {}
    want = set(ids)
    rec = _record(root, now_ms, zone)
    w = windows(rec)
    out: dict[str, str] = {}
    for e in sorted((e for e in rec if e["kind"] == "delivery" and e.get("to") != "peer"), key=lambda e: e["ts"]):
        if CT.split_label(e.get("text") or "")[0] != "pre-answer":
            continue
        line = clause_of(e.get("text") or "")
        for i in w.get(e["id"], ()):
            if line and i in want:
                out.setdefault(i, line)
    return out


def sync_items(root: Path, lines: list[dict], links: list, requests: list[dict] | None, now_ms: int, zone=None) -> int:
    """Called where the panel reads the board's items (chatpage.assemble). `lines` are the strip's shaped lines (each with `mid`, its message's transcript uuid) with
    `links` (each one's hand-off message ids) and `requests` the board items (requestitems.parse). Sets `item` on the open row `p:<mid>` of a line whose message ids
    name an item, then closes each open row whose item is done (why item_done). A row closed by a reply (why rendered) with no item, at most LATE_LINK_MS ago, is linked
    to an open item its line's hand-off message ids name, and `fold` reads that link as the row opening again. Returns how many events were written."""
    if requests is None:
        return 0
    now_rows = _rows(root, now_ms, zone=zone)
    open_ = [r for r in now_rows if r["state"] == "open"]
    late = [r for r in now_rows if r["state"] == "closed" and r["why"] == "rendered" and not r["item"] and now_ms - r["closed_at"] <= LATE_LINK_MS]
    if not open_ and not late:
        return 0
    by_msg = {it["message_id"]: it for it in requests if it.get("message_id")}
    done = {str(it["id"]).lower() for it in requests if it.get("state") == "done" and "#" in str(it.get("id"))}
    known = {str(it["id"]).lower() for it in requests}      # a row's item may be as the person typed it (`a7`): resolve it to the board's `board#N` before comparing
    evs: list[dict] = []
    mine = {r["id"]: r for r in open_}
    gone = {r["id"]: r for r in late}      # rows a plain reply closed before their hand-off item was recorded: an open item given by message id gives the row back
    for i, line in enumerate(lines):
        ids = links[i][0] if i < len(links) else ()
        item = next((by_msg[k]["id"] if k in by_msg else k[len("create:"):] for k in ids if k in by_msg or k.startswith("create:")), "")
        row = mine.get("p:" + str(line.get("mid") or ""))
        if item and row is not None and not row["item"]:
            evs.append(event("link", row["id"], now_ms, item=item))
            row["item"] = item
        row = gone.get("p:" + str(line.get("mid") or ""))
        if row is not None and not row["item"]:
            it = next((by_msg[k] for k in ids if k in by_msg), None)
            if it is not None and it.get("state") != "done":
                evs.append(event("link", row["id"], now_ms, item=it["id"]))
                row["item"] = it["id"]
    for r in open_:
        if r["item"] and IR.resolve(r["item"], known) in done:
            evs.append(event("close", r["id"], now_ms, why="item_done"))
    return append(root, evs, zone) if evs else 0


UNREAD_MAX = 5      # the open rows' items one page poll asks the item reader to follow (`unread_items`)


def unread_items(root: Path, requests: list[dict] | None, now_ms: int, zone=None, session: str | None = "", cap: int = UNREAD_MAX, home: str = "", sid: str = "") -> list[str]:
    """The `board#N` ids of the items that open rows of `session` name and the board's request feed does not list (an item made from a session's report, or any way but a
    hand-off message, is never in the feed), at most `cap`, oldest row first. `sync_items` can close a row only for an item it is given, so the page hands these to the item
    reader (requestitems.RequestItemsCache.watch), whose answer comes back in `requests` on a later read, done or open. No answer to compare with (`requests` None), no ids.
    A row's item as typed (a letter and a number) is named `board#N` the way `IR.resolve` names it: the one board among `home` (this machine's own board) and the boards file whose name starts with the
    letter, or lists it. A letter no board fits, or fits twice, and a bare number name no board: skipped. `session` None is every session's rows (the item reader's seed at start,
    requestitems.RequestItemsCache: a restart must not forget the items open rows name)."""
    if requests is None:
        return []
    known = {str(it["id"]).lower() for it in requests}
    names = {n.lower() for n in (home, *IR.other_boards()) if n}
    out: list[str] = []
    for r in open_rows(root, now_ms, zone):
        if not r["item"] or (session is not None and not mine(r, session, sid) and r["session"] != ""):
            continue
        ref = IR.parse(str(r["item"]).lower())
        item = IR.resolve(r["item"], known | {f"{n}#{ref.number}" for n in names} if ref is not None else known)
        ref = IR.parse(item)
        if item in known or ref is None or not ref.board or ref.letter or item in out:
            continue
        out.append(item)
        if len(out) >= cap:
            break
    return out
