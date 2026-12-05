#!/usr/bin/env python3
"""lib/motion.py — `sala motion`: the short topics a session has said it will look into and has not answered yet (docs/subcommands.md).

sala-web's chat session view (web/README.md, *The chat session in sala's own view*) shows the chat session's under "On it". A line is for the short wait between
"I will look into it" and the session's next answer of any kind (information, a proposal, an action's result, a request for a decision): the session adds it when it
says so, gives the answer in the chat and marks the line done in that same turn. When the answer needs more work after the immediate chat answer, the line waits and `ready` marks it: the work is done, and no answer is written ahead. The owner's tap on the row sends you a new turn, `[ready-tap] <time it became ready> ready · <the line>` then two English sentences (it queues while you work; the chat never draws it as a bubble), and you answer it then, about that line from live reads, not from memory, with every time relative to now, as a reply at the bottom of the chat. The final reply of the turn that marks the line ready stays out of the chat while the line is open (the server holds it, also in your own turn) and is never shown: make it a one-line stub. A long job or a whole board item is never hung on a line: the item carries it, and the
answer names the item. Nobody else writes the lines and no model filters them.

  add "<line>" [--item ID [--asked]]
                        put a line on the list (one line of text, at most 120 characters; adding a line already open there changes nothing, except
                        that --item sets or replaces the board item the line belongs to). --item: the item's shown id (a name, a hash and a number; a bare number counts as board#N); the chat
                        page links the line to that item the way it links a "my turn" line, a completed item included. When the board
                        says the item is already completed, add also prints "that item is already completed" (the line is added, exit 0); an item the
                        board does not know, or a board that cannot be read, adds nothing to the output. When the item is open and its mover is a lead session (a name ending in
                        -engineer) other than the chat session, add is REFUSED (exit 2, nothing added or changed, the item replaced on an already listed line
                        included): a build item's result reaches the owner from the board at completion, and an On it line on it would stay for days. --asked lets
                        it through, and is for the one case where the owner asked you for this answer in his last message and it comes within about an hour;
                        otherwise drop --item or the line and keep the job on the item. --asked with no --item, or with an item that is not a lead's, does nothing
                        A line with no --item that ends in "(session-name)", the peer the question went to, goes by itself when a turn that session's message
                        started has a reply shown in the chat at or after the line was added and the delivered log shows the owner's screen drew that reply (no log data for the line: the transcript alone decides) (sala-web takes it off on its next read of the chat, one `answered`
                        line in motion.log); `done` still works, and every other line (no such ending, an item, ready) stays until its session ends it
  done "<line>" | N [--link URL]
                        mark one done, by its exact text or its number in `list`. For any session but the chat session the line is taken off (no page
                        shows its lines). The chat session's line is not removed: it is kept, marked done with the time and its result link, in the
                        owner's "my turn" list until he confirms it or replies to it on the chat page (either removes it). --link: an https address,
                        an in-app path (/...) or one of the page's own anchors (LINK_FORMS), anything else is refused; on the board's own host (SALA_STACKSHOT_WEB) only an
                        item or canvas address (STACK_FORMS) is taken, and the page opens an item address in its item sheet; without it the page
                        links the first chat reply at or after the done time, which on a turn the owner did not start can be a reply he
                        never sees, so done without --link prints a warning on stderr (the line is still marked done, exit 0)
  drop "<line>" | N --why "<reason>"
                        take one line off outright, by its exact text or its number in `list`, open or done, in any session the chat session included (a done
                        line waiting in the owner's "my turn" list goes too). --why is required, 3 to 200 characters: it is printed in the result line and
                        stored nowhere. For a wrong line or a line whose answer goes to a board item; `done` is for a result given in the chat
  ready "<line>" | N    mark one open line ready: the work is done; no answer is written ahead; the owner's tap sends you a turn and you answer it then. The line
                        stays OPEN (it is not moved to the done list and still counts against the 8) and stores "ready": epoch seconds on the row; a second
                        ready on the same line keeps the first time. The tap sends `[ready-tap] <time it became ready> ready · <the line>` and two English sentences
                        as a new turn (queued while you work; the chat never draws it as a bubble) and the row leaves the list once you have read it: answer
                        about that line from live reads, not from memory, start by naming the line in a few words, with every time relative to now. Write only a one-line stub as the final reply of the turn that marks it ready: the chat page keeps that reply out
                        while the line is open (also in the session's own turn; done, drop and clear end the hold). Same selector, lock and refusals
                        as done (an unknown line is refused; a line already done is refused). For any session but the chat session no page shows the line, so ready
                        takes it off as done does
  clear                 empty the list. The chat session's done lines the owner has not acknowledged stay; another session's go too
  list [--json]         the lines on the list, numbered; a done line and a ready line are marked. For the chat session it then also prints any row the
                        strip derives on each read and never stores (see derived_rows), labeled "derived", with no number; --json adds it to the array as
                        {"derived": "asked"|"ready", ...} as sala-web gives it. The current sala-web derives none (a question asked in the chat makes no row, and
                        every reply shows in the chat); an older one sent "asked" and "ready" rows.
                        Read-only; sala-web unreachable, slow (3 s), not JSON or on another chat session: nothing extra, the exit code unchanged

  notify [--dry-run]    the item-closed notice, for every session with open lines that name an item (--for NAME: that session's only). Run by sala-watch's
                        tick (SALA_MOTION_NOTIFY=off turns that off); by hand it is the same pass. For each open line whose item the board says is completed,
                        the session gets ONE message, once per line and item, as a warning: the line is still open although its item is closed, so an answer
                        was probably missed; if it was already given, mark the line done now, else give it in the chat now, then mark it done. The line is never
                        removed or marked done by it; the notice is remembered on the line ("told": the item id the notice was for), so a repeat pass sends nothing, and a line given another item is told again. A line whose
                        item is open, that names none or that the board does not know sends nothing. The notice is always sent. The delivered log (chat-rendered.log, what the chat view drew) only words it for the chat session's lines: when the log speaks for the line and no message of that session was drawn since the line was added, the notice says the answer was not delivered; otherwise (a message drawn, no log, a line older than the log's oldest entry, a session other than the chat session) the text is as it was and claims nothing about delivery. A board that cannot be read (no client, no token, a
                        refusal, no answer) sends no item notice: it is one log line, never a guess that the item is completed. --dry-run: says what it would send, sends and writes nothing.
                        The same pass sends the stale-line reminder, to the owning session only (nothing goes to the owner): an open line that has been open
                        for SALA_MOTION_STALE_AFTER seconds (10800, three hours; off or 0 turns it off) gets ONE message with its number, text and hours open: if
                        the answer was given, mark the line done now, else answer now with what there is, then mark it done. It is remembered on the line
                        ("nudged": epoch seconds of the last reminder) and sent again only after SALA_MOTION_STALE_REPEAT seconds (43200, twelve hours) while the line
                        is still open. A READY line is open but is left out of both notices (it is not stale and its item closing is not a missed answer: the
                        answer is waiting on the page, not unwritten). An open line that names NO item is held to the hour the owner is promised instead: SALA_MOTION_STALE_AFTER_NOITEM seconds
                        (3600, one hour; off or 0 turns it off) and SALA_MOTION_STALE_REPEAT_NOITEM (7200, two hours); its message says to answer now and mark it done, or,
                        for a job that takes longer, to `salamander motion drop N --why "<reason>"` and keep the job on its board item. A line whose item notice is due gets only that notice in the pass, and the notice starts the reminder's repeat clock too (it sets "nudged").

  --for NAME            the session whose lines these are (default: the session this command runs in; outside a session it is required)

Storage: <state>/motion/<session>.json (state = SALA_STATE_DIR, else $XDG_STATE_HOME/salamander), folder mode 700, file mode 600, one small JSON
file per session: {"v": 1, "lines": [{"text": "...", "at": <epoch seconds, when the line was first added>, "done": <epoch seconds, when marked done,
or absent>, "link": "<result address, or absent>", "item": "<board item id, or absent>",
"told": "<the item id the item-closed notice was sent for, or absent>", "nudged": <epoch seconds of the last stale-line reminder, or absent>, "ready": <epoch seconds, when marked ready, on an open line only, or absent>}]}. The CLI is the writer, under an exclusive lock on <folder>/.lock; a file is written to a temporary
name, flushed and renamed, so a reader (sala-web, which only reads, except where it takes off an acknowledged line, under the same lock) never sees half of one.
At most 8 open lines, each at most 120 characters: a ninth open line and a longer one are refused with a sentence (nothing is cut or dropped silently).
A done line waiting for the owner does not count against the 8 (it stays listed until the owner acknowledges it); only a safety bound of MAX_STORED lines in all, done ones included, stops a list the owner never confirms.
The chat session is the one SALA_CHAT_SESSION names, read at each command the way sala-web reads it (chat_session below). Its done line stays until
the owner acknowledges it on the chat page, by its confirm or by a reply to it (sala-web takes the same lock and writes the same file): only `drop`
removes it (`clear` leaves it), and nothing expires it. A same-text `add` after a done line starts a new open line and leaves the done one.
No page shows another session's lines, so there `done` and `clear` take lines off, one marked done while that session was the chat session included.

The item-closed notice (`notify`) reads each item with stackshot's `client.py get item-record <id>` (this machine's token, as every other read of
the board here: nothing new to configure; an item of a board of the boards file (SALA_WEB_BOARDS, else $XDG_CONFIG_HOME/stackshot/boards.toml, read by
web/src/sala_web/itemref.py) is read on that board with its own address and token, put in the client's environment and in no log line, and the notice
names the item with its board, `name#7`; a board that does not answer is said once as not reached with the class of why (no answer, refused sign-in, no
token file) and the other boards' items are still read) and tells a session through the same inbox push the CI-run poller uses (lib/cipoll-tell.sh: exit 0 delivered, 2 not
live, 3 paused, 4 no inbox). A line is marked told (or nudged) only after the push was delivered, under the lock and only if it is still the same open line (with the same item for told); a
failed or refused push marks nothing and is tried again at the next pass. One pass at a time: a second one that starts while one runs does nothing.

Tests: SALA_MOTION_DIR (the folder), SALA_MOTION_NOW (the clock, epoch seconds), SALA_MOTION_STALE_AFTER, SALA_MOTION_STALE_REPEAT, SALA_MOTION_STALE_AFTER_NOITEM and SALA_MOTION_STALE_REPEAT_NOITEM (seconds, above), SALA_MOTION_SELF (the caller's own session name, which the shell
wrapper reads from sala's registry), SALA_MOTION_ITEM_CMD (the read of one item: a command, the item id appended; default `python3 <client.py> get item-record`),
SALA_MOTION_TELL_CMD (the push: a command, the session name appended, the text on stdin; default `bash lib/cipoll-tell.sh`),
SALA_WEB_SOCKET (sala-web's socket for the derived rows of `list`; default $XDG_RUNTIME_DIR/sala-web/sala-web.sock, the rule of lib/common.sh).
Exit: 0 done, 1 refused or failed, 2 usage (a refused add --item on a lead's open item is 2 too).
"""
import datetime
import fcntl
import json
import os
import re
import shlex
import socket
import subprocess
import sys
import time

