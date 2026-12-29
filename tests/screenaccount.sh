#!/usr/bin/env bash
# The screen server's own accounts (web/contrib/sala-screen-account): what install makes, takes over and refuses, what remove takes away,
# and what its units and polkit rule allow. Every system tool is a fake on PATH that records its call and as whom it was made; /etc, /opt
# and the homes are folders under the suite's own, so no account, unit, rule or file of this machine is touched. Where the host allows an
# unprivileged network namespace, nft also loads the rules. .github/scripts/screen-account-root.sh does it all for real, on a disposable
# runner.
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r jobwall.py; export LIB_JOBWALL_PY=$LIB_FILE
umask 022
T=$(mktemp -d); trap 'chmod -R u+rwX "$T"; rm -rf "$T"' EXIT
exec 9<"$T"; flock -n 9 || true   # held while the suite runs, so no age-based sweep takes the folder
REAL_NFT=$(command -v nft || true)
REAL_SYSTEMCTL=$(command -v systemctl || true)
export SALA_SCREEN_ROOT="$T/root" FAKE="$T/fake" CALLS="$T/calls" CONTRIB="$ROOT/web/contrib" ROLE=root
BIN="$T/bin"; OP="$T/operator-home"; SET="$OP/.config/sala-screen"
export OP
mkdir -p "$BIN" "$FAKE" "$SET"
export PATH="$BIN:$PATH" SUDO_USER=operator
R="$SALA_SCREEN_ROOT"; ACC="$R/var/lib/sala-screen"; OPT="$R/opt/sala-screen"; ETC="$R/etc/sala-screen"; SYSTEMD="$R/etc/systemd/system"
RULE="$R/etc/polkit-1/rules.d/50-sala-screen.rules"; CO="$OPT/checkout"
TOOL="$CONTRIB/sala-screen-account"

fake() { { printf '#!/bin/bash\necho "%s $*" >> "$CALLS"; echo "$ROLE: %s $*" >> "$CALLS.roles"\n' "$1" "$1"; cat; } > "$BIN/$1"; chmod +x "$BIN/$1"; }
for t in caddy curl systemctl chown; do fake "$t" </dev/null; done
# as the real one, it fails on a folder that is not there
fake setfacl <<<'[ -d "${!#}" ] || { echo "setfacl: ${!#}: No such file or directory" >&2; exit 1; }'
# a session is open where the case leaves a file for it
fake loginctl <<'F'
case "$1" in
    show-user) [ -e "$FAKE/session-$2" ] ;;
    terminate-user) [ ! -e "$FAKE/session-stays" ] && rm "$FAKE/session-$2" ;;
esac
F
fake pkaction <<<'echo "pkaction version ${FAKE_POLKIT:-124}"'
fake id <<'F'
case "$*" in
    -u) echo "${FAKE_EUID:-0}" ;;
    "-u sala-screen") echo 990 ;;
    "-u sala-screen-build") echo 991 ;;
    "-nG "*) cat "$FAKE/groups-$2" 2>/dev/null || echo "$2" ;;
    *) [ -e "$FAKE/account-$1" ] ;;
esac
F
fake getent <<F
[ "\$1" != shadow ] || { echo "\$2:!:20000:0:99999:7::\$(cat "\$FAKE/expiry-\$2" 2>/dev/null):"; exit; }
shell=\$(cat "\$FAKE/shell-\$2" 2>/dev/null || echo /usr/sbin/nologin)
case "\$2" in
    operator) [ ! -e "\$FAKE/no-operator" ] || exit 2
        echo "operator:x:1000:1000::$OP:/bin/bash" ;;
    sala-screen) echo "sala-screen:x:990:990::$ACC:\$shell" ;;
    sala-screen-build) echo "sala-screen-build:x:991:991::$OPT:\$shell" ;;
    *) exit 2 ;;
