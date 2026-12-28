#!/usr/bin/env bash
# tests/retire-machine.sh — `sala retire-machine` (lib/retire-machine.sh, lib/retire-machine.py) and the inventory it reads, docs/machine-places.tsv.
# A retired machine leaves no trace: every place its name lives is backed up, cleared, and searched again. What is checked, on a made-up fleet in a sandbox home:
#  - the inventory is well formed: three columns, a known action, a path that starts with a placeholder or a folder the code names;
#  - --dry-run lists the hits and writes nothing (no backup folder, every file byte for byte as it was);
#  - a run clears the fleet record folder, the follow state files, the unit and its drop-in folder, the fleet host list entry, the names-file row, the candidates line,
#    the ssh block, the host-record table, the follow-list table and the ssh-memory key; the `# <letter> = <name>, retired` comment stays; a live machine's rows and
#    files are byte for byte as they were; every place is searched afterwards and exits 0 with no hit left;
#  - each hit is first copied to ~/.local/state/salamander/retire-backup/<name>-<date>/ with a MANIFEST.tsv, and the copy equals the original;
#  - systemctl is asked to stop the instance and to reload (a recording stand-in), and a second run finds nothing to clear;
#  - a hit the clearing cannot take (the name in a comment of a machine file) leaves the exit at 1 and names the place;
#  - a live machine is refused (exit 3) and nothing is touched: a row of the names file, this box, a host-role holder, a machine the files name that the names file
#    does not mark retired; a bad name is a usage error (exit 2);
#  - the queue knows the verb: `sala op --help --full` shows its shape and a call with a flag it does not take is refused before anything is queued.
# SAFETY: HOME and every file are in a mktemp -d held with flock and removed on exit, pass or fail; systemctl is a stand-in script that only records its arguments; no tmux,
# no claude, no network; nothing is killed; no git user key is set.
# Usage: bash tests/retire-machine.sh   (exit 0 = pass)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME XDG_CONFIG_HOME SALA_MASTER SALA_FLEET_HOSTS SALA_FLEET_NAMES SALA_MACHINE_FOLLOW_MACHINES SALA_HEARTBEAT_STATE_DIR SALA_HEARTBEAT_LETTER \
      SALA_HEARTBEAT_NAME SALA_LOG_DIR MACHINE_FOLLOW_STATE MACHINE_HOLDS_TOML MACHINE_HOLDS_CANDIDATES TNR_CONF RETIRE_MACHINE_PLACES RETIRE_MACHINE_HOST
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r machines.py; export LIB_MACHINES_PY=$LIB_FILE
lib_r retire-machine.py; export LIB_RETIRE_MACHINE_PY=$LIB_FILE
T=""
cleanup() { [ -z "$T" ] || { exec 8<&-; rm -rf "$T" 2>/dev/null; }; true; }; trap cleanup EXIT   # set before the folder exists
T=$(mktemp -d "${TMPDIR:-/tmp}/s2retmach-XXXXXX")
exec 8< "$T"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
case "$T" in /tmp/*|"${TMPDIR:-/tmp}"/*) ;; *) echo "retire-machine: the temporary folder is not under the temporary directory ($T) - refusing to run"; exit 1 ;; esac
export HOME=$T/home PYTHONDONTWRITEBYTECODE=1 SALA_AUTO_UPDATE=off SALA_STACKSHOT_PASS=off SALA_TZ=Etc/UTC XDG_RUNTIME_DIR=$T/run TMUX_TMPDIR=$T/tmux
mkdir -p "$HOME" "$XDG_RUNTIME_DIR" "$TMUX_TMPDIR"
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT"
SALA="$ROOT/bin/salamander"
fail=0
ok() { echo "  ok   $*"; }
bad() { echo "  FAIL $*"; fail=1; }
has() { case "$1" in *"$2"*) return 0 ;; *) return 1 ;; esac; }

# ---- the inventory is well formed ---------------------------------------------------------------------------------
echo "== the inventory"
PL="$ROOT/docs/machine-places.tsv"
python3 - "$PL" <<'PY' && ok "every row has three columns, a known action and a path that starts with a placeholder" || bad "the inventory is malformed"
import sys
acts = {"rm", "json-key", "words", "names-row", "host-line", "ssh-block", "toml-table"}
n = 0
for ln in open(sys.argv[1], encoding="utf-8").read().splitlines():
    if not ln.strip() or ln.startswith("#"): continue
    c = ln.split("\t")
    if c[0] == "place-kind": continue
    assert len(c) == 3, ln
    assert c[2] in acts, ln
    assert c[1].startswith("{"), ln
    n += 1
sys.exit(0 if n >= 10 else 1)
PY

# ---- a made-up fleet ----------------------------------------------------------------------------------------------
D=$T/data; LIVE=$T/home/.local/state/salamander/fleet; FS=$T/home/.local/state/machine-follow
SD=$T/home/.config/systemd/user; CFG=$T/config; BK=$T/home/.local/state/salamander/retire-backup
mkdir -p "$D/claude/tailnet-route" "$D/ssh" "$D/claude/host-move" "$D/claude/machine-follow" "$T/home/.claude"
build() {   # a fresh fleet: live machines alpha (a) and beta (b); box-d (letter d) retired and still everywhere
    rm -rf "$D" "$LIVE" "$FS" "$SD" "$BK" "$T/home/.claude" "$T/calls"
    mkdir -p "$D/claude/tailnet-route" "$D/ssh" "$D/claude/host-move" "$D/claude/machine-follow" "$LIVE/a" "$LIVE/d" "$FS" "$SD/machine-follow@box-d-os.service.d" "$SD/machine-follow@alpha-os.service.d" "$T/home/.claude"
    { printf '%s\t%s\t%s\n' alpha-os alpha a beta-os beta b; echo '# d = box-d, retired (gone for good)'; } > "$D/fleet-names.tsv"
    printf '%s\n' '# the tailnet' 'host alpha-os 100.64.0.1 fd7a::1' 'host box-d-os 100.64.0.4 fd7a::4' 'host beta-os 100.64.0.2 fd7a::2' > "$D/claude/tailnet-route/candidates.conf"
    printf '%s\n' 'Host alpha-ssh' '    HostName alpha-os' '' 'Host box-d-ssh' '    HostName box-d-os' '    User x' '' 'Host beta-ssh gamma-ssh box-d-ssh' '    HostName beta-os' > "$D/ssh/fleet.conf"
    printf '%s\n' '[[hosts]]' 'role = "sala-host"' 'host = "alpha-os"' 'name = "alpha"' '' '[[hosts]]' 'role = "old-role"' 'host = "box-d-os"' 'name = "box-d"' > "$D/claude/host-move/machine-holds.toml"
    printf '%s\n' 'run_on = "alpha-os"' '' '[machines.alpha-os]' 'step = "a"' '' '[machines.box-d-os]' 'step = "d"' '' '[machines.beta-os]' 'step = "b"' > "$D/claude/machine-follow/machines.toml"
    echo '{"letter":"d"}' > "$LIVE/d/machine.json"; echo '{"letter":"d"}' > "$LIVE/d/sessions.json"; echo '{"letter":"a"}' > "$LIVE/a/machine.json"
    echo '{"x":1}' > "$FS/box-d-os.json"; echo '{"x":2}' > "$FS/box-d-os.attempt.json"; : > "$FS/box-d-os.lock"; echo '{"x":3}' > "$FS/alpha-os.json"
    printf '[Unit]\nDescription=x\n' > "$SD/machine-follow@box-d-os.service"; printf '[Unit]\nDescription=y\n' > "$SD/machine-follow@alpha-os.service"
    echo '[Service]' > "$SD/machine-follow@box-d-os.service.d/override.conf"; echo '[Service]' > "$SD/machine-follow@alpha-os.service.d/override.conf"
    echo '{"alpha-ssh":{"ok":true},"box-d-ssh":{"ok":false},"beta-ssh":{"ok":true}}' > "$T/home/.claude/salamander-fleet-ssh.json"
    {
        echo "SALA_FLEET_NAMES=$D/fleet-names.tsv"
        echo "SALA_MACHINE_FOLLOW_MACHINES=$D/claude/machine-follow/machines.toml"
        echo "SALA_HEARTBEAT_STATE_DIR=$LIVE"
        echo "SALA_HEARTBEAT_LETTER=b"
        echo "SALA_FLEET_HOSTS=\"alpha-ssh box-d-ssh beta-ssh\""
    } > "$CFG"
    mkdir -p "$T/bin"; printf '#!/bin/sh\necho "$@" >> "%s/calls"\nexit 0\n' "$T" > "$T/bin/fake-systemctl"; chmod +x "$T/bin/fake-systemctl"
}
rm_run() {   # rm_run args… → output on stdout and stderr; the rc in $rc
    out=$(env SALA_CONFIG="$CFG" RETIRE_MACHINE_SYSTEMCTL="$T/bin/fake-systemctl" RETIRE_MACHINE_HOST=box-self "$SALA" retire-machine "$@" 2>&1); rc=$?
}
tree() { (cd "$T" && find data home/.local/state home/.config home/.claude -type f ! -path '*/retire-backup/*' 2>/dev/null | sort | while read -r f; do echo "== $f"; cat "$f"; done); }
live_files() { for f in "$D/fleet-names.tsv" "$LIVE/a/machine.json" "$FS/alpha-os.json" "$SD/machine-follow@alpha-os.service" "$SD/machine-follow@alpha-os.service.d/override.conf"; do echo "== $f"; cat "$f"; done; }
ARGS=(box-d --also box-d-os --also box-d-ssh)

echo "== dry run"
build; before=$(tree)
rm_run "${ARGS[@]}" --dry-run
[ "$rc" = 0 ] && has "$out" "fleet-record-dir" && has "$out" "systemd-dropin" && has "$out" "toml-table" && ok "the plan lists the places (rc 0)" || bad "dry run: rc=$rc $out"
[ "$(tree)" = "$before" ] && [ ! -e "$BK" ] && ok "dry run wrote nothing: every file as it was, no backup folder" || bad "dry run changed something"

echo "== a run"
build; orig=$(tree); live_before=$(live_files)
rm_run "${ARGS[@]}"
[ "$rc" = 0 ] && has "$out" "0 hits remain" && ok "exit 0, no hit remains" || bad "run: rc=$rc $out"
[ ! -e "$LIVE/d" ] && ok "the fleet record folder is gone" || bad "folder d remains"
[ ! -e "$FS/box-d-os.json" ] && [ ! -e "$FS/box-d-os.attempt.json" ] && [ ! -e "$FS/box-d-os.lock" ] && ok "the follow state files are gone" || bad "follow state remains"
[ ! -e "$SD/machine-follow@box-d-os.service" ] && [ ! -e "$SD/machine-follow@box-d-os.service.d" ] && ok "the unit and its drop-in folder are gone" || bad "unit remains"
! grep -qi "box-d-ssh" "$CFG" && grep -q 'SALA_FLEET_HOSTS="alpha-ssh beta-ssh"' "$CFG" && ok "SALA_FLEET_HOSTS keeps the live hosts only" || bad "fleet hosts: $(grep HOSTS "$CFG")"
! grep -qi "box-d-os" "$D/claude/tailnet-route/candidates.conf" && grep -q "alpha-os" "$D/claude/tailnet-route/candidates.conf" && grep -q "beta-os" "$D/claude/tailnet-route/candidates.conf" && ok "the candidates line is gone, the others stay" || bad "candidates: $(cat "$D/claude/tailnet-route/candidates.conf")"
! grep -qi "box-d" "$D/ssh/fleet.conf" && grep -q "Host alpha-ssh" "$D/ssh/fleet.conf" && grep -q "Host beta-ssh gamma-ssh" "$D/ssh/fleet.conf" && ok "the ssh block is gone, and the name is dropped from a shared Host line" || bad "ssh: $(cat "$D/ssh/fleet.conf")"
! grep -qi "box-d" "$D/claude/host-move/machine-holds.toml" && grep -q 'host = "alpha-os"' "$D/claude/host-move/machine-holds.toml" && ok "the host-record table is gone, the live one stays" || bad "holds: $(cat "$D/claude/host-move/machine-holds.toml")"
! grep -qi "box-d" "$D/claude/machine-follow/machines.toml" && grep -q "machines.alpha-os" "$D/claude/machine-follow/machines.toml" && grep -q "machines.beta-os" "$D/claude/machine-follow/machines.toml" && ok "the follow-list table is gone, the others stay" || bad "follow: $(cat "$D/claude/machine-follow/machines.toml")"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if sorted(d)==["alpha-ssh","beta-ssh"] else 1)' "$T/home/.claude/salamander-fleet-ssh.json" && ok "the ssh memory lost its key" || bad "ssh memory: $(cat "$T/home/.claude/salamander-fleet-ssh.json")"
grep -q '^# d = box-d, retired' "$D/fleet-names.tsv" && ! grep -q "box-d-os" "$D/fleet-names.tsv" && ok "the retired comment stays: it reserves the letter" || bad "names file: $(cat "$D/fleet-names.tsv")"
[ "$(live_files)" = "$live_before" ] && ok "a live machine's rows and files are byte for byte as they were" || bad "a live file changed"
cl=$(cat "$T/calls" 2>/dev/null)
has "$cl" "stop machine-follow@box-d-os.service" && has "$cl" "daemon-reload" && ok "systemctl was asked to stop the instance and to reload" || bad "systemctl calls: $cl"
echo "== the backup"
b=$(ls -d "$BK"/box-d-* 2>/dev/null | head -1)
[ -n "$b" ] && [ -s "$b/MANIFEST.tsv" ] && ok "a backup folder with a manifest: ${b##*/}" || bad "no backup: $(ls "$BK" 2>&1)"
case "${b##*/}" in box-d-20[0-9][0-9]-[01][0-9]-[0-3][0-9]*) ok "the folder is named <name>-<date>" ;; *) bad "backup name ${b##*/}" ;; esac
cmp -s "$b$T/home/.local/state/salamander/fleet/d/machine.json" <(echo '{"letter":"d"}') && ok "the folder's copy equals the original" || bad "backup of the record folder differs"
cmp -s "$b$D/claude/tailnet-route/candidates.conf" <(printf '%s\n' '# the tailnet' 'host alpha-os 100.64.0.1 fd7a::1' 'host box-d-os 100.64.0.4 fd7a::4' 'host beta-os 100.64.0.2 fd7a::2') && ok "an edited file is backed up as it was before the edit" || bad "backup of candidates differs"
[ -e "$b$SD/machine-follow@box-d-os.service.d/override.conf" ] && ok "the drop-in folder is backed up" || bad "no drop-in backup"

