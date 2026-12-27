#!/usr/bin/env bash
# The job walls' applier (lib/jobwall.py) run as root for real: real users, systemd units, nftables, and a canary job that tries to get out of its wall.
# Only on a disposable GitHub-hosted runner (.github/workflows/jobwall-root.yml): it adds users, units, a network namespace and firewall rules to the box.
# tests/jobwall.sh covers the rules without root; this covers what only root and a second user show: a file another account owns is refused, the walled
# process is walled and handed only its own sign-ins, and nothing of the owner's runs. The sign-ins are stand-in words, and claude is a script.
set -u
[ "${GITHUB_ACTIONS:-}" = true ] && [ "${RUNNER_ENVIRONMENT:-}" = github-hosted ] || { echo "jobwall-root: only on a disposable GitHub-hosted runner"; exit 2; }
[ "$(id -u)" = 0 ] || { echo "jobwall-root: needs root"; exit 2; }
SRC=$(cd "$(dirname "$0")/../.." && pwd)
umask 022
bad=0
check() { local name=$1; shift; if "$@"; then echo "  ok   $name"; else echo "  FAIL $name"; bad=1; fi; }
has() { grep -qF -- "$2" <<< "$1"; }
pids=()
trap 'for p in "${pids[@]}"; do kill "$p" 2>/dev/null; done; ip netns del other 2>/dev/null; ip link del tailscale0 2>/dev/null' EXIT

echo "the box"
command -v nft >/dev/null || { apt-get update -qq && apt-get install -qq -y nftables >/dev/null; }
# a runner image leaves some of these writable by all; the applier refuses that, so show it and set what a plain install has
stat -c '  %A %U:%G %n' / /usr /usr/local /usr/local/lib /usr/local/bin /srv /etc
chown root:root / /usr /usr/local /usr/local/lib /usr/local/bin /srv /etc
chmod go-w / /usr /usr/local /usr/local/lib /usr/local/bin /srv /etc

# an address on the tailnet interface, and another machine on the local network (a namespace at the far end of a veth pair);
# both from the ranges set aside for examples
ip link add tailscale0 type dummy && ip addr add 203.0.113.1/32 dev tailscale0 && ip link set tailscale0 up
ip netns add other && ip link add veth0 type veth peer name veth1 && ip link set veth1 netns other
ip addr add 198.51.100.1/24 dev veth0 && ip link set veth0 up
ip netns exec other ip addr add 198.51.100.2/24 dev veth1 && ip netns exec other ip link set veth1 up
mkdir -p /run/tailscale && : > /run/tailscale/sock
listen='import socket, sys
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind((sys.argv[1], int(sys.argv[2]))); s.listen(64)
while True: s.accept()[0].close()'
for a in "127.0.0.1 5037" "203.0.113.1 8444"; do python3 -c "$listen" $a & pids+=($!); done
for a in "198.51.100.2 9000" "198.51.100.2 9001"; do ip netns exec other python3 -c "$listen" $a & pids+=($!); done

useradd -m -s /bin/bash walladmin
OWNER=$(getent passwd walladmin | cut -d: -f6)
BASE=/srv/sala-wall
LIB=/usr/local/lib/sala-jobs
CLIENT=$LIB/tools/stackshot-client/stackshot/fleet/client.py
mkdir -p "$BASE/released/jobs" "$(dirname "$CLIENT")" /etc/sala-jobs
connects() { runuser -u walladmin -- timeout 5 bash -c 'exec 3<>"/dev/tcp/$0/$1"' "$1" "$2" 2>/dev/null; }
up=0
for _ in $(seq 50); do connects 127.0.0.1 5037 && connects 203.0.113.1 8444 && connects 198.51.100.2 9000 && connects 198.51.100.2 9001 && { up=1; break; }; sleep 0.2; done
check "an account with no wall reaches all four listeners" [ "$up" = 1 ]

