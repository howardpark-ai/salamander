#!/usr/bin/env bash
# lib/bgagents-alert.sh file|over <project key> — the job alert (lib/common.sh alert_job) for a project bg-agents cannot start, where the report was
# refused because this machine's board token may send no message. Run by lib/bgagents.py. `file` prints the unit; `over` closes it once the cause has
# cleared. Exit 0, or 5: not filed, or not closed yet.
set -u
SALA_ROOT=$(cd "$(dirname "$0")/.." && pwd); SALA_BIN="$SALA_ROOT/bin/salamander"; export SALA_BIN SALA_ROOT
. "$SALA_ROOT/lib/common.sh"
case "${1:-}" in
    file) ALERT_FIXED=sala-alert-bg-agent; alert_job bgagent "$2" "$2" || exit 5; printf '%s\n' "$ALERT_UNIT" ;;
    over) alert_job_over bgagent "$2"; alert_job_flush bgagent "$2" || exit 5 ;;
    *) exit 2 ;;
esac
