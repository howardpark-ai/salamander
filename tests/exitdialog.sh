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
#   THE SELF-HEAL (lib/stuck.sh sq_heal; the last part): two more dialogs the watch answers from the screen and never posts: the resume
#     menu ("This session is Nh old and N k tokens", the choice that resumes the full session) and the "Select model" picker (Esc, with
#     no `sala op model` for the session pending). Matchers on captured screens: the exact dialog gets its key; reworded or quoted
#     lookalikes, the title typed into the prompt, a menu with no cursor or footer, and the folder-trust dialog get none; a pending
#     operation or a held recycle lock holds the picker back. Then staged through `watch --stuck`: the first sight is only logged, the
#     key arrives past SALA_HEAL_AFTER, a pane in copy mode is taken out first, an attached pane is left alone, two keys at most, the
#     log names the dialog and the pane (no screen text), nothing is posted, and the instant alert stays quiet for them.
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


echo "== the self-heal (lib/stuck.sh sq_heal): the resume menu and the model picker are answered from the screen, never posted"
. "$ROOT/lib/stuck.sh"
for s in $($T list-sessions -F '#{session_name}' 2>/dev/null); do $T kill-session -t "$s" 2>/dev/null; done   # the panes of the cases above
kill_fake_claude "$FAKE"; rm -f "$STATE" "$HOME"/dlg-*.txt; : > "$POSTS"; : > "$WLOG"
export SALA_STARTUP_ANSWER_WAIT=1; unset SALA_HEAL_AFTER
mkdir -p "$SALA_STATE_DIR/ops" "$SALA_LOG_DIR"
# ── the captured screens ────────────────────────────────────────────────────────────────────────────────────────────────────────
RULE=$(printf '─%.0s' $(seq 1 70))
resume_menu() {  # <cursor row 1-3|none> [title] [footer] — the resume menu as the CLI draws it
    local c="${1:-1}" r1="  1. Resume from summary (instant, recommended)" r2="  2. Resume full session as-is" r3="  3. Don't ask again"
    case "$c" in 1) r1="❯${r1:1}";; 2) r2="❯${r2:1}";; 3) r3="❯${r3:1}";; esac
    printf '%s\n' "  ${2:-This session is 6h 47m old and 165.4k tokens.}" "" "  Resuming the full session will use a large share of your usage limit." "" "$r1" "$r2" "$r3" "" "${3-  Enter to confirm · Esc to cancel}"
}
picker() {  # [footer] — the model picker, 2.1.34x
    printf '%s\n' "$RULE" "  Select model" "  Your pick is the default for new sessions. For other models, use --model." "" "    1. Default       Use the default model (currently Opus 5.5)" \
        "  ❯ 2. Sonnet 5.5 ✔  Custom Sonnet model (custom)" "    3. Opus 5.5      Custom Opus model (custom)" "" "  ${1-s to use this session only · Enter to save · Esc to cancel}"
}
TRUST=$(printf '%s\n' "$RULE" "  Do you trust the files in this folder?" "" "  ~/work/beta-dev" "" "  ❯ 1. Yes, proceed" "    2. No, exit" "" "  Enter to confirm · Esc to cancel")
COMPOSER=$(printf '%s\n' "$RULE" "❯ " "$RULE" "  ? for shortcuts")
shows() {  # <text> → pane "scr" showing that text
    # scr is the only session otherwise, and killing the last session ends the server: the next new-session then races its exit
    # ("server exited unexpectedly") and the pane never appears. A keeper session holds the server up; the create is retried anyway.
    $T has-session -t keep 2>/dev/null || $T new-session -d -s keep -x 100 -y 40 "exec sleep 600" 2>/dev/null
    $T kill-session -t scr 2>/dev/null; printf '%s\n' "$1" > "$HOME/scr.txt"
    waitfor '$T has-session -t scr 2>/dev/null || $T new-session -d -s scr -x 100 -y 40 "cat \"$HOME/scr.txt\"; exec sleep 60" 2>/dev/null' 20
    waitfor '[ -n "$($T capture-pane -p -t scr 2>/dev/null | tr -d " \n")" ]' 10
}
key() { sq_heal_key alpha scr "$1"; }   # <kind> → the key, or nothing
echo "== the matchers: the exact dialogs"
shows "$(resume_menu 2)"; [ "$(key resume)" = Enter ] && ok "resume menu, cursor on the full session: Enter" || bad "cursor on full: '$(key resume)'"
shows "$(resume_menu 1)"; [ "$(key resume)" = 2 ] && ok "resume menu, cursor on the summary: the full row's number" || bad "cursor on summary: '$(key resume)'"
shows "$(resume_menu 3)"; [ "$(key resume)" = 2 ] && ok "resume menu, cursor on Don't ask again: the full row's number" || bad "cursor on row 3: '$(key resume)'"
shows "$(printf '%s\n' "$RULE" "  Resume this conversation?" "" "  ❯ 1. Resume" "    2. Start a new conversation" "" "  enter to confirm · esc to resume")"
[ "$(key resume)" = Enter ] && ok "the older \"Resume this conversation?\" dialog: Enter (resume_wait's own rule)" || bad "older dialog: '$(key resume)'"
shows "$(picker)"; [ "$(key picker)" = Escape ] && ok "model picker, no pending operation: Escape" || bad "picker: '$(key picker)'"
shows "$(picker 'Enter to confirm · Esc to cancel')"; [ "$(key picker)" = Escape ] && ok "the picker with the older footer: Escape" || bad "old footer: '$(key picker)'"
shows "$(resume_menu 1)"; [ -z "$(key picker)" ] && ok "the resume menu is not the picker" || bad "menu read as picker"
shows "$(picker)"; [ -z "$(key resume)" ] && ok "the picker is not the resume menu" || bad "picker read as menu"
shows "$(resume_menu 1 | sed 's/^/│ /; s/$/ │/')"; [ "$(key resume)" = 2 ] && ok "the menu inside a box (side bars) still reads" || bad "boxed menu: '$(key resume)'"

