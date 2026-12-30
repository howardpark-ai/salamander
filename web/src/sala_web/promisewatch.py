"""What the server does with the open promise records of the chat session, every few seconds: close the ones answered in the chat, alert the lead about the late ones.

SHOWN. A record closes when the chat drew a reply whose store line carries `kept:<record id>`: `{closed_by: that message's id, why: "shown"}`, written once. An
interim send that carries it closes the record only when its own record was written, so something still stands for what is owed. A reply
that is stored, or accepted by the hooks, or held back (stripsource.held), but not drawn closes nothing, however long ago it was written. "Drawn" is the page's report
(chatrendered.py); the id it names is the store line's when the thread built the message from the line, else the transcript copy's uuid, paired the way the thread
pairs them (chatview). The report can come before the store line is written (a reply is drawn while it streams), so the rule is read again from the log on every tick,
not only when a report arrives. Only a line that carries the mark is known to answer a promise: nothing else in the store ties a reply to one. Whoever finds an
unmarked answer in the chat closes the record by naming it: `sala chat settle <record id> <message id>` (promises.settle).

OVERDUE. Time closes nothing. A record open for SALA_PROMISE_ALERT_MINUTES (default 60) stays open, and one message naming it goes to the lead of the session's project
(lib/promise-alert.sh: sala's own inbox push; never to the session itself, never to the owner), whether no answer was written or one was and the chat never showed it.
The alert is marked sent only when the send said so. A send that failed or was cut off is due again later, so the lead may read one twice and never misses one, and is
listed in undelivered-alarms.json until it arrives or its record is settled (undelivered.py).
Once none of the records it was sent for is open, the script is run with `--over`, which closes the board item where the
alert had to be filed as one.

THE HELD PROMISE. A record can close while the "on it" that made it still waits to be seen (its answer shown first).
No row is left for it and it says nothing any more,
so it is superseded then (`drop_held`): a stored draft is never drawn. A tap on the row of an answer has the promise's
drafts written afresh with it (`draft_ids`).

NOT IN THE CHAT. A record that promises nothing in this chat (promises.void_outside) is voided first: it is no row and nobody is alerted about it."""

from __future__ import annotations

import asyncio
import logging
import subprocess
import time
from pathlib import Path

from . import chatcausal as CC
from . import chatrendered as RN
from . import chatstore as CS
from . import chatsuperseded as SUP
from . import chatturns as CT
from . import chatview as CV
from . import panelstore as PS
from . import promiselink as PL
from . import promises as PM
from . import sessionref as SR
from . import stripsource as SS
from . import transcript as TR
from . import undelivered as UD
from .config import chat_session, owner_name, sala_setting

log = logging.getLogger("sala_web")

TICK_S = 10.0
DEFAULT_ALERT_MIN = 60.0
RETRY_MS = 10 * 60 * 1000          # an alert not known to have arrived is tried again this much later
GIVE_UP_MS = 24 * 3600 * 1000      # and given up this long after it first fell due
DROP_WINDOW_MS = 24 * 3600 * 1000      # a record closed longer ago than this has no held reply the chat still lists
SEND_TIMEOUT_S = 600      # above the script's own limits (a board send: 180 s): a kill here would send it again
ALERT_SH = Path(__file__).resolve().parents[3] / "lib" / "promise-alert.sh"


def alert_after_ms() -> float:
    """How long a promise may stay open before its lead is alerted (config.example, SALA_PROMISE_ALERT_MINUTES)."""
    try:
        v = float(sala_setting("SALA_PROMISE_ALERT_MINUTES"))
    except ValueError:
        v = DEFAULT_ALERT_MIN
    return (v if v > 0 else DEFAULT_ALERT_MIN) * 60000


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