echo "== a second run"
rm_run "${ARGS[@]}"
[ "$rc" = 0 ] && has "$out" "nothing to clear" && ok "nothing to clear, exit 0" || bad "second run: rc=$rc $out"

echo "== a hit the clearing cannot take"
build
echo '# box-d was here' >> "$D/claude/tailnet-route/candidates.conf"
rm_run "${ARGS[@]}"
[ "$rc" = 1 ] && has "$out" "remains: tailnet-candidates" && has "$out" "1 hit remain" && ok "exit 1, the place is named" || bad "leftover: rc=$rc $out"
[ ! -e "$LIVE/d" ] && ok "the rest was cleared all the same" || bad "folder d remains"

echo "== a live machine is refused, nothing touched"
build; before=$(tree)
rm_run alpha; r1=$rc; o1=$out
[ "$r1" = 3 ] && has "$o1" "host role" && ok "a machine with a row that holds a host role: exit 3" || bad "alpha: rc=$r1 $o1"
rm_run alpha-os; [ "$rc" = 3 ] && ok "refused by its hostname too" || bad "alpha-os: rc=$rc $out"
rm_run box-self; [ "$rc" = 3 ] && has "$out" "this box" && ok "this box by the test's host name: exit 3" || bad "this box: rc=$rc $out"
echo '# h = box-h, retired' >> "$D/fleet-names.tsv"
printf '%s\n' '' '[[hosts]]' 'role = "stackshot-host"' 'host = "box-h"' 'name = "box-h"' >> "$D/claude/host-move/machine-holds.toml"
before=$(tree); rm_run box-h; [ "$rc" = 3 ] && has "$out" "host role" && ok "a host-role holder: exit 3" || bad "box-h: rc=$rc $out"
echo 'host box-e 100.64.0.9 fd7a::9' >> "$D/claude/tailnet-route/candidates.conf"
before=$(tree); rm_run box-e; [ "$rc" = 3 ] && has "$out" "does not know it" && ok "a machine the files name that the names file does not know: exit 3" || bad "box-e: rc=$rc $out"
[ "$(tree)" = "$before" ] && [ ! -e "$BK" ] && ok "nothing touched, no backup made" || bad "a refusal changed something"
rm_run 'bad name'; [ "$rc" = 2 ] && ok "a bad name is a usage error (exit 2)" || bad "bad name: rc=$rc $out"
rm_run; [ "$rc" = 2 ] && has "$out" "usage: sala retire-machine" && ok "no name: usage, exit 2" || bad "no name: rc=$rc $out"

