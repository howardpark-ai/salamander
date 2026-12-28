#!/usr/bin/env bash
# The places that still looked at one board only, now asking every board this machine keeps (the second stage after tests/inboxboards.sh; lib/inboxhold.py, lib/common.sh,
# lib/bgagents.py). The client is the fake (tests/fake-inbox-client.py), a call with no `--board` is the machine's own board, `--board NAME` another. Checked:
#   (a) has-others (no list to read) trips no breaker; with no hold folder a hold can still be made on the other boards (inbox_holding);
#   (b) a hold that got no answer from a board (a timeout) is lifted there too;
#   (c) the sweep for held keys no ledger row accounts for, in server and in files mode: a key held on another board with no time of its own is freed there after the wait; a board that
#       cannot be asked frees nothing there and the first-seen time is kept; a key held with a time of its own is left alone;
#   (d) `holds` lists every board (a fifth column names it) and a rename moves a hold on every board, keeping the time left; a board that cannot do it is said (held_rename returns 1);
#   (e) retire_open_items asks every board for the session's items: an item only on the second board refuses the retire; a board that cannot be asked, or a list that cannot be read, is "cannot tell";
#   (f) the pause note names a line waiting on another board (files mode);
#   (g) the background-agent want list is read from every board, and a board that cannot be asked leaves the ledger as it is;
#   (h) staged: a session that sleeps wakes for a line that is only on the second board, and is not put to sleep while one waits there.
# SAFETY: no kill, no tmux, no process is started but the fake client and the helpers; HOME and every file are in one mktemp -d, held with flock and removed on exit.
# Usage: bash tests/inboxboards2.sh   (exit 0 = pass; a few seconds)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
lib_r inboxhold.py; export LIB_INBOXHOLD_PY=$LIB_FILE
lib_r wrapup.sh; export LIB_WRAPUP=$LIB_FILE
T=$(mktemp -d "${TMPDIR:-/tmp}/sala-inboxboards2.XXXXXX") || exit 1
trap 'rm -rf "$T"' EXIT
exec 7< "$T"; flock -n 7 2>/dev/null
export HOME="$T/home"; mkdir -p "$HOME/.claude"
unset SALA_INBOX_CACHE_DIR XDG_STATE_HOME XDG_CONFIG_HOME TMUX TMUX_PANE STACKSHOT_URL STACKSHOT_CONFIG ANCHOR_PUSH_MODE SALA_STACKSHOT_DIR SALA_STACKSHOT_INBOX FAKE_INBOX_FAIL FAKE_INBOX_HOW FAKE_INBOX_FAIL_ON
export SALA_CONFIG=/dev/null SALA_ROOT="$ROOT" SALA_INBOX_HOLD_DIR="$T/hold" FAKE_INBOX_DIR="$T/fake" SALA_INBOX_TIMEOUT=2 SALA_INBOX_BREAKER=0 SALA_INBOX_MODE=files
FC="$ROOT/tests/fake-inbox-client.py"; export SALA_STACKSHOT_CLIENT="$FC"
# shellcheck source=/dev/null
. "$LIB_COMMON"; . "$LIB_WRAPUP"
LEDGER="$SALA_INBOX_LEDGER"; SEEN="$SALA_STATE_DIR/inbox-held-unaccounted.tsv"
st_set() { :; }; wlog() { :; }
case "$LEDGER" in "$T"/*) ;; *) bad "the ledger is outside the sandbox: $LEDGER"; exit 1 ;; esac
case "$SEEN" in "$T"/*) ;; *) bad "the first-seen file is outside the sandbox: $SEEN"; exit 1 ;; esac
CALLS="$FAKE_INBOX_DIR/calls.log"
NAME=session-a U=33333333-0000-4000-8000-000000000003
helper() { SALA_INBOX_CLIENT=$FC python3 -I -S "$LIB_INBOXHOLD_PY" "$@"; }
reset() { rm -rf "$HOME/.local/state/salamander/inbox-boards.json" "$FAKE_INBOX_DIR" "$SALA_INBOX_HOLD_DIR" "$SEEN"; mkdir -p "$(dirname "$LEDGER")" "$(dirname "$SEEN")"; : > "$LEDGER"; _INBOX_DOWN=0; INBOX_ORPHANS_FREED=()
    mkdir -p "$FAKE_INBOX_DIR/inbox/msg" "$FAKE_INBOX_DIR/inbox/hub" "$FAKE_INBOX_DIR/boards/second/inbox/msg" "$FAKE_INBOX_DIR/boards/second/inbox/hub"
    export SALA_INBOX_BOARDS=second SALA_INBOX_MODE=files SALA_INBOX_TIMEOUT=2 SALA_INBOX_BREAKER=0; unset FAKE_INBOX_FAIL FAKE_INBOX_HOW FAKE_INBOX_FAIL_ON; }
line() { printf '{"to": "%s", "text": "a notice"}\n' "$NAME" > "$FAKE_INBOX_DIR/${1:+boards/$1/}inbox/${2:-msg}/n1.json"; }   # <board|''> [hub|msg]
held() { python3 -c 'import json, sys
try: d = json.load(open(sys.argv[1]))
except Exception: d = {}
print(sum(1 for s in d.values() for r in s if r["key"] == sys.argv[2]))' "$FAKE_INBOX_DIR/${1:+boards/$1/}holds.json" "$2"; }   # <board|''> <key> → sources holding it there
seed_hold() {   # <board|''> <key> <origin> <expires: null or epoch> → the key held in both sources there
    mkdir -p "$FAKE_INBOX_DIR/${1:+boards/$1}"
    python3 -c 'import json, sys
f, k, o, e = sys.argv[1:5]
try: d = json.load(open(f))
except Exception: d = {"msg": [], "hub": []}
for s in ("msg", "hub"): d[s].append({"key": k, "origin": o, "since": 1.0, "expires": None if e == "null" else float(e)})
json.dump(d, open(f, "w"))' "$FAKE_INBOX_DIR/${1:+boards/$1/}holds.json" "$2" "$3" "$4"
}
seed_seen() { printf '%s\t%s\n' "$(( $(date +%s) - $1 ))" "$2" >> "$SEEN"; }   # <seconds ago> <key>
run() { out=$("$@" 2>"$T/err"); rc=$?; }

echo "== (a) no board list is no sign the server is down; no hold folder still holds the other boards"
reset; export SALA_INBOX_BREAKER=30 SALA_INBOX_BOARDS="bad name!"
inbox_has_others; rc=$?
[ "$rc" = 0 ] && [ "$_INBOX_DOWN" = 0 ] && ok "an unreadable board list counts as maybe, and does not trip the breaker" || bad "a1: rc=$rc down=$_INBOX_DOWN"
_inbox_call has-others; [ "$_INBOX_DOWN" = 0 ] && ok "has-others exit 2 leaves the breaker alone" || bad "a2: down=$_INBOX_DOWN"
reset; export SALA_INBOX_BREAKER=30; _INBOX_DOWN=$(date +%s); _inbox_call has-others; rc=$?
[ "$rc" = 1 ] || [ "$rc" = 0 ] && ok "a tripped breaker does not hide the board list" || bad "a3: rc=$rc"
reset; inbox_holding; rc=$?; [ "$rc" = 0 ] && ok "no hold folder, a second board: a hold can be made (inbox_holding)" || bad "a4: rc=$rc"
reset; export SALA_INBOX_BOARDS=none; inbox_holding; rc=$?; [ "$rc" = 1 ] && ok "no hold folder, one board: nothing to hold (inbox_holding)" || bad "a5: rc=$rc"
reset; mkdir -p "$SALA_INBOX_HOLD_DIR"; export SALA_INBOX_BOARDS=none; inbox_holding; rc=$?; [ "$rc" = 0 ] && ok "a hold folder: held as before" || bad "a6: rc=$rc"

echo "== (b) a hold with no answer from a board is lifted there too"
reset; export FAKE_INBOX_FAIL=hold FAKE_INBOX_HOW=hang FAKE_INBOX_FAIL_ON=second SALA_INBOX_TIMEOUT=1
run helper hold 10 "$NAME"
[ "$rc" = 2 ] && grep -q "^post inbox-release $NAME --board second$" "$CALLS" && grep -q "^post inbox-release $NAME$" "$CALLS" && ok "a board whose hold timed out is asked for the release too" || bad "b1: rc=$rc calls=$(cat "$CALLS")"

echo "== (c) the held keys no ledger row accounts for, on every board"
reset; export SALA_INBOX_MODE=server; seed_hold second ORPH api null; seed_seen 700 ORPH
inbox_release_orphans
[ "$(held second ORPH)" = 0 ] && [ "${INBOX_ORPHANS_FREED[*]}" = ORPH ] && ok "server mode: a key held on the second board with no time and no row is freed there" || bad "c1: held=$(held second ORPH) freed=${INBOX_ORPHANS_FREED[*]} calls=$(cat "$CALLS")"
reset; export SALA_INBOX_MODE=server; seed_hold second ORPH api null; seed_seen 30 ORPH
inbox_release_orphans
[ "$(held second ORPH)" = 2 ] && [ -s "$SEEN" ] && ok "server mode: not freed before the wait is over, remembered" || bad "c2: held=$(held second ORPH)"
reset; export SALA_INBOX_MODE=server; seed_hold second TIMED api "$(( $(date +%s) + 600 ))"; seed_seen 700 TIMED
inbox_release_orphans
[ "$(held second TIMED)" = 2 ] && ok "server mode: a hold with a time of its own on the second board is left to the server" || bad "c3: held=$(held second TIMED)"
reset; export SALA_INBOX_MODE=server; seed_hold second ORPH api null; seed_seen 700 ORPH; export FAKE_INBOX_FAIL=holds FAKE_INBOX_HOW=e500 FAKE_INBOX_FAIL_ON=second
inbox_release_orphans
[ "$(held second ORPH)" = 2 ] && [ ${#INBOX_ORPHANS_FREED[@]} = 0 ] && ok "server mode: a board that cannot be asked frees nothing" || bad "c4: held=$(held second ORPH)"
reset; mkdir -p "$SALA_INBOX_HOLD_DIR"; seed_hold second ORPH api null; seed_seen 700 ORPH
inbox_release_orphans
[ "$(held second ORPH)" = 0 ] && [ "${INBOX_ORPHANS_FREED[*]}" = ORPH ] && ok "files mode: a key held on the second board with no time and no row is freed there" || bad "c5: held=$(held second ORPH) freed=${INBOX_ORPHANS_FREED[*]}"
reset; seed_hold second ORPH api null; seed_seen 700 ORPH   # no hold folder at all
inbox_release_orphans
[ "$(held second ORPH)" = 0 ] && ok "files mode, no hold folder: the second board's orphan is freed too" || bad "c6: held=$(held second ORPH)"
reset; mkdir -p "$SALA_INBOX_HOLD_DIR"; seed_hold second ORPH api null; seed_seen 700 ORPH; export FAKE_INBOX_FAIL=holds FAKE_INBOX_HOW=e500 FAKE_INBOX_FAIL_ON=second
inbox_release_orphans
[ "$(held second ORPH)" = 2 ] && ok "files mode: a board that cannot be asked frees nothing there" || bad "c7: held=$(held second ORPH)"
reset; mkdir -p "$SALA_INBOX_HOLD_DIR"; seed_hold second ORPH api null; seed_seen 700 ORPH; printf '%s\t%s\t%s\n' "$(date +%s)" "$U" ORPH >> "$LEDGER"
inbox_release_orphans
[ "$(held second ORPH)" = 2 ] && ok "files mode: a key a ledger row accounts for stays held" || bad "c8: held=$(held second ORPH)"
reset; mkdir -p "$SALA_INBOX_HOLD_DIR"; seed_hold second ORPH api null; seed_seen 700 ORPH; export FAKE_INBOX_FAIL=release FAKE_INBOX_HOW=e500 FAKE_INBOX_FAIL_ON=second
inbox_release_orphans
grep -qF ORPH "$SEEN" && [ "$(held second ORPH)" = 2 ] && ok "files mode: a release that was not answered keeps the first-seen time, the next tick asks again" || bad "c9: seen=$(cat "$SEEN" 2>/dev/null)"

echo "== (d) holds on every board, and a rename moves them"
reset; seed_hold second KEYB api null; seed_hold '' KEYA api null
run helper holds
[ "$rc" = 0 ] && grep -q "^msg.KEYB.api.-.second$" <<< "$out" && grep -q "^msg.KEYA.api.-.-$" <<< "$out" && ok "holds lists the own board (-) and the second board by name" || bad "d1: rc=$rc out=$out"
reset; seed_hold second OLD api null
run helper holds-others
[ "$rc" = 0 ] && grep -q "OLD" <<< "$out" && ! grep -q "OLDX" <<< "$out" && ok "holds-others lists the other boards only" || bad "d2: rc=$rc out=$out"
reset; export FAKE_INBOX_FAIL=holds FAKE_INBOX_HOW=e500 FAKE_INBOX_FAIL_ON=second
run helper holds; [ "$rc" = 2 ] && ok "a board that cannot be asked makes the list no answer (exit 2)" || bad "d3: rc=$rc out=$out"
reset; seed_hold second OLD api "$(( $(date +%s) + 3000 ))"
run helper rename-others OLD NEW
[ "$rc" = 0 ] && [ "$(held second OLD)" = 0 ] && [ "$(held second NEW)" = 2 ] && ok "rename-others moves the hold on the second board" || bad "d4: rc=$rc out=$out old=$(held second OLD) new=$(held second NEW)"
python3 -c 'import json, sys
d = json.load(open(sys.argv[1])); e = d["msg"][0]["expires"]; import time
sys.exit(0 if 2400 < e - time.time() <= 3060 else 1)' "$FAKE_INBOX_DIR/boards/second/holds.json" && ok "the time left (about 50 min) is kept" || bad "d5: $(cat "$FAKE_INBOX_DIR/boards/second/holds.json")"
reset; seed_hold second OLD api null; export SALA_INBOX_MODE=files; mkdir -p "$SALA_INBOX_HOLD_DIR"; printf '%s\n' OLD > "$SALA_INBOX_HOLD_DIR/held-msg.txt"
held_rename OLD NEW; rc=$?
[ "$rc" = 0 ] && [ "$(held second NEW)" = 2 ] && [ "$(held second OLD)" = 0 ] && grep -qxF NEW "$SALA_INBOX_HOLD_DIR/held-msg.txt" && ! grep -qxF OLD "$SALA_INBOX_HOLD_DIR/held-msg.txt" && ok "held_rename (files mode) moves the own files and the second board's hold" || bad "d6: rc=$rc"
reset; seed_hold second OLD api null; held_rename OLD NEW; rc=$?
[ "$rc" = 0 ] && [ "$(held second NEW)" = 2 ] && ok "held_rename with no hold folder moves the second board's hold" || bad "d7: rc=$rc new=$(held second NEW)"
reset; seed_hold second OLD api null; export FAKE_INBOX_FAIL=hold FAKE_INBOX_HOW=e500 FAKE_INBOX_FAIL_ON=second
held_rename OLD NEW; rc=$?
[ "$rc" = 1 ] && [ "$(held second OLD)" = 2 ] && ok "a board that cannot take the new name leaves the old hold and held_rename says so (1)" || bad "d8: rc=$rc old=$(held second OLD)"
reset; export SALA_INBOX_MODE=server; seed_hold '' OLD api null; seed_hold second OLD api null
held_rename OLD NEW; rc=$?
[ "$rc" = 0 ] && [ "$(held '' NEW)" = 2 ] && [ "$(held second NEW)" = 2 ] && [ "$(held '' OLD)" = 0 ] && [ "$(held second OLD)" = 0 ] && ok "server mode: held_rename moves the hold on every board" || bad "d9: rc=$rc"
reset; export SALA_INBOX_BOARDS=none; held_rename OLD NEW; rc=$?; [ "$rc" = 0 ] && ok "one board, no folder: held_rename does nothing, as before" || bad "d10: rc=$rc"

echo "== (e) retire_open_items asks every board"
# the real client answers another board's items only under the checkout's environment: a stub uv runs `run --project D --extra server python ARGS` as python3 with the driver, and a plain python3 call gets the real refusal text
mkdir -p "$T/bin"
cat > "$T/bin/uv" <<'EOF'
#!/bin/sh
[ "$1" = run ] || exit 64
shift; have_extra=0; have_project=0
while [ $# -gt 0 ]; do case $1 in
    --quiet|--frozen) shift ;;
    --project) have_project=1; shift 2 ;;
    --extra) [ "$2" = server ] && have_extra=1; shift 2 ;;
    python) shift; break ;;
    *) exit 64 ;;
esac; done
[ "$have_extra" = 1 ] && [ "$have_project" = 1 ] || exit 64
FAKE_INBOX_DRIVER=1 exec python3 "$@"
EOF
chmod +x "$T/bin/uv"; export PATH="$T/bin:$PATH"
export SALA_RETIRE_ITEMS_CMD=""   # the client's own call (SALA_STACKSHOT_CLIENT is the fake), the one that asks every board
item() { printf '[{"shown": "%s", "roles": ["mover"], "held": false}]\n' "$2" > "$FAKE_INBOX_DIR/${1:+boards/$1/}items.json"; }   # <board|''> <shown>
reset; retire_open_items "$NAME" "$U"; rc=$?
[ "$rc" = 0 ] && [ -z "$RETIRE_ITEMS" ] && ok "no item on either board: nothing moves" || bad "e0: rc=$rc items=$RETIRE_ITEMS"
reset; item second "second#5"
retire_open_items "$NAME" "$U"; rc=$?
[ "$rc" = 1 ] && [ "$RETIRE_ITEMS" = "second#5" ] && ok "an item only on the second board refuses the retire" || bad "e1: rc=$rc items=$RETIRE_ITEMS"
reset; item '' "own#2"; item second "second#5"
retire_open_items "$NAME"; rc=$?
[ "$rc" = 1 ] && [ "$RETIRE_ITEMS" = "own#2, second#5" ] && ok "items on both boards are both named" || bad "e2: rc=$rc items=$RETIRE_ITEMS"
reset; item second "second#5"; export FAKE_INBOX_FAIL=items FAKE_INBOX_HOW=e500 FAKE_INBOX_FAIL_ON=second
retire_open_items "$NAME"; rc=$?
[ "$rc" = 2 ] && grep -q "second" <<< "$RETIRE_ITEMS_WHY" && ok "a second board that cannot be asked is cannot-tell (2), naming the board" || bad "e3: rc=$rc why=$RETIRE_ITEMS_WHY"
reset; export SALA_INBOX_BOARDS="bad name!"
retire_open_items "$NAME"; rc=$?
[ "$rc" = 2 ] && ok "a board list that cannot be read is cannot-tell (2)" || bad "e4: rc=$rc"
reset; export SALA_INBOX_BOARDS=none; item second "second#5"
retire_open_items "$NAME"; rc=$?
[ "$rc" = 0 ] && ! grep -q -- "--board" "$CALLS" && ok "one board: no --board anywhere, as before" || bad "e5: rc=$rc"
reset; item '' "own#2"; item second "second#5"; SALA_STACKSHOT_UV=/nonexistent/uv retire_open_items "$NAME"; rc=$?
[ "$rc" = 2 ] && grep -q "second" <<< "$RETIRE_ITEMS_WHY" && ok "no way to run the client with its driver: another board is cannot-tell (2), never read as none" || bad "e5b: rc=$rc why=$RETIRE_ITEMS_WHY"
export SALA_RETIRE_ITEMS_CMD=""
# a custom command (SALA_RETIRE_ITEMS_CMD) is asked once, as before: no board list, no --board; the stub takes no --board and the board list cannot be read
cat > "$T/stub-items.sh" <<'EOF'
#!/bin/sh
for a in "$@"; do [ "$a" != --board ] || { echo "stub takes no --board" >&2; exit 9; }; done
cat "$STUB_ITEMS_FILE"
EOF
export SALA_RETIRE_ITEMS_CMD="sh $T/stub-items.sh" STUB_ITEMS_FILE="$T/stub-items.json"
reset; export SALA_INBOX_BOARDS="bad name!"; echo '{"items": []}' > "$STUB_ITEMS_FILE"
retire_open_items "$NAME" "$U"; rc=$?
[ "$rc" = 0 ] && [ -z "$RETIRE_ITEMS" ] && ok "a custom command, no item: none (0), though the board list cannot be read" || bad "e6: rc=$rc why=$RETIRE_ITEMS_WHY"
reset; export SALA_INBOX_BOARDS="bad name!"; echo '{"items": [{"shown": "own#7", "roles": ["mover"], "held": false}]}' > "$STUB_ITEMS_FILE"
retire_open_items "$NAME" "$U"; rc=$?
[ "$rc" = 1 ] && [ "$RETIRE_ITEMS" = "own#7" ] && ok "a custom command, an open item: some (1), no --board appended" || bad "e7: rc=$rc items=$RETIRE_ITEMS why=$RETIRE_ITEMS_WHY"
reset; echo '{"items": []}' > "$STUB_ITEMS_FILE"
retire_open_items "$NAME" "$U"; rc=$?
[ "$rc" = 0 ] && ok "a custom command with a readable second board: still no --board (the stub would refuse it)" || bad "e8: rc=$rc why=$RETIRE_ITEMS_WHY"
export SALA_RETIRE_ITEMS_CMD=""

echo "== (f) the pause note names a line waiting on another board"
reset; export SALA_STACKSHOT_INBOX="$T/ownbox"; mkdir -p "$SALA_STACKSHOT_INBOX/hub" "$SALA_STACKSHOT_INBOX/msg"; line second hub
out=$(pause_inbox_lines "$NAME" "$U")
[ "$out" = "$(printf 'inboxother\thub')" ] && ok "files mode: a line only on the second board is reported by its kind" || bad "f1: [$out]"
note=$(PAUSE_CUT=0 pause_note_text "test" 1000000 60 <<< "$out")
grep -q "another board" <<< "$note" && ok "the note says a line was also waiting on another board" || bad "f2: $note"
reset; export SALA_STACKSHOT_INBOX="$T/ownbox"
out=$(pause_inbox_lines "$NAME" "$U"); [ -z "$out" ] && ok "nothing on any board: no line" || bad "f3: [$out]"
reset; export SALA_STACKSHOT_INBOX="$T/ownbox"; line second hub; export FAKE_INBOX_FAIL=waiting FAKE_INBOX_HOW=e500
out=$(pause_inbox_lines "$NAME" "$U"); [ -z "$out" ] && ok "a board that cannot be asked adds nothing to the note" || bad "f4: [$out]"
unset SALA_STACKSHOT_INBOX

echo "== (g) the want list is read from every board"
BGPY='import os, sys
sys.path.insert(0, os.path.join(sys.argv[1], "lib"))
import bgagents as B
class L:
    def say(self, a, t): print("LOG", a, t)
cfg = {"list_cmd": ["python3", sys.argv[2], "background-wanted"], "boards_cmd": ["python3", "-I", "-S", sys.argv[1] + "/lib/inboxhold.py", "boards"] if sys.argv[3] == "1" else []}
rows = B.read_list(cfg, L())
print("ROWS", "none" if rows is None else ";".join(" ".join(r) for r in rows))'
want() { printf '%s\n' "$2" >> "$FAKE_INBOX_DIR/${1:+boards/$1/}wanted.txt"; }   # <board|''> <line>
bgrun() { SALA_INBOX_CLIENT=$FC python3 -I -S -c "$BGPY" "$ROOT" "$FC" "${1:-1}" 2>&1; }
reset; want '' "a/alpha alp front-a"; want second "a/beta bet front-b"
r=$(bgrun); grep -q "ROWS a/alpha alp front-a;a/beta bet front-b" <<< "$r" && ok "a project wanted only on the second board is on the list" || bad "g1: $r"
reset; want '' "a/alpha alp front-a"; want second "a/alpha alp front-a"
r=$(bgrun); grep -q "ROWS a/alpha alp front-a$" <<< "$r" && ok "the same project on two boards is listed once" || bad "g2: $r"
reset; want '' "a/alpha alp front-a"; want second "a/beta bet front-b"
r=$(bgrun 0); grep -q "ROWS a/alpha alp front-a$" <<< "$r" && ok "no boards command: the own list only, as before" || bad "g3: $r"
reset; want '' "a/alpha alp front-a"; export SALA_INBOX_BOARDS="bad name!"
r=$(bgrun); grep -q "ROWS none" <<< "$r" && grep -q "LOG skip" <<< "$r" && ok "a board list that cannot be read is a list not read (ledger untouched)" || bad "g4: $r"
reset; want '' "a/alpha alp front-a"; export SALA_INBOX_BOARDS=second
cat > "$T/failing-client.py" <<'PYEOF'
import sys
sys.exit(1 if "--board" in sys.argv else 0)
PYEOF
r=$(SALA_INBOX_CLIENT=$FC python3 -I -S -c "$BGPY" "$ROOT" "$T/failing-client.py" 1 2>&1); grep -q "ROWS none" <<< "$r" && ok "a board whose list call fails is a list not read" || bad "g5: $r"

echo "== (h) staged: the sleeper wakes for a line that is only on the second board, and does not sleep while it waits"
export SALA_SLEEP_DIR="$T/sleep" SALA_SIDECAR="$T/sidecar.tsv" SALA_INBOX_MODE=server; mkdir -p "$SALA_SLEEP_DIR"
printf '2026-11-23T00:00:00Z %s\n' "$NAME" > "$SALA_SLEEP_DIR/$U"; printf '%s\t%s\n' "$NAME" "$U" > "$SALA_SIDECAR"
reset; export SALA_INBOX_MODE=server
r=$(wake_candidates); [ -z "$r" ] && ok "asleep, nothing on either board: stays asleep" || bad "h0: $r"
line second msg
r=$(wake_candidates); [ "$r" = "$(printf '%s\t%s\t%s' "$NAME" "$U" msg)" ] && ok "the line on the second board wakes it" || bad "h1: $r"
inbox_line_waiting "$NAME" "$U"; rc=$?
[ "$rc" = 0 ] && [ "$INBOX_WAIT_KIND" = msg ] && ok "and the pre-sleep check says a line waits, so it would not go back to sleep" || bad "h2: rc=$rc kind=$INBOX_WAIT_KIND"
rm -f "$FAKE_INBOX_DIR/boards/second/inbox/msg/n1.json"
inbox_line_waiting "$NAME" "$U"; rc=$?; [ "$rc" = 1 ] && ok "the line gone: it may sleep" || bad "h3: rc=$rc"

[ "$fail" = 0 ] && echo "PASS" || { echo "FAIL"; exit 1; }
