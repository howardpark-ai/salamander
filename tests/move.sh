#!/usr/bin/env bash
# `salamander move` (lib/move.sh): a session carried between two machines, against two fake hosts on this box (two HOMEs, two private tmux servers, one fake owner
# server), with the transport a script that runs `move-recv` in the other host's environment. What is checked:
#  - there and back: transcripts, subagent files, chat record, upload, lane, model and the registry id go along; only the owner has a resumable transcript;
#  - a sleeping session moves and stays asleep; a front agent moves;
#  - refusals that change nothing: gate off, no transport, uncommitted work, another machine's session, the name taken or the other machine not answering;
#  - a forced stop (kill -9) at every step, the source's and the destination's: at most one claude on the conversation right after it, and after `move --settle`
#    on both, exactly one owner, its claude up, the other host with neither a claude nor a resumable transcript, and no journal or staged copy left.
# SAFETY: every kill is one pid whose /proc/<pid>/exe is a host's compiled fake claude (or move.sh killing its own shell, $$); the tmux servers are private sockets
# (tmux -L sala-move-<pid>-N -f /dev/null); both HOMEs are under one mktemp -d; the server is tests/fake-owner-client.py. Usage: bash tests/move.sh (exit 0 = pass)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME XDG_CONFIG_HOME SALA_SET SALA_SET_SELF SALA_RECYCLE SALA_RETRY_WORKER SALA_LOCK_WHO SALA_LOCK_WAIT SALA_RELAUNCH_KIND \
      SALA_FLEET_HOSTS SALA_CGROUP_FILE SALA_OP_QUEUE SALA_OP_ID SALA_OP_FROM SALA_NO_RELAUNCH SALA_BOOT_ID SALA_CONFIG SALA_OWNER_GATE SALA_SESSION_ID SALA_STATE_DIR SALA_WEB_STATE_DIR
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
BASE=$(mktemp -d) || exit 1
case "$BASE" in /tmp/*|"${TMPDIR:-/tmp}"/*) ;; *) echo "move: not a temporary directory ($BASE) - refusing to run"; exit 1;; esac
exec {BASE_FD}<"$BASE" && flock -n "$BASE_FD"   # held while the suite runs, so an age sweep of /tmp leaves the folder
RUN=$$; SOCK1="sala-move-$RUN-1"; SOCK2="sala-move-$RUN-2"
cleanup() {
    local p n
    for n in "$SOCK1" "$SOCK2"; do command tmux -L "$n" -f /dev/null kill-server 2>/dev/null; tmux_socket_rm "$n"; done; sleep 1
    for p in /proc/[0-9]*; do
        for n in 1 2; do [ "$BASE/h$n/.local/share/claude/versions/9.9.9" -ef "$p/exe" ] && kill -9 "${p#/proc/}" 2>/dev/null; done
    done
    rm -rf "$BASE" 2>/dev/null; true
}; trap cleanup EXIT
HOME="$BASE/h1"; export HOME; mkdir -p "$HOME"; as_op_unit; cp "$HOME/op-unit.cgroup" "$BASE/op-unit.cgroup"; export SALA_CGROUP_FILE="$BASE/op-unit.cgroup"

mkdir -p "$BASE/srv"
cc -o "$BASE/fake-claude" "$ROOT/tests/fake-claude.c" || exit 1
for n in 1 2; do
    h="$BASE/h$n"
    mkdir -p "$h/.claude/sessions" "$h/.claude/projects" "$h/.local/bin" "$h/.local/share/tmux/resurrect" "$h/.local/share/claude/versions" "$h/.local/state/salamander"
    touch "$h/.claude/salamander-rc.stopped"
    cp "$BASE/fake-claude" "$h/.local/share/claude/versions/9.9.9"
    ln -s "$h/.local/share/claude/versions/9.9.9" "$h/.local/bin/claude"
    printf '#!/bin/sh\nexit 0\n' > "$h/.local/bin/systemd-run"
    printf '#!/bin/bash\ncase "$*" in *is-active*) exit 3 ;; *is-system-running*) echo running; exit 0 ;; *cat*tmux.service*) exit 1 ;; *) exit 0 ;; esac\n' > "$h/.local/bin/systemctl"
    chmod +x "$h/.local/bin/systemd-run" "$h/.local/bin/systemctl"
done
# the work folder both hosts have at one path, committed and pushed
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t
git init -q --bare "$BASE/origin.git" && git clone -q "$BASE/origin.git" "$BASE/work" 2>/dev/null && echo one > "$BASE/work/file" &&
    git -C "$BASE/work" add file && git -C "$BASE/work" commit -qm one && git -C "$BASE/work" push -q origin HEAD 2>/dev/null || { echo "move: the work folder could not be made"; exit 1; }
WORK=$(cd "$BASE/work" && pwd -P); SLUG=${WORK//[^A-Za-z0-9]/-}

# $BASE/on <host> <command…>: the command in that host's environment
cat > "$BASE/on" <<EOF
#!/bin/bash
n=\$1; shift
export HOME="$BASE/h\$n" FAKE_OWNER_ME="box-\$n"
export SALA_TMUX_SOCKET="\${TMUX_TMPDIR:-/tmp}/tmux-\$EUID/sala-move-$RUN-\$n" PATH="$BASE/h\$n/.local/bin:$PATH" FAKE_LOG="$BASE/h\$n/fake.log"
unset TMUX TMUX_PANE
eval "tmux() { command tmux -L sala-move-$RUN-\$n -f /dev/null \"\\\$@\"; }"; export -f tmux
exec "\$@"
EOF
cat > "$BASE/transport" <<EOF
#!/bin/bash
m=\$1; shift
[ ! -e "$BASE/unreachable" ] || { echo "no route" >&2; exit 255; }
SALA_MOVE_STOP_AT="\${DEST_STOP:-}" exec "$BASE/on" "\${m#box-}" "$ROOT/bin/salamander" move-recv "\$@"
EOF
chmod +x "$BASE/on" "$BASE/transport"

export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC SALA_AUTO_UPDATE=off SALA_AUTO_RECYCLE=off SALA_AGENT_CHECK=off
export SALA_LIMIT_ALERT=off SALA_LIMIT_RESUME=off SALA_STUCK_POST=off SALA_NOTIFY_CMD="cat >> $BASE/posts.txt"
export FAKE_OWNER_DIR="$BASE/srv" SALA_STACKSHOT_CLIENT="$ROOT/tests/fake-owner-client.py" SALA_BOOT_ID=boot-one SALA_OWNER_GATE=on SALA_MOVE_TRANSPORT="$BASE/transport"

N=sala-test
on() { "$BASE/on" "$@"; }
sala() { local h=$1; shift; "$BASE/on" "$h" "$SALA_BIN" "$@"; }
tm() { local h=$1; shift; PATH="$BASE/h$h/.local/bin:$PATH" command tmux -L "sala-move-$RUN-$h" -f /dev/null "$@"; }   # a pane takes the client's PATH: that host's fake claude
claudes() {  # <host> <uuid> → how many fake claudes of that host are up on the conversation
    local h=$1 u=$2 f p n=0
    for f in "$BASE/h$h/.claude/sessions/"*.json; do
        [ -e "$f" ] || continue
        p=${f##*/}; p=${p%.json}
        [ "$BASE/h$h/.local/share/claude/versions/9.9.9" -ef "/proc/$p/exe" ] && grep -q "\"$u\"" "$f" && n=$((n + 1))
    done
    echo "$n"
}
tfile() { echo "$BASE/h$1/.claude/projects/$SLUG/$2.jsonl"; }
record() { python3 -c 'import json,sys; r=json.load(open(sys.argv[1])).get(sys.argv[2]); print(r["machine"]+" "+r["state"] if r else "-")' "$BASE/srv/owners.json" "$1" 2>/dev/null || echo -; }
rowid() { python3 -c 'import json,sys; print(" ".join(r["id"] for r in json.load(open(sys.argv[1]))["sessions"].values() if r["name"]==sys.argv[2] and r["state"]=="live"))' "$BASE/h$1/.local/state/salamander/sessions.json" "$2" 2>/dev/null; }
left() { local h; for h in 1 2; do ls -d "$BASE/h$h/.local/state/salamander/"moves*/*/ 2>/dev/null; done; }
new() {  # <suffix> <n>: a session on host 1, adopted and claimed, with a transcript and a subagent's
    local name="$N-$1" u; u=$(uuid "$2")
    mkdir -p "$BASE/h1/.claude/projects/$SLUG/$u/subagents"
    echo "{\"session\":\"$name\"}" > "$(tfile 1 "$u")"; echo '{"sub":1}' > "$BASE/h1/.claude/projects/$SLUG/$u/subagents/agent-a.jsonl"
    touch -d '10 minutes ago' "$BASE/h1/.claude/projects/$SLUG/$u/subagents/agent-a.jsonl"   # a subagent that wrote in the last 2 min is work in flight, and no move takes it
    tm 1 new-session -d -s "$name" -c "$WORK" -e FAKE_SESSION_ID="$u" -e FAKE_NAME="$name"; tm 1 send-keys -t "$name" claude Enter
    waitfor "[ \"\$(claudes 1 $u)\" = 1 ]" 40 || { bad "$name did not come up"; return 1; }
    sala 1 adopt "$name" >/dev/null 2>&1 || bad "adopt $name"
    sala 1 owner claim "$name" >/dev/null 2>&1 || bad "claim $name"
}
drop() { tm 1 kill-session -t "=$N-$1" 2>/dev/null; tm 2 kill-session -t "=$N-$1" 2>/dev/null; }   # done with this session: its fake claude goes with the tmux session
settled() {  # <suffix> <n> <owner host>: exactly one owner, all of it there and nothing of it elsewhere
    local name="$N-$1" u o=$3 x; u=$(uuid "$2"); x=$((3 - o))
    waitfor "[ \"\$(claudes $o $u)\" = 1 ]" 40
    [ "$(record "$name")" = "box-$o owned" ] && [ "$(claudes "$o" "$u")" = 1 ] && [ "$(claudes "$x" "$u")" = 0 ] &&
        [ -f "$(tfile "$o" "$u")" ] && [ ! -e "$(tfile "$x" "$u")" ] && [ -z "$(left)" ]
}
state() { echo "record=$(record "$N-$1") claudes=$(claudes 1 "$(uuid "$2")")/$(claudes 2 "$(uuid "$2")") left=$(left | tr '\n' ' ')"; }

echo "== setup: two private tmux servers, two HOMEs, one owner server"
for n in 1 2; do on $n bash -c 'tmux new-session -d -s base -c "$HOME"' || exit 1; done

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
OUT=$(sala 2 move $N-r --to box-1 2>&1); [ "$?" != 0 ] && [ "$(record $N-r)" = "box-1 owned" ] && ok "a machine without the session does not move it" || bad "from box-2: $OUT"
OUT=$(sala 1 move $N-r --to box-2 --dry-run 2>&1); [ "$?" = 0 ] && has "$OUT" "would move" && [ "$(record $N-r)" = "box-1 owned" ] && [ -z "$(left)" ] && ok "the dry run says it would and changes nothing" || bad "dry run: $OUT"
drop r

echo "== there and back"
new a 2 || exit 1
U=$(uuid 2)
sala 1 lane subscription-1 $N-a >/dev/null 2>&1; sala 1 model opus $N-a >/dev/null 2>&1
ID=$(rowid 1 $N-a)
CHAT1="$BASE/h1/.local/state/sala-web/chat-record/store"; mkdir -p "$CHAT1" "$BASE/h1/.local/state/sala-web/uploads"
echo '{"m":"hello"}' > "$CHAT1/$ID.jsonl"; echo picture > "$BASE/h1/.local/state/sala-web/uploads/shot-1.png"; echo '{"file":"shot-1.png"}' >> "$(tfile 1 "$U")"
OUT=$(sala 1 move $N-a --to box-2 2>&1); rc=$?
[ "$rc" = 0 ] && settled a 2 2 && ok "moved: box-2 owns it and runs it, box-1 keeps nothing resumable" || bad "move (rc=$rc): $OUT $(state a 2)"
[ -f "$BASE/h2/.claude/projects/$SLUG/$U/subagents/agent-a.jsonl" ] && [ -f "$BASE/h2/.local/state/sala-web/chat-record/store/$ID.jsonl" ] && [ -f "$BASE/h2/.local/state/sala-web/uploads/shot-1.png" ] &&
    [ -n "$ID" ] && [ "$(rowid 2 $N-a)" = "$ID" ] && grep -q "$N-a" "$BASE/h2/.local/state/salamander/models.tsv" && ok "subagent file, chat record, upload, model and the registry id went along" || bad "carried: id '$ID' there '$(rowid 2 $N-a)' $(ls -R "$BASE/h2/.local/state" | head -20)"
! tm 1 has-session -t "=$N-a" 2>/dev/null && ! grep -q "^$N-a$(printf '\t')" "$BASE/h1/.local/state/salamander/pane-map.tsv" && ok "box-1 dropped its pane and row" || bad "left on box-1"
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
stop_at() {  # <source|dest> <point> <the host that owns it once settled>
    local side=$1 point=$2 want=$3 s u out rc both
    n=$((n + 1)); s="x$n"; u=$(uuid "$n")
    new "$s" "$n" || return
    if [ "$side" = source ]; then out=$(SALA_MOVE_STOP_AT=$point sala 1 move "$N-$s" --to box-2 2>&1); rc=$?
    else out=$(DEST_STOP=$point sala 1 move "$N-$s" --to box-2 2>&1); rc=$?; fi
    both=$(( $(claudes 1 "$u") + $(claudes 2 "$u") ))
    { [ "$rc" != 0 ] && [ "$both" -le 1 ]; } || { bad "$side stop at $point: rc=$rc claudes=$both: $out"; drop "$s"; return; }
    out+=$'\n'$(sala 1 move --settle "$N-$s" 2>&1); out+=$'\n'$(sala 2 move --settle "$N-$s" 2>&1)
    settled "$s" "$n" "$want" && ok "$side stop at $point: box-$want owns it, and it alone" || bad "$side stop at $point: $(state "$s" "$n"): $out"
    drop "$s"
}
echo "== a forced stop at every step of the source"
for p in after-journal after-moving after-stop after-pack after-stage after-aside; do stop_at source "$p" 1; done
for p in after-commit after-finish; do stop_at source "$p" 2; done
echo "== a forced stop at every step of the destination (after the commit: only it may start the session)"
for p in dest-before-install dest-mid-install dest-after-install dest-after-resume; do stop_at dest "$p" 2; done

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
python3 -I - "$ROOT/lib" "$BASE/xfs" <<'PY' && ok "the whole file survives" || bad "a partial copy replaced the transcript"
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

echo "== the destination settles alone when the source is gone after the commit"
new z 30 || exit 1
OUT=$(DEST_STOP=dest-mid-install sala 1 move $N-z --to box-2 2>&1)
OUT=$(sala 2 move --settle 2>&1); waitfor "[ \"\$(claudes 2 $(uuid 30))\" = 1 ]" 40
[ "$(claudes 2 "$(uuid 30)")" = 1 ] && [ "$(claudes 1 "$(uuid 30)")" = 0 ] && ok "box-2 finished it from its staged copy" || bad "dest settle: $OUT $(state z 30)"
drop z

[ "$fail" = 0 ] && echo "move: pass" || echo "move: FAIL"
exit $fail
