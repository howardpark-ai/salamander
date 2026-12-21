"""The facts of the strip (stripproject.py) read from the files: `read_facts(transcript, chat_rendered_paths, now, since)` (stage G4a-3a).

Nothing here draws, stores or decides a row; the same files give the same facts. No global, lock or thread: pure functions and a `cache` dict the caller keeps.
Only stripsource.py calls it. The `session` fact (alive, asleep, dead; the G1 flag) is not in a file read here: the caller sets it.

What each fact is, in the session's transcript (each rule was checked against real transcripts):

  messages  a `user` line of origin.kind "human" (not isMeta), and an attachment of type queued_command with a human origin (typed while the session was busy),
            read by chatturns.classify_user: `promptSource` typed and queued both count, a line that starts with sala's mark never does (sala's own lines carry
            origin human too), a slash or `!` command does, a peer (origin peer, isMeta) and a task notice never do. A line of a sidechain is no fact at all.
  launched  an assistant `tool_use` block (its id, `toolu_...`, is the launch id; its turn is the turn of the assistant line that carries it):
              Agent that runs in the background           -> "agent"   (a foreground Agent answers in its own tool result and sends no notice)
              Bash with run_in_background true            -> "bash"
              a stackshot message, found by the call's own text (sessions send through the Portal: `portal_codemode_execute` whose code calls
              `stackshot_message`), or a tool named for it -> "message", with `text` the text it sends
            Monitor is left out: its notices are events of a watch, not an end of work.
  created   a board item the session made: a stackshot create, found like a message (`portal_codemode_execute` whose code calls `stackshot_create`, or a tool
            named `...stackshot__create`), whose tool result says `created [name#N](...)` (plain text, or the Portal's JSON `{"result": "created ..."}` or `{"create": "created ..."}`). A result
            that starts with Refused or Error, or none, makes nothing. {id: the call's tool_use id, ts and turn of the call, board: the `board:` argument of the
            call (else the name in the result), item: N}. A fact beside the others; with a `mover` it also gives a "create" launch (see ends).
  ends      a task notice (a user line of origin task-notification, or a queued_command attachment of commandMode task-notification): `tool-use-id` is the end's
            id, `status` completed -> done, killed -> stopped, anything else (failed and the rest) -> failed. A notice with no tool-use-id takes the launch its
            `task-id` was paired with (by an earlier notice that carried both, or by the launch's own result, `agentId: ...`), and is dropped when none is known
            (about one in eight carries none: the real end of an agent that stopped while its children ran), and so is one whose summary says the agent "is waiting on its own background work": it is not an end. A peer's reply to a stackshot
            message ends by id (stackshot's message id, live since Dec 8th 2026): the sender's tool result says `message id m-xxxxxxxx` (the result's own
            tool_use_id names the launch), and a peer line whose FIRST line (the header) ends ` · re m-xxxxxxxx` is the reply to it. A launch whose messages
            all have such a reply ends at the last of them, status done. A message with no id in its result, or a reply with no `re` (a header from before the
            ids, one the router dropped it from, or a held line, which carries none), ends nothing: stackshot's old sender-and-window pairing is not repeated here.
            Three more ends of a message launch: a LATER native cross-session message (`<cross-session-message from-name="X">`) from the peer it was sent to
            (`to:` of the call); a later notice (native, board or other source) that `name#N` "was completed/closed/superseded" for every item the message
            text names; and a later native cross-session message from ANY peer (not stackshot or sala) that relays the result: its text names every board item
            the launch text names (the launch names at least one) or, when the launch names none, names the addressee `to` as a whole name (no letter, digit,
            `_` or `-` beside it, any case; `infra-general` is not in `infra-general-2`). The launch told the addressee to answer a third session, who wrote
            instead. The earliest end wins. A create with a `mover:` is a "create" launch (`ref` the item) that ends on such a notice for its item; the board's
            state of the item ends or hides it in stripsource/panelrows.
  replies   an assistant line of the session's own model that is a final reply by chatturns.reply_of (strict): uuid, time, turn, and `void: true` when it
            has no words to draw (empty, or the stub chatkeep.is_stub names), or when a Stop hook refused it (chatkeep.is_refusal: the feedback line, or a
            `stop_hook_summary` with a non-empty `hookErrors`, comes right after it in its turn, and the chat drops such a reply for good): it is no answer,
            so it never makes or keeps a row. `text` is the first TEXT_KEPT characters of the reply as the chat shows it (label off, white space
            folded; none on a void one): the answer-ready line's `reply_head`.
  replied   a peer's first reply to each stackshot message, by the id its header names: {id, ts, turn} (the session's own reply of that turn is the reply to
            the message; stripproject.reply_status says whether it was drawn)
  drawn     the `assistant` and `user` lines of chat-rendered.log and chat-rendered.log.1 (chatrendered.drawn_lines). A message missing there is "not known
            drawn", never "not drawn" (the log began at some moment, and a rotated copy is only so long).

A turn is the one chatturns.build_turns draws: a human line opens a turn (or joins the open one); something else (a notice, a peer line) opens one when none is
open; a final reply closes it. The turn id is the uuid of the line that opened it. A line with no turn open before it (the window began after it) has turn None.

Reading bound: the transcript is read from its end in growing windows (chatturns.WINDOW_FIRST, 4x, up to WINDOW_CAP), until the window reaches back past `since`
(the time of the oldest open row, or a day), so a launch before the window whose notice lies inside is not lost to a window that starts too late. The read is
cached per transcript by (device, inode, size, mtime): an unchanged transcript costs one stat, and a cached read is used again when it reached back far enough
or stopped at the cap (no later read of the same file would reach further).

Two keys beyond the facts say what the read covered (stage G4a-3b-i): `window_capped` is True when the read stopped at the cap before `since`, so a launch older
than `oldest_covered` (epoch seconds of the window's first line; None when the whole file was read) is not among the facts and its notice would be an end of no launch.
It follows the `since` asked, also on a cached read.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

from . import chatrendered as CR
from . import chatturns as CT
from . import stripproject as SP

DAY = 24 * 3600.0
WAITING = "is waiting on its own background work"
MAX_TEXT = 4000                 # a message launch's text, as far as it is kept
CACHE_ENTRIES = 8
INC_SIG = 64                    # how many bytes before the end of a read are kept to check that the file only grew
INC_MAX = 1 << 20               # a transcript that grew by more than this since its last whole read is read again (the window then starts where it would)
TEXT_KEPT = 200      # a reply fact keeps this many characters of its folded text (the answer-ready line shows the first 60)
_FACT_KEYS = ("messages", "launched", "ends", "replies", "created", "replied")
_STATUS = {"completed": "done", "killed": "stopped"}
_MSG_ID_OF_RESULT = re.compile(r"message id (m-[0-9a-f]{8})\b")      # no `\b` before: the Portal's result holds a literal backslash-n right before it, and n and m are both word characters
_AGENT_ID = re.compile(r"\bagentId:\s*([\w-]+)")      # a background launch's tool result names the agent's task id
RELAYS_KEPT = 256               # native cross-session messages a walk keeps for the relay end (the oldest go first); each keeps RELAY_TEXT characters
RELAY_TEXT = 2000
TASKS_KEPT = 512                # task id -> launch id pairs a walk keeps (the oldest go first)
_REPLY_HEADER = re.compile(r"\s·\sre\s(m-[0-9a-f]{8})\s*$")
_CREATED = re.compile(r'\A\s*(?:\{\s*"(?:result|create)"\s*:\s*")?created\s+\[([A-Za-z][\w-]*)#(\d+)\]')
_BOARD_ARG = re.compile(r'\bboard\s*:\s*["\']([\w-]+)["\']')
_MOVER_ARG = re.compile(r'["\']?\bmover["\']?\s*:\s*["\']([^"\'\s][^"\']*)["\']')
_TO_ARG = re.compile(r'["\']?\bto["\']?\s*:\s*["\']([\w.-]+)["\']')
_DONE_NOTICE = re.compile(r"\b([A-Za-z][\w-]{2,}#\d+)\s+(?:was|has been|is)\s+(?:completed|closed|superseded|dropped)\b", re.I)    # `demo#12 was completed`: a notice that an item is over
_TEXT_ARG = re.compile(r'\btext\s*:\s*"((?:[^"\\]|\\.)*)"')


def _tag(text: str, name: str) -> str:
    m = re.search(rf"<{name}>(.*?)</{name}>", text, re.S)
    return m.group(1).strip() if m else ""


def _background(v: object) -> bool:
    return v is True or (isinstance(v, str) and v.strip().lower() == "true")


def _message_text(name: str, inp: dict) -> str | None:
    """The text a stackshot message sends when this tool call is one, else None. Found by the call's text, not by a tool name: the Portal's one tool carries it."""
    code = inp.get("code")
    if isinstance(code, str) and "stackshot_message" in code:
        parts = [m.replace('\\"', '"').replace("\\n", "\n") for m in _TEXT_ARG.findall(code)]
        return ("\n".join(parts) if parts else code)[:MAX_TEXT]
    if "stackshot_message" in name or name == "mcp__stackshot__message":    # a pane on the board server directly: server `stackshot`, tool `message`
        t = inp.get("text")
        return t[:MAX_TEXT] if isinstance(t, str) else ""
    return None


def _recipient(code: str) -> str:
    """The `to` a stackshot message call names, lowercased ("" when it names none, or more than a name)."""
    m = _TO_ARG.search(code)
    return m.group(1).lower() if m else ""


def _create_call(name: str, inp: dict) -> tuple[str, str] | None:
    """(the board a stackshot create call names ("" when it names none), its `mover` ("" when it names none: then the item is no work the agent took)), or None when the call
    is no create. Found by the call's text, as `_message_text` does."""
    code = inp.get("code")
    if isinstance(code, str) and "stackshot_create" in code:
        b, mv = _BOARD_ARG.search(code), _MOVER_ARG.search(code)
        return (b.group(1) if b else ""), (mv.group(1).strip() if mv else "")
    if name.endswith(("stackshot__create", "Stackshot__create")):
        b, mv = inp.get("board"), inp.get("mover")
        return (b if isinstance(b, str) else ""), (mv.strip() if isinstance(mv, str) else "")
    return None