MAX_LINES = 8          # open lines
MAX_STORED = 64        # all lines, done ones waiting for the owner included (a safety bound, not the room an open line has)
MAX_CHARS = 120
LINK_MAX = 500
ITEM_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9#._-]{0,79}")   # an item's shown id as the board shows it (a name, a hash and a number, or s and a number)
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
LINK_FORMS = "#s=SESSION, #lane=ID, #sessions, #schedules, #machines, #usage, #new, #search, #search?QUERY or #side=..."   # said by the refusal
# the board's own host (the host of the web address in SALA_STACKSHOT_WEB, read at run time): a link on it must be an item or a canvas, which the page opens in its item sheet (v3-strip.js); a made-up path is a "not found" on the board. No setting: no host is the board's
AUTH_RE = re.compile(r"https://([^/?#@\s]+)", re.I)
STACK_PATH_RE = re.compile(r"(?:/[A-Za-z0-9][A-Za-z0-9._-]*)?/(?:items|canvas)/[0-9]+/?")
STACK_FORMS = "/<board>/items/N, /<board>/canvas/N, /items/N or /canvas/N"   # said by the refusal
# an https address; a path on this site ("//host", and "/\host" which a browser reads the same way, are another site); or one of the page's own "#..." views,
# the forms static/address.js reads (any other anchor would open the app's root)
LINK_RE = re.compile(r"https://\S+|/(?![/\\])\S*|#(?:sessions|schedules|machines|usage|new|search(?:\?\S*)?|side=\S*|(?:s|lane)=[^&\s]+)")


