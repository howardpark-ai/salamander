#!/usr/bin/env bash
# The pane-map ledger, the second half (split out of tests/ledger.sh so the two run side by side; the ledger's honored
# paths, the freeze, `sala restore` and the migration are ledger.sh's): compare and restore at the end of a recycle (the
# real driver: freeze → sweep → compare → unfreeze) and of a reboot (`reboot --resume` standing in for the boot half); the
# map gaps of 2026-10-08 (a rename never adds a row, a follow never duplicates a conversation, the fleet's tmux server
# only, a probe server's claude sharing a fleet pane's id, retire of an orphan row, no archive by a shared conversation
# id); no relaunch writing a folder unless --cwd names it (a recreated pane, a restore after each, a freeze, the refusals). The setup mirrors where ledger.sh leaves its map: three rows (m, a2, b), each adopted from a session made by hand
# in its own directory. Isolated HOME, a private tmux socket, the compiled fake claude (tests/fake-claude.c); every Slack
# post lands in a file.
# Usage: bash tests/ledger-recycle.sh   (exit 0 = pass; ~50 s)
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
SALA="$ROOT/bin/salamander"; SOCK="sala-ledger-recycle-$$"; T="tmux -L $SOCK -f /dev/null"
unset TMUX; export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"   # this server stands in for the fleet's (common.sh, on_fleet_server)
cleanup() {  # drivers and retry workers the tests may have left, the tmux server (its panes take the fakes with it), the HOME
    local f p
    for f in "$HOME"/.claude/salamander-retry*.pid; do [ -s "$f" ] && kill "$(<"$f")" 2>/dev/null; done
    [ -n "${DRIVER:-}" ] && kill -TERM -- -"$DRIVER" 2>/dev/null
    $T kill-server 2>/dev/null; env -u 'BASH_FUNC_tmux%%' tmux -L "$SOCK-probe" kill-server 2>/dev/null; tmux_socket_rm; tmux_socket_rm "$SOCK-probe"; sleep 1
    for p in $(pgrep -x claude); do [ "$HOME/.local/bin/claude" -ef "/proc/$p/exe" ] && kill -9 "$p" 2>/dev/null; done   # only our fakes
    rm -rf "$HOME" 2>/dev/null; true
}; trap cleanup EXIT
UM=aaaaaaaa-0000-4000-8000-00000000000a UA=bbbbbbbb-0000-4000-8000-000000000001 UB=cccccccc-0000-4000-8000-000000000002 UX=eeeeeeee-0000-4000-8000-000000000004
row() { awk -F'\t' -v s="$1" '$1==s' "$MAP" 2>/dev/null; }            # the session's row
logn() { grep -c "	$1	$2	" "$LOG" 2>/dev/null || true; }           # ledger-log lines for op + session
regfile() { echo "$HOME/.claude/sessions/$(claude_pid_under "$(tmux display -p -t "$1" '#{pane_pid}')").json"; }
hand() { $T new-session -d -s "$1" -c "$3" -e FAKE_SESSION_ID="$2" -e FAKE_NAME="$1" -e FAKE_LOG="$FAKE_LOG"; $T send-keys -t "$1" 'claude' Enter; }

echo "== setup: three sessions made by hand (m, a2, b, each in its directory), adopted: the map ledger.sh leaves behind"
hand sala-test-m "$UM" "$HOME/work-m"; hand sala-test-a2 "$UA" "$HOME/work-a"; hand sala-test-b "$UB" "$HOME/work-b"; fake_up sala-test-m sala-test-a2 sala-test-b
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
for s in sala-test-m sala-test-a2 sala-test-b; do "$SALA" adopt "$s" >/dev/null 2>&1; done
[ "$(row sala-test-m)" = "sala-test-m	$UM	sala-test-m	$HOME/work-m" ] && [ "$(row sala-test-a2)" = "sala-test-a2	$UA	sala-test-a2	$HOME/work-a" ] && [ "$(row sala-test-b)" = "sala-test-b	$UB	sala-test-b	$HOME/work-b" ] && [ "$(wc -l < "$MAP")" = 3 ] \
    && ok "three rows, each with its session's cwd" || bad "map: $(slurp "$MAP")"
# a reboot hook for the test (the reboot --resume case): state in $HOME/hook.state; every verb records whether the pane map was frozen when it ran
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

echo "== compare + restore at the end of a recycle: the real driver (freeze → sweep → compare → unfreeze)"
kill_wait sala-test-a2 sala-test-b
nA=$(grep -c "^start $UA" "$FAKE_LOG"); nB=$(grep -c "^start $UB" "$FAKE_LOG")
out=$(SALA_LOCK_WHO=test-driver "$SALA" recycle --force 2>&1); echo "$out" | grep -q 'recycle started as a detached driver' && ok "recycle detached" || bad "recycle: $out"
LOCK="$HOME/.claude/salamander-recycle.lock"; waitfor '[ -s "$SALA_LEDGER_FREEZE" ] && [ -n "$(cut -f1 "$LOCK" 2>/dev/null)" ]' 20; DRIVER=$(cut -f1 "$LOCK" 2>/dev/null)
[ -s "$SALA_LEDGER_FREEZE" ] && [ "$(ledger_freeze_field owner_pid)" = "$DRIVER" ] && [ "$(ledger_freeze_field reason)" = recycle ] && [ "$(grep -c . "$SALA_LEDGER_FROZEN")" = 3 ] && ok "frozen by the driver (pid $DRIVER), roster of 3 rows" || bad "freeze during the recycle: $(slurp "$SALA_LEDGER_FREEZE") roster: $(slurp "$SALA_LEDGER_FROZEN")"
for ((i=0; i<150; i++)); do flock -n "$LOCK" true 2>/dev/null && break; sleep 1; done; DRIVER=""
flock -n "$LOCK" true 2>/dev/null && ok "driver done in ${i}s" || bad "driver still running after 150 s"
[ ! -e "$SALA_LEDGER_FREEZE" ] && ok "unfrozen at the end" || bad "still frozen: $(<"$SALA_LEDGER_FREEZE")"
for s in sala-test-a2 sala-test-b; do tmux has-session -t "=$s" 2>/dev/null && ok "$s recreated" || bad "$s not recreated"; done
[ "$(tmux display -p -t sala-test-a2 '#{pane_current_path}' 2>/dev/null)" = "$HOME/work-a" ] && [ "$(tmux display -p -t sala-test-b '#{pane_current_path}' 2>/dev/null)" = "$HOME/work-b" ] && ok "each in its own cwd" || bad "cwd: a2=$(tmux display -p -t sala-test-a2 '#{pane_current_path}' 2>/dev/null) b=$(tmux display -p -t sala-test-b '#{pane_current_path}' 2>/dev/null)"
[ "$(registry_field "$(claude_pid_under "$(tmux display -p -t sala-test-a2 '#{pane_pid}' 2>/dev/null)" 2>/dev/null)" sessionId)" = "$UA" ] && [ "$(registry_field "$(claude_pid_under "$(tmux display -p -t sala-test-b '#{pane_pid}' 2>/dev/null)" 2>/dev/null)" sessionId)" = "$UB" ] && ok "each on its own conversation" || bad "conversations wrong after the recycle"
[ "$(grep -c "^start $UA" "$FAKE_LOG")" = $((nA+1)) ] && [ "$(grep -c "^start $UB" "$FAKE_LOG")" = $((nB+1)) ] && ok "each resumed exactly once (no double resume)" || bad "starts: UA $(grep -c "^start $UA" "$FAKE_LOG") (was $nA), UB $(grep -c "^start $UB" "$FAKE_LOG") (was $nB)"
[ "$(wc -l < "$MAP")" = 3 ] && ok "the map still has its 3 rows (the recycle added none)" || bad "map: $(<"$MAP")"
grep -q "	freeze	-	open → recycle" "$LOG" && grep -q "	unfreeze	-	.*recycle done" "$LOG" && ok "log: freeze and unfreeze lines for the recycle" || bad "log: $(tail -3 "$LOG")"
ledger_freeze recycle $$ >/dev/null; out=$(ledger_compare_restore Recycle); ledger_unfreeze test >/dev/null
echo "$out" | grep -q 'every session of the frozen roster (3) exists' && ok "nothing missing → nothing recreated, no post" || bad "compare with nothing missing: $out"