def _launches(d: dict, turn: str | None, ts: float) -> list[dict]:
    msg = d.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    out = []
    for b in content if isinstance(content, list) else ():
        if not isinstance(b, dict) or b.get("type") != "tool_use" or not isinstance(b.get("id"), str):
            continue
        name, inp = str(b.get("name") or ""), b.get("input") if isinstance(b.get("input"), dict) else {}
        row = {"id": b["id"], "ts": ts, "turn": turn}
        text = _message_text(name, inp)
        if text is not None:
            code = inp.get("code")
            to = _recipient(code) if isinstance(code, str) else (inp["to"].strip().lower() if isinstance(inp.get("to"), str) else "")
            out.append({**row, "kind": "message", "text": text, **({"to": to} if to else {})})
        elif name in ("Agent", "Task") and _background(inp.get("run_in_background")):
            out.append({**row, "kind": "agent"})
        elif name == "Bash" and _background(inp.get("run_in_background")):
            out.append({**row, "kind": "bash"})
    return out


def _result_texts(d: dict) -> list[tuple[str, str]]:
    """[(tool_use_id, text)] of the tool results of a user line."""
    msg = d.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    out = []
    for b in content if isinstance(content, list) else ():
        if not isinstance(b, dict) or b.get("type") != "tool_result" or not isinstance(b.get("tool_use_id"), str):
            continue
        c = b.get("content")
        if isinstance(c, list):
            c = "\n".join(x["text"] for x in c if isinstance(x, dict) and isinstance(x.get("text"), str))
        out.append((b["tool_use_id"], c if isinstance(c, str) else ""))
    return out