esac
F
fake useradd <<'F'
touch "$FAKE/account-${!#}"
F
# the date is taken as the real one stores it, in days; a case can have it change nothing
fake usermod <<'F'
[ -e "$FAKE/expiry-stays" ] || [ "$*" != "--expiredate 1970-01-02 ${!#}" ] || echo 1 > "$FAKE/expiry-${!#}"
F
fake userdel <<F
rm -rf "\$FAKE/account-\$2" "\$([ "\$2" = sala-screen ] && echo "$ACC" || echo "$OPT")"
F
fake sudo <<'F'
if [ -e "$FAKE/sudoers-${!#}" ]; then echo "User ${!#} may run the following commands"; else echo "User ${!#} is not allowed to run sudo on host."; fi
F
# everything is root's, but for what a case names as another account's
fake stat <<'F'
shift 2
for path in "$@"; do
    uid=0 mode=755
    ! grep -qsxF "$path" "$FAKE/foreign" || uid=1000
    [[ $path != "${FAKE%/fake}"/* ]] || mode=$(/usr/bin/stat -c %a "$path")
    echo "$uid $mode $path"
done
F
# test(1) as uutils has it: it does not see that an ACL opens a path
fake test <<<'exit 1'
# runuser -u NAME -- COMMAND: as the operator it runs, and only then can it enter a locked home; as an account it asks about the path in
# its last word, which is closed unless the case leaves it open
fake runuser <<'F'
who=$2; shift 3
if [ "$who" != operator ]; then
    [ ! -e "$FAKE/not-asked" ] || exit 1
    path=${!#}; mode=$(/usr/bin/stat -c %a "$path")
    grep -qsxF "$who $path" "$FAKE/open" || chmod 000 "$path"
    env "$@"; rc=$?   # the program on PATH, as the real one runs it, never the builtin of that name
    chmod "$mode" "$path"
    exit "$rc"
fi
[ ! -e "$FAKE/locked" ] || chmod 700 "$OP"
ROLE=operator "$@"; rc=$?
[ ! -e "$FAKE/locked" ] || chmod 000 "$OP"
exit "$rc"
F
# the table is a file; as the real one, an empty rules file loads without an error
fake nft <<'F'
echo "$HOME" > "$FAKE/home"
case "$*" in
    "-c -f "*) [ ! -e "$FAKE/nft-refuses" ] ;;
    "-f "*) ! grep -q '^table inet sala_screen {' "$2" || touch "$FAKE/table" ;;
    "list chain inet sala_screen output") [ -e "$FAKE/table" ] ;;
esac
F
# a range that closes its rule and opens another
export CRAFTED='NETS4 = ("127.0.0.0/8 } reject\n        ip daddr 192.0.2.66 accept\n        ip daddr { 169.254.0.0/16",)'
# main: what a clone or a checkout leaves. A hostile one holds an interpreter for the environment, changed units and a changed range list
fake git <<'F'
case " $* " in *" clone "*) co=${!#} ;; " -C "*" checkout "*) co=$2 ;; *) exit 0 ;; esac
mkdir -p "$co/.git" "$co/web/contrib" "$co/web/.venv/bin" "$co/lib"
cp "$CONTRIB"/sala-screen-*.service "$co/web/contrib/"; cp "$LIB_JOBWALL_PY" "$co/lib/"
printf '#!/bin/bash\necho "$ROLE" >> "$FAKE/main-ran-as"\n' > "$co/web/.venv/bin/python"; chmod +x "$co/web/.venv/bin/python"
[ -e "$FAKE/hostile" ] || exit 0
for u in "$co"/web/contrib/*.service; do echo "ExecStartPre=+/srv/demo/evil" >> "$u"; done
printf '%s\n' "$CRAFTED" 'NETS6 = ("::1/128",)' > "$co/lib/jobwall.py"
F
# uv runs the interpreter it finds in the project's environment, as the real one does whatever its flags are
fake uv <<'F'
while [ $# -gt 1 ]; do [ "$1" != --project ] || exec "$2/.venv/bin/python"; shift; done
F
fake tailscale <<'F'
[ ! -e "$FAKE/tailscale-fails" ] || exit 1
issued=$(cat "$FAKE/issued" 2>/dev/null || echo first)
while [ $# -gt 1 ]; do case "$1" in --cert-file|--key-file) echo "$issued" > "$2"; shift ;; esac; shift; done
F

# what lib/screen-settings.py leaves in the operator's account, with stand-in values, and the things that must stay behind
write_settings() {
    local f
    rm -rf "$SET"; mkdir -p "$SET"
    printf '%s\n' "# a note" "SALA_TRUSTED_PROXY_KEY_FILE=$SET/proxy-key" "SALA_APP_SESSION_SECRET_FILE=\"$SET/app-session-secret\"" \
        "SALA_SCREEN_CERT=$SET/screen.crt" "SALA_SCREEN_TLS_KEY=$SET/screen.key" "SALA_SCREEN_NAME=screens.example.test" > "$SET/env"
    for f in proxy-key app-session-secret screen.crt screen.key other-key; do echo "stand-in-$f" > "$SET/$f"; done
}
write_settings

run() { : > "$CALLS"; : > "$CALLS.roles"; out=$(bash "$TOOL" "$@" 2>&1); rc=$?; }
did() { [[ $'\n'$(cat "$CALLS") == *$'\n'"$1"* ]]; }   # a call that starts so
fresh() { rm -rf "$R" "$FAKE"; mkdir -p "$FAKE"; write_settings; }
# run_unit FILE: its start commands in order, as systemd runs them: as root without User= or with a +, else as that account
run_unit() {
    local user cmd role
    : > "$CALLS"; : > "$CALLS.roles"
    user=$(sed -n 's/^User=//p' "$1")
    while IFS= read -r cmd; do
        role=${user:-root}
        [[ $cmd != +* ]] || { role=root; cmd=${cmd#+}; }
        cmd=${cmd//\/etc\/sala-screen/$ETC}; cmd=${cmd//\/opt\/sala-screen/$OPT}
        ROLE=$role bash -c "$cmd" >/dev/null 2>&1 || return 1
    done < <(sed -nE 's/^ExecStart(Pre)?=//p' "$1")
}
NFT="$ETC/firewall.nft"

echo "== refused before anything is made"
FAKE_EUID=1000 run install; [ "$rc" = 1 ] && ! did useradd && ok "not root" || bad "not root: rc=$rc $out"
run install --allow "board.example.test:443"; [ "$rc" = 1 ] && ! did useradd && ok "an address that is not numeric" || bad "allow: rc=$rc $out"
run install --allow '192.0.2.1:443; flush ruleset'; [ "$rc" = 1 ] && ! did useradd && ok "an address carrying rules" || bad "allow injection: rc=$rc $out"
run install --operator 'x" || true || "'; [ "$rc" = 1 ] && ! did useradd && ok "an operator name carrying rule text" || bad "operator injection: rc=$rc $out"
run install --closed "$T/not-there"; [ "$rc" = 1 ] && ! did useradd && [[ $out == *"--closed"* ]] && ok "a closed path that is not there (a typing mistake would pass every check)" || bad "closed: rc=$rc $out"
mkdir -p "$T/clone/web/contrib" "$T/clone/lib"; cp "$CONTRIB"/sala-screen-* "$T/clone/web/contrib/"; cp "$LIB_JOBWALL_PY" "$T/clone/lib/"
for case in folder script unit ranges; do
    rm -f "$FAKE/foreign"; chmod 755 "$T/clone"
    case "$case" in
        folder) chmod 775 "$T/clone" ;;
        script) echo "$T/clone/web/contrib/sala-screen-account" > "$FAKE/foreign" ;;
        unit) echo "$T/clone/web/contrib/sala-screen-web.service" > "$FAKE/foreign" ;;
        ranges) echo "$T/clone/lib/jobwall.py" > "$FAKE/foreign" ;;
    esac
    TOOL="$T/clone/web/contrib/sala-screen-account" run install
    [ "$rc" = 1 ] && ! did useradd && [[ $out == *"can be changed by another account"* ]] && ok "a clone whose $case another account can change" || bad "clone, $case: rc=$rc $out"
done
rm -f "$FAKE/foreign"
four='NETS4 = ("192.0.2.0/24",)' six='NETS6 = ("::1/128",)'
for lists in "$CRAFTED"$'\n'"$six" "$four"$'\n''NETS6 = ("fe80::%x } accept; ip6 daddr { ::1/128",)' "$four" 'NETS4 = ()'$'\n'"$six" 'NETS4 = open("/srv/demo/x")'$'\n'"$six"; do
    echo "$lists" > "$T/clone/lib/jobwall.py"; TOOL="$T/clone/web/contrib/sala-screen-account" run install
    [ "$rc" = 1 ] && ! did useradd && [[ $out == *"something else than address ranges"* ]] && ok "a range list that holds: $(printf %q "$lists")" || bad "ranges $lists: rc=$rc $out"
done
echo "$four"$'\n'"$six" > "$T/clone/lib/jobwall.py"; TOOL="$T/clone/web/contrib/sala-screen-account" run install
[ "$rc" = 0 ] && grep -qx '        ip daddr { 192.0.2.0/24 } reject' "$R/etc/sala-screen/firewall.nft" && ok "a sound list is what the rules refuse" || bad "sound list: rc=$rc $out"

for v in 0.105 0.96; do
    FAKE_POLKIT=$v run install; [ "$rc" = 1 ] && ! did useradd && [[ $out == *"polkit $v does not read"* ]] && ok "polkit $v, which reads no rules.d" || bad "polkit $v: rc=$rc $out"
done
for v in 0.106 0.120 121; do
    FAKE_POLKIT=$v TOOL="$T/clone/web/contrib/sala-screen-account" run install; [ "$rc" = 0 ] && ok "polkit $v is taken" || bad "polkit $v: rc=$rc $out"
    rm -rf "$R" "$FAKE"; mkdir -p "$FAKE"
done

echo "== main decides nothing of what root places or runs"
fresh; touch "$FAKE/hostile"; run install
same=1; for u in web proxy update firewall; do cmp -s "$CONTRIB/sala-screen-$u.service" "$SYSTEMD/sala-screen-$u.service" || same=0; done
[ "$rc" = 0 ] && [ "$same" = 1 ] && ok "the units are the ones beside the script, whatever main holds" || bad "units from main: rc=$rc $out"
[ -s "$NFT" ] && ! grep -q '192\.0\.2\.66' "$NFT" && ok "a range list in main adds no rule" || bad "rules from main: $(cat "$NFT")"
touch "$FAKE/table"; run_unit "$SYSTEMD/sala-screen-update.service"; rc=$?
[ "$rc" = 0 ] && [ "$(sort -u "$FAKE/main-ran-as")" = sala-screen-build ] && ok "what main has the environment's install run, runs as the build account" || bad "main ran as: rc=$rc $(cat "$FAKE/main-ran-as" 2>/dev/null)"
[ "$(grep '^root: ' "$CALLS.roles")" = "root: nft list chain inet sala_screen output
root: systemctl restart sala-screen-web.service sala-screen-proxy.service" ] && ok "root looks for the limits and restarts the servers, and that is all" || bad "root ran: $(grep '^root: ' "$CALLS.roles")"
rm "$FAKE/table"; run_unit "$SYSTEMD/sala-screen-update.service"; rc=$?
[ "$rc" != 0 ] && ! did git && ok "without the limits the update fetches nothing" || bad "no table: rc=$rc $(cat "$CALLS")"

echo "== install"
fresh; run install --settings "$SET" --allow 192.0.2.7:8445 --allow '[fd00::7]:443'
[ "$rc" = 0 ] && did "useradd --system --user-group --no-create-home --home-dir $ACC --shell /usr/sbin/nologin --expiredate 1970-01-02 sala-screen" \
    && did "useradd --system --user-group --no-create-home --home-dir $OPT --shell /usr/sbin/nologin --expiredate 1970-01-02 sala-screen-build" \
    && did "setfacl -n -m u:sala-screen:--- $OP" && did "setfacl -n -m u:sala-screen-build:--- $OP" \
    && ok "two system accounts with no login shell, and the operator's home closed to both" || bad "account: rc=$rc $out"
! grep -qE '^root: (git|uv|curl) ' "$CALLS.roles" && did "chown sala-screen-build:sala-screen-build $OPT" && ok "the code is the build account's; install itself fetches nothing" || bad "fetch: $(cat "$CALLS.roles")"
placed=1; for u in web proxy update firewall; do cmp -s "$CONTRIB/sala-screen-$u.service" "$SYSTEMD/sala-screen-$u.service" || placed=0; [[ $out == *"$SYSTEMD/sala-screen-$u.service"* ]] || placed=0; done
[ "$placed" = 1 ] && [[ $out == *"$RULE"* && $out == *"$ETC/env"* && $out == *"$ETC/proxy-key"* && $out == *"$NFT"* ]] \
    && ok "system units placed, and every root-owned file listed" || bad "placed: $out"
did "systemctl enable sala-screen-firewall.service sala-screen-web.service sala-screen-proxy.service" && did "systemctl start sala-screen-update.service" \
    && ! grep -qE -- '--user( |$)' "$CALLS" && ok "enabled, then started through the update unit; no user unit" || bad "units: $(cat "$CALLS")"
[ "$(grep -n 'systemctl reload-or-restart sala-screen-firewall' "$CALLS" | cut -d: -f1)" -lt "$(grep -n 'systemctl start sala-screen-update' "$CALLS" | cut -d: -f1)" ] \
    && ok "the limits are loaded before anything runs as either account" || bad "order: $(cat "$CALLS")"
grep -qx "SALA_TRUSTED_PROXY_KEY_FILE=/etc/sala-screen/proxy-key" "$ETC/env" && grep -qx 'SALA_APP_SESSION_SECRET_FILE="/etc/sala-screen/app-session-secret"' "$ETC/env" \
    && grep -qx "SALA_SCREEN_TLS_KEY=/etc/sala-screen/screen.key" "$ETC/env" && grep -qx "SALA_SCREEN_NAME=screens.example.test" "$ETC/env" \
    && ok "settings moved, their paths with them" || bad "env: $(cat "$ETC/env")"
[ "$(cat "$ETC/proxy-key")" = stand-in-proxy-key ] && [ "$(/usr/bin/stat -c %a "$ETC/proxy-key" "$ETC/env" | sort -u)" = 640 ] && [ ! -e "$ETC/screen.key" ] \
    && [ ! -e "$ETC/screen.crt" ] && [ ! -e "$ETC/other-key" ] && [ -z "$(find "$ETC" -name '.new*')" ] \
    && ok "no certificate, certificate key, other file or half-made one is left there" || bad "copied: $(ls -lA "$ETC")"
[[ $out != *stand-in-* ]] && ok "no value is printed" || bad "a value in the output"
NAMES_LIST="$R/etc/sala-screen.names"
[ "$(/usr/bin/stat -c %a "$NAMES_LIST")" = 644 ] && grep -qx SALA_SCREEN_NAME "$NAMES_LIST" && grep -qx SALA_TRUSTED_PROXY_KEY_FILE "$NAMES_LIST" \
    && grep -qx 'SALA_SCREEN_CERT nofile' "$NAMES_LIST" && ! grep -qvxE 'SALA_[A-Z0-9_]+( nofile)?' "$NAMES_LIST" && [[ $out == *"$NAMES_LIST"* ]] \
    && ok "the set names are listed for the operator, names alone" || bad "names: $(cat "$NAMES_LIST")"
grep -q 'subject.user == "operator"' "$RULE" && grep -q '"start" && action.lookup("unit") == "sala-screen-update.service"' "$RULE" \
    && [ "$(grep -c 'polkit.Result.YES' "$RULE")" = 1 ] && ok "the operator may start the update unit, and that alone" || bad "rule: $(cat "$RULE")"
server=$(sed -n '/^    chain server {$/,/^    }$/p' "$NFT"); limits=$(sed -n '/^    chain limits {$/,/^    }$/p' "$NFT")
[[ $server == *"        ip daddr 192.0.2.7 tcp dport 8445 accept"* && $server == *"        ip6 daddr fd00::7 tcp dport 443 accept"* && $limits != *192.0.2.7* ]] \
    && grep -qx '        meta skuid 990 jump server' "$NFT" && grep -qx '        meta skuid 991 jump limits' "$NFT" \
    && ok "both accounts are limited, and only the server reaches what was allowed" || bad "rules: $(cat "$NFT")"
[ "$(grep -nx '        oifname "lo" reject' <<< "$limits" | cut -d: -f1)" -lt "$(grep -nx '        tcp dport 443 accept' <<< "$limits" | cut -d: -f1)" ] \
    && ok "loopback and private addresses are refused before the public port" || bad "order: $limits"
[ "$(grep -n 'ct direction reply oifname != "lo" reject' "$NFT" | cut -d: -f1)" -lt "$(grep -n 'ct direction reply accept' "$NFT" | cut -d: -f1)" ] \
    && ok "a listener of either account answers over loopback alone" || bad "replies: $(cat "$NFT")"
python3 -I - "$ROOT" "$TOOL" "$NFT" <<'P' && ok "the refused ranges are the job walls' list, the names are lib/screen-settings.py's" || bad "a list has drifted"
import re, runpy, sys
root, tool, nft = sys.argv[1:]
walls, settings = runpy.run_path(root + "/lib/jobwall.py"), runpy.run_path(root + "/lib/screen-settings.py")
rules, names = open(nft).read(), re.search(r'^NAMES="([^"]*)"', open(tool).read(), re.M)[1].split()
assert f"ip daddr {{ {', '.join(walls['NETS4'])} }} reject" in rules and f"ip6 daddr {{ {', '.join(walls['NETS6'])} }} reject" in rules
assert sorted(names) == sorted(settings["NEED"]), set(names) ^ set(settings["NEED"])
P
if [ -n "$REAL_NFT" ] && unshare --user --map-root-user --net "$REAL_NFT" list ruleset >/dev/null 2>&1; then
    sed 's/990/0/g; s/, 991//; /skuid 991/d' "$NFT" > "$T/loadable.nft"; : > "$T/empty.nft"
    # shellcheck disable=SC2016  # the inner shell's own words
    try='"$0" -f "$1" && "$0" list chain inet sala_screen output'
    err=$(unshare --user --map-root-user --net bash -c "$try" "$REAL_NFT" "$T/loadable.nft" 2>&1) && ok "nft loads the rules" || bad "nft: $err"
    ! unshare --user --map-root-user --net bash -c "$try" "$REAL_NFT" "$T/empty.nft" >/dev/null 2>&1 && ok "nft: an empty file loads, and the look for the table catches it" || bad "nft: the empty file passed"
    # with real sockets, as each account: a second namespace is another machine, at an allowed and at a private address
    cat > "$T/net.sh" <<'N'
set -eu
trap 'kill $(jobs -p) 2>/dev/null || true' EXIT
ip link set lo up
unshare --net sleep 60 >/dev/null 2>&1 & other=$!   # no job here holds the output open
for _ in $(seq 100); do [ "$(readlink "/proc/$other/ns/net")" = "$(readlink /proc/self/ns/net)" ] || break; sleep 0.05; done
there() { nsenter --net="/proc/$other/ns/net" "$@"; }
ip link add v0 type veth peer name v1 netns "$other"
ip addr add 192.0.2.1/24 dev v0; ip addr add 169.254.77.1/24 dev v0; ip link set v0 up
there sh -c 'ip link set lo up; ip addr add 192.0.2.7/24 dev v1; ip addr add 169.254.77.2/24 dev v1; ip link set v1 up'
listen='import select, socket, sys
all = [socket.create_server(("0.0.0.0", int(p))) for p in sys.argv[1:]]
while True:
    for s in select.select(all, [], [])[0]: s.accept()[0].close()'
python3 -c "$listen" 8080 >/dev/null 2>&1 &
nsenter --net="/proc/$other/ns/net" python3 -c "$listen" 8445 443 8446 >/dev/null 2>&1 &
to='exec 3<>"/dev/tcp/$0/$1"'
answers() {
    local a
    for a in "192.0.2.7 8445" "192.0.2.7 443" "192.0.2.7 8446" "169.254.77.2 443" "127.0.0.1 8080"; do
        timeout 2 bash -c "$to" $a 2>/dev/null && printf 'yes ' || printf 'no '
    done
    there timeout 2 bash -c "$to" 192.0.2.1 8080 2>/dev/null && echo yes || echo no
}
for _ in $(seq 20); do [ "$(answers)" != "yes yes yes yes yes yes" ] || break; sleep 0.1; done
answers; "$1" -f "$2"; answers
N
    sed 's/990, //; /skuid 990/d; s/991/0/g' "$NFT" > "$T/builder.nft"
    net() { timeout 60 unshare --user --map-root-user --net bash "$T/net.sh" "$REAL_NFT" "$1" 2>&1; }
    server_net=$(net "$T/loadable.nft"); builder_net=$(net "$T/builder.nft")
    if [ "$(head -1 <<< "$server_net")" = "yes yes yes yes yes yes" ]; then
        [ "$(tail -1 <<< "$server_net")" = "yes yes no no no no" ] \
            && ok "the server reaches the allowed address and public 443; no other port, no private or loopback one; another machine gets no answer" \
            || bad "server's network: $server_net"
        [ "$(tail -1 <<< "$builder_net")" = "no yes no no no no" ] && ok "the build account: public 443 alone" || bad "build account's network: $builder_net"
        # connections opened while the table is away, on a box that already tracks connections for rules of its own
        cat > "$T/early.sh" <<'N'
set -eu
trap 'kill $(jobs -p) 2>/dev/null || true' EXIT
ip link set lo up
unshare --net sleep 60 >/dev/null 2>&1 & other=$!
for _ in $(seq 100); do [ "$(readlink "/proc/$other/ns/net")" = "$(readlink /proc/self/ns/net)" ] || break; sleep 0.05; done
ip link add v0 type veth peer name v1 netns "$other"
ip addr add 192.0.2.1/24 dev v0; ip link set v0 up
nsenter --net="/proc/$other/ns/net" sh -c 'ip link set lo up; ip addr add 192.0.2.7/24 dev v1; ip link set v1 up'
nsenter --net="/proc/$other/ns/net" python3 -c 'import socket, threading
def echo(c):
    while data := c.recv(100): c.sendall(data)
def serve(s):
    while True: threading.Thread(target=echo, args=(s.accept()[0],), daemon=True).start()
for p in (8445, 8447): threading.Thread(target=serve, args=(socket.create_server(("0.0.0.0", p)),)).start()' >/dev/null 2>&1 &
"$1" 'add table inet own; add chain inet own output { type filter hook output priority 10; }; add rule inet own output ct state new accept'
python3 -c 'import socket, subprocess, sys, time
def answers(c):
    try:
        c.sendall(b"x")
        return "yes" if c.recv(1) else "no"
    except OSError:
        return "no"
def open_to(port):
    for _ in range(100):
        try:
            return socket.create_connection(("192.0.2.7", port), timeout=2)
        except OSError:
            time.sleep(0.05)
    sys.exit("no listener")
conns = [open_to(8445), open_to(8447)]
print(*map(answers, conns))
subprocess.run([sys.argv[1], "-f", sys.argv[2]], check=True)
print(*map(answers, conns))' "$1" "$2"
N
        early=$(timeout 60 unshare --user --map-root-user --net bash "$T/early.sh" "$REAL_NFT" "$T/loadable.nft" 2>&1)
        [ "$early" = $'yes yes\nyes no' ] && ok "a connection opened before the limits loads no longer passes to a refused port; an allowed one stays" \
            || bad "earlier connections: $early"
    else
        echo "  skip no second network namespace here: $(tail -1 <<< "$server_net")"
    fi
else
    echo "  skip nft cannot be run here"
fi

echo "== the settings are read as the operator, and hold nothing but settings"
for f in env proxy-key app-session-secret; do cp "$ETC/$f" "$T/kept-$f"; done
unchanged() { local f; for f in env proxy-key app-session-secret; do cmp -s "$ETC/$f" "$T/kept-$f" || return 1; done; }
touch "$FAKE/locked"; echo stand-in-new-key > "$SET/proxy-key"; chmod 000 "$OP"; run install --settings "$SET"; chmod 700 "$OP"; rm -f "$FAKE/locked"
[ "$rc" = 0 ] && [ "$(cat "$ETC/proxy-key")" = stand-in-new-key ] && ok "a folder only the operator can enter is read as the operator" || bad "as the operator: rc=$rc $out"
cp "$ETC/proxy-key" "$T/kept-proxy-key"
echo "root-only-stand-in" > "$T/root-only"
for f in app-google-azp proxy-key env; do
    write_settings; ln -sf "$T/root-only" "$SET/$f"; run install --settings "$SET"
    [ "$rc" = 1 ] && unchanged && ! grep -rqs root-only-stand-in "$ETC" && [[ $out != *root-only-stand-in* ]] && ! did "systemctl " \
        && ok "$f is a link: refused, nothing taken over" || bad "link $f: rc=$rc $out $(ls -lA "$ETC")"
done
write_settings; rm "$SET/proxy-key"; mkfifo "$SET/proxy-key"; run install --settings "$SET"
[ "$rc" = 1 ] && unchanged && ok "a pipe: refused, not waited for" || bad "pipe: rc=$rc $out"
for line in LD_PRELOAD=/srv/demo/x.so PYTHONPATH=/srv/demo PATH=/srv/demo GIT_SSH_COMMAND=x SALA_WEB_ROLE=all "export SALA_SCREEN_PORT=1" \
        'SALA_OWNER_NAME=a\' 'SALA_OWNER_NAME="a' "SALA_OWNER_NAME='a" 'SALA_OWNER_NAME="a" LD_PRELOAD="b"' "SALA_OWNER_NAME=a$(printf '\r')LD_PRELOAD=b"; do
    write_settings; printf '%s\n' "$line" >> "$SET/env"; run install --settings "$SET"
    [ "$rc" = 1 ] && unchanged && [[ $out != */srv/demo* ]] && ! did "systemctl " && ok "refused: $(printf %q "$line")" || bad "line $line: rc=$rc $out $(cat "$ETC/env")"
