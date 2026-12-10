"""The notifier: when there is something for the owner to see, a Web Push to each browser that turned notifications on (webpush.py).

THREE EVENTS, read every TICK_S:
  yourmove   a decision or step the Your move list (yourmove.py) asks of the owner and did not ask before (below)
  reply      a reply for the owner, in a live session (below)
  scheduled  a reply of a turn a scheduled job started ([scheduled-turn])

WHICH ASKS. Each item's last ask is remembered, and a listed item rings when its ask is not that one: a new item, a new question or step on a
known one, a step that became a decision. A decision's ask is its ask line; a step's is its step line, which the list does not carry, so it
is read from the item when the item's `updated` time moves. The `updated` time alone never rings: a note on an item moves it. An item that
leaves the list is still remembered (the newest ASKS_MAX), so the same ask coming back is silent, whether the item was away or its board
could not be read. An item whose step cannot be read rings if it is new, and the step is read again at the next tick.

WHICH REPLIES. With replies = chat, the chat session's are exactly the final replies its chat thread draws, asked of the thread's own selector
(chatthread.py): the final reply of a turn the owner typed (a pre-answer too, the thread shows it), a reply marked for the owner, a scheduled
turn's replies, the causal rule's follow-ups (chatcausal.py); never a turn the thread keeps back, nor a reply a Stop hook refused. Text on the
way to a tool call is never sent.
Every other session, and every session with replies = mine, sends the final reply of a turn the owner typed and never a pre-answer: a reply
labelled [pre-answer], or one the Stop hook recorded as a pre-answer (replyclass.py). The answer that follows it from a turn the owner did
not type counts when the chat draws it. A scheduled turn sends its last reply there, unless it is labelled [pre-answer].

SETTINGS (sala's config file, read at every tick, so a change needs no restart):
  SALA_PUSH_YOURMOVE   on (default) | off
  SALA_PUSH_REPLIES    chat (default) | mine | all (every session's final reply) | off
  SALA_PUSH_SCHEDULED  on (default) | off
  SALA_PUSH_PREVIEW    line (default: who, and the first line) | kind (only the kind of event, no text)
  SALA_PUSH_QUIET      off (default) | quiet hours HH:MM-HH:MM, in sala's time zone (SALA_TZ)

NOTHING IS SENT while a sala page is visible on any device (Presence), and what happens then is dropped: the owner is looking. During quiet
hours events are kept and sent as one message when the hours end. A conversation has one notification (the same `tag`, so a newer reply
replaces the older one); each Your move item has its own. A Your move item with no address of its own opens the chat, as a chat reply does:
when both come within PAIR_S the second arrives without sound.

WITH NO SUBSCRIPTION the tick reads nothing and forgets what it knew, so the first browser to subscribe hears only of what comes after.
State between ticks and restarts is <state dir>/push-state.json (mode 600: a kept event holds the first line of a reply).
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime
from typing import NamedTuple
from urllib.parse import quote

from starlette.concurrency import run_in_threadpool

from . import chatturns as CT
from . import replyclass as RC
from . import sessions as S
from . import transcript as TR
from . import webpush as WP
from . import yourmove as YM
from .apphelpers import log
from .config import chat_name, chat_session, owner_name, sala_setting
from . import tz as TZ

STATE_FILE = "push-state.json"
TICK_S = 5.0
START_GRACE_S = 20.0          # after a start, the open pages need a moment to say they are visible
PRESENCE_TTL_S = 25.0         # a visible page says so every 10 s (static/v3-push.js)
PAGES_MAX = 100
RECORD_WAIT_S = 90.0          # an unlabelled reply waits this long for the Stop hook's record; with none by then it is an answer
RECORD_WITHIN_S = 300         # a record this long after a reply is still that reply's
MAX_AGE_S = 6 * 3600.0        # a reply older than this is no news (the server was down)
ASKS_MAX = 2000               # the items whose last ask is remembered; the longest unlisted is forgotten first
HELD_MAX = 50
LINE_MAX = 140
LINES_SHOWN = 5
PAIR_S = 120.0                # an item that opens the chat and a chat reply this close are one ring
THREAD_WAIT_S = 120.0         # how long a reply the chat thread does not draw yet is asked about again (it waits for the Stop hooks, 90 s at most)
THREAD_MESSAGES = 60          # how far back the thread is read

WORDS = {
    "en": {"yourmove": "Your move", "reply": "New reply", "scheduled": "Scheduled report", "many": "{n} updates"},
    "ko": {"yourmove": "\ub0b4 \ucc28\ub840", "reply": "\uc0c8 \ub2f5\ubcc0", "scheduled": "\uc815\uae30 \ubcf4\uace0", "many": "\uc0c8 \uc18c\uc2dd {n}\uac74"},
}


class Prefs(NamedTuple):
    yourmove: bool
    replies: str                         # "chat" | "mine" | "all" | "off"
    scheduled: bool
    preview: str                         # "line" | "kind"
    quiet: tuple[int, int] | None        # (start, end) in minutes after midnight


def _on(name: str) -> bool:
    return sala_setting(name).strip().lower() not in ("0", "off", "no", "false")


def parse_quiet(value: str) -> tuple[int, int] | None:
    """"HH:MM-HH:MM" as minutes; None, no quiet hours, for "off", empty or anything else."""
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)\s*-\s*([01]?\d|2[0-3]):([0-5]\d)", value.strip())
    if not m:
        return None
    h1, m1, h2, m2 = map(int, m.groups())
    return (h1 * 60 + m1, h2 * 60 + m2)


def read_prefs() -> Prefs:
    replies = sala_setting("SALA_PUSH_REPLIES").strip().lower()
    preview = sala_setting("SALA_PUSH_PREVIEW").strip().lower()
    return Prefs(yourmove=_on("SALA_PUSH_YOURMOVE"), replies=replies if replies in ("mine", "all", "off") else "chat", scheduled=_on("SALA_PUSH_SCHEDULED"),
                 preview="line" if preview in ("", "line") else "kind",     # a word it does not know shows less, never more
                 quiet=parse_quiet(sala_setting("SALA_PUSH_QUIET")))


def in_quiet(quiet: tuple[int, int] | None, at: float) -> bool:
    if quiet is None:
        return False
    t = datetime.fromtimestamp(at, TZ.zone())
    minute, (start, end) = t.hour * 60 + t.minute, quiet
    return start <= minute < end if start <= end else minute >= start or minute < end


class Presence:
    """Which pages are visible now: each says so again and again, and one that stops is forgotten after PRESENCE_TTL_S."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._pages: dict[str, float] = {}

    def beat(self, page: str, visible: bool) -> None:
        self._pages.pop(page, None)
        if visible:
            self._pages[page] = self._clock() + PRESENCE_TTL_S
            while len(self._pages) > PAGES_MAX:
                del self._pages[next(iter(self._pages))]

    def visible(self) -> bool:
        now = self._clock()
        return any(until > now for until in list(self._pages.values()))


