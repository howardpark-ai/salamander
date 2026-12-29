#!/usr/bin/env bash
# lib/cipoll-tell.sh <session name or registry id> — a message (stdin) into that session's inbox as a turn, with sala's own inbox push
# (lib/common.sh _inbox_push). Run by lib/cipoll.py (docs/ci-runs.md, "A stuck run").
# Exit 0 delivered, 2 the session is not live, 3 it is paused (a message would start a turn before its relaunch), 4 no inbox or the push failed.
set -u
SALA_ROOT=$(cd "$(dirname "$0")/.." && pwd); SALA_BIN="$SALA_ROOT/bin/salamander"; export SALA_BIN SALA_ROOT
. "$SALA_ROOT/lib/common.sh"
# A session registry id is looked up at each push, so a renamed session keeps its messages with no edit; anything else is a tmux session name.
target=$1
if [[ $target =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]]; then
    target=$(sessions_py resolve "$1" --live --json 2>/dev/null | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["name"])' 2>/dev/null)
    [ -n "$target" ] || exit 2
fi
pane=$(tmux list-panes -t "$(tmux_win_t "$target")" -F '#{pane_id}' 2>/dev/null | head -1)
pid=""; [ -z "$pane" ] || pid=$(claude_pid_registered "$(tmux display -p -t "$pane" '#{pane_pid}')" 2>/dev/null)
[ -z "$pid" ] || ! pause_active "$pid" || exit 3
_inbox_push "$target" "$(cat)"