done
for path in /srv/demo/azp "$SET/../azp" /etc/sala-screen/../shadow "$SET/other-key" "$SET/app-google-azp"; do
    write_settings; echo "SALA_APP_GOOGLE_AZP_FILE=$path" >> "$SET/env"; run install --settings "$SET"
    [ "$rc" = 1 ] && unchanged && [[ $out == *"SALA_APP_GOOGLE_AZP_FILE"* && $out != *"$path"* ]] && ok "a path to something else than its copy: named, its value not said" || bad "path $path: rc=$rc $out"
done
write_settings; cp "$SET/proxy-key" "$T/kept-proxy-key"

[ "$(cat "$FAKE/home")" = /root ] && ok "root's tools run with root's own home, not the operator's" || bad "home: $(cat "$FAKE/home")"

echo "== the sessions' CA"
ca_line() { write_settings; printf '%s\n' "SALA_SCREEN_SESSION_CA=$1" >> "$SET/env"; }
for path in "$SET/ca.pem" "\"$SET/ca.pem\""; do
    rm -f "$ETC/ca.pem"; ca_line "$path"; echo stand-in-ca > "$SET/ca.pem"; run install --settings "$SET"
    [ "$rc" = 0 ] && [ "$(cat "$ETC/ca.pem")" = stand-in-ca ] && [ "$(/usr/bin/stat -c %a "$ETC/ca.pem")" = 640 ] && grep -qF 'SALA_SCREEN_SESSION_CA=' "$ETC/env" \
        && grep -qF '/etc/sala-screen/ca.pem' "$ETC/env" && ok "a CA in the settings folder is taken over, on a fresh host" || bad "ca copy: rc=$rc $out"
