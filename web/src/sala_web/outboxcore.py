"""The outbox core, moved out of app.py's create_app: what keeps a message sent from a page until the session has taken it (the release, track and tick logic).

`outbox_core(st, settings, _live_and_sleeping, _own_pane, upload_path, _send_locked, NOT_SUBMITTED, tick_s, gap_s,
give_up_s, pulled_back, lost_after)` returns
`(session_named, view, readiness, release, track, box_kept, box_emptied, pump_name, outbox_loop)`: the nine that create_app's routes, `_enqueue` and the lifespan
still use (`_session_named`, `_view`, `_readiness`, `_release`, `_track`, `_box_kept`, `_box_emptied`, `_pump_name`, `outbox_loop`). `_outcome`, `_hold` and `_pump_all`
moved with them and stay inside this function, as they were inside create_app. The helpers of create_app that other routes also use stay there and
are passed in under their old names: `_live_and_sleeping`, `_own_pane`, `upload_path`, and the send core's `_send_locked` and `NOT_SUBMITTED` (sendcore.py).
`tick_s`, `gap_s`, `give_up_s`, `pulled_back` and `lost_after` are getters that return app.py's OUTBOX_TICK, OUTBOX_GAP,
OUTBOX_GIVE_UP, PULLED_BACK and OUTBOX_LOST_AFTER at each use, so a test that
sets one on `app` still takes effect. `st` is the shared state (outbox, send_locks, pump_locks, last_sent, track_seen, outbox_kick, shutting_down); no lock, cache
or event is made here. The code moved as it was, except for the constants that are read through the getters.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time

from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from . import modbox as MB
from . import outbox as OB
from . import sessionref as SR
from . import sessions as S
from . import slashesc
from . import tmuxio as T
from . import transcript as TR
from .apphelpers import log
from .config import chat_session

REFUSED_TRIES = 5      # how often a message the pane's box did not take (no Enter pressed) is typed before it is failed


def outbox_core(st, settings, _live_and_sleeping, _own_pane, upload_path, _send_locked, NOT_SUBMITTED, tick_s, gap_s,
                give_up_s, pulled_back, lost_after):
    async def _session_named(ref: str) -> S.Session | None:
        """The session a request names: by its registry id or a unique id prefix (sessionref.find), by its name, or by an old name (the one session
        that had it; two that share an old name match none). The session's list is moved under its id here, once (Outbox.adopt_for)."""
        rows = await run_in_threadpool(_live_and_sleeping)
        hit = None
        by_id = SR.find([{"id": x.agent_id} for x in rows if x.agent_id], ref)
        if by_id is not None:
            hit = next((x for x in rows if x.agent_id == by_id["id"]), None)
        if hit is None:
            hit = next((x for x in rows if x.name == ref), None)
        if hit is None:
            olds = [x for x in rows if ref in (x.aliases or ())]   # a page opened before a rename still names the old name
            hit = olds[0] if len(olds) == 1 else None
        if hit is not None:
            await run_in_threadpool(st.outbox.adopt_for, hit, rows)
        return hit

    def _view(name: str, mid: str) -> dict | None:
        return next((m for m in OB.public(st.outbox.entries(name)) if m["id"] == mid), None)

    async def _readiness(s: S.Session, pane: str) -> tuple[str | None, str]:
        """Whether a message can be typed into the pane now, without typing: (None, "") when it can, else (reason, detail) with a reason of
        OB.REASONS. The same judgments `_send_locked` makes before it types (the pane is the session's own, no dialog or overlay holds the keys, a
        box is there and empty); this is only the look, so that a message that must wait costs no state change and no keypress. Text in the
        box is reported as "draft" with its text, but `_release` does not wait on it: that text is never the owner's, so it is cleared (and kept
        in the cleared-text log) and the message goes in; "draft" stays held only when the keys could not clear it."""
        try:
            if await _own_pane(s) != pane:
                return "pane", ""
            captured = await T.capture(settings, pane)
        except T.TmuxError:
            return "tmux", ""
        probe = await MB.fill(settings, s.pid, "", "insert")
        if window := T.window_card(captured):
            return "window", window["title"]
        if (probe is not None and probe.refusal == "dialog") or T.overlay(captured):
            return "dialog", ""
        state, box_text = T.input_box(captured)
        if probe is not None and probe.refusal is None and probe.is_filled:
            return ("draft", probe.text) if probe.text.strip() else (None, "")
        if state == "missing":
            return ("dialog", "") if T.dialog(captured)[0] else ("noInput", "")
        if state == "text":
            return "draft", T.shown_text(box_text)
        return None, ""

    def _outcome(resp: Response) -> tuple[str, str | None, str, str]:
        """What `_send_locked` answered, as (kind, reason, detail, error). kind: ok (typed and submitted), key (a dialog's option was pressed),
        hold (nothing was typed: wait), refused (the box did not take it and no Enter was pressed: type it again),
        pasted (typed, not submitted: the text may sit in the box), fail."""
        try:
            body = json.loads(bytes(resp.body))
        except ValueError:
            body = {}
        err = str(body.get("error") or "")
        if resp.status_code == 200:
            return ("key" if body.get("dialogAnswer") else "ok"), None, "", ""
        if isinstance(body.get("boxText"), str):
            return "hold", "draft", body["boxText"], err
        if body.get("why") == "window":
            return "hold", "window", str(body.get("window") or ""), err
        if body.get("noInputBox"):
            return "hold", "noInput", "", err
        if err.startswith("a dialog is open in the pane"):
            return "hold", "dialog", "", err
        if err == NOT_SUBMITTED:
            if body.get("noEnter"):
                return "refused", None, "", err
            return "pasted", "draft", "", err
        if err.startswith("pane ") or err == "session has no tmux pane on record":
            return "hold", "pane", "", err
        if resp.status_code == 502:
            return "hold", "tmux", "", err
        return "fail", body.get("why"), "", err or f"HTTP {resp.status_code}"

    def _hold(name: str, mid: str, reason: str, detail: str = "") -> None:
        """The message waits for `reason`. A reason that means the session or its pane is not there is given up on after OUTBOX_GIVE_UP s: the
        message is failed with its text kept (Edit takes it back), never dropped."""
        e = st.outbox.get(name, mid)
        if e is None or e["state"] != OB.HELD:
            return
        now = int(time.time() * 1000)
        lost = (e.get("lostAt") or now) if reason in ("gone", "pane", "tmux") else None
        if lost is not None and now - lost > give_up_s() * 1000:
            st.outbox.update(name, mid, state=OB.FAILED, reason=None, detail="", why="lost",
                          error="the session did not come back, or its pane was not found, for a long while; the message was not sent")
            return
        st.outbox.update(name, mid, reason=reason, detail=detail, lostAt=lost)

    def _tried(name: str, mid: str, own: bool = False) -> bool:
        """One more failed try of a held message. `own`: the pane was ready at the look and this message's send still
        could not go. After OB.STUCK_TRIES such failures in a row (`fails`; any other wait starts it again) it is marked
        `passed`, on disk and in the page's list, before any later message is sent. True when marked."""
        e = st.outbox.get(name, mid)
        if e is None or e["state"] != OB.HELD:
            return False
        tries = min((e.get("tries") or 0) + 1, OB.STUCK_TRIES)
        fails = min((e.get("fails") or 0) + 1, OB.STUCK_TRIES) if own else 0
        passed = bool(e.get("passed")) or fails >= OB.STUCK_TRIES
        st.outbox.update(name, mid, tries=tries, fails=fails, passed=passed)
        return passed

    def _wait(name: str, mid: str, reason: str) -> None:
        """A message that waits for the session or its pane: nothing behind it can go either."""
        _hold(name, mid, reason)
        _tried(name, mid)

    def _box_kept(name: str, pane: str) -> list[str]:
        """The entries that say a take-back left this pane's input line as it was (`keptBox`, on disk with them): while any does, the
        line's text is not cleared by the sender."""
        return [x["id"] for x in st.outbox.entries(name) if x.get("keptBox") == pane]

    def _box_emptied(name: str, pane: str) -> None:
        for i in _box_kept(name, pane):
            st.outbox.update(name, i, keptBox=None)

    async def _release(name: str, s: S.Session | None, locked: bool = False) -> None:
        """Send the held messages of one session, oldest first, for as long as the pane can take the next. The first one
        it can not send stops the others behind it, unless it is marked `passed` (_tried): those then go, and it stays
        held. A message that fails does not stop them either (its text is kept and the owner is told). `locked`: the
        caller (a take-back) already holds the pane's send lock."""
        over: set[str] = set()      # marked `passed` and tried in this pass
        while True:
            e = st.outbox.head(name, over)
            if e is None:
                return
            mid = e["id"]
            if s is None:
                _wait(name, mid, "gone")
                return
            if s.sleeping or not s.pid:
                # nothing held is ever typed into a session on another machine: the owner sends it there, or cancels it
                _wait(name, mid, "asleep")
                return
            pane = s.pane_id
            if not pane:
                _wait(name, mid, "pane")
                return
            reason, detail = await _readiness(s, pane)
            if reason is None:
                _box_emptied(name, pane)
            cur = st.outbox.get(name, mid)
            if cur is None or cur["state"] != OB.HELD:
                continue                      # cancelled or edited while the pane was looked at
            if cur["pasted"]:
                # a paste of this message landed and its Enter did not: only the box holding exactly it is submitted, and a box that is empty now
                # says nothing of whether it went in, so it is failed, never pasted again
                if reason == "draft" and T.retry_matches(detail, cur["text"]):
                    reason = None
                elif reason in (None, "draft"):
                    st.outbox.update(name, mid, state=OB.FAILED, reason=None, detail="", pasted=False, why="unsure",
                                  error="the message left the pane's input box and "
                                        "sala can not tell whether it was sent")
                    continue
            elif reason == "draft" and not _box_kept(name, pane):
                reason = None     # text in the input line is not the owner's: it is cleared below, never waited for
            if reason:
                _hold(name, mid, reason, detail)
                _tried(name, mid)
                return
            paths = [upload_path(n) for n in cur["uploads"]]
            if any(p is None or not p.is_file() for p in paths):
                st.outbox.update(name, mid, state=OB.FAILED, reason=None, detail="", why="fileMissing",
                                 error="an uploaded file is missing")
                continue
            retry = bool(cur["pasted"])
            stuck = (cur.get("tries") or 0) >= OB.STUCK_TRIES      # its reason stays up during a retry
            st.outbox.update(name, mid, state=OB.TYPING, reason=cur["reason"] if stuck else None, detail="",
                             attempts=cur["attempts"] + 1)
            try:
                async with contextlib.nullcontext() if locked else st.send_locks.setdefault(pane, asyncio.Lock()):
                    resp, _answered = await _send_locked(s, pane, cur["text"], paths, None, retry, None, clear_stray=True,
                                                      plain_only=bool(cur.get("plain")))
            except T.TmuxError as ex:
                st.outbox.update(name, mid, state=OB.HELD, reason="tmux", detail="", error=str(ex)[:200])
                _tried(name, mid)
                return
            kind, why, box, err = _outcome(resp)
            if kind == "ok":
                st.outbox.update(name, mid, state=OB.QUEUED, reason=None, detail="", error="", sentAt=int(time.time() * 1000), pasted=False,
                              pid=s.pid, procStart=S.proc_start(s.pid), sessionId=s.session_id,
                              tries=0, fails=0, passed=False)
                st.last_sent[pane] = ((cur["text"].strip(), tuple(cur["uploads"])), time.monotonic(), None)
                await asyncio.sleep(gap_s())
            elif kind == "key":
                st.outbox.update(name, mid, state=OB.DELIVERED, reason=None, detail="", sentAt=int(time.time() * 1000))
            elif kind == "refused":
                n = cur.get("refused", 0) + 1
                if n < REFUSED_TRIES:     # typed again at a later tick; text left in the box is cleared first, as any is
                    st.outbox.update(name, mid, state=OB.HELD, reason=None, detail="", error="",
                                     pasted=False, refused=n)
                else:
                    st.outbox.update(name, mid, state=OB.FAILED, reason=None, detail="",
                                     pasted=False, refused=n, why="notTaken",
                                     error="the pane's input box did not take the message; not sent")
                return
            elif kind == "pasted":
                st.outbox.update(name, mid, state=OB.HELD, reason="draft", detail="", pasted=True, error=err)
                if not _tried(name, mid, own=True):
                    return
                over.add(mid)
            elif kind == "hold":
                st.outbox.update(name, mid, state=OB.HELD, error="")
                _hold(name, mid, why or "noInput", box)
                if not _tried(name, mid, own=why in ("noInput", "draft")):
                    return
                over.add(mid)
            else:
                st.outbox.update(name, mid, state=OB.FAILED, reason=None, detail="", error=err, why=why)

    async def _track(name: str, s: S.Session | None) -> None:
        """Messages sent and not yet shown by the transcript: a user line (or a queued_command attachment) that has them makes them delivered. A
        message the session's process never read (the process ended, and the transcript has the CLI's enqueue line for it and no line that took
        it) is lost with that process: it is held again and sent again. No other evidence moves it; with none it stays
        queued. A failed one of unknown outcome (why "unsure") is delivered by the same user line, else stays failed."""
        queued = sorted((e for e in st.outbox.entries(name) if e["state"] == OB.QUEUED), key=lambda e: e.get("sentAt") or 0)
        unsure = OB.unsettled(st.outbox.entries(name), int(time.time() * 1000))
        looked = queued + unsure
        if not looked or s is None:
            return
        path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)
        if path is None:
            return
        try:
            fstat = path.stat()
        except OSError:
            return
        dead = [e["id"] for e in queued if e.get("pid") and not S.pid_alive(e["pid"], e.get("procStart"))]
        key = ((fstat.st_size, fstat.st_mtime_ns), tuple(e["id"] for e in looked), tuple(dead))
        if st.track_seen.get(name) == key:
            return
        st.track_seen[name] = key
        msgs, cur, _end = await run_in_threadpool(TR.read_tail_page, path, s.session_id, OB.PAGE_N)
        # a message typed before the page's first line (a long turn since) is looked for further back: once per entry, so that one never
        # delivered does not read the transcript again at each pump
        done = st.track_deep.setdefault(name, set())
        done &= {e["id"] for e in looked}
        deep = [e["sentAt"] for e in looked if e.get("sentAt") and e["id"] not in done]
        if deep and OB.needs_back(msgs, cur, min(deep) - OB.SLACK_MS):
            msgs = await run_in_threadpool(OB.read_back_to, path, s.session_id, msgs, cur, min(deep) - OB.SLACK_MS)
        done.update(e["id"] for e in looked)
        rows = OB.rows_from_messages(msgs)
        # a message typed before a /clear (another conversation, the same live process) is matched apart, so that it never stands in the way
        # of the ones typed after it
        old = [e for e in looked if e.get("sessionId") not in ("", None, s.session_id) and e["id"] not in dead]
        now_run = sorted((e for e in looked if e not in old), key=lambda e: e.get("sentAt") or 0)
        took = set(OB.delivered_ids(now_run, rows)) | set(OB.delivered_ids(old, rows))
        for mid in took:
            st.outbox.update(name, mid, state=OB.DELIVERED, error="", why=None)
        waiting = [e for e in queued if e["id"] not in took and e["id"] not in dead and e.get("sentAt")]
        # a chat message the CLI took for an unknown command never gets a user line: failed, so it can be sent again
        slashed = [e for e in waiting if slashesc.is_slash(e["text"])]
        if slashed and SR.is_ref(s, chat_session()):
            refusals = await run_in_threadpool(OB.read_refusals, path, min(e["sentAt"] for e in slashed) - OB.SLACK_MS)
            refused = set(OB.refused_ids(slashed, refusals, st.refused_seen.setdefault(name, set())))
            for mid in refused:
                st.outbox.update(name, mid, state=OB.FAILED, reason=None, detail="", sentAt=None, pid=None,
                                 procStart=None, why="unknownCommand",
                                 error="Claude Code read it as a command it does not know and did not take it")
            waiting = [e for e in waiting if e["id"] not in refused]
        if waiting:     # one that was pulled back into the input line (an Up nothing here accounted for) is in no queue: told, with its text
            ops = await run_in_threadpool(OB.read_ops, path, min(e["sentAt"] for e in waiting))
            for mid in OB.popped_ids(waiting, ops):
                st.outbox.update(name, mid, state=OB.FAILED, reason=None, detail="", sentAt=None, pid=None, procStart=None,
                                 why="pulledBack", error=pulled_back())
        gone = [e for e in queued if e["id"] in dead and e["id"] not in took]
        if gone:
            ops = await run_in_threadpool(OB.read_ops, path, min(e["sentAt"] for e in gone if e.get("sentAt")) - OB.SLACK_MS)
            for mid in OB.lost_ids(gone, ops):
                st.outbox.update(name, mid, state=OB.HELD, reason=None, detail="", error="", sentAt=None, pid=None, procStart=None, resent=True, pasted=False)
                log.info("outbox: a message was lost with the session's process; held to be sent again")

    idle_since: dict[str, float] = {}      # a list's key -> when its session, with a queued message, was seen idle

    def _reads_back(text: str) -> bool:
        """Whether the transcript reader gives a line of these words back as the owner's, whole: it cuts a long one and
        takes one that opens with a tag for the CLI's own, so their absence says nothing."""
        block = TR._user_text_block(text.replace("\t", "    "))
        return block is None or (block["kind"] == "text" and not block["truncated"])

    async def _missing(key: str, s: S.Session | None) -> None:
        """A queued message the transcript still does not show after the session has been idle `lost_after` s is failed
        with its text (why "unsure"), and never typed again by sala: nothing proves it did not arrive. `_track` goes on
        looking for it (OB.unsettled). Left alone: a slash command, for many write no line, and a message whose line
        can not be read back (_reads_back). "shell" is idle too: the turn is over and a background shell runs."""
        queued = sorted((e for e in st.outbox.entries(key) if e["state"] == OB.QUEUED and e.get("sentAt")),
                        key=lambda e: e["sentAt"])
        if not queued or s is None or s.sleeping or s.status not in ("idle", "shell"):
            idle_since.pop(key, None)
            return
        now = time.monotonic()
        if now - idle_since.setdefault(key, now) < lost_after():
            return
        sent_by = int((time.time() - lost_after()) * 1000)
        chat = SR.is_ref(s, chat_session())      # there a slash is typed as words (slashesc), so it has its line
        due = [e for e in queued if e["sentAt"] <= sent_by and (chat or not slashesc.is_slash(e["text"]))
               and _reads_back(e["text"])]
        if not due:
            return
        idle_since[key] = now - max(lost_after() - 10.0, 0.0)      # one left waiting: looked at again in 10 s
        since = due[0]["sentAt"] - OB.SLACK_MS
        path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)
        if path is None:
            return
        # read afresh and back to the oldest: `_track` looks further back only once for each message
        msgs = await run_in_threadpool(OB.read_messages_since, path, s.session_id, since)
        for sid in {e.get("sessionId") for e in due} - {s.session_id, "", None}:      # typed before a /clear
            old = TR.transcript_path(settings.projects_dir, s.cwd, sid)
            if old is not None:
                msgs += await run_in_threadpool(OB.read_messages_since, old, sid, since)
        took = set(OB.delivered_ids(queued, OB.rows_from_messages(msgs)))
        ops = []      # the queue is looked at only while the registry itself does not say idle
        if s.raw_status != "idle":
            ops = await run_in_threadpool(OB.read_ops, path, since, OB.TAKE_BACK_MAX_BYTES)
        for e in due:
            cur = st.outbox.get(key, e["id"])
            if cur is None or cur["state"] != OB.QUEUED:
                continue
            if e["id"] in took:
                st.outbox.update(key, e["id"], state=OB.DELIVERED, error="", why=None)
                continue
            after = e["sentAt"] - OB.SLACK_MS
            held = OB.queue_items([o for o in ops if o["ts"] >= after])      # empty for a session at rest
            if OB.blank_queued(ops, after) or OB.norm_text(e["text"]) in held:
                continue
            st.outbox.update(key, e["id"], state=OB.FAILED, reason=None, detail="", pasted=False, why="unsure",
                             error="the session went idle and its transcript does not show this message; "
                                   "it may or may not have arrived")
            log.info("outbox: %s: a queued message missing from an idle session's transcript is failed, text kept",
                     key)

    async def _pump_name(name: str, s: S.Session | None) -> None:
        async with st.pump_locks.setdefault(name, asyncio.Lock()):
            await _track(name, s)
            await _missing(name, s)
            await _release(name, s)

    async def _pump_all() -> None:
        if not st.outbox.names_with_work() and not st.outbox.names_unsettled():
            return
        rows = await run_in_threadpool(_live_and_sleeping)
        await run_in_threadpool(lambda: [st.outbox.adopt_for(x, rows) for x in rows])   # a list kept under a name before lists were kept by id moves under the id (a session with no id keeps its name)
        names = list(dict.fromkeys([*st.outbox.names_with_work(), *st.outbox.names_unsettled()]))
        by_key = {OB.key_of(x): x for x in rows}
        for name in names:
            try:
                await _pump_name(name, by_key.get(name))
            except Exception as e:   # one session's trouble never stops the others' messages
                log.warning("outbox: %s: %s", name, type(e).__name__)

    async def outbox_loop() -> None:
        while not st.shutting_down.is_set():
            try:
                await _pump_all()
            except Exception as e:
                log.warning("outbox: %s", type(e).__name__)
            try:
                await asyncio.wait_for(st.outbox_kick.wait(), tick_s())
            except asyncio.TimeoutError:
                pass
            st.outbox_kick.clear()

    return _session_named, _view, _readiness, _release, _track, _box_kept, _box_emptied, _pump_name, outbox_loop
