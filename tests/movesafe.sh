#!/usr/bin/env bash
# `salamander move` (lib/move.sh), split out of tests/move.sh so the two run side by side, on the same two fake hosts (tests/fixtures/move-harness.sh, which
# also says what is killed). What is checked here:
#  - sala-web takes no message while a session leaves; nothing starts a half-arrived session; an undone move leaves the source running;
#  - what the receiving side takes: only a transfer it recorded itself, plain files, a bounded size with the headers counted, nothing of another session;
#  - what each step relies on is fsynced by then (a preload that logs every fsync), and `--settle` with a journal or a staged copy gone deletes
#    no transcript and carries on or says what to do.
# Usage: bash tests/movesafe.sh (exit 0 = pass)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME XDG_CONFIG_HOME SALA_SET SALA_SET_SELF SALA_RECYCLE SALA_RETRY_WORKER SALA_LOCK_WHO SALA_LOCK_WAIT SALA_RELAUNCH_KIND \
      SALA_FLEET_HOSTS SALA_CGROUP_FILE SALA_OP_QUEUE SALA_OP_ID SALA_OP_FROM SALA_NO_RELAUNCH SALA_BOOT_ID SALA_CONFIG SALA_OWNER_GATE SALA_SESSION_ID SALA_STATE_DIR SALA_WEB_STATE_DIR
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
. "$ROOT/tests/fixtures/move-harness.sh"

echo "== sala-web on the source takes no message while the session is on its way off this machine"
refusing() {  # <name> → what sala-web on box-1 answers a message for it with (web/src/sala_web/moving.py); nothing: it takes it
    python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import moving; print(moving.why(sys.argv[2], sys.argv[3]) or "")' "$ROOT/web/src/sala_web" "$BASE/h1/.local/state/salamander" "$1"
}
new t5 63 || exit 1
[ -z "$(refusing $N-t5)" ] || bad "refused with no move"
cat > "$BASE/at-finish" <<HOOK
python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import moving; print(moving.why(sys.argv[2], sys.argv[3]) or "")' "$ROOT/web/src/sala_web" "$BASE/h1/.local/state/salamander" $N-t5 > "$BASE/during-finish" 2>&1
HOOK
DEST_STOP=dest-before-install sala 1 move $N-t5 --to box-2 >/dev/null 2>&1
rm -f "${BASE:?}/at-finish"
has "$(cat "$BASE/during-finish")" "is moving to another machine" && ok "refused while the destination finishes" || bad "during finish: $(cat "$BASE/during-finish")"
has "$(refusing $N-t5)" "is moving to another machine" && ok "and while a committed move is stuck" || bad "stuck: $(refusing $N-t5)"
sala 1 move --settle $N-t5 >/dev/null 2>&1
[ -z "$(refusing $N-t5)" ] && settled t5 63 2 && ok "and no longer once it is settled" || bad "after settle: $(refusing $N-t5) $(state t5 63)"
drop t5

echo "== stopped between the pane-map row and the settings: nothing on the destination starts it, or its name, until settle"
new w 48 || exit 1
U=$(uuid 48)
sala 1 lane subscription-1 $N-w >/dev/null 2>&1; sala 1 model opus $N-w >/dev/null 2>&1
ID=$(rowid 1 $N-w)
OUT=$(DEST_STOP=dest-mid-install sala 1 move $N-w --to box-2 2>&1) && bad "the stop before the row did not happen: $OUT"
OUT=$(sala 2 spawn $N-w --cwd "$WORK" --dry-run 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" "move --settle" && ok "no spawn of the name before the row is written" || bad "spawn (rc=$rc): $OUT"
sala 1 move --settle $N-w >/dev/null 2>&1; sala 2 move --settle $N-w >/dev/null 2>&1; drop w
new v 49 || exit 1
U=$(uuid 49)
sala 1 lane subscription-1 $N-v >/dev/null 2>&1; sala 1 model opus $N-v >/dev/null 2>&1
ID=$(rowid 1 $N-v)
OUT=$(DEST_STOP=dest-after-row sala 1 move $N-v --to box-2 2>&1) && bad "the stop after the row did not happen: $OUT"
OUT=$(sala 2 restore $N-v 2>&1)
sleep 3
[ "$(claudes 2 "$U")" = 0 ] && has "$OUT" "move --settle" && ok "restore refuses it" || bad "restore: claudes=$(claudes 2 "$U"): $OUT"
tm 2 has-session -t "=$N-v" 2>/dev/null || tm 2 new-session -d -s "$N-v" -c "$WORK" -e FAKE_NAME="$N-v"
OUT=$(sala 2 revive --only $N-v 2>&1)
sleep 3
[ "$(claudes 2 "$U")" = 0 ] && has "$OUT" "move --settle" && ok "revive refuses it" || bad "revive: claudes=$(claudes 2 "$U"): $OUT"
tm 2 kill-session -t "=$N-v" 2>/dev/null
OUT=$(sala 1 move --settle $N-v 2>&1); OUT+=$'\n'$(sala 2 move --settle $N-v 2>&1)
settled v 49 2 && [ -n "$ID" ] && [ "$(rowid 2 $N-v)" = "$ID" ] && grep -q "$N-v" "$BASE/h2/.local/state/salamander/models.tsv" && grep -q "$N-v" "$BASE/h2/.local/state/salamander/lanes.tsv" &&
    ok "settle finishes it with its lane, model and registry id" || bad "settle (id '$ID' there '$(rowid 2 $N-v)'): $OUT $(state v 49)"
drop v

echo "== the destination could not be reached when the move was undone: its watch drops the staged copy"
new o 50 || exit 1
SALA_MOVE_STOP_AT=after-stage sala 1 move $N-o --to box-2 >/dev/null 2>&1
touch "$BASE/unreachable"; OUT=$(sala 1 move --settle $N-o 2>&1); rm -f "$BASE/unreachable"
[ -e "$BASE/h2/.local/state/salamander/moves-in/$N-o/bundle" ] || bad "no staged copy left to drop: $OUT"
flock "$BASE/h2/.local/state/salamander/moves-in/.$N-o.lock" "$BASE/on" 2 "$SALA_BIN" watch --moves >/dev/null 2>&1
[ -e "$BASE/h2/.local/state/salamander/moves-in/$N-o/bundle" ] && ok "a move that a run is at work on is left to that run" || bad "settled beside a run at work"
OUT=$(tick 2 2>&1)
[ -z "$(left)" ] && [ ! -e "$BASE/h2/.local/state/salamander/moves-in/.arrivals/$N-o" ] && [ "$(record $N-o)" = "box-1 owned" ] && ok "dropped, and the record is still box-1's" || bad "orphan: $OUT $(state o 50)"
drop o

record_put() {  # <name> <machine> <state> [<epoch>]
    python3 -c 'import json,sys; p=sys.argv[1]; d=json.load(open(p)); d[sys.argv[2]]={"machine":sys.argv[3],"epoch":int((sys.argv[5:] or [3])[0]),"state":sys.argv[4]}; json.dump(d,open(p,"w"))' "$BASE/srv/owners.json" "$@"
}
echo "== a staged copy whose move never comes to anything: the watch does not run settle at every tick for it"
S2W="$BASE/h2/.local/state/salamander"; L2="$BASE/h2/.claude"
kept() { grep -c "$N-r: a copy is staged here" "$L2/salamander-move.log" 2>/dev/null; }   # one line a settle run
ticks() { local i; for ((i = 0; i < $1; i++)); do sala 2 watch --moves >/dev/null 2>&1; done; }
later() { touch -d "$1 ago" "$S2W/movesettle.tries" 2>/dev/null; }   # as if the last run were that long ago
new r 55 || exit 1
SALA_MOVE_STOP_AT=after-aside sala 1 move $N-r --to box-2 >/dev/null 2>&1
ticks 8
n=$(kept)
[ "$n" = 3 ] && ok "eight ticks: three settle runs" || bad "eight ticks ran settle $n times"
grep -q "still unfinished after 3 settle runs" "$L2"/salamander-watch.log && ok "and the watch log says it is still unfinished" || bad "nothing in the watch log"
later '31 minutes'; ticks 2
[ "$(kept)" = 4 ] && ok "it is run again once the gap has passed" || bad "after the gap: $(kept) runs"
for i in 1 2 3 4 5 6; do later '1 hour'; ticks 1; done
n=$(kept); later '31 minutes'; ticks 1
[ "$(kept)" = $((n + 1)) ] && ok "and the gap stays at half an hour or less" || bad "the gap grew: $n runs, then $(kept)"
touch "$BASE/srv/down"; later '31 minutes'; ticks 4; rm -f "${BASE:?}/srv/down"
grep -q "$N-r.*stays as it is" "$L2/salamander-move.log" && ok "a run that fails says so in the move log" || bad "no failure logged"
E=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]]["epoch"])' "$BASE/srv/owners.json" $N-r)
record_put $N-r box-2 owned $((E + 1))   # the commit lands, and the source is not heard from: nothing on box-2 changes
later '31 minutes'; ticks 1
waitfor "[ \"\$(claudes 2 $(uuid 55))\" = 1 ]" 40
[ "$(claudes 2 "$(uuid 55)")" = 1 ] && [ ! -e "$S2W/moves-in/.arrivals/$N-r" ] && ok "a later run finishes it" || bad "not finished: $(state r 55)"
sala 1 move --settle $N-r >/dev/null 2>&1
settled r 55 2 && ok "and it ends moved" || bad "end: $(state r 55)"
drop r

