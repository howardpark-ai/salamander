#!/usr/bin/env bash
# State tables that guard a session go by its REGISTRY ID: a queued operation (lib/op.sh) and a lane pin (lib/common.sh) of one
# session are never another's that took its name. In an isolated HOME with no tmux and no claude. Usage: bash tests/tableids.sh (exit 0 = pass)
# shellcheck disable=SC1090,SC2034
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_CHAT_SESSION SALA_NO_RELAUNCH SALA_LANE_PINS SALA_SESSIONS
ROOT=$(cd "$(dirname "$0")/.." && pwd)
fail=0
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
lib_r op.sh; export LIB_OP=$LIB_FILE
HOME=$(mktemp -d); export HOME SALA_TZ=Etc/UTC
exec {tl}<"$HOME"; flock -n "$tl" 2>/dev/null || true
trap 'rm -rf "$HOME" 2>/dev/null; true' EXIT
export SALA_CONFIG="$HOME/cfg/config"; mkdir -p "$HOME/cfg"
. "$LIB_COMMON"
. "$LIB_OP"
mkdir -p "$SALA_STATE_DIR" "$SALA_OP_DIR"
U1=11111111-1111-4111-8111-111111111111; U2=22222222-2222-4222-8222-222222222222; U3=33333333-3333-4333-8333-333333333333
new() { sessions_py dual add "$1" "$2" "$1" /tmp; sessions_py live-id -- "$1"; }
pins() { cat "$SALA_LANE_PINS"; }

echo "== a pin is the session's that was pinned"
a=$(new demo-a $U1)
lane_pin_set demo-a api
[ "$(pins)" = "demo-a"$'\t'"api"$'\t'"$a" ] && ok "the row carries the id" || bad "row: $(pins)"
sessions_py dual retire demo-a demo-a
lane_is_pinned demo-a && ok "no live session of the name: the row still reads" || bad "gone"
b=$(new demo-a $U2)
! lane_is_pinned demo-a && [ -z "$(lane_pin_of demo-a)" ] && ok "a later session of the name is not pinned" || bad "reused name inherited the pin"
[ "$(pins)" = "demo-a"$'\t'"api"$'\t'"$a" ] && ok "the row is not dropped" || bad "row changed: $(pins)"
lane_pin_set demo-a bedrock
[ "$(pins)" = "demo-a"$'\t'"bedrock"$'\t'"$b" ] && lane_is_pinned demo-a && ok "a new pin replaces it" || bad "repin: $(pins)"

echo "== a row from before: the holder keeps it, and it is stamped"
c=$(new demo-old $U3)
printf '# kept\ndemo-old\tapi\n' > "$SALA_LANE_PINS"
[ "$(lane_pin_of demo-old)" = api ] && [ "$(pins)" = "# kept"$'\n'"demo-old"$'\t'"api"$'\t'"$c" ] && ok "pinned and stamped" || bad "stamp: $(pins)"

echo "== a rename moves it; a stale row of the old name does not move"
sessions_py dual rename demo-old demo-new $U3 demo-new /tmp
lane_pin_rename demo-old demo-new
[ "$(lane_pin_of demo-new)" = api ] && ! lane_is_pinned demo-old && ok "moved" || bad "rename: $(pins)"
printf 'demo-x\tapi\t%s\n' "$a" > "$SALA_LANE_PINS"
lane_pin_rename demo-x demo-new
! lane_is_pinned demo-new && ok "another session's row is not given to the renamed one" || bad "stale moved: $(pins)"

echo "== an unreadable registry leaves a pin in force"
cp "$SALA_SESSIONS_FILE" "$HOME/good"; printf 'demo-a\tapi\t%s\n' "$a" > "$SALA_LANE_PINS"; printf '{no' > "$SALA_SESSIONS_FILE"
lane_is_pinned demo-a && ok "still pinned" || bad "unpinned on an unreadable registry"
cp "$HOME/good" "$SALA_SESSIONS_FILE"

