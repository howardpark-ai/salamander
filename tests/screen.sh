#!/usr/bin/env bash
# The screen server on a second machine (lib/screen.sh, web/contrib/sala-screen-*): a release has it brought to main, and does
# nothing where none is set up. A fake `ssh` runs what deploy.sh sends in a stand-in home for the second machine, with a fake
# `systemctl` there whose `start` of the update unit moves a clone standing in for /opt/sala-screen/checkout to the throwaway origin's
# main, so no real host, unit or venv is touched. Checks: with SALA_SCREEN_SSH unset a deploy calls no ssh and reads as before; no
# checkout or units not enabled there: nothing touched and no user unit asked about; set up: the update unit started, the commit
# recorded; already there: nothing; a failure is in the summary line, leaves the deploy a success and is tried again; main past the
# release and a rollback are said as what they are; --screen and --dry-run. And the two start scripts: what they refuse to start
# without, and what they run.
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
exec 9<"$T"; flock -n 9 || true   # held while the suite runs, so no age-based sweep takes the folder
export HOME="$T/home"; mkdir -p "$HOME/bin"; export PATH="$HOME/bin:$PATH"
export XDG_RUNTIME_DIR="$HOME/run"
unset SALA_DEPLOY_QUIET_S SALA_DEPLOY_QUIET_CAP_S SALA_CONFIG SALA_LOG_DIR SALA_DEPLOY_LOCK_WAIT SALA_DEPLOY_CHECKOUT SALA_SCREEN_SSH XDG_CONFIG_HOME XDG_STATE_HOME
export FAKE_SSH_LOG="$T/ssh-calls" SCREEN_HOME="$T/second"
cat > "$HOME/bin/ssh" <<'FAKE'
#!/bin/bash
echo "ssh $*" >> "$FAKE_SSH_LOG"
[ ! -e "$SCREEN_HOME/down" ] || { echo "ssh: connect to host screenbox port 22: Connection timed out" >&2; exit 255; }
while [ "$1" = -o ]; do shift 2; done
shift   # the host
HOME="$SCREEN_HOME" XDG_RUNTIME_DIR="$SCREEN_HOME/run" PATH="$SCREEN_HOME/.local/bin:$PATH" exec "$@"
FAKE
# the production machine has no web step in these commits; a call to its systemctl or uv would be a mistake and is logged
cat > "$HOME/bin/systemctl" <<'FAKE'
#!/bin/bash
echo "local systemctl $*" >> "$FAKE_SSH_LOG"
FAKE
chmod +x "$HOME/bin/ssh" "$HOME/bin/systemctl"

B="$SCREEN_HOME/.local/bin"; CALLS="$SCREEN_HOME/calls"
export SALA_SCREEN_ROOT="$SCREEN_HOME/root"; CO="$SALA_SCREEN_ROOT/opt/sala-screen/checkout"
mkdir -p "$B" "$SCREEN_HOME/enabled" "$SCREEN_HOME/inactive"
cat > "$B/systemctl" <<'FAKE'
#!/bin/bash
echo "systemctl $*" >> "$HOME/calls"
[ "$1" != --no-ask-password ] || shift
co="$SALA_SCREEN_ROOT/opt/sala-screen/checkout"
case "$1" in
    is-enabled) [ -e "$HOME/enabled/$2" ] && echo enabled || { echo disabled; exit 1; } ;;
    --user) [ -e "$HOME/enabled/user" ] && echo enabled || { echo disabled; exit 1; } ;;
    is-active) [ ! -e "$HOME/inactive/${!#}" ] ;;
    start)   # what sala-screen-update.service does, as far as the release can see it
        [ ! -e "$HOME/update-fail" ] || exit 1
        git -C "$co" fetch -q origin && git -C "$co" checkout -q --force --detach origin/main
        [ ! -e "$HOME/head-link" ] || ln -sf "$HOME/private" "$co/.git/HEAD" ;;
    *) exit 1 ;;
