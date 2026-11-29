#!/usr/bin/env bash
# `sala sessions tag --role` on a row with no project (a throwaway): refused with a one-line message that says to give the row a
# project first, and nothing is written. A role that comes with a project (the same command, or a project already on the row) still
# works, `--project` alone still works, and a row that already has project and role can change its role. On the old code the bare role
# was written, and the row then looked like a project agent. A sandbox HOME and state dir; no tmux server, no claude.
# Usage: bash tests/sessions-tagrole.sh   (exit 0 = pass)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # ok/bad
fail=0
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects" "$HOME/.local/share/tmux/resurrect"
export SALA_AUTO_UPDATE=off SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_LEDGER_CALLER=tagrole-test
SALA="$ROOT/bin/salamander"; SOCK="sala-tagrole-$$"
export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"   # no server runs on it
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux   # never the real server
cleanup() { tmux_socket_rm; rm -rf "$HOME" 2>/dev/null; true; }; trap cleanup EXIT
. "$ROOT/lib/common.sh"; REG="$SALA_SESSIONS_FILE"
cat > "$HOME/regq.py" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
c = [r for r in d["sessions"].values() if r["name"] == sys.argv[2]]
print(json.dumps(c[-1].get(sys.argv[3]) if c else "<none>"))
PY
q() { python3 "$HOME/regq.py" "$REG" "$@"; }   # q <name> <field>
mk() { ledger_write add "$1" "$2" "$1" "$HOME/$1" >/dev/null 2>&1; }

echo "== tag --role on a row with no project"
mk thrw 33333333-0000-4000-8000-000000000001
cp "$REG" "$HOME/reg.before"
for r in front back; do
    out=$("$SALA" sessions tag thrw --role $r 2>&1); rc=$?
    [ "$rc" != 0 ] && [ "$(echo "$out" | wc -l)" = 1 ] && echo "$out" | grep -q "give the row a project first" \
        && ok "--role $r on a no-project row: refused, one line ($out)" || bad "--role $r: rc=$rc $out"
done
[ "$(q thrw role)" = null ] && [ "$(q thrw project)" = null ] && cmp -s "$REG" "$HOME/reg.before" && ok "nothing written: role and project stay empty, the file is byte-identical" || bad "row changed: $(q thrw role) $(q thrw project)"
out=$("$SALA" sessions tag thrw --role front --dry-run 2>&1); rc=$?
[ "$rc" != 0 ] && cmp -s "$REG" "$HOME/reg.before" && ok "--dry-run refuses too" || bad "dry run: rc=$rc $out"
out=$("$SALA" sessions tag thrw --role front --surface slack 2>&1); rc=$?
[ "$rc" != 0 ] && [ "$(q thrw role)" = null ] && ok "--role front --surface slack on a no-project row: refused" || bad "slack: rc=$rc $out"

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
