#!/usr/bin/env bash
# The relaunch permission mode (Thu Oct 29th 2026; lib/common.sh `permission_mode_args`, `resume_cmd`, lib/spawn.sh): a
# `claude --resume <uuid>` restores the permissionMode its transcript recorded and ignores the settings' `permissions.defaultMode`, so
# every line sala types to relaunch an interactive claude carries the settings' defaultMode as `--permission-mode <mode>`.
# Checked here: the helper on a table of settings files (a mode set, `default`, no defaultMode, no file, a file that does not parse, a
# garbage value naming nothing the CLI takes, a value that is not a string; the file under $CLAUDE_CONFIG_DIR; the subscription-2 lane reading its
# own directory); resume_cmd's line with and without the flag, and with the lane's own
# arguments before it; the real thing, argv of the relaunched fake claude read from /proc/<pid>/cmdline after `recycle --force`
# (revive's path) and after `spawn --fork` (a fork is a resume; a plain new spawn reads the settings itself and gets no flag).
# On the same paths, the environment that turns the CLI's resume-from-summary question off (resume_env_prefix), read from
# /proc/<pid>/environ: a resume carries it, a new spawn does not.
# The CLI's other question, "Resume this conversation?", has no such switch: a relaunched pane that shows it with the cursor on
# Resume gets one Enter (resume_dialog_up, resume_dialog_answer), and no other screen or pane gets a key.
# A third startup question, "Try the new fullscreen renderer?" (2.1.341; no documented switch turns it off short of choosing a renderer, which
# would change the one the session uses), is answered "Not now" (renderer_question_key, startup_question_answer): the pane keeps its renderer
# and the session starts. At most two keys per question, each after a look, none to another screen, none into a pane in copy mode.
# The window "Teach auto mode about your environment?" over an idle session is answered "Not now" before a relaunch's prompt check
# (auto_mode_question_key, auto_mode_question_clear): one key at most, only for an idle claude with an empty input box.
# Isolated HOME, a private tmux socket, the compiled fake claude. Usage: bash tests/permmode.sh   (exit 0 = pass; ~60 s)
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # short timings, ok/bad/waitfor, fake_up, uuid, kill_fake_claude, tmux_socket_rm
sandbox_init --tmux --fake-claude
as_op_unit   # the guarded verbs this suite runs itself stand for the queue's runner (tests/lib.sh, 5)
FAKEBIN="$HOME/.local/share/claude/versions/9.9.9"
RLOG="$HOME/.claude/salamander-revive.log"
fail=0
lib_r common.sh
# shellcheck source=/dev/null
. "$LIB_FILE"
wait_lock() { lock_wait "$HOME/.claude/salamander-recycle.lock" 80; }
SET="$HOME/.claude/settings.json"
setmode() { printf '{"model":"opus","permissions":{"allow":["Bash(ls)"],"defaultMode":"%s"}}\n' "$1" > "$SET"; }   # <mode> → the user settings with that defaultMode
argv_of() { [ -n "${1:-}" ] && tr '\0' ' ' < "/proc/$1/cmdline" 2>/dev/null; }                                                      # <pid> → its argv, space-separated
noask_of() { [ -n "${1:-}" ] && tr '\0' '\n' < "/proc/$1/environ" 2>/dev/null | grep -qx "$NOASK"; }                          # <pid> → its environment turns the question off
NOASK=CLAUDE_CODE_RESUME_TOKEN_THRESHOLD=999999999
unset CLAUDE_CODE_RESUME_TOKEN_THRESHOLD
U1=$(uuid 1); U2=$(uuid 2); UF=$(uuid 7)

echo "== permission_mode_args: the settings file read, the value checked"
rm -f "$SET"
[ -z "$(permission_mode_args subscription-1)" ] && ok "no settings file: nothing" || bad "no file: '$(permission_mode_args subscription-1)'"
printf '{"model":"opus"}\n' > "$SET"
[ -z "$(permission_mode_args subscription-1)" ] && ok "a file with no permissions block: nothing" || bad "no block: '$(permission_mode_args subscription-1)'"
printf '{"permissions":{"allow":[]}}\n' > "$SET"
[ -z "$(permission_mode_args subscription-1)" ] && ok "permissions without defaultMode: nothing" || bad "no defaultMode: '$(permission_mode_args subscription-1)'"
setmode bypassPermissions
[ "$(permission_mode_args subscription-1)" = " --permission-mode bypassPermissions" ] && ok "defaultMode bypassPermissions: ' --permission-mode bypassPermissions'" || bad "bypass: '$(permission_mode_args subscription-1)'"
for m in default acceptEdits plan auto dontAsk manual; do
    setmode "$m"; [ "$(permission_mode_args subscription-1)" = " --permission-mode $m" ] && ok "defaultMode $m passes" || bad "$m: '$(permission_mode_args subscription-1)'"
done
setmode 'rm -rf /; x'
out=$(permission_mode_args subscription-1 2>"$HOME/err.txt"); err=$(slurp "$HOME/err.txt")
[ -z "$out" ] && has "$err" "unknown mode" && ok "a garbage value: nothing typed, a note on stderr" || bad "garbage: out='$out' err='$err'"
setmode 'BypassPermissions'
[ -z "$(permission_mode_args subscription-1 2>/dev/null)" ] && ok "the wrong case is not a mode: nothing" || bad "case: '$(permission_mode_args subscription-1 2>/dev/null)'"
printf '{"permissions":{"defaultMode":7}}\n' > "$SET"
[ -z "$(permission_mode_args subscription-1 2>/dev/null)" ] && ok "a value that is not a string: nothing" || bad "number: '$(permission_mode_args subscription-1 2>/dev/null)'"
printf '{"permissions": {"defaultMode": "plan"' > "$SET"
[ -z "$(permission_mode_args subscription-1 2>/dev/null)" ] && ok "a file that does not parse: nothing" || bad "unparseable: '$(permission_mode_args subscription-1 2>/dev/null)'"
printf '["bypassPermissions"]\n' > "$SET"
[ -z "$(permission_mode_args subscription-1 2>/dev/null)" ] && ok "a file that is not an object: nothing" || bad "not an object: '$(permission_mode_args subscription-1 2>/dev/null)'"
setmode plan; mkdir -p "$HOME/cfg"; printf '{"permissions":{"defaultMode":"acceptEdits"}}\n' > "$HOME/cfg/settings.json"
[ "$(CLAUDE_CONFIG_DIR=$HOME/cfg permission_mode_args subscription-1)" = " --permission-mode acceptEdits" ] && ok "CLAUDE_CONFIG_DIR is honored over ~/.claude" || bad "config dir: '$(CLAUDE_CONFIG_DIR=$HOME/cfg permission_mode_args subscription-1)'"
mkdir -p "$HOME/.claude-team"; printf '{"permissions":{"defaultMode":"dontAsk"}}\n' > "$HOME/.claude-team/settings.json"; SALA_LANE_TEAM_DIR="$HOME/.claude-team"
[ "$(permission_mode_args subscription-2)" = " --permission-mode dontAsk" ] && [ "$(permission_mode_args subscription-1)" = " --permission-mode plan" ] && ok "the subscription-2 lane reads its own directory (dontAsk), subscription-1 reads ~/.claude (plan)" || bad "subscription-2: '$(permission_mode_args subscription-2)' subscription-1: '$(permission_mode_args subscription-1)'"

