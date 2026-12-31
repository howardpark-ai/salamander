#!/usr/bin/env bash
# `salamander move` (lib/move.sh): a session carried between two machines, against two fake hosts on this box (tests/fixtures/move-harness.sh, which also says
# what is killed), with the transport a script that runs `move-recv` in the other host's environment. What is checked here (the rest: tests/movesafe.sh):
#  - there and back: transcripts, subagent files, chat record, upload, lane, model and the registry id go along; only the owner has a resumable transcript;
#  - a sleeping session moves and stays asleep; a front agent moves;
#  - refusals that change nothing: gate off, no transport, uncommitted work, another machine's session, the name taken or the other machine not answering;
#  - a power loss (kill -9 of the run, then of every claude and of the tmux server) at every step, the source's, the destination's and both: at most one claude on the
#    conversation right after the stop, and once the watch (lib/watch.sh) ran on both, exactly one owner, its claude up, the other host with neither a claude nor a resumable
#    transcript, and no journal or staged copy left. No test there runs `move --settle` by hand;
#  - a move unfinished while the session is used, ended, renamed or moved on, and the destination settling alone.
# Usage: bash tests/move.sh (exit 0 = pass)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME XDG_CONFIG_HOME SALA_SET SALA_SET_SELF SALA_RECYCLE SALA_RETRY_WORKER SALA_LOCK_WHO SALA_LOCK_WAIT SALA_RELAUNCH_KIND \
      SALA_FLEET_HOSTS SALA_CGROUP_FILE SALA_OP_QUEUE SALA_OP_ID SALA_OP_FROM SALA_NO_RELAUNCH SALA_BOOT_ID SALA_CONFIG SALA_OWNER_GATE SALA_SESSION_ID SALA_STATE_DIR SALA_WEB_STATE_DIR
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
. "$ROOT/tests/fixtures/move-harness.sh"

