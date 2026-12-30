#!/usr/bin/env bash
# The owner record and the start gate (lib/owner.py, lib/common.sh owner_start_ok; SALA_OWNER_GATE, off by default): with the gate on, this machine starts a claude
# only for a session whose record names this machine. What is checked:
#  - off (the default): a revive resumes as before and stackshot is never asked;
#  - `salamander owner claim` records the sessions of this machine's pane map only; `salamander owner` lists;
#  - on: revive resumes this machine's session, and leaves another machine's, a moving one and one with no record at their shells, each with the reason;
#  - stackshot not answering: the answer of this boot still restarts a session; after a reboot (another boot id), after a stop and resume (the hardware clock moved on alone)
#    or with no hardware clock to read, nothing starts;
#  - restore makes no tmux session, wake leaves the sleeper asleep, the watch revives only this machine's bare pane, sdk-pane does not start;
#  - unpark leaves another machine's parked pane as it is, and revive --self schedules no worker for it;
#  - spawn claims a new name and makes no pane for a name another machine owns;
#  - the watch's deferred heal tries only this machine's session;
#  - a spawn that makes no session (registration refused, mandate not written, tmux failing) leaves no record it made;
#  - rename moves the record with the session, and renames nothing when the new name is taken;
#  - --take-over: a moved record starts with no takeover; a silent machine's session is taken by revive and wake, a reporting one's never; the watch ends this
#    machine's claude for a session taken over, and leaves one merely moved.
# SAFETY: every kill is one pid whose /proc/<pid>/exe is this suite's compiled fake claude; the tmux server is a private socket (tmux -L sala-owner-<pid> -f /dev/null),
# HOME is a mktemp -d, the server is tests/fake-owner-client.py. Usage: bash tests/owner.sh (exit 0 = pass)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_SET SALA_SET_SELF SALA_RECYCLE SALA_RETRY_WORKER SALA_LOCK_WHO SALA_LOCK_WAIT SALA_RELAUNCH_KIND \
      SALA_FLEET_HOSTS SALA_CGROUP_FILE SALA_OP_QUEUE SALA_NO_RELAUNCH SALA_BOOT_ID SALA_CONFIG SALA_BARE_REVIVE SALA_OWNER_GATE SALA_SESSION_ID
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
HOME=$(mktemp -d) || exit 1; export HOME SALA_TZ=Etc/UTC SALA_CONFIG=/dev/null
case "$HOME" in /tmp/*|"${TMPDIR:-/tmp}"/*) ;; *) echo "owner: HOME is not a temporary directory ($HOME) - refusing to run"; exit 1;; esac
exec {HOME_FD}<"$HOME" && flock -n "$HOME_FD"   # held while the suite runs, so an age sweep of /tmp leaves the folder
SOCK="sala-owner-$$"; T="tmux -L $SOCK -f /dev/null"; FAKEBIN="$HOME/.local/share/claude/versions/9.9.9"
cleanup() {
    local p
    $T kill-server 2>/dev/null; tmux_socket_rm; sleep 1
    for p in /proc/[0-9]*; do [ "$FAKEBIN" -ef "$p/exe" ] && kill -9 "${p#/proc/}" 2>/dev/null; done
    rm -rf "$HOME" 2>/dev/null; true
}; trap cleanup EXIT
as_op_unit
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects/x" "$HOME/.local/bin" "$HOME/.local/share/tmux/resurrect" "$HOME/.local/share/claude/versions" "$HOME/srv"
touch "$HOME/.claude/salamander-rc.stopped"
fake_claude "$FAKEBIN" || exit 1
ln -s "$FAKEBIN" "$HOME/.local/bin/claude"
printf '#!/bin/sh\nexit 0\n' > "$HOME/.local/bin/systemd-run"
cat > "$HOME/.local/bin/systemctl" <<'EOF'
#!/bin/bash
case "$*" in *is-active*) exit 3 ;; *is-system-running*) echo running; exit 0 ;; *cat*tmux.service*) exit 1 ;; *) exit 0 ;; esac
EOF
chmod +x "$HOME/.local/bin/systemd-run" "$HOME/.local/bin/systemctl"
export PATH="$HOME/.local/bin:$PATH" FAKE_LOG="$HOME/fake.log" FAKE_TYPED_LOG="$HOME/typed.log"
export SALA_NOTIFY_CMD="cat >> $HOME/posts.txt"
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_AUTO_UPDATE=off SALA_AUTO_RECYCLE=off SALA_AGENT_CHECK=off
export SALA_LIMIT_ALERT=off SALA_LIMIT_RESUME=off SALA_STUCK_POST=off
export FAKE_OWNER_DIR="$HOME/srv" SALA_STACKSHOT_CLIENT="$ROOT/tests/fake-owner-client.py" SALA_BOOT_ID=boot-one
export SALA_OWNER_RTC="$HOME/rtc"
clock() { awk -v ahead="${1:-0}" '{printf "%d\n", 1000000000 + $1 + ahead}' /proc/uptime > "$SALA_OWNER_RTC"; }   # a hardware clock that keeps step with the kernel's, or is <ahead> seconds past it
clock
SALA="$ROOT/bin/salamander"
export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"
WLOG="$HOME/.claude/salamander-watch.log"; : > "$WLOG"
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux
. "$LIB_COMMON"

N=sala-test
mk() { $T new-session -d -s "$N-$1" -c "$HOME" -e FAKE_SESSION_ID="$2" -e FAKE_NAME="$N-$1" -e FAKE_LOG="$FAKE_LOG"; $T send-keys -t "$N-$1" 'claude' Enter; }
hasclaude() { local pp; pp=$($T list-panes -t "=$N-$1" -F '#{pane_pid}' 2>/dev/null | head -1); [ -n "$pp" ] && [ -n "$(claude_pid_under "$pp" 2>/dev/null)" ]; }
killfake() {
    local pp p; pp=$($T list-panes -t "=$N-$1" -F '#{pane_pid}' 2>/dev/null | head -1); [ -n "$pp" ] || return 1
    for p in $(pgrep -P "$pp"); do [ "$FAKEBIN" -ef "/proc/$p/exe" ] && kill -9 "$p"; done
    waitfor "! hasclaude $1" 40 || bad "the fake claude of $1 did not die"
}
record() {  # <suffix> <machine> <state>: the server's record, written by hand
    python3 - "$FAKE_OWNER_DIR/owners.json" "$N-$1" "$2" "$3" <<'EOF'
import json, sys
path, name, machine, state = sys.argv[1:]
try: owners = json.load(open(path))
except FileNotFoundError: owners = {}
owners[name] = {"machine": machine, "epoch": 1, "state": state}
json.dump(owners, open(path, "w"))
EOF
}
owner_of() { python3 -c 'import json,sys; r=json.load(open(sys.argv[1])).get(sys.argv[2]); print(r["machine"] if r else "-")' "$FAKE_OWNER_DIR/owners.json" "$1" 2>/dev/null || echo -; }
calls() { [ -f "$FAKE_OWNER_DIR/calls" ] && grep -c . "$FAKE_OWNER_DIR/calls" || echo 0; }
revive() { OUT=$("$SALA" revive --only "$N-$1" 2>&1); }
has() { case "$1" in *"$2"*) return 0;; esac; return 1; }

echo "== setup: private tmux server, isolated HOME, the fake claude (sala-test-a..d), a fake owner server"
mk a "$(uuid 1)"; mk b "$(uuid 2)"; mk c "$(uuid 3)"; mk d "$(uuid 4)"
fake_up $N-a $N-b $N-c $N-d || exit 1
for n in a b c d; do "$SALA" adopt "$N-$n" >/dev/null 2>&1 || bad "adopt $N-$n failed"; done

echo "== the gate off (the default): revive resumes as before, stackshot is not asked"
killfake a; revive a
waitfor 'hasclaude a' 40 && ok "a is back" || bad "a: $OUT"
[ "$(calls)" = 0 ] && ok "no call to the owner record" || bad "calls: $(cat "$FAKE_OWNER_DIR/calls")"

echo "== salamander owner: claim is for this machine's sessions; the list names each owner"
OUT=$("$SALA" owner claim "$N-a" 2>&1); [ "$?" = 0 ] && [ "$(owner_of $N-a)" = box-one ] && ok "claimed a" || bad "claim: $OUT"
OUT=$("$SALA" owner claim "$N-zz" 2>&1); [ "$?" != 0 ] && [ "$(owner_of $N-zz)" = - ] && ok "a name that is not in the pane map is not claimed" || bad "claim zz: $OUT"
record b box-two owned; record c box-one moving
OUT=$("$SALA" owner 2>&1); has "$OUT" "$N-b" && has "$OUT" box-two && has "$OUT" moving && ok "the list shows b on box-two and c moving" || bad "list: $OUT"

export SALA_OWNER_GATE=on
echo "== the gate on: only this machine's session is resumed"
killfake a; killfake b; killfake c; killfake d
revive a; waitfor 'hasclaude a' 40 && ok "a (this machine's) is back" || bad "a: $OUT"
revive b; ! hasclaude b && has "$OUT" "box-two" && ok "b (box-two's) stays at its shell, named" || bad "b: $OUT"
revive c; ! hasclaude c && has "$OUT" "moving" && ok "c (moving) stays at its shell" || bad "c: $OUT"
revive d; ! hasclaude d && has "$OUT" "no owner record" && ok "d (no record) stays at its shell" || bad "d: $OUT"

echo "== stackshot does not answer: this boot's answer restarts a session; after a reboot or a resume nothing starts"
clock; "$SALA" owner >/dev/null 2>&1; touch "$FAKE_OWNER_DIR/down"; killfake a; clock; revive a
waitfor 'hasclaude a' 40 && ok "a restarts on this boot's last answer" || bad "a: $OUT"
killfake a; export SALA_BOOT_ID=boot-two; revive a
! hasclaude a && has "$OUT" "did not answer" && ok "after a reboot a is not started" || bad "a after reboot: $OUT"
export SALA_BOOT_ID=boot-one
killfake a; clock 3600; revive a
! hasclaude a && has "$OUT" "did not answer" && ok "after a stop and resume a is not started on the kept answer" || bad "a after resume: $OUT"
SALA_OWNER_RTC="$HOME/no-clock" revive a
! hasclaude a && has "$OUT" "did not answer" && ok "with no hardware clock a kept answer is not trusted" || bad "a with no clock: $OUT"
clock 3600; rm -f "$FAKE_OWNER_DIR/down"; revive a
waitfor 'hasclaude a' 40 && ok "started once stackshot answers again" || bad "a: $OUT"
touch "$FAKE_OWNER_DIR/down"; killfake a; clock 3600; revive a
waitfor 'hasclaude a' 40 && ok "and the new answer is trusted again" || bad "a after the new answer: $OUT"
clock; rm -f "$FAKE_OWNER_DIR/down"

echo "== the watch heals this machine's bare pane only"
killfake a; export SALA_BARE_GRACE=2 SALA_BARE_RETRY=1
"$SALA" watch >/dev/null 2>&1; sleep 3; "$SALA" watch >/dev/null 2>&1
waitfor 'hasclaude a' 40 && ok "a was healed" || bad "a: $(tail -5 "$WLOG")"
! hasclaude b && ! hasclaude d && grep -q "'$N-b' .*box-two" "$WLOG" && ok "b and d left alone, b's owner in the log" || bad "log: $(grep bare "$WLOG" | tail -6)"
unset SALA_BARE_GRACE SALA_BARE_RETRY

echo "== wake and sdk-pane start nothing for another machine's session"
sleeping_mark "$(uuid 2)" "$N-b"
OUT=$("$SALA" wake "$N-b" 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" box-two && is_sleeping "$N-b" && ! hasclaude b && ok "b stays asleep" || bad "wake (rc=$rc): $OUT"
sleeping_clear "$(uuid 2)"
OUT=$("$SALA" sdk-pane "$(uuid 2)" "$N-b" 2>&1); rc=$?
[ "$rc" = 1 ] && has "$OUT" box-two && ok "sdk-pane refuses" || bad "sdk-pane (rc=$rc): $OUT"

echo "== a move and a machine that is off: a moved record starts as it is; --take-over takes a silent machine's session and no other"
took() { grep -c "^post owner takeover $N-b " "$FAKE_OWNER_DIR/calls"; }
for v in "revive --only $N-b" "wake $N-b"; do
    OUT=$(SALA_OWNER_GATE=off "$SALA" $v --take-over 2>&1); rc=$?
    [ "$rc" != 0 ] && has "$OUT" "needs SALA_OWNER_GATE on" && [ "$(took)" = 0 ] && ok "the gate off: ${v%% *} --take-over is refused" || bad "gate off, $v (rc=$rc): $OUT"
done
record b box-two owned; revive b
! hasclaude b && [ "$(took)" = 0 ] && ok "without --take-over nothing is taken" || bad "no flag: $OUT"
OUT=$("$SALA" revive --only "$N-b" --take-over 2>&1)
! hasclaude b && has "$OUT" "has not been silent" && [ "$(owner_of $N-b)" = box-two ] && ok "its machine reports: revive is refused" || bad "reporting: $OUT"
touch "$FAKE_OWNER_DIR/silent-box-two"
n=$(took); OUT=$("$SALA" revive --only "$N-b" --take-over --dry-run 2>&1)
[ "$(took)" = "$n" ] && [ "$(owner_of $N-b)" = box-two ] && ok "a dry run takes nothing" || bad "dry run: $OUT"
OUT=$("$SALA" revive --only "$N-b" --take-over 2>&1)
waitfor 'hasclaude b' 40 && [ "$(owner_of $N-b)" = box-one ] && ok "its machine is off: revive takes it over and starts it" || bad "revive --take-over: $OUT"
grep "^post owner takeover $N-b " "$FAKE_OWNER_DIR/calls" | tail -1 | grep -q "a direct call with --take-over" && ok "the takeover names its reason" || bad "no reason: $(grep takeover "$FAKE_OWNER_DIR/calls")"
fake_as() { FAKE_OWNER_ME=$1 python3 "$ROOT/tests/fake-owner-client.py" post owner "${@:2}" >/dev/null 2>&1 || bad "as $1: owner $2 was refused"; }
epoch_of() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]]["epoch"])' "$FAKE_OWNER_DIR/owners.json" "$1"; }
# this machine loses b, then the taker does too, and the third renames it: this machine is still to end its claude
touch "$FAKE_OWNER_DIR/silent-box-one"
fake_as box-two takeover "$N-b" "$(epoch_of "$N-b")" "box-one is off"
fake_as box-three takeover "$N-b" "$(epoch_of "$N-b")" "box-two is off"
fake_as box-three rename "$N-b" "$(epoch_of "$N-b")" renamed-since
"$SALA" watch >/dev/null 2>&1
waitfor '! hasclaude b' 40 && ok "taken twice and renamed since: the watch ends the claude under the name it knew" || bad "second takeover: $(cat "$WLOG")"
rm -f "$FAKE_OWNER_DIR/silent-box-one"
python3 -c 'import json,sys; p=sys.argv[1]; o=json.load(open(p)); o.pop("renamed-since", None); json.dump(o, open(p, "w"))' "$FAKE_OWNER_DIR/owners.json"
killfake b; record b box-two owned; sleeping_mark "$(uuid 2)" "$N-b"
OUT=$("$SALA" wake "$N-b" --take-over 2>&1)
waitfor 'hasclaude b' 40 && [ "$(owner_of $N-b)" = box-one ] && ok "wake --take-over" || bad "wake --take-over: $OUT"
killfake b; record b box-one owned; n=$(took); revive b
waitfor 'hasclaude b' 40 && [ "$(took)" = "$n" ] && ok "a moved record starts at once, with no takeover" || bad "moved: $OUT"
rm -f "$FAKE_OWNER_DIR/silent-box-two"
killfake b; record b box-two owned

echo "== the watch of a machine that comes back ends its claude for a session taken over, not for one moved"
waitfor 'hasclaude a' 40
record a box-two owned; "$SALA" watch >/dev/null 2>&1; sleep 2
hasclaude a && ok "moved (no takeover): the claude stays" || bad "moved: $(tail -5 "$WLOG")"
python3 - "$FAKE_OWNER_DIR/owners.json" "$N-a" <<'EOF'
import json, sys
owners = json.load(open(sys.argv[1]))
owners[sys.argv[2]] = {"machine": "box-two", "epoch": 2, "state": "owned", "by": "takeover", "from": "box-one"}
json.dump(owners, open(sys.argv[1], "w"))
EOF
"$SALA" watch >/dev/null 2>&1
waitfor '! hasclaude a' 40 && grep -q "takeover: '$N-a'" "$WLOG" && ok "taken over: ended" || bad "taken over: $(tail -5 "$WLOG")"
record a box-one owned; revive a; waitfor 'hasclaude a' 40

echo "== unpark and revive --self ask too: another machine's session keeps its claude as it is"
waitfor 'hasclaude a' 40
APANE=$($T list-panes -t "=$N-a" -F '#{pane_id}' | head -1)
AROW="$HOME/.claude/sessions/$(claude_pid_under "$($T list-panes -t "=$N-a" -F '#{pane_pid}' | head -1)").json"
parked() {  # <conversation id, or -> : a's registry row says its conversation is parked on that fork (the older CLI's whole id)
    python3 - "$AROW" "$1" <<'EOF'
import json, sys
path, fork = sys.argv[1:]
d = json.load(open(path))
if fork == "-": d.pop("parkedJobId", None)
else: d["parkedJobId"] = fork
json.dump(d, open(path, "w"))
EOF
}
: > "$HOME/.claude/projects/x/$(uuid 9).jsonl"; parked "$(uuid 9)"
record a box-two owned
OUT=$("$SALA" unpark "$N-a" 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" "not unparked" && has "$OUT" box-two && hasclaude a && ok "unpark refuses, the pane's claude stays" || bad "unpark (rc=$rc): $OUT"
OUT=$(TMUX_PANE=$APANE "$SALA" revive --self 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" "--self refused" && has "$OUT" box-two && ! has "$OUT" "self-relaunch scheduled" && ok "revive --self refuses, no worker" || bad "revive --self (rc=$rc): $OUT"
record a box-one owned
OUT=$("$SALA" unpark "$N-a" --dry-run 2>&1)
has "$OUT" "would end fork" && ok "unpark goes on for this machine's session" || bad "unpark, own: $OUT"
OUT=$(TMUX_PANE=$APANE "$SALA" revive --self --dry-run 2>&1)
has "$OUT" "would schedule the self-relaunch" && ok "revive --self goes on for this machine's session" || bad "revive --self, own: $OUT"
parked -

echo "== the watch's deferred heal tries only this machine's session"
waitfor 'hasclaude a' 40
DEFERRED="$SALA_DEFERRED"
deferred() { printf '%s\t%s\t%s\t0\t1\t\n' "$N-a" "$(date +%s)" "scheduled work" > "$DEFERRED"; : > "$WLOG"; "$SALA" watch >/dev/null 2>&1; }   # force=1: tried although it runs the current version
record a box-two owned; deferred
grep -q "^$N-a"$'\t' "$DEFERRED" && ! grep -q "deferred: $N-a is free now" "$WLOG" && hasclaude a && ok "another machine's: listed still, not tried" || bad "deferred, other: $(grep deferred "$WLOG" | tail -4)"
record a box-one owned; deferred
grep -q "deferred: $N-a is free now" "$WLOG" && ok "this machine's: tried" || bad "deferred, own: $(grep deferred "$WLOG" | tail -4)"
rm -f "$DEFERRED"; waitfor 'hasclaude a' 40

echo "== restore makes no session for another machine's row"
$T kill-session -t "=$N-b"
OUT=$("$SALA" restore "$N-b" 2>&1)
! $T has-session -t "=$N-b" 2>/dev/null && has "$OUT" box-two && ok "b is left alone" || bad "restore: $OUT"

echo "== spawn claims a new name; a name another machine owns gets no pane"
record e box-two owned
OUT=$("$SALA" spawn "$N-e" --cwd "$HOME" 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" box-two && ! $T has-session -t "=$N-e" 2>/dev/null && ok "e: refused, no pane" || bad "spawn e (rc=$rc): $OUT"
OUT=$(FAKE_NAME="$N-f" "$SALA" spawn "$N-f" --cwd "$HOME" 2>&1)
$T has-session -t "=$N-f" 2>/dev/null && [ "$(owner_of $N-f)" = box-one ] && ok "f: spawned and claimed" || bad "spawn f: $OUT"

echo "== a spawn that makes no session leaves no record: registration refused, the side mandate not written, tmux failing"
said() { grep -c "^post owner $1" "$FAKE_OWNER_DIR/calls"; }
printf '{"schema":1,"generated":"%s","projects":{"prj_1":{"id":"prj_1","key":"projects/foo","keeper":"gamma-foo","agents":{}}},"by_key":{"projects/foo":"prj_1"}}\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$HOME/record.json"
OUT=$(SALA_AGENT_CHECK=on SALA_PROJECT_RECORD="$HOME/record.json" "$SALA" spawn gamma-foo-regone --project projects/foo --role back --mandate work --cwd "$HOME" 2>&1); rc=$?
[ "$rc" = 6 ] && has "$OUT" "did not register" && [ "$(owner_of gamma-foo-regone)" = - ] && [ "$(said "claim gamma-foo-regone")" = 0 ] && ok "registration refused: nothing claimed" || bad "register (rc=$rc): $OUT"
mkdir -p "$SALA_STATE_DIR"; [ -e "$SALA_STATE_DIR/mandates" ] || : > "$SALA_STATE_DIR/mandates"
OUT=$("$SALA" spawn gamma-foo-side-g02 --side --project projects/foo --item foo#1 --cwd "$HOME" 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" "could not write the side session's mandate" && [ "$(owner_of gamma-foo-side-g02)" = - ] && [ "$(said "claim gamma-foo-side-g02")" = 0 ] && ok "mandate not written: nothing claimed" || bad "mandate (rc=$rc): $OUT"
rm -f "$SALA_STATE_DIR/mandates"
notmux() {  # <spawn's arguments>: spawn with a tmux that makes no session
    ( export SOCK; tmux() { case " $* " in *" new-session "*) return 1 ;; esac; command tmux -L "$SOCK" -f /dev/null "$@"; }; export -f tmux; "$SALA" spawn "$@" 2>&1 )
}
OUT=$(notmux "$N-g3" --cwd "$HOME"); rc=$?
[ "$rc" != 0 ] && has "$OUT" "tmux new-session failed" && [ "$(said "claim $N-g3")" = 1 ] && [ "$(said "release $N-g3 1")" = 1 ] && [ "$(owner_of $N-g3)" = - ] && ok "tmux failed: the claim is released" || bad "tmux (rc=$rc): $OUT"
record g4 box-one owned
OUT=$(notmux "$N-g4" --cwd "$HOME")
[ "$(owner_of $N-g4)" = box-one ] && [ "$(said "release $N-g4")" = 0 ] && ok "a record from before the spawn is kept" || bad "kept: $OUT"
touch "$FAKE_OWNER_DIR/norelease"
OUT=$(notmux "$N-g5" --cwd "$HOME")
[ "$(owner_of $N-g5)" = box-one ] && has "$OUT" "stays with this machine" && ok "a server with no release: the record stays, and spawn says so" || bad "norelease: $OUT"
rm -f "$FAKE_OWNER_DIR/norelease"

echo "== rename takes the record along; a taken name renames nothing"
waitfor 'hasclaude a' 40
OUT=$("$SALA" rename "$N-a" "$N-e" 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" box-two && $T has-session -t "=$N-a" 2>/dev/null && [ "$(owner_of $N-a)" = box-one ] && ok "onto another machine's name: refused, a unchanged" || bad "rename onto e (rc=$rc): $OUT"
# the fake claude takes no /rename: its registry row is given the new name, as the CLI's would be, and sala then types none
python3 - "$HOME/.claude/sessions/$(claude_pid_under "$($T list-panes -t "=$N-a" -F '#{pane_pid}' | head -1)").json" "$N-g" <<'EOF'
import json, sys
path, name = sys.argv[1:]
d = json.load(open(path)); d["name"] = name; json.dump(d, open(path, "w"))
EOF
OUT=$("$SALA" rename "$N-a" "$N-g" 2>&1)
$T has-session -t "=$N-g" 2>/dev/null && [ "$(owner_of $N-g)" = box-one ] && [ "$(owner_of $N-a)" = - ] && ok "renamed, the record with it" || bad "rename: $OUT"

[ "$fail" = 0 ] && echo "owner: pass" || echo "owner: FAIL"
exit $fail
