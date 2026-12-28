#!/usr/bin/env bash
# The choice windows of the Claude Code CLI that carry no permission wording (the /model, /theme, /resume and /config pickers, drawn as
# 2.1.332 draws them: each ends in a footer line, "Esc to cancel", "Enter to select · Esc to cancel", "Esc to close", "Esc to go back") are
# terminal-only prompts like a permission dialog: keys typed into the pane go to the window, and a session stuck on one was only
# unstuck by choosing in the terminal view. Checked, on a private tmux server with a script that prints each window: pane_prompt
# (what every relaunch waits out) and sq_read (the stuck-question watch and the instant alert) read each of the four windows as a
# prompt, the /model picker whose focus is on row 4 included (the pattern knew only "❯ 1."); a normal idle screen that quotes
# "Esc to cancel" higher up the conversation, with the prompt box below it, is none, and neither is one that quotes a numbered line.
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX TMUX_PANE SALA_SESSION_ID XDG_STATE_HOME SALA_STUCK_POST
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
lib_r stuck.sh; export LIB_STUCK=$LIB_FILE
export HOME; HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
exec 9> "$HOME/.lock"; flock 9   # the temp folder is in use while this runs (systemd-tmpfiles ageing honours the lock)
SOCK="sala-choicewin-$$"; T="tmux -L $SOCK -f /dev/null"
cleanup() { $T kill-server 2>/dev/null; rm -rf "$HOME" 2>/dev/null; true; }; trap cleanup EXIT
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux
. "$LIB_COMMON"
. "$LIB_STUCK"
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

# the exit dialog with 14 wrapped tasks in a 56-column pane: its title is more than 24 non-blank lines above the last one
dialog() {
    echo "● Done."; echo; echo " Background work is running"; echo " The following will stop when you exit:"; echo
    echo "  subagent · mend the parser for the long import files"
    echo "  subagent · check the chat scroll on a narrow phone in"
    echo "       CI"
    echo "  subagen · load the chat messages a page at a time from"
    echo "  t      start"
    for i in 1 2 3 4 5; do echo "  shell · Run the other tests that read the changed"; echo "       files, …"; done
    echo "  shell · Run the remaining browser tests that read"; echo "       the cha…"
    echo "  shell · cd"; echo "       /data/x/project/.claude/worktrees/agent-a2…"
    echo "  shell · /data/x/.local/bin/run --mem 16G"; echo "       --timeout 4…"
    echo "  shell · Apply the fix and run the Back tests on"; echo "       the box"
    echo; echo "  ❯ 1. Exit and stop tasks"; echo "    2. Move to background and exit"; echo "    3. Stay"; echo "  enter to confirm · esc to cancel"
}
dialog > "$D/exit14"
# a reply that quotes the whole dialog, with the prompt box under it
{ dialog; echo; echo "● That is the dialog the CLI showed."; echo "$RULE"; echo "❯ "; echo "$RULE"; echo "  ? for shortcuts"; } > "$D/exitquote"
# the quoted choices alone, the prompt box under them
{ echo "● The dialog's choices read:"; echo "    1. Exit and stop tasks"; echo "    2. Move to background and exit"; echo "    3. Stay"; echo "$RULE"; echo "❯ "; echo "$RULE"; echo "  ? for shortcuts"; } > "$D/exitquote2"
# a window taller than the reader's 14 lines: its question is above what is read
{ echo "● Done."; echo; echo "$RULE"; echo " Which of these should run after the change that moves"; echo " the chat pages onto the new loader is in, given that"
  for i in $(seq 1 14); do echo " part $i of a long explanation that goes on and on, and"; done
  echo " the cha…"; echo; echo " ❯ 1. Run them all"; echo "   2. Run the browser ones"; echo "   3. Skip"; echo; echo " Enter to select · Esc to cancel"; } > "$D/tall"