echo "== a live row is flipped to retired, never dropped (status column; letter - and 3-, 4- and 5-column rows)"
build
F=$D/fleet-names.tsv; TAB=$'\t'
printf 'gamma-os\tgamma\t-\tactive\tsala-fleet-host,ci-runner\n' >> "$F"
printf 'delta-os\tdelta\t-\n' >> "$F"
printf 'eps-os\teps\te\tretired\tsala-fleet-host\n' >> "$F"
printf 'zeta-os\tzeta\tz\tactive\t-\n' >> "$F"
before=$(cat "$F")
rm_run gamma --dry-run
[ "$rc" = 0 ] && has "$out" "fleet-names-file" && [ "$(cat "$F")" = "$before" ] && ok "the dry run names the row and writes nothing" || bad "dry run on a live row: rc=$rc $out"
rm_run gamma
[ "$rc" = 0 ] && has "$out" "0 hits remain" && ok "a live row with letter - and tags: exit 0, no hit left" || bad "gamma: rc=$rc $out"
grep -qx "gamma-os${TAB}gamma${TAB}-${TAB}retired${TAB}sala-fleet-host,ci-runner" "$F" && ok "its row stays, only the status column reads retired (letter and tags kept)" || bad "gamma row: $(grep gamma "$F")"
b=$(ls -d "$BK"/gamma-* 2>/dev/null | head -1)
[ -n "$b" ] && grep -qx "gamma-os${TAB}gamma${TAB}-${TAB}active${TAB}sala-fleet-host,ci-runner" "$b$F" && ok "the row as it was (active) is in the backup" || bad "no backup of the names file before the flip: $(ls "$BK")"
rm_run delta; [ "$rc" = 0 ] && grep -qx "delta-os${TAB}delta${TAB}-${TAB}retired" "$F" && ok "a 3-column row gains a retired status" || bad "delta: rc=$rc $(grep delta "$F")"
rm_run zeta; [ "$rc" = 0 ] && grep -qx "zeta-os${TAB}zeta${TAB}z${TAB}retired${TAB}-" "$F" && ok "a row with tags - keeps them" || bad "zeta: rc=$rc $(grep zeta "$F")"
grep -qx "alpha-os${TAB}alpha${TAB}a" "$F" && grep -qx "beta-os${TAB}beta${TAB}b" "$F" && grep -q '^# d = box-d, retired' "$F" && ok "the other rows and the retired comment are as they were" || bad "other rows changed: $(cat "$F")"
before=$(cat "$F"); rm_run gamma
[ "$rc" = 0 ] && has "$out" "nothing to clear" && [ "$(cat "$F")" = "$before" ] && ok "a second run on the flipped row: nothing to clear, file untouched" || bad "second gamma run: rc=$rc $out"
rm_run eps-os; [ "$rc" = 0 ] && has "$out" "nothing to clear" && [ "$(cat "$F")" = "$before" ] && ok "a row already retired is allowed, is no hit and stays as it is" || bad "eps: rc=$rc $out"
out=$(SALA_FLEET_NAMES="$F" python3 "$LIB_MACHINES_PY" fleet-hosts 2>&1)
! has "$out" "gamma" && ! has "$out" "eps" && ok "the names file's fleet list no longer has a flipped machine" || bad "fleet-hosts after the flip: $out"
build; printf 'eta-os\teta\tq\tactive\n' >> "$F"; echo 'SALA_FLEET_HOSTS="alpha-ssh eta beta-ssh"' >> "$CFG"
rm_run eta; [ "$rc" = 0 ] && grep -q 'SALA_FLEET_HOSTS="alpha-ssh beta-ssh"' "$CFG" && ok "a SALA_FLEET_HOSTS line that spells the list out still loses the retired name" || bad "eta: rc=$rc $(grep HOSTS "$CFG")"
build; printf 'theta-os\ttheta\tt\tactive\n' >> "$F"; echo 'SALA_FLEET_HOSTS="@fleet-names theta pre-host"' >> "$CFG"
rm_run theta; [ "$rc" = 0 ] && grep -q 'SALA_FLEET_HOSTS="@fleet-names pre-host"' "$CFG" && ok "the word @fleet-names stays in the setting (it has no host name to strip), the retired name goes" || bad "theta: rc=$rc $(grep HOSTS "$CFG")"
build; echo 'SALA_FLEET_HOSTS="@fleet-names"' >> "$CFG"; before=$(grep HOSTS "$CFG")
rm_run box-d --also box-d-os --also box-d-ssh; [ "$rc" = 0 ] && [ "$(grep HOSTS "$CFG" | tail -1)" = 'SALA_FLEET_HOSTS="@fleet-names"' ] && ok "a setting that is only @fleet-names is left as it is" || bad "word only: rc=$rc $(grep HOSTS "$CFG")"

