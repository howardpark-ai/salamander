#!/usr/bin/env bash
# tests/fleet-list.sh — the fleet names file as the one machine list: its 4th column (status), 5th column (tags) and a `-` in the letter column
# (lib/machines.py, lib/heartbeat.sh, lib/common.sh `sessions_machine` / `fleet_hosts` / `fleet_host_retired`, lib/update.sh, lib/op.sh; docs/units.md).
# Made-up machines (host-a, host-b ...) in a temporary folder; no real machine, tmux server, network or fleet host (ssh is a stand-in that answers 255).
#  - today's 3-column file (with its `# d = ..., retired` comment): `machines.py list` prints its live machines and no retired one
#  - a file with 4- and 5-column rows, a trailing empty tags field, a `-` letter, an empty letter, a retired status, a retired comment, an unknown status, a sixth column and a
#    row of two columns: statuses, tags, letters and the retired flag as documented; an unknown status is active and said once; a short row is skipped and said once; no crash
#  - `machines.py retired` lists the retired machines' names; `fleet_hosts` and `fleet_host_retired` drop them; `update HOST` of a retired host is refused
#  - `sessions_machine` gives a letter's machine its letter and a letterless one its short hostname (never `-`)
#  - one reader: `sessions_machine`, `fleet_self_row`, `fleet_letter`, the heartbeat's own-row lookup and `machines.py retired` find a row whose cells carry spaces the way
#    `machine_list` does (no parser of the names file outside lib/machines.py)
#  - the heartbeat on a box with no letter or a retired status writes nothing and exits 0; the sweep skips a retired host and a letterless host and creates no `-` folder
# Cleanup: the temporary folder (prefix s2fleetlist-) is held with flock while the suite runs and removed on exit, pass or fail; nothing is killed.
# Usage: bash tests/fleet-list.sh   (exit 0 = pass)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_MASTER SALA_SLEEP_DIR SALA_FLEET_HOSTS SALA_SESSIONS_FILE SALA_SIDECAR SALA_STATE_DIR SALA_SESSION_URL SALA_AGENT_STATE SALA_AGENT_STATE_POST_CMD \
      SALA_MACHINES_POST SALA_MACHINES_POST_CMD SALA_STACKSHOT_CHECKOUT SALA_STACKSHOT_CLIENT SALA_STACKSHOT_DIR SALA_FLEET_NAMES SALA_MACHINE_FOLLOW_MACHINES \
      SALA_HEARTBEAT_STATE_DIR SALA_HEARTBEAT_REPO SALA_HEARTBEAT_DIR SALA_HEARTBEAT_LETTER STACKSHOT_CLIENT_PASS MACHINE_HOLDS_TOML MACHINE_HOLDS_CANDIDATES TNR_CONF
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
lib_r machines.py; export LIB_MACHINES_PY=$LIB_FILE
lib_r machines.py; export LIB_MACHINES_PY_DIR=$LIB_DIR
T=""
cleanup() { [ -z "$T" ] || { exec 8<&-; rm -rf "$T" 2>/dev/null; }; true; }; trap cleanup EXIT   # set before the folder exists
T=$(mktemp -d "${TMPDIR:-/tmp}/s2fleetlist-XXXXXX")
exec 8< "$T"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
case "$T" in /tmp/*|"${TMPDIR:-/tmp}"/*) ;; *) echo "fleet-list: the temporary folder is not under the temporary directory ($T) - refusing to run"; exit 1 ;; esac
export HOME=$T/home SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC XDG_RUNTIME_DIR=$T/run TMUX_TMPDIR=$T/tmux SALA_AUTO_UPDATE=off PYTHONDONTWRITEBYTECODE=1 SALA_STACKSHOT_PASS=off
mkdir -p "$HOME/.claude/sessions" "$XDG_RUNTIME_DIR" "$TMUX_TMPDIR"
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT"
SALA="$ROOT/bin/salamander"
fail=0
ok() { echo "  ok   $*"; }
bad() { echo "  FAIL $*"; fail=1; }
has() { case "$1" in *"$2"*) return 0 ;; *) return 1 ;; esac; }
TAB=$'\t'

OLD=$T/old/fleet-names.tsv; NEW=$T/new/fleet-names.tsv; mkdir -p "$T/old" "$T/new"
# today's file: three columns and a comment for the retired machine
printf '%s\t%s\t%s\n' '# os hostname' 'fleet name' 'board letter' > "$OLD"
printf '%s\t%s\t%s\n' host-a node-a a host-b node-b b HOST-C node-c c >> "$OLD"
echo '# d = node-d, retired (gone for good): the letter stays reserved' >> "$OLD"
# the file the hub owner is moving to: status and tags, a machine with no letter, a retired row
{
    printf '%s\n' '# os hostname	fleet name	board letter	status	tags'
    printf '%s\t%s\t%s\t%s\t%s\n' host-a node-a a active 'ops, gpu'
    printf '%s\t%s\t%s\t%s\t%s\n' host-b node-b b active ''          # a trailing empty tags field
    printf '%s\t%s\t%s\t%s\n' host-c node-c c active                  # four columns
    printf '%s\t%s\t%s\t%s\t%s\n' host-n node-n n active '-'          # `-` is no tags
    printf '%s\t%s\t%s\t%s\t%s\n' host-m node-m m active 'ops,-,gpu'  # a `-` item in a list is dropped
    printf '%s\t%s\t%s\t%s\t%s\n' host-g node-g - active 'laptop'    # no board letter
    printf '%s\t%s\t%s\t%s\n' host-h node-h '' active                 # an empty letter is the same
    printf '%s\t%s\t%s\t%s\t%s\n' host-r node-r r retired 'old'      # retired by its status
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' host-w node-w w weird 'x,,y' 'a sixth column'   # unknown status; the sixth column is ignored
    printf '%s\t%s\n' host-s only-two                                 # fewer than three columns
    echo '# d = node-d, retired (gone for good)'
} > "$NEW"

echo "== today's file: the table has the live machines and no retired one"
GOLD=$(printf '%s\n' \
'NAME    LETTER  HOSTNAME  SSH  ROLES  FROM' \
'node-a  a       host-a    -    -      fleet-names.tsv' \
'node-b  b       host-b    -    -      fleet-names.tsv' \
'node-c  c       HOST-C    -    -      fleet-names.tsv' \
'not read: candidates.conf, fleet.conf, machine-holds.toml, machines.toml')
got=$(SALA_FLEET_NAMES="$OLD" python3 "$LIB_MACHINES_PY" list 2>"$T/err1")
[ "$got" = "$GOLD" ] && ok "machines.py list on the 3-column file prints the live machines only" || bad "table differs: $got"
got=$(SALA_FLEET_NAMES="$OLD" "$SALA" machines 2>&1)
[ "$got" = "$GOLD" ] && ok "sala machines prints the same" || bad "sala machines differs: $got"
[ ! -s "$T/err1" ] && ok "nothing on stderr for today's file" || bad "stderr: $(cat "$T/err1")"

echo "== the 4-5 column file: statuses, tags, letters"
SALA_FLEET_NAMES="$NEW" python3 -I - "$LIB_MACHINES_PY_DIR" "$NEW" <<'PY' 2>"$T/err2" && ok "entries: letters, retired flags, tags, order, keys" || bad "entries wrong (see above)"
import sys
sys.path.insert(0, sys.argv[1])
import machines
ms = machines.machine_list(sys.argv[2], None)
by = {m["name"]: m for m in ms}
def need(c, msg):
    if not c:
        print("   ", msg, [(m["name"], m["letter"], m["retired"], m["tags"]) for m in ms]); sys.exit(1)
need(list(by) == ["node-a", "node-b", "node-c", "node-n", "node-m", "node-g", "node-h", "node-w", "node-r", "node-d"], "order: live machines in file order, retired after")
need(all(list(m) == list(machines.KEYS) for m in ms), "every entry has machines.KEYS")
need(by["node-n"]["tags"] == [] and by["node-m"]["tags"] == ["ops", "gpu"], "tags: a lone `-` is none, a `-` item in a list is dropped, the real tags stay")
need(machines.KEYS[-1] == "tags", "tags is the last of KEYS")
need(by["node-a"]["tags"] == ["ops", "gpu"] and by["node-b"]["tags"] == [] and by["node-c"]["tags"] == [], "tags: a list, [] when empty or absent")
need(by["node-g"]["letter"] == "" and by["node-h"]["letter"] == "", "a `-` or empty letter is no letter")
need(by["node-g"]["hostname"] == "host-g" and by["node-g"]["tags"] == ["laptop"] and not by["node-g"]["retired"], "a letterless machine is listed with its hostname, active")
need(by["node-r"]["retired"] and by["node-r"]["letter"] == "r", "status retired marks it retired, letter kept")
need(by["node-d"]["retired"] and by["node-d"]["letter"] == "d", "the comment form still marks retired")
need(not by["node-w"]["retired"] and by["node-w"]["tags"] == ["x", "y"], "an unknown status is active; tags parsed; a sixth column ignored")
need(not any(m["retired"] for n, m in by.items() if n in ("node-a", "node-b", "node-c", "node-g", "node-h")), "active and absent status are active")
need("only-two" not in by and "host-s" not in [m["hostname"] for m in ms], "a two-column row is skipped")
PY
[ "$(grep -c "unknown status" "$T/err2")" = 1 ] && has "$(cat "$T/err2")" "weird" && ok "the unknown status is said once on stderr" || bad "stderr: $(cat "$T/err2")"
[ "$(grep -c "row skipped" "$T/err2")" = 1 ] && ok "the short row is said once on stderr" || bad "stderr: $(cat "$T/err2")"
out=$(SALA_FLEET_NAMES="$NEW" python3 "$LIB_MACHINES_PY" list 2>/dev/null)
has "$out" "node-g  -       host-g" && ! has "$out" "node-r" && ! has "$out" "node-d" && ok "the table shows the letterless machine with - and no retired one" || bad "table: $out"
js=$(SALA_FLEET_NAMES="$NEW" SALA_CLAUDE=/bin/true python3 "$LIB_MACHINES_PY" list --json 2>/dev/null)
printf '%s' "$js" | python3 -I -c 'import json,sys; d=json.load(sys.stdin); m={x["name"]:x for x in d["machines"]}; sys.exit(0 if m["node-a"]["tags"]==["ops","gpu"] and m["node-g"]["letter"]=="" else 1)' \
    && ok "--json carries the tags list" || bad "--json: $js"
out=$(SALA_FLEET_NAMES="$NEW" python3 "$LIB_MACHINES_PY" retired 2>/dev/null)
[ "$out" = "$(printf 'host-r\nnode-r\nnode-d')" ] && ok "machines.py retired lists the retired names" || bad "retired: $out"

echo "== the shell side: fleet_hosts, fleet_host_retired, sessions_machine"
sh_out=$( . "$LIB_COMMON" >/dev/null 2>&1
    export SALA_FLEET_NAMES="$NEW"; _SALA_HN=box-self
    echo "hosts=$(fleet_hosts node-a node-r node-g NODE-D node-self box-self | tr '\n' ' ')"   # this box (box-self) is never in the list
    SALA_FLEET_HOSTS="node-a node-r node-g"; echo "default=$(fleet_hosts | tr '\n' ' ')"
    fleet_host_retired host-r && echo "r-retired"; fleet_host_retired node-a || echo "a-active"
    _SALA_HN=host-g; echo "letterless=$(sessions_machine)"
    _SALA_HN=host-a; echo "lettered=$(sessions_machine)"
    _SALA_HN=host-r; echo "retiredrow=$(sessions_machine)"
    _SALA_HN=host-h; echo "emptyletter=$(sessions_machine)"
    _SALA_HN=host-z; echo "unknown=$(sessions_machine)"
    export SALA_FLEET_NAMES="$OLD"; _SALA_HN=host-b; echo "old=$(sessions_machine)"
    SALA_FLEET_HOSTS="node-a node-d"; echo "oldhosts=$(fleet_hosts | tr '\n' ' ')" )
for want in 'hosts=node-a node-g node-self ' 'default=node-a node-g ' 'r-retired' 'a-active' 'letterless=host-g' 'lettered=a' 'retiredrow=r' 'emptyletter=host-h' 'unknown=host-z' 'old=b' 'oldhosts=node-a '; do
    has "$sh_out" "$want" && ok "$want" || bad "expected '$want' in: $sh_out"
done

echo "== update of a retired host is refused"
out=$(SALA_FLEET_NAMES="$NEW" SALA_FLEET_HOSTS="node-r node-a" "$SALA" update node-r --check 2>&1); rc=$?
[ "$rc" != 0 ] && has "$out" "retired" && ok "update node-r: refused, says retired (rc=$rc)" || bad "update node-r: rc=$rc $out"

echo "== the heartbeat"
LIVE=$T/store; mkdir -p "$LIVE" "$T/bin"; SSHLOG=$T/ssh.log
printf '#!/bin/sh\necho "$*" >> "%s"\nexit 255\n' "$SSHLOG" > "$T/bin/ssh"; chmod +x "$T/bin/ssh"   # no host answers: no network
ME=$(head -1 /proc/sys/kernel/hostname 2>/dev/null || hostname); ME=${ME,,}
hb() {   # hb NAMES [ENV…] → output (stdout and stderr), the heartbeat run for real in the sandbox
    local n=$1; shift
    env PATH="$T/bin:$PATH" SALA_HEARTBEAT_STATE_DIR="$LIVE" SALA_HEARTBEAT_GIT=off SALA_SESSIONS=write SALA_AGENT_STATE=off SALA_MACHINES_POST=off SALA_FLEET_NAMES="$n" "$@" "$SALA" heartbeat 2>&1
}
folders() { (cd "$LIVE" && ls -A | tr '\n' ' '); }
printf '%s\t%s\t%s\t%s\n' "$ME" self-box - active > "$T/self-noletter.tsv"
out=$(hb "$T/self-noletter.tsv"); rc=$?
[ "$rc" = 0 ] && has "$out" "no board letter" && [ -z "$(folders)" ] && ok "this box listed with a - letter: exit 0, says so, no folder in the store" || bad "letterless self: rc=$rc folders=[$(folders)] $out"
printf '%s\t%s\t%s\t%s\n' "$ME" self-box s retired > "$T/self-retired.tsv"
out=$(hb "$T/self-retired.tsv"); rc=$?
[ "$rc" = 0 ] && has "$out" "retired" && [ -z "$(folders)" ] && ok "this box listed retired: exit 0, says so, no folder in the store" || bad "retired self: rc=$rc folders=[$(folders)] $out"
printf '%s\t%s\t%s\t%s\t%s\n' "$ME" self-box s active 'a,b' > "$T/self-ok.tsv"
out=$(hb "$T/self-ok.tsv"); rc=$?
[ "$rc" = 0 ] && [ -s "$LIVE/s/machine.json" ] && ok "this box on a 5-column row with a letter: written under that letter" || bad "5-column self: rc=$rc folders=[$(folders)] $out"
rm -rf "$LIVE"; mkdir -p "$LIVE"

# the sweep: node-a live, node-g no letter, node-r retired; this box (letter q) is not in the file
{ printf '%s\t%s\t%s\t%s\n' host-a node-a a active; printf '%s\t%s\t%s\t%s\t%s\n' host-g node-g - active laptop; printf '%s\t%s\t%s\t%s\n' host-r node-r r retired; } > "$T/sweep.tsv"
mkdir -p "$LIVE/r"; echo '{"letter":"r"}' > "$LIVE/r/machine.json"
: > "$SSHLOG"
out=$(hb "$T/sweep.tsv" SALA_HEARTBEAT_LETTER=q SALA_HEARTBEAT_NAME=sbox SALA_FLEET_HOSTS="node-a node-g node-r"); rc=$?
[ "$rc" = 0 ] && ok "the sweep runs (rc 0)" || bad "sweep: rc=$rc $out"
! grep -q "node-r" "$SSHLOG" && grep -q "node-a" "$SSHLOG" && ok "ssh was tried for the live host and never for the retired one" || bad "ssh log: $(cat "$SSHLOG")"
python3 -I -c 'import json,sys; f=json.load(open(sys.argv[1]))["fleet_ssh"]; sys.exit(0 if list(f)==["node-a"] else 1)' "$LIVE/q/machine.json" \
    && ok "the sweep lists node-a only: not the letterless host, not the retired one" || bad "fleet_ssh: $(cat "$LIVE/q/machine.json")"
[ ! -e "$LIVE/-" ] && [ ! -e "$LIVE/g" ] && ok "no folder named - in the store" || bad "a folder for the letterless host exists: $(folders)"
[ ! -e "$LIVE/r" ] && ok "the retired machine's folder is pruned as before" || bad "r folder stayed"

echo "== one reader: the shell side and the heartbeat read a row the way machine_list does (cells trimmed)"
PAD=$T/padded.tsv
printf ' host-p \t node-p \t p \t active\n' > "$PAD"
sh_out=$( . "$LIB_COMMON" >/dev/null 2>&1; export SALA_FLEET_NAMES="$PAD"; _SALA_HN=host-p; echo "padded=$(sessions_machine)" )
has "$sh_out" "padded=p" && ok "sessions_machine finds a row whose cells carry spaces, as machine_list does" || bad "sessions_machine on a padded row: $sh_out"
rm -rf "$LIVE"; mkdir -p "$LIVE"
printf ' %s \t self-box \t s \t active\n' "$ME" > "$T/self-padded.tsv"
out=$(hb "$T/self-padded.tsv"); rc=$?
[ "$rc" = 0 ] && [ -s "$LIVE/s/machine.json" ] && ok "the heartbeat finds this box's row with spaces in its cells: written under its letter" || bad "padded self: rc=$rc folders=[$(folders)] $out"
sh_out=$( . "$LIB_COMMON" >/dev/null 2>&1; export SALA_FLEET_NAMES="$NEW"
    echo "letter-a=$(fleet_letter node-a)"; echo "letter-g=[$(fleet_letter node-g)]"; echo "letter-none=[$(fleet_letter node-zz)]"
    echo "self-a=$(fleet_self_row HOST-A | tr '\t' '/')"; echo "self-none=[$(fleet_self_row host-zz)]" )
for want in 'letter-a=a' 'letter-g=[]' 'letter-none=[]' 'self-a=node-a/a' 'self-none=[]'; do
    has "$sh_out" "$want" && ok "$want" || bad "expected '$want' in: $sh_out"
done
out=$(SALA_FLEET_NAMES="$PAD" python3 "$LIB_MACHINES_PY" retired 2>&1); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ] && ok "machines.py retired on a padded live row: nothing retired" || bad "retired on padded: rc=$rc $out"

echo "== the word @fleet-names in SALA_FLEET_HOSTS stands for the names file's sala-fleet-host rows (opt-in; unset stays empty)"
TAGS=$T/tags.tsv
{ printf '%s\t%s\t%s\t%s\t%s\n' host-a node-a a active 'ci-runner,sala-fleet-host'
  printf '%s\t%s\t%s\t%s\t%s\n' host-b node-b b retired 'sala-fleet-host'          # tagged but retired: not in the list
  printf '%s\t%s\t%s\t%s\t%s\n' host-c node-c - active 'sala-fleet-host'           # no letter: still a fleet host
  printf '%s\t%s\t%s\t%s\t%s\n' host-d node-d d active 'ci-runner'                 # no fleet tag
  printf '%s\t%s\t%s\t%s\t%s\n' host-s node-s - active -                          # no tags at all
  echo '# e = node-e, retired (gone)'; } > "$TAGS"
out=$(SALA_FLEET_NAMES="$TAGS" python3 "$LIB_MACHINES_PY" fleet-hosts 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$out" = "$(printf 'node-a\nnode-c')" ] && ok "machines.py fleet-hosts: the tagged, not-retired rows in file order (a - letter is fine)" || bad "fleet-hosts: rc=$rc $out"
out=$(SALA_FLEET_NAMES="$OLD" python3 "$LIB_MACHINES_PY" fleet-hosts 2>&1); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ] && ok "a names file with no tags gives no fleet host" || bad "fleet-hosts on an untagged file: rc=$rc $out"
out=$(SALA_FLEET_NAMES="$T/none.tsv" python3 "$LIB_MACHINES_PY" fleet-hosts 2>&1); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ] && ok "no names file gives no fleet host" || bad "fleet-hosts, no file: rc=$rc $out"
sh_out=$( unset SALA_FLEET_HOSTS; SALA_FLEET_NAMES="$TAGS" bash -c '. "$1/lib/common.sh" >/dev/null 2>&1; echo "unset=[$SALA_FLEET_HOSTS]"' _ "$ROOT"
    SALA_FLEET_HOSTS="" SALA_FLEET_NAMES="$TAGS" bash -c '. "$1/lib/common.sh" >/dev/null 2>&1; echo "empty=[$SALA_FLEET_HOSTS]"' _ "$ROOT"
    SALA_FLEET_HOSTS="own-1 own-2" SALA_FLEET_NAMES="$TAGS" bash -c '. "$1/lib/common.sh" >/dev/null 2>&1; echo "own=[$SALA_FLEET_HOSTS]"' _ "$ROOT"
    SALA_FLEET_NAMES="$OLD" bash -c '. "$1/lib/common.sh" >/dev/null 2>&1; echo "untagged=[$SALA_FLEET_HOSTS]"' _ "$ROOT"
    SALA_FLEET_NAMES="" bash -c '. "$1/lib/common.sh" >/dev/null 2>&1; echo "nofile=[$SALA_FLEET_HOSTS]"' _ "$ROOT"
    SALA_FLEET_HOSTS="@fleet-names" SALA_FLEET_NAMES="$TAGS" bash -c '. "$1/lib/common.sh" >/dev/null 2>&1; echo "word=[$SALA_FLEET_HOSTS]"; _SALA_HN=host-a; echo "fromA=[$(fleet_hosts | tr "\n" " ")]"; _SALA_HN=HOST-C; echo "fromC=[$(fleet_hosts | tr "\n" " ")]"; _SALA_HN=box-x; echo "fromX=[$(fleet_hosts | tr "\n" " ")]"' _ "$ROOT"
    SALA_FLEET_HOSTS="pre-1 @fleet-names post-1" SALA_FLEET_NAMES="$TAGS" bash -c '. "$1/lib/common.sh" >/dev/null 2>&1; echo "beside=[$SALA_FLEET_HOSTS]"' _ "$ROOT"
    SALA_FLEET_HOSTS="@fleet-names" SALA_FLEET_NAMES="$OLD" bash -c '. "$1/lib/common.sh" >/dev/null 2>&1; echo "wordnotag=[$SALA_FLEET_HOSTS]"' _ "$ROOT"
    SALA_FLEET_HOSTS="@fleet-names x-1" SALA_FLEET_NAMES="$T/none.tsv" bash -c '. "$1/lib/common.sh" >/dev/null 2>&1; echo "wordnofile=[$SALA_FLEET_HOSTS]"' _ "$ROOT"
    SALA_FLEET_HOSTS="@fleet-names" SALA_FLEET_NAMES="$T" bash -c '. "$1/lib/common.sh"; echo "worddir=[$SALA_FLEET_HOSTS]"' _ "$ROOT" 2>&1
    SALA_FLEET_HOSTS="@fleet-names" SALA_FLEET_NAMES="" bash -c '. "$1/lib/common.sh" >/dev/null 2>&1; echo "wordunset=[$SALA_FLEET_HOSTS]"' _ "$ROOT" )
for want in 'unset=[]' 'empty=[]' 'own=[own-1 own-2]' 'untagged=[]' 'nofile=[]' 'word=[node-a node-c]' 'beside=[pre-1 node-a node-c post-1]' 'wordnotag=[]' 'wordnofile=[x-1]' 'worddir=[]' 'wordunset=[]' 'fromA=[node-c ]' 'fromC=[node-a ]' 'fromX=[node-a node-c ]'; do
    has "$sh_out" "$want" && ok "$want" || bad "expected '$want' in: $sh_out"
done
! has "$sh_out" "Is a directory" && ! has "$sh_out" "No such file" && ok "a names file that is a folder prints no error" || bad "error text: $sh_out"
out=$(PATH="$T/bin:$PATH" SALA_FLEET_NAMES="$TAGS" "$SALA" update --fleet --check 2>&1 </dev/null); rc=$?
has "$out" "SALA_FLEET_HOSTS is empty" && ok "update --fleet with no setting stays empty: a names file alone starts nothing" || bad "update --fleet unset: rc=$rc $out"
out=$(PATH="$T/bin:$PATH" SALA_FLEET_HOSTS="@fleet-names" SALA_FLEET_NAMES="$TAGS" "$SALA" update --fleet --check 2>&1 </dev/null); rc=$?
! has "$out" "SALA_FLEET_HOSTS is empty" && ok "update --fleet with @fleet-names finds the tagged hosts" || bad "update --fleet word: rc=$rc $out"
mkdir -p "$T/glob" && : > "$T/glob/host-a" && : > "$T/glob/node-c" && : > "$T/glob/x-1"
for pre in off on; do
    gl_out=$(cd "$T/glob" && SALA_FLEET_HOSTS='@fleet-names *' SALA_FLEET_NAMES="$TAGS" bash -c '[ "$2" = on ] && set -f; . "$1/lib/common.sh" >/dev/null 2>&1; case $- in *f*) echo "noglob=on";; *) echo "noglob=off";; esac; echo "hosts=[$SALA_FLEET_HOSTS]"' _ "$ROOT" "$pre")
    [ "$gl_out" = "$(printf 'noglob=%s\nhosts=[node-a node-c *]' "$pre")" ] && ok "a * in SALA_FLEET_HOSTS stays a literal word, no file names; the caller's set -f stays $pre" || bad "glob ($pre): $gl_out"
done

[ "$fail" = 0 ] && echo "fleet-list: pass" || echo "fleet-list: FAIL"
exit $fail