WEB_TIMEOUT = 3          # seconds, the whole read of sala-web's /api/chat for the derived rows of `list`
WEB_MAX_BYTES = 4 << 20


def web_socket():
    """sala-web's socket: SALA_WEB_SOCKET, else $XDG_RUNTIME_DIR/sala-web/sala-web.sock (the rule of lib/common.sh back_lane_refresh_args)."""
    v = os.environ.get("SALA_WEB_SOCKET") or os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.geteuid(), "sala-web", "sala-web.sock")
    return os.path.join(os.path.expanduser("~"), v[2:]) if v.startswith("~/") else v


def printable(row):
    """True when the row can be written as UTF-8 whole: json.loads lets a lone surrogate through and print or the --json write would then raise."""
    try:
        json.dumps(row, ensure_ascii=False).encode("utf-8")
        return True
    except (UnicodeError, ValueError, TypeError):
        return False


BIDI = dict.fromkeys(list(range(0x202A, 0x202F)) + list(range(0x2066, 0x206A)) + [0x200E, 0x200F], None)   # direction controls: they can reorder what a terminal shows


def derived_rows(name):
    """The rows the chat strip works out on each read of the transcript and never stores, as sala-web's GET /api/chat gives them: [row, ...] with
    row["derived"] "asked" or "ready" (the current sala-web sends none; an older one does), for the chat session only. Read-only. Any trouble (no socket, 3 s, not JSON, another session) is [], never an error."""
    try:
        deadline = time.monotonic() + WEB_TIMEOUT
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.settimeout(WEB_TIMEOUT)
            s.connect(web_socket())
            s.sendall(b"GET /api/chat HTTP/1.0\r\nHost: localhost\r\nAccept: application/json\r\nConnection: close\r\n\r\n")
            buf = b""
            while len(buf) < WEB_MAX_BYTES:
                left = deadline - time.monotonic()
                if left <= 0:
                    return []
                s.settimeout(left)
                part = s.recv(65536)
                if not part:
                    break
                buf += part
            else:
                return []
        finally:
            s.close()
        head, sep, body = buf.partition(b"\r\n\r\n")
        if not sep or head.split(b"\r\n", 1)[0].split()[1:2] != [b"200"]:
            return []
        data = json.loads(body.decode("utf-8"))
        if not isinstance(data, dict) or data.get("session") != name:
            return []
        return [r for r in (data.get("motion") or []) if isinstance(r, dict) and r.get("derived") in ("asked", "ready") and isinstance(r.get("text"), str) and printable(r)]
    except Exception:   # a read that is only for show never fails the command
        return []


def die(msg, code=1):
    print("motion: " + msg, file=sys.stderr)
    sys.exit(code)


def now():
    v = os.environ.get("SALA_MOTION_NOW", "")
    try:
        return int(v) if v else int(time.time())
    except ValueError:
        return int(time.time())


def folder():
    d = os.environ.get("SALA_MOTION_DIR")
    if d:
        return d
    state = os.environ.get("SALA_STATE_DIR") or os.path.join(
        os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state"), "salamander")
    return os.path.join(state, "motion")


def chat_session():
    """The session SALA_CHAT_SESSION names, "" for none or a value that is no session name: the rule of sala-web (web/src/sala_web/config.py
    chat_session and sala_setting): the process environment when it is not empty, else the last `SALA_CHAT_SESSION=` line of sala's config file,
    read as text (quotes, an `export ` prefix and a trailing `# note` understood). `sala` sources that file before this runs, so what the file
    assigns counts over a value the caller's shell had, as it does for sala-web, whose service has no sala environment."""
    v = os.environ.get("SALA_CHAT_SESSION")
    if not v:
        v = ""
        path = os.environ.get("SALA_CONFIG") or os.path.join(os.path.expanduser("~"), ".config", "salamander", "config")
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    m = re.match(r"\s*(?:export\s+)?SALA_CHAT_SESSION=(.*)$", line.rstrip("\n"))
                    if m:
                        raw = m.group(1).strip()
                        if raw[:1] in ("'", '"'):
                            end = raw.find(raw[0], 1)
                            v = raw[1:end] if end > 0 else raw[1:]
                        else:
                            v = re.split(r"\s+#", raw, maxsplit=1)[0].strip()
        except (OSError, UnicodeDecodeError):
            v = ""
    v = v.strip()
    return v if NAME_RE.fullmatch(v) else ""


def clean_text(raw):
    """One line: control characters (U+0000-001F, U+007F-009F) out, the ones that break a line read as white space; runs of white space one
    space, ends trimmed. sala-web refuses a reply to a line that holds one of them."""
    breaks = "\t\r\n\v\f\x85"
    s = "".join(" " if ch in breaks else ch for ch in raw if ch in breaks or not (ch < " " or "\x7f" <= ch <= "\x9f"))
    return " ".join(s.split())


def board_host():
    """The board's host (and port), lower case, from the web address in SALA_STACKSHOT_WEB; "" when it is unset or has no https host (then no address is the board's)."""
    m = AUTH_RE.match(os.environ.get("SALA_STACKSHOT_WEB", "").strip())
    return m.group(1).lower() if m else ""


def stack_bad(raw):
    """True for an address on the board's host (SALA_STACKSHOT_WEB) whose path is not an item or a canvas (STACK_FORMS): no other page there opens for the owner."""
    host = board_host()
    m = AUTH_RE.match(raw)
    return bool(host) and m is not None and m.group(1).lower() == host and STACK_PATH_RE.fullmatch(raw[m.end():]) is None


def link_ok(raw):
    """A result address (LINK_RE): an https address, an in-app path (/...) or one of the page's own anchors, no white space, at most LINK_MAX characters;
    on the board's host only an item or a canvas (STACK_FORMS)."""
    return len(raw) <= LINK_MAX and LINK_RE.fullmatch(raw) is not None and not stack_bad(raw)


def load(path):
    """The listed lines (dicts with text and at; done and link when marked done, ready when marked ready), oldest first; an unreadable or foreign file reads as none."""
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return []
    rows = doc.get("lines") if isinstance(doc, dict) else None
    out = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict) or not isinstance(r.get("text"), str) or isinstance(r.get("at"), bool) or not isinstance(r.get("at"), int):
            continue
        text = clean_text(r["text"])   # a line stored with a control character is cleaned by the next write
        if not text:
            continue
        row = {"text": text, "at": r["at"]}
        if isinstance(r.get("item"), str) and ITEM_RE.fullmatch(r["item"]):
            row["item"] = r["item"]
        if isinstance(r.get("told"), str) and ITEM_RE.fullmatch(r["told"]):
            row["told"] = r["told"]
        if isinstance(r.get("nudged"), int) and not isinstance(r.get("nudged"), bool) and r["nudged"] > 0:
            row["nudged"] = r["nudged"]
        if isinstance(r.get("ready"), int) and not isinstance(r.get("ready"), bool) and r["ready"] > 0:
            row["ready"] = r["ready"]
        if isinstance(r.get("done"), int) and not isinstance(r.get("done"), bool):
            row["done"] = r["done"]
            if isinstance(r.get("link"), str) and link_ok(r["link"]):
                row["link"] = r["link"]
        out.append(row)
    return out[:MAX_STORED]