echo "== a live row with a real letter and a record folder: one run removes the folder"
build; printf 'xray-os\txray\tx\tactive\tsala-fleet-host\n' >> "$F"; mkdir -p "$LIVE/x"; echo '{"letter":"x"}' > "$LIVE/x/machine.json"
rm_run xray; [ "$rc" = 0 ] && has "$out" "0 hits remain" && [ ! -e "$LIVE/x" ] && ok "retiring a live row of letter x removes fleet/x in the same run" || bad "xray: rc=$rc folder=$(ls "$LIVE") $out"
grep -qx "xray-os${TAB}xray${TAB}x${TAB}retired${TAB}sala-fleet-host" "$F" && [ -e "$LIVE/a" ] && ok "its row is flipped, another machine's folder stays" || bad "xray row: $(grep xray "$F")"
build; printf 'xray-os\txray\ta\tactive\n' >> "$F"
rm_run xray; [ "$rc" = 0 ] && [ -e "$LIVE/a" ] && has "$out" "held by a live machine" && ok "a letter another live row holds is still kept" || bad "shared letter: rc=$rc $out"

echo "== CRLF rows keep their line ending"
build; printf 'iota-os\tiota\ti\tactive\tx\r\n' >> "$F"; printf 'kappa-os\tkappa\tk\r\n' >> "$F"
rm_run iota; rm_run kappa
[ "$rc" = 0 ] && grep -q "^iota-os${TAB}iota${TAB}i${TAB}retired${TAB}x"$'\r$' "$F" && grep -q "^kappa-os${TAB}kappa${TAB}k${TAB}retired"$'\r$' "$F" && ok "a CRLF row is flipped and still ends in CRLF (a 3-column one too)" || bad "crlf: rc=$rc $(grep -E 'iota|kappa' "$F" | od -c | head -4)"

