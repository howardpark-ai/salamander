#!/usr/bin/env bash
# The MODEL column of `sala sessions` shows the model a session RUNS (message.model of the newest assistant turn in the tail of its transcript, the place the
# CLI itself records it), not only the model sala last asked for. Where the two differ the recorded one stays beside it, `model-a (recorded model-b)`; where the
# running one cannot be read (no transcript, no turn yet) the recorded one is shown marked `(recorded, running unknown)`. A family word recorded (opus) agrees
# with a running full id (claude-opus-…). Synthetic notices, API errors and a skill's own turn are not the session's model; only the tail of a big file is read.
# Names, conversation ids and model ids are invented. A sandbox HOME; no tmux server, no claude.
# Usage: bash tests/sessions-runmodel.sh   (exit 0 = pass)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # ok/bad
lib_r common.sh; export LIB_COMMON=$LIB_FILE
fail=0
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null
exec 7< "$HOME"; flock -n 7 || true   # the temp folder is locked while the suite runs (systemd-tmpfiles ageing honours it)
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects/demo" "$HOME/.local/share/tmux/resurrect"
export SALA_AUTO_UPDATE=off SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_LEDGER_CALLER=runmodel-test
SALA="$ROOT/bin/salamander"; SOCK="sala-runmodel-$$"
export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"   # no server runs on it
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux   # never the real server
cleanup() { tmux_socket_rm; rm -rf "$HOME" 2>/dev/null; true; }; trap cleanup EXIT
. "$LIB_COMMON"
T="$HOME/.claude/projects/demo"
mk() {  # <name> <conversation id> <recorded model> — a live row with a model of its own
    ledger_write add "$1" "$2" "$1" "$HOME/$1" >/dev/null 2>&1
    sessions_py set "$1" "model=$3" >/dev/null 2>&1
}
turn() { printf '{"type":"assistant","message":{"model":"%s","content":[]}%s}\n' "$2" "${3:-}" >> "$T/$1.jsonl"; }   # <conversation id> <model> [extra json fields]

mk demo-same  conv-same-0001 model-a
mk demo-moved conv-move-0002 model-b
mk demo-nores conv-none-0003 model-b
mk demo-fam   conv-fam0-0004 opus
mk demo-synth conv-synt-0005 model-b
turn conv-same-0001 model-a
turn conv-move-0002 model-a
turn conv-fam0-0004 claude-opus-9
turn conv-synt-0005 model-a
turn conv-synt-0005 "<synthetic>"
: > "$T/conv-none-0003.jsonl"   # a transcript with no assistant turn yet

OUT=$("$SALA" sessions --full 2>&1)
printf '%s\n' "$OUT" | sed 's/^/    /'
has() { case "$1" in *"$2"*) return 0;; esac; return 1; }
row() { printf '%s\n' "$OUT" | grep -E " $1 " ; }
has "$(row demo-moved)" "model-a (recorded model-b)" && ok "a session running model-a that was asked for model-b shows both" || bad "moved: $(row demo-moved)"
has "$(row demo-same)" " model-a " && ! has "$(row demo-same)" "recorded" && ok "running what was asked: one value, no marker" || bad "same: $(row demo-same)"
has "$(row demo-nores)" "model-b (recorded, running unknown)" && ok "no turn to read: the recorded model, marked as unknown running" || bad "nores: $(row demo-nores)"
has "$(row demo-fam)" "claude-opus-9" && ! has "$(row demo-fam)" "recorded" && ok "a recorded family word agrees with the running full id" || bad "fam: $(row demo-fam)"
has "$(row demo-synth)" "model-a (recorded model-b)" && ok "a synthetic notice is not the session's model" || bad "synth: $(row demo-synth)"

echo "== only the tail of a big transcript is read"
mk demo-big conv-bigg-0006 model-b
python3 -c 'import json,sys; [sys.stdout.write(json.dumps({"type": "user", "message": {"model": "model-b"}, "pad": "x" * 1000}) + "\n") for _ in range(3000)]' > "$T/conv-bigg-0006.jsonl"   # 3 MB of older turns
turn conv-bigg-0006 model-a
OUT=$(timeout 20 "$SALA" sessions --full 2>&1)
has "$(row demo-big)" "model-a (recorded model-b)" && ok "a 3 MB transcript: the newest turn found from its tail" || bad "big: $(row demo-big)"

echo "== --json is the row as stored"
out=$("$SALA" sessions --json 2>&1)
printf '%s' "$out" | python3 -c 'import json,sys; d={r["name"]:r.get("model") for r in json.load(sys.stdin)["sessions"]}; sys.exit(0 if d["demo-moved"]=="model-b" else 1)' \
    && ok "--json keeps the recorded model alone" || bad "json: $out"

[ "$fail" = 0 ] && echo "PASS" || { echo "FAIL"; exit 1; }
