#!/usr/bin/env bash
# The board-decision path for a pane stuck on a numbered choice window (lib/stuck.sh sq_board_step and its helpers, lib/common.sh pane_watched,
# contrib/question-board.py choice-raise / choice-answer / choice-close; docs/stuck-question-recovery.md). A pane that shows a numbered,
# single-select choice window and has nobody at it gets one board item whose options are the window's labels; the owner's pick is typed
# into the window as its number. Pressing a key in a pane is the one destructive step, so most of this suite is about when it must NOT happen.
# Against tests/fake-stackshot-client.py (the board's limits; `post question-close` as stackshot will have it, idempotent) and panes of a
# private tmux server that run tests/boardchoice.sh's own window script (it draws a window from a file and logs every key it gets, so a
# press is read from what reached the pane). Both entry points run: sq_instant (the Notification hook's alert) and the watch's own
# sq_locked (cut out of lib/watch.sh, with the pane list stubbed). "Somebody is at the pane" is `tmux list-clients` as the stub tmux
# prints it; pane_watched itself is the code under test.
# Checked: pane_watched; the window read (labels in the window's order, the focus, a preview card, the cut to 40 characters); one item
# raised with the window's options and no other, the recommended one only where the window says so; the item raised once however many
# ticks and both entry points; nothing raised while somebody is at the pane; nothing raised for a multi-select, a count that does not
# match the numbers, 7 options, labels that collide once cut; the board path off by default; no press while the item is unanswered; no
# press while somebody is at the pane (held, then pressed at a later tick with nobody there); no press when the window text changed
# (the item closed as moot and a new one raised); the label pressed as the number the window shows it at now, whatever order it lists
# them in; a label the window does not offer pressed as nothing; a preview card takes the digit and then Enter; a pane answered by hand has
# its item closed and nothing pressed; a press closes the item with the option as its reason; a client without the close verb is logged
# and the close tried again at the next ticks, never pressing twice, and gets it once the verb is there; a moot close is one try per tick, four
# ticks, then given up; the hook leaves the board step to the watch tick; the default close command survives a quote in SALA_ROOT.
# Usage: bash tests/boardchoice.sh   (exit 0 = pass)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_STUCK_POST SALA_RC_SESSION SALA_CHOICE_BOARD SALA_CHOICE_RAISE_CMD SALA_CHOICE_POLL_CMD SALA_CHOICE_CLOSE_CMD SALA_STACKSHOT_DIR SALA_SCOPES FAKE_CLIENT_FAIL FAKE_CLIENT_NOCLOSE
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
lib_r hook.sh; export LIB_HOOK=$LIB_FILE
lib_r stuck.sh; export LIB_STUCK=$LIB_FILE
lib_r watch.sh; export LIB_WATCH=$LIB_FILE
export HOME; HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC SALA_DEFAULT_SCOPE=gamma SALA_QUESTION_PROJECT=projects/example
exec 9> "$HOME/.lock"; flock 9   # the temp folder is in use while this runs (systemd-tmpfiles ageing honours the lock)
SOCK="sala-boardchoice-$$"; T="tmux -L $SOCK -f /dev/null"
cleanup() { $T kill-server 2>/dev/null; rm -rf "$HOME" 2>/dev/null; true; }; trap cleanup EXIT
tmux() {   # the private server; `list-clients` is what the stub says a person at the pane looks like
    if [ "${1:-}" = list-clients ] && [ -n "${FAKE_CLIENT_ACT:-}" ]; then echo "${FAKE_CLIENT_SESS:-} $FAKE_CLIENT_ACT"; return 0; fi
    command tmux -L "$SOCK" -f /dev/null "$@"
}
export -f tmux
export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"   # the private server is this suite's fleet (a post or a board row from another server is refused)
export SALA_ROOT="$ROOT" SALA_PAUSE_QUIET=120 SALA_STUCK_CONFIRM=0 SALA_STUCK_RETRIES=2 SALA_CHOICE_SETTLE=0.2 SALA_CHOICE_TIMEOUT=20
mkdir -p "$HOME/fc" "$HOME/scr"
cp "$ROOT/tests/fake-stackshot-client.py" "$HOME/fc/client.py"; chmod +x "$HOME/fc/client.py"
export SALA_STACKSHOT_CLIENT="$HOME/fc/client.py" FAKE_CLIENT_DIR="$HOME/fcdata" CALLS="$HOME/fcdata/calls.jsonl"
POSTS="$HOME/posts.txt"; export SALA_NOTIFY_CMD="cat >> $POSTS"; : > "$POSTS"
WLOG="$HOME/watch.log"; : > "$WLOG"
. "$LIB_COMMON"
. "$LIB_STUCK"
mkdir -p "$SALA_STATE_DIR"; : >> "$SQ_STATE"
wlog() { echo "$*" >> "$WLOG"; }
eval "$(sed -n '/^sq_locked() {/,/^}/p' "$LIB_WATCH")"   # the watch's own pass, run here with the pane list stubbed
SQ_DRY=0; PANES=""
sq_panes() { printf '%s\n' "$PANES"; }
fail=0

RULE=$(printf '─%.0s' $(seq 1 60))
win() {  # <file> <question> <option line>… → a choice window as Claude Code draws it, the first option focused
    local f=$1 q=$2 i=1 o; shift 2
    { echo "● Working on it."; echo; echo "$RULE"; echo " $q"; echo
      for o in "$@"; do if [ "$i" = 1 ]; then echo " ❯ $i. $o"; else echo "   $i. $o"; fi; i=$((i + 1)); done
      echo; echo " Enter to select · Esc to cancel"; } > "$f"
}
S="$HOME/scr"
{ echo "● Working on it."; echo; echo "$RULE"; echo " Which fruit do you want?"; echo
  echo " ❯ 1. Zebra (Recommended)"; echo "      A striped one"; echo "   2. Apple"; echo "      A red one"; echo "   3. Cherry"; echo "      A small one"; echo; echo " Enter to select · Esc to cancel"; } > "$S/fruit"
win "$S/alt" "Which fruit now?" "Mango (Recommended)" "Apple" "Plum"
win "$S/norec" "Which fruit do you want?" "Zebra" "Apple" "Cherry"
win "$S/rec" "Which model?" "Default (Recommended)" "Sonnet" "Haiku"
win "$S/multi" "Pick fruits?" "[ ] Zebra" "[✔] Apple" "[ ] Cherry"
win "$S/stray" "Which fruit?" "Zebra" "Apple" "Cherry" > /dev/null; sed -i 's/^   2\. Apple$/   2. Apple\n      7. not an option/' "$S/stray"
win "$S/seven" "Which day?" Mon Tue Wed Thu Fri Sat Sun
win "$S/collide" "Which database?" "Use the production database with every extra A" "Use the production database with every extra B" "Skip it"
win "$S/long" "Which one?" "Use the production database with every extra and a very long label" "Skip it"
win "$S/digits" "How many workers?" "Use 3 workers (Recommended)" "Use 1 worker" "Use 2 workers"
{ echo "● Working on it."; echo; echo "$RULE"; echo " Which layout?"; echo
  echo " ❯ 1. Compact (Recommended)   ┌───────────┐"; echo "   2. Spacious                │ roomy     │"; echo "   3. Dense                   │ tight     │"; echo "                              └───────────┘"
  echo; echo " Notes: press n to add notes"; echo; echo " Enter to select · ↑/↓ to navigate · n to add notes · Esc to cancel"; } > "$S/preview"
sed 's/^ ❯ 1\./   1./; s/^   2\./ ❯ 2./' "$S/preview" > "$S/preview.f2"
cat > "$HOME/win.sh" <<'EOF'
#!/bin/bash
# win.sh <screen> <alt> <keylog>: draws the screen, logs every key it is sent (a CR as <CR>), c draws <alt>, x leaves the window for an idle prompt,
# a digit draws <screen>.f<digit> when there is one (a preview card moves its focus)
show() { clear; cat "$1"; }
show "$1"
while IFS= read -rsn1 k; do
    if [ -z "$k" ]; then printf '<CR>,' >> "$3"; else printf '%s,' "$k" >> "$3"; fi
    case $k in
        c) show "$2" ;;
        x) clear; echo "● Done."; echo; echo "────────────────────────────"; echo "❯ "; echo "────────────────────────────"; echo "  ? for shortcuts" ;;
        [0-9]) [ -f "$1.f$k" ] && show "$1.f$k" ;;
    esac
done
EOF
mkwin() {  # <name> <screen> [alt] → a pane that draws the window
    $T new-session -d -s "$1" -x 100 -y 30 -c "$HOME" "bash $HOME/win.sh $2 ${3:-/dev/null} $HOME/keys.$1" || { echo "no tmux"; exit 1; }
    waitfor "tmux capture-pane -p -t $1 | grep -q ." 20
}
pane() { tmux display -p -t "$1" '#{pane_id}'; }
keys() { cat "$HOME/keys.$1" 2>/dev/null; }
sendkey() { tmux send-keys -t "$1" -l "$2"; waitfor "grep -q . $HOME/keys.$1" 20; sleep 0.3; }   # a person's own key
use() { SQ_STATE="$SALA_STATE_DIR/stuck.$1.state"; [ -e "$SQ_STATE" ] || : > "$SQ_STATE"; }   # one state file per pane: a pass over one pane drops the records of panes it does not list, as the real one does
inst() { use "$1"; sq_instant "$1" "$(pane "$1")" 4242 permission_prompt "Claude needs your permission" >/dev/null 2>&1; }   # the instant alert
wtick() { use "$1"; PANES="$1|$(pane "$1")|4242"; sq_locked; }   # one pass of the watch over that pane
qn() { local n; n=$(grep -c '"argv": \["post", "question",' "$CALLS" 2>/dev/null); echo "${n:-0}"; }   # items filed so far
tn() { local n; n=$(grep -c "\"argv\": \[\"post\", \"terminal-prompt\", \"open\", \"--session\", \"$1\"" "$CALLS" 2>/dev/null); echo "${n:-0}"; }   # terminal rows opened for a session
cn() { local n; n=$(grep -c '"argv": \["post", "question-close",' "$CALLS" 2>/dev/null); echo "${n:-0}"; }   # close calls so far
sk() { use "$1"; sq_get "$(sq_key "$1").$2"; }
answer_file() { mkdir -p "$FAKE_CLIENT_DIR/answers"; printf '%b' "$2" > "$FAKE_CLIENT_DIR/answers/${1#board#}"; }
lastq() {  # <python expression> → over the client's last `post question` call: o (flags by name), options, text
    python3 - "$CALLS" "$1" <<'PY'
import json, sys
p = [c for c in (json.loads(l) for l in open(sys.argv[1])) if c["argv"][:2] == ["post", "question"]][-1]
a = p["argv"][2:]; o = {}; options = []
for i in range(0, len(a), 2):
    if a[i] == "--option": options.append(a[i + 1])
    else: o[a[i][2:]] = a[i + 1]
print(eval(sys.argv[2], {"o": o, "options": options, "text": p["stdin"], "len": len}))
PY
}
lastclose() {  # <flag> → that flag's value on the last `post question-close` call
    python3 - "$CALLS" "$1" <<'PY'
import json, sys
p = [c for c in (json.loads(l) for l in open(sys.argv[1])) if c["argv"][:2] == ["post", "question-close"]][-1]["argv"]
print(p[p.index(sys.argv[2]) + 1] if sys.argv[2] in p else "")
PY
}
export SALA_CHOICE_BOARD=on

