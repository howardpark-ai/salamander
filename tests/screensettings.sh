#!/usr/bin/env bash
# lib/screen-settings.py copies the screen server's settings to the second machine and prints no value. A fake `ssh` records its
# arguments and runs the remote command in a stand-in home for that machine; a fake `systemctl` stands for the running sala-web, so no
# real host, unit or setting is read. Checks: copied from the config file, a --from file, the environment and the running sala-web;
# mode 600; other lines kept; a second run changes nothing; a different value or file writes nothing without --overwrite; --check
# names only; ~ and $HOME are the second machine's home; a key file outside the settings folder there needs --overwrite; ssh gets -T;
# and no value in the output or in ssh's arguments, on a failure too.
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r screen-settings.py; export LIB_SCREEN_SETTINGS_PY=$LIB_FILE
T=$(mktemp -d); WEB=""
trap '[ -z "$WEB" ] || kill "$WEB" 2>/dev/null; rm -rf "$T"' EXIT
exec 9<"$T"; flock -n 9 || true   # held while the suite runs, so no age-based sweep takes the folder
export HOME="$T/home"; mkdir -p "$HOME/bin" "$HOME/.config/salamander"; export PATH="$HOME/bin:$PATH"
for v in $(compgen -e); do case "$v" in SALA_*) unset "$v" ;; esac; done
export SECOND="$T/second" ARGS="$T/ssh-args" OUT="$T/all-output"
mkdir -p "$SECOND"; : > "$OUT"

cat > "$HOME/bin/ssh" <<'FAKE'
#!/bin/bash
printf '%s\n' "$@" >> "$ARGS"
[ ! -e "$SECOND/down" ] || { echo "ssh: connect to host screenbox port 22: Connection timed out" >&2; exit 255; }
while :; do case "$1" in -o) shift 2 ;; -T) shift ;; *) break ;; esac; done
shift   # the host
HOME="$SECOND" exec bash -c "$*"
FAKE
cat > "$HOME/bin/systemctl" <<'FAKE'
#!/bin/bash
cat "$HOME/web-pid" 2>/dev/null || echo 0
FAKE
chmod +x "$HOME/bin/ssh" "$HOME/bin/systemctl"

# every value a run could leak; none of them may appear in the output or in ssh's arguments
SECRETS=(zz-proxy-key-value zz-session-secret-value-0123456789abcdef zz-client-id-value "https://zz-board.example.test"
    zz-owner@example.test zz-other@example.test zz-screens.example.test zz-sessions.example.test 192.0.2.7:8445
    X-Zz-Identity "https://zz-origin.example.test" zz-old-value zz-proxy-key-changed
    zz-chat-session zz-help-session zz-brand-suffix "https://zz-canvas.example.test")
mkdir -p "$HOME/keys"
printf 'zz-proxy-key-value\n' > "$HOME/keys/proxy"
printf 'zz-session-secret-value-0123456789abcdef\n' > "$HOME/keys/session"
printf 'zz-client-id-value\n' > "$HOME/keys/client"
cat > "$HOME/.config/salamander/config" <<'EOF'
SALA_SIGNIN_CHECK_URL="https://zz-board.example.test"   # a note
export SALA_OWNER_EMAILS="zz-owner@example.test, zz-other@example.test"
SALA_TRUSTED_PROXY_KEY_FILE=$HOME/keys/proxy
SALA_APP_SESSION_SECRET_FILE=~/keys/session
SALA_ACCOUNT_SOURCE=/run/user/1000/zz-proxy.sock
SALA_CHAT_SESSION=zz-chat-session
SALA_HELP_SESSION=zz-help-session
SALA_BRAND_SUFFIX="zz-brand-suffix"
SALA_CANVAS_FORWARD=1
SALA_CANVAS_FORWARD_URL=https://zz-canvas.example.test
EOF
cat > "$T/screen.env" <<'EOF'
SALA_SCREEN_NAME=zz-screens.example.test
SALA_SCREEN_SESSION_NAME=zz-sessions.example.test
SALA_SCREEN_SESSION_ADDRESS=192.0.2.7:8445
EOF
# the running sala-web: a setting only its unit has, and a file setting
env -i SALA_OWNER_IDENTITY_HEADER=X-Zz-Identity SALA_APP_GOOGLE_CLIENT_ID_FILE="$HOME/keys/client" sleep 300 9<&- &
WEB=$!
echo "$WEB" > "$HOME/web-pid"

