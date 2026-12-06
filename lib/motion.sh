# lib/motion.sh — `sala motion`: the short topics a session has said it will look into and has not answered yet; sala-web's chat session view shows the chat
# session's in its strip under "On it" (web/README.md). Sourced by bin/salamander; the work is lib/motion.py (standard library, no model call).
motion_usage() {
    cat <<'USAGE'
usage: sala motion add "<line>" [--item ID [--asked]] [--for NAME]
       sala motion done "<line>"|N [--for NAME]
       sala motion ready "<line>"|N [--for NAME]
       sala motion drop "<line>"|N --why "<reason>" [--for NAME]
       sala motion clear [--for NAME]
       sala motion list [--json] [--for NAME]
       sala motion notify [--dry-run] [--for NAME]

  The list of what a session has said it will look into and has not answered yet; sala-web shows the chat session's in its strip, under "On it".
  A line is for the short wait between "I will look into it" and your next answer of any kind (information, a proposal, an action's result, a request for a
  decision): add it when you say so, give the answer in the chat and mark the line done in the same turn. Never hang a long job or a whole board item on a
  line: the item carries it, and your answer names the item. A line is one short topic in the owner's language, such as "research on X".

  add     puts a line on the session's list: one line of text, at most 120 characters (a longer one is refused, never cut). At most 8 open lines are
          kept; a ninth open line is refused with a sentence. --item <board name>#N, such as ops#12 or pier#7: names the board item the answer concerns, by its board-qualified id (a bare number is refused, exit 2, nothing added); the chat page shows the id once and links the
          line to that item, a completed item too. When the board says the item is already completed, add says so in one more line ("that item is
          already completed"; the line is added, exit 0); an item the board does not know, or a board that cannot be read, says nothing. When the item is open and its mover is a lead
          session (a name ending in -engineer) other than the chat session, add is REFUSED (exit 2, nothing added or changed, a changed item on a line already listed
          included): a build item's result reaches the owner from the board at completion, and a line on it would stay for days. --asked is for an answer the owner asked you
          for in his last message that comes within about an hour, never for a build or fix landing: its item reaches him when it lands, and no session promises its live time
          through the strip. Otherwise drop --item or the line and keep the job on the item. --asked with no --item
          or a mover that is no lead does nothing. A closed item with the line still open means an answer was missed. Adding a line already open changes nothing but its item: it keeps the time it was first added.
          A line, with or without --item, that ends in "(session-name)", the peer the question went to, goes by itself when a turn that session's message started has a reply
          shown in the chat at or after the line was added and the delivered log shows the owner's screen drew that reply (no log data for the line: the transcript alone decides) (sala-web takes it off on its next read of the chat, one `answered` line in motion.log); done still works, and every other line (no such ending, ready) stays until its session ends it.
  done    marks a line done, by its exact text or by its number in `list`, and takes it off the list, in every session the chat session (setting SALA_CHAT_SESSION)
          included: the reply in the chat is the answer, and nothing is left for the owner to confirm. --link is gone: it is refused (exit 2).
  ready   marks an open line ready, by its exact text or by its number in `list`: the work is done; no answer is written ahead, and the owner's tap on the
          row sends you a turn, which you answer then (sala sends the row by itself when you are idle, and its turn says it was sent by sala and not tapped). The line stays OPEN (it still counts against the 8) and stores
          "ready": the time, epoch seconds; a second ready on the same line keeps the first time. The tap sends `[ready-tap] <time it became ready> ready · <the line>`
          and two English sentences, as a new turn (queued while you work; the chat never draws it as a bubble); answer about that line from live reads, not from memory, start by naming the line in a few words, with every time relative to now. Write only a
          one-line stub as the final reply of the turn that marks it ready: the chat page keeps that reply out while the line is open. The selector, the lock and the
          refusals are done's (an unknown line is refused). For any session but the chat session no page shows the line, so ready takes it off, as done does.
  drop    takes a line off outright, by its exact text or its number in `list`, in any session the chat session included. --why "<reason>" is required (3 to 200
          characters); it is printed in the result line and stored nowhere. Use drop for a wrong line, or a line whose answer goes to a board item
          (the item carries it); use done when the result is given in the chat. An unknown line is refused.
  clear   empties the list.
  list    the lines on the list, numbered ("nothing right now" when there are none); a ready line is marked; --json: the same as an array of
          {n, text, at, item, ready}, item and ready null when there is none. For the chat session, after the stored lines it also
          prints any row the strip derives on each read and never stores, labeled "derived asked:" or "derived ready:": the text, then "(not stored; ...)".
          It has no number, so `done N` keeps indexing the stored lines; --json adds it to the array as {"derived": "asked" or "ready", text, at, id, ...} as
          sala-web gives it (a ready one also has ready, and no jump). The current sala-web derives none (a question asked in the chat makes no row, and
          every reply shows in the chat); an older one sent both. Read-only, from sala-web's socket (SALA_WEB_SOCKET, else the runtime folder's sala-web/sala-web.sock): not reachable within 3 s, not
          JSON, or on another chat session: nothing extra and nothing else changes.

  notify  the two reminders, for every session at once (--for NAME: one). A session whose OPEN line names an item (--item) that the board
          now says is completed gets ONE message, at its next turn through its inbox, as a warning: the line is still open although its item is
          closed, so an answer was probably missed; if it was already given, mark the line done now, else give it in the chat now, then mark it
          done. sala never removes the line or marks it done. The
          notice is remembered on the line, so it goes once per line and item (a line given another item with `add --item` is told again); a line
          whose item is open, that has no item or that the board does not know sends no item notice. When the board cannot be read (no stackshot client
          on this machine, no token, a refusal, no answer) no item notice is sent and the pass says so in one line (never a guess that an item is
          completed); a session that is not live or is paused for a relaunch is tried again at the next pass. sala-watch's tick runs the pass
          every SALA_MOTION_NOTIFY_EVERY seconds (600; SALA_MOTION_NOTIFY=off turns it off), its lines in the watch log; by hand it is the
          same pass. The notice is always sent. The delivered log (chat-rendered.log, what the chat view drew) only words it for the chat session's lines: when the log speaks for the line and no message of that session was drawn since the line was added, the notice says the answer was not delivered; otherwise (a message drawn, no log, a line older than the log's oldest entry, a session other than the chat session) the text is as it was and claims nothing about delivery. --dry-run says what it would send and sends and writes nothing. The board is read with this machine's own stackshot client
          (the token it already has); no browser has to be open.
          The same pass reminds the session about a stale line (to the session only; nothing goes to the owner): a line open for SALA_MOTION_STALE_AFTER
          seconds (10800, three hours; off or 0 turns it off) gets ONE message with its number, text and hours open: if you already answered in the chat,
          mark it done now, else answer now with what you have or the new state, then mark it done. It is sent again only after SALA_MOTION_STALE_REPEAT
          seconds (43200, twelve hours) while the line is still open. A line with NO item is held to the hour the owner is promised: SALA_MOTION_STALE_AFTER_NOITEM
          (3600; off or 0 turns it off) and SALA_MOTION_STALE_REPEAT_NOITEM (7200); its message says to answer now and mark it done, or, for a job that takes longer, to
          take the line off with `salamander motion drop N --why "<reason>"` and keep the job on its board item. A line whose item notice is due gets only that notice in the pass, and the notice starts the reminder's repeat clock too (it sets "nudged").
          A READY line is open, but neither the item notice nor the reminder is sent for it: no answer is written ahead, and the owner's tap on it (or sala itself, when the session is idle) sends the session a new turn to answer.

  The session is the one this command runs in; --for NAME says another's (and is required outside a session). While a session is the chat
  session `done` takes the line off at once, as in any session. The lines are
  the session's own words: nothing else writes them and no model filters them.
  Stored as one small file per session under $SALA_STATE_DIR/motion (mode 700, files 600), written whole and renamed into place.
  Each action also appends one line to $SALA_STATE_DIR/motion.log (time, action, session, item, text cut at 120, who; 1 MB, then motion.log.1).
