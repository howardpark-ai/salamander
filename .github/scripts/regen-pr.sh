#!/usr/bin/env bash
# regen-pr.sh: after a merge, open ONE pull request that makes main's generated files what the generator makes (CONTRIBUTING.md, *Generated files*).
# .github/scripts/after-release.sh runs it once after a release whose deploy changed something, detached, on the machine that holds the bot's credential; the PR
# then goes through main's merge queue like any other (a direct push to main is refused by the ruleset, and a PR opened with the Actions token starts no checks).
# On <remote>'s main (or the commit given) it makes a temporary worktree, runs the generator (.github/scripts/regen-generated.sh) there and looks at what changed:
#   - nothing listed in .github/single-writer-files changed: nothing is made, exit 0 ("regen: nothing to regenerate")
#   - a path outside the list changed (the generator touched something it should not): nothing is committed or pushed, exit 1
#   - listed paths changed: ONE commit "chore: regenerate the generated files" with exactly those paths, by the neutral identity (docs/merge-queues.md),
#     pushed plainly (never forced) as bot/regen-<short sha of main>, and ONE pull request for it whose body ends `Release: auto`
# At most one open regen pull request at a time: while one younger than REGEN_STALE_HOURS (6) is open this skips ("regen: skipped: PR #N is already open"); it is
# not updated, because a regeneration is a function of main's tree, so the run after that one merges covers whatever main gained since. One that is older was
# dropped from the queue or forgotten: it is closed with a comment (its branch deleted) and this run opens a fresh one, so a stuck PR never blocks the next.
# A bot/regen-* branch whose pull request is closed or merged is deleted on every run. It never releases the PR it opens (the release feeder or a person does),
# and never loops: after the release of a regen PR it runs again, finds no difference, and makes nothing.
# The push is tried up to 3 times (the pre-push scan gate can refuse after a long wait when its lane is busy), with REGEN_PUSH_PAUSE seconds between; before each new
# try the open pull requests and the remote branch are looked at again. If all 3 are refused the gate's last lines are printed on stderr (`regen: push refused: ...`)
# and then the one `skipped:` line; a push is never forced.
# When `gh pr create` fails and an open pull request into main from this repository's branch is there all the same (another run opened it first), that counts as opened.
# Prints one line, `regen: opened PR #N` | `regen: nothing to regenerate` | `regen: skipped: <why>`, and exits 0 (opened, nothing, or skipped for a PR already open) or 1.
# Usage: bash .github/scripts/regen-pr.sh [<remote> [<main sha>]]     (remote defaults to origin; the sha to the fetched tip of its main)
#   REGEN_CMD          the generator command, run in the worktree (default `bash .github/scripts/regen-generated.sh`); tests/regenpr.sh sets a stub
#   REGEN_REPO         owner/name for gh (default: from the remote's url)
#   REGEN_STALE_HOURS  how old an open regen PR must be to be replaced (default 6)
#   REGEN_PUSH_PAUSE   seconds between the tries of a refused push (default 180); tests/regenpr.sh sets 0
# It works on the repository it sits in, touching only .git (the fetch, the worktree, the one commit): the checkout's files are never written. The pull request
# itself (one open at a time, the worktree, the commit, the push, `gh pr create`) is .github/scripts/bot-pr.sh, which timings-pr.sh uses too.
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT" || exit 2
REMOTE=${1:-origin}; PIN=${2:-}
REGEN_CMD=${REGEN_CMD:-bash .github/scripts/regen-generated.sh}
STALE=${REGEN_STALE_HOURS:-6}
PUSH_PAUSE=${REGEN_PUSH_PAUSE:-180}
SUBJECT="chore: regenerate the generated files"
LIST=.github/single-writer-files

BOT_TAG=regen; BOT_PREFIX=bot/regen-; BOT_REPO=${REGEN_REPO:-}
OPEN_WHY="the run after it merges covers what main gained since"; CLOSE_NEXT="the next regeneration"
. "$ROOT/.github/scripts/bot-pr.sh"

bot_setup "$REMOTE" "$PIN"
bot_sweep
bot_one_open
bot_worktree
paths=()
while IFS= read -r line; do
    line=${line%%#*}; line=${line//[[:space:]]/}; line=${line%/}
    [ -z "$line" ] || paths+=("$line")
done < "$WT/$LIST" 2>/dev/null
[ "${#paths[@]}" -gt 0 ] || stop 1 "skipped: no path in $LIST on ${BASE:0:9}"
listed() {  # <path> → 0 when it is a listed path or under a listed folder
    local p
    for p in "${paths[@]}"; do if [ "$1" = "$p" ] || [[ $1 == "$p"/* ]]; then return 0; fi; done
    return 1
}

out=$(cd "$WT" && $REGEN_CMD 2>&1) || stop 1 "skipped: the generator failed: $(echo "$out" | tail -1 | cut -c1-200)"
changed=(); stray=()
while IFS= read -r -d '' rec; do
    f=${rec:3}
    if listed "$f"; then changed+=("$f"); else stray+=("$f"); fi
done < <(git -C "$WT" status --porcelain -z --untracked-files=all)
[ "${#stray[@]}" = 0 ] || stop 1 "skipped: the generator changed paths outside $LIST (${stray[*]:0:5}); nothing was committed"
[ "${#changed[@]}" -gt 0 ] || stop 0 "nothing to regenerate"

bot_commit "Made by .github/scripts/regen-generated.sh on main at $SHORT." "${changed[@]}"
bot_push

n=${#changed[@]}
{
    echo "## Why"
    echo
    echo "Main's generated files differ from what the generator makes from its parts, and pull requests do not commit them (the single-writer check refuses a pull request that does), so this is the one pull request that brings them up to date."
    echo
    echo "## What changed"
    echo
    echo "One commit by the generator, on main at \`$SHORT\`: $n path(s)."
    printf -- '- `%s`\n' "${changed[@]:0:12}"
    [ "$n" -le 12 ] || echo "- and $((n - 12)) more"
    echo
    echo "## Scope"
    echo
    echo "Only paths listed in \`.github/single-writer-files\`. Opened by the post-release step of \`release.sh\`; it does not release this pull request itself. At most one regen pull request is open at a time: a run that finds one younger than $STALE hours leaves it alone, because the run after it merges covers what main gained since, and an older one is closed and replaced."
    echo
    echo "## Verification"
    echo
    echo "The single-writer check lets this pull request through by its branch name (bot/regen-*) because it holds paths listed in \`.github/single-writer-files\` only; the files are what the generator makes from main at \`$SHORT\`."
    echo
    echo "Release: auto"
} > "$W/body.md"
bot_open_pr "$W/body.md"
