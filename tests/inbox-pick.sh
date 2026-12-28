#!/usr/bin/env bash
# Which claude a push to a session's inbox goes to (common.sh claude_pid_pushable, _inbox_push), and what pset_tell does when the push
# finds no socket. A pane can run two claudes, an outer one with no registry row and an inner one (its child) that has the row and the
# messaging socket. Checked, with two real processes named claude (a copy of bash), synthetic registry rows and tmux stubbed:
#   - outer without a row, inner with one: the inner is picked and the push goes to its socket (on main: the outer, exit 4);
#   - a nested helper below the inner, without a row, stays ignored; no row anywhere: the nearest claude, as before (exit 4);
#   - pset_tell: a push that exits 4 does not count the items as told, the Slack post goes out once, the log says NOT delivered; a later
#     push that works tells them; a session that is not live (exit 2) still counts as told after the post.
# Isolated HOME, nothing real: no Slack, no session, no tmux server.
# Usage: bash tests/inbox-pick.sh   (exit 0 = pass)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_SET SALA_PSET_WORKER SALA_PSET_TARGET
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
exec {HOMELK}< "$HOME" && flock -n "$HOMELK"   # held while the suite runs: tmpfiles ageing leaves the folder alone
NEST="$HOME/nest/claude"
cleanup() {
    local p; for p in /proc/[0-9]*; do [ "$NEST" -ef "$p/exe" ] && kill -9 "${p#/proc/}" 2>/dev/null; done
    rm -rf "$HOME" 2>/dev/null; true
}; trap cleanup EXIT
mkdir -p "$HOME/.claude/sessions" "$HOME/nest"
cp "$(command -v bash)" "$NEST"
POSTS="$HOME/posts.txt"; export SALA_NOTIFY_CMD="{ cat; echo '%%'; } >> $POSTS"
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_AGENT_CHECK=off
. "$LIB_COMMON"
nposts() { awk -v RS='%%\n' 'NF {n++} END {print n+0}' "$POSTS" 2>/dev/null; }

echo "== two claudes, the outer without a registry row, the inner (its child) with one and a socket"
SOCKP="$HOME/inner.sock"
python3 -c 'import socket,sys; socket.socket(socket.AF_UNIX).bind(sys.argv[1])' "$SOCKP"; [ -S "$SOCKP" ] || { echo "no socket"; exit 1; }
mkfifo "$HOME/hang"
printf '%s\n' '"$1" "$2/nest/inner.sh" "$1" "$2" & wait' > "$HOME/nest/outer.sh"
printf '%s\n' 'echo $$ > "$2/inner.pid";"$1" "$2/nest/helper.sh" "$1" "$2" & wait' > "$HOME/nest/inner.sh"
printf '%s\n' 'echo $$ > "$2/helper.pid";read -r -t 600 _ <> "$2/hang"' > "$HOME/nest/helper.sh"
"$NEST" "$HOME/nest/outer.sh" "$NEST" "$HOME" &
OUTER=$!
waitfor '[ -s "$HOME/inner.pid" ] && [ -s "$HOME/helper.pid" ]' 40; INNER=$(<"$HOME/inner.pid"); HELPER=$(<"$HOME/helper.pid")
claude_alive "$OUTER" && claude_alive "$INNER" && claude_alive "$HELPER" && [ "$(proc_ppid "$INNER" | tr -d ' ')" = "$OUTER" ] && [ "$(proc_ppid "$HELPER" | tr -d ' ')" = "$INNER" ] && ok "three processes named claude, each under the one before" || bad "setup: outer=$OUTER inner=$INNER helper=$HELPER"
printf '{"pid":%s,"messagingSocketPath":"%s"}\n' "$INNER" "$SOCKP" > "$HOME/.claude/sessions/$INNER.json"

