#!/usr/bin/env bash
# The agent-status refresh after a subagent ends (lib/hook.sh `subagent-stop` and its detached worker `hook heartbeat-after`; the light
# `heartbeat --agent-state` mode in lib/heartbeat.sh is checked by tests/agentstate.sh (the section "the light mode itself"), never run here).
# The case behind it: the board listed a subagent that had ended as running for up to 5 minutes (the heartbeat's period) and so kept an item
# from being parked. The hook now appends a line to a marker and starts one detached worker; the worker waits for the marker to settle, for
# the ended subagent's own finished flag, then runs `heartbeat --agent-state`. The worker's program is a stand-in here
# (SALA_HEARTBEAT_AFTER_BIN: a script that counts its calls), so nothing posts and no real heartbeat runs; no tmux and no claude.
#  a. an input with no shell task still triggers: one marker line, one worker, one run; the hook returns fast, exit 0, stdout and stderr empty
#  b. five endings in a burst give one run, and its log line says five were merged
#  c. an ending during a run gives exactly one more run, and not sooner than 15 s after the first (the floor)
#  d. SALA_HEARTBEAT_ON_SUBAGENT_STOP=off, no SALA_HEARTBEAT_STATE_DIR: nothing starts; SALA_SUBAGENT_CLEANUP=off does not turn the refresh
#     off; the state dir may come from the config file instead of the environment
#  e. the worker waits for the ended subagent's meta file to say finished (and goes on anyway after about 8 s)
#  f. garbage input, an input with a shell task and a terminal on stdin: exit 0 silent, exit 0 silent, exit 2 (the cleanup half is tests/holders.sh)
# Isolated HOME. Usage: bash tests/hookbeat.sh   (exit 0 = pass; ~60 s)
set -u
unset TMUX_PANE XDG_STATE_HOME SALA_SUBAGENT_CLEANUP SALA_HEARTBEAT_ON_SUBAGENT_STOP SALA_HEARTBEAT_STATE_DIR
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_LOG_DIR="$HOME/.claude"
SALA="$ROOT/bin/salamander"; LD="$HOME/.claude"
MARK="$LD/salamander-heartbeat-after.mark"; LOCK="$LD/salamander-heartbeat-after.lock"; HLOG="$LD/salamander-heartbeat.log"
CALLS="$HOME/stub.calls"
mkdir -p "$LD" "$HOME/state" "$HOME/proj/subagents"
cleanup() { { exec 8>>"$LOCK"; flock -w 30 8; } 2>/dev/null; rm -rf "${HOME:?}" 2>/dev/null; true; }   # a worker still running holds the lock: wait for it, then remove the folder
trap cleanup EXIT
# the stand-in for salamander in the worker: one line per call (the epoch second and its arguments), 2 s long while $HOME/stub.slow exists
cat > "$HOME/stub" <<'EOF'
#!/usr/bin/env bash
printf '%s %s\n' "$(date +%s)" "$*" >> "$HOME/stub.calls"
[ -e "$HOME/stub.slow" ] && sleep 2
exit 0
EOF
chmod +x "$HOME/stub"
export SALA_HEARTBEAT_AFTER_BIN="$HOME/stub" SALA_HEARTBEAT_AFTER_DELAY=0.3 SALA_HEARTBEAT_STATE_DIR="$HOME/state"
AG=ab12cd34; TP="$HOME/proj/subagents/agent-$AG.jsonl"; META="$HOME/proj/subagents/agent-$AG.meta.json"
printf '{"finished":true}' > "$META"
payload() { printf '{"session_id":"s1","hook_event_name":"SubagentStop","agent_id":"%s","agent_type":"general-purpose","agent_transcript_path":"%s","stop_hook_active":false,"background_tasks":[%s],"session_crons":[]}' "$AG" "$TP" "${1:-}"; }
calls() { local n=0 l; [ -r "$CALLS" ] || { echo 0; return; }; while IFS= read -r l || [ -n "$l" ]; do n=$((n + 1)); done < "$CALLS"; echo "$n"; }
lines() { local n=0 l; [ -r "$1" ] || { echo 0; return; }; while IFS= read -r l || [ -n "$l" ]; do n=$((n + 1)); done < "$1"; echo "$n"; }
settled() { { exec 8>>"$LOCK"; flock -w "$(scale 30)" 8; exec 8>&-; } 2>/dev/null; }   # no worker runs
reset() { settled; rm -f "$MARK" "$MARK.run" "$LD/salamander-heartbeat-after.last" "$CALLS" "$HLOG" "$HOME/stub.slow"; printf '{"finished":true}' > "$META"; }
hook() { printf '%s' "$1" | "$SALA" hook subagent-stop; }

echo "== a: an ending with no shell task asks for one refresh, and the hook is quick and silent"
reset
t0=$SECONDS; out=$(hook "$(payload)" 2>&1); rc=$?; el=$((SECONDS - t0))
[ "$rc" = 0 ] && [ -z "$out" ] && [ "$el" -lt 2 ] && ok "exit 0, no output, back in under 2 s ($el s)" || bad "rc=$rc out='$out' ${el}s"
waitfor '[ "$(calls)" = 1 ]' 40 && ok "one run: the stand-in was called" || bad "calls: $(calls)"
has "$(slurp "$CALLS")" "heartbeat --agent-state" && ok "it ran as 'heartbeat --agent-state'" || bad "call: $(slurp "$CALLS")"
waitfor '[ -s "$HLOG" ]' 20; hl=$(slurp "$HLOG")
has "$hl" "1 ending(s) merged, ok" && ok "one log line: 1 ending merged, ok" || bad "log: $hl"
[ "$(lines "$HLOG")" = 1 ] && [ ! -e "$MARK" ] && ok "the marker was taken" || bad "log lines $(lines "$HLOG"), marker $([ -e "$MARK" ] && echo there)"

