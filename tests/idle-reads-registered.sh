#!/usr/bin/env bash
# Which claude a READ of a session's state gets when a pane runs two claudes: an outer launcher claude with no registry row and an inner one
# (its child) that has the row. Checked with two real processes named claude (a copy of bash), synthetic registry rows and tmux stubbed:
#   - claude_pid_registered picks the inner (a row, no socket needed); with no row anywhere, the nearest, as claude_pid_under does;
#   - the readers' own pid lookups (model.sh and lane.sh session_cpid, op.sh op_claude_pid, the retry worker's per-round lookup) get the
#     inner, so is_idle_reason says "idle" instead of "no registry status for pid <outer>";
#   - reboot's pane list, retire and rename (both --dry-run) read the inner;
#   - the sweep, the deferred list and the pane-reading callers are wired to it; the paths that only ask whether a pane runs a claude
#     (close-shell, forget-row) still use claude_pid_under, which still answers the outer.
# Isolated HOME, nothing real: no session, no tmux server.
# Usage: bash tests/idle-reads-registered.sh   (exit 0 = pass)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
exec {HOMELK}< "$HOME" && flock -n "$HOMELK"   # held while the suite runs: tmpfiles ageing leaves the folder alone
NEST="$HOME/nest/claude"
stop_fakes() { local p; for p in /proc/[0-9]*; do [ "$NEST" -ef "$p/exe" ] && kill -9 "${p#/proc/}" 2>/dev/null; done; }
cleanup() {
    stop_fakes
    rm -rf "$HOME" 2>/dev/null; true
}; trap cleanup EXIT
mkdir -p "$HOME/.claude/sessions" "$HOME/nest"
cp "$(command -v bash)" "$NEST"
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_AGENT_CHECK=off
lib_r common.sh
# shellcheck source=/dev/null
. "$LIB_FILE"

printf '%s\n' '"$1" "$2/nest/inner.sh" "$1" "$2" & wait' > "$HOME/nest/outer.sh"
printf '%s\n' 'echo $$ > "$2/inner.pid"; read -r -t 600 _ <> "$2/hang"' > "$HOME/nest/inner.sh"
mkfifo "$HOME/hang"
"$NEST" "$HOME/nest/outer.sh" "$NEST" "$HOME" &
OUTER=$!
waitfor '[ -s "$HOME/inner.pid" ]' 40; INNER=$(<"$HOME/inner.pid")
claude_alive "$OUTER" && claude_alive "$INNER" && [ "$(proc_ppid "$INNER" | tr -d ' ')" = "$OUTER" ] && ok "two processes named claude, the inner under the outer" || bad "setup: outer=$OUTER inner=$INNER"
# the inner has a row (idle since long ago, no messaging socket); the outer has none
printf '{"pid":%s,"sessionId":"s-inner","status":"idle","statusUpdatedAt":1000000000000}\n' "$INNER" > "$HOME/.claude/sessions/$INNER.json"

tmux() { case "$1" in has-session) return 0 ;; list-panes) echo "$$" ;; display) echo "$$" ;; esac; }   # one pane whose shell is this test
tmux_win_t() { echo "$1"; }
# the functions under test, taken from the scripts as they are (the scripts run on load, so they are not sourced)
eval "$(lib_fn model.sh session_cpid | sed 's/^session_cpid/model_session_cpid/')"
eval "$(lib_fn lane.sh session_cpid | sed 's/^session_cpid/lane_session_cpid/')"
eval "$(lib_fn op.sh op_claude_pid)"
eval "$(lib_fn revive.sh _rp)"

echo "== the helper"
[ "$(claude_pid_registered $$)" = "$INNER" ] && ok "claude_pid_registered picks the inner, which has the row" || bad "picked $(claude_pid_registered $$ 2>&1)"
[ "$(claude_pid_under $$)" = "$OUTER" ] && ok "claude_pid_under still answers the outer" || bad "claude_pid_under: $(claude_pid_under $$)"

