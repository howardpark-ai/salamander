#!/usr/bin/env bash
# contrib/failure-return/rehearse.sh — failure and return, on two throwaway VMs (README.md beside this file).
# It installs sala as a node on both with a fake claude, runs a stand-in owner server, destroys, returns, rolls back and pauses
# VM A, and prints one line per case: PASS, FAIL, or GAP (a known hole, shown by the run). Exit 1 when any case is FAIL.
# Needs two VMs with no sala on them (it refuses otherwise) and passwordless `sudo virsh` on the VM host. It snapshots both first and
# puts them back at the end, so it can be run again. It deletes only the snapshots it made, and never creates or removes a VM.
set -u

usage="usage: rehearse.sh --host SSHHOST --key KEYFILE --a VM=ADDR --b VM=ADDR --server-host SSHHOST --server IP:PORT [--ref REF]"
HOST="" KEY="" SH="" SERVER="" A="" B="" REF=origin/main
while [ $# -gt 0 ]; do
    case "$1" in
        --host) HOST=$2 ;; --key) KEY=$2 ;; --a) A=$2 ;; --b) B=$2 ;;
        --server-host) SH=$2 ;; --server) SERVER=$2 ;; --ref) REF=$2 ;;
        *) echo "$usage" >&2; exit 2 ;;
    esac
    shift 2
