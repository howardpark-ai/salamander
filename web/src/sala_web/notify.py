"""The notifier: when there is something for the owner to see, a Web Push to each browser that turned notifications on (webpush.py).

THREE EVENTS, read every TICK_S:
  yourmove   a decision or step the Your move list (yourmove.py) asks of the owner and did not ask before (below)
  reply      a message for the owner from a live session (below)
  scheduled  a reply of a turn a scheduled job started ([scheduled-turn])

ONLY A REGISTERED SESSION RINGS a reply or a scheduled reply: one with a live row in sala's session registry
(sessions.json; sessions.registered_rows, known by conversation id, else as the claude in the row's own pane). Any
other claude on the machine (a throwaway or headless run, one started by hand and not adopted) rings nothing.

WHICH ASKS. Each item's ask is remembered, with the PAST_ASKS it had before, and a listed item rings when its ask is none of those: a new
item, a new question or step on a known one. The same question or step does not ring again because something else stood between. A decision's
ask is its ask line; a step's is its step line, which the list does not carry, so it is read from the item when the item's `updated` time
moves. The `updated` time alone never rings: a note on an item moves it. An item that leaves the list is still remembered (the newest
ASKS_MAX), so the same ask coming back is silent, but for the one a notice was withdrawn for: an item that left the list with its board read
rings again. An item whose step cannot be read
rings if it is new, and the step is read again at the next tick. What is on a board the first time that board is read is not news: each board
has its own first read, so one that is unreachable when a browser subscribes, or is added to the boards file later, does not ring all it holds.

WHICH REPLIES. With replies = chat, the chat session rings for each reply the chat store holds (chatunread.store_replies: a line from the session, status ok, not a void reply)
that the table below lets ring (Notifier._store_rings, the one place of the rule): one ring per reply, however many came between two ticks (a conversation has one
notification). A store line is `ok` until the next Stop voids it, so a reply rings only once the chat thread draws it (the Stop hooks passed, the transcript's rule: a reply
a hook sent back never rings), `_store_events`. The turn is told from the store's input lines as the transcript's turns are. A scheduled turn's reply rings under SALA_PUSH_SCHEDULED. The sidebar
count (unread.py) follows the Keeper's rule from the same lines. SALA_CHAT_FROM=transcript keeps the older rule, which follows:
With replies = chat, the chat session sends one ring a turn: the final reply of a finished turn, among the messages the chat page draws, asked of the
thread's own selector (chatthread.py, with the rest of a reply, as the page asks for it); the progress lines and the earlier replies of a turn
stay silent. Question cards, sent files and an API error's line are no reply and ring once as drawn (the preview of a card is the
question's first line); never the owner's own messages. What
the thread keeps back, and a reply a Stop hook refused, is never sent.
Every other session, and every session with replies = mine, sends the final reply of a turn the owner typed and never a pre-answer: a reply
labelled [pre-answer], or one the Stop hook recorded as a pre-answer (replyclass.py). The answer that follows it from a turn the owner did
not type counts when the chat draws it. A scheduled turn sends its last reply there, unless it is labelled [pre-answer].
WHO STARTED THE TURN decides, in every session (rings_for_owner), never the words of the reply. A reply of a turn the owner typed rings, and so does one of a scheduled turn.
A reply of any other turn (a peer's message, a notice, a background task's result) rings only when it opens with the urgent mark `[for <owner>] urgent: <reason>`
(readyauto.urgent_mark); every other reply of such a turn stays in the chat as a waiting row and rings nothing.

SETTINGS (sala's config file, read at every tick, so a change needs no restart):
  SALA_PUSH_YOURMOVE   on (default) | off
  SALA_PUSH_REPLIES    chat (default) | mine | all (every session's final reply) | off
  SALA_PUSH_SCHEDULED  on (default) | off
  SALA_PUSH_PREVIEW    line (default: who, and the first line) | kind (only the kind of event, no text)
  SALA_PUSH_QUIET      off (default) | quiet hours HH:MM-HH:MM, in sala's time zone (SALA_TZ)

NOTHING IS SENT while a sala page is visible on any device (Presence), and what happens then is dropped: the owner is looking. A chat screen
posts nothing while idle, so before a message goes out its page is asked and has CONFIRM_S to answer that it is visible. During quiet
hours events are kept and sent as one message when the hours end. A conversation has one notification (the same `tag`, so a newer message
replaces the older one); each Your move item has its own. A notice whose draft a later send took in while it was out
is sent again under its tag, without sound, with the newer one's first line (chatstore.merged_sends); a notice of a
message the chat showed is left as it was. A Your move item that leaves the list has its notice withdrawn
(pushwithdraw.py) and
rings again if it comes back; a reply's notice is withdrawn once the owner has opened the conversation up to it on any device. A Your move item with no address of its own opens the chat, as a chat reply does:
when both come within PAIR_S the second arrives without sound.

WITH NO SUBSCRIPTION the tick reads nothing and forgets what it knew, so the first browser to subscribe hears only of what comes after.
State between ticks and restarts is <state dir>/push-state.json (mode 600: a kept event holds the first line of a reply).
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from datetime import datetime
from typing import NamedTuple
from urllib.parse import quote, urlsplit

from starlette.concurrency import run_in_threadpool

from . import chatstore as CS
from . import chatsuperseded as SUP
from . import chatturns as CT
from . import chatunread as CU
from . import deliveryqueue as DQ
from . import itemref as IR
from . import peers as PR
from . import pushwithdraw as PW
from . import replyclass as RC
from . import sessions as S
from . import transcript as TR
from . import webpush as WP
from . import yourmove as YM
from .apphelpers import log
from .config import board_url, chat_session, owner_name, sala_setting
from .profile import chat_name
from . import sessionref as SR
from . import tz as TZ

STATE_FILE = "push-state.json"
# what another machine may make this one send: its answers are not trusted (vmpush.py)
VM_WINDOW_S = 60.0
VM_RINGS = 5                  # rings of one machine in VM_WINDOW_S; the rest wait for a later tick
VM_SESSION_GAP_S = 30.0       # between two rings of one session there
VM_HELD = 10                  # kept of one machine through quiet hours, so it cannot push out the others
VM_AHEAD_S = 300.0            # a reply timed further ahead is refused: it would never age out of the state
TICK_S = 5.0
START_GRACE_S = 20.0          # after a start, the open pages need a moment to say they are visible
PRESENCE_TTL_S = 25.0         # a visible page says so every 10 s (static/v3-push.js)
CONFIRM_S = 5.0               # how long a message waits for a page with an open stream to answer that it is visible
PAGES_MAX = 100
RECORD_WAIT_S = 90.0          # an unlabelled reply waits this long for the Stop hook's record; with none by then it is an answer
RECORD_WITHIN_S = 300         # a record this long after a reply is still that reply's
MAX_AGE_S = 6 * 3600.0        # a reply older than this is no news (the server was down)
ASKS_MAX = 2000               # the items whose asks are remembered; the longest unlisted is forgotten first
PAST_ASKS = 8                 # the earlier asks remembered for each item
UNKNOWN_ASKS = ("?", "d?", "s?")     # an ask whose words are not known (same_ask)
HELD_MAX = 50
LINE_MAX = 140
LINES_SHOWN = 5
PAIR_S = 120.0                # an item that opens the chat and a chat reply this close are one ring
THREAD_WAIT_S = 120.0         # how long a reply the chat thread does not draw yet is asked about again (it waits for the Stop hooks, 90 s at most)
THREAD_PAIR_S = 600.0         # a store line and the transcript line of the same reply are this close at most (the Stop hook writes it a moment after)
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


def mark_viewed(settings) -> None:
    """A sala page of the owner's is in view: touch the file `viewed` beside the app's socket, which a deploy reads before it restarts the
    app (deploy.sh, the quiet wait)."""
    try:
        (settings.socket.parent / "viewed").touch(mode=0o600)
    except OSError:
        pass   # the deploy then restarts without waiting


class Presence:
    """Which pages are visible now. A page says so with a POST (static/v3-push.js), and one that stops is forgotten after PRESENCE_TTL_S.

    The chat screen posts nothing while idle. Its open stream (routes_stream.py) only says that the page can be asked, and holds nothing
    back by itself: a page that lost its network leaves a stream open here. So before a message would go out with no page known to be
    visible, ask() has the streams say `here` and waits CONFIRM_S for a page to answer with that POST."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._pages: dict[str, float] = {}      # page -> until when its POST counts
        self._open: dict[str, float] = {}       # page -> until when its stream makes it worth asking
        self._hidden: dict[str, float] = {}     # page -> when it last said it is not visible, or did not answer
        self._asks = 0
        self._waiting = False
        self._answered = threading.Event()

    def now(self) -> float:
        return self._clock()

    def listening(self, page: str, since: float) -> bool:
        """`page` has a stream open since `since`. Nothing is noted, and False, if it said it is hidden, or did not answer, after that."""
        if self._hidden.get(page, float("-inf")) >= since:
            return False
        self._keep(self._open, page, self._clock() + PRESENCE_TTL_S)
        return True

    def beat(self, page: str, visible: bool) -> None:
        self._pages.pop(page, None)
        if visible:
            self._hidden.pop(page, None)
            self._keep(self._pages, page, self._clock() + PRESENCE_TTL_S)
            self._answered.set()
        else:
            self._open.pop(page, None)
            self._keep(self._hidden, page, self._clock())

    @staticmethod
    def _keep(kept: dict[str, float], page: str, value: float) -> None:
        kept.pop(page, None)
        kept[page] = value
        while len(kept) > PAGES_MAX:
            del kept[next(iter(kept))]

    def visible(self) -> bool:
        now = self._clock()
        return any(until > now for until in list(self._pages.values()))

    def asking(self) -> int:
        """The number of the question that waits for an answer, 0 when none does."""
        return self._asks if self._waiting else 0

    def ask(self) -> bool:
        """Whether a page with an open stream answers that it is visible. Blocks up to CONFIRM_S, so never call it on the event loop.
        A page that does not answer is not asked again until it posts or opens a new stream."""
        now = self._clock()
        asked = [page for page, until in list(self._open.items()) if until > now]
        if not asked:
            return False
        self._answered.clear()
        self._asks += 1
        self._waiting = True
        self._answered.wait(CONFIRM_S)
        self._waiting = False
        if self.visible():
            return True
        for page in asked:
            self._open.pop(page, None)
            self._hidden[page] = self._clock()
        return False


