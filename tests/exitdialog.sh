#!/usr/bin/env bash
# The CLI's "Background work is running" dialog, which /exit opens when a session still has a background shell, monitor or subagent
# (2.1.34x draws it with a third choice, "Move to background and exit", and a footer that no longer says "Esc to cancel").
# A relaunch that typed /exit into such a pane and did not read the dialog left the pane on it for over an hour, and the stuck-question
# watch then posted the dialog as a question for the owner. Checked here on fakes only (the compiled fake claude, FAKE_EXIT_DIALOG_3):
#   THE EXIT PATH: a plain relaunch of a pane whose dialog lists a subagent answers it with Esc ("Stay"), so the work and the session
#     go on, and says the exit was cancelled; a dialog that lists scheduled tasks alone is confirmed ("Exit and stop tasks") and the
#     session comes back, as it does for the older dialog.
#   THE STUCK WATCH: a pane left on that dialog is never posted as a question and no board row opens for it; sala answers it itself with
#     Esc once it has stayed past SALA_EXIT_DIALOG_AFTER, and not before; a pane someone is attached to is left alone; an ordinary
#     permission dialog is still posted (the control).
# Isolated HOME, a private tmux server started with -f /dev/null, no real session is touched.
# Usage: bash tests/exitdialog.sh   (exit 0 = pass)
set -u
unset TMUX_PANE XDG_STATE_HOME SALA_SET SALA_SET_SELF SALA_RECYCLE SALA_RETRY_WORKER SALA_NO_RELAUNCH SALA_RESCUE SALA_STUCK_POST SALA_STUCK_CONFIRM SALA_EXIT_DIALOG_AFTER SALA_FLEET_HOSTS
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # short timings, ok/bad/waitfor, tmux_socket_rm, kill_fake_claude
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC XDG_RUNTIME_DIR="$HOME/run"
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects/x" "$HOME/.local/bin" "$HOME/.local/share/tmux/resurrect" "$XDG_RUNTIME_DIR"
touch "$HOME/.claude/salamander-rc.stopped"      # no Remote Control server in the sandbox
mkdir -p "$HOME/.local/share/claude/versions"; cc -o "$HOME/.local/share/claude/versions/9.9.9" "$ROOT/tests/fake-claude.c" || { rm -rf "$HOME"; exit 1; }
ln -s "$HOME/.local/share/claude/versions/9.9.9" "$HOME/.local/bin/claude"
FAKE="$HOME/.local/share/claude/versions/9.9.9"
exec 7< "$HOME"; flock -n 7 || true   # the temp folder is locked while the suite runs (systemd-tmpfiles ageing honours it)
export PATH="$HOME/.local/bin:$PATH" FAKE_LOG="$HOME/fake.log"
POSTS="$HOME/posts.txt"; export SALA_NOTIFY_CMD="cat >> $POSTS"
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_AUTO_UPDATE=off SALA_AUTO_RECYCLE=off SALA_AGENT_CHECK=off SALA_MOD_WAIT=1
export SALA_LIMIT_ALERT=off SALA_LIMIT_RESUME=off SALA_SIGNIN_ALERT=off SALA_SESSION_URL='https://sala.example.test/s/{name}'
export SALA_STUCK_CONFIRM=0 SALA_STUCK_RETRIES=2 SALA_PAUSE_QUIET=1
SALA="$ROOT/bin/salamander"; SOCK="sala-exitdialog-$$"; T="tmux -L $SOCK -f /dev/null"
unset TMUX; export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"
WLOG="$HOME/.claude/salamander-watch.log"; STATE="$HOME/.local/state/salamander/stuck.state"
VIEWER=""   # set while a second private tmux server holds the attached client in one pane (a real pty with its own TERM)
VSOCK="$SOCK-v"
viewer_stop() { command tmux -L "$VSOCK" -f /dev/null kill-server 2>/dev/null; VIEWER=""; }
cleanup() {
    local f; [ -z "$VIEWER" ] || viewer_stop
    for f in "$HOME"/.claude/salamander-retry*.pid; do [ -s "$f" ] && kill "$(<"$f")" 2>/dev/null; done
    $T kill-server 2>/dev/null; tmux_socket_rm; sleep 1
    kill_fake_claude "$FAKE"
    rm -rf "$HOME" 2>/dev/null; true
}; trap cleanup EXIT
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux
. "$ROOT/lib/common.sh"
mkdir -p "$SALA_STATE_DIR"; : > "$POSTS"
mk() {  # <n> <uuid> [tmux new-session options…]: pane sala-test-<n>, 160 columns wide so no dialog line wraps
    local n="$1" u="$2"; shift 2
    $T new-session -d -s "sala-test-$n" -x 160 -y 40 -c "$HOME" -e FAKE_SESSION_ID="$u" -e FAKE_NAME="sala-test-$n" -e FAKE_LOG="$FAKE_LOG" "$@"
    $T send-keys -t "sala-test-$n" claude Enter
}
pane() { tmux display -p -t "sala-test-$1" '#{pane_id}'; }
screen() { tmux capture-pane -p -t "$(pane "$1")" | grep -v '^[[:space:]]*$'; }
starts() { local n; n=$(grep -c "^start $1 " "$FAKE_LOG" 2>/dev/null); echo "${n:-0}"; }
wait_lock() { lock_wait "$SALA_RECYCLE_LOCK" 80; }
sw() { "$SALA" watch --stuck >/dev/null 2>&1; }
at_prompt() { [ "$(screen "$1" | tail -1)" = "❯" ]; }
UA=$(uuid 1); UB=$(uuid 2); UC=$(uuid 3); UD=$(uuid 4); UE=$(uuid 5)
DLGC="$HOME/exit-dialog-c.txt"; DLGD="$HOME/exit-dialog-d.txt"   # the dialog as 2.1.34x draws it, shown as a pane's own screen (FAKE_PROMPT_FILE) for the watch
printf '%s\n' "────────────────────────────────────────────────────────────────" " Background work is running" " The following will stop when you exit:" \
    "   subagent · mend the parser" " ❯ 1. Exit and stop tasks" "   2. Move to background and exit" "   3. Stay" " Enter to confirm" > "$DLGC"; cp "$DLGC" "$DLGD"
