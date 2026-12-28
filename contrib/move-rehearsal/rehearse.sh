#!/usr/bin/env bash
# contrib/move-rehearsal/rehearse.sh — `salamander move` stopped at every step, on two throwaway VMs (README.md beside this file).
# It installs sala as a node on both with a fake claude, runs a stand-in owner server on this host, and for each stop point moves
# a new session from VM A to VM B, stops the run there, then loses no machine, A, B or both. The watch's move tick runs on both
# until the move is settled. One line per case, PASS or FAIL; exit 1 when a case fails. It never creates or removes a VM.
# Run it on the VM host (libvirt), by a user with passwordless `sudo virsh`.
set -u

usage="usage: rehearse.sh --key KEYFILE --a VM=ADDR --b VM=ADDR --server IP:PORT [--ref REF] [--out DIR] [--only 'POINT:MODE …'] [--reuse]"
POINTS="after-journal after-moving after-stop after-pack after-stage after-aside after-commit after-finish dest-before-install dest-mid-install dest-after-row dest-after-install dest-after-resume dest-after-done"
BOTH="after-aside after-commit dest-mid-install dest-after-resume"   # the points where both machines are also lost at once
STACKSHOT=e7994ef0e53afcfae304cff07d57f4e05838ef57   # the stackshot commit the stand-in's owner record and the nodes' checkout come from
KEY="" SERVER="" A="" B="" REF=origin/main OUT="" ONLY="" ONLYSET="" REUSE="" REFSET=""
while [ $# -gt 0 ]; do
    [ "$1" != --reuse ] || { REUSE=1; shift; continue; }
    [ $# -ge 2 ] || { echo "$usage" >&2; exit 2; }
    case "$1" in
        --key) KEY=$2 ;; --a) A=$2 ;; --b) B=$2 ;; --server) SERVER=$2 ;; --ref) REF=$2 REFSET=1 ;; --out) OUT=$2 ;; --only) ONLY=$2 ONLYSET=1 ;;
        *) echo "$usage" >&2; exit 2 ;;
    esac
    shift 2
