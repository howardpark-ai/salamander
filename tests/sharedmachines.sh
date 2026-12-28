#!/usr/bin/env bash
# One sala on two machines, the CLI lists (SALA_SHARED_MACHINES): `sala sessions` and `sala spawn --list` show the other machine's sessions beside this
# one's, each with its machine, from <SALA_HEARTBEAT_STATE_DIR>/<letter>/session-registry.json; `sala spawn` and `sala rename` refuse a name a live session
# holds there. With the setting empty the lists are what they were. Names are invented (machines alpha-box and beta-box). A sandbox HOME and state dir;
# a private tmux socket with no server, no claude.
# Usage: bash tests/sharedmachines.sh   (exit 0 = pass)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_SHARED_MACHINES SALA_HEARTBEAT_STATE_DIR
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # ok/bad
lib_r common.sh; export LIB_COMMON=$LIB_FILE
fail=0
HOME=$(mktemp -d); export HOME SALA_CONFIG=/dev/null
exec 9< "$HOME"; command -v flock >/dev/null 2>&1 && flock -n 9   # held while the suite runs, so tmpfiles ageing leaves it
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects" "$HOME/.local/share/tmux/resurrect"
export SALA_AUTO_UPDATE=off SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_LEDGER_CALLER=sharedmachines-test SALA_TZ=Asia/Seoul
SALA="$ROOT/bin/salamander"; SOCK="sala-shared-$$"
export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"   # no server runs on it
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux   # never the real server
cleanup() { tmux_socket_rm; rm -rf "$HOME" 2>/dev/null; true; }; trap cleanup EXIT
printf '#!/bin/sh\nexit 0\n' > "$HOME/claude"; chmod +x "$HOME/claude"; export SALA_CLAUDE="$HOME/claude"
. "$LIB_COMMON"

export SALA_FLEET_NAMES="$HOME/fleet-names.tsv"
printf 'here.example\talpha-box\ta\nthere.example\tbeta-box\tb\n' > "$SALA_FLEET_NAMES"
export SALA_HEARTBEAT_LETTER=a
STORE="$HOME/fleet"; mkdir -p "$STORE/a" "$STORE/b"
ledger_write add demo-here 55555555-0000-4000-8000-000000000001 demo-here "$HOME/x" >/dev/null 2>&1
ledger_write add demo-plain 55555555-0000-4000-8000-000000000002 demo-plain "$HOME/x" >/dev/null 2>&1
"$SALA" sessions tag demo-here --project projects/demo --role back >/dev/null 2>&1

peer() {  # <letter> : the other machine's published registry
    python3 - "$STORE/$1/session-registry.json" "$1" <<'PY'
import json, sys
def row(i, name, state="live", **kw):
    r = {"id": i, "name": name, "aliases": [], "project": "projects/demo", "project_key": "projects/demo", "role": "back", "lane": None, "model": None,
         "effort": None, "pane": name, "cwd": "/x", "state": state, "created": "2026-01-05T00:00:00Z", "retired_at": None, "transcripts": []}
    r.update(kw); return r
rows = [row("r1", "demo-there"), row("r2", "demo-asleep", sleeping="2026-01-05T01:00:00Z"), row("r3", "demo-gone", "retired")]
json.dump({"schema": 1, "machine": sys.argv[2], "written": "2026-01-05T11:00:00Z", "sessions": {r["id"]: r for r in rows}}, open(sys.argv[1], "w"))
PY
}
peer b
peer a   # this machine's own published file: never listed a second time

echo "== the setting empty: the lists are what they were"
BASE_TEXT=$("$SALA" sessions 2>&1); BASE_JSON=$("$SALA" sessions --json 2>&1); BASE_LIST=$("$SALA" spawn --list 2>&1)
OUT=$(SALA_HEARTBEAT_STATE_DIR="$STORE" "$SALA" sessions 2>&1)
[ "$OUT" = "$BASE_TEXT" ] && ! grep -q 'demo-there\|MACHINE' <<< "$OUT" && ok "sessions prints no machine column and no other machine's row" || bad "off, sessions: $OUT"
OUT=$(SALA_HEARTBEAT_STATE_DIR="$STORE" SALA_SHARED_MACHINES="a" "$SALA" sessions 2>&1)
[ "$OUT" = "$BASE_TEXT" ] && ok "a setting that names this machine alone changes nothing" || bad "only self: $OUT"

