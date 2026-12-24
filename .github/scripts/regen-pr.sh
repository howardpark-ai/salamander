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
# It works on the repository it sits in, touching only .git (the fetch, the worktree, the one commit): the checkout's files are never written.
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT" || exit 2
REMOTE=${1:-origin}; PIN=${2:-}
REGEN_CMD=${REGEN_CMD:-bash .github/scripts/regen-generated.sh}
STALE=${REGEN_STALE_HOURS:-6}
PUSH_TRIES=3; PUSH_PAUSE=${REGEN_PUSH_PAUSE:-180}
SUBJECT="chore: regenerate the generated files"
NAME="salamander contributors"; EMAIL="noreply@example.invalid"
LIST=.github/single-writer-files

say() { echo "$(date -u +%FT%TZ) regen: $*"; }
stop() {  # <exit code> <message>: the one line, then out
    local rc=$1; shift; say "$*"; exit "$rc"
}

W=
cleanup() { [ -n "$W" ] || return 0; git worktree remove --force "$W/t" >/dev/null 2>&1; rm -rf "$W"; rm -f "$W.lock"; git worktree prune >/dev/null 2>&1; }
trap cleanup EXIT

REPO=${REGEN_REPO:-$(git remote get-url "$REMOTE" 2>/dev/null | sed -E 's#(git@github.com:|https://github.com/|ssh://git@github.com/)##; s#\.git$##')}
[ -n "$REPO" ] || stop 1 "skipped: cannot tell the repository from remote $REMOTE"
git fetch -q "$REMOTE" main || stop 1 "skipped: cannot fetch $REMOTE main"
if [ -n "$PIN" ]; then BASE=$(git rev-parse --verify --quiet "$PIN^{commit}") || stop 1 "skipped: $PIN is not a commit here"
else BASE=$(git rev-parse FETCH_HEAD); fi
SHORT=$(git rev-parse --short "$BASE"); BRANCH="bot/regen-$SHORT"

