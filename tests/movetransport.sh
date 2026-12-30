#!/usr/bin/env bash
# The transport of `salamander move` (bin/sala-move-ssh, bin/sala-move-recv, docs/move-transport.md), against a stand-in salamander that records what it is run with.
#  - the sender runs ssh with its own configuration and no agent or forwarding, to the machine and to a jump host, and runs nothing for a command line that is not move-recv's;
#  - the forced command runs move-recv for the four command lines and refuses a shell, another verb, another program and every injection;
#  - over a real sshd, when there is one here (SALA_TEST_SSHD names it): the same refusals, the bytes both ways, a jump host and a connection cut mid-stream.
# SAFETY: the only processes killed are the test's own sshd and ssh client, by pid, after checking /proc/<pid>/exe. Everything is under one mktemp -d.
# Usage: bash tests/movetransport.sh (exit 0 = pass)
set -u
unset SSH_ORIGINAL_COMMAND SALA_MOVE_SSH_CONFIG
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
BASE=$(mktemp -d) || exit 1
case "$BASE" in /tmp/*|"${TMPDIR:-/tmp}"/*) ;; *) echo "movetransport: not a temporary directory ($BASE) - refusing to run"; exit 1;; esac
exec {BASE_FD}<"$BASE" && flock -n "$BASE_FD"   # held while the suite runs, so an age sweep of /tmp leaves the folder
SSHD_PID=""; SSHD_BIN=""; fail=0
own_kill() { [ -n "$1" ] && [ "$2" -ef "/proc/$1/exe" ] && kill "$1" 2>/dev/null; }
cleanup() { own_kill "$SSHD_PID" "$SSHD_BIN"; rm -rf "$BASE"; }
trap cleanup EXIT

U=01234567-89ab-cdef-0123-456789abcdef
# the receiving checkout: the real gate and its argument check, beside a stand-in salamander
mkdir -p "$BASE/co/bin" "$BASE/co/lib" "$BASE/path"
cp "$ROOT/bin/sala-move-recv" "$ROOT/bin/sala-move-send" "$BASE/co/bin/"; cp "$ROOT/lib/move-args.sh" "$BASE/co/lib/"
cat > "$BASE/co/bin/salamander" <<EOF
#!/bin/bash
printf '%s\n' "\$@" > "$BASE/ran"
printf '%s\n' "LANG=\${LANG-}" "LC_ALL=\${LC_ALL-}" "LC_TIME=\${LC_TIME-}" "agent=\${SSH_AUTH_SOCK-}" "asked=\${SSH_ORIGINAL_COMMAND-}" "tty=\$([ -t 0 ] && echo yes || echo no)" > "$BASE/env"
case "\$3" in cut) echo started > "$BASE/started"; cat > "$BASE/got"; echo end > "$BASE/ended" ;; fail) exit 7 ;; *) tee "$BASE/got" | sha256sum | cut -d' ' -f1 ;; esac
EOF
chmod +x "$BASE/co/bin/salamander" "$BASE/co/bin/sala-move-recv"
GATE="$BASE/co/bin/sala-move-recv"
ran() { [ -e "$BASE/ran" ] && tr '\n' ' ' < "$BASE/ran"; }
gate() { rm -f "$BASE/ran" "$BASE/env" "$BASE/got"; SSH_ORIGINAL_COMMAND=$1 "$GATE" 2>&1 </dev/null; }

echo "== the forced command: the four command lines"
for line in "check s-1.x_y" "stage s $U" "finish s $U" "discard s $U"; do
    out=$(gate "$line"); rc=$?
    [ "$rc" = 0 ] && [ "$(ran)" = "move-recv $line " ] && ok "runs move-recv $line" || bad "$line (rc=$rc): $out / $(ran)"
done
head -c 70000 /dev/urandom > "$BASE/blob"; rm -f "$BASE/got"
out=$(SSH_ORIGINAL_COMMAND="stage s $U" "$GATE" < "$BASE/blob")
[ "$out" = "$(sha256sum < "$BASE/blob" | cut -d' ' -f1)" ] && cmp -s "$BASE/blob" "$BASE/got" && ok "stdin and stdout pass through, byte for byte" || bad "stream: $out"
SSH_ORIGINAL_COMMAND="check fail" "$GATE" </dev/null >/dev/null 2>&1; [ $? = 7 ] && ok "the exit status is move-recv's" || bad "exit status"
out=$(LANG=xx_XX LC_TIME=C.UTF-8 gate "check s")
grep -qx 'LC_TIME=' "$BASE/env" && grep -qx 'LANG=C.UTF-8' "$BASE/env" && grep -qx 'asked=' "$BASE/env" && ok "a caller's locale and command line do not reach salamander" || bad "env: $(cat "$BASE/env")"

echo "== the forced command: refusals"
refused() {  # <what> <command line the caller asked for>
    local out rc; out=$(gate "$2"); rc=$?
    [ "$rc" = 126 ] && has "$out" refused && [ ! -e "$BASE/ran" ] && [ ! -e "$BASE/pwned" ] && ok "refused: $1" || bad "$1 (rc=$rc): $out / $(ran)"
}
refused "a shell (no command)" ""
out=$("$GATE" 2>&1); [ $? = 126 ] && has "$out" "no shell" && [ ! -e "$BASE/ran" ] && ok "refused: a shell (nothing asked)" || bad "unset: $out"
refused "bash" "bash"
refused "a program with a command" "sh -c id"
refused "sftp" "/usr/lib/openssh/sftp-server"
refused "scp" "scp -t /tmp/x"
refused "rsync" "rsync --server . x"
refused "another verb" "move s $U"
refused "settle" "move --settle s"
refused "the verb with its program name" "salamander move-recv check s"
refused "move-recv spelled out" "move-recv check s"
refused "a verb in capitals" "CHECK s"
refused "a second command" "check s; touch $BASE/pwned"
refused "and-and" "check s && touch $BASE/pwned"
refused "a pipe" "check s | touch $BASE/pwned"
refused "a redirection" "check s > $BASE/pwned"
refused "command substitution" "check s\$(touch $BASE/pwned)"
refused "substitution as the transfer" "stage s \$(touch $BASE/pwned)"
refused "backticks" "check \`touch $BASE/pwned\`"
refused "a variable" 'check $HOME'
refused "a glob" 'check *'
refused "quotes" 'check "s"'
refused "a second line" "check s"$'\n'"touch $BASE/pwned"
refused "a trailing newline" "check s"$'\n'
refused "a tab between words" "check"$'\t'"s"
refused "a doubled space" "check  s"
refused "a leading space" " check s"
refused "a trailing space" "check s "
refused "an option as the name" "check --help"
refused "a path as the name" "check ../s"
refused "a slash in the name" "check a/b"
refused "a hidden name" "check .s"
refused "a name outside ASCII" "check s$(printf '\xc3\xa9')"
refused "no name" "check"
refused "a word after check" "check s x"
refused "no transfer" "stage s"
refused "a short transfer" "finish s 1234"
refused "a transfer in capitals" "discard s ${U^^}"
refused "a fourth word" "finish s $U x"
out=$(SSH_ORIGINAL_COMMAND="check s" "$GATE" check s 2>&1); [ $? = 126 ] && [ ! -e "$BASE/pwned" ] && ok "refused: arguments of its own (a key line that adds some)" || bad "own args: $out"

echo "== the sending side's forced command (a driven move)"
SGATE="$BASE/co/bin/sala-move-send"; chmod +x "$SGATE"
S64=$(printf 'a%.0s' {1..64})
sgate() { rm -f "${BASE:?}/ran"; SSH_ORIGINAL_COMMAND=$1 "$SGATE" 2>&1 </dev/null; }
for line in "status s" "offer s box-2" "pack s box-2 $U" "commit s $U $S64" "abort s" "close s $U"; do
    out=$(sgate "$line"); rc=$?
    [ "$rc" = 0 ] && [ "$(ran)" = "move-send $line " ] && ok "runs move-send ${line%% *}" || bad "$line (rc=$rc): $out / $(ran)"
done
for line in "" "bash" "check s" "stage s $U" "finish s $U" "move s" "move-send status s" "status s; id" "offer s -x" "offer s ../x" "pack s box-2 1234" "commit s $U abc" "close s"; do
    out=$(sgate "$line"); rc=$?
    [ "$rc" = 126 ] && has "$out" refused && [ ! -e "$BASE/ran" ] && ok "refused on the sending side: '$line'" || bad "'$line' (rc=$rc): $out / $(ran)"
done
for line in "status s" "offer s box-2" "pack s box-2 $U" "abort s" "close s $U"; do
    out=$(gate "$line"); rc=$?
    [ "$rc" = 126 ] && [ ! -e "$BASE/ran" ] && ok "the receiving key runs no ${line%% *}" || bad "recv ran $line (rc=$rc): $out"
done

echo "== the sender"
printf '#!/bin/bash\nprintf "%%s\\n" "$@" > "%s/argv"; cat > "%s/stdin"; echo answer; exit "${FAKE_RC:-0}"\n' "$BASE" "$BASE" > "$BASE/path/ssh"; chmod +x "$BASE/path/ssh"
: > "$BASE/conf"
export XDG_STATE_HOME="$BASE/state"; USED="$XDG_STATE_HOME/salamander/move-ssh.used"   # the file ssh is given: the settings that always hold, then conf
send() { rm -f "$BASE/argv"; PATH="$BASE/path:$PATH" SALA_MOVE_SSH_CONFIG="$BASE/conf" "$ROOT/bin/sala-move-ssh" "$@" 2>&1; }
out=$(echo bytes | send box-2 stage s "$U"); rc=$?; argv=$(tr '\n' ' ' < "$BASE/argv")
[ "$rc" = 0 ] && [ "$out" = answer ] && [ "$(cat "$BASE/stdin")" = bytes ] && [ "$argv" = "-F $USED -T -a -x -- sala-move-box-2 stage s $U " ] && [ "$(stat -c %a "$USED")" = 600 ] && ok "ssh gets the configuration, the host and the words" || bad "send (rc=$rc): $out / $argv"
# a jump host is reached by a second ssh, which is handed the -F file and no option of the command line: what ssh makes of that file for each of the two
SSH=$(command -v ssh || true)
if [ -z "$SSH" ]; then echo "  skip no ssh here"
else
    printf '%s\n' "Host jump sala-move-box-2" "    HostName host.example.test" "    IdentityFile $BASE/key" "    BatchMode no" "    StrictHostKeyChecking no" "    IdentitiesOnly no" "    IdentityAgent $BASE/agent" \
        "    ForwardAgent yes" "    ForwardX11 yes" "    Tunnel yes" "    ControlPath $BASE/shared" "    PermitLocalCommand yes" "    RemoteCommand id" "    GSSAPIDelegateCredentials yes" \
        "Host sala-move-box-2" "    ProxyJump jump" > "$BASE/conf"
    echo | send box-2 check s >/dev/null; mapfile -t A < "$BASE/argv"
    for h in jump sala-move-box-2; do
        if [ "$h" = jump ]; then got=$("$SSH" -G "${A[@]:0:2}" "$h" 2>/dev/null); else got=$("$SSH" -G "${A[@]:0:${#A[@]}-3}" "$h" 2>/dev/null); fi; miss=""
        for o in "batchmode yes" "stricthostkeychecking true" "identitiesonly yes" "identityagent none" "forwardagent no" "forwardx11 no" "tunnel false" "clearallforwardings yes" "permitlocalcommand no" "gssapidelegatecredentials no" "identityfile $BASE/key"; do
            grep -qxF -- "$o" <<< "$got" || miss+=" $o;"
        done
        ! grep -qE '^(controlpath|remotecommand) ' <<< "$got" || miss+=" a shared connection or a command;"
        [ -n "$got" ] && [ -z "$miss" ] && ok "$h: no agent, forwarding, shared connection or unknown host key, whatever the file asks" || bad "$h: missing:$miss"
    done
    : > "$BASE/conf"
fi
echo | send box-2 status s >/dev/null; argv=$(tr '\n' ' ' < "$BASE/argv")
has "$argv" "-- sala-move-send-box-2 status s " && ok "a sending verb goes to the sending side's host entry" || bad "send host: $argv"
echo | FAKE_RC=255 send box-2 check s >/dev/null; [ $? = 255 ] && ok "a lost connection is ssh's status" || bad "status"
nosend() {  # <what> <args…>
    local what=$1 out rc; shift; out=$(send "$@" </dev/null); rc=$?
    [ "$rc" = 2 ] && [ ! -e "$BASE/argv" ] && ok "not sent: $what" || bad "$what (rc=$rc): $out"
}
nosend "an option as the machine" -oProxyCommand=id check s
nosend "a machine with a space" "a b" check s
nosend "no verb" box-2
nosend "another verb" box-2 move s
nosend "an injected name" box-2 check 's;id'
nosend "two words in one argument" box-2 check 's x'
nosend "an option as the name" box-2 check --settle
nosend "a bad transfer" box-2 stage s '$(id)'
rm "$BASE/conf"; nosend "no configuration" box-2 check s

echo "== over sshd"
SSHD_BIN=${SALA_TEST_SSHD:-$(PATH="$PATH:/usr/sbin" command -v sshd || true)}
if [ -z "$SSHD_BIN" ]; then
    echo "  skip no sshd here"
else
    S="$BASE/sshd"; mkdir -m 700 "$S"
    ssh-keygen -q -t ed25519 -N '' -f "$S/hostkey" && ssh-keygen -q -t ed25519 -N '' -f "$S/move" && ssh-keygen -q -t ed25519 -N '' -f "$S/jump" || exit 1
    { echo "restrict,command=\"$GATE\" $(cat "$S/move.pub")"; echo "restrict,port-forwarding,command=\"/bin/false\" $(cat "$S/jump.pub")"; } > "$S/authorized_keys"
    for try in 1 2 3 4 5; do
        PORT=$((20000 + RANDOM % 20000))
        printf '%s\n' "Port $PORT" "ListenAddress 127.0.0.1" "HostKey $S/hostkey" "AuthorizedKeysFile $S/authorized_keys" "PidFile $S/pid" "StrictModes no" "UsePAM no" \
            "PasswordAuthentication no" "KbdInteractiveAuthentication no" "AcceptEnv LANG LC_*" "Subsystem sftp internal-sftp" ${SALA_TEST_SSHD_EXTRA:+"$SALA_TEST_SSHD_EXTRA"} > "$S/sshd_config"
        "$SSHD_BIN" -D -f "$S/sshd_config" -E "$S/log" & SSHD_PID=$!
        sleep 1; kill -0 "$SSHD_PID" 2>/dev/null && break
        SSHD_PID=""
    done
    [ -n "$SSHD_PID" ] || { bad "sshd did not start: $(tail -5 "$S/log")"; exit 1; }
    awk '{print "sala-move-box-2 " $1 " " $2; print "jump-host " $1 " " $2}' "$S/hostkey.pub" > "$S/known"
    cat > "$BASE/conf" <<EOF
Host jump
    HostName 127.0.0.1
    Port $PORT
    User $(id -un)
    IdentityFile $S/jump
    IdentitiesOnly yes
    UserKnownHostsFile $S/known
    HostKeyAlias jump-host
Host sala-move-box-2
    HostName 127.0.0.1
    Port $PORT
    User $(id -un)
    IdentityFile $S/move
    UserKnownHostsFile $S/known
    HostKeyAlias sala-move-box-2
    ProxyJump jump
    ForwardAgent yes
    LocalForward 127.0.0.1:1 127.0.0.1:2
EOF
    T() { SALA_MOVE_SSH_CONFIG="$BASE/conf" "$ROOT/bin/sala-move-ssh" box-2 "$@"; }
    rm -f "$BASE/ran" "$BASE/got"
    out=$(T stage s "$U" < "$BASE/blob" 2>"$S/err"); rc=$?
    [ "$rc" = 0 ] && [ "$out" = "$(sha256sum < "$BASE/blob" | cut -d' ' -f1)" ] && cmp -s "$BASE/blob" "$BASE/got" && ok "through the jump host: the bytes arrive and the answer returns" || bad "sshd stage (rc=$rc): $out $(cat "$S/err")"
    grep -qx 'agent=' "$BASE/env" && grep -qx 'tty=no' "$BASE/env" && ok "no agent and no terminal there, whatever the file asks" || bad "env: $(cat "$BASE/env")"
    # the jump host's key is one nobody has checked, and the file says to take it
    cp "$BASE/conf" "$S/conf.good"; : > "$S/unknown"
    sed "0,/UserKnownHostsFile/s|UserKnownHostsFile .*|UserKnownHostsFile $S/unknown\n    StrictHostKeyChecking no|" "$S/conf.good" > "$BASE/conf"; rm -f "$BASE/ran"
    out=$(T check s </dev/null 2>&1); rc=$?
    [ "$rc" = 255 ] && [ ! -e "$BASE/ran" ] && [ ! -s "$S/unknown" ] && ok "an unknown jump host is refused, whatever the file asks" || bad "unknown jump host (rc=$rc): $out"
    mv "$S/conf.good" "$BASE/conf"
    # a caller that holds the move key and calls ssh itself, asking for everything
    raw() { rm -f "$BASE/ran" "$BASE/env"; ssh -F "$BASE/conf" -o BatchMode=yes -o ClearAllForwardings=yes "$@" 2>&1; }
    denied() {  # <what> <text that shows who refused> <ssh args…>: the key was accepted, and nothing ran
        local what=$1 want=$2 out rc; shift 2; out=$(raw "$@" </dev/null); rc=$?
        [ "$rc" != 0 ] && has "$out" "$want" && [ ! -e "$BASE/ran" ] && [ ! -e "$BASE/pwned" ] && ok "over sshd, refused: $what" || bad "$what (rc=$rc): $out / $(ran)"
    }
    denied "a shell" "no shell here" sala-move-box-2
    denied "a shell with a terminal" "PTY allocation request failed" -tt sala-move-box-2
    denied "a command" "not a move-recv command" sala-move-box-2 "touch $BASE/pwned"
    denied "a second command after a verb" "not a move-recv command" sala-move-box-2 "check s; touch $BASE/pwned"
    out=$(raw -s sala-move-box-2 sftp </dev/null); rc=$?   # the forced command runs instead of the sftp server
    [ "$rc" = 126 ] && [ ! -e "$BASE/ran" ] && ok "over sshd, refused: sftp" || bad "sftp (rc=$rc): $out / $(ran)"
    out=$(echo x | timeout 20 ssh -F "$BASE/conf" -o BatchMode=yes -o ClearAllForwardings=yes -W "127.0.0.1:$PORT" sala-move-box-2 2>&1)
    has "$out" "administratively prohibited" && ! has "$out" "SSH-2.0" && ok "over sshd, refused: a forwarded connection" || bad "forwarding: $out"
    rm -f "$BASE/env"   # ssh-agent runs the client as its child and ends with it
    out=$(ssh-agent -a "$S/agent" ssh -F "$BASE/conf" -o BatchMode=yes -o ClearAllForwardings=yes -A sala-move-box-2 check s </dev/null 2>&1)
    grep -qx 'agent=' "$BASE/env" 2>/dev/null && ok "over sshd: an agent asked for is not given" || bad "agent: $out"
    out=$(raw -o SetEnv="LC_TIME=C.UTF-8" sala-move-box-2 check s </dev/null)
    grep -qx 'LC_TIME=' "$BASE/env" 2>/dev/null && ok "over sshd: a locale sent along is dropped" || bad "locale: $out"
    # cut mid-stream: the client dies with half the bundle sent
    rm -f "$BASE/started" "$BASE/ended" "$BASE/got"; mkfifo "$S/fifo"
    exec {W}<>"$S/fifo"
    ssh -F "$BASE/conf" -o BatchMode=yes -o ClearAllForwardings=yes sala-move-box-2 stage cut "$U" < "$S/fifo" >/dev/null 2>&1 {W}>&- & CUT=$!
    waitfor "[ -e '$BASE/started' ]" 80; head -c 4000 "$BASE/blob" >&"$W"
    waitfor "[ -s '$BASE/got' ]" 80
    own_kill "$CUT" "$(command -v ssh)"; wait "$CUT"; rc=$?; exec {W}>&-
    waitfor "[ -e '$BASE/ended' ]" 80
    [ "$rc" != 0 ] && [ -e "$BASE/ended" ] && [ "$(wc -c < "$BASE/got")" -le 4000 ] && ok "a cut stage: the sender fails and the receiver reads the end of a short stream" || bad "cut (rc=$rc, ended=$([ -e "$BASE/ended" ] && echo yes || echo no))"
    own_kill "$SSHD_PID" "$SSHD_BIN"; wait "$SSHD_PID" 2>/dev/null; SSHD_PID=""
    out=$(T check s </dev/null 2>&1); [ $? = 255 ] && ok "an unreachable machine: status 255" || bad "down: $out"
fi

[ "$fail" = 0 ] && echo "PASS" || { echo "FAIL"; exit 1; }
