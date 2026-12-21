"""The one rule that closes a promise record, the fallback for a missed report, and the alert for an overdue one.

SHOWN. A record closes when the chat drew a message whose store line carries `kept:<record id>`: `{closed_by: that message's id, why: "shown"}`, written once. A
reply that is stored, or accepted by the hooks, but not drawn closes nothing at once. "Drawn" is the page's report (chatrendered.py); the id it names is the store
line's when the thread built the message from the line, else the transcript copy's uuid, paired the way the thread pairs them (chatview). The report can come before
the store line is written (a reply is drawn while it streams), so the rule is read again from the log on every tick, not only when a report arrives.

FROM THE RECORD. The chat holds the answer but no report that it was drawn came for SALA_PROMISE_FALLBACK_MINUTES (default 60): the record closes with that
message's id and `why: "record"`. A reply held back from the chat (stripsource.peers) is not in the chat: its row stays, and its press releases it.

OVERDUE. No record closes on its age. One open past the same time with no answer line stays open, and one message naming it goes to the session's lead
(lib/promise-alert.sh: sala's own inbox push; never the owner). The alert state is written before the send, so a restart never sends it twice: a send that certainly
did not arrive (the script says so) is tried again, one that may have arrived is not.

Only a line that carries the mark is known to answer a promise: nothing else in the store ties a reply to one, so an unmarked reply closes nothing by itself.
Whoever finds it in the chat closes the record by naming it: `sala chat settle <record id> <message id>` (promises.settle)."""

from __future__ import annotations

import asyncio
import logging
import subprocess
import time
from pathlib import Path

from . import chatcausal as CC
from . import chatrendered as RN
from . import chatstore as CS
from . import chatturns as CT
from . import chatview as CV
from . import promises as PM
from . import sessionref as SR
from . import stripsource as SS
from . import transcript as TR
from .config import chat_session, owner_name, sala_setting

log = logging.getLogger("sala_web")

TICK_S = 10.0
DEFAULT_FALLBACK_MIN = 60.0
RETRY_MS = 10 * 60 * 1000          # an alert that did not arrive is tried again this much later
GIVE_UP_MS = 24 * 3600 * 1000      # and given up this long after it first fell due
ALERT_SH = Path(__file__).resolve().parents[3] / "lib" / "promise-alert.sh"


def fallback_ms() -> float:
    try:
        v = float(sala_setting("SALA_PROMISE_FALLBACK_MINUTES"))
    except ValueError:
        v = DEFAULT_FALLBACK_MIN
    return (v if v > 0 else DEFAULT_FALLBACK_MIN) * 60000


def _copies(rows: list[dict], need: list[dict], sess, projects_dir: Path, root: Path, owner: str, cache: dict) -> dict[str, str]:
    """{store line id: the uuid of its transcript copy} for the lines around `need`."""
    if sess is None or not need:
        return {}
    path = TR.transcript_path(projects_dir, sess.cwd, sess.session_id)
    if path is None:
        return {}
    lo = min(int(d["ts"]) for d in need) - CV.SLACK_S * 1000
    hi = max(int(d["ts"]) for d in need) + CV.SLACK_S * 1000
    lines = [ln for ln in CV._lines(rows, CT._mark_re(owner)) if lo <= ln.ts <= hi]
    shown, held = CV._window(path, sess.session_id, owner, False, CC.draw(path, owner, state_dir=root), lo / 1000, hi / 1000, cache)
    msgs = shown + held
    return {ln.r["id"]: msgs[i]["uuid"] for i, ln in CV._match(lines, msgs).items()}


def reconcile(root: Path, name: str, sess, projects_dir: Path, owner: str, cache: dict, now_ms: int) -> int:
    """Close the records of session `name` whose answer the chat has drawn, and note the transcript uuid of each record's request (the row's press goes there).
    Returns how many closed."""
    records = PM.open_of(root, name)
    if not records:
        return 0
    rows = CS.lines(root, name)
    kept = PM.answered(rows, [r for _, r in records])
    drawn = {RN.fold(i) for i in RN.shown(root, name).ids}
    by_id = {d.get("id"): d for d in rows}
    asked = [by_id.get((r.get("asked") or {}).get("id")) for _, r in records if not (r.get("asked") or {}).get("mid")]
    need = [d for ds in kept.values() for d in ds if RN.fold(d["id"]) not in drawn] + [d for d in asked if d]
    try:
        copies = _copies(rows, need, sess, projects_dir, root, owner, cache)
    except Exception as e:      # noqa: BLE001 - a transcript that cannot be read leaves the records open; the drawn store ids still close
        log.warning("promise: transcript not read: %s", type(e).__name__)
        copies = {}
    closed = 0
    for path, rec in records:
        mid = copies.get((rec.get("asked") or {}).get("id"))
        if mid and (rec.get("asked") or {}).get("mid") != mid:
            def note(r, mid=mid):
                if r.get("state") != PM.OPEN:
                    return False
                r["asked"]["mid"] = mid
            PM.update(root, path, note)
        by = next((u for d in kept.get(rec["id"], []) for u in (d["id"], copies.get(d["id"])) if u and RN.fold(u) in drawn), "")
        if by:
            closed += PM.close(root, path, PM.SHOWN, now_ms, by)
    return closed


