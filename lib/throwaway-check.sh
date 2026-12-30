#!/usr/bin/env bash
# throwaway-check.sh NAME [PANE [TMUX_SOCKET]]: may the test mark hide lines of session NAME? rc 0 and the registry
# row's id on stdout for a throwaway; else rc 1 and why, in one line. The definition is the one `sala op retire` uses
# with no words (lib/op.sh, op_own_target_ok, asked with no caller, so the spawner rule never applies); the chat
# session is refused too. PANE: the pane a line is about to be typed into, which must be NAME's.
# Asked by web/src/sala_web/throwaway.py.
set -u
SALA_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd) || exit 1
SALA_BIN=$SALA_ROOT/bin/salamander
export SALA_ROOT SALA_BIN
name=${1:-} pane=${2:-} sock=${3:-}
set --
. "$SALA_ROOT/lib/common.sh" >/dev/null || exit 1
. "$SALA_ROOT/lib/op.sh" >/dev/null || exit 1
[ -z "$sock" ] || tmux() { command tmux -L "$sock" "$@"; }
no() { printf '%s\n' "$1"; exit 1; }
[ -n "$name" ] || no "no session name"
op_own_target_ok "$name" "" "" || no "$OP_OWN_WHY"
[ "$OP_OWN_ROWID" != "-" ] || no "'$name' has no id on its registry row"
if [ -n "${SALA_CHAT_SESSION:-}" ]; then
    case "$SALA_CHAT_SESSION" in "$name"|"$OP_OWN_ROWID") no "'$name' is the chat session" ;; esac
fi
if [ -n "$pane" ]; then
    at=$(tmux display-message -p -t "$pane" '#S' 2>/dev/null)
    [ "$at" = "$name" ] || no "the pane is not in the tmux session '$name'"
fi
printf '%s\n' "$OP_OWN_ROWID"