run() { : > "$ARGS"; out=$(python3 "$LIB_SCREEN_SETTINGS_PY" "$@" 2>&1); rc=$?; printf '%s\n' "$out" >> "$OUT"; cat "$ARGS" >> "$OUT"; }
ENVF="$SECOND/.config/sala-screen/env"; DIR="$SECOND/.config/sala-screen"
has() { grep -qxF -- "$1" "$ENVF"; }
line() { printf '%s\n' "$out" | grep -qxF -- "$1"; }

echo "== --check on a bare machine: names only, and nothing written"
run --check screenbox
[ "$rc" = 1 ] && line "SALA_SIGNIN_CHECK_URL: missing (required)" && line "SALA_BOARD_URL: missing (optional)" && [ ! -e "$DIR" ] \
    && ok "every name missing, exit 1, nothing made" || bad "check, bare: rc=$rc $out"

echo "== a partial env file there: its lines are kept, a different value stops everything"
mkdir -p "$DIR"; printf '# by hand\nSALA_BOARD_URL=zz-old-value\nOTHER=kept\n' > "$ENVF"; chmod 644 "$ENVF"
cp "$ENVF" "$T/before"
SALA_BOARD_URL=https://zz-board.example.test run --from "$T/screen.env" screenbox
[ "$rc" = 1 ] && line "SALA_BOARD_URL: DIFFERS there (kept)" && cmp -s "$ENVF" "$T/before" && [ "$(ls -A "$DIR")" = env ] \
    && ok "nothing written while one differs" || bad "differs: rc=$rc $out"

echo "== --overwrite: values and files copied, mode 600"
SALA_BOARD_URL=https://zz-board.example.test run --from "$T/screen.env" --overwrite screenbox
[ "$rc" = 1 ] && line "SALA_BOARD_URL: replaced" && line "SALA_SIGNIN_CHECK_URL: copied" && line "Still missing there: SALA_SCREEN_CERT, SALA_SCREEN_TLS_KEY" \
    && ok "it says what it did and what is still to get" || bad "apply: rc=$rc $out"
has 'SALA_BOARD_URL=https://zz-board.example.test' && has 'SALA_SIGNIN_CHECK_URL=https://zz-board.example.test' \
    && has 'SALA_OWNER_EMAILS=zz-owner@example.test, zz-other@example.test' && has 'SALA_OWNER_IDENTITY_HEADER=X-Zz-Identity' \
    && has 'SALA_SCREEN_SESSION_ADDRESS=192.0.2.7:8445' && has '# by hand' && has 'OTHER=kept' \
    && has "SALA_TRUSTED_PROXY_KEY_FILE=$DIR/proxy-key" && has "SALA_SCREEN_CERT=$DIR/screen.crt" && has "SALA_SCREEN_TLS_KEY=$DIR/screen.key" \
    && [ "$(grep -c '^SALA_BOARD_URL=' "$ENVF")" = 1 ] && ! grep -q ACCOUNT_SOURCE "$ENVF" \
    && ok "the env file there" || bad "env: $(sed 's/=.*//' "$ENVF" | paste -sd' ')"
cmp -s "$HOME/keys/proxy" "$DIR/proxy-key" && cmp -s "$HOME/keys/session" "$DIR/app-session-secret" && cmp -s "$HOME/keys/client" "$DIR/app-google-client-id" \
    && ok "the key files are byte for byte" || bad "files: $(ls -A "$DIR")"