def _result_ids(d: dict) -> dict[str, list[str]]:
    """{tool_use_id: [message ids]} of the tool results of a user line that say `message id m-...` (the sender's result of a stackshot message)."""
    out: dict[str, list[str]] = {}
    for k, c in _result_texts(d):
        for i in _MSG_ID_OF_RESULT.findall(c):
            if i not in out.setdefault(k, []):
                out[k].append(i)
    return out


def _reply_to(text: str) -> str:
    """The id of the message a peer line answers: the header (the line's first) ends ` · re m-xxxxxxxx`; "" for none."""
    lines = text.lstrip().split("\n")
    # the header is the first line, or (a peer line as the CLI writes it: `Another Claude session sent a message:`, `from: NAME`, then the header) the `[stackshot message]` line within the first few
    for ln in lines[:4]:
        if ln is lines[0] or ln.startswith("[stackshot message]"):
            m = _REPLY_HEADER.search(ln)
            if m:
                return m.group(1)
    return ""


def _message_ends(launches: list[dict], sent: dict[str, list[str]], replied: dict[str, tuple[float, str | None]]) -> list[dict]:
    """The ends the ids give: a message launch whose result named its message ids, every one answered, ends at the last answer (done)."""
    out = []
    for w in launches:
        ids = sent.get(w["id"])
        if w["kind"] != "message" or not ids or not all(i in replied for i in ids):
            continue
        ts, turn = max((replied[i] for i in ids), key=lambda r: r[0])
        out.append({"id": w["id"], "ts": ts, "turn": turn, "status": "done"})
    return out


