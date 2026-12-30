# lib/chat.sh — `sala chat send` stores one message for the owner's chat (lib/chatsend.py); `sala chat log` and `sala chat delivered` read the delivered log, what sala-web's chat view put on a visible screen; `sala chat settle` and
# `sala chat remove` close one promise record; `sala chat mark-test` and `unmark-test` (lib/chatmark.py) mark lines a test sent.
# Sourced by bin/salamander; the work is lib/chatlog.py and lib/chatdelivered.py (read-only) and lib/chatsettle.py (standard library).
chat_usage() {
    cat <<'USAGE'
usage: sala chat send --kind answer|urgent|news [--to q:<id>,..] [--interim] [--soon] [--reason TEXT]
                      [--replaces N,..] [--same-topic N,..] [--other-topic N,..]   (message on stdin)
       sala chat log --session NAME [--since T] [--until T] [--json]
       sala chat log --session NAME --check TEXT_OR_ID [--since T] [--until T]
       sala chat delivered --session NAME [--json] <message-id>...
       sala chat settle <record-id> <message-id>
       sala chat remove <record-id>
       sala chat mark-test --session NAME <message-id>... | --find START
       sala chat unmark-test --session NAME <message-id>...

  "The chat" is what was rendered on the owner's screen in sala's chat view, and nothing else. The session's transcript is a record of what the model
  wrote, never proof that a message was shown. The delivered log is the record of what was shown: the page reports each message once it sits in the
  chat view, is laid out and in view, and the document is visible ($SALA_STATE_DIR/chat-rendered.log; 1 MB, then chat-rendered.log.1).

  send          store one message for the owner's chat; only the chat session may (SALA_CHAT_SESSION). `sala chat send --help` explains every option

  log           the session's rendered messages, oldest first, one line each: date and time, kind (assistant, user or row), id, the first 80 characters.
                Times are in SALA_TZ (an IANA name), else this machine's own zone. A session with nothing logged prints nothing and exits 0.
  --since T / --until T
                only the lines from / up to T: HH:MM (today in that zone), an ISO date (2026-12-04) or an ISO date and time (2026-12-04T18:35,
                with an offset or without one)
  --json        one JSON array: {time, session, id, kind, hash, text} for each line
  --check X     prints a line for each open promise record of the session: `not found RECORD` (or `error records REASON`); `row ROW relay-unanswered`
                for a relay a back session sent this session whose turn then ended with no line to the owner (answered in its own pane only); then exactly one last line:
                `check found` (exit 0: a rendered message matches X, no unanswered relay, no error line), `check not found` (exit 1: none matches, or a relay is unanswered)
                or `check error REASON` (exit 2: the check could not run to an answer, any error line). X matches a message's whole id, its hash (the 12 digits,
                whole), or its whole text: X, cut at 80 characters, is the text the log kept (case and white space folded), so `--check ok` matches a
                message that is only "ok" and not "ok then". With --since/--until, only the messages in that range count

  delivered     for each message id (m-1a2b3c4d: the id a stackshot message to a peer returns; at most 50 a call) whether the reply that carried the peer's answer
                was drawn on the screen, and when. The delivered log is keyed by the transcript's reply uuid, so this pairs them from the session's current
                transcript (the pairing of sala's "in progress" strip). One line per id, `m-... drawn 2026-12-09T21:50:03+09:00`, or with --json one object keyed by id:
                {state, reply, drawn_at} (reply: the uuid or null; drawn_at: ISO 8601 in SALA_TZ, else this machine's zone, or null). States:
                  unknown   the transcript holds no sent message with this id; a transcript over 24 MiB is read from its end only, so an older send reads unknown too (a note on stderr says how far back the read went)
                  waiting   sent; the peer's reply has not landed
                  answered  the peer's reply landed; the reply that digests it is not drawn yet, or not written yet
                  held      that reply is not drawn and the owner's reply-hold hook keeps it back until the owner's next turn: the sender waits on the owner, nothing is lost (reply set, drawn_at null; a row the hook marked shown leaves answered)
                  drawn     that reply is in the delivered log (reply and drawn_at set)
                Read-only: it writes no file and takes no lock. A reply drawn before the log began reads as answered.

  settle        close one open promise record (a row of the "Answer in preparation" panel) by naming the reply that answered it, for an answer that carried no
                `kept` mark. The message id is one `sala chat log` prints. Exit 1, nothing changed: the record is not open, the chat has not shown that reply (it
                is held back, or was never on the screen), or it is no answer to the owner written after the promise (a [pre-answer] is none)
  remove        take one row off that panel because the owner asked for it: its record closes as purged_on_request, with every other open record of the same
                message of his, and never comes back. Exit 1, nothing changed: the record is not open
  mark-test     mark stored lines a test sent (ids r:<session>:<n>): each stays on record, but the chat does not show
                or count it and waits on no answer for it. --find START marks nothing and lists the unmarked lines that
                begin with START, and the replies of their turns. Prints ids and counts only. A test sends a line marked
                with "test": true on the web send route (api/s/<pid>/send)
  unmark-test   take the mark off again: the chat shows and counts the line, unread when it is newer than what the owner
                has read. The promise the mark voided is open again, and a [pre-answer] written marked opens one; a
                closed promise and a refused reply's stay as they are. Each mark and unmark records who called

  Exit: 0 done (--check: a match; delivered: the states are the answer), 1 --check found no match or an unanswered relay, 2 a call that is wrong (no --session, an unknown option, a time
  that is not one, a message id of another shape, more than 50, a session the registry does not know) or a --check that could not run to an answer (any error line).
USAGE
}
case "${1:-}" in
    ''|-h|--help|help) chat_usage; [ -n "${1:-}" ] || exit 2; exit 0 ;;
    send) shift; export SALA_STATE_DIR SALA_TZ SALA_REG_DIR SALA_PROJECTS; exec python3 -I -S "$SALA_ROOT/lib/chatsend.py" "$@" ;;
    log|delivered) case "${2:-}" in -h|--help) chat_usage; exit 0 ;; esac ;;
    settle) shift; case "${1:-}" in -h|--help) chat_usage; exit 0 ;; esac
            export SALA_STATE_DIR SALA_SESSIONS_FILE SALA_PROJECTS; exec python3 -I -S "$SALA_ROOT/lib/chatsettle.py" "$@" ;;
    remove) shift; case "${1:-}" in -h|--help) chat_usage; exit 0 ;; esac
            export SALA_STATE_DIR SALA_SESSIONS_FILE; exec python3 -I -S "$SALA_ROOT/lib/chatsettle.py" --remove "$@" ;;
    mark-test|unmark-test) verb=$1; shift; [ "$verb" = unmark-test ] && set -- --unmark "$@"
            export SALA_STATE_DIR SALA_TZ SALA_REG_DIR; exec python3 -I -S "$SALA_ROOT/lib/chatmark.py" "$@" ;;
    -*) echo "sala chat: unknown option '$1'" >&2; chat_usage >&2; exit 2 ;;
    *) echo "sala chat: unknown verb '$1' (send, log, delivered, settle, remove, mark-test, unmark-test)" >&2; chat_usage >&2; exit 2 ;;
esac
export SALA_STATE_DIR SALA_TZ SALA_SESSIONS_FILE SALA_PROJECTS
exec python3 -I -S "$SALA_ROOT/lib/chatlog.py" "$@"
