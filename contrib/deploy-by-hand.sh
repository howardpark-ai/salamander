#!/usr/bin/env bash
# contrib/deploy-by-hand.sh <app-user> <commit> <host>...
#
# Deploys one commit to hosts, one after another, each with the app's own deploy.sh (~<app-user>/salamander), run as that user
# over `ssh <host> sudo -n -u <app-user>`. A host is good when deploy.sh exits 0 and GET /sw.js on the web app's socket answers 200
# (not /: the sign-in guard answers 401 there with no identity, and serves /sw.js without one).
# Where sala-web.service is inactive before the deploy, there is nothing to ask and the line says the check was skipped.
# At the first host that is not good, the rest are left alone, and that host and those already moved are rolled back with
# `deploy.sh --rollback` to the commit each was on. A refusal of deploy.sh (local changes, say) is on the host's line;
# nothing there is cleaned or stashed. A host whose connection was lost is never rolled back: its line names it and the commit
# it may be on.
# Refused unless the `tests` run for the commit's push to main is green, as GitHub's API says without a sign-in (curl; no
# answer, a rate limit included, is a refusal). A push to main runs no suites (the `changes` job alone), so that the tests
# passed rests on the merge queue.
# One log line per host on stdout. Exit 0 when every host is good, 1 when not, 2 on a usage error.
set -euo pipefail

[ $# -ge 3 ] || { echo "usage: contrib/deploy-by-hand.sh <app-user> <40-hex commit> <host>..." >&2; exit 2; }
user=$1 sha=$2; shift 2; hosts=("$@")
refuse() { echo "deploy by hand refused: $*" >&2; exit 1; }
[[ $user =~ ^[a-z_][a-z0-9_-]*$ ]] || refuse "'$user' is not a user name"
[[ $sha =~ ^[0-9a-f]{40}$ ]] || refuse "'$sha' is not a full 40-hex commit"
seen=" "
for h in "${hosts[@]}"; do
    [[ $h =~ ^[A-Za-z0-9_][A-Za-z0-9_.@-]*$ ]] || refuse "'$h' is not a host name"
    [[ $seen != *" $h "* ]] || refuse "host $h is named twice"
    seen+="$h "
done

url="https://api.github.com/repos/howardpark-ai/salamander/actions/workflows/tests.yml/runs?branch=main&event=push&head_sha=$sha&per_page=1"
answer="$(curl -sS --max-time 30 -w '\n%{http_code}' "$url")" || refuse "could not check CI: GitHub was not reached"
code=${answer##*$'\n'}
[ "$code" = 200 ] || refuse "could not check CI: GitHub answered $code (403 and 429 are its rate limit for calls without a sign-in)"
ci="$(python3 -I -c '
import json, sys
runs = json.loads(sys.argv[1])["workflow_runs"]
if runs:
    assert runs[0]["head_sha"] == sys.argv[2]
    print(runs[0]["status"], runs[0]["conclusion"])
' "${answer%$'\n'*}" "$sha" 2>/dev/null)" || refuse "could not check CI: GitHub's answer cannot be read"
case "$ci" in
    "completed success") ;;
    "") refuse "could not check CI: no run of the tests workflow on main for $sha" ;;
    *) refuse "CI on main is not green for $sha ($ci)" ;;
esac

# Runs on the host as the app user: <deploy|rollback> <commit> <ask|skip the web app>. Read whole before it runs (the braces), so a connection lost
# halfway through sending it runs nothing. deploy.sh writes to a file there, so a lost connection does not stop it.
remote="$(cat <<'REMOTE'
{
set -u
trap '' HUP
mode=$1 to=$2 web=$3
cd "$HOME/salamander" || exit 1
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
old="$(git rev-parse --verify HEAD)" || exit 1
. lib/webunits.sh || exit 1
sock="$(web_setting SALA_WEB_SOCKET)"
sock="${sock:-$XDG_RUNTIME_DIR/sala-web/sala-web.sock}"
out="${XDG_STATE_HOME:-$HOME/.local/state}/salamander/deploy-by-hand.out"
mkdir -p "$(dirname "$out")" || exit 1
flag=""; [ "$mode" != rollback ] || flag=--rollback
# asked before deploy.sh runs: where the unit is inactive the web app is not served from this host
[ "$web" != ask ] || [ "$(systemctl --user is-active sala-web.service 2>/dev/null)" != inactive ] || web=skip
rc=0; DEPLOY_TO="$to" ./deploy.sh $flag </dev/null >"$out" 2>&1 || rc=$?
code=000; tries=${DEPLOY_BY_HAND_WEB_TRIES:-30}
[ "$web" != skip ] || { code=skip; tries=0; }
for ((i = 0; i < tries; i++)); do
    code="$(curl -s -o /dev/null -m 5 -w '%{http_code}' --unix-socket "$sock" http://localhost/sw.js)" || code=000
    [ "$code" != 200 ] || break
    sleep 1
done
live="$(git rev-parse --verify HEAD)" || live=unreadable
[ "$rc" = 0 ] || tail -n 20 "$out"
[ "$rc" = 0 ] || sed -n 's/^deploy refused: /deploy-by-hand-why: /p' "$out" | tail -n 1
echo "deploy-by-hand-result: $rc $old $live $code"
exit 0
}
REMOTE
)"

