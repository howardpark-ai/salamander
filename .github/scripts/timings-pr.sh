#!/usr/bin/env bash
# timings-pr.sh: once a week, open ONE pull request that refreshes the recorded test times CI deals its shards by, when the refresh is worth it
# (CONTRIBUTING.md, *Timings*). systemd/sala-timings-refresh.timer runs it on the machine that holds the bot's credential (a pull request opened with the Actions
# token starts no checks, so no workflow opens this one). On <remote>'s main it makes a temporary worktree and runs that tree's update_timings.py there, which
# reads the last merge-queue runs' logs and writes tests/timings.json and web/tests/timings.json only when the refreshed record would cut that family's slowest
# shard by more than TIMINGS_MIN_GAIN percent (10), at the shard counts of tests.yml:
#   - neither file written: nothing is made, exit 0 (`sala-run-skipped:` carries the figures into the job's run record)
#   - else ONE commit with those files by the neutral identity, pushed plainly as bot/timings-<short sha of main>, and ONE pull request whose body ends
#     `Release: auto`
# The pull request itself is .github/scripts/bot-pr.sh, as for regen-pr.sh: at most one open at a time (one younger than TIMINGS_STALE_HOURS, 6, is left
# alone; an older one is closed and replaced), and the branch of a closed or merged one is deleted.
# Exit 0 opened or nothing to do; 1 something failed (the unit's OnFailure= reports it), logs that no longer show a family's times included.
# Usage: bash .github/scripts/timings-pr.sh [<remote> [<main sha>]]
#   TIMINGS_REPO         owner/name for gh (default: from the remote's url)
#   TIMINGS_MIN_GAIN     percent the slowest shard must gain (default 10)
#   TIMINGS_STALE_HOURS  how old an open timings PR must be to be replaced (default 6)
#   TIMINGS_PUSH_PAUSE   seconds between the tries of a refused push (default 180); tests/timingspr.sh sets 0
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT" || exit 2
REMOTE=${1:-origin}; PIN=${2:-}
MIN_GAIN=${TIMINGS_MIN_GAIN:-10}
STALE=${TIMINGS_STALE_HOURS:-6}
PUSH_PAUSE=${TIMINGS_PUSH_PAUSE:-180}
SUBJECT="chore: refresh the recorded test times"

BOT_TAG=timings; BOT_PREFIX=bot/timings-; BOT_REPO=${TIMINGS_REPO:-}
OPEN_WHY="it is not doubled"; CLOSE_NEXT="this refresh"
. "$ROOT/.github/scripts/bot-pr.sh"
PUSHED=
# a run that ends between its push and its pull request takes the branch with it: nothing else would ever delete one that has no pull request. Only this
# run's own tree, and only when the branch is known to have no pull request of ours
drop_orphan() {
    [ -n "$PUSHED" ] && git fetch -q "$REMOTE" "$BRANCH" 2>/dev/null || return 0
    [ "$(git rev-parse 'FETCH_HEAD^{tree}')" = "$(git -C "$WT" rev-parse 'HEAD^{tree}')" ] || return 0
    [ "$(gh pr list --repo "$REPO" --base main --head "$BRANCH" --state all --json isCrossRepository </dev/null 2>/dev/null \
        | python3 -I -c 'import json, sys; print(sum(r["isCrossRepository"] is False for r in json.load(sys.stdin)))' 2>/dev/null)" = 0 ] || return 0
    git push -q "$REMOTE" --delete "$BRANCH" >/dev/null 2>&1 || true
}
stop() {  # <exit code> <message>: as bot-pr.sh's, and a good end also says so to the job's run record (lib/jobrun.py)
    local rc=$1; shift; say "$*"
    case "$*" in opened*) ;; *) drop_orphan ;; esac
    if [ "$rc" = 0 ]; then
        case "$*" in
            opened*) echo "sala-run-summary: $*" ;;
            *) echo "sala-run-skipped: $*" ;;
        esac
    fi
    exit "$rc"
}

bot_setup "$REMOTE" "$PIN"
bot_sweep
bot_worktree
out=$(cd "$WT" && python3 -I -B .github/scripts/update_timings.py --repo "$REPO" --min-gain "$MIN_GAIN" 2>&1); rc=$?
printf '%s\n' "$out"
[ "$rc" = 0 ] || stop 1 "skipped: update_timings.py failed (exit $rc): $(printf '%s\n' "$out" | grep '^update_timings.py:' | tail -1 | cut -c1-200)"
gains=$(printf '%s\n' "$out" | sed -n 's/^gain: //p')
changed=()
while IFS= read -r f; do changed+=("$f"); done < <(git -C "$WT" diff --name-only -- tests/timings.json web/tests/timings.json)
[ "${#changed[@]}" -gt 0 ] || stop 0 "nothing to refresh: $(printf '%s\n' "$gains" | paste -sd ';')"

list_prs; bot_one_open   # listed again: reading the logs takes minutes, and another run may have opened one meanwhile
bot_commit "Made by .github/scripts/update_timings.py on main at $SHORT." "${changed[@]}"
PUSHED=1
bot_push

{
    echo "## Why"
    echo
    echo "The recorded test times CI deals its shards by are stale enough that a refresh would cut a slowest shard by more than $MIN_GAIN%."
    echo
    echo "## What changed"
    echo
    echo "\`.github/scripts/update_timings.py\` on main at \`$SHORT\` rewrote:"
    printf -- '- `%s`\n' "${changed[@]}"
    echo
    echo "## Scope"
    echo
    echo "Recorded times only: they decide which shard runs a test, never whether it runs. Opened by the weekly \`sala-timings-refresh\` job; at most one such pull request is open at a time."
    echo
    echo "## Verification"
    echo
    echo "Estimated slowest shard, the current record's deal against the refreshed one's, both timed with the refreshed numbers (the same runs, so the gain is an upper estimate):"
    printf '%s\n' "$gains" | sed 's/^/- /'
    echo
    echo "No verify comment is expected: the release job passes a \`bot/timings-*\` pull request of the bot that changes only the two timing files, once its required checks succeed."
    echo
    echo "Release: auto"
} > "$W/body.md"
list_prs; bot_one_open   # and right before opening: a refused push can take many minutes
bot_open_pr "$W/body.md"