echo "== tagged throwaways and a recycle: one that was down stays down; one whose pane sala's own /exit closed comes back"
TREG="$SALA_SESSIONS_FILE"; mkdir -p "${TREG%/*}"; UT=11111111-0000-4000-8000-000000000001 UD=22222222-0000-4000-8000-000000000002
cp "$TREG" "$HOME/reg.keep" 2>/dev/null   # the case writes a registry of its own; the suite's comes back after it
python3 - "$TREG" "$UT" "$UD" <<'PY'
import json, sys
path, ut, ud = sys.argv[1:]
rows = [{"id": i, "name": n, "state": "live", "transcripts": [{"id": c}], "throwaway": "1"} for i, n, c in (("a1", "sala-test-tbusy", ut), ("a2", "sala-test-tdown", ud))]
json.dump({"schema": 1, "sessions": {r["id"]: r for r in rows}}, open(path, "w"))
PY
cp "$MAP" "$HOME/map.keep"
ledger_write add sala-test-tdown "$UD" sala-test-tdown "$HOME/work-c" >/dev/null
# `claude; exit`: the /exit of the sweep's relaunch takes the shell, and with it the tmux session
$T new-session -d -s sala-test-tbusy -c "$HOME/work-c" -e FAKE_SESSION_ID="$UT" -e FAKE_NAME=sala-test-tbusy -e FAKE_LOG="$FAKE_LOG"
$T send-keys -t sala-test-tbusy 'claude; exit' Enter; fake_up sala-test-tbusy
ledger_write add sala-test-tbusy "$UT" sala-test-tbusy "$HOME/work-c" >/dev/null
UW=33333333-0000-4000-8000-000000000003   # a throwaway by its name, up the same way
$T new-session -d -s sala-throwaway-busy -c "$HOME/work-c" -e FAKE_SESSION_ID="$UW" -e FAKE_NAME=sala-throwaway-busy -e FAKE_LOG="$FAKE_LOG"
$T send-keys -t sala-throwaway-busy 'claude; exit' Enter; fake_up sala-throwaway-busy
ledger_write add sala-throwaway-busy "$UW" sala-throwaway-busy "$HOME/work-c" >/dev/null
nw=$(grep -c "^start $UW" "$FAKE_LOG")
n0=$(grep -c "^start $UT" "$FAKE_LOG"); LOCK="$HOME/.claude/salamander-recycle.lock"
out=$(SALA_SESSIONS=write SALA_LOCK_WHO=test-driver "$SALA" recycle --force 2>&1)
waitfor '[ -s "$SALA_LEDGER_FREEZE" ] && [ -n "$(cut -f1 "$LOCK" 2>/dev/null)" ]' 20; DRIVER=$(cut -f1 "$LOCK" 2>/dev/null)
for ((i=0; i<150; i++)); do flock -n "$LOCK" true 2>/dev/null && break; sleep 1; done; DRIVER=""
[ -n "$(pane_claude sala-test-tbusy)" ] && [ "$(grep -c "^start $UT" "$FAKE_LOG")" -gt "$n0" ] && ok "the tagged throwaway the recycle stopped is back" || bad "busy throwaway: $(tail -15 "$HOME/.claude/salamander-revive.log")"
[ -n "$(pane_claude sala-throwaway-busy)" ] && [ "$(grep -c "^start $UW" "$FAKE_LOG")" -gt "$nw" ] && ok "a throwaway by name that was up when the recycle began is recreated" || bad "busy throwaway by name: $(tail -15 "$HOME/.claude/salamander-revive.log")"
tmux has-session -t =sala-test-tdown 2>/dev/null && bad "the recycle brought back a throwaway that was down" || ok "the tagged throwaway that was down stays down"
echo "== …and the boot half leaves it down"
ledger_freeze reboot $$ >/dev/null
printf 'boot_id=not-this-boot\nwritten=%s\npaused_at=%s\npanes=%s\n' "$(date +%s)" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$HOME/.claude/salamander-reboot-panes.tsv" > "$HOME/.claude/salamander-reboot.marker"
out=$(SALA_SESSIONS=write "$SALA" reboot --resume 2>&1)
! tmux has-session -t =sala-test-tdown 2>/dev/null && has "$out" "sala-test-tdown: not restored — a throwaway" && ok "reboot --resume: left down, and said" || bad "reboot, tagged: $out"
has "$out" "sessions, 1 left down as throwaways" && ! has "$out" "every session of the frozen roster" && ok "...and counted apart, not among the sessions that exist" || bad "count line: $out"
for s in sala-test-tbusy sala-test-tdown sala-throwaway-busy; do tmux has-session -t "=$s" 2>/dev/null && kill_wait "$s"; done
rm -f "$HOME/.claude/salamander-reboot.marker.done-"* "$TREG"; cp "$HOME/map.keep" "$MAP"; cp "$HOME/reg.keep" "$TREG" 2>/dev/null