echo "== the matchers: lookalikes get no key"
for c in \
    "RW_TITLE|$(resume_menu 1 '  This session is long.')|a reworded title" \
    "NO_FOOT|$(resume_menu 1 '' '')|no footer" \
    "BAD_FOOT|$(resume_menu 1 '' '  Press a number to choose')|another footer" \
    "NO_CURSOR|$(resume_menu none)|no cursor on any row" \
    "QUOTED|$(resume_menu 1)
$COMPOSER|the menu's text above the input box" \
    "TYPED|$(printf '%s\n' '● Fine.' "$RULE" '❯ This session is 6h 47m old and 165.4k tokens.' "$RULE" '  ? for shortcuts')|the title typed into the prompt" \
    "ONE_ROW|$(printf '%s\n' '  This session is 6h 47m old and 165.4k tokens.' '' '  ❯ 1. Resume from summary (instant, recommended)' '' '  Enter to confirm · Esc to cancel')|no full-resume row" \
    "RENAMED|$(printf '%s\n' '  This session is 6h 47m old and 165.4k tokens.' '' '  ❯ 1. Resume from summary (instant)' '    2. Resume everything' '' '  Enter to confirm · Esc to cancel')|a renamed row" \
    "TRUST|$TRUST|the folder-trust dialog"; do
    txt=${c#*|}; why=${txt##*|}; txt=${txt%|*}
    shows "$txt"; [ -z "$(key resume)" ] && ok "resume: no key for $why" || bad "resume: keyed for $why: '$(key resume)'"
done
for c in \
    "NO_FOOT|$(picker '')|no footer" \
    "BAD_FOOT|$(picker 'Press a number to choose')|another footer" \
    "QUOTED|$(picker)
$COMPOSER|the picker's text above the input box" \
    "TYPED|$(printf '%s\n' '● Fine.' "$RULE" '❯ Select model' "$RULE" '  ? for shortcuts')|the title typed into the prompt" \
    "ONE_ROW|$(printf '%s\n' '  Select model' '' '  ❯ 1. Default' '' '  Enter to save · Esc to cancel')|one row only" \
    "SWITCH|$(printf '%s\n' '  Switch model?' '' '  ❯ 1. Yes, switch' '    2. No, keep the current model' '' '  Enter to confirm · Esc to cancel')|the Switch model? dialog" \
    "TRUST|$TRUST|the folder-trust dialog"; do
    txt=${c#*|}; why=${txt##*|}; txt=${txt%|*}
    shows "$txt"; [ -z "$(key picker)" ] && ok "picker: no key for $why" || bad "picker: keyed for $why: '$(key picker)'"
done
echo "== the matchers: the dialog must fill the tail (a quote above another dialog gets no key)"
PERM=$(printf '%s\n' "$RULE" " Bash command" "   rm -rf build/cache" "" " Do you want to proceed?" " ❯ 1. Yes" "   2. Yes, and don't ask again for rm commands in /work/alpha" "   3. No" "" " Enter to select · Esc to cancel")
QUOTE_RESUME=$(printf '%s\n' '● The tool printed this:' '' '    This session is 6h 47m old and 165.4k tokens.' '' '      1. Resume from summary (instant, recommended)' '      2. Resume full session as-is' '      3. Dont ask again' '' '    Enter to select · Esc to cancel' '')
QUOTE_PICK=$(printf '%s\n' '● The tool printed this:' '' '    Select model' '' '      1. Default' '      2. Sonnet 5.5' '' '    Esc to cancel' '')
SHORT=$(printf '%s\n' "$RULE" " Edit file" "" " Apply this change?" " ❯ 1. Yes" "   2. No" "" " Esc to cancel")
shows "$QUOTE_RESUME
$PERM"; [ -z "$(key resume)" ] && ok "resume: no key for its quote above a permission dialog" || bad "resume quote over permission: '$(key resume)'"
shows "$QUOTE_PICK
$PERM"; [ -z "$(key picker)" ] && ok "picker: no key for its quote above a permission dialog" || bad "picker quote over permission: '$(key picker)'"
shows "$QUOTE_PICK
$SHORT"; [ -z "$(key picker)" ] && ok "picker: no key for its quote above a dialog that ends in Esc to cancel" || bad "picker quote over short dialog: '$(key picker)'"
shows "$(printf '%s\n' '    Select model' '')
$PERM"; [ -z "$(key picker)" ] && ok "picker: no key for the bare title quoted above a permission dialog" || bad "bare title over permission: '$(key picker)'"
shows "$(printf '%s\n' '    This session is 6h 47m old and 165.4k tokens.' '')
$PERM"; [ -z "$(key resume)" ] && ok "resume: no key for the bare title quoted above a permission dialog" || bad "bare resume title over permission: '$(key resume)'"
shows "$(printf '%s\n' "${QUOTE_RESUME}" '' '' '' ''; printf '%s\n' "$PERM")"; [ -z "$(key resume)" ] && ok "resume: extra blank lines between the quote and the dialog change nothing" || bad "resume quote, blanks: '$(key resume)'"
shows "$(printf '%s\n' "${QUOTE_PICK}" '' '' '' ''; printf '%s\n' "$SHORT")"; [ -z "$(key picker)" ] && ok "picker: extra blank lines between the quote and the dialog change nothing" || bad "picker quote, blanks: '$(key picker)'"
shows "$QUOTE_RESUME
$(resume_menu 2)"; [ "$(key resume)" = Enter ] && ok "resume: the real menu under a quote of itself is still answered" || bad "real menu under quote: '$(key resume)'"
shows "$QUOTE_PICK
$(picker)"; [ "$(key picker)" = Escape ] && ok "picker: the real picker under a quote of itself is still answered" || bad "real picker under quote: '$(key picker)'"
shows "$(printf '%s\n' '● Done.' '')
$(resume_menu 1)"; [ "$(key resume)" = 2 ] && ok "resume: the real menu with conversation above it is still answered" || bad "real menu: '$(key resume)'"
shows "$(printf '%s\n' '● Done.' '')
$(picker)"; [ "$(key picker)" = Escape ] && ok "picker: the real picker with conversation above it is still answered" || bad "real picker: '$(key picker)'"
shows "$QUOTE_RESUME
$PERM"; [ -z "$(sq_heal_kind alpha scr)" ] && ok "kind: a quote above a permission dialog is neither dialog (so it is still posted)" || bad "kind: '$(sq_heal_kind alpha scr)'"
shows "$(resume_menu 1)"; $T copy-mode -t scr; [ "$(key resume)" = 2 ] && ok "a pane in copy mode reads as its screen (the answer takes it out first)" || bad "copy mode read: '$(key resume)'"

echo "== the matchers: a pending model operation"
op() {  # <id> <state> <session> — a model operation's marker, as op.sh writes one
    printf '%s\n' "id=$1" "verb=model" "arg=$3" "arg=opus" "state=$2" > "$SALA_STATE_DIR/ops/$1.op"
}
shows "$(picker)"
[ "$(key picker)" = Escape ] && ok "no marker: answered" || bad "no marker: '$(key picker)'"
op 100-1 queued alpha;  [ -z "$(key picker)" ] && ok "queued for the session: no key" || bad "queued: keyed"; rm -f "$SALA_STATE_DIR/ops/100-1.op"
op 100-2 running alpha; [ -z "$(key picker)" ] && ok "running for the session: no key" || bad "running: keyed"; rm -f "$SALA_STATE_DIR/ops/100-2.op"
op 100-3 waiting alpha; [ -z "$(key picker)" ] && ok "waiting for the session: no key" || bad "waiting: keyed"; rm -f "$SALA_STATE_DIR/ops/100-3.op"
printf '%s\n' "id=100-4" "verb=model" "arg=opus" "arg=--effort" "arg=high" "arg=beta-dev" "arg=alpha" "state=queued" > "$SALA_STATE_DIR/ops/100-4.op"
[ -z "$(key picker)" ] && ok "a batch that names the session among others: no key" || bad "batch: keyed"; rm -f "$SALA_STATE_DIR/ops/100-4.op"
op 100-5 queued beta-dev; [ "$(key picker)" = Escape ] && ok "an operation of another session does not hold it back" || bad "other session: '$(key picker)'"; rm -f "$SALA_STATE_DIR/ops/100-5.op"
op 100-6 done alpha;      [ "$(key picker)" = Escape ] && ok "an ended operation does not hold it back" || bad "done: '$(key picker)'"; rm -f "$SALA_STATE_DIR/ops/100-6.op"
printf '%s\n' "id=100-7" "verb=recycle" "arg=alpha" "state=queued" > "$SALA_STATE_DIR/ops/100-7.op"
[ "$(key picker)" = Escape ] && ok "an operation of another verb does not hold it back" || bad "recycle op: '$(key picker)'"; rm -f "$SALA_STATE_DIR/ops/100-7.op"
exec 9>>"$SALA_RECYCLE_LOCK"; flock -n 9
[ -z "$(key picker)" ] && ok "a held recycle lock (a relaunch or a hand-run \`sala model\`): no key" || bad "lock held: keyed"
exec 9>&-
[ "$(key picker)" = Escape ] && ok "the lock released: answered again" || bad "lock released: '$(key picker)'"
$T kill-session -t scr 2>/dev/null

# ── the staged check through the real tick ──────────────────────────────────────────────────────────────────────────────────────
mkd() {  # <n> <uuid> <dialog file> <key log> [tmux new-session options…]: pane sala-test-<n> whose fake claude shows the file and logs its key
    local n="$1" u="$2" f="$3" kl="$4"; shift 4
    $T new-session -d -s "sala-test-$n" -x 160 -y 40 -c "$HOME" -e FAKE_SESSION_ID="$u" -e FAKE_NAME="sala-test-$n" -e FAKE_LOG="$FAKE_LOG" \
        -e FAKE_PROMPT_FILE="$f" -e FAKE_PROMPT_KEY_LOG="$kl" "$@"
    $T send-keys -t "sala-test-$n" claude Enter
}
hkeys() { tr '\n' ' ' < "$HOME/keys-$1.txt" 2>/dev/null; }
for n in a b c d e f g; do : > "$HOME/keys-$n.txt"; done
resume_menu 1 > "$HOME/dlg-a.txt"                       # a: the menu, cursor on the summary
picker > "$HOME/dlg-b.txt"                              # b: the picker, nothing pending
picker > "$HOME/dlg-c.txt"                              # c: the picker, a model operation for it is queued
printf '%s\n' "$RULE" " Bash command" "" "   ls /srv" "" " Do you want to proceed?" " ❯ 1. Yes" "   2. No" " Esc to cancel" > "$HOME/dlg-d.txt"   # d: the control
resume_menu 1 > "$HOME/dlg-e.txt"                       # e: the menu, in copy mode when the tick answers
resume_menu 1 > "$HOME/dlg-f.txt"                       # f: a menu that comes back after every key (two keys do not clear it)
printf '%s\n' "$TRUST" > "$HOME/dlg-g.txt"              # g: the folder-trust dialog (never answered)
echo "== staged: the panes show the dialogs"
UA=$(uuid 1); UB=$(uuid 2); UC=$(uuid 3); UD=$(uuid 4); UE=$(uuid 5); UF=$(uuid 6); UG=$(uuid 7)
mkd a "$UA" "$HOME/dlg-a.txt" "$HOME/keys-a.txt" -e FAKE_PROMPT_ONCE=1
mkd b "$UB" "$HOME/dlg-b.txt" "$HOME/keys-b.txt" -e FAKE_PROMPT_ONCE=1
mkd c "$UC" "$HOME/dlg-c.txt" "$HOME/keys-c.txt" -e FAKE_PROMPT_ONCE=1
mkd d "$UD" "$HOME/dlg-d.txt" "$HOME/keys-d.txt" -e FAKE_PROMPT_ONCE=1
mkd e "$UE" "$HOME/dlg-e.txt" "$HOME/keys-e.txt" -e FAKE_PROMPT_ONCE=1
mkd f "$UF" "$HOME/dlg-f.txt" "$HOME/keys-f.txt"
mkd g "$UG" "$HOME/dlg-g.txt" "$HOME/keys-g.txt" -e FAKE_PROMPT_ONCE=1
fake_up sala-test-a sala-test-b sala-test-c sala-test-d sala-test-e sala-test-f sala-test-g
for n in a b c d e f g; do waitfor "screen $n | grep -q ." 20; done
op 200-1 queued sala-test-c
$T copy-mode -t "$(pane e)"; [ "$(tmux display -p -t "$(pane e)" '#{pane_in_mode}')" = 1 ] && ok "e is in copy mode" || bad "e is not in copy mode"
PA=$(pane a); PB=$(pane b); PE=$(pane e); PF=$(pane f)

echo "== staged: the first tick only looks, the second answers"
export SALA_HEAL_AFTER=3600
sw
[ -z "$(hkeys a)$(hkeys b)$(hkeys c)$(hkeys e)$(hkeys f)$(hkeys g)" ] && ok "no key at the first tick" || bad "keys at the first tick: a '$(hkeys a)' b '$(hkeys b)' e '$(hkeys e)' f '$(hkeys f)'"
[ "$(posted a)$(posted b)$(posted e)$(posted f)" = 0000 ] && ok "a, b, e and f are not posted" || bad "posted: $(cat "$POSTS")"
[ "$(posted c)" = 1 ] && [ "$(posted d)" = 1 ] && [ "$(posted g)" = 1 ] && ok "the controls are posted at once: the picker with a pending operation (c), a permission dialog (d), the trust dialog (g)" || bad "posted: c $(posted c) d $(posted d) g $(posted g)"
grep -q "sala-test-a shows the resume dialog in pane $PA" "$WLOG" && grep -q "sala-test-b shows the model picker in pane $PB" "$WLOG" && ok "the log says it saw them, with the pane" || bad "log: $(grep stuck "$WLOG")"
sw
[ -z "$(hkeys a)$(hkeys b)" ] && ok "inside SALA_HEAL_AFTER: still no key" || bad "keys inside the grace: a '$(hkeys a)' b '$(hkeys b)'"

echo "== staged: past SALA_HEAL_AFTER the key arrives"
export SALA_HEAL_AFTER=0
: > "$POSTS"
# someone attached to f's session: left alone (the viewer's pane is a pty of a second private server)
command tmux -L "$VSOCK" -f /dev/null new-session -d -x 100 -y 30 "env -u TMUX TERM=screen $(command -v tmux) -L $SOCK -f /dev/null attach -r -t sala-test-f; sleep 60" && VIEWER=1
waitfor '[ -n "$(tmux list-clients -F x -t sala-test-f 2>/dev/null)" ]' 20 || bad "the viewer did not attach"
export SALA_PAUSE_QUIET=3600
sw
[ "$(hkeys a)" = "2 " ] && ok "a (menu, cursor on the summary): the full row's number reached the pane" || bad "keys a: '$(hkeys a)'"
[ "$(hkeys b)" = "esc " ] && ok "b (picker): Esc reached the pane" || bad "keys b: '$(hkeys b)'"
[ "$(hkeys e)" = "2 " ] && ok "e (copy mode): the key reached the pane" || bad "keys e: '$(hkeys e)'"
[ "$(tmux display -p -t "$PE" '#{pane_in_mode}')" = 0 ] && ok "e was taken out of copy mode first" || bad "e is still in copy mode"
[ -z "$(hkeys c)" ] && [ -z "$(hkeys d)" ] && [ -z "$(hkeys g)" ] && ok "c (pending operation), d (permission dialog) and g (trust dialog): no key" || bad "keys c '$(hkeys c)' d '$(hkeys d)' g '$(hkeys g)'"
[ -z "$(hkeys f)" ] && ok "f (someone attached): left alone" || bad "keys f: '$(hkeys f)'"
[ "$(posted a)$(posted b)$(posted e)" = 000 ] && ok "nothing was posted for a, b or e" || bad "posted: $(cat "$POSTS")"
for n in a b e; do grep -q "sala-test-$n: answered the .* in pane $(pane $n) with " "$WLOG" && ok "the log names the answer of $n" || bad "no answer line for $n: $(grep stuck "$WLOG" | tail -5)"; done
grep -q "sala-test-a: answered the resume dialog in pane $PA with the full resume" "$WLOG" && grep -q "sala-test-b: answered the model picker in pane $PB with Esc" "$WLOG" && ok "the lines name the dialog kind" || bad "kinds: $(grep answered "$WLOG")"
! grep -E 'answered the' "$WLOG" | grep -qE '165|usage limit|Sonnet|Select model|6h' && ok "the answer lines carry no screen text" || bad "screen text in the log: $(grep answered "$WLOG")"
! grep -q "sala-test-[abe] shows a terminal question" "$WLOG" && ok "no \"shows a terminal question\" line for them" || bad "logged as a question"
sw
[ "$(hkeys a)" = "2 " ] && [ "$(hkeys b)" = "esc " ] && ok "a later tick sends nothing more" || bad "keys after another tick: a '$(hkeys a)' b '$(hkeys b)'"
viewer_stop
export SALA_PAUSE_QUIET=1
sleep 2; sw
[ "$(hkeys f)" = "2 2 " ] && ok "f (no longer watched; the menu comes back after a key): two keys, never a third" || bad "keys f: '$(hkeys f)'"
[ "$(posted f)" = 1 ] && grep -q "sala-test-f: the resume dialog in pane $PF was still showing after 2 keys" "$WLOG" && ok "f is posted for the owner and the log says why" || bad "f: posted $(posted f); $(grep 'sala-test-f' "$WLOG" | tail -3)"
sw; sw
[ "$(hkeys f)" = "2 2 " ] && ok "later ticks send f nothing" || bad "keys f after more ticks: '$(hkeys f)'"
[ -z "$(hkeys c)$(hkeys d)$(hkeys g)" ] && ok "c, d and g never got a key" || bad "keys c '$(hkeys c)' d '$(hkeys d)' g '$(hkeys g)'"

echo "== observed (staged): keys the panes received, and the watch log's stuck lines"
for n in a b c d e f g; do echo "   keys $n: $(hkeys $n)"; done
grep 'stuck:' "$WLOG" | sed 's/^\[[^]]*\] //' | sed 's/^/   log: /'
echo "== the instant alert"
picker > "$HOME/dlg-h.txt"; resume_menu 1 > "$HOME/dlg-i.txt"; : > "$HOME/keys-h.txt"; : > "$HOME/keys-i.txt"
mkd h "$(uuid 8)" "$HOME/dlg-h.txt" "$HOME/keys-h.txt" -e FAKE_PROMPT_ONCE=1; mkd i "$(uuid 9)" "$HOME/dlg-i.txt" "$HOME/keys-i.txt" -e FAKE_PROMPT_ONCE=1
fake_up sala-test-h sala-test-i; waitfor 'screen h | grep -q . && screen i | grep -q .' 20
r=$(sq_instant sala-test-h "$(pane h)" 1 permission_prompt "" 1); [ -z "$r" ] && ok "sq_instant: nothing for a picker (the tick's to answer)" || bad "sq_instant on h: $r"
r=$(sq_instant sala-test-i "$(pane i)" 1 permission_prompt "" 1); [ -z "$r" ] && ok "sq_instant: nothing for the resume menu" || bad "sq_instant on i: $r"
r=$(sq_instant sala-test-c "$(pane c)" 1 permission_prompt "" 1); [ -n "$r" ] && ok "sq_instant: speaks for the picker with a pending operation" || bad "sq_instant on c said nothing"
r=$(sq_instant sala-test-d "$(pane d)" 1 permission_prompt "" 1); [ -n "$r" ] && ok "sq_instant: speaks for a permission dialog" || bad "sq_instant on d said nothing"
[ -z "$(hkeys h)$(hkeys i)" ] && ok "the instant alert sent no key" || bad "keys: h '$(hkeys h)' i '$(hkeys i)'"
rm -f "$HOME"/dlg-*.txt

[ "${fail:-0}" = 0 ] && echo "exitdialog: pass" || { echo "exitdialog: FAIL"; exit 1; }
