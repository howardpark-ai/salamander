#!/usr/bin/env bash
# The pane-map ledger (after a reboot brought back only some of the sessions): only honored paths change it,
# absence never removes a row, an observation may only follow a conversation switch; `adopt`; the freeze; the reboot dry
# run's freeze; `sala restore`; the migration of the 3-column map to the XDG state dir. Compare and restore at the end of a
# recycle and of a reboot, and the map gaps of 2026-10-08 (a rename never adds a row, a follow never duplicates a
# conversation, the fleet's tmux server only, retire of an orphan row, no archive by a shared conversation id) are
# tests/ledger-recycle.sh, split out so the two run side by side. Isolated HOME, a private tmux socket, the compiled fake
# claude (tests/fake-claude.c); every Slack post lands in a file.
# Usage: bash tests/ledger.sh   (exit 0 = pass; ~50 s, much of it spawn's own waits)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX_PANE XDG_STATE_HOME   # never a pane of the real server; the default state path is what is under test
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # short timings, ok/bad/waitfor, tmux_socket_rm
lib_r common.sh; export LIB_COMMON=$LIB_FILE
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null
as_op_unit   # the guarded verbs this suite runs itself stand for the queue's runner (tests/lib.sh, 5)
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects" "$HOME/.local/bin" "$HOME/.local/share/tmux/resurrect" "$HOME/work-a" "$HOME/work-b" "$HOME/work-c" "$HOME/work-m"
touch "$HOME/.claude/salamander-rc.stopped"      # no Remote Control server in the sandbox
fake_claude "$HOME/.local/bin/claude" || { rm -rf "$HOME"; exit 1; }   # the temp HOME goes with this exit (an EXIT trap may not exist yet here)
export PATH="$HOME/.local/bin:$PATH"; export FAKE_LOG="$HOME/fake.log"
POSTS="$HOME/posts.txt"; export SALA_NOTIFY_CMD="cat >> $POSTS"   # no post leaves the box
export SALA_AUTO_UPDATE=off SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT"
export SALA_SESSIONS=off   # the sala-test-* sessions spawned bare here are tagged, so throwaways to the registry rule (common.sh no_restore_p); its cases turn the registry on
SALA="$ROOT/bin/salamander"; SOCK="sala-ledger-$$"; T="tmux -L $SOCK -f /dev/null"
unset TMUX; export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"   # this server stands in for the fleet's (common.sh, on_fleet_server)
cleanup() {  # drivers and retry workers the tests may have left, the tmux server (its panes take the fakes with it), the HOME
    local f p
    for f in "$HOME"/.claude/salamander-retry*.pid; do [ -s "$f" ] && kill "$(<"$f")" 2>/dev/null; done
    [ -n "${DRIVER:-}" ] && kill -TERM -- -"$DRIVER" 2>/dev/null
    [ -n "${DPID:-}" ] && kill "$DPID" 2>/dev/null   # the decoy revive of the busy_elsewhere case
    $T kill-server 2>/dev/null; env -u 'BASH_FUNC_tmux%%' tmux -L "$SOCK-probe" kill-server 2>/dev/null; tmux_socket_rm; tmux_socket_rm "$SOCK-probe"; sleep 1
    for p in $(pgrep -x claude); do [ "$HOME/.local/bin/claude" -ef "/proc/$p/exe" ] && kill -9 "$p" 2>/dev/null; done   # only our fakes
    rm -rf "$HOME" 2>/dev/null; true
}; trap cleanup EXIT
UM=aaaaaaaa-0000-4000-8000-00000000000a UM2=aaaaaaaa-0000-4000-8000-00000000000b UA=bbbbbbbb-0000-4000-8000-000000000001
UB=cccccccc-0000-4000-8000-000000000002 UC=dddddddd-0000-4000-8000-000000000003 UX=eeeeeeee-0000-4000-8000-000000000004
row() { awk -F'\t' -v s="$1" '$1==s' "$MAP" 2>/dev/null; }            # the session's row
logn() { grep -c "	$1	$2	" "$LOG" 2>/dev/null || true; }           # ledger-log lines for op + session
regfile() { echo "$HOME/.claude/sessions/$(claude_pid_under "$(tmux display -p -t "$1" '#{pane_pid}')").json"; }
hand() { $T new-session -d -s "$1" -c "$3" -e FAKE_SESSION_ID="$2" -e FAKE_NAME="$1" -e FAKE_LOG="$FAKE_LOG"; $T send-keys -t "$1" 'claude' Enter; }
spawn() { $T set-environment -g FAKE_SESSION_ID "$2"; $T set-environment -g FAKE_NAME "$1"; $T set-environment -g FAKE_LOG "$FAKE_LOG"; "$SALA" spawn "$1" --cwd "$3" 2>&1; }

echo "== setup: a session made by hand (the watch tests' session), then the library"
hand sala-test-m "$UM" "$HOME/work-m"; fake_up sala-test-m
. "$LIB_COMMON"; MAP="$SALA_SIDECAR"; LOG="$SALA_LEDGER_LOG"
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux   # literal socket: the children run set -u
pane_claude() { claude_pid_under "$(tmux display -p -t "$1" '#{pane_pid}' 2>/dev/null)"; }   # <session> → its claude's pid
kill_wait() {  # <session>… — kill each tmux session and wait until the claude it ran is gone
    local s c; for s in "$@"; do c=$(pane_claude "$s"); tmux kill-session -t "=$s"; [ -n "$c" ] && waitfor "! kill -0 $c 2>/dev/null" 20; done; return 0; }
relaunch_on() {  # <session> <uuid> — /exit the fake claude in <session>, then `claude --resume <uuid>` there; waits for each step
    local s="$1" u="$2" c; c=$(pane_claude "$s")
    tmux send-keys -t "$s" '/exit' Enter; waitfor "! kill -0 $c 2>/dev/null" 20
    tmux send-keys -t "$s" "claude --resume $u" Enter
    waitfor "[ \"\$(registry_field \"\$(pane_claude $s)\" sessionId 2>/dev/null)\" = $u ]" 20; }
[ -n "$(claude_pid_under "$(tmux display -p -t sala-test-m '#{pane_pid}')")" ] && ok "the fake claude is up in sala-test-m" || { echo "no fake claude under sala-test-m"; exit 1; }

echo "== migration: a 3-column map at the old path → 4 columns in the state dir, a symlink behind, map-history/ along"
H1="$HOME"; H2="$HOME/home2"; OLD2="$H2/.local/share/tmux/resurrect"; NEW2="$H2/.local/state/salamander"   # a second HOME sharing the live registry
mkdir -p "$H2/.claude" "$OLD2/map-history"; ln -s "$H1/.claude/sessions" "$H2/.claude/sessions"
printf 'sala-test-m\t%s\tsala-test-m\nsala-test-dead\t%s\tdead\n' "$UM" "$UX" > "$OLD2/claude-pane-map.tsv"
printf 'sala-test-old\t%s\told\n' "$UX" > "$OLD2/map-history/claude-pane-map.20250101T000000.tsv"
( export HOME="$H2"; unset SALA_SIDECAR SALA_RESURRECT_DIR SALA_LOG_DIR SALA_RESURRECT_SAVE SALA_INBOX_HOLD_DIR; fail=0
  . "$LIB_COMMON"; MAP="$SALA_SIDECAR"; LOG="$SALA_LEDGER_LOG"     # the end of common.sh runs ledger_migrate
  [ "$MAP" = "$NEW2/pane-map.tsv" ] && ok "SALA_SIDECAR defaults to the state dir" || bad "SALA_SIDECAR=$MAP"
  [ -f "$MAP" ] && [ ! -L "$MAP" ] && ok "the map is at the new path" || bad "no map at $MAP"
  [ "$(readlink "$OLD2/claude-pane-map.tsv")" = "$MAP" ] && ok "a symlink stays at the old path" || bad "old path: $(ls -l "$OLD2")"
  [ "$(row sala-test-m)" = "sala-test-m	$UM	sala-test-m	$H1/work-m" ] && ok "a live session's row gets its cwd from the registry" || bad "row: '$(row sala-test-m)'"
  [ "$(row sala-test-dead)" = "sala-test-dead	$UX	dead	$H2" ] && ok "a dead one gets \$HOME" || bad "row: '$(row sala-test-dead)'"
  [ "$(wc -l < "$MAP")" = 2 ] && ok "no row lost" || bad "map: $(<"$MAP")"
  [ -f "$NEW2/map-history/claude-pane-map.20250101T000000.tsv" ] && [ ! -e "$OLD2/map-history" ] && ok "map-history/ moved along" || bad "history: $(ls -R "$H2/.local" 2>/dev/null)"
  h=$(ls "$NEW2"/map-history/pane-map.*.tsv 2>/dev/null | head -1); [ -n "$h" ] && awk -F'\t' 'NF!=3 {bad=1} END {exit bad}' "$h" && ok "the 3-column map was kept in map-history/ before the fill" || bad "no 3-column copy: $(ls "$NEW2/map-history")"
  [ "$(logn migrate -)" = 2 ] && grep -q "	migrate	-	$OLD2/claude-pane-map.tsv → $MAP (2 rows, a symlink left at the old path, map-history/ with it)	" "$LOG" \
      && grep -q "	migrate	-	2 row(s) without a cwd → filled in: 1 from a live session, 1 with $H2	" "$LOG" && ok "two ledger-log lines: the move, the fill" || bad "log: $(<"$LOG")"
  # shellcheck source=/dev/null
  cp "$MAP" "$H2/before"; . "$LIB_COMMON"
  same_file "$MAP" "$H2/before" && [ "$(logn migrate -)" = 2 ] && ok "sourcing again changes nothing (done once)" || bad "a second source changed the map or logged again: $(tail -2 "$LOG")"
  ledger_write add sala-test-n "$UC" sala-test-n "$H2" >/dev/null 2>&1
  [ "$(wc -l < "$OLD2/claude-pane-map.tsv")" = 3 ] && ok "a write lands at the new path and shows through the symlink" || bad "old path after a write: $(<"$OLD2/claude-pane-map.tsv")"
  [ "$fail" = 0 ] ) || fail=1