done
[ -n "$KEY" ] && [ -n "$SERVER" ] && [ -n "$A" ] && [ -n "$B" ] || { echo "$usage" >&2; exit 2; }
AN=${A%%=*} AA=${A#*=} BN=${B%%=*} BA=${B#*=}
# the cases, checked before anything is touched: a mistyped one would run with no fault and pass
if [ -z "$ONLYSET" ]; then
    for p in $POINTS; do for m in kill lose-a lose-b; do ONLY+="$p:$m "; done; done
    for p in $BOTH; do ONLY+="$p:lose-both "; done
fi
read -r -d '' -a CASES <<<"$ONLY"
[ "${#CASES[@]}" -gt 0 ] || { echo "rehearse.sh: --only selects no case" >&2; exit 2; }
for c in "${CASES[@]}"; do
    [[ $c == *:* && " $POINTS " == *" ${c%:*} "* && ${c##*:} =~ ^(kill|lose-a|lose-b|lose-both)$ ]] ||
        { echo "rehearse.sh: no case '$c': POINT is one of $POINTS; MODE is kill, lose-a, lose-b or lose-both" >&2; exit 2; }
done
HERE=$(cd "$(dirname "$0")" && pwd)
PORT2=2222   # on VM A, the port that reaches VM B's sshd

TMP=$(mktemp -d) || exit 1
exec 9< "$TMP"; flock 9   # ageing leaves a locked folder alone
[ -n "$OUT" ] || OUT=$(mktemp -d) || exit 1
mkdir -p "$OUT"
SPID="" TPID=""

say() { printf '%s %s\n' "$(date +%T)" "$*"; }
die() { say "ABORT: $*"; exit 2; }
cleanup() {
    local rc=$?
    trap '' INT TERM
    [ -z "$TPID" ] || kill "$TPID" 2>/dev/null
    [ -z "$SPID" ] || kill "$SPID" 2>/dev/null
    wait 2>/dev/null
    rm -rf -- "${TMP:?}"
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

SSHO=(-i "$KEY" -o BatchMode=yes -o LogLevel=ERROR -o ConnectTimeout=5 -o ServerAliveInterval=5 -o ServerAliveCountMax=3
    -o StrictHostKeyChecking=accept-new -o "UserKnownHostsFile=$TMP/known_hosts")
vssh() { local addr=$1; shift; ssh "${SSHO[@]}" "maint@$addr" "$@"; }   # <address> <command> — as the maintenance account
PRE='export PATH=$HOME/.local/bin:$PATH XDG_RUNTIME_DIR=/run/user/$(id -u); cd'
g() { { echo "$PRE"; cat; } | vssh "$1" 'sudo -iu sala bash -s'; }   # <address> — runs stdin as the sala user
virsh_() { sudo -n virsh -c qemu:///system "$@"; }

# ── the stand-in owner server, on this host ───────────────────────────────────────────────────────────────────────────
server_up() {
    local raw=https://raw.githubusercontent.com/howardpark-ai/stackshot/$STACKSHOT/stackshot
    cp "$HERE/../failure-return/standin_owner.py" "$TMP/" || die "stand-in not copied"
    curl -fsS -o "$TMP/owners.py" "$raw/fleet/owners.py" && curl -fsS -o "$TMP/flock.py" "$raw/core/flock.py" || die "owners.py not fetched"
    python3 -I "$TMP/standin_owner.py" --bind "${SERVER%:*}" --port "${SERVER#*:}" --state "$TMP/owners.json" --machines "$AN,$BN" \
        --owners "$TMP/owners.py" >"$OUT/server.log" 2>&1 &
    SPID=$!
    for _ in $(seq 50); do [ -s "$TMP/owners.json.pid" ] && return 0; sleep 0.2; done
    cat "$OUT/server.log"; die "the stand-in did not come up"
}
record() {  # <session> → "<machine> <state>" of the owner record
    python3 -I -c 'import json,sys
d = json.load(open(sys.argv[1])); r = d.get(sys.argv[2]) or (d.get("sessions") or d.get("owners") or {}).get(sys.argv[2])
print(r["machine"] + " " + r["state"] if r else "-")' "$TMP/owners.json" "$1" 2>/dev/null || echo "?"
}

# ── the way from VM A to VM B ─────────────────────────────────────────────────────────────────────────────────────────
# The VMs' firewalls keep them apart, so A reaches B's sshd through a forward that this host holds open into A.
tunnel_up() {
    [ -z "$TPID" ] || { kill "$TPID" 2>/dev/null; wait "$TPID" 2>/dev/null; }
    ssh "${SSHO[@]}" -N -o ExitOnForwardFailure=yes -R "127.0.0.1:$PORT2:$BA:22" "maint@$AA" </dev/null >>"$OUT/tunnel.log" 2>&1 &
    TPID=$!
    for _ in $(seq 30); do
        vssh "$AA" "timeout 3 bash -c 'exec 3<>/dev/tcp/127.0.0.1/$PORT2 && head -c 3 <&3' 2>/dev/null" </dev/null 2>/dev/null | grep -q SSH && return 0
        sleep 1
    done
    die "the forward from $AN to $BN did not come up"
}

token_place() {  # <vm> <address> — this run's made-up token, never printed
    vssh "$2" 'sudo -H -u sala sh -c "umask 077; d=\$HOME/.config/stackshot/secrets; mkdir -p \$d; cat > \$d/client.token"' \
        <"$TMP/owners.json.token-$1" || die "$1: token not placed"
}

# ── a node ────────────────────────────────────────────────────────────────────────────────────────────────────────────
node_setup() {  # <vm> <address>
    local vm=$1 addr=$2
    vssh "$addr" 'sudo DEBIAN_FRONTEND=noninteractive sh -c "cloud-init status --wait >/dev/null; apt-get update -q >/dev/null && apt-get install -y -q tmux python3 git caddy ttyd gcc libc6-dev curl >/dev/null && systemctl disable --now -q caddy ttyd && loginctl enable-linger sala"' \
        </dev/null >"$OUT/$vm.packages.log" 2>&1 || { tail -5 "$OUT/$vm.packages.log"; die "$vm: packages not installed"; }
    g "$addr" <<EOF >"$OUT/$vm.clone.log" 2>&1 || { tail -5 "$OUT/$vm.clone.log"; die "$vm: clone failed"; }
set -e
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
[ -d salamander ] || git clone -q https://github.com/howardpark-ai/salamander.git
# a branch name means the branch as just fetched: the local one a clone made stays where it was
git -C salamander fetch -q --prune origin
ref=$REF b=$REF; b=\${b#refs/}; b=\${b#heads/}
! git -C salamander rev-parse -q --verify "refs/remotes/origin/\$b" >/dev/null || ref=origin/\$b
git -C salamander checkout -q --detach "\$ref"
[ -d stackshot ] || git clone -q https://github.com/howardpark-ai/stackshot.git
git -C stackshot checkout -q --detach $STACKSHOT
mkdir -p .local/bin .local/share/fake .claude/sessions .config/stackshot .ssh
chmod 700 .ssh
cc -pthread -o .local/share/fake/claude salamander/tests/fake-claude.c
# each new session gets its own conversation id, as the CLI gives it (the fake alone repeats one)
printf '#!/bin/sh\nFAKE_SESSION_ID=\$(cat /proc/sys/kernel/random/uuid) exec %s/.local/share/fake/claude "\$@"\n' "\$HOME" > .local/bin/claude
chmod +x .local/bin/claude
printf '[paths]\nsecrets = "%s/.config/stackshot/secrets"\n\n[client]\nurl = "http://$SERVER"\n' "\$HOME" > .config/stackshot/stackshot.toml
# the work folder: the same commit at the same path on both, pushed to a remote of its own
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com
export GIT_AUTHOR_DATE='2020-01-01T00:00:00Z' GIT_COMMITTER_DATE='2020-01-01T00:00:00Z'
if [ ! -d rehearsal-work ]; then
    git init -q -b main --bare rehearsal-origin.git
    git clone -q rehearsal-origin.git rehearsal-work 2>/dev/null
    echo one > rehearsal-work/file
    git -C rehearsal-work add file && git -C rehearsal-work commit -qm one && git -C rehearsal-work push -q origin HEAD:main
    git -C rehearsal-work fetch -q
fi
EOF
    token_place "$vm" "$addr"
    g "$addr" <<EOF >"$OUT/$vm.install.log" 2>&1 || { tail -20 "$OUT/$vm.install.log"; die "$vm: node install failed"; }
set -e
# the install turns the watch timer on: off again however this ends
trap 'systemctl --user disable --now sala-watch.timer 2>/dev/null || true' EXIT
salamander/contrib/member/install.sh --node --board fc --email owner@example.com --proxy-key-file /etc/stackshot-vm/relay.key --tls-cert /etc/stackshot-vm/tls.crt --tls-key /etc/stackshot-vm/tls.key
grep -q '^SALA_OWNER_GATE=' .config/salamander/config || printf 'SALA_OWNER_GATE=on\nSALA_AGENT_CHECK=off\nSALA_STACKSHOT_DIR=%s/stackshot\nSALA_MOVE_TRANSPORT=%s/salamander/bin/sala-move-ssh\n' "\$HOME" "\$HOME" >> .config/salamander/config
# a second install leaves a running follow on the code it started with
systemctl --user restart sala-follow.service
# the runner does the move tick itself, so a timer never settles a case between the stop and the loss of a machine
systemctl --user disable --now sala-watch.timer
salamander owner | grep -qx 'this machine: $vm'
touch .move-rehearsal && sync   # --reuse takes only a machine that holds this
EOF
}
transport_setup() {  # a key made inside A, held by B to the move's forced command
    local pub hostkey
    pub=$(g "$AA" <<'EOF'
[ -s .ssh/move ] || ssh-keygen -q -t ed25519 -N "" -C move-rehearsal -f .ssh/move
cat .ssh/move.pub
EOF
) || die "no key on $AN"
    hostkey=$(vssh "$BA" 'cat /etc/ssh/ssh_host_ed25519_key.pub' </dev/null) || die "no host key of $BN"
    g "$BA" <<EOF || die "$BN: the move key was not placed"
# the forced command: the stop file, when it names a point, makes the receiving run stop there, and the .hit file then says it did.
# Both are in memory: a power loss removes them, and no flush is needed that would also save the move's own writes.
cat > rehearsal-recv <<'RECV'
#!/bin/sh
point=\$(cat /dev/shm/rehearsal.stop 2>/dev/null)
[ -z "\$point" ] || export SALA_MOVE_STOP_AT="\$point"
"\$HOME/salamander/bin/sala-move-recv"
rc=\$?
[ -z "\$point" ] || [ \$rc != 137 ] || echo "\$point" >> /dev/shm/rehearsal.hit
exit \$rc
RECV
chmod +x rehearsal-recv
printf 'restrict,command="%s/rehearsal-recv" %s\n' "\$HOME" '$pub' > .ssh/authorized_keys
chmod 600 .ssh/authorized_keys
EOF
    g "$AA" <<EOF || die "$AN: the transport was not configured"
mkdir -p .config/salamander
printf 'Host sala-move-$BN\n    HostName 127.0.0.1\n    Port $PORT2\n    User sala\n    IdentityFile %s/.ssh/move\n    UserKnownHostsFile %s/.ssh/move_known_hosts\n' "\$HOME" "\$HOME" > .config/salamander/move-ssh
printf '[127.0.0.1]:$PORT2 %s\n' '$hostkey' > .ssh/move_known_hosts
EOF
}

# ── VM power ──────────────────────────────────────────────────────────────────────────────────────────────────────────
lose() {  # <vm> <address> — the power goes and comes back; returns once its start-up restore has run
    virsh_ destroy "$1" >/dev/null || die "destroy $1 failed"
    virsh_ start "$1" >/dev/null || die "start $1 failed"
}
back() {  # <vm> <address>
    local up=""
    for _ in $(seq 60); do vssh "$2" true </dev/null 2>/dev/null && { up=1; break; }; sleep 2; done
    [ -n "$up" ] || die "$1 does not answer"
    up=""
    for _ in $(seq 60); do
        g "$2" <<'EOF' 2>/dev/null && { up=1; break; }
[ "$(systemctl --user show -p ActiveState --value sala-restore.service)" != activating ] && [ -n "$(systemctl --user show -p ExecMainExitTimestamp --value sala-restore.service)" ]
EOF
        sleep 2
    done
    [ -n "$up" ] || die "the start-up restore of $1 did not finish"
    sleep 10   # what revive leaves retrying
}

# ── a case ────────────────────────────────────────────────────────────────────────────────────────────────────────────
probe() {  # <address> <uuid> <session> → claudes=N resumable=N main=<sha256|-> sub=<sha256|-> left=<paths>; nothing, and it fails, with no such answer
    local out
    out=$(g "$1" <<EOF
u=$2 t=$3 n=0 m=- s=- c=0
for f in .claude/sessions/*.json; do
    p=\${f##*/}; p=\${p%.json}
    [ -e "\$f" ] && [ "\$(readlink /proc/\$p/exe 2>/dev/null)" = "\$HOME/.local/share/fake/claude" ] && grep -q -e "\$u" -e "\"name\":\"\$t\"" -e "\"tmux\":\"\$t:" "\$f" && n=\$((n + 1))
done
for f in .claude/projects/*/\$u.jsonl; do [ -f "\$f" ] && { c=\$((c + 1)); m=\$(sha256sum < "\$f" | cut -c1-16); }; done
for f in .claude/projects/*/\$u/subagents/agent-a.jsonl; do [ -f "\$f" ] && s=\$(sha256sum < "\$f" | cut -c1-16); done
left=\$(ls -d .local/state/salamander/moves/*/ .local/state/salamander/moves-in/*/ .local/state/salamander/moves-in/.arrivals/* 2>/dev/null | tr '\n' ' ')
echo "claudes=\$n resumable=\$c main=\$m sub=\$s left=\${left// /,}"
EOF
    ) || return 1
    [[ $out =~ ^claudes=[0-9]+\ resumable=[0-9]+\ main= ]] || return 1
    echo "$out"
}
field() { local v=" $1 "; v=${v#* $2=}; echo "${v%% *}"; }   # <probe line> <key>
tick() {  # <address> — the watch timer's move tick, and the settle it starts
    g "$1" <<'EOF'
salamander watch --moves
for _ in $(seq 90); do systemctl --user is-active -q sala-auto-movesettle || break; sleep 1; done
EOF
}
new_session() {  # <name> → its conversation id: spawned on A, with a transcript and a subagent's, on disk
    g "$AA" <<EOF
salamander spawn $1 --cwd "\$HOME/rehearsal-work" >&2 || exit 1
u=\$(awk -F'\t' '\$1 == "$1" {print \$2}' .local/state/salamander/pane-map.tsv)
[ -n "\$u" ] || exit 1
slug=\$(printf '%s' "\$HOME/rehearsal-work" | tr -c 'A-Za-z0-9' '-')
mkdir -p ".claude/projects/\$slug/\$u/subagents"
echo '{"session":"$1"}' > ".claude/projects/\$slug/\$u.jsonl"
echo '{"sub":1}' > ".claude/projects/\$slug/\$u/subagents/agent-a.jsonl"
touch -d '10 minutes ago' ".claude/projects/\$slug/\$u/subagents/agent-a.jsonl"
salamander owner | grep -q "^$1[[:space:]]" || salamander owner claim $1 >&2
sync
echo "\$u"
EOF
}

pair_ok() {  # <probe> <probe> <when> — the case's `why` gets an empty probe, or two live copies; the first reason stays
    if [ -z "$1" ] || [ -z "$2" ]; then why=${why:-a probe gave nothing $3}; return; fi
    local n=$(( $(field "$1" claudes) + $(field "$2" claudes) ))
    [ "$n" -le 1 ] || why=${why:-$n claudes $3}
}

N=0 FAILS=0
run_case() {  # <stop point> <kill|lose-a|lose-b|lose-both>
    local point=$1 mode=$2 hit s u log want wa wx before rc pa pb po="" px="" rec ok="" round why="" first second
    N=$((N + 1)); s=$(printf 'mv%02d-%s' "$N" "$RUN"); log="$OUT/$(printf '%02d' "$N")-$point-$mode.log"
    case "$point" in after-journal|after-moving|after-stop|after-pack|after-stage|after-aside) want=$AN ;; *) want=$BN ;; esac
    if [ "$want" = "$AN" ]; then wa=$AA wx=$BA; else wa=$BA wx=$AA; fi
    u=$(new_session "$s" 2>>"$log" | tail -1)
    [[ $u =~ ^[0-9a-f-]{36}$ ]] || { verdict FAIL "$point" "$mode" "no session was made (see $log)"; return; }
    for _ in $(seq 20); do before=$(probe "$AA" "$u" "$s"); [ "$(field "$before" claudes)" = 1 ] && break; sleep 1; done
    [ "$(field "$before" claudes)" = 1 ] && [ "$(record "$s")" = "$AN owned" ] || { verdict FAIL "$point" "$mode" "the session did not start: $before, record $(record "$s")"; return; }
    echo "before: $before record=$(record "$s")" >>"$log"
    hit=""
    case "$point" in
        dest-*)
            g "$BA" <<<": > /dev/shm/rehearsal.hit; echo $point > /dev/shm/rehearsal.stop" || die "no stop file on $BN"
            g "$AA" <<<"salamander move $s --to $BN" >>"$log" 2>&1; rc=$?
            hit=$(g "$BA" <<<': > /dev/shm/rehearsal.stop; cat /dev/shm/rehearsal.hit') || die "the stop file on $BN was not emptied" ;;
        *) g "$AA" <<<"SALA_MOVE_STOP_AT=$point salamander move $s --to $BN" >>"$log" 2>&1; rc=$?
            [ "$rc" != 137 ] || hit=$point ;;
    esac
    pa=$(probe "$AA" "$u" "$s"); pb=$(probe "$BA" "$u" "$s")
    echo "stopped: rc=$rc record=$(record "$s") $AN: $pa | $BN: $pb" >>"$log"
    [ "$rc" != 0 ] && [ "$hit" = "$point" ] || why="the run was not stopped at $point (rc $rc)"
    pair_ok "$pa" "$pb" "right after the stop"
    case "$mode" in
        lose-a) lose "$AN"; back "$AN" "$AA"; tunnel_up ;;
        lose-b) lose "$BN"; back "$BN" "$BA" ;;
        lose-both) lose "$AN"; lose "$BN"; back "$AN" "$AA"; back "$BN" "$BA"; tunnel_up ;;
    esac
    # either side may be back first
    if [ $((N % 2)) = 0 ]; then first=$AA second=$BA; else first=$BA second=$AA; fi
    for round in 1 2 3 4 5 6; do
        { echo "tick $round"; tick "$first"; tick "$second"; } >>"$log" 2>&1
        po=$(probe "$wa" "$u" "$s"); px=$(probe "$wx" "$u" "$s"); rec=$(record "$s")
        echo "after tick $round: record=$rec owner: $po | other: $px" >>"$log"
        pair_ok "$po" "$px" "at tick $round"
        if [ "$rec" = "$want owned" ] && [ "$(field "$po" claudes)" = 1 ] && [ "$(field "$px" claudes)" = 0 ] &&
            [ "$(field "$po" resumable)" = 1 ] && [ "$(field "$px" resumable)" = 0 ] &&
            [ "$(field "$po" main)" = "$(field "$before" main)" ] && [ "$(field "$po" sub)" = "$(field "$before" sub)" ] &&
            [ -z "$(field "$po" left)" ] && [ -z "$(field "$px" left)" ]; then ok=1; break; fi
        sleep 5
    done
    if [ -n "$ok" ]; then   # and it stays so: no second claude comes up later
        sleep 10; po=$(probe "$wa" "$u" "$s"); px=$(probe "$wx" "$u" "$s")
        pair_ok "$po" "$px" "after settling"
        [ "$(field "$po" claudes)$(field "$px" claudes)" = 10 ] || { ok=""; why=${why:-claudes changed after settling: owner $po | other $px}; }
    fi
    if [ -n "$ok" ] && [ -z "$why" ]; then
        verdict PASS "$point" "$mode" "rc=$rc, then $want alone owns and runs it, same transcript ($round tick(s))"
        g "$wa" <<<"salamander retire --leave-items $s" >>"$log" 2>&1 || { say "note: retire $s failed (see $log)"; g "$wa" <<<"tmux kill-session -t =$s; salamander forget-row $s" >>"$log" 2>&1; }
        g "$wx" <<<"tmux kill-session -t =$s" >/dev/null 2>&1
    else   # left as it is, to be read
        { echo "--- evidence"; for addr in "$AA" "$BA"; do echo "== $addr"; g "$addr" <<<'tail -n 30 .claude/salamander-move.log'; done; } >>"$log" 2>&1
        verdict FAIL "$point" "$mode" "${why:-not settled}: record=$rec owner($want): ${po:-} | other: ${px:-} (see $log)"
    fi
}
verdict() {  # <PASS|FAIL> <point> <mode> <what was seen>
    say "$1  $2 $3 — $4"
    printf '%s\t%s\t%s\t%s\n' "$2" "$3" "$1" "$4" >>"$OUT/results.tsv"
    [ "$1" != FAIL ] || FAILS=$((FAILS + 1))
}

# ── the run ───────────────────────────────────────────────────────────────────────────────────────────────────────────
for vm in "$AN" "$BN"; do [ "$(virsh_ domstate "$vm" 2>/dev/null)" = running ] || die "$vm is not a running VM on this host"; done
for pair in "$AN $AA" "$BN $BA"; do
    read -r vm addr <<<"$pair"
    for _ in $(seq 90); do vssh "$addr" true </dev/null 2>/dev/null && break; sleep 2; done
    # power is cut by name and everything else goes to the address: the two have to be one machine
    id=$(virsh_ domuuid "$vm") && got=$(vssh "$addr" 'sudo cat /sys/class/dmi/id/product_uuid' </dev/null) || die "$vm: its id or that of $addr could not be read"
    [ -n "$id" ] && [ "${id,,}" = "${got,,}" ] || die "$vm: the machine at $addr is not that VM"
    if [ -n "$REUSE" ]; then
        g "$addr" <<<'[ -f .move-rehearsal ]' || die "$addr: not a machine this script set up (no ~/.move-rehearsal): --reuse refuses it"
        continue
    fi
    got=$(g "$addr" <<'EOF'
for p in salamander .config/salamander .config/stackshot/stackshot.toml .config/stackshot/secrets/client.token .local/bin/claude; do
    [ ! -e "$p" ] && [ ! -L "$p" ] || { echo "~/$p"; exit 0; }
done
[ ! -s .ssh/authorized_keys ] || { echo "~/.ssh/authorized_keys"; exit 0; }
command -v claude || echo clean
EOF
) || die "$addr: could not check it for what the run would overwrite"
    [ "$got" = clean ] || die "$addr: $got is there already, and the run needs a machine with no sala, stackshot sign-in, SSH key or claude"
done
say "stand-in and two nodes, salamander $REF; logs in $OUT"
server_up
# --reuse with --ref sets the two up again: what was installed there follows the ref, not only the checkout
if [ -z "$REUSE" ] || [ -n "$REFSET" ]; then
    # both marks go before either is touched: a second setup that fails part way leaves machines a later --reuse refuses
    [ -z "$REUSE" ] || for addr in "$AA" "$BA"; do g "$addr" <<<'rm -f .move-rehearsal && sync' || die "$addr: its setup mark was not removed"; done
    node_setup "$AN" "$AA"; node_setup "$BN" "$BA"
else token_place "$AN" "$AA"; token_place "$BN" "$BA"; fi
transport_setup
tunnel_up
for addr in "$AA" "$BA"; do say "$addr: salamander $(g "$addr" <<<'git -C salamander rev-parse HEAD')"; done

RUN=$$   # in every session name, so a second run on the same VMs meets none of the first's
passes() { cat "$OUT/results.tsv" 2>/dev/null | grep -c $'\tPASS\t'; }
had=$(passes)   # an --out used before keeps its lines
for c in "${CASES[@]}"; do run_case "${c%:*}" "${c##*:}"; done
passed=$(( $(passes) - had ))
say "${#CASES[@]} cases asked, $passed passed, $FAILS failed; logs and results.tsv in $OUT"
[ "$FAILS" = 0 ] && [ "$passed" = "${#CASES[@]}" ]