esac
FAKE
chmod +x "$B"/*

ORIGIN="$T/origin.git"; WORK="$T/work"; PROD="$T/prod"
git init -q --bare -b main "$ORIGIN"
git init -q -b main "$WORK"; git -C "$WORK" config user.email t@t; git -C "$WORK" config user.name t; git -C "$WORK" remote add origin "$ORIGIN"
push() { git -C "$WORK" add -A; git -C "$WORK" commit -q -m "$1"; git -C "$WORK" push -q origin main; }
commit() { mkdir -p "$WORK/lib"; echo "# $1" > "$WORK/lib/$1.sh"; push "$1"; }   # a change no web step and no install follows
commit base
git clone -q "$ORIGIN" "$PROD"
deploy() { : > "$FAKE_SSH_LOG"; : > "$CALLS"; out=$(SALA_DEPLOY_CHECKOUT="$PROD" bash "$ROOT/deploy.sh" "$@" 2>&1); rc=$?; }
on_screen() { SALA_SCREEN_SSH=screenbox deploy "$@"; }
last() { printf '%s\n' "$out" | tail -1; }
head_of() { git -C "$1" rev-parse HEAD; }
asked() { cat "$FAKE_SSH_LOG" 2>/dev/null; }
did() { cat "$CALLS" 2>/dev/null; }
started() { [[ $(did) == *"start sala-screen-update.service"* ]]; }
MARK="$SCREEN_HOME/.local/state/sala-screen/deployed"

echo "== off: no SALA_SCREEN_SSH, no ssh and the same summary line"
commit one; deploy
[ "$rc" = 0 ] && [ -z "$(asked)" ] && [[ $(last) == "changed: "*"install.sh not needed" ]] && [[ $out != *"screen server"* ]] \
    && ok "a deploy calls nothing and says nothing of a screen server" || bad "off: rc=$rc ssh=$(asked) $out"
deploy
[ "$rc" = 0 ] && [ -z "$(asked)" ] && [ "$(last)" = "changed: nothing" ] && ok "nothing to deploy: as before" || bad "off, nothing: rc=$rc $out"
deploy --screen
[ "$rc" = 0 ] && [ -z "$(asked)" ] && [[ $out == *"SALA_SCREEN_SSH is not set; nothing to do"* ]] && ok "--screen: nothing to do" || bad "off, --screen: rc=$rc $out"

echo "== named, but nothing set up there: nothing is touched"
commit two; on_screen
[ "$rc" = 0 ] && [[ $(asked) == "ssh "*" screenbox bash -s -- $(head_of "$WORK")" ]] && [ -z "$(did)" ] && [ ! -e "$CO" ] \
    && [[ $out == *"none set up and enabled on screenbox"* ]] && [[ $(last) != *"screen server"* ]] && ok "no checkout: asked, nothing run, the summary as before" || bad "no checkout: rc=$rc ssh=$(asked) did=$(did) $out"
mkdir -p "$SCREEN_HOME/salamander-screen/.git"; commit two-old; on_screen
[ "$rc" = 0 ] && ! started && [[ $(last) != *"screen server"* ]] && ok "an earlier setup that is switched off: nothing to do" || bad "old, off: rc=$rc did=$(did) $out"
touch "$SCREEN_HOME/enabled/user"; commit two-old-on; on_screen
[ "$rc" = 0 ] && ! started && [ ! -e "$MARK" ] && [[ $(last) == *"; screen server: NOT updated (it still runs under this account and is no longer updated; "*")" ]] \
    && ok "an earlier setup that still runs under the operator's account: said in the summary, not left behind in silence" || bad "old, on: rc=$rc did=$(did) $out"
git clone -q "$ORIGIN" "$CO"; git -C "$CO" checkout -q --detach
before=$(head_of "$CO")
commit three; on_screen
[ "$rc" = 0 ] && [ "$(head_of "$CO")" = "$before" ] && ! started && [[ $(last) != *"screen server"* ]] && ok "units not enabled: no update started" || bad "disabled: rc=$rc did=$(did) $out"
touch "$SCREEN_HOME/enabled/sala-screen-web.service"; commit four; on_screen
[ "$rc" = 0 ] && ! started && ok "one of the two enabled: left alone" || bad "half enabled: rc=$rc did=$(did) $out"
touch "$SCREEN_HOME/enabled/sala-screen-proxy.service"

echo "== set up: the update unit started, nothing else done as the releasing account"
commit five; on_screen
[ "$rc" = 0 ] && started && [ "$(head_of "$CO")" = "$(head_of "$WORK")" ] && [[ $(last) == "changed: "*"; screen server: updated" ]] \
    && ok "moved to the released commit, and the summary says so" || bad "moved: rc=$rc did=$(did) $out"
! grep -qE -- '--user|daemon-reload|restart| enable| link' "$CALLS" && ok "no user unit is read, made or started; only the one start" || bad "calls: $(did)"
[ "$(cat "$MARK")" = "$(head_of "$WORK") $(head_of "$CO")" ] && ok "the commit is recorded there" || bad "mark: $(cat "$MARK" 2>/dev/null)"
on_screen
[ "$rc" = 0 ] && [ "$(last)" = "changed: nothing" ] && [[ $out == *"screen server: already updated for"* ]] && ! started \
    && ok "already there: nothing started, nothing changed" || bad "again: rc=$rc did=$(did) $out"
touch "$SCREEN_HOME/inactive/sala-screen-proxy.service"; on_screen
started && [[ $(last) == *"NOT updated (sala-screen-proxy.service is not running after the update)" ]] \
    && ok "a unit that is down: updated again, and said when it stays down" || bad "down: $(did) $out"
rm "$SCREEN_HOME/inactive/sala-screen-proxy.service"

echo "== named in sala's config file"
mkdir -p "$HOME/.config/salamander"; printf 'export SALA_SCREEN_SSH="cfgbox"   # the screens\n' > "$HOME/.config/salamander/config"
commit six; deploy
[ "$rc" = 0 ] && [[ $(asked) == *" cfgbox bash -s -- "* ]] && [[ $(last) == *"; screen server: updated" ]] && ok "the config line names the machine" || bad "config: rc=$rc ssh=$(asked) $out"
rm "$HOME/.config/salamander/config"

echo "== a failure is said, fails nothing, and is tried again"
for case in update-fail:"sala-screen-update.service failed" down:"Connection timed out"; do
    flag=${case%%:*}; why=${case#*:}
    touch "$SCREEN_HOME/$flag"; commit "fail-$flag"; on_screen
    [ "$rc" = 0 ] && [ "$(head_of "$PROD")" = "$(head_of "$WORK")" ] && [[ $(last) == "changed: "*"; screen server: NOT updated ("*"$why"*")" ]] \
        && ok "$flag: the deploy succeeds and the summary says why" || bad "$flag: rc=$rc $out"
    [[ "$(cat "$MARK" 2>/dev/null)" != "$(head_of "$WORK")"* ]] || bad "$flag: recorded as deployed although it failed"
    rm "$SCREEN_HOME/$flag"; on_screen
    [ "$rc" = 0 ] && [ "$(last)" = "changed: screen server: updated" ] && [ "$(cat "$MARK")" = "$(head_of "$WORK") $(head_of "$WORK")" ] && ok "$flag gone: the next run brings it up to date" || bad "$flag retry: rc=$rc $out"
done
secret=0123456789abcdef0123456789abcdef01234567   # 40 hex, so only the link gives it away
echo "$secret" > "$SCREEN_HOME/private"; touch "$SCREEN_HOME/head-link"; commit head-link; on_screen
[ "$rc" = 0 ] && [[ $out != *"${secret:0:9}"* ]] && ! grep -qs "$secret" "$MARK" && [[ $(last) == *"NOT updated ("*"names no commit after the update)" ]] \
    && ok "a checkout whose HEAD links to a file of the releasing account: not read out" || bad "head link: rc=$rc mark=$(cat "$MARK" 2>/dev/null) $out"
rm "$SCREEN_HOME/head-link" "$CO/.git/HEAD"; head_of "$PROD" > "$CO/.git/HEAD"; on_screen
[ "$rc" = 0 ] && [ "$(last)" = "changed: screen server: updated" ] || bad "head link gone: rc=$rc $out"
rm "$MARK"; touch "$SCREEN_HOME/update-fail"; on_screen --screen
[ "$rc" = 1 ] && [[ $(last) == "screen server: NOT updated ("* ]] && ok "--screen exits 1 when it fails" || bad "--screen fail: rc=$rc $out"
rm "$SCREEN_HOME/update-fail"; on_screen --screen
[ "$rc" = 0 ] && [ "$(last)" = "screen server: updated" ] && ok "--screen alone brings it up to date" || bad "--screen: rc=$rc $out"
SALA_SCREEN_SSH='-oProxyCommand=x' deploy --screen
[ "$rc" = 1 ] && [ -z "$(asked)" ] && [[ $out == *"not an ssh destination"* ]] && ok "a value that is an ssh option is not passed to ssh" || bad "option: rc=$rc ssh=$(asked) $out"

echo "== dry run and rollback"
prev=$(head_of "$PROD"); commit eight; on_screen --dry-run
[ "$rc" = 0 ] && [ -z "$(asked)" ] && [[ $out == *"a deploy would then bring screenbox to the same commit"* ]] && ok "--dry-run says it and calls nothing" || bad "dry: rc=$rc ssh=$(asked) $out"
on_screen
DEPLOY_TO="$prev" on_screen --rollback
[ "$rc" = 0 ] && [ "$(head_of "$PROD")" = "$prev" ] && [ "$(head_of "$CO")" = "$(head_of "$WORK")" ] && [ "$(last)" = "screen server: updated to main ($(head_of "$WORK" | cut -c1-9)), not this commit" ] \
    && ok "a rollback: the screen server stays at main, and the summary says it" || bad "rollback: rc=$rc prod=$(head_of "$PROD") screen=$(head_of "$CO") $out"
on_screen --screen
[ "$rc" = 0 ] && ! started && ok "asked again for the same commit: nothing started" || bad "rollback again: rc=$rc did=$(did) $out"

echo "== the start scripts"
APP="$T/app"; mkdir -p "$APP/web/contrib" "$APP/web/.venv/bin" "$T/rt"
cp "$ROOT/web/contrib/sala-screen-web" "$ROOT/web/contrib/sala-screen-proxy" "$APP/web/contrib/"
printf '#!/bin/bash\n[ "$1" != -c ] || { echo "role=$SALA_WEB_ROLE socket=$SALA_WEB_SOCKET src=$PYTHONPATH run=$2"; exit; }\necho "python $*"\n' > "$APP/web/.venv/bin/python"
printf '#!/bin/bash\necho "caddy $*" >> "%s/caddy-calls"\n' "$T" > "$HOME/bin/caddy"
chmod +x "$APP/web/.venv/bin/"* "$HOME/bin/caddy"
printf 'fake-key\n' > "$T/key"
start() { out=$(env -i PATH="$PATH" HOME="$HOME" XDG_RUNTIME_DIR="$T/rt" "$@" 2>&1); rc=$?; }
W="$APP/web/contrib/sala-screen-web"; P="$APP/web/contrib/sala-screen-proxy"
start SALA_TRUSTED_PROXY_KEY_FILE="$T/key" SALA_OWNER_EMAILS=a@example.test "$W"
[ "$rc" = 78 ] && [[ $out == *"SALA_SIGNIN_CHECK_URL is not set"* ]] && ok "web: no board server named, no start (an address list alone is not enough)" || bad "no url: rc=$rc $out"
start SALA_TRUSTED_PROXY_KEY_FILE="$T/key" SALA_SIGNIN_CHECK_URL='   ' "$W"
[ "$rc" = 78 ] && ok "web: a blank setting is not set" || bad "blank url: rc=$rc $out"
start SALA_SIGNIN_CHECK_URL=https://board.example.test "$W"
[ "$rc" = 78 ] && [[ $out == *"SALA_TRUSTED_PROXY_KEY_FILE is not set"* ]] && ok "web: no key file, no start" || bad "no key: rc=$rc $out"
start SALA_SIGNIN_CHECK_URL=https://board.example.test SALA_TRUSTED_PROXY_KEY_FILE="$T/key" SALA_WEB_ROLE= SALA_WEB_SOCKET=/elsewhere "$W"
[ "$rc" = 0 ] && [ "$out" = "role=screen socket=$T/rt/sala-screen/web.sock src=$APP/web/contrib/../src run=from sala_web.app import main; main()" ] && ok "web: always the screen role, on its own socket" || bad "web: rc=$rc $out"
SET=(SALA_SCREEN_NAME=screens.example.test SALA_SCREEN_CERT=/srv/demo/c.pem SALA_SCREEN_TLS_KEY=/srv/demo/k.pem SALA_SCREEN_SESSION_ADDRESS=192.0.2.2:8445
     SALA_SCREEN_SESSION_NAME=sessions.example.test SALA_TRUSTED_PROXY_KEY_FILE="$T/key")
start "${SET[@]:1}" "$P"
[ "$rc" = 78 ] && [[ $out == *"SALA_SCREEN_NAME is not set"* ]] && [ ! -e "$T/caddy-calls" ] && ok "proxy: a missing setting, no start" || bad "missing: rc=$rc $out"
start "${SET[@]}" SALA_TRUSTED_PROXY_KEY_FILE="$T/nokey" "$P"
[ "$rc" = 78 ] && [ ! -e "$T/caddy-calls" ] && ok "proxy: no key in the key file, no start" || bad "no key file: rc=$rc $out"
start "${SET[@]}" "$P"
want="python -m sala_web.split --name screens.example.test --port 8445 --bind 127.0.0.1 --cert /srv/demo/c.pem --tls-key /srv/demo/k.pem --key-file $T/key --socket $T/rt/sala-screen/web.sock --session-address 192.0.2.2:8445 --session-name sessions.example.test --relay-address 127.0.0.1"
[ "$rc" = 0 ] && [ "$(cat "$T/rt/sala-screen-proxy/Caddyfile")" = "$want" ] && [ "$(cat "$T/caddy-calls")" = "caddy run --config $T/rt/sala-screen-proxy/Caddyfile --adapter caddyfile" ] \
    && ok "proxy: the configuration made from the checkout (loopback, port 8445 by default), then Caddy on it" || bad "proxy: rc=$rc $out $(cat "$T/rt/sala-screen-proxy/Caddyfile" 2>/dev/null)"
for u in web proxy; do
    f="$ROOT/web/contrib/sala-screen-$u.service"
    grep -qE "^ExecStart=.*/opt/sala-screen/checkout/web/contrib/sala-screen-$u$" "$f" && [ -x "$ROOT/web/contrib/sala-screen-$u" ] && grep -qx 'RestartPreventExitStatus=78' "$f" \
        && ok "sala-screen-$u.service starts its script from the screen checkout" || bad "unit $u"
done

[ "$fail" = 0 ] && echo "screen: pass" || echo "screen: FAIL"
exit $fail