def same_ask(before: str, now: str) -> bool:
    """An ask is "d:<digest>" (a decision), "s:<digest>" (a step), or "d?", "s?", "?" while its words are not known: learning them later
    is not a new ask."""
    return before == now or before in ("?", now[:1] + "?")


def message_line(message: dict, owner: str) -> str:
    """The preview of a message as the chat thread draws it: a question card's question, else the first line of its words, else a sent file's
    caption or name; "" when it has nothing to say."""
    blocks = message["blocks"]
    for b in blocks:
        if b["kind"] == "question":
            asked = next((p for p in map(CT._plain, b["question"].splitlines()) if p), "")
            if asked:
                return CT._clip(asked, LINE_MAX)
    words = "\n".join(b.get("text") or "" for b in blocks if b["kind"] == "text")
    if words:
        return first_line(words, owner)
    return next((CT._clip(b.get("caption") or b["name"], LINE_MAX) for b in blocks if b["kind"] in ("file_image", "file_sent")), "")


def first_line(text: str, owner: str, by: str | None = "human") -> str:
    """The first line of a reply as the chat shows it (no label, no owner's mark, no markup), "" when it has nothing to say (the stub, or a bare "nothing to tell" line: chatkeep.is_stub; in a turn the owner did not start, `by`, also a reply that is only the label and the footer: chatkeep.is_void)."""
    from . import chatkeep as CK     # here, not at the top: chatkeep imports the chat page
    said = CT.unlabeled(text)
    if CK.is_void(text, by):
        return ""
    mark = CT._mark_re(owner)
    shown = CT.shown_text(said, mark) or mark.sub("", said, count=1)
    for line in shown.splitlines():
        plain = CT._plain(line).lstrip("#>-• ")
        if plain:
            return CT._clip(plain, LINE_MAX)
    return ""