PERM="$HOME/permission.txt"
printf '%s\n' "────────────────────────────────────────────────────────────────" " Bash command" "" "   ls /srv" "" " Do you want to proceed?" " ❯ 1. Yes" "   2. No" " Esc to cancel" > "$PERM"

echo "== setup: a holds a subagent (the 2.1.34x dialog), b only scheduled tasks, c and d show the dialog as their screen, e a permission dialog"
mk a "$UA" -e FAKE_EXIT_DIALOG='subagent · mend the parser' -e FAKE_EXIT_DIALOG_3=1
mk b "$UB" -e FAKE_EXIT_DIALOG='scheduled task · daily at 09:00' -e FAKE_EXIT_DIALOG_3=1
mk c "$UC" -e FAKE_PROMPT_FILE="$DLGC"
mk d "$UD" -e FAKE_PROMPT_FILE="$DLGD"
mk e "$UE" -e FAKE_PROMPT_FILE="$PERM"
fake_up sala-test-a sala-test-b sala-test-c sala-test-d sala-test-e || exit 1
waitfor 'screen c | grep -q "Background work is running"' 20 && waitfor 'screen e | grep -q "Do you want to proceed"' 20 && ok "the panes are up, c, d and e on their dialogs" || { bad "setup: c: $(screen c | tail -3); e: $(screen e | tail -3)"; exit 1; }

echo "== the exit path: the subagent dialog is answered with Stay, the scheduled one with Exit"
out=$("$SALA" revive --force --only sala-test-a 2>&1)
grep -q 'sala-test-a:0: background work is running (a shell, monitor or subagent), which /exit would stop — /exit cancelled' <<< "$out" \
    && ok "a: the exit cancelled and said so (the dialog was read without 'Esc to cancel' in its footer)" || bad "a: $out"
waitfor 'at_prompt a' 20 && [ "$(starts "$UA")" = 1 ] && ok "a: the dialog is gone, the prompt is back, the session was not relaunched" || bad "a after the exit: starts $(starts "$UA"); $(screen a | tail -4)"
wait_lock
out=$("$SALA" revive --force --only sala-test-b 2>&1)
waitfor '[ "$(starts "$UB")" = 2 ]' 40 && fake_up sala-test-b && ok "b: scheduled tasks only, 'Exit and stop tasks' confirmed and the session relaunched" || bad "b: starts $(starts "$UB"): $out"
wait_lock
for f in "$HOME"/.claude/salamander-retry*.pid; do [ -s "$f" ] && kill "$(<"$f")" 2>/dev/null; rm -f "$f"; done