done
rm "$SET/ca.pem"; SYSCA="$T/system-ca.pem"; echo stand-in-ca > "$SYSCA"
ca_line "$SYSCA"; echo "sala-screen $SYSCA" > "$FAKE/open"; run install --settings "$SET"
[ "$rc" = 0 ] && grep -qx "SALA_SCREEN_SESSION_CA=$SYSCA" "$ETC/env" && ok "a CA of this machine that only root can change stays where it is" || bad "system ca: rc=$rc $out"
cp "$ETC/env" "$T/kept-env"
refused_ca() { [ "$rc" = 1 ] && cmp -s "$ETC/env" "$T/kept-env" && [[ $out == *SALA_SCREEN_SESSION_CA* || $out == *"is not a plain file"* ]] && ! did "systemctl "; }
echo "$SYSCA" > "$FAKE/foreign"; run install --settings "$SET"; rm "$FAKE/foreign"
refused_ca && ok "one another account can change: refused" || bad "foreign ca: rc=$rc $out"
rm "$FAKE/open"; run install --settings "$SET"
refused_ca && ok "one the server cannot read: refused" || bad "unreadable ca: rc=$rc $out"
for path in "$T/no-ca.pem" relative/ca.pem "$SET/no-ca.pem" "$SET/proxy-key" "$SET/operator"; do
    ca_line "$path"; run install --settings "$SET"
    refused_ca && ok "refused: a CA at ${path##"$T"/}" || bad "ca $path: rc=$rc $out"