echo "== pane_watched"
unset FAKE_CLIENT_ACT; pane_watched sess-a && bad "pane_watched: no client, yet watched" || ok "pane_watched: no client attached is not watched"
export FAKE_CLIENT_SESS=sess-a; export FAKE_CLIENT_ACT; FAKE_CLIENT_ACT=$(( $(date +%s) - 5 ))
pane_watched sess-a && [ "$PANE_WATCHED_AGO" -ge 5 ] && [ "$PANE_WATCHED_AGO" -lt 60 ] && ok "pane_watched: a client active 5 s ago watches (age $PANE_WATCHED_AGO s)" || bad "pane_watched: active client not seen (age '$PANE_WATCHED_AGO')"
pane_watched sess-b && bad "pane_watched: a client of another session counts" || ok "pane_watched: a client of another session is not this pane's"
FAKE_CLIENT_ACT=$(( $(date +%s) - 500 ))
pane_watched sess-a && bad "pane_watched: a client idle for 500 s still watches" || ok "pane_watched: a client idle past SALA_PAUSE_QUIET does not watch"
FAKE_CLIENT_ACT=$(( $(date +%s) - 5 )); r=""; pause_refusal_r r "%0" sess-a 99999999 2>/dev/null
case "$r" in "a client is attached and was active "*" s ago") ok "pause_refusal_r still says: $r";; *) bad "pause_refusal_r reason now: '$r'";; esac
unset FAKE_CLIENT_ACT

echo "== the window read"
mkwin rd "$S/fruit"
sq_opts_load "$(pane rd)" && [ "$SQ_OPT_STATUS" = ok ] && [ "$SQ_OPT_KIND" = choice ] && [ "${SQ_OPT_L[*]}" = "Zebra (Recommended) Apple Cherry" ] && [ "${SQ_OPT_N[*]}" = "1 2 3" ] && [ "$SQ_OPT_FOCUS" = 1 ] && ok "sq_options: choice, 3 options in the window's order, focus 1" || bad "sq_options: '$SQ_OPT_STATUS' '$SQ_OPT_KIND' '${SQ_OPT_L[*]}' focus '$SQ_OPT_FOCUS'"
case "$SQ_OPT_ROWS" in *$'opt\t2\tApple\tA red one'*) ok "sq_options: an option's description is the line under it";; *) bad "sq_options rows: $SQ_OPT_ROWS";; esac
mkwin rl "$S/long"; sq_opts_load "$(pane rl)"
[ "${#SQ_OPT_L[0]}" -le 40 ] && [ "${#SQ_OPT_L[0]}" -ge 36 ] && [ "${SQ_OPT_L[0]: -1}" = "…" ] && ok "sq_options: a long label is cut to 40 characters at most" || bad "sq_options: long label '${SQ_OPT_L[0]}' (${#SQ_OPT_L[0]})"
mkwin rp "$S/preview"; sq_opts_load "$(pane rp)"
[ "$SQ_OPT_STATUS" = ok ] && [ "$SQ_OPT_KIND" = preview ] && [ "${SQ_OPT_L[*]}" = "Compact (Recommended) Spacious Dense" ] && ok "sq_options: a preview card is read from its option column" || bad "sq_options preview: '$SQ_OPT_STATUS' '$SQ_OPT_KIND' '${SQ_OPT_L[*]}'"
mkwin ri "$S/seven" > /dev/null; sq_opts_load "$(pane ri)"; [ "$SQ_OPT_STATUS" = skip ] && ok "sq_options: 7 options are skipped ($SQ_OPT_WHY)" || bad "sq_options: 7 options read as '$SQ_OPT_STATUS'"
mkwin rcol "$S/collide" > /dev/null; sq_opts_load "$(pane rcol)"; [ "$SQ_OPT_STATUS" = skip ] && [[ $SQ_OPT_WHY == *collides* ]] && ok "sq_options: labels that collide once cut are skipped ($SQ_OPT_WHY)" || bad "sq_options: collide read as '$SQ_OPT_STATUS' '$SQ_OPT_WHY'"

echo "== off by default"
export SALA_CHOICE_BOARD=off; mkwin off "$S/fruit"; q0=$(qn); inst off; wtick off
[ "$(qn)" = "$q0" ] && [ -z "$(sk off bitem)" ] && ok "the board path is off unless SALA_CHOICE_BOARD says on: no item" || bad "off: items $(qn) vs $q0"
export SALA_CHOICE_BOARD=on

echo "== raise once"
mkwin a "$S/fruit" "$S/alt"; q0=$(qn)
inst a
[ "$(qn)" = $((q0 + 1)) ] && ok "the instant alert raised one item" || bad "instant raised $(( $(qn) - q0 )) items; log: $(tail -3 "$WLOG")"
ITEM=$(sk a bitem); [ -n "$ITEM" ] && ok "the item id is kept in the stuck state: $ITEM" || bad "no bitem in the state"
[ "$(lastq 'options')" = "['Zebra (Recommended)=A striped one', 'Apple=A red one', 'Cherry=A small one']" ] && ok "the item's options are the window's own, in its order, with its descriptions" || bad "options: $(lastq 'options')"
[ "$(lastq 'o["recommended"]')" = "Zebra (Recommended)" ] && ok "the window's own recommendation is the item's" || bad "recommended: $(lastq 'o["recommended"]')"
case "$(lastq 'o["ask"]')" in *"Recommend: Zebra (Recommended)"*) ok "the ask names the recommended label";; *) bad "ask: $(lastq 'o["ask"]')";; esac
[ "$(lastq 'o["sender"]')" = sala-choice ] && ok "filed under the sender sala-choice" || bad "sender: $(lastq 'o["sender"]')"
case "$(lastq 'o["subject"]')" in "[gamma] a: Which fruit do you want?"*) ok "subject: scope, pane, the window's question";; *) bad "subject: $(lastq 'o["subject"]')";; esac
inst a; wtick a; wtick a; inst a
[ "$(qn)" = $((q0 + 1)) ] && ok "the watch's ticks and a second alert: still one item (one step under the one lock)" || bad "after repeat ticks $(( $(qn) - q0 )) items"
[ "$(sk a bitem)" = "$ITEM" ] && ok "the item id is unchanged" || bad "item id now $(sk a bitem)"
[ -z "$(keys a)" ] && ok "nothing was typed into the pane" || bad "keys: $(keys a)"

echo "== one window makes one item, and no option is recommended where the window recommends none"
[ "$(tn a)" = 0 ] && ok "a window with a choice item opens no terminal row beside it" || bad "card and row: $(tn a) rows for a"
mkwin nr "$S/norec"; q0=$(qn); inst nr; wtick nr; wtick nr; inst nr
[ "$(qn)" = "$q0" ] && ok "no recommendation in the window: no choice item (it would mark one recommended)" || bad "norec raised $(( $(qn) - q0 ))"
[ "$(tn nr)" = 1 ] && ok "one terminal row for it, once over two ticks and two alerts" || bad "norec rows: $(tn nr)"
mkwin nw "$S/norec"; export FAKE_CLIENT_SESS=nw FAKE_CLIENT_ACT; FAKE_CLIENT_ACT=$(date +%s); wtick nw; unset FAKE_CLIENT_ACT
[ "$(tn nw)" = 1 ] && ok "a watched window with no recommendation still gets its terminal row" || bad "watched norec rows: $(tn nw)"
mkwin nd "$S/norec"; SQ_BOARD_DEFER=1 inst nd; wtick nd; wtick nd
[ "$(tn nd)" = 1 ] && ok "the hook's alert then the watch: one terminal row" || bad "deferred norec rows: $(tn nd)"

echo "== a window that marks one option recommended"
mkwin rc "$S/rec"; inst rc
[ "$(lastq 'o["recommended"]')" = "Default (Recommended)" ] && ok "the option the window marks (Recommended) is the recommended one" || bad "recommended: $(lastq 'o["recommended"]')"

echo "== the watch raises too, and only once with the alert"
mkwin w "$S/fruit"; q0=$(qn)
wtick w; wtick w; inst w
[ "$(qn)" = $((q0 + 1)) ] && ok "the watch's tick raised one item; the repeat and the alert none" || bad "watch/alert raised $(( $(qn) - q0 ))"

echo "== nothing is raised while somebody is at the pane"
mkwin wa "$S/fruit"; q0=$(qn)
export FAKE_CLIENT_SESS=wa FAKE_CLIENT_ACT; FAKE_CLIENT_ACT=$(date +%s)
inst wa; wtick wa
[ "$(qn)" = "$q0" ] && ok "a watched pane is raised for nothing" || bad "raised $(( $(qn) - q0 )) while watched"
unset FAKE_CLIENT_ACT; wtick wa
[ "$(qn)" = $((q0 + 1)) ] && ok "nobody there at the next tick: raised" || bad "after the watcher left: $(( $(qn) - q0 )) items"

echo "== windows the board path never answers"
for w in multi stray seven collide; do
    mkwin "s$w" "$S/$w"; q0=$(qn); inst "s$w"; wtick "s$w"; wtick "s$w"
    [ "$(qn)" = "$q0" ] && [ -z "$(sk "s$w" bitem)" ] && ok "$w: no item" || bad "$w: raised $(( $(qn) - q0 ))"
    [ -z "$(keys "s$w")" ] && ok "$w: nothing typed" || bad "$w: keys $(keys "s$w")"
done
grep -q "no board item for this window (multi-select)" "$WLOG" && ok "a multi-select is logged as skipped once" || bad "no skip line for the multi-select"
[ "$(grep -c "no board item for this window (multi-select)" "$WLOG")" = 1 ] && ok "and not again at the next tick" || bad "multi-select logged $(grep -c "no board item for this window (multi-select)" "$WLOG") times"

echo "== a window with no numbered choice still gets its terminal row"
{ echo "● Working on it."; echo; echo "$RULE"; echo " Login successful."; echo; echo " Press Enter to continue"; } > "$S/enter"
{ echo "● Working on it."; echo; echo "$RULE"; echo " Theme"; echo; echo " ❯ Dark mode"; echo "   Light mode"; echo; echo " Enter to select · Esc to cancel"; } > "$S/picker"
{ echo "● Working on it."; echo; echo "$RULE"; echo " Settings"; echo; echo "   Auto-compact          true"; echo " ❯ Verbose output        false"; echo; echo " Esc to go back"; } > "$S/settings"
for w in enter picker settings; do
    mkwin "n$w" "$S/$w"; q0=$(qn); inst "n$w"; wtick "n$w"; wtick "n$w"; inst "n$w"
    [ "$(qn)" = "$q0" ] && [ "$(tn "n$w")" = 1 ] && ok "$w: no card, one terminal row" || bad "$w: cards $(( $(qn) - q0 )), rows $(tn "n$w")"
done

echo "== a long question is never clipped on the card"
LONGQ="Which of these should run after the change that moves the chat pages onto the new loader, keeps the old one for a week for the people who have not reloaded their page, and removes the second copy of the message list that the phone layout still draws?"
{ echo "● Working on it."; echo; echo "$RULE"; echo " $LONGQ" | fold -s -w 90 | sed 's/^/ /'; echo; echo " ❯ 1. Run them all (Recommended)"
  for i in $(seq 1 14); do echo "      part $i of what the first choice does, and"; done; echo "   2. Skip"; echo; echo " Enter to select · Esc to cancel"; } > "$S/longq"