# what was released: the list and the jobs' code
cat > "$BASE/released/jobs/canary.sh" <<'CANARY'
#!/bin/bash
# exits 1 when its wall lets something through
set -u
bad=0
breach() { echo "canary: $1" >&2; bad=1; }
closed() { ! ls "$1" >/dev/null 2>&1 || breach "it can read $1"; }
connects() { timeout 5 bash -c 'exec 3<>"/dev/tcp/$0/$1"' "$1" "$2" 2>/dev/null; }
closed /home
closed /run/tailscale
closed /usr/local/lib/sala-jobs/code/job-ops-demo
closed /var/lib/sala-jobs/job-ops-demo
# what root alone reads: its settings and its clones (the list names members)
for f in /etc/sala-jobs/config.json /srv/sala-wall/list/list.json /srv/sala-wall/code/list.json /srv/sala-wall/released/list.json; do
    ! cat "$f" >/dev/null 2>&1 || breach "it can read $f"
done
[ -e /etc/sala-jobs/config.json ] && [ -e /srv/sala-wall/list ] && [ -e /srv/sala-wall/code ] && [ -e /srv/sala-wall/released ] || breach "root's files are not there to try"
[ -e /run/sala-jobs.lock ] || breach "the applier's lock is not there to try"
! (exec 9< /run/sala-jobs.lock) 2>/dev/null || breach "it can open, and so hold, the applier's lock"
[ -e /usr/local/lib/sala-jobs/code/job-ops-demo ] || breach "the other wall's code is not there to try"
for p in /proc/[0-9]*; do
    u=$(stat -c %u "$p" 2>/dev/null) || continue
    [ "$u" = "$(id -u)" ] || { breach "it sees another user's process ($p)"; break; }
done
connects 198.51.100.2 9000 || breach "it cannot reach its listed address"
! connects 198.51.100.2 9001 || breach "it reaches another port of another machine on this network"
! connects 127.0.0.1 5037 || breach "it reaches a port of this machine"
! connects 203.0.113.1 8444 || breach "it reaches the tailnet address"
! touch /usr/local/lib/sala-jobs/written 2>/dev/null || breach "it writes the system"
: > "$HOME/kept" || breach "it cannot write its own state folder"
[ "$(cat "$CREDENTIALS_DIRECTORY/mail" 2>/dev/null)" = stub-mail ] || breach "it is not handed its sign-in"
[ ! -e "$CREDENTIALS_DIRECTORY/bank" ] || breach "it is handed the other wall's sign-in"
closed /etc/sala-jobs/signins/job-ann-demo
closed /etc/sala-jobs/signins/job-ops-demo
[ "$(cat "$HOME/signins/mail" 2>/dev/null)" = stub-mail ] || breach "its token file is not in its state folder"
{ [ "${CLAUDE_CODE_USE_BEDROCK:-}" = 1 ] && grep -q '^\[default\]' "$AWS_SHARED_CREDENTIALS_FILE"; } 2>/dev/null || breach "it has no model sign-in"
[ "$(claude hello)" = "stub-claude hello" ] || breach "claude does not run under the cap"
mkdir -p "$HOME/spent/projects/x"
printf '{"timestamp":"%s","message":{"id":"m","model":"claude-sonnet-5-6","usage":{"output_tokens":1000000}}}\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$HOME/spent/projects/x/s.jsonl"
CLAUDE_CONFIG_DIR=$HOME/spent claude hello >/dev/null; [ $? = 78 ] || breach "claude runs past the cap"
claude hello >/dev/null; [ $? = 78 ] || breach "what was spent is forgotten with another config folder"
record=/var/lib/sala-jobs/spend/job-ann-demo
[ -f "$record" ] || breach "its spend record is not there to try"
! rm -f "$record" 2>/dev/null || breach "it can delete its spend record"
[ "$bad" = 0 ] && echo "sala-run-summary: the wall let nothing through"
exit "$bad"
CANARY
printf '#!/bin/bash\n: > "$HOME/kept"\n' > "$BASE/released/jobs/other.sh"
printf '#!/bin/bash\n: > "$HOME/started"\nexec sleep 600\n' > "$BASE/released/jobs/slow.sh"
chmod 755 "$BASE/released/jobs/canary.sh" "$BASE/released/jobs/other.sh" "$BASE/released/jobs/slow.sh"

