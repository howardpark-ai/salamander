#!/usr/bin/env bash
# tests/moverehearsal.sh — contrib/move-rehearsal/rehearse.sh says PASS only for a case it ran and saw, and touches no machine it
# should not. No VM: ssh, sudo (virsh), curl, python3 and sleep are stand-ins on PATH, each "machine" a folder here.
# Usage: bash tests/moverehearsal.sh   (exit 0 = pass; a few seconds)
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
R="$ROOT/contrib/move-rehearsal/rehearse.sh"
fail=0; ok() { echo "  ok   $*"; }; bad() { echo "  FAIL $*"; fail=1; }
T=$(mktemp -d "${TMPDIR:-/tmp}/sala-rehearse.XXXXXX") || exit 1
PIDS=()
cleanup() {
    local p
    for p in ${PIDS[@]+"${PIDS[@]}"}; do [ "$(readlink "/proc/$p/exe")" != "$T/bhome/.local/share/fake/claude" ] || kill "$p"; done
    rm -rf -- "${T:?}"
}
trap cleanup EXIT
exec 8< "$T"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
mkdir -p "$T/bin" "$T/scr" "$T/home"

cat > "$T/bin/ssh" <<'EOF'
#!/usr/bin/env bash
while [ $# -gt 0 ]; do
    case "$1" in -i|-o|-R) shift 2 ;; -N) exec /bin/sleep 60 ;; *) break ;; esac
done
m=${1#*@addr-}; shift; cmd="$*"
echo "$m" >>"$S/ssh.log"
case "$cmd" in
    true) exit 0 ;;   # back() and the first wait
    *product_uuid*) cat "$S/uuid-$m"; exit 0 ;;
    *dev/tcp*) echo forward >>"$S/power.log"; echo SSH; exit 0 ;;   # asked only by tunnel_up
    *ssh_host*) echo "ssh-ed25519 AAAA"; exit 0 ;;
    *"sh -c"*client.token*) cat >/dev/null; exit 0 ;;
    *DEBIAN_FRONTEND*) [ ! -e "$S/packages-fail-$m" ]; exit ;;
esac
script=$(cat)
case "$script" in
    *sala-restore.service*) echo "up $m" >>"$S/power.log" ;;
    *": > /dev/shm/rehearsal."*) HOME="$T/guard" PATH=/usr/bin:/bin bash <<<"${script//\/dev\/shm\//$S\/$m.}"; exit ;;   # the stop and hit files, per machine
    *"git -C salamander fetch"*)   # the checkout, for real, in the machine's folder; the rest of that script needs the network
        HOME="$T/node-$m" PATH="$T/bin:/usr/bin:/bin" bash <<<"${script%%'[ -d stackshot ]'*}"; exit ;;
    *contrib/member/install.sh*|*"rm -f .move-rehearsal"*|*"[ -f .move-rehearsal ]"*)
        HOME="$T/node-$m" M="$m" PATH="$T/bin:/usr/bin:/bin" bash <<<"$script"; exit ;;
    *"echo clean"*) HOME="$T/guard" PATH=/usr/bin:/bin bash <<<"$script"; exit ;;
    *claudes=*)
        k=$(($(cat "$S/probes-$m" 2>/dev/null || echo 0) + 1))
        [ -e "$S/moved" ] && echo "$k" >"$S/probes-$m"
        here=0; { [ "$m" = a ] && [ ! -e "$S/moved" ]; } || { [ "$m" = b ] && [ -e "$S/moved" ]; } && here=1
        n=$here
        if [ -e "$S/moved" ] && [ "$m" = b ] && [ ! -e "$S/done" ]; then
            case "$SCENE:$k" in
                empty:1) : >"$S/done"; exit 0 ;;
                two:2) : >"$S/done"; n=2 ;;
                name:1) : >"$S/done"   # the real probe, over a second claude that only the session name gives away
                    u=$(sed -n 's/^u=\([^ ]*\).*/\1/p' <<<"$script"); read -r p1 p2 <"$T/pids"
                    printf '{"sessionId":"%s"}\n' "$u" >"$T/bhome/.claude/sessions/$p1.json"
                    printf '{"sessionId":"other","tmux":"%s:@1.%%1"}\n' "$(cat "$S/name")" >"$T/bhome/.claude/sessions/$p2.json"
                    HOME="$T/bhome" bash <<<"$script"; exit ;;
            esac
        fi
        if [ "$here" = 1 ]; then echo "claudes=$n resumable=1 main=aa sub=bb left="
        else echo "claudes=$n resumable=0 main=- sub=- left="; fi ;;
    *"salamander spawn"*)
        rm -f "$S/moved" "$S/done" "$S"/probes-*
        sed -n 's/^salamander spawn \([^ ]*\) .*/\1/p' <<<"$script" >"$S/name"
        echo 00000000-0000-4000-8000-000000000001 ;;
    *"salamander move "*)   # the source stops itself at an after-* point; a dest-* point stops B's receiving run, which reads B's stop file
        : >"$S/moved"
        [ "$SCENE" != nostop ] || exit 0
        [ "$SCENE" != early ] || exit 1   # it fails before it reaches any point
        [[ $script != *SALA_MOVE_STOP_AT=after-* ]] || exit 137
        point=$(cat "$S/b.rehearsal.stop" 2>/dev/null)
        [ -z "$point" ] || { echo "$point" >>"$S/b.rehearsal.hit"; exit 1; } ;;
    *"cat .ssh/move.pub"*) echo "ssh-ed25519 AAAA" ;;
