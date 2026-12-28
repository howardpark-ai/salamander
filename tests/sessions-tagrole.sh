#!/usr/bin/env bash
# `sala sessions tag --role` on a row with no project: taken for an agent its board's roster lists on no project (the role agreeing
# with the roster's front mark; any board of boards.toml) and for the chat session as front, refused for every other row. A role with
# a project works as before. A sandbox HOME and state dir; no tmux server, no claude, no stackshot client (the roster is a file).
# Usage: bash tests/sessions-tagrole.sh   (exit 0 = pass)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # ok/bad
lib_r common.sh; export LIB_COMMON=$LIB_FILE
lib_r sessions.py; export LIB_SESSIONS_PY=$LIB_FILE
fail=0
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects" "$HOME/.local/share/tmux/resurrect"
export SALA_AUTO_UPDATE=off SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_LEDGER_CALLER=tagrole-test
SALA="$ROOT/bin/salamander"; SOCK="sala-tagrole-$$"
export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"   # no server runs on it
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux   # never the real server
cleanup() { tmux_socket_rm; rm -rf "$HOME" 2>/dev/null; true; }; trap cleanup EXIT
. "$LIB_COMMON"; REG="$SALA_SESSIONS_FILE"
cat > "$HOME/regq.py" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
c = [r for r in d["sessions"].values() if r["name"] == sys.argv[2]]
print(json.dumps(c[-1].get(sys.argv[3]) if c else "<none>"))
PY
q() { python3 "$HOME/regq.py" "$REG" "$@"; }   # q <name> <field>
mk() { ledger_write add "$1" "$2" "$1" "$HOME/$1" >/dev/null 2>&1; }

echo "== tag --role on a row with no project"
export SALA_ROSTER_FILE="$HOME/roster.json"
cat > "$SALA_ROSTER_FILE" <<J
{"schema": 1, "generated": "$(date -u +%Y-%m-%dT%H:%M:%SZ)", "board": "main", "projects": {}, "agents": {
 "thrw": {"board": "main", "front": false, "projects": []},
 "lead": {"board": "main", "front": true, "projects": []},
 "worker": {"board": "main", "front": false, "projects": [{"project": "projects/general"}]}}}
J
tag() { out=$("$SALA" sessions tag "$@" 2>&1); rc=$?; }
refused() {  # <label> <name> <tag args…>
    local label=$1 name=$2; shift 2; cp "$REG" "$HOME/reg.before"; tag "$name" "$@"
    [ "$rc" != 0 ] && cmp -s "$REG" "$HOME/reg.before" && case "$out" in *"give the row a project first"*) true ;; *) false ;; esac && ok "$label: refused, nothing written" || bad "$label: rc=$rc $out"
}
mk thrw 33333333-0000-4000-8000-000000000001
sessions_set thrw throwaway=1 >/dev/null 2>&1
[ "$(q thrw throwaway)" = '"1"' ] || bad "no throwaway tag to start from"
mk lead 33333333-0000-4000-8000-000000000003
mk worker 33333333-0000-4000-8000-000000000004
mk stray 33333333-0000-4000-8000-000000000005
mk chat 33333333-0000-4000-8000-000000000006
refused "a name no roster lists, back" stray --role back
refused "a name no roster lists, front" stray --role front
refused "a project's agent with --project forgotten" worker --role back
refused "a listed back agent as front" thrw --role front
refused "a listed front agent as back" lead --role back
cp "$REG" "$HOME/reg.before"; tag thrw --role back --dry-run
[ "$rc" = 0 ] && cmp -s "$REG" "$HOME/reg.before" && ok "--dry-run writes nothing" || bad "dry run: rc=$rc $out"
tag thrw --role back
[ "$rc" = 0 ] && [ "$(q thrw role)" = '"back"' ] && [ "$(q thrw project)" = null ] && ok "a listed back agent: set, still no project" || bad "--role back: rc=$rc $out"
[ "$(q thrw throwaway)" = null ] && ok "the throwaway tag ended" || bad "throwaway: $(q thrw throwaway)"
python3 "$LIB_SESSIONS_PY" back-agent thrw --file "$REG" >/dev/null 2>&1 && ok "a back agent of no project is a back agent" || bad "back-agent refused thrw"
SALA_CHAT_SESSION=chat tag lead --role front
[ "$rc" = 0 ] && [ "$(q lead role)" = '"front"' ] && ok "the board's own front takes front while another session is the chat" || bad "board front: rc=$rc $out"
SALA_CHAT_SESSION=chat tag chat --role front
[ "$rc" = 0 ] && [ "$(q chat role)" = '"front"' ] && ok "the chat session takes front without a roster entry" || bad "chat: rc=$rc $out"
mkdir -p "$HOME/.config/stackshot"; printf '[boards.other]\nurl = "http://127.0.0.1:1"\n' > "$HOME/.config/stackshot/boards.toml"
cat > "$HOME/other.py" <<'PY'
import datetime, json
print(json.dumps({"schema": 1, "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "board": "other", "projects": {},
                  "agents": {"far": {"board": "other", "front": True, "projects": []}}}))
PY
mk far 33333333-0000-4000-8000-000000000007
SALA_CHAT_SESSION=chat SALA_STACKSHOT_CLIENT="$HOME/other.py" tag far --role front
[ "$rc" = 0 ] && [ "$(q far role)" = '"front"' ] && ok "another board's front of no project takes front" || bad "other board: rc=$rc $out"

echo "== a role with a project still works"
out=$("$SALA" sessions tag thrw --project projects/general --role back 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(q thrw role)" = '"back"' ] && [ "$(q thrw project)" = '"projects/general"' ] && ok "--project and --role in one command" || bad "both: rc=$rc $out"
mk plain 33333333-0000-4000-8000-000000000002
out=$("$SALA" sessions tag plain --project projects/general 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(q plain project)" = '"projects/general"' ] && [ "$(q plain role)" = null ] && ok "--project alone still works" || bad "project alone: rc=$rc $out"
out=$("$SALA" sessions tag plain --role front 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(q plain role)" = '"front"' ] && ok "a role on a row that has a project already: set" || bad "role after project: rc=$rc $out"
out=$("$SALA" sessions tag thrw --role front 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(q thrw role)" = '"front"' ] && ok "a row with project and role can change its role" || bad "retag: rc=$rc $out"

[ "$fail" = 0 ] && echo "PASS" || { echo "FAIL"; exit 1; }