def alert_text(records: list[dict], session: str, minutes: float) -> str:
    """What the lead reads: the records by id, never a message's words."""
    ids = ", ".join(r["id"] for r in records)
    return ("[sala promise] session %s promised an answer, and after %g min the chat record holds none that names it. Still open: %s. "
            "Look for the answer in the chat (`sala chat log --session %s`): if it is there, close the record with `sala chat settle <record id> <message id>`; "
            "if not, get the answer into the chat. The owner was told nothing." % (session, minutes, ids, session))


def send_alert(session: str, text: str) -> int:
    """lib/promise-alert.sh: 0 delivered to a lead; any other exit means it certainly did not arrive."""
    return subprocess.run(["bash", str(ALERT_SH), session], input=text, capture_output=True, text=True, timeout=60).returncode


def _mark_alert(root: Path, path: Path, state: str, **more) -> bool:
    def change(r):
        a = r.get("alert")
        if not isinstance(a, dict) or (state == "sending" and a.get("state") != "due"):
            return False
        a.update(state=state, **more)
    return PM.update(root, path, change) is not None


def _from_record(root: Path, now_ms: int, limit_ms: float, held) -> None:
    """Close each open record whose answer the store has held for `limit_ms`; mark an alert due on each open one past `limit_ms` with no answer line."""
    by_session: dict[str, list[tuple[Path, dict]]] = {}
    for path, rec in PM.entries(root):
        if rec.get("state") == PM.OPEN:
            by_session.setdefault(str(rec.get("session") or ""), []).append((path, rec))
    for session, group in by_session.items():
        try:
            kept = PM.answered(CS.lines(root, session), [r for _, r in group])
            back = held(session) if kept else frozenset()
        except Exception as e:      # noqa: BLE001 - an unread store says nothing: nothing closes and nobody is told
            log.warning("promise: record of %s not read: %s", session, type(e).__name__)
            continue
        for path, rec in group:
            answers = kept.get(rec["id"], [])
            seen = next((d for d in answers if d["id"] not in back), None)
            if seen is not None:
                if now_ms - int(seen["ts"]) >= limit_ms:
                    PM.close(root, path, PM.FROM_RECORD, now_ms, seen["id"])
            elif not answers and now_ms - (rec.get("opened_at") or now_ms) >= limit_ms and not rec.get("alert"):
                def due(r):
                    if r.get("state") != PM.OPEN or r.get("alert"):
                        return False
                    r["alert"] = {"state": "due", "tries": 0, "next": 0, "since": now_ms}
                PM.update(root, path, due)


def expire(root: Path, now_ms: int, limit_ms: float, send=send_alert, held=lambda session: frozenset()) -> None:
    """The fallback (`_from_record`), then the alerts that are due: one message a session, naming its records. `held(session)`: the ids of its replies kept back."""
    _from_record(root, now_ms, limit_ms, held)
    due: dict[str, list[tuple[Path, dict]]] = {}
    for path, rec in PM.entries(root):
        a = rec.get("alert")
        if rec.get("state") == PM.OPEN and isinstance(a, dict) and a.get("state") == "due" and a.get("next", 0) <= now_ms:
            if now_ms - a.get("since", now_ms) > GIVE_UP_MS:
                _mark_alert(root, path, "failed")
                continue
            due.setdefault(str(rec.get("session") or ""), []).append((path, rec))
    for session, group in due.items():
        group = [(p, r) for p, r in group if _mark_alert(root, p, "sending")]
        if not group:
            continue
        try:
            code = send(session, alert_text([r for _, r in group], session, limit_ms / 60000))
        except Exception as e:      # noqa: BLE001 - a send cut off may have arrived: left as "sending", never sent twice
            log.warning("promise: alert for %s not confirmed: %s", session, type(e).__name__)
            continue
        for path, rec in group:
            if code == 0:
                _mark_alert(root, path, "sent")
            else:
                _mark_alert(root, path, "due", tries=rec["alert"].get("tries", 0) + 1, next=now_ms + RETRY_MS)
        if code:
            log.warning("promise: alert for %s not delivered (exit %d)", session, code)


def held_ids(st, settings, rows, now_ms: int):
    """`held` for `expire`: the replies of a running session kept back from the chat (they are not in it, so the fallback closes nothing over them)."""
    def of(session: str) -> frozenset:
        sess = SR.pick(rows(), session)
        if sess is None:
            return frozenset()
        groups = SS.peers(sess, settings.projects_dir, settings.sala_state_dir, now_ms / 1000, st.promise_cache.setdefault("held", {}), CC._FACTS, CC._LOCK, owner_name())
        return frozenset(m["id"] for g in groups for m in g)
    return of


def chat_reconcile(st, settings, rows, now_ms: int) -> int:
    """`reconcile` for the chat session, the one whose messages the page reports drawn. `rows()`: the live and sleeping sessions."""
    name = chat_session()
    if not name:
        return 0
    sess = SR.pick(rows(), name)
    return reconcile(settings.sala_state_dir, sess.name if sess else name, sess, settings.projects_dir, owner_name(), st.promise_cache, now_ms)


async def watch_loop(st, settings, rows) -> None:
    """The lifespan's task."""
    def tick() -> None:
        now = int(time.time() * 1000)
        chat_reconcile(st, settings, rows, now)      # before the fallback: a record whose answer was drawn is closed as shown
        expire(settings.sala_state_dir, now, fallback_ms(), held=held_ids(st, settings, rows, now))
    while True:
        await asyncio.sleep(TICK_S)
        try:
            await asyncio.to_thread(tick)
        except Exception as e:      # noqa: BLE001 - one bad tick never ends the loop
            log.warning("promise: watch failed: %s", type(e).__name__)
