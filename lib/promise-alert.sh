#!/usr/bin/env bash
# lib/promise-alert.sh [--who] <session> — the message on stdin, into the inbox of the lead of <session> as a turn (lib/common.sh _inbox_push), tried in the order of
# lib/promise_lead.py; where none of them is reached, a board message to SALA_ALERT_MESSAGE_TO (lib/common.sh alert_message). Run by web/src/sala_web/promisewatch.py for a promise the chat has shown no answer to in time. It never posts to the owner.
# Exit 0 delivered (prints who), 5 nobody to tell or none could be reached (the caller tries again). --who only prints the names it would try.
set -u
who=""; [ "${1:-}" != --who ] || { who=1; shift; }
SALA_ROOT=$(cd "$(dirname "$0")/.." && pwd); SALA_BIN="$SALA_ROOT/bin/salamander"; export SALA_BIN SALA_ROOT
. "$SALA_ROOT/lib/common.sh"
names=$(sessions_py resolve "$1" --json 2>/dev/null | PYTHONDONTWRITEBYTECODE=1 python3 "$SALA_ROOT/lib/promise_lead.py" "$1")
[ -z "$who" ] || { printf '%s\n' "$names"; exit 0; }
text=$(cat)
while IFS= read -r name; do
    [ -n "$name" ] || continue
    if _inbox_push "$name" "$text"; then printf '%s\n' "$name"; exit 0; fi
done <<<"$names"
# no local lead reached: the text's first sentence (cut to 200 characters) and the session's link, as a board message
pane=$(tmux list-panes -t "$(tmux_win_t "$1")" -F '#{pane_pid}' 2>/dev/null | head -1); pid=""
[ -z "$pane" ] || pid=$(claude_pid_pushable "$pane" 2>/dev/null)
url=$(session_url "$1" "$(registry_field "$pid" bridgeSessionId 2>/dev/null | grep -v '^null$')")
short=${text%%$'\n'*}; short=${short%%. *}
alert_message "$1" "${short:0:200}${url:+$'\n'$url}" && exit 0
exit 5
