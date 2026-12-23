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
# Isolated HOME, a private tmux socket, the compiled fake claude. Usage: bash tests/permmode.sh   (exit 0 = pass; ~60 s)
set -u
unset TMUX_PANE XDG_STATE_HOME SALA_SET SALA_SET_SELF SALA_POST_RECYCLE_CMD SALA_RECYCLE SALA_RETRY_WORKER SALA_NO_RELAUNCH
unset ANTHROPIC_API_KEY ANTHROPIC_CUSTOM_HEADERS CLAUDE_CONFIG_DIR SALA_LANE_API_KEY_FILE SALA_LANE_API_WORKSPACE_FILE SALA_LANE_API_MCP_CONFIG SALA_LANE_TEAM_DIR
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # short timings, ok/bad/waitfor, fake_up, uuid, kill_fake_claude, tmux_socket_rm
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
as_op_unit   # the guarded verbs this suite runs itself stand for the queue's runner (tests/lib.sh, 5)
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects/x" "$HOME/.local/bin" "$HOME/.local/share/tmux/resurrect"
touch "$HOME/.claude/salamander-rc.stopped"      # no Remote Control server in the sandbox
FAKEBIN="$HOME/.local/share/claude/versions/9.9.9"
mkdir -p "$HOME/.local/share/claude/versions"; cc -o "$FAKEBIN" "$ROOT/tests/fake-claude.c" || { rm -rf "$HOME"; exit 1; }   # the temp HOME goes with this exit (an EXIT trap may not exist yet here)
ln -s "$FAKEBIN" "$HOME/.local/bin/claude"   # as the CLI installs it: the launcher target's name is the version
printf '#!/bin/sh\necho "$*" >> "%s/systemd-run.txt"\n' "$HOME" > "$HOME/.local/bin/systemd-run"; chmod +x "$HOME/.local/bin/systemd-run"   # watch launches nothing
export PATH="$HOME/.local/bin:$PATH" FAKE_LOG="$HOME/fake.log"
POSTS="$HOME/posts.txt"; export SALA_NOTIFY_CMD="{ cat; echo '%%'; } >> $POSTS"
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_AUTO_UPDATE=off SALA_AUTO_RECYCLE=off SALA_AGENT_CHECK=off
SALA="$ROOT/bin/salamander"; SOCK="sala-permmode-$$"; T="tmux -L $SOCK -f /dev/null"; RLOG="$HOME/.claude/salamander-revive.log"
unset TMUX; export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"   # this server stands in for the fleet's (common.sh, on_fleet_server)
fail=0
cleanup() {
    local f; for f in "$HOME"/.claude/salamander-retry*.pid; do [ -s "$f" ] && kill "$(<"$f")" 2>/dev/null; done
    $T kill-server 2>/dev/null; tmux_socket_rm; sleep 1
    kill_fake_claude "$FAKEBIN"   # only a process whose /proc exe is this suite's fake and whose environment names this HOME
    rm -rf "$HOME" 2>/dev/null; true
}; trap cleanup EXIT
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux    # literal socket: the children run set -u
. "$ROOT/lib/common.sh"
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