[ ! -e "$MAP" ] && [ ! -e "$HOME/.local/share/tmux/resurrect/claude-pane-map.tsv" ] && ok "the sandbox's own HOME, with no old map, got nothing (the ledger starts empty)" || bad "something made a map in the main HOME: $(ls -la "$HOME/.local/share/tmux/resurrect" "$(dirname "$MAP")" 2>/dev/null)"

echo "== a session whose spawn is still landing its row is not reported as unmapped (the spawn window)"
# sala-test-m has a live claude and no row. Young (SALA_UNMAPPED_YOUNG large) or a spawn operation in flight: no post, no state key, so
# the next tick looks again; past the window (0) one post, once, with no `run:` line; a row that lands between the first read of the
# map and the post (a tmux shim writes it while the in-flight check asks for the session's age) stops the post.
WSTATE="$HOME/.claude/salamander-watch.state"; WLOGF="$HOME/.claude/salamander-watch.log"
wtick() { env "$@" "$SALA" watch >/dev/null 2>&1; }          # [VAR=value…] → one watch tick
nposts() { grep -c 'sala-test-m is not in the pane map' "$POSTS" 2>/dev/null || true; }
ukey() { grep -c '^unmapped\.' "$WSTATE" 2>/dev/null || true; }
ulog() { grep -c "unmapped: 'sala-test-m'" "$WLOGF" 2>/dev/null || true; }
reset_unmapped() { : > "$POSTS"; [ -e "$WSTATE" ] && sed -i '/^unmapped\./d' "$WSTATE"; rm -f "$SALA_STATE_DIR"/ops/unmapped-*.op; return 0; }
reset_unmapped; ulog0=$(ulog)
wtick SALA_UNMAPPED_YOUNG=3600
[ "$(nposts)" = 0 ] && [ "$(ukey)" = 0 ] && [ "$(ulog)" = "$ulog0" ] && ok "a young session with no row: no post, no state key, no log line" || bad "young: posts=$(nposts) keys=$(ukey) log=$(tail -2 "$WLOGF")"
wtick SALA_UNMAPPED_YOUNG=3600
[ "$(nposts)" = 0 ] && [ "$(ukey)" = 0 ] && ok "and still none on the next tick (it is looked at again, not remembered)" || bad "young, second tick: posts=$(nposts) keys=$(ukey)"
mkdir -p "$SALA_STATE_DIR/ops"
for st in queued running waiting; do
    printf 'id=unmapped-1\nverb=spawn\narg=sala-test-m\narg=--project\narg=projects/foo\nstate=%s\n' "$st" > "$SALA_STATE_DIR/ops/unmapped-1.op"
    wtick SALA_UNMAPPED_YOUNG=0
    [ "$(nposts)" = 0 ] && [ "$(ukey)" = 0 ] && ok "an old session with a $st spawn operation for its name: no post, no state key" || bad "$st marker: posts=$(nposts) keys=$(ukey) marker=$(<"$SALA_STATE_DIR/ops/unmapped-1.op")"
done
rm -f "$SALA_STATE_DIR/ops/unmapped-1.op"
printf 'id=unmapped-2\nverb=spawn\narg=sala-test-other\nstate=running\n' > "$SALA_STATE_DIR/ops/unmapped-2.op"
spawn_in_flight sala-test-m "=sala-test-m:" 0 && bad "a spawn operation for another name counted for sala-test-m" || ok "a spawn operation for another name does not count (the marker is exact)"
rm -f "$SALA_STATE_DIR"/ops/unmapped-*.op
wtick SALA_UNMAPPED_YOUNG=0
[ "$(nposts)" = 1 ] && [ "$(ukey)" = 1 ] && [ "$(ulog)" = $((ulog0 + 1)) ] && ok "past the window, no spawn in flight: exactly one post, the key set, the log line kept" || bad "past the window: posts=$(nposts) keys=$(ukey) log=$(tail -2 "$WLOGF")"
grep -q 'a sala session adopts it if it is meant to stay' "$POSTS" && ! grep -q 'run:' "$POSTS" && ! grep -q 'sala adopt' "$POSTS" && ok "the post names who acts and gives the owner no command" || bad "post text: $(slurp "$POSTS")"
grep -q 'a live session with no pane-map row: a reboot or recycle could not bring it back' "$POSTS" && ! grep -q 'did not spawn' "$POSTS" && ok "the post says only what is known: no pane-map row, never that sala did not spawn it" || bad "post wording: $(slurp "$POSTS")"
wtick SALA_UNMAPPED_YOUNG=0
[ "$(nposts)" = 1 ] && ok "reported once: the next tick posts nothing more" || bad "second tick: posts=$(nposts)"
reset_unmapped; ulog0=$(ulog)
eval "tmux() { case \"\$*\" in *'#{session_created}'*) [ -e '$HOME/land-row' ] && printf 'sala-test-m\\t%s\\tsala-test-m\\t%s\\n' '$UM' '$HOME/work-m' >> '$MAP';; esac; command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux
: > "$HOME/land-row"
wtick SALA_UNMAPPED_YOUNG=0; rm -f "$HOME/land-row"
[ "$(nposts)" = 0 ] && [ "$(ukey)" = 0 ] && [ "$(ulog)" = "$ulog0" ] && [ -n "$(row sala-test-m)" ] && ok "the row lands between the read and the post: nothing posted, nothing set" || bad "row landed mid-tick: posts=$(nposts) keys=$(ukey) row=$(row sala-test-m) log=$(tail -2 "$WLOGF")"
wtick SALA_UNMAPPED_YOUNG=0
[ "$(nposts)" = 0 ] && [ "$(ukey)" = 0 ] && ok "a session with a row: nothing" || bad "mapped session: posts=$(nposts) keys=$(ukey)"
grep -v '^sala-test-m	' "$MAP" > "$MAP.tmp"; mv -f "$MAP.tmp" "$MAP"
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux   # the plain one again
[ -z "$(row sala-test-m)" ] && reset_unmapped && ok "the row removed again for the cases below" || bad "row still there: $(row sala-test-m)"

