#!/usr/bin/env bash
# An operation that relaunches sessions says so honestly: when it relaunched fewer sessions than it named, the result is `stuck`, not `done`, and the
# result text counts them ("relaunched 0 of 2 named session(s)", "1/3 relaunched"). Checked on markers and relaunch sets written by hand: nothing is run.
#   - a relaunch set that closed with fewer panes done than total (the rest skipped, none given up): stuck, the count and the skipped ones named
#   - a set that closed with every pane done: done (unchanged)
#   - no set at all after a revive / restore / lane / model that had sessions to relaunch: stuck, "0 of N"
#   - no set when nothing needed a relaunch (a model switched in place, a lane every session is on): done (unchanged)
#   - a model change whose session runs another model than the one asked for: the done result says so, session and models named
# Names and model ids are invented. A sandbox HOME; no tmux server, no claude.
# Usage: bash tests/oprelaunchcount.sh   (exit 0 = pass)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_SET SALA_SET_SELF SALA_RECYCLE SALA_OP_QUEUE SALA_OP_STUCK SALA_NO_RELAUNCH SALA_CHAT_SESSION
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # ok/bad
lib_r common.sh; export LIB_COMMON=$LIB_FILE
fail=0
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
exec 7< "$HOME"; flock -n 7 || true   # the temp folder is locked while the suite runs (systemd-tmpfiles ageing honours it)
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects/x" "$HOME/.local/share/tmux/resurrect"
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_AUTO_UPDATE=off SALA_OP_STUCK=off SALA_NOTIFY_CMD="cat >> $HOME/posts.txt"
SOCK="sala-oprc-$$"; export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"   # no server runs on it
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux
cleanup() { tmux_socket_rm; rm -rf "$HOME" 2>/dev/null; true; }; trap cleanup EXIT
. "$LIB_COMMON"
OPS="$SALA_STATE_DIR/ops"; DONE="$OPS/done"
ob() { bash -c '. "$1/lib/common.sh"; . "$1/lib/op.sh"; shift; "$@"' _ "$ROOT" "$@"; }   # call one of op.sh's functions
mval() { local f="$OPS/$1.op"; [ -f "$f" ] || f="$DONE/$1.op"; awk -F= -v k="$2" '$1==k {print substr($0, length(k)+2); exit}' "$f" 2>/dev/null; }
has() { case "$1" in *"$2"*) return 0;; esac; return 1; }
K=$(( $(date +%s) + 900 )); N=0
mkop() {  # <verb> <arg>… → the id of a running marker, its output file empty
    local v="$1" a id; shift; N=$((N+1)); id="$K-$N"; mkdir -p "$OPS"
    { printf 'id=%s\ntime=%s\nfrom=demo-asker\nwords=count test\nverb=%s\n' "$id" "$K" "$v"; for a in "$@"; do printf 'arg=%s\n' "$a"; done; echo state=running; } > "$OPS/$id.op"
    : > "$(ob op_out "$id")"; echo "$id"
}
nos() {  # <id> <targets> <before: the pids before the run> <after: the pid every pane's claude has now> → op_no_set
    PLR="$4" bash -c '. "$1/lib/common.sh"; . "$1/lib/op.sh"; op_claude_pid() { echo "$PLR"; }; op_no_set "$2" "$3" "$4"' _ "$ROOT" "$1" "$2" "$3" >/dev/null 2>&1
}
say() { printf '%s\n' "${@:2}" >> "$(ob op_out "$1")"; }   # <id> <line>… — what the verb printed
mkset() { local s="$1"; shift; mkdir -p "$SALA_SET_DIR"; printf '%s\n' kind=Revive "label=$s" "$@" > "$SALA_SET_DIR/$s"; }