USAGE
}
for _mo_a in "$@"; do case $_mo_a in -h|--help) motion_usage; exit 0 ;; esac; done   # `add --help` prints the usage, never adds a line "--help"
case "${1:-}" in
    ''|-h|--help|help) motion_usage; [ -n "${1:-}" ] || exit 2; exit 0 ;;
    add|done|ready|drop|clear|list|notify) ;;
    -*) echo "salamander motion: unknown option '$1'" >&2; motion_usage >&2; exit 2 ;;
    *) echo "salamander motion: unknown verb '$1' (add, done, ready, drop, clear, list, notify)" >&2; motion_usage >&2; exit 2 ;;
esac
export SALA_STATE_DIR
# the session this runs in, from sala's registry (the same walk up to the claude process `sala ready` makes); empty outside a session, and the
# program then asks for --for
if [ -z "${SALA_MOTION_SELF:-}" ]; then
    _mo_cpid=$(own_claude_pid 2>/dev/null) && SALA_MOTION_SELF=$(registry_field "$_mo_cpid" name 2>/dev/null)
    [ "${SALA_MOTION_SELF:-}" = null ] && SALA_MOTION_SELF=""
fi
export SALA_MOTION_SELF
_mo_item=0   # `add --item ID` reads the item once too, to say when the board already has it completed
if [ "$1" = add ]; then
    for _mo_a in "$@"; do case $_mo_a in --item|--item=*) _mo_item=1 ;; esac; done
fi
if [ "$1" = notify ] || [ "$_mo_item" = 1 ]; then   # the pass reads the board and pushes into inboxes with sala's own helpers (lib/common.sh); a knob that is set (the tests) wins
    if [ -z "${SALA_MOTION_ITEM_CMD+x}" ]; then
        _mo_client=$(stackshot_client 2>/dev/null) && SALA_MOTION_ITEM_CMD="python3 $_mo_client get item-record" || SALA_MOTION_ITEM_CMD=""
    fi
    export SALA_MOTION_ITEM_CMD
fi
if [ "$1" = notify ]; then
    : "${SALA_MOTION_TELL_CMD=bash $SALA_ROOT/lib/cipoll-tell.sh}"
    export SALA_MOTION_TELL_CMD
fi
exec python3 -I -S "$SALA_ROOT/lib/motion.py" "$@"