echo "== settings unset: no unbound variable, a refusal in words"
build; : > "$T/empty-config"; before=$(tree)
out=$(env -u SALA_FLEET_NAMES -u SALA_MACHINE_FOLLOW_MACHINES -u SALA_HEARTBEAT_STATE_DIR -u SALA_HEARTBEAT_LETTER -u SALA_HEARTBEAT_NAME -u SALA_LOG_DIR SALA_CONFIG="$T/empty-config" \
    RETIRE_MACHINE_HOST=box-self "$SALA" retire-machine box-d 2>&1); rc=$?
! has "$out" "unbound variable" && [ "$rc" = 2 ] && has "$out" "SALA_FLEET_NAMES is not set" && ok "every setting unset: no unbound variable, exit 2 and a sentence" || bad "unset settings: rc=$rc $out"
[ "$(tree)" = "$before" ] && [ ! -e "$BK" ] && ok "nothing written when the names file is not set" || bad "an unset names file changed something"

echo "== a name of fewer than 3 characters is a usage error"
for nm in x ab; do rm_run "$nm"; [ "$rc" = 2 ] && has "$out" "at least 3 characters" && ok "NAME '$nm': exit 2 and a sentence" || bad "NAME $nm: rc=$rc $out"; done
rm_run box-d --also x; [ "$rc" = 2 ] && has "$out" "at least 3 characters" && ok "--also x: exit 2 and a sentence" || bad "--also x: rc=$rc $out"
[ "$(tree)" = "$before" ] && [ ! -e "$BK" ] && ok "nothing touched" || bad "a short name changed something"