tmux() { case "$1" in list-panes) echo '%1' ;; display) echo "$$" ;; esac; }   # one pane whose shell is this test
tmux_win_t() { echo "$1"; }
session_push() { printf '%s\n' "$1" >> "$HOME/pushed.log"; }
_inbox_push sala-t-one "text"; rc=$?
[ "$rc" = 0 ] && ok "_inbox_push: delivered" || bad "_inbox_push exit $rc"
[ "$(cat "$HOME/pushed.log" 2>/dev/null)" = "$SOCKP" ] && ok "it went to the inner claude's socket" || bad "pushed: $(cat "$HOME/pushed.log" 2>/dev/null)"
[ "$(claude_pid_pushable $$)" = "$INNER" ] && ok "the registered claude is picked over the nearer one and over the nested helper" || bad "picked $(claude_pid_pushable $$)"
[ "$(claude_pid_under $$)" = "$OUTER" ] && ok "claude_pid_under itself still picks the nearest" || bad "claude_pid_under: $(claude_pid_under $$)"

echo "== no registry row anywhere: the nearest claude, as before"
rm -f "$HOME/.claude/sessions/$INNER.json" "$HOME/pushed.log"
[ "$(claude_pid_pushable $$)" = "$OUTER" ] && ok "the outer claude is picked" || bad "picked $(claude_pid_pushable $$)"
_inbox_push sala-t-one "text"; rc=$?
[ "$rc" = 4 ] && [ ! -e "$HOME/pushed.log" ] && ok "_inbox_push: exit 4, nothing pushed" || bad "exit $rc, pushed: $(cat "$HOME/pushed.log" 2>/dev/null)"

echo "== a row whose socket is gone does not count"
printf '{"pid":%s,"messagingSocketPath":"%s"}\n' "$INNER" "$HOME/gone.sock" > "$HOME/.claude/sessions/$INNER.json"
[ "$(claude_pid_pushable $$)" = "$OUTER" ] && ok "the outer claude is picked" || bad "picked $(claude_pid_pushable $$)"
rm -f "$HOME/.claude/sessions/$INNER.json"

echo "== pset_tell: a push that finds no socket (exit 4) does not count the items as told"
newset() { local id="$(date +%s)-$RANDOM"; set_create "$id" Provision t-host-a 1 0 1 1 "item=t-host-a|deny-rules|session|$(date +%s)|deny entries|missing" "tell=t-host-a|deny-rules"; echo "$id"; }
A=$(newset); : > "$POSTS"; : > "$SALA_PSET_LOG"
_inbox_push() { return 4; }
SALA_PSET_TARGET=sala-t-one pset_tell "$A"
[ "$(set_count "$A" tell)" = 1 ] && ok "the item is still to be told" || bad "tell left: $(set_vals "$A" tell)"
[ "$(nposts)" = 1 ] && ok "one Slack post" || bad "$(nposts) posts"
grep -q 'NOT delivered' "$SALA_PSET_LOG" && ! grep -q 'posted to Slack instead' "$SALA_PSET_LOG" && ok "the log says not delivered, apart from the Slack-instead line" || bad "log: $(<"$SALA_PSET_LOG")"
SALA_PSET_TARGET=sala-t-one pset_tell "$A"
[ "$(nposts)" = 1 ] && [ "$(set_count "$A" tell)" = 1 ] && ok "asked again: no second post, still open" || bad "posts $(nposts); tell left: $(set_vals "$A" tell)"
_inbox_push() { return 0; }
SALA_PSET_TARGET=sala-t-one pset_tell "$A"
[ "$(set_count "$A" tell)" = 0 ] && [ "$(nposts)" = 1 ] && ok "a push that works tells it, with no further post" || bad "posts $(nposts); tell left: $(set_vals "$A" tell)"

echo "== pset_tell: a session that is not live (exit 2) still counts as told after the post"
A=$(newset); : > "$POSTS"
_inbox_push() { return 2; }
SALA_PSET_TARGET=sala-t-one pset_tell "$A"
[ "$(set_count "$A" tell)" = 0 ] && [ "$(nposts)" = 1 ] && ok "one post, the item told" || bad "posts $(nposts); tell left: $(set_vals "$A" tell)"

[ "$fail" = 0 ] && echo "PASS" || echo "FAILED"
exit "$fail"
