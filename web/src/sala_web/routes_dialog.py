"""The dialog routes, moved out of app.py's create_app: GET and POST /api/s/{pid:int}/dialog.

`routes(st, settings, session, own_pane)` takes the shared state as `st`. `session` (`_session`) and `own_pane` (`_own_pane`) are helpers of create_app
that stay there, because other route groups use them too. The handlers moved word for word; the route order in create_app is unchanged (app.py
splats this list where the two Route lines were).
"""

from __future__ import annotations

import asyncio

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import sessionref as SR
from . import sessions as S
from . import slashesc
from . import tmuxio as T
from .apphelpers import _cross_origin, _err, logged
from .config import SESSION_NAME_RE, chat_session
from .peer_guard import is_peer, typed_refused

# characters of a typed answer: a longer paste may be drawn as a placeholder, which can not be read back
ANSWER_MAX = 500


def answer_refused(words: str) -> str | None:
    """Why `words` may not be typed into a question's "Type something" row, or None. They must be harmless at the prompt
    box too, where they stay unsubmitted should the question close as they are pasted: one line, no command mark, no
    number alone. Never quotes the words."""
    if len(words) > ANSWER_MAX:
        return "the text is too long"
    if "\n" in words or "\t" in words:
        return "the answer must be one line"
    if any(c in words for c in T.BOX_SIDES):   # cut off as a box's side where a line ends or wraps: never submitted
        return "the text holds a | or a box's side line"
    if words.rstrip(".") == T.FREE_TEXT_LABEL:
        return "the text reads as the empty row"
    return typed_refused(words)


async def type_answer(settings, pane: str, got: dict, words: str, picks: set[int], vm: bool) -> Response:
    """Type `words` into the "Type something" row of the question of card `got` and submit it. Every Down, the paste
    and Enter each follow a fresh read of the screen that shows that same question (T.question_focus): Down until the
    focus is on the row (a Down chooses nothing), the paste, then Enter only once the row reads as the words. A
    multi-select question has its marks set to `picks` first, as picks do, and goes on through Submit (or Next)."""
    free, multi, sent = got["free"], got["kind"] == "multi", []
    empty = next((o["label"] for o in got["options"] if o["n"] == free), T.FREE_TEXT_LABEL)

    async def look(row: str, marks: set[int]) -> int | str | None:
        await asyncio.sleep(T.SETTLE_S)
        return T.question_focus(await T.capture(settings, pane), got, row, marks, vm)

    async def down_to(target: int | str, row: str, marks: set[int]) -> bool:
        for _ in range(free + 4):
            at = await look(row, marks)
            if at is None:
                return False
            if at == target:
                return True
            await T.send_key(settings, pane, "Down")
            sent.append("Down")
        return False

    if multi:
        for o in got["options"]:
            if (o["n"] in picks) != o["checked"]:
                await T.send_key(settings, pane, str(o["n"]))
                sent.append(str(o["n"]))
    if not await down_to(free, empty, picks):
        return _err(409, "the row to type into could not be reached; nothing typed", code="noTextRow", sent=sent)
    await T.paste(settings, pane, words)
    marks = picks | {free} if multi else picks
    for _ in range(4):
        at = await look(words, marks)
        if at is not None:
            break
    if at != free or (multi and not await down_to("submit", words, marks)):
        why = "the question does not show the typed words as asked; Enter not pressed"
        return _err(409, why, code="notSubmitted", sent=sent)
    await T.send_key(settings, pane, "Enter")
    return JSONResponse({"ok": True, "sent": [*sent, "text", "Enter"]})