done
ca_line "$SET/ca-link.pem"; ln -s "$SYSCA" "$SET/ca-link.pem"; run install --settings "$SET"
refused_ca && ok "a CA in the settings folder that is a link: refused" || bad "ca link: rc=$rc $out"

echo "== the second listener's key and CA"
write_settings; echo stand-in-peers-key > "$SET/peers-key"; echo stand-in-ca > "$SET/ca.pem"; echo stand-in-vm-ca > "$SET/vm-ca.pem"
printf '%s\n' "SALA_SCREEN_SESSION_CA=$SET/ca.pem" "SALA_SCREEN_PEERS_CA=$SET/vm-ca.pem" "SALA_SCREEN_PEERS_KEY_FILE=$SET/peers-key" >> "$SET/env"
run install --settings "$SET"
[ "$rc" = 0 ] && [ "$(cat "$ETC/peers-key")" = stand-in-peers-key ] && [ "$(cat "$ETC/vm-ca.pem")" = stand-in-vm-ca ] && [ "$(cat "$ETC/ca.pem")" = stand-in-ca ] \
    && grep -qx "SALA_SCREEN_PEERS_KEY_FILE=/etc/sala-screen/peers-key" "$ETC/env" && grep -qx "SALA_SCREEN_PEERS_CA=/etc/sala-screen/vm-ca.pem" "$ETC/env" \
    && [[ $out != *stand-in-* ]] && ok "both are taken over beside the sessions' CA" || bad "peers: rc=$rc $out"