echo "== a names file that cannot be read refuses before any write"
build; before=$(tree)
rm -f "$D/fleet-names.tsv"; rm_run "${ARGS[@]}"
[ "$rc" = 2 ] && has "$out" "cannot be read" && ok "a missing names file: exit 2 and a sentence" || bad "missing names file: rc=$rc $out"
: > "$D/fleet-names.tsv"; rm_run "${ARGS[@]}"
[ "$rc" = 2 ] && has "$out" "is empty" && ok "an empty names file: exit 2 and a sentence" || bad "empty names file: rc=$rc $out"
[ ! -e "$BK" ] && [ -e "$LIVE/d" ] && [ -e "$FS/box-d-os.json" ] && ok "nothing removed, no backup made" || bad "an unreadable names file let the run write"
rm_run "${ARGS[@]}" --dry-run; [ "$rc" = 2 ] && ok "the dry run refuses too" || bad "dry run on an empty names file: rc=$rc"

echo "== a name or letter the machine files give that is not a name is skipped, and said"
printf '%s\t%s\t%s\n' fx box-f-os zz > "$T/odd-names.tsv"
SALA_FLEET_NAMES="$T/odd-names.tsv" python3 - "$LIB_RETIRE_MACHINE_PY" <<'PY' && ok "a 2-character hostname and a 2-character letter from a machine file are skipped, with a sentence" || bad "an odd name or letter from a machine file was used"
import importlib.util, sys
sp = importlib.util.spec_from_file_location("rm_mod", sys.argv[1]); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
c = m.Ctx("box-f-os", [])
assert c.needles == ["box-f-os"], c.needles
assert c.letter == "", c.letter
assert any("'fx'" in n for n in c.skipped) and any("'zz'" in n for n in c.skipped), c.skipped
assert c.expand("{x}/{needle}", is_glob=True)[0] == ["{x}/box-f-os"]
assert m.glob.escape("a[b]") != "a[b]"
PY

