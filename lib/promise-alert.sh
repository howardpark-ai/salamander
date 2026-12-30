#!/usr/bin/env bash
# lib/promise-alert.sh [--who] <session> — the message on stdin, into the inbox of the lead of <session> as a turn (lib/common.sh _inbox_push), tried in the order of
# lib/promise_lead.py; where none of them has a local inbox, a board message (lib/common.sh alert_message) to the first of them, then, if it was refused or there is none,
# to SALA_ALERT_MESSAGE_TO. Run by web/src/sala_web/promisewatch.py for a promise the chat has shown no answer to in time. It never posts to the owner.
# Exit 0 delivered (prints who), 5 nobody to tell or none could be reached (the caller tries again). --who only prints the names it would try.
# --over <session>: its late promises are settled; closes the job alert filed for them, if one was
# (common.sh alert_job). Exit 0, or 5 to be run again.
set -u
who=""; over=""
case "${1:-}" in --who) who=1; shift ;; --over) over=1; shift ;; esac
SALA_ROOT=$(cd "$(dirname "$0")/.." && pwd); SALA_BIN="$SALA_ROOT/bin/salamander"; export SALA_BIN SALA_ROOT
. "$SALA_ROOT/lib/common.sh"
[ -z "$over" ] || { alert_job_over promise "$1"; alert_job_flush promise "$1" || exit 5; exit 0; }
# roster_run: the client's path and the record's settings are not exported, and without them the python side reads the file copy alone
names=$(sessions_py resolve "$1" --json 2>/dev/null |
    PYTHONDONTWRITEBYTECODE=1 SALA_PROJECT_RECORD=$SALA_PROJECT_RECORD SALA_PROJECT_RECORD_MAX_AGE=$SALA_PROJECT_RECORD_MAX_AGE \
    roster_run python3 "$SALA_ROOT/lib/promise_lead.py" "$1")
[ -z "$who" ] || { printf '%s\n' "$names"; exit 0; }
text=$(cat)
while IFS= read -r name; do
    [ -n "$name" ] || continue
    if _inbox_push "$name" "$text"; then printf '%s\n' "$name"; exit 0; fi
done <<<"$names"
# no local inbox took it: the text's first sentence (cut to 200 characters) and the session's link, as a board message
pane=$(tmux list-panes -t "$(tmux_win_t "$1")" -F '#{pane_pid}' 2>/dev/null | head -1); pid=""
[ -z "$pane" ] || pid=$(claude_pid_pushable "$pane" 2>/dev/null)
url=$(session_url "$1" "$(registry_field "$pid" bridgeSessionId 2>/dev/null | grep -v '^null$')")
short=${text%%$'\n'*}; short=${short%%. *}
first=${names%%$'\n'*}; to=$first
IFS=$' \t\n,' read -r -d '' -a rest <<<"$SALA_ALERT_MESSAGE_TO"
for name in ${rest[@]+"${rest[@]}"}; do [ "$name" = "$first" ] || to="$to $name"; done
SALA_ALERT_MESSAGE_TO=${to# }
alert_message "$1" "${short:0:200}${url:+$'\n'$url}" promise && exit 0
exit 5
