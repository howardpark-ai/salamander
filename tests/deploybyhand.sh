#!/usr/bin/env bash
# contrib/deploy-by-hand.sh: one commit to several hosts, rolled back when a host fails. Fake `ssh`, `sudo`, `gh` and `curl` on
# PATH (and a `gh` that must never be called, and `systemctl`); each "host" is a folder with its own checkout of a throwaway origin and a fake deploy.sh. Checks: what is refused before
# any host is reached (arguments, CI not green, CI not checkable), a good run, a failing host (that host and those already moved
# rolled back, the rest not tried), a web app that does not answer, a failure that moved nothing, a failed rollback, and a lost
# connection (never rolled back, and deploy.sh runs to its end there).
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
T=$(mktemp -d); exec {LOCKFD}<"$T"; flock -s "$LOCKFD"
trap 'rm -rf "$T"' EXIT
export HOME="$T/home" HOSTS="$T/hosts" DEPLOY_BY_HAND_WEB_TRIES=1
unset XDG_STATE_HOME XDG_RUNTIME_DIR SALA_CONFIG SALA_WEB_SOCKET
mkdir -p "$T/bin" "$HOME" "$HOSTS"; export PATH="$T/bin:$PATH"

cat > "$T/bin/ssh" <<'FAKE'
#!/bin/bash
while [ "$1" = -o ]; do shift 2; done
h=$1; shift
[ ! -e "$HOSTS/$h/unreachable" ] || exit 255
export FAKE_HOST=$h
if [ -e "$HOSTS/$h/drop" ]; then   # the connection goes while the host works: its output has nowhere to go
    "$@" > >(true) 2>&1; exit 255
