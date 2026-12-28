#!/usr/bin/env bash
# The operation queue's bounded retry (lib/op.sh, THE RETRY): a failed sleep, wake or spawn that a later run can pass (a 5xx, a
# timeout, a busy peer) goes back to queued with a growing delay, each attempt is a line on the marker and in the op log, and the
# one notice comes after the last attempt; a refusal that stays (a 4xx answer, a usage error) is posted once and never retried,
# with no claude -p. The verb itself is a stub (a wrapper standing in for the sala binary: its `sleep` answers from a plan file,
# one "exit code|text" line per call), so nothing here touches a session, a pane or a unit; Slack is a file, the helper a stub.
# Usage: bash tests/opretry.sh   (exit 0 = pass; ~10 s)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX_PANE TMUX XDG_STATE_HOME SALA_SET SALA_SET_SELF SALA_RECYCLE SALA_LOCK_WHO SALA_LOCK_WAIT SALA_CGROUP_FILE SALA_OP_QUEUE SALA_OP_STUCK SALA_OP_RETRIES SALA_OP_RETRY_DELAY SALA_OP_RETRY_VERBS
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
cleanup() { rm -rf "$HOME" 2>/dev/null; true; }; trap cleanup EXIT
mkdir -p "$HOME/.claude" "$HOME/.local/bin"
touch "$HOME/.claude/salamander-rc.stopped"
cat > "$HOME/.local/bin/systemd-run" <<'EOF'
#!/bin/bash
echo "$*" >> "$HOME/systemd-run.txt"
exit 0
EOF
cat > "$HOME/.local/bin/systemctl" <<'EOF'
#!/bin/bash
case "$*" in *is-system-running*) echo running; exit 0;; *is-active*) exit 3;; *) exit 0;; esac
EOF
cat > "$HOME/fake-helper" <<'EOF'
#!/bin/bash
echo run >> "$HOME/helper-runs.txt"
echo "SALA-OP: stuck the test helper does nothing"
EOF
# a copy of the program whose `sleep` verb answers from a plan file (line N for call N, the last line again after that): the copy's own
# path is the SALA_BIN the runner calls, so the stand-in sits where the verb is dispatched
cat > "$HOME/hook.sh" <<'EOF'
case "${1:-}" in sleep|spawn) [ -f "$HOME/plan" ] && __stub=1;; esac
if [ -n "${__stub:-}" ] && [ -f "$HOME/plan" ]; then
    n=$(( $(cat "$HOME/calls" 2>/dev/null || echo 0) + 1 )); echo $n > "$HOME/calls"
    l=$(sed -n "${n}p" "$HOME/plan"); [ -n "$l" ] || l=$(tail -n 1 "$HOME/plan")
    printf '%s\n' "${l#*|}"; exit "${l%%|*}"
fi
EOF
mkdir -p "$HOME/root"; cp -r "$ROOT/lib" "$ROOT/bin" "$HOME/root/"
sed "/^export SALA_BIN SALA_ROOT\$/r $HOME/hook.sh" "$ROOT/bin/salamander" > "$HOME/root/bin/salamander"; chmod +x "$HOME/root/bin/salamander"
chmod +x "$HOME/.local/bin/systemd-run" "$HOME/.local/bin/systemctl" "$HOME/fake-helper"
export PATH="$HOME/.local/bin:$PATH"
POSTS="$HOME/posts.txt"; export SALA_NOTIFY_CMD="{ cat; echo '%%'; } >> $POSTS"
export SALA_BIN="$HOME/root/bin/salamander" SALA_ROOT="$HOME/root" SALA_AUTO_UPDATE=off SALA_AUTO_RECYCLE=off SALA_AGENT_CHECK=off
export SALA_LIMIT_ALERT=off SALA_LIMIT_RESUME=off SALA_STUCK_POST=off
export SALA_OP_CLAUDE="$HOME/fake-helper" SALA_OP_POLL=1 SALA_OP_LOCK_WAIT=5 SALA_OP_HELPER_CWD="$HOME"
SALA="$HOME/root/bin/salamander"
. "$LIB_COMMON"
OPS="$SALA_STATE_DIR/ops"; DONE="$OPS/done"; mkdir -p "$OPS"
mval() { local f="$OPS/$1.op"; [ -f "$f" ] || f="$DONE/$1.op"; awk -F= -v k="$2" '$1==k {print substr($0, length(k)+2); exit}' "$f" 2>/dev/null; }
mvals() { local f="$OPS/$1.op"; [ -f "$f" ] || f="$DONE/$1.op"; awk -F= -v k="$2" '$1==k {print substr($0, length(k)+2)}' "$f" 2>/dev/null; }
helper_runs() { [ -f "$HOME/helper-runs.txt" ] && wc -l < "$HOME/helper-runs.txt" || echo 0; }
calls() { cat "$HOME/calls" 2>/dev/null || echo 0; }
newspawn() {  # <id> <name> → a queued spawn of an invented name
    printf 'id=%s\ntime=%s\nfrom=a test shell\nwords=start the probe agent\nverb=spawn\narg=%s\narg=--project\narg=projects/probe-page\narg=--role\narg=none\nstate=queued\n' "$1" "${1%%-*}" "$2" > "$OPS/$1.op"; }
