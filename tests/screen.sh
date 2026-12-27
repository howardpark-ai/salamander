#!/usr/bin/env bash
# The screen server on a second machine (lib/screen.sh, web/contrib/sala-screen-*): a release keeps it at the released commit, and
# does nothing where none is set up. A fake `ssh` runs what deploy.sh sends in a stand-in home for the second machine, with fake
# `systemctl`, `uv`, `curl` and `sleep` there, against a throwaway origin, a clone standing in for the production checkout and a
# worktree standing in for the screen checkout, so no real host, unit or venv is touched. Checks: with SALA_SCREEN_SSH unset a deploy
# calls no ssh and reads as before; no checkout or units not enabled there: nothing touched; set up: moved to the released commit,
# synced, restarted, asked for an answer; already there: nothing; a failure is in the summary line, leaves the deploy a success and is
# tried again; a rollback takes the screen server along; a commit without a screen server is not checked out; --screen and --dry-run.
# And the two start scripts: what they refuse to start without, and what they run.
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
HOME="$SCREEN_HOME" XDG_RUNTIME_DIR="$SCREEN_HOME/run" exec "$@"
FAKE
# the production machine has no web step in these commits; a call to its systemctl or uv would be a mistake and is logged
cat > "$HOME/bin/systemctl" <<'FAKE'
#!/bin/bash
echo "local systemctl $*" >> "$FAKE_SSH_LOG"
FAKE
chmod +x "$HOME/bin/ssh" "$HOME/bin/systemctl"

B="$SCREEN_HOME/.local/bin"; CALLS="$SCREEN_HOME/calls"
mkdir -p "$B" "$SCREEN_HOME/enabled" "$SCREEN_HOME/inactive"
cat > "$B/systemctl" <<'FAKE'
#!/bin/bash
echo "systemctl $*" >> "$HOME/calls"
shift   # --user
case "$1" in
    is-enabled) [ -e "$HOME/enabled/$2" ] && echo enabled || { echo disabled; exit 1; } ;;
    is-active) [ ! -e "$HOME/inactive/${!#}" ] ;;
    restart) [ ! -e "$HOME/restart-fail" ] ;;