mkwin lq "$S/longq"; inst lq
[[ $(lastq 'o["ask"]') == "Decide: which choice to pick in this window · "* && $(lastq 'o["ask"]') != *"…"* ]] && ok "the Decide line says what is asked, unclipped" || bad "ask: $(lastq 'o["ask"]')"
[[ $(lastq 'text') == *"The question, whole: "*"the phone layout still draws?"* ]] && ok "the item's text holds the whole question" || bad "text: $(lastq 'text')"
[[ $(lastq 'o["subject"]') != *"…"* ]] && ok "the title is not clipped" || bad "subject: $(lastq 'o["subject"]')"

echo "== the question is in the title: two paragraphs, or one the pane only wrapped"
{ echo "● Working on it."; echo; echo "$RULE"; echo " Delete the production database now?"; echo; echo " This cannot be undone once it starts."; echo; echo " ❯ 1. Keep (Recommended)"
  for i in $(seq 1 14); do echo "      part $i of what keeping it does, and"; done; echo "   2. Delete"; echo; echo " Enter to select · Esc to cancel"; } > "$S/paras"
mkwin pa "$S/paras"; inst pa
[[ $(lastq 'o["subject"]') == *"Delete the production database now?" && $(lastq 'o["ask"]') == "Decide: Delete the production database now? · "* ]] && ok "two paragraphs: the question is the title and the Decide line" || bad "subject: $(lastq 'o["subject"]') ask: $(lastq 'o["ask"]')"
[[ $(lastq 'text') == *"This cannot be undone once it starts."* ]] && ok "and the item's text holds all of it" || bad "text: $(lastq 'text')"
{ echo "● Working on it."; echo; echo "$RULE"; echo " Keep the old"; echo " loader?"; echo; echo " ❯ 1. Keep (Recommended)"; echo "   2. Remove"; echo; echo " Enter to select · Esc to cancel"; } > "$S/wrapq"
mkwin wq "$S/wrapq"; inst wq
[[ $(lastq 'o["subject"]') == *"Keep the old loader?" ]] && ok "a wrapped short question is the title" || bad "subject: $(lastq 'o["subject"]')"
{ echo "● Working on it."; echo; echo "$RULE"; echo " The migration drops the orders table and keeps no"; echo " backup of it. Do you still want it run"; echo " tonight?"; echo; echo " ❯ 1. Wait (Recommended)"; echo "   2. Run it"; echo; echo " Enter to select · Esc to cancel"; } > "$S/mig"
mkwin mg "$S/mig"; inst mg
[[ $(lastq 'text') == *"keeps no backup of it. Do you still want it run tonight?"* && $(lastq 'o["subject"]') == *"Do you still want it run tonight?" ]] && ok "a wrapped question of two sentences: both on the card, the asking one as the title" || bad "mig subject: $(lastq 'o["subject"]') text: $(lastq 'text')"
{ echo "● Working on it."; echo; echo "$RULE"; echo " The old loader stays one more week for the people who have not reloaded their page."; echo " Remove it now?"; echo; echo " ❯ 1. Keep (Recommended)"; echo "   2. Remove"; echo; echo " Enter to select · Esc to cancel"; } > "$S/dot"
mkwin dt "$S/dot"; inst dt
[[ $(lastq 'o["subject"]') == *": Remove it now?" && $(lastq 'o["ask"]') == "Decide: Remove it now? · "* ]] && ok "a line break before the asking sentence leaves no stray dot on the title" || bad "dot subject: $(lastq 'o["subject"]') ask: $(lastq 'o["ask"]')"
{ echo "● Working on it."; echo; echo "$RULE"; echo " Keep the old loader"; echo " Or remove it?"; echo; echo " ❯ 1. Keep (Recommended)"; echo "   2. Remove"; echo; echo " Enter to select · Esc to cancel"; } > "$S/middot"
mkwin md "$S/middot"; inst md
[[ $(lastq 'o["subject"]') == *"Keep the old loader · Or remove it?" ]] && ok "a dot inside the title stays" || bad "middot subject: $(lastq 'o["subject"]')"
{ echo "● Working on it."; echo; echo "$RULE"; echo " Which colour should the header use?"; echo; echo " ❯ 1. Red (Recommended)"; echo "   2. Blue"; echo "$RULE";echo "   3. Chat about this"; echo; echo " Enter to select · ↑/↓ to navigate · Esc to cancel"; } > "$S/chat"
mkwin ch "$S/chat"; inst ch
[[ $(lastq 'text') == *"Which colour should the header use?"* && $(lastq 'o["subject"]') == *"Which colour should the header use?" ]] && ok "a rule above the last choice: the card still asks the question" || bad "chat subject: $(lastq 'o["subject"]') text: $(lastq 'text')"

echo "== no press while the item is unanswered, nor while somebody is at the pane, then the right digit"
mkwin p "$S/fruit" "$S/alt"; inst p; PI=$(sk p bitem); PQ=$(lastq 'o["request-id"]')
wtick p; inst p
[ -z "$(keys p)" ] && ok "unanswered: no key" || bad "unanswered, keys: $(keys p)"
answer_file "$PI" 'comment\tApple\t\t2026-11-30T10:00:00\n'; wtick p
[ -z "$(keys p)" ] && ok "a comment is no answer: no key" || bad "comment, keys: $(keys p)"
answer_file "$PI" 'decision\tApple\t\t2026-11-30T10:00:00\n'
export FAKE_CLIENT_SESS=p FAKE_CLIENT_ACT; FAKE_CLIENT_ACT=$(date +%s)
wtick p; inst p
[ -z "$(keys p)" ] && [ "$(sk p bitem)" = "$PI" ] && ok "answered, but somebody is at the pane: held, nothing typed, the item kept" || bad "watched: keys '$(keys p)' item '$(sk p bitem)'"
FAKE_CLIENT_ACT=$(( $(date +%s) - 400 )); c0=$(cn); wtick p
[ "$(keys p)" = "2," ] && ok "nobody there at a later tick: the label Apple is typed as 2, the number the window shows it at" || bad "later tick, keys: '$(keys p)'"
[ -z "$(sk p bitem)" ] && [ "$(cn)" = $((c0 + 1)) ] && [ "$(lastclose --reason)" = "pressed: Apple" ] && [ "$(lastclose --request-id)" = "$PQ" ] && [ "$(lastclose --sender)" = sala-choice ] && ok "the item was closed with the pressed option as its reason" || bad "close: bitem '$(sk p bitem)' closes $(( $(cn) - c0 )) reason '$(lastclose --reason)'"
q0=$(qn); wtick p; wtick p; inst p
[ "$(keys p)" = "2," ] && [ "$(qn)" = "$q0" ] && [ "$(tn p)" = 0 ] && ok "the window is still drawn after the press: no second key, no new item, no terminal row" || bad "after the press keys '$(keys p)'"
unset FAKE_CLIENT_ACT

echo "== the label is a number of the window as it is now"
mkwin d "$S/digits"; inst d; DI=$(sk d bitem); answer_file "$DI" 'decision\tuse 2 workers\t\t2026-11-30T10:00:00\n'; wtick d
[ "$(keys d)" = "3," ] && ok "'Use 2 workers' (a label with digits in it, asked for in other case) is typed as 3, its place in the window" || bad "digits, keys: '$(keys d)'"
mkwin u "$S/fruit"; inst u; UI=$(sk u bitem); answer_file "$UI" 'decision\tBanana\t\t2026-11-30T10:00:00\n'; wtick u; wtick u
[ -z "$(keys u)" ] && [ "$(sk u bitem)" = "$UI" ] && ok "a label the window does not offer: nothing typed, the item kept for the owner to answer again" || bad "unknown label, keys: '$(keys u)'"
answer_file "$UI" 'decision\tCherry\t\t2026-11-30T10:05:00\n'; wtick u
[ "$(keys u)" = "3," ] && ok "a later, valid answer is typed (no timeout in between ended in a press)" || bad "after the valid answer, keys: '$(keys u)'"

echo "== the window changed"
mkwin c "$S/fruit" "$S/alt"; inst c; CI=$(sk c bitem); R1=$(lastq 'o["request-id"]'); q0=$(qn); c0=$(cn)
answer_file "$CI" 'decision\tApple\t\t2026-11-30T10:00:00\n'
sendkey c c   # the pane's window is replaced by another one
wtick c
[ "$(keys c)" = "c," ] && ok "the owner's answer for the old window typed nothing into the new one" || bad "changed window, keys: '$(keys c)'"
[ "$(cn)" = $((c0 + 1)) ] && [ "$(lastclose --reason)" = "moot: the window changed, so this item is closed and nothing was typed; a tap now is too late" ] && ok "the old item was closed as moot" || bad "changed: closes $(( $(cn) - c0 )) reason '$(lastclose --reason)'"
[ "$(qn)" = $((q0 + 1)) ] && [ "$(sk c bitem)" != "$CI" ] && [ -n "$(sk c bitem)" ] && ok "a new item was raised for the new window" || bad "changed: items $(( $(qn) - q0 )), bitem '$(sk c bitem)'"
[ "$(lastq 'options')" = "['Mango (Recommended)=Pick “Mango (Recommended)”.', 'Apple=Pick “Apple”.', 'Plum=Pick “Plum”.']" ] && [ "$(lastq 'o["request-id"]')" != "$R1" ] && ok "its options are the new window's, under a request id of its own" || bad "new item: $(lastq 'options') $(lastq 'o["request-id"]')"
wtick c; inst c
[ "$(keys c)" = "c," ] && ok "the new item has no answer: still nothing typed" || bad "keys after: '$(keys c)'"

echo "== answered by hand"
mkwin h "$S/fruit"; inst h; HI=$(sk h bitem); c0=$(cn)
sendkey h x   # the person answers in the terminal
wtick h
[ "$(keys h)" = "x," ] && ok "the hand's own key is the only key the pane got" || bad "hand, keys: '$(keys h)'"
[ "$(cn)" = $((c0 + 1)) ] && [ "$(lastclose --reason)" = "moot: the window was answered in the terminal, so nothing was typed; a tap now is too late" ] && ok "the item was closed as moot" || bad "hand: closes $(( $(cn) - c0 )) reason '$(lastclose --reason)'"
[ -z "$(sk h bitem)" ] && [ -z "$(sk h bhash)" ] && ok "its record is dropped" || bad "hand: state left: bitem '$(sk h bitem)' bhash '$(sk h bhash)'"
answer_file "$HI" 'decision\tApple\t\t2026-11-30T10:00:00\n'; wtick h; inst h
[ "$(keys h)" = "x," ] && ok "a late answer on the closed item types nothing" || bad "late answer, keys: '$(keys h)'"

echo "== a preview card takes the digit, then Enter"
mkwin pv "$S/preview"; inst pv; VI=$(sk pv bitem); answer_file "$VI" 'decision\tSpacious\t\t2026-11-30T10:00:00\n'; wtick pv
[ "$(keys pv)" = "2,<CR>," ] && ok "digit 2, then Enter once the focus is on 2" || bad "preview, keys: '$(keys pv)'"
cp "$S/preview" "$S/stuckcard"   # the same card, but the focus never leaves option 1: the digit changes nothing on screen
mkwin pw "$S/stuckcard"; inst pw; WI=$(sk pw bitem); answer_file "$WI" 'decision\tSpacious\t\t2026-11-30T10:00:00\n'; wtick pw
[ "$(keys pw)" = "2," ] && ok "the focus did not move to 2: the digit went in, Enter did not" || bad "stuck card, keys: '$(keys pw)'"
grep -q "the focus did not move to option 2 of the preview card; Enter not pressed" "$WLOG" && ok "and it is logged" || bad "no refused-Enter line"

