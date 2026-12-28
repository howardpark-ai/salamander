#!/usr/bin/env bash
# The PROJECT column of `sala sessions`: a row keeps the project key it was tagged with, even after the project record moved the page (the key left the
# record, or its project was archived), so the listing showed a key the record no longer has. The text listing now follows the project record for such a
# row: when the row's key is not a live project of the record and the record lists the session on exactly one live project, that project is shown. A row
# whose key is live, a session the record places nowhere, a stale record and --json (the row as stored) are unchanged. Names are invented (project
# demo-a, owner Rowan). A sandbox HOME and state dir; no tmux server, no claude.
# Usage: bash tests/sessions-projectcol.sh   (exit 0 = pass)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # ok/bad
lib_r common.sh; export LIB_COMMON=$LIB_FILE
fail=0
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects" "$HOME/.local/share/tmux/resurrect"
export SALA_AUTO_UPDATE=off SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_LEDGER_CALLER=projectcol-test
SALA="$ROOT/bin/salamander"; SOCK="sala-projectcol-$$"
export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"   # no server runs on it
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux   # never the real server
cleanup() { tmux_socket_rm; rm -rf "$HOME" 2>/dev/null; true; }; trap cleanup EXIT
. "$LIB_COMMON"
mk() { ledger_write add "$1" "$2" "$1" "$HOME/$1" >/dev/null 2>&1; }
col() { printf '%s\n' "$OUT" | awk -v n="$1" '$2 == n {print $6}'; }   # the PROJECT cell of a row (ID NAME STATE LANE MODEL PROJECT ...)

mk rowan-front   44444444-0000-4000-8000-000000000001
mk rowan-builder 44444444-0000-4000-8000-000000000002
mk rowan-live    44444444-0000-4000-8000-000000000003
mk rowan-nowhere 44444444-0000-4000-8000-000000000004
"$SALA" sessions tag rowan-front --project projects/old-demo --role front >/dev/null 2>&1
"$SALA" sessions tag rowan-builder --project infra/demo-a --role back >/dev/null 2>&1
"$SALA" sessions tag rowan-live --project projects/demo-b --role back >/dev/null 2>&1
"$SALA" sessions tag rowan-nowhere --project projects/old-demo --role back >/dev/null 2>&1

rec() {  # writes a fresh (or, with an argument, hour-old) project record
    python3 - "$SALA_PROJECT_RECORD" "${1:-0}" <<'PY'
import datetime, json, sys
now = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=int(sys.argv[2]))
ag = lambda front: {"front": front, "mandate_line": "x"}
d = {"schema": 1, "generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "by_key": {"projects/demo-a": "demo-id-1", "projects/demo-b": "demo-id-2"}, "projects": {
    "demo-id-1": {"key": "projects/demo-a", "retired": False, "agents": {"rowan-front": ag(True), "rowan-builder": ag(False)}},
    "demo-id-2": {"key": "projects/demo-b", "retired": False, "agents": {"rowan-live": ag(False)}},
    "demo-id-3": {"key": "projects/old-demo", "retired": True, "agents": {}}}}
json.dump(d, open(sys.argv[1], "w"))
PY
}
export SALA_PROJECT_RECORD="$HOME/projects.json"

echo "== a fresh record: a row whose key the record no longer has shows the project the record lists it on"
rec; OUT=$("$SALA" sessions 2>&1)
[ "$(col rowan-front)" = projects/demo-a ] && ok "a front agent tagged with a page key that was moved shows projects/demo-a" || { echo "$OUT" | sed 's/^/    /'; bad "front: '$(col rowan-front)'"; }
[ "$(col rowan-builder)" = projects/demo-a ] && ok "a builder tagged with an archived key shows projects/demo-a" || bad "builder: '$(col rowan-builder)'"
[ "$(col rowan-live)" = projects/demo-b ] && ok "a row whose key is live keeps it" || bad "live: '$(col rowan-live)'"
[ "$(col rowan-nowhere)" = projects/old-demo ] && ok "a session the record lists nowhere keeps its row's value" || bad "nowhere: '$(col rowan-nowhere)'"

echo "== no usable record, and --json"
rec 3600; OUT=$("$SALA" sessions 2>&1)
[ "$(col rowan-front)" = projects/old-demo ] && ok "a stale record changes nothing: the registry's own value" || bad "stale: '$(col rowan-front)'"
rec; out=$("$SALA" sessions --json 2>&1)
printf '%s' "$out" | python3 -c 'import json,sys; d={r["name"]:r.get("project") for r in json.load(sys.stdin)["sessions"]}; sys.exit(0 if d["rowan-front"]=="projects/old-demo" and d["rowan-builder"]=="infra/demo-a" else 1)' \
    && ok "--json is the row as stored" || bad "json: $out"

[ "$fail" = 0 ] && echo "PASS" || { echo "FAIL"; exit 1; }