class _StoreTurn(NamedTuple):
    by: str
    scheduled: bool


def rings_for_owner(turn, text: str, owner: str) -> bool:
    """Whether a reply may ring the phone, decided by who started its turn and by the label, never by its words. A turn the owner typed, a scheduled turn and a
    reply whose turn is not known (a card, a sent file) ring as before. A reply of any other turn (a peer's message, a notice, a background task's result) rings
    only when it opens with the urgent mark `[for <owner>] urgent: <reason>` (readyauto.urgent_mark); the chat may still draw it as a waiting row."""
    from . import readyauto as RA
    if turn is None or turn.by == "human" or turn.scheduled:
        return True
    return RA.urgent_mark(CT.unlabeled(text), owner)


def _urgent(text: str, owner: str) -> bool:
    from . import readyauto as RA
    return RA.urgent_mark(CT.unlabeled(text), owner)


def shell_address(board: str, item: str) -> str:
    """The shell's address of a board item's page (static/address.js `#board=`), relative to the app's scope or the root: the item opens inside the page, with its
    rail and tab bar, and no chat is read. "" with no board set, or for a board that is not under the board's address."""
    web = board_url()
    base = urlsplit(web).path.rstrip("/")
    path = f"/{board}/items/{item}"
    if not web or (base and not path.startswith(base + "/")):
        return ""
    return "board?" + path[len(base):]


def render(events: list[dict], preview: str, lang: str, combined: bool = False, framed: bool = True) -> dict:
    """The message the service worker shows: {"title", "body", "tag", "url", "id"?, "board"?, "item"?}; a Your move notice's url is the shell's address of its item (shell_address), and where it has none, or the receiver's page does not frame the board (`framed`), the message names the item by board and item instead; the id of a reply's message is also in the url, `chat?notice=<id>#m=<id>`. With preview "kind" the title and body hold no word of any
    reply, item or session."""
    words = WORDS.get(lang, WORDS["en"])
    if not combined:
        e = events[0]
        url = e["url"]
        if preview == "line":
            title = words["yourmove"] if e["kind"] == "yourmove" else e["who"]
            body = e["line"] or words[e["kind"]]      # another machine's reply comes with no words of its own
        else:
            title, body = e.get("vm") or "sala", words[e["kind"]]     # theirs: this side's name for it
            if e.get("vm") and url != "chat":
                url = "overview"      # its address holds the session's name, and its ids resolve nowhere here
        out = {"title": title, "body": body, "tag": e["tag"], "url": url}
        if e.get("id"):
            out["id"] = e["id"]      # the message the tap opens the chat at (also in the url's fragment)
            # a query no other page has: a link that differs from the open page by its fragment alone loads nothing, and the Android app waits for a load
            path, _, fragment = e["url"].partition("#")
            out["url"] = f"{path}?notice={quote(e['id'], safe='')}#{fragment}"
        if e.get("board") and e.get("item"):
            shell = shell_address(e["board"], e["item"]) if framed else ""
            if shell:
                out["url"] = shell      # no board or item beside it: the app would build the board's own page from them, which has no rail and no tab bar
            else:
                out["board"], out["item"] = e["board"], e["item"]
        return out
    if preview == "line":
        local_first = sorted(events, key=lambda e: "vm" in e)
        said = [(e["who"] or words[e["kind"]], e["line"] or words[e["kind"]]) for e in local_first[:LINES_SHOWN]]
        lines = [f"{who}: {line}"[:LINE_MAX] for who, line in said]
        body = "\n".join(lines + (["…"] if len(events) > LINES_SHOWN else []))
    else:
        kinds = [e["kind"] for e in events]
        body = ", ".join(f"{words[k]} {kinds.count(k)}" for k in ("yourmove", "reply", "scheduled") if k in kinds)
    title = words["many"].format(n=len(events))
    if machines := sorted({e["vm"] for e in events if "vm" in e}):
        title += " · " + ", ".join(machines)
    return {"title": title, "body": body, "tag": "sala-quiet", "url": "chat"}


