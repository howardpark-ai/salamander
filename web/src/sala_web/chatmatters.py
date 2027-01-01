"""Matters: the chat as the list above the input box reads it, served as `matters` of GET /api/chat. One matter is one
message of the owner's with the exchange up to the real answer. Code derives it from the records: the chat store, the
promise records, the rows of the waiting panel (promiserows.py), what the chat session's transcript shows the board
answered to its calls, and the board's own items. The session marks nothing for it.

EXCHANGE. A reply belongs to the messages of the promise records it names (`kept`, `reply_to`, or its own record). A
reply that names none belongs to the last message of his read in the same turn (turns end at the store's `turn_end`
lines); in a turn that read none it belongs to no message. A withdrawn or folded send is no reply.

ITEMS OF AN EXCHANGE. Those its replies name (`<board>#N`, or the item page's address), and those made or changed while
the answer was being made: a successful create, update or complete of the chat session, or an item its message was filed
as, read from its transcript. A write belongs to the exchange of the first reply at or after it in the same turn, else
to the last message of his read in that turn before it, else to none.

ONE ITEM, ONE MATTER. An item belongs to the matter in whose exchange it first comes up. A later message with no new
item of its own goes inside the matter whose item its answer (or its own words) names; when those are of several
matters, the one his own words name, else it stays a matter of its own.

STATE, first that holds: "ready" (a written answer he has not seen), "undelivered" (a message that did not get through),
"preparing" (a chat answer is still owed, never board work), "working" or "waiting" (an open item that is not his move;
his moves are in the top bar), "done" (ended today). Else the matter is not listed.

WHAT CANNOT BE SEEN. A write by a subagent, a script or another session is in no transcript line read here, so it is
attached only when a reply names the item. A board read says when an item was last written, not when it was made or by
whom each write was."""

from __future__ import annotations

import bisect
import json
import logging
import os
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import chatrecord as RC
from . import chatstore as CS
from . import chatsuperseded as SUP
from . import chatturns as CT
from . import clientkind as CK
from . import deliveryqueue as DQ
from . import promises as PM
from . import stripfacts as SF
from . import stripproject as SP

log = logging.getLogger("sala_web")

DIR_NAME = "matters"
BODY_MAX = 4000                 # characters of a message's words the answer carries
KEEP_MS = 90 * 86400 * 1000     # the writes of the transcript are kept as long as the chat store's live window
FIRST_READ = 32 << 20           # how much of a transcript's end the first read takes
STALE_S = 300.0                 # an open item the board feed does not hold is read again after this long
READS_MAX = 12                  # items read from the board in one background round
LISTED = ("ready", "undelivered", "preparing", "working")


# ── item names ──────────────────────────────────────────────────────────────────────────────────────────────

def canon(item: str, home: str) -> str:
    """One spelling of an item id: lowercase, the older `board#N` of the home board under the home board's name."""
    board, mark, n = item.lower().rpartition("#")
    return f"{home.lower() if board == 'board' and home else board}{mark}{n}"


_NAMED = re.compile(r"(?<![0-9A-Za-z_-])([A-Za-z][A-Za-z0-9_-]{0,39})#([1-9][0-9]{0,8})(?![0-9A-Za-z_-])")


def mentioned(text: str, boards: dict[str, str], home: str) -> list[str]:
    """The items `text` names, in the order first named: `<board>#N` for a board of `boards` ({name: web address}), or
    an item page's address under one. A bare `#N` is no item (it is how a pull request is written)."""
    known = {b.lower() for b in boards} | {"board"}
    found = [(m.start(), f"{m.group(1)}#{m.group(2)}")
             for m in _NAMED.finditer(text or "") if m.group(1).lower() in known]
    for name, web in boards.items():
        if web:
            page = re.escape(web.rstrip("/")) + r"/items/([1-9][0-9]{0,8})(?![0-9])"
            found += [(m.start(), f"{name}#{m.group(1)}") for m in re.finditer(page, text or "")]
    return list(dict.fromkeys(canon(i, home) for _, i in sorted(found)))


# ── what the transcript shows the board was told ────────────────────────────────────────────────────────────