# the regen pull requests that exist: "<number> <state> <hours old> <branch>" a line (state OPEN, CLOSED or MERGED); ours only: into main, from this repository
# (anybody can open a pull request from a fork with a bot/regen-* branch name)
list_prs() { prs=$(gh pr list --repo "$REPO" --base main --state all --limit 200 --json number,state,headRefName,createdAt,isCrossRepository 2>/dev/null | python3 -c '
import json, sys, datetime
try: rows = json.load(sys.stdin)
except Exception: sys.exit(1)
now = datetime.datetime.now(datetime.timezone.utc)
for r in rows:
    b = r.get("headRefName", "")
    if b.startswith("bot/regen-") and r.get("isCrossRepository") is False:
        t = datetime.datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00"))
        print(r["number"], r["state"], int((now - t).total_seconds() // 3600), b)') || stop 1 "skipped: cannot list the pull requests of $REPO"; }
list_prs

# a regen branch whose pull request is closed or merged (and has none open) is deleted
while read -r b; do
    [ -n "$b" ] || continue
    printf '%s\n' "$prs" | awk -v b="$b" '$4 == b && $2 == "OPEN" { f = 1 } END { exit !f }' && continue   # one is open: keep
    printf '%s\n' "$prs" | awk -v b="$b" '$4 == b { f = 1 } END { exit !f }' || continue                  # none at all (a push whose PR call failed): keep
    git push -q "$REMOTE" --delete "$b" >/dev/null 2>&1 || true
done < <(git ls-remote --heads "$REMOTE" 'bot/regen-*' 2>/dev/null | sed -n 's#.*\trefs/heads/##p')

# one open regen pull request at a time
one_open() {
    local num state hours b
    while read -r num state hours b; do
        [ "$state" = OPEN ] || continue
        if [ "$hours" -lt "$STALE" ]; then stop 0 "skipped: PR #$num ($b) is already open; the run after it merges covers what main gained since"; fi
        gh pr close "$num" --repo "$REPO" --delete-branch --comment "Closed: it sat open for $hours hours without merging (the queue dropped it or it was forgotten), so the next regeneration replaces it." >/dev/null 2>&1 \
            || stop 1 "skipped: PR #$num has been open $hours hours and could not be closed"
    done <<< "$prs"
}
one_open

W=$(mktemp -d "${TMPDIR:-/tmp}/regen-pr.XXXXXX") || stop 1 "skipped: no temporary folder"
exec 9>"$W.lock"; flock 9   # the folder is in use while this runs (systemd-tmpfiles ageing honors the lock)
git worktree add -q --detach "$W/t" "$BASE" >/dev/null 2>&1 || stop 1 "skipped: cannot make a worktree of ${BASE:0:9}"
WT=$W/t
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

git -C "$WT" add -A -- "${changed[@]}" || stop 1 "skipped: cannot stage the changed files"
GIT_AUTHOR_NAME=$NAME GIT_AUTHOR_EMAIL=$EMAIL GIT_COMMITTER_NAME=$NAME GIT_COMMITTER_EMAIL=$EMAIL \
    git -C "$WT" commit -q -m "$SUBJECT" -m "Made by .github/scripts/regen-generated.sh on main at $SHORT." || stop 1 "skipped: cannot commit"

# a branch of this name with no pull request (an earlier run pushed it and the PR call failed) is reused when it holds exactly this tree; else it is pushed, plainly.
# The pre-push scan gate can refuse a push after a long wait (a busy scan lane), so a refused push is tried again, PUSH_TRIES in all with PUSH_PAUSE seconds between;
# before each new try the open pull requests and the remote branch are looked at again (the refused push may have landed, or another run opened the pull request).
push_err=
attempt=1
while :; do
    if git ls-remote --exit-code --heads "$REMOTE" "$BRANCH" >/dev/null 2>&1; then
        git fetch -q "$REMOTE" "$BRANCH" || stop 1 "skipped: cannot fetch $BRANCH"
        [ "$(git rev-parse 'FETCH_HEAD^{tree}')" = "$(git -C "$WT" rev-parse 'HEAD^{tree}')" ] || stop 1 "skipped: $BRANCH exists on $REMOTE with other content and no pull request"
        break
    fi
    push_err=$(git -C "$WT" push -q "$REMOTE" "HEAD:refs/heads/$BRANCH" 2>&1 >/dev/null) && break
    if [ "$attempt" -ge "$PUSH_TRIES" ]; then
        # the gate's last lines go to stderr, each cut to 300 characters; stdout keeps the one line
        printf '%s\n' "$push_err" | tail -n 8 | cut -c1-300 | sed 's/^/regen: push refused: /' >&2
        stop 1 "skipped: the push of $BRANCH was refused"
    fi
    sleep "$PUSH_PAUSE"
    attempt=$((attempt + 1))
    list_prs; one_open
done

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
if ! url=$(gh pr create --repo "$REPO" --base main --head "$BRANCH" --title "$SUBJECT" --body-file "$W/body.md" 2>"$W/gh.err"); then
    # gh's text on one line, at most 200 characters, tokens and URL credentials masked
    err=$(grep -v '^gh-as-bot:' "$W/gh.err" | tr '[:cntrl:]' ' ' \
        | sed -E 's/(gh[a-z]_|github_pat_)[A-Za-z0-9_.-]+/***/g; s#(bearer) +[A-Za-z0-9._~+/=-]+#\1 ***#gI; s#(https?://)[^/@ ]+@#\1***@#g; s/ +/ /g; s/^ //; s/ $//' | cut -c1-200)
    # another run of this script can push the same branch and open its pull request between our look at the open ones and this call
    # (`--head` matches the branch name alone, so a fork's pull request is filtered out here)
    num=$(gh pr list --repo "$REPO" --head "$BRANCH" --base main --state open --json number,isCrossRepository 2>/dev/null \
        | python3 -c 'import json, sys; print(next(r["number"] for r in json.load(sys.stdin) if r["isCrossRepository"] is False))' 2>/dev/null)
    [[ $num =~ ^[0-9]+$ ]] || stop 1 "skipped: gh pr create failed (branch $BRANCH is pushed): ${err:-no error text}"
    stop 0 "opened PR #$num (gh pr create failed: ${err:-no error text})"
fi
num=${url##*/}
[[ $num =~ ^[0-9]+$ ]] || stop 1 "skipped: gh pr create answered no pull request number"
stop 0 "opened PR #$num"
