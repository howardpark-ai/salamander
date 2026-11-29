# lib/motion.sh — `sala motion`: the short topics a session has promised to report back and has not reported yet; sala-web's chat session view shows the chat
# session's in its strip under "On it" (web/README.md). Sourced by bin/salamander; the work is lib/motion.py (standard library, no model call).
motion_usage() {
    cat <<'USAGE'
usage: sala motion add "<line>" [--item ID] [--for NAME]
       sala motion done "<line>"|N [--link URL] [--for NAME]
       sala motion clear [--for NAME]
       sala motion list [--json] [--for NAME]
       sala motion notify [--dry-run] [--for NAME]

  The list of what a session has promised to report back and has not reported yet; sala-web shows the chat session's in its strip, under "On it".
  Add a line when you hand work off with a promise to report back in the chat, and
  mark it done only in the turn you give the result in the chat: a builder's done report or a closed item is the cue to report it, never the close itself.
  A line is one short topic in the owner's language, such as "research on X".

  add     puts a line on the session's list: one line of text, at most 120 characters (a longer one is refused, never cut). At most 8 lines are
          kept; a ninth is refused with a sentence. --item ID: the board item the line belongs to (its shown id, such as demo#12); the chat page links the
          line to that item when the board knows the id. Adding a line already open changes nothing but its item: it keeps the time it was first added. After a
          line is done in the chat session, the same text added again starts a new open line; the done one stays.
  done    marks a line done, by its exact text or by its number in `list`. For any session but the chat session this takes the line off: no
          page shows its lines. The chat session's (setting SALA_CHAT_SESSION) line is not removed: it waits, with the time it was done and its
          result link, in the owner's "my turn" list on the chat page until he confirms it or replies to it there. --link URL: the result's address, one of: https,
          an in-app path /..., or one of the page's anchors (#s=SESSION, #lane=ID, #sessions, #schedules, #machines, #usage, #new, #search,
          #search?QUERY, #side=...); anything else is refused. Without --link the page links the first chat reply at or after the done time.
  clear   empties the list. In the chat session a done line the owner has not acknowledged stays, and the sentence says how many stayed; any
          other session's list is emptied, done lines left from when it was the chat session included.
  list    the lines on the list, numbered ("nothing right now" when there are none); a done line is marked; --json: the same as an array of
          {n, text, at, done, link, item}, done, link and item null when there is none.

  notify  the item-closed notice, for every session at once (--for NAME: one). A session whose OPEN line names an item (--item) that the board
          now says is completed gets ONE message, at its next turn through its inbox: the item of this line is closed, report the result in the
          chat, then `salamander motion done` the line. sala never removes the line or marks it done (the result report must reach the owner). The
          notice is remembered on the line, so it goes once per line and item (a line given another item with `add --item` is told again); a line
          whose item is open, that has no item or that the board does not know sends nothing. When the board cannot be read (no stackshot client
          on this machine, no token, a refusal, no answer) nothing is sent and the pass says so in one line (never a guess that an item is
          completed); a session that is not live or is paused for a relaunch is tried again at the next pass. sala-watch's tick runs the pass
          every SALA_MOTION_NOTIFY_EVERY seconds (600; SALA_MOTION_NOTIFY=off turns it off), its lines in the watch log; by hand it is the
          same pass. --dry-run says what it would send and sends and writes nothing. The board is read with this machine's own stackshot client
          (the token it already has); no browser has to be open.

  The session is the one this command runs in; --for NAME says another's (and is required outside a session). While a session is the chat
  session its done line stays until the owner confirms it or replies to it: no command here takes it off and nothing expires it. The lines are
  the session's own words: nothing else writes them and no model filters them.
  Stored as one small file per session under $SALA_STATE_DIR/motion (mode 700, files 600), written whole and renamed into place.
USAGE
}
case "${1:-}" in
    ''|-h|--help|help) motion_usage; [ -n "${1:-}" ] || exit 2; exit 0 ;;
    add|done|clear|list|notify) ;;
    -*) echo "salamander motion: unknown option '$1'" >&2; motion_usage >&2; exit 2 ;;
    *) echo "salamander motion: unknown verb '$1' (add, done, clear, list, notify)" >&2; motion_usage >&2; exit 2 ;;
esac
export SALA_STATE_DIR
# the session this runs in, from sala's registry (the same walk up to the claude process `sala ready` makes); empty outside a session, and the
# program then asks for --for
if [ -z "${SALA_MOTION_SELF:-}" ]; then
    _mo_cpid=$(own_claude_pid 2>/dev/null) && SALA_MOTION_SELF=$(registry_field "$_mo_cpid" name 2>/dev/null)
    [ "${SALA_MOTION_SELF:-}" = null ] && SALA_MOTION_SELF=""
fi
export SALA_MOTION_SELF
if [ "$1" = notify ]; then   # the pass reads the board and pushes into inboxes with sala's own helpers (lib/common.sh); a knob that is set (the tests) wins
    if [ -z "${SALA_MOTION_ITEM_CMD+x}" ]; then
        _mo_client=$(stackshot_client 2>/dev/null) && SALA_MOTION_ITEM_CMD="python3 $_mo_client get item-record" || SALA_MOTION_ITEM_CMD=""
    fi
    : "${SALA_MOTION_TELL_CMD=bash $SALA_ROOT/lib/cipoll-tell.sh}"
    export SALA_MOTION_ITEM_CMD SALA_MOTION_TELL_CMD
fi
exec python3 -I -S "$SALA_ROOT/lib/motion.py" "$@"