echo "== b: five endings in a burst are one run"
reset
for i in 1 2 3 4 5; do hook "$(payload)" >/dev/null 2>&1; done
waitfor '[ -s "$HLOG" ]' 40; nap 1.5
[ "$(calls)" = 1 ] && ok "one run for five endings" || bad "calls: $(calls)"
has "$(slurp "$HLOG")" "5 ending(s) merged" && ok "the line says 5 merged" || bad "log: $(slurp "$HLOG")"

echo "== c: an ending during a run gets exactly one more run, 15 s after the first at the soonest"
reset; : > "$HOME/stub.slow"
hook "$(payload)" >/dev/null 2>&1
waitfor '[ "$(calls)" = 1 ]' 40 && ok "the first run started" || bad "no first run"
hook "$(payload)" >/dev/null 2>&1
waitfor '[ "$(calls)" = 2 ]' 80 && ok "the second run came" || bad "calls: $(calls)"
t1=""; t2=""; { read -r t1 _; read -r t2 _; } < "$CALLS"
[ $((t2 - t1)) -ge 14 ] && ok "the runs are $((t2 - t1)) s apart (a floor of 15 s from the end of the first)" || bad "runs ${t1} and ${t2}"
nap 4; [ "$(calls)" = 2 ] && ok "and no third" || bad "calls: $(calls)"
rm -f "$HOME/stub.slow"

echo "== d: the switches"
reset
SALA_HEARTBEAT_ON_SUBAGENT_STOP=off hook "$(payload)" >/dev/null 2>&1; nap 2
[ "$(calls)" = 0 ] && [ ! -e "$MARK" ] && ok "SALA_HEARTBEAT_ON_SUBAGENT_STOP=off: no marker, no run" || bad "off: calls $(calls)"
( unset SALA_HEARTBEAT_STATE_DIR; hook "$(payload)" >/dev/null 2>&1 ); nap 2
[ "$(calls)" = 0 ] && [ ! -e "$MARK" ] && ok "no SALA_HEARTBEAT_STATE_DIR: nothing started, no marker" || bad "no state dir: calls $(calls)"
SALA_SUBAGENT_CLEANUP=off hook "$(payload)" >/dev/null 2>&1
waitfor '[ "$(calls)" = 1 ]' 40 && ok "SALA_SUBAGENT_CLEANUP=off does not turn the refresh off" || bad "cleanup off: calls $(calls)"
reset
printf 'SALA_HEARTBEAT_STATE_DIR=%s/state\n' "$HOME" > "$HOME/cfg"
( unset SALA_HEARTBEAT_STATE_DIR; SALA_CONFIG="$HOME/cfg" hook "$(payload)" >/dev/null 2>&1 )
waitfor '[ "$(calls)" = 1 ]' 40 && ok "the state dir read from the config file starts it" || bad "config: calls $(calls)"

echo "== e: the worker waits for the subagent's own finished flag"
reset; printf '{"finished":false}' > "$META"
hook "$(payload)" >/dev/null 2>&1; nap 2
[ "$(calls)" = 0 ] && ok "finished is false: it waits" || bad "ran at once: $(calls)"
printf '{"finished": true}' > "$META"
waitfor '[ "$(calls)" = 1 ]' 40 && ok "finished is true: it runs" || bad "never ran"
reset; printf '{"finished":false}' > "$META"
t0=$SECONDS; hook "$(payload)" >/dev/null 2>&1
waitfor '[ "$(calls)" = 1 ]' 60; el=$((SECONDS - t0))
[ "$(calls)" = 1 ] && [ "$el" -ge 6 ] && [ "$el" -le 25 ] && ok "never finished: it went on after $el s" || bad "never finished: calls $(calls) after ${el}s"

echo "== f: garbage, a shell task, a terminal"
reset
for x in '' 'not json' '{"agent_id":"../../x","agent_transcript_path":"/etc/passwd"}' "$(payload '{"id":"a","type":"shell","status":"running"}')"; do
    out=$(hook "$x" 2>&1); rc=$?; [ "$rc" = 0 ] && [ -z "$out" ] || bad "input '${x:0:30}': rc=$rc out='$out'"
done; ok "empty, not JSON, a path for an id, a shell task: each exit 0 and silent"
settled; reset
out=$(python3 -I - "$SALA" <<'PY'
import os, pty, sys
pid, fd = pty.fork()
if pid == 0:
    os.execv(sys.argv[1], [sys.argv[1], "hook", "subagent-stop"])
buf = b""
while True:
    try:
        d = os.read(fd, 4096)
    except OSError:
        break
    if not d: break
    buf += d
_, st = os.waitpid(pid, 0)
print(os.waitstatus_to_exitcode(st))
PY
)
[ "$out" = 2 ] && [ ! -e "$MARK" ] && ok "a terminal on stdin: exit 2 as before, no marker" || bad "tty: '$out'"

[ "$fail" = 0 ] && echo "ALL OK" || { echo "FAILED"; exit 1; }