esac
FAKE
cat > "$B/uv" <<'FAKE'
#!/bin/bash
echo "uv $* (in $PWD)" >> "$HOME/calls"
[ ! -e "$HOME/uv-fail" ] || { echo "error: the lockfile needs to be updated" >&2; exit 1; }
FAKE
cat > "$B/curl" <<'FAKE'
#!/bin/bash
echo "curl $*" >> "$HOME/calls"
[ ! -e "$HOME/curl-fail" ]
FAKE
printf '#!/bin/bash\n' > "$B/sleep"
chmod +x "$B"/*

ORIGIN="$T/origin.git"; WORK="$T/work"; PROD="$T/prod"; SRC="$SCREEN_HOME/salamander"; CO="$SCREEN_HOME/salamander-screen"
git init -q --bare -b main "$ORIGIN"
git init -q -b main "$WORK"; git -C "$WORK" config user.email t@t; git -C "$WORK" config user.name t; git -C "$WORK" remote add origin "$ORIGIN"
push() { git -C "$WORK" add -A; git -C "$WORK" commit -q -m "$1"; git -C "$WORK" push -q origin main; }
commit() { mkdir -p "$WORK/lib"; echo "# $1" > "$WORK/lib/$1.sh"; push "$1"; }   # a change no web step and no install follows
mkdir -p "$WORK/web/contrib"; echo "# the screen start script" > "$WORK/web/contrib/sala-screen-web"; commit base
git clone -q "$ORIGIN" "$PROD"
git clone -q "$ORIGIN" "$SRC"
deploy() { : > "$FAKE_SSH_LOG"; : > "$CALLS"; out=$(SALA_DEPLOY_CHECKOUT="$PROD" bash "$ROOT/deploy.sh" "$@" 2>&1); rc=$?; }
on_screen() { SALA_SCREEN_SSH=screenbox deploy "$@"; }
last() { printf '%s\n' "$out" | tail -1; }
head_of() { git -C "$1" rev-parse HEAD; }
asked() { cat "$FAKE_SSH_LOG" 2>/dev/null; }
did() { cat "$CALLS" 2>/dev/null; }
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
git -C "$SRC" fetch -q origin; git -C "$SRC" worktree add -q --detach "$CO" origin/main
before=$(head_of "$CO")
commit three; on_screen
[ "$rc" = 0 ] && [ "$(head_of "$CO")" = "$before" ] && [[ $(did) != *restart* && $(did) != *uv* ]] && [[ $(last) != *"screen server"* ]] \
    && ok "units not enabled: the checkout stays, nothing synced or restarted" || bad "disabled: rc=$rc did=$(did) $out"
touch "$SCREEN_HOME/enabled/sala-screen-web.service"; commit four; on_screen
[ "$rc" = 0 ] && [ "$(head_of "$CO")" = "$before" ] && [[ $(did) != *restart* ]] && ok "one of the two enabled: left alone" || bad "half enabled: rc=$rc did=$(did) $out"
touch "$SCREEN_HOME/enabled/sala-screen-proxy.service"

echo "== set up: the released commit, synced, restarted, answering"
commit five; on_screen
[ "$rc" = 0 ] && [ "$(head_of "$CO")" = "$(head_of "$WORK")" ] && ! git -C "$CO" symbolic-ref -q HEAD >/dev/null && ok "the screen checkout is at the released commit, detached" || bad "moved: rc=$rc $out"
[[ $(did) == *"uv sync --frozen --quiet (in $CO/web)"*"daemon-reload"*"restart sala-screen-web.service sala-screen-proxy.service"*"curl "*"/sala-screen/web.sock http://localhost/manifest.webmanifest"* ]] \
    && ok "synced, reloaded, restarted, then asked over its socket" || bad "calls: $(did)"
[[ $(last) == "changed: "*"; screen server: updated" ]] && [[ $(asked) != *"local systemctl"* ]] && ok "the summary says so" || bad "summary: $(last)"
[ "$(cat "$MARK")" = "$(head_of "$WORK")" ] && ok "the commit is recorded there" || bad "mark: $(cat "$MARK" 2>/dev/null)"
on_screen
[ "$rc" = 0 ] && [ "$(last)" = "changed: nothing" ] && [[ $out == *"screen server: already at"* ]] && [[ $(did) != *restart* && $(did) != *uv* ]] \
    && ok "already there: no sync, no restart, nothing changed" || bad "again: rc=$rc did=$(did) $out"
touch "$SCREEN_HOME/inactive/sala-screen-proxy.service"; on_screen
[[ $(did) == *"restart sala-screen-web.service"* ]] && ok "a unit that is down is brought up again" || bad "down: $(did) $out"
rm "$SCREEN_HOME/inactive/sala-screen-proxy.service"

echo "== named in sala's config file"
mkdir -p "$HOME/.config/salamander"; printf 'export SALA_SCREEN_SSH="cfgbox"   # the screens\n' > "$HOME/.config/salamander/config"
commit six; deploy
[ "$rc" = 0 ] && [[ $(asked) == *" cfgbox bash -s -- "* ]] && [[ $(last) == *"; screen server: updated" ]] && ok "the config line names the machine" || bad "config: rc=$rc ssh=$(asked) $out"
rm "$HOME/.config/salamander/config"

echo "== a failure is said, fails nothing, and is tried again"
for case in uv-fail:"uv sync --frozen failed" restart-fail:"did not restart" curl-fail:"does not answer" down:"Connection timed out"; do
    flag=${case%%:*}; why=${case#*:}
    touch "$SCREEN_HOME/$flag"; commit "fail-$flag"; on_screen
    [ "$rc" = 0 ] && [ "$(head_of "$PROD")" = "$(head_of "$WORK")" ] && [[ $(last) == "changed: "*"; screen server: NOT updated ("*"$why"*")" ]] \
        && ok "$flag: the deploy succeeds and the summary says why" || bad "$flag: rc=$rc $out"
    [ "$(cat "$MARK" 2>/dev/null)" != "$(head_of "$WORK")" ] || bad "$flag: recorded as deployed although it failed"
    rm "$SCREEN_HOME/$flag"; on_screen
    [ "$rc" = 0 ] && [ "$(last)" = "changed: screen server: updated" ] && [ "$(cat "$MARK")" = "$(head_of "$WORK")" ] && ok "$flag gone: the next run brings it up to date" || bad "$flag retry: rc=$rc $out"
done
echo "local edit" >> "$CO/lib/base.sh"; kept=$(head_of "$CO"); commit seven; on_screen
[ "$rc" = 0 ] && [ "$(head_of "$CO")" = "$kept" ] && [[ $(last) == *"NOT updated (local changes in $CO; left as it was)" ]] && ok "local changes there are kept" || bad "dirty: rc=$rc $out"
git -C "$CO" checkout -q -- lib/base.sh
on_screen --screen
[ "$rc" = 0 ] && [ "$(head_of "$CO")" = "$(head_of "$PROD")" ] && [ "$(last)" = "screen server: updated" ] && ok "--screen brings it to this checkout's commit" || bad "--screen: rc=$rc $out"
rm "$MARK"; touch "$SCREEN_HOME/uv-fail"; on_screen --screen
[ "$rc" = 1 ] && [[ $(last) == "screen server: NOT updated ("* ]] && ok "--screen exits 1 when it fails" || bad "--screen fail: rc=$rc $out"
rm "$SCREEN_HOME/uv-fail"; on_screen --screen
SALA_SCREEN_SSH='-oProxyCommand=x' deploy --screen
[ "$rc" = 1 ] && [ -z "$(asked)" ] && [[ $out == *"not an ssh destination"* ]] && ok "a value that is an ssh option is not passed to ssh" || bad "option: rc=$rc ssh=$(asked) $out"

echo "== dry run and rollback"
prev=$(head_of "$PROD"); commit eight; on_screen --dry-run
[ "$rc" = 0 ] && [ -z "$(asked)" ] && [[ $out == *"a deploy would then bring screenbox to the same commit"* ]] && ok "--dry-run says it and calls nothing" || bad "dry: rc=$rc ssh=$(asked) $out"
on_screen
DEPLOY_TO="$prev" on_screen --rollback
[ "$rc" = 0 ] && [ "$(head_of "$PROD")" = "$prev" ] && [ "$(head_of "$CO")" = "$prev" ] && [ "$(last)" = "screen server: updated" ] && ok "a rollback takes the screen server back too" || bad "rollback: rc=$rc prod=$(head_of "$PROD") screen=$(head_of "$CO") $out"
on_screen
rm "$WORK/web/contrib/sala-screen-web"; push "no screen server"; kept=$(head_of "$CO"); on_screen
[ "$rc" = 0 ] && [ "$(head_of "$CO")" = "$kept" ] && [[ $(last) == *"that commit has no screen server"* ]] && ok "a commit without a screen server is not checked out there" || bad "no server: rc=$rc $out"

echo "== the start scripts"
APP="$T/app"; mkdir -p "$APP/web/contrib" "$APP/web/.venv/bin" "$T/rt"
cp "$ROOT/web/contrib/sala-screen-web" "$ROOT/web/contrib/sala-screen-proxy" "$APP/web/contrib/"
printf '#!/bin/bash\necho "role=$SALA_WEB_ROLE socket=$SALA_WEB_SOCKET"\n' > "$APP/web/.venv/bin/sala-web"
printf '#!/bin/bash\necho "python $*"\n' > "$APP/web/.venv/bin/python"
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
[ "$rc" = 0 ] && [ "$out" = "role=screen socket=$T/rt/sala-screen/web.sock" ] && ok "web: always the screen role, on its own socket" || bad "web: rc=$rc $out"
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
    grep -qx "ExecStart=%h/salamander-screen/web/contrib/sala-screen-$u" "$f" && [ -x "$ROOT/web/contrib/sala-screen-$u" ] && grep -qx 'RestartPreventExitStatus=78' "$f" \
        && ok "sala-screen-$u.service starts its script from the screen checkout" || bad "unit $u"
done

[ "$fail" = 0 ] && echo "screen: pass" || echo "screen: FAIL"
exit $fail