echo "== a pane that is slow to reach its shell: restore waits for it (a new pane reads 'tmux', then the launcher shell's name, then the starter's, before 'bash')"
# the server's default-command stands in for a loaded machine. tmux runs it through `<shell> -c`, so until that shell has
# exec'd the starter the pane already reads as a shell; `sleep 1` holds it there. Then python3 holds the pane, then bash.
starter() { tmux set -g default-command "$1exec python3 -c 'import os,time; time.sleep($2); os.execvp(\"bash\",[\"bash\"])'"; }
kill_wait sala-test-a2; nA=$(grep -c "^start $UA" "$FAKE_LOG")
# the capped case's starter outlasts the whole step, so revive finds python3 however slowly the machine gets to it
starter "" 600; out=$(SALA_PANE_SHELL_WAIT=1 "$SALA" restore sala-test-a2 2>&1); rc=$?
[ "$rc" != 0 ] && echo "$out" | grep -q "pane still reads 'python3' after 1s, not a shell" && echo "$out" | grep -q 'not resumed' && ok "a pane that never reads a shell within the wait: said so, revive reports what it finds" || bad "capped wait: rc=$rc $out"
[ "$(grep -c "^start $UA" "$FAKE_LOG")" = "$nA" ] && ok "(the capped case started no claude)" || bad "capped case started a claude"
slow_restore() {  # <label> — restore a2 on a pane that is slow in the way just set up: it must come back, on its conversation, started once
    local n; n=$(grep -c "^start $UA" "$FAKE_LOG"); out=$("$SALA" restore sala-test-a2 2>&1); rc=$?
    [ "$rc" = 0 ] && echo "$out" | grep -q 'on its conversation' && ok "$1: restore waited, the session is resumed" || bad "$1: rc=$rc $out"
    waitfor '[ -n "$(pane_claude sala-test-a2)" ]' 20
    [ "$(registry_field "$(pane_claude sala-test-a2)" sessionId)" = "$UA" ] && [ "$(grep -c "^start $UA" "$FAKE_LOG")" = $((n+1)) ] && ok "$1: right conversation, started once more" || bad "$1: conversation $(registry_field "$(pane_claude sala-test-a2)" sessionId), starts $(grep -c "^start $UA" "$FAKE_LOG") (was $n)"
}
kill_wait sala-test-a2; starter "sleep 1; " 2; slow_restore "slow shell start"; tmux set -gu default-command
# the pane reads 'bash' while a startup file still runs a command, and revive leaves a shell with a child alone
kill_wait sala-test-a2; echo 'sleep 3' > "$HOME/.profile"; slow_restore "slow startup file"; rm -f "$HOME/.profile"

echo "== reboot --resume standing in for the boot half: compare + restore, then unfreeze"
ledger_freeze reboot $$ >/dev/null; kill_wait sala-test-b
printf 'boot_id=not-this-boot\nwritten=%s\npaused_at=%s\npanes=%s\n' "$(date +%s)" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$HOME/.claude/salamander-reboot-panes.tsv" > "$HOME/.claude/salamander-reboot.marker"
out=$(SALA_REBOOT_HOOKS="t=$HOME/hook" "$SALA" reboot --resume 2>&1); rc=$?; echo "$out" | grep -E 'Reboot|unfrozen|back in' | sed 's/^/    /'
tmux has-session -t =sala-test-b 2>/dev/null && echo "$out" | grep -q 'Reboot: 1 of the roster' && ok "the missing session was recreated (rc $rc)" || bad "reboot --resume: rc=$rc $out"
[ ! -e "$SALA_LEDGER_FREEZE" ] && ok "unfrozen after the restore" || bad "after --resume: still frozen: $(<"$SALA_LEDGER_FREEZE")"
ls "$HOME/.claude/salamander-reboot.marker.done-"* >/dev/null 2>&1 && ok "marker retired" || bad "marker not retired"

echo "== reboot --after-boot records its outcome in the state, and --status shows it"
RS="$HOME/.claude/salamander-reboot.state"; RM="$HOME/.claude/salamander-reboot.marker"
rm -f "$HOME/.claude/salamander-reboot.marker.done-"*; : > "$HOME/.claude/salamander-reboot-panes.tsv"
printf 'boot-now\n' > "$HOME/.claude/salamander-boot-revive"   # revive's record of this (simulated) boot: the boot half does not wait for it
echo running > "$HOME/hook.state"
status_line() { SALA_REBOOT_HOOKS="${1:-t=$HOME/hook}" "$SALA" reboot --status 2>&1 | grep '^last run:'; }
printf 'mode=--go\npaused_at=2026-01-02T03:04:05Z\nstep=rebooting\n' > "$RS"
[ "$(status_line)" = "last run: --go · paused at 2026-01-02T03:04:05Z · step rebooting" ] && ok "before the boot half: step rebooting, the old line" || bad "status before: $(status_line)"
printf 'boot_id=not-this-boot\nwritten=%s\npaused_at=2026-01-02T03:04:05Z\npanes=%s\n' "$(date +%s)" "$HOME/.claude/salamander-reboot-panes.tsv" > "$RM"
out=$(SALA_BOOT_ID=boot-now SALA_REBOOT_HOOKS="t=$HOME/hook" "$SALA" reboot --after-boot 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -e "$RM" ] && ls "$HOME/.claude/salamander-reboot.marker.done-"* >/dev/null 2>&1 && ok "boot half done (rc 0), marker retired" || bad "after-boot: rc=$rc marker=$([ -e "$RM" ] && echo kept || echo gone) $out"
sl=$(status_line)
[[ "$sl" =~ ^last\ run:\ --go\ ·\ paused\ at\ 2026-01-02T03:04:05Z\ ·\ step\ booted\ \(finished\ [0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}Z\)$ ]] && ok "after the boot half: step booted with its finish time" || bad "status after the boot half: $sl"
[ "$(_kv_first "$RS" step)" = booted ] && [ -n "$(_kv_first "$RS" booted_at)" ] && ok "state: step=booted, booted_at set" || bad "state: $(<"$RS")"
printf 'mode=--go\npaused_at=2026-01-02T03:04:05Z\nstep=booted\n' > "$RS"   # a state written by a version before booted_at: no time to show
[ "$(status_line)" = "last run: --go · paused at 2026-01-02T03:04:05Z · step booted" ] && ok "no booted_at: the old line, no finish time" || bad "status without booted_at: $(status_line)"
printf 'mode=--go\npaused_at=2026-01-02T03:04:05Z\nbooted_at=2026-01-02T03:09:05Z\nstep=resumed\n' > "$RS"   # a --resume after a boot half: the old line, the stale time not shown
[ "$(status_line)" = "last run: --go · paused at 2026-01-02T03:04:05Z · step resumed" ] && ok "step resumed keeps the old line" || bad "status after --resume: $(status_line)"
echo "== reboot --after-boot: only a throwaway that is not back on its conversation is said to be left down"
UL=ffffffff-0000-4000-8000-000000000041 UG=ffffffff-0000-4000-8000-000000000042
hand sala-throwaway-live "$UL" "$HOME"; fake_up sala-throwaway-live
printf 'sala-throwaway-live\t%s\t\nsala-throwaway-gone\t%s\t\n' "$UL" "$UG" > "$HOME/.claude/salamander-reboot-panes.tsv"
printf 'boot_id=not-this-boot\nwritten=%s\npaused_at=2026-01-02T03:04:05Z\npanes=%s\n' "$(date +%s)" "$HOME/.claude/salamander-reboot-panes.tsv" > "$RM"
cp "$MAP" "$HOME/map.keep"; ledger_write add sala-throwaway-gone "$UG" sala-throwaway-gone "$HOME" >/dev/null   # in the frozen roster too, so the compare names it
ledger_freeze reboot $$ >/dev/null
out=$(SALA_BOOT_ID=boot-now SALA_REBOOT_HOOKS="t=$HOME/hook" "$SALA" reboot --after-boot 2>&1)
has "$out" "sala-throwaway-gone: not restored — a throwaway" && ! has "$out" "sala-throwaway-live: not restored" && has "$out" "panes: 1 back on their conversation" \
    && ok "the live one counts as back, the gone one is named" || bad "after-boot, throwaways: $out"
