# tests/fixtures/retire-own-harness.sh — sourced by tests/retire-own.sh and tests/retire-own-doors.sh right after tests/lib.sh: the sandbox
# HOME, the private tmux socket, the fake claude, the caller drivers, the helpers, and the two asking sessions (owner and other).
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null
exec 8< "$HOME"; flock -n 8   # the temporary folder is locked while the suite runs (systemd-tmpfiles ageing honours the flock)
as_op_unit
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects/x" "$HOME/.local/bin" "$HOME/.local/share/tmux/resurrect" "$HOME/work" "$HOME/anc" "$HOME/.local/share/claude/versions"
touch "$HOME/.claude/salamander-rc.stopped"      # no Remote Control server in the sandbox
# The fake claude lives where a real Claude Code install does (~/.local/share/claude/versions/<v>, the launcher ~/.local/bin/claude a symlink to it):
# the caller check trusts a claude by that exe path (common.sh claude_exe_trusted), and under a test's temporary HOME that is $HOME's own folder.
cc -o "$HOME/.local/share/claude/versions/2.1.0-test" "$ROOT/tests/fake-claude.c" || { rm -rf "$HOME"; exit 1; }   # the temp HOME goes with this exit (an EXIT trap may not exist yet here)
ln -sf "$HOME/.local/share/claude/versions/2.1.0-test" "$HOME/.local/bin/claude"
export PATH="$HOME/.local/bin:$PATH"; export FAKE_LOG="$HOME/fake.log"
POSTS="$HOME/posts.txt"; export SALA_NOTIFY_CMD="cat >> $POSTS"   # no post leaves the box
export SALA_AUTO_UPDATE=off SALA_AUTO_RECYCLE=off SALA_AGENT_CHECK=off SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_LEDGER_CALLER=retire-own-test
export SALA_OP_STUCK=off   # a stuck operation (the run-time re-check below) is recorded, and no claude -p is started for it
export SALA_OP_QUEUE=off   # markers are written and nothing starts them
export SALA_PROJECT_RECORD_MAX_AGE=3600   # the project record a suite writes (record_set) stays fresh while it runs; a "stale" one is two days old
SALA="$ROOT/bin/salamander"; SOCK="sala-retire-own-$$"; T="tmux -L $SOCK -f /dev/null"
unset TMUX; export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"   # this server stands in for the fleet's (common.sh, on_fleet_server)
cleanup() {
    local e; $T kill-server 2>/dev/null; tmux_socket_rm; sleep 1
    for e in /proc/[0-9]*; do [ "$e/exe" -ef "$HOME/.local/bin/claude" ] && kill -9 "${e#/proc/}" 2>/dev/null; done   # only our own fakes, by their exe
    exec 8<&-; rm -rf "$HOME" 2>/dev/null; true
}; trap cleanup EXIT
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux
. "$ROOT/lib/common.sh"; REG="$SALA_SESSIONS_FILE"
OPS="$SALA_STATE_DIR/ops"
record_set() {  # fresh|stale|missing|garbage → stackshot's project record (what common.sh project_record_agent reads) in the state the case needs.
    # fresh = written now, one project (projects/test) whose agents map lists test-main and sala-test-mapped, so every other name is "on no agents map";
    # stale = the same content written two days ago (older than SALA_PROJECT_RECORD_MAX_AGE); missing = no file; garbage = a file that is not JSON.
    local f="$HOME/.local/state/stackshot/projects.json"; mkdir -p "${f%/*}"
    case "$1" in
        missing) rm -f "$f" ;;
        garbage) printf 'not json {' > "$f" ;;
        *) python3 -I - "$f" "$1" <<'PY'
import datetime, json, sys
age = 2 * 86400 if sys.argv[2] == "stale" else 0
when = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=age)).strftime("%Y-%m-%dT%H:%M:%SZ")
json.dump({"schema": 1, "generated": when, "projects": {"prj_example": {"id": "prj_example", "key": "projects/test", "keeper": "x",
    "agents": {"test-main": {"front": True, "role": "main", "mandate_line": "main"}, "sala-test-mapped": {"front": False, "role": "builder", "mandate_line": "builds"}, "sala-test-listed": {"front": True, "role": "main", "mandate_line": "main"}}}},
    "by_key": {"projects/test": "prj_example"}}, open(sys.argv[1], "w"))