modes=$(stat -c %a "$ENVF" "$DIR/proxy-key" "$DIR/app-session-secret" "$DIR/app-google-client-id" | sort -u)
[ "$modes" = 600 ] && [ "$(stat -c %a "$DIR")" = 700 ] && ok "mode 600 in a 700 folder" || bad "modes: $modes"
SALA_SCREEN_PEERS_KEY_FILE="$HOME/keys/proxy" SALA_SCREEN_PEERS_ADDRESS=192.0.2.9:8443 run --from "$T/screen.env" --overwrite screenbox
line "SALA_SCREEN_PEERS_KEY_FILE: copied" && has "SALA_SCREEN_PEERS_KEY_FILE=$DIR/peers-key" && has 'SALA_SCREEN_PEERS_ADDRESS=192.0.2.9:8443' \
    && cmp -s "$HOME/keys/proxy" "$DIR/peers-key" && ok "the second listener's settings and key file go too" || bad "peers: $out"
[[ $out == *"SALA_ACCOUNT_SOURCE is not copied"* && $out == *"tailscale cert"* ]] && ok "the account source and the certificate are explained" || bad "notes: $out"

has 'SALA_CHAT_SESSION=zz-chat-session' && has 'SALA_HELP_SESSION=zz-help-session' && has 'SALA_BRAND_SUFFIX=zz-brand-suffix' \
    && has 'SALA_CANVAS_FORWARD=1' && has 'SALA_CANVAS_FORWARD_URL=https://zz-canvas.example.test' \
    && ok "the page settings too" || bad "page settings: $(sed 's/=.*//' "$ENVF" | paste -sd' ')"
grep -qxF -- -T "$ARGS" && ok "ssh is given -T" || bad "no -T in ssh's arguments"

echo "== again: nothing changes"
echo c > "$DIR/screen.crt"; echo k > "$DIR/screen.key"
cp "$ENVF" "$T/before"
SALA_BOARD_URL=https://zz-board.example.test run --from "$T/screen.env" screenbox
[ "$rc" = 0 ] && line "SALA_TRUSTED_PROXY_KEY_FILE: already the same" && [[ $out != *": copied"* ]] && cmp -s "$ENVF" "$T/before" \
    && ok "a second run is a no-op" || bad "again: rc=$rc $out"

echo "== a changed key file is not replaced without --overwrite"
printf 'zz-proxy-key-changed\n' > "$HOME/keys/proxy"
SALA_BOARD_URL=https://zz-board.example.test SALA_APP_ORIGINS=https://zz-origin.example.test run --from "$T/screen.env" screenbox
[ "$rc" = 1 ] && line "SALA_TRUSTED_PROXY_KEY_FILE: DIFFERS there (kept)" && line "SALA_APP_ORIGINS: not copied (another one blocks it)" \
    && [ "$(cat "$DIR/proxy-key")" = zz-proxy-key-value ] && cmp -s "$ENVF" "$T/before" && ok "kept, and the new name waits" || bad "key: rc=$rc $out"

echo "== --check after the copy"
rm "$DIR/screen.crt"
run --check screenbox
[ "$rc" = 1 ] && line "SALA_TRUSTED_PROXY_KEY_FILE: present (required)" \
    && line "SALA_SCREEN_CERT: missing (set, but the file it names is not there) (required)" && ok "the certificate is still to get" || bad "check: rc=$rc $out"
echo c > "$DIR/screen.crt"
run --check screenbox
[ "$rc" = 0 ] && ok "all required there: exit 0" || bad "check, complete: rc=$rc $out"

echo "== --check reads the account's list of the live settings, not the staging copy"
export SALA_SCREEN_ROOT="$T/screen-root"; mkdir -p "$SALA_SCREEN_ROOT/etc/sala-screen"
run --check screenbox
[ "$rc" = 0 ] && [[ $out == *"has no list of its settings: run its install again"* ]] && ok "no list yet: it says so and reads the copy" || bad "unlisted: rc=$rc $out"
printf '%s\n' SALA_SIGNIN_CHECK_URL SALA_SCREEN_NAME SALA_SCREEN_SESSION_ADDRESS SALA_SCREEN_SESSION_NAME SALA_TRUSTED_PROXY_KEY_FILE \
    'SALA_SCREEN_CERT nofile' SALA_SCREEN_TLS_KEY > "$SALA_SCREEN_ROOT/etc/sala-screen.names"