def save(d, path, lines):
    tmp = "%s.tmp-%d" % (path, os.getpid())
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"v": 1, "lines": lines}, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        try:
            os.unlink(tmp)   # gone after the rename; left only when the write failed
        except OSError:
            pass


EVENT_MAX = 120
WHY_MAX = 200   # a drop's reason is at most this long already (3 to 200); the cap holds for a log line whatever the caller
CLEAR_MAX_LINES = 20
LOG_CAP = 1024 * 1024   # motion.log keeps at most this much, plus one rotated copy (motion.log.1): the 1 MB x 2 cap the web page's copy of this helper shares


def event(d, action, name, text="", item=None, why=None):
    """One line in <state>/motion.log (beside lanes.log and models.log: tab-separated, `date -Is`, the actor last): time, action, session,
    board item or -, the line's text cut at EVENT_MAX characters (a drop adds its reason, cut at WHY_MAX), who ran it (this session as sala knows
    it, else -). White space and every control character (ESC included) in a field are folded to one space, so a field never holds a tab, a newline or an escape code. The file is mode 600.
    The session's file keeps only the lines that are open now; this is what a line that was dropped, cleared or marked done leaves behind.
    Never fails the command."""
    try:
        def one(v):
            return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", str(v)).split())
        t = one(text)[:EVENT_MAX]
        if why:
            t += " (why: %s)" % one(why)[:WHY_MAX]
        who = one(os.environ.get("SALA_MOTION_SELF") or "-") or "-"
        when = datetime.datetime.fromtimestamp(now()).astimezone().isoformat(timespec="seconds")
        path = os.path.join(os.path.dirname(os.path.abspath(d)), "motion.log")
        try:
            if os.path.getsize(path) >= LOG_CAP:
                os.replace(path, path + ".1")
        except OSError:
            pass
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write("\t".join((when, action, one(name), one(item) if item else "-", t, who)) + "\n")
    except Exception:
        pass


def clear_events(d, name, texts):
    """A clear leaves one line per text it took off (each cut at EVENT_MAX), at most CLEAR_MAX_LINES, then one `... +N more` line."""
    for t in texts[:CLEAR_MAX_LINES]:
        event(d, "clear", name, t)
    if len(texts) > CLEAR_MAX_LINES:
        event(d, "clear", name, "\u2026 +%d more" % (len(texts) - CLEAR_MAX_LINES))
    if not texts:
        event(d, "clear", name, "(no lines)")


ITEM_TIMEOUT = 30
ADD_ITEM_TIMEOUT = 10
CLOSED_NOTICE = "motion: that item is already completed (%s); the line is added all the same"
LEAD_REFUSAL = ("refused: item %s is a build item moved by a lead session, and its result reaches the owner from the board at completion; an On it line on it "
                "would stay for days, because only the session takes a line off. An On it line is only for an answer the owner asked you for. "
                "Pass --asked only if the owner asked you for this answer in his last message and it comes within about an hour. "
                "Otherwise drop --item or the line, and keep the job on the item.")
LEAD_SUFFIX = "-engineer"   # a project lead session's name
TELL_TIMEOUT = 40


def log(msg):
    """One line on stdout: sala-watch's tick puts each into its log."""
    print("motion notify: " + msg, flush=True)


def board_kit():
    """The one reader of the boards file (web/src/sala_web/itemref.py, with board.py's token and address reading), or None when it cannot be loaded
    (then every item is read from this machine's own board, as before). -> (board, itemref, home board's name)."""
    try:
        sys.dont_write_bytecode = True
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web", "src"))
        from sala_web import board, itemref, config
        return board, itemref, (config.home_board_name() or "board")
    except Exception:   # noqa: BLE001 - the notice then reads the one board it always read
        return None


class Where:
    """Where one item is read and how it is called: `key` the board ("" = this machine's own), `label` the board's name for a log line, `shown` the item id as
    the notice names it (with more than one board never bare: `name#7`), `item` what the client is asked for, `env` the client's own environment
    (the board's address and token, never logged) or None, `down` the reason class when this machine has no usable setup for the board, `unlisted` when the
    reference names a board the file does not list."""

    def __init__(self, key, label, shown, item, env=None, down=None, unlisted=False):
        self.key, self.label, self.shown, self.item, self.env, self.down, self.unlisted = key, label, shown, item, env, down, unlisted


def locate(item, kit=None):
    """The board `item` (a stored reference: `7`, `s7`, `name#7`, `name#s7`) is read on. With no boards file it is always this machine's own, read as given."""
    kit = kit or board_kit()
    others = kit[1].other_boards() if kit else {}
    if not others:
        return Where("", "", item, item)
    board, ir, home = kit
    ref = ir.parse(item)
    route = ir.Boards(others).route(ref) if ref else None
    if ref is not None and route is None:
        return Where("?" + item, ref.board or "?", item, item, unlisted=True)
    if route is None or route.board is None or route.board.name == home:
        legacy = ref is not None and ref.board in ("", "board")   # a bare id, or the older `board#N` a bare number is stored as
        return Where("", home, "%s#%s%s" % (home, ref.letter, ref.number) if legacy else item, item)
    try:
        token, base = board.board_target(route.board)
    except board.ConfigError as e:
        return Where(route.board.name, route.board.name, route.id, route.id, down=board.reason_of(e))
    return Where(route.board.name, route.board.name, route.id if "#" in route.id else "%s#%s" % (route.board.name, route.id), route.id,
                 env=dict(os.environ, STACKSHOT_URL=base, STACKSHOT_CLIENT_PASS=token))