def drawn_ids(root: Path, name: str, ids: set[str], sess, projects_dir: Path, owner: str, cache: dict) -> dict[str, str]:
    """{store line id: the uuid the chat draws that message under} for the `ids` the store has: the transcript copy's, as the thread draws it (chatview), else the
    store id (a message the session's transcript does not hold is drawn under it). Kept in `cache` while the store, the transcript and `ids` are unchanged."""
    path = TR.transcript_path(projects_dir, sess.cwd, sess.session_id)
    st = None if path is None else path.stat()
    key = (PS.stamp(root, name), sess.session_id, st and (st.st_size, st.st_mtime_ns), tuple(sorted(ids)))
    memo = cache.get("promise-drawn")
    if memo is None or memo[0] != key:
        rows = CS.lines(root, name)
        need = [d for d in rows if d.get("id") in ids]
        copies = _copies(rows, need, sess, projects_dir, root, owner, cache)
        memo = cache["promise-drawn"] = (key, {d["id"]: copies.get(d["id"], d["id"]) for d in need})
    return memo[1]


def reconcile(root: Path, name: str, sess, projects_dir: Path, owner: str, cache: dict, now_ms: int) -> int:
    """Close the records of session `name` whose answer the chat has drawn, and note the transcript uuid of each record's request (the row's press goes there).
    Returns how many closed."""
    records = PM.open_of(root, name)
    if not records:
        return 0
    rows = CS.lines(root, name)
    kept = PM.answered(rows, [r for _, r in records])
    drawn = PM.drawn(root, name)
    by_id = {d.get("id"): d for d in rows}
    asked = [by_id.get((r.get("asked") or {}).get("id")) for _, r in records if not (r.get("asked") or {}).get("mid")]
    need = [d for ds in kept.values() for d in ds if RN.fold(d["id"]) not in drawn] + [d for d in asked if d]
    try:
        copies = _copies(rows, need, sess, projects_dir, root, owner, cache)
    except Exception as e:      # noqa: BLE001 - a transcript that cannot be read leaves the records open; the drawn store ids still close
        log.warning("promise: transcript not read: %s", type(e).__name__)
        copies = {}
    closed = 0
    opened = {r["id"] for _, r in PM.entries(root)}
    for path, rec in records:
        mid = copies.get((rec.get("asked") or {}).get("id"))
        if mid and (rec.get("asked") or {}).get("mid") != mid:
            def note(r, mid=mid):
                if r.get("state") != PM.OPEN:
                    return False
                r["asked"]["mid"] = mid
            PM.update(root, path, note)
        by = next((u for d in kept.get(rec["id"], []) if d.get("label") != "pre-answer" or d["id"] in opened for u in (d["id"], copies.get(d["id"])) if u and RN.fold(u) in drawn), "")
        if by:
            closed += PM.close(root, path, PM.SHOWN, now_ms, by)
    return closed


def draft_ids(root: Path, name: str, held: list[dict], uuid: str) -> tuple[list[str], list[str]] | None:
    """(the store ids of the drafts a tap on the held reply `uuid` has written afresh (`held`: stripsource.held), with
    the held promise that reply keeps, in the
    order written; every id those replies go by); None when `uuid` is no stored draft."""
    tapped = next((h for h in held if h["answer"] == uuid and h.get("release")), None)
    if tapped is None:
        return None
    kept = {k for d in CS.lines(root, name) if d.get("id") in tapped["ids"] for k in d.get("kept") or []}
    rows = [h for h in held if h is tapped or h.get("release") and kept & set(h["ids"])]
    drafts = list(dict.fromkeys(i for h in rows for i in h["release"]))
    return drafts, list(dict.fromkeys(i for h in rows for i in h["ids"]))


def drop_held(root: Path, name: str, sess, projects_dir: Path, owner: str, cache: dict, now_ms: int) -> None:
    """Supersede the held "on it" of each record of session `name` that closed because its answer was shown (THE HELD
    PROMISE, above)."""
    if sess is None:
        return
    closed = {r["id"] for _, r in PM.of_session(root, name)
              if r.get("why") in (PM.SHOWN, PM.SETTLED)
              and now_ms - (r.get("closed_at") or 0) < DROP_WINDOW_MS} - SUP.uuids(root)
    if not closed:
        return
    held = SS.held(sess, projects_dir, root, now_ms / 1000, cache, CC._FACTS, CC._LOCK, owner)
    interim = {d.get("id") for d in CS.lines(root, name) if d.get("label") == "pre-answer"}
    ids = [i for h in held if not h["past"] and h.get("release") and closed & set(h["ids"]) and set(h["release"]) <= interim
           for i in h["ids"]]
    if ids:
        # released, so the send queue counts it as passed and no later send waits behind it; superseded, so it is never drawn
        SUP.add(root, ids, now_ms / 1000, key="released", auto=True)
        SUP.add(root, ids, now_ms / 1000, auto=True)