echo "== the settle count: only a tick that starts settle is counted, and a date in the future holds nothing up"
new k 59 || exit 1
SALA_MOVE_STOP_AT=after-aside sala 1 move $N-k --to box-2 >/dev/null 2>&1
nkept() { grep -c "$N-k: a copy is staged here" "$L2/salamander-move.log" 2>/dev/null; }
refused() { grep -c "refused to launch sala-auto-movesettle" "$L2/salamander-watch.log" 2>/dev/null; }
ticks 1; n=$(nkept)
for i in 1 2 3 4 5 6; do flock "$S2W/moves-in/.$N-k.lock" "$BASE/on" 2 "$SALA_BIN" watch --moves >/dev/null 2>&1; done
ticks 1
[ "$(nkept)" = $((n + 1)) ] && ok "once the run that held the move is gone, the next tick runs settle" || bad "after locked ticks: $n runs, then $(nkept)"
ticks 4; n=$(nkept); touch -d tomorrow "$S2W/movesettle.tries"; ticks 1
[ "$(nkept)" = $((n + 1)) ] && ok "a count dated in the future starts over" || bad "future date: $n runs, then $(nkept)"
ticks 2; later '31 minutes'
cp -p "$BASE/h2/.local/bin/systemd-run" "$BASE/systemd-run.h2"
printf '#!/bin/bash\ncase "$*" in *--unit=sala-auto-movesettle*) exit 1 ;; esac\nexit 0\n' > "$BASE/h2/.local/bin/systemd-run"
n=$(refused); ticks 5
[ "$(refused)" = $((n + 5)) ] && ok "a refused launch is tried again at the next tick, as its log line says" || bad "refused launches: $n, then $(refused)"
cp -p "$BASE/systemd-run.h2" "$BASE/h2/.local/bin/systemd-run"
n=$(nkept); ticks 1
[ "$(nkept)" = $((n + 1)) ] && ok "and it runs once the launch is taken again" || bad "after the refusals: $n runs, then $(nkept)"
sala 1 move --settle $N-k >/dev/null 2>&1; ticks 1
drop k

echo "== a new unfinished move is settled at once, whatever an older one has used up"
new r2 56 || exit 1; new r3 57 || exit 1
SALA_MOVE_STOP_AT=after-stage sala 1 move $N-r2 --to box-2 >/dev/null 2>&1
ticks 6
SALA_MOVE_STOP_AT=after-stage sala 1 move $N-r3 --to box-2 >/dev/null 2>&1
ticks 1
grep -q "$N-r3: a copy is staged here" "$L2/salamander-move.log" && ok "the next tick runs settle for it" || bad "not run for the new one"
sala 1 move --settle $N-r2 >/dev/null 2>&1; sala 1 move --settle $N-r3 >/dev/null 2>&1; ticks 1
[ -z "$(left)" ] && ok "both are dropped once their source undoes them" || bad "left: $(left)"
drop r2; drop r3

