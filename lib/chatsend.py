"""`sala chat send`: the chat session stores one message for the owner's chat (web/src/sala_web/chatstore.py `write_send`), the message on stdin.

Exit 0 stored (or already stored this turn), 1 refused or not written (nothing stored), 2 a call that is wrong. Run as `python3 -I -S lib/chatsend.py`."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
CHECK_TIMEOUT = 60

USAGE = """usage: sala chat send --kind answer|urgent|news [--to q:<id>] [--interim] [--soon] [--reason TEXT] <<'MSG'
       the message, in the words the owner reads
       MSG

  Stores one message for the owner's chat. Only the chat session may send (SALA_CHAT_SESSION). The message is read from stdin.

  --kind answer     the answer to what the owner asked
  --kind urgent     something that cannot wait; needs --reason
  --kind news       something he did not ask for
  --to q:<id>       the promise this answers: its row closes when the chat shows the message, with --interim too (the new row then holds what is still owed)
  --interim         an answer is still owed in this chat: the message promises one, such as a cause to find, a lookup or a text to write (--kind answer only). Opens a
                    promise row and prints its id for a later --to. Without it an answer says everything owed in the chat is in it, even when work goes on: work on a
                    board item is followed there and keeps no chat row open
  --soon            he has to decide within the hour
  --reason TEXT     why it is urgent (one line, 3 characters or more)

  An answer or news sent after another answer waits on its "answer ready" row until he taps it; urgent and --soon show at once. His next message withdraws what
  still waits; a promise row stays open. A send of a scheduled turn shows at once, whatever its kind.
  After a non-interim answer or an urgent message, or when it repeats a sent message word for word, the turn's final reply stays off the chat.
  The same words sent twice in one turn with the same --to, --interim and --soon are stored once; an urgent message is never
  dropped as a repeat of another kind. After a turn end, a blocked one too, the same words are stored again, except an --interim whose promise is still open.
  A --to that names no open promise still stores the message and warns on stderr.

  Exit: 0 stored, 1 refused or not written (nothing is stored), 2 a wrong call."""


class Wrong(Exception):
    """A call that is wrong (exit 2)."""


class Refused(Exception):
    """A message that is not stored (exit 1)."""


def parse(argv: list[str]) -> dict:
    opts = {"kind": "", "to": None, "interim": False, "soon": False, "reason": ""}
    args = list(argv)
    while args:
        a = args.pop(0)
        name, eq, value = a.partition("=")
        if a in ("--interim", "--soon"):
            opts[a[2:]] = True
        elif name in ("--kind", "--to", "--reason"):
            if not eq:
                if not args:
                    raise Wrong(f"{name} needs a value")
                value = args.pop(0)
            opts[name[2:]] = value
        else:
            raise Wrong(f"unknown argument '{a}' (the message goes on stdin)")
    if opts["kind"] not in ("answer", "urgent", "news"):
        raise Wrong("--kind answer|urgent|news is required")
    if opts["interim"] and opts["kind"] != "answer":
        raise Wrong("--interim goes with --kind answer only")
    if opts["kind"] == "urgent" and len("".join(opts["reason"].split())) < 3:
        raise Wrong("--kind urgent needs --reason with at least 3 characters")
    if opts["to"] and (not opts["to"].startswith("q:") or len(opts["to"]) < 3):
        raise Wrong("--to takes q:<id>, the id of a promise")
    return opts


def caller(state: Path) -> str:
    """The chat session's name, when the calling session is it."""
    sys.path.insert(0, str(HERE))
    import chatstore as hook      # lib/chatstore.py: the hooks' reading of the live-session registry
    from sala_web import chatstore as CS, config as CFG, sessionref
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID") or ""
    name = hook._name(os.environ.get("SALA_REG_DIR", ""), sid) if sid else ""
    chat = CFG.chat_session()
    if not chat:
        raise Refused("no chat session is configured (SALA_CHAT_SESSION)")
    row = CS._writer_row(state, name) if name else None
    if not name or not sessionref.is_ref(SimpleNamespace(name=name, agent_id=(row or {}).get("id")), chat):
        raise Refused(f"only the chat session ({chat}) may send; this call is from {name or 'no session sala knows'}")
    return name


def check(command: str, message: dict) -> None:
    """The pre-store check (SALA_CHAT_SEND_CHECK). A check that cannot run refuses the message."""
    try:
        done = subprocess.run(shlex.split(command), input=json.dumps(message, ensure_ascii=False).encode("utf-8"), capture_output=True, timeout=CHECK_TIMEOUT)
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        raise Refused(f"the send check did not run: {type(e).__name__}") from e
    if done.returncode:
        said = (done.stderr + done.stdout).decode("utf-8", "replace").strip()
        raise Refused(f"the send check refused it (exit {done.returncode}){': ' + said if said else ''}")


def transcript() -> Path | None:
    """The calling session's transcript, None when there is none to find."""
    from sala_web import transcript as TR
    projects = os.environ.get("SALA_PROJECTS") or os.path.join(os.path.expanduser("~"), ".claude", "projects")
    try:
        return TR.transcript_path(Path(projects), os.getcwd(), os.environ.get("CLAUDE_CODE_SESSION_ID") or "")
    except OSError:
        return None


def send(opts: dict) -> str:
    state_dir = os.environ.get("SALA_STATE_DIR") or ""
    if not state_dir:
        raise Refused("SALA_STATE_DIR is not set")
    sys.path.insert(0, str(HERE.parent / "web" / "src"))
    from sala_web import chatstore as CS, config as CFG, promises as PM, tz
    state = Path(state_dir)
    name = caller(state)
    if not CS.enabled():
        raise Refused("the chat store is off (SALA_CHAT_STORE)")
    body = sys.stdin.buffer.read().decode("utf-8", "replace")
    command = CFG.sala_setting("SALA_CHAT_SEND_CHECK").strip()
    if command and body.strip():
        check(command, {"session": name, "body": body, **opts, "to": opts["to"] or ""})
    try:
        zone = tz.zone()
    except Exception:      # noqa: BLE001 - as the hooks: no zone is the process's own
        zone = None
    rid, wrote = CS.write_send(state, name, body, send=opts["kind"], owner=CFG.owner_name(), interim=opts["interim"], soon=opts["soon"],
                               reason=opts["reason"], to_id=(opts["to"] or "")[2:], zone=zone, transcript=transcript())
    if opts["to"] is not None and not any(r["id"] == rid and r.get("kept") for r in CS.lines(state, name)):
        print(f"sala chat send: warning: --to '{opts['to']}' names no open promise of this session; the message is stored and closes no row", file=sys.stderr)
    promise = f"\npromise open: answer it with --to q:{rid}" if opts["interim"] and any(r["id"] == rid for _, r in PM.open_of(state, name)) else ""
    if not wrote:
        return f"already sent this turn as {rid}; stored once{promise}"
    return f"sent {rid}{promise}"


def main(argv: list[str]) -> int:
    if any(a in ("-h", "--help") for a in argv):
        print(USAGE)
        return 0
    try:
        opts = parse(argv)
        if sys.stdin.isatty():
            raise Wrong("the message goes on stdin")
        print(send(opts))
    except Wrong as e:
        print(f"sala chat send: {e}\n{USAGE}", file=sys.stderr)
        return 2
    except (Refused, ValueError) as e:
        print(f"sala chat send: refused, nothing stored: {e}", file=sys.stderr)
        return 1
    except Exception as e:      # noqa: BLE001 - whatever failed, the caller is told nothing was stored
        print(f"sala chat send: failed, nothing stored: {type(e).__name__}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