echo "== the readers get the inner, so the idle check finds a status"
[ "$(model_session_cpid t)" = "$INNER" ] && ok "model.sh session_cpid" || bad "model.sh session_cpid: $(model_session_cpid t 2>&1)"
[ "$(lane_session_cpid t)" = "$INNER" ] && ok "lane.sh session_cpid" || bad "lane.sh session_cpid: $(lane_session_cpid t 2>&1)"
[ "$(op_claude_pid t)" = "$INNER" ] && ok "op.sh op_claude_pid" || bad "op.sh op_claude_pid: $(op_claude_pid t 2>&1)"
[ "$(_rp %1 "$OUTER")" = "$INNER" ] && ok "the retry worker finds the inner by the pane, not by the pid it was queued with" || bad "retry worker: $(_rp %1 "$OUTER" 2>&1)"
[ "$(_rp %1 "$OUTER")" = "$INNER" ] && w=$(is_idle_reason "$(model_session_cpid t)") || w="not run"
case "$w" in *"no registry status"*) bad "idle check on the picked pid: $w" ;; "not run") bad "idle check not run" ;; *) ok "is_idle_reason on the picked pid does not say 'no registry status' (${w:-idle})" ;; esac
case "$(is_idle_reason "$OUTER")" in *"no registry status"*) ok "the outer alone has no registry status (the bug the pick avoids)" ;; *) bad "outer: $(is_idle_reason "$OUTER")" ;; esac

echo "== what a held pane's bullet and its deferred row take"
printf '{"pid":%s,"sessionId":"s-inner","status":"busy","statusUpdatedAt":1000000000000}\n' "$INNER" > "$HOME/.claude/sessions/$INNER.json"
b=$(hold_bullet_sess t "a turn is running")
case "$b" in "t: busy for "*) ok "hold_bullet_sess reads the inner's status, so the bullet has an age" ;; *) bad "bullet: $b" ;; esac
mkdir -p "${SALA_DEFERRED%/*}"; defer_add t "still busy"
[ "$(cut -f4 "$SALA_DEFERRED")" = "$INNER" ] && ok "the deferred row holds the inner's pid" || bad "deferred row pid: $(cut -f4 "$SALA_DEFERRED" 2>&1), inner=$INNER outer=$OUTER"

echo "== no row anywhere: the nearest claude, as before"
rm -f "$HOME/.claude/sessions/$INNER.json"
[ "$(model_session_cpid t)" = "$OUTER" ] && [ "$(_rp %1 "$INNER")" = "$OUTER" ] && ok "the outer is picked" || bad "model: $(model_session_cpid t) retry: $(_rp %1 "$INNER")"
printf '{"pid":%s,"sessionId":"s-inner","status":"idle"}\n' "$INNER" > "$HOME/.claude/sessions/$INNER.json"

echo "== a resume waits on the claude that registers, and answers its dialog"
r=$(resume_dialog_answer() { echo "dialog for $2"; }; resume_wait %1 s-inner 3; echo "rc=$? pid=$RESUMED_PID")
[ "$r" = "dialog for $INNER
rc=0 pid=$INNER" ] && ok "resume_wait returns the inner and watches it for the resume dialog" || bad "resume_wait: ${r//$'\n'/ / } (inner=$INNER outer=$OUTER)"

echo "== adopt reads the registered claude's row"
# shellcheck source=/dev/null
r=$( (set -- sala-test-t; on_fleet_server() { return 0; }; lib_r adopt.sh; . "$LIB_FILE") 2>&1 )
[ "$(sidecar_uuid_for_session sala-test-t)" = s-inner ] && ok "adopt puts the inner's conversation in the pane map" || bad "adopt: $r"

echo "== a draft read with no pid from the caller asks the registered claude's mod"
# the mod's box holds text the screen does not show (the stubbed tmux captures nothing); only the inner claude's mod answers
d=$( mod_request() { MOD_REPLY=""; MOD_WHY="no registry row"; [ "$1" = "$INNER" ] || return 3; MOD_REPLY='{"ok":true,"text":"unsent words"}'; }
     pane_draft %1 )
[ "$d" = "unsent words" ] && ok "pane_draft returns the text in the inner's box" || bad "pane_draft: '$d' (inner=$INNER outer=$OUTER)"

echo "== reboot, retire and rename read the registered claude"
printf '{"pid":%s,"sessionId":"s-inner","status":"idle","statusUpdatedAt":1000000000000,"bridgeSessionId":"b-inner"}\n' "$INNER" > "$HOME/.claude/sessions/$INNER.json"
# one pane, answering in the format each caller asks for; no key is ever sent
pane_tmux() { case "$*" in
    has-session*sala-test-new*) return 1 ;;
    has-session*) return 0 ;;
    list-panes*'#{pane_id}|#{session_name}|#{pane_pid}'*) echo "%1|sala-test-t|$$" ;;
    list-panes*'#{pane_id} #{pane_pid}'*) echo "%1 $$" ;;
    list-panes*) echo "$$" ;;
    display*'#{session_name} #{pane_pid}'*) echo "sala-test-t $$" ;;
    display*) echo "$$" ;;
