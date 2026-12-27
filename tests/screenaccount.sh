#!/usr/bin/env bash
# The screen server's own account (web/contrib/sala-screen-account): what install makes and refuses, what remove takes away, and
# what its units and polkit rule allow. Every system tool is a fake on PATH that records its call; /etc, /opt and the homes are
# folders under the suite's own, so no account, unit, rule or file of this machine is touched. Where the host allows an
# unprivileged network namespace, nft also parses the rules.
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
exec 9<"$T"; flock -n 9 || true   # held while the suite runs, so no age-based sweep takes the folder
REAL_NFT=$(command -v nft || true)
export SALA_SCREEN_ROOT="$T/root" FAKE="$T/fake" CALLS="$T/calls" CONTRIB="$ROOT/web/contrib"
BIN="$T/bin"; OP="$T/operator-home"; SET="$OP/.config/sala-screen"
mkdir -p "$BIN" "$FAKE" "$SET"
export PATH="$BIN:$PATH" SUDO_USER=operator
R="$SALA_SCREEN_ROOT"; ACC="$R/var/lib/sala-screen"; ETC="$R/etc/sala-screen"; SYSTEMD="$R/etc/systemd/system"
RULE="$R/etc/polkit-1/rules.d/50-sala-screen.rules"; CO="$R/opt/sala-screen/checkout"
TOOL="$CONTRIB/sala-screen-account"

fake() { { printf '#!/bin/bash\necho "%s $*" >> "$CALLS"\n' "$1"; cat; } > "$BIN/$1"; chmod +x "$BIN/$1"; }
for t in setfacl nft uv caddy curl systemctl chown; do fake "$t" </dev/null; done
fake id <<'F'
case "$*" in
    -u) echo "${FAKE_EUID:-0}" ;;
    "-u sala-screen") [ -e "$FAKE/account" ] && echo 990 ;;
    "-nG sala-screen") cat "$FAKE/groups" 2>/dev/null || echo sala-screen ;;
    sala-screen) [ -e "$FAKE/account" ] ;;
