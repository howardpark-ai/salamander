"""The one place that decides whether a written reply is held, delivered or left alone: `decide(reply, ctx)`.

Before this module three places held or released a reply, each with its own copy of the rule and its own clock: the chat's causal rule (chatcausal.groups_from),
the strip's gate (stripproject), and the pin at the bottom of the newest page (chatthread._pins). They could disagree, and one case did: a reply written at 03:19
while the chat's last message was an answer was held, the owner typed at 03:22, and the chat drew the reply in the place of the file, above his message. Now
every one of them builds the facts and asks `decide`; none of them holds a rule of its own. The owner's later rule: nothing written earlier is moved under his
later message (the chat is in time order). That rule is replaced (SA-15, SA-16): a reply the gate held is not drawn as written once his message arrives, since the answer to his prompt comes first and the held news is written fresh by the session.

THE RULE, in the order `decide` applies it:

  1. drop     a reply with no words (a stub, "nothing to say"): nothing to draw.
  2. drop     a reply the screen has already drawn: it is delivered, it stays where it is.
  3. drop     a reply the conversation has passed: the owner typed after it AND the screen drew a newer reply. Nothing delivers it late. These two rules read what
              the screen drew, so only a caller that has the screen's facts as of the moment asked gives them (`Ctx.drawn`, `Ctx.shown`): the strip does, to close a row
              the page drew or mark it passed. The chat's causal rule (chatcausal.groups_from) does not: a reply it held was held when it was written, and one the owner's message found waiting is withdrawn, whatever the screen's log of the whole transcript says.
  4. hold     a reply that is not final: its Stop hooks have not passed (the caller says so: a reply younger than the hook wait).
  5. hold     the gate is closed (below) and the reply is not urgent.
  6. deliver  anything else. A delivered reply is drawn where it was written (time order); a reply that waited is withdrawn by its caller when the owner's next message arrives (chatcausal.groups_from).

THE GATE (the owner's rule of Dec 7th, `last_is_open`): an answer is drawn at once only while the gate is OPEN, so that answers do not pile up in the chat. It is
open when the chat's last message is the owner's, or is a pre-answer, or there is none. It is closed when the last message is an answer. A last message whose
class is unknown (no class function, or one that raises) leaves it open: an answer is never lost. The class of a message comes from the caller (`Ctx.cls`: the
strip's own projection, "pre-answer" while some row is open just before the message).

Times are numbers in one unit chosen by the caller (the chat's turns give milliseconds, the strip's facts seconds): `decide` only compares them. A reply written at the
same time as the owner's message is not before it (a tie goes to the reply).

THE SENDS (`send_states`): a message the chat session stored with `sala chat send` is queued here over the stored lines, not over the transcript. It is shown at
once when the last chat line is the owner's or an interim one, or there is none, and an urgent or `--soon` one always; after an answer (or news) it waits on its
"answer ready" row, unless he is in the chat as it is stored (chatactive.py). One that showed when it was stored stays shown (`at_once`: it queues as an urgent one does); every send of a scheduled turn is stored so. A tap releases a waiting one; the owner's next message withdraws what still waits (its promise record is not touched). A reply the Stop stored
before any send, or beside one, is a chat line for this rule and is itself decided by `decide`.

REPLACED AND SAME TOPIC (`fold`, `successors`, `topics`): a send may declare which earlier drafts it takes in and which
sends it stands beside on the same topic (chatstore.write_send). A draft taken in is FOLDED: never counted, rung,
listed, released or drawn. A send the chat has shown is never folded. A
declaration counts only while the declaring line is not withdrawn: a new answer nobody can see replaces nothing.

This module is pure: it reads no file, no clock and no global, and imports nothing of the app.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

DELIVER, HOLD, DROP = "deliver", "hold", "drop"
NO_WORDS, DRAWN, PASSED, HOOKS, GATE, OPEN_GATE, URGENT = "no words", "drawn", "passed", "hooks", "gate", "gate open", "urgent"


@dataclass(frozen=True)
class ReplyFacts:
    """One written reply: its uuid, when it was written, whether it carries the urgent mark, whether it is final (its Stop hooks have
    passed) and whether it has words to draw."""
    uuid: str | None
    ts: float
    urgent: bool = False
    final: bool = True
    has_words: bool = True


@dataclass(frozen=True)
class Ctx:
    """What the chat looks like when the reply is asked about.
    last      the chat's last message as chatturns.last_message gives it: {"by": "human" | "reply", "ts": ...}; None for none
    cls       a function from the last message's time to its class ("pre-answer", "answer" or None for unknown); None: every class is unknown
    prompt    when the owner's newest message was written; None for none
    drawn     the uuids of the replies the screen has drawn
    shown     when the newest reply the screen has drawn was written; None for none (a reply is passed once `prompt` and `shown` are both newer than it)"""
    last: dict | None = None
    cls: Callable[[float], str | None] | None = None
    prompt: float | None = None
    drawn: frozenset = frozenset()
    shown: float | None = None


@dataclass(frozen=True)
class Decision:
    kind: str                 # DELIVER, HOLD or DROP
    reason: str               # why: NO_WORDS, DRAWN, PASSED, HOOKS, GATE (hold); OPEN_GATE, URGENT (deliver)


def gate_open(ctx: Ctx) -> bool:
    """Whether the chat's last message leaves the answer gate open (the module text)."""
    last = ctx.last
    if not isinstance(last, dict) or last.get("by") == "human":
        return True
    ts = last.get("ts")
    if isinstance(ts, bool) or not isinstance(ts, (int, float)) or ctx.cls is None:
        return True
    try:
        return ctx.cls(ts) != "answer"
    except Exception:
        return True


