#!/usr/bin/env bash
# The registration chain, end to end (lib/spawn.sh spawn_register_do -> lib/common.sh agent_register -> lib/stackshot_form.py -> stackshot's client.py post project-agent
# -> a REAL stackshot server -> its project record; then lib/common.sh project_record_agent and lib/watch.sh unregistered_tick reading that record back).
# Every other suite covers one half: tests/spawn.sh registers against a stub client.py, tests/unregistered.sh reads a record file it wrote itself, and stackshot's own
# project_verbs_scenario.py checks the record after `agent add` but never runs sala. A break BETWEEN the halves (a pass sala's key cannot trade, a record the live read does not
# show, a role word the server refuses, a check that reads rc 1 as "not listed") passed all of them; this suite is the check for that seam. Neither half is a stub.
#   what runs: a stackshot checkout (SALA_E2E_STACKSHOT, else a shallow clone of SALA_E2E_STACKSHOT_REPO's main) in a `server`-extra environment made with `uv sync --locked`;
#   a throwaway instance (tests/registration-e2e-setup.py: every path in a temp folder, the page store one project, projects/demo) served by stackshot/web/server.py itself
#   as a process on a loopback port; sala's REAL spawn (`sala spawn <name> --project projects/demo --role back --mandate ...`: the gate reads the record from the server,
#   rc 3, registers through the key wrapper, reads it back, starts the pane) with sala's own key enrolled and approved on that server (the New session form's pass,
#   lib/stackshot_key.py: without it stackshot refuses the label sala-spawn, 403); the client is stackshot's own client.py, pointed at the server by STACKSHOT_URL and
#   STACKSHOT_CONFIG (the temp instance's secrets: never ~/.config/stackshot). The python3 sala runs is a wrapper of the environment's interpreter (it has the `cryptography`
#   package the pass signature needs; a python3 without it silently falls back to the machine token, which stackshot refuses for sala-spawn).
#   a  the registered name: the server's project answer lists it on projects/demo as a back agent; project_record_agent answers rc 0
#      (any project, and with the project and the role); `watch --unregistered` posts nothing, not even "could not check"
#   b  a live name nobody registered: project_record_agent rc 3; ONE post "is live but not registered on stackshot"; none within the 21600 s back-off (21540 s after the
#      post still none, 21600 s after it one again)
#   c  the same name registered after the fact (sala's agent_register, the call the spawn makes): its key goes, nothing posted
#   d  a name listed on the SECOND board only (the one-board rule: registered on any board is registered): project_record_agent_any answers rc 0 (the first board's project
#      record says rc 3, its merged roles list names the session) and `watch --unregistered` posts nothing for it. The second board is a second throwaway server; the first
#      board's config names a boards folder holding it ([board_create] boards_dir), so the first server's roles list carries its sessions and sala reads them through the one
#      client it already has. Counted.
# SALA_E2E_SECOND_BOARD_ENV (optional; case d only): extra `VAR=value` words, split on whitespace and passed through `env` to the case's sala calls, after SALA_E2E_BOARD2_URL
#   (http://127.0.0.1:<port> of the second throwaway server) and SALA_E2E_BOARD2_CONFIG (that instance's stackshot.toml), which the suite always sets. The case needs none; no value may contain a space.
# Needs: a stackshot checkout (SALA_E2E_STACKSHOT) or a clone source (SALA_E2E_STACKSHOT_REPO; neither: the suite prints skip and passes), and network for `uv sync` (PyPI) unless SALA_E2E_STACKSHOT names a checkout and uv's cache is warm. No board folder of the owner, no live server, no real session.
# SALA_E2E_STACKSHOT_REF: the ref the clone takes (default main). Usage: bash tests/registration-e2e.sh   (exit 0 = pass; ~90 s with a warm uv cache)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX_PANE XDG_STATE_HOME SALA_SET SALA_SET_SELF SALA_RECYCLE SALA_RETRY_WORKER SALA_LOCK_WHO SALA_LOCK_WAIT SALA_RELAUNCH_KIND SALA_FLEET_HOSTS SALA_CGROUP_FILE SALA_OP_QUEUE \
      SALA_NO_RELAUNCH SALA_SPAWN_REGISTER SALA_AGENT_CHECK SALA_BACK_CWD SALA_OP_FROM SALA_OP_WORDS SALA_OP_ID SALA_OP_PLAN SALA_UNREGISTERED_CHECK SALA_UNREGISTERED_GRACE \
      SALA_UNREGISTERED_BACKOFF SALA_STACKSHOT_CLIENT SALA_PROJECT_RECORD SALA_RECORD_LIVE SALA_STACKSHOT_PASS STACKSHOT_URL STACKSHOT_CONFIG STACKSHOT_CLIENT_PASS CLAUDE_CODE_SESSION_ID
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # short timings, ok/bad/waitfor, fake_up, tmux_socket_rm
lib_r common.sh; export LIB_COMMON=$LIB_FILE
lib_r stackshot_key.py; export LIB_STACKSHOT_KEY_PY=$LIB_FILE
REAL_HOME=$HOME
TD=""; SERVER_PID=""; SERVER2_PID=""; SOCK="sala-regE2E-$$"; T="tmux -L $SOCK -f /dev/null"
cleanup() {  # only this suite's own server, tmux server and fakes whose executable is our copy (never by name)
    local p
    $T kill-server 2>/dev/null; tmux_socket_rm
    for p in $SERVER_PID $SERVER2_PID; do   # only the servers this run started, by pid
        kill -0 "$p" 2>/dev/null && { kill "$p" 2>/dev/null; waitfor "! kill -0 $p 2>/dev/null" 40 || kill -9 "$p" 2>/dev/null; }
    done
    if [ -n "$TD" ]; then
        for p in $(pgrep -x claude); do [ "$TD/.local/share/claude/versions/9.9.9" -ef "/proc/$p/exe" ] && kill -9 "$p" 2>/dev/null; done
        rm -rf "$TD" 2>/dev/null
    fi; true
}; trap cleanup EXIT
die() { echo "registration-e2e: FAIL: $*"; exit 1; }
TD=$(mktemp -d "${TMPDIR:-/tmp}/sala-regE2E.XXXXXX")
exec 8< "$TD"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock

echo "== setup: a stackshot checkout, its server environment, a throwaway instance served by the real server"
if [ -n "${SALA_E2E_STACKSHOT:-}" ]; then SRC=$SALA_E2E_STACKSHOT; [ -f "$SRC/stackshot/web/server.py" ] || die "SALA_E2E_STACKSHOT '$SRC' is not a stackshot checkout"
else
    SRC="$TD/stackshot-src"
    if [ -z "${SALA_E2E_STACKSHOT_REPO:-}" ]; then echo "registration-e2e: skip (set SALA_E2E_STACKSHOT to a stackshot checkout, or SALA_E2E_STACKSHOT_REPO to a clone source)"; exit 0; fi
    git clone -q --depth 1 --branch "${SALA_E2E_STACKSHOT_REF:-main}" "$SALA_E2E_STACKSHOT_REPO" "$SRC" 2>&1 | tail -3
    [ -f "$SRC/stackshot/web/server.py" ] || die "no stackshot checkout (the clone of SALA_E2E_STACKSHOT_REPO failed)"
fi
ENVDIR="$TD/server-env"   # what `uv run --extra server` gives stackshot's own programs (the checkout is run from its folder, not installed), as stackshot's tests/_server_env.py makes it
UV_PROJECT_ENVIRONMENT="$ENVDIR" uv sync --locked --project "$SRC" --extra server --no-default-groups --no-install-project >"$TD/uv.log" 2>&1 || { tail -5 "$TD/uv.log"; die "uv sync of the server environment failed"; }
EPY="$ENVDIR/bin/python"; [ -x "$EPY" ] || die "no interpreter at $EPY"
export PYTHONDONTWRITEBYTECODE=1
# a SECOND board comes up first: its own instance, store and server; its record lists $OTHER, which the first board does not know. The first board's config names a boards folder holding
# the second one ([board_create] boards_dir, stackshot's own way to find the other boards on a machine), so the first server's merged roles list (`client.py get roles`, which sala reads)
# carries the second board's sessions: that is how sala's reader of "registered on any board" reaches it, with no setting of sala's own.
OTHER=demo-other-5; INST2="$TD/instance2"; mkdir -p "$INST2/home" "$INST2/tmp"
PORT2=$("$EPY" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
"$EPY" "$ROOT/tests/registration-e2e-setup.py" "$SRC" "$INST2" "$PORT2" "$OTHER" || die "the second instance could not be set up"
env -i PATH=/usr/local/bin:/usr/bin:/bin HOME="$INST2/home" TMPDIR="$INST2/tmp" PYTHONPATH="$SRC" PYTHONDONTWRITEBYTECODE=1 STACKSHOT_CONFIG="$INST2/stackshot.toml" \
    STACKSHOT_FLEET_DIR="$INST2/fleet" STACKSHOT_AUTH=off "$EPY" "$SRC/stackshot/web/server.py" > "$INST2/server.log" 2>&1 < /dev/null &
SERVER2_PID=$!
waitfor "curl -sf -o /dev/null http://127.0.0.1:$PORT2/healthz" 240 || { tail -15 "$INST2/server.log"; die "the second stackshot server did not come up on port $PORT2"; }
waitfor "[ -s $INST2/state/roles-own.json ]" 240 || { tail -15 "$INST2/server.log"; die "the second board wrote no roles-own.json"; }
ok "a second board answers on 127.0.0.1:$PORT2 and lists $OTHER"
INST="$TD/instance"; mkdir -p "$INST/home" "$INST/tmp" "$TD/boards/second"
PORT=$("$EPY" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
"$EPY" "$ROOT/tests/registration-e2e-setup.py" "$SRC" "$INST" "$PORT" || die "the instance could not be set up"
cp "$INST2/stackshot.toml" "$TD/boards/second/stackshot.toml"; printf '\n[board_create]\nboards_dir = "%s"\n' "$TD/boards" >> "$INST/stackshot.toml"
env -i PATH=/usr/local/bin:/usr/bin:/bin HOME="$INST/home" TMPDIR="$INST/tmp" PYTHONPATH="$SRC" PYTHONDONTWRITEBYTECODE=1 STACKSHOT_CONFIG="$INST/stackshot.toml" \
    STACKSHOT_FLEET_DIR="$INST/fleet" STACKSHOT_AUTH=off "$EPY" "$SRC/stackshot/web/server.py" > "$INST/server.log" 2>&1 < /dev/null &
SERVER_PID=$!
waitfor "curl -sf -o /dev/null http://127.0.0.1:$PORT/healthz" 240 || { tail -15 "$INST/server.log"; die "the stackshot server did not come up on port $PORT"; }
ok "a real stackshot server answers on 127.0.0.1:$PORT (store $INST/store, never a live one)"

export HOME="$TD"; export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects/x" "$HOME/.local/bin" "$HOME/.local/share/tmux/resurrect"
touch "$HOME/.claude/salamander-rc.stopped"      # no Remote Control server in the sandbox
mkdir -p "$HOME/.local/share/claude/versions"; cc -o "$HOME/.local/share/claude/versions/9.9.9" "$ROOT/tests/fake-claude.c" || die "the fake claude did not compile"
ln -s "$HOME/.local/share/claude/versions/9.9.9" "$HOME/.local/bin/claude"
printf '#!/bin/sh\nexec "%s" "$@"\n' "$EPY" > "$HOME/.local/bin/python3"; chmod +x "$HOME/.local/bin/python3"   # a wrapper, not a link: a venv's python finds its packages by the path it is started by
for c in systemd-run systemctl; do printf '#!/bin/sh\nexit 0\n' > "$HOME/.local/bin/$c"; chmod +x "$HOME/.local/bin/$c"; done   # no unit is made or touched
export PATH="$HOME/.local/bin:$PATH" FAKE_LOG="$HOME/fake.log"
POSTS="$HOME/posts.txt"; export SALA_NOTIFY_CMD="{ cat; echo '%%'; } >> $POSTS"
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_AUTO_UPDATE=off SALA_AUTO_RECYCLE=off
export SALA_LIMIT_ALERT=off SALA_LIMIT_RESUME=off SALA_SIGNIN_ALERT=off SALA_STUCK_POST=off
export SALA_STACKSHOT_DIR="$SRC" STACKSHOT_URL="http://127.0.0.1:$PORT" STACKSHOT_CONFIG="$INST/stackshot.toml"   # the client of sala's calls: this instance's secrets and address
export SALA_STACKSHOT_PASS=on SALA_STACKSHOT_KEY_DIR="$HOME/key" SALA_STACKSHOT_PASS_DIR="$HOME/pass"   # tests/lib.sh turns the pass off so a suite never asks the box's real key folder; this suite wants it, and both folders are its own temp ones
export SALA_PROJECT_RECORD="$HOME/no-file-copy.json" SALA_SHELL_SESSION=demo-shell SALA_READBACK_WAIT=20 SALA_READBACK_POLL=1
SALA="$ROOT/bin/salamander"; CLIENT="$SRC/stackshot/fleet/client.py"
unset TMUX; export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux
. "$LIB_COMMON"
WLOG="$HOME/.claude/salamander-watch.log"; WSTATE="$HOME/.claude/salamander-watch.state"; : > "$POSTS"; [ -e "$WSTATE" ] || : > "$WSTATE"
HEAD='is live but not registered on stackshot'
nmiss() { grep -c "$HEAD" "$POSTS" 2>/dev/null || true; }
uw() { env "$@" "$SALA" watch --unregistered >/dev/null 2>&1; }   # [VAR=value…] → one run of the step alone
$T new-session -d -s keep-alive; $T set-environment -g FAKE_LOG "$FAKE_LOG"   # the tmux server the spawn lands on

echo "== setup: sala's own key, enrolled on the server and approved there (the pass the register call carries)"
ENR=$(python3 "$LIB_STACKSHOT_KEY_PY" enroll 2>&1); FP=$(sed -n 's/^key: //p' <<< "$ENR" | head -1)
[ -n "$FP" ] && grep -q '^state: pending' <<< "$ENR" && ok "sala's key $FP is enrolled and pending" || bad "enroll: $ENR"
APP=$(python3 "$CLIENT" keys approve "$FP" 2>&1); grep -q '^approved ' <<< "$APP" && ok "approved on the server: $APP" || bad "approve: $APP"
ST=$(python3 "$LIB_STACKSHOT_KEY_PY" status 2>&1); grep -q '^server: approved' <<< "$ST" && ok "sala trades its key for a pass (status: server approved)" || bad "key status: $ST"

N=demo-builder-2; G=demo-ghost-3; MAND="builds the demo's changes"
echo "== a: sala's real spawn of $N: the gate reads the record from the server (rc 3), registers it through the key wrapper, reads it back, starts the pane"
PRE=$(project_record_agent "" "$N"); PRC=$?
[ "$PRC" = 3 ] && ok "before: project_record_agent rc 3 for $N ($PRE)" || bad "before: rc=$PRC: $PRE"
tmux set-environment -g FAKE_SESSION_ID "$(uuid 51)"; tmux set-environment -g FAKE_NAME "$N"
OUT=$("$SALA" spawn "$N" --project projects/demo --role back --mandate "$MAND" --lane subscription-1 2>&1); RC=$?
[ "$RC" = 0 ] && tmux has-session -t "=$N" 2>/dev/null && ok "spawn: rc 0 and the pane exists" || bad "spawn: rc=$RC: $OUT"
grep -q "read back from the record" <<< "$OUT" && ok "spawn: the registration was read back" || bad "spawn output: $OUT"
fake_up "$N" || bad "the fake claude of $N did not come up"
J=$(python3 "$CLIENT" get project projects/demo 2>&1)
python3 -I -c 'import json, sys
a = json.loads(sys.stdin.read())["agents"][sys.argv[1]]
sys.exit(0 if a["front"] is False and a["mandate_line"] == sys.argv[2] else 1)' "$N" "$MAND" <<< "$J" >/dev/null 2>&1 && ok "a: the server's project answer lists $N on projects/demo, a back agent, with its mandate" || bad "a: project answer: $J"
rec=$(project_record_agent "" "$N"); rrc=$?
[ "$rrc" = 0 ] && ok "a: project_record_agent rc 0 for $N ($rec)" || bad "a: project_record_agent rc=$rrc: $rec"
rec=$(project_record_agent projects/demo "$N" back); rrc=$?
[ "$rrc" = 0 ] && [ "$(sed -n 1p <<< "$rec")" = "$MAND" ] && ok "a: with the project and the role: rc 0, the server's mandate line" || bad "a: project+role rc=$rrc: $rec"
rec=$(project_record_agent projects/demo "$N" front); rrc=$?
[ "$rrc" = 5 ] && ok "a: asked as a front agent: rc 5 (listed with the other role)" || bad "a: wrong role rc=$rrc: $rec"
rec=$(project_record_agent projects/demo demo-main front); rrc=$?
[ "$rrc" = 0 ] && ok "a: the project's own -main agent (the one the setup listed) is listed too: rc 0" || bad "a: demo-main rc=$rrc: $rec"
: > "$POSTS"; uw SALA_UNREGISTERED_GRACE=0
[ ! -s "$POSTS" ] && ! grep -q "^unreg\." "$WSTATE" && ok "a: unregistered_tick posts nothing for $N (and no key, no 'could not check')" || bad "a: tick: $(slurp "$POSTS") $(grep unreg "$WSTATE")"

echo "== b: $G is live and nobody registered it"
tmux set-environment -g FAKE_SESSION_ID "$(uuid 52)"; tmux set-environment -g FAKE_NAME "$G"
$T new-session -d -s "$G" -x 160 -y 40 -c "$HOME" -e FAKE_SESSION_ID="$(uuid 52)" -e FAKE_NAME="$G" -e FAKE_LOG="$FAKE_LOG"; $T send-keys -t "$G" "claude" Enter
fake_up "$G" || bad "the fake claude of $G did not come up"
rec=$(project_record_agent "" "$G"); rrc=$?
[ "$rrc" = 3 ] && ok "b: project_record_agent rc 3 for $G ($rec)" || bad "b: rc=$rrc: $rec"
: > "$POSTS"; uw SALA_UNREGISTERED_GRACE=0
[ "$(nmiss)" = 1 ] && grep -q "^.*\*$G $HEAD\*" "$POSTS" && ! grep -q "$N" "$POSTS" && ok "b: ONE post, for $G ('$HEAD'), none for $N" || bad "b: posts=$(nmiss): $(slurp "$POSTS")"
uw SALA_UNREGISTERED_GRACE=0; uw SALA_UNREGISTERED_GRACE=0
[ "$(nmiss)" = 1 ] && ok "b: two more ticks inside the back-off: still the one post" || bad "b: posts after two ticks: $(nmiss)"
sv=$(grep "^unreg\.$G=" "$WSTATE" | sed 's/^[^=]*=//'); first=${sv%%:*}; last=${sv#*:}
# a minute inside the back-off: the tick reads the clock after this line does, so a margin of one second is lost at a second boundary
sed -i "s/^unreg\.$G=.*/unreg.$G=$first:$(( $(date +%s) - 21540 ))/" "$WSTATE"; uw SALA_UNREGISTERED_GRACE=0
[ "$(nmiss)" = 1 ] && ok "b: 21540 s after the post: still the one post" || bad "b: at 21540 s posts=$(nmiss)"
sed -i "s/^unreg\.$G=.*/unreg.$G=$first:$(( $(date +%s) - 21600 ))/" "$WSTATE"; uw SALA_UNREGISTERED_GRACE=0
[ "$(nmiss)" = 2 ] && ok "b: 21600 s after the post: posted again (the default back-off)" || bad "b: at 21600 s posts=$(nmiss)"

echo "== c: the same name registered afterwards: the key goes, nothing more is posted"
agent_register projects/demo "$G" ghost-3 back "was live first"; RC=$?
[ "$RC" = 0 ] && ok "c: agent_register (sala's own register call) for $G: rc 0 ($AR_NOTE)" || bad "c: register rc=$RC: $AR_WHY"
rec=$(project_record_agent "" "$G"); rrc=$?
[ "$rrc" = 0 ] && ok "c: project_record_agent rc 0 for $G now" || bad "c: rc=$rrc: $rec"
: > "$POSTS"; uw SALA_UNREGISTERED_GRACE=0 SALA_UNREGISTERED_BACKOFF=0
[ ! -s "$POSTS" ] && ! grep -q "^unreg\.$G=" "$WSTATE" && ok "c: no post, its key is gone" || bad "c: posts=$(slurp "$POSTS") state=$(grep unreg "$WSTATE")"

echo "== d: a name registered on ANOTHER board only (the one-board rule: registered on any board is registered)"
# The watch and the spawn name check ask project_record_agent_any: the first board's project record, then stackshot's merged roles list, which holds every board's sessions.
# $OTHER is listed only on the second board: the first board's own record says rc 3, the roles list its server merged from the second board's roles-own.json names it.
tmux set-environment -g FAKE_SESSION_ID "$(uuid 53)"; tmux set-environment -g FAKE_NAME "$OTHER"
$T new-session -d -s "$OTHER" -x 160 -y 40 -c "$HOME" -e FAKE_SESSION_ID="$(uuid 53)" -e FAKE_NAME="$OTHER" -e FAKE_LOG="$FAKE_LOG"; $T send-keys -t "$OTHER" "claude" Enter
fake_up "$OTHER" || bad "the fake claude of $OTHER did not come up"
S2="SALA_E2E_BOARD2_URL=http://127.0.0.1:$PORT2 SALA_E2E_BOARD2_CONFIG=$INST2/stackshot.toml ${SALA_E2E_SECOND_BOARD_ENV:-}"
rec=$(project_record_agent "" "$OTHER"); rrc=$?
[ "$rrc" = 3 ] && ok "d: the first board's project record alone does not list $OTHER (rc 3)" || bad "d: first board's record: rc=$rrc: $rec"
rec=$(env $S2 bash -c '. "$0/lib/common.sh"; project_record_agent_any "$1"' "$ROOT" "$OTHER" 2>&1); rrc=$?
[ "$rrc" = 0 ] && ok "d: $OTHER on the second board only: project_record_agent_any rc 0 ($(sed -n 1p <<< "$rec"))" || bad "d: project_record_agent_any rc=$rrc: $rec"
: > "$POSTS"; env $S2 SALA_UNREGISTERED_GRACE=0 "$SALA" watch --unregistered >/dev/null 2>&1
! grep -q "$OTHER" "$POSTS" && ! grep -q "^unreg\.$OTHER=" "$WSTATE" && ok "d: no 'not registered' notice and no key for $OTHER" || bad "d: posts=$(slurp "$POSTS") state=$(grep unreg "$WSTATE")"
tmux kill-session -t "=$OTHER" 2>/dev/null

[ "$fail" = 0 ] && echo "registration-e2e: pass" || echo "registration-e2e: FAIL"
exit $fail