echo "== an unmapped live session: watch reports it (once), never adds it"
# busy_elsewhere counts only this instance's revive (2026-10-08 flake: another suite's or the fleet's revive on the box
# made this watch skip its run): a decoy revive under another HOME stays alive through this case. No /proc environ:
# the check is machine-wide by design, so no decoy.
DECOY="$HOME/decoy/bin/salamander"; mkdir -p "${DECOY%/*}"; printf '#!/usr/bin/env bash\nwhile sleep 1; do :; done\n' > "$DECOY"
decoy() {  # <HOME> → a long-running `bash …/bin/salamander revive --only x` with that HOME; its pid in DPID
    HOME="$1" bash "$DECOY" revive --only x </dev/null >/dev/null 2>&1 & DPID=$!
    local i; for i in $(seq 30); do pgrep -f "$DECOY revive" >/dev/null && return 0; sleep 0.1; done; return 1
}
undecoy() { kill "$DPID" 2>/dev/null; wait "$DPID" 2>/dev/null; DPID=""; }
PROC_ENV=0; [ -r "/proc/$$/environ" ] && PROC_ENV=1
if [ "$PROC_ENV" = 1 ]; then decoy "$HOME/elsewhere" && ok "a decoy revive runs under another HOME" || bad "the decoy did not start"; fi
SALA_UNMAPPED_YOUNG=0 "$SALA" watch >/dev/null 2>&1; rc=$?   # past the spawn window: the session was made by hand
[ -n "${DPID:-}" ] && undecoy
[ "$rc" = 0 ] && ok "watch ran (rc 0)" || bad "watch rc=$rc: $(tail -3 "$HOME/.claude/salamander-watch.log" 2>/dev/null)"
[ "$(grep -c 'sala-test-m is not in the pane map' "$POSTS" 2>/dev/null)" = 1 ] && ok "one post: sala-test-m is not in the pane map" || bad "posts: $(slurp "$POSTS")"
[ -z "$(row sala-test-m)" ] && ok "watch did not add the row" || bad "watch added a row: $(row sala-test-m)"
if [ "$PROC_ENV" = 1 ]; then
    n=$(grep -c 'skip: a resurrect restore or a salamander revive is running' "$HOME/.claude/salamander-watch.log")
    decoy "$HOME" || bad "the same-HOME decoy did not start"
    SALA_UNMAPPED_YOUNG=0 "$SALA" watch >/dev/null 2>&1; undecoy
    [ "$(grep -c 'skip: a resurrect restore or a salamander revive is running' "$HOME/.claude/salamander-watch.log")" = $((n + 1)) ] \
        && ok "a revive under this HOME still makes watch skip its run" || bad "watch did not skip for this HOME's revive: $(tail -3 "$HOME/.claude/salamander-watch.log")"
else ok "no /proc environ: busy_elsewhere stays machine-wide (the same-HOME check needs /proc)"; fi

echo "== adopt: the honored path for a hand-made session"
out=$("$SALA" adopt sala-test-m 2>&1); echo "$out" | sed 's/^/    /'
[ "$(row sala-test-m)" = "sala-test-m	$UM	sala-test-m	$HOME/work-m" ] && ok "row: session, uuid, name, cwd (from the process)" || bad "row: '$(row sala-test-m)'"
[ "$(logn adopt sala-test-m)" = 1 ] && grep -q "	adopt	sala-test-m	— → $UM (sala-test-m, $HOME/work-m)	" "$LOG" && ok "one ledger-log line: adopt, — → uuid (name, cwd)" || bad "log: $(<"$LOG")"
out=$("$SALA" adopt sala-test-m 2>&1); echo "$out" | grep -q 'already in the pane map' && [ "$(logn adopt sala-test-m)" = 1 ] && ok "adopting it again changes nothing" || bad "second adopt: $out"
"$SALA" watch >/dev/null 2>&1; grep -q '^unmapped\.' "$HOME/.claude/salamander-watch.state" && bad "watch kept the unmapped key" || ok "watch dropped its unmapped key once the session was mapped"

echo "== spawn adds exactly its row"
out=$(spawn sala-test-a "$UA" "$HOME/work-a"); echo "$out" | grep -E '^✅|⚠' | sed 's/^/    /'
[ "$(row sala-test-a)" = "sala-test-a	$UA	sala-test-a	$HOME/work-a" ] && ok "row for sala-test-a" || bad "row: '$(row sala-test-a)' / $out"
[ "$(wc -l < "$MAP")" = 2 ] && [ "$(logn add sala-test-a)" = 1 ] && ok "two rows, one add line" || bad "map: $(<"$MAP") / log: $(<"$LOG")"
out=$(spawn sala-test-b "$UB" "$HOME/work-b"); [ "$(row sala-test-b)" = "sala-test-b	$UB	sala-test-b	$HOME/work-b" ] && ok "row for sala-test-b" || bad "row: '$(row sala-test-b)' / $out"
out=$(spawn sala-test-c "$UC" "$HOME/work-c"); [ "$(row sala-test-c)" = "sala-test-c	$UC	sala-test-c	$HOME/work-c" ] && ok "row for sala-test-c" || bad "row: '$(row sala-test-c)' / $out"
[ "$(wc -l < "$MAP")" = 4 ] && ok "four rows" || bad "map: $(<"$MAP")"

echo "== rename changes exactly its row (the pane already /renamed by hand, so nothing is typed)"
python3 - "$(regfile sala-test-a)" <<'PY'
import json, sys; p = sys.argv[1]; d = json.load(open(p)); d["name"] = "sala-test-a2"; json.dump(d, open(p, "w"))
PY
out=$(SALA_SESSION_URL='https://sala.example.test/s/{name}' "$SALA" rename sala-test-a sala-test-a2 2>&1); echo "$out" | grep -E '^✅|^⚠|^✗' | sed 's/^/    /'
# Tue Oct 13th 2026: the notice gives the session's web UI link under its new name, the one the heartbeat publishes
echo "$out" | grep -qx "✅ 'sala-test-a' is now 'sala-test-a2' · https://sala.example.test/s/sala-test-a2" && ok "the notice prints the web UI's link for the new name" || bad "rename notice: $(echo "$out" | grep -E '^✅|^⚠' | tail -1)"
[ "$(row sala-test-a2)" = "sala-test-a2	$UA	sala-test-a2	$HOME/work-a" ] && [ -z "$(row sala-test-a)" ] && ok "row renamed, name column too" || bad "rows: $(<"$MAP")"
[ "$(logn rename sala-test-a)" = 1 ] && grep -q "	rename	sala-test-a	sala-test-a → sala-test-a2	" "$LOG" && ok "one log line: rename, old → new" || bad "log: $(<"$LOG")"
[ "$(wc -l < "$MAP")" = 4 ] && [ "$(row sala-test-b)" = "sala-test-b	$UB	sala-test-b	$HOME/work-b" ] && ok "the other rows untouched" || bad "map: $(<"$MAP")"

echo "== retire is the only path that drops a row"
out=$("$SALA" retire sala-test-c --keep-web 2>&1); echo "$out" | grep -E "pane map|retired" | sed 's/^/    /'
[ -z "$(row sala-test-c)" ] && [ "$(wc -l < "$MAP")" = 3 ] && ok "row gone, three left" || bad "map: $(<"$MAP")"
[ "$(logn retire sala-test-c)" = 1 ] && grep -q "	retire	sala-test-c	$UC (sala-test-c, $HOME/work-c) → —	" "$LOG" && ok "one log line: retire, uuid → —" || bad "log: $(<"$LOG")"
tmux has-session -t =sala-test-c 2>/dev/null && bad "tmux session sala-test-c still there" || ok "tmux session gone"

echo "== absence never removes a row: a killed claude, a killed tmux session"
cp "$MAP" "$HOME/map.before"
c=$(pane_claude sala-test-a2); kill -9 "$c"; waitfor "! kill -0 $c 2>/dev/null" 20
out=$("$SALA" revive --save-map 2>&1); same_file "$MAP" "$HOME/map.before" && ok "claude killed in sala-test-a2 → --save-map keeps the map ($out)" || bad "map changed after the kill: $(<"$MAP")"
kill_wait sala-test-b
out=$("$SALA" revive --save-map 2>&1); same_file "$MAP" "$HOME/map.before" && ok "tmux session sala-test-b killed → --save-map keeps the map ($out)" || bad "map changed after kill-session: $(<"$MAP")"
nlog=$(wc -l < "$LOG"); [ "$nlog" = 6 ] && ok "no ledger-log line for either (still adopt, add ×3, rename, retire = $nlog)" || bad "log has $nlog lines: $(<"$LOG")"

echo "== an unmapped live session is never added by a save"
hand sala-test-h "$UX" "$HOME"; fake_up sala-test-h
out=$("$SALA" revive --save-map 2>&1); [ -z "$(row sala-test-h)" ] && echo "$out" | grep -q '3 row(s), 2 live pane(s) seen, 0 followed' && ok "--save-map: $out" || bad "save-map: $out / $(<"$MAP")"

echo "== a conversation switch in a live pane: the row follows the live process"
relaunch_on sala-test-m "$UM2"
[ "$(registry_field "$(claude_pid_under "$(tmux display -p -t sala-test-m '#{pane_pid}')")" sessionId)" = "$UM2" ] || bad "the fake did not come back on $UM2"
out=$("$SALA" revive --save-map 2>&1); echo "    $out"
[ "$(row sala-test-m)" = "sala-test-m	$UM2	sala-test-m	$HOME/work-m" ] && ok "row follows: $UM → $UM2 (name and cwd kept)" || bad "row: '$(row sala-test-m)'"
[ "$(logn follow sala-test-m)" = 1 ] && grep -q "	follow	sala-test-m	$UM → $UM2	" "$LOG" && ok "one log line: follow, old uuid → new uuid" || bad "log: $(<"$LOG")"
out=$("$SALA" revive --save-map 2>&1); [ "$(logn follow sala-test-m)" = 1 ] && ok "a second save follows nothing (no change, no line)" || bad "followed again: $(<"$LOG")"
ls "$SALA_LEDGER_HISTORY"/pane-map.*.tsv >/dev/null 2>&1 && ok "map-history keeps the previous maps ($(ls "$SALA_LEDGER_HISTORY" | wc -l) copies)" || bad "no map-history copies"

