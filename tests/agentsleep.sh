#!/usr/bin/env bash
# Sleeping sessions, THE SLEEP OF IDLE BACK AGENTS (lib/wrapup.sh agent_check, agent_eval_all, agent_report, agent_sleep_locked, agent_sleep_tick; lib/sleep.sh --candidates;
# lib/watch.sh): a BACKGROUND agent of a project that has rested SALA_AGENT_SLEEP_AFTER seconds falls asleep by itself, one agent at a time, and the watch's wake_tick (always on)
# wakes it into the SAME conversation when a message line waits for it. It supersedes the whole-project tick (tests/sleepproject.sh) for back agents. What is checked, on a private
# tmux server with the compiled fake claude, three projects (p-alpha: a front agent and four back agents · p-beta, pinned: a front and a back agent · p-gamma: a front and two back
# agents) and a stub of stackshot's open-items answer (SALA_RETIRE_ITEMS_CMD):
#  - `sala config` prints the five settings (SALA_AGENT_SLEEP off, SALA_AGENT_SLEEP_AFTER 43200, SALA_AGENT_SLEEP_PER_TICK 1, SALA_AGENT_SLEEP_QUIET 3600, SALA_AGENT_SLEEP_RETRY 1800),
#    config.example documents them, and with the default 12 h an agent idle for an hour is not rested;
#  - the report (`sala sleep --candidates`, `watch --sleep --dry-run`, on or off): one line per back agent and none for a front agent, saying sleeping, awake, pinned, front or
#    open-item with its idle time and the first reason; the candidates are marked in order (the longest idle first), at most the per-run cap would be put to sleep now; it changes nothing;
#  - off (the default): a full tick and `watch --sleep` put nothing to sleep, however idle the agents are;
#  - on: a run puts exactly the longest-idle candidate to sleep (marker, claude ended, tmux session and pane-map row kept, one watch-log line "agent-sleep: put …" with the reason,
#    one sleep.log line); never a front agent, a pinned project's agent, an agent that moves an open board item, one with a stackshot message waiting, or one that has not rested; the
#    cap is per run (0 = none, 2 = two); a stackshot that cannot be asked keeps the agent awake;
#  - the retry wait: a failed sleep is logged with its reason, the agent is skipped until its retry time (the report says so) and the next candidate is tried instead;
#  - the wake: a message line for a slept agent wakes it through the watch's wake_tick into the SAME conversation (the same id, started once more, the marker gone, the line still in the
#    inbox); an agent just woken is not slept again at once (the quiet period; the report says so) and is a candidate again when it has passed;
#  - junk in a setting is the default, and the old whole-project tick is untouched (off by default; its report still prints).
# Every wait uses waitfor (the load factor scales the deadline) and every setting is set here, so a slow runner changes nothing: the idle ages are hours apart from the settle times.
# SAFETY: every kill is a `kill -9` of ONE pid whose /proc/<pid>/exe is this suite's own compiled fake and whose environment names this suite's temporary HOME
# (kill_fake_claude); the tmux server is a private socket (tmux -L sala-agentsleep-<pid> -f /dev/null, SALA_TMUX_SOCKET pointing at it), HOME is a mktemp -d held with flock, the
# claude is tests/fake-claude.c; the stackshot answers are stub files and commands inside that HOME; no real pane, server, ~/.claude or claude process is read or touched. Posts go to a file.
# Usage: bash tests/agentsleep.sh   (exit 0 = pass)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_MASTER SALA_SET SALA_SET_SELF SALA_RECYCLE SALA_RETRY_WORKER SALA_LOCK_WHO SALA_LOCK_WAIT SALA_RELAUNCH_KIND SALA_SLEEP_DIR \
      SALA_FLEET_HOSTS SALA_CGROUP_FILE SALA_OP_QUEUE SALA_NO_RELAUNCH SALA_BOOT_ID SALA_CONFIG SALA_BARE_REVIVE SALA_IDLE_WRAPUP SALA_SESSION_ID SALA_STACKSHOT_INBOX \
      SALA_STACKSHOT_DIR SALA_STACKSHOT_CLIENT SALA_AGENT_CHECK_SCRIPT SALA_PROJECT_RECORD SALA_ROLES_FILE SALA_OP_ID SALA_OP_FROM SALA_OP_REASON_FROM SALA_OP_REASON SALA_CHAT_SESSION \
      SALA_IDLE_SLEEP SALA_SLEEP_AFTER SALA_SLEEP_PER_TICK SALA_WAKE_PER_RUN SALA_SLEEP_RETRY SALA_WAKE_RETRY SALA_SLEEP_QUIET SALA_ACTIVITY_CMD SALA_ACTIVITY_TIMEOUT SALA_SLEEP_PIN_DIR \
      SALA_AGENT_SLEEP SALA_AGENT_SLEEP_AFTER SALA_AGENT_SLEEP_PER_TICK SALA_AGENT_SLEEP_QUIET SALA_AGENT_SLEEP_RETRY SALA_RETIRE_ITEMS_CMD SLEEP_SETTLE_SECONDS
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
SANDBOX=""; SOCK="sala-agentsleep-$$"; T="tmux -L $SOCK -f /dev/null"
cleanup() {
    $T kill-server 2>/dev/null; tmux_socket_rm; sleep 1
    [ -z "$SANDBOX" ] || { kill_fake_claude "$FAKEBIN"; exec 8<&-; rm -rf "$SANDBOX" 2>/dev/null; }
    true
}; trap cleanup EXIT   # set before the temp folder exists
SANDBOX=$(mktemp -d); export HOME=$SANDBOX SALA_TZ=Etc/UTC SALA_CONFIG=/dev/null
case "$HOME" in /tmp/*|"${TMPDIR:-/tmp}"/*) ;; *) echo "agentsleep: HOME is not a temporary directory ($HOME) - refusing to run"; exit 1;; esac
exec 8< "$SANDBOX"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
as_op_unit   # the guarded verbs this suite runs itself stand for the queue's runner (tests/lib.sh, 5)
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects/x" "$HOME/.local/bin" "$HOME/.local/share/tmux/resurrect" "$HOME/.claude-team" "$HOME/work"
touch "$HOME/.claude/salamander-rc.stopped"      # no Remote Control server in the sandbox
printf '{"fake":true}\n' > "$HOME/.claude-team/.credentials.json"
FAKEBIN="$HOME/.local/share/claude/versions/9.9.9"
mkdir -p "$HOME/.local/share/claude/versions"; cc -o "$FAKEBIN" "$ROOT/tests/fake-claude.c" || { rm -rf "$HOME"; exit 1; }
ln -s "$FAKEBIN" "$HOME/.local/bin/claude"
printf '#!/bin/sh\nexit 0\n' > "$HOME/.local/bin/systemd-run"
cat > "$HOME/.local/bin/systemctl" <<'EOF'
#!/bin/bash
case "$*" in *is-active*) exit 3 ;; *is-system-running*) echo running; exit 0 ;; *cat*tmux.service*) exit 1 ;; *) exit 0 ;; esac
EOF
chmod +x "$HOME/.local/bin/systemd-run" "$HOME/.local/bin/systemctl"
export PATH="$HOME/.local/bin:$PATH" FAKE_LOG="$HOME/fake.log" FAKE_TYPED_LOG="$HOME/typed.log"
POSTS="$HOME/posts.txt"; : > "$POSTS"; export SALA_NOTIFY_CMD="{ cat; echo '%%'; } >> $POSTS"
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_AUTO_UPDATE=off SALA_AUTO_RECYCLE=off SALA_AGENT_CHECK=off SALA_SNAPSHOT_CMD="touch $HOME/snap.done"
export SALA_LIMIT_ALERT=off SALA_LIMIT_RESUME=off SALA_STUCK_POST=off   # the other watches: not under test
export SALA_OP_STUCK=off SALA_OP_QUEUE=off SALA_BARE_REVIVE=off   # a queued marker is written and nothing starts it; no bare-pane heal runs beside the passes under test
SALA="$ROOT/bin/salamander"
export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"   # this server stands in for the fleet's
case "$SOCK" in sala-agentsleep-*) ;; *) echo "agentsleep: not a private socket - refusing to run"; exit 1;; esac
WLOG="$HOME/.claude/salamander-watch.log"; : > "$WLOG"
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux    # literal socket: the children run set -u
$T new-session -d -s sala-test-keep -x 200 -y 50 -c "$HOME"; $T set -g exit-empty off   # a server that outlives its last fake
. "$ROOT/lib/common.sh"; . "$ROOT/lib/wrapup.sh"
MAP="$SALA_SIDECAR"
now0=$(date +%s); START=$((now0 - 10800)); TURN=$((now0 - 7200))   # the fakes' process started 3 h ago; their last turn ended 2 h ago
mk() {  # <suffix> <uuid n> [tmux -e options…] → a fake claude in sala-test-<suffix>
    local n="$1" u; u=$(uuid "$2"); shift 2
    $T new-session -d -s "sala-test-$n" -c "$HOME" -e FAKE_SESSION_ID="$u" -e FAKE_NAME="sala-test-$n" -e FAKE_LOG="$FAKE_LOG" -e FAKE_TYPED_LOG="$FAKE_TYPED_LOG" \
        -e FAKE_STARTED_AT="$START" -e FAKE_TURN_MS=1500 "$@"
    $T send-keys -t "sala-test-$n" 'claude' Enter
}
hasclaude() { local pp; pp=$($T list-panes -t "=sala-test-$1" -F '#{pane_pid}' 2>/dev/null | head -1); [ -n "$pp" ] && [ -n "$(claude_pid_under "$pp" 2>/dev/null)" ]; }   # <suffix>
n_starts() { starts "$(uuid "$1")"; }
row() { awk -F'\t' -v s="$1" '$1==s' "$MAP" 2>/dev/null; }
run() { OUT=$("$SALA" "$@" 2>&1); RC=$?; }   # → OUT, RC (stderr in OUT)
tick() { "$SALA" watch >/dev/null 2>&1; }
stoprec() { mkdir -p "$SALA_BUSY_DIR"; printf 'id=t%s\nepoch=%s\nseen=\nseen_status=idle\ntasks=0\ncrons=%s\n' "$1" "$TURN" "${2:-0}" > "$SALA_BUSY_DIR/$(uuid "$1")"; }   # <uuid n> [crons]: the Stop hook's record of a finished turn
wlogn() { grep -c -- "$1" "$WLOG" 2>/dev/null || true; }
nmarkers() { ls "$SALA_SLEEP_DIR" 2>/dev/null | grep -c . || true; }
asleep() { [ -f "$SALA_SLEEP_DIR/$(uuid "$1")" ]; }   # <uuid n>
line_of() { grep -F -- "sala-test-$2 (" <<< "$1" | head -1; }   # <report text> <suffix> → the report's line for that agent
export SALA_SLEEP_DIR   # the children read the same directory (its default under SALA_STATE_DIR)
ACT="$HOME/activity.json"; printf '{"projects": {"p-alpha": {"anchor": null, "owner": null}}}\n' > "$ACT"; export SALA_ACTIVITY_CMD="cat $ACT"
# the stub of stackshot's open-items answer (`client.py get items <key>`): the keys listed in items.movers move an open item, a file items.down makes the call fail
cat > "$HOME/items.sh" <<'EOF'
#!/bin/sh
[ ! -e "$HOME/items.down" ] || { echo "stub: stackshot is down" >&2; exit 1; }
if grep -qxF -- "$1" "$HOME/items.movers" 2>/dev/null; then echo '{"items": [{"shown": "item 7", "roles": ["mover"], "held": false}]}'; else echo '{"items": []}'; fi
EOF
: > "$HOME/items.movers"; export SALA_RETIRE_ITEMS_CMD="sh $HOME/items.sh"
export SALA_AGENT_SLEEP_AFTER=3600 SALA_AGENT_SLEEP_QUIET=3600   # every setting under test is set here; the fakes are idle for hours or a minute, far from these
export SALA_STACKSHOT_INBOX="$HOME/inbox"; mkdir -p "$SALA_STACKSHOT_INBOX/hub" "$SALA_STACKSHOT_INBOX/msg" "$SALA_INBOX_HOLD_DIR"

echo "== setup: private tmux server, isolated HOME, the compiled fake claude, three projects (alp: main + eng, old, aud, new · bet (pinned): main + eng · gam: main + eng, msg)"
mk alp-main 61 -e FAKE_IDLE_AGE=9000; mk alp-eng 62 -e FAKE_IDLE_AGE=9000; mk alp-old 63 -e FAKE_IDLE_AGE=9500; mk alp-aud 64 -e FAKE_IDLE_AGE=9000; mk alp-new 65 -e FAKE_IDLE_AGE=60
mk bet-main 66 -e FAKE_IDLE_AGE=9000; mk bet-eng 67 -e FAKE_IDLE_AGE=9000
mk gam-main 68 -e FAKE_IDLE_AGE=9000; mk gam-eng 69 -e FAKE_IDLE_AGE=8000; mk gam-msg 70 -e FAKE_IDLE_AGE=9000
ALL="alp-main alp-eng alp-old alp-aud alp-new bet-main bet-eng gam-main gam-eng gam-msg"
fake_up $(for n in $ALL; do printf 'sala-test-%s ' "$n"; done) || exit 1
for n in $ALL; do "$SALA" adopt "sala-test-$n" >/dev/null 2>&1 || bad "adopt sala-test-$n failed"; done
for p in "alpha alp-main front" "alpha alp-eng back" "alpha alp-old back" "alpha alp-aud back" "alpha alp-new back" "beta bet-main front" "beta bet-eng back" "gamma gam-main front" "gamma gam-eng back" "gamma gam-msg back"; do
    set -- $p; "$SALA" sessions tag "sala-test-$2" --project "projects/p-$1" --role "$3" >/dev/null 2>&1 || bad "tag $2 failed"
done
for u in 61 62 63 64 65 66 67 68 69 70; do stoprec "$u"; done
printf 'sala-test-alp-aud\n' > "$HOME/items.movers"   # alp-aud moves an open board item
printf '{"id":"g1","src":"msg","to":"sala-test-gam-msg","uuid":"%s","name":"sala-test-gam-msg","pid":"","text":"a message for gam-msg","from":"x"}\n' "$(uuid 70)" > "$SALA_STACKSHOT_INBOX/msg/g1.json"
"$SALA" sleep --pin p-beta --why "a pinned project" >/dev/null 2>&1
[ "$($T display -p '#{socket_path}')" = "$SALA_TMUX_SOCKET" ] && ok "the tmux server is the suite's private socket ($SOCK)" || bad "socket: $($T display -p '#{socket_path}')"
rows0=$(for n in $ALL; do row "sala-test-$n"; done)

echo "== settings: sala config prints them, config.example documents them, the default rest is 12 h"
OUT=$(env -u SALA_AGENT_SLEEP_AFTER -u SALA_AGENT_SLEEP_QUIET "$SALA" config 2>&1)
echo "$OUT" | grep -qE '^SALA_AGENT_SLEEP +off$' && echo "$OUT" | grep -qE '^SALA_AGENT_SLEEP_AFTER +43200$' && echo "$OUT" | grep -qE '^SALA_AGENT_SLEEP_PER_TICK +1$' && echo "$OUT" | grep -qE '^SALA_AGENT_SLEEP_QUIET +3600$' && echo "$OUT" | grep -qE '^SALA_AGENT_SLEEP_RETRY +1800$' && ok "config: SALA_AGENT_SLEEP off, _AFTER 43200, _PER_TICK 1, _QUIET 3600, _RETRY 1800" || bad "config: $(echo "$OUT" | grep AGENT_SLEEP)"
OUT=$(SALA_AGENT_SLEEP=on SALA_AGENT_SLEEP_PER_TICK=3 "$SALA" config 2>&1); echo "$OUT" | grep -qE '^SALA_AGENT_SLEEP +on$' && echo "$OUT" | grep -qE '^SALA_AGENT_SLEEP_PER_TICK +3$' && ok "config: a value set in the environment or the config is the one printed" || bad "config on: $(echo "$OUT" | grep AGENT_SLEEP)"
miss=""; for v in SALA_AGENT_SLEEP SALA_AGENT_SLEEP_AFTER SALA_AGENT_SLEEP_PER_TICK SALA_AGENT_SLEEP_QUIET SALA_AGENT_SLEEP_RETRY; do grep -q "^#$v=" "$ROOT/config.example" || miss="$miss $v"; done
[ -z "$miss" ] && grep -q '^#SALA_AGENT_SLEEP=off' "$ROOT/config.example" && ok "config.example documents the five settings, SALA_AGENT_SLEEP off" || bad "config.example lacks:$miss"
OUT=$(env -u SALA_AGENT_SLEEP_AFTER "$SALA" sleep --candidates 2>&1)
has "$(line_of "$OUT" alp-eng)" "not yet 43200 s" && ok "with the default 12 h an agent idle for 2.5 h is not rested ('not yet 43200 s')" || bad "default after: $(line_of "$OUT" alp-eng)"

echo "== the report: one line per back agent, none for a front agent, nothing changed"
SUM0=$(cat "$MAP" | cksum); REG0=$(cat "$SALA_SESSIONS_FILE" | cksum)
run sleep --candidates; REP=$OUT
has "$REP" "SALA_AGENT_SLEEP is off" && ok "off: the report says the pass is off and what it would do with it on" || bad "report off text: $REP"
L=$(line_of "$REP" alp-old); has "$L" "candidate" && [[ "$L" == *"idle "*" h "* ]] && has "$L" "would be put to sleep" && ok "alp-old (idle longest) is the candidate the next run takes: candidate, idle time, 'would be put to sleep'" || bad "alp-old: $L"
L=$(line_of "$REP" alp-eng); has "$L" "candidate" && has "$L" "waits for a later run" && ok "alp-eng is ready but over the per-run cap of 1: 'waits for a later run'" || bad "alp-eng: $L"
L=$(line_of "$REP" gam-eng); has "$L" "candidate" && has "$L" "waits for a later run" && ok "gam-eng (idle less) is also ready and waits" || bad "gam-eng: $L"
L=$(line_of "$REP" alp-aud); has "$L" "open-item" && has "$L" "item 7" && ok "alp-aud moves an open board item: open-item, item 7 named" || bad "alp-aud: $L"
L=$(line_of "$REP" alp-new); has "$L" "awake" && has "$L" "not yet 3600 s" && ok "alp-new idle a minute: awake, 'not yet 3600 s'" || bad "alp-new: $L"
L=$(line_of "$REP" bet-eng); has "$L" "pinned" && has "$L" "p-beta is pinned" && ok "bet-eng: its project is pinned" || bad "bet-eng: $L"
L=$(line_of "$REP" gam-msg); has "$L" "awake" && has "$L" "message waits for it" && ok "gam-msg: a stackshot message waits for it, so it stays awake" || bad "gam-msg: $L"
! has "$REP" "sala-test-alp-main (" && ! has "$REP" "sala-test-bet-main (" && ! has "$REP" "sala-test-gam-main (" && ok "no line for a front agent" || bad "a front agent is on the report"
[ "$(grep -c 'would be put to sleep' <<< "$REP")" = 1 ] && ok "exactly one agent would be put to sleep (the cap)" || bad "would-be count: $(grep -c 'would be put to sleep' <<< "$REP")"
DRY=$("$SALA" watch --sleep --dry-run 2>&1)
has "$(line_of "$DRY" alp-old)" "would be put to sleep" && ok "watch --sleep --dry-run prints the same lines" || bad "dry: $DRY"
[ "$(cat "$MAP" | cksum)" = "$SUM0" ] && [ "$(cat "$SALA_SESSIONS_FILE" | cksum)" = "$REG0" ] && [ "$(nmarkers)" = 0 ] && hasclaude alp-old && ok "the reports changed nothing (pane map, registry, markers, claude)" || bad "a report changed state"

echo "== off (the default): a full tick and watch --sleep put nothing to sleep"
tick; "$SALA" watch --sleep >/dev/null 2>&1
[ "$(nmarkers)" = 0 ] && [ "$(wlogn 'agent-sleep:')" = 0 ] && hasclaude alp-old && ok "SALA_AGENT_SLEEP off: no marker, no log line, every claude runs" || bad "off: markers $(nmarkers), log $(grep 'agent-sleep' "$WLOG")"

echo "== on, one per run: the longest-idle candidate falls asleep, nothing else does"
export SALA_AGENT_SLEEP=on
"$SALA" watch --sleep >/dev/null 2>&1
asleep 63 && [ "$(nmarkers)" = 1 ] && ! hasclaude alp-old && ok "run 1: alp-old (idle longest) is asleep, and only it: one marker, its claude ended" || bad "run 1: markers $(ls "$SALA_SLEEP_DIR")"
[ "$(row sala-test-alp-old)" = "$(awk -F'\t' -v s=sala-test-alp-old '$1==s' <<< "$rows0")" ] && $T has-session -t =sala-test-alp-old 2>/dev/null && ok "its tmux session and pane-map row are kept, byte for byte" || bad "alp-old's row or session changed"
[ "$(wlogn 'agent-sleep: put sala-test-alp-old (p-alpha) to sleep — idle [0-9]* h')" = 1 ] && has "$(grep 'agent-sleep: put' "$WLOG")" "a message for it wakes it into the same conversation" && ok "one watch-log line with the reason: idle time, past the rest, nothing in flight, no open item" || bad "log: $(grep agent-sleep "$WLOG")"
grep -P "\tsleep\tsala-test-alp-old\t" "$SALA_STATE_DIR/sleep.log" | grep -q "SALA_AGENT_SLEEP" && ok "sleep.log has the sleep with its reason" || bad "sleep.log: $(cat "$SALA_STATE_DIR/sleep.log" 2>/dev/null)"
run sleep --candidates
has "$(line_of "$OUT" alp-old)" "sleeping" && has "$(line_of "$OUT" alp-old)" "no claude running" && has "$(line_of "$OUT" alp-eng)" "would be put to sleep" && ! has "$OUT" "SALA_AGENT_SLEEP is off" && ok "the report now says sleeping for alp-old and marks alp-eng next (and no longer says off)" || bad "report 2: $OUT"
"$SALA" watch --sleep >/dev/null 2>&1
asleep 62 && [ "$(nmarkers)" = 2 ] && hasclaude gam-eng && ok "run 2: alp-eng is asleep (the next longest idle); gam-eng waits for its turn" || bad "run 2: $(ls "$SALA_SLEEP_DIR")"
tick
asleep 69 && [ "$(nmarkers)" = 3 ] && ok "a full tick (watch) runs the pass too: run 3 puts gam-eng to sleep" || bad "run 3: $(ls "$SALA_SLEEP_DIR")"
"$SALA" watch --sleep >/dev/null 2>&1; tick
[ "$(nmarkers)" = 3 ] && ! asleep 64 && ! asleep 65 && ! asleep 67 && ! asleep 68 && ! asleep 70 && ! asleep 61 && ! asleep 66 && ok "further runs sleep nobody: alp-aud (open item), alp-new (not rested), bet-eng (pinned project), gam-msg (a message waits), the three front agents stay awake" || bad "markers: $(ls "$SALA_SLEEP_DIR")"
[ "$(wlogn 'agent-sleep: put')" = 3 ] && ok "one log line per sleep, three in all" || bad "log lines: $(grep -c 'agent-sleep: put' "$WLOG")"

echo "== the wake: a message line wakes the sleeper into the same conversation (the watch's wake_tick, always on)"
printf '{"id":"w1","src":"msg","to":"sala-test-alp-old","uuid":"%s","name":"sala-test-alp-old","pid":"","text":"wake up alp-old","from":"x"}\n' "$(uuid 63)" > "$SALA_STACKSHOT_INBOX/msg/w1.json"
SUMI=$(cat "$SALA_STACKSHOT_INBOX/msg/w1.json" | cksum); s63=$(n_starts 63); s62=$(n_starts 62)
"$SALA" watch --wake --dry-run 2>&1 | grep -q "sala-test-alp-old.*would be woken" && ok "watch --wake --dry-run says it would wake alp-old (not alp-eng, which has no line)" || bad "wake dry run"
"$SALA" watch --wake >/dev/null 2>&1
waitfor 'hasclaude alp-old' 60
hasclaude alp-old && ! asleep 63 && [ "$(n_starts 63)" = "$((s63 + 1))" ] && ok "alp-old runs again: its marker is gone and its conversation (id $(uuid 63)) was started once more" || bad "wake: starts $(n_starts 63) vs $s63; markers $(ls "$SALA_SLEEP_DIR")"
grep -q "$(uuid 63)" <<< "$(row sala-test-alp-old)" && ok "the pane-map row still names the same conversation id" || bad "row: $(row sala-test-alp-old)"
! hasclaude alp-eng && asleep 62 && [ "$(n_starts 62)" = "$s62" ] && ok "alp-eng, with no line for it, stays asleep" || bad "alp-eng woke"
[ "$(cat "$SALA_STACKSHOT_INBOX/msg/w1.json" | cksum)" = "$SUMI" ] && ok "the message line is still in the inbox, byte for byte (the pane takes it)" || bad "inbox changed"
[ "$(wlogn 'wake: woke sala-test-alp-old — inbox line waiting')" = 1 ] && grep -qP "\twake\tsala-test-alp-old\t" "$SALA_STATE_DIR/sleep.log" && ok "one wake log line, one sleep.log line" || bad "wake log: $(grep 'wake:' "$WLOG")"

rm -f "$SALA_STACKSHOT_INBOX/msg/w1.json"   # the resumed pane has taken its line (the fake claude takes none)

echo "== the quiet period after a wake: the woken agent is not slept again at once"
"$SALA" watch --sleep >/dev/null 2>&1
! asleep 63 && hasclaude alp-old && ok "SALA_AGENT_SLEEP_QUIET (3600): alp-old, still idle for hours by its registry row, is left alone" || bad "alp-old slept again"
run sleep --candidates; has "$(line_of "$OUT" alp-old)" "woken" && has "$(line_of "$OUT" alp-old)" "left alone for 60 min" && ok "the report says so: 'woken N min ago, left alone for 60 min'" || bad "report: $(line_of "$OUT" alp-old)"
rm -f "$SALA_SLEEP_DIR.woke/$(uuid 63)"
run sleep --candidates; has "$(line_of "$OUT" alp-old)" "candidate" && ok "with its wake stamp gone it is a candidate again" || bad "report: $(line_of "$OUT" alp-old)"

wakeup() {  # <suffix> <uuid n> → wakes the sleeper by hand and clears its wake stamp, so the quiet period is over
    "$SALA" wake "sala-test-$1" >/dev/null 2>&1; waitfor "hasclaude $1" 60; rm -f "$SALA_SLEEP_DIR.woke/$(uuid "$2")"
}
UST="$HOME/unit.state"; ULOG="$HOME/unit.log"; : > "$UST"; : > "$ULOG"
inproc() {  # <command…> → runs a function of the pass in a subshell with a private watch state and log (the watch's own helpers, as tests/sleepproject.sh drives its pass)
    ( WSTATE=$UST; WLOG=$ULOG; wlog() { echo "$*" >> "$ULOG"; }; st_get() { _kv_first "$WSTATE" "$1"; }; st_set() { _kv_set "$WSTATE" "$1" "$2"; }
      st_del() { _kv_without "$WSTATE" "$1" > "$WSTATE.tmp.$$" 2>/dev/null; mv -f "$WSTATE.tmp.$$" "$WSTATE"; }
      "$@" )
}

echo "== the retry wait: a failed sleep is logged, skipped, and the next candidate is tried instead"
wakeup alp-eng 62
cat > "$HOME/failbin" <<'EOF'
#!/bin/sh
echo "✗ $2: not put to sleep — the stub refuses"; exit 1
EOF
chmod +x "$HOME/failbin"
export SALA_AGENT_SLEEP_RETRY=1800
SALA_BIN="$HOME/failbin" inproc agent_sleep_locked
[ "$(grep -c 'agent-sleep: sala-test-alp-old (p-alpha) not put to sleep — ✗ sala-test-alp-old: not put to sleep — the stub refuses; asked again after 30 min' "$ULOG")" = 1 ] && ! asleep 63 && grep -q '^agentsleepfail\.' "$UST" && ok "the refusal is logged with its reason and the retry time, and kept as a failure time; the agent stays awake" || bad "fail log: $(cat "$ULOG")"
REP=$(inproc agent_report); has "$(line_of "$REP" alp-old)" "skipped until its retry time (30 min)" && has "$(line_of "$REP" alp-eng)" "would be put to sleep" && ok "the report skips alp-old until its retry time and marks alp-eng for the next run" || bad "retry report: $(line_of "$REP" alp-old) / $(line_of "$REP" alp-eng)"
inproc agent_sleep_locked
asleep 62 && ! asleep 63 && grep -q 'agent-sleep: put sala-test-alp-eng' "$ULOG" && ok "the next run (the real verb): alp-old is in its retry wait, so alp-eng is tried instead and falls asleep" || bad "retry run: $(ls "$SALA_SLEEP_DIR"); $(cat "$ULOG")"

echo "== the per-run cap: 0 = none, 2 = two"
wakeup alp-eng 62; wakeup gam-eng 69; n0=$(nmarkers)
export SALA_AGENT_SLEEP_PER_TICK=0
"$SALA" watch --sleep >/dev/null 2>&1
[ "$(nmarkers)" = "$n0" ] && ok "SALA_AGENT_SLEEP_PER_TICK=0: nothing falls asleep (three candidates wait)" || bad "cap 0: $(ls "$SALA_SLEEP_DIR")"
export SALA_AGENT_SLEEP_PER_TICK=2
"$SALA" watch --sleep >/dev/null 2>&1
asleep 63 && asleep 62 && ! asleep 69 && [ "$(nmarkers)" = $((n0 + 2)) ] && ok "SALA_AGENT_SLEEP_PER_TICK=2: two in one run, the two longest idle (alp-old, alp-eng); gam-eng waits" || bad "cap 2: $(ls "$SALA_SLEEP_DIR")"
export SALA_AGENT_SLEEP_PER_TICK=1

echo "== a stackshot that cannot be asked keeps the agent awake"
printf 'x\n' > "$HOME/items.down"
run sleep --candidates; L=$(line_of "$OUT" gam-eng)
has "$L" "awake" && has "$L" "could not be asked" && has "$L" "stays awake" && ok "stackshot down: the report says it could not be asked what gam-eng moves, so it stays awake" || bad "down: $L"
rm -f "$HOME/items.down"

echo "== junk in a setting is the default; the whole-project tick is untouched"
OUT=$(SALA_AGENT_SLEEP_AFTER=abc "$SALA" sleep --candidates 2>&1)
has "$(line_of "$OUT" alp-new)" "not yet 43200 s" && [ "$(SALA_AGENT_SLEEP_QUIET=0 agent_sleep_quiet)" = 3600 ] && [ "$(SALA_AGENT_SLEEP_PER_TICK=x agent_sleep_cap)" = 1 ] && [ "$(SALA_AGENT_SLEEP_RETRY=-5 agent_sleep_retry)" = 1800 ] && ok "SALA_AGENT_SLEEP_AFTER=abc reads as 43200, QUIET=0 as 3600, PER_TICK=x as 1, RETRY=-5 as 1800" || bad "junk: $(line_of "$OUT" alp-new)"
[ "${SALA_IDLE_SLEEP:-off}" = off ] && has "$(SALA_AGENT_SLEEP=off "$SALA" sleep --candidates 2>&1)" "SALA_IDLE_SLEEP is off" && ok "the old whole-project tick is still there, off by default, and its report still prints" || bad "project tick report missing"

echo "== leading zeros: 08 and 010 are eight and ten, not an octal error"
z=$(SALA_AGENT_SLEEP_AFTER=0000 SALA_AGENT_SLEEP_PER_TICK=08 SALA_AGENT_SLEEP_QUIET=010 SALA_AGENT_SLEEP_RETRY=09 bash -c ". '$ROOT/lib/common.sh'; . '$ROOT/lib/wrapup.sh'; echo \$(agent_sleep_after) \$(agent_sleep_cap) \$(agent_sleep_quiet) \$(agent_sleep_retry)" 2>&1)
[ "$z" = "43200 8 10 9" ] && ok "AFTER=0000 is the default 43200, PER_TICK=08 is 8, QUIET=010 is 10, RETRY=09 is 9" || bad "zeros: $z"
OUT=$(SALA_AGENT_SLEEP_AFTER=08 SALA_AGENT_SLEEP_QUIET=010 SALA_AGENT_SLEEP_RETRY=09 SALA_AGENT_SLEEP_PER_TICK=08 "$SALA" sleep --candidates 2>&1)
has "$OUT" "back agents" && ! has "$OUT" "too great" && has "$(line_of "$OUT" alp-new)" "candidate" && ok "the report with all four settings written with a leading zero prints (no 'value too great for base')" || bad "zeros report: $OUT"
SALA_AGENT_SLEEP_AFTER=08 SALA_AGENT_SLEEP_QUIET=010 SALA_AGENT_SLEEP_RETRY=09 inproc agent_sleep_locked >/dev/null 2>&1; [ "$?" = 0 ] && ok "the pass itself runs with them (exit 0)" || bad "pass with zeros failed"

echo "== both switches on: the whole-project tick stands aside and no agent is listed twice; the agent switch off: the project tick is as before"
cat > "$HOME/unit-tick.sh" <<'EOF'
sleep_locked() { echo CALLED >> "$HOME/project.calls"; }
sleep_tick
EOF
: > "$HOME/project.calls"; : > "$ULOG"
SALA_IDLE_SLEEP=on SALA_AGENT_SLEEP=on inproc bash -c ". '$ROOT/lib/common.sh'; . '$ROOT/lib/wrapup.sh'; wlog() { echo \"\$*\" >> '$ULOG'; }; . '$HOME/unit-tick.sh'" >/dev/null 2>&1
[ ! -s "$HOME/project.calls" ] && [ "$(grep -c 'the whole-project tick stands aside' "$ULOG")" = 1 ] && ok "both on: sleep_tick does not run the project pass and says so in one log line" || bad "both on: calls $(cat "$HOME/project.calls"), log $(cat "$ULOG")"
OUT=$(SALA_IDLE_SLEEP=on SALA_AGENT_SLEEP=on "$SALA" sleep --candidates 2>&1)
! grep -q '^p-' <<< "$OUT" && has "$OUT" "the per-agent sleep is in charge" && [ "$(grep -c 'sala-test-alp-eng (' <<< "$OUT")" = 1 ] && ok "both on: the report has no project section, one line saying the per-agent pass is in charge, and each agent once" || bad "both on report: $OUT"
: > "$HOME/project.calls"; : > "$ULOG"
SALA_IDLE_SLEEP=on SALA_AGENT_SLEEP=off inproc bash -c ". '$ROOT/lib/common.sh'; . '$ROOT/lib/wrapup.sh'; wlog() { :; }; . '$HOME/unit-tick.sh'" >/dev/null 2>&1
[ -s "$HOME/project.calls" ] && ok "the agent switch off, the project switch on: the project tick runs as before" || bad "project tick did not run with the agent switch off"
OUT=$(SALA_IDLE_SLEEP=on SALA_AGENT_SLEEP=off "$SALA" sleep --candidates 2>&1)
grep -q '^p-alpha' <<< "$OUT" && ! has "$OUT" "the per-agent sleep is in charge" && ok "the agent switch off: the project lines are in the report as before" || bad "off report: $OUT"
rm -f "$HOME/unit-tick.sh" "$HOME/project.calls"

echo "== the verb asks again, with the hold in place, what the pass asked: a pin or an open item that came after the check refuses the sleep"
SLEEP_SETTLE_SECONDS=3600 SLEEP_AGENT_PROJECT=p-beta run sleep sala-test-bet-eng
has "$OUT" "pinned since the check" && hasclaude bet-eng && ! asleep 67 && ok "a pinned project refuses at the re-check; bet-eng keeps its claude" || bad "pin re-check: rc=$RC $OUT"
SLEEP_SETTLE_SECONDS=3600 SLEEP_AGENT_PROJECT=p-alpha run sleep sala-test-alp-aud
has "$OUT" "open board item" && hasclaude alp-aud && ! asleep 64 && ok "an open item refuses at the re-check; alp-aud keeps its claude" || bad "item re-check: rc=$RC $OUT"

[ "$fail" = 0 ] && echo "agentsleep: pass" || echo "agentsleep: FAIL"
exit $fail