def reason_class(detail):
    """The class of why a board was not read, from the client's one-line failure ("[401] ...", "[0] URLError ..."): refused sign-in (401, 403) or no answer."""
    m = re.search(r"\[(\d{3})\]", detail or "")
    return "refused sign-in" if m and m.group(1) in ("401", "403") else "no answer"


def read_item(cmd, item, timeout=ITEM_TIMEOUT):
    """The board's word on one item through the item-read command. -> ("completed" | "open" | "unknown" | "unreadable", detail). A completed item has
    status "completed" in its stored record. "unknown" is the board's own no (404 or 400: it names no item); anything else that is not a record
    (no token, a refusal, no answer, a body that is not the record) is "unreadable", never a guess."""
    return read_item_record(cmd, item, timeout)[:2]


def read_item_record(cmd, item, timeout=ITEM_TIMEOUT, env=None):
    """read_item, and the item's mover as its record names it (record.metadata.mover, a session's name; "" when the record names none) as the third part.
    `env`: the client's environment when the item is on another board (locate())."""
    try:
        r = subprocess.run(cmd + [item], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.TimeoutExpired) as e:
        return "unreadable", type(e).__name__, ""
    out = (r.stdout or "").strip()
    if r.returncode != 0:
        m = re.match(r"\[(\d{3})\]", out)
        if m and m.group(1) in ("404", "400"):
            return "unknown", out[:120], ""
        return "unreadable", ("exit %d: %s" % (r.returncode, (out or (r.stderr or "").strip())[:120])), ""
    try:
        rec = json.loads(out)["record"]
        status = rec["status"]
    except (ValueError, KeyError, TypeError):
        return "unreadable", "an answer that is not the item's record", ""
    meta = rec.get("metadata") if isinstance(rec, dict) else None
    mover = meta.get("mover") if isinstance(meta, dict) else None
    return ("completed" if status == "completed" else "open"), "", (mover.strip() if isinstance(mover, str) else "")


RENDERED_LOG = "chat-rendered.log"