echo "== freeze: no add, rename, retire or adopt; a follow waits; lifted → applied"
ledger_freeze recycle $$ && ok "froze the map (owner $$)" || bad "ledger_freeze failed"
[ -s "$SALA_LEDGER_FREEZE" ] && same_file "$SALA_LEDGER_FROZEN" "$MAP" && ok "freeze file + a roster copy equal to the map" || bad "freeze files: $(ls "${MAP%.tsv}"* 2>/dev/null)"
grep -q '^reason=recycle$' "$SALA_LEDGER_FREEZE" && grep -q "^owner_pid=$$\$" "$SALA_LEDGER_FREEZE" && grep -q "^boot_id=$(boot_id)\$" "$SALA_LEDGER_FREEZE" && grep -q '^time=[0-9]' "$SALA_LEDGER_FREEZE" && ok "header: owner pid, boot id, reason, time" || bad "header: $(<"$SALA_LEDGER_FREEZE")"
out=$("$SALA" spawn sala-test-z --cwd "$HOME" 2>&1); rc=$?
[ "$rc" != 0 ] && echo "$out" | grep -q 'frozen' && ! tmux has-session -t =sala-test-z 2>/dev/null && ok "spawn refused up front, no session made" || bad "spawn under freeze: rc=$rc $out"
out=$("$SALA" adopt sala-test-h 2>&1); rc=$?; [ "$rc" != 0 ] && echo "$out" | grep -q frozen && [ -z "$(row sala-test-h)" ] && ok "adopt refused" || bad "adopt under freeze: $out"
out=$("$SALA" retire sala-test-h --keep-web 2>&1); rc=$?; [ "$rc" != 0 ] && tmux has-session -t =sala-test-h 2>/dev/null && ok "retire refused, the session untouched" || bad "retire under freeze: rc=$rc $out"
out=$("$SALA" rename sala-test-h sala-test-h2 2>&1); rc=$?; [ "$rc" != 0 ] && echo "$out" | grep -q frozen && tmux has-session -t =sala-test-h 2>/dev/null && ok "rename refused" || bad "rename under freeze: rc=$rc $out"
ledger_write add sala-test-z "$UX" 2>/dev/null; rc=$?
[ "$rc" = 2 ] && [ -z "$(row sala-test-z)" ] && grep -q "	refused(add)	sala-test-z	" "$LOG" && ok "a direct add is refused (rc 2) with a log line" || bad "direct add under freeze: rc=$rc log: $(tail -1 "$LOG")"
relaunch_on sala-test-m "$UM"
out=$("$SALA" revive --save-map 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(row sala-test-m | cut -f2)" = "$UM2" ] && grep -q "^sala-test-m	$UM	" "$SALA_LEDGER_DEFERRED" && grep -q "	deferred(follow)	sala-test-m	" "$LOG" && ok "a conversation switch meanwhile: the follow is deferred, the row unchanged ($out)" || bad "deferred follow: rc=$rc row=$(row sala-test-m) deferred=$(slurp "$SALA_LEDGER_DEFERRED")"
ledger_unfreeze test && ok "unfroze" || bad "ledger_unfreeze failed"
[ ! -e "$SALA_LEDGER_FREEZE" ] && [ ! -e "$SALA_LEDGER_DEFERRED" ] && [ "$(row sala-test-m | cut -f2)" = "$UM" ] && ok "freeze gone, the deferred follow applied ($UM2 → $UM)" || bad "after the unfreeze: row=$(row sala-test-m)"
grep -q "	unfreeze	-	.*1 deferred follow(s) applied" "$LOG" && [ "$(logn follow sala-test-m)" = 2 ] && ok "log: freeze, unfreeze and the applied follow" || bad "log: $(tail -4 "$LOG")"
ledger_unfreeze again; [ "$(grep -c '	unfreeze	' "$LOG")" = 1 ] && ok "unfreezing an open map does nothing" || bad "a second unfreeze logged a line"

echo "== a stale freeze (owner dead on this boot) is cleared by watch"
sleep 0.2 & dead=$!; wait $dead
ledger_freeze recycle "$dead" && [ -s "$SALA_LEDGER_FREEZE" ] && ok "a freeze owned by dead pid $dead" || bad "could not write the stale freeze"
ledger_freeze_stale && ok "ledger_freeze_stale says so" || bad "ledger_freeze_stale missed it"
"$SALA" watch >/dev/null 2>&1
[ ! -e "$SALA_LEDGER_FREEZE" ] && ok "watch cleared it" || bad "stale freeze still there: $(<"$SALA_LEDGER_FREEZE")"
ledger_freeze recycle $$ >/dev/null; ledger_freeze_stale && bad "a live freeze read as stale" || ok "a live freeze (owner alive) is not stale"
"$SALA" watch >/dev/null 2>&1; [ -s "$SALA_LEDGER_FREEZE" ] && ok "watch leaves a live freeze alone" || bad "watch cleared a live freeze"
ledger_unfreeze test >/dev/null

echo "== reboot --dry-run: frozen from the pause, lifted at the end; a halt lifts it too (a sandbox hook)"
export FREEZE_PATH="$SALA_LEDGER_FREEZE"
cat > "$HOME/hook" <<'EOF'
#!/usr/bin/env bash
# a reboot hook for the test: state in $HOME/hook.state; flush-stop fails while $HOME/hook.fail exists; every verb records
# whether the pane map was frozen when it ran
st="$HOME/hook.state"; echo "$1 frozen=$([ -s "$FREEZE_PATH" ] && echo yes || echo no)" >> "$HOME/hook.log"
case "$1" in
  pause) echo paused > "$st"; echo "paused";;
  flush-stop) [ -e "$HOME/hook.fail" ] && { echo "flush failed (test)"; exit 1; }; echo stopped > "$st"; echo "flushed and stopped";;
  start) echo running > "$st"; echo "started";;
  status) [ "$(cat "$st" 2>/dev/null)" = stopped ] && { echo "stopped"; exit 3; }; echo "running";;
  resume) echo running > "$st"; echo "resumed";;
esac; exit 0
EOF
chmod +x "$HOME/hook"
out=$(SALA_REBOOT_HOOKS="t=$HOME/hook" "$SALA" reboot --dry-run 2>&1); rc=$?
echo "$out" | grep -q '✅ dry run complete' && [ "$rc" = 0 ] && ok "dry run complete (rc 0)" || bad "dry run: rc=$rc $(echo "$out" | tail -3)"
grep -q '^flush-stop frozen=yes' "$HOME/hook.log" && grep -q '^resume frozen=yes' "$HOME/hook.log" && ok "the map was frozen from the pause through the resume" || bad "hook log: $(<"$HOME/hook.log")"
[ ! -e "$SALA_LEDGER_FREEZE" ] && grep -q '	unfreeze	-	.*dry run complete' "$LOG" && ok "lifted when the dry run completed" || bad "freeze after the dry run: $(slurp "$SALA_LEDGER_FREEZE") log: $(tail -1 "$LOG")"
touch "$HOME/hook.fail"; : > "$HOME/hook.log"
out=$(SALA_REBOOT_HOOKS="t=$HOME/hook" "$SALA" reboot --dry-run 2>&1); rc=$?
echo "$out" | grep -q 'HALTED' && [ "$rc" != 0 ] && ok "a failing flush-stop halts the run" || bad "halt: rc=$rc $(echo "$out" | tail -3)"
[ ! -e "$SALA_LEDGER_FREEZE" ] && grep -q '	unfreeze	-	.*reboot halted' "$LOG" && ok "the halt lifted the freeze" || bad "after the halt: freeze=$([ -e "$SALA_LEDGER_FREEZE" ] && echo yes || echo no) log: $(tail -1 "$LOG")"
rm -f "$HOME/hook.fail"
ledger_freeze recycle $$ >/dev/null; out=$(SALA_REBOOT_HOOKS="t=$HOME/hook" "$SALA" reboot --dry-run 2>&1); rc=$?
[ "$rc" != 0 ] && echo "$out" | grep -q 'already frozen' && [ ! -e "$HOME/hook.state" -o "$(<"$HOME/hook.state")" = running ] && ok "no reboot under another run's freeze (nothing paused)" || bad "reboot under a freeze: rc=$rc $out"
ledger_unfreeze test >/dev/null

