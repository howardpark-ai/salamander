"""The send core, moved out of app.py's create_app: what delivers a message to a session's pane (the page's send and the outbox's release both end here).

`send_core(st, settings)` returns `(duplicate, log_cleared, send_locked, answer_dialog, not_submitted)`. `send_locked` pastes and submits, or answers the dialog the pane
shows; the helpers it calls (`_box_refused`, `_replace_box`, `_send_by_mod`, `_enter_by_mod`, `_mod_confirms`, `_paste_and_submit`) moved with it and stay inside this
function, as they were inside create_app. The other four are what create_app's routes and outbox still call: `duplicate` (`_duplicate`), `log_cleared` (`_log_cleared`),
`answer_dialog` (`_answer_dialog`) and `not_submitted` (`NOT_SUBMITTED`, the words of a message that was pasted but not submitted, which the outbox compares with).
`st` is the shared state (`st.cleared_log`); no lock, cache or event is made here. The code moved as it was, except that it is wrapped in this function.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

from starlette.responses import JSONResponse, Response

from . import modbox as MB
from . import outbox as OB
from . import sessionref as SR
from . import sessions as S
from . import slashesc
from . import tmuxio as T
from .apphelpers import _err, log
from .appconst import MOD_ENTER_POLL, MOD_ENTER_WAIT, MOD_SEND_MAX
from .config import chat_session
from .peer_guard import chat_on

PASTE_DRAW_WAIT = 0.3   # seconds after the text is pasted for the pane to draw it, before the box is read (a test with a made-up pane sets it to 0)


def send_core(st, settings):
    def _duplicate() -> Response:
        return JSONResponse({"ok": False, "duplicate": True, "error": "already sent a moment ago"}, status_code=409)

    def _box_refused(box_text: str, hidden: tuple[bool, bool], changed: bool = False, why: str | None = None,
                     exact: bool = False) -> Response:
        """The 409 for a box that holds text: the text itself rides along (boxText), which is what the page shows and what its
        Replace sends back as `replace`; boxHidden says lines are out of view, boxChanged that the text was not the one the
        request saw. `exact`: the text is the pane mod's own reading of the box, which has no indent to take off."""
        return JSONResponse({"ok": False, "error": why or "pane input box is not empty; nothing sent",
                             "boxText": slashesc.unescape(box_text) if exact else T.shown_text(box_text),
                             "boxHidden": any(hidden), "boxChanged": changed}, status_code=409)

    def _log_cleared(s: S.Session, text: str, doing: str = "clearing") -> None:
        """Keep what is about to be emptied out of a pane's input line (outbox-cleared.jsonl), before the keys that empty it: the text there is
        never the owner's own, but it can be found. A log that cannot be written never stops the send. `doing` is the log line's word
        (a take-back also keeps text it leaves where it is)."""
        try:
            st.cleared_log.append(s.name, text)
        except OSError as e:
            log.warning("send: could not keep the text cleared from %s's input line: %s", s.name, type(e).__name__)
        log.info("send: %s %d characters from %s's input line (kept in %s)", doing, len(text), s.name, OB.CLEARED_FILE)

    async def _replace_box(s: S.Session, pane: str, captured: str, box_text: str, replace: str) -> Response | None:
        """The box holds text and the request asks to replace it: clear it only when it still reads exactly what the page
        saw, else refuse with what it reads now. None when it was cleared (the caller reads the pane again); a response when
        not, with nothing typed. The text is kept in the cleared-text log before the keys go in."""
        if T.shown_text(box_text) != replace:
            return _box_refused(box_text, T.box_hidden(captured), changed=True,
                                why="the pane input box changed since it was shown; nothing cleared or sent")
        _log_cleared(s, replace)
        ok, why = await T.clear_box(settings, pane)
        if ok:
            return None
        fresh = await T.capture(settings, pane)
        state, now = T.input_box(fresh)
        if state == "text":
            return _box_refused(now, T.box_hidden(fresh), changed=T.shown_text(now) != replace, why=f"{why}; nothing typed")
        return _err(409, f"{why}; nothing typed", why="inputBox")

    async def _send_locked(s: S.Session, pane: str, text: str, paths: list[Path],
                           answered_before: str | None, retry: bool = False,
                           replace: str | None = None, clear_stray: bool = False,
                           plain_only: bool = False) -> tuple[Response, str | None]:
        """Paste and submit, or answer the dialog the pane shows. Returns the response and, for a dialog answer,
        the dialog's text (what a repeat of the same answer is compared with). retry is the page's Retry of a message
        that failed: when the pane's box already holds that very message, it is submitted as it stands, not pasted again.
        replace is the text the page saw in a box it was refused for: the box is emptied first, but only while it still
        reads exactly that (a box the owner has changed since is refused again with its new text, nothing typed). Text in the box with no
        `replace` is refused with its text, as it always was, unless clear_stray (only the outbox sets it): then it is cleared the same way
        (the owner never writes in the terminal, so it is not his), kept in the cleared-text log, and a box the keys cannot empty is refused with its text, nothing typed, as before. A Retry (`retry`) keeps its own rule: a box
        that holds that very message is submitted, a box with anything else is refused with its text.
        plain_only (another machine's typing): only into an empty prompt, never a dialog's key and never a box in shell
        mode; a box that holds text is refused with it, and Retry and Replace treat it as they do here. The chat session
        takes nothing into a box in shell mode from here either: that box runs what is typed into it, mark or not."""
        text = MB.enter_safe(text)      # a trailing backslash would turn the Enter into a line break (every path below presses one)
        chat = SR.may_be_chat(s, chat_session())
        if chat:
            text = slashesc.escape(text)    # the chat page's words never run as a command
        try:
            ppid = await T.pane_pid(settings, pane)
        except T.TmuxError as e:
            return _err(409, f"pane {pane} not found ({e})", why="noPane"), None
        if not S.is_same_or_descendant(s.pid, ppid):
            return _err(409, f"pane {pane} does not belong to session {s.name}; nothing sent", why="noPane"), None
        captured = await T.capture(settings, pane)
        # off: the box is never read back
        at_prompt = T.input_box(captured)[0] in (("empty", "text") if chat_on() else ("empty",))
        if (plain_only and (T.overlay(captured) or not at_prompt)) or ((plain_only or chat) and T.shell_mode(captured)):
            return _err(409, "the session is not at an empty prompt; nothing typed", why="inputBox"), None
        # the pane's mod, when it answers, says what the prompt box holds and whether a dialog holds the keys: the box is then
        # judged by the box itself and the screen only refuses (_send_by_mod); with no answer, or a send it does not take
        # (files, a shell command, a long text), everything below runs as it always did
        probe = None
        if (not plain_only and not paths and MB.normalize(text) and len(text) <= MOD_SEND_MAX
                and not text.lstrip().startswith(T.SHELL)):
            probe = await MB.fill(settings, s.pid, "", "insert")
        if probe is not None:
            done = await _send_by_mod(s, pane, captured, probe, text, paths, answered_before, retry, replace, clear_stray)
            if done is not None:
                return done
        state, box_text = T.input_box(captured)
        if state == "missing":
            # a Retry of a message that was pasted while the screen could not be read as a box: the box itself may still hold it
            held = None
            if retry and replace is None and not paths and answered_before is None:
                held = await _mod_confirms(s.pid, captured, text, "retry")
            if held is not None:
                if MB.enter_safe(held) != held:
                    await T.paste(settings, pane, " ")      # the box ends in the backslash itself: a space ends the continuation first
                await T.send_enter(settings, pane)
                return JSONResponse({"ok": True, "imagesPasted": 0, "imagesAttached": 0, "filesPasted": 0,
                                     "resubmitted": True, "confirmedByMod": True}), None
            return await _answer_dialog(pane, captured, text, paths, answered_before)
        if answered_before is not None:
            return _duplicate(), None  # the dialog this answered is gone: a copy now would be typed as a prompt
        hidden = T.box_hidden(captured)
        if clear_stray and not plain_only and state == "text" and replace is None and not retry:
            replace = T.shown_text(box_text)      # text in the line is not the owner's: cleared (and logged) below, not refused (a Retry still is)
        if state == "text" and replace is not None and not (retry and not paths and T.retry_matches(box_text, text, *hidden)):
            refused = await _replace_box(s, pane, captured, box_text, replace)
            if refused is not None:
                return refused, None
            captured = await T.capture(settings, pane)  # read the emptied box afresh: its shell mode may have changed
            state, box_text = T.input_box(captured)
            retry, hidden = False, T.box_hidden(captured)
            if state == "missing":
                return _err(409, "the input box disappeared after it was cleared; nothing typed", why="inputBox"), None
            if (plain_only or chat) and T.shell_mode(captured):    # a scrolled box shows no "!" until it is emptied
                return _err(409, "the session is not at an empty prompt; nothing typed", why="inputBox"), None
        if T.shell_mode(captured) and text.lstrip().startswith(T.SHELL):
            # the box is already in shell mode (it starts with "!"): the command's own "!" would be a second one
            text = text.lstrip()[len(T.SHELL):]
            if not text.strip() and not paths:
                return _err(400, "nothing to send after the ! the pane's shell mode already has"), None
        return await _paste_and_submit(s.pid, pane, state, text, paths, box_text if retry else None, hidden, box_text), None

    # what the page has always been told when the message did not end up submitted (the paste path's own words)
    NOT_SUBMITTED = "the input box disappeared while pasting; pasted but not submitted"

    async def _send_by_mod(s: S.Session, pane: str, captured: str, probe: MB.Filled, text: str, paths: list[Path],
                           answered_before: str | None, retry: bool,
                           replace: str | None, clear_stray: bool = False) -> tuple[Response, str | None] | None:
        """The pane's mod answered (`probe` is its answer to an empty insert: what the box holds, and whether a dialog holds
        the keys). The box is judged by the box itself, never by finding it on the screen; the screen only refuses, when it
        positively shows something over the box (T.overlay), and a screen where no box can be found is no reason to refuse.

        Returns (response, dialog text) when the send is settled here, or None to let the screen-reading path run exactly as it
        always did: a send the mod path does not take (files, whose image chips only a paste makes; a shell command, which a
        fill would send as a plain prompt; a pane already in shell mode; a long text), a mod that cannot fill (no composer, an
        unanswered fill) and a box that holds text the screen reads as text too (its rule for a box with text is unchanged:
        refuse, or Enter for a Retry of that very message, or Replace). Nothing is typed before the answers say it is safe, and
        after an Enter that did not take, the text is cleared, never submitted twice."""
        if probe.refusal == "dialog" or T.overlay(captured):
            return await _answer_dialog(pane, captured, text, paths, answered_before)
        if probe.refusal is not None or not probe.is_filled:
            return None
        if answered_before is not None:
            return _duplicate(), None  # the dialog this answered is gone: a copy now would be typed as a prompt
        want = MB.normalize(text)
        if T.shell_mode(captured):
            return None
        draft = probe.text
        if draft.strip():
            if T.input_box(captured)[0] == "text":
                return None
            # the screen cannot see the draft the mod reports (a scrolled box, a layout it does not know): the mod's text is the box
            if retry and T.retry_matches(draft, text):
                if MB.enter_safe(draft) != draft:      # the box holds the message with its backslash last: an Enter would only break the line
                    fixed = await MB.fill(settings, s.pid, MB.enter_safe(draft), "replace")
                    if fixed is None or not fixed.is_filled or MB.normalize(fixed.text) != MB.normalize(draft):
                        return _err(409, NOT_SUBMITTED, why="notTaken"), None
                return await _enter_by_mod(s.pid, pane, MB.normalize(draft), resubmitted=True), None
            if clear_stray and replace is None and not retry:
                replace = draft                    # not the owner's text: cleared (and logged) below, not refused (a Retry still is)
            if replace is None:
                return _box_refused(draft, (False, False), exact=True), None
            if not T.retry_matches(draft, replace):
                return _box_refused(draft, (False, False), changed=True, exact=True,
                                    why="the pane input box changed since it was shown; nothing cleared or sent"), None
            _log_cleared(s, draft)
            cleared = await MB.fill(settings, s.pid, "", "replace")
            if cleared is None or not cleared.is_filled or cleared.text.strip():
                return _box_refused(cleared.text if cleared is not None and cleared.text.strip() else draft, (False, False),
                                    changed=True, exact=True, why="the input box still holds text; nothing typed"), None
        filled = await MB.fill(settings, s.pid, text, "replace")
        if filled is None or filled.refusal == "dialog" or not filled.is_filled or MB.normalize(filled.text) != want:
            # the box did not take the message as it is (or the mod did not say): leave nothing of it there
            await MB.fill(settings, s.pid, "", "replace")
            log.info("send: the pane's box did not take the message through the mod; cleared, nothing sent")
            # noEnter: no Enter was pressed, so the message may be typed again. Not so on a retry: an earlier Enter was.
            body = {"ok": False, "error": NOT_SUBMITTED, "why": "notTaken", "noEnter": not retry}
            return JSONResponse(body, status_code=409), None
        return await _enter_by_mod(s.pid, pane, want, resubmitted=False), None

    async def _enter_by_mod(pid: int, pane: str, want: str, resubmitted: bool) -> Response:
        """The box holds `want` (as the mod read it). One Enter, then the box is read again through the mod: no longer that text
        (empty, or anything else) means it went in; still that text for MOD_ENTER_WAIT seconds means an overlay took the Enter, so
        the text is cleared and the message reported not sent. The Enter is never pressed a second time."""
        await T.send_enter(settings, pane)
        deadline = time.monotonic() + MOD_ENTER_WAIT
        held = False
        while True:
            await asyncio.sleep(MOD_ENTER_POLL)
            now = await MB.draft(settings, pid)
            if now is not None:
                held = MB.normalize(now) == want
                if not held:
                    break
            if time.monotonic() >= deadline:
                break
        if held:
            await MB.fill(settings, pid, "", "replace")
            log.info("send: the Enter did not submit the box's text (an overlay may have taken it); cleared, not sent")
            return _err(409, NOT_SUBMITTED, why="notTaken")
        done = {"ok": True, "imagesPasted": 0, "imagesAttached": 0, "filesPasted": 0, "confirmedByMod": True}
        return JSONResponse({**done, "resubmitted": True} if resubmitted else done)

    async def _mod_confirms(pid: int, captured: str, pasted: str, where: str) -> str | None:
        """The screen cannot be read as an input box. The mod's prompt text only when the box itself, asked through the pane's mod (modbox.py),
        holds exactly what was pasted (whitespace ignored, as a Retry's compare does: the screen wraps and indents, the box's
        own text does not) and the screen shows no numbered dialog, whose Enter would answer it. Every other case, the mod
        missing, old, silent or saying something else included, is None: the caller then refuses as it always did. The text
        is never logged."""
        if T.dialog(captured)[0] or T.window_card(captured):
            return None
        got = await MB.draft(settings, pid)
        if got is None:
            return None
        if not T.retry_matches(got, pasted):
            log.info("send: the input box was not readable on the screen (%s) and the mod's prompt text is not the message; refused", where)
            return None
        log.info("send: the input box was not readable on the screen (%s); the mod's prompt text is the message, Enter pressed", where)
        return got

    async def _answer_dialog(pane: str, captured: str, text: str, paths: list[Path],
                             answered_before: str | None) -> tuple[Response, str | None]:
        """No input box: if a numbered dialog is open, a lone option number picks it (one keypress, which Claude
        Code's selection dialogs act on at once, no Enter) and "esc" cancels it. In a window with no numbered options
        (T.window_card) "esc" closes it. Anything else is refused."""
        window = T.window_card(captured)
        if window:
            return await _close_window(pane, window, text, paths, answered_before)
        options, dialog_text = T.dialog(captured)
        if not options:
            # nothing was typed. noInputBox lets the page tell a pane that is not ready yet (a session just woken, still loading its conversation)
            # from every other refusal, and ask again for a few seconds before it gives up
            return JSONResponse({"ok": False, "error": "no input box in the pane (a window may be open; the Terminal tab shows it); nothing sent",
                                 "noInputBox": True, "why": "noInput"}, status_code=409), None
        if answered_before == dialog_text:
            return _duplicate(), None
        answer = text.strip()
        offer = f"answer with one of {', '.join(options)}, or esc; nothing sent"
        if paths or not (answer in options or answer.lower() == "esc"):
            if answer.isdigit() and not paths:
                error = f"a dialog is open in the pane and {answer} is not one of its options: {offer}"
                return _err(409, error, why="dialog"), None
            return _err(409, f"a dialog is open in the pane: {offer}", why="dialog"), None
        key = "Escape" if answer.lower() == "esc" else answer
        await T.send_key(settings, pane, key)
        return JSONResponse({"ok": True, "dialogAnswer": key, "imagesPasted": 0, "imagesAttached": 0}), dialog_text

    async def _close_window(pane: str, window: dict, text: str, paths: list[Path],
                            answered_before: str | None) -> tuple[Response, str | None]:
        if answered_before == window["text"]:
            return _duplicate(), None
        title = window["title"]
        named = f" ({title})" if title else ""
        if paths or text.strip().lower() != "esc":
            error = f"a window is open in the pane{named}; close it first (esc); nothing sent"
            return _err(409, error, why="window", window=title), None
        left = await T.close_window(settings, pane, window)
        if left == "stays":
            error = f"Esc was pressed and the window{named} is still open"
            return _err(409, error, why="windowStays", code="windowStays"), None
        done = {"ok": True, "dialogAnswer": "Escape", "imagesPasted": 0, "imagesAttached": 0}
        if left == "other":
            done["otherWindow"] = True
        return JSONResponse(done), window["text"]

    async def _enter_and_watch(pane: str, sent: str) -> Response | None:
        """One Enter for a message the screen shows in the box (the paste path), then the screen is read again: a box that no longer holds
        `sent` means it went in (as the mod path does for the mod's own reading). The same text still in the box for MOD_ENTER_WAIT seconds
        means the Enter did not submit it (an overlay took it, or the CLI read a line continuation): the box is cleared and the message
        is reported not sent, as `_enter_by_mod` does, never submitted a second time. None when it went in, or when the screen shows no
        box to read (that case was never judged here). The text is never logged."""
        await T.send_enter(settings, pane)
        deadline = time.monotonic() + MOD_ENTER_WAIT
        while True:
            await asyncio.sleep(MOD_ENTER_POLL)
            cap = await T.capture(settings, pane)
            state, box = T.input_box(cap)
            held = state == "text" and T.retry_matches(box, sent, *T.box_hidden(cap))
            if not held or time.monotonic() >= deadline:
                break
        if not held:
            return None
        ok, why = await T.clear_box(settings, pane)
        log.info("send: the Enter did not submit the box's text (%s); %s, not sent", "an overlay or a line continuation may have taken it",
                 "cleared" if ok else f"could not clear it: {why}")
        return _err(409, NOT_SUBMITTED, why="notTaken")

    async def _paste_and_submit(pid: int, pane: str, state: str, text: str, paths: list[Path],
                                retry_box: str | None = None,
                                retry_hidden: tuple[bool, bool] = (False, False), box_text: str = "") -> Response:
        if state == "text":
            # a Retry of a message whose paste landed but whose Enter did not (or whose box read "missing" while it
            # scrolled): the box holds that message (all of it, or the part its rules say is hidden), so press Enter.
            # Anything else in the box is never submitted.
            if retry_box is not None and not paths and T.retry_matches(retry_box, text, *retry_hidden):
                if not retry_hidden[1] and retry_box.rstrip().endswith("\\"):
                    await T.paste(settings, pane, " ")      # the box ends in the backslash itself: a space ends the continuation first
                held = await _enter_and_watch(pane, text)
                if held is not None:
                    return held
                return JSONResponse({"ok": True, "imagesPasted": 0, "imagesAttached": 0, "filesPasted": 0,
                                     "resubmitted": True})
            return _box_refused(box_text, retry_hidden)
        attached = 0
        # the pane turns a pasted image path into an attachment chip, which is what is counted; any other file's path
        # stays text (stored images are flat in uploads/, other files one folder down)
        images = sum(1 for p in paths if p.parent == settings.uploads_dir)
        if paths:
            before = T.count_chips(await T.capture(settings, pane))
            await T.paste(settings, pane, " ".join(str(p) for p in paths))
            for _ in range(20 if images else 0):
                await asyncio.sleep(0.15)
                attached = T.count_chips(await T.capture(settings, pane)) - before
                if attached >= images:
                    break
        if text.strip():
            await T.paste(settings, pane, (" " if paths else "") + text)
        await asyncio.sleep(PASTE_DRAW_WAIT)
        captured = await T.capture(settings, pane)
        state, _ = T.input_box(captured)
        by_mod = False
        if state == "missing":
            # the screen cannot be read as a box: Enter only when the box's own text, from the pane's mod, is what was pasted
            pasted = " ".join(str(p) for p in paths) + (" " if paths and text.strip() else "") + (text if text.strip() else "")
            if await _mod_confirms(pid, captured, pasted, "paste") is None:
                return _err(409, NOT_SUBMITTED, why="notTaken")
            by_mod = True
        if not by_mod:
            held = await _enter_and_watch(pane, " ".join(str(p) for p in paths) + (" " if paths and text.strip() else "") + (text if text.strip() else ""))
            if held is not None:
                return held
        else:
            await T.send_enter(settings, pane)
        done = {"ok": True, "imagesPasted": images, "imagesAttached": max(attached, 0), "filesPasted": len(paths) - images}
        return JSONResponse({**done, "confirmedByMod": True} if by_mod else done)

    return _duplicate, _log_cleared, _send_locked, _answer_dialog, NOT_SUBMITTED