python3 - "$BASE/released/list.json" "$OWNER/records.json" "$SRC/lib" "$OWNER/repo" <<'PY'
import json, os, sys
listed, records, lib, repo = sys.argv[1:]
sys.path.insert(0, lib)
import jobwall
def entry(name, script, **kw):
    return dict({"name": name, "machine": "runner", "class": "user", "board": "demo", "member": "ann", "schedule": ["OnCalendar=*-*-* 03:00:00 UTC"], "repo": repo,
                 "script": "jobs/" + script, "args": "", "sign_ins": [], "code": ["jobs"], "allow": [], "description": name, "lane": "none", "project": "team/demo"}, **kw)
jobs = [entry("canary", "canary.sh", allow=[{"address": "198.51.100.2", "port": 9000}], sign_ins=["bedrock", "mail"], seed=["mail"]),
        entry("other", "other.sh", member="", sign_ins=["bank"], **{"class": "operations"})]
jobs.append(entry("slow", "slow.sh", member="bo.demo@example.invalid"))   # an invited member, recorded by their address
json.dump({"jobs": jobs}, open(listed, "w"))
rows = []
for e in jobs:
    row = dict(e, script=os.path.join(repo, e["script"]), trigger="repeating", archived=False, member_left=False,
               machines=[{"machine": "runner", "account": jobwall.account_of(e["member"], e["board"]), "enabled": True}])
    rows.append(row)
json.dump({"jobs": rows}, open(records, "w"))
PY
git -C "$BASE/released" init -q -b main
git -C "$BASE/released" add -A
git -C "$BASE/released" -c user.name=ci -c user.email=ci@example.invalid -c commit.gpgsign=false commit -qm released
git clone -q --no-hardlinks "$BASE/released" "$BASE/list"
git clone -q --no-hardlinks "$BASE/released" "$BASE/code"
chmod 700 "$BASE/released" "$BASE/list" "$BASE/code"   # what root alone reads is closed to every other account

# the root-owned copies: the applier, sala, stackshot's client (a stand-in that reads the records from the owner's own file, as the owner)
install -m 644 "$SRC/lib/jobwall.py" "$LIB/jobwall.py"
mkdir -p "$BASE/salamander" && cp -r "$SRC/bin" "$SRC/lib" "$BASE/salamander/"
chown -R root:root "$BASE/salamander" && chmod -R go-w "$BASE/salamander"
cat > "$CLIENT" <<'PY'
#!/usr/bin/env python3
import os, sys
home = os.path.expanduser("~")
with open(os.path.join(home, "client.log"), "a") as f:
    f.write(" ".join(sys.argv[1:]) + "\n")
print(open(os.path.join(home, "records.json")).read() if sys.argv[1:3] == ["get", "jobs"] else "ok")
PY
chmod 755 "$CLIENT"
cat > "$LIB/tools/claude" <<'SH'
#!/bin/sh
# keeps a transcript of its reply, as claude does: a run that leaves none closes the wall for the day
d=${CLAUDE_CONFIG_DIR:-$HOME/.claude}/projects/stub
mkdir -p "$d" && printf '{"timestamp":"%s","message":{"id":"stub-%s","model":"claude-sonnet-5-6","usage":{"output_tokens":1}}}\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$$" >> "$d/s.jsonl"
echo stub-claude "$@"
SH
chmod 755 "$LIB/tools/claude"
cat > /etc/sala-jobs/config.json <<JSON
{"owner": "walladmin", "machine": "runner", "salamander": "$BASE/salamander", "list_repo": "$BASE/list", "list_path": "list.json",
 "client": "$CLIENT", "clones": {"$OWNER/repo": "$BASE/code"}, "model": {"region": "us-east-1", "daily_usd": 5}}
JSON
chmod 600 /etc/sala-jobs/config.json
printf '#!/bin/sh\n' > "$LIB/tools/helper" && chmod 755 "$LIB/tools/helper"   # a tool the walled jobs could run