# on_host <host> <deploy|rollback> <commit> <ask|skip>: sets RC, OLD, LIVE, CODE, WHY and STATE (read, lost or unreadable)
on_host() {
    local reply status=0 line
    reply="$(ssh -o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=15 "$1" \
        sudo -n -u "$user" -H bash -s -- "$2" "$3" "$4" <<<"$remote" 2>&1)" || status=$?
    RC="" OLD="" LIVE=unknown CODE="" WHY=""
    if [ "$status" = 255 ]; then STATE=lost; return; fi
    line="$(sed -n 's/^deploy-by-hand-result: //p' <<<"$reply" | tail -n 1)"
    if [ "$status" = 0 ] && [[ $line =~ ^([0-9]+)\ ([0-9a-f]{40})\ ([0-9a-f]{40})\ ([0-9]{3}|skip)$ ]]; then
        STATE=read RC=${BASH_REMATCH[1]} OLD=${BASH_REMATCH[2]} LIVE=${BASH_REMATCH[3]} CODE=${BASH_REMATCH[4]}
        WHY="$(sed -n 's/^deploy-by-hand-why: //p' <<<"$reply" | tail -n 1)"
        [ "$RC" = 0 ] || grep -v '^deploy-by-hand-' <<<"$reply" | sed "s/^/  $1: /" >&2
    else
        STATE=unreadable
        sed "s/^/  $1: /" <<<"$reply" >&2
    fi
}

# what a line says of the web app
web_said() { if [ "$1" = skip ]; then echo "web check skipped, sala-web is inactive"; else echo "GET /sw.js $1"; fi; }
good() { [ "$STATE" = read ] && [ "$RC" = 0 ] && { [ "$CODE" = 200 ] || [ "$CODE" = skip ]; }; }

result=() live=() before=() web=() undo=() failed=0
for i in "${!hosts[@]}"; do result[i]="not tried" live[i]=unknown; done
for i in "${!hosts[@]}"; do
    on_host "${hosts[i]}" deploy "$sha" ask
    live[i]=$LIVE before[i]=$OLD web[i]=ask
    [ "$CODE" != skip ] || web[i]=skip
    case $STATE in
        lost) result[i]="connection lost or never made, not rolled back: ${hosts[i]} may be on $sha, check it by hand"; failed=1 ;;
        unreadable) result[i]="failed, nothing readable came back, not rolled back: ${hosts[i]} may be on $sha, check it by hand"; failed=1 ;;
        read)
            [ "$OLD" = "$LIVE" ] || undo=("$i" ${undo[@]+"${undo[@]}"})
            if good; then
                result[i]="deployed"
                [ "$CODE" != skip ] || result[i]+=", $(web_said skip)"
            else
                result[i]="failed (deploy.sh exit $RC, $(web_said "$CODE"))"; failed=1
                [ "$OLD" != "$LIVE" ] || result[i]+=", checkout not moved"
                [ -z "$WHY" ] || result[i]+=": $WHY"
            fi ;;
    esac
    [ "$failed" = 0 ] || break
done

if [ "$failed" = 1 ]; then
    for i in ${undo[@]+"${undo[@]}"}; do
        was=${result[i]}
        on_host "${hosts[i]}" rollback "${before[i]}" "${web[i]}"
        live[i]=$LIVE
        may="${hosts[i]} may be on ${before[i]} or still on $sha, check it by hand"
        if [ "$STATE" = lost ]; then result[i]="$was; connection lost during the rollback: $may"
        elif good && [ "$LIVE" = "${before[i]}" ]; then result[i]="$was; rolled back"
        elif [ "$STATE" = read ]; then result[i]="$was; rollback failed (deploy.sh exit $RC, $(web_said "$CODE"))${WHY:+: $WHY}: check this host by hand"
        else result[i]="$was; rollback failed, nothing readable came back: $may"
        fi
    done
fi

for i in "${!hosts[@]}"; do
    echo "$(date -u +%FT%TZ) deploy-by-hand $sha $user@${hosts[i]}: ${result[i]}; live ${live[i]}"
done
exit "$failed"
