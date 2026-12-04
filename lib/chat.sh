# lib/chat.sh — `sala chat log`: reads the delivered log, what sala-web's chat view put on a visible screen. Sourced by bin/salamander; the work is
# lib/chatlog.py (standard library, read-only).
chat_usage() {
    cat <<'USAGE'
usage: sala chat log --session NAME [--since T] [--until T] [--json]
       sala chat log --session NAME --check TEXT_OR_ID [--since T] [--until T]

  "The chat" is what was rendered on the owner's screen in sala's chat view, and nothing else. The session's transcript is a record of what the model
  wrote, never proof that a message was shown. The delivered log is the record of what was shown: the page reports each message once it sits in the
  chat view, is laid out and in view, and the document is visible ($SALA_STATE_DIR/chat-rendered.log; 1 MB, then chat-rendered.log.1).

  log           the session's rendered messages, oldest first, one line each: date and time, kind (assistant, user or row), id, the first 80 characters.
                Times are in SALA_TZ (an IANA name), else this machine's own zone. A session with nothing logged prints nothing and exits 0.
  --since T / --until T
                only the lines from / up to T: HH:MM (today in that zone), an ISO date (2026-12-04) or an ISO date and time (2026-12-04T18:35,
                with an offset or without one)
  --json        one JSON array: {time, session, id, kind, hash, text} for each line
  --check X     prints nothing; exit 0 when a rendered message matches X, 1 when none does. X matches a message's whole id, its hash (the 12 digits,
                whole), or its whole text: X, cut at 80 characters, is the text the log kept (case and white space folded), so `--check ok` matches a
                message that is only "ok" and not "ok then". With --since/--until, only the messages in that range count

  Exit: 0 done (--check: a match), 1 --check found no match, 2 a call that is wrong (no --session, an unknown option, a time that is not one).
USAGE
}
case "${1:-}" in
    ''|-h|--help|help) chat_usage; [ -n "${1:-}" ] || exit 2; exit 0 ;;
    log) case "${2:-}" in -h|--help) chat_usage; exit 0 ;; esac ;;
    -*) echo "sala chat: unknown option '$1'" >&2; chat_usage >&2; exit 2 ;;
    *) echo "sala chat: unknown verb '$1' (log)" >&2; chat_usage >&2; exit 2 ;;
esac
export SALA_STATE_DIR SALA_TZ
exec python3 -I -S "$SALA_ROOT/lib/chatlog.py" "$@"