def send_over(session: str) -> int:
    """lib/promise-alert.sh --over: closes the job alert filed for this session's late promises, if one was. 0 done."""
    cmd = ["bash", str(ALERT_SH), "--over", session]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=SEND_TIMEOUT_S).returncode


def settle_alerts(root: Path, name: str, now_ms: int, over=send_over) -> None:
    """Once no record an alert was tried for is open, say so (`over`), once; a failure is tried again RETRY_MS later. An
    alert not known to have gone counts too: a send cut off may have arrived."""
    mine = PM.of_session(root, name)
    alerted = [(p, r) for p, r in mine if (r.get("alert") or {}).get("state")]
    ended = [p for p, r in alerted if r.get("state") != PM.OPEN and not r["alert"].get("over")]
    still = any(r.get("state") == PM.OPEN or r["alert"].get("over_next", 0) > now_ms for _, r in alerted)
    if not ended or still:
        return
    try:
        code = over(name)
    except Exception as e:      # tried again, as a failed exit is
        log.warning("promise: alert of %s not closed: %s", name, type(e).__name__)
        code = -1
    if code:
        log.warning("promise: alert of %s not closed (exit %d)", name, code)
    done = {"over_next": now_ms + RETRY_MS} if code else {"over": True}
    for path in ended:
        PM.update(root, path, lambda r: r["alert"].update(done))


def settle_all(root: Path, now_ms: int, over=send_over) -> None:
    """`settle_alerts` for every session with an ended record whose alert is not closed yet: a record ends for a session
    that is no longer the chat too (`void_outside`, `sala chat settle`)."""
    rows = CS._registry_rows(root)
    names = set()
    for _, r in PM.entries(root):
        alert = r.get("alert") or {}
        if alert.get("state") and not alert.get("over") and r.get("state") != PM.OPEN:
            names.add((SR.find(rows, r.get("sid") or "") or {}).get("name") or r.get("session"))
    for name in sorted(n for n in names if n):
        settle_alerts(root, name, now_ms, over)


def alert_text(records: list[tuple[dict, str]], session: str, minutes: float) -> str:
    """What the lead reads: each record by id with where its answer stands, never a message's words. `records`: (record, the id of its written answer or "")."""
    each = "; ".join("%s (%s)" % (r["id"], "answer %s is written, not shown in the chat" % a if a else "no answer written") for r, a in records)
    return ("[sala promise] session %s promised the owner an answer in the chat, and after %g min the chat has shown none: %s. "
            "Get each answer into the chat. The record closes by itself when a reply that ends in `<!-- kept: q:<record id> -->` is shown there. "
            "If an answer is in the chat already (`sala chat log --session %s`), close its record with `sala chat settle <record id> <message id>`. "
            "The owner was told nothing." % (session, minutes, each, session))


def send_alert(session: str, text: str) -> int:
    """lib/promise-alert.sh: 0 delivered to a lead; any other exit means it did not arrive."""
    cmd = ["bash", str(ALERT_SH), session]
    return subprocess.run(cmd, input=text, capture_output=True, text=True, timeout=SEND_TIMEOUT_S).returncode


def _mark(root: Path, path: Path, **alert) -> bool:
    def change(r):
        if r.get("state") != PM.OPEN:
            return False
        r["alert"] = {**(r.get("alert") or {}), **alert}
    return PM.update(root, path, change) is not None


