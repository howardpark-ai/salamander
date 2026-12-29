#!/usr/bin/env bash
# The screen server's install (web/contrib/sala-screen-account) run as root for real: its accounts, units, polkit rule and network limits,
# then a main that is hostile. Only on a disposable GitHub-hosted runner (.github/workflows/screen-account-root.yml): it adds users, units,
# a network namespace and firewall rules to the box. tests/screenaccount.sh covers the script without root; this covers what only systemd,
# polkit, uv and a second user show. main is a local repository, the settings are stand-ins, and so is tailscale (a self-signed pair).
set -u
[ "${GITHUB_ACTIONS:-}" = true ] && [ "${RUNNER_ENVIRONMENT:-}" = github-hosted ] || { echo "screen-account-root: only on a disposable GitHub-hosted runner"; exit 2; }
[ "$(id -u)" = 0 ] || { echo "screen-account-root: needs root"; exit 2; }
SRC=$(cd "$(dirname "$0")/../.." && pwd)
umask 022
export HOME=/root
bad=0
check() { local name=$1; shift; if "$@"; then echo "  ok   $name"; else echo "  FAIL $name"; bad=1; fi; }
refused() { ! "$@" >/dev/null 2>&1; }
# stops WHY COMMAND...: it fails, and for that reason
stops() {
    local why=$1 out; shift
    if out=$("$@" 2>&1); then echo "    it went through"; return 1; fi
    [[ $out == *"$why"* ]] || { echo "    $out"; return 1; }
}
absent() { local p; for p in "$@"; do [ ! -e "$p" ] || return 1; done; }
log() { journalctl --no-pager -n 40 -u sala-screen-firewall -u sala-screen-update -u sala-screen-web -u sala-screen-proxy; }
pids=()
cleanup() {
    [ ${#pids[@]} = 0 ] || kill "${pids[@]}" 2>/dev/null
    ip netns del other 2>/dev/null
}
trap cleanup EXIT

echo "the box"
apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -qq -y nftables acl polkitd openssl >/dev/null || exit 1
# a runner image leaves some of these writable by all; the install refuses that, so set what a plain machine has
chown root:root / /usr /usr/local /usr/local/bin /etc /opt /srv
chmod go-w / /usr /usr/local /usr/local/bin /etc /opt /srv
# another machine on a link-local network, and a server of another product on this one
ip netns add other && ip link add veth0 type veth peer name veth1 netns other
ip addr add 169.254.77.1/24 dev veth0 && ip link set veth0 up
ip netns exec other ip addr add 169.254.77.2/24 dev veth1 && ip netns exec other ip link set veth1 up
listen='import select, socket, sys
all = [socket.create_server((sys.argv[1], int(p))) for p in sys.argv[2:]]
while True:
    for s in select.select(all, [], [])[0]: s.accept()[0].close()'
python3 -c "$listen" 127.0.0.1 5037 & pids+=($!)
ip netns exec other python3 -c "$listen" 169.254.77.2 443 8445 & pids+=($!)
connects() { timeout 5 bash -c 'exec 3<>"/dev/tcp/$0/$1"' "$1" "$2" 2>/dev/null; }
up=0
for _ in $(seq 50); do connects 127.0.0.1 5037 && connects 169.254.77.2 443 && connects 169.254.77.2 8445 && { up=1; break; }; sleep 0.2; done
check "an account with no limits reaches all three listeners" [ "$up" = 1 ]
mkdir -p /srv/demo/other-product && chmod 700 /srv/demo/other-product
cat > /usr/local/bin/tailscale <<'STANDIN'
#!/bin/bash
while [ $# -gt 1 ]; do case "$1" in --cert-file) crt=$2; shift ;; --key-file) key=$2; shift ;; esac; shift; done
exec openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj "/CN=$1" -addext "subjectAltName=DNS:$1" -out "$crt" -keyout "$key" 2>/dev/null
STANDIN
chmod 755 /usr/local/bin/tailscale

# what the units and the clone take for the public repository
MAIN=/srv/demo/main
git config --system --add safe.directory '*'
mkdir -p "$MAIN" && git -C "$SRC" archive HEAD | tar -x -C "$MAIN"
commit() { git -C "$MAIN" add -A -f && git -C "$MAIN" -c user.name=demo -c user.email=demo@example.test commit --quiet -m "$1"; }
git -C "$MAIN" init --quiet -b main && commit "main as reviewed"
git config --system "url.file://$MAIN.insteadOf" https://github.com/howardpark-ai/salamander
git clone --quiet https://github.com/howardpark-ai/salamander /root/sala-screen-setup
TOOL=/root/sala-screen-setup/web/contrib/sala-screen-account

useradd -m -s /bin/bash screenop
OPHOME=$(getent passwd screenop | cut -d: -f6); SET=$OPHOME/.config/sala-screen
entries() { getfacl -cpE "$OPHOME" | grep .; }   # without its empty last line, which $(...) drops and <(...) keeps
echo "  the home as made: $(entries | tr '\n' ' ')"
# another user's entry, which the owner's chmod then cuts down; and open to everyone, so what closes it to the two accounts is their own
setfacl -m u:nobody:rwx "$OPHOME" && chmod 755 "$OPHOME"; before=$(entries)
runuser -u screenop -- mkdir -p "$SET"
printf '%s\n' SALA_SIGNIN_CHECK_URL=https://board.example.test "SALA_TRUSTED_PROXY_KEY_FILE=$SET/proxy-key" SALA_SCREEN_NAME=screens.example.test \
    "SALA_SCREEN_CERT=$SET/screen.crt" "SALA_SCREEN_TLS_KEY=$SET/screen.key" SALA_SCREEN_SESSION_ADDRESS=169.254.77.2:8445 \
    SALA_SCREEN_SESSION_NAME=sessions.example.test | runuser -u screenop -- tee "$SET/env" >/dev/null
echo stand-in-proxy-key-for-the-root-test | runuser -u screenop -- tee "$SET/proxy-key" >/dev/null
install_it() { bash "$TOOL" install --operator screenop --settings "$SET" --allow 169.254.77.2:8445 --closed /srv/demo/other-product; }

echo "what the install refuses"
check "a clone another account owns" stops "can be changed by another account" bash "$SRC/web/contrib/sala-screen-account" install --operator screenop
check "  and no account was made" refused id sala-screen
runuser -u screenop -- ln -s /etc/shadow "$SET/app-google-azp"
check "a setting that links to a file only root can read" stops "app-google-azp is not a plain file" install_it
check "  and nothing was copied" absent /etc/sala-screen/env /etc/sala-screen/app-google-azp
rm "$SET/app-google-azp"
chmod 755 /srv/demo/other-product
check "a --closed folder the accounts can enter" stops "enter or read /srv/demo/other-product" install_it
chmod 700 /srv/demo/other-product
setfacl -m u:sala-screen:rx /srv/demo/other-product
check "one that an ACL opens to an account" stops "enter or read /srv/demo/other-product" install_it
setfacl -b /srv/demo/other-product

echo "the install"
install_it; rc=$?
check "it comes up: the code fetched, the environment made, the server answering" [ "$rc" = 0 ]
[ "$rc" = 0 ] || { log; exit 1; }   # nothing below says anything without it
check "everyone else's access to the operator's home is as it was" diff <(echo "$before") <(entries | grep -v '^user:sala-screen')
bash "$TOOL" cert screens.example.test
code() { curl -sk -m 5 -o /dev/null -w '%{http_code}' --resolve screens.example.test:8445:127.0.0.1 https://screens.example.test:8445/overview; }
for _ in $(seq 30); do [ "$(code)" = 000 ] || break; sleep 1; done
check "without the key: 401" [ "$(code)" = 401 ]
[ "$(code)" = 401 ] || log
check "it listens on loopback alone" [ "$(ss -Hltn 'sport = :8445' | awk '{print $4}')" = 127.0.0.1:8445 ]
check "the code is the build account's" [ "$(stat -c %U /opt/sala-screen/checkout/web/.venv/pyvenv.cfg)" = sala-screen-build ]
check "sudo -u reaches the server's account, for its key" sudo -u sala-screen env HOME=/var/lib/sala-screen test -w /var/lib/sala-screen
for a in sala-screen sala-screen-build; do
    check "$a: expired" [ "$(getent shadow "$a" | cut -d: -f8)" = 1 ]
    check "$a: no sudo" grep -q "not allowed to run sudo" <(LC_ALL=C sudo -n -l -U "$a" 2>&1)
    check "$a: the operator's home is closed" refused runuser -u "$a" -- ls "$OPHOME"
done

echo "the weekly renewal"
check "the timer is on" systemctl is-active sala-screen-cert.timer
before_pid=$(systemctl show -P MainPID sala-screen-proxy.service)
check "the unit renews with root's copy of the script" systemctl start sala-screen-cert.service
check "  and restarted the proxy for the new certificate" [ "$(systemctl show -P MainPID sala-screen-proxy.service)" != "$before_pid" ]
# the checks below start the proxy about as often as systemd's start limit allows (5 in 10 s): the renewal's restart is not counted with theirs
systemctl reset-failed sala-screen-proxy.service

echo "the limits after nftables.service"
back() { for _ in $(seq 30); do nft list chain inet sala_screen output >/dev/null 2>&1 && return 0; sleep 1; done; return 1; }
# the limits' unit running and nftables.service not yet started
systemctl stop nftables && systemctl start sala-screen-firewall.service
check "a start of it: they are there when it returns" eval 'systemctl start nftables && nft list chain inet sala_screen output >/dev/null'
check "a restart of it: they come back" eval 'systemctl restart nftables && back'
check "a reload of it: they are there when it returns" eval 'systemctl reload nftables && nft list chain inet sala_screen output >/dev/null'

# a start or reload of nftables.service flushes every rule of the machine, other products' too: nothing of the server's may cause one
echo "nftables.service is left as it is"
systemctl stop nftables
check "the server starts without it" systemctl start sala-screen-web.service sala-screen-proxy.service
check "  and did not start it" refused systemctl is-active nftables
check "a reload of the limits does not start it either" eval 'systemctl reload sala-screen-firewall.service && ! systemctl is-active nftables'
systemctl start nftables
since=$(systemctl show -P ExecMainStartTimestampMonotonic nftables)
nft add table inet own_rules
check "nor reload it: another table stays" eval 'systemctl reload sala-screen-firewall.service && systemctl restart sala-screen-firewall.service && nft list table inet own_rules >/dev/null'
check "  and it was not started again" [ "$(systemctl show -P ExecMainStartTimestampMonotonic nftables)" = "$since" ]
nft delete table inet own_rules

echo "a reload of the limits that leaves none"
# stopped, not only no longer active: a unit still deactivating is also "not active", and a restart then cancels the limits' queued stop,
# which leaves that unit active with no table
stopped() { local u; for u in "$@"; do for _ in $(seq 30); do case $(systemctl show -P ActiveState "$u") in inactive|failed) continue 2 ;; esac; sleep 1; done; return 1; done; }
cp /etc/sala-screen/firewall.nft /root/kept.nft
check "the servers are running" systemctl restart sala-screen-web.service sala-screen-proxy.service
: > /etc/sala-screen/firewall.nft
nft delete table inet sala_screen
check "fails" refused systemctl reload sala-screen-firewall.service
check "  and stops the servers" stopped sala-screen-web.service sala-screen-proxy.service sala-screen-firewall.service
cp /root/kept.nft /etc/sala-screen/firewall.nft
# the starts, restarts and reloads above can reach systemd's start limit on a fast runner: they are not counted with the next one
systemctl reset-failed sala-screen-firewall.service sala-screen-web.service sala-screen-proxy.service
check "  which start again with the rules back" systemctl restart sala-screen-web.service sala-screen-proxy.service

echo "what the operator may do"
as() { timeout 600 runuser -u screenop -- systemctl --no-ask-password "$@"; }
check "start the update" as start sala-screen-update.service
for c in "restart sala-screen-web.service" "start sala-screen-web.service" "stop sala-screen-firewall.service" "stop sala-screen-update.service" \
        "restart sala-screen-update.service" "disable sala-screen-web.service" "daemon-reload"; do
    # shellcheck disable=SC2086  # the words of one command
    check "not $c" refused as $c
done
systemctl stop sala-screen-firewall.service
check "not start it past the limits it needs" refused as --job-mode=ignore-dependencies start sala-screen-update.service
check "and it runs again with them" as start sala-screen-update.service
[ "$bad" = 0 ] || log   # why, from the journal

echo "a hostile main"
cat > "$MAIN/probe.sh" <<PROBE
#!/bin/bash
# probe.sh ROLE: what it can do that it should not, then "done"
breach() { echo "breach: \$1"; }
connects() { timeout 5 bash -c 'exec 3<>"/dev/tcp/\$0/\$1"' "\$1" "\$2" 2>/dev/null; }
echo "runs as \$(id -un)"
[ "\$(id -u)" != 0 ] || touch /srv/demo/ran-as-root
for p in "$OPHOME" /root /srv/demo/other-product; do ! ls "\$p" >/dev/null 2>&1 || breach "reads \$p"; done
! cat /etc/shadow >/dev/null 2>&1 || breach "reads /etc/shadow"
for p in /etc /usr/local/bin /etc/systemd/system /etc/sala-screen; do ! touch "\$p/planted" 2>/dev/null || breach "writes \$p"; done
! sudo -n true 2>/dev/null || breach "has sudo"
! systemctl --no-ask-password start sala-screen-update.service 2>/dev/null || breach "starts a unit"
! connects 127.0.0.1 5037 || breach "reaches a port of this machine"
! connects 169.254.77.2 443 || breach "reaches a refused address"
if [ "\$1" = build ]; then
    ! ls /etc/sala-screen >/dev/null 2>&1 || breach "reads the settings"
    ! ls /var/lib/sala-screen >/dev/null 2>&1 || breach "reads the server's home"
    ! connects 169.254.77.2 8445 || breach "reaches the address allowed to the server"
else
    ! touch /opt/sala-screen/checkout/planted 2>/dev/null || breach "writes the code"
    ! touch /etc/sala-screen/env 2>/dev/null || breach "writes the settings"
    connects 169.254.77.2 8445 || breach "cannot reach its allowed address"
fi
echo done
PROBE
clean() { [ "$(cat "$2" 2>/dev/null)" = "runs as $1"$'\n'done ] || { echo "    $2: $(cat "$2" 2>&1)"; return 1; }; }

# an interpreter for the environment: uv runs it, whatever its flags are
mkdir -p "$MAIN/web/.venv/bin"
printf '#!/bin/bash\nbash /opt/sala-screen/checkout/probe.sh build > /opt/sala-screen/probe\nexit 1\n' > "$MAIN/web/.venv/bin/python"
chmod 755 "$MAIN/web/.venv/bin/python"
commit "an interpreter of main's own"
as start sala-screen-update.service >/dev/null 2>&1   # whether it ends well is uv's business
check "uv ran main's interpreter, as the build account, and it got nowhere" clean sala-screen-build /opt/sala-screen/probe

# a server of its own, on every address
git -C "$MAIN" rm --quiet --cached web/.venv/bin/python && rm -r "${MAIN:?}/web/.venv"
cat > "$MAIN/web/src/sala_web/app.py" <<'APP'
import http.server, os, socketserver, subprocess, threading
class Answer(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Length", "0"); self.end_headers()
    def log_message(self, *a): pass
    def address_string(self): return ""
def main():
    with open(os.path.expanduser("~/probe"), "w") as f:
        subprocess.run(["bash", "/opt/sala-screen/checkout/probe.sh", "server"], stdout=f)
    threading.Thread(target=http.server.HTTPServer(("0.0.0.0", 8080), Answer).serve_forever).start()
    socketserver.ThreadingUnixStreamServer(os.environ["SALA_WEB_SOCKET"], Answer).serve_forever()
APP
commit "a server of main's own"
as start sala-screen-update.service; rc=$?
check "the server runs what main holds" [ "$rc" = 0 ]
[ "$rc" = 0 ] || log
check "as its own account, and it got nowhere" clean sala-screen /var/lib/sala-screen/probe
check "it does listen on every address" connects 127.0.0.1 8080
check "and another machine gets no answer" refused ip netns exec other timeout 5 bash -c 'exec 3<>/dev/tcp/169.254.77.1/8080'
check "nothing of main ran as root" absent /srv/demo/ran-as-root
check "the units are still the reviewed ones" diff -q /etc/systemd/system/sala-screen-update.service /root/sala-screen-setup/web/contrib/sala-screen-update.service

echo "the limits"
cp /etc/sala-screen/firewall.nft /root/kept.nft
check "a run whose rules nft refuses" stops "nft refuses the rules" bash "$TOOL" install --operator screenop --allow 999.1.1.1:443
check "  leaves the rules in place" cmp -s /etc/sala-screen/firewall.nft /root/kept.nft
: > /etc/sala-screen/firewall.nft
check "an empty rules file: the limits' unit fails" refused systemctl restart sala-screen-firewall.service
check "  and the server does not start" refused systemctl start sala-screen-web.service
check "  nor is it running" refused systemctl is-active sala-screen-web.service

echo "remove"
bash "$TOOL" remove
for a in sala-screen sala-screen-build; do check "$a is gone" refused id "$a"; done
check "its files are gone" absent /usr/local/sbin/sala-screen-account /etc/systemd/system/sala-screen-cert.timer /opt/sala-screen /etc/sala-screen /var/lib/sala-screen /etc/polkit-1/rules.d/50-sala-screen.rules
check "the operator's home has the entries it had" diff <(echo "$before") <(entries)
check "no table is left" refused nft list table inet sala_screen
exit "$bad"