echo "== the stuck watch: the dialog is no question for the owner, sala answers it"
posted() { grep -c "sala-test-$1 is waiting for an answer" "$POSTS" 2>/dev/null; }
pane_exit_dialog "$(pane c)" && ok "pane_exit_dialog reads c's screen as the exit dialog" || bad "pane_exit_dialog on c: $(screen c)"
! pane_exit_dialog "$(pane e)" && ok "and a permission dialog is not one" || bad "pane_exit_dialog on e"
export SALA_EXIT_DIALOG_AFTER=3600
sw
[ "$(posted c)" = 0 ] && [ "$(posted d)" = 0 ] && ! grep -q 'Background work' "$POSTS" && ! grep -q 'sala-test-[cd] shows a terminal question' "$WLOG" && ok "first tick: the dialog on c and d is not posted as a question, not logged as one" || bad "posted: $(cat "$POSTS"); log: $(grep stuck "$WLOG")"
[ "$(posted e)" = 1 ] && ok "the control: a permission dialog (e) is posted for the owner, as before" || bad "e not posted: $(cat "$POSTS")"
screen c | grep -q "Background work is running" && ok "inside the grace the dialog is left on screen for the relaunch's own answer" || bad "c answered too early: $(screen c | tail -3)"
sw
screen c | grep -q "Background work is running" && screen d | grep -q "Background work is running" && [ "$(posted e)" = 1 ] && ok "a second tick inside the grace: still left alone, e not posted twice" || bad "second tick: c $(screen c | tail -2); e posted $(posted e) times"
# the fakes show their file again after a key while it exists: it goes now, so a key that reaches a pane ends its dialog
rm -f "$DLGC" "$DLGD"
# a pane someone is attached to is theirs
export SALA_PAUSE_QUIET=3600   # any client attached to the session counts as watching it
# (not `script`: where the caller has no usable TERM, as on a CI runner, tmux attach refuses to start; a pane of another server sets its own)
command tmux -L "$VSOCK" -f /dev/null new-session -d -x 100 -y 30 "env -u TMUX TERM=screen $(command -v tmux) -L $SOCK -f /dev/null attach -r -t sala-test-d; sleep 60" && VIEWER=1
waitfor '[ -n "$(tmux list-clients -F "#{client_session}" | grep -x sala-test-d)" ]' 20 || bad "no client attached to d"
export SALA_EXIT_DIALOG_AFTER=0
sw
waitfor 'at_prompt c' 20 && ok "past the grace: Esc (Stay) sent to c, the dialog gone, the prompt back" || bad "c still on its dialog: $(screen c | tail -4)"
screen d | grep -q "Background work is running" && ok "d: the dialog stays while a client is attached to the pane" || bad "d answered under a watching client: $(screen d | tail -3); clients: $(tmux list-clients -F "#{client_session} #{client_activity}") now $(date +%s)"
tmux detach-client -s sala-test-d 2>/dev/null; viewer_stop
waitfor '[ -z "$(tmux list-clients -F "#{client_session}" | grep -x sala-test-d)" ]' 20
sw
waitfor 'at_prompt d' 20 && ok "d: answered once nobody is attached" || bad "d: $(screen d | tail -3)"
grep -q 'stuck: sala-test-c shows the exit dialog' "$WLOG" && grep -q 'sala-test-c: the exit dialog was still there' "$WLOG" && grep -q 'answered it with Esc (Stay)' "$WLOG" && ok "the log says it saw the dialog and answered it" || bad "log: $(grep stuck "$WLOG")"
! grep -q 'Background work' "$POSTS" && ! grep -q 'terminal-prompt open.*sala-test-[cd]' "$WLOG" && ok "no post and no board row for the dialog, from first sight to answer" || bad "posts: $(cat "$POSTS")"
[ "$(starts "$UC")" = 1 ] && [ "$(starts "$UD")" = 1 ] && ok "c and d are the same sessions, nothing relaunched" || bad "c starts $(starts "$UC"), d $(starts "$UD")"
screen e | grep -q "Do you want to proceed" && ok "e: the permission dialog was not touched" || bad "e was answered: $(screen e | tail -3)"

[ "${fail:-0}" = 0 ] && echo "exitdialog: pass" || { echo "exitdialog: FAIL"; exit 1; }