echo "== refusals change nothing"
new r 1 || exit 1
refused() {  # <what> <text expected> <command…>
    local what=$1 want=$2 out rc; shift 2; out=$("$@" 2>&1); rc=$?
    [ "$rc" != 0 ] && has "$out" "$want" && [ "$(record $N-r)" = "box-1 owned" ] && [ "$(claudes 1 "$(uuid 1)")" = 1 ] && [ -z "$(left)" ] && ok "$what" || bad "$what (rc=$rc): $out"
}
refused "the gate off" "SALA_OWNER_GATE" env SALA_OWNER_GATE=off "$BASE/on" 1 "$SALA_BIN" move $N-r --to box-2
refused "no transport" "SALA_MOVE_TRANSPORT" env SALA_MOVE_TRANSPORT= "$BASE/on" 1 "$SALA_BIN" move $N-r --to box-2
echo two >> "$WORK/file"
refused "uncommitted work" "uncommitted" sala 1 move $N-r --to box-2
git -C "$WORK" checkout -q file
touch "$BASE/unreachable"
refused "the other machine does not answer" "box-2" sala 1 move $N-r --to box-2
rm -f "$BASE/unreachable"
tm 2 new-session -d -s "$N-r"
refused "the name is taken there" "already there" sala 1 move $N-r --to box-2
tm 2 kill-session -t "=$N-r"
refused "this machine" "this machine" sala 1 move $N-r --to box-1
refused "the machine reached calls itself another name" "calls itself box-2" sala 1 move $N-r --to alias-2 --dry-run
OB="$BASE/h1/.local/state/sala-web/outbox"; mkdir -p "$OB"
echo "{\"name\":\"$N-r\",\"messages\":[{\"state\":\"held\",\"text\":\"hi\"}]}" > "$OB/$(rowid 1 $N-r).json"
refused "a message held in the outbox" "held" sala 1 move $N-r --to box-2 --dry-run
rm -f "$OB/$(rowid 1 $N-r).json"
echo "{\"name\":\"$N-r\",\"messages\":[{\"state\":\"failed\",\"text\":\"hi\"}]}" > "$OB/$(rowid 1 $N-r).json"
refused "a failed message in the outbox" "failed" sala 1 move $N-r --to box-2 --dry-run
rm -f "$OB/$(rowid 1 $N-r).json"
tm 1 new-window -d -t "=$N-r:" "sleep 300"
refused "a command in a second window" "sleep" sala 1 move $N-r --to box-2 --dry-run
tm 1 kill-window -a -t "$(tm 1 list-windows -t "=$N-r" -F '#{window_id}' | head -1)"
tm 1 new-window -d -t "=$N-r:" -n bg; tm 1 send-keys -t "=$N-r:bg" 'sleep 300 &' Enter
waitfor "pgrep -P \"\$(tm 1 display -p -t '=$N-r:bg' '#{pane_pid}')\" >/dev/null" 40
refused "a background command in a shell" "sleep" sala 1 move $N-r --to box-2 --dry-run
tm 1 kill-window -t "=$N-r:bg"
P=$(on 1 bash -c 'for f in "$HOME/.claude/sessions/"*.json; do grep -q "\"$1\"" "$f" && { f=${f##*/}; echo "${f%.json}"; }; done' _ "$(uuid 1)")
REG="$BASE/h1/.claude/sessions/$P.json"; cp "$REG" "$BASE/reg.bak"; sed -i "s/$(uuid 1)/$(uuid 90)/" "$REG"
OUT=$(sala 1 move $N-r --to box-2 --dry-run 2>&1); rc=$?
cp "$BASE/reg.bak" "$REG"
[ "$rc" != 0 ] && has "$OUT" "another conversation" && ok "a claude on a newer conversation than its row" || bad "newer conversation (rc=$rc): $OUT"
OUT=$(sala 2 move $N-r --to box-1 2>&1); [ "$?" != 0 ] && [ "$(record $N-r)" = "box-1 owned" ] && ok "a machine without the session does not move it" || bad "from box-2: $OUT"
OUT=$(sala 1 move $N-r --to box-2 --dry-run 2>&1); [ "$?" = 0 ] && has "$OUT" "would move" && [ "$(record $N-r)" = "box-1 owned" ] && [ -z "$(left)" ] && ok "the dry run says it would and changes nothing" || bad "dry run: $OUT"
echo "echo '{\"name\":\"$N-r\",\"messages\":[{\"state\":\"held\"}]}' > '$OB/$(rowid 1 $N-r).json'" > "$BASE/at-stage"
OUT=$(sala 1 move $N-r --to box-2 2>&1); rc=$?
rm -f "$BASE/at-stage" "$OB/$(rowid 1 $N-r).json"
[ "$rc" != 0 ] && has "$OUT" "held" && waitfor "[ \"\$(claudes 1 $(uuid 1))\" = 1 ]" 40 && [ "$(record $N-r)" = "box-1 owned" ] && [ -z "$(left)" ] &&
    ok "a message held while it moves undoes the move" || bad "held mid-move (rc=$rc): $OUT $(state r 1)"
# a current conversation that stays on this machine (movebundle.py HIDDEN, given this made-up one by a stand-in python3 on box-1): refused before the
# journal, the owner record or the claude is touched, not later by `pack`, which would stop the claude and undo the move
printf '%s\n' 'import hashlib, importlib.util, sys' 'gone = sys.argv.pop(1); path = sys.argv[1]; del sys.argv[0]' \
    'spec = importlib.util.spec_from_file_location("movebundle", path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)' \
    'm.HIDDEN.add(hashlib.sha256(gone.encode()).hexdigest()); m.main()' > "$BASE/leftout.py"
printf '#!/bin/bash\ncase "$2" in */movebundle.py) exec %s -I "%s" "%s" "${@:2}" ;; esac\nexec %s "$@"\n' \
    "$(command -v python3)" "$BASE/leftout.py" "$(uuid 1)" "$(command -v python3)" > "$BASE/h1/.local/bin/python3"
