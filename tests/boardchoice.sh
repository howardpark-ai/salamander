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
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_STUCK_POST SALA_RC_SESSION SALA_CHOICE_BOARD SALA_CHOICE_RAISE_CMD SALA_CHOICE_POLL_CMD SALA_CHOICE_CLOSE_CMD SALA_STACKSHOT_DIR SALA_SCOPES FAKE_CLIENT_FAIL FAKE_CLIENT_NOCLOSE
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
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
. "$ROOT/lib/common.sh"
. "$ROOT/lib/stuck.sh"
mkdir -p "$SALA_STATE_DIR"; : >> "$SQ_STATE"
wlog() { echo "$*" >> "$WLOG"; }
eval "$(sed -n '/^sq_locked() {/,/^}/p' "$ROOT/lib/watch.sh")"   # the watch's own pass, run here with the pane list stubbed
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
  echo " ❯ 1. Zebra"; echo "      A striped one"; echo "   2. Apple"; echo "      A red one"; echo "   3. Cherry"; echo "      A small one"; echo; echo " Enter to select · Esc to cancel"; } > "$S/fruit"
win "$S/alt" "Which fruit now?" "Mango" "Apple" "Plum"
win "$S/rec" "Which model?" "Default (Recommended)" "Sonnet" "Haiku"
win "$S/multi" "Pick fruits?" "[ ] Zebra" "[✔] Apple" "[ ] Cherry"
win "$S/stray" "Which fruit?" "Zebra" "Apple" "Cherry" > /dev/null; sed -i 's/^   2\. Apple$/   2. Apple\n      7. not an option/' "$S/stray"
win "$S/seven" "Which day?" Mon Tue Wed Thu Fri Sat Sun
win "$S/collide" "Which database?" "Use the production database with every extra A" "Use the production database with every extra B" "Skip it"
win "$S/long" "Which one?" "Use the production database with every extra and a very long label" "Skip it"
win "$S/digits" "How many workers?" "Use 3 workers" "Use 1 worker" "Use 2 workers"
{ echo "● Working on it."; echo; echo "$RULE"; echo " Which layout?"; echo
  echo " ❯ 1. Compact    ┌───────────┐"; echo "   2. Spacious   │ roomy     │"; echo "   3. Dense      │ tight     │"; echo "                 └───────────┘"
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
sq_opts_load "$(pane rd)" && [ "$SQ_OPT_STATUS" = ok ] && [ "$SQ_OPT_KIND" = choice ] && [ "${SQ_OPT_L[*]}" = "Zebra Apple Cherry" ] && [ "${SQ_OPT_N[*]}" = "1 2 3" ] && [ "$SQ_OPT_FOCUS" = 1 ] && ok "sq_options: choice, 3 options in the window's order, focus 1" || bad "sq_options: '$SQ_OPT_STATUS' '$SQ_OPT_KIND' '${SQ_OPT_L[*]}' focus '$SQ_OPT_FOCUS'"
case "$SQ_OPT_ROWS" in *$'opt\t2\tApple\tA red one'*) ok "sq_options: an option's description is the line under it";; *) bad "sq_options rows: $SQ_OPT_ROWS";; esac
mkwin rl "$S/long"; sq_opts_load "$(pane rl)"
[ "${#SQ_OPT_L[0]}" -le 40 ] && [ "${#SQ_OPT_L[0]}" -ge 36 ] && [ "${SQ_OPT_L[0]: -1}" = "…" ] && ok "sq_options: a long label is cut to 40 characters at most" || bad "sq_options: long label '${SQ_OPT_L[0]}' (${#SQ_OPT_L[0]})"
mkwin rp "$S/preview"; sq_opts_load "$(pane rp)"
[ "$SQ_OPT_STATUS" = ok ] && [ "$SQ_OPT_KIND" = preview ] && [ "${SQ_OPT_L[*]}" = "Compact Spacious Dense" ] && ok "sq_options: a preview card is read from its option column" || bad "sq_options preview: '$SQ_OPT_STATUS' '$SQ_OPT_KIND' '${SQ_OPT_L[*]}'"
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
[ "$(lastq 'options')" = "['Zebra=A striped one', 'Apple=A red one', 'Cherry=A small one']" ] && ok "the item's options are the window's own, in its order, with its descriptions" || bad "options: $(lastq 'options')"
[ "$(lastq 'o["recommended"]')" = Zebra ] && ok "no option marked in the window: the client's one recommended is the first (the ask says none)" || bad "recommended: $(lastq 'o["recommended"]')"
case "$(lastq 'o["ask"]')" in *"Recommend: none, your call"*) ok "the ask says: Recommend: none, your call";; *) bad "ask: $(lastq 'o["ask"]')";; esac
[ "$(lastq 'o["sender"]')" = sala-choice ] && ok "filed under the sender sala-choice" || bad "sender: $(lastq 'o["sender"]')"
case "$(lastq 'o["subject"]')" in "[gamma] a: Which fruit do you want?"*) ok "subject: scope, pane, the window's question";; *) bad "subject: $(lastq 'o["subject"]')";; esac
inst a; wtick a; wtick a; inst a
[ "$(qn)" = $((q0 + 1)) ] && ok "the watch's ticks and a second alert: still one item (one step under the one lock)" || bad "after repeat ticks $(( $(qn) - q0 )) items"
[ "$(sk a bitem)" = "$ITEM" ] && ok "the item id is unchanged" || bad "item id now $(sk a bitem)"
[ -z "$(keys a)" ] && ok "nothing was typed into the pane" || bad "keys: $(keys a)"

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
[ "$(keys p)" = "2," ] && [ "$(qn)" = "$q0" ] && ok "the window is still drawn after the press: no second key, no new item" || bad "after the press keys '$(keys p)'"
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
[ "$(cn)" = $((c0 + 1)) ] && [ "$(lastclose --reason)" = "moot: the window changed" ] && ok "the old item was closed as moot" || bad "changed: closes $(( $(cn) - c0 )) reason '$(lastclose --reason)'"
[ "$(qn)" = $((q0 + 1)) ] && [ "$(sk c bitem)" != "$CI" ] && [ -n "$(sk c bitem)" ] && ok "a new item was raised for the new window" || bad "changed: items $(( $(qn) - q0 )), bitem '$(sk c bitem)'"
[ "$(lastq 'options')" = "['Mango=Pick “Mango”.', 'Apple=Pick “Apple”.', 'Plum=Pick “Plum”.']" ] && [ "$(lastq 'o["request-id"]')" != "$R1" ] && ok "its options are the new window's, under a request id of its own" || bad "new item: $(lastq 'options') $(lastq 'o["request-id"]')"
wtick c; inst c
[ "$(keys c)" = "c," ] && ok "the new item has no answer: still nothing typed" || bad "keys after: '$(keys c)'"

