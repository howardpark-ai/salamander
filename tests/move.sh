#!/usr/bin/env bash
# `salamander move` (lib/move.sh): a session carried between two machines, against two fake hosts on this box (two HOMEs, two private tmux servers, one fake owner
# server), with the transport a script that runs `move-recv` in the other host's environment. What is checked:
#  - there and back: transcripts, subagent files, chat record, upload, lane, model and the registry id go along; only the owner has a resumable transcript;
#  - a sleeping session moves and stays asleep; a front agent moves;
#  - refusals that change nothing: gate off, no transport, uncommitted work, another machine's session, the name taken or the other machine not answering;
#  - a power loss (kill -9 of the run, then of every claude and of the tmux server) at every step, the source's, the destination's and both: at most one claude on the
#    conversation right after the stop, and once the watch (lib/watch.sh) ran on both, exactly one owner, its claude up, the other host with neither a claude nor a resumable
#    transcript, and no journal or staged copy left. No test there runs `move --settle` by hand;
#  - what the receiving side takes: only a transfer it recorded itself, plain files, a bounded size with the headers counted, nothing of another session;
#  - what each step relies on is fsynced by then (a preload that logs every fsync), and `--settle` with a journal or a staged copy gone deletes
#    no transcript and carries on or says what to do.
# SAFETY: every kill is one pid whose /proc/<pid>/exe is a host's compiled fake claude (or move.sh killing its own shell, $$); the tmux servers are private sockets
# (tmux -L sala-move-<pid>-N -f /dev/null); both HOMEs are under one mktemp -d; the server is tests/fake-owner-client.py. Usage: bash tests/move.sh (exit 0 = pass)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME XDG_CONFIG_HOME SALA_SET SALA_SET_SELF SALA_RECYCLE SALA_RETRY_WORKER SALA_LOCK_WHO SALA_LOCK_WAIT SALA_RELAUNCH_KIND \
      SALA_FLEET_HOSTS SALA_CGROUP_FILE SALA_OP_QUEUE SALA_OP_ID SALA_OP_FROM SALA_NO_RELAUNCH SALA_BOOT_ID SALA_CONFIG SALA_OWNER_GATE SALA_SESSION_ID SALA_STATE_DIR SALA_WEB_STATE_DIR
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r chatstore.py; export LIB_CHATSTORE_PY=$LIB_FILE
lib_r movebundle.py; export LIB_MOVEBUNDLE_PY_DIR=$LIB_DIR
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
    printf '#!/bin/bash\ncase "$*" in *--unit=sala-auto-movesettle*) while [ "$1" != bash ]; do shift; done; exec "$@" ;; esac\nexit 0\n' > "$h/.local/bin/systemd-run"
    printf '#!/bin/bash\ncase "$*" in *is-active*) exit 3 ;; *is-system-running*) echo running; exit 0 ;; *cat*tmux.service*) exit 1 ;; *) exit 0 ;; esac\n' > "$h/.local/bin/systemctl"
    printf '#!/bin/bash\nd=$HOME/.local/share/tmux/resurrect; tmux list-sessions -F "#S" > "$d/tmux_resurrect_1.txt" && ln -sfn tmux_resurrect_1.txt "$d/last"\n' > "$h/save.sh"   # the layout, as tmux-resurrect saves it
    chmod +x "$h/.local/bin/systemd-run" "$h/.local/bin/systemctl" "$h/save.sh"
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
export HOME="$BASE/h\$n" FAKE_OWNER_ME="box-\$n" SALA_RESURRECT_SAVE="$BASE/h\$n/save.sh"
export SALA_TMUX_SOCKET="\${TMUX_TMPDIR:-/tmp}/tmux-\$EUID/sala-move-$RUN-\$n" PATH="$BASE/h\$n/.local/bin:$PATH" FAKE_LOG="$BASE/h\$n/fake.log"
unset TMUX TMUX_PANE
eval "tmux() { command tmux -L sala-move-$RUN-\$n -f /dev/null \"\\\$@\"; }"; export -f tmux
exec "\$@"
EOF
cat > "$BASE/transport" <<EOF
#!/bin/bash
m=\$1; shift
[ ! -e "$BASE/unreachable" ] || { echo "no route" >&2; exit 255; }
[ "\$1" != stage ] || [ ! -e "$BASE/at-stage" ] || . "$BASE/at-stage"
[ "\$1" != check ] || [ ! -e "$BASE/at-check" ] || . "$BASE/at-check"
[ "\$1" != finish ] || [ ! -e "$BASE/at-finish" ] || . "$BASE/at-finish"
[ "\$m" != alias-2 ] || m=box-2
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