$T new-session -d -s w-exit14 -x 56 -y 40 -c "$HOME" "cat $D/exit14; sleep 600"
$T new-session -d -s w-exittall -x 56 -y 24 -c "$HOME" "cat $D/exit14; sleep 600"
$T new-session -d -s w-exitquote -x 56 -y 50 -c "$HOME" "cat $D/exitquote; sleep 600"
$T new-session -d -s w-exitquote2 -x 56 -y 40 -c "$HOME" "cat $D/exitquote2; sleep 600"
$T new-session -d -s w-tall -x 56 -y 40 -c "$HOME" "cat $D/tall; sleep 600"
for w in exit14 exittall exitquote exitquote2 tall; do waitfor "tmux capture-pane -p -t w-$w | grep -q ." 20; done
sleep 0.3
n=$(tmux capture-pane -p -t w-exit14 | grep -v '^[[:space:]]*$' | awk '/Background work is running/ { t = NR } END { print t ? NR - t + 1 : 0 }')
[ "$n" -gt 24 ] && ok "fixture: the title is $n non-blank lines from the end" || bad "fixture: the title is $n lines from the end"
tmux capture-pane -p -t w-exittall | grep -q "Background work is running" && bad "fixture: the title did not scroll off" || ok "fixture: the title scrolled off the 24-row pane"
for w in exit14 exittall; do
    pane_exit_dialog "w-$w" && ok "pane_exit_dialog reads $w" || bad "pane_exit_dialog misses $w"
    r=$(sq_read "w-$w") && bad "sq_read files $w as a question: ${r##*[[:cntrl:]]}" || ok "sq_read: $w is no question for the owner"
done
for w in exitquote exitquote2; do
    pane_exit_dialog "w-$w" && bad "pane_exit_dialog reads the quoted text of $w as the dialog" || ok "pane_exit_dialog: quoted text ($w) is no dialog"
done
r=$(sq_read w-tall); r=${r##*[[:cntrl:]]}
case $r in "A question with numbered choices is waiting, too long to quote here. Choices: 1 Run them all, 2 Run the browser ones, 3 Skip.") ok "a question too long to quote is described in plain words: $r" ;; *) bad "tall window summary: $r" ;; esac
[[ $r == *"cha…"* || $r == *"long explanation"* ]] && bad "the summary carries a cut fragment: $r" || ok "no cut fragment in the summary"

# a long question with long option texts: the window is past the reader's 14 lines, its question short enough to quote whole
asked() {
    echo "● Done."; echo; echo "$RULE"; echo " ☐ Tests"; echo; echo " Which of these should run after the change that moves"; echo " the chat pages onto the new loader is in?"; echo
    echo " ❯ 1. Run them all"; for i in $(seq 1 8); do echo "      part $i of what the first choice does, and"; done; echo "   2. Run the browser ones"; for i in $(seq 1 6); do echo "      part $i of what the second choice does, and"; done
    echo "   3. Skip"; echo; echo " Enter to select · Esc to cancel"
}
asked > "$D/asked"
# a plan approval taller than the reader: the numbered steps of the plan are no choices
{ echo "● Done."; echo; echo "$RULE"; echo " Ready to code?"; echo; echo " Here is Claude's plan:"; echo
  for i in $(seq 1 16); do echo " $i. change part $i of the loader"; done
  echo; python3 -c 'print(chr(0x254C) * 56)'; echo " Would you like to proceed?"; echo; echo " ❯ 1. Yes, and auto-accept edits"; echo "   2. Yes, manually approve edits"; echo "   3. No, keep planning"; } > "$D/plan"
