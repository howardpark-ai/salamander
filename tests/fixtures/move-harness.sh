# shellcheck shell=bash
# tests/fixtures/move-harness.sh — sourced by tests/move.sh and tests/movesafe.sh right after tests/lib.sh: two fake hosts on this box (two HOMEs, two
# private tmux servers, one fake owner server), the transport between them, the pushed work folder and the helpers. It starts both tmux servers.
# SAFETY: every kill is one pid whose /proc/<pid>/exe is a host's compiled fake claude (or move.sh killing its own shell, $$); the tmux servers are private sockets
# (tmux -L sala-move-<pid>-N -f /dev/null); both HOMEs are under one mktemp -d; the server is tests/fake-owner-client.py.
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