def same_ask(before: str, now: str) -> bool:
    """An ask is "d:<digest>" (a decision), "s:<digest>" (a step), or "d?", "s?", "?" while its words are not known: learning them later
    is not a new ask."""
    return before == now or before in ("?", now[:1] + "?")


def first_line(text: str, owner: str) -> str:
    """The first line of a reply as the chat shows it (no label, no owner's mark, no markup), "" when it has nothing to say."""
    from . import chatkeep as CK     # here, not at the top: chatkeep imports the chat page
    said = CT.unlabeled(text)
    if CK.is_stub(said):
        return ""
    mark = CT._mark_re(owner)
    shown = CT.shown_text(said, mark) or mark.sub("", said, count=1)
    for line in shown.splitlines():
        plain = CT._plain(line).lstrip("#>-• ")
        if plain:
            return CT._clip(plain, LINE_MAX)
    return ""


def render(events: list[dict], preview: str, lang: str, combined: bool = False) -> dict:
    """The message the service worker shows: {"title", "body", "tag", "url"}. With preview "kind" the title and body hold no word of any
    reply, item or session."""
    words = WORDS.get(lang, WORDS["en"])
    if not combined:
        e = events[0]
        if preview == "line":
            title = words["yourmove"] if e["kind"] == "yourmove" else e["who"]
            body = e["line"]
        else:
            title, body = "sala", words[e["kind"]]
        return {"title": title, "body": body, "tag": e["tag"], "url": e["url"]}
    if preview == "line":
        lines = [f"{e['who'] or words[e['kind']]}: {e['line']}"[:LINE_MAX] for e in events[:LINES_SHOWN]]
        body = "\n".join(lines + (["…"] if len(events) > LINES_SHOWN else []))
    else:
        kinds = [e["kind"] for e in events]
        body = ", ".join(f"{words[k]} {kinds.count(k)}" for k in ("yourmove", "reply", "scheduled") if k in kinds)
    return {"title": words["many"].format(n=len(events)), "body": body, "tag": "sala-quiet", "url": "chat"}