newop() {  # <id> → a queued sleep of a throwaway name
    printf 'id=%s\ntime=%s\nfrom=a test shell\nwords=put the example agent to sleep\nverb=sleep\narg=--only\narg=example-a\nstate=queued\n' "$1" "${1%%-*}" > "$OPS/$1.op"; }
reset() { : > "$POSTS"; rm -f "$HOME/calls" "$HOME/helper-runs.txt"; }
run() { "$SALA" op --run "$1" > "$HOME/run-$1.txt" 2>&1; }   # the unit's main process, in the foreground
now=$(date +%s)

echo "== a transient failure: queued again with a delay, no post, no helper; then the next run ends done"
reset; A="$((now + 1))-1"; newop "$A"
printf '1|stackshot answered [503] temporarily unavailable\n0|put example-a to sleep\n' > "$HOME/plan"
run "$A"
[ "$(mval "$A" state)" = queued ] && [ "$(mval "$A" attempts)" = 1 ] && ok "attempt 1 failed: the op is queued again (attempts=1)" || bad "after attempt 1: state=$(mval "$A" state) attempts=$(mval "$A" attempts) — $(slurp "$HOME/run-$A.txt")"
nb=$(mval "$A" notbefore); d=$((nb - $(date +%s)))
{ [ -n "$nb" ] && [ "$d" -ge 50 ] && [ "$d" -le 65 ]; } && ok "the first delay is about 60 s (notbefore in $d s)" || bad "notbefore=$nb ($d s ahead)"
[ "$(mvals "$A" attempt | wc -l)" = 1 ] && ok "the attempt is a line on the marker" || bad "attempt lines: $(mvals "$A" attempt)"
grep -q "attempt 1 of 4 failed" "$SALA_LOG_DIR/salamander-op.log" 2>/dev/null && ok "the attempt is a line in the op log" || bad "op log: $(slurp "$SALA_LOG_DIR/salamander-op.log")"
[ "$(nposts "")" = 0 ] && [ "$(helper_runs)" = 0 ] && ok "no post and no claude -p between the attempts" || bad "posts=$(nposts "") helper=$(helper_runs)"
: > "$HOME/systemd-run.txt"; "$SALA" watch --ops >/dev/null 2>&1
grep -q "sala-op-$A" "$HOME/systemd-run.txt" && bad "the tick started the op before its delay passed" || ok "the tick leaves it alone until its delay has passed"
sed -i "s/^notbefore=.*/notbefore=$((now - 5))/" "$OPS/$A.op"
"$SALA" watch --ops >/dev/null 2>&1
grep -q "sala-op-$A" "$HOME/systemd-run.txt" && ok "the tick starts it once the delay has passed" || bad "not started: $(slurp "$HOME/systemd-run.txt")"
run "$A"
{ [ -f "$DONE/$A.op" ] && [ "$(mval "$A" state)" = done ]; } && ok "the second run passed: done, archived" || bad "state=$(mval "$A" state): $(slurp "$HOME/run-$A.txt")"
[ "$(nposts "put example-a to sleep")" -ge 1 ] 2>/dev/null && [ "$(helper_runs)" = 0 ] && ok "one done post, no claude -p" || bad "posts=$(nposts "") helper=$(helper_runs): $(slurp "$POSTS")"