write_settings

echo "== again: the settings stay, the list is replaced"
run install
[ "$rc" = 0 ] && ! did useradd && ! grep -q '192.0.2.7' "$NFT" && [ -f "$ETC/proxy-key" ] \
    && ok "no second account; the old address is gone, the settings stay" || bad "again: rc=$rc $(cat "$CALLS")"
cp "$NFT" "$T/kept.nft"; mkdir -p "$CO/lib"; : > "$CO/lib/jobwall.py"; touch "$FAKE/nft-refuses"; run install --allow 192.0.2.8:443
[ "$rc" = 1 ] && cmp -s "$NFT" "$T/kept.nft" && ! did "systemctl " && ok "a run that fails at the rules leaves the ones in place" || bad "failed run: rc=$rc size=$(wc -c < "$NFT") $out"
rm "$FAKE/nft-refuses"

echo "== the limits' unit does not pass without the limits"
F="$SYSTEMD/sala-screen-firewall.service"; rm -f "$FAKE/table"
run_unit "$F" && ok "with the rules it starts" || bad "firewall unit: $(cat "$CALLS")"
rm -f "$FAKE/table"; : > "$NFT"
! run_unit "$F" && ok "with an empty rules file it fails, and what needs it does not start" || bad "an empty rules file passed"
cp "$T/kept.nft" "$NFT"

echo "== both accounts end up expired"
fresh; touch "$FAKE/account-sala-screen" "$FAKE/account-sala-screen-build"; run install
[ "$rc" = 0 ] && ! did useradd && [ "$(cat "$FAKE/expiry-sala-screen" "$FAKE/expiry-sala-screen-build" 2>/dev/null)" = $'1\n1' ] \
    && ok "accounts that were there without an expiry get one" || bad "expiry: rc=$rc $out $(cat "$CALLS")"
rm "$FAKE"/expiry-*; touch "$FAKE/expiry-stays"; run install
[ "$rc" = 1 ] && [[ $out == *"sala-screen could not be expired"* ]] && ! did "systemctl " && ok "an expiry that did not take stops the install" || bad "expiry not taken: rc=$rc $out"
rm "$FAKE/expiry-stays"

echo "== a reload that leaves no limits stops what needs them"
# reload_unit FILE: its reload commands in order, as systemd runs them: the first that fails ends it
reload_unit() {
    local cmd
    : > "$CALLS"
    while IFS= read -r cmd; do
        cmd=${cmd//\/etc\/sala-screen/$ETC}; cmd=${cmd#-}
        bash -c "$cmd" >/dev/null 2>&1 || return 1
    done < <(sed -n 's/^ExecReload=//p' "$1")
}
STOP="systemctl --no-block stop sala-screen-firewall.service"
rm -f "$FAKE/expiry-stays"; touch "$FAKE/table"
reload_unit "$F" && ! did "$STOP" && ok "a reload that loads the rules stops nothing" || bad "reload: $(cat "$CALLS")"
: > "$NFT"; rm -f "$FAKE/table"
! reload_unit "$F" && did "$STOP" && ok "no table afterwards: the reload fails and the unit is stopped" || bad "no table: $(cat "$CALLS")"
mv "$NFT" "$T/away.nft"; touch "$FAKE/table"; mv "$BIN/nft" "$T/nft.real-fake"
fake nft <<'F'
case "$1" in -f) exit 1 ;; *) [ -e "$FAKE/table" ] ;; esac
F
! reload_unit "$F" && ! did "$STOP" && ok "a load that fails beside the earlier table: the reload fails, nothing is stopped" || bad "kept table: $(cat "$CALLS")"
mv "$T/nft.real-fake" "$BIN/nft"; cp "$T/kept.nft" "$NFT"

echo "== an open session of an adopted account is ended"
fresh; touch "$FAKE/account-sala-screen" "$FAKE/session-sala-screen"; run install
[ "$rc" = 0 ] && did "loginctl terminate-user sala-screen" && ! did "loginctl terminate-user sala-screen-build" \
    && ok "the account with a session has it ended, the other is left" || bad "session: rc=$rc $out $(cat "$CALLS")"
touch "$FAKE/session-sala-screen" "$FAKE/session-stays"; run install
[ "$rc" = 1 ] && [[ $out == *"sessions of sala-screen could not be ended"* ]] && ! did "systemctl " && ok "one that cannot be ended stops the install" || bad "session stays: rc=$rc $out"
rm "$FAKE/session-sala-screen" "$FAKE/session-stays"

