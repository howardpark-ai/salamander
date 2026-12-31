"""Taking a notice back: which notices are out, what each one asked for, and which are now handled (notify.py sends the withdrawals).

In the notifier's state (push-state.json):
  "shown"  {tag: {"at": when it was sent, "slot": its collapse slot or None, "parts": [what it says]}}
  "gone"   the tags withdrawn lately, newest last. Every push carries the newest GONE_SENT of them and GET /api/push/gone all of them, so a
           device that missed a withdrawal closes the notice at its next push or start.

A notice is handled when all its parts are (one notice can hold several things: the message sent when quiet hours end): an item when it is
off the Your move list, a reply when the owner has opened its conversation that far. What was read on another
machine is not known here, so a notice of such replies alone is not kept.

A push service keeps a message with a `Topic` header only until a newer one of the same topic comes, so a withdrawal sent under its
notice's topic replaces a notice not yet delivered. Google's service holds no more than four such topics for a device that is off and says
nothing about which it drops beyond that, so a notice takes one of SLOTS slots only while one is free and goes without a topic otherwise.
"""

from __future__ import annotations

SLOTS = 4
SHOWN_MAX = 100
GONE_MAX = 100
GONE_SENT = 20      # a push's plaintext has 4 KB at most


def part_of(event: dict) -> list:
    if event["kind"] == "yourmove":
        return ["item", event["key"], event.get("source", "")]
    if event.get("read"):
        return ["chat", *event["read"]]      # [name, agent_id, the reply's time]
    return ["other"]      # never handled


def note_shown(state: dict, tag: str, events: list[dict], now: float, ttl: float) -> int | None:
    """Records a notice about to be sent and gives its slot. One sent longer than `ttl` ago has left the push service, and its slot is free."""
    shown = state.setdefault("shown", {})
    before = shown.pop(tag, {}).get("slot")
    state["gone"] = [t for t in state.get("gone", ()) if t != tag]
    if events and all("vm" in e for e in events):
        return None      # another machine's alone: never taken back, so it holds no slot and no place among those out
    taken = {e["slot"] for e in shown.values() if now - e["at"] < ttl}
    slot = before if before is not None and before not in taken else next((n for n in range(SLOTS) if n not in taken), None)
    shown[tag] = {"at": now, "slot": slot, "parts": [part_of(e) for e in events]}
    while len(shown) > SHOWN_MAX:
        del shown[next(iter(shown))]
    return slot


def take_back(state: dict, handled) -> list[tuple[str, dict]]:
    """Removes and returns the notices whose every part `handled` says is done, as (tag, its record)."""
    shown = state.get("shown", {})
    done = [(tag, entry) for tag, entry in shown.items() if all(handled(part) for part in entry["parts"])]
    if done:
        for tag, _ in done:
            del shown[tag]
        tags = [tag for tag, _ in done]
        state["gone"] = ([t for t in state.get("gone", ()) if t not in tags] + tags)[-GONE_MAX:]
    return done


def message(state: dict, tag: str) -> dict:
    """The withdrawal of one notice: it shows nothing, and closes the notices of every tag in "gone"."""
    recent = [t for t in state.get("gone", ()) if t != tag]
    return {"withdraw": True, "gone": [tag, *recent[::-1]][:GONE_SENT]}


def topic(slot: int | None) -> str | None:
    return None if slot is None else f"sala{slot}"
