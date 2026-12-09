"""The move-list handoff: a reply held for a day files one board item for the owner's move list.

The chat strip marks an answer-ready row `due_handoff` once its reply has been held HANDOFF_AFTER (stripproject.py). Marking is all the strip does. This
module acts on it from the server's own loop, so the item is filed even when no page is open.

`tick(rows, ...)` takes the strip's rows (stripsource.rows) and, for each row that is `due_handoff` and has not been filed, files ONE item through the
`post` function it is given, keyed by the held reply's uuid (the row's `answer`). What was filed is kept in a small file (FILE_NAME, in sala's state
folder; atomic write), so a second tick, or a restart, never files the same reply twice. A failed post is not recorded: the row is tried again on a
later tick, at most once per RETRY_S, and the failure is logged. A row that is not due, or whose reply was drawn (the row is gone from the strip then),
files nothing. A filed row is never refiled, and sala does not close the item (its board client cannot update one): once the reply is drawn the item
is simply left for its owner.

The post is the board client's question post (`client.py post question`, the call contrib/question-board.py makes for a parked question). Its request id
is `handoff-<reply uuid>`, so the board itself also answers a repeat with the same item.

`handoff_loop(...)` is the loop the app's lifespan starts: one tick a minute for the chat session's rows. Never raises.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable

from starlette.concurrency import run_in_threadpool

log = logging.getLogger("sala_web.handoff")

FILE_NAME = "move-list-handoff.json"
FORMAT_VERSION = 1
TICK_S = 60.0
RETRY_S = 600.0          # one attempt per row in this time
MAX_FAILS = 6            # failed attempts for one row in this process, then it is not tried again (memory only: a restart starts over)
SUBJECT_MAX = 80
SENDER = "sala-web"
POST_TIMEOUT = 30

Post = Callable[[str, str, str], str]      # (subject, text, request id) -> the item's id; raises on a refusal or when the board is not reached


def request_id(uuid: str) -> str:
    return f"handoff-{uuid}"[:120]


def load(path: Path) -> dict:
    """{reply uuid: item id} of what was filed; {} when there is no file or it is not readable."""
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        filed = d.get("filed") if isinstance(d, dict) else None
        return {str(k): str(v) for k, v in filed.items()} if isinstance(filed, dict) else {}
    except (OSError, ValueError):
        return {}


def save(path: Path, filed: dict) -> bool:
    """Atomic: written aside, synced, renamed. False when it could not be written (then the filing is not counted as recorded)."""
    tmp = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".move-list-handoff-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": FORMAT_VERSION, "filed": filed}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        tmp = None
        return True
    except OSError:
        return False
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def one_line(s: str) -> str:
    return " ".join(str(s or "").split())


def trim(s: str, n: int) -> str:
    s = one_line(s)
    return s if len(s) <= n else s[: max(n - 1, 0)].rstrip() + "…"


def words(row: dict, name: str, scope: str) -> tuple[str, str]:
    """(subject, text) of the item for a due row: plain words, the subject at most SUBJECT_MAX characters."""
    who = trim(name, 30) or "chat"
    subject = trim(f"{'[%s] ' % scope if scope else ''}A reply from {who} has waited a day unread", SUBJECT_MAX)
    lines = [f"A reply from {who} has waited a day in the chat, still unread."]
    lines.append("Pressing its line in the In-progress panel of the chat shows it.")     # no reply text: the item is mirrored to a public issue
    return subject, "\n".join(lines)


def tick(rows: list[dict] | None, now: float, state_path: Path, post: Post, tried: dict, name: str = "", scope: str = "", fails: dict | None = None) -> list[str]:
    """One pass over the strip's `rows`: files an item for each due row not yet filed. `tried`: {reply uuid: time of the last attempt}, the caller's own dict
    (kept in memory; a restart may try at once, and the request id makes that safe). `fails`: {reply uuid: failed attempts}, likewise; after MAX_FAILS the row is left alone. Returns the reply uuids filed in this pass. Never raises."""
    due = [r for r in rows or [] if isinstance(r, dict) and r.get("due_handoff") and r.get("answer")]
    if not due:
        return []
    filed = load(state_path)
    fails = {} if fails is None else fails
    out: list[str] = []
    for r in due:
        uuid = str(r["answer"])
        if uuid in filed or fails.get(uuid, 0) >= MAX_FAILS or now - tried.get(uuid, -RETRY_S) < RETRY_S:
            continue
        tried[uuid] = now
        subject, text = words(r, name, scope)
        try:
            item = one_line(post(subject, text, request_id(uuid))).split(" ")[0]
            if not item:
                raise RuntimeError("the board returned no item id")
        except Exception as e:
            fails[uuid] = fails.get(uuid, 0) + 1
            why = one_line(str(e))[:200] or type(e).__name__
            if fails[uuid] >= MAX_FAILS:
                log.warning("move-list handoff: reply %s not filed (%s); %d attempts failed, not trying again until a restart", uuid[:8], why, MAX_FAILS)
            else:
                log.warning("move-list handoff: reply %s not filed (%s); will retry", uuid[:8], why)
            continue
        filed[uuid] = item
        if save(state_path, filed):
            out.append(uuid)
            log.info("move-list handoff: reply %s filed as %s", uuid[:8], item)
        else:
            fails[uuid] = fails.get(uuid, 0) + 1
            filed.pop(uuid)      # not recorded: a later tick posts again (the same request id gives the same item)
            log.warning("move-list handoff: reply %s filed as %s but the record could not be written", uuid[:8], item)
    return out


def client_post(cmd: list[str], project: str, run: Callable = subprocess.run) -> Post:
    """The `post` of the board client: `<cmd> post question --project <project> ...` with the text on stdin. `cmd` is config._stackshot_get_cmd()'s prefix
    (`python3 <client.py>`); the item is the first word of the first stdout line."""

    def post(subject: str, text: str, rid: str) -> str:
        if not cmd:
            raise RuntimeError("no stackshot client on this machine")
        ask = ("Decide: Read the reply that has waited a day in the chat now? · Recommend: none, your call · "
               "Stakes: the reply stays unread in the chat · By: any time")
        args = [*cmd, "post", "question", "--project", project, "--subject", subject, "--request-id", rid, "--ask", ask, "--sender", SENDER,
                "--option", "Read it=Open the chat and press the line in the in-progress panel.",
                "--option", "Leave it=The reply stays where it is.", "--recommended", "Read it"]
        r = run(args, input=text, capture_output=True, text=True, timeout=POST_TIMEOUT)
        item = (r.stdout.split() or [""])[0]
        if r.returncode != 0 or not item:
            raise RuntimeError(f"client exit {r.returncode}: {one_line(r.stderr)[:160]}")
        return item

    return post


async def handoff_loop(st, settings, rows_of: Callable[[], list[dict] | None], setting: Callable[[str], str], name_of: Callable[[], str],
                       post_for: Callable[[str], Post]) -> None:
    """The lifespan's task. `rows_of`: the chat session's strip rows now (blocking). `setting(name)`: sala's setting reader. `post_for(project)`: the post.
    Without SALA_QUESTION_PROJECT (the project page the items go under) nothing is filed, and that is said once."""
    tried: dict = {}
    fails: dict = {}
    said_no_project = False
    path = settings.sala_state_dir / FILE_NAME
    while not st.shutting_down.is_set():
        try:
            project = setting("SALA_QUESTION_PROJECT").strip()
            if not project:
                if not said_no_project:
                    log.warning("move-list handoff: SALA_QUESTION_PROJECT is not set, so no item is filed")
                    said_no_project = True
            else:
                words_ = (setting("SALA_DEFAULT_SCOPE") or setting("SALA_SCOPES")).split()
                scope = "".join(c for c in (words_[0] if words_ else "") if c.isalnum() or c in "._-")

                def once() -> None:
                    rows = rows_of()
                    if rows:
                        tick(rows, time.time(), path, post_for(project), tried, name_of(), scope, fails)

                await run_in_threadpool(once)
        except Exception as e:
            log.warning("move-list handoff: %s", type(e).__name__)
        try:
            await asyncio.wait_for(st.handoff_stop.wait(), TICK_S)
        except asyncio.TimeoutError:
            pass
