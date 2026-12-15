"""The chat store: what was said to the owner and by the owner, kept as its own record, apart from the session transcripts (stage 1: written, never read by the screen).

Today the web chat is a view of each session's transcript, and a reply is drawn only when the transcript says it was meant for the owner. A reply that missed the
mark is hidden and nobody can tell. The store is the other half of the design: writing a reply here is the delivery, and what the screen draws is presentation. In this
stage the store is only written, and `compare` lists which of its lines the existing screen path (chatthread.answer) does not draw. Nothing here changes the ledger, the
panel, a count or a notification.

THE FILE. One append-only file per session: <state>/chat-record/store/<session>.jsonl, one JSON line each, numbered per session. The number and the write share one
exclusive lock (<session>.lock beside it), so two writers never take the same number. A line holds:
  v, id ("r:<session>:<seq>"), seq, from ("user", the session's name, or "other" for a message that was delivered to it), to ("user", a session's name, or
  "sessions": a reply the session marked as for sessions only), kind ("text"; card, file, question, interrupt and command output are reserved for later stages),
  status ("ok" or "refused"), label ("pre-answer", "answer" or null: read off the reply when it is written), bg (the background tasks and crons running at the Stop:
  stored then, never recomputed), body, ts (epoch ms), day (the owner's day, YYYY-MM-DD, in the zone sala is set to), src ("hook-stop", "hook-prompt" or "web"). A web line with files also holds `uploads`: [{"path", "image"}], read only by the claim match (write_input); a reader that does not know it ignores it.
Two kinds of control line sit in the same file and take a number too: {"kind": "void", "ref": id} (the reply `ref` was refused after it was stored) and
{"kind": "claim", "ref": id} (the terminal's copy of a web message already stored as `ref`). `lines` folds them in: a voided line reads as status "refused", a claim is
dropped. A line is never rewritten.

WHO WRITES. The Stop hook (`write_reply`): the session's final reply, to the owner unless it opens with `[sessions only]`, which is the one mark that keeps a reply
off the owner's chat; a missing mark shows one more line and hides nothing. The UserPromptSubmit hook and the web input route (`write_input`): what the owner typed.
`[pre-answer]` is stored as such and `[answer]` as such; only a later stage closes a request, and only on `[answer]`. A hook cannot see another Stop hook's verdict
(they run side by side), so a refusal is learned the one way the payload shows it: the next Stop of that session arrives with stop_hook_active true, which means the last
reply was blocked and the session is writing again; that line is voided (`void_last`). The writer takes `status="refused"` when the caller knows.

NO RAISE. `safely` runs a writer and turns any error into a log line and None: a store failure never reaches a session's turn (hooks) or a request (web).

The module is stdlib only apart from chatrecord, chatturns and clientkind (also stdlib only), so lib/chatstore.py can run it under `python3 -I -S`."""

from __future__ import annotations

import fcntl
import json
import logging
import os
import re
import time
from pathlib import Path

from . import chatrecord as RC
from . import chatturns as CT
from . import clientkind as CK

log = logging.getLogger("sala.chatstore")

DIR_NAME = "store"
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
SESSIONS_ONLY = re.compile(r"\A\s*\[sessions only\]\s*", re.IGNORECASE)
JOIN_MS = 6 * 3600 * 1000      # a web message and the terminal's copy of it are the same one when they meet within this
# A prompt a hook sees that nobody typed: the first line says what delivered it. Kept as a list of starts, checked on the unstamped text. The last four are the
# harness's own: the timer prompt of an autonomous loop, a plugin's check note, and the summary a session starts with after its context was compacted.
DELIVERED = ("<!-- sala -->", "<task-notification", "Another Claude session sent a message", "<cross-session-message", "[stackshot", "[sala ", "[anchor]",
             "[scheduled-turn]", "<system-reminder>", "# Autonomous loop check", "[write-up check]", "The write-up-check plugin", "This session is being continued from a previous conversation")
# A message another session or a script sent arrives in an envelope: a first line "from: <sender>" and then a line that opens with a bracket tag. A typed line that
# only begins with "from:" has no such second line.
ENVELOPE = re.compile(r"from: \S[^\n]{0,199}\n\s*\[")


def enabled() -> bool:
    return os.environ.get("SALA_CHAT_STORE", "on").strip().lower() not in ("off", "0", "no", "false")


def _dir(root: Path) -> Path:
    return Path(root) / RC.DIR_NAME / DIR_NAME


def _check_session(session: str) -> str:
    if not isinstance(session, str) or not NAME_RE.fullmatch(session):
        raise ValueError(f"not a session name: {session!r}")
    return session


