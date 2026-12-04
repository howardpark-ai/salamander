#!/usr/bin/env bash
# The decision of the `gate` job of tests.yml: the one check that passes only when every job that was needed passed, so a job added to or
# renamed in the workflow never needs an edit of the branch rule (CONTRIBUTING.md, *CI layout*). Inputs are environment variables, so the
# decision runs without GitHub (tests/ci.sh):
#   GATE_CHANGES GATE_SUITES_SHARD GATE_SUITES GATE_WEB_SHARD GATE_WEB   the `result` of each job: success, failure, cancelled or skipped
#   GATE_SALA GATE_WEB_NEEDED   the `sala` and `web` outputs of `changes`
# Mirrors the `if:` of each job: suites-shard and suites run only when `sala` is 'true', web-shard and web only when `web` is 'true'.
#   changes                       must be success (it has no condition).
#   a job whose condition holds   must be success: a failure, a cancel, or a skip (an upstream job failed) all fail the gate.
#   a job whose condition fails   must be skipped: that is the skip by design.
# A result that is unset, empty or anything else fails. Prints one line per job; exit 0 when every job is as it should be, else 1.
set -u
bad=0
judge() {  # <job> <result> <expected: success|skipped>
    local job=$1 got=${2:-} want=$3
    if [ "$got" = "$want" ]; then echo "ok      $job: $got"
    elif [ -z "$got" ]; then echo "NOT OK  $job: no result given (wanted $want)"; bad=1
    else echo "NOT OK  $job: $got (wanted $want)"; bad=1; fi
}
sala=skipped; [ "${GATE_SALA:-}" = true ] && sala=success
web=skipped; [ "${GATE_WEB_NEEDED:-}" = true ] && web=success
judge changes "${GATE_CHANGES:-}" success
judge suites-shard "${GATE_SUITES_SHARD:-}" "$sala"
judge suites "${GATE_SUITES:-}" "$sala"
judge web-shard "${GATE_WEB_SHARD:-}" "$web"
judge web "${GATE_WEB:-}" "$web"
[ "$bad" = 0 ] && echo "gate: every job that was needed passed" || echo "gate: a job did not end as it should"
exit "$bad"