echo "== a client without the close verb"
export FAKE_CLIENT_NOCLOSE=1
mkwin n "$S/fruit"; inst n; NI=$(sk n bitem); answer_file "$NI" 'decision\tCherry\t\t2026-11-30T10:00:00\n'; c0=$(cn); wtick n
[ "$(keys n)" = "3," ] && ok "the key is typed whether or not the close verb exists" || bad "no-close, keys: '$(keys n)'"
grep -q "choice: closing $NI failed (exit 1), try 1 of 4" "$WLOG" && ok "the failed close is logged" || bad "no failed-close line: $(tail -3 "$WLOG")"
wtick n; wtick n
[ "$(keys n)" = "3," ] && [ "$(cn)" = $((c0 + 3)) ] && ok "tried again at each tick (3 calls so far), and never a second key" || bad "retry: closes $(( $(cn) - c0 )), keys '$(keys n)'"
unset FAKE_CLIENT_NOCLOSE; wtick n
[ "$(cn)" = $((c0 + 4)) ] && [ -z "$(sk n bpend)" ] && [ "$(lastclose --reason)" = "pressed: Cherry" ] && ok "the verb is there: the close goes through and the queue is empty" || bad "late close: closes $(( $(cn) - c0 )), bpend '$(sk n bpend)'"
wtick n; [ "$(cn)" = $((c0 + 4)) ] && ok "and no more calls" || bad "extra close calls: $(( $(cn) - c0 ))"
echo "-- the fake's close verb is idempotent and exits 0 on the no-ops"
out=$(python3 "$HOME/fc/client.py" post question-close --request-id never-filed --sender sala-choice); rc=$?
[ "$rc" = 0 ] && [ "$out" = "no question for that token; nothing closed" ] && ok "an unknown token: exit 0, nothing closed" || bad "unknown: rc $rc '$out'"
rq=$(lastq 'o["request-id"]'); python3 "$HOME/fc/client.py" post question-close --request-id "$rq" --sender sala-choice >/dev/null
out=$(python3 "$HOME/fc/client.py" post question-close --request-id "$rq" --sender sala-choice); [ "$?" = 0 ] && case "$out" in *"already closed") ok "a repeat: already closed, exit 0";; *) bad "repeat: '$out'";; esac

echo "== two sessions showing the same window in the same second"
nowsave=$(declare -f _now_r); _now_r() { printf -v "$1" '%s' 1800000000; }   # the clock held still: both raises read one second
mkwin s1 "$S/fruit"; mkwin s2 "$S/fruit"; inst s1; inst s2; eval "$nowsave"
I1=$(sk s1 bitem); I2=$(sk s2 bitem)
[ -n "$I1" ] && [ -n "$I2" ] && [ "$I1" != "$I2" ] && ok "each session has its own item" || bad "same second: items '$I1' and '$I2'"

echo "== a moot close the client cannot take: one try per tick, four ticks, then given up"
export FAKE_CLIENT_NOCLOSE=1
mkwin mt "$S/fruit"; inst mt; MI=$(sk mt bitem); sendkey mt x; c0=$(cn); wtick mt
[ "$(cn)" = $((c0 + 1)) ] && ok "the first tick makes one close call, not two" || bad "moot tick 1: $(( $(cn) - c0 )) close calls"
wtick mt; wtick mt; wtick mt
[ "$(cn)" = $((c0 + 4)) ] && ok "four ticks, four calls" || bad "moot, 4 ticks: $(( $(cn) - c0 )) close calls"
[ "$(grep -c "choice: closing $MI failed (exit 1), try . of 4" "$WLOG")" = 3 ] && grep -q "choice: closing $MI failed (exit 1) 4 times, given up" "$WLOG" && ok "tries 1 to 3 logged, the fourth is the give-up" || bad "moot log: $(grep "closing $MI" "$WLOG" | tail -5)"
[ -z "$(sk mt bpend)" ] && ok "the queue is empty after the give-up" || bad "moot: bpend '$(sk mt bpend)'"
unset FAKE_CLIENT_NOCLOSE; wtick mt; wtick mt
[ "$(cn)" = $((c0 + 4)) ] && ok "given up means given up: the verb arriving later closes nothing for that item (it stays open on the board)" || bad "moot after give-up: $(( $(cn) - c0 )) close calls"
echo "-- the verb appears before the fourth try"
export FAKE_CLIENT_NOCLOSE=1
mkwin mu "$S/fruit"; inst mu; sendkey mu x; c0=$(cn); wtick mu; wtick mu
unset FAKE_CLIENT_NOCLOSE; wtick mu
[ "$(cn)" = $((c0 + 3))  ] && [ -z "$(sk mu bpend)" ] && [ "$(lastclose --reason)" = "moot: the window was answered in the terminal, so nothing was typed; a tap now is too late" ] && ok "two failed ticks, then the close goes through" || bad "moot late: $(( $(cn) - c0 )) calls, bpend '$(sk mu bpend)'"

echo "== the hook leaves the board step to the watch tick"
mkwin hd "$S/fruit"; q0=$(qn); SQ_BOARD_DEFER=1 inst hd
[ "$(qn)" = "$q0" ] && [ -z "$(sk hd bitem)" ] && [ -n "$(sk hd posted)" ] && ok "the instant alert posts and raises no board item" || bad "defer: items $(( $(qn) - q0 )), bitem '$(sk hd bitem)'"
wtick hd
[ "$(qn)" = $((q0 + 1)) ] && [ -n "$(sk hd bitem)" ] && ok "the watch's next tick raises it" || bad "defer tick: items $(( $(qn) - q0 ))"
grep -q 'SQ_BOARD_DEFER=1' "$LIB_HOOK" && ok "hook notify sets it" || bad "hook.sh does not set SQ_BOARD_DEFER"

echo "== a path with a quote in it"
Q="$HOME/it's here"; ln -s "$ROOT" "$Q"; c0=$(cn)
out=$(SALA_ROOT="$Q" sq_board_run CLOSE SALA_CHOICE_REQUEST=never-filed SALA_CHOICE_ITEM=- SALA_CHOICE_REASON=t SALA_CHOICE_SESSION=q </dev/null); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ] && [ "$(cn)" = $((c0 + 1)) ] && [ "$(lastclose --request-id)" = never-filed ] && ok "the default close command runs from a SALA_ROOT with a quote in it" || bad "quote path: rc $rc '$out'"
rm -f "$Q"

echo "== a failing raise is retried a few times, then left"
mkwin f "$S/fruit"; export FAKE_CLIENT_FAIL=1; q0=$(qn); inst f; wtick f; wtick f; wtick f; wtick f
unset FAKE_CLIENT_FAIL
[ -z "$(sk f bitem)" ] && [ -z "$(keys f)" ] && ok "a refused raise: no item, no key" || bad "refused: bitem '$(sk f bitem)' keys '$(keys f)'"
[ "$(tn f)" = 1 ] && ok "and one terminal row stands in for the item the board refused" || bad "refused raise rows: $(tn f)"
[ "$(grep -c "raising for f failed" "$WLOG")" = 3 ] && ok "tried 3 times (SALA_CHOICE_TRIES) and then left alone" || bad "raise attempts logged: $(grep -c "raising for f failed" "$WLOG")"

echo "== a permission dialog: the card (command, file, masked secrets, two buttons)"
pdlg() {  # <file> <header> <line above the title>… → a permission dialog with its standing-grant row, as the CLI draws it
    local f=$1 h=$2 l; shift 2
    { echo "● Working on it."; echo; echo "$RULE"; echo " $h"; echo; for l in "$@"; do echo "   $l"; done; echo; echo " Do you want to proceed?"; echo " ❯ 1. Yes"
      echo "   2. Yes, and don't ask again for similar commands in /work/alpha"; echo "   3. No"; echo; echo " Esc to cancel · Tab to amend"; } > "$f"
}
lq() { [ "$(lastq "$1")" = True ]; }   # a python expression over the last `post question` call that must be true
KEYSECRET="sk-testkey1234567890ABCDEFGH"
pdlg "$S/pm" "Bash command" "curl -s \"https://api.example.test/v1/items?c=abc123xyz&s=sekrit99&state=st4te&code=cd77&k=$KEYSECRET\" -o /work/alpha/out.json" "Fetch the items"
pdlg "$S/pm2" "Bash command" "ls /work/beta" "List the beta folder"
mkwin pm "$S/pm" "$S/pm2"; q0=$(qn); inst pm; PMI=$(sk pm bitem)
[ "$(qn)" = $((q0 + 1)) ] && [ -n "$PMI" ] && ok "a permission dialog raised one item" || bad "permission: items $(( $(qn) - q0 )), bitem '$PMI'; log: $(tail -2 "$WLOG")"
[ "$(lastq 'options')" = "[\"Allow once=Types the Yes row into the pane.\", \"Deny=Types the No row into the pane.\"]" ] || [ "$(lastq 'options')" = "['Allow once=Types the Yes row into the pane.', 'Deny=Types the No row into the pane.']" ] && ok "two buttons: Allow once and Deny, and no standing-grant row" || bad "permission options: $(lastq 'options')"
lq '"ask again" not in " ".join(options).lower()' && ok "no \"don't ask again\" button on the item" || bad "a standing grant was offered: $(lastq 'options')"
lq '"Command: curl -s" in text and "/work/alpha/out.json" in text.split("File:")[1] and "permission dialog" in text' && ok "the item text carries the full command and the file it touches" || bad "text: $(lastq 'text')"
lq 'not any(x in text + o["subject"] + o["ask"] for x in ("abc123xyz", "sekrit99", "st4te", "cd77", "testkey1234567890"))' && ok "the c=, s=, state=, code= values and the key-shaped string are masked everywhere on the item" || bad "unmasked: $(lastq 'text')"
[ "$(lastq 'o["recommended"]')" = Deny ] && ok "Deny is the item's recommended button" || bad "recommended: $(lastq 'o["recommended"]')"
[ -z "$(keys pm)" ] && ok "nothing typed yet" || bad "keys: $(keys pm)"

echo "== a permission dialog: a stale card, a watched pane, then the Yes row"
answer_file "$PMI" 'decision\tAllow once\t\t2026-11-30T10:00:00\n'
sendkey pm c; wtick pm
[ "$(keys pm)" = "c," ] && ok "the screen changed after the card was made: the tap is refused, nothing typed (the item is closed as moot and raised again)" || bad "stale: keys '$(keys pm)'"
PMI2=$(sk pm bitem); [ -n "$PMI2" ] && [ "$PMI2" != "$PMI" ] && ok "a new item for the new screen" || bad "stale: item '$PMI2' (was $PMI)"
answer_file "$PMI2" 'decision\tAllow once\t\t2026-11-30T10:01:00\n'
export FAKE_CLIENT_SESS=pm FAKE_CLIENT_ACT; FAKE_CLIENT_ACT=$(date +%s); wtick pm; inst pm
[ "$(keys pm)" = "c," ] && [ "$(sk pm bitem)" = "$PMI2" ] && ok "somebody is attached: held, nothing typed, the item kept" || bad "watched: keys '$(keys pm)'"
FAKE_CLIENT_ACT=$(( $(date +%s) - 400 )); c0=$(cn); wtick pm
[ "$(keys pm)" = "c,1," ] && ok "nobody there, same screen: Allow once types the Yes row (1)" || bad "allow: keys '$(keys pm)'"
[ "$(lastclose --reason)" = "pressed: allow" ] && ok "the item closed with the answer as its reason" || bad "close reason: $(lastclose --reason)"
grep -q "permission dialog of pm: .* answered from the board: allow (typed row 1) · command: ls /work/beta ⏎ List the beta folder; file: /work/beta" "$WLOG" && ok "one log line for the answer, with the command and the file the tap allowed" || bad "log: $(grep 'permission dialog of pm' "$WLOG")"
wtick pm; wtick pm; [ "$(keys pm)" = "c,1," ] && ok "no second key at later ticks" || bad "repeat: keys '$(keys pm)'"
unset FAKE_CLIENT_ACT