def _check_root(root: Path) -> None:
    """The refusal `chatledger.rows` makes: a root that is no folder, or the chat-record folder itself, would read as an empty store and hide the mistake."""
    if not Path(root).is_dir():
        raise ValueError(f"store root {str(root)!r} is not a directory; expected sala's state dir (it holds {RC.DIR_NAME}/)")
    if (Path(root) / DIR_NAME).is_dir() and not (Path(root) / RC.DIR_NAME).exists():
        raise ValueError(f"store root {str(root)!r} is the {RC.DIR_NAME} folder; expected sala's state dir, the folder that holds {RC.DIR_NAME}/")


def _parse(raw: bytes) -> dict | None:
    try:
        d = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def _last_seq(fd: int) -> int:
    """The highest number in the file, read from its end in chunks, so a file of any size costs the same."""
    size = os.fstat(fd).st_size
    end, carry = size, b""
    while end > 0:
        start = max(0, end - 65536)
        chunk = os.pread(fd, end - start, start) + carry
        parts = chunk.split(b"\n")
        carry = parts[0] if start > 0 else b""
        for raw in reversed(parts[1:] if start > 0 else parts):
            d = _parse(raw) if raw.strip() else None
            if d and isinstance(d.get("seq"), int):
                return d["seq"]
        end = start
    return 0