echo "== resume_cmd: the flag last, the lane's own arguments before it"
rm -f "$SET"
[ "$(resume_cmd "$U1")" = "$(lane_env_prefix subscription-1)$(mod_env_prefix)$(resume_env_prefix)claude --resume $U1" ] && ok "no defaultMode: the line as before" || bad "plain: $(resume_cmd "$U1")"
setmode bypassPermissions
[ "$(resume_cmd "$U1")" = "$(lane_env_prefix subscription-1)$(mod_env_prefix)$(resume_env_prefix)claude --resume $U1 --permission-mode bypassPermissions" ] && ok "defaultMode set: --permission-mode bypassPermissions ends the line" || bad "bypass line: $(resume_cmd "$U1")"
[ "$(resume_cmd "$U1" "" named | grep -c -- '--permission-mode')" = 1 ] && ok "the flag appears once" || bad "count: $(resume_cmd "$U1")"
mkdir -p "$HOME/.config/claude-lanes"; : > "$HOME/.config/claude-lanes/api-mcp.json"; export SALA_LANE_API_MCP_CONFIG="$HOME/.config/claude-lanes/api-mcp.json"
r=$(lane_args bedrock)$(permission_mode_args bedrock)
[[ $r == " --settings '"*"' --mcp-config $SALA_LANE_API_MCP_CONFIG --permission-mode bypassPermissions" ]] && ok "after the lane's --mcp-config" || bad "lane args then mode: '$r'"
unset SALA_LANE_API_MCP_CONFIG
setmode 'nonsense'
[ "$(resume_cmd "$U1" 2>/dev/null)" = "$(lane_env_prefix subscription-1)$(mod_env_prefix)$(resume_env_prefix)claude --resume $U1" ] && ok "a garbage defaultMode: the line as before" || bad "garbage line: $(resume_cmd "$U1" 2>/dev/null)"

echo "== resume_cmd turns the resume-from-summary question off, so a relaunch never waits on it and resumes in full"
has "$(resume_cmd "$U1" 2>/dev/null)" "$NOASK claude --resume $U1" && ok "the line carries $NOASK" || bad "no threshold: $(resume_cmd "$U1" 2>/dev/null)"

echo "== a recycle (revive's path) brings the pane back with the flag; with no defaultMode, without it"
mk() { local n="$1" u="$2"; shift 2; $T new-session -d -s "sala-test-$n" -c "$HOME" -e FAKE_SESSION_ID="$u" -e FAKE_NAME="sala-test-$n" -e FAKE_LOG="$FAKE_LOG" "$@"; $T send-keys -t "sala-test-$n" 'claude' Enter; }
mk a "$U1"; fake_up sala-test-a || bad "the fake under sala-test-a did not come up"
a0=$(argv_of "$(cpid a)")
has "$a0" "--permission-mode" && bad "the by-hand launch already had the flag: $a0" || ok "the first launch (by hand) carries no flag: $a0"
noask_of "$(cpid a)" && bad "the by-hand launch already had the threshold" || ok "the by-hand launch has no resume threshold"
setmode bypassPermissions
"$SALA" recycle --force >/dev/null 2>&1 || bad "recycle --force did not start"
waitfor '[ "$(starts "$U1")" = 2 ]' 60 && ok "relaunched by the recycle" || bad "starts after recycle: $(starts "$U1") $(tail -20 "$RLOG")"
wait_lock; fake_up sala-test-a
a1=$(argv_of "$(cpid a)")
has "$a1" "--resume $U1" && has "$a1" "--permission-mode bypassPermissions" && ok "the relaunched claude's argv: $a1" || bad "argv after recycle: $a1"
noask_of "$(cpid a)" && ok "the relaunched claude's environment has $NOASK" || bad "recycle: the relaunched claude lacks $NOASK"
rm -f "$SET"
"$SALA" recycle --force >/dev/null 2>&1 || bad "second recycle --force did not start"
waitfor '[ "$(starts "$U1")" = 3 ]' 60 && ok "relaunched again" || bad "starts after second recycle: $(starts "$U1") $(tail -20 "$RLOG")"
wait_lock; fake_up sala-test-a
a2=$(argv_of "$(cpid a)")
has "$a2" "--resume $U1" && ! has "$a2" "--permission-mode" && ok "defaultMode unset: the relaunch has no flag: $a2" || bad "argv after unset: $a2"
printf '{"permissions":{"defaultMode":"x y"}}\n' > "$SET"
"$SALA" recycle --force >/dev/null 2>&1 || bad "third recycle --force did not start"
waitfor '[ "$(starts "$U1")" = 4 ]' 60 && ok "relaunched a third time" || bad "starts after third recycle: $(starts "$U1") $(tail -20 "$RLOG")"
wait_lock; fake_up sala-test-a
a3=$(argv_of "$(cpid a)")
has "$a3" "--resume $U1" && ! has "$a3" "--permission-mode" && ok "a garbage defaultMode: the relaunch has no flag: $a3" || bad "argv after garbage: $a3"