echo "== reboot --poweroff: the dry run, and a real --go with sudo stubbed (nothing is powered off here)"
out=$(SALA_REBOOT_HOOKS="t=$HOME/hook" "$SALA" reboot --dry-run --poweroff 2>&1); rc=$?
echo "$out" | grep -q '✅ power-off dry run complete' && echo "$out" | grep -q 'power-off dry run: steps 1–4 passed' && [ "$rc" = 0 ] && [ ! -e "$SALA_LEDGER_FREEZE" ] && ok "power-off dry run complete (rc 0), freeze lifted" || bad "power-off dry run: rc=$rc $(echo "$out" | tail -3)"
echo "$out" | grep -q 'sala reboot --dry-run --poweroff — paused at' && ok "the pause line says --poweroff" || bad "no --poweroff in the pause line: $(echo "$out" | head -2)"
SB="$HOME/stubbin"; mkdir -p "$SB"; PCALLS="$HOME/power-calls.txt"; : > "$PCALLS"
for c in sudo shutdown poweroff halt reboot; do printf '#!/bin/sh\necho "%s $*" >> "%s"\nexit "${STUB_RC:-0}"\n' "$c" "$PCALLS" > "$SB/$c"; chmod +x "$SB/$c"; done
# systemctl too, or a machine that holds hp-poweroff.service would be powered off: no unit unless $SB/unit.installed, a start
# fails with UNIT_ERR when set (STUB_CUT=1: the whole process group is ended mid-wait, as a closed terminal does), UNIT_STATE and
# UNIT_JOB are what `show` says; any other call naming a power unit is refused, and the rest goes to the real one
TPG=$(ps -o pgid= -p $$ | tr -d ' ')   # the suite's own process group, which the STUB_CUT stub never signals
cat > "$SB/systemctl" <<EOF
#!/bin/sh
case "\$*" in
  "cat hp-"*) [ -e "$SB/unit.installed" ]; exit ;;
  "--no-ask-password start hp-"*) echo "systemctl \$*" >> "$PCALLS"
    if [ -n "\${STUB_CUT:-}" ]; then [ "\$(ps -o pgid= -p \$\$ | tr -d ' ')" != "$TPG" ] && kill -TERM 0; exit 1; fi
    [ -z "\${UNIT_ERR:-}" ] && exit 0; echo "\$UNIT_ERR" >&2; exit 1 ;;
  "show -p ActiveState -p Job hp-"*)
    if [ -n "\${SHOW_HUP:-}" ] && [ "\$(ps -o pgid= -p \$\$ | tr -d ' ')" != "$TPG" ]; then trap '' HUP; kill -HUP 0; fi
    [ -n "\${SHOW_FAIL:-}" ] && exit 1
    printf 'ActiveState=%s\nJob=%s\n' "\${UNIT_STATE:-failed}" "\${UNIT_JOB:-}"; exit 0 ;;
  is-system-running) echo "\${SYS_STATE:-running}"; exit 0 ;;
  *hp-reboot*|*hp-poweroff*) echo "stub: refused: systemctl \$*" >&2; exit 1 ;;
esac
exec $(command -v systemctl || echo true) "\$@"
EOF
chmod +x "$SB/systemctl"
[ "$(PATH="$SB:$PATH" command -v systemctl)" = "$SB/systemctl" ] || { echo "FAIL: systemctl is not stubbed"; exit 1; }
RMK="$SALA_LOG_DIR/salamander-reboot.marker"; rm -f "$RMK"
out=$(PATH="$SB:$PATH" SALA_REBOOT_HOOKS="t=$HOME/hook" "$SALA" reboot --go --poweroff 2>&1); rc=$?
[ "$rc" = 0 ] && grep -qx 'sudo -n systemctl poweroff' "$PCALLS" && ! grep -q 'reboot' "$PCALLS" && [ "$(wc -l < "$PCALLS")" = 1 ] && ok "--go --poweroff ends in sudo -n systemctl poweroff (once, no reboot call)" || bad "power-off calls: rc=$rc $(cat "$PCALLS") $(echo "$out" | tail -3)"
grep -qx 'mode=poweroff' "$RMK" && grep -q '^boot_id=' "$RMK" && grep -q '^paused_at=' "$RMK" && ok "the marker carries mode=poweroff (and the boot id and pause time)" || bad "marker: $(cat "$RMK" 2>/dev/null)"
echo "$out" | grep -q 'power-off marker written; powering off now' && ok "the run says power-off" || bad "no power-off line: $(echo "$out" | tail -3)"
[ "$(awk -F= '$1=="mode"{print $2}' "$SALA_LOG_DIR/salamander-reboot.state")" = "--go --poweroff" ] && ok "the state records the mode" || bad "state: $(cat "$SALA_LOG_DIR/salamander-reboot.state")"
SALA_REBOOT_HOOKS="t=$HOME/hook" "$SALA" reboot --status 2>&1 | grep -q 'last run: --go --poweroff' && ok "--status shows the power-off mode" || bad "status line: $(SALA_REBOOT_HOOKS="t=$HOME/hook" "$SALA" reboot --status 2>&1 | tail -2)"
rm -f "${RMK:?}"; ledger_unfreeze test >/dev/null; echo running > "$HOME/hook.state"
: > "$PCALLS"; : > "$HOME/hook.log"; : > "$POSTS"
out=$(STUB_RC=1 PATH="$SB:$PATH" SALA_REBOOT_HOOKS="t=$HOME/hook" "$SALA" reboot --go --poweroff 2>&1); rc=$?
[ "$rc" != 0 ] && echo "$out" | grep -q 'HALTED: the power-off command was refused (sudo) — no power-off; rolling back' && [ ! -e "$RMK" ] && [ ! -e "$SALA_LEDGER_FREEZE" ] && ok "a refused sudo halts with the rollback: marker removed, freeze lifted" || bad "refused: rc=$rc marker=$([ -e "$RMK" ] && echo yes || echo no) $(echo "$out" | tail -3)"
grep -qx 'sudo -n systemctl poweroff' "$PCALLS" && grep -qx 'sudo -n shutdown -P now' "$PCALLS" && ! grep -q 'reboot\|-r now' "$PCALLS" && ok "it tried systemctl poweroff, then shutdown -P now, never a reboot" || bad "refused calls: $(cat "$PCALLS")"
grep -q 'Power-off halted' "$POSTS" && grep -q 'was not powered off' "$POSTS" && ok "the halted post says power-off" || bad "post: $(cat "$POSTS")"
echo "== a stray --dry-run on a --go line never unguards it: a session is refused, the queue's runner still runs"
mkdir -p "$HOME/anc"; printf '#!/bin/bash\n"$@"\n' > "$HOME/anc/claude"; chmod +x "$HOME/anc/claude"
for xa in "--go --dry-run" "--go --dry-run --poweroff" "--go --check --poweroff"; do
    : > "$PCALLS"
    out=$(PATH="$SB:$PATH" SALA_CGROUP_FILE=/dev/null SALA_REBOOT_HOOKS="t=$HOME/hook" "$HOME/anc/claude" "$SALA" reboot $xa 2>&1); rc=$?
    want=reboot; case "$xa" in *--poweroff*) want=poweroff;; esac
    [ "$rc" != 0 ] && echo "$out" | grep -q "sala op $want --from" && [ ! -s "$PCALLS" ] && [ ! -e "$RMK" ] && ok "a session's reboot $xa: refused with the sala op $want line, nothing run" || bad "session reboot $xa: rc=$rc $(echo "$out" | tail -2)"
done
out=$(PATH="$SB:$PATH" SALA_CGROUP_FILE=/dev/null SALA_REBOOT_HOOKS="t=$HOME/hook" "$HOME/anc/claude" "$SALA" reboot --dry-run 2>&1); rc=$?
[ "$rc" != 0 ] && echo "$out" | grep -q "sala op reboot --from" && [ ! -s "$PCALLS" ] && ok "a session's plain reboot --dry-run: still guarded, as before" || bad "session plain reboot --dry-run: rc=$rc $(echo "$out" | tail -2)"
rm -f "${RMK:?}"; ledger_unfreeze test >/dev/null; echo running > "$HOME/hook.state"; : > "$PCALLS"
out=$(PATH="$SB:$PATH" SALA_REBOOT_HOOKS="t=$HOME/hook" "$HOME/anc/claude" "$SALA" reboot --go --dry-run --poweroff 2>&1); rc=$?
[ "$rc" = 0 ] && grep -qx 'sudo -n systemctl poweroff' "$PCALLS" && ok "from the queue's runner unit, reboot --go --dry-run --poweroff still runs (sudo stubbed)" || bad "runner reboot --go --dry-run --poweroff: rc=$rc $(cat "$PCALLS") $(echo "$out" | tail -2)"
rm -f "${RMK:?}"; ledger_unfreeze test >/dev/null; echo running > "$HOME/hook.state"
[ "$(<"$HOME/hook.state")" = running ] && ok "the hook was started again" || bad "hook state: $(<"$HOME/hook.state")"