echo "== a set that closed with fewer panes done than total"
I=$(mkop revive --only demo-a --only demo-b --only demo-c --force); mkset cnt-1 done=1 total=3 closed=1 "skip=demo-b: busy" "skip=demo-c: no claude"
ob op_judge_set "$I" cnt-1 >/dev/null 2>&1
[ "$(mval "$I" state)" != done ] && has "$(mval "$I" result)" "1/3 relaunched" && has "$(mval "$I" result)" "demo-b: busy" && ok "1 of 3 relaunched: not done, the count and the skipped panes in the result" || bad "partial: state=$(mval "$I" state) result=$(mval "$I" result)"
I=$(mkop revive --only demo-a --only demo-b --force); mkset cnt-2 done=2 total=2 closed=1
ob op_judge_set "$I" cnt-2 >/dev/null 2>&1
[ "$(mval "$I" state)" = done ] && has "$(mval "$I" result)" "2/2 relaunched" && ok "every pane relaunched: done, as before" || bad "full: state=$(mval "$I" state) result=$(mval "$I" result)"

echo "== no set at all"
I=$(mkop revive --only demo-a --only demo-b --force); say "$I" "nothing to relaunch"
nos "$I" "demo-a demo-b" "demo-a:100 demo-b:100" 100
[ "$(mval "$I" state)" != done ] && has "$(mval "$I" result)" "relaunched 0 of 2 named session(s)" && ok "a revive of 2 that relaunched none: not done, 0 of 2" || bad "revive: state=$(mval "$I" state) result=$(mval "$I" result)"
I=$(mkop model claude-model-b demo-a demo-b); say "$I" "model batch: 2 session(s) -> claude-model-b: 1 switched in place, 1 relaunching" "RESULT demo-a: switched in place to claude-model-b" "RESULT demo-b: relaunch started on claude-model-b (a busy pane is retried until it is idle)"
nos "$I" "demo-a demo-b" "demo-a:100 demo-b:100" 100
[ "$(mval "$I" state)" != done ] && has "$(mval "$I" result)" "relaunched 0 of 1 named session(s)" && ok "a model batch with one relaunch that never happened: 0 of 1" || bad "model: state=$(mval "$I" state) result=$(mval "$I" result)"
I=$(mkop revive --only demo-a --only demo-b --force); say "$I" "2 relaunching"
nos "$I" "demo-a demo-b" "demo-a:100 demo-b:100" 200
[ "$(mval "$I" state)" = done ] && ok "a revive with no set whose panes did start after the run began: done (a sweep that succeeded leaves no set)" || bad "swept: state=$(mval "$I" state) result=$(mval "$I" result)"
I=$(mkop model claude-model-b demo-a demo-b); say "$I" "model batch: 2 session(s)" "RESULT demo-a: switched in place to claude-model-b" "RESULT demo-b: already on claude-model-b, left alone"
nos "$I" "demo-a demo-b" "demo-a:100 demo-b:100" 100
[ "$(mval "$I" state)" = done ] && ok "a model batch switched in place or left alone: nothing to relaunch, done" || bad "inplace: state=$(mval "$I" state) result=$(mval "$I" result)"
I=$(mkop lane demo-lane demo-a); say "$I" "every one of them already runs"
nos "$I" "demo-a" "demo-a:100" 100
[ "$(mval "$I" state)" = done ] && ok "a lane move of a session already there: done" || bad "lane: state=$(mval "$I" state) result=$(mval "$I" result)"

echo "== the model after the relaunch against the one asked for"
note() {  # <asked> <what the running claude's command line says> → op_model_note's text for a one-session batch
    local I; I=$(mkop model "$1" demo-a)
    RUNM="$2" bash -c '. "$1/lib/common.sh"; . "$1/lib/op.sh"; op_session_ok() { return 0; }; tmux() { echo 100; }; claude_pid_under() { echo 200; }; claude_pid_registered() { echo 200; }; inplace_get() { :; }
             proc_args() { echo "claude --resume conv-x --model $RUNM"; }; op_model_note "$2"' _ "$ROOT" "$I" 2>/dev/null
}
[ "$(note claude-model-b claude-model-a)" = "demo-a runs claude-model-a, not claude-model-b" ] && ok "running another model than asked: named in the note" || bad "differ: '$(note claude-model-b claude-model-a)'"
[ -z "$(note claude-model-b claude-model-b)" ] && ok "running the model asked: no note" || bad "same: '$(note claude-model-b claude-model-b)'"

[ "$fail" = 0 ] && echo "PASS" || { echo "FAIL"; exit 1; }