fi
exec "$@"
FAKE
cat > "$T/bin/sudo" <<'FAKE'
#!/bin/bash
[ "$1 $2 $3 $4" = "-n -u appuser -H" ] || { echo "sudo: unexpected $*" >&2; exit 1; }
shift 4
[ ! -e "$HOSTS/$FAKE_HOST/nosudo" ] || { echo "sudo: a password is required" >&2; exit 1; }
HOME="$HOSTS/$FAKE_HOST" exec "$@"
FAKE
cat > "$T/bin/gh" <<'FAKE'
#!/bin/bash
echo "gh $*" >> "$HOSTS/../gh-calls"
exit 4
FAKE
cat > "$T/bin/systemctl" <<'FAKE'
#!/bin/bash
[ "$*" = "--user is-active sala-web.service" ] || exit 1
if [ -e "$HOME/noweb" ]; then echo inactive; exit 3; fi
echo active
FAKE
# GitHub's API for the CI question (FAKE_CI: "status conclusion", "" for no run), and a host's web app
cat > "$T/bin/curl" <<'FAKE'
#!/bin/bash
url="${!#}"
if [[ $url == https://api.github.com/* ]]; then
    [ -z "${FAKE_OFFLINE:-}" ] || exit 6
    sha=${url#*head_sha=}; sha=${sha%%&*}; ci="${FAKE_CI-completed success}"; run=""
    [ -z "$ci" ] || run="{\"head_sha\": \"$sha\", \"status\": \"${ci% *}\", \"conclusion\": \"${ci#* }\"}"
    printf '%s\n%s' "${FAKE_BODY-{\"workflow_runs\": [$run]\}}" "${FAKE_HTTP:-200}"; exit
fi
[ ! -e "$HOME/noweb" ] || { printf 000; exit 7; }
# sala-web with sign-in required: no identity gets 401 on every path asked here but /sw.js
if [ -e "$HOME/salamander/WEB_BROKEN" ]; then printf 500
elif [ "${!#}" = http://localhost/sw.js ]; then printf 200
else printf 401; fi
FAKE
chmod +x "$T/bin/"*

git init -q -b main "$T/work"; cd "$T/work" || exit 1
git config user.email t@t; git config user.name t
mkdir lib; cp "$ROOT/lib/webunits.sh" lib/
cat > deploy.sh <<'FAKE'
#!/bin/bash
echo "${1:-deploy} $DEPLOY_TO" >> "$HOME/calls"
if [ "${1:-}" = --rollback ]; then
    [ ! -e "$HOME/norollback" ] || { echo "rollback: refused"; exit 1; }
    git reset -q --hard "$DEPLOY_TO"; exit 0
fi
[ ! -e "$HOME/refuses" ] || { echo "deploy refused: not today"; exit 1; }
dirty="$(git status --porcelain --untracked-files=no)"
[ -z "$dirty" ] || { echo "deploy refused: the production checkout has drifted: uncommitted changes to tracked files: ${dirty##* }"; exit 1; }
git reset -q --hard "$DEPLOY_TO"
[ ! -e "$HOME/fails" ] || { echo "a step failed"; exit 1; }
echo "changed: something"
FAKE
chmod +x deploy.sh; git add -A; git commit -qm base; OLD=$(git rev-parse HEAD)
echo new > new; git add -A; git commit -qm new; NEW=$(git rev-parse HEAD)
echo broken > WEB_BROKEN; git add -A; git commit -qm broken; BROKEN=$(git rev-parse HEAD)

fresh() {   # three hosts on the old commit, no faults
    rm -rf "$HOSTS"
    for h in hosta hostb hostc; do mkdir -p "$HOSTS/$h"; git clone -q "$T/work" "$HOSTS/$h/salamander"; git -C "$HOSTS/$h/salamander" reset -q --hard "$OLD"; done
}
run() { out=$(bash "$ROOT/contrib/deploy-by-hand.sh" "$@" 2>&1); rc=$?; }
at() { [ "$(git -C "$HOSTS/$1/salamander" rev-parse HEAD)" = "$2" ]; }
calls() { cat "$HOSTS/$1/calls" 2>/dev/null; }
line() { grep "appuser@$1: " <<<"$out"; }

echo "== refused before any host is reached"
fresh
run appuser "${NEW:0:12}" hosta; [ "$rc" = 1 ] && [[ $out == *"not a full 40-hex commit"* ]] && ok "a short commit" || bad "short: $out"
run appuser "$NEW" -oProxyCommand=x; [ "$rc" = 1 ] && [[ $out == *"is not a host name"* ]] && ok "a host that reads as an option" || bad "host: $out"
FAKE_CI="completed failure" run appuser "$NEW" hosta; [ "$rc" = 1 ] && [[ $out == *"CI on main is not green"* ]] && ok "CI failed" || bad "red: $out"
FAKE_CI="in_progress " run appuser "$NEW" hosta; [ "$rc" = 1 ] && [[ $out == *"CI on main is not green"* ]] && ok "CI running" || bad "running: $out"
FAKE_CI="" run appuser "$NEW" hosta; [ "$rc" = 1 ] && [[ $out == *"could not check CI"* ]] && ok "no CI run" || bad "no run: $out"
FAKE_HTTP=403 run appuser "$NEW" hosta; [ "$rc" = 1 ] && [[ $out == *"could not check CI: GitHub answered 403"* ]] && ok "GitHub's rate limit" || bad "limit: $out"
FAKE_BODY="<html>" run appuser "$NEW" hosta; [ "$rc" = 1 ] && [[ $out == *"GitHub's answer cannot be read"* ]] && ok "an unreadable answer" || bad "body: $out"
FAKE_OFFLINE=1 run appuser "$NEW" hosta; [ "$rc" = 1 ] && [[ $out == *"GitHub was not reached"* ]] && ok "GitHub not reached" || bad "offline: $out"
[ ! -e "$T/gh-calls" ] && ok "gh is never called" || bad "gh: $(cat "$T/gh-calls")"
[ -z "$(calls hosta)" ] && ok "no deploy.sh ran" || bad "ran: $(calls hosta)"

echo "== a good run"
fresh; run appuser "$NEW" hosta hostb
[ "$rc" = 0 ] && at hosta "$NEW" && at hostb "$NEW" && [[ $(line hosta) == *": deployed; live $NEW" ]] && [ "$(grep -c deploy-by-hand <<<"$out")" = 2 ] \
    && ok "both hosts deployed, one line each, though GET / answers 401 (sign-in required)" || bad "good: rc=$rc $out"

echo "== the second host fails after it moved"
fresh; touch "$HOSTS/hostb/fails"; run appuser "$NEW" hosta hostb hostc
[ "$rc" = 1 ] && at hosta "$OLD" && at hostb "$OLD" && [ "$(calls hostb)" = "deploy $NEW"$'\n'"--rollback $OLD" ] && [ -z "$(calls hostc)" ] \
    && [[ $(line hosta) == *"deployed; rolled back; live $OLD" ]] && [[ $(line hostb) == *"rolled back; live $OLD" ]] && [[ $(line hostc) == *"not tried"* ]] \
    && ok "it and the one before rolled back, the third not tried" || bad "fail: rc=$rc $out"

echo "== the web app does not answer 200"
fresh; run appuser "$BROKEN" hosta hostb
[ "$rc" = 1 ] && at hosta "$OLD" && [[ $(line hosta) == *"GET /sw.js 500); rolled back"* ]] && [ -z "$(calls hostb)" ] && ok "rolled back" || bad "web: rc=$rc $out"

echo "== a refusal moves nothing"
fresh; touch "$HOSTS/hostb/refuses"; run appuser "$NEW" hosta hostb
[ "$rc" = 1 ] && at hosta "$OLD" && [ "$(calls hostb)" = "deploy $NEW" ] && [[ $(line hostb) == *"checkout not moved: not today; live $OLD" ]] \
    && ok "only the host already moved is rolled back" || bad "refusal: rc=$rc $out"

echo "== sala-web inactive"
fresh; touch "$HOSTS/hosta/noweb"; run appuser "$NEW" hosta hostb
[ "$rc" = 0 ] && at hosta "$NEW" && [[ $(line hosta) == *"deployed, web check skipped, sala-web is inactive; live $NEW" ]] && [[ $(line hostb) == *": deployed; live $NEW" ]] \
    && ok "deployed, and the line says the check was skipped" || bad "noweb: rc=$rc $out"
fresh; touch "$HOSTS/hosta/noweb" "$HOSTS/hostb/fails"; run appuser "$NEW" hosta hostb
[ "$rc" = 1 ] && at hosta "$OLD" && [[ $(line hosta) == *"rolled back; live $OLD" ]] && ok "such a host rolls back without the check too" || bad "noweb back: rc=$rc $out"

echo "== local changes on a host"
fresh; echo edit >> "$HOSTS/hostb/salamander/deploy.sh"
run appuser "$NEW" hosta hostb
[ "$rc" = 1 ] && [[ $(line hostb) == *"checkout not moved: the production checkout has drifted: uncommitted changes to tracked files: deploy.sh; live "* ]] \
    && grep -qx edit "$HOSTS/hostb/salamander/deploy.sh" && [ -z "$(git -C "$HOSTS/hostb/salamander" stash list)" ] \
    && ok "refused, the line says which and why, the change is left as it was" || bad "dirty: rc=$rc $out"

echo "== a failed rollback is said"
fresh; touch "$HOSTS/hosta/fails" "$HOSTS/hosta/norollback"; run appuser "$NEW" hosta
[ "$rc" = 1 ] && [[ $(line hosta) == *"rollback failed"*"live $NEW" ]] && ok "rollback failed, live commit named" || bad "norollback: rc=$rc $out"

echo "== sudo refuses"
fresh; touch "$HOSTS/hostb/nosudo"; run appuser "$NEW" hosta hostb
[ "$rc" = 1 ] && at hosta "$OLD" && [[ $out == *"a password is required"* ]] && [[ $(line hostb) == *"nothing readable came back"* ]] && ok "reported, the first rolled back" || bad "sudo: rc=$rc $out"

echo "== a lost connection"
fresh; touch "$HOSTS/hostb/drop"; run appuser "$NEW" hosta hostb hostc
for ((n = 0; n < 50; n++)); do at hostb "$NEW" && break; sleep 0.1; done
[ "$rc" = 1 ] && at hostb "$NEW" && [ "$(calls hostb)" = "deploy $NEW" ] && [[ $(line hostb) == *"connection lost or never made, not rolled back: hostb may be on $NEW, check it by hand; live unknown" ]] \
    && at hosta "$OLD" && [ -z "$(calls hostc)" ] && ok "that host finishes and is left there; the one before rolled back" || bad "drop: rc=$rc calls=$(calls hostb) $out"
grep -q "changed: something" "$HOSTS/hostb/.local/state/salamander/deploy-by-hand.out" 2>/dev/null && ok "deploy.sh wrote its output on the host" || bad "no output file"

[ "$fail" = 0 ] && echo "deploybyhand: pass" || echo "deploybyhand: FAIL"
exit $fail
