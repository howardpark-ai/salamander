#!/usr/bin/env bash
# The waiting-line check and the inbox hold ask EVERY board this machine keeps, not only its own (lib/inboxhold.py `waiting`, `hold`, `release`; docs/subcommands.md "Inbox
# holds across machines"). The client is a fake (tests/fake-inbox-client.py) that answers per board: a call with no `--board` is the machine's own board, `--board NAME` another.
# $SALA_INBOX_BOARDS (a comma list) names the other boards in place of the stackshot client's own board list. Checked:
#   (a) a line waiting on the second board only: waiting, with its kind;
#   (b) nothing on any board: not waiting;
#   (c) the own board errors, the second has a line: waiting (an error on one board hides no line on another); another board that errors while the own one says nothing: not waiting;
#   (d) every board errors: the answer of an error as before (exit 2, the own board's reason, never "nothing waits"); the own board errors and the others say nothing: still no answer;
#   (e) hold goes to every board (and release lifts it on every board); a board whose hold fails is said and the own board's answer decides;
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
export FAKE_INBOX_DIR="$T/fake" SALA_INBOX_TIMEOUT=2
FC="$ROOT/tests/fake-inbox-client.py"
CALLS="$FAKE_INBOX_DIR/calls.log"
NAME=session-a UUID=33333333-0000-4000-8000-000000000003
helper() { SALA_INBOX_CLIENT=$FC python3 -I -S "$ROOT/lib/inboxhold.py" "$@"; }
reset() { rm -rf "$FAKE_INBOX_DIR"; mkdir -p "$FAKE_INBOX_DIR/inbox/msg" "$FAKE_INBOX_DIR/inbox/hub" "$FAKE_INBOX_DIR/boards/second/inbox/msg" "$FAKE_INBOX_DIR/boards/second/inbox/hub" "$FAKE_INBOX_DIR/boards/third/inbox/msg" "$FAKE_INBOX_DIR/boards/third/inbox/hub"; export SALA_INBOX_BOARDS=second,third; unset FAKE_INBOX_FAIL FAKE_INBOX_HOW FAKE_INBOX_FAIL_ON; }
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
[ "$rc" = 1 ] && [ "$(grep -c '^inboxhold: board' "$T/err")" = 2 ] && ok "other boards erroring while the own one answers nothing: nothing waits, one line per failed board" || bad "c3: rc=$rc out=$out err=$(cat "$T/err")"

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
[ "$rc" = 0 ] && [ "$(held '' "$NAME")" = 2 ] && [ "$(held third "$NAME")" = 2 ] && [ "$(held second "$NAME")" = 0 ] && grep -q "board second: hold not made" "$T/err" && ok "a board whose hold fails is said; the others are held and the hold is made" || bad "e2: rc=$rc out=$out err=$(cat "$T/err")"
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

[ "$fail" = 0 ] && echo "PASS" || { echo "FAIL"; exit 1; }