echo "== a queued operation is for the sessions it was queued for"
q() { local id=$1; shift; { printf 'id=%s\n' "$id"; op_sid_lines "$@"; } > "$SALA_OP_DIR/$id.op"; }
q 1 demo-a
[ "$(op_vals 1 sid)" = "demo-a $b" ] && op_same_sessions 1 && ok "same session: runs" || bad "same: $(op_vals 1 sid) ${OP_SAME_WHY:-}"
sessions_py dual retire demo-a demo-a; new demo-a 44444444-4444-4444-8444-444444444444 >/dev/null
! op_same_sessions 1 && [[ $OP_SAME_WHY == *demo-a* ]] && ok "the name reused: refused" || bad "reused name ran"
q 2 demo-new
sessions_py dual rename demo-new demo-later $U3 demo-later /tmp
! op_same_sessions 2 && ok "renamed since: refused" || bad "renamed ran"
{ printf 'verb=rename\narg=demo-new\narg=demo-later\n'; printf 'sid=demo-new %s\n' "$c"; } > "$SALA_OP_DIR/3.op"
op_same_sessions 3 && ok "a rename run again after it moved the name: runs" || bad "rename rerun: $OP_SAME_WHY"
printf 'id=4\n' > "$SALA_OP_DIR/4.op"; op_same_sessions 4 && ok "a marker from before runs as it did" || bad "old marker"
printf '{no' > "$SALA_SESSIONS_FILE"
! op_same_sessions 1 && [[ $OP_SAME_WHY == *"cannot be read"* ]] && ok "unreadable registry: refused" || bad "unreadable ran"
! op_sid_lines demo-a >/dev/null && ok "and no marker is written from it" || bad "sid lines on unreadable"
cp "$HOME/good" "$SALA_SESSIONS_FILE"
echo "== the stuck handler's helper, which acts by name, gets only an operation whose sessions are still the queued ones"
cp "$HOME/good" "$SALA_SESSIONS_FILE"
(
    SALA_OP_STUCK=on; said=""; H="$HOME/handed"
    op_helper() { : > "$H"; echo "done"; }; op_finish() { said="$2 $3"; }; op_say() { :; }; op_put() { :; }
    d=$(new demo-h 55555555-5555-4555-8555-555555555555)
    { printf 'id=5\nverb=retire\narg=demo-h\n'; op_sid_lines demo-h; } > "$SALA_OP_DIR/5.op"
    op_stuck 5 "lock held"; [ -e "$H" ] || exit 1
    sessions_py dual retire demo-h demo-h; new demo-h 66666666-6666-4666-8666-666666666666 >/dev/null
    rm -f "$H"; op_stuck 5 "lock held"; [ ! -e "$H" ] && [[ $said == "stuck lock held"*demo-h* ]]
) && ok "handed for the same session, not for a later one of the name" || bad "helper"

echo "== a session whose registry name is not its tmux name (adopted) is held to its id too"
a2=$(new demo-reg 77777777-7777-4777-8777-777777777777)
python3 -I -c 'import json,sys; p,i=sys.argv[1:]; d=json.load(open(p)); r=d.get("sessions",d); r[i]["pane"]="demo-tmux"; json.dump(d,open(p,"w"))' "$SALA_SESSIONS_FILE" "$a2"
q 6 demo-tmux
[ "$(op_vals 6 sid)" = "demo-tmux $a2" ] && op_same_sessions 6 && ok "its id is recorded" || bad "adopted: $(op_vals 6 sid)"
sessions_py dual retire demo-reg demo-tmux
! op_same_sessions 6 && ok "and checked" || bad "adopted ran after retire"

echo "== an unreadable registry queues nothing that names a session, recovery aside"
cp "$SALA_SESSIONS_FILE" "$HOME/good"; printf '{no' > "$SALA_SESSIONS_FILE"
all=1; for v in close-shell forget-row lane model sleep retire rename move recycle; do
    ! op_queue_sids "$v" demo-a >/dev/null && [[ $OP_SIDS_WHY == *"cannot be read"*"$v"* ]] || { all=0; echo "  queued: $v"; }
done
[ "$all" = 1 ] && ok "refused, saying why" || bad "queued unguarded"
all=1; for v in revive restore wake; do
    op_queue_sids "$v" demo-a >/dev/null && [ "$OP_SIDS" = unverified=1 ] || { all=0; echo "  $v: ${OP_SIDS_WHY:-$OP_SIDS}"; }
done
[ "$all" = 1 ] && ok "revive, restore and wake queue, marked unverified" || bad "recovery refused"
op_queue_sids spawn demo-a && op_queue_sids recycle "" && ok "a spawn, and an operation naming none, still queue" || bad "over-refused"
cp "$HOME/good" "$SALA_SESSIONS_FILE"

echo "== unpin removes the row of an earlier holder of the name"
p=$(new demo-p 88888888-8888-4888-8888-888888888888)
lane_pin_set demo-p api; sessions_py dual retire demo-p demo-p; new demo-p 99999999-9999-4999-8999-999999999999 >/dev/null
out=$("$ROOT/bin/salamander" lane unpin demo-p 2>&1)
[[ $out == unpinned* ]] && ! grep -q '^demo-p' "$SALA_LANE_PINS" && ok "removed" || bad "unpin: $out"
grep -c 'op_same_sessions "\$id"' "$ROOT/lib/op.sh" | grep -qx 3 && ok "the runner asks before and after the lock, and before the helper" || bad "runner does not ask"
[ "${fail:-0}" = 0 ] && echo "tableids: pass" || echo "tableids: FAIL"
exit "${fail:-0}"