echo "== a refusal that stays: one notice with the cause, one call, no retry, no claude -p"
reset; B="$((now + 2))-2"; newop "$B"
printf '1|refused [400] projects/example-a/sub is not a hub page\n' > "$HOME/plan"
run "$B"
{ [ -f "$DONE/$B.op" ] && [ "$(mval "$B" state)" = stuck ]; } && ok "stuck at once, archived" || bad "state=$(mval "$B" state): $(slurp "$HOME/run-$B.txt")"
[ "$(calls)" = 1 ] && [ -z "$(mval "$B" attempts)" ] && [ -z "$(mval "$B" notbefore)" ] && ok "run once, no attempts recorded" || bad "calls=$(calls) attempts=$(mval "$B" attempts)"
[ "$(nposts "")" = 1 ] && [ "$(nposts "not a hub page")" = 1 ] && ok "one notice, naming the cause" || bad "posts=$(nposts ""): $(slurp "$POSTS")"
[ "$(helper_runs)" = 0 ] && ok "no claude -p for a refusal" || bad "helper ran $(helper_runs) times"
grep -qi "nothing retries it" "$POSTS" && bad "the notice still says nothing retries it" || ok "the notice does not claim a retry that is not there"

echo "== a failure that stays transient: the first run and 3 more, delays 60, 120 and 240 s, then one notice"
reset; C="$((now + 3))-3"; newop "$C"
printf '1|stackshot did not answer [503]\n' > "$HOME/plan"
exp=(60 120 240)
for i in 1 2 3; do
    run "$C"
    nb=$(mval "$C" notbefore); d=$((nb - $(date +%s)))
    { [ "$(mval "$C" state)" = queued ] && [ "$d" -ge $((${exp[i-1]} - 10)) ] && [ "$d" -le $((${exp[i-1]} + 5)) ]; } && ok "attempt $i failed: queued, next try in about ${exp[i-1]} s" || bad "attempt $i: state=$(mval "$C" state) delay=$d"
    [ "$(nposts "")" = 0 ] || bad "a post before the last attempt"
done
run "$C"
{ [ "$(calls)" = 4 ] && [ "$(mval "$C" state)" = stuck ] && [ -f "$DONE/$C.op" ]; } && ok "the 4th attempt was the last: stuck, archived" || bad "calls=$(calls) state=$(mval "$C" state)"
[ "$(nposts "")" = 1 ] && [ "$(nposts "after 4 tries")" = 1 ] && ok "one final notice, counting the attempts" || bad "posts=$(nposts ""): $(slurp "$POSTS")"
[ "$(helper_runs)" = 0 ] && ok "no claude -p after the last attempt" || bad "helper ran $(helper_runs) times"
[ "$(mvals "$C" attempt | wc -l)" = 3 ] && ok "three attempt lines on the marker" || bad "attempt lines: $(mvals "$C" attempt)"

echo "== a usage error (exit 2, no status code) is not retried either"
reset; D="$((now + 4))-4"; newop "$D"
printf '2|unknown argument --bogus\n' > "$HOME/plan"
run "$D"
{ [ "$(calls)" = 1 ] && [ "$(mval "$D" state)" = stuck ] && [ "$(nposts "")" = 1 ] && [ "$(helper_runs)" = 0 ]; } && ok "one run, one notice, no helper" || bad "calls=$(calls) state=$(mval "$D" state) posts=$(nposts "") helper=$(helper_runs)"

echo "== a spawn killed or timed out may already own its session: not run again; a failure before any pane still is"
reset; E="$((now + 5))-5"; newspawn "$E" probe-one
printf '137|spawn probe-one: waiting for the pane to come up\n' > "$HOME/plan"
run "$E"
{ [ "$(calls)" = 1 ] && [ "$(mval "$E" state)" = stuck ] && [ -z "$(mval "$E" attempts)" ]; } && ok "a killed spawn is final: one run, no retry" || bad "calls=$(calls) state=$(mval "$E" state) attempts=$(mval "$E" attempts): $(slurp "$HOME/run-$E.txt")"
reset; F="$((now + 6))-6"; newspawn "$F" probe-two
printf '1|spawn probe-one: registration timed out after 30 s\n' > "$HOME/plan"
run "$F"
{ [ "$(calls)" = 1 ] && [ "$(mval "$F" state)" = stuck ]; } && ok "a spawn that timed out is final: one run, no retry" || bad "calls=$(calls) state=$(mval "$F" state)"
reset; G="$((now + 7))-7"; newspawn "$G" probe-three
printf '1|registration answered [503] temporarily unavailable\n' > "$HOME/plan"
run "$G"
{ [ "$(mval "$G" state)" = queued ] && [ "$(mval "$G" attempts)" = 1 ]; } && ok "a 5xx from the registration step is retried" || bad "state=$(mval "$G" state) attempts=$(mval "$G" attempts)"

[ "$fail" = 0 ] && echo "opretry: pass" || echo "opretry: FAIL"
exit $fail