echo "== a run that stops part-way keeps its manifest and says so"
build
rm -f "$FS/box-d-os.lock"; (cd "$FS" && python3 -c 'import socket,sys; s=socket.socket(socket.AF_UNIX); s.bind(sys.argv[1])' box-d-os.lock)   # a relative name: a socket path over 107 bytes does not bind, and a runner's TMPDIR can be long
rm_run "${ARGS[@]}"
b=$(ls -d "$BK"/box-d-* 2>/dev/null | head -1)
[ "$rc" = 1 ] && has "$out" "stopped at $FS/box-d-os.lock" && has "$out" "did not finish" && ! has "$out" "hit remain" && ok "exit 1, the place that failed is named, the sentence says the run did not finish" || bad "abort: rc=$rc $out"
[ -s "$b/MANIFEST.tsv" ] && grep -q "fleet-record-dir" "$b/MANIFEST.tsv" && grep -q "box-d-os.json" "$b/MANIFEST.tsv" && ! grep -q "box-d-os.lock" "$b/MANIFEST.tsv" && ok "MANIFEST.tsv lists what was backed up before the stop" || bad "manifest: $(cat "$b/MANIFEST.tsv" 2>&1)"

echo "== a path outside the folders the inventory names is never removed"
python3 - "$LIB_RETIRE_MACHINE_PY" <<'PY' && ok "safe_rm_target needs a root the inventory names" || bad "safe_rm_target accepts a path outside every root"
import importlib.util, sys
from pathlib import Path
sp = importlib.util.spec_from_file_location("rm_mod", sys.argv[1]); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
roots = [Path("/srv/state/fleet")]
assert m.safe_rm_target("/srv/state/fleet/d", roots)
assert not m.safe_rm_target("/srv/state/fleet", roots)
assert not m.safe_rm_target("/srv/state/other/d", roots)
assert not m.safe_rm_target("/srv/state/fleet/../other/d", roots)
assert not m.safe_rm_target("/srv/state/fleet/d", [])
PY