def append(root: Path, session: str, *, frm: str, to: str, body: str = "", kind: str = "text", status: str = "ok", label: str | None = None, bg: int = 0,
           src: str = "", ts_ms: int | None = None, zone=None, ref: str | None = None, uploads: list | None = None) -> str:
    """Add one line to `session`'s file and return its id. The number is the file's last plus one, taken under the lock the write happens under. Raises OSError when
    the file cannot be written and ValueError for a bad name, before anything is written."""
    session = _check_session(session)
    if status not in ("ok", "refused"):
        raise ValueError(f"bad status {status!r}")
    ts_ms = int(time.time() * 1000) if ts_ms is None else int(ts_ms)
    d = _dir(root)
    d.mkdir(parents=True, exist_ok=True)
    lock = os.open(d / f"{session}.lock", os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        fd = os.open(d / f"{session}.jsonl", os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            seq = _last_seq(fd) + 1
            line = {"v": 1, "id": f"r:{session}:{seq}", "seq": seq, "from": frm, "to": to, "kind": kind, "status": status, "label": label, "bg": int(bg),
                    "body": (body or "")[:CT.TEXT_MAX], "ts": ts_ms, "day": RC.day_of(ts_ms, zone), "src": src}
            if ref:
                line["ref"] = ref
            if uploads:
                line["uploads"] = [{"path": str(p), "image": bool(img)} for p, img in uploads]
            size = os.fstat(fd).st_size
            glue = b"\n" if size and os.pread(fd, 1, size - 1) != b"\n" else b""     # a cut-short last line ends first
            os.write(fd, glue + (json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
        finally:
            os.close(fd)
        return line["id"]
    finally:
        os.close(lock)


def safely(fn, *args, **kw):
    """Run a writer; any error is a log line and None. The one wrapper hooks and routes use."""
    try:
        return fn(*args, **kw)
    except Exception as e:      # noqa: BLE001 - the contract: a store failure never reaches the turn
        log.warning("chat store: write failed: %s", type(e).__name__)
        return None


# ── the writers ─────────────────────────────────────────────────────────────────────────────────────────────

def write_reply(root: Path, session: str, text: str, bg: int = 0, zone=None, ts_ms: int | None = None, status: str = "ok") -> str | None:
    """The session's final reply (a Stop). An empty reply writes nothing. Label and `bg` are stored as they are now."""
    if not isinstance(text, str) or not text.strip():
        return None
    to = "user"
    m = SESSIONS_ONLY.match(text)
    if m:
        to, text = "sessions", text[m.end():]
    label, body = CT.split_label(text)
    return append(root, session, frm=session, to=to, body=body.strip(), label=label, bg=bg, status=status, src="hook-stop", ts_ms=ts_ms, zone=zone)


def void_last(root: Path, session: str, zone=None) -> str | None:
    """A Stop that arrives with stop_hook_active true: the session's last stored reply was blocked. Appends a void line for it when it is still `ok`."""
    last = [r for r in lines(root, session) if r["from"] == session and r["kind"] == "text" and r["to"] != session and r.get("src") == "hook-stop"]
    if not last or last[-1]["status"] != "ok":
        return None
    return append(root, session, frm=session, to="user", kind="void", ref=last[-1]["id"], src="hook-stop", zone=zone)


def looks_delivered(text: str) -> bool:
    t = CK.unstamp(text).lstrip()
    return t.startswith(DELIVERED) or "<!-- sala -->" in t[:200] or ENVELOPE.match(t) is not None


def _norm(text: str) -> str:
    return " ".join(CK.unstamp(text or "").split())


CHIP = re.compile(r"\[Image #\d+\]\Z")
CHIP_OR_WORD = re.compile(r"\[Image #\d+\]|\S+")


def _carries(prompt: str, web: dict) -> bool:
    """The terminal's prompt is this web line: the same words, or (a message with uploads) one leading token per upload, in order, then the same words. The
    typed line is the paths, a space, the text (sendcore); the pane turns an image's path into an "[Image #N]" chip, so an image's token is its path or a chip, a
    file's its path. Never a bare suffix: a short message must not claim a longer prompt that happens to end with it. Unsure is no match (a duplicate line, never
    a lost message)."""
    body = _norm(web.get("body"))
    if not body:
        return False
    if prompt == body:
        return True
    ups = [u for u in web.get("uploads") or [] if isinstance(u, dict) and isinstance(u.get("path"), str)]
    toks = CHIP_OR_WORD.findall(prompt)      # a chip has a space in it and is one token
    if not ups or len(toks) <= len(ups):
        return False
    for t, u in zip(toks, ups):
        if t != u["path"] and not (u.get("image") and CHIP.match(t)):
            return False
    return _norm(" ".join(toks[len(ups):])) == body


def write_input(root: Path, session: str, text: str, src: str, zone=None, ts_ms: int | None = None,
                uploads: list | None = None) -> str | None:
    """What reached `session` as a prompt. `src` "web": typed in the web chat. `src` "hook-prompt": the UserPromptSubmit payload's prompt, which also fires for a
    message that was delivered (the payload carries no origin): a text that looks delivered is stored as from "other"; a typed one that a web line of the last
    hours already holds is that web message arriving, so only a claim goes in; any other is the terminal's own input. `uploads`: (path, is_image) of a web
    message's files, kept on its line so the terminal's copy, which opens with them, can be told from a different prompt that ends in the same words."""
    if not isinstance(text, str) or not text.strip():
        return None
    ts_ms = int(time.time() * 1000) if ts_ms is None else int(ts_ms)
    if src == "web":
        return append(root, session, frm="user", to=session, body=CK.unstamp(text).strip(), src="web", ts_ms=ts_ms, zone=zone, uploads=uploads)
    if looks_delivered(text):
        return append(root, session, frm="other", to=session, body=CK.unstamp(text).strip(), src=src, ts_ms=ts_ms, zone=zone)
    claimed = {r["ref"] for r in _raw(root, session) if r.get("kind") == "claim"}
    want = _norm(text)
    for r in reversed(lines(root, session)):
        if r["src"] == "web" and r["from"] == "user" and r["id"] not in claimed and ts_ms - r["ts"] <= JOIN_MS and _carries(want, r):
            return append(root, session, frm="user", to=session, kind="claim", ref=r["id"], src=src, ts_ms=ts_ms, zone=zone)
    return append(root, session, frm="user", to=session, body=CK.unstamp(text).strip(), src=src, ts_ms=ts_ms, zone=zone)


# ── the reader ──────────────────────────────────────────────────────────────────────────────────────────────

def _raw(root: Path, session: str) -> list[dict]:
    try:
        data = (_dir(root) / f"{_check_session(session)}.jsonl").read_bytes()
    except FileNotFoundError:
        return []
    return [d for raw in data.split(b"\n") if raw.strip() and (d := _parse(raw)) is not None and isinstance(d.get("id"), str)]


def lines(root: Path, session: str) -> list[dict]:
    """The lines of `session` in order, control lines folded in (see the module docstring). An absent file, a bad line: skipped, never raised."""
    raw = _raw(root, session)
    voided = {d.get("ref") for d in raw if d.get("kind") == "void"}
    out = []
    for d in raw:
        if d.get("kind") in ("void", "claim"):
            continue
        d = dict(d)
        d.setdefault("status", "ok")
        d.setdefault("src", "")
        d.setdefault("body", "")
        d.setdefault("from", "")
        d.setdefault("to", "")
        if d["id"] in voided:
            d["status"] = "refused"
        if d["from"] == "user" and d["src"] == "hook-prompt" and d.get("kind") == "text" and isinstance(d["body"], str) and looks_delivered(d["body"]):
            d["from"] = "other"      # stored as the owner's before the rules knew it; the file is append-only, so only what is read changes
        out.append(d)
    return out


def read(root: Path, session: str) -> list[dict]:
    """`lines`, for a caller outside this module: refuses a root that is not sala's state dir, as the ledger's `rows` does."""
    _check_root(root)
    return lines(root, session)


def drawn_by_screen(root: Path, session: str, *, sess, projects_dir: Path, owner: str, host: str = "") -> list[tuple[str, str]]:
    """What the existing screen path (chatthread.answer, the route behind GET /api/chat/thread) draws for `session`: (role, text) in order. Read only."""
    from . import chatthread as T      # imported here: the writers need none of the web app
    page = T.answer(name=session, sess=sess, projects_dir=Path(projects_dir), owner=owner, n=100000, before=None, around=None, after=None, host=host, cache={},
                    rest=False, state_dir=Path(root))
    return [(m["role"], "\n".join(b.get("text", "") for b in m["blocks"] if b.get("kind") != "image")) for m in page["messages"]]


def _same(drawn: str, stored: str) -> bool:
    a, b = _norm(drawn), _norm(stored)
    return bool(a) and bool(b) and (a == b or a in b or b in a)


def compare(root: Path, session: str, *, sess, projects_dir: Path, owner: str, host: str = "") -> list[dict]:
    """Per store line: {"id", "from", "to", "status", "label", "drawn", "flag", "why"}. `drawn`: the screen path draws it (each drawn message answers one line, in
    order). `flag`: a line the screen should show and does not: a reply or the owner's input with status ok that is not drawn. Never flagged: a refused line
    (never drawn, never filled in), a sessions-only reply, a delivered message (the screen leaves those out by design)."""
    _check_root(root)
    screen = drawn_by_screen(root, session, sess=sess, projects_dir=projects_dir, owner=owner, host=host)
    used = [False] * len(screen)
    mark = CT._mark_re(owner)
    out = []
    for r in lines(root, session):
        role = "user" if r["from"] == "user" else "assistant"
        text = r["body"]
        if role == "assistant":
            text = CT.shown_text(text, mark) or re.sub(r"\A\s*\[for [^\]\n]*\]\s*", "", text)
        hit = next((i for i, (ro, tx) in enumerate(screen) if not used[i] and ro == role and _same(tx, text)), None) if r["kind"] == "text" else None
        if hit is not None:
            used[hit] = True
        should = r["status"] == "ok" and r["kind"] == "text" and r["from"] != "other" and r["to"] != "sessions"
        why = "drawn" if hit is not None else "refused: never drawn" if r["status"] != "ok" else "delivered message: not drawn by design" if r["from"] == "other" \
            else "sessions only" if r["to"] == "sessions" else "not drawn by the screen path"
        out.append({"id": r["id"], "from": r["from"], "to": r["to"], "status": r["status"], "label": r.get("label"), "drawn": hit is not None,
                    "flag": should and hit is None, "why": why})
    return out


# ── command line: python -m sala_web.chatstore tail|compare --root STATE_DIR --session NAME ────────────────────

def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys
    p = argparse.ArgumentParser(prog="python -m sala_web.chatstore", description="Read the chat store (read only).")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("tail", "compare"):
        s = sub.add_parser(name)
        s.add_argument("--root", required=True, help="sala's state dir")
        s.add_argument("--session", required=True)
        if name == "compare":
            s.add_argument("--projects-dir", required=True, help="the folder of the session transcripts (~/.claude/projects)")
            s.add_argument("--cwd", required=True, help="the session's working directory")
            s.add_argument("--session-id", required=True, help="the session's id (its transcript's name)")
            s.add_argument("--owner", required=True)
    a = p.parse_args(argv)
    try:
        if a.cmd == "tail":
            for r in read(Path(a.root), a.session):
                print(json.dumps(r, ensure_ascii=False))
            return 0
        from .sessions import Session      # the real record, so the strip's facts (which read its process and sleep marker) work as they do in the web app
        sess = Session(pid=0, session_id=a.session_id, name=a.session, cwd=a.cwd, status="idle", tmux="")
        rows = compare(Path(a.root), a.session, sess=sess, projects_dir=Path(a.projects_dir), owner=a.owner)
    except (ValueError, OSError) as e:
        print(f"chatstore: {e}", file=sys.stderr)
        return 2
    for r in rows:
        print(f"{r['id']}\t{r['from']}->{r['to']}\t{r['status']}\t{'drawn' if r['drawn'] else 'NOT DRAWN'}\t{'FLAG' if r['flag'] else '-'}\t{r['why']}")
    return 1 if any(r["flag"] for r in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