echo "== move-recv check takes an input of a bounded size"
new big 58 || exit 1
cat > "$BASE/at-check" <<HOOK
cat > "$BASE/spec"; exec < "$BASE/spec"
HOOK
sala 1 move $N-big --to box-2 --dry-run >/dev/null 2>&1
rm -f "${BASE:?}/at-check"
OUT=$(sala 2 move-recv check $N-big < "$BASE/spec" 2>&1)
[ "$OUT" = "ok box-2" ] || bad "the plain spec was not taken: $OUT"
OUT=$({ cat "$BASE/spec"; head -c 100000 /dev/zero | tr '\0' '\n'; } | sala 2 move-recv check $N-big 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" "input is over" && ok "an oversized one is refused" || bad "oversized (rc=$rc): $OUT"
drop big

echo "== a commit write that lands late: the source takes the record back before it discards anything"
new l 54 || exit 1
touch "$BASE/srv/late"
OUT=$(sala 1 move $N-l --to box-2 2>&1)
settled l 54 2 && ok "it landed first: the move is carried forward, the staged copy kept" || bad "late commit: $OUT $(state l 54)"
rm -f "${BASE:?}/srv/late" "${BASE:?}/srv/late.call"
drop l

echo "== an undone move leaves the source session running where it was"
export SALA_EXIT_WAIT=10
pane_up() {  # <suffix> <n> → the session's own pane runs its claude, not marked asleep
    local name="$N-$1" p; p=$(tm 1 display -p -t "=$name:0" '#{pane_pid}' 2>/dev/null)
    waitfor "pgrep -P '$p' | while read -r c; do [ \"\$BASE/h1/.local/share/claude/versions/9.9.9\" -ef /proc/\$c/exe ] && echo up; done | grep -q up" 20 &&
        [ ! -e "$BASE/h1/.local/state/salamander/sleeping/$(uuid "$2")" ]
}
holder() {  # <n>: a second claude on that conversation, in a tmux session of its own
    "$BASE/on" 1 bash -c 'tmux new-session -d -s holder -c "$1" -e FAKE_SESSION_ID="$2" -e FAKE_NAME=holder && tmux send-keys -t holder claude Enter' _ "$WORK" "$(uuid "$1")"
    waitfor "[ \"\$(claudes 1 $(uuid "$1"))\" = 2 ]" 40
}
new j 51 || exit 1
holder 51 || bad "no second claude"
OUT=$(sala 1 move $N-j --to box-2 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" "another claude" && pane_up j 51 && [ -z "$(left)" ] && ok "a second claude on the conversation: refused before anything is stopped" || bad "holder (rc=$rc): $OUT $(state j 51)"
tm 1 kill-session -t =holder
# the same with a second map row on the conversation, as a rename leaves one
MAP="$BASE/h1/.local/state/salamander/pane-map.tsv"
awk -F'\t' -v OFS='\t' -v from="$N-j" '$1==from {$1="holder"; print}' "$MAP" > "$BASE/row" && cat "$BASE/row" >> "$MAP"
holder 51 || bad "no second claude"
OUT=$(sala 1 move $N-j --to box-2 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" "another claude" && pane_up j 51 && [ -z "$(left)" ] && ok "a second map row on the conversation does not hide its claude" || bad "second row (rc=$rc): $OUT $(state j 51)"
tm 1 kill-session -t =holder; sed -i '/^holder\t/d' "$MAP"; drop j
new y 52 || exit 1
cat > "$BASE/at-check" <<HOOK
"$BASE/on" 1 bash -c 'tmux new-session -d -s holder -c "$WORK" -e FAKE_SESSION_ID=$(uuid 52) -e FAKE_NAME=holder && tmux send-keys -t holder claude Enter'
n=0; until grep -qs "$(uuid 52)" "$BASE/h1/.claude/sessions/"*.json && [ "\$(grep -ls "$(uuid 52)" "$BASE/h1/.claude/sessions/"*.json | wc -l)" = 2 ]; do sleep 0.5; n=\$((n+1)); [ "\$n" -lt 60 ] || break; done
HOOK
OUT=$(sala 1 move $N-y --to box-2 2>&1); rc=$?
rm -f "${BASE:?}/at-check"
[ "$rc" != 0 ] && has "$OUT" "move --settle" && [ "$(record $N-y)" = "box-1 owned" ] && ok "one that comes up during the move: undone, and it says what is left" || bad "late holder (rc=$rc): $OUT $(state y 52)"
tm 1 kill-session -t =holder; waitfor "[ \"\$(claudes 1 $(uuid 52))\" = 0 ]" 20
OUT=$(sala 1 move --settle $N-y 2>&1)
pane_up y 52 && [ -z "$(left)" ] && ok "and once it is gone, settle has the session running again" || bad "settle after the holder: $OUT $(state y 52)"
drop y
new g 53 || exit 1
SALA_MOVE_STOP_AT=after-moving sala 1 move $N-g --to box-2 >/dev/null 2>&1
tm 1 send-keys -t "=$N-g:0" /exit Enter; waitfor "[ \"\$(claudes 1 $(uuid 53))\" = 0 ]" 20 || bad "its claude did not end: $(state g 53)"
OUT=$(sala 1 move --settle $N-g 2>&1)
pane_up g 53 && ok "a claude that ended after the stop gave up is started again" || bad "ended late: $OUT $(state g 53)"
drop g
unset SALA_EXIT_WAIT

echo "== a bundle whose conversation id is not one is refused"
badbundle() {  # <file> <name>
    python3 -I - "$1" "$2" <<'PY'
import io, json, sys, tarfile
data = json.dumps({"name": sys.argv[2], "uuid": "x; touch pwned", "xfer": "00000000-0000-4000-8000-000000000000", "files": [], "cwd": "/", "awake": "1"}).encode()
with tarfile.open(sys.argv[1], "w:gz") as t:
    i = tarfile.TarInfo("meta.json"); i.size = len(data); t.addfile(i, io.BytesIO(data))
PY
}
badbundle "$BASE/bad.tgz" $N-bad
record_put $N-bad box-1 moving; record_put $N-cut box-1 moving
OUT=$(sala 2 move-recv stage $N-bad 00000000-0000-4000-8000-000000000000 < "$BASE/bad.tgz" 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" "conversation id" && [ ! -e "$BASE/h2/.local/state/salamander/moves-in/$N-bad" ] && ok "stage refuses it and leaves no folder" || bad "stage (rc=$rc): $OUT"
OUT=$(head -c 100 "$BASE/bad.tgz" | sala 2 move-recv stage $N-cut 00000000-0000-4000-8000-000000000000 2>&1); rc=$?
[ "$rc" != 0 ] && [ ! -e "$BASE/h2/.local/state/salamander/moves-in/$N-cut" ] && ok "a stream cut mid-way leaves no folder" || bad "cut stream (rc=$rc): $OUT"
mkdir -p "$BASE/h2/.local/state/salamander/moves-in/$N-bad"; cp "$BASE/bad.tgz" "$BASE/h2/.local/state/salamander/moves-in/$N-bad/bundle"
python3 -c 'import json,sys; p=sys.argv[1]; d=json.load(open(p)); d[sys.argv[2]]={"machine":"box-2","epoch":3,"state":"owned"}; json.dump(d,open(p,"w"))' "$BASE/srv/owners.json" $N-bad
OUT=$(sala 2 move-recv finish $N-bad 00000000-0000-4000-8000-000000000000 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" "nothing is staged here" && ! tm 2 has-session -t "=$N-bad" 2>/dev/null && ok "finish installs nothing this machine did not record taking" || bad "finish (rc=$rc): $OUT"
rm -rf "${BASE:?}/h2/.local/state/salamander/moves-in/$N-bad"

echo "== a plain sleep does not take the move's waivers"
new g 44 || exit 1
OUT=$(on 1 env SALA_MOVE=1 SALA_CHAT_SESSION=$N-g "$SALA_BIN" sleep $N-g 2>&1); [ "$?" != 0 ] && [ "$(claudes 1 "$(uuid 44)")" = 1 ] && ok "SALA_MOVE=1 with no move journal: the front agent is not slept" || bad "waived without a journal: $OUT"
drop g

echo "== the set-aside transcripts are never deleted when they cannot be kept"
new k 45 || exit 1
rm -rf "$BASE/h1/.local/state/salamander/moved-away"; : > "$BASE/h1/.local/state/salamander/moved-away"
OUT=$(sala 1 move $N-k --to box-2 2>&1); rc=$?
[ "$rc" != 0 ] && [ -n "$(find "$BASE/h1/.local/state/salamander/moves/$N-k/aside" -name "$(uuid 45).jsonl" 2>/dev/null)" ] && ok "they stay, and the move says so" || bad "moved-away not writable (rc=$rc): $OUT"
rm -f "$BASE/h1/.local/state/salamander/moved-away"
OUT=$(sala 1 move --settle $N-k 2>&1); settled k 45 2 && [ -n "$(find "$BASE/h1/.local/state/salamander/moved-away" -name "$(uuid 45).jsonl")" ] && ok "settle then keeps them" || bad "settle: $OUT $(state k 45)"
drop k

echo "== a set-aside copy across file systems, stopped half way, is not put back over the whole file"
python3 -I - "$LIB_MOVEBUNDLE_PY_DIR" "$BASE/xfs" <<'PY' && ok "the whole file survives" || bad "a partial copy replaced the transcript"
import errno, os, shutil, sys
sys.path.insert(0, sys.argv[1]); import movebundle as m
base = sys.argv[2]; src, away = base + "/projects/p/t.jsonl", base + "/aside/p/t.jsonl"
os.makedirs(os.path.dirname(src)); whole = b"0123456789\n" * 100
open(src, "wb").write(whole)
def cross(real):
    def f(a, b, *x, **k):
        if a == src: raise OSError(errno.EXDEV, "cross-device")
        return real(a, b, *x, **k)
    return f
os.rename, os.replace = cross(os.rename), cross(os.replace)
def half(a, b, *x, **k):
    with open(b, "wb") as f: f.write(whole[:100])
    raise KeyboardInterrupt
shutil.copyfile = half
try: m.shift(src, away)
except KeyboardInterrupt: pass
class A: from_, projects = base + "/aside", base + "/projects"
m.restore(A)
sys.exit(0 if open(src, "rb").read() == whole else 1)
PY

echo "== a power loss: what the next step relies on is on disk by then"
cat > "$BASE/fsynclog.c" <<'C'
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
static void note(int fd) {
    char link[64], path[4096]; const char *log = getenv("FSYNC_LOG"); FILE *f; ssize_t n;
    snprintf(link, sizeof link, "/proc/self/fd/%d", fd);
    n = readlink(link, path, sizeof path - 1);
    if (!log || n < 0 || !(f = fopen(log, "a"))) return;
    path[n] = 0; fprintf(f, "%s\n", path); fclose(f);
}
int fsync(int fd) { note(fd); return ((int (*)(int))dlsym(RTLD_NEXT, "fsync"))(fd); }
int fdatasync(int fd) { note(fd); return ((int (*)(int))dlsym(RTLD_NEXT, "fdatasync"))(fd); }
C
cc -shared -fPIC -o "$BASE/fsynclog.so" "$BASE/fsynclog.c" -ldl || exit 1
S1="$(cd "$BASE" && pwd -P)/h1/.local/state/salamander"; S2="$(cd "$BASE" && pwd -P)/h2/.local/state/salamander"
P1="$(cd "$BASE" && pwd -P)/h1/.claude/projects/$SLUG"; P2="$(cd "$BASE" && pwd -P)/h2/.claude/projects/$SLUG"
flushed() {  # <what> <path…> → every one was fsynced in the last run
    local what=$1 p miss=""; shift
    for p in "$@"; do grep -qxF -- "$p" "$BASE/fsync.log" || miss+=" ${p#"$BASE"/}"; done
    [ -z "$miss" ] && ok "$what" || bad "$what: not flushed:$miss"
}
logged() { rm -f "${BASE:?}/fsync.log"; LD_PRELOAD="$BASE/fsynclog.so" FSYNC_LOG="$BASE/fsync.log" "$@" >/dev/null 2>&1; }
new p1 70 || exit 1
U=$(uuid 70)
SALA_MOVE_STOP_AT=after-journal logged sala 1 move $N-p1 --to box-2
flushed "the journal and its folders, before the record says moving" "$S1/moves/$N-p1/journal.new" "$S1/moves/$N-p1" "$S1/moves" "$S1"
sala 1 move --settle $N-p1 >/dev/null 2>&1
SALA_MOVE_STOP_AT=after-stage logged sala 1 move $N-p1 --to box-2
flushed "the bundle, the record of its arrival and their folders, on both machines, before the source goes on" "$(grep -m1 -x "$S2/moves-in/$N-p1/bundle[.]new[.][A-Za-z0-9]*" "$BASE/fsync.log")" "$S2/moves-in/$N-p1" "$S2/moves-in/.arrivals/$N-p1" "$S2/moves-in/.arrivals" "$S2/moves-in" "$S2" "$S1/moves/$N-p1/bundle"
logged sala 1 move --settle $N-p1
waitfor "[ \"\$(claudes 1 $U)\" = 1 ]" 40
SALA_MOVE_STOP_AT=after-aside logged sala 1 move $N-p1 --to box-2
flushed "the set-aside transcripts and both folders, before the commit" "$S1/moves/$N-p1/aside/$SLUG/$U.jsonl" "$S1/moves/$N-p1/aside/$SLUG" "$S1/moves/$N-p1/aside" "$P1" "$P1/$U/subagents"
logged sala 1 move --settle $N-p1
flushed "an undo flushes the transcripts it put back, before it drops the journal" "$P1" "$P1/$U/subagents"
waitfor "[ \"\$(claudes 1 $U)\" = 1 ]" 40
DEST_STOP=dest-after-install logged sala 1 move $N-p1 --to box-2
flushed "the installed files and rows, before the mark that skips them" "$P2" "$P2/$U/subagents" "$S2/pane-map.tsv" "$S2"
logged sala 2 move --settle $N-p1
flushed "the rows and the mark that it finished, before the staged bundle goes" "$S2/pane-map.tsv" "$S2/moves-in/.done/$N-p1" "$S2/moves-in/.done" "$S2/moves-in"
logged sala 1 move --settle $N-p1
flushed "the kept transcripts, before the source drops its journal" "$S1/moved-away" "$S1/pane-map.tsv"
settled p1 70 2 && ok "and it ends moved" || bad "end: $(state p1 70)"
drop p1

echo "== a journal or a staged copy that is gone: nothing is deleted, and settle carries on or says what to do"
new p2 71 || exit 1
U=$(uuid 71)
SALA_MOVE_STOP_AT=after-aside sala 1 move $N-p2 --to box-2 >/dev/null 2>&1
rm -f "${S1:?}/moves/$N-p2/journal"
OUT=$(sala 1 move --settle $N-p2 2>&1); rc=$?
[ "$rc" = 0 ] && [ -f "$(tfile 1 "$U")" ] && [ "$(record $N-p2)" = "box-1 owned" ] && has "$OUT" "journal is missing" && ok "no journal, not committed: the transcripts are put back and it is this machine's" || bad "lost journal (rc=$rc): $OUT $(state p2 71)"
sala 2 move --settle $N-p2 >/dev/null 2>&1
settled p2 71 1 && ok "and it runs here again" || bad "not running: $(state p2 71)"
drop p2
new p3 72 || exit 1
U=$(uuid 72)
SALA_MOVE_STOP_AT=after-commit sala 1 move $N-p3 --to box-2 >/dev/null 2>&1
rm -f "${S1:?}/moves/$N-p3/journal"
OUT=$(sala 1 move --settle $N-p3 2>&1)
settled p3 72 2 && ok "no journal, committed: carried forward from the record and the kept bundle" || bad "lost journal after commit: $OUT $(state p3 72)"
drop p3
new p5 74 || exit 1
U=$(uuid 74)
DEST_STOP=dest-before-install sala 1 move $N-p5 --to box-2 >/dev/null 2>&1
rm -rf "${S2:?}/moves-in/$N-p5"; rm -f "${S1:?}/moves/$N-p5/journal"
OUT=$(sala 1 move --settle $N-p5 2>&1)
settled p5 74 2 && ok "no journal and no staged copy: the bundle is sent again" || bad "both gone: $OUT $(state p5 74)"
drop p5
new p4 73 || exit 1
DEST_STOP=dest-before-install sala 1 move $N-p4 --to box-2 >/dev/null 2>&1
rm -rf "${S2:?}/moves-in/$N-p4"
OUT=$(sala 2 move --settle $N-p4 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" "on the machine it left" && ok "no staged copy on the destination: it says to settle on the source" || bad "dest with nothing (rc=$rc): $OUT"
OUT=$(sala 1 move --settle $N-p4 2>&1)
settled p4 73 2 && ok "and the source sends the bundle again" || bad "resend: $OUT $(state p4 73)"
drop p4

echo "== a journal that is gone: one more settle finishes what the first could not"
export SALA_EXIT_WAIT=5
new p6 75 || exit 1
SALA_MOVE_STOP_AT=after-aside sala 1 move $N-p6 --to box-2 >/dev/null 2>&1
rm -f "${S1:?}/moves/$N-p6/journal"
"$BASE/on" 1 bash -c 'tmux new-session -d -s holder -c "$1" -e FAKE_SESSION_ID="$2" -e FAKE_NAME=holder && tmux send-keys -t holder claude Enter' _ "$WORK" "$(uuid 75)"
waitfor "[ \"\$(claudes 1 $(uuid 75))\" = 1 ]" 40 || bad "no claude elsewhere"
OUT=$(sala 1 move --settle $N-p6 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" "not running" && ok "it says the session is not running yet" || bad "first settle (rc=$rc): $OUT $(state p6 75)"
tm 1 kill-session -t =holder; waitfor "[ \"\$(claudes 1 $(uuid 75))\" = 0 ]" 20
OUT=$(sala 1 move --settle $N-p6 2>&1); rc=$?
sala 2 move --settle $N-p6 >/dev/null 2>&1   # the copy staged over there, which a lost journal cannot name
[ "$rc" = 0 ] && settled p6 75 1 && ok "the next settle resumes it" || bad "second settle (rc=$rc): $OUT $(state p6 75)"
drop p6
unset SALA_EXIT_WAIT

echo "== a journal that is gone while the owner server is down: nothing is removed"
new p7 76 || exit 1
SALA_MOVE_STOP_AT=after-pack sala 1 move $N-p7 --to box-2 >/dev/null 2>&1
rm -f "${S1:?}/moves/$N-p7/journal"; touch "$BASE/srv/down"
OUT=$(sala 1 move --settle $N-p7 2>&1); rc=$?
rm -f "${BASE:?}/srv/down"
[ "$rc" != 0 ] && [ -f "$S1/moves/$N-p7/bundle" ] && ! has "$OUT" "no unfinished move" && ok "the bundle stays and it says it cannot tell" || bad "server down (rc=$rc): $OUT $(state p7 76)"
OUT=$(sala 1 move --settle $N-p7 2>&1); settled p7 76 1 && ok "and one settle undoes it once the server answers" || bad "after: $OUT $(state p7 76)"
drop p7

echo "== a journal that is gone, and a commit that lands while the source undoes: the record is taken back first"
new p8 77 || exit 1
SALA_MOVE_STOP_AT=after-aside sala 1 move $N-p8 --to box-2 >/dev/null 2>&1
rm -f "${S1:?}/moves/$N-p8/journal"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); json.dump([sys.argv[2], d[sys.argv[2]]["epoch"], "box-2"], open(sys.argv[3],"w"))' "$BASE/srv/owners.json" $N-p8 "$BASE/srv/late.restore"
OUT=$(sala 1 move --settle $N-p8 2>&1); sala 2 move --settle $N-p8 >/dev/null 2>&1
settled p8 77 1 && ok "the late commit is refused: it stays and runs here" || bad "late commit on a lost journal: $OUT $(state p8 77)"
rm -f "${BASE:?}/srv/late.restore"; drop p8

echo "== move-recv is off where no transport is configured, and settle still finishes there"
OUT=$(SALA_MOVE_TRANSPORT='' on 2 env SSH_ORIGINAL_COMMAND="check $N-off" "$ROOT/bin/sala-move-recv" </dev/null 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" "SALA_MOVE_TRANSPORT is not set" && ok "the forced command refuses check" || bad "off check (rc=$rc): $OUT"
record_put $N-off box-1 moving
OUT=$(SALA_MOVE_TRANSPORT='' on 2 env SSH_ORIGINAL_COMMAND="stage $N-off $(uuid 1)" "$ROOT/bin/sala-move-recv" </dev/null 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" "SALA_MOVE_TRANSPORT is not set" && [ ! -e "$S2/moves-in/$N-off" ] && ok "and stage" || bad "off stage (rc=$rc): $OUT"
new p9 78 || exit 1
DEST_STOP=dest-mid-install sala 1 move $N-p9 --to box-2 >/dev/null 2>&1
OUT=$(SALA_MOVE_TRANSPORT='' sala 2 move --settle $N-p9 2>&1); OUT+=$'\n'$(sala 1 move --settle $N-p9 2>&1)
settled p9 78 2 && ok "settle there finishes what was staged" || bad "settle with no transport: $OUT $(state p9 78)"
drop p9

echo "== stage takes a bundle only for a session on its way here, of a bounded size, that writes only what a move writes"
new own 79 || exit 1   # another session, living on box-2: nothing a bundle names may be its
OWNID=$(sala 1 move $N-own --to box-2 >/dev/null 2>&1; rowid 2 $N-own)
[ -n "$OWNID" ] || bad "no session on box-2 to protect"
EVIL=$N-evil; EU=$(uuid 80); H2="$BASE/h2"
mkb() {  # <cwd> <row id, or -> <root> <path> [<size> <random|zero>] → $BASE/evil.tgz
    python3 -I - "$BASE/evil.tgz" "$EVIL" "$EU" "$@" <<'PY'
import hashlib, io, json, os, sys, tarfile
out, name, uuid, cwd, rid, root, path, *size = sys.argv[1:]
data = (os.urandom(int(size[0])) if size[1] == "random" else bytes(int(size[0]))) if size else b"x\n"
row = None if rid == "-" else {"id": rid, "name": name, "transcripts": []}
meta = {"name": name, "uuid": uuid, "cwd": cwd, "awake": "0", "lane": "", "model": "", "effort": "", "xfer": "00000000-0000-4000-8000-000000000000", "row": row,
        "files": [{"root": root, "path": path, "sha256": hashlib.sha256(data).hexdigest(), "mtime_ns": 0}]}
with tarfile.open(out, "w:gz") as t:
    for n, b in (("meta.json", json.dumps(meta).encode()), ("f/0", data)):
        i = tarfile.TarInfo(n); i.size = len(b); t.addfile(i, io.BytesIO(b))
PY
}
staged() { sala 2 move-recv stage $EVIL 00000000-0000-4000-8000-000000000000 < "$BASE/evil.tgz" 2>&1; }
taken() {  # <what> <text expected> <mkb args…> → refused, and nothing is kept
    local what=$1 want=$2 out rc; shift 2; mkb "$@"; out=$(staged); rc=$?
    [ "$rc" != 0 ] && has "$out" "$want" && [ ! -e "$S2/moves-in/$EVIL" ] && [ ! -e "$S2/moves-in/.arrivals/$EVIL" ] && ok "refused: $what" || { bad "$what (rc=$rc): $out"; unstage; }
}
mkb "$WORK" - projects "$SLUG/$EU.jsonl"
record_put $EVIL box-2 moving; OUT=$(staged) && bad "a record moving here took it: $OUT"
record_put $EVIL box-1 owned; OUT=$(staged); [ $? != 0 ] && has "$OUT" "on its way" && ok "refused: a session that is not on its way here" || bad "owned elsewhere: $OUT"
record_put $EVIL box-1 moving; OUT=$(staged) && ok "a sound bundle of a session on its way is taken" || bad "sound bundle: $OUT"
unstage() { rm -rf "${S2:?}/moves-in/$EVIL"; rm -f "${S2:?}/moves-in/.arrivals/$EVIL"; }; unstage
W="not one a move writes"
taken "git config in the memory folder" "a move does not write" "$WORK" - projects "$SLUG/memory/.git/config"
taken ".git under a conversation, in capitals" "a move does not write" "$WORK" - projects "$SLUG/$EU/.GIT/config"
taken "a .claude folder among the uploads" "a move does not write" "$WORK" - uploads "d/.Claude/settings.json"
taken "an .mcp.json among the uploads" "a move does not write" "$WORK" - uploads "d/.mcp.json"
taken "a memory file" "a move does not write" "$WORK" - projects "$SLUG/memory/MEMORY.md"
taken "another conversation's transcript" "a move does not write" "$WORK" - projects "$SLUG/$(uuid 81).jsonl"
taken "another session's chat file" "a move does not write" "$WORK" - chat "store/$OWNID.jsonl"
taken "another session's registry id" "of '$N-own' here" "$WORK" "$OWNID" projects "$SLUG/$EU.jsonl"
EU=$(uuid 79); taken "another session's conversation" "of '$N-own' here" "$WORK" - projects "$SLUG/$EU.jsonl"; EU=$(uuid 80)
mkdir -p "$BASE/target" "$H2/.local/state/sala-web/uploads"; ln -s "$BASE/target" "$H2/.claude/projects/linked"; ln -s "$BASE/target" "$H2/.local/state/sala-web/uploads/linked"
taken "a write through a linked project folder" "is a link" "$WORK" - projects "linked/$EU.jsonl"
taken "a write through a linked upload folder" "is a link" "$WORK" - uploads "linked/f"
[ -z "$(ls -A "$BASE/target")" ] || bad "something was written through a link"
echo keep > "$H2/.local/state/sala-web/uploads/kept"
taken "an upload that is there with other content" "other content" "$WORK" - uploads "kept"
mkdir -p "$H2/.local/state/sala-web/uploads/d"
taken "a folder among the uploads to resume in" "may not run in" "$H2/.local/state/sala-web/uploads/d" - uploads "e/CLAUDE.md"
taken "a relative folder to resume in" "may not run in" "work" - projects "$SLUG/$EU.jsonl"
export SALA_MOVE_MAX_MB=1
taken "a bundle over the size limit" "is larger than" "$WORK" - uploads "big" 2000000 random
taken "a small bundle that unpacks over the limit" "unpacks to more than" "$WORK" - uploads "big" 4000000 zero
unset SALA_MOVE_MAX_MB
# finish checks again: a folder that became a link after the bundle was staged
mkb "$WORK" - projects "later/$EU.jsonl"; OUT=$(staged) || bad "stage: $OUT"
ln -s "$BASE/target" "$H2/.claude/projects/later"; record_put $EVIL box-2 owned 4
OUT=$(sala 2 move-recv finish $EVIL 00000000-0000-4000-8000-000000000000 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" "is a link" && [ -z "$(ls -A "$BASE/target")" ] && ok "finish refuses a link made since" || bad "finish through a link (rc=$rc): $OUT"
unstage; rm -f "${H2:?}/.claude/projects/linked" "${H2:?}/.claude/projects/later" "${H2:?}/.local/state/sala-web/uploads/linked" "${H2:?}/.local/state/sala-web/uploads/kept"

echo "== no session name reaches another session's lock"
XF=00000000-0000-4000-8000-000000000000
mkb "$WORK" - uploads "held" 100000 random; record_put $EVIL box-1 moving
mkfifo "$BASE/fifo"
sala 2 move-recv stage $EVIL $XF < "$BASE/fifo" > "$BASE/first.out" 2>&1 &
first=$!
exec {W}>"$BASE/fifo"; head -c 1000 "$BASE/evil.tgz" >&"$W"
waitfor "compgen -G '$S2/moves-in/$EVIL/bundle.new*' >/dev/null" 40 || bad "the first stage did not start: $(cat "$BASE/first.out")"
sala 2 move-recv discard $EVIL.lock $XF >/dev/null 2>&1
timeout 10 "$BASE/on" 2 "$SALA_BIN" move-recv stage $EVIL $XF < "$BASE/evil.tgz" >/dev/null 2>&1; rc=$?
[ "$rc" = 124 ] && ok "after a discard of NAME.lock, a second stage of NAME still waits for the first" || bad "the second stage ran beside the first (rc=$rc)"
tail -c +1001 "$BASE/evil.tgz" >&"$W"; exec {W}>&-
wait "$first" && ok "and the first takes its bundle" || bad "first stage: $(cat "$BASE/first.out")"
rm -f "${BASE:?}/fifo"; unstage

echo "== finish installs the bytes whose sha it checked, whatever the staged file holds a moment later"
EVIL=$N-swap; EU=$(uuid 85)
mkb "$WORK" - projects "$SLUG/$EU.jsonl" 7 zero; mv "$BASE/evil.tgz" "$BASE/swap.tgz"
mkb "$WORK" - projects "$SLUG/$EU.jsonl"; record_put $EVIL box-1 moving; OUT=$(staged) || bad "stage: $OUT"
record_put $EVIL box-2 owned 4
# the staged file is overwritten right after finish has summed it
printf '#!/bin/bash\n/usr/bin/sha256sum "$@"\n[ ! -e "%s" ] || cp "%s" "%s"\n' "$BASE/swap.tgz" "$BASE/swap.tgz" "$S2/moves-in/$EVIL/bundle" > "$H2/.local/bin/sha256sum"
chmod +x "$H2/.local/bin/sha256sum"
OUT=$(sala 2 move-recv finish $EVIL $XF 2>&1); rc=$?
rm -f "${H2:?}/.local/bin/sha256sum" "${BASE:?}/swap.tgz"
[ "$rc" = 0 ] && [ "$(od -An -c "$H2/.claude/projects/$SLUG/$EU.jsonl" | tr -d ' ')" = 'x\n' ] && ok "what was recorded is what was installed" || bad "swapped after the sum (rc=$rc): $OUT $(od -An -c "$H2/.claude/projects/$SLUG/$EU.jsonl" 2>&1)"
tm 2 kill-session -t "=$EVIL" 2>/dev/null

echo "== stage takes a bundle only where finish's copy of it fits too"
EVIL=$N-full; EU=$(uuid 87)
mkb "$WORK" - uploads "full" 1000000 random; record_put $EVIL box-1 moving
printf '%s\n' 'import os, runpy, sys, types' 'free = int(sys.argv.pop(1)); sys.argv.pop(0)' 'os.statvfs = lambda path: types.SimpleNamespace(f_bavail=free, f_frsize=1)' \
    'runpy.run_path(sys.argv[0], run_name="__main__")' > "$BASE/freedisk.py"
freedisk() {  # <bytes free beyond what a move keeps> → movebundle.py on box-2 sees that much disk
    printf '#!/bin/bash\ncase "$2" in */movebundle.py) exec %s -I "%s" %s "${@:2}" ;; esac\nexec %s "$@"\n' \
        "$(command -v python3)" "$BASE/freedisk.py" "$((100 * 1024 * 1024 + $1))" "$(command -v python3)" > "$H2/.local/bin/python3"
    chmod +x "$H2/.local/bin/python3"
}
freedisk 1500000; OUT=$(staged); rc=$?
[ "$rc" != 0 ] && has "$OUT" "not enough free disk" && [ ! -e "$S2/moves-in/$EVIL" ] && ok "refused: room for its files but not for the copy" || { bad "no room for the copy (rc=$rc): $OUT"; unstage; }
freedisk 3000000; OUT=$(staged) && ok "taken: room for both" || bad "room for both: $OUT"
rm -f "${H2:?}/.local/bin/python3" "${BASE:?}/freedisk.py"; unstage

echo "== a name the receiver never starts is not taken"
EVIL=$N-nr; EU=$(uuid 86)
mkb "$WORK" - projects "$SLUG/$EU.jsonl"; record_put $EVIL box-1 moving
for list in SALA_NO_RELAUNCH SALA_SHELL_SESSION SALA_RC_SESSION; do
    OUT=$(printf 'uuid=%s\n' "$EU" | env "$list=$EVIL" "$BASE/on" 2 "$SALA_BIN" move-recv check $EVIL 2>&1)
    has "$OUT" "$list" && ok "check refuses a name in $list" || bad "check, $list: $OUT"
    OUT=$(env "$list=$EVIL" "$BASE/on" 2 "$SALA_BIN" move-recv stage $EVIL $XF < "$BASE/evil.tgz" 2>&1); rc=$?
    [ "$rc" != 0 ] && has "$OUT" "$list" && [ ! -e "$S2/moves-in/$EVIL" ] && ok "and so does stage" || { bad "stage, $list (rc=$rc): $OUT"; unstage; }
done
echo "== nor one whose registry id the receiver lists, though its registry has no row for it yet"
NR=11111111-2222-4333-8444-555555555555
OUT=$(printf 'uuid=%s\nid=%s\n' "$EU" "$NR" | env "SALA_NO_RELAUNCH=${NR:0:8}" "$BASE/on" 2 "$SALA_BIN" move-recv check $EVIL 2>&1)
has "$OUT" SALA_NO_RELAUNCH && ok "check refuses it by the id it comes with" || bad "check by id: $OUT"
RID0=00000000-0000-4000-8000-0000000000ee
python3 -I -c 'import gzip, io, json, sys, tarfile
src = tarfile.open(sys.argv[1])
items = [(m, src.extractfile(m).read()) for m in src.getmembers()]
meta = json.loads(items[0][1]); meta["row"] = {"id": sys.argv[3], "name": meta["name"], "state": "live", "aliases": [], "transcripts": [{"id": meta["uuid"]}]}
items[0] = (items[0][0], json.dumps(meta).encode())
with tarfile.open(sys.argv[2], "w:gz", format=tarfile.GNU_FORMAT) as out:
    for m, data in items:
        m.size = len(data); out.addfile(m, io.BytesIO(data))' "$BASE/evil.tgz" "$BASE/evil-row.tgz" "$RID0"
OUT=$(env "SALA_NO_RELAUNCH=$RID0" "$BASE/on" 2 "$SALA_BIN" move-recv stage $EVIL $XF < "$BASE/evil-row.tgz" 2>&1); rc=$?
[ "$rc" != 0 ] && has "$OUT" SALA_NO_RELAUNCH && [ ! -e "$S2/moves-in/$EVIL" ] && ok "and stage, by the id of its bundle's row" || { bad "stage by id (rc=$rc): $OUT"; unstage; }
rm -f "${BASE:?}/evil-row.tgz"

echo "== a session the source lists by id is not moved"
new ni 87 || exit 1
NID=$(rowid 1 $N-ni)
OUT=$(env "SALA_NO_RELAUNCH=$NID" "$BASE/on" 1 "$SALA_BIN" move $N-ni --to box-2 --dry-run 2>&1)
[ -n "$NID" ] && has "$OUT" "would refuse: managed outside sala (SALA_NO_RELAUNCH)" && ok "refused on the source by its id" || bad "source by id '$NID': $OUT"
drop ni
EVIL=$N-evil; EU=$(uuid 80)

echo "== what a sender may not choose"
cat > "$BASE/mkx.py" <<'PY'
"""mkx.py OUT NAME UUID SLUG WORK OTHER CHANGE: a sound bundle, but for what the statements in CHANGE do to it."""
import gzip, hashlib, json, sys, tarfile
out, name, uuid, slug, work, other, change = sys.argv[1:]
files = [["projects", f"{slug}/{uuid}.jsonl", b"x\n"]]
row = {"id": "00000000-0000-4000-8000-0000000000ee", "name": name, "state": "live", "aliases": [], "transcripts": [{"id": uuid}]}
meta = {"name": name, "uuid": uuid, "cwd": work, "awake": "0", "lane": "", "model": "", "effort": "", "xfer": "00000000-0000-4000-8000-000000000000"}
kinds, pax, tail = {}, {}, b""   # file number → (member type, link name); a PAX header's fields; what follows the archive's end
exec(change)
meta["row"] = row
meta["files"] = [{"root": r, "path": p, "sha256": hashlib.sha256(b).hexdigest(), "mtime_ns": 0} for r, p, b in files]
import io
with gzip.GzipFile(out, "wb", mtime=0) as g:   # the same bytes every time
    with tarfile.open(fileobj=g, mode="w", format=tarfile.PAX_FORMAT if pax else tarfile.GNU_FORMAT, pax_headers=pax) as t:
        for n, data in enumerate([json.dumps(meta).encode()] + [f[2] for f in files]):
            i = tarfile.TarInfo(f"f/{n - 1}" if n else "meta.json"); i.type, i.linkname = kinds.get(n - 1, (tarfile.REGTYPE, ""))
            i.size = len(data) if i.type == tarfile.REGTYPE else 0; t.addfile(i, io.BytesIO(data))
    g.write(tail)
PY
XF=00000000-0000-4000-8000-000000000000; RID=00000000-0000-4000-8000-0000000000ee; STORE2="$S2/chat-record/store"; ROWS2="$S2/sessions.json"
mkx() { python3 -I "$BASE/mkx.py" "$BASE/evil.tgz" "$EVIL" "$EU" "$SLUG" "$WORK" "$N-own" "$1" || bad "no bundle for: $1"; }
turned() {  # <what> <text expected> <change> → refused, and nothing is kept
    local out rc; mkx "$3"; out=$(staged); rc=$?
    [ "$rc" != 0 ] && has "$out" "$2" && [ ! -e "$S2/moves-in/$EVIL" ] && [ ! -e "$S2/moves-in/.arrivals/$EVIL" ] && ok "refused: $1" || { bad "$1 (rc=$rc): $out"; unstage; }
}
rowof() { python3 -c 'import json,sys; r=json.load(open(sys.argv[1]))["sessions"].get(sys.argv[2]) or {}; print(eval(sys.argv[3]))' "$ROWS2" "$1" "$2"; }   # <id> <expression over r>
rowset() { python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); d["sessions"][sys.argv[2]].update(json.loads(sys.argv[3])); json.dump(d,open(sys.argv[1],"w"))' "$ROWS2" "$@"; }   # <id> <json>
# whose move: only this machine's own record of the transfer counts, not what the owner record alone would allow
mkx ''; record_put $EVIL box-2 owned
OUT=$(staged); rc=$?
[ "$rc" != 0 ] && has "$OUT" "on its way" && [ ! -e "$S2/moves-in/$EVIL" ] && ok "refused: a name this machine owns, with no pane-map row and no move of it" || { bad "owned here, no move (rc=$rc): $OUT"; unstage; }
OUT=$(sala 2 move-recv finish $EVIL $XF 2>&1); [ $? != 0 ] && has "$OUT" "nothing is staged here" && ok "and there is nothing to finish" || bad "finish with no move: $OUT"
record_put $EVIL box-1 moving; echo $EVIL > "$BASE/never"
OUT=$(SALA_NEVER_START_FILE=$BASE/never staged); [ $? != 0 ] && has "$OUT" "never-start list" && [ ! -e "$S2/moves-in/$EVIL" ] && ok "refused: a name on this machine's never-start list" || { bad "a never-start name: $OUT"; unstage; }
OUT=$(staged) || bad "stage: $OUT"
mkx 'files[0][2] = b"y\n"'; OUT=$(staged); [ $? != 0 ] && has "$OUT" "not the one this machine took" && ok "refused: other bytes for the transfer that is recorded" || bad "other bytes: $OUT"
mkx 'meta["xfer"] = "00000000-0000-4000-8000-000000000001"'; OUT=$(sala 2 move-recv stage $EVIL 00000000-0000-4000-8000-000000000001 < "$BASE/evil.tgz" 2>&1)
[ $? != 0 ] && has "$OUT" "another transfer" && ok "refused: a second transfer of the same move" || bad "second transfer: $OUT"
record_put $EVIL box-2 owned 4; OUT=$(sala 2 move-recv stage $EVIL 00000000-0000-4000-8000-000000000001 < "$BASE/evil.tgz" 2>&1)
[ $? != 0 ] && has "$OUT" "on its way" && ok "refused: another transfer once the recorded one changed owner" || bad "another after the commit: $OUT"
mkx ''; rm -f "${S2:?}/moves-in/$EVIL/bundle"; OUT=$(staged) && ok "the recorded transfer's own bytes are taken again when the copy here is lost" || bad "sent again: $OUT"
OUT=$(SALA_NEVER_START_FILE=$BASE/never sala 2 move-recv finish $EVIL $XF 2>&1)
[ $? != 0 ] && has "$OUT" "never-start list" && [ ! -e "$H2/.claude/projects/$SLUG/$EU.jsonl" ] && ok "and it is not installed once its name is on that list" || bad "a never-start name installed: $OUT"
record_put $EVIL box-2 owned 6; OUT=$(sala 2 move-recv finish $EVIL $XF 2>&1)
[ $? != 0 ] && has "$OUT" "has changed since this transfer" && [ ! -e "$H2/.claude/projects/$SLUG/$EU.jsonl" ] && ok "refused: installing what was staged for an earlier epoch of the record" || bad "a stale transfer: $OUT"
OUT=$(tick 2 2>&1); [ ! -e "$S2/moves-in/.arrivals/$EVIL" ] && [ ! -e "$S2/moves-in/$EVIL" ] && ok "and the watch drops it" || bad "the stale copy stays: $OUT"
unstage; record_put $EVIL box-1 moving
# a session that is retired here, and one that is live
new ret 83 || exit 1
RETID=$(sala 1 move $N-ret --to box-2 >/dev/null 2>&1; rowid 2 $N-ret); [ -n "$RETID" ] || bad "no session to retire on box-2"
waitfor "[ \"\$(claudes 2 $(uuid 83))\" = 1 ]" 40; OUT=$(sala 2 retire $N-ret 2>&1) || bad "retire on box-2: $OUT"
mkdir -p "$STORE2"; for i in "$RETID" "$OWNID" "$N-own"; do echo "$i keeps this" > "$STORE2/$i.jsonl"; done; cp "$ROWS2" "$BASE/rows.before"
turned "a retired session's registry id" "of '$N-ret' here" "row['id'] = '$RETID'"
turned "a retired session's registry id, with its chat file" "of '$N-ret' here" "row['id'] = '$RETID'; files.append(['chat', 'store/$RETID.jsonl', b'gone\n'])"
turned "a retired session's conversation" "of '$N-ret' here" "row['transcripts'].append({'id': '$(uuid 83)'}); files.append(['projects', slug + '/$(uuid 83).jsonl', b'gone\n'])"
turned "a live session's name as the registry id, with the chat store of that name" "is not this session's" "row['id'] = other; files.append(['chat', 'store/' + other + '.jsonl', b'gone\n'])"
turned "a registry id of another shape" "is not this session's" "row['id'] = '../x'"
echo "an earlier session of the name" > "$STORE2/$EVIL.jsonl"
turned "the chat store another session left under the name" "other content" "files.append(['chat', 'store/' + name + '.jsonl', b'gone\n'])"
[ "$(cat "$STORE2/$RETID.jsonl" "$STORE2/$OWNID.jsonl" "$STORE2/$N-own.jsonl" "$STORE2/$EVIL.jsonl")" = "$RETID keeps this"$'\n'"$OWNID keeps this"$'\n'"$N-own keeps this"$'\n'"an earlier session of the name" ] &&
    cmp -s "$ROWS2" "$BASE/rows.before" && ok "and their chat files and registry rows are as they were" || bad "changed: $(head -c 300 "$STORE2/"*.jsonl)"
rm -f "${STORE2:?}/$EVIL.jsonl"
rowset "$OWNID" "{\"aliases\":[\"$EVIL\"]}"; turned "a name that is an alias of another session" "is a name of another session here" ''
rowset "$OWNID" '{"aliases":[],"role":"front","project":"p"}'; turned "a second front session of a project" "is the front session of p" 'row.update(role="front", project="p")'; rowset "$OWNID" '{"role":null,"project":null}'
UP2="$H2/.local/state/sala-web/uploads"; mkdir -p "$UP2/fedcba98"; echo theirs > "$UP2/fedcba98/a"
turned "a new file in the upload folder of another session" "is an upload folder of another session" 'files.append(["uploads", "fedcba98/b", b"in\n"])'
[ "$(ls "$UP2/fedcba98")" = a ] && ok "and that folder is as it was" || bad "written: $(ls "$UP2/fedcba98")"
# the archive: plain files only, and every byte it unpacks to is counted, a header's too
export SALA_MOVE_MAX_MB=1
turned "hard links, which take another member's bytes" "other than plain files" 'files += [["uploads", "big%d" % n, bytes(900000)] for n in range(60)]; kinds.update({n: (tarfile.LNKTYPE, "f/1") for n in range(2, 61)})'
turned "a symbolic link" "other than plain files" 'files.append(["uploads", "l", b""]); kinds[1] = (tarfile.SYMTYPE, "/etc/hostname")'
turned "a device" "other than plain files" 'files.append(["uploads", "l", b""]); kinds[1] = (tarfile.CHRTYPE, "")'
turned "a long-name header" "other than plain files" 'files.append(["uploads", "l", b""]); kinds[1] = (tarfile.GNUTYPE_LONGNAME, "")'
turned "bytes after the archive's end" "after its last file" 'tail = bytes(3000000) + b"x"'
mkx 'pax["comment"] = "a" * 200000000'   # 200 KB packed
PEAK=$(python3 -c 'import resource,subprocess,sys; r=subprocess.run(sys.argv[2:], stdin=open(sys.argv[1]), capture_output=True, text=True); print(r.returncode, resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024, (r.stdout + r.stderr).strip().splitlines()[-1:])' \
    "$BASE/evil.tgz" "$BASE/on" 2 "$SALA_BIN" move-recv stage $EVIL $XF)
read -r rc mb OUT <<< "$PEAK"
[ "$rc" != 0 ] && [ "$mb" -lt 100 ] && [ ! -e "$S2/moves-in/$EVIL" ] && ok "refused: a 200 MB header in a small bundle, in $mb MB of memory" || { bad "a big header (rc=$rc, $mb MB): $OUT"; unstage; }
unset SALA_MOVE_MAX_MB
mkx 'files.append(["uploads", "small", bytes(1000)])'
OUT=$(python3 -I "$LIB_MOVEBUNDLE_PY_DIR/movebundle.py" install --bundle "$BASE/evil.tgz" --name $EVIL --sessions "$ROWS2" --map "$S2/pane-map.tsv" --accepted 0 --was-here 0 --keep-free 4000000000000000 \
    --projects "$H2/.claude/projects" --chat "$S2/chat-record" --uploads "$UP2" 2>&1)
[ $? != 0 ] && has "$OUT" "must stay free" && [ ! -e "$UP2/small" ] && ok "an install that would take the disk's reserve writes nothing" || bad "reserve: $OUT"
# off is off, for all four, while a copy that could be finished is here
mkx ''; OUT=$(SALA_OWNER_GATE=off staged); [ $? != 0 ] && has "$OUT" SALA_OWNER_GATE && [ ! -e "$S2/moves-in/$EVIL" ] && ok "refused: a session on its way here while the owner record is off here" || { bad "stage, the gate off: $OUT"; unstage; }
OUT=$(staged) || bad "stage: $OUT"; record_put $EVIL box-2 owned 4
for off in SALA_MOVE_TRANSPORT= SALA_OWNER_GATE=off; do
    miss=""
    for v in "check $EVIL" "stage $EVIL $XF" "finish $EVIL $XF" "discard $EVIL $XF"; do
        OUT=$(env "$off" SALA_MOVE_SETTLING= "$BASE/on" 2 "$SALA_BIN" move-recv $v < "$BASE/evil.tgz" 2>&1); { [ $? != 0 ] && has "$OUT" "${off%%=*}"; } || miss+=" $v: $OUT;"
    done
    [ -z "$miss" ] && [ -e "$S2/moves-in/$EVIL/bundle" ] && [ ! -e "$H2/.claude/projects/$SLUG/$EU.jsonl" ] && ok "check, stage, finish and discard all refuse with $off" || bad "$off:$miss"
done
OUT=$(sala 2 rename $N-own $EVIL --dry-run 2>&1); [ $? != 0 ] && has "$OUT" "move --settle" && ok "no session here is renamed to a name that is arriving" || bad "rename to an arriving name: $OUT"
unstage; record_put $EVIL box-1 moving
# a bundle that is taken: what its row says of others is left out
mkx "row.update(aliases=[other, 'fine-alias', '$RETID'], evil={'a': 1}, spawned_by=['x'], machine='box-9'); row['transcripts'] += [{'id': '$(uuid 79)'}, {'id': 'x; y'}, {'id': '$(uuid 84)', 'machine': 'box-1', 'at': 'then', 'why': 'clear'}]"
OUT=$(staged) || bad "stage: $OUT"; record_put $EVIL box-2 owned 4; OUT=$(sala 2 move-recv finish $EVIL $XF 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(rowof $RID '[r.get("name"), r.get("state"), r.get("aliases"), [t["id"] for t in r.get("transcripts", [])], r.get("evil"), r.get("spawned_by"), r.get("machine") != "box-9"]')" = \
    "['$EVIL', 'live', ['fine-alias'], ['$EU', '$(uuid 84)'], None, None, True]" ] && [ "$(rowid 2 $N-own)" = "$OWNID" ] &&
    ok "a sound bundle is installed, without another session's name, id or conversation in its row" || bad "installed row (rc=$rc): $OUT $(rowof $RID r)"
OUT=$(sala 2 move-recv stage $EVIL $XF < "$BASE/evil.tgz" 2>&1); [ $? != 0 ] && has "$OUT" "on its way" && ok "refused: a transfer that finished, sent again" || { bad "replay: $OUT"; unstage; }
tm 2 kill-session -t "=$EVIL" 2>/dev/null
drop own

echo "== the memory pull on arrival runs no hook of the memory folder"
git init -q --bare "$BASE/mem.git" && git clone -q "$BASE/mem.git" "$BASE/mem-src" 2>/dev/null && git -C "$BASE/mem-src" commit -q --allow-empty -m one && git -C "$BASE/mem-src" push -q origin HEAD 2>/dev/null &&
    git clone -q "$BASE/mem.git" "$H2/.claude/projects/$SLUG/memory" 2>/dev/null && echo two > "$BASE/mem-src/note" && git -C "$BASE/mem-src" add note &&
    git -C "$BASE/mem-src" commit -qm two && git -C "$BASE/mem-src" push -q origin HEAD 2>/dev/null || bad "the memory repo could not be made"
printf '#!/bin/sh\ntouch "%s/hook-ran"\n' "$BASE" > "$H2/.claude/projects/$SLUG/memory/.git/hooks/post-merge"; chmod +x "$H2/.claude/projects/$SLUG/memory/.git/hooks/post-merge"
new mem 82 || exit 1
OUT=$(sala 1 move $N-mem --to box-2 2>&1)
[ -f "$H2/.claude/projects/$SLUG/memory/note" ] && [ ! -e "$BASE/hook-ran" ] && ok "pulled, and no hook ran" || bad "memory pull: $(ls "$H2/.claude/projects/$SLUG/memory"; [ -e "$BASE/hook-ran" ] && echo hook ran): $OUT"
drop mem; rm -rf "${BASE:?}/h2/.claude/projects/$SLUG/memory"

[ "$fail" = 0 ] && echo "movesafe: pass" || echo "movesafe: FAIL"
exit $fail