echo "== reboot --go: the last act is hp-reboot / hp-poweroff where the machine holds the unit, else sudo"
go() {  # [--poweroff] → out, rc; PCALLS holds what was asked of the machine
    rm -f "${RMK:?}"; ledger_unfreeze test >/dev/null; echo running > "$HOME/hook.state"; : > "$PCALLS"
    out=$(PATH="$SB:$PATH" SALA_REBOOT_HOOKS="t=$HOME/hook" "$SALA" reboot --go "$@" 2>&1); rc=$?
}
asked() { [ "$(cat "$PCALLS")" = "$1" ]; }
go; [ "$rc" = 0 ] && asked "sudo -n systemctl reboot" && ok "reboot, no unit: sudo" || bad "reboot without the unit: rc=$rc $(cat "$PCALLS") $(echo "$out" | tail -3)"
STUB_RC=1 go; [ "$rc" != 0 ] && echo "$out" | grep -q 'the reboot command was refused (sudo)' && [ ! -e "$RMK" ] && ok "reboot, no unit, sudo refused: halted as before" || bad "refused sudo: rc=$rc $(echo "$out" | tail -3)"
for c in 2 3; do   # sudo and shutdown may exit with any code: never read as power_down's own "queued" answers
    STUB_RC=$c go; [ "$rc" != 0 ] && echo "$out" | grep -q 'the reboot command was refused (sudo)' && ! echo "$out" | grep -q 'lost contact' && [ ! -e "$RMK" ] && ok "sudo and shutdown exit $c: refused, not queued" || bad "sudo exit $c: rc=$rc $(echo "$out" | tail -3)"
done
touch "$SB/unit.installed"
for v in reboot poweroff; do
    f=""; [ $v = poweroff ] && f=--poweroff
    go $f; [ "$rc" = 0 ] && asked "systemctl --no-ask-password start hp-$v.service" && ok "$v, unit installed: it is started, no sudo" || bad "$v with the unit: rc=$rc $(cat "$PCALLS") $(echo "$out" | tail -3)"
done
UNIT_ERR="Failed to start hp-reboot.service: Interactive authentication required." go
[ "$rc" = 0 ] && asked "systemctl --no-ask-password start hp-reboot.service"$'\n'"sudo -n systemctl reboot" && ok "a start that is not allowed (the unit is there, the rule is not): sudo" || bad "start refused: rc=$rc $(cat "$PCALLS")"
UNIT_ERR="Job for hp-reboot.service failed because the control process exited with error code." go
[ "$rc" != 0 ] && asked "systemctl --no-ask-password start hp-reboot.service" && echo "$out" | grep -q 'hp-reboot.service failed' && [ ! -e "$RMK" ] && ok "a unit that ran and failed halts the reboot; sudo does not get round it" || bad "unit failed: rc=$rc $(cat "$PCALLS") $(echo "$out" | tail -3)"
UNIT_ERR="Job for hp-reboot.service canceled." SYS_STATE=stopping go
[ "$rc" = 0 ] && asked "systemctl --no-ask-password start hp-reboot.service" && [ -e "$RMK" ] && ok "a start job the shutdown canceled counts as asked for: the marker stays" || bad "canceled by the shutdown: rc=$rc $(echo "$out" | tail -3)"
[ "$(PATH="$SB:$PATH" systemctl stop hp-reboot.service 2>&1)" = "stub: refused: systemctl stop hp-reboot.service" ] && ok "the stub passes no other call on a power unit to the real systemctl" || bad "stub passthrough"
go; echo "$out" | grep -q 'starting hp-reboot.service: it first waits for a running package upgrade' && ok "the run says the unit may wait for an upgrade" || bad "no waiting line: $(echo "$out" | tail -3)"
queued() { [ "$rc" = 0 ] && grep -qx 'queued_unit=hp-reboot.service' "$RMK" && echo "$out" | grep -q 'the reboot is still queued' && ! echo "$out" | grep -q HALTED && [ "$(<"$HOME/hook.state")" = stopped ] && [ -e "$SALA_LEDGER_FREEZE" ]; }
UNIT_ERR="Failed to wait for response: Connection reset by peer" UNIT_STATE=activating UNIT_JOB=7 go
queued && ok "a lost start client with the unit still activating: queued, no rollback, marker and freeze stay" || bad "lost client: rc=$rc $(echo "$out" | tail -4)"
for st in activating failed; do
    : > "$POSTS"; PATH="$SB:$PATH" UNIT_STATE=$st "$SALA" watch >/dev/null 2>&1
    if [ $st = activating ]; then [ -e "$RMK" ] && [ -e "$SALA_LEDGER_FREEZE" ] && ok "watch leaves a queued reboot's marker and freeze, its process gone" || bad "watch, still queued: marker=$([ -e "$RMK" ] && echo yes || echo no) freeze=$([ -e "$SALA_LEDGER_FREEZE" ] && echo yes || echo no)"
    else [ ! -e "$RMK" ] && [ ! -e "$SALA_LEDGER_FREEZE" ] && grep -q 'The queued reboot did not happen' "$POSTS" && ok "the unit failed later: watch clears the marker and the freeze, and says so" || bad "watch, failed: marker=$([ -e "$RMK" ] && echo yes || echo no) posts: $(cat "$POSTS")"; fi
done
rm -f "${RMK:?}"; ledger_unfreeze test >/dev/null; echo running > "$HOME/hook.state"; : > "$PCALLS"
out=$(STUB_CUT=1 UNIT_STATE=activating PATH="$SB:$PATH" SALA_REBOOT_HOOKS="t=$HOME/hook" setsid -w "$SALA" reboot --go 2>&1); rc=$?
queued && ok "interrupted during the wait: marker kept, what is pending is said" || bad "interrupted: rc=$rc $(echo "$out" | tail -4)"
rm -f "${RMK:?}"; ledger_unfreeze test >/dev/null; echo running > "$HOME/hook.state"; : > "$PCALLS"
out=$(STUB_CUT=1 SHOW_HUP=1 UNIT_STATE=activating UNIT_JOB=7 PATH="$SB:$PATH" SALA_REBOOT_HOOKS="t=$HOME/hook" setsid -w "$SALA" reboot --go 2>&1); rc=$?
[ "$rc" = 0 ] && grep -qx 'queued_unit=hp-reboot.service' "$RMK" && ! echo "$out" | grep -q HALTED && [ "$(<"$HOME/hook.state")" = stopped ] && ok "a second hangup while systemd is asked: the run goes on and the marker records the unit" || bad "second hangup: rc=$rc marker=$(slurp "$RMK") $(echo "$out" | tail -4)"
: > "$POSTS"; UNIT_ERR="Failed to wait for response: Connection reset by peer" SHOW_FAIL=1 go
[ "$rc" = 0 ] && grep -qx 'queued_unit=hp-reboot.service' "$RMK" && echo "$out" | grep -q 'the reboot may still be queued' && ! echo "$out" | grep -q 'the reboot is still queued' && ! echo "$out" | grep -q HALTED && grep -q 'Reboot may still be queued' "$POSTS" \
    && ok "systemd cannot be asked: marker kept, said as maybe queued, not as queued" || bad "show failed: rc=$rc $(echo "$out" | tail -4) posts: $(cat "$POSTS")"
# a hangup after power_down has answered "queued" and before power_queued ignores signals: sent by a DEBUG trap on that very call
cat > "$SB/late-hup.sh" <<'EOF'
set -T
trap '[[ $BASH_COMMAND == "power_queued reboot"* ]] && { trap - DEBUG; echo "late hangup sent"; kill -HUP $$; }' DEBUG
EOF
BASH_ENV="$SB/late-hup.sh" UNIT_ERR="Failed to wait for response: Connection reset by peer" UNIT_STATE=activating UNIT_JOB=7 go
echo "$out" | grep -q 'late hangup sent' && queued && ok "a hangup after the queued answer: the marker still records the unit" || bad "late hangup: rc=$rc marker=$(slurp "$RMK") $(echo "$out" | tail -4)"
unset -f go asked queued
rm -rf "$SB"