def expire(root: Path, name: str, now_ms: int, limit_ms: float, send=send_alert) -> None:
    """Alert the lead of session `name` about its records open for `limit_ms` or more, in one message, and no second time once it arrived. The next try is written before the
    send, and "sent" only after it succeeded: a stop in between leaves the alert due."""
    late: list[tuple[Path, dict]] = []
    for path, rec in PM.open_of(root, name):
        a = rec.get("alert") or {}
        if now_ms - (rec.get("opened_at") or now_ms) < limit_ms or a.get("state") in ("sent", "failed") or a.get("next", 0) > now_ms:
            continue
        since = a.get("since", now_ms)
        if now_ms - since > GIVE_UP_MS:
            _mark(root, path, state="failed")
            UD.given_up(root, rec, now_ms)
            log.warning("promise: alert for %s given up", rec["id"])
        elif _mark(root, path, state="due", since=since, tries=a.get("tries", 0) + 1, next=now_ms + RETRY_MS):
            late.append((path, rec))
    if not late:
        return
    kept = PM.answered(CS.lines(root, name), [r for _, r in late])
    try:
        code = send(name, alert_text([(r, kept[r["id"]][-1]["id"] if r["id"] in kept else "") for _, r in late], name, limit_ms / 60000))
    except Exception as e:      # noqa: BLE001 - a send cut off is not known to have arrived: it stays due
        log.warning("promise: alert for %s not confirmed: %s", name, type(e).__name__)
        UD.failed(root, [r for _, r in late], now_ms)
        return
    if code:
        log.warning("promise: alert for %s not delivered (exit %d)", name, code)
        UD.failed(root, [r for _, r in late], now_ms)
        return
    for path, _ in late:
        _mark(root, path, state="sent")
    UD.clear(root, [r for _, r in late])


def _chat(settings, rows):
    """(the name, the Session or None) of the chat session, the one whose messages the page reports drawn; None when
    none is set. `rows()`: the live and sleeping sessions; only a registered one can be it, for its answers close
    promises and release held ones."""
    ref = chat_session()
    if not ref:
        return None
    sess = SR.pick([s for s in rows() if s.agent_id], ref)
    return (sess.name if sess else (SR.find(CS._registry_rows(settings.sala_state_dir), ref) or {}).get("name") or ref), sess


def chat_reconcile(st, settings, rows, now_ms: int) -> int:
    """`reconcile` for the chat session (the page has just reported what it drew)."""
    chat = _chat(settings, rows)
    if not chat:
        return 0
    closed = reconcile(settings.sala_state_dir, *chat, settings.projects_dir, owner_name(), st.promise_cache, now_ms)
    held = st.promise_cache.setdefault("held", {})
    drop_held(settings.sala_state_dir, *chat, settings.projects_dir, owner_name(), held, now_ms)
    return closed


def tick(st, settings, rows, now_ms: int, send=send_alert, over=send_over) -> None:
    """One round for the chat session."""
    chat = _chat(settings, rows)
    if chat is None:
        settle_all(settings.sala_state_dir, now_ms, over)
        UD.sync(settings.sala_state_dir)
        return
    PM.void_outside(settings.sala_state_dir, chat[0], now_ms)
    PM.fill_asked(settings.sala_state_dir, chat[0], st.promise_cache.setdefault("asked", set()))      # before reconcile, which notes the request's transcript uuid
    reconcile(settings.sala_state_dir, *chat, settings.projects_dir, owner_name(), st.promise_cache, now_ms)      # before the alerts: an answer that was drawn is not late
    held = st.promise_cache.setdefault("held", {})
    drop_held(settings.sala_state_dir, *chat, settings.projects_dir, owner_name(), held, now_ms)
    try:
        PL.link(settings, *chat, st.promise_cache.setdefault("link", {}), now_ms)      # after reconcile, which notes the request's transcript uuid
    except Exception as e:      # noqa: BLE001 - a link that fails leaves a row drawn; the alerts still go
        log.warning("promise: link failed: %s", type(e).__name__)
    settle_all(settings.sala_state_dir, now_ms, over)
    UD.sync(settings.sala_state_dir)
    expire(settings.sala_state_dir, chat[0], now_ms, alert_after_ms(), send)


async def watch_loop(st, settings, rows) -> None:
    """The lifespan's task."""
    while True:
        await asyncio.sleep(TICK_S)
        try:
            await asyncio.to_thread(tick, st, settings, rows, int(time.time() * 1000))
        except Exception as e:      # noqa: BLE001 - one bad tick never ends the loop
            log.warning("promise: watch failed: %s", type(e).__name__)