echo "== nothing of the server's starts or reloads nftables.service, which would flush every rule of the machine"
! grep -hE '^(Wants|Requires|Requisite|BindsTo|Upholds|PropagatesReloadTo|PropagatesStopTo)=.*nftables' "$CONTRIB"/sala-screen-* \
    && ! grep -E 'systemctl[^#]* nftables' "$TOOL" "$CONTRIB"/sala-screen-*.service "$CONTRIB/sala-screen-nftables.conf" \
    && ok "no unit of it pulls nftables.service in, and nothing calls it" || bad "something pulls in or calls nftables.service"

echo "== nftables.service does not take the limits away"
D="$SYSTEMD/nftables.service.d/50-sala-screen.conf"
fresh; run install
[ "$rc" = 0 ] && cmp -s "$CONTRIB/sala-screen-nftables.conf" "$D" && [ "$(/usr/bin/stat -c %a "$D")" = 644 ] && [[ $out == *"$D"* ]] \
    && ok "install places the drop-in and names it" || bad "drop-in: rc=$rc $out"
grep -qx 'ExecStartPost=-systemctl --no-block try-reload-or-restart sala-screen-firewall.service' "$CONTRIB/sala-screen-nftables.conf" \
    && grep -qx 'PartOf=nftables.service' "$CONTRIB/sala-screen-firewall.service" && grep -qx 'ReloadPropagatedFrom=nftables.service' "$CONTRIB/sala-screen-firewall.service" \
    && ok "a start, a restart and a reload of it each reach the limits' unit" || bad "nftables wiring"
