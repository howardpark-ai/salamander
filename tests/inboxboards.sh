#!/usr/bin/env bash
# The waiting-line check and the inbox hold ask EVERY board this machine keeps, not only its own (lib/inboxhold.py `waiting`, `hold`, `release`; docs/subcommands.md "Inbox
# holds across machines"). The client is a fake (tests/fake-inbox-client.py) that answers per board: a call with no `--board` is the machine's own board, `--board NAME` another.
# $SALA_INBOX_BOARDS (a comma list) names the other boards in place of the stackshot client's own board list. Checked:
#   (a) a line waiting on the second board only: waiting, with its kind;
#   (b) nothing on any board: not waiting;
#   (c) the own board errors, the second has a line: waiting (an error on one board hides no line on another); another board that errors while the own one says nothing: NO ANSWER (never "nothing waits");
#   (d) every board errors: the answer of an error as before (exit 2, the own board's reason, never "nothing waits"); the own board errors and the others say nothing: still no answer;
#   (e) hold goes to every board (and release lifts it on every board); a board whose hold fails is no hold (exit 2);
#   the same through the shell: wake_candidates wakes a sleeper for a line only on the second board, a board registered later is asked too, a board that cannot be asked wakes nobody;
#   files mode (the box that runs the server): inbox_line_waiting reads the own folder and asks the other boards through the client; inbox_hold / inbox_release reach them too;
#   no other board (the default of a machine with one board): the same calls as before, no `--board` anywhere; every board is asked in the same time as one (the calls run at once).
# SAFETY: no kill, no tmux, no process is started but the fake client and the helper; HOME and every file are in one mktemp -d, held with flock and removed on exit.
# Usage: bash tests/inboxboards.sh   (exit 0 = pass; a few seconds)
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
T=$(mktemp -d "${TMPDIR:-/tmp}/sala-inboxboards.XXXXXX") || exit 1
trap 'rm -rf "$T"' EXIT
exec 7< "$T"; flock -n 7 2>/dev/null
export HOME="$T/home"; mkdir -p "$HOME/.claude"
unset XDG_STATE_HOME XDG_CONFIG_HOME TMUX TMUX_PANE STACKSHOT_URL STACKSHOT_CONFIG ANCHOR_PUSH_MODE SALA_STACKSHOT_DIR SALA_STACKSHOT_INBOX FAKE_INBOX_FAIL FAKE_INBOX_HOW FAKE_INBOX_FAIL_ON
export SALA_CONFIG=/dev/null SALA_ROOT="$ROOT" SALA_INBOX_HOLD_DIR="$T/hold" FAKE_INBOX_DIR="$T/fake" SALA_INBOX_TIMEOUT=2 SALA_INBOX_BREAKER=0
FC="$ROOT/tests/fake-inbox-client.py"; export SALA_STACKSHOT_CLIENT="$FC"
. "$ROOT/lib/common.sh"; . "$ROOT/lib/wrapup.sh"
LEDGER="$SALA_INBOX_LEDGER"
st_set() { :; }; wlog() { :; }   # the watch's state and log writers, which wake_candidates reaches only to note an unknown
case "$LEDGER" in "$T"/*) ;; *) bad "the ledger is outside the sandbox: $LEDGER"; exit 1 ;; esac
CALLS="$FAKE_INBOX_DIR/calls.log"
NAME=session-a UUID=33333333-0000-4000-8000-000000000003
helper() { SALA_INBOX_CLIENT=$FC python3 -I -S "$ROOT/lib/inboxhold.py" "$@"; }
reset() { rm -rf "$FAKE_INBOX_DIR" "$SALA_INBOX_HOLD_DIR"; : > "$LEDGER" 2>/dev/null || { mkdir -p "$(dirname "$LEDGER")"; : > "$LEDGER"; }; _INBOX_DOWN=0; mkdir -p "$FAKE_INBOX_DIR/inbox/msg" "$FAKE_INBOX_DIR/inbox/hub" "$FAKE_INBOX_DIR/boards/second/inbox/msg" "$FAKE_INBOX_DIR/boards/second/inbox/hub" "$FAKE_INBOX_DIR/boards/third/inbox/msg" "$FAKE_INBOX_DIR/boards/third/inbox/hub"; export SALA_INBOX_BOARDS=second,third; unset FAKE_INBOX_FAIL FAKE_INBOX_HOW FAKE_INBOX_FAIL_ON; }
line() { printf '{"to": "%s", "text": "a notice"}\n' "$NAME" > "$FAKE_INBOX_DIR/${1:+boards/$1/}inbox/${2:-msg}/n1.json"; }   # <board|''> [hub|msg] → one waiting line
held() { python3 -c 'import json, sys
try: d = json.load(open(sys.argv[1]))
except Exception: d = {}
print(sum(1 for s in d.values() for r in s if r["key"] == sys.argv[2]))' "$FAKE_INBOX_DIR/${1:+boards/$1/}holds.json" "$2"; }   # <board|''> <key> → how many sources hold it there
run() { out=$("$@" 2>"$T/err"); rc=$?; }   # → out, rc, and stderr in $T/err

echo "== (a) a line on the second board only"
reset; line second hub
run helper waiting "$NAME" "$UUID"
[ "$rc" = 0 ] && [ "$out" = hub ] && ok "waiting on the second board only: waiting, kind hub" || bad "a: rc=$rc out=$out"
reset; line third msg
run helper waiting "$NAME" "$UUID"
[ "$rc" = 0 ] && [ "$out" = msg ] && ok "waiting on the third board only: waiting, kind msg" || bad "a3: rc=$rc out=$out"
reset; line '' msg
run helper waiting "$NAME" "$UUID"
[ "$rc" = 0 ] && [ "$out" = msg ] && ok "waiting on the own board only: waiting (as before)" || bad "a0: rc=$rc out=$out"
reset; line second msg
run helper waiting "$NAME" "$UUID"
grep -q -- "--board second" "$CALLS" && grep -q -- "--board third" "$CALLS" && [ "$(grep -vc -- '--board' "$CALLS")" = 1 ] && ok "one call on the own board (no flag) and one per other board with --board" || bad "a calls: $(cat "$CALLS")"

echo "== (b) nothing on any board"
reset
run helper waiting "$NAME" "$UUID"
[ "$rc" = 1 ] && [ -z "$out" ] && ok "nothing on any board: nothing waits (exit 1)" || bad "b: rc=$rc out=$out"
reset; printf '{"to": "%s-extra"}\n' "$NAME" > "$FAKE_INBOX_DIR/boards/second/inbox/msg/x.json"
run helper waiting "$NAME" "$UUID"
[ "$rc" = 1 ] && ok "a line for a longer name on another board is no line" || bad "b2: rc=$rc out=$out"

echo "== (c) a board errors, another has a line"
reset; line second hub; export FAKE_INBOX_FAIL=waiting FAKE_INBOX_HOW=e500 FAKE_INBOX_FAIL_ON=main
run helper waiting "$NAME" "$UUID"
[ "$rc" = 0 ] && [ "$out" = hub ] && ok "the own board errors, the second has a line: waiting" || bad "c: rc=$rc out=$out err=$(cat "$T/err")"
reset; line third msg; export FAKE_INBOX_FAIL=waiting FAKE_INBOX_HOW=hang FAKE_INBOX_FAIL_ON=second
run helper waiting "$NAME" "$UUID"
[ "$rc" = 0 ] && [ "$out" = msg ] && grep -q "board second" "$T/err" && ok "a board that hangs (cut at the timeout) is said on stderr and the third's line is seen" || bad "c2: rc=$rc out=$out err=$(cat "$T/err")"
reset; export FAKE_INBOX_FAIL=waiting FAKE_INBOX_HOW=e500 FAKE_INBOX_FAIL_ON=second,third
run helper waiting "$NAME" "$UUID"
[ "$rc" = 2 ] && [ "$(grep -c '^inboxhold: board' "$T/err")" = 2 ] && ok "other boards erroring while the own one says nothing: no answer (never nothing waits), one line per failed board" || bad "c3: rc=$rc out=$out err=$(cat "$T/err")"
reset; line third msg; export FAKE_INBOX_FAIL=waiting FAKE_INBOX_HOW=e500 FAKE_INBOX_FAIL_ON=second
run helper waiting "$NAME" "$UUID"
[ "$rc" = 0 ] && [ "$out" = msg ] && ok "a board that errors and another with a line: the line wins" || bad "c4: rc=$rc out=$out"

echo "== (d) every board errors"
reset; export FAKE_INBOX_FAIL=waiting FAKE_INBOX_HOW=e500
run helper waiting "$NAME" "$UUID"
[ "$rc" = 2 ] && [ -n "$out" ] && ok "every board errors: no answer (exit 2) with the reason, as with one board" || bad "d: rc=$rc out=$out"
reset; export FAKE_INBOX_FAIL=waiting FAKE_INBOX_HOW=e404
run helper waiting "$NAME" "$UUID"
[ "$rc" = 3 ] && ok "every board without the call: unknown verb (exit 3), as with one board" || bad "d404: rc=$rc out=$out"
reset; export FAKE_INBOX_FAIL=waiting FAKE_INBOX_HOW=e500 FAKE_INBOX_FAIL_ON=main
run helper waiting "$NAME" "$UUID"
[ "$rc" = 2 ] && ok "the own board errors and the others say nothing: still no answer, never nothing waits" || bad "d3: rc=$rc out=$out"

echo "== (e) hold and release use every board"
reset
run helper hold 10 "$NAME" "$UUID"
[ "$rc" = 0 ] && [ "$(held '' "$NAME")" = 2 ] && [ "$(held second "$NAME")" = 2 ] && [ "$(held third "$UUID")" = 2 ] && ok "hold: both keys held in both sources on the own, second and third boards" || bad "e: rc=$rc out=$out"
run helper release "$NAME" "$UUID"
[ "$rc" = 0 ] && [ "$(held '' "$NAME")" = 0 ] && [ "$(held second "$NAME")" = 0 ] && [ "$(held third "$UUID")" = 0 ] && ok "release lifts it on every board" || bad "e rel: rc=$rc out=$out"
reset; export FAKE_INBOX_FAIL=hold FAKE_INBOX_HOW=e500 FAKE_INBOX_FAIL_ON=second
run helper hold 10 "$NAME"
[ "$rc" = 2 ] && [ "$(held '' "$NAME")" = 2 ] && [ "$(held third "$NAME")" = 2 ] && [ "$(held second "$NAME")" = 0 ] && grep -q "board second" "$T/err" && ok "a board whose hold fails is no hold (exit 2, said); the others are held" || bad "e2: rc=$rc out=$out err=$(cat "$T/err")"
reset; export FAKE_INBOX_FAIL=hold FAKE_INBOX_HOW=e500 FAKE_INBOX_FAIL_ON=main
run helper hold 10 "$NAME"
[ "$rc" = 2 ] && [ -n "$out" ] && ok "the own board's hold fails: the hold is not made (exit 2), as before" || bad "e3: rc=$rc out=$out"

echo "== one board only: as before"
reset; export SALA_INBOX_BOARDS=none; line second hub
run helper waiting "$NAME" "$UUID"
[ "$rc" = 1 ] && ! grep -q -- '--board' "$CALLS" && ok "no other board: one call, no --board, a line elsewhere is not asked for" || bad "one: rc=$rc calls=$(cat "$CALLS")"

echo "== the boards are asked at once"
reset; export FAKE_INBOX_FAIL=waiting FAKE_INBOX_HOW=hang SALA_INBOX_TIMEOUT=2
s=$(date +%s); run helper waiting "$NAME" "$UUID"; e=$(date +%s)
[ "$rc" = 2 ] && [ $((e - s)) -le 4 ] && ok "three boards that all hang end in one timeout, not three" || bad "par: rc=$rc took $((e - s))s"

U=$UUID
echo "== the sleeper's wake and the holds, through the shell (lib/wrapup.sh, lib/common.sh)"
export SALA_SLEEP_DIR="$T/sleep" SALA_SIDECAR="$T/sidecar.tsv" SALA_INBOX_MODE=server; mkdir -p "$SALA_SLEEP_DIR"
printf '2026-11-23T00:00:00Z %s\n' "$NAME" > "$SALA_SLEEP_DIR/$U"; printf '%s\t%s\n' "$NAME" "$U" > "$SALA_SIDECAR"
reset; export SALA_INBOX_BOARDS=second
r=$(wake_candidates); [ -z "$r" ] && ok "two boards, nothing on either: no candidate" || bad "w0: $r"
line second hub
r=$(wake_candidates); [ "$r" = "$(printf '%s\t%s\t%s' "$NAME" "$U" hub)" ] && ok "a line only on the second board wakes the sleeper (kind hub)" || bad "w1: $r"
reset; export SALA_INBOX_BOARDS=second; r=$(wake_candidates); [ -z "$r" ] || bad "w2 pre: $r"
mkdir -p "$FAKE_INBOX_DIR/boards/later/inbox/msg" "$FAKE_INBOX_DIR/boards/later/inbox/hub"; export SALA_INBOX_BOARDS=second,later; line later msg
r=$(wake_candidates); [ "$r" = "$(printf '%s\t%s\t%s' "$NAME" "$U" msg)" ] && ok "a board registered later is asked too, and its line wakes the sleeper" || bad "w2: $r"
reset; export SALA_INBOX_BOARDS=second FAKE_INBOX_FAIL=waiting FAKE_INBOX_HOW=e500 FAKE_INBOX_FAIL_ON=second
r=$(wake_candidates); [ -z "$r" ] && ok "a board that cannot be asked wakes nobody (no answer is no line seen)" || bad "w3: $r"
unset FAKE_INBOX_FAIL FAKE_INBOX_HOW FAKE_INBOX_FAIL_ON
reset; export SALA_INBOX_BOARDS=second; line second msg
inbox_line_waiting "$NAME" "$U"; rc=$?
[ "$rc" = 0 ] && [ "$INBOX_WAIT_KIND" = msg ] && [ "$INBOX_WAIT_UNKNOWN" = 0 ] && ok "inbox_line_waiting (the pre-sleep check's predicate) sees the line on the second board" || bad "w4: rc=$rc kind=$INBOX_WAIT_KIND"

echo "-- files mode (the box that runs the server): the own inbox folder, the other boards through the client"
export SALA_INBOX_MODE=files SALA_STACKSHOT_INBOX="$T/ownbox"
reset; export SALA_INBOX_BOARDS=second; mkdir -p "$SALA_STACKSHOT_INBOX/hub" "$SALA_STACKSHOT_INBOX/msg" "$SALA_INBOX_HOLD_DIR"
inbox_line_waiting "$NAME" "$U"; rc=$?; [ "$rc" = 1 ] && ok "files mode: nothing in the own folder nor on the second board: nothing waits" || bad "f0: rc=$rc"
line second msg
inbox_line_waiting "$NAME" "$U"; rc=$?; [ "$rc" = 0 ] && [ "$INBOX_WAIT_KIND" = msg ] && ok "files mode: a line only on the second board waits" || bad "f1: rc=$rc kind=$INBOX_WAIT_KIND"
reset; export SALA_INBOX_BOARDS=second; mkdir -p "$SALA_INBOX_HOLD_DIR"; export FAKE_INBOX_FAIL=waiting FAKE_INBOX_HOW=e500
inbox_line_waiting "$NAME" "$U"; rc=$?; [ "$rc" = 0 ] && [ "$INBOX_WAIT_UNKNOWN" = 1 ] && ok "files mode: a board that cannot be asked is unknown, never nothing waits" || bad "f2: rc=$rc unknown=$INBOX_WAIT_UNKNOWN"
unset FAKE_INBOX_FAIL FAKE_INBOX_HOW
reset; export SALA_INBOX_BOARDS=second; mkdir -p "$SALA_INBOX_HOLD_DIR"
inbox_hold "$U" "$NAME" 2>"$T/err"; rc=$?
[ "$rc" = 0 ] && grep -qxF "$NAME" "$SALA_INBOX_HOLD_DIR/held-msg.txt" && [ "$(held second "$NAME")" = 2 ] && [ "$(held second "$U")" = 2 ] && ok "files mode: hold writes the own files and holds the key on the second board" || bad "f3: rc=$rc $(cat "$T/err")"
inbox_release "$U" "$NAME"
[ "$(held second "$NAME")" = 0 ] && ! grep -qxF "$NAME" "$SALA_INBOX_HOLD_DIR/held-msg.txt" && [ ! -s "$LEDGER" ] && ok "files mode: release lifts both, and the ledger row goes" || bad "f4: $(cat "$LEDGER")"
export FAKE_INBOX_FAIL=hold FAKE_INBOX_HOW=e500
inbox_hold "$U" "$NAME" 2>"$T/err"; rc=$?
[ "$rc" = 1 ] && ok "files mode: a board whose hold fails is no hold (1), as in server mode" || bad "f5: rc=$rc"
export FAKE_INBOX_FAIL=release; inbox_release "$U" "$NAME" 2>"$T/err"
[ -s "$LEDGER" ] && ok "a release a board did not take keeps the ledger row, so the next sweep asks again" || bad "f6: ledger empty"
unset FAKE_INBOX_FAIL FAKE_INBOX_HOW
echo "-- server mode: hold reaches the board that holds the line"
export SALA_INBOX_MODE=server; reset; export SALA_INBOX_BOARDS=second; line second msg
inbox_hold "$U" "$NAME" 2>"$T/err"; rc=$?
[ "$rc" = 0 ] && [ "$(held second "$NAME")" = 2 ] && [ "$(held '' "$NAME")" = 2 ] && ok "server mode: inbox_hold holds on the second board, where the line is, and on the own" || bad "s1: rc=$rc $(cat "$T/err")"
inbox_release "$U" "$NAME"; [ "$(held second "$NAME")" = 0 ] && [ "$(held '' "$NAME")" = 0 ] && ok "server mode: inbox_release lifts it on both" || bad "s2"

[ "$fail" = 0 ] && echo "PASS" || { echo "FAIL"; exit 1; }
