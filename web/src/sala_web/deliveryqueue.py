"""The one place that decides whether a written reply is held, delivered or left alone: `decide(reply, ctx)`.

Before this module three places held or released a reply, each with its own copy of the rule and its own clock: the chat's causal rule (chatcausal.groups_from),
the strip's gate (stripproject), and the pin at the bottom of the newest page (chatthread._pins). They could disagree, and one case did: a reply written at 03:19
while the chat's last message was an answer was held, the owner typed at 03:22, and the chat then drew the reply ABOVE his message, in the place of the file. Now
every one of them builds the facts and asks `decide`; none of them holds a rule of its own.

THE RULE, in the order `decide` applies it:

  1. drop     a reply with no words (a stub, "nothing to say"): nothing to draw.
  2. drop     a reply the screen has already drawn: it is delivered, it stays where it is.
  3. drop     a reply the conversation has passed: the owner typed after it AND the screen drew a newer reply. Nothing delivers it late. These two rules read what
              the screen drew, so only a caller that has the screen's facts as of the moment asked gives them (`Ctx.drawn`, `Ctx.shown`): the strip does, to close a row
              the page drew or mark it passed. The chat's causal rule (chatcausal.groups_from) does not: a reply it held was held when it was written, and one released
              by the owner's message is drawn after that message whatever the screen's log of the whole transcript says, so the page that drew it below his message
              does not move it back above it on the next read.
  4. hold     a reply that is not final: its Stop hooks have not passed (the caller says so: a reply younger than the hook wait).
  5. hold     the gate is closed (below) and the reply is neither pressed nor urgent.
  6. deliver  anything else. `place` says where it is drawn: "after_prompt" when the owner's newest message is newer than the reply (the reply waited, so it is
              drawn after that message and never above it), else "in_order" (where it was written).

THE GATE (the owner's rule of Dec 7th, `last_is_open`): an answer is drawn at once only while the gate is OPEN, so that answers do not pile up in the chat. It is
open when the chat's last message is the owner's, or is a pre-answer, or there is none. It is closed when the last message is an answer. A last message whose
class is unknown (no class function, or one that raises) leaves it open: an answer is never lost. The class of a message comes from the caller (`Ctx.cls`: the
strip's own projection, "pre-answer" while some row is open just before the message).

Times are numbers in one unit chosen by the caller (the chat's turns give milliseconds, the strip's facts seconds): `decide` only compares them. A reply written at the
same time as the owner's message is not before it (a tie goes to the reply).

This module is pure: it reads no file, no clock and no global, and imports nothing of the app.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

DELIVER, HOLD, DROP = "deliver", "hold", "drop"
IN_ORDER, AFTER_PROMPT = "in_order", "after_prompt"
NO_WORDS, DRAWN, PASSED, HOOKS, GATE, OPEN_GATE, PRESSED, URGENT = "no words", "drawn", "passed", "hooks", "gate", "gate open", "pressed", "urgent"


@dataclass(frozen=True)
class ReplyFacts:
    """One written reply: its uuid, when it was written, whether the owner pressed it, whether it carries the urgent mark, whether it is final (its Stop hooks have
    passed) and whether it has words to draw."""
    uuid: str | None
    ts: float
    urgent: bool = False
    pressed: bool = False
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
    reason: str               # why: NO_WORDS, DRAWN, PASSED, HOOKS, GATE (hold); OPEN_GATE, PRESSED, URGENT (deliver)
    place: str = IN_ORDER     # deliver only: IN_ORDER or AFTER_PROMPT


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
    place = AFTER_PROMPT if older else IN_ORDER
    if reply.pressed:
        return Decision(DELIVER, PRESSED, place)
    if reply.urgent:
        return Decision(DELIVER, URGENT, place)
    if not gate_open(ctx):
        return Decision(HOLD, GATE)
    return Decision(DELIVER, OPEN_GATE, place)


def head(queue: list) -> frozenset:
    """The uuids of the one held group a press may draw: the oldest. Replies are held one group at a time, oldest first, so the others wait for it and become the
    first when it is drawn. `queue`: the held groups, oldest first (chatcausal.held). Empty for none."""
    return frozenset(queue[0]) if queue else frozenset()
