#!/usr/bin/env bash
# `salamander move NAME --from A --to B` (lib/move-drive.sh, `move-send` in lib/move.sh): a move driven by a third host that opens both connections, against
# two fake hosts on this box (tests/fixtures/move-harness.sh, which also says what is killed) and a third HOME that drives. Neither host can call the transport
# here, as two real machines cannot reach each other. What is checked:
#  - there and back, a dry run, refusals that change nothing;
#  - the sending side leaves a driven move alone while its lease runs, and opens no connection;
#  - the link to the source or to the destination cut before, during and after each call: once the watch ran on both, exactly one claude on the conversation,
#    and the same command run again leaves the session on the destination alone, nothing staged or journaled;
#  - the driving run killed, and the source killed at each of its steps.
# Usage: bash tests/movedrive.sh (exit 0 = pass)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME XDG_CONFIG_HOME SALA_SET SALA_SET_SELF SALA_RECYCLE SALA_RETRY_WORKER SALA_LOCK_WHO SALA_LOCK_WAIT SALA_RELAUNCH_KIND \
      SALA_FLEET_HOSTS SALA_CGROUP_FILE SALA_OP_QUEUE SALA_OP_ID SALA_OP_FROM SALA_NO_RELAUNCH SALA_BOOT_ID SALA_CONFIG SALA_OWNER_GATE SALA_SESSION_ID SALA_STATE_DIR SALA_WEB_STATE_DIR
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
. "$ROOT/tests/fixtures/move-harness.sh"

# The transport: only the driving host (box-3) gets through, and every call is logged. $BASE/cut names `<host> <verb> before|mid|after`: from that call on the
# host is unreachable until $BASE/down-<host> goes. `after` runs the call and loses its answer; `mid` lets a part of the bundle through.
cat > "$BASE/drive-transport" <<EOF
#!/bin/bash
m=\$1; shift
[ "\$FAKE_OWNER_ME" = box-3 ] || { echo "\$FAKE_OWNER_ME \$m \$1" >> "$BASE/host-calls"; echo "no route" >&2; exit 255; }
echo "\$m \$1" >> "$BASE/calls"
[ ! -e "$BASE/down-\$m" ] || { echo "no route" >&2; exit 255; }
case "\$1" in check|stage|finish|discard) side=move-recv ;; *) side=move-send ;; esac
run() { SALA_MOVE_STOP_AT="\${FAR_STOP:-}" "$BASE/on" "\${m#box-}" "$ROOT/bin/salamander" \$side "\$@"; }
read -r cm cv phase 2>/dev/null < "$BASE/cut"
[ "\$cm \$cv" = "\$m \$1" ] || { run "\$@"; exit; }
rm -f "${BASE:?}/cut"; : > "$BASE/down-\$m"
case "\$phase:\$1" in
    before:*) ;;
    mid:pack) run "\$@" | head -c 200 ;;
    mid:stage) head -c 200 | run "\$@" >/dev/null 2>&1 ;;
    after:pack) run "\$@" ;;   # the bytes came; the end of the call did not
    after:*) run "\$@" >/dev/null 2>&1 ;;
esac
echo "connection lost" >&2; exit 255
EOF
chmod +x "$BASE/drive-transport"
mkdir -p "$BASE/h3/.local/state/salamander"
export SALA_MOVE_TRANSPORT="$BASE/drive-transport" SALA_MOVE_LEASE=4
drive() { on 3 "$SALA_BIN" move "$@"; }
go() { drive "$N-$1" --from box-1 --to box-2; }
mend() { rm -f "${BASE:?}/cut" "${BASE:?}"/down-*; }
ticks() { local n; for n in 1 2; do rm -f "${BASE:?}/h$n/.local/state/salamander/movesettle.tries"; tick 1 2 >/dev/null; done; }
live() { echo $(($(claudes 1 "$(uuid "$1")") + $(claudes 2 "$(uuid "$1")"))); }
relay_left() { ls -d "$BASE/h3/.local/state/salamander/move-relay/"*/ 2>/dev/null; }
# what a user does after a cut: the watch has run, then the same command again (nothing to do when the move is complete and nothing is journaled)
watched() { ticks; sleep 5; ticks; waitfor "[ \"\$(live $1)\" = 1 ]" 40; }
again() { if [ "$(record "$N-$1")" != "box-2 owned" ] || [ -n "$(left)" ]; then go "$1" 2>&1; fi; }