_TOOL = re.compile(r"(?i)stackshot__(?:create|update|complete)$")
_IN_CODE_CALL = re.compile(r"\bstackshot_(?:create|update|complete)\b")
_DONE_WORDS = r"(?:created|updated|completed)\s+\[?([A-Za-z][\w-]*#[1-9][0-9]*)"
_DIRECT = re.compile(r"\A\s*(?:\{\s*\"\w+\"\s*:\s*\")?" + _DONE_WORDS)
_IN_CODE = re.compile(r"(?:\A|\"|\n|\\n)\s*" + _DONE_WORDS)
_FILED = re.compile(r"request item \[?([A-Za-z][\w-]*#[1-9][0-9]*)[^\n]{0,200}?"
                    r"(?:filed for this request|already records this request)")


def _calls(block: dict) -> list[str]:
    """What a tool call is to the board: "write" (a create, update or complete), "message" (a send the board may file as
    an item); [] for any other."""
    name, inp = block.get("name") or "", block.get("input")
    if not isinstance(inp, dict):
        return []
    code = inp.get("code")
    out = []
    if _TOOL.search(name):
        out.append("write")
    elif isinstance(code, str) and _IN_CODE_CALL.search(code):
        out.append("write-code")
    if SF._message_text(name, inp) is not None:
        out.append("message")
    return out


def _result(block: dict) -> str:
    content = block.get("content")
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(c.get("text") or "" for c in content if isinstance(c, dict) and c.get("type") == "text")