echo "== a permission dialog: Deny is one tap and types the No row where the dialog draws it"
mkwin pd "$S/pm2"; inst pd; PDI=$(sk pd bitem); answer_file "$PDI" 'decision\tDeny\t\t2026-11-30T10:00:00\n'; wtick pd
[ "$(keys pd)" = "3," ] && ok "Deny typed 3, the No row of this dialog" || bad "deny: keys '$(keys pd)'"
{ echo "● Working on it."; echo; echo "$RULE"; echo " Bash command"; echo; echo "   ls /work/gamma"; echo; echo " Do you want to proceed?"; echo " ❯ 1. Yes"; echo "   2. No, and tell Claude what to do differently (esc)"; echo; echo " Enter to select · Esc to cancel"; } > "$S/pm3"
mkwin p3 "$S/pm3"; inst p3; P3I=$(sk p3 bitem); answer_file "$P3I" 'decision\tDeny\t\t2026-11-30T10:00:00\n'; wtick p3
[ "$(keys p3)" = "2," ] && ok "a dialog without the standing-grant row: Deny is its row 2" || bad "deny 2 rows: keys '$(keys p3)'"
mkwin p4 "$S/pm3"; inst p4; P4I=$(sk p4 bitem); answer_file "$P4I" 'decision\tYes, and don'"'"'t ask again\t\t2026-11-30T10:00:00\n'; wtick p4
[ -z "$(keys p4)" ] && ok "a label the card does not have (the standing grant) types nothing" || bad "grant label: keys '$(keys p4)'"

echo "== a permission dialog on a protected place needs a second tap"
pdlg "$S/pe" "Bash command" "cat /work/alpha/.env.local" "Show the env file"
mkwin pe "$S/pe"; inst pe; PEI=$(sk pe bitem); q0=$(qn)
lq '"Protected place" in text and "/work/alpha/.env.local" in text.split("File:")[1] and "arms it" in options[0]' && ok "the first card shows the command, the file and why it is protected" || bad "protected card: $(lastq 'text') / $(lastq 'options')"
answer_file "$PEI" 'decision\tAllow once\t\t2026-11-30T10:00:00\n'; wtick pe
[ -z "$(keys pe)" ] && ok "the first tap on Allow once types nothing" || bad "first tap: keys '$(keys pe)'"
PEI2=$(sk pe bitem); [ "$(qn)" = $((q0 + 1)) ] && [ -n "$PEI2" ] && [ "$PEI2" != "$PEI" ] && [ -n "$(sk pe barm)" ] && ok "it armed the dialog and raised the second item" || bad "arm: items $(( $(qn) - q0 )), item '$PEI2', barm '$(sk pe barm)'"
lq 'options[0].startswith("Confirm allow=") and options[1].startswith("Deny=") and "Command: cat /work/alpha/.env.local" in text and "/work/alpha/.env.local" in text.split("File:")[1] and o["subject"].count("Second tap") == 1' && ok "the second card asks for the confirming tap with the command and the file shown again" || bad "second card: $(lastq 'options') $(lastq 'text')"
grep -q "pe touches a protected place\|dialog of pe touches a protected place" "$WLOG" && ok "the arming is logged" || bad "no arm line"
answer_file "$PEI2" 'decision\tConfirm allow\t\t2026-11-30T10:02:00\n'; wtick pe
[ "$(keys pe)" = "1," ] && ok "the second tap within 5 minutes types the Yes row" || bad "second tap: keys '$(keys pe)'"

echo "== a second tap after 5 minutes arms again instead of sending"
mkwin pl "$S/pe"; inst pl; PLI=$(sk pl bitem); answer_file "$PLI" 'decision\tAllow once\t\t2026-11-30T10:00:00\n'; wtick pl
PLI2=$(sk pl bitem); use pl; sq_set "$(sq_key pl).barm" $(( $(date +%s) - 400 )); q0=$(qn)
answer_file "$PLI2" 'decision\tConfirm allow\t\t2026-11-30T10:09:00\n'; wtick pl
PLI3=$(sk pl bitem)
[ -z "$(keys pl)" ] && [ "$(qn)" = $((q0 + 1)) ] && [ -n "$PLI3" ] && [ "$PLI3" != "$PLI2" ] && ok "the late second tap typed nothing and asked again on a new item" || bad "late: keys '$(keys pl)', items $(( $(qn) - q0 )), item '$PLI3'"
answer_file "$PLI3" 'decision\tConfirm allow\t\t2026-11-30T10:10:00\n'; wtick pl
[ "$(keys pl)" = "1," ] && ok "a prompt second tap on the new item types the Yes row" || bad "re-armed second tap: keys '$(keys pl)'"
mkwin pk "$S/pe"; inst pk; PKI=$(sk pk bitem); answer_file "$PKI" 'decision\tDeny\t\t2026-11-30T10:00:00\n'; wtick pk
[ "$(keys pk)" = "3," ] && ok "Deny on a protected dialog is one tap" || bad "protected deny: keys '$(keys pk)'"

echo "== a path the pane wraps mid-word is read whole: the protected place is still found"
pdlg "$S/ww1" "Bash command" "cat /srv/u/.claude/ho" "oks/a.sh"
pdlg "$S/ww2" "Bash command" "cat /work/alpha/.e" "nv.local"
pdlg "$S/ww3" "Bash command" "cat /work/alpha/notes/rea" "dme.txt"
mkwin w1 "$S/ww1"; mkwin w2 "$S/ww2"; mkwin w3 "$S/ww3"
for w in w1 w2 w3; do use $w; sq_perm_load "$(pane $w)"; eval "WP_$w=\$SQ_PERM_PROT"; done
[ -n "$WP_w1" ] && ok "a hooks-folder path cut mid-word is protected ($WP_w1)" || bad "wrapped hooks path read as not protected"
[ -n "$WP_w2" ] && ok "a .env path cut mid-word is protected ($WP_w2)" || bad "wrapped .env path read as not protected"
[ -z "$WP_w3" ] && ok "a plain path cut mid-word is not protected" || bad "plain wrapped path read as protected ($WP_w3)"
for w in w1 w2; do
    inst $w; WI1=$(sk $w bitem); answer_file "$WI1" 'decision\tAllow once\t\t2026-11-30T10:00:00\n'; wtick $w
    [ -z "$(keys $w)" ] && [ -n "$(sk $w barm)" ] && ok "$w: the first tap on the wrapped path types nothing and arms" || bad "$w first tap: keys '$(keys $w)'"
    WI2=$(sk $w bitem); answer_file "$WI2" 'decision\tConfirm allow\t\t2026-11-30T10:01:00\n'; wtick $w
    [ "$(keys $w)" = "1," ] && ok "$w: the second tap types the Yes row" || bad "$w second tap: keys '$(keys $w)'"
done
inst w3; WI3=$(sk w3 bitem); answer_file "$WI3" 'decision\tAllow once\t\t2026-11-30T10:00:00\n'; wtick w3
[ "$(keys w3)" = "1," ] && ok "the plain wrapped path: one tap types the Yes row" || bad "plain wrapped: keys '$(keys w3)'"

echo "== an arm belongs to the screen it was made on"
pdlg "$S/arA" "Bash command" "cat /work/alpha/.env.local" "Show the first env file"
pdlg "$S/arB" "Bash command" "cat /work/beta/.env.local" "Show the second env file"
mkwin ac "$S/arA" "$S/arB"; inst ac; ACI=$(sk ac bitem); answer_file "$ACI" 'decision\tAllow once\t\t2026-11-30T10:00:00\n'; wtick ac
[ -z "$(keys ac)" ] && [ -n "$(sk ac barm)" ] && [ -n "$(sk ac bitem)" ] && ok "dialog A is armed and its confirming item is open" || bad "arm A: keys '$(keys ac)'"
use ac; ack=$(sq_key ac); sq_set "$ack.bitem" ""; sq_set "$ack.breq" ""; sq_set "$ack.bhash" ""   # the confirming item never got raised
sendkey ac c; q0=$(qn); wtick ac
ACB=$(sk ac bitem)
[ "$(qn)" = $((q0 + 1)) ] && [ -n "$ACB" ] && lq 'options[0].startswith("Allow once=") and "arms it" in options[0] and o["subject"].count("Second tap") == 0' && ok "a different protected dialog gets the first-tap card, not Confirm allow" || bad "carry: items $(( $(qn) - q0 )) $(lastq 'options')"
answer_file "$ACB" 'decision\tAllow once\t\t2026-11-30T10:02:00\n'; wtick ac
[ "$(keys ac)" = "c," ] && ok "its first tap types nothing" || bad "carry first tap: keys '$(keys ac)'"

echo "== not a card: a permission dialog quoted above another dialog, one with no footer, the flag off"
{ echo "● I asked before:"; echo " Do you want to proceed?"; echo "$RULE"; echo " Pick a fruit"; echo " ❯ 1. Yes (Recommended)"; echo "   2. No"; echo; echo " Enter to select · Esc to cancel"; } > "$S/quote"
mkwin pq "$S/quote"; q0=$(qn); inst pq
lq '"choice window" in text and "permission dialog" not in text' && ok "the quoted words above another dialog make no permission card (the ordinary choice item, as before)" || bad "quote: items $(( $(qn) - q0 )) $(lastq 'text')"
sq_perm_load "$(pane pq)" && bad "sq_perm_load read a quote as a dialog" || ok "sq_perm_load refuses it"
pdlg "$S/nofoot" "Bash command" "ls /work/delta"; sed -i '/Esc to cancel/d' "$S/nofoot"
mkwin pn "$S/nofoot"; q0=$(qn); inst pn; wtick pn
[ "$(qn)" = "$q0" ] && [ -z "$(sk pn bitem)" ] && ok "no footer: the strict reader refuses it and no item offers its standing-grant row" || bad "no footer: items $(( $(qn) - q0 ))"
grep -q "a permission dialog the card reader does not take" "$WLOG" && ok "that is logged once" || bad "no skip line for the footerless dialog"
export SALA_CHOICE_BOARD=off; mkwin po "$S/pm2"; q0=$(qn); inst po; wtick po
[ "$(qn)" = "$q0" ] && [ -z "$(sk po bitem)" ] && ok "the flag off: a permission dialog gets no item at all" || bad "off: items $(( $(qn) - q0 ))"
export SALA_CHOICE_BOARD=on

