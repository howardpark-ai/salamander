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
    *DEBIAN_FRONTEND*) exit 0 ;;
esac
script=$(cat)
case "$script" in
    *sala-restore.service*) echo "up $m" >>"$S/power.log" ;;
    *": > /dev/shm/rehearsal."*) HOME="$T/guard" PATH=/usr/bin:/bin bash <<<"${script//\/dev\/shm\//$S\/$m.}"; exit ;;   # the stop and hit files, per machine
    *"git -C salamander fetch"*) echo "$m $(sed -n 's/.*checkout -q --detach //p' <<<"$script" | head -1)" >>"$S/ref.log" ;;
    *"echo clean"*|*"[ -f .move-rehearsal ]"*) HOME="$T/guard" PATH=/usr/bin:/bin bash <<<"$script"; exit ;;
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
chmod +x "$T"/bin/*

reset() {  # a fresh pair of machines, clean, each the VM its name says
    rm -rf -- "${T:?}/s" "${T:?}/guard" "${T:?}/out"; mkdir -p "$T/s" "$T/guard"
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
for point in after-commit dest-mid-install; do
    reset; run nostop --only "$point:kill"
    [ "$RC" = 1 ] && grep -q "not stopped at $point" <<<"$OUTPUT" && ok "$point: FAIL" || bad "$point: rc=$RC $(verdicts)— $OUTPUT"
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
reset; : >"$T/guard/.move-rehearsal"; run none --only after-commit:lose-b --reuse
[ "$RC" = 0 ] && [ ! -e "$T/s/ref.log" ] && ok "--reuse with the mark runs, the checkouts left as they are" || bad "--reuse with the mark: rc=$RC — $OUTPUT"
reset; : >"$T/guard/.move-rehearsal"; run none --only after-commit:kill --reuse --ref some-ref
got=$(tr '\n' ' ' <"$T/s/ref.log" 2>/dev/null)
[ "$RC" = 0 ] && [ "$got" = "a some-ref b some-ref " ] && ok "--reuse with --ref checks that ref out on both" || bad "--reuse --ref: rc=$RC, $got— $OUTPUT"
reset; echo ID-OTHER >"$T/s/uuid-b"; run none --only after-commit:lose-b; refused "another machine at B's address"

[ "$fail" = 0 ] && echo "moverehearsal: all passed" || echo "moverehearsal: FAILED"
exit "$fail"
