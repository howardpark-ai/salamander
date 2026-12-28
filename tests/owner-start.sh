#!/usr/bin/env bash
# `salamander owner start NAME` (lib/owner.sh, lib/owner.py by_hand): a person's start of one session while stackshot does not answer and the start gate refuses it.
# What is checked:
#  - refused with the gate off, without a terminal, from a Claude session (its environment, or a `claude` among the ancestors), in a tmux pane nobody is attached to,
#    for a name outside the pane map and for a session whose claude runs;
#  - refused in a detached pane whatever TMUX_PANE says, and to an ancestor whose command line only ends in `owner start NAME`;
#  - refused against an answer of the server (this machine's record, another's, any 4xx; a 5xx is none) and against a kept answer of an earlier boot that names another machine;
#  - nothing starts on any words but `start NAME`, typed under the warning that another machine may still be running it;
#  - confirmed, it starts a bare pane (revive), a session whose tmux session is gone (restore) and a sleeping one (wake), and each attempt is in salamander-owner.log;
#  - afterwards revive and the watch refuse as before: no other path gets through.
# SAFETY: every kill is one pid whose /proc/<pid>/exe is this suite's compiled fake claude; the tmux server is a private socket (tmux -L sala-ownerstart-<pid> -f /dev/null),
# HOME is a mktemp -d, the server is tests/fake-owner-client.py. Usage: bash tests/owner-start.sh (exit 0 = pass)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_SET SALA_SET_SELF SALA_RECYCLE SALA_RETRY_WORKER SALA_LOCK_WHO SALA_LOCK_WAIT SALA_RELAUNCH_KIND \
      SALA_FLEET_HOSTS SALA_CGROUP_FILE SALA_OP_QUEUE SALA_NO_RELAUNCH SALA_BOOT_ID SALA_CONFIG SALA_BARE_REVIVE SALA_OWNER_GATE SALA_SESSION_ID \
      CLAUDECODE CLAUDE_CODE_SESSION_ID
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
HOME=$(mktemp -d) || exit 1; export HOME SALA_TZ=Etc/UTC SALA_CONFIG=/dev/null
case "$HOME" in /tmp/*|"${TMPDIR:-/tmp}"/*) ;; *) echo "owner-start: HOME is not a temporary directory ($HOME) - refusing to run"; exit 1;; esac
exec {HOME_FD}<"$HOME" && flock -n "$HOME_FD"   # held while the suite runs, so an age sweep of /tmp leaves the folder
SOCK="sala-ownerstart-$$"; T="tmux -L $SOCK -f /dev/null"; FAKEBIN="$HOME/.local/share/claude/versions/9.9.9"
cleanup() {
    local p
    $T kill-server 2>/dev/null; tmux_socket_rm; sleep 1
    for p in /proc/[0-9]*; do [ "$FAKEBIN" -ef "$p/exe" ] && kill -9 "${p#/proc/}" 2>/dev/null; done
    rm -rf "$HOME" 2>/dev/null; true
}; trap cleanup EXIT
as_op_unit
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects/x" "$HOME/.local/bin" "$HOME/.local/share/tmux/resurrect" "$HOME/.local/share/claude/versions" "$HOME/srv" "$HOME/asclaude"
touch "$HOME/.claude/salamander-rc.stopped"
cc -o "$FAKEBIN" "$ROOT/tests/fake-claude.c" || exit 1
ln -s "$FAKEBIN" "$HOME/.local/bin/claude"
printf '#!/bin/sh\nexit 0\n' > "$HOME/.local/bin/systemd-run"
cat > "$HOME/.local/bin/systemctl" <<'EOF'
#!/bin/bash
case "$*" in *is-active*) exit 3 ;; *is-system-running*) echo running; exit 0 ;; *cat*tmux.service*) exit 1 ;; *) exit 0 ;; esac
EOF
chmod +x "$HOME/.local/bin/systemd-run" "$HOME/.local/bin/systemctl"
cp "$(command -v bash)" "$HOME/asclaude/claude"   # a process named claude, for the ancestor test
export PATH="$HOME/.local/bin:$PATH" FAKE_LOG="$HOME/fake.log" FAKE_TYPED_LOG="$HOME/typed.log"
export SALA_NOTIFY_CMD="cat >> $HOME/posts.txt"
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_AUTO_UPDATE=off SALA_AUTO_RECYCLE=off SALA_AGENT_CHECK=off
export SALA_LIMIT_ALERT=off SALA_LIMIT_RESUME=off SALA_STUCK_POST=off
export FAKE_OWNER_DIR="$HOME/srv" SALA_STACKSHOT_CLIENT="$ROOT/tests/fake-owner-client.py" SALA_BOOT_ID=boot-one
SALA="$ROOT/bin/salamander"
export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"
WLOG="$HOME/.claude/salamander-watch.log"; : > "$WLOG"
OLOG="$HOME/.claude/salamander-owner.log"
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
has() { case "$1" in *"$2"*) return 0;; esac; return 1; }
logged() { grep -qF -- "start $N-$1 by " "$OLOG" 2>/dev/null && grep -F -- "start $N-$1 by " "$OLOG" | grep -qF -- "$2"; }
# at_tty <what to type at the prompt, or ^C> <command…>: the command on a terminal of its own; its output in OUT, its exit code in rc
at_tty() {
    OUT=$(python3 - "$@" <<'EOF'
import os, pty, select, sys, time
words, cmd = sys.argv[1], sys.argv[2:]
pid, fd = pty.fork()
if pid == 0:
    os.execvp(cmd[0], cmd)
out, typed, status, end = b"", False, None, time.time() + 90
while time.time() < end:
    if select.select([fd], [], [], 0.2)[0]:
        try:
            chunk = os.read(fd, 4096)
        except OSError:
            break
        if not chunk:
            break
        out += chunk
        if not typed and b"anything else stops" in out:
            os.write(fd, b"\x03" if words == "^C" else words.encode() + b"\n")
            typed = True
    elif status is not None:
        break
    else:
        done, st = os.waitpid(pid, os.WNOHANG)
        status = st if done else None
os.close(fd)   # a command still running past the deadline is hung up
if status is None:
    status = os.waitpid(pid, 0)[1]
sys.stdout.write(out.decode("utf-8", "replace").replace("\r", ""))
code = os.waitstatus_to_exitcode(status)
sys.exit(code if code >= 0 else 128 - code)
EOF
    ); rc=$?
}
start() { at_tty "start $N-$1" "$SALA" owner start "$N-$1"; }
# refused <suffix> <words of the reason> <label>: the last run failed for that reason, started nothing and is in the log
refused() {
    if [ "$rc" != 0 ] && has "$OUT" "$2" && ! hasclaude "$1" && logged "$1" "refused: "; then ok "$3"; else bad "$3 (rc=$rc): $OUT"; fi
}

echo "== setup: private tmux server, isolated HOME, the fake claude (sala-test-a..e), a fake owner server"
mk a "$(uuid 1)"; mk b "$(uuid 2)"; mk c "$(uuid 3)"; mk d "$(uuid 4)"; mk e "$(uuid 5)"
fake_up $N-a $N-b $N-c $N-d $N-e || exit 1
for n in a b c d e; do "$SALA" adopt "$N-$n" >/dev/null 2>&1 || bad "adopt $N-$n failed"; : > "$HOME/.claude/projects/x/$(uuid "$(($(printf '%d' "'$n") - 96))").jsonl"; done
record a box-one owned; record b box-two owned
"$SALA" owner >/dev/null 2>&1 || bad "the list failed"   # keeps an answer of this boot: b is box-two's
for n in a c d e; do killfake "$n"; done; killfake b

echo "== the gate off (the default): there is nothing to get past"
start a; refused a "the start gate is off" "refused with the gate off"

export SALA_OWNER_GATE=on SALA_BOOT_ID=boot-two
touch "$FAKE_OWNER_DIR/down"
echo "== stackshot down after a reboot: the gate refuses, and names the way for a person"
OUT=$("$SALA" revive --only "$N-a" 2>&1)
! hasclaude a && has "$OUT" "salamander owner start $N-a" && ok "revive refuses and names the command" || bad "revive: $OUT"

echo "== only a person at a terminal"
OUT=$("$SALA" owner start "$N-a" </dev/null 2>&1); rc=$?
refused a "at a terminal" "no terminal: refused"
OUT=$(echo "start $N-a" | "$SALA" owner start "$N-a" 2>&1); rc=$?
refused a "at a terminal" "the words through a pipe: refused"
at_tty "start $N-a" env CLAUDECODE=1 "$SALA" owner start "$N-a"; refused a "from a Claude session" "a Claude session's environment: refused"
at_tty "start $N-a" "$HOME/asclaude/claude" -c "\"$SALA\" owner start $N-a; exit \$?"; refused a "from a Claude session" "a claude among the ancestors: refused"
: > "$OLOG"
$T new-session -d -s probe -x 200 -y 50 -c "$HOME"
$T send-keys -t probe "SALA_OWNER_GATE=on SALA_BOOT_ID=boot-two '$SALA' owner start $N-a" Enter
waitfor "grep -q 'refused: ' '$OLOG'" 60
! hasclaude a && logged a "no one is attached" && ok "typed into a pane nobody is attached to: refused" || bad "detached pane: $($T capture-pane -p -t probe)"
$T kill-session -t "=probe"
# probe_run <command line>: typed into a fresh detached pane; returns once the command has refused or shows its prompt
probe_run() {
    : > "$OLOG"
    $T new-session -d -s probe -x 200 -y 50 -c "$HOME"
    $T send-keys -t probe "$1" Enter
    waitfor "grep -q 'refused: ' '$OLOG' || $T capture-pane -p -J -t probe | grep -q '(anything else stops)'" 60
}
byhand="env -u TMUX -u TMUX_PANE SALA_OWNER_GATE=on SALA_BOOT_ID=boot-two '$SALA' owner start $N-a"
probe_run "$byhand"
! hasclaude a && logged a "no one is attached" && ok "a detached pane with TMUX_PANE unset: refused" || bad "unset TMUX_PANE: $($T capture-pane -p -t probe)"
$T kill-session -t "=probe"
probe_run "script -qc \"$byhand\" /dev/null"
! hasclaude a && logged a "no one is attached" && ok "a terminal of its own inside a detached pane: refused" || bad "script in a pane: $($T capture-pane -p -t probe)"
$T kill-session -t "=probe"
# the same with a client attached: the prompt is reached
$T new-session -d -s probe -x 200 -y 50 -c "$HOME"
python3 -c 'import os, pty, sys
pid, fd = pty.fork()
if pid == 0:
    os.environ["TERM"] = "xterm"
    os.execvp("tmux", ["tmux", "-L", sys.argv[1], "-f", "/dev/null", "attach", "-t", "=probe"])
try:
    while os.read(fd, 4096):
        pass
except OSError:
    pass
os.waitpid(pid, 0)' "$SOCK" &
client=$!
waitfor "[ -n \"\$($T list-clients -t =probe 2>/dev/null)\" ]" 40
: > "$OLOG"
$T send-keys -t probe "$byhand" Enter
waitfor "$T capture-pane -p -J -t probe | grep -q '(anything else stops)'" 60
$T send-keys -t probe "no" Enter
waitfor "grep -q 'refused: ' '$OLOG'" 60
logged a "not confirmed" && ok "a pane with a client attached: asked" || bad "attached pane: $($T capture-pane -p -t probe)"
$T kill-session -t "=probe"; wait "$client"

echo "== only the command itself lets its children past the gate"
# forged <label> <command…>: an ancestor whose command line ends in `owner start NAME` without being the command: nothing starts
forged() {
    local label=$1; shift
    OUT=$("$@" 2>&1)
    ! hasclaude a && ok "$label: refused" || { bad "$label: $OUT"; killfake a; }
}
forged "a bash -c that only names the command" bash -c '"$SALA_BIN" revive --only "$3"; :' salamander owner start "$N-a"
mkdir -p "$HOME/forge"; printf '"$SALA_BIN" revive --only "$3"; :\n' > "$HOME/forge/salamander"
forged "another script named salamander" bash "$HOME/forge/salamander" owner start "$N-a"

echo "== the pane map and a running claude"
start zz; [ "$rc" != 0 ] && has "$OUT" "not in this machine's pane map" && ok "a name outside the pane map: refused" || bad "zz (rc=$rc): $OUT"

echo "== never against an answer"
rm -f "$FAKE_OWNER_DIR/down"
start a; refused a "stackshot answers" "the server answers (this machine's session): refused"
start b; refused b "box-two" "the server answers (another machine's): refused, the owner named"
touch "$FAKE_OWNER_DIR/deny"
start a; refused a "came back [401]" "a refused token is an answer: refused"
rm -f "$FAKE_OWNER_DIR/deny"
record c box-two owned; SALA_BOOT_ID=boot-one "$SALA" owner >/dev/null 2>&1
touch "$FAKE_OWNER_DIR/down"
start c; refused c "last answer kept on this machine says" "a kept answer of an earlier boot naming another machine: refused"

echo "== any 4xx is an answer, a 5xx is none"
rm -f "$FAKE_OWNER_DIR/down"
for code in 404 429; do
    echo "$code" > "$FAKE_OWNER_DIR/status"
    start a; refused a "came back [$code]" "a $code is an answer: refused"
done
echo 503 > "$FAKE_OWNER_DIR/status"
at_tty "no" "$SALA" owner start "$N-a"; refused a "not confirmed" "a 503 is no answer: asked"
rm -f "$FAKE_OWNER_DIR/status"; touch "$FAKE_OWNER_DIR/down"

echo "== the typed words"
: > "$OLOG"
at_tty "^C" "$SALA" owner start "$N-a"
[ "$rc" != 0 ] && ! hasclaude a && logged a "asked" && ok "Ctrl-C at the prompt: nothing starts, and the log says it was asked" || bad "ctrl-c (rc=$rc): $(cat "$OLOG")"
at_tty "yes" "$SALA" owner start "$N-a"
has "$OUT" "Another machine may still be running '$N-a'" && ok "the warning says another machine may still be running it" || bad "warning: $OUT"
refused a "not confirmed" "'yes' starts nothing"
at_tty "start $N-b" "$SALA" owner start "$N-a"; refused a "not confirmed" "another session's words start nothing"

echo "== confirmed: the session starts, each way a session can be down"
start a
[ "$rc" = 0 ] && waitfor 'hasclaude a' 40 && logged a "confirmed by hand" && logged a "started (revive)" && ok "a bare pane: resumed, logged" || bad "a (rc=$rc): $OUT"
start a; [ "$rc" != 0 ] && has "$OUT" "already runs" && ok "a running claude: refused" || bad "a again (rc=$rc): $OUT"
$T kill-session -t "=$N-d"
start d
[ "$rc" = 0 ] && waitfor 'hasclaude d' 40 && logged d "started (restore)" && ok "no tmux session: recreated and resumed" || bad "d (rc=$rc): $OUT"
sleeping_mark "$(uuid 5)" "$N-e"
start e
[ "$rc" = 0 ] && waitfor 'hasclaude e' 40 && ! is_sleeping "$N-e" && logged e "started (wake)" && ok "a sleeping session: woken" || bad "e (rc=$rc): $OUT"

echo "== no other path gets through afterwards"
killfake a
OUT=$("$SALA" revive --only "$N-a" 2>&1)
! hasclaude a && has "$OUT" "did not answer" && ok "revive refuses as before" || bad "revive after: $OUT"
export SALA_BARE_GRACE=2 SALA_BARE_RETRY=1
"$SALA" watch >/dev/null 2>&1; sleep 3; "$SALA" watch >/dev/null 2>&1   # sleep past SALA_BARE_GRACE: the second pass is the one that heals
! hasclaude a && ok "the watch does not heal it" || bad "watch: $(grep bare "$WLOG" | tail -4)"

[ "$fail" = 0 ] && echo "owner-start: pass" || echo "owner-start: FAIL"
exit $fail