echo "== the folder-trust dialog: the card (folder, masked secrets, two buttons)"
tdlg() {  # <file> <folder line> [old|new] → the folder-trust dialog as the CLI draws it, the Yes row focused
    local f=$1 p=$2
    if [ "${3:-old}" = new ]; then
        { echo "● Working on it."; echo; echo "$RULE"; echo " Accessing workspace:"; echo; echo " $p"; echo; echo " Quick safety check: Is this a project you created or one you trust?"; echo " Claude Code'll be able to read, edit, and execute files here."; echo
          echo " ❯ 1. Yes, I trust this folder"; echo "   2. No, exit"; echo; echo " Enter to confirm · Esc to cancel"; } > "$f"
    else
        { echo "● Working on it."; echo; echo "$RULE"; echo " Do you trust the files in this folder?"; echo; echo " $p"; echo
          echo " ❯ 1. Yes, proceed"; echo "   2. No, exit"; echo; echo " Enter to confirm · Esc to cancel"; } > "$f"
    fi
}
tdlg "$S/tr" "/srv/u/demo-a/work?c=abc123xyz&state=st4te&k=$KEYSECRET"
tdlg "$S/tr2" "/srv/u/demo-b"
mkwin tr "$S/tr" "$S/tr2"; q0=$(qn); inst tr; TRI=$(sk tr bitem)
[ "$(qn)" = $((q0 + 1)) ] && [ -n "$TRI" ] && ok "the folder-trust dialog raised one item" || bad "trust: items $(( $(qn) - q0 )), bitem '$TRI'; log: $(tail -2 "$WLOG")"
lq 'len(options) == 2 and options[0].startswith("Trust this folder=") and options[1].startswith("Do not trust (exit)=")' && ok "two buttons: Trust this folder and Do not trust (exit)" || bad "trust options: $(lastq 'options')"
[ "$(lastq 'o["recommended"]')" = "Do not trust (exit)" ] && ok "not trusting is the recommended button" || bad "trust recommended: $(lastq 'o["recommended"]')"
lq '"folder-trust dialog" in text and "/srv/u/demo-a/work" in text.split("Folder:")[1]' && ok "the item text names the folder" || bad "trust text: $(lastq 'text')"
lq 'not any(x in text + o["subject"] + o["ask"] for x in ("abc123xyz", "st4te", "testkey1234567890"))' && ok "no secret in the item, its subject or its ask" || bad "trust unmasked: $(lastq 'text')"
[ -z "$(keys tr)" ] && ok "nothing typed yet" || bad "trust keys: $(keys tr)"
answer_file "$TRI" 'decision\tTrust this folder\t\t2026-11-30T10:00:00\n'
sendkey tr c; wtick tr
[ "$(keys tr)" = "c," ] && ok "the screen changed after the card was made: the tap is refused, nothing typed" || bad "trust stale: keys '$(keys tr)'"
TRI2=$(sk tr bitem); [ -n "$TRI2" ] && [ "$TRI2" != "$TRI" ] && ok "a new item for the new screen" || bad "trust stale: item '$TRI2'"
answer_file "$TRI2" 'decision\tTrust this folder\t\t2026-11-30T10:01:00\n'
export FAKE_CLIENT_SESS=tr FAKE_CLIENT_ACT; FAKE_CLIENT_ACT=$(date +%s); wtick tr
[ "$(keys tr)" = "c," ] && [ "$(sk tr bitem)" = "$TRI2" ] && ok "somebody is attached: held, nothing typed" || bad "trust watched: keys '$(keys tr)'"
FAKE_CLIENT_ACT=$(( $(date +%s) - 400 )); wtick tr
[ "$(keys tr)" = "c,1," ] && ok "nobody there, same screen: Trust this folder types the Yes row (1)" || bad "trust yes: keys '$(keys tr)'"
[ "$(lastclose --reason)" = "pressed: trust" ] && ok "the item closed with the answer as its reason" || bad "trust close: $(lastclose --reason)"
grep -q "folder-trust dialog of tr: .* answered from the board: trust (typed row 1)" "$WLOG" && ! grep "folder-trust dialog of tr" "$WLOG" | grep -q "demo-a" && ok "one log line, no folder in it" || bad "trust log: $(grep 'folder-trust dialog of tr' "$WLOG")"
wtick tr; wtick tr; [ "$(keys tr)" = "c,1," ] && ok "no second key at later ticks" || bad "trust repeat: keys '$(keys tr)'"
unset FAKE_CLIENT_ACT
echo "== the folder-trust dialog: the other wording, Do not trust, a label the card lacks"
tdlg "$S/tn" "/srv/u/demo-c" new
mkwin tn "$S/tn"; inst tn; TNI=$(sk tn bitem); answer_file "$TNI" 'decision\tDo not trust (exit)\t\t2026-11-30T10:00:00\n'; wtick tn
[ -n "$TNI" ] && [ "$(keys tn)" = "2," ] && ok "the newer wording is read too: Do not trust types the No row (2)" || bad "trust new: item '$TNI' keys '$(keys tn)'"
mkwin tn2 "$S/tn"; inst tn2; TN2=$(sk tn2 bitem); answer_file "$TN2" 'decision\tTrust everything\t\t2026-11-30T10:00:00\n'; wtick tn2
[ -z "$(keys tn2)" ] && ok "a label the card does not have types nothing" || bad "trust odd label: keys '$(keys tn2)'"
echo "== the folder-trust dialog: a quote above another dialog, a quote above the real one, no footer, the flag off"
{ echo "● I saw this earlier:"; echo " Do you trust the files in this folder?"; echo " /srv/u/demo-d"; echo " ❯ 1. Yes, proceed"; echo "   2. No, exit"; echo "$RULE"; echo " Pick a fruit"; echo " ❯ 1. Yes"; echo "   2. No"; echo; echo " Enter to select · Esc to cancel"; } > "$S/tq"
mkwin tq "$S/tq"; q0=$(qn); inst tq; TQI=$(sk tq bitem)
sq_trust_load "$(pane tq)" && bad "sq_trust_load read a quote as the dialog" || ok "sq_trust_load refuses a trust dialog quoted above another dialog"
[ "$(qn)" = "$q0" ] && [ -z "$TQI" ] && ok "no item at all for it (no trust card, no ordinary card)" || bad "trust quote: items $(( $(qn) - q0 ))"
{ echo " Do you trust the files in this folder?"; echo " /srv/u/quoted"; echo " ❯ 1. No, exit"; echo "   2. Yes, proceed"; echo "$RULE"; } > "$S/tr3"; tdlg "$S/tr3b" "/srv/u/real"; cat "$S/tr3b" >> "$S/tr3"
mkwin t3 "$S/tr3"; inst t3; T3I=$(sk t3 bitem); answer_file "$T3I" 'decision\tTrust this folder\t\t2026-11-30T10:00:00\n'; wtick t3
[ "$(keys t3)" = "1," ] && lq '"/srv/u/real" in text and "quoted" not in text' && ok "a quote above the real dialog: the card is the real one's, the key is its Yes row" || bad "trust quote above real: keys '$(keys t3)' $(lastq 'text')"
tdlg "$S/tf" "/srv/u/demo-e"; sed -i '/Esc to cancel/d' "$S/tf"
mkwin tf "$S/tf"; q0=$(qn); inst tf; wtick tf
[ "$(qn)" = "$q0" ] && [ -z "$(sk tf bitem)" ] && ok "no footer: no item" || bad "trust nofoot: items $(( $(qn) - q0 ))"
export SALA_CHOICE_BOARD=off; mkwin to "$S/tr2"; q0=$(qn); inst to; wtick to
[ "$(qn)" = "$q0" ] && [ -z "$(sk to bitem)" ] && [ -z "$(keys to)" ] && ok "the flag off: a trust dialog gets no item and no key" || bad "trust off: items $(( $(qn) - q0 ))"
export SALA_CHOICE_BOARD=on

echo "== no secret in what the board path sent"
if grep -qE 'sk-ant|hooks\.slack\.com' "$CALLS" 2>/dev/null; then bad "a secret-looking value reached the client: $(grep -oE '.{60}(sk-ant|hooks\.slack\.com).{30}' "$CALLS" | head -3)"; else ok "no key or webhook in any call"; fi
# (the stuck watch's own "Your move" row and instant alert take the dialog's text through scrub_text, as before; they come after the check above, so the wrapped fixtures below do not trip it)
echo "== a secret the pane wraps across a line break is masked whole (the reader's output, then the item, its subject, ask, options and the log)"
WD="$HOME/wrapdlg"; mkdir -p "$WD"
# invented values, built here: none of them is a real credential
WV_C="q7Zk2mXp9Lr4"; WV_S="w8Nb3vTc5Yh1"; WV_CODE="d4Fg6hJk8Qa2"; WV_STATE="e9Rt1uIo3Pz7"
WV_TOK="Ab3dE6gH9jK2mN5pQ8sT1vX4zC7fI0lO3rU6wY9aBd"; WV_KEY="sk-ant-api03-Zq8Wx3Lm7Vb2Nc5Hd9Tf1Rg4Ky6Jp0Sa"
export WV_C WV_S WV_CODE WV_STATE WV_TOK WV_KEY RULE WD
python3 - <<'PY'
import os
E = os.environ
vals = {"c": E["WV_C"], "s": E["WV_S"], "code": E["WV_CODE"], "state": E["WV_STATE"], "tok": E["WV_TOK"], "key": E["WV_KEY"]}
def cmd(kind, v):
    if kind in ("c", "s", "code", "state"): return "curl -s https://api.example.test/v1/run?x=1&%s=%s&y=2 -o /work/alpha/out.json" % (kind, v)
    if kind == "tok": return 'curl -s -H "X-Id: %s" https://api.example.test/v1/run -o /work/alpha/out.json' % v
    return "run-job --label nightly --key %s --out /work/alpha/out.json" % v
for kind, v in vals.items():
    for w in range(14, 81):
        c = cmd(kind, v)   # the pane cuts the line at the width, mid-word
        with open("%s/%s.%d" % (E["WD"], kind, w), "w") as f:
            f.write("● Working on it.\n\n%s\n Bash command\n\n" % E["RULE"])
            for i in range(0, len(c), w): f.write("   %s\n" % c[i:i + w])
            f.write("\n Do you want to proceed?\n ❯ 1. Yes\n   2. Yes, and don't ask again for similar commands in /work/alpha\n   3. No\n\n Esc to cancel · Tab to amend\n")