[ "$(grep -c 'sala-throwaway-gone: not restored' <<< "$out")" = 1 ] && ok "...and named once, though the roster and the pane list both hold it" || bad "named: $out"
kill_wait sala-throwaway-live; : > "$HOME/.claude/salamander-reboot-panes.tsv"; cp "$HOME/map.keep" "$MAP"
# the give-up path: a hook that never comes up (status stopped, start does nothing). BOOT_WAIT -29 puts the first window (BOOT_WAIT + 30 s) at 1 s, BOOT_GIVEUP 1
cat > "$HOME/hook-dead" <<'EOF2'
#!/usr/bin/env bash
case "$1" in status) echo "stopped"; exit 3;; esac; echo "$1"; exit 0
EOF2
chmod +x "$HOME/hook-dead"
printf 'mode=--go\npaused_at=2026-01-02T03:04:05Z\nstep=rebooting\n' > "$RS"
printf 'boot_id=not-this-boot\nwritten=%s\npaused_at=2026-01-02T03:04:05Z\npanes=%s\n' "$(date +%s)" "$HOME/.claude/salamander-reboot-panes.tsv" > "$RM"
NDONE=$(ls "$RM".done-* 2>/dev/null | wc -l)
out=$(SALA_BOOT_ID=boot-now SALA_REBOOT_BOOT_WAIT=-29 SALA_REBOOT_BOOT_GIVEUP=1 SALA_REBOOT_HOOKS="d=$HOME/hook-dead" "$SALA" reboot --after-boot 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -e "$RM" ] && [ "$(ls "$RM".done-* 2>/dev/null | wc -l)" -gt "$NDONE" ] && ok "gave up on a hook that never came up: marker retired (a .done- file), rc 0" || bad "give-up: rc=$rc marker=$([ -e "$RM" ] && echo kept || echo gone) $out"
[ "$(_kv_first "$RS" step)" = boot-waiting ] && [ -z "$(_kv_first "$RS" booted_at)" ] && ok "state: step=boot-waiting, no booted_at" || bad "state after give-up: $(<"$RS")"
sl=$(status_line "d=$HOME/hook-dead")
[ "$sl" = "last run: --go · paused at 2026-01-02T03:04:05Z · step boot-waiting" ] && ok "status after the give-up: step boot-waiting" || bad "status after the give-up: $sl"

# the give-up does not hold a session note back (note --deliver skips while a marker from an earlier boot exists), and --resume still
# finishes the run without a marker: a hook that stays down until --resume starts it
echo "== give-up, then a saved note delivers, then --resume finishes the hook"
UN=ffffffff-0000-4000-8000-000000000030; SOCKLOG="$HOME/sock.log"; : > "$SOCKLOG"
printf 'boot_id=not-this-boot\nwritten=%s\npaused_at=2026-01-02T03:04:05Z\npanes=%s\n' "$(date +%s)" "$HOME/.claude/salamander-reboot-panes.tsv" > "$RM"
printf 'mode=--go\npaused_at=2026-01-02T03:04:05Z\nstep=rebooting\n' > "$RS"; printf 'boot-later\n' > "$HOME/.claude/salamander-boot-revive"
rm -f "$HOME/late.started"; cat > "$HOME/hook-late" <<'EOF3'
#!/usr/bin/env bash
# stays down: its start does nothing (the boot half's start) unless HOOK_LATE_UP is set (the --resume run sets it)
case "$1" in status) [ -e "$HOME/late.started" ] && { echo running; exit 0; }; echo stopped; exit 3;; start) [ -n "${HOOK_LATE_UP:-}" ] && touch "$HOME/late.started"; echo started; exit 0;; esac; echo "$1"; exit 0
EOF3
chmod +x "$HOME/hook-late"
out=$(SALA_BOOT_ID=boot-later SALA_REBOOT_BOOT_WAIT=-29 SALA_REBOOT_BOOT_GIVEUP=1 SALA_REBOOT_HOOKS="d=$HOME/hook-late" "$SALA" reboot --after-boot 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -e "$RM" ] && [ "$(_kv_first "$RS" step)" = boot-waiting ] && [ ! -e "$HOME/late.started" ] && ok "gave up again (the hook never started): no marker, step boot-waiting" || bad "second give-up: rc=$rc step=$(_kv_first "$RS" step) marker=$([ -e "$RM" ] && echo kept || echo gone) $out"
$T new-session -d -s sala-test-n -c "$HOME" -e FAKE_SESSION_ID="$UN" -e FAKE_NAME=sala-test-n -e FAKE_LOG="$FAKE_LOG" -e FAKE_SOCK_LOG="$SOCKLOG"; $T send-keys -t sala-test-n 'claude' Enter
fake_up sala-test-n || bad "the session for the note did not come up"
printf 'rb-giveup-1\tsala-test-n\t%s\t%s\t1\t0\t0\tcheck the hook after the give-up\n' "$UN" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$SALA_LOG_DIR/salamander-notes.tsv"
"$SALA" note --deliver >/dev/null 2>&1
[ "$(grep -c "^$UN .*rb-giveup-1" "$SOCKLOG" 2>/dev/null)" -ge 1 ] && ok "the saved note delivered with a normal note --deliver after the give-up" || bad "note not delivered: $(<"$SOCKLOG")"
out=$(HOOK_LATE_UP=1 SALA_REBOOT_HOOKS="d=$HOME/hook-late" "$SALA" reboot --resume 2>&1); rc=$?; echo "$out" | sed 's/^/    /'
[ "$rc" = 0 ] && [ -e "$HOME/late.started" ] && [ "$(_kv_first "$RS" step)" = resumed ] && [ ! -e "$RM" ] && ok "--resume after the give-up: the hook started, step resumed (rc 0)" || bad "--resume: rc=$rc step=$(_kv_first "$RS" step) $out"
kill_wait sala-test-n