def routes(st, settings, session, own_pane) -> list[Route]:
    async def get_dialog(request: Request) -> Response:
        """The question, dialog or window the session's pane shows, as a card the page draws with buttons: {"card":
        null} or {"card": {kind, text, title, options: [{n, label, description, checked}]}} (T.card; a "window" has no
        options and a "body"). Read from the screen at each request; nothing is sent to the pane."""
        s = session(request)
        if not s:
            # no registry row (a window shown before the CLI wrote it): `?name=` finds the pane by the session's tmux name. Read-only, so the pane
            # needs no process check; the shell drawer's session is never one
            name = request.query_params.get("name") or ""
            pane = None
            # tmux's `=` does not force an exact match (a prefix, `*`, `$id` and `name:window` all resolve), so the name is checked by shape
            # before tmux sees it, and the session tmux answers with must be the name asked for, letter for letter (the shell drawer's too)
            if SESSION_NAME_RE.fullmatch(name) and name != S.SHELL_SESSION:
                try:
                    out = await T.run_tmux(settings, "list-panes", "-t", "=" + name, "-F", "#{session_name}\t#{pane_id}")
                    for ln in out.splitlines():
                        got, _, pid_ = ln.strip().partition("\t")
                        if got == name and got != S.SHELL_SESSION and T.PANE_RE.match(pid_):
                            pane = pid_
                            break
                except (T.TmuxError, asyncio.TimeoutError):
                    pane = None
            if not pane:
                return _err(404, "no live session with that pid")
        else:
            pane = await own_pane(s)
        if not pane:
            return JSONResponse({"card": None}, headers={"Cache-Control": "no-store"})
        try:
            got = T.card(await T.capture(settings, pane), is_peer(request.scope))
        except T.TmuxError:
            got = None
        return JSONResponse({"card": got}, headers={"Cache-Control": "no-store"})

    async def post_dialog(request: Request) -> Response:
        """Answer the card: {"expect": the card's `text`, "key": "<option number>" or "esc"} for a choice, {"expect",
        "picks": [option numbers]} for a multi-select question, or {"expect", "text": words} (with "marks": [option
        numbers] on a multi-select one) for its "Type something" row (type_answer). The answer is for the question it
        was made on: when the pane shows another by now, 409 and nothing is sent.
        Text never travels with "key" or "picks": a machine of a release that does not know `text` then finds neither
        and refuses, rather than submit the marks without the words.
        A window with no numbered options takes "esc" alone: one Escape, then the screen is read until it is gone,
        else 409 windowStays; {"other": true} when another window or dialog shows after it.
        A choice is one keypress. A multi-select question gets the digit of each option whose mark differs from the one asked for, then the screen is
        read to see the marks are exactly the picks (else nothing more is sent), Down is pressed until the focus is on the row under the options, Submit or Next (read from the screen
        each time, at most one press per row and a few more), and Enter. The review Claude Code then draws is a numbered dialog, the next card."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "dialog takes application/json")
        s = session(request)
        if not s:
            return _err(404, "no live session with that pid", code="notLive")
        try:
            body = await request.json()
        except ValueError:
            return _err(400, "body must be JSON")
        body = body if isinstance(body, dict) else {}
        expect, key, picks, words = body.get("expect"), body.get("key"), body.get("picks"), body.get("text")
        if not isinstance(expect, str) or not expect:
            return _err(400, "expect must be the words of the question the answer is for")
        if key is not None and not isinstance(key, str):
            return _err(400, "key must be an option number or esc")
        if picks is not None and not (isinstance(picks, list) and all(isinstance(n, int) and not isinstance(n, bool) for n in picks)):
            return _err(400, "picks must be a list of option numbers")
        if words is not None and not isinstance(words, str):
            return _err(400, "text must be the words of the answer")
        marks = body.get("marks")
        if marks is not None and (words is None or not (isinstance(marks, list) and all(
                isinstance(n, int) and not isinstance(n, bool) for n in marks))):
            return _err(400, "marks must be a list of option numbers beside text")
        if sum(x is not None for x in (key, picks, words)) != 1:
            return _err(400, "give a key, picks or text")
        if words is not None:
            words = words.strip()
            if SR.may_be_chat(s, chat_session()):
                words = slashesc.escape(words)    # words wherever they land, as sendcore.py types a message
            if refused := answer_refused(words):
                return _err(400, f"nothing typed: {refused}", code="badText")
        pane = s.pane_id
        if not pane:
            return _err(409, "session has no tmux pane on record", code="noPane")
        vm = is_peer(request.scope)
        async with st.send_locks.setdefault(pane, asyncio.Lock()):
            try:
                if await own_pane(s) != pane:
                    return _err(409, f"pane {pane} does not belong to session {s.name}; nothing sent", code="paneMoved")
                got = T.card(await T.capture(settings, pane), vm)
                if got is None:
                    return _err(409, "no question is open in the pane; nothing sent", code="noQuestion")
                if got["text"] != expect:
                    return _err(409, "the question changed; nothing sent", changed=True)
                if got["kind"] == "window":
                    if key is None or key.strip().lower() != "esc":
                        return _err(409, "this window can only be closed; nothing sent", code="windowOnlyClose")
                    closing = await T.close_window(settings, pane, got)
                    if closing == "stays":
                        why = "Esc was pressed and the window is still open"
                        return _err(409, why, code="windowStays", sent=["Escape"])
                    other = {"other": True} if closing == "other" else {}
                    return JSONResponse({"ok": True, "sent": ["Escape"], **other})
                numbers = [str(o["n"]) for o in got["options"]]
                if words is not None:
                    if not got.get("free"):
                        return _err(409, "this question has no row to type into; nothing sent", code="noTextRow")
                    if got["kind"] != "multi" and marks is not None:
                        return _err(409, "this question takes one answer; nothing sent", code="oneAnswer")
                    if marks is None:
                        marks = [o["n"] for o in got["options"] if o["checked"]]
                    elif len(set(marks)) != len(marks) or any(str(n) not in numbers for n in marks):
                        return _err(409, f"marks must be among the options ({', '.join(numbers)}); nothing sent",
                                    code="picksNotOptions")
                    return await type_answer(settings, pane, got, words, set(marks), vm)
                if key is not None:
                    if got["kind"] != "choice" and key.strip().lower() != "esc":
                        return _err(409, "this question takes several answers; nothing sent", code="severalAnswers")
                    answer = "Escape" if key.strip().lower() == "esc" else key.strip()
                    if answer != "Escape" and answer not in numbers:
                        return _err(409, f"{key} is not one of the options ({', '.join(numbers)}); nothing sent",
                                    code="notAnOption")
                    await T.send_key(settings, pane, answer)
                    if answer == "Escape" or not got.get("preview"):
                        return JSONResponse({"ok": True, "sent": [answer]})
                    # a question with previews (never a permission dialog, T.preview_dialog): its number only moves the focus to the option,
                    # and Enter chooses it. Enter goes only to that same question, still drawn with its preview, with the focus read on
                    # the number: when the screen shows anything else by now, nothing more is sent.
                    await asyncio.sleep(T.SETTLE_S)
                    left = T.card(await T.capture(settings, pane), vm)
                    if left is None or not left.get("preview") or left["text"] != got["text"]:
                        return JSONResponse({"ok": True, "sent": [answer]})
                    if left["focus"] != int(answer):
                        return _err(409, f"the focus did not move to option {answer}; Enter not pressed",
                                    code="focusStuck", option=answer, sent=[answer])
                    await T.send_key(settings, pane, "Enter")
                    return JSONResponse({"ok": True, "sent": [answer, "Enter"]})
                if got["kind"] != "multi":
                    return _err(409, "this question takes one answer; nothing sent", code="oneAnswer")
                if len(set(picks)) != len(picks) or any(str(n) not in numbers for n in picks):
                    return _err(409, f"picks must be among the options ({', '.join(numbers)}); nothing sent",
                                code="picksNotOptions")
                sent: list[str] = []
                for o in got["options"]:
                    if (o["n"] in picks) != o["checked"]:
                        await T.send_key(settings, pane, str(o["n"]))
                        sent.append(str(o["n"]))
                multi = None
                button = got.get("button", "Submit")   # the row under the options: "Submit", or "Next" before the last question
                for _ in range(len(got["options"]) + 4):
                    await asyncio.sleep(T.SETTLE_S)
                    multi = T.multi_dialog(await T.capture(settings, pane))
                    if multi is None:
                        return _err(409, f"the question went away while the choices were set; {button} was not pressed",
                                    code="questionGone", sent=sent)
                    marks = {r["n"] for r in multi["rows"] if r["checked"]}
                    if marks != set(picks):
                        return _err(409, f"the choices could not be set as asked; {button} was not pressed",
                                    code="choicesNotSet", sent=sent)
                    if multi["focus"] == "submit":
                        break
                    await T.send_key(settings, pane, "Down")
                    sent.append("Down")
                else:
                    return _err(409, f"the {button} row could not be reached; {button} was not pressed",
                                code="rowUnreachable", sent=sent)
                await T.send_key(settings, pane, "Enter")
                sent.append("Enter")
            except T.TmuxError as e:
                return _err(502, f"tmux failed: {e}", code="tmux")
        return JSONResponse({"ok": True, "sent": sent})

    return [
        Route("/api/s/{pid:int}/dialog", get_dialog),
        Route("/api/s/{pid:int}/dialog", logged("dialog", post_dialog), methods=["POST"]),
    ]