echo "== the \"Resume this conversation?\" screen is told from every other screen"
# the screen as Claude Code 2.1.341 draws it, in an 80-column pane; narrow: the second choice cut off, its note wrapped
DLG='────────────────────────────────────────
  Resume this conversation?

  This conversation has been inactive for 7h and is 380k tokens long.
  Resuming it will use about 6% of your 5-hour usage limit.

  ❯ 1. Resume
    2. Start a new conversation  Claude can look this one up if you refer to it
                                 later

  enter to confirm · esc to resume'
NARROW='  Resume this conversation?

  ❯ 1. Resume
    2. Start a new conversa…  Claude can
                              look this
                              one up if
                              you refer to
                              it later

  enter to confirm · esc to resume'
ON_NEW=${DLG/❯ 1. Resume/  1. Resume}; ON_NEW=${ON_NEW/  2. Start/❯ 2. Start}
NO_CURSOR=${DLG/❯ 1. Resume/  1. Resume}
QUOTED="$DLG
────────────────────────────────────────
❯
────────────────────────────────────────
  ? for shortcuts"
SUMMARY='  This session is 6h 47m old and 165.4k tokens.

  ❯ 1. Resume from summary (instant, recommended)
    2. Resume full session as-is
    3. Don'\''t ask again

  Enter to confirm · Esc to cancel'
OTHER='  Switch model?

  ❯ 1. Yes, switch
    2. No, keep the current model

  Enter to confirm · Esc to cancel'
shows() {  # <text> → a pane "scr" showing that text
    $T kill-session -t scr 2>/dev/null; printf '%s\n' "$1" > "$HOME/scr.txt"
    $T new-session -d -s scr -x 80 -y 40 "cat '$HOME/scr.txt'; exec sleep 60"
    waitfor '[ -n "$($T capture-pane -p -t scr 2>/dev/null | tr -d " \n")" ]' 10
}
shows "$DLG";    resume_dialog_up scr && ok "the dialog, cursor on Resume" || bad "the dialog was not seen: $($T capture-pane -p -t scr)"
shows "$NARROW"; resume_dialog_up scr && ok "the dialog in a narrow pane" || bad "the narrow dialog was not seen"
for c in ON_NEW:"the cursor on Start a new conversation" NO_CURSOR:"no cursor on any choice" QUOTED:"the dialog's text above an input box" SUMMARY:"the resume-from-summary menu" OTHER:"another dialog"; do
    v=${c%%:*}; shows "${!v}"; resume_dialog_up scr && bad "taken for the dialog: ${c#*:}" || ok "not it: ${c#*:}"
done
$T kill-session -t scr 2>/dev/null

echo "== the \"Try the new fullscreen renderer?\" question is told from every other screen"
# the question as the CLI's strings and docs give it (its title, its bullets, a "Not now" choice); the layout around them is a guess, so the
# matcher reads the title, the choice row by its words, and the select's footer
RQ='  Try the new fullscreen renderer?

  Flicker-free output
  Mouse support: click to move your cursor or expand results
  Selected text auto-copies to your clipboard

  ❯ 1. Yes, try it
    2. Not now

  Enter to confirm · Esc to cancel'
RQ_ON_NOT=${RQ/❯ 1. Yes, try it/  1. Yes, try it}; RQ_ON_NOT=${RQ_ON_NOT/  2. Not now/❯ 2. Not now}
RQ_PLAIN='  Try the new fullscreen renderer?

  ❯ Yes, try it
    Not now

  Enter to confirm · Esc to cancel'
RQ_NO_CHOICE=${RQ/    2. Not now/    2. Maybe later}
RQ_QUOTED="$RQ
────────────────────────────────────────
❯
────────────────────────────────────────
  ? for shortcuts"
shows "$RQ";          [ "$(renderer_question_key scr)" = 2 ] && ok "the question: key 2 (Not now)" || bad "the question: key '$(renderer_question_key scr)'"
shows "$RQ_ON_NOT";   [ "$(renderer_question_key scr)" = Enter ] && ok "the cursor on Not now: Enter" || bad "cursor on Not now: key '$(renderer_question_key scr)'"
shows "$RQ_PLAIN";    [ -z "$(renderer_question_key scr)" ] && ok "no numbers and the cursor elsewhere: no key" || bad "plain rows: key '$(renderer_question_key scr)'"
for c in RQ_NO_CHOICE:"the question with no Not now choice" RQ_QUOTED:"the question's text above an input box" DLG:"the resume dialog" OTHER:"another dialog"; do
    v=${c%%:*}; shows "${!v}"; [ -z "$(renderer_question_key scr)" ] && ok "no key: ${c#*:}" || bad "keyed for the question: ${c#*:} '$(renderer_question_key scr)'"
done
shows "$RQ"; resume_dialog_up scr && bad "the renderer question read as the resume dialog" || ok "the question is not the resume dialog"
$T kill-session -t scr 2>/dev/null

echo "== a relaunched pane that shows the dialog is answered Resume, once, and the log says so"
export SALA_RESUME_DIALOG_WAIT=5
U3=$(uuid 3); PF="$HOME/prompt-d.txt"; KEYS="$HOME/prompt-keys.txt"
keys() { tr '\n' ' ' < "$KEYS" 2>/dev/null; }
answered() { grep -c 'answered "Resume this conversation?" with Resume' "$RLOG" 2>/dev/null; }
mk d "$U3" -e FAKE_PROMPT_FILE="$PF" -e FAKE_PROMPT_KEY_LOG="$KEYS" -e FAKE_PROMPT_ONCE=1; fake_up sala-test-d || bad "the fake under sala-test-d did not come up"
printf '%s\n' "$DLG" > "$PF"; : > "$KEYS"   # the running claude waits for input; the relaunched one draws the dialog
"$SALA" recycle --force >/dev/null 2>&1 || bad "recycle --force did not start"
waitfor '[ "$(starts "$U3")" = 2 ]' 60 && ok "relaunched by the recycle" || bad "starts after recycle: $(starts "$U3") $(tail -20 "$RLOG")"
waitfor '[ -s "$KEYS" ]' 30; wait_lock
[ "$(keys)" = "enter " ] && ok "the dialog got one Enter" || bad "keys: '$(keys)' $(tail -20 "$RLOG")"
[ "$(answered)" = 1 ] && ok "the log says sala answered it" || bad "log lines: $(answered) $(tail -20 "$RLOG")"