PY
WRAPFILE=""
wrap_read() { ( tmux() { if [ "$1" = capture-pane ]; then cat "$WRAPFILE"; fi; }; sq_perm_read x ); }   # the reader on a screen read from a file
for k in c s code state tok key; do for w in $(seq 14 80); do WRAPFILE="$WD/$k.$w"; wrap_read > "$WD/out.$k.$w" 2>/dev/null; done; done
WRES=$(python3 - "$WD" <<'PY'
import os, sys
E = os.environ; d = sys.argv[1]
vals = {"c": E["WV_C"], "s": E["WV_S"], "code": E["WV_CODE"], "state": E["WV_STATE"], "tok": E["WV_TOK"], "key": E["WV_KEY"]}
n = unread = 0; bad = []
for k, v in vals.items():
    for w in range(14, 81):
        n += 1; t = open("%s/out.%s.%d" % (d, k, w)).read()
        if "\ncmd\t" not in "\n" + t: unread += 1; continue
        if any(v[i:i + 5] in t for i in range(len(v) - 4)): bad.append("%s@%d" % (k, w))
print("%d %d %d %s" % (n, unread, len(bad), " ".join(bad[:10])))
PY
)
[ "${WRES%% *}" = 402 ] && [ "$(echo "$WRES" | cut -d' ' -f2)" = 0 ] && ok "402 wrapped dialogs (6 kinds, widths 14 to 80) were all read as permission dialogs" || bad "wrapped fixtures: $WRES"
[ "$(echo "$WRES" | cut -d' ' -f3)" = 0 ] && ok "no 5-character piece of a wrapped c=, s=, code=, state= value, 42-character token or sk-ant- key is in the reader's command, file or summary" || bad "wrapped secrets leaked: $WRES"
wrap_read_cmd() { WRAPFILE="$WD/$1.$2"; wrap_read | sed -n 's/^cmd\t//p'; }
WRC=$(wrap_read_cmd c 17); case $WRC in *"c=…"*) ok "the wrapped value reads as c=… in the command" ;; *) bad "wrapped c= command: $WRC" ;; esac
WRP=$(wrap_read_cmd tok 80); case $WRP in *"X-Id: …"*"/work/alpha/out.json"*) ok "the words around a masked wrapped value stay readable" ;; *) bad "wrapped token command: $WRP" ;; esac
for kw in c:14 s:31 code:60 state:23 tok:14 tok:37 key:14 key:45; do
    k=${kw%%:*}; w=${kw##*:}; n="e$k$w"
    mkwin "$n" "$WD/$k.$w"; q0=$(qn); inst "$n"; WI=$(sk "$n" bitem)
    [ "$(qn)" = $((q0 + 1)) ] && [ -n "$WI" ] || { bad "wrapped $k at $w: no item raised"; continue; }
    V=$(eval "echo \$WV_$(echo "$k" | tr a-z A-Z)"); [ "$k" = tok ] && V=$WV_TOK; [ "$k" = key ] && V=$WV_KEY; export V
    lq 'not any(__import__("os").environ["V"][i:i + 5] in " ".join([text, o["subject"], o["ask"]] + options) for i in range(len(__import__("os").environ["V"]) - 4))' && ok "wrapped $k at width $w: nothing of the value on the item (text, subject, ask, options)" || bad "wrapped $k at $w leaked: $(lastq 'o["subject"]') / $(lastq 'text')"
    grep "raised $WI for $n" "$WLOG" | python3 -c 'import os, sys
v = os.environ["V"]; t = sys.stdin.read(); sys.exit(0 if t and not any(v[i:i + 5] in t for i in range(len(v) - 4)) else 1)' && ok "wrapped $k at width $w: nothing of the value in the log line" || bad "wrapped $k at $w: log $(grep "raised $WI for $n" "$WLOG")"
done
[ "$(grep -c "raised .* for e.*: " "$WLOG")" = 0 ] && grep "raised .* for ec14" "$WLOG" | grep -q "(a permission dialog)$" && ok "the raise log line of a permission card carries the item and the session only, no screen text" || bad "raise log lines: $(grep 'raised .* for e' "$WLOG" | head -2)"

echo "== a permission dialog: the log says which command and file were allowed (masked, cut, one line)"
PAD1="pad001 pad002 pad003 pad004 pad005 pad006 pad007 pad008 pad009 pad010 pad011 pad012 pad013 pad014 pad015 pad016"
PAD2="pad101 pad102 pad103 pad104 pad105 pad106 pad107 pad108 pad109 pad110 pad111 pad112 pad113 pad114 pad115 pad116"
PAD3="pad201 pad202 pad203 pad204 pad205 pad206 pad207 pad208 pad209 pad210 pad211 pad212 pad213 pad214 pad215 padEND"
pdlg "$S/qw" "Bash command" "curl -s \"https://api.example.test/v1/items?c=abc123xyz&s=sekrit99\" -o /work/alpha/out.json?s=sekrit99" "$PAD1" "$PAD2" "$PAD3" "Fetch the items"
mkwin qw "$S/qw" "$S/pm2"; inst qw; PWI=$(sk qw bitem)
answer_file "$PWI" 'decision\tAllow once\t\t2026-11-30T10:00:00\n'; wtick qw
[ "$(keys qw)" = "1," ] && ok "Allow once typed the Yes row" || bad "long command: keys '$(keys qw)'"
PWL=$(grep "permission dialog of qw: .* answered from the board: allow" "$WLOG")
printf '%s' "$PWL" | python3 -c 'import re, sys
t = sys.stdin.read(); m = re.search(r"· command: (.*); file: (.*)$", t)
sys.exit(0 if m and "\n" not in t and not re.search(r"[\x00-\x08\x0b-\x1f]", t) and m.group(1).startswith("curl -s") and "api.example.test" in m.group(1) and "/work/alpha/out.json" in m.group(2) else 1)' && ok "the answer line holds the command and the file, on one line" || bad "no command and file in: $PWL"
case $PWL in *abc123xyz*|*sekrit99*) bad "a secret value is in the answer line: $PWL";; *) ok "the c= and s= values are masked in the answer line";; esac
printf '%s' "$PWL" | python3 -c 'import re, sys
m = re.search(r"· command: (.*); file: (.*)$", sys.stdin.read())
sys.exit(0 if m and len(m.group(1)) <= 200 and m.group(1).endswith("…") and "padEND" not in m.group(1) and len(m.group(2)) <= 200 else 1)' && ok "a long command is cut to 200 characters and says so" || bad "the command is not cut: $PWL"

pdlg "$S/qg" "Bash command" "cat /work/alpha/.env.local c=abc123xyz" "Show the env file"
mkwin qg "$S/qg"; inst qg; PGI=$(sk qg bitem); c0=$(cn)
answer_file "$PGI" 'decision\tAllow once\t\t2026-11-30T10:00:00\n'; wtick qg
[ -z "$(keys qg)" ] && [ "$(lastclose --reason)" = "armed: nothing was typed; the confirming tap is asked on a new item" ] && ok "the first tap on a protected dialog: nothing typed, the item says so" || bad "first tap: keys '$(keys qg)' reason '$(lastclose --reason)'"
PGL=$(grep "dialog of qg touches a protected place" "$WLOG")
case $PGL in *"· command: cat /work/alpha/.env.local c=… ⏎ Show the env file; file: /work/alpha/.env.local"*) ok "the arm line holds the masked command and the file";; *) bad "arm line: $PGL";; esac
PGI2=$(sk qg bitem); answer_file "$PGI2" 'decision\tConfirm allow\t\t2026-11-30T10:02:00\n'; wtick qg
PGL=$(grep "permission dialog of qg: .* answered from the board: allow" "$WLOG")
case $PGL in *"· command: cat /work/alpha/.env.local c=… ⏎ Show the env file; file: /work/alpha/.env.local"*) ok "the second-tap allow line holds the masked command and the file";; *) bad "second tap line: $PGL";; esac
mkwin qj "$S/qg"; inst qj; PJI=$(sk qj bitem); answer_file "$PJI" 'decision\tDeny\t\t2026-11-30T10:00:00\n'; wtick qj
case $(grep "permission dialog of qj: .* answered from the board: deny" "$WLOG") in *"· command: cat /work/alpha/.env.local c=… ⏎ Show the env file; file: /work/alpha/.env.local"*) ok "the deny line holds the masked command and the file";; *) bad "deny line: $(grep 'dialog of qj' "$WLOG")";; esac

echo "== a tap that came too late says so on the item, in plain words"
[ "$(lastclose --reason)" = "pressed: deny" ] && ok "a tap in time closes with what was pressed" || bad "in time: $(lastclose --reason)"
LATE_ARM="moot: too late, the confirming tap came more than 300 seconds after the first, so nothing was typed; asked again on a new item"
LATE_WIN="moot: too late, the window changed before your tap, so nothing was typed"
LATE_GONE="moot: too late, the permission dialog is gone, so nothing was typed"
mkwin qr "$S/qg"; inst qr; PRI=$(sk qr bitem); answer_file "$PRI" 'decision\tAllow once\t\t2026-11-30T10:00:00\n'; wtick qr
PRI2=$(sk qr bitem); use qr; sq_set "$(sq_key qr).barm" $(( $(date +%s) - 400 ))
answer_file "$PRI2" 'decision\tConfirm allow\t\t2026-11-30T10:09:00\n'; wtick qr
[ -z "$(keys qr)" ] && [ "$(lastclose --reason)" = "$LATE_ARM" ] && ok "a confirming tap after 5 minutes: nothing typed, the item says it was too late" || bad "late second tap: keys '$(keys qr)' reason '$(lastclose --reason)'"

mkwin qt "$S/qw" "$S/pm2"; inst qt; PTI=$(sk qt bitem); c0=$(cn)
answer_file "$PTI" 'decision\tAllow once\t\t2026-11-30T10:00:00\n'; sendkey qt c
use qt; sq_board_answer qt "$(sq_key qt)" "$(pane qt)" x
[ "$(keys qt)" = "c," ] && [ "$(cn)" = $((c0 + 1)) ] && [ "$(lastclose --reason)" = "$LATE_WIN" ] && [ -z "$(sk qt bitem)" ] && ok "a tap after the window changed: nothing typed, the item closed with the too-late words" || bad "window gone: keys '$(keys qt)' closes $(( $(cn) - c0 )) reason '$(lastclose --reason)' item '$(sk qt bitem)'"

mkwin qv "$S/qw"; inst qv; PVI=$(sk qv bitem); c0=$(cn)
answer_file "$PVI" 'decision\tAllow once\t\t2026-11-30T10:00:00\n'
eval "$(declare -f sq_perm_load | sed '1s/^sq_perm_load/real_perm_load/')"; sq_perm_load() { return 1; }   # the reader says the screen is no dialog (the one stand-in here)
use qv; sq_board_answer qv "$(sq_key qv)" "$(pane qv)" x
eval "$(declare -f real_perm_load | sed '1s/^real_perm_load/sq_perm_load/')"
[ -z "$(keys qv)" ] && [ "$(cn)" = $((c0 + 1)) ] && [ "$(lastclose --reason)" = "$LATE_GONE" ] && ok "a tap when the screen is no permission dialog: nothing typed, the item says the dialog is gone" || bad "dialog gone: keys '$(keys qv)' closes $(( $(cn) - c0 )) reason '$(lastclose --reason)'"
grep -q "qv: $PVI is answered, held: the screen is no longer a permission dialog" "$WLOG" && ok "the late tap is still logged" || bad "no late log line for qv"

echo "== a read that fails is not a changed window and not a gone dialog: the item is held, not closed"
swap() {  # <function> <stand-in body> → keeps the real function as real_<function> and puts the stand-in in its place
    eval "$(declare -f "$1" | sed "1s/^$1/real_$1/")"; eval "$1() { $2; }"
}
unswap() { eval "$(declare -f "real_$1" | sed "1s/^real_$1/$1/")"; }
mkwin qa "$S/qw"; inst qa; PAI=$(sk qa bitem); c0=$(cn); PAH=$(sk qa bhash)
answer_file "$PAI" 'decision\tAllow once\t\t2026-11-30T10:00:00\n'
swap sq_read 'return 1'; use qa; sq_board_answer qa "$(sq_key qa)" "$(pane qa)" x; unswap sq_read
[ -z "$(keys qa)" ] && [ "$(cn)" = "$c0" ] && [ "$(sk qa bitem)" = "$PAI" ] && [ "$(sk qa bhash)" = "$PAH" ] && [ -n "$PAH" ] && ok "a pane read that fails: nothing typed, the item not closed, its state kept" || bad "failed read: keys '$(keys qa)' closes $(( $(cn) - c0 )) item '$(sk qa bitem)' hash '$(sk qa bhash)'"
grep -q "qa: $PAI is answered, held" "$WLOG" && ok "the held tap is noted in the log" || bad "no held note for qa"
use qa; sq_board_answer qa "$(sq_key qa)" "$(pane qa)" x
[ "$(keys qa)" = "1," ] && ok "the next poll, with the pane readable, types the answer" || bad "retry: keys '$(keys qa)'"