export SALA_HEARTBEAT_STATE_DIR="$STORE" SALA_SHARED_MACHINES="a b"
echo "== one list, each with its machine"
OUT=$("$SALA" sessions 2>&1)
col() { awk -v n="$1" '$2 == n {print $3}' <<< "$OUT"; }
[ "$(col demo-here)" = alpha-box ] && [ "$(col demo-there)" = beta-box ] && ok "each row names its machine" || bad "rows: $OUT"
[ "$(awk '$1 != "sleeping:" && ($2 == "demo-there" || $2 == "demo-asleep")' <<< "$OUT" | wc -l)" -eq 2 ] && ok "this machine's own published file is not listed again" || bad "duplicates: $OUT"
awk '$2 == "demo-asleep" {print $4}' <<< "$OUT" | grep -qx sleeping && grep -q '^sleeping: demo-asleep on beta-box since ' <<< "$OUT" && ok "a sleeper of the other machine shows as sleeping there" || bad "sleeper: $OUT"
grep -q '^plain on alpha-box .*: demo-plain$' <<< "$OUT" && ok "a plain row is folded under its machine" || bad "plain: $OUT"
grep -q 'demo-gone' <<< "$OUT" && bad "a retired row shows without --all: $OUT" || ok "a retired row of the other machine needs --all"
"$SALA" sessions --all 2>&1 | grep -q ' demo-gone ' && ok "--all lists it" || bad "--all misses demo-gone"
grep -q '^beta-box: 2 live, list written Mon Jan 5th 20:00 KST$' <<< "$OUT" && ok "the other machine's list says when it was written" || bad "as of: $OUT"
OUT=$("$SALA" sessions --json 2>&1)
printf '%s' "$OUT" | python3 -c 'import json,sys; d={r["name"]:r.get("machine") for r in json.load(sys.stdin)["sessions"]}; sys.exit(0 if d=={"demo-here":"a","demo-plain":"a","demo-there":"b","demo-asleep":"b"} else 1)' \
    && ok "--json carries the machine letter on every row" || bad "json: $OUT"
OUT=$("$SALA" spawn --list 2>&1)
grep -q '^demo-there  *-  *on beta-box (list written 20:00 KST Mon Jan 5th)$' <<< "$OUT" && ok "spawn --list shows the other machine's session" || bad "spawn --list: $OUT"
[ -z "$(awk 'NR>1 && $2 ~ /^[0-9]/ {print $1}' <<< "$OUT")" ] && ok "no line of another machine reads as a pane with a version here (update and recycle parse it)" || bad "version column: $OUT"
echo "== the session linker of dm and the briefing posts"
linked() { ( . "$ROOT/contrib/briefing/lib.sh"; BRIEFING_REGISTRY_CMD="$1" BRIEFING_SPAWN_LIST_CMD="$SALA spawn --list" briefing_sessions ) | awk 'NR>0 && $1 != "NAME" && $1 != "?" {print $1}' | sort | tr '\n' ' '; }
N=$(linked "$SALA sessions --json")
[ "$N" = "demo-here demo-plain " ] && ok "it links this machine's sessions only (another machine's has no page here)" || bad "linker: $N"
N=$(linked false)
grep -qwE "the|demo-there|demo-asleep" <<< "$N" && bad "the --list fallback reads another machine or a heading: $N" || ok "the --list fallback stops before the other machines"
grep -q 'demo-gone' <<< "$OUT" && bad "spawn --list names a retired row: $OUT" || ok "spawn --list leaves retired rows out"

echo "== unique names"
OUT=$("$SALA" spawn demo-there --dry-run 2>&1); RC=$?
[ "$RC" != 0 ] && grep -q "'demo-there' is already the name of a live session on beta-box" <<< "$OUT" && ok "spawn refuses a name held on the other machine" || bad "spawn: rc=$RC $OUT"
OUT=$("$SALA" spawn demo-gone --dry-run 2>&1); RC=$?
grep -q 'already the name' <<< "$OUT" && bad "a retired name is refused: $OUT" || ok "a retired name of the other machine is free"
OUT=$("$SALA" rename demo-here demo-asleep --dry-run 2>&1); RC=$?
[ "$RC" != 0 ] && grep -q "'demo-asleep' is already the name of a live session on beta-box" <<< "$OUT" && ok "rename refuses it too" || bad "rename: rc=$RC $OUT"
OUT=$(SALA_SHARED_MACHINES="" "$SALA" spawn demo-there --dry-run 2>&1)
grep -q 'already the name' <<< "$OUT" && bad "the setting empty still refuses: $OUT" || ok "with the setting empty the name is free"

echo "== a list that cannot be read is said, never taken as empty"
rm -f "$STORE/b/session-registry.json"
OUT=$("$SALA" sessions 2>&1)
grep -q '^beta-box: no session list here ' <<< "$OUT" && ok "sessions says the list is missing" || bad "missing: $OUT"
printf 'not json' > "$STORE/b/session-registry.json"
OUT=$("$SALA" spawn demo-new --dry-run 2>&1)
grep -q "names on beta-box are not checked" <<< "$OUT" && ok "spawn says it could not check the other machine's names" || bad "unchecked: $OUT"

[ "$fail" = 0 ] && echo "PASS" || { echo "FAIL"; exit 1; }