run --check screenbox
[ "$rc" = 1 ] && line "SALA_SCREEN_NAME: present (required)" && line "SALA_BOARD_URL: missing (optional)" \
    && line "SALA_SCREEN_CERT: missing (set, but the file it names is not there) (required)" && [[ $out == *"/etc/sala-screen.names"* ]] \
    && ok "the list's names, whatever the copy holds" || bad "live: rc=$rc $out"
unset SALA_SCREEN_ROOT

echo "== failures say no value"
: > "$SECOND/down"
run --from "$T/screen.env" screenbox
[ "$rc" = 3 ] && [[ $out == *"Connection timed out"* ]] && ok "an ssh failure is exit 3" || bad "down: rc=$rc $out"
rm "$SECOND/down"
rm "$DIR/proxy-key"; mkdir "$DIR/proxy-key"
run --from "$T/screen.env" screenbox
[ "$rc" = 1 ] && [[ $out == *"failed on the second machine (IsADirectoryError)"* ]] && ok "a failure there names its kind only" || bad "remote: rc=$rc $out"
SALA_TRUSTED_PROXY_KEY_FILE="$HOME/keys/zz-old-value" run screenbox
[ "$rc" = 2 ] && [ ! -s "$ARGS" ] && ok "an unreadable file here: nothing sent" || bad "unreadable: rc=$rc $out"
run "-oProxyCommand=true"
[ "$rc" = 2 ] && [ ! -s "$ARGS" ] && ok "a destination that is an option is refused" || bad "host: rc=$rc $out"

echo "== ~ and \$HOME in a value for the second machine are its home, not this one's"
rm -r "$DIR"
cat > "$T/there.env" <<'EOF'
SALA_SCREEN_CERT=~/zz-certs/a.crt
SALA_SCREEN_TLS_KEY=$HOME/zz-certs/a.key
EOF
SALA_SCREEN_SESSION_CA='${HOME}/zz-certs/ca.pem' run --from "$T/screen.env" --from "$T/there.env" screenbox
has "SALA_SCREEN_CERT=$SECOND/zz-certs/a.crt" && has "SALA_SCREEN_TLS_KEY=$SECOND/zz-certs/a.key" \
    && has "SALA_SCREEN_SESSION_CA=$SECOND/zz-certs/ca.pem" && cmp -s "$HOME/keys/session" "$DIR/app-session-secret" \
    && ok "expanded there; a key file here is still read from this home" || bad "home: rc=$rc $out"

echo "== a key file named outside the settings folder there gets no secret without --overwrite"
mkdir -p "$SECOND/elsewhere" "$SECOND/.config/elsewhere"
for outside in "$SECOND/elsewhere/key" "$DIR/../elsewhere/key"; do
    rm -r "$DIR"; mkdir -p "$DIR"
    printf 'SALA_TRUSTED_PROXY_KEY_FILE=%s\n' "$outside" > "$ENVF"; cp "$ENVF" "$T/before"
    run --from "$T/screen.env" screenbox
    [ "$rc" = 1 ] && line "SALA_TRUSTED_PROXY_KEY_FILE: NOT written (there it names a file outside ~/.config/sala-screen)" \
        && [[ $out == *"Nothing was written."* ]] && [ ! -e "$outside" ] && cmp -s "$ENVF" "$T/before" && [ "$(ls -A "$DIR")" = env ] \
        && ok "refused, nothing written" || bad "outside: rc=$rc $out"
done
run --from "$T/screen.env" --overwrite screenbox
cmp -s "$HOME/keys/proxy" "$outside" && ok "--overwrite writes it" || bad "outside, overwrite: rc=$rc $out"

echo "== no value in any output or ssh argument"
leaks=0
for s in "${SECRETS[@]}"; do ! grep -qF -- "$s" "$OUT" || leaks=$((leaks+1)); done
[ -s "$OUT" ] && [ "$leaks" = 0 ] && ok "none of ${#SECRETS[@]} values" || bad "$leaks value(s) reached the output or ssh's arguments"

[ "$fail" = 0 ] && echo "screensettings: pass" || echo "screensettings: FAIL"
exit $fail