done
[ -n "$HOST" ] && [ -n "$KEY" ] && [ -n "$SH" ] && [ -n "$SERVER" ] && [ -n "$A" ] && [ -n "$B" ] && [ -n "$REF" ] || { echo "$usage" >&2; exit 2; }
AN=${A%%=*} AA=${A#*=} BN=${B%%=*} BA=${B#*=}
HERE=$(cd "$(dirname "$0")" && pwd)

TMP=$(mktemp -d) || exit 1
exec 9< "$TMP"; flock 9   # ageing leaves a locked folder alone
SDIR=""
CLEAN=()   # the VMs whose state before the run is kept as fc-clean
MADE=()    # the other snapshots of A that this run made

say() { printf '%s %s\n' "$(date +%T)" "$*"; }
die() { say "ABORT: $*"; exit 2; }
host() { ssh -o BatchMode=yes -o LogLevel=ERROR "$HOST" "$@"; }
srv() { ssh -o BatchMode=yes -o LogLevel=ERROR "$SH" "$@"; }
vssh() {  # <address> <command> — as the maintenance account, through the VM host
    local addr=$1; shift
    ssh -i "$KEY" -o BatchMode=yes -o LogLevel=ERROR -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile="$TMP/known_hosts" -J "$HOST" "maint@$addr" "$@"
}
g() {  # <address> — runs stdin as the sala user
    vssh "$1" 'sudo -iu sala bash -s'
}
PRE='export PATH=$HOME/.local/bin:$PATH XDG_RUNTIME_DIR=/run/user/$(id -u)'

virsh_() { host "sudo -n virsh -c qemu:///system $*"; }

cleanup() {
    local rc=$? s
    trap '' INT TERM
    for s in "${MADE[@]}"; do virsh_ "snapshot-delete $AN $s" >/dev/null 2>&1; done
    for s in "${CLEAN[@]}"; do
        if virsh_ "snapshot-revert $s fc-clean --force" >/dev/null; then virsh_ "snapshot-delete $s fc-clean" >/dev/null
        else say "$s was not put back: its snapshot fc-clean is kept"; fi
    done
    if [ -n "$SDIR" ]; then
        server_down
        srv "rm -rf -- '$SDIR'"
    fi
    rm -rf -- "$TMP"
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# ── the stand-in server ──────────────────────────────────────────────────────────────────────────────────────────────
server_make() {
    local raw=https://raw.githubusercontent.com/howardpark-ai/stackshot/main/stackshot
    SDIR=$(srv 'mktemp -d') && [ -n "$SDIR" ] || die "no folder on the server host"
    scp -q "$HERE/standin_owner.py" "$SH:$SDIR/" || die "stand-in not copied"
    srv "cd '$SDIR' && curl -fsS -O $raw/fleet/owners.py -O $raw/core/flock.py" || die "owners.py not fetched"
}
server_up() {
    srv "cd '$SDIR' && { setsid nohup flock -n . python3 standin_owner.py --bind ${SERVER%:*} --port ${SERVER#*:} --state '$SDIR/owners.json' --machines $AN,$BN --owners '$SDIR/owners.py' >>log 2>&1 </dev/null & }; for i in \$(seq 50); do [ -s owners.json.pid ] && curl -s -m2 -o /dev/null http://$SERVER/ && exit 0; sleep 0.2; done; tail -5 log; exit 1" \
        || die "the stand-in did not come up"
}
server_down() {  # by its own pid, checked against this run's folder
    srv "cd '$SDIR' 2>/dev/null || exit 0; p=\$(cat owners.json.pid 2>/dev/null) || exit 0; tr '\\0' ' ' < /proc/\$p/cmdline | grep -qF '$SDIR/owners.json' && kill \$p; for i in \$(seq 50); do [ -e /proc/\$p ] || break; sleep 0.2; done; rm -f owners.json.pid"
}

# ── a node ───────────────────────────────────────────────────────────────────────────────────────────────────────────
node_setup() {  # <vm> <address>
    local vm=$1 addr=$2
    g "$addr" <<EOF || die "$vm: install failed"
set -e
$PRE
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1
[ -d salamander ] || git clone -q https://github.com/howardpark-ai/salamander.git
git -C salamander fetch -q origin && git -C salamander checkout -q --detach $REF
[ -d stackshot ] || git clone -q https://github.com/howardpark-ai/stackshot.git
mkdir -p .local/bin .local/share/fake .claude/sessions .config/stackshot
cc -pthread -o .local/share/fake/claude salamander/tests/fake-claude.c
# each new session gets its own conversation id, as the CLI gives it (the fake alone repeats one)
printf '#!/bin/sh\nFAKE_SESSION_ID=\$(cat /proc/sys/kernel/random/uuid) exec %s/.local/share/fake/claude "\$@"\n' "\$HOME" > .local/bin/claude
chmod +x .local/bin/claude
printf '[paths]\nsecrets = "%s/.config/stackshot/secrets"\n\n[client]\nurl = "http://$SERVER"\n' "\$HOME" > .config/stackshot/stackshot.toml
EOF
    srv "cat '$SDIR/owners.json.token-$vm'" | vssh "$addr" 'sudo -H -u sala sh -c "umask 077; d=\$HOME/.config/stackshot/secrets; mkdir -p \$d; cat > \$d/client.token"' \
        || die "$vm: token not placed"
    g "$addr" <<EOF || die "$vm: node install failed"
set -e
$PRE
salamander/contrib/member/install.sh --node --board fc --email owner@example.com --proxy-key-file /etc/stackshot-vm/relay.key --tls-cert /etc/stackshot-vm/tls.crt --tls-key /etc/stackshot-vm/tls.key >install.log 2>&1 || { tail -20 install.log; exit 1; }
grep -q '^SALA_OWNER_GATE=' .config/salamander/config || printf 'SALA_OWNER_GATE=on\nSALA_STACKSHOT_DIR=%s/stackshot\n' "\$HOME" >> .config/salamander/config
salamander owner | grep -qx 'this machine: $vm'
EOF
}

running() {  # <address> → the sessions with a live fake claude under their pane, sorted, space separated; "?" when the VM does not answer
    g "$1" <<EOF || echo "?"
$PRE
under() { local p; [ "\$(readlink /proc/\$1/exe 2>/dev/null)" = "\$HOME/.local/share/fake/claude" ] && return 0; for p in \$(pgrep -P \$1); do under \$p && return 0; done; return 1; }
tmux list-panes -a -F '#{session_name} #{pane_pid}' 2>/dev/null | while read -r s p; do under \$p && echo \$s; done | grep -vx claude-rc | sort | tr '\n' ' ' | sed 's/ \$//'
echo
EOF
}
sala_on() {  # <address> <salamander arguments> — output and exit code of the command
    local addr=$1; shift
    g "$addr" <<EOF 2>&1
$PRE
salamander $*
EOF
}
crash() {  # <address> <session> — its pane and claude are gone, the pane map keeps the row
    g "$1" <<EOF || die "$2 was not up or did not go down, so there is no crash to test"
$PRE
tmux kill-session -t =$2 || exit 1
for i in \$(seq 25); do tmux has-session -t =$2 2>/dev/null || exit 0; sleep 0.2; done
exit 1
EOF
}
flush() { g "$1" <<<'sync'; }

case_() {  # <PASS|FAIL|GAP> <name> <what was seen>
    say "$1  $2 — $3"
    [ "$1" != FAIL ] || FAILS=$((FAILS+1))
}
expect() {  # <case> <got> <wanted>
    if [ "$2" = "$3" ]; then case_ PASS "$1" "running: [$2]"; else case_ FAIL "$1" "running: [$2], wanted [$3]"; fi
}
# A case that wants nothing to start passes only on the restore's own refusal line: a restore that never ran starts nothing too.
NOANSWER="not recreated — owner record: stackshot did not answer"
ELSEWHERE="left alone — owner record: 'scratch-moved' is owned by $BN"
starts_nothing() {  # <case> <restore's output> <session>… — A runs nothing, and each session was refused for no answer
    local got s
    got=$(running "$AA")
    [ -z "$got" ] || { case_ FAIL "$1" "running: [$got], wanted []"; return; }
    for s in "${@:3}"; do
        grep -qF "$s: $NOANSWER" <<<"$2" || { case_ FAIL "$1" "no refusal line for $s: its restore may not have run"; return; }
    done
    case_ PASS "$1" "refused, running: []"
}
FAILS=0

# ── VM power ─────────────────────────────────────────────────────────────────────────────────────────────────────────
destroy() { virsh_ "destroy $AN" >/dev/null || die "destroy $AN failed"; }
boot_a() {  # start VM A and wait until its start-up restore has run
    virsh_ "start $AN" >/dev/null || die "start $AN failed"
    wait_a
    local up=""
    for _ in $(seq 60); do
        g "$AA" <<EOF && { up=1; break; }
$PRE
[ "\$(systemctl --user show -p ActiveState --value sala-restore.service)" != activating ] && [ -n "\$(systemctl --user show -p ExecMainExitTimestamp --value sala-restore.service)" ]
EOF
        sleep 3
    done
    [ -n "$up" ] || die "the start-up restore of $AN did not finish"
    sleep 20   # what revive leaves retrying
}
wait_a() { for _ in $(seq 60); do vssh "$AA" true 2>/dev/null && return 0; sleep 3; done; die "$AN does not answer"; }
restore_log() {  # what the start-up restore of this boot said
    g "$AA" <<EOF
$PRE
journalctl --user -u sala-restore.service -b -o cat --no-pager
EOF
}

# ── the run ──────────────────────────────────────────────────────────────────────────────────────────────────────────
unused() {  # <vm> <address> — refuse a machine that already has sala: the run installs, destroys and rolls back
    local got
    got=$(g "$2" <<'EOF'
for p in salamander .config/salamander; do [ ! -e "$HOME/$p" ] && [ ! -L "$HOME/$p" ] || { echo "$p"; exit 0; }; done
echo clean
EOF
) || die "$1: could not check it for an earlier sala"
    [ "$got" = clean ] || die "$1: ~/$got exists there, and the run needs a machine with no sala"
}
unused "$AN" "$AA"; unused "$BN" "$BA"

say "stand-in and two nodes"
for s in "$AN" "$BN"; do virsh_ "snapshot-create-as $s fc-clean" >/dev/null || die "$s: no snapshot (left from an earlier run?)"; CLEAN+=("$s"); done
server_make; server_up
node_setup "$AN" "$AA"; node_setup "$BN" "$BA"
for s in scratch-own scratch-moved; do sala_on "$AA" "spawn $s --cwd \$HOME/sala-work" >"$TMP/out" || { cat "$TMP/out"; die "spawn $s"; }; done
sala_on "$BA" "spawn scratch-b --cwd \$HOME/sala-work" >"$TMP/out" || { cat "$TMP/out"; die "spawn scratch-b"; }
[ "$(running "$AA")" = "scratch-moved scratch-own" ] && [ "$(running "$BA")" = scratch-b ] || die "the starting sessions are not up: a [$(running "$AA")] b [$(running "$BA")]"

# Two earlier states of A, both from before scratch-moved leaves it: a memory image of the running VM, and its disks after a clean shutdown.
flush "$AA"
virsh_ "snapshot-create-as $AN fc-mem" >/dev/null || die "memory snapshot failed"
MADE+=(fc-mem)
virsh_ "shutdown $AN" >/dev/null
for _ in $(seq 60); do virsh_ "domstate $AN" | grep -q 'shut off' && break; sleep 3; done
virsh_ "snapshot-create-as $AN fc-old" >/dev/null || die "disk snapshot failed"
MADE+=(fc-old)
boot_a
expect "control: a restart with the server up brings A's sessions back" "$(running "$AA")" "scratch-moved scratch-own"

# scratch-moved changes machine: the write `salamander move` commits with (the transport between machines is not used here).
g "$AA" <<EOF || die "the record was not moved"
$PRE
E=\$(salamander owner | awk '\$1=="scratch-moved"{print \$NF}')
python3 stackshot/stackshot/fleet/client.py post owner set scratch-moved "\$E" $BN >/dev/null
EOF
crash "$AA" scratch-moved
flush "$AA"

say "A is destroyed"
destroy
expect "loss: B's session runs on" "$(running "$BA")" scratch-b
crash "$BA" scratch-b
sala_on "$BA" "restore --missing" >"$TMP/out"
expect "loss: B restarts its own crashed session" "$(running "$BA")" scratch-b
sala_on "$BA" "spawn scratch-new --cwd \$HOME/sala-work" >"$TMP/out"
expect "loss: B starts a new session" "$(running "$BA")" "scratch-b scratch-new"
if sala_on "$BA" "spawn scratch-own --cwd \$HOME/sala-work" >"$TMP/out"; then case_ FAIL "loss: B takes nothing over" "spawn of A's session name succeeded"
elif grep -q "owner record: 'scratch-own' is owned by $AN" "$TMP/out"; then case_ PASS "loss: B takes nothing over" "spawn of A's session name refused by the owner record"
else case_ FAIL "loss: B takes nothing over" "refused for another reason: $(tail -1 "$TMP/out")"; fi

say "A returns, server up"
boot_a
expect "return: A starts only what it still owns" "$(running "$AA")" scratch-own
if restore_log | grep -q "scratch-moved.*owned by $BN\|owned by $BN.*scratch-moved\|'scratch-moved' is owned by $BN"; then case_ PASS "return: the refusal names the owner" "start-up restore: scratch-moved is owned by $BN"
else case_ FAIL "return: the refusal names the owner" "no such line in the start-up restore's log"; restore_log | tail -8; fi

say "A returns, server unreachable"
destroy; server_down
boot_a
starts_nothing "return: with no server A starts nothing, its own session included" "$(restore_log)" scratch-own scratch-moved
server_up

say "A's disks from before the move"
destroy
virsh_ "snapshot-revert $AN fc-old" >/dev/null || die "disk revert failed"
server_down
boot_a
starts_nothing "old disk: with no server it starts nothing" "$(restore_log)" scratch-own scratch-moved
destroy
virsh_ "snapshot-revert $AN fc-old" >/dev/null || die "disk revert failed"
server_up
boot_a
got=$(running "$AA")
log=$(restore_log)
case " $got " in
    *" scratch-moved "*|" ? ") case_ FAIL "old disk: a moved session does not start" "running: [$got]" ;;
    *) if grep -qF "scratch-moved: $ELSEWHERE" <<<"$log"; then case_ PASS "old disk: a moved session does not start" "refused, running: [$got]"
       else case_ FAIL "old disk: a moved session does not start" "no refusal line for scratch-moved: its restore may not have run"; fi ;;