echo "== with the cursor elsewhere, the relaunched pane gets no key"
[ -s "$KEYS" ] || { $T send-keys -t sala-test-d x; sleep 1; }   # a dialog nobody answered is cleared, so the rest runs
fake_up sala-test-d
printf '%s\n' "$ON_NEW" > "$PF"; : > "$KEYS"
"$SALA" recycle --force >/dev/null 2>&1 || bad "recycle --force did not start"
waitfor '[ "$(starts "$U3")" = 3 ]' 60 && ok "relaunched by the recycle" || bad "starts after recycle: $(starts "$U3") $(tail -20 "$RLOG")"
wait_lock
[ -z "$(keys)" ] && ok "no key was sent" || bad "keys: '$(keys)'"

echo "== a pane sala did not just relaunch gets no key, though it shows the dialog"
: > "$KEYS"; $T send-keys -t sala-test-d x; waitfor '[ -s "$KEYS" ]' 10; sleep 1   # the test's own key clears the screen of the case above
printf '%s\n' "$DLG" > "$PF"; : > "$KEYS"
$T send-keys -t sala-test-d y Enter; waitfor '$T capture-pane -p -t sala-test-d | grep -q "❯ 1. Resume"' 10 || bad "the dialog did not come up"   # the fake draws it before it reads again
"$SALA" recycle --force >/dev/null 2>&1 || bad "recycle --force did not start"
sleep 2; wait_lock
[ -z "$(keys)" ] && [ "$(starts "$U3")" = 3 ] && ok "not relaunched, and no key was sent" || bad "keys: '$(keys)' starts: $(starts "$U3")"
$T kill-session -t sala-test-d

