#!/usr/bin/env bash
# THE PAUSE (lib/common.sh "THE PAUSE", lib/revive.sh pause_try, lib/watch.sh pause_watch_due, lib/pauseinfo.py, lib/note.sh):
# a relaunch that has waited SALA_PAUSE_AFTER seconds (default 60) for a busy pane cuts the turn by stopping the claude by its pid,
# with no key in the pane (an Escape is recorded as the user stopping the work), relaunches the session through the ordinary path and
# leaves it a note, written by the relaunch, saying what it was doing. Checked here with a short SALA_PAUSE_AFTER (6 s) and a fake
# claude that logs a SIGTERM ("term") and every Escape it takes ("esc", FAKE_ESC_IDLE) and that shows the CLI's "esc to interrupt"
# hint under its composer (FAKE_FOOTER):
#   - what counts as a running turn: the hint below the input box (cut short in a narrow pane; never the scrollback's or the agent list's
#     words), or the mod's busy probe naming the main loop; a busy row alone does not. A row held busy by a background subagent gets a stop notice first, then
#     nothing is cut: the exit stops the subagent and the pane is relaunched with a note (the pause marker says tasks=1); a turn that starts
#     again is never typed into;
#   - the knobs: SALA_PAUSE_AFTER (seconds; 0/off/no = the old wait; junk = the default 60), SALA_PAUSE_SCOPE (all | background | off), the
#     clock (starts on the first pass, restarts when the pane was last seen held longer ago than SALA_PAUSE_GAP, stops when the pane is free);
#   - before the deadline: nothing is sent, the pane waits as before, its stackshot inbox is held; at the deadline: the claude stopped by
#     its pid right before the relaunch (no Escape, no /exit), the pane relaunched (same conversation), the held inbox released, the note
#     written for the session and handed over after the resume, the row and the set say "paused at …";
#   - who is never paused: a pane with unsent text, a session in SALA_NO_PAUSE, the pane the recycle runs from;
#   - a pause that does not take (here: a claude that is the pane's own process, with no shell to come back to): nothing is sent or stopped, the clock KEEPS running,
#     the failed try is recorded (pause/<id>.failed) and the pause is tried again after SALA_PAUSE_RETRY s, by the sweep and by watch alike, and
#     after SALA_PAUSE_TRIES failed tries every SALA_PAUSE_AFTER s; a pane found free clears the record;
#   - the cut happens only at the exit: until then the claude runs on, only the run that marked it reads it as free, and a mark that is
#     given up, or refused at the last look (unsent text), leaves the claude alone; a turn that ended on its own meanwhile is exited as
#     idle, with no word of a cut in the note; the sdk lane's CLI is never stopped;
#   - the deferred-pane bullet: made again from the pane for every post (its age is the pause clock's when that is longer than the registry's),
#     and it says when the pause comes (and that it is being retried once that time has passed);
#   - off keeps the old wait; scope off and background (no back-agent role here) keep a front agent waiting; the dry run says what it would do;
#   - lib/pauseinfo.py: the descriptions of the calls in flight and the last line, never a command or a result; the inbox's sender and first line;
#   - a deferred pane (watch) is paused the same way, once its clock runs out;
#   - a paused pane's /exit goes by keys at once, never through the mod (which refuses while background work is in flight),
#     while an unpaused pane's still goes through the mod; a later relaunch of a pane that was paused earlier never says "paused".
# Slack stubbed to a file; isolated HOME, a private tmux socket, the compiled fake claude (tests/fake-claude.c). Usage: bash tests/pause.sh
# (exit 0 = pass; ~2 min)
set -u
unset TMUX_PANE XDG_STATE_HOME SALA_SET SALA_SET_SELF SALA_POST_RECYCLE_CMD SALA_RECYCLE SALA_RETRY_WORKER SALA_NO_RELAUNCH SALA_SKIP_PANE SALA_NO_PAUSE SALA_NO_PAUSE_PANE
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # short timings, ok/bad/waitfor, tmux_socket_rm
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
as_op_unit
HOLD_A=anchor   # the inbox hold folder is named from two words, so the literal path is not in this file
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects/x" "$HOME/.local/bin" "$HOME/.local/share/tmux/resurrect" "$HOME/.local/state/stackshot/${HOLD_A}-hub" "$HOME/.local/state/stackshot/inbox/msg" "$HOME/.local/state/stackshot/inbox/hub"
touch "$HOME/.claude/salamander-rc.stopped"      # no Remote Control server in the sandbox
mkdir -p "$HOME/.local/share/claude/versions"; cc -o "$HOME/.local/share/claude/versions/9.9.9" "$ROOT/tests/fake-claude.c" || { rm -rf "$HOME"; exit 1; }   # the temp HOME goes with this exit (an EXIT trap may not exist yet here)
ln -s "$HOME/.local/share/claude/versions/9.9.9" "$HOME/.local/bin/claude"
printf '#!/bin/sh\necho "$*" >> "%s/systemd-run.txt"\n' "$HOME" > "$HOME/.local/bin/systemd-run"; chmod +x "$HOME/.local/bin/systemd-run"   # watch launches nothing
export PATH="$HOME/.local/bin:$PATH" FAKE_LOG="$HOME/fake.log" FAKE_SOCK_LOG="$HOME/sock.log" FAKE_TYPED_LOG="$HOME/typed.log"
POSTS="$HOME/posts.txt"; export SALA_NOTIFY_CMD="{ cat; echo '%%'; } >> $POSTS"
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_AUTO_UPDATE=off SALA_AUTO_RECYCLE=off SALA_AGENT_CHECK=off SALA_MOD_WAIT=1
export SALA_STOP_NOTICE=off SALA_PAUSE_SCOPE=all SALA_PAUSE_AFTER=6 SALA_IDLE_SETTLE=2 SALA_PAUSE_QUIET=0 SALA_PAUSE_RETRY=10 SALA_PAUSE_TRIES=2   # the production values are 60, 20, 10, 120, 120 and 5
export SALA_DEFERRED_TRY=1   # a direct `revive --only` that skips a busy pane starts no retry worker of its own: the passes are the test's, and the retry worker is started by hand where it is checked
SALA="$ROOT/bin/salamander"; SOCK="sala-pause-$$"; T="tmux -L $SOCK -f /dev/null"; WLOG="$HOME/.claude/salamander-watch.log"
unset TMUX; export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"
cleanup() {
    local p f; for f in "$HOME"/.claude/salamander-retry*.pid; do [ -s "$f" ] && kill "$(<"$f")" 2>/dev/null; done   # a retry worker this suite started, by its pid file
    $T kill-server 2>/dev/null; tmux_socket_rm; sleep 1
    for e in /proc/[0-9]*/exe; do [ "$HOME/.local/share/claude/versions/9.9.9" -ef "$e" ] 2>/dev/null && { p=${e#/proc/}; kill -9 "${p%/exe}" 2>/dev/null; }; done   # by pid, found by exe: only our own fake binary, never by name
    rm -rf "$HOME" 2>/dev/null; true
}; trap cleanup EXIT
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux
. "$ROOT/lib/common.sh"
PD="$SALA_STATE_DIR/pause"; NOTES="$SALA_LOG_DIR/salamander-notes.tsv"; HM="$SALA_INBOX_HOLD_DIR/held-msg.txt"
wait_lock() { lock_wait "$SALA_RECYCLE_LOCK" 80; }
mk() { local n="$1" u="$2"; shift 2; $T new-session -d -s "sala-test-$n" -c "$HOME" -e FAKE_SESSION_ID="$u" -e FAKE_NAME="sala-test-$n" -e FAKE_LOG="$FAKE_LOG" -e FAKE_SOCK_LOG="$FAKE_SOCK_LOG" -e FAKE_TYPED_LOG="$FAKE_TYPED_LOG" -e FAKE_FOOTER="${FOOT-  esc to interrupt}" "$@"; $T send-keys -t "sala-test-$n" 'claude' Enter; }   # FOOT=<rows> mk …: other rows under the composer
busy() { set_reg_status "$(cpid "$1")" busy; }
escs() { local n; n=$(grep -c "^esc $1 " "$FAKE_LOG" 2>/dev/null); echo "${n:-0}"; }       # <uuid> → the Escapes the fake took while busy
terms() { local n; n=$(grep -c "^term $1 " "$FAKE_LOG" 2>/dev/null); echo "${n:-0}"; }     # <uuid> → the SIGTERMs the fake took
untouched() { [ "$(escs "$1")" = 0 ] && [ "$(terms "$1")" = 0 ]; }                        # <uuid> → neither a key nor a signal
mkown() { local n="$1" u="$2"; $T new-session -d -s "sala-test-$n" -c "$HOME" -e FAKE_SESSION_ID="$u" -e FAKE_NAME="sala-test-$n" -e FAKE_LOG="$FAKE_LOG" -e FAKE_SOCK_LOG="$FAKE_SOCK_LOG" -e FAKE_TYPED_LOG="$FAKE_TYPED_LOG" -e FAKE_FOOTER="  esc to interrupt" -e FAKE_ESC_IDLE=1 "$HOME/.local/bin/claude"; }   # the claude is the pane's own process: a running turn that cannot be cut
typed() { local n; n=$(grep -c "^$1 $2\$" "$FAKE_TYPED_LOG" 2>/dev/null); echo "${n:-0}"; }   # <uuid> <line> → times that line was typed
age_clock() { mkdir -p "$PD"; printf '%s %s\n' "$(( $(date +%s) - ${2:-100} ))" "$(date +%s)" > "$PD/$1.wait"; }   # <uuid> [secs] → its clock has run that long
revive_early() { SALA_PAUSE_AFTER=900 revive_only "$1"; }   # a pass that must land BEFORE the deadline: the deadline is out of reach however slow the host is (the 6 s of the other passes can run out between two passes on a loaded one)
revive_only() { OUT=$("$SALA" revive --force --only "$1" 2>&1); RC=$?; }
nsock() { grep -c "^$1 .*sala note" "$FAKE_SOCK_LOG" 2>/dev/null || true; }
UA=$(uuid 31); UD=$(uuid 32); UN=$(uuid 33); UI=$(uuid 34); UW=$(uuid 35); UE=$(uuid 36); UR=$(uuid 37); UQ=$(uuid 60); UH=$(uuid 40)

echo "== the knobs"
SALA_PAUSE_AFTER=off pause_after_r v; [ "$v" = 0 ] && ok "SALA_PAUSE_AFTER=off reads as 0 (the old wait)" || bad "off → $v"
SALA_PAUSE_AFTER=0 pause_after_r v; [ "$v" = 0 ] && ok "SALA_PAUSE_AFTER=0 reads as 0" || bad "0 → $v"
SALA_PAUSE_AFTER=45 pause_after_r v; [ "$v" = 45 ] && ok "SALA_PAUSE_AFTER=45 reads as 45 s" || bad "45 → $v"
SALA_PAUSE_AFTER=soon pause_after_r v; [ "$v" = 60 ] && ok "a word that is no number reads as the default, 1 min" || bad "junk → $v"
grep -q ': "${SALA_PAUSE_AFTER:=60}"' "$ROOT/lib/common.sh" && grep -q ': "${SALA_PAUSE_SCOPE:=all}"' "$ROOT/lib/common.sh" && ok "the defaults are 60 s (1 min) and scope all" || bad "defaults in lib/common.sh"
SALA_PAUSE_SCOPE=off pause_after_r v; [ "$v" = 0 ] && ok "SALA_PAUSE_SCOPE=off switches the pause off too" || bad "scope off → $v"
ORIG_BLN=$(declare -f back_lane_names); back_lane_names() { echo sala-test-back; }   # the registry's back agents, stubbed
SALA_PAUSE_SCOPE=all pause_scope_ok sala-test-front && ok "scope all: a front agent may be paused (only when asked for)" || bad "scope all refused a front agent"
SALA_PAUSE_SCOPE=background pause_scope_ok sala-test-front && bad "scope background let a front agent through" || ok "scope background: a front agent is not paused"
SALA_PAUSE_SCOPE=background pause_scope_ok sala-test-back && ok "scope background: a back agent is" || bad "scope background refused a back agent"
SALA_PAUSE_SCOPE=off pause_scope_ok sala-test-back && bad "scope off let a back agent through" || ok "scope off: nobody"
(unset SALA_PAUSE_SCOPE; pause_scope_ok sala-test-front) && ok "the default scope: a front agent may be paused too" || bad "the default scope refused a front agent"
(unset SALA_PAUSE_SCOPE; pause_scope_ok sala-test-back) && ok "the default scope: a back agent may be" || bad "the default scope refused a back agent"
(SALA_PAUSE_SCOPE=everyone; pause_scope_ok sala-test-front) && bad "a word that is no scope let a front agent through" || ok "a word that is no scope reads as background (back agents only)"
eval "$ORIG_BLN"

echo "== the clock"
rm -rf "$PD"
pause_clock_age_r v "$UA"; [ "$v" = -1 ] && ok "no clock: -1" || bad "no clock → $v"
pause_clock_r v "$UA"; [ "$v" = 0 ] && [ -s "$PD/$UA.wait" ] && ok "the first pass starts it (0 s on it)" || bad "start → $v"
age_clock "$UA" 100; pause_clock_age_r v "$UA"; [ "$v" -ge 100 ] && pause_due "$UA" && ok "a clock with 100 s on it is due at 6 s" || bad "aged → $v"
printf '%s %s\n' "$(( $(date +%s) - 4000 ))" "$(( $(date +%s) - 3000 ))" > "$PD/$UA.wait"; pause_clock_age_r v "$UA"; [ "$v" = -1 ] && ! pause_due "$UA" && ok "last seen held 3000 s ago (over SALA_PAUSE_GAP): the clock is stale, not due" || bad "stale → $v"
pause_clock_r v "$UA"; [ "$v" = 0 ] && ok "and the next pass restarts it: busy continuously, not on and off" || bad "restart → $v"
# age_clock stamps the clock from the wall clock and pause_next_in_r reads the wall clock again: when a second boundary falls between the two
# reads (a loaded runner), the clock reads 5 s old and 1 s is left, never more than 2. So 1 or 2 are both right; anything else is a defect.
age_clock "$UA" 4; pause_next_in_r v "$UA" "" "$UD"; { [ "$v" = 2 ] || [ "$v" = 1 ]; } && ok "pause_next_in_r: 2 s to go on a 4 s clock, or 1 s when a second ticked between the two clock reads (the retry worker's sleep)" || bad "next_in → $v"
pause_clock_clear "$UA"; pause_next_in_r v "$UA"; [ "$v" = -1 ] && ok "a cleared clock: none" || bad "cleared → $v"

echo "== lib/pauseinfo.py: descriptions and the last line, never a command or a result"
J="$HOME/t.jsonl"
{
    printf '%s\n' '{"type":"user","message":{"role":"user","content":"older line"}}'
    printf '%s\n' '{"type":"user","message":{"role":"user","content":"build the copy switch page and ship it, token=hunter2hunter2hunter2"}}'
    printf '%s\n' '{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","id":"t1","name":"Agent","input":{"description":"Build page-creation PR for copy switch","prompt":"SECRET_PROMPT_TEXT","run_in_background":true}}]}}'
    printf '%s\n' '{"type":"user","message":{"role":"user","content":[{"type":"tool_result","tool_use_id":"t1","content":"Async agent launched"}]}}'
    printf '%s\n' '{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","id":"t2","name":"Bash","input":{"description":"Wait for the release unit","command":"SECRET_COMMAND_TEXT --wait"}}]}}'
    printf '%s\n' '{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","id":"t3","name":"Bash","input":{"description":"Run the finished check","command":"echo done"}}]}}'
    printf '%s\n' '{"type":"user","message":{"role":"user","content":[{"type":"tool_result","tool_use_id":"t3","content":"SECRET_RESULT_TEXT"}]}}'
} > "$J"
out=$(SALA_SCRUB_PY="$SALA_SCRUB_PY" python3 -I -S "$ROOT/lib/pauseinfo.py" "$J")
has "$out" $'trigger\tbuild the copy switch page and ship it' && ok "the last human line is the trigger" || bad "trigger: $out"
has "$out" $'pending\tBash: Wait for the release unit' && ok "a call with no result yet is listed by its description" || bad "pending: $out"
has "$out" $'started\tAgent: Build page-creation PR for copy switch' && ok "a call that went to the background is listed as started" || bad "started: $out"
has "$out" 'Run the finished check' && bad "an answered call listed: $out" || ok "an answered call is not in flight"
has "$out" 'hunter2' && bad "a token reached the output: $out" || ok "a token in the last line is masked"
has "$out" SECRET && bad "a command, a prompt or a result reached the output: $out" || ok "no command, prompt or tool result is printed"
has "$out" 'older line' && bad "an older turn's line shows: $out" || ok "an older turn is not the trigger"
[ "$(python3 -I -S "$ROOT/lib/pauseinfo.py" "$HOME/none.jsonl"; echo $?)" = 0 ] && ok "an unreadable transcript: nothing printed, exit 0" || bad "missing transcript"
IB="$HOME/.local/state/stackshot/inbox"
printf '{"id":"a","ts":1000.5,"src":"msg","to":"sala-test-a","uuid":"%s","name":"sala-test-a","text":"\\n\\nplease look at the release\\nsecond line","from":"infra-x"}\n' "$UA" > "$IB/msg/1-a.json"
printf '{"id":"b","ts":900.5,"src":"hub","to":"sala-test-other","uuid":"zzz","name":"sala-test-other","text":"not for it","from":"someone"}\n' > "$IB/hub/2-b.json"
printf '{"id":"c","ts":1100.5,"src":"msg","to":"sala-test-a-extra","uuid":"yyy","name":"sala-test-a-extra","text":"for the extra one","from":"someone"}\n' > "$IB/msg/3-c.json"
out=$(python3 -I -S "$ROOT/lib/pauseinfo.py" inbox "$IB" sala-test-a "$UA")
[ "$out" = $'inbox\tinfra-x\tplease look at the release' ] && ok "the inbox lines for the session: sender and first line only, no other session's" || bad "inbox: $out"
rm -f "$IB"/msg/*.json "$IB"/hub/*.json

echo "== the note's words"
txt=$(pause_note_text "recycle" 1700000000 900 <<< $'trigger\tbuild it\nsubagent\tbuilder: PR 12\npending\tAgent: Build page\nstarted\tBash: Wait for the unit\nprocs\t2\t600\ninbox\tinfra-x\tplease look\ninbox\t(and 1 more)\t')
for w in '[paused] Your turn was paused by a recycle' 'The last line you were working from: "build it"' 'Subagents running when it was paused' 'builder: PR 12' 'Calls of that turn still waiting for a result: Agent: Build page' 'Wait for the unit' '2 process(es) had run under the pane' 'infra-x: "please look"' 'in its own systemd unit goes on without you'; do
    has "$txt" "$w" && ok "the note says: $w" || bad "note lacks '$w': $txt"
done
txt=$(pause_note_text "recycle" 1700000000 60 <<< $'inboxkind\tmsg'); has "$txt" 'A msg line was waiting in your inbox' && ok "a server-mode box (no inbox folder): the note says a line waits" || bad "inboxkind: $txt"
has "$txt" 'sala ended your process' && bad "nothing was cut, but the note speaks of it: $txt" || ok "nothing cut: the note says nothing of an ended process"
txt=$(PAUSE_CUT=1; pause_note_text "recycle" 1700000000 60 <<< ''); has "$txt" 'sala ended your process' && has "$txt" 'nobody refused it' && has "$txt" 'check whether it took effect' && ! has "$txt" 'Escape' && ok "a cut turn: the note says sala ended the process and an unfinished call is to be checked" || bad "cut sentence: $txt"

echo "== t: what counts as a running turn (the screen and the mod stubbed)"
RULE='──────────────────────'
hint() { ( CAP=$1; tmux() { printf '%s\n' "$CAP"; }; pane_turn_hint x ); }   # <capture text>
box() { printf '%s\n' "${2:-older output}" "$RULE" '❯ ' "$RULE" "$1"; }          # <rows under the box> [scrollback]
hint "$(box '  accept edits on · esc to interrupt')" && ok "the hint under the input box: a turn is running" || bad "hint missed"
hint "$(box $'  \e[2mesc to interrupt\e[0m')" && ok "the hint with its attributes" || bad "dim hint missed"
hint "$(box '  accept edits on · esc to int…')" && ok "the hint a narrow pane cuts short" || bad "cut hint missed"
hint "$(box '  accept edits on (shift+tab to cycle)')" && bad "a footer without the hint read as a turn" || ok "a footer without the hint: no turn seen"
hint "$(box '  shift+tab to cycle' 'the footer says esc to interrupt')" && bad "words above the input box read as the hint" || ok "the words above the input box are not the hint"
hint "$(box $'  shift+tab to cycle\n  ● main\n  ◯ builder  mend the esc to interrupt check')" && bad "the agent list's words read as the hint" || ok "the words in the agent list's rows are not the hint"
hint 'esc to interrupt' && bad "a screen with no input box read as a turn" || ok "no input box: no hint"
running() { ( CAP=$(box "$1"); MRC=$2; REPLY_JSON=$3; tmux() { printf '%s\n' "$CAP"; }; mod_request() { MOD_REPLY=$REPLY_JSON; return "$MRC"; }; pane_turn_running x 1 ); }   # <footer> <mod rc> <mod reply>
running '  esc to interrupt' 3 '' && ok "the hint alone is enough (no mod in the pane)" || bad "hint, no mod"
running '' 1 '{"ok":false,"reason":"turn","holders":"the main loop"}' && ok "no hint, the mod names the main loop: running" || bad "mod main loop"
running '' 1 '{"ok":false,"reason":"turn","holders":"the main loop; subagent builder: mend it"}' && ok "the main loop beside a subagent: running" || bad "mod main loop and a subagent"
running '' 1 '{"ok":false,"reason":"turn","holders":"subagent builder: watch the main loop"}' && bad "a subagent alone read as the session's turn" || ok "the mod names a subagent alone (whatever its description says): no turn of the session's own"
running '' 1 '{"ok":false,"reason":"background","holders":"the main loop"}' && bad "a background refusal read as a turn" || ok "the mod's background refusal: no turn"
running '' 0 '{"ok":true}' && bad "an idle answer read as a turn" || ok "the mod answers idle: no turn"
running '' 3 '' && bad "no hint and no mod read as a turn" || ok "no hint and no mod: no turn seen"

echo "== the panes: a (the pause), d (a draft), n (SALA_NO_PAUSE), i (a pause that cannot take), e (the switches), w (deferred), r (the retry worker), q (a ready pane past its clock)"
mk a "$UA" -e FAKE_ESC_IDLE=1 -e FAKE_EXIT_DIALOG='subagent · worker'
mk d "$UD" -e FAKE_ESC_IDLE=1; mk n "$UN" -e FAKE_ESC_IDLE=1; mkown i "$UI"; mk e "$UE" -e FAKE_ESC_IDLE=1; mk w "$UW" -e FAKE_ESC_IDLE=1; mk r "$UR" -e FAKE_ESC_IDLE=1; mk q "$UQ" -e FAKE_ESC_IDLE=1; mk h "$UH"
fake_up sala-test-a sala-test-d sala-test-n sala-test-i sala-test-e sala-test-w sala-test-r sala-test-q sala-test-h
for p in a d n i e w r q h; do busy "$p"; done
# the transcript the note reads: the pane's cwd is $HOME
TD="$SALA_PROJECTS/$(slug_for_cwd "$HOME")"; mkdir -p "$TD"; cp "$J" "$TD/$UA.jsonl"

echo "== a: before the deadline nothing is sent; the inbox is held; at the deadline the claude is stopped, the relaunch, the note"
printf '{"id":"m1","ts":1000.5,"src":"msg","to":"sala-test-a","uuid":"%s","name":"sala-test-a","text":"is the release done?\\nmore","from":"infra-x"}\n' "$UA" > "$IB/msg/1-m1.json"
revive_early sala-test-a
has "$OUT" "sala-test-a:0: registry says 'busy'" && ok "the first pass: busy, left on its version, as before" || bad "pass 1: $OUT"
untouched "$UA" && [ "$(starts "$UA")" = 1 ] && ok "nothing sent or stopped, not relaunched" || bad "pass 1: escs $(escs "$UA") terms $(terms "$UA") starts $(starts "$UA")"
[ -s "$PD/$UA.wait" ] && ok "the clock started" || bad "no clock"
grep -qF "$UA" "$HM" 2>/dev/null && ok "its stackshot inbox is held while the relaunch waits" || bad "no hold: $(cat "$HM" 2>/dev/null)"
wait_lock; revive_early sala-test-a
untouched "$UA" && [ "$(starts "$UA")" = 1 ] && ok "a second pass before the deadline: still nothing sent" || bad "pass 2: escs $(escs "$UA") terms $(terms "$UA")"
age_clock "$UA" 100; wait_lock; revive_only sala-test-a
has "$OUT" "sala-test-a:0: pause due after" && has "$OUT" "sala-test-a:0: paused — its running turn was cut by stopping claude" && ok "at the deadline: paused, said in the output" || bad "pass 3: $OUT"
[ "$(escs "$UA")" = 0 ] && [ "$(terms "$UA")" = 1 ] && ok "no Escape reached the pane; the claude was stopped once, by its pid" || bad "cut: escs $(escs "$UA") terms $(terms "$UA")"
waitfor '[ "$(starts "$UA")" = 2 ]' 40 && fake_up sala-test-a && has "$OUT" 'sala-test-a:0: 9.9.9 → 9.9.9' && ok "relaunched on the same conversation" || bad "relaunch: starts $(starts "$UA") $OUT"
[ "$(typed "$UA" /exit)" = 0 ] && ok "no /exit typed into the running turn" || bad "/exit typed $(typed "$UA" /exit)"
has "$OUT" 'paused at ' && has "$OUT" 'resumes on relaunch' && ok "the row says it was paused" || bad "row: $OUT"
nl=$(grep -c '^' "$NOTES" 2>/dev/null); [ "${nl:-0}" = 1 ] && ok "one note was left" || bad "notes: $(cat "$NOTES" 2>/dev/null)"
note=$(slurp "$NOTES")
has "$note" $'\tsala-test-a\t'"$UA"$'\t' && has "$note" '[paused] Your turn was paused by a' && ok "the note is for that conversation and starts [paused]" || bad "note: $note"
has "$note" 'Build page-creation PR for copy switch' && has "$note" 'Wait for the release unit' && has "$note" 'build the copy switch page' && ok "it names the subagent and call descriptions and the line it was working from" || bad "note text: $note"
has "$note" 'infra-x: "is the release done?"' && ok "it names the message held for it: sender and first line" || bad "inbox in note: $note"
has "$note" 'sala ended your process' && ok "it says sala ended the process, so an unfinished call is nobody's refusal" || bad "no cut sentence: $note"
has "$note" SECRET && bad "the note carries a command or a result" || ok "no command or result in the note"
has "$note" hunter2 && bad "a token in the note" || ok "no token in the note"
grep -qF "$UA" "$HM" 2>/dev/null && bad "the inbox is still held: $(cat "$HM")" || ok "the held inbox was released with the relaunch"
[ ! -e "$PD/$UA.wait" ] && [ ! -e "$PD/$UA.paused" ] && [ -s "$PD/$UA.resumed" ] && ok "the clock is gone, the pause is over (resumed marker)" || bad "pause files: $(ls "$PD")"
waitfor '[ "$(nsock "$UA")" -ge 1 ]' 40 && ok "the note reached the relaunched session (delivered through its messaging socket)" || { "$SALA" note --deliver >/dev/null 2>&1; waitfor '[ "$(nsock "$UA")" -ge 1 ]' 20 && ok "the note reached the relaunched session (delivered by the next tick)" || bad "not delivered: $(cat "$FAKE_SOCK_LOG" 2>/dev/null | tail -3)"; }
has "$(slurp "$FAKE_SOCK_LOG")" 'written by the relaunch' && ok "and it says the relaunch wrote it, not the session" || bad "delivery text: $(tail -2 "$FAKE_SOCK_LOG")"
grep -q 'sala-test-a via' "$SALA_MOD_LOG" 2>/dev/null && bad "an exit was asked of the stopped claude: $(cat "$SALA_MOD_LOG")" || ok "no exit was asked of the pane, by keys or through the mod"
wait_lock

echo "== x, y: pane_exit by keys for a paused pane, through the mod for any other (a recording stand-in for the mod)"
UX=$(uuid 38); UY=$(uuid 39)
mk x "$UX" -e FAKE_ESC_IDLE=1; mk y "$UY" -e FAKE_ESC_IDLE=1; fake_up sala-test-x sala-test-y
ORIG_MR=$(declare -f mod_request); MODREQ="$HOME/modreq.log"; : > "$MODREQ"
mod_request() { echo "$1 $2" >> "$MODREQ"; MOD_WHY=ok; MOD_REPLY='{"ok":true}'; return 0; }   # the mod answers ok to everything, as it did in the paused pane
XP=$(tmux display -p -t sala-test-x '#{pane_id}'); YP=$(tmux display -p -t sala-test-y '#{pane_id}'); XPID=$(cpid x); YPID=$(cpid y)
mkdir -p "$PD"; printf 'at=%s\npid=%s\nsession=sala-test-x\nheld=0\n' "$(date +%s)" "$XPID" > "$PD/$UX.paused"
pause_active "$XPID" && ok "(control: the pane x reads as paused)" || bad "pane x not paused: $(cat "$PD/$UX.paused")"
pane_exit "$XP" "$XPID"; rc=$?
[ "$rc" = 0 ] && ! grep -q ' exit$' "$MODREQ" && ok "a paused pane: the mod is not asked for the exit" || bad "paused exit: rc $rc, mod asked: $(cat "$MODREQ")"
[ "$(typed "$UX" /exit)" = 1 ] && waitfor '! proc_alive "$XPID"' 20 && ok "its /exit was typed once and the claude left" || bad "x: /exit typed $(typed "$UX" /exit), alive: $(proc_alive "$XPID" && echo yes || echo no)"
has "$(slurp "$SALA_MOD_LOG")" 'sala-test-x via keys (paused: ' && ok "the mod log names the keys and why" || bad "mod log: $(tail -3 "$SALA_MOD_LOG")"
pane_exit "$YP" "$YPID"; rc=$?
[ "$rc" = 0 ] && grep -qx "$YPID exit" "$MODREQ" && ok "an unpaused pane: the mod is asked for the exit" || bad "unpaused exit: rc $rc, mod asked: $(cat "$MODREQ")"
[ "$(typed "$UY" /exit)" = 0 ] && proc_alive "$YPID" && has "$(slurp "$SALA_MOD_LOG")" 'sala-test-y via mod (ok)' && ok "its exit went through the mod (nothing typed, the mod log says so)" || bad "y: /exit typed $(typed "$UY" /exit) $(tail -2 "$SALA_MOD_LOG")"
printf 'at=%s\npid=%s\nsession=sala-test-y\nheld=0\n' "$(date +%s)" "$((YPID + 1))" > "$PD/$UY.paused"   # a marker that names another claude: not this one's pause
pause_active "$YPID" && bad "a marker naming another pid counted" || ok "a pause marker naming another claude does not make this pane paused"
rm -f "$PD/$UX.paused" "$PD/$UY.paused"; eval "$ORIG_MR"

echo "== d: unsent text at the prompt is never interrupted"
$T send-keys -t sala-test-d -l 'half typed sentence'; sleep 1
age_clock "$UD" 100; revive_only sala-test-d
has "$OUT" 'not paused — unsent text is sitting at its prompt' && untouched "$UD" && [ "$(starts "$UD")" = 1 ] && ok "a draft: not paused, nothing sent or stopped, said why" || bad "draft: escs $(escs "$UD") terms $(terms "$UD") $OUT"
grep -qF "$UD" "$HM" 2>/dev/null && bad "a pane that is never paused had its inbox held" || ok "and its inbox was not held for a pause that cannot come"
wait_lock

echo "== n: a session in SALA_NO_PAUSE waits as before"
age_clock "$UN" 100; OUT=$(SALA_NO_PAUSE="sala-test-x sala-test-n" "$SALA" revive --force --only sala-test-n 2>&1)
has "$OUT" 'not paused — it is in SALA_NO_PAUSE' && untouched "$UN" && [ "$(starts "$UN")" = 1 ] && ok "SALA_NO_PAUSE: not paused, said why" || bad "no-pause: escs $(escs "$UN") $OUT"
wait_lock
age_clock "$UN" 100; OUT=$(SALA_SKIP_PANE="$(tmux display -p -t sala-test-n '#{pane_id}')" "$SALA" revive --force --only sala-test-n 2>&1)
untouched "$UN" && ok "the pane the recycle runs from: never interrupted" || bad "own pane: escs $(escs "$UN") terms $(terms "$UN") $OUT"
pause_refusal_r v "$(tmux display -p -t sala-test-n '#{pane_id}')" sala-test-n "$(cpid n)"; [ -z "$v" ] && ok "(control: no refusal for it without the switches)" || bad "control refusal: $v"
SALA_SKIP_PANE="$(tmux display -p -t sala-test-n '#{pane_id}')" pause_refusal_r v "$(tmux display -p -t sala-test-n '#{pane_id}')" sala-test-n "$(cpid n)"; has "$v" 'pane this recycle runs from' && ok "pause_refusal_r names SALA_SKIP_PANE" || bad "skip-pane refusal: $v"
SALA_NO_PAUSE_PANE="$(tmux display -p -t sala-test-n '#{pane_id}')" pause_refusal_r v "$(tmux display -p -t sala-test-n '#{pane_id}')" sala-test-n "$(cpid n)"; has "$v" 'pane that asked for this relaunch' && ok "and SALA_NO_PAUSE_PANE (the self-worker's hand-off)" || bad "no-pause-pane refusal: $v"
wait_lock

echo "== i: a pause that cannot take (the claude is the pane's own process): nothing is sent or stopped; the clock keeps running; the pause is tried again"
age_clock "$UI" 100; revive_only sala-test-i
has "$OUT" "not paused — the claude is the pane's own process" && ok "it cannot be cut: said, the pane waits as before" || bad "not cut: $OUT"
has "$OUT" 'the pause is tried again in 1 min (failed try 1)' && ok "the line says the pause is tried again, and which try failed" || bad "no retry words: $OUT"
[ "$(typed "$UI" /exit)" = 0 ] && [ "$(starts "$UI")" = 1 ] && [ ! -e "$PD/$UI.paused" ] && ok "no /exit typed into a pane still in its turn; no pause marker left" || bad "i: /exit $(typed "$UI" /exit) starts $(starts "$UI") $(ls "$PD")"
pause_clock_age_r v "$UI"; [ "$v" -ge 100 ] && ok "the clock was NOT cleared by the failure: it still has its 100+ s on it" || bad "clock after a failed pause: $v"
untouched "$UI" && ok "no Escape and no signal" || bad "after try 1: escs $(escs "$UI") terms $(terms "$UI")"
ft=0 fc=0; read -r ft fc 2>/dev/null < "$PD/$UI.failed"; [ "$fc" = 1 ] && [ $(( $(date +%s) - ft )) -le 30 ] && ok "the failed try is recorded: when, and 1 try" || bad "failed record: '$(cat "$PD/$UI.failed" 2>/dev/null)'"
SALA_PAUSE_RETRY=3600 pause_due "$UI" && bad "due again at once after a failed try" || ok "not due while the retry wait runs (pause_due)"
SALA_PAUSE_RETRY=3600 pause_next_in_r v "$UI"; [ "$v" -ge 3000 ] && [ "$v" -le 3600 ] && ok "the retry worker's sleep counts the retry wait (a retry wait of 3600 s here: $v s, not the 1 s the clock alone leaves)" || bad "next_in with a failed try: $v"
wait_lock; SALA_PAUSE_RETRY=3600 revive_only sala-test-i
has "$OUT" 'not paused' && bad "a pass inside the retry wait tried the pause again: $OUT" || ok "a pass inside the retry wait sends nothing (no second try)"
untouched "$UI" && ok "still nothing sent inside the retry wait" || bad "inside the wait: escs $(escs "$UI") terms $(terms "$UI")"
read -r ft fc < "$PD/$UI.failed"; [ "$fc" = 1 ] && ok "and the record still says 1 failed try" || bad "record after a pass inside the wait: $ft $fc"
printf '%s %s\n' "$(( $(date +%s) - 20 ))" 1 > "$PD/$UI.failed"; pause_due "$UI" && ok "the retry wait over: due again, the clock still counting" || bad "not due after the retry wait"
wait_lock; revive_only sala-test-i
untouched "$UI" && has "$OUT" '(failed try 2)' && ok "tried again: the line says it was the second failed try" || bad "retry: $OUT"
[ "$(typed "$UI" /exit)" = 0 ] && ok "still no /exit typed" || bad "/exit typed: $(typed "$UI" /exit)"
printf '%s %s\n' "$(( $(date +%s) - 20 ))" 2 > "$PD/$UI.failed"; pause_retry_in_r v "$UI"; [ "$v" = 0 ] && ok "(control: 20 s after the last failed try, the SALA_PAUSE_RETRY wait of 10 s is over)" || bad "retry in $v"
printf '%s %s\n' "$(( $(date +%s) - 2 ))" 1 > "$PD/$UI.failed"; SALA_PAUSE_RETRY=3600 pause_retry_in_r v "$UI"; [ "$v" -ge 3500 ] && [ "$v" -le 3600 ] && ok "before SALA_PAUSE_TRIES it is SALA_PAUSE_RETRY (10 s) after the last: $v s to go" || bad "retry gap before TRIES: $v"
printf '%s %s\n' "$(( $(date +%s) - 2 ))" 2 > "$PD/$UI.failed"; SALA_PAUSE_AFTER=3600 pause_retry_in_r v "$UI"; [ "$v" -ge 3500 ] && [ "$v" -le 3600 ] && ok "from SALA_PAUSE_TRIES on it is SALA_PAUSE_AFTER (6 s) after the last: $v s to go" || bad "retry gap from TRIES: $v"
age_clock "$UI" 100; pause_clock_r v "$UI"; [ -e "$PD/$UI.failed" ] && ok "a pass that refreshes the running clock keeps the record" || bad "record gone on a refresh"
printf '%s %s\n' "$(( $(date +%s) - 4000 ))" "$(( $(date +%s) - 3000 ))" > "$PD/$UI.wait"; pause_clock_r v "$UI"; [ ! -e "$PD/$UI.failed" ] && ok "a clock that starts over (last seen held over SALA_PAUSE_GAP ago) forgets the failed tries of the old stretch" || bad "record kept across a restart"
age_clock "$UI" 100; pause_failed "$UI"; pause_clock_clear "$UI"; [ ! -e "$PD/$UI.failed" ] && [ ! -e "$PD/$UI.wait" ] && ok "a pane found free (clock cleared) clears the record too" || bad "clear: $(ls "$PD")"
wait_lock

echo "== g: the cut happens at the exit (pause_pane, then pause_cut, called directly; the registry status set by hand)"
UG=$(uuid 42); mk g "$UG" -e FAKE_ESC_IDLE=1; fake_up sala-test-g; GPID=$(cpid g); GP=$(tmux display -p -t sala-test-g '#{pane_id}')
grows() { grep -c "$UG" "$NOTES" 2>/dev/null || true; }
gpause() { ( SALA_IDLE_SETTLE=0; [ -z "${1:-}" ] || is_idle_reason() { echo 'a new turn started'; }; pause_pane "$GP" sala-test-g "$GPID" "$UG"; rc=$?; echo "rc=$rc cut=$PAUSE_CUT $PAUSE_WHY" ); }
gcut() { ( SALA_IDLE_SETTLE=0; pause_cut "$GP" sala-test-g "$GPID" "$UG"; rc=$?; echo "rc=$rc $PAUSE_WHY" ); }
set_reg_status "$GPID" idle; OUT=$(gpause held)
has "$OUT" 'rc=1 cut=0 the pane was not idle when it was paused' && ok "an idle pane that is not free: the try fails" || bad "g not idle: $OUT"
set_reg_status "$GPID" waiting; OUT=$(gpause)
has "$OUT" 'rc=1 cut=0 ' && [ "$(grows)" = 0 ] && untouched "$UG" && ok "a pane waiting on a dialog: not paused, no note, nothing sent" || bad "g waiting: $OUT notes $(cat "$NOTES")"
rm -f "$PD/$UG".*; busy g; OUT=$(gpause)
has "$OUT" 'rc=0 cut=1' && grep -qx "cut=$$" "$PD/$UG.paused" && [ "$(grows)" = 0 ] && untouched "$UG" && proc_alive "$GPID" && ok "a running turn: marked to be cut; nothing sent or stopped yet, no note yet" || bad "g mark: $OUT $(cat "$PD/$UG.paused" 2>/dev/null)"
[ -z "$(is_idle_reason "$GPID")" ] && ok "the run that marked it reads it as free" || bad "g own run: $(is_idle_reason "$GPID")"
x=$(bash -c '. "$SALA_ROOT/lib/common.sh"; is_idle_reason "$1"' _ "$GPID"); has "$x" "registry says 'busy'" && ok "any other sala process still reads it as busy" || bad "g other run: $x"
pause_uncut "$GPID"; [ ! -e "$PD/$UG.paused" ] && proc_alive "$GPID" && has "$(is_idle_reason "$GPID")" "registry says 'busy'" && ok "a mark given up: no marker, the claude untouched and busy again" || bad "g uncut: $(ls "$PD")"
x=$( (proc_lane() { echo sdk; }; cut_stoppable_r v "$GP" "$GPID"; echo "$v") ); has "$x" 'sdk lane' && ok "the sdk lane's CLI is never stopped by a signal" || bad "g sdk: $x"
OUT=$(gpause); $T send-keys -t sala-test-g -l 'half typed'; sleep 1; OUT=$(gcut)
has "$OUT" 'rc=1 unsent text is sitting at its prompt' && proc_alive "$GPID" && [ "$(terms "$UG")" = 0 ] && [ ! -e "$PD/$UG.paused" ] && [ "$(grows)" = 0 ] && ok "text typed since the mark: not cut, the claude runs on, no marker, no note" || bad "g draft: $OUT $(ls "$PD")"
$T send-keys -t sala-test-g Enter; sleep 1; rm -f "$PD/$UG".*
OUT=$(gpause); set_reg_status "$GPID" idle; OUT=$(gcut)
has "$OUT" 'rc=3' && proc_alive "$GPID" && [ "$(terms "$UG")" = 0 ] && ! grep -q '^cut=' "$PD/$UG.paused" && ok "the turn ended on its own since the mark: nothing stopped, an ordinary paused pane now" || bad "g ended: $OUT $(cat "$PD/$UG.paused" 2>/dev/null)"
gnote=$(grep "$UG" "$NOTES" | grep -F '[paused] ')
has "$gnote" 'Your turn was paused by a' && ! has "$gnote" 'sala ended your process' && ok "its [paused] note has no sentence about an ended process" || bad "g ended note: $gnote"
rm -f "$PD/$UG".* "$NOTES"; busy g; OUT=$(gpause); OUT=$(gcut)
gnote=$(grep "$UG" "$NOTES" | grep -F '[paused] ')
has "$OUT" 'rc=0' && ! proc_alive "$GPID" && [ "$(terms "$UG")" = 1 ] && [ "$(escs "$UG")" = 0 ] && has "$gnote" 'sala ended your process' && [ "$(tmux display -p -t sala-test-g '#{pane_current_command}')" != claude ] && ok "the cut: the claude stopped by its pid with no key, the pane at its shell, the note left" || bad "g cut: $OUT terms $(terms "$UG") escs $(escs "$UG") $(cat "$NOTES" 2>/dev/null)"
rm -f "$PD/$UG".*

echo "== j: a row held busy by a background subagent alone: a stop notice first (once), then, at the deadline, nothing is cut, the exit stops the subagent, relaunched"
UJ=$(uuid 43); FOOT=$'  shift+tab to cycle\n  ● main\n  ◯ builder  mend the esc to interrupt check' mk j "$UJ" -e FAKE_ESC_IDLE=stay -e FAKE_EXIT_DIALOG='subagent · builder'; fake_up sala-test-j; busy j; JP=$(cpid j)
export SALA_STOP_NOTICE=on
rm -f "$PD/$UJ".*; revive_early sala-test-j
has "$OUT" 'sent it a stop notice' && ok "the first pass says it sent a stop notice and holds the messages" || bad "j notice line: $OUT"
[ -e "$PD/$UJ.notified" ] && untouched "$UJ" && [ "$(typed "$UJ" /exit)" = 0 ] && [ "$(starts "$UJ")" = 1 ] && ok "before the deadline: notice only, nothing sent, no /exit, not relaunched" || bad "j before: escs $(escs "$UJ") starts $(starts "$UJ") $(ls "$PD")"
waitfor '[ "$(nsock "$UJ")" -ge 1 ]' 40 && has "$(slurp "$FAKE_SOCK_LOG")" 'leave a note with' && has "$(slurp "$FAKE_SOCK_LOG")" 'sala ready' && ok "the notice reached the pane at once and tells it to stop, leave a note and end with sala ready" || bad "j notice not delivered: $(tail -2 "$FAKE_SOCK_LOG" 2>/dev/null)"
waitfor '[ "$(grep -cF "$(printf "\t[stop] ")" "$NOTES")" = 0 ]' 40 && ok "the notice is one-time: retired once delivered" || bad "j notice stays: $(cat "$NOTES")"
wait_lock; revive_early sala-test-j; n1=$(nsock "$UJ")
[ "$(nsock "$UJ")" = "$n1" ] && untouched "$UJ" && ok "a second pass inside the wait sends no second notice" || bad "j second notice: $(nsock "$UJ")"
age_clock "$UJ" 100; wait_lock; revive_only sala-test-j
waitfor '[ "$(starts "$UJ")" = 2 ]' 60 && fake_up sala-test-j && untouched "$UJ" && [ "$(typed "$UJ" /exit)" = 1 ] && ok "at the deadline: nothing cut (no turn), /exit typed, the subagent stopped by the exit, relaunched" || bad "j: starts $(starts "$UJ") terms $(terms "$UJ") /exit $(typed "$UJ" /exit) $OUT"
has "$OUT" 'no turn of its own' && ! has "$OUT" 'was cut' && ok "the paused line says it had no turn of its own, so nothing was cut" || bad "j wording: $OUT"
has "$OUT" 'stopped by the pause' && [ "$(grep "$UJ" "$NOTES" | grep -cF '[paused] ')" = 1 ] && ok "the exit dialog's work is said stopped, and the [paused] note is left" || bad "j after: $OUT $(cat "$NOTES")"
[ ! -e "$PD/$UJ.notified" ] && [ ! -e "$PD/$UJ.wait" ] && ok "the clock and the notice marker are gone with the relaunch" || bad "j markers: $(ls "$PD")"
wait_lock

export SALA_STOP_NOTICE=off
echo "== l: a turn that starts again after a no-turn pause: nothing typed into it, the marker goes so the next pass pauses again"
UL=$(uuid 45); mk l "$UL" -e FAKE_ESC_IDLE=stay; fake_up sala-test-l; busy l; LP=$(cpid l)
mkdir -p "$PD"; printf 'at=%s\npid=%s\nsession=sala-test-l\nheld=100\ntasks=1\n' "$(date +%s)" "$LP" > "$PD/$UL.paused"
pause_tasks_only "$LP" && ok "the marker says only background work held the row" || bad "l marker not read"
tm=$(pane_exit "$(tmux display -p -t sala-test-l '#{pane_id}')" "$LP"); rc=$?
[ "$rc" = 4 ] && [ ! -e "$PD/$UL.paused" ] && [ "$(typed "$UL" /exit)" = 0 ] && ok "a running turn: exit refused (4), nothing typed, the pause marker removed" || bad "l: rc $rc typed $(typed "$UL" /exit) $(ls "$PD")"
rm -f "$PD/$UL".*

echo "== m: the stop notice marker is written only after the note is stored; no notice when the pause comes at or after SALA_HOLD_MAX"
UM=$(uuid 46); mk m "$UM" -e FAKE_ESC_IDLE=stay; fake_up sala-test-m; busy m; MP=$(cpid m)
export SALA_STOP_NOTICE=on
rm -f "$PD/$UM".*
( note_add_for() { return 1; }; pause_stop_notice sala-test-m "$UM" "$MP" ); rc=$?
[ "$rc" = 1 ] && [ ! -e "$PD/$UM.notified" ] && [ "$(grep -cF '[stop] ' "$NOTES" 2>/dev/null)" = 0 ] && ok "a note that failed leaves no marker" || bad "m failed note: rc $rc $(ls "$PD")"
pause_stop_notice sala-test-m "$UM" "$MP"; rc=$?
[ "$rc" = 0 ] && [ -e "$PD/$UM.notified" ] && ok "tried again, the notice is written and the marker follows" || bad "m retry: rc $rc $(ls "$PD")"
pause_stop_notice sala-test-m "$UM" "$MP"; rc=$?
[ "$rc" = 1 ] && ok "and then it is once" || bad "m once: rc $rc"
waitfor '[ "$(grep -cF "$(printf "\t[stop] ")" "$NOTES")" = 0 ]' 40
rm -f "$PD/$UM".*
( SALA_HOLD_MAX=5; pause_stop_notice sala-test-m "$UM" "$MP" ); rc=$?
[ "$rc" = 1 ] && [ ! -e "$PD/$UM.notified" ] && [ "$(grep -cF '[stop] ' "$NOTES" 2>/dev/null)" = 0 ] && ok "SALA_PAUSE_AFTER at or above SALA_HOLD_MAX: no notice and no marker" || bad "m cap: rc $rc $(ls "$PD")"
n1=$(nsock "$UM")
SALA_HOLD_MAX=5 revive_only sala-test-m
[ ! -e "$PD/$UM.notified" ] && ! has "$OUT" 'stop notice' && [ "$(grep -cF '[stop] ' "$NOTES" 2>/dev/null)" = 0 ] && [ "$(nsock "$UM")" = "$n1" ] && ok "the real path sends no notice that says sala will stop the turn" || bad "m real path: $OUT $(ls "$PD")"
export SALA_STOP_NOTICE=off
rm -f "$PD/$UM".*
wait_lock

echo "== i again: watch's deferred list tries a pause that did not take again after SALA_PAUSE_RETRY s, not after 10 min"
export SALA_PAUSE_RETRY=300   # this section's own wait: well past a slow runner's gap between two ticks (10 s was passed on a loaded one), below the 600 s of a pane with no failed try
now=$(date +%s)
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' sala-test-i "$((now - 600))" "background work is running (a subagent)" "$(cpid i)" 1 - 0 0 0 > "$SALA_DEFERRED"
rm -f "$PD/$UI".*; age_clock "$UI" 100
"$SALA" watch >/dev/null 2>&1
waitfor '[ -s "$PD/$UI.failed" ]' 40 && read -r ft fc < "$PD/$UI.failed" && [ "$fc" = 1 ] && untouched "$UI" && ok "watch: the deadline reached, the failed try recorded" || bad "watch 1: $(ls "$PD") $(tail -3 "$WLOG")"
wait_lock; "$SALA" watch >/dev/null 2>&1; sleep 2
read -r ft fc < "$PD/$UI.failed"; [ "$fc" = 1 ] && ok "the next tick inside the retry wait: no new try" || bad "watch 2: tries $fc"
printf '%s %s\n' "$(( $(date +%s) - 400 ))" 1 > "$PD/$UI.failed"; touch -d '400 seconds ago' "$PD/$UI.tried"   # 400 s: over the 300 s retry wait, under the 600 s a pane with no failed try waits
"$SALA" watch >/dev/null 2>&1
waitfor 'read -r ft fc < "$PD/$UI.failed" && [ "$fc" = 2 ]' 40 && ok "after the retry wait (and not 10 min later): tried again" || bad "watch 3: $(cat "$PD/$UI.failed") $(tail -3 "$WLOG")"
: > "$SALA_DEFERRED"; rm -f "$PD/$UI".*; wait_lock
export SALA_PAUSE_RETRY=10

echo "== the deferred-pane bullet: made again for every post; the pause's clock is the age; it says when the pause comes"
KH=$(cpid h); rm -f "$PD/$UH".*
b=$(SALA_PAUSE_AFTER=900 hold_bullet sala-test-h "$KH" "registry says 'busy'")
case "$b" in "sala-test-h: busy"*" (sala pauses it at 15 min held); sala relaunches it once it is free") ok "a pane that may be paused: its bullet says when ($b)";; *) bad "bullet: $b";; esac
age_clock "$UH" 2400
b=$(SALA_PAUSE_AFTER=900 hold_bullet sala-test-h "$KH" "registry says 'busy'")
case "$b" in "sala-test-h: busy for 40 min (past the 15 min pause point, sala is retrying the pause); sala relaunches it once it is free") ok "the age is the pause clock's (40 min) when it is longer than the registry's, and the bullet says the pause is overdue";; *) bad "clock bullet: $b";; esac
b=$(SALA_PAUSE_AFTER=900 SALA_PAUSE_SCOPE=background hold_bullet sala-test-h "$KH" "registry says 'busy'")
case "$b" in "sala-test-h: busy for 40 min; sala relaunches it once it is free") ok "scope background and no back-agent role: the bullet says nothing of a pause (a front agent is never paused)";; *) bad "front bullet: $b";; esac
b=$(SALA_PAUSE_AFTER=off hold_bullet sala-test-h "$KH" "registry says 'busy'")
case "$b" in "sala-test-h: busy for 40 min; sala relaunches it once it is free") ok "the pause off: nothing of a pause either";; *) bad "pause off bullet: $b";; esac
b=$(SALA_PAUSE_AFTER=900 hold_bullet_fresh sala-test-h "sala-test-h: busy for 33 min; sala relaunches it once it is free")
has "$b" "busy for 40 min (past the 15 min pause point" && ok "a stored bullet is made again from the pane: 40 min, not the stored 33" || bad "fresh: $b"
b=$(hold_bullet_fresh sala-test-h "sala-test-h: relaunched only 15 min ago (on 2.1.317); sala relaunches it then")
[ "$b" = "sala-test-h: relaunched only 15 min ago (on 2.1.317); sala relaunches it then" ] && ok "a bullet that is no held-pane bullet passes through as it was" || bad "fresh passthrough: $b"
b=$(hold_bullet_fresh sala-test-gone "sala-test-gone: busy for 33 min; sala relaunches it once it is free")
[ "$b" = "sala-test-gone: busy for 33 min; sala relaunches it once it is free" ] && ok "a pane that cannot be read now keeps its stored bullet (never one with no age)" || bad "fresh, no pane: $b"
set_create 9999-2 Recycle all 2 0 9.9.9 1 "out=sala-test-h" "skip=sala-test-h: busy for 33 min; sala relaunches it once it is free"
out=$(SALA_PAUSE_AFTER=900 _set_pending_bullets 9999-2 2>&1)
has "$out" "sala-test-h: busy for 40 min (past the 15 min pause point" && ! has "$out" "33 min" && ok "the follow-up's bullet is the live one, not the first post's" || bad "pending bullets: $out"
out=$(post_group_bullets "a: busy for 1 min (sala pauses it at 15 min held); sala relaunches it once it is free" "b: busy for 2 min (sala pauses it at 15 min held); sala relaunches it once it is free" "c: busy (sala pauses it at 15 min held); sala relaunches it once it is free" "d: busy; sala relaunches it once it is free" "e: busy for 9 min; sala relaunches it once it is free" "f: busy for 7 min (past the 15 min pause point, sala is retrying the pause); sala relaunches it once it is free" 2>&1)
has "$out" "6 sessions" && ok "six panes held busy, with or without an age or a pause note: grouped into one line ($out)" || bad "grouped: $out"
rm -f "$PD/$UH".*

echo "== e: the dry run, off, the scope"
rm -f "$PD/$UE.wait"; OUT=$("$SALA" revive --dry-run --force --only sala-test-e 2>&1)
has "$OUT" '[dry-run] sala-test-e:0: held' && has "$OUT" 'would wait 6 s' && ! has "$OUT" 'stop notice' && has "$OUT" 'then stop its turn' && ok "SALA_STOP_NOTICE=off: the plan says it would wait, then stop its turn, with no notice named" || bad "dry run, notice off: $OUT"
OUT=$(env SALA_STOP_NOTICE=on "$SALA" revive --dry-run --force --only sala-test-e 2>&1)
has "$OUT" 'would wait 6 s' && has "$OUT" 'after a stop notice' && has "$OUT" 'then stop its turn' && ok "SALA_STOP_NOTICE=on: the plan says it would wait after a stop notice, then stop its turn" || bad "dry run, notice on: $OUT"
[ ! -e "$PD/$UE.wait" ] && untouched "$UE" && ok "the dry run writes no clock and sends nothing" || bad "dry run wrote: $(ls "$PD")"
OUT=$(env SALA_PAUSE_SCOPE=background "$SALA" revive --dry-run --force --only sala-test-e 2>&1)
has "$OUT" 'it would not be paused' && has "$OUT" 'a front agent is never paused' && has "$OUT" 'SALA_PAUSE_SCOPE=all pauses every session' && ok "the plan under scope background says a front agent is never paused, and how to change it" || bad "dry run, scope background: $OUT"
age_clock "$UE" 100; OUT=$(SALA_PAUSE_AFTER=off "$SALA" revive --force --only sala-test-e 2>&1)
untouched "$UE" && [ "$(starts "$UE")" = 1 ] && has "$OUT" "registry says 'busy'" && ok "SALA_PAUSE_AFTER=off: the old wait, nothing sent" || bad "off: escs $(escs "$UE") $OUT"
wait_lock; OUT=$(SALA_PAUSE_SCOPE=off "$SALA" revive --force --only sala-test-e 2>&1)
untouched "$UE" && [ "$(starts "$UE")" = 1 ] && ok "SALA_PAUSE_SCOPE=off: nothing sent" || bad "scope off: escs $(escs "$UE") $OUT"
wait_lock; OUT=$(env SALA_PAUSE_SCOPE=background "$SALA" revive --force --only sala-test-e 2>&1)
untouched "$UE" && [ "$(starts "$UE")" = 1 ] && ok "scope background: a front agent (no back-agent role) waits as before, nothing sent" || bad "scope background: escs $(escs "$UE") $OUT"
wait_lock; OUT=$(SALA_PAUSE_SCOPE=background "$SALA" revive --force --only sala-test-e 2>&1)
untouched "$UE" && [ "$(starts "$UE")" = 1 ] && ok "SALA_PAUSE_SCOPE=background: a session with no back-agent role waits as before" || bad "scope background: escs $(escs "$UE") $OUT"
wait_lock

echo "== w: a deferred pane (watch) is paused once its clock has run out"
now=$(date +%s)
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' sala-test-w "$((now - 600))" "background work is running (a subagent)" "$(cpid w)" 1 - 0 0 0 > "$SALA_DEFERRED"
rm -f "$PD/$UW.wait" "$PD/$UW.tried"
"$SALA" watch >/dev/null 2>&1
[ -s "$PD/$UW.wait" ] && untouched "$UW" && [ "$(starts "$UW")" = 1 ] && ok "watch's first look starts the clock and sends nothing" || bad "watch 1: $(ls "$PD") escs $(escs "$UW")"
grep -qF "$UW" "$HM" 2>/dev/null && ok "and holds its inbox while it waits" || bad "no hold for the deferred pane: $(cat "$HM" 2>/dev/null)"
age_clock "$UW" 100; "$SALA" watch >/dev/null 2>&1
has "$(slurp "$WLOG")" 'sala-test-w held' && has "$(slurp "$WLOG")" "pause's deadline" && ok "the next look: the deadline reached, revive --only asked to pause it (watch's log)" || bad "watch log: $(tail -5 "$WLOG")"
waitfor '[ "$(starts "$UW")" = 2 ]' 40 && [ "$(terms "$UW")" = 1 ] && [ "$(escs "$UW")" = 0 ] && ok "the claude stopped with no Escape, the pane relaunched" || bad "w: terms $(terms "$UW") escs $(escs "$UW") starts $(starts "$UW")"
grep -qF "$UW" "$NOTES" && ok "its note is written" || bad "no note for w: $(cat "$NOTES")"
[ ! -s "$SALA_DEFERRED" ] && ok "the row left the deferred list (relaunched)" || bad "deferred: $(cat "$SALA_DEFERRED")"

echo "== w again: a LATER relaunch of the same, now idle and unpaused, pane never says it was paused"
[ -s "$PD/$UW.resumed" ] && ok "(control: the earlier pause's marker is still on record, young)" || bad "no .resumed marker to test against: $(ls "$PD")"
revive_only sala-test-w
waitfor '[ "$(starts "$UW")" = 3 ]' 40 && fake_up sala-test-w && has "$OUT" 'sala-test-w:0: 9.9.9 → 9.9.9' && ok "a plain relaunch of the idle pane ran (same conversation)" || bad "relaunch 2: starts $(starts "$UW") $OUT"
has "$OUT" 'paused at' && bad "the later relaunch's row carries the earlier pause: $OUT" || ok "its row does not say paused"
[ ! -e "$PD/$UW.resumed" ] && [ ! -e "$PD/$UW.paused" ] && ok "the earlier pause's marker is gone" || bad "pause files: $(ls "$PD")"
[ "$(grep -c "$UW" "$NOTES" 2>/dev/null)" = 1 ] && [ "$(terms "$UW")" = 1 ] && [ "$(typed "$UW" /exit)" = 1 ] && ok "no second note; the idle pane left by /exit, not by a signal" || bad "notes/terms: $(grep -c "$UW" "$NOTES") $(terms "$UW") /exit $(typed "$UW" /exit)"
[ -z "$(pause_words "$UW")" ] && ok "pause_words reads nothing for it, for the closure lines read after this relaunch either" || bad "pause_words: $(pause_words "$UW")"
wait_lock

echo "== r: the retry worker wakes for the pause's deadline, not at its next SALA_RETRY_EVERY (300 s)"
revive_only sala-test-r; age_clock "$UR" 100; wait_lock
RP=$(tmux display -p -t sala-test-r '#{pane_id}'); : > "$POSTS"
setsid "$SALA" revive --retry-worker --force -- "$RP|sala-test-r|sala-test-r:0|$(cpid r)" </dev/null >> "$HOME/worker.log" 2>&1 &
waitfor '[ "$(starts "$UR")" = 2 ]' 120 && [ "$(terms "$UR")" = 1 ] && [ "$(escs "$UR")" = 0 ] && ok "the worker tried the pane at the clock's deadline (a sleep of 30 s, not 300 s) and the pause relaunched it" || bad "r: starts $(starts "$UR") terms $(terms "$UR") $(tail -5 "$HOME/worker.log")"
waitfor 'has "$(slurp "$HOME/worker.log")" "sala-test-r:0: relaunched on"' 30 && has "$(slurp "$HOME/worker.log")" 'paused — its running turn was cut' && ok "the worker's log says the pane was paused and relaunched" || bad "worker log: $(tail -5 "$HOME/worker.log")"
waitfor 'has "$(slurp "$POSTS")" "paused at"' 60 && ok "the closure post says the session was paused" || bad "closure: $(slurp "$POSTS")"

echo "== q: a pane that said ready but is still busy, past its clock: the worker pauses it at once (no first-pass floor, no SALA_READY_WAIT of ${SALA_READY_WAIT}s first)"
revive_only sala-test-q; age_clock "$UQ" 100; wait_lock
mkdir -p "$SALA_READY_DIR"; date +%s > "$SALA_READY_DIR/$UQ"
QP=$(tmux display -p -t sala-test-q '#{pane_id}'); T0=$(date +%s)
setsid "$SALA" revive --retry-worker --force -- "$QP|sala-test-q|sala-test-q:0|$(cpid q)" </dev/null >> "$HOME/worker-q.log" 2>&1 &
waitfor '[ "$(starts "$UQ")" = 2 ]' 120 && [ "$(terms "$UQ")" = 1 ] && [ "$(escs "$UQ")" = 0 ] && ok "the ready pane was paused and relaunched" || bad "q: starts $(starts "$UQ") terms $(terms "$UQ") $(tail -5 "$HOME/worker-q.log")"
[ $(( $(date +%s) - T0 )) -lt "$SALA_READY_WAIT" ] && ok "within $(( $(date +%s) - T0 )) s: before the ready wait of ${SALA_READY_WAIT} s alone would have run out (it was 30 s + that, serially per pane)" || bad "q: the pause took $(( $(date +%s) - T0 )) s"
wait_lock

echo "== the set and the op's result carry the pause"
set_create 9999-1 Recycle all 2 0 9.9.9 1 "out=sala-test-a"
set_paused 9999-1 "sala-test-a: paused at 13:12 after 15 min of holding the relaunch"
[ "$(set_val 9999-1 paused)" = "sala-test-a: paused at 13:12 after 15 min of holding the relaunch" ] && ok "set_paused records the line in the set" || bad "set: $(cat "$SALA_SET_DIR/9999-1")"
set_paused 0000-none "x" ; [ ! -e "$SALA_SET_DIR/0000-none" ] && ok "no set, no line" || bad "a set was made"
grep -q 'OP_PL+=("$y")' "$ROOT/lib/op.sh" && grep -q 'set_vals "$set" paused' "$ROOT/lib/op.sh" && ok "op_finish names the paused sessions in the post and in the hearing session's line" || bad "op.sh does not read the set's paused lines"

[ "$fail" = 0 ] && echo "pause: all passed" || echo "pause: FAILED"
exit "$fail"
