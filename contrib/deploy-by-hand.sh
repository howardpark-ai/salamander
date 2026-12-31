#!/usr/bin/env bash
# contrib/deploy-by-hand.sh <app-user> <commit> <host>...
#
# Deploys one commit to hosts, one after another, each with the app's own deploy.sh (~<app-user>/salamander), run as that user
# over `ssh <host> sudo -n -u <app-user>`. A host is good when deploy.sh exits 0 and GET /sw.js on the web app's socket answers 200
# (not /: the sign-in guard answers 401 there with no identity, and serves /sw.js without one).
# At the first host that is not, the rest are left alone, and that host and those already moved are rolled back with
# `deploy.sh --rollback` to the commit each was on. A host whose connection was lost is never rolled back: it is only reported.
# Refused unless the `tests` run for the commit's push to main is green; `gh` (run in this checkout) answers that. A push to
# main runs no suites (the `changes` job alone), so that the tests passed rests on the merge queue.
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

cd "$(dirname "$0")/.."
ci="$(gh run list --workflow tests.yml --branch main --event push --commit "$sha" --limit 1 --json status,conclusion \
    --jq '.[] | "\(.status) \(.conclusion)"')" || refuse "could not check CI: gh failed"
case "$ci" in
    "completed success") ;;
    "") refuse "could not check CI: no run of the tests workflow on main for $sha" ;;
    *) refuse "CI on main is not green for $sha ($ci)" ;;
esac

# Runs on the host as the app user: <deploy|rollback> <commit>. Read whole before it runs (the braces), so a connection lost
# halfway through sending it runs nothing. deploy.sh writes to a file there, so a lost connection does not stop it.
remote="$(cat <<'REMOTE'
{
set -u
trap '' HUP
mode=$1 to=$2
cd "$HOME/salamander" || exit 1
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
old="$(git rev-parse --verify HEAD)" || exit 1
. lib/webunits.sh || exit 1
sock="$(web_setting SALA_WEB_SOCKET)"
sock="${sock:-$XDG_RUNTIME_DIR/sala-web/sala-web.sock}"
out="${XDG_STATE_HOME:-$HOME/.local/state}/salamander/deploy-by-hand.out"
mkdir -p "$(dirname "$out")" || exit 1
flag=""; [ "$mode" != rollback ] || flag=--rollback
rc=0; DEPLOY_TO="$to" ./deploy.sh $flag </dev/null >"$out" 2>&1 || rc=$?
code=000
for ((i = 0; i < ${DEPLOY_BY_HAND_WEB_TRIES:-30}; i++)); do
    code="$(curl -s -o /dev/null -m 5 -w '%{http_code}' --unix-socket "$sock" http://localhost/sw.js)" || code=000
    [ "$code" != 200 ] || break
    sleep 1
done
live="$(git rev-parse --verify HEAD)" || live=unreadable
[ "$rc" = 0 ] || tail -n 20 "$out"
echo "deploy-by-hand-result: $rc $old $live $code"
exit 0
}
REMOTE
)"

# on_host <host> <deploy|rollback> <commit>: sets RC, OLD, LIVE, CODE and STATE (read, lost or unreadable)
on_host() {
    local reply status=0 line
    reply="$(ssh -o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=15 "$1" \
        sudo -n -u "$user" -H bash -s -- "$2" "$3" <<<"$remote" 2>&1)" || status=$?
    RC="" OLD="" LIVE=unknown CODE=""
    if [ "$status" = 255 ]; then STATE=lost; return; fi
    line="$(sed -n 's/^deploy-by-hand-result: //p' <<<"$reply" | tail -n 1)"
    if [ "$status" = 0 ] && [[ $line =~ ^([0-9]+)\ ([0-9a-f]{40})\ ([0-9a-f]{40})\ ([0-9]{3})$ ]]; then
        STATE=read RC=${BASH_REMATCH[1]} OLD=${BASH_REMATCH[2]} LIVE=${BASH_REMATCH[3]} CODE=${BASH_REMATCH[4]}
        [ "$RC" = 0 ] || grep -v '^deploy-by-hand-result: ' <<<"$reply" | sed "s/^/  $1: /" >&2
    else
        STATE=unreadable
        sed "s/^/  $1: /" <<<"$reply" >&2
    fi
}

result=() live=() before=() undo=() failed=0
for i in "${!hosts[@]}"; do result[i]="not tried" live[i]=unknown; done
for i in "${!hosts[@]}"; do
    on_host "${hosts[i]}" deploy "$sha"
    live[i]=$LIVE before[i]=$OLD
    case $STATE in
        lost) result[i]="connection lost, not rolled back: check this host by hand"; failed=1 ;;
        unreadable) result[i]="failed, nothing readable came back, not rolled back: check this host by hand"; failed=1 ;;
        read)
            [ "$OLD" = "$LIVE" ] || undo=("$i" ${undo[@]+"${undo[@]}"})
            if [ "$RC" = 0 ] && [ "$CODE" = 200 ]; then result[i]="deployed"
            else
                result[i]="failed (deploy.sh exit $RC, GET /sw.js $CODE)"; failed=1
                [ "$OLD" != "$LIVE" ] || result[i]+=", checkout not moved"
            fi ;;
    esac
    [ "$failed" = 0 ] || break
done

if [ "$failed" = 1 ]; then
    for i in ${undo[@]+"${undo[@]}"}; do
        was=${result[i]}
        on_host "${hosts[i]}" rollback "${before[i]}"
        live[i]=$LIVE
        if [ "$STATE" = lost ]; then result[i]="$was; connection lost during the rollback: check this host by hand"
        elif [ "$STATE" = read ] && [ "$RC" = 0 ] && [ "$CODE" = 200 ] && [ "$LIVE" = "${before[i]}" ]; then result[i]="$was; rolled back"
        else result[i]="$was; rollback failed${CODE:+ (deploy.sh exit $RC, GET /sw.js $CODE)}: check this host by hand"
        fi
    done
fi

for i in "${!hosts[@]}"; do
    echo "$(date -u +%FT%TZ) deploy-by-hand $sha $user@${hosts[i]}: ${result[i]}; live ${live[i]}"
done
exit "$failed"