echo "== there and back"
new a 1 || exit 1
OUT=$(drive $N-a --from box-1 --to box-2 --dry-run 2>&1); rc=$?
[ "$rc" = 0 ] && has "$OUT" "would move" && [ "$(record $N-a)" = "box-1 owned" ] && [ -z "$(left)" ] && ok "a dry run changes nothing" || bad "dry run (rc=$rc): $OUT"
OUT=$(go a 2>&1); rc=$?
[ "$rc" = 0 ] && settled a 1 2 && [ -z "$(relay_left)" ] && ok "moved to the second host; no bundle stays on the driver" || bad "there (rc=$rc): $OUT $(state a 1)"
OUT=$(drive $N-a --from box-2 --to box-1 2>&1); rc=$?
[ "$rc" = 0 ] && settled a 1 1 && ok "and back" || bad "back (rc=$rc): $OUT $(state a 1)"
drop a

echo "== refusals change nothing"
new r 2 || exit 1
refused() {  # <what> <text expected> <command…>
    local what=$1 want=$2 out rc; shift 2; out=$("$@" 2>&1); rc=$?
    [ "$rc" != 0 ] && has "$out" "$want" && [ "$(record $N-r)" = "box-1 owned" ] && [ "$(claudes 1 "$(uuid 2)")" = 1 ] && [ -z "$(left)" ] && ok "$what" || bad "$what (rc=$rc): $out $(state r 2)"
}
refused "no transport on the driver" "SALA_MOVE_TRANSPORT" env SALA_MOVE_TRANSPORT= "$BASE/on" 3 "$SALA_BIN" move $N-r --from box-1 --to box-2
refused "the same machine twice" "two machines" drive $N-r --from box-1 --to box-1
refused "no such session there" "refused" drive $N-nothing --from box-1 --to box-2
tm 2 new-session -d -s "$N-r"
refused "the name is taken at the destination" "already there" go r
tm 2 kill-session -t "=$N-r"
refused "no transport on the source" "SALA_MOVE_TRANSPORT" env SALA_MOVE_TRANSPORT= "$BASE/on" 1 "$SALA_BIN" move-send status $N-r

echo "== the lease"
OUT=$(sala 1 move-send pack $N-r box-2 "$(uuid 50)" 2>&1 >"$BASE/bundle"); rc=$?
[ "$rc" = 0 ] && [ -s "$BASE/bundle" ] && [ "$(record $N-r)" = "box-1 moving" ] && [ "$(live 2)" = 0 ] && ok "pack: the record says moving and nothing runs" || bad "pack (rc=$rc): $OUT $(state r 2)"
OUT=$(sala 1 move --settle $N-r 2>&1); ticks
[ "$(record $N-r)" = "box-1 moving" ] && has "$OUT" "being driven" && ok "a move being driven is left alone while its lease runs" || bad "lease: $OUT $(state r 2)"
sleep 5; watched 2
[ "$(record $N-r)" = "box-1 owned" ] && [ "$(claudes 1 "$(uuid 2)")" = 1 ] && [ -z "$(left)" ] && [ ! -e "$BASE/host-calls" ] && ok "after it the watch undoes it, and the source called no transport" || bad "undo: $(state r 2) calls=$(cat "$BASE/host-calls" 2>/dev/null)"
drop r