echo "== spawn --fork answers it too, before it types anything else"
echo '{"type":"user"}' > "$HOME/.claude/projects/x/$UF.jsonl"
printf '%s\n' "$DLG" > "$PF"; : > "$KEYS"; TYPED="$HOME/typed-k.txt"
for kv in FAKE_PROMPT_FILE="$PF" FAKE_PROMPT_KEY_LOG="$KEYS" FAKE_PROMPT_ONCE=1 FAKE_TYPED_LOG="$TYPED" FAKE_SESSION_ID="$(uuid 4)" FAKE_NAME=sala-test-k; do $T set-environment -g "${kv%%=*}" "${kv#*=}"; done
out=$("$SALA" spawn sala-test-k --cwd "$HOME" --fork "$UF" 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(keys)" = "enter " ] && ok "the fork's dialog got one Enter" || bad "fork ($rc): keys '$(keys)' / $out"
grep -q '/rename sala-test-k' "$TYPED" 2>/dev/null && ok "/rename reached the input box after it" || bad "typed: $(cat "$TYPED" 2>/dev/null)"
for k in FAKE_PROMPT_FILE FAKE_PROMPT_KEY_LOG FAKE_PROMPT_ONCE FAKE_TYPED_LOG; do $T set-environment -gu "$k"; done

$T kill-session -t sala-test-k 2>/dev/null   # its fake carries the prompt file's variables: a recycle would show it the screens below
echo "== a relaunch held by the renderer question is answered Not now, once"
rlog_n() { grep -c "$1" "$RLOG" 2>/dev/null; }
U5=$(uuid 5); U6=$(uuid 6)
mk r "$U5" -e FAKE_PROMPT_FILE="$PF" -e FAKE_PROMPT_KEY_LOG="$KEYS" -e FAKE_PROMPT_ONCE=1; fake_up sala-test-r || bad "the fake under sala-test-r did not come up"
printf '%s\n' "$RQ" > "$PF"; : > "$KEYS"
"$SALA" recycle --force >/dev/null 2>&1 || bad "recycle --force did not start"
waitfor '[ "$(starts "$U5")" = 2 ]' 60 && ok "relaunched by the recycle" || bad "starts after recycle: $(starts "$U5") $(tail -20 "$RLOG")"
waitfor '[ -s "$KEYS" ]' 30; wait_lock
[ "$(keys)" = "2 " ] && ok "the question got one key, 2 (Not now)" || bad "keys: '$(keys)' $(tail -20 "$RLOG")"
[ "$(rlog_n 'renderer question: answered')" = 1 ] && ok "the log says sala answered it" || bad "log: $(tail -20 "$RLOG")"
$T kill-session -t sala-test-r 2>/dev/null

echo "== the resume dialog, then the renderer question, the repaint slow: one key each, none to the wrong screen"
mk s "$U6" -e FAKE_PROMPT_FILE="$PF" -e FAKE_PROMPT_KEY_LOG="$KEYS" -e FAKE_PROMPT_ONCE=1 -e FAKE_PROMPT_DELAY_MS=1500 -e FAKE_PROMPT_NEXT="$HOME/next-s.txt"; fake_up sala-test-s || bad "the fake under sala-test-s did not come up"
printf '%s\n' "$DLG" > "$PF"; printf '%s\n' "$RQ" > "$HOME/next-s.txt"; : > "$KEYS"
"$SALA" recycle --force >/dev/null 2>&1 || bad "recycle --force did not start"
waitfor '[ "$(starts "$U6")" = 2 ]' 60 && ok "relaunched by the recycle" || bad "starts after recycle: $(starts "$U6") $(tail -20 "$RLOG")"
waitfor '[ "$(keys)" = "enter 2 " ]' 40; wait_lock
[ "$(keys)" = "enter 2 " ] && ok "Enter for Resume, 2 for the renderer question, nothing else" || bad "keys: '$(keys)' $(tail -20 "$RLOG")"
$T kill-session -t sala-test-s 2>/dev/null

echo "== a pane in copy mode is taken out of it before a key is sent; a question that stays gets two keys at most"
KEYF="$HOME/scr-keys.txt"
shows_keys() {  # <text> → a pane "scr" showing that text, then logging each key it reads, one per line (Enter as "enter")
    $T kill-session -t scr 2>/dev/null; printf '%s\n' "$1" > "$HOME/scr.txt"; : > "$KEYF"
    $T new-session -d -s scr -x 80 -y 40 "cat '$HOME/scr.txt'; while IFS= read -rsn1 k; do printf '%s\\n' \"\${k:-enter}\" >> '$KEYF'; done"
    waitfor '$T capture-pane -p -t scr 2>/dev/null | grep -q "Not now"' 10
}
shows_keys "$RQ"; $T copy-mode -t scr
[ "$($T display -p -t scr '#{pane_in_mode}')" = 1 ] && ok "the pane is in copy mode" || bad "copy mode did not start"
SALA_STARTUP_ANSWER_WAIT=1 startup_question_answer scr renderer; sleep 1   # this pane never clears the question: every key it reads is logged, and it stays
[ "$($T display -p -t scr '#{pane_in_mode}')" = 0 ] && ok "copy mode was left" || bad "the pane is still in copy mode"
[ "$(tr '\n' ' ' < "$KEYF")" = "2 2 " ] && ok "both keys reached the pane (none went into the mode), and a question that stayed got two at most" || bad "keys: '$(tr '\n' ' ' < "$KEYF")'"
$T kill-session -t scr 2>/dev/null
unset SALA_RESUME_DIALOG_WAIT

echo "== the \"Teach auto mode about your environment?\" window is told from every other screen"
printf -v R '%80s' ''; R=${R// /─}; NL=$'\n'
BOXROW=$'❯\xc2\xa0'   # the input box's empty row, as the CLI draws it: the mark and a no-break space
NAMED="${R:0:66} sala-test ──"
BOX="$NAMED
$BOXROW
$R
  ⏵⏵ auto mode on (shift+tab to cycle)"
TITLE='  Teach auto mode about your environment?
  Auto mode works better when it knows your environment. Takes about a minute.'
FOOT='  enter to confirm · esc to cancel'
win() {  # <option row> <option row> <option row> → the window as drawn, over the input box
    printf '%s\n' "$R" "$TITLE" "$@" "$FOOT" "$R" "$BOX"
}
AM=$(win '  ❯ 1. Yes' '    2. Not now' "    3. Don't show again")
AM_ONE_RULE=${AM/"$FOOT$NL$R"/"$FOOT"}
[ "$AM_ONE_RULE" != "$AM" ] || bad "the one-rule variant is the window unchanged"
AM_BLANKS=$(printf '%s\n' "$R" '' "$TITLE" '' '  ❯ 1. Yes' '    2. Not now' "    3. Don't show again" '' "$FOOT" '' "$R" '' "$BOX")
AM_ON_NOT=$(win '    1. Yes' '  ❯ 2. Not now' "    3. Don't show again")
AM_LAST=$(win '  ❯ 1. Yes' "    2. Don’t show again" '    3. Not now')
AM_FIRST=$(win '    1. Not now' "  ❯ 2. Don't show again" '    3. Yes')
for c in AM:2:"as drawn" AM_ONE_RULE:2:"with no bottom rule of its own" AM_BLANKS:2:"with blank rows inside" AM_ON_NOT:Enter:"with the cursor on Not now" AM_LAST:3:"with Not now last" AM_FIRST:1:"with Not now first"; do
    v=${c%%:*}; w=${c#*:}; shows "${!v}"; k=$(auto_mode_question_key scr)
    [ "$k" = "${w%%:*}" ] && ok "the window ${w#*:}: key ${w%%:*}" || bad "the window ${w#*:}: key '$k'"
done
AM_NO_FOOT=${AM/"$FOOT"$'\n'/}
AM_TWO=${AM/$'\n'"    3. Don't show again"/}
AM_NO_TOP=${AM#"$R"$'\n'}
AM_FOUR=${AM/"    3. Don't show again"/"    3. Don't show again"$'\n'"    4. Ask later"}
QUOTE=$(printf '%s\n' "$TITLE" '  ❯ 1. Yes' '    2. Not now' "    3. Don't show again" "$FOOT")
AM_QUOTED="● the window says:
$QUOTE

$BOX"
AM_QUOTED_RULES="● the window says:
  ${R:2}
$QUOTE
  ${R:2}

$BOX"
PERM="  Bash command
  Do you want to proceed?
  ❯ 1. Yes
    2. No

  Esc to cancel
$BOX"
for c in PERM:"a permission question" RQ:"the renderer question" DLG:"the resume dialog" AM_NO_FOOT:"no footer yet" AM_TWO:"no third option yet" AM_NO_TOP:"no top rule" AM_QUOTED:"the window's text quoted above the input box" AM_QUOTED_RULES:"the same quoted with its rules" AM_FOUR:"a fourth option"; do
    v=${c%%:*}; shows "${!v}"; [ -z "$(auto_mode_question_key scr)" ] && ok "no key: ${c#*:}" || bad "keyed for: ${c#*:} '$(auto_mode_question_key scr)'"
done

echo "== the window is read past the box of a command auto mode refused; the box itself gets no key"
SAYS='│ Claude says: tidy the sample folder'
SAYS3="$SAYS
│ then list what is left
│"
CMD='│ │ cd /tmp/sample-project && make tidy
│ │ printf "%s\n" done'
WHERE='│ in ~/sample/project'
LAST='╰ ctrl+x y this session · ctrl+x o once · ctrl+x d deny · Learn more'
RB="$SAYS$NL$CMD$NL$WHERE$NL$LAST"
boxed() { printf '%s' "${AM/"$FOOT$NL$R"/"$FOOT$NL$1"}"; }   # <box> → the window with that box between its footer and the input box
BX=$(boxed "$RB")
BX_NO_SAYS=$(boxed "$CMD$NL$WHERE$NL$LAST")
BX_SAYS3=$(boxed "$SAYS3$NL$CMD$NL$WHERE$NL$LAST")
BX_NO_LEARN=${BX/' · Learn more'/}
BX_WRAPPED=$(boxed "$SAYS$NL$CMD$NL$WHERE/with/a/long/tail$NL│ of/folders$NL$LAST")
BX_ON_NOT=${BX/'❯ 1. Yes'/'  1. Yes'}; BX_ON_NOT=${BX_ON_NOT/'  2. Not now'/'❯ 2. Not now'}
for c in BX:2:"as captured" BX_NO_SAYS:2:"with no Claude says row" BX_SAYS3:2:"with a three-row Claude says" BX_NO_LEARN:2:"without Learn more" BX_WRAPPED:2:"with a folder on two rows" BX_ON_NOT:Enter:"with the cursor on Not now"; do
    v=${c%%:*}; w=${c#*:}
    [ "${!v}" != "$AM" ] && { [ "$v" = BX ] || [ "${!v}" != "$BX" ]; } || bad "$v is not a variant of its own"
    shows "${!v}"; k=$(auto_mode_question_key scr)
    [ "$k" = "${w%%:*}" ] && ok "window and box ${w#*:}: key ${w%%:*}" || bad "window and box ${w#*:}: key '$k'"
done
# a box whose rows spell the whole window: the rules inside it as wide as the input box's below, so only the │ tells them apart
spelled() {  # <head of each row> [first row of the box] [command row] → the window's rows behind a box's │, then the input box
    local h=$1 r=${R:${#1}}
    [ -z "${2:-}" ] || printf '%s\n' "$2"
    printf '%s\n' "$h$r" "$h  Teach auto mode about your environment?" "$h  ❯ 1. Yes" "$h    2. Not now" "$h    3. Don't show again" "$h$FOOT" "$h$r"
    [ -z "${3:-}" ] || printf '%s\n' "$3"
    printf '%s\n' "$WHERE" "$LAST" "$r" "$BOXROW" "$r" '  ⏵⏵ auto mode on (shift+tab to cycle)'
}
BX_ALONE="● the sample is tidied.
$RB
$BOX"
BX_OTHER_WORD=${BX/'ctrl+x o once'/'ctrl+x o twice'}
BX_MORE_CHOICE=${BX/' · Learn more'/' · ctrl+x a always'}
BX_BLANK=${BX/"$FOOT$NL"/"$FOOT$NL$NL"}
BX_RULE=${BX/"$FOOT$NL"/"$FOOT$NL$R$NL"}
BX_BARE_ROW=$(boxed "$SAYS$NL│ │ make tidy${NL}plain words$NL│ │ make list$NL$WHERE$NL$LAST")
BX_NO_CMD=$(boxed "$SAYS$NL$WHERE$NL$LAST")
BX_NO_IN=$(boxed "$SAYS$NL$CMD$NL$LAST")
BX_NO_SAYS_HEAD=${BX/'Claude says: '/'Note: '}
BX_TWICE=$(boxed "$RB$NL$RB")
BX_ROW_FOOT=$(boxed "$SAYS$NL│ │ enter to confirm · esc to cancel$NL$WHERE$NL$LAST"); BX_ROW_FOOT=${BX_ROW_FOOT/"$FOOT$NL"/}
BX_SPELLED=$(spelled '│ │ ')
BX_SAYS_SPELLED=$(spelled '│ ' '│ Claude says: the screen showed' '│ │ make tidy')
for c in BX_ALONE:"the box alone" BX_OTHER_WORD:"another word in the last row" BX_MORE_CHOICE:"an extra choice in the last row" BX_BLANK:"a blank row between footer and box" \
    BX_RULE:"a rule between footer and box" BX_BARE_ROW:"a row without a bar inside the box" BX_NO_CMD:"no command row" BX_NO_IN:"no folder row" BX_NO_SAYS_HEAD:"other rows above the command" \
    BX_TWICE:"the box twice" BX_ROW_FOOT:"no footer of the window's own, one inside the box" BX_SPELLED:"a box whose command spells the window" BX_SAYS_SPELLED:"a box whose Claude says spells the window"; do
    v=${c%%:*}; [ "${!v}" != "$BX" ] || bad "$v is the window and box unchanged"
    shows "${!v}"; [ -z "$(auto_mode_question_key scr)" ] && ok "no key: ${c#*:}" || bad "keyed for: ${c#*:} '$(auto_mode_question_key scr)'"
done

echo "== it is answered only over an idle claude with an empty box, with one key"
export SALA_STARTUP_ANSWER_WAIT=1
rlog_am() { grep -c "auto mode question: $1" "$RLOG" 2>/dev/null; }
scr_keys() { tr '\n' ' ' < "$KEYF"; }
mk q "$(uuid 7)"; fake_up sala-test-q || bad "the fake under sala-test-q did not come up"
QP=$(cpid q)
[ -z "$(is_idle_reason "$QP")" ] && ok "the fake beside it is idle" || bad "not idle: $(is_idle_reason "$QP")"
held() {  # <text> <what> → the helper on that screen sends nothing and leaves it as it was
    shows_keys "$1"; local before; before=$($T capture-pane -p -t scr)
    auto_mode_question_clear scr "$QP"; local rc=$?; sleep 1
    [ "$rc" = 1 ] && [ -z "$(scr_keys)" ] && [ "$($T capture-pane -p -t scr)" = "$before" ] && ok "no key, screen unchanged: $2" || bad "$2 ($rc): keys '$(scr_keys)'"
}
# each variant is checked to differ from the window as drawn
TYPED_AM=${AM/"$BOXROW"/"${BOXROW}half a message"}
TWO_AM=${AM/"$BOXROW"/"$BOXROW$NL  its second row"}
DIM_AM=${AM/"$BOXROW"/"$BOXROW"$'\e[2m'"run the tests"$'\e[0m'}
for v in TYPED_AM TWO_AM DIM_AM; do [ "${!v}" != "$AM" ] || bad "$v is the window unchanged"; done
held "$TYPED_AM" "a half-written message in the box"
held "$TWO_AM" "a two-row message with an empty first row"
ROW=$(slurp "$HOME/.claude/sessions/$QP.json")
printf '%s\n' "${ROW/\"status\":\"idle\"/\"status\":\"busy\"}" > "$HOME/.claude/sessions/$QP.json"
held "$AM" "a busy claude"
printf '%s\n' "$ROW" > "$HOME/.claude/sessions/$QP.json"
shows_keys "$AM"; auto_mode_question_clear scr ""; sleep 1
[ -z "$(scr_keys)" ] && ok "no claude pid: no key" || bad "no pid: keys '$(scr_keys)'"
: > "$RLOG"
shows_keys "$DIM_AM"   # this pane never clears the window
auto_mode_question_clear scr "$QP"; sleep 1
[ "$(scr_keys)" = "2 " ] && ok "a dim suggestion counts as an empty box; a window that stays got exactly one key" || bad "keys: '$(scr_keys)'"
[ "$(rlog_am answered)" = 0 ] && [ "$(rlog_am 'still showing')" = 1 ] && ok "the log says it is still showing, not answered" || bad "log: $(tail -5 "$RLOG")"
TWO_IN=${AM/"$BOXROW"/"${BOXROW}2"}   # the key landed in the box: the window still up, or redrawn so it no longer matches
for v in TWO_IN:"the window still up" TWO_IN_NO_FOOT:"the window no longer matching"; do
    TWO_IN_NO_FOOT=${TWO_IN/"$FOOT$NL"/}; [ "$TWO_IN_NO_FOOT" != "$TWO_IN" ] && [ "$TWO_IN" != "$AM" ] || bad "a redraw variant is unchanged"
    n=${v%%:*}; : > "$RLOG"
    $T kill-session -t scr 2>/dev/null; : > "$KEYF"; printf '%s\n' "$AM" > "$HOME/scr.txt"; printf '\033[2J\033[H%s\n' "${!n}" > "$HOME/scr2.txt"
    $T new-session -d -s scr -x 80 -y 40 "cat '$HOME/scr.txt'; IFS= read -rsn1 k; printf '%s\n' \"\$k\" >> '$KEYF'; cat '$HOME/scr2.txt'; exec sleep 60"
    waitfor '$T capture-pane -p -t scr 2>/dev/null | grep -q "Not now"' 10
    auto_mode_question_clear scr "$QP"
    [ "$(scr_keys)" = "2 " ] && [ "$(rlog_am answered)" = 0 ] && [ "$(rlog_am 'text is in the input box')" = 1 ] && ok "text in the box after the key, ${v#*:}: logged so, not answered" || bad "${v#*:}: keys '$(scr_keys)' log: $(tail -3 "$RLOG")"
done
DRAFTS="$HOME/.claude/feedback/drafts"; mkdir -p "$DRAFTS"
draft() { printf '{"id":"d1","status":"queued","source_session_id":"%s","title":"first","transcript_ref":null}\n' "$1" > "$DRAFTS/d1.json"; }   # <uuid> → one queued feedback draft
draft "$(uuid 7)"; shows_keys "$AM"
send_feedback_drafts scr "$(uuid 7)" >/dev/null 2>&1; rc=$?; sleep 1
[ "$rc" = 1 ] && [ -z "$(scr_keys)" ] && ok "the feedback drain does not start while the window shows: no key" || bad "drain over the window ($rc): keys '$(scr_keys)'"
printf '{"status":"sent"}\n' > "$DRAFTS/d1.json"
shows_keys "$AM"
send_feedback_drafts scr "$(uuid 7)" >/dev/null 2>&1; rc=$?; sleep 1
[ "$rc" = 0 ] && [ -z "$(scr_keys)" ] && ok "none queued, the window showing: 0, so nothing is reported unsent, and no key" || bad "no draft over the window ($rc): keys '$(scr_keys)'"
: > "$RLOG"; shows_keys "$BX"   # this pane never clears the window
auto_mode_question_clear scr "$QP"; sleep 1
[ "$(scr_keys)" = "2 " ] && ok "window and box: the clear sends exactly one key, 2" || bad "window and box, clear: keys '$(scr_keys)'"
draft "$(uuid 7)"; shows_keys "$BX"
send_feedback_drafts scr "$(uuid 7)" >/dev/null 2>&1; rc=$?; sleep 1
[ "$rc" = 1 ] && [ -z "$(scr_keys)" ] && ok "window and box: the feedback drain does not start" || bad "drain over window and box ($rc): keys '$(scr_keys)'"
shows_keys "$BX"
! send_feedback_drafts scr "$(uuid 7)" >/dev/null 2>&1 && auto_mode_question_clear scr "$QP"; sleep 1
[ "$(scr_keys)" = "2 " ] && ok "window and box: the drain guard and the clear together send one key, 2" || bad "guard and clear: keys '$(scr_keys)'"
rm -f "$DRAFTS/d1.json"
shows_keys "${PERM/2. No/2. Not now}"; $T copy-mode -t scr
startup_question_answer scr automode; rc=$?
[ "$rc" = 1 ] && [ "$($T display -p -t scr '#{pane_in_mode}')" = 1 ] && ok "a pane without the window is left in copy mode" || bad "other screen ($rc): in mode $($T display -p -t scr '#{pane_in_mode}')"
$T kill-session -t scr 2>/dev/null; $T kill-session -t sala-test-q
unset SALA_STARTUP_ANSWER_WAIT

echo "== a recycle answers the window and relaunches; a pane showing another question is still refused"
U7=$(uuid 12)
mk am "$U7" -e FAKE_PROMPT_FILE="$PF" -e FAKE_PROMPT_KEY_LOG="$KEYS" -e FAKE_PROMPT_ONCE=1 \
    -e FAKE_DRAFTS_PANEL="$ROOT/tests/fake-drafts-panel.py" -e FAKE_PANEL_LOG="$HOME/panel-am.log"; fake_up sala-test-am || bad "the fake under sala-test-am did not come up"
draws() {  # <text> <needle> → the running fake under sala-test-am shows that screen
    printf '%s\n' "$1" > "$PF"; : > "$KEYS"; $T send-keys -t sala-test-am Enter
    waitfor "\$T capture-pane -p -t sala-test-am | grep -qF '$2'" 10 || bad "the screen did not come up: $2"
}
: > "$RLOG"
draws "$AM" 'Teach auto mode'
draft "$U7"   # a queued draft: its drain types into the pane, so the window is answered first
"$SALA" recycle --force >/dev/null 2>&1 || bad "recycle --force did not start"
waitfor '[ "$(starts "$U7")" = 2 ]' 60 && ok "relaunched by the recycle" || bad "starts after recycle: $(starts "$U7") $(tail -20 "$RLOG")"
wait_lock; fake_up sala-test-am
[ "$(keys)" = "2 " ] && ok "the window got one key, 2 (Not now)" || bad "keys: '$(keys)' $(tail -20 "$RLOG")"
[ "$(rlog_am answered)" = 1 ] && ok "the log says sala answered it, once" || bad "log: $(tail -20 "$RLOG")"
grep -q '^sent first transcript=no$' "$HOME/panel-am.log" 2>/dev/null && ok "the queued draft was sent after the answer" || bad "draft: $(slurp "$HOME/panel-am.log")"
: > "$RLOG"
draws "$PERM" 'Do you want to proceed?'
"$SALA" recycle --force >/dev/null 2>&1 || bad "recycle --force did not start"
waitfor 'grep -q "a terminal prompt is showing" "$RLOG"' 60 && ok "another question: refused, a terminal prompt is showing" || bad "no refusal: $(tail -20 "$RLOG")"
wait_lock
[ -z "$(keys)" ] && [ "$(starts "$U7")" = 2 ] && ok "not relaunched, and no key was sent" || bad "keys: '$(keys)' starts: $(starts "$U7")"
$T kill-session -t sala-test-am

echo "== a recycle with the refused-command box on screen: the window over it gets 2, the box never a key"
# every key sala sends goes through tmux: those calls are logged, and a line that reaches the fake's composer is in its typed log
SENT="$HOME/sent.log"; TMUX_WAS=$(declare -f tmux); export SENT SOCK
tmux() {
    case " $* " in *" send-keys "*|*" send "*|*" paste-buffer "*|*" set-buffer "*) printf '%s ' "$@" >> "$SENT"; echo >> "$SENT";; esac
    command tmux -L "$SOCK" -f /dev/null "$@"
}
export -f tmux
no_ctrl_x() { [ -s "$SENT" ] && grep -q '/exit' "$FAKE_TYPED_LOG" && ! grep -qF -e 'C-x' -e $'\x18' "$SENT" "$FAKE_TYPED_LOG"; }
U8=$(uuid 13)
: > "$PF"   # the question of the case above, never answered, would hold this fake from its start
mk bx "$U8" -e FAKE_PROMPT_FILE="$PF" -e FAKE_PROMPT_KEY_LOG="$KEYS" -e FAKE_PROMPT_ONCE=1; fake_up sala-test-bx || bad "the fake under sala-test-bx did not come up"
printf '%s\n' "$BX" > "$PF"; : > "$KEYS"; $T send-keys -t sala-test-bx Enter
waitfor '$T capture-pane -p -t sala-test-bx | grep -qF "ctrl+x d deny"' 10 || bad "window and box did not come up"
: > "$RLOG"; : > "$SENT"; : > "$FAKE_TYPED_LOG"
"$SALA" recycle --force >/dev/null 2>&1 || bad "recycle --force did not start"
waitfor '[ "$(starts "$U8")" = 2 ]' 60 && ok "window and box: relaunched by the recycle" || bad "starts after recycle: $(starts "$U8") $(tail -20 "$RLOG")"
wait_lock; fake_up sala-test-bx
[ "$(keys)" = "2 " ] && [ "$(rlog_am answered)" = 1 ] && ok "the window got one key, 2" || bad "keys: '$(keys)' $(tail -20 "$RLOG")"
grep -q 'send-keys .* 2 $' "$SENT" && no_ctrl_x && ok "no C-x in any key sent or line typed" || bad "sent: $(cat "$SENT")"
$T kill-session -t sala-test-bx
# the box alone over a live input box, in a pane of its own: drawn on the pane's terminal, so the fake's composer still reads
U9=$(uuid 14)
: > "$PF"
mk by "$U9"; fake_up sala-test-by || bad "the fake under sala-test-by did not come up"
box_row=$(($(printf '%s\n' "$RB" | wc -l) + 2))
printf '\033[2J\033[H%s\n%s\033[%s;3H' "$RB" "$BOX" "$box_row" > "$($T display -p -t sala-test-by '#{pane_tty}')"
waitfor '$T capture-pane -p -t sala-test-by | grep -qF "ctrl+x d deny"' 10 || bad "the box alone did not come up"
: > "$RLOG"; : > "$SENT"; : > "$FAKE_TYPED_LOG"
"$SALA" recycle --force >/dev/null 2>&1 || bad "recycle --force did not start"
waitfor '[ "$(starts "$U9")" = 2 ]' 60 && ok "the box alone holds nothing: relaunched by the recycle" || bad "starts after recycle: $(starts "$U9") $(tail -20 "$RLOG")"
wait_lock
no_ctrl_x && [ "$(grep -c 'auto mode question' "$RLOG")" = 0 ] && ok "the box alone: no key for it, no C-x" || bad "sent: $(cat "$SENT") log: $(tail -20 "$RLOG")"
$T kill-session -t sala-test-by
eval "$TMUX_WAS"; export -f tmux

echo "== spawn --fork (a resume) carries the flag; a new spawn does not"
echo '{"type":"user"}' > "$HOME/.claude/projects/x/$UF.jsonl"   # spawn --fork wants the conversation's transcript
setmode bypassPermissions
$T set-environment -g FAKE_SESSION_ID "$U2"; $T set-environment -g FAKE_NAME sala-test-f
out=$("$SALA" spawn sala-test-f --cwd "$HOME" --fork "$UF" 2>&1); rc=$?
[ "$rc" = 0 ] && ok "spawn --fork started" || bad "spawn --fork ($rc): $out"
fake_up sala-test-f
f1=$(argv_of "$(cpid f)")
has "$f1" "--resume $UF --fork-session" && has "$f1" "--permission-mode bypassPermissions" && ok "the fork's argv: $f1" || bad "fork argv: $f1"
noask_of "$(cpid f)" && ok "the fork's environment has $NOASK" || bad "fork: the claude lacks $NOASK"
rm -f "$SET"
$T set-environment -g FAKE_SESSION_ID "$(uuid 8)"; $T set-environment -g FAKE_NAME sala-test-g
out=$("$SALA" spawn sala-test-g --cwd "$HOME" --fork "$UF" 2>&1); rc=$?
fake_up sala-test-g
f2=$(argv_of "$(cpid g)")
[ "$rc" = 0 ] && has "$f2" "--fork-session" && ! has "$f2" "--permission-mode" && ok "a fork with no defaultMode: no flag: $f2" || bad "fork argv unset ($rc): $f2 / $out"
setmode bypassPermissions
$T set-environment -g FAKE_SESSION_ID "$(uuid 9)"; $T set-environment -g FAKE_NAME sala-test-h
out=$("$SALA" spawn sala-test-h --cwd "$HOME" 2>&1); rc=$?
fake_up sala-test-h
f3=$(argv_of "$(cpid h)")
[ "$rc" = 0 ] && ! has "$f3" "--permission-mode" && ! has "$f3" "--resume" && ok "a new (non-fork) spawn reads the settings itself: no flag: $f3" || bad "plain spawn argv ($rc): $f3 / $out"
noask_of "$(cpid h)" && bad "a new spawn got the resume threshold" || ok "a new spawn has no resume threshold"

[ "$fail" = 0 ] && echo "permmode: pass" || echo "permmode: FAIL"
exit $fail