class Notifier:
    def __init__(self, settings, store: WP.Store, presence: Presence, *, now=time.time, grace: float = START_GRACE_S, step_of=None, opened_upto=None, may=None):
        self.settings, self.store, self.presence, self.now = settings, store, presence, now
        self.may = may or (lambda sub: True)      # whether a saved subscription is sent to now (signin_gate.SignInGate.may_notify)
        self.step_of = step_of or (lambda item_id, other_board: None)     # itempanel.ItemReader.owner_step
        self.opened_upto = opened_upto or (lambda name, agent_id: 0)      # unread.ReadState.opened_upto
        self.path = settings.state_dir / STATE_FILE
        self._ready_at = now() + grace
        self._store_bad: dict[str, tuple | None] = {}     # session name -> its store file's signature at the last failed read (logged once for each)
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
    def tick(self, items: list[dict] | None, boards: list[str] | tuple[str, ...] = ("",),
             vms: dict[str, list[dict]] | None = None) -> None:
        """`items`: the Your move list as YourMoveCache.watched gives it (None when it cannot be read now). `boards`: the boards that list
        holds, as YourMoveCache.boards_read names them. `vms`:
        the other machines configured and what each last answered (vmpush.Watch.poll)."""
        if not self.store.subscriptions():
            self._forget()
            return
        state = self._load()
        if self.now() < self._ready_at:
            WP.write_private(self.path, json.dumps(state).encode())
            return
        withdrawn = self._take_back(state, items, boards)      # before the events: an item that comes back is new to them
        prefs = read_prefs()
        events = self._item_events(state, items, boards, prefs) + self._reply_events(state, prefs)
        events += self._vm_events(state, vms or {}, prefs)
        quiet_now = in_quiet(prefs.quiet, self.now())
        if quiet_now:
            for e in events:
                state["held"] = [h for h in state["held"] if h["tag"] != e["tag"]] + [e]
            for machine in vms or ():
                theirs = [h for h in state["held"] if h.get("vm") == machine]
                state["held"] = [h for h in state["held"] if h not in theirs[:-VM_HELD]]
            if (over := len(state["held"]) - HELD_MAX) > 0:     # theirs go first, never one of here's
                dropped = [h for h in state["held"] if h.get("vm")][:over]
                state["held"] = [h for h in state["held"] if h not in dropped]
            state["held"] = state["held"][-HELD_MAX:]
            batches = []
        else:
            held = [self._replaced_by(h) or h for h in self._still_news(state, items, prefs)]
            state["held"] = []
            tags = {e["tag"] for e in events}
            held = [h for h in held if h["tag"] not in tags]
            batches = ([(held + events, True)] if len(held) + len(events) > 1 else [(held, False)]) if held else [([e], False) for e in events]
        visible = bool(batches) and (self.presence.visible() or self.presence.ask())
        silent = [] if visible else [not combined and self._rang_already(state, batch[0]) for batch, combined in batches]
        slots = [] if visible else [PW.note_shown(state, "sala-quiet" if combined else batch[0]["tag"], batch, self.now(), WP.TTL_S)
                                    for batch, combined in batches]
        if not visible and prefs.preview == "line":
            for batch, combined in batches:
                if not combined and batch[0].get("send"):
                    state["shown"][batch[0]["tag"]]["said"] = batch[0]      # its words may be replaced while the notice is out
        rewritten = [] if quiet_now or prefs.preview != "line" else self._replaced(state, {e["tag"] for batch, _ in batches for e in batch})
        if rewritten and (self.presence.visible() or self.presence.ask()):
            rewritten = []      # asked again at a later tick
        for tag, event in rewritten:
            state["shown"][tag]["said"] = event
        # saved before the sends: a restart in the middle loses a message rather than sending it twice
        WP.write_private(self.path, json.dumps(state).encode())
        self._withdraw(state, withdrawn)      # whatever is visible or quiet: it shows nothing
        for tag, event in rewritten:      # the same notice with the newer words: no sound, and no notice where there was none
            self._send([event], prefs.preview, False, True, state.get("gone", [])[-PW.GONE_SENT:], PW.topic(state["shown"][tag]["slot"]))
        if visible:
            log.info("push: not sent, a page is visible: events=%d", sum(len(b) for b, _ in batches))
            return
        for (batch, combined), quietly, slot in zip(batches, silent, slots):
            self._send(batch, prefs.preview, combined, quietly, state.get("gone", [])[-PW.GONE_SENT:], PW.topic(slot))

    def _replaced(self, state: dict, ringing: set[str]) -> list[tuple[str, dict]]:
        """The notices out whose words a later send replaced, as (tag, the event as it reads now). A tag that rings this tick is left to that ring."""
        out = []
        for tag, entry in state.get("shown", {}).items():
            if tag in ringing or not entry.get("said") or self.now() - entry["at"] >= WP.TTL_S:
                continue
            newer = self._replaced_by(entry["said"])
            if newer is not None:
                out.append((tag, newer))
        return out

    def _replaced_by(self, event: dict) -> dict | None:
        """A sent draft's notice once a later send took it in (chatstore.merged_sends): that one's first line; None
        while it stands, or when the store cannot be read. The tap goes to the new send; while that one waits on its
        ready row it stays on the old address."""
        if not event.get("send"):
            return None
        name, uuid = event["send"]
        try:
            rows = CS.lines(self.settings.sala_state_dir, name)
            got = CS.merged_sends(rows, SUP.released_at(self.settings.sala_state_dir)).get(uuid)
        except OSError:
            return None
        new = got and next((d for d in rows if d.get("id") == got["by"]), None)
        line = first_line(CS.own_body(new), owner_name()) if new else ""
        if not line:
            return None
        out = {**event, "line": line, "send": [name, got["by"]]}
        if not got["waiting"]:
            out.update(id=got["by"], key=got["by"], url=f"{event['url'].partition('#')[0]}#m={quote(got['by'], safe='')}")
        return out

    def _rang_already(self, state: dict, event: dict) -> bool:
        """Whether this event opens the chat and the other sort (a Your move item, a reply) rang for the chat a moment ago; else it is noted."""
        if event["url"].partition("#")[0] != "chat":
            return False
        sort, other = ("item", "reply") if event["kind"] == "yourmove" else ("reply", "item")
        rang = state.setdefault("rang", {})
        if self.now() - rang.get(other, float("-inf")) < PAIR_S:
            return True
        rang[sort] = self.now()
        return False

    def _take_back(self, state: dict, items: list[dict] | None, boards) -> list[tuple[str, dict]]:
        """The notices that no longer ask anything. An item is off the owner's move only when its board was read and does not list it; its
        current ask is then forgotten, so that it rings again if it comes back."""
        listed = None if items is None else {str(i.get("id")) for i in items}

        def handled(part: list) -> bool:
            if part[0] == "chat":
                return self.opened_upto(part[1], part[2]) >= part[3]
            return part[0] == "item" and listed is not None and part[2] in boards and part[1] not in listed

        done = PW.take_back(state, handled)
        for _, entry in done:
            for part in entry["parts"]:
                if part[0] == "item":
                    self._unsay(state, part[1])
        return done

    def _withdraw(self, state: dict, withdrawn: list[tuple[str, dict]]) -> None:
        """To the receivers that said they can close a notice without showing one (the Android app from the version that does): an older app
        shows every message, and a browser must show a notification for every push."""
        for tag, entry in withdrawn:
            payload = json.dumps(PW.message(state, tag)).encode()
            for sub in self.store.subscriptions():
                if sub.get("withdraw") and self.may(sub):
                    WP.send(self.store, sub, payload, "withdraw", topic=PW.topic(entry["slot"]), urgency="normal")

    def gone(self) -> list[str]:
        """The tags withdrawn lately (pushwithdraw.py), for a device that asks at its start."""
        return self._load().get("gone", [])

    def _send(self, batch: list[dict], preview: str, combined: bool, silent: bool = False, gone: list[str] | tuple = (), topic: str | None = None) -> None:
        kind = "combined" if combined else batch[0]["kind"]
        for sub in self.store.subscriptions():
            if not self.may(sub):
                continue
            message = render(batch, preview, sub.get("lang", "en"), combined, sub.get("framed", True))
            if silent:
                message["silent"] = True
            if gone:
                message["gone"] = list(gone)
            WP.send(self.store, sub, json.dumps(message, ensure_ascii=False).encode(), kind, topic=topic if sub.get("withdraw") else None)

    @staticmethod
    def _unsay(state: dict, key: str) -> None:
        """Forgets an item's current ask, so that it rings again; the other asks before it stay remembered."""
        asks = state.get("asks", {})
        entry = asks.pop(key, None)
        past = [p for p in entry[2] if p != entry[0]] if entry and len(entry) > 2 else []     # an ask asked again is also among them
        if past:
            asks[key] = ["", None, past]     # "": no current ask

    @staticmethod
    def _still_news(state: dict, items: list[dict] | None, prefs: Prefs) -> list[dict]:
        """The kept events that are still worth saying: their kind is still on, and a Your move item is still on the list. One that is not
        was never said, so its ask is forgotten and rings if the item comes back. The asks before it stay remembered."""
        listed = None if items is None else {str(i.get("id")) for i in items}
        on = {"yourmove": prefs.yourmove, "reply": prefs.replies != "off", "scheduled": prefs.scheduled}
        news = []
        for h in state["held"]:
            if h["kind"] == "yourmove" and listed is not None and h["key"] not in listed:
                Notifier._unsay(state, h["key"])
            elif on.get(h["kind"]):
                news.append(h)
        return news

    # ---- Your move ----
    def _item_events(self, state: dict, items: list[dict] | None, boards, prefs: Prefs) -> list[dict]:
        if items is None:
            return []
        known = set(state.get("boards", ()))     # the boards read before: what a board holds at its first read was already there
        # item id -> [its ask (same_ask), the item's `updated` when it was read, its earlier asks]
        asks: dict[str, list] = state.setdefault("asks", {})
        listed = {str(i["id"]): i for i in items if i.get("id")}
        new = []
        for key, item in listed.items():
            before = asks.pop(key, None)
            current = before if before and before[0] else None
            ask, rev = self._ask_of(key, item, current)[:2]
            past = before[2] if before and len(before) > 2 else []
            heard = ask in past or (current is not None and same_ask(current[0], ask))
            if current and current[0] != ask and current[0] not in UNKNOWN_ASKS:
                past = [p for p in past if p != current[0]] + [current[0]]
            asks[key] = [ask, rev, past[-PAST_ASKS:]]     # put back at the end: the front holds the longest unlisted
            if item.get("source", "") in known and not heard:
                new.append((key, item))
        state["boards"] = sorted(known.union(boards))
        for key in list(asks)[:max(0, len(asks) - max(ASKS_MAX, len(listed)))]:
            del asks[key]
        if not prefs.yourmove:
            return []
        return [{"kind": "yourmove", "key": key, "source": str(i.get("source", "")), "tag": f"sala-item:{key}", "url": i.get("url") or "chat", "who": "",
                 "line": CT._clip(str(i.get("subject") or key), LINE_MAX), **self._item_address(key, i)} for key, i in new]

    @staticmethod
    def _item_address(key: str, item: dict) -> dict:
        """{"board", "item"} of a Your move row: the board's name (the id's own, else the row's) and the item's id on it (`s7`, `7`); {} when either is not known, as for a temporary id. The app opens the item from these on
        its own board address, whatever host the row's url names."""
        ref = IR.parse(key)
        board = (ref.board if ref else "") or str(item.get("board") or item.get("source") or "")
        return {"board": board, "item": f"{ref.letter}{ref.number}"} if ref and IR.NAME_RE.fullmatch(board) else {}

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
            if not s.name or not s.agent_id:   # no live registry row: not a session the owner is meant to hear from
                continue
            by_store = self._by_store(s, prefs)
            pending = False
            if by_store:
                try:
                    pending = self._store_events(s, state, floor, prefs, out)
                    self._store_bad.pop(s.name, None)
                except Exception as e:     # a store that cannot be read: this tick reads the transcript's replies, as the older rule does
                    by_store, pending = False, False
                    self._seen.pop(s.session_id, None)      # the transcript is read again this tick, changed or not
                    sig = CU.signature(self.settings.sala_state_dir, s.name)
                    if self._store_bad.get(s.name) != sig:     # said once for each change of the file
                        self._store_bad[s.name] = sig
                        log.warning("push: the chat store could not be read, the transcript is used: %s", type(e).__name__)
            try:
                path = TR.transcript_path(self.settings.projects_dir, s.cwd, s.session_id)
                if path is None:
                    continue
                st = path.stat()
                stamp = (st.st_size, st.st_mtime_ns, s.status)
                if st.st_mtime < floor or self._seen.get(s.session_id) == stamp:
                    continue
                waiting = self._session_events(s, path, st.st_size, state, floor, prefs, out, by_store)
            except Exception as e:     # one unreadable transcript never stops the others
                log.warning("push: could not read a session: %s", type(e).__name__)
                continue
            if not waiting and not pending:
                self._seen[s.session_id] = stamp
        newest = {e["tag"]: e for e in out}.values()     # a conversation has one notification: its newest
        there = self._rung(state, "vm:")     # its session moved here: the reply rang as that machine's
        return [e for e in newest if (e["key"], e.get("read", (None,))[-1]) not in there]

    @staticmethod
    def _rung(state: dict, prefix: str = "") -> set[tuple[str, int]]:
        """(a reply's id, its time in ms) of each reply in `done`, by whichever machine's it rang: a moved session takes
        both along, while the key it is done under does not ("<id>" here, "vm:<name>:<id>" there). The time is part of it
        because the chat store's ids are counted per file, so two sessions of one name share them."""
        return {(k.split(":", 2)[2] if k.startswith("vm:") else k, round(at * 1000))
                for k, at in state["done"].items() if k.startswith(prefix)}

    def _vm_events(self, state: dict, vms: dict[str, list[dict]], prefs: Prefs) -> list[dict]:
        """The events of the replies on other machines that have not rung. A reply is done under "vm:<name>:<id>", saved
        with the others, so neither a restart here or there nor an outage rings it twice. What a machine holds when it
        is first configured is not news; a name is never forgotten, so a file that cannot be read for a while loses
        nothing."""
        if not vms:
            return []
        home = PR.chat_home(self.settings.sala_state_dir)     # the machine whose chat is the page's own chat view
        first = state.setdefault("vms", {})
        rang = state.setdefault("vm_rang", {})     # machine -> [[when, session]] of the last VM_WINDOW_S
        out, now = [], self.now()
        rung = self._rung(state)
        for machine, events in vms.items():
            floor = max(state["since"], first.setdefault(machine, now), now - MAX_AGE_S)
            recent = rang[machine] = [r for r in rang.get(machine, []) if now - r[0] < VM_WINDOW_S]
            timely = [e for e in events if e["ts"] / 1000 <= now + VM_AHEAD_S]
            newest = {e["agent"]: e for e in sorted(timely, key=lambda e: e["ts"])}
            for e in sorted(newest.values(), key=lambda e: e["ts"]):
                key, at = f"vm:{machine}:{e['id']}", e["ts"] / 1000
                if e.get("seen"):     # opened there: no ring, and none for one that quiet hours hold
                    state["held"] = [h for h in state["held"] if h.get("key") != key]
                    if at >= floor:
                        state["done"][key] = at
                    continue
                if at < floor or key in state["done"] or (e["id"], e["ts"]) in rung:     # its session moved there
                    continue
                if len(recent) >= VM_RINGS or any(a == e["agent"] and now - t < VM_SESSION_GAP_S for t, a in recent):
                    continue      # not marked done: it rings at a later tick
                state["done"][key] = at
                recent.append([now, e["agent"]])     # a kind that is off counts too: `done` grows no faster than this
                if not (prefs.scheduled if e["kind"] == "scheduled" else prefs.replies != "off"):
                    continue
                # another machine's session is addressed as name@host here: its ids resolve nowhere on this page
                if e["chat"] and home and home.peer.label == machine:
                    url = "chat"
                elif e["name"] and machine in PR.VM.chat_names():     # the page shows no other machine's sessions
                    url = "s/" + quote(f"{e['name']}@{machine}", safe="")
                else:
                    url = "overview"
                # the title opens with this side's name for the machine: no session name there passes for one here
                who = f"{machine} · {e['who']}" if e["who"] else machine
                out.append({"kind": e["kind"], "key": key, "tag": f"sala-chat:{machine}:{e['agent']}", "url": url,
                            "who": who, "line": "", "vm": machine})
        return out

    def _by_store(self, s, prefs: Prefs) -> bool:
        """Whether the chat session's replies come from the chat store (the cards, files and error lines of its turns still come from the transcript)."""
        if prefs.replies != "chat" or not SR.is_ref(s, chat_session()) or not CU.from_store(self.settings.sala_state_dir):
            return False
        # No store file (the Stop hook's write failed or never ran) or one that cannot be stat'ed: the transcript rings, as for a store that cannot be parsed.
        # A reply missing from a store file that EXISTS is not covered: the store is the source of truth there.
        return CU.signature(self.settings.sala_state_dir, s.name) is not None

    def _session_events(self, s, path, size: int, state: dict, floor: float, prefs: Prefs, out: list[dict], by_store: bool = False) -> bool:
        """Adds the events of one session to `out`; True when a reply is not yet known to be final or drawn, so the session is read again."""
        window = CT.WINDOW_FIRST
        while True:
            lines = CT._read_window(path, size, window)
            turns = CT.build_turns(lines, s.status in ("busy", "waiting"))
            # two turns: the first turn of a cut window may be the middle of one the owner started
            if len(turns) >= 2 or window >= size or window >= CT.WINDOW_CAP:
                break
            window *= 4
        waiting, drawn = False, None
        owner = owner_name()
        if prefs.replies == "chat" and SR.is_ref(s, chat_session()):
            return self._thread_events(s, path, turns, lines, state, floor, prefs, owner, out, cards_only=by_store)
        since = CS.sends_only_since(self.settings.sala_state_dir, s.name)      # the chat session's own replies are no news to him from then on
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
            wanted = wanted and not CS.withheld(since, reply["ts"])
            line = first_line(reply["text"], owner, turn.by) if wanted and label != "pre-answer" else ""
            if line and not rings_for_owner(turn, reply["text"], owner):
                line = ""
            if line:
                out.append(self._reply_event(s, kind, reply["uuid"], line, reply["uuid"], ts=reply["ts"],
                                             urgent=_urgent(reply["text"], owner)))
        return waiting

    @staticmethod
    def _store_rings(reply: dict, owner: str) -> bool:
        """THE RING RULE of a store reply, the same table as main's (rings_for_owner): a reply of a turn the owner typed rings, a scheduled turn's rings (under
        SALA_PUSH_SCHEDULED, asked by the caller), and a reply of any other turn (a peer's message, a notice, a board's) rings only when it opens with the urgent mark
        `[for <owner>] urgent: <reason>`. The turn is the one chatunread._replies tells from the store's input lines (reply["by"], reply["scheduled"]); a card or a
        sent file has no store line and rings from the transcript (_thread_events, turn unknown). Differs from the transcript rule in one way: a reply with no input
        line before it in the store (a store that starts mid-turn) is taken as the owner's turn, where the transcript's turn is the real one."""
        return rings_for_owner(_StoreTurn(reply["by"], reply["scheduled"]), reply["body"], owner)

    def _store_events(self, s, state: dict, floor: float, prefs: Prefs, out: list[dict]) -> bool:
        """_session_events for the chat session with replies = chat, read from the store: each reply the owner is to read that no ring was made for yet and that
        _store_rings lets ring. Its `id` is what is remembered as done. A reply rings only when the chat thread (the transcript, as the older rule asks it) draws it:
        the store line is `ok` from the moment the Stop hook writes it, and a hook that refuses the reply is learned only at the next Stop, so a store line alone
        could ring a draft the Stop hooks sent back. The thread's message for the line is looked for (`_thread_has`): none yet and the reply younger than
        THREAD_WAIT_S, and the reply is asked about again at the next tick (True is returned: the caller reads again); none after that, and it was refused or kept back,
        as for the older rule: no ring. A thread message that the transcript path already handled (its uuid is in `done`: a ring made before a deploy, or while this store
        was unreadable) is no news. A session with no transcript to ask rings from the store alone.
        A sent line (`sala chat send`), which no transcript message is the copy of and which the chat draws under its own id, rings on its own rule: an answer or an
        urgent message the queue shows (deliveryqueue.send_states) rings, whatever started the turn; news never rings. One that waits or was withdrawn is left unmarked,
        so it rings if it shows later (the reply it waited behind was refused); one a tap released is marked and rings nothing, since he is looking at it.
        Nothing is changed in `state` and `out` when the read raises, so the caller can read the transcript for this tick."""
        owner = owner_name()
        replies = CU.store_replies(self.settings.sala_state_dir, s.name)
        released = SUP.released_at(self.settings.sala_state_dir) if any(r["sent"] for r in replies) else {}
        marks: dict[str, float] = {}
        found: list[dict] = []
        pending = False
        thread = None
        for r in replies:
            at = r["ts"] / 1000
            if at < floor or r["id"] in state["done"]:
                continue
            line = first_line(CS.own_body(r), owner, r["by"])      # a correction rings with its new words
            if r["sent"]:
                if r["queue"] != DQ.SHOWN:
                    continue
                marks[r["id"]] = at
                if line and r["id"] not in released and r["send"] in ("answer", "urgent") and (prefs.scheduled or not r["scheduled"]):
                    kind, urgent = "scheduled" if r["scheduled"] else "reply", r["send"] == "urgent"
                    event = self._reply_event(s, kind, r["id"], line, r["id"], ts=r["ts"], urgent=urgent)
                    found.append({**event, "send": [s.name, r["id"]]})
                continue
            if (r["scheduled"] and not prefs.scheduled) or not line or not self._store_rings(r, owner):
                marks[r["id"]] = at
                continue
            if thread is None:
                thread = self._thread_messages(s, owner)
            message = None
            if thread is not False:
                got = self._thread_has(thread, first_line(r["body"], owner), at)
                if got is None:
                    if self.now() - at < THREAD_WAIT_S:
                        pending = True
                        continue
                    marks[r["id"]] = at      # refused or kept back
                    continue
                marks[r["id"]] = at
                if got in state["done"]:
                    continue                 # the transcript path handled it already
                message = got
                marks[got] = at              # and the transcript path must not ring this thread message when the store cannot be read next tick
            else:
                marks[r["id"]] = at
            kind, urgent = "scheduled" if r["scheduled"] else "reply", _urgent(r["body"], owner)
            found.append(self._reply_event(s, kind, r["id"], line, message, ts=r["ts"], urgent=urgent))
        state["done"].update(marks)
        out.extend(found)
        return pending

    def _thread_messages(self, s, owner: str):
        """The assistant messages the chat thread draws now, [(uuid, epoch second, first line)]; False when there is no transcript to ask (or it cannot be read)."""
        from . import chatcausal as CC     # here, not at the top: these build on chatkeep, which imports the chat page
        from . import chatthread as TH
        try:
            path = TR.transcript_path(self.settings.projects_dir, s.cwd, s.session_id)
            if path is None:
                return False
            draw = CC.draw(path, owner, state_dir=self.settings.sala_state_dir)
            page = TH.read_tail_page(path, s.session_id, owner, THREAD_MESSAGES, True, draw)[0]
            return [(m.get("uuid"), TH._epoch(m.get("ts")), message_line(m, owner)) for m in page if m["role"] == "assistant" and m.get("uuid")]
        except Exception as e:     # noqa: BLE001 - a transcript that cannot be read leaves the store to ring alone
            log.warning("push: could not ask the chat thread: %s", type(e).__name__)
            return False

    @staticmethod
    def _thread_has(thread: list, line: str, at: float):
        """The uuid of the thread message that is the store reply (the same first line, the nearest in time within THREAD_PAIR_S), None when there is none."""
        near = [(abs(t - at), u) for u, t, ln in thread if ln == line and abs(t - at) <= THREAD_PAIR_S]
        return min(near)[1] if near else None

    def _thread_events(self, s, path, turns: list, lines: list, state: dict, floor: float, prefs: Prefs, owner: str, out: list[dict], cards_only: bool = False) -> bool:
        """_session_events for the chat session with replies = chat: its messages are the ones the chat thread draws from the session. `cards_only`: the replies are
        the store's (_store_events), so a reply of a turn is left to it and what rings here is what the store does not hold: a question card, a sent file, an
        API error's line."""
        from . import chatcausal as CC     # here, not at the top: these build on chatkeep, which imports the chat page
        from . import chatthread as TH
        draw = CC.draw(path, owner, state_dir=self.settings.sala_state_dir)
        scheduled = {r["uuid"] for turn in turns if turn.scheduled for r in turn.replies}
        replies = {r["uuid"]: (turn, r["text"]) for turn in turns for r in turn.replies}
        # the words written on the way to a tool call are no reply of a turn (reply_of drops a tool_use stop), so a progress line is told by its line
        progress = {d.get("uuid") for d in lines if isinstance(d, dict) and d.get("type") == "assistant" and isinstance(d.get("message"), dict)
                    and d["message"].get("stop_reason") == "tool_use" and d["message"].get("model") != "<synthetic>"}
        # one ring per turn: only the last non-empty reply of a finished turn rings, as in _session_events; the others stay silent
        unfinished, final = set(), set()
        for n, turn in enumerate(turns):
            if turn.open or (n == len(turns) - 1 and s.status in ("busy", "waiting")):
                unfinished.update(r["uuid"] for r in turn.replies)
                continue
            last = next((r for r in reversed(turn.replies) if r["text"]), None)
            if last is not None:
                final.add(last["uuid"])
        # The turns are built from the newest bytes of the transcript, the page holds the newest THREAD_MESSAGES: as the transcript grows, a message of the page
        # can lie before the first turn the window holds. Its turn is then unknown, which is not "it belongs to no turn": under cards_only it is left alone (the
        # store rang it or kept it quiet; a card, a file and an API error's line are the newest of the transcript, inside the window).
        horizon = next((t.start_ts / 1000 for t in turns if t.start_ts), None) if cards_only else None
        page = TH.read_tail_page(path, s.session_id, owner, THREAD_MESSAGES, True, draw)[0]
        for message in TH.without_free_words(page, CS.sends_only_since(self.settings.sala_state_dir, s.name)):
            uuid, at = message.get("uuid"), TH._epoch(message.get("ts"))
            if message["role"] != "assistant" or not uuid or at < floor or uuid in state["done"]:
                continue
            if horizon is not None and at < horizon:
                continue
            if uuid in unfinished:     # it may still turn out to be the final reply of its turn
                continue
            if cards_only and uuid in replies:
                continue       # the store rings it (_store_events), which asks the thread whether it is drawn; the id stays unmarked so that ask can tell a ring made here
            state["done"][uuid] = at
            # a progress line stays silent unless its call drew a question card or a file (those are urgent notices and ring as drawn);
            # a reply of a turn rings only as the final one. What is neither (an API error's line, a message that belongs to no turn of the
            # owner) cannot be told apart from a final reply, so it keeps ringing as before.
            if uuid in progress and not any(b["kind"] in ("question", "file_image", "file_sent") for b in message["blocks"]):
                continue
            if uuid in replies and (cards_only or uuid not in final):
                continue
            if uuid in scheduled and not prefs.scheduled:
                continue
            line = message_line(message, owner)
            turn, text = replies.get(uuid, (None, ""))
            if line and rings_for_owner(turn, text, owner):
                kind, urgent = "scheduled" if uuid in scheduled else "reply", _urgent(text, owner)
                out.append(self._reply_event(s, kind, uuid, line, uuid, ts=round(at * 1000), urgent=urgent))
        if cards_only:
            return False
        # a final reply the thread does not draw yet (its Stop hooks still run) is asked about again, for THREAD_WAIT_S at most
        waiting = False
        for reply in (r for turn in turns for r in turn.replies):
            if not reply["text"] or reply["ts"] is None or not reply["uuid"] or reply["uuid"] in state["done"]:
                continue
            at = reply["ts"] / 1000
            if at < floor:
                continue
            if reply["uuid"] in unfinished or self.now() - at < THREAD_WAIT_S:
                waiting = True
            else:     # kept back or refused
                state["done"][reply["uuid"]] = at
        return waiting

    def _reply_event(self, s, kind: str, uuid: str, line: str, message: str | None = None, ts: int = 0,
                     urgent: bool = False) -> dict:
        """`message`: the id of the reply in the chat's thread (the transcript's uuid), when it is known; the tap opens the chat at it (`<view>#m=<id>`). `ts`: the reply's time (epoch ms),
        with which the notice is withdrawn once the owner has opened the conversation that far."""
        chat = SR.is_ref(s, chat_session())
        url = "s/" + quote(s.agent_id, safe="") if s.agent_id and not chat else "chat"   # never the name: it is renamed, and not an address outside Advanced
        event = {"kind": kind, "key": uuid, "tag": f"sala-chat:{getattr(s, 'agent_id', None) or s.name}", "url": url,
                 "who": chat_name(self.settings.sala_state_dir / "sessions.json") if chat else s.name, "line": line}
        if ts:
            event["read"] = [s.name, getattr(s, "agent_id", None), ts]
        if urgent:
            event["urgent"] = True
        if message:
            event["id"] = message
            event["url"] = f"{url}#m={quote(message, safe='')}"
        return event


async def notify_loop(st, notifier: Notifier, watch=None) -> None:
    """Started by app.py's lifespan; ended by `st.shutting_down` and `st.push_stop`."""
    while not st.shutting_down.is_set():
        try:
            # the list's cache starts its own refresh on the running loop, so it is read here and not in the thread
            items, boards, vms = None, [], None
            if notifier.store.subscriptions():
                items, boards = st.your_move_cache.watched(), st.your_move_cache.boards_read()
                vms = watch.poll(read_prefs().replies) if watch else None     # never waits for a machine
            await run_in_threadpool(notifier.tick, items, boards, vms)
        except Exception as e:
            log.warning("push: %s", type(e).__name__)
        try:
            await asyncio.wait_for(st.push_stop.wait(), TICK_S)
        except asyncio.TimeoutError:
            pass
