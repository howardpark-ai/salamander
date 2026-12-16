"""A tap on a decision card in the chat: `POST /api/v3/item/<key>/answer` (the owner's), behind the flag SALA_CHAT_TAP_ANSWER (default off).

The page sends `{"choice": <an option's label>, "ref": <the ask_ref the card was drawn from>}` or `{"text": <free words>, "ref": ...}`. This module
checks the shape, adds the item's id as the board names it, and forwards it to the board's `POST /client/answer` with the same client
authentication as a decision write: this machine's token (projpick.py `_request`, without sala's form pass, which is the New session form's
alone; another listed board is asked with its own token). The answer is the board's own; nothing is recorded here.

Answers, as (HTTP status, body), every body `{"ok": bool, "code": str}` and, when the board took the answer, `sent` (the board's own word for what it did):
  - 200 `{"ok": true, "code": "sent", "sent": "decision" | "comment" | ...}`
  - 409 `{"ok": false, "code": "stale"}`: the ask changed after the card was drawn (`closed` and `asksnothing` likewise): nothing was written
  - 400 `{"ok": false, "code": "bad"}`: the body or the key is not the right shape; nothing was asked of the board
  - 502 `{"ok": false, "code": "refused" | "gone" | "unreachable" | "failed"}`: the board did not take it; its own words, its address and the token
    are in no answer and no log line
"""

from __future__ import annotations

import json
import logging

from . import board as B
from . import itemref as IR
from . import projpick as PP
from .config import sala_setting

FLAG = "SALA_CHAT_TAP_ANSWER"
TIMEOUT = 10.0
CHOICE_MAX, TEXT_MAX, REF_MAX = 400, 4000, 400
STOPPED = ("stale", "closed", "asksnothing")   # the board's 409 words: the ask changed, the item closed, the item asks nothing now

log = logging.getLogger("sala_web.tapanswer")


def enabled() -> bool:
    return sala_setting(FLAG).strip().lower() in ("1", "on", "yes", "true")


def _reply(status: int, ok: bool, code: str, **more: str) -> tuple[int, dict]:
    return status, {"ok": ok, "code": code, **more}


def _text(body: dict, name: str, limit: int) -> str | None:
    v = body.get(name, "")
    v = "" if v is None else v
    return v.strip() if isinstance(v, str) and len(v) <= limit else None


def check(key: object, body: object) -> tuple[IR.Ref, dict] | None:
    """(the item's reference, the body to forward) or None when the key or the body is not the right shape."""
    ref = IR.parse(key)
    if ref is None or not isinstance(body, dict):
        return None
    choice, text, asked = _text(body, "choice", CHOICE_MAX), _text(body, "text", TEXT_MAX), _text(body, "ref", REF_MAX)
    if choice is None or text is None or not asked or bool(choice) == bool(text):   # the ask's reference, and exactly one of a label and words
        return None
    return ref, {"choice": choice, "text": text, "ref": asked}


def _call(route: IR.Route, token_path, url_path, body: dict) -> PP.Reply:
    sent = {"key": route.id, **body}
    if route.board is None:
        return PP._request(token_path, url_path, "POST", "answer", None, sent, TIMEOUT)
    try:
        token, base = B.board_target(route.board)
    except B.ConfigError as e:
        return PP.Reply(-1, {"error": str(e)})
    return PP._send(f"{base}/client/answer", "POST", token, json.dumps(sent, ensure_ascii=False).encode("utf-8"), TIMEOUT)


def answer(key: object, body: object, token_path, url_path) -> tuple[int, dict]:
    """Blocking (run it in a thread); never raises and never carries the board's words, address or token."""
    got = check(key, body)
    if got is None:
        return _reply(400, False, "bad")
    route = IR.boards().route(got[0])
    if route is None:
        return _reply(502, False, "gone")
    rep = _call(route, token_path, url_path, got[1])
    data = rep.data if isinstance(rep.data, dict) else {}
    sent = data.get("sent") if isinstance(data.get("sent"), str) else ""
    if rep.status == 200 and sent:
        log.info("tap answer: taken (%s)", sent[:20])
        return _reply(200, True, "sent", sent=sent[:20])
    if rep.status == 409 and sent in STOPPED:
        log.info("tap answer: not taken (%s)", sent)
        return _reply(409, False, sent)
    code = {403: "refused", 401: "refused", 404: "gone", 0: "unreachable", -1: "unreachable"}.get(rep.status, "failed")
    log.warning("tap answer: the board answered %s (%s)", rep.status, code)
    return _reply(502, False, code)