power_loss() {  # <host…>: every claude and the tmux server of the host end at once, and it starts again with the tmux sessions it last saved, a shell in each
    local h p s
    for h in "$@"; do
        tm "$h" kill-server 2>/dev/null
        for p in /proc/[0-9]*; do [ "$BASE/h$h/.local/share/claude/versions/9.9.9" -ef "$p/exe" ] && kill -9 "${p#/proc/}" 2>/dev/null; done
        waitfor "! tm $h has-session 2>/dev/null" 20; on "$h" bash -c 'tmux new-session -d -s base -c "$HOME"' || bad "box-$h did not start again"
        while read -r s; do [ "$s" = base ] || on "$h" bash -c 'tmux new-session -d -s "$1" -c "$2"' _ "$s" "$WORK"; done < <(cat "$BASE/h$h/.local/share/tmux/resurrect/last" 2>/dev/null)
    done
}
tick() { local h; for h in "$@"; do sala "$h" watch --moves; tail -n 20 "$BASE/h$h/.claude/salamander-move.log" 2>/dev/null; done; }   # what the watch's timer does about moves, on each host in turn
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
flock "$BASE/h2/.local/state/salamander/moves-in/$N-o.lock" "$BASE/on" 2 "$SALA_BIN" watch --moves >/dev/null 2>&1
[ -e "$BASE/h2/.local/state/salamander/moves-in/$N-o/bundle" ] && ok "a move that a run is at work on is left to that run" || bad "settled beside a run at work"
OUT=$(tick 2 2>&1)
[ -z "$(left)" ] && [ ! -e "$BASE/h2/.local/state/salamander/moves-in/.arrivals/$N-o" ] && [ "$(record $N-o)" = "box-1 owned" ] && ok "dropped, and the record is still box-1's" || bad "orphan: $OUT $(state o 50)"
drop o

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
record_put() {  # <name> <machine> <state> [<epoch>]
    python3 -c 'import json,sys; p=sys.argv[1]; d=json.load(open(p)); d[sys.argv[2]]={"machine":sys.argv[3],"epoch":int((sys.argv[5:] or [3])[0]),"state":sys.argv[4]}; json.dump(d,open(p,"w"))' "$BASE/srv/owners.json" "$@"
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
flushed "the bundle, the record of its arrival and their folders, on both machines, before the source goes on" "$S2/moves-in/$N-p1/bundle.new" "$S2/moves-in/$N-p1" "$S2/moves-in/.arrivals/$N-p1" "$S2/moves-in/.arrivals" "$S2/moves-in" "$S2" "$S1/moves/$N-p1/bundle"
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
taken "a folder among the uploads to resume in" "may not run in" "$H2/.local/state/sala-web/uploads/d" - uploads "d/CLAUDE.md"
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

echo "== the destination settles alone when the source is gone after the commit"
new z 30 || exit 1
OUT=$(DEST_STOP=dest-mid-install sala 1 move $N-z --to box-2 2>&1)
OUT=$(sala 2 move --settle 2>&1); waitfor "[ \"\$(claudes 2 $(uuid 30))\" = 1 ]" 40
[ "$(claudes 2 "$(uuid 30)")" = 1 ] && [ "$(claudes 1 "$(uuid 30)")" = 0 ] && ok "box-2 finished it from its staged copy" || bad "dest settle: $OUT $(state z 30)"
drop z

[ "$fail" = 0 ] && echo "move: pass" || echo "move: FAIL"
exit $fail