echo "== a sender cut off in the middle of the bundle, its connection never closed"
new h 3 || exit 1
sala 1 move-send pack $N-h box-2 "$(uuid 51)" >"$BASE/bundle" 2>/dev/null || bad "pack for the stalled stage: $(state h 3)"
exec {hold}< <(head -c 200 "$BASE/bundle"; exec sleep 60); sender=$!
t=$SECONDS; OUT=$(SALA_MOVE_IDLE=2 sala 2 move-recv stage $N-h "$(uuid 51)" <&"$hold" 2>&1); rc=$?; t=$((SECONDS - t))
kill "$sender" 2>/dev/null; exec {hold}<&-
[ "$rc" != 0 ] && [ "$t" -lt 30 ] && has "$OUT" "is not whole" && [ ! -e "$BASE/h2/.local/state/salamander/moves-in/$N-h" ] && ok "the receiver gives up, and nothing stays staged" || bad "stalled stage (rc=$rc, ${t}s): $OUT $(state h 3)"
sleep 5; watched 3
[ "$(record $N-h)" = "box-1 owned" ] && OUT=$(go h 2>&1) && settled h 3 2 && ok "then the move goes through" || bad "after the stalled stage: $(state h 3) $OUT"
drop h

echo "== a cut link"
n=10
for cut in "box-1 status before" "box-1 offer before" "box-2 check before" "box-1 pack before" "box-1 pack mid" "box-1 pack after" \
           "box-2 stage before" "box-2 stage mid" "box-2 stage after" "box-1 commit before" "box-1 commit after" \
           "box-2 finish before" "box-2 finish after" "box-1 close before" "box-1 close after"; do
    n=$((n + 1)); s="c$n"; new $s $n || exit 1
    mend; echo "$cut" > "$BASE/cut"
    OUT=$(go $s 2>&1); rc=$?
    used=0; [ -e "$BASE/cut" ] || used=1
    first=$(live $n)
    watched $n
    [ "$used" = 1 ] && [ "$rc" != 0 ] && [ "$first" -le 1 ] && [ "$(live $n)" = 1 ] && ok "$cut: cut, one claude once the watch ran ($(record $N-$s))" || bad "$cut (rc=$rc used=$used first=$first): $(state $s $n) $OUT"
    mend; OUT=$(again $s)
    settled $s $n 2 && [ -z "$(relay_left)" ] && ok "$cut: run again, the second host alone has it" || bad "$cut again: $(state $s $n) $OUT"
    drop $s
done

echo "== the driving run is killed"
for point in drive-after-stage drive-after-commit drive-after-finish; do
    n=$((n + 1)); s="d$n"; new $s $n || exit 1
    OUT=$(SALA_MOVE_STOP_AT=$point go $s 2>&1); rc=$?
    watched $n
    [ "$rc" = 137 ] && [ "$(live $n)" = 1 ] && ok "$point: killed, one claude once the watch ran" || bad "$point (rc=$rc): $(state $s $n) $OUT"
    OUT=$(again $s)
    settled $s $n 2 && [ -z "$(relay_left)" ] && ok "$point: run again, the second host alone has it" || bad "$point again: $(state $s $n) $OUT"
    drop $s
done

echo "== the source is killed at each step"
for point in after-journal after-moving after-stop after-pack after-aside after-commit; do
    n=$((n + 1)); s="k$n"; new $s $n || exit 1
    OUT=$(FAR_STOP=$point go $s 2>&1); rc=$?
    first=$(live $n)
    watched $n
    [ "$rc" != 0 ] && [ "$first" -le 1 ] && [ "$(live $n)" = 1 ] && ok "$point: one claude once the watch ran" || bad "$point (rc=$rc first=$first): $(state $s $n) $OUT"
    OUT=$(again $s)
    settled $s $n 2 && ok "$point: run again, the second host alone has it" || bad "$point again: $(state $s $n) $OUT"
    drop $s
done

[ "$fail" = 0 ] && echo "PASS" || { echo "FAIL"; exit 1; }