esac; }
eval "$(lib_fn reboot.sh claude_panes)"
r=$(tmux() { pane_tmux "$@"; }; claude_panes --bridge)
[ "$r" = "%1|sala-test-t|$INNER|s-inner|b-inner" ] && ok "reboot's pane list holds the inner's pid, conversation and claude.ai id" || bad "claude_panes: $r (inner=$INNER outer=$OUTER)"
w=$(is_idle_reason "$(printf '%s' "$r" | cut -d'|' -f3)")
[ -z "$w" ] && ok "so the drain reads the pane as idle" || bad "drain: $w"

# shellcheck source=/dev/null
r=$( (tmux() { pane_tmux "$@"; }; on_fleet_server() { return 0; }; set -- sala-test-t --dry-run --leave-items; lib_r retire.sh; . "$LIB_FILE") 2>&1 )
case "$r" in *"claude pid $INNER in pane %1, conversation s-inner"*) ok "retire takes the inner and its conversation" ;; *) bad "retire: $r" ;; esac
case "$r" in *"would refuse"*) bad "retire refuses: $r" ;; *"would kill tmux session"*) ok "retire passes the idle check without --busy" ;; *) bad "retire stopped early: $r" ;; esac
eval "$(lib_fn retire.sh retire_still_same)"
r=$(tmux() { pane_tmux "$@"; }; other_claude_pids() { :; }; name=sala-test-t pane=%1 panepid=$$ cpid=$INNER uuid=s-inner uuid_reg=s-inner SLEEPING=0 BUSY=0 OWN_TURN=0 OTHERS_BEFORE=" "; retire_still_same; echo "rc=$? $RV_WHY")
[ "$r" = "rc=0 " ] && ok "retire's second look finds the same claude" || bad "retire_still_same: $r"

# shellcheck source=/dev/null
r=$( (tmux() { pane_tmux "$@"; }; on_fleet_server() { return 0; }; set -- sala-test-t sala-test-new --dry-run; lib_r rename.sh; . "$LIB_FILE") 2>&1 )
case "$r" in *"type /rename sala-test-new"*"; idle)"*) ok "rename reads the inner's registry entry and finds the pane idle" ;; *) bad "rename: $r" ;; esac

echo "== who is wired to which"
uses() { lib_r "$1"; grep -v '^ *#' "$LIB_FILE" | grep -c "$2"; }
for f in model.sh lane.sh op.sh watch.sh revive.sh sleep.sh wrapup.sh plugin-reload.sh unpark.sh feedback.sh note.sh box.sh; do
    [ "$(uses $f claude_pid_registered)" -gt 0 ] && ok "$f reads through claude_pid_registered" || bad "$f does not use claude_pid_registered"
done
lib_r revive.sh; grep -qE 'cpid=\$\(claude_pid_registered "\$panepid"\)' "$LIB_FILE" && ok "the revive sweep takes the registered claude" || bad "revive sweep"
lib_r watch.sh; grep -qE 'c=\$\(claude_pid_registered "\$pp"\) \|\|' "$LIB_FILE" && ok "watch's deferred list takes the registered claude" || bad "watch deferred list"
lib_r op.sh; grep -q 'cpid=$(claude_pid_pushable' "$LIB_FILE" && ok "op_push goes to the claude with a socket" || bad "op_push"
for f in retire.sh rename.sh reboot.sh; do
    [ "$(uses $f claude_pid_registered)" -gt 0 ] && ok "$f reads through claude_pid_registered" || bad "$f does not use claude_pid_registered"
done
for f in close-shell.sh forget-row.sh; do
    [ "$(uses $f claude_pid_under)" -gt 0 ] && [ "$(uses $f 'claude_pid_registered\|claude_pid_pushable')" = 0 ] && ok "$f (tests the pane) still uses claude_pid_under" || bad "$f changed"
done

echo "== cleanup stops the fake claudes"
stop_fakes
# a killed process (a zombie too) has no exe to resolve; no `wait` here: it would sit out a fake that was never killed
waitfor '[ ! -e "/proc/$OUTER/exe" ] && [ ! -e "/proc/$INNER/exe" ]' 10 && ok "both are gone" || bad "still running: outer=$OUTER inner=$INNER"

[ "$fail" = 0 ] && echo "PASS" || echo "FAILED"
exit "$fail"