def rendered_since(session, at):
    """What the delivered log (<state>/chat-rendered.log and .1, web/src/sala_web/chatrendered.py) holds for `session` from `at` (epoch seconds) on:
    the number of `assistant` messages the chat view drew then, or None when the log cannot speak for that moment. It cannot when it has no line at all
    (no page ever reported) or its oldest line, of any session, is newer than `at` (the log began at 01:24 KST on Dec 5th 2026): the caller then keeps the
    behavior it had before the log, which never looked at it. The state folder is SALA_STATE_DIR, else the one folder() uses (the tests set it)."""
    state = os.environ.get("SALA_STATE_DIR") or os.path.join(
        os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state"), "salamander")
    if not session or session != chat_session():
        return None
    began, n = None, 0
    for fn in (RENDERED_LOG + ".1", RENDERED_LOG):
        try:
            f = open(os.path.join(state, fn), encoding="utf-8", errors="replace")
        except OSError:
            continue
        with f:
            for line in f:
                c = line.rstrip("\n").split("\t")
                if len(c) < 5:
                    continue
                try:
                    t = datetime.datetime.fromisoformat(c[0])
                except ValueError:
                    continue
                if t.tzinfo is None:
                    continue
                ts = t.timestamp()
                began = ts if began is None or ts < began else began
                if c[1] == session and c[3] == "assistant" and ts >= at:
                    n += 1
    if began is None or at < began:
        return None
    return n


def notice_text(session, row, number, drawn=None, item=None):
    """The item-closed notice. `drawn`: how many messages of the session the chat drew since the line was added (None: the log cannot say). `item`: the item as
    the board names it (`name#7`), else the line's own."""
    if drawn == 0:
        return ("[sala motion] Your \"On it\" line %d (%s) is still open although its item %s is closed, and the chat's delivered log shows that no message of yours "
                "has been drawn on the owner's screen since the line was added: the answer was not delivered. Give the answer in the chat now, then mark the line done with `salamander motion done %d`. "
                "(An automatic message from salamander, not from the owner. It is sent once for this line and item, and salamander never removes the line itself.)"
                % (number, row["text"], item or row["item"], number))
    return ("[sala motion] Your \"On it\" line %d (%s) is still open although its item %s is closed, so an answer was probably missed: "
            "if you already gave the answer in the chat, mark the line done now with `salamander motion done %d`; otherwise give the answer in the chat now, then mark it done. "
            "(An automatic message from salamander, not from the owner. It is sent once for this line and item, and salamander never removes the line itself.)"
            % (number, row["text"], item or row["item"], number))


def span(seconds):
    """Whole minutes under 2 hours, else whole hours: how long a line has been open, or the repeat time, in words."""
    return "%d minutes" % (seconds // 60) if seconds < 7200 else "%d hours" % (seconds // 3600)


def stale_text(row, number, open_for, repeat):
    if "item" not in row:
        return ("[sala motion] Your \"On it\" line %d (%s) has been open for %s. A line with no board item is for an answer within the hour: "
                "answer now and mark it done with `salamander motion done %d`; if it is a job that takes longer, take the line off with "
                "`salamander motion drop %d --why \"<reason>\"` and keep the job on its board item. "
                "(An automatic message from salamander, not from the owner. It is sent again after %s if the line is still open.)"
                % (number, row["text"], open_for, number, number, repeat))
    return ("[sala motion] Your \"On it\" line %d (%s) has been open for %s. If you already answered in the chat, mark it done now with `salamander motion done %d`; "
            "if not, answer now with what you have or the new state, then mark it done. "
            "(An automatic message from salamander, not from the owner. It is sent again after %s if the line is still open.)"
            % (number, row["text"], open_for, number, repeat))


def knob(name, default, off_ok=False):
    """A setting in seconds from the environment: the default when it is not set or is no whole number above 0; None when off_ok and it says off/no/false/0."""
    v = os.environ.get(name, "").strip().lower()
    if off_ok and v in ("off", "no", "false", "0"):
        return None
    try:
        n = int(v)
    except ValueError:
        return default
    return n if n > 0 else default


def send(tell_cmd, session, text):
    """Push one message into a session's inbox. -> (delivered, why it was not)."""
    try:
        r = subprocess.run(tell_cmd + [session], input=text, capture_output=True, text=True, timeout=TELL_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, type(e).__name__
    if r.returncode != 0:
        return False, {2: "not live", 3: "paused for a relaunch", 4: "no inbox or the push failed"}.get(r.returncode, "exit %d" % r.returncode)
    return True, ""


def notify(only, dry):
    """The item-closed notice and the stale-line reminder (see the module's text). -> exit code: 0 done (also when nothing could be read: that is said, not failed)."""
    d = folder()
    if not os.path.isdir(d):
        return 0
    item_cmd = shlex.split(os.environ.get("SALA_MOTION_ITEM_CMD", ""))
    tell_cmd = shlex.split(os.environ.get("SALA_MOTION_TELL_CMD", ""))
    stale_after = knob("SALA_MOTION_STALE_AFTER", 10800, off_ok=True)
    repeat = knob("SALA_MOTION_STALE_REPEAT", 43200)
    after_noitem = knob("SALA_MOTION_STALE_AFTER_NOITEM", 3600, off_ok=True)   # a line with no item: the owner was promised an answer within the hour
    repeat_noitem = knob("SALA_MOTION_STALE_REPEAT_NOITEM", 7200)
    t = now()
    work = []   # (session, row, its number): open lines whose item notice has not been sent
    open_lines = []   # every open line, for the reminder
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".json") or not NAME_RE.fullmatch(fn[:-5]) or (only and fn[:-5] != only):
            continue
        for k, r in enumerate(load(os.path.join(d, fn))):
            if "done" in r or "ready" in r:
                continue   # a ready line waits for the owner on the page: nothing to remind its session of
            open_lines.append((fn[:-5], r, k + 1))
            if "item" in r and r.get("told") != r["item"]:
                work.append((fn[:-5], r, k + 1))
    due = set()   # (session, text) of the lines whose item notice is due in this pass: they get no reminder
    stale = []
    for session, r, number in open_lines:
        noitem = "item" not in r
        after, again = (after_noitem, repeat_noitem) if noitem else (stale_after, repeat)
        if after is not None and t - r["at"] >= after and ("nudged" not in r or t - r["nudged"] >= again):
            stale.append((session, r, number))
    if not work and not stale:
        return 0
    lockfd = os.open(os.path.join(d, ".notify.lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return 0   # another pass is running
        if work and not item_cmd:
            log("the board cannot be read (no stackshot client.py on this machine: SALA_STACKSHOT_CLIENT, SALA_STACKSHOT_DIR); %d line(s) with an item not checked, no item notice sent" % len(work))
        elif work:
            state = {}
            place = {}      # item -> locate() (the board it is on)
            down = set()    # the boards (locate().key) that did not answer in this pass: said once, their items left for the next pass, the other boards' still read
            kit = board_kit()
            for session, row, number in work:
                item = row["item"]
                if item not in place:
                    place[item] = locate(item, kit)
                w = place[item]
                if w.unlisted:
                    if item not in state:
                        state[item] = ("unlisted", "")
                        log("%s: item %s is on a board this machine does not list; nothing sent" % (session, w.shown))
                    continue
                if w.key in down:
                    continue
                if item not in state:
                    if w.down:
                        state[item] = ("unreadable", "", w.down)
                    else:
                        v, why, _mover = read_item_record(item_cmd, w.item, ITEM_TIMEOUT, w.env)
                        state[item] = (v, why, reason_class(why) if v == "unreadable" else "")
                if state[item][0] == "unreadable":
                    down.add(w.key)
                    if w.label:
                        log("the board cannot be read (%s: not reached, %s%s); no item notice sent for its items" % (w.label, state[item][2], (": " + state[item][1]) if state[item][1] else ""))
                    else:
                        log("the board cannot be read (%s); no item notice sent, the check stops here" % state[item][1])
                    continue
                verdict, why = state[item][:2]
                if verdict == "unknown":
                    log("%s: item %s is not known to the board; nothing sent" % (session, w.shown))
                    continue
                if verdict != "completed":
                    continue
                # the delivered log only words the notice (notice_text): it is always sent, as before the log. Any message of the chat session drawn since the line
                # is too weak a sign of delivery to hold it back (an active chat always has one); no data in the log leaves drawn None and the old text.
                drawn = rendered_since(session, row["at"])
                due.add((session, row["text"]))
                if dry:
                    log("would tell %s: line %d (%s) is still open although item %s is closed" % (session, number, row["text"], w.shown))
                    continue
                ok, why = send(tell_cmd, session, notice_text(session, row, number, drawn, w.shown))
                if not ok:
                    log("%s: not told about item %s (%s); tried again at the next pass" % (session, w.shown, why))
                elif mark_told(d, session, row["text"], item, t):
                    log("told %s: line %d (%s) is still open although item %s is closed" % (session, number, row["text"], w.shown))
                else:
                    log("told %s about item %s, but the line changed meanwhile and carries no mark" % (session, w.shown))
        for session, row, number in stale:
            if (session, row["text"]) in due:
                continue
            open_for = span(t - row["at"])
            if dry:
                log("would remind %s: line %d (%s) has been open for %s" % (session, number, row["text"], open_for))
                continue
            ok, why = send(tell_cmd, session, stale_text(row, number, open_for, span(repeat_noitem if "item" not in row else repeat)))
            if not ok:
                log("%s: not reminded about line %d (%s); tried again at the next pass" % (session, number, why))
            elif mark_nudged(d, session, row["text"], t):
                log("reminded %s: line %d (%s) has been open for %s" % (session, number, row["text"], open_for))
            else:
                log("reminded %s about line %d, but the line changed meanwhile and carries no mark" % (session, number))
        return 0
    finally:
        os.close(lockfd)


def mark_nudged(d, session, text, when):
    """Record the reminder on the open line of this text. -> whether it was recorded."""
    path = os.path.join(d, session + ".json")
    lock = os.open(os.path.join(d, ".lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lines = load(path)
        for r in lines:
            if r["text"] == text and "done" not in r:
                r["nudged"] = when
                save(d, path, lines)
                return True
        return False
    finally:
        os.close(lock)


def mark_told(d, session, text, item, when):
    """Record the notice (and the reminder clock, "nudged": the warning counts as the reminder) on the line it was for, when that is still an open line of this text with this item. -> whether it was recorded."""
    path = os.path.join(d, session + ".json")
    lock = os.open(os.path.join(d, ".lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lines = load(path)
        for r in lines:
            if r["text"] == text and r.get("item") == item and "done" not in r:
                r["told"] = item
                r["nudged"] = when
                save(d, path, lines)
                return True
        return False
    finally:
        os.close(lock)


def main(argv):
    name = os.environ.get("SALA_MOTION_SELF", "")
    named = False   # --for given (notify covers every session unless it is)
    link = None
    item = None
    asked = False
    why = None
    args = []
    as_json = False
    dry = False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--for":
            if i + 1 >= len(argv):
                die("--for needs a session name", 2)
            name = argv[i + 1]
            named = True
            i += 2
            continue
        if a.startswith("--for="):
            name = a[len("--for="):]
            named = True
        elif a == "--link":
            if i + 1 >= len(argv):
                die("--link needs an address", 2)
            link = argv[i + 1]
            i += 2
            continue
        elif a.startswith("--link="):
            link = a[len("--link="):]
        elif a == "--why":
            if i + 1 >= len(argv):
                die("--why needs a reason", 2)
            why = argv[i + 1]
            i += 2
            continue
        elif a.startswith("--why="):
            why = a[len("--why="):]
        elif a == "--item":
            if i + 1 >= len(argv):
                die("--item needs an item id", 2)
            item = argv[i + 1]
            i += 2
            continue
        elif a.startswith("--item="):
            item = a[len("--item="):]
        elif a == "--asked":
            asked = True
        elif a == "--json":
            as_json = True
        elif a == "--dry-run":
            dry = True
        else:
            args.append(a)
        i += 1
    if not args:
        die("usage: sala motion add \"<line>\" [--item ID [--asked]] | done \"<line>\"|N [--link URL] | ready \"<line>\"|N | drop \"<line>\"|N --why \"<reason>\" | clear | list [--json] | notify [--dry-run]   [--for NAME]", 2)
    verb, rest = args[0], args[1:]
    if verb not in ("add", "done", "ready", "drop", "clear", "list", "notify"):
        die("unknown verb '%s' (add, done, ready, drop, clear, list, notify)" % verb, 2)
    if dry and verb != "notify":
        die("--dry-run is for notify", 2)
    if why is not None and verb != "drop":
        die("--why is for drop", 2)
    if verb == "notify":
        if rest or link is not None or item is not None or as_json:
            die("sala motion notify takes no argument (only --dry-run and --for NAME)", 2)
        if name and not NAME_RE.fullmatch(name):
            die("'%s' is not a session name (letters, digits, dot, underscore, dash)" % name, 1)
        return notify(name if named else None, dry)
    if as_json and verb != "list":
        die("--json is for list", 2)
    if link is not None and verb != "done":
        die("--link is for done", 2)
    if link is not None and stack_bad(link):
        die("--link on the board's host takes an item or a canvas path (https://HOST + one of: %s) (digits, optional trailing slash, no query or anchor)" % STACK_FORMS, 2)
    if link is not None and not link_ok(link):
        die("--link takes an https address, an in-app path (/...) or one of the page's anchors (%s), without spaces, at most %d characters" % (LINK_FORMS, LINK_MAX), 2)
    if verb == "drop":
        why = clean_text(why or "")
        if not 3 <= len(why) <= 200:
            die("drop needs --why \"<reason>\" of 3 to 200 characters (%s)" % ("none given" if not why else "%d given" % len(why)), 2)
    if asked and verb != "add":
        die("--asked is for add", 2)
    if item is not None and verb != "add":
        die("--item is for add", 2)
    if item is not None and not ITEM_RE.fullmatch(item):
        die("--item takes a board item's id (letters, digits, # . _ -, at most 80 characters), like demo#12", 2)
    if item is not None and re.fullmatch(r"[0-9]{1,6}", item):
        item = "board#" + item   # a bare number is the board's item of that number: the read, the refusal and the stored id all see board#N
    if not name:
        die("this is not run inside a session, so say whose lines these are: sala motion %s … --for NAME" % verb, 1)
    if not NAME_RE.fullmatch(name):
        die("'%s' is not a session name (letters, digits, dot, underscore, dash)" % name, 1)
    if verb in ("clear", "list") and rest:
        die("sala motion %s takes no argument" % verb, 2)
    if verb in ("add", "done", "ready", "drop") and len(rest) != 1:
        die("sala motion %s takes one argument (quote the line)" % verb, 2)

    w = None
    closed = False   # `add --item`: the board says the item is already completed (said after the add; the add never waits on the board for more than ADD_ITEM_TIMEOUT)
    if verb == "add" and item is not None:
        item_cmd = shlex.split(os.environ.get("SALA_MOTION_ITEM_CMD", ""))
        w = locate(item) if item_cmd else None
        verdict, _why, mover = ("unreadable", "", "") if w is None or w.down or w.unlisted else read_item_record(item_cmd, w.item, ADD_ITEM_TIMEOUT, w.env)
        closed = verdict == "completed"
        if verdict == "open" and mover.endswith(LEAD_SUFFIX) and mover != chat_session() and not asked:
            die(LEAD_REFUSAL % item, 2)   # before any write: nothing is added or changed
    chat = name == chat_session()   # only this session's lines are on a page, so only its done lines wait for the owner
    d = folder()
    os.makedirs(d, mode=0o700, exist_ok=True)
    os.chmod(d, 0o700)
    path = os.path.join(d, name + ".json")
    if verb == "list":   # a read: no lock needed, the file is replaced whole
        lines = load(path)
        extra = derived_rows(name) if chat else []   # never stored, never numbered: `done N` keeps indexing the stored lines
        if as_json:
            print(json.dumps([{"n": k + 1, "text": r["text"], "at": r["at"], "done": r.get("done"), "link": r.get("link"), "item": r.get("item"), "ready": r.get("ready")}
                              for k, r in enumerate(lines)] + extra, ensure_ascii=False))
        else:
            if not lines and not extra:
                print("nothing right now")
            for k, r in enumerate(lines):
                state = "done, waiting for the owner's confirm or reply" if chat else "done, on no page: `done`, `drop` or `clear` takes it off"
                mark = "  [%s]" % state if "done" in r else "  [ready]" if "ready" in r else ""
                print("%d. %s%s" % (k + 1, r["text"], mark))
            for r in extra:
                how = ("mark it with `sala motion ready` or `done` on that reply, or the owner taps it and you answer then" if r["derived"] == "ready"
                       else "answer it in the chat")
                print("derived %s: %s (not stored; %s)" % (r["derived"], clean_text(r["text"].translate(BIDI)), how))
        return 0

    lock = os.open(os.path.join(d, ".lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lines = load(path)
        if verb == "clear":
            kept = [r for r in lines if chat and "done" in r]   # the owner has not acknowledged these: only he takes them off
            n = len(lines) - len(kept)
            save(d, path, kept)
            clear_events(d, name, [r["text"] for r in lines if r not in kept])
            stays = "; %d done line%s kept until the owner confirms or replies on the chat page" % (len(kept), "" if len(kept) == 1 else "s") if kept else ""
            print("motion: cleared %d line%s for %s%s" % (n, "" if n == 1 else "s", name, stays))
            return 0
        if verb == "add":
            text = clean_text(rest[0])
            if not text:
                die("the line is empty")
            if len(text) > MAX_CHARS:
                die("the line is %d characters; at most %d (say it shorter)" % (len(text), MAX_CHARS))
            # `at` stays the time it was first added: the page says since when the work runs. A done line of the same text does not count: a new open line starts.
            same = [r for r in lines if r["text"] == text and "done" not in r]
            if same and item is not None and same[0].get("item") != item:
                same[0]["item"] = item
                save(d, path, lines)
                event(d, "add", name, text, item)
                print("motion: already listed, its item is now %s (%d of %d open)" % (item, sum(1 for r in lines if "done" not in r), MAX_LINES))
                if closed:
                    print(CLOSED_NOTICE % (w.shown if w else item))
                return 0
            if same:
                print("motion: already listed, nothing changed (%d of %d open)" % (sum(1 for r in lines if "done" not in r), MAX_LINES))
                return 0
            n_open = sum(1 for r in lines if "done" not in r)
            if n_open >= MAX_LINES:
                die("%d open lines are listed for %s (the most there is room for; done lines waiting for the owner do not count): take one off with `sala motion done N`, or closing or confirming one makes room" % (n_open, name))
            if len(lines) >= MAX_STORED:
                die("%d lines are listed for %s, done ones waiting for the owner included (the most that are kept): the owner confirming or replying to a done one, or `sala motion done N` on this session's held done lines, makes room" % (len(lines), name))
            row = {"text": text, "at": now()}
            if item is not None:
                row["item"] = item
            lines.append(row)
            save(d, path, lines)
            event(d, "add", name, text, item)
            print("motion: added (%d of %d open): %s" % (sum(1 for r in lines if "done" not in r), MAX_LINES, text))
            if closed:
                print(CLOSED_NOTICE % (w.shown if w else item))
            return 0
        # done (and ready and drop, which pick the line the same way): the chat session's line stays, marked, until the owner confirms it or replies to it on the page; another session's is taken off
        want = rest[0].strip()
        hit = None
        if re.fullmatch(r"[0-9]{1,3}", want):
            k = int(want)
            if 1 <= k <= len(lines):
                hit = k - 1
        if hit is None:
            exact = [k for k, r in enumerate(lines) if r["text"] == clean_text(want)]
            open_ = [k for k in exact if "done" not in lines[k]]   # a done line of the same text waits for the owner: the open one is the one meant
            if len(open_) == 1:
                hit = open_[0]
            elif exact and (len(exact) == 1 or not chat):
                hit = exact[0]
        if hit is None:
            die("no such line for %s: %s (see `sala motion list`)" % (name, want))
        if verb == "drop":   # off the strip and the my-turn list for any session; the reason is printed (the log line), not stored
            row = lines.pop(hit)
            save(d, path, lines)
            event(d, "drop", name, row["text"], row.get("item"), why)
            print("motion: dropped%s: %s (why: %s)" % (" a done line" if "done" in row else "", row["text"], why))
            return 0
        row = lines[hit]
        if verb == "ready":
            if "done" in row:
                die("already done, so it cannot be marked ready: %s" % row["text"])
            if not chat:   # no page shows another session's lines: ready takes the line off as done does
                del lines[hit]
                save(d, path, lines)
                event(d, "ready", name, row["text"], row.get("item"))
                print("motion: ready: %s (no page shows this session's lines, so the line is taken off)" % row["text"])
                return 0
            if "ready" in row:
                print("motion: already ready, the first time kept: %s" % row["text"])
                return 0
            row["ready"] = now()
            save(d, path, lines)
            event(d, "ready", name, row["text"], row.get("item"))
            print("motion: ready: %s; it stays open on the strip: no answer is written ahead, the owner's tap sends you a turn and you answer it then" % row["text"])
            return 0
        if not chat:
            del lines[hit]
            save(d, path, lines)
            event(d, "done", name, row["text"], row.get("item"))
            unkept = " (no page shows this session's lines, so the link is not kept)" if link is not None else ""
            print("motion: done: %s%s" % (row["text"], unkept))
            return 0
        if "done" in row:
            die("already done, waiting for the owner's confirm or reply: %s" % row["text"])
        row["done"] = now()
        if link is not None:
            row["link"] = link
        save(d, path, lines)
        event(d, "done", name, row["text"], row.get("item"))
        where = ("its result link: " + link) if link is not None else "the page links the first chat reply at or after now"
        print("motion: done: %s; it waits in the owner's \"my turn\" list until he confirms it or replies to it (%s)" % (row["text"], where))
        if link is None:
            print("motion: warning: without --link the page links the first chat reply at or after the done time, which on a turn the owner did not start can be a reply he never sees; pass --link to the reply that carries the answer", file=sys.stderr)
        return 0
    finally:
        os.close(lock)   # closing the descriptor releases the lock


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