for w in asked plan; do $T new-session -d -s "w-$w" -x 56 -y 50 -c "$HOME" "cat $D/$w; sleep 600"; done
$T new-session -d -s w-scrolled -x 56 -y 12 -c "$HOME" "cat $D/asked; sleep 600"
for w in asked plan scrolled; do waitfor "tmux capture-pane -p -t w-$w | grep -q ." 20; done
sleep 0.3
tmux capture-pane -p -t w-scrolled | grep -q "Which of these" && bad "fixture: the question did not scroll off" || ok "fixture: the question scrolled off the 12-row pane"
want="Which of these should run after the change that moves the chat pages onto the new loader is in? Choices: 1 Run them all, 2 Run the browser ones, 3 Skip."
for w in asked scrolled; do
    r=$(sq_read "w-$w"); r=${r##*[[:cntrl:]]}
    [ "$r" = "$want" ] && ok "$w: the whole question and each choice" || bad "$w summary: $r"
done
r=$(sq_read w-plan); r=${r##*[[:cntrl:]]}
[ "$r" = "A plan is waiting for approval. Would you like to proceed? Choices: 1 Yes, and auto-accept edits, 2 Yes, manually approve edits, 3 No, keep planning." ] && ok "a tall plan approval: its question and its own choices only" || bad "plan summary: $r"

# two paragraphs above the choices, the question first; a long window with no numbers below an old numbered message; described choices
paras() {
    echo "● Done."; echo; echo "$RULE"; echo " Delete the production database now?"; echo; echo " This cannot be undone once it starts."; echo
    echo " ❯ 1. Keep (Recommended)"; for i in $(seq 1 14); do echo "      part $i of what keeping it does, and"; done; echo "   2. Delete"; echo; echo " Enter to select · Esc to cancel"
}
paras > "$D/paras"
{ echo "❯ 1. rewrite the parser"; echo "  2. delete the old branch"; echo "● Done."; echo; echo "$RULE"; echo " Resume Session"; echo
  for i in $(seq 1 10); do echo "   session $i"; echo "   2 hours ago · main"; done; echo " ❯ fix the login bug"; echo; echo " Esc to close"; } > "$D/oldlist"
sed "/$RULE/d" "$D/oldlist" > "$D/oldlist2"
{ echo "● Done."; echo; echo "$RULE"; echo " Keep the old loader?"; echo; echo " ❯ 1. Keep"; echo "      stays for a week"; echo "   2. Remove"; echo "      goes now"; echo; echo " Enter to select · Esc to cancel"; } > "$D/told"
{ echo "● Done."; echo; echo "$RULE"; for i in $(seq 1 14); do echo " note $i about the loader."; done; echo " Keep the old loader?"; echo; echo " ❯ 1. Keep"; echo "      stays for a week"; echo "   2. Remove"; echo "      goes now"; echo; echo " Enter to select · Esc to cancel"; } > "$D/toldlong"
{ echo "● Done."; echo; echo "$RULE"; echo " Which of these should run after the change that moves"; echo " the chat pages?"; echo; echo " ❯ 1. Run them all"; echo "   2. Skip"; echo; echo " Enter to select · Esc to cancel"; } > "$D/wrapped"
for w in paras oldlist oldlist2 told toldlong wrapped; do $T new-session -d -s "w-$w" -x 56 -y 60 -c "$HOME" "cat $D/$w; sleep 600"; done
for w in paras oldlist oldlist2 told toldlong wrapped; do waitfor "tmux capture-pane -p -t w-$w | grep -q ." 20; done
sleep 0.3
r=$(sq_read w-paras); r=${r##*[[:cntrl:]]}
[ "$r" = "Delete the production database now? This cannot be undone once it starts. Choices: 1 Keep (Recommended), 2 Delete." ] && ok "two paragraphs: both, when they fit in the line" || bad "paras summary: $r"
r=$(SQ_WHOLE=1 sq_read w-paras)
[ "$r" = "Delete the production database now? This cannot be undone once it starts." ] && ok "two paragraphs: the whole text for the item" || bad "paras whole: $r"
for w in oldlist oldlist2; do
    r=$(sq_read "w-$w"); r=${r##*[[:cntrl:]]}
    [[ -n $r && $r != *parser* && $r != *branch* ]] && ok "$w: no choices taken from an old message: $r" || bad "$w summary: $r"
done
r=$(sq_read w-toldlong); r=${r##*[[:cntrl:]]}
[ "$r" = "Keep the old loader? Choices: 1 Keep: stays for a week; 2 Remove: goes now." ] && ok "each choice says what it does" || bad "told summary: $r"
r=$(sq_read w-wrapped); r=${r##*[[:cntrl:]]}
[ "$r" = "Which of these should run after the change that moves the chat pages?" ] && ok "a question the pane wrapped is quoted as itself" || bad "wrapped summary: $r"

# the question is never cut: context before the sentence that asks, text after it, a rule inside the choices, "Do you want to" wrapped
mig() { echo " The migration drops the orders table and keeps no"; echo " backup of it. Do you still want it run"; echo " tonight?"; }
MIG="The migration drops the orders table and keeps no backup of it. Do you still want it run tonight?"
win() { echo "● Done."; echo; echo "$RULE"; "$@"; echo; echo " Enter to select · ↑/↓ to navigate · Esc to cancel"; }
two() { echo; echo " ❯ 1. Keep"; echo "   2. Delete"; }
win eval 'mig; two' > "$D/mig"
win eval 'mig; echo; echo " ❯ 1. Keep"; for i in $(seq 1 14); do echo "      part $i of what keeping it does, and"; done; echo "   2. Delete"' > "$D/migtall"
win eval 'echo " Delete the branch now? This cannot"; echo " be undone."; two' > "$D/after"
win eval 'echo " Which colour should the header use?"; echo; echo " ❯ 1. Red"; echo "   2. Blue"; echo "$RULE"; echo "   3. Chat about this"' > "$D/chat"
win eval 'echo " Do you want to run the migration that drops the old"; echo " orders table tonight?"; two' > "$D/dyw"
win eval 'echo " Do you want to run the migration that drops the old"; for i in 1 2 3 4; do echo " orders table, the old invoices table $i and every"; done; echo " index on them tonight?"; two' > "$D/dywlong"
win eval 'echo " The migration drops the orders table and keeps no"; for i in 1 2 3; do echo " backup of it, and the restore path number $i of it"; done; echo " was never tried."; echo " Do you want to run it tonight?"; two' > "$D/dyctx"
for w in mig migtall after chat dyw dywlong dyctx; do $T new-session -d -s "w-$w" -x 56 -y 60 -c "$HOME" "cat $D/$w; sleep 600"; done
for w in mig migtall after chat dyw dywlong dyctx; do waitfor "tmux capture-pane -p -t w-$w | grep -q ." 20; done
sleep 0.3
summary() { local r; r=$(sq_read "w-$1"); printf '%s' "${r##*[[:cntrl:]]}"; }
r=$(summary mig); [ "$r" = "$MIG" ] && ok "a wrapped question keeps the sentence before the one that asks" || bad "mig summary: $r"
r=$(summary migtall); [ "$r" = "$MIG Choices: 1 Keep, 2 Delete." ] && ok "the same in a tall window" || bad "migtall summary: $r"
r=$(summary after); [ "$r" = "Delete the branch now? This cannot be undone. Choices: 1 Keep, 2 Delete." ] && ok "text after the sentence that asks is kept" || bad "after summary: $r"
r=$(summary chat); [ "$r" = "Which colour should the header use? Choices: 1 Red, 2 Blue, 3 Chat about this." ] && ok "a rule above the last choice: the question and every choice" || bad "chat summary: $r"
r=$(summary dyw); [ "$r" = "Do you want to run the migration that drops the old orders table tonight?" ] && ok "a wrapped 'Do you want to' question is whole" || bad "dyw summary: $r"
r=$(summary dywlong); w=$(SQ_WHOLE=1 sq_read w-dywlong)
[[ $r == "A question with numbered choices is waiting, too long to quote here."* && $w == "Do you want to run"*"index on them tonight?" ]] && ok "a 'Do you want to' question over 200 characters: not cut, and whole for the item" || bad "dywlong summary: $r / whole: $w"
w=$(SQ_WHOLE=1 sq_read w-dyctx)
[[ $w == "The migration drops"*"number 2 of it"*"was never tried. Do you want to run it tonight?" ]] && ok "context above a 'Do you want to' line: whole for the item" || bad "dyctx whole: $w"

# exit dialog layouts: a footer wrapped on a very narrow pane, a hint line under it, a continuation indented little
exitd() { echo " Background work is running"; echo " The following will stop when you exit:"; echo; echo "  shell · run the tests"; echo; echo "  ❯ 1. Exit and stop tasks"; echo "    2. Move to background and"; echo "$1"; echo "    3. Stay"; }
{ exitd "       exit"; echo "  enter to confirm · esc to"; echo "  cancel"; } | exit_dialog_in && ok "exit dialog: the footer's last word wrapped alone" || bad "exit dialog: wrapped footer"
{ exitd "       exit"; echo "  enter to confirm · esc to cancel"; echo "  tab to amend"; } | exit_dialog_in && ok "exit dialog: a hint line under the footer" || bad "exit dialog: hint line"
{ exitd "   exit"; echo "  enter to confirm · esc to cancel"; } | exit_dialog_in && ok "exit dialog: a continuation indented little" || bad "exit dialog: short indent"
{ exitd "       exit"; echo "● quoted above"; echo "$RULE"; echo "❯ "; } | exit_dialog_in && bad "exit dialog: a quote above a composer read as the dialog" || ok "exit dialog: a quote above a composer is no dialog"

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

# Claude Code 2.1.358's first-run questions: unnumbered choices and a footer in lower case
{ echo "$RULE"; echo " Trust this folder?"; echo " ❯ No, exit"; echo "   Yes, I trust this folder"; echo " enter to confirm · esc to cancel"; } > "$D/trustnew"
{ echo " Choose the text style that looks best with your terminal"; echo " ❯ ✔ Auto (match terminal)"; echo "     Dark mode"
  echo " ↑/↓ to navigate · enter to continue · ctrl+t to disable highlighting"; } > "$D/themenew"
{ echo "● The dialog read:"; cat "$D/trustnew"; echo "$RULE"; echo "❯ "; echo "$RULE"; echo "  ? for shortcuts"; } > "$D/trustquote"
for w in trustnew themenew trustquote; do $T new-session -d -s "w-$w" -x 100 -y 30 -c "$HOME" "cat $D/$w; sleep 600"; done
for w in trustnew themenew trustquote; do waitfor "tmux capture-pane -p -t w-$w | grep -q ." 20; done
sleep 0.3
for w in trustnew themenew; do
    pane_prompt "w-$w" && ok "pane_prompt reads $w as a prompt" || bad "pane_prompt misses $w"
    r=$(sq_read "w-$w") && ok "sq_read reads $w: ${r#*$'\t'}" || bad "sq_read misses $w"
done
sq_trust_lookalike w-trustnew && ok "the unnumbered trust question is a trust dialog" || bad "sq_trust_lookalike misses the unnumbered trust question"
sq_trust_load w-trustnew && bad "sq_trust_load takes a dialog with no row numbers to type" || ok "no row numbers: no trust card"
pane_prompt w-trustquote && bad "pane_prompt reads the quoted dialog as a prompt" || ok "pane_prompt: a quote above the prompt box is no prompt"
sq_read w-trustquote >/dev/null && bad "sq_read reads the quoted dialog" || ok "sq_read: a quote above the prompt box is no prompt"
sq_trust_lookalike w-trustquote && bad "the quoted title is read as a trust dialog" || ok "a quoted title above the prompt box is no trust dialog"
exit "$fail"
