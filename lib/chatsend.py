"""`sala chat send`: the chat session stores one message for the owner's chat (web/src/sala_web/chatstore.py `write_send`), the message on stdin.

Exit 0 stored (or already stored this turn), 1 refused or not written (nothing stored), 2 a call that is wrong. Run as `python3 -I -S lib/chatsend.py`."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
CHECK_TIMEOUT = 60

USAGE = """usage: sala chat send --kind answer|urgent|news [--to q:<id>,..|--no-promise] [--interim] [--soon] [--reason TEXT]
                      [--briefing] [--replaces N,..] [--same-topic N,..] [--other-topic N,..] [--tapped N] <<'MSG'
       the message, in the words the owner reads
       MSG

  Stores one message for the owner's chat. Only the chat session may send (SALA_CHAT_SESSION). The message is read from stdin.

  An http(s) address in inline backticks is refused unless the message also has it in clickable form: write it as [name](url). Text to paste elsewhere goes in a fenced block.

  --kind answer     the answer to what the owner asked
  --kind urgent     something that cannot wait; needs --reason
  --kind news       something he did not ask for
  --to q:<id>,..    every promise this answers, comma-separated (or --to again): each closes when the chat shows the message, with --interim too (the new promise
                    then holds what is still owed). Promises handed on this way are one row, and closing the newest closes the older ones with it
  --no-promise      this answer answers none of the open promises (--kind answer only, not with --to or --interim). While a promise is open, an answer that names
                    no open one and lacks this is refused, stores nothing and lists the open ones; a scheduled turn's answer and its summary are not asked
  --interim         an answer is still owed in this chat: the message promises one, such as a cause to find, a lookup or a text to write (--kind answer only). Opens a
                    promise row and prints its id for a later --to. Without it an answer says everything owed in the chat is in it, even when work goes on: work on a
                    board item is followed there and keeps no chat row open
  --soon            he has to decide within the hour
  --reason TEXT     why it is urgent (one line, 3 characters or more)
  --briefing        this is the scheduled message still owed, sent late (refused before, or on another turn): it shows at once, once (--kind news only). With none
                    owed it is stored as ordinary news
  --tapped N        this is the fresh writing of the draft N he tapped (the prompt the tap typed names N): it shows at once, keeps the draft's promise, and
                    the draft is never shown. Not with --interim

  While an answer, urgent or news message is unread, a send that leaves it unnamed is refused, stores nothing and lists it with its number N. In --same-topic and
  --other-topic name only the unread numbers that refusal lists; no list is carried between sends (a read one named there is dropped). Each listed one goes in one of:
  --replaces N,..     yours takes its place. First write into yours everything in it that still holds; an unread one then folds behind a link to yours.
                      Not with --interim. A message already read may be named too: it stays, marked as changed.
  --same-topic N,..   both stay valid, on one topic
  --other-topic N,..  both stay valid, on separate topics

  An answer or news sent after another answer waits on its "answer ready" row until he taps it; urgent and --soon show at once. So does any send
  while he is in the chat: a message or tap of his in the last 5 minutes and the chat page on screen. His next message withdraws what still waits; a promise row
  stays open. A send of a scheduled turn shows at once, whatever its kind.
  The chat shows what is sent this way; the turn's final reply never shows on it.
  The same words sent twice in one turn with the same --to ids, --interim and --soon are stored once; an urgent message is never
  dropped as a repeat of another kind. After a turn end, a blocked one too, the same words are stored again, except an --interim whose promise is still open.
  An id in --to that names no open promise stores the message and warns on stderr, unless the refusal above applies.

  Exit: 0 stored, 1 refused or not written (nothing is stored), 2 a wrong call."""


class Wrong(Exception):
    """A call that is wrong (exit 2)."""


class Refused(Exception):
    """A message that is not stored (exit 1)."""


class Listed(Exception):
    """A refusal whose text is complete as it is (exit 1)."""


DECLARE = ("--replaces", "--same-topic", "--other-topic")
FULL_MAX, PEEK = 2000, 300      # how much of an unread message the refusal shows: one on the new message's board item, any other
LABEL_MAX = 80      # how much of an open promise's words its refusal shows


def quoted(text: str, limit: int) -> str:
    """`text` cut to `limit` characters as indented lines, control characters out."""
    text = "".join(c for c in text if c == "\n" or c.isprintable())
    return "\n".join("  | " + line for line in (text[:limit] + (" [cut]" if len(text) > limit else "")).split("\n"))


def listed(e, zone, now_ms: int) -> str:
    """The refusal of chatstore.Unread: what to do, then each unread message (those on the new message's board item first and whole, then newest first), then
    up to 3 read ones on that item."""
    from datetime import datetime

    from sala_web import promiselink as PL
    today = datetime.fromtimestamp(now_ms / 1000, zone).date()

    def one(r: dict, word: str) -> str:
        at = datetime.fromtimestamp(r["ts"] / 1000, zone).astimezone(zone)
        day = "" if at.date() == today else f"{at:%b} {at.day} "
        item = PL.item_in(r["body"])
        head = "  ".join(x for x in (str(r["seq"]), f"{day}{at:%H:%M} {at.tzname()}", item or "no item", word) if x)
        return f"{head}\n{quoted(r['body'], FULL_MAX if e.item and item == e.item else PEEK)}"
    unread = sorted(e.unread, key=lambda r: (not (e.item and PL.item_in(r["body"]) == e.item), -r["seq"]))
    n = len(unread)
    out = [f"sala chat send: refused, nothing stored: {n} unread {'message is' if n == 1 else 'messages are'} not named. Name each in a flag and send again.",
           "Name only the unread numbers listed here in --same-topic and --other-topic; no list is carried to your next send.",
           "  --replaces N,..     yours takes its place. First write into yours everything in it that still holds.",
           "  --same-topic N,..   both stay valid, one topic.",
           "  --other-topic N,..  both stay valid, separate topics.", ""]
    for r in unread:
        out.append(one(r, ", ".join(w for w in ("new since your last try" if e.again else "", e.states.get(r["id"], "")) if w)))
    if e.related:
        out += ["", f"Already read, on {e.item} (name one in --replaces if yours changes it; naming is optional):"]
        out += [one(r, "read") for r in e.related]
    return "\n".join(out)


def unnamed(e) -> str:
    """The refusal of chatstore.Unnamed: that the text was not sent, what to do, then each open promise."""
    n = len(e.owed)
    out = [f"sala chat send: refused, your text was NOT sent and nothing is stored: this answer names no open promise, and {n} {'is' if n == 1 else 'are'} open.",
           "Send the same text again with every promise it answers in --to q:<id>,.., or with --no-promise if it answers none.", ""]
    for rec, answered in e.owed:
        words = " ".join("".join(c for c in (rec.get("asked") or {}).get("title") or rec.get("text") or "" if c.isprintable() or c.isspace()).split())
        out.append(f"  q:{rec['id']}  {words[:LABEL_MAX]}{'  (an answer to it is stored, not yet shown)' if answered else ''}")
    return "\n".join(out)


def parse(argv: list[str]) -> dict:
    opts = {"kind": "", "to": None, "interim": False, "no_promise": False, "soon": False, "briefing": False, "reason": "", "replaces": [],
            "same_topic": [], "other_topic": [], "tapped": None}
    args = list(argv)
    while args:
        a = args.pop(0)
        name, eq, value = a.partition("=")
        if a in ("--interim", "--soon", "--briefing", "--no-promise"):
            opts[a[2:].replace("-", "_")] = True
        elif name in ("--kind", "--to", "--reason"):
            if not eq:
                if not args:
                    raise Wrong(f"{name} needs a value")
                value = args.pop(0)
            if name == "--to":
                opts["to"] = (opts["to"] or []) + value.split(",")
            else:
                opts[name[2:]] = value
        elif name == "--tapped":
            if not eq:
                if not args:
                    raise Wrong(f"{name} needs a value")
                value = args.pop(0)
            if not (value.isascii() and value.isdigit()):
                raise Wrong(f"{name} takes one message number")
            opts["tapped"] = int(value)
        elif name in DECLARE:
            if not eq:
                if not args:
                    raise Wrong(f"{name} needs a value")
                value = args.pop(0)
            got = value.split(",")
            if not all(n.isascii() and n.isdigit() for n in got):
                raise Wrong(f"{name} takes message numbers, comma-separated")
            opts[name[2:].replace("-", "_")] += [int(n) for n in got]
        else:
            raise Wrong(f"unknown argument '{a}' (the message goes on stdin)")
    if opts["kind"] not in ("answer", "urgent", "news"):
        raise Wrong("--kind answer|urgent|news is required")
    if opts["briefing"] and opts["kind"] != "news":
        raise Wrong("--briefing goes with --kind news only")
    if opts["interim"] and opts["kind"] != "answer":
        raise Wrong("--interim goes with --kind answer only")
    if opts["no_promise"] and (opts["kind"] != "answer" or opts["interim"] or opts["to"] is not None):
        raise Wrong("--no-promise goes with --kind answer only, without --to and --interim")
    if opts["kind"] == "urgent" and len("".join(opts["reason"].split())) < 3:
        raise Wrong("--kind urgent needs --reason with at least 3 characters")
    if opts["to"] not in (None, [""]) and not all(t.startswith("q:") and len(t) > 2 for t in opts["to"]):
        raise Wrong("--to takes q:<id>, the id of a promise, several comma-separated")
    if opts["interim"] and opts["tapped"] is not None:
        raise Wrong("an 'on it' is no fresh writing: give --tapped to the answer itself")
    if opts["interim"] and opts["replaces"]:
        raise Wrong("an 'on it' replaces nothing: give --replaces to the answer itself")
    named = [n for f in DECLARE for n in set(opts[f[2:].replace("-", "_")])]
    if len(named) != len(set(named)):
        raise Wrong("a message number goes in one of --replaces, --same-topic and --other-topic")
    return opts


def caller(state: Path) -> str:
    """The chat session's name, when the calling session is it: the live registry row of the calling conversation, never the name the caller runs under."""
    sys.path.insert(0, str(HERE))
    import chatstore as hook      # lib/chatstore.py: the hooks' identity check
    from sala_web import config as CFG, sessionref
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID") or ""
    row = hook.registered(str(state), os.environ.get("SALA_REG_DIR", ""), sid) if sid else None
    chat = CFG.chat_session()
    if not chat:
        raise Refused("no chat session is configured (SALA_CHAT_SESSION)")
    if row is None or not sessionref.is_ref(SimpleNamespace(name=row["name"], agent_id=row["id"]), chat):
        raise Refused(f"only the chat session ({chat}) may send; this call is from {row['name'] if row else 'no session sala knows'}")
    return row["name"]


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
    from sala_web import chatstore as CS, config as CFG, promises as PM, readmarker as RM, tz
    state = Path(state_dir)
    name = caller(state)
    if not CS.enabled():
        raise Refused("the chat store is off (SALA_CHAT_STORE)")
    body = sys.stdin.buffer.read().decode("utf-8", "replace")
    to = list(dict.fromkeys(opts["to"] or []))
    ids = [t[2:] for t in to if t]
    command = CFG.sala_setting("SALA_CHAT_SEND_CHECK").strip()
    if command and body.strip():
        check(command, {"session": name, "body": body, **{k: v for k, v in opts.items() if k not in ("briefing", "no_promise")}, "to": ",".join(to)})
    try:
        zone = tz.zone()
    except Exception:      # noqa: BLE001 - as the hooks: no zone is the process's own
        zone = None
    try:
        rid, wrote = CS.write_send(state, name, body, send=opts["kind"], owner=CFG.owner_name(), interim=opts["interim"], soon=opts["soon"],
                                   reason=opts["reason"], to_id=",".join(ids), zone=zone, transcript=transcript(), replaces=opts["replaces"],
                                   same_topic=opts["same_topic"], other_topic=opts["other_topic"], read_ms=RM.marker(CFG.web_state_dir(), state, name),
                                   tapped=opts["tapped"], briefing=opts["briefing"], no_promise=opts["no_promise"])
    except CS.Unread as e:
        raise Listed(listed(e, zone, int(time.time() * 1000))) from e
    except CS.Unnamed as e:
        raise Listed(unnamed(e)) from e
    except CS.NoSuchSend as e:
        raise Wrong(str(e)) from e
    if opts["same_topic"] or opts["other_topic"]:
        if read := next((r.get("read_left_out") for r in CS.lines(state, name) if r["id"] == rid), 0):
            print(f"sala chat send: {read} already read: leave them out", file=sys.stderr)
    if opts["to"] is not None:
        kept = next((r.get("kept") or [] for r in CS.lines(state, name) if r["id"] == rid), [])
        for i in [i for i in ids if i not in kept] if ids else [""]:
            print(f"sala chat send: warning: --to '{'q:' + i if i else ''}' names no open promise of this session; the message is stored and closes no row for it", file=sys.stderr)
    if opts["briefing"] and not next((r.get("summary_of") for r in CS.lines(state, name) if r["id"] == rid), None):
        print("sala chat send: no scheduled message is owed: stored as ordinary news", file=sys.stderr)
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
    except Listed as e:
        print(e, file=sys.stderr)
        return 1
    except (Refused, ValueError) as e:
        print(f"sala chat send: refused, nothing stored: {e}", file=sys.stderr)
        return 1
    except Exception as e:      # noqa: BLE001 - whatever failed, the caller is told nothing was stored
        missing = f": {e.name}" if isinstance(e, ModuleNotFoundError) and e.name else ""
        print(f"sala chat send: failed, nothing stored: {type(e).__name__}{missing}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