chmod +x "$BASE/h1/.local/bin/python3"
P=$(on 1 bash -c 'for f in "$HOME/.claude/sessions/"*.json; do grep -q "\"$1\"" "$f" && { f=${f##*/}; echo "${f%.json}"; }; done' _ "$(uuid 1)")
there() { cat "$BASE/srv/owners.json"; find "$BASE"/h[12]/.claude/projects "$BASE"/h[12]/.local/state/salamander/moves* -type f ! -name '*.lock' -exec cksum {} + 2>/dev/null | sort; }
WAS=$(there)
OUT=$(sala 1 move $N-r --to box-2 2>&1); rc=$?
rm -f "${BASE:?}/h1/.local/bin/python3" "${BASE:?}/leftout.py"
[ "$rc" != 0 ] && has "$OUT" "resumed elsewhere" && [ "$(there)" = "$WAS" ] && [ -n "$P" ] && [ "$BASE/h1/.local/share/claude/versions/9.9.9" -ef "/proc/$P/exe" ] &&
    [ "$(claudes 1 "$(uuid 1)")" = 1 ] && [ -z "$(left)" ] && ok "a conversation that stays refuses the move before anything changes" || bad "left-out current (rc=$rc): $OUT $(state r 1)"
drop r

echo "== there and back"
new a 2 || exit 1
U=$(uuid 2)
sala 1 lane subscription-1 $N-a >/dev/null 2>&1; sala 1 model opus $N-a >/dev/null 2>&1
ID=$(rowid 1 $N-a)
CHAT1="$BASE/h1/.local/state/salamander/chat-record/store"; mkdir -p "$BASE/h1/.local/state/sala-web/uploads"
said() { echo "$1" | on 1 env SALA_STATE_DIR="$BASE/h1/.local/state/salamander" SALA_REG_DIR="$BASE/h1/.claude/sessions" python3 -I -S "$LIB_CHATSTORE_PY" "$2"; }
FOLDER=0123456789abcdef0123456789abcdef; mkdir -p "$BASE/h1/.local/state/sala-web/uploads/$FOLDER"
echo report > "$BASE/h1/.local/state/sala-web/uploads/$FOLDER/report.pdf"
said "{\"session_id\":\"$U\",\"prompt\":\"hello $BASE/h1/.local/state/sala-web/uploads/$FOLDER/report.pdf\"}" prompt
said "{\"session_id\":\"$U\",\"last_assistant_message\":\"a reply\"}" stop
grep -q 'a reply' "$CHAT1/$ID.jsonl" || bad "the chat store was not written: $(ls "$CHAT1")"
echo picture > "$BASE/h1/.local/state/sala-web/uploads/shot-1.png"; echo '{"file":"shot-1.png"}' >> "$(tfile 1 "$U")"
OUT=$(sala 1 move $N-a --to box-2 2>&1); rc=$?
[ "$rc" = 0 ] && settled a 2 2 && ok "moved: box-2 owns it and runs it, box-1 keeps nothing resumable" || bad "move (rc=$rc): $OUT $(state a 2)"
[ -f "$BASE/h2/.claude/projects/$SLUG/$U/subagents/agent-a.jsonl" ] && grep -q 'a reply' "$BASE/h2/.local/state/salamander/chat-record/store/$ID.jsonl" && [ -f "$BASE/h2/.local/state/sala-web/uploads/shot-1.png" ] &&
    [ -f "$BASE/h2/.local/state/sala-web/uploads/$FOLDER/report.pdf" ] &&
    [ -n "$ID" ] && [ "$(rowid 2 $N-a)" = "$ID" ] && grep -q "$N-a" "$BASE/h2/.local/state/salamander/models.tsv" && ok "subagent file, chat record, upload, model and the registry id went along" || bad "carried: id '$ID' there '$(rowid 2 $N-a)' $(ls -R "$BASE/h2/.local/state" | head -20)"
! tm 1 has-session -t "=$N-a" 2>/dev/null && ! grep -q "^$N-a$(printf '\t')" "$BASE/h1/.local/state/salamander/pane-map.tsv" && [ ! -e "$BASE/h1/.local/state/salamander/sleeping/$U" ] && ok "box-1 dropped its pane, row and asleep mark" || bad "left on box-1"
echo '{"more":"on box-2"}' >> "$(tfile 2 "$U")"
waitfor "[ \"\$(claudes 2 $U)\" = 1 ]" 40
OUT=$(sala 2 move $N-a --to box-1 2>&1); rc=$?
[ "$rc" = 0 ] && settled a 2 1 && grep -q 'on box-2' "$(tfile 1 "$U")" && [ "$(rowid 1 $N-a)" = "$ID" ] && ok "moved back, with what was written there" || bad "back (rc=$rc): $OUT $(state a 2)"
drop a

