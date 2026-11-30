#!/usr/bin/env bash
# The choice windows of the Claude Code CLI that carry no permission wording (the /model, /theme, /resume and /config pickers, drawn as
# 2.1.332 draws them: each ends in a footer line, "Esc to cancel", "Enter to select · Esc to cancel", "Esc to close", "Esc to go back") are
# terminal-only prompts like a permission dialog: keys typed into the pane go to the window, and a session stuck on one was only
# unstuck by choosing in the terminal view. Checked, on a private tmux server with a script that prints each window: pane_prompt
# (what every relaunch waits out) and sq_read (the stuck-question watch and the instant alert) read each of the four windows as a
# prompt, the /model picker whose focus is on row 4 included (the pattern knew only "❯ 1."); a normal idle screen that quotes
# "Esc to cancel" higher up the conversation, with the prompt box below it, is none, and neither is one that quotes a numbered line.
set -u
unset TMUX TMUX_PANE SALA_SESSION_ID XDG_STATE_HOME SALA_STUCK_POST
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
export HOME; HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
exec 9> "$HOME/.lock"; flock 9   # the temp folder is in use while this runs (systemd-tmpfiles ageing honours the lock)
SOCK="sala-choicewin-$$"; T="tmux -L $SOCK -f /dev/null"
cleanup() { $T kill-server 2>/dev/null; rm -rf "$HOME" 2>/dev/null; true; }; trap cleanup EXIT
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux
. "$ROOT/lib/common.sh"
. "$ROOT/lib/stuck.sh"
fail=0
D="$HOME/screens"; mkdir -p "$D"
RULE=$(printf '─%.0s' $(seq 1 80))

{ echo "● Done."; echo; echo; echo " Select model"; echo " Switch between Claude models. Applies to this session and future sessions."; echo
  echo "   1. Default (recommended)  Opus 5.5 · Best for everyday tasks"; echo "   2. Sonnet 5.5             Fast and capable"; echo "   3. Haiku 5                Fastest"
  echo " ❯ 4. Opus 5.5 ✔             Most capable"; echo; echo " Enter to confirm · Esc to cancel"; } > "$D/model"
{ echo "● Done."; echo; echo; echo " Theme"; echo " Choose the text style that looks best with your terminal"; echo; echo " ❯ Dark mode ✔"; echo "   Light mode"; echo "   Dark mode (colorblind-friendly)"; echo
  echo " Enter to select · Esc to cancel"; } > "$D/theme"
# a fresh pane: the startup banner (its box drawn with U+2594, the upper one eighth block) is still above the picker, no rule between
EIGHTH=$(python3 -c 'print(chr(0x2594) * 60)')
{ echo "$EIGHTH"; echo " Claude Code v2.1.332"; echo " Opus 5.5 · Claude API  ~/project"; echo "$EIGHTH"
  echo "Select model"; echo "  1. Default     Use the default model (currently Opus 5.5)"; echo "  2. Sonnet 5.5  Custom Sonnet model"
  echo "❯ 3. Opus 5.5 ✔  Custom Opus model"; echo; echo "s to use this session only · Enter to save · Esc to cancel"; } > "$D/fresh"
{ echo "● Done."; echo; echo; echo " Resume Session"; echo; echo " ❯ fix the login bug"; echo "   2 hours ago · main · 14 messages"; echo "   add a retry to the upload"; echo; echo " Esc to close"; } > "$D/resume"
{ echo "● Done."; echo; echo; echo " Settings"; echo; echo "   Auto-compact          true"; echo " ❯ Verbose output        false"; echo; echo " Esc to go back"; } > "$D/config"
# a normal idle screen: the conversation quotes the footers and a numbered line, the prompt box and its hint line are below
{ echo "● The picker's footer says \"Enter to select · Esc to cancel\" and the history view says \"Esc to close\" and \"Esc to go back\"."; echo "  1. a numbered line of the reply"
  for i in $(seq 1 6); do echo "● line $i of the reply"; done
  echo "$RULE"; echo "❯ "; echo "$RULE"; echo "  ? for shortcuts"; } > "$D/idle"
{ echo "● Esc to cancel"; for i in $(seq 1 4); do echo "● line $i"; done; echo "$RULE"; echo "❯ "; echo "$RULE"; echo "  ? for shortcuts"; } > "$D/idle2"
{ echo "❯ 2. my own numbered message"; echo "● Fine."; echo "$RULE"; echo "❯ "; echo "$RULE"; echo "  ? for shortcuts"; } > "$D/idle3"

for w in model theme fresh resume config idle idle2 idle3; do
    $T new-session -d -s "w-$w" -x 100 -y 30 -c "$HOME" "cat $D/$w; sleep 600" || { echo "no tmux"; exit 1; }
done
for w in model theme fresh resume config idle idle2 idle3; do waitfor "tmux capture-pane -p -t w-$w | grep -q ." 20; done

for w in model theme resume config; do
    pane_prompt "w-$w" && ok "pane_prompt reads the $w window as a prompt" || bad "pane_prompt misses the $w window: $(tmux capture-pane -p -t "w-$w" | tail -3)"
    r=$(sq_read "w-$w") && [ -n "${r#*$'\t'}" ] && [[ ${r#*$'\t'} != *Done* ]] && ok "sq_read reads the $w window: ${r#*$'\t'}" || bad "sq_read misses the $w window"
done
r=$(sq_read "w-fresh"); [ "${r#*$'\t'}" = "Select model" ] && ok "sq_read: a picker under the startup banner has the question line as its summary" || bad "sq_read on the fresh pane gave: ${r#*$'\t'}"
for w in idle idle2; do
    pane_prompt "w-$w" && bad "pane_prompt reads the quiet screen $w as a prompt" || ok "pane_prompt: the screen $w is no prompt"
    sq_read "w-$w" >/dev/null && bad "sq_read reads the quiet screen $w as a prompt" || ok "sq_read: the screen $w is no prompt"
done
sq_read "w-idle3" >/dev/null && bad "sq_read reads the owner's own numbered message above the prompt box as a prompt" || ok "sq_read: a numbered message of the owner's above the prompt box is no prompt (the composer under it)"
exit "$fail"