# an in-progress step with no marker, last written before this boot, is a run that never finished: --status says so in words and leaves the file alone
SAVED_RS=$(<"$RS"); rm -f "$RM"
OLDLINE="last run: --go · paused at 2026-01-02T03:04:05Z · step rebooting (an older run that did not finish; no reboot is waiting)"
printf 'mode=--go\npaused_at=2026-01-02T03:04:05Z\nstep=rebooting\n' > "$RS"; touch -d '2020-01-01 00:00:00 UTC' "$RS"; before=$(cksum < "$RS"); mt=$(stat -c %Y "$RS")
[ "$(status_line)" = "$OLDLINE" ] && ok "step rebooting, no marker, state older than this boot: says it did not finish and no reboot is waiting" || bad "old rebooting state: $(status_line)"
[ "$(cksum < "$RS")" = "$before" ] && [ "$(stat -c %Y "$RS")" = "$mt" ] && ok "--status left the state file as it was (content and time)" || bad "state file changed: $(<"$RS")"
for st in pause drain flush dry-resume; do
    printf 'mode=--dry-run\npaused_at=2026-01-02T03:04:05Z\nstep=%s\n' "$st" > "$RS"; touch -d '2020-01-01 00:00:00 UTC' "$RS"
    [ "$(status_line)" = "last run: --dry-run · paused at 2026-01-02T03:04:05Z · step $st (an older run that did not finish; no reboot is waiting)" ] && ok "step $st, old, no marker: the same words" || bad "old $st state: $(status_line)"
done
printf 'mode=--go\npaused_at=2026-01-02T03:04:05Z\nstep=rebooting\n' > "$RS"; touch -d '2020-01-01 00:00:00 UTC' "$RS"; printf 'boot_id=other-boot\nwritten=%s\npaused_at=2026-01-02T03:04:05Z\npanes=%s\n' "$(date +%s)" "$HOME/.claude/salamander-reboot-panes.tsv" > "$RM"
[ "$(status_line)" = "last run: --go · paused at 2026-01-02T03:04:05Z · step rebooting" ] && ok "the marker present (a reboot is waiting for its boot half): the line as before" || bad "old state with a marker: $(status_line)"
rm -f "$RM"; printf 'mode=--go\npaused_at=2026-01-02T03:04:05Z\nstep=rebooting\n' > "$RS"
[ "$(status_line)" = "last run: --go · paused at 2026-01-02T03:04:05Z · step rebooting" ] && ok "a state written after this boot (a run in progress now): the line as before" || bad "fresh rebooting state: $(status_line)"
for st in booted boot-waiting halted done resumed; do
    printf 'mode=--go\npaused_at=2026-01-02T03:04:05Z\nstep=%s\n' "$st" > "$RS"; touch -d '2020-01-01 00:00:00 UTC' "$RS"
    [ "$(status_line)" = "last run: --go · paused at 2026-01-02T03:04:05Z · step $st" ] && ok "step $st, old, no marker: a finished record, the line as before" || bad "old $st state: $(status_line)"
done
printf '%s\n' "$SAVED_RS" > "$RS"   # the state as the give-up left it (step boot-waiting, then --resume: resumed); no marker, as the boot half leaves it


