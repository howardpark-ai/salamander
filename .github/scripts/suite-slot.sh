#!/usr/bin/env bash
# suite-slot.sh <command…>: runs the command while it holds one of this machine's suite slots, so that the `suites-shard` jobs of
# several runners on one machine do not all run their suites at once (tests.yml's header). Several jobs together overload the
# machine and fail on time limits.
#   Slots: one per 10 CPUs, at least one (a GitHub-hosted runner is a machine with one job, so it never waits).
#   A slot is a flock on a file in a state folder (`${XDG_STATE_HOME:-~/.local/state}/salamander-ci/suite-slots`, state not cache, so a cache
#   cleaner leaves it alone), which every runner of one user on a machine shares. No free slot: the job
#   waits and says so; after 30 minutes it runs anyway and says so (the job's own timeout is 90, and the merge queue drops an
#   entry whose checks take 60).
#   A merge-queue job (event `merge_group`, or a push to `queue/**`) goes first: while it waits it holds a shared flock on the
#   file `queue-waiting` in that folder, and any other job looks for a slot only while it can lock that file exclusively.
#   The locks are this script's alone: the command runs with the descriptors closed, so nothing it leaves behind (a tmux server, a
#   sleep) keeps a slot, and the kernel frees them however this script ends, SIGKILL included.
# For tests/ci.sh: SUITE_SLOT_DIR (the folder), SUITE_SLOT_WAIT_S (the wait limit), SUITE_SLOT_POLL_S (the pause between tries).
set -u
[ $# -gt 0 ] || { echo "usage: suite-slot.sh <command> [argument…]" >&2; exit 2; }
dir=${SUITE_SLOT_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/salamander-ci/suite-slots}
limit=${SUITE_SLOT_WAIT_S:-1800}
slots=$(( $(nproc) / 10 )); [ "$slots" -ge 1 ] || slots=1
mkdir -p "$dir" || exit 1
queue=""
case "${GITHUB_EVENT_NAME:-} ${GITHUB_REF:-}" in "merge_group "* | "push refs/heads/queue/"*) queue=1 ;; esac

SECONDS=0
waited=""
while :; do
    # fd 8 is `queue-waiting`. Another job holds it exclusively for one look at the slots; a waiting queue job holds it shared until
    # it has a slot or gives up. The short -w covers two other jobs looking at the same moment.
    [ -n "$queue" ] || exec 8>>"$dir/queue-waiting" || exit 1
    if [ -n "$queue" ] || flock -w 0.2 8; then
        for (( i = 1; i <= slots; i++ )); do
            exec 9>>"$dir/slot-$i" || exit 1
            if flock -n 9; then
                exec 8>&-
                echo "suite slot $i of $slots on this machine${waited:+, after waiting ${SECONDS}s}"
                "$@" 9>&-
                exit
            fi
            exec 9>&-
        done
    fi
    [ -n "$queue" ] || exec 8>&-
    if [ "$SECONDS" -ge "$limit" ]; then
        echo "no suite slot after waiting ${SECONDS}s (the limit is ${limit}s): running anyway"
        exec 8>&-
        exec "$@"
    fi
    if [ -z "$waited" ]; then
        if [ -n "$queue" ]; then
            exec 8>>"$dir/queue-waiting" && flock -s 8 || exit 1
            echo "all $slots suite slot(s) on this machine are taken: waiting for one, ahead of other jobs (at most ${limit}s)"
        else
            echo "no suite slot for this job: all $slots on this machine are taken, or a merge-queue job is waiting: waiting (at most ${limit}s)"
        fi
        waited=1
    fi
    sleep "${SUITE_SLOT_POLL_S:-10}" 8>&-   # the pause outlives a killed script, so it must not hold the queue job's lock
done