echo "== an ssh block only its HostName matches stays, and is reported"
build
printf '%s\n' '' 'Host other-alias' '    HostName box-d-os' >> "$D/ssh/fleet.conf"
rm_run "${ARGS[@]}"
[ "$rc" = 1 ] && has "$out" "remains: ssh-fleet-config" && grep -q "Host other-alias" "$D/ssh/fleet.conf" && ! grep -q "Host box-d-ssh" "$D/ssh/fleet.conf" && ok "the alias block is dropped, the HostName-only block stays and is a hit left" || bad "hostname-only block: rc=$rc $out"

echo "== a held lock is exit 75"
build; mkdir -p "$BK"
out=$(flock -n "$BK/.lock" env SALA_CONFIG="$CFG" RETIRE_MACHINE_SYSTEMCTL="$T/bin/fake-systemctl" RETIRE_MACHINE_HOST=box-self "$SALA" retire-machine "${ARGS[@]}" 2>&1); rc=$?
[ "$rc" = 75 ] && has "$out" "another retire-machine is running" && [ -e "$LIVE/d" ] && ok "a held lock: exit 75, nothing removed" || bad "held lock: rc=$rc $out"
has "$(env SALA_CONFIG="$CFG" "$SALA" retire-machine --help 2>&1)" "75" && has "$(env -u TMUX SALA_CONFIG="$CFG" "$SALA" op --help --full 2>&1)" "exit 75" && ok "exit 75 is in the verb's help and in sala op's" || bad "75 is not documented in the help"

echo "== another name of a live row's Host block does not retire the row"
build; printf 'newbox-os\tnewbox\tn\tactive\n' >> "$D/fleet-names.tsv"
printf '%s\n' '' 'Host newbox oldbox' '    HostName newbox.example.invalid' >> "$D/ssh/fleet.conf"; before=$(tree)
rm_run oldbox
[ "$rc" = 3 ] && has "$out" "only as another of its names" && [ "$(tree)" = "$before" ] && [ ! -e "$BK" ] && ok "NAME is the other name: refused, nothing changed" || bad "retire by the other name: rc=$rc $out"
rm_run no-such-box --also oldbox
[ "$rc" = 3 ] && [ "$(tree)" = "$before" ] && ok "--also alone is the other name: refused too" || bad "retire by --also the other name: rc=$rc $out"
rm_run newbox --also oldbox --dry-run
[ "$rc" = 0 ] && ok "the row's own name with the other one is planned" || bad "retire by the row's name: rc=$rc $out"

echo "== the queue knows the verb"
out=$(env -u TMUX SALA_CONFIG="$CFG" "$SALA" op --help --full 2>&1)
has "$out" "retire-machine NAME [--also WORD]" && ok "sala op --help --full shows the verb's shape" || bad "op help lacks the verb"
out=$(env -u TMUX SALA_CONFIG="$CFG" "$SALA" op retire-machine box-d --bogus --from tester --words "retire it" 2>&1); rc=$?
[ "$rc" != 0 ] && has "$out" "takes NAME and --also WORD only" && ok "a flag the verb does not take is refused before anything is queued" || bad "bogus flag: rc=$rc $out"
out=$(env -u TMUX SALA_CONFIG="$CFG" "$SALA" op retire-machine box-d --from tester 2>&1); rc=$?
[ "$rc" != 0 ] && ok "no words: refused" || bad "no words accepted: $out"

[ "$fail" = 0 ] && echo "retire-machine: pass" || echo "retire-machine: FAIL"
exit $fail