echo "== map gaps (2026-10-08): a rename of a session the map does not have is refused, up front"
UR=ffffffff-0000-4000-8000-000000000005 UR2=ffffffff-0000-4000-8000-000000000006 UD=ffffffff-0000-4000-8000-000000000007 UO=ffffffff-0000-4000-8000-000000000008
setname() { python3 - "$(regfile "$1")" "$2" <<'PY'
import json, sys; p = sys.argv[1]; d = json.load(open(p)); d["name"] = sys.argv[2]; json.dump(d, open(p, "w"))
PY
}
hand sala-test-r "$UR" "$HOME"; fake_up sala-test-r; setname sala-test-r sala-test-r2   # /renamed by hand: nothing to type
out=$("$SALA" rename sala-test-r sala-test-r2 2>&1); rc=$?
[ "$rc" = 4 ] && echo "$out" | grep -q "'sala-test-r' is not in the pane map .*sala adopt sala-test-r first" && ok "refused (rc 4): $(echo "$out" | tail -1 | cut -c1-90)…" || bad "rename of an unmapped session: rc=$rc $out"
tmux has-session -t =sala-test-r 2>/dev/null && ! tmux has-session -t =sala-test-r2 2>/dev/null && [ -z "$(row sala-test-r)$(row sala-test-r2)" ] && ok "nothing half done: the tmux session keeps its name, no row added" || bad "after the refusal: $(tmux ls -F '#{session_name}' | paste -sd' ') / $(row sala-test-r2)"
ledger_write rename sala-test-r sala-test-r2 "$UR" "$HOME" 2>/dev/null; rc=$?
[ "$rc" = 2 ] && [ -z "$(row sala-test-r2)" ] && [ "$(logn 'refused(rename)' sala-test-r)" = 1 ] && ok "the ledger refuses it too (rc 2, a refused(rename) line), no row" || bad "direct rename: rc=$rc row=$(row sala-test-r2) log: $(tail -1 "$LOG")"
echo "== adopt, then the rename works"
"$SALA" adopt sala-test-r >/dev/null 2>&1
out=$(SALA_SESSION_URL= "$SALA" rename sala-test-r sala-test-r2 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(row sala-test-r2)" = "sala-test-r2	$UR	sala-test-r2	$HOME" ] && [ -z "$(row sala-test-r)" ] && ok "adopted, then renamed: one row, under the new name" || bad "adopt then rename: rc=$rc $out / $(row sala-test-r2)"
echo "$out" | grep -qx "✅ 'sala-test-r' is now 'sala-test-r2' · https://claude.ai/code/session_01FAKE" && ok "SALA_SESSION_URL empty: the notice keeps the claude.ai link" || bad "rename notice, empty template: $(echo "$out" | grep -E '^✅|^⚠' | tail -1)"

echo "== follow: never onto a conversation another row carries"
hand sala-test-d "$UD" "$HOME/work-c"; fake_up sala-test-d; "$SALA" adopt sala-test-d >/dev/null 2>&1
relaunch_on sala-test-r2 "$UD"
out=$("$SALA" revive --save-map 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(row sala-test-r2 | cut -f2)" = "$UR" ] && [ "$(row sala-test-d | cut -f2)" = "$UD" ] && ok "refused: sala-test-r2 keeps $UR, rc 0 ($out)" || bad "dup follow: rc=$rc $out / $(row sala-test-r2)"
[ "$(logn 'refused(follow)' sala-test-r2)" = 1 ] && grep -q "	refused(follow)	sala-test-r2	$UR → $UD: that conversation is already the row of sala-test-d	" "$LOG" && ok "one refused(follow) line naming both sessions" || bad "log: $(tail -2 "$LOG")"
"$SALA" revive --save-map >/dev/null 2>&1; [ "$(logn 'refused(follow)' sala-test-r2)" = 1 ] && ok "a second save refuses again without a second line" || bad "refused lines: $(logn 'refused(follow)' sala-test-r2)"
ledger_write follow sala-test-r2 "$UD" 2>/dev/null; rc=$?; [ "$rc" = 2 ] && [ "$(row sala-test-r2 | cut -f2)" = "$UR" ] && ok "a direct follow is refused (rc 2)" || bad "direct follow: rc=$rc"
ledger_freeze recycle $$ >/dev/null; "$SALA" revive --save-map >/dev/null 2>&1
grep -q "^sala-test-r2	$UD	" "$SALA_LEDGER_DEFERRED" 2>/dev/null && ok "under a freeze the follow is deferred" || bad "not deferred: $(slurp "$SALA_LEDGER_DEFERRED")"
ledger_unfreeze test >/dev/null 2>&1
[ "$(row sala-test-r2 | cut -f2)" = "$UR" ] && grep '	unfreeze	' "$LOG" | tail -1 | grep -q '; 0 deferred follow(s) applied' && ok "and refused at the unfreeze: 0 deferred follow(s) applied" || bad "after the unfreeze: $(row sala-test-r2) / $(grep '	unfreeze	' "$LOG" | tail -1)"

echo "== the fleet's tmux server only: revive, snapshot and map writes leave any other server alone"
relaunch_on sala-test-r2 "$UR2"   # a follow is due
cp "$MAP" "$HOME/map.before"
out=$(SALA_TMUX_SOCKET=/nonexistent/fleet "$SALA" revive --save-map 2>&1); rc=$?
[ "$rc" = 0 ] && same_file "$MAP" "$HOME/map.before" && grep -q "	skipped(revive --save-map)	-	not the fleet's tmux server: .*$SOCK (the fleet's is /nonexistent/fleet)	" "$LOG" && ok "another fleet socket: --save-map leaves (rc 0), map untouched, one skipped line" || bad "save-map off the fleet: rc=$rc $out / log: $(tail -1 "$LOG")"
# the 22:03 shape: a hook job of a probe server (tmux gives it TMUX=<probe socket>); started without the suite's tmux wrapper
PT="env -u BASH_FUNC_tmux%% tmux -L $SOCK-probe -f /dev/null"
$PT new-session -d -s probe -c "$HOME" && $PT run-shell "'$SALA' revive --save-map; echo rc=\$? > '$HOME/probe.rc'"
[ "$(slurp "$HOME/probe.rc")" = rc=0 ] && same_file "$MAP" "$HOME/map.before" && grep -q "	skipped(revive --save-map)	-	not the fleet's tmux server: .*$SOCK-probe " "$LOG" && ok "run as a probe server's hook: skipped, map untouched" || bad "probe hook: $(slurp "$HOME/probe.rc") / log: $(tail -1 "$LOG")"
$PT kill-server 2>/dev/null; tmux_socket_rm "$SOCK-probe"
out=$("$SALA" revive --save-map 2>&1); [ "$(row sala-test-r2 | cut -f2)" = "$UR2" ] && ok "on the fleet's server the same save follows ($out)" || bad "fleet save-map: $out / $(row sala-test-r2)"
rm -f "$HOME/snap.done"; SALA_TMUX_SOCKET=/nonexistent/fleet SALA_SNAPSHOT_CMD="touch $HOME/snap.done" "$SALA" snapshot --now; rc=$?
[ "$rc" = 0 ] && [ ! -e "$HOME/snap.done" ] && grep -q "	skipped(snapshot)	-	" "$LOG" && ok "snapshot --now off the fleet: nothing saved (rc 0), one skipped line" || bad "snapshot off the fleet: rc=$rc saved=$([ -e "$HOME/snap.done" ] && echo yes || echo no)"
SALA_SNAPSHOT_CMD="touch $HOME/snap.done" "$SALA" snapshot --now; [ -e "$HOME/snap.done" ] && ok "on the fleet's server it saves" || bad "snapshot on the fleet did not save"
SALA_TMUX_SOCKET=/nonexistent/fleet ledger_write add sala-test-z "$UX" 2>/dev/null; rc=$?
[ "$rc" = 2 ] && [ -z "$(row sala-test-z)" ] && grep -q "	refused(add)	sala-test-z	not the fleet's tmux server: " "$LOG" && ok "a map write off the fleet is refused (rc 2) with a log line" || bad "add off the fleet: rc=$rc log: $(tail -1 "$LOG")"

echo "== a claude on a probe server whose pane id is a fleet pane's (a probe's %1 read as a fleet session)"
UPF=ffffffff-0000-4000-8000-000000000011 UPR=ffffffff-0000-4000-8000-000000000012
hand sala-test-pf "$UPF" "$HOME"; fake_up sala-test-pf; "$SALA" adopt sala-test-pf >/dev/null 2>&1
FP=$(tmux list-panes -t =sala-test-pf -F '#{pane_id}' | head -1)
PT="env -u BASH_FUNC_tmux%% tmux -L $SOCK-probe -f /dev/null"; pp=""
for i in $(seq 0 60); do $PT new-session -d -s "p$i" -c "$HOME" -e FAKE_SESSION_ID="$UPR" -e FAKE_NAME=sala-test-probe -e FAKE_LOG="$FAKE_LOG"; pp=$($PT list-panes -t "=p$i" -F '#{pane_id}'); [ "$pp" = "$FP" ] && break; done
[ "$pp" = "$FP" ] && $PT send-keys -t "$pp" claude Enter && fake_up sala-test-probe && ok "a probe claude in the probe server's $pp, the fleet's sala-test-pf is $FP" || bad "no probe pane $FP (last $pp)"
pf=$(grep -l "\"sessionId\":\"$UPR\"" "$HOME"/.claude/sessions/*.json | head -1)
python3 - "$pf" <<'PY2'
import json, sys; p = sys.argv[1]; d = json.load(open(p)); d["name"] = "sala-test-probe"; d["nameSource"] = "user"; json.dump(d, open(p, "w"))
PY2
"$SALA" rename --sync >/dev/null 2>&1
tmux has-session -t =sala-test-pf 2>/dev/null && ! grep -q "'sala-test-pf' → " "$SALA_LOG_DIR/salamander-rename.log" 2>/dev/null \
    && ok "rename --sync: the probe's name is not taken for a hand rename of sala-test-pf" || bad "sync followed the probe: $(grep sala-test-pf "$SALA_LOG_DIR/salamander-rename.log" | tail -1)"
"$SALA" revive --save-map >/dev/null 2>&1
[ "$(row sala-test-pf | cut -f2)" = "$UPF" ] && ok "--save-map: sala-test-pf's row keeps its conversation (no follow onto the probe's)" || bad "row followed the probe: $(row sala-test-pf)"
$PT kill-server 2>/dev/null; tmux_socket_rm "$SOCK-probe"

echo "== forget-row of an orphan row (its tmux session gone): the row alone; retire refuses it and names forget-row"
hand sala-test-o "$UO" "$HOME"; fake_up sala-test-o; "$SALA" adopt sala-test-o >/dev/null 2>&1; kill_wait sala-test-o
[ -n "$(row sala-test-o)" ] || bad "no row for sala-test-o to start from"
out=$("$SALA" retire sala-test-o 2>&1); rc=$?
[ "$rc" != 0 ] && [ -n "$(row sala-test-o)" ] && echo "$out" | grep -q "sala forget-row sala-test-o" && ok "retire of an orphan row: refused, forget-row named, the row kept" || bad "retire orphan: rc=$rc $out"
out=$("$SALA" forget-row sala-test-o 2>&1); rc=$?; echo "$out" | sed 's/^/    /'
[ "$rc" = 0 ] && [ -z "$(row sala-test-o)" ] && echo "$out" | grep -q "its pane-map row removed (nothing killed, no /exit, nothing archived on claude.ai)" && echo "$out" | grep -q "claude --resume $UO" && ok "row dropped, said so, the transcript named" || bad "orphan forget-row: rc=$rc"
[ "$(logn retire sala-test-o)" = 1 ] && ok "one retire line in the ledger log" || bad "retire lines: $(logn retire sala-test-o)"
out=$("$SALA" forget-row sala-test-o 2>&1); rc=$?; [ "$rc" != 0 ] && echo "$out" | grep -q "no pane-map row for 'sala-test-o'" && ok "neither a session nor a row: still an error" || bad "forget-row of nothing: rc=$rc $out"

echo "== retire never archives by a map conversation id another row carries"
mkdir -p "$HOME/.claude/projects/-shared"; printf '{"type":"remote_session_change","url":"https://claude.ai/code/session_01SHARED"}\n' > "$HOME/.claude/projects/-shared/$UD.jsonl"
hand sala-test-s ffffffff-0000-4000-8000-000000000020 "$HOME"; fake_up sala-test-s
python3 - "$(regfile sala-test-s)" <<'PY3'   # a Claude whose registry file names no conversation: retire falls back to the map's id
import json, sys; p = sys.argv[1]; d = json.load(open(p)); d.pop("sessionId", None); json.dump(d, open(p, "w"))
PY3
printf 'sala-test-s\t%s\tsala-test-s\t%s\n' "$UD" "$HOME" >> "$MAP"   # by hand: the duplicate a scrambled follow left (2026-10-08)
out=$("$SALA" retire sala-test-s 2>&1); rc=$?; echo "$out" | sed 's/^/    /'
echo "$out" | grep -q "not archiving on claude.ai: conversation $UD (from the pane map) is also the row of sala-test-d" && ! echo "$out" | grep -q session_01SHARED && ok "warned, nothing archived" || bad "shared uuid retire: rc=$rc"
[ -z "$(row sala-test-s)" ] && [ "$(row sala-test-d | cut -f2)" = "$UD" ] && ! tmux has-session -t =sala-test-s 2>/dev/null && ok "sala-test-s retired (session killed, row gone); sala-test-d's row kept" || bad "after the retire: $(<"$MAP")"

echo "== a relaunch writes a folder only when --cwd names it (common.sh, THE FOLDER OF A RELAUNCH; the wake and the queue: sleepverbs.sh)"
UF=ffffffff-0000-4000-8000-000000000031
NEW="$HOME/new role's \$HOME; (a) & \"b\" c\\d"; NEW2="$HOME/second role"; mkdir -p "$HOME/saved" "$HOME/wt" "$NEW" "$NEW2"
hand sala-test-f "$UF" "$HOME/saved"; fake_up sala-test-f; "$SALA" adopt sala-test-f >/dev/null 2>&1
frow() { printf 'sala-test-f\t%s\tsala-test-f\t%s' "$UF" "$1"; }                      # <folder> → the row f should have
rowis() { [ "$(row sala-test-f)" = "$(frow "$1")" ]; }                                # <folder>
fpane() { tmux display -p -t sala-test-f '#{pane_current_path}'; }
fcwd() { readlink "/proc/$(pane_claude sala-test-f)/cwd" 2>/dev/null; }               # the folder the claude of f runs in
fstarts() { grep -c "^start $UF " "$FAKE_LOG"; }
recreate_f() {  # <folder> [tmux -e options…] → f as tmux-resurrect leaves it after a reboot: a bare shell in <folder>
    local d=$1; shift; kill_wait sala-test-f 2>/dev/null
    $T new-session -d -s sala-test-f -c "$d" -e FAKE_SESSION_ID="$UF" -e FAKE_NAME=sala-test-f -e FAKE_LOG="$FAKE_LOG" "$@"
    waitfor '[ -n "$(fpane)" ]' 20; }
revf() { f0=$(fstarts); out=$("$SALA" revive "$@" 2>&1); rc=$?; }                     # <revive arguments…> → out, rc, f0
back() { [ "$rc" = 0 ] && [ "$(fstarts)" = $((f0 + 1)) ]; }                           # → the last revive started the conversation once
untouched() { rowis "$1" && [ "$(fstarts)" = "$f0" ]; }                               # <folder> → the row as it was and no start
rowis "$HOME/saved" || bad "setup: row $(row sala-test-f)"

nf=$(logn follow sala-test-f)
rmdir "$HOME/saved"; recreate_f "$HOME"; revf --only sala-test-f
back && [ "$(fcwd)" = "$HOME" ] && rowis "$HOME/saved" && ok "(A) saved folder gone, the pane recreated in \$HOME: a plain revive leaves the row" || bad "(A): rc=$rc row=$(row sala-test-f) $out"
mkdir -p "$HOME/saved"; recreate_f "$HOME/wt"; revf --only sala-test-f
back && [ "$(fcwd)" = "$HOME/saved" ] && rowis "$HOME/saved" && ok "(B) the pane recreated in a worktree: a plain revive starts in the row's folder and leaves the row" || bad "(B): rc=$rc row=$(row sala-test-f) $out"
kill_wait sala-test-f; rmdir "$HOME/wt"; "$SALA" restore sala-test-f >/dev/null 2>&1; waitfor '[ -n "$(pane_claude sala-test-f)" ]' 40
[ "$(fpane)" = "$HOME/saved" ] && rowis "$HOME/saved" && ok "(B) the worktree removed later: restore starts in the saved folder" || bad "(B) restore: pane=$(fpane) row=$(row sala-test-f)"
c=$(pane_claude sala-test-f); tmux send-keys -t sala-test-f '/exit' Enter; waitfor "! kill -0 $c 2>/dev/null" 20
tmux send-keys -t sala-test-f "cd '$HOME/work-a' && claude --resume $UF" Enter; waitfor '[ "$(fcwd)" = "$HOME/work-a" ]' 20
revf --only sala-test-f --force; back && rowis "$HOME/saved" && [ "$(logn follow sala-test-f)" = "$nf" ] && ok "a claude moved by hand and relaunched without --cwd: no folder written, no ledger line" || bad "plain --force: rc=$rc row=$(row sala-test-f) $out"

revf --only sala-test-f --force --cwd "$NEW" --dry-run
[ "$rc" = 0 ] && has "$out" "pane-map folder $HOME/saved → $NEW" && untouched "$HOME/saved" && ok "--cwd --dry-run: the plan shows old → new, nothing relaunched or written" || bad "dry: rc=$rc row=$(row sala-test-f) $out"
revf --only sala-test-f --force --cwd "$NEW"
back && [ "$(fcwd)" = "$NEW" ] && rowis "$NEW" && has "$out" "pane-map folder $HOME/saved → $NEW" && [ "$(logn follow sala-test-f)" = $((nf + 1)) ] && ok "--force --cwd: relaunched in that folder (spaces, quotes, a backslash, \$ ; & in its name), the row carries it, one ledger line" || bad "--cwd: rc=$rc cwd=$(fcwd) row=$(row sala-test-f) $out"
kill_wait sala-test-f; "$SALA" restore sala-test-f >/dev/null 2>&1; waitfor '[ -n "$(pane_claude sala-test-f)" ]' 40
[ "$(fpane)" = "$NEW" ] && [ "$(fcwd)" = "$NEW" ] && rowis "$NEW" && ok "a later restore starts there" || bad "restore after --cwd: pane=$(fpane) row=$(row sala-test-f)"
recreate_f "$HOME"; revf --only sala-test-f --cwd "$NEW2"
back && [ "$(fcwd)" = "$NEW2" ] && rowis "$NEW2" && ok "--cwd on a pane at a shell: resumed in the folder and written" || bad "shell pane: rc=$rc cwd=$(fcwd) row=$(row sala-test-f) $out"
kill_wait sala-test-f; revf --only sala-test-f --cwd "$NEW" --dry-run
[ "$rc" = 0 ] && has "$out" "would create it" && has "$out" "pane-map folder $NEW2 → $NEW" && ! tmux has-session -t =sala-test-f 2>/dev/null && untouched "$NEW2" && ok "tmux session gone, dry run: old → new, nothing created" || bad "gone dry: rc=$rc $out"
revf --only sala-test-f --cwd "$NEW"
back && [ "$(fpane)" = "$NEW" ] && [ "$(fcwd)" = "$NEW" ] && rowis "$NEW" && ok "tmux session gone: created in the folder, resumed and written" || bad "gone: rc=$rc pane=$(fpane) row=$(row sala-test-f) $out"
recreate_f "$HOME" -e FAKE_RESUME_FAIL=1; revf --only sala-test-f --cwd "$NEW2"
[ "$rc" = 1 ] && has "$out" "not relaunched, so the pane-map folder is unchanged" && rowis "$NEW" && ok "a resume that fails writes nothing and says so" || bad "failed resume: rc=$rc row=$(row sala-test-f) $out"
recreate_f "$HOME"; ledger_freeze recycle $$ >/dev/null; revf --only sala-test-f --cwd "$NEW2"
back && rowis "$NEW" && grep -qF "sala-test-f	$UF	$NEW2" "$SALA_LEDGER_DEFERRED" 2>/dev/null && has "$out" "recorded when the freeze lifts" && ok "under a freeze the folder is deferred" || bad "frozen: rc=$rc row=$(row sala-test-f) deferred=$(slurp "$SALA_LEDGER_DEFERRED") $out"
ledger_unfreeze test >/dev/null 2>&1; rowis "$NEW2" && ok "and written at the unfreeze, the name unchanged" || bad "after the unfreeze: $(row sala-test-f)"
ledger_freeze recycle $$ >/dev/null; ledger_cwd sala-test-f "$UF" "$NEW"; ledger_cwd sala-test-f "$UF" "$NEW2"; ledger_unfreeze test >/dev/null 2>&1
rowis "$NEW2" && ok "frozen, moved and then back in the row's own folder: the later one wins" || bad "superseded: $(row sala-test-f)"

revf --only sala-test-f --dry-run
refused() {  # <what the refusal says> <revive arguments…> → refused, nothing started, the row as it was
    local want=$1; shift; revf "$@"
    [ "$rc" != 0 ] && has "$out" "$want" && untouched "$NEW2" && ok "refused: $* → $want" || bad "$*: rc=$rc row=$(row sala-test-f) $out"; }
refused "exactly one --only" --cwd "$NEW"
refused "exactly one --only" --force --cwd "$NEW"
refused "exactly one --only" --only sala-test-f --only sala-test-m --cwd "$NEW"
refused "needs an absolute path" --only sala-test-f --cwd saved
refused "not an existing directory" --only sala-test-f --cwd "$HOME/no-such-folder"
refused "not an existing directory" --only sala-test-f --cwd "$FAKE_LOG"
refused "needs a directory" --only sala-test-f --cwd
refused "control character" --only sala-test-f --cwd "$HOME/a"$'\t'"b"
refused "--cwd is given once" --only sala-test-f --cwd "$NEW" --cwd "$NEW2"
refused "does not go with --self" --cwd "$NEW" --self
mkdir -p "$HOME/shut"; chmod 000 "$HOME/shut"
if [ -r "$HOME/shut" ]; then echo "  (the unreadable folder case is skipped: this user reads a mode-000 folder)"; else refused "cannot be read and entered" --only sala-test-f --cwd "$HOME/shut"; fi
chmod 755 "$HOME/shut"
refused "not in the pane map" --only sala-test-nosuch --cwd "$NEW"
tmux has-session -t =sala-test-nosuch 2>/dev/null && bad "a session with no row was created" || ok "a name with no row: no tmux session is created for it"
[ "$fail" = 0 ] && echo "PASS" || { echo "FAIL"; exit 1; }