def decide(reply: ReplyFacts, ctx: Ctx) -> Decision:
    """What happens to `reply` in the chat described by `ctx` (the module text has the rule and its order)."""
    if not reply.has_words:
        return Decision(DROP, NO_WORDS)
    if reply.uuid is not None and reply.uuid in ctx.drawn:
        return Decision(DROP, DRAWN)
    older = ctx.prompt is not None and reply.ts < ctx.prompt
    if older and ctx.shown is not None and reply.ts < ctx.shown:
        return Decision(DROP, PASSED)
    if not reply.final:
        return Decision(HOLD, HOOKS)
    if reply.urgent:
        return Decision(DELIVER, URGENT)
    if not gate_open(ctx):
        return Decision(HOLD, GATE)
    return Decision(DELIVER, OPEN_GATE)


SHOWN, WAITING, WITHDRAWN, FOLDED = "shown", "waiting", "withdrawn", "folded"


def send_states(lines, released) -> dict[str, str]:
    """{id: SHOWN, WAITING or WITHDRAWN} for every send among `lines`.
    lines     (id, ts in ms, code) of each stored line, in store order. code: "owner" (his message), "send", "now" (urgent or `--soon`), "send-interim" and
              "now-interim" (the sends), "reply" and "interim" (a final reply shown in the chat), "" (a line the chat does not hold)
    released  {id: epoch seconds} of the taps on "answer ready" rows: a waiting send is in the chat from its tap on, so the lines written after it see it there."""
    state: dict[str, str] = {}
    waiting: dict[str, bool] = {}      # id -> whether it leaves the chat open (an interim) once shown
    open_ = True
    for lid, ts, code in lines:
        if waiting and released:
            due = sorted((released[i] * 1000, i) for i in waiting if i in released and released[i] * 1000 <= ts)
            for _, i in due:
                state[i], open_ = SHOWN, waiting.pop(i)
        if code == "owner":
            state.update(dict.fromkeys(waiting, WITHDRAWN))
            waiting.clear()
            open_ = True
        elif code.startswith(("send", "now")):
            leaves = code.endswith("interim")
            if open_ or code.startswith("now"):
                state[lid], open_ = SHOWN, leaves
            else:
                state[lid], waiting[lid] = WAITING, leaves
        elif code:
            open_ = code == "interim"
    for i in released:
        if i in state:
            state[i] = SHOWN      # tapped after the last line, or after his message had withdrawn it
    return state


def fold(state: dict, declared, of: tuple = (SHOWN, WAITING)) -> dict[str, str]:
    """`state` (send_states) with the drafts a later send took in as FOLDED. `declared`: (id of a send, the ids it took
    in) in store order; an id whose state is not in `of` keeps it. A withdrawn send stays withdrawn, and a withdrawn
    send's own declaration is not counted."""
    out = dict(state)
    for lid, ids in declared:
        if state.get(lid) != WITHDRAWN:
            out.update({i: FOLDED for i in ids if state.get(i) in of})
    return out


def successors(state: dict, declared) -> dict[str, str]:
    """{replaced id: the id of the newest send that stands in its place}. `declared`: (id of a send, the ids it replaces) in store order; a withdrawn send's
    declaration is not counted. A chain (b replaces a, c replaces b) leads each to its end."""
    by: dict[str, str] = {}
    for lid, ids in declared:
        if state.get(lid) != WITHDRAWN:
            by.update({i: lid for i in ids if i != lid})
    for i in list(by):
        seen = {i}
        while by[i] in by and by[by[i]] not in seen:
            seen.add(by[i])
            by[i] = by[by[i]]
    return by


def topics(state: dict, declared) -> dict[str, str]:
    """{id: the id that names its topic} for every send another is tied to: replacing it, or standing beside it on the same topic. `declared`: (id of a send,
    the ids it ties to) in store order; a withdrawn send's declaration is not counted."""
    up: dict[str, str] = {}

    def root(i: str) -> str:
        while up.setdefault(i, i) != i:
            up[i] = up[up[i]]
            i = up[i]
        return i
    for lid, ids in declared:
        if state.get(lid) != WITHDRAWN:
            for i in ids:
                up[root(i)] = root(lid)
    return {i: root(i) for i in list(up)}


def head(queue: list) -> frozenset:
    """The uuids of the one held group an open may replace: the oldest. Replies are held one group at a time, oldest first, so the others wait for it and become the
    first when it is drawn. `queue`: the held groups, oldest first (chatcausal.held). Empty for none."""
    return frozenset(queue[0]) if queue else frozenset()