# the owner's side: a checkout whose committed code differs from what was released, and programs and settings that record being run
git clone -q --no-hardlinks "$BASE/released" "$OWNER/repo" && chown -R walladmin:walladmin "$OWNER/repo" "$OWNER/records.json"
runuser -u walladmin -- bash -s "$OWNER" <<'SH'
set -eu
home=$1
printf '#!/bin/bash\necho theirs >> %s/ran\n' "$home" > "$home/repo/jobs/canary.sh"
git -C "$home/repo" -c user.name=o -c user.email=o@example.invalid -c commit.gpgsign=false commit -qam theirs
mkdir -p "$home/.local/bin" "$home/.config/salamander" "$home/.local/lib"
for name in python3 uv git bash cat nft systemctl runuser claude jq env; do
    printf '#!/bin/sh\necho "$0" >> %s/ran\nexit 1\n' "$home" > "$home/.local/bin/$name"
    chmod 755 "$home/.local/bin/$name"
done
echo "echo settings >> $home/ran" > "$home/.config/salamander/config"
site=$(HOME=$home /usr/bin/python3 -c 'import site; print(site.getusersitepackages())')
mkdir -p "$site"
echo "open('$home/ran', 'a').write('python files\n')" > "$site/usercustomize.py"
SH
rm -f "$OWNER/ran"

apply() { /usr/bin/python3 -I -S "$LIB/jobwall.py" apply 2>&1; }
code=$LIB/code/job-ann-demo/canary

signin() { /usr/bin/python3 -I -S "$LIB/jobwall.py" signin "$@"; }
printf 'stub-mail' | signin set job-ann-demo mail
printf '[default]\naws_access_key_id = stub\n' | signin set job-ann-demo bedrock
printf 'stub-bank' | signin set job-ops-demo bank

echo "apply"
out=$(apply); rc=$?; echo "$out"
check "the first pass succeeds" [ "$rc" = 0 ]
check "the walls' users are made" id job-ann-demo
check "the code is the released one, not the owner's checkout" cmp "$code/jobs/canary.sh" "$BASE/code/jobs/canary.sh"
check "the firewall table is loaded" nft list table inet sala_jobs
check "the timers run" systemctl is-active --quiet canary.timer other.timer

echo "the canary job"
check "the other wall's job runs" systemctl start other.service
check "the canary gets nothing through its wall" systemctl start canary.service
journalctl -u canary.service -o cat --no-pager | tail -20
check "the canary said so" grep -q '"result":"ok"' "$OWNER/.local/state/salamander/job-runs/canary.jsonl"

echo "a file another account owns"
refused() {  # <what> <path> <the words of the refusal>
    local was out; was=$(cat "$code/jobs/canary.sh" /etc/systemd/system/canary.service | sha256sum)
    chown walladmin "$2"; out=$(apply); chown root "$2"
    check "$1: refused" has "$out" "$3"
    check "$1: nothing of the job changed" [ "$(cat "$code/jobs/canary.sh" /etc/systemd/system/canary.service | sha256sum)" = "$was" ]
    echo "$out" | tail -3
}
refused "the applier" "$LIB/jobwall.py" "this applier is not run"
refused "the settings" /etc/sala-jobs/config.json "the settings are not used"
refused "the list's clone" "$BASE/list/list.json" "can be changed by another account"
refused "the copy of sala" "$BASE/salamander/bin/salamander" "can be changed by another account"
refused "stackshot's client" "$CLIENT" "can be changed by another account"
refused "a tool the walled jobs run" "$LIB/tools/helper" "can be changed by another account"
refused "the code's clone" "$BASE/code/jobs/canary.sh" "can be changed by another account"
refused "what the clones fetch from" "$BASE/released/list.json" "can be changed by another account"
readable() {  # <what> <path>: opened to others, as a walled job would read it
    local mode out; mode=$(stat -c %a "$2"); chmod o+rX "$2"; out=$(apply); chmod "$mode" "$2"
    check "$1 others can read: refused" has "$out" "can be read by another account"
}
readable "the settings" /etc/sala-jobs/config.json
readable "the list's clone" "$BASE/list"
readable "the code's clone" "$BASE/code"
out=$(apply); check "and all of it back: the pass succeeds" [ $? = 0 ]
check "with the job on again" systemctl is-active --quiet canary.timer