echo "== sala restore NAME: the tmux session in the row's cwd, then resumed by uuid"
n0=$(grep -c "^start $UB" "$FAKE_LOG")
out=$("$SALA" restore sala-test-b 2>&1); rc=$?; echo "$out" | sed 's/^/    /'
[ "$rc" = 0 ] && tmux has-session -t =sala-test-b 2>/dev/null && [ "$(tmux display -p -t sala-test-b '#{pane_current_path}')" = "$HOME/work-b" ] && ok "sala-test-b is back, in $HOME/work-b (rc 0)" || bad "restore: rc=$rc"
[ "$(registry_field "$(claude_pid_under "$(tmux display -p -t sala-test-b '#{pane_pid}')")" sessionId)" = "$UB" ] && ok "on its conversation" || bad "wrong conversation in sala-test-b"
[ "$(grep -c "^start $UB" "$FAKE_LOG")" = $((n0+1)) ] && ok "resumed exactly once" || bad "starts of UB: $(grep -c "^start $UB" "$FAKE_LOG") (was $n0)"
out=$("$SALA" restore sala-test-b 2>&1); rc=$?; [ "$rc" != 0 ] && echo "$out" | grep -q 'tmux session exists' && ok "a session that exists is refused" || bad "second restore: rc=$rc $out"
out=$("$SALA" restore sala-test-nope 2>&1); rc=$?; [ "$rc" != 0 ] && echo "$out" | grep -q 'not in the pane map' && ok "an unknown name is refused" || bad "unknown name: rc=$rc $out"
echo "== restore refuses a conversation that is live elsewhere"
kill_wait sala-test-b; hand sala-test-y "$UB" "$HOME"; fake_up sala-test-y
out=$("$SALA" restore sala-test-b 2>&1); rc=$?
echo "$out" | grep -q 'live already' && ! tmux has-session -t =sala-test-b 2>/dev/null && ok "left alone: its conversation is live in sala-test-y ($(echo "$out" | tail -1))" || bad "live elsewhere: rc=$rc $out"
kill_wait sala-test-y
echo "== sala restore --missing"
out=$("$SALA" restore --missing 2>&1); rc=$?; echo "$out" | sed 's/^/    /'
[ "$rc" = 0 ] && tmux has-session -t =sala-test-b 2>/dev/null && echo "$out" | grep -q '1 session(s) in the pane map have no tmux session: sala-test-b' && ok "--missing found and restored sala-test-b" || bad "--missing: rc=$rc"
out=$("$SALA" restore --missing 2>&1); echo "$out" | grep -q 'nothing missing' && ok "--missing with nothing missing: $out" || bad "--missing again: $out"
echo "== sala restore --dry-run: the same refusals and the plan, nothing changed"
kill_wait sala-test-b
n0=$(grep -c "^start $UB" "$FAKE_LOG")
out=$("$SALA" restore sala-test-b --dry-run 2>&1); rc=$?; echo "$out" | sed 's/^/    /'
[ "$rc" = 0 ] && echo "$out" | grep -q "would create the tmux session 'sala-test-b' detached in $HOME/work-b" && echo "$out" | grep -q "revive --only sala-test-b resumes conversation $UB" && echo "$out" | grep -q 'sala-test-b: lane .* · model .* · effort ' && echo "$out" | grep -q 'nothing was changed' \
    && ! tmux has-session -t =sala-test-b 2>/dev/null && [ "$(grep -c "^start $UB" "$FAKE_LOG")" = "$n0" ] && ok "a missing session: the plan is printed, no tmux session made, no claude started" || bad "dry-run: rc=$rc $out"
out=$("$SALA" restore sala-test-nope --dry-run 2>&1); rc=$?
[ "$rc" = 1 ] && echo "$out" | grep -q '^\[dry-run\] would refuse: sala-test-nope: not in the pane map' && echo "$out" | grep -q 'nothing was changed' && ok "an unknown name: would refuse, exit 1" || bad "dry-run, unknown: rc=$rc $out"
out=$("$SALA" restore sala-test-m --dry-run 2>&1); rc=$?
[ "$rc" = 1 ] && echo "$out" | grep -q 'would refuse: sala-test-m: its tmux session exists' && echo "$out" | grep -q 'salamander revive --only sala-test-m' && ok "a session that exists: would refuse, and names revive" || bad "dry-run, exists: rc=$rc $out"
hand sala-test-y "$UB" "$HOME"; fake_up sala-test-y
out=$("$SALA" restore sala-test-b --dry-run 2>&1); rc=$?
[ "$rc" = 1 ] && echo "$out" | grep -q 'would refuse: sala-test-b: left alone' && echo "$out" | grep -q 'its conversation is live already' && ! tmux has-session -t =sala-test-b 2>/dev/null && ok "a conversation live elsewhere: would refuse" || bad "dry-run, live elsewhere: rc=$rc $out"
kill_wait sala-test-y
out=$("$SALA" restore --missing --dry-run 2>&1); rc=$?
[ "$rc" = 0 ] && echo "$out" | grep -q 'sala-test-b: would create the tmux session' && ! tmux has-session -t =sala-test-b 2>/dev/null && ok "--missing --dry-run: names what is missing, creates nothing" || bad "dry-run --missing: rc=$rc $out"
out=$("$SALA" restore --dry-run 2>&1); rc=$?
[ "$rc" != 0 ] && echo "$out" | grep -q 'usage: salamander restore' && ok "--dry-run with no name: the usage" || bad "dry-run, no name: rc=$rc $out"

echo "== restore: a session whose claude does not come up is listed at the end, with the last lines of its pane"
tmux set-environment -g FAKE_RESUME_FAIL 1   # the fake's --resume refuses and dies at once, its error above the prompt
out=$("$SALA" restore sala-test-b 2>&1); rc=$?; echo "$out" | sed 's/^/    /'
tmux set-environment -gu FAKE_RESUME_FAIL
[ "$rc" != 0 ] && has "$out" "✗ sala-test-b: recreated in" && has "$out" "last lines of the pane: \"" && has "$out" "resume refused (FAKE_RESUME_FAIL)" && [ "$(tail -1 <<< "$out")" = "did not come up: sala-test-b" ] \
    && ok "the failure line carries the pane's last lines, and the run ends with 'did not come up: sala-test-b'" || bad "restore, claude does not come up: rc=$rc"
kill_wait sala-test-b

echo "== a tmux server that is running but holds no session (tmux.service sets exit-empty off): it is up, not absent"
tmux set -s exit-empty off
for s in $(tmux list-sessions -F '#{session_name}'); do kill_wait "$s"; done
tmux has-session 2>/dev/null; hs=$?
tmux list-sessions >/dev/null 2>&1 && [ "$hs" = 1 ] && tmux_server_up && ok "the premise: the server answers list-sessions with no session, and a bare has-session says 1 there" || bad "empty server: has-session=$hs"
out=$("$SALA" restore --missing --dry-run 2>&1); rc=$?
[ "$rc" = 0 ] && ! has "$out" "no tmux server running" && has "$out" "sala-test-b: would create the tmux session" && ok "restore --missing --dry-run on an empty server: the plan, not 'no tmux server running'" || bad "dry-run, empty server: rc=$rc $out"
out=$("$SALA" revive 2>&1); rc=$?
[ "$rc" = 0 ] && ! has "$out" "no tmux server running" && ok "revive on an empty server: goes on (nothing to relaunch), not 'no tmux server running'" || bad "revive, empty server: rc=$rc $out"
out=$("$SALA" restore sala-test-b 2>&1); rc=$?
[ "$rc" = 0 ] && ! has "$out" "no tmux server running" && tmux has-session -t =sala-test-b 2>/dev/null && ok "restore on an empty server: sala-test-b is back" || bad "restore, empty server: rc=$rc $out"
kill_wait sala-test-b

echo "== a VM's start (no resurrect hook): --missing leaves a throwaway down and writes the boot record"
VMAP="$HOME/vm-map.tsv"; REC="$HOME/.claude/salamander-boot-revive"
vm() { local boot=$1; shift; SALA_SIDECAR="$VMAP" SALA_BOOT_ID="$boot" "$SALA" "$@" 2>&1; }   # <boot id> <verb…>
vrow() { printf '%s\t%s\t%s\t%s\n' "$1" "$2" "$1" "$HOME/$3"; }                             # <name> <uuid> <dir>
rec_boot() { head -1 "$REC" 2>/dev/null; }
{ vrow sala-test-vm "$UB" work-b; vrow sala-throwaway-vm "$UC" work-c; } > "$VMAP"
out=$(vm vm-boot-1 restore --missing); rc=$?; echo "$out" | sed 's/^/    /'
[ "$rc" = 0 ] && tmux has-session -t =sala-test-vm 2>/dev/null && ! tmux has-session -t =sala-throwaway-vm 2>/dev/null \
    && has "$out" "not restored, a throwaway (sala restore NAME brings one back): sala-throwaway-vm" \
    && ok "the session is back, the throwaway is left down and named" || bad "vm --missing: rc=$rc $out"