esac
case " $got " in
    *" scratch-own "*) case_ GAP "old disk: starts nothing" "it starts scratch-own, which the record still gives to A: nothing tells an old disk from a current one (no boot stamp yet)" ;;
    " ? ") case_ FAIL "old disk: starts nothing" "the VM does not answer" ;;
    *) if grep -qE "scratch-own: (left alone|not recreated) — owner record:" <<<"$log"; then case_ PASS "old disk: starts nothing" "refused, running: [$got]"
       else case_ FAIL "old disk: starts nothing" "no refusal line for scratch-own: its restore may not have run"; fi ;;
esac

say "A paused and resumed"
crash "$AA" scratch-own
server_down
sala_on "$AA" "restore scratch-own" >"$TMP/out"
expect "control: same run, no server: A restarts its crashed session on the kept answer" "$(running "$AA")" scratch-own
virsh_ "suspend $AN" >/dev/null || die "suspend failed"
sleep 60
virsh_ "resume $AN" >/dev/null || die "resume failed"
wait_a; sleep 5
crash "$AA" scratch-own
sala_on "$AA" "restore scratch-own" >"$TMP/out"
starts_nothing "pause: with no server a resumed A starts nothing" "$(cat "$TMP/out")" scratch-own

say "A's memory image from before the move"
destroy
virsh_ "snapshot-revert $AN fc-mem --running --force" >/dev/null || die "memory revert failed"
wait_a; sleep 5
crash "$AA" scratch-own
sala_on "$AA" "restore scratch-own" >"$TMP/out"
got=$(running "$AA")
case " $got " in
    *" scratch-own "*) case_ FAIL "memory image: with no server it starts nothing" "restarted a crashed session on a stale kept answer: [$got]" ;;
    " ? ") case_ FAIL "memory image: with no server it starts nothing" "the VM does not answer" ;;
    *) if grep -qF "scratch-own: $NOANSWER" "$TMP/out"; then case_ PASS "memory image: with no server it starts nothing" "restore refused, running: [$got]"
       else case_ FAIL "memory image: with no server it starts nothing" "no refusal line for scratch-own: its restore may not have run"; fi ;;
esac
image=$got   # what the image came back running
server_up
sleep 180   # several watch ticks
got=$(running "$AA")
case " $got " in
    *" scratch-moved "*) case_ GAP "memory image: no second copy of a moved session" "the resumed claude of scratch-moved still runs 3 minutes after the server answers: the gate judges starts only" ;;
    " ? ") case_ FAIL "memory image: no second copy of a moved session" "the VM does not answer" ;;
    *)  # gone: that counts only if it ran in the image and a start of it is now refused
       g "$AA" <<<"$PRE; tmux kill-session -t =scratch-moved 2>/dev/null"
       sala_on "$AA" "restore scratch-moved" >"$TMP/out"
       if [[ " $image " == *" scratch-moved "* ]] && grep -qF "scratch-moved: $ELSEWHERE" "$TMP/out"; then case_ PASS "memory image: no second copy of a moved session" "stopped and refused, running: [$got]"
       else case_ FAIL "memory image: no second copy of a moved session" "not shown: in the image [$image], start said: $(tail -1 "$TMP/out")"; fi ;;
esac

say "$FAILS case(s) failed"
[ "$FAILS" = 0 ]
