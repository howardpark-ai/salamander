#!/usr/bin/env bash
# tests/heartbeat-prune.sh — the heartbeat prunes the records of a retired machine (lib/heartbeat.sh "RETIRED MACHINES", docs/heartbeat-store.md).
# A letter the fleet names file marks retired (`# <letter> = <name>, retired ...`, read by lib/machines.py) keeps no folder in the live store:
# the heartbeat removes <live store>/<letter>/ and logs one line on stderr; a live letter's folder stays; a second run changes nothing and logs nothing;
# this box's own letter is never removed, even when the names file marks it retired. What is checked:
#  - a retired letter's folder (machine.json, sessions.json, session-registry.json) is gone after one run, with the one line "pruned records of retired machine <letter>";
#  - a live letter's folder and its files are byte for byte as they were; so is a folder of a letter the names file does not know;
#  - a second run removes nothing and prints no prune line; a retired letter with no folder prints none either;
#  - this box's own letter, marked retired in the names file, keeps its folder (and the heartbeat still writes it);
#  - --dry-run removes nothing; a letter that a live row of the names file also holds is not removed;
#  - a live row and a retired comment that name the SAME machine: the row's letter is live, its folder is kept, no prune line, and the fleet sweep still lists the host.
# SAFETY: HOME and every file are in a mktemp -d held with flock and removed on exit, pass or fail; no tmux, no claude, no network, no fleet hosts; nothing is killed;
# no git user key is set (SALA_HEARTBEAT_GIT=off, no repository).
# Usage: bash tests/heartbeat-prune.sh   (exit 0 = pass)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_MASTER SALA_SLEEP_DIR SALA_FLEET_HOSTS SALA_SESSIONS_FILE SALA_SIDECAR SALA_STATE_DIR SALA_SESSION_URL SALA_AGENT_STATE SALA_AGENT_STATE_POST_CMD \
      SALA_MACHINES_POST SALA_MACHINES_POST_CMD SALA_STACKSHOT_CHECKOUT SALA_STACKSHOT_CLIENT SALA_STACKSHOT_DIR SALA_FLEET_NAMES SALA_MACHINE_FOLLOW_MACHINES \
      SALA_HEARTBEAT_STATE_DIR SALA_HEARTBEAT_REPO SALA_HEARTBEAT_DIR SALA_HEARTBEAT_LETTER STACKSHOT_CLIENT_PASS
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
T=""
cleanup() { [ -z "$T" ] || { exec 8<&-; rm -rf "$T" 2>/dev/null; }; true; }; trap cleanup EXIT   # set before the folder exists
T=$(mktemp -d "${TMPDIR:-/tmp}/s2hbprune-XXXXXX")
exec 8< "$T"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
case "$T" in /tmp/*|"${TMPDIR:-/tmp}"/*) ;; *) echo "heartbeat-prune: the temporary folder is not under the temporary directory ($T) - refusing to run"; exit 1 ;; esac
export HOME=$T/home SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC XDG_RUNTIME_DIR=$T/run TMUX_TMPDIR=$T/tmux SALA_AUTO_UPDATE=off PYTHONDONTWRITEBYTECODE=1 SALA_STACKSHOT_PASS=off
mkdir -p "$HOME/.claude/sessions" "$XDG_RUNTIME_DIR" "$TMUX_TMPDIR"
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT"
SALA="$ROOT/bin/salamander"
fail=0
ok() { echo "  ok   $*"; }
bad() { echo "  FAIL $*"; fail=1; }
has() { case "$1" in *"$2"*) return 0 ;; *) return 1 ;; esac; }

LIVE=$T/store; NAMES=$T/fleet-names.tsv
printf '%s\t%s\t%s\n' alpha-os example-alpha a beta-os example-beta b > "$NAMES"
echo '# d = example-delta, retired (gone for good)' >> "$NAMES"
echo '# q = example-self, retired (the box running this test, marked by mistake)' >> "$NAMES"
echo '# b = example-old-beta, retired (a letter a live row also holds)' >> "$NAMES"
printf '%s\t%s\t%s\n' gamma-os example-gamma e >> "$NAMES"
echo '# e = example-gamma, retired (the same machine as the live row above)' >> "$NAMES"
mkfolder() { mkdir -p "$LIVE/$1"; for f in machine.json sessions.json session-registry.json; do echo "{\"letter\":\"$1\"}" > "$LIVE/$1/$f"; done; }
for L in a b d q z; do mkfolder "$L"; done   # a, b live; d retired; q this box's own; z unknown to the names file
hb() {   # hb [args] → output (stdout and stderr)
    env SALA_HEARTBEAT_STATE_DIR="$LIVE" SALA_HEARTBEAT_GIT=off SALA_HEARTBEAT_LETTER=q SALA_HEARTBEAT_NAME=sbox SALA_SESSIONS=write SALA_AGENT_STATE=off SALA_MACHINES_POST=off \
        SALA_FLEET_NAMES="$NAMES" "$SALA" heartbeat "$@" 2>&1
}
snap() { (cd "$LIVE" && for L in "$@"; do for f in "$L"/*; do [ -e "$f" ] && { echo "$f"; cat "$f"; }; done; done); }
LINE="pruned records of retired machine"

echo "== dry run: nothing removed"
out=$(hb --dry-run 2>&1); rc=$?
[ "$rc" = 0 ] && [ -d "$LIVE/d" ] && ! has "$out" "$LINE" && ok "--dry-run: the retired folder stays, no prune line" || bad "dry run: rc=$rc $out"

echo "== the first run"
keep=$(snap a z)
out=$(hb); rc=$?
[ "$rc" = 0 ] && ok "heartbeat exits 0" || bad "rc=$rc $out"
[ ! -e "$LIVE/d" ] && ok "the retired letter's folder is gone" || bad "d still there"
has "$out" "$LINE d" && [ "$(printf '%s\n' "$out" | grep -c "$LINE")" = 1 ] && ok "one line: $LINE d" || bad "prune lines: $out"
[ "$(snap a z)" = "$keep" ] && ok "a live letter's folder and an unknown letter's folder are byte for byte as they were" || bad "live folder changed"
[ -s "$LIVE/q/machine.json" ] && ok "this box's own letter keeps its folder (marked retired in the names file)" || bad "own folder gone"
[ -e "$LIVE/b/machine.json" ] && ok "a letter a live row also holds is kept" || bad "b removed"
! has "$out" "$LINE q" && ! has "$out" "$LINE b" && ok "no line for the own letter or the shared one" || bad "wrong line: $out"

echo "== the second run: nothing changes"
before=$(snap a b z)
out=$(hb); rc=$?
[ "$rc" = 0 ] && ! has "$out" "$LINE" && ok "no prune line (silent)" || bad "second run: rc=$rc $out"
[ "$(snap a b z)" = "$before" ] && [ ! -e "$LIVE/d" ] && ok "the store is byte for byte as after the first run" || bad "second run changed the store"

echo "== a retired letter that comes back to disk is pruned again"
mkfolder d
out=$(hb)
[ ! -e "$LIVE/d" ] && has "$out" "$LINE d" && ok "pruned again, one line" || bad "not pruned again: $out"

echo "== a live row and a retired comment naming the same machine: the letter stays live"
mkfolder e
mkdir -p "$T/bin"; printf '#!/bin/sh\nexit 255\n' > "$T/bin/ssh"; chmod +x "$T/bin/ssh"   # a host that does not answer: no network
out=$(PATH="$T/bin:$PATH" SALA_FLEET_HOSTS=example-gamma hb); rc=$?
[ "$rc" = 0 ] && [ -e "$LIVE/e/machine.json" ] && ok "the folder of a letter a live row holds is kept although a comment retires the same name" || bad "e removed: rc=$rc $out"
! has "$out" "$LINE e" && ok "no prune line for it" || bad "prune line for e: $out"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d["fleet_ssh"].get("example-gamma",{}).get("letter")=="e" else 1)' "$LIVE/q/machine.json" \
    && ok "the fleet sweep still lists that host under its letter" || bad "the sweep skipped the live host: $(cat "$LIVE/q/machine.json")"

[ "$fail" = 0 ] && echo "heartbeat-prune: pass" || echo "heartbeat-prune: FAIL"
exit $fail