class Notifier:
    def __init__(self, settings, store: WP.Store, presence: Presence, *, now=time.time, grace: float = START_GRACE_S, step_of=None):
        self.settings, self.store, self.presence, self.now = settings, store, presence, now
        self.step_of = step_of or (lambda item_id, other_board: None)     # itempanel.ItemReader.owner_step
        self.path = settings.state_dir / STATE_FILE
        self._ready_at = now() + grace
        self._seen: dict[str, tuple] = {}     # session id -> its transcript's stamp at the last read that left nothing waiting

    # ---- state ----
    def _load(self) -> dict:
        try:
            s = json.loads(self.path.read_text())
            if isinstance(s, dict) and isinstance(s.get("since"), (int, float)) and isinstance(s.get("done"), dict) and isinstance(s.get("held"), list):
                return s
        except (OSError, ValueError):
            pass
        return {"since": self.now(), "done": {}, "held": []}

    def _forget(self) -> None:
        self._seen.clear()
        self.path.unlink(missing_ok=True)

    # ---- one tick ----
    def tick(self, items: list[dict] | None) -> None:
        """`items`: the Your move list as YourMoveCache.watched gives it (None when it cannot be read now)."""
        if not self.store.subscriptions():
            self._forget()
            return
        state = self._load()
        if self.now() < self._ready_at:
            WP.write_private(self.path, json.dumps(state).encode())
            return
        prefs = read_prefs()
        events = self._item_events(state, items, prefs) + self._reply_events(state, prefs)
        if in_quiet(prefs.quiet, self.now()):
            for e in events:
                state["held"] = [h for h in state["held"] if h["tag"] != e["tag"]] + [e]
            state["held"] = state["held"][-HELD_MAX:]
            batches = []
        else:
            held = self._still_news(state, items, prefs)
            state["held"] = []
            tags = {e["tag"] for e in events}
            held = [h for h in held if h["tag"] not in tags]
            batches = ([(held + events, True)] if len(held) + len(events) > 1 else [(held, False)]) if held else [([e], False) for e in events]
        visible = bool(batches) and self.presence.visible()
        silent = [] if visible else [not combined and self._rang_already(state, batch[0]) for batch, combined in batches]
        # saved before the sends: a restart in the middle loses a message rather than sending it twice
        WP.write_private(self.path, json.dumps(state).encode())
        if visible:
            log.info("push: not sent, a page is visible: events=%d", sum(len(b) for b, _ in batches))
            return
        for (batch, combined), quietly in zip(batches, silent):
            self._send(batch, prefs.preview, combined, quietly)

    def _rang_already(self, state: dict, event: dict) -> bool:
        """Whether this event opens the chat and the other sort (a Your move item, a reply) rang for the chat a moment ago; else it is noted."""
        if event["url"] != "chat":
            return False
        sort, other = ("item", "reply") if event["kind"] == "yourmove" else ("reply", "item")
        rang = state.setdefault("rang", {})
        if self.now() - rang.get(other, float("-inf")) < PAIR_S:
            return True
        rang[sort] = self.now()
        return False

    def _send(self, batch: list[dict], preview: str, combined: bool, silent: bool = False) -> None:
        kind = "combined" if combined else batch[0]["kind"]
        for sub in self.store.subscriptions():
            message = render(batch, preview, sub.get("lang", "en"), combined)
            if silent:
                message["silent"] = True
            WP.send(self.store, sub, json.dumps(message, ensure_ascii=False).encode(), kind)

    @staticmethod
    def _still_news(state: dict, items: list[dict] | None, prefs: Prefs) -> list[dict]:
        """The kept events that are still worth saying: their kind is still on, and a Your move item is still on the list. One that is not
        was never said, so its ask is forgotten and rings if the item comes back."""
        listed = None if items is None else {str(i.get("id")) for i in items}
        on = {"yourmove": prefs.yourmove, "reply": prefs.replies != "off", "scheduled": prefs.scheduled}
        news = []
        for h in state["held"]:
            if h["kind"] == "yourmove" and listed is not None and h["key"] not in listed:
                state.get("asks", {}).pop(h["key"], None)
            elif on.get(h["kind"]):
                news.append(h)
        return news

    # ---- Your move ----
    def _item_events(self, state: dict, items: list[dict] | None, prefs: Prefs) -> list[dict]:
        if items is None:
            return []
        first = "asks" not in state     # the first list read is what was already there
        asks: dict[str, list] = state.setdefault("asks", {})     # item id -> [its ask (same_ask), the item's `updated` when it was read]
        listed = {str(i["id"]): i for i in items if i.get("id")}
        new = []
        for key, item in listed.items():
            before = asks.pop(key, None)
            asks[key] = self._ask_of(key, item, before)     # put back at the end: the front holds the longest unlisted
            if not first and (before is None or not same_ask(before[0], asks[key][0])):
                new.append((key, item))
        for key in list(asks)[:max(0, len(asks) - max(ASKS_MAX, len(listed)))]:
            del asks[key]
        if not prefs.yourmove:
            return []
        return [{"kind": "yourmove", "key": key, "tag": f"sala-item:{key}", "url": i.get("url") or "chat", "who": "",
                 "line": CT._clip(str(i.get("subject") or key), LINE_MAX)} for key, i in new]

    def _ask_of(self, key: str, item: dict, before: list | None) -> list:
        """[the ask of a listed item, the `updated` it was read at]; `before` when this read cannot tell what is asked now."""
        kind, rev = item.get("kind"), item.get("rev")
        mark = {"decision": "d", "step": "s"}.get(kind, "")
        if kind == "decision" and item.get("askId"):
            return [f"d:{item['askId']}", rev]
        if kind == "step":
            if before and before[0].startswith("s:") and rev is not None and rev == before[1]:
                return before     # nothing was written to the item since its step was read
            step = self.step_of(key, bool(item.get("ref")))
            if step is not None:
                return [f"s:{YM.ask_digest(step)}", rev]
        if before and before[0].startswith(mark):
            return before     # with its old `updated`, so a step is read again
        return [f"{mark}?", None]

    # ---- replies ----
    def _reply_events(self, state: dict, prefs: Prefs) -> list[dict]:
        now = self.now()
        floor = max(state["since"], now - MAX_AGE_S)
        state["done"] = {u: at for u, at in state["done"].items() if at >= floor}
        out: list[dict] = []
        for s in S.read_live_sessions(self.settings):
            if not s.name:
                continue
            try:
                path = TR.transcript_path(self.settings.projects_dir, s.cwd, s.session_id)
                if path is None:
                    continue
                st = path.stat()
                stamp = (st.st_size, st.st_mtime_ns, s.status)
                if st.st_mtime < floor or self._seen.get(s.session_id) == stamp:
                    continue
                waiting = self._session_events(s, path, st.st_size, state, floor, prefs, out)
            except Exception as e:     # one unreadable transcript never stops the others
                log.warning("push: could not read a session: %s", type(e).__name__)
                continue
            if not waiting:
                self._seen[s.session_id] = stamp
        return list({e["tag"]: e for e in out}.values())     # a conversation has one notification: its newest

    def _session_events(self, s, path, size: int, state: dict, floor: float, prefs: Prefs, out: list[dict]) -> bool:
        """Adds the events of one session to `out`; True when a reply is not yet known to be final, so the session is read again."""
        window = CT.WINDOW_FIRST
        while True:
            turns = CT.build_turns(CT._read_window(path, size, window), s.status in ("busy", "waiting"))
            # two turns: the first turn of a cut window may be the middle of one the owner started
            if len(turns) >= 2 or window >= size or window >= CT.WINDOW_CAP:
                break
            window *= 4
        waiting, drawn = False, None
        owner = owner_name()
        if prefs.replies == "chat" and s.name == chat_session():
            return self._thread_events(s, path, turns, state, floor, prefs, owner, out)
        for n, turn in enumerate(turns):
            reply = next((r for r in reversed(turn.replies) if r["text"]), None)
            if reply is None or reply["ts"] is None or not reply["uuid"]:
                continue
            at = reply["ts"] / 1000
            if at < floor or reply["uuid"] in state["done"]:
                continue
            if turn.open or (n == len(turns) - 1 and s.status == "busy"):
                waiting = True
                continue
            label = CT.split_label(reply["text"])[0]
            if turn.scheduled:
                kind, wanted = "scheduled", prefs.scheduled
            else:
                typed = prefs.replies in ("mine", "chat")     # "chat" in a session that is not the chat
                kind, wanted = "reply", prefs.replies == "all" or (typed and turn.by == "human")
                if not wanted and typed and any(t.by == "human" for t in turns[:n]):
                    if drawn is None:
                        from . import chatcausal as CC     # here, not at the top: chatcausal builds on chatkeep, which imports the chat page
                        drawn = CC.draw(path, owner, state_dir=self.settings.sala_state_dir)
                    wanted = reply["uuid"] in drawn
            if wanted and label != "pre-answer" and label != "answer" and kind == "reply":
                record = RC.first_at_or_after(s.session_id, int(at), RECORD_WITHIN_S)
                if record is None and self.now() - at < RECORD_WAIT_S:
                    waiting = True
                    continue
                if record is not None and record["class"] == "pre-answer":
                    label = "pre-answer"
            state["done"][reply["uuid"]] = at
            line = first_line(reply["text"], owner) if wanted and label != "pre-answer" else ""
            if line:
                out.append(self._reply_event(s, kind, reply["uuid"], line))
        return waiting

    def _thread_events(self, s, path, turns: list, state: dict, floor: float, prefs: Prefs, owner: str, out: list[dict]) -> bool:
        """_session_events for the chat session with replies = chat: a final reply counts when the chat thread draws it."""
        fresh = [(turn, r) for turn in turns for r in turn.replies
                 if r["text"] and r["ts"] is not None and r["uuid"] and r["ts"] / 1000 >= floor and r["uuid"] not in state["done"]]
        if not fresh:
            return False
        from . import chatcausal as CC     # here, not at the top: these build on chatkeep, which imports the chat page
        from . import chatthread as TH
        draw = CC.draw(path, owner, state_dir=self.settings.sala_state_dir)
        shown = {m["uuid"] for m in TH.read_tail_page(path, s.session_id, owner, THREAD_MESSAGES, False, draw)[0] if m["role"] == "assistant"}
        waiting = False
        for turn, reply in fresh:
            at = reply["ts"] / 1000
            if reply["uuid"] not in shown:     # kept back, refused, or still waiting for its Stop hooks
                if self.now() - at < THREAD_WAIT_S:
                    waiting = True
                else:
                    state["done"][reply["uuid"]] = at
                continue
            state["done"][reply["uuid"]] = at
            if turn.scheduled and not prefs.scheduled:
                continue
            line = first_line(reply["text"], owner)
            if line:
                out.append(self._reply_event(s, "scheduled" if turn.scheduled else "reply", reply["uuid"], line))
        return waiting

    @staticmethod
    def _reply_event(s, kind: str, uuid: str, line: str) -> dict:
        chat = s.name == chat_session()
        return {"kind": kind, "key": uuid, "tag": f"sala-chat:{s.name}", "url": "chat" if chat else "s/" + quote(s.name, safe=""),
                "who": chat_name() if chat else s.name, "line": line}


async def notify_loop(st, notifier: Notifier) -> None:
    """Started by app.py's lifespan; ended by `st.shutting_down` and `st.push_stop`."""
    while not st.shutting_down.is_set():
        try:
            # the list's cache starts its own refresh on the running loop, so it is read here and not in the thread
            items = st.your_move_cache.watched() if notifier.store.subscriptions() else None
            await run_in_threadpool(notifier.tick, items)
        except Exception as e:
            log.warning("push: %s", type(e).__name__)
        try:
            await asyncio.wait_for(st.push_stop.wait(), TICK_S)
        except asyncio.TimeoutError:
            pass