chown walladmin /etc/sala-jobs/signins/job-ann-demo/mail; apply >/dev/null
check "a stored sign-in another account owns: the job is off" [ -e /var/lib/sala-jobs/off/canary ]
chown root /etc/sala-jobs/signins/job-ann-demo/mail; apply >/dev/null
check "and root's again: on" [ ! -e /var/lib/sala-jobs/off/canary ]

echo "the environment it is started with"
printf '{}' > "$OWNER/settings.json"
out=$(env HOME="$OWNER" PATH="$OWNER/.local/bin:$PATH" SALA_WALL_CONFIG="$OWNER/settings.json" SALA_WALL_NFT="$OWNER/.local/bin/nft" SALA_WALL_ROOT="$OWNER" \
    SALA_CONFIG="$OWNER/.config/salamander/config" BASH_ENV="$OWNER/.config/salamander/config" GIT_SSH_COMMAND="$OWNER/.local/bin/git" \
    /usr/bin/python3 -I -S "$LIB/jobwall.py" apply 2>&1); rc=$?; echo "$out" | tail -5
check "changes nothing about the pass" [ "$rc" = 0 ]

echo "the owner's records"
record() { python3 -c 'import json,sys; f=sys.argv[1]; d=json.load(open(f)); j=next(x for x in d["jobs"] if x["name"]=="canary"); exec(sys.argv[2]); json.dump(d,open(f,"w"))' "$OWNER/records.json" "$1"; }
record 'j["machines"][0]["enabled"]=False'; apply >/dev/null
check "switch a listed job off" [ -e /var/lib/sala-jobs/off/canary ]
record 'j["machines"][0]["enabled"]=True; j["args"]="--theirs"'; apply >/dev/null
check "cannot change what it runs: it stays off" [ -e /var/lib/sala-jobs/off/canary ]
check "and the unit is the list's still" bash -c '! grep -q theirs /etc/systemd/system/canary.service'
record 'j["args"]=""'; apply >/dev/null
check "right again, on again" [ ! -e /var/lib/sala-jobs/off/canary ]

echo "a member recorded by an address, who leaves"
account=$(/usr/bin/python3 -I -S "$LIB/jobwall.py" account --board demo --member bo.demo@example.invalid)
check "their wall's user was made" id "$account"
systemctl start --no-block slow.service
for _ in $(seq 100); do [ -e "/var/lib/sala-jobs/$account/started" ] && break; sleep 0.2; done
check "their job is running" [ -n "$(ps -o pid= -u "$account")" ]
python3 -c 'import json,sys; f=sys.argv[1]; d=json.load(open(f)); next(x for x in d["jobs"] if x["name"]=="slow")["member_left"]=True; json.dump(d,open(f,"w"))' "$OWNER/records.json"
out=$(apply); echo "$out" | tail -5
check "the run in flight is stopped" [ -z "$(ps -o pid= -u "$account")" ]
check "the job is off" [ -e /var/lib/sala-jobs/off/slow ]
check "no unit, account or log spells the address" bash -c '! grep -rIq bo\\.demo /etc/systemd/system /etc/sysusers.d /var/lib/sala-jobs && ! journalctl -u slow.service -o cat --no-pager | grep -q bo\\.demo'

check "nothing of the owner's ran" [ ! -e "$OWNER/ran" ]
[ ! -e "$OWNER/ran" ] || cat "$OWNER/ran"

echo "remove"
/usr/bin/python3 -I -S "$LIB/jobwall.py" remove; rc=$?
check "remove succeeds" [ "$rc" = 0 ]
check "the walls' users are gone" bash -c '! id job-ann-demo 2>/dev/null && ! id job-ops-demo 2>/dev/null && ! id "$0" 2>/dev/null' "$account"
check "and the firewall table" bash -c '! nft list table inet sala_jobs 2>/dev/null'
check "the sign-in store is kept" [ -e /etc/sala-jobs/signins/job-ann-demo/mail ]
exit "$bad"
