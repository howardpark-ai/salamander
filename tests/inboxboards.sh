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
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
lib_r inboxhold.py; export LIB_INBOXHOLD_PY=$LIB_FILE
lib_r wrapup.sh; export LIB_WRAPUP=$LIB_FILE
T=$(mktemp -d "${TMPDIR:-/tmp}/sala-inboxboards.XXXXXX") || exit 1
trap 'rm -rf "$T"' EXIT
exec 7< "$T"; flock -n 7 2>/dev/null
export HOME="$T/home"; mkdir -p "$HOME/.claude"
unset SALA_INBOX_CACHE_DIR XDG_STATE_HOME XDG_CONFIG_HOME TMUX TMUX_PANE STACKSHOT_URL STACKSHOT_CONFIG ANCHOR_PUSH_MODE SALA_STACKSHOT_DIR SALA_STACKSHOT_INBOX FAKE_INBOX_FAIL FAKE_INBOX_HOW FAKE_INBOX_FAIL_ON
export SALA_CONFIG=/dev/null SALA_ROOT="$ROOT" SALA_INBOX_HOLD_DIR="$T/hold" FAKE_INBOX_DIR="$T/fake" SALA_INBOX_TIMEOUT=2 SALA_INBOX_BREAKER=0
FC="$ROOT/tests/fake-inbox-client.py"; export SALA_STACKSHOT_CLIENT="$FC"
# shellcheck source=/dev/null
. "$LIB_COMMON"; . "$LIB_WRAPUP"
LEDGER="$SALA_INBOX_LEDGER"
st_set() { :; }; wlog() { :; }   # the watch's state and log writers, which wake_candidates reaches only to note an unknown
case "$LEDGER" in "$T"/*) ;; *) bad "the ledger is outside the sandbox: $LEDGER"; exit 1 ;; esac
CALLS="$FAKE_INBOX_DIR/calls.log"
NAME=session-a UUID=33333333-0000-4000-8000-000000000003
helper() { SALA_INBOX_CLIENT=$FC python3 -I -S "$LIB_INBOXHOLD_PY" "$@"; }
reset() { rm -rf "$HOME/.local/state/salamander/inbox-boards.json" "$FAKE_INBOX_DIR" "$SALA_INBOX_HOLD_DIR"; : > "$LEDGER" 2>/dev/null || { mkdir -p "$(dirname "$LEDGER")"; : > "$LEDGER"; }; _INBOX_DOWN=0; mkdir -p "$FAKE_INBOX_DIR/inbox/msg" "$FAKE_INBOX_DIR/inbox/hub" "$FAKE_INBOX_DIR/boards/second/inbox/msg" "$FAKE_INBOX_DIR/boards/second/inbox/hub" "$FAKE_INBOX_DIR/boards/third/inbox/msg" "$FAKE_INBOX_DIR/boards/third/inbox/hub"; export SALA_INBOX_BOARDS=second,third; unset FAKE_INBOX_FAIL FAKE_INBOX_HOW FAKE_INBOX_FAIL_ON; }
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
[ "$rc" = 2 ] && [ "$(held '' "$NAME")" = 0 ] && [ "$(held third "$NAME")" = 0 ] && [ "$(held second "$NAME")" = 0 ] && grep -q "board second" "$T/err" && [ "$(grep -c . "$T/err")" = 1 ] && ok "a board whose hold fails is no hold (exit 2, one line said); the boards that took it let it go again (own and third)" || bad "e2: rc=$rc out=$out err=$(cat "$T/err")"
grep -q "^post inbox-release $NAME$" "$CALLS" && grep -q "^post inbox-release $NAME --board third$" "$CALLS" && ! grep -q "^post inbox-release $NAME --board second$" "$CALLS" && ok "the release goes to the own and the third board, not to the one whose hold failed" || bad "e2 calls: $(cat "$CALLS")"
reset; export FAKE_INBOX_FAIL=hold FAKE_INBOX_HOW=e500 FAKE_INBOX_FAIL_ON=second
run helper hold-others 10 "$NAME" "$UUID"
[ "$rc" = 2 ] && [ "$(held third "$NAME")" = 0 ] && [ "$(held third "$UUID")" = 0 ] && [ "$(held '' "$NAME")" = 0 ] && ! grep -q "inbox-release.* --board second" "$CALLS" && [ "$(grep -c . "$T/err")" = 1 ] && ok "hold-others: the second board fails, the third lets its hold go (exit 2, one line)" || bad "e2o: rc=$rc out=$out err=$(cat "$T/err") calls=$(cat "$CALLS")"
reset; export FAKE_INBOX_FAIL=hold FAKE_INBOX_HOW=e500 FAKE_INBOX_FAIL_ON=main
run helper hold 10 "$NAME"
[ "$rc" = 2 ] && [ "$(held second "$NAME")" = 0 ] && [ "$(held third "$NAME")" = 0 ] && ok "the own board's hold fails: the other boards let theirs go" || bad "e2m: rc=$rc out=$out"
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

echo "== the board list: an unreadable list is no answer, a machine with no client is one board"
# a fake stackshot checkout: <root>/stackshot/fleet/client.py has `_boards()` (what the helper's child imports) and, run as a program, answers as the fake inbox client
FR="$T/fakeroot"; mkdir -p "$FR/stackshot/fleet"; : > "$FR/stackshot/__init__.py"; : > "$FR/stackshot/fleet/__init__.py"
cat > "$FR/stackshot/fleet/client.py" <<PYEOF
import json, os, sys, time
if __name__ != "__main__":
    with open(os.path.join(os.environ["FAKE_INBOX_DIR"], "boards.log"), "a") as f:
        f.write("asked\n")
    how = os.environ.get("FAKE_BOARDS_HOW", "ok")
    if how == "junk":
        sys.stdout.write("junk\n"); sys.stdout.flush(); os._exit(0)
    if how == "hang":
        time.sleep(30)
    if how == "fail":
        raise RuntimeError("no board registry")
    def _boards():
        return "main", [], {n: None for n in os.environ.get("FAKE_BOARDS_NAMES", "second,third").split(",") if n}
else:
    import runpy
    runpy.run_path("$FC", run_name="__main__")
PYEOF
RC="$FR/stackshot/fleet/client.py"
rhelper() { SALA_INBOX_CLIENT=$RC python3 -I -S "$LIB_INBOXHOLD_PY" "$@"; }
BL="$FAKE_INBOX_DIR/boards.log"
reset; unset SALA_INBOX_BOARDS; line second hub
run rhelper waiting "$NAME" "$UUID"
[ "$rc" = 0 ] && [ "$out" = hub ] && ok "the client's own list of boards is read and asked (a line on the second board)" || bad "l0: rc=$rc out=$out err=$(cat "$T/err")"
for how in fail hang junk; do
    reset; unset SALA_INBOX_BOARDS; export FAKE_BOARDS_HOW=$how
    s=$(date +%s); run rhelper waiting "$NAME" "$UUID"; e=$(date +%s)
    [ "$rc" = 2 ] && [ "$(grep -c '^inboxhold:' "$T/err")" = 1 ] && [ $((e - s)) -le 4 ] && ok "board list $how: no answer (exit 2), one stderr line, never nothing waits (within the call's timeout)" || bad "l1 $how: rc=$rc took $((e - s))s err=$(cat "$T/err")"
done
reset; unset SALA_INBOX_BOARDS; export FAKE_BOARDS_HOW=fail
run rhelper hold 10 "$NAME"; [ "$rc" = 2 ] && ok "board list unreadable: hold is no hold (exit 2)" || bad "l2: rc=$rc out=$out"
run rhelper release "$NAME"; [ "$rc" = 2 ] && ok "board list unreadable: release is no release (exit 2)" || bad "l3: rc=$rc out=$out"
run rhelper waiting-others "$NAME" "$UUID"; [ "$rc" = 2 ] && ok "board list unreadable: waiting-others is no answer (exit 2)" || bad "l4: rc=$rc out=$out"
unset FAKE_BOARDS_HOW
reset; unset SALA_INBOX_BOARDS; export FAKE_BOARDS_NAMES=""
run rhelper waiting "$NAME" "$UUID"
[ "$rc" = 1 ] && [ ! -s "$T/err" ] && ok "a client with one board (an empty other-board list): nothing waits, no error" || bad "l5: rc=$rc err=$(cat "$T/err")"
reset; unset SALA_INBOX_BOARDS
run helper waiting "$NAME" "$UUID"
[ "$rc" = 1 ] && [ ! -s "$T/err" ] && ok "a machine with no stackshot checkout: the own board only, no error" || bad "l6: rc=$rc err=$(cat "$T/err")"
reset; unset SALA_INBOX_BOARDS; export FAKE_BOARDS_NAMES="second,Third"; line third msg
run rhelper waiting "$NAME" "$UUID"
[ "$rc" = 0 ] && grep -q -- "--board third" "$CALLS" && ok "the client's names are lower-cased as the env ones are" || bad "l7: rc=$rc out=$out calls=$(cat "$CALLS")"
reset; unset SALA_INBOX_BOARDS; export FAKE_BOARDS_NAMES="second,zbad name"
run rhelper waiting "$NAME" "$UUID"
[ "$rc" = 2 ] && [ "$(grep -c '^inboxhold:' "$T/err")" = 1 ] && grep -q "entry 2, 9 characters" "$T/err" && ! grep -q "zbad" "$T/err" && ok "an invalid name from the client is no answer (exit 2), one line with its position and length" || bad "l8: rc=$rc err=$(cat "$T/err")"
reset; export SALA_INBOX_BOARDS="second,bad name!"
run helper waiting "$NAME" "$UUID"; [ "$rc" = 2 ] && ok "an invalid name in SALA_INBOX_BOARDS is no answer too" || bad "l9: rc=$rc"
unset FAKE_BOARDS_NAMES
echo "-- the list is kept for a minute"
reset; unset SALA_INBOX_BOARDS
run rhelper waiting "$NAME" "$UUID"; run rhelper waiting "$NAME" "$UUID"
[ "$(wc -l < "$BL")" = 1 ] && ok "two calls in a minute ask the client for its boards once" || bad "t1: $(cat "$BL")"
python3 - "$HOME/.local/state/salamander/inbox-boards.json" <<'PYEOF'
import json, sys
d = json.load(open(sys.argv[1])); d["t"] -= 120; json.dump(d, open(sys.argv[1], "w"))
PYEOF
run rhelper waiting "$NAME" "$UUID"
[ "$(wc -l < "$BL")" = 2 ] && ok "a list older than a minute is asked for again" || bad "t2: $(cat "$BL")"
reset; unset SALA_INBOX_BOARDS; export FAKE_BOARDS_HOW=fail
run rhelper waiting "$NAME" "$UUID"; unset FAKE_BOARDS_HOW; run rhelper waiting "$NAME" "$UUID"
[ "$rc" = 1 ] && ok "a failed list is not kept" || bad "t3: rc=$rc"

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
unset FAKE_INBOX_FAIL FAKE_INBOX_HOW; inbox_hold "$U" "$NAME" 2>/dev/null
export FAKE_INBOX_FAIL=release; inbox_release "$U" "$NAME" 2>"$T/err"
[ -s "$LEDGER" ] && ok "a release a board did not take keeps the ledger row, so the next sweep asks again" || bad "f6: ledger empty"
unset FAKE_INBOX_FAIL FAKE_INBOX_HOW
echo "-- files mode: a failed hold on another board takes the own hold back; no hold folder still holds the other boards"
reset; export SALA_INBOX_BOARDS=second; mkdir -p "$SALA_INBOX_HOLD_DIR"; export FAKE_INBOX_FAIL=hold FAKE_INBOX_HOW=e500 FAKE_INBOX_FAIL_ON=second
inbox_hold "$U" "$NAME" 2>"$T/err"; rc=$?
[ "$rc" = 1 ] && ! grep -qxF "$NAME" "$SALA_INBOX_HOLD_DIR/held-msg.txt" 2>/dev/null && ! grep -qxF "$U" "$SALA_INBOX_HOLD_DIR/held-hub.txt" 2>/dev/null && [ ! -s "$LEDGER" ] && ok "files mode: the hold fails on the second board, so the own hold (entries and ledger row) is taken back" || bad "f7: rc=$rc ledger=$(cat "$LEDGER") held=$(cat "$SALA_INBOX_HOLD_DIR"/held-*.txt 2>/dev/null)"
unset FAKE_INBOX_FAIL FAKE_INBOX_HOW FAKE_INBOX_FAIL_ON
reset; mkdir -p "$SALA_INBOX_HOLD_DIR"; printf '%s\n' "$NAME" > "$SALA_INBOX_HOLD_DIR/held-msg.txt"; export SALA_INBOX_BOARDS=second,third FAKE_INBOX_FAIL=hold FAKE_INBOX_HOW=e500 FAKE_INBOX_FAIL_ON=second
inbox_hold "$U" "$NAME" 2>"$T/err"; rc=$?
[ "$rc" = 1 ] && [ "$(held third "$NAME")" = 0 ] && grep -qxF "$NAME" "$SALA_INBOX_HOLD_DIR/held-msg.txt" && ! grep -qxF "$U" "$SALA_INBOX_HOLD_DIR/held-msg.txt" "$SALA_INBOX_HOLD_DIR/held-hub.txt" && ok "files mode: a failed hold lets the third board go, and a key another tool already held stays held" || bad "f7b: rc=$rc third=$(held third "$NAME") held=$(cat "$SALA_INBOX_HOLD_DIR"/held-*.txt 2>/dev/null)"
unset FAKE_INBOX_FAIL FAKE_INBOX_HOW FAKE_INBOX_FAIL_ON
reset; export SALA_INBOX_BOARDS=second   # no hold folder
inbox_hold "$U" "$NAME" 2>"$T/err"; rc=$?
[ "$rc" = 0 ] && [ "$(held second "$NAME")" = 2 ] && [ ! -e "$SALA_INBOX_HOLD_DIR" ] && ok "files mode, no hold folder: the second board is held all the same (the own part is a no-op)" || bad "f8: rc=$rc $(cat "$T/err")"
inbox_release "$U" "$NAME"; [ "$(held second "$NAME")" = 0 ] && ok "files mode, no hold folder: release lifts it on the second board" || bad "f9"
export FAKE_INBOX_FAIL=hold FAKE_INBOX_HOW=e500
inbox_hold "$U" "$NAME" 2>"$T/err"; rc=$?; [ "$rc" = 1 ] && ok "files mode, no hold folder: a failed hold on the second board is no hold (1)" || bad "f10: rc=$rc"
unset FAKE_INBOX_FAIL FAKE_INBOX_HOW
echo "-- files mode, no hold folder: release ... wait still waits for the socket when other boards are held"
# the wait loop's clock and probes are stubs: no pane has a socket, so a call that waits sleeps 30 times (sleep only counts; the probe runs in a subshell, so it is not counted)
sleep() { SLEPT=$((SLEPT + 1)); }; live_pane_for_uuid() { return 1; }; session_socket() { :; }
reset; export SALA_INBOX_BOARDS=second; SLEPT=0
inbox_release "$U" "$NAME" wait 2>/dev/null
[ "$SLEPT" = 30 ] && ok "other boards kept, no hold folder: the release waits for the new process's socket (up to 30 s)" || bad "w5: slept=$SLEPT"
reset; export SALA_INBOX_BOARDS=none; SLEPT=0
inbox_release "$U" "$NAME" wait 2>/dev/null
[ "$SLEPT" = 0 ] && ok "one board, no hold folder: nothing to wait for, no wait" || bad "w6: slept=$SLEPT"
reset; export SALA_INBOX_BOARDS=second; mkdir -p "$SALA_INBOX_HOLD_DIR"; SLEPT=0
inbox_release "$U" "$NAME" wait 2>/dev/null
[ "$SLEPT" = 30 ] && ok "a hold folder: the release waits as before" || bad "w7: slept=$SLEPT"
reset; export SALA_INBOX_BOARDS=second; SLEPT=0
inbox_release "$U" "$NAME" 2>/dev/null
[ "$SLEPT" = 0 ] && ok "no wait argument: no wait" || bad "w8: slept=$SLEPT"
# shellcheck source=/dev/null
unset -f sleep live_pane_for_uuid session_socket; . "$LIB_COMMON"
echo "-- server mode: hold reaches the board that holds the line"
export SALA_INBOX_MODE=server; reset; export SALA_INBOX_BOARDS=second; line second msg
inbox_hold "$U" "$NAME" 2>"$T/err"; rc=$?
[ "$rc" = 0 ] && [ "$(held second "$NAME")" = 2 ] && [ "$(held '' "$NAME")" = 2 ] && ok "server mode: inbox_hold holds on the second board, where the line is, and on the own" || bad "s1: rc=$rc $(cat "$T/err")"
inbox_release "$U" "$NAME"; [ "$(held second "$NAME")" = 0 ] && [ "$(held '' "$NAME")" = 0 ] && ok "server mode: inbox_release lifts it on both" || bad "s2"

[ "$fail" = 0 ] && echo "PASS" || { echo "FAIL"; exit 1; }