echo "== answered by hand"
mkwin h "$S/fruit"; inst h; HI=$(sk h bitem); c0=$(cn)
sendkey h x   # the person answers in the terminal
wtick h
[ "$(keys h)" = "x," ] && ok "the hand's own key is the only key the pane got" || bad "hand, keys: '$(keys h)'"
[ "$(cn)" = $((c0 + 1)) ] && [ "$(lastclose --reason)" = "moot: the pane no longer shows the window (answered in the terminal)" ] && ok "the item was closed as moot" || bad "hand: closes $(( $(cn) - c0 )) reason '$(lastclose --reason)'"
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
[ "$(cn)" = $((c0 + 3))  ] && [ -z "$(sk mu bpend)" ] && [ "$(lastclose --reason)" = "moot: the pane no longer shows the window (answered in the terminal)" ] && ok "two failed ticks, then the close goes through" || bad "moot late: $(( $(cn) - c0 )) calls, bpend '$(sk mu bpend)'"

echo "== the hook leaves the board step to the watch tick"
mkwin hd "$S/fruit"; q0=$(qn); SQ_BOARD_DEFER=1 inst hd
[ "$(qn)" = "$q0" ] && [ -z "$(sk hd bitem)" ] && [ -n "$(sk hd posted)" ] && ok "the instant alert posts and raises no board item" || bad "defer: items $(( $(qn) - q0 )), bitem '$(sk hd bitem)'"
wtick hd
[ "$(qn)" = $((q0 + 1)) ] && [ -n "$(sk hd bitem)" ] && ok "the watch's next tick raises it" || bad "defer tick: items $(( $(qn) - q0 ))"
grep -q 'SQ_BOARD_DEFER=1' "$ROOT/lib/hook.sh" && ok "hook notify sets it" || bad "hook.sh does not set SQ_BOARD_DEFER"

echo "== a path with a quote in it"
Q="$HOME/it's here"; ln -s "$ROOT" "$Q"; c0=$(cn)
out=$(SALA_ROOT="$Q" sq_board_run CLOSE SALA_CHOICE_REQUEST=never-filed SALA_CHOICE_ITEM=- SALA_CHOICE_REASON=t SALA_CHOICE_SESSION=q </dev/null); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ] && [ "$(cn)" = $((c0 + 1)) ] && [ "$(lastclose --request-id)" = never-filed ] && ok "the default close command runs from a SALA_ROOT with a quote in it" || bad "quote path: rc $rc '$out'"
rm -f "$Q"

echo "== a failing raise is retried a few times, then left"
mkwin f "$S/fruit"; export FAKE_CLIENT_FAIL=1; q0=$(qn); inst f; wtick f; wtick f; wtick f; wtick f
unset FAKE_CLIENT_FAIL
[ -z "$(sk f bitem)" ] && [ -z "$(keys f)" ] && ok "a refused raise: no item, no key" || bad "refused: bitem '$(sk f bitem)' keys '$(keys f)'"
[ "$(grep -c "raising for f failed" "$WLOG")" = 3 ] && ok "tried 3 times (SALA_CHOICE_TRIES) and then left alone" || bad "raise attempts logged: $(grep -c "raising for f failed" "$WLOG")"

echo "== no secret in what the board path sent"
if grep -qE 'sk-ant|hooks\.slack\.com' "$CALLS" 2>/dev/null; then bad "a secret-looking value reached the client"; else ok "no key or webhook in any call"; fi
exit "$fail"