def writes_in(lines: list[bytes], pending: dict[str, list[str]]) -> list[tuple[int, str]]:
    """[(epoch ms of the result, item id)] of the transcript lines `lines`. `pending` ({tool use id: what the call is})
    carries the calls still unanswered between two reads."""
    out: list[tuple[int, str]] = []
    for raw in lines:
        if b"stackshot" not in raw.lower() and not any(i.encode() in raw for i in pending):
            continue
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(d, dict) or d.get("isSidechain"):
            continue
        msg = d.get("message")
        content = msg.get("content") if isinstance(msg, dict) else None
        ts = CT._ms(d.get("timestamp"))
        for b in content if isinstance(content, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and d.get("type") == "assistant" and isinstance(b.get("id"), str):
                if kinds := _calls(b):
                    pending[b["id"]] = kinds
            elif b.get("type") == "tool_result":
                kinds = pending.pop(b.get("tool_use_id") or "", [])
                if not kinds or ts is None or b.get("is_error"):
                    continue
                text, ids = _result(b), []
                if "write" in kinds and (m := _DIRECT.match(text)):
                    ids.append(m.group(1))
                if "write-code" in kinds:
                    ids += _IN_CODE.findall(text)
                if "message" in kinds:
                    ids += _FILED.findall(text)
                out += [(ts, i) for i in dict.fromkeys(ids)]
    return out


def scan(path: Path, seen: dict) -> list[tuple[int, str]]:
    """`writes_in` of what `path` gained since the last call with the same `seen` (the caller's per-path state). A line
    still being written is read next time."""
    try:
        st = path.stat()
        had = seen.get(str(path))
        if had is None or had["ino"] != st.st_ino or st.st_size < had["at"]:
            had = seen[str(path)] = {"ino": st.st_ino, "at": max(0, st.st_size - FIRST_READ), "pending": {}}
        if st.st_size <= had["at"]:
            return []
        with path.open("rb") as f:
            f.seek(had["at"])
            data = f.read(st.st_size - had["at"])
    except OSError:
        return []
    whole = data.rfind(b"\n") + 1
    had["at"] += whole
    return writes_in(data[:whole].split(b"\n"), had["pending"])


# ── the exchanges, from the chat store ──────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Reply:
    id: str
    ts: int
    body: str
    interim: bool


@dataclass
class Message:
    id: str
    sent: int
    body: str
    read: int               # when the session read it
    turn: int               # the number of turn ends before that
    on_the_way: bool = False
    lost: bool = False
    replies: list[Reply] = field(default_factory=list)


@dataclass
class Chat:
    messages: list[Message]                  # in the order he sent them
    reply_turn: dict[str, int]               # reply id -> its turn
    turn_ends: list[int]                     # the time of each turn end
    asked: dict[str, str]                    # promise record id -> the message it was made for
    since: int                               # the time of the window's first line


def _turn_ends(raw: list[dict]) -> list[int]:
    ends: list[int] = []
    fed = False
    for i, r in enumerate(raw):
        if r.get("kind") == "turn_end":
            if r.get("continued") and ends and not fed:      # the Stop before this one was blocked: one turn
                ends.pop()
            ends.append(i)
            fed = False
        elif r.get("kind") == "claim" or (
                r.get("kind") == "text" and r.get("from") in ("user", "other") and r.get("src") != "web"):
            fed = True
    return ends


def read_chat(raw: list[dict], records: list[dict], released: dict, on_the_way: set[str], lost: set[str]) -> Chat:
    """The store lines `raw` (chatstore._raw, control lines included) as messages with their replies (EXCHANGE, the
    module's text). `on_the_way` and `lost`: the line ids of the messages the outbox holds unsent, and failed to send
    (outbox.line_states)."""
    rows = CS._fold(raw, True)
    by_id = {r["id"]: r for r in rows}
    ends = _turn_ends(raw)
    claims = {r.get("ref"): (i, r.get("ts")) for i, r in enumerate(raw) if r.get("kind") == "claim"}
    typed = [(i, CS._claim_words(r.get("body") or ""), r.get("ts") or 0) for i, r in enumerate(raw)
             if r.get("kind") == "text" and r.get("from") == "user" and r.get("src") != "web"]
    found: list[tuple[int, Message]] = []      # (the line the session read it at, the message)
    for i, r in enumerate(raw):
        row = by_id.get(r.get("id")) if r.get("kind") == "text" and r.get("from") == "user" else None
        if row is None or CS.chat_code(row) != "owner":
            continue
        body = CK.unstamp(row["body"]).strip()
        if CS._SLASH_COMMAND.match(body):
            continue
        claim, ts = claims.get(row["id"]), row.get("ts") or 0
        way, gone = claim is None and row["id"] in on_the_way, claim is None and row["id"] in lost
        if claim is None and not way and not gone and row.get("src") == "web":
            if any(j > i and 0 <= at - ts <= CS.JOIN_MS and CS._carries(words, row) for j, words, at in typed):
                continue      # the terminal's copy stands for it
        at, read = (len(raw), ts) if way or gone else (claim[0], claim[1] or ts) if claim else (i, ts)
        found.append((at, Message(row["id"], ts, body, read, bisect.bisect_left(ends, at), way, gone)))
    messages = sorted((m for _, m in found), key=lambda m: m.sent)
    asked = {r["id"]: r["asked"]["id"] for r in records if (r.get("asked") or {}).get("id")}
    message_of = {m.id: m for m in messages}
    states = CS.send_states(rows, released)
    reply_turn: dict[str, int] = {}
    for i, r in enumerate(raw):
        row = by_id.get(r.get("id")) if r.get("kind") == "text" and r.get("from") not in ("user", "other") else None
        code = CS.chat_code(row) if row is not None else ""
        if row is None or not code or states.get(row["id"]) in (DQ.WITHDRAWN, DQ.FOLDED):
            continue
        turn = bisect.bisect_left(ends, i)
        named = [*(row.get("kept") or []), *str(row.get("reply_to") or "").split(","), row["id"]]
        to = list({asked[n]: message_of[asked[n]] for n in named if asked.get(n) in message_of}.values())
        if not to and not row.get("summary_of"):
            near = [(at, m) for at, m in found if at < i and m.turn == turn]
            to = [max(near, key=lambda x: x[0])[1]] if near else []
        if not to:
            continue
        body = CS.SEND_LEAD.sub("", CT.split_label(CT.strip_markers(row["body"]))[1], count=1).strip()
        reply = Reply(row["id"], row.get("ts") or 0, body, row.get("label") == "pre-answer")
        reply_turn[reply.id] = turn
        for m in to:
            m.replies.append(reply)
    return Chat(messages, reply_turn, [raw[i].get("ts") or 0 for i in ends], asked,
                (raw[0].get("ts") or 0) if raw else 0)


# ── matters ─────────────────────────────────────────────────────────────────────────────────────────────────

def group(chat: Chat, writes: list[tuple[int, str]], boards: dict[str, str],
          home: str) -> list[tuple[list[Message], list[str]]]:
    """[(the messages of a matter, the one that heads it first; its items in the order they came up)] (ITEMS OF AN
    EXCHANGE and ONE ITEM, ONE MATTER)."""
    msgs = chat.messages
    events: list[tuple[int, int, str]] = [(r.ts, n, item) for n, m in enumerate(msgs) for r in m.replies
                                          for item in mentioned(r.body, boards, home)]
    for ts, item in writes:
        if ts < chat.since:      # the window rolled past its exchange (KEEP_MS outlasts it)
            continue
        turn = bisect.bisect_left(chat.turn_ends, ts)
        after = [(r.ts, n) for n, m in enumerate(msgs) for r in m.replies
                 if chat.reply_turn[r.id] == turn and r.ts >= ts]
        if after:
            n = min(after)[1]
        else:
            before = [(m.read, n) for n, m in enumerate(msgs) if m.turn == turn and m.read <= ts]
            if not before:
                continue
            n = max(before)[1]
        events.append((ts, n, canon(item, home)))
    events.sort(key=lambda e: (e[0], e[1]))
    owner: dict[str, int] = {}
    items_of: dict[int, list[str]] = {}
    for _, n, item in events:
        owner.setdefault(item, n)
        items_of.setdefault(n, []).append(item)
    head = list(range(len(msgs)))
    for n, m in enumerate(msgs):
        mine = [*dict.fromkeys(items_of.get(n, []))]
        if any(owner[i] == n for i in mine):
            continue
        said = mentioned(m.body, boards, home)
        old = [i for i in [*said, *mine] if owner.get(i, n) < n]
        homes = {head[owner[i]] for i in old}
        if len(homes) > 1:
            homes = {head[owner[i]] for i in old if i in said}
        if len(homes) == 1:
            head[n] = homes.pop()
    return [([m for n, m in enumerate(msgs) if head[n] == h], [i for i, n in owner.items() if head[n] == h])
            for h in sorted(set(head))]


def _title(body: str) -> str:
    return SP.title_of(body) or SP.head_of(body)


def _label(item: str, home: str) -> str:
    """How the page writes an item's number: `#N` for the home board's, else the board with it."""
    board, _, n = item.rpartition("#")
    return f"#{n}" if board == (home.lower() or "board") else item


def _panel_keys(row: dict) -> set[str]:
    """Every id a row of the waiting panel stands for: its records, its replies and his message."""
    entries = (row.get("reqs") or []) + [row]
    return {str(e[k]) for e in entries for k in ("id", "answer", "answer_mid", "mid") if e.get(k)}


def _opening(rows: list[dict]) -> dict:
    """What a press on a ready matter opens. Of the waiting panel's rows, and the records a merged row stands for: the
    one a press may open, else one whose answer can be gone to."""
    entries = [e for row in rows for e in (row.get("reqs") or [row]) if e.get("state") != "working"]
    best = max(entries or rows, key=lambda e: bool(e.get("pressable")))
    keep = ("answer", "pressable", "answer_mid", "mid", "writing")
    return {k: best[k] for k in keep if best.get(k)}


def build(chat: Chat, matters: list[tuple[list[Message], list[str]]], items: dict[str, dict], records: list[dict],
          panel: list[dict], running: bool, now_ms: int, zone: object, home: str) -> dict:
    """{"open", "waiting", "done": rows, newest first, "partial": an item's state could not be read} (STATE, the
    module's text). `items`: {id: {"state": working, waiting, yours or done; "subject", "url", "who", "next", "done_at"
    (ms)}}; `panel`: the rows of the waiting panel (promiserows.compute), each of which is listed, on a matter or else
    by itself; `running`: the session is in a turn now."""
    midnight = CT.day_start_ms(now_ms, zone)
    promised = [r for r in records if r.get("state") != PM.VOID and r.get("why") != PM.REMOVED]
    out: dict = {"open": [], "waiting": [], "done": [], "partial": False}
    used: set[int] = set()
    open_turn = len(chat.turn_ends)
    for msgs, ids in matters:
        head = msgs[0]
        his = {m.id for m in msgs}
        keys = his | {r.id for m in msgs for r in m.replies} | {k for k, v in chat.asked.items() if v in his}
        hits = [n for n, row in enumerate(panel) if keys & _panel_keys(row)]
        used.update(hits)
        seen = [panel[n] for n in hits if panel[n].get("state") != "working"]
        facts = [{"id": i, "label": _label(i, home), **items.get(i, {"state": "unknown"})} for i in ids]
        shown = [f for f in facts if f["state"] != "yours"]
        named: dict | None = None
        state = ""
        if seen:
            state = "ready"
        elif any(m.lost and not m.replies for m in msgs):
            state = "undelivered"
        elif hits or any(m.on_the_way or (running and m.turn == open_turn and not m.replies) for m in msgs):
            state = "preparing"
        for want in ("working", "waiting"):
            if named is None:
                named = next((f for f in facts if f["state"] == want), None)
                state = state or (want if named else "")
        real = [r for r in head.replies if not r.interim]
        answer = max(real or head.replies, key=lambda r: r.ts, default=None)
        if not state:
            if any(f["state"] == "unknown" for f in facts):
                out["partial"] = True
                continue
            if facts and len(shown) != len(facts):
                continue      # his move: the top bar has it
            was_owed = any((r.get("asked") or {}).get("id") in his for r in promised)
            if not facts and not (was_owed and answer):
                continue
            end = max([answer.ts if answer else 0, *(f.get("done_at") or 0 for f in facts)])
            if end < midnight:
                continue
            state = "done"
        keep = ("id", "label", "url", "subject", "state", "who", "next")
        row = {"id": head.id, "state": state, "text": _title(head.body), "message": head.body[:BODY_MAX],
               "sent": head.sent // 1000, "items": [{k: f[k] for k in keep if f.get(k)} for f in shown],
               "later": [{"id": m.id, "at": m.sent // 1000, "text": m.body[:BODY_MAX]} for m in msgs[1:]]}
        if answer:
            row["answer"] = {"id": answer.id, "at": answer.ts // 1000, "head": SP.head_of(answer.body),
                             "interim": answer.interim}
        if named:
            row["item"] = {k: named[k] for k in ("id", "label", "url") if named.get(k)}
        if seen:
            row["open"] = _opening(seen)
        out["open" if state in LISTED else state].append(row)
    for n, p in enumerate(panel):      # a row of no matter (a held message he did not ask for, say) stays reachable
        if n not in used:
            working = p.get("state") == "working"
            out["open"].append({"id": str(p.get("id") or p.get("answer")), "loose": True,
                                "state": "preparing" if working else "ready",
                                "text": p.get("text") or "", "sent": p.get("sent") or 0, "items": [], "later": [],
                                **({} if working else {"open": _opening([p])})})
    for rows in (out["open"], out["waiting"], out["done"]):
        rows.sort(key=lambda r: -r["sent"])
    return out


# ── items ───────────────────────────────────────────────────────────────────────────────────────────────────

_LISTS = {"your-move": "yours", "agents": "working", "waiting": "waiting"}


def feed_items(board_doc: dict, home: str) -> dict[str, dict]:
    """{id: fact} of the open items of the board feed (board.BoardCache)."""
    out: dict[str, dict] = {}
    sessions = board_doc.get("sessions") if isinstance(board_doc, dict) else None
    for entry in (sessions or {}).values():
        for it in entry.get("items", []) if isinstance(entry, dict) else []:
            mover = it.get("mover") or {}
            unlisted = "yours" if it.get("waiting") else "waiting" if it.get("held") else "working"
            out[canon(str(it.get("id")), home)] = {
                "state": _LISTS.get(it.get("list") or "") or unlisted, "subject": it.get("subject") or "",
                "url": it.get("url") or "", "next": it.get("next") or "",
                "who": mover.get("who") if mover.get("kind") in ("session", "outside") else ""}
    return out


def read_fact(body: dict, url: str) -> dict | None:
    """The fact of one item as the item read gives it (itempanel.parse); None when its state is none of the known."""
    state = "done" if body.get("state") == "closed" else _LISTS.get(body.get("state") or "")
    if not state:
        return None
    updated, at = body.get("updated"), 0
    if isinstance(updated, (int, float)):
        at = int(updated * 1000)
    elif isinstance(updated, str) and updated:
        try:
            at = int(datetime.fromisoformat(updated.replace("Z", "+00:00")).timestamp() * 1000)
        except ValueError:
            at = 0
    who = "" if state == "done" else body.get("mover") or ""
    return {"state": state, "subject": body.get("title") or "", "url": url, "who": who,
            **({"done_at": at} if state == "done" else {})}


# ── the kept record and the whole read ──────────────────────────────────────────────────────────────────────

def _load(path: Path) -> dict:
    try:
        d = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        d = None
    d = d if isinstance(d, dict) else {}
    writes = [w for w in d.get("writes") or [] if isinstance(w, list) and len(w) == 2]
    return {"writes": writes, "items": dict(d.get("items") or {})}


def _save(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    finally:
        os.close(fd)
    os.replace(tmp, path)


def _background(work: Callable[[], None]) -> None:
    threading.Thread(target=work, daemon=True, name="matter-items").start()


class Matters:
    """The matters of the chat session. Keeps, in <state>/chat-record/matters/<stem>.json, the board writes read from
    its transcripts (a transcript ends when the session is recycled; what it showed stays) and the last known fact of
    each item. No request waits for the board: an item the feed does not hold is read in the background (`spawn`) and
    shows from the next call."""

    def __init__(self, spawn: Callable[[Callable[[], None]], None] = _background):
        self._lock = threading.Lock()
        self._seen: dict = {}
        self._chat: tuple | None = None      # (what it was read from, the Chat)
        self._reading = False
        self._spawn = spawn

    def doc(self, *, root: Path, name: str, transcript: Path | None, board_doc: dict, panel: list[dict],
            on_the_way: set[str], lost: set[str], running: bool, boards: dict[str, str], home: str,
            read_item: Callable[[str], dict | None], now_ms: int, zone: object) -> dict | None:
        """The matters of session `name` (`build`'s answer); None when there is no row. `read_item(id)` reads one item
        from its board (blocking; None: no answer)."""
        stem = CS.write_stem(root, name)
        records = [r for _, r in PM.of_session(root, name)]
        chat = self._read_chat(root, name, stem, records, on_the_way, lost)
        path = Path(root) / RC.DIR_NAME / DIR_NAME / f"{stem}.json"
        with self._lock:
            kept = _load(path)
            had = json.dumps(kept, sort_keys=True)
            new = scan(transcript, self._seen) if transcript is not None else []
            writes = {(int(t), str(i)) for t, i in [*kept["writes"], *new] if t >= now_ms - KEEP_MS}
            kept["writes"] = [list(w) for w in sorted(writes)]
            matters = group(chat, sorted(writes), boards, home)
            feed = feed_items(board_doc, home)
            wanted = list(dict.fromkeys(i for _, ids in reversed(matters) for i in ids))
            kept["items"] = {i: kept["items"][i] for i in wanted if i in kept["items"]}
            for i in wanted:
                if i in feed:
                    kept["items"][i] = {**feed[i], "at": (kept["items"].get(i) or {}).get("at", 0)}
            stale = [i for i in wanted if i not in feed and self._is_stale(kept["items"].get(i), now_ms)]
            if json.dumps(kept, sort_keys=True) != had:
                _save(path, kept)
            start = bool(stale) and not self._reading
            if start:
                self._reading = True
        if start:
            self._spawn(lambda: self._read(path, stale[:READS_MAX], read_item, now_ms))
        out = build(chat, matters, kept["items"], records, panel, running, now_ms, zone, home)
        return out if out["open"] or out["waiting"] or out["done"] or out["partial"] else None

    @staticmethod
    def _is_stale(fact: dict | None, now_ms: int) -> bool:
        return fact is None or (fact.get("state") != "done" and now_ms / 1000 - fact.get("at", 0) > STALE_S)

    def _read_chat(self, root: Path, name: str, stem: str, records: list[dict], on_the_way: set[str],
                   lost: set[str]) -> Chat:
        """`read_chat`, read again only when the store file or what it is read with changed: the page asks every few
        seconds."""
        try:
            st = CS.live_path(root, name).stat()
            stamp = (st.st_ino, st.st_size, st.st_mtime_ns)
        except OSError:
            stamp = None
        released = SUP.released_at(root)
        unsent = CS.unsent_stands(root, name, stem)
        asked = tuple(sorted((r["id"], (r.get("asked") or {}).get("id") or "") for r in records))
        key = (stem, stamp, unsent, tuple(sorted(released)), asked, frozenset(on_the_way), frozenset(lost))
        if self._chat is None or self._chat[0] != key:
            raw = CS.as_read(CS._raw(root, name, stem=stem), unsent)
            self._chat = (key, read_chat(raw, records, released, on_the_way, lost))
        return self._chat[1]

    def _read(self, path: Path, ids: list[str], read_item: Callable[[str], dict | None], now_ms: int) -> None:
        try:
            got: dict[str, dict | None] = {}
            for i in ids:
                try:
                    got[i] = read_item(i)
                except Exception as e:      # one item's trouble is a log line; the others are read
                    log.warning("matters: item not read: %s", type(e).__name__)
                    got[i] = None
            with self._lock:
                kept = _load(path)
                for i, fact in got.items():      # no answer: the item keeps its last fact, asked again after STALE_S
                    kept["items"][i] = {**(fact or kept["items"].get(i) or {"state": "unknown"}), "at": now_ms / 1000}
                _save(path, kept)
        except OSError as e:
            log.warning("matters: items not kept: %s", type(e).__name__)
        finally:
            with self._lock:
                self._reading = False