[ "$(rec_boot)" = vm-boot-1 ] && grep -q '^1 resumed · 0 left alone · 0 did not come up$' "$REC" \
    && grep -q '^excluded: sala-throwaway-vm: not restored' "$REC" \
    && ok "the boot record: this boot, the counts, the throwaway" || bad "vm record: $(cat "$REC" 2>/dev/null)"
kill_wait sala-test-vm
tmux set -g @resurrect-hook-post-restore-all 'salamander revive'
out=$(vm vm-boot-2 restore --missing)
[ "$(rec_boot)" = vm-boot-1 ] && ok "with a resurrect hook, the record is left to revive" || bad "hook: $(rec_boot)"
tmux set -gu @resurrect-hook-post-restore-all
kill_wait sala-test-vm
vrow sala-test-vm2 "$UX" work-c >> "$VMAP"
out=$(vm vm-boot-3 restore sala-test-vm)
[ "$(rec_boot)" = vm-boot-1 ] && ok "a run with names that leaves one missing writes no record" || bad "partial: $out"
kill_wait sala-test-vm
echo "== the whole revive sweep leaves a throwaway's bare pane at its shell"
tmux new-session -d -s sala-throwaway-vm -c "$HOME/work-c"
TH="$HOME/.claude/projects/tw/$UC.jsonl"; mkdir -p "${TH%/*}"; : > "$TH"; touch -t 200001010000 "$TH"   # last ran before this boot
out=$(vm vm-boot-4 revive)
has "$out" "sala-throwaway-vm:0: not restored — a throwaway" && [ -z "$(pane_claude sala-throwaway-vm)" ] \
    && ok "revive: the throwaway is not resumed, and is said" || bad "revive, throwaway: $out"
touch "$TH"   # it ran in this boot: a sweep that finds it at a shell brings it back
out=$(vm vm-boot-4b revive)
[ -n "$(pane_claude sala-throwaway-vm)" ] && ok "revive: a throwaway by name that ran in this boot is resumed" || bad "revive, throwaway by name, ran this boot: $out"
kill_wait sala-throwaway-vm

echo "== a throwaway the registry proves stays down too; a project session with -test- in its name does not"
TMAP="$HOME/tw-map.tsv"; TREG="${TMAP%/*}/sessions.json"   # the registry is the file beside the pane map (common.sh)
UT=11111111-0000-4000-8000-000000000001 US=22222222-0000-4000-8000-000000000002 UP=33333333-0000-4000-8000-000000000003
U4=44444444-0000-4000-8000-000000000004 U5=55555555-0000-4000-8000-000000000005 U6=66666666-0000-4000-8000-000000000006
tw() { SALA_SESSIONS=write VMAP="$TMAP" vm "$@"; }   # <boot id> <verb…>
up() { tmux has-session -t "=$1" 2>/dev/null; }
python3 - "$TREG" "$UT" "$US" "$UP" "$U4" "$U5" "$U6" <<'PY'
import json, os, sys
path, ut, us, up, u4, u5, u6 = sys.argv[1:]
def row(i, name, conv, **kv):
    return dict({"id": i, "name": name, "state": "live", "transcripts": [{"id": conv}], "project": None, "role": None, "side": None, "throwaway": None}, **kv)
rows = [row("a1", "sala-test-tagged-vm", ut, throwaway="1"), row("a2", "scratch-vm", us), row("a3", "sala-test-proj", up, project="projects/p"),
        row("a4", "notes-vm", u4, throwaway="1"), row("a5", "db-check-vm", u5), row("a6", "sala-throwaway-proj", u6, project="projects/p")]
os.makedirs(os.path.dirname(path), exist_ok=True)
json.dump({"schema": 1, "sessions": {r["id"]: r for r in rows}}, open(path, "w"))
PY
three() { vrow sala-test-tagged-vm "$UT" work-a; vrow scratch-vm "$US" work-b; vrow sala-test-proj "$UP" work-c; }
{ three; vrow notes-vm "$U4" work-a; vrow db-check-vm "$U5" work-b; vrow sala-throwaway-proj "$U6" work-c; } > "$TMAP"
out=$(tw vm-boot-5 restore --missing); echo "$out" | sed 's/^/    /'
up sala-test-tagged-vm && bad "a tagged throwaway was restored" || ok "a tagged -test- name without the word stays down"
up notes-vm && ok "the tag alone proves nothing: a tagged notes-vm is restored" || bad "notes-vm: $out"
up db-check-vm && ok "the name alone proves nothing: an untagged *-check-* is restored" || bad "db-check-vm: $out"
up sala-throwaway-proj && ok "the word gives way to a project: restored" || bad "sala-throwaway-proj: $out"
kill_wait notes-vm db-check-vm sala-throwaway-proj; three > "$TMAP"
up scratch-vm && bad "an untagged scratch-* was restored" || ok "an untagged scratch-* with no project stays down"
up sala-test-proj && ok "a project session with -test- in its name is restored in the same run" || bad "project session: $out"
has "$out" "not restored, a throwaway (sala restore NAME brings one back): sala-test-tagged-vm scratch-vm" && grep -q '^excluded: sala-test-tagged-vm: not restored — a throwaway$' "$REC" \
    && ok "both are named, in the output and in the boot record" || bad "named: $out / $(cat "$REC" 2>/dev/null)"
echo "== …the whole revive sweep the same, and an explicit restore or revive --only brings one back"
up sala-test-tagged-vm && tmux kill-session -t =sala-test-tagged-vm
mkdir -p "$HOME/.claude/projects/tw"; : > "$HOME/.claude/projects/tw/$UT.jsonl"; touch -t 200001010000 "$HOME/.claude/projects/tw/$UT.jsonl"   # last ran before this boot
kill_wait sala-test-proj
tmux new-session -d -s sala-test-tagged-vm -c "$HOME/work-a"; tmux new-session -d -s sala-test-proj -c "$HOME/work-c"
out=$(tw vm-boot-6 revive)
has "$out" "sala-test-tagged-vm:0: not restored — a throwaway" && [ -z "$(pane_claude sala-test-tagged-vm)" ] && [ -n "$(pane_claude sala-test-proj)" ] \
    && ok "revive: the tagged throwaway stays at its shell, the project session is resumed" || bad "revive, tagged: $out"
touch "$HOME/.claude/projects/tw/$UT.jsonl"   # it ran in this boot: a sweep that finds it at a shell brings it back
out=$(tw vm-boot-6b revive)
[ -n "$(pane_claude sala-test-tagged-vm)" ] && ok "revive: a tagged throwaway that ran in this boot is resumed" || bad "revive, ran this boot: $out"
kill_wait sala-test-tagged-vm
out=$(tw vm-boot-7 restore sala-test-tagged-vm)
[ -n "$(pane_claude sala-test-tagged-vm)" ] && ok "restore NAME brings the tagged throwaway back" || bad "explicit restore: $out"
tmux new-session -d -s scratch-vm-bare -c "$HOME/work-b"; up scratch-vm && kill_wait scratch-vm; tmux rename-session -t =scratch-vm-bare scratch-vm
out=$(tw vm-boot-8 revive --only scratch-vm)
[ -n "$(pane_claude scratch-vm)" ] && ok "revive --only NAME brings one back" || bad "revive --only: $out"
echo "== …and a registry that cannot be read restores everything"
for s in sala-test-tagged-vm scratch-vm sala-test-proj; do up "$s" && kill_wait "$s"; done
echo 'not json' > "$TREG"
out=$(tw vm-boot-9 restore --missing)
up sala-test-tagged-vm && up scratch-vm && up sala-test-proj && ok "unreadable registry: all three are back" || bad "unreadable: $out"
kill_wait sala-test-tagged-vm scratch-vm sala-test-proj; rm -f "$TREG"

echo "== and no server at all: still said so"
tmux kill-server; waitfor '! tmux list-sessions >/dev/null 2>&1' 20
tmux_server_up && bad "tmux_server_up with no server" || ok "tmux_server_up: no server, 1"
out=$("$SALA" restore --missing --dry-run 2>&1); rc=$?
[ "$rc" = 1 ] && has "$out" "would refuse: no tmux server running" && ok "restore --missing --dry-run with no server: would refuse" || bad "dry-run, no server: rc=$rc $out"
out=$("$SALA" restore sala-test-b 2>&1); rc=$?
[ "$rc" != 0 ] && has "$out" "no tmux server running" && ok "restore with no server: refused" || bad "restore, no server: rc=$rc $out"
out=$("$SALA" revive 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "no tmux server running; nothing to revive" && ok "revive with no server: nothing to revive" || bad "revive, no server: rc=$rc $out"
[ "$fail" = 0 ] && echo "PASS" || { echo "FAIL"; exit 1; }
