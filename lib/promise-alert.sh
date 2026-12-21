#!/usr/bin/env bash
# lib/promise-alert.sh [--who] <session> — the message on stdin, into the inbox of the lead of <session> as a turn (lib/common.sh _inbox_push), tried in the order of
# lib/promise_lead.py. Run by web/src/sala_web/promisewatch.py for a promise record open past its time with no answer. It never posts to the owner.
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
exit 5
