#!/usr/bin/env bash
# The decision of the `gate` job of tests.yml: the one check that passes only when every job that was needed passed, so a job added to or
# renamed in the workflow never needs an edit of the branch rule (CONTRIBUTING.md, *CI layout*). Inputs are environment variables, so the
# decision runs without GitHub (tests/ci.sh):
#   GATE_CHANGES GATE_SUITES_SHARD GATE_SUITES GATE_WEB_SHARD GATE_WEB   the `result` of each job: success, failure, cancelled or skipped
#   GATE_FAST_CHECK   the `result` of the fast-lane job `fast-check`
#   GATE_LINT   the `result` of `lint`
#   GATE_SALA GATE_WEB_NEEDED GATE_FAST   the `sala`, `web` and `fast` outputs of `changes`
#   GATE_DRAFT   `true` on a draft pull request: no suite, web test or fast-check runs, so those jobs must be skipped
#   GATE_REGEN GATE_REGEN_NEEDED   the `result` of `regen-check`, and `true` when its condition held (a bot/regen-* pull request from this repository)
# Mirrors the `if:` of each job: suites-shard and suites run only when `sala` is 'true', web-shard and web only when `web` is 'true',
# regen-check only when GATE_REGEN_NEEDED is 'true'.
#   changes, lint                 must be success (they have no condition).
#   a job whose condition holds   must be success: a failure, a cancel, or a skip (an upstream job failed) all fail the gate.
#   a job whose condition fails   must be skipped: that is the skip by design.
# THE FAST LANE (.github/scripts/fastlane.py): `fast` is read as true only when it is exactly `true`; empty, unset or anything else is the full path.
#   fast=true    `changes` already said sala=false and web=false, so the four test jobs must be skipped (a `fast` with sala or web true is
#                a contradiction and fails), and `fast-check` must be success: a skipped, failed or cancelled fast-check fails the gate.
#   fast=false   `fast-check` must be skipped, and everything else is judged exactly as above: a skipped test job still fails the gate
#                when its condition held, so the fast lane can never turn a skip into a pass on the full path.
# A result that is unset, empty or anything else fails. Prints one line per job; exit 0 when every job is as it should be, else 1.
set -u
bad=0
judge() {  # <job> <result> <expected: success|skipped>
    local job=$1 got=${2:-} want=$3
    if [ "$got" = "$want" ]; then echo "ok      $job: $got"
    elif [ -z "$got" ]; then echo "NOT OK  $job: no result given (wanted $want)"; bad=1
    else echo "NOT OK  $job: $got (wanted $want)"; bad=1; fi
}
fast=false; [ "${GATE_FAST:-}" = true ] && fast=true
sala=skipped; [ "${GATE_SALA:-}" = true ] && sala=success
web=skipped; [ "${GATE_WEB_NEEDED:-}" = true ] && web=success
if [ "$fast" = true ] && { [ "$sala" = success ] || [ "$web" = success ]; }; then
    echo "NOT OK  fast=true but changes says sala=${GATE_SALA:-} web=${GATE_WEB_NEEDED:-}: the fast lane and the full path both claimed the change"; bad=1
fi
fastwant=skipped; [ "$fast" = true ] && fastwant=success
if [ "${GATE_DRAFT:-}" = true ]; then sala=skipped; web=skipped; fastwant=skipped; fi
judge changes "${GATE_CHANGES:-}" success
judge lint "${GATE_LINT:-}" success
judge suites-shard "${GATE_SUITES_SHARD:-}" "$sala"
judge suites "${GATE_SUITES:-}" "$sala"
judge web-shard "${GATE_WEB_SHARD:-}" "$web"
judge web "${GATE_WEB:-}" "$web"
judge fast-check "${GATE_FAST_CHECK:-}" "$fastwant"
regen=skipped; [ "${GATE_REGEN_NEEDED:-}" = true ] && regen=success
judge regen-check "${GATE_REGEN:-}" "$regen"
[ "$bad" = 0 ] && echo "gate: every job that was needed passed" || echo "gate: a job did not end as it should"
exit "$bad"