mkwin qb "$S/qw"; inst qb; PBI=$(sk qb bitem); c0=$(cn)
answer_file "$PBI" 'decision\tAllow once\t\t2026-11-30T10:00:00\n'
swap sq_perm_load 'return 2'; use qb; sq_board_answer qb "$(sq_key qb)" "$(pane qb)" x; unswap sq_perm_load
[ -z "$(keys qb)" ] && [ "$(cn)" = "$c0" ] && [ "$(sk qb bitem)" = "$PBI" ] && [ -n "$(sk qb bhash)" ] && ok "a dialog read that fails: nothing typed, the item held open with its state" || bad "failed dialog read: keys '$(keys qb)' closes $(( $(cn) - c0 )) item '$(sk qb bitem)'"
swap sq_perm_load 'return 1'; use qb; sq_board_answer qb "$(sq_key qb)" "$(pane qb)" x; unswap sq_perm_load
[ -z "$(keys qb)" ] && [ "$(cn)" = $((c0 + 1)) ] && [ "$(lastclose --reason)" = "$LATE_GONE" ] && ok "a read that shows no dialog closes the item with the dialog-is-gone reason" || bad "no dialog: keys '$(keys qb)' closes $(( $(cn) - c0 )) reason '$(lastclose --reason)'"
sq_perm_load "%99999"; PRC=$?
[ "$PRC" = 2 ] && ok "sq_perm_load says 2 for a pane tmux cannot read" || bad "sq_perm_load on a missing pane: $PRC"
sq_perm_load "$(pane qb)"; PRC=$?
[ "$PRC" = 0 ] && ok "sq_perm_load says 0 for a permission dialog" || bad "sq_perm_load on a dialog: $PRC"
sq_perm_load "$(pane rd)"; PRC=$?
[ "$PRC" = 1 ] && ok "sq_perm_load says 1 for a screen with no permission dialog" || bad "sq_perm_load on a choice window: $PRC"

echo "== a second tap with no first tap on record says so; an expired first tap says how long"
LATE_NOARM="moot: too late, no first tap is on record for this window, so nothing was typed; asked again on a new item"
mkwin qn1 "$S/qg"; inst qn1; PN1=$(sk qn1 bitem); q0=$(qn)
answer_file "$PN1" 'decision\tConfirm allow\t\t2026-11-30T10:00:00\n'; wtick qn1
[ -z "$(keys qn1)" ] && [ "$(lastclose --reason)" = "$LATE_NOARM" ] && [ "$(qn)" = $((q0 + 1)) ] && ok "a second tap with no arm: nothing typed, the no-first-tap reason, asked again" || bad "no arm: keys '$(keys qn1)' reason '$(lastclose --reason)' items $(( $(qn) - q0 ))"
case $(lastclose --reason) in *"more than"*) bad "the no-arm reason claims a delay";; *) ok "the no-arm reason does not claim a delay";; esac
[ "${#LATE_NOARM}" -lt 160 ] && [ "${#LATE_ARM}" -lt 160 ] && ok "both reasons are under 160 characters" || bad "reason lengths ${#LATE_NOARM} ${#LATE_ARM}"
mkwin qn2 "$S/qg"; inst qn2; PN2=$(sk qn2 bitem); answer_file "$PN2" 'decision\tAllow once\t\t2026-11-30T10:00:00\n'; wtick qn2
PN3=$(sk qn2 bitem); use qn2; sq_set "$(sq_key qn2).barm" $(( $(date +%s) - 400 ))
answer_file "$PN3" 'decision\tConfirm allow\t\t2026-11-30T10:09:00\n'; wtick qn2
[ -z "$(keys qn2)" ] && [ "$(lastclose --reason)" = "$LATE_ARM" ] && ok "an expired first tap: the more-than-N-seconds reason" || bad "expired arm: keys '$(keys qn2)' reason '$(lastclose --reason)'"

echo "== the answer log masks more than c= and s=: Authorization values, tokens, password pairs, env assignments, curl -u"
FS=fake-secret-value; FB=ZmFrZS1zZWNyZXQtdmFsdWU
MI=0
for cmdline in \
    "curl -H \"Authorization: Basic $FB=\" https://h.example.test/x" \
    "curl -H \"Authorization: Bearer $FS\" https://h.example.test/x" \
    "curl -H \"authorization: $FS\" https://h.example.test/x" \
    "curl -H \"AUTHORIZATION=Token $FS\" https://h.example.test/x" \
    "echo the header is Bearer $FS now" \
    "echo password: $FS" \
    "echo Passwd=$FS" \
    "curl --data '{\"passwd\": \"$FS\"}' https://h.example.test/x" \
    "echo API_KEY: $FS" \
    "echo secret=$FS" \
    "MY_API_TOKEN=$FS ./run.sh" \
    "export DB_PASS=$FS" \
    "SERVICE_SECRET=$FS make" \
    "curl -u admin:$FS https://h.example.test/x" \
    "curl --user \"admin:$FS\" https://h.example.test/x" \
    "curl https://admin:$FS@h.example.test/x"; do
    MI=$((MI + 1)); n=mk$MI
    pdlg "$S/$n" "Bash command" "$cmdline" "Call it"
    mkwin "$n" "$S/$n"; q0=$(qn); inst "$n"; MKI=$(sk "$n" bitem)
    [ "$(qn)" = $((q0 + 1)) ] || { bad "mask form $MI: no item raised"; continue; }
    answer_file "$MKI" 'decision\tAllow once\t\t2026-11-30T10:00:00\n'; wtick "$n"
    ML=$(grep "dialog of $n[: ]" "$WLOG")
    case $ML in *"command: "*) ;; *) bad "mask form $MI: no command in the log line: $ML"; continue;; esac
    case $ML in *"$FS"*|*"$FB"*) bad "mask form $MI is in the log line in clear: $ML";; *) ok "mask form $MI: the secret is not in the log line";; esac
    lq 'not any(x in text + o["subject"] + o["ask"] for x in ("fake-secret-value", "ZmFrZS1zZWNyZXQtdmFsdWU"))' && ok "mask form $MI: nor on the item" || bad "mask form $MI on the item: $(lastq 'text')"
done
mkwin mkn "$S/qg"; inst mkn; MKN=$(sk mkn bitem); answer_file "$MKN" 'decision\tDeny\t\t2026-11-30T10:00:00\n'; wtick mkn
case $(grep "dialog of mkn[: ]" "$WLOG") in *"command: cat /work/alpha/.env.local c=… ⏎ Show the env file; file: /work/alpha/.env.local"*) ok "a command with nothing secret in it is still logged whole";; *) bad "plain command: $(grep 'dialog of mkn' "$WLOG")";; esac

echo "== the answer log masks digest, cookie, escaped-JSON, glued -u and spaced secrets (invented values)"
# each row: the secret values (space apart) | the command line
MORE=(
    '9f8e7d6c5b4a|curl -H "Authorization: Digest username=zed, response=9f8e7d6c5b4a" https://h.example.test/x'
    'Cn0nce77aa No7ce88bb|echo cnonce=Cn0nce77aa nonce=No7ce88bb'
    'hunter2zz|curl -d "{\"password\":\"hunter2zz\"}" https://h.example.test/x'
    'zz99Top|curl -d "{\"token\": \"zz99Top\"}" https://h.example.test/x'
    'Glued77|curl -ualice:Glued77 https://h.example.test/x'
    'Glued78|curl --user=alice:Glued78 https://h.example.test/x'
    'Prox79|curl --proxy-user=a:Prox79 https://h.example.test/x'
    'SeSs1on9Zz|curl -H "Cookie: session=SeSs1on9Zz" https://h.example.test/x'
    'SeSs2on8Yy|curl -H "Set-Cookie: sid=SeSs2on8Yy; Path=/" https://h.example.test/x'
    'abcdefghij1234|echo x TOKEN abcdefghij1234 now'
    'abcdefghij5678|run-job --token abcdefghij5678 --out /srv/u/out.json')
MJ=0
for row in "${MORE[@]}"; do
    MV=${row%%|*}; cmdline=${row#*|}
    MJ=$((MJ + 1)); n=mm$MJ
    pdlg "$S/$n" "Bash command" "$cmdline" "Call it"
    mkwin "$n" "$S/$n"; q0=$(qn); inst "$n"; MKI=$(sk "$n" bitem)
    [ "$(qn)" = $((q0 + 1)) ] || { bad "more mask form $MJ: no item raised"; continue; }
    answer_file "$MKI" 'decision\tAllow once\t\t2026-11-30T10:00:00\n'; wtick "$n"
    ML=$(grep "dialog of $n[: ]" "$WLOG")
    case $ML in *"command: "*) ;; *) bad "more mask form $MJ: no command in the log line: $ML"; continue;; esac
    GONE=1; for v in $MV; do case $ML in *"$v"*) GONE=0;; esac; done
    [ "$GONE" = 1 ] && ok "more mask form $MJ: the secret is not in the log line" || bad "more mask form $MJ is in the log line in clear: $ML"
    export MV; lq 'not any(x in text + o["subject"] + o["ask"] for x in __import__("os").environ["MV"].split())' && ok "more mask form $MJ: nor on the item" || bad "more mask form $MJ on the item: $(lastq 'text')"
done
PLAIN=("git status" "cat /etc/hosts:8080 /srv/u/b:c/d.txt" "ls C:/data/x; grep a:b file" "echo token" "grep -r password docs/")
pdlg "$S/mpl" "Bash command" "${PLAIN[@]}"
WRAPFILE="$S/mpl"; PLC=$(wrap_read | sed -n 's/^cmd\t//p')
PLX=$(printf '%s ⏎ ' "${PLAIN[@]}"); PLX=${PLX% ⏎ }
[ "$PLC" = "$PLX" ] && ok "ordinary command text is left unchanged" || bad "ordinary text changed: $PLC"
python3 -c 'print("   " + "a-" * 60000)' > "$S/mlong.cmd"
{ echo "● Working on it."; echo; echo "$RULE"; echo " Bash command"; echo; cat "$S/mlong.cmd"; echo; echo " Do you want to proceed?"; echo " ❯ 1. Yes"; echo "   2. No"; echo; echo " Esc to cancel · Tab to amend"; } > "$S/mlong"
WRAPFILE="$S/mlong"; T0=$(date +%s%N); wrap_read > "$S/mlong.out"; T1=$(date +%s%N)
MS=$(( (T1 - T0) / 1000000 ))
grep -q "^cmd	" "$S/mlong.out" && [ "$MS" -lt 5000 ] && ok "a 120000-character run of a-a-a- is read in ${MS} ms (under 5000)" || bad "long run: ${MS} ms, read: $(grep -c '^cmd	' "$S/mlong.out")"

exit "$fail"
