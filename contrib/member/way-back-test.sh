#!/usr/bin/env bash
# contrib/member/way-back-test.sh — throwaway: try the way back from a builder VM with a session made for the test. Delete it after the first move.
# Usage: way-back-test.sh NAME [--pushed DIR] [--hook FILE]      run it from a shell, once in the VM and once on the machine to go back to
# NAME: a throwaway's name (it holds "-test-"), so no real session is ever touched.
# --pushed DIR: after a fetch, DIR has no uncommitted change and no stash, and no local branch or HEAD holds a commit that no remote branch has.
#   The files of DIR's other worktrees are not looked at.
# --hook FILE: a PreToolUse hook that sends test commands to another machine must leave one alone here (give it in the VM).
# Before the spawn it asks stackshot what NAME moves, as retire will; a machine that cannot ask would leave NAME running.
# It starts NAME fresh, waits for the model's answer, retires NAME and checks its tmux session is gone. It retires NAME on every exit.
set -euo pipefail
die() { echo "way back test: $1" >&2; exit 1; }
NAME=""; DIR=""; HOOK=""; WAIT=${WAY_BACK_WAIT:-180}
while [ $# -gt 0 ]; do
  case "$1" in
    --pushed) [ $# -ge 2 ] || die "--pushed takes a checkout"; DIR=$2; shift 2 ;;
    --hook) [ $# -ge 2 ] || die "--hook takes a file"; HOOK=$2; shift 2 ;;
    *) [ -z "$NAME" ] || die "unknown argument $1"; NAME=$1; shift ;;
  esac
done
[[ $NAME =~ ^[a-z0-9-]*-test-[a-z0-9-]+$ ]] || die "give a throwaway's name, one that holds -test-"

if [ -n "$DIR" ]; then
  changed=$(git -C "$DIR" status --porcelain) || die "$DIR is not a checkout"
  [ -z "$changed" ] || die "$DIR has changes that are not committed"
  git -C "$DIR" fetch -q --all --prune || die "$DIR cannot fetch, so nothing shows what the remote has"
  stashed=$(git -C "$DIR" stash list) || die "$DIR cannot list its stashes"
  [ -z "$stashed" ] || die "$DIR has stashed changes"
  ahead=$(git -C "$DIR" rev-list HEAD --branches --not --remotes) || die "$DIR cannot list its commits"
  [ -z "$ahead" ] || die "$DIR has commits that are not pushed"
  echo "way back test: $DIR is pushed"
fi

tmp=$(mktemp -d); STARTED=0
exec 9<"$tmp"; flock 9
end() {
  [ "$STARTED" = 0 ] || salamander retire "$NAME" --busy >/dev/null 2>&1 || echo "way back test: retire $NAME by hand" >&2
  rm -rf "$tmp"
}
trap end EXIT

if [ -n "$HOOK" ]; then
  [ -r "$HOOK" ] || die "$HOOK is not readable"
  echo tmux-spawn-way-back >"$tmp/cgroup"
  said=$(printf '{"tool_name":"Bash","tool_input":{"command":"pytest -q"},"cwd":"%s"}' "$tmp" | SUITE_GUARD_CGROUP="$tmp/cgroup" python3 -I "$HOOK") \
    || die "$HOOK failed"
  [ -z "$said" ] || die "$HOOK still sends a test command away from here"
  echo "way back test: the hook leaves a test command alone"
fi

! tmux has-session -t "=$NAME" 2>/dev/null || die "a session called $NAME is already running"
# the answer is the token in capitals, so the question in the transcript does not count as one
token=$(tr -dc 'a-f' </dev/urandom | head -c 12 || true)
[ ${#token} = 12 ] || die "no random token"
answer=$(tr 'a-f' 'A-F' <<<"$token")
# retire's own question, asked first
why=$(bash -c '. "$1" || exit 3; retire_open_items "$2" || { echo "${RETIRE_ITEMS_WHY:-it moves $RETIRE_ITEMS}"; exit 1; }' _ \
  "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/../../lib/common.sh" "$NAME") || die "retire would refuse $NAME, so nothing is started: $why"
STARTED=1
salamander spawn "$NAME" --mandate "Answer with these letters in capitals and nothing else: $token" || die "$NAME did not start"
end_at=$((SECONDS + WAIT))
# the second grep reads to the end: one that stops at the first match breaks the first's pipe, which pipefail reports as no answer
until { grep -rhs '"type":"assistant"' "$HOME"/.claude*/projects || :; } | grep -c "$answer" >/dev/null; do
  [ $SECONDS -lt $end_at ] || die "$NAME started but no model answer came in ${WAIT} s"
  sleep 2
done
echo "way back test: $NAME answered"
salamander retire "$NAME" --busy || die "$NAME was not retired"
! tmux has-session -t "=$NAME" 2>/dev/null || die "$NAME is still running after retire"
STARTED=0
echo "way back test: passed"