def _names(text: str, name: str) -> bool:
    """Does the lowercased `text` hold `name` as a whole name: no letter, digit, `_` or `-` right before or after it."""
    return bool(re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", text))


def _relay_hit(w: dict, refs: list[str], relays: list[tuple[float, str | None, frozenset[str], str]]) -> tuple[float, str | None] | None:
    """The first later cross-session message of any peer that relays the result of launch `w` (`relays`: [(time, turn, items named, lowercased text)] in file order):
    it names every item the launch text names (`refs`), or, with none named, the addressee as a whole name."""
    to = (w.get("to") or "").lower()
    if not refs and not to:
        return None
    for t, turn, items, text in relays:
        if t >= w["ts"] and (all(r in items for r in refs) if refs else _names(text, to)):
            return t, turn
    return None


def _native_ends(launches: list[dict], peers: dict[str, list[tuple[float, str | None]]], closed: dict[str, list[tuple[float, str | None]]],
                 relays: list[tuple[float, str | None, frozenset[str], str]] = ()) -> list[dict]:
    """The ends a native message gives a message launch (no `re m-...` header needed): a later cross-session message from the peer the launch was sent to (`peers`:
    the sender's name, lowercased -> [(time, turn)] in file order); a later notice that every item the launch's text names was completed, closed or superseded
    (`closed`: item `board#N`, lowercased -> [(time, turn)]); a later cross-session message of any peer that relays the result (`_relay_hit`). The first such line
    ends it, status done."""
    out = []
    for w in launches:
        if w["kind"] != "message":
            continue
        found = []
        hit = next(((t, turn) for t, turn in peers.get(w.get("to", ""), ()) if t >= w["ts"]), None) if w.get("to") else None
        if hit is not None:
            found.append(hit)
        refs = SP.named_items(w.get("text", ""))
        hit = _relay_hit(w, refs, relays)
        if hit is not None:
            found.append(hit)
        marks = [next(((t, turn) for t, turn in closed.get(r, ()) if t >= w["ts"]), None) for r in refs]
        if refs and all(m is not None for m in marks):
            found.append(max(marks, key=lambda m: m[0]))
        if found:
            ts, turn = min(found, key=lambda m: m[0])
            out.append({"id": w["id"], "ts": ts, "turn": turn, "status": "done"})
    return out


def _remember(tasks: dict[str, str], task: str, ident: str) -> None:
    """Pair a task id with its launch id, the newest last, at most TASKS_KEPT."""
    if task and ident:
        tasks.pop(task, None)
        tasks[task] = ident
        while len(tasks) > TASKS_KEPT:
            del tasks[next(iter(tasks))]


def _notice(text: str, ts: float, turn: str | None, tasks: dict[str, str]) -> dict | None:
    """The end a task notice records, or None for one that is no end (no launch id it can be tied to, or the agent waits on its own background work).
    The launch id is the notice's tool-use-id, else the one `tasks` pairs with its task-id: an agent that stops while its children run sends a waiting notice
    with both ids, then the real end with the task-id alone."""
    task, ident = _tag(text, "task-id"), _tag(text, "tool-use-id")
    _remember(tasks, task, ident)
    ident = ident or tasks.get(task, "")
    if not ident or WAITING in _tag(text, "summary"):
        return None
    return {"id": ident, "ts": ts, "turn": turn, "status": _STATUS.get(_tag(text, "status"), "failed")}


def _refusal(d: dict) -> bool:
    from . import chatkeep as CK     # here, not at the top: chatkeep imports the chat page, which imports stripsource and this module
    return CK.is_refusal(d)


class _Walk:
    """The walk over transcript lines in file order (messages, launched, ends, replies; no `drawn`), kept between calls so that lines appended to the file
    are fed on without a walk of the lines before them. `facts` is a snapshot: feeding on does not change what it returned."""

    def __init__(self, turns: bool = False) -> None:
        self.f: dict = {"messages": [], "launched": [], "ends": [], "replies": [], "created": []}
        self.creating: dict[str, tuple[float, str | None, str, str]] = {}   # create call id -> (its time, its turn, its `board:` argument, its `mover:`), until its result lands
        self.peers: dict[str, list[tuple[float, str | None]]] = {}    # a native cross-session message's sender (lowercased) -> [(time, turn)]: the end of a handoff sent to that peer
        self.relays: list[tuple[float, str | None, frozenset[str], str]] = []   # a native cross-session message of a peer: (time, turn, the items it names, its lowercased text up to RELAY_TEXT), at most RELAYS_KEPT
        self.closed: dict[str, list[tuple[float, str | None]]] = {}   # item `board#N` (lowercased) -> [(time, turn)] of the notices that said it was completed, closed or superseded
        self.tb = CT.TurnBuilder(True) if turns else None      # the turns of the same lines (chatcausal.py), fed on with the walk: no second read
        self.floor: int | None = None                           # the least start of a turn so far (ms), None before one with a time
        self.cur: str | None = None          # the turn the next line belongs to
        self.is_open = False
        self.human = False                   # the turn the next line belongs to is the owner's (he started it, or spoke into it): an empty-body reply of his turn is drawn, one of another's is not
        self.tasks: dict[str, str] = {}      # task id -> launch id, from a notice that carries both and from a launch's result (`agentId: ...`), at most TASKS_KEPT
        self.sent: dict[str, list[str]] = {}                       # launch id -> the ids of the messages its call sent
        self.replied: dict[str, tuple[float, str | None]] = {}     # message id -> (when a peer's reply to it landed, its turn); the first reply counts
        self.last: dict | None = None        # the reply just written, until a line that says something else: a refusal right after it voids it, in a later feed too

    def feed(self, lines: list[dict]) -> None:
        if self.tb is not None:
            n = len(self.tb.turns)
            self.tb.feed(lines)
            for t in self.tb.turns[n:]:
                if t.start_ts and (self.floor is None or t.start_ts < self.floor):
                    self.floor = t.start_ts
        f, sent, replied = self.f, self.sent, self.replied
        for d in lines:
            if not isinstance(d, dict) or d.get("isSidechain"):
                continue
            if self.last is not None:
                if _refusal(d):
                    self.last["void"] = True
                elif d.get("type") == "assistant" or (d.get("type") == "user" and CT.classify_user(d) is not None):
                    self.last = None
            if d.get("type") == "assistant":
                ms = CT._ms(d.get("timestamp"))
                if ms is None or not CT.from_model(d):
                    continue
                f["launched"] += _launches(d, self.cur, ms / 1000)
                content = d["message"].get("content") if isinstance(d.get("message"), dict) else None
                for b in content if isinstance(content, list) else ():
                    if isinstance(b, dict) and b.get("type") == "tool_use" and isinstance(b.get("id"), str):
                        made = _create_call(str(b.get("name") or ""), b.get("input") if isinstance(b.get("input"), dict) else {})
                        if made is not None:
                            self.creating[b["id"]] = (ms / 1000, self.cur, *made)
                r = CT.reply_of(d, True)
                if r is not None and r["uuid"] and r["ts"] is not None:
                    from . import chatkeep as CK     # here, not at the top: chatkeep imports the chat page, which imports stripsource and this module
                    void = not r["text"] or CK.is_void(r["text"], "human" if self.human else "other")      # no words to draw: the chat keeps it back as it keeps a stub (and, in a turn he did not start, a reply that is only the label and the footer)
                    f["replies"].append({"uuid": r["uuid"], "ts": r["ts"] / 1000, "turn": self.cur, **({"void": True} if void else {}),
                                         **({} if void else {"text": " ".join(CT.unlabeled(r["text"]).split())[:TEXT_KEPT]})})
                    self.last = f["replies"][-1]
                    self.is_open = False
                continue
            if d.get("type") == "user":
                for k, v in _result_ids(d).items():
                    sent.setdefault(k, []).extend(i for i in v if i not in sent[k])
                for k, c in _result_texts(d):
                    m = _AGENT_ID.search(c)
                    if m:
                        _remember(self.tasks, m.group(1), k)
                    made = self.creating.pop(k, None)
                    m = _CREATED.match(c) if made is not None else None
                    if m:
                        f["created"].append({"id": k, "ts": made[0], "turn": made[1], "board": made[2] or m.group(1), "item": int(m.group(2)), **({"mover": made[3]} if made[3] else {})})
            e = CT.classify_user(d)
            if e is None or not e["uuid"] or e["ts"] is None:
                continue
            ts = e["ts"] / 1000
            if e["by"] == "human":
                self.human = True
                if not (self.is_open and self.cur):
                    self.cur, self.is_open = e["uuid"], True
                if not CT.is_click(e["text"]):     # a click on a ready row (chatturns.is_click) is no message of his: no row of its own, and it moves nobody's gate
                    f["messages"].append({"id": e["uuid"], "ts": ts, "text": e["text"], "turn": self.cur})
                continue
            if e.get("cont") and self.cur and not self.is_open:
                self.is_open = True          # a hook's follow-up: the same turn goes on
            elif not self.is_open:
                self.cur, self.is_open, self.human = e["uuid"], True, False
            if e["src"]["kind"] == "task":
                end = _notice(e["text"], ts, self.cur, self.tasks)
                if end is not None:
                    f["ends"].append(end)
            elif e["src"]["kind"] != "sala":   # G4a-1: a peer's reply names the message it answers in its header (` · re m-...`); `_message_ends` pairs it by id
                rid = _reply_to(e["text"])
                if rid:
                    replied.setdefault(rid, (ts, self.cur))
                self._native(e, ts)

    def _native(self, e: dict, ts: float) -> None:
        """Keep what a native cross-session message (`<cross-session-message from-name="...">`) or a board notice says that ends a handoff: who wrote (a peer's note), and
        which items it says are over (`_DONE_NOTICE`)."""
        text = e["text"]
        m = CT._TAG_FROM_NAME.search(text) if "<cross-session-message" in text else None
        who = m.group(1).strip().lower() if m else ""
        if who and who not in ("stackshot", "sala"):
            self.peers.setdefault(who, []).append((ts, self.cur))
            self.relays.append((ts, self.cur, frozenset(SP.named_items(text)), text[:RELAY_TEXT].lower()))
            del self.relays[:-RELAYS_KEPT]
        if e["src"]["kind"] in ("session", "board", "other"):
            for r in _DONE_NOTICE.findall(text):
                self.closed.setdefault(r.lower(), []).append((ts, self.cur))

    def turns(self) -> tuple[list, int | None]:
        """(a copy of the turn list, the least start of a turn with a time): the kept builder's, or ([], None) for a walk that keeps none."""
        return (list(self.tb.turns), self.floor) if self.tb is not None else ([], None)

    def facts(self) -> dict:
        # a message launch carries the message ids its result named: the panel draws a row for a message only when it has them (stripsource.visible)
        launched = [({**w, "ids": list(self.sent[w["id"]])} if w["kind"] == "message" and self.sent.get(w["id"]) else w) for w in self.f["launched"]]
        # a create the session made with a mover is work it took as an item: a launch whose end is the item's (panelrows.py reads the board; a notice in the transcript ends it too)
        made = [{"id": c["id"], "ts": c["ts"], "turn": c["turn"], "kind": "create", "ref": f'{c["board"]}#{c["item"]}'.lower(), "ids": [f'create:{c["board"]}#{c["item"]}'.lower()]}
                for c in self.f["created"] if c.get("mover")]
        firsts = [(w, next(((t, turn) for t, turn in self.closed.get(w["ref"], ()) if t >= w["ts"]), None)) for w in made]
        made_ends = [{"id": w["id"], "ts": hit[0], "turn": hit[1], "status": "done"} for w, hit in firsts if hit is not None]
        launched = launched + made
        return {"messages": list(self.f["messages"]), "launched": launched,
                "ends": self.f["ends"] + _message_ends(launched, self.sent, self.replied) + _native_ends(launched, self.peers, self.closed, self.relays) + made_ends,
                "replies": [dict(r) for r in self.f["replies"]], "created": list(self.f["created"]),
                "replied": [{"id": i, "ts": t, "turn": turn} for i, (t, turn) in self.replied.items()]}     # copies: a later refusal marks the walk's own reply void, not a snapshot already returned


def _walk(lines: list[dict]) -> dict:
    """Facts from parsed transcript lines in file order (messages, launched, ends, replies; no `drawn`)."""
    w = _Walk()
    w.feed(lines)
    return w.facts()


def _first_ts(lines: list[dict]) -> float | None:
    for d in lines:
        ms = CT._ms(d.get("timestamp"))
        if ms is not None:
            return ms / 1000
    return None


def _read_transcript(path: Path, size: int, since: float, turns: bool = False) -> tuple[_Walk, float, bool]:
    """(the walk over the lines read, how far back the read reached as an epoch second (-inf when it read the whole file, +inf when the window holds no time),
    whether it stopped at the cap: then no read of this file would reach further, so the read serves any `since`)."""
    window = CT.WINDOW_FIRST
    while True:
        lines = CT._read_window(path, size, window)
        first = _first_ts(lines)
        whole = window >= size
        if whole or window >= CT.WINDOW_CAP or (first is not None and first <= since):
            walk = _Walk(turns and whole)          # turns only of a read from the file's start: a window from its middle gives other turns than the whole
            walk.feed(lines)
            return walk, float("-inf") if whole else (first if first is not None else float("inf")), not whole and window >= CT.WINDOW_CAP
        window = min(window * 4, CT.WINDOW_CAP)


def read_walk(transcript: Path, since: float = float("-inf")) -> tuple[_Walk, float | None]:
    """(the walk over `transcript` read once, with no cache and no turns: back to `since`, default as far as the window cap reaches; the epoch second of the first line read,
    None when the whole file was read). `sent` (launch id -> the ids of the messages it sent) and `replied` (message id -> (time, turn) of the peer's first reply) are what
    `facts()` does not hand on. A missing file is an empty walk, read whole."""
    stamp = _stamp(Path(transcript))
    if stamp is None:
        return _Walk(), None
    walk, reach, _ = _read_transcript(Path(transcript), stamp[2], since)
    return walk, (reach if math.isfinite(reach) else None)


def _tail_sig(path: Path, size: int) -> bytes | None:
    """The last INC_SIG bytes of the first `size` bytes of `path`, when they end a line (the read stopped on a line boundary), else None."""
    try:
        with path.open("rb") as f:
            n = min(INC_SIG, size)
            f.seek(size - n)
            sig = f.read(n)
    except OSError:
        return None
    return sig if sig.endswith(b"\n") and len(sig) == n else None


def _read_more(path: Path, inc: tuple, size: int):
    """The incremental read: the bytes of `path` from where the last read stopped to `size` are fed to the kept walk. Returns the new `inc`, or None when the
    file is not a plain append of whole lines to what was read (the caller reads the window again). The bytes before the old end are compared with the last
    ones read, so a file written over in place is read again."""
    walk, end, sig, appended = inc
    try:
        with path.open("rb") as f:
            f.seek(end - len(sig))
            raw = f.read(size - end + len(sig))
    except OSError:
        return None
    if len(raw) != size - end + len(sig) or raw[:len(sig)] != sig or not raw.endswith(b"\n"):
        return None
    walk.feed(CT._parse_lines(path, raw[len(sig):].split(b"\n")[:-1], end))
    return walk, size, raw[-INC_SIG:], appended + size - end


def _stamp(p: Path):
    try:
        st = p.stat()
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
    except OSError:
        return None


def read_facts(transcript: Path, chat_rendered_paths, now: float, since: float | None = None, cache: dict | None = None, turns: bool = False, drawn_key: str = "drawn") -> dict:
    """The facts dict `stripproject.project` takes (without `session`), from the session's transcript and the chat-rendered log files. `since` (epoch seconds;
    default a day before `now`) is how far back the transcript must be read: the oldest open row's time. `cache` is a dict the caller keeps for this function
    alone. A missing transcript or log gives empty lists. `turns` (chatcausal.py): the walk also keeps the turns of the lines it is fed (chatturns.TurnBuilder), and the
    result adds `turns` (a list, or None when the read did not start at the file's start, so the lines are a window and give other turns than the whole),
    `turn_floor` (the least start of a turn with a time, ms) and `turn_size` (the size of the file those turns are of). `drawn_key`: the key of the chat-rendered logs' entry in `cache`, so two callers that share one cache
    and read other log paths (chatcausal reads none) do not overwrite each other's."""
    since = now - DAY if since is None else since
    transcript = Path(transcript)
    cache = {} if cache is None else cache
    stamp = _stamp(transcript)
    key = ("t", str(transcript))
    hit = cache.get(key)
    if stamp is None:
        base, reach = {"messages": [], "launched": [], "ends": [], "replies": [], "created": []}, float("-inf")
    elif hit is not None and hit[0] == stamp and (hit[1] <= since or hit[3]):
        base, reach = hit[2], hit[1]
    else:
        inc = None
        if (hit is not None and hit[4] is not None and hit[0][:2] == stamp[:2] and stamp[2] > hit[0][2] and (hit[1] <= since or hit[3])
                and hit[4][3] + stamp[2] - hit[4][1] <= INC_MAX):
            del cache[key]          # the kept walk is fed on in place: if that fails it is gone, never half fed
            inc = _read_more(transcript, hit[4], stamp[2])
        if inc is not None:
            reach, maxed = hit[1], hit[3]
        else:
            walk, reach, maxed = _read_transcript(transcript, stamp[2], since, turns)
            sig = _tail_sig(transcript, stamp[2])
            inc = (walk, stamp[2], sig, 0) if sig is not None else None
        kept = inc[0] if inc is not None else walk
        base = kept.facts()
        if kept.tb is not None:
            base["turns"], base["turn_floor"] = kept.turns()
            base["turn_size"] = stamp[2]
        if key not in cache and sum(1 for k in cache if k[0] == "t") >= CACHE_ENTRIES:
            for k in [k for k in cache if k[0] == "t"]:
                del cache[k]
        cache[key] = (stamp, reach, base, maxed, inc)
    paths = [Path(p) for p in chat_rendered_paths]
    dstamp = tuple(_stamp(p) for p in paths)
    dhit = cache.get(drawn_key)
    if dhit is not None and dhit[0] == (tuple(map(str, paths)), dstamp):
        drawn = dhit[1]
    else:
        drawn = CR.drawn_lines(paths)
        cache[drawn_key] = ((tuple(map(str, paths)), dstamp), drawn)
    out = {k: list(v) for k, v in base.items() if k in _FACT_KEYS}
    if turns:
        out["turns"], out["turn_floor"], out["turn_size"] = (list(base["turns"]), base["turn_floor"], base["turn_size"]) if "turns" in base else (None, None, None)
    out["drawn"] = list(drawn)
    out["window_capped"] = reach > since            # the read stopped at the cap before `since`: a launch older than `oldest_covered` is not in the facts
    out["oldest_covered"] = reach if math.isfinite(reach) else None      # (None: the whole file was read, or no line in the window has a time)
    return out
