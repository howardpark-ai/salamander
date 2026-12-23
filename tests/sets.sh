#!/usr/bin/env bash
# Recycle sets (common.sh, "recycle sets"): the record a relaunch keeps under its label, and the one post it makes, only when a pane
# is left for the owner. What is checked is the set's state and whether a post goes out, never its wording (grouping apart).
# The set state under concurrent writers; a real recycle leaving two panes behind, both back in one retry pass →
# the set closed; a give-up (a pane gone) → "closed at n/N" exactly once and never "set closed"; the invoking pane:
# tests/sets-self.sh (split out, so the two run side by side); two workers on one set (the self-worker case)
# both keep running and the count covers both; a newer recycle stops a worker; a deferred pane keeps its set open until
# watch relaunches it; a pane that said ready but is held by background shells only (registry state 'shell') goes on the
# deferred list at once, and a pane still pending when the retry window ends is deferred, not given up. The
# post-recycle command through the set: stubbed to a file of one "<started>|<skipped>|<flag_at>" line per call, it fires ONCE PER CLEARED
# FLAG, with the flag's time as started and flag_at and the panes not got back as skipped (the flag rule itself, and a strict fake of the client: tests/flags.sh); never while the flag is open, for a set the driver has not reported, or a stopped worker.
# Slack stubbed to a file (SALA_NOTIFY_CMD). Isolated HOME, a private tmux socket, the compiled fake claude
# (tests/fake-claude.c). Usage: bash tests/sets.sh   (exit 0 = pass)
set -u
unset TMUX_PANE XDG_STATE_HOME SALA_SET SALA_SET_SELF SALA_POST_RECYCLE_CMD SALA_RECYCLE SALA_RETRY_WORKER
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # short timings, ok/bad/waitfor, tmux_socket_rm
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
as_op_unit   # the guarded verbs this suite runs itself stand for the queue's runner (tests/lib.sh, 5)
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects/x" "$HOME/.local/bin" "$HOME/.local/share/tmux/resurrect"
touch "$HOME/.claude/salamander-rc.stopped"      # no Remote Control server in the sandbox
mkdir -p "$HOME/.local/share/claude/versions"; cc -o "$HOME/.local/share/claude/versions/9.9.9" "$ROOT/tests/fake-claude.c" || { rm -rf "$HOME"; exit 1; }   # the temp HOME goes with this exit (an EXIT trap may not exist yet here)
ln -s "$HOME/.local/share/claude/versions/9.9.9" "$HOME/.local/bin/claude"   # as the CLI installs it: the launcher target's name is the version
printf '#!/bin/sh\necho "$*" >> "%s/systemd-run.txt"\n' "$HOME" > "$HOME/.local/bin/systemd-run"; chmod +x "$HOME/.local/bin/systemd-run"   # watch launches nothing
export PATH="$HOME/.local/bin:$PATH" FAKE_LOG="$HOME/fake.log"
POSTS="$HOME/posts.txt"; export SALA_NOTIFY_CMD="{ cat; echo '%%'; } >> $POSTS"   # one post per record, '%%' between them
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_AUTO_UPDATE=off SALA_AUTO_RECYCLE=off SALA_AGENT_CHECK=off
PR="$HOME/post-recycle.txt"   # the post-recycle command, stubbed: one "<started>|<skipped>|<flag_at>" line per call - ONE PER CLEARED FLAG (tests/flags.sh checks it against a strict fake of the client)
export SALA_POST_RECYCLE_CMD="printf '%s|%s|%s\n' \"\$SALA_RECYCLE_STARTED\" \"\$SALA_RECYCLE_SKIPPED\" \"\$SALA_RECYCLE_FLAG_AT\" >> $PR"
# (the shell's own reads, no grep/sed/cut/sort per call)
reports() { local n=0 l; if [ -s "$PR" ]; then while IFS= read -r l || [ -n "$l" ]; do [ -n "$l" ] && n=$((n+1)); done < "$PR"; fi; echo "$n"; }
report() { local i=0 l; [ -r "$PR" ] || return 0; while IFS= read -r l || [ -n "$l" ]; do i=$((i+1)); [ "$i" = "$1" ] && { printf '%s\n' "$l"; return 0; }; done < "$PR"; }   # the n-th call: "<started>|<skipped>"
skipped() {   # its skipped list, as a sorted set
    local l f w i j out=() t; l=$(report "$1"); f=${l#*|}; [[ $l == *'|'* ]] || f=$l; f=${f%%|*}
    for w in $f; do
        i=${#out[@]}; out[i]=$w
        while [ "$i" -gt 0 ] && [[ ${out[i-1]} > ${out[i]} ]]; do t=${out[i-1]}; out[i-1]=${out[i]}; out[i]=$t; i=$((i-1)); done
    done
    echo "${out[*]-}"
}
started() { local l; l=$(report "$1"); echo "${l%%|*}"; }
flagat() { local l; l=$(report "$1"); echo "${l##*|}"; }   # the third field: SALA_RECYCLE_FLAG_AT, always the same epoch as started
SALA="$ROOT/bin/salamander"; SOCK="sala-sets-$$"; T="tmux -L $SOCK -f /dev/null"; RLOG="$HOME/.claude/salamander-revive.log"
unset TMUX; export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"   # this server stands in for the fleet's (common.sh, on_fleet_server)
cleanup() {
    local f p; for f in "$HOME"/.claude/salamander-retry*.pid; do [ -s "$f" ] && kill "$(<"$f")" 2>/dev/null; done
    $T kill-server 2>/dev/null; tmux_socket_rm; sleep 1
    for p in $(pgrep -x claude); do [ "$HOME/.local/share/claude/versions/9.9.9" -ef "/proc/$p/exe" ] && kill -9 "$p" 2>/dev/null; done
    rm -rf "$HOME" 2>/dev/null; true
}; trap cleanup EXIT
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux    # literal socket: the children run set -u
. "$ROOT/lib/common.sh"
show() { sed 's/^/      | /' "$POSTS" 2>/dev/null | grep -v '| %%$'; }
wait_lock() { lock_wait "$HOME/.claude/salamander-recycle.lock" 60; }
last_set() { ls -t "$SALA_SET_DIR" 2>/dev/null | grep -v '^current\|\.lock' | head -1; }
fresh_sets() { rm -f "$SALA_SET_DIR"/[0-9]*; }   # before a real recycle: the next set file is its own
is() { [ "$(set_val "$1" "$2")" = "$3" ]; }        # <set id> <key> <value>
held() { set_vals "$1" skip | grep "^$2: " | tail -1; }   # the newest bullet the set keeps for a pane
# exit-empty off once a session has started the server: a section ending with its last kill-session must not empty it, or the next
# new-session races the server going away (the same failure as tests/sets-self.sh). cleanup kills it.
mk() { local n="$1" u="$2"; shift 2; $T new-session -d -s "sala-test-$n" -c "$HOME" -e FAKE_SESSION_ID="$u" -e FAKE_NAME="$n" -e FAKE_LOG="$FAKE_LOG" "$@"; $T set -s exit-empty off; $T send-keys -t "sala-test-$n" 'claude' Enter; }
draft() {  # typed, never submitted: a transient skip (once the fake is up; until the text shows in the pane)
    fake_up "$1"; $T send-keys -t "sala-test-$1" -l 'half a thought'; waitfor "$T capture-pane -p -t sala-test-$1 | grep -q 'half a thought'" 20; }
undraft() { $T send-keys -t "sala-test-$1" Enter; }                         # submitted: the composer is empty again
workers() { local f n=0; for f in "$HOME"/.claude/salamander-retry*.pid; do [ -s "$f" ] && kill -0 "$(<"$f")" 2>/dev/null && n=$((n+1)); done; echo $n; }

echo "== one post per relaunch, only for what needs the owner: nothing while panes are out or when all come back, one when a pane is given up"
NOW=$(date +%s); : > "$POSTS"
Q1="$((NOW-901))-801"; set_create "$Q1" Recycle recycle 2 0 9.9.9 0 out=pa out=pb "skip=pa: busy for 3 min; sala relaunches it once it is free"
set_report "$Q1"; set_deferred "$Q1" "pa: busy for 9 min; sala relaunches it once it is free"
set_resolve "$Q1" ok pb "pb relaunched on 9.9.9"; set_resolve "$Q1" ok pa "pa relaunched on 9.9.9"
[ ! -s "$POSTS" ] && [ "$(set_val "$Q1" closed)" = 1 ] && ok "left behind, deferred, back, closed: nothing posted" || bad "posts of a clean relaunch: $(show)"
Q2="$((NOW-902))-802"; : > "$POSTS"; set_create "$Q2" Recycle recycle 4 3 9.9.9 0 out=pa "skip=pa: busy for 3 min; sala relaunches it once it is free" routine=1
set_report "$Q2"
[ ! -s "$POSTS" ] && [ "$(set_val "$Q2" closed)" = 1 ] && ok "a routine relaunch closed one pane short: nothing posted" || bad "posts of a close one short: $(show)"
Q3="$((NOW-903))-803"; : > "$POSTS"; set_create "$Q3" Recycle recycle 3 1 9.9.9 0 out=pa gave="pg: its pane is gone" "skip=pg: its pane is gone"
set_report "$Q3"
[ ! -s "$POSTS" ] && ok "a given-up pane beside one still out: no post yet" || bad "early post: $(show)"
set_resolve "$Q3" ok pa "pa relaunched on 9.9.9"
[ "$(grep -c '^%%$' "$POSTS")" = 1 ] && grep -q 'closed at 2/3' "$POSTS" && grep -q 'pg: its pane is gone' "$POSTS" && ok "the set closes: ONE post, naming the given-up pane" || bad "posts: $(show)"
Q4="$((NOW-904))-804"; : > "$POSTS"; set_create "$Q4" Recycle recycle 2 1 9.9.9 1 out=pa later=pa
set_resolve "$Q4" gave pa "pa: held for 4 h"
[ ! -s "$POSTS" ] && ok "a pane given up at the later list's limit (its own post told it): no second post" || bad "second post: $(show)"
Q5="$((NOW-905))-805"; : > "$POSTS"; mkdir -p "$SALA_STATE_DIR/ops"; : > "$SALA_STATE_DIR/ops/1-1.op"
set_create "$Q5" Recycle recycle 2 1 9.9.9 1 out=pa op=1-1
set_resolve "$Q5" gave pa "pa: its pane is gone"
[ ! -s "$POSTS" ] && ok "a set of an operation still running: the operation's post says it, not the set" || bad "double post: $(show)"
Q6="$((NOW-906))-806"; SALA_OP_ID=1-1 set_create "$Q6" Recycle recycle 1 0 9.9.9 1 out=pa
[ "$(set_val "$Q6" op)" = 1-1 ] && ok "a set made under an operation names it" || bad "set: $(<"$SALA_SET_DIR/$Q6")"
rm -f "$SALA_STATE_DIR/ops/1-1.op"; rm -f "$(_set_scope_file recycle)" "$SALA_SET_DIR/$Q6"; : > "$POSTS"; : > "$PR"

echo "== the set state: one file per set, every write under one lock"
S1="$(date +%s)-111"; set_create "$S1" Recycle recycle 12 2 9.9.9 1 $(for i in $(seq 1 10); do echo "out=p$i"; done)
for i in $(seq 1 10); do set_resolve "$S1" ok "p$i" "p$i relaunched on 9.9.9" & done; wait
[ "$(set_val "$S1" done)" = 12 ] && [ "$(set_count "$S1" out)" = 0 ] && ok "10 parallel closures: done 12/12, nothing outstanding (no write lost)" || bad "parallel closures: done=$(set_val "$S1" done) out=$(set_count "$S1" out)"
is "$S1" closed 1 && [ ! -s "$POSTS" ] && ok "the set closed with every pane back: nothing posted" || bad "closed=$(set_val "$S1" closed): $(show)"
set_resolve "$S1" ok p3 "p3 again"; is "$S1" done 12 && [ ! -s "$POSTS" ] && ok "a pane already settled is ignored" || bad "p3 counted twice: done=$(set_val "$S1" done)"
sleep 1; [ "$(reports)" = 0 ] && ok "a set the driver has not reported through (no hook=1) fires no post-recycle command" || bad "post-recycle calls: $(<"$PR")"
set_point recycle "$S1"; set_superseded "$S1" && bad "superseded by itself" || ok "the current set is not superseded"
set_point recycle "$(( ${S1%%-*} + 5 ))-222"; set_superseded "$S1" && ok "a newer current set supersedes it" || bad "newer set did not supersede"
set_point recycle "$(( ${S1%%-*} - 5 ))-333"; set_superseded "$S1" && bad "an older pointer superseded it" || ok "an older pointer does not"
rm -f "$(_set_scope_file recycle)"   # the sets below carry back-dated ids: a pointer left here would read as a newer flag, and a superseded flag posts no 🔄
: > "$POSTS"

echo "== the closing post: panes left for one reason are one line with a count; 5 or fewer keep their names"
posts_plain() { grep -v '^%%$' "$POSTS" 2>/dev/null; }   # the posts as sent, without the record separator
FB="$(date +%s)"
REST() { echo "relaunched only $1 min ago (on 2.1.317) — resting until 10:$2 UTC; sala relaunches it then (SALA_RECYCLE_REST 30 min)"; }
GAP=0
closing_post() {   # <count of rest rows> [extra skip= rows…] → the closing post of a fresh set that keeps them
    local n="$1" i; shift; GAP=$((GAP+1)); local id="$((FB-200-GAP))-6$GAP" kv=()
    for i in $(seq 1 "$n"); do kv+=("skip=r$i: $(REST $(( (i * 7) % 13 + 4 )) $(( 10 + i % 40 )))"); done
    for i in "$@"; do kv+=("$i"); done
    set_create "$id" Recycle recycle $(( n + $# )) 0 2.1.317 0 "${kv[@]}"
    : > "$POSTS"; set_report "$id"; LASTID=$id
}
closing_post 21
want="⚠️ *Recycle $(set_label "${LASTID%%-*}") closed at 0/21*
    • all 21 sessions were relaunched 4-16 min ago on 2.1.317: each rests 30 min, then sala relaunches it
    • open them on claude.ai and check them
Details: ~/.claude/salamander-revive.log"
[ "$(posts_plain)" = "$want" ] && ok "21 panes resting for the same reason: the headline, one line with the count and the minutes' range" || bad "21 rest post: $(show)"
closing_post 5
[ "$(posts_plain | grep -c '^    • r[1-5]: relaunched only [0-9]* min ago (on 2.1.317) — resting until 10:[0-9]* UTC; sala relaunches it then (SALA_RECYCLE_REST 30 min)$')" = 5 ] && ! posts_plain | grep -q 'sessions' \
    && ok "5 panes with one reason: one bullet each, the session named" || bad "5 rest post: $(show)"
extra=(); for i in 1 2 3 4 5 6 7 8; do extra+=("skip=b$i: busy for $((i*3)) min; sala relaunches it once it is free"); done
extra+=("skip=d1: a terminal prompt is showing" "skip=d2: a terminal prompt is showing")
closing_post 7 "${extra[@]}"
want="⚠️ *Recycle $(set_label "${LASTID%%-*}") closed at 0/17*
    • 7 sessions were relaunched 5-14 min ago on 2.1.317: each rests 30 min, then sala relaunches it
    • 8 sessions are busy; sala relaunches each once it is free
    • d1: a terminal prompt is showing
    • d2: a terminal prompt is showing
    • open them on claude.ai and check them
Details: ~/.claude/salamander-revive.log"
[ "$(posts_plain | sed 's|closed at 0/[0-9]*\*|closed at 0/17*|')" = "$want" ] && ok "two reasons of 7 and 8 and a pair: a line with its count each, the pair by name" || bad "mixed post: $(show)"
: > "$POSTS"

echo "== a recycle: two panes left behind, both back in one retry pass, the set closed, nothing posted"
mk a "$(uuid 1)"; mk d1 "$(uuid 2)"; mk d2 "$(uuid 3)"; draft d1; draft d2; fake_up a
[ "$(grep -c '^start' "$FAKE_LOG")" = 3 ] || { echo "the fake panes did not start: $(<"$FAKE_LOG")"; exit 1; }
export SALA_RETRY_EVERY=4 SALA_RETRY_WINDOW=120
fresh_sets; S0=$(date +%s); out=$("$SALA" recycle --force 2>&1); echo "$out" | grep -q 'recycle started' || bad "recycle did not start: $out"
waitfor 'is "$(last_set)" reported 1' 120 && ok "the driver reported its two panes left" || bad "no report: $(tail -30 "$RLOG")"
SR=$(last_set)
sleep 2; [ "$(reports)" = 0 ] && ok "the driver's end fires no post-recycle call while the flag still waits for its two panes" || bad "driver's call: '$(report 1)' (from $S0)"
undraft d1; undraft d2   # before the worker's first look (4 s): both come back in the same pass
waitfor 'is "$SR" closed 1' 120 && ok "the retry pass closed the set" || bad "no closure: $(tail -20 "$RLOG")"
wait_lock; waitfor '[ "$(workers)" = 0 ]' 20 || bad "the retry worker did not finish"
[ ! -s "$POSTS" ] && ok "every pane back: nothing posted" || bad "posts: $(show)"
waitfor '[ "$(reports)" -ge 1 ]' 40; sleep 1; n=$(reports)
[ "$n" = 1 ] && [ "$(started 1)" -ge "$S0" ] 2>/dev/null && [ "$(flagat 1)" = "$(started 1)" ] && [ -z "$(skipped 1)" ] \
    && ok "one call for the cleared flag: the flag's time as started and flag_at, both back, nothing skipped" \
    || bad "calls: $(paste -sd';' "$PR") (n=$n, from $S0)"
[ -z "$(ls "$HOME"/.claude/salamander-retry.*.pid 2>/dev/null)" ] && ! grep -q "unbound variable" "$RLOG" \
    && ok "the finished worker took its pid file with it (its EXIT trap)" || bad "left: $(ls "$HOME"/.claude/salamander-retry.*.pid 2>/dev/null) $(grep "unbound variable" "$RLOG")"
$T kill-session -t sala-test-a; $T kill-session -t sala-test-d1; $T kill-session -t sala-test-d2; : > "$POSTS"; : > "$PR"


echo "== a give-up: one pane back, one gone → \"closed at 1/2\", once"
fresh_sets; : > "$POSTS"
mk g1 "$(uuid 4)"; mk g2 "$(uuid 5)"; draft g1; draft g2
export SALA_RETRY_EVERY=3 SALA_RETRY_WINDOW=120
out=$("$SALA" recycle --force 2>&1); echo "$out" | grep -q 'recycle started' || bad "recycle did not start: $out"
waitfor 'is "$(last_set)" reported 1' 120 || bad "no report: $(tail -20 "$RLOG")"
SG=$(last_set); [ ! -s "$POSTS" ] && ok "two panes left, both retried: nothing posted" || bad "early post: $(show)"
sleep 2; [ "$(reports)" = 0 ] && ok "no call while the flag waits for g1 and g2" || bad "early call: '$(report 1)'"
undraft g2; waitfor 'is "$SG" done 1' 120 || bad "g2 did not come back: $(tail -20 "$RLOG")"
$T kill-session -t sala-test-g1   # a pane that is gone is a real give-up (the window's end is a deferral now)
waitfor '[ -n "$(post "closed at")" ]' 60 && ok "the vanished pane was given up with a give-up post" || bad "no give-up post: $(show; tail -20 "$RLOG")"
waitfor '[ "$(workers)" = 0 ]' 20; [ "$(nposts 'closed at')" = 1 ] && ok "\"closed at\" posted exactly once" || bad "\"closed at\" posted $(nposts 'closed at') times"
[ "$(grep -c '^%%$' "$POSTS")" = 1 ] && ok "it is the one post of the relaunch" || bad "posts: $(show)"
show; wait_lock; waitfor '[ "$(workers)" = 0 ]' 20 || bad "the retry worker did not finish"
sleep 1; [ "$(reports)" = 1 ] && [ "$(skipped 1)" = sala-test-g1 ] && [ "$(flagat 1)" = "$(started 1)" ] \
    && ok "the flag cleared PARTLY: one call, g1 named as skipped, g2 back" || bad "calls: $(paste -sd';' "$PR")"
$T kill-session -t sala-test-g2; : > "$POSTS"; : > "$PR"

echo "== two workers on one set (the self-worker's next to the driver's): both run, the count covers both"
mk w1 "$(uuid 6)"; mk w2 "$(uuid 7)"; mk w3 "$(uuid 8)"; draft w1; draft w2; draft w3
export SALA_RETRY_EVERY=2 SALA_RETRY_WINDOW=120
S2="$(date +%s)-444"; set_create "$S2" Recycle recycle 3 1 9.9.9 1 out=sala-test-w1 out=sala-test-w2 hook=1; set_point recycle "$S2"   # hook=1: the driver's call is out
for n in w1 w2; do SALA_SET="$S2" setsid "$SALA" revive --retry-worker --force -- "$(tmux display -p -t "sala-test-$n" '#{pane_id}')|sala-test-$n|sala-test-$n:0|$(cpid "$n")" </dev/null >>"$RLOG" 2>&1 & done
waitfor 'grep -q "sala-test-w1:0: still skipped (retry 2)" "$RLOG" && grep -q "sala-test-w2:0: still skipped (retry 2)" "$RLOG"' 60
[ "$(workers)" = 2 ] && ok "after 2 ticks each both workers still run, each with its own pid file" || bad "$(workers) worker(s) alive (the second stopped the first?)"
[ "$(reports)" = 0 ] && ok "no post-recycle call while both are still skipped" || bad "calls while skipped: $(<"$PR")"
# THE CAPS (a run under the suites' load, Wed Oct 14th 2026: "no 2/3 post" after 15 s): a worker's pass once the draft is gone
# is its next tick (SALA_RETRY_EVERY, 2 s here), then `revive --only` — the mod asked, /exit by the keys, the exit waited for,
# the resume typed and its registry row waited for, a dozen process starts (a python3 per registry read, pgrep, tmux) — then
# the set's post: 5 to 8 s on an idle box, past 15 s with 23 suites side by side. Positive waits: a cap of 60 s asserts
# nothing less (the post either comes or it does not), the same for the 3/3 post below.
undraft w1; waitfor 'is "$S2" done 2' 120 && ok "w1 back: 2/3" || bad "w1 not counted: $(<"$SALA_SET_DIR/$S2")"
sleep 1; [ "$(reports)" = 0 ] && ok "w1 back, w2 still out: the flag is open, so no call yet" || bad "early call: '$(report 1)'"
undraft w2; waitfor 'is "$S2" done 3 && is "$S2" closed 1' 120 && ok "w2 back, from the other worker: 3/3, closed" || bad "not closed: $(<"$SALA_SET_DIR/$S2")"
waitfor '[ "$(reports)" -ge 1 ]' 40 && [ "$(started 1)" = "${S2%%-*}" ] && [ -z "$(skipped 1)" ] && [ "$(reports)" = 1 ] \
    && ok "w2 back, the flag clears: ONE call, the set's own start, nothing skipped" || bad "calls: $(paste -sd';' "$PR")"
[ ! -s "$POSTS" ] && ok "both back: nothing posted" || bad "posts: $(show)"
show; waitfor '[ "$(workers)" = 0 ]' 20 && ok "both workers finished" || bad "a worker is still running"
: > "$PR"
echo "== takeover: a newer recycle set stops a worker of the older one"
S3="$(date +%s)-555"; set_create "$S3" Recycle recycle 1 0 9.9.9 1 out=sala-test-w3 hook=1; set_point recycle "$S3"
SALA_SET="$S3" setsid "$SALA" revive --retry-worker --force -- "$(tmux display -p -t sala-test-w3 '#{pane_id}')|sala-test-w3|sala-test-w3:0|$(cpid w3)" </dev/null >>"$RLOG" 2>&1 &
waitfor '[ "$(workers)" = 1 ]' 10; set_point recycle "$(( ${S3%%-*} + 1 ))-666"
waitfor '[ "$(workers)" = 0 ]' 20 && grep -q "retry: a newer recycle took over ($(( ${S3%%-*} + 1 ))-666) — stopping" "$RLOG" && ok "the worker stopped: \"a newer recycle took over\"" || bad "worker did not stop on takeover: $(workers) alive"
sleep 1; [ "$(reports)" = 0 ] && ok "a stopped worker reports nothing (w3 was never relaunched)" || bad "calls after the takeover: $(<"$PR")"
$T kill-session -t sala-test-w1; $T kill-session -t sala-test-w2; $T kill-session -t sala-test-w3; : > "$POSTS"; : > "$PR"

echo "== a deferred pane keeps its set open until watch relaunches it"
mk m "$(uuid 9)"; mk x "$(uuid 10)"; fake_up m x
S4="$(date +%s)-777"; set_create "$S4" Recycle recycle 2 1 9.9.9 1 out=sala-test-x hook=1
printf '%s\t%s\t%s\t%s\t%s\t%s\n' sala-test-x "$(date +%s)" "background work is running" "$(cpid x)" 1 "$S4" > "$SALA_DEFERRED"
# no wait for the registry's 10 s idle settle: the fake claude stamps its row 60 s old
set_resolve "$S4" ok sala-test-other "not in the set"   # someone else's pane: ignored
[ "$(set_count "$S4" out)" = 1 ] && [ ! -s "$POSTS" ] && ok "before watch: x outstanding, the set open, nothing posted" || bad "before watch: out=$(set_count "$S4" out) posts: $(show)"
sleep 1; [ "$(reports)" = 0 ] && ok "an ignored settle (someone else's pane) makes no post-recycle call" || bad "calls: $(<"$PR")"
"$SALA" watch >/dev/null 2>&1
grep -q 'deferred: sala-test-x relaunched' "$HOME/.claude/salamander-watch.log" && ok "watch relaunched x" || bad "watch did not relaunch x: $(grep deferred "$HOME/.claude/salamander-watch.log")"
is "$S4" done 2 && is "$S4" closed 1 && [ ! -s "$POSTS" ] && ok "x closed the set: 2/2, closed, nothing posted" || bad "deferred: $(cat "$SALA_SET_DIR/$S4"; show)"
[ ! -s "$SALA_DEFERRED" ] && ok "x left the deferred list" || bad "deferred list: $(<"$SALA_DEFERRED")"
waitfor '[ "$(reports)" -ge 1 ]' 40 && [ "$(started 1)" = "${S4%%-*}" ] && [ -z "$(skipped 1)" ] && [ "$(reports)" = 1 ] \
    && ok "watch's deferred relaunch reports x back: the set's own start, nothing skipped, one call" || bad "calls: $(paste -sd';' "$PR")"
$T kill-session -t sala-test-m; $T kill-session -t sala-test-x; : > "$POSTS"; : > "$PR"   # the sections below sweep with a recycle: only their own panes
# A pane that said `sala ready` many times in a recycle was still given up at
# the window's end, because two background Bash loops kept its registry state at 'shell', which the worker read as transient.
echo "== a pane that said ready but is held by background shells only: on the deferred list at once, never relaunched"
mk sh1 "$(uuid 11)"; mk mm "$(uuid 12)"; fake_up sh1 mm
SC=$(cpid sh1); sed -i 's/"status":"[a-z]*"/"status":"shell"/' "$HOME/.claude/sessions/$SC.json"   # the turn is over, a background shell runs
mkdir -p "$SALA_READY_DIR"; date +%s > "$SALA_READY_DIR/$(uuid 11)"                                   # what `sala ready` writes
: > "$POSTS"; : > "$PR"; rm -f "$SALA_DEFERRED"
export SALA_RETRY_EVERY=2 SALA_RETRY_WINDOW=120
S5="$(date +%s)-888"; set_create "$S5" Recycle recycle 2 1 9.9.9 1 out=sala-test-sh1 hook=1; set_point recycle "$S5"
SALA_SET="$S5" setsid "$SALA" revive --retry-worker --force -- "$(tmux display -p -t sala-test-sh1 '#{pane_id}')|sala-test-sh1|sala-test-sh1:0|$SC" </dev/null >>"$RLOG" 2>&1 &
waitfor 'grep -q "^sala-test-sh1	" "$SALA_DEFERRED" 2>/dev/null' 60 && ok "the pane is on the deferred list" || bad "not deferred: $(cat "$SALA_DEFERRED" 2>/dev/null; tail -8 "$RLOG")"
grep -q "sala-test-sh1:0: still skipped" "$RLOG" && bad "it was counted as still skipped: $(grep 'sh1:0: still skipped' "$RLOG" | tail -2)" || ok "never counted as \"still skipped\""
waitfor '[ "$(workers)" = 0 ]' 40 && ok "the worker has nothing left to retry and ended (long before its window)" || bad "worker still running"
[ "$(set_count "$S5" out)" = 1 ] && [ "$(set_count "$S5" gave)" = 0 ] && [ "$(set_val "$S5" closed)" = 0 ] && ok "the set keeps it outstanding: nothing given up, not closed" || bad "set: $(<"$SALA_SET_DIR/$S5")"
waitfor 'held "$S5" sala-test-sh1 | grep -q .' 20; D=$(held "$S5" sala-test-sh1)
[[ $D =~ ^sala-test-sh1:\ busy\ for\ [0-9]+\ min\;\ sala\ relaunches\ it\ once\ it\ is\ free$ ]] \
    && ok "its bullet is the short form (no process to count under the stand-in: \"busy for <age>\"), not \"said ready, but its background shell(s)…\"" || bad "deferred bullet: $D"
[ ! -s "$POSTS" ] && ok "a deferred pane is retried by watch: nothing posted" || bad "posts: $(show)"
[ "$(cpid sh1)" = "$SC" ] && ok "the pane was not relaunched while its shells run (same claude pid)" || bad "pid $SC → $(cpid sh1)"
"$SALA" watch >/dev/null 2>&1
[ "$(cpid sh1)" = "$SC" ] && grep -q "^sala-test-sh1	" "$SALA_DEFERRED" && ok "watch leaves it alone while the registry still says 'shell'" || bad "watch moved it: pid $(cpid sh1); $(<"$SALA_DEFERRED")"
sed -i 's/"status":"[a-z]*"/"status":"idle"/' "$HOME/.claude/sessions/$SC.json"                        # the shells are done
"$SALA" watch >/dev/null 2>&1
grep -q 'deferred: sala-test-sh1 relaunched' "$HOME/.claude/salamander-watch.log" && [ "$(set_val "$S5" closed)" = 1 ] && [ "$(set_val "$S5" done)" = 2 ] \
    && ok "shells done: watch relaunched it and closed the set 2/2" || bad "after the shells: $(cat "$SALA_SET_DIR/$S5"; grep deferred "$HOME/.claude/salamander-watch.log")"
$T kill-session -t sala-test-sh1; $T kill-session -t sala-test-mm; : > "$POSTS"; : > "$PR"; rm -f "$SALA_DEFERRED"

echo "== the window's end defers a pane that is still pending, it does not give it up"
mk we "$(uuid 13)"; draft we
export SALA_RETRY_EVERY=2 SALA_RETRY_WINDOW=8
fresh_sets; : > "$POSTS"; out=$("$SALA" recycle --force 2>&1); echo "$out" | grep -q 'recycle started' || bad "recycle did not start: $out"
waitfor 'is "$(last_set)" reported 1' 120 && ok "the driver reported the pane left" || bad "no report: $(tail -20 "$RLOG")"
waitfor 'grep -q "^sala-test-we	" "$SALA_DEFERRED" 2>/dev/null' 120 && ok "the window ended with the pane on the deferred list" || bad "not deferred: $(cat "$SALA_DEFERRED" 2>/dev/null; tail -12 "$RLOG")"
waitfor '[ "$(workers)" = 0 ]' 40 || bad "the retry worker did not finish"; wait_lock
SE=$(last_set)
[ "$(set_count "$SE" gave)" = 0 ] && [ "$(set_count "$SE" out)" = 1 ] && [ "$(set_val "$SE" closed)" = 0 ] && ok "nothing given up: the pane stays outstanding in its set, which stays open" || bad "set: $(<"$SALA_SET_DIR/$SE")"
[ ! -s "$POSTS" ] && ok "a deferred pane: nothing posted" || bad "posted: $(show)"
held "$SE" sala-test-we | grep -q 'half a thought\|draft\|unsubmitted' && ok "the set keeps its reason (the unsubmitted draft)" || bad "no reason kept: $(<"$SALA_SET_DIR/$SE")"
grep -q 'sala-test-we:0: still skipped after' "$RLOG" && bad "the old give-up line is back" || ok "no give-up line in the log"
WP=$(cpid we); mk mm "$(uuid 14)"; fake_up mm
"$SALA" watch >/dev/null 2>&1
[ "$(cpid we)" = "$WP" ] && grep -q "^sala-test-we	" "$SALA_DEFERRED" && ok "watch does not relaunch it while the draft stands" || bad "watch: pid $WP → $(cpid we); $(<"$SALA_DEFERRED")"
undraft we; "$SALA" watch >/dev/null 2>&1
grep -q 'deferred: sala-test-we relaunched' "$HOME/.claude/salamander-watch.log" && [ "$(set_val "$SE" closed)" = 1 ] && [ "$(set_val "$SE" done)" = 1 ] \
    && ok "the draft sent: watch relaunched it and the set closed 1/1" || bad "after the draft: $(cat "$SALA_SET_DIR/$SE"; grep deferred "$HOME/.claude/salamander-watch.log")"

# Decision: a held pane is named with ONE short reason, the same words when the recycle leaves it and when its window ends, and
# never a pid, an uptime, a task id or a command (those stay in the log). A closing post, if one comes, uses these words.
echo "== two busy panes: the same short bullet when left and when deferred, no pid or command, nothing posted"
$T kill-session -t sala-test-we; $T kill-session -t sala-test-mm; rm -f "$SALA_DEFERRED"; : > "$POSTS"; : > "$PR"
mk b1 "$(uuid 21)"; mk b2 "$(uuid 22)"; fake_up b1 b2
B1=$(cpid b1); B2=$(cpid b2)
sed -i 's/"status":"[a-z]*"/"status":"busy"/' "$HOME/.claude/sessions/$B1.json" "$HOME/.claude/sessions/$B2.json"   # a turn is running in both
export SALA_RETRY_EVERY=2 SALA_RETRY_WINDOW=8
fresh_sets; out=$("$SALA" recycle --force 2>&1); echo "$out" | grep -q 'recycle started' || bad "recycle did not start: $out"
norm() { printf '%s' "${1//[0-9]/N}"; }   # the age is the only thing that moves between the two
WANT='^sala-test-b[12]: busy for [0-9]+ min; sala relaunches it once it is free$'
waitfor 'is "$(last_set)" reported 1' 120 || bad "no report: $(tail -12 "$RLOG")"
SB=$(last_set); F1=$(held "$SB" sala-test-b1); F2=$(held "$SB" sala-test-b2)
[[ $F1 =~ $WANT ]] && [[ $F2 =~ $WANT ]] && ok "left: \"<session>: busy for <age>; sala relaunches it once it is free\", one per pane" || bad "bullets: '$F1' '$F2'"
waitfor '[ "$(grep -c "^sala-test-b[12]	" "$SALA_DEFERRED" 2>/dev/null)" = 2 ]' 120 && ok "the window ended: both on the deferred list" || bad "not deferred: $(tail -12 "$RLOG")"
waitfor '[ "$(workers)" = 0 ]' 40 || bad "the retry worker did not finish"; wait_lock
D1=$(held "$SB" sala-test-b1); D2=$(held "$SB" sala-test-b2)
[ "$(norm "$D1")" = "$(norm "$F1")" ] && [ "$(norm "$D2")" = "$(norm "$F2")" ] && ok "deferred: the same words, no \"still not relaunchable after\" or \"deferred, not given up\"" || bad "deferred bullets: '$D1' '$D2' vs '$F1' '$F2'"
sed -i 's/"status":"[a-z]*"/"status":"idle"/' "$HOME/.claude/sessions/$B1.json"     # b1's turn ended
mk mm2 "$(uuid 23)"; fake_up mm2
"$SALA" watch >/dev/null 2>&1
waitfor 'is "$SB" done 1' 120 && ok "b1 relaunched by watch: 1/2" || bad "no relaunch: $(grep deferred "$HOME/.claude/salamander-watch.log")"
[ ! -s "$POSTS" ] && ok "left, deferred and one back: nothing posted" || bad "posts: $(show)"
case "$F1 $F2 $D1 $D2" in *[Pp]id*|*"up "[0-9]*|*"task id"*|*"registry"*|*"sleep"*|*"running under"*|*"turn or a dialog"*|*"child pids"*) bad "a bullet carries a pid, uptime, task id, command or the registry wording";; *) ok "no bullet carries a pid, an uptime, a task id, a command or the registry wording";; esac
grep -q "sala-test-b2:0: still skipped (retry" "$RLOG" && grep -q "registry says 'busy'" "$RLOG" && ok "the log keeps the long reason (registry says 'busy' …)" || bad "log lost the reason: $(grep b2 "$RLOG" | tail -3)"
$T kill-session -t sala-test-b1; $T kill-session -t sala-test-b2; $T kill-session -t sala-test-mm2

show
[ "$fail" = 0 ] && echo "PASS" || { echo "FAIL"; exit 1; }