esac
exit 0
EOF
cat > "$T/bin/sudo" <<'EOF'
#!/usr/bin/env bash
shift 4   # -n virsh -c URI
case "$1" in
    domstate) echo running ;;
    domuuid) echo "id-${2#vm-}" ;;
    destroy|start) echo "$1 $2" >>"$S/power.log" ;;
esac
EOF
cat > "$T/bin/curl" <<'EOF'
#!/usr/bin/env bash
while [ $# -gt 0 ]; do case "$1" in -o) : >"$2"; shift 2 ;; http*) echo "$1" >>"$S/curl.log"; shift ;; *) shift ;; esac; done
EOF
cat > "$T/bin/python3" <<'EOF'
#!/usr/bin/env bash
[ "$2" != -c ] || { if [ -e "$S/moved" ]; then echo "vm-b owned"; else echo "vm-a owned"; fi; exit 0; }
while [ $# -gt 0 ]; do [ "$1" != --state ] || state=$2; shift; done
: >"$state.token-vm-a"; : >"$state.token-vm-b"; echo $$ >"$state.pid"
exec /bin/sleep 60
EOF
printf '#!/bin/sh\nexec /bin/sleep 0.02\n' > "$T/bin/sleep"
printf '#!/bin/sh\nexit 0\n' | tee "$T/bin/uv" > "$T/bin/sync"
printf '#!/bin/sh\n[ "$1" != owner ] || echo "this machine: vm-$M"\n' > "$T/bin/salamander"
cat > "$T/bin/systemctl" <<'EOF'
#!/bin/sh
echo "$*" >>"$HOME/systemctl.log"
case "$*" in *"disable --now sala-watch.timer") rm -f "$HOME/timer.on" ;; esac
EOF
chmod +x "$T"/bin/*

# what a machine clones: an installer that records the commit it ran on and turns the timer on. main moves after the clone.
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com
git init -q -b main --bare "$T/origin.git"; git clone -q "$T/origin.git" "$T/work" 2>/dev/null
mkdir -p "$T/work/contrib/member"
cat > "$T/work/contrib/member/install.sh" <<'EOF'
#!/bin/sh
git -C "$(dirname "$0")/../.." rev-parse HEAD >"$HOME/installed"
mkdir -p "$HOME/.config/salamander"; : >>"$HOME/.config/salamander/config"; : >"$HOME/timer.on"
[ ! -e "$S/install-fails-$M" ]
EOF
chmod +x "$T/work/contrib/member/install.sh"
git -C "$T/work" add contrib && git -C "$T/work" commit -qm old && git -C "$T/work" push -q origin HEAD:main || exit 1
git clone -q "$T/origin.git" "$T/clone" || exit 1
OLD=$(git -C "$T/work" rev-parse HEAD)
git -C "$T/work" commit -q --allow-empty -m new && git -C "$T/work" push -q origin HEAD:main || exit 1
NEW=$(git -C "$T/work" rev-parse HEAD)

reset() {  # a fresh pair of machines, clean, each the VM its name says
    rm -rf -- "${T:?}/s" "${T:?}/guard" "${T:?}/out" "${T:?}/node-a" "${T:?}/node-b"; mkdir -p "$T/s" "$T/guard" "$T/node-a" "$T/node-b"
    cp -R "$T/clone" "$T/node-a/salamander"; cp -R "$T/clone" "$T/node-b/salamander"
    echo ID-A >"$T/s/uuid-a"; echo ID-B >"$T/s/uuid-b"
}
run() {  # <scene> <arguments…>
    local scene=$1; shift
    OUTPUT=$(env HOME="$T/home" TMPDIR="$T/scr" T="$T" S="$T/s" SCENE="$scene" PATH="$T/bin:$PATH" \
        timeout 60 bash "$R" --key k --a vm-a=addr-a --b vm-b=addr-b --server server.test:1 --out "$T/out" "$@" 2>&1); RC=$?
}
verdicts() { cut -f3 "$T/out/results.tsv" 2>/dev/null | tr '\n' ' '; }
TWO="after-commit:kill after-finish:lose-b"

echo "== a run with nothing wrong passes"
reset; run none --only "$TWO"
[ "$RC" = 0 ] && [ "$(verdicts)" = "PASS PASS " ] && ok "two cases, two PASS" || bad "rc=$RC $(verdicts)— $OUTPUT"
[ -s "$T/s/curl.log" ] && ! grep -q '/main/' "$T/s/curl.log" && ok "the stand-in's files are fetched at a commit" || bad "fetched: $(cat "$T/s/curl.log")"

echo "== a destination point stops the receiving run on B, and its stop file is emptied after"
reset; run none --only dest-mid-install:kill
[ "$RC" = 0 ] && [ "$(verdicts)" = "PASS " ] && [ -f "$T/s/b.rehearsal.stop" ] && [ ! -s "$T/s/b.rehearsal.stop" ] &&
    ok "stopped on B: PASS" || bad "rc=$RC $(verdicts)— $OUTPUT"

echo "== a move that was not stopped at its point fails the case, though it ends as expected"
for scene in nostop early; do
    for point in after-commit dest-mid-install; do
        reset; run "$scene" --only "$point:kill"
        [ "$RC" = 1 ] && grep -q "not stopped at $point" <<<"$OUTPUT" && ok "$scene at $point: FAIL" || bad "$scene at $point: rc=$RC $(verdicts)— $OUTPUT"
    done
done

echo "== each mode cuts the power of the machines it names, waits for them, and holds the forward to B open again after A"
while IFS='|' read -r mode want; do
    reset; run none --only "after-commit:$mode"
    got=$(tr '\n' ' ' <"$T/s/power.log")
    [ "$RC" = 0 ] && [ "$got" = "$want " ] && ok "$mode" || bad "$mode: rc=$RC, $got— $OUTPUT"
done <<'MODES'
kill|forward
lose-a|forward destroy vm-a start vm-a up a forward
lose-b|forward destroy vm-b start vm-b up b
lose-both|forward destroy vm-a start vm-a destroy vm-b start vm-b up a up b forward
MODES

echo "== a case with no PASS line is not a passed run, though nothing was counted as failed"
reset; mkdir -p "$T/out"; ln -s /dev/null "$T/out/results.tsv"   # the verdict's line is lost
run none --only after-commit:kill
[ "$RC" = 1 ] && grep -q '1 cases asked, 0 passed, 0 failed' <<<"$OUTPUT" && ok "exit 1" || bad "rc=$RC — $OUTPUT"

echo "== no answer to a probe right after the stop fails that case, and the next one still runs"
reset; run empty --only "$TWO"
[ "$RC" = 1 ] && [ "$(verdicts)" = "FAIL FAIL " ] && ok "both ran, both FAIL" || bad "rc=$RC $(verdicts)— $OUTPUT"

echo "== two live copies at one check fail the case, whatever a later check shows"
reset; run two --only after-commit:kill
[ "$RC" = 1 ] && [ "$(verdicts)" = "FAIL " ] && ok "two at a tick: FAIL" || bad "rc=$RC $(verdicts)— $OUTPUT"

echo "== a second claude under the session's name counts"
mkdir -p "$T/bhome/.claude/sessions" "$T/bhome/.local/share/fake"
cp "$(command -v bash)" "$T/bhome/.local/share/fake/claude"
for _ in 1 2; do "$T/bhome/.local/share/fake/claude" -c 'read -r -t 120 <> <(:)' 8<&- >/dev/null 2>&1 & PIDS+=("$!"); done
echo "${PIDS[*]}" >"$T/pids"
reset; run name --only after-commit:kill
[ "$RC" = 1 ] && grep -q '2 claudes' <<<"$OUTPUT" && ok "counted by name: FAIL" || bad "rc=$RC $(verdicts)— $OUTPUT"

echo "== a case that would inject nothing is refused before any machine is touched"
for only in after-commit:lose-c after-comit:kill after-commit ' ' ''; do
    reset; run none --only "$only"
    [ "$RC" = 2 ] && [ ! -e "$T/s/ssh.log" ] && ok "--only '$only' refused" || bad "--only '$only': rc=$RC — $OUTPUT"
done

refused() {  # <what> — the last run ended at a guard: nothing installed, no case, no power cut
    [ "$RC" = 2 ] && [ ! -e "$T/out/results.tsv" ] && [ ! -e "$T/s/curl.log" ] && [ ! -e "$T/s/power.log" ] && ok "$1: refused" || bad "$1: rc=$RC — $OUTPUT"
}
echo "== a machine that holds what the run would overwrite, or is not the one named"
for held in .config/stackshot/stackshot.toml .config/stackshot/secrets/client.token .ssh/authorized_keys .local/bin/claude; do
    reset; mkdir -p "$T/guard/$(dirname "$held")"; echo x >"$T/guard/$held"
    run none --only after-commit:lose-b; refused "$held"
done
reset; mkdir -p "$T/guard/.local/bin"; ln -s /nowhere "$T/guard/.local/bin/claude"
run none --only after-commit:lose-b; refused "a claude link"
reset; run none --only after-commit:lose-b --reuse; refused "--reuse without the setup's mark"
marked() { : >"$T/node-a/.move-rehearsal"; : >"$T/node-b/.move-rehearsal"; }   # two machines set up before
reset; marked; run none --only after-commit:lose-b --reuse
[ "$RC" = 0 ] && [ ! -e "$T/node-a/installed" ] && [ ! -e "$T/node-b/installed" ] && ok "--reuse with the mark runs, nothing installed again" || bad "--reuse with the mark: rc=$RC — $OUTPUT"
for pair in "main $NEW" "refs/heads/main $NEW" "origin/main $NEW" "$OLD $OLD"; do
    read -r ref want <<<"$pair"
    reset; marked; run none --only after-commit:kill --reuse --ref "$ref"
    good=$([ "$RC" = 0 ] && echo 1)
    for m in a b; do
        [ "$(cat "$T/node-$m/installed" 2>/dev/null)" = "$want" ] && grep -qx -- '--user restart sala-follow.service' "$T/node-$m/systemctl.log" &&
            [ -e "$T/node-$m/.move-rehearsal" ] && [ ! -e "$T/node-$m/timer.on" ] || good=""
    done
    [ -n "$good" ] && ok "--reuse --ref $ref installs that commit on both" || bad "--reuse --ref $ref: rc=$RC — $OUTPUT"
done
for failure in packages-fail-b install-fails-a install-fails-b; do
    reset; marked; : >"$T/s/$failure"; run none --only after-commit:kill --reuse --ref main; first=$RC
    rm -f "$T/s/$failure"; run none --only after-commit:kill --reuse
    [ "$first" = 2 ] && [ "$RC" = 2 ] && grep -q 'not a machine this script set up' <<<"$OUTPUT" && [ ! -e "$T/node-a/timer.on" ] && [ ! -e "$T/node-b/timer.on" ] &&
        ok "$failure: a later --reuse refuses, the timer off" || bad "$failure: rc=$first then $RC — $OUTPUT"
done
reset; echo ID-OTHER >"$T/s/uuid-b"; run none --only after-commit:lose-b; refused "another machine at B's address"

[ "$fail" = 0 ] && echo "moverehearsal: all passed" || echo "moverehearsal: FAILED"
exit "$fail"