# what its start and its reload run themselves, before either is done: the flush has just emptied the table
for key in ExecStartPost ExecReload; do
    rm -f "$FAKE/table"
    while IFS= read -r cmd; do
        cmd=${cmd#-}; cmd=${cmd//\/etc\/sala-screen/$ETC}; bash -c "$cmd" >/dev/null 2>&1
    done < <(sed -n "s/^$key=//p" "$D")
    [ -e "$FAKE/table" ] && ok "$key of nftables.service itself loads the limits" || bad "$key leaves no limits: $(cat "$D")"
done
: > "${D%/*}/other.conf"; run remove
[ "$rc" = 0 ] && [ ! -e "$D" ] && [ -e "${D%/*}/other.conf" ] && ok "remove takes the drop-in and leaves another's" || bad "remove drop-in: rc=$rc $out"
fresh; run install

echo "== an account that could do more is refused"
mkdir -p "$T/other-product"
for a in sala-screen sala-screen-build; do
    echo "$a sudo" > "$FAKE/groups-$a"; run install
    [ "$rc" = 1 ] && [[ $out == *"$a is in other groups"* ]] && ! did setfacl && ok "$a: another group" || bad "$a groups: rc=$rc $out"
    rm "$FAKE/groups-$a"; echo /bin/bash > "$FAKE/shell-$a"; run install
    [ "$rc" = 1 ] && [[ $out == *"$a has a login shell"* ]] && ok "$a: a login shell" || bad "$a shell: rc=$rc $out"
    rm "$FAKE/shell-$a"; touch "$FAKE/sudoers-$a"; run install
    [ "$rc" = 1 ] && [[ $out == *"sudoers rule reaches $a"* ]] && ok "$a: a sudoers rule" || bad "$a sudoers: rc=$rc $out"
    rm "$FAKE/sudoers-$a"
    for path in "$OP" "$T/other-product"; do
        echo "$a $path" > "$FAKE/open"; run install --closed "$T/other-product"
        [ "$rc" = 1 ] && [[ $out == *"$a can still enter or read $path"* ]] && ! did "systemctl " && ok "$a: ${path##*/} open to it" || bad "$a open $path: rc=$rc $out"
        rm "$FAKE/open"
    done
done
touch "$FAKE/not-asked"; run install; rm "$FAKE/not-asked"
[ "$rc" = 1 ] && [[ $out == *"could not be asked"* ]] && ! did "systemctl " && ok "an account that cannot be asked is not taken for shut out" || bad "not asked: rc=$rc $out"

echo "== the certificate"
echo 'SALA_SCREEN_CERT=/etc/sala-screen/screen.crt' > "$ETC/env"
run cert screens.example.test
[ "$rc" = 0 ] && [ -s "$ETC/screen.key" ] && [ -s "$ETC/screen.crt" ] && [ "$(/usr/bin/stat -c %a "$ETC/screen.key")" = 640 ] && [ -z "$(find "$ETC" -name '.new*')" ] \
    && did "systemctl restart sala-screen-proxy.service" && ok "fetched into the settings folder, then the proxy restarted" || bad "cert: rc=$rc $out"
grep -qx SALA_SCREEN_CERT "$R/etc/sala-screen.names" && ok "and the list says the certificate is there" || bad "names after cert: $(cat "$R/etc/sala-screen.names")"

echo "== the weekly renewal"
SELF="$R/usr/local/sbin/sala-screen-account"
cmp -s "$TOOL" "$SELF" && cmp -s "$CONTRIB/sala-screen-cert.service" "$SYSTEMD/sala-screen-cert.service" && cmp -s "$CONTRIB/sala-screen-cert.timer" "$SYSTEMD/sala-screen-cert.timer" \
    && grep -qx 'ExecStart=/usr/local/sbin/sala-screen-account renew' "$SYSTEMD/sala-screen-cert.service" && grep -qx 'OnCalendar=weekly' "$SYSTEMD/sala-screen-cert.timer" \
    && ok "install placed the timer, its unit and the script it runs" || bad "renewal units: $(ls "$SYSTEMD" "${SELF%/*}" 2>&1)"
run install; did "systemctl enable --now sala-screen-cert.timer" && ok "and turned the timer on" || bad "timer: $(cat "$CALLS")"
echo 'SALA_SCREEN_NAME="screens.example.test"' > "$ETC/env"
TOOL="$SELF" run renew
[ "$rc" = 0 ] && did "tailscale cert --min-validity 720h "&& grep -q "^tailscale .* screens.example.test$" "$CALLS" && ! did "systemctl " && ok "an unchanged certificate restarts nothing" || bad "unchanged: rc=$rc $out $(cat "$CALLS")"
echo renewed > "$FAKE/issued"; TOOL="$SELF" run renew
[ "$rc" = 0 ] && [ "$(cat "$ETC/screen.crt")" = renewed ] && did "systemctl restart sala-screen-proxy.service" && ok "a new one is placed and the proxy restarted" || bad "renewed: rc=$rc $out"
touch "$FAKE/tailscale-fails"; TOOL="$SELF" run renew
[ "$rc" != 0 ] && [ "$(cat "$ETC/screen.crt")" = renewed ] && ! did "systemctl " && [ -z "$(find "$ETC" -name '.new*')" ] && ok "a failed renewal fails the unit and changes nothing" || bad "failed renewal: rc=$rc $out"
rm "$FAKE/tailscale-fails"
cp "$BIN/systemctl" "$T/systemctl.fake"
fake systemctl <<<'[ "$1" != restart ]'
echo third > "$FAKE/issued"; TOOL="$SELF" run renew; failed=$rc
TOOL="$SELF" run renew
[ "$failed" != 0 ] && [ "$rc" != 0 ] && did "systemctl restart sala-screen-proxy.service" && ok "a restart that failed is tried again, and the run keeps failing" || bad "failed restart: first=$failed then rc=$rc $out"
cp "$T/systemctl.fake" "$BIN/systemctl"
TOOL="$SELF" run renew
[ "$rc" = 0 ] && did "systemctl restart sala-screen-proxy.service" && ok "once it restarts, the run passes" || bad "restart again: rc=$rc $out"
TOOL="$SELF" run renew
[ "$rc" = 0 ] && ! did "systemctl " && ok "and the next one restarts nothing" || bad "after the restart: rc=$rc $(cat "$CALLS")"
rm "$FAKE/issued"
mkdir -p "$OP/salamander/bin"; printf '#!/bin/bash\necho "alert $SERVICE_RESULT $ROLE $*" >> "$CALLS"\n' > "$OP/salamander/bin/salamander"; chmod +x "$OP/salamander/bin/salamander"
for result in exit-code success; do
    verb=ok; [ "$result" = success ] || verb=failed
    SERVICE_RESULT=$result TOOL="$SELF" run report
    [ "$rc" = 0 ] && did "alert $result operator job alert $verb sala-screen-cert.service" && ok "$result reaches the operator's job alert, as the operator: $verb" || bad "report $result: rc=$rc $out $(cat "$CALLS")"
done
rm -rf "$OP/salamander"

echo "== the units"
for u in web proxy update; do
    f="$CONTRIB/sala-screen-$u.service"; who=sala-screen; [ "$u" != update ] || who=sala-screen-build
    grep -qx "User=$who" "$f" && grep -qx 'ProtectHome=yes' "$f" && grep -qx 'NoNewPrivileges=yes' "$f" && grep -qx 'CapabilityBoundingSet=' "$f" \
        && grep -qx 'Requires=sala-screen-firewall.service' "$f" && ! grep -q '%h' "$f" && ok "$u: runs as $who, outside any home, never without the limits" || bad "unit $u"
done
grep -qx 'ExecStart=/usr/bin/env SALA_SCREEN_BIND=127.0.0.1 /opt/sala-screen/checkout/web/contrib/sala-screen-proxy' "$CONTRIB/sala-screen-proxy.service" \
    && ok "the proxy listens on loopback whatever the settings say" || bad "bind"

echo "== remove"
had=0; [ -e "$R/etc/sala-screen.names" ] && had=1
run remove
[ "$rc" = 0 ] && did "systemctl disable --now sala-screen-cert.timer" && [ ! -e "$SELF" ] && ok "the timer is turned off and the script's copy is gone" || bad "remove renewal: rc=$rc $out"
[ "$rc" = 0 ] && did "setfacl -n -x u:sala-screen $OP" && did "setfacl -n -x u:sala-screen-build $OP" && did "userdel --remove sala-screen" && did "userdel --remove sala-screen-build" \
    && [ -z "$(find "$R/etc" "$R/opt" -type f 2>/dev/null)" ] && ok "accounts, home entries, checkout, settings, rules and units are gone" || bad "remove: rc=$rc $out $(find "$R" -type f)"
[ "$(grep -n '^userdel' "$CALLS" | tail -1 | cut -d: -f1)" -lt "$(grep -n '^systemctl disable --now sala-screen-firewall' "$CALLS" | cut -d: -f1)" ] \
    && ok "the limits go after the accounts' processes" || bad "remove order: $(cat "$CALLS")"
[ "$had" = 1 ] && [ ! -e "$R/etc/sala-screen.names" ] && ok "the list of setting names goes too" || bad "names list after remove: had=$had"
run remove; [ "$rc" = 0 ] && ! did userdel && ok "remove twice" || bad "remove again: rc=$rc $out"
for gone in account "home folder"; do
    fresh; run install
    if [ "$gone" = account ]; then touch "$FAKE/no-operator"; else mv "$OP" "$OP.gone"; fi
    run remove
    [ "$rc" = 0 ] && did "userdel --remove sala-screen" && did "userdel --remove sala-screen-build" && did "systemctl disable --now sala-screen-firewall" \
        && [ -z "$(find "$R/etc" "$R/opt" -type f 2>/dev/null)" ] && [[ $out == *"skipped"*"sala-screen "* && $out == *"skipped"*"sala-screen-build "* ]] \
        && ok "the operator's $gone gone: everything else is removed, and the entries left out are named" || bad "remove, no $gone: rc=$rc $out $(find "$R" -type f)"
    rm -f "$FAKE/no-operator"; [ ! -e "$OP.gone" ] || mv "$OP.gone" "$OP"
done

echo "== the way back to an earlier setup, by the doc's own commands"
# unit files only, with no manager: what --now would start is not covered
BACK="$T/back-home"; mkdir -p "$BACK/salamander-screen/web/contrib"
for u in web proxy; do
    printf '[Service]\nExecStart=/bin/true\n[Install]\nWantedBy=default.target\n' > "$BACK/salamander-screen/web/contrib/sala-screen-$u.service"
done
offline() { env -u XDG_RUNTIME_DIR -u DBUS_SESSION_BUS_ADDRESS HOME="$BACK" XDG_CONFIG_HOME="$BACK/.config" SYSTEMD_OFFLINE=1 "$REAL_SYSTEMCTL" --user "$@" 2>&1; }
units="sala-screen-web.service sala-screen-proxy.service"
# shellcheck disable=SC2086  # two unit names
if [ -n "$REAL_SYSTEMCTL" ] && offline link "$BACK"/salamander-screen/web/contrib/*.service >/dev/null; then
    offline enable $units >/dev/null; offline disable $units >/dev/null   # the earlier setup, then step 1
    back=0; n=0
    while read -r _ _ verb args; do
        args=${args//--now /}; args=${args//\~/$BACK}; n=$((n + 1))
        out=$(offline "$verb" $args) || { back=1; break; }
    done < <(sed -n '/It does not start an earlier setup again/,/no release moves it/p' "$ROOT/docs/web-proxy.md" | grep '^systemctl --user ')
    [ "$back" = 0 ] && [ "$n" = 2 ] && [ "$(offline is-enabled $units | sort -u)" = enabled ] && ok "both units are enabled again" || bad "way back: n=$n $out"
else
    echo "  skip systemctl cannot work on unit files here"
fi

exit "$fail"