echo "== a sleeping session moves asleep; a front agent moves"
new s 3 || exit 1
OUT=$(on 1 env SLEEP_SETTLE_SECONDS=0 "$SALA_BIN" sleep $N-s 2>&1) || bad "sleep: $OUT"
OUT=$(sala 1 move $N-s --to box-2 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(record $N-s)" = "box-2 owned" ] && [ "$(claudes 2 "$(uuid 3)")" = 0 ] && [ -f "$BASE/h2/.local/state/salamander/sleeping/$(uuid 3)" ] && ok "asleep on box-2" || bad "asleep (rc=$rc): $OUT"
OUT=$(sala 2 wake $N-s 2>&1); settled s 3 2 && ok "and it wakes there" || bad "wake: $OUT $(state s 3)"
drop s
new f 4 || exit 1
OUT=$(SALA_CHAT_SESSION=$N-f sala 1 move $N-f --to box-2 2>&1); rc=$?
[ "$rc" = 0 ] && settled f 4 2 && ok "a front agent moved" || bad "front (rc=$rc): $OUT $(state f 4)"
drop f

n=10
stop_at() {  # <source|dest> <point> <the host that owns it once settled> [both]: the power goes on that side (or on both), and nobody runs --settle
    local side=$1 point=$2 want=$3 lost=1 s u out rc both h
    n=$((n + 1)); s="x$n"; u=$(uuid "$n")
    new "$s" "$n" || return
    if [ "$side" = source ]; then out=$(SALA_MOVE_STOP_AT=$point sala 1 move "$N-$s" --to box-2 2>&1); rc=$?
    else lost=2; out=$(DEST_STOP=$point sala 1 move "$N-$s" --to box-2 2>&1); rc=$?; fi
    both=$(( $(claudes 1 "$u") + $(claudes 2 "$u") ))
    { [ "$rc" != 0 ] && [ "$both" -le 1 ]; } || { bad "$side stop at $point: rc=$rc claudes=$both: $out"; drop "$s"; return; }
    if [ "${4:-}" = both ]; then
        lost="1 2"; power_loss 1 2
        for h in 1 2; do out+=$'\n'$(timeout 300 "$BASE/on" "$h" "$SALA_BIN" watch 2>&1); done   # the whole watch, as its timer runs it
    else
        power_loss "$lost"
        [ "$point" != dest-after-done ] || out+=$'\n'$(sala 2 revive 2>&1)   # the move is over there: it comes back as every session does after a boot
        if [ $((n % 2)) = 0 ]; then out+=$'\n'$(tick 1 2 2>&1); else out+=$'\n'$(tick 2 1 2>&1); fi   # either side may be back first
    fi
    settled "$s" "$n" "$want" && grep -q "\"session\":\"$N-$s\"" "$(tfile "$want" "$u")" && ok "$side stop at $point, power lost on box-${lost/ / and box-}: box-$want owns it, and it alone, with nobody settling it" ||
        bad "$side stop at $point: $(state "$s" "$n"): $out"
    drop "$s"
}
echo "== a power loss at every step of the source"
for p in after-journal after-moving after-stop after-pack after-stage after-aside; do stop_at source "$p" 1; done
for p in after-commit after-finish; do stop_at source "$p" 2; done
echo "== a power loss at every step of the destination (after the commit: only it may start the session)"
for p in dest-before-install dest-mid-install dest-after-row dest-after-install dest-after-resume dest-after-done; do stop_at dest "$p" 2; done
echo "== a power loss on both"
stop_at source after-aside 1 both; stop_at source after-commit 2 both; stop_at dest dest-mid-install 2 both; stop_at dest dest-after-resume 2 both

echo "== a session used on the destination before the move was settled keeps what it wrote there"
used() {  # <suffix> <n> <stop point> <awake|asleep> <how it is started there, or ->
    local s=$1 n=$2 point=$3 how=$5 name="$N-$1" u out; u=$(uuid "$2")
    new "$s" "$n" || return
    [ "$4" = awake ] || on 1 env SLEEP_SETTLE_SECONDS=0 "$SALA_BIN" sleep "$name" >/dev/null 2>&1 || bad "sleep $name"
    out=$(DEST_STOP=$point sala 1 move "$name" --to box-2 2>&1) && { bad "$name: the stop at $point did not happen: $out"; drop "$s"; return; }
    if [ "$how" != - ]; then
        tm 2 has-session -t "=$name" 2>/dev/null || tm 2 new-session -d -s "$name" -c "$WORK" -e FAKE_NAME="$name"
        out+=$'\n'$(sala 2 $how "$name" 2>&1)
    fi
    waitfor "[ \"\$(claudes 2 $u)\" = 1 ]" 40 || bad "$name did not start on box-2: $out"
    echo '{"used":"on box-2"}' >> "$(tfile 2 "$u")"
    out+=$'\n'$(sala 1 move --settle "$name" 2>&1); out+=$'\n'$(sala 2 move --settle "$name" 2>&1)
    grep -q '"used"' "$(tfile 2 "$u")" && settled "$s" "$n" 2 && [ ! -e "$BASE/h2/.local/state/salamander/sleeping/$u" ] &&
        ok "$4, stop at $point, then used there: the line stays, box-2 still runs it" || bad "$4 stop at $point, used: $(state "$s" "$n") line=$(grep -c '"used"' "$(tfile 2 "$u")"): $out"
    drop "$s"
}
used u1 40 dest-after-install awake "revive --only"
used u2 41 dest-after-resume awake -
used u3 42 dest-after-resume asleep wake

echo "== nothing else ends or renames a session while its move is unfinished"
new h 43 || exit 1
SALA_MOVE_STOP_AT=after-moving sala 1 move $N-h --to box-2 >/dev/null 2>&1
for v in "retire $N-h" "rename $N-h $N-h2"; do
    OUT=$(sala 1 $v --dry-run 2>&1); has "$OUT" "move --settle" && ok "${v%% *} is refused" || bad "$v during a move: $OUT"
done
sala 1 move --settle $N-h >/dev/null 2>&1
SALA_MOVE_STOP_AT=after-stop sala 1 move $N-h --to box-2 >/dev/null 2>&1
OUT=$(sala 1 close-shell $N-h 2>&1); [ "$?" != 0 ] && has "$OUT" "move --settle" && tm 1 has-session -t "=$N-h" && ok "close-shell is refused" || bad "close-shell during a move: $OUT"
tm 1 kill-session -t "=$N-h" 2>/dev/null
OUT=$(sala 1 forget-row $N-h 2>&1); [ "$?" != 0 ] && has "$OUT" "move --settle" && ok "forget-row is refused" || bad "forget-row during a move: $OUT"
sala 1 move --settle $N-h >/dev/null 2>&1   # undone: the checks below see no journal of it
drop h

echo "== the bundles are the owner's alone"
new m 46 || exit 1
( umask 022; SALA_MOVE_STOP_AT=after-stage sala 1 move $N-m --to box-2 >/dev/null 2>&1 )
M=""; for d in "$BASE/h1/.local/state/salamander/moves/$N-m" "$BASE/h2/.local/state/salamander/moves-in/$N-m"; do M+="$(stat -c %a "$d") $(stat -c %a "$d/bundle") "; done
[ "$M" = "700 600 700 600 " ] && ok "0600 in 0700 folders, on both machines" || bad "modes: $M"
sala 1 move --settle $N-m >/dev/null 2>&1; drop m

echo "== retired on the destination before the source settled: the source still settles"
new q 47 || exit 1
SALA_MOVE_STOP_AT=after-finish sala 1 move $N-q --to box-2 >/dev/null 2>&1
waitfor "[ \"\$(claudes 2 $(uuid 47))\" = 1 ]" 40
OUT=$(sala 2 retire $N-q 2>&1) || bad "retire on box-2: $OUT"
OUT=$(sala 1 move --settle $N-q 2>&1); rc=$?
[ "$rc" = 0 ] && [ -z "$(left)" ] && ! tm 1 has-session -t "=$N-q" 2>/dev/null && ! tm 2 has-session -t "=$N-q" 2>/dev/null &&
    ok "box-1 drops what it kept" || bad "settle after a retire there (rc=$rc): $OUT $(state q 47)"
drop q

echo "== renamed or moved on by the destination before the source settled: the source still settles, on proof the destination finished"
record_set() {  # <name> <machine>: the record names that machine, as a move on from the destination leaves it
    python3 -c 'import json,sys; p=sys.argv[1]; d=json.load(open(p)); d[sys.argv[2]].update(machine=sys.argv[3]); json.dump(d,open(p,"w"))' "$BASE/srv/owners.json" "$1" "$2"
}
gone_from_1() {  # <name>: box-1 kept no journal, pane or row of it, and has its transcripts put by
    ! left | grep -q "/h1/.*/$1/" && ! tm 1 has-session -t "=$1" 2>/dev/null && ! grep -q "^$1$(printf '\t')" "$BASE/h1/.local/state/salamander/pane-map.tsv"
}
new t 60 || exit 1
on 1 env SLEEP_SETTLE_SECONDS=0 "$SALA_BIN" sleep $N-t >/dev/null 2>&1 || bad "sleep $N-t"
SALA_MOVE_STOP_AT=after-finish sala 1 move $N-t --to box-2 >/dev/null 2>&1
OUT=$(sala 2 rename $N-t $N-t2 2>&1) || bad "rename on box-2: $OUT"
OUT=$(sala 1 move --settle $N-t 2>&1); rc=$?
[ "$rc" = 0 ] && gone_from_1 $N-t && [ "$(record $N-t2)" = "box-2 owned" ] && [ -z "$(left)" ] && ok "renamed there: box-1 drops what it kept" || bad "settle after a rename there (rc=$rc): $OUT $(state t 60)"
drop t; drop t2
new t3 61 || exit 1
SALA_MOVE_STOP_AT=after-finish sala 1 move $N-t3 --to box-2 >/dev/null 2>&1
waitfor "[ \"\$(claudes 2 $(uuid 61))\" = 1 ]" 40
record_set $N-t3 box-3
echo "a later transfer" > "$BASE/later"; mkdir -p "$BASE/h2/.local/state/salamander/moves-in/$N-t3"; cp "$BASE/later" "$BASE/h2/.local/state/salamander/moves-in/$N-t3/bundle"
OUT=$(sala 1 move --settle $N-t3 2>&1); rc=$?
[ "$rc" = 0 ] && gone_from_1 $N-t3 && [ "$(claudes 1 "$(uuid 61)")" = 0 ] && ok "moved on to a third machine: box-1 drops what it kept" || bad "settle with the record at a third (rc=$rc): $OUT $(state t3 61)"
cmp -s "$BASE/later" "$BASE/h2/.local/state/salamander/moves-in/$N-t3/bundle" && ok "and a later transfer's staged copy is left" || bad "the later staged copy was removed"
rm -rf "${BASE:?}/h2/.local/state/salamander/moves-in/$N-t3"; drop t3
new t4 62 || exit 1
SALA_MOVE_STOP_AT=after-commit sala 1 move $N-t4 --to box-2 >/dev/null 2>&1
record_set $N-t4 box-3
OUT=$(sala 1 move --settle $N-t4 2>&1); rc=$?
[ "$rc" != 0 ] && [ -f "$BASE/h1/.local/state/salamander/moves/$N-t4/journal" ] && [ -n "$(find "$BASE/h1/.local/state/salamander/moves/$N-t4/aside" -name "$(uuid 62).jsonl")" ] &&
    [ ! -e "$(tfile 1 "$(uuid 62)")" ] && tm 1 has-session -t "=$N-t4" && [ -f "$BASE/h2/.local/state/salamander/moves-in/$N-t4/bundle" ] && [ "$(claudes 1 "$(uuid 62)")$(claudes 2 "$(uuid 62)")" = 00 ] &&
    ok "a third machine with no proof the destination finished: nothing is dropped or undone" || bad "unproven (rc=$rc): $OUT $(state t4 62)"
record_set $N-t4 box-2
OUT=$(sala 1 move --settle $N-t4 2>&1); settled t4 62 2 && ok "and it finishes once the record is the destination's again" || bad "after: $OUT $(state t4 62)"
drop t4

echo "== renamed on the destination and moved back asleep before the source settled: the settle leaves it asleep"
new t6 64 || exit 1
on 1 env SLEEP_SETTLE_SECONDS=0 "$SALA_BIN" sleep $N-t6 >/dev/null 2>&1 || bad "sleep $N-t6"
SALA_MOVE_STOP_AT=after-finish sala 1 move $N-t6 --to box-2 >/dev/null 2>&1
OUT=$(sala 2 rename $N-t6 $N-t7 2>&1) || bad "rename on box-2: $OUT"
OUT=$(sala 2 move $N-t7 --to box-1 2>&1) || bad "back from box-2: $OUT"
M="$BASE/h1/.local/state/salamander/sleeping/$(uuid 64)"; [ -f "$M" ] || bad "not asleep once back: $OUT"
OUT=$(sala 1 move --settle $N-t6 2>&1); rc=$?
[ "$rc" = 0 ] && gone_from_1 $N-t6 && [ -z "$(left)" ] && [ "$(record $N-t7)" = "box-1 owned" ] && [ -f "$M" ] && [ "$(claudes 1 "$(uuid 64)")" = 0 ] &&
    ok "the old name is dropped and the returned session stays asleep" || bad "settle after it came back (rc=$rc): $OUT $(state t6 64)"
drop t6; drop t7

echo "== renamed on the destination and moved back awake before the source settled: it runs here, and the settle leaves it running"
new t8 65 || exit 1
SALA_MOVE_STOP_AT=after-finish sala 1 move $N-t8 --to box-2 >/dev/null 2>&1
waitfor "[ \"\$(claudes 2 $(uuid 65))\" = 1 ]" 40
# renamed while asleep there (the fake claude takes no /rename), then woken
OUT=$(on 2 env SLEEP_SETTLE_SECONDS=0 "$SALA_BIN" sleep $N-t8 2>&1) || bad "sleep on box-2: $OUT"
OUT=$(sala 2 rename $N-t8 $N-t9 2>&1) || bad "rename on box-2: $OUT"
OUT=$(sala 2 wake $N-t9 2>&1) || bad "wake on box-2: $OUT"
waitfor "[ \"\$(claudes 2 $(uuid 65))\" = 1 ]" 40
OUT=$(sala 2 move $N-t9 --to box-1 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(claudes 1 "$(uuid 65)")" = 1 ] && ok "moved back awake, and it runs" || bad "back awake (rc=$rc): $OUT $(state t8 65)"
sala 2 move --settle $N-t9 >/dev/null 2>&1; sala 1 move --settle $N-t9 >/dev/null 2>&1
OUT=$(sala 1 move --settle $N-t8 2>&1); rc=$?
[ "$rc" = 0 ] && gone_from_1 $N-t8 && [ -z "$(left)" ] && [ "$(claudes 1 "$(uuid 65)")" = 1 ] && [ "$(record $N-t9)" = "box-1 owned" ] &&
    ok "the old name is dropped while the returned session runs" || bad "settle while it runs (rc=$rc): $OUT $(state t8 65)"
drop t8; drop t9

echo "== the destination settles alone when the source is gone after the commit"
new z 30 || exit 1
OUT=$(DEST_STOP=dest-mid-install sala 1 move $N-z --to box-2 2>&1)
OUT=$(sala 2 move --settle 2>&1); waitfor "[ \"\$(claudes 2 $(uuid 30))\" = 1 ]" 40
[ "$(claudes 2 "$(uuid 30)")" = 1 ] && [ "$(claudes 1 "$(uuid 30)")" = 0 ] && ok "box-2 finished it from its staged copy" || bad "dest settle: $OUT $(state z 30)"
drop z

[ "$fail" = 0 ] && echo "move: pass" || echo "move: FAIL"
exit $fail