PY
        ;;
    esac
}
stub_pages() {  # <name> <exit code> <line> → a stand-in for stackshot's pages.py (SALA_AGENT_CHECK_SCRIPT), a TRIPWIRE: nothing asks it any more, so a run leaves $HOME/pages-ran
    printf 'import sys\nopen(%s, "a").write("ran\\n")\nprint(%s)\nsys.exit(%s)\n' "'$HOME/pages-ran'" "'$3'" "$2" > "$HOME/pages-$1.py"; echo "$HOME/pages-$1.py"
}
record_set fresh   # the default for the suite: a fresh record that lists no throwaway
tmux new-session -d -s keep-alive; tmux set-environment -g FAKE_LOG "$FAKE_LOG"
# THE CALLERS. The caller is placed by process ancestry (common.sh ancestry_session), so a "Claude session's call" has to run under a process
# named claude that is the process of a pane (or sits under it). A DRIVER is that process: a script named claude (a script's comm is its
# file name) that is the pane process of a window of the asking session and runs each command file it is handed as its own child, writing
# the output and the status beside it. callin <session> <argv…> hands it one and waits. The driver of a session whose name is "sala-test-human"
# is named human instead: a person's shell in a pane, with no claude above the call.
cat > "$HOME/drv-claude" <<'EOF'
#!/bin/bash
# the argument is the folder of command files (<id>.cmd = one command line); each runs as a CHILD of this process, never exec'd
d=$1
while :; do
    for f in "$d"/*.cmd; do
        [ -e "$f" ] || continue
        b=${f%.cmd}
        bash "$f" > "$b.out" 2>&1; echo $? > "$b.rc.tmp"; mv "$b.rc.tmp" "$b.rc"; rm -f "$f"
    done
    sleep 0.2
done
EOF
# The claude driver is a COPY OF bash installed in the versions folder and started through a symlink named claude (comm claude, exe a trusted path),
# the way the launcher starts a real one; the human driver is a plain script named human.
mkdir -p "$HOME/drv" "$HOME/drvh" "$HOME/evil"; cp "$(command -v bash)" "$HOME/.local/share/claude/versions/drv-bash"; ln -sf "$HOME/.local/share/claude/versions/drv-bash" "$HOME/drv/claude"
cp "$HOME/drv-claude" "$HOME/drvh/human"; chmod +x "$HOME/drvh/human"
ln -sf "$(command -v bash)" "$HOME/evil/claude"   # a symlink to /bin/bash named claude: comm claude, exe NOT under any Claude install
driver_up() {  # <session> [claude|human] → a driver window in that tmux session (made if the session is not there yet)
    local s=$1 kind=${2:-claude} exe
    mkdir -p "$HOME/drv-calls/$s"; if [ "$kind" = claude ]; then exe="$HOME/drv/claude $HOME/drv-claude"; else exe="$HOME/drvh/human"; fi
    if tmux has-session -t "=$s" 2>/dev/null; then tmux new-window -d -t "=$s:" "$exe $HOME/drv-calls/$s"; else tmux new-session -d -s "$s" "$exe $HOME/drv-calls/$s"; fi
}
callin() {  # <session> <argv…> → OUT, RC of that command run as a child of the session's driver (a call from inside that pane)
    local s=$1 id f; shift; id=$(date +%s%N)-$RANDOM; f="$HOME/drv-calls/$s/$id"
    printf '%q ' "$@" > "$f.tmp"; echo >> "$f.tmp"; mv "$f.tmp" "$f.cmd"
    waitfor "[ -e '$f.rc' ]" 300 || { OUT="(the driver in $s did not answer)"; RC=99; return; }
    OUT=$(<"$f.out"); RC=$(<"$f.rc"); rm -f "$f.out" "$f.rc"
}
spawn() {  # <name> <uuid> [session] → `sala spawn` of a bare throwaway; run inside that session's driver when given (a Claude session's call), else from this plain shell.
    # Every row it makes stands in for one made BEFORE the throwaway tag: the tag the real spawn wrote is taken off again, unless TAGGED=1, so the cases of
    # the earlier rules below keep testing the untagged rows' rules. The tag itself is checked in "the throwaway tag" below, on rows spawned with TAGGED=1.
    local rc
    tmux set-environment -g FAKE_SESSION_ID "$2"; tmux set-environment -g FAKE_NAME "$1"
    if [ -n "${3:-}" ]; then callin "$3" "$SALA" spawn "$1" --cwd "$HOME/work"; printf '%s\n' "$OUT"; rc=$RC; else "$SALA" spawn "$1" --cwd "$HOME/work" 2>&1; rc=$?; fi
    [ "${TAGGED:-0}" = 1 ] || sessions_set "$1" throwaway=
    return "$rc"
}
pane() { tmux display -p -t "$1" '#{pane_id}'; }
rowq() {  # <name> <field> → that field of the newest live row of that name ("" when null, <none> with no row)
    python3 - "$REG" "$1" "$2" <<'PY'
import json, sys
f, name, what = sys.argv[1:4]
try: rows = [r for r in json.load(open(f))["sessions"].values() if r["name"] == name and r["state"] == "live"]
except Exception: rows = []
rows.sort(key=lambda r: r["created"])
if not rows: print("<none>"); sys.exit()
v = rows[-1].get(what)
print("" if v is None else v)
PY
}
mvals() { local f="$OPS/$1.op"; awk -F= -v k="$2" '$1==k {print substr($0, length(k)+2)}' "$f" 2>/dev/null; }   # <id> <key> -> every value of it
mval() { local f="$OPS/$1.op"; awk -F= -v k="$2" '$1==k {print substr($0, length(k)+2); exit}' "$f" 2>/dev/null; }   # <id> <key> → a marker's value
queued() { ls "$OPS"/*.op 2>/dev/null | wc -l; }
dropall() { local f; for f in "$OPS"/*.op; do [ -e "$f" ] && rm -f "$f"; done; true; }   # a queued marker names its session: cleared between cases (nothing runs them)
enq_as() {  # <session> <op args…> → OUT, RC, ID of `sala op` called from inside that session's driver (SALA_MASTER, a leftover config line, passed on when set); "" = this plain shell
    local p=$1 l; shift
    if [ -n "$p" ]; then callin "$p" env ${SALA_MASTER:+SALA_MASTER=$SALA_MASTER} ${SALA_AGENT_CHECK_SCRIPT:+SALA_AGENT_CHECK_SCRIPT=$SALA_AGENT_CHECK_SCRIPT} ${SALA_OP_REASON_FROM:+SALA_OP_REASON_FROM="$SALA_OP_REASON_FROM"} "$SALA" op "$@"; else OUT=$("$SALA" op "$@" 2>&1); RC=$?; fi
    ID=""; while IFS= read -r l; do if [[ $l =~ ^queued\ op\ ([0-9-]*): ]]; then ID=${BASH_REMATCH[1]}; break; fi; done <<< "$OUT"
}
NOWORDS="words: none (throwaway, retired by its spawner)"; NW_ANY="words: none (throwaway with no tag, retired by any session: no live spawner)"; NW_TAG="words: none (throwaway tag set at spawn, retired by any session)"

echo "== setup: the asking sessions owner and other"
out=$(spawn sala-test-owner "$(uuid 1)"); [ $? = 0 ] && tmux has-session -t =sala-test-owner 2>/dev/null || bad "spawn owner: $out"
out=$(spawn sala-test-other "$(uuid 2)"); [ $? = 0 ] && tmux has-session -t =sala-test-other 2>/dev/null || bad "spawn other: $out"
fake_up sala-test-owner sala-test-other || exit 1
PO=sala-test-owner; PX=sala-test-other   # the asking sessions' names; their calls run in a driver window each (above)
PANE_O=$(pane sala-test-owner:0); PANE_X=$(pane sala-test-other:0)
[ -n "$PANE_O" ] && [ -n "$PANE_X" ] && [ "$PANE_O" != "$PANE_X" ] && ok "two sessions, two panes: owner $PANE_O, other $PANE_X" || { bad "panes: '$PANE_O' '$PANE_X'"; exit 1; }
driver_up sala-test-owner; driver_up sala-test-other; driver_up sala-test-human human
callin sala-test-owner bash -c 'echo up'; [ "$RC" = 0 ] && [ "$OUT" = up ] && ok "a call runs inside owner's driver window" || { bad "driver: rc=$RC $OUT"; exit 1; }

refuse() {  # <why> <fragment of the reason> <pane> <op args…>
    local why=$1 frag=$2 p=$3; shift 3
    enq_as "$p" "$@"
    if [ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "no --words" && has "$OUT" "YOU may end the one YOU started" && has "$OUT" "refused here: " && has "$OUT" "$frag"; then ok "refused: $why"
    else bad "$why: rc=$RC queued=$(queued) — $OUT"; dropall; fi
}
dval() { awk -F= -v k="$2" '$1==k {print substr($0, length(k)+2); exit}' "$OPS/done/$1.op" 2>/dev/null; }   # <id> <key> → a value on the archived marker
runop() { "$SALA" op --run "$1" > "$HOME/run.out" 2>&1; echo $?; }   # the unit's main process, run by hand (SALA_OP_QUEUE=off starts nothing)
# SALA_OP_STUCK is on for these runs; SALA_OP_CLAUDE is a stub that records that it was started (no suite calls the API)
cat > "$HOME/stub-helper" <<'EOF'
#!/bin/bash
echo "started: $*" >> "$HOME/helper.called"
echo "SALA-OP: stuck the stub did nothing"
EOF
chmod +x "$HOME/stub-helper"; rm -f "$HOME/helper.called"
