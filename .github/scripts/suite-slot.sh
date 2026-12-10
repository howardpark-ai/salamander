#!/usr/bin/env bash
# suite-slot.sh <command…>: runs the command while it holds one of this machine's suite slots, so that the `suites-shard` jobs of
# several runners on one machine do not all run their suites at once (tests.yml's header). Several jobs together overload the
# machine and fail on time limits.
#   Slots: one per 10 CPUs, at least one (a GitHub-hosted runner is a machine with one job, so it never waits).
#   A slot is a flock on a file in a folder under HOME, which every runner of one user on a machine shares. No free slot: the job
#   waits and says so; after 45 minutes it runs anyway and says so (the job's own timeout is 90).
#   The lock is this script's alone: the command runs with the descriptor closed, so nothing it leaves behind (a tmux server, a
#   sleep) keeps the slot, and the kernel frees it however this script ends, SIGKILL included.
# For tests/ci.sh: SUITE_SLOT_DIR (the folder), SUITE_SLOT_WAIT_S (the wait limit), SUITE_SLOT_POLL_S (the pause between tries).
set -u
[ $# -gt 0 ] || { echo "usage: suite-slot.sh <command> [argument…]" >&2; exit 2; }
dir=${SUITE_SLOT_DIR:-$HOME/.cache/salamander-ci/suite-slots}
limit=${SUITE_SLOT_WAIT_S:-2700}
slots=$(( $(nproc) / 10 )); [ "$slots" -ge 1 ] || slots=1
mkdir -p "$dir" || exit 1

SECONDS=0
waited=""
while :; do
    for (( i = 1; i <= slots; i++ )); do
        exec 9>>"$dir/slot-$i" || exit 1
        if flock -n 9; then
            echo "suite slot $i of $slots on this machine${waited:+, after waiting ${SECONDS}s}"
            "$@" 9>&-
            exit
        fi
        exec 9>&-
    done
    if [ "$SECONDS" -ge "$limit" ]; then
        echo "no suite slot free after waiting ${SECONDS}s (the limit is ${limit}s): running anyway"
        exec "$@"
    fi
    [ -n "$waited" ] || echo "all $slots suite slot(s) on this machine are taken: waiting for one (at most ${limit}s)"
    waited=1
    sleep "${SUITE_SLOT_POLL_S:-10}"
done