esac
F
fake getent <<F
case "\$2" in operator) echo "operator:x:1000:1000::$OP:/bin/bash" ;; sala-screen) echo "sala-screen:x:990:990::$ACC:\$(cat "\$FAKE/shell" 2>/dev/null || echo /usr/sbin/nologin)" ;; *) exit 2 ;; esac
F
fake useradd <<'F'
touch "$FAKE/account"
F
fake userdel <<F
rm -rf "\$FAKE/account" "$ACC"
F
fake sudo <<'F'
if [ -e "$FAKE/sudoers" ]; then echo "User sala-screen may run the following commands"; else echo "User sala-screen is not allowed to run sudo on host."; fi
F
# the one command run as the account is `test -x <operator home>`: it fails unless the case leaves the home open
fake runuser <<'F'
[ -e "$FAKE/open-home" ]
F
fake git <<'F'
case "$1" in clone) co=${!#}; mkdir -p "$co/.git" "$co/web/contrib"; cp "$CONTRIB"/sala-screen-*.service "$co/web/contrib/"; mkdir -p "$co/lib"; cp "$CONTRIB/../../lib/jobwall.py" "$co/lib/" ;; esac
F
fake tailscale <<'F'
while [ $# -gt 1 ]; do case "$1" in --cert-file|--key-file) echo fake > "$2"; shift ;; esac; shift; done
F

# what lib/screen-settings.py leaves in the operator's account, with stand-in values, and the things that must stay behind
printf '%s\n' "SALA_TRUSTED_PROXY_KEY_FILE=$SET/proxy-key" "SALA_APP_SESSION_SECRET_FILE=\"$SET/app-session-secret\"" \
    "SALA_SCREEN_CERT=$SET/screen.crt" "SALA_SCREEN_TLS_KEY=$SET/screen.key" "SALA_SCREEN_NAME=screens.example.test" > "$SET/env"
for f in proxy-key app-session-secret screen.crt screen.key other-key; do echo "stand-in-$f" > "$SET/$f"; done

run() { : > "$CALLS"; out=$(bash "$TOOL" "$@" 2>&1); rc=$?; }
did() { grep -qF -- "$1" "$CALLS"; }
NFT="$ETC/firewall.nft"

echo "== refused before anything is made"
FAKE_EUID=1000 run install; [ "$rc" = 1 ] && ! did useradd && ok "not root" || bad "not root: rc=$rc $out"
run install --allow "board.example.test:443"; [ "$rc" = 1 ] && ! did useradd && ok "an address that is not numeric" || bad "allow: rc=$rc $out"
run install --allow '192.0.2.1:443; flush ruleset'; [ "$rc" = 1 ] && ! did useradd && ok "an address carrying rules" || bad "allow injection: rc=$rc $out"
run install --operator 'x" || true || "'; [ "$rc" = 1 ] && ! did useradd && ok "an operator name carrying rule text" || bad "operator injection: rc=$rc $out"

echo "== install"
run install --settings "$SET" --allow 192.0.2.7:8445 --allow '[fd00::7]:443'
[ "$rc" = 0 ] && did "useradd --system --user-group --no-create-home --home-dir $ACC --shell /usr/sbin/nologin sala-screen" \
    && did "setfacl -m u:sala-screen:--- $OP" && ok "a system account with no login shell, and the operator's home closed to it" || bad "account: rc=$rc $out"
did "git clone --quiet --no-checkout https://github.com/howardpark-ai/salamander $CO" && ok "the code is a clone from the public repository" || bad "clone: $(cat "$CALLS")"
placed=1; for u in web proxy update firewall; do cmp -s "$CONTRIB/sala-screen-$u.service" "$SYSTEMD/sala-screen-$u.service" || placed=0; [[ $out == *"$SYSTEMD/sala-screen-$u.service"* ]] || placed=0; done
[ "$placed" = 1 ] && [[ $out == *"$RULE"* && $out == *"$ETC/env"* && $out == *"$ETC/proxy-key"* && $out == *"$NFT"* ]] \
    && ok "system units placed, and every root-owned file listed" || bad "placed: $out"
did "systemctl enable sala-screen-firewall.service sala-screen-web.service sala-screen-proxy.service" && did "systemctl start sala-screen-update.service" \
    && ! grep -qE -- '--user( |$)' "$CALLS" && ok "enabled, then started through the update unit; no user unit" || bad "units: $(cat "$CALLS")"
grep -qx "SALA_TRUSTED_PROXY_KEY_FILE=/etc/sala-screen/proxy-key" "$ETC/env" && grep -qx 'SALA_APP_SESSION_SECRET_FILE="/etc/sala-screen/app-session-secret"' "$ETC/env" \
    && grep -qx "SALA_SCREEN_TLS_KEY=/etc/sala-screen/screen.key" "$ETC/env" && grep -qx "SALA_SCREEN_NAME=screens.example.test" "$ETC/env" \
    && ok "settings moved, their paths with them" || bad "env: $(cat "$ETC/env")"
[ -f "$ETC/proxy-key" ] && [ ! -e "$ETC/screen.key" ] && [ ! -e "$ETC/screen.crt" ] && [ ! -e "$ETC/other-key" ] \
    && ok "no certificate, certificate key or other file is taken over" || bad "copied: $(ls "$ETC")"
[[ $out != *stand-in-* ]] && ok "no value is printed" || bad "a value in the output"
grep -q 'subject.user == "operator"' "$RULE" && grep -q '"start" && action.lookup("unit") == "sala-screen-update.service"' "$RULE" \
    && [ "$(grep -c 'polkit.Result.YES' "$RULE")" = 1 ] && ok "the operator may start the update unit, and that alone" || bad "rule: $(cat "$RULE")"
grep -qx '        ip daddr 192.0.2.7 tcp dport 8445 accept' "$NFT" && grep -qx '        ip6 daddr fd00::7 tcp dport 443 accept' "$NFT" \
    && grep -qx '        meta skuid 990 jump account' "$NFT" && ok "the rules hold the account and what was allowed" || bad "rules: $(cat "$NFT")"
[ "$(grep -nx '        oifname "lo" reject' "$NFT" | cut -d: -f1)" -lt "$(grep -nx '        tcp dport 443 accept' "$NFT" | cut -d: -f1)" ] \
    && ok "loopback and private addresses are refused before the public port" || bad "order: $(cat "$NFT")"
grep -qE '^ +ip daddr \{ 127\.0\.0\.0/8, .*224\.0\.0\.0/4 \} reject$' "$NFT" && grep -qE '^ +ip6 daddr \{ ::1/128, .* \} reject$' "$NFT" \
    && ok "the refused ranges are the job walls' list" || bad "ranges: $(cat "$NFT")"
if [ -n "$REAL_NFT" ] && unshare --user --map-root-user --net "$REAL_NFT" list ruleset >/dev/null 2>&1; then
    err=$(unshare --user --map-root-user --net "$REAL_NFT" -c -f - < <(sed 's/meta skuid 990 /meta skuid 0 /' "$NFT") 2>&1) \
        && ok "nft accepts the rules" || bad "nft: $err"
else
    echo "  skip nft cannot be run here"
fi

echo "== settings that point outside the folder are refused"
cp "$SET/env" "$T/env.kept"; echo "SALA_APP_GOOGLE_AZP_FILE=/srv/demo/azp" >> "$SET/env"; run install --settings "$SET"
[ "$rc" = 1 ] && [[ $out == *"SALA_APP_GOOGLE_AZP_FILE"* && $out != */srv/demo* ]] && ! did "systemctl start" && ok "named, its value not said" || bad "outside: rc=$rc $out"
cp "$T/env.kept" "$SET/env"

echo "== again: the checkout is the release's, the list is replaced"
run install
[ "$rc" = 0 ] && ! did useradd && ! did "git " && ! grep -q '192.0.2.7' "$NFT" && [ -f "$ETC/proxy-key" ] \
    && ok "no second account or clone; the old address is gone, the settings stay" || bad "again: rc=$rc $(cat "$CALLS")"

echo "== an account that could do more is refused"
echo "sala-screen sudo" > "$FAKE/groups"; run install
[ "$rc" = 1 ] && [[ $out == *"other groups"* ]] && ! did setfacl && ok "another group" || bad "groups: rc=$rc $out"
rm "$FAKE/groups"; echo /bin/bash > "$FAKE/shell"; run install
[ "$rc" = 1 ] && [[ $out == *"login shell"* ]] && ok "a login shell" || bad "shell: rc=$rc $out"
rm "$FAKE/shell"; touch "$FAKE/sudoers"; run install
[ "$rc" = 1 ] && [[ $out == *sudoers* ]] && ok "a sudoers rule" || bad "sudoers: rc=$rc $out"
rm "$FAKE/sudoers"; touch "$FAKE/open-home"; run install
[ "$rc" = 1 ] && [[ $out == *"can still enter"* ]] && ! did "systemctl " && ok "a home it can still enter" || bad "home: rc=$rc $out"
rm "$FAKE/open-home"

echo "== the certificate"
run cert screens.example.test
[ "$rc" = 0 ] && [ -s "$ETC/screen.key" ] && [ -s "$ETC/screen.crt" ] && did "chown root:sala-screen $ETC/screen.key" && did "systemctl restart sala-screen-proxy.service" \
    && ok "fetched into the settings folder, then the proxy restarted" || bad "cert: rc=$rc $out"

echo "== the units"
for u in web proxy; do
    f="$CONTRIB/sala-screen-$u.service"
    grep -qx 'User=sala-screen' "$f" && grep -qx 'ProtectHome=yes' "$f" && grep -qx 'NoNewPrivileges=yes' "$f" && grep -qx 'CapabilityBoundingSet=' "$f" \
        && grep -qx 'Requires=sala-screen-firewall.service' "$f" && ! grep -q '%h' "$f" && ok "$u: runs as the account, outside any home, never without the limits" || bad "unit $u"
done
grep -qx 'ExecStart=/usr/bin/env SALA_SCREEN_BIND=127.0.0.1 /opt/sala-screen/checkout/web/contrib/sala-screen-proxy' "$CONTRIB/sala-screen-proxy.service" \
    && ok "the proxy listens on loopback whatever the settings say" || bad "bind"
U="$CONTRIB/sala-screen-update.service"
! grep -E '^Exec' "$U" | grep -qE 'web/contrib|systemd/system|polkit|/etc/sala-screen/(firewall|operator)' && grep -q -- '--no-build --no-install-project' "$U" \
    && ok "a release runs no file of the checkout and places no unit or rule" || bad "update unit: $(grep -E '^Exec' "$U")"

echo "== remove"
run remove
[ "$rc" = 0 ] && did "setfacl -x u:sala-screen $OP" && did "userdel --remove sala-screen" && [ -z "$(find "$R/etc" "$R/opt" -type f 2>/dev/null)" ] \
    && ok "account, home entry, checkout, settings, rules and units are gone" || bad "remove: rc=$rc $out $(find "$R" -type f)"
[ "$(grep -n '^userdel' "$CALLS" | cut -d: -f1)" -lt "$(grep -n '^systemctl disable --now sala-screen-firewall' "$CALLS" | cut -d: -f1)" ] \
    && ok "the limits go after the account's processes" || bad "remove order: $(cat "$CALLS")"
run remove; [ "$rc" = 0 ] && ! did userdel && ok "remove twice" || bad "remove again: rc=$rc $out"

exit "$fail"
